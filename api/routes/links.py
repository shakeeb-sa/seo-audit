
"""
SEO Auditor - Link API Routes.

Responsibilities:
- List individual link occurrences.
- Filter and paginate link records.
- Search URLs and anchor text.
- Retrieve individual link occurrences.
- Retrieve outbound links by source page.
- Retrieve inbound links by destination page.
- Retrieve individual anchor-text observations.
- Generate grouped anchor-text summaries.

Storage contracts:
- AuditArchive resolves audit archives.
- SQLiteStore provides read-only database access.
- LinkRepository provides canonical link queries.
- Repeated link occurrences remain separate records.

The route layer does not crawl destinations or independently
determine whether a destination is broken.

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

from storage.audit_archive import (
    AuditArchive,
    AuditArchiveError,
    AuditNotFoundError,
    InvalidAuditError,
)
from storage.repositories.links import LinkRepository


# ============================================================
# CONSTANTS
# ============================================================

LOGGER = logging.getLogger(__name__)

DEFAULT_PAGE_SIZE = 50
MAX_PAGE_SIZE = 1000

DEFAULT_SORT_BY = "occurrence_index"
DEFAULT_SORT_ORDER = "asc"

ALLOWED_SORT_COLUMNS = frozenset({
    "link_id",
    "source_page_id",
    "destination_page_id",
    "source_url",
    "destination_url",
    "normalized_destination_url",
    "anchor_text",
    "link_kind",
    "placement",
    "is_internal",
    "nofollow",
    "destination_status",
    "occurrence_index",
    "created_at",
})


# ============================================================
# ROUTER
# ============================================================

router = APIRouter(
    prefix="/audits/{audit_id}/links",
    tags=["Links"],
)


# ============================================================
# AUDIT AND PARAMETER VALIDATION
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


def _validate_page_id(page_id: str) -> str:
    """Validate a page identifier."""

    if (
        not isinstance(page_id, str)
        or not page_id.strip()
        or len(page_id.strip()) > 128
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
# READ-ONLY LINK REPOSITORY
# ============================================================

@contextmanager
def _link_repository(
    archive: AuditArchive,
    audit_id: str,
) -> Iterator[tuple[Any, LinkRepository]]:
    """
    Open an audit and its link repository.

    The SQLite database is opened in read-only mode.

    The store is always closed after the operation.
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
            LinkRepository(store),
        )

    except HTTPException:
        raise

    except ValueError as exc:

        raise HTTPException(
            status_code=422,
            detail=str(exc),
        ) from exc

    except Exception as exc:

        LOGGER.exception(
            "Link repository operation failed for audit %s.",
            normalized_id,
        )

        raise HTTPException(
            status_code=500,
            detail="Unable to retrieve link data.",
        ) from exc

    finally:

        store.close()


# ============================================================
# LINK RESPONSE HELPERS
# ============================================================

def _link_response(
    record: dict[str, Any],
) -> dict[str, Any]:
    """
    Return an individual link occurrence.

    JSON payload fields are retained because they can contain
    extraction evidence and additional link attributes.
    """

    return dict(record)


def _link_filters(
    *,
    source_page_id: str | None = None,
    destination_page_id: str | None = None,
    placement: str | None = None,
    destination_status: int | None = None,
    nofollow: bool | None = None,
    search: str | None = None,
) -> dict[str, Any]:
    """Build the shared repository filter arguments."""

    return {
        "source_page_id": source_page_id,
        "destination_page_id": destination_page_id,
        "placement": placement,
        "destination_status": destination_status,
        "nofollow": nofollow,
        "search": search,
    }


# ============================================================
# LIST LINKS
# ============================================================

@router.get(
    "",
    name="list_links",
    summary="List link occurrences",
)
def list_links(
    audit_id: str,
    request: Request,
    source_page_id: str | None = Query(
        default=None,
        max_length=128,
    ),
    destination_page_id: str | None = Query(
        default=None,
        max_length=128,
    ),
    placement: str | None = Query(
        default=None,
        max_length=80,
    ),
    destination_status: int | None = Query(
        default=None,
        ge=100,
        le=599,
    ),
    nofollow: bool | None = Query(
        default=None,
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
    Return filtered and paginated individual link records.

    Supported filters correspond to the actual LinkRepository
    and SQLite schema.

    Repeated links to the same destination remain separate
    link occurrences.
    """

    normalized_id = _validate_audit_id(
        audit_id
    )

    limit, offset = _validate_pagination(
        limit,
        offset,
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

    if source_page_id is not None:
        source_page_id = _validate_page_id(
            source_page_id
        )

    if destination_page_id is not None:
        destination_page_id = _validate_page_id(
            destination_page_id
        )

    if placement is not None:
        placement = placement.strip().lower()

        if not placement:
            raise HTTPException(
                status_code=422,
                detail="placement cannot be empty.",
            )

    normalized_search = (
        search.strip()
        if search
        else None
    )

    filters = _link_filters(
        source_page_id=source_page_id,
        destination_page_id=destination_page_id,
        placement=placement,
        destination_status=destination_status,
        nofollow=nofollow,
        search=normalized_search,
    )

    with _link_repository(
        _get_archive(request),
        normalized_id,
    ) as (_, repository):

        total = repository.count_links(
            normalized_id,
            **filters,
        )

        records = repository.list_links(
            normalized_id,
            **filters,
            sort_by=sort_by,
            sort_order=normalized_order,
            limit=limit,
            offset=offset,
        )

        items = [
            _link_response(record)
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
# OUTBOUND LINKS
# ============================================================

@router.get(
    "/by-source/{source_page_id}",
    name="get_outbound_links",
    summary="Retrieve outbound links for a page",
)
def get_outbound_links(
    audit_id: str,
    source_page_id: str,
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
    """Retrieve all link occurrences originating from a page."""

    normalized_id = _validate_audit_id(
        audit_id
    )

    normalized_page_id = _validate_page_id(
        source_page_id
    )

    limit, offset = _validate_pagination(
        limit,
        offset,
    )

    with _link_repository(
        _get_archive(request),
        normalized_id,
    ) as (_, repository):

        total = repository.count_links(
            normalized_id,
            source_page_id=normalized_page_id,
        )

        records = repository.get_links_by_source_page(
            normalized_id,
            normalized_page_id,
            limit=limit,
            offset=offset,
        )

    return {
        "audit_id": normalized_id,
        "source_page_id": normalized_page_id,
        "items": [
            _link_response(record)
            for record in records
        ],
        "total": total,
        "limit": limit,
        "offset": offset,
        "has_more": offset + len(records) < total,
    }


# ============================================================
# INBOUND LINKS
# ============================================================

@router.get(
    "/by-destination/{destination_page_id}",
    name="get_inbound_links",
    summary="Retrieve inbound links for a page",
)
def get_inbound_links(
    audit_id: str,
    destination_page_id: str,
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
    """Retrieve all link occurrences targeting a known page."""

    normalized_id = _validate_audit_id(
        audit_id
    )

    normalized_page_id = _validate_page_id(
        destination_page_id
    )

    limit, offset = _validate_pagination(
        limit,
        offset,
    )

    with _link_repository(
        _get_archive(request),
        normalized_id,
    ) as (_, repository):

        total = repository.count_links(
            normalized_id,
            destination_page_id=normalized_page_id,
        )

        records = repository.get_links_by_destination_page(
            normalized_id,
            normalized_page_id,
            limit=limit,
            offset=offset,
        )

    return {
        "audit_id": normalized_id,
        "destination_page_id": normalized_page_id,
        "items": [
            _link_response(record)
            for record in records
        ],
        "total": total,
        "limit": limit,
        "offset": offset,
        "has_more": offset + len(records) < total,
    }


# ============================================================
# ANCHOR TEXT OBSERVATIONS
# ============================================================

@router.get(
    "/anchors",
    name="get_anchor_texts",
    summary="Retrieve individual anchor-text observations",
)
def get_anchor_texts(
    audit_id: str,
    request: Request,
    destination_page_id: str | None = Query(
        default=None,
        max_length=128,
    ),
    destination_url: str | None = Query(
        default=None,
        max_length=2048,
    ),
    source_page_id: str | None = Query(
        default=None,
        max_length=128,
    ),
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
    """
    Retrieve individual anchor-text observations.

    At least one destination page, destination URL or source
    page identifier must be supplied.

    Repeated anchor text remains represented by individual
    link occurrences.
    """

    normalized_id = _validate_audit_id(
        audit_id
    )

    limit, offset = _validate_pagination(
        limit,
        offset,
    )

    if destination_page_id is not None:
        destination_page_id = _validate_page_id(
            destination_page_id
        )

    if source_page_id is not None:
        source_page_id = _validate_page_id(
            source_page_id
        )

    if destination_url is not None:
        destination_url = destination_url.strip()

        if not destination_url:
            raise HTTPException(
                status_code=422,
                detail="destination_url cannot be empty.",
            )

    if not any((
        destination_page_id,
        destination_url,
        source_page_id,
    )):
        raise HTTPException(
            status_code=422,
            detail=(
                "Provide destination_page_id, "
                "destination_url or source_page_id."
            ),
        )

    with _link_repository(
        _get_archive(request),
        normalized_id,
    ) as (_, repository):

        records = repository.get_anchor_texts(
            normalized_id,
            destination_page_id=destination_page_id,
            destination_url=destination_url,
            source_page_id=source_page_id,
            limit=limit,
            offset=offset,
        )

    return {
        "audit_id": normalized_id,
        "items": [
            _link_response(record)
            for record in records
        ],
        "total_returned": len(records),
        "limit": limit,
        "offset": offset,
        "filters": {
            "destination_page_id": destination_page_id,
            "destination_url": destination_url,
            "source_page_id": source_page_id,
        },
    }


# ============================================================
# ANCHOR TEXT SUMMARY
# ============================================================

@router.get(
    "/anchors/summary",
    name="get_anchor_text_summary",
    summary="Retrieve grouped anchor-text statistics",
)
def get_anchor_text_summary(
    audit_id: str,
    request: Request,
    destination_page_id: str | None = Query(
        default=None,
        max_length=128,
    ),
    destination_url: str | None = Query(
        default=None,
        max_length=2048,
    ),
) -> dict[str, Any]:
    """
    Return grouped anchor-text statistics.

    The repository groups repeated anchor values and reports:
    - Occurrence count.
    - Number of distinct source pages.
    - Number of distinct destinations.
    - Source page identifiers.
    - Destination URLs.

    An optional destination page or URL limits the summary.
    """

    normalized_id = _validate_audit_id(
        audit_id
    )

    if destination_page_id is not None:
        destination_page_id = _validate_page_id(
            destination_page_id
        )

    if destination_url is not None:
        destination_url = destination_url.strip()

        if not destination_url:
            raise HTTPException(
                status_code=422,
                detail="destination_url cannot be empty.",
            )

    if destination_page_id and destination_url:
        raise HTTPException(
            status_code=422,
            detail=(
                "Provide destination_page_id or destination_url, "
                "not both."
            ),
        )

    with _link_repository(
        _get_archive(request),
        normalized_id,
    ) as (_, repository):

        items = repository.get_anchor_text_summary(
            normalized_id,
            destination_page_id=destination_page_id,
            destination_url=destination_url,
        )

    return {
        "audit_id": normalized_id,
        "items": items,
        "total": len(items),
        "filters": {
            "destination_page_id": destination_page_id,
            "destination_url": destination_url,
        },
    }


# ============================================================
# INDIVIDUAL LINK OCCURRENCE
# ============================================================

@router.get(
    "/{link_id}",
    name="get_link",
    summary="Retrieve an individual link occurrence",
)
def get_link(
    audit_id: str,
    link_id: str,
    request: Request,
) -> dict[str, Any]:
    """
    Retrieve one individual link occurrence.

    The audit ID is included in the database lookup so that
    a link from another audit cannot be retrieved through
    this endpoint.
    """

    normalized_id = _validate_audit_id(
        audit_id
    )

    if (
        not isinstance(link_id, str)
        or not link_id.strip()
        or len(link_id.strip()) > 128
    ):
        raise HTTPException(
            status_code=422,
            detail="Invalid link identifier.",
        )

    normalized_link_id = link_id.strip()

    with _link_repository(
        _get_archive(request),
        normalized_id,
    ) as (_, repository):

        record = repository.get_link(
            normalized_link_id,
            audit_id=normalized_id,
        )

        if record is None:
            raise HTTPException(
                status_code=404,
                detail=f"Link '{normalized_link_id}' was not found.",
            )

    return {
        "audit_id": normalized_id,
        "link": _link_response(record),
    }


# ============================================================
# PUBLIC EXPORTS
# ============================================================

__all__ = [
    "router",
    "list_links",
    "get_outbound_links",
    "get_inbound_links",
    "get_anchor_texts",
    "get_anchor_text_summary",
    "get_link",
]
