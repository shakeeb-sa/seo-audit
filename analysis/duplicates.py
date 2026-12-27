
"""
SEO Auditor - Duplicate Detection and Analysis Engine.

File: analysis/duplicates.py
Module: F042

Responsibilities:
- Detect duplicate and normalized URL variants.
- Detect duplicate page titles.
- Detect duplicate meta descriptions.
- Detect exact duplicate page content.
- Detect near-duplicate page content.
- Calculate content similarity scores.
- Build connected duplicate groups.
- Preserve source page IDs and original values.
- Support configurable similarity thresholds.
- Support MinHash/LSH through datasketch when available.
- Provide a bounded standard-library fallback.
- Report incomplete comparisons and analysis limitations.
- Generate structured, export-ready duplicate records.

Architecture:
- This module performs analysis only.
- It does not crawl websites.
- It does not fetch URLs.
- It does not extract page content.
- It does not generate reports.
- It does not overwrite extracted page records.

Dependencies:
- Python standard library.
- Optional: datasketch for scalable MinHash/LSH.

Large-crawl safeguards:
- Avoid unrestricted all-pairs comparison.
- Limit fallback pair comparisons.
- Limit content size used for similarity analysis.
- Preserve exact duplicate detection independently of near-duplicate
  detection.
- Report when comparison coverage is incomplete.
"""

from __future__ import annotations

import hashlib
import logging
import math
import re

from collections import defaultdict
from dataclasses import asdict, dataclass, field
from itertools import combinations
from typing import Any, Iterable, Mapping, Sequence
from urllib.parse import (
    parse_qsl,
    urlencode,
    urlsplit,
    urlunsplit,
)


LOGGER = logging.getLogger(__name__)


# ============================================================
# OPTIONAL DEPENDENCIES
# ============================================================

try:
    from datasketch import (
        MinHash,
        MinHashLSH,
    )

    DATASKETCH_AVAILABLE = True

except ImportError:

    MinHash = None
    MinHashLSH = None

    DATASKETCH_AVAILABLE = False


# ============================================================
# CONSTANTS
# ============================================================

DUPLICATES_SCHEMA_VERSION = "1.0"

DEFAULT_SIMILARITY_THRESHOLD = 0.85

DEFAULT_SHINGLE_SIZE = 5

DEFAULT_MIN_CONTENT_WORDS = 20

DEFAULT_NUM_PERM = 128

DEFAULT_MAX_PAIR_COMPARISONS = 100_000

DEFAULT_MAX_CONTENT_CHARS = 500_000

DEFAULT_MAX_SHINGLES_PER_PAGE = 20_000

DEFAULT_MAX_PAGES_FOR_FALLBACK = 2_000

TRACKING_PARAMETERS = {
    "gclid",
    "fbclid",
    "msclkid",
    "dclid",
    "gbraid",
    "wbraid",
    "yclid",
    "mc_cid",
    "mc_eid",
    "_ga",
    "_gl",
}

TRACKING_PREFIXES = (
    "utm_",
)

VALID_DUPLICATE_TYPES = {
    "duplicate_url",
    "url_variant",
    "duplicate_title",
    "duplicate_description",
    "exact_content",
    "near_duplicate_content",
}


# ============================================================
# GENERAL HELPERS
# ============================================================

def normalize_text(
    value: Any,
) -> str:
    """Normalize whitespace without changing the original data."""

    if value is None:
        return ""

    return re.sub(
        r"\s+",
        " ",
        str(value),
    ).strip()


def normalize_comparison_text(
    value: Any,
) -> str:
    """
    Normalize text for duplicate comparison.

    Normalization:
    - Unicode-compatible case folding.
    - Whitespace normalization.
    - Leading/trailing whitespace removal.

    Punctuation is preserved to avoid aggressive false matches.
    """

    return normalize_text(
        value
    ).casefold()


def json_safe(
    value: Any,
) -> Any:
    """Convert data into JSON-compatible structures."""

    if value is None:
        return None

    if isinstance(
        value,
        (str, int, float, bool),
    ):
        return value

    if hasattr(value, "to_dict"):

        try:
            return json_safe(
                value.to_dict()
            )

        except Exception:
            pass

    if isinstance(value, Mapping):

        return {
            str(key): json_safe(item)
            for key, item in value.items()
        }

    if isinstance(value, (list, tuple, set)):

        return [
            json_safe(item)
            for item in value
        ]

    return str(value)


def get_value(
    obj: Any,
    *names: str,
    default: Any = None,
) -> Any:
    """Read the first available non-None field."""

    if isinstance(obj, Mapping):

        for name in names:

            if name in obj and obj[name] is not None:
                return obj[name]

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


def unique_preserving_order(
    values: Iterable[Any],
) -> list[Any]:

    result = []

    seen = set()

    for value in values:

        marker = str(value)

        if marker not in seen:

            seen.add(marker)
            result.append(value)

    return result


def stable_hash(
    value: str,
) -> str:
    """Return a deterministic SHA-256 hexadecimal digest."""

    return hashlib.sha256(
        value.encode(
            "utf-8",
            errors="replace",
        )
    ).hexdigest()


# ============================================================
# URL NORMALIZATION
# ============================================================

def normalize_duplicate_url(
    url: Any,
    *,
    remove_tracking: bool = False,
    sort_query_parameters: bool = False,
) -> tuple[str | None, str | None]:
    """
    Normalize URLs for duplicate comparison.

    Standard normalization:
    - Lowercase scheme and hostname.
    - Remove default HTTP/HTTPS ports.
    - Remove fragments.
    - Preserve path.
    - Preserve query parameters by default.

    Optional normalization:
    - Remove recognized tracking parameters.
    - Sort query parameters.

    Important:
    Query parameters are not discarded by default because
    different parameters can represent different page content.
    """

    raw = normalize_text(url)

    if not raw:
        return None, "URL is empty."

    try:

        parts = urlsplit(raw)

        scheme = parts.scheme.lower()

        if scheme not in {
            "http",
            "https",
        }:

            return (
                None,
                f"Unsupported URL scheme: {scheme or 'missing'}.",
            )

        if not parts.hostname:

            return None, "URL has no hostname."

        if parts.username or parts.password:

            return (
                None,
                "URL contains embedded credentials.",
            )

        hostname = parts.hostname.lower()

        if ":" in hostname and not hostname.startswith("["):

            hostname = f"[{hostname}]"

        port = parts.port

        if port is not None:

            if not (
                (scheme == "http" and port == 80)
                or (scheme == "https" and port == 443)
            ):

                hostname = f"{hostname}:{port}"

        path = parts.path or "/"

        query = parse_qsl(
            parts.query,
            keep_blank_values=True,
        )

        if remove_tracking:

            query = [
                (key, value)
                for key, value in query
                if (
                    key.lower() not in TRACKING_PARAMETERS
                    and not any(
                        key.lower().startswith(prefix)
                        for prefix in TRACKING_PREFIXES
                    )
                )
            ]

        if sort_query_parameters:

            query.sort(
                key=lambda item: (
                    item[0].casefold(),
                    item[1],
                )
            )

        normalized_query = urlencode(
            query,
            doseq=True,
        )

        normalized = urlunsplit(
            (
                scheme,
                hostname,
                path,
                normalized_query,
                "",
            )
        )

        return normalized, None

    except (
        ValueError,
        TypeError,
        UnicodeError,
    ) as exc:

        return (
            None,
            f"URL normalization failed: {exc}",
        )


def url_comparison_keys(
    url: Any,
) -> dict[str, str | None]:
    """Generate conservative and tracking-aware URL keys."""

    standard, standard_error = normalize_duplicate_url(
        url
    )

    tracking_aware, tracking_error = (
        normalize_duplicate_url(
            url,
            remove_tracking=True,
            sort_query_parameters=True,
        )
    )

    return {
        "standard": standard,
        "tracking_aware": tracking_aware,
        "error": standard_error or tracking_error,
    }


# ============================================================
# PAGE DATA EXTRACTION
# ============================================================

def extract_page_identity(
    page: Any,
    index: int,
) -> dict[str, Any]:
    """Extract stable page identity and comparison fields."""

    page_id = get_value(
        page,
        "page_id",
        "id",
        default=None,
    )

    url = get_value(
        page,
        "final_url",
        "normalized_url",
        "requested_url",
        "url",
        default=None,
    )

    title = get_value(
        page,
        "title",
        "page_title",
        "title_text",
        default=None,
    )

    description = get_value(
        page,
        "meta_description",
        "description",
        "meta_desc",
        "description_content",
        default=None,
    )

    content = get_value(
        page,
        "main_content",
        "main_content_text",
        "visible_text",
        "content_text",
        "extracted_text",
        "content",
        default=None,
    )

    content_hash = get_value(
        page,
        "main_content_hash",
        "normalized_main_content_hash",
        "content_hash",
        "normalized_content_hash",
        default=None,
    )

    word_count = get_value(
        page,
        "word_count",
        default=None,
    )

    if word_count is not None:

        try:
            word_count = int(word_count)

        except (
            ValueError,
            TypeError,
        ):
            word_count = None

    if word_count is None and content:

        word_count = len(
            normalize_text(content).split()
        )

    return {
        "page_id": (
            str(page_id)
            if page_id is not None
            else f"page_{index}"
        ),
        "url": (
            str(url)
            if url is not None
            else None
        ),
        "title": (
            str(title)
            if title is not None
            else None
        ),
        "description": (
            str(description)
            if description is not None
            else None
        ),
        "content": (
            str(content)
            if content is not None
            else None
        ),
        "content_hash": (
            str(content_hash)
            if content_hash
            else None
        ),
        "word_count": word_count,
    }


# ============================================================
# DATA MODELS
# ============================================================

@dataclass(slots=True)
class DuplicateMember:
    """One page participating in a duplicate group."""

    page_id: str

    url: str | None

    original_value: str | None = None

    normalized_value: str | None = None

    content_hash: str | None = None

    word_count: int | None = None

    def to_dict(self) -> dict[str, Any]:

        return json_safe(
            asdict(self)
        )


@dataclass(slots=True)
class DuplicateGroup:
    """A group of pages sharing a duplicate characteristic."""

    group_id: str

    duplicate_type: str

    member_count: int

    members: list[dict[str, Any]]

    similarity_score: float | None = None

    comparison_method: str | None = None

    severity: str = "warning"

    evidence: dict[str, Any] = field(
        default_factory=dict
    )

    explanation: str = ""

    def to_dict(self) -> dict[str, Any]:

        return json_safe(
            asdict(self)
        )


@dataclass(slots=True)
class DuplicateComparison:
    """Pairwise similarity result."""

    page_id_a: str

    page_id_b: str

    url_a: str | None

    url_b: str | None

    similarity: float

    comparison_method: str

    is_duplicate: bool

    content_hash_a: str | None = None

    content_hash_b: str | None = None

    def to_dict(self) -> dict[str, Any]:

        return asdict(self)


@dataclass(slots=True)
class DuplicateResult:
    """Complete duplicate analysis output."""

    total_pages: int

    duplicate_groups: list[dict[str, Any]]

    comparisons: list[dict[str, Any]]

    page_statistics: list[dict[str, Any]]

    diagnostics: list[dict[str, Any]]

    configuration: dict[str, Any]

    schema_version: str = DUPLICATES_SCHEMA_VERSION

    def to_dict(self) -> dict[str, Any]:

        return json_safe(
            asdict(self)
        )


@dataclass(slots=True)
class DuplicateSummary:
    """Aggregated duplicate statistics."""

    total_pages: int

    total_duplicate_groups: int

    duplicate_url_groups: int

    url_variant_groups: int

    duplicate_title_groups: int

    duplicate_description_groups: int

    exact_content_groups: int

    near_duplicate_groups: int

    pages_in_duplicate_groups: int

    comparisons_completed: int

    comparisons_skipped: int

    analysis_complete: bool

    def to_dict(self) -> dict[str, Any]:

        return asdict(self)


# ============================================================
# UNION-FIND FOR GROUPING
# ============================================================

class DisjointSet:
    """Efficient connected-component grouping."""

    def __init__(
        self,
        items: Iterable[str],
    ) -> None:

        self.parent = {
            item: item
            for item in items
        }

        self.rank = {
            item: 0
            for item in items
        }

    def find(
        self,
        item: str,
    ) -> str:

        parent = self.parent[item]

        if parent != item:

            self.parent[item] = self.find(
                parent
            )

        return self.parent[item]

    def union(
        self,
        first: str,
        second: str,
    ) -> None:

        root_a = self.find(first)
        root_b = self.find(second)

        if root_a == root_b:
            return

        if self.rank[root_a] < self.rank[root_b]:

            root_a, root_b = root_b, root_a

        self.parent[root_b] = root_a

        if self.rank[root_a] == self.rank[root_b]:

            self.rank[root_a] += 1

    def groups(self) -> list[list[str]]:

        result = defaultdict(list)

        for item in self.parent:

            result[
                self.find(item)
            ].append(item)

        return [
            members
            for members in result.values()
            if len(members) > 1
        ]


# ============================================================
# CONTENT NORMALIZATION AND FINGERPRINTING
# ============================================================

def normalize_content(
    content: Any,
    *,
    max_chars: int = DEFAULT_MAX_CONTENT_CHARS,
) -> tuple[str, bool]:
    """
    Normalize page content for duplicate comparison.

    Returns:
        (normalized_content, was_truncated)

    The original page content is never modified.
    """

    text = normalize_comparison_text(
        content
    )

    truncated = (
        len(text) > max_chars
    )

    if truncated:

        text = text[:max_chars]

    return text, truncated


def content_fingerprint(
    content: Any,
    *,
    max_chars: int = DEFAULT_MAX_CONTENT_CHARS,
) -> tuple[str | None, bool]:
    """Calculate a deterministic SHA-256 content fingerprint."""

    if content is None:
        return None, False

    normalized, truncated = normalize_content(
        content,
        max_chars=max_chars,
    )

    if not normalized:
        return None, truncated

    return (
        stable_hash(normalized),
        truncated,
    )


def build_shingles(
    content: str,
    *,
    shingle_size: int = DEFAULT_SHINGLE_SIZE,
    max_shingles: int = DEFAULT_MAX_SHINGLES_PER_PAGE,
) -> set[str]:
    """
    Build word-based shingles for near-duplicate comparison.

    Shingles are deterministic word sequences.

    A bounded sample is used for unusually large documents.
    """

    words = content.split()

    if len(words) < shingle_size:

        if not words:
            return set()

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

    # Deterministic evenly distributed sample.

    positions = {
        round(
            index * (total - 1) / (max_shingles - 1)
        )
        for index in range(max_shingles)
    } if max_shingles > 1 else {0}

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
    """Calculate Jaccard similarity between two shingle sets."""

    if not first or not second:
        return 0.0

    intersection = len(
        first.intersection(second)
    )

    union = len(
        first.union(second)
    )

    if union == 0:
        return 0.0

    return intersection / union


# ============================================================
# DUPLICATE ANALYZER
# ============================================================

class DuplicateAnalyzer:
    """
    Analyze duplicate characteristics across crawled pages.

    Supported datasets:
    - Page URL.
    - Page title.
    - Meta description.
    - Main content.
    - Existing content hashes.

    Analysis is performed in memory.

    No network requests are made.
    """

    def __init__(
        self,
        *,
        similarity_threshold: float = DEFAULT_SIMILARITY_THRESHOLD,
        shingle_size: int = DEFAULT_SHINGLE_SIZE,
        min_content_words: int = DEFAULT_MIN_CONTENT_WORDS,
        num_perm: int = DEFAULT_NUM_PERM,
        max_pair_comparisons: int = DEFAULT_MAX_PAIR_COMPARISONS,
        max_content_chars: int = DEFAULT_MAX_CONTENT_CHARS,
        max_shingles_per_page: int = DEFAULT_MAX_SHINGLES_PER_PAGE,
        max_pages_for_fallback: int = DEFAULT_MAX_PAGES_FOR_FALLBACK,
        remove_tracking_parameters: bool = True,
        sort_query_parameters: bool = True,
        detect_url_variants: bool = True,
    ) -> None:

        if not 0.0 < similarity_threshold <= 1.0:

            raise ValueError(
                "similarity_threshold must be greater than 0 and at most 1."
            )

        if shingle_size < 1:

            raise ValueError(
                "shingle_size must be at least 1."
            )

        if min_content_words < 1:

            raise ValueError(
                "min_content_words must be at least 1."
            )

        if num_perm < 16:

            raise ValueError(
                "num_perm must be at least 16."
            )

        if max_pair_comparisons < 1:

            raise ValueError(
                "max_pair_comparisons must be at least 1."
            )

        if max_content_chars < 1:

            raise ValueError(
                "max_content_chars must be at least 1."
            )

        if max_shingles_per_page < 1:

            raise ValueError(
                "max_shingles_per_page must be at least 1."
            )

        if max_pages_for_fallback < 2:

            raise ValueError(
                "max_pages_for_fallback must be at least 2."
            )

        self.similarity_threshold = similarity_threshold

        self.shingle_size = shingle_size

        self.min_content_words = min_content_words

        self.num_perm = num_perm

        self.max_pair_comparisons = max_pair_comparisons

        self.max_content_chars = max_content_chars

        self.max_shingles_per_page = max_shingles_per_page

        self.max_pages_for_fallback = max_pages_for_fallback

        self.remove_tracking_parameters = (
            remove_tracking_parameters
        )

        self.sort_query_parameters = (
            sort_query_parameters
        )

        self.detect_url_variants = (
            detect_url_variants
        )

    # --------------------------------------------------------
    # MAIN ANALYSIS
    # --------------------------------------------------------

    def analyze(
        self,
        pages: Iterable[
            Mapping[str, Any] | Any
        ],
    ) -> DuplicateResult:
        """
        Run all duplicate analyses.

        Returns:
            DuplicateResult containing groups, comparisons,
            per-page statistics and diagnostics.
        """

        diagnostics = []

        groups = []

        comparisons = []

        page_list = list(pages)

        total_input_pages = len(page_list)

        records = [
            extract_page_identity(
                page,
                index,
            )
            for index, page in enumerate(
                page_list,
                start=1,
            )
        ]

        # ----------------------------------------------------
        # VALIDATE PAGE ID UNIQUENESS
        # ----------------------------------------------------

        seen_ids = set()

        unique_records = []

        for record in records:

            page_id = record["page_id"]

            if page_id in seen_ids:

                diagnostics.append(
                    {
                        "stage": "page_normalization",
                        "severity": "error",
                        "page_id": page_id,
                        "message": (
                            "Duplicate page ID encountered. "
                            "This record was excluded from duplicate "
                            "analysis because its relationships "
                            "cannot be identified unambiguously."
                        ),
                    }
                )

                continue

            seen_ids.add(
                page_id
            )

            unique_records.append(
                record
            )

        records = unique_records

        # ----------------------------------------------------
        # 1. URL DUPLICATES
        # ----------------------------------------------------

        url_groups = self._find_url_duplicates(
            records
        )

        groups.extend(
            item.to_dict()
            for item in url_groups
        )

        # ----------------------------------------------------
        # 2. TITLE DUPLICATES
        # ----------------------------------------------------

        title_groups = self._find_text_duplicates(
            records,
            field_name="title",
            duplicate_type="duplicate_title",
            minimum_length=1,
        )

        groups.extend(
            item.to_dict()
            for item in title_groups
        )

        # ----------------------------------------------------
        # 3. DESCRIPTION DUPLICATES
        # ----------------------------------------------------

        description_groups = self._find_text_duplicates(
            records,
            field_name="description",
            duplicate_type="duplicate_description",
            minimum_length=1,
        )

        groups.extend(
            item.to_dict()
            for item in description_groups
        )

        # ----------------------------------------------------
        # 4. EXACT CONTENT DUPLICATES
        # ----------------------------------------------------

        exact_groups, content_records = (
            self._find_exact_content_duplicates(
                records,
                diagnostics,
            )
        )

        groups.extend(
            item.to_dict()
            for item in exact_groups
        )

        # ----------------------------------------------------
        # 5. NEAR-DUPLICATE CONTENT
        # ----------------------------------------------------

        (
            near_groups,
            near_comparisons,
            near_diagnostics,
        ) = self._find_near_duplicate_content(
            content_records
        )

        groups.extend(
            item.to_dict()
            for item in near_groups
        )

        comparisons.extend(
            item.to_dict()
            for item in near_comparisons
        )

        diagnostics.extend(
            near_diagnostics
        )

        # ----------------------------------------------------
        # PAGE-LEVEL STATISTICS
        # ----------------------------------------------------

        page_statistics = self._build_page_statistics(
            records,
            groups,
        )

        return DuplicateResult(
            total_pages=total_input_pages,
            duplicate_groups=groups,
            comparisons=comparisons,
            page_statistics=page_statistics,
            diagnostics=diagnostics,
            configuration=self.configuration(),
        )

    # --------------------------------------------------------
    # CONFIGURATION
    # --------------------------------------------------------

    def configuration(self) -> dict[str, Any]:

        return {
            "similarity_threshold": self.similarity_threshold,
            "shingle_size": self.shingle_size,
            "min_content_words": self.min_content_words,
            "num_perm": self.num_perm,
            "max_pair_comparisons": self.max_pair_comparisons,
            "max_content_chars": self.max_content_chars,
            "max_shingles_per_page": self.max_shingles_per_page,
            "max_pages_for_fallback": self.max_pages_for_fallback,
            "remove_tracking_parameters": self.remove_tracking_parameters,
            "sort_query_parameters": self.sort_query_parameters,
            "detect_url_variants": self.detect_url_variants,
            "datasketch_available": DATASKETCH_AVAILABLE,
            "near_duplicate_method": (
                "minhash_lsh"
                if DATASKETCH_AVAILABLE
                else "bounded_jaccard"
            ),
        }

    # --------------------------------------------------------
    # DUPLICATE URL DETECTION
    # --------------------------------------------------------

    def _find_url_duplicates(
        self,
        records: Sequence[dict[str, Any]],
    ) -> list[DuplicateGroup]:

        standard_groups = defaultdict(list)

        variant_groups = defaultdict(list)

        for record in records:

            url = record["url"]

            if not url:
                continue

            standard, standard_error = (
                normalize_duplicate_url(
                    url
                )
            )

            tracking_aware, tracking_error = (
                normalize_duplicate_url(
                    url,
                    remove_tracking=(
                        self.remove_tracking_parameters
                    ),
                    sort_query_parameters=(
                        self.sort_query_parameters
                    ),
                )
            )

            if standard:

                standard_groups[
                    standard
                ].append(record)

            if (
                self.detect_url_variants
                and tracking_aware
            ):

                variant_groups[
                    tracking_aware
                ].append(record)

        groups = []

        # -----------------------------------------------
        # Exact normalized URL groups
        # -----------------------------------------------

        for key, members in standard_groups.items():

            if len(members) < 2:
                continue

            groups.append(
                self._make_group(
                    duplicate_type="duplicate_url",
                    records=members,
                    normalized_value=key,
                    explanation=(
                        "Multiple page records share the same "
                        "normalized URL."
                    ),
                    severity="warning",
                    comparison_method="normalized_url",
                )
            )

        # -----------------------------------------------
        # Tracking-aware URL variants
        # -----------------------------------------------

        if self.detect_url_variants:

            for key, members in variant_groups.items():

                if len(members) < 2:
                    continue

                standard_keys = {
                    url_comparison_keys(
                        item["url"]
                    )["standard"]
                    for item in members
                }

                standard_keys.discard(None)

                # Do not duplicate an exact URL group.

                if len(standard_keys) < 2:
                    continue

                groups.append(
                    self._make_group(
                        duplicate_type="url_variant",
                        records=members,
                        normalized_value=key,
                        explanation=(
                            "URLs differ after tracking-parameter "
                            "removal or query-parameter ordering. "
                            "This is a potential URL variant, not "
                            "proof that the pages contain identical content."
                        ),
                        severity="info",
                        comparison_method="tracking_aware_url",
                    )
                )

        return groups

    # --------------------------------------------------------
    # TITLE AND DESCRIPTION DUPLICATES
    # --------------------------------------------------------

    def _find_text_duplicates(
        self,
        records: Sequence[dict[str, Any]],
        *,
        field_name: str,
        duplicate_type: str,
        minimum_length: int,
    ) -> list[DuplicateGroup]:

        buckets = defaultdict(list)

        for record in records:

            original = record.get(
                field_name
            )

            if original is None:
                continue

            normalized = normalize_comparison_text(
                original
            )

            if len(normalized) < minimum_length:
                continue

            buckets[
                normalized
            ].append(record)

        groups = []

        for normalized, members in buckets.items():

            if len(members) < 2:
                continue

            originals = unique_preserving_order(
                item[field_name]
                for item in members
            )

            groups.append(
                self._make_group(
                    duplicate_type=duplicate_type,
                    records=members,
                    normalized_value=normalized,
                    explanation=(
                        f"{len(members)} pages share the same "
                        f"normalized {field_name}."
                    ),
                    severity="warning",
                    comparison_method="normalized_exact_match",
                    evidence={
                        "original_values": originals,
                        "normalized_value": normalized,
                    },
                )
            )

        return groups

    # --------------------------------------------------------
    # EXACT CONTENT DUPLICATES
    # --------------------------------------------------------

    def _find_exact_content_duplicates(
        self,
        records: Sequence[dict[str, Any]],
        diagnostics: list[dict[str, Any]],
    ) -> tuple[
        list[DuplicateGroup],
        list[dict[str, Any]],
    ]:

        buckets = defaultdict(list)

        content_records = []

        for record in records:

            content = record["content"]

            existing_hash = record["content_hash"]

            computed_hash = None

            truncated = False

            normalized_content = ""

            if content is not None:

                normalized_content, truncated = (
                    normalize_content(
                        content,
                        max_chars=self.max_content_chars,
                    )
                )

                if normalized_content and not truncated:

                    computed_hash = stable_hash(
                        normalized_content
                    )

            # ------------------------------------------------
            # TRUST ONLY COMPLETE CONTENT FINGERPRINTS
            # ------------------------------------------------

            if content is not None and not truncated:

                fingerprint = (
                    f"normalized:{computed_hash}"
                    if computed_hash
                    else None
                )

            elif existing_hash:

                # The extracted main_content_hash represents
                # the complete main-content extraction.
                # It can be used when the actual content exceeds
                # the local comparison character limit.

                fingerprint = (
                    f"source:{existing_hash}"
                )

            else:

                # A truncated prefix is not sufficient evidence
                # for an exact duplicate.
                fingerprint = None

            if content is None and not existing_hash:
                continue

            word_count = (
                record["word_count"]
                if record["word_count"] is not None
                else len(normalized_content.split())
            )

            if word_count < self.min_content_words:

                diagnostics.append(
                    {
                        "stage": "exact_content",
                        "severity": "info",
                        "page_id": record["page_id"],
                        "message": (
                            "Content was excluded from duplicate "
                            "comparison because it did not meet "
                            "the minimum word threshold."
                        ),
                    }
                )

                continue

            content_record = {
                **record,
                "normalized_content": normalized_content,
                "comparison_hash": fingerprint,
                "content_truncated": truncated,
                "effective_word_count": word_count,
            }

            # Keep eligible content for near-duplicate processing,
            # even when exact comparison is not possible.
            content_records.append(
                content_record
            )

            # Only complete or authoritative fingerprints
            # participate in exact duplicate grouping.
            if fingerprint:

                buckets[
                    fingerprint
                ].append(content_record)

            if truncated and not existing_hash:

                diagnostics.append(
                    {
                        "stage": "exact_content",
                        "severity": "warning",
                        "page_id": record["page_id"],
                        "message": (
                            "Content exceeded the configured "
                            "comparison character limit and no "
                            "complete extracted main-content hash "
                            "was available. Exact duplicate "
                            "classification was skipped."
                        ),
                    }
                )

            elif truncated:

                diagnostics.append(
                    {
                        "stage": "exact_content",
                        "severity": "info",
                        "page_id": record["page_id"],
                        "message": (
                            "Local content comparison was truncated. "
                            "The complete extracted main-content "
                            "fingerprint was used for exact matching."
                        ),
                    }
                )

        groups = []

        for fingerprint, members in buckets.items():

            if len(members) < 2:
                continue

            groups.append(
                self._make_group(
                    duplicate_type="exact_content",
                    records=members,
                    normalized_value=fingerprint,
                    explanation=(
                        "Pages share the same normalized "
                        "content fingerprint."
                    ),
                    severity="high",
                    comparison_method="sha256_normalized_content",
                    evidence={
                        "content_hash": fingerprint,
                        "hash_algorithm": "SHA-256",
                        "normalization": (
                            "casefolded whitespace-normalized content"
                        ),
                    },
                )
            )

        return groups, content_records

    # --------------------------------------------------------
    # NEAR-DUPLICATE CONTENT
    # --------------------------------------------------------

    def _find_near_duplicate_content(
        self,
        records: Sequence[dict[str, Any]],
    ) -> tuple[
        list[DuplicateGroup],
        list[DuplicateComparison],
        list[dict[str, Any]],
    ]:

        diagnostics = []

        eligible = []

        for record in records:

            content = record["normalized_content"]

            if not content:
                continue

            # Do not compare incomplete document prefixes
            # as though they represented complete pages.
            if record.get("content_truncated"):

                diagnostics.append(
                    {
                        "stage": "near_duplicate_content",
                        "severity": "warning",
                        "page_id": record["page_id"],
                        "message": (
                            "Near-duplicate comparison was skipped "
                            "because the available content was "
                            "truncated. Full-document similarity "
                            "could not be established."
                        ),
                    }
                )

                continue

            words = content.split()

            if len(words) < self.min_content_words:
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

        if len(eligible) < 2:

            return (
                [],
                [],
                diagnostics,
            )

        if DATASKETCH_AVAILABLE:

            try:

                return self._near_duplicates_minhash(
                    eligible,
                    diagnostics,
                )

            except Exception as exc:

                LOGGER.exception(
                    "MinHash comparison failed; using bounded fallback."
                )

                diagnostics.append(
                    {
                        "stage": "near_duplicate_content",
                        "severity": "warning",
                        "message": (
                            "MinHash/LSH failed. A bounded fallback "
                            f"will be attempted: {type(exc).__name__}: {exc}"
                        ),
                    }
                )

        return self._near_duplicates_fallback(
            eligible,
            diagnostics,
        )

    # --------------------------------------------------------
    # MINHASH / LSH
    # --------------------------------------------------------

    def _near_duplicates_minhash(
        self,
        records: Sequence[dict[str, Any]],
        diagnostics: list[dict[str, Any]],
    ) -> tuple[
        list[DuplicateGroup],
        list[DuplicateComparison],
        list[dict[str, Any]],
    ]:
        """
        Use datasketch MinHashLSH to generate candidate pairs.

        LSH is approximate candidate generation. Every candidate
        is verified using actual Jaccard similarity.
        """

        lsh = MinHashLSH(
            threshold=self.similarity_threshold,
            num_perm=self.num_perm,
        )

        signatures = {}

        by_id = {
            record["page_id"]: record
            for record in records
        }

        for record in records:

            signature = MinHash(
                num_perm=self.num_perm
            )

            for shingle in record["shingles"]:

                signature.update(
                    shingle.encode(
                        "utf-8",
                        errors="replace",
                    )
                )

            signatures[
                record["page_id"]
            ] = signature

            lsh.insert(
                record["page_id"],
                signature,
            )

        # ----------------------------------------------------
        # BOUNDED CANDIDATE GENERATION
        # ----------------------------------------------------

        pairs = set()

        candidate_generation_capped = False

        candidate_limit = self.max_pair_comparisons

        for record in records:

            page_id = record["page_id"]

            candidates = sorted(
                lsh.query(
                    signatures[page_id]
                )
            )

            for candidate in candidates:

                if candidate == page_id:
                    continue

                pair = tuple(
                    sorted(
                        (page_id, candidate)
                    )
                )

                if pair in pairs:
                    continue

                if len(pairs) >= candidate_limit:

                    candidate_generation_capped = True

                    break

                pairs.add(pair)

            if candidate_generation_capped:
                break

        # ----------------------------------------------------
        # VERIFY CANDIDATE PAIRS
        # ----------------------------------------------------

        comparisons = []

        verified_count = 0

        for first_id, second_id in sorted(pairs):

            first = by_id[first_id]

            second = by_id[second_id]

            similarity = jaccard_similarity(
                first["shingles"],
                second["shingles"],
            )

            verified_count += 1

            if similarity < self.similarity_threshold:
                continue

            comparisons.append(
                self._make_comparison(
                    first,
                    second,
                    similarity,
                    "minhash_lsh_verified_jaccard",
                )
            )

        if candidate_generation_capped:

            diagnostics.append(
                {
                    "stage": "near_duplicate_content",
                    "severity": "warning",
                    "message": (
                        "MinHash candidate generation reached "
                        "the configured pair-comparison limit. "
                        "Additional candidate pairs were not "
                        "generated or verified. Coverage is incomplete."
                    ),
                    "details": {
                        "candidate_pairs": len(pairs),
                        "comparisons_verified": verified_count,
                        "comparisons_skipped": 0,
                        "coverage_incomplete": True,
                    },
                }
            )

        diagnostics.append(
            {
                "stage": "near_duplicate_content",
                "severity": "info",
                "message": (
                    f"MinHash/LSH generated {len(pairs)} candidate "
                    f"pairs; {verified_count} were verified."
                ),
                "details": {
                    "candidate_pairs": len(pairs),
                    "comparisons_verified": verified_count,
                    "comparisons_skipped": 0,
                    "coverage_incomplete": (
                        candidate_generation_capped
                    ),
                    "comparison_summary": True,
                },
            }
        )

        groups = self._comparison_groups(
            records,
            comparisons,
            comparison_method="minhash_lsh_verified_jaccard",
        )

        return (
            groups,
            comparisons,
            diagnostics,
        )

    # --------------------------------------------------------
    # BOUNDED FALLBACK
    # --------------------------------------------------------

    def _near_duplicates_fallback(
        self,
        records: Sequence[dict[str, Any]],
        diagnostics: list[dict[str, Any]],
    ) -> tuple[
        list[DuplicateGroup],
        list[DuplicateComparison],
        list[dict[str, Any]],
    ]:
        """
        Standard-library fallback using exact Jaccard similarity.

        It is intentionally bounded.

        For large datasets, install datasketch rather than allowing
        unrestricted quadratic comparisons.
        """

        if len(records) > self.max_pages_for_fallback:

            diagnostics.append(
                {
                    "stage": "near_duplicate_content",
                    "severity": "warning",
                    "details": {
                        "total_possible_pairs": (
                            len(records) * (len(records) - 1) // 2
                        ),
                        "comparisons_checked": 0,
                        "comparisons_skipped": (
                            len(records) * (len(records) - 1) // 2
                        ),
                        "coverage_incomplete": True,
                        "comparison_summary": True,
                    },
                }
            )

            return (
                [],
                [],
                diagnostics,
            )

        # ----------------------------------------------------
        # CALCULATE TOTAL POSSIBLE PAIRS
        # ----------------------------------------------------

        total_possible_pairs = (
            len(records)
            * (len(records) - 1)
            // 2
        )

        comparison_limit = min(
            total_possible_pairs,
            self.max_pair_comparisons,
        )

        # ----------------------------------------------------
        # COMPARE PAIRS WITHOUT MATERIALIZING THE FULL LIST
        # ----------------------------------------------------

        comparisons = []

        comparisons_checked = 0

        for first, second in combinations(
            records,
            2,
        ):

            if comparisons_checked >= comparison_limit:
                break

            comparisons_checked += 1

            similarity = jaccard_similarity(
                first["shingles"],
                second["shingles"],
            )

            if similarity < self.similarity_threshold:
                continue

            comparisons.append(
                self._make_comparison(
                    first,
                    second,
                    similarity,
                    "bounded_jaccard",
                )
            )

        # ----------------------------------------------------
        # REPORT INCOMPLETE COVERAGE
        # ----------------------------------------------------

        comparisons_skipped = max(
            0,
            total_possible_pairs - comparisons_checked,
        )

        if comparisons_skipped:

            diagnostics.append(
                {
                    "stage": "near_duplicate_content",
                    "severity": "warning",
                    "message": (
                        "Fallback pair comparisons reached "
                        "the configured limit. "
                        "Near-duplicate coverage is incomplete."
                    ),
                    "details": {
                        "total_possible_pairs": total_possible_pairs,
                        "comparisons_checked": comparisons_checked,
                        "comparisons_skipped": comparisons_skipped,
                        "coverage_incomplete": True,
                    },
                }
            )

        diagnostics.append(
            {
                "stage": "near_duplicate_content",
                "severity": "info",
                "message": (
                    f"Bounded Jaccard comparison examined "
                    f"{comparisons_checked} of "
                    f"{total_possible_pairs} possible page pairs."
                ),
                "details": {
                    "total_possible_pairs": total_possible_pairs,
                    "comparisons_checked": comparisons_checked,
                    "comparisons_skipped": comparisons_skipped,
                    "coverage_incomplete": bool(
                        comparisons_skipped
                    ),
                    "comparison_summary": True,
                },
            }
        )

        groups = self._comparison_groups(
            records,
            comparisons,
            comparison_method="bounded_jaccard",
        )

        diagnostics.append(
            {
                "stage": "near_duplicate_content",
                "severity": "info",
                "message": (
                    f"Bounded Jaccard comparison examined "
                    f"{comparisons_checked} page pairs."
                ),
            }
        )

        return (
            groups,
            comparisons,
            diagnostics,
        )

    # --------------------------------------------------------
    # PAIRWISE COMPARISON
    # --------------------------------------------------------

    @staticmethod
    def _make_comparison(
        first: dict[str, Any],
        second: dict[str, Any],
        similarity: float,
        method: str,
    ) -> DuplicateComparison:

        return DuplicateComparison(
            page_id_a=first["page_id"],
            page_id_b=second["page_id"],
            url_a=first["url"],
            url_b=second["url"],
            similarity=round(
                similarity,
                6,
            ),
            comparison_method=method,
            is_duplicate=True,
            content_hash_a=first.get(
                "comparison_hash"
            ),
            content_hash_b=second.get(
                "comparison_hash"
            ),
        )

    # --------------------------------------------------------
    # NEAR-DUPLICATE GROUPS
    # --------------------------------------------------------

    def _comparison_groups(
        self,
        records: Sequence[dict[str, Any]],
        comparisons: Sequence[DuplicateComparison],
        *,
        comparison_method: str,
    ) -> list[DuplicateGroup]:

        if not comparisons:
            return []

        by_id = {
            record["page_id"]: record
            for record in records
        }

        dsu = DisjointSet(
            by_id.keys()
        )

        for comparison in comparisons:

            dsu.union(
                comparison.page_id_a,
                comparison.page_id_b,
            )

        groups = []

        for member_ids in dsu.groups():

            members = [
                by_id[page_id]
                for page_id in member_ids
            ]

            member_set = set(
                member_ids
            )

            group_comparisons = [
                item
                for item in comparisons
                if (
                    item.page_id_a in member_set
                    and item.page_id_b in member_set
                )
            ]

            if not group_comparisons:
                continue

            average_similarity = sum(
                item.similarity
                for item in group_comparisons
            ) / len(group_comparisons)

            groups.append(
                self._make_group(
                    duplicate_type="near_duplicate_content",
                    records=members,
                    normalized_value=None,
                    explanation=(
                        "Pages contain highly similar content "
                        "based on the configured shingle comparison."
                    ),
                    severity="warning",
                    comparison_method=comparison_method,
                    similarity_score=round(
                        average_similarity,
                        6,
                    ),
                    evidence={
                        "similarity_threshold": (
                            self.similarity_threshold
                        ),
                        "average_verified_similarity": round(
                            average_similarity,
                            6,
                        ),
                        "verified_pair_count": len(
                            group_comparisons
                        ),
                        "comparison_pairs": [
                            item.to_dict()
                            for item in group_comparisons
                        ],
                    },
                )
            )

        return groups

    # --------------------------------------------------------
    # GROUP CREATION
    # --------------------------------------------------------

    @staticmethod
    def _make_group(
        *,
        duplicate_type: str,
        records: Sequence[dict[str, Any]],
        normalized_value: str | None,
        explanation: str,
        severity: str,
        comparison_method: str,
        similarity_score: float | None = None,
        evidence: dict[str, Any] | None = None,
    ) -> DuplicateGroup:

        member_objects = []

        for record in records:

            member_objects.append(
                DuplicateMember(
                    page_id=record["page_id"],
                    url=record["url"],
                    original_value=(
                        normalized_value
                        if duplicate_type in {
                            "duplicate_url",
                            "url_variant",
                        }
                        else (
                            record.get("title")
                            if duplicate_type == "duplicate_title"
                            else (
                                record.get("description")
                                if duplicate_type == "duplicate_description"
                                else None
                            )
                        )
                    ),
                    normalized_value=normalized_value,
                    content_hash=record.get(
                        "comparison_hash",
                        record.get("content_hash"),
                    ),
                    word_count=record.get(
                        "effective_word_count",
                        record.get("word_count"),
                    ),
                ).to_dict()
            )

        # Group IDs are deterministic for the same member set
        # and duplicate type.

        identity = (
            duplicate_type
            + "|"
            + "|".join(
                sorted(
                    item["page_id"]
                    for item in member_objects
                )
            )
            + "|"
            + str(normalized_value or "")
        )

        group_id = (
            "dup_"
            + stable_hash(identity)[:16]
        )

        return DuplicateGroup(
            group_id=group_id,
            duplicate_type=duplicate_type,
            member_count=len(member_objects),
            members=member_objects,
            similarity_score=similarity_score,
            comparison_method=comparison_method,
            severity=severity,
            evidence=evidence or {},
            explanation=explanation,
        )

    # --------------------------------------------------------
    # PAGE-LEVEL STATISTICS
    # --------------------------------------------------------

    @staticmethod
    def _build_page_statistics(
        records: Sequence[dict[str, Any]],
        groups: Sequence[DuplicateGroup | Mapping[str, Any]],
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

                members = group.get(
                    "members",
                    [],
                )

                duplicate_type = group.get(
                    "duplicate_type"
                )

            else:

                members = group.members
                duplicate_type = group.duplicate_type

            for member in members:

                if isinstance(member, Mapping):

                    page_id = member.get(
                        "page_id"
                    )

                else:

                    page_id = get_value(
                        member,
                        "page_id",
                    )

                if page_id is None:
                    continue

                page_id = str(page_id)

                if page_id not in statistics:
                    continue

                stats = statistics[page_id]

                stats["duplicate_group_count"] += 1

                if duplicate_type is not None:

                    stats["duplicate_types"].append(
                        duplicate_type
                    )

                stats["is_duplicate"] = True

        result = []

        for stats in statistics.values():

            stats["duplicate_types"] = (
                unique_preserving_order(
                    stats["duplicate_types"]
                )
            )

            result.append(stats)

        return result


# ============================================================
# SUMMARY AGGREGATION
# ============================================================

def summarize_duplicates(
    result: DuplicateResult | Mapping[str, Any],
) -> DuplicateSummary:
    """Aggregate duplicate detection statistics."""

    if isinstance(result, DuplicateResult):

        data = result.to_dict()

    elif isinstance(result, Mapping):

        data = dict(result)

    else:

        raise TypeError(
            "result must be DuplicateResult or a mapping."
        )

    groups = data.get(
        "duplicate_groups",
        [],
    )

    counts = defaultdict(int)

    pages = set()

    for group in groups:

        if not isinstance(group, Mapping):
            continue

        duplicate_type = group.get(
            "duplicate_type"
        )

        counts[duplicate_type] += 1

        for member in group.get(
            "members",
            [],
        ):

            if isinstance(member, Mapping):

                page_id = member.get(
                    "page_id"
                )

                if page_id is not None:

                    pages.add(
                        str(page_id)
                    )

    # --------------------------------------------------------
    # COMPARISON COVERAGE
    # --------------------------------------------------------

    diagnostics = data.get(
        "diagnostics",
        [],
    )

    comparisons_completed = 0

    comparisons_skipped = 0

    incomplete = False

    for item in diagnostics:

        if not isinstance(item, Mapping):
            continue

        details = item.get(
            "details",
            {},
        )

        if not isinstance(details, Mapping):
            continue

        if not details.get("comparison_summary"):
            continue

        comparisons_completed += int(
            details.get(
                "comparisons_checked",
                details.get(
                    "comparisons_verified",
                    0,
                ),
            )
            or 0
        )

        comparisons_skipped += int(
            details.get(
                "comparisons_skipped",
                0,
            )
            or 0
        )

        if details.get("coverage_incomplete") is True:

            incomplete = True

    # --------------------------------------------------------
    # FINAL SUMMARY
    # --------------------------------------------------------

    return DuplicateSummary(
        total_pages=data.get(
            "total_pages",
            0,
        ),
        total_duplicate_groups=len(groups),
        duplicate_url_groups=counts["duplicate_url"],
        url_variant_groups=counts["url_variant"],
        duplicate_title_groups=counts["duplicate_title"],
        duplicate_description_groups=counts["duplicate_description"],
        exact_content_groups=counts["exact_content"],
        near_duplicate_groups=counts["near_duplicate_content"],
        pages_in_duplicate_groups=len(pages),
        comparisons_completed=comparisons_completed,
        comparisons_skipped=comparisons_skipped,
        analysis_complete=not incomplete,
    )


# ============================================================
# CONVENIENCE FUNCTIONS
# ============================================================

def analyze_duplicates(
    pages: Iterable[
        Mapping[str, Any] | Any
    ],
    *,
    similarity_threshold: float = DEFAULT_SIMILARITY_THRESHOLD,
) -> dict[str, Any]:
    """Run duplicate analysis and return a dictionary."""

    analyzer = DuplicateAnalyzer(
        similarity_threshold=similarity_threshold
    )

    return analyzer.analyze(
        pages
    ).to_dict()


def detect_duplicate_urls(
    pages: Iterable[
        Mapping[str, Any] | Any
    ],
) -> list[dict[str, Any]]:
    """Return URL duplicate and variant groups."""

    analyzer = DuplicateAnalyzer()

    records = [
        extract_page_identity(
            page,
            index,
        )
        for index, page in enumerate(
            pages,
            start=1,
        )
    ]

    return [
        item.to_dict()
        for item in analyzer._find_url_duplicates(
            records
        )
    ]


def detect_duplicate_titles(
    pages: Iterable[
        Mapping[str, Any] | Any
    ],
) -> list[dict[str, Any]]:
    """Return duplicate title groups."""

    analyzer = DuplicateAnalyzer()

    records = [
        extract_page_identity(
            page,
            index,
        )
        for index, page in enumerate(
            pages,
            start=1,
        )
    ]

    return [
        item.to_dict()
        for item in analyzer._find_text_duplicates(
            records,
            field_name="title",
            duplicate_type="duplicate_title",
            minimum_length=1,
        )
    ]


def detect_duplicate_descriptions(
    pages: Iterable[
        Mapping[str, Any] | Any
    ],
) -> list[dict[str, Any]]:
    """Return duplicate description groups."""

    analyzer = DuplicateAnalyzer()

    records = [
        extract_page_identity(
            page,
            index,
        )
        for index, page in enumerate(
            pages,
            start=1,
        )
    ]

    return [
        item.to_dict()
        for item in analyzer._find_text_duplicates(
            records,
            field_name="description",
            duplicate_type="duplicate_description",
            minimum_length=1,
        )
    ]


# ============================================================
# PUBLIC EXPORTS
# ============================================================

__all__ = [
    "DuplicateAnalyzer",
    "DuplicateMember",
    "DuplicateGroup",
    "DuplicateComparison",
    "DuplicateResult",
    "DuplicateSummary",
    "DisjointSet",
    "DATASKETCH_AVAILABLE",
    "DUPLICATES_SCHEMA_VERSION",
    "VALID_DUPLICATE_TYPES",
    "DEFAULT_SIMILARITY_THRESHOLD",
    "DEFAULT_SHINGLE_SIZE",
    "TRACKING_PARAMETERS",
    "normalize_text",
    "normalize_comparison_text",
    "normalize_duplicate_url",
    "url_comparison_keys",
    "extract_page_identity",
    "content_fingerprint",
    "normalize_content",
    "build_shingles",
    "jaccard_similarity",
    "summarize_duplicates",
    "analyze_duplicates",
    "detect_duplicate_urls",
    "detect_duplicate_titles",
    "detect_duplicate_descriptions",
]
