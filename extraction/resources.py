
"""
SEO Auditor - Resource Extraction and Relationship Management

File: extraction/resources.py
Module: F032

Responsibilities:
- Extract HTML-referenced resources.
- Capture browser-observed resource requests.
- Extract scripts, stylesheets, fonts, media and embedded documents.
- Extract preload, prefetch and modulepreload references.
- Extract image, lazy-loading and responsive resource references.
- Extract CSS url() and @import references.
- Extract resource metadata supplied by the crawler.
- Preserve every resource occurrence.
- Deduplicate unique resource records.
- Build page-resource relationships.
- Record request initiators and available timing information.
- Preserve redirects, status, MIME type, size and cache observations.
- Classify internal and external resources.
- Compare source HTML, rendered HTML and browser observations.
- Generate resource diagnostics and summary metrics.

Integration:
- F023 crawler/fetcher.py
- F025 crawler/renderer.py
- F031 extraction/images.py
- F032 extraction/resources.py
- F038 extraction/page_data.py
- F019 storage/data_manager.py

Important:
This module does not independently download resources.
It does not make network requests.
HTTP and browser observations must be supplied by the crawler.

Python: 3.11+
HTML parsing: BeautifulSoup
URL handling: Python standard library
Data models: dataclasses
"""

from __future__ import annotations

import hashlib
import logging
import re
import unicodedata

from collections import Counter, defaultdict
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from typing import Any, Iterable, Mapping
from urllib.parse import urljoin, urlsplit, urlunsplit

from bs4 import BeautifulSoup, Tag


LOGGER = logging.getLogger(__name__)


# ============================================================
# CONSTANTS
# ============================================================

DEFAULT_PARSER = "html.parser"

VALID_SOURCES = frozenset({
    "source_html",
    "rendered_html",
    "browser",
    "http",
    "external_stylesheet",
})

RESOURCE_TYPE_MAP = {
    "document": "document",
    "script": "script",
    "stylesheet": "stylesheet",
    "style": "stylesheet",
    "image": "image",
    "font": "font",
    "media": "media",
    "video": "media",
    "audio": "media",
    "track": "media",
    "fetch": "fetch",
    "xhr": "xhr",
    "xmlhttprequest": "xhr",
    "websocket": "websocket",
    "eventsource": "eventsource",
    "manifest": "manifest",
    "other": "other",
}

IMAGE_EXTENSIONS = {
    ".jpg", ".jpeg", ".png", ".gif",
    ".webp", ".avif", ".svg", ".ico",
    ".bmp", ".tif", ".tiff",
}

SCRIPT_EXTENSIONS = {
    ".js", ".mjs", ".cjs",
}

STYLE_EXTENSIONS = {
    ".css",
}

FONT_EXTENSIONS = {
    ".woff", ".woff2", ".ttf",
    ".otf", ".eot",
}

MEDIA_EXTENSIONS = {
    ".mp4", ".webm", ".mov", ".m4v",
    ".mp3", ".wav", ".ogg", ".m4a",
    ".aac", ".flac", ".oga",
}

DOCUMENT_EXTENSIONS = {
    ".pdf", ".doc", ".docx", ".xls",
    ".xlsx", ".ppt", ".pptx",
}

LAZY_SOURCE_ATTRIBUTES = (
    "data-src",
    "data-lazy-src",
    "data-original",
    "data-original-src",
    "data-actualsrc",
    "data-url",
    "data-href",
)

SRCSET_ATTRIBUTES = (
    "srcset",
    "data-srcset",
    "data-lazy-srcset",
    "data-original-srcset",
)

CSS_URL_PATTERN = re.compile(
    r"""url\(\s*(?:
        ["'](?P<quoted>.*?)["']
        |
        (?P<unquoted>[^)]*?)
    )\s*\)""",
    re.IGNORECASE | re.VERBOSE,
)

CSS_IMPORT_PATTERN = re.compile(
    r"""@import\s+
        (?:
            ["'](?P<quoted>[^"']+)["']
            |
            url\(\s*["']?(?P<url>[^)"']+)["']?\s*\)
        )
    """,
    re.IGNORECASE | re.VERBOSE,
)

WHITESPACE_PATTERN = re.compile(
    r"\s+"
)

DEFAULT_EXCEL_CELL_LIMIT = 32767


# ============================================================
# GENERAL HELPERS
# ============================================================

def utc_now() -> str:
    """Return the current UTC timestamp."""

    return datetime.now(
        timezone.utc
    ).isoformat()


def _get_value(
    obj: Any,
    *names: str,
    default: Any = None,
) -> Any:
    """Read values from mappings or compatible objects."""

    if isinstance(obj, Mapping):

        for name in names:

            if name in obj:
                return obj[name]

    if obj is not None:

        for name in names:

            if hasattr(obj, name):

                try:

                    value = getattr(
                        obj,
                        name,
                    )

                    if value is not None:
                        return value

                except Exception:

                    continue

    return default


def _extract_html(
    value: Any,
) -> str | None:
    """Extract HTML from strings, bytes or compatible objects."""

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
        "body_text",
        "text",
        "body",
        "content",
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


def _sha256(
    value: str | bytes,
) -> str:

    if isinstance(value, str):

        value = value.encode(
            "utf-8",
            errors="replace",
        )

    return hashlib.sha256(
        value
    ).hexdigest()


def normalize_text(
    value: Any,
) -> str:

    if value is None:
        return ""

    value = unicodedata.normalize(
        "NFC",
        str(value),
    )

    return WHITESPACE_PATTERN.sub(
        " ",
        value.replace("\u00a0", " "),
    ).strip()


def _safe_int(
    value: Any,
) -> int | None:

    if value is None:
        return None

    try:

        result = int(value)

        return result if result >= 0 else None

    except (ValueError, TypeError, OverflowError):

        return None


def _safe_float(
    value: Any,
) -> float | None:

    if value is None:
        return None

    try:

        result = float(value)

        if result < 0:
            return None

        return result

    except (ValueError, TypeError, OverflowError):

        return None


def _safe_attributes(
    tag: Tag,
) -> dict[str, Any]:

    result = {}

    for key, value in tag.attrs.items():

        if isinstance(value, list):

            result[str(key)] = [
                str(item)
                for item in value
            ]

        elif value is None:

            result[str(key)] = None

        else:

            result[str(key)] = str(value)

    return result


def _get_dom_path(
    tag: Tag,
) -> str:
    """Build a CSS-like DOM path."""

    parts = []

    current: Any = tag

    while isinstance(current, Tag):

        name = current.name or "unknown"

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

                name = (
                    f"{name}:nth-of-type({index})"
                )

        parts.append(name)

        if name == "html":
            break

        current = parent

    return " > ".join(
        reversed(parts)
    )


def _normalize_header_mapping(
    headers: Any,
) -> dict[str, str]:
    """Convert response headers to a consistent mapping."""

    if not headers:
        return {}

    if hasattr(headers, "items"):

        try:

            return {
                str(key).lower(): str(value)
                for key, value in headers.items()
            }

        except Exception:

            return {}

    if isinstance(headers, (list, tuple)):

        result = {}

        for item in headers:

            if (
                isinstance(item, (list, tuple))
                and len(item) >= 2
            ):

                result[
                    str(item[0]).lower()
                ] = str(item[1])

        return result

    return {}


# ============================================================
# URL RESOLUTION AND NORMALIZATION
# ============================================================

def resolve_resource_url(
    raw_url: str | None,
    base_url: str | None,
) -> dict[str, Any]:
    """Resolve a resource URL without performing a request."""

    result = {
        "raw_url": raw_url,
        "resolved_url": None,
        "normalized_url": None,
        "scheme": None,
        "hostname": None,
        "valid": False,
        "is_http": False,
        "is_data_uri": False,
        "is_relative": False,
        "is_absolute": False,
        "is_fragment_only": False,
        "error": None,
    }

    if raw_url is None:
        return result

    value = str(
        raw_url
    ).strip()

    if not value:
        return result

    try:

        if value.startswith("#"):

            result.update({
                "resolved_url": (
                    urljoin(base_url, value)
                    if base_url
                    else value
                ),
                "is_fragment_only": True,
                "valid": True,
            })

            return result

        raw_parts = urlsplit(
            value
        )

        raw_scheme = raw_parts.scheme.lower()

        if raw_scheme == "data":

            result.update({
                "resolved_url": value,
                "scheme": "data",
                "is_data_uri": True,
                "is_absolute": True,
                "valid": True,
            })

            return result

        if raw_scheme in {
            "javascript",
            "vbscript",
        }:

            result.update({
                "resolved_url": value,
                "scheme": raw_scheme,
                "is_absolute": True,
                "error": "Executable URL is not a fetchable resource.",
            })

            return result

        resolved = (
            urljoin(base_url, value)
            if base_url
            else value
        )

        parsed = urlsplit(
            resolved
        )

        scheme = parsed.scheme.lower()

        result.update({
            "resolved_url": resolved,
            "scheme": scheme or None,
            "is_absolute": bool(parsed.netloc),
            "is_relative": not bool(parsed.netloc),
        })

        if scheme in {
            "http",
            "https",
        }:

            hostname = parsed.hostname

            if not hostname:

                raise ValueError(
                    "HTTP resource URL has no hostname."
                )

            port = parsed.port

            normalized_hostname = hostname.lower()

            # IPv6 hostnames must retain square brackets
            # when constructing a normalized URL.
            if ":" in normalized_hostname:
                normalized_hostname = (
                    f"[{normalized_hostname}]"
                )

            netloc = normalized_hostname

            if port is not None:

                is_default = (
                    scheme == "http" and port == 80
                ) or (
                    scheme == "https" and port == 443
                )

                if not is_default:

                    netloc += f":{port}"

            normalized = urlunsplit((
                scheme,
                netloc,
                parsed.path or "/",
                parsed.query,
                "",
            ))

            result.update({
                "normalized_url": normalized,
                "hostname": hostname.lower(),
                "is_http": True,
                "valid": True,
            })

        elif not scheme:

            result["valid"] = True

    except (ValueError, TypeError) as exc:

        result["error"] = str(exc)

    return result


def classify_resource_url(
    url: str | None,
) -> str:
    """Infer a resource type from a URL extension."""

    if not url:
        return "unknown"

    try:

        path = urlsplit(
            url
        ).path.lower()

    except ValueError:

        path = url.lower().split("?")[0]

    for extension, resource_type in (
        (IMAGE_EXTENSIONS, "image"),
        (SCRIPT_EXTENSIONS, "script"),
        (STYLE_EXTENSIONS, "stylesheet"),
        (FONT_EXTENSIONS, "font"),
        (MEDIA_EXTENSIONS, "media"),
        (DOCUMENT_EXTENSIONS, "document"),
    ):

        if any(
            path.endswith(ext)
            for ext in extension
        ):

            return resource_type

    return "unknown"


def classify_resource(
    resource_type: Any = None,
    *,
    mime_type: str | None = None,
    url: str | None = None,
) -> str:
    """Classify a resource using browser type, MIME and URL."""

    if resource_type:

        value = str(
            resource_type
        ).lower().strip()

        if value in RESOURCE_TYPE_MAP:
            return RESOURCE_TYPE_MAP[value]

    if mime_type:

        mime = str(
            mime_type
        ).split(";")[0].strip().lower()

        if mime.startswith("image/"):
            return "image"

        if mime in {
            "text/css",
        }:
            return "stylesheet"

        if (
            "javascript" in mime
            or "ecmascript" in mime
        ):
            return "script"

        if mime.startswith("font/"):
            return "font"

        if mime.startswith("audio/"):
            return "media"

        if mime.startswith("video/"):
            return "media"

        if mime in {
            "application/font-woff",
            "application/x-font-ttf",
            "application/vnd.ms-fontobject",
        }:
            return "font"

        if mime == "text/html":
            return "document"

        if mime == "application/pdf":
            return "document"

    return classify_resource_url(
        url
    )


def classify_resource_scope(
    resource_url: str | None,
    page_url: str | None,
) -> str:
    """Determine whether a resource is internal or external."""

    if not resource_url or not page_url:
        return "unknown"

    try:

        resource_host = urlsplit(
            resource_url
        ).hostname

        page_host = urlsplit(
            page_url
        ).hostname

        if not resource_host or not page_host:
            return "unknown"

        if resource_host.lower() == page_host.lower():
            return "internal"

        return "external"

    except ValueError:

        return "unknown"


# ============================================================
# SRCSET EXTRACTION
# ============================================================

def parse_srcset(
    value: str | None,
) -> list[dict[str, Any]]:
    """
    Parse srcset candidates, including data URLs containing commas.

    Preserves candidate order, raw candidate strings and descriptors.
    """

    if not value:
        return []

    candidates = []
    position = 0
    length = len(value)

    while position < length:

        # Skip whitespace and candidate separators.
        while position < length and (
            value[position].isspace()
            or value[position] == ","
        ):
            position += 1

        if position >= length:
            break

        candidate_start = position

        # A URL continues until whitespace. Commas inside
        # data URLs must not be treated as separators here.
        url_start = position

        while (
            position < length
            and not value[position].isspace()
        ):
            position += 1

        raw_url = value[url_start:position]

        # A trailing comma means the URL has no descriptor.
        trailing_comma = raw_url.endswith(",")

        url = raw_url.rstrip(",")

        if not url:
            continue

        descriptors = []

        if not trailing_comma:

            # Collect descriptors until the next candidate comma.
            while position < length:

                while (
                    position < length
                    and value[position].isspace()
                ):
                    position += 1

                if position >= length:
                    break

                if value[position] == ",":
                    position += 1
                    break

                descriptor_start = position

                while (
                    position < length
                    and not value[position].isspace()
                    and value[position] != ","
                ):
                    position += 1

                descriptor_value = value[
                    descriptor_start:position
                ]

                if descriptor_value:
                    descriptors.append(
                        descriptor_value
                    )

                if (
                    position < length
                    and value[position] == ","
                ):
                    position += 1
                    break

        descriptor = (
            descriptors[0]
            if descriptors
            else None
        )

        match = (
            re.fullmatch(
                r"(\d+(?:\.\d+)?)(w|x)",
                descriptor,
                re.IGNORECASE,
            )
            if descriptor
            else None
        )

        descriptor_type = None
        parsed_descriptor_value = None

        if match:

            parsed_descriptor_value = float(
                match.group(1)
            )

            descriptor_type = (
                "width"
                if match.group(2).lower() == "w"
                else "density"
            )

        raw_candidate = value[
            candidate_start:position
        ].strip().rstrip(",")

        candidates.append({
            "candidate_index": len(candidates) + 1,
            "url": url,
            "descriptor": descriptor,
            "descriptor_type": descriptor_type,
            "descriptor_value": parsed_descriptor_value,
            "valid_descriptor": (
                descriptor is None
                or descriptor_type is not None
            ),
            "raw_candidate": raw_candidate,
        })

    return candidates


# ============================================================
# CSS EXTRACTION
# ============================================================

def extract_css_references(
    css_text: str | None,
) -> list[dict[str, Any]]:
    """Extract url() and @import references from CSS."""

    if not css_text:
        return []

    results = []

    # --------------------------------------------------------
    # url() references
    # --------------------------------------------------------

    for match in CSS_URL_PATTERN.finditer(
        css_text
    ):

        raw_url = (
            match.group("quoted")
            if match.group("quoted") is not None
            else match.group("unquoted")
        )

        raw_url = str(
            raw_url or ""
        ).strip()

        if not raw_url:
            continue

        results.append({
            "url": raw_url,
            "reference_type": "css_url",
            "raw_reference": match.group(0),
            "position": match.start(),
        })

    # --------------------------------------------------------
    # @import references
    # --------------------------------------------------------

    for match in CSS_IMPORT_PATTERN.finditer(
        css_text
    ):

        raw_url = (
            match.group("quoted")
            if match.group("quoted") is not None
            else match.group("url")
        )

        raw_url = str(
            raw_url or ""
        ).strip()

        if not raw_url:
            continue

        results.append({
            "url": raw_url,
            "reference_type": "css_import",
            "raw_reference": match.group(0),
            "position": match.start(),
        })

    # Preserve document order.
    results.sort(
        key=lambda item: item["position"]
    )

    # Do not remove duplicate references.
    return results


# ============================================================
# DATA MODELS
# ============================================================

@dataclass(slots=True)
class ResourceOccurrence:
    """One resource reference or browser request occurrence."""

    occurrence_id: str

    occurrence_index: int

    source: str

    page_id: str | None

    page_url: str | None

    resource_id: str | None

    raw_url: str | None

    resolved_url: str | None

    normalized_url: str | None

    url_scheme: str | None

    url_valid: bool

    url_error: str | None

    resource_type: str

    reference_type: str

    tag_name: str | None

    dom_path: str | None

    source_attribute: str | None

    initiator_type: str | None

    initiator_url: str | None

    request_method: str | None

    status_code: int | None

    status_state: str

    mime_type: str | None

    file_size_bytes: int | None

    transfer_size_bytes: int | None

    request_priority: str | None

    timing: dict[str, Any]

    redirect_chain: list[str]

    request_headers: dict[str, str]

    response_headers: dict[str, str]

    cache_status: str | None

    third_party: bool

    source_details: dict[str, Any] = field(
        default_factory=dict
    )

    timestamp: str = field(
        default_factory=utc_now
    )

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(slots=True)
class ResourceRecord:
    """One unique resource aggregated across observations."""

    resource_id: str

    resource_key: str

    url: str | None

    normalized_url: str | None

    hostname: str | None

    resource_type: str

    mime_type: str | None

    status_code: int | None

    status_state: str

    file_size_bytes: int | None

    transfer_size_bytes: int | None

    request_method: str | None

    third_party: bool

    first_seen_at: str

    last_seen_at: str

    occurrence_count: int

    source_types: list[str]

    page_ids: list[str]

    page_urls: list[str]

    request_initiators: list[str]

    redirect_chain: list[str]

    timing: dict[str, Any]

    request_headers: dict[str, str]

    response_headers: dict[str, str]

    cache_status: str | None

    browser_observed: bool

    html_referenced: bool

    metadata_available: bool

    metadata: dict[str, Any] = field(
        default_factory=dict
    )

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(slots=True)
class PageResourceRelationship:
    """One relationship between a page and a unique resource."""

    relationship_id: str

    page_id: str | None

    page_url: str

    resource_id: str

    resource_url: str | None

    resource_type: str

    occurrence_ids: list[str]

    occurrence_count: int

    reference_sources: list[str]

    reference_types: list[str]

    browser_requested: bool

    html_referenced: bool

    status_code: int | None

    status_state: str

    first_seen_at: str

    last_seen_at: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(slots=True)
class ResourceDiagnostic:
    """One resource extraction or observation diagnostic."""

    category: str

    message: str

    severity: str

    source: str

    page_id: str | None = None

    page_url: str | None = None

    resource_id: str | None = None

    occurrence_id: str | None = None

    details: dict[str, Any] = field(
        default_factory=dict
    )

    timestamp: str = field(
        default_factory=utc_now
    )

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(slots=True)
class ResourceExtractionResult:
    """Complete extraction output for one page."""

    page_id: str | None

    page_url: str

    extracted_at: str

    occurrences: list[ResourceOccurrence] = field(
        default_factory=list
    )

    resources: list[ResourceRecord] = field(
        default_factory=list
    )

    relationships: list[
        PageResourceRelationship
    ] = field(default_factory=list)

    diagnostics: list[ResourceDiagnostic] = field(
        default_factory=list
    )

    summary: dict[str, Any] = field(
        default_factory=dict
    )

    source_html_available: bool = False

    rendered_html_available: bool = False

    browser_observations_available: bool = False

    extraction_status: str = "complete"

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


# ============================================================
# RESOURCE IDENTIFIERS
# ============================================================

def _resource_key(
    url: str | None,
    method: str | None,
) -> str:

    identity = "|".join([
        (method or "GET").upper(),
        url or "",
    ])

    return _sha256(identity)


def _resource_id(
    url: str | None,
    method: str | None,
) -> str:

    return (
        "resource_"
        + _resource_key(
            url,
            method,
        )[:20]
    )


def _occurrence_id(
    page_url: str | None,
    source: str,
    index: int,
    raw_url: str | None,
) -> str:

    identity = "|".join([
        page_url or "",
        source,
        str(index),
        raw_url or "",
    ])

    return (
        "resource_occurrence_"
        + _sha256(identity)[:20]
    )


def _relationship_id(
    page_url: str,
    resource_id: str,
) -> str:

    return (
        "page_resource_"
        + _sha256(
            page_url + "|" + resource_id
        )[:20]
    )


# ============================================================
# DOM RESOURCE EXTRACTION
# ============================================================

def _first_attribute(
    tag: Tag,
    names: Iterable[str],
) -> tuple[str | None, str | None]:

    for name in names:

        if tag.has_attr(name):

            value = tag.get(name)

            return (
                name,
                str(value)
                if value is not None
                else "",
            )

    return None, None


def _rel_tokens(
    tag: Tag,
) -> set[str]:

    value = tag.get(
        "rel",
        [],
    )

    if isinstance(value, str):
        value = value.split()

    return {
        str(item).lower()
        for item in value
    }


def _resource_type_from_tag(
    tag: Tag,
    *,
    rel_tokens: set[str] | None = None,
) -> str:

    name = tag.name.lower()

    if name == "script":
        return "script"

    if name == "link":

        rel = rel_tokens or set()

        if "stylesheet" in rel:
            return "stylesheet"

        if (
            "icon" in rel
            or "apple-touch-icon" in rel
            or "mask-icon" in rel
        ):
            return "image"

        if "manifest" in rel:
            return "manifest"

        if "modulepreload" in rel:
            return "script"

        if "preload" in rel:

            as_type = str(
                tag.get(
                    "as",
                    "",
                )
            ).lower()

            return RESOURCE_TYPE_MAP.get(
                as_type,
                "other",
            )

        if "prefetch" in rel:
            return "other"

        if "preconnect" in rel:
            return "connection"

        if "dns-prefetch" in rel:
            return "connection"

    if name in {
        "img",
        "image",
    }:
        return "image"

    if name == "source":

        parent = tag.parent

        if isinstance(parent, Tag):

            if parent.name == "picture":
                return "image"

            if parent.name in {
                "video",
                "audio",
            }:
                return "media"

        return "other"

    if name in {
        "video",
        "audio",
        "track",
    }:
        return "media"

    if name == "iframe":
        return "document"

    if name in {
        "object",
        "embed",
    }:
        return "document"

    if name == "input":

        if str(
            tag.get(
                "type",
                "",
            )
        ).lower() == "image":

            return "image"

    return "other"


def _reference_type_from_tag(
    tag: Tag,
    attribute: str,
    rel_tokens: set[str] | None = None,
) -> str:

    if attribute.startswith("data-"):
        return "lazy_attribute"

    if attribute in {
        "srcset",
        "data-srcset",
        "data-lazy-srcset",
        "data-original-srcset",
    }:
        return "srcset"

    if attribute == "poster":
        return "video_poster"

    if tag.name == "link":

        rel = rel_tokens or set()

        if "preload" in rel:
            return "preload"

        if "modulepreload" in rel:
            return "modulepreload"

        if "prefetch" in rel:
            return "prefetch"

        if "preconnect" in rel:
            return "preconnect"

        if "dns-prefetch" in rel:
            return "dns_prefetch"

        return "link_reference"

    return "html_attribute"


def _create_dom_occurrence(
    *,
    index: int,
    source: str,
    page_url: str,
    page_id: str | None,
    tag: Tag,
    raw_url: str | None,
    base_url: str,
    attribute: str,
    resource_type: str,
    reference_type: str,
    details: dict[str, Any] | None = None,
) -> ResourceOccurrence:
    """Create one HTML-referenced resource observation."""

    resolved = resolve_resource_url(
        raw_url,
        base_url,
    )

    normalized = resolved[
        "normalized_url"
    ]

    resource_id = (
        _resource_id(
            normalized or resolved["resolved_url"],
            "GET",
        )
        if normalized or resolved["resolved_url"]
        else None
    )

    hostname = resolved[
        "hostname"
    ]

    third_party = (
        classify_resource_scope(
            resolved["resolved_url"],
            page_url,
        ) == "external"
    )

    return ResourceOccurrence(
        occurrence_id=_occurrence_id(
            page_url,
            source,
            index,
            raw_url,
        ),
        occurrence_index=index,
        source=source,
        page_id=page_id,
        page_url=page_url,
        resource_id=resource_id,
        raw_url=raw_url,
        resolved_url=resolved["resolved_url"],
        normalized_url=normalized,
        url_scheme=resolved["scheme"],
        url_valid=resolved["valid"],
        url_error=resolved["error"],
        resource_type=resource_type,
        reference_type=reference_type,
        tag_name=tag.name,
        dom_path=_get_dom_path(tag),
        source_attribute=attribute,
        initiator_type="html_element",
        initiator_url=None,
        request_method="GET",
        status_code=None,
        status_state="not_observed",
        mime_type=None,
        file_size_bytes=None,
        transfer_size_bytes=None,
        request_priority=None,
        timing={},
        redirect_chain=[],
        request_headers={},
        response_headers={},
        cache_status=None,
        third_party=third_party,
        source_details=details or {},
    )


def _extract_srcset_occurrences(
    *,
    tag: Tag,
    source: str,
    page_url: str,
    page_id: str | None,
    base_url: str,
    start_index: int,
    resource_type: str,
) -> list[ResourceOccurrence]:

    results = []

    for attribute in SRCSET_ATTRIBUTES:

        if not tag.has_attr(attribute):
            continue

        raw_value = str(
            tag.get(attribute, "")
        )

        candidates = parse_srcset(
            raw_value
        )

        for candidate in candidates:

            index = start_index + len(results) + 1

            results.append(
                _create_dom_occurrence(
                    index=index,
                    source=source,
                    page_url=page_url,
                    page_id=page_id,
                    tag=tag,
                    raw_url=candidate["url"],
                    base_url=base_url,
                    attribute=attribute,
                    resource_type=resource_type,
                    reference_type="srcset_candidate",
                    details={
                        "srcset_raw": raw_value,
                        "candidate": candidate,
                    },
                )
            )

    return results


def extract_html_resource_occurrences(
    soup: BeautifulSoup,
    *,
    page_url: str,
    page_id: str | None,
    source: str,
    base_url: str,
    start_index: int = 0,
) -> list[ResourceOccurrence]:
    """
    Extract resource references from HTML in document order.

    Anchor navigation links are intentionally excluded.
    Link elements are included only when they represent
    resources, hints or embedded application assets.
    """

    results = []

    index = start_index

    for tag in soup.find_all(True):

        if not isinstance(tag, Tag):
            continue

        name = tag.name.lower()

        rel = _rel_tokens(tag)

        resource_type = _resource_type_from_tag(
            tag,
            rel_tokens=rel,
        )

        # ----------------------------------------------------
        # Resource-bearing HTML attributes
        # ----------------------------------------------------

        attributes = []

        if name in {
            "img",
            "image",
            "script",
            "iframe",
            "frame",
            "embed",
            "object",
            "audio",
            "video",
            "track",
            "source",
            "input",
        }:

            if name == "image":

                attributes = [
                    "href",
                    "xlink:href",
                ]

            elif name == "object":

                attributes = [
                    "data",
                ]

            elif name == "input":

                if resource_type == "image":
                    attributes = ["src"]

            elif name == "video":

                attributes = [
                    "src",
                    "poster",
                ]

            else:

                attributes = [
                    "src",
                ]

        elif name == "link":

            resource_rel = {
                "stylesheet",
                "icon",
                "apple-touch-icon",
                "mask-icon",
                "manifest",
                "preload",
                "modulepreload",
                "prefetch",
                "preconnect",
                "dns-prefetch",
            }

            if rel.intersection(
                resource_rel
            ):

                attributes = [
                    "href",
                ]

        # ----------------------------------------------------
        # Standard and lazy attributes
        # ----------------------------------------------------

        for attribute in attributes:

            if not tag.has_attr(attribute):
                continue

            raw_url = str(
                tag.get(attribute, "")
            )

            index += 1

            reference_type = (
                _reference_type_from_tag(
                    tag,
                    attribute,
                    rel,
                )
            )

            results.append(
                _create_dom_occurrence(
                    index=index,
                    source=source,
                    page_url=page_url,
                    page_id=page_id,
                    tag=tag,
                    raw_url=raw_url,
                    base_url=base_url,
                    attribute=attribute,
                    resource_type=resource_type,
                    reference_type=reference_type,
                    details={
                        "rel": sorted(rel),
                        "as": tag.get("as"),
                        "type": tag.get("type"),
                        "media": tag.get("media"),
                        "crossorigin": tag.get("crossorigin"),
                        "integrity": tag.get("integrity"),
                    },
                )
            )

        # ----------------------------------------------------
        # Lazy-loading source attributes
        # ----------------------------------------------------

        for attribute in LAZY_SOURCE_ATTRIBUTES:

            if not tag.has_attr(attribute):
                continue

            raw_url = str(
                tag.get(attribute, "")
            )

            index += 1

            results.append(
                _create_dom_occurrence(
                    index=index,
                    source=source,
                    page_url=page_url,
                    page_id=page_id,
                    tag=tag,
                    raw_url=raw_url,
                    base_url=base_url,
                    attribute=attribute,
                    resource_type=resource_type,
                    reference_type="lazy_attribute",
                )
            )

        # ----------------------------------------------------
        # Responsive srcset candidates
        # ----------------------------------------------------

        candidates = _extract_srcset_occurrences(
            tag=tag,
            source=source,
            page_url=page_url,
            page_id=page_id,
            base_url=base_url,
            start_index=index,
            resource_type=resource_type,
        )

        results.extend(candidates)

        index += len(candidates)

        # ----------------------------------------------------
        # Inline CSS
        # ----------------------------------------------------

        style_value = tag.get(
            "style"
        )

        if style_value:

            css_references = extract_css_references(
                str(style_value)
            )

            for reference in css_references:

                index += 1

                results.append(
                    _create_dom_occurrence(
                        index=index,
                        source=source,
                        page_url=page_url,
                        page_id=page_id,
                        tag=tag,
                        raw_url=reference["url"],
                        base_url=base_url,
                        attribute="style",
                        resource_type=classify_resource_url(
                            reference["url"]
                        ),
                        reference_type=reference[
                            "reference_type"
                        ],
                        details={
                            "css_declaration": reference[
                                "raw_reference"
                            ],
                        },
                    )
                )

    # --------------------------------------------------------
    # Embedded style blocks
    # --------------------------------------------------------

    for style_tag in soup.find_all("style"):

        css_text = style_tag.get_text(
            strip=False
        )

        for reference in extract_css_references(
            css_text
        ):

            index += 1

            results.append(
                _create_dom_occurrence(
                    index=index,
                    source=source,
                    page_url=page_url,
                    page_id=page_id,
                    tag=style_tag,
                    raw_url=reference["url"],
                    base_url=base_url,
                    attribute="embedded_css",
                    resource_type=classify_resource_url(
                        reference["url"]
                    ),
                    reference_type=reference[
                        "reference_type"
                    ],
                    details={
                        "css_declaration": reference[
                            "raw_reference"
                        ],
                        "stylesheet_hash": _sha256(
                            css_text
                        ),
                    },
                )
            )

    return results


# ============================================================
# EXTERNAL STYLESHEET CONTENT EXTRACTION
# ============================================================

def extract_external_stylesheet_resources(
    stylesheet_contents: Mapping[str, str | bytes] | None,
    *,
    page_url: str,
    page_id: str | None,
    base_url: str | None = None,
    source: str = "external_stylesheet",
    start_index: int = 0,
) -> list[ResourceOccurrence]:
    """
    Extract resource references from stylesheet content
    that the crawler has already obtained.

    This function does not download stylesheets.
    """

    if not stylesheet_contents:
        return []

    results = []

    index = start_index

    for stylesheet_url, content in stylesheet_contents.items():

        css_text = _extract_html(
            content
        )

        if css_text is None:
            continue

        stylesheet_base = (
            str(stylesheet_url)
            if stylesheet_url
            else base_url
        )

        for reference in extract_css_references(
            css_text
        ):

            index += 1

            resolved = resolve_resource_url(
                reference["url"],
                stylesheet_base,
            )

            resource_url = (
                resolved["normalized_url"]
                or resolved["resolved_url"]
            )

            resource_id = (
                _resource_id(
                    resource_url,
                    "GET",
                )
                if resource_url
                else None
            )

            results.append(
                ResourceOccurrence(
                    occurrence_id=_occurrence_id(
                        page_url,
                        source,
                        index,
                        reference["url"],
                    ),
                    occurrence_index=index,
                    source=source,
                    page_id=page_id,
                    page_url=page_url,
                    resource_id=resource_id,
                    raw_url=reference["url"],
                    resolved_url=resolved[
                        "resolved_url"
                    ],
                    normalized_url=resolved[
                        "normalized_url"
                    ],
                    url_scheme=resolved["scheme"],
                    url_valid=resolved["valid"],
                    url_error=resolved["error"],
                    resource_type=classify_resource_url(
                        resource_url
                    ),
                    reference_type=reference[
                        "reference_type"
                    ],
                    tag_name="stylesheet",
                    dom_path=None,
                    source_attribute="stylesheet_content",
                    initiator_type="external_stylesheet",
                    initiator_url=str(
                        stylesheet_url
                    ),
                    request_method="GET",
                    status_code=None,
                    status_state="not_observed",
                    mime_type=None,
                    file_size_bytes=None,
                    transfer_size_bytes=None,
                    request_priority=None,
                    timing={},
                    redirect_chain=[],
                    request_headers={},
                    response_headers={},
                    cache_status=None,
                    third_party=(
                        classify_resource_scope(
                            resolved["resolved_url"],
                            page_url,
                        ) == "external"
                    ),
                    source_details={
                        "stylesheet_url": str(
                            stylesheet_url
                        ),
                        "css_declaration": reference[
                            "raw_reference"
                        ],
                        "stylesheet_hash": _sha256(
                            css_text
                        ),
                    },
                )
            )

    return results


# ============================================================
# BROWSER OBSERVATION NORMALIZATION
# ============================================================

def _browser_resource_type(
    observation: Any,
) -> str:

    value = _get_value(
        observation,
        "resource_type",
        "resourceType",
        "type",
        "request_type",
    )

    return classify_resource(
        value
    )


def _browser_timing(
    observation: Any,
) -> dict[str, Any]:

    timing = _get_value(
        observation,
        "timing",
        "timings",
        "resource_timing",
    )

    if timing is None:
        return {}

    if isinstance(timing, Mapping):
        return dict(timing)

    result = {}

    for name in (
        "start_time",
        "startTime",
        "duration",
        "request_start",
        "response_start",
        "response_end",
        "domain_lookup",
        "connect",
        "secure_connection",
        "transfer_size",
        "encoded_body_size",
        "decoded_body_size",
        "ttfb_ms",
        "total_ms",
    ):

        value = _get_value(
            timing,
            name,
        )

        if value is not None:
            result[name] = value

    return result


def _browser_redirect_chain(
    observation: Any,
) -> list[str]:

    value = _get_value(
        observation,
        "redirect_chain",
        "redirects",
    )

    if not value:
        return []

    if isinstance(value, str):
        return [value]

    results = []

    try:

        for item in value:

            if isinstance(item, str):

                results.append(item)

            else:

                url = _get_value(
                    item,
                    "url",
                    "location",
                    "final_url",
                )

                if url:
                    results.append(str(url))

    except TypeError:

        return []

    return results


def _browser_headers(
    observation: Any,
    *names: str,
) -> dict[str, str]:

    headers = _get_value(
        observation,
        *names,
    )

    return _normalize_header_mapping(
        headers
    )


def normalize_browser_observation(
    observation: Any,
    *,
    page_url: str,
    page_id: str | None,
    index: int,
) -> ResourceOccurrence | None:
    """
    Convert a browser request/response observation into
    a normalized resource occurrence.

    Accepts mappings, dataclasses and compatible objects.
    """

    request = _get_value(
        observation,
        "request",
        default=observation,
    )

    response = _get_value(
        observation,
        "response",
    )

    raw_url = _get_value(
        observation,
        "url",
        "request_url",
    )

    if raw_url is None:

        raw_url = _get_value(
            request,
            "url",
        )

    if raw_url is None:
        return None

    raw_url = str(
        raw_url
    )

    resolved = resolve_resource_url(
        raw_url,
        page_url,
    )

    method = _get_value(
        observation,
        "method",
        "request_method",
    )

    if method is None:

        method = _get_value(
            request,
            "method",
        )

    method = str(
        method or "GET"
    ).upper()

    status = _get_value(
        observation,
        "status",
        "status_code",
        "http_status",
    )

    if status is None:

        status = _get_value(
            response,
            "status",
        )

    status_code = _safe_int(
        status
    )

    status_state = (
        "observed"
        if status_code is not None
        else "not_observed"
    )

    response_headers = _browser_headers(
        observation,
        "response_headers",
        "headers",
    )

    if not response_headers and response is not None:

        response_headers = _browser_headers(
            response,
            "headers",
        )

    request_headers = _browser_headers(
        observation,
        "request_headers",
        "request_headers_all",
    )

    if not request_headers:

        request_headers = _browser_headers(
            request,
            "headers",
        )

    mime_type = _get_value(
        observation,
        "mime_type",
        "content_type",
    )

    if mime_type is None:

        mime_type = response_headers.get(
            "content-type"
        )

    if mime_type:

        mime_type = str(
            mime_type
        ).split(";")[0].strip().lower()

    file_size = _safe_int(
        _get_value(
            observation,
            "file_size_bytes",
            "content_length",
            "encoded_body_size",
        )
    )

    if file_size is None:

        file_size = _safe_int(
            response_headers.get(
                "content-length"
            )
        )

    transfer_size = _safe_int(
        _get_value(
            observation,
            "transfer_size_bytes",
            "transfer_size",
        )
    )

    resource_type = classify_resource(
        _browser_resource_type(
            observation
        ),
        mime_type=mime_type,
        url=resolved["resolved_url"],
    )

    initiator = _get_value(
        observation,
        "initiator",
        "initiator_type",
        "source",
    )

    initiator_type = None
    initiator_url = None

    if isinstance(initiator, Mapping):

        initiator_type = initiator.get(
            "type"
        )

        initiator_url = initiator.get(
            "url"
        )

    elif initiator is not None:

        initiator_type = str(
            initiator
        )

    priority = _get_value(
        observation,
        "priority",
        "request_priority",
    )

    cache_status = _get_value(
        observation,
        "cache_status",
        "cache",
    )

    if cache_status is not None:
        cache_status = str(cache_status)

    redirect_chain = _browser_redirect_chain(
        observation
    )

    final_url = _get_value(
        observation,
        "final_url",
    )

    if final_url:

        final_url = str(
            final_url
        )

        if final_url not in redirect_chain:
            redirect_chain.append(final_url)

    normalized = resolved[
        "normalized_url"
    ]

    resource_identity = (
        normalized
        or resolved["resolved_url"]
    )

    resource_id = (
        _resource_id(
            resource_identity,
            method,
        )
        if resource_identity
        else None
    )

    return ResourceOccurrence(
        occurrence_id=_occurrence_id(
            page_url,
            "browser",
            index,
            raw_url,
        ),
        occurrence_index=index,
        source="browser",
        page_id=page_id,
        page_url=page_url,
        resource_id=resource_id,
        raw_url=raw_url,
        resolved_url=resolved["resolved_url"],
        normalized_url=normalized,
        url_scheme=resolved["scheme"],
        url_valid=resolved["valid"],
        url_error=resolved["error"],
        resource_type=resource_type,
        reference_type="browser_request",
        tag_name=None,
        dom_path=None,
        source_attribute=None,
        initiator_type=(
            str(initiator_type)
            if initiator_type is not None
            else None
        ),
        initiator_url=(
            str(initiator_url)
            if initiator_url is not None
            else None
        ),
        request_method=method,
        status_code=status_code,
        status_state=status_state,
        mime_type=mime_type,
        file_size_bytes=file_size,
        transfer_size_bytes=transfer_size,
        request_priority=(
            str(priority)
            if priority is not None
            else None
        ),
        timing=_browser_timing(
            observation
        ),
        redirect_chain=redirect_chain,
        request_headers=request_headers,
        response_headers=response_headers,
        cache_status=cache_status,
        third_party=(
            classify_resource_scope(
                resolved["resolved_url"],
                page_url,
            ) == "external"
        ),
        source_details={
            "browser_resource_type": _get_value(
                observation,
                "resource_type",
                "resourceType",
                "type",
            ),
            "browser_final_url": final_url,
            "failure": _get_value(
                observation,
                "failure",
                "error",
                "failure_text",
            ),
            "from_service_worker": _get_value(
                observation,
                "from_service_worker",
            ),
            "from_cache": _get_value(
                observation,
                "from_cache",
            ),
        },
    )


def extract_browser_resources(
    observations: Iterable[Any] | None,
    *,
    page_url: str,
    page_id: str | None = None,
    start_index: int = 0,
) -> list[ResourceOccurrence]:
    """Normalize all browser-observed resource requests."""

    results = []

    if observations is None:
        return results

    for observation in observations:

        try:

            index = start_index + len(results) + 1

            item = normalize_browser_observation(
                observation,
                page_url=page_url,
                page_id=page_id,
                index=index,
            )

            if item is not None:
                results.append(item)

        except Exception:

            LOGGER.exception(
                "Failed to normalize a browser resource observation."
            )

    return results


# ============================================================
# RESOURCE RECORD AGGREGATION
# ============================================================

def _merge_unique(
    existing: list[str],
    values: Iterable[Any],
) -> list[str]:

    result = list(existing)

    seen = set(result)

    for value in values:

        if value is None:
            continue

        value = str(value)

        if value not in seen:

            result.append(value)

            seen.add(value)

    return result


def build_resource_records(
    occurrences: list[ResourceOccurrence],
) -> list[ResourceRecord]:
    """
    Deduplicate resource records while preserving all
    occurrences separately.
    """

    groups = defaultdict(list)

    for occurrence in occurrences:

        if not occurrence.resource_id:
            continue

        groups[
            occurrence.resource_id
        ].append(occurrence)

    records = []

    for resource_id, items in groups.items():

        first = items[0]

        status_observations = [
            item.status_code
            for item in items
            if item.status_code is not None
        ]

        latest_status = (
            status_observations[-1]
            if status_observations
            else None
        )

        mime_types = [
            item.mime_type
            for item in items
            if item.mime_type
        ]

        file_sizes = [
            item.file_size_bytes
            for item in items
            if item.file_size_bytes is not None
        ]

        transfer_sizes = [
            item.transfer_size_bytes
            for item in items
            if item.transfer_size_bytes is not None
        ]

        methods = [
            item.request_method
            for item in items
            if item.request_method
        ]

        redirect_chain = []

        for item in items:

            redirect_chain = _merge_unique(
                redirect_chain,
                item.redirect_chain,
            )

        timing = {}

        for item in items:

            for key, value in item.timing.items():

                if value is not None:
                    timing[key] = value

        request_headers = {}

        response_headers = {}

        for item in items:

            request_headers.update(
                item.request_headers
            )

            response_headers.update(
                item.response_headers
            )

        initiators = _merge_unique(
            [],
            [
                item.initiator_type
                for item in items
            ] + [
                item.initiator_url
                for item in items
            ],
        )

        source_types = _merge_unique(
            [],
            [
                item.source
                for item in items
            ],
        )

        page_ids = _merge_unique(
            [],
            [
                item.page_id
                for item in items
            ],
        )

        page_urls = _merge_unique(
            [],
            [
                item.page_url
                for item in items
            ],
        )

        host = None

        try:

            host = urlsplit(
                first.resolved_url or ""
            ).hostname

        except ValueError:

            pass

        records.append(
            ResourceRecord(
                resource_id=resource_id,
                resource_key=_resource_key(
                    first.normalized_url
                    or first.resolved_url,
                    first.request_method,
                ),
                url=(
                    first.resolved_url
                    or first.raw_url
                ),
                normalized_url=first.normalized_url,
                hostname=host,
                resource_type=first.resource_type,
                mime_type=(
                    mime_types[-1]
                    if mime_types
                    else None
                ),
                status_code=latest_status,
                status_state=(
                    "observed"
                    if latest_status is not None
                    else "not_observed"
                ),
                file_size_bytes=(
                    max(file_sizes)
                    if file_sizes
                    else None
                ),
                transfer_size_bytes=(
                    sum(transfer_sizes)
                    if transfer_sizes
                    else None
                ),
                request_method=(
                    methods[-1]
                    if methods
                    else "GET"
                ),
                third_party=any(
                    item.third_party
                    for item in items
                ),
                first_seen_at=items[0].timestamp,
                last_seen_at=items[-1].timestamp,
                occurrence_count=len(items),
                source_types=source_types,
                page_ids=page_ids,
                page_urls=page_urls,
                request_initiators=initiators,
                redirect_chain=redirect_chain,
                timing=timing,
                request_headers=request_headers,
                response_headers=response_headers,
                cache_status=next(
                    (
                        item.cache_status
                        for item in reversed(items)
                        if item.cache_status
                    ),
                    None,
                ),
                browser_observed=any(
                    item.source == "browser"
                    for item in items
                ),
                html_referenced=any(
                    item.source in {
                        "source_html",
                        "rendered_html",
                        "external_stylesheet",
                    }
                    for item in items
                ),
                metadata_available=any(
                    item.status_code is not None
                    or item.mime_type is not None
                    or item.file_size_bytes is not None
                    for item in items
                ),
                metadata={
                    "observed_status_codes": status_observations,
                    "observed_mime_types": mime_types,
                    "observed_file_sizes": file_sizes,
                    "observed_transfer_sizes": transfer_sizes,
                    "occurrence_sources": source_types,
                    "occurrence_count": len(items),
                },
            )
        )

    return records


# ============================================================
# PAGE-RESOURCE RELATIONSHIPS
# ============================================================

def build_page_resource_relationships(
    occurrences: list[ResourceOccurrence],
) -> list[PageResourceRelationship]:
    """
    Build one relationship per page and unique resource.

    Every occurrence remains accessible through occurrence_ids.
    """

    groups = defaultdict(list)

    for occurrence in occurrences:

        if not occurrence.resource_id:
            continue

        key = (
            occurrence.page_url or "",
            occurrence.resource_id,
        )

        groups[key].append(
            occurrence
        )

    relationships = []

    for (page_url, resource_id), items in groups.items():

        first = items[0]

        status = next(
            (
                item.status_code
                for item in reversed(items)
                if item.status_code is not None
            ),
            None,
        )

        relationships.append(
            PageResourceRelationship(
                relationship_id=_relationship_id(
                    page_url,
                    resource_id,
                ),
                page_id=first.page_id,
                page_url=page_url,
                resource_id=resource_id,
                resource_url=(
                    first.resolved_url
                    or first.raw_url
                ),
                resource_type=first.resource_type,
                occurrence_ids=[
                    item.occurrence_id
                    for item in items
                ],
                occurrence_count=len(items),
                reference_sources=_merge_unique(
                    [],
                    [
                        item.source
                        for item in items
                    ],
                ),
                reference_types=_merge_unique(
                    [],
                    [
                        item.reference_type
                        for item in items
                    ],
                ),
                browser_requested=any(
                    item.source == "browser"
                    for item in items
                ),
                html_referenced=any(
                    item.source in {
                        "source_html",
                        "rendered_html",
                        "external_stylesheet",
                    }
                    for item in items
                ),
                status_code=status,
                status_state=(
                    "observed"
                    if status is not None
                    else "not_observed"
                ),
                first_seen_at=items[0].timestamp,
                last_seen_at=items[-1].timestamp,
            )
        )

    return relationships


# ============================================================
# SOURCE AND RENDERED COMPARISON
# ============================================================

def compare_resource_observations(
    source_occurrences: list[ResourceOccurrence],
    rendered_occurrences: list[ResourceOccurrence],
) -> dict[str, Any]:
    """Compare HTML resource observations without losing duplicates."""

    def signature(
        item: ResourceOccurrence,
    ) -> tuple[Any, ...]:

        return (
            item.resource_type,
            item.normalized_url
            or item.resolved_url
            or item.raw_url,
            item.reference_type,
            item.source_attribute,
        )

    source_signatures = [
        signature(item)
        for item in source_occurrences
    ]

    rendered_signatures = [
        signature(item)
        for item in rendered_occurrences
    ]

    source_counts = Counter(
        source_signatures
    )

    rendered_counts = Counter(
        rendered_signatures
    )

    added = []

    removed = []

    all_keys = list(
        dict.fromkeys(
            source_signatures
            + rendered_signatures
        )
    )

    for key in all_keys:

        source_count = source_counts[key]

        rendered_count = rendered_counts[key]

        if rendered_count > source_count:

            added.extend(
                [key] * (
                    rendered_count - source_count
                )
            )

        elif source_count > rendered_count:

            removed.extend(
                [key] * (
                    source_count - rendered_count
                )
            )

    return {
        "source_occurrence_count": len(
            source_occurrences
        ),
        "rendered_occurrence_count": len(
            rendered_occurrences
        ),
        "added_occurrence_count": len(added),
        "removed_occurrence_count": len(removed),
        "sequence_changed": (
            source_signatures != rendered_signatures
        ),
        "added_in_rendered": [
            list(item)
            for item in added
        ],
        "missing_from_rendered": [
            list(item)
            for item in removed
        ],
    }


# ============================================================
# DIAGNOSTICS
# ============================================================

def generate_resource_diagnostics(
    occurrences: list[ResourceOccurrence],
) -> list[ResourceDiagnostic]:

    diagnostics = []

    for occurrence in occurrences:

        if occurrence.url_error:

            diagnostics.append(
                ResourceDiagnostic(
                    category="invalid_resource_url",
                    message=occurrence.url_error,
                    severity="warning",
                    source=occurrence.source,
                    page_id=occurrence.page_id,
                    page_url=occurrence.page_url,
                    resource_id=occurrence.resource_id,
                    occurrence_id=occurrence.occurrence_id,
                    details={
                        "raw_url": occurrence.raw_url,
                    },
                )
            )

        if (
            occurrence.source == "browser"
            and occurrence.status_code is not None
            and occurrence.status_code >= 400
        ):

            diagnostics.append(
                ResourceDiagnostic(
                    category="resource_http_error",
                    message=(
                        f"Resource returned HTTP {occurrence.status_code}."
                    ),
                    severity=(
                        "warning"
                        if occurrence.status_code < 500
                        else "error"
                    ),
                    source="browser",
                    page_id=occurrence.page_id,
                    page_url=occurrence.page_url,
                    resource_id=occurrence.resource_id,
                    occurrence_id=occurrence.occurrence_id,
                    details={
                        "url": occurrence.resolved_url,
                        "status_code": occurrence.status_code,
                    },
                )
            )

        failure = occurrence.source_details.get(
            "failure"
        )

        if failure:

            diagnostics.append(
                ResourceDiagnostic(
                    category="browser_resource_failure",
                    message=str(failure),
                    severity="warning",
                    source="browser",
                    page_id=occurrence.page_id,
                    page_url=occurrence.page_url,
                    resource_id=occurrence.resource_id,
                    occurrence_id=occurrence.occurrence_id,
                    details={
                        "url": occurrence.resolved_url,
                    },
                )
            )

        if (
            occurrence.source == "browser"
            and occurrence.status_code is None
            and not failure
        ):

            diagnostics.append(
                ResourceDiagnostic(
                    category="resource_status_unavailable",
                    message=(
                        "Browser observation did not provide an HTTP status."
                    ),
                    severity="info",
                    source="browser",
                    page_id=occurrence.page_id,
                    page_url=occurrence.page_url,
                    resource_id=occurrence.resource_id,
                    occurrence_id=occurrence.occurrence_id,
                )
            )

        if occurrence.url_scheme in {
            "javascript",
            "vbscript",
        }:

            diagnostics.append(
                ResourceDiagnostic(
                    category="non_fetchable_resource_reference",
                    message=(
                        "Executable URL was retained but not classified as a fetchable resource."
                    ),
                    severity="info",
                    source=occurrence.source,
                    page_id=occurrence.page_id,
                    page_url=occurrence.page_url,
                    resource_id=occurrence.resource_id,
                    occurrence_id=occurrence.occurrence_id,
                )
            )

    return diagnostics


# ============================================================
# SUMMARY
# ============================================================

def build_resource_summary(
    occurrences: list[ResourceOccurrence],
    resources: list[ResourceRecord],
    relationships: list[PageResourceRelationship],
) -> dict[str, Any]:

    return {
        "total_occurrences": len(occurrences),
        "unique_resources": len(resources),
        "page_resource_relationships": len(relationships),
        "browser_observed_occurrences": sum(
            1
            for item in occurrences
            if item.source == "browser"
        ),
        "html_referenced_occurrences": sum(
            1
            for item in occurrences
            if item.source in {
                "source_html",
                "rendered_html",
                "external_stylesheet",
            }
        ),
        "third_party_resources": sum(
            1
            for item in resources
            if item.third_party
        ),
        "internal_resources": sum(
            1
            for item in resources
            if not item.third_party
        ),
        "observed_http_statuses": sum(
            1
            for item in resources
            if item.status_code is not None
        ),
        "failed_http_resources": sum(
            1
            for item in resources
            if (
                item.status_code is not None
                and item.status_code >= 400
            )
        ),
        "unknown_status_resources": sum(
            1
            for item in resources
            if item.status_code is None
        ),
        "resources_with_mime_type": sum(
            1
            for item in resources
            if item.mime_type
        ),
        "resources_with_size": sum(
            1
            for item in resources
            if item.file_size_bytes is not None
        ),
        "resources_with_timing": sum(
            1
            for item in resources
            if item.timing
        ),
        "redirected_resources": sum(
            1
            for item in resources
            if item.redirect_chain
        ),
        "resource_type_counts": dict(
            Counter(
                item.resource_type
                for item in resources
            )
        ),
        "occurrence_source_counts": dict(
            Counter(
                item.source
                for item in occurrences
            )
        ),
        "reference_type_counts": dict(
            Counter(
                item.reference_type
                for item in occurrences
            )
        ),
        "mime_type_counts": dict(
            Counter(
                item.mime_type
                for item in resources
                if item.mime_type
            )
        ),
        "third_party_hosts": sorted({
            item.hostname
            for item in resources
            if item.third_party and item.hostname
        }),
        "total_known_transfer_bytes": sum(
            item.transfer_size_bytes or 0
            for item in resources
        ),
    }


# ============================================================
# MAIN EXTRACTOR
# ============================================================

class ResourceExtractor:
    """
    Extract and correlate page-associated resource observations.

    Inputs:
    - Source HTML.
    - Rendered HTML.
    - Browser request observations.
    - Already-obtained external stylesheet contents.

    No network access or independent resource downloading.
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
        rendered_html: str | bytes | None = None,
        rendered: Any = None,
        browser_requests: Iterable[Any] | None = None,
        browser_observations: Iterable[Any] | None = None,
        stylesheet_contents: Mapping[
            str,
            str | bytes
        ] | None = None,
    ) -> ResourceExtractionResult:
        """
        Extract resources from all supplied observation sources.

        browser_requests and browser_observations are aliases.
        Supplying both combines their observations.
        """

        if not page_url:

            raise ValueError(
                "page_url is required."
            )

        extracted_at = utc_now()

        occurrences = []

        source_available = False

        rendered_available = False

        browser_available = False

        diagnostics = []

        # ----------------------------------------------------
        # Source HTML
        # ----------------------------------------------------

        source_html = _extract_html(
            html
        )

        if source_html is None:

            source_html = _extract_html(
                response
            )

        if source_html is not None:

            source_available = True

            try:

                soup = BeautifulSoup(
                    source_html,
                    self.parser,
                )

                base_tags = soup.find_all(
                    "base",
                    href=True,
                )

                base_url = page_url

                if base_tags:

                    candidate = urljoin(
                        page_url,
                        str(
                            base_tags[0].get(
                                "href",
                                "",
                            )
                        ),
                    )

                    try:

                        parsed = urlsplit(
                            candidate
                        )

                        if (
                            parsed.scheme.lower()
                            in {"http", "https"}
                            and parsed.hostname
                        ):

                            base_url = candidate

                    except ValueError:

                        pass

                source_occurrences = (
                    extract_html_resource_occurrences(
                        soup,
                        page_url=page_url,
                        page_id=page_id,
                        source="source_html",
                        base_url=base_url,
                    )
                )

                occurrences.extend(
                    source_occurrences
                )

            except Exception as exc:

                diagnostics.append(
                    ResourceDiagnostic(
                        category="source_html_extraction_error",
                        message=str(exc),
                        severity="error",
                        source="source_html",
                        page_id=page_id,
                        page_url=page_url,
                    )
                )

        # ----------------------------------------------------
        # Rendered HTML
        # ----------------------------------------------------

        rendered_value = _extract_html(
            rendered_html
        )

        if rendered_value is None:

            rendered_value = _extract_html(
                rendered
            )

        rendered_occurrences = []

        if rendered_value is not None:

            rendered_available = True

            try:

                rendered_soup = BeautifulSoup(
                    rendered_value,
                    self.parser,
                )

                rendered_base = page_url

                base_tags = rendered_soup.find_all(
                    "base",
                    href=True,
                )

                if base_tags:

                    candidate = urljoin(
                        page_url,
                        str(
                            base_tags[0].get(
                                "href",
                                "",
                            )
                        ),
                    )

                    try:

                        parsed = urlsplit(
                            candidate
                        )

                        if (
                            parsed.scheme.lower()
                            in {"http", "https"}
                            and parsed.hostname
                        ):

                            rendered_base = candidate

                    except ValueError:

                        pass

                rendered_occurrences = (
                    extract_html_resource_occurrences(
                        rendered_soup,
                        page_url=page_url,
                        page_id=page_id,
                        source="rendered_html",
                        base_url=rendered_base,
                        start_index=len(occurrences),
                    )
                )

                occurrences.extend(
                    rendered_occurrences
                )

            except Exception as exc:

                diagnostics.append(
                    ResourceDiagnostic(
                        category="rendered_html_extraction_error",
                        message=str(exc),
                        severity="error",
                        source="rendered_html",
                        page_id=page_id,
                        page_url=page_url,
                    )
                )

        # ----------------------------------------------------
        # Browser requests
        # ----------------------------------------------------

        observations = []

        if browser_requests is not None:

            observations.extend(
                list(browser_requests)
            )

        if browser_observations is not None:

            observations.extend(
                list(browser_observations)
            )

        browser_occurrences = []

        if observations:

            browser_available = True

            browser_occurrences = (
                extract_browser_resources(
                    observations,
                    page_url=page_url,
                    page_id=page_id,
                    start_index=len(occurrences),
                )
            )

            occurrences.extend(
                browser_occurrences
            )

        # ----------------------------------------------------
        # External stylesheet contents
        # ----------------------------------------------------

        stylesheet_occurrences = (
            extract_external_stylesheet_resources(
                stylesheet_contents,
                page_url=page_url,
                page_id=page_id,
                base_url=page_url,
                start_index=len(occurrences),
            )
        )

        occurrences.extend(
            stylesheet_occurrences
        )

        # ----------------------------------------------------
        # Rebuild stable occurrence indices and IDs
        # ----------------------------------------------------

        for index, item in enumerate(
            occurrences,
            start=1,
        ):

            item.occurrence_index = index

            item.occurrence_id = _occurrence_id(
                page_url,
                item.source,
                index,
                item.raw_url,
            )

        # ----------------------------------------------------
        # Unique resources
        # ----------------------------------------------------

        resources = build_resource_records(
            occurrences
        )

        # ----------------------------------------------------
        # Page-resource relationships
        # ----------------------------------------------------

        relationships = (
            build_page_resource_relationships(
                occurrences
            )
        )

        # ----------------------------------------------------
        # Diagnostics
        # ----------------------------------------------------

        diagnostics.extend(
            generate_resource_diagnostics(
                occurrences
            )
        )

        # ----------------------------------------------------
        # Source/rendered comparison
        # ----------------------------------------------------

        if source_available and rendered_available:

            differences = compare_resource_observations(
                [
                    item
                    for item in occurrences
                    if item.source == "source_html"
                ],
                [
                    item
                    for item in occurrences
                    if item.source == "rendered_html"
                ],
            )

            if differences["sequence_changed"]:

                diagnostics.append(
                    ResourceDiagnostic(
                        category="source_rendered_resource_difference",
                        message=(
                            "Resource references differ between source HTML and rendered HTML."
                        ),
                        severity="info",
                        source="combined",
                        page_id=page_id,
                        page_url=page_url,
                        details=differences,
                    )
                )

        # ----------------------------------------------------
        # Missing observation diagnostics
        # ----------------------------------------------------

        if not source_available:

            diagnostics.append(
                ResourceDiagnostic(
                    category="source_html_unavailable",
                    message=(
                        "Source HTML was not supplied. HTML resource extraction was unavailable."
                    ),
                    severity="warning",
                    source="source_html",
                    page_id=page_id,
                    page_url=page_url,
                )
            )

        if not rendered_available:

            diagnostics.append(
                ResourceDiagnostic(
                    category="rendered_html_unavailable",
                    message=(
                        "Rendered HTML was not supplied. Rendered resource comparison was unavailable."
                    ),
                    severity="info",
                    source="rendered_html",
                    page_id=page_id,
                    page_url=page_url,
                )
            )

        if not browser_available:

            diagnostics.append(
                ResourceDiagnostic(
                    category="browser_observations_unavailable",
                    message=(
                        "No browser resource observations were supplied."
                    ),
                    severity="info",
                    source="browser",
                    page_id=page_id,
                    page_url=page_url,
                )
            )

        # ----------------------------------------------------
        # Summary
        # ----------------------------------------------------

        summary = build_resource_summary(
            occurrences,
            resources,
            relationships,
        )

        # ----------------------------------------------------
        # Status
        # ----------------------------------------------------

        extraction_errors = any(
            item.severity == "error"
            for item in diagnostics
        )

        if extraction_errors:

            status = "partial"

        elif not source_available and not browser_available:

            status = "partial"

        elif diagnostics:

            status = "complete_with_diagnostics"

        else:

            status = "complete"

        return ResourceExtractionResult(
            page_id=page_id,
            page_url=page_url,
            extracted_at=extracted_at,
            occurrences=occurrences,
            resources=resources,
            relationships=relationships,
            diagnostics=diagnostics,
            summary=summary,
            source_html_available=source_available,
            rendered_html_available=rendered_available,
            browser_observations_available=browser_available,
            extraction_status=status,
        )


# ============================================================
# CONVENIENCE FUNCTIONS
# ============================================================

def extract_page_resources(
    *,
    page_url: str,
    page_id: str | None = None,
    html: str | bytes | None = None,
    response: Any = None,
    rendered_html: str | bytes | None = None,
    rendered: Any = None,
    browser_requests: Iterable[Any] | None = None,
    browser_observations: Iterable[Any] | None = None,
    stylesheet_contents: Mapping[
        str,
        str | bytes
    ] | None = None,
    parser: str = DEFAULT_PARSER,
) -> ResourceExtractionResult:
    """
    Convenience function for extracting all page resources.

    Example:

        result = extract_page_resources(
            page_url="https://example.com/",
            html=html,
            browser_requests=browser_requests,
        )

        print(result.summary)

        for resource in result.resources:

            print(
                resource.resource_type,
                resource.url,
                resource.status_code,
            )

        for relationship in result.relationships:

            print(
                relationship.page_url,
                relationship.resource_url,
                relationship.occurrence_count,
            )
    """

    extractor = ResourceExtractor(
        parser=parser,
    )

    return extractor.extract(
        page_url=page_url,
        page_id=page_id,
        html=html,
        response=response,
        rendered_html=rendered_html,
        rendered=rendered,
        browser_requests=browser_requests,
        browser_observations=browser_observations,
        stylesheet_contents=stylesheet_contents,
    )


def extract_resources_from_html(
    html: str | bytes,
    *,
    page_url: str,
    page_id: str | None = None,
    source: str = "source_html",
    parser: str = DEFAULT_PARSER,
) -> list[ResourceOccurrence]:
    """Extract HTML-referenced resources only."""

    if source not in {
        "source_html",
        "rendered_html",
    }:

        raise ValueError(
            "source must be source_html or rendered_html."
        )

    html_value = _extract_html(
        html
    )

    if html_value is None:
        return []

    soup = BeautifulSoup(
        html_value,
        parser,
    )

    base_url = page_url

    base_tags = soup.find_all(
        "base",
        href=True,
    )

    if base_tags:

        candidate = urljoin(
            page_url,
            str(
                base_tags[0].get(
                    "href",
                    "",
                )
            ),
        )

        try:

            parsed = urlsplit(
                candidate
            )

            if (
                parsed.scheme.lower()
                in {"http", "https"}
                and parsed.hostname
            ):

                base_url = candidate

        except ValueError:

            pass

    return extract_html_resource_occurrences(
        soup,
        page_url=page_url,
        page_id=page_id,
        source=source,
        base_url=base_url,
    )


def resources_to_records(
    occurrences: list[ResourceOccurrence],
) -> list[ResourceRecord]:
    """Convert resource occurrences into unique records."""

    return build_resource_records(
        occurrences
    )


def resources_to_relationships(
    occurrences: list[ResourceOccurrence],
) -> list[PageResourceRelationship]:
    """Build page-resource relationships."""

    return build_page_resource_relationships(
        occurrences
    )


# ============================================================
# PUBLIC EXPORTS
# ============================================================

__all__ = [
    "ResourceOccurrence",
    "ResourceRecord",
    "PageResourceRelationship",
    "ResourceDiagnostic",
    "ResourceExtractionResult",
    "ResourceExtractor",
    "extract_page_resources",
    "extract_resources_from_html",
    "extract_html_resource_occurrences",
    "extract_external_stylesheet_resources",
    "extract_browser_resources",
    "normalize_browser_observation",
    "resolve_resource_url",
    "classify_resource_url",
    "classify_resource",
    "classify_resource_scope",
    "parse_srcset",
    "extract_css_references",
    "build_resource_records",
    "build_page_resource_relationships",
    "compare_resource_observations",
    "generate_resource_diagnostics",
    "build_resource_summary",
    "resources_to_records",
    "resources_to_relationships",
    "normalize_text",
    "utc_now",
]
