
"""
SEO Auditor - Heading Extraction

File: extraction/headings.py
Module: F028

Responsibilities:
- Extract every H1-H6 element in document order.
- Preserve raw and normalized heading text.
- Preserve empty and whitespace-only headings.
- Record global and per-level occurrence numbers.
- Record heading length and DOM location.
- Identify duplicate headings without removing them.
- Identify multiple H1 elements.
- Identify skipped heading hierarchy levels.
- Preserve heading attributes.
- Distinguish source HTML and rendered DOM.
- Compare source and rendered heading occurrences.
- Generate extraction diagnostics.

Integration:
- F026 extraction/technical.py
- F027 extraction/metadata.py
- F028 extraction/headings.py
- F029 extraction/content.py
- F038 extraction/page_data.py

Important:
This module extracts heading observations only.
It does not generate SEO scores or recommendations.

Python: 3.11+
HTML parser: BeautifulSoup
External dependency: beautifulsoup4
"""

from __future__ import annotations

import hashlib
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

HEADING_LEVELS = (
    "h1",
    "h2",
    "h3",
    "h4",
    "h5",
    "h6",
)

VALID_SOURCES = frozenset({
    "source_html",
    "rendered_html",
})

# These elements are not headings themselves, but are
# excluded when identifying visible text content inside
# a heading. The original heading structure is retained.
NON_TEXT_ELEMENTS = frozenset({
    "script",
    "style",
    "template",
    "noscript",
})

# Used for hierarchy analysis.
# A jump from H2 to H4 skips H3.
MAX_HIERARCHY_JUMP = 1


# ============================================================
# GENERAL HELPERS
# ============================================================

def utc_now() -> str:
    """Return the current UTC timestamp."""

    return datetime.now(timezone.utc).isoformat()


def _string(value: Any) -> str | None:
    """Safely convert supported values to strings."""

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
    """Read a value from a dictionary or compatible object."""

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
    """
    Accept HTML strings, bytes and compatible fetch/render results.

    Supported object attributes include:
    - html
    - rendered_html
    - body_text
    - text
    - body
    - content
    """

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


def normalize_heading_text(
    value: str | None,
) -> str:
    """
    Normalize heading text without changing the raw observation.

    Normalization:
    - Unicode NFC normalization.
    - Collapse repeated whitespace.
    - Trim leading and trailing whitespace.

    Original text is always stored separately.
    """

    if value is None:
        return ""

    value = unicodedata.normalize(
        "NFC",
        value,
    )

    return " ".join(
        value.split()
    ).strip()


def normalize_duplicate_key(
    value: str | None,
) -> str:
    """
    Create a case-insensitive comparison key.

    This is used for duplicate detection only.

    Original heading capitalization and text remain unchanged.
    """

    normalized = normalize_heading_text(
        value
    )

    return normalized.casefold()


def _safe_attributes(
    tag: Tag,
) -> dict[str, Any]:
    """Preserve the parsed HTML attributes of a heading."""

    attributes = {}

    for key, value in tag.attrs.items():

        if isinstance(value, list):

            attributes[str(key)] = [
                str(item)
                for item in value
            ]

        elif value is None:

            attributes[str(key)] = None

        else:

            attributes[str(key)] = str(value)

    return attributes


def _safe_int(value: Any) -> int | None:
    """Convert a value to an integer where possible."""

    try:

        if value is None:
            return None

        return int(value)

    except (TypeError, ValueError, OverflowError):

        return None


def _sha256(value: str) -> str:
    """Return a stable SHA-256 hash of UTF-8 text."""

    return hashlib.sha256(
        value.encode(
            "utf-8",
            errors="replace",
        )
    ).hexdigest()


# ============================================================
# HEADING TEXT EXTRACTION
# ============================================================

def extract_heading_text(
    tag: Tag,
) -> str:
    """
    Extract heading text from a heading element.

    Handles nested markup such as:

        <h1>
            Best <strong>Running Shoes</strong>
        </h1>

    Produces:

        Best Running Shoes

    Script, style, template and noscript text is excluded
    from the heading's descriptive text.

    The original heading HTML is not modified.
    """

    parts = []

    for element in tag.descendants:

        if isinstance(element, Tag):

            if element.name in NON_TEXT_ELEMENTS:
                continue

            continue

        if isinstance(element, str):

            parent = element.parent

            excluded = False

            while isinstance(parent, Tag):

                if parent.name in NON_TEXT_ELEMENTS:

                    excluded = True
                    break

                if parent is tag:
                    break

                parent = parent.parent

            if not excluded:

                parts.append(str(element))

    return "".join(parts)


# ============================================================
# DOM LOCATION
# ============================================================

def get_dom_path(tag: Tag) -> str:
    """
    Generate a CSS-like DOM path.

    Example:

        html > body > main > h1

    When same-type siblings exist, an nth-of-type index
    is included.

    The path is an extraction locator, not a guaranteed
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

        current = current.parent

    return " > ".join(
        reversed(parts)
    )


# ============================================================
# DATA MODELS
# ============================================================

@dataclass(slots=True)
class HeadingOccurrence:
    """
    One individual H1-H6 heading occurrence.

    Every heading receives a global occurrence number
    and a separate per-level occurrence number.
    """

    occurrence: int

    level: int

    tag_name: str

    level_occurrence: int

    raw_text: str

    normalized_text: str

    text_length: int

    empty: bool

    whitespace_only: bool

    duplicate: bool

    duplicate_group_id: str | None

    duplicate_of_occurrences: list[int]

    source: str

    dom_path: str

    attributes: dict[str, Any] = field(
        default_factory=dict
    )

    text_hash: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(slots=True)
class HeadingDuplicateGroup:
    """
    A group of repeated heading text values.

    No heading occurrence is removed.
    """

    group_id: str

    normalized_text: str

    original_values: list[str]

    occurrences: list[int]

    levels: list[int]

    count: int

    cross_level: bool

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(slots=True)
class HeadingHierarchyEvent:
    """
    One heading hierarchy observation.

    Types:
    - skipped_level
    - multiple_h1
    - starts_below_h1
    """

    event_type: str

    message: str

    occurrence: int | None

    previous_level: int | None

    current_level: int | None

    skipped_levels: list[int] = field(
        default_factory=list
    )

    severity: str = "warning"

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(slots=True)
class HeadingDiagnostic:
    """A heading extraction diagnostic."""

    category: str

    message: str

    source: str

    severity: str = "info"

    occurrence: int | None = None

    field_name: str | None = None

    details: dict[str, Any] = field(
        default_factory=dict
    )

    timestamp: str = field(
        default_factory=utc_now
    )

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(slots=True)
class HeadingHTMLResult:
    """Heading extraction result for one HTML representation."""

    source: str

    html_available: bool

    html_bytes: int = 0

    headings: list[HeadingOccurrence] = field(
        default_factory=list
    )

    duplicate_groups: list[
        HeadingDuplicateGroup
    ] = field(default_factory=list)

    hierarchy_events: list[
        HeadingHierarchyEvent
    ] = field(default_factory=list)

    diagnostics: list[
        HeadingDiagnostic
    ] = field(default_factory=list)

    heading_counts: dict[str, int] = field(
        default_factory=dict
    )

    total_headings: int = 0

    total_empty_headings: int = 0

    total_duplicate_headings: int = 0

    total_unique_heading_texts: int = 0

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(slots=True)
class HeadingSummary:
    """Convenience heading fields for page-level records."""

    h1_count: int = 0

    h2_count: int = 0

    h3_count: int = 0

    h4_count: int = 0

    h5_count: int = 0

    h6_count: int = 0

    total_headings: int = 0

    empty_headings: int = 0

    duplicate_headings: int = 0

    unique_heading_texts: int = 0

    multiple_h1: bool = False

    has_h1: bool = False

    skipped_hierarchy_levels: int = 0

    first_h1_text: str | None = None

    all_h1_texts: list[str] = field(
        default_factory=list
    )

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(slots=True)
class HeadingPageData:
    """
    Complete heading extraction result for a page.

    Source and rendered observations remain separate.
    """

    page_url: str

    extracted_at: str

    source: HeadingHTMLResult

    rendered: HeadingHTMLResult | None = None

    summary: HeadingSummary = field(
        default_factory=HeadingSummary
    )

    source_rendered_differences: dict[
        str,
        Any
    ] = field(default_factory=dict)

    diagnostics: list[
        HeadingDiagnostic
    ] = field(default_factory=list)

    extraction_status: str = "complete"

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


# ============================================================
# HEADING COUNTING
# ============================================================

def build_heading_counts(
    headings: Iterable[HeadingOccurrence],
) -> dict[str, int]:
    """Count all H1-H6 occurrences."""

    counts = {
        tag.upper(): 0
        for tag in HEADING_LEVELS
    }

    for heading in headings:

        key = heading.tag_name.upper()

        if key in counts:

            counts[key] += 1

    return counts


# ============================================================
# DUPLICATE DETECTION
# ============================================================

def detect_duplicate_headings(
    headings: list[HeadingOccurrence],
) -> list[HeadingDuplicateGroup]:
    """
    Detect duplicate normalized heading text.

    Matching is:
    - Unicode normalized.
    - Whitespace normalized.
    - Case insensitive.

    Empty headings are excluded from duplicate matching.

    Every original heading remains in the output.
    """

    grouped: dict[
        str,
        list[HeadingOccurrence],
    ] = defaultdict(list)

    for heading in headings:

        key = normalize_duplicate_key(
            heading.raw_text
        )

        if not key:
            continue

        grouped[key].append(
            heading
        )

    groups = []

    for key, occurrences in grouped.items():

        if len(occurrences) < 2:
            continue

        group_id = (
            "heading_"
            + _sha256(key)[:16]
        )

        occurrence_numbers = [
            item.occurrence
            for item in occurrences
        ]

        levels = sorted({
            item.level
            for item in occurrences
        })

        groups.append(
            HeadingDuplicateGroup(
                group_id=group_id,
                normalized_text=key,
                original_values=[
                    item.raw_text
                    for item in occurrences
                ],
                occurrences=occurrence_numbers,
                levels=levels,
                count=len(occurrences),
                cross_level=len(levels) > 1,
            )
        )

        # Annotate all occurrences.
        for heading in occurrences:

            heading.duplicate = True

            heading.duplicate_group_id = group_id

            heading.duplicate_of_occurrences = [
                number
                for number in occurrence_numbers
                if number != heading.occurrence
            ]

    return groups


# ============================================================
# HEADING HIERARCHY
# ============================================================

def analyze_heading_hierarchy(
    headings: list[HeadingOccurrence],
) -> list[HeadingHierarchyEvent]:
    """
    Inspect heading levels in document order.

    Detects:
    - Multiple H1 headings.
    - A page beginning with H2-H6.
    - Skipped heading hierarchy levels.

    Example:

        H1 -> H2 -> H4

    This identifies H3 as skipped.

    Headings are never reordered or removed.
    """

    events = []

    h1_headings = [
        heading
        for heading in headings
        if heading.level == 1
    ]

    if len(h1_headings) > 1:

        events.append(
            HeadingHierarchyEvent(
                event_type="multiple_h1",
                message=(
                    "Multiple H1 elements were found."
                ),
                occurrence=None,
                previous_level=None,
                current_level=1,
                severity="warning",
            )
        )

    if headings and headings[0].level > 1:

        first = headings[0]

        events.append(
            HeadingHierarchyEvent(
                event_type="starts_below_h1",
                message=(
                    "The first heading starts below H1."
                ),
                occurrence=first.occurrence,
                previous_level=None,
                current_level=first.level,
                skipped_levels=list(
                    range(1, first.level)
                ),
                severity="warning",
            )
        )

    previous_level = None

    for heading in headings:

        current_level = heading.level

        if previous_level is not None:

            difference = (
                current_level - previous_level
            )

            if difference > MAX_HIERARCHY_JUMP:

                skipped = list(
                    range(
                        previous_level + 1,
                        current_level,
                    )
                )

                events.append(
                    HeadingHierarchyEvent(
                        event_type="skipped_level",
                        message=(
                            f"Heading hierarchy skips "
                            f"{', '.join('H' + str(level) for level in skipped)}."
                        ),
                        occurrence=heading.occurrence,
                        previous_level=previous_level,
                        current_level=current_level,
                        skipped_levels=skipped,
                        severity="warning",
                    )
                )

        previous_level = current_level

    return events


# ============================================================
# HEADING EXTRACTION
# ============================================================

def extract_headings(
    soup: BeautifulSoup,
    *,
    source: str = "source_html",
) -> list[HeadingOccurrence]:
    """
    Extract all H1-H6 elements in document order.

    The implementation deliberately uses a combined search
    for all six heading levels.

    It does not extract H1-H6 separately and concatenate
    the results, because that would destroy document order.
    """

    headings = []

    level_occurrences = {
        tag: 0
        for tag in HEADING_LEVELS
    }

    elements = soup.find_all(
        HEADING_LEVELS
    )

    for global_index, tag in enumerate(
        elements,
        start=1,
    ):

        tag_name = tag.name.lower()

        level = int(
            tag_name[1]
        )

        level_occurrences[tag_name] += 1

        raw_text = extract_heading_text(
            tag
        )

        normalized = normalize_heading_text(
            raw_text
        )

        whitespace_only = (
            bool(raw_text)
            and not raw_text.strip()
        )

        empty = (
            not raw_text
            or whitespace_only
            or not normalized
        )

        headings.append(
            HeadingOccurrence(
                occurrence=global_index,
                level=level,
                tag_name=tag_name,
                level_occurrence=(
                    level_occurrences[tag_name]
                ),
                raw_text=raw_text,
                normalized_text=normalized,
                text_length=len(normalized),
                empty=empty,
                whitespace_only=whitespace_only,
                duplicate=False,
                duplicate_group_id=None,
                duplicate_of_occurrences=[],
                source=source,
                dom_path=get_dom_path(tag),
                attributes=_safe_attributes(tag),
                text_hash=_sha256(normalized),
            )
        )

    return headings


# ============================================================
# DIAGNOSTICS
# ============================================================

def generate_heading_diagnostics(
    result: HeadingHTMLResult,
) -> list[HeadingDiagnostic]:
    """Generate extraction diagnostics from heading observations."""

    diagnostics = []

    if not result.html_available:

        diagnostics.append(
            HeadingDiagnostic(
                category="html_unavailable",
                message=(
                    "HTML was unavailable for heading extraction."
                ),
                source=result.source,
                severity="warning",
            )
        )

        return diagnostics

    # --------------------------------------------------------
    # Missing headings
    # --------------------------------------------------------

    if result.total_headings == 0:

        diagnostics.append(
            HeadingDiagnostic(
                category="no_headings",
                message=(
                    "No H1-H6 elements were found in the document."
                ),
                source=result.source,
                severity="warning",
            )
        )

    # --------------------------------------------------------
    # Empty headings
    # --------------------------------------------------------

    for heading in result.headings:

        if heading.empty:

            diagnostics.append(
                HeadingDiagnostic(
                    category="empty_heading",
                    message=(
                        f"{heading.tag_name.upper()} contains no meaningful text."
                    ),
                    source=result.source,
                    severity="warning",
                    occurrence=heading.occurrence,
                    field_name=heading.tag_name,
                    details={
                        "raw_text": heading.raw_text,
                        "dom_path": heading.dom_path,
                        "attributes": heading.attributes,
                    },
                )
            )

    # --------------------------------------------------------
    # Duplicate headings
    # --------------------------------------------------------

    for group in result.duplicate_groups:

        diagnostics.append(
            HeadingDiagnostic(
                category="duplicate_heading",
                message=(
                    "Repeated heading text was found."
                ),
                source=result.source,
                severity="info",
                field_name="heading_text",
                details={
                    "group_id": group.group_id,
                    "normalized_text": group.normalized_text,
                    "occurrences": group.occurrences,
                    "levels": group.levels,
                    "count": group.count,
                    "cross_level": group.cross_level,
                },
            )
        )

    # --------------------------------------------------------
    # Multiple H1
    # --------------------------------------------------------

    for event in result.hierarchy_events:

        diagnostics.append(
            HeadingDiagnostic(
                category=event.event_type,
                message=event.message,
                source=result.source,
                severity=event.severity,
                occurrence=event.occurrence,
                field_name="heading_hierarchy",
                details={
                    "previous_level": event.previous_level,
                    "current_level": event.current_level,
                    "skipped_levels": event.skipped_levels,
                },
            )
        )

    return diagnostics


# ============================================================
# SINGLE HTML EXTRACTION PIPELINE
# ============================================================

def extract_html_headings(
    html: str | bytes | None,
    *,
    source: str = "source_html",
    parser: str = DEFAULT_PARSER,
) -> HeadingHTMLResult:
    """
    Extract every heading from one HTML representation.

    Parameters:
        html:
            HTML string or bytes.

        source:
            source_html or rendered_html.

        parser:
            BeautifulSoup parser.

    Returns:
        HeadingHTMLResult.
    """

    if source not in VALID_SOURCES:

        raise ValueError(
            "source must be 'source_html' or 'rendered_html'."
        )

    html_value = _extract_html(
        html
    )

    if html_value is None:

        result = HeadingHTMLResult(
            source=source,
            html_available=False,
            heading_counts=build_heading_counts([]),
        )

        result.diagnostics = (
            generate_heading_diagnostics(
                result
            )
        )

        return result

    result = HeadingHTMLResult(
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
    # Parse document
    # --------------------------------------------------------

    try:

        soup = BeautifulSoup(
            html_value,
            parser,
        )

    except Exception as exc:

        result.html_available = False

        result.diagnostics.append(
            HeadingDiagnostic(
                category="html_parse_error",
                message=str(exc),
                source=source,
                severity="error",
            )
        )

        return result

    # --------------------------------------------------------
    # Extract headings
    # --------------------------------------------------------

    result.headings = extract_headings(
        soup,
        source=source,
    )

    result.total_headings = len(
        result.headings
    )

    result.total_empty_headings = sum(
        1
        for heading in result.headings
        if heading.empty
    )

    # --------------------------------------------------------
    # Count headings
    # --------------------------------------------------------

    result.heading_counts = build_heading_counts(
        result.headings
    )

    # --------------------------------------------------------
    # Duplicate detection
    # --------------------------------------------------------

    result.duplicate_groups = (
        detect_duplicate_headings(
            result.headings
        )
    )

    result.total_duplicate_headings = sum(
        group.count
        for group in result.duplicate_groups
    )

    result.total_unique_heading_texts = len({
        normalize_duplicate_key(
            heading.raw_text
        )
        for heading in result.headings
        if not heading.empty
    })

    # --------------------------------------------------------
    # Hierarchy analysis
    # --------------------------------------------------------

    result.hierarchy_events = (
        analyze_heading_hierarchy(
            result.headings
        )
    )

    # --------------------------------------------------------
    # Diagnostics
    # --------------------------------------------------------

    result.diagnostics = (
        generate_heading_diagnostics(
            result
        )
    )

    return result


# ============================================================
# SOURCE / RENDERED COMPARISON
# ============================================================

def _heading_comparison_record(
    heading: HeadingOccurrence,
) -> dict[str, Any]:
    """Create a stable comparison record."""

    return {
        "tag_name": heading.tag_name,
        "level": heading.level,
        "raw_text": heading.raw_text,
        "normalized_text": heading.normalized_text,
        "empty": heading.empty,
        "dom_path": heading.dom_path,
        "attributes": heading.attributes,
    }


def compare_heading_values(
    source_values: list[Any],
    rendered_values: list[Any],
) -> dict[str, Any]:
    """
    Compare source and rendered heading sequences.

    Occurrence order is retained.

    A reordered heading sequence is considered changed.
    """

    return {
        "source_values": source_values,
        "rendered_values": rendered_values,
        "source_count": len(source_values),
        "rendered_count": len(rendered_values),
        "changed": source_values != rendered_values,
    }


def compare_headings(
    source: HeadingHTMLResult,
    rendered: HeadingHTMLResult,
) -> dict[str, Any]:
    """
    Compare source HTML and rendered DOM heading observations.

    Reports:
    - Added headings.
    - Missing headings.
    - Changed order.
    - Different heading levels.
    - Different heading text.
    - Different heading counts.
    """

    source_records = [
        _heading_comparison_record(item)
        for item in source.headings
    ]

    rendered_records = [
        _heading_comparison_record(item)
        for item in rendered.headings
    ]

    source_sequence = [
        (
            item.tag_name,
            item.normalized_text,
        )
        for item in source.headings
    ]

    rendered_sequence = [
        (
            item.tag_name,
            item.normalized_text,
        )
        for item in rendered.headings
    ]

    source_counter = defaultdict(int)

    rendered_counter = defaultdict(int)

    for item in source_sequence:
        source_counter[item] += 1

    for item in rendered_sequence:
        rendered_counter[item] += 1

    added = []

    missing = []

    all_keys = list(
        dict.fromkeys(
            source_sequence + rendered_sequence
        )
    )

    for key in all_keys:

        source_count = source_counter[key]

        rendered_count = rendered_counter[key]

        if rendered_count > source_count:

            added.extend(
                [
                    {
                        "tag_name": key[0],
                        "normalized_text": key[1],
                    }
                ]
                * (
                    rendered_count - source_count
                )
            )

        elif source_count > rendered_count:

            missing.extend(
                [
                    {
                        "tag_name": key[0],
                        "normalized_text": key[1],
                    }
                ]
                * (
                    source_count - rendered_count
                )
            )

    return {
        "source_html_available": source.html_available,
        "rendered_html_available": rendered.html_available,
        "source_count": len(source.headings),
        "rendered_count": len(rendered.headings),
        "sequence_changed": (
            source_sequence != rendered_sequence
        ),
        "headings_changed": (
            source_records != rendered_records
        ),
        "source_headings": source_records,
        "rendered_headings": rendered_records,
        "added_in_rendered": added,
        "missing_from_rendered": missing,
        "source_heading_counts": dict(
            source.heading_counts
        ),
        "rendered_heading_counts": dict(
            rendered.heading_counts
        ),
    }


# ============================================================
# SUMMARY
# ============================================================

def build_heading_summary(
    result: HeadingHTMLResult,
) -> HeadingSummary:
    """
    Build convenience fields for the Pages dataset.

    The complete heading occurrence dataset remains separate.
    """

    counts = result.heading_counts

    h1_headings = [
        heading
        for heading in result.headings
        if heading.level == 1
    ]

    first_h1 = next(
        (
            heading.normalized_text
            for heading in h1_headings
            if heading.normalized_text
        ),
        None,
    )

    skipped_count = sum(
        len(event.skipped_levels)
        for event in result.hierarchy_events
        if event.event_type == "skipped_level"
    )

    return HeadingSummary(
        h1_count=counts.get("H1", 0),
        h2_count=counts.get("H2", 0),
        h3_count=counts.get("H3", 0),
        h4_count=counts.get("H4", 0),
        h5_count=counts.get("H5", 0),
        h6_count=counts.get("H6", 0),
        total_headings=result.total_headings,
        empty_headings=result.total_empty_headings,
        duplicate_headings=result.total_duplicate_headings,
        unique_heading_texts=result.total_unique_heading_texts,
        multiple_h1=counts.get("H1", 0) > 1,
        has_h1=counts.get("H1", 0) > 0,
        skipped_hierarchy_levels=skipped_count,
        first_h1_text=first_h1,
        all_h1_texts=[
            heading.normalized_text
            for heading in h1_headings
        ],
    )


# ============================================================
# MAIN EXTRACTOR
# ============================================================

class HeadingExtractor:
    """
    Extract page headings from source and rendered HTML.

    Supported input:

        html:
            Original HTML string or bytes.

        response:
            F023 FetchResult or compatible object.

        rendered:
            F025 RenderResult or compatible object.

        rendered_html:
            Direct rendered HTML.

    Source and rendered headings remain independent.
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
    ) -> HeadingPageData:
        """
        Extract complete page heading information.

        Source and rendered HTML are never merged.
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

        source_result = extract_html_headings(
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

            rendered_result = extract_html_headings(
                rendered_source,
                source="rendered_html",
                parser=self.parser,
            )

            differences = compare_headings(
                source_result,
                rendered_result,
            )

        # ----------------------------------------------------
        # Summary
        # ----------------------------------------------------

        summary = build_heading_summary(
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

            if differences.get("sequence_changed"):

                diagnostics.append(
                    HeadingDiagnostic(
                        category="rendered_heading_sequence_difference",
                        message=(
                            "Heading text, levels or document order differ between source and rendered HTML."
                        ),
                        source="combined",
                        severity="info",
                        field_name="headings",
                        details={
                            "source_count": len(
                                source_result.headings
                            ),
                            "rendered_count": len(
                                rendered_result.headings
                            ),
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

        return HeadingPageData(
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

def extract_page_headings(
    *,
    page_url: str | None = None,
    html: str | bytes | None = None,
    response: Any = None,
    rendered: Any = None,
    rendered_html: str | bytes | None = None,
    parser: str = DEFAULT_PARSER,
) -> HeadingPageData:
    """
    Extract all page headings.

    Example:

        result = extract_page_headings(
            page_url="https://example.com/",
            html=html,
        )

        print(result.summary.h1_count)

        for heading in result.source.headings:
            print(
                heading.tag_name,
                heading.normalized_text,
                heading.occurrence,
            )

        for duplicate in result.source.duplicate_groups:
            print(duplicate.normalized_text)

        for event in result.source.hierarchy_events:
            print(event.message)
    """

    extractor = HeadingExtractor(
        parser=parser,
    )

    return extractor.extract(
        page_url=page_url,
        html=html,
        response=response,
        rendered=rendered,
        rendered_html=rendered_html,
    )


def extract_headings_from_html(
    html: str | bytes,
    *,
    source: str = "source_html",
    parser: str = DEFAULT_PARSER,
) -> HeadingHTMLResult:
    """Extract headings from one HTML representation."""

    return extract_html_headings(
        html,
        source=source,
        parser=parser,
    )


# ============================================================
# PUBLIC EXPORTS
# ============================================================

__all__ = [
    "HEADING_LEVELS",
    "HeadingOccurrence",
    "HeadingDuplicateGroup",
    "HeadingHierarchyEvent",
    "HeadingDiagnostic",
    "HeadingHTMLResult",
    "HeadingSummary",
    "HeadingPageData",
    "HeadingExtractor",
    "extract_heading_text",
    "extract_headings",
    "extract_html_headings",
    "extract_page_headings",
    "extract_headings_from_html",
    "normalize_heading_text",
    "normalize_duplicate_key",
    "get_dom_path",
    "build_heading_counts",
    "build_heading_summary",
    "detect_duplicate_headings",
    "analyze_heading_hierarchy",
    "generate_heading_diagnostics",
    "compare_headings",
    "compare_heading_values",
    "utc_now",
]
