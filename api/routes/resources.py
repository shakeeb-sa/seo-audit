
"""
SEO Auditor - Resource API Routes.

Responsibilities:
- List and filter unique resources.
- Retrieve individual resource records.
- Retrieve resources referenced by a page.
- Retrieve pages referencing a resource.
- Retrieve page-resource relationships.
- Retrieve individual resource observations when supported.
- List and retrieve extracted image records.
- Provide pagination, searching and safe sorting.

Storage contracts:
- AuditArchive resolves audit archives.
- SQLiteStore provides read-only database access.
- The supplied migration defines resources, page_resources
  and images as the canonical resource-related tables.
- Resource occurrence data is optional because the supplied
  initial migration does not create resource_occurrences.

The route layer does not download resources or perform
independent HTTP requests.

Python: 3.11+
"""

from __future__ import annotations

import json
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

# ============================================================
# CONSTANTS
# ============================================================

LOGGER = logging.getLogger(__name__)

DEFAULT_PAGE_SIZE = 50
MAX_PAGE_SIZE = 1000

RESOURCE_TABLE = "resources"
RELATIONSHIP_TABLE = "page_resources"
IMAGE_TABLE = "images"
OCCURRENCE_TABLE = "resource_occurrences"

RESOURCE_SORT_COLUMNS = frozenset({
    "resource_id",
    "url",
    "normalized_url",
    "host",
    "resource_type",
    "mime_type",
    "http_status",
    "size_bytes",
    "duration_ms",
    "is_third_party",
    "first_seen_at",
    "created_at",
})

IMAGE_SORT_COLUMNS = frozenset({
    "image_id",
    "page_id",
    "image_url",
    "normalized_url",
    "alt_text",
    "alt_state",
    "width",
    "height",
    "image_format",
    "size_bytes",
    "loading",
    "http_status",
    "created_at",
})

# ============================================================
# ROUTER
# ============================================================

router = APIRouter(
    prefix="/audits/{audit_id}",
    tags=["Resources"],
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
    """Validate a resource, image or page identifier."""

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
# READ-ONLY DATABASE ACCESS
# ============================================================

@contextmanager
def _audit_store(
    archive: AuditArchive,
    audit_id: str,
) -> Iterator[tuple[Any, Any]]:
    """
    Open an audit and its read-only SQLite database.

    The database connection is always closed after use.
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

        yield entry, store

    except HTTPException:
        raise

    except Exception as exc:

        LOGGER.exception(
            "Resource database operation failed for audit %s.",
            normalized_id,
        )

        raise HTTPException(
            status_code=500,
            detail="Unable to retrieve resource data.",
        ) from exc

    finally:

        store.close()

# ============================================================
# DATABASE SCHEMA HELPERS
# ============================================================

def _table_columns(
    store: Any,
    table: str,
) -> set[str]:
    """Return the actual columns available in a table."""

    allowed_tables = {
        RESOURCE_TABLE,
        RELATIONSHIP_TABLE,
        IMAGE_TABLE,
        OCCURRENCE_TABLE,
        "pages",
    }

    if table not in allowed_tables:
        raise ValueError(
            "Unsupported database table."
        )

    rows = store.fetchall(
        f"PRAGMA table_info({table})"
    )

    return {
        str(row["name"])
        for row in rows
    }

def _require_table(
    store: Any,
    table: str,
) -> set[str]:
    """Require a table to exist in the current schema."""

    columns = _table_columns(
        store,
        table,
    )

    if not columns:
        raise HTTPException(
            status_code=501,
            detail=(
                f"The '{table}' dataset is not available "
                "in the current database schema."
            ),
        )

    return columns

# ============================================================
# DATABASE RECORD CONVERSION
# ============================================================

def _row_to_dict(row: Any) -> dict[str, Any]:
    """Convert a SQLite row into a JSON-compatible dictionary."""

    if row is None:
        return {}

    record = dict(row)

    for key in list(record):

        if not key.endswith("_json"):
            continue

        value = record.pop(key)
        field_name = key[:-5]

        if value is None:
            record[field_name] = None
            continue

        try:
            record[field_name] = json.loads(value)

        except (ValueError, TypeError):
            record[field_name] = value

    return record

def _merge_payload(
    record: dict[str, Any],
) -> dict[str, Any]:
    """Merge additional stored payload fields into a record."""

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

def _fetch_one(
    store: Any,
    query: str,
    parameters: tuple[Any, ...],
) -> dict[str, Any] | None:
    """Fetch and deserialize one record."""

    row = store.fetchone(
        query,
        parameters,
    )

    if row is None:
        return None

    return _merge_payload(
        _row_to_dict(row)
    )

def _fetch_many(
    store: Any,
    query: str,
    parameters: tuple[Any, ...],
) -> list[dict[str, Any]]:
    """Fetch and deserialize multiple records."""

    rows = store.fetchall(
        query,
        parameters,
    )

    return [
        _merge_payload(
            _row_to_dict(row)
        )
        for row in rows
    ]

# ============================================================
# RESOURCE FILTER CONSTRUCTION
# ============================================================

def _build_resource_filters(
    columns: set[str],
    *,
    resource_type: str | None = None,
    http_status: int | None = None,
    host: str | None = None,
    third_party: bool | None = None,
    search: str | None = None,
) -> tuple[list[str], list[Any]]:
    """
    Build SQL filters using only columns in the real schema.

    All user-provided values are parameterized.
    """

    conditions: list[str] = [
        "audit_id = ?",
    ]

    parameters: list[Any] = []

    if resource_type is not None:

        if "resource_type" not in columns:
            raise HTTPException(
                status_code=501,
                detail="Resource-type filtering is unavailable.",
            )

        conditions.append(
            "resource_type = ?"
        )

        parameters.append(
            resource_type
        )

    if http_status is not None:

        if "http_status" not in columns:
            raise HTTPException(
                status_code=501,
                detail="HTTP-status filtering is unavailable.",
            )

        conditions.append(
            "http_status = ?"
        )

        parameters.append(
            http_status
        )

    if host is not None:

        if "host" not in columns:
            raise HTTPException(
                status_code=501,
                detail="Host filtering is unavailable.",
            )

        conditions.append(
            "LOWER(host) = LOWER(?)"
        )

        parameters.append(
            host
        )

    if third_party is not None:

        if "is_third_party" not in columns:
            raise HTTPException(
                status_code=501,
                detail="Third-party filtering is unavailable.",
            )

        conditions.append(
            "is_third_party = ?"
        )

        parameters.append(
            int(third_party)
        )

    if search:

        searchable = [
            column
            for column in (
                "url",
                "normalized_url",
                "host",
                "mime_type",
                "resource_type",
            )
            if column in columns
        ]

        if not searchable:
            raise HTTPException(
                status_code=501,
                detail="Resource searching is unavailable.",
            )

        conditions.append(
            "("
            + " OR ".join(
                f"{column} LIKE ?"
                for column in searchable
            )
            + ")"
        )

        parameters.extend(
            [f"%{search}%"] * len(searchable)
        )

    return conditions, parameters

# ============================================================
# RESOURCE LIST
# ============================================================

@router.get(
    "/resources",
    name="list_resources",
    summary="List extracted resources",
)
def list_resources(
    audit_id: str,
    request: Request,
    page_id: str | None = Query(
        default=None,
        max_length=256,
    ),
    resource_type: str | None = Query(
        default=None,
        max_length=80,
    ),
    http_status: int | None = Query(
        default=None,
        ge=100,
        le=599,
    ),
    host: str | None = Query(
        default=None,
        max_length=255,
    ),
    third_party: bool | None = Query(
        default=None,
    ),
    search: str | None = Query(
        default=None,
        max_length=500,
    ),
    sort_by: str = Query(
        default="url",
        max_length=80,
    ),
    sort_order: str = Query(
        default="asc",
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
    List unique resources belonging to an audit.

    Filters:
    - page_id
    - resource_type
    - http_status
    - host
    - third_party
    - search

    The query uses the original migration's actual column names.
    """

    normalized_id = _validate_audit_id(
        audit_id
    )

    limit, offset = _validate_pagination(
        limit,
        offset,
    )

    if sort_by not in RESOURCE_SORT_COLUMNS:
        raise HTTPException(
            status_code=422,
            detail=(
                "Unsupported resource sort column. "
                f"Allowed values: {', '.join(sorted(RESOURCE_SORT_COLUMNS))}"
            ),
        )

    normalized_order = sort_order.upper()

    if normalized_order not in {"ASC", "DESC"}:
        raise HTTPException(
            status_code=422,
            detail="sort_order must be asc or desc.",
        )

    if page_id is not None:
        page_id = _validate_record_id(
            page_id,
            "page_id",
        )

    if resource_type is not None:
        resource_type = resource_type.strip().lower()

        if not resource_type:
            raise HTTPException(
                status_code=422,
                detail="resource_type cannot be empty.",
            )

    if host is not None:
        host = host.strip().lower()

        if not host:
            raise HTTPException(
                status_code=422,
                detail="host cannot be empty.",
            )

    normalized_search = (
        search.strip()
        if search
        else None
    )

    with _audit_store(
        _get_archive(request),
        normalized_id,
    ) as (_, store):

        columns = _require_table(
            store,
            RESOURCE_TABLE,
        )

        conditions, parameters = _build_resource_filters(
            columns,
            resource_type=resource_type,
            http_status=http_status,
            host=host,
            third_party=third_party,
            search=normalized_search,
        )

        if page_id is not None:

            relationship_columns = _require_table(
                store,
                RELATIONSHIP_TABLE,
            )

            if not {
                "page_id",
                "resource_id",
                "audit_id",
            }.issubset(relationship_columns):
                raise HTTPException(
                    status_code=501,
                    detail="Page-resource relationships are incomplete.",
                )

            conditions.append(
                """
                resource_id IN (
                    SELECT resource_id
                    FROM page_resources
                    WHERE audit_id = ?
                    AND page_id = ?
                )
                """
            )

            parameters.extend([
                normalized_id,
                page_id,
            ])

        where_clause = " AND ".join(
            conditions
        )

        count_row = store.fetchone(
            f"""
            SELECT COUNT(*) AS total
            FROM resources
            WHERE {where_clause}
            """,
            tuple([normalized_id] + parameters),
        )

        total = int(
            count_row["total"]
        ) if count_row else 0

        rows = _fetch_many(
            store,
            f"""
            SELECT *
            FROM resources
            WHERE {where_clause}
            ORDER BY {sort_by} {normalized_order}
            LIMIT ?
            OFFSET ?
            """,
            tuple([
                normalized_id,
                *parameters,
                limit,
                offset,
            ]),
        )

    return {
        "audit_id": normalized_id,
        "items": rows,
        "total": total,
        "limit": limit,
        "offset": offset,
        "has_more": offset + len(rows) < total,
        "filters": {
            "page_id": page_id,
            "resource_type": resource_type,
            "http_status": http_status,
            "host": host,
            "third_party": third_party,
            "search": normalized_search,
        },
        "sorting": {
            "sort_by": sort_by,
            "sort_order": normalized_order.lower(),
        },
    }

# ============================================================
# PAGE RESOURCE RELATIONSHIPS
# ============================================================

@router.get(
    "/pages/{page_id}/resources",
    name="get_page_resources",
    summary="Retrieve resources used by a page",
)
def get_page_resources(
    audit_id: str,
    page_id: str,
    request: Request,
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
    """Retrieve resource relationships for one page."""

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

    with _audit_store(
        _get_archive(request),
        normalized_id,
    ) as (_, store):

        relationship_columns = _require_table(
            store,
            RELATIONSHIP_TABLE,
        )

        _require_table(
            store,
            RESOURCE_TABLE,
        )

        if not {
            "relationship_id",
            "audit_id",
            "page_id",
            "resource_id",
            "occurrence_count",
        }.issubset(relationship_columns):
            raise HTTPException(
                status_code=501,
                detail="Page-resource relationships are incomplete.",
            )

        count_row = store.fetchone(
            """
            SELECT COUNT(*) AS total
            FROM page_resources
            WHERE audit_id = ?
            AND page_id = ?
            """,
            (
                normalized_id,
                normalized_page_id,
            ),
        )

        total = int(
            count_row["total"]
        ) if count_row else 0

        rows = _fetch_many(
            store,
            """
            SELECT
                pr.relationship_id,
                pr.audit_id,
                pr.page_id,
                pr.resource_id,
                pr.relation_type,
                pr.occurrence_count,
                pr.created_at AS relationship_created_at,
                pr.payload_json AS relationship_payload_json,
                r.url AS resource_url,
                r.normalized_url,
                r.host,
                r.resource_type,
                r.mime_type,
                r.http_status,
                r.size_bytes,
                r.is_third_party,
                r.payload_json AS resource_payload_json
            FROM page_resources AS pr
            INNER JOIN resources AS r
                ON r.resource_id = pr.resource_id
                AND r.audit_id = pr.audit_id
            WHERE pr.audit_id = ?
            AND pr.page_id = ?
            ORDER BY pr.created_at ASC
            LIMIT ?
            OFFSET ?
            """,
            (
                normalized_id,
                normalized_page_id,
                limit,
                offset,
            ),
        )

    return {
        "audit_id": normalized_id,
        "page_id": normalized_page_id,
        "items": rows,
        "total": total,
        "limit": limit,
        "offset": offset,
        "has_more": offset + len(rows) < total,
    }

# ============================================================
# PAGES USING A RESOURCE
# ============================================================

@router.get(
    "/resources/{resource_id}/pages",
    name="get_resource_pages",
    summary="Retrieve pages referencing a resource",
)
def get_resource_pages(
    audit_id: str,
    resource_id: str,
    request: Request,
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
    """Retrieve all page-resource relationships for a resource."""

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

    with _audit_store(
        _get_archive(request),
        normalized_id,
    ) as (_, store):

        resource_columns = _require_table(
            store,
            RESOURCE_TABLE,
        )

        _require_table(
            store,
            RELATIONSHIP_TABLE,
        )

        page_columns = _require_table(
            store,
            "pages",
        )

        if not {
            "page_id",
            "audit_id",
        }.issubset(page_columns):
            raise HTTPException(
                status_code=501,
                detail="Page records are incomplete.",
            )

        resource_row = _fetch_one(
            store,
            """
            SELECT *
            FROM resources
            WHERE audit_id = ?
            AND resource_id = ?
            """,
            (
                normalized_id,
                normalized_resource_id,
            ),
        )

        if resource_row is None:
            raise HTTPException(
                status_code=404,
                detail="Resource was not found.",
            )

        count_row = store.fetchone(
            """
            SELECT COUNT(*) AS total
            FROM page_resources
            WHERE audit_id = ?
            AND resource_id = ?
            """,
            (
                normalized_id,
                normalized_resource_id,
            ),
        )

        total = int(
            count_row["total"]
        ) if count_row else 0

        page_url_column = (
            "normalized_url"
            if "normalized_url" in page_columns
            else (
                "final_url"
                if "final_url" in page_columns
                else "requested_url"
            )
        )

        rows = _fetch_many(
            store,
            f"""
            SELECT
                pr.relationship_id,
                pr.page_id,
                pr.resource_id,
                pr.relation_type,
                pr.occurrence_count,
                pr.created_at AS relationship_created_at,
                p.{page_url_column} AS page_url
            FROM page_resources AS pr
            INNER JOIN pages AS p
                ON p.page_id = pr.page_id
                AND p.audit_id = pr.audit_id
            WHERE pr.audit_id = ?
            AND pr.resource_id = ?
            ORDER BY p.{page_url_column} ASC
            LIMIT ?
            OFFSET ?
            """,
            (
                normalized_id,
                normalized_resource_id,
                limit,
                offset,
            ),
        )

    return {
        "audit_id": normalized_id,
        "resource": resource_row,
        "items": rows,
        "total": total,
        "limit": limit,
        "offset": offset,
        "has_more": offset + len(rows) < total,
    }

# ============================================================
# RESOURCE OCCURRENCES
# ============================================================

@router.get(
    "/resources/{resource_id}/occurrences",
    name="get_resource_occurrences",
    summary="Retrieve individual resource observations",
)
def get_resource_occurrences(
    audit_id: str,
    resource_id: str,
    request: Request,
    page_id: str | None = Query(
        default=None,
        max_length=256,
    ),
    source: str | None = Query(
        default=None,
        max_length=100,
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
    Retrieve individual resource observations when the
    optional occurrence table exists.

    The supplied initial migration does not create this table.
    The endpoint therefore reports the dataset as unavailable
    instead of pretending the data exists.
    """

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

    if page_id is not None:
        page_id = _validate_record_id(
            page_id,
            "page_id",
        )

    with _audit_store(
        _get_archive(request),
        normalized_id,
    ) as (_, store):

        occurrence_columns = _table_columns(
            store,
            OCCURRENCE_TABLE,
        )

        if not occurrence_columns:
            raise HTTPException(
                status_code=501,
                detail=(
                    "Individual resource occurrences are not "
                    "available in the current database schema."
                ),
            )

        required = {
            "audit_id",
            "resource_id",
        }

        if not required.issubset(occurrence_columns):
            raise HTTPException(
                status_code=501,
                detail="The resource occurrence schema is incomplete.",
            )

        conditions = [
            "audit_id = ?",
            "resource_id = ?",
        ]

        parameters: list[Any] = [
            normalized_id,
            normalized_resource_id,
        ]

        if page_id is not None:

            if "page_id" not in occurrence_columns:
                raise HTTPException(
                    status_code=501,
                    detail="Page-level occurrence filtering is unavailable.",
                )

            conditions.append(
                "page_id = ?"
            )

            parameters.append(
                page_id
            )

        if source is not None:

            if "source" not in occurrence_columns:
                raise HTTPException(
                    status_code=501,
                    detail="Occurrence source filtering is unavailable.",
                )

            conditions.append(
                "source = ?"
            )

            parameters.append(
                source.strip()
            )

        where_clause = " AND ".join(
            conditions
        )

        count_row = store.fetchone(
            f"""
            SELECT COUNT(*) AS total
            FROM resource_occurrences
            WHERE {where_clause}
            """,
            tuple(parameters),
        )

        total = int(
            count_row["total"]
        ) if count_row else 0

        ordering = (
            "timestamp"
            if "timestamp" in occurrence_columns
            else (
                "created_at"
                if "created_at" in occurrence_columns
                else "occurrence_id"
            )
        )

        rows = _fetch_many(
            store,
            f"""
            SELECT *
            FROM resource_occurrences
            WHERE {where_clause}
            ORDER BY {ordering} ASC
            LIMIT ?
            OFFSET ?
            """,
            tuple([
                *parameters,
                limit,
                offset,
            ]),
        )

    return {
        "audit_id": normalized_id,
        "resource_id": normalized_resource_id,
        "items": rows,
        "total": total,
        "limit": limit,
        "offset": offset,
        "has_more": offset + len(rows) < total,
    }

# ============================================================
# IMAGE LISTING
# ============================================================

@router.get(
    "/images",
    name="list_images",
    summary="List extracted images",
)
def list_images(
    audit_id: str,
    request: Request,
    page_id: str | None = Query(
        default=None,
        max_length=256,
    ),
    alt_state: str | None = Query(
        default=None,
        max_length=80,
    ),
    http_status: int | None = Query(
        default=None,
        ge=100,
        le=599,
    ),
    search: str | None = Query(
        default=None,
        max_length=500,
    ),
    sort_by: str = Query(
        default="image_url",
        max_length=80,
    ),
    sort_order: str = Query(
        default="asc",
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
    """List image records extracted from audit pages."""

    normalized_id = _validate_audit_id(
        audit_id
    )

    limit, offset = _validate_pagination(
        limit,
        offset,
    )

    if sort_by not in IMAGE_SORT_COLUMNS:
        raise HTTPException(
            status_code=422,
            detail="Unsupported image sort column.",
        )

    normalized_order = sort_order.upper()

    if normalized_order not in {"ASC", "DESC"}:
        raise HTTPException(
            status_code=422,
            detail="sort_order must be asc or desc.",
        )

    if page_id is not None:
        page_id = _validate_record_id(
            page_id,
            "page_id",
        )

    if alt_state is not None:
        alt_state = alt_state.strip().lower()

        if not alt_state:
            raise HTTPException(
                status_code=422,
                detail="alt_state cannot be empty.",
            )

    normalized_search = (
        search.strip()
        if search
        else None
    )

    with _audit_store(
        _get_archive(request),
        normalized_id,
    ) as (_, store):

        columns = _require_table(
            store,
            IMAGE_TABLE,
        )

        conditions = [
            "audit_id = ?",
        ]

        parameters: list[Any] = [
            normalized_id,
        ]

        if page_id is not None:

            conditions.append(
                "page_id = ?"
            )

            parameters.append(
                page_id
            )

        if alt_state is not None:

            if "alt_state" not in columns:
                raise HTTPException(
                    status_code=501,
                    detail="Image alt-state filtering is unavailable.",
                )

            conditions.append(
                "alt_state = ?"
            )

            parameters.append(
                alt_state
            )

        if http_status is not None:

            conditions.append(
                "http_status = ?"
            )

            parameters.append(
                http_status
            )

        if normalized_search:

            searchable = [
                column
                for column in (
                    "image_url",
                    "normalized_url",
                    "alt_text",
                    "image_format",
                )
                if column in columns
            ]

            conditions.append(
                "("
                + " OR ".join(
                    f"{column} LIKE ?"
                    for column in searchable
                )
                + ")"
            )

            parameters.extend(
                [f"%{normalized_search}%"] * len(searchable)
            )

        where_clause = " AND ".join(
            conditions
        )

        count_row = store.fetchone(
            f"""
            SELECT COUNT(*) AS total
            FROM images
            WHERE {where_clause}
            """,
            tuple(parameters),
        )

        total = int(
            count_row["total"]
        ) if count_row else 0

        rows = _fetch_many(
            store,
            f"""
            SELECT *
            FROM images
            WHERE {where_clause}
            ORDER BY {sort_by} {normalized_order}
            LIMIT ?
            OFFSET ?
            """,
            tuple([
                *parameters,
                limit,
                offset,
            ]),
        )

    return {
        "audit_id": normalized_id,
        "items": rows,
        "total": total,
        "limit": limit,
        "offset": offset,
        "has_more": offset + len(rows) < total,
        "filters": {
            "page_id": page_id,
            "alt_state": alt_state,
            "http_status": http_status,
            "search": normalized_search,
        },
        "sorting": {
            "sort_by": sort_by,
            "sort_order": normalized_order.lower(),
        },
    }

# ============================================================
# INDIVIDUAL RESOURCE
# ============================================================

@router.get(
    "/resources/{resource_id}",
    name="get_resource",
    summary="Retrieve an individual resource",
)
def get_resource(
    audit_id: str,
    resource_id: str,
    request: Request,
) -> dict[str, Any]:
    """Retrieve a resource belonging to the requested audit."""

    normalized_id = _validate_audit_id(
        audit_id
    )

    normalized_resource_id = _validate_record_id(
        resource_id,
        "resource_id",
    )

    with _audit_store(
        _get_archive(request),
        normalized_id,
    ) as (_, store):

        _require_table(
            store,
            RESOURCE_TABLE,
        )

        record = _fetch_one(
            store,
            """
            SELECT *
            FROM resources
            WHERE audit_id = ?
            AND resource_id = ?
            """,
            (
                normalized_id,
                normalized_resource_id,
            ),
        )

        if record is None:
            raise HTTPException(
                status_code=404,
                detail="Resource was not found.",
            )

        relationship_row = store.fetchone(
            """
            SELECT COUNT(*) AS total
            FROM page_resources
            WHERE audit_id = ?
            AND resource_id = ?
            """,
            (
                normalized_id,
                normalized_resource_id,
            ),
        )

        relationship_count = (
            int(relationship_row["total"])
            if relationship_row
            else 0
        )

    return {
        "audit_id": normalized_id,
        "resource": record,
        "relationship_count": relationship_count,
    }

# ============================================================
# INDIVIDUAL IMAGE
# ============================================================

@router.get(
    "/images/{image_id}",
    name="get_image",
    summary="Retrieve an individual image record",
)
def get_image(
    audit_id: str,
    image_id: str,
    request: Request,
) -> dict[str, Any]:
    """Retrieve one image record belonging to an audit."""

    normalized_id = _validate_audit_id(
        audit_id
    )

    normalized_image_id = _validate_record_id(
        image_id,
        "image_id",
    )

    with _audit_store(
        _get_archive(request),
        normalized_id,
    ) as (_, store):

        _require_table(
            store,
            IMAGE_TABLE,
        )

        record = _fetch_one(
            store,
            """
            SELECT *
            FROM images
            WHERE audit_id = ?
            AND image_id = ?
            """,
            (
                normalized_id,
                normalized_image_id,
            ),
        )

        if record is None:
            raise HTTPException(
                status_code=404,
                detail="Image was not found.",
            )

    return {
        "audit_id": normalized_id,
        "image": record,
    }

# ============================================================
# PUBLIC EXPORTS
# ============================================================

__all__ = [
    "router",
    "list_resources",
    "get_page_resources",
    "get_resource_pages",
    "get_resource_occurrences",
    "list_images",
    "get_resource",
    "get_image",
]