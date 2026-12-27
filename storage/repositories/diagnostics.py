
"""
SEO Auditor - Diagnostics Repository.

Responsibilities:
- Persist crawl, network and extraction diagnostics.
- Preserve the original diagnostic evidence and context.
- Support diagnostic deduplication and occurrence counts.
- Retrieve diagnostics by audit, page and resource.
- Filter by severity, category, stage and outcome.
- Provide diagnostic summaries for reporting.
- Track diagnostic lifecycle status.

Diagnostics are operational and data-quality records.
They are not automatically confirmed SEO findings.
"""

from __future__ import annotations

import json

from collections import Counter
from datetime import datetime, timezone
from typing import Any, Iterable, Mapping


class DiagnosticRepository:
    """SQLite repository for crawl and extraction diagnostics."""

    TABLE = "diagnostics"

    MAX_PAGE_SIZE = 1000

    VALID_STATUSES = {
        "open",
        "resolved",
        "ignored",
        "acknowledged",
    }

    JSON_FIELDS = {
        "details",
        "evidence",
        "tags",
    }

    BOOLEAN_FIELDS = {
        "retryable",
        "partial",
        "blocked",
    }

    ALIASES = {
        "id": "diagnostic_id",
        "crawl_id": "audit_id",
        "source_stage": "stage",
        "outcome": "operation_outcome",
        "error": "message",
        "error_message": "message",
        "extractor": "source",
        "extractor_name": "source",
        "resource_url": "url",
    }

    FILTER_COLUMNS = {
        "severity": ("severity",),
        "category": ("category",),
        "stage": ("stage",),
        "status": ("status",),
        "operation_outcome": (
            "operation_outcome",
            "outcome",
        ),
        "source": ("source", "extractor"),
        "page_id": ("page_id",),
        "resource_id": ("resource_id",),
        "url": ("url",),
    }

    SEARCH_COLUMNS = (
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
    )

    # --------------------------------------------------------
    # Initialization
    # --------------------------------------------------------

    def __init__(self, store: Any) -> None:
        """
        Initialize the diagnostics repository.

        Parameters
        ----------
        store:
            Initialized SQLiteStore instance.
        """

        self.store = store
        self._columns_cache: set[str] | None = None

    # --------------------------------------------------------
    # Schema inspection
    # --------------------------------------------------------

    def _table_columns(self) -> set[str]:
        """Return columns available in the diagnostics table."""

        if self._columns_cache is not None:
            return self._columns_cache

        rows = self.store.fetchall(
            f"PRAGMA table_info({self.TABLE})"
        )

        if not rows:
            raise RuntimeError(
                "The diagnostics table does not exist. "
                "Apply database migrations first."
            )

        columns: set[str] = set()

        for row in rows:
            if isinstance(row, Mapping):
                columns.add(str(row["name"]))
            else:
                columns.add(str(row[1]))

        self._columns_cache = columns

        return columns

    def _resolve_column(
        self,
        candidates: tuple[str, ...],
    ) -> str | None:
        """Find the first available database column."""

        columns = self._table_columns()

        for candidate in candidates:
            if candidate in columns:
                return candidate

        return None

    # --------------------------------------------------------
    # Conversion helpers
    # --------------------------------------------------------

    @staticmethod
    def _utc_now() -> str:
        """Return a timezone-aware UTC timestamp."""

        return datetime.now(
            timezone.utc
        ).isoformat()

    @classmethod
    def _to_dict(
        cls,
        diagnostic: Any,
    ) -> dict[str, Any]:
        """Convert supported diagnostic records into dictionaries."""

        if isinstance(diagnostic, Mapping):
            return dict(diagnostic)

        if hasattr(diagnostic, "to_dict"):
            return diagnostic.to_dict()

        if hasattr(diagnostic, "model_dump"):
            return diagnostic.model_dump(
                mode="json"
            )

        if hasattr(diagnostic, "__dataclass_fields__"):
            from dataclasses import asdict

            return asdict(diagnostic)

        if hasattr(diagnostic, "__dict__"):
            return dict(vars(diagnostic))

        raise TypeError(
            "Diagnostic must be a mapping or compatible model."
        )

    @classmethod
    def _json_safe(
        cls,
        value: Any,
    ) -> Any:
        """Convert nested values to JSON-compatible structures."""

        if hasattr(value, "to_dict"):
            return cls._json_safe(
                value.to_dict()
            )

        if hasattr(value, "model_dump"):
            return cls._json_safe(
                value.model_dump(mode="json")
            )

        if hasattr(value, "value"):
            return cls._json_safe(
                value.value
            )

        if isinstance(value, datetime):
            return value.isoformat()

        if isinstance(value, Mapping):
            return {
                str(key): cls._json_safe(item)
                for key, item in value.items()
            }

        if isinstance(value, (list, tuple, set)):
            return [
                cls._json_safe(item)
                for item in value
            ]

        return value

    @classmethod
    def _json_dump(
        cls,
        value: Any,
    ) -> str:
        """Serialize structured diagnostic information."""

        return json.dumps(
            cls._json_safe(value),
            ensure_ascii=False,
            sort_keys=True,
        )

    @classmethod
    def _deserialize(
        cls,
        row: Any,
    ) -> dict[str, Any] | None:
        """Convert a SQLite row into a dictionary."""

        if row is None:
            return None

        record = dict(row)

        for key in list(record):
            if key.endswith("_json"):
                value = record.pop(key)
                field_name = key[:-5]

                if value is None:
                    record[field_name] = None
                    continue

                try:
                    record[field_name] = json.loads(value)
                except (ValueError, TypeError):
                    record[field_name] = value

        for field_name in cls.JSON_FIELDS:
            value = record.get(field_name)

            if isinstance(value, str):
                try:
                    record[field_name] = json.loads(value)
                except (ValueError, TypeError):
                    pass

        return record

    # --------------------------------------------------------
    # Normalize diagnostic payload
    # --------------------------------------------------------

    def _normalize_payload(
        self,
        diagnostic: Any,
        *,
        audit_id: str | None = None,
        insert: bool = False,
    ) -> dict[str, Any]:
        """Normalize diagnostic data against the SQLite schema."""

        data = self._to_dict(diagnostic)

        for old_name, new_name in self.ALIASES.items():
            if old_name in data:
                if new_name not in data:
                    data[new_name] = data[old_name]

                if old_name != new_name:
                    data.pop(old_name, None)

        if audit_id is not None:
            data["audit_id"] = audit_id

        if not data.get("audit_id"):
            raise ValueError(
                "audit_id is required."
            )

        if not data.get("diagnostic_id"):
            raise ValueError(
                "diagnostic_id is required."
            )

        columns = self._table_columns()
        now = self._utc_now()

        if insert:
            if "first_seen_at" in columns:
                data.setdefault("first_seen_at", now)

            if "occurrence_count" in columns:
                data.setdefault("occurrence_count", 1)

            if "status" in columns:
                data.setdefault("status", "open")

        if "last_seen_at" in columns:
            data["last_seen_at"] = now

        if "updated_at" in columns:
            data["updated_at"] = now

        # Store nested evidence in JSON columns.
        for field_name in self.JSON_FIELDS:
            json_column = f"{field_name}_json"

            if field_name not in data:
                continue

            if json_column in columns:
                data[json_column] = self._json_dump(
                    data.pop(field_name)
                )

            elif field_name in columns:
                data[field_name] = self._json_dump(
                    data[field_name]
                )

        # Preserve extra diagnostic context when the schema
        # provides a general-purpose JSON payload column.
        payload_column = next(
            (
                name
                for name in (
                    "diagnostic_data_json",
                    "payload_json",
                    "data_json",
                )
                if name in columns
            ),
            None,
        )

        if payload_column:
            remaining = {
                key: value
                for key, value in data.items()
                if key not in columns
            }

            if remaining:
                data[payload_column] = self._json_dump(
                    remaining
                )

        payload = {
            key: value
            for key, value in data.items()
            if key in columns
        }

        # SQLite stores booleans as integers.
        for key in self.BOOLEAN_FIELDS:
            if key in payload and payload[key] is not None:
                payload[key] = int(bool(payload[key]))

        for key, value in list(payload.items()):
            if (
                key.endswith("_json")
                and not isinstance(value, str)
            ):
                payload[key] = self._json_dump(value)

        return payload

    # --------------------------------------------------------
    # Retrieve one diagnostic
    # --------------------------------------------------------

    def get_diagnostic(
        self,
        diagnostic_id: str,
        *,
        audit_id: str,
    ) -> dict[str, Any] | None:
        """Retrieve one diagnostic belonging to an audit."""

        if not diagnostic_id:
            raise ValueError(
                "diagnostic_id cannot be empty."
            )

        row = self.store.fetchone(
            """
            SELECT *
            FROM diagnostics
            WHERE diagnostic_id = ?
              AND audit_id = ?
            """,
            (diagnostic_id, audit_id),
        )

        return self._deserialize(row)

    # --------------------------------------------------------
    # Save one diagnostic
    # --------------------------------------------------------

    def save_diagnostic(
        self,
        diagnostic: Any,
        *,
        audit_id: str | None = None,
        deduplicate: bool = True,
    ) -> dict[str, Any]:
        """
        Insert or update a diagnostic.

        Repeated events with the same diagnostic ID are
        deduplicated by default.

        Existing occurrence counts are preserved and increased.
        Original evidence and first-seen timestamps are retained
        unless explicitly supplied through another update.
        """

        data = self._to_dict(diagnostic)

        if audit_id is not None:
            data["audit_id"] = audit_id

        if not data.get("audit_id"):
            data["audit_id"] = data.get("crawl_id")

        if not data.get("diagnostic_id"):
            data["diagnostic_id"] = data.get("id")

        diagnostic_id = data.get("diagnostic_id")
        audit_id = data.get("audit_id")

        if not diagnostic_id:
            raise ValueError(
                "diagnostic_id is required."
            )

        if not audit_id:
            raise ValueError(
                "audit_id is required."
            )

        diagnostic_id = str(diagnostic_id)
        audit_id = str(audit_id)

        existing = self.get_diagnostic(
            diagnostic_id,
            audit_id=audit_id,
        )

        columns = self._table_columns()

        if existing is None:
            payload = self._normalize_payload(
                data,
                audit_id=audit_id,
                insert=True,
            )

            names = list(payload)

            if not names:
                raise ValueError(
                    "No compatible diagnostic fields were supplied."
                )

            placeholders = ", ".join(
                "?" for _ in names
            )

            self.store.execute(
                f"""
                INSERT INTO diagnostics ({", ".join(names)})
                VALUES ({placeholders})
                """,
                tuple(payload[name] for name in names),
            )

        else:
            payload = self._normalize_payload(
                data,
                audit_id=audit_id,
                insert=False,
            )

            # Retain the first time this event was observed.
            if "first_seen_at" in columns:
                payload.pop("first_seen_at", None)

            # Increment occurrence count when deduplicating.
            if (
                deduplicate
                and "occurrence_count" in columns
            ):
                previous_count = int(
                    existing.get("occurrence_count") or 1
                )

                payload["occurrence_count"] = (
                    previous_count + 1
                )

            # Preserve existing evidence when a repeated event
            # provides no new evidence.
            for field_name in self.JSON_FIELDS:
                column = (
                    f"{field_name}_json"
                    if f"{field_name}_json" in columns
                    else field_name
                )

                if (
                    column in payload
                    and not payload[column]
                    and existing.get(field_name)
                ):
                    payload.pop(column, None)

            updates = {
                key: value
                for key, value in payload.items()
                if key not in {
                    "diagnostic_id",
                    "audit_id",
                    "created_at",
                }
            }

            if updates:
                assignments = ", ".join(
                    f"{column} = ?"
                    for column in updates
                )

                parameters = list(updates.values())
                parameters.extend([
                    diagnostic_id,
                    audit_id,
                ])

                self.store.execute(
                    f"""
                    UPDATE diagnostics
                    SET {assignments}
                    WHERE diagnostic_id = ?
                      AND audit_id = ?
                    """,
                    tuple(parameters),
                )

        saved = self.get_diagnostic(
            diagnostic_id,
            audit_id=audit_id,
        )

        if saved is None:
            raise RuntimeError(
                "Diagnostic was saved but could not be retrieved."
            )

        return saved

    # --------------------------------------------------------
    # Save multiple diagnostics
    # --------------------------------------------------------

    def save_diagnostics(
        self,
        diagnostics: Iterable[Any],
        *,
        audit_id: str,
        deduplicate: bool = True,
    ) -> list[dict[str, Any]]:
        """Save a collection of diagnostics."""

        if isinstance(
            diagnostics,
            (str, bytes, Mapping),
        ):
            raise TypeError(
                "diagnostics must be an iterable of diagnostic records."
            )

        return [
            self.save_diagnostic(
                diagnostic,
                audit_id=audit_id,
                deduplicate=deduplicate,
            )
            for diagnostic in diagnostics
        ]

    # --------------------------------------------------------
    # Build query filters
    # --------------------------------------------------------

    def _build_filters(
        self,
        *,
        audit_id: str,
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
    ) -> tuple[list[str], list[Any]]:
        """Build parameterized SQL filters."""

        if not audit_id:
            raise ValueError(
                "audit_id is required."
            )

        conditions = ["audit_id = ?"]
        parameters: list[Any] = [audit_id]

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
        }

        for field_name, value in filters.items():
            if value is None:
                continue

            column = self._resolve_column(
                self.FILTER_COLUMNS[field_name]
            )

            if column is None:
                raise RuntimeError(
                    f"Cannot filter diagnostics by '{field_name}': "
                    "the corresponding database column is missing."
                )

            conditions.append(f"{column} = ?")
            parameters.append(value)

        for field_name, value in (
            ("blocked", blocked),
            ("partial", partial),
            ("retryable", retryable),
        ):
            if value is None:
                continue

            column = self._resolve_column((field_name,))

            if column is None:
                raise RuntimeError(
                    f"The diagnostics table has no '{field_name}' column."
                )

            conditions.append(f"{column} = ?")
            parameters.append(int(value))

        if search:
            columns = self._table_columns()

            searchable = [
                column
                for column in self.SEARCH_COLUMNS
                if column in columns
            ]

            if not searchable:
                raise RuntimeError(
                    "No searchable diagnostic columns are available."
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
                [f"%{search.strip()}%"] * len(searchable)
            )

        return conditions, parameters

    # --------------------------------------------------------
    # List diagnostics
    # --------------------------------------------------------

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
        limit: int = 50,
        offset: int = 0,
    ) -> list[dict[str, Any]]:
        """Retrieve filtered and paginated diagnostics."""

        limit, offset = self._validate_pagination(
            limit,
            offset,
        )

        conditions, parameters = self._build_filters(
            audit_id=audit_id,
            severity=severity,
            category=category,
            stage=stage,
            status=status,
            operation_outcome=operation_outcome,
            source=source,
            page_id=page_id,
            resource_id=resource_id,
            url=url,
            blocked=blocked,
            partial=partial,
            retryable=retryable,
            search=search,
        )

        if sort_by not in self._table_columns():
            raise ValueError(
                f"Unsupported diagnostics sort column: {sort_by}"
            )

        sort_order = sort_order.strip().upper()

        if sort_order not in {"ASC", "DESC"}:
            raise ValueError(
                "sort_order must be ASC or DESC."
            )

        order_clause = f"{sort_by} {sort_order}"

        if sort_by != "diagnostic_id":
            order_clause += ", diagnostic_id ASC"

        parameters.extend([limit, offset])

        rows = self.store.fetchall(
            f"""
            SELECT *
            FROM diagnostics
            WHERE {" AND ".join(conditions)}
            ORDER BY {order_clause}
            LIMIT ?
            OFFSET ?
            """,
            tuple(parameters),
        )

        return [
            self._deserialize(row)
            for row in rows
        ]

    # --------------------------------------------------------
    # Retrieve diagnostics for a page
    # --------------------------------------------------------

    def get_diagnostics_by_page(
        self,
        audit_id: str,
        page_id: str,
        *,
        limit: int = 100,
        offset: int = 0,
    ) -> list[dict[str, Any]]:
        """Retrieve diagnostics associated with a page."""

        return self.list_diagnostics(
            audit_id,
            page_id=page_id,
            limit=limit,
            offset=offset,
        )

    # --------------------------------------------------------
    # Retrieve diagnostics for a resource
    # --------------------------------------------------------

    def get_diagnostics_by_resource(
        self,
        audit_id: str,
        resource_id: str,
        *,
        limit: int = 100,
        offset: int = 0,
    ) -> list[dict[str, Any]]:
        """Retrieve diagnostics associated with a resource."""

        return self.list_diagnostics(
            audit_id,
            resource_id=resource_id,
            limit=limit,
            offset=offset,
        )

    # --------------------------------------------------------
    # Count diagnostics
    # --------------------------------------------------------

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
        """Count diagnostics matching the supplied filters."""

        conditions, parameters = self._build_filters(
            audit_id=audit_id,
            severity=severity,
            category=category,
            stage=stage,
            status=status,
            operation_outcome=operation_outcome,
            source=source,
            page_id=page_id,
            resource_id=resource_id,
            url=url,
            blocked=blocked,
            partial=partial,
            retryable=retryable,
            search=search,
        )

        row = self.store.fetchone(
            f"""
            SELECT COUNT(*) AS total
            FROM diagnostics
            WHERE {" AND ".join(conditions)}
            """,
            tuple(parameters),
        )

        return int(row["total"]) if row else 0

    # --------------------------------------------------------
    # Diagnostic summary
    # --------------------------------------------------------

    def get_diagnostic_summary(
        self,
        audit_id: str,
    ) -> dict[str, Any]:
        """Return diagnostic counts by severity, category and stage."""

        summary: dict[str, Any] = {
            "audit_id": audit_id,
            "total": self.count_diagnostics(audit_id),
            "by_severity": {},
            "by_category": {},
            "by_stage": {},
            "by_status": {},
            "by_outcome": {},
            "blocked": self.count_diagnostics(
                audit_id,
                blocked=True,
            ),
            "partial": self.count_diagnostics(
                audit_id,
                partial=True,
            ),
            "retryable": self.count_diagnostics(
                audit_id,
                retryable=True,
            ),
        }

        groupings = (
            ("severity", "by_severity"),
            ("category", "by_category"),
            ("stage", "by_stage"),
            ("status", "by_status"),
            ("operation_outcome", "by_outcome"),
        )

        for field_name, destination in groupings:
            column = self._resolve_column(
                self.FILTER_COLUMNS[field_name]
            )

            if column is None:
                continue

            rows = self.store.fetchall(
                f"""
                SELECT {column} AS label, COUNT(*) AS total
                FROM diagnostics
                WHERE audit_id = ?
                GROUP BY {column}
                ORDER BY {column} ASC
                """,
                (audit_id,),
            )

            summary[destination] = {
                str(row["label"] or "unknown"): int(
                    row["total"]
                )
                for row in rows
            }

        return summary

    # --------------------------------------------------------
    # Update diagnostic lifecycle status
    # --------------------------------------------------------

    def update_status(
        self,
        diagnostic_id: str,
        *,
        audit_id: str,
        status: str,
    ) -> dict[str, Any]:
        """Update the tracking status of a diagnostic."""

        if status not in self.VALID_STATUSES:
            raise ValueError(
                f"Invalid diagnostic status: {status}"
            )

        existing = self.get_diagnostic(
            diagnostic_id,
            audit_id=audit_id,
        )

        if existing is None:
            raise LookupError(
                f"Diagnostic '{diagnostic_id}' does not exist."
            )

        status_column = self._resolve_column(
            ("status",)
        )

        if status_column is None:
            raise RuntimeError(
                "The diagnostics table has no status column."
            )

        updates: dict[str, Any] = {
            status_column: status,
        }

        columns = self._table_columns()

        if "last_seen_at" in columns:
            updates["last_seen_at"] = self._utc_now()

        if "updated_at" in columns:
            updates["updated_at"] = self._utc_now()

        assignments = ", ".join(
            f"{column} = ?"
            for column in updates
        )

        parameters = list(updates.values())
        parameters.extend([
            diagnostic_id,
            audit_id,
        ])

        self.store.execute(
            f"""
            UPDATE diagnostics
            SET {assignments}
            WHERE diagnostic_id = ?
              AND audit_id = ?
            """,
            tuple(parameters),
        )

        updated = self.get_diagnostic(
            diagnostic_id,
            audit_id=audit_id,
        )

        if updated is None:
            raise RuntimeError(
                "Updated diagnostic could not be retrieved."
            )

        return updated

    # --------------------------------------------------------
    # Lifecycle shortcuts
    # --------------------------------------------------------

    def resolve(
        self,
        diagnostic_id: str,
        *,
        audit_id: str,
    ) -> dict[str, Any]:
        """Mark a diagnostic as resolved."""

        return self.update_status(
            diagnostic_id,
            audit_id=audit_id,
            status="resolved",
        )

    def acknowledge(
        self,
        diagnostic_id: str,
        *,
        audit_id: str,
    ) -> dict[str, Any]:
        """Acknowledge a diagnostic."""

        return self.update_status(
            diagnostic_id,
            audit_id=audit_id,
            status="acknowledged",
        )

    def ignore(
        self,
        diagnostic_id: str,
        *,
        audit_id: str,
    ) -> dict[str, Any]:
        """Mark a diagnostic as ignored."""

        return self.update_status(
            diagnostic_id,
            audit_id=audit_id,
            status="ignored",
        )

    # --------------------------------------------------------
    # Existence check
    # --------------------------------------------------------

    def diagnostic_exists(
        self,
        diagnostic_id: str,
        *,
        audit_id: str,
    ) -> bool:
        """Check whether a diagnostic exists."""

        row = self.store.fetchone(
            """
            SELECT 1
            FROM diagnostics
            WHERE diagnostic_id = ?
              AND audit_id = ?
            LIMIT 1
            """,
            (diagnostic_id, audit_id),
        )

        return row is not None

    # --------------------------------------------------------
    # Pagination validation
    # --------------------------------------------------------

    @classmethod
    def _validate_pagination(
        cls,
        limit: int,
        offset: int,
    ) -> tuple[int, int]:
        """Validate pagination values."""

        if isinstance(limit, bool) or not isinstance(limit, int):
            raise TypeError(
                "limit must be an integer."
            )

        if isinstance(offset, bool) or not isinstance(offset, int):
            raise TypeError(
                "offset must be an integer."
            )

        if limit < 1:
            raise ValueError(
                "limit must be at least 1."
            )

        if offset < 0:
            raise ValueError(
                "offset cannot be negative."
            )

        return min(limit, cls.MAX_PAGE_SIZE), offset
