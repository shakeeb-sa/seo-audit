
"""
SEO Auditor - Page API Routes.

Responsibilities:
- List pages belonging to an audit.
- Filter and paginate page records.
- Search and sort pages safely.
- Retrieve individual page details.
- Retrieve complete canonical page profiles.
- Retrieve extracted content and metadata.
- Serve original source HTML evidence.
- Serve rendered HTML evidence.
- Prevent evidence access outside the audit archive.

Storage contracts:
- AuditArchive resolves audit archives and evidence paths.
- SQLiteStore provides read-only database access.
- PageRepository provides canonical page queries.
- SQLite remains the authoritative structured page store.

The route layer does not perform crawling or extraction.

Python: 3.11+
"""

from __future__ import annotations

import logging

from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator

from fastapi import (
    APIRouter,
    HTTPException,
    Query,
    Request,
)
from fastapi.responses import FileResponse

from storage.audit_archive import (
    AuditArchive,
    AuditArchiveError,
    AuditNotFoundError,
    InvalidArchivePathError,
    InvalidAuditError,
)
from storage.repositories.pages import PageRepository


# ============================================================
# CONSTANTS
# ============================================================

LOGGER = logging.getLogger(__name__)

DEFAULT_PAGE_SIZE = 50
MAX_PAGE_SIZE = 1000

DEFAULT_SORT_BY = "requested_url"
DEFAULT_SORT_ORDER = "asc"

ALLOWED_SORT_COLUMNS = frozenset({
    "requested_url",
    "normalized_url",
    "final_url",
    "canonical_url",
    "page_type",
    "http_status",
    "depth",
    "is_indexable",
    "word_count",
    "response_time_ms",
    "created_at",
    "updated_at",
    "first_seen_at",
    "fetched_at",
    "page_id",
})

HTML_EVIDENCE_FIELDS = {
    "source": "source_html_path",
    "rendered": "rendered_html_path",
}


# ============================================================
# ROUTER
# ============================================================

router = APIRouter(
    prefix="/audits/{audit_id}/pages",
    tags=["Pages"],
)


# ============================================================
# AUDIT IDENTIFIER VALIDATION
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


# ============================================================
# APPLICATION ARCHIVE ACCESS
# ============================================================

def _get_archive(request: Request) -> AuditArchive:
    """Return the canonical application audit archive."""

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
# READ-ONLY PAGE REPOSITORY
# ============================================================

@contextmanager
def _page_repository(
    archive: AuditArchive,
    audit_id: str,
) -> Iterator[tuple[Any, PageRepository]]:
    """
    Open an audit and its page repository.

    The SQLite database is opened in read-only mode.

    The store is always closed when the operation finishes.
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
            PageRepository(store),
        )

    except HTTPException:
        raise

    except Exception as exc:

        LOGGER.exception(
            "Page repository operation failed for audit %s.",
            normalized_id,
        )

        raise HTTPException(
            status_code=500,
            detail="Unable to retrieve page data.",
        ) from exc

    finally:

        store.close()


# ============================================================
# PAGE RESPONSE HELPERS
# ============================================================

def _expand_page_record(
    record: dict[str, Any],
) -> dict[str, Any]:
    """
    Merge the general JSON payload into the page record.

    The canonical database columns take precedence over
    duplicate values inside payload_json.
    """

    result = dict(record)

    payload = result.pop(
        "payload",
        None,
    )

    if isinstance(payload, dict):

        for key, value in payload.items():
            result.setdefault(
                key,
                value,
            )

    return result


def _page_summary(
    record: dict[str, Any],
) -> dict[str, Any]:
    """
    Return the compact page representation used by listings.

    Large extraction payloads and HTML evidence are not
    included in page-list responses.
    """

    fields = (
        "page_id",
        "audit_id",
        "requested_url",
        "normalized_url",
        "final_url",
        "canonical_url",
        "page_type",
        "page_type_confidence",
        "http_status",
        "content_type",
        "response_bytes",
        "response_time_ms",
        "depth",
        "indexability",
        "is_indexable",
        "canonical_state",
        "extraction_state",
        "title",
        "meta_description",
        "h1",
        "word_count",
        "first_seen_at",
        "fetched_at",
        "created_at",
        "updated_at",
    )

    return {
        key: record.get(key)
        for key in fields
    }


# ============================================================
# PAGE LISTING
# ============================================================

@router.get(
    "",
    name="list_pages",
    summary="List pages belonging to an audit",
)
def list_pages(
    audit_id: str,
    request: Request,
    page_type: str | None = Query(
        default=None,
        max_length=80,
    ),
    http_status: int | None = Query(
        default=None,
        ge=100,
        le=599,
    ),
    indexable: bool | None = Query(
        default=None,
    ),
    depth: int | None = Query(
        default=None,
        ge=0,
    ),
    search: str | None = Query(
        default=None,
        max_length=500,
    ),
    sort_by: str = Query(
        default=DEFAULT_SORT_BY,
        max_length=80,
    ),
    sort_order: str = Query(
        default=DEFAULT_SORT_ORDER,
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
    List audit pages with filtering and pagination.

    Supported filters:
    - page_type
    - http_status
    - indexable
    - depth
    - search

    Search covers URL and title columns supported by
    PageRepository.

    Sorting is restricted to known database columns.
    """

    normalized_id = _validate_audit_id(
        audit_id
    )

    if sort_by not in ALLOWED_SORT_COLUMNS:
        raise HTTPException(
            status_code=422,
            detail=(
                "Unsupported sort_by value. "
                f"Allowed values: {', '.join(sorted(ALLOWED_SORT_COLUMNS))}"
            ),
        )

    normalized_order = sort_order.lower()

    if normalized_order not in {"asc", "desc"}:
        raise HTTPException(
            status_code=422,
            detail="sort_order must be 'asc' or 'desc'.",
        )

    normalized_page_type = (
        page_type.strip().lower()
        if page_type
        else None
    )

    normalized_search = (
        search.strip()
        if search
        else None
    )

    with _page_repository(
        _get_archive(request),
        normalized_id,
    ) as (_, repository):

        filters = {
            "page_type": normalized_page_type,
            "http_status": http_status,
            "indexable": indexable,
            "depth": depth,
            "search": normalized_search,
        }

        try:

            total = repository.count_pages(
                normalized_id,
                **filters,
            )

            records = repository.list_pages(
                normalized_id,
                **filters,
                sort_by=sort_by,
                sort_order=normalized_order,
                limit=limit,
                offset=offset,
            )

        except ValueError as exc:

            raise HTTPException(
                status_code=422,
                detail=str(exc),
            ) from exc

        items = [
            _page_summary(record)
            for record in records
        ]

    return {
        "audit_id": normalized_id,
        "items": items,
        "total": total,
        "limit": limit,
        "offset": offset,
        "has_more": offset + len(items) < total,
        "filters": {
            "page_type": normalized_page_type,
            "http_status": http_status,
            "indexable": indexable,
            "depth": depth,
            "search": normalized_search,
        },
        "sorting": {
            "sort_by": sort_by,
            "sort_order": normalized_order,
        },
    }


# ============================================================
# INDIVIDUAL PAGE DETAIL
# ============================================================

@router.get(
    "/{page_id}",
    name="get_page",
    summary="Retrieve an individual page",
)
def get_page(
    audit_id: str,
    page_id: str,
    request: Request,
) -> dict[str, Any]:
    """Retrieve one page belonging to the requested audit."""

    normalized_id = _validate_audit_id(
        audit_id
    )

    if not isinstance(page_id, str) or not page_id.strip():
        raise HTTPException(
            status_code=422,
            detail="page_id is required.",
        )

    with _page_repository(
        _get_archive(request),
        normalized_id,
    ) as (_, repository):

        record = repository.get_page(
            page_id.strip(),
            audit_id=normalized_id,
        )

        if record is None:
            raise HTTPException(
                status_code=404,
                detail=f"Page '{page_id}' was not found.",
            )

    return {
        "audit_id": normalized_id,
        "page": _expand_page_record(record),
    }


# ============================================================
# COMPLETE PAGE PROFILE
# ============================================================

@router.get(
    "/{page_id}/profile",
    name="get_page_profile",
    summary="Retrieve the complete page profile",
)
def get_page_profile(
    audit_id: str,
    page_id: str,
    request: Request,
) -> dict[str, Any]:
    """
    Retrieve the complete canonical page profile.

    Includes structured extraction information and
    preserved page-level metadata.
    """

    normalized_id = _validate_audit_id(
        audit_id
    )

    if not isinstance(page_id, str) or not page_id.strip():
        raise HTTPException(
            status_code=422,
            detail="page_id is required.",
        )

    with _page_repository(
        _get_archive(request),
        normalized_id,
    ) as (_, repository):

        record = repository.get_page_profile(
            normalized_id,
            page_id.strip(),
        )

        if record is None:
            raise HTTPException(
                status_code=404,
                detail=f"Page '{page_id}' was not found.",
            )

    return {
        "audit_id": normalized_id,
        "page_id": page_id,
        "profile": _expand_page_record(record),
    }


# ============================================================
# EXTRACTED PAGE CONTENT
# ============================================================

@router.get(
    "/{page_id}/content",
    name="get_page_content",
    summary="Retrieve extracted page content",
)
def get_page_content(
    audit_id: str,
    page_id: str,
    request: Request,
) -> dict[str, Any]:
    """
    Retrieve content-related information for a page.

    Content is read from the canonical page record and
    its preserved JSON payload.

    Large HTML evidence files are served separately.
    """

    normalized_id = _validate_audit_id(
        audit_id
    )

    if not isinstance(page_id, str) or not page_id.strip():
        raise HTTPException(
            status_code=422,
            detail="page_id is required.",
        )

    with _page_repository(
        _get_archive(request),
        normalized_id,
    ) as (_, repository):

        record = repository.get_page_profile(
            normalized_id,
            page_id.strip(),
        )

        if record is None:
            raise HTTPException(
                status_code=404,
                detail=f"Page '{page_id}' was not found.",
            )

    page = _expand_page_record(record)

    content_fields = (
        "title",
        "meta_description",
        "h1",
        "word_count",
        "content_snapshot",
        "content_references",
        "extracted_content_path",
        "extraction_results",
        "extraction_summary",
        "source_results",
        "rendered_results",
        "extraction_state",
        "extraction_states",
        "diagnostics",
    )

    content = {
        key: page[key]
        for key in content_fields
        if key in page
    }

    return {
        "audit_id": normalized_id,
        "page_id": page_id,
        "requested_url": page.get("requested_url"),
        "content": content,
    }


# ============================================================
# HTML EVIDENCE
# ============================================================

def _resolve_html_evidence(
    archive: AuditArchive,
    audit_id: str,
    page: dict[str, Any],
    kind: str,
) -> Path:
    """
    Resolve an HTML evidence file securely.

    AuditArchive.evidence_path rejects absolute paths,
    parent traversal and paths escaping the audit folder.
    """

    field_name = HTML_EVIDENCE_FIELDS[kind]

    relative_path = page.get(
        field_name
    )

    if not relative_path:

        raise HTTPException(
            status_code=404,
            detail=f"{kind.capitalize()} HTML evidence is unavailable.",
        )

    try:

        evidence_path = archive.evidence_path(
            audit_id,
            relative_path,
        )

    except InvalidArchivePathError as exc:

        LOGGER.error(
            "Unsafe HTML evidence path for audit %s.",
            audit_id,
        )

        raise HTTPException(
            status_code=500,
            detail="The stored HTML evidence path is invalid.",
        ) from exc

    except AuditArchiveError as exc:

        LOGGER.exception(
            "Unable to resolve HTML evidence."
        )

        raise HTTPException(
            status_code=500,
            detail="Unable to resolve HTML evidence.",
        ) from exc

    if not evidence_path.is_file():
        raise HTTPException(
            status_code=404,
            detail=f"{kind.capitalize()} HTML evidence file was not found.",
        )

    return evidence_path


@router.get(
    "/{page_id}/html/{kind}",
    name="get_page_html_evidence",
    summary="Retrieve source or rendered HTML evidence",
)
def get_page_html_evidence(
    audit_id: str,
    page_id: str,
    kind: str,
    request: Request,
) -> FileResponse:
    """
    Serve stored HTML evidence.

    Supported kinds:
    - source
    - rendered

    Files are served inline as HTML.

    The endpoint never accepts a filesystem path from the
    request. It only uses evidence paths stored on the page.
    """

    normalized_id = _validate_audit_id(
        audit_id
    )

    normalized_kind = kind.strip().lower()

    if normalized_kind not in HTML_EVIDENCE_FIELDS:
        raise HTTPException(
            status_code=422,
            detail="kind must be either 'source' or 'rendered'.",
        )

    if not isinstance(page_id, str) or not page_id.strip():
        raise HTTPException(
            status_code=422,
            detail="page_id is required.",
        )

    archive = _get_archive(request)

    with _page_repository(
        archive,
        normalized_id,
    ) as (_, repository):

        record = repository.get_page(
            page_id.strip(),
            audit_id=normalized_id,
        )

        if record is None:
            raise HTTPException(
                status_code=404,
                detail=f"Page '{page_id}' was not found.",
            )

        page = _expand_page_record(
            record
        )

        evidence_path = _resolve_html_evidence(
            archive,
            normalized_id,
            page,
            normalized_kind,
        )

    return FileResponse(
        path=evidence_path,
        media_type="text/html",
        filename=evidence_path.name,
        content_disposition_type="inline",
        headers={
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "private, no-cache",
        },
    )


# ============================================================
# PUBLIC EXPORTS
# ============================================================

__all__ = [
    "router",
    "list_pages",
    "get_page",
    "get_page_profile",
    "get_page_content",
    "get_page_html_evidence",
]
