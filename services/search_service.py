
"""
SEO Auditor - Global Search Service.

Responsibilities:
- Search page URLs.
- Search page titles.
- Search meta descriptions.
- Search H1 headings.
- Search confirmed SEO issues and observations.
- Search finding descriptions and recommendations.
- Provide audit-scoped, paginated search results.
- Provide relevance ordering and result counts.

Architecture:
- Uses the existing AuditArchive and SQLiteStore.
- Uses read-only database connections.
- Uses parameterized SQL exclusively.
- Scopes every search to an audit ID.
- Uses existing audit and URL indexes where applicable.
- Does not introduce a separate search database or mandatory FTS migration.

Search types:
- pages
- issues

Python: 3.11+
External dependencies: None beyond the existing project.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Iterable, Mapping

from storage.audit_archive import (
    AuditArchive,
    AuditArchiveError,
    AuditNotFoundError as ArchiveAuditNotFoundError,
)


# ============================================================
# CONSTANTS
# ============================================================

DEFAULT_SEARCH_LIMIT = 50

MAX_SEARCH_LIMIT = 200

MAX_SEARCH_OFFSET = 1_000_000

MAX_QUERY_LENGTH = 500

SUPPORTED_SEARCH_TYPES = frozenset({
    "pages",
    "issues",
})


# ============================================================
# EXCEPTIONS
# ============================================================

class SearchServiceError(Exception):
    """Base exception for search service operations."""


class SearchAuditNotFoundError(SearchServiceError):
    """Raised when the requested audit does not exist."""


class SearchConfigurationError(SearchServiceError):
    """Raised when search parameters are invalid."""


# ============================================================
# VALIDATION HELPERS
# ============================================================

def _validate_audit_id(
    audit_id: str,
) -> str:
    """Validate an audit identifier."""

    if not isinstance(audit_id, str):

        raise SearchConfigurationError(
            "audit_id must be a string."
        )

    normalized = audit_id.strip()

    if not normalized:

        raise SearchConfigurationError(
            "audit_id cannot be empty."
        )

    if len(normalized) > 128:

        raise SearchConfigurationError(
            "audit_id exceeds the maximum length."
        )

    return normalized


def _validate_query(
    query: str,
) -> str:
    """Validate and normalize the search query."""

    if not isinstance(query, str):

        raise SearchConfigurationError(
            "query must be a string."
        )

    normalized = query.strip()

    if not normalized:

        raise SearchConfigurationError(
            "Search query cannot be empty."
        )

    if len(normalized) > MAX_QUERY_LENGTH:

        raise SearchConfigurationError(
            f"Search query cannot exceed {MAX_QUERY_LENGTH} characters."
        )

    return normalized


def _validate_pagination(
    limit: int,
    offset: int,
) -> tuple[int, int]:
    """Validate search pagination."""

    if (
        isinstance(limit, bool)
        or not isinstance(limit, int)
        or not 1 <= limit <= MAX_SEARCH_LIMIT
    ):

        raise SearchConfigurationError(
            f"limit must be between 1 and {MAX_SEARCH_LIMIT}."
        )

    if (
        isinstance(offset, bool)
        or not isinstance(offset, int)
        or not 0 <= offset <= MAX_SEARCH_OFFSET
    ):

        raise SearchConfigurationError(
            f"offset must be between 0 and {MAX_SEARCH_OFFSET}."
        )

    return limit, offset


def _validate_search_types(
    search_types: Iterable[str] | None,
) -> tuple[str, ...]:
    """Validate requested search categories."""

    if search_types is None:
        return ("pages", "issues")

    if isinstance(search_types, str):

        raise SearchConfigurationError(
            "search_types must be an iterable of category names, "
            "not a single string."
        )

    try:

        normalized = tuple(
            dict.fromkeys(
                str(item).strip().lower()
                for item in search_types
            )
        )

    except TypeError as exc:

        raise SearchConfigurationError(
            "search_types must be iterable."
        ) from exc

    if not normalized:

        raise SearchConfigurationError(
            "At least one search type is required."
        )

    unsupported = (
        set(normalized) - SUPPORTED_SEARCH_TYPES
    )

    if unsupported:

        raise SearchConfigurationError(
            "Unsupported search types: "
            + ", ".join(sorted(unsupported))
        )

    return normalized


# ============================================================
# SEARCH SERVICE
# ============================================================

class SearchService:
    """
    Audit-scoped global search service.

    Example:

        service = SearchService(
            archive_root="audits"
        )

        results = service.search(
            audit_id="audit-123",
            query="example.com",
        )

        pages = service.search_pages(
            audit_id="audit-123",
            query="homepage",
        )

        issues = service.search_issues(
            audit_id="audit-123",
            query="missing title",
        )

    All search operations are read-only.
    """

    # Static SQL identifiers. User input is never used as
    # a table or column name.

    PAGE_COLUMNS = (
        "requested_url",
        "normalized_url",
        "final_url",
        "title",
        "meta_description",
        "h1",
    )

    ISSUE_COLUMNS = (
        "title",
        "description",
        "affected_url",
        "rule_id",
        "category",
        "recommendation",
        "rationale",
    )

    def __init__(
        self,
        archive: AuditArchive | None = None,
        *,
        archive_root: str | Path = "audits",
    ) -> None:
        """Initialize the search service."""

        if archive is not None and not isinstance(
            archive,
            AuditArchive,
        ):

            raise TypeError(
                "archive must be an AuditArchive instance."
            )

        if archive is not None and archive_root != "audits":

            raise ValueError(
                "Provide either archive or archive_root, not both."
            )

        self.archive = archive or AuditArchive(
            root_dir=archive_root,
        )

    # --------------------------------------------------------
    # INTERNAL DATABASE ACCESS
    # --------------------------------------------------------

    def _open_store(
        self,
        audit_id: str,
    ) -> Any:
        """Open an audit database in read-only mode."""

        normalized_id = _validate_audit_id(
            audit_id
        )

        try:

            return self.archive.open_store(
                normalized_id,
                readonly=True,
            )

        except ArchiveAuditNotFoundError as exc:

            raise SearchAuditNotFoundError(
                f"Audit '{normalized_id}' was not found."
            ) from exc

        except AuditArchiveError as exc:

            raise SearchServiceError(
                f"Unable to open audit '{normalized_id}': {exc}"
            ) from exc

    @staticmethod
    def _close_store(
        store: Any,
    ) -> None:
        """Close a read-only SQLite connection."""

        if store is not None:
            store.close()

    @staticmethod
    def _table_columns(
        store: Any,
        table: str,
    ) -> set[str]:
        """Return available columns for a known table."""

        if table not in {"pages", "findings"}:

            raise SearchConfigurationError(
                "Unsupported search table."
            )

        rows = store.fetchall(
            f"PRAGMA table_info({table})"
        )

        if not rows:

            raise SearchServiceError(
                f"The {table} table is missing. "
                "Apply the database migrations first."
            )

        return {
            str(row["name"])
            for row in rows
        }

    @staticmethod
    def _escape_like(
        value: str,
    ) -> str:
        """Escape LIKE wildcard characters."""

        return (
            value
            .replace("\\", "\\\\")
            .replace("%", "\\%")
            .replace("_", "\\_")
        )

    @classmethod
    def _search_expression(
        cls,
        columns: tuple[str, ...],
        available_columns: set[str],
        *,
        query: str,
    ) -> tuple[str, list[Any]]:
        """
        Build a safe search expression.

        Exact and prefix matches receive higher relevance
        than general substring matches.

        The SQL identifiers come exclusively from static
        class constants and verified schema columns.
        """

        searchable = [
            column
            for column in columns
            if column in available_columns
        ]

        if not searchable:

            raise SearchServiceError(
                "No supported searchable columns are available."
            )

        escaped = cls._escape_like(
            query
        )

        contains_pattern = f"%{escaped}%"

        conditions = []

        parameters: list[Any] = []

        for column in searchable:

            conditions.append(
                f"{column} LIKE ? ESCAPE '\\'"
            )

            parameters.append(
                contains_pattern
            )

        where_expression = (
            "("
            + " OR ".join(conditions)
            + ")"
        )

        # Relevance ordering:
        # 0 = exact match
        # 1 = prefix match
        # 2 = substring match

        ranking_parts = []

        ranking_parameters: list[Any] = []

        for column in searchable:

            ranking_parts.append(
                f"WHEN {column} = ? THEN 0 "
                f"WHEN {column} LIKE ? ESCAPE '\\' THEN 1"
            )

            ranking_parameters.extend([
                query,
                f"{escaped}%",
            ])

        ranking_expression = (
            "CASE "
            + " ".join(ranking_parts)
            + " ELSE 2 END"
        )

        return (
            where_expression,
            parameters,
            ranking_expression,
            ranking_parameters,
        )

    # --------------------------------------------------------
    # PAGE SEARCH
    # --------------------------------------------------------

    def _search_pages(
        self,
        store: Any,
        audit_id: str,
        query: str,
        *,
        limit: int,
        offset: int,
    ) -> tuple[list[dict[str, Any]], int]:
        """Search URLs, titles, descriptions and H1 headings."""

        columns = self._table_columns(
            store,
            "pages",
        )

        (
            expression,
            parameters,
            ranking,
            ranking_parameters,
        ) = self._search_expression(
            self.PAGE_COLUMNS,
            columns,
            query=query,
        )

        required_columns = {
            "page_id",
            "audit_id",
            "requested_url",
        }

        missing = required_columns - columns

        if missing:

            raise SearchServiceError(
                "The pages table is missing required columns: "
                + ", ".join(sorted(missing))
            )

        count_rows = store.fetchall(
            f"""
            SELECT COUNT(*) AS total
            FROM pages
            WHERE audit_id = ?
              AND {expression}
            """,
            (audit_id, *parameters),
        )

        total = int(
            count_rows[0]["total"]
        )

        rows = store.fetchall(
            f"""
            SELECT *
            FROM pages
            WHERE audit_id = ?
              AND {expression}
            ORDER BY
                {ranking} ASC,
                requested_url ASC,
                page_id ASC
            LIMIT ?
            OFFSET ?
            """,
            (
                audit_id,
                *parameters,
                *ranking_parameters,
                limit,
                offset,
            ),
        )

        results = []

        for row in rows:

            item = dict(row)

            item["result_type"] = "page"

            item["matched_query"] = query

            results.append(
                item
            )

        return results, total

    # --------------------------------------------------------
    # ISSUE SEARCH
    # --------------------------------------------------------

    def _search_issues(
        self,
        store: Any,
        audit_id: str,
        query: str,
        *,
        limit: int,
        offset: int,
    ) -> tuple[list[dict[str, Any]], int]:
        """Search issue titles, descriptions and recommendations."""

        columns = self._table_columns(
            store,
            "findings",
        )

        (
            expression,
            parameters,
            ranking,
            ranking_parameters,
        ) = self._search_expression(
            self.ISSUE_COLUMNS,
            columns,
            query=query,
        )

        required_columns = {
            "finding_id",
            "audit_id",
            "title",
        }

        missing = required_columns - columns

        if missing:

            raise SearchServiceError(
                "The findings table is missing required columns: "
                + ", ".join(sorted(missing))
            )

        count_rows = store.fetchall(
            f"""
            SELECT COUNT(*) AS total
            FROM findings
            WHERE audit_id = ?
              AND {expression}
            """,
            (audit_id, *parameters),
        )

        total = int(
            count_rows[0]["total"]
        )

        rows = store.fetchall(
            f"""
            SELECT *
            FROM findings
            WHERE audit_id = ?
              AND {expression}
            ORDER BY
                {ranking} ASC,
                title COLLATE NOCASE ASC,
                finding_id ASC
            LIMIT ?
            OFFSET ?
            """,
            (
                audit_id,
                *parameters,
                *ranking_parameters,
                limit,
                offset,
            ),
        )

        results = []

        for row in rows:

            item = dict(row)

            item["result_type"] = "issue"

            item["matched_query"] = query

            results.append(
                item
            )

        return results, total

    # --------------------------------------------------------
    # PUBLIC PAGE SEARCH
    # --------------------------------------------------------

    def search_pages(
        self,
        audit_id: str,
        query: str,
        *,
        limit: int = DEFAULT_SEARCH_LIMIT,
        offset: int = 0,
    ) -> dict[str, Any]:
        """
        Search page URLs, titles, meta descriptions and H1 headings.

        Returns:
            {
                "query": "...",
                "total": 0,
                "limit": 50,
                "offset": 0,
                "results": [...]
            }
        """

        normalized_id = _validate_audit_id(
            audit_id
        )

        normalized_query = _validate_query(
            query
        )

        limit, offset = _validate_pagination(
            limit,
            offset,
        )

        store = self._open_store(
            normalized_id
        )

        try:

            results, total = self._search_pages(
                store,
                normalized_id,
                normalized_query,
                limit=limit,
                offset=offset,
            )

        finally:

            self._close_store(
                store
            )

        return {
            "audit_id": normalized_id,
            "query": normalized_query,
            "result_type": "pages",
            "total": total,
            "limit": limit,
            "offset": offset,
            "results": results,
        }

    # --------------------------------------------------------
    # PUBLIC ISSUE SEARCH
    # --------------------------------------------------------

    def search_issues(
        self,
        audit_id: str,
        query: str,
        *,
        limit: int = DEFAULT_SEARCH_LIMIT,
        offset: int = 0,
    ) -> dict[str, Any]:
        """
        Search SEO issues, observations and finding descriptions.

        Returns a paginated collection of matching findings.
        """

        normalized_id = _validate_audit_id(
            audit_id
        )

        normalized_query = _validate_query(
            query
        )

        limit, offset = _validate_pagination(
            limit,
            offset,
        )

        store = self._open_store(
            normalized_id
        )

        try:

            results, total = self._search_issues(
                store,
                normalized_id,
                normalized_query,
                limit=limit,
                offset=offset,
            )

        finally:

            self._close_store(
                store
            )

        return {
            "audit_id": normalized_id,
            "query": normalized_query,
            "result_type": "issues",
            "total": total,
            "limit": limit,
            "offset": offset,
            "results": results,
        }

    # --------------------------------------------------------
    # COMBINED SEARCH
    # --------------------------------------------------------

    def search(
        self,
        audit_id: str,
        query: str,
        *,
        search_types: Iterable[str] | None = None,
        limit: int = DEFAULT_SEARCH_LIMIT,
        offset: int = 0,
    ) -> dict[str, Any]:
        """
        Search pages and/or SEO findings.

        The combined result is sorted by relevance, then result
        category and stable record identity.

        Pagination applies to the combined result set.

        Supported search_types:
            ("pages",)
            ("issues",)
            ("pages", "issues")
        """

        normalized_id = _validate_audit_id(
            audit_id
        )

        normalized_query = _validate_query(
            query
        )

        selected_types = _validate_search_types(
            search_types
        )

        limit, offset = _validate_pagination(
            limit,
            offset,
        )

        store = self._open_store(
            normalized_id
        )

        # Each category needs enough candidates to support
        # the combined offset and limit.

        candidate_limit = min(
            MAX_SEARCH_LIMIT,
            limit + offset,
        )

        category_results: dict[str, list[dict[str, Any]]] = {}

        category_totals: dict[str, int] = {}

        try:

            if "pages" in selected_types:

                pages, page_total = self._search_pages(
                    store,
                    normalized_id,
                    normalized_query,
                    limit=candidate_limit,
                    offset=0,
                )

                category_results["pages"] = pages

                category_totals["pages"] = page_total

            if "issues" in selected_types:

                issues, issue_total = self._search_issues(
                    store,
                    normalized_id,
                    normalized_query,
                    limit=candidate_limit,
                    offset=0,
                )

                category_results["issues"] = issues

                category_totals["issues"] = issue_total

        finally:

            self._close_store(
                store
            )

        combined = []

        for category in selected_types:

            combined.extend(
                category_results.get(
                    category,
                    [],
                )
            )

        # SQL relevance ordering is preserved within each
        # category. This final stable ordering keeps pages
        # and findings predictable in the combined response.

        def result_sort_key(
            item: Mapping[str, Any],
        ) -> tuple[Any, ...]:

            result_type = item.get(
                "result_type",
                "",
            )

            if result_type == "page":

                identity = item.get(
                    "requested_url",
                    "",
                )

                record_id = item.get(
                    "page_id",
                    "",
                )

                category_rank = 0

            else:

                identity = item.get(
                    "title",
                    "",
                )

                record_id = item.get(
                    "finding_id",
                    "",
                )

                category_rank = 1

            return (
                category_rank,
                str(identity).casefold(),
                str(record_id),
            )

        combined.sort(
            key=result_sort_key
        )

        total = sum(
            category_totals.values()
        )

        return {
            "audit_id": normalized_id,
            "query": normalized_query,
            "result_type": "all",
            "search_types": list(selected_types),
            "total": total,
            "category_totals": category_totals,
            "limit": limit,
            "offset": offset,
            "results": combined[
                offset:offset + limit
            ],
        }


# ============================================================
# PUBLIC EXPORTS
# ============================================================

__all__ = [
    "DEFAULT_SEARCH_LIMIT",
    "MAX_SEARCH_LIMIT",
    "MAX_SEARCH_OFFSET",
    "MAX_QUERY_LENGTH",
    "SUPPORTED_SEARCH_TYPES",
    "SearchServiceError",
    "SearchAuditNotFoundError",
    "SearchConfigurationError",
    "SearchService",
]
