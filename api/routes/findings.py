
"""
SEO Auditor - Findings API Routes.

Responsibilities:
- List SEO findings and observations.
- Filter findings by classification, severity, priority,
  category, rule, lifecycle status and affected entity.
- Retrieve confirmed SEO issues separately.
- Retrieve findings associated with a page.
- Retrieve individual finding details.
- Return finding summary statistics.
- Update finding tracking status.
- Preserve the distinction between confirmed issues,
  observations, opportunities and informational records.

Storage contracts:
- AuditArchive resolves audit archives.
- SQLiteStore provides read-only access for retrieval.
- FindingRepository provides canonical finding queries.
- FindingRepository handles finding lifecycle updates.
- The API never promotes observations into confirmed issues.
- Status changes never modify classification or severity.

Python: 3.11+
"""

from __future__ import annotations

import logging

from contextlib import contextmanager
from typing import Any, Iterator

from fastapi import (
    APIRouter,
    HTTPException,
    Query,
    Request,
    status,
)
from pydantic import BaseModel, ConfigDict, Field

from storage.audit_archive import (
    AuditArchive,
    AuditArchiveError,
    AuditNotFoundError,
    InvalidAuditError,
)
from storage.repositories.findings import FindingRepository

# ============================================================
# CONSTANTS
# ============================================================

LOGGER = logging.getLogger(__name__)

DEFAULT_PAGE_SIZE = 50
MAX_PAGE_SIZE = 1000

FINDING_TYPES = frozenset(
    FindingRepository.FINDING_TYPES
)

LIFECYCLE_STATUSES = frozenset(
    FindingRepository.LIFECYCLE_STATUSES
)

SEVERITIES = frozenset({
    "critical",
    "high",
    "medium",
    "low",
    "info",
    "informational",
})

PRIORITIES = frozenset({
    "critical",
    "high",
    "medium",
    "low",
})

# ============================================================
# ROUTER
# ============================================================

router = APIRouter(
    prefix="/audits/{audit_id}/findings",
    tags=["Findings"],
)

# ============================================================
# REQUEST MODELS
# ============================================================

class FindingStatusUpdateRequest(BaseModel):
    """Request body for changing finding tracking status."""

    model_config = ConfigDict(
        extra="forbid",
    )

    status: str = Field(
        min_length=1,
        max_length=40,
        description="New finding lifecycle status.",
    )

    status_note: str | None = Field(
        default=None,
        max_length=2000,
        description="Optional explanation for the status change.",
    )

# ============================================================
# IDENTIFIER VALIDATION
# ============================================================

def _validate_audit_id(audit_id: str) -> str:
    """Validate an audit identifier."""

    if not isinstance(audit_id, str):
        raise HTTPException(
            status_code=422,
            detail="audit_id must be a string.",
        )

    normalized = audit_id.strip()

    if (
        not normalized
        or len(normalized) > 128
        or not all(
            character.isalnum()
            or character in "._-"
            for character in normalized
        )
    ):
        raise HTTPException(
            status_code=422,
            detail="Invalid audit identifier.",
        )

    return normalized

def _validate_finding_id(finding_id: str) -> str:
    """Validate a finding identifier."""

    if (
        not isinstance(finding_id, str)
        or not finding_id.strip()
        or len(finding_id.strip()) > 256
    ):
        raise HTTPException(
            status_code=422,
            detail="Invalid finding identifier.",
        )

    return finding_id.strip()

def _validate_page_id(page_id: str) -> str:
    """Validate a page identifier."""

    if (
        not isinstance(page_id, str)
        or not page_id.strip()
        or len(page_id.strip()) > 256
    ):
        raise HTTPException(
            status_code=422,
            detail="Invalid page identifier.",
        )

    return page_id.strip()

def _validate_pagination(
    limit: int,
    offset: int,
) -> tuple[int, int]:
    """Validate pagination parameters."""

    if (
        isinstance(limit, bool)
        or not isinstance(limit, int)
        or not 1 <= limit <= MAX_PAGE_SIZE
    ):
        raise HTTPException(
            status_code=422,
            detail=f"limit must be between 1 and {MAX_PAGE_SIZE}.",
        )

    if (
        isinstance(offset, bool)
        or not isinstance(offset, int)
        or offset < 0
    ):
        raise HTTPException(
            status_code=422,
            detail="offset must be a non-negative integer.",
        )

    return limit, offset

def _validate_optional_choice(
    value: str | None,
    allowed: frozenset[str],
    field_name: str,
) -> str | None:
    """Normalize and validate a controlled filter."""

    if value is None:
        return None

    normalized = value.strip().lower()

    if normalized not in allowed:
        raise HTTPException(
            status_code=422,
            detail=(
                f"Unsupported {field_name}. "
                f"Allowed values: {', '.join(sorted(allowed))}."
            ),
        )

    return normalized

# ============================================================
# APPLICATION ARCHIVE
# ============================================================

def _get_archive(request: Request) -> AuditArchive:
    """Return the application audit archive."""

    archive = getattr(
        request.app.state,
        "archive",
        None,
    )

    if not isinstance(archive, AuditArchive):
        raise HTTPException(
            status_code=503,
            detail="The audit archive is unavailable.",
        )

    return archive

# ============================================================
# FINDINGS REPOSITORY ACCESS
# ============================================================

@contextmanager
def _finding_repository(
    archive: AuditArchive,
    audit_id: str,
) -> Iterator[tuple[Any, FindingRepository]]:
    """
    Open an audit and its canonical findings repository.

    The SQLite database is opened in read-only mode by default.

    The connection is always closed after the operation.
    """

    normalized_id = _validate_audit_id(
        audit_id
    )

    try:

        entry = archive.open_audit(
            normalized_id
        )

        store = archive.open_store(
            normalized_id,
            readonly=True,
        )

    except AuditNotFoundError as exc:

        raise HTTPException(
            status_code=404,
            detail=f"Audit '{normalized_id}' was not found.",
        ) from exc

    except InvalidAuditError as exc:

        raise HTTPException(
            status_code=404,
            detail="The requested audit is invalid.",
        ) from exc

    except AuditArchiveError as exc:

        LOGGER.exception(
            "Unable to open audit archive %s.",
            normalized_id,
        )

        raise HTTPException(
            status_code=500,
            detail="Unable to open the audit database.",
        ) from exc

    try:

        yield (
            entry,
            FindingRepository(store),
        )

    except HTTPException:
        raise

    except ValueError as exc:

        raise HTTPException(
            status_code=422,
            detail=str(exc),
        ) from exc

    except RuntimeError as exc:

        LOGGER.exception(
            "Findings repository configuration error for audit %s.",
            normalized_id,
        )

        raise HTTPException(
            status_code=500,
            detail="The findings database schema is unavailable or incompatible.",
        ) from exc

    except Exception as exc:

        LOGGER.exception(
            "Findings repository operation failed for audit %s.",
            normalized_id,
        )

        raise HTTPException(
            status_code=500,
            detail="Unable to retrieve finding data.",
        ) from exc

    finally:

        store.close()

# ============================================================
# RESPONSE HELPERS
# ============================================================

def _finding_response(
    record: dict[str, Any],
) -> dict[str, Any]:
    """
    Return a finding without changing its classification.

    The repository already deserializes structured JSON fields.
    """

    return dict(record)

def _summary_response(
    summary: dict[str, Any],
) -> dict[str, Any]:
    """Normalize finding summary values for the API."""

    return {
        "audit_id": summary.get("audit_id"),
        "total": summary.get("total", 0),
        "confirmed_issues": summary.get(
            "confirmed_issues",
            0,
        ),
        "observations": summary.get(
            "observations",
            0,
        ),
        "opportunities": summary.get(
            "opportunities",
            0,
        ),
        "informational": summary.get(
            "informational",
            0,
        ),
        "diagnostics": summary.get(
            "diagnostics",
            0,
        ),
        "unverified": summary.get(
            "unverified",
            0,
        ),
        "by_type": summary.get(
            "by_type",
            {},
        ),
        "by_severity": summary.get(
            "by_severity",
            {},
        ),
        "by_status": summary.get(
            "by_status",
            {},
        ),
    }

# ============================================================
# LIST FINDINGS
# ============================================================

@router.get(
    "",
    name="list_findings",
    summary="List audit findings and observations",
)
def list_findings(
    audit_id: str,
    request: Request,
    finding_type: str | None = Query(
        default=None,
        max_length=40,
    ),
    severity: str | None = Query(
        default=None,
        max_length=40,
    ),
    priority: str | None = Query(
        default=None,
        max_length=40,
    ),
    category_id: str | None = Query(
        default=None,
        max_length=128,
    ),
    rule_id: str | None = Query(
        default=None,
        max_length=128,
    ),
    tracking_status: str | None = Query(
        default=None,
        alias="status",
        max_length=40,
    ),
    page_id: str | None = Query(
        default=None,
        max_length=256,
    ),
    entity_id: str | None = Query(
        default=None,
        max_length=256,
    ),
    source: str | None = Query(
        default=None,
        max_length=128,
    ),
    search: str | None = Query(
        default=None,
        max_length=500,
    ),
    sort_by: str = Query(
        default="created_at",
        max_length=80,
    ),
    sort_order: str = Query(
        default="desc",
        pattern="^(?i:asc|desc)$",
    ),
    limit: int = Query(
        default=DEFAULT_PAGE_SIZE,
        ge=1,
        le=MAX_PAGE_SIZE,
    ),
    offset: int = Query(
        default=0,
        ge=0,
    ),
) -> dict[str, Any]:
    """
    List filtered findings and observations.

    Supported repository filters:
    - finding_type
    - severity
    - priority
    - category_id
    - rule_id
    - status
    - page_id
    - entity_id
    - source, when the database schema supports it
    - search

    Classification is never inferred or changed by this endpoint.
    """

    normalized_id = _validate_audit_id(
        audit_id
    )

    limit, offset = _validate_pagination(
        limit,
        offset,
    )

    finding_type = _validate_optional_choice(
        finding_type,
        FINDING_TYPES,
        "finding_type",
    )

    severity = _validate_optional_choice(
        severity,
        SEVERITIES,
        "severity",
    )

    priority = _validate_optional_choice(
        priority,
        PRIORITIES,
        "priority",
    )

    tracking_status = _validate_optional_choice(
        tracking_status,
        LIFECYCLE_STATUSES,
        "status",
    )

    if category_id is not None:
        category_id = category_id.strip()

    if rule_id is not None:
        rule_id = rule_id.strip()

    if page_id is not None:
        page_id = _validate_page_id(
            page_id
        )

    if entity_id is not None:
        entity_id = _validate_finding_id(
            entity_id
        )

    normalized_search = (
        search.strip()
        if search
        else None
    )

    if source is not None:
        source = source.strip()

    normalized_order = sort_order.lower()

    with _finding_repository(
        _get_archive(request),
        normalized_id,
    ) as (_, repository):

        columns = repository._table_columns()

        if sort_by not in columns:
            raise HTTPException(
                status_code=422,
                detail=(
                    "Unsupported sort_by column. "
                    f"Available columns: {', '.join(sorted(columns))}."
                ),
            )

        if source is not None and not {
            "source",
            "analysis_module",
        }.intersection(columns):
            raise HTTPException(
                status_code=422,
                detail=(
                    "Source filtering is unavailable in the "
                    "current findings database schema."
                ),
            )

        filters = {
            "finding_type": finding_type,
            "severity": severity,
            "priority": priority,
            "category_id": category_id or None,
            "rule_id": rule_id or None,
            "status": tracking_status,
            "page_id": page_id,
            "entity_id": entity_id,
            "source": source or None,
            "search": normalized_search,
        }

        total = repository.count_findings(
            normalized_id,
            **filters,
        )

        records = repository.list_findings(
            normalized_id,
            **filters,
            sort_by=sort_by,
            sort_order=normalized_order,
            limit=limit,
            offset=offset,
        )

    items = [
        _finding_response(record)
        for record in records
    ]

    return {
        "audit_id": normalized_id,
        "items": items,
        "total": total,
        "limit": limit,
        "offset": offset,
        "has_more": offset + len(items) < total,
        "filters": filters,
        "sorting": {
            "sort_by": sort_by,
            "sort_order": normalized_order,
        },
    }

# ============================================================
# FINDING SUMMARY
# ============================================================

@router.get(
    "/summary",
    name="get_finding_summary",
    summary="Retrieve finding summary statistics",
)
def get_finding_summary(
    audit_id: str,
    request: Request,
) -> dict[str, Any]:
    """
    Return findings grouped by classification, severity
    and lifecycle status.

    Confirmed issues are counted independently from
    observations, opportunities and informational records.
    """

    normalized_id = _validate_audit_id(
        audit_id
    )

    with _finding_repository(
        _get_archive(request),
        normalized_id,
    ) as (_, repository):

        summary = repository.get_finding_summary(
            normalized_id
        )

    return _summary_response(
        summary
    )

# ============================================================
# CONFIRMED SEO ISSUES
# ============================================================

@router.get(
    "/confirmed",
    name="list_confirmed_issues",
    summary="List confirmed SEO issues",
)
def list_confirmed_issues(
    audit_id: str,
    request: Request,
    severity: str | None = Query(
        default=None,
        max_length=40,
    ),
    priority: str | None = Query(
        default=None,
        max_length=40,
    ),
    tracking_status: str | None = Query(
        default=None,
        alias="status",
        max_length=40,
    ),
    limit: int = Query(
        default=DEFAULT_PAGE_SIZE,
        ge=1,
        le=MAX_PAGE_SIZE,
    ),
    offset: int = Query(
        default=0,
        ge=0,
    ),
) -> dict[str, Any]:
    """
    Return only explicitly classified confirmed SEO issues.

    Observations, opportunities and unverified findings are
    never promoted into this response.
    """

    normalized_id = _validate_audit_id(
        audit_id
    )

    limit, offset = _validate_pagination(
        limit,
        offset,
    )

    severity = _validate_optional_choice(
        severity,
        SEVERITIES,
        "severity",
    )

    priority = _validate_optional_choice(
        priority,
        PRIORITIES,
        "priority",
    )

    tracking_status = _validate_optional_choice(
        tracking_status,
        LIFECYCLE_STATUSES,
        "status",
    )

    with _finding_repository(
        _get_archive(request),
        normalized_id,
    ) as (_, repository):

        filters = {
            "finding_type": "confirmed_issue",
            "severity": severity,
            "priority": priority,
            "status": tracking_status,
        }

        total = repository.count_findings(
            normalized_id,
            **filters,
        )

        records = repository.list_confirmed_issues(
            normalized_id,
            severity=severity,
            priority=priority,
            status=tracking_status,
            limit=limit,
            offset=offset,
        )

    items = [
        _finding_response(record)
        for record in records
    ]

    return {
        "audit_id": normalized_id,
        "items": items,
        "total": total,
        "limit": limit,
        "offset": offset,
        "has_more": offset + len(items) < total,
        "classification": "confirmed_issue",
        "filters": {
            "severity": severity,
            "priority": priority,
            "status": tracking_status,
        },
    }

# ============================================================
# FINDINGS BY PAGE
# ============================================================

@router.get(
    "/by-page/{page_id}",
    name="get_findings_by_page",
    summary="Retrieve findings associated with a page",
)
def get_findings_by_page(
    audit_id: str,
    page_id: str,
    request: Request,
    limit: int = Query(
        default=100,
        ge=1,
        le=MAX_PAGE_SIZE,
    ),
    offset: int = Query(
        default=0,
        ge=0,
    ),
) -> dict[str, Any]:
    """Return findings associated with a particular page."""

    normalized_id = _validate_audit_id(
        audit_id
    )

    normalized_page_id = _validate_page_id(
        page_id
    )

    limit, offset = _validate_pagination(
        limit,
        offset,
    )

    with _finding_repository(
        _get_archive(request),
        normalized_id,
    ) as (_, repository):

        total = repository.count_findings(
            normalized_id,
            page_id=normalized_page_id,
        )

        records = repository.get_findings_by_page(
            normalized_id,
            normalized_page_id,
            limit=limit,
            offset=offset,
        )

    items = [
        _finding_response(record)
        for record in records
    ]

    return {
        "audit_id": normalized_id,
        "page_id": normalized_page_id,
        "items": items,
        "total": total,
        "limit": limit,
        "offset": offset,
        "has_more": offset + len(items) < total,
    }

# ============================================================
# INDIVIDUAL FINDING
# ============================================================

@router.get(
    "/{finding_id}",
    name="get_finding",
    summary="Retrieve an individual finding",
)
def get_finding(
    audit_id: str,
    finding_id: str,
    request: Request,
) -> dict[str, Any]:
    """Retrieve one finding belonging to the requested audit."""

    normalized_id = _validate_audit_id(
        audit_id
    )

    normalized_finding_id = _validate_finding_id(
        finding_id
    )

    with _finding_repository(
        _get_archive(request),
        normalized_id,
    ) as (_, repository):

        record = repository.get_finding(
            normalized_finding_id,
            audit_id=normalized_id,
        )

        if record is None:
            raise HTTPException(
                status_code=404,
                detail=(
                    f"Finding '{normalized_finding_id}' "
                    "was not found."
                ),
            )

    return {
        "audit_id": normalized_id,
        "finding": _finding_response(record),
    }

# ============================================================
# UPDATE FINDING TRACKING STATUS
# ============================================================

@router.patch(
    "/{finding_id}/status",
    name="update_finding_status",
    summary="Update finding tracking status",
)
def update_finding_status(
    audit_id: str,
    finding_id: str,
    payload: FindingStatusUpdateRequest,
    request: Request,
) -> dict[str, Any]:
    """
    Change the tracking status of a finding.

    This operation does not change:
    - Finding classification.
    - Severity.
    - Priority.
    - Rule identity.
    - Evidence.

    Only the lifecycle status is updated.
    """

    normalized_id = _validate_audit_id(
        audit_id
    )

    normalized_finding_id = _validate_finding_id(
        finding_id
    )

    new_status = payload.status.strip().lower()

    if new_status not in LIFECYCLE_STATUSES:
        raise HTTPException(
            status_code=422,
            detail=(
                "Unsupported finding status. "
                f"Allowed values: {', '.join(sorted(LIFECYCLE_STATUSES))}."
            ),
        )

    try:

        archive = _get_archive(request)

        entry = archive.open_audit(
            normalized_id
        )

        if entry.is_archived:
            raise HTTPException(
                status_code=409,
                detail="An archived audit cannot be modified.",
            )

        with archive.open_store(
            normalized_id,
            readonly=False,
        ) as store:

            repository = FindingRepository(
                store
            )

            updated = repository.update_status(
                normalized_finding_id,
                audit_id=normalized_id,
                status=new_status,
                status_note=payload.status_note,
            )

    except HTTPException:
        raise

    except AuditNotFoundError as exc:

        raise HTTPException(
            status_code=404,
            detail=f"Audit '{normalized_id}' was not found.",
        ) from exc

    except LookupError as exc:

        raise HTTPException(
            status_code=404,
            detail=f"Finding '{normalized_finding_id}' was not found.",
        ) from exc

    except InvalidAuditError as exc:

        raise HTTPException(
            status_code=404,
            detail="The requested audit is invalid.",
        ) from exc

    except AuditArchiveError as exc:

        LOGGER.exception(
            "Unable to update finding status."
        )

        raise HTTPException(
            status_code=500,
            detail="Unable to update finding status.",
        ) from exc

    except Exception as exc:

        LOGGER.exception(
            "Finding status update failed for %s.",
            normalized_finding_id,
        )

        raise HTTPException(
            status_code=500,
            detail="Unable to update finding status.",
        ) from exc

    return {
        "message": "Finding tracking status updated successfully.",
        "audit_id": normalized_id,
        "finding": _finding_response(updated),
    }

# ============================================================
# PUBLIC EXPORTS
# ============================================================

__all__ = [
    "router",
    "FindingStatusUpdateRequest",
    "list_findings",
    "get_finding_summary",
    "list_confirmed_issues",
    "get_findings_by_page",
    "get_finding",
    "update_finding_status",
]