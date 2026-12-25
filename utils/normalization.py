
"""
SEO Auditor - Shared Normalization Utilities

Responsibilities:
- Normalize URLs consistently for crawl identity and deduplication.
- Normalize hostnames, domains and IP addresses.
- Normalize URL schemes and default ports.
- Handle URL fragments according to configuration.
- Preserve query strings by default.
- Normalize URL path encoding without changing reserved characters.
- Resolve relative URLs against their correct base URL.
- Normalize Unicode text and whitespace.
- Normalize common scalar values.
- Preserve original values separately from normalized values.

Important:
Normalization is not extraction, URL validation, DNS resolution,
crawl-scope checking or robots.txt enforcement.

Original source values must remain available to downstream modules.
"""

from __future__ import annotations

import html
import ipaddress
import math
import re
import unicodedata

from collections.abc import Mapping
from dataclasses import dataclass
from decimal import Decimal
from typing import Any
from urllib.parse import (
    quote,
    urljoin,
    urlsplit,
    urlunsplit,
)

from utils.validators import (
    URLValidationError,
    validate_domain,
    validate_url,
)


# ============================================================
# CONSTANTS
# ============================================================

DEFAULT_SCHEME = "https"

DEFAULT_PORTS = {
    "http": 80,
    "https": 443,
}

UNRESERVED_CHARACTERS = (
    "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
    "abcdefghijklmnopqrstuvwxyz"
    "0123456789"
    "-._~"
)

PATH_SAFE_CHARACTERS = (
    "/:@!$&'()*+,;=-._~%"
)

QUERY_SAFE_CHARACTERS = (
    "/?:@!$&'()*+,;=-._~%"
)

FRAGMENT_SAFE_CHARACTERS = (
    "/?:@!$&'()*+,;=-._~%"
)

PERCENT_ESCAPE_PATTERN = re.compile(
    r"%([0-9a-fA-F]{2})"
)

INVALID_PERCENT_ESCAPE_PATTERN = re.compile(
    r"%(?![0-9a-fA-F]{2})"
)

WHITESPACE_PATTERN = re.compile(
    r"\s+"
)

CONTROL_CHARACTER_PATTERN = re.compile(
    r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]"
)


# ============================================================
# DATA STRUCTURES
# ============================================================


@dataclass(frozen=True, slots=True)
class NormalizedURL:
    """
    Original and normalized URL information.

    Original values are retained so that normalization
    never destroys the source URL.
    """

    original_url: str

    normalized_url: str

    scheme: str

    host: str

    port: int | None

    path: str

    query: str

    fragment: str

    had_fragment: bool

    had_query: bool

    had_trailing_slash: bool

    had_default_port: bool

    was_normalized: bool


# ============================================================
# BASIC TEXT NORMALIZATION
# ============================================================


def normalize_unicode(
    value: str,
    *,
    form: str = "NFC",
) -> str:
    """
    Normalize Unicode representation.

    NFC is the default because it provides consistent Unicode
    representation without compatibility-based character folding.

    Other supported forms:
        NFC
        NFD
        NFKC
        NFKD
    """

    if not isinstance(value, str):
        raise TypeError(
            "Unicode normalization requires a string."
        )

    if form not in ("NFC", "NFD", "NFKC", "NFKD"):
        raise ValueError(
            f"Unsupported Unicode normalization form: {form}"
        )

    return unicodedata.normalize(form, value)


def normalize_whitespace(
    value: str,
    *,
    preserve_newlines: bool = False,
) -> str:
    """
    Normalize whitespace in text.

    Default:
        Multiple spaces, tabs and newlines become one space.

    preserve_newlines=True:
        Horizontal whitespace is collapsed while line boundaries
        are retained.
    """

    if not isinstance(value, str):
        raise TypeError(
            "Whitespace normalization requires a string."
        )

    value = value.replace("\r\n", "\n").replace("\r", "\n")

    if preserve_newlines:
        lines = []

        for line in value.split("\n"):
            lines.append(
                re.sub(r"[^\S\n]+", " ", line).strip()
            )

        return "\n".join(lines).strip()

    return WHITESPACE_PATTERN.sub(
        " ",
        value,
    ).strip()


def normalize_text(
    value: str,
    *,
    unicode_form: str = "NFC",
    collapse_whitespace: bool = True,
    decode_html_entities: bool = False,
    casefold: bool = False,
) -> str:
    """
    Normalize extracted text for consistent comparison.

    Options:
        unicode_form:
            Unicode normalization form.

        collapse_whitespace:
            Collapse repeated whitespace.

        decode_html_entities:
            Decode entities such as &amp; and &nbsp;.

        casefold:
            Apply Unicode-aware case folding.

    This function must not replace the original extracted text.
    """

    if not isinstance(value, str):
        raise TypeError(
            "Text normalization requires a string."
        )

    result = value

    if decode_html_entities:
        result = html.unescape(result)

    result = normalize_unicode(
        result,
        form=unicode_form,
    )

    if collapse_whitespace:
        result = normalize_whitespace(result)

    if casefold:
        result = result.casefold()

    return result


# ============================================================
# GENERIC VALUE NORMALIZATION
# ============================================================


def normalize_value(
    value: Any,
    *,
    strip_strings: bool = True,
    normalize_string_unicode: bool = True,
) -> Any:
    """
    Normalize common scalar values without changing their types.

    Strings:
        Optional Unicode normalization and whitespace trimming.

    Integers:
        Preserved.

    Booleans:
        Preserved.

    Finite floats:
        Preserved.

    Decimal values:
        Preserved.

    None:
        Preserved.

    Unsupported objects:
        Returned unchanged.

    This function deliberately does not convert arbitrary
    objects into strings.
    """

    if value is None:
        return None

    if isinstance(value, bool):
        return value

    if isinstance(value, str):

        result = value

        if normalize_string_unicode:
            result = normalize_unicode(result)

        if strip_strings:
            result = result.strip()

        return result

    if isinstance(value, float):

        if not math.isfinite(value):
            return value

        return value

    if isinstance(value, (int, Decimal)):
        return value

    return value


def normalize_mapping_values(
    values: Mapping[str, Any],
    *,
    strip_strings: bool = True,
) -> dict[str, Any]:
    """
    Normalize scalar values in any mapping.

    Nested dictionaries and collections are preserved unchanged.

    Returns a regular dictionary without modifying the input.
    """

    if not isinstance(values, Mapping):
        raise TypeError(
            "values must be a mapping."
        )

    return {
        key: normalize_value(
            value,
            strip_strings=strip_strings,
        )
        for key, value in values.items()
    }


# ============================================================
# HOST NORMALIZATION
# ============================================================


def normalize_host(
    host: str,
) -> str:
    """
    Normalize a hostname or IP address.

    Handles:
        - Uppercase hostnames.
        - Internationalized domain names.
        - IPv4 addresses.
        - IPv6 addresses.
        - Trailing hostname dots.

    Returns a normalized hostname without a URL scheme or port.

    IPv6 addresses are returned in compressed notation without
    square brackets.
    """

    if not isinstance(host, str):
        raise TypeError(
            "Host must be a string."
        )

    value = host.strip()

    if not value:
        raise ValueError(
            "Host cannot be empty."
        )

    # Handle bracketed IPv6 host notation.
    if value.startswith("[") and value.endswith("]"):
        value = value[1:-1]

    # IPv6 normalization.
    try:
        address = ipaddress.ip_address(value)

        return address.compressed.lower()

    except ValueError:
        pass

    # Hostname and IDN normalization.
    try:
        return validate_domain(value)

    except ValueError as exc:
        raise ValueError(
            f"Unable to normalize hostname {host!r}: {exc}"
        ) from exc


# ============================================================
# URL COMPONENT NORMALIZATION
# ============================================================

def _escape_invalid_percent_signs(
    value: str,
) -> str:
    """
    Encode literal or malformed percent signs.

    Valid percent escapes such as %20 and %2F remain unchanged.
    Invalid percent signs are converted to %25.
    """

    return INVALID_PERCENT_ESCAPE_PATTERN.sub(
        "%25",
        value,
    )

def _normalize_percent_encoding(value: str) -> str:
    """
    Normalize percent escapes.

    Rules:
        - Convert percent-escape hexadecimal digits to uppercase.
        - Decode percent-encoded unreserved ASCII characters.
        - Preserve reserved characters in encoded form.

    Examples:
        %7e  -> ~
        %41  -> A
        %2f  -> %2F

    Reserved characters are not decoded because doing so could
    change URL path or query semantics.
    """

    def replace(match: re.Match[str]) -> str:

        character_code = int(
            match.group(1),
            16,
        )

        character = chr(character_code)

        if character in UNRESERVED_CHARACTERS:
            return character

        return f"%{character_code:02X}"

    return PERCENT_ESCAPE_PATTERN.sub(
        replace,
        value,
    )


def normalize_url_path(
    path: str,
    *,
    remove_trailing_slash: bool = False,
    ensure_leading_slash: bool = True,
) -> str:
    """
    Normalize URL path encoding.

    Important:
        - Path case is preserved.
        - Repeated slashes are preserved.
        - Reserved percent-encoded characters remain encoded.
        - Dot segments are not aggressively rewritten.
        - Trailing slash removal is optional.

    This avoids merging potentially distinct resources on
    case-sensitive servers.
    """

    if not isinstance(path, str):
        raise TypeError(
            "URL path must be a string."
        )

    result = path

    # Encode non-ASCII and unsafe characters while preserving
    # existing percent escapes and URL path separators.
    result = quote(
        result,
        safe=PATH_SAFE_CHARACTERS,
        encoding="utf-8",
        errors="strict",
    )

    result = _escape_invalid_percent_signs(result)

    result = _normalize_percent_encoding(result)

    if ensure_leading_slash and not result.startswith("/"):
        result = "/" + result

    if not result:
        result = "/"

    if remove_trailing_slash and result != "/":
        result = result.rstrip("/")

        if not result:
            result = "/"

    return result


def normalize_query_string(
    query: str,
) -> str:
    """
    Normalize query-string encoding without removing parameters.

    Default behavior:
        - Preserve parameter order.
        - Preserve duplicate parameters.
        - Preserve parameter names and values.
        - Preserve empty parameters.
        - Preserve reserved characters.
        - Normalize percent escapes.

    Tracking parameters and session parameters must not be
    removed globally. Their handling belongs to crawler policy.
    """

    if not isinstance(query, str):
        raise TypeError(
            "Query string must be a string."
        )

    result = quote(
        query,
        safe=QUERY_SAFE_CHARACTERS,
        encoding="utf-8",
        errors="strict",
    )

    return _normalize_percent_encoding(result)


def normalize_fragment(
    fragment: str,
) -> str:
    """Normalize fragment encoding without changing its meaning."""

    if not isinstance(fragment, str):
        raise TypeError(
            "Fragment must be a string."
        )

    result = quote(
        fragment,
        safe=FRAGMENT_SAFE_CHARACTERS,
        encoding="utf-8",
        errors="strict",
    )

    result = _escape_invalid_percent_signs(result)

    return _normalize_percent_encoding(result)


# ============================================================
# URL NORMALIZATION
# ============================================================


def normalize_url(
    url: str,
    *,
    remove_fragment: bool = True,
    remove_trailing_slash: bool = False,
    normalize_default_ports: bool = True,
) -> str:
    """
    Normalize an absolute HTTP or HTTPS URL.

    Default behavior:
        1. Validate the original URL.
        2. Lowercase the scheme.
        3. Normalize the hostname and IDN representation.
        4. Normalize IPv4 and IPv6 addresses.
        5. Remove default HTTP/HTTPS ports.
        6. Normalize path percent encoding.
        7. Preserve path case.
        8. Preserve repeated path slashes.
        9. Preserve query strings and parameter order.
       10. Remove fragments for crawl identity by default.

    Original input is never modified.

    Examples:

        HTTP://EXAMPLE.COM:80/Page
        -> http://example.com/Page

        https://example.com:443/products/
        -> https://example.com/products/

        https://example.com/page?color=red&id=10
        -> https://example.com/page?color=red&id=10

    This function does not perform network requests.
    """

    if not isinstance(url, str):
        raise TypeError(
            "URL must be a string."
        )

    # Validate before modifying anything.
    validate_url(url)

    try:
        parsed = urlsplit(url)

        scheme = parsed.scheme.lower()

        host = normalize_host(
            parsed.hostname or ""
        )

        port = parsed.port

    except (ValueError, URLValidationError) as exc:
        raise ValueError(
            f"Unable to normalize URL {url!r}: {exc}"
        ) from exc

    # --------------------------------------------------------
    # Normalize authority.
    # --------------------------------------------------------

    if ":" in host:
        # IPv6 URL authority requires square brackets.
        normalized_authority = f"[{host}]"
    else:
        normalized_authority = host

    if port is not None:

        is_default_port = (
            scheme in DEFAULT_PORTS
            and port == DEFAULT_PORTS[scheme]
        )

        if not (
            normalize_default_ports
            and is_default_port
        ):
            normalized_authority += f":{port}"

    # --------------------------------------------------------
    # Normalize path.
    # --------------------------------------------------------

    normalized_path = normalize_url_path(
        parsed.path,
        remove_trailing_slash=remove_trailing_slash,
    )

    # --------------------------------------------------------
    # Preserve query parameters.
    # --------------------------------------------------------

    normalized_query = normalize_query_string(
        parsed.query
    )

    # --------------------------------------------------------
    # Handle fragment.
    # --------------------------------------------------------

    normalized_fragment = (
        ""
        if remove_fragment
        else normalize_fragment(parsed.fragment)
    )

    return urlunsplit((
        scheme,
        normalized_authority,
        normalized_path,
        normalized_query,
        normalized_fragment,
    ))


# ============================================================
# DETAILED URL NORMALIZATION
# ============================================================


def normalize_url_details(
    url: str,
    *,
    remove_fragment: bool = True,
    remove_trailing_slash: bool = False,
    normalize_default_ports: bool = True,
) -> NormalizedURL:
    """
    Return original and normalized URL information.

    This is useful for page records, diagnostics and duplicate
    URL analysis.

    The original URL is preserved exactly as supplied.
    """

    normalized = normalize_url(
        url,
        remove_fragment=remove_fragment,
        remove_trailing_slash=remove_trailing_slash,
        normalize_default_ports=normalize_default_ports,
    )

    original_parts = urlsplit(url)

    normalized_parts = urlsplit(normalized)

    original_port = original_parts.port

    had_default_port = (
        original_port is not None
        and original_parts.scheme.lower() in DEFAULT_PORTS
        and original_port
        == DEFAULT_PORTS[original_parts.scheme.lower()]
    )

    return NormalizedURL(
        original_url=url,
        normalized_url=normalized,
        scheme=normalized_parts.scheme,
        host=normalized_parts.hostname or "",
        port=normalized_parts.port,
        path=normalized_parts.path,
        query=normalized_parts.query,
        fragment=(
            original_parts.fragment
            if not remove_fragment
            else ""
        ),
        had_fragment=bool(original_parts.fragment),
        had_query=bool(original_parts.query),
        had_trailing_slash=(
            original_parts.path.endswith("/")
            and original_parts.path != "/"
        ),
        had_default_port=had_default_port,
        was_normalized=(url != normalized),
    )


# ============================================================
# RELATIVE URL RESOLUTION
# ============================================================


def resolve_url(
    reference: str,
    base_url: str,
    *,
    normalize: bool = True,
    remove_fragment: bool = False,
) -> str:
    """
    Resolve a relative URL against its correct base URL.

    Supports:
        - Relative paths.
        - Root-relative paths.
        - Absolute HTTP/HTTPS URLs.
        - Protocol-relative URLs.
        - Query-only references.
        - Fragment-only references.

    Fragment-only references are resolved but are not discarded
    unless remove_fragment=True.

    Non-HTTP schemes such as javascript:, mailto:, tel: and data:
    are rejected by this URL resolver.

    Such references should be classified separately by extraction.
    """

    if not isinstance(reference, str):
        raise TypeError(
            "URL reference must be a string."
        )

    if not isinstance(base_url, str):
        raise TypeError(
            "Base URL must be a string."
        )

    reference = reference.strip()

    if not reference:
        raise ValueError(
            "URL reference cannot be empty."
        )

    validate_url(base_url)

    # Reject control characters and malformed references.
    if CONTROL_CHARACTER_PATTERN.search(reference):
        raise ValueError(
            "URL reference contains control characters."
        )

    try:
        resolved = urljoin(
            base_url,
            reference,
        )

    except ValueError as exc:
        raise ValueError(
            f"Unable to resolve URL reference: {exc}"
        ) from exc

    if normalize:
        return normalize_url(
            resolved,
            remove_fragment=remove_fragment,
        )

    validate_url(resolved)

    return resolved


# ============================================================
# COMPARISON HELPERS
# ============================================================


def urls_are_equivalent(
    first: str,
    second: str,
    *,
    ignore_fragments: bool = True,
    ignore_trailing_slash: bool = False,
) -> bool:
    """
    Compare two URLs using the project's normalization rules.

    Query strings remain significant.

    Path case remains significant.

    Trailing slashes remain significant unless explicitly ignored.
    """

    first_normalized = normalize_url(
        first,
        remove_fragment=ignore_fragments,
        remove_trailing_slash=ignore_trailing_slash,
    )

    second_normalized = normalize_url(
        second,
        remove_fragment=ignore_fragments,
        remove_trailing_slash=ignore_trailing_slash,
    )

    return first_normalized == second_normalized


# ============================================================
# PUBLIC EXPORTS
# ============================================================


__all__ = [
    "NormalizedURL",
    "normalize_unicode",
    "normalize_whitespace",
    "normalize_text",
    "normalize_value",
    "normalize_mapping_values",
    "normalize_host",
    "normalize_url_path",
    "normalize_query_string",
    "normalize_fragment",
    "normalize_url",
    "normalize_url_details",
    "resolve_url",
    "urls_are_equivalent",
]
