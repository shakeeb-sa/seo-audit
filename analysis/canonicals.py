
"""
SEO Auditor - Canonical Analysis Engine.

File: analysis/canonicals.py
Module: F041

Responsibilities:
- Analyse HTML canonical declarations.
- Analyse HTTP Link headers containing rel=canonical.
- Preserve every canonical occurrence.
- Detect missing, empty, multiple and malformed canonicals.
- Resolve relative canonical URLs.
- Identify external and self-referencing canonicals.
- Evaluate canonical target HTTP status when available.
- Detect redirecting and non-indexable targets.
- Detect canonical chains and loops.
- Compare canonical destinations with sitemap and internal links.
- Preserve evidence and explain every finding.
- Generate structured, export-ready analysis records.

Architecture:
- This module performs analysis only.
- It does not fetch canonical destinations.
- It does not crawl websites.
- It does not extract HTML independently.
- It does not overwrite extracted page data.
- It does not generate Excel or HTML reports.

Dependencies:
- Python standard library only.
"""

from __future__ import annotations

import logging
import re

from dataclasses import asdict, dataclass, field
from typing import Any, Iterable, Mapping, Sequence
from urllib.parse import (
    urljoin,
    urlsplit,
    urlunsplit,
)


LOGGER = logging.getLogger(__name__)


# ============================================================
# CONSTANTS
# ============================================================

CANONICAL_SCHEMA_VERSION = "1.1"

VALID_CANONICAL_STATUSES = {
    "valid",
    "missing",
    "empty",
    "malformed",
    "multiple",
    "conflict",
    "unknown",
}

REDIRECT_STATUS_CODES = {
    300,
    301,
    302,
    303,
    307,
    308,
}

ERROR_STATUS_CODES = {
    400,
    404,
    410,
    451,
}

BLOCKED_TARGET_STATUS_CODES = {
    401,
    403,
    429,
}

TEMPORARY_TARGET_STATUS_CODES = {
    408,
    425,
}

SERVER_ERROR_RANGE = range(500, 600)

DEFAULT_HTTP_SCHEMES = {
    "http",
    "https",
}

DEFAULT_CANONICAL_REL = "canonical"


# ============================================================
# GENERAL HELPERS
# ============================================================

def normalize_text(value: Any) -> str:
    """Normalize whitespace without changing the source value."""

    if value is None:
        return ""

    return re.sub(
        r"\s+",
        " ",
        str(value),
    ).strip()


def safe_int(value: Any) -> int | None:
    """Safely convert a value into an integer."""

    if value is None or isinstance(value, bool):
        return None

    try:
        return int(value)

    except (
        TypeError,
        ValueError,
        OverflowError,
    ):
        return None


def json_safe(value: Any) -> Any:
    """Convert values into JSON-compatible structures."""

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


def unique_preserving_order(
    values: Iterable[str],
) -> list[str]:

    result = []
    seen = set()

    for value in values:

        if value not in seen:

            seen.add(value)
            result.append(value)

    return result


def get_value(
    obj: Any,
    *names: str,
    default: Any = None,
) -> Any:
    """Read a value from a dictionary or object."""

    if isinstance(obj, Mapping):

        for name in names:

            if name in obj:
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


# ============================================================
# URL NORMALIZATION
# ============================================================

def normalize_canonical_url(
    url: Any,
    *,
    base_url: str | None = None,
) -> tuple[str | None, str | None]:
    """
    Resolve and normalize a canonical URL.

    Returns:
        (normalized_url, error)

    Rules:
    - Relative URLs are resolved against the source page.
    - Only HTTP and HTTPS are accepted.
    - Fragments are removed for canonical comparison.
    - Query parameters are preserved.
    - Hostnames are lowercased.
    - Default ports are removed.
    - Paths are preserved.
    - Malformed inputs return an explanatory error.
    """

    raw = normalize_text(url)

    if not raw:
        return None, "Canonical URL is empty."

    try:

        if base_url:
            raw = urljoin(
                base_url,
                raw,
            )

        parts = urlsplit(raw)

        scheme = parts.scheme.lower()

        if scheme not in DEFAULT_HTTP_SCHEMES:

            return (
                None,
                f"Unsupported canonical URL scheme: {scheme or 'missing'}.",
            )

        if not parts.hostname:

            return (
                None,
                "Canonical URL has no valid hostname.",
            )

        if parts.username or parts.password:

            return (
                None,
                "Canonical URL contains user information.",
            )

        hostname = parts.hostname.lower()

        # Preserve IPv6 hostname brackets.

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

        normalized = urlunsplit(
            (
                scheme,
                hostname,
                path,
                parts.query,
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
            f"Malformed canonical URL: {exc}",
        )


def urls_are_equal(
    first: str | None,
    second: str | None,
) -> bool:

    if not first or not second:
        return False

    first_normalized, _ = normalize_canonical_url(
        first
    )

    second_normalized, _ = normalize_canonical_url(
        second
    )

    if not first_normalized or not second_normalized:
        return False

    return first_normalized == second_normalized


def is_external_url(
    source_url: str,
    target_url: str,
) -> bool:
    """Compare canonical source and target hostnames."""

    try:

        source = urlsplit(source_url)
        target = urlsplit(target_url)

        return (
            source.hostname or ""
        ).lower() != (
            target.hostname or ""
        ).lower()

    except ValueError:

        return False


# ============================================================
# HTTP HEADER HELPERS
# ============================================================

def get_header_values(
    headers: Any,
    header_name: str,
) -> list[str]:
    """
    Retrieve response header values.

    Supports:
    - Normal dictionaries.
    - Case-insensitive header names.
    - Repeated header values.
    - Lists of (name, value) pairs.
    - Mapping-like response headers.
    """

    if headers is None:
        return []

    target = header_name.lower()

    values = []

    if isinstance(headers, Mapping):

        for name, value in headers.items():

            if str(name).lower() != target:
                continue

            if isinstance(value, (list, tuple)):

                values.extend(
                    str(item)
                    for item in value
                    if item is not None
                )

            elif value is not None:

                values.append(
                    str(value)
                )

        return values

    if isinstance(headers, (list, tuple)):

        for item in headers:

            if not isinstance(item, (list, tuple)):
                continue

            if len(item) < 2:
                continue

            name, value = item[0], item[1]

            if str(name).lower() == target:

                if value is not None:
                    values.append(str(value))

        return values

    getter = getattr(
        headers,
        "get_all",
        None,
    )

    if callable(getter):

        try:

            result = getter(header_name)

            if result:

                return [
                    str(item)
                    for item in result
                ]

        except Exception:
            pass

    getter = getattr(
        headers,
        "get",
        None,
    )

    if callable(getter):

        try:

            result = getter(header_name)

            if result is not None:
                return [str(result)]

        except Exception:
            pass

    return []


# ============================================================
# HTTP LINK HEADER PARSING
# ============================================================

def split_http_link_header(
    value: str,
) -> list[str]:
    """
    Split a Link header into link-value entries.

    Commas inside quoted parameter values and angle-bracketed
    URLs are not treated as entry separators.
    """

    entries = []

    buffer = []

    in_angle = False
    in_quotes = False
    escaped = False

    for char in value:

        if escaped:

            buffer.append(char)
            escaped = False
            continue

        if char == "\\" and in_quotes:

            buffer.append(char)
            escaped = True
            continue

        if char == '"' and not in_angle:

            in_quotes = not in_quotes
            buffer.append(char)
            continue

        if char == "<" and not in_quotes:

            in_angle = True
            buffer.append(char)
            continue

        if char == ">" and not in_quotes:

            in_angle = False
            buffer.append(char)
            continue

        if (
            char == ","
            and not in_angle
            and not in_quotes
        ):

            entry = "".join(buffer).strip()

            if entry:
                entries.append(entry)

            buffer = []
            continue

        buffer.append(char)

    final_entry = "".join(buffer).strip()

    if final_entry:
        entries.append(final_entry)

    return entries


def parse_link_header_entry(
    entry: str,
) -> dict[str, Any] | None:
    """
    Parse an individual HTTP Link header entry.

    Example:
        <https://example.com/page/>; rel="canonical"

    Other link relations are ignored by the canonical extractor.
    """

    text = normalize_text(entry)

    match = re.match(
        r"^\s*<([^>]*)>\s*(.*)$",
        text,
    )

    if not match:
        return None

    href = match.group(1).strip()

    parameter_text = match.group(2)

    parameters = {}

    for part in re.split(
        r';(?=(?:[^"]*"[^"]*")*[^"]*$)',
        parameter_text,
    ):

        part = part.strip()

        if not part:
            continue

        name, separator, value = part.partition("=")

        if not separator:
            parameters[
                name.strip().lower()
            ] = True
            continue

        value = value.strip()

        if (
            len(value) >= 2
            and value[0] == '"'
            and value[-1] == '"'
        ):

            value = value[1:-1]

        parameters[
            name.strip().lower()
        ] = value

    return {
        "href": href,
        "parameters": parameters,
        "rel": parameters.get("rel", ""),
        "raw": text,
    }


def extract_http_canonicals(
    headers: Any,
) -> list[dict[str, Any]]:
    """Extract canonical links from HTTP Link headers."""

    values = get_header_values(
        headers,
        "Link",
    )

    declarations = []

    for header_value in values:

        for entry in split_http_link_header(
            header_value
        ):

            parsed = parse_link_header_entry(
                entry
            )

            if parsed is None:
                continue

            relations = [
                item.lower()
                for item in re.split(
                    r"\s+",
                    str(parsed["rel"]),
                )
                if item
            ]

            if DEFAULT_CANONICAL_REL not in relations:
                continue

            declarations.append(
                {
                    "href": parsed["href"],
                    "source": "http_header",
                    "rel": relations,
                    "raw": parsed["raw"],
                    "parameters": parsed["parameters"],
                }
            )

    return declarations


# ============================================================
# CANONICAL DECLARATION EXTRACTION
# ============================================================

def extract_html_canonicals(
    value: Any,
) -> list[dict[str, Any]]:
    """
    Normalize HTML canonical extraction records.

    Supports raw HTML extractor records, TechnicalPageData
    dictionaries, ordinary mappings and simple URL values.

    Preserves every canonical occurrence.
    """

    if value is None:
        return []

    if isinstance(value, str):

        return [
            {
                "href": value,
                "source": "html",
                "rel": ["canonical"],
            }
        ]

    if isinstance(value, Mapping):

        # Support TechnicalPageData canonical records.
        raw_href = value.get(
            "raw_href",
            value.get(
                "href",
                value.get(
                    "canonical_url",
                    value.get("resolved_href"),
                ),
            ),
        )

        if any(
            key in value
            for key in (
                "raw_href",
                "href",
                "canonical_url",
                "resolved_href",
            )
        ):

            rel_value = value.get(
                "rel",
                ["canonical"],
            )

            if isinstance(rel_value, str):

                rel_tokens = [
                    item.lower()
                    for item in re.split(
                        r"\s+",
                        rel_value.strip(),
                    )
                    if item
                ]

            elif isinstance(rel_value, (list, tuple, set)):

                rel_tokens = [
                    normalize_text(item).lower()
                    for item in rel_value
                    if normalize_text(item)
                ]

            else:

                rel_tokens = []

            if "canonical" not in rel_tokens:
                return []

            return [
                {
                    **dict(value),
                    "href": raw_href,
                    "source": value.get(
                        "source",
                        "html",
                    ),
                    "rel": rel_tokens,
                }
            ]

        if "canonical" in value:

            return extract_html_canonicals(
                value["canonical"]
            )

        if "canonical_declarations" in value:

            return extract_html_canonicals(
                value["canonical_declarations"]
            )

        return []

    if isinstance(value, Iterable):

        declarations = []

        for item in value:

            if isinstance(item, Mapping):

                declarations.extend(
                    extract_html_canonicals(item)
                )

            elif item is not None:

                declarations.append(
                    {
                        "href": str(item),
                        "source": "html",
                        "rel": ["canonical"],
                    }
                )

        return declarations

    return []


def collect_canonical_declarations(
    page: Any,
) -> list[dict[str, Any]]:
    """
    Collect canonical declarations from direct page fields,
    source/rendered technical extraction and HTTP headers.

    Preserve individual HTML occurrences and HTTP declarations.
    """

    if page is None:
        return []

    wrapper = page

    if (
        isinstance(page, Mapping)
        and isinstance(page.get("page"), Mapping)
    ):

        page = dict(page["page"])

        wrapper_results = wrapper.get(
            "extraction_results"
        )

        if isinstance(wrapper_results, Mapping):

            page["extraction_results"] = wrapper_results

    declarations = []

    # --------------------------------------------------------
    # DIRECT PAGE DECLARATIONS
    # --------------------------------------------------------

    html_value = get_value(
        page,
        "canonical_elements",
        "canonicals",
        "canonical_declarations",
        "canonical_url",
        default=None,
    )

    declarations.extend(
        extract_html_canonicals(
            html_value
        )
    )

    # --------------------------------------------------------
    # NESTED TECHNICAL EXTRACTION
    # --------------------------------------------------------

    extraction_results = get_value(
        page,
        "extraction_results",
        default={},
    )

    if not isinstance(extraction_results, Mapping):

        extraction_results = {}

    http_declarations_added = False

    for representation in (
        "source",
        "rendered",
    ):

        representation_results = extraction_results.get(
            representation,
            {},
        )

        if not isinstance(representation_results, Mapping):

            continue

        technical = representation_results.get(
            "technical"
        )

        if not isinstance(technical, Mapping):

            continue

        # Each representation contributes only its own
        # HTML canonical occurrences.

        html_key = (
            "source_html"
            if representation == "source"
            else "rendered_html"
        )

        html_signals = technical.get(
            html_key,
            {},
        )

        if isinstance(html_signals, Mapping):

            declarations.extend(
                extract_html_canonicals(
                    html_signals.get(
                        "canonical_declarations",
                        [],
                    )
                )
            )

        # TechnicalPageData.canonical_declarations contains
        # both HTML and HTTP declarations. Add only the HTTP
        # declarations here to avoid duplicating HTML records.

        if not http_declarations_added:

            technical_declarations = technical.get(
                "canonical_declarations",
                [],
            )

            for item in technical_declarations:

                if not isinstance(item, Mapping):
                    continue

                source = normalize_text(
                    item.get("source", "")
                ).lower()

                if source not in {
                    "http_link_header",
                    "http_header",
                }:
                    continue

                declarations.extend(
                    extract_html_canonicals(item)
                )

                http_declarations_added = True

    # --------------------------------------------------------
    # HTTP HEADER FALLBACK
    # --------------------------------------------------------

    # Use direct response observations only when the technical
    # extractor did not already supply HTTP canonical records.

    has_http_declarations = any(
        item.get("source") in {
            "http_link_header",
            "http_header",
        }
        for item in declarations
    )

    if not has_http_declarations:

        headers = get_value(
            page,
            "response_headers",
            "headers",
            default=None,
        )

        if headers is None:

            http_observations = get_value(
                page,
                "http_observations",
                default={},
            )

            headers = get_value(
                http_observations,
                "headers",
                default={},
            )

        declarations.extend(
            extract_http_canonicals(
                headers
            )
        )

    return declarations


# ============================================================
# DATA MODELS
# ============================================================

@dataclass(slots=True)
class CanonicalDeclaration:
    """One canonical declaration occurrence."""

    occurrence: int

    source: str

    raw_href: str

    resolved_url: str | None

    is_valid: bool

    error: str | None = None

    is_external: bool = False

    is_self_referencing: bool = False

    rel: list[str] = field(
        default_factory=list
    )

    raw_attributes: dict[str, Any] = field(
        default_factory=dict
    )

    def to_dict(self) -> dict[str, Any]:
        return json_safe(
            asdict(self)
        )


@dataclass(slots=True)
class CanonicalTargetEvidence:
    """Information observed about a canonical destination."""

    target_url: str

    target_found: bool

    target_status_code: int | None = None

    target_final_url: str | None = None

    target_indexability: str | None = None

    target_is_redirect: bool | None = None

    target_is_blocked: bool | None = None

    target_canonical_url: str | None = None

    target_reachable: bool | None = None

    target_in_sitemap: bool | None = None

    target_linked_internally: bool | None = None

    findings: list[str] = field(
        default_factory=list
    )

    def to_dict(self) -> dict[str, Any]:
        return json_safe(
            asdict(self)
        )


@dataclass(slots=True)
class CanonicalResult:
    """Complete canonical analysis for one source page."""

    page_id: str | None

    source_url: str | None

    canonical_status: str

    canonical_count: int

    canonical_url: str | None

    has_canonical: bool

    is_self_referencing: bool | None

    is_external: bool | None

    target_status_code: int | None

    target_indexability: str | None

    target_reachable: bool | None

    findings: list[str]

    conflicts: list[str]

    declarations: list[dict[str, Any]]

    target_evidence: list[dict[str, Any]]

    warnings: list[str]

    schema_version: str = CANONICAL_SCHEMA_VERSION

    def to_dict(self) -> dict[str, Any]:
        return json_safe(
            asdict(self)
        )


@dataclass(slots=True)
class CanonicalSummary:
    """Aggregated canonical analysis statistics."""

    total_pages: int

    pages_with_canonical: int

    pages_without_canonical: int

    pages_with_unknown_canonical_evidence: int

    pages_with_multiple_canonicals: int

    pages_with_empty_canonical: int

    pages_with_malformed_canonical: int

    pages_with_external_canonical: int

    pages_with_self_referencing_canonical: int

    pages_with_redirecting_targets: int

    pages_with_error_targets: int

    pages_with_blocked_targets: int

    pages_with_non_indexable_targets: int

    pages_with_canonical_conflicts: int

    pages_with_canonical_loops: int

    pages_with_unknown_targets: int

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


# ============================================================
# CANONICAL ANALYZER
# ============================================================

class CanonicalAnalyzer:
    """
    Analyse canonical declarations and their destinations.

    No network requests are performed.

    Expected page fields:
        page_id
        url
        requested_url
        normalized_url
        final_url
        status_code
        response_headers
        canonical_elements
        canonical_url
        indexability_status
        is_indexable
        is_blocked

    Optional comparison data:
        sitemap_urls
        internal_links
        target_pages
        pages_by_url
    """

    def __init__(
        self,
        *,
        compare_sitemap: bool = True,
        compare_internal_links: bool = True,
    ) -> None:

        self.compare_sitemap = bool(
            compare_sitemap
        )

        self.compare_internal_links = bool(
            compare_internal_links
        )

    # --------------------------------------------------------
    # MAIN ANALYSIS
    # --------------------------------------------------------

    def analyze(
        self,
        page: Mapping[str, Any] | Any,
        *,
        target_pages: Mapping[str, Any] | None = None,
        sitemap_urls: Iterable[str] | None = None,
        internal_links: Iterable[Any] | None = None,
    ) -> CanonicalResult:
        """
        Analyse canonical signals for one page.

        target_pages:
            Mapping of crawled URLs to their page records.

        sitemap_urls:
            URLs observed in the sitemap.

        internal_links:
            Internal link destinations observed for this page.

        Missing target data is reported as unknown, not broken.
        """

        if page is None:

            return self._unknown_result(
                page_id=None,
                source_url=None,
                reason="No page data was supplied.",
            )

        # ----------------------------------------------------
        # UNWRAP PAGEDATARESULT
        # ----------------------------------------------------

        if (
            isinstance(page, Mapping)
            and isinstance(page.get("page"), Mapping)
        ):

            wrapper = page

            page = dict(
                wrapper["page"]
            )

            wrapper_extraction_results = wrapper.get(
                "extraction_results"
            )

            if isinstance(
                wrapper_extraction_results,
                Mapping,
            ):

                page["extraction_results"] = (
                    wrapper_extraction_results
                )

        page_id = get_value(
            page,
            "page_id",
            "id",
        )

        source_url = get_value(
            page,
            "final_url",
            "requested_url",
            "normalized_url",
            "url",
        )

        source_url = (
            str(source_url)
            if source_url is not None
            else None
        )

        if not source_url:

            return self._unknown_result(
                page_id=(
                    str(page_id)
                    if page_id is not None
                    else None
                ),
                source_url=None,
                reason="Source page URL is unavailable.",
            )

        source_normalized, source_error = (
            normalize_canonical_url(
                source_url
            )
        )

        if source_error:

            return self._unknown_result(
                page_id=(
                    str(page_id)
                    if page_id is not None
                    else None
                ),
                source_url=source_url,
                reason=source_error,
            )

        # ----------------------------------------------------
        # CANONICAL OBSERVATION AVAILABILITY
        # ----------------------------------------------------

        html_observed = (
            get_value(
                page,
                "source_html_available",
                default=False,
            ) is True
            or
            get_value(
                page,
                "rendered_dom_available",
                default=False,
            ) is True
        )

        extraction_results = get_value(
            page,
            "extraction_results",
            default={},
        )

        if isinstance(extraction_results, Mapping):

            for representation in (
                "source",
                "rendered",
            ):

                representation_results = (
                    extraction_results.get(
                        representation,
                        {},
                    )
                )

                if not isinstance(
                    representation_results,
                    Mapping,
                ):
                    continue

                technical = representation_results.get(
                    "technical",
                    {},
                )

                if not isinstance(technical, Mapping):
                    continue

                html_key = (
                    "source_html"
                    if representation == "source"
                    else "rendered_html"
                )

                html_signals = technical.get(
                    html_key,
                    {},
                )

                if (
                    isinstance(html_signals, Mapping)
                    and html_signals.get("html_available") is True
                ):

                    html_observed = True

        # ----------------------------------------------------
        # COLLECT CANONICAL DECLARATIONS
        # ----------------------------------------------------

        raw_declarations = collect_canonical_declarations(
            page
        )

        # ----------------------------------------------------
        # INITIALIZE ANALYSIS RESULTS
        # ----------------------------------------------------

        declarations = []

        findings = []

        conflicts = []

        warnings = []

        empty_count = 0

        malformed_count = 0

        # ----------------------------------------------------
        # NORMALIZE CANONICAL DECLARATIONS
        # ----------------------------------------------------

        for index, raw in enumerate(
            raw_declarations,
            start=1,
        ):

            raw_href = raw.get(
                "raw_href",
                raw.get(
                    "href",
                    raw.get(
                        "canonical_url",
                        raw.get(
                            "resolved_href",
                            "",
                        ),
                    ),
                ),
            )

            raw_href = (
                str(raw_href)
                if raw_href is not None
                else ""
            )

            normalized, error = (
                normalize_canonical_url(
                    raw_href,
                    base_url=source_url,
                )
            )

            is_valid = normalized is not None

            if not raw_href.strip():
                empty_count += 1

            elif not is_valid:
                malformed_count += 1

            external = (
                is_valid
                and is_external_url(
                    source_normalized,
                    normalized,
                )
            )

            self_referencing = (
                is_valid
                and urls_are_equal(
                    source_normalized,
                    normalized,
                )
            )

            rel = raw.get(
                "rel",
                ["canonical"],
            )

            if isinstance(rel, str):

                rel = [
                    item.lower()
                    for item in rel.split()
                ]

            elif isinstance(rel, Iterable):

                rel = [
                    normalize_text(item).lower()
                    for item in rel
                    if normalize_text(item)
                ]

            else:

                rel = []

            declarations.append(
                CanonicalDeclaration(
                    occurrence=index,
                    source=str(
                        raw.get(
                            "source",
                            "unknown",
                        )
                    ),
                    raw_href=raw_href,
                    resolved_url=normalized,
                    is_valid=is_valid,
                    error=error,
                    is_external=bool(external),
                    is_self_referencing=bool(
                        self_referencing
                    ),
                    rel=list(rel),
                    raw_attributes={
                        key: value
                        for key, value in raw.items()
                        if key not in {
                            "href",
                            "canonical_url",
                            "source",
                            "rel",
                        }
                    },
                )
            )

        # ----------------------------------------------------
        # MISSING OR UNVERIFIED CANONICAL
        # ----------------------------------------------------

        if not declarations:

            if html_observed:

                canonical_status = "missing"

                findings.append(
                    "No canonical declaration was found "
                    "in the inspected HTML."
                )

            else:

                canonical_status = "unknown"

                warnings.append(
                    "Canonical status could not be verified "
                    "because source HTML and rendered DOM "
                    "were not confirmed available."
                )

                findings.append(
                    "No canonical declaration was observed, "
                    "but extraction evidence is unavailable. "
                    "This is not a confirmed missing canonical."
                )

        else:

            canonical_status = "valid"

        # ----------------------------------------------------
        # EMPTY AND MALFORMED CANONICALS
        # ----------------------------------------------------

        if empty_count:

            findings.append(
                f"{empty_count} empty canonical declaration(s) found."
            )

        if malformed_count:

            findings.append(
                f"{malformed_count} malformed canonical declaration(s) found."
            )

        # ----------------------------------------------------
        # MULTIPLE DECLARATIONS
        # ----------------------------------------------------

        if len(declarations) > 1:

            findings.append(
                f"{len(declarations)} canonical declarations were found."
            )

            conflicts.append(
                "Multiple canonical declarations exist. "
                "Search engines may select a different canonical."
            )

        # ----------------------------------------------------
        # VALID DESTINATIONS
        # ----------------------------------------------------

        valid_urls = [
            item.resolved_url
            for item in declarations
            if item.is_valid
            and item.resolved_url
        ]

        unique_urls = unique_preserving_order(
            valid_urls
        )

        if len(unique_urls) > 1:

            conflicts.append(
                "Different canonical destinations were declared."
            )

        if len(unique_urls) == 1 and len(declarations) > 1:

            findings.append(
                "Multiple declarations resolve to the same canonical destination."
            )

        # ----------------------------------------------------
        # CANONICAL CLASSIFICATION
        # ----------------------------------------------------

        if not declarations:

            canonical_status = (
                "missing"
                if html_observed
                else "unknown"
            )

        elif empty_count and len(declarations) == empty_count:

            canonical_status = "empty"

        elif malformed_count and not valid_urls:

            canonical_status = "malformed"

        elif len(unique_urls) > 1:

            canonical_status = "conflict"

        elif (
            empty_count
            or malformed_count
        ):

            canonical_status = "conflict"

            conflicts.append(
                "Valid and invalid canonical declarations coexist."
            )

        elif len(declarations) > 1:

            canonical_status = "multiple"

        else:

            canonical_status = "valid"

        # ----------------------------------------------------
        # SELF-REFERENCE AND EXTERNAL TARGETS
        # ----------------------------------------------------

        self_referencing_values = [
            item.is_self_referencing
            for item in declarations
            if item.is_valid
        ]

        external_values = [
            item.is_external
            for item in declarations
            if item.is_valid
        ]

        is_self_referencing = (
            all(self_referencing_values)
            if self_referencing_values
            else None
        )

        is_external = (
            any(external_values)
            if external_values
            else None
        )

        if is_external:

            findings.append(
                "At least one canonical points to an external hostname."
            )

        if is_self_referencing:

            findings.append(
                "The canonical destination references the source page."
            )

        # ----------------------------------------------------
        # SITEMAP AND INTERNAL LINKS
        # ----------------------------------------------------

        sitemap_available = (
            sitemap_urls is not None
        )

        if sitemap_urls is None:

            page_sitemap_urls = get_value(
                page,
                "sitemap_urls",
                default=None,
            )

            if page_sitemap_urls is not None:

                sitemap_urls = page_sitemap_urls

                sitemap_available = True

        sitemap_set = self._normalize_url_set(
            sitemap_urls or []
        )

        internal_links_available = (
            internal_links is not None
        )

        if internal_links is None:

            page_internal_links = get_value(
                page,
                "internal_links",
                default=None,
            )

            if page_internal_links is not None:

                internal_links = page_internal_links

                internal_links_available = True

        internal_link_set = (
            self._extract_internal_link_set(
                internal_links or []
            )
        )

        # ----------------------------------------------------
        # TARGET PAGE LOOKUP
        # ----------------------------------------------------

        if target_pages is None:

            target_pages = get_value(
                page,
                "target_pages",
                "pages_by_url",
                default={},
            )

        target_index = self._build_target_index(
            target_pages or {}
        )

        target_evidence = []

        for canonical_url in unique_urls:

            target_page = target_index.get(
                canonical_url
            )

            target_result = self._evaluate_target(
                canonical_url,
                target_page=target_page,
                target_index=target_index,
                sitemap_set=sitemap_set,
                internal_link_set=internal_link_set,
                sitemap_available=sitemap_available,
                internal_links_available=internal_links_available,
            )

            target_evidence.append(
                target_result
            )

            findings.extend(
                target_result.findings
            )

        # ----------------------------------------------------
        # CROSS-SIGNAL CONFLICTS
        # ----------------------------------------------------

        source_indexability = normalize_text(
            get_value(
                page,
                "indexability_status",
                "indexability",
                default="",
            )
        ).lower()

        source_is_indexable = get_value(
            page,
            "is_indexable",
            default=None,
        )

        if (
            unique_urls
            and source_indexability == "non_indexable"
        ):

            conflicts.append(
                "The source page is classified as non-indexable "
                "but declares a canonical destination."
            )

        elif source_is_indexable is False and unique_urls:

            conflicts.append(
                "The source page has a restrictive indexability "
                "signal and also declares a canonical."
            )

        if len(target_evidence) > 1:

            target_statuses = {
                item.target_status_code
                for item in target_evidence
                if item.target_status_code is not None
            }

            if len(target_statuses) > 1:

                conflicts.append(
                    "Multiple canonical declarations lead to "
                    "destinations with different HTTP statuses."
                )

        # ----------------------------------------------------
        # FINAL SUMMARY FIELDS
        # ----------------------------------------------------

        primary_target = (
            target_evidence[0]
            if len(target_evidence) == 1
            else None
        )

        canonical_url = (
            unique_urls[0]
            if len(unique_urls) == 1
            else None
        )

        # Preserve multiple declarations even if one target
        # is selected as the only distinct destination.

        if canonical_status in {
            "empty",
            "malformed",
            "conflict",
        }:

            warnings.append(
                "Canonical declarations require manual review."
            )

        if (
            declarations
            and not valid_urls
        ):

            warnings.append(
                "No usable canonical destination is available."
            )

        return CanonicalResult(
            page_id=(
                str(page_id)
                if page_id is not None
                else None
            ),
            source_url=source_url,
            canonical_status=canonical_status,
            canonical_count=len(declarations),
            canonical_url=canonical_url,
            has_canonical=bool(declarations),
            is_self_referencing=is_self_referencing,
            is_external=is_external,
            target_status_code=(
                primary_target.target_status_code
                if primary_target
                else None
            ),
            target_indexability=(
                primary_target.target_indexability
                if primary_target
                else None
            ),
            target_reachable=(
                primary_target.target_reachable
                if primary_target
                else None
            ),
            findings=unique_preserving_order(
                findings
            ),
            conflicts=unique_preserving_order(
                conflicts
            ),
            declarations=[
                item.to_dict()
                for item in declarations
            ],
            target_evidence=[
                item.to_dict()
                for item in target_evidence
            ],
            warnings=unique_preserving_order(
                warnings
            ),
        )

    # --------------------------------------------------------
    # TARGET URL INDEX
    # --------------------------------------------------------

    @staticmethod
    def _build_target_index(
        target_pages: Mapping[str, Any] | Iterable[Any],
    ) -> dict[str, Any]:
        """
        Build a normalized URL-to-page-record index.

        Supports:
        - {url: page_record}
        - [page_record, page_record]
        - PageDataResult dictionaries
        """

        result = {}

        def unwrap_page(page):

            if (
                isinstance(page, Mapping)
                and isinstance(page.get("page"), Mapping)
            ):

                wrapper = page

                page = dict(
                    wrapper["page"]
                )

                wrapper_results = wrapper.get(
                    "extraction_results"
                )

                if isinstance(wrapper_results, Mapping):

                    page["extraction_results"] = (
                        wrapper_results
                    )

            return page

        if isinstance(target_pages, Mapping):

            for key, original_page in target_pages.items():

                page = unwrap_page(
                    original_page
                )

                candidate = get_value(
                    page,
                    "final_url",
                    "requested_url",
                    "normalized_url",
                    "url",
                    default=key,
                )

                normalized, error = (
                    normalize_canonical_url(
                        candidate
                    )
                )

                if normalized and not error:

                    result[normalized] = page

            return result

        if isinstance(target_pages, Iterable):

            for original_page in target_pages:

                page = unwrap_page(
                    original_page
                )

                candidate = get_value(
                    page,
                    "final_url",
                    "requested_url",
                    "normalized_url",
                    "url",
                )

                normalized, error = (
                    normalize_canonical_url(
                        candidate
                    )
                )

                if normalized and not error:

                    result[normalized] = page

        return result

    # --------------------------------------------------------
    # TARGET ANALYSIS
    # --------------------------------------------------------

    def _evaluate_target(
        self,
        target_url: str,
        *,
        target_page: Any,
        target_index: Mapping[str, Any],
        sitemap_set: set[str],
        internal_link_set: set[str],
        sitemap_available: bool = False,
        internal_links_available: bool = False,
    ) -> CanonicalTargetEvidence:
        """
        Evaluate a canonical destination using existing crawl data.

        No network requests are made.
        """

        findings = []

        # Support PageDataResult-wrapped target records.
        if (
            isinstance(target_page, Mapping)
            and isinstance(target_page.get("page"), Mapping)
        ):

            wrapper = target_page

            target_page = dict(
                wrapper["page"]
            )

            wrapper_results = wrapper.get(
                "extraction_results"
            )

            if isinstance(wrapper_results, Mapping):

                target_page["extraction_results"] = (
                    wrapper_results
                )
        target_found = (
            target_page is not None
        )

        status_code = None

        final_url = None

        indexability = None

        is_redirect = None

        is_blocked = None

        reachable = None

        target_canonical = None

        if target_found:

            target_http = get_value(
                target_page,
                "http_observations",
                default={},
            )

            if not isinstance(target_http, Mapping):

                target_http = {}

            status_code = safe_int(
                get_value(
                    target_page,
                    "status_code",
                    "http_status",
                    "response_status",
                    default=get_value(
                        target_http,
                        "status_code",
                    ),
                )
            )

            final_url = get_value(
                target_page,
                "final_url",
                "redirect_final_url",
            )

            indexability = get_value(
                target_page,
                "indexability_status",
                "indexability",
            )

            is_blocked = get_value(
                target_page,
                "is_blocked",
                default=None,
            )

            is_redirect = (
                status_code in REDIRECT_STATUS_CODES
                if status_code is not None
                else None
            )

            if status_code is not None:

                if status_code in range(200, 300):

                    reachable = True

                elif status_code in REDIRECT_STATUS_CODES:

                    reachable = None

                elif status_code in BLOCKED_TARGET_STATUS_CODES:

                    reachable = None

                    is_blocked = True

                elif status_code in TEMPORARY_TARGET_STATUS_CODES:

                    reachable = None

                elif status_code in {
                    404,
                    410,
                }:

                    reachable = False

                elif status_code in SERVER_ERROR_RANGE:

                    reachable = None

                else:

                    reachable = None

            target_canonicals = (
                collect_canonical_declarations(
                    target_page
                )
            )

            valid_target_canonicals = []

            for item in target_canonicals:

                normalized, error = (
                    normalize_canonical_url(
                        item.get("href"),
                        base_url=str(
                            final_url or target_url
                        ),
                    )
                )

                if normalized and not error:

                    valid_target_canonicals.append(
                        normalized
                    )

            unique_target_canonicals = (
                unique_preserving_order(
                    valid_target_canonicals
                )
            )

            if len(unique_target_canonicals) == 1:

                target_canonical = (
                    unique_target_canonicals[0]
                )

            elif len(unique_target_canonicals) > 1:

                findings.append(
                    "Canonical target contains multiple distinct "
                    "canonical destinations."
                )

            # -----------------------------------------------
            # TARGET HTTP STATUS
            # -----------------------------------------------

            if status_code in REDIRECT_STATUS_CODES:

                findings.append(
                    f"Canonical target returns redirect status HTTP {status_code}."
                )

                if final_url:

                    findings.append(
                        f"Canonical target redirects to {final_url}."
                    )

                else:

                    findings.append(
                        "The redirect destination was not observed."
                    )

            elif status_code in BLOCKED_TARGET_STATUS_CODES:

                findings.append(
                    f"Canonical target access is restricted "
                    f"or rate-limited (HTTP {status_code}). "
                    "Its actual availability and indexability "
                    "cannot be confirmed."
                )

            elif status_code in {
                404,
                410,
            }:

                findings.append(
                    f"Canonical target returns HTTP {status_code}. "
                    "The destination is not available at the "
                    "observed URL."
                )

            elif status_code in TEMPORARY_TARGET_STATUS_CODES:

                findings.append(
                    f"Canonical target returned temporary "
                    f"HTTP status {status_code}. "
                    "Reachability remains unverified."
                )

            elif status_code in SERVER_ERROR_RANGE:

                findings.append(
                    f"Canonical target returned server error "
                    f"HTTP {status_code}. "
                    "A permanent destination failure cannot "
                    "be established."
                )

            elif status_code in ERROR_STATUS_CODES:

                findings.append(
                    f"Canonical target returned HTTP {status_code}. "
                    "The destination requires further verification."
                )

            elif status_code is None:

                findings.append(
                    "Canonical target was found in crawl data, "
                    "but its HTTP status is unavailable."
                )

            # -----------------------------------------------
            # TARGET INDEXABILITY
            # -----------------------------------------------

            if indexability:

                indexability = str(
                    indexability
                ).lower()

                if indexability in {
                    "non_indexable",
                    "blocked",
                }:

                    findings.append(
                        "Canonical destination is classified as "
                        f"{indexability}."
                    )

            elif is_blocked is True:

                findings.append(
                    "Canonical destination is blocked."
                )

            # -----------------------------------------------
            # TARGET REDIRECT FINAL URL
            # -----------------------------------------------

            if final_url:

                normalized_final, _ = (
                    normalize_canonical_url(
                        final_url
                    )
                )

                if (
                    normalized_final
                    and normalized_final != target_url
                ):

                    findings.append(
                        "Canonical destination resolves to a different final URL."
                    )

            # -----------------------------------------------
            # TARGET CANONICAL
            # -----------------------------------------------

            if target_canonical:

                if target_canonical != target_url:

                    findings.append(
                        "Canonical destination declares a different "
                        "canonical URL, creating a potential canonical chain."
                    )

        else:

            findings.append(
                "Canonical destination was not found in the "
                "available crawl dataset. Reachability is unknown."
            )

        # ----------------------------------------------------
        # SITEMAP COMPARISON
        # ----------------------------------------------------

        target_in_sitemap = (
            target_url in sitemap_set
            if sitemap_available
            else None
        )

        if target_in_sitemap is False:

            findings.append(
                "Canonical destination was not found in the "
                "available sitemap URL dataset."
            )

        # ----------------------------------------------------
        # INTERNAL LINK COMPARISON
        # ----------------------------------------------------

        target_linked = (
            target_url in internal_link_set
            if internal_links_available
            else None
        )

        if target_linked is False:

            findings.append(
                "Canonical destination was not found in the "
                "available internal-link destinations."
            )

        return CanonicalTargetEvidence(
            target_url=target_url,
            target_found=target_found,
            target_status_code=status_code,
            target_final_url=(
                str(final_url)
                if final_url is not None
                else None
            ),
            target_indexability=(
                str(indexability)
                if indexability is not None
                else None
            ),
            target_is_redirect=is_redirect,
            target_is_blocked=is_blocked,
            target_canonical_url=target_canonical,
            target_reachable=reachable,
            target_in_sitemap=target_in_sitemap,
            target_linked_internally=target_linked,
            findings=findings,
        )

    # --------------------------------------------------------
    # CHAIN AND LOOP ANALYSIS
    # --------------------------------------------------------

    @staticmethod
    def detect_canonical_chain(
        start_url: str,
        pages_by_url: Mapping[str, Any],
        *,
        max_depth: int = 100,
    ) -> dict[str, Any]:
        """
        Follow canonical relationships through available pages.

        Example:

            A -> B -> C

        This is a canonical chain.

        Example:

            A -> B -> A

        This is a canonical loop.

        The method never fetches pages.
        """

        if max_depth < 1:

            return {
                "start_url": start_url,
                "chain": [],
                "is_chain": False,
                "is_loop": False,
                "status": "invalid_max_depth",
                "reason": "Maximum depth must be at least one.",
            }

        index = CanonicalAnalyzer._build_target_index(
            pages_by_url
        )

        normalized_start, error = (
            normalize_canonical_url(
                start_url
            )
        )

        if error or not normalized_start:

            return {
                "start_url": start_url,
                "chain": [],
                "is_chain": False,
                "is_loop": False,
                "status": "invalid_start_url",
                "reason": error,
            }

        chain = []

        visited = set()

        current = normalized_start

        is_loop = False

        terminal_reason = "No further canonical relationship found."

        for _ in range(max_depth):

            if current in visited:

                is_loop = True

                terminal_reason = (
                    "Canonical loop detected."
                )

                break

            visited.add(current)

            chain.append(current)

            page = index.get(
                current
            )

            if page is None:

                terminal_reason = (
                    "Canonical destination is not present "
                    "in the available crawl dataset."
                )

                break

            declarations = (
                collect_canonical_declarations(
                    page
                )
            )

            valid_targets = []

            for item in declarations:

                normalized, target_error = (
                    normalize_canonical_url(
                        item.get("href"),
                        base_url=current,
                    )
                )

                if normalized and not target_error:

                    valid_targets.append(
                        normalized
                    )

            distinct_targets = (
                unique_preserving_order(
                    valid_targets
                )
            )

            if not distinct_targets:

                terminal_reason = (
                    "No valid canonical destination found."
                )

                break

            if len(distinct_targets) > 1:

                terminal_reason = (
                    "Multiple distinct canonical destinations "
                    "prevent a deterministic chain."
                )

                break

            next_url = distinct_targets[0]

            if next_url == current:

                terminal_reason = (
                    "Chain ends at a self-referencing canonical."
                )

                break

            current = next_url

        else:

            terminal_reason = (
                "Maximum canonical chain depth reached."
            )

        return {
            "start_url": normalized_start,
            "chain": chain,
            "is_chain": len(chain) > 1,
            "is_loop": is_loop,
            "terminal_url": current,
            "status": (
                "loop"
                if is_loop
                else "chain"
                if len(chain) > 1
                else "single"
            ),
            "reason": terminal_reason,
        }

    # --------------------------------------------------------
    # SITEMAP NORMALIZATION
    # --------------------------------------------------------

    @staticmethod
    def _normalize_url_set(
        urls: Iterable[Any],
    ) -> set[str]:

        result = set()

        for item in urls:

            value = (
                item
                if isinstance(item, str)
                else get_value(
                    item,
                    "url",
                    "loc",
                    "href",
                )
            )

            if not value:
                continue

            normalized, error = (
                normalize_canonical_url(
                    value
                )
            )

            if normalized and not error:

                result.add(
                    normalized
                )

        return result

    # --------------------------------------------------------
    # INTERNAL LINK NORMALIZATION
    # --------------------------------------------------------

    @staticmethod
    def _extract_internal_link_set(
        links: Iterable[Any],
    ) -> set[str]:

        result = set()

        for item in links:

            if isinstance(item, str):

                value = item

            else:

                value = get_value(
                    item,
                    "destination_url",
                    "target_url",
                    "href",
                    "url",
                )

            if not value:
                continue

            normalized, error = (
                normalize_canonical_url(
                    value
                )
            )

            if normalized and not error:

                result.add(
                    normalized
                )

        return result

    # --------------------------------------------------------
    # UNKNOWN RESULT
    # --------------------------------------------------------

    @staticmethod
    def _unknown_result(
        *,
        page_id: str | None,
        source_url: str | None,
        reason: str,
    ) -> CanonicalResult:

        return CanonicalResult(
            page_id=page_id,
            source_url=source_url,
            canonical_status="unknown",
            canonical_count=0,
            canonical_url=None,
            has_canonical=False,
            is_self_referencing=None,
            is_external=None,
            target_status_code=None,
            target_indexability=None,
            target_reachable=None,
            findings=[reason],
            conflicts=[],
            declarations=[],
            target_evidence=[],
            warnings=[reason],
        )

    # --------------------------------------------------------
    # BATCH ANALYSIS
    # --------------------------------------------------------

    def analyze_many(
        self,
        pages: Iterable[
            Mapping[str, Any] | Any
        ],
        *,
        sitemap_urls: Iterable[str] | None = None,
        internal_links_by_page: Mapping[str, Any] | None = None,
    ) -> list[CanonicalResult]:
        """
        Analyse multiple pages.

        All supplied page records are indexed as potential
        canonical destinations.

        Sitemap and internal-link evidence can be supplied
        separately.
        """

        page_list = list(pages)

        target_index = self._build_target_index(
            page_list
        )

        results = []

        internal_links_by_page = (
            internal_links_by_page or {}
        )

        for page in page_list:

            page_id = get_value(
                page,
                "page_id",
                "id",
            )

            url = get_value(
                page,
                "final_url",
                "requested_url",
                "normalized_url",
                "url",
            )

            page_links = (
                internal_links_by_page.get(
                    str(page_id),
                    internal_links_by_page.get(
                        str(url),
                        None,
                    ),
                )
            )

            try:

                result = self.analyze(
                    page,
                    target_pages=target_index,
                    sitemap_urls=sitemap_urls,
                    internal_links=page_links,
                )

                results.append(
                    result
                )

            except Exception as exc:

                LOGGER.exception(
                    "Canonical analysis failed for %s",
                    url,
                )

                results.append(
                    self._unknown_result(
                        page_id=(
                            str(page_id)
                            if page_id is not None
                            else None
                        ),
                        source_url=(
                            str(url)
                            if url is not None
                            else None
                        ),
                        reason=(
                            "Canonical analysis failed: "
                            f"{type(exc).__name__}: {exc}"
                        ),
                    )
                )

        return results


def detect_canonical_chain(
    start_url: str,
    pages_by_url: Mapping[str, Any],
    *,
    max_depth: int = 100,
) -> dict[str, Any]:
    """
    Public wrapper for canonical chain and loop detection.
    """

    return CanonicalAnalyzer.detect_canonical_chain(
        start_url,
        pages_by_url,
        max_depth=max_depth,
    )

# ============================================================
# SUMMARY AGGREGATION
# ============================================================

def summarize_canonicals(
    results: Iterable[
        CanonicalResult | Mapping[str, Any]
    ],
) -> CanonicalSummary:
    """Aggregate canonical analysis results."""

    counts = {
        "total_pages": 0,
        "pages_with_canonical": 0,
        "pages_without_canonical": 0,
        "pages_with_unknown_canonical_evidence": 0,
        "pages_with_multiple_canonicals": 0,
        "pages_with_empty_canonical": 0,
        "pages_with_malformed_canonical": 0,
        "pages_with_external_canonical": 0,
        "pages_with_self_referencing_canonical": 0,
        "pages_with_redirecting_targets": 0,
        "pages_with_error_targets": 0,
        "pages_with_blocked_targets": 0,
        "pages_with_non_indexable_targets": 0,
        "pages_with_canonical_conflicts": 0,
        "pages_with_canonical_loops": 0,
        "pages_with_unknown_targets": 0,
    }

    for item in results:

        if isinstance(item, CanonicalResult):

            data = item.to_dict()

        elif isinstance(item, Mapping):

            data = dict(item)

        else:

            continue

        counts["total_pages"] += 1

        canonical_count = safe_int(
            data.get(
                "canonical_count",
                0,
            )
        ) or 0

        canonical_status = normalize_text(
            data.get(
                "canonical_status",
                "unknown",
            )
        ).lower()

        if canonical_count > 0:

            counts["pages_with_canonical"] += 1

        elif canonical_status == "missing":

            counts["pages_without_canonical"] += 1

        elif canonical_status == "unknown":

            counts[
                "pages_with_unknown_canonical_evidence"
            ] += 1

        declarations = data.get(
            "declarations",
            [],
        )

        statuses = {
            "empty": False,
            "malformed": False,
        }

        for declaration in declarations:

            if not isinstance(declaration, Mapping):
                continue

            if not normalize_text(
                declaration.get("raw_href")
            ):

                statuses["empty"] = True

            if not declaration.get("is_valid", False):

                statuses["malformed"] = True

        if canonical_count > 1:

            counts[
                "pages_with_multiple_canonicals"
            ] += 1

        if statuses["empty"]:

            counts[
                "pages_with_empty_canonical"
            ] += 1

        if statuses["malformed"]:

            counts[
                "pages_with_malformed_canonical"
            ] += 1

        if data.get("is_external") is True:

            counts[
                "pages_with_external_canonical"
            ] += 1

        if data.get("is_self_referencing") is True:

            counts[
                "pages_with_self_referencing_canonical"
            ] += 1

        if data.get("conflicts"):

            counts[
                "pages_with_canonical_conflicts"
            ] += 1

        targets = data.get(
            "target_evidence",
            [],
        )

        for target in targets:

            if not isinstance(target, Mapping):
                continue

            if target.get("target_is_redirect") is True:

                counts[
                    "pages_with_redirecting_targets"
                ] += 1

            target_status_code = safe_int(
                target.get("target_status_code")
            )

            if (
                target_status_code in ERROR_STATUS_CODES
                or (
                    target_status_code is not None
                    and target_status_code in SERVER_ERROR_RANGE
                )
            ):

                counts[
                    "pages_with_error_targets"
                ] += 1

            if target.get("target_is_blocked") is True:

                counts[
                    "pages_with_blocked_targets"
                ] += 1

            if target.get("target_indexability") == "non_indexable":

                counts[
                    "pages_with_non_indexable_targets"
                ] += 1

            if target.get("target_found") is False:

                counts[
                    "pages_with_unknown_targets"
                ] += 1

    return CanonicalSummary(
        **counts
    )


# ============================================================
# CONVENIENCE FUNCTIONS
# ============================================================

def analyze_canonicals(
    page: Mapping[str, Any] | Any,
    *,
    target_pages: Mapping[str, Any] | None = None,
    sitemap_urls: Iterable[str] | None = None,
    internal_links: Iterable[Any] | None = None,
) -> dict[str, Any]:
    """Analyse one page and return a dictionary."""

    analyzer = CanonicalAnalyzer()

    return analyzer.analyze(
        page,
        target_pages=target_pages,
        sitemap_urls=sitemap_urls,
        internal_links=internal_links,
    ).to_dict()


def analyze_canonical_pages(
    pages: Iterable[
        Mapping[str, Any] | Any
    ],
    *,
    sitemap_urls: Iterable[str] | None = None,
) -> list[dict[str, Any]]:
    """Analyse multiple pages and return dictionaries."""

    analyzer = CanonicalAnalyzer()

    return [
        result.to_dict()
        for result in analyzer.analyze_many(
            pages,
            sitemap_urls=sitemap_urls,
        )
    ]


def get_canonical_status(
    page: Mapping[str, Any] | Any,
) -> str:

    result = analyze_canonicals(
        page
    )

    return result[
        "canonical_status"
    ]


# ============================================================
# PUBLIC EXPORTS
# ============================================================

__all__ = [
    "CanonicalAnalyzer",
    "CanonicalDeclaration",
    "CanonicalTargetEvidence",
    "CanonicalResult",
    "CanonicalSummary",
    "normalize_canonical_url",
    "urls_are_equal",
    "is_external_url",
    "get_header_values",
    "split_http_link_header",
    "parse_link_header_entry",
    "extract_http_canonicals",
    "extract_html_canonicals",
    "collect_canonical_declarations",
    "detect_canonical_chain",
    "analyze_canonicals",
    "analyze_canonical_pages",
    "get_canonical_status",
    "summarize_canonicals",
    "CANONICAL_SCHEMA_VERSION",
    "VALID_CANONICAL_STATUSES",
]
