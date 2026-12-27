
"""
SEO Auditor - Pagination Extraction and Relationship Analysis

File: extraction/pagination.py
Module: F035

Responsibilities:
- Extract HTML rel=next and rel=prev declarations.
- Extract HTTP Link header pagination declarations.
- Preserve every observed declaration.
- Resolve relative destination URLs.
- Normalize URL identities without destroying raw values.
- Detect duplicate and conflicting declarations.
- Identify self-referencing pagination.
- Build relationships between crawled pages.
- Detect missing previous/next reciprocal relationships.
- Identify pagination loops and sequence inconsistencies.
- Preserve destination status, redirect, canonical and
  indexability observations when supplied.
- Generate structured diagnostics and summaries.

This module does not:
- Crawl destination URLs.
- Fetch destination pages.
- Decide whether a page should be indexed.
- Modify website pagination.
- Assume that every pagination sequence starts at page 1.
- Treat an absent rel=prev or rel=next as automatically invalid.

Dependencies:
- beautifulsoup4
- Python 3.11+

All other dependencies are from the Python standard library.
"""

from __future__ import annotations

import hashlib
import logging
import re

from collections import Counter, defaultdict
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from typing import Any, Iterable, Mapping, Sequence
from urllib.parse import (
    urljoin,
    urlsplit,
    urlunsplit,
)

from bs4 import BeautifulSoup, Tag


LOGGER = logging.getLogger(__name__)


# ============================================================
# CONSTANTS
# ============================================================

DEFAULT_PARSER = "html.parser"

SUPPORTED_RELATIONS = {
    "next",
    "prev",
}

SUPPORTED_SOURCES = {
    "html",
    "http",
}

MAX_HEADER_LENGTH = 2_000_000

MAX_DECLARATIONS = 100000

MAX_DIAGNOSTICS = 100000


# ============================================================
# GENERAL HELPERS
# ============================================================

def utc_now() -> str:
    """Return the current UTC timestamp."""

    return datetime.now(
        timezone.utc
    ).isoformat()


def normalize_text(
    value: Any,
) -> str:

    if value is None:
        return ""

    return " ".join(
        str(value).replace(
            "\u00a0",
            " ",
        ).split()
    )


def sha256_text(
    value: str,
) -> str:

    return hashlib.sha256(
        value.encode(
            "utf-8",
            errors="replace",
        )
    ).hexdigest()


def stable_id(
    prefix: str,
    *parts: Any,
) -> str:

    identity = "|".join(
        str(part)
        for part in parts
    )

    return (
        prefix
        + "_"
        + sha256_text(identity)[:24]
    )


def _get_value(
    obj: Any,
    *names: str,
    default: Any = None,
) -> Any:
    """Read a value from either a mapping or an object."""

    if isinstance(obj, Mapping):

        for name in names:

            if name in obj:
                return obj[name]

    if obj is not None:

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


def _extract_html(
    value: Any,
) -> str | None:
    """Extract HTML from common fetcher response representations."""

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
        "body",
        "content",
        "text",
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


def _safe_dom_path(
    tag: Tag,
) -> str:
    """Generate a descriptive DOM path without requiring a browser."""

    parts = []

    current: Any = tag

    while isinstance(current, Tag):

        name = current.name or "unknown"

        element_id = current.get("id")

        if element_id:

            parts.append(
                f"{name}#{element_id}"
            )

            break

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

                    index = next(
                        index
                        for index, sibling in enumerate(
                            siblings,
                            start=1,
                        )
                        if sibling is current
                    )

                except StopIteration:

                    index = 1

                name += (
                    f":nth-of-type({index})"
                )

        parts.append(name)

        current = parent

    return " > ".join(
        reversed(parts)
    )


# ============================================================
# URL NORMALIZATION
# ============================================================

def normalize_pagination_url(
    raw_url: str | None,
    base_url: str,
    *,
    remove_fragment: bool = True,
    remove_default_port: bool = True,
) -> str | None:
    """
    Resolve and normalize a pagination destination.

    Preserves:
    - Query parameters.
    - Path case.
    - URL path.
    - Non-default ports.

    Does not:
    - Remove tracking parameters.
    - Assume trailing slash equivalence.
    - Reorder query parameters.
    - Change HTTP to HTTPS.
    """

    if raw_url is None:
        return None

    raw_url = str(
        raw_url
    ).strip()

    if not raw_url:
        return None

    try:

        resolved = urljoin(
            base_url,
            raw_url,
        )

        parts = urlsplit(
            resolved
        )

        scheme = parts.scheme.lower()

        if scheme not in {
            "http",
            "https",
        }:

            return resolved

        hostname = parts.hostname

        if not hostname:
            return resolved

        hostname = hostname.lower()

        if ":" in hostname and not hostname.startswith("["):
            hostname = f"[{hostname}]"

        try:

            port = parts.port

        except ValueError:

            return None

        netloc = hostname

        if port is not None:

            is_default_port = (
                scheme == "http"
                and port == 80
            ) or (
                scheme == "https"
                and port == 443
            )

            if not (
                remove_default_port
                and is_default_port
            ):

                netloc += f":{port}"

        if parts.username is not None:

            userinfo = parts.username

            if parts.password is not None:

                userinfo += (
                    f":{parts.password}"
                )

            netloc = (
                f"{userinfo}@{netloc}"
            )

        fragment = (
            ""
            if remove_fragment
            else parts.fragment
        )

        return urlunsplit((
            scheme,
            netloc,
            parts.path or "/",
            parts.query,
            fragment,
        ))

    except (
        TypeError,
        ValueError,
        UnicodeError,
    ):

        return None


def pagination_url_identity(
    url: str | None,
) -> str:
    """Normalize URL identity without changing path or query case."""

    if not url:
        return ""

    try:

        parts = urlsplit(
            url.strip()
        )

        return urlunsplit((
            parts.scheme.lower(),
            parts.netloc.lower(),
            parts.path,
            parts.query,
            "",
        ))

    except (
        TypeError,
        ValueError,
    ):

        return url.strip()


def same_pagination_url(
    first: str | None,
    second: str | None,
) -> bool:

    if not first or not second:
        return False

    return (
        pagination_url_identity(first)
        == pagination_url_identity(second)
    )


# ============================================================
# DATA MODELS
# ============================================================

@dataclass(slots=True)
class PaginationDeclaration:
    """One observed pagination declaration."""

    declaration_id: str

    page_id: str | None

    source_page_url: str

    relation_raw: str

    relation: str

    destination_raw: str

    destination_url: str | None

    destination_normalized: str | None

    source: str

    occurrence_index: int

    dom_path: str | None

    raw_header: str | None

    is_self_reference: bool

    is_valid: bool

    duplicate_of_declaration_id: str | None

    extraction_timestamp: str

    metadata: dict[str, Any] = field(
        default_factory=dict
    )

    def to_dict(self) -> dict[str, Any]:

        return asdict(self)


@dataclass(slots=True)
class PaginationRelationship:
    """A relationship between a source page and a destination."""

    relationship_id: str

    source_page_id: str | None

    source_page_url: str

    destination_url: str

    relation: str

    source: str

    declaration_ids: list[str]

    is_self_reference: bool

    has_duplicate_declarations: bool

    has_conflicting_destinations: bool

    reciprocal_status: str

    reciprocal_declaration_ids: list[str]

    destination_page_id: str | None

    destination_status: int | None

    destination_final_url: str | None

    destination_canonical: str | None

    destination_indexability: str | None

    redirect_count: int | None

    extraction_timestamp: str

    metadata: dict[str, Any] = field(
        default_factory=dict
    )

    def to_dict(self) -> dict[str, Any]:

        return asdict(self)


@dataclass(slots=True)
class PaginationDiagnostic:
    """One pagination extraction or relationship warning."""

    diagnostic_id: str

    category: str

    severity: str

    message: str

    page_id: str | None

    page_url: str

    source: str

    declaration_id: str | None

    extraction_timestamp: str

    dom_path: str | None = None

    details: dict[str, Any] = field(
        default_factory=dict
    )

    def to_dict(self) -> dict[str, Any]:

        return asdict(self)


@dataclass(slots=True)
class PaginationExtractionResult:
    """All pagination observations for one page."""

    page_id: str | None

    page_url: str

    final_url: str | None

    extracted_at: str

    declarations: list[PaginationDeclaration] = field(
        default_factory=list
    )

    relationships: list[PaginationRelationship] = field(
        default_factory=list
    )

    diagnostics: list[PaginationDiagnostic] = field(
        default_factory=list
    )

    summary: dict[str, Any] = field(
        default_factory=dict
    )

    html_available: bool = False

    http_headers_available: bool = False

    extraction_status: str = "complete"

    def to_dict(self) -> dict[str, Any]:

        return asdict(self)


# ============================================================
# DIAGNOSTICS
# ============================================================

def _make_diagnostic(
    *,
    category: str,
    severity: str,
    message: str,
    page_id: str | None,
    page_url: str,
    source: str,
    index: int,
    declaration_id: str | None = None,
    dom_path: str | None = None,
    details: dict[str, Any] | None = None,
) -> PaginationDiagnostic:

    return PaginationDiagnostic(
        diagnostic_id=stable_id(
            "pagination_diagnostic",
            page_url,
            category,
            source,
            index,
            message,
        ),
        category=category,
        severity=severity,
        message=message,
        page_id=page_id,
        page_url=page_url,
        source=source,
        declaration_id=declaration_id,
        extraction_timestamp=utc_now(),
        dom_path=dom_path,
        details=details or {},
    )


# ============================================================
# HTTP HEADER HELPERS
# ============================================================

def get_link_header_values(
    headers: Any,
) -> list[str]:
    """
    Read all HTTP Link header values.

    Supports mappings and common multi-value header objects.
    """

    if headers is None:
        return []

    if isinstance(headers, Mapping):

        values = []

        for key, value in headers.items():

            if str(key).lower() != "link":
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

    getlist = getattr(
        headers,
        "getlist",
        None,
    )

    if callable(getlist):

        try:

            values = getlist(
                "Link"
            )

            if values:

                return [
                    str(item)
                    for item in values
                    if item is not None
                ]

        except Exception:
            pass

    multi_items = getattr(
        headers,
        "multi_items",
        None,
    )

    if callable(multi_items):

        try:

            values = [
                str(value)
                for key, value in multi_items()
                if str(key).lower() == "link"
            ]

            if values:
                return values

        except Exception:
            pass

    get_method = getattr(
        headers,
        "get",
        None,
    )

    if callable(get_method):

        try:

            value = get_method(
                "Link"
            )

            if value is not None:

                if isinstance(value, (list, tuple)):
                    return [str(item) for item in value]

                return [str(value)]

        except Exception:
            pass

    return []


def split_link_header(
    header: str,
) -> list[str]:
    """
    Split an HTTP Link header into individual link-values.

    Commas inside quoted strings and angle-bracketed URLs
    are preserved.
    """

    results = []

    buffer = []

    inside_angle = False

    inside_quote = False

    escaped = False

    for character in header:

        if escaped:

            buffer.append(character)

            escaped = False

            continue

        if character == "\\" and inside_quote:

            buffer.append(character)

            escaped = True

            continue

        if character == '"' and not inside_angle:

            inside_quote = not inside_quote

            buffer.append(character)

            continue

        if character == "<" and not inside_quote:

            inside_angle = True

            buffer.append(character)

            continue

        if character == ">" and not inside_quote:

            inside_angle = False

            buffer.append(character)

            continue

        if (
            character == ","
            and not inside_angle
            and not inside_quote
        ):

            value = "".join(
                buffer
            ).strip()

            if value:
                results.append(value)

            buffer = []

            continue

        buffer.append(character)

    remaining = "".join(
        buffer
    ).strip()

    if remaining:
        results.append(remaining)

    return results


def parse_link_header_item(
    value: str,
) -> dict[str, Any] | None:
    """Parse an individual HTTP Link header value."""

    value = value.strip()

    if not value.startswith("<"):
        return None

    closing = value.find(">")

    if closing < 0:
        return None

    destination = value[1:closing].strip()

    if not destination:
        return None

    remainder = value[closing + 1:]

    parameters = []

    for raw_part in remainder.split(";"):

        raw_part = raw_part.strip()

        if not raw_part:
            continue

        if "=" not in raw_part:

            parameters.append((
                raw_part.lower(),
                None,
            ))

            continue

        name, parameter_value = raw_part.split(
            "=",
            1,
        )

        name = name.strip().lower()

        parameter_value = parameter_value.strip()

        if (
            len(parameter_value) >= 2
            and parameter_value.startswith('"')
            and parameter_value.endswith('"')
        ):

            parameter_value = parameter_value[1:-1]

            parameter_value = parameter_value.replace(
                '\\"',
                '"',
            ).replace(
                "\\\\",
                "\\",
            )

        parameters.append((
            name,
            parameter_value,
        ))

    return {
        "destination": destination,
        "parameters": parameters,
        "raw": value,
    }


def get_parameter_values(
    parameters: list[tuple[str, str | None]],
    name: str,
) -> list[str]:

    return [
        str(value)
        for key, value in parameters
        if key.lower() == name.lower()
        and value is not None
    ]


# ============================================================
# DECLARATION FACTORY
# ============================================================

def _make_declaration(
    *,
    page_id: str | None,
    page_url: str,
    relation_raw: str,
    destination_raw: str,
    source: str,
    index: int,
    timestamp: str,
    dom_path: str | None = None,
    raw_header: str | None = None,
    metadata: dict[str, Any] | None = None,
) -> PaginationDeclaration:

    relation = relation_raw.strip().lower()

    destination = normalize_pagination_url(
        destination_raw,
        page_url,
    )

    valid_relation = (
        relation in SUPPORTED_RELATIONS
    )

    valid_destination = (
        bool(destination_raw.strip())
        and destination is not None
    )

    return PaginationDeclaration(
        declaration_id=stable_id(
            "pagination_declaration",
            page_url,
            source,
            index,
            relation,
            destination_raw,
        ),
        page_id=page_id,
        source_page_url=page_url,
        relation_raw=relation_raw,
        relation=relation,
        destination_raw=destination_raw,
        destination_url=destination,
        destination_normalized=destination,
        source=source,
        occurrence_index=index,
        dom_path=dom_path,
        raw_header=raw_header,
        is_self_reference=same_pagination_url(
            page_url,
            destination,
        ),
        is_valid=(
            valid_relation
            and valid_destination
        ),
        duplicate_of_declaration_id=None,
        extraction_timestamp=timestamp,
        metadata=metadata or {},
    )


# ============================================================
# HTML EXTRACTION
# ============================================================

def extract_html_pagination(
    html: str | bytes,
    *,
    page_url: str,
    page_id: str | None = None,
    parser: str = DEFAULT_PARSER,
) -> tuple[
    list[PaginationDeclaration],
    list[PaginationDiagnostic],
]:
    """
    Extract all HTML link declarations with rel=next or rel=prev.

    Extracts link elements, including declarations that appear
    outside the head element, while recording their DOM position.

    This is intentional: malformed markup should remain visible
    to the auditor rather than being silently discarded.
    """

    if isinstance(html, bytes):

        html = html.decode(
            "utf-8",
            errors="replace",
        )

    if not isinstance(html, str):
        return [], []

    soup = BeautifulSoup(
        html,
        parser,
    )

    declarations = []

    diagnostics = []

    index = 0

    for tag in soup.find_all("link"):

        if not isinstance(tag, Tag):
            continue

        rel_value = tag.get("rel") or []

        if isinstance(rel_value, str):

            rel_tokens = rel_value.split()

        else:

            rel_tokens = [
                str(item)
                for item in rel_value
            ]

        normalized_tokens = [
            item.strip().lower()
            for item in rel_tokens
        ]

        pagination_relations = [
            item
            for item in normalized_tokens
            if item in SUPPORTED_RELATIONS
        ]

        if not pagination_relations:
            continue

        raw_destination = str(
            tag.get("href", "")
        )

        dom_path = _safe_dom_path(
            tag
        )

        # Preserve each relation independently, even when a
        # malformed element declares both next and prev.
        for relation in pagination_relations:

            index += 1

            declaration = _make_declaration(
                page_id=page_id,
                page_url=page_url,
                relation_raw=relation,
                destination_raw=raw_destination,
                source="html",
                index=index,
                timestamp=utc_now(),
                dom_path=dom_path,
                metadata={
                    "all_rel_tokens": normalized_tokens,
                    "type": tag.get("type"),
                    "media": tag.get("media"),
                    "title": tag.get("title"),
                    "hreflang": tag.get("hreflang"),
                    "raw_attributes": dict(
                        tag.attrs
                    ),
                    "inside_head": (
                        tag.find_parent("head") is not None
                    ),
                },
            )

            declarations.append(
                declaration
            )

            if not raw_destination.strip():

                diagnostics.append(
                    _make_diagnostic(
                        category="missing_destination",
                        severity="error",
                        message=(
                            "HTML pagination declaration has no href destination."
                        ),
                        page_id=page_id,
                        page_url=page_url,
                        source="html",
                        index=index,
                        declaration_id=declaration.declaration_id,
                        dom_path=dom_path,
                    )
                )

            elif declaration.destination_url is None:

                diagnostics.append(
                    _make_diagnostic(
                        category="invalid_destination",
                        severity="warning",
                        message=(
                            "HTML pagination destination could not be resolved."
                        ),
                        page_id=page_id,
                        page_url=page_url,
                        source="html",
                        index=index,
                        declaration_id=declaration.declaration_id,
                        dom_path=dom_path,
                        details={
                            "raw_destination": raw_destination,
                        },
                    )
                )

            if (
                declaration.destination_url
                and declaration.is_self_reference
            ):

                diagnostics.append(
                    _make_diagnostic(
                        category="self_reference",
                        severity="warning",
                        message=(
                            "Pagination declaration points to the current page."
                        ),
                        page_id=page_id,
                        page_url=page_url,
                        source="html",
                        index=index,
                        declaration_id=declaration.declaration_id,
                        dom_path=dom_path,
                    )
                )

            if not declaration.metadata["inside_head"]:

                diagnostics.append(
                    _make_diagnostic(
                        category="pagination_link_outside_head",
                        severity="info",
                        message=(
                            "Pagination link element was found outside the HTML head."
                        ),
                        page_id=page_id,
                        page_url=page_url,
                        source="html",
                        index=index,
                        declaration_id=declaration.declaration_id,
                        dom_path=dom_path,
                    )
                )

    return (
        declarations,
        diagnostics,
    )


# ============================================================
# HTTP EXTRACTION
# ============================================================

def extract_http_pagination(
    headers: Any,
    *,
    page_url: str,
    page_id: str | None = None,
) -> tuple[
    list[PaginationDeclaration],
    list[PaginationDiagnostic],
]:
    """
    Extract pagination relations from HTTP Link headers.

    Example:

    Link: <https://example.com/page/2>; rel="next"
    Link: <https://example.com/page/1>; rel="prev"
    """

    declarations = []

    diagnostics = []

    header_values = get_link_header_values(
        headers
    )

    index = 0

    for header_number, header_value in enumerate(
        header_values,
        start=1,
    ):

        if len(header_value) > MAX_HEADER_LENGTH:

            diagnostics.append(
                _make_diagnostic(
                    category="http_header_too_large",
                    severity="warning",
                    message=(
                        "HTTP Link header exceeded the processing size limit."
                    ),
                    page_id=page_id,
                    page_url=page_url,
                    source="http",
                    index=header_number,
                    details={
                        "header_length": len(header_value),
                        "maximum_length": MAX_HEADER_LENGTH,
                    },
                )
            )

            continue

        for item in split_link_header(
            header_value
        ):

            parsed = parse_link_header_item(
                item
            )

            if parsed is None:

                diagnostics.append(
                    _make_diagnostic(
                        category="malformed_http_link",
                        severity="warning",
                        message=(
                            "An HTTP Link header value could not be parsed."
                        ),
                        page_id=page_id,
                        page_url=page_url,
                        source="http",
                        index=index + 1,
                        details={
                            "raw_header": item,
                        },
                    )
                )

                continue

            parameters = parsed[
                "parameters"
            ]

            rel_values = get_parameter_values(
                parameters,
                "rel",
            )

            relations = []

            for rel_value in rel_values:

                for token in rel_value.split():

                    normalized = token.lower()

                    if normalized in SUPPORTED_RELATIONS:
                        relations.append(normalized)

            if not relations:
                continue

            for relation in relations:

                index += 1

                declaration = _make_declaration(
                    page_id=page_id,
                    page_url=page_url,
                    relation_raw=relation,
                    destination_raw=parsed["destination"],
                    source="http",
                    index=index,
                    timestamp=utc_now(),
                    raw_header=item,
                    metadata={
                        "header_number": header_number,
                        "parameters": [
                            {
                                "name": name,
                                "value": value,
                            }
                            for name, value in parameters
                        ],
                        "type": get_parameter_values(
                            parameters,
                            "type",
                        ),
                        "title": get_parameter_values(
                            parameters,
                            "title",
                        ),
                    },
                )

                declarations.append(
                    declaration
                )

                if declaration.destination_url is None:

                    diagnostics.append(
                        _make_diagnostic(
                            category="invalid_http_destination",
                            severity="warning",
                            message=(
                                "HTTP pagination destination could not be resolved."
                            ),
                            page_id=page_id,
                            page_url=page_url,
                            source="http",
                            index=index,
                            declaration_id=declaration.declaration_id,
                            details={
                                "destination": parsed["destination"],
                            },
                        )
                    )

                if declaration.is_self_reference:

                    diagnostics.append(
                        _make_diagnostic(
                            category="self_reference",
                            severity="warning",
                            message=(
                                "HTTP pagination declaration points to the current page."
                            ),
                            page_id=page_id,
                            page_url=page_url,
                            source="http",
                            index=index,
                            declaration_id=declaration.declaration_id,
                        )
                    )

    return (
        declarations,
        diagnostics,
    )


# ============================================================
# DUPLICATE DETECTION
# ============================================================

def mark_duplicate_declarations(
    declarations: list[PaginationDeclaration],
) -> list[PaginationDeclaration]:
    """
    Mark repeated declarations without deleting occurrences.

    Source is included in the identity so that an HTML declaration
    and its HTTP counterpart remain distinct observations.
    """

    first_seen = {}

    for declaration in declarations:

        key = (
            declaration.source,
            declaration.relation,
            pagination_url_identity(
                declaration.destination_normalized
                or declaration.destination_raw
            ),
        )

        existing = first_seen.get(
            key
        )

        if existing is not None:

            declaration.duplicate_of_declaration_id = (
                existing.declaration_id
            )

        else:

            first_seen[key] = declaration

    return declarations


# ============================================================
# DESTINATION OBSERVATIONS
# ============================================================

def get_destination_observation(
    observations: Mapping[str, Any] | None,
    destination_url: str,
) -> dict[str, Any]:
    """
    Read optional destination observations supplied by the crawler.

    Accepted fields include:
    - page_id
    - status / status_code
    - final_url
    - canonical / canonical_url
    - indexability
    - redirect_count
    """

    if not observations:
        return {}

    direct = observations.get(
        destination_url
    )

    if isinstance(direct, Mapping):
        return dict(direct)

    for key, value in observations.items():

        if same_pagination_url(
            str(key),
            destination_url,
        ):

            if isinstance(value, Mapping):
                return dict(value)

    return {}


# ============================================================
# PER-PAGE RELATIONSHIPS
# ============================================================

def build_page_relationships(
    declarations: list[PaginationDeclaration],
    *,
    page_id: str | None,
    page_url: str,
    destination_observations: Mapping[str, Any] | None = None,
) -> list[PaginationRelationship]:
    """
    Build outgoing pagination relationships for one page.

    Cross-page reciprocal checks are intentionally deferred
    until multiple pages are available.
    """

    grouped = defaultdict(list)

    for declaration in declarations:

        if not declaration.destination_normalized:
            continue

        grouped[
            (
                declaration.relation,
                declaration.destination_normalized,
                declaration.source,
            )
        ].append(
            declaration
        )

    relationships = []

    for (
        relation,
        destination,
        source,
    ), group in grouped.items():

        observation = get_destination_observation(
            destination_observations,
            destination,
        )

        relationships.append(
            PaginationRelationship(
                relationship_id=stable_id(
                    "pagination_relationship",
                    page_url,
                    relation,
                    destination,
                    source,
                ),
                source_page_id=page_id,
                source_page_url=page_url,
                destination_url=destination,
                relation=relation,
                source=source,
                declaration_ids=[
                    item.declaration_id
                    for item in group
                ],
                is_self_reference=any(
                    item.is_self_reference
                    for item in group
                ),
                has_duplicate_declarations=(
                    len(group) > 1
                ),
                has_conflicting_destinations=False,
                reciprocal_status="not_checked",
                reciprocal_declaration_ids=[],
                destination_page_id=_get_value(
                    observation,
                    "page_id",
                ),
                destination_status=_get_value(
                    observation,
                    "status",
                    "status_code",
                ),
                destination_final_url=_get_value(
                    observation,
                    "final_url",
                ),
                destination_canonical=_get_value(
                    observation,
                    "canonical",
                    "canonical_url",
                ),
                destination_indexability=_get_value(
                    observation,
                    "indexability",
                ),
                redirect_count=_get_value(
                    observation,
                    "redirect_count",
                ),
                extraction_timestamp=utc_now(),
                metadata={
                    "declaration_count": len(group),
                    "destination_observed": bool(observation),
                },
            )
        )

    return relationships


# ============================================================
# PER-PAGE SUMMARY
# ============================================================

def build_pagination_summary(
    declarations: list[PaginationDeclaration],
    diagnostics: list[PaginationDiagnostic],
) -> dict[str, Any]:

    next_targets = [
        item.destination_normalized
        for item in declarations
        if (
            item.relation == "next"
            and item.destination_normalized
        )
    ]

    prev_targets = [
        item.destination_normalized
        for item in declarations
        if (
            item.relation == "prev"
            and item.destination_normalized
        )
    ]

    by_source = defaultdict(
        lambda: {
            "next": set(),
            "prev": set(),
        }
    )

    for item in declarations:

        if item.destination_normalized:

            by_source[item.source][
                item.relation
            ].add(
                item.destination_normalized
            )

    return {
        "total_declarations": len(declarations),
        "html_declarations": sum(
            item.source == "html"
            for item in declarations
        ),
        "http_declarations": sum(
            item.source == "http"
            for item in declarations
        ),
        "next_declarations": sum(
            item.relation == "next"
            for item in declarations
        ),
        "prev_declarations": sum(
            item.relation == "prev"
            for item in declarations
        ),
        "unique_next_destinations": len(
            set(next_targets)
        ),
        "unique_prev_destinations": len(
            set(prev_targets)
        ),
        "self_reference_count": sum(
            item.is_self_reference
            for item in declarations
        ),
        "invalid_declaration_count": sum(
            not item.is_valid
            for item in declarations
        ),
        "duplicate_declaration_count": sum(
            item.duplicate_of_declaration_id is not None
            for item in declarations
        ),
        "conflicting_next_targets": len(
            by_source["html"]["next"]
        ) > 1 or len(
            by_source["http"]["next"]
        ) > 1,
        "conflicting_prev_targets": len(
            by_source["html"]["prev"]
        ) > 1 or len(
            by_source["http"]["prev"]
        ) > 1,
        "diagnostic_count": len(diagnostics),
        "diagnostic_categories": dict(
            Counter(
                item.category
                for item in diagnostics
            )
        ),
    }


# ============================================================
# MAIN EXTRACTOR
# ============================================================

class PaginationExtractor:
    """
    Extract HTML and HTTP pagination evidence for pages.

    One instance may be reused across multiple crawled pages.
    """

    def __init__(
        self,
        *,
        parser: str = DEFAULT_PARSER,
    ) -> None:

        if (
            not isinstance(parser, str)
            or not parser.strip()
        ):

            raise ValueError(
                "parser must be a non-empty string."
            )

        self.parser = parser.strip()

    def extract(
        self,
        *,
        page_url: str,
        page_id: str | None = None,
        html: str | bytes | None = None,
        response: Any = None,
        headers: Any = None,
        final_url: str | None = None,
        destination_observations: Mapping[str, Any] | None = None,
    ) -> PaginationExtractionResult:
        """
        Extract pagination declarations for one page.

        Parameters
        ----------
        page_url:
            Original requested URL.

        page_id:
            Optional stable page identifier.

        html:
            Source HTML or rendered HTML.

        response:
            Optional fetcher response object.

        headers:
            HTTP response headers.

        final_url:
            Final URL after redirects.

        destination_observations:
            Optional destination facts already collected by
            the crawler. This module never fetches destinations.

        Returns
        -------
        PaginationExtractionResult
        """

        if (
            not isinstance(page_url, str)
            or not page_url.strip()
        ):

            raise ValueError(
                "page_url must be a non-empty string."
            )

        page_url = page_url.strip()

        if response is not None:

            if headers is None:

                headers = _get_value(
                    response,
                    "headers",
                )

            if html is None:

                html = _extract_html(
                    response
                )

            if final_url is None:

                final_url = _get_value(
                    response,
                    "final_url",
                    "url",
                )

        effective_url = (
            str(final_url).strip()
            if final_url
            else page_url
        )

        timestamp = utc_now()

        declarations = []

        diagnostics = []

        html_value = _extract_html(
            html
        )

        html_available = (
            html_value is not None
        )

        headers_available = (
            headers is not None
        )

        # ----------------------------------------------------
        # HTML extraction
        # ----------------------------------------------------

        if html_available:

            (
                html_declarations,
                html_diagnostics,
            ) = extract_html_pagination(
                html_value,
                page_url=effective_url,
                page_id=page_id,
                parser=self.parser,
            )

            declarations.extend(
                html_declarations
            )

            diagnostics.extend(
                html_diagnostics
            )

        # ----------------------------------------------------
        # HTTP extraction
        # ----------------------------------------------------

        if headers_available:

            (
                http_declarations,
                http_diagnostics,
            ) = extract_http_pagination(
                headers,
                page_url=effective_url,
                page_id=page_id,
            )

            declarations.extend(
                http_declarations
            )

            diagnostics.extend(
                http_diagnostics
            )

        # ----------------------------------------------------
        # Declaration safety limit
        # ----------------------------------------------------

        if len(declarations) > MAX_DECLARATIONS:

            omitted = (
                len(declarations)
                - MAX_DECLARATIONS
            )

            declarations = declarations[
                :MAX_DECLARATIONS
            ]

            diagnostics.append(
                _make_diagnostic(
                    category="declaration_limit_reached",
                    severity="warning",
                    message=(
                        "Pagination declaration processing limit was reached."
                    ),
                    page_id=page_id,
                    page_url=effective_url,
                    source="combined",
                    index=MAX_DECLARATIONS,
                    details={
                        "omitted_declarations": omitted,
                        "maximum": MAX_DECLARATIONS,
                    },
                )
            )

        # ----------------------------------------------------
        # Duplicate detection
        # ----------------------------------------------------

        mark_duplicate_declarations(
            declarations
        )

        for declaration in declarations:

            if declaration.duplicate_of_declaration_id:

                diagnostics.append(
                    _make_diagnostic(
                        category="duplicate_declaration",
                        severity="warning",
                        message=(
                            "Duplicate pagination declaration detected."
                        ),
                        page_id=page_id,
                        page_url=effective_url,
                        source=declaration.source,
                        index=declaration.occurrence_index,
                        declaration_id=declaration.declaration_id,
                        dom_path=declaration.dom_path,
                        details={
                            "relation": declaration.relation,
                            "destination": declaration.destination_normalized,
                            "duplicate_of": declaration.duplicate_of_declaration_id,
                        },
                    )
                )

        # ----------------------------------------------------
        # Conflicting destinations
        # ----------------------------------------------------

        targets = defaultdict(set)

        for declaration in declarations:

            if declaration.destination_normalized:

                targets[
                    (
                        declaration.source,
                        declaration.relation,
                    )
                ].add(
                    declaration.destination_normalized
                )

        for (
            source,
            relation,
        ), destinations in targets.items():

            if len(destinations) > 1:

                diagnostics.append(
                    _make_diagnostic(
                        category="conflicting_destinations",
                        severity="warning",
                        message=(
                            f"Multiple different destinations were declared for rel={relation}."
                        ),
                        page_id=page_id,
                        page_url=effective_url,
                        source=source,
                        index=len(diagnostics) + 1,
                        details={
                            "relation": relation,
                            "destinations": sorted(
                                destinations
                            ),
                        },
                    )
                )

        # ----------------------------------------------------
        # HTML / HTTP comparison
        # ----------------------------------------------------

        html_pairs = {
            (
                item.relation,
                item.destination_normalized,
            )
            for item in declarations
            if item.source == "html"
        }

        http_pairs = {
            (
                item.relation,
                item.destination_normalized,
            )
            for item in declarations
            if item.source == "http"
        }

        if html_available and headers_available:

            html_only = html_pairs - http_pairs

            http_only = http_pairs - html_pairs

            if html_only or http_only:

                diagnostics.append(
                    _make_diagnostic(
                        category="html_http_difference",
                        severity="info",
                        message=(
                            "HTML and HTTP pagination declarations differ."
                        ),
                        page_id=page_id,
                        page_url=effective_url,
                        source="combined",
                        index=1,
                        details={
                            "html_only": sorted(
                                [
                                    list(item)
                                    for item in html_only
                                ],
                                key=str,
                            ),
                            "http_only": sorted(
                                [
                                    list(item)
                                    for item in http_only
                                ],
                                key=str,
                            ),
                        },
                    )
                )

        # ----------------------------------------------------
        # Per-page relationships
        # ----------------------------------------------------

        relationships = build_page_relationships(
            declarations,
            page_id=page_id,
            page_url=effective_url,
            destination_observations=destination_observations,
        )

        # ----------------------------------------------------
        # Diagnostics safety limit
        # ----------------------------------------------------

        if len(diagnostics) > MAX_DIAGNOSTICS:

            omitted = (
                len(diagnostics)
                - MAX_DIAGNOSTICS
            )

            diagnostics = diagnostics[
                :MAX_DIAGNOSTICS
            ]

            diagnostics.append(
                _make_diagnostic(
                    category="diagnostic_limit_reached",
                    severity="warning",
                    message=(
                        "Pagination diagnostic processing limit was reached."
                    ),
                    page_id=page_id,
                    page_url=effective_url,
                    source="combined",
                    index=MAX_DIAGNOSTICS,
                    details={
                        "omitted_diagnostics": omitted,
                        "maximum": MAX_DIAGNOSTICS,
                    },
                )
            )

        # ----------------------------------------------------
        # Summary
        # ----------------------------------------------------

        summary = build_pagination_summary(
            declarations,
            diagnostics,
        )

        if not (
            html_available
            or headers_available
        ):

            extraction_status = "partial"

        elif any(
            item.severity == "error"
            for item in diagnostics
        ):

            extraction_status = "partial"

        elif diagnostics:

            extraction_status = "complete_with_diagnostics"

        else:

            extraction_status = "complete"

        return PaginationExtractionResult(
            page_id=page_id,
            page_url=page_url,
            final_url=effective_url,
            extracted_at=timestamp,
            declarations=declarations,
            relationships=relationships,
            diagnostics=diagnostics,
            summary=summary,
            html_available=html_available,
            http_headers_available=headers_available,
            extraction_status=extraction_status,
        )


# ============================================================
# CROSS-PAGE RELATIONSHIP ANALYSIS
# ============================================================

def analyze_pagination_relationships(
    page_results: Sequence[PaginationExtractionResult],
    *,
    destination_observations: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """
    Analyze pagination chains across already-crawled pages.

    Checks:
    - Whether a next destination was crawled.
    - Whether a destination declares a reciprocal prev link.
    - Whether a previous destination declares a reciprocal next.
    - Whether the destination redirects to another URL.
    - Whether pagination cycles exist.
    - Whether multiple pages point into a suspicious cycle.

    Reciprocal checks are evidence-based and do not fetch URLs.

    A missing reciprocal link is reported as a diagnostic,
    not used to rewrite the original declaration.
    """

    page_lookup = {}

    for result in page_results:

        for url in (
            result.page_url,
            result.final_url,
        ):

            if url:

                page_lookup[
                    pagination_url_identity(
                        url
                    )
                ] = result

    relationships = []

    diagnostics = []

    # --------------------------------------------------------
    # Build outgoing adjacency
    # --------------------------------------------------------

    next_graph = defaultdict(set)

    prev_graph = defaultdict(set)

    for result in page_results:

        source_url = (
            result.final_url
            or result.page_url
        )

        source_key = pagination_url_identity(
            source_url
        )

        for declaration in result.declarations:

            destination = (
                declaration.destination_normalized
            )

            if not destination:
                continue

            destination_key = pagination_url_identity(
                destination
            )

            if declaration.relation == "next":

                next_graph[source_key].add(
                    destination_key
                )

            elif declaration.relation == "prev":

                prev_graph[source_key].add(
                    destination_key
                )

    # --------------------------------------------------------
    # Build reciprocal relationships
    # --------------------------------------------------------

    for result in page_results:

        source_url = (
            result.final_url
            or result.page_url
        )

        for declaration in result.declarations:

            destination = (
                declaration.destination_normalized
            )

            if not destination:
                continue

            destination_key = pagination_url_identity(
                destination
            )

            target_result = page_lookup.get(
                destination_key
            )

            reciprocal_ids = []

            reciprocal_status = "not_crawled"

            expected_relation = (
                "prev"
                if declaration.relation == "next"
                else "next"
            )

            if target_result is not None:

                target_url = (
                    target_result.final_url
                    or target_result.page_url
                )

                reciprocal_declarations = [
                    item
                    for item in target_result.declarations
                    if (
                        item.relation == expected_relation
                        and item.destination_normalized
                        and same_pagination_url(
                            item.destination_normalized,
                            source_url,
                        )
                    )
                ]

                reciprocal_ids = [
                    item.declaration_id
                    for item in reciprocal_declarations
                ]

                if reciprocal_ids:

                    reciprocal_status = "present"

                else:

                    reciprocal_status = "missing"

                    diagnostics.append(
                        _make_diagnostic(
                            category="missing_reciprocal_pagination",
                            severity="warning",
                            message=(
                                f"Destination page does not declare the expected rel={expected_relation} return relationship."
                            ),
                            page_id=result.page_id,
                            page_url=source_url,
                            source=declaration.source,
                            index=declaration.occurrence_index,
                            declaration_id=declaration.declaration_id,
                            details={
                                "relation": declaration.relation,
                                "expected_relation": expected_relation,
                                "destination": destination,
                                "destination_page_url": target_url,
                            },
                        )
                    )

            observation = get_destination_observation(
                destination_observations,
                destination,
            )

            relationships.append(
                PaginationRelationship(
                    relationship_id=stable_id(
                        "pagination_cross_relationship",
                        source_url,
                        declaration.relation,
                        destination,
                        declaration.source,
                    ),
                    source_page_id=result.page_id,
                    source_page_url=source_url,
                    destination_url=destination,
                    relation=declaration.relation,
                    source=declaration.source,
                    declaration_ids=[
                        declaration.declaration_id
                    ],
                    is_self_reference=declaration.is_self_reference,
                    has_duplicate_declarations=(
                        declaration.duplicate_of_declaration_id
                        is not None
                    ),
                    has_conflicting_destinations=False,
                    reciprocal_status=reciprocal_status,
                    reciprocal_declaration_ids=reciprocal_ids,
                    destination_page_id=_get_value(
                        observation,
                        "page_id",
                    ) or (
                        target_result.page_id
                        if target_result is not None
                        else None
                    ),
                    destination_status=_get_value(
                        observation,
                        "status",
                        "status_code",
                    ),
                    destination_final_url=_get_value(
                        observation,
                        "final_url",
                    ),
                    destination_canonical=_get_value(
                        observation,
                        "canonical",
                        "canonical_url",
                    ),
                    destination_indexability=_get_value(
                        observation,
                        "indexability",
                    ),
                    redirect_count=_get_value(
                        observation,
                        "redirect_count",
                    ),
                    extraction_timestamp=utc_now(),
                    metadata={
                        "destination_was_crawled": (
                            target_result is not None
                        ),
                        "expected_reciprocal_relation": (
                            expected_relation
                        ),
                    },
                )
            )

    # --------------------------------------------------------
    # Detect cycles in next-link graph
    # --------------------------------------------------------

    cycle_signatures = set()

    visiting = set()

    visited = set()

    def visit(
        node: str,
        path: list[str],
    ) -> None:

        if node in visiting:

            start = path.index(node)

            cycle = path[start:] + [node]

            signature = tuple(
                cycle
            )

            if signature not in cycle_signatures:

                cycle_signatures.add(
                    signature
                )

                diagnostics.append(
                    _make_diagnostic(
                        category="pagination_loop",
                        severity="error",
                        message=(
                            "A cycle was detected in the rel=next pagination graph."
                        ),
                        page_id=None,
                        page_url=node,
                        source="cross_page",
                        index=len(cycle_signatures),
                        details={
                            "cycle": list(cycle),
                            "cycle_length": len(cycle) - 1,
                        },
                    )
                )

            return

        if node in visited:
            return

        visiting.add(node)

        path.append(node)

        for destination in sorted(
            next_graph.get(node, set())
        ):

            visit(
                destination,
                path,
            )

        path.pop()

        visiting.remove(node)

        visited.add(node)

    for node in list(next_graph):

        if node not in visited:

            visit(
                node,
                [],
            )

    # --------------------------------------------------------
    # Check direct next / prev consistency
    # --------------------------------------------------------

    inconsistent_pairs = []

    for source, destinations in next_graph.items():

        for destination in destinations:

            if destination in prev_graph:

                if source not in prev_graph[destination]:

                    inconsistent_pairs.append({
                        "source": source,
                        "destination": destination,
                        "expected_previous_target": source,
                    })

    for item in inconsistent_pairs:

        diagnostics.append(
            _make_diagnostic(
                category="sequence_inconsistency",
                severity="warning",
                message=(
                    "A rel=next relationship is not mirrored by a matching rel=prev declaration."
                ),
                page_id=None,
                page_url=item["source"],
                source="cross_page",
                index=len(diagnostics) + 1,
                details=item,
            )
        )

    # --------------------------------------------------------
    # Summary
    # --------------------------------------------------------

    return {
        "relationships": relationships,
        "diagnostics": diagnostics,
        "summary": {
            "pages_analyzed": len(page_results),
            "relationships_analyzed": len(relationships),
            "reciprocal_links_present": sum(
                item.reciprocal_status == "present"
                for item in relationships
            ),
            "reciprocal_links_missing": sum(
                item.reciprocal_status == "missing"
                for item in relationships
            ),
            "destinations_not_crawled": sum(
                item.reciprocal_status == "not_crawled"
                for item in relationships
            ),
            "pagination_cycles": len(
                cycle_signatures
            ),
            "sequence_inconsistencies": len(
                inconsistent_pairs
            ),
            "diagnostic_count": len(diagnostics),
        },
    }


# ============================================================
# CONVENIENCE FUNCTIONS
# ============================================================

def extract_page_pagination(
    *,
    page_url: str,
    page_id: str | None = None,
    html: str | bytes | None = None,
    response: Any = None,
    headers: Any = None,
    final_url: str | None = None,
    destination_observations: Mapping[str, Any] | None = None,
    parser: str = DEFAULT_PARSER,
) -> PaginationExtractionResult:
    """Convenience function for extracting one page."""

    extractor = PaginationExtractor(
        parser=parser
    )

    return extractor.extract(
        page_url=page_url,
        page_id=page_id,
        html=html,
        response=response,
        headers=headers,
        final_url=final_url,
        destination_observations=destination_observations,
    )


def extract_pagination_from_html(
    html: str | bytes,
    *,
    page_url: str,
    page_id: str | None = None,
    parser: str = DEFAULT_PARSER,
) -> tuple[
    list[PaginationDeclaration],
    list[PaginationDiagnostic],
]:

    return extract_html_pagination(
        html,
        page_url=page_url,
        page_id=page_id,
        parser=parser,
    )


def extract_pagination_from_headers(
    headers: Any,
    *,
    page_url: str,
    page_id: str | None = None,
) -> tuple[
    list[PaginationDeclaration],
    list[PaginationDiagnostic],
]:

    return extract_http_pagination(
        headers,
        page_url=page_url,
        page_id=page_id,
    )


def pagination_result_to_dict(
    result: PaginationExtractionResult,
) -> dict[str, Any]:

    return result.to_dict()


# ============================================================
# PUBLIC EXPORTS
# ============================================================

__all__ = [
    "PaginationDeclaration",
    "PaginationRelationship",
    "PaginationDiagnostic",
    "PaginationExtractionResult",
    "PaginationExtractor",
    "normalize_pagination_url",
    "pagination_url_identity",
    "same_pagination_url",
    "extract_html_pagination",
    "extract_http_pagination",
    "extract_pagination_from_html",
    "extract_pagination_from_headers",
    "extract_page_pagination",
    "build_page_relationships",
    "build_pagination_summary",
    "analyze_pagination_relationships",
    "mark_duplicate_declarations",
    "get_link_header_values",
    "split_link_header",
    "parse_link_header_item",
    "get_destination_observation",
    "pagination_result_to_dict",
    "stable_id",
    "utc_now",
]
