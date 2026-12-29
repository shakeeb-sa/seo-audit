
"""
SEO Auditor - Internal Link Graph and Analysis Engine.

File: analysis/internal_links.py
Module: F044

Responsibilities:
- Build a directed internal-link graph.
- Calculate inbound and outbound link metrics.
- Distinguish link occurrences from unique destinations.
- Calculate shortest crawl depth from configured seed pages.
- Identify orphan candidates and unreachable pages.
- Calculate PageRank-style graph importance.
- Analyze anchor text and link attributes.
- Preserve nofollow and sponsored link distinctions.
- Handle redirects using known redirect mappings.
- Report incomplete data and graph diagnostics.

Dependencies:
- networkx (preferred graph engine)
- Python standard library

Input:
- Page records from extraction/page_data.py.
- Link occurrences from extraction/links.py.
- Optional seed URLs and known redirects.

Output:
- Page-level internal link metrics.
- Link graph relationships.
- Orphan candidates.
- Crawl depth.
- PageRank metrics.
- Anchor text statistics.
- Structured diagnostics.

Important:
- No crawling or HTTP requests are performed.
- External links are not added to the internal graph.
- Missing destinations are not assumed to be broken.
- Orphan candidates are not automatically confirmed orphans.
- PageRank is a relative graph metric, not a Google ranking score.
- Raw link observations are preserved.
"""

from __future__ import annotations

import logging
import math
import re

from collections import Counter, defaultdict, deque
from dataclasses import asdict, dataclass, field
from typing import Any, Iterable, Mapping, Sequence
from urllib.parse import (
    parse_qsl,
    urlencode,
    urldefrag,
    urljoin,
    urlsplit,
    urlunsplit,
)


LOGGER = logging.getLogger(__name__)


# ============================================================
# CONSTANTS
# ============================================================

INTERNAL_LINK_SCHEMA_VERSION = "1.0"

DEFAULT_PAGERANK_ALPHA = 0.85

DEFAULT_PAGERANK_MAX_ITERATIONS = 100

DEFAULT_PAGERANK_TOLERANCE = 1e-8

DEFAULT_MAX_DIAGNOSTICS = 10_000

DEFAULT_MAX_LINK_RECORDS = 2_000_000

DEFAULT_MAX_URL_LENGTH = 16_384

DEFAULT_ANCHOR_SAMPLE_SIZE = 10

TRACKING_PARAMETERS = {
    "fbclid",
    "gclid",
    "dclid",
    "msclkid",
    "mc_cid",
    "mc_eid",
    "ref_src",
    "igshid",
}

NON_HTTP_SCHEMES = {
    "javascript",
    "mailto",
    "tel",
    "data",
    "blob",
    "file",
    "ftp",
    "about",
}

WHITESPACE_RE = re.compile(r"\s+")


# ============================================================
# GENERAL HELPERS
# ============================================================

def get_value(
    obj: Any,
    *names: str,
    default: Any = None,
) -> Any:
    """Read a value from a mapping or Python object."""

    if isinstance(obj, Mapping):

        for name in names:

            value = obj.get(name)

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


def normalize_text(
    value: Any,
) -> str:

    if value is None:
        return ""

    return WHITESPACE_RE.sub(
        " ",
        str(value),
    ).strip()


def safe_int(
    value: Any,
    default: int = 0,
) -> int:

    try:

        return int(value)

    except (
        ValueError,
        TypeError,
        OverflowError,
    ):

        return default


def safe_float(
    value: Any,
    default: float = 0.0,
) -> float:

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


def normalize_rel(
    value: Any,
) -> set[str]:
    """Normalize HTML rel tokens."""

    if value is None:
        return set()

    if isinstance(value, str):
        values = value.split()

    elif isinstance(value, (list, tuple, set)):
        values = []

        for item in value:
            values.extend(
                str(item).split()
            )

    else:
        values = str(value).split()

    return {
        item.strip().casefold()
        for item in values
        if item.strip()
    }


# ============================================================
# URL NORMALIZATION
# ============================================================

def normalize_url(
    url: str,
    *,
    base_url: str | None = None,
    remove_tracking_parameters: bool = False,
    sort_query_parameters: bool = False,
    remove_fragment: bool = True,
    max_length: int = DEFAULT_MAX_URL_LENGTH,
) -> str | None:
    """
    Normalize an HTTP/HTTPS URL.

    Preserves:
    - Path case.
    - Meaningful query parameters.
    - Non-default ports.

    Normalizes:
    - Scheme and hostname case.
    - Default HTTP/HTTPS ports.
    - Empty paths.
    - Relative URLs when a base URL is supplied.
    - Optional tracking parameters.
    - Optional query ordering.

    Fragments are removed by default because they do not identify
    a separate HTTP resource.

    Returns None for unsupported or invalid URLs.
    """

    if not isinstance(url, str):
        return None

    raw = url.strip()

    if not raw or len(raw) > max_length:
        return None

    if raw.startswith("#"):

        if not base_url:
            return None

        raw = base_url

    elif base_url:

        raw = urljoin(
            base_url,
            raw,
        )

    try:

        if any(
            ord(char) < 32
            for char in raw
        ):
            return None

        if remove_fragment:

            raw, _ = urldefrag(
                raw
            )

        parsed = urlsplit(
            raw
        )

        scheme = parsed.scheme.casefold()

        if scheme not in {
            "http",
            "https",
        }:
            return None

        hostname = parsed.hostname

        if not hostname:
            return None

        hostname = hostname.rstrip(".").encode(
            "idna"
        ).decode("ascii").casefold()

        username = parsed.username
        password = parsed.password

        if username is not None or password is not None:

            # Userinfo is not required for ordinary crawl URLs.
            # Preserve it rather than silently changing URL meaning.

            credentials = ""

            if username is not None:

                credentials = username

                if password is not None:
                    credentials += ":" + password

                credentials += "@"

        else:
            credentials = ""

        try:
            port = parsed.port

        except ValueError:
            return None

        if (
            port == 80
            and scheme == "http"
        ):
            port = None

        if (
            port == 443
            and scheme == "https"
        ):
            port = None

        netloc = credentials + hostname

        if port is not None:
            netloc += f":{port}"

        path = parsed.path or "/"

        # Remove dot segments without changing case.
        segments = []

        for segment in path.split("/"):

            if segment == "..":

                if segments:
                    segments.pop()

            elif segment == ".":

                continue

            else:
                segments.append(
                    segment
                )

        path = "/".join(segments)

        if not path.startswith("/"):
            path = "/" + path

        if not path:
            path = "/"

        query_pairs = parse_qsl(
            parsed.query,
            keep_blank_values=True,
        )

        if remove_tracking_parameters:

            query_pairs = [
                (key, value)
                for key, value in query_pairs
                if key.casefold() not in TRACKING_PARAMETERS
            ]

        if sort_query_parameters:

            query_pairs.sort(
                key=lambda item: (
                    item[0],
                    item[1],
                )
            )

        query = urlencode(
            query_pairs,
            doseq=True,
        )

        return urlunsplit(
            (
                scheme,
                netloc,
                path,
                query,
                "" if remove_fragment else parsed.fragment,
            )
        )

    except (
        ValueError,
        UnicodeError,
        TypeError,
    ):

        return None


def get_hostname(
    url: str | None,
) -> str | None:

    if not url:
        return None

    try:

        return (
            urlsplit(url)
            .hostname
            .casefold()
            .rstrip(".")
        )

    except (
        ValueError,
        AttributeError,
    ):

        return None


def is_internal_url(
    url: str,
    allowed_hosts: set[str],
    *,
    include_subdomains: bool = False,
) -> bool:
    """Determine whether a URL belongs to configured hosts."""

    hostname = get_hostname(
        url
    )

    if not hostname:
        return False

    if hostname in allowed_hosts:
        return True

    if include_subdomains:

        return any(
            hostname.endswith("." + host)
            for host in allowed_hosts
        )

    return False


# ============================================================
# PAGE RECORD NORMALIZATION
# ============================================================

def normalize_page_record(
    page: Any,
    index: int,
) -> dict[str, Any] | None:
    """
    Convert a direct page record or PageDataResult wrapper
    into a graph-ready page record.
    """

    # --------------------------------------------------------
    # UNWRAP PAGEDATARESULT
    # --------------------------------------------------------

    page = get_value(
        page,
        "page",
        default=page,
    )

    # --------------------------------------------------------
    # NORMALIZED URL
    # --------------------------------------------------------

    raw_url = get_value(
        page,
        "final_url",
        "normalized_url",
        "url",
        "requested_url",
        "canonical_url",
    )

    if not raw_url:
        return None

    url = normalize_url(
        str(raw_url)
    )

    if not url:
        return None

    # --------------------------------------------------------
    # PAGE IDENTITY
    # --------------------------------------------------------

    page_id = get_value(
        page,
        "page_id",
        "id",
        default=f"page_{index}",
    )

    status = safe_int(
        get_value(
            page,
            "status_code",
            "http_status",
            "status",
        ),
        default=0,
    )

    # --------------------------------------------------------
    # PAGE METRICS
    # --------------------------------------------------------

    return {
        "page_id": str(page_id),
        "url": url,
        "original_url": str(raw_url),
        "status_code": status or None,
        "title": get_value(
            page,
            "title",
        ),
        "is_seed": bool(
            get_value(
                page,
                "is_seed",
                "is_start_url",
                default=False,
            )
        ),
        "is_indexable": get_value(
            page,
            "is_indexable",
            "indexable",
        ),
        "depth": None,
        "inbound_links": 0,
        "outbound_links": 0,
        "unique_inbound_pages": 0,
        "unique_outbound_pages": 0,
        "followed_inbound_links": 0,
        "followed_outbound_links": 0,
        "nofollow_inbound_links": 0,
        "nofollow_outbound_links": 0,
        "internal_link_occurrences": 0,
        "self_referencing_links": 0,
        "unique_anchor_texts": 0,
        "empty_anchor_links": 0,
        "image_anchor_links": 0,
        "generic_anchor_links": 0,
        "pagerank": 0.0,
        "pagerank_percentage": 0.0,
        "orphan_candidate": False,
        "unreachable_from_seeds": False,
        "component_id": None,
        "known_page": True,
    }


# ============================================================
# LINK RECORD NORMALIZATION
# ============================================================

def normalize_link_record(
    link: Any,
    index: int,
    *,
    base_url: str | None = None,
) -> dict[str, Any]:
    """
    Normalize one extracted link occurrence.

    Preserve canonical scope and relationship fields
    supplied by extraction/links.py.
    """

    # --------------------------------------------------------
    # SOURCE URL
    # --------------------------------------------------------

    source = get_value(
        link,
        "source_url",
        "source_page_url",
        "page_url",
        "source",
    )

    if not source:
        source = base_url

    source_url = (
        normalize_url(
            str(source)
        )
        if source
        else None
    )

    # --------------------------------------------------------
    # DESTINATION URL
    # --------------------------------------------------------

    destination = get_value(
        link,
        "normalized_url",
        "destination_url",
        "target_url",
        "absolute_url",
        "resolved_url",
        "href",
        "url",
        "destination",
    )

    if isinstance(destination, Mapping):

        destination = get_value(
            destination,
            "url",
            "href",
            "absolute_url",
        )

    destination_url = (
        normalize_url(
            str(destination),
            base_url=source_url or base_url,
        )
        if destination
        else None
    )

    raw_href = get_value(
        link,
        "raw_href",
        "href",
        "destination_url",
        "target_url",
        "url",
    )

    # --------------------------------------------------------
    # RELATIONSHIP ATTRIBUTES
    # --------------------------------------------------------

    rel = normalize_rel(
        get_value(
            link,
            "rel_tokens",
            "rel",
        )
    )

    raw_nofollow = get_value(
        link,
        "nofollow",
        "is_nofollow",
        default=None,
    )

    raw_sponsored = get_value(
        link,
        "sponsored",
        "is_sponsored",
        default=None,
    )

    raw_ugc = get_value(
        link,
        "ugc",
        "is_ugc",
        default=None,
    )

    is_nofollow = (
        bool(raw_nofollow)
        if raw_nofollow is not None
        else "nofollow" in rel
    )

    is_sponsored = (
        bool(raw_sponsored)
        if raw_sponsored is not None
        else "sponsored" in rel
    )

    is_ugc = (
        bool(raw_ugc)
        if raw_ugc is not None
        else "ugc" in rel
    )

    # --------------------------------------------------------
    # CANONICAL SCOPE
    # --------------------------------------------------------

    raw_scope = normalize_text(
        get_value(
            link,
            "scope",
            default="",
        )
    ).casefold()

    raw_internal = get_value(
        link,
        "is_internal",
        default=None,
    )

    raw_external = get_value(
        link,
        "is_external",
        default=None,
    )

    if raw_scope in {
        "internal",
        "external",
        "unknown",
    }:

        scope = raw_scope

    elif raw_internal is True:

        scope = "internal"

    elif raw_external is True:

        scope = "external"

    elif (
        raw_internal is False
        and raw_external is False
    ):

        scope = "unknown"

    else:

        scope = None

    if scope == "internal":

        is_internal = True
        is_external = False

    elif scope == "external":

        is_internal = False
        is_external = True

    elif scope == "unknown":

        is_internal = None
        is_external = None

    else:

        is_internal = None
        is_external = None

    # --------------------------------------------------------
    # ANCHOR TEXT
    # --------------------------------------------------------

    anchor_text = normalize_text(
        get_value(
            link,
            "anchor_text",
            "raw_anchor_text",
            "text",
            "visible_text",
            "label",
            default="",
        )
    )

    element_type = normalize_text(
        get_value(
            link,
            "element_type",
            "tag",
            "tag_name",
            default="a",
        )
    ).casefold()

    target = normalize_text(
        get_value(
            link,
            "target",
        )
    )

    image_anchor = bool(
        get_value(
            link,
            "image_anchor",
            "is_image_anchor",
            default=False,
        )
    )

    # --------------------------------------------------------
    # FOLLOW STATE
    # --------------------------------------------------------

    raw_follow = get_value(
        link,
        "follow",
        "is_followed",
        default=None,
    )

    is_followed = (
        bool(raw_follow)
        if raw_follow is not None
        else not is_nofollow
    )

    # --------------------------------------------------------
    # RESULT
    # --------------------------------------------------------

    return {
        "link_id": str(
            get_value(
                link,
                "link_id",
                "id",
                default=f"link_{index}",
            )
        ),
        "source_page_id": get_value(
            link,
            "source_page_id",
        ),
        "source_url": source_url,
        "destination_url": destination_url,
        "raw_href": (
            str(raw_href)
            if raw_href is not None
            else None
        ),
        "anchor_text": anchor_text,
        "rel": sorted(rel),
        "scope": scope,
        "target": target or None,
        "element_type": element_type or "unknown",
        "is_nofollow": is_nofollow,
        "is_sponsored": is_sponsored,
        "is_ugc": is_ugc,
        "is_image_anchor": image_anchor,
        "is_internal": is_internal,
        "is_external": is_external,
        "is_followed": is_followed,
        "is_self_link": False,
        "destination_known": False,
        "redirected_destination": None,
        "source_record_index": index,
    }
    """Normalize one extracted anchor occurrence."""

    source = get_value(
        link,
        "source_url",
        "source_page_url",
        "page_url",
        "source",
    )

    destination = get_value(
        link,
        "destination_url",
        "target_url",
        "absolute_url",
        "resolved_url",
        "href",
        "url",
        "destination",
    )

    if isinstance(destination, Mapping):

        destination = get_value(
            destination,
            "url",
            "href",
            "absolute_url",
        )

    if not source:
        source = base_url

    source_url = (
        normalize_url(
            str(source)
        )
        if source
        else None
    )

    destination_url = (
        normalize_url(
            str(destination),
            base_url=source_url or base_url,
        )
        if destination
        else None
    )

    raw_href = get_value(
        link,
        "href",
        "raw_href",
        "destination_url",
        "target_url",
        "url",
    )

    rel = normalize_rel(
        get_value(
            link,
            "rel",
            "rel_tokens",
        )
    )

    anchor_text = normalize_text(
        get_value(
            link,
            "anchor_text",
            "text",
            "visible_text",
            "label",
            default="",
        )
    )

    element_type = normalize_text(
        get_value(
            link,
            "element_type",
            "tag",
            "tag_name",
            default="a",
        )
    ).casefold()

    target = normalize_text(
        get_value(
            link,
            "target",
        )
    )

    image_anchor = bool(
        get_value(
            link,
            "is_image_anchor",
            "image_anchor",
            default=False,
        )
    )

    return {
        "link_id": str(
            get_value(
                link,
                "link_id",
                "id",
                default=f"link_{index}",
            )
        ),
        "source_url": source_url,
        "destination_url": destination_url,
        "raw_href": str(raw_href) if raw_href is not None else None,
        "anchor_text": anchor_text,
        "rel": sorted(rel),
        "target": target or None,
        "element_type": element_type or "unknown",
        "is_nofollow": "nofollow" in rel,
        "is_sponsored": "sponsored" in rel,
        "is_ugc": "ugc" in rel,
        "is_image_anchor": image_anchor,
        "is_internal": False,
        "is_followed": False,
        "is_self_link": False,
        "destination_known": False,
        "redirected_destination": None,
        "source_record_index": index,
    }

# ============================================================
# EXTRACTED LINK RECORD ADAPTERS
# ============================================================

def _as_mapping(
    value: Any,
) -> Mapping[str, Any]:
    """Convert mappings and supported result objects to mappings."""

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


def _as_record_list(
    value: Any,
) -> list[Any]:
    """Convert an iterable of records into a list safely."""

    if isinstance(
        value,
        Iterable,
    ) and not isinstance(
        value,
        (str, bytes, Mapping),
    ):

        return list(value)

    return []


def _extract_nested_link_records(
    page: Any,
) -> list[Any]:
    """
    Extract link occurrences from direct page fields or
    nested PageDataResult extraction results.

    Source HTML is preferred. Rendered links are used only
    when source link observations are unavailable.
    """

    wrapper = page

    page_payload = get_value(
        wrapper,
        "page",
        default=wrapper,
    )

    page_url = get_value(
        page_payload,
        "final_url",
        "normalized_url",
        "url",
        "requested_url",
    )

    # --------------------------------------------------------
    # DIRECT LINK RECORDS
    # --------------------------------------------------------

    direct_links = get_value(
        page_payload,
        "links",
        "link_records",
        "anchors",
        default=None,
    )

    records = _as_record_list(
        direct_links
    )

    if not records:

        direct_links = get_value(
            wrapper,
            "links",
            "link_records",
            "anchors",
            default=None,
        )

        records = _as_record_list(
            direct_links
        )

    if records:
        selected_records = records

    else:

        # ----------------------------------------------------
        # PAGE EXTRACTION RESULTS
        # ----------------------------------------------------

        extraction_results = get_value(
            wrapper,
            "extraction_results",
            default=None,
        )

        if not isinstance(
            extraction_results,
            Mapping,
        ):

            extraction_results = get_value(
                page_payload,
                "extraction_results",
                default={},
            )

        extraction_results = _as_mapping(
            extraction_results
        )

        selected_records = []

        # Source representation has priority.
        # Rendered representation is a fallback, not an
        # additional copy of the same link occurrences.

        for representation in (
            "source",
            "rendered",
        ):

            representation_data = _as_mapping(
                extraction_results.get(
                    representation,
                    {},
                )
            )

            link_result = representation_data.get(
                "links"
            )

            if link_result is None:
                continue

            link_result_data = _as_mapping(
                link_result
            )

            # ------------------------------------------------
            # SOURCE LINKS
            # ------------------------------------------------

            source_data = _as_mapping(
                link_result_data.get(
                    "source",
                    {},
                )
            )

            candidate = _as_record_list(
                source_data.get(
                    "links",
                    [],
                )
            )

            # ------------------------------------------------
            # RENDERED FALLBACK
            # ------------------------------------------------

            if not candidate:

                rendered_data = _as_mapping(
                    link_result_data.get(
                        "rendered",
                        {},
                    )
                )

                candidate = _as_record_list(
                    rendered_data.get(
                        "links",
                        [],
                    )
                )

            # ------------------------------------------------
            # DIRECT LINK RESULT FALLBACK
            # ------------------------------------------------

            if not candidate:

                candidate = _as_record_list(
                    link_result_data.get(
                        "links",
                        [],
                    )
                )

            if candidate:

                selected_records = candidate

                break

    # --------------------------------------------------------
    # RESTORE SOURCE PAGE URL WHEN MISSING
    # --------------------------------------------------------

    output = []

    for link in selected_records:

        link_data = _as_mapping(
            link
        )

        if link_data:

            copied = dict(
                link_data
            )

            if not any(
                copied.get(key)
                for key in (
                    "source_url",
                    "source_page_url",
                    "page_url",
                )
            ):

                copied["source_page_url"] = page_url

            output.append(
                copied
            )

        else:

            output.append(
                link
            )

    return output

# ============================================================
# REDIRECT RESOLUTION
# ============================================================

def resolve_redirect(
    url: str,
    redirects: Mapping[str, str],
    *,
    max_hops: int = 10,
) -> tuple[str, list[str], bool]:
    """
    Resolve known redirect mappings.

    Returns:
        final_url, redirect_chain, has_loop
    """

    current = url

    chain = [current]

    visited = {
        current
    }

    for _ in range(max_hops):

        target = redirects.get(
            current
        )

        if not target:
            return current, chain, False

        normalized = normalize_url(
            str(target),
            base_url=current,
        )

        if not normalized:
            return current, chain, False

        if normalized in visited:

            chain.append(
                normalized
            )

            return current, chain, True

        current = normalized

        chain.append(
            current
        )

        visited.add(
            current
        )

    if redirects.get(current):

        return current, chain, False

    return current, chain, False


# ============================================================
# GRAPH RESULT MODELS
# ============================================================

@dataclass(slots=True)
class InternalLinkDiagnostic:
    """One graph or relationship diagnostic."""

    code: str

    severity: str

    message: str

    page_url: str | None = None

    link_id: str | None = None

    evidence: dict[str, Any] = field(
        default_factory=dict
    )

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(slots=True)
class InternalPageMetrics:
    """Internal link metrics for one known page."""

    page_id: str

    url: str

    inbound_links: int

    outbound_links: int

    unique_inbound_pages: int

    unique_outbound_pages: int

    followed_inbound_links: int

    followed_outbound_links: int

    nofollow_inbound_links: int

    nofollow_outbound_links: int

    depth: int | None

    pagerank: float

    orphan_candidate: bool

    unreachable_from_seeds: bool

    anchor_text_distribution: dict[str, int]

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(slots=True)
class InternalLinkAnalysisResult:
    """Complete website internal link analysis."""

    total_pages: int

    total_link_occurrences: int

    internal_link_occurrences: int

    external_link_occurrences: int

    invalid_link_occurrences: int

    unique_internal_edges: int

    seed_urls: list[str]

    page_metrics: list[dict[str, Any]]

    internal_links: list[dict[str, Any]]

    orphan_candidates: list[dict[str, Any]]

    unreachable_pages: list[dict[str, Any]]

    graph_summary: dict[str, Any]

    diagnostics: list[dict[str, Any]]

    configuration: dict[str, Any]

    unknown_scope_occurrences: int = 0

    schema_version: str = INTERNAL_LINK_SCHEMA_VERSION

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


# ============================================================
# INTERNAL LINK ANALYZER
# ============================================================

class InternalLinkAnalyzer:
    """
    Analyze internal website links.

    Graph nodes:
        Normalized page URLs.

    Graph edges:
        Unique followed internal source/destination relationships.

    Link occurrences:
        Every observed anchor remains separately available.

    PageRank:
        Calculated over the followed-link graph.

    Depth:
        Shortest directed path from configured seed pages.

    Orphan candidates:
        Known pages with no inbound internal link occurrences,
        excluding configured seeds by default.
    """

    def __init__(
        self,
        *,
        root_url: str | None = None,
        seed_urls: Iterable[str] | None = None,
        allowed_hosts: Iterable[str] | None = None,
        include_subdomains: bool = False,
        include_nofollow_in_graph: bool = False,
        include_sponsored_in_graph: bool = False,
        exclude_self_links_from_graph: bool = True,
        include_query_parameters: bool = True,
        remove_tracking_parameters: bool = False,
        sort_query_parameters: bool = False,
        resolve_redirects: bool = False,
        redirects: Mapping[str, str] | None = None,
        pagerank_alpha: float = DEFAULT_PAGERANK_ALPHA,
        pagerank_max_iterations: int = DEFAULT_PAGERANK_MAX_ITERATIONS,
        pagerank_tolerance: float = DEFAULT_PAGERANK_TOLERANCE,
        orphan_exclude_seeds: bool = True,
        max_diagnostics: int = DEFAULT_MAX_DIAGNOSTICS,
        max_link_records: int = DEFAULT_MAX_LINK_RECORDS,
    ) -> None:

        if not 0 < pagerank_alpha < 1:

            raise ValueError(
                "pagerank_alpha must be between 0 and 1."
            )

        if pagerank_max_iterations < 1:

            raise ValueError(
                "pagerank_max_iterations must be positive."
            )

        if pagerank_tolerance <= 0:

            raise ValueError(
                "pagerank_tolerance must be positive."
            )

        if max_diagnostics < 1:

            raise ValueError(
                "max_diagnostics must be positive."
            )

        if max_link_records < 1:

            raise ValueError(
                "max_link_records must be positive."
            )

        self.root_url = normalize_url(
            root_url
        ) if root_url else None

        self.seed_urls = [
            normalized
            for item in (seed_urls or [])
            if (
                normalized := normalize_url(
                    str(item)
                )
            )
        ]

        self.allowed_hosts = {
            str(host).casefold().rstrip(".")
            for host in (allowed_hosts or [])
            if host
        }

        if self.root_url:

            root_host = get_hostname(
                self.root_url
            )

            if root_host:
                self.allowed_hosts.add(
                    root_host
                )

        self.include_subdomains = include_subdomains

        self.include_nofollow_in_graph = include_nofollow_in_graph

        self.include_sponsored_in_graph = include_sponsored_in_graph

        self.exclude_self_links_from_graph = exclude_self_links_from_graph

        self.include_query_parameters = include_query_parameters

        self.remove_tracking_parameters = remove_tracking_parameters

        self.sort_query_parameters = sort_query_parameters

        self.resolve_redirects = resolve_redirects

        self.redirects = {
            normalize_url(str(source)): normalize_url(
                str(target),
                base_url=str(source),
            )
            for source, target in (redirects or {}).items()
            if (
                normalize_url(str(source))
                and normalize_url(
                    str(target),
                    base_url=str(source),
                )
            )
        }

        self.pagerank_alpha = pagerank_alpha

        self.pagerank_max_iterations = pagerank_max_iterations

        self.pagerank_tolerance = pagerank_tolerance

        self.orphan_exclude_seeds = orphan_exclude_seeds

        self.max_diagnostics = max_diagnostics

        self.max_link_records = max_link_records

        self._diagnostics: list[
            InternalLinkDiagnostic
        ] = []

    # --------------------------------------------------------
    # CONFIGURATION
    # --------------------------------------------------------

    def configuration(self) -> dict[str, Any]:

        return {
            "root_url": self.root_url,
            "seed_urls": list(self.seed_urls),
            "allowed_hosts": sorted(self.allowed_hosts),
            "include_subdomains": self.include_subdomains,
            "include_nofollow_in_graph": self.include_nofollow_in_graph,
            "include_sponsored_in_graph": self.include_sponsored_in_graph,
            "exclude_self_links_from_graph": self.exclude_self_links_from_graph,
            "include_query_parameters": self.include_query_parameters,
            "remove_tracking_parameters": self.remove_tracking_parameters,
            "sort_query_parameters": self.sort_query_parameters,
            "resolve_redirects": self.resolve_redirects,
            "pagerank_alpha": self.pagerank_alpha,
            "pagerank_max_iterations": self.pagerank_max_iterations,
            "pagerank_tolerance": self.pagerank_tolerance,
            "orphan_exclude_seeds": self.orphan_exclude_seeds,
            "max_diagnostics": self.max_diagnostics,
            "max_link_records": self.max_link_records,
        }

    # --------------------------------------------------------
    # DIAGNOSTICS
    # --------------------------------------------------------

    def _add_diagnostic(
        self,
        code: str,
        severity: str,
        message: str,
        *,
        page_url: str | None = None,
        link_id: str | None = None,
        evidence: Mapping[str, Any] | None = None,
    ) -> None:

        if len(self._diagnostics) >= self.max_diagnostics:
            return

        self._diagnostics.append(
            InternalLinkDiagnostic(
                code=code,
                severity=severity,
                message=message,
                page_url=page_url,
                link_id=link_id,
                evidence=dict(
                    evidence or {}
                ),
            )
        )

    # --------------------------------------------------------
    # MAIN ANALYSIS
    # --------------------------------------------------------

    def analyze(
        self,
        pages: Iterable[Any],
        links: Iterable[Any] | None = None,
    ) -> InternalLinkAnalysisResult:
        """
        Build and analyze the website link graph.

        Parameters:
            pages:
                Extracted page records.

            links:
                Link occurrences from extraction/links.py.

                If omitted, the analyzer attempts to read links
                nested inside each page record.
        """

        self._diagnostics = []

        page_records = list(
            pages
        )

        if links is None:

            link_records = []

            for page in page_records:

                link_records.extend(
                    _extract_nested_link_records(
                        page
                    )
                )

        else:

            link_records = list(
                links
            )

        if len(link_records) > self.max_link_records:

            self._add_diagnostic(
                "link_record_limit_exceeded",
                "warning",
                (
                    "Link records exceeded the configured maximum. "
                    "Analysis was stopped to prevent excessive memory use."
                ),
                evidence={
                    "observed": len(link_records),
                    "maximum": self.max_link_records,
                },
            )

            link_records = link_records[
                :self.max_link_records
            ]

        # ----------------------------------------------------
        # NORMALIZE PAGES
        # ----------------------------------------------------

        normalized_pages = []

        page_by_url = {}

        page_id_by_url = {}

        for index, page in enumerate(
            page_records,
            start=1,
        ):

            normalized = normalize_page_record(
                page,
                index,
            )

            if normalized is None:

                self._add_diagnostic(
                    "invalid_page_url",
                    "warning",
                    "Page record did not contain a valid HTTP/HTTPS URL.",
                )

                continue

            url = normalized["url"]

            # Apply the same URL identity settings to page records
            # that are applied later to link source/destination URLs.
            if not self.include_query_parameters:

                url = self._without_query(
                    url
                )

            else:

                url = normalize_url(
                    url,
                    remove_tracking_parameters=self.remove_tracking_parameters,
                    sort_query_parameters=self.sort_query_parameters,
                )

            if not url:

                self._add_diagnostic(
                    "invalid_normalized_page_url",
                    "warning",
                    "Page URL could not be normalized using the configured URL identity settings.",
                )

                continue

            normalized["url"] = url

            if url in page_by_url:

                self._add_diagnostic(
                    "duplicate_normalized_page",
                    "warning",
                    (
                        "Multiple page records normalized to the same URL. "
                        "The first page record is retained for graph identity."
                    ),
                    page_url=url,
                )

                continue

            normalized_pages.append(
                normalized
            )

            page_by_url[url] = normalized

            page_id_by_url[url] = normalized[
                "page_id"
            ]
        # ----------------------------------------------------
        # PAGE ID TO URL LOOKUP
        # ----------------------------------------------------

        page_url_by_id = {}

        for page in normalized_pages:

            page_url_by_id.setdefault(
                page["page_id"],
                page["url"],
            )            

        # ----------------------------------------------------
        # DETERMINE SITE HOSTS
        # ----------------------------------------------------

        if not self.allowed_hosts:

            if self.seed_urls:

                self.allowed_hosts = {
                    host
                    for url in self.seed_urls
                    if (
                        host := get_hostname(url)
                    )
                }

            else:

                self.allowed_hosts = {
                    host
                    for url in page_by_url
                    if (
                        host := get_hostname(url)
                    )
                }

        if not self.allowed_hosts:

            self._add_diagnostic(
                "missing_site_scope",
                "error",
                (
                    "Could not determine the website host. "
                    "Provide root_url, seed_urls or allowed_hosts."
                ),
            )

        # ----------------------------------------------------
        # PREPARE SEEDS
        # ----------------------------------------------------

        seeds = set()

        configured_seeds = list(
            self.seed_urls
        )

        if self.root_url:
            configured_seeds.append(
                self.root_url
            )

        for seed in configured_seeds:

            if not self.include_query_parameters:

                normalized_seed = self._without_query(
                    seed
                )

            else:

                normalized_seed = normalize_url(
                    seed,
                    remove_tracking_parameters=self.remove_tracking_parameters,
                    sort_query_parameters=self.sort_query_parameters,
                )

            if normalized_seed:
                seeds.add(normalized_seed)

        for page in normalized_pages:

            if page["is_seed"]:
                seeds.add(
                    page["url"]
                )

        # Keep configured seeds even if they are not in page records.
        # Graph depth will only be calculated for known graph nodes.

        # ----------------------------------------------------
        # NORMALIZE LINK OCCURRENCES
        # ----------------------------------------------------

        normalized_links = []

        for index, link in enumerate(
            link_records,
            start=1,
        ):

            source_page_id = get_value(
                link,
                "source_page_id",
            )

            source_page_url = (
                page_url_by_id.get(
                    str(source_page_id)
                )
                if source_page_id is not None
                else None
            )

            record = normalize_link_record(
                link,
                index,
                base_url=source_page_url,
            )

            source = record[
                "source_url"
            ]

            destination = record[
                "destination_url"
            ]

            if not source or not destination:

                self._add_diagnostic(
                    "invalid_link_url",
                    "warning",
                    (
                        "Link has a missing or unsupported source/destination URL."
                    ),
                    link_id=record["link_id"],
                    page_url=source,
                    evidence={
                        "raw_href": record["raw_href"],
                    },
                )

                normalized_links.append(
                    record
                )

                continue

            # Respect optional query handling.
            if not self.include_query_parameters:

                source = self._without_query(
                    source
                )

                destination = self._without_query(
                    destination
                )

                record["source_url"] = source

                record["destination_url"] = destination

            elif self.remove_tracking_parameters:

                source = normalize_url(
                    source,
                    remove_tracking_parameters=True,
                    sort_query_parameters=self.sort_query_parameters,
                )

                destination = normalize_url(
                    destination,
                    remove_tracking_parameters=True,
                    sort_query_parameters=self.sort_query_parameters,
                )

                record["source_url"] = source

                record["destination_url"] = destination

            if self.sort_query_parameters:

                source = normalize_url(
                    source,
                    sort_query_parameters=True,
                )

                destination = normalize_url(
                    destination,
                    sort_query_parameters=True,
                )

                record["source_url"] = source

                record["destination_url"] = destination

            # Redirect resolution is optional and keeps the
            # original destination in the raw observation.
            if self.resolve_redirects:

                final_url, chain, has_loop = resolve_redirect(
                    destination,
                    self.redirects,
                )

                record["redirected_destination"] = final_url

                record["redirect_chain"] = chain

                record["destination_url"] = final_url

                if has_loop:

                    self._add_diagnostic(
                        "redirect_loop",
                        "warning",
                        "Known redirect mapping contains a loop.",
                        link_id=record["link_id"],
                        page_url=source,
                        evidence={
                            "redirect_chain": chain,
                        },
                    )

                destination = final_url

            # ------------------------------------------------
            # INTERNAL / EXTERNAL / UNKNOWN CLASSIFICATION
            # ------------------------------------------------

            scope = record.get(
                "scope"
            )

            if scope not in {
                "internal",
                "external",
                "unknown",
            }:

                # No trustworthy extraction classification
                # was supplied. Infer scope from the configured
                # website hosts.

                inferred_internal = is_internal_url(
                    destination,
                    self.allowed_hosts,
                    include_subdomains=self.include_subdomains,
                )

                if inferred_internal:

                    scope = "internal"

                else:

                    scope = "external"

            if scope == "internal":

                record["is_internal"] = True
                record["is_external"] = False

            elif scope == "external":

                record["is_internal"] = False
                record["is_external"] = True

            else:

                record["is_internal"] = None
                record["is_external"] = None

            record["scope"] = scope

            # ------------------------------------------------
            # LINK RELATIONSHIPS
            # ------------------------------------------------

            record["is_self_link"] = (
                source == destination
            )

            record["destination_known"] = (
                destination in page_by_url
            )

            # ------------------------------------------------
            # INTERNAL DESTINATION DIAGNOSTICS
            # ------------------------------------------------

            if (
                record["is_internal"] is True
                and not record["destination_known"]
            ):

                self._add_diagnostic(
                    "uncrawled_internal_destination",
                    "info",
                    (
                        "Internal link points to a destination "
                        "that has no matching page record."
                    ),
                    page_url=source,
                    link_id=record["link_id"],
                    evidence={
                        "destination_url": destination,
                    },
                )

            if (
                record["is_internal"]
                and not record["destination_known"]
            ):

                self._add_diagnostic(
                    "uncrawled_internal_destination",
                    "info",
                    (
                        "Internal link points to a destination "
                        "that has no matching page record."
                    ),
                    page_url=source,
                    link_id=record["link_id"],
                    evidence={
                        "destination_url": destination,
                    },
                )

            normalized_links.append(
                record
            )

        # ----------------------------------------------------
        # BUILD GRAPH
        # ----------------------------------------------------

        graph, occurrence_edges = self._build_graph(
            normalized_pages,
            normalized_links,
        )

        # ----------------------------------------------------
        # CALCULATE DEPTH
        # ----------------------------------------------------

        depth_map = self._calculate_depth(
            graph,
            seeds,
        )

        # ----------------------------------------------------
        # CALCULATE PAGERANK
        # ----------------------------------------------------

        pagerank = self._calculate_pagerank(
            graph
        )

        # ----------------------------------------------------
        # COMPONENTS
        # ----------------------------------------------------

        component_map = self._calculate_components(
            graph
        )

        # ----------------------------------------------------
        # AGGREGATE PAGE METRICS
        # ----------------------------------------------------

        page_metrics = self._calculate_page_metrics(
            normalized_pages,
            normalized_links,
            occurrence_edges,
            depth_map,
            pagerank,
            component_map,
            seeds,
        )

        # ----------------------------------------------------
        # ORPHAN CANDIDATES
        # ----------------------------------------------------

        orphan_candidates = [
            item
            for item in page_metrics
            if item["orphan_candidate"]
        ]

        unreachable_pages = [
            item
            for item in page_metrics
            if item["unreachable_from_seeds"]
        ]

        # ----------------------------------------------------
        # GRAPH SUMMARY
        # ----------------------------------------------------

        # ----------------------------------------------------
        # LINK SCOPE COUNTS
        # ----------------------------------------------------

        internal_count = sum(
            1
            for item in normalized_links
            if item["is_internal"] is True
        )

        external_count = sum(
            1
            for item in normalized_links
            if item["is_external"] is True
        )

        unknown_scope_count = sum(
            1
            for item in normalized_links
            if item["scope"] == "unknown"
        )

        invalid_count = sum(
            1
            for item in normalized_links
            if (
                not item["source_url"]
                or not item["destination_url"]
            )
        )

        unique_edges = len(
            occurrence_edges
        )

        graph_summary = {
            "node_count": graph.number_of_nodes(),
            "known_page_count": len(normalized_pages),
            "graph_edge_count": graph.number_of_edges(),
            "unique_internal_edges": unique_edges,
            "internal_link_occurrences": internal_count,
            "external_link_occurrences": external_count,
            "unknown_scope_occurrences": unknown_scope_count,
            "invalid_link_occurrences": invalid_count,
            "orphan_candidate_count": len(
                orphan_candidates
            ),
            "unreachable_page_count": len(
                unreachable_pages
            ),
            "seed_count": len(seeds),
            "reachable_node_count": len(
                depth_map
            ),
            "component_count": len(
                set(component_map.values())
            ),
            "pagerank_available": bool(
                pagerank
            ),
        }

        return InternalLinkAnalysisResult(
            total_pages=len(normalized_pages),
            total_link_occurrences=len(normalized_links),
            internal_link_occurrences=internal_count,
            external_link_occurrences=external_count,
            invalid_link_occurrences=invalid_count,
            unknown_scope_occurrences=unknown_scope_count,
            unique_internal_edges=unique_edges,
            seed_urls=sorted(seeds),
            page_metrics=page_metrics,
            internal_links=normalized_links,
            orphan_candidates=orphan_candidates,
            unreachable_pages=unreachable_pages,
            graph_summary=graph_summary,
            diagnostics=[
                item.to_dict()
                for item in self._diagnostics
            ],
            configuration=self.configuration(),
        )

    # --------------------------------------------------------
    # URL QUERY HANDLING
    # --------------------------------------------------------

    @staticmethod
    def _without_query(
        url: str,
    ) -> str:

        parsed = urlsplit(
            url
        )

        return urlunsplit(
            (
                parsed.scheme,
                parsed.netloc,
                parsed.path,
                "",
                "",
            )
        )

    # --------------------------------------------------------
    # GRAPH CONSTRUCTION
    # --------------------------------------------------------

    def _build_graph(
        self,
        pages: Sequence[dict[str, Any]],
        links: Sequence[dict[str, Any]],
    ) -> tuple[Any, dict[tuple[str, str], int]]:
        """Build a directed graph of followed internal relationships."""

        try:
            import networkx as nx

        except ImportError as exc:

            raise RuntimeError(
                "NetworkX is required for internal link graph analysis. "
                "Install it with: pip install networkx"
            ) from exc

        graph = nx.DiGraph()

        for page in pages:

            graph.add_node(
                page["url"],
                page_id=page["page_id"],
                known_page=True,
            )

        occurrence_edges = defaultdict(
            int
        )

        for link in links:

            source = link["source_url"]

            destination = link["destination_url"]

            if not source or not destination:
                continue

            if not link["is_internal"]:
                continue

            if source not in graph:
                graph.add_node(
                    source,
                    known_page=False,
                )

            if destination not in graph:
                graph.add_node(
                    destination,
                    known_page=False,
                )

            if (
                self.exclude_self_links_from_graph
                and source == destination
            ):
                continue

            if (
                link["is_nofollow"]
                and not self.include_nofollow_in_graph
            ):
                continue

            if (
                link["is_sponsored"]
                and not self.include_sponsored_in_graph
            ):
                continue

            occurrence_edges[
                (source, destination)
            ] += 1

        for (
            source,
            destination,
        ), count in occurrence_edges.items():

            graph.add_edge(
                source,
                destination,
                weight=1.0,
                occurrence_count=count,
            )

        return graph, dict(
            occurrence_edges
        )

    # --------------------------------------------------------
    # DEPTH
    # --------------------------------------------------------

    def _calculate_depth(
        self,
        graph: Any,
        seeds: set[str],
    ) -> dict[str, int]:
        """Calculate shortest directed distance from seed pages."""

        try:
            import networkx as nx

        except ImportError as exc:

            raise RuntimeError(
                "NetworkX is required for depth analysis."
            ) from exc

        valid_seeds = [
            seed
            for seed in seeds
            if seed in graph
        ]

        if not valid_seeds:

            self._add_diagnostic(
                "no_valid_seed_nodes",
                "warning",
                (
                    "No configured seed URL matched a graph node. "
                    "Crawl depth cannot be calculated."
                ),
            )

            return {}

        lengths = {}

        for seed in valid_seeds:

            try:

                distances = nx.single_source_shortest_path_length(
                    graph,
                    seed,
                )

            except (
                nx.NetworkXError,
                nx.NodeNotFound,
            ):

                continue

            for url, depth in distances.items():

                current = lengths.get(
                    url
                )

                if current is None or depth < current:

                    lengths[url] = depth

        return lengths

    # --------------------------------------------------------
    # PAGERANK
    # --------------------------------------------------------

    def _calculate_pagerank(
        self,
        graph: Any,
    ) -> dict[str, float]:
        """Calculate relative PageRank using NetworkX."""

        if graph.number_of_nodes() == 0:
            return {}

        try:

            import networkx as nx

            result = nx.pagerank(
                graph,
                alpha=self.pagerank_alpha,
                max_iter=self.pagerank_max_iterations,
                tol=self.pagerank_tolerance,
                weight="weight",
            )

            return {
                str(url): safe_float(score)
                for url, score in result.items()
            }

        except ImportError as exc:

            self._add_diagnostic(
                "networkx_unavailable",
                "error",
                (
                    "NetworkX is required to calculate PageRank. "
                    "Install it using pip install networkx."
                ),
            )

            LOGGER.error(
                "NetworkX unavailable: %s",
                exc,
            )

            return {}

        except Exception as exc:

            self._add_diagnostic(
                "pagerank_calculation_failed",
                "warning",
                (
                    "PageRank calculation did not complete. "
                    "PageRank values will be unavailable."
                ),
                evidence={
                    "error": str(exc),
                },
            )

            LOGGER.warning(
                "PageRank calculation failed: %s",
                exc,
            )

            return {}

    # --------------------------------------------------------
    # CONNECTED COMPONENTS
    # --------------------------------------------------------

    def _calculate_components(
        self,
        graph: Any,
    ) -> dict[str, int]:

        if graph.number_of_nodes() == 0:
            return {}

        try:

            import networkx as nx

            components = nx.weakly_connected_components(
                graph
            )

            result = {}

            for component_id, nodes in enumerate(
                components,
                start=1,
            ):

                for node in nodes:
                    result[node] = component_id

            return result

        except ImportError:
            return {}

    # --------------------------------------------------------
    # PAGE METRICS
    # --------------------------------------------------------

    def _calculate_page_metrics(
        self,
        pages: Sequence[dict[str, Any]],
        links: Sequence[dict[str, Any]],
        occurrence_edges: Mapping[tuple[str, str], int],
        depth_map: Mapping[str, int],
        pagerank: Mapping[str, float],
        component_map: Mapping[str, int],
        seeds: set[str],
    ) -> list[dict[str, Any]]:
        """Calculate inbound/outbound metrics for each known page."""

        inbound = defaultdict(
            list
        )

        outbound = defaultdict(
            list
        )

        inbound_pages = defaultdict(
            set
        )

        outbound_pages = defaultdict(
            set
        )

        followed_inbound = Counter()

        followed_outbound = Counter()

        nofollow_inbound = Counter()

        nofollow_outbound = Counter()

        anchor_distribution = defaultdict(
            Counter
        )

        empty_anchor = Counter()

        image_anchor = Counter()

        generic_anchor = Counter()

        self_links = Counter()

        for link in links:

            source = link["source_url"]

            destination = link["destination_url"]

            if not source or not destination:
                continue

            if not link["is_internal"]:
                continue

            inbound[destination].append(
                link
            )

            outbound[source].append(
                link
            )

            inbound_pages[destination].add(
                source
            )

            outbound_pages[source].add(
                destination
            )

            if link["is_self_link"]:

                self_links[source] += 1

            if link["is_followed"]:

                followed_inbound[destination] += 1

                followed_outbound[source] += 1

            else:

                nofollow_inbound[destination] += 1

                nofollow_outbound[source] += 1

            anchor = link["anchor_text"]

            if anchor:

                anchor_distribution[destination][
                    anchor
                ] += 1

            else:

                empty_anchor[destination] += 1

            if link["is_image_anchor"]:

                image_anchor[destination] += 1

            if anchor.casefold() in {
                "click here",
                "read more",
                "learn more",
                "here",
                "more",
                "view",
                "link",
            }:

                generic_anchor[destination] += 1

        page_metrics = []

        for page in pages:

            url = page["url"]

            is_seed = url in seeds

            inbound_count = len(
                inbound[url]
            )

            outbound_count = len(
                outbound[url]
            )

            unique_inbound = len(
                inbound_pages[url]
            )

            unique_outbound = len(
                outbound_pages[url]
            )

            depth = depth_map.get(
                url
            )

            unreachable = depth is None

            orphan = (
                inbound_count == 0
                and not (
                    self.orphan_exclude_seeds
                    and is_seed
                )
            )

            score = safe_float(
                pagerank.get(
                    url,
                    0.0,
                )
            )

            # Preserve all occurrences in link metrics.
            # PageRank uses unique graph relationships.

            metrics = {
                **page,
                "inbound_links": inbound_count,
                "outbound_links": outbound_count,
                "unique_inbound_pages": unique_inbound,
                "unique_outbound_pages": unique_outbound,
                "followed_inbound_links": followed_inbound[url],
                "followed_outbound_links": followed_outbound[url],
                "nofollow_inbound_links": nofollow_inbound[url],
                "nofollow_outbound_links": nofollow_outbound[url],
                "internal_link_occurrences": (
                    inbound_count + outbound_count
                ),
                "self_referencing_links": self_links[url],
                "unique_anchor_texts": len(
                    anchor_distribution[url]
                ),
                "empty_anchor_links": empty_anchor[url],
                "image_anchor_links": image_anchor[url],
                "generic_anchor_links": generic_anchor[url],
                "depth": depth,
                "pagerank": score,
                "pagerank_percentage": round(
                    score * 100,
                    8,
                ),
                "orphan_candidate": orphan,
                "unreachable_from_seeds": unreachable,
                "component_id": component_map.get(url),
                "is_seed": is_seed,
                "known_page": True,
                "anchor_text_distribution": dict(
                    anchor_distribution[url]
                ),
                "top_anchor_texts": [
                    {
                        "anchor_text": anchor,
                        "occurrences": count,
                    }
                    for anchor, count in (
                        anchor_distribution[url].most_common(
                            DEFAULT_ANCHOR_SAMPLE_SIZE
                        )
                    )
                ],
            }

            page_metrics.append(
                metrics
            )

        page_metrics.sort(
            key=lambda item: (
                item["depth"] is None,
                item["depth"] if item["depth"] is not None else 0,
                -item["pagerank"],
                item["url"],
            )
        )

        return page_metrics


# ============================================================
# SUMMARY HELPERS
# ============================================================

def summarize_internal_links(
    result: InternalLinkAnalysisResult | Mapping[str, Any],
) -> dict[str, Any]:
    """Generate an aggregate summary for reporting."""

    if isinstance(result, InternalLinkAnalysisResult):

        data = result.to_dict()

    elif isinstance(result, Mapping):

        data = dict(result)

    else:

        raise TypeError(
            "Expected InternalLinkAnalysisResult or mapping."
        )

    pages = data.get(
        "page_metrics",
        [],
    )

    depths = [
        item.get("depth")
        for item in pages
        if item.get("depth") is not None
    ]

    inbound = [
        safe_int(item.get("inbound_links"))
        for item in pages
    ]

    outbound = [
        safe_int(item.get("outbound_links"))
        for item in pages
    ]

    top_pagerank = sorted(
        pages,
        key=lambda item: safe_float(
            item.get("pagerank")
        ),
        reverse=True,
    )[:10]

    return {
        "total_pages": data.get(
            "total_pages",
            len(pages),
        ),
        "total_link_occurrences": data.get(
            "total_link_occurrences",
            0,
        ),
        "internal_link_occurrences": data.get(
            "internal_link_occurrences",
            0,
        ),
        "external_link_occurrences": data.get(
            "external_link_occurrences",
            0,
        ),
                "unknown_scope_occurrences": data.get(
            "unknown_scope_occurrences",
            data.get(
                "graph_summary",
                {},
            ).get(
                "unknown_scope_occurrences",
                0,
            ),
        ),
        "unique_internal_edges": data.get(
            "unique_internal_edges",
            0,
        ),
        "orphan_candidate_count": len(
            data.get(
                "orphan_candidates",
                [],
            )
        ),
        "unreachable_page_count": len(
            data.get(
                "unreachable_pages",
                [],
            )
        ),
        "maximum_depth": max(
            depths,
            default=None,
        ),
        "average_depth": (
            round(
                sum(depths) / len(depths),
                2,
            )
            if depths
            else None
        ),
        "average_inbound_links": (
            round(
                sum(inbound) / len(inbound),
                2,
            )
            if inbound
            else None
        ),
        "average_outbound_links": (
            round(
                sum(outbound) / len(outbound),
                2,
            )
            if outbound
            else None
        ),
        "top_pagerank_pages": [
            {
                "page_id": item.get("page_id"),
                "url": item.get("url"),
                "pagerank": item.get("pagerank"),
            }
            for item in top_pagerank
        ],
        "graph_summary": data.get(
            "graph_summary",
            {},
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

def analyze_internal_links(
    pages: Iterable[Any],
    links: Iterable[Any] | None = None,
    *,
    root_url: str | None = None,
    seed_urls: Iterable[str] | None = None,
    allowed_hosts: Iterable[str] | None = None,
) -> dict[str, Any]:
    """Analyze a website and return a JSON-compatible dictionary."""

    analyzer = InternalLinkAnalyzer(
        root_url=root_url,
        seed_urls=seed_urls,
        allowed_hosts=allowed_hosts,
    )

    return analyzer.analyze(
        pages,
        links,
    ).to_dict()


def analyze_single_page_links(
    page: Any,
    *,
    root_url: str | None = None,
) -> dict[str, Any]:
    """
    Analyze link occurrences for a single page.

    Cross-page graph metrics will be limited because only one
    page record is available.
    """

    analyzer = InternalLinkAnalyzer(
        root_url=root_url,
        seed_urls=[root_url] if root_url else None,
    )

    return analyzer.analyze(
        [page]
    ).to_dict()


# ============================================================
# PUBLIC EXPORTS
# ============================================================

__all__ = [
    "INTERNAL_LINK_SCHEMA_VERSION",
    "InternalLinkAnalyzer",
    "InternalLinkDiagnostic",
    "InternalPageMetrics",
    "InternalLinkAnalysisResult",
    "normalize_url",
    "get_hostname",
    "is_internal_url",
    "normalize_rel",
    "normalize_page_record",
    "normalize_link_record",
    "resolve_redirect",
    "summarize_internal_links",
    "analyze_internal_links",
    "analyze_single_page_links",
]
