
"""
SEO Auditor - Technical SEO Extraction

File: extraction/technical.py
Module: F026

Responsibilities:
- Extract HTTP response and page-level technical signals.
- Preserve all HTML canonical declarations.
- Preserve HTTP Link canonical declarations.
- Extract generic and bot-specific robots directives.
- Extract X-Robots-Tag response headers.
- Capture charset and viewport declarations.
- Capture HTML language and direction attributes.
- Extract base URL and meta refresh declarations.
- Capture technical metadata.
- Compare source HTML with rendered HTML.
- Preserve duplicate, empty, malformed and conflicting values.
- Produce structured extraction diagnostics.

Integration:
- F023 crawler/fetcher.py supplies HTTP response evidence.
- F025 crawler/renderer.py supplies rendered DOM.
- F039 analysis/diagnostics.py handles wider crawl diagnostics.
- F040 analysis/indexability.py evaluates indexability.
- F041 analysis/canonicals.py analyzes canonical relationships.

Important:
This module extracts evidence. It does not decide whether
a page is indexable or whether a canonical target is correct.

Python: 3.11+
HTML parser: BeautifulSoup
External dependency: beautifulsoup4 (already planned).
"""

from __future__ import annotations

import re

from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from typing import Any, Mapping
from urllib.parse import urljoin, urlsplit

from bs4 import BeautifulSoup, Tag


# ============================================================
# CONSTANTS
# ============================================================

HTTP_SCHEMES = frozenset({
    "http",
    "https",
})

CANONICAL_REL = "canonical"

DEFAULT_USER_AGENT = "SEO-Auditor"

KNOWN_ROBOTS_DIRECTIVES = frozenset({
    "all",
    "none",
    "index",
    "noindex",
    "follow",
    "nofollow",
    "noarchive",
    "nosnippet",
    "noimageindex",
    "notranslate",
    "noodp",
    "noydir",
    "indexifembedded",
    "unavailable_after",
    "max-snippet",
    "max-image-preview",
    "max-video-preview",
    "max-video-preview",
})

TECHNICAL_META_NAMES = frozenset({
    "generator",
    "author",
    "referrer",
    "theme-color",
    "color-scheme",
    "format-detection",
    "application-name",
    "apple-mobile-web-app-capable",
    "apple-mobile-web-app-status-bar-style",
    "mobile-web-app-capable",
    "msapplication-tilecolor",
    "msapplication-config",
})

HTTP_TECHNICAL_HEADERS = frozenset({
    "content-type",
    "content-language",
    "content-encoding",
    "content-length",
    "last-modified",
    "etag",
    "cache-control",
    "expires",
    "vary",
    "date",
    "age",
    "server",
    "x-powered-by",
    "x-ua-compatible",
    "refresh",
    "link",
    "x-robots-tag",
})


# ============================================================
# GENERAL HELPERS
# ============================================================

def utc_now() -> str:
    """Return an ISO-8601 UTC timestamp."""

    return datetime.now(timezone.utc).isoformat()


def normalize_whitespace(value: str) -> str:
    """Normalize whitespace without changing the raw value."""

    return " ".join(value.split())


def _get_value(
    obj: Any,
    *names: str,
    default: Any = None,
) -> Any:
    """Read a value from a dictionary or object."""

    if isinstance(obj, Mapping):

        for name in names:

            if name in obj:
                return obj[name]

    if obj is not None:

        for name in names:

            if hasattr(obj, name):

                return getattr(obj, name)

    return default


def _as_list(value: Any) -> list[Any]:
    """Convert a scalar or iterable into a list."""

    if value is None:
        return []

    if isinstance(value, (str, bytes)):
        return [value]

    if isinstance(value, (list, tuple)):
        return list(value)

    try:
        return list(value)
    except TypeError:
        return [value]


def _string(value: Any) -> str | None:
    """Convert a value into a string without inventing data."""

    if value is None:
        return None

    if isinstance(value, bytes):

        return value.decode(
            "utf-8",
            errors="replace",
        )

    return str(value)


def _normalize_host(url: str) -> str | None:
    """Return a normalized host and optional non-default port."""

    try:

        parsed = urlsplit(url)

        hostname = parsed.hostname

        if not hostname:
            return None

        hostname = hostname.lower().rstrip(".")

        port = parsed.port

        default_port = (
            443
            if parsed.scheme.lower() == "https"
            else 80
        )

        if port is not None and port != default_port:

            return f"{hostname}:{port}"

        return hostname

    except ValueError:

        return None


def _validate_http_url(url: str) -> bool:
    """Check whether a URL is a valid absolute HTTP(S) URL."""

    if not isinstance(url, str) or not url:
        return False

    # Reject whitespace and control characters before parsing.
    # urllib.parse may otherwise silently strip some characters.
    if any(
        character.isspace()
        or ord(character) < 0x20
        or ord(character) == 0x7F
        for character in url
    ):
        return False

    try:

        parsed = urlsplit(url)

        return (
            parsed.scheme.lower() in HTTP_SCHEMES
            and bool(parsed.hostname)
            and parsed.username is None
            and parsed.password is None
            and parsed.port != 0
        )

    except (ValueError, TypeError):

        return False


def _resolve_url(
    raw_url: str | None,
    base_url: str | None,
) -> str | None:
    """Resolve a relative URL without discarding its raw value."""

    if raw_url is None or not raw_url.strip():
        return None

    value = raw_url.strip()

    try:

        if base_url:

            return urljoin(base_url, value)

        if _validate_http_url(value):

            return value

        return None

    except (ValueError, TypeError):

        return None


def _is_external(
    target_url: str | None,
    page_url: str | None,
) -> bool | None:
    """Compare target and page hosts."""

    if not target_url or not page_url:
        return None

    target_host = _normalize_host(target_url)

    page_host = _normalize_host(page_url)

    if target_host is None or page_host is None:
        return None

    return target_host != page_host


def _attribute_value(
    tag: Tag,
    attribute: str,
) -> str | None:
    """Retrieve an HTML attribute as a string."""

    value = tag.get(attribute)

    if value is None:
        return None

    if isinstance(value, list):

        return " ".join(
            str(item)
            for item in value
        )

    return str(value)


def _extract_html(
    value: Any,
) -> str | None:
    """Accept HTML strings, bytes or response/render objects."""

    if value is None:
        return None

    if isinstance(value, str):
        return value

    if isinstance(value, bytes):

        return value.decode(
            "utf-8",
            errors="replace",
        )

    body_text = _get_value(
        value,
        "body_text",
        "rendered_html",
        "html",
        "text",
    )

    if isinstance(body_text, str):
        return body_text

    body = _get_value(
        value,
        "body",
        "content",
    )

    if isinstance(body, bytes):

        return body.decode(
            "utf-8",
            errors="replace",
        )

    if isinstance(body, str):
        return body

    return None


# ============================================================
# DATA MODELS
# ============================================================

@dataclass(slots=True)
class ExtractionDiagnostic:
    """A technical extraction warning or error."""

    category: str

    message: str

    source: str = "source_html"

    field_name: str | None = None

    occurrence: int | None = None

    timestamp: str = field(default_factory=utc_now)

    details: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(slots=True)
class CanonicalDeclaration:
    """One canonical declaration from HTML or HTTP headers."""

    source: str

    occurrence: int

    raw_href: str | None

    resolved_href: str | None

    rel: list[str] = field(default_factory=list)

    raw_header: str | None = None

    status: str = "unknown"

    is_external: bool | None = None

    attributes: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(slots=True)
class RobotsDirective:
    """One robots directive declaration."""

    source: str

    occurrence: int

    user_agent: str

    raw_value: str

    directives: list[str]

    effective_tokens: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(slots=True)
class TechnicalAttribute:
    """One occurrence of a technical HTML or HTTP attribute."""

    name: str

    value: str | None

    source: str

    occurrence: int

    element: str | None = None

    attribute_name: str | None = None

    normalized_value: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(slots=True)
class MetaRefreshDeclaration:
    """One meta refresh declaration."""

    occurrence: int

    raw_content: str | None

    delay_seconds: float | None

    raw_target: str | None

    resolved_target: str | None

    status: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(slots=True)
class HTTPTechnicalSignals:
    """HTTP response evidence relevant to technical SEO."""

    requested_url: str | None = None

    final_url: str | None = None

    status_code: int | None = None

    reason_phrase: str | None = None

    content_type: str | None = None

    content_encoding: str | None = None

    content_length_header: int | None = None

    response_bytes: int | None = None

    protocol: str | None = None

    redirect_count: int = 0

    redirect_chain: list[Any] = field(default_factory=list)

    headers: dict[str, list[str]] = field(default_factory=dict)

    last_modified: list[str] = field(default_factory=list)

    etag: list[str] = field(default_factory=list)

    cache_control: list[str] = field(default_factory=list)

    expires: list[str] = field(default_factory=list)

    vary: list[str] = field(default_factory=list)

    content_language: list[str] = field(default_factory=list)

    server: list[str] = field(default_factory=list)

    x_powered_by: list[str] = field(default_factory=list)

    refresh: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(slots=True)
class TechnicalHTMLSignals:
    """Technical declarations found in one HTML representation."""

    source: str

    html_available: bool

    html_bytes: int = 0

    doctype: str | None = None

    html_lang: list[str] = field(default_factory=list)

    html_dir: list[str] = field(default_factory=list)

    charset: list[str] = field(default_factory=list)

    viewport: list[str] = field(default_factory=list)

    content_language: list[str] = field(default_factory=list)

    base_href: list[str] = field(default_factory=list)

    canonical_declarations: list[CanonicalDeclaration] = field(
        default_factory=list
    )

    robots_directives: list[RobotsDirective] = field(
        default_factory=list
    )

    meta_refresh: list[MetaRefreshDeclaration] = field(
        default_factory=list
    )

    technical_metadata: list[TechnicalAttribute] = field(
        default_factory=list
    )

    technical_attributes: list[TechnicalAttribute] = field(
        default_factory=list
    )

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(slots=True)
class TechnicalPageData:
    """
    Complete technical extraction result for one page.

    Source HTML and rendered DOM remain separate.

    Raw observations are retained. No indexability conclusion
    is calculated by this module.
    """

    page_url: str

    requested_url: str | None

    final_url: str | None

    extracted_at: str

    http: HTTPTechnicalSignals

    source_html: TechnicalHTMLSignals

    rendered_html: TechnicalHTMLSignals | None = None

    http_robots_directives: list[RobotsDirective] = field(
        default_factory=list
    )

    robots_permission: Any = None

    canonical_declarations: list[CanonicalDeclaration] = field(
        default_factory=list
    )

    all_robots_directives: list[RobotsDirective] = field(
        default_factory=list
    )

    source_rendered_differences: dict[str, Any] = field(
        default_factory=dict
    )

    diagnostics: list[ExtractionDiagnostic] = field(
        default_factory=list
    )

    extraction_status: str = "complete"

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


# ============================================================
# HTTP HEADER EXTRACTION
# ============================================================

def _extract_header_items(
    response: Any,
) -> list[tuple[str, str]]:
    """
    Preserve repeated HTTP response headers.

    FetchResult.header_items is preferred because a dictionary
    cannot preserve duplicate header names.
    """

    if response is None:
        return []

    header_items = _get_value(
        response,
        "header_items",
        "raw_headers",
    )

    if header_items:

        output = []

        for item in header_items:

            if (
                isinstance(item, (list, tuple))
                and len(item) >= 2
            ):

                output.append((
                    _string(item[0]) or "",
                    _string(item[1]) or "",
                ))

        if output:
            return output

    headers = _get_value(
        response,
        "response_headers",
        "headers",
    )

    if headers is None:
        return []

    if isinstance(headers, Mapping):

        output = []

        for key, value in headers.items():

            for item in _as_list(value):

                output.append((
                    str(key),
                    _string(item) or "",
                ))

        return output

    return []


def _header_values(
    header_items: list[tuple[str, str]],
) -> dict[str, list[str]]:
    """Group response headers case-insensitively."""

    output: dict[str, list[str]] = {}

    for name, value in header_items:

        key = name.strip().lower()

        output.setdefault(key, []).append(value)

    return output


def extract_http_signals(
    response: Any,
) -> HTTPTechnicalSignals:
    """Extract HTTP-level technical signals from F023 evidence."""

    header_items = _extract_header_items(response)

    headers = _header_values(header_items)

    requested_url = _string(
        _get_value(
            response,
            "requested_url",
        )
    )

    final_url = _string(
        _get_value(
            response,
            "final_url",
            "url",
            default=requested_url,
        )
    )

    status = _get_value(
        response,
        "status_code",
        "status",
    )

    try:

        status = int(status) if status is not None else None

    except (ValueError, TypeError):

        status = None

    reason = _string(
        _get_value(
            response,
            "reason_phrase",
            "reason",
        )
    )

    content_type = _string(
        _get_value(
            response,
            "content_type",
        )
    )

    if not content_type:

        values = headers.get("content-type", [])

        content_type = values[0] if values else None

    content_encoding = _string(
        _get_value(
            response,
            "content_encoding",
        )
    )

    if not content_encoding:

        values = headers.get("content-encoding", [])

        content_encoding = values[0] if values else None

    content_length = _get_value(
        response,
        "content_length_header",
    )

    if content_length is None:

        values = headers.get("content-length", [])

        if values:

            try:

                content_length = int(values[0])

            except ValueError:

                content_length = None

    response_bytes = _get_value(
        response,
        "response_bytes",
    )

    protocol = _string(
        _get_value(
            response,
            "protocol",
        )
    )

    redirect_chain = _as_list(
        _get_value(
            response,
            "redirect_chain",
            default=[],
        )
    )

    redirect_count = _get_value(
        response,
        "redirect_count",
        default=len(redirect_chain),
    )

    try:

        redirect_count = int(redirect_count)

    except (TypeError, ValueError):

        redirect_count = len(redirect_chain)

    return HTTPTechnicalSignals(
        requested_url=requested_url,
        final_url=final_url,
        status_code=status,
        reason_phrase=reason,
        content_type=content_type,
        content_encoding=content_encoding,
        content_length_header=content_length,
        response_bytes=response_bytes,
        protocol=protocol,
        redirect_count=redirect_count,
        redirect_chain=redirect_chain,
        headers=headers,
        last_modified=headers.get("last-modified", []),
        etag=headers.get("etag", []),
        cache_control=headers.get("cache-control", []),
        expires=headers.get("expires", []),
        vary=headers.get("vary", []),
        content_language=headers.get("content-language", []),
        server=headers.get("server", []),
        x_powered_by=headers.get("x-powered-by", []),
        refresh=headers.get("refresh", []),
    )


# ============================================================
# CANONICAL DECLARATION EXTRACTION
# ============================================================

def _canonical_status(
    raw_href: str | None,
    resolved_href: str | None,
) -> str:
    """Classify one canonical declaration without judging its target."""

    if raw_href is None:

        return "missing_href"

    if not raw_href.strip():

        return "empty"

    if resolved_href is None:

        return "malformed"

    if not _validate_http_url(resolved_href):

        return "malformed"

    return "valid"


def _extract_html_canonicals(
    soup: BeautifulSoup,
    *,
    page_url: str | None,
    base_url: str | None,
    source: str,
) -> list[CanonicalDeclaration]:
    """Extract every HTML link canonical occurrence."""

    declarations = []

    occurrence = 0

    for tag in soup.find_all("link"):

        rel_value = tag.get("rel")

        rel_tokens = [
            str(token).strip().lower()
            for token in _as_list(rel_value)
            if str(token).strip()
        ]

        if CANONICAL_REL not in rel_tokens:

            continue

        occurrence += 1

        raw_href = _attribute_value(
            tag,
            "href",
        )

        resolved = _resolve_url(
            raw_href,
            base_url or page_url,
        )

        declarations.append(
            CanonicalDeclaration(
                source=source,
                occurrence=occurrence,
                raw_href=raw_href,
                resolved_href=resolved,
                rel=rel_tokens,
                status=_canonical_status(
                    raw_href,
                    resolved,
                ),
                is_external=_is_external(
                    resolved,
                    page_url,
                ),
                attributes={
                    "media": _attribute_value(tag, "media"),
                    "hreflang": _attribute_value(tag, "hreflang"),
                    "type": _attribute_value(tag, "type"),
                    "title": _attribute_value(tag, "title"),
                    "referrerpolicy": _attribute_value(
                        tag,
                        "referrerpolicy",
                    ),
                },
            )
        )

    return declarations


def _split_http_link_values(
    value: str,
) -> list[str]:
    """
    Split HTTP Link header values outside quoted strings
    and angle-bracket URL sections.
    """

    results = []

    buffer = []

    in_angle = False

    in_quote = False

    escaped = False

    for character in value:

        if escaped:

            buffer.append(character)

            escaped = False

            continue

        if character == "\\" and in_quote:

            buffer.append(character)

            escaped = True

            continue

        if character == '"' and not in_angle:

            in_quote = not in_quote

        elif character == "<" and not in_quote:

            in_angle = True

        elif character == ">" and not in_quote:

            in_angle = False

        if character == "," and not in_angle and not in_quote:

            part = "".join(buffer).strip()

            if part:

                results.append(part)

            buffer = []

            continue

        buffer.append(character)

    final = "".join(buffer).strip()

    if final:

        results.append(final)

    return results


def _parse_link_header(
    value: str,
) -> tuple[str | None, list[str], dict[str, str]]:
    """Parse one HTTP Link header declaration."""

    match = re.match(
        r"\s*<([^>]*)>\s*(.*)$",
        value,
    )

    if not match:

        return None, [], {}

    raw_href = match.group(1)

    parameter_text = match.group(2)

    parameters: dict[str, str] = {}

    for part in re.split(
        r';(?=(?:[^"]*"[^"]*")*[^"]*$)',
        parameter_text,
    ):

        part = part.strip()

        if not part:

            continue

        if "=" in part:

            key, parameter_value = part.split("=", 1)

            parameters[key.strip().lower()] = (
                parameter_value.strip().strip('"')
            )

        else:

            parameters[part.lower()] = ""

    rel_tokens = [
        token.lower()
        for token in parameters.get(
            "rel",
            "",
        ).split()
        if token
    ]

    return raw_href, rel_tokens, parameters


def _extract_http_canonicals(
    http: HTTPTechnicalSignals,
    *,
    page_url: str | None,
) -> list[CanonicalDeclaration]:
    """Extract canonical relationships from HTTP Link headers."""

    declarations = []

    occurrence = 0

    for header_value in http.headers.get("link", []):

        for item in _split_http_link_values(header_value):

            raw_href, rel_tokens, parameters = (
                _parse_link_header(item)
            )

            if CANONICAL_REL not in rel_tokens:

                continue

            occurrence += 1

            resolved = _resolve_url(
                raw_href,
                page_url,
            )

            declarations.append(
                CanonicalDeclaration(
                    source="http_link_header",
                    occurrence=occurrence,
                    raw_href=raw_href,
                    resolved_href=resolved,
                    rel=rel_tokens,
                    raw_header=header_value,
                    status=_canonical_status(
                        raw_href,
                        resolved,
                    ),
                    is_external=_is_external(
                        resolved,
                        page_url,
                    ),
                    attributes=parameters,
                )
            )

    return declarations


# ============================================================
# ROBOTS DIRECTIVE EXTRACTION
# ============================================================

def _parse_robots_tokens(
    raw_value: str,
) -> tuple[list[str], list[str]]:
    """
    Parse robots directives while preserving their raw value.

    'none' and 'all' remain visible as observed tokens.
    Effective tokens are supplied separately.
    """

    directives = []

    for part in re.split(
        r"[,;]",
        raw_value,
    ):

        token = part.strip().lower()

        if token:

            directives.append(token)

    effective = []

    for token in directives:

        if token == "none":

            effective.extend([
                "noindex",
                "nofollow",
            ])

        elif token == "all":

            effective.extend([
                "index",
                "follow",
            ])

        else:

            effective.append(token)

    return directives, list(dict.fromkeys(effective))


def _extract_meta_robots(
    soup: BeautifulSoup,
    *,
    source: str,
) -> list[RobotsDirective]:
    """Extract generic and bot-specific meta robots declarations."""

    output = []

    occurrence = 0

    for tag in soup.find_all("meta"):

        name = (
            _attribute_value(tag, "name")
            or _attribute_value(tag, "http-equiv")
        )

        if not name:

            continue

        user_agent = name.strip().lower()

        # Generic robots and bot-specific directives.
        if not re.fullmatch(
            r"[a-z0-9_-]+",
            user_agent,
        ):

            continue

        content = _attribute_value(
            tag,
            "content",
        )

        if content is None:

            continue

        if user_agent not in {
            "robots",
            "googlebot",
            "googlebot-news",
            "googlebot-image",
            "googlebot-video",
            "bingbot",
            "slurp",
            "duckduckbot",
            "yandex",
            "yandexbot",
            "baiduspider",
            "applebot",
        }:

            # Preserve custom crawler names when the content
            # clearly contains a recognized robots directive.
            possible_tokens, _ = _parse_robots_tokens(
                content
            )

            if not any(
                token.split(":", 1)[0]
                in KNOWN_ROBOTS_DIRECTIVES
                for token in possible_tokens
            ):

                continue

        occurrence += 1

        directives, effective = _parse_robots_tokens(
            content
        )

        output.append(
            RobotsDirective(
                source=source,
                occurrence=occurrence,
                user_agent=user_agent,
                raw_value=content,
                directives=directives,
                effective_tokens=effective,
            )
        )

    return output


def _extract_x_robots_headers(
    http: HTTPTechnicalSignals,
) -> list[RobotsDirective]:
    """Extract every X-Robots-Tag header occurrence."""

    output = []

    occurrence = 0

    for header_value in http.headers.get(
        "x-robots-tag",
        [],
    ):

        value = header_value.strip()

        user_agent = "*"

        directive_value = value

        # Support:
        # X-Robots-Tag: noindex, nofollow
        # X-Robots-Tag: googlebot: noindex, nofollow

        match = re.match(
            r"^\s*([a-zA-Z0-9_-]+)\s*:\s*(.+)$",
            value,
        )

        if match:

            possible_agent = match.group(1).lower()

            possible_value = match.group(2).strip()

            if possible_value:

                user_agent = possible_agent

                directive_value = possible_value

        occurrence += 1

        directives, effective = _parse_robots_tokens(
            directive_value
        )

        output.append(
            RobotsDirective(
                source="x_robots_tag",
                occurrence=occurrence,
                user_agent=user_agent,
                raw_value=value,
                directives=directives,
                effective_tokens=effective,
            )
        )

    return output


# ============================================================
# META REFRESH
# ============================================================

def _parse_meta_refresh(
    content: str | None,
    *,
    occurrence: int,
    page_url: str | None,
    base_url: str | None,
) -> MetaRefreshDeclaration:
    """Parse a meta refresh declaration."""

    if content is None:

        return MetaRefreshDeclaration(
            occurrence=occurrence,
            raw_content=None,
            delay_seconds=None,
            raw_target=None,
            resolved_target=None,
            status="missing_content",
        )

    match = re.match(
        r"^\s*(\d+(?:\.\d+)?)\s*"
        r"(?:;\s*url\s*=\s*['\"]?(.*?)['\"]?\s*)?$",
        content,
        re.IGNORECASE,
    )

    if not match:

        return MetaRefreshDeclaration(
            occurrence=occurrence,
            raw_content=content,
            delay_seconds=None,
            raw_target=None,
            resolved_target=None,
            status="malformed",
        )

    delay = float(match.group(1))

    target = match.group(2)

    if target is not None:

        target = target.strip()

    resolved = _resolve_url(
        target,
        base_url or page_url,
    )

    status = (
        "valid"
        if target is None or resolved is not None
        else "malformed_target"
    )

    return MetaRefreshDeclaration(
        occurrence=occurrence,
        raw_content=content,
        delay_seconds=delay,
        raw_target=target,
        resolved_target=resolved,
        status=status,
    )


# ============================================================
# HTML TECHNICAL EXTRACTION
# ============================================================

def _extract_html_signals(
    html: str | None,
    *,
    page_url: str | None,
    source: str,
) -> tuple[TechnicalHTMLSignals, list[ExtractionDiagnostic]]:
    """Extract technical declarations from one HTML representation."""

    diagnostics: list[ExtractionDiagnostic] = []

    if html is None:

        return (
            TechnicalHTMLSignals(
                source=source,
                html_available=False,
            ),
            diagnostics,
        )

    signals = TechnicalHTMLSignals(
        source=source,
        html_available=True,
        html_bytes=len(
            html.encode(
                "utf-8",
                errors="replace",
            )
        ),
    )

    try:

        soup = BeautifulSoup(
            html,
            "html.parser",
        )

    except Exception as exc:

        diagnostics.append(
            ExtractionDiagnostic(
                category="html_parse_error",
                message=str(exc),
                source=source,
            )
        )

        signals.html_available = False

        return signals, diagnostics

    # --------------------------------------------------------
    # DOCTYPE
    # --------------------------------------------------------

    doctype_match = re.search(
        r"<!doctype\s+[^>]+>",
        html,
        re.IGNORECASE,
    )

    signals.doctype = (
        doctype_match.group(0)
        if doctype_match
        else None
    )

    if signals.doctype is None:

        diagnostics.append(
            ExtractionDiagnostic(
                category="missing_doctype",
                message="No HTML doctype declaration was found.",
                source=source,
                field_name="doctype",
            )
        )

    # --------------------------------------------------------
    # HTML LANG AND DIR
    # --------------------------------------------------------

    html_tag = soup.find("html")

    if isinstance(html_tag, Tag):

        for tag in soup.find_all("html"):

            lang = _attribute_value(tag, "lang")

            if lang is not None:

                signals.html_lang.append(lang)

            direction = _attribute_value(tag, "dir")

            if direction is not None:

                signals.html_dir.append(direction)

        if not signals.html_lang:

            diagnostics.append(
                ExtractionDiagnostic(
                    category="missing_html_language",
                    message="HTML element has no lang attribute.",
                    source=source,
                    field_name="html_lang",
                )
            )

    else:

        diagnostics.append(
            ExtractionDiagnostic(
                category="missing_html_element",
                message="No HTML root element was found.",
                source=source,
                field_name="html",
            )
        )

    # --------------------------------------------------------
    # BASE HREF
    # --------------------------------------------------------

    for tag in soup.find_all("base"):

        href = _attribute_value(tag, "href")

        if href is not None:

            signals.base_href.append(href)

    base_url = page_url

    if signals.base_href:

        first_base = signals.base_href[0]

        resolved_base = _resolve_url(
            first_base,
            page_url,
        )

        if resolved_base:

            base_url = resolved_base

        if len(signals.base_href) > 1:

            diagnostics.append(
                ExtractionDiagnostic(
                    category="multiple_base_elements",
                    message="Multiple base href declarations were found.",
                    source=source,
                    field_name="base_href",
                    details={
                        "count": len(signals.base_href),
                    },
                )
            )

    # --------------------------------------------------------
    # META ELEMENTS
    # --------------------------------------------------------

    meta_occurrences: dict[str, int] = {}

    for tag in soup.find_all("meta"):

        name = (
            _attribute_value(tag, "name")
            or _attribute_value(tag, "property")
            or _attribute_value(tag, "http-equiv")
            or "unnamed"
        )

        name = name.strip().lower()

        content = _attribute_value(
            tag,
            "content",
        )

        meta_occurrences[name] = (
            meta_occurrences.get(name, 0) + 1
        )

        occurrence = meta_occurrences[name]

        # --------------------------------------------
        # Charset
        # --------------------------------------------

        charset = _attribute_value(
            tag,
            "charset",
        )

        if charset is not None:

            signals.charset.append(charset)

        # --------------------------------------------
        # Legacy Content-Type charset
        # --------------------------------------------

        http_equiv = (
            _attribute_value(
                tag,
                "http-equiv",
            )
            or ""
        ).strip().lower()

        if http_equiv == "content-type" and content:

            match = re.search(
                r"charset\s*=\s*['\"]?([^;\s'\"]+)",
                content,
                re.IGNORECASE,
            )

            if match:

                signals.charset.append(
                    match.group(1)
                )

        # --------------------------------------------
        # Viewport
        # --------------------------------------------

        if name == "viewport":

            signals.viewport.append(
                content if content is not None else ""
            )

        # --------------------------------------------
        # Content language
        # --------------------------------------------

        if name == "content-language":

            signals.content_language.append(
                content if content is not None else ""
            )

        # --------------------------------------------
        # Robots declarations
        # --------------------------------------------

        if (
            name == "robots"
            or re.fullmatch(
                r"[a-z0-9_-]+",
                name,
            )
            and name.endswith("bot")
        ):

            if content is not None:

                # Full classification is handled below.
                pass

        # --------------------------------------------
        # Technical metadata
        # --------------------------------------------

        if (
            name in TECHNICAL_META_NAMES
            or name == "x-ua-compatible"
        ):

            signals.technical_metadata.append(
                TechnicalAttribute(
                    name=name,
                    value=content,
                    source=source,
                    occurrence=occurrence,
                    element="meta",
                    attribute_name="content",
                    normalized_value=(
                        normalize_whitespace(content)
                        if content is not None
                        else None
                    ),
                )
            )

        # --------------------------------------------
        # Meta refresh
        # --------------------------------------------

        if http_equiv == "refresh":

            signals.meta_refresh.append(
                _parse_meta_refresh(
                    content,
                    occurrence=len(
                        signals.meta_refresh
                    ) + 1,
                    page_url=page_url,
                    base_url=base_url,
                )
            )

    # --------------------------------------------------------
    # HTML ROBOTS DIRECTIVES
    # --------------------------------------------------------

    signals.robots_directives = _extract_meta_robots(
        soup,
        source=source,
    )

    # --------------------------------------------------------
    # CANONICAL DECLARATIONS
    # --------------------------------------------------------

    signals.canonical_declarations = (
        _extract_html_canonicals(
            soup,
            page_url=page_url,
            base_url=base_url,
            source=source,
        )
    )

    # --------------------------------------------------------
    # TECHNICAL HTML ATTRIBUTES
    # --------------------------------------------------------

    attribute_definitions = (
        ("html", "lang"),
        ("html", "dir"),
        ("html", "xml:lang"),
        ("body", "dir"),
        ("base", "href"),
        ("link", "hreflang"),
        ("link", "media"),
        ("link", "type"),
        ("meta", "charset"),
        ("meta", "name"),
        ("meta", "property"),
        ("meta", "http-equiv"),
    )

    for element_name, attribute_name in attribute_definitions:

        occurrence = 0

        for tag in soup.find_all(element_name):

            value = _attribute_value(
                tag,
                attribute_name,
            )

            if value is None:
                continue

            occurrence += 1

            signals.technical_attributes.append(
                TechnicalAttribute(
                    name=f"{element_name}.{attribute_name}",
                    value=value,
                    source=source,
                    occurrence=occurrence,
                    element=element_name,
                    attribute_name=attribute_name,
                    normalized_value=normalize_whitespace(
                        value
                    ),
                )
            )

    # --------------------------------------------------------
    # DUPLICATE DIAGNOSTICS
    # --------------------------------------------------------

    if len(signals.charset) > 1:

        diagnostics.append(
            ExtractionDiagnostic(
                category="multiple_charset_declarations",
                message="Multiple charset declarations were found.",
                source=source,
                field_name="charset",
                details={
                    "values": signals.charset,
                },
            )
        )

    if len(signals.viewport) > 1:

        diagnostics.append(
            ExtractionDiagnostic(
                category="multiple_viewport_declarations",
                message="Multiple viewport declarations were found.",
                source=source,
                field_name="viewport",
                details={
                    "values": signals.viewport,
                },
            )
        )

    if len(signals.canonical_declarations) > 1:

        diagnostics.append(
            ExtractionDiagnostic(
                category="multiple_html_canonicals",
                message="Multiple HTML canonical declarations were found.",
                source=source,
                field_name="canonical",
                details={
                    "count": len(
                        signals.canonical_declarations
                    ),
                },
            )
        )

    if len(signals.robots_directives) > 1:

        diagnostics.append(
            ExtractionDiagnostic(
                category="multiple_meta_robots",
                message="Multiple robots meta declarations were found.",
                source=source,
                field_name="robots",
                details={
                    "count": len(signals.robots_directives),
                },
            )
        )

    for canonical in signals.canonical_declarations:

        if canonical.status != "valid":

            diagnostics.append(
                ExtractionDiagnostic(
                    category=f"canonical_{canonical.status}",
                    message=(
                        "Canonical declaration is "
                        f"{canonical.status}."
                    ),
                    source=source,
                    field_name="canonical",
                    occurrence=canonical.occurrence,
                    details={
                        "raw_href": canonical.raw_href,
                    },
                )
            )

    for refresh in signals.meta_refresh:

        if refresh.status != "valid":

            diagnostics.append(
                ExtractionDiagnostic(
                    category="invalid_meta_refresh",
                    message="Meta refresh declaration could not be fully resolved.",
                    source=source,
                    field_name="meta_refresh",
                    occurrence=refresh.occurrence,
                )
            )

    return signals, diagnostics


# ============================================================
# SOURCE AND RENDERED COMPARISON
# ============================================================

def _compare_occurrences(
    source_values: list[Any],
    rendered_values: list[Any],
) -> dict[str, Any]:
    """Compare two sets of raw technical occurrences, preserving duplicates."""

    source_normalized = [
        str(value).strip()
        for value in source_values
    ]

    rendered_normalized = [
        str(value).strip()
        for value in rendered_values
    ]

    # Match each source occurrence against one rendered occurrence.
    remaining_rendered = list(rendered_normalized)

    missing_from_rendered = []

    for value in source_normalized:

        try:

            remaining_rendered.remove(value)

        except ValueError:

            missing_from_rendered.append(value)

    # Match each rendered occurrence against one source occurrence.
    remaining_source = list(source_normalized)

    added_in_rendered = []

    for value in rendered_normalized:

        try:

            remaining_source.remove(value)

        except ValueError:

            added_in_rendered.append(value)

    return {
        "source_values": list(source_values),
        "rendered_values": list(rendered_values),
        "source_count": len(source_values),
        "rendered_count": len(rendered_values),
        "changed": (
            source_normalized != rendered_normalized
        ),
        "added_in_rendered": added_in_rendered,
        "missing_from_rendered": missing_from_rendered,
    }


def compare_source_and_rendered(
    source: TechnicalHTMLSignals,
    rendered: TechnicalHTMLSignals,
) -> dict[str, Any]:
    """
    Compare important technical declarations.

    This reports differences, not SEO errors.
    """

    source_canonicals = [
        item.raw_href
        for item in source.canonical_declarations
    ]

    rendered_canonicals = [
        item.raw_href
        for item in rendered.canonical_declarations
    ]

    source_robots = [
        {
            "user_agent": item.user_agent,
            "raw_value": item.raw_value,
        }
        for item in source.robots_directives
    ]

    rendered_robots = [
        {
            "user_agent": item.user_agent,
            "raw_value": item.raw_value,
        }
        for item in rendered.robots_directives
    ]

    return {
        "html_available": {
            "source": source.html_available,
            "rendered": rendered.html_available,
        },
        "html_language": _compare_occurrences(
            source.html_lang,
            rendered.html_lang,
        ),
        "html_direction": _compare_occurrences(
            source.html_dir,
            rendered.html_dir,
        ),
        "charset": _compare_occurrences(
            source.charset,
            rendered.charset,
        ),
        "viewport": _compare_occurrences(
            source.viewport,
            rendered.viewport,
        ),
        "base_href": _compare_occurrences(
            source.base_href,
            rendered.base_href,
        ),
        "canonical": _compare_occurrences(
            source_canonicals,
            rendered_canonicals,
        ),
        "robots": _compare_occurrences(
            source_robots,
            rendered_robots,
        ),
        "meta_refresh": _compare_occurrences(
            [
                item.raw_content
                for item in source.meta_refresh
            ],
            [
                item.raw_content
                for item in rendered.meta_refresh
            ],
        ),
    }


# ============================================================
# MAIN EXTRACTION CLASS
# ============================================================

class TechnicalExtractor:
    """
    Extract HTTP and page-level technical SEO signals.

    Supported inputs:

        response:
            F023 FetchResult or compatible dictionary.

        html:
            Original source HTML string or bytes.

        rendered:
            F025 RenderResult or compatible dictionary.

        rendered_html:
            Alternative direct rendered HTML input.

        robots_result:
            Optional F021 permission result.

    The extractor does not modify the supplied objects.
    """

    def __init__(
        self,
        *,
        user_agent: str = DEFAULT_USER_AGENT,
    ) -> None:

        if not isinstance(user_agent, str) or not user_agent.strip():

            raise ValueError(
                "user_agent must be a non-empty string."
            )

        self.user_agent = user_agent.strip()

    def extract(
        self,
        *,
        page_url: str | None = None,
        response: Any = None,
        html: str | bytes | None = None,
        rendered: Any = None,
        rendered_html: str | bytes | None = None,
        robots_result: Any = None,
    ) -> TechnicalPageData:
        """
        Extract all technical evidence for one page.

        The HTTP response and source HTML are separate inputs.

        If HTML is omitted, source HTML is read from the
        supplied FetchResult when available.
        """

        extracted_at = utc_now()

        http = extract_http_signals(response)

        requested_url = (
            http.requested_url
            or page_url
        )

        final_url = (
            http.final_url
            or page_url
            or requested_url
        )

        effective_page_url = (
            page_url
            or final_url
            or requested_url
        )

        # ----------------------------------------------------
        # Source HTML
        # ----------------------------------------------------

        source_html = _extract_html(html)

        if source_html is None:

            source_html = _extract_html(response)

        source_signals, source_diagnostics = (
            _extract_html_signals(
                source_html,
                page_url=effective_page_url,
                source="source_html",
            )
        )

        diagnostics = list(source_diagnostics)

        # ----------------------------------------------------
        # HTTP canonical declarations
        # ----------------------------------------------------

        http_canonicals = _extract_http_canonicals(
            http,
            page_url=effective_page_url,
        )

        all_canonicals = (
            list(source_signals.canonical_declarations)
            + http_canonicals
        )

        # ----------------------------------------------------
        # HTTP robots directives
        # ----------------------------------------------------

        http_robots = _extract_x_robots_headers(
            http
        )

        all_robots = (
            list(source_signals.robots_directives)
            + http_robots
        )

        # ----------------------------------------------------
        # HTTP Link canonical diagnostics
        # ----------------------------------------------------

        for canonical in http_canonicals:

            if canonical.status != "valid":

                diagnostics.append(
                    ExtractionDiagnostic(
                        category=f"http_canonical_{canonical.status}",
                        message=(
                            "HTTP canonical declaration is "
                            f"{canonical.status}."
                        ),
                        source="http_headers",
                        field_name="canonical",
                        occurrence=canonical.occurrence,
                        details={
                            "raw_href": canonical.raw_href,
                        },
                    )
                )

        # ----------------------------------------------------
        # HTTP robots diagnostics
        # ----------------------------------------------------

        for directive in http_robots:

            if not directive.directives:

                diagnostics.append(
                    ExtractionDiagnostic(
                        category="empty_x_robots_tag",
                        message="X-Robots-Tag contains no parsed directives.",
                        source="http_headers",
                        field_name="x_robots_tag",
                        occurrence=directive.occurrence,
                    )
                )

        # ----------------------------------------------------
        # Canonical conflicts and duplicates
        # ----------------------------------------------------

        valid_canonicals = [
            item.resolved_href
            for item in all_canonicals
            if item.status == "valid"
        ]

        distinct_canonicals = list(
            dict.fromkeys(valid_canonicals)
        )

        if len(all_canonicals) > 1:

            diagnostics.append(
                ExtractionDiagnostic(
                    category="multiple_canonical_declarations",
                    message=(
                        "Multiple canonical declarations "
                        "were observed across HTML and HTTP headers."
                    ),
                    source="combined",
                    field_name="canonical",
                    details={
                        "count": len(all_canonicals),
                        "distinct_targets": distinct_canonicals,
                    },
                )
            )

        if len(distinct_canonicals) > 1:

            diagnostics.append(
                ExtractionDiagnostic(
                    category="conflicting_canonicals",
                    message=(
                        "Canonical declarations point to "
                        "different destinations."
                    ),
                    source="combined",
                    field_name="canonical",
                    details={
                        "targets": distinct_canonicals,
                    },
                )
            )

        # ----------------------------------------------------
        # Robots declaration conflicts
        # ----------------------------------------------------

        robots_by_agent: dict[str, list[RobotsDirective]] = {}

        for directive in all_robots:

            robots_by_agent.setdefault(
                directive.user_agent,
                [],
            ).append(directive)

        for agent, declarations in robots_by_agent.items():

            if len(declarations) > 1:

                directive_sets = {
                    tuple(sorted(item.effective_tokens))
                    for item in declarations
                }

                if len(directive_sets) > 1:

                    diagnostics.append(
                        ExtractionDiagnostic(
                            category="conflicting_robots_directives",
                            message=(
                                "Multiple robots declarations "
                                "for the same user agent contain "
                                "different directives."
                            ),
                            source="combined",
                            field_name="robots",
                            details={
                                "user_agent": agent,
                                "declaration_count": len(declarations),
                            },
                        )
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

        rendered_signals = None

        if rendered_source is not None:

            (
                rendered_signals,
                rendered_diagnostics,
            ) = _extract_html_signals(
                rendered_source,
                page_url=effective_page_url,
                source="rendered_html",
            )

            diagnostics.extend(
                rendered_diagnostics
            )

            differences = compare_source_and_rendered(
                source_signals,
                rendered_signals,
            )

        else:

            differences = {
                "available": False,
                "reason": (
                    "Rendered HTML was not supplied "
                    "or was unavailable."
                ),
            }

        # ----------------------------------------------------
        # Extraction status
        # ----------------------------------------------------

        if not source_signals.html_available:

            extraction_status = "partial"

            diagnostics.append(
                ExtractionDiagnostic(
                    category="source_html_unavailable",
                    message=(
                        "Source HTML was unavailable; "
                        "HTTP signals were extracted where possible."
                    ),
                    source="source_html",
                )
            )

        elif diagnostics:

            extraction_status = "complete_with_diagnostics"

        else:

            extraction_status = "complete"

        # ----------------------------------------------------
        # Final record
        # ----------------------------------------------------

        return TechnicalPageData(
            page_url=effective_page_url or "",
            requested_url=requested_url,
            final_url=final_url,
            extracted_at=extracted_at,
            http=http,
            source_html=source_signals,
            rendered_html=rendered_signals,
            http_robots_directives=http_robots,
            robots_permission=robots_result,
            canonical_declarations=all_canonicals,
            all_robots_directives=all_robots,
            source_rendered_differences=differences,
            diagnostics=diagnostics,
            extraction_status=extraction_status,
        )


# ============================================================
# PUBLIC CONVENIENCE FUNCTIONS
# ============================================================

def extract_technical_signals(
    *,
    page_url: str | None = None,
    response: Any = None,
    html: str | bytes | None = None,
    rendered: Any = None,
    rendered_html: str | bytes | None = None,
    robots_result: Any = None,
    user_agent: str = DEFAULT_USER_AGENT,
) -> TechnicalPageData:
    """
    Extract technical SEO evidence for one page.

    Example:

        result = extract_technical_signals(
            page_url="https://example.com/",
            response=fetch_result,
            rendered=render_result,
            robots_result=robots_result,
        )

        print(result.http.status_code)

        for canonical in result.canonical_declarations:
            print(canonical.resolved_href)
    """

    extractor = TechnicalExtractor(
        user_agent=user_agent,
    )

    return extractor.extract(
        page_url=page_url,
        response=response,
        html=html,
        rendered=rendered,
        rendered_html=rendered_html,
        robots_result=robots_result,
    )


def extract_html_technical_signals(
    html: str | bytes,
    *,
    page_url: str | None = None,
    source: str = "source_html",
) -> TechnicalHTMLSignals:
    """
    Extract technical declarations from standalone HTML.

    Useful when HTTP response information is unavailable.
    """

    html_value = _extract_html(html)

    signals, _ = _extract_html_signals(
        html_value,
        page_url=page_url,
        source=source,
    )

    return signals


# ============================================================
# PUBLIC EXPORTS
# ============================================================

__all__ = [
    "TechnicalExtractor",
    "TechnicalPageData",
    "TechnicalHTMLSignals",
    "HTTPTechnicalSignals",
    "CanonicalDeclaration",
    "RobotsDirective",
    "TechnicalAttribute",
    "MetaRefreshDeclaration",
    "ExtractionDiagnostic",
    "extract_http_signals",
    "extract_technical_signals",
    "extract_html_technical_signals",
    "compare_source_and_rendered",
    "utc_now",
]
