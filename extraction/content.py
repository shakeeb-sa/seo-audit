
"""
SEO Auditor - Content Extraction

File: extraction/content.py
Module: F029

Responsibilities:
- Extract visible page text.
- Extract main/article content.
- Preserve hidden text separately.
- Identify navigation, header, footer and sidebar content.
- Extract paragraph and text-block occurrences.
- Calculate word, character, paragraph and sentence counts.
- Calculate transparent readability metrics.
- Calculate text-to-HTML ratio.
- Extract declared and optionally detected language.
- Generate SHA-256 content fingerprints.
- Compare source HTML and rendered DOM content.
- Report extraction confidence and limitations.
- Preserve large content without silent truncation.

Integration:
- F023 crawler/fetcher.py
- F025 crawler/renderer.py
- F029 extraction/content.py
- F038 extraction/page_data.py
- F043 analysis/content_analysis.py

Important:
This module extracts content and descriptive metrics.
It does not make final SEO judgments or recommendations.

Python: 3.11+
HTML parsing: BeautifulSoup
Optional main-content extraction: Trafilatura
Optional language detection: langdetect

Large content is preserved in memory. The reporting layer
is responsible for writing oversized content to companion
artifacts when Excel limits would otherwise be exceeded.
"""

from __future__ import annotations

import hashlib
import importlib.util
import logging
import math
import re
import unicodedata

from collections import Counter
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from typing import Any, Iterable, Mapping

from bs4 import BeautifulSoup, Tag


# ============================================================
# OPTIONAL DEPENDENCIES
# ============================================================

try:
    import trafilatura

except ImportError:
    trafilatura = None


try:
    from langdetect import detect as detect_language
    from langdetect import DetectorFactory

    DetectorFactory.seed = 0

except ImportError:
    detect_language = None


LOGGER = logging.getLogger(__name__)


# ============================================================
# CONSTANTS
# ============================================================

DEFAULT_PARSER = "html.parser"

BLOCK_TAGS = frozenset({
    "address",
    "article",
    "blockquote",
    "dd",
    "div",
    "dl",
    "dt",
    "figcaption",
    "figure",
    "footer",
    "form",
    "h1",
    "h2",
    "h3",
    "h4",
    "h5",
    "h6",
    "header",
    "li",
    "main",
    "nav",
    "ol",
    "p",
    "pre",
    "section",
    "table",
    "td",
    "th",
    "tr",
    "ul",
})

NON_CONTENT_TAGS = frozenset({
    "script",
    "style",
    "template",
    "noscript",
    "head",
    "meta",
    "link",
    "title",
})

BOILERPLATE_TAGS = frozenset({
    "nav",
    "header",
    "footer",
    "aside",
})

HIDDEN_STYLE_PATTERNS = (
    re.compile(
        r"display\s*:\s*none\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"visibility\s*:\s*hidden\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"content-visibility\s*:\s*hidden\b",
        re.IGNORECASE,
    ),
)

BLOCKED_TEXT_PATTERNS = (
    re.compile(
        r"^\s*$",
    ),
)

WORD_PATTERN = re.compile(
    r"[^\W_]+(?:['’][^\W_]+)*",
    re.UNICODE,
)

SENTENCE_PATTERN = re.compile(
    r"[.!?。！？]+(?:[\"'”’)\]]*)"
    r"(?=\s|$)",
    re.UNICODE,
)

WHITESPACE_PATTERN = re.compile(
    r"\s+",
)

DEFAULT_LARGE_CONTENT_THRESHOLD = 250_000

DEFAULT_MIN_MAIN_CONTENT_CHARACTERS = 100

DEFAULT_MIN_MAIN_CONTENT_WORDS = 20

DEFAULT_MAX_LINK_DENSITY = 0.80

DEFAULT_READABILITY_LANGUAGE = "en"

# Readability formulas are language-dependent.
# Flesch metrics are only calculated for English.
SUPPORTED_FLESCH_LANGUAGES = frozenset({
    "en",
})


# ============================================================
# GENERAL HELPERS
# ============================================================

def utc_now() -> str:
    """Return an ISO-8601 UTC timestamp."""

    return datetime.now(
        timezone.utc
    ).isoformat()


def _get_value(
    obj: Any,
    *names: str,
    default: Any = None,
) -> Any:
    """Read values from mappings or compatible objects."""

    if isinstance(obj, Mapping):

        for name in names:

            if name in obj:
                return obj[name]

    if obj is not None:

        for name in names:

            if hasattr(obj, name):

                return getattr(obj, name)

    return default


def _extract_html(value: Any) -> str | None:
    """Extract HTML from strings, bytes or compatible objects."""

    if value is None:
        return None

    if isinstance(value, str):
        return value

    if isinstance(value, bytes):

        return value.decode(
            "utf-8",
            errors="replace",
        )

    for name in (
        "html",
        "rendered_html",
        "body_text",
        "text",
        "body",
        "content",
    ):

        candidate = _get_value(
            value,
            name,
        )

        if isinstance(candidate, str):
            return candidate

        if isinstance(candidate, bytes):

            return candidate.decode(
                "utf-8",
                errors="replace",
            )

    return None


def normalize_text(
    value: str | None,
) -> str:
    """
    Normalize text without changing the original observation.

    Operations:
    - Unicode NFC normalization.
    - Replace non-breaking spaces.
    - Collapse repeated whitespace.
    - Strip surrounding whitespace.
    """

    if value is None:
        return ""

    value = unicodedata.normalize(
        "NFC",
        value,
    )

    value = value.replace(
        "\u00a0",
        " ",
    )

    return WHITESPACE_PATTERN.sub(
        " ",
        value,
    ).strip()


def normalize_language(
    language: str | None,
) -> str | None:
    """Normalize an HTML language declaration."""

    if not language:
        return None

    value = language.strip().replace(
        "_",
        "-",
    )

    if not value:
        return None

    return value.split("-")[0].lower()


def sha256_text(
    text: str,
) -> str:
    """Generate a SHA-256 fingerprint for text."""

    return hashlib.sha256(
        text.encode(
            "utf-8",
            errors="replace",
        )
    ).hexdigest()


def _is_valid_html_text(
    value: str | None,
) -> bool:

    return isinstance(value, str)


def _safe_attributes(
    tag: Tag,
) -> dict[str, Any]:
    """Preserve parsed HTML attributes."""

    result = {}

    for key, value in tag.attrs.items():

        if isinstance(value, list):

            result[str(key)] = [
                str(item)
                for item in value
            ]

        elif value is None:

            result[str(key)] = None

        else:

            result[str(key)] = str(value)

    return result


def _get_dom_path(
    tag: Tag,
) -> str:
    """Build a CSS-like DOM locator."""

    parts = []

    current: Any = tag

    while isinstance(current, Tag):

        name = current.name or "unknown"

        parent = current.parent

        if isinstance(parent, Tag):

            siblings = [
                child
                for child in parent.find_all(
                    name,
                    recursive=False,
                )
                if isinstance(child, Tag)
            ]

            if len(siblings) > 1:

                try:
                    index = siblings.index(current) + 1

                except ValueError:
                    index = 1

                name = f"{name}:nth-of-type({index})"

        parts.append(name)

        if name == "html":
            break

        current = parent

    return " > ".join(
        reversed(parts)
    )


# ============================================================
# TEXT STATISTICS
# ============================================================

def count_words(
    text: str,
) -> int:
    """Count Unicode word tokens."""

    return len(
        WORD_PATTERN.findall(text)
    )


def count_characters(
    text: str,
) -> int:
    """Count characters including spaces and punctuation."""

    return len(text)


def count_characters_without_spaces(
    text: str,
) -> int:
    """Count characters excluding all whitespace."""

    return sum(
        1
        for character in text
        if not character.isspace()
    )


def count_sentences(
    text: str,
) -> int:
    """
    Estimate sentence count using punctuation boundaries.

    This is a descriptive heuristic, not a linguistic parser.
    """

    normalized = normalize_text(text)

    if not normalized:
        return 0

    matches = SENTENCE_PATTERN.findall(
        normalized
    )

    if not matches:
        return 1

    return len(matches)


def count_paragraphs(
    text: str,
) -> int:
    """
    Count non-empty text paragraphs separated by blank lines.
    """

    if not text.strip():
        return 0

    paragraphs = re.split(
        r"\n\s*\n",
        text.strip(),
    )

    return sum(
        1
        for paragraph in paragraphs
        if paragraph.strip()
    )


def calculate_text_statistics(
    text: str,
) -> dict[str, Any]:
    """Calculate descriptive text metrics."""

    normalized = normalize_text(
        text
    )

    words = count_words(
        normalized
    )

    characters = count_characters(
        normalized
    )

    sentences = count_sentences(
        normalized
    )

    return {
        "word_count": words,
        "character_count": characters,
        "character_count_without_spaces": (
            count_characters_without_spaces(
                normalized
            )
        ),
        "sentence_count": sentences,
        "average_word_length": (
            round(
                sum(
                    len(word)
                    for word in WORD_PATTERN.findall(
                        normalized
                    )
                ) / words,
                2,
            )
            if words
            else 0.0
        ),
        "average_sentence_length": (
            round(
                words / sentences,
                2,
            )
            if sentences
            else 0.0
        ),
        "paragraph_count": count_paragraphs(
            text
        ),
    }


# ============================================================
# SYLLABLE ESTIMATION
# ============================================================

def estimate_syllables(
    word: str,
) -> int:
    """
    Estimate English syllables.

    This heuristic is used only for approximate English
    readability calculations.

    It is not a dictionary-based syllable counter.
    """

    word = word.lower().strip()

    if not word:
        return 0

    word = re.sub(
        r"[^a-z]",
        "",
        word,
    )

    if not word:
        return 0

    if len(word) <= 3:
        return 1

    vowels = "aeiouy"

    count = 0

    previous_vowel = False

    for character in word:

        is_vowel = character in vowels

        if is_vowel and not previous_vowel:

            count += 1

        previous_vowel = is_vowel

    if (
        word.endswith("e")
        and not word.endswith(("le", "ye"))
        and count > 1
    ):

        count -= 1

    if word.endswith("le"):

        if (
            len(word) > 2
            and word[-3] not in vowels
        ):
            count += 1

    return max(
        count,
        1,
    )


# ============================================================
# READABILITY METRICS
# ============================================================

def calculate_readability(
    text: str,
    *,
    language: str | None = None,
) -> dict[str, Any]:
    """
    Calculate English readability metrics where supported.

    Metrics:
    - Flesch Reading Ease.
    - Flesch-Kincaid Grade Level.

    These are estimates based on heuristic syllable counts.

    For unsupported languages, the formulas are not applied.
    """

    normalized = normalize_text(
        text
    )

    words = WORD_PATTERN.findall(
        normalized
    )

    word_count = len(words)

    sentence_count = count_sentences(
        normalized
    )

    normalized_language = normalize_language(
        language
    )

    result = {
        "language": normalized_language,
        "supported": False,
        "method": None,
        "flesch_reading_ease": None,
        "flesch_kincaid_grade": None,
        "syllable_count_estimated": None,
        "average_syllables_per_word": None,
    }

    if normalized_language not in SUPPORTED_FLESCH_LANGUAGES:

        result["method"] = (
            "not_calculated_unsupported_language"
        )

        return result

    if not word_count or not sentence_count:

        result["method"] = (
            "insufficient_text"
        )

        return result

    syllables = sum(
        estimate_syllables(word)
        for word in words
    )

    average_sentence_length = (
        word_count / sentence_count
    )

    average_syllables = (
        syllables / word_count
    )

    reading_ease = (
        206.835
        - 1.015 * average_sentence_length
        - 84.6 * average_syllables
    )

    grade_level = (
        0.39 * average_sentence_length
        + 11.8 * average_syllables
        - 15.59
    )

    result.update({
        "supported": True,
        "method": (
            "flesch_formulas_with_heuristic_syllable_estimation"
        ),
        "flesch_reading_ease": round(
            reading_ease,
            2,
        ),
        "flesch_kincaid_grade": round(
            grade_level,
            2,
        ),
        "syllable_count_estimated": syllables,
        "average_syllables_per_word": round(
            average_syllables,
            3,
        ),
    })

    return result


# ============================================================
# LANGUAGE DETECTION
# ============================================================

def extract_declared_language(
    soup: BeautifulSoup,
) -> str | None:
    """Extract the HTML lang attribute."""

    html_tag = soup.find("html")

    if not isinstance(html_tag, Tag):
        return None

    value = html_tag.get(
        "lang"
    )

    if value is None:
        return None

    return str(value).strip() or None


def detect_content_language(
    text: str,
    *,
    declared_language: str | None = None,
    minimum_characters: int = 100,
) -> dict[str, Any]:
    """
    Detect language where the optional library is installed.

    Declared language and detected language remain separate.

    A detected value never silently replaces the HTML lang
    declaration.
    """

    declared = normalize_language(
        declared_language
    )

    result = {
        "declared_language": declared_language,
        "normalized_declared_language": declared,
        "detected_language": None,
        "detection_method": None,
        "detection_available": (
            detect_language is not None
        ),
        "language_matches_declaration": None,
    }

    normalized = normalize_text(
        text
    )

    if len(normalized) < minimum_characters:

        result["detection_method"] = (
            "insufficient_text"
        )

        return result

    if detect_language is None:

        result["detection_method"] = (
            "optional_langdetect_not_installed"
        )

        return result

    try:

        detected = detect_language(
            normalized
        )

        result["detected_language"] = detected

        result["detection_method"] = (
            "langdetect"
        )

        if declared:

            result["language_matches_declaration"] = (
                declared == detected
            )

    except Exception as exc:

        result["detection_method"] = (
            "detection_error"
        )

        result["detection_error"] = str(exc)

    return result


# ============================================================
# VISIBILITY CLASSIFICATION
# ============================================================

def is_element_hidden(
    tag: Tag,
) -> bool:
    """
    Detect common HTML and inline-style hidden states.

    Safely handles decomposed BeautifulSoup elements whose
    attrs property may be None.
    """

    current: Any = tag

    while isinstance(current, Tag):

        # BeautifulSoup sets attrs to None when an element
        # has been decomposed. Do not inspect such elements.
        if not isinstance(current.attrs, Mapping):
            return False

        if current.has_attr("hidden"):
            return True

        aria_hidden = str(
            current.get(
                "aria-hidden",
                "",
            )
        ).strip().lower()

        if aria_hidden == "true":
            return True

        if (
            current.name == "input"
            and str(
                current.get(
                    "type",
                    "",
                )
            ).strip().lower() == "hidden"
        ):
            return True

        style = str(
            current.get(
                "style",
                "",
            )
        )

        if any(
            pattern.search(style)
            for pattern in HIDDEN_STYLE_PATTERNS
        ):
            return True

        current = current.parent

    return False


def classify_content_region(
    tag: Tag,
) -> str:
    """
    Classify a text block by its closest semantic region.

    Classification:
    - main
    - article
    - navigation
    - header
    - footer
    - sidebar
    - form
    - generic
    """

    current: Any = tag

    while isinstance(current, Tag):

        role = str(
            current.get(
                "role",
                "",
            )
        ).strip().lower()

        if current.name == "main" or role == "main":
            return "main"

        if current.name == "article":
            return "article"

        if current.name == "nav" or role == "navigation":
            return "navigation"

        if current.name == "header" or role == "banner":
            return "header"

        if current.name == "footer" or role == "contentinfo":
            return "footer"

        if current.name == "aside" or role == "complementary":
            return "sidebar"

        if current.name == "form":
            return "form"

        current = current.parent

    return "generic"


# ============================================================
# TEXT BLOCK EXTRACTION
# ============================================================

@dataclass(slots=True)
class ContentBlock:
    """One extracted text block."""

    occurrence: int

    tag_name: str

    text: str

    normalized_text: str

    character_count: int

    word_count: int

    region: str

    hidden: bool

    source: str

    dom_path: str

    attributes: dict[str, Any] = field(
        default_factory=dict
    )

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def extract_content_blocks(
    soup: BeautifulSoup,
    *,
    source: str,
) -> list[ContentBlock]:
    """
    Extract block-level text occurrences.

    Each DOM block is preserved separately.

    Nested blocks can produce overlapping text. This is
    intentional: the records represent DOM observations,
    not a deduplicated text corpus.
    """

    output = []

    for tag in soup.find_all(
        list(BLOCK_TAGS)
    ):

        raw_text = tag.get_text(
            separator=" ",
            strip=False,
        )

        normalized = normalize_text(
            raw_text
        )

        if not normalized:
            continue

        output.append(
            ContentBlock(
                occurrence=len(output) + 1,
                tag_name=tag.name,
                text=raw_text,
                normalized_text=normalized,
                character_count=len(normalized),
                word_count=count_words(normalized),
                region=classify_content_region(tag),
                hidden=is_element_hidden(tag),
                source=source,
                dom_path=_get_dom_path(tag),
                attributes=_safe_attributes(tag),
            )
        )

    return output


# ============================================================
# VISIBLE TEXT EXTRACTION
# ============================================================

def extract_visible_text(
    soup: BeautifulSoup,
) -> str:
    """
    Extract text from elements not identified as hidden.

    This is an HTML-based visibility approximation.

    It is not a replacement for browser-computed visibility.
    """

    clone = BeautifulSoup(
        str(soup),
        DEFAULT_PARSER,
    )

    for tag in list(
        clone.find_all(True)
    ):

        if not isinstance(tag, Tag):
            continue

        if tag.name in NON_CONTENT_TAGS:

            tag.decompose()
            continue

        if is_element_hidden(tag):

            tag.decompose()

    body = clone.body or clone

    return body.get_text(
        separator="\n",
        strip=True,
    )


def extract_hidden_text(
    soup: BeautifulSoup,
) -> str:
    """
    Extract text within elements identified as hidden.

    Hidden text is kept separate from visible text.
    Only outermost hidden elements are extracted so nested
    hidden elements do not duplicate their parent's text.
    """

    values = []

    for tag in soup.find_all(True):

        if not isinstance(tag, Tag):
            continue

        if tag.name in NON_CONTENT_TAGS:
            continue

        if not is_element_hidden(tag):
            continue

        # Skip this element when an ancestor is already hidden.
        # The outer hidden element already contains its text.
        hidden_ancestor = any(
            isinstance(ancestor, Tag)
            and is_element_hidden(ancestor)
            for ancestor in tag.parents
        )

        if hidden_ancestor:
            continue

        text = normalize_text(
            tag.get_text(
                separator=" ",
                strip=True,
            )
        )

        if text:
            values.append(text)

    return "\n".join(
        dict.fromkeys(values)
    )


# ============================================================
# MAIN CONTENT EXTRACTION
# ============================================================

def _extract_trafilatura(
    html: str,
) -> tuple[str | None, str | None]:
    """
    Attempt Trafilatura main-content extraction.

    Returns:
        extracted_text, error_message
    """

    if trafilatura is None:

        return None, (
            "trafilatura_not_installed"
        )

    try:

        extracted = trafilatura.extract(
            html,
            output_format="txt",
            include_comments=False,
            include_tables=True,
            include_links=False,
            include_images=False,
            favor_precision=False,
            favor_recall=True,
            deduplicate=False,
        )

        if extracted is None:
            return None, None

        normalized = normalize_text(
            extracted
        )

        if not normalized:
            return None, None

        return normalized, None

    except Exception as exc:

        LOGGER.warning(
            "Trafilatura extraction failed: %s",
            exc,
        )

        return None, str(exc)


def _calculate_link_density(
    tag: Tag,
) -> float:
    """Estimate the proportion of text contained in links."""

    total_text = normalize_text(
        tag.get_text(
            separator=" ",
            strip=True,
        )
    )

    if not total_text:
        return 0.0

    linked_text = normalize_text(
        " ".join(
            link.get_text(
                separator=" ",
                strip=True,
            )
            for link in tag.find_all("a")
        )
    )

    return min(
        len(linked_text) / len(total_text),
        1.0,
    )


def _candidate_score(
    tag: Tag,
) -> float:
    """
    Score a potential main-content container.

    This is a fallback heuristic when Trafilatura is
    unavailable or produces no usable content.
    """

    text = normalize_text(
        tag.get_text(
            separator=" ",
            strip=True,
        )
    )

    if not text:
        return float("-inf")

    length = len(text)

    word_count = count_words(text)

    link_density = _calculate_link_density(
        tag
    )

    score = float(length)

    score += min(
        word_count * 2,
        2000,
    )

    score -= (
        link_density * length * 1.5
    )

    if tag.name == "main":
        score += 1500

    elif tag.name == "article":
        score += 1200

    elif tag.name == "section":
        score += 250

    elif tag.name == "div":
        score += 0

    else:
        score -= 500

    role = str(
        tag.get(
            "role",
            "",
        )
    ).lower()

    if role == "main":
        score += 1500

    identifier = str(
        tag.get(
            "id",
            "",
        )
    ).lower()

    classes = " ".join(
        str(item)
        for item in (
            tag.get("class", [])
            if isinstance(tag.get("class", []), list)
            else [tag.get("class", "")]
        )
    ).lower()

    combined = (
        identifier
        + " "
        + classes
    )

    positive_terms = (
        "content",
        "article",
        "main",
        "post",
        "entry",
        "body",
        "story",
    )

    negative_terms = (
        "nav",
        "menu",
        "sidebar",
        "footer",
        "header",
        "breadcrumb",
        "comment",
        "related",
        "advert",
        "social",
        "widget",
    )

    for term in positive_terms:

        if term in combined:
            score += 300

    for term in negative_terms:

        if term in combined:
            score -= 700

    return score


def _fallback_main_content(
    soup: BeautifulSoup,
) -> tuple[str, str | None, float]:
    """
    Extract main content using semantic HTML and heuristics.

    Priority:
    1. main element.
    2. article element.
    3. role=main.
    4. Scored section/div candidates.
    5. Body fallback.

    Returns:
        text, selected_path, confidence.
    """

    semantic_candidates = []

    semantic_candidates.extend(
        soup.find_all("main")
    )

    semantic_candidates.extend(
        soup.find_all("article")
    )

    semantic_candidates.extend(
        soup.find_all(
            attrs={
                "role": "main",
            }
        )
    )

    semantic_candidates = [
        item
        for item in semantic_candidates
        if isinstance(item, Tag)
        and not is_element_hidden(item)
    ]

    if semantic_candidates:

        # Prefer the candidate with the most usable text.
        selected = max(
            semantic_candidates,
            key=lambda item: len(
                normalize_text(
                    item.get_text(
                        separator=" ",
                        strip=True,
                    )
                )
            ),
        )

        text = normalize_text(
            selected.get_text(
                separator="\n",
                strip=True,
            )
        )

        if text:

            confidence = (
                0.90
                if selected.name == "main"
                or selected.get("role") == "main"
                else 0.85
            )

            return (
                text,
                _get_dom_path(selected),
                confidence,
            )

    candidates = []

    for tag in soup.find_all(
        ["div", "section"]
    ):

        if is_element_hidden(tag):
            continue

        text = normalize_text(
            tag.get_text(
                separator=" ",
                strip=True,
            )
        )

        if len(text) < 100:
            continue

        score = _candidate_score(
            tag
        )

        candidates.append(
            (
                score,
                tag,
            )
        )

    if candidates:

        candidates.sort(
            key=lambda item: item[0],
            reverse=True,
        )

        selected = candidates[0][1]

        text = normalize_text(
            selected.get_text(
                separator="\n",
                strip=True,
            )
        )

        return (
            text,
            _get_dom_path(selected),
            0.60,
        )

    body = soup.body or soup

    text = normalize_text(
        body.get_text(
            separator="\n",
            strip=True,
        )
    )

    return (
        text,
        _get_dom_path(body)
        if isinstance(body, Tag)
        else None,
        0.30 if text else 0.0,
    )


def extract_main_content(
    html: str,
    soup: BeautifulSoup,
) -> dict[str, Any]:
    """
    Extract main content using Trafilatura where available.

    Falls back to semantic HTML and a scored container
    selection when Trafilatura is unavailable or unsuccessful.

    The selected method and confidence are recorded.
    """

    extracted, error = _extract_trafilatura(
        html
    )

    if extracted:

        return {
            "text": extracted,
            "method": "trafilatura",
            "dom_path": None,
            "confidence": 0.85,
            "fallback_used": False,
            "error": error,
        }

    fallback_text, dom_path, confidence = (
        _fallback_main_content(
            soup
        )
    )

    return {
        "text": fallback_text,
        "method": "semantic_and_heuristic_fallback",
        "dom_path": dom_path,
        "confidence": confidence,
        "fallback_used": True,
        "error": error,
    }


# ============================================================
# TEXT REGION EXTRACTION
# ============================================================

def extract_region_text(
    soup: BeautifulSoup,
    region: str,
) -> str:
    """
    Extract text for a semantic region.

    Supported:
    - navigation
    - header
    - footer
    - sidebar
    """

    values = []

    for tag in soup.find_all(True):

        if not isinstance(tag, Tag):
            continue

        if tag.name in NON_CONTENT_TAGS:
            continue

        if is_element_hidden(tag):
            continue

        if classify_content_region(tag) != region:
            continue

        text = normalize_text(
            tag.get_text(
                separator=" ",
                strip=True,
            )
        )

        if text:
            values.append(text)

    return "\n".join(
        dict.fromkeys(values)
    )


# ============================================================
# TEXT-TO-HTML RATIO
# ============================================================

def calculate_text_html_ratio(
    html: str,
    visible_text: str,
) -> dict[str, Any]:
    """
    Calculate visible-text-to-HTML ratio.

    Formula:

        visible text characters / HTML source characters * 100

    This is a descriptive metric, not a Google ranking factor.
    """

    html_length = len(html)

    visible_length = len(
        normalize_text(
            visible_text
        )
    )

    ratio = (
        visible_length / html_length * 100
        if html_length
        else 0.0
    )

    return {
        "visible_text_characters": visible_length,
        "html_source_characters": html_length,
        "ratio_percent": round(
            ratio,
            4,
        ),
        "method": (
            "visible_text_characters_divided_by_html_source_characters"
        ),
    }


# ============================================================
# CONTENT MODELS
# ============================================================

@dataclass(slots=True)
class ContentDiagnostic:
    """One content extraction diagnostic."""

    category: str

    message: str

    source: str

    severity: str = "info"

    field_name: str | None = None

    details: dict[str, Any] = field(
        default_factory=dict
    )

    timestamp: str = field(
        default_factory=utc_now
    )

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(slots=True)
class ContentHTMLResult:
    """Content extraction from one HTML representation."""

    source: str

    html_available: bool

    html_bytes: int = 0

    visible_text: str = ""

    main_content_text: str = ""

    hidden_text: str = ""

    navigation_text: str = ""

    header_text: str = ""

    footer_text: str = ""

    sidebar_text: str = ""

    text_blocks: list[ContentBlock] = field(
        default_factory=list
    )

    visible_statistics: dict[str, Any] = field(
        default_factory=dict
    )

    main_content_statistics: dict[str, Any] = field(
        default_factory=dict
    )

    hidden_statistics: dict[str, Any] = field(
        default_factory=dict
    )

    readability: dict[str, Any] = field(
        default_factory=dict
    )

    language: dict[str, Any] = field(
        default_factory=dict
    )

    text_html_ratio: dict[str, Any] = field(
        default_factory=dict
    )

    content_hash: str | None = None

    main_content_hash: str | None = None

    extraction_method: str | None = None

    extraction_confidence: float = 0.0

    extraction_dom_path: str | None = None

    fallback_used: bool = False

    content_exceeds_excel_cell_limit: bool = False

    content_exceeds_large_content_threshold: bool = False

    diagnostics: list[ContentDiagnostic] = field(
        default_factory=list
    )

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(slots=True)
class ContentSummary:
    """Convenience content metrics for the Pages dataset."""

    visible_word_count: int = 0

    visible_character_count: int = 0

    visible_paragraph_count: int = 0

    visible_sentence_count: int = 0

    main_content_word_count: int = 0

    main_content_character_count: int = 0

    main_content_paragraph_count: int = 0

    main_content_sentence_count: int = 0

    hidden_word_count: int = 0

    hidden_character_count: int = 0

    text_html_ratio_percent: float = 0.0

    content_hash: str | None = None

    main_content_hash: str | None = None

    declared_language: str | None = None

    detected_language: str | None = None

    extraction_method: str | None = None

    extraction_confidence: float = 0.0

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(slots=True)
class ContentPageData:
    """Complete content extraction result for a page."""

    page_url: str

    extracted_at: str

    source: ContentHTMLResult

    rendered: ContentHTMLResult | None = None

    summary: ContentSummary = field(
        default_factory=ContentSummary
    )

    source_rendered_differences: dict[
        str,
        Any
    ] = field(default_factory=dict)

    diagnostics: list[
        ContentDiagnostic
    ] = field(default_factory=list)

    extraction_status: str = "complete"

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


# ============================================================
# DIAGNOSTICS
# ============================================================

def generate_content_diagnostics(
    result: ContentHTMLResult,
    *,
    min_main_content_words: int = (
        DEFAULT_MIN_MAIN_CONTENT_WORDS
    ),
    large_content_threshold: int = (
        DEFAULT_LARGE_CONTENT_THRESHOLD
    ),
) -> list[ContentDiagnostic]:
    """
    Generate descriptive extraction diagnostics.

    Thin-content observations are not final SEO verdicts.
    """

    diagnostics = []

    if not result.html_available:

        diagnostics.append(
            ContentDiagnostic(
                category="html_unavailable",
                message=(
                    "HTML was unavailable for content extraction."
                ),
                source=result.source,
                severity="warning",
            )
        )

        return diagnostics

    visible_words = result.visible_statistics.get(
        "word_count",
        0,
    )

    main_words = result.main_content_statistics.get(
        "word_count",
        0,
    )

    if not result.visible_text:

        diagnostics.append(
            ContentDiagnostic(
                category="empty_visible_content",
                message=(
                    "No visible text was extracted."
                ),
                source=result.source,
                severity="warning",
            )
        )

    if not result.main_content_text:

        diagnostics.append(
            ContentDiagnostic(
                category="main_content_unavailable",
                message=(
                    "No main content could be identified."
                ),
                source=result.source,
                severity="warning",
            )
        )

    if (
        result.main_content_text
        and main_words < min_main_content_words
    ):

        diagnostics.append(
            ContentDiagnostic(
                category="low_main_content_word_count",
                message=(
                    "Main content contains fewer words than the configured descriptive threshold."
                ),
                source=result.source,
                severity="info",
                details={
                    "word_count": main_words,
                    "threshold": min_main_content_words,
                },
            )
        )

    if visible_words == 0 and result.hidden_text:

        diagnostics.append(
            ContentDiagnostic(
                category="hidden_text_without_visible_text",
                message=(
                    "Hidden text was identified but no visible text was extracted."
                ),
                source=result.source,
                severity="warning",
            )
        )

    if result.fallback_used:

        diagnostics.append(
            ContentDiagnostic(
                category="main_content_fallback_used",
                message=(
                    "Main content was extracted using the fallback method."
                ),
                source=result.source,
                severity="info",
                details={
                    "method": result.extraction_method,
                    "confidence": result.extraction_confidence,
                },
            )
        )

    if result.extraction_confidence < 0.5:

        diagnostics.append(
            ContentDiagnostic(
                category="low_extraction_confidence",
                message=(
                    "Main content extraction confidence is low."
                ),
                source=result.source,
                severity="warning",
                details={
                    "confidence": result.extraction_confidence,
                },
            )
        )

    if result.content_exceeds_excel_cell_limit:

        diagnostics.append(
            ContentDiagnostic(
                category="excel_cell_limit_exceeded",
                message=(
                    "One or more extracted content fields exceed Excel's per-cell character limit."
                ),
                source=result.source,
                severity="warning",
            )
        )

    if result.content_exceeds_large_content_threshold:

        diagnostics.append(
            ContentDiagnostic(
                category="large_content",
                message=(
                    "Extracted content exceeds the configured large-content threshold. Preserve it in a companion artifact during reporting."
                ),
                source=result.source,
                severity="info",
                details={
                    "threshold": large_content_threshold,
                },
            )
        )

    if not result.language.get(
        "normalized_declared_language"
    ):

        diagnostics.append(
            ContentDiagnostic(
                category="missing_html_language",
                message=(
                    "No HTML language declaration was found."
                ),
                source=result.source,
                severity="info",
            )
        )

    return diagnostics


# ============================================================
# SINGLE HTML CONTENT EXTRACTION
# ============================================================

def extract_html_content(
    html: str | bytes | None,
    *,
    source: str = "source_html",
    parser: str = DEFAULT_PARSER,
    large_content_threshold: int = (
        DEFAULT_LARGE_CONTENT_THRESHOLD
    ),
    min_main_content_words: int = (
        DEFAULT_MIN_MAIN_CONTENT_WORDS
    ),
    minimum_language_characters: int = 100,
) -> ContentHTMLResult:
    """
    Extract visible, main and hidden content from one HTML page.

    Parameters:
        html:
            HTML string or bytes.

        source:
            source_html or rendered_html.

        parser:
            BeautifulSoup parser.

        large_content_threshold:
            Character threshold for large-content diagnostics.

        min_main_content_words:
            Descriptive threshold for main content.

        minimum_language_characters:
            Minimum text length for optional language detection.

    Returns:
        ContentHTMLResult.
    """

    if source not in {
        "source_html",
        "rendered_html",
    }:

        raise ValueError(
            "source must be source_html or rendered_html."
        )

    html_value = _extract_html(
        html
    )

    if html_value is None:

        result = ContentHTMLResult(
            source=source,
            html_available=False,
        )

        result.diagnostics = (
            generate_content_diagnostics(
                result,
                min_main_content_words=min_main_content_words,
                large_content_threshold=large_content_threshold,
            )
        )

        return result

    result = ContentHTMLResult(
        source=source,
        html_available=True,
        html_bytes=len(
            html_value.encode(
                "utf-8",
                errors="replace",
            )
        ),
    )

    # --------------------------------------------------------
    # Parse HTML
    # --------------------------------------------------------

    try:

        soup = BeautifulSoup(
            html_value,
            parser,
        )

    except Exception as exc:

        result.html_available = False

        result.diagnostics.append(
            ContentDiagnostic(
                category="html_parse_error",
                message=str(exc),
                source=source,
                severity="error",
            )
        )

        return result

    # --------------------------------------------------------
    # Extract text regions
    # --------------------------------------------------------

    result.visible_text = extract_visible_text(
        soup
    )

    result.hidden_text = extract_hidden_text(
        soup
    )

    result.navigation_text = extract_region_text(
        soup,
        "navigation",
    )

    result.header_text = extract_region_text(
        soup,
        "header",
    )

    result.footer_text = extract_region_text(
        soup,
        "footer",
    )

    result.sidebar_text = extract_region_text(
        soup,
        "sidebar",
    )

    # --------------------------------------------------------
    # Main content
    # --------------------------------------------------------

    main = extract_main_content(
        html_value,
        soup,
    )

    result.main_content_text = main["text"]

    result.extraction_method = main["method"]

    result.extraction_confidence = main["confidence"]

    result.extraction_dom_path = main["dom_path"]

    result.fallback_used = main["fallback_used"]

    # --------------------------------------------------------
    # Text blocks
    # --------------------------------------------------------

    result.text_blocks = extract_content_blocks(
        soup,
        source=source,
    )

    # --------------------------------------------------------
    # Statistics
    # --------------------------------------------------------

    result.visible_statistics = (
        calculate_text_statistics(
            result.visible_text
        )
    )

    result.main_content_statistics = (
        calculate_text_statistics(
            result.main_content_text
        )
    )

    result.hidden_statistics = (
        calculate_text_statistics(
            result.hidden_text
        )
    )

    # --------------------------------------------------------
    # Language
    # --------------------------------------------------------

    declared_language = extract_declared_language(
        soup
    )

    result.language = detect_content_language(
        result.main_content_text
        or result.visible_text,
        declared_language=declared_language,
        minimum_characters=minimum_language_characters,
    )

    # --------------------------------------------------------
    # Readability
    # --------------------------------------------------------

    language = (
        result.language.get(
            "normalized_declared_language"
        )
        or result.language.get(
            "detected_language"
        )
    )

    result.readability = calculate_readability(
        result.main_content_text
        or result.visible_text,
        language=language,
    )

    # --------------------------------------------------------
    # Text-to-HTML ratio
    # --------------------------------------------------------

    result.text_html_ratio = (
        calculate_text_html_ratio(
            html_value,
            result.visible_text,
        )
    )

    # --------------------------------------------------------
    # Content hashes
    # --------------------------------------------------------

    result.content_hash = sha256_text(
        normalize_text(
            result.visible_text
        )
    )

    result.main_content_hash = sha256_text(
        normalize_text(
            result.main_content_text
        )
    )

    # --------------------------------------------------------
    # Excel and large-content handling flags
    # --------------------------------------------------------

    excel_cell_limit = 32767

    result.content_exceeds_excel_cell_limit = any(
        len(value) > excel_cell_limit
        for value in (
            result.visible_text,
            result.main_content_text,
            result.hidden_text,
        )
    )

    result.content_exceeds_large_content_threshold = any(
        len(value) > large_content_threshold
        for value in (
            result.visible_text,
            result.main_content_text,
        )
    )

    # --------------------------------------------------------
    # Diagnostics
    # --------------------------------------------------------

    result.diagnostics = (
        generate_content_diagnostics(
            result,
            min_main_content_words=min_main_content_words,
            large_content_threshold=large_content_threshold,
        )
    )

    return result


# ============================================================
# SOURCE / RENDERED COMPARISON
# ============================================================

def _compare_text(
    source_text: str,
    rendered_text: str,
) -> dict[str, Any]:
    """Compare normalized source and rendered text."""

    source_normalized = normalize_text(
        source_text
    )

    rendered_normalized = normalize_text(
        rendered_text
    )

    return {
        "source_character_count": len(
            source_normalized
        ),
        "rendered_character_count": len(
            rendered_normalized
        ),
        "source_word_count": count_words(
            source_normalized
        ),
        "rendered_word_count": count_words(
            rendered_normalized
        ),
        "source_hash": sha256_text(
            source_normalized
        ),
        "rendered_hash": sha256_text(
            rendered_normalized
        ),
        "changed": (
            source_normalized != rendered_normalized
        ),
    }


def compare_content(
    source: ContentHTMLResult,
    rendered: ContentHTMLResult,
) -> dict[str, Any]:
    """
    Compare source and rendered content.

    Preserves separate text observations and reports differences.
    """

    return {
        "source_html_available": source.html_available,
        "rendered_html_available": rendered.html_available,
        "visible_text": _compare_text(
            source.visible_text,
            rendered.visible_text,
        ),
        "main_content": _compare_text(
            source.main_content_text,
            rendered.main_content_text,
        ),
        "hidden_text": _compare_text(
            source.hidden_text,
            rendered.hidden_text,
        ),
        "visible_word_count_difference": (
            rendered.visible_statistics.get(
                "word_count",
                0,
            )
            - source.visible_statistics.get(
                "word_count",
                0,
            )
        ),
        "main_content_word_count_difference": (
            rendered.main_content_statistics.get(
                "word_count",
                0,
            )
            - source.main_content_statistics.get(
                "word_count",
                0,
            )
        ),
        "source_method": source.extraction_method,
        "rendered_method": rendered.extraction_method,
        "source_confidence": source.extraction_confidence,
        "rendered_confidence": rendered.extraction_confidence,
    }


# ============================================================
# SUMMARY
# ============================================================

def build_content_summary(
    result: ContentHTMLResult,
) -> ContentSummary:
    """Build convenient page-level content metrics."""

    visible = result.visible_statistics

    main = result.main_content_statistics

    hidden = result.hidden_statistics

    return ContentSummary(
        visible_word_count=visible.get(
            "word_count",
            0,
        ),
        visible_character_count=visible.get(
            "character_count",
            0,
        ),
        visible_paragraph_count=visible.get(
            "paragraph_count",
            0,
        ),
        visible_sentence_count=visible.get(
            "sentence_count",
            0,
        ),
        main_content_word_count=main.get(
            "word_count",
            0,
        ),
        main_content_character_count=main.get(
            "character_count",
            0,
        ),
        main_content_paragraph_count=main.get(
            "paragraph_count",
            0,
        ),
        main_content_sentence_count=main.get(
            "sentence_count",
            0,
        ),
        hidden_word_count=hidden.get(
            "word_count",
            0,
        ),
        hidden_character_count=hidden.get(
            "character_count",
            0,
        ),
        text_html_ratio_percent=(
            result.text_html_ratio.get(
                "ratio_percent",
                0.0,
            )
        ),
        content_hash=result.content_hash,
        main_content_hash=result.main_content_hash,
        declared_language=result.language.get(
            "declared_language"
        ),
        detected_language=result.language.get(
            "detected_language"
        ),
        extraction_method=result.extraction_method,
        extraction_confidence=result.extraction_confidence,
    )


# ============================================================
# MAIN EXTRACTOR
# ============================================================

class ContentExtractor:
    """
    Extract content from source and rendered HTML.

    Supported input:

        html:
            Original HTML string or bytes.

        response:
            F023 FetchResult or compatible object.

        rendered:
            F025 RenderResult or compatible object.

        rendered_html:
            Direct rendered HTML.

    Source and rendered observations remain separate.
    """

    def __init__(
        self,
        *,
        parser: str = DEFAULT_PARSER,
        large_content_threshold: int = (
            DEFAULT_LARGE_CONTENT_THRESHOLD
        ),
        min_main_content_words: int = (
            DEFAULT_MIN_MAIN_CONTENT_WORDS
        ),
        minimum_language_characters: int = 100,
    ) -> None:

        if not isinstance(parser, str) or not parser.strip():

            raise ValueError(
                "parser must be a non-empty string."
            )

        if large_content_threshold <= 0:

            raise ValueError(
                "large_content_threshold must be positive."
            )

        if min_main_content_words < 0:

            raise ValueError(
                "min_main_content_words cannot be negative."
            )

        if minimum_language_characters < 0:

            raise ValueError(
                "minimum_language_characters cannot be negative."
            )

        self.parser = parser.strip()

        self.large_content_threshold = (
            large_content_threshold
        )

        self.min_main_content_words = (
            min_main_content_words
        )

        self.minimum_language_characters = (
            minimum_language_characters
        )

    def extract(
        self,
        *,
        page_url: str | None = None,
        html: str | bytes | None = None,
        response: Any = None,
        rendered: Any = None,
        rendered_html: str | bytes | None = None,
    ) -> ContentPageData:
        """
        Extract complete page content.

        Source and rendered HTML are processed independently.
        """

        extracted_at = utc_now()

        # ----------------------------------------------------
        # Source HTML
        # ----------------------------------------------------

        source_html = _extract_html(
            html
        )

        if source_html is None:

            source_html = _extract_html(
                response
            )

        if page_url is None:

            page_url = _get_value(
                response,
                "final_url",
                "url",
                "requested_url",
            )

        source_result = extract_html_content(
            source_html,
            source="source_html",
            parser=self.parser,
            large_content_threshold=(
                self.large_content_threshold
            ),
            min_main_content_words=(
                self.min_main_content_words
            ),
            minimum_language_characters=(
                self.minimum_language_characters
            ),
        )

        # ----------------------------------------------------
        # Rendered HTML
        # ----------------------------------------------------

        rendered_source = _extract_html(
            rendered_html
        )

        if rendered_source is None:

            rendered_source = _extract_html(
                rendered
            )

        rendered_result = None

        differences = {
            "available": False,
            "reason": (
                "Rendered HTML was not supplied."
            ),
        }

        if rendered_source is not None:

            rendered_result = extract_html_content(
                rendered_source,
                source="rendered_html",
                parser=self.parser,
                large_content_threshold=(
                    self.large_content_threshold
                ),
                min_main_content_words=(
                    self.min_main_content_words
                ),
                minimum_language_characters=(
                    self.minimum_language_characters
                ),
            )

            differences = compare_content(
                source_result,
                rendered_result,
            )

        # ----------------------------------------------------
        # Summary
        # ----------------------------------------------------

        summary = build_content_summary(
            source_result
        )

        # ----------------------------------------------------
        # Combined diagnostics
        # ----------------------------------------------------

        diagnostics = list(
            source_result.diagnostics
        )

        if rendered_result is not None:

            diagnostics.extend(
                rendered_result.diagnostics
            )

            if differences.get(
                "visible_text",
                {},
            ).get("changed"):

                diagnostics.append(
                    ContentDiagnostic(
                        category="rendered_visible_text_difference",
                        message=(
                            "Visible text differs between source and rendered HTML."
                        ),
                        source="combined",
                        severity="info",
                    )
                )

            if differences.get(
                "main_content",
                {},
            ).get("changed"):

                diagnostics.append(
                    ContentDiagnostic(
                        category="rendered_main_content_difference",
                        message=(
                            "Main content differs between source and rendered HTML."
                        ),
                        source="combined",
                        severity="info",
                    )
                )

        # ----------------------------------------------------
        # Extraction status
        # ----------------------------------------------------

        if not source_result.html_available:

            extraction_status = "partial"

        elif diagnostics:

            extraction_status = "complete_with_diagnostics"

        else:

            extraction_status = "complete"

        return ContentPageData(
            page_url=str(page_url or ""),
            extracted_at=extracted_at,
            source=source_result,
            rendered=rendered_result,
            summary=summary,
            source_rendered_differences=differences,
            diagnostics=diagnostics,
            extraction_status=extraction_status,
        )


# ============================================================
# PUBLIC CONVENIENCE FUNCTIONS
# ============================================================

def extract_page_content(
    *,
    page_url: str | None = None,
    html: str | bytes | None = None,
    response: Any = None,
    rendered: Any = None,
    rendered_html: str | bytes | None = None,
    parser: str = DEFAULT_PARSER,
    large_content_threshold: int = (
        DEFAULT_LARGE_CONTENT_THRESHOLD
    ),
    min_main_content_words: int = (
        DEFAULT_MIN_MAIN_CONTENT_WORDS
    ),
) -> ContentPageData:
    """
    Extract page content.

    Example:

        result = extract_page_content(
            page_url="https://example.com/",
            html=html,
        )

        print(result.summary.visible_word_count)

        print(
            result.summary.main_content_word_count
        )

        print(
            result.source.main_content_text
        )

        print(
            result.source.readability
        )

        print(
            result.source.content_hash
        )
    """

    extractor = ContentExtractor(
        parser=parser,
        large_content_threshold=(
            large_content_threshold
        ),
        min_main_content_words=(
            min_main_content_words
        ),
    )

    return extractor.extract(
        page_url=page_url,
        html=html,
        response=response,
        rendered=rendered,
        rendered_html=rendered_html,
    )


def extract_content_from_html(
    html: str | bytes,
    *,
    source: str = "source_html",
    parser: str = DEFAULT_PARSER,
) -> ContentHTMLResult:
    """Extract content from one HTML representation."""

    return extract_html_content(
        html,
        source=source,
        parser=parser,
    )


# ============================================================
# PUBLIC EXPORTS
# ============================================================

__all__ = [
    "ContentBlock",
    "ContentDiagnostic",
    "ContentHTMLResult",
    "ContentSummary",
    "ContentPageData",
    "ContentExtractor",
    "extract_page_content",
    "extract_content_from_html",
    "extract_html_content",
    "extract_visible_text",
    "extract_hidden_text",
    "extract_main_content",
    "extract_region_text",
    "extract_content_blocks",
    "extract_heading_text",
    "normalize_text",
    "normalize_language",
    "count_words",
    "count_characters",
    "count_characters_without_spaces",
    "count_sentences",
    "count_paragraphs",
    "calculate_text_statistics",
    "calculate_readability",
    "estimate_syllables",
    "detect_content_language",
    "extract_declared_language",
    "calculate_text_html_ratio",
    "sha256_text",
    "is_element_hidden",
    "classify_content_region",
    "compare_content",
    "build_content_summary",
    "generate_content_diagnostics",
    "utc_now",
]
