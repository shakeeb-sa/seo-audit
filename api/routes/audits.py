
"""
SEO Auditor - Audit API Routes.

Responsibilities:
- List saved audits.
- Create new audit archives and SQLite records.
- Open existing audits.
- Start audit execution through the application services.
- Cancel running audits through the task manager.
- Reopen previously saved audits.
- Apply pagination and filtering to audit listings.
- Return consistent API responses and HTTP errors.

Storage contracts:
- AuditArchive manages audit directories and manifests.
- AuditRepository manages structured audit records.
- SQLite is the authoritative structured data store.
- AuditService orchestrates audit lifecycle operations.
- TaskManager manages in-process background execution.

The route layer does not implement crawling itself.

Python: 3.11+
"""

from __future__ import annotations

import inspect
import logging

from datetime import datetime, timezone
from typing import Any

from fastapi import (
    APIRouter,
    HTTPException,
    Query,
    Request,
    status,
)
from pydantic import BaseModel, ConfigDict, Field

from storage.audit_archive import (
    AuditArchiveError,
    AuditAlreadyExistsError,
    AuditArchive,
    AuditNotFoundError,
    InvalidAuditError,
)
from storage.repositories.audits import AuditRepository


# ============================================================
# CONSTANTS
# ============================================================

LOGGER = logging.getLogger(__name__)

DEFAULT_PAGE_SIZE = 50
MAX_PAGE_SIZE = 1000

SERVICE_AUDIT = "audit_service"
SERVICE_TASK_MANAGER = "task_manager"

AUDIT_STATUSES = frozenset({
    "created",
    "queued",
    "pending",
    "running",
    "crawling",
    "analyzing",
    "completed",
    "failed",
    "cancelled",
    "paused",
})


# ============================================================
# ROUTER
# ============================================================

router = APIRouter(
    prefix="/audits",
    tags=["Audits"],
)


# ============================================================
# REQUEST MODELS
# ============================================================

class AuditCreateRequest(BaseModel):
    """Request body for creating an audit."""

    model_config = ConfigDict(
        extra="forbid",
    )

    target: str = Field(
        min_length=1,
        max_length=2048,
        description="Target website URL.",
    )

    configuration: dict[str, Any] = Field(
        default_factory=dict,
        description="Audit configuration.",
    )

    metadata: dict[str, Any] = Field(
        default_factory=dict,
        description="Optional audit metadata.",
    )


class AuditStartRequest(BaseModel):
    """Request body for starting an audit."""

    model_config = ConfigDict(
        extra="forbid",
    )

    options: dict[str, Any] = Field(
        default_factory=dict,
        description="Optional execution options.",
    )


# ============================================================
# INTERNAL VALIDATION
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


def _utc_now() -> str:
    """Return an ISO 8601 UTC timestamp."""

    return (
        datetime.now(timezone.utc)
        .isoformat()
        .replace("+00:00", "Z")
    )


# ============================================================
# APPLICATION STATE
# ============================================================

def _get_archive(request: Request) -> AuditArchive:
    """Resolve the canonical application audit archive."""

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


def _get_registered_service(
    request: Request,
    service_name: str,
) -> Any:
    """Resolve an application-scoped registered service."""

    services = getattr(
        request.app.state,
        "services",
        None,
    )

    if not isinstance(services, dict):
        raise HTTPException(
            status_code=503,
            detail="The application service registry is unavailable.",
        )

    service = services.get(service_name)

    if service is None:
        raise HTTPException(
            status_code=503,
            detail=f"The '{service_name}' service is unavailable.",
        )

    return service


def _get_optional_service(
    request: Request,
    service_name: str,
) -> Any | None:
    """Resolve an optional registered application service."""

    services = getattr(
        request.app.state,
        "services",
        None,
    )

    if not isinstance(services, dict):
        return None

    return services.get(service_name)


# ============================================================
# DATABASE ACCESS
# ============================================================

def _load_audit_record(
    archive: AuditArchive,
    audit_id: str,
) -> tuple[Any, dict[str, Any]]:
    """
    Open an audit and retrieve its canonical SQLite record.

    Returns:
        (archive_entry, database_record)
    """

    try:

        entry = archive.open_audit(
            audit_id
        )

        store = archive.open_store(
            audit_id,
            readonly=True,
        )

        try:

            repository = AuditRepository(
                store
            )

            record = repository.get_audit(
                audit_id
            )

        finally:

            store.close()

    except AuditNotFoundError as exc:

        raise HTTPException(
            status_code=404,
            detail=f"Audit '{audit_id}' was not found.",
        ) from exc

    except AuditArchiveError as exc:

        LOGGER.exception(
            "Unable to open audit %s.",
            audit_id,
        )

        raise HTTPException(
            status_code=500,
            detail="Unable to open the audit archive.",
        ) from exc

    except Exception as exc:

        LOGGER.exception(
            "Unable to retrieve audit database record %s.",
            audit_id,
        )

        raise HTTPException(
            status_code=500,
            detail="Unable to retrieve the audit record.",
        ) from exc

    if record is None:

        raise HTTPException(
            status_code=404,
            detail=(
                f"Audit '{audit_id}' exists in the archive "
                "but has no corresponding database record."
            ),
        )

    return entry, record


def _audit_response(
    entry: Any,
    record: dict[str, Any],
    *,
    include_manifest: bool = False,
) -> dict[str, Any]:
    """Build a consistent audit API response."""

    response = {
        "audit_id": record.get("audit_id"),
        "target": record.get("target"),
        "normalized_site": record.get("normalized_site"),
        "status": record.get("status"),
        "created_at": record.get("created_at"),
        "started_at": record.get("started_at"),
        "completed_at": record.get("completed_at"),
        "updated_at": record.get("updated_at"),
        "configuration": record.get("configuration", {}),
        "coverage": record.get("coverage", {}),
        "metadata": record.get("metadata", {}),
        "archived": entry.is_archived,
        "database": entry.database_path.name,
    }

    if include_manifest:
        response["manifest"] = entry.manifest

    return response


def _validate_audit_exists(
    archive: AuditArchive,
    audit_id: str,
) -> tuple[Any, dict[str, Any]]:
    """Validate and return an existing audit."""

    return _load_audit_record(
        archive,
        _validate_audit_id(audit_id),
    )


# ============================================================
# SERVICE OPERATION ADAPTER
# ============================================================

async def _invoke_service_operation(
    service: Any,
    method_names: tuple[str, ...],
    *,
    audit_id: str,
    options: dict[str, Any] | None = None,
    target: str | None = None,
    configuration: dict[str, Any] | None = None,
) -> Any:
    """
    Invoke a supported service operation.

    Only arguments accepted by the actual method signature
    are passed.

    Supports both synchronous and asynchronous service methods.
    """

    method = None

    for method_name in method_names:

        candidate = getattr(
            service,
            method_name,
            None,
        )

        if callable(candidate):
            method = candidate
            break

    if method is None:
        raise HTTPException(
            status_code=503,
            detail=(
                "The required application operation is not "
                f"implemented. Expected one of: {', '.join(method_names)}."
            ),
        )

    available_arguments = {
        "audit_id": audit_id,
        "task_id": audit_id,
        "options": options or {},
        "configuration": configuration or {},
        "target": target,
    }

    try:

        signature = inspect.signature(
            method
        )

        parameters = signature.parameters

        accepts_kwargs = any(
            parameter.kind == inspect.Parameter.VAR_KEYWORD
            for parameter in parameters.values()
        )

        if accepts_kwargs:

            kwargs = {
                key: value
                for key, value in available_arguments.items()
                if value is not None
            }

        else:

            kwargs = {
                key: value
                for key, value in available_arguments.items()
                if key in parameters and value is not None
            }

            missing_required = [
                parameter.name
                for parameter in parameters.values()
                if parameter.default is inspect.Parameter.empty
                and parameter.kind in {
                    inspect.Parameter.POSITIONAL_OR_KEYWORD,
                    inspect.Parameter.KEYWORD_ONLY,
                }
                and parameter.name not in kwargs
            ]

            if missing_required:
                raise HTTPException(
                    status_code=503,
                    detail=(
                        "The registered service method has "
                        "an incompatible signature. Missing: "
                        + ", ".join(missing_required)
                    ),
                )

        result = method(
            **kwargs
        )

        if inspect.isawaitable(result):
            result = await result

        return result

    except HTTPException:
        raise

    except Exception as exc:

        LOGGER.exception(
            "Audit service operation failed: %s.",
            method.__name__,
        )

        raise HTTPException(
            status_code=500,
            detail="The requested audit operation failed.",
        ) from exc


# ============================================================
# EVENT NOTIFICATION
# ============================================================

def _publish_status_event(
    request: Request,
    audit_id: str,
    event: str,
    status_value: str,
) -> None:
    """Publish an optional lifecycle event to the SSE broker."""

    broker = getattr(
        request.app.state,
        "event_broker",
        None,
    )

    if broker is None:
        return

    publish = getattr(
        broker,
        "publish",
        None,
    )

    if not callable(publish):
        return

    try:

        publish(
            audit_id,
            event,
            {
                "status": status_value,
            },
        )

    except Exception:

        # Event notification must not undo a successful
        # audit lifecycle operation.

        LOGGER.exception(
            "Unable to publish audit lifecycle event."
        )


# ============================================================
# LIST AUDITS
# ============================================================

@router.get(
    "",
    name="list_audits",
    summary="List saved audits",
)
def list_audits(
    request: Request,
    status_filter: str | None = Query(
        default=None,
        alias="status",
        max_length=40,
    ),
    search: str | None = Query(
        default=None,
        max_length=255,
    ),
    include_archived: bool = True,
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
    List saved audits with filtering and pagination.

    The SQLite audit record is used as the canonical source
    of structured audit data.

    The archive manifest supplies archive-specific metadata.
    """

    limit, offset = _validate_pagination(
        limit,
        offset,
    )

    if status_filter is not None:

        status_filter = status_filter.strip().lower()

        if status_filter not in AUDIT_STATUSES:
            raise HTTPException(
                status_code=422,
                detail="Unsupported audit status.",
            )

    archive = _get_archive(request)

    try:

        entries = archive.list_audits(
            include_archived=include_archived,
        )

    except Exception as exc:

        LOGGER.exception(
            "Unable to list audit archives."
        )

        raise HTTPException(
            status_code=500,
            detail="Unable to list saved audits.",
        ) from exc

    results: list[dict[str, Any]] = []

    search_term = (
        search.strip().casefold()
        if search
        else None
    )

    for entry in entries:

        try:

            _, record = _load_audit_record(
                archive,
                entry.audit_id,
            )

        except HTTPException as exc:

            # A damaged individual archive should not silently
            # become a valid audit record. Record the issue
            # and continue listing other valid archives.

            LOGGER.warning(
                "Skipping unavailable audit %s: %s",
                entry.audit_id,
                exc.detail,
            )

            continue

        if (
            status_filter is not None
            and str(record.get("status", "")).lower()
            != status_filter
        ):
            continue

        if search_term:

            searchable = " ".join(
                str(record.get(field, "") or "")
                for field in (
                    "target",
                    "normalized_site",
                    "audit_id",
                )
            ).casefold()

            if search_term not in searchable:
                continue

        results.append(
            _audit_response(
                entry,
                record,
            )
        )

    total = len(results)

    return {
        "items": results[offset:offset + limit],
        "total": total,
        "limit": limit,
        "offset": offset,
        "has_more": offset + limit < total,
    }


# ============================================================
# CREATE AUDIT
# ============================================================

@router.post(
    "",
    name="create_audit",
    summary="Create a new audit",
    status_code=status.HTTP_201_CREATED,
)
def create_audit(
    payload: AuditCreateRequest,
    request: Request,
) -> dict[str, Any]:
    """
    Create a new audit archive and canonical SQLite record.

    Creation steps:
    1. Validate the target through AuditArchive.
    2. Create the audit folder and manifest.
    3. Open the new SQLite database.
    4. Apply available schema migrations.
    5. Insert the canonical audit record.
    6. Return the newly created audit.
    """

    archive = _get_archive(request)

    try:

        entry = archive.create_audit(
            payload.target,
            audit_config=payload.configuration,
            metadata=payload.metadata,
        )

        store = archive.open_store(
            entry.audit_id,
            readonly=False,
        )

        try:

            store.apply_migrations()

            repository = AuditRepository(
                store
            )

            record = repository.create_audit(
                target=entry.target,
                configuration=payload.configuration,
                metadata=payload.metadata,
                audit_id=entry.audit_id,
                normalized_site=entry.manifest.get(
                    "normalized_site"
                ),
                status="created",
                app_version=archive.app_version,
                schema_version=max(
                    1,
                    archive.schema_version,
                ),
            )

        finally:

            store.close()

        return {
            "message": "Audit created successfully.",
            "audit": _audit_response(
                entry,
                record,
                include_manifest=True,
            ),
        }

    except HTTPException:
        raise

    except AuditAlreadyExistsError as exc:

        raise HTTPException(
            status_code=409,
            detail="An audit with this identifier already exists.",
        ) from exc

    except InvalidAuditError as exc:

        raise HTTPException(
            status_code=422,
            detail=str(exc),
        ) from exc

    except AuditArchiveError as exc:

        LOGGER.exception(
            "Audit archive creation failed."
        )

        raise HTTPException(
            status_code=500,
            detail="Unable to create the audit archive.",
        ) from exc

    except Exception as exc:

        LOGGER.exception(
            "Unexpected audit creation failure."
        )

        raise HTTPException(
            status_code=500,
            detail="Unable to create the audit.",
        ) from exc


# ============================================================
# OPEN AUDIT
# ============================================================

@router.get(
    "/{audit_id}",
    name="get_audit",
    summary="Open an existing audit",
)
def get_audit(
    audit_id: str,
    request: Request,
) -> dict[str, Any]:
    """Return an existing audit and its manifest metadata."""

    archive = _get_archive(request)

    entry, record = _validate_audit_exists(
        archive,
        audit_id,
    )

    return {
        "audit": _audit_response(
            entry,
            record,
            include_manifest=True,
        ),
    }


# ============================================================
# REOPEN AUDIT
# ============================================================

@router.post(
    "/{audit_id}/reopen",
    name="reopen_audit",
    summary="Reopen a saved audit",
)
async def reopen_audit(
    audit_id: str,
    request: Request,
) -> dict[str, Any]:
    """
    Reopen an existing saved audit.

    Reopening an audit does not automatically restart crawling
    or overwrite saved data.

    If AuditService exposes reopen_audit(), it is used to
    coordinate the application-level reopen operation.

    Otherwise, the saved archive and SQLite record are opened
    directly without changing the audit's lifecycle status.
    """

    normalized_id = _validate_audit_id(
        audit_id
    )

    archive = _get_archive(request)

    entry, record = _validate_audit_exists(
        archive,
        normalized_id,
    )

    audit_service = _get_optional_service(
        request,
        SERVICE_AUDIT,
    )

    if audit_service is not None:

        reopen_method = getattr(
            audit_service,
            "reopen_audit",
            None,
        )

        if callable(reopen_method):

            await _invoke_service_operation(
                audit_service,
                ("reopen_audit",),
                audit_id=normalized_id,
            )

            entry, record = _validate_audit_exists(
                archive,
                normalized_id,
            )

    return {
        "message": "Audit reopened successfully.",
        "audit": _audit_response(
            entry,
            record,
            include_manifest=True,
        ),
    }


# ============================================================
# START AUDIT
# ============================================================

@router.post(
    "/{audit_id}/start",
    name="start_audit",
    summary="Start audit execution",
    status_code=status.HTTP_202_ACCEPTED,
)
async def start_audit(
    audit_id: str,
    request: Request,
    payload: AuditStartRequest | None = None,
) -> dict[str, Any]:
    """
    Start an existing audit through application services.

    The route does not perform crawling itself.

    AuditService is preferred because it coordinates audit
    lifecycle operations. TaskManager is the fallback when
    the application exposes a start_task/start_audit method.
    """

    normalized_id = _validate_audit_id(
        audit_id
    )

    archive = _get_archive(request)

    entry, record = _validate_audit_exists(
        archive,
        normalized_id,
    )

    if entry.is_archived:
        raise HTTPException(
            status_code=409,
            detail="An archived audit cannot be started.",
        )

    current_status = str(
        record.get("status", "")
    ).lower()

    if current_status in {
        "running",
        "crawling",
        "analyzing",
        "queued",
        "pending",
    }:
        raise HTTPException(
            status_code=409,
            detail="The audit is already running or queued.",
        )

    options = (
        payload.options
        if payload is not None
        else {}
    )

    audit_service = _get_optional_service(
        request,
        SERVICE_AUDIT,
    )

    task_manager = _get_optional_service(
        request,
        SERVICE_TASK_MANAGER,
    )

    if audit_service is not None and callable(
        getattr(audit_service, "start_audit", None)
    ):

        result = await _invoke_service_operation(
            audit_service,
            ("start_audit",),
            audit_id=normalized_id,
            options=options,
            target=entry.target,
            configuration=record.get("configuration", {}),
        )

    elif task_manager is not None:

        result = await _invoke_service_operation(
            task_manager,
            (
                "start_audit",
                "start_task",
            ),
            audit_id=normalized_id,
            options=options,
            target=entry.target,
            configuration=record.get("configuration", {}),
        )

    else:

        raise HTTPException(
            status_code=503,
            detail=(
                "Audit execution is unavailable. "
                "Register an AuditService or TaskManager "
                "with a supported start operation."
            ),
        )

    _publish_status_event(
        request,
        normalized_id,
        "status",
        "queued",
    )

    return {
        "message": "Audit start request accepted.",
        "audit_id": normalized_id,
        "status": "queued",
        "result": result,
    }


# ============================================================
# CANCEL AUDIT
# ============================================================

@router.post(
    "/{audit_id}/cancel",
    name="cancel_audit",
    summary="Cancel a running audit",
)
async def cancel_audit(
    audit_id: str,
    request: Request,
) -> dict[str, Any]:
    """
    Request cancellation of a running audit.

    Cancellation is delegated to TaskManager so that the
    background worker can stop safely and preserve partial
    results and checkpoints.
    """

    normalized_id = _validate_audit_id(
        audit_id
    )

    archive = _get_archive(request)

    entry, record = _validate_audit_exists(
        archive,
        normalized_id,
    )

    current_status = str(
        record.get("status", "")
    ).lower()

    if current_status not in {
        "queued",
        "pending",
        "running",
        "crawling",
        "analyzing",
    }:
        raise HTTPException(
            status_code=409,
            detail=(
                "Only queued or running audits can be cancelled."
            ),
        )

    task_manager = _get_optional_service(
        request,
        SERVICE_TASK_MANAGER,
    )

    audit_service = _get_optional_service(
        request,
        SERVICE_AUDIT,
    )

    if task_manager is not None and any(
        callable(getattr(task_manager, name, None))
        for name in (
            "cancel_audit",
            "cancel_task",
            "cancel",
        )
    ):

        result = await _invoke_service_operation(
            task_manager,
            (
                "cancel_audit",
                "cancel_task",
                "cancel",
            ),
            audit_id=normalized_id,
        )

    elif audit_service is not None:

        result = await _invoke_service_operation(
            audit_service,
            ("cancel_audit",),
            audit_id=normalized_id,
        )

    else:

        raise HTTPException(
            status_code=503,
            detail=(
                "Audit cancellation is unavailable. "
                "Register a TaskManager with a supported "
                "cancellation operation."
            ),
        )

    _publish_status_event(
        request,
        normalized_id,
        "cancelled",
        "cancelled",
    )

    return {
        "message": "Audit cancellation request accepted.",
        "audit_id": normalized_id,
        "status": "cancellation_requested",
        "result": result,
    }


# ============================================================
# PUBLIC EXPORTS
# ============================================================

__all__ = [
    "router",
    "AuditCreateRequest",
    "AuditStartRequest",
    "list_audits",
    "create_audit",
    "get_audit",
    "reopen_audit",
    "start_audit",
    "cancel_audit",
]
