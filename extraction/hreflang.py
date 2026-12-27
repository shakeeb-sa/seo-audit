
"""
SEO Auditor - Hreflang Extraction and Relationship Analysis

File: extraction/hreflang.py
Module: F034

Responsibilities:
- Extract every HTML hreflang declaration.
- Extract hreflang declarations from HTTP Link headers.
- Accept sitemap-discovered hreflang declarations.
- Preserve raw declaration values and source evidence.
- Resolve relative destination URLs.
- Normalize and inspect language-region tags.
- Detect duplicate and conflicting declarations.
- Identify self-referencing declarations.
- Compare HTML and HTTP declarations.
- Analyze cross-page return-link relationships.
- Identify missing reciprocal declarations.
- Preserve destination observations where supplied.
- Produce structured extraction diagnostics.

This module does not:
- Crawl destination URLs.
- Fetch external pages.
- Automatically determine whether a destination is indexable.
- Rewrite website declarations.
- Claim that a language tag is officially valid solely
  because it passes basic syntax checks.

Python: 3.11+
HTML parser: BeautifulSoup
"""

from __future__ import annotations

import hashlib
import logging
import re

from collections import Counter, defaultdict
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from typing import Any, Iterable, Mapping, Sequence
from urllib.parse import urljoin, urlsplit, urlunsplit

from bs4 import BeautifulSoup, Tag


LOGGER = logging.getLogger(__name__)


# ============================================================
# CONSTANTS
# ============================================================

DEFAULT_PARSER = "html.parser"

SUPPORTED_SOURCES = {
    "html",
    "http",
    "sitemap",
}

LANGUAGE_TAG_PATTERN = re.compile(
    r"^[A-Za-z]{2,8}"
    r"(?:-[A-Za-z0-9]{1,8})*$"
)

HEADER_PARAMETER_PATTERN = re.compile(
    r"""
    (?P<name>[A-Za-z0-9!#$%&'*+.^_`|~-]+)
    \s*=\s*
    (?:
        "(?P<quoted>(?:\\.|[^"\\])*)"
        |
        (?P<unquoted>[^;\s,]+)
    )
    """,
    re.VERBOSE,
)

MAX_DECLARATIONS = 100000

MAX_HEADER_LENGTH = 2_000_000

MAX_DIAGNOSTICS = 100000


# ============================================================
# GENERAL HELPERS
# ============================================================

def utc_now() -> str:
    """Return an ISO-8601 UTC timestamp."""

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

            except (AttributeError, TypeError):

                continue

    return default


def _extract_html(
    value: Any,
) -> str | None:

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


def _safe_selector(
    tag: Tag,
) -> str:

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


def _deduplicate(
    values: Iterable[Any],
) -> list[Any]:

    result = []

    seen = set()

    for value in values:

        try:
            marker = value

            if marker in seen:
                continue

            seen.add(marker)

        except TypeError:

            marker = repr(value)

            if marker in seen:
                continue

            seen.add(marker)

        result.append(value)

    return result


# ============================================================
# URL HELPERS
# ============================================================

def normalize_destination_url(
    raw_url: str | None,
    base_url: str,
    *,
    remove_fragment: bool = True,
) -> str | None:
    """
    Resolve and normalize a destination URL.

    Query parameters are preserved.
    Fragments are removed by default because they do not
    identify separate HTTP resources.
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

        if parts.scheme.lower() not in {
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
            return resolved

        if port is not None:

            if not (
                parts.scheme.lower() == "http"
                and port == 80
            ) and not (
                parts.scheme.lower() == "https"
                and port == 443
            ):

                hostname = (
                    f"{hostname}:{port}"
                )

        netloc = hostname

        if parts.username is not None:

            userinfo = parts.username

            if parts.password is not None:
                userinfo += f":{parts.password}"

            netloc = f"{userinfo}@{netloc}"

        fragment = (
            ""
            if remove_fragment
            else parts.fragment
        )

        return urlunsplit((
            parts.scheme.lower(),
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


def _url_identity(
    url: str | None,
) -> str:

    if not url:
        return ""

    try:

        parts = urlsplit(
            url.strip()
        )

        return urlunsplit((
            parts.scheme.lower(),
            parts.netloc.lower(),
            parts.path or "/",
            parts.query,
            "",
        ))

    except (
        TypeError,
        ValueError,
    ):

        return url.strip()


def _same_url(
    first: str | None,
    second: str | None,
) -> bool:

    if not first or not second:
        return False

    return (
        _url_identity(first)
        == _url_identity(second)
    )


# ============================================================
# LANGUAGE TAG HELPERS
# ============================================================

def normalize_language_tag(
    value: str | None,
) -> str | None:
    """
    Normalize a BCP 47-style language tag.

    This performs basic syntax normalization only.
    It does not replace a complete IANA language registry
    validation implementation.
    """

    if value is None:
        return None

    value = str(
        value
    ).strip()

    if not value:
        return None

    if value.lower() == "x-default":
        return "x-default"

    if not LANGUAGE_TAG_PATTERN.fullmatch(value):
        return None

    parts = value.split("-")

    normalized = []

    for index, part in enumerate(parts):

        if index == 0:

            normalized.append(
                part.lower()
            )

        elif len(part) == 4 and part.isalpha():

            normalized.append(
                part.title()
            )

        elif (
            len(part) == 2 and part.isalpha()
        ) or (
            len(part) == 3 and part.isdigit()
        ):

            normalized.append(
                part.upper()
            )

        else:

            normalized.append(
                part.lower()
            )

    return "-".join(
        normalized
    )


def inspect_language_tag(
    value: str | None,
) -> dict[str, Any]:

    normalized = normalize_language_tag(
        value
    )

    return {
        "raw": value,
        "normalized": normalized,
        "valid_basic_syntax": normalized is not None,
        "is_default": normalized == "x-default",
        "is_regional": (
            normalized is not None
            and normalized != "x-default"
            and "-" in normalized
        ),
    }


# ============================================================
# DATA MODELS
# ============================================================

@dataclass(slots=True)
class HreflangDeclaration:
    """One observed hreflang declaration."""

    declaration_id: str

    page_id: str | None

    source_page_url: str

    destination_raw: str

    destination_url: str | None

    destination_normalized: str | None

    language_raw: str

    language_normalized: str | None

    source: str

    occurrence_index: int

    rel: str | None

    content_type: str | None

    dom_path: str | None

    raw_header: str | None

    is_self_reference: bool

    is_valid_language_tag: bool

    is_default_language: bool

    duplicate_of_declaration_id: str | None

    extraction_timestamp: str

    metadata: dict[str, Any] = field(
        default_factory=dict
    )

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(slots=True)
class HreflangRelationship:
    """Relationship between a source page and a language destination."""

    relationship_id: str

    source_page_id: str | None

    source_page_url: str

    destination_url: str

    language: str

    source: str

    declaration_ids: list[str]

    is_self_reference: bool

    has_duplicate_declarations: bool

    has_conflicting_targets: bool

    return_link_status: str

    return_declaration_ids: list[str]

    destination_status: int | None

    destination_final_url: str | None

    destination_canonical: str | None

    destination_indexability: str | None

    extraction_timestamp: str

    metadata: dict[str, Any] = field(
        default_factory=dict
    )

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(slots=True)
class HreflangDiagnostic:
    """One extraction or relationship diagnostic."""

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
class HreflangExtractionResult:
    """All hreflang observations for one page."""

    page_id: str | None

    page_url: str

    final_url: str | None

    extracted_at: str

    declarations: list[HreflangDeclaration] = field(
        default_factory=list
    )

    relationships: list[HreflangRelationship] = field(
        default_factory=list
    )

    diagnostics: list[HreflangDiagnostic] = field(
        default_factory=list
    )

    summary: dict[str, Any] = field(
        default_factory=dict
    )

    html_available: bool = False

    http_headers_available: bool = False

    sitemap_data_available: bool = False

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
) -> HreflangDiagnostic:

    return HreflangDiagnostic(
        diagnostic_id=stable_id(
            "hreflang_diagnostic",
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

def _get_header_values(
    headers: Any,
    header_name: str,
) -> list[str]:
    """
    Retrieve all values of a response header.

    Supports:
    - Mapping objects
    - Case-insensitive dictionary keys
    - Multi-value header containers
    - List and tuple values
    """

    if headers is None:
        return []

    values = []

    if isinstance(headers, Mapping):

        for key, value in headers.items():

            if str(key).lower() == header_name.lower():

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

            result = getlist(
                header_name
            )

            if result:

                return [
                    str(item)
                    for item in result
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

            for key, value in multi_items():

                if str(key).lower() == header_name.lower():
                    values.append(str(value))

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

            result = get_method(
                header_name
            )

            if result is not None:

                if isinstance(result, (list, tuple)):
                    return [str(item) for item in result]

                return [str(result)]

        except Exception:
            pass

    return values


def _split_header_values(
    header: str,
) -> list[str]:
    """
    Split a Link header into individual link-values.

    Commas inside quoted parameter values and angle-bracketed
    URI references are not treated as separators.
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

            item = "".join(
                buffer
            ).strip()

            if item:
                results.append(item)

            buffer = []

            continue

        buffer.append(character)

    remaining = "".join(
        buffer
    ).strip()

    if remaining:
        results.append(remaining)

    return results


def _parse_link_header_item(
    value: str,
) -> dict[str, Any] | None:
    """Parse one HTTP Link header link-value."""

    value = value.strip()

    if not value.startswith("<"):
        return None

    closing = value.find(">")

    if closing < 0:
        return None

    target = value[1:closing].strip()

    if not target:
        return None

    remainder = value[closing + 1:]

    parameters = []

    for match in re.finditer(
        r";\s*([^;]+)",
        remainder,
    ):

        raw_parameter = match.group(1).strip()

        parameter_match = HEADER_PARAMETER_PATTERN.fullmatch(
            raw_parameter
        )

        if parameter_match:

            name = parameter_match.group(
                "name"
            ).lower()

            parameter_value = (
                parameter_match.group("quoted")
                if parameter_match.group("quoted") is not None
                else parameter_match.group("unquoted")
            )

            if parameter_value is not None:

                parameter_value = (
                    parameter_value.replace(
                        '\\"',
                        '"',
                    ).replace(
                        "\\\\",
                        "\\",
                    )
                )

                parameters.append((
                    name,
                    parameter_value,
                ))

        else:

            token = raw_parameter.split(
                "=",
                1,
            )[0].strip().lower()

            if token:
                parameters.append((token, None))

    return {
        "target": target,
        "parameters": parameters,
        "raw": value,
    }


def _parameter_values(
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
    raw_destination: str,
    language_raw: str,
    source: str,
    index: int,
    timestamp: str,
    rel: str | None = None,
    content_type: str | None = None,
    dom_path: str | None = None,
    raw_header: str | None = None,
    metadata: dict[str, Any] | None = None,
) -> HreflangDeclaration:

    language_info = inspect_language_tag(
        language_raw
    )

    destination = normalize_destination_url(
        raw_destination,
        page_url,
    )

    normalized_language = language_info[
        "normalized"
    ]

    return HreflangDeclaration(
        declaration_id=stable_id(
            "hreflang_declaration",
            page_url,
            source,
            index,
            raw_destination,
            language_raw,
        ),
        page_id=page_id,
        source_page_url=page_url,
        destination_raw=raw_destination,
        destination_url=destination,
        destination_normalized=destination,
        language_raw=language_raw,
        language_normalized=normalized_language,
        source=source,
        occurrence_index=index,
        rel=rel,
        content_type=content_type,
        dom_path=dom_path,
        raw_header=raw_header,
        is_self_reference=_same_url(
            page_url,
            destination,
        ),
        is_valid_language_tag=(
            normalized_language is not None
        ),
        is_default_language=(
            normalized_language == "x-default"
        ),
        duplicate_of_declaration_id=None,
        extraction_timestamp=timestamp,
        metadata=metadata or {},
    )


# ============================================================
# DUPLICATE DETECTION
# ============================================================

def mark_duplicate_declarations(
    declarations: list[HreflangDeclaration],
) -> list[HreflangDeclaration]:
    """
    Identify duplicate declarations without removing them.

    HTML, HTTP and sitemap declarations remain separate evidence.
    """

    first_seen = {}

    for declaration in declarations:

        key = (
            declaration.source,
            (
                declaration.language_normalized
                or declaration.language_raw
            ).casefold(),
            (
                declaration.destination_normalized
                or declaration.destination_raw
            ).casefold(),
        )

        existing = first_seen.get(
            key
        )

        if existing:

            declaration.duplicate_of_declaration_id = (
                existing.declaration_id
            )

        else:

            first_seen[key] = declaration

    return declarations


# ============================================================
# HTML EXTRACTION
# ============================================================

def extract_html_hreflang(
    html: str | bytes,
    *,
    page_url: str,
    page_id: str | None = None,
    parser: str = DEFAULT_PARSER,
) -> tuple[
    list[HreflangDeclaration],
    list[HreflangDiagnostic],
]:
    """Extract every HTML link rel=alternate hreflang declaration."""

    html_value = _extract_html(
        html
    )

    if html_value is None:
        return [], []

    soup = BeautifulSoup(
        html_value,
        parser,
    )

    declarations = []

    diagnostics = []

    index = 0

    candidates = soup.find_all(
        "link"
    )

    for tag in candidates:

        if not isinstance(tag, Tag):
            continue

        rel_tokens = [
            item.lower()
            for item in (
                tag.get("rel") or []
            )
        ]

        if "alternate" not in rel_tokens:
            continue

        if not tag.has_attr("hreflang"):
            continue

        index += 1

        raw_language = str(
            tag.get("hreflang", "")
        )

        raw_destination = str(
            tag.get("href", "")
        )

        dom_path = _safe_selector(
            tag
        )

        declaration = _make_declaration(
            page_id=page_id,
            page_url=page_url,
            raw_destination=raw_destination,
            language_raw=raw_language,
            source="html",
            index=index,
            timestamp=utc_now(),
            rel=" ".join(rel_tokens),
            content_type=tag.get("type"),
            dom_path=dom_path,
            metadata={
                "media": tag.get("media"),
                "title": tag.get("title"),
                "crossorigin": tag.get("crossorigin"),
                "referrerpolicy": tag.get("referrerpolicy"),
                "raw_attributes": dict(
                    tag.attrs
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
                        "HTML hreflang declaration has no href destination."
                    ),
                    page_id=page_id,
                    page_url=page_url,
                    source="html",
                    index=index,
                    declaration_id=declaration.declaration_id,
                    dom_path=dom_path,
                )
            )

        if not declaration.is_valid_language_tag:

            diagnostics.append(
                _make_diagnostic(
                    category="invalid_language_tag",
                    severity="warning",
                    message=(
                        "HTML hreflang declaration contains an invalid or unsupported language-tag syntax."
                    ),
                    page_id=page_id,
                    page_url=page_url,
                    source="html",
                    index=index,
                    declaration_id=declaration.declaration_id,
                    dom_path=dom_path,
                    details={
                        "raw_language": raw_language,
                    },
                )
            )

        if (
            raw_destination.strip()
            and declaration.destination_url is None
        ):

            diagnostics.append(
                _make_diagnostic(
                    category="invalid_destination_url",
                    severity="warning",
                    message=(
                        "HTML hreflang destination could not be resolved."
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

    return (
        declarations,
        diagnostics,
    )


# ============================================================
# HTTP LINK HEADER EXTRACTION
# ============================================================

def extract_http_hreflang(
    headers: Any,
    *,
    page_url: str,
    page_id: str | None = None,
) -> tuple[
    list[HreflangDeclaration],
    list[HreflangDiagnostic],
]:
    """
    Extract hreflang declarations from HTTP Link headers.

    Supports multiple Link header values and multiple
    link-values within one header.
    """

    declarations = []

    diagnostics = []

    header_values = _get_header_values(
        headers,
        "Link",
    )

    index = 0

    for header_number, header_value in enumerate(
        header_values,
        start=1,
    ):

        if len(header_value) > MAX_HEADER_LENGTH:

            diagnostics.append(
                _make_diagnostic(
                    category="http_link_header_too_large",
                    severity="warning",
                    message=(
                        "HTTP Link header exceeded the configured processing limit."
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

        link_items = _split_header_values(
            header_value
        )

        for raw_item in link_items:

            parsed = _parse_link_header_item(
                raw_item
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
                            "raw_header": raw_item,
                        },
                    )
                )

                continue

            parameters = parsed[
                "parameters"
            ]

            rel_values = _parameter_values(
                parameters,
                "rel",
            )

            hreflang_values = _parameter_values(
                parameters,
                "hreflang",
            )

            if not hreflang_values:
                continue

            # Only alternate relations represent language
            # alternatives for this extraction module.
            if not any(
                "alternate" in value.lower().split()
                for value in rel_values
            ):
                continue

            for language in hreflang_values:

                index += 1

                declaration = _make_declaration(
                    page_id=page_id,
                    page_url=page_url,
                    raw_destination=parsed["target"],
                    language_raw=language,
                    source="http",
                    index=index,
                    timestamp=utc_now(),
                    rel=" ".join(rel_values),
                    raw_header=raw_item,
                    metadata={
                        "header_number": header_number,
                        "parameters": [
                            {
                                "name": name,
                                "value": value,
                            }
                            for name, value in parameters
                        ],
                        "media": _parameter_values(
                            parameters,
                            "media",
                        ),
                        "type": _parameter_values(
                            parameters,
                            "type",
                        ),
                    },
                )

                declarations.append(
                    declaration
                )

                if not declaration.is_valid_language_tag:

                    diagnostics.append(
                        _make_diagnostic(
                            category="invalid_http_language_tag",
                            severity="warning",
                            message=(
                                "HTTP hreflang declaration contains invalid language-tag syntax."
                            ),
                            page_id=page_id,
                            page_url=page_url,
                            source="http",
                            index=index,
                            declaration_id=declaration.declaration_id,
                            details={
                                "language": language,
                            },
                        )
                    )

    return (
        declarations,
        diagnostics,
    )


# ============================================================
# SITEMAP EXTRACTION
# ============================================================

def extract_sitemap_hreflang(
    entries: Iterable[Mapping[str, Any]] | None,
    *,
    page_url: str,
    page_id: str | None = None,
) -> tuple[
    list[HreflangDeclaration],
    list[HreflangDiagnostic],
]:
    """
    Accept sitemap hreflang entries discovered elsewhere.

    Expected entry shapes:

    {
        "hreflang": "fr-FR",
        "href": "https://example.com/fr/"
    }

    Or:

    {
        "language": "fr-FR",
        "url": "https://example.com/fr/"
    }

    XML parsing and sitemap downloading belong to the
    discovery layer, not this extractor.
    """

    declarations = []

    diagnostics = []

    if entries is None:
        return declarations, diagnostics

    for index, entry in enumerate(
        entries,
        start=1,
    ):

        if not isinstance(entry, Mapping):

            diagnostics.append(
                _make_diagnostic(
                    category="invalid_sitemap_entry",
                    severity="warning",
                    message=(
                        "Sitemap hreflang entry is not a mapping."
                    ),
                    page_id=page_id,
                    page_url=page_url,
                    source="sitemap",
                    index=index,
                )
            )

            continue

        language = (
            entry.get("hreflang")
            or entry.get("language")
            or entry.get("lang")
        )

        destination = (
            entry.get("href")
            or entry.get("url")
            or entry.get("loc")
        )

        if language is None or destination is None:

            diagnostics.append(
                _make_diagnostic(
                    category="incomplete_sitemap_entry",
                    severity="warning",
                    message=(
                        "Sitemap hreflang entry is missing its language or destination."
                    ),
                    page_id=page_id,
                    page_url=page_url,
                    source="sitemap",
                    index=index,
                    details={
                        "entry": dict(entry),
                    },
                )
            )

            continue

        declarations.append(
            _make_declaration(
                page_id=page_id,
                page_url=page_url,
                raw_destination=str(destination),
                language_raw=str(language),
                source="sitemap",
                index=index,
                timestamp=utc_now(),
                metadata={
                    "sitemap_entry": dict(entry),
                },
            )
        )

    return (
        declarations,
        diagnostics,
    )


# ============================================================
# DESTINATION OBSERVATIONS
# ============================================================

def _destination_observation(
    observations: Mapping[str, Any] | None,
    destination_url: str,
) -> dict[str, Any]:

    if not observations:
        return {}

    direct = observations.get(
        destination_url
    )

    if direct is not None:

        if isinstance(direct, Mapping):
            return dict(direct)

    for key, value in observations.items():

        if _same_url(
            str(key),
            destination_url,
        ):

            if isinstance(value, Mapping):
                return dict(value)

    return {}


# ============================================================
# PER-PAGE SUMMARY
# ============================================================

def build_hreflang_summary(
    declarations: list[HreflangDeclaration],
    diagnostics: list[HreflangDiagnostic],
) -> dict[str, Any]:

    languages = [
        item.language_normalized
        for item in declarations
        if item.language_normalized
    ]

    destination_counts = Counter(
        (
            item.language_normalized,
            item.destination_normalized,
        )
        for item in declarations
    )

    language_targets = defaultdict(set)

    for declaration in declarations:

        if declaration.language_normalized:

            language_targets[
                declaration.language_normalized
            ].add(
                declaration.destination_normalized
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
        "sitemap_declarations": sum(
            item.source == "sitemap"
            for item in declarations
        ),
        "unique_languages": len(
            set(languages)
        ),
        "languages": sorted(
            set(languages)
        ),
        "x_default_count": sum(
            item.is_default_language
            for item in declarations
        ),
        "self_reference_count": sum(
            item.is_self_reference
            for item in declarations
        ),
        "invalid_language_count": sum(
            not item.is_valid_language_tag
            for item in declarations
        ),
        "duplicate_declaration_count": sum(
            item.duplicate_of_declaration_id is not None
            for item in declarations
        ),
        "conflicting_language_count": sum(
            len(targets) > 1
            for targets in language_targets.values()
        ),
        "diagnostic_count": len(diagnostics),
        "diagnostic_categories": dict(
            Counter(
                item.category
                for item in diagnostics
            )
        ),
        "language_target_counts": {
            language: len(targets)
            for language, targets in language_targets.items()
        },
        "repeated_declaration_counts": {
            f"{language}|{destination}": count
            for (language, destination), count
            in destination_counts.items()
            if count > 1
        },
    }


# ============================================================
# MAIN EXTRACTOR
# ============================================================

class HreflangExtractor:
    """
    Extract HTML, HTTP and supplied sitemap hreflang evidence.

    One extractor instance can process many pages.
    Cross-page return-link analysis is performed separately
    after the relevant pages have been extracted.
    """

    def __init__(
        self,
        *,
        parser: str = DEFAULT_PARSER,
    ) -> None:

        if not isinstance(parser, str) or not parser.strip():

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
        sitemap_entries: Iterable[Mapping[str, Any]] | None = None,
        final_url: str | None = None,
    ) -> HreflangExtractionResult:
        """
        Extract hreflang observations for one page.

        Inputs:
        - page_url: Original requested URL.
        - page_id: Optional stable page identifier.
        - html: Source HTML.
        - response: Optional fetcher response object.
        - headers: HTTP response headers.
        - sitemap_entries: Previously discovered sitemap alternates.
        - final_url: Final response URL after redirects.

        Response objects may expose:
        - headers
        - html
        - body
        - content
        - text
        - url
        """

        if not isinstance(page_url, str) or not page_url.strip():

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
                    "url",
                    "final_url",
                )

        effective_page_url = (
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

        sitemap_available = (
            sitemap_entries is not None
        )

        # ----------------------------------------------------
        # HTML declarations
        # ----------------------------------------------------

        if html_available:

            (
                html_declarations,
                html_diagnostics,
            ) = extract_html_hreflang(
                html_value,
                page_url=effective_page_url,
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
        # HTTP declarations
        # ----------------------------------------------------

        if headers_available:

            (
                http_declarations,
                http_diagnostics,
            ) = extract_http_hreflang(
                headers,
                page_url=effective_page_url,
                page_id=page_id,
            )

            declarations.extend(
                http_declarations
            )

            diagnostics.extend(
                http_diagnostics
            )

        # ----------------------------------------------------
        # Sitemap declarations
        # ----------------------------------------------------

        if sitemap_available:

            (
                sitemap_declarations,
                sitemap_diagnostics,
            ) = extract_sitemap_hreflang(
                sitemap_entries,
                page_url=effective_page_url,
                page_id=page_id,
            )

            declarations.extend(
                sitemap_declarations
            )

            diagnostics.extend(
                sitemap_diagnostics
            )

        # ----------------------------------------------------
        # Duplicate observations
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
                            "Duplicate hreflang declaration detected."
                        ),
                        page_id=page_id,
                        page_url=effective_page_url,
                        source=declaration.source,
                        index=declaration.occurrence_index,
                        declaration_id=declaration.declaration_id,
                        dom_path=declaration.dom_path,
                        details={
                            "duplicate_of": (
                                declaration.duplicate_of_declaration_id
                            ),
                            "language": (
                                declaration.language_normalized
                            ),
                            "destination": (
                                declaration.destination_normalized
                            ),
                        },
                    )
                )

        # ----------------------------------------------------
        # Self-reference diagnostics
        # ----------------------------------------------------

        for declaration in declarations:

            if declaration.is_self_reference:

                diagnostics.append(
                    _make_diagnostic(
                        category="self_reference",
                        severity="info",
                        message=(
                            "Hreflang declaration points to the current page."
                        ),
                        page_id=page_id,
                        page_url=effective_page_url,
                        source=declaration.source,
                        index=declaration.occurrence_index,
                        declaration_id=declaration.declaration_id,
                        dom_path=declaration.dom_path,
                    )
                )

        # ----------------------------------------------------
        # Conflicting declarations
        # ----------------------------------------------------

        targets_by_language = defaultdict(set)

        for declaration in declarations:

            if (
                declaration.language_normalized
                and declaration.destination_normalized
            ):

                targets_by_language[
                    (
                        declaration.source,
                        declaration.language_normalized,
                    )
                ].add(
                    declaration.destination_normalized
                )

        for (source, language), targets in targets_by_language.items():

            if len(targets) > 1:

                diagnostics.append(
                    _make_diagnostic(
                        category="conflicting_language_targets",
                        severity="warning",
                        message=(
                            "The same language has multiple different hreflang destinations."
                        ),
                        page_id=page_id,
                        page_url=effective_page_url,
                        source=source,
                        index=len(diagnostics) + 1,
                        details={
                            "language": language,
                            "targets": sorted(targets),
                        },
                    )
                )

        # ----------------------------------------------------
        # HTML / HTTP comparison
        # ----------------------------------------------------

        html_pairs = {
            (
                item.language_normalized,
                item.destination_normalized,
            )
            for item in declarations
            if item.source == "html"
        }

        http_pairs = {
            (
                item.language_normalized,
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
                        category="html_http_declaration_difference",
                        severity="info",
                        message=(
                            "HTML and HTTP hreflang declarations do not contain identical language-target pairs."
                        ),
                        page_id=page_id,
                        page_url=effective_page_url,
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
        # Diagnostics limits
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
                        "Hreflang diagnostic safety limit was reached."
                    ),
                    page_id=page_id,
                    page_url=effective_page_url,
                    source="combined",
                    index=MAX_DIAGNOSTICS,
                    details={
                        "omitted_diagnostics": omitted,
                        "limit": MAX_DIAGNOSTICS,
                    },
                )
            )

        # ----------------------------------------------------
        # Per-page relationships
        # ----------------------------------------------------

        relationships = build_page_relationships(
            declarations,
            page_id=page_id,
            page_url=effective_page_url,
        )

        # ----------------------------------------------------
        # Summary and status
        # ----------------------------------------------------

        summary = build_hreflang_summary(
            declarations,
            diagnostics,
        )

        has_errors = any(
            item.severity == "error"
            for item in diagnostics
        )

        if has_errors:

            extraction_status = "partial"

        elif not (
            html_available
            or headers_available
            or sitemap_available
        ):

            extraction_status = "partial"

        elif diagnostics:

            extraction_status = "complete_with_diagnostics"

        else:

            extraction_status = "complete"

        return HreflangExtractionResult(
            page_id=page_id,
            page_url=page_url,
            final_url=effective_page_url,
            extracted_at=timestamp,
            declarations=declarations,
            relationships=relationships,
            diagnostics=diagnostics,
            summary=summary,
            html_available=html_available,
            http_headers_available=headers_available,
            sitemap_data_available=sitemap_available,
            extraction_status=extraction_status,
        )


# ============================================================
# PAGE RELATIONSHIPS
# ============================================================

def build_page_relationships(
    declarations: list[HreflangDeclaration],
    *,
    page_id: str | None,
    page_url: str,
    destination_observations: Mapping[str, Any] | None = None,
) -> list[HreflangRelationship]:
    """
    Build language-destination relationships for one page.

    This does not establish reciprocal relationships.
    Reciprocal validation requires multiple crawled pages.
    """

    grouped = defaultdict(list)

    for declaration in declarations:

        if not declaration.destination_normalized:
            continue

        if not declaration.language_normalized:
            continue

        grouped[
            (
                declaration.language_normalized,
                declaration.destination_normalized,
                declaration.source,
            )
        ].append(
            declaration
        )

    relationships = []

    for (
        language,
        destination,
        source,
    ), group in grouped.items():

        observation = _destination_observation(
            destination_observations,
            destination,
        )

        declaration_ids = [
            item.declaration_id
            for item in group
        ]

        relationships.append(
            HreflangRelationship(
                relationship_id=stable_id(
                    "hreflang_relationship",
                    page_url,
                    language,
                    destination,
                    source,
                ),
                source_page_id=page_id,
                source_page_url=page_url,
                destination_url=destination,
                language=language,
                source=source,
                declaration_ids=declaration_ids,
                is_self_reference=any(
                    item.is_self_reference
                    for item in group
                ),
                has_duplicate_declarations=(
                    len(group) > 1
                ),
                has_conflicting_targets=False,
                return_link_status="not_checked",
                return_declaration_ids=[],
                destination_status=observation.get(
                    "status"
                ),
                destination_final_url=observation.get(
                    "final_url"
                ),
                destination_canonical=observation.get(
                    "canonical"
                ),
                destination_indexability=observation.get(
                    "indexability"
                ),
                extraction_timestamp=utc_now(),
                metadata={
                    "declaration_count": len(group),
                    "sources": sorted({
                        item.source
                        for item in group
                    }),
                },
            )
        )

    return relationships


# ============================================================
# CROSS-PAGE RETURN-LINK ANALYSIS
# ============================================================

def analyze_hreflang_relationships(
    page_results: Sequence[HreflangExtractionResult],
    *,
    destination_observations: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """
    Analyze hreflang relationships across crawled pages.

    A return link exists when destination page B declares
    the original source page A using the language associated
    with A.

    A return link is considered observed if any supported
    declaration source points back to A.

    All original declarations remain unchanged.
    """

    page_lookup = {}

    for result in page_results:

        page_lookup[
            _url_identity(
                result.final_url or result.page_url
            )
        ] = result

        page_lookup[
            _url_identity(
                result.page_url
            )
        ] = result

    all_relationships = []

    diagnostics = []

    for result in page_results:

        source_url = (
            result.final_url
            or result.page_url
        )

        for declaration in result.declarations:

            destination = (
                declaration.destination_normalized
            )

            language = (
                declaration.language_normalized
            )

            if not destination or not language:
                continue

            if declaration.is_self_reference:
                continue

            destination_key = _url_identity(
                destination
            )

            target_result = page_lookup.get(
                destination_key
            )

            return_ids = []

            return_status = "not_crawled"

            if target_result is not None:

                target_url = (
                    target_result.final_url
                    or target_result.page_url
                )

                return_declarations = [
                    item
                    for item in target_result.declarations
                    if (
                        item.destination_normalized
                        and _same_url(
                            item.destination_normalized,
                            source_url,
                        )
                    )
                ]

                return_ids = [
                    item.declaration_id
                    for item in return_declarations
                ]

                if return_ids:

                    return_status = "present"

                else:

                    return_status = "missing"

                    diagnostics.append(
                        _make_diagnostic(
                            category="missing_return_link",
                            severity="warning",
                            message=(
                                "The hreflang destination does not declare a return link to the source page."
                            ),
                            page_id=result.page_id,
                            page_url=source_url,
                            source=declaration.source,
                            index=declaration.occurrence_index,
                            declaration_id=declaration.declaration_id,
                            details={
                                "destination": destination,
                                "language": language,
                                "destination_page_url": target_url,
                            },
                        )
                    )

            observation = _destination_observation(
                destination_observations,
                destination,
            )

            all_relationships.append(
                HreflangRelationship(
                    relationship_id=stable_id(
                        "hreflang_cross_relationship",
                        source_url,
                        destination,
                        language,
                        declaration.source,
                    ),
                    source_page_id=result.page_id,
                    source_page_url=source_url,
                    destination_url=destination,
                    language=language,
                    source=declaration.source,
                    declaration_ids=[
                        declaration.declaration_id
                    ],
                    is_self_reference=False,
                    has_duplicate_declarations=(
                        declaration.duplicate_of_declaration_id
                        is not None
                    ),
                    has_conflicting_targets=False,
                    return_link_status=return_status,
                    return_declaration_ids=return_ids,
                    destination_status=observation.get(
                        "status"
                    ),
                    destination_final_url=observation.get(
                        "final_url"
                    ),
                    destination_canonical=observation.get(
                        "canonical"
                    ),
                    destination_indexability=observation.get(
                        "indexability"
                    ),
                    extraction_timestamp=utc_now(),
                    metadata={
                        "destination_was_crawled": (
                            target_result is not None
                        ),
                    },
                )
            )

    return {
        "relationships": all_relationships,
        "diagnostics": diagnostics,
        "summary": {
            "pages_analyzed": len(page_results),
            "relationships_analyzed": len(all_relationships),
            "return_links_present": sum(
                item.return_link_status == "present"
                for item in all_relationships
            ),
            "return_links_missing": sum(
                item.return_link_status == "missing"
                for item in all_relationships
            ),
            "destinations_not_crawled": sum(
                item.return_link_status == "not_crawled"
                for item in all_relationships
            ),
            "diagnostic_count": len(diagnostics),
        },
    }


# ============================================================
# HTML / HTTP / SITEMAP CONVENIENCE FUNCTIONS
# ============================================================

def extract_page_hreflang(
    *,
    page_url: str,
    page_id: str | None = None,
    html: str | bytes | None = None,
    response: Any = None,
    headers: Any = None,
    sitemap_entries: Iterable[Mapping[str, Any]] | None = None,
    final_url: str | None = None,
    parser: str = DEFAULT_PARSER,
) -> HreflangExtractionResult:

    extractor = HreflangExtractor(
        parser=parser
    )

    return extractor.extract(
        page_url=page_url,
        page_id=page_id,
        html=html,
        response=response,
        headers=headers,
        sitemap_entries=sitemap_entries,
        final_url=final_url,
    )


def extract_hreflang_from_html(
    html: str | bytes,
    *,
    page_url: str,
    page_id: str | None = None,
    parser: str = DEFAULT_PARSER,
) -> tuple[
    list[HreflangDeclaration],
    list[HreflangDiagnostic],
]:

    return extract_html_hreflang(
        html,
        page_url=page_url,
        page_id=page_id,
        parser=parser,
    )


def extract_hreflang_from_headers(
    headers: Any,
    *,
    page_url: str,
    page_id: str | None = None,
) -> tuple[
    list[HreflangDeclaration],
    list[HreflangDiagnostic],
]:

    return extract_http_hreflang(
        headers,
        page_url=page_url,
        page_id=page_id,
    )


def hreflang_result_to_dict(
    result: HreflangExtractionResult,
) -> dict[str, Any]:

    return result.to_dict()


# ============================================================
# PUBLIC EXPORTS
# ============================================================

__all__ = [
    "HreflangDeclaration",
    "HreflangRelationship",
    "HreflangDiagnostic",
    "HreflangExtractionResult",
    "HreflangExtractor",
    "normalize_destination_url",
    "normalize_language_tag",
    "inspect_language_tag",
    "extract_html_hreflang",
    "extract_http_hreflang",
    "extract_sitemap_hreflang",
    "extract_hreflang_from_html",
    "extract_hreflang_from_headers",
    "extract_page_hreflang",
    "build_page_relationships",
    "analyze_hreflang_relationships",
    "build_hreflang_summary",
    "mark_duplicate_declarations",
    "hreflang_result_to_dict",
    "stable_id",
    "utc_now",
]
