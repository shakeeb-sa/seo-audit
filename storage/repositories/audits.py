
"""
Audit repository.

Responsibilities:
- Create audit records.
- Retrieve individual audits.
- List audits with pagination and filtering.
- Update audit status and lifecycle timestamps.
- Read and update audit configuration.
- Read and update crawl coverage and metadata.

SQLite is the authoritative source of structured audit data.
"""

from __future__ import annotations

import json
import uuid

from datetime import datetime, timezone
from enum import Enum
from typing import Any, Mapping


class AuditRepository:
    """
    Repository for audit-level database operations.

    Parameters
    ----------
    store:
        An initialized SQLiteStore instance.

    Expected SQLiteStore methods
    ----------------------------
    execute(sql, parameters=())
    fetchone(sql, parameters=())
    fetchall(sql, parameters=())
    """

    def __init__(self, store: Any) -> None:
        self.store = store

    # --------------------------------------------------------
    # Internal helpers
    # --------------------------------------------------------

    @staticmethod
    def _utc_now() -> str:
        """Return the current UTC timestamp in ISO 8601 format."""

        return (
            datetime.now(timezone.utc)
            .isoformat()
            .replace("+00:00", "Z")
        )

    @staticmethod
    def _serialize(value: Any) -> Any:
        """Convert supported Python values into JSON-safe values."""

        if isinstance(value, Enum):
            return value.value

        if isinstance(value, datetime):
            return value.isoformat()

        if hasattr(value, "model_dump"):
            return value.model_dump(mode="json")

        if hasattr(value, "model_dump_json"):
            return json.loads(value.model_dump_json())

        if isinstance(value, Mapping):
            return {
                str(key): AuditRepository._serialize(item)
                for key, item in value.items()
            }

        if isinstance(value, (list, tuple)):
            return [
                AuditRepository._serialize(item)
                for item in value
            ]

        return value

    @classmethod
    def _json_dump(cls, value: Any) -> str:
        """Serialize a value into deterministic JSON."""

        return json.dumps(
            cls._serialize(value),
            ensure_ascii=False,
            sort_keys=True,
        )

    @staticmethod
    def _row_to_dict(row: Any) -> dict[str, Any] | None:
        """Convert a SQLite row into a dictionary."""

        if row is None:
            return None

        return dict(row)

    @classmethod
    def _deserialize_record(
        cls,
        row: Any,
    ) -> dict[str, Any] | None:
        """Convert a database row into an application record."""

        record = cls._row_to_dict(row)

        if record is None:
            return None

        json_fields = {
            "configuration_json": "configuration",
            "coverage_json": "coverage",
            "metadata_json": "metadata",
        }

        for database_field, application_field in json_fields.items():
            raw_value = record.pop(database_field, None)

            if raw_value:
                try:
                    record[application_field] = json.loads(raw_value)
                except (TypeError, ValueError):
                    record[application_field] = {}
            else:
                record[application_field] = {}

        record["archived"] = bool(record.get("archived", 0))

        return record

    @staticmethod
    def _normalize_status(status: Any) -> str:
        """Normalize enum or string audit statuses."""

        if isinstance(status, Enum):
            status = status.value

        normalized = str(status).strip().lower()

        if not normalized:
            raise ValueError("Audit status cannot be empty.")

        return normalized

    @staticmethod
    def _validate_pagination(
        limit: int,
        offset: int,
    ) -> tuple[int, int]:
        """Validate and constrain pagination values."""

        if isinstance(limit, bool) or not isinstance(limit, int):
            raise TypeError("limit must be an integer.")

        if isinstance(offset, bool) or not isinstance(offset, int):
            raise TypeError("offset must be an integer.")

        if limit < 1:
            raise ValueError("limit must be at least 1.")

        if offset < 0:
            raise ValueError("offset cannot be negative.")

        return min(limit, 1000), offset

    def _require_audit(self, audit_id: str) -> dict[str, Any]:
        """Retrieve an audit or raise an informative error."""

        record = self.get_audit(audit_id)

        if record is None:
            raise LookupError(
                f"Audit '{audit_id}' does not exist."
            )

        return record

    # --------------------------------------------------------
    # Create audit
    # --------------------------------------------------------

    def create_audit(
        self,
        target: str,
        configuration: Mapping[str, Any] | None = None,
        metadata: Mapping[str, Any] | None = None,
        *,
        audit_id: str | None = None,
        normalized_site: str | None = None,
        status: str = "created",
        app_version: str | None = None,
        schema_version: int = 1,
    ) -> dict[str, Any]:
        """
        Create a new audit record.

        Returns
        -------
        dict
            The newly created audit record.
        """

        if not isinstance(target, str) or not target.strip():
            raise ValueError("Audit target cannot be empty.")

        if schema_version < 0:
            raise ValueError("schema_version cannot be negative.")

        audit_id = audit_id or str(uuid.uuid4())
        created_at = self._utc_now()

        normalized_status = self._normalize_status(status)

        configuration_data = dict(configuration or {})
        metadata_data = dict(metadata or {})

        self.store.execute(
            """
            INSERT INTO audits (
                audit_id,
                target,
                normalized_site,
                created_at,
                status,
                app_version,
                schema_version,
                configuration_json,
                coverage_json,
                metadata_json,
                archived
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0)
            """,
            (
                audit_id,
                target.strip(),
                normalized_site,
                created_at,
                normalized_status,
                app_version,
                schema_version,
                self._json_dump(configuration_data),
                self._json_dump({}),
                self._json_dump(metadata_data),
            ),
        )

        return self._require_audit(audit_id)

    # --------------------------------------------------------
    # Read individual audit
    # --------------------------------------------------------

    def get_audit(
        self,
        audit_id: str,
    ) -> dict[str, Any] | None:
        """
        Retrieve an audit by its unique ID.

        Returns None when the audit does not exist.
        """

        if not audit_id:
            raise ValueError("audit_id cannot be empty.")

        row = self.store.fetchone(
            """
            SELECT *
            FROM audits
            WHERE audit_id = ?
            """,
            (audit_id,),
        )

        return self._deserialize_record(row)

    # --------------------------------------------------------
    # List audits
    # --------------------------------------------------------

    def list_audits(
        self,
        *,
        status: str | None = None,
        search: str | None = None,
        include_archived: bool = True,
        limit: int = 50,
        offset: int = 0,
    ) -> list[dict[str, Any]]:
        """
        Return audits with optional filtering and pagination.

        Search checks the target and normalized site.
        Results are ordered newest first.
        """

        limit, offset = self._validate_pagination(
            limit,
            offset,
        )

        conditions: list[str] = []
        parameters: list[Any] = []

        if status is not None:
            conditions.append("status = ?")
            parameters.append(
                self._normalize_status(status)
            )

        if not include_archived:
            conditions.append("archived = 0")

        if search:
            search_term = f"%{search.strip()}%"

            conditions.append(
                """
                (
                    target LIKE ?
                    OR normalized_site LIKE ?
                )
                """
            )

            parameters.extend(
                [search_term, search_term]
            )

        where_clause = ""

        if conditions:
            where_clause = "WHERE " + " AND ".join(conditions)

        query = f"""
            SELECT *
            FROM audits
            {where_clause}
            ORDER BY created_at DESC, audit_id ASC
            LIMIT ?
            OFFSET ?
        """

        parameters.extend([limit, offset])

        rows = self.store.fetchall(
            query,
            tuple(parameters),
        )

        return [
            self._deserialize_record(row)
            for row in rows
        ]

    # --------------------------------------------------------
    # Count audits
    # --------------------------------------------------------

    def count_audits(
        self,
        *,
        status: str | None = None,
        include_archived: bool = True,
    ) -> int:
        """Return the number of matching audit records."""

        conditions: list[str] = []
        parameters: list[Any] = []

        if status is not None:
            conditions.append("status = ?")
            parameters.append(
                self._normalize_status(status)
            )

        if not include_archived:
            conditions.append("archived = 0")

        where_clause = ""

        if conditions:
            where_clause = "WHERE " + " AND ".join(conditions)

        row = self.store.fetchone(
            f"""
            SELECT COUNT(*) AS total
            FROM audits
            {where_clause}
            """,
            tuple(parameters),
        )

        return int(row["total"]) if row else 0

    # --------------------------------------------------------
    # Update audit status
    # --------------------------------------------------------

    def update_status(
        self,
        audit_id: str,
        status: str,
        *,
        started_at: str | None = None,
        completed_at: str | None = None,
    ) -> dict[str, Any]:
        """
        Update audit status and optional lifecycle timestamps.

        Existing timestamps are preserved unless new values
        are explicitly supplied.
        """

        self._require_audit(audit_id)

        normalized_status = self._normalize_status(status)

        assignments = [
            "status = ?",
            "updated_at = ?",
        ]

        parameters: list[Any] = [
            normalized_status,
            self._utc_now(),
        ]

        if started_at is not None:
            assignments.append("started_at = ?")
            parameters.append(started_at)

        if completed_at is not None:
            assignments.append("completed_at = ?")
            parameters.append(completed_at)

        parameters.append(audit_id)

        self.store.execute(
            f"""
            UPDATE audits
            SET {", ".join(assignments)}
            WHERE audit_id = ?
            """,
            tuple(parameters),
        )

        return self._require_audit(audit_id)

    # --------------------------------------------------------
    # Update configuration
    # --------------------------------------------------------

    def update_configuration(
        self,
        audit_id: str,
        configuration: Mapping[str, Any],
    ) -> dict[str, Any]:
        """Replace the stored audit configuration snapshot."""

        if not isinstance(configuration, Mapping):
            raise TypeError(
                "configuration must be a mapping."
            )

        self._require_audit(audit_id)

        self.store.execute(
            """
            UPDATE audits
            SET configuration_json = ?,
                updated_at = ?
            WHERE audit_id = ?
            """,
            (
                self._json_dump(configuration),
                self._utc_now(),
                audit_id,
            ),
        )

        return self._require_audit(audit_id)

    # --------------------------------------------------------
    # Update crawl coverage
    # --------------------------------------------------------

    def update_coverage(
        self,
        audit_id: str,
        coverage: Mapping[str, Any],
    ) -> dict[str, Any]:
        """Update the audit's crawl coverage summary."""

        if not isinstance(coverage, Mapping):
            raise TypeError("coverage must be a mapping.")

        self._require_audit(audit_id)

        self.store.execute(
            """
            UPDATE audits
            SET coverage_json = ?,
                updated_at = ?
            WHERE audit_id = ?
            """,
            (
                self._json_dump(coverage),
                self._utc_now(),
                audit_id,
            ),
        )

        return self._require_audit(audit_id)

    # --------------------------------------------------------
    # Update metadata
    # --------------------------------------------------------

    def update_metadata(
        self,
        audit_id: str,
        metadata: Mapping[str, Any],
    ) -> dict[str, Any]:
        """Replace the audit metadata snapshot."""

        if not isinstance(metadata, Mapping):
            raise TypeError("metadata must be a mapping.")

        self._require_audit(audit_id)

        self.store.execute(
            """
            UPDATE audits
            SET metadata_json = ?,
                updated_at = ?
            WHERE audit_id = ?
            """,
            (
                self._json_dump(metadata),
                self._utc_now(),
                audit_id,
            ),
        )

        return self._require_audit(audit_id)

    # --------------------------------------------------------
    # Convenience methods
    # --------------------------------------------------------

    def get_configuration(
        self,
        audit_id: str,
    ) -> dict[str, Any]:
        """Return the configuration for one audit."""

        record = self._require_audit(audit_id)
        return record["configuration"]

    def get_coverage(
        self,
        audit_id: str,
    ) -> dict[str, Any]:
        """Return the crawl coverage summary for one audit."""

        record = self._require_audit(audit_id)
        return record["coverage"]

    def get_metadata(
        self,
        audit_id: str,
    ) -> dict[str, Any]:
        """Return metadata for one audit."""

        record = self._require_audit(audit_id)
        return record["metadata"]

    def audit_exists(self, audit_id: str) -> bool:
        """Check whether an audit exists."""

        row = self.store.fetchone(
            """
            SELECT 1
            FROM audits
            WHERE audit_id = ?
            LIMIT 1
            """,
            (audit_id,),
        )

        return row is not None
