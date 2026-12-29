
"""
SEO Auditor - Global Search API Routes.

Responsibilities:
- Search pages, links, resources, findings and diagnostics.
- Search across multiple entity types in one request.
- Rank exact and prefix matches ahead of general matches.
- Return globally paginated results.
- Provide result counts grouped by entity type.
- Support entity-type filtering.
- Keep all searches isolated to the requested audit.

Storage contracts:
- AuditArchive resolves the requested audit.
- SQLiteStore provides read-only database access.
- The initial SQLite migration defines the canonical data tables.

Security:
- All search values use SQL parameters.
- SQL identifiers come only from fixed internal allowlists.
- Every query is restricted to the requested audit.

Python: 3.11+
"""

from __future__ import annotations

import logging

from typing import Any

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
MAX_PAGE_SIZE = 200
MAX_QUERY_LENGTH = 500

ENTITY_CONFIG: dict[str, dict[str, Any]] = {
    "page": {
        "table": "pages",
        "id": "page_id",
        "title": (
            "title",
            "meta_title",
            "h1",
            "requested_url",
        ),
        "description": (
            "meta_description",
            "description",
        ),
        "url": (
            "requested_url",
            "normalized_url",
            "final_url",
            "canonical_url",
        ),
        "search": (
            "page_id",
            "requested_url",
            "normalized_url",
            "final_url",
            "canonical_url",
            "title",
            "meta_description",
            "h1",
        ),
        "category": "page_type",
        "severity": None,
        "created": "created_at",
    },
    "link": {
        "table": "links",
        "id": "link_id",
        "title": (
            "anchor_text",
            "destination_url",
            "resolved_url",
        ),
        "description": (
            "anchor_text",
            "placement",
            "link_kind",
        ),
        "url": (
            "destination_url",
            "resolved_destination_url",
            "source_url",
            "resolved_url",
        ),
        "search": (
            "source_url",
            "destination_url",
            "normalized_destination_url",
            "anchor_text",
            "link_kind",
            "placement",
        ),
        "category": "link_kind",
        "severity": None,
        "created": "created_at",
    },
    "resource": {
        "table": "resources",
        "id": "resource_id",
        "title": (
            "url",
            "normalized_url",
            "host",
        ),
        "description": (
            "mime_type",
            "resource_type",
        ),
        "url": (
            "url",
            "normalized_url",
        ),
        "search": (
            "url",
            "normalized_url",
            "host",
            "mime_type",
            "resource_type",
        ),
        "category": "resource_type",
        "severity": None,
        "created": "created_at",
    },
    "finding": {
        "table": "findings",
        "id": "finding_id",
        "title": (
            "title",
            "name",
            "rule_id",
        ),
        "description": (
            "description",
            "message",
            "recommendation",
        ),
        "url": (
            "affected_url",
            "url",
        ),
        "search": (
            "finding_id",
            "rule_id",
            "category",
            "finding_type",
            "severity",
            "title",
            "description",
            "affected_url",
        ),
        "category": "category",
        "severity": "severity",
        "created": "created_at",
    },
    "diagnostic": {
        "table": "diagnostics",
        "id": "diagnostic_id",
        "title": (
            "title",
            "code",
            "category",
        ),
        "description": (
            "message",
            "error_type",
            "source",
        ),
        "url": (
            "url",
        ),
        "search": (
            "diagnostic_id",
            "category",
            "code",
            "severity",
            "stage",
            "title",
            "message",
            "url",
            "source",
            "error_type",
        ),
        "category": "category",
        "severity": "severity",
        "created": "created_at",
    },
}

VALID_ENTITY_TYPES = frozenset(
    ENTITY_CONFIG.keys()
)


# ============================================================
# ROUTER
# ============================================================

router = APIRouter(
    prefix="/audits/{audit_id}/search",
    tags=["Search"],
)


# ============================================================
# VALIDATION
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


def _validate_query(query: str) -> str:
    """Validate and normalize a search query."""

    if not isinstance(query, str):
        raise HTTPException(
            status_code=422,
            detail="Search query must be a string.",
        )

    normalized = query.strip()

    if not normalized:
        raise HTTPException(
            status_code=422,
            detail="Search query cannot be empty.",
        )

    if len(normalized) > MAX_QUERY_LENGTH:
        raise HTTPException(
            status_code=422,
            detail=(
                f"Search query cannot exceed "
                f"{MAX_QUERY_LENGTH} characters."
            ),
        )

    return normalized


def _validate_pagination(
    limit: int,
    offset: int,
) -> tuple[int, int]:
    """Validate global pagination."""

    if (
        isinstance(limit, bool)
        or not isinstance(limit, int)
        or not 1 <= limit <= MAX_PAGE_SIZE
    ):
        raise HTTPException(
            status_code=422,
            detail=(
                f"limit must be between 1 and {MAX_PAGE_SIZE}."
            ),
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


def _validate_entity_types(
    entity_types: list[str] | None,
) -> list[str]:
    """Validate optional entity-type filters."""

    if not entity_types:
        return list(ENTITY_CONFIG)

    normalized = []

    for entity_type in entity_types:

        value = entity_type.strip().lower()

        if value not in VALID_ENTITY_TYPES:
            raise HTTPException(
                status_code=422,
                detail=(
                    f"Unsupported entity type '{value}'. "
                    f"Allowed values: "
                    f"{', '.join(sorted(VALID_ENTITY_TYPES))}."
                ),
            )

        if value not in normalized:
            normalized.append(value)

    return normalized


# ============================================================
# APPLICATION ARCHIVE
# ============================================================

def _get_archive(request: Request) -> AuditArchive:
    """Return the application's audit archive."""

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
# SQL HELPERS
# ============================================================

def _quote_identifier(identifier: str) -> str:
    """
    Quote a verified database identifier.

    Identifiers are selected from the fixed configuration
    and verified against SQLite table metadata.
    """

    return '"' + identifier.replace('"', '""') + '"'


def _table_columns(
    store: Any,
    table: str,
) -> set[str]:
    """Return actual columns available in a database table."""

    rows = store.fetchall(
        f"PRAGMA table_info({_quote_identifier(table)})"
    )

    return {
        str(row["name"])
        for row in rows
    }


def _column_expression(
    columns: set[str],
    candidates: tuple[str, ...],
) -> str:
    """Build a COALESCE expression from available columns."""

    available = [
        _quote_identifier(column)
        for column in candidates
        if column in columns
    ]

    if not available:
        return "''"

    expressions = [
        f"NULLIF(CAST({column} AS TEXT), '')"
        for column in available
    ]

    return "COALESCE(" + ", ".join(expressions) + ", '')"


def _search_expression(
    columns: set[str],
    candidates: tuple[str, ...],
) -> tuple[str, list[str]]:
    """Build a parameterized OR expression for searchable columns."""

    available = [
        column
        for column in candidates
        if column in columns
    ]

    if not available:
        return "", []

    expression = " OR ".join(
        f"LOWER(CAST({_quote_identifier(column)} AS TEXT)) LIKE LOWER(?)"
        for column in available
    )

    return "(" + expression + ")", available


# ============================================================
# ENTITY QUERY BUILDER
# ============================================================

def _build_entity_queries(
    store: Any,
    entity_type: str,
    query: str,
) -> tuple[str | None, list[Any], int]:
    """
    Build one standardized search query for an entity type.

    Returns:
        SQL query fragment, SQL parameters and matching count.

    Missing optional tables or columns are safely skipped.
    """

    config = ENTITY_CONFIG[entity_type]

    table = str(config["table"])

    columns = _table_columns(
        store,
        table,
    )

    if not columns:
        return None, [], 0

    if "audit_id" not in columns:
        return None, [], 0

    id_column = str(config["id"])

    if id_column not in columns:
        return None, [], 0

    search_expression, searchable_columns = (
        _search_expression(
            columns,
            config["search"],
        )
    )

    if not searchable_columns:
        return None, [], 0

    title_expression = _column_expression(
        columns,
        config["title"],
    )

    description_expression = _column_expression(
        columns,
        config["description"],
    )

    url_expression = _column_expression(
        columns,
        config["url"],
    )

    category_expression = _column_expression(
        columns,
        (str(config["category"]),)
        if config["category"]
        else (),
    )

    severity_expression = _column_expression(
        columns,
        (str(config["severity"]),)
        if config["severity"]
        else (),
    )

    created_expression = _column_expression(
        columns,
        (str(config["created"]),)
        if config["created"]
        else (),
    )

    exact_title = title_expression
    exact_url = url_expression

    prefix_title = title_expression
    prefix_url = url_expression

    sql = f"""
        SELECT
            '{entity_type}' AS entity_type,

            CAST({_quote_identifier(id_column)} AS TEXT)
                AS entity_id,

            {title_expression} AS title,

            {description_expression} AS description,

            {url_expression} AS url,

            {category_expression} AS category,

            {severity_expression} AS severity,

            {created_expression} AS created_at,

            CASE
                WHEN LOWER({exact_title}) = LOWER(?)
                  OR LOWER({exact_url}) = LOWER(?)
                    THEN 0

                WHEN LOWER({prefix_title}) LIKE LOWER(?)
                  OR LOWER({prefix_url}) LIKE LOWER(?)
                    THEN 1

                ELSE 2
            END AS relevance

        FROM {_quote_identifier(table)}

        WHERE audit_id = ?
          AND {search_expression}
    """

    pattern = f"%{query}%"
    prefix = f"{query}%"

    parameters: list[Any] = [
        query,
        query,
        prefix,
        prefix,
        # Audit ID is supplied by the caller below.
    ]

    return (
        sql,
        parameters,
        len(searchable_columns),
    )


# ============================================================
# GLOBAL SEARCH
# ============================================================

@router.get(
    "",
    name="global_search",
    summary="Search across all audit data",
)
def global_search(
    audit_id: str,
    request: Request,
    q: str = Query(
        ...,
        min_length=1,
        max_length=MAX_QUERY_LENGTH,
        description="Search term.",
    ),
    entity_types: list[str] | None = Query(
        default=None,
        description=(
            "Optional entity filters: page, link, resource, "
            "finding and diagnostic."
        ),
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
    Search all supported entity types in one audit.

    Results are ranked as follows:

    0. Exact title or URL match.
    1. Title or URL prefix match.
    2. General text match.

    Results are globally paginated after merging all entity types.

    Every query is restricted to the requested audit.
    """

    normalized_id = _validate_audit_id(
        audit_id
    )

    normalized_query = _validate_query(
        q
    )

    limit, offset = _validate_pagination(
        limit,
        offset,
    )

    selected_types = _validate_entity_types(
        entity_types
    )

    archive = _get_archive(request)

    try:

        archive.open_audit(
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
            "Unable to open audit %s for global search.",
            normalized_id,
        )

        raise HTTPException(
            status_code=500,
            detail="Unable to open the audit database.",
        ) from exc

    try:

        union_queries: list[str] = []
        parameters: list[Any] = []

        total_by_type: dict[str, int] = {}

        pattern = f"%{normalized_query}%"

        for entity_type in selected_types:

            config = ENTITY_CONFIG[entity_type]

            table = str(config["table"])

            columns = _table_columns(
                store,
                table,
            )

            if (
                not columns
                or "audit_id" not in columns
                or str(config["id"]) not in columns
            ):
                total_by_type[entity_type] = 0
                continue

            search_expression, searchable_columns = (
                _search_expression(
                    columns,
                    config["search"],
                )
            )

            if not searchable_columns:
                total_by_type[entity_type] = 0
                continue

            count_sql = f"""
                SELECT COUNT(*) AS total
                FROM {_quote_identifier(table)}
                WHERE audit_id = ?
                  AND {search_expression}
            """

            count_parameters = [
                normalized_id,
                *([pattern] * len(searchable_columns)),
            ]

            count_row = store.fetchone(
                count_sql,
                tuple(count_parameters),
            )

            total_by_type[entity_type] = (
                int(count_row["total"])
                if count_row
                else 0
            )

            query_sql, query_parameters, _ = (
                _build_entity_queries(
                    store,
                    entity_type,
                    normalized_query,
                )
            )

            if query_sql is None:
                continue

            # The builder places the audit ID after its
            # four relevance-ranking parameters.
            entity_parameters = [
                *query_parameters[:4],
                normalized_id,
                *([pattern] * len(searchable_columns)),
            ]

            union_queries.append(
                query_sql
            )

            parameters.extend(
                entity_parameters
            )

        total = sum(
            total_by_type.values()
        )

        if not union_queries:

            return {
                "audit_id": normalized_id,
                "query": normalized_query,
                "items": [],
                "total": 0,
                "limit": limit,
                "offset": offset,
                "has_more": False,
                "total_by_type": total_by_type,
            }

        combined_sql = (
            " UNION ALL ".join(union_queries)
        )

        final_sql = f"""
            SELECT *
            FROM (
                {combined_sql}
            )
            ORDER BY
                relevance ASC,
                created_at DESC,
                entity_type ASC,
                entity_id ASC
            LIMIT ?
            OFFSET ?
        """

        parameters.extend([
            limit,
            offset,
        ])

        rows = store.fetchall(
            final_sql,
            tuple(parameters),
        )

        items = []

        for row in rows:

            record = dict(row)

            items.append({
                "entity_type": record["entity_type"],
                "entity_id": record["entity_id"],
                "title": record["title"],
                "description": record["description"],
                "url": record["url"],
                "category": record["category"],
                "severity": record["severity"],
                "created_at": record["created_at"],
                "relevance": record["relevance"],
            })

        return {
            "audit_id": normalized_id,
            "query": normalized_query,
            "items": items,
            "total": total,
            "limit": limit,
            "offset": offset,
            "has_more": offset + len(items) < total,
            "total_by_type": total_by_type,
        }

    except HTTPException:
        raise

    except Exception as exc:

        LOGGER.exception(
            "Global search failed for audit %s.",
            normalized_id,
        )

        raise HTTPException(
            status_code=500,
            detail="Unable to complete the global search.",
        ) from exc

    finally:

        store.close()


# ============================================================
# PUBLIC EXPORTS
# ============================================================

__all__ = [
    "router",
    "global_search",
]
