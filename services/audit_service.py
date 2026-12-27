
"""
SEO Auditor - Audit Application Service.

Coordinates audit creation, lifecycle transitions and reopening saved audits.

Persistence is delegated to the existing AuditArchive, SQLiteStore and
AuditRepository implementations. This module does not crawl websites,
run analysis, or create a second persistence abstraction.
"""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping

from storage.audit_archive import (
    AuditArchive,
    AuditArchiveEntry,
    AuditArchiveError,
    AuditNotFoundError as ArchiveAuditNotFoundError,
)
from storage.repositories.audits import AuditRepository


# ============================================================
# EXCEPTIONS
# ============================================================

class AuditServiceError(Exception):
    """Base exception for audit service operations."""


class AuditNotFoundError(AuditServiceError):
    """Raised when an audit cannot be found in its archive or database."""


class InvalidAuditTransitionError(AuditServiceError):
    """Raised when an audit lifecycle transition is not permitted."""


# ============================================================
# AUDIT SERVICE
# ============================================================

class AuditService:
    """Orchestrate audit lifecycle use cases using existing storage layers."""

    def __init__(
        self,
        archive: AuditArchive | None = None,
        *,
        archive_root: str | Path = "audits",
        app_version: str = "1.0.0",
    ) -> None:
        """Initialize the service without creating or opening an audit."""

        if archive is not None and not isinstance(archive, AuditArchive):
            raise TypeError("archive must be an AuditArchive instance.")

        if not isinstance(app_version, str) or not app_version.strip():
            raise ValueError("app_version must be a non-empty string.")

        if archive is not None and archive_root != "audits":
            raise ValueError(
                "Provide either archive or a custom archive_root, not both."
            )

        self.archive = archive or AuditArchive(
            root_dir=archive_root,
            app_version=app_version.strip(),
        )
        self.app_version = app_version.strip()

    # --------------------------------------------------------
    # INTERNAL HELPERS
    # --------------------------------------------------------

    @staticmethod
    def _utc_now() -> str:
        """Return a timezone-aware UTC timestamp in ISO 8601 format."""

        return (
            datetime.now(timezone.utc)
            .isoformat()
            .replace("+00:00", "Z")
        )

    @staticmethod
    def _validate_mapping(
        value: Mapping[str, Any] | None,
        field_name: str,
    ) -> dict[str, Any]:
        """Return a defensive dictionary copy of optional mapping input."""

        if value is None:
            return {}

        if not isinstance(value, Mapping):
            raise TypeError(f"{field_name} must be a mapping.")

        return dict(value)

    def _get_repository(
        self,
        audit_id: str,
    ) -> tuple[Any, AuditRepository]:
        """Open an audit database and construct its repository."""

        if not isinstance(audit_id, str) or not audit_id.strip():
            raise ValueError("audit_id must be a non-empty string.")

        store = self.archive.open_store(audit_id.strip())

        return store, AuditRepository(store)

    @staticmethod
    def _close_store(store: Any) -> None:
        """Close a database store."""

        close = getattr(store, "close", None)

        if callable(close):
            close()

    @staticmethod
    def _archive_summary(
        entry: AuditArchiveEntry,
    ) -> dict[str, Any]:
        """Return useful archive metadata for service responses."""

        return {
            "audit_id": entry.audit_id,
            "target": entry.target,
            "path": str(entry.path),
            "database_path": str(entry.database_path),
            "manifest_path": str(entry.manifest_path),
            "exports_path": str(entry.exports_path),
            "archived": entry.is_archived,
            "status": entry.status,
        }

    def _result(
        self,
        record: Mapping[str, Any],
        entry: AuditArchiveEntry,
    ) -> dict[str, Any]:
        """Build a consistent response without modifying stored records."""

        result = dict(record)
        result["archive"] = self._archive_summary(entry)

        return result

    def _open_record(
        self,
        audit_id: str,
    ) -> tuple[AuditArchiveEntry, dict[str, Any]]:
        """Open an archive and retrieve its canonical database record."""

        try:
            entry = self.archive.open_audit(audit_id)

            store, repository = self._get_repository(
                entry.audit_id
            )

        except ArchiveAuditNotFoundError as exc:

            raise AuditNotFoundError(
                str(exc)
            ) from exc

        except AuditArchiveError as exc:

            raise AuditServiceError(
                f"Unable to open audit archive: {exc}"
            ) from exc

        try:

            record = repository.get_audit(
                entry.audit_id
            )

        finally:

            self._close_store(store)

        if record is None:

            raise AuditNotFoundError(
                f"Audit '{audit_id}' exists in the archive "
                "but has no database record."
            )

        return entry, record

    def _sync_manifest(
        self,
        audit_id: str,
        *,
        status: str,
        started_at: str | None = None,
        completed_at: str | None = None,
    ) -> AuditArchiveEntry:
        """Keep archive manifest lifecycle fields aligned with SQLite."""

        updates: dict[str, Any] = {
            "status": status,
        }

        if started_at is not None:
            updates["started_at"] = started_at

        if completed_at is not None:
            updates["completed_at"] = completed_at

        return self.archive.update_manifest(
            audit_id,
            updates,
        )

    # --------------------------------------------------------
    # CREATE AUDIT
    # --------------------------------------------------------

    def create_audit(
        self,
        target: str,
        *,
        configuration: Mapping[str, Any] | None = None,
        metadata: Mapping[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Create the audit archive and its canonical SQLite audit record."""

        configuration_data = self._validate_mapping(
            configuration,
            "configuration",
        )

        metadata_data = self._validate_mapping(
            metadata,
            "metadata",
        )

        try:

            entry = self.archive.create_audit(
                target,
                audit_config=configuration_data,
                metadata=metadata_data,
            )

            store, repository = self._get_repository(
                entry.audit_id
            )

            try:

                # AuditArchive creates the database file.
                # Apply the versioned schema before writing
                # the first audit record.

                store.apply_migrations()

                schema_version = max(
                    1,
                    int(
                        getattr(
                            store,
                            "schema_version",
                            1,
                        )
                    ),
                )

                record = repository.create_audit(
                    target=entry.target,
                    configuration=configuration_data,
                    metadata=metadata_data,
                    audit_id=entry.audit_id,
                    normalized_site=str(
                        entry.manifest.get(
                            "normalized_site",
                            "",
                        )
                    ),
                    status="pending",
                    app_version=self.app_version,
                    schema_version=schema_version,
                )

            finally:

                self._close_store(store)

            entry = self._sync_manifest(
                entry.audit_id,
                status="pending",
            )

            return self._result(
                record,
                entry,
            )

        except Exception as exc:

            # If the archive was created but database
            # initialization failed, mark its manifest
            # as failed where possible.

            created_entry = locals().get("entry")

            if created_entry is not None:

                try:

                    self.archive.update_manifest(
                        created_entry.audit_id,
                        {
                            "status": "failed",
                            "creation_error": str(exc)[:500],
                        },
                    )

                except Exception:
                    pass

            if isinstance(
                exc,
                (
                    TypeError,
                    ValueError,
                    AuditServiceError,
                ),
            ):
                raise

            raise AuditServiceError(
                f"Unable to create audit: {exc}"
            ) from exc

    # --------------------------------------------------------
    # START AUDIT
    # --------------------------------------------------------

    def start_audit(
        self,
        audit_id: str,
    ) -> dict[str, Any]:
        """Move a pending or paused audit into the running state."""

        entry, record = self._open_record(
            audit_id
        )

        current_status = str(
            record.get("status", "")
        ).lower()

        if current_status not in {
            "pending",
            "created",
            "paused",
        }:

            raise InvalidAuditTransitionError(
                f"Cannot start audit '{audit_id}' "
                f"from status '{current_status}'."
            )

        started_at = (
            record.get("started_at")
            or self._utc_now()
        )

        store, repository = self._get_repository(
            entry.audit_id
        )

        try:

            updated = repository.update_status(
                entry.audit_id,
                "running",
                started_at=started_at,
            )

        finally:

            self._close_store(store)

        entry = self._sync_manifest(
            entry.audit_id,
            status="running",
            started_at=started_at,
        )

        return self._result(
            updated,
            entry,
        )

    # --------------------------------------------------------
    # COMPLETE AUDIT
    # --------------------------------------------------------

    def complete_audit(
        self,
        audit_id: str,
        *,
        coverage: Mapping[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Mark a running audit as completed and optionally save coverage."""

        coverage_data = self._validate_mapping(
            coverage,
            "coverage",
        )

        entry, record = self._open_record(
            audit_id
        )

        current_status = str(
            record.get("status", "")
        ).lower()

        if current_status != "running":

            raise InvalidAuditTransitionError(
                f"Cannot complete audit '{audit_id}' "
                f"from status '{current_status}'."
            )

        completed_at = self._utc_now()

        store, repository = self._get_repository(
            entry.audit_id
        )

        try:

            if coverage is not None:

                repository.update_coverage(
                    entry.audit_id,
                    coverage_data,
                )

            updated = repository.update_status(
                entry.audit_id,
                "completed",
                completed_at=completed_at,
            )

        finally:

            self._close_store(store)

        entry = self._sync_manifest(
            entry.audit_id,
            status="completed",
            completed_at=completed_at,
        )

        return self._result(
            updated,
            entry,
        )

    # --------------------------------------------------------
    # REOPEN SAVED AUDIT
    # --------------------------------------------------------

    def reopen_audit(
        self,
        audit_id: str,
    ) -> dict[str, Any]:
        """Reopen a saved audit without restarting or modifying it."""

        entry, record = self._open_record(
            audit_id
        )

        return self._result(
            record,
            entry,
        )

    # --------------------------------------------------------
    # READ AUDITS
    # --------------------------------------------------------

    def get_audit(
        self,
        audit_id: str,
    ) -> dict[str, Any]:
        """Retrieve one audit and its archive metadata."""

        entry, record = self._open_record(
            audit_id
        )

        return self._result(
            record,
            entry,
        )

    def list_audits(
        self,
        *,
        include_archived: bool = True,
        normalized_site: str | None = None,
        status: str | None = None,
        search: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> list[dict[str, Any]]:
        """List saved audits with filtering and pagination."""

        if (
            isinstance(limit, bool)
            or not isinstance(limit, int)
            or limit < 1
        ):

            raise ValueError(
                "limit must be a positive integer."
            )

        if (
            isinstance(offset, bool)
            or not isinstance(offset, int)
            or offset < 0
        ):

            raise ValueError(
                "offset must be a non-negative integer."
            )

        if status is not None:

            status = str(status).strip().lower()

            if not status:

                raise ValueError(
                    "status cannot be empty."
                )

        if search is not None:
            search = str(search).strip()

        entries = self.archive.list_audits(
            include_archived=include_archived,
            normalized_site=normalized_site,
        )

        filtered: list[AuditArchiveEntry] = []

        for entry in entries:

            if (
                status is not None
                and entry.status.lower() != status
            ):
                continue

            if (
                search
                and search.casefold() not in entry.target.casefold()
            ):
                continue

            filtered.append(entry)

        selected = filtered[
            offset:offset + min(limit, 1000)
        ]

        results: list[dict[str, Any]] = []

        for entry in selected:

            try:

                results.append(
                    self.get_audit(
                        entry.audit_id
                    )
                )

            except AuditNotFoundError:

                # An archive manifest without its
                # canonical database record is not
                # a usable audit record.

                continue

        return results


# ============================================================
# PUBLIC EXPORTS
# ============================================================

__all__ = [
    "AuditServiceError",
    "AuditNotFoundError",
    "InvalidAuditTransitionError",
    "AuditService",
]
