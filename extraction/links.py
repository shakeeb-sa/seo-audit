
"""
SEO Auditor - Link Extraction

File: extraction/links.py
Module: F030

Responsibilities:
- Extract every HTML anchor occurrence.
- Extract area links and SVG anchor links.
- Preserve raw href values.
- Resolve relative URLs using the effective HTML base URL.
- Normalize destinations without losing original values.
- Extract anchor text and image alt text.
- Preserve title, rel, target and other relevant attributes.
- Classify internal, external and special-scheme links.
- Identify follow, nofollow, sponsored and UGC attributes.
- Identify empty anchors and missing href attributes.
- Identify image-only anchors.
- Identify link placement and DOM location.
- Detect repeated destinations without removing occurrences.
- Preserve fragments, query strings and special URL schemes.
- Compare source HTML and rendered DOM links.
- Generate extraction diagnostics.
- Preserve source page relationships.
- Leave destination status unknown until crawler data is available.

Integration:
- F020 crawler/url_manager.py
- F023 crawler/fetcher.py
- F025 crawler/renderer.py
- F030 extraction/links.py
- F038 extraction/page_data.py
- F044 analysis/internal_links.py

Important:
This module extracts link observations.
It does not independently crawl destinations,
determine broken-link status or generate SEO scores.

Python: 3.11+
HTML parsing: BeautifulSoup
URL handling: Python standard library
Optional domain extraction: tldextract

All individual link occurrences are preserved.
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
from urllib.parse import (
    parse_qsl,
    urlencode,
    urljoin,
    urlsplit,
    urlunsplit,
)

from bs4 import BeautifulSoup, Tag


# ============================================================
# OPTIONAL DEPENDENCIES
# ============================================================

try:
    import tldextract

except ImportError:
    tldextract = None


LOGGER = logging.getLogger(__name__)


# ============================================================
# CONSTANTS
# ============================================================

DEFAULT_PARSER = "html.parser"

VALID_SOURCES = frozenset({
    "source_html",
    "rendered_html",
})

LINK_TAGS = (
    "a",
    "area",
)

SPECIAL_SCHEMES = frozenset({
    "mailto",
    "tel",
    "javascript",
    "data",
    "blob",
    "file",
    "ftp",
    "sms",
    "geo",
    "intent",
    "whatsapp",
    "facetime",
})

NON_NAVIGABLE_SCHEMES = frozenset({
    "javascript",
    "data",
    "blob",
})

TRACKING_PARAMETERS = frozenset({
    "utm_source",
    "utm_medium",
    "utm_campaign",
    "utm_term",
    "utm_content",
    "gclid",
    "dclid",
    "fbclid",
    "msclkid",
})

BOILERPLATE_TAGS = frozenset({
    "nav",
    "header",
    "footer",
    "aside",
})

CONTENT_TAGS = frozenset({
    "main",
    "article",
    "section",
})

NON_CONTENT_TAGS = frozenset({
    "script",
    "style",
    "template",
    "noscript",
})

HIDDEN_STYLE_PATTERNS = (
    re.compile(
        r"display\s*:\s*none\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"visibility\s*:\s*hidden\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"content-visibility\s*:\s*hidden\b",
        re.IGNORECASE,
    ),
)

WHITESPACE_PATTERN = re.compile(
    r"\s+"
)


# ============================================================
# GENERAL HELPERS
# ============================================================

def utc_now() -> str:
    """Return an ISO-8601 UTC timestamp."""

    return datetime.now(
        timezone.utc
    ).isoformat()


def _get_value(
    obj: Any,
    *names: str,
    default: Any = None,
) -> Any:
    """Read values from dictionaries or compatible objects."""

    if isinstance(obj, Mapping):

        for name in names:

            if name in obj:
                return obj[name]

    if obj is not None:

        for name in names:

            if hasattr(obj, name):

                return getattr(obj, name)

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


def normalize_text(
    value: str | None,
) -> str:
    """Normalize anchor text without changing the raw observation."""

    if value is None:
        return ""

    value = unicodedata.normalize(
        "NFC",
        value,
    )

    value = value.replace(
        "\u00a0",
        " ",
    )

    return WHITESPACE_PATTERN.sub(
        " ",
        value,
    ).strip()


def _sha256(
    value: str,
) -> str:
    """Generate a stable SHA-256 hash."""

    return hashlib.sha256(
        value.encode(
            "utf-8",
            errors="replace",
        )
    ).hexdigest()


def _safe_attributes(
    tag: Tag,
) -> dict[str, Any]:
    """Preserve all parsed HTML attributes."""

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
    """
    Generate a CSS-like DOM path.

    This is an extraction locator, not a guaranteed
    unique browser selector.
    """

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


def _safe_urlsplit(
    value: str,
):
    """Parse a URL without allowing malformed input to crash extraction."""

    try:

        return urlsplit(
            value
        )

    except (ValueError, TypeError):

        return None


# ============================================================
# BASE URL EXTRACTION
# ============================================================

def extract_base_url(
    soup: BeautifulSoup,
    page_url: str | None,
) -> dict[str, Any]:
    """
    Extract and resolve the first effective HTML base href.

    HTML uses the first applicable base element.

    Multiple base elements are preserved as diagnostics
    by the caller.

    A malformed base href falls back to the page URL.
    """

    base_tags = soup.find_all(
        "base",
        href=True,
    )

    declared = (
        str(base_tags[0].get("href", "")).strip()
        if base_tags
        else None
    )

    effective = page_url

    valid = False

    if declared and page_url:

        try:

            candidate = urljoin(
                page_url,
                declared,
            )

            parsed = _safe_urlsplit(
                candidate
            )

            if (
                parsed
                and parsed.scheme.lower() in {
                    "http",
                    "https",
                }
                and parsed.hostname
            ):

                effective = candidate
                valid = True

        except (ValueError, TypeError):

            pass

    return {
        "declared_base_href": declared,
        "effective_base_url": effective,
        "base_href_present": bool(base_tags),
        "base_element_count": len(base_tags),
        "base_href_valid": valid,
    }


# ============================================================
# URL NORMALIZATION
# ============================================================

def normalize_destination_url(
    url: str | None,
    *,
    remove_fragment: bool = True,
    sort_query_parameters: bool = False,
    remove_tracking_parameters: bool = False,
) -> str | None:
    """
    Normalize an HTTP/HTTPS destination.

    Preserves query parameters by default.

    Does not silently remove potentially meaningful parameters.

    Normalization:
    - Lowercase scheme and hostname.
    - Remove default HTTP/HTTPS ports.
    - Remove fragments for crawl identity by default.
    - Preserve query string by default.
    - Preserve path case.
    - Preserve meaningful URL encoding.
    """

    if not url:
        return None

    parsed = _safe_urlsplit(
        url
    )

    if parsed is None:
        return None

    scheme = parsed.scheme.lower()

    if scheme not in {
        "http",
        "https",
    }:

        return url

    try:

        hostname = parsed.hostname

        if not hostname:
            return None

        hostname = hostname.lower()

        if ":" in hostname and not hostname.startswith("["):

            hostname = f"[{hostname}]"

        port = parsed.port

    except ValueError:

        return None

    netloc = hostname

    if parsed.username is not None:

        userinfo = parsed.username

        if parsed.password is not None:

            userinfo += (
                ":"
                + parsed.password
            )

        netloc = (
            userinfo
            + "@"
            + hostname
        )

    if port is not None:

        is_default = (
            scheme == "http" and port == 80
        ) or (
            scheme == "https" and port == 443
        )

        if not is_default:

            netloc += f":{port}"

    path = parsed.path or "/"

    query = parsed.query

    if remove_tracking_parameters and query:

        parameters = parse_qsl(
            query,
            keep_blank_values=True,
        )

        parameters = [
            (key, value)
            for key, value in parameters
            if key.lower() not in TRACKING_PARAMETERS
        ]

        query = urlencode(
            parameters,
            doseq=True,
        )

    if sort_query_parameters and query:

        parameters = parse_qsl(
            query,
            keep_blank_values=True,
        )

        parameters.sort()

        query = urlencode(
            parameters,
            doseq=True,
        )

    fragment = (
        ""
        if remove_fragment
        else parsed.fragment
    )

    return urlunsplit((
        scheme,
        netloc,
        path,
        query,
        fragment,
    ))


# ============================================================
# URL RESOLUTION
# ============================================================

def resolve_destination(
    raw_href: str | None,
    base_url: str | None,
) -> dict[str, Any]:
    """
    Resolve an href against the effective page base URL.

    Special schemes remain intact.

    Fragment-only URLs are resolved against the current
    document but remain identifiable as fragment links.
    """

    raw = (
        raw_href.strip()
        if raw_href is not None
        else None
    )

    result = {
        "raw_href": raw_href,
        "resolved_url": None,
        "normalized_url": None,
        "scheme": None,
        "link_type": "missing_href",
        "is_fragment_only": False,
        "is_query_only": False,
        "is_absolute": False,
        "is_relative": False,
        "is_special_scheme": False,
        "is_crawlable_http": False,
        "is_navigable": False,
        "resolution_error": None,
    }

    if raw is None or raw == "":

        return result

    # Preserve non-HTTP schemes.
    parsed_raw = _safe_urlsplit(
        raw
    )

    if parsed_raw is None:

        result["link_type"] = "invalid_url"

        result["resolution_error"] = (
            "URL parsing failed."
        )

        return result

    scheme = parsed_raw.scheme.lower()

    result["scheme"] = scheme or None

    if scheme in SPECIAL_SCHEMES:

        result.update({
            "resolved_url": raw,
            "link_type": (
                "non_navigable_scheme"
                if scheme in NON_NAVIGABLE_SCHEMES
                else f"{scheme}_link"
            ),
            "is_special_scheme": True,
            "is_crawlable_http": False,
            "is_navigable": (
                scheme not in NON_NAVIGABLE_SCHEMES
            ),
        })

        return result

    if scheme and scheme not in {
        "http",
        "https",
    }:

        result.update({
            "resolved_url": raw,
            "link_type": "unsupported_scheme",
            "is_special_scheme": True,
        })

        return result

    if raw.startswith("#"):

        result["is_fragment_only"] = True

    elif raw.startswith("?"):

        result["is_query_only"] = True

    result["is_absolute"] = (
        scheme in {
            "http",
            "https",
        }
        and bool(parsed_raw.netloc)
    )

    result["is_relative"] = (
        not result["is_absolute"]
    )

    try:

        if base_url:

            resolved = urljoin(
                base_url,
                raw,
            )

        else:

            resolved = raw

        parsed = _safe_urlsplit(
            resolved
        )

        if parsed is None:

            raise ValueError(
                "Resolved URL could not be parsed."
            )

        resolved_scheme = parsed.scheme.lower()

        result["scheme"] = (
            resolved_scheme or None
        )

        result["resolved_url"] = resolved

        if resolved_scheme in {
            "http",
            "https",
        }:

            if not parsed.hostname:

                result["link_type"] = "invalid_url"

                result["resolution_error"] = (
                    "HTTP URL has no hostname."
                )

                return result

            result["normalized_url"] = (
                normalize_destination_url(
                    resolved
                )
            )

            result["is_crawlable_http"] = True

            result["is_navigable"] = True

            if result["is_fragment_only"]:

                result["link_type"] = "fragment"

            elif result["is_query_only"]:

                result["link_type"] = "query_relative"

            elif result["is_absolute"]:

                result["link_type"] = "absolute_http"

            else:

                result["link_type"] = "relative_http"

        else:

            result["link_type"] = (
                "unresolved_relative"
            )

    except (ValueError, TypeError) as exc:

        result["link_type"] = "invalid_url"

        result["resolution_error"] = str(exc)

    return result


# ============================================================
# DOMAIN CLASSIFICATION
# ============================================================

def _normalized_hostname(
    url: str | None,
) -> str | None:
    """Return normalized hostname from a URL."""

    if not url:
        return None

    parsed = _safe_urlsplit(
        url
    )

    if parsed is None:
        return None

    try:

        return (
            parsed.hostname.lower()
            if parsed.hostname
            else None
        )

    except (ValueError, AttributeError):

        return None


def _registered_domain(
    hostname: str | None,
) -> str | None:
    """
    Return registrable domain where tldextract is available.

    This is informational only. Internal/external classification
    defaults to exact hostname matching.
    """

    if not hostname:
        return None

    if tldextract is not None:

        try:

            extracted = tldextract.extract(
                hostname
            )

            if extracted.domain and extracted.suffix:

                return (
                    extracted.domain
                    + "."
                    + extracted.suffix
                )

        except Exception as exc:

            LOGGER.debug(
                "Registered domain extraction failed: %s",
                exc,
            )

    labels = hostname.split(".")

    if len(labels) >= 2:

        return ".".join(
            labels[-2:]
        )

    return hostname


def classify_link_scope(
    destination_url: str | None,
    page_url: str | None,
    *,
    allowed_domains: Iterable[str] | None = None,
    include_subdomains: bool = False,
) -> dict[str, Any]:
    """
    Classify a link as internal, external or unknown.

    Default behavior:
    - Exact hostname match = internal.
    - Different hostname = external.
    - Subdomains are external unless explicitly allowed.

    allowed_domains can extend the internal crawl scope.
    """

    destination_host = _normalized_hostname(
        destination_url
    )

    source_host = _normalized_hostname(
        page_url
    )

    result = {
        "destination_host": destination_host,
        "source_host": source_host,
        "destination_registered_domain": (
            _registered_domain(
                destination_host
            )
        ),
        "scope": "unknown",
        "is_internal": None,
        "is_external": None,
    }

    if not destination_host:
        return result

    permitted = set()

    if source_host:
        permitted.add(source_host)

    if allowed_domains:

        for domain in allowed_domains:

            value = str(domain).strip().lower()

            if value:

                parsed = (
                    _safe_urlsplit(
                        value
                    )
                    if "://" in value
                    else None
                )

                if parsed:

                    value = parsed.hostname or value

                permitted.add(
                    value.strip(".")
                )

    internal = (
        destination_host in permitted
    )

    if include_subdomains and not internal:

        internal = any(
            destination_host.endswith(
                "." + domain
            )
            for domain in permitted
        )

    result.update({
        "scope": (
            "internal"
            if internal
            else "external"
        ),
        "is_internal": internal,
        "is_external": not internal,
    })

    return result


# ============================================================
# REL ATTRIBUTE ANALYSIS
# ============================================================

def extract_rel_tokens(
    tag: Tag,
) -> list[str]:
    """Extract normalized rel tokens."""

    value = tag.get(
        "rel",
        [],
    )

    if isinstance(value, str):

        values = value.split()

    elif isinstance(value, (list, tuple, set)):

        values = [
            str(item)
            for item in value
        ]

    else:

        values = []

    return list(
        dict.fromkeys(
            item.strip().lower()
            for item in values
            if item and item.strip()
        )
    )


def analyze_rel_attributes(
    rel_tokens: Iterable[str],
) -> dict[str, Any]:
    """
    Identify link relationship attributes.

    follow is an inferred attribute state:
    - nofollow absent means follow is not explicitly blocked.
    - nofollow present means explicitly nofollow.

    It does not guarantee search engine treatment.
    """

    tokens = {
        str(item).strip().lower()
        for item in rel_tokens
        if str(item).strip()
    }

    nofollow = "nofollow" in tokens

    sponsored = "sponsored" in tokens

    ugc = "ugc" in tokens

    return {
        "rel_tokens": sorted(tokens),
        "nofollow": nofollow,
        "sponsored": sponsored,
        "ugc": ugc,
        "follow": not nofollow,
        "explicitly_no_follow": nofollow,
        "noopener": "noopener" in tokens,
        "noreferrer": "noreferrer" in tokens,
        "external_rel": "external" in tokens,
        "alternate": "alternate" in tokens,
        "canonical": "canonical" in tokens,
        "author": "author" in tokens,
    }


# ============================================================
# VISIBILITY
# ============================================================

def is_element_hidden(
    tag: Tag,
) -> bool:
    """
    Detect common HTML hidden states.

    Checks:
    - hidden attribute.
    - aria-hidden=true.
    - inline display:none.
    - inline visibility:hidden.
    - inline content-visibility:hidden.

    External CSS and computed browser styles require
    browser-renderer integration.
    """

    current: Any = tag

    while isinstance(current, Tag):

        if current.has_attr("hidden"):
            return True

        aria_hidden = str(
            current.get(
                "aria-hidden",
                "",
            )
        ).lower().strip()

        if aria_hidden == "true":
            return True

        style = str(
            current.get(
                "style",
                "",
            )
        )

        if any(
            pattern.search(style)
            for pattern in HIDDEN_STYLE_PATTERNS
        ):

            return True

        current = current.parent

    return False


# ============================================================
# LINK PLACEMENT
# ============================================================

def classify_link_placement(
    tag: Tag,
) -> str:
    """
    Classify a link's closest semantic placement.

    Possible values:
    - navigation
    - header
    - footer
    - sidebar
    - main
    - article
    - section
    - form
    - generic

    More specific nested regions are detected before
    their parent regions.
    """

    current: Any = tag

    while isinstance(current, Tag):

        role = str(
            current.get(
                "role",
                "",
            )
        ).lower().strip()

        if current.name == "nav" or role == "navigation":

            return "navigation"

        if current.name == "aside" or role == "complementary":

            return "sidebar"

        if current.name == "footer" or role == "contentinfo":

            return "footer"

        if current.name == "header" or role == "banner":

            return "header"

        if current.name == "main" or role == "main":

            return "main"

        if current.name == "article":

            return "article"

        if current.name == "section":

            return "section"

        if current.name == "form":

            return "form"

        current = current.parent

    return "generic"


def infer_link_placement_detail(
    tag: Tag,
) -> str:
    """
    Add a more detailed placement classification.

    This uses semantic context and common class/id hints.
    It does not claim exact visual positioning.
    """

    semantic = classify_link_placement(
        tag
    )

    if semantic != "generic":
        return semantic

    current: Any = tag

    while isinstance(current, Tag):

        identifier = str(
            current.get(
                "id",
                "",
            )
        ).lower()

        classes = current.get(
            "class",
            [],
        )

        if isinstance(classes, str):
            classes = classes.split()

        class_text = " ".join(
            str(item).lower()
            for item in classes
        )

        combined = (
            identifier
            + " "
            + class_text
        )

        if any(
            term in combined
            for term in (
                "breadcrumb",
                "breadcrumbs",
            )
        ):

            return "breadcrumb"

        if any(
            term in combined
            for term in (
                "pagination",
                "pager",
            )
        ):

            return "pagination"

        if any(
            term in combined
            for term in (
                "related",
                "recommendation",
            )
        ):

            return "related_content"

        if any(
            term in combined
            for term in (
                "social",
                "share",
            )
        ):

            return "social"

        if any(
            term in combined
            for term in (
                "comment",
                "comments",
            )
        ):

            return "comments"

        if any(
            term in combined
            for term in (
                "menu",
                "navigation",
            )
        ):

            return "navigation_candidate"

        current = current.parent

    return "generic"


# ============================================================
# ANCHOR CONTENT
# ============================================================

def extract_anchor_text(
    tag: Tag,
) -> dict[str, Any]:
    """
    Extract anchor text and image information.

    Text is extracted separately from image alt attributes.
    Image alt text is not silently merged into anchor text.
    """

    raw_text = tag.get_text(
        separator=" ",
        strip=False,
    )

    normalized = normalize_text(
        raw_text
    )

    images = []

    for image in tag.find_all("img"):

        images.append({
            "src": image.get("src"),
            "alt": image.get("alt"),
            "title": image.get("title"),
            "width": image.get("width"),
            "height": image.get("height"),
            "attributes": _safe_attributes(
                image
            ),
            "dom_path": _get_dom_path(
                image
            ),
        })

    image_alt_values = [
        str(item["alt"]).strip()
        for item in images
        if item.get("alt") is not None
    ]

    image_alt_combined = normalize_text(
        " ".join(image_alt_values)
    )

    svg_titles = [
        normalize_text(
            title.get_text(
                strip=True
            )
        )
        for title in tag.find_all("title")
        if normalize_text(
            title.get_text(
                strip=True
            )
        )
    ]

    aria_label = tag.get(
        "aria-label"
    )

    return {
        "raw_anchor_text": raw_text,
        "anchor_text": normalized,
        "anchor_text_length": len(normalized),
        "anchor_word_count": len(
            normalized.split()
        ),
        "empty_anchor_text": not bool(normalized),
        "aria_label": (
            str(aria_label)
            if aria_label is not None
            else None
        ),
        "image_anchor": bool(images),
        "image_count": len(images),
        "image_alt_values": image_alt_values,
        "image_alt_text": image_alt_combined,
        "image_alt_missing_count": sum(
            1
            for item in images
            if item.get("alt") is None
            or not str(item.get("alt", "")).strip()
        ),
        "images": images,
        "svg_title_values": svg_titles,
    }


# ============================================================
# DATA MODELS
# ============================================================

@dataclass(slots=True)
class LinkOccurrence:
    """
    One individual link occurrence.

    Every anchor remains a separate record, even when
    multiple anchors point to the same destination.
    """

    link_id: str

    occurrence: int

    source: str

    source_page_id: str | None

    source_page_url: str | None

    dom_path: str

    element_type: str

    raw_href: str | None

    resolved_url: str | None

    normalized_url: str | None

    scheme: str | None

    link_type: str

    scope: str

    is_internal: bool | None

    is_external: bool | None

    raw_anchor_text: str

    anchor_text: str

    anchor_text_length: int

    anchor_word_count: int

    empty_anchor_text: bool

    missing_href: bool

    title: str | None

    target: str | None

    rel_tokens: list[str]

    follow: bool

    nofollow: bool

    sponsored: bool

    ugc: bool

    image_anchor: bool

    image_count: int

    image_alt_values: list[str]

    image_alt_text: str

    image_alt_missing_count: int

    placement: str

    placement_detail: str

    hidden: bool

    attributes: dict[str, Any] = field(
        default_factory=dict
    )

    aria_label: str | None = None

    hreflang: str | None = None

    type_attribute: str | None = None

    download: str | bool | None = None

    referrerpolicy: str | None = None

    ping: str | None = None

    fragment: str | None = None

    query_string: str | None = None

    is_fragment_only: bool = False

    is_query_only: bool = False

    is_absolute: bool = False

    is_relative: bool = False

    is_special_scheme: bool = False

    is_crawlable_http: bool = False

    is_navigable: bool = False

    resolution_error: str | None = None

    destination_status: int | None = None

    destination_final_url: str | None = None

    destination_redirect_count: int | None = None

    destination_status_state: str = "unknown"

    duplicate: bool = False

    duplicate_group_id: str | None = None

    duplicate_of_occurrences: list[int] = field(
        default_factory=list
    )

    text_hash: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(slots=True)
class LinkDuplicateGroup:
    """Repeated destination or repeated link observation."""

    group_id: str

    normalized_destination: str

    occurrences: list[int]

    count: int

    anchor_text_values: list[str]

    element_types: list[str]

    placements: list[str]

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(slots=True)
class LinkDiagnostic:
    """One link extraction diagnostic."""

    category: str

    message: str

    source: str

    severity: str = "info"

    occurrence: int | None = None

    link_id: str | None = None

    details: dict[str, Any] = field(
        default_factory=dict
    )

    timestamp: str = field(
        default_factory=utc_now
    )

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(slots=True)
class LinkHTMLResult:
    """Complete link observations from one HTML representation."""

    source: str

    html_available: bool

    html_bytes: int = 0

    page_url: str | None = None

    page_id: str | None = None

    base_url: dict[str, Any] = field(
        default_factory=dict
    )

    links: list[LinkOccurrence] = field(
        default_factory=list
    )

    duplicate_groups: list[
        LinkDuplicateGroup
    ] = field(default_factory=list)

    diagnostics: list[
        LinkDiagnostic
    ] = field(default_factory=list)

    summary: dict[str, Any] = field(
        default_factory=dict
    )

    total_occurrences: int = 0

    unique_destinations: int = 0

    internal_links: int = 0

    external_links: int = 0

    missing_href_links: int = 0

    empty_anchor_links: int = 0

    image_links: int = 0

    duplicate_link_occurrences: int = 0

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(slots=True)
class LinkPageData:
    """Complete link extraction result for one page."""

    page_url: str

    page_id: str | None

    extracted_at: str

    source: LinkHTMLResult

    rendered: LinkHTMLResult | None = None

    source_rendered_differences: dict[
        str,
        Any
    ] = field(default_factory=dict)

    diagnostics: list[
        LinkDiagnostic
    ] = field(default_factory=list)

    extraction_status: str = "complete"

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


# ============================================================
# LINK EXTRACTION
# ============================================================

def _extract_href(
    tag: Tag,
) -> str | None:
    """
    Extract href from HTML and SVG anchors.

    SVG links may use xlink:href.
    """

    value = tag.get(
        "href"
    )

    if value is None:

        value = tag.get(
            "xlink:href"
        )

    if value is None:
        return None

    return str(value)


def _extract_download_attribute(
    tag: Tag,
) -> str | bool | None:
    """Preserve download attribute including empty boolean form."""

    if not tag.has_attr("download"):
        return None

    value = tag.get(
        "download"
    )

    if value is None or value == "":
        return True

    return str(value)


def _extract_fragment_and_query(
    resolved_url: str | None,
) -> tuple[str | None, str | None]:
    """Extract fragment and query components."""

    if not resolved_url:
        return None, None

    parsed = _safe_urlsplit(
        resolved_url
    )

    if parsed is None:
        return None, None

    return (
        parsed.fragment or None,
        parsed.query or None,
    )


def _create_link_id(
    page_url: str | None,
    source: str,
    occurrence: int,
    dom_path: str,
    raw_href: str | None,
) -> str:
    """
    Generate a deterministic occurrence-specific ID.

    Identical href values in different DOM positions receive
    different IDs.
    """

    identity = "|".join([
        page_url or "",
        source,
        str(occurrence),
        dom_path,
        raw_href or "",
    ])

    return (
        "link_"
        + _sha256(identity)[:20]
    )


def extract_link_occurrences(
    soup: BeautifulSoup,
    *,
    page_url: str | None,
    page_id: str | None = None,
    source: str = "source_html",
    base_url: str | None = None,
    allowed_domains: Iterable[str] | None = None,
    include_subdomains: bool = False,
) -> list[LinkOccurrence]:
    """
    Extract every individual anchor occurrence.

    Supported elements:
    - HTML a
    - HTML area
    - SVG a

    Elements without href are preserved as empty anchors.
    """

    links = []

    elements = soup.find_all(
        list(LINK_TAGS)
    )

    # BeautifulSoup may parse SVG <a> as an ordinary a tag.
    # Those elements are already included in this search.

    for occurrence, tag in enumerate(
        elements,
        start=1,
    ):

        if not isinstance(tag, Tag):
            continue

        element_type = (
            "area"
            if tag.name == "area"
            else "svg_a"
            if tag.namespace == "http://www.w3.org/2000/svg"
            else "a"
        )

        raw_href = _extract_href(
            tag
        )

        resolved = resolve_destination(
            raw_href,
            base_url or page_url,
        )

        destination = resolved.get(
            "resolved_url"
        )

        scope_data = classify_link_scope(
            destination,
            page_url,
            allowed_domains=allowed_domains,
            include_subdomains=include_subdomains,
        )

        rel_tokens = extract_rel_tokens(
            tag
        )

        rel_data = analyze_rel_attributes(
            rel_tokens
        )

        anchor_data = extract_anchor_text(
            tag
        )

        dom_path = _get_dom_path(
            tag
        )

        fragment, query_string = (
            _extract_fragment_and_query(
                destination
            )
        )

        attributes = _safe_attributes(
            tag
        )

        link_id = _create_link_id(
            page_url,
            source,
            occurrence,
            dom_path,
            raw_href,
        )

        title = tag.get(
            "title"
        )

        target = tag.get(
            "target"
        )

        link = LinkOccurrence(
            link_id=link_id,
            occurrence=occurrence,
            source=source,
            source_page_id=page_id,
            source_page_url=page_url,
            dom_path=dom_path,
            element_type=element_type,
            raw_href=raw_href,
            resolved_url=destination,
            normalized_url=resolved.get(
                "normalized_url"
            ),
            scheme=resolved.get(
                "scheme"
            ),
            link_type=resolved.get(
                "link_type",
                "unknown",
            ),
            scope=scope_data["scope"],
            is_internal=scope_data["is_internal"],
            is_external=scope_data["is_external"],
            raw_anchor_text=anchor_data[
                "raw_anchor_text"
            ],
            anchor_text=anchor_data[
                "anchor_text"
            ],
            anchor_text_length=anchor_data[
                "anchor_text_length"
            ],
            anchor_word_count=anchor_data[
                "anchor_word_count"
            ],
            empty_anchor_text=anchor_data[
                "empty_anchor_text"
            ],
            missing_href=raw_href is None or raw_href == "",
            title=(
                str(title)
                if title is not None
                else None
            ),
            target=(
                str(target)
                if target is not None
                else None
            ),
            rel_tokens=rel_data[
                "rel_tokens"
            ],
            follow=rel_data["follow"],
            nofollow=rel_data["nofollow"],
            sponsored=rel_data["sponsored"],
            ugc=rel_data["ugc"],
            image_anchor=anchor_data[
                "image_anchor"
            ],
            image_count=anchor_data[
                "image_count"
            ],
            image_alt_values=anchor_data[
                "image_alt_values"
            ],
            image_alt_text=anchor_data[
                "image_alt_text"
            ],
            image_alt_missing_count=anchor_data[
                "image_alt_missing_count"
            ],
            placement=classify_link_placement(
                tag
            ),
            placement_detail=infer_link_placement_detail(
                tag
            ),
            hidden=is_element_hidden(
                tag
            ),
            attributes=attributes,
            aria_label=anchor_data[
                "aria_label"
            ],
            hreflang=(
                str(tag.get("hreflang"))
                if tag.get("hreflang") is not None
                else None
            ),
            type_attribute=(
                str(tag.get("type"))
                if tag.get("type") is not None
                else None
            ),
            download=_extract_download_attribute(
                tag
            ),
            referrerpolicy=(
                str(tag.get("referrerpolicy"))
                if tag.get("referrerpolicy") is not None
                else None
            ),
            ping=(
                str(tag.get("ping"))
                if tag.get("ping") is not None
                else None
            ),
            fragment=fragment,
            query_string=query_string,
            is_fragment_only=resolved[
                "is_fragment_only"
            ],
            is_query_only=resolved[
                "is_query_only"
            ],
            is_absolute=resolved[
                "is_absolute"
            ],
            is_relative=resolved[
                "is_relative"
            ],
            is_special_scheme=resolved[
                "is_special_scheme"
            ],
            is_crawlable_http=resolved[
                "is_crawlable_http"
            ],
            is_navigable=resolved[
                "is_navigable"
            ],
            resolution_error=resolved[
                "resolution_error"
            ],
            destination_status=None,
            destination_final_url=None,
            destination_redirect_count=None,
            destination_status_state="unknown",
            duplicate=False,
            duplicate_group_id=None,
            duplicate_of_occurrences=[],
            text_hash=_sha256(
                anchor_data["anchor_text"]
            ),
        )

        links.append(
            link
        )

    return links


# ============================================================
# DUPLICATE DETECTION
# ============================================================

def detect_duplicate_links(
    links: list[LinkOccurrence],
) -> list[LinkDuplicateGroup]:
    """
    Detect repeated HTTP destination occurrences.

    Every link remains a separate record.

    Special schemes and missing destinations are excluded
    from destination duplicate groups.
    """

    grouped = defaultdict(list)

    for link in links:

        key = link.normalized_url

        if not key:
            continue

        if not link.is_crawlable_http:
            continue

        grouped[key].append(
            link
        )

    groups = []

    for destination, occurrences in grouped.items():

        if len(occurrences) < 2:
            continue

        group_id = (
            "link_group_"
            + _sha256(destination)[:16]
        )

        occurrence_numbers = [
            item.occurrence
            for item in occurrences
        ]

        groups.append(
            LinkDuplicateGroup(
                group_id=group_id,
                normalized_destination=destination,
                occurrences=occurrence_numbers,
                count=len(occurrences),
                anchor_text_values=[
                    item.anchor_text
                    for item in occurrences
                ],
                element_types=sorted({
                    item.element_type
                    for item in occurrences
                }),
                placements=sorted({
                    item.placement
                    for item in occurrences
                }),
            )
        )

        for link in occurrences:

            link.duplicate = True

            link.duplicate_group_id = group_id

            link.duplicate_of_occurrences = [
                number
                for number in occurrence_numbers
                if number != link.occurrence
            ]

    return groups


# ============================================================
# SUMMARY
# ============================================================

def build_link_summary(
    links: list[LinkOccurrence],
) -> dict[str, Any]:
    """Build descriptive link counts without discarding occurrences."""

    unique_destinations = {
        link.normalized_url
        for link in links
        if link.normalized_url
        and link.is_crawlable_http
    }

    return {
        "total_link_occurrences": len(links),
        "unique_http_destinations": len(
            unique_destinations
        ),
        "internal_links": sum(
            1
            for link in links
            if link.is_internal is True
        ),
        "external_links": sum(
            1
            for link in links
            if link.is_external is True
        ),
        "unknown_scope_links": sum(
            1
            for link in links
            if link.scope == "unknown"
        ),
        "missing_href_links": sum(
            1
            for link in links
            if link.missing_href
        ),
        "empty_anchor_text_links": sum(
            1
            for link in links
            if link.empty_anchor_text
        ),
        "image_anchor_links": sum(
            1
            for link in links
            if link.image_anchor
        ),
        "image_anchors_missing_alt": sum(
            1
            for link in links
            if (
                link.image_anchor
                and link.image_alt_missing_count > 0
            )
        ),
        "nofollow_links": sum(
            1
            for link in links
            if link.nofollow
        ),
        "sponsored_links": sum(
            1
            for link in links
            if link.sponsored
        ),
        "ugc_links": sum(
            1
            for link in links
            if link.ugc
        ),
        "fragment_links": sum(
            1
            for link in links
            if link.is_fragment_only
        ),
        "mailto_links": sum(
            1
            for link in links
            if link.scheme == "mailto"
        ),
        "tel_links": sum(
            1
            for link in links
            if link.scheme == "tel"
        ),
        "javascript_links": sum(
            1
            for link in links
            if link.scheme == "javascript"
        ),
        "non_crawlable_links": sum(
            1
            for link in links
            if not link.is_crawlable_http
        ),
        "hidden_links": sum(
            1
            for link in links
            if link.hidden
        ),
        "repeated_destination_occurrences": sum(
            1
            for link in links
            if link.duplicate
        ),
        "placement_counts": dict(
            Counter(
                link.placement
                for link in links
            )
        ),
        "element_type_counts": dict(
            Counter(
                link.element_type
                for link in links
            )
        ),
        "link_type_counts": dict(
            Counter(
                link.link_type
                for link in links
            )
        ),
    }


# ============================================================
# DIAGNOSTICS
# ============================================================

def generate_link_diagnostics(
    result: LinkHTMLResult,
) -> list[LinkDiagnostic]:
    """Generate link extraction diagnostics."""

    diagnostics = []

    if not result.html_available:

        diagnostics.append(
            LinkDiagnostic(
                category="html_unavailable",
                message=(
                    "HTML was unavailable for link extraction."
                ),
                source=result.source,
                severity="warning",
            )
        )

        return diagnostics

    if result.total_occurrences == 0:

        diagnostics.append(
            LinkDiagnostic(
                category="no_links_found",
                message=(
                    "No anchor or area link elements were found."
                ),
                source=result.source,
                severity="info",
            )
        )

    if result.base_url.get(
        "base_element_count",
        0,
    ) > 1:

        diagnostics.append(
            LinkDiagnostic(
                category="multiple_base_elements",
                message=(
                    "Multiple base elements were found. The first applicable base href is used."
                ),
                source=result.source,
                severity="warning",
                details=result.base_url,
            )
        )

    for link in result.links:

        if link.missing_href:

            diagnostics.append(
                LinkDiagnostic(
                    category="missing_href",
                    message=(
                        "Anchor element has no href attribute."
                    ),
                    source=result.source,
                    severity="warning",
                    occurrence=link.occurrence,
                    link_id=link.link_id,
                    details={
                        "dom_path": link.dom_path,
                        "anchor_text": link.anchor_text,
                    },
                )
            )

        if link.empty_anchor_text and not link.image_anchor:

            diagnostics.append(
                LinkDiagnostic(
                    category="empty_anchor_text",
                    message=(
                        "Link has no text or image content."
                    ),
                    source=result.source,
                    severity="warning",
                    occurrence=link.occurrence,
                    link_id=link.link_id,
                    details={
                        "href": link.raw_href,
                        "dom_path": link.dom_path,
                        "aria_label": link.aria_label,
                    },
                )
            )

        if (
            link.image_anchor
            and link.image_alt_missing_count > 0
        ):

            diagnostics.append(
                LinkDiagnostic(
                    category="image_link_missing_alt",
                    message=(
                        "Linked image has one or more missing or empty alt attributes."
                    ),
                    source=result.source,
                    severity="warning",
                    occurrence=link.occurrence,
                    link_id=link.link_id,
                    details={
                        "href": link.raw_href,
                        "image_count": link.image_count,
                        "missing_alt_count": (
                            link.image_alt_missing_count
                        ),
                    },
                )
            )

        if link.link_type == "invalid_url":

            diagnostics.append(
                LinkDiagnostic(
                    category="invalid_destination",
                    message=(
                        "The link destination could not be resolved as a valid URL."
                    ),
                    source=result.source,
                    severity="warning",
                    occurrence=link.occurrence,
                    link_id=link.link_id,
                    details={
                        "raw_href": link.raw_href,
                        "resolution_error": link.resolution_error,
                    },
                )
            )

        if link.duplicate:

            diagnostics.append(
                LinkDiagnostic(
                    category="repeated_destination",
                    message=(
                        "The same normalized HTTP destination occurs more than once."
                    ),
                    source=result.source,
                    severity="info",
                    occurrence=link.occurrence,
                    link_id=link.link_id,
                    details={
                        "normalized_url": link.normalized_url,
                        "duplicate_group_id": link.duplicate_group_id,
                    },
                )
            )

    return diagnostics


# ============================================================
# SINGLE HTML EXTRACTION
# ============================================================

def extract_html_links(
    html: str | bytes | None,
    *,
    page_url: str | None,
    page_id: str | None = None,
    source: str = "source_html",
    parser: str = DEFAULT_PARSER,
    allowed_domains: Iterable[str] | None = None,
    include_subdomains: bool = False,
    sort_query_parameters: bool = False,
    remove_tracking_parameters: bool = False,
) -> LinkHTMLResult:
    """
    Extract all link occurrences from one HTML representation.

    Query parameters are preserved by default.
    URL fragments are preserved in resolved_url but removed
    from normalized_url for crawl identity.
    """

    if source not in VALID_SOURCES:

        raise ValueError(
            "source must be source_html or rendered_html."
        )

    html_value = _extract_html(
        html
    )

    if html_value is None:

        result = LinkHTMLResult(
            source=source,
            html_available=False,
            page_url=page_url,
            page_id=page_id,
        )

        result.diagnostics = (
            generate_link_diagnostics(
                result
            )
        )

        return result

    result = LinkHTMLResult(
        source=source,
        html_available=True,
        html_bytes=len(
            html_value.encode(
                "utf-8",
                errors="replace",
            )
        ),
        page_url=page_url,
        page_id=page_id,
    )

    try:

        soup = BeautifulSoup(
            html_value,
            parser,
        )

    except Exception as exc:

        result.html_available = False

        result.diagnostics.append(
            LinkDiagnostic(
                category="html_parse_error",
                message=str(exc),
                source=source,
                severity="error",
            )
        )

        return result

    # --------------------------------------------------------
    # Effective base URL
    # --------------------------------------------------------

    result.base_url = extract_base_url(
        soup,
        page_url,
    )

    effective_base = result.base_url.get(
        "effective_base_url"
    )

    # --------------------------------------------------------
    # Extract all link occurrences
    # --------------------------------------------------------

    result.links = extract_link_occurrences(
        soup,
        page_url=page_url,
        page_id=page_id,
        source=source,
        base_url=effective_base,
        allowed_domains=allowed_domains,
        include_subdomains=include_subdomains,
    )

    # --------------------------------------------------------
    # Optional query normalization
    # --------------------------------------------------------

    if sort_query_parameters or remove_tracking_parameters:

        for link in result.links:

            if link.resolved_url and link.is_crawlable_http:

                link.normalized_url = (
                    normalize_destination_url(
                        link.resolved_url,
                        sort_query_parameters=(
                            sort_query_parameters
                        ),
                        remove_tracking_parameters=(
                            remove_tracking_parameters
                        ),
                    )
                )

    # --------------------------------------------------------
    # Duplicate detection
    # --------------------------------------------------------

    result.duplicate_groups = (
        detect_duplicate_links(
            result.links
        )
    )

    # --------------------------------------------------------
    # Summary
    # --------------------------------------------------------

    result.summary = build_link_summary(
        result.links
    )

    result.total_occurrences = len(
        result.links
    )

    result.unique_destinations = (
        result.summary[
            "unique_http_destinations"
        ]
    )

    result.internal_links = (
        result.summary[
            "internal_links"
        ]
    )

    result.external_links = (
        result.summary[
            "external_links"
        ]
    )

    result.missing_href_links = (
        result.summary[
            "missing_href_links"
        ]
    )

    result.empty_anchor_links = (
        result.summary[
            "empty_anchor_text_links"
        ]
    )

    result.image_links = (
        result.summary[
            "image_anchor_links"
        ]
    )

    result.duplicate_link_occurrences = (
        result.summary[
            "repeated_destination_occurrences"
        ]
    )

    # --------------------------------------------------------
    # Diagnostics
    # --------------------------------------------------------

    result.diagnostics = (
        generate_link_diagnostics(
            result
        )
    )

    return result


# ============================================================
# SOURCE / RENDERED COMPARISON
# ============================================================

def _link_comparison_record(
    link: LinkOccurrence,
) -> dict[str, Any]:
    """Build a comparison representation of one link."""

    return {
        "element_type": link.element_type,
        "raw_href": link.raw_href,
        "resolved_url": link.resolved_url,
        "normalized_url": link.normalized_url,
        "anchor_text": link.anchor_text,
        "title": link.title,
        "target": link.target,
        "rel_tokens": link.rel_tokens,
        "placement": link.placement,
        "image_anchor": link.image_anchor,
        "image_alt_values": link.image_alt_values,
        "hidden": link.hidden,
        "dom_path": link.dom_path,
    }


def compare_links(
    source: LinkHTMLResult,
    rendered: LinkHTMLResult,
) -> dict[str, Any]:
    """
    Compare source HTML and rendered DOM link observations.

    Uses occurrence-aware signatures and preserves repeated links.

    Added and missing links are calculated as multiset
    differences rather than simple set differences.
    """

    source_records = [
        _link_comparison_record(link)
        for link in source.links
    ]

    rendered_records = [
        _link_comparison_record(link)
        for link in rendered.links
    ]

    def signature(
        link: LinkOccurrence,
    ) -> tuple[Any, ...]:

        return (
            link.element_type,
            link.normalized_url
            or link.resolved_url
            or link.raw_href,
            link.anchor_text,
            tuple(link.rel_tokens),
        )

    source_signatures = [
        signature(link)
        for link in source.links
    ]

    rendered_signatures = [
        signature(link)
        for link in rendered.links
    ]

    source_counts = Counter(
        source_signatures
    )

    rendered_counts = Counter(
        rendered_signatures
    )

    added = []

    missing = []

    all_signatures = list(
        dict.fromkeys(
            source_signatures
            + rendered_signatures
        )
    )

    for item in all_signatures:

        source_count = source_counts[item]

        rendered_count = rendered_counts[item]

        if rendered_count > source_count:

            added.extend(
                [item] * (
                    rendered_count - source_count
                )
            )

        elif source_count > rendered_count:

            missing.extend(
                [item] * (
                    source_count - rendered_count
                )
            )

    return {
        "source_html_available": source.html_available,
        "rendered_html_available": rendered.html_available,
        "source_count": len(source.links),
        "rendered_count": len(rendered.links),
        "source_links": source_records,
        "rendered_links": rendered_records,
        "source_occurrence_signatures": [
            list(item)
            for item in source_signatures
        ],
        "rendered_occurrence_signatures": [
            list(item)
            for item in rendered_signatures
        ],
        "sequence_changed": (
            source_signatures != rendered_signatures
        ),
        "added_in_rendered": [
            list(item)
            for item in added
        ],
        "missing_from_rendered": [
            list(item)
            for item in missing
        ],
        "added_occurrence_count": len(added),
        "missing_occurrence_count": len(missing),
        "source_summary": source.summary,
        "rendered_summary": rendered.summary,
    }


# ============================================================
# PAGE EXTRACTOR
# ============================================================

class LinkExtractor:
    """
    Extract links from source and rendered HTML.

    Supported inputs:

        html:
            Original HTML string or bytes.

        response:
            F023 FetchResult or compatible object.

        rendered:
            F025 RenderResult or compatible object.

        rendered_html:
            Direct rendered HTML.

    Source and rendered link records remain separate.
    """

    def __init__(
        self,
        *,
        parser: str = DEFAULT_PARSER,
        allowed_domains: Iterable[str] | None = None,
        include_subdomains: bool = False,
        sort_query_parameters: bool = False,
        remove_tracking_parameters: bool = False,
    ) -> None:

        if not isinstance(parser, str) or not parser.strip():

            raise ValueError(
                "parser must be a non-empty string."
            )

        self.parser = parser.strip()

        self.allowed_domains = (
            tuple(allowed_domains)
            if allowed_domains
            else None
        )

        self.include_subdomains = (
            include_subdomains
        )

        self.sort_query_parameters = (
            sort_query_parameters
        )

        self.remove_tracking_parameters = (
            remove_tracking_parameters
        )

    def extract(
        self,
        *,
        page_url: str | None = None,
        page_id: str | None = None,
        html: str | bytes | None = None,
        response: Any = None,
        rendered: Any = None,
        rendered_html: str | bytes | None = None,
    ) -> LinkPageData:
        """
        Extract all page link occurrences.

        Page URL and page ID are retained on every link record.
        """

        extracted_at = utc_now()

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

        if page_url is None:

            page_url = _get_value(
                response,
                "final_url",
                "url",
                "requested_url",
            )

        if page_id is None:

            page_id = _get_value(
                response,
                "page_id",
                "id",
            )

        source_result = extract_html_links(
            source_html,
            page_url=page_url,
            page_id=page_id,
            source="source_html",
            parser=self.parser,
            allowed_domains=self.allowed_domains,
            include_subdomains=self.include_subdomains,
            sort_query_parameters=(
                self.sort_query_parameters
            ),
            remove_tracking_parameters=(
                self.remove_tracking_parameters
            ),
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

        rendered_result = None

        differences = {
            "available": False,
            "reason": (
                "Rendered HTML was not supplied."
            ),
        }

        if rendered_source is not None:

            rendered_result = extract_html_links(
                rendered_source,
                page_url=page_url,
                page_id=page_id,
                source="rendered_html",
                parser=self.parser,
                allowed_domains=self.allowed_domains,
                include_subdomains=self.include_subdomains,
                sort_query_parameters=(
                    self.sort_query_parameters
                ),
                remove_tracking_parameters=(
                    self.remove_tracking_parameters
                ),
            )

            differences = compare_links(
                source_result,
                rendered_result,
            )

        # ----------------------------------------------------
        # Combined diagnostics
        # ----------------------------------------------------

        diagnostics = list(
            source_result.diagnostics
        )

        if rendered_result is not None:

            diagnostics.extend(
                rendered_result.diagnostics
            )

            if differences.get("sequence_changed"):

                diagnostics.append(
                    LinkDiagnostic(
                        category="rendered_link_difference",
                        message=(
                            "Link occurrences differ between source HTML and rendered DOM."
                        ),
                        source="combined",
                        severity="info",
                        details={
                            "source_count": len(
                                source_result.links
                            ),
                            "rendered_count": len(
                                rendered_result.links
                            ),
                            "added": differences[
                                "added_occurrence_count"
                            ],
                            "missing": differences[
                                "missing_occurrence_count"
                            ],
                        },
                    )
                )

        # ----------------------------------------------------
        # Extraction status
        # ----------------------------------------------------

        if not source_result.html_available:

            extraction_status = "partial"

        elif diagnostics:

            extraction_status = "complete_with_diagnostics"

        else:

            extraction_status = "complete"

        return LinkPageData(
            page_url=str(page_url or ""),
            page_id=page_id,
            extracted_at=extracted_at,
            source=source_result,
            rendered=rendered_result,
            source_rendered_differences=differences,
            diagnostics=diagnostics,
            extraction_status=extraction_status,
        )


# ============================================================
# PUBLIC CONVENIENCE FUNCTIONS
# ============================================================

def extract_page_links(
    *,
    page_url: str | None = None,
    page_id: str | None = None,
    html: str | bytes | None = None,
    response: Any = None,
    rendered: Any = None,
    rendered_html: str | bytes | None = None,
    parser: str = DEFAULT_PARSER,
    allowed_domains: Iterable[str] | None = None,
    include_subdomains: bool = False,
) -> LinkPageData:
    """
    Extract every page link occurrence.

    Example:

        result = extract_page_links(
            page_url="https://example.com/",
            html=html,
        )

        print(
            result.source.total_occurrences
        )

        for link in result.source.links:

            print(
                link.raw_href,
                link.anchor_text,
                link.scope,
                link.placement,
            )

        for duplicate in result.source.duplicate_groups:

            print(
                duplicate.normalized_destination,
                duplicate.count,
            )
    """

    extractor = LinkExtractor(
        parser=parser,
        allowed_domains=allowed_domains,
        include_subdomains=include_subdomains,
    )

    return extractor.extract(
        page_url=page_url,
        page_id=page_id,
        html=html,
        response=response,
        rendered=rendered,
        rendered_html=rendered_html,
    )


def extract_links_from_html(
    html: str | bytes,
    *,
    page_url: str | None = None,
    page_id: str | None = None,
    source: str = "source_html",
    parser: str = DEFAULT_PARSER,
) -> LinkHTMLResult:
    """Extract links from one HTML representation."""

    return extract_html_links(
        html,
        page_url=page_url,
        page_id=page_id,
        source=source,
        parser=parser,
    )


# ============================================================
# PUBLIC EXPORTS
# ============================================================

__all__ = [
    "LinkOccurrence",
    "LinkDuplicateGroup",
    "LinkDiagnostic",
    "LinkHTMLResult",
    "LinkPageData",
    "LinkExtractor",
    "extract_page_links",
    "extract_links_from_html",
    "extract_html_links",
    "extract_link_occurrences",
    "extract_base_url",
    "resolve_destination",
    "normalize_destination_url",
    "classify_link_scope",
    "extract_rel_tokens",
    "analyze_rel_attributes",
    "extract_anchor_text",
    "classify_link_placement",
    "infer_link_placement_detail",
    "is_element_hidden",
    "detect_duplicate_links",
    "build_link_summary",
    "generate_link_diagnostics",
    "compare_links",
    "normalize_text",
    "utc_now",
]
