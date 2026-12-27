
"""
SEO Auditor - Canonical Diagnostic Domain Models.

Defines standard records for crawl, extraction, browser,
analysis, storage, configuration and reporting diagnostics.

Responsibilities:
- Record operational failures and warnings.
- Record the pipeline stage where an event occurred.
- Classify diagnostic severity and operation outcome separately.
- Identify affected audits, pages, resources and URLs.
- Preserve original error messages and error types.
- Record the responsible extractor or software component.
- Track retryability, blocked operations and partial results.
- Preserve supporting evidence and structured details.
- Track diagnostic lifecycle and repeated occurrences.
- Provide aggregated diagnostic summaries.

Diagnostics describe software operations and data quality.
They are not automatically SEO issues or SEO findings.
"""

from __future__ import annotations

from enum import Enum
from typing import Any
from uuid import UUID

from pydantic import AwareDatetime, Field, model_validator

from domain.common import (
    AuditId,
    DomainModel,
    PageId,
    new_id,
    utc_now,
)


# ============================================================
# DIAGNOSTIC SEVERITY
# ============================================================

class DiagnosticSeverity(str, Enum):
    """Severity of an operational or data-quality diagnostic."""

    CRITICAL = "critical"
    ERROR = "error"
    WARNING = "warning"
    INFO = "info"
    UNKNOWN = "unknown"


# ============================================================
# DIAGNOSTIC PIPELINE STAGE
# ============================================================

class DiagnosticStage(str, Enum):
    """Application pipeline stage where a diagnostic originated."""

    DISCOVERY = "discovery"
    SCHEDULING = "scheduling"
    ROBOTS = "robots"
    FETCH = "fetch"
    REDIRECT = "redirect"
    RENDER = "render"
    EXTRACTION = "extraction"
    ANALYSIS = "analysis"
    STORAGE = "storage"
    REPORTING = "reporting"
    CONFIGURATION = "configuration"
    API = "api"
    UNKNOWN = "unknown"


# ============================================================
# OPERATION OUTCOME
# ============================================================

class DiagnosticOperationOutcome(str, Enum):
    """Outcome of the operation associated with a diagnostic."""

    COMPLETED = "completed"
    FAILED = "failed"
    BLOCKED = "blocked"
    SKIPPED = "skipped"
    PARTIAL = "partial"
    UNKNOWN = "unknown"


# ============================================================
# DIAGNOSTIC LIFECYCLE
# ============================================================

class DiagnosticStatus(str, Enum):
    """Tracking status of a diagnostic record."""

    OPEN = "open"
    ACKNOWLEDGED = "acknowledged"
    RESOLVED = "resolved"
    IGNORED = "ignored"


# ============================================================
# CANONICAL DIAGNOSTIC RECORD
# ============================================================

class DiagnosticRecord(DomainModel):
    """
    One normalized operational or data-quality diagnostic.

    A diagnostic records what happened during an application
    operation. It does not automatically represent an SEO defect.

    The model preserves compatibility information from the
    existing analysis/diagnostics.py engine.
    """

    # --------------------------------------------------------
    # Identity
    # --------------------------------------------------------

    diagnostic_id: str = Field(
        default_factory=lambda: str(new_id()),
        min_length=1,
    )

    audit_id: AuditId | None = None

    # Original crawl identifier retained during migration.
    crawl_id: str | None = None

    # --------------------------------------------------------
    # Affected entities
    # --------------------------------------------------------

    page_id: PageId | str | None = None

    resource_id: str | None = None

    url: str | None = None

    # --------------------------------------------------------
    # Classification
    # --------------------------------------------------------

    category: str = Field(
        default="general",
        min_length=1,
    )

    code: str = Field(
        default="GENERAL",
        min_length=1,
    )

    severity: DiagnosticSeverity = DiagnosticSeverity.UNKNOWN

    stage: DiagnosticStage = DiagnosticStage.UNKNOWN

    operation_outcome: DiagnosticOperationOutcome = (
        DiagnosticOperationOutcome.UNKNOWN
    )

    status: DiagnosticStatus = DiagnosticStatus.OPEN

    # --------------------------------------------------------
    # Description
    # --------------------------------------------------------

    title: str = Field(
        min_length=1
    )

    message: str = Field(
        min_length=1
    )

    # --------------------------------------------------------
    # Origin and responsible component
    # --------------------------------------------------------

    source: str | None = None

    extractor: str | None = None

    error_type: str | None = None

    # --------------------------------------------------------
    # Operational characteristics
    # --------------------------------------------------------

    retryable: bool | None = None

    partial: bool = False

    blocked: bool = False

    # --------------------------------------------------------
    # Occurrence tracking
    # --------------------------------------------------------

    first_seen_at: AwareDatetime = Field(
        default_factory=utc_now
    )

    last_seen_at: AwareDatetime = Field(
        default_factory=utc_now
    )

    occurrence_count: int = Field(
        default=1,
        ge=1,
    )

    # --------------------------------------------------------
    # Evidence and structured details
    # --------------------------------------------------------

    details: dict[str, Any] = Field(
        default_factory=dict
    )

    evidence: dict[str, Any] = Field(
        default_factory=dict
    )

    tags: list[str] = Field(
        default_factory=list
    )

    # --------------------------------------------------------
    # Validation
    # --------------------------------------------------------

    @model_validator(mode="after")
    def validate_diagnostic(self) -> DiagnosticRecord:
        """Validate diagnostic timestamps and operation consistency."""

        if self.last_seen_at < self.first_seen_at:
            raise ValueError(
                "Diagnostic last-seen time cannot be earlier "
                "than its first-seen time."
            )

        if (
            self.operation_outcome
            == DiagnosticOperationOutcome.BLOCKED
            and not self.blocked
        ):
            raise ValueError(
                "A blocked operation must have blocked=True."
            )

        if (
            self.operation_outcome
            == DiagnosticOperationOutcome.PARTIAL
            and not self.partial
        ):
            raise ValueError(
                "A partial operation must have partial=True."
            )

        return self


# ============================================================
# DIAGNOSTIC SUMMARY
# ============================================================

class DiagnosticSummary(DomainModel):
    """
    Aggregated diagnostic statistics for an audit.

    These counters describe operational and data-quality events.
    They must never be added to confirmed SEO issue totals.
    """

    total: int = Field(default=0, ge=0)

    critical: int = Field(default=0, ge=0)

    errors: int = Field(default=0, ge=0)

    warnings: int = Field(default=0, ge=0)

    info: int = Field(default=0, ge=0)

    unknown_severity: int = Field(default=0, ge=0)

    open: int = Field(default=0, ge=0)

    acknowledged: int = Field(default=0, ge=0)

    resolved: int = Field(default=0, ge=0)

    ignored: int = Field(default=0, ge=0)

    blocked: int = Field(default=0, ge=0)

    partial: int = Field(default=0, ge=0)

    retryable: int = Field(default=0, ge=0)

    failed: int = Field(default=0, ge=0)

    skipped: int = Field(default=0, ge=0)

    completed: int = Field(default=0, ge=0)

    operation_unknown: int = Field(default=0, ge=0)

    affected_pages: int = Field(default=0, ge=0)

    affected_resources: int = Field(default=0, ge=0)

    by_category: dict[str, int] = Field(
        default_factory=dict
    )

    by_stage: dict[str, int] = Field(
        default_factory=dict
    )

    by_severity: dict[str, int] = Field(
        default_factory=dict
    )

    by_status: dict[str, int] = Field(
        default_factory=dict
    )

    by_operation_outcome: dict[str, int] = Field(
        default_factory=dict
    )


# ============================================================
# DIAGNOSTIC INGESTION RESULT
# ============================================================

class DiagnosticIngestionResult(DomainModel):
    """
    Records the result of importing diagnostics from another module.

    This supports future integration with the existing diagnostics
    engine while retaining information about deduplicated and
    rejected records.
    """

    received: int = Field(default=0, ge=0)

    created: int = Field(default=0, ge=0)

    deduplicated: int = Field(default=0, ge=0)

    rejected: int = Field(default=0, ge=0)

    diagnostic_ids: list[str] = Field(
        default_factory=list
    )

    messages: list[str] = Field(
        default_factory=list
    )

    @model_validator(mode="after")
    def validate_ingestion_counts(self) -> DiagnosticIngestionResult:
        """Ensure ingestion counts do not exceed received records."""

        if (
            self.created
            + self.deduplicated
            + self.rejected
            > self.received
        ):
            raise ValueError(
                "Created, deduplicated and rejected counts "
                "cannot exceed received records."
            )

        return self
