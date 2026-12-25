
"""
SEO Auditor - Canonical Page Domain Model.

Defines the standard representation of a crawled website page.

Responsibilities:
- Unique page and audit identification.
- Requested, normalized and final URLs.
- Crawl depth and discovery provenance.
- Page type classification with confidence and evidence.
- HTTP response observations.
- Fetch and extraction states.
- Canonical URL and indexability information.
- Raw HTML, rendered HTML, screenshot and content references.
- Preservation of existing extraction results and metadata.

This model provides the shared page contract for crawling,
extraction, analysis, SQLite storage, the local API,
the React dashboard and reporting.
"""

from __future__ import annotations

from enum import Enum
from typing import Any, Mapping
from uuid import NAMESPACE_URL, uuid5

from pydantic import AwareDatetime, Field, field_validator, model_validator

from domain.common import (
    AuditId,
    DomainModel,
    ExtractionState,
    PageId,
    SourceProvenance,
    SourceType,
    new_id,
    utc_now,
)


# ============================================================
# PAGE TYPE CLASSIFICATION
# ============================================================

class PageType(str, Enum):
    """Recognised website page types."""

    HOMEPAGE = "homepage"
    CATEGORY = "category"
    PRODUCT = "product"
    PRODUCT_LISTING = "product_listing"
    ARTICLE = "article"
    BLOG = "blog"
    LANDING_PAGE = "landing_page"
    SERVICE = "service"
    SEARCH_RESULTS = "search_results"
    PAGINATION = "pagination"
    DOCUMENT = "document"
    UTILITY = "utility"
    OTHER = "other"
    UNKNOWN = "unknown"


class PageTypeEvidence(DomainModel):
    """Evidence supporting an assigned page type."""

    source_type: SourceType = SourceType.UNKNOWN

    signal: str = Field(
        min_length=1,
        description="Classification signal, such as URL pattern or schema type.",
    )

    observed_value: str | None = None

    explanation: str | None = None

    source_url: str | None = None

    confidence: float | None = Field(
        default=None,
        ge=0.0,
        le=1.0,
    )


# ============================================================
# HTTP RESPONSE INFORMATION
# ============================================================

class PageHTTPResponse(DomainModel):
    """
    HTTP response observations associated with a page.

    A missing status code means no usable HTTP response was recorded.
    It must not be interpreted as an HTTP error status.
    """

    status_code: int | None = Field(
        default=None,
        ge=100,
        le=599,
    )

    status_reason: str | None = None

    content_type: str | None = None

    content_encoding: str | None = None

    response_bytes: int | None = Field(
        default=None,
        ge=0,
    )

    content_length_header: str | None = None

    headers: dict[str, str] = Field(
        default_factory=dict
    )

    ttfb_ms: float | None = Field(
        default=None,
        ge=0,
    )

    total_time_ms: float | None = Field(
        default=None,
        ge=0,
    )

    redirect_count: int = Field(
        default=0,
        ge=0,
    )

    redirect_chain: list[str] = Field(
        default_factory=list
    )

    fetch_method: str | None = None

    rendered: bool = False

    source_html_available: bool = False

    rendered_dom_available: bool = False


# ============================================================
# SNAPSHOT AND EVIDENCE REFERENCES
# ============================================================

class PageSnapshotReference(DomainModel):
    """
    Reference to an externally stored page artifact.

    Large HTML, screenshots and extracted content should remain
    outside SQLite. This model stores their metadata and location.
    """

    relative_path: str = Field(
        min_length=1
    )

    sha256: str | None = None

    size_bytes: int | None = Field(
        default=None,
        ge=0,
    )

    media_type: str | None = None

    captured_at: AwareDatetime = Field(
        default_factory=utc_now
    )


class PageSnapshotReferences(DomainModel):
    """References to the available page evidence files."""

    raw_html: PageSnapshotReference | None = None

    rendered_html: PageSnapshotReference | None = None

    screenshot: PageSnapshotReference | None = None

    extracted_content: PageSnapshotReference | None = None


# ============================================================
# CANONICAL PAGE RECORD
# ============================================================

class PageRecord(DomainModel):
    """
    Canonical record representing one crawled website page.

    Page records are scoped to an individual audit.

    The model preserves the original extraction payload so that
    integration with the existing extraction coordinator does
    not require discarding previously collected information.
    """

    # --------------------------------------------------------
    # Identity
    # --------------------------------------------------------

    page_id: PageId = Field(
        default_factory=new_id
    )

    audit_id: AuditId

    # --------------------------------------------------------
    # URL identity
    # --------------------------------------------------------

    requested_url: str = Field(
        min_length=1
    )

    normalized_url: str | None = None

    final_url: str | None = None

    # --------------------------------------------------------
    # Crawl discovery
    # --------------------------------------------------------

    depth: int = Field(
        default=0,
        ge=0,
    )

    discovery_sources: list[str] = Field(
        default_factory=list
    )

    discovery_evidence: list[SourceProvenance] = Field(
        default_factory=list
    )

    discovered_at: AwareDatetime | None = None

    crawled_at: AwareDatetime | None = None

    # --------------------------------------------------------
    # Page type classification
    # --------------------------------------------------------

    page_type: PageType = PageType.UNKNOWN

    page_type_confidence: float | None = Field(
        default=None,
        ge=0.0,
        le=1.0,
    )

    page_type_evidence: list[PageTypeEvidence] = Field(
        default_factory=list
    )

    # --------------------------------------------------------
    # HTTP response and fetching
    # --------------------------------------------------------

    fetch_state: ExtractionState = ExtractionState.NOT_CHECKED

    http_response: PageHTTPResponse = Field(
        default_factory=PageHTTPResponse
    )

    # --------------------------------------------------------
    # Canonical URL information
    # --------------------------------------------------------

    canonical_url: str | None = None

    canonical_state: ExtractionState = ExtractionState.NOT_CHECKED

    # --------------------------------------------------------
    # Indexability information
    # --------------------------------------------------------

    is_indexable: bool | None = None

    indexability_state: ExtractionState = ExtractionState.NOT_CHECKED

    indexability_reasons: list[str] = Field(
        default_factory=list
    )

    # --------------------------------------------------------
    # Extraction state
    # --------------------------------------------------------

    extraction_state: ExtractionState = ExtractionState.NOT_CHECKED

    extraction_states: dict[str, ExtractionState] = Field(
        default_factory=dict
    )

    extraction_results: dict[str, Any] = Field(
        default_factory=dict
    )

    extractor_statuses: list[dict[str, Any]] = Field(
        default_factory=list
    )

    # --------------------------------------------------------
    # Evidence references
    # --------------------------------------------------------

    snapshots: PageSnapshotReferences = Field(
        default_factory=PageSnapshotReferences
    )

    # --------------------------------------------------------
    # Additional information
    # --------------------------------------------------------

    metadata: dict[str, Any] = Field(
        default_factory=dict
    )

    diagnostics: list[dict[str, Any]] = Field(
        default_factory=list
    )

    # --------------------------------------------------------
    # Stable page identity
    # --------------------------------------------------------

    @model_validator(mode="before")
    @classmethod
    def generate_stable_page_id(cls, values: Any) -> Any:
        """
        Generate a deterministic UUID when an audit ID and URL
        are available and no page ID was supplied.

        The same normalized URL within the same audit receives
        the same UUID. Different audits receive different UUIDs.
        """

        if not isinstance(values, Mapping):
            return values

        values = dict(values)

        if values.get("page_id"):
            return values

        audit_id = values.get("audit_id")

        normalized_url = (
            values.get("normalized_url")
            or values.get("requested_url")
        )

        if audit_id and normalized_url:
            identity = (
                f"seo-auditor:page:{audit_id}:{normalized_url}"
            )

            values["page_id"] = uuid5(
                NAMESPACE_URL,
                identity,
            )

        return values

    # --------------------------------------------------------
    # URL normalization
    # --------------------------------------------------------

    @field_validator("requested_url", "normalized_url", "final_url", "canonical_url")
    @classmethod
    def validate_url_values(cls, value: str | None) -> str | None:
        """Reject blank URL strings without imposing URL normalization."""

        if value is not None:
            value = value.strip()

            if not value:
                raise ValueError("URL values cannot be empty strings.")

        return value

    @model_validator(mode="after")
    def validate_page_record(self) -> PageRecord:
        """Validate relationships between page fields."""

        if self.normalized_url is None:
            self.normalized_url = self.requested_url

        if self.http_response.redirect_count < len(
            self.http_response.redirect_chain
        ):
            raise ValueError(
                "Redirect count cannot be smaller than the "
                "number of recorded redirect URLs."
            )

        return self
