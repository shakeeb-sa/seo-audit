
"""
SEO Auditor - Metadata Extraction

File: extraction/metadata.py
Module: F027

Responsibilities:
- Extract every HTML title element.
- Preserve empty and whitespace-only titles.
- Extract every meta element occurrence.
- Extract descriptions, keywords and robots metadata.
- Extract Open Graph properties.
- Extract Twitter Card metadata.
- Preserve duplicate and conflicting declarations.
- Preserve raw HTML attributes and occurrence order.
- Capture metadata source and DOM location.
- Compare original source and rendered metadata.
- Generate extraction diagnostics.
- Provide convenient metadata summary fields.

Integration:
- F026 extraction/technical.py handles technical SEO signals.
- F027 extraction/metadata.py handles page and social metadata.
- F028 extraction/headings.py handles heading extraction.
- F038 extraction/page_data.py assembles page datasets.
- F042 analysis/duplicates.py handles cross-page duplicates.

Important:
This module extracts observed metadata only.
It does not calculate SEO scores or recommendations.

Python: 3.11+
HTML parser: BeautifulSoup
External dependency: beautifulsoup4.

All metadata occurrences are preserved.
No first-match-only extraction is performed.
"""

from __future__ import annotations

import re
import unicodedata

from collections import defaultdict
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from typing import Any, Iterable, Mapping

from bs4 import BeautifulSoup, Tag


# ============================================================
# CONSTANTS
# ============================================================

DEFAULT_PARSER = "html.parser"

TITLE_TAG = "title"

DESCRIPTION_NAMES = frozenset({
    "description",
})

KEYWORD_NAMES = frozenset({
    "keywords",
    "news_keywords",
    "article:tag",
})

ROBOTS_NAMES = frozenset({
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
})

OPEN_GRAPH_PREFIX = "og:"

TWITTER_PREFIX = "twitter:"

SOCIAL_IMAGE_PROPERTIES = frozenset({
    "og:image",
    "og:image:url",
    "og:image:secure_url",
    "twitter:image",
    "twitter:image:src",
})

SOCIAL_URL_PROPERTIES = frozenset({
    "og:url",
    "twitter:url",
})

SOCIAL_TITLE_PROPERTIES = frozenset({
    "og:title",
    "twitter:title",
})

SOCIAL_DESCRIPTION_PROPERTIES = frozenset({
    "og:description",
    "twitter:description",
})

SOCIAL_TYPE_PROPERTIES = frozenset({
    "og:type",
    "twitter:card",
})

SOCIAL_SITE_PROPERTIES = frozenset({
    "og:site_name",
    "twitter:site",
    "twitter:site:id",
    "twitter:creator",
    "twitter:creator:id",
})

SOCIAL_LOCALE_PROPERTIES = frozenset({
    "og:locale",
    "og:locale:alternate",
})

SOCIAL_REQUIRED_OG = (
    "og:title",
    "og:type",
    "og:image",
    "og:url",
)

SOCIAL_REQUIRED_TWITTER = (
    "twitter:card",
)

SOCIAL_RECOMMENDED_TWITTER = (
    "twitter:title",
    "twitter:description",
    "twitter:image",
)

# These properties are commonly useful for SEO and social sharing.
# Unknown metadata properties are still preserved.

KNOWN_META_CATEGORIES = {
    "description": "description",
    "keywords": "keywords",
    "news_keywords": "keywords",
    "robots": "robots",
    "googlebot": "robots",
    "googlebot-news": "robots",
    "googlebot-image": "robots",
    "googlebot-video": "robots",
    "bingbot": "robots",
    "slurp": "robots",
    "duckduckbot": "robots",
    "yandex": "robots",
    "yandexbot": "robots",
    "baiduspider": "robots",
    "applebot": "robots",
    "author": "author",
    "generator": "generator",
    "publisher": "publisher",
    "application-name": "application",
    "theme-color": "theme",
    "color-scheme": "theme",
    "referrer": "referrer",
    "format-detection": "mobile",
    "viewport": "viewport",
    "content-language": "language",
    "rating": "rating",
    "classification": "classification",
    "copyright": "copyright",
    "revisit-after": "crawler",
    "distribution": "distribution",
    "expires": "date",
    "date": "date",
    "dc.title": "dublin_core",
    "dc.creator": "dublin_core",
    "dc.description": "dublin_core",
    "dc.subject": "dublin_core",
    "dc.publisher": "dublin_core",
    "dc.date": "dublin_core",
    "dc.language": "dublin_core",
    "dcterms.title": "dublin_core",
    "dcterms.description": "dublin_core",
    "dcterms.creator": "dublin_core",
    "dcterms.subject": "dublin_core",
    "dcterms.publisher": "dublin_core",
    "dcterms.date": "dublin_core",
    "dcterms.language": "dublin_core",
}

# Heuristic weights for approximate title pixel-width estimation.
# This is an estimate, not a browser-measured width.
NARROW_CHARACTERS = frozenset(
    "ilI.,:;!|'`"
)

WIDE_CHARACTERS = frozenset(
    "MW@#%&"
)

WHITESPACE_WEIGHT = 0.28

NARROW_WEIGHT = 0.28

WIDE_WEIGHT = 0.90

DEFAULT_WEIGHT = 0.53


# ============================================================
# GENERAL HELPERS
# ============================================================

def utc_now() -> str:
    """Return an ISO-8601 UTC timestamp."""

    return datetime.now(timezone.utc).isoformat()


def normalize_whitespace(value: str) -> str:
    """Collapse repeated whitespace into single spaces."""

    return " ".join(value.split())


def normalize_metadata_value(
    value: str | None,
) -> str | None:
    """
    Produce a normalized metadata value.

    The original value is preserved separately.
    """

    if value is None:
        return None

    return normalize_whitespace(value).strip()


def _string(value: Any) -> str | None:
    """Convert supported values to strings."""

    if value is None:
        return None

    if isinstance(value, bytes):

        return value.decode(
            "utf-8",
            errors="replace",
        )

    return str(value)


def _get_value(
    obj: Any,
    *names: str,
    default: Any = None,
) -> Any:
    """Read values from dictionaries or objects."""

    if isinstance(obj, Mapping):

        for name in names:

            if name in obj:
                return obj[name]

    if obj is not None:

        for name in names:

            if hasattr(obj, name):

                return getattr(obj, name)

    return default


def _extract_html(value: Any) -> str | None:
    """Accept HTML strings, bytes and compatible result objects."""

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
        "body_text",
        "rendered_html",
        "html",
        "text",
    ):

        candidate = _get_value(value, name)

        if isinstance(candidate, str):
            return candidate

    for name in (
        "body",
        "content",
    ):

        candidate = _get_value(value, name)

        if isinstance(candidate, bytes):

            return candidate.decode(
                "utf-8",
                errors="replace",
            )

        if isinstance(candidate, str):
            return candidate

    return None


def _get_attribute(
    tag: Tag,
    name: str,
) -> str | None:
    """Retrieve an HTML attribute without losing its value."""

    value = tag.get(name)

    if value is None:
        return None

    if isinstance(value, list):

        return " ".join(
            str(item)
            for item in value
        )

    return str(value)


def _get_all_attributes(
    tag: Tag,
) -> dict[str, Any]:
    """Preserve all parsed attributes of an HTML element."""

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


def _text_content(tag: Tag) -> str:
    """Extract text without automatically collapsing its raw spacing."""

    return tag.get_text(
        separator="",
        strip=False,
    )


def _safe_int(value: Any) -> int | None:
    """Convert a value to an integer when possible."""

    try:

        if value is None:
            return None

        return int(value)

    except (TypeError, ValueError, OverflowError):

        return None


def _safe_float(value: Any) -> float | None:
    """Convert a value to a float when possible."""

    try:

        if value is None:
            return None

        return float(value)

    except (TypeError, ValueError, OverflowError):

        return None


# ============================================================
# TITLE WIDTH ESTIMATION
# ============================================================

def estimate_title_pixel_width(
    title: str | None,
) -> float | None:
    """
    Estimate title width using character-class weights.

    This is a rough text-based estimate.

    It is NOT:
    - A browser measurement.
    - A Google SERP measurement.
    - A font-specific measurement.

    The estimate is explicitly labelled so downstream
    reporting does not mistake it for a measured value.
    """

    if title is None:
        return None

    total = 0.0

    for character in title:

        if character.isspace():

            total += WHITESPACE_WEIGHT

        elif character in NARROW_CHARACTERS:

            total += NARROW_WEIGHT

        elif character in WIDE_CHARACTERS:

            total += WIDE_WEIGHT

        elif unicodedata.east_asian_width(character) in {
            "W",
            "F",
        }:

            total += 1.0

        else:

            total += DEFAULT_WEIGHT

    return round(total * 16, 2)


# ============================================================
# DOM LOCATION
# ============================================================

def get_dom_path(tag: Tag) -> str:
    """
    Produce a lightweight CSS-like DOM path.

    This is an extraction locator, not a guaranteed unique
    browser selector.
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

                name = f"{name}:nth-of-type({index})"

        parts.append(name)

        if name == "html":
            break

        current = parent

    return " > ".join(
        reversed(parts)
    )


# ============================================================
# DATA MODELS
# ============================================================

@dataclass(slots=True)
class TitleOccurrence:
    """One title element occurrence."""

    occurrence: int

    raw_text: str

    normalized_text: str

    text_length: int

    empty: bool

    whitespace_only: bool

    estimated_pixel_width: float

    width_estimation_method: str

    source: str

    dom_path: str

    attributes: dict[str, Any] = field(
        default_factory=dict
    )

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(slots=True)
class MetaOccurrence:
    """One meta element occurrence."""

    occurrence: int

    source: str

    name: str | None

    property: str | None

    http_equiv: str | None

    charset: str | None

    content: str | None

    normalized_content: str | None

    category: str

    property_type: str

    empty: bool

    whitespace_only: bool

    has_content_attribute: bool

    dom_path: str

    attributes: dict[str, Any] = field(
        default_factory=dict
    )

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(slots=True)
class SocialMetadataOccurrence:
    """One Open Graph or Twitter property occurrence."""

    occurrence: int

    source: str

    platform: str

    property_name: str

    raw_property_name: str

    content: str | None

    normalized_content: str | None

    empty: bool

    whitespace_only: bool

    property_group: str

    dom_path: str

    attributes: dict[str, Any] = field(
        default_factory=dict
    )

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(slots=True)
class MetadataDiagnostic:
    """A metadata extraction diagnostic."""

    category: str

    message: str

    source: str

    field_name: str | None = None

    occurrence: int | None = None

    severity: str = "info"

    details: dict[str, Any] = field(
        default_factory=dict
    )

    timestamp: str = field(
        default_factory=utc_now
    )

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(slots=True)
class MetadataGroup:
    """
    Group repeated metadata declarations.

    Every original occurrence remains available in the
    primary occurrence datasets.
    """

    key: str

    occurrences: list[int]

    values: list[str | None]

    distinct_values: list[str | None]

    occurrence_count: int

    distinct_value_count: int

    duplicate: bool

    conflicting: bool

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(slots=True)
class MetadataHTMLResult:
    """Metadata extracted from one HTML representation."""

    source: str

    html_available: bool

    html_bytes: int = 0

    title_occurrences: list[TitleOccurrence] = field(
        default_factory=list
    )

    meta_occurrences: list[MetaOccurrence] = field(
        default_factory=list
    )

    open_graph_occurrences: list[
        SocialMetadataOccurrence
    ] = field(default_factory=list)

    twitter_occurrences: list[
        SocialMetadataOccurrence
    ] = field(default_factory=list)

    metadata_groups: list[MetadataGroup] = field(
        default_factory=list
    )

    description_values: list[str | None] = field(
        default_factory=list
    )

    keyword_values: list[str | None] = field(
        default_factory=list
    )

    robots_values: list[str | None] = field(
        default_factory=list
    )

    author_values: list[str | None] = field(
        default_factory=list
    )

    generator_values: list[str | None] = field(
        default_factory=list
    )

    publisher_values: list[str | None] = field(
        default_factory=list
    )

    diagnostics: list[MetadataDiagnostic] = field(
        default_factory=list
    )

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(slots=True)
class MetadataSummary:
    """
    Convenience metadata fields.

    These fields never replace the occurrence datasets.
    """

    title: str | None = None

    title_length: int | None = None

    title_occurrence_count: int = 0

    title_is_missing: bool = True

    meta_description: str | None = None

    meta_description_length: int | None = None

    meta_description_occurrence_count: int = 0

    meta_keywords: str | None = None

    meta_robots: str | None = None

    open_graph_count: int = 0

    twitter_count: int = 0

    has_open_graph: bool = False

    has_twitter_metadata: bool = False

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(slots=True)
class MetadataPageData:
    """
    Complete metadata extraction result for a page.

    Source and rendered metadata remain separate.
    """

    page_url: str

    extracted_at: str

    source: MetadataHTMLResult

    rendered: MetadataHTMLResult | None = None

    summary: MetadataSummary = field(
        default_factory=MetadataSummary
    )

    source_rendered_differences: dict[str, Any] = field(
        default_factory=dict
    )

    diagnostics: list[MetadataDiagnostic] = field(
        default_factory=list
    )

    extraction_status: str = "complete"

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


# ============================================================
# METADATA CLASSIFICATION
# ============================================================

def classify_meta_element(
    *,
    name: str | None,
    property_name: str | None,
    http_equiv: str | None,
    charset: str | None,
) -> tuple[str, str]:
    """
    Classify a meta element.

    Returns:
        category, property_type
    """

    if charset is not None:

        return "charset", "charset"

    normalized_property = (
        property_name or ""
    ).strip().lower()

    normalized_name = (
        name or ""
    ).strip().lower()

    normalized_http_equiv = (
        http_equiv or ""
    ).strip().lower()

    key = (
        normalized_property
        or normalized_name
        or normalized_http_equiv
    )

    if key.startswith(OPEN_GRAPH_PREFIX):

        return "open_graph", "property"

    if key.startswith(TWITTER_PREFIX):

        return "twitter", "name"

    if key in DESCRIPTION_NAMES:

        return "description", "name"

    if key in KEYWORD_NAMES:

        return "keywords", "name"

    if key in ROBOTS_NAMES:

        return "robots", "name"

    if key in KNOWN_META_CATEGORIES:

        return KNOWN_META_CATEGORIES[key], "name"

    if normalized_http_equiv:

        return "http_equiv", "http-equiv"

    if normalized_property:

        return "other_property", "property"

    if normalized_name:

        return "other_name", "name"

    return "unnamed", "unknown"


def classify_social_property(
    property_name: str,
) -> str:
    """Classify an Open Graph or Twitter property."""

    key = property_name.lower()

    if key in SOCIAL_IMAGE_PROPERTIES:

        return "image"

    if key in SOCIAL_URL_PROPERTIES:

        return "url"

    if key in SOCIAL_TITLE_PROPERTIES:

        return "title"

    if key in SOCIAL_DESCRIPTION_PROPERTIES:

        return "description"

    if key in SOCIAL_TYPE_PROPERTIES:

        return "type_or_card"

    if key in SOCIAL_SITE_PROPERTIES:

        return "site_or_creator"

    if key in SOCIAL_LOCALE_PROPERTIES:

        return "locale"

    if key.endswith(":width"):

        return "image_width"

    if key.endswith(":height"):

        return "image_height"

    if key.endswith(":alt"):

        return "image_alt"

    if key.endswith(":type"):

        return "media_type"

    if key.endswith(":secure_url"):

        return "secure_url"

    if key.startswith("og:video"):

        return "video"

    if key.startswith("og:audio"):

        return "audio"

    return "other"


# ============================================================
# TITLE EXTRACTION
# ============================================================

def extract_titles(
    soup: BeautifulSoup,
    *,
    source: str,
) -> list[TitleOccurrence]:
    """Extract every title element in document order."""

    output = []

    for index, tag in enumerate(
        soup.find_all("title"),
        start=1,
    ):

        raw_text = _text_content(tag)

        normalized = normalize_metadata_value(
            raw_text
        ) or ""

        whitespace_only = (
            bool(raw_text)
            and not raw_text.strip()
        )

        empty = (
            not raw_text
            or whitespace_only
        )

        output.append(
            TitleOccurrence(
                occurrence=index,
                raw_text=raw_text,
                normalized_text=normalized,
                text_length=len(normalized),
                empty=empty,
                whitespace_only=whitespace_only,
                estimated_pixel_width=(
                    estimate_title_pixel_width(
                        normalized
                    ) or 0.0
                ),
                width_estimation_method=(
                    "heuristic_character_weight_estimate"
                ),
                source=source,
                dom_path=get_dom_path(tag),
                attributes=_get_all_attributes(tag),
            )
        )

    return output


# ============================================================
# META EXTRACTION
# ============================================================

def extract_meta_elements(
    soup: BeautifulSoup,
    *,
    source: str,
) -> list[MetaOccurrence]:
    """
    Extract every meta element.

    No filtering is performed based on whether the element
    is known or useful to SEO.

    This preserves custom and unknown metadata.
    """

    output = []

    for index, tag in enumerate(
        soup.find_all("meta"),
        start=1,
    ):

        name = _get_attribute(
            tag,
            "name",
        )

        property_name = _get_attribute(
            tag,
            "property",
        )

        http_equiv = _get_attribute(
            tag,
            "http-equiv",
        )

        charset = _get_attribute(
            tag,
            "charset",
        )

        content_present = (
            "content" in tag.attrs
        )

        content = _get_attribute(
            tag,
            "content",
        )

        normalized = normalize_metadata_value(
            content
        )

        category, property_type = classify_meta_element(
            name=name,
            property_name=property_name,
            http_equiv=http_equiv,
            charset=charset,
        )

        whitespace_only = (
            content is not None
            and bool(content)
            and not content.strip()
        )

        empty = (
            not content_present
            or content is None
            or whitespace_only
            or content == ""
        )

        output.append(
            MetaOccurrence(
                occurrence=index,
                source=source,
                name=name,
                property=property_name,
                http_equiv=http_equiv,
                charset=charset,
                content=content,
                normalized_content=normalized,
                category=category,
                property_type=property_type,
                empty=empty,
                whitespace_only=whitespace_only,
                has_content_attribute=content_present,
                dom_path=get_dom_path(tag),
                attributes=_get_all_attributes(tag),
            )
        )

    return output


# ============================================================
# SOCIAL METADATA EXTRACTION
# ============================================================

def extract_social_metadata(
    meta_occurrences: list[MetaOccurrence],
    *,
    source: str,
) -> tuple[
    list[SocialMetadataOccurrence],
    list[SocialMetadataOccurrence],
]:
    """
    Extract Open Graph and Twitter metadata.

    Both property-based and name-based declarations
    are recognized.

    All occurrences are preserved.
    """

    open_graph = []

    twitter = []

    og_index = 0

    twitter_index = 0

    for item in meta_occurrences:

        key = (
            item.property
            or item.name
            or ""
        ).strip().lower()

        if key.startswith(OPEN_GRAPH_PREFIX):

            og_index += 1

            open_graph.append(
                SocialMetadataOccurrence(
                    occurrence=og_index,
                    source=source,
                    platform="open_graph",
                    property_name=key,
                    raw_property_name=(
                        item.property
                        or item.name
                        or ""
                    ),
                    content=item.content,
                    normalized_content=(
                        item.normalized_content
                    ),
                    empty=item.empty,
                    whitespace_only=item.whitespace_only,
                    property_group=classify_social_property(
                        key
                    ),
                    dom_path=item.dom_path,
                    attributes=dict(item.attributes),
                )
            )

        elif key.startswith(TWITTER_PREFIX):

            twitter_index += 1

            twitter.append(
                SocialMetadataOccurrence(
                    occurrence=twitter_index,
                    source=source,
                    platform="twitter",
                    property_name=key,
                    raw_property_name=(
                        item.name
                        or item.property
                        or ""
                    ),
                    content=item.content,
                    normalized_content=(
                        item.normalized_content
                    ),
                    empty=item.empty,
                    whitespace_only=item.whitespace_only,
                    property_group=classify_social_property(
                        key
                    ),
                    dom_path=item.dom_path,
                    attributes=dict(item.attributes),
                )
            )

    return open_graph, twitter


# ============================================================
# REPEAT AND CONFLICT GROUPING
# ============================================================

def _build_groups(
    occurrences: Iterable[MetaOccurrence],
) -> list[MetadataGroup]:
    """Group repeated meta declarations by their semantic key."""

    grouped: dict[str, list[MetaOccurrence]] = defaultdict(
        list
    )

    for item in occurrences:

        key = (
            item.property
            or item.name
            or item.http_equiv
            or item.charset
            or "unnamed"
        ).strip().lower()

        grouped[key].append(item)

    output = []

    for key, items in grouped.items():

        values = [
            item.content
            for item in items
        ]

        distinct_values = list(
            dict.fromkeys(values)
        )

        output.append(
            MetadataGroup(
                key=key,
                occurrences=[
                    item.occurrence
                    for item in items
                ],
                values=values,
                distinct_values=distinct_values,
                occurrence_count=len(items),
                distinct_value_count=len(
                    distinct_values
                ),
                duplicate=len(items) > 1,
                conflicting=len(distinct_values) > 1,
            )
        )

    return output


def _build_social_groups(
    occurrences: Iterable[SocialMetadataOccurrence],
) -> list[MetadataGroup]:
    """Group repeated social properties."""

    grouped: dict[str, list[
        SocialMetadataOccurrence
    ]] = defaultdict(list)

    for item in occurrences:

        grouped[item.property_name].append(item)

    output = []

    for key, items in grouped.items():

        values = [
            item.content
            for item in items
        ]

        distinct_values = list(
            dict.fromkeys(values)
        )

        output.append(
            MetadataGroup(
                key=key,
                occurrences=[
                    item.occurrence
                    for item in items
                ],
                values=values,
                distinct_values=distinct_values,
                occurrence_count=len(items),
                distinct_value_count=len(
                    distinct_values
                ),
                duplicate=len(items) > 1,
                conflicting=len(distinct_values) > 1,
            )
        )

    return output


# ============================================================
# SUMMARY FIELD EXTRACTION
# ============================================================

def _first_nonempty(
    values: Iterable[str | None],
) -> str | None:
    """Return the first non-empty normalized value."""

    for value in values:

        normalized = normalize_metadata_value(
            value
        )

        if normalized:

            return normalized

    return None


def build_metadata_summary(
    result: MetadataHTMLResult,
) -> MetadataSummary:
    """
    Build convenience columns from observed occurrences.

    All original occurrences remain preserved.
    """

    title = _first_nonempty(
        item.raw_text
        for item in result.title_occurrences
    )

    descriptions = [
        item.content
        for item in result.meta_occurrences
        if item.name
        and item.name.strip().lower() in DESCRIPTION_NAMES
    ]

    keywords = [
        item.content
        for item in result.meta_occurrences
        if item.name
        and item.name.strip().lower() in KEYWORD_NAMES
    ]

    robots = [
        item.content
        for item in result.meta_occurrences
        if item.name
        and item.name.strip().lower() in ROBOTS_NAMES
    ]

    authors = [
        item.content
        for item in result.meta_occurrences
        if item.name
        and item.name.strip().lower() == "author"
    ]

    generators = [
        item.content
        for item in result.meta_occurrences
        if item.name
        and item.name.strip().lower() == "generator"
    ]

    publishers = [
        item.content
        for item in result.meta_occurrences
        if item.name
        and item.name.strip().lower() == "publisher"
    ]

    description = _first_nonempty(
        descriptions
    )

    keyword = _first_nonempty(
        keywords
    )

    robot = _first_nonempty(
        robots
    )

    return MetadataSummary(
        title=title,
        title_length=(
            len(title)
            if title is not None
            else None
        ),
        title_occurrence_count=len(
            result.title_occurrences
        ),
        title_is_missing=(
            title is None
        ),
        meta_description=description,
        meta_description_length=(
            len(description)
            if description is not None
            else None
        ),
        meta_description_occurrence_count=len(
            descriptions
        ),
        meta_keywords=keyword,
        meta_robots=robot,
        open_graph_count=len(
            result.open_graph_occurrences
        ),
        twitter_count=len(
            result.twitter_occurrences
        ),
        has_open_graph=bool(
            result.open_graph_occurrences
        ),
        has_twitter_metadata=bool(
            result.twitter_occurrences
        ),
    )


# ============================================================
# DIAGNOSTICS
# ============================================================

def _diagnostic(
    category: str,
    message: str,
    source: str,
    *,
    field_name: str | None = None,
    occurrence: int | None = None,
    severity: str = "info",
    details: dict[str, Any] | None = None,
) -> MetadataDiagnostic:

    return MetadataDiagnostic(
        category=category,
        message=message,
        source=source,
        field_name=field_name,
        occurrence=occurrence,
        severity=severity,
        details=details or {},
    )


def generate_metadata_diagnostics(
    result: MetadataHTMLResult,
) -> list[MetadataDiagnostic]:
    """Generate extraction-level metadata diagnostics."""

    diagnostics = []

    if not result.html_available:

        diagnostics.append(
            _diagnostic(
                "html_unavailable",
                "HTML was unavailable for metadata extraction.",
                result.source,
                severity="warning",
            )
        )

        return diagnostics

    # --------------------------------------------------------
    # Titles
    # --------------------------------------------------------

    if not result.title_occurrences:

        diagnostics.append(
            _diagnostic(
                "missing_title",
                "No HTML title element was found.",
                result.source,
                field_name="title",
                severity="warning",
            )
        )

    for item in result.title_occurrences:

        if item.empty:

            diagnostics.append(
                _diagnostic(
                    "empty_title",
                    "A title element contains no meaningful text.",
                    result.source,
                    field_name="title",
                    occurrence=item.occurrence,
                    severity="warning",
                    details={
                        "raw_text": item.raw_text,
                        "dom_path": item.dom_path,
                    },
                )
            )

    if len(result.title_occurrences) > 1:

        diagnostics.append(
            _diagnostic(
                "multiple_title_elements",
                "Multiple title elements were found.",
                result.source,
                field_name="title",
                severity="warning",
                details={
                    "count": len(result.title_occurrences),
                },
            )
        )

    nonempty_titles = [
        item.normalized_text
        for item in result.title_occurrences
        if item.normalized_text
    ]

    if len(set(nonempty_titles)) > 1:

        diagnostics.append(
            _diagnostic(
                "conflicting_title_elements",
                "Multiple title elements contain different values.",
                result.source,
                field_name="title",
                severity="warning",
                details={
                    "values": nonempty_titles,
                },
            )
        )

    # --------------------------------------------------------
    # Description
    # --------------------------------------------------------

    if not result.description_values:

        diagnostics.append(
            _diagnostic(
                "missing_meta_description",
                "No meta description declaration was found.",
                result.source,
                field_name="description",
                severity="info",
            )
        )

    for index, value in enumerate(
        result.description_values,
        start=1,
    ):

        if value is None or not value.strip():

            diagnostics.append(
                _diagnostic(
                    "empty_meta_description",
                    "A meta description is empty.",
                    result.source,
                    field_name="description",
                    occurrence=index,
                    severity="warning",
                )
            )

    if len(result.description_values) > 1:

        diagnostics.append(
            _diagnostic(
                "multiple_meta_descriptions",
                "Multiple meta descriptions were found.",
                result.source,
                field_name="description",
                severity="warning",
                details={
                    "count": len(result.description_values),
                },
            )
        )

    distinct_descriptions = list(
        dict.fromkeys(
            result.description_values
        )
    )

    if len(distinct_descriptions) > 1:

        diagnostics.append(
            _diagnostic(
                "conflicting_meta_descriptions",
                "Meta description declarations contain different values.",
                result.source,
                field_name="description",
                severity="warning",
                details={
                    "values": distinct_descriptions,
                },
            )
        )

    # --------------------------------------------------------
    # Generic meta elements
    # --------------------------------------------------------

    for item in result.meta_occurrences:

        if item.category == "unnamed":

            diagnostics.append(
                _diagnostic(
                    "unnamed_meta_element",
                    "A meta element has no name, property, charset or http-equiv.",
                    result.source,
                    field_name="meta",
                    occurrence=item.occurrence,
                )
            )

        if item.empty and item.category not in {
            "unnamed",
            "charset",
        }:

            diagnostics.append(
                _diagnostic(
                    "empty_meta_content",
                    "A meta element has empty or missing content.",
                    result.source,
                    field_name=item.category,
                    occurrence=item.occurrence,
                    details={
                        "name": item.name,
                        "property": item.property,
                        "http_equiv": item.http_equiv,
                    },
                )
            )

    # --------------------------------------------------------
    # Duplicate metadata
    # --------------------------------------------------------

    for group in result.metadata_groups:

        if group.duplicate:

            diagnostics.append(
                _diagnostic(
                    "duplicate_meta_declaration",
                    "A metadata key occurs more than once.",
                    result.source,
                    field_name=group.key,
                    details={
                        "count": group.occurrence_count,
                        "values": group.values,
                        "conflicting": group.conflicting,
                    },
                )
            )

    # --------------------------------------------------------
    # Open Graph
    # --------------------------------------------------------

    for property_name in SOCIAL_REQUIRED_OG:

        matches = [
            item
            for item in result.open_graph_occurrences
            if item.property_name == property_name
        ]

        if not matches:

            diagnostics.append(
                _diagnostic(
                    "missing_open_graph_property",
                    "A recommended Open Graph property is missing.",
                    result.source,
                    field_name=property_name,
                )
            )

    for item in result.open_graph_occurrences:

        if item.empty:

            diagnostics.append(
                _diagnostic(
                    "empty_open_graph_property",
                    "An Open Graph property has empty content.",
                    result.source,
                    field_name=item.property_name,
                    occurrence=item.occurrence,
                    severity="warning",
                )
            )

    # --------------------------------------------------------
    # Twitter
    # --------------------------------------------------------

    for property_name in SOCIAL_REQUIRED_TWITTER:

        matches = [
            item
            for item in result.twitter_occurrences
            if item.property_name == property_name
        ]

        if not matches:

            diagnostics.append(
                _diagnostic(
                    "missing_twitter_card_property",
                    "The Twitter Card type declaration is missing.",
                    result.source,
                    field_name=property_name,
                )
            )

    for item in result.twitter_occurrences:

        if item.empty:

            diagnostics.append(
                _diagnostic(
                    "empty_twitter_property",
                    "A Twitter metadata property has empty content.",
                    result.source,
                    field_name=item.property_name,
                    occurrence=item.occurrence,
                    severity="warning",
                )
            )

    # --------------------------------------------------------
    # Duplicate social metadata
    # --------------------------------------------------------

    for platform, occurrences in (
        (
            "open_graph",
            result.open_graph_occurrences,
        ),
        (
            "twitter",
            result.twitter_occurrences,
        ),
    ):

        groups = _build_social_groups(
            occurrences
        )

        for group in groups:

            if group.duplicate:

                diagnostics.append(
                    _diagnostic(
                        f"duplicate_{platform}_property",
                        f"A {platform} property occurs more than once.",
                        result.source,
                        field_name=group.key,
                        details={
                            "count": group.occurrence_count,
                            "values": group.values,
                            "conflicting": group.conflicting,
                        },
                    )
                )

    return diagnostics


# ============================================================
# HTML EXTRACTION PIPELINE
# ============================================================

def extract_html_metadata(
    html: str | bytes | None,
    *,
    source: str = "source_html",
    parser: str = DEFAULT_PARSER,
) -> MetadataHTMLResult:
    """
    Extract all metadata from one HTML document.

    Parameters:
        html:
            HTML string or bytes.

        source:
            source_html or rendered_html.

        parser:
            BeautifulSoup parser.

    Returns:
        MetadataHTMLResult.
    """

    html_value = _extract_html(html)

    if html_value is None:

        return MetadataHTMLResult(
            source=source,
            html_available=False,
            diagnostics=[
                _diagnostic(
                    "html_unavailable",
                    "No HTML content was supplied.",
                    source,
                    severity="warning",
                )
            ],
        )

    result = MetadataHTMLResult(
        source=source,
        html_available=True,
        html_bytes=len(
            html_value.encode(
                "utf-8",
                errors="replace",
            )
        ),
    )

    # --------------------------------------------------------
    # Parse HTML
    # --------------------------------------------------------

    try:

        soup = BeautifulSoup(
            html_value,
            parser,
        )

    except Exception as exc:

        result.html_available = False

        result.diagnostics.append(
            _diagnostic(
                "html_parse_error",
                str(exc),
                source,
                severity="error",
            )
        )

        return result

    # --------------------------------------------------------
    # Title elements
    # --------------------------------------------------------

    result.title_occurrences = extract_titles(
        soup,
        source=source,
    )

    # --------------------------------------------------------
    # All meta elements
    # --------------------------------------------------------

    result.meta_occurrences = extract_meta_elements(
        soup,
        source=source,
    )

    # --------------------------------------------------------
    # Open Graph and Twitter
    # --------------------------------------------------------

    (
        result.open_graph_occurrences,
        result.twitter_occurrences,
    ) = extract_social_metadata(
        result.meta_occurrences,
        source=source,
    )

    # --------------------------------------------------------
    # Convenience metadata values
    # --------------------------------------------------------

    for item in result.meta_occurrences:

        if item.category == "description":

            result.description_values.append(
                item.content
            )

        elif item.category == "keywords":

            result.keyword_values.append(
                item.content
            )

        elif item.category == "robots":

            result.robots_values.append(
                item.content
            )

        elif item.category == "author":

            result.author_values.append(
                item.content
            )

        elif item.category == "generator":

            result.generator_values.append(
                item.content
            )

        elif item.category == "publisher":

            result.publisher_values.append(
                item.content
            )

    # --------------------------------------------------------
    # Duplicate groups
    # --------------------------------------------------------

    result.metadata_groups = (
        _build_groups(
            result.meta_occurrences
        )
    )

    # --------------------------------------------------------
    # Diagnostics
    # --------------------------------------------------------

    result.diagnostics.extend(
        generate_metadata_diagnostics(
            result
        )
    )

    return result


# ============================================================
# SOURCE / RENDERED COMPARISON
# ============================================================

def _compare_values(
    source_values: list[Any],
    rendered_values: list[Any],
) -> dict[str, Any]:
    """Compare source and rendered metadata occurrences."""

    source_normalized = [
        str(value).strip()
        if value is not None
        else None
        for value in source_values
    ]

    rendered_normalized = [
        str(value).strip()
        if value is not None
        else None
        for value in rendered_values
    ]

    return {
        "source_values": source_values,
        "rendered_values": rendered_values,
        "source_count": len(source_values),
        "rendered_count": len(rendered_values),
        "changed": (
            source_normalized != rendered_normalized
        ),
        "added_in_rendered": [
            value
            for value in rendered_normalized
            if value not in source_normalized
        ],
        "missing_from_rendered": [
            value
            for value in source_normalized
            if value not in rendered_normalized
        ],
    }


def compare_metadata(
    source: MetadataHTMLResult,
    rendered: MetadataHTMLResult,
) -> dict[str, Any]:
    """
    Compare original source and rendered metadata.

    The comparison preserves occurrence counts and ordering.
    """

    source_titles = [
        item.raw_text
        for item in source.title_occurrences
    ]

    rendered_titles = [
        item.raw_text
        for item in rendered.title_occurrences
    ]

    source_descriptions = [
        item.content
        for item in source.meta_occurrences
        if item.category == "description"
    ]

    rendered_descriptions = [
        item.content
        for item in rendered.meta_occurrences
        if item.category == "description"
    ]

    source_og = [
        {
            "property": item.property_name,
            "content": item.content,
        }
        for item in source.open_graph_occurrences
    ]

    rendered_og = [
        {
            "property": item.property_name,
            "content": item.content,
        }
        for item in rendered.open_graph_occurrences
    ]

    source_twitter = [
        {
            "property": item.property_name,
            "content": item.content,
        }
        for item in source.twitter_occurrences
    ]

    rendered_twitter = [
        {
            "property": item.property_name,
            "content": item.content,
        }
        for item in rendered.twitter_occurrences
    ]

    source_all_meta = [
        {
            "name": item.name,
            "property": item.property,
            "http_equiv": item.http_equiv,
            "charset": item.charset,
            "content": item.content,
        }
        for item in source.meta_occurrences
    ]

    rendered_all_meta = [
        {
            "name": item.name,
            "property": item.property,
            "http_equiv": item.http_equiv,
            "charset": item.charset,
            "content": item.content,
        }
        for item in rendered.meta_occurrences
    ]

    return {
        "html_available": {
            "source": source.html_available,
            "rendered": rendered.html_available,
        },
        "titles": _compare_values(
            source_titles,
            rendered_titles,
        ),
        "descriptions": _compare_values(
            source_descriptions,
            rendered_descriptions,
        ),
        "all_meta": _compare_values(
            source_all_meta,
            rendered_all_meta,
        ),
        "open_graph": _compare_values(
            source_og,
            rendered_og,
        ),
        "twitter": _compare_values(
            source_twitter,
            rendered_twitter,
        ),
    }


# ============================================================
# MAIN EXTRACTOR
# ============================================================

class MetadataExtractor:
    """
    Extract page metadata from source and rendered HTML.

    Supported input:

        html:
            Original HTML string or bytes.

        response:
            F023 FetchResult or compatible object.

        rendered:
            F025 RenderResult or compatible object.

        rendered_html:
            Direct rendered HTML.

    The response and rendered objects are optional.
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
        page_url: str | None = None,
        html: str | bytes | None = None,
        response: Any = None,
        rendered: Any = None,
        rendered_html: str | bytes | None = None,
    ) -> MetadataPageData:
        """
        Extract complete page metadata.

        Source and rendered observations remain separate.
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

            page_url = _string(
                _get_value(
                    response,
                    "final_url",
                    "url",
                    "requested_url",
                )
            )

        source_result = extract_html_metadata(
            source_html,
            source="source_html",
            parser=self.parser,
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

            rendered_result = extract_html_metadata(
                rendered_source,
                source="rendered_html",
                parser=self.parser,
            )

            differences = compare_metadata(
                source_result,
                rendered_result,
            )

        # ----------------------------------------------------
        # Summary
        # ----------------------------------------------------

        summary = build_metadata_summary(
            source_result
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

        if rendered_result is not None:

            if differences.get("titles", {}).get("changed"):

                diagnostics.append(
                    _diagnostic(
                        "rendered_title_difference",
                        "Title declarations differ between source and rendered HTML.",
                        "combined",
                        field_name="title",
                    )
                )

            if differences.get(
                "descriptions",
                {},
            ).get("changed"):

                diagnostics.append(
                    _diagnostic(
                        "rendered_description_difference",
                        "Description declarations differ between source and rendered HTML.",
                        "combined",
                        field_name="description",
                    )
                )

            if differences.get(
                "open_graph",
                {},
            ).get("changed"):

                diagnostics.append(
                    _diagnostic(
                        "rendered_open_graph_difference",
                        "Open Graph declarations differ between source and rendered HTML.",
                        "combined",
                        field_name="open_graph",
                    )
                )

            if differences.get(
                "twitter",
                {},
            ).get("changed"):

                diagnostics.append(
                    _diagnostic(
                        "rendered_twitter_difference",
                        "Twitter declarations differ between source and rendered HTML.",
                        "combined",
                        field_name="twitter",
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

        return MetadataPageData(
            page_url=page_url or "",
            extracted_at=extracted_at,
            source=source_result,
            rendered=rendered_result,
            summary=summary,
            source_rendered_differences=differences,
            diagnostics=diagnostics,
            extraction_status=extraction_status,
        )


# ============================================================
# PUBLIC CONVENIENCE FUNCTIONS
# ============================================================

def extract_metadata(
    *,
    page_url: str | None = None,
    html: str | bytes | None = None,
    response: Any = None,
    rendered: Any = None,
    rendered_html: str | bytes | None = None,
    parser: str = DEFAULT_PARSER,
) -> MetadataPageData:
    """
    Extract complete metadata for a page.

    Example:

        result = extract_metadata(
            page_url="https://example.com/",
            response=fetch_result,
            rendered=render_result,
        )

        print(result.summary.title)

        for item in result.source.title_occurrences:
            print(item.raw_text)

        for item in result.source.open_graph_occurrences:
            print(item.property_name, item.content)

        for item in result.source.twitter_occurrences:
            print(item.property_name, item.content)
    """

    extractor = MetadataExtractor(
        parser=parser,
    )

    return extractor.extract(
        page_url=page_url,
        html=html,
        response=response,
        rendered=rendered,
        rendered_html=rendered_html,
    )


def extract_metadata_from_html(
    html: str | bytes,
    *,
    source: str = "source_html",
    parser: str = DEFAULT_PARSER,
) -> MetadataHTMLResult:
    """Extract metadata from one HTML representation."""

    return extract_html_metadata(
        html,
        source=source,
        parser=parser,
    )


# ============================================================
# PUBLIC EXPORTS
# ============================================================

__all__ = [
    "TitleOccurrence",
    "MetaOccurrence",
    "SocialMetadataOccurrence",
    "MetadataDiagnostic",
    "MetadataGroup",
    "MetadataHTMLResult",
    "MetadataSummary",
    "MetadataPageData",
    "MetadataExtractor",
    "extract_titles",
    "extract_meta_elements",
    "extract_social_metadata",
    "extract_html_metadata",
    "extract_metadata",
    "extract_metadata_from_html",
    "build_metadata_summary",
    "generate_metadata_diagnostics",
    "compare_metadata",
    "classify_meta_element",
    "classify_social_property",
    "estimate_title_pixel_width",
    "normalize_metadata_value",
    "get_dom_path",
    "utc_now",
]
