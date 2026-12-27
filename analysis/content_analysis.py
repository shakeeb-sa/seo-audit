
"""
SEO Auditor - Content Analysis Engine.

File: analysis/content_analysis.py
Module: F043

Responsibilities:
- Analyze content length and structure.
- Calculate readability metrics.
- Identify configurable thin-content indicators.
- Calculate text-to-HTML ratio where source data is available.
- Analyze configured keyword and phrase frequency.
- Calculate bounded inter-page content similarity.
- Preserve extracted content and source evidence.
- Report unsupported metrics and incomplete analysis.
- Produce structured, export-ready analysis records.

Design principles:
- Analysis only: no crawling or HTTP requests.
- Never modify original extracted page records.
- Never treat missing content as zero-quality content.
- Clearly distinguish observed and calculated values.
- English readability formulas are not language-neutral.
- Similarity comparisons are bounded for large crawls.
- Thresholds are configurable rather than presented as
  universal search-engine ranking requirements.

Dependencies:
- Python standard library only.

Integration:
- Input: extraction/content.py and extraction/page_data.py datasets.
- Complement: analysis/duplicates.py.
- Output: normalized findings for storage and reporting.
"""

from __future__ import annotations

import hashlib
import logging
import math
import re

from collections import Counter, defaultdict
from dataclasses import asdict, dataclass, field
from itertools import combinations
from typing import Any, Iterable, Mapping, Sequence


LOGGER = logging.getLogger(__name__)


# ============================================================
# CONSTANTS
# ============================================================

CONTENT_ANALYSIS_SCHEMA_VERSION = "1.0"

DEFAULT_MIN_WORDS = 300

DEFAULT_THIN_CONTENT_WORDS = 150

DEFAULT_LONG_CONTENT_WORDS = 2500

DEFAULT_MAX_CONTENT_CHARS = 500_000

DEFAULT_SHINGLE_SIZE = 5

DEFAULT_SIMILARITY_THRESHOLD = 0.85

DEFAULT_MAX_SIMILARITY_PAIRS = 20_000

DEFAULT_MAX_SIMILARITY_PAGES = 1_000

DEFAULT_MAX_SHINGLES_PER_PAGE = 15_000

DEFAULT_TOP_KEYWORDS = 20

WORD_PATTERN = re.compile(
    r"\b[\w]+(?:['’][\w]+)?\b",
    re.UNICODE,
)

SENTENCE_PATTERN = re.compile(
    r"[.!?]+(?:[\"'”’)\]]*)?(?=\s|$)",
)

PARAGRAPH_PATTERN = re.compile(
    r"\n\s*\n+"
)

HTML_TAG_PATTERN = re.compile(
    r"<[^>]+>"
)

WHITESPACE_PATTERN = re.compile(
    r"\s+"
)

DEFAULT_THRESHOLDS = {
    "minimum_words": DEFAULT_MIN_WORDS,
    "thin_content_words": DEFAULT_THIN_CONTENT_WORDS,
    "long_content_words": DEFAULT_LONG_CONTENT_WORDS,
    "minimum_paragraphs": 2,
    "maximum_average_sentence_words": 35,
    "minimum_average_sentence_words": 5,
    "minimum_text_html_ratio": 0.10,
}


# ============================================================
# GENERAL HELPERS
# ============================================================

def normalize_text(
    value: Any,
) -> str:
    """Normalize whitespace while preserving original source data."""

    if value is None:
        return ""

    return WHITESPACE_PATTERN.sub(
        " ",
        str(value),
    ).strip()


def normalize_comparison_text(
    value: Any,
) -> str:
    """Normalize text for comparisons."""

    return normalize_text(
        value
    ).casefold()


def get_value(
    obj: Any,
    *names: str,
    default: Any = None,
) -> Any:
    """Read values from dictionaries or Python objects."""

    if isinstance(obj, Mapping):

        for name in names:

            if name in obj:

                value = obj[name]

                if value is not None:
                    return value

    for name in names:

        try:

            value = getattr(
                obj,
                name,
            )

            if value is not None:
                return value

        except (
            AttributeError,
            TypeError,
        ):
            continue

    return default


def stable_hash(
    value: str,
) -> str:
    """Return deterministic SHA-256 digest."""

    return hashlib.sha256(
        value.encode(
            "utf-8",
            errors="replace",
        )
    ).hexdigest()


def safe_float(
    value: Any,
    *,
    default: float | None = None,
) -> float | None:

    if value is None:
        return default

    try:

        result = float(value)

        if not math.isfinite(result):
            return default

        return result

    except (
        ValueError,
        TypeError,
        OverflowError,
    ):

        return default


def safe_int(
    value: Any,
    *,
    default: int | None = None,
) -> int | None:

    if value is None:
        return default

    try:
        return int(value)

    except (
        ValueError,
        TypeError,
        OverflowError,
    ):

        return default


def round_metric(
    value: float | None,
    digits: int = 2,
) -> float | None:

    if value is None:
        return None

    if not math.isfinite(value):
        return None

    return round(
        value,
        digits,
    )


# ============================================================
# WORD AND SENTENCE ANALYSIS
# ============================================================

def extract_words(
    text: str,
) -> list[str]:
    """Extract normalized word tokens."""

    return [
        item.casefold()
        for item in WORD_PATTERN.findall(text)
    ]


def count_sentences(
    text: str,
) -> int:
    """
    Estimate sentence count.

    This is a heuristic. Abbreviations, headings and unusual
    punctuation can affect sentence boundaries.
    """

    if not normalize_text(text):
        return 0

    sentences = [
        item.strip()
        for item in re.split(
            r"(?<=[.!?])\s+",
            normalize_text(text),
        )
        if item.strip()
    ]

    return len(sentences)


def split_paragraphs(
    text: str,
) -> list[str]:
    """Split text into non-empty paragraphs."""

    if not text:
        return []

    paragraphs = []

    for item in PARAGRAPH_PATTERN.split(
        text.strip()
    ):

        cleaned = normalize_text(
            item
        )

        if cleaned:
            paragraphs.append(
                cleaned
            )

    # Extractors sometimes provide HTML-like line breaks
    # or already-separated paragraph records.

    return paragraphs


def count_characters(
    text: str,
) -> int:

    return len(text)


def count_words(
    text: str,
) -> int:

    return len(
        extract_words(text)
    )


# ============================================================
# SYLLABLE ESTIMATION
# ============================================================

def estimate_syllables(
    word: str,
) -> int:
    """
    Estimate English syllables using a heuristic.

    This is not a phonetic dictionary.
    It should not be treated as an exact linguistic count.
    """

    word = re.sub(
        r"[^a-z]",
        "",
        word.casefold(),
    )

    if not word:
        return 0

    if len(word) <= 3:
        return 1

    vowels = "aeiouy"

    count = 0

    previous_vowel = False

    for char in word:

        is_vowel = char in vowels

        if is_vowel and not previous_vowel:
            count += 1

        previous_vowel = is_vowel

    if (
        word.endswith("e")
        and not word.endswith(("le", "ye"))
        and count > 1
    ):

        count -= 1

    if word.endswith("es") and count > 1:

        if not word.endswith(("ses", "xes", "zes")):
            count -= 1

    return max(
        count,
        1,
    )


def estimate_total_syllables(
    words: Sequence[str],
) -> int:

    return sum(
        estimate_syllables(word)
        for word in words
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
    Calculate English-oriented readability estimates.

    Metrics:
    - Flesch Reading Ease.
    - Flesch-Kincaid Grade Level.
    - Gunning Fog Index.
    - Average sentence length.
    - Average syllables per word.

    Unsupported languages return unavailable metrics.

    These metrics are descriptive estimates, not ranking factors.
    """

    language_code = (
        normalize_text(language).casefold()
        if language
        else None
    )

    result = {
        "language": language_code,
        "language_supported": False,
        "metric_language": "English",
        "flesch_reading_ease": None,
        "flesch_kincaid_grade": None,
        "gunning_fog_index": None,
        "average_sentence_length": None,
        "average_syllables_per_word": None,
        "sentence_count": 0,
        "word_count": 0,
        "syllable_count": None,
        "complex_word_count": None,
        "availability_reason": None,
    }

    if language_code not in {
        "en",
        "eng",
        "english",
        "en-us",
        "en-gb",
    }:

        result["availability_reason"] = (
            "English readability formulas were not calculated "
            "because the supplied language is missing or unsupported."
        )

        return result

    words = extract_words(
        text
    )

    word_count = len(words)

    sentence_count = count_sentences(
        text
    )

    result["language_supported"] = True

    result["word_count"] = word_count

    result["sentence_count"] = sentence_count

    if not word_count:

        result["availability_reason"] = (
            "No words were available for readability analysis."
        )

        return result

    if not sentence_count:

        result["availability_reason"] = (
            "No reliable sentence boundaries were detected."
        )

        return result

    syllable_count = estimate_total_syllables(
        words
    )

    complex_word_count = sum(
        1
        for word in words
        if estimate_syllables(word) >= 3
    )

    average_sentence_length = (
        word_count / sentence_count
    )

    average_syllables = (
        syllable_count / word_count
    )

    flesch_reading_ease = (
        206.835
        - 1.015 * average_sentence_length
        - 84.6 * average_syllables
    )

    flesch_kincaid_grade = (
        0.39 * average_sentence_length
        + 11.8 * average_syllables
        - 15.59
    )

    complex_word_percentage = (
        complex_word_count / word_count
    ) * 100

    gunning_fog = 0.4 * (
        average_sentence_length
        + complex_word_percentage
    )

    result.update(
        {
            "flesch_reading_ease": round_metric(
                flesch_reading_ease
            ),
            "flesch_kincaid_grade": round_metric(
                flesch_kincaid_grade
            ),
            "gunning_fog_index": round_metric(
                gunning_fog
            ),
            "average_sentence_length": round_metric(
                average_sentence_length
            ),
            "average_syllables_per_word": round_metric(
                average_syllables
            ),
            "syllable_count": syllable_count,
            "complex_word_count": complex_word_count,
            "availability_reason": None,
        }
    )

    return result


# ============================================================
# CONTENT STRUCTURE METRICS
# ============================================================

def analyze_content_structure(
    text: str,
) -> dict[str, Any]:

    words = extract_words(
        text
    )

    paragraphs = split_paragraphs(
        text
    )

    sentences = count_sentences(
        text
    )

    word_count = len(words)

    paragraph_word_counts = [
        count_words(item)
        for item in paragraphs
    ]

    average_paragraph_words = (
        sum(paragraph_word_counts) / len(paragraph_word_counts)
        if paragraph_word_counts
        else None
    )

    average_sentence_words = (
        word_count / sentences
        if sentences
        else None
    )

    return {
        "word_count": word_count,
        "character_count": count_characters(text),
        "character_count_without_whitespace": len(
            re.sub(
                r"\s",
                "",
                text,
            )
        ),
        "paragraph_count": len(paragraphs),
        "sentence_count": sentences,
        "average_paragraph_words": round_metric(
            average_paragraph_words
        ),
        "average_sentence_words": round_metric(
            average_sentence_words
        ),
        "shortest_paragraph_words": (
            min(paragraph_word_counts)
            if paragraph_word_counts
            else None
        ),
        "longest_paragraph_words": (
            max(paragraph_word_counts)
            if paragraph_word_counts
            else None
        ),
    }


# ============================================================
# TEXT-TO-HTML RATIO
# ============================================================

def calculate_text_html_ratio(
    text: str,
    *,
    html_source: str | None = None,
    html_bytes: int | None = None,
) -> dict[str, Any]:
    """
    Calculate text-to-HTML ratio.

    Preferred denominator:
        Length of original HTML source.

    Alternative denominator:
        Available HTML response bytes.

    The metric is not calculated if no reliable denominator exists.
    """

    text_size = len(
        text.encode(
            "utf-8",
            errors="replace",
        )
    )

    source = html_source

    denominator = None

    source_type = None

    if source:

        denominator = len(
            source.encode(
                "utf-8",
                errors="replace",
            )
        )

        source_type = "html_source_bytes"

    elif html_bytes is not None:

        denominator = safe_int(
            html_bytes
        )

        source_type = "html_response_bytes"

    if (
        denominator is None
        or denominator <= 0
    ):

        return {
            "text_bytes": text_size,
            "html_bytes": denominator,
            "text_html_ratio": None,
            "text_html_percentage": None,
            "source": None,
            "available": False,
            "reason": (
                "HTML source size was unavailable or invalid."
            ),
        }

    ratio = text_size / denominator

    return {
        "text_bytes": text_size,
        "html_bytes": denominator,
        "text_html_ratio": round_metric(
            ratio,
            6,
        ),
        "text_html_percentage": round_metric(
            ratio * 100,
        ),
        "source": source_type,
        "available": True,
        "reason": None,
    }


# ============================================================
# KEYWORD AND PHRASE ANALYSIS
# ============================================================

def analyze_keywords(
    text: str,
    keywords: Iterable[str],
    *,
    top_n: int = DEFAULT_TOP_KEYWORDS,
) -> dict[str, Any]:
    """
    Analyze configured keywords and phrases.

    Single words use token frequency.
    Multi-word phrases use case-insensitive text matching.

    Density is:
        occurrence count / total word count * 100

    Density is descriptive only. It is not a ranking score.
    """

    words = extract_words(
        text
    )

    total_words = len(words)

    word_counts = Counter(
        words
    )

    normalized_text = normalize_comparison_text(
        text
    )

    configured = []

    seen = set()

    for keyword in keywords:

        original = normalize_text(
            keyword
        )

        normalized = normalize_comparison_text(
            original
        )

        if not normalized:
            continue

        if normalized in seen:
            continue

        seen.add(normalized)

        configured.append(
            (
                original,
                normalized,
            )
        )

    configured_results = []

    for original, normalized in configured:

        if " " not in normalized:

            occurrences = word_counts.get(
                normalized,
                0,
            )

        else:

            pattern = (
                r"(?<!\w)"
                + re.escape(normalized)
                + r"(?!\w)"
            )

            occurrences = len(
                re.findall(
                    pattern,
                    normalized_text,
                )
            )

        density = (
            occurrences / total_words * 100
            if total_words
            else None
        )

        configured_results.append(
            {
                "keyword": original,
                "normalized_keyword": normalized,
                "occurrences": occurrences,
                "density_percentage": round_metric(
                    density
                ),
                "present": occurrences > 0,
                "configured": True,
            }
        )

    top_words = [
        {
            "keyword": word,
            "occurrences": count,
            "density_percentage": round_metric(
                count / total_words * 100
            ) if total_words else None,
            "configured": False,
        }
        for word, count in word_counts.most_common(
            max(0, top_n)
        )
    ]

    return {
        "total_words": total_words,
        "configured_keywords": configured_results,
        "top_words": top_words,
    }


# ============================================================
# CONTENT SHINGLES AND SIMILARITY
# ============================================================

def build_shingles(
    text: str,
    *,
    shingle_size: int = DEFAULT_SHINGLE_SIZE,
    max_shingles: int = DEFAULT_MAX_SHINGLES_PER_PAGE,
) -> set[str]:
    """Create deterministic word-based shingles."""

    words = extract_words(
        text
    )

    if not words:
        return set()

    if len(words) < shingle_size:

        return {
            " ".join(words)
        }

    total = len(words) - shingle_size + 1

    if total <= max_shingles:

        return {
            " ".join(
                words[index:index + shingle_size]
            )
            for index in range(total)
        }

    if max_shingles == 1:

        positions = {0}

    else:

        positions = {
            round(
                index * (total - 1) / (max_shingles - 1)
            )
            for index in range(max_shingles)
        }

    return {
        " ".join(
            words[index:index + shingle_size]
        )
        for index in positions
    }


def jaccard_similarity(
    first: set[str],
    second: set[str],
) -> float:
    """Calculate Jaccard similarity."""

    if not first or not second:
        return 0.0

    intersection = len(
        first.intersection(second)
    )

    union = len(
        first.union(second)
    )

    if not union:
        return 0.0

    return intersection / union


def compare_content(
    first: str,
    second: str,
    *,
    shingle_size: int = DEFAULT_SHINGLE_SIZE,
    max_shingles: int = DEFAULT_MAX_SHINGLES_PER_PAGE,
) -> dict[str, Any]:
    """Calculate similarity between two content strings."""

    first_shingles = build_shingles(
        first,
        shingle_size=shingle_size,
        max_shingles=max_shingles,
    )

    second_shingles = build_shingles(
        second,
        shingle_size=shingle_size,
        max_shingles=max_shingles,
    )

    similarity = jaccard_similarity(
        first_shingles,
        second_shingles,
    )

    return {
        "similarity_score": round_metric(
            similarity,
            6,
        ),
        "similarity_percentage": round_metric(
            similarity * 100
        ),
        "method": "word_shingle_jaccard",
        "shingle_size": shingle_size,
        "first_shingle_count": len(first_shingles),
        "second_shingle_count": len(second_shingles),
    }


# ============================================================
# PAGE RECORD NORMALIZATION
# ============================================================

def extract_content_record(
    page: Any,
    index: int,
    *,
    max_content_chars: int = DEFAULT_MAX_CONTENT_CHARS,
) -> dict[str, Any]:
    """
    Extract reliable main-content inputs from page records.

    Supports:
    - Direct page dictionaries and objects.
    - PageDataResult dictionaries and objects.
    - Nested source.content extraction results.
    - Nested rendered.content extraction results.

    Main content is preferred over visible text.
    Navigation/footer-only text is never accepted as main content.
    """

    # --------------------------------------------------------
    # SAFE MAPPING CONVERSION
    # --------------------------------------------------------

    def as_mapping(value: Any) -> Mapping[str, Any]:

        if isinstance(value, Mapping):
            return value

        converter = getattr(
            value,
            "to_dict",
            None,
        )

        if callable(converter):

            try:
                converted = converter()

                if isinstance(converted, Mapping):
                    return converted

            except Exception:
                pass

        return {}

    # --------------------------------------------------------
    # UNWRAP PAGEDATARESULT
    # --------------------------------------------------------

    wrapper = page

    extraction_results = as_mapping(
        get_value(
            wrapper,
            "extraction_results",
            default={},
        )
    )

    nested_page = get_value(
        wrapper,
        "page",
        default=None,
    )

    if nested_page is not None:
        page = nested_page

    # --------------------------------------------------------
    # PAGE IDENTITY
    # --------------------------------------------------------

    page_id = get_value(
        page,
        "page_id",
        "id",
        default=f"page_{index}",
    )

    url = get_value(
        page,
        "final_url",
        "normalized_url",
        "requested_url",
        "url",
    )

    # --------------------------------------------------------
    # SOURCE AND RENDERED CONTENT EXTRACTION
    # --------------------------------------------------------

    source_results = as_mapping(
        extraction_results.get(
            "source",
            {},
        )
    )

    rendered_results = as_mapping(
        extraction_results.get(
            "rendered",
            {},
        )
    )

    source_content_data = as_mapping(
        source_results.get(
            "content",
            {},
        )
    )

    rendered_content_data = as_mapping(
        rendered_results.get(
            "content",
            {},
        )
    )

    source_content = as_mapping(
        source_content_data.get(
            "source",
            {},
        )
    )

    rendered_payload = rendered_content_data.get(
        "rendered"
    )

    if rendered_payload is None:

        rendered_payload = rendered_content_data.get(
            "source",
            {},
        )

    rendered_content = as_mapping(
        rendered_payload
    )

    content_summary = as_mapping(
        source_content_data.get(
            "summary",
            {},
        )
    )

    # --------------------------------------------------------
    # SELECT MAIN CONTENT
    # --------------------------------------------------------

    content = get_value(
        page,
        "main_content",
        "main_content_text",
        "extracted_main_content",
    )

    content_source = (
        "page_record"
        if normalize_text(content)
        else None
    )

    selected_content_data = source_content

    selected_summary = content_summary

    if not normalize_text(content):

        content = get_value(
            source_content,
            "main_content_text",
            default=None,
        )

        if normalize_text(content):
            content_source = "source_html"

    # Use rendered main content only when source main content
    # is unavailable or empty.
    if not normalize_text(content):

        content = get_value(
            rendered_content,
            "main_content_text",
            default=None,
        )

        if normalize_text(content):

            content_source = "rendered_html"

            selected_content_data = rendered_content

            selected_summary = as_mapping(
                rendered_content_data.get(
                    "summary",
                    {},
                )
            )

    # Do not fall back to visible_text, navigation, footer,
    # sidebar or generic page content.

    if content is None:
        content = ""

    original_content = str(content)

    # --------------------------------------------------------
    # BOUNDED CONTENT
    # --------------------------------------------------------

    was_truncated = (
        len(original_content) > max_content_chars
    )

    analysis_content = original_content[
        :max_content_chars
    ]

    # --------------------------------------------------------
    # HTML SIZE
    # --------------------------------------------------------

    html_source = get_value(
        page,
        "html_source",
        "html",
        "source_html",
    )

    html_bytes = get_value(
        page,
        "html_bytes",
        "response_bytes",
        "body_bytes",
        "content_length_bytes",
        default=None,
    )

    if html_bytes is None:

        html_bytes = get_value(
            selected_content_data,
            "html_bytes",
            default=None,
        )

    # --------------------------------------------------------
    # CONTENT DATES AND FRESHNESS EVIDENCE
    # --------------------------------------------------------

    metadata = as_mapping(
        get_value(
            page,
            "metadata",
            "meta",
            default={},
        )
    )

    structured_data = as_mapping(
        get_value(
            page,
            "structured_data",
            "schema_data",
            default={},
        )
    )

    published_at = get_value(
        page,
        "date_published",
        "published_at",
        "datePublished",
        default=None,
    )

    if published_at is None:

        published_at = get_value(
            metadata,
            "date_published",
            "published_at",
            "datePublished",
            default=None,
        )

    modified_at = get_value(
        page,
        "date_modified",
        "modified_at",
        "dateModified",
        default=None,
    )

    if modified_at is None:

        modified_at = get_value(
            metadata,
            "date_modified",
            "modified_at",
            "dateModified",
            default=None,
        )

    if modified_at is None:

        modified_at = get_value(
            page,
            "last_modified",
            default=None,
        )

    if modified_at is None:

        modified_at = get_value(
            structured_data,
            "dateModified",
            "date_modified",
            default=None,
        )

    if published_at is None:

        published_at = get_value(
            structured_data,
            "datePublished",
            "date_published",
            default=None,
        )

    date_evidence = {
        "published_at": (
            str(published_at)
            if published_at is not None
            else None
        ),
        "modified_at": (
            str(modified_at)
            if modified_at is not None
            else None
        ),
        "date_available": (
            published_at is not None
            or modified_at is not None
        ),
    }

    # --------------------------------------------------------
    # LANGUAGE
    # --------------------------------------------------------

    language_data = as_mapping(
        get_value(
            selected_content_data,
            "language",
            default={},
        )
    )

    language = get_value(
        page,
        "language",
        "detected_language",
        "lang",
        default=None,
    )

    if language is None:

        language = get_value(
            language_data,
            "detected_language",
            "normalized_declared_language",
            "declared_language",
        )

    if language is None:

        language = get_value(
            selected_summary,
            "detected_language",
            "declared_language",
        )

    # --------------------------------------------------------
    # WORD COUNT
    # --------------------------------------------------------

    supplied_word_count = safe_int(
        get_value(
            page,
            "main_content_word_count",
            "word_count",
            "content_word_count",
            default=None,
        )
    )

    if supplied_word_count is None:

        statistics = as_mapping(
            get_value(
                selected_content_data,
                "main_content_statistics",
                default={},
            )
        )

        supplied_word_count = safe_int(
            statistics.get("word_count")
        )

    if supplied_word_count is None:

        supplied_word_count = safe_int(
            get_value(
                selected_summary,
                "main_content_word_count",
                default=None,
            )
        )

    # --------------------------------------------------------
    # CONTENT EXTRACTION CONFIDENCE
    # --------------------------------------------------------

    extraction_confidence = safe_float(
        get_value(
            page,
            "extraction_confidence",
            "content_extraction_confidence",
            default=None,
        )
    )

    if extraction_confidence is None:

        extraction_confidence = safe_float(
            get_value(
                selected_content_data,
                "extraction_confidence",
                default=None,
            )
        )

    if extraction_confidence is None:

        extraction_confidence = safe_float(
            get_value(
                selected_summary,
                "extraction_confidence",
                default=None,
            )
        )

    # --------------------------------------------------------
    # EXTRACTION STATUS
    # --------------------------------------------------------

    extraction_status = get_value(
        source_content_data,
        "status",
        "extraction_status",
        default=None,
    )

    # --------------------------------------------------------
    # SPECIFIC UNAVAILABLE REASON
    # --------------------------------------------------------

    status_code = safe_int(
        get_value(
            page,
            "status_code",
            default=None,
        )
    )

    content_type = get_value(
        page,
        "content_type",
        default=None,
    )

    source_html_available = get_value(
        page,
        "source_html_available",
        default=None,
    )

    rendered_dom_available = get_value(
        page,
        "rendered_dom_available",
        default=None,
    )

    unavailable_reason = None

    if not normalize_text(analysis_content):

        if status_code in {401, 403, 429}:

            unavailable_reason = (
                f"Content extraction could not be verified because "
                f"the page returned HTTP {status_code}."
            )

        elif status_code is not None and status_code >= 500:

            unavailable_reason = (
                f"The server returned HTTP {status_code}; "
                "usable page content was not established."
            )

        elif (
            content_type
            and "html" not in str(content_type).lower()
        ):

            unavailable_reason = (
                "The response content type was not HTML."
            )

        elif (
            source_html_available is False
            and rendered_dom_available is False
        ):

            unavailable_reason = (
                "Neither source HTML nor rendered DOM was available."
            )

        elif extraction_status in {
            "error",
            "empty",
            "skipped",
        }:

            unavailable_reason = (
                f"The content extractor reported status: "
                f"{extraction_status}."
            )

        elif (
            source_html_available is True
            or rendered_dom_available is True
        ):

            unavailable_reason = (
                "HTML was available, but the content extractor "
                "did not return usable main-content text. "
                "Review content extraction diagnostics."
            )

        else:

            unavailable_reason = (
                "No main-content text was present in the "
                "supplied page record."
            )

    # --------------------------------------------------------
    # RESULT
    # --------------------------------------------------------

    return {
        "page_id": str(page_id),
        "url": str(url) if url is not None else None,
        "content": analysis_content,
        "content_source": content_source,
        "original_content_length": len(original_content),
        "content_truncated": was_truncated,
        "supplied_word_count": supplied_word_count,
        "language": (
            str(language)
            if language is not None
            else None
        ),
        "html_source": (
            str(html_source)
            if html_source is not None
            else None
        ),
        "html_bytes": safe_int(html_bytes),
        "extraction_confidence": extraction_confidence,
        "extraction_status": extraction_status,
        "content_unavailable_reason": unavailable_reason,
        "content_available": bool(
            normalize_text(analysis_content)
        ),
        "freshness": date_evidence,
    }


# ============================================================
# DATA MODELS
# ============================================================

@dataclass(slots=True)
class ContentIndicator:
    """One configurable content-quality indicator."""

    indicator_id: str

    page_id: str

    name: str

    status: str

    severity: str

    observed_value: Any

    threshold: Any

    explanation: str

    evidence: dict[str, Any] = field(
        default_factory=dict
    )

    def to_dict(self) -> dict[str, Any]:

        return asdict(self)


@dataclass(slots=True)
class ContentPageAnalysis:
    """Analysis results for one page."""

    page_id: str

    url: str | None

    content_available: bool

    content_metrics: dict[str, Any]

    readability: dict[str, Any]

    text_html_ratio: dict[str, Any]

    keyword_analysis: dict[str, Any]

    indicators: list[dict[str, Any]]

    extraction_confidence: float | None

    diagnostics: list[dict[str, Any]]

    freshness: dict[str, Any] = field(
        default_factory=dict
    )

    def to_dict(self) -> dict[str, Any]:

        return asdict(self)


@dataclass(slots=True)
class ContentSimilarity:
    """Similarity result for two pages."""

    page_id_a: str

    page_id_b: str

    url_a: str | None

    url_b: str | None

    similarity_score: float

    similarity_percentage: float

    method: str

    above_threshold: bool

    def to_dict(self) -> dict[str, Any]:

        return asdict(self)


@dataclass(slots=True)
class ContentAnalysisResult:
    """Complete content analysis result."""

    total_pages: int

    analyzed_pages: int

    skipped_pages: int

    page_results: list[dict[str, Any]]

    similarity_results: list[dict[str, Any]]

    diagnostics: list[dict[str, Any]]

    configuration: dict[str, Any]

    schema_version: str = CONTENT_ANALYSIS_SCHEMA_VERSION

    def to_dict(self) -> dict[str, Any]:

        return asdict(self)


# ============================================================
# CONTENT ANALYZER
# ============================================================

class ContentAnalyzer:
    """
    Analyze SEO content characteristics across crawled pages.

    This analyzer:
    - Calculates page-level content metrics.
    - Calculates readability where language permits.
    - Evaluates configured content indicators.
    - Analyzes configured keywords.
    - Calculates bounded content similarity.

    It does not:
    - Crawl URLs.
    - Fetch pages.
    - Modify source content.
    - Decide Google ranking positions.
    - Replace duplicate detection in F042.
    """

    def __init__(
        self,
        *,
        thresholds: Mapping[str, Any] | None = None,
        keywords: Iterable[str] | None = None,
        similarity_threshold: float = DEFAULT_SIMILARITY_THRESHOLD,
        shingle_size: int = DEFAULT_SHINGLE_SIZE,
        max_similarity_pairs: int = DEFAULT_MAX_SIMILARITY_PAIRS,
        max_similarity_pages: int = DEFAULT_MAX_SIMILARITY_PAGES,
        max_content_chars: int = DEFAULT_MAX_CONTENT_CHARS,
        max_shingles_per_page: int = DEFAULT_MAX_SHINGLES_PER_PAGE,
        top_keywords: int = DEFAULT_TOP_KEYWORDS,
        enable_similarity: bool = True,
        custom_indicators: Sequence[Mapping[str, Any]] | None = None,
    ) -> None:

        if not 0.0 <= similarity_threshold <= 1.0:

            raise ValueError(
                "similarity_threshold must be between 0 and 1."
            )

        if shingle_size < 1:

            raise ValueError(
                "shingle_size must be at least 1."
            )

        if max_similarity_pairs < 1:

            raise ValueError(
                "max_similarity_pairs must be at least 1."
            )

        if max_similarity_pages < 2:

            raise ValueError(
                "max_similarity_pages must be at least 2."
            )

        if max_content_chars < 1:

            raise ValueError(
                "max_content_chars must be at least 1."
            )

        if max_shingles_per_page < 1:

            raise ValueError(
                "max_shingles_per_page must be at least 1."
            )

        if top_keywords < 0:

            raise ValueError(
                "top_keywords cannot be negative."
            )

        self.thresholds = dict(
            DEFAULT_THRESHOLDS
        )

        if thresholds:

            self.thresholds.update(
                thresholds
            )

        integer_thresholds = {
            "minimum_words",
            "thin_content_words",
            "long_content_words",
            "minimum_paragraphs",
        }

        numeric_thresholds = {
            "maximum_average_sentence_words",
            "minimum_average_sentence_words",
            "minimum_text_html_ratio",
        }

        for name in integer_thresholds:

            value = self.thresholds.get(name)

            if (
                isinstance(value, bool)
                or not isinstance(value, int)
                or value < 0
            ):

                raise ValueError(
                    f"{name} must be a non-negative integer."
                )

        for name in numeric_thresholds:

            value = safe_float(
                self.thresholds.get(name)
            )

            if value is None or value < 0:

                raise ValueError(
                    f"{name} must be a non-negative number."
                )

            self.thresholds[name] = value

        if (
            self.thresholds["thin_content_words"]
            > self.thresholds["minimum_words"]
        ):

            raise ValueError(
                "thin_content_words cannot exceed minimum_words."
            )

        if (
            self.thresholds["minimum_average_sentence_words"]
            > self.thresholds["maximum_average_sentence_words"]
        ):

            raise ValueError(
                "minimum_average_sentence_words cannot exceed "
                "maximum_average_sentence_words."
            )

        if self.thresholds["minimum_text_html_ratio"] > 1:

            raise ValueError(
                "minimum_text_html_ratio cannot exceed 1."
            )

        self.keywords = list(
            keywords or []
        )

        self.similarity_threshold = similarity_threshold

        self.shingle_size = shingle_size

        self.max_similarity_pairs = max_similarity_pairs

        self.max_similarity_pages = max_similarity_pages

        self.max_content_chars = max_content_chars

        self.max_shingles_per_page = max_shingles_per_page

        self.top_keywords = top_keywords

        self.enable_similarity = enable_similarity

        self.custom_indicators = list(
            custom_indicators or []
        )

    # --------------------------------------------------------
    # CONFIGURATION
    # --------------------------------------------------------

    def configuration(self) -> dict[str, Any]:

        return {
            "thresholds": dict(
                self.thresholds
            ),
            "keywords": list(
                self.keywords
            ),
            "similarity_threshold": self.similarity_threshold,
            "shingle_size": self.shingle_size,
            "max_similarity_pairs": self.max_similarity_pairs,
            "max_similarity_pages": self.max_similarity_pages,
            "max_content_chars": self.max_content_chars,
            "max_shingles_per_page": self.max_shingles_per_page,
            "top_keywords": self.top_keywords,
            "enable_similarity": self.enable_similarity,
            "custom_indicators": [
                dict(item)
                for item in self.custom_indicators
            ],
        }

    # --------------------------------------------------------
    # MAIN ENTRY POINT
    # --------------------------------------------------------

    def analyze(
        self,
        pages: Iterable[Any],
    ) -> ContentAnalysisResult:
        """Analyze a collection of extracted page records."""

        page_list = list(
            pages
        )

        diagnostics = []

        page_results = []

        similarity_records = []

        skipped_pages = 0

        seen_ids = set()

        for index, page in enumerate(
            page_list,
            start=1,
        ):

            record = extract_content_record(
                page,
                index,
                max_content_chars=self.max_content_chars,
            )

            duplicate_page_id = (
                record["page_id"] in seen_ids
            )

            if duplicate_page_id:

                diagnostics.append(
                    {
                        "stage": "page_normalization",
                        "severity": "error",
                        "page_id": record["page_id"],
                        "url": record["url"],
                        "message": (
                            "Duplicate page ID encountered. "
                            "Page-level metrics were retained, "
                            "but this record was excluded from "
                            "cross-page similarity comparisons."
                        ),
                    }
                )

            else:

                seen_ids.add(
                    record["page_id"]
                )

            if not record["content_available"]:

                skipped_pages += 1

                reason = (
                    record.get(
                        "content_unavailable_reason"
                    )
                    or "No usable main content was extracted."
                )

                diagnostics.append(
                    {
                        "stage": "content_analysis",
                        "severity": "warning",
                        "page_id": record["page_id"],
                        "url": record["url"],
                        "message": reason,
                        "details": {
                            "content_source": record.get(
                                "content_source"
                            ),
                            "extraction_status": record.get(
                                "extraction_status"
                            ),
                            "extraction_confidence": record.get(
                                "extraction_confidence"
                            ),
                            "content_unavailable_reason": reason,
                        },
                    }
                )

                page_results.append(
                    self._empty_page_result(
                        record
                    )
                )

                continue

            if record["content_truncated"]:

                diagnostics.append(
                    {
                        "stage": "content_analysis",
                        "severity": "warning",
                        "page_id": record["page_id"],
                        "message": (
                            "Content exceeded the configured analysis "
                            "character limit. Metrics represent only "
                            "the bounded content sample."
                        ),
                    }
                )

            result = self._analyze_page(
                record
            )

            page_results.append(
                result.to_dict()
            )

            if not duplicate_page_id:

                similarity_records.append(
                    record
                )

        # ----------------------------------------------------
        # CROSS-PAGE SIMILARITY
        # ----------------------------------------------------

        similarity_results = []

        if self.enable_similarity:

            (
                similarity_results,
                similarity_diagnostics,
            ) = self._analyze_similarity(
                similarity_records
            )

            diagnostics.extend(
                similarity_diagnostics
            )

        return ContentAnalysisResult(
            total_pages=len(page_list),
            analyzed_pages=len(page_results) - skipped_pages,
            skipped_pages=skipped_pages,
            page_results=page_results,
            similarity_results=[
                item.to_dict()
                for item in similarity_results
            ],
            diagnostics=diagnostics,
            configuration=self.configuration(),
        )

    # --------------------------------------------------------
    # SINGLE PAGE ANALYSIS
    # --------------------------------------------------------

    def _analyze_page(
        self,
        record: dict[str, Any],
    ) -> ContentPageAnalysis:

        text = record["content"]

        diagnostics = []

        content_metrics = analyze_content_structure(
            text
        )

        readability = calculate_readability(
            text,
            language=record["language"],
        )

        text_html_ratio = calculate_text_html_ratio(
            text,
            html_source=record["html_source"],
            html_bytes=record["html_bytes"],
        )

        keyword_analysis = analyze_keywords(
            text,
            self.keywords,
            top_n=self.top_keywords,
        )

        indicators = self._evaluate_indicators(
            record,
            content_metrics,
            readability,
            text_html_ratio,
        )

        supplied_word_count = record[
            "supplied_word_count"
        ]

        calculated_word_count = content_metrics[
            "word_count"
        ]

        if (
            supplied_word_count is not None
            and supplied_word_count != calculated_word_count
        ):

            diagnostics.append(
                {
                    "stage": "content_metrics",
                    "severity": "info",
                    "page_id": record["page_id"],
                    "message": (
                        "Supplied word count differs from the "
                        "count calculated from the analyzed text."
                    ),
                    "evidence": {
                        "supplied_word_count": supplied_word_count,
                        "calculated_word_count": calculated_word_count,
                    },
                }
            )

        if not text_html_ratio["available"]:

            diagnostics.append(
                {
                    "stage": "text_html_ratio",
                    "severity": "info",
                    "page_id": record["page_id"],
                    "message": text_html_ratio["reason"],
                }
            )

        if readability["availability_reason"]:

            diagnostics.append(
                {
                    "stage": "readability",
                    "severity": "info",
                    "page_id": record["page_id"],
                    "message": readability["availability_reason"],
                }
            )

        return ContentPageAnalysis(
            page_id=record["page_id"],
            url=record["url"],
            content_available=True,
            content_metrics=content_metrics,
            readability=readability,
            text_html_ratio=text_html_ratio,
            keyword_analysis=keyword_analysis,
            indicators=[
                item.to_dict()
                for item in indicators
            ],
            extraction_confidence=record[
                "extraction_confidence"
            ],
            diagnostics=diagnostics,
            freshness=record.get(
                "freshness",
                {},
            ),
        )

    # --------------------------------------------------------
    # EMPTY PAGE RESULT
    # --------------------------------------------------------

    @staticmethod
    def _empty_page_result(
        record: dict[str, Any],
    ) -> dict[str, Any]:

        return ContentPageAnalysis(
            page_id=record["page_id"],
            url=record["url"],
            content_available=False,
            content_metrics={
                "word_count": None,
                "character_count": None,
                "character_count_without_whitespace": None,
                "paragraph_count": None,
                "sentence_count": None,
                "average_paragraph_words": None,
                "average_sentence_words": None,
                "shortest_paragraph_words": None,
                "longest_paragraph_words": None,
            },
            readability={
                "language": record["language"],
                "language_supported": False,
                "flesch_reading_ease": None,
                "flesch_kincaid_grade": None,
                "gunning_fog_index": None,
                "availability_reason": "No content available.",
            },
            text_html_ratio={
                "available": False,
                "text_html_ratio": None,
                "reason": "No content available.",
            },
            keyword_analysis={
                "total_words": 0,
                "configured_keywords": [],
                "top_words": [],
            },
            indicators=[],
            extraction_confidence=record[
                "extraction_confidence"
            ],
            diagnostics=[
                {
                    "stage": "content_analysis",
                    "severity": "warning",
                    "page_id": record["page_id"],
                    "message": "Page has no usable extracted content.",
                }
            ],
            freshness=record.get(
                "freshness",
                {},
            ),
        ).to_dict()

    # --------------------------------------------------------
    # INDICATOR EVALUATION
    # --------------------------------------------------------

    def _evaluate_indicators(
        self,
        record: dict[str, Any],
        metrics: dict[str, Any],
        readability: dict[str, Any],
        ratio: dict[str, Any],
    ) -> list[ContentIndicator]:

        page_id = record["page_id"]

        indicators = []

        word_count = metrics["word_count"]

        minimum_words = safe_int(
            self.thresholds.get(
                "minimum_words"
            ),
            default=DEFAULT_MIN_WORDS,
        )

        thin_words = safe_int(
            self.thresholds.get(
                "thin_content_words"
            ),
            default=DEFAULT_THIN_CONTENT_WORDS,
        )

        long_words = safe_int(
            self.thresholds.get(
                "long_content_words"
            ),
            default=DEFAULT_LONG_CONTENT_WORDS,
        )

        minimum_paragraphs = safe_int(
            self.thresholds.get(
                "minimum_paragraphs"
            ),
            default=2,
        )

        max_sentence_words = safe_float(
            self.thresholds.get(
                "maximum_average_sentence_words"
            ),
            default=35.0,
        )

        min_sentence_words = safe_float(
            self.thresholds.get(
                "minimum_average_sentence_words"
            ),
            default=5.0,
        )

        minimum_ratio = safe_float(
            self.thresholds.get(
                "minimum_text_html_ratio"
            ),
            default=0.10,
        )

        # ----------------------------------------------------
        # WORD COUNT
        # ----------------------------------------------------

        if word_count < thin_words:

            indicators.append(
                ContentIndicator(
                    indicator_id="thin_content",
                    page_id=page_id,
                    name="Very low content word count",
                    status="warning",
                    severity="warning",
                    observed_value=word_count,
                    threshold=thin_words,
                    explanation=(
                        "The extracted content contains fewer "
                        "words than the configured thin-content threshold. "
                        "This is an investigation signal, not proof "
                        "of poor quality."
                    ),
                    evidence={
                        "word_count": word_count,
                        "threshold": thin_words,
                    },
                )
            )

        elif word_count < minimum_words:

            indicators.append(
                ContentIndicator(
                    indicator_id="below_configured_word_target",
                    page_id=page_id,
                    name="Content below configured word target",
                    status="info",
                    severity="info",
                    observed_value=word_count,
                    threshold=minimum_words,
                    explanation=(
                        "The content is below the configured "
                        "word-count target."
                    ),
                    evidence={
                        "word_count": word_count,
                        "threshold": minimum_words,
                    },
                )
            )

        if word_count >= long_words:

            indicators.append(
                ContentIndicator(
                    indicator_id="long_content",
                    page_id=page_id,
                    name="Long extracted content",
                    status="info",
                    severity="info",
                    observed_value=word_count,
                    threshold=long_words,
                    explanation=(
                        "The extracted content exceeds the configured "
                        "long-content threshold. Length alone does not "
                        "establish content quality."
                    ),
                    evidence={
                        "word_count": word_count,
                        "threshold": long_words,
                    },
                )
            )

        # ----------------------------------------------------
        # PARAGRAPH COUNT
        # ----------------------------------------------------

        paragraph_count = metrics[
            "paragraph_count"
        ]

        if paragraph_count < minimum_paragraphs:

            indicators.append(
                ContentIndicator(
                    indicator_id="low_paragraph_count",
                    page_id=page_id,
                    name="Low paragraph count",
                    status="info",
                    severity="info",
                    observed_value=paragraph_count,
                    threshold=minimum_paragraphs,
                    explanation=(
                        "The extracted content has fewer paragraphs "
                        "than the configured structural threshold."
                    ),
                    evidence={
                        "paragraph_count": paragraph_count,
                    },
                )
            )

        # ----------------------------------------------------
        # SENTENCE LENGTH
        # ----------------------------------------------------

        average_sentence = metrics[
            "average_sentence_words"
        ]

        if average_sentence is not None:

            if average_sentence > max_sentence_words:

                indicators.append(
                    ContentIndicator(
                        indicator_id="long_average_sentences",
                        page_id=page_id,
                        name="Long average sentence length",
                        status="warning",
                        severity="warning",
                        observed_value=average_sentence,
                        threshold=max_sentence_words,
                        explanation=(
                            "Average sentence length exceeds the "
                            "configured readability investigation threshold."
                        ),
                        evidence={
                            "average_sentence_words": average_sentence,
                        },
                    )
                )

            elif average_sentence < min_sentence_words:

                indicators.append(
                    ContentIndicator(
                        indicator_id="short_average_sentences",
                        page_id=page_id,
                        name="Short average sentence length",
                        status="info",
                        severity="info",
                        observed_value=average_sentence,
                        threshold=min_sentence_words,
                        explanation=(
                            "Average sentence length is below the "
                            "configured threshold. Review the page context "
                            "before drawing conclusions."
                        ),
                        evidence={
                            "average_sentence_words": average_sentence,
                        },
                    )
                )

        # ----------------------------------------------------
        # TEXT-TO-HTML RATIO
        # ----------------------------------------------------

        observed_ratio = ratio.get(
            "text_html_ratio"
        )

        if (
            observed_ratio is not None
            and observed_ratio < minimum_ratio
        ):

            indicators.append(
                ContentIndicator(
                    indicator_id="low_text_html_ratio",
                    page_id=page_id,
                    name="Low text-to-HTML ratio",
                    status="info",
                    severity="info",
                    observed_value=observed_ratio,
                    threshold=minimum_ratio,
                    explanation=(
                        "The available text-to-HTML ratio is below "
                        "the configured investigation threshold. "
                        "This metric is not a direct search ranking factor."
                    ),
                    evidence={
                        "text_html_ratio": observed_ratio,
                        "text_html_percentage": ratio.get(
                            "text_html_percentage"
                        ),
                    },
                )
            )

        # ----------------------------------------------------
        # CUSTOM CONFIGURED INDICATORS
        # ----------------------------------------------------

        for custom in self.custom_indicators:

            try:

                indicator = self._evaluate_custom_indicator(
                    custom,
                    record,
                    metrics,
                    readability,
                    ratio,
                )

                if indicator is not None:

                    indicators.append(
                        indicator
                    )

            except Exception as exc:

                LOGGER.warning(
                    "Custom content indicator failed: %s",
                    exc,
                )

        return indicators

    # --------------------------------------------------------
    # CUSTOM INDICATORS
    # --------------------------------------------------------

    @staticmethod
    def _evaluate_custom_indicator(
        custom: Mapping[str, Any],
        record: dict[str, Any],
        metrics: dict[str, Any],
        readability: dict[str, Any],
        ratio: dict[str, Any],
    ) -> ContentIndicator | None:
        """
        Evaluate safe, predefined comparison rules.

        Supported operators:
        - lt
        - lte
        - gt
        - gte
        - eq
        - neq

        Supported fields:
        - word_count
        - character_count
        - paragraph_count
        - sentence_count
        - average_sentence_words
        - flesch_reading_ease
        - flesch_kincaid_grade
        - gunning_fog_index
        - text_html_ratio

        Arbitrary Python expressions are never evaluated.
        """

        name = normalize_text(
            custom.get("name")
        )

        indicator_id = normalize_text(
            custom.get("id")
            or name
        )

        field_name = normalize_text(
            custom.get("field")
        )

        operator = normalize_text(
            custom.get("operator")
        ).lower()

        threshold = custom.get(
            "threshold"
        )

        allowed_fields = {
            "word_count": metrics.get("word_count"),
            "character_count": metrics.get("character_count"),
            "paragraph_count": metrics.get("paragraph_count"),
            "sentence_count": metrics.get("sentence_count"),
            "average_sentence_words": metrics.get(
                "average_sentence_words"
            ),
            "flesch_reading_ease": readability.get(
                "flesch_reading_ease"
            ),
            "flesch_kincaid_grade": readability.get(
                "flesch_kincaid_grade"
            ),
            "gunning_fog_index": readability.get(
                "gunning_fog_index"
            ),
            "text_html_ratio": ratio.get(
                "text_html_ratio"
            ),
        }

        if field_name not in allowed_fields:

            raise ValueError(
                f"Unsupported indicator field: {field_name}"
            )

        observed = allowed_fields[field_name]

        if observed is None:
            return None

        if threshold is None:
            return None

        left = safe_float(
            observed
        )

        right = safe_float(
            threshold
        )

        if left is None or right is None:
            return None

        operations = {
            "lt": lambda: left < right,
            "lte": lambda: left <= right,
            "gt": lambda: left > right,
            "gte": lambda: left >= right,
            "eq": lambda: left == right,
            "neq": lambda: left != right,
        }

        if operator not in operations:

            raise ValueError(
                f"Unsupported indicator operator: {operator}"
            )

        matched = operations[
            operator
        ]()

        return ContentIndicator(
            indicator_id=indicator_id,
            page_id=record["page_id"],
            name=name or indicator_id,
            status="warning" if matched else "passed",
            severity=(
                str(custom.get("severity", "info"))
                if matched
                else "none"
            ),
            observed_value=observed,
            threshold=threshold,
            explanation=str(
                custom.get(
                    "description",
                    "Configured content indicator evaluated.",
                )
            ),
            evidence={
                "field": field_name,
                "operator": operator,
                "observed_value": observed,
                "threshold": threshold,
                "matched": matched,
            },
        )

    # --------------------------------------------------------
    # CROSS-PAGE SIMILARITY
    # --------------------------------------------------------

    def _analyze_similarity(
        self,
        records: Sequence[dict[str, Any]],
    ) -> tuple[
        list[ContentSimilarity],
        list[dict[str, Any]],
    ]:

        diagnostics = []

        eligible = []

        truncated_pages = 0

        # ----------------------------------------------------
        # BUILD ELIGIBLE CONTENT RECORDS
        # ----------------------------------------------------

        for record in records:

            content = record["content"]

            if not normalize_text(content):
                continue

            # A truncated prefix is not a complete document.
            # Exclude it from cross-page similarity.
            if record.get("content_truncated"):

                truncated_pages += 1

                continue

            shingles = build_shingles(
                content,
                shingle_size=self.shingle_size,
                max_shingles=self.max_shingles_per_page,
            )

            if not shingles:
                continue

            eligible.append(
                {
                    **record,
                    "shingles": shingles,
                }
            )

        if truncated_pages:

            diagnostics.append(
                {
                    "stage": "content_similarity",
                    "severity": "warning",
                    "message": (
                        f"Similarity analysis excluded "
                        f"{truncated_pages} pages because their "
                        "available content was truncated. "
                        "Complete-document similarity could not "
                        "be established."
                    ),
                    "details": {
                        "truncated_pages_excluded": truncated_pages,
                    },
                }
            )

        # ----------------------------------------------------
        # MINIMUM PAGE REQUIREMENT
        # ----------------------------------------------------

        if len(eligible) < 2:
            return [], diagnostics

        # ----------------------------------------------------
        # MAXIMUM PAGE SAFEGUARD
        # ----------------------------------------------------

        if len(eligible) > self.max_similarity_pages:

            total_possible_pairs = (
                len(eligible)
                * (len(eligible) - 1)
                // 2
            )

            diagnostics.append(
                {
                    "stage": "content_similarity",
                    "severity": "warning",
                    "message": (
                        f"Similarity analysis was skipped because "
                        f"{len(eligible)} eligible pages exceed "
                        f"the configured limit of "
                        f"{self.max_similarity_pages}."
                    ),
                    "details": {
                        "eligible_pages": len(eligible),
                        "total_possible_pairs": total_possible_pairs,
                        "comparisons_checked": 0,
                        "comparisons_skipped": total_possible_pairs,
                        "coverage_incomplete": True,
                    },
                }
            )

            return [], diagnostics

        # ----------------------------------------------------
        # BOUNDED PAIR COMPARISON
        # ----------------------------------------------------

        total_possible_pairs = (
            len(eligible)
            * (len(eligible) - 1)
            // 2
        )

        results = []

        comparisons_checked = 0

        for first, second in combinations(
            eligible,
            2,
        ):

            if comparisons_checked >= self.max_similarity_pairs:
                break

            comparisons_checked += 1

            similarity = jaccard_similarity(
                first["shingles"],
                second["shingles"],
            )

            if similarity < self.similarity_threshold:
                continue

            results.append(
                ContentSimilarity(
                    page_id_a=first["page_id"],
                    page_id_b=second["page_id"],
                    url_a=first["url"],
                    url_b=second["url"],
                    similarity_score=round_metric(
                        similarity,
                        6,
                    ),
                    similarity_percentage=round_metric(
                        similarity * 100
                    ),
                    method="word_shingle_jaccard",
                    above_threshold=True,
                )
            )

        # ----------------------------------------------------
        # COMPARISON COVERAGE
        # ----------------------------------------------------

        comparisons_skipped = max(
            0,
            total_possible_pairs - comparisons_checked,
        )

        incomplete = comparisons_skipped > 0

        if incomplete:

            diagnostics.append(
                {
                    "stage": "content_similarity",
                    "severity": "warning",
                    "message": (
                        "Similarity comparison reached its configured "
                        "pair limit. Results represent a bounded subset "
                        "and must not be treated as exhaustive."
                    ),
                    "details": {
                        "total_possible_pairs": total_possible_pairs,
                        "comparisons_checked": comparisons_checked,
                        "comparisons_skipped": comparisons_skipped,
                        "coverage_incomplete": True,
                    },
                }
            )

        # ----------------------------------------------------
        # COMPARISON SUMMARY
        # ----------------------------------------------------

        diagnostics.append(
            {
                "stage": "content_similarity",
                "severity": "info",
                "message": (
                    f"Examined {comparisons_checked} of "
                    f"{total_possible_pairs} possible page pairs "
                    f"and found {len(results)} pairs at or above "
                    f"the configured similarity threshold of "
                    f"{self.similarity_threshold:.2f}."
                ),
                "details": {
                    "total_possible_pairs": total_possible_pairs,
                    "comparisons_checked": comparisons_checked,
                    "comparisons_skipped": comparisons_skipped,
                    "similarity_pairs_found": len(results),
                    "coverage_incomplete": incomplete,
                    "comparison_summary": True,
                },
            }
        )

        return results, diagnostics


# ============================================================
# SUMMARY
# ============================================================

def summarize_content_analysis(
    result: ContentAnalysisResult | Mapping[str, Any],
) -> dict[str, Any]:
    """Generate aggregate content-analysis statistics."""

    if isinstance(result, ContentAnalysisResult):

        data = result.to_dict()

    elif isinstance(result, Mapping):

        data = dict(result)

    else:

        raise TypeError(
            "Expected ContentAnalysisResult or mapping."
        )

    pages = data.get(
        "page_results",
        [],
    )

    analyzed = [
        page
        for page in pages
        if (
            isinstance(page, Mapping)
            and page.get("content_available")
        )
    ]

    word_counts = [
        page.get(
            "content_metrics",
            {},
        ).get("word_count")
        for page in analyzed
    ]

    word_counts = [
        value
        for value in word_counts
        if isinstance(value, (int, float))
    ]

    readability_scores = [
        page.get(
            "readability",
            {},
        ).get("flesch_reading_ease")
        for page in analyzed
    ]

    readability_scores = [
        value
        for value in readability_scores
        if isinstance(value, (int, float))
    ]

    indicator_counts = Counter()

    for page in analyzed:

        for indicator in page.get(
            "indicators",
            [],
        ):

            if not isinstance(indicator, Mapping):
                continue

            if indicator.get("status") == "warning":

                indicator_counts[
                    indicator.get("indicator_id", "unknown")
                ] += 1

    return {
        "total_pages": data.get(
            "total_pages",
            len(pages),
        ),
        "analyzed_pages": data.get(
            "analyzed_pages",
            len(analyzed),
        ),
        "skipped_pages": data.get(
            "skipped_pages",
            0,
        ),
        "average_word_count": round_metric(
            sum(word_counts) / len(word_counts)
        ) if word_counts else None,
        "minimum_word_count": (
            min(word_counts)
            if word_counts
            else None
        ),
        "maximum_word_count": (
            max(word_counts)
            if word_counts
            else None
        ),
        "average_flesch_reading_ease": round_metric(
            sum(readability_scores) / len(readability_scores)
        ) if readability_scores else None,
        "readability_pages_available": len(
            readability_scores
        ),
        "similarity_pairs_found": len(
            data.get(
                "similarity_results",
                [],
            )
        ),
        "similarity_comparisons_checked": sum(
            int(
                item.get(
                    "details",
                    {},
                ).get(
                    "comparisons_checked",
                    0,
                ) or 0
            )
            for item in data.get(
                "diagnostics",
                [],
            )
            if (
                isinstance(item, Mapping)
                and isinstance(item.get("details"), Mapping)
                and item["details"].get("comparison_summary")
            )
        ),
        "similarity_comparisons_skipped": sum(
            int(
                item.get(
                    "details",
                    {},
                ).get(
                    "comparisons_skipped",
                    0,
                ) or 0
            )
            for item in data.get(
                "diagnostics",
                [],
            )
            if (
                isinstance(item, Mapping)
                and isinstance(item.get("details"), Mapping)
                and item["details"].get("comparison_summary")
            )
        ),
        "similarity_analysis_complete": not any(
            (
                isinstance(item, Mapping)
                and isinstance(item.get("details"), Mapping)
                and item["details"].get("coverage_incomplete") is True
            )
            for item in data.get(
                "diagnostics",
                [],
            )
        ),
        "indicator_warning_counts": dict(
            indicator_counts
        ),
        "diagnostic_count": len(
            data.get(
                "diagnostics",
                [],
            )
        ),
    }


# ============================================================
# CONVENIENCE FUNCTIONS
# ============================================================

def analyze_content(
    pages: Iterable[Any],
    *,
    keywords: Iterable[str] | None = None,
    thresholds: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Analyze content and return a JSON-compatible dictionary."""

    analyzer = ContentAnalyzer(
        keywords=keywords,
        thresholds=thresholds,
    )

    return analyzer.analyze(
        pages
    ).to_dict()


def analyze_single_page(
    page: Any,
    *,
    keywords: Iterable[str] | None = None,
    thresholds: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Analyze one page without cross-page similarity."""

    analyzer = ContentAnalyzer(
        keywords=keywords,
        thresholds=thresholds,
        enable_similarity=False,
    )

    return analyzer.analyze(
        [page]
    ).page_results[0]


# ============================================================
# PUBLIC EXPORTS
# ============================================================

__all__ = [
    "ContentAnalyzer",
    "ContentIndicator",
    "ContentPageAnalysis",
    "ContentSimilarity",
    "ContentAnalysisResult",
    "CONTENT_ANALYSIS_SCHEMA_VERSION",
    "DEFAULT_THRESHOLDS",
    "DEFAULT_MIN_WORDS",
    "DEFAULT_THIN_CONTENT_WORDS",
    "DEFAULT_LONG_CONTENT_WORDS",
    "normalize_text",
    "normalize_comparison_text",
    "extract_words",
    "count_words",
    "count_sentences",
    "split_paragraphs",
    "estimate_syllables",
    "estimate_total_syllables",
    "calculate_readability",
    "analyze_content_structure",
    "calculate_text_html_ratio",
    "analyze_keywords",
    "build_shingles",
    "jaccard_similarity",
    "compare_content",
    "extract_content_record",
    "summarize_content_analysis",
    "analyze_content",
    "analyze_single_page",
]
