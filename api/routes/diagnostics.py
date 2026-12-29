
"""
SEO Auditor - Diagnostics API Routes.

Responsibilities:
- List crawl, network and extraction diagnostics.
- Filter diagnostics by severity, category, stage and outcome.
- Filter retryable, partial and blocked operations.
- Retrieve diagnostics associated with a page.
- Retrieve diagnostics associated with a resource.
- Retrieve individual diagnostic records.
- Provide diagnostic summary statistics.
- Update diagnostic lifecycle status.

Storage contracts:
- AuditArchive resolves audit archives.
- DiagnosticRepository provides canonical diagnostic queries.
- SQLiteStore provides read-only access for retrieval.
- DiagnosticRepository handles lifecycle updates.

Diagnostics are operational and data-quality records.
They are not automatically confirmed SEO findings.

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
)
from pydantic import BaseModel, ConfigDict, Field

from storage.audit_archive import (
    AuditArchive,
    AuditArchiveError,
    AuditNotFoundError,
    InvalidAuditError,
)
from storage.repositories.diagnostics import DiagnosticRepository


# ============================================================
# CONSTANTS
# ============================================================

LOGGER = logging.getLogger(__name__)

DEFAULT_PAGE_SIZE = 50
MAX_PAGE_SIZE = 1000

VALID_STATUSES = frozenset(
    DiagnosticRepository.VALID_STATUSES
)

SORT_COLUMNS = frozenset({
    "diagnostic_id",
    "audit_id",
    "crawl_id",
    "page_id",
    "resource_id",
    "url",
    "category",
    "code",
    "severity",
    "status",
    "stage",
    "operation_outcome",
    "title",
    "message",
    "source",
    "extractor",
    "error_type",
    "retryable",
    "partial",
    "blocked",
    "occurrence_count",
    "first_seen_at",
    "last_seen_at",
    "created_at",
})


# ============================================================
# ROUTER
# ============================================================

router = APIRouter(
    prefix="/audits/{audit_id}/diagnostics",
    tags=["Diagnostics"],
)


# ============================================================
# REQUEST MODELS
# ============================================================

class DiagnosticStatusUpdateRequest(BaseModel):
    """Request body for updating diagnostic lifecycle status."""

    model_config = ConfigDict(
        extra="forbid",
    )

    status: str = Field(
        min_length=1,
        max_length=40,
        description="New diagnostic lifecycle status.",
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


def _validate_record_id(
    value: str,
    field_name: str,
) -> str:
    """Validate a diagnostic, page or resource identifier."""

    if (
        not isinstance(value, str)
        or not value.strip()
        or len(value.strip()) > 256
    ):
        raise HTTPException(
            status_code=422,
            detail=f"Invalid {field_name}.",
        )

    return value.strip()


def _validate_pagination(
    limit: int,
    offset: int,
) -> tuple[int, int]:
    """Validate pagination values."""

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


def _validate_status(value: str) -> str:
    """Normalize and validate a diagnostic lifecycle status."""

    normalized = value.strip().lower()

    if normalized not in VALID_STATUSES:
        raise HTTPException(
            status_code=422,
            detail=(
                "Unsupported diagnostic status. "
                f"Allowed values: {', '.join(sorted(VALID_STATUSES))}."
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
# DIAGNOSTIC REPOSITORY ACCESS
# ============================================================

@contextmanager
def _diagnostic_repository(
    archive: AuditArchive,
    audit_id: str,
) -> Iterator[tuple[Any, DiagnosticRepository]]:
    """
    Open an audit and its canonical diagnostics repository.

    Retrieval uses a read-only SQLite connection.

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
            DiagnosticRepository(store),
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
            "Diagnostic repository configuration error for audit %s.",
            normalized_id,
        )

        raise HTTPException(
            status_code=500,
            detail="The diagnostics database schema is unavailable or incompatible.",
        ) from exc

    except Exception as exc:

        LOGGER.exception(
            "Diagnostic repository operation failed for audit %s.",
            normalized_id,
        )

        raise HTTPException(
            status_code=500,
            detail="Unable to retrieve diagnostic data.",
        ) from exc

    finally:

        store.close()


# ============================================================
# RESPONSE HELPERS
# ============================================================

def _diagnostic_response(
    record: dict[str, Any],
) -> dict[str, Any]:
    """Return a diagnostic record without changing its meaning."""

    return dict(record)


def _summary_response(
    summary: dict[str, Any],
) -> dict[str, Any]:
    """Normalize diagnostic summary values."""

    return {
        "audit_id": summary.get("audit_id"),
        "total": summary.get("total", 0),
        "blocked": summary.get("blocked", 0),
        "partial": summary.get("partial", 0),
        "retryable": summary.get("retryable", 0),
        "by_severity": summary.get("by_severity", {}),
        "by_category": summary.get("by_category", {}),
        "by_stage": summary.get("by_stage", {}),
        "by_status": summary.get("by_status", {}),
        "by_outcome": summary.get("by_outcome", {}),
    }


# ============================================================
# LIST DIAGNOSTICS
# ============================================================

@router.get(
    "",
    name="list_diagnostics",
    summary="List audit diagnostics",
)
def list_diagnostics(
    audit_id: str,
    request: Request,
    severity: str | None = Query(
        default=None,
        max_length=40,
    ),
    category: str | None = Query(
        default=None,
        max_length=128,
    ),
    stage: str | None = Query(
        default=None,
        max_length=100,
    ),
    tracking_status: str | None = Query(
        default=None,
        alias="status",
        max_length=40,
    ),
    operation_outcome: str | None = Query(
        default=None,
        alias="outcome",
        max_length=80,
    ),
    source: str | None = Query(
        default=None,
        max_length=128,
    ),
    page_id: str | None = Query(
        default=None,
        max_length=256,
    ),
    resource_id: str | None = Query(
        default=None,
        max_length=256,
    ),
    url: str | None = Query(
        default=None,
        max_length=2048,
    ),
    blocked: bool | None = Query(
        default=None,
    ),
    partial: bool | None = Query(
        default=None,
    ),
    retryable: bool | None = Query(
        default=None,
    ),
    search: str | None = Query(
        default=None,
        max_length=500,
    ),
    sort_by: str = Query(
        default="first_seen_at",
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
    List diagnostics with filtering and pagination.

    Supported filters:
    - severity
    - category
    - stage
    - status
    - outcome
    - source
    - page_id
    - resource_id
    - url
    - blocked
    - partial
    - retryable
    - search
    """

    normalized_id = _validate_audit_id(
        audit_id
    )

    limit, offset = _validate_pagination(
        limit,
        offset,
    )

    tracking_status = (
        _validate_status(tracking_status)
        if tracking_status is not None
        else None
    )

    if page_id is not None:
        page_id = _validate_record_id(
            page_id,
            "page_id",
        )

    if resource_id is not None:
        resource_id = _validate_record_id(
            resource_id,
            "resource_id",
        )

    normalized_search = (
        search.strip()
        if search
        else None
    )

    severity = severity.strip().lower() if severity else None
    category = category.strip() if category else None
    stage = stage.strip() if stage else None
    source = source.strip() if source else None
    operation_outcome = (
        operation_outcome.strip().lower()
        if operation_outcome
        else None
    )
    url = url.strip() if url else None

    normalized_order = sort_order.lower()

    filters = {
        "severity": severity,
        "category": category,
        "stage": stage,
        "status": tracking_status,
        "operation_outcome": operation_outcome,
        "source": source,
        "page_id": page_id,
        "resource_id": resource_id,
        "url": url,
        "blocked": blocked,
        "partial": partial,
        "retryable": retryable,
        "search": normalized_search,
    }

    with _diagnostic_repository(
        _get_archive(request),
        normalized_id,
    ) as (_, repository):

        columns = repository._table_columns()

        if sort_by not in columns or sort_by not in SORT_COLUMNS:
            raise HTTPException(
                status_code=422,
                detail=(
                    "Unsupported diagnostic sort column. "
                    f"Allowed values: {', '.join(sorted(columns.intersection(SORT_COLUMNS)))}."
                ),
            )

        total = repository.count_diagnostics(
            normalized_id,
            **filters,
        )

        records = repository.list_diagnostics(
            normalized_id,
            **filters,
            sort_by=sort_by,
            sort_order=normalized_order,
            limit=limit,
            offset=offset,
        )

    items = [
        _diagnostic_response(record)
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
# DIAGNOSTIC SUMMARY
# ============================================================

@router.get(
    "/summary",
    name="get_diagnostic_summary",
    summary="Retrieve diagnostic summary statistics",
)
def get_diagnostic_summary(
    audit_id: str,
    request: Request,
) -> dict[str, Any]:
    """
    Return diagnostic counts grouped by severity,
    category, stage, status and operation outcome.

    Also returns blocked, partial and retryable counts.
    """

    normalized_id = _validate_audit_id(
        audit_id
    )

    with _diagnostic_repository(
        _get_archive(request),
        normalized_id,
    ) as (_, repository):

        summary = repository.get_diagnostic_summary(
            normalized_id
        )

    return _summary_response(
        summary
    )


# ============================================================
# DIAGNOSTICS BY PAGE
# ============================================================

@router.get(
    "/by-page/{page_id}",
    name="get_diagnostics_by_page",
    summary="Retrieve diagnostics associated with a page",
)
def get_diagnostics_by_page(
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
    """Retrieve diagnostics associated with a specific page."""

    normalized_id = _validate_audit_id(
        audit_id
    )

    normalized_page_id = _validate_record_id(
        page_id,
        "page_id",
    )

    limit, offset = _validate_pagination(
        limit,
        offset,
    )

    with _diagnostic_repository(
        _get_archive(request),
        normalized_id,
    ) as (_, repository):

        total = repository.count_diagnostics(
            normalized_id,
            page_id=normalized_page_id,
        )

        records = repository.get_diagnostics_by_page(
            normalized_id,
            normalized_page_id,
            limit=limit,
            offset=offset,
        )

    items = [
        _diagnostic_response(record)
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
# DIAGNOSTICS BY RESOURCE
# ============================================================

@router.get(
    "/by-resource/{resource_id}",
    name="get_diagnostics_by_resource",
    summary="Retrieve diagnostics associated with a resource",
)
def get_diagnostics_by_resource(
    audit_id: str,
    resource_id: str,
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
    """Retrieve diagnostics associated with a specific resource."""

    normalized_id = _validate_audit_id(
        audit_id
    )

    normalized_resource_id = _validate_record_id(
        resource_id,
        "resource_id",
    )

    limit, offset = _validate_pagination(
        limit,
        offset,
    )

    with _diagnostic_repository(
        _get_archive(request),
        normalized_id,
    ) as (_, repository):

        total = repository.count_diagnostics(
            normalized_id,
            resource_id=normalized_resource_id,
        )

        records = repository.get_diagnostics_by_resource(
            normalized_id,
            normalized_resource_id,
            limit=limit,
            offset=offset,
        )

    items = [
        _diagnostic_response(record)
        for record in records
    ]

    return {
        "audit_id": normalized_id,
        "resource_id": normalized_resource_id,
        "items": items,
        "total": total,
        "limit": limit,
        "offset": offset,
        "has_more": offset + len(items) < total,
    }


# ============================================================
# INDIVIDUAL DIAGNOSTIC
# ============================================================

@router.get(
    "/{diagnostic_id}",
    name="get_diagnostic",
    summary="Retrieve an individual diagnostic",
)
def get_diagnostic(
    audit_id: str,
    diagnostic_id: str,
    request: Request,
) -> dict[str, Any]:
    """Retrieve one diagnostic belonging to the requested audit."""

    normalized_id = _validate_audit_id(
        audit_id
    )

    normalized_diagnostic_id = _validate_record_id(
        diagnostic_id,
        "diagnostic_id",
    )

    with _diagnostic_repository(
        _get_archive(request),
        normalized_id,
    ) as (_, repository):

        record = repository.get_diagnostic(
            normalized_diagnostic_id,
            audit_id=normalized_id,
        )

        if record is None:
            raise HTTPException(
                status_code=404,
                detail=(
                    f"Diagnostic '{normalized_diagnostic_id}' "
                    "was not found."
                ),
            )

    return {
        "audit_id": normalized_id,
        "diagnostic": _diagnostic_response(record),
    }


# ============================================================
# UPDATE DIAGNOSTIC STATUS
# ============================================================

@router.patch(
    "/{diagnostic_id}/status",
    name="update_diagnostic_status",
    summary="Update diagnostic lifecycle status",
)
def update_diagnostic_status(
    audit_id: str,
    diagnostic_id: str,
    payload: DiagnosticStatusUpdateRequest,
    request: Request,
) -> dict[str, Any]:
    """
    Update diagnostic lifecycle status.

    Allowed values:
    - open
    - resolved
    - ignored
    - acknowledged

    This operation does not change diagnostic severity,
    category, stage, evidence or operation outcome.
    """

    normalized_id = _validate_audit_id(
        audit_id
    )

    normalized_diagnostic_id = _validate_record_id(
        diagnostic_id,
        "diagnostic_id",
    )

    new_status = _validate_status(
        payload.status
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

            repository = DiagnosticRepository(
                store
            )

            updated = repository.update_status(
                normalized_diagnostic_id,
                audit_id=normalized_id,
                status=new_status,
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
            detail=(
                f"Diagnostic '{normalized_diagnostic_id}' "
                "was not found."
            ),
        ) from exc

    except ValueError as exc:

        raise HTTPException(
            status_code=422,
            detail=str(exc),
        ) from exc

    except InvalidAuditError as exc:

        raise HTTPException(
            status_code=404,
            detail="The requested audit is invalid.",
        ) from exc

    except AuditArchiveError as exc:

        LOGGER.exception(
            "Unable to update diagnostic status."
        )

        raise HTTPException(
            status_code=500,
            detail="Unable to update diagnostic status.",
        ) from exc

    except Exception as exc:

        LOGGER.exception(
            "Diagnostic status update failed for %s.",
            normalized_diagnostic_id,
        )

        raise HTTPException(
            status_code=500,
            detail="Unable to update diagnostic status.",
        ) from exc

    return {
        "message": "Diagnostic status updated successfully.",
        "audit_id": normalized_id,
        "diagnostic": _diagnostic_response(updated),
    }


# ============================================================
# PUBLIC EXPORTS
# ============================================================

__all__ = [
    "router",
    "DiagnosticStatusUpdateRequest",
    "list_diagnostics",
    "get_diagnostic_summary",
    "get_diagnostics_by_page",
    "get_diagnostics_by_resource",
    "get_diagnostic",
    "update_diagnostic_status",
]
