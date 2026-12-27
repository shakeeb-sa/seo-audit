
"""
SEO Auditor - Canonical Application Query Service.

Provides the shared read/query layer used by:
- FastAPI routes.
- Dashboard data endpoints.
- Reporting and export services.
- Audit overview and inspection workflows.

Architecture:
- SQLite is the authoritative source of structured records.
- Existing repositories own SQL, filtering and serialization.
- This service coordinates repository access.
- Every query is scoped to an audit.
- Database access is read-only.
- No independent SQL query implementation is introduced here.

Supported repositories:
- AuditRepository
- PageRepository
- FindingRepository
- LinkRepository
- ResourceRepository
- DiagnosticRepository

Python: 3.11+
External dependencies: None beyond the existing project.
"""

from __future__ import annotations

from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator, Mapping

from storage.audit_archive import (
    AuditArchive,
    AuditArchiveError,
    AuditNotFoundError as ArchiveAuditNotFoundError,
)

from storage.repositories.audits import AuditRepository
from storage.repositories.pages import PageRepository
from storage.repositories.findings import FindingRepository
from storage.repositories.links import LinkRepository
from storage.repositories.resources import ResourceRepository
from storage.repositories.diagnostics import DiagnosticRepository


# ============================================================
# CONSTANTS
# ============================================================

DEFAULT_PAGE_SIZE = 50

MAX_PAGE_SIZE = 1000

DEFAULT_AUDIT_LIST_SIZE = 50

MAX_AUDIT_LIST_SIZE = 1000


# ============================================================
# EXCEPTIONS
# ============================================================

class QueryServiceError(Exception):
    """Base exception for query service operations."""


class QueryAuditNotFoundError(QueryServiceError):
    """Raised when the requested audit does not exist."""


class QueryConfigurationError(QueryServiceError):
    """Raised when query configuration is invalid."""


# ============================================================
# VALIDATION HELPERS
# ============================================================

def _validate_identifier(
    value: str,
    field_name: str,
) -> str:
    """Validate an audit or record identifier."""

    if not isinstance(value, str):

        raise QueryConfigurationError(
            f"{field_name} must be a string."
        )

    normalized = value.strip()

    if not normalized:

        raise QueryConfigurationError(
            f"{field_name} cannot be empty."
        )

    if len(normalized) > 200:

        raise QueryConfigurationError(
            f"{field_name} exceeds the maximum length."
        )

    return normalized


def _validate_limit_offset(
    limit: int,
    offset: int,
    *,
    maximum: int = MAX_PAGE_SIZE,
) -> tuple[int, int]:
    """Validate pagination values."""

    if (
        isinstance(limit, bool)
        or not isinstance(limit, int)
        or not 1 <= limit <= maximum
    ):

        raise QueryConfigurationError(
            f"limit must be between 1 and {maximum}."
        )

    if (
        isinstance(offset, bool)
        or not isinstance(offset, int)
        or offset < 0
    ):

        raise QueryConfigurationError(
            "offset must be a non-negative integer."
        )

    return limit, offset


def _validate_optional_text(
    value: str | None,
    field_name: str,
) -> str | None:
    """Normalize an optional text filter."""

    if value is None:
        return None

    if not isinstance(value, str):

        raise QueryConfigurationError(
            f"{field_name} must be a string or None."
        )

    normalized = value.strip()

    return normalized or None


# ============================================================
# QUERY SERVICE
# ============================================================

class QueryService:
    """
    Shared read-only query service for canonical audit data.

    Example:

        service = QueryService(
            archive_root="audits"
        )

        pages = service.list_pages(
            audit_id,
            limit=50,
        )

        profile = service.get_page_profile(
            audit_id,
            page_id,
        )

        summary = service.get_audit_overview(
            audit_id,
        )

    A caller may also provide an existing AuditArchive instance.
    """

    def __init__(
        self,
        archive: AuditArchive | None = None,
        *,
        archive_root: str | Path = "audits",
    ) -> None:
        """Initialize the query service."""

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
    # INTERNAL AUDIT ACCESS
    # --------------------------------------------------------

    @contextmanager
    def _repositories(
        self,
        audit_id: str,
    ) -> Iterator[dict[str, Any]]:
        """
        Open an existing audit database and its repositories.

        The database is opened read-only so query operations
        cannot accidentally modify canonical audit records.
        """

        normalized_id = _validate_identifier(
            audit_id,
            "audit_id",
        )

        try:

            entry = self.archive.open_audit(
                normalized_id
            )

            store = self.archive.open_store(
                entry.audit_id,
                readonly=True,
            )

        except ArchiveAuditNotFoundError as exc:

            raise QueryAuditNotFoundError(
                f"Audit '{normalized_id}' was not found."
            ) from exc

        except AuditArchiveError as exc:

            raise QueryServiceError(
                f"Unable to open audit '{normalized_id}': {exc}"
            ) from exc

        repositories = {
            "audit": AuditRepository(store),
            "pages": PageRepository(store),
            "findings": FindingRepository(store),
            "links": LinkRepository(store),
            "resources": ResourceRepository(store),
            "diagnostics": DiagnosticRepository(store),
        }

        try:

            yield repositories

        finally:

            store.close()

    @staticmethod
    def _normalize_filters(
        filters: Mapping[str, Any],
        *,
        allowed: set[str],
        operation: str,
    ) -> dict[str, Any]:
        """Reject unsupported repository filters."""

        unknown = set(filters) - allowed

        if unknown:

            names = ", ".join(
                sorted(unknown)
            )

            raise QueryConfigurationError(
                f"Unsupported filters for {operation}: {names}"
            )

        return {
            key: value
            for key, value in filters.items()
            if value is not None
        }

    # --------------------------------------------------------
    # AUDIT QUERIES
    # --------------------------------------------------------

    def get_audit(
        self,
        audit_id: str,
    ) -> dict[str, Any]:
        """Retrieve one canonical audit record."""

        with self._repositories(
            audit_id
        ) as repositories:

            record = repositories["audit"].get_audit(
                audit_id
            )

            if record is None:

                raise QueryAuditNotFoundError(
                    f"Audit '{audit_id}' has no database record."
                )

            return record

    def list_audits(
        self,
        *,
        status: str | None = None,
        search: str | None = None,
        include_archived: bool = True,
        limit: int = DEFAULT_AUDIT_LIST_SIZE,
        offset: int = 0,
    ) -> list[dict[str, Any]]:
        """
        List audits from the archive.

        Audit listing is archive-level because each audit has
        its own independent SQLite database.
        """

        limit, offset = _validate_limit_offset(
            limit,
            offset,
            maximum=MAX_AUDIT_LIST_SIZE,
        )

        normalized_status = _validate_optional_text(
            status,
            "status",
        )

        normalized_search = _validate_optional_text(
            search,
            "search",
        )

        entries = self.archive.list_audits(
            include_archived=include_archived,
        )

        results = []

        for entry in entries:

            if (
                normalized_status is not None
                and entry.status.lower() != normalized_status.lower()
            ):
                continue

            if (
                normalized_search is not None
                and normalized_search.casefold()
                not in entry.target.casefold()
            ):
                continue

            results.append({
                "audit_id": entry.audit_id,
                "target": entry.target,
                "status": entry.status,
                "archived": entry.is_archived,
                "path": str(entry.path),
                "database_path": str(entry.database_path),
            })

        results.sort(
            key=lambda item: item["audit_id"],
            reverse=True,
        )

        return results[
            offset:offset + limit
        ]

    # --------------------------------------------------------
    # PAGE QUERIES
    # --------------------------------------------------------

    def get_page(
        self,
        audit_id: str,
        page_id: str,
    ) -> dict[str, Any] | None:
        """Retrieve one page by its page ID."""

        normalized_page_id = _validate_identifier(
            page_id,
            "page_id",
        )

        with self._repositories(
            audit_id
        ) as repositories:

            return repositories["pages"].get_page(
                normalized_page_id,
                audit_id=audit_id,
            )

    def get_page_by_url(
        self,
        audit_id: str,
        url: str,
    ) -> dict[str, Any] | None:
        """Retrieve a page by its requested URL."""

        normalized_url = _validate_optional_text(
            url,
            "url",
        )

        if normalized_url is None:

            raise QueryConfigurationError(
                "url cannot be empty."
            )

        with self._repositories(
            audit_id
        ) as repositories:

            return repositories["pages"].get_page_by_url(
                audit_id,
                normalized_url,
            )

    def get_page_profile(
        self,
        audit_id: str,
        page_id: str,
    ) -> dict[str, Any] | None:
        """Retrieve the complete canonical page profile."""

        normalized_page_id = _validate_identifier(
            page_id,
            "page_id",
        )

        with self._repositories(
            audit_id
        ) as repositories:

            return repositories["pages"].get_page_profile(
                audit_id,
                normalized_page_id,
            )

    def list_pages(
        self,
        audit_id: str,
        *,
        status: str | None = None,
        page_type: str | None = None,
        http_status: int | None = None,
        indexable: bool | None = None,
        depth: int | None = None,
        search: str | None = None,
        sort_by: str = "requested_url",
        sort_order: str = "asc",
        limit: int = DEFAULT_PAGE_SIZE,
        offset: int = 0,
    ) -> list[dict[str, Any]]:
        """Return filtered and paginated page records."""

        limit, offset = _validate_limit_offset(
            limit,
            offset,
        )

        filters = {
            "status": status,
            "page_type": page_type,
            "http_status": http_status,
            "indexable": indexable,
            "depth": depth,
            "search": search,
            "sort_by": sort_by,
            "sort_order": sort_order,
        }

        with self._repositories(
            audit_id
        ) as repositories:

            return repositories["pages"].list_pages(
                audit_id,
                limit=limit,
                offset=offset,
                **filters,
            )

    def count_pages(
        self,
        audit_id: str,
        *,
        status: str | None = None,
        page_type: str | None = None,
        http_status: int | None = None,
        indexable: bool | None = None,
        depth: int | None = None,
        search: str | None = None,
    ) -> int:
        """Count matching pages without loading all records."""

        filters = {
            "status": status,
            "page_type": page_type,
            "http_status": http_status,
            "indexable": indexable,
            "depth": depth,
            "search": search,
        }

        with self._repositories(
            audit_id
        ) as repositories:

            return repositories["pages"].count_pages(
                audit_id,
                **filters,
            )

    # --------------------------------------------------------
    # FINDING QUERIES
    # --------------------------------------------------------

    def get_finding(
        self,
        audit_id: str,
        finding_id: str,
    ) -> dict[str, Any] | None:
        """Retrieve one finding."""

        normalized_id = _validate_identifier(
            finding_id,
            "finding_id",
        )

        with self._repositories(
            audit_id
        ) as repositories:

            return repositories["findings"].get_finding(
                normalized_id,
                audit_id=audit_id,
            )

    def list_findings(
        self,
        audit_id: str,
        *,
        finding_type: str | None = None,
        severity: str | None = None,
        priority: str | None = None,
        category_id: str | None = None,
        rule_id: str | None = None,
        status: str | None = None,
        entity_type: str | None = None,
        entity_id: str | None = None,
        page_id: str | None = None,
        source: str | None = None,
        search: str | None = None,
        sort_by: str = "created_at",
        sort_order: str = "desc",
        limit: int = DEFAULT_PAGE_SIZE,
        offset: int = 0,
    ) -> list[dict[str, Any]]:
        """Return filtered and paginated findings."""

        limit, offset = _validate_limit_offset(
            limit,
            offset,
        )

        filters = {
            "finding_type": finding_type,
            "severity": severity,
            "priority": priority,
            "category_id": category_id,
            "rule_id": rule_id,
            "status": status,
            "entity_type": entity_type,
            "entity_id": entity_id,
            "page_id": page_id,
            "source": source,
            "search": search,
            "sort_by": sort_by,
            "sort_order": sort_order,
        }

        with self._repositories(
            audit_id
        ) as repositories:

            return repositories["findings"].list_findings(
                audit_id,
                limit=limit,
                offset=offset,
                **filters,
            )

    def list_confirmed_issues(
        self,
        audit_id: str,
        *,
        severity: str | None = None,
        priority: str | None = None,
        status: str | None = None,
        limit: int = DEFAULT_PAGE_SIZE,
        offset: int = 0,
    ) -> list[dict[str, Any]]:
        """Return confirmed SEO issues only."""

        limit, offset = _validate_limit_offset(
            limit,
            offset,
        )

        with self._repositories(
            audit_id
        ) as repositories:

            return repositories["findings"].list_confirmed_issues(
                audit_id,
                severity=severity,
                priority=priority,
                status=status,
                limit=limit,
                offset=offset,
            )

    def count_findings(
        self,
        audit_id: str,
        *,
        finding_type: str | None = None,
        severity: str | None = None,
        priority: str | None = None,
        category_id: str | None = None,
        rule_id: str | None = None,
        status: str | None = None,
        entity_type: str | None = None,
        entity_id: str | None = None,
        page_id: str | None = None,
        source: str | None = None,
        search: str | None = None,
    ) -> int:
        """Count matching findings."""

        filters = {
            "finding_type": finding_type,
            "severity": severity,
            "priority": priority,
            "category_id": category_id,
            "rule_id": rule_id,
            "status": status,
            "entity_type": entity_type,
            "entity_id": entity_id,
            "page_id": page_id,
            "source": source,
            "search": search,
        }

        with self._repositories(
            audit_id
        ) as repositories:

            return repositories["findings"].count_findings(
                audit_id,
                **filters,
            )

    def get_finding_summary(
        self,
        audit_id: str,
    ) -> dict[str, Any]:
        """Return canonical finding classification and severity counts."""

        with self._repositories(
            audit_id
        ) as repositories:

            return repositories["findings"].get_finding_summary(
                audit_id
            )

    def get_findings_by_page(
        self,
        audit_id: str,
        page_id: str,
        *,
        limit: int = DEFAULT_PAGE_SIZE,
        offset: int = 0,
    ) -> list[dict[str, Any]]:
        """Return findings associated with a page."""

        normalized_page_id = _validate_identifier(
            page_id,
            "page_id",
        )

        limit, offset = _validate_limit_offset(
            limit,
            offset,
        )

        with self._repositories(
            audit_id
        ) as repositories:

            return repositories["findings"].get_findings_by_page(
                audit_id,
                normalized_page_id,
                limit=limit,
                offset=offset,
            )

    # --------------------------------------------------------
    # LINK QUERIES
    # --------------------------------------------------------

    def get_link(
        self,
        audit_id: str,
        link_id: str,
    ) -> dict[str, Any] | None:
        """Retrieve one link."""

        normalized_id = _validate_identifier(
            link_id,
            "link_id",
        )

        with self._repositories(
            audit_id
        ) as repositories:

            return repositories["links"].get_link(
                normalized_id,
                audit_id=audit_id,
            )

    def list_links(
        self,
        audit_id: str,
        *,
        source_page_id: str | None = None,
        destination_page_id: str | None = None,
        scope: str | None = None,
        link_type: str | None = None,
        placement: str | None = None,
        source: str | None = None,
        destination_status: str | None = None,
        nofollow: bool | None = None,
        sponsored: bool | None = None,
        ugc: bool | None = None,
        image_anchor: bool | None = None,
        hidden: bool | None = None,
        search: str | None = None,
        sort_by: str = "occurrence",
        sort_order: str = "asc",
        limit: int = DEFAULT_PAGE_SIZE,
        offset: int = 0,
    ) -> list[dict[str, Any]]:
        """Return filtered and paginated links."""

        limit, offset = _validate_limit_offset(
            limit,
            offset,
        )

        filters = {
            "source_page_id": source_page_id,
            "destination_page_id": destination_page_id,
            "scope": scope,
            "link_type": link_type,
            "placement": placement,
            "source": source,
            "destination_status": destination_status,
            "nofollow": nofollow,
            "sponsored": sponsored,
            "ugc": ugc,
            "image_anchor": image_anchor,
            "hidden": hidden,
            "search": search,
            "sort_by": sort_by,
            "sort_order": sort_order,
        }

        with self._repositories(
            audit_id
        ) as repositories:

            return repositories["links"].list_links(
                audit_id,
                limit=limit,
                offset=offset,
                **filters,
            )

    def count_links(
        self,
        audit_id: str,
        *,
        source_page_id: str | None = None,
        destination_page_id: str | None = None,
        scope: str | None = None,
        link_type: str | None = None,
        placement: str | None = None,
        destination_status: str | None = None,
        nofollow: bool | None = None,
        sponsored: bool | None = None,
        ugc: bool | None = None,
        search: str | None = None,
    ) -> int:
        """Count matching links."""

        filters = {
            "source_page_id": source_page_id,
            "destination_page_id": destination_page_id,
            "scope": scope,
            "link_type": link_type,
            "placement": placement,
            "destination_status": destination_status,
            "nofollow": nofollow,
            "sponsored": sponsored,
            "ugc": ugc,
            "search": search,
        }

        with self._repositories(
            audit_id
        ) as repositories:

            return repositories["links"].count_links(
                audit_id,
                **filters,
            )

    def get_anchor_texts(
        self,
        audit_id: str,
        *,
        destination_url: str | None = None,
        destination_page_id: str | None = None,
        source_page_id: str | None = None,
        limit: int = 500,
        offset: int = 0,
    ) -> list[dict[str, Any]]:
        """Retrieve anchor text observations."""

        limit, offset = _validate_limit_offset(
            limit,
            offset,
        )

        with self._repositories(
            audit_id
        ) as repositories:

            return repositories["links"].get_anchor_texts(
                audit_id,
                destination_url=destination_url,
                destination_page_id=destination_page_id,
                source_page_id=source_page_id,
                limit=limit,
                offset=offset,
            )

    def get_anchor_text_summary(
        self,
        audit_id: str,
        *,
        destination_page_id: str | None = None,
        destination_url: str | None = None,
    ) -> dict[str, Any]:
        """Return aggregated anchor text information."""

        with self._repositories(
            audit_id
        ) as repositories:

            return repositories["links"].get_anchor_text_summary(
                audit_id,
                destination_page_id=destination_page_id,
                destination_url=destination_url,
            )

    # --------------------------------------------------------
    # RESOURCE QUERIES
    # --------------------------------------------------------

    def get_resource(
        self,
        audit_id: str,
        resource_id: str,
    ) -> dict[str, Any] | None:
        """Retrieve one resource."""

        normalized_id = _validate_identifier(
            resource_id,
            "resource_id",
        )

        with self._repositories(
            audit_id
        ) as repositories:

            return repositories["resources"].get_resource(
                normalized_id,
                audit_id=audit_id,
            )

    def list_resources(
        self,
        audit_id: str,
        *,
        page_id: str | None = None,
        resource_type: str | None = None,
        status_state: str | None = None,
        hostname: str | None = None,
        third_party: bool | None = None,
        browser_observed: bool | None = None,
        html_referenced: bool | None = None,
        search: str | None = None,
        sort_by: str = "url",
        sort_order: str = "asc",
        limit: int = DEFAULT_PAGE_SIZE,
        offset: int = 0,
    ) -> list[dict[str, Any]]:
        """Return filtered and paginated resources."""

        limit, offset = _validate_limit_offset(
            limit,
            offset,
        )

        filters = {
            "page_id": page_id,
            "resource_type": resource_type,
            "status_state": status_state,
            "hostname": hostname,
            "third_party": third_party,
            "browser_observed": browser_observed,
            "html_referenced": html_referenced,
            "search": search,
            "sort_by": sort_by,
            "sort_order": sort_order,
        }

        with self._repositories(
            audit_id
        ) as repositories:

            return repositories["resources"].list_resources(
                audit_id,
                limit=limit,
                offset=offset,
                **filters,
            )

    def count_resources(
        self,
        audit_id: str,
        *,
        resource_type: str | None = None,
        status_state: str | None = None,
        third_party: bool | None = None,
        search: str | None = None,
    ) -> int:
        """Count matching resources."""

        filters = {
            "resource_type": resource_type,
            "status_state": status_state,
            "third_party": third_party,
            "search": search,
        }

        with self._repositories(
            audit_id
        ) as repositories:

            return repositories["resources"].count_resources(
                audit_id,
                **filters,
            )

    def list_resource_occurrences(
        self,
        audit_id: str,
        *,
        resource_id: str | None = None,
        page_id: str | None = None,
        source: str | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> list[dict[str, Any]]:
        """Retrieve individual resource occurrences."""

        limit, offset = _validate_limit_offset(
            limit,
            offset,
        )

        with self._repositories(
            audit_id
        ) as repositories:

            return repositories["resources"].list_occurrences(
                audit_id,
                resource_id=resource_id,
                page_id=page_id,
                source=source,
                limit=limit,
                offset=offset,
            )

    def get_page_resources(
        self,
        audit_id: str,
        page_id: str,
        *,
        limit: int = 100,
        offset: int = 0,
    ) -> list[dict[str, Any]]:
        """Retrieve resources associated with a page."""

        normalized_page_id = _validate_identifier(
            page_id,
            "page_id",
        )

        limit, offset = _validate_limit_offset(
            limit,
            offset,
        )

        with self._repositories(
            audit_id
        ) as repositories:

            return repositories["resources"].get_page_resources(
                audit_id,
                normalized_page_id,
                limit=limit,
                offset=offset,
            )

    def get_resource_pages(
        self,
        audit_id: str,
        resource_id: str,
        *,
        limit: int = 100,
        offset: int = 0,
    ) -> list[dict[str, Any]]:
        """Retrieve pages that reference a resource."""

        normalized_resource_id = _validate_identifier(
            resource_id,
            "resource_id",
        )

        limit, offset = _validate_limit_offset(
            limit,
            offset,
        )

        with self._repositories(
            audit_id
        ) as repositories:

            return repositories["resources"].get_resource_pages(
                audit_id,
                normalized_resource_id,
                limit=limit,
                offset=offset,
            )

    def count_resource_occurrences(
        self,
        audit_id: str,
        *,
        resource_id: str | None = None,
        page_id: str | None = None,
    ) -> int:
        """Count resource occurrences."""

        with self._repositories(
            audit_id
        ) as repositories:

            return repositories["resources"].count_occurrences(
                audit_id,
                resource_id=resource_id,
                page_id=page_id,
            )

    # --------------------------------------------------------
    # DIAGNOSTIC QUERIES
    # --------------------------------------------------------

    def get_diagnostic(
        self,
        audit_id: str,
        diagnostic_id: str,
    ) -> dict[str, Any] | None:
        """Retrieve one diagnostic."""

        normalized_id = _validate_identifier(
            diagnostic_id,
            "diagnostic_id",
        )

        with self._repositories(
            audit_id
        ) as repositories:

            return repositories["diagnostics"].get_diagnostic(
                normalized_id,
                audit_id=audit_id,
            )

    def list_diagnostics(
        self,
        audit_id: str,
        *,
        severity: str | None = None,
        category: str | None = None,
        stage: str | None = None,
        status: str | None = None,
        operation_outcome: str | None = None,
        source: str | None = None,
        page_id: str | None = None,
        resource_id: str | None = None,
        url: str | None = None,
        blocked: bool | None = None,
        partial: bool | None = None,
        retryable: bool | None = None,
        search: str | None = None,
        sort_by: str = "first_seen_at",
        sort_order: str = "desc",
        limit: int = DEFAULT_PAGE_SIZE,
        offset: int = 0,
    ) -> list[dict[str, Any]]:
        """Return filtered and paginated diagnostics."""

        limit, offset = _validate_limit_offset(
            limit,
            offset,
        )

        filters = {
            "severity": severity,
            "category": category,
            "stage": stage,
            "status": status,
            "operation_outcome": operation_outcome,
            "source": source,
            "page_id": page_id,
            "resource_id": resource_id,
            "url": url,
            "blocked": blocked,
            "partial": partial,
            "retryable": retryable,
            "search": search,
            "sort_by": sort_by,
            "sort_order": sort_order,
        }

        with self._repositories(
            audit_id
        ) as repositories:

            return repositories["diagnostics"].list_diagnostics(
                audit_id,
                limit=limit,
                offset=offset,
                **filters,
            )

    def count_diagnostics(
        self,
        audit_id: str,
        *,
        severity: str | None = None,
        category: str | None = None,
        stage: str | None = None,
        status: str | None = None,
        operation_outcome: str | None = None,
        source: str | None = None,
        page_id: str | None = None,
        resource_id: str | None = None,
        url: str | None = None,
        blocked: bool | None = None,
        partial: bool | None = None,
        retryable: bool | None = None,
        search: str | None = None,
    ) -> int:
        """Count matching diagnostics."""

        filters = {
            "severity": severity,
            "category": category,
            "stage": stage,
            "status": status,
            "operation_outcome": operation_outcome,
            "source": source,
            "page_id": page_id,
            "resource_id": resource_id,
            "url": url,
            "blocked": blocked,
            "partial": partial,
            "retryable": retryable,
            "search": search,
        }

        with self._repositories(
            audit_id
        ) as repositories:

            return repositories["diagnostics"].count_diagnostics(
                audit_id,
                **filters,
            )

    def get_diagnostic_summary(
        self,
        audit_id: str,
    ) -> dict[str, Any]:
        """Return diagnostic counts by severity, category and stage."""

        with self._repositories(
            audit_id
        ) as repositories:

            return repositories["diagnostics"].get_diagnostic_summary(
                audit_id
            )

    def get_diagnostics_by_page(
        self,
        audit_id: str,
        page_id: str,
        *,
        limit: int = 100,
        offset: int = 0,
    ) -> list[dict[str, Any]]:
        """Retrieve diagnostics associated with a page."""

        normalized_page_id = _validate_identifier(
            page_id,
            "page_id",
        )

        limit, offset = _validate_limit_offset(
            limit,
            offset,
        )

        with self._repositories(
            audit_id
        ) as repositories:

            return repositories["diagnostics"].get_diagnostics_by_page(
                audit_id,
                normalized_page_id,
                limit=limit,
                offset=offset,
            )

    def get_diagnostics_by_resource(
        self,
        audit_id: str,
        resource_id: str,
        *,
        limit: int = 100,
        offset: int = 0,
    ) -> list[dict[str, Any]]:
        """Retrieve diagnostics associated with a resource."""

        normalized_resource_id = _validate_identifier(
            resource_id,
            "resource_id",
        )

        limit, offset = _validate_limit_offset(
            limit,
            offset,
        )

        with self._repositories(
            audit_id
        ) as repositories:

            return repositories["diagnostics"].get_diagnostics_by_resource(
                audit_id,
                normalized_resource_id,
                limit=limit,
                offset=offset,
            )

    # --------------------------------------------------------
    # AUDIT OVERVIEW
    # --------------------------------------------------------

    def get_audit_overview(
        self,
        audit_id: str,
    ) -> dict[str, Any]:
        """
        Return a combined audit overview.

        This method aggregates canonical repository summaries.
        It does not calculate or invent SEO findings.
        """

        with self._repositories(
            audit_id
        ) as repositories:

            audit = repositories["audit"].get_audit(
                audit_id
            )

            if audit is None:

                raise QueryAuditNotFoundError(
                    f"Audit '{audit_id}' has no database record."
                )

            pages = repositories["pages"]
            findings = repositories["findings"]
            links = repositories["links"]
            resources = repositories["resources"]
            diagnostics = repositories["diagnostics"]

            return {
                "audit_id": audit_id,
                "audit": audit,
                "counts": {
                    "pages": pages.count_pages(
                        audit_id
                    ),
                    "links": links.count_links(
                        audit_id
                    ),
                    "resources": resources.count_resources(
                        audit_id
                    ),
                    "findings": findings.count_findings(
                        audit_id
                    ),
                    "confirmed_issues": findings.count_findings(
                        audit_id,
                        finding_type="confirmed_issue",
                    ),
                    "diagnostics": diagnostics.count_diagnostics(
                        audit_id
                    ),
                },
                "findings": findings.get_finding_summary(
                    audit_id
                ),
                "diagnostics": diagnostics.get_diagnostic_summary(
                    audit_id
                ),
            }


# ============================================================
# PUBLIC EXPORTS
# ============================================================

__all__ = [
    "DEFAULT_PAGE_SIZE",
    "MAX_PAGE_SIZE",
    "DEFAULT_AUDIT_LIST_SIZE",
    "MAX_AUDIT_LIST_SIZE",
    "QueryServiceError",
    "QueryAuditNotFoundError",
    "QueryConfigurationError",
    "QueryService",
]
