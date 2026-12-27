
"""
SEO Auditor - Canonical Finding Domain Models.

Defines the standard representation of SEO issues, opportunities,
observations, informational records and unverified findings.

Responsibilities:
- Identify the rule and audit category responsible for a finding.
- Classify findings without treating every analysis result as an issue.
- Record affected pages, entities and URLs.
- Store observed values and supporting evidence.
- Explain why a finding matters.
- Provide optional recommended corrective actions.
- Record severity, priority and confidence.
- Track finding lifecycle status.
- Preserve creation, update and resolution timestamps.
- Support stable finding identification and historical records.

A confirmed issue must have supporting evidence.
An unavailable or incomplete extraction must not automatically
produce a confirmed missing-element issue.
"""

from __future__ import annotations

from typing import Any
from uuid import UUID

from pydantic import AwareDatetime, Field, model_validator

from domain.common import (
    AuditId,
    DomainModel,
    FindingId,
    FindingType,
    LifecycleStatus,
    PageId,
    Severity,
    SourceType,
    new_id,
    utc_now,
)


# ============================================================
# FINDING EVIDENCE
# ============================================================

class FindingEvidence(DomainModel):
    """
    Supporting evidence for an SEO finding.

    Evidence records explain what was observed, where it was
    observed and which source supports the finding.

    Large evidence files such as HTML snapshots and screenshots
    are referenced by path rather than embedded in the record.
    """

    evidence_id: UUID = Field(
        default_factory=new_id
    )

    source_type: SourceType = SourceType.UNKNOWN

    source_url: str | None = None

    field_path: str | None = None

    selector: str | None = None

    excerpt: str | None = None

    observed_value: Any = None

    expected_value: Any = None

    evidence_ref: str | None = None

    captured_at: AwareDatetime = Field(
        default_factory=utc_now
    )

    details: dict[str, Any] = Field(
        default_factory=dict
    )


# ============================================================
# CANONICAL FINDING RECORD
# ============================================================

class FindingRecord(DomainModel):
    """
    Canonical record for one SEO finding.

    A finding can represent a confirmed issue, opportunity,
    observation, informational record, diagnostic or unverified
    result.

    Findings are associated with an audit and can identify an
    affected page, entity or URL.

    Lifecycle status is separate from finding classification:
    for example, a confirmed issue can be open, in progress,
    resolved or ignored.
    """

    # --------------------------------------------------------
    # Identity
    # --------------------------------------------------------

    finding_id: FindingId = Field(
        default_factory=new_id
    )

    audit_id: AuditId

    fingerprint: str | None = None

    # --------------------------------------------------------
    # Rule and category
    # --------------------------------------------------------

    rule_id: str = Field(
        min_length=1
    )

    category_id: str = Field(
        min_length=1
    )

    # --------------------------------------------------------
    # Classification
    # --------------------------------------------------------

    finding_type: FindingType

    severity: Severity = Severity.INFO

    priority: int | None = Field(
        default=None,
        ge=1,
        le=5,
        description="Priority from 1 (highest) to 5 (lowest).",
    )

    # --------------------------------------------------------
    # Affected entity
    # --------------------------------------------------------

    entity_type: str = Field(
        min_length=1
    )

    entity_id: str | UUID | None = None

    page_id: PageId | None = None

    url: str | None = None

    # --------------------------------------------------------
    # Finding description
    # --------------------------------------------------------

    title: str = Field(
        min_length=1
    )

    description: str | None = None

    observed_value: Any = None

    expected_value: Any = None

    # --------------------------------------------------------
    # Evidence
    # --------------------------------------------------------

    evidence: list[FindingEvidence] = Field(
        default_factory=list
    )

    # --------------------------------------------------------
    # Explanation and recommendation
    # --------------------------------------------------------

    why_it_matters: str = Field(
        min_length=1
    )

    recommended_action: str | None = None

    # --------------------------------------------------------
    # Confidence
    # --------------------------------------------------------

    confidence: float = Field(
        default=1.0,
        ge=0.0,
        le=1.0,
    )

    # --------------------------------------------------------
    # Lifecycle status
    # --------------------------------------------------------

    status: LifecycleStatus = LifecycleStatus.OPEN

    # --------------------------------------------------------
    # Timestamps
    # --------------------------------------------------------

    first_seen_at: AwareDatetime = Field(
        default_factory=utc_now
    )

    last_seen_at: AwareDatetime = Field(
        default_factory=utc_now
    )

    created_at: AwareDatetime = Field(
        default_factory=utc_now
    )

    updated_at: AwareDatetime = Field(
        default_factory=utc_now
    )

    resolved_at: AwareDatetime | None = None

    # --------------------------------------------------------
    # Additional metadata
    # --------------------------------------------------------

    source_module: str | None = None

    tags: list[str] = Field(
        default_factory=list
    )

    metadata: dict[str, Any] = Field(
        default_factory=dict
    )

    # --------------------------------------------------------
    # Validation
    # --------------------------------------------------------

    @model_validator(mode="after")
    def validate_finding(self) -> FindingRecord:
        """
        Validate evidence and finding timestamp consistency.

        Confirmed issues cannot be created without supporting
        evidence. Other finding types can exist without evidence
        when their classification does not assert a confirmed
        defect.
        """

        if (
            self.finding_type == FindingType.CONFIRMED_ISSUE
            and not self.evidence
        ):
            raise ValueError(
                "A confirmed issue must contain at least "
                "one supporting evidence record."
            )

        if self.last_seen_at < self.first_seen_at:
            raise ValueError(
                "Last-seen timestamp cannot be earlier "
                "than first-seen timestamp."
            )

        if self.updated_at < self.created_at:
            raise ValueError(
                "Finding update timestamp cannot be earlier "
                "than its creation timestamp."
            )

        if self.resolved_at is not None:
            if self.resolved_at < self.created_at:
                raise ValueError(
                    "Finding resolution timestamp cannot be "
                    "earlier than its creation timestamp."
                )

        return self
