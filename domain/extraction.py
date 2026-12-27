
"""
SEO Auditor - Canonical Extraction Domain Models.

Defines the standard representation of extraction results,
field states, extractor execution status and source provenance.

Responsibilities:
- Preserve extracted values and their explicit extraction states.
- Distinguish missing, empty, unavailable and failed extraction.
- Preserve source HTML and rendered HTML results separately.
- Record HTTP and browser-derived extraction observations.
- Track individual extractor execution status and duration.
- Preserve all existing extraction datasets.
- Associate extracted fields with their source provenance.
- Retain extraction diagnostics and source/rendered differences.
- Support serialization and future SQLite persistence.

This module defines data contracts only.

It does not fetch URLs, render pages, parse HTML, perform SEO
analysis, or generate reports.
"""

from __future__ import annotations

from enum import Enum
from typing import Any
from uuid import UUID

from pydantic import AwareDatetime, Field, model_validator

from domain.common import (
    AuditId,
    DomainModel,
    ExtractionId,
    ExtractionState,
    PageId,
    SourceProvenance,
    new_id,
    utc_now,
)


# ============================================================
# EXTRACTION SOURCE
# ============================================================

class ExtractionSource(str, Enum):
    """
    Identifies the representation or source used for extraction.

    Source HTML and rendered HTML must remain distinguishable.
    """

    SOURCE_HTML = "source_html"
    RENDERED_HTML = "rendered_html"
    HTTP_RESPONSE = "http_response"
    BROWSER = "browser"
    CUSTOM = "custom"
    UNKNOWN = "unknown"


# ============================================================
# EXTRACTOR EXECUTION STATUS
# ============================================================

class ExtractionRunState(str, Enum):
    """Overall outcome of an extraction operation or dataset."""

    COMPLETE = "complete"
    COMPLETE_WITH_DIAGNOSTICS = "complete_with_diagnostics"
    PARTIAL = "partial"
    FAILED = "failed"
    NOT_CHECKED = "not_checked"
    NOT_AVAILABLE = "not_available"

class ExtractorExecutionStatus(str, Enum):
    """Outcome of executing one individual extractor."""

    COMPLETE = "complete"
    COMPLETE_WITH_DIAGNOSTICS = "complete_with_diagnostics"
    PARTIAL = "partial"
    ERROR = "error"
    SKIPPED = "skipped"
    NOT_AVAILABLE = "not_available"
    NOT_CHECKED = "not_checked"


# ============================================================
# EXTRACTED FIELD RECORD
# ============================================================

class ExtractionFieldRecord(DomainModel):
    """
    Represents the extraction result of one individual field.

    The explicit state prevents the application from confusing
    a genuinely missing HTML element with an extraction failure.

    Examples:
    - title successfully extracted: PRESENT
    - title element absent: MISSING
    - title element exists but is empty: EMPTY
    - page was not inspected: NOT_CHECKED
    - page request failed: FETCH_FAILED
    - HTML parsing failed: PARSE_FAILED
    """

    field_name: str = Field(
        min_length=1
    )

    state: ExtractionState = ExtractionState.NOT_CHECKED

    value: Any = None

    source: ExtractionSource = ExtractionSource.UNKNOWN

    provenance: list[SourceProvenance] = Field(
        default_factory=list
    )

    extracted_at: AwareDatetime = Field(
        default_factory=utc_now
    )

    error_message: str | None = None

    details: dict[str, Any] = Field(
        default_factory=dict
    )


# ============================================================
# INDIVIDUAL EXTRACTOR EXECUTION RECORD
# ============================================================

class ExtractorExecutionRecord(DomainModel):
    """
    Records one extractor execution for one source representation.

    The same extractor can have separate source HTML and rendered
    HTML execution records.
    """

    extractor: str = Field(
        min_length=1
    )

    source: ExtractionSource = ExtractionSource.UNKNOWN

    status: ExtractorExecutionStatus = (
        ExtractorExecutionStatus.NOT_CHECKED
    )

    record_count: int = Field(
        default=0,
        ge=0,
    )

    diagnostic_count: int = Field(
        default=0,
        ge=0,
    )

    started_at: AwareDatetime | None = None

    completed_at: AwareDatetime | None = None

    duration_ms: float | None = Field(
        default=None,
        ge=0,
    )

    error: str | None = None

    details: dict[str, Any] = Field(
        default_factory=dict
    )

    @model_validator(mode="after")
    def validate_execution_timestamps(
        self,
    ) -> ExtractorExecutionRecord:
        """Validate extractor execution timing."""

        if (
            self.started_at is not None
            and self.completed_at is not None
            and self.completed_at < self.started_at
        ):
            raise ValueError(
                "Extractor completion time cannot be earlier "
                "than its start time."
            )

        return self


# ============================================================
# EXTRACTION DATASET
# ============================================================

class ExtractionDatasetRecord(DomainModel):
    """
    Stores the output of one extraction module.

    Dataset values are intentionally flexible because existing
    extractors return different structured result types.

    The original extraction payload is retained instead of
    forcing every extractor into an identical internal structure.
    """

    extractor: str = Field(
        min_length=1
    )

    source: ExtractionSource = ExtractionSource.UNKNOWN

    state: ExtractionRunState = ExtractionRunState.NOT_CHECKED

    data: dict[str, Any] = Field(
        default_factory=dict
    )

    records: list[Any] = Field(
        default_factory=list
    )

    record_count: int = Field(
        default=0,
        ge=0,
    )

    extracted_at: AwareDatetime = Field(
        default_factory=utc_now
    )

    provenance: list[SourceProvenance] = Field(
        default_factory=list
    )

    diagnostics: list[dict[str, Any]] = Field(
        default_factory=list
    )


# ============================================================
# PAGE EXTRACTION RESULT
# ============================================================

class PageExtractionRecord(DomainModel):
    """
    Complete canonical extraction record for one website page.

    It connects the individual extraction outputs to the
    corresponding audit and page identifiers.

    Source HTML, rendered HTML and HTTP observations remain
    separate so their results cannot be confused.
    """

    # --------------------------------------------------------
    # Identity
    # --------------------------------------------------------

    extraction_id: ExtractionId = Field(
        default_factory=new_id
    )

    audit_id: AuditId | None = None

    page_id: PageId | str

    page_url: str = Field(
        min_length=1
    )

    # --------------------------------------------------------
    # Extraction lifecycle
    # --------------------------------------------------------

    extraction_state: ExtractionRunState = (
        ExtractionRunState.NOT_CHECKED
    )

    started_at: AwareDatetime | None = None

    completed_at: AwareDatetime | None = None

    extracted_at: AwareDatetime = Field(
        default_factory=utc_now
    )

    duration_ms: float | None = Field(
        default=None,
        ge=0,
    )

    # --------------------------------------------------------
    # Available extraction sources
    # --------------------------------------------------------

    source_html_available: bool = False

    rendered_html_available: bool = False

    http_response_available: bool = False

    # --------------------------------------------------------
    # Individual extracted fields
    # --------------------------------------------------------

    fields: dict[str, ExtractionFieldRecord] = Field(
        default_factory=dict
    )

    # --------------------------------------------------------
    # Original extraction datasets
    # --------------------------------------------------------

    source_results: dict[str, Any] = Field(
        default_factory=dict
    )

    rendered_results: dict[str, Any] = Field(
        default_factory=dict
    )

    http_results: dict[str, Any] = Field(
        default_factory=dict
    )

    custom_results: dict[str, Any] = Field(
        default_factory=dict
    )

    # Complete original extraction coordinator output.
    # Preserves the nested source/rendered result structure.

    extraction_results: dict[str, Any] = Field(
        default_factory=dict
    )

    # --------------------------------------------------------
    # Dataset records
    # --------------------------------------------------------

    datasets: list[ExtractionDatasetRecord] = Field(
        default_factory=list
    )

    # --------------------------------------------------------
    # Extractor execution records
    # --------------------------------------------------------

    extractor_statuses: list[ExtractorExecutionRecord] = Field(
        default_factory=list
    )

    # --------------------------------------------------------
    # Extraction diagnostics
    # --------------------------------------------------------

    diagnostics: list[dict[str, Any]] = Field(
        default_factory=list
    )

    # --------------------------------------------------------
    # Source versus rendered comparison
    # --------------------------------------------------------

    source_rendered_differences: dict[str, Any] = Field(
        default_factory=dict
    )

    # --------------------------------------------------------
    # Summary and metadata
    # --------------------------------------------------------

    summary: dict[str, Any] = Field(
        default_factory=dict
    )

    metadata: dict[str, Any] = Field(
        default_factory=dict
    )

    # --------------------------------------------------------
    # Validation
    # --------------------------------------------------------

    @model_validator(mode="after")
    def validate_page_extraction(
        self,
    ) -> PageExtractionRecord:
        """Validate page extraction timing and consistency."""

        if (
            self.started_at is not None
            and self.completed_at is not None
            and self.completed_at < self.started_at
        ):
            raise ValueError(
                "Extraction completion time cannot be earlier "
                "than its start time."
            )

        if self.source_results and not self.source_html_available:
            raise ValueError(
                "Source HTML results cannot be recorded when "
                "source_html_available is False."
            )

        if (
            self.rendered_results
            and not self.rendered_html_available
        ):
            raise ValueError(
                "Rendered HTML results cannot be recorded when "
                "rendered_html_available is False."
            )

        return self


# ============================================================
# EXTRACTION COLLECTION
# ============================================================

class ExtractionCollection(DomainModel):
    """
    Groups extraction results belonging to one audit.

    This model provides a collection-level structure for
    future storage and service integration.
    """

    audit_id: AuditId

    extractions: list[PageExtractionRecord] = Field(
        default_factory=list
    )

    total_pages: int = Field(
        default=0,
        ge=0,
    )

    completed_pages: int = Field(
        default=0,
        ge=0,
    )

    partial_pages: int = Field(
        default=0,
        ge=0,
    )

    failed_pages: int = Field(
        default=0,
        ge=0,
    )

    created_at: AwareDatetime = Field(
        default_factory=utc_now
    )

    @model_validator(mode="after")
    def validate_collection_counts(
        self,
    ) -> ExtractionCollection:
        """Ensure extraction summary counts are consistent."""

        if (
            self.completed_pages
            + self.partial_pages
            + self.failed_pages
            > self.total_pages
        ):
            raise ValueError(
                "Extraction status counts cannot exceed "
                "the total page count."
            )

        return self
