
"""
SEO Auditor - Shared Domain Contracts.

Provides shared identifiers, timestamps, enums, extraction states,
and source provenance definitions used throughout the application.

These definitions are intentionally independent of individual
audit entities such as pages, links, findings, and diagnostics.
"""

from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum
from typing import TypeAlias
from uuid import UUID, uuid4

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field


# ============================================================
# IDENTIFIERS
# ============================================================

# All primary domain entity identifiers use UUIDs.
# This keeps identifiers unique across separate audit archives.

AuditId: TypeAlias = UUID
PageId: TypeAlias = UUID
LinkId: TypeAlias = UUID
FindingId: TypeAlias = UUID
DiagnosticId: TypeAlias = UUID
ResourceId: TypeAlias = UUID
ExtractionId: TypeAlias = UUID


def new_id() -> UUID:
    """Generate a new unique domain identifier."""
    return uuid4()


# ============================================================
# TIMESTAMPS
# ============================================================

def utc_now() -> datetime:
    """Return the current timezone-aware UTC timestamp."""
    return datetime.now(timezone.utc)


# ============================================================
# EXTRACTION STATES
# ============================================================

class ExtractionState(str, Enum):
    """
    Describes the outcome of extracting an individual field.

    A missing field must not be confused with a failed extraction.
    """

    PRESENT = "present"
    MISSING = "missing"
    EMPTY = "empty"
    NOT_CHECKED = "not_checked"
    NOT_AVAILABLE = "not_available"
    FETCH_FAILED = "fetch_failed"
    PARSE_FAILED = "parse_failed"
    BLOCKED = "blocked"
    NOT_APPLICABLE = "not_applicable"


# ============================================================
# SHARED DOMAIN ENUMS
# ============================================================

class SourceType(str, Enum):
    """Identifies the source from which extracted information originated."""

    HTTP_RESPONSE = "http_response"
    RAW_HTML = "raw_html"
    RENDERED_HTML = "rendered_html"
    HTTP_HEADER = "http_header"
    DOM = "dom"
    STRUCTURED_DATA = "structured_data"
    PLATFORM_ADAPTER = "platform_adapter"
    CUSTOM_EXTRACTION = "custom_extraction"
    MANUAL = "manual"
    UNKNOWN = "unknown"


class Severity(str, Enum):
    """Common severity levels for findings and diagnostics."""

    CRITICAL = "critical"
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"
    INFO = "info"


class FindingType(str, Enum):
    """Distinguishes actionable issues from descriptive analysis."""

    CONFIRMED_ISSUE = "confirmed_issue"
    OPPORTUNITY = "opportunity"
    OBSERVATION = "observation"
    INFORMATIONAL = "informational"
    DIAGNOSTIC = "diagnostic"
    UNVERIFIED = "unverified"


class LifecycleStatus(str, Enum):
    """User-managed lifecycle status for an SEO finding."""

    OPEN = "open"
    IN_PROGRESS = "in_progress"
    RESOLVED = "resolved"
    IGNORED = "ignored"


# ============================================================
# BASE DOMAIN MODEL
# ============================================================

class DomainModel(BaseModel):
    """
    Shared Pydantic configuration for canonical domain models.

    Extra fields are rejected to prevent accidental schema drift.
    Assignment validation keeps model values consistent after creation.
    """

    model_config = ConfigDict(
        extra="forbid",
        validate_assignment=True,
        use_enum_values=False,
    )


# ============================================================
# SOURCE PROVENANCE
# ============================================================

class SourceProvenance(DomainModel):
    """
    Records where an extracted value came from and how it was obtained.

    This allows the application to retain evidence and distinguish
    raw HTML extraction from rendered DOM or adapter-based extraction.
    """

    source_type: SourceType = SourceType.UNKNOWN

    source_url: str | None = None

    method: str | None = None

    selector: str | None = None

    captured_at: AwareDatetime = Field(default_factory=utc_now)

    evidence_ref: str | None = None

    details: dict[str, str | int | float | bool | None] = Field(
        default_factory=dict
    )
