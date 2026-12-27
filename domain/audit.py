
"""
SEO Auditor - Audit Domain Model.

Defines the canonical representation of an individual website audit.

Responsibilities:
- Unique audit identification.
- Target website information.
- Audit lifecycle status.
- Start, completion and modification timestamps.
- Immutable-at-creation configuration snapshot.
- Application and database schema versions.
- Crawl coverage statistics.

This model is the shared audit metadata contract used by
the crawler, storage, API, dashboard and reporting layers.
"""

from __future__ import annotations

from enum import Enum
from typing import Any

from pydantic import AwareDatetime, Field, model_validator

from domain.common import (
    AuditId,
    DomainModel,
    new_id,
    utc_now,
)


# ============================================================
# AUDIT LIFECYCLE STATUS
# ============================================================

class AuditStatus(str, Enum):
    """Lifecycle states for an individual website audit."""

    PENDING = "pending"
    RUNNING = "running"
    PAUSED = "paused"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


# ============================================================
# CRAWL COVERAGE SUMMARY
# ============================================================

class AuditCoverageSummary(DomainModel):
    """
    Stores high-level crawl coverage statistics.

    These counters describe what happened during the audit.
    They are not SEO issue counts.
    """

    discovered_urls: int = Field(default=0, ge=0)

    requested_urls: int = Field(default=0, ge=0)

    fetched_pages: int = Field(default=0, ge=0)

    rendered_pages: int = Field(default=0, ge=0)

    failed_pages: int = Field(default=0, ge=0)

    skipped_urls: int = Field(default=0, ge=0)

    completed_pages: int = Field(default=0, ge=0)

    indexable_pages: int = Field(default=0, ge=0)

    non_indexable_pages: int = Field(default=0, ge=0)


# ============================================================
# AUDIT RECORD
# ============================================================

class AuditRecord(DomainModel):
    """
    Canonical metadata record for one website audit.

    Each audit receives its own identifier and configuration
    snapshot so that historical audits remain independently
    identifiable and reproducible.
    """

    # --------------------------------------------------------
    # Identity and target
    # --------------------------------------------------------

    audit_id: AuditId = Field(default_factory=new_id)

    target: str = Field(
        min_length=1,
        description="Website URL supplied for the audit.",
    )

    normalized_target: str | None = None

    # --------------------------------------------------------
    # Lifecycle
    # --------------------------------------------------------

    status: AuditStatus = AuditStatus.PENDING

    created_at: AwareDatetime = Field(default_factory=utc_now)

    updated_at: AwareDatetime = Field(default_factory=utc_now)

    started_at: AwareDatetime | None = None

    completed_at: AwareDatetime | None = None

    # --------------------------------------------------------
    # Configuration snapshot
    # --------------------------------------------------------

    configuration_snapshot: dict[str, Any] = Field(
        default_factory=dict,
        description="Configuration used when this audit was created.",
    )

    # --------------------------------------------------------
    # Application and database schema versions
    # --------------------------------------------------------

    app_version: str = "0.1.0"

    schema_version: int = Field(default=1, ge=1)

    # --------------------------------------------------------
    # Crawl coverage
    # --------------------------------------------------------

    crawl_coverage: AuditCoverageSummary = Field(
        default_factory=AuditCoverageSummary
    )

    # --------------------------------------------------------
    # Validation
    # --------------------------------------------------------

    @model_validator(mode="after")
    def validate_audit_timestamps(self) -> AuditRecord:
        """Ensure audit timestamps are chronologically consistent."""

        if self.completed_at is not None:
            if self.started_at is None:
                raise ValueError(
                    "An audit cannot have a completion timestamp "
                    "without a start timestamp."
                )

            if self.completed_at < self.started_at:
                raise ValueError(
                    "Audit completion time cannot be earlier "
                    "than its start time."
                )

        if self.updated_at < self.created_at:
            raise ValueError(
                "Audit update time cannot be earlier "
                "than its creation time."
            )

        return self
