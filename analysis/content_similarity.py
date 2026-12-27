"""
SEO Auditor - Content Similarity and Paragraph Overlap Engine.

File: analysis/content_similarity.py

Responsibilities:
- Orchestrate exact and near-duplicate content analysis.
- Reuse the canonical duplicate engine in analysis/duplicates.py.
- Reuse main-content selection from analysis/content_analysis.py.
- Compare matching and unique paragraphs between pages.
- Preserve page identity, evidence and comparison coverage.
- Bound pairwise comparisons for large crawls.
- Report missing/truncated content without treating it as a clean result.
- Return structured, JSON-compatible analysis data.

Architecture:
- Analysis only: no crawling, HTTP requests or file writes.
- Does not modify extracted page records.
- Does not classify similarity as a confirmed SEO issue.
- Similarity is an observation; human/rule-based review determines its impact.
- Content similarity alone does not prove keyword cannibalisation.

Python: 3.11+
Dependencies: project modules and Python standard library.
Optional MinHash/LSH support is inherited from analysis/duplicates.py.
"""

from __future__ import annotations

import logging
import re

from dataclasses import asdict, dataclass
from itertools import combinations
from typing import Any, Iterable, Mapping, Sequence

from .content_analysis import extract_content_record
from .duplicates import (
    DuplicateAnalyzer,
    build_shingles,
    jaccard_similarity,
)

LOGGER = logging.getLogger(__name__)


# ============================================================
# CONSTANTS
# ============================================================

CONTENT_SIMILARITY_SCHEMA_VERSION = "1.0"

DEFAULT_SIMILARITY_THRESHOLD = 0.85
DEFAULT_SHINGLE_SIZE = 5
DEFAULT_MIN_CONTENT_WORDS = 20
DEFAULT_MAX_CONTENT_CHARS = 500_000
DEFAULT_MAX_SHINGLES_PER_PAGE = 20_000
DEFAULT_MAX_PAIR_COMPARISONS = 100_000
DEFAULT_MAX_PAGES_FOR_FALLBACK = 2_000

DEFAULT_PARAGRAPH_SIMILARITY_THRESHOLD = 0.80
DEFAULT_MIN_PARAGRAPH_WORDS = 8
DEFAULT_MAX_PARAGRAPH_PAIRS = 20_000
DEFAULT_MAX_PARAGRAPH_MATCHES_PER_PAIR = 100
DEFAULT_MAX_PARAGRAPH_TEXT_CHARS = 4_000

WORD_PATTERN = re.compile(
    r"[^\W_]+(?:['’][^\W_]+)*",
    re.UNICODE,
)

WHITESPACE_PATTERN = re.compile(r"\s+")

EXCLUDED_CONTENT_REGIONS = {
    "navigation",
    "header",
    "footer",
    "sidebar",
    "form",
}

PARAGRAPH_TAGS = {
    "p",
    "paragraph",
    "blockquote",
    "li",
    "list_item",
    "dd",
}


# ============================================================
# GENERAL HELPERS
# ============================================================

def _as_mapping(value: Any) -> Mapping[str, Any]:
    """Convert supported objects into mappings without mutating them."""

    if isinstance(value, Mapping):
        return value

    converter = getattr(value, "to_dict", None)

    if callable(converter):
        try:
            converted = converter()

            if isinstance(converted, Mapping):
                return converted

        except Exception:
            LOGGER.debug(
                "Could not convert %s to a mapping.",
                type(value).__name__,
                exc_info=True,
            )

    return {}


def _get_value(
    value: Any,
    *names: str,
    default: Any = None,
) -> Any:
    """Read the first available field from a mapping or object."""

    if value is None:
        return default

    mapping = _as_mapping(value)

    for name in names:
        if name in mapping and mapping[name] is not None:
            return mapping[name]

    for name in names:
        try:
            result = getattr(value, name)

            if result is not None:
                return result

        except (AttributeError, TypeError):
            continue

    return default


def _normalize_paragraph(value: Any) -> str:
    """Normalize whitespace and case for paragraph matching."""

    if value is None:
        return ""

    return WHITESPACE_PATTERN.sub(
        " ",
        str(value),
    ).strip().casefold()


def _paragraph_words(value: str) -> list[str]:
    """Extract Unicode-aware words from a paragraph."""

    return [
        word.casefold()
        for word in WORD_PATTERN.findall(value or "")
    ]


def _bounded_text(
    value: str,
    *,
    maximum: int = DEFAULT_MAX_PARAGRAPH_TEXT_CHARS,
) -> tuple[str, bool]:
    """Return bounded display text and whether it was truncated."""

    if len(value) <= maximum:
        return value, False

    return value[:maximum], True


def _extract_existing_content_hash(page: Any) -> str | None:
    """
    Find a complete extracted content hash when one is available.

    A complete source fingerprint may still support exact duplicate
    detection when the actual text is too large for local comparison.
    """

    page_data = _get_value(
        page,
        "page",
        default=page,
    )

    direct_hash = _get_value(
        page,
        "main_content_hash",
        "content_hash",
        "normalized_content_hash",
    )

    if not direct_hash:
        direct_hash = _get_value(
            page_data,
            "main_content_hash",
            "content_hash",
            "normalized_content_hash",
        )

    if direct_hash:
        return str(direct_hash)

    extraction_results = _as_mapping(
        _get_value(
            page,
            "extraction_results",
            default=_get_value(
                page_data,
                "extraction_results",
                default={},
            ),
        )
    )

    for representation in ("source", "rendered"):
        representation_data = _as_mapping(
            extraction_results.get(representation, {})
        )

        content_data = _as_mapping(
            representation_data.get("content", {})
        )

        payload = content_data.get(
            "source" if representation == "source" else "rendered"
        )

        if payload is None:
            payload = content_data.get("source")

        payload_data = _as_mapping(payload)

        content_hash = _get_value(
            payload_data,
            "main_content_hash",
            "content_hash",
        )

        if content_hash:
            return str(content_hash)

    return None


def _extract_text_blocks(page: Any) -> list[Any]:
    """
    Locate extracted content blocks.

    Source HTML blocks are preferred. Rendered blocks are used only
    when source blocks are unavailable.
    """

    page_data = _get_value(
        page,
        "page",
        default=page,
    )

    direct_blocks = _get_value(
        page_data,
        "paragraphs",
        "main_content_blocks",
        "content_blocks",
        "text_blocks",
        default=None,
    )

    if direct_blocks:
        return list(direct_blocks)

    extraction_results = _as_mapping(
        _get_value(
            page,
            "extraction_results",
            default={},
        )
    )

    for representation in ("source", "rendered"):
        representation_data = _as_mapping(
            extraction_results.get(representation, {})
        )

        content_data = _as_mapping(
            representation_data.get("content", {})
        )

        payload_key = (
            "source"
            if representation == "source"
            else "rendered"
        )

        payload = content_data.get(payload_key)

        if payload is None:
            payload = content_data.get("source")

        payload_data = _as_mapping(payload)

        blocks = _get_value(
            payload_data,
            "text_blocks",
            "content_blocks",
            "paragraphs",
            default=None,
        )

        if blocks:
            return list(blocks)

    return []


def _paragraphs_from_blocks(
    blocks: Iterable[Any],
) -> list[str]:
    """Extract useful paragraph text while excluding boilerplate regions."""

    paragraphs: list[str] = []
    seen: set[str] = set()

    for block in blocks:
        if isinstance(block, str):
            text = block
            tag_name = "p"
            region = "main"
            hidden = False

        else:
            tag_name = str(
                _get_value(
                    block,
                    "tag_name",
                    "tag",
                    "block_type",
                    "type",
                    default="",
                )
            ).strip().lower()

            region = str(
                _get_value(
                    block,
                    "region",
                    "content_region",
                    default="main",
                )
            ).strip().lower()

            hidden = bool(
                _get_value(
                    block,
                    "hidden",
                    "is_hidden",
                    default=False,
                )
            )

            text = _get_value(
                block,
                "normalized_text",
                "text",
                "content",
                "value",
                default="",
            )

        if hidden:
            continue

        if region in EXCLUDED_CONTENT_REGIONS:
            continue

        if tag_name and tag_name not in PARAGRAPH_TAGS:
            continue

        normalized = WHITESPACE_PATTERN.sub(
            " ",
            str(text or ""),
        ).strip()

        comparison_key = _normalize_paragraph(normalized)

        if not comparison_key or comparison_key in seen:
            continue

        seen.add(comparison_key)
        paragraphs.append(normalized)

    return paragraphs


def _extract_paragraphs(
    page: Any,
    content: str,
) -> list[str]:
    """
    Prefer extracted DOM paragraph blocks.

    Fall back to paragraph-separated main-content text when block
    records are unavailable. Never use navigation/footer text.
    """

    blocks = _extract_text_blocks(page)

    if blocks:
        paragraphs = _paragraphs_from_blocks(blocks)

        if paragraphs:
            return paragraphs

    raw_parts = re.split(
        r"(?:\r?\n\s*){2,}",
        content or "",
    )

    paragraphs = []
    seen: set[str] = set()

    for part in raw_parts:
        normalized = WHITESPACE_PATTERN.sub(
            " ",
            part,
        ).strip()

        comparison_key = _normalize_paragraph(normalized)

        if not comparison_key or comparison_key in seen:
            continue

        seen.add(comparison_key)
        paragraphs.append(normalized)

    return paragraphs


def _normalize_page(
    page: Any,
    index: int,
    *,
    max_content_chars: int,
) -> dict[str, Any]:
    """
    Normalize one input page using the existing content-analysis
    extraction contract.

    Truncated text is not passed to the duplicate engine as though
    it were a complete document.
    """

    record = extract_content_record(
        page,
        index,
        max_content_chars=max_content_chars,
    )

    content = str(record.get("content") or "")
    content_truncated = bool(
        record.get("content_truncated", False)
    )

    page_id = str(
        record.get("page_id") or f"page_{index}"
    )

    url = record.get("url")

    content_hash = _extract_existing_content_hash(page)

    supplied_word_count = record.get(
        "supplied_word_count"
    )

    if supplied_word_count is None and not content_truncated:
        supplied_word_count = len(
            _paragraph_words(content)
        )

    return {
        "page_id": page_id,
        "url": str(url) if url is not None else None,
        "content": content,
        "complete_content": (
            content
            if content and not content_truncated
            else None
        ),
        "content_hash": content_hash,
        "content_truncated": content_truncated,
        "original_content_length": record.get(
            "original_content_length"
        ),
        "word_count": supplied_word_count,
        "content_available": bool(record.get("content_available")),
        "content_source": record.get("content_source"),
        "content_unavailable_reason": record.get(
            "content_unavailable_reason"
        ),
        "extraction_confidence": record.get(
            "extraction_confidence"
        ),
        "paragraphs": (
            _extract_paragraphs(page, content)
            if content and not content_truncated
            else []
        ),
    }


# ============================================================
# RESULT MODELS
# ============================================================

@dataclass(slots=True)
class ParagraphMatch:
    """One matched paragraph pair."""

    paragraph_index_a: int
    paragraph_index_b: int
    match_type: str
    similarity_score: float
    text_a: str
    text_b: str
    text_a_truncated: bool = False
    text_b_truncated: bool = False

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(slots=True)
class ParagraphOverlapResult:
    """Paragraph-level comparison for two pages."""

    page_id_a: str
    page_id_b: str
    url_a: str | None
    url_b: str | None

    paragraph_count_a: int
    paragraph_count_b: int

    matched_paragraph_count: int
    exact_match_count: int
    near_match_count: int

    matched_word_count: int
    overlap_percentage: float

    matched_paragraphs: list[dict[str, Any]]
    unique_paragraphs_a: list[str]
    unique_paragraphs_b: list[str]

    method: str = "normalized_exact_and_token_jaccard"

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(slots=True)
class ContentSimilarityResult:
    """Complete content similarity analysis output."""

    total_pages: int
    pages_with_content: int
    pages_eligible_for_similarity: int

    exact_duplicate_groups: list[dict[str, Any]]
    near_duplicate_groups: list[dict[str, Any]]
    near_duplicate_comparisons: list[dict[str, Any]]

    paragraph_comparisons: list[dict[str, Any]]

    page_statistics: list[dict[str, Any]]
    diagnostics: list[dict[str, Any]]

    comparison_coverage: dict[str, Any]
    configuration: dict[str, Any]

    schema_version: str = CONTENT_SIMILARITY_SCHEMA_VERSION

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


# ============================================================
# PARAGRAPH COMPARISON
# ============================================================

def _compare_paragraph_lists(
    page_a: Mapping[str, Any],
    page_b: Mapping[str, Any],
    *,
    paragraph_similarity_threshold: float,
    min_paragraph_words: int,
    max_matches: int,
) -> ParagraphOverlapResult:
    """
    Match paragraphs one-to-one using exact normalized text first,
    then token-set Jaccard similarity.

    Greedy matching is deterministic: the highest scoring candidate
    is selected first and a paragraph cannot be matched twice.
    """

    paragraphs_a = list(page_a.get("paragraphs") or [])
    paragraphs_b = list(page_b.get("paragraphs") or [])

    normalized_a = [
        _normalize_paragraph(value)
        for value in paragraphs_a
    ]

    normalized_b = [
        _normalize_paragraph(value)
        for value in paragraphs_b
    ]

    words_a = [
        _paragraph_words(value)
        for value in normalized_a
    ]

    words_b = [
        _paragraph_words(value)
        for value in normalized_b
    ]

    candidates: list[tuple[float, int, int, str]] = []

    for index_a, text_a in enumerate(normalized_a):
        if len(words_a[index_a]) < min_paragraph_words:
            continue

        for index_b, text_b in enumerate(normalized_b):
            if len(words_b[index_b]) < min_paragraph_words:
                continue

            if text_a == text_b:
                candidates.append(
                    (1.0, index_a, index_b, "exact")
                )
                continue

            set_a = set(words_a[index_a])
            set_b = set(words_b[index_b])

            union = set_a | set_b

            if not union:
                continue

            score = len(set_a & set_b) / len(union)

            if score >= paragraph_similarity_threshold:
                candidates.append(
                    (score, index_a, index_b, "near")
                )

    candidates.sort(
        key=lambda item: (
            -item[0],
            item[1],
            item[2],
        )
    )

    used_a: set[int] = set()
    used_b: set[int] = set()
    matches: list[ParagraphMatch] = []

    for score, index_a, index_b, match_type in candidates:
        if index_a in used_a or index_b in used_b:
            continue

        if len(matches) >= max_matches:
            break

        text_a, truncated_a = _bounded_text(
            paragraphs_a[index_a]
        )
        text_b, truncated_b = _bounded_text(
            paragraphs_b[index_b]
        )

        matches.append(
            ParagraphMatch(
                paragraph_index_a=index_a + 1,
                paragraph_index_b=index_b + 1,
                match_type=match_type,
                similarity_score=round(score, 6),
                text_a=text_a,
                text_b=text_b,
                text_a_truncated=truncated_a,
                text_b_truncated=truncated_b,
            )
        )

        used_a.add(index_a)
        used_b.add(index_b)

    matched_word_count = 0

    for match in matches:
        matched_word_count += min(
            len(words_a[match.paragraph_index_a - 1]),
            len(words_b[match.paragraph_index_b - 1]),
        )

    total_words_a = sum(len(words) for words in words_a)
    total_words_b = sum(len(words) for words in words_b)

    denominator = min(
        total_words_a,
        total_words_b,
    )

    overlap_percentage = (
        min(100.0, matched_word_count / denominator * 100)
        if denominator
        else 0.0
    )

    unique_a = [
        paragraph
        for index, paragraph in enumerate(paragraphs_a)
        if index not in used_a
    ]

    unique_b = [
        paragraph
        for index, paragraph in enumerate(paragraphs_b)
        if index not in used_b
    ]

    return ParagraphOverlapResult(
        page_id_a=str(page_a["page_id"]),
        page_id_b=str(page_b["page_id"]),
        url_a=page_a.get("url"),
        url_b=page_b.get("url"),
        paragraph_count_a=len(paragraphs_a),
        paragraph_count_b=len(paragraphs_b),
        matched_paragraph_count=len(matches),
        exact_match_count=sum(
            match.match_type == "exact"
            for match in matches
        ),
        near_match_count=sum(
            match.match_type == "near"
            for match in matches
        ),
        matched_word_count=matched_word_count,
        overlap_percentage=round(
            overlap_percentage,
            2,
        ),
        matched_paragraphs=[
            match.to_dict()
            for match in matches
        ],
        unique_paragraphs_a=[
            _bounded_text(value)[0]
            for value in unique_a
        ],
        unique_paragraphs_b=[
            _bounded_text(value)[0]
            for value in unique_b
        ],
    )


# ============================================================
# DUPLICATE ENGINE COMPATIBILITY
# ============================================================

class _CompatibleDuplicateAnalyzer(DuplicateAnalyzer):
    """
    Compatibility adapter for the current duplicates.py implementation.

    The existing analyzer serializes duplicate groups to dictionaries
    before building page statistics, while its current statistics helper
    expects dataclass attributes. This adapter accepts the serialized
    dictionaries without changing the existing duplicate engine.
    """

    @staticmethod
    def _build_page_statistics(
        records: Sequence[dict[str, Any]],
        groups: Sequence[Any],
    ) -> list[dict[str, Any]]:

        statistics = {
            record["page_id"]: {
                "page_id": record["page_id"],
                "url": record["url"],
                "duplicate_group_count": 0,
                "duplicate_types": [],
                "is_duplicate": False,
            }
            for record in records
        }

        for group in groups:
            if isinstance(group, Mapping):
                group_data = group
            else:
                converter = getattr(group, "to_dict", None)
                group_data = converter() if callable(converter) else {}

            duplicate_type = group_data.get("duplicate_type")

            for member in group_data.get("members", []):
                if not isinstance(member, Mapping):
                    continue

                page_id = member.get("page_id")

                if page_id not in statistics:
                    continue

                stats = statistics[page_id]
                stats["duplicate_group_count"] += 1

                if duplicate_type:
                    stats["duplicate_types"].append(
                        duplicate_type
                    )

                stats["is_duplicate"] = True

        for stats in statistics.values():
            stats["duplicate_types"] = list(
                dict.fromkeys(stats["duplicate_types"])
            )

        return list(statistics.values())


# ============================================================
# MAIN ANALYZER
# ============================================================

class ContentSimilarityAnalyzer:
    """
    Coordinate content duplicate detection and paragraph overlap.

    Exact and near-duplicate groups are delegated to DuplicateAnalyzer.
    Paragraph-level comparison is handled here because it needs to
    return matched and unique text sections for page-to-page review.
    """

    def __init__(
        self,
        *,
        similarity_threshold: float = DEFAULT_SIMILARITY_THRESHOLD,
        shingle_size: int = DEFAULT_SHINGLE_SIZE,
        min_content_words: int = DEFAULT_MIN_CONTENT_WORDS,
        max_content_chars: int = DEFAULT_MAX_CONTENT_CHARS,
        max_shingles_per_page: int = DEFAULT_MAX_SHINGLES_PER_PAGE,
        max_pair_comparisons: int = DEFAULT_MAX_PAIR_COMPARISONS,
        max_pages_for_fallback: int = DEFAULT_MAX_PAGES_FOR_FALLBACK,
        paragraph_similarity_threshold: float = (
            DEFAULT_PARAGRAPH_SIMILARITY_THRESHOLD
        ),
        min_paragraph_words: int = DEFAULT_MIN_PARAGRAPH_WORDS,
        max_paragraph_pairs: int = DEFAULT_MAX_PARAGRAPH_PAIRS,
        max_paragraph_matches_per_pair: int = (
            DEFAULT_MAX_PARAGRAPH_MATCHES_PER_PAIR
        ),
    ) -> None:

        if not 0.0 < similarity_threshold <= 1.0:
            raise ValueError(
                "similarity_threshold must be greater than 0 and at most 1."
            )

        if shingle_size < 1:
            raise ValueError("shingle_size must be at least 1.")

        if min_content_words < 1:
            raise ValueError("min_content_words must be at least 1.")

        if max_content_chars < 1:
            raise ValueError("max_content_chars must be at least 1.")

        if max_shingles_per_page < 1:
            raise ValueError("max_shingles_per_page must be at least 1.")

        if max_pair_comparisons < 1:
            raise ValueError("max_pair_comparisons must be at least 1.")

        if max_pages_for_fallback < 2:
            raise ValueError("max_pages_for_fallback must be at least 2.")

        if not 0.0 < paragraph_similarity_threshold <= 1.0:
            raise ValueError(
                "paragraph_similarity_threshold must be greater than 0 and at most 1."
            )

        if min_paragraph_words < 1:
            raise ValueError("min_paragraph_words must be at least 1.")

        if max_paragraph_pairs < 1:
            raise ValueError("max_paragraph_pairs must be at least 1.")

        if max_paragraph_matches_per_pair < 1:
            raise ValueError(
                "max_paragraph_matches_per_pair must be at least 1."
            )

        self.similarity_threshold = similarity_threshold
        self.shingle_size = shingle_size
        self.min_content_words = min_content_words
        self.max_content_chars = max_content_chars
        self.max_shingles_per_page = max_shingles_per_page
        self.max_pair_comparisons = max_pair_comparisons
        self.max_pages_for_fallback = max_pages_for_fallback

        self.paragraph_similarity_threshold = (
            paragraph_similarity_threshold
        )
        self.min_paragraph_words = min_paragraph_words
        self.max_paragraph_pairs = max_paragraph_pairs
        self.max_paragraph_matches_per_pair = (
            max_paragraph_matches_per_pair
        )

    def configuration(self) -> dict[str, Any]:
        """Return the effective, serializable analyzer configuration."""

        return {
            "similarity_threshold": self.similarity_threshold,
            "shingle_size": self.shingle_size,
            "min_content_words": self.min_content_words,
            "max_content_chars": self.max_content_chars,
            "max_shingles_per_page": self.max_shingles_per_page,
            "max_pair_comparisons": self.max_pair_comparisons,
            "max_pages_for_fallback": self.max_pages_for_fallback,
            "paragraph_similarity_threshold": (
                self.paragraph_similarity_threshold
            ),
            "min_paragraph_words": self.min_paragraph_words,
            "max_paragraph_pairs": self.max_paragraph_pairs,
            "max_paragraph_matches_per_pair": (
                self.max_paragraph_matches_per_pair
            ),
            "near_duplicate_engine": "analysis.duplicates.DuplicateAnalyzer",
            "paragraph_method": "normalized_exact_and_token_jaccard",
        }

    def compare_pages(
        self,
        page_a: Any,
        page_b: Any,
    ) -> dict[str, Any]:
        """
        Compare two selected pages directly.

        This method is useful for a future page-to-page comparison
        screen. It does not require a full-site analysis.
        """

        first = _normalize_page(
            page_a,
            1,
            max_content_chars=self.max_content_chars,
        )

        second = _normalize_page(
            page_b,
            2,
            max_content_chars=self.max_content_chars,
        )

        diagnostics: list[dict[str, Any]] = []

        if first["content_truncated"] or second["content_truncated"]:
            diagnostics.append({
                "stage": "content_similarity",
                "severity": "warning",
                "message": (
                    "One or both page contents were truncated. "
                    "Full-document similarity cannot be established."
                ),
                "details": {
                    "page_a_truncated": first["content_truncated"],
                    "page_b_truncated": second["content_truncated"],
                },
            })

        content_a = first.get("complete_content")
        content_b = second.get("complete_content")

        overall_score = None

        if content_a and content_b:
            shingles_a = build_shingles(
                content_a,
                shingle_size=self.shingle_size,
                max_shingles=self.max_shingles_per_page,
            )

            shingles_b = build_shingles(
                content_b,
                shingle_size=self.shingle_size,
                max_shingles=self.max_shingles_per_page,
            )

            overall_score = jaccard_similarity(
                shingles_a,
                shingles_b,
            )

        paragraph_result = _compare_paragraph_lists(
            first,
            second,
            paragraph_similarity_threshold=(
                self.paragraph_similarity_threshold
            ),
            min_paragraph_words=self.min_paragraph_words,
            max_matches=self.max_paragraph_matches_per_pair,
        )

        return {
            "page_id_a": first["page_id"],
            "page_id_b": second["page_id"],
            "url_a": first["url"],
            "url_b": second["url"],
            "overall_similarity_score": (
                round(overall_score, 6)
                if overall_score is not None
                else None
            ),
            "overall_similarity_percentage": (
                round(overall_score * 100, 2)
                if overall_score is not None
                else None
            ),
            "overall_similarity_method": "word_shingle_jaccard",
            "paragraph_comparison": paragraph_result.to_dict(),
            "diagnostics": diagnostics,
            "configuration": self.configuration(),
        }

    def analyze(
        self,
        pages: Iterable[Any],
    ) -> ContentSimilarityResult:
        """Run bounded exact, near-duplicate and paragraph analysis."""

        page_list = list(pages)

        normalized_pages: list[dict[str, Any]] = []
        diagnostics: list[dict[str, Any]] = []

        seen_page_ids: set[str] = set()

        for index, page in enumerate(page_list, start=1):
            try:
                record = _normalize_page(
                    page,
                    index,
                    max_content_chars=self.max_content_chars,
                )

            except Exception as exc:
                LOGGER.exception(
                    "Could not normalize content for input page %s.",
                    index,
                )

                diagnostics.append({
                    "stage": "content_similarity",
                    "severity": "error",
                    "message": (
                        f"Page content normalization failed for input "
                        f"record {index}: {type(exc).__name__}: {exc}"
                    ),
                    "details": {
                        "input_index": index,
                        "operation_outcome": "failed",
                    },
                })
                continue

            page_id = record["page_id"]

            if page_id in seen_page_ids:
                diagnostics.append({
                    "stage": "content_similarity",
                    "severity": "error",
                    "page_id": page_id,
                    "message": (
                        "Duplicate page ID encountered. The later record "
                        "was excluded because page relationships would "
                        "otherwise be ambiguous."
                    ),
                })
                continue

            seen_page_ids.add(page_id)
            normalized_pages.append(record)

            if not record["content_available"]:
                diagnostics.append({
                    "stage": "content_similarity",
                    "severity": "warning",
                    "page_id": page_id,
                    "message": (
                        "Main content was unavailable. The page was not "
                        "treated as unique or as a successful comparison."
                    ),
                    "details": {
                        "url": record["url"],
                        "reason": record["content_unavailable_reason"],
                    },
                })

            elif record["content_truncated"]:
                diagnostics.append({
                    "stage": "content_similarity",
                    "severity": "warning",
                    "page_id": page_id,
                    "message": (
                        "Content exceeded the configured character limit. "
                        "Near-duplicate and paragraph comparisons were "
                        "skipped for this incomplete text."
                    ),
                    "details": {
                        "url": record["url"],
                        "original_content_length": (
                            record["original_content_length"]
                        ),
                        "max_content_chars": self.max_content_chars,
                    },
                })

        # ----------------------------------------------------
        # DELEGATE EXACT AND NEAR DUPLICATES TO THE EXISTING ENGINE
        # ----------------------------------------------------

        duplicate_inputs = []

        for record in normalized_pages:
            duplicate_inputs.append({
                "page_id": record["page_id"],
                "url": record["url"],
                "content": record["complete_content"],
                "content_hash": record["content_hash"],
                "word_count": record["word_count"],
            })

        duplicate_analyzer = _CompatibleDuplicateAnalyzer(
            similarity_threshold=self.similarity_threshold,
            shingle_size=self.shingle_size,
            min_content_words=self.min_content_words,
            max_pair_comparisons=self.max_pair_comparisons,
            max_content_chars=self.max_content_chars,
            max_shingles_per_page=self.max_shingles_per_page,
            max_pages_for_fallback=self.max_pages_for_fallback,
        )

        duplicate_result = duplicate_analyzer.analyze(
            duplicate_inputs
        ).to_dict()

        duplicate_groups = duplicate_result.get(
            "duplicate_groups",
            [],
        )

        exact_groups = [
            group
            for group in duplicate_groups
            if group.get("duplicate_type") == "exact_content"
        ]

        near_groups = [
            group
            for group in duplicate_groups
            if group.get("duplicate_type") == "near_duplicate_content"
        ]

        near_comparisons = [
            comparison
            for comparison in duplicate_result.get("comparisons", [])
            if comparison.get("is_duplicate") is True
        ]

        diagnostics.extend(
            duplicate_result.get("diagnostics", [])
        )

        # ----------------------------------------------------
        # PARAGRAPH OVERLAP
        # ----------------------------------------------------

        paragraph_eligible = [
            record
            for record in normalized_pages
            if (
                record["complete_content"]
                and len(record["paragraphs"]) > 0
                and not record["content_truncated"]
            )
        ]

        total_paragraph_pairs = (
            len(paragraph_eligible)
            * (len(paragraph_eligible) - 1)
            // 2
        )

        paragraph_pairs_to_check = min(
            total_paragraph_pairs,
            self.max_paragraph_pairs,
        )

        paragraph_comparisons: list[dict[str, Any]] = []
        paragraph_pairs_checked = 0

        for first, second in combinations(
            paragraph_eligible,
            2,
        ):
            if paragraph_pairs_checked >= self.max_paragraph_pairs:
                break

            paragraph_pairs_checked += 1

            result = _compare_paragraph_lists(
                first,
                second,
                paragraph_similarity_threshold=(
                    self.paragraph_similarity_threshold
                ),
                min_paragraph_words=self.min_paragraph_words,
                max_matches=self.max_paragraph_matches_per_pair,
            )

            # Keep only pairs with actual paragraph overlap.
            # Coverage totals still include pairs with no matches.
            if result.matched_paragraph_count > 0:
                paragraph_comparisons.append(
                    result.to_dict()
                )

        paragraph_pairs_skipped = max(
            0,
            total_paragraph_pairs - paragraph_pairs_checked,
        )

        paragraph_coverage_incomplete = (
            paragraph_pairs_skipped > 0
        )

        if paragraph_coverage_incomplete:
            diagnostics.append({
                "stage": "content_similarity",
                "severity": "warning",
                "message": (
                    "Paragraph comparison reached its configured pair "
                    "limit. The reported paragraph overlaps are not exhaustive."
                ),
                "details": {
                    "total_possible_pairs": total_paragraph_pairs,
                    "comparisons_checked": paragraph_pairs_checked,
                    "comparisons_skipped": paragraph_pairs_skipped,
                    "coverage_incomplete": True,
                    "comparison_summary": True,
                },
            })

        diagnostics.append({
            "stage": "content_similarity",
            "severity": "info",
            "message": (
                f"Paragraph analysis examined {paragraph_pairs_checked} "
                f"of {total_paragraph_pairs} possible page pairs and found "
                f"{len(paragraph_comparisons)} pairs with paragraph overlap."
            ),
            "details": {
                "total_possible_pairs": total_paragraph_pairs,
                "comparisons_checked": paragraph_pairs_checked,
                "comparisons_skipped": paragraph_pairs_skipped,
                "paragraph_pairs_with_overlap": len(paragraph_comparisons),
                "coverage_incomplete": paragraph_coverage_incomplete,
                "comparison_summary": True,
            },
        })

        # ----------------------------------------------------
        # COVERAGE AND PAGE STATISTICS
        # ----------------------------------------------------

        pages_with_content = sum(
            bool(record["content_available"])
            for record in normalized_pages
        )

        pages_eligible = sum(
            bool(record["complete_content"])
            and (
                (record["word_count"] or 0)
                >= self.min_content_words
            )
            for record in normalized_pages
        )

        content_coverage_incomplete = (
            len(normalized_pages) < len(page_list)
            or pages_with_content < len(page_list)
            or any(
                record["content_truncated"]
                for record in normalized_pages
            )
        )

        duplicate_coverage_incomplete = any(
            bool(
                diagnostic.get("details", {}).get(
                    "coverage_incomplete"
                )
            )
            for diagnostic in duplicate_result.get("diagnostics", [])
            if isinstance(diagnostic, Mapping)
        )

        comparison_coverage = {
            "total_pages": len(page_list),
            "normalized_pages": len(normalized_pages),
            "pages_with_content": pages_with_content,
            "pages_eligible_for_similarity": pages_eligible,
            "content_coverage_incomplete": content_coverage_incomplete,
            "paragraph_pairs_possible": total_paragraph_pairs,
            "paragraph_pairs_checked": paragraph_pairs_checked,
            "paragraph_pairs_skipped": paragraph_pairs_skipped,
            "paragraph_coverage_incomplete": paragraph_coverage_incomplete,
            "duplicate_coverage_incomplete": duplicate_coverage_incomplete,
            "analysis_complete": not (
                content_coverage_incomplete
                or paragraph_coverage_incomplete
                or duplicate_coverage_incomplete
            ),
        }

        return ContentSimilarityResult(
            total_pages=len(page_list),
            pages_with_content=pages_with_content,
            pages_eligible_for_similarity=pages_eligible,
            exact_duplicate_groups=exact_groups,
            near_duplicate_groups=near_groups,
            near_duplicate_comparisons=near_comparisons,
            paragraph_comparisons=paragraph_comparisons,
            page_statistics=duplicate_result.get(
                "page_statistics",
                [],
            ),
            diagnostics=diagnostics,
            comparison_coverage=comparison_coverage,
            configuration=self.configuration(),
        )


# ============================================================
# CONVENIENCE FUNCTIONS
# ============================================================

def analyze_content_similarity(
    pages: Iterable[Any],
    **configuration: Any,
) -> ContentSimilarityResult:
    """Convenience wrapper for a complete content similarity run."""

    return ContentSimilarityAnalyzer(
        **configuration
    ).analyze(pages)


def compare_page_content(
    page_a: Any,
    page_b: Any,
    **configuration: Any,
) -> dict[str, Any]:
    """Convenience wrapper for comparing two selected pages."""

    return ContentSimilarityAnalyzer(
        **configuration
    ).compare_pages(
        page_a,
        page_b,
    )


__all__ = [
    "CONTENT_SIMILARITY_SCHEMA_VERSION",
    "ParagraphMatch",
    "ParagraphOverlapResult",
    "ContentSimilarityResult",
    "ContentSimilarityAnalyzer",
    "analyze_content_similarity",
    "compare_page_content",
]