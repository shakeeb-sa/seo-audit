
"""
SEO Auditor - Keyword Intelligence Engine.

File: analysis/keyword_intelligence.py

Responsibilities:
- Extract on-page terms and phrases.
- Analyze configured keywords across page elements.
- Map keywords to relevant pages.
- Identify potential keyword cannibalization.
- Identify pages with no configured keyword coverage.
- Calculate descriptive keyword frequency and density.
- Extract topic candidates from page content.
- Accept optional Google Search Console evidence.
- Preserve evidence and distinguish unavailable metrics.
- Produce structured, export-ready results.

Design principles:
- Standard-library implementation.
- No crawling, HTTP requests or external API calls.
- Google Search Console data is optional.
- Search volume is never invented.
- Keyword density is descriptive, not a ranking score.
- Cannibalization is a candidate for review, not an automatic issue.
- Original page records are never modified.
"""

from __future__ import annotations

import hashlib
import logging
import math
import re

from collections import Counter, defaultdict
from dataclasses import asdict, dataclass, field
from typing import Any, Iterable, Mapping, Sequence


LOGGER = logging.getLogger(__name__)

KEYWORD_INTELLIGENCE_VERSION = "1.0"

DEFAULT_TOP_TERMS = 30
DEFAULT_MAX_TERMS_PER_PAGE = 500
DEFAULT_MAX_KEYWORDS = 500
DEFAULT_MIN_TERM_LENGTH = 3
DEFAULT_MAX_NGRAM = 3
DEFAULT_MIN_TERM_FREQUENCY = 2
DEFAULT_CANNIBALIZATION_THRESHOLD = 0.60

WORD_PATTERN = re.compile(
    r"\b[\w]+(?:['’][\w]+)?\b",
    re.UNICODE,
)

WHITESPACE_PATTERN = re.compile(r"\s+")

HTML_TAG_PATTERN = re.compile(r"<[^>]+>")

NON_WORD_PATTERN = re.compile(r"[^\w\s'-]", re.UNICODE)

DEFAULT_STOPWORDS = frozenset({
    "a", "an", "and", "are", "as", "at", "be", "been",
    "being", "but", "by", "can", "could", "did", "do",
    "does", "for", "from", "had", "has", "have", "he",
    "her", "here", "hers", "him", "his", "how", "i",
    "if", "in", "into", "is", "it", "its", "may",
    "me", "might", "more", "most", "my", "no", "not",
    "of", "on", "or", "our", "ours", "out", "over",
    "she", "should", "so", "some", "such", "than",
    "that", "the", "their", "them", "then", "there",
    "these", "they", "this", "those", "through", "to",
    "too", "under", "up", "us", "very", "was", "we",
    "were", "what", "when", "where", "which", "while",
    "who", "why", "will", "with", "would", "you",
    "your", "yours", "www", "http", "https", "com",
})


# ============================================================
# GENERAL HELPERS
# ============================================================

def normalize_text(value: Any) -> str:
    """Normalize whitespace without changing the source record."""

    if value is None:
        return ""

    if isinstance(value, Mapping):
        value = value.get(
            "text",
            value.get("content", ""),
        )

    return WHITESPACE_PATTERN.sub(
        " ",
        str(value),
    ).strip()


def normalize_term(value: Any) -> str:
    """Normalize a keyword or phrase for comparison."""

    return normalize_text(value).casefold()


def strip_html(value: Any) -> str:
    """Remove HTML tags from text supplied by an extractor."""

    text = normalize_text(value)

    text = HTML_TAG_PATTERN.sub(" ", text)

    return WHITESPACE_PATTERN.sub(
        " ",
        text,
    ).strip()


def extract_words(value: Any) -> list[str]:
    """Extract normalized word tokens."""

    text = strip_html(value).casefold()

    return [
        token
        for token in WORD_PATTERN.findall(text)
        if token
    ]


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

    except (TypeError, ValueError, OverflowError):
        return default


def safe_int(
    value: Any,
    *,
    default: int = 0,
) -> int:

    try:
        return int(value)
    except (TypeError, ValueError, OverflowError):
        return default


def get_value(
    obj: Any,
    *names: str,
    default: Any = None,
) -> Any:
    """Read a value from mappings or model objects."""

    if isinstance(obj, Mapping):

        for name in names:

            value = obj.get(name)

            if value is not None:
                return value

    for name in names:

        try:
            value = getattr(obj, name)

            if value is not None:
                return value

        except (AttributeError, TypeError):
            continue

    for method_name in ("model_dump", "to_dict", "dict"):

        method = getattr(obj, method_name, None)

        if callable(method):

            try:
                converted = method()

                if isinstance(converted, Mapping):
                    return get_value(
                        converted,
                        *names,
                        default=default,
                    )

            except Exception:
                LOGGER.debug(
                    "Could not convert model using %s",
                    method_name,
                    exc_info=True,
                )

    return default


def stable_id(*parts: Any) -> str:

    raw = "|".join(
        normalize_text(part)
        for part in parts
    )

    return hashlib.sha256(
        raw.encode(
            "utf-8",
            errors="replace",
        )
    ).hexdigest()[:24]


def unique_strings(
    values: Iterable[Any],
) -> list[str]:

    result = []
    seen = set()

    for value in values:

        text = normalize_text(value)

        normalized = normalize_term(text)

        if not normalized or normalized in seen:
            continue

        seen.add(normalized)
        result.append(text)

    return result


def percentage(
    numerator: float,
    denominator: float,
) -> float | None:

    if denominator <= 0:
        return None

    return round(
        numerator / denominator * 100,
        4,
    )


# ============================================================
# PAGE NORMALIZATION
# ============================================================

def normalize_page_record(
    page: Any,
    index: int,
) -> dict[str, Any] | None:
    """Convert a page record into a keyword-analysis record."""

    # Support PageDataResult-style wrappers.
    page = get_value(
        page,
        "page",
        default=page,
    )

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
        "url",
        "requested_url",
        "canonical_url",
    )

    if isinstance(url, Mapping):
        url = get_value(url, "url", "href")

    if not url:
        return None

    # Read common page fields.
    title = get_value(
        page,
        "title",
    )

    description = get_value(
        page,
        "meta_description",
        "description",
        "meta_desc",
    )

    headings = get_value(
        page,
        "headings",
        "heading_data",
        default={},
    )

    if not isinstance(headings, Mapping):
        headings = {}

    # Support heading extraction in several common shapes.
    h1 = get_value(
        page,
        "h1",
        "h1_text",
        default=headings.get("h1", []),
    )

    h2 = get_value(
        page,
        "h2",
        "h2_text",
        default=headings.get("h2", []),
    )

    h3 = get_value(
        page,
        "h3",
        "h3_text",
        default=headings.get("h3", []),
    )

    content = get_value(
        page,
        "main_content",
        "content_text",
        "extracted_text",
        "body_text",
        "text_content",
        "content",
        default="",
    )

    if isinstance(content, Mapping):
        content = get_value(
            content,
            "text",
            "content_text",
            "main_text",
            default="",
        )

    if isinstance(content, (list, tuple)):
        content = " ".join(
            normalize_text(item)
            for item in content
        )

    images = get_value(
        page,
        "images",
        "image_records",
        default=[],
    )

    if not isinstance(images, (list, tuple)):
        images = []

    image_alt_texts = []

    for image in images:

        alt = get_value(
            image,
            "alt",
            "alt_text",
            "alternative_text",
        )

        if alt:
            image_alt_texts.append(
                normalize_text(alt)
            )

    canonical = get_value(
        page,
        "canonical_url",
        "canonical",
    )

    return {
        "page_id": str(page_id),
        "url": normalize_text(url),
        "title": normalize_text(title),
        "description": normalize_text(description),
        "h1": unique_strings(
            h1 if isinstance(h1, (list, tuple)) else [h1]
        ),
        "h2": unique_strings(
            h2 if isinstance(h2, (list, tuple)) else [h2]
        ),
        "h3": unique_strings(
            h3 if isinstance(h3, (list, tuple)) else [h3]
        ),
        "content": strip_html(content),
        "image_alt_texts": unique_strings(image_alt_texts),
        "canonical_url": normalize_text(canonical) or None,
    }


# ============================================================
# KEYWORD MATCHING
# ============================================================

def count_phrase_occurrences(
    text: str,
    phrase: str,
) -> int:
    """Count complete word/phrase occurrences, not substrings."""

    normalized_text = normalize_term(text)
    normalized_phrase = normalize_term(phrase)

    if not normalized_text or not normalized_phrase:
        return 0

    pattern = (
        r"(?<!\w)"
        + re.escape(normalized_phrase)
        + r"(?!\w)"
    )

    return len(
        re.findall(
            pattern,
            normalized_text,
            flags=re.UNICODE,
        )
    )


def analyze_keyword_placement(
    page: Mapping[str, Any],
    keyword: str,
) -> dict[str, Any]:
    """Measure a keyword across available page elements."""

    title = page.get("title", "")
    description = page.get("description", "")
    h1 = page.get("h1", [])
    h2 = page.get("h2", [])
    h3 = page.get("h3", [])
    content = page.get("content", "")
    alt_text = page.get("image_alt_texts", [])
    url = page.get("url", "")

    h1_text = " ".join(h1)
    h2_text = " ".join(h2)
    h3_text = " ".join(h3)
    alt_text_combined = " ".join(alt_text)

    fields = {
        "title": title,
        "meta_description": description,
        "h1": h1_text,
        "h2": h2_text,
        "h3": h3_text,
        "body": content,
        "image_alt": alt_text_combined,
        "url": url,
    }

    placements = {
        name: count_phrase_occurrences(
            value,
            keyword,
        )
        for name, value in fields.items()
    }

    total_occurrences = sum(
        placements.values()
    )

    body_words = extract_words(content)

    density = percentage(
        placements["body"],
        len(body_words),
    )

    return {
        "keyword": keyword,
        "normalized_keyword": normalize_term(keyword),
        "total_occurrences": total_occurrences,
        "body_occurrences": placements["body"],
        "density_percentage": density,
        "placements": placements,
        "in_title": placements["title"] > 0,
        "in_meta_description": (
            placements["meta_description"] > 0
        ),
        "in_h1": placements["h1"] > 0,
        "in_h2": placements["h2"] > 0,
        "in_h3": placements["h3"] > 0,
        "in_body": placements["body"] > 0,
        "in_image_alt": placements["image_alt"] > 0,
        "in_url": placements["url"] > 0,
        "present": total_occurrences > 0,
    }


# ============================================================
# TOP TERM AND TOPIC EXTRACTION
# ============================================================

def extract_ngrams(
    words: Sequence[str],
    *,
    max_ngram: int = DEFAULT_MAX_NGRAM,
    stopwords: frozenset[str] = DEFAULT_STOPWORDS,
) -> Counter[str]:

    counts: Counter[str] = Counter()

    for size in range(1, max_ngram + 1):

        if len(words) < size:
            continue

        for index in range(len(words) - size + 1):

            gram = words[index:index + size]

            if size == 1 and gram[0] in stopwords:
                continue

            # Avoid phrases beginning or ending with stopwords.
            if size > 1 and (
                gram[0] in stopwords
                or gram[-1] in stopwords
            ):
                continue

            if any(len(token) < 2 for token in gram):
                continue

            counts[" ".join(gram)] += 1

    return counts


def extract_top_terms(
    text: str,
    *,
    top_n: int = DEFAULT_TOP_TERMS,
    min_frequency: int = DEFAULT_MIN_TERM_FREQUENCY,
    max_ngram: int = DEFAULT_MAX_NGRAM,
    stopwords: frozenset[str] = DEFAULT_STOPWORDS,
) -> list[dict[str, Any]]:
    """Extract descriptive frequent terms and phrases."""

    words = extract_words(text)

    counts = extract_ngrams(
        words,
        max_ngram=max_ngram,
        stopwords=stopwords,
    )

    results = []

    for term, frequency in counts.most_common():

        if frequency < min_frequency:
            continue

        results.append({
            "term": term,
            "normalized_term": term,
            "word_count": len(term.split()),
            "occurrences": frequency,
            "density_percentage": percentage(
                frequency,
                len(words),
            ),
        })

        if len(results) >= max(0, top_n):
            break

    return results


def extract_topic_candidates(
    text: str,
    *,
    top_n: int = 15,
    max_ngram: int = 3,
) -> list[dict[str, Any]]:
    """Extract candidate topics from repeated terms and phrases.

    These are on-page textual candidates, not semantic topic labels.
    """

    candidates = extract_top_terms(
        text,
        top_n=top_n,
        min_frequency=2,
        max_ngram=max_ngram,
    )

    for item in candidates:

        item["candidate_type"] = (
            "phrase"
            if item["word_count"] > 1
            else "term"
        )

        item["interpretation"] = (
            "Repeated on-page term; review context before "
            "treating it as a topic."
        )

    return candidates


# ============================================================
# GOOGLE SEARCH CONSOLE EVIDENCE
# ============================================================

def normalize_gsc_record(
    record: Any,
) -> dict[str, Any] | None:
    """Normalize optional Google Search Console query evidence."""

    data = (
        dict(record)
        if isinstance(record, Mapping)
        else {}
    )

    query = normalize_text(
        get_value(
            data,
            "query",
            "keyword",
            "search_query",
        )
    )

    if not query:
        return None

    clicks = safe_int(
        get_value(data, "clicks"),
    )

    impressions = safe_int(
        get_value(data, "impressions"),
    )

    ctr = safe_float(
        get_value(data, "ctr"),
    )

    position = safe_float(
        get_value(data, "position", "average_position"),
    )

    # GSC commonly returns CTR as a fraction, but callers may
    # also provide percentages. Preserve the source convention.
    if ctr is not None:
        ctr_percentage = (
            round(ctr * 100, 4)
            if 0 <= ctr <= 1
            else round(ctr, 4)
        )
    else:
        ctr_percentage = (
            percentage(clicks, impressions)
            if impressions > 0
            else None
        )

    return {
        "query": query,
        "normalized_query": normalize_term(query),
        "page": normalize_text(
            get_value(data, "page", "url", "page_url")
        ) or None,
        "clicks": clicks,
        "impressions": impressions,
        "ctr": ctr,
        "ctr_percentage": ctr_percentage,
        "average_position": position,
        "source": "google_search_console",
        "evidence_available": True,
    }


def index_gsc_evidence(
    records: Iterable[Any] | None,
) -> dict[str, list[dict[str, Any]]]:

    indexed: dict[
        str,
        list[dict[str, Any]]
    ] = defaultdict(list)

    if records is None:
        return indexed

    for raw in records:

        item = normalize_gsc_record(raw)

        if item is None:
            continue

        indexed[item["normalized_query"]].append(item)

    return indexed


# ============================================================
# RESULT MODELS
# ============================================================

@dataclass(slots=True)
class PageKeywordAnalysis:
    """Keyword intelligence for one crawled page."""

    page_id: str
    url: str

    word_count: int

    configured_keyword_count: int
    matched_keyword_count: int

    keyword_results: list[dict[str, Any]]

    top_terms: list[dict[str, Any]]
    topic_candidates: list[dict[str, Any]]

    primary_keyword_candidates: list[str]

    gsc_queries: list[dict[str, Any]]

    diagnostics: list[dict[str, Any]] = field(
        default_factory=list
    )

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(slots=True)
class KeywordMapping:
    """Mapping between one keyword and matching pages."""

    keyword: str
    normalized_keyword: str

    matched_page_count: int
    matched_page_ids: list[str]
    matched_urls: list[str]

    placement_summary: dict[str, int]

    total_body_occurrences: int

    gsc_clicks: int | None
    gsc_impressions: int | None
    gsc_ctr_percentage: float | None
    gsc_average_position: float | None

    gsc_evidence_available: bool

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(slots=True)
class KeywordCannibalizationCandidate:
    """Potential competing page-to-keyword mapping."""

    candidate_id: str

    keyword: str

    page_ids: list[str]
    urls: list[str]

    page_count: int

    confidence: float

    evidence: dict[str, Any]

    status: str = "requires_review"

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(slots=True)
class KeywordIntelligenceResult:
    """Complete keyword intelligence output."""

    audit_id: str | None

    total_pages: int
    analyzed_pages: int
    skipped_pages: int

    page_results: list[dict[str, Any]]

    keyword_mappings: list[dict[str, Any]]

    topic_summary: list[dict[str, Any]]

    cannibalization_candidates: list[dict[str, Any]]

    unassigned_pages: list[dict[str, Any]]

    diagnostics: list[dict[str, Any]]

    summary: dict[str, Any]

    configuration: dict[str, Any]

    schema_version: str = KEYWORD_INTELLIGENCE_VERSION

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


# ============================================================
# KEYWORD INTELLIGENCE ENGINE
# ============================================================

class KeywordIntelligence:
    """Analyze page-level keyword and topic relationships."""

    def __init__(
        self,
        *,
        keywords: Iterable[str] | None = None,
        stopwords: Iterable[str] | None = None,
        top_terms: int = DEFAULT_TOP_TERMS,
        max_terms_per_page: int = DEFAULT_MAX_TERMS_PER_PAGE,
        max_keywords: int = DEFAULT_MAX_KEYWORDS,
        max_ngram: int = DEFAULT_MAX_NGRAM,
        min_term_frequency: int = DEFAULT_MIN_TERM_FREQUENCY,
        min_term_length: int = DEFAULT_MIN_TERM_LENGTH,
        cannibalization_threshold: float = (
            DEFAULT_CANNIBALIZATION_THRESHOLD
        ),
        detect_cannibalization: bool = True,
    ) -> None:

        if top_terms < 0:
            raise ValueError("top_terms cannot be negative.")

        if max_terms_per_page < 1:
            raise ValueError(
                "max_terms_per_page must be at least 1."
            )

        if max_keywords < 1:
            raise ValueError(
                "max_keywords must be at least 1."
            )

        if not 1 <= max_ngram <= 5:
            raise ValueError(
                "max_ngram must be between 1 and 5."
            )

        if not 0 <= cannibalization_threshold <= 1:
            raise ValueError(
                "cannibalization_threshold must be between 0 and 1."
            )

        self.keywords = unique_strings(
            keywords or []
        )[:max_keywords]

        self.stopwords = frozenset(
            normalize_term(word)
            for word in (
                stopwords
                if stopwords is not None
                else DEFAULT_STOPWORDS
            )
        )

        self.top_terms = top_terms
        self.max_terms_per_page = max_terms_per_page
        self.max_keywords = max_keywords
        self.max_ngram = max_ngram
        self.min_term_frequency = min_term_frequency
        self.min_term_length = min_term_length

        self.cannibalization_threshold = (
            cannibalization_threshold
        )

        self.detect_cannibalization = (
            detect_cannibalization
        )

    # --------------------------------------------------------
    # SINGLE PAGE ANALYSIS
    # --------------------------------------------------------

    def analyze_page(
        self,
        page: Mapping[str, Any],
        *,
        gsc_index: Mapping[str, list[dict[str, Any]]] | None = None,
    ) -> PageKeywordAnalysis:

        content = page["content"]

        words = extract_words(content)

        keyword_results = []

        for keyword in self.keywords:

            result = analyze_keyword_placement(
                page,
                keyword,
            )

            if gsc_index:

                result["gsc_evidence"] = (
                    gsc_index.get(
                        result["normalized_keyword"],
                        [],
                    )
                )

            else:

                result["gsc_evidence"] = []

            keyword_results.append(result)

        matched = [
            item
            for item in keyword_results
            if item["present"]
        ]

        top_terms = extract_top_terms(
            content,
            top_n=min(
                self.top_terms,
                self.max_terms_per_page,
            ),
            min_frequency=self.min_term_frequency,
            max_ngram=self.max_ngram,
            stopwords=self.stopwords,
        )

        topic_candidates = extract_topic_candidates(
            content,
            top_n=min(15, self.top_terms),
            max_ngram=self.max_ngram,
        )

        # Candidate primary keywords are descriptive only.
        # This does not claim that a page has one objectively
        # correct target keyword.
        primary_candidates = [
            item["keyword"]
            for item in sorted(
                matched,
                key=lambda item: (
                    item["in_title"],
                    item["in_h1"],
                    item["in_body"],
                    item["total_occurrences"],
                ),
                reverse=True,
            )[:5]
        ]

        diagnostics = []

        if not content:
            diagnostics.append({
                "code": "KEYWORD_CONTENT_UNAVAILABLE",
                "message": (
                    "Page text was unavailable; keyword analysis "
                    "is limited to page metadata."
                ),
                "severity": "info",
            })

        if not self.keywords:
            diagnostics.append({
                "code": "NO_CONFIGURED_KEYWORDS",
                "message": (
                    "No configured target keywords were supplied. "
                    "Only discovered terms and topics are reported."
                ),
                "severity": "info",
            })

        return PageKeywordAnalysis(
            page_id=page["page_id"],
            url=page["url"],
            word_count=len(words),
            configured_keyword_count=len(self.keywords),
            matched_keyword_count=len(matched),
            keyword_results=keyword_results,
            top_terms=top_terms,
            topic_candidates=topic_candidates,
            primary_keyword_candidates=primary_candidates,
            gsc_queries=[
                item
                for keyword in keyword_results
                for item in keyword["gsc_evidence"]
            ],
            diagnostics=diagnostics,
        )

    # --------------------------------------------------------
    # KEYWORD-TO-PAGE MAPPING
    # --------------------------------------------------------

    def _build_keyword_mappings(
        self,
        page_results: list[PageKeywordAnalysis],
        gsc_index: Mapping[str, list[dict[str, Any]]],
    ) -> list[dict[str, Any]]:

        mappings = []

        for keyword in self.keywords:

            normalized = normalize_term(keyword)

            matching = []

            for page in page_results:

                for result in page.keyword_results:

                    if (
                        result["normalized_keyword"]
                        == normalized
                        and result["present"]
                    ):
                        matching.append(
                            (page, result)
                        )
                        break

            placement_summary = Counter()

            total_body_occurrences = 0

            for _, result in matching:

                for name, count in result["placements"].items():

                    if count > 0:
                        placement_summary[name] += 1

                total_body_occurrences += (
                    result["body_occurrences"]
                )

            gsc_records = gsc_index.get(
                normalized,
                [],
            )

            gsc_clicks = (
                sum(item["clicks"] for item in gsc_records)
                if gsc_records
                else None
            )

            gsc_impressions = (
                sum(item["impressions"] for item in gsc_records)
                if gsc_records
                else None
            )

            if gsc_records:

                weighted_ctr = (
                    gsc_clicks / gsc_impressions * 100
                    if gsc_impressions
                    else None
                )

                positions = [
                    (
                        item["average_position"],
                        item["impressions"],
                    )
                    for item in gsc_records
                    if item["average_position"] is not None
                ]

                weighted_position = None

                if positions:

                    total_weight = sum(
                        weight for _, weight in positions
                    )

                    if total_weight > 0:

                        weighted_position = sum(
                            position * weight
                            for position, weight in positions
                        ) / total_weight

            else:
                weighted_ctr = None
                weighted_position = None

            mapping = KeywordMapping(
                keyword=keyword,
                normalized_keyword=normalized,
                matched_page_count=len(matching),
                matched_page_ids=[
                    page.page_id
                    for page, _ in matching
                ],
                matched_urls=[
                    page.url
                    for page, _ in matching
                ],
                placement_summary=dict(
                    placement_summary
                ),
                total_body_occurrences=total_body_occurrences,
                gsc_clicks=gsc_clicks,
                gsc_impressions=gsc_impressions,
                gsc_ctr_percentage=(
                    round(weighted_ctr, 4)
                    if weighted_ctr is not None
                    else None
                ),
                gsc_average_position=(
                    round(weighted_position, 3)
                    if weighted_position is not None
                    else None
                ),
                gsc_evidence_available=bool(gsc_records),
            )

            mappings.append(
                mapping.to_dict()
            )

        return mappings

    # --------------------------------------------------------
    # CANNIBALIZATION CANDIDATES
    # --------------------------------------------------------

    def _find_cannibalization_candidates(
        self,
        mappings: list[dict[str, Any]],
        gsc_index: Mapping[str, list[dict[str, Any]]],
    ) -> list[dict[str, Any]]:

        if not self.detect_cannibalization:
            return []

        candidates = []

        for mapping in mappings:

            if mapping["matched_page_count"] < 2:
                continue

            keyword = mapping["normalized_keyword"]

            # Matching a keyword on several pages is not enough
            # by itself to prove cannibalization.
            # A candidate requires overlapping GSC query evidence
            # OR a high-confidence repeated target placement.
            gsc_records = gsc_index.get(
                keyword,
                [],
            )

            gsc_pages = {
                normalize_text(item.get("page"))
                for item in gsc_records
                if item.get("page")
            }

            matched_urls = set(
                mapping["matched_urls"]
            )

            shared_gsc_pages = (
                matched_urls.intersection(gsc_pages)
            )

            title_coverage = mapping[
                "placement_summary"
            ].get("title", 0)

            h1_coverage = mapping[
                "placement_summary"
            ].get("h1", 0)

            matching_count = mapping[
                "matched_page_count"
            ]

            title_ratio = title_coverage / matching_count
            h1_ratio = h1_coverage / matching_count

            confidence = 0.0

            evidence = {
                "multiple_pages_match_keyword": True,
                "title_placement_page_count": title_coverage,
                "h1_placement_page_count": h1_coverage,
                "shared_gsc_page_count": len(shared_gsc_pages),
                "gsc_evidence_available": bool(gsc_records),
                "warning": (
                    "Keyword overlap alone does not prove "
                    "search cannibalization."
                ),
            }

            if shared_gsc_pages:
                confidence += 0.5

            if title_ratio >= self.cannibalization_threshold:
                confidence += 0.25

            if h1_ratio >= self.cannibalization_threshold:
                confidence += 0.25

            # Without search performance evidence, this is
            # strictly a content-overlap candidate.
            if not gsc_records:
                confidence = min(
                    confidence,
                    0.49,
                )

                evidence["classification"] = (
                    "on_page_keyword_overlap"
                )

            else:
                evidence["classification"] = (
                    "potential_search_cannibalization"
                )

            candidate = KeywordCannibalizationCandidate(
                candidate_id=stable_id(
                    "cannibalization",
                    keyword,
                    *mapping["matched_page_ids"],
                ),
                keyword=mapping["keyword"],
                page_ids=mapping["matched_page_ids"],
                urls=mapping["matched_urls"],
                page_count=matching_count,
                confidence=round(
                    min(confidence, 1.0),
                    4,
                ),
                evidence=evidence,
            )

            candidates.append(
                candidate.to_dict()
            )

        return candidates

    # --------------------------------------------------------
    # TOPIC SUMMARY
    # --------------------------------------------------------

    @staticmethod
    def _build_topic_summary(
        page_results: list[PageKeywordAnalysis],
    ) -> list[dict[str, Any]]:

        topic_pages: dict[
            str,
            dict[str, Any]
        ] = {}

        for page in page_results:

            for topic in page.topic_candidates:

                key = topic["normalized_term"]

                item = topic_pages.setdefault(
                    key,
                    {
                        "topic": topic["term"],
                        "normalized_topic": key,
                        "page_ids": [],
                        "urls": [],
                        "total_occurrences": 0,
                    },
                )

                item["page_ids"].append(
                    page.page_id
                )

                item["urls"].append(
                    page.url
                )

                item["total_occurrences"] += (
                    topic["occurrences"]
                )

        results = list(
            topic_pages.values()
        )

        for item in results:

            item["page_count"] = len(
                item["page_ids"]
            )

        results.sort(
            key=lambda item: (
                item["page_count"],
                item["total_occurrences"],
            ),
            reverse=True,
        )

        return results

    # --------------------------------------------------------
    # COMPLETE AUDIT ANALYSIS
    # --------------------------------------------------------

    def analyze(
        self,
        pages: Iterable[Any],
        *,
        audit_id: str | None = None,
        gsc_data: Iterable[Any] | None = None,
    ) -> KeywordIntelligenceResult:
        """Analyze keywords across all supplied crawled pages."""

        normalized_pages = []
        diagnostics = []

        raw_pages = list(pages)

        for index, raw_page in enumerate(raw_pages):

            try:

                page = normalize_page_record(
                    raw_page,
                    index,
                )

                if page is None:

                    diagnostics.append({
                        "code": "KEYWORD_PAGE_SKIPPED",
                        "page_index": index,
                        "message": (
                            "Page has no usable URL and was skipped."
                        ),
                        "severity": "warning",
                    })

                    continue

                normalized_pages.append(page)

            except Exception as exc:

                diagnostics.append({
                    "code": "KEYWORD_PAGE_NORMALIZATION_ERROR",
                    "page_index": index,
                    "message": (
                        f"{type(exc).__name__}: {exc}"
                    ),
                    "severity": "warning",
                })

        gsc_index = index_gsc_evidence(
            gsc_data
        )

        page_results = []

        for page in normalized_pages:

            try:

                result = self.analyze_page(
                    page,
                    gsc_index=gsc_index,
                )

                page_results.append(result)

                diagnostics.extend(
                    result.diagnostics
                )

            except Exception as exc:

                diagnostics.append({
                    "code": "KEYWORD_PAGE_ANALYSIS_ERROR",
                    "page_id": page["page_id"],
                    "url": page["url"],
                    "message": (
                        f"{type(exc).__name__}: {exc}"
                    ),
                    "severity": "warning",
                })

        mappings = self._build_keyword_mappings(
            page_results,
            gsc_index,
        )

        cannibalization = (
            self._find_cannibalization_candidates(
                mappings,
                gsc_index,
            )
        )

        topics = self._build_topic_summary(
            page_results
        )

        assigned_ids = {
            page_id
            for mapping in mappings
            if mapping["matched_page_count"]
            for page_id in mapping["matched_page_ids"]
        }

        unassigned_pages = [
            {
                "page_id": page.page_id,
                "url": page.url,
                "reason": (
                    "No configured keyword matched this page."
                    if self.keywords
                    else "No configured keywords were supplied."
                ),
            }
            for page in page_results
            if page.page_id not in assigned_ids
        ]

        matched_keyword_count = sum(
            mapping["matched_page_count"] > 0
            for mapping in mappings
        )

        total_page_keyword_matches = sum(
            mapping["matched_page_count"]
            for mapping in mappings
        )

        gsc_query_count = sum(
            len(items)
            for items in gsc_index.values()
        )

        summary = {
            "total_pages": len(raw_pages),
            "analyzed_pages": len(page_results),
            "skipped_pages": (
                len(raw_pages) - len(page_results)
            ),
            "configured_keyword_count": len(
                self.keywords
            ),
            "matched_configured_keyword_count": (
                matched_keyword_count
            ),
            "unmatched_configured_keyword_count": (
                len(self.keywords) - matched_keyword_count
            ),
            "page_keyword_match_count": (
                total_page_keyword_matches
            ),
            "unassigned_page_count": len(
                unassigned_pages
            ),
            "topic_candidate_count": len(topics),
            "cannibalization_candidate_count": len(
                cannibalization
            ),
            "gsc_evidence_available": bool(gsc_query_count),
            "gsc_query_record_count": gsc_query_count,
            "diagnostic_count": len(diagnostics),
            "search_volume_available": False,
            "keyword_rankings_available": bool(gsc_query_count),
            "keyword_density_is_ranking_factor": False,
        }

        configuration = {
            "top_terms": self.top_terms,
            "max_terms_per_page": self.max_terms_per_page,
            "max_keywords": self.max_keywords,
            "max_ngram": self.max_ngram,
            "min_term_frequency": self.min_term_frequency,
            "min_term_length": self.min_term_length,
            "cannibalization_threshold": (
                self.cannibalization_threshold
            ),
            "detect_cannibalization": (
                self.detect_cannibalization
            ),
            "configured_keywords": list(
                self.keywords
            ),
            "gsc_optional": True,
        }

        return KeywordIntelligenceResult(
            audit_id=audit_id,
            total_pages=len(raw_pages),
            analyzed_pages=len(page_results),
            skipped_pages=(
                len(raw_pages) - len(page_results)
            ),
            page_results=[
                result.to_dict()
                for result in page_results
            ],
            keyword_mappings=mappings,
            topic_summary=topics,
            cannibalization_candidates=cannibalization,
            unassigned_pages=unassigned_pages,
            diagnostics=diagnostics,
            summary=summary,
            configuration=configuration,
        )

    def run(
        self,
        pages: Iterable[Any],
        *,
        audit_id: str | None = None,
        gsc_data: Iterable[Any] | None = None,
    ) -> KeywordIntelligenceResult:
        """Alias for analyze()."""

        return self.analyze(
            pages,
            audit_id=audit_id,
            gsc_data=gsc_data,
        )


# ============================================================
# CONVENIENCE FUNCTIONS
# ============================================================

def analyze_keywords(
    pages: Iterable[Any],
    *,
    keywords: Iterable[str] | None = None,
    audit_id: str | None = None,
    gsc_data: Iterable[Any] | None = None,
) -> dict[str, Any]:
    """Analyze page keywords and return a JSON-compatible dictionary."""

    engine = KeywordIntelligence(
        keywords=keywords,
    )

    return engine.analyze(
        pages,
        audit_id=audit_id,
        gsc_data=gsc_data,
    ).to_dict()


def analyze_single_page(
    page: Any,
    *,
    keywords: Iterable[str] | None = None,
) -> dict[str, Any]:
    """Analyze keywords for one page."""

    engine = KeywordIntelligence(
        keywords=keywords,
        detect_cannibalization=False,
    )

    result = engine.analyze(
        [page]
    )

    if result.page_results:
        return result.page_results[0]

    return {}


def summarize_keyword_intelligence(
    result: KeywordIntelligenceResult | Mapping[str, Any],
) -> dict[str, Any]:
    """Return aggregate keyword intelligence statistics."""

    if isinstance(result, KeywordIntelligenceResult):
        data = result.to_dict()

    elif isinstance(result, Mapping):
        data = dict(result)

    else:
        raise TypeError(
            "Expected KeywordIntelligenceResult or mapping."
        )

    return dict(
        data.get("summary", {})
    )


# ============================================================
# PUBLIC EXPORTS
# ============================================================

__all__ = [
    "KEYWORD_INTELLIGENCE_VERSION",
    "DEFAULT_TOP_TERMS",
    "DEFAULT_MAX_TERMS_PER_PAGE",
    "DEFAULT_MAX_KEYWORDS",
    "DEFAULT_MAX_NGRAM",
    "DEFAULT_CANNIBALIZATION_THRESHOLD",
    "PageKeywordAnalysis",
    "KeywordMapping",
    "KeywordCannibalizationCandidate",
    "KeywordIntelligenceResult",
    "KeywordIntelligence",
    "normalize_text",
    "normalize_term",
    "extract_words",
    "extract_top_terms",
    "extract_topic_candidates",
    "analyze_keyword_placement",
    "normalize_gsc_record",
    "index_gsc_evidence",
    "normalize_page_record",
    "analyze_keywords",
    "analyze_single_page",
    "summarize_keyword_intelligence",
]
