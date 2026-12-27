
"""
SEO Auditor - Image Extraction

File: extraction/images.py
Module: F031

Responsibilities:
- Extract every HTML image occurrence.
- Extract img, picture/source, SVG image and image input references.
- Extract video poster and image preload references.
- Preserve original and resolved image URLs.
- Extract srcset candidates and sizes.
- Extract lazy-loading attributes.
- Extract image alt, title, width and height.
- Extract loading, decoding and fetchpriority.
- Extract inline and embedded CSS background-image URLs.
- Identify missing and empty alt attributes separately.
- Identify image dimensions and aspect ratios.
- Enrich observations with already-available resource metadata.
- Inspect already-available image bytes using Pillow.
- Identify image formats, MIME types, file sizes and hashes.
- Preserve duplicate image occurrences.
- Compare source HTML and rendered DOM image observations.
- Generate extraction diagnostics.

Integration:
- F023 crawler/fetcher.py
- F025 crawler/renderer.py
- F031 extraction/images.py
- F032 extraction/resources.py
- F038 extraction/page_data.py

Important:
This module does not independently download images.
It does not perform network requests.
Resource metadata and image bytes must be supplied by
the crawler or resource-management layer when available.

Python: 3.11+
HTML parsing: BeautifulSoup
Image inspection: Pillow (optional)
URL handling: Python standard library
"""

from __future__ import annotations

import hashlib
import logging
import re
import unicodedata

from collections import Counter, defaultdict
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from io import BytesIO
from typing import Any, Iterable, Mapping
from urllib.parse import urljoin, urlsplit, urlunsplit

from bs4 import BeautifulSoup, Tag


# ============================================================
# OPTIONAL DEPENDENCIES
# ============================================================

try:
    from PIL import Image as PILImage

except ImportError:
    PILImage = None


LOGGER = logging.getLogger(__name__)


# ============================================================
# CONSTANTS
# ============================================================

DEFAULT_PARSER = "html.parser"

VALID_SOURCES = frozenset({
    "source_html",
    "rendered_html",
})

IMAGE_SOURCE_ATTRIBUTES = (
    "src",
    "data-src",
    "data-lazy-src",
    "data-original",
    "data-original-src",
    "data-actualsrc",
    "data-fallback-src",
    "data-image",
)

SRCSET_ATTRIBUTES = (
    "srcset",
    "data-srcset",
    "data-lazy-srcset",
    "data-original-srcset",
)

IMAGE_TAGS = frozenset({
    "img",
    "image",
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
)

CSS_URL_PATTERN = re.compile(
    r"""url\(\s*(?:
        ["'](?P<quoted>.*?)["']
        |
        (?P<unquoted>[^)]*?)
    )\s*\)""",
    re.IGNORECASE | re.VERBOSE,
)

WHITESPACE_PATTERN = re.compile(
    r"\s+"
)

DEFAULT_LARGE_IMAGE_BYTES = 500 * 1024

DEFAULT_EXCEL_CELL_LIMIT = 32767

TRACKING_PARAMETERS = frozenset({
    "utm_source",
    "utm_medium",
    "utm_campaign",
    "utm_term",
    "utm_content",
    "gclid",
    "fbclid",
})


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
    """Normalize Unicode text and whitespace."""

    if value is None:
        return ""

    value = unicodedata.normalize(
        "NFC",
        value,
    )

    return WHITESPACE_PATTERN.sub(
        " ",
        value.replace("\u00a0", " "),
    ).strip()


def _sha256(
    value: bytes | str,
) -> str:

    if isinstance(value, str):

        value = value.encode(
            "utf-8",
            errors="replace",
        )

    return hashlib.sha256(
        value
    ).hexdigest()


def _safe_attributes(
    tag: Tag,
) -> dict[str, Any]:
    """Preserve HTML attributes without losing list values."""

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
    """Generate a CSS-like DOM path."""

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
    try:

        return urlsplit(
            value
        )

    except (ValueError, TypeError):

        return None


# ============================================================
# URL HANDLING
# ============================================================

def extract_base_url(
    soup: BeautifulSoup,
    page_url: str | None,
) -> dict[str, Any]:
    """Extract the effective HTML base href."""

    tags = soup.find_all(
        "base",
        href=True,
    )

    declared = (
        str(tags[0].get("href", "")).strip()
        if tags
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
        "base_element_count": len(tags),
        "base_href_valid": valid,
    }


def resolve_image_url(
    raw_url: str | None,
    base_url: str | None,
) -> dict[str, Any]:
    """
    Resolve an image URL without making a network request.

    Data URLs and special schemes are preserved.
    """

    result = {
        "raw_url": raw_url,
        "resolved_url": None,
        "normalized_url": None,
        "scheme": None,
        "is_absolute": False,
        "is_relative": False,
        "is_data_uri": False,
        "is_http": False,
        "valid": False,
        "error": None,
    }

    if raw_url is None:
        return result

    value = str(raw_url).strip()

    if not value:
        return result

    parsed_raw = _safe_urlsplit(
        value
    )

    if parsed_raw is None:

        result["error"] = "Invalid URL syntax."

        return result

    scheme = parsed_raw.scheme.lower()

    result["scheme"] = scheme or None

    if scheme == "data":

        result.update({
            "resolved_url": value,
            "is_data_uri": True,
            "is_absolute": True,
            "valid": True,
        })

        return result

    if scheme in {
        "javascript",
        "blob",
        "file",
    }:

        result["resolved_url"] = value

        result["is_absolute"] = True

        result["error"] = (
            "Non-HTTP image reference."
        )

        return result

    try:

        resolved = (
            urljoin(
                base_url,
                value,
            )
            if base_url
            else value
        )

        parsed = _safe_urlsplit(
            resolved
        )

        if parsed is None:
            raise ValueError("Invalid resolved URL.")

        resolved_scheme = parsed.scheme.lower()

        result["resolved_url"] = resolved

        result["scheme"] = (
            resolved_scheme or None
        )

        result["is_absolute"] = bool(
            parsed.netloc
        )

        result["is_relative"] = not bool(
            parsed.netloc
        )

        if resolved_scheme in {
            "http",
            "https",
        }:

            if not parsed.hostname:

                raise ValueError(
                    "HTTP image URL has no hostname."
                )

            hostname = parsed.hostname.lower()

            try:

                port = parsed.port

            except ValueError:

                raise ValueError(
                    "Invalid URL port."
                )

            netloc = hostname

            if port is not None:

                default = (
                    resolved_scheme == "http"
                    and port == 80
                ) or (
                    resolved_scheme == "https"
                    and port == 443
                )

                if not default:
                    netloc += f":{port}"

            normalized = urlunsplit((
                resolved_scheme,
                netloc,
                parsed.path or "/",
                parsed.query,
                "",
            ))

            result.update({
                "normalized_url": normalized,
                "is_http": True,
                "valid": True,
            })

        elif not resolved_scheme:

            result["valid"] = True

    except (ValueError, TypeError) as exc:

        result["error"] = str(exc)

    return result


# ============================================================
# SRCSET PARSING
# ============================================================

def parse_srcset(
    value: str | None,
) -> list[dict[str, Any]]:
    """
    Parse srcset into individual candidate records.

    Supports width and density descriptors, candidates without
    descriptors, and data URLs that contain commas.
    """

    if not value or not value.strip():
        return []

    tokens = []
    position = 0
    length = len(value)

    while position < length:

        # Skip whitespace and empty candidate separators.
        while position < length and (
            value[position].isspace()
            or value[position] == ","
        ):
            position += 1

        if position >= length:
            break

        # Collect the URL, including commas inside data URLs.
        url_start = position

        while position < length and not value[position].isspace():
            position += 1

        raw_url = value[url_start:position]
        trailing_comma = raw_url.endswith(",")
        url = raw_url.rstrip(",")

        if not url:
            continue

        descriptors = []

        # A trailing URL comma ends a candidate without a descriptor.
        if not trailing_comma:

            while position < length:

                while position < length and value[position].isspace():
                    position += 1

                if position >= length:
                    break

                if value[position] == ",":
                    position += 1
                    break

                descriptor_start = position

                while position < length and not (
                    value[position].isspace()
                    or value[position] == ","
                ):
                    position += 1

                descriptor = value[descriptor_start:position]

                if descriptor:
                    descriptors.append(descriptor)

                if position < length and value[position] == ",":
                    position += 1
                    break

        descriptor = descriptors[0] if descriptors else None
        descriptor_type = None
        descriptor_value = None

        if descriptor:

            match = re.fullmatch(
                r"(\d+(?:\.\d+)?)(w|x)",
                descriptor,
                re.IGNORECASE,
            )

            if match:

                descriptor_value = float(
                    match.group(1)
                )

                descriptor_type = (
                    "width"
                    if match.group(2).lower() == "w"
                    else "density"
                )

        raw_candidate = " ".join(
            [url, *descriptors]
        )

        tokens.append({
            "url": url,
            "descriptor": descriptor,
            "descriptor_type": descriptor_type,
            "descriptor_value": descriptor_value,
            "valid_descriptor": (
                descriptor is None
                or descriptor_type is not None
            ),
            "raw_candidate": raw_candidate,
        })

    candidates = []

    for index, token in enumerate(tokens, start=1):

        candidates.append({
            "candidate_index": index,
            **token,
        })

    return candidates


# ============================================================
# VISIBILITY
# ============================================================

def is_element_hidden(
    tag: Tag,
) -> bool:
    """
    Detect common HTML hidden states.

    External stylesheets and computed browser styles
    are outside this parser's capabilities.
    """

    current: Any = tag

    while isinstance(current, Tag):

        if current.has_attr("hidden"):
            return True

        if str(
            current.get(
                "aria-hidden",
                "",
            )
        ).lower().strip() == "true":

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
# IMAGE CLASSIFICATION
# ============================================================

def classify_image(
    tag: Tag,
    *,
    element_type: str,
) -> dict[str, Any]:
    """
    Classify image semantics using available HTML evidence.

    Decorative status is inferred cautiously.
    An empty alt attribute is not automatically an error.
    """

    alt_present = tag.has_attr(
        "alt"
    )

    alt_value = tag.get(
        "alt"
    )

    if alt_value is not None:
        alt_value = str(alt_value)

    empty_alt = (
        alt_present
        and not bool(
            str(alt_value or "").strip()
        )
    )

    role = str(
        tag.get(
            "role",
            "",
        )
    ).lower().strip()

    aria_hidden = str(
        tag.get(
            "aria-hidden",
            "",
        )
    ).lower().strip()

    if empty_alt or role == "presentation" or role == "none":

        classification = "potentially_decorative"

        confidence = "medium"

    elif aria_hidden == "true":

        classification = "hidden_or_decorative"

        confidence = "medium"

    elif element_type == "css_background":

        classification = "background"

        confidence = "high"

    else:

        classification = "content"

        confidence = "low"

    return {
        "classification": classification,
        "classification_confidence": confidence,
        "alt_attribute_present": alt_present,
        "alt_value": alt_value,
        "alt_missing": not alt_present,
        "alt_empty": empty_alt,
        "role": role or None,
        "aria_hidden": aria_hidden == "true",
    }


# ============================================================
# CSS BACKGROUND IMAGE EXTRACTION
# ============================================================

def extract_css_urls(
    css_value: str | None,
) -> list[dict[str, Any]]:
    """Extract URL references from CSS declarations."""

    if not css_value:
        return []

    results = []

    for index, match in enumerate(
        CSS_URL_PATTERN.finditer(css_value),
        start=1,
    ):

        url = (
            match.group("quoted")
            if match.group("quoted") is not None
            else match.group("unquoted")
        )

        url = str(url or "").strip()

        if not url:
            continue

        results.append({
            "occurrence": index,
            "url": url,
            "raw_css": match.group(0),
        })

    return results


def extract_css_backgrounds(
    soup: BeautifulSoup,
    *,
    base_url: str | None,
    source: str,
    page_url: str | None,
    page_id: str | None,
) -> list["ImageOccurrence"]:
    """
    Extract CSS background URLs from:
    - Inline style attributes.
    - Embedded style elements.

    External stylesheet URLs are handled through F032
    and browser-observed resource data.
    """

    results = []

    occurrence = 0

    # --------------------------------------------------------
    # Inline style attributes
    # --------------------------------------------------------

    for tag in soup.find_all(
        attrs={
            "style": True,
        }
    ):

        css_value = str(
            tag.get(
                "style",
                "",
            )
        )

        for item in extract_css_urls(
            css_value
        ):

            occurrence += 1

            classification = {
                "classification": "background",
                "classification_confidence": "high",
                "alt_attribute_present": False,
                "alt_value": None,
                "alt_missing": False,
                "alt_empty": False,
                "role": None,
                "aria_hidden": is_element_hidden(tag),
            }

            results.append(
                create_image_occurrence(
                    occurrence=occurrence,
                    source=source,
                    page_url=page_url,
                    page_id=page_id,
                    element_type="css_background",
                    tag_name=tag.name or "unknown",
                    raw_url=item["url"],
                    base_url=base_url,
                    dom_path=_get_dom_path(tag),
                    classification=classification,
                    attributes={
                        "style": css_value,
                    },
                    source_attribute="style",
                    css_declaration=item["raw_css"],
                    hidden=is_element_hidden(tag),
                )
            )

    # --------------------------------------------------------
    # Embedded style blocks
    # --------------------------------------------------------

    for style_tag in soup.find_all("style"):

        css_value = style_tag.get_text(
            strip=False
        )

        for item in extract_css_urls(
            css_value
        ):

            occurrence += 1

            results.append(
                create_image_occurrence(
                    occurrence=occurrence,
                    source=source,
                    page_url=page_url,
                    page_id=page_id,
                    element_type="css_stylesheet_background",
                    tag_name="style",
                    raw_url=item["url"],
                    base_url=base_url,
                    dom_path=_get_dom_path(style_tag),
                    classification={
                        "classification": "background",
                        "classification_confidence": "medium",
                        "alt_attribute_present": False,
                        "alt_value": None,
                        "alt_missing": False,
                        "alt_empty": False,
                        "role": None,
                        "aria_hidden": False,
                    },
                    attributes={
                        "style_text_hash": _sha256(css_value),
                    },
                    source_attribute="embedded_style",
                    css_declaration=item["raw_css"],
                    hidden=False,
                )
            )

    return results


# ============================================================
# IMAGE DATA MODELS
# ============================================================

@dataclass(slots=True)
class ImageOccurrence:
    """One individual image reference on a page."""

    image_id: str

    occurrence: int

    source: str

    page_id: str | None

    page_url: str | None

    element_type: str

    tag_name: str

    dom_path: str

    source_attribute: str | None

    raw_url: str | None

    resolved_url: str | None

    normalized_url: str | None

    url_scheme: str | None

    url_valid: bool

    url_error: str | None

    alt_attribute_present: bool

    alt: str | None

    alt_normalized: str

    alt_missing: bool

    alt_empty: bool

    title: str | None

    width_attribute: str | None

    height_attribute: str | None

    declared_width: int | None

    declared_height: int | None

    declared_dimensions_valid: bool

    natural_width: int | None

    natural_height: int | None

    natural_dimensions_source: str

    aspect_ratio: float | None

    srcset_raw: str | None

    srcset_candidates: list[dict[str, Any]]

    sizes: str | None

    loading: str | None

    decoding: str | None

    fetchpriority: str | None

    classification: str

    classification_confidence: str

    hidden: bool

    image_group_id: str | None

    attributes: dict[str, Any] = field(
        default_factory=dict
    )

    picture_parent_path: str | None = None

    css_declaration: str | None = None

    resource_id: str | None = None

    http_status: int | None = None

    http_status_state: str = "unknown"

    mime_type: str | None = None

    file_format: str | None = None

    file_size_bytes: int | None = None

    content_hash: str | None = None

    content_hash_method: str | None = None

    file_metadata_available: bool = False

    oversized_image: bool | None = None

    metadata_source: str | None = None

    image_inspection_error: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(slots=True)
class ImageDuplicateGroup:
    """Repeated image URL or identical image-content group."""

    group_id: str

    duplicate_type: str

    identity: str

    occurrences: list[int]

    count: int

    page_urls: list[str]

    image_ids: list[str]

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(slots=True)
class ImageDiagnostic:
    """One image extraction diagnostic."""

    category: str

    message: str

    source: str

    severity: str = "info"

    occurrence: int | None = None

    image_id: str | None = None

    details: dict[str, Any] = field(
        default_factory=dict
    )

    timestamp: str = field(
        default_factory=utc_now
    )

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(slots=True)
class ImageHTMLResult:
    """All image observations from one HTML representation."""

    source: str

    html_available: bool

    page_url: str | None = None

    page_id: str | None = None

    html_bytes: int = 0

    base_url: dict[str, Any] = field(
        default_factory=dict
    )

    images: list[ImageOccurrence] = field(
        default_factory=list
    )

    duplicate_groups: list[
        ImageDuplicateGroup
    ] = field(default_factory=list)

    diagnostics: list[
        ImageDiagnostic
    ] = field(default_factory=list)

    summary: dict[str, Any] = field(
        default_factory=dict
    )

    total_occurrences: int = 0

    unique_image_urls: int = 0

    missing_alt_count: int = 0

    empty_alt_count: int = 0

    missing_dimensions_count: int = 0

    lazy_loaded_count: int = 0

    responsive_image_count: int = 0

    css_background_count: int = 0

    oversized_image_count: int = 0

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(slots=True)
class ImagePageData:
    """Complete image extraction result for one page."""

    page_url: str

    page_id: str | None

    extracted_at: str

    source: ImageHTMLResult

    rendered: ImageHTMLResult | None = None

    source_rendered_differences: dict[
        str,
        Any
    ] = field(default_factory=dict)

    diagnostics: list[
        ImageDiagnostic
    ] = field(default_factory=list)

    extraction_status: str = "complete"

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


# ============================================================
# IMAGE IDENTIFIERS
# ============================================================

def _create_image_id(
    page_url: str | None,
    source: str,
    occurrence: int,
    dom_path: str,
    raw_url: str | None,
    element_type: str,
) -> str:

    identity = "|".join([
        page_url or "",
        source,
        str(occurrence),
        dom_path,
        raw_url or "",
        element_type,
    ])

    return (
        "image_"
        + _sha256(identity)[:20]
    )


# ============================================================
# IMAGE OCCURRENCE CREATION
# ============================================================

def create_image_occurrence(
    *,
    occurrence: int,
    source: str,
    page_url: str | None,
    page_id: str | None,
    element_type: str,
    tag_name: str,
    raw_url: str | None,
    base_url: str | None,
    dom_path: str,
    classification: dict[str, Any],
    attributes: dict[str, Any] | None = None,
    source_attribute: str | None = None,
    css_declaration: str | None = None,
    hidden: bool = False,
    picture_parent_path: str | None = None,
    srcset_raw: str | None = None,
    srcset_candidates: list[dict[str, Any]] | None = None,
    sizes: str | None = None,
    title: str | None = None,
    width_attribute: str | None = None,
    height_attribute: str | None = None,
    loading: str | None = None,
    decoding: str | None = None,
    fetchpriority: str | None = None,
    image_group_id: str | None = None,
) -> ImageOccurrence:
    """Create a complete image observation."""

    resolved = resolve_image_url(
        raw_url,
        base_url,
    )

    def parse_dimension(
        value: str | None,
    ) -> int | None:

        if value is None:
            return None

        try:

            number = int(
                str(value).strip()
            )

            return (
                number
                if number > 0
                else None
            )

        except (ValueError, TypeError):

            return None

    declared_width = parse_dimension(
        width_attribute
    )

    declared_height = parse_dimension(
        height_attribute
    )

    return ImageOccurrence(
        image_id=_create_image_id(
            page_url,
            source,
            occurrence,
            dom_path,
            raw_url,
            element_type,
        ),
        occurrence=occurrence,
        source=source,
        page_id=page_id,
        page_url=page_url,
        element_type=element_type,
        tag_name=tag_name,
        dom_path=dom_path,
        source_attribute=source_attribute,
        raw_url=raw_url,
        resolved_url=resolved["resolved_url"],
        normalized_url=resolved["normalized_url"],
        url_scheme=resolved["scheme"],
        url_valid=resolved["valid"],
        url_error=resolved["error"],
        alt_attribute_present=classification[
            "alt_attribute_present"
        ],
        alt=classification["alt_value"],
        alt_normalized=normalize_text(
            classification["alt_value"]
        ),
        alt_missing=classification["alt_missing"],
        alt_empty=classification["alt_empty"],
        title=title,
        width_attribute=width_attribute,
        height_attribute=height_attribute,
        declared_width=declared_width,
        declared_height=declared_height,
        declared_dimensions_valid=(
            declared_width is not None
            and declared_height is not None
        ),
        natural_width=None,
        natural_height=None,
        natural_dimensions_source="unavailable",
        aspect_ratio=None,
        srcset_raw=srcset_raw,
        srcset_candidates=srcset_candidates or [],
        sizes=sizes,
        loading=loading,
        decoding=decoding,
        fetchpriority=fetchpriority,
        classification=classification[
            "classification"
        ],
        classification_confidence=classification[
            "classification_confidence"
        ],
        hidden=hidden,
        image_group_id=image_group_id,
        attributes=attributes or {},
        picture_parent_path=picture_parent_path,
        css_declaration=css_declaration,
    )


# ============================================================
# IMAGE ELEMENT EXTRACTION
# ============================================================

def _first_present_attribute(
    tag: Tag,
    names: Iterable[str],
) -> tuple[str | None, str | None]:
    """Return the first present image source attribute."""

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


def _picture_parent(
    tag: Tag,
) -> Tag | None:

    parent = tag.parent

    while isinstance(parent, Tag):

        if parent.name == "picture":
            return parent

        parent = parent.parent

    return None


def _find_picture_sources(
    picture: Tag,
) -> list[Tag]:

    return [
        item
        for item in picture.find_all(
            "source",
            recursive=False,
        )
        if isinstance(item, Tag)
    ]


def extract_image_elements(
    soup: BeautifulSoup,
    *,
    page_url: str | None,
    page_id: str | None,
    source: str,
    base_url: str | None,
    start_occurrence: int = 0,
) -> list[ImageOccurrence]:
    """
    Extract img, SVG image and input[type=image] occurrences.

    Picture source candidates are retained as separate records
    and associated with their parent picture group.
    """

    results = []

    occurrence = start_occurrence

    # Preserve actual document order across all image elements.
    elements = [
        tag
        for tag in soup.find_all(True)
        if (
            tag.name in {"img", "image"}
            or (
                tag.name == "input"
                and str(tag.get("type", "")).lower() == "image"
            )
        )
    ]

    for tag in elements:

        if not isinstance(tag, Tag):
            continue

        occurrence += 1

        if tag.name == "img":

            element_type = "img"

        elif tag.name == "image":

            element_type = "svg_image"

        else:

            element_type = "image_input"

        source_attribute, raw_url = (
            _first_present_attribute(
                tag,
                IMAGE_SOURCE_ATTRIBUTES,
            )
        )

        if element_type == "svg_image" and raw_url is None:

            source_attribute, raw_url = (
                _first_present_attribute(
                    tag,
                    (
                        "href",
                        "xlink:href",
                    ),
                )
            )

        if element_type == "image_input" and raw_url is None:

            source_attribute = "src"

        srcset_attribute, srcset_raw = (
            _first_present_attribute(
                tag,
                SRCSET_ATTRIBUTES,
            )
        )

        candidates = parse_srcset(
            srcset_raw
        )

        picture = (
            _picture_parent(tag)
            if tag.name == "img"
            else None
        )

        picture_path = (
            _get_dom_path(picture)
            if picture is not None
            else None
        )

        classification = classify_image(
            tag,
            element_type=element_type,
        )

        attributes = _safe_attributes(
            tag
        )

        if srcset_attribute:

            attributes[
                "_selected_srcset_attribute"
            ] = srcset_attribute

        group_id = (
            "picture_"
            + _sha256(
                picture_path
                + "|"
                + (page_url or "")
            )[:16]
            if picture_path
            else None
        )

        results.append(
            create_image_occurrence(
                occurrence=occurrence,
                source=source,
                page_url=page_url,
                page_id=page_id,
                element_type=element_type,
                tag_name=tag.name or "unknown",
                raw_url=raw_url,
                base_url=base_url,
                dom_path=_get_dom_path(tag),
                classification=classification,
                attributes=attributes,
                source_attribute=source_attribute,
                hidden=is_element_hidden(tag),
                picture_parent_path=picture_path,
                srcset_raw=srcset_raw,
                srcset_candidates=candidates,
                sizes=(
                    str(tag.get("sizes"))
                    if tag.get("sizes") is not None
                    else None
                ),
                title=(
                    str(tag.get("title"))
                    if tag.get("title") is not None
                    else None
                ),
                width_attribute=(
                    str(tag.get("width"))
                    if tag.get("width") is not None
                    else None
                ),
                height_attribute=(
                    str(tag.get("height"))
                    if tag.get("height") is not None
                    else None
                ),
                loading=(
                    str(tag.get("loading"))
                    if tag.get("loading") is not None
                    else None
                ),
                decoding=(
                    str(tag.get("decoding"))
                    if tag.get("decoding") is not None
                    else None
                ),
                fetchpriority=(
                    str(tag.get("fetchpriority"))
                    if tag.get("fetchpriority") is not None
                    else None
                ),
                image_group_id=group_id,
            )
        )

        # ----------------------------------------------------
        # Picture <source> elements
        # ----------------------------------------------------

        if picture is not None:

            for picture_source in _find_picture_sources(
                picture
            ):

                occurrence += 1

                source_attribute, source_url = (
                    _first_present_attribute(
                        picture_source,
                        IMAGE_SOURCE_ATTRIBUTES,
                    )
                )

                source_srcset_attribute, source_srcset = (
                    _first_present_attribute(
                        picture_source,
                        SRCSET_ATTRIBUTES,
                    )
                )

                source_candidates = parse_srcset(
                    source_srcset
                )

                results.append(
                    create_image_occurrence(
                        occurrence=occurrence,
                        source=source,
                        page_url=page_url,
                        page_id=page_id,
                        element_type="picture_source",
                        tag_name="source",
                        raw_url=source_url,
                        base_url=base_url,
                        dom_path=_get_dom_path(
                            picture_source
                        ),
                        classification={
                            "classification": "content",
                            "classification_confidence": "medium",
                            "alt_attribute_present": False,
                            "alt_value": None,
                            "alt_missing": False,
                            "alt_empty": False,
                            "role": None,
                            "aria_hidden": is_element_hidden(
                                picture_source
                            ),
                        },
                        attributes={
                            **_safe_attributes(
                                picture_source
                            ),
                            "_selected_srcset_attribute": (
                                source_srcset_attribute
                            ),
                        },
                        source_attribute=source_attribute,
                        hidden=is_element_hidden(
                            picture_source
                        ),
                        picture_parent_path=picture_path,
                        srcset_raw=source_srcset,
                        srcset_candidates=source_candidates,
                        sizes=(
                            str(picture_source.get("sizes"))
                            if picture_source.get("sizes") is not None
                            else None
                        ),
                        image_group_id=group_id,
                    )
                )

    return results


# ============================================================
# VIDEO POSTER EXTRACTION
# ============================================================

def extract_video_posters(
    soup: BeautifulSoup,
    *,
    page_url: str | None,
    page_id: str | None,
    source: str,
    base_url: str | None,
    start_occurrence: int = 0,
) -> list[ImageOccurrence]:

    results = []

    occurrence = start_occurrence

    for tag in soup.find_all(
        "video",
        attrs={
            "poster": True,
        },
    ):

        occurrence += 1

        raw_url = str(
            tag.get("poster")
        )

        results.append(
            create_image_occurrence(
                occurrence=occurrence,
                source=source,
                page_url=page_url,
                page_id=page_id,
                element_type="video_poster",
                tag_name="video",
                raw_url=raw_url,
                base_url=base_url,
                dom_path=_get_dom_path(tag),
                classification={
                    "classification": "video_poster",
                    "classification_confidence": "high",
                    "alt_attribute_present": False,
                    "alt_value": None,
                    "alt_missing": False,
                    "alt_empty": False,
                    "role": None,
                    "aria_hidden": is_element_hidden(tag),
                },
                attributes=_safe_attributes(tag),
                source_attribute="poster",
                hidden=is_element_hidden(tag),
            )
        )

    return results


# ============================================================
# IMAGE PRELOAD EXTRACTION
# ============================================================

def extract_image_preloads(
    soup: BeautifulSoup,
    *,
    page_url: str | None,
    page_id: str | None,
    source: str,
    base_url: str | None,
    start_occurrence: int = 0,
) -> list[ImageOccurrence]:
    """
    Extract image preload references.

    Only link elements explicitly declaring:
        rel=preload
        as=image

    are included.
    """

    results = []

    occurrence = start_occurrence

    for tag in soup.find_all(
        "link"
    ):

        rel = tag.get(
            "rel",
            [],
        )

        if isinstance(rel, str):
            rel = rel.split()

        rel = {
            str(item).lower()
            for item in rel
        }

        if "preload" not in rel:
            continue

        if str(
            tag.get(
                "as",
                "",
            )
        ).lower() != "image":

            continue

        occurrence += 1

        raw_url = tag.get(
            "href"
        )

        srcset_raw = tag.get(
            "imagesrcset"
        )

        candidates = parse_srcset(
            str(srcset_raw)
            if srcset_raw is not None
            else None
        )

        results.append(
            create_image_occurrence(
                occurrence=occurrence,
                source=source,
                page_url=page_url,
                page_id=page_id,
                element_type="image_preload",
                tag_name="link",
                raw_url=(
                    str(raw_url)
                    if raw_url is not None
                    else None
                ),
                base_url=base_url,
                dom_path=_get_dom_path(tag),
                classification={
                    "classification": "preload",
                    "classification_confidence": "high",
                    "alt_attribute_present": False,
                    "alt_value": None,
                    "alt_missing": False,
                    "alt_empty": False,
                    "role": None,
                    "aria_hidden": False,
                },
                attributes=_safe_attributes(tag),
                source_attribute="href",
                srcset_raw=(
                    str(srcset_raw)
                    if srcset_raw is not None
                    else None
                ),
                srcset_candidates=candidates,
                sizes=(
                    str(tag.get("imagesizes"))
                    if tag.get("imagesizes") is not None
                    else None
                ),
            )
        )

    return results


# ============================================================
# RESOURCE METADATA ENRICHMENT
# ============================================================

def _find_resource_metadata(
    image: ImageOccurrence,
    resource_metadata: Mapping[str, Any] | None,
) -> Any:
    """Find resource metadata using available URL identities."""

    if not resource_metadata:
        return None

    keys = (
        image.normalized_url,
        image.resolved_url,
        image.raw_url,
    )

    for key in keys:

        if key and key in resource_metadata:

            return resource_metadata[key]

    return None


def enrich_image_from_resource(
    image: ImageOccurrence,
    metadata: Any,
    *,
    large_image_threshold: int = DEFAULT_LARGE_IMAGE_BYTES,
) -> None:
    """
    Enrich an image with crawler/resource observations.

    Accepted metadata fields include:
    - resource_id
    - status/status_code
    - mime_type/content_type
    - size_bytes/content_length
    - natural_width/width
    - natural_height/height
    - final_url
    - body/content/image_bytes
    """

    if metadata is None:
        return

    image.metadata_source = "resource_metadata"

    image.resource_id = _get_value(
        metadata,
        "resource_id",
        "id",
    )

    status = _get_value(
        metadata,
        "status",
        "status_code",
        "http_status",
    )

    if status is not None:

        try:

            image.http_status = int(
                status
            )

            image.http_status_state = "observed"

        except (ValueError, TypeError):

            image.http_status_state = "invalid_metadata"

    mime = _get_value(
        metadata,
        "mime_type",
        "content_type",
    )

    if mime:

        image.mime_type = str(
            mime
        ).split(";")[0].strip().lower()

        if image.mime_type.startswith("image/"):

            image.file_format = (
                image.mime_type.split("/", 1)[1]
            )

    size = _get_value(
        metadata,
        "size_bytes",
        "content_length",
        "file_size",
    )

    if size is not None:

        try:

            image.file_size_bytes = int(
                size
            )

            if image.file_size_bytes < 0:
                image.file_size_bytes = None

        except (ValueError, TypeError):

            pass

    final_url = _get_value(
        metadata,
        "final_url",
        "resolved_url",
    )

    if final_url and not image.resolved_url:

        image.resolved_url = str(
            final_url
        )

    width = _get_value(
        metadata,
        "natural_width",
        "pixel_width",
        "image_width",
    )

    height = _get_value(
        metadata,
        "natural_height",
        "pixel_height",
        "image_height",
    )

    if width is not None and height is not None:

        try:

            width = int(width)

            height = int(height)

            if width > 0 and height > 0:

                image.natural_width = width

                image.natural_height = height

                image.natural_dimensions_source = (
                    "resource_metadata"
                )

        except (ValueError, TypeError):

            pass

    supplied_hash = _get_value(
        metadata,
        "content_hash",
        "sha256",
    )

    if supplied_hash:

        image.content_hash = str(
            supplied_hash
        )

        image.content_hash_method = (
            "resource_metadata"
        )

    image.file_metadata_available = True

    if image.file_size_bytes is not None:

        image.oversized_image = (
            image.file_size_bytes > large_image_threshold
        )


# ============================================================
# OPTIONAL IMAGE BYTE INSPECTION
# ============================================================

def inspect_image_bytes(
    image_bytes: bytes,
) -> dict[str, Any]:
    """
    Inspect already-available image bytes using Pillow.

    This function never downloads image data.

    It returns format, dimensions, MIME estimate, byte size
    and a content hash where possible.
    """

    result = {
        "available": False,
        "file_size_bytes": len(image_bytes),
        "content_hash": _sha256(image_bytes),
        "content_hash_method": "sha256",
        "file_format": None,
        "mime_type": None,
        "width": None,
        "height": None,
        "aspect_ratio": None,
        "error": None,
    }

    if PILImage is None:

        result["error"] = (
            "Pillow is not installed."
        )

        return result

    try:

        with PILImage.open(
            BytesIO(image_bytes)
        ) as img:

            width, height = img.size

            image_format = img.format

            result.update({
                "available": True,
                "file_format": image_format,
                "mime_type": (
                    PILImage.MIME.get(
                        image_format
                    )
                    if image_format
                    else None
                ),
                "width": width,
                "height": height,
                "aspect_ratio": (
                    round(
                        width / height,
                        4,
                    )
                    if height
                    else None
                ),
            })

    except Exception as exc:

        result["error"] = str(exc)

    return result


def enrich_image_from_bytes(
    image: ImageOccurrence,
    image_bytes: bytes,
    *,
    large_image_threshold: int = DEFAULT_LARGE_IMAGE_BYTES,
) -> None:
    """Attach inspected byte metadata to an image observation."""

    if not isinstance(image_bytes, bytes):
        raise TypeError(
            "image_bytes must be bytes."
        )

    metadata = inspect_image_bytes(
        image_bytes
    )

    image.file_size_bytes = metadata[
        "file_size_bytes"
    ]

    image.content_hash = metadata[
        "content_hash"
    ]

    image.content_hash_method = metadata[
        "content_hash_method"
    ]

    if metadata["file_format"]:

        image.file_format = metadata[
            "file_format"
        ]

    if metadata["mime_type"]:

        image.mime_type = metadata[
            "mime_type"
        ]

    if metadata["available"]:

        image.natural_width = metadata[
            "width"
        ]

        image.natural_height = metadata[
            "height"
        ]

        image.natural_dimensions_source = (
            "pillow_image_bytes"
        )

    image.file_metadata_available = (
        metadata["available"]
    )

    image.image_inspection_error = (
        metadata["error"]
    )

    image.oversized_image = (
        image.file_size_bytes > large_image_threshold
    )


# ============================================================
# SRCSET URL ENRICHMENT
# ============================================================

def enrich_srcset_candidates(
    image: ImageOccurrence,
    *,
    base_url: str | None,
) -> None:
    """Resolve every responsive image candidate."""

    for candidate in image.srcset_candidates:

        resolved = resolve_image_url(
            candidate.get("url"),
            base_url,
        )

        candidate["resolved_url"] = (
            resolved["resolved_url"]
        )

        candidate["normalized_url"] = (
            resolved["normalized_url"]
        )

        candidate["url_valid"] = (
            resolved["valid"]
        )

        candidate["url_error"] = (
            resolved["error"]
        )


# ============================================================
# DUPLICATE DETECTION
# ============================================================

def detect_duplicate_images(
    images: list[ImageOccurrence],
) -> list[ImageDuplicateGroup]:
    """
    Detect duplicate image URLs and identical file hashes.

    Occurrences are never removed.
    """

    groups = []

    # --------------------------------------------------------
    # Duplicate URLs
    # --------------------------------------------------------

    url_groups = defaultdict(list)

    for image in images:

        if image.normalized_url:

            url_groups[
                image.normalized_url
            ].append(image)

    for identity, occurrences in url_groups.items():

        if len(occurrences) < 2:
            continue

        group_id = (
            "image_url_group_"
            + _sha256(identity)[:16]
        )

        groups.append(
            ImageDuplicateGroup(
                group_id=group_id,
                duplicate_type="same_normalized_url",
                identity=identity,
                occurrences=[
                    item.occurrence
                    for item in occurrences
                ],
                count=len(occurrences),
                page_urls=sorted({
                    item.page_url or ""
                    for item in occurrences
                }),
                image_ids=[
                    item.image_id
                    for item in occurrences
                ],
            )
        )

    # --------------------------------------------------------
    # Duplicate binary hashes
    # --------------------------------------------------------

    hash_groups = defaultdict(list)

    for image in images:

        if (
            image.content_hash
            and image.content_hash_method
        ):

            hash_groups[
                image.content_hash
            ].append(image)

    for identity, occurrences in hash_groups.items():

        if len(occurrences) < 2:
            continue

        group_id = (
            "image_hash_group_"
            + _sha256(identity)[:16]
        )

        groups.append(
            ImageDuplicateGroup(
                group_id=group_id,
                duplicate_type="identical_file_hash",
                identity=identity,
                occurrences=[
                    item.occurrence
                    for item in occurrences
                ],
                count=len(occurrences),
                page_urls=sorted({
                    item.page_url or ""
                    for item in occurrences
                }),
                image_ids=[
                    item.image_id
                    for item in occurrences
                ],
            )
        )

    return groups


# ============================================================
# SUMMARY
# ============================================================

def build_image_summary(
    images: list[ImageOccurrence],
) -> dict[str, Any]:
    """Build descriptive image metrics."""

    unique_urls = {
        image.normalized_url
        for image in images
        if image.normalized_url
    }

    return {
        "total_image_occurrences": len(images),
        "unique_image_urls": len(unique_urls),
        "missing_alt_count": sum(
            1
            for image in images
            if image.alt_missing
        ),
        "empty_alt_count": sum(
            1
            for image in images
            if image.alt_empty
        ),
        "populated_alt_count": sum(
            1
            for image in images
            if (
                image.alt_attribute_present
                and not image.alt_empty
            )
        ),
        "missing_src_count": sum(
            1
            for image in images
            if not image.raw_url
        ),
        "missing_dimensions_count": sum(
            1
            for image in images
            if (
                image.declared_width is None
                or image.declared_height is None
            )
        ),
        "invalid_dimensions_count": sum(
            1
            for image in images
            if (
                image.width_attribute is not None
                and image.declared_width is None
            ) or (
                image.height_attribute is not None
                and image.declared_height is None
            )
        ),
        "lazy_loaded_count": sum(
            1
            for image in images
            if (
                image.loading == "lazy"
                or image.source_attribute in {
                    "data-src",
                    "data-lazy-src",
                    "data-original",
                    "data-original-src",
                    "data-actualsrc",
                }
            )
        ),
        "responsive_image_count": sum(
            1
            for image in images
            if image.srcset_candidates
        ),
        "srcset_candidate_count": sum(
            len(image.srcset_candidates)
            for image in images
        ),
        "css_background_count": sum(
            1
            for image in images
            if image.element_type in {
                "css_background",
                "css_stylesheet_background",
            }
        ),
        "picture_source_count": sum(
            1
            for image in images
            if image.element_type == "picture_source"
        ),
        "image_preload_count": sum(
            1
            for image in images
            if image.element_type == "image_preload"
        ),
        "hidden_image_count": sum(
            1
            for image in images
            if image.hidden
        ),
        "oversized_image_count": sum(
            1
            for image in images
            if image.oversized_image is True
        ),
        "resource_metadata_available_count": sum(
            1
            for image in images
            if image.file_metadata_available
        ),
        "http_status_observed_count": sum(
            1
            for image in images
            if image.http_status is not None
        ),
        "element_type_counts": dict(
            Counter(
                image.element_type
                for image in images
            )
        ),
        "file_format_counts": dict(
            Counter(
                image.file_format
                for image in images
                if image.file_format
            )
        ),
        "loading_attribute_counts": dict(
            Counter(
                image.loading
                for image in images
                if image.loading
            )
        ),
    }


# ============================================================
# DIAGNOSTICS
# ============================================================

def generate_image_diagnostics(
    result: ImageHTMLResult,
    *,
    large_image_threshold: int = DEFAULT_LARGE_IMAGE_BYTES,
) -> list[ImageDiagnostic]:
    """Generate image extraction diagnostics."""

    diagnostics = []

    if not result.html_available:

        diagnostics.append(
            ImageDiagnostic(
                category="html_unavailable",
                message=(
                    "HTML was unavailable for image extraction."
                ),
                source=result.source,
                severity="warning",
            )
        )

        return diagnostics

    if not result.images:

        diagnostics.append(
            ImageDiagnostic(
                category="no_images_found",
                message=(
                    "No image references were extracted."
                ),
                source=result.source,
                severity="info",
            )
        )

    for image in result.images:

        if image.alt_missing and image.element_type == "img":

            diagnostics.append(
                ImageDiagnostic(
                    category="missing_alt",
                    message=(
                        "Image has no alt attribute."
                    ),
                    source=result.source,
                    severity="warning",
                    occurrence=image.occurrence,
                    image_id=image.image_id,
                    details={
                        "url": image.resolved_url,
                        "dom_path": image.dom_path,
                    },
                )
            )

        elif image.alt_empty and image.element_type == "img":

            diagnostics.append(
                ImageDiagnostic(
                    category="empty_alt",
                    message=(
                        "Image has an explicitly empty alt attribute. This may be intentional for decorative images."
                    ),
                    source=result.source,
                    severity="info",
                    occurrence=image.occurrence,
                    image_id=image.image_id,
                    details={
                        "url": image.resolved_url,
                        "dom_path": image.dom_path,
                    },
                )
            )

        if (
            image.element_type == "img"
            and not image.raw_url
            and not image.srcset_candidates
        ):

            diagnostics.append(
                ImageDiagnostic(
                    category="missing_image_source",
                    message=(
                        "Image has no usable source or srcset reference."
                    ),
                    source=result.source,
                    severity="warning",
                    occurrence=image.occurrence,
                    image_id=image.image_id,
                )
            )

        if image.url_error:

            diagnostics.append(
                ImageDiagnostic(
                    category="invalid_image_url",
                    message=image.url_error,
                    source=result.source,
                    severity="warning",
                    occurrence=image.occurrence,
                    image_id=image.image_id,
                    details={
                        "raw_url": image.raw_url,
                    },
                )
            )

        if (
            image.element_type == "img"
            and (
                image.declared_width is None
                or image.declared_height is None
            )
        ):

            diagnostics.append(
                ImageDiagnostic(
                    category="missing_declared_dimensions",
                    message=(
                        "Image is missing one or both declared dimensions."
                    ),
                    source=result.source,
                    severity="info",
                    occurrence=image.occurrence,
                    image_id=image.image_id,
                    details={
                        "width": image.width_attribute,
                        "height": image.height_attribute,
                        "natural_width": image.natural_width,
                        "natural_height": image.natural_height,
                    },
                )
            )

        if image.oversized_image is True:

            diagnostics.append(
                ImageDiagnostic(
                    category="oversized_image",
                    message=(
                        "Image exceeds the configured file-size threshold."
                    ),
                    source=result.source,
                    severity="info",
                    occurrence=image.occurrence,
                    image_id=image.image_id,
                    details={
                        "file_size_bytes": image.file_size_bytes,
                        "threshold_bytes": large_image_threshold,
                    },
                )
            )

        if (
            image.loading == "lazy"
            and image.fetchpriority == "high"
        ):

            diagnostics.append(
                ImageDiagnostic(
                    category="lazy_loading_high_priority",
                    message=(
                        "Image combines lazy loading with high fetch priority. Review whether this is intentional."
                    ),
                    source=result.source,
                    severity="info",
                    occurrence=image.occurrence,
                    image_id=image.image_id,
                )
            )

        for candidate in image.srcset_candidates:

            if not candidate.get(
                "valid_descriptor",
                True,
            ):

                diagnostics.append(
                    ImageDiagnostic(
                        category="invalid_srcset_descriptor",
                        message=(
                            "Responsive image candidate has an invalid descriptor."
                        ),
                        source=result.source,
                        severity="warning",
                        occurrence=image.occurrence,
                        image_id=image.image_id,
                        details=candidate,
                    )
                )

    return diagnostics


# ============================================================
# SINGLE HTML EXTRACTION
# ============================================================

def extract_html_images(
    html: str | bytes | None,
    *,
    page_url: str | None,
    page_id: str | None = None,
    source: str = "source_html",
    parser: str = DEFAULT_PARSER,
    resource_metadata: Mapping[str, Any] | None = None,
    image_bytes_by_url: Mapping[str, bytes] | None = None,
    large_image_threshold: int = DEFAULT_LARGE_IMAGE_BYTES,
) -> ImageHTMLResult:
    """
    Extract image references from one HTML representation.

    resource_metadata:
        Optional mapping keyed by image URL, containing
        already-observed crawler/resource metadata.

    image_bytes_by_url:
        Optional mapping keyed by image URL containing
        already-downloaded image bytes.

    Neither mapping triggers network activity.
    """

    if source not in VALID_SOURCES:

        raise ValueError(
            "source must be source_html or rendered_html."
        )

    html_value = _extract_html(
        html
    )

    if html_value is None:

        result = ImageHTMLResult(
            source=source,
            html_available=False,
            page_url=page_url,
            page_id=page_id,
        )

        result.diagnostics = (
            generate_image_diagnostics(
                result,
                large_image_threshold=large_image_threshold,
            )
        )

        return result

    result = ImageHTMLResult(
        source=source,
        html_available=True,
        page_url=page_url,
        page_id=page_id,
        html_bytes=len(
            html_value.encode(
                "utf-8",
                errors="replace",
            )
        ),
    )

    try:

        soup = BeautifulSoup(
            html_value,
            parser,
        )

    except Exception as exc:

        result.html_available = False

        result.diagnostics.append(
            ImageDiagnostic(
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

    base_url = result.base_url.get(
        "effective_base_url"
    )

    # --------------------------------------------------------
    # Standard image elements
    # --------------------------------------------------------

    images = extract_image_elements(
        soup,
        page_url=page_url,
        page_id=page_id,
        source=source,
        base_url=base_url,
    )

    # --------------------------------------------------------
    # Video posters
    # --------------------------------------------------------

    images.extend(
        extract_video_posters(
            soup,
            page_url=page_url,
            page_id=page_id,
            source=source,
            base_url=base_url,
            start_occurrence=len(images),
        )
    )

    # --------------------------------------------------------
    # Image preloads
    # --------------------------------------------------------

    images.extend(
        extract_image_preloads(
            soup,
            page_url=page_url,
            page_id=page_id,
            source=source,
            base_url=base_url,
            start_occurrence=len(images),
        )
    )

    # --------------------------------------------------------
    # CSS backgrounds
    # --------------------------------------------------------

    images.extend(
        extract_css_backgrounds(
            soup,
            base_url=base_url,
            source=source,
            page_url=page_url,
            page_id=page_id,
        )
    )

    # --------------------------------------------------------
    # Normalize occurrence order
    # --------------------------------------------------------

    for index, image in enumerate(
        images,
        start=1,
    ):

        image.occurrence = index

        image.image_id = _create_image_id(
            page_url,
            source,
            index,
            image.dom_path,
            image.raw_url,
            image.element_type,
        )

        enrich_srcset_candidates(
            image,
            base_url=base_url,
        )

    # --------------------------------------------------------
    # Resource metadata
    # --------------------------------------------------------

    for image in images:

        metadata = _find_resource_metadata(
            image,
            resource_metadata,
        )

        if metadata is not None:

            enrich_image_from_resource(
                image,
                metadata,
                large_image_threshold=large_image_threshold,
            )

        # ----------------------------------------------------
        # Optional already-available image bytes
        # ----------------------------------------------------

        if image_bytes_by_url:

            byte_keys = (
                image.normalized_url,
                image.resolved_url,
                image.raw_url,
            )

            image_bytes = None

            for key in byte_keys:

                if key and key in image_bytes_by_url:

                    image_bytes = image_bytes_by_url[key]

                    break

            if isinstance(image_bytes, bytes):

                enrich_image_from_bytes(
                    image,
                    image_bytes,
                    large_image_threshold=large_image_threshold,
                )

    result.images = images

    # --------------------------------------------------------
    # Duplicate detection
    # --------------------------------------------------------

    result.duplicate_groups = (
        detect_duplicate_images(
            images
        )
    )

    # --------------------------------------------------------
    # Summary
    # --------------------------------------------------------

    result.summary = build_image_summary(
        images
    )

    result.total_occurrences = len(
        images
    )

    result.unique_image_urls = (
        result.summary["unique_image_urls"]
    )

    result.missing_alt_count = (
        result.summary["missing_alt_count"]
    )

    result.empty_alt_count = (
        result.summary["empty_alt_count"]
    )

    result.missing_dimensions_count = (
        result.summary["missing_dimensions_count"]
    )

    result.lazy_loaded_count = (
        result.summary["lazy_loaded_count"]
    )

    result.responsive_image_count = (
        result.summary["responsive_image_count"]
    )

    result.css_background_count = (
        result.summary["css_background_count"]
    )

    result.oversized_image_count = (
        result.summary["oversized_image_count"]
    )

    # --------------------------------------------------------
    # Diagnostics
    # --------------------------------------------------------

    result.diagnostics = (
        generate_image_diagnostics(
            result,
            large_image_threshold=large_image_threshold,
        )
    )

    return result


# ============================================================
# SOURCE / RENDERED COMPARISON
# ============================================================

def _image_signature(
    image: ImageOccurrence,
) -> tuple[Any, ...]:

    return (
        image.element_type,
        image.normalized_url
        or image.resolved_url
        or image.raw_url,
        image.alt_normalized,
        image.srcset_raw,
        image.sizes,
    )


def compare_images(
    source: ImageHTMLResult,
    rendered: ImageHTMLResult,
) -> dict[str, Any]:
    """
    Compare source and rendered image observations.

    Uses multiset comparison so repeated image occurrences
    are not silently collapsed.
    """

    source_signatures = [
        _image_signature(image)
        for image in source.images
    ]

    rendered_signatures = [
        _image_signature(image)
        for image in rendered.images
    ]

    source_counts = Counter(
        source_signatures
    )

    rendered_counts = Counter(
        rendered_signatures
    )

    all_signatures = list(
        dict.fromkeys(
            source_signatures
            + rendered_signatures
        )
    )

    added = []

    missing = []

    for signature in all_signatures:

        source_count = source_counts[
            signature
        ]

        rendered_count = rendered_counts[
            signature
        ]

        if rendered_count > source_count:

            added.extend(
                [signature]
                * (
                    rendered_count - source_count
                )
            )

        elif source_count > rendered_count:

            missing.extend(
                [signature]
                * (
                    source_count - rendered_count
                )
            )

    return {
        "source_count": len(source.images),
        "rendered_count": len(rendered.images),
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
# MAIN EXTRACTOR
# ============================================================

class ImageExtractor:
    """
    Extract image references from source and rendered HTML.

    Optional enrichment is accepted from resource data
    and already-available image bytes.
    """

    def __init__(
        self,
        *,
        parser: str = DEFAULT_PARSER,
        large_image_threshold: int = DEFAULT_LARGE_IMAGE_BYTES,
    ) -> None:

        if not isinstance(parser, str) or not parser.strip():

            raise ValueError(
                "parser must be a non-empty string."
            )

        if large_image_threshold <= 0:

            raise ValueError(
                "large_image_threshold must be positive."
            )

        self.parser = parser.strip()

        self.large_image_threshold = (
            large_image_threshold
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
        resource_metadata: Mapping[str, Any] | None = None,
        image_bytes_by_url: Mapping[str, bytes] | None = None,
    ) -> ImagePageData:
        """
        Extract source and optional rendered image observations.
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

        source_result = extract_html_images(
            source_html,
            page_url=page_url,
            page_id=page_id,
            source="source_html",
            parser=self.parser,
            resource_metadata=resource_metadata,
            image_bytes_by_url=image_bytes_by_url,
            large_image_threshold=self.large_image_threshold,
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

            rendered_result = extract_html_images(
                rendered_source,
                page_url=page_url,
                page_id=page_id,
                source="rendered_html",
                parser=self.parser,
                resource_metadata=resource_metadata,
                image_bytes_by_url=image_bytes_by_url,
                large_image_threshold=self.large_image_threshold,
            )

            differences = compare_images(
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

            if differences.get(
                "sequence_changed"
            ):

                diagnostics.append(
                    ImageDiagnostic(
                        category="rendered_image_difference",
                        message=(
                            "Image observations differ between source HTML and rendered DOM."
                        ),
                        source="combined",
                        severity="info",
                        details={
                            "source_count": len(
                                source_result.images
                            ),
                            "rendered_count": len(
                                rendered_result.images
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

        return ImagePageData(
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

def extract_page_images(
    *,
    page_url: str | None = None,
    page_id: str | None = None,
    html: str | bytes | None = None,
    response: Any = None,
    rendered: Any = None,
    rendered_html: str | bytes | None = None,
    resource_metadata: Mapping[str, Any] | None = None,
    image_bytes_by_url: Mapping[str, bytes] | None = None,
    parser: str = DEFAULT_PARSER,
    large_image_threshold: int = DEFAULT_LARGE_IMAGE_BYTES,
) -> ImagePageData:
    """
    Extract every observable image reference on a page.

    Example:

        result = extract_page_images(
            page_url="https://example.com/",
            html=html,
        )

        print(
            result.source.total_occurrences
        )

        for image in result.source.images:

            print(
                image.resolved_url,
                image.alt,
                image.declared_width,
                image.declared_height,
            )

        print(
            result.source.summary
        )
    """

    extractor = ImageExtractor(
        parser=parser,
        large_image_threshold=large_image_threshold,
    )

    return extractor.extract(
        page_url=page_url,
        page_id=page_id,
        html=html,
        response=response,
        rendered=rendered,
        rendered_html=rendered_html,
        resource_metadata=resource_metadata,
        image_bytes_by_url=image_bytes_by_url,
    )


def extract_images_from_html(
    html: str | bytes,
    *,
    page_url: str | None = None,
    page_id: str | None = None,
    source: str = "source_html",
    parser: str = DEFAULT_PARSER,
) -> ImageHTMLResult:
    """Extract images from one HTML representation."""

    return extract_html_images(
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
    "ImageOccurrence",
    "ImageDuplicateGroup",
    "ImageDiagnostic",
    "ImageHTMLResult",
    "ImagePageData",
    "ImageExtractor",
    "extract_page_images",
    "extract_images_from_html",
    "extract_html_images",
    "extract_image_elements",
    "extract_video_posters",
    "extract_image_preloads",
    "extract_css_backgrounds",
    "extract_css_urls",
    "parse_srcset",
    "resolve_image_url",
    "extract_base_url",
    "classify_image",
    "create_image_occurrence",
    "enrich_image_from_resource",
    "enrich_image_from_bytes",
    "inspect_image_bytes",
    "detect_duplicate_images",
    "build_image_summary",
    "generate_image_diagnostics",
    "compare_images",
    "is_element_hidden",
    "normalize_text",
    "utc_now",
]
