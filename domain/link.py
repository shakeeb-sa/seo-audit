
"""
SEO Auditor - Canonical Link Domain Models.

Defines canonical link occurrences and directed relationships
between website pages.

Responsibilities:
- Preserve every individual link occurrence.
- Distinguish link occurrences from unique destinations.
- Record source and destination page information.
- Preserve raw, resolved and normalized URLs.
- Record anchor text and HTML attributes.
- Identify internal, external and unknown link scope.
- Preserve nofollow, sponsored and UGC attributes.
- Record image links and image alt information.
- Preserve DOM placement and source/rendered HTML origin.
- Record destination HTTP observations when available.
- Group duplicate link occurrences.
- Preserve link extraction diagnostics and summaries.

The models are designed to accommodate the existing
extraction/links.py output without discarding its observations.
"""

from __future__ import annotations

from enum import Enum
from typing import Any

from pydantic import AwareDatetime, Field

from domain.common import (
    AuditId,
    DomainModel,
    LinkId,
    PageId,
    new_id,
    utc_now,
)


# ============================================================
# LINK CLASSIFICATION
# ============================================================

class LinkSource(str, Enum):
    """HTML representation from which a link was extracted."""

    SOURCE_HTML = "source_html"
    RENDERED_HTML = "rendered_html"
    UNKNOWN = "unknown"


class LinkScope(str, Enum):
    """Relationship of a link destination to the audited website."""

    INTERNAL = "internal"
    EXTERNAL = "external"
    UNKNOWN = "unknown"


class DestinationStatusState(str, Enum):
    """Availability state of a destination HTTP observation."""

    KNOWN = "known"
    UNKNOWN = "unknown"
    NOT_CHECKED = "not_checked"
    CHECK_FAILED = "check_failed"
    NOT_APPLICABLE = "not_applicable"


# ============================================================
# INDIVIDUAL LINK OCCURRENCE
# ============================================================

class LinkOccurrenceRecord(DomainModel):
    """
    Represents one individual link occurrence on a source page.

    Multiple occurrences pointing to the same URL remain separate
    records because their anchor text, placement, attributes and
    other SEO properties may differ.

    Legacy identifiers and source page IDs can be retained during
    migration from extraction/links.py.
    """

    # --------------------------------------------------------
    # Identity
    # --------------------------------------------------------

    link_id: LinkId = Field(
        default_factory=new_id
    )

    audit_id: AuditId | None = None

    occurrence: int = Field(
        default=1,
        ge=1,
    )

    legacy_link_id: str | None = None

    # --------------------------------------------------------
    # Source page
    # --------------------------------------------------------

    source_page_id: PageId | str | None = None

    source_page_url: str | None = None

    # --------------------------------------------------------
    # Destination
    # --------------------------------------------------------

    raw_href: str | None = None

    resolved_url: str | None = None

    normalized_url: str | None = None

    destination_page_id: PageId | str | None = None

    destination_status: int | None = Field(
        default=None,
        ge=100,
        le=599,
    )

    destination_final_url: str | None = None

    destination_redirect_count: int | None = Field(
        default=None,
        ge=0,
    )

    destination_status_state: DestinationStatusState = (
        DestinationStatusState.UNKNOWN
    )

    # --------------------------------------------------------
    # Link classification
    # --------------------------------------------------------

    source: LinkSource = LinkSource.UNKNOWN

    link_type: str = "unknown"

    scope: LinkScope = LinkScope.UNKNOWN

    is_internal: bool | None = None

    is_external: bool | None = None

    # --------------------------------------------------------
    # DOM location
    # --------------------------------------------------------

    dom_path: str = ""

    element_type: str = "a"

    placement: str = "unknown"

    placement_detail: str = ""

    hidden: bool = False

    # --------------------------------------------------------
    # Anchor text
    # --------------------------------------------------------

    raw_anchor_text: str = ""

    anchor_text: str = ""

    anchor_text_length: int = Field(
        default=0,
        ge=0,
    )

    anchor_word_count: int = Field(
        default=0,
        ge=0,
    )

    empty_anchor_text: bool = False

    missing_href: bool = False

    aria_label: str | None = None

    title: str | None = None

    # --------------------------------------------------------
    # Link attributes
    # --------------------------------------------------------

    target: str | None = None

    rel_tokens: list[str] = Field(
        default_factory=list
    )

    follow: bool = True

    nofollow: bool = False

    sponsored: bool = False

    ugc: bool = False

    attributes: dict[str, Any] = Field(
        default_factory=dict
    )

    hreflang: str | None = None

    type_attribute: str | None = None

    download: str | bool | None = None

    referrerpolicy: str | None = None

    ping: str | None = None

    # --------------------------------------------------------
    # Image link information
    # --------------------------------------------------------

    image_anchor: bool = False

    image_count: int = Field(
        default=0,
        ge=0,
    )

    image_alt_values: list[str] = Field(
        default_factory=list
    )

    image_alt_text: str = ""

    image_alt_missing_count: int = Field(
        default=0,
        ge=0,
    )

    # --------------------------------------------------------
    # URL characteristics
    # --------------------------------------------------------

    scheme: str | None = None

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

    # --------------------------------------------------------
    # Duplicate link information
    # --------------------------------------------------------

    duplicate: bool = False

    duplicate_group_id: str | None = None

    duplicate_of_occurrences: list[int] = Field(
        default_factory=list
    )

    text_hash: str = ""

    # --------------------------------------------------------
    # Extraction metadata
    # --------------------------------------------------------

    extracted_at: AwareDatetime = Field(
        default_factory=utc_now
    )


# ============================================================
# DIRECTED PAGE-TO-PAGE RELATIONSHIP
# ============================================================

class LinkRelationship(DomainModel):
    """
    Represents a directed relationship between two pages.

    A relationship describes a source page linking to a destination.
    It can aggregate multiple individual link occurrences.

    The relationship is separate from the individual occurrence
    records so the internal link graph can be built without
    losing individual anchor and DOM evidence.
    """

    relationship_id: str = Field(
        default_factory=lambda: str(new_id())
    )

    audit_id: AuditId | None = None

    source_page_id: PageId | str | None = None

    source_url: str = Field(
        min_length=1
    )

    destination_page_id: PageId | str | None = None

    destination_url: str = Field(
        min_length=1
    )

    normalized_destination_url: str | None = None

    scope: LinkScope = LinkScope.UNKNOWN

    occurrence_count: int = Field(
        default=1,
        ge=1,
    )

    link_ids: list[LinkId] = Field(
        default_factory=list
    )

    anchor_texts: list[str] = Field(
        default_factory=list
    )

    rel_tokens: list[str] = Field(
        default_factory=list
    )

    first_observed_at: AwareDatetime = Field(
        default_factory=utc_now
    )

    last_observed_at: AwareDatetime = Field(
        default_factory=utc_now
    )


# ============================================================
# DUPLICATE LINK GROUP
# ============================================================

class LinkDuplicateGroup(DomainModel):
    """
    Groups repeated link occurrences pointing to the same destination.

    The group does not replace the original occurrence records.
    """

    group_id: str = Field(
        min_length=1
    )

    normalized_destination: str = Field(
        min_length=1
    )

    occurrences: list[int] = Field(
        default_factory=list
    )

    count: int = Field(
        default=0,
        ge=0,
    )

    anchor_text_values: list[str] = Field(
        default_factory=list
    )

    element_types: list[str] = Field(
        default_factory=list
    )

    placements: list[str] = Field(
        default_factory=list
    )


# ============================================================
# LINK EXTRACTION DIAGNOSTIC
# ============================================================

class LinkDiagnosticRecord(DomainModel):
    """Describes an issue or observation during link extraction."""

    category: str = Field(
        min_length=1
    )

    message: str = Field(
        min_length=1
    )

    source: str = "unknown"

    severity: str = "info"

    occurrence: int | None = Field(
        default=None,
        ge=1,
    )

    link_id: str | None = None

    details: dict[str, Any] = Field(
        default_factory=dict
    )

    timestamp: AwareDatetime = Field(
        default_factory=utc_now
    )


# ============================================================
# CANONICAL LINK EXTRACTION RESULT
# ============================================================

class LinkExtractionRecord(DomainModel):
    """
    Complete link extraction record for one website page.

    Source HTML and rendered HTML observations remain separate.

    Summary counters describe extracted link observations;
    they are not SEO issue counts.
    """

    audit_id: AuditId | None = None

    page_id: PageId | str | None = None

    page_url: str = Field(
        min_length=1
    )

    extracted_at: AwareDatetime = Field(
        default_factory=utc_now
    )

    # Individual occurrences
    source_links: list[LinkOccurrenceRecord] = Field(
        default_factory=list
    )

    rendered_links: list[LinkOccurrenceRecord] = Field(
        default_factory=list
    )

    # Page-to-page relationships
    relationships: list[LinkRelationship] = Field(
        default_factory=list
    )

    # Duplicate groups
    source_duplicate_groups: list[LinkDuplicateGroup] = Field(
        default_factory=list
    )

    rendered_duplicate_groups: list[LinkDuplicateGroup] = Field(
        default_factory=list
    )

    # Extraction diagnostics
    diagnostics: list[LinkDiagnosticRecord] = Field(
        default_factory=list
    )

    # Source versus rendered comparison
    source_html_available: bool = False

    rendered_html_available: bool = False

    source_rendered_differences: dict[str, Any] = Field(
        default_factory=dict
    )

    # Extraction status
    extraction_status: str = "not_checked"

    # --------------------------------------------------------
    # Summary counters
    # --------------------------------------------------------

    source_total_occurrences: int = Field(
        default=0,
        ge=0,
    )

    rendered_total_occurrences: int = Field(
        default=0,
        ge=0,
    )

    unique_destinations: int = Field(
        default=0,
        ge=0,
    )

    internal_links: int = Field(
        default=0,
        ge=0,
    )

    external_links: int = Field(
        default=0,
        ge=0,
    )

    missing_href_links: int = Field(
        default=0,
        ge=0,
    )

    empty_anchor_links: int = Field(
        default=0,
        ge=0,
    )

    image_links: int = Field(
        default=0,
        ge=0,
    )

    duplicate_link_occurrences: int = Field(
        default=0,
        ge=0,
    )

    # Original extraction summaries are preserved.
    source_summary: dict[str, Any] = Field(
        default_factory=dict
    )

    rendered_summary: dict[str, Any] = Field(
        default_factory=dict
    )
