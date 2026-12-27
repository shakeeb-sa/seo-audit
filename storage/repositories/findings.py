
"""
SEO Auditor - Findings Repository.

Responsibilities:
- Persist canonical SEO findings and analysis observations.
- Preserve the distinction between confirmed issues and other records.
- Store rule IDs, categories, severity, priority and confidence.
- Preserve affected entities, URLs and supporting evidence.
- Support retrieval by audit, page, category and classification.
- Support search, filtering, counting and pagination.
- Track finding lifecycle status.
- Provide summary counts for reporting.

This repository does not decide whether an analysis result
is a confirmed SEO issue. Classification and evidence
validation belong to the analysis/finding-normalization layer.
"""

from __future__ import annotations

import json

from datetime import datetime, timezone
from typing import Any, Iterable, Mapping


class FindingRepository:
    """SQLite repository for SEO findings and observations."""

    TABLE = "findings"
    MAX_PAGE_SIZE = 1000

    FINDING_TYPES = {
        "confirmed_issue",
        "opportunity",
        "observation",
        "informational",
        "diagnostic",
        "unverified",
    }

    LIFECYCLE_STATUSES = {
        "open",
        "acknowledged",
        "in_progress",
        "resolved",
        "ignored",
        "reopened",
    }

    JSON_FIELDS = {
        "evidence",
        "observed_value",
        "affected_entities",
        "affected_urls",
        "affected_page_ids",
        "details",
        "metadata",
        "context",
        "rule_parameters",
        "recommendation_details",
        "source_records",
    }

    ALIASES = {
        "id": "finding_id",
        "issue_id": "finding_id",
        "type": "finding_type",
        "classification": "finding_type",
        "issue_type": "finding_type",
        "category": "category_id",
        "rule": "rule_id",
        "entity_url": "url",
        "affected_url": "url",
        "page_url": "url",
        "page_id": "entity_id",
        "description": "message",
        "title": "name",
        "recommendation": "recommended_action",
        "explanation": "why_it_matters",
        "confidence_score": "confidence",
        "tracking_status": "status",
    }

    SEARCH_COLUMNS = (
        "finding_id",
        "rule_id",
        "category_id",
        "name",
        "message",
        "description",
        "url",
        "entity_id",
        "entity_type",
        "finding_type",
        "severity",
        "recommended_action",
        "why_it_matters",
    )

    FILTER_COLUMNS = {
        "finding_type": ("finding_type", "classification"),
        "severity": ("severity",),
        "priority": ("priority",),
        "category_id": ("category_id", "category"),
        "rule_id": ("rule_id",),
        "status": ("status", "tracking_status"),
        "entity_type": ("entity_type",),
        "source": ("source", "analysis_module"),
    }

    # --------------------------------------------------------
    # Initialization
    # --------------------------------------------------------

    def __init__(self, store: Any) -> None:
        """
        Initialize the findings repository.

        Parameters
        ----------
        store:
            Initialized SQLiteStore instance.
        """

        self.store = store
        self._columns_cache: set[str] | None = None

    # --------------------------------------------------------
    # Schema helpers
    # --------------------------------------------------------

    def _table_columns(self) -> set[str]:
        """Return columns available in the findings table."""

        if self._columns_cache is not None:
            return self._columns_cache

        rows = self.store.fetchall(
            f"PRAGMA table_info({self.TABLE})"
        )

        if not rows:
            raise RuntimeError(
                "The findings table does not exist. "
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
        """Resolve a field against the actual SQLite schema."""

        columns = self._table_columns()

        for candidate in candidates:
            if candidate in columns:
                return candidate

        return None

    # --------------------------------------------------------
    # Conversion helpers
    # --------------------------------------------------------

    @staticmethod
    def _to_dict(finding: Any) -> dict[str, Any]:
        """Convert a mapping or compatible model to a dictionary."""

        if isinstance(finding, Mapping):
            return dict(finding)

        if hasattr(finding, "to_dict"):
            return finding.to_dict()

        if hasattr(finding, "model_dump"):
            return finding.model_dump(mode="json")

        if hasattr(finding, "__dataclass_fields__"):
            from dataclasses import asdict

            return asdict(finding)

        if hasattr(finding, "__dict__"):
            return dict(vars(finding))

        raise TypeError(
            "Finding must be a mapping or compatible model."
        )

    @classmethod
    def _json_safe(cls, value: Any) -> Any:
        """Convert nested values into JSON-compatible structures."""

        if hasattr(value, "to_dict"):
            return cls._json_safe(value.to_dict())

        if hasattr(value, "model_dump"):
            return cls._json_safe(
                value.model_dump(mode="json")
            )

        if hasattr(value, "value"):
            return cls._json_safe(value.value)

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
    def _json_dump(cls, value: Any) -> str:
        """Serialize nested evidence and metadata."""

        return json.dumps(
            cls._json_safe(value),
            ensure_ascii=False,
            sort_keys=True,
        )

    @staticmethod
    def _utc_now() -> str:
        """Return a timezone-aware UTC timestamp."""

        return datetime.now(
            timezone.utc
        ).isoformat()

    @classmethod
    def _deserialize(
        cls,
        row: Any,
    ) -> dict[str, Any] | None:
        """Convert a SQLite row into a finding dictionary."""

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
    # Payload preparation
    # --------------------------------------------------------

    def _prepare_payload(
        self,
        finding: Any,
        *,
        audit_id: str | None = None,
        insert: bool = False,
    ) -> dict[str, Any]:
        """
        Prepare a finding for the actual database schema.

        Only real database columns are written.
        Additional fields are preserved in a supported JSON
        payload column when the migration provides one.
        """

        data = self._to_dict(finding)

        for old_name, new_name in self.ALIASES.items():
            if old_name in data:
                if new_name not in data:
                    data[new_name] = data[old_name]

                if old_name != new_name:
                    data.pop(old_name, None)

        if audit_id is not None:
            data["audit_id"] = audit_id

        if not data.get("finding_id"):
            raise ValueError(
                "finding_id is required."
            )

        if not data.get("audit_id"):
            raise ValueError(
                "audit_id is required."
            )

        columns = self._table_columns()
        now = self._utc_now()

        if insert and "created_at" in columns:
            data.setdefault("created_at", now)

        if "updated_at" in columns:
            data["updated_at"] = now

        if "last_seen_at" in columns:
            data.setdefault("last_seen_at", now)

        # Store structured fields in dedicated JSON columns
        # where the migration provides them.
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

        # Preserve extra canonical/domain fields if a payload
        # column is available.
        payload_column = next(
            (
                name
                for name in (
                    "finding_data_json",
                    "details_json",
                    "data_json",
                    "payload_json",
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

        # Serialize any JSON fields that were not already encoded.
        for key, value in list(payload.items()):
            if (
                key.endswith("_json")
                and not isinstance(value, str)
            ):
                payload[key] = self._json_dump(value)

        return payload

    # --------------------------------------------------------
    # Retrieve one finding
    # --------------------------------------------------------

    def get_finding(
        self,
        finding_id: str,
        *,
        audit_id: str,
    ) -> dict[str, Any] | None:
        """Retrieve one finding belonging to an audit."""

        if not finding_id:
            raise ValueError(
                "finding_id cannot be empty."
            )

        row = self.store.fetchone(
            """
            SELECT *
            FROM findings
            WHERE finding_id = ?
              AND audit_id = ?
            """,
            (finding_id, audit_id),
        )

        return self._deserialize(row)

    # --------------------------------------------------------
    # Save one finding
    # --------------------------------------------------------

    def save_finding(
        self,
        finding: Any,
        *,
        audit_id: str | None = None,
    ) -> dict[str, Any]:
        """
        Insert or update one canonical finding.

        Classification is preserved exactly as supplied.
        This method never promotes an observation or
        unverified record into a confirmed SEO issue.
        """

        data = self._to_dict(finding)

        if audit_id is not None:
            data["audit_id"] = audit_id

        finding_id = data.get(
            "finding_id",
            data.get("id"),
        )

        if not finding_id:
            raise ValueError(
                "finding_id is required."
            )

        data["finding_id"] = str(finding_id)

        audit_id = data.get("audit_id")

        if not audit_id:
            raise ValueError(
                "audit_id is required."
            )

        existing = self.get_finding(
            str(finding_id),
            audit_id=str(audit_id),
        )

        payload = self._prepare_payload(
            data,
            audit_id=str(audit_id),
            insert=existing is None,
        )

        if existing is None:
            names = list(payload)

            if not names:
                raise ValueError(
                    "No compatible finding fields were supplied."
                )

            placeholders = ", ".join(
                "?" for _ in names
            )

            self.store.execute(
                f"""
                INSERT INTO findings ({", ".join(names)})
                VALUES ({placeholders})
                """,
                tuple(payload[name] for name in names),
            )

        else:
            updates = {
                key: value
                for key, value in payload.items()
                if key not in {
                    "finding_id",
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
                    str(finding_id),
                    str(audit_id),
                ])

                self.store.execute(
                    f"""
                    UPDATE findings
                    SET {assignments}
                    WHERE finding_id = ?
                      AND audit_id = ?
                    """,
                    tuple(parameters),
                )

        saved = self.get_finding(
            str(finding_id),
            audit_id=str(audit_id),
        )

        if saved is None:
            raise RuntimeError(
                "Finding was saved but could not be retrieved."
            )

        return saved

    # --------------------------------------------------------
    # Save multiple findings
    # --------------------------------------------------------

    def save_findings(
        self,
        findings: Iterable[Any],
        *,
        audit_id: str,
    ) -> list[dict[str, Any]]:
        """Save multiple findings without merging their identities."""

        if isinstance(findings, (str, bytes, Mapping)):
            raise TypeError(
                "findings must be an iterable of finding records."
            )

        return [
            self.save_finding(
                finding,
                audit_id=audit_id,
            )
            for finding in findings
        ]

    # --------------------------------------------------------
    # Build filters
    # --------------------------------------------------------

    def _build_filters(
        self,
        *,
        audit_id: str,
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
    ) -> tuple[list[str], list[Any]]:
        """Build parameterized, schema-aware SQL filters."""

        if not audit_id:
            raise ValueError("audit_id is required.")

        columns = self._table_columns()

        conditions = ["audit_id = ?"]
        parameters: list[Any] = [audit_id]

        filters = {
            "finding_type": finding_type,
            "severity": severity,
            "priority": priority,
            "category_id": category_id,
            "rule_id": rule_id,
            "status": status,
            "entity_type": entity_type,
            "source": source,
        }

        for field_name, value in filters.items():
            if value is None:
                continue

            column = self._resolve_column(
                self.FILTER_COLUMNS[field_name]
            )

            if column is None:
                raise RuntimeError(
                    f"Cannot filter findings by '{field_name}': "
                    "the corresponding database column is missing."
                )

            conditions.append(f"{column} = ?")
            parameters.append(value)

        selected_entity_id = entity_id or page_id

        if selected_entity_id is not None:
            entity_column = self._resolve_column(
                (
                    "entity_id",
                    "page_id",
                    "affected_entity_id",
                )
            )

            if entity_column is None:
                raise RuntimeError(
                    "The findings table has no entity ID column."
                )

            conditions.append(f"{entity_column} = ?")
            parameters.append(selected_entity_id)

        if search:
            searchable = [
                column
                for column in self.SEARCH_COLUMNS
                if column in columns
            ]

            if not searchable:
                raise RuntimeError(
                    "No searchable findings columns are available."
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
    # List findings
    # --------------------------------------------------------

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
        limit: int = 50,
        offset: int = 0,
    ) -> list[dict[str, Any]]:
        """Retrieve filtered and paginated findings."""

        limit, offset = self._validate_pagination(
            limit,
            offset,
        )

        conditions, parameters = self._build_filters(
            audit_id=audit_id,
            finding_type=finding_type,
            severity=severity,
            priority=priority,
            category_id=category_id,
            rule_id=rule_id,
            status=status,
            entity_type=entity_type,
            entity_id=entity_id,
            page_id=page_id,
            source=source,
            search=search,
        )

        columns = self._table_columns()

        if sort_by not in columns:
            raise ValueError(
                f"Unsupported findings sort column: {sort_by}"
            )

        sort_order = sort_order.strip().upper()

        if sort_order not in {"ASC", "DESC"}:
            raise ValueError(
                "sort_order must be ASC or DESC."
            )

        order_clause = f"{sort_by} {sort_order}"

        if sort_by != "finding_id":
            order_clause += ", finding_id ASC"

        parameters.extend([limit, offset])

        rows = self.store.fetchall(
            f"""
            SELECT *
            FROM findings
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
    # List confirmed SEO issues
    # --------------------------------------------------------

    def list_confirmed_issues(
        self,
        audit_id: str,
        *,
        severity: str | None = None,
        priority: str | None = None,
        status: str | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> list[dict[str, Any]]:
        """Retrieve only explicitly classified confirmed issues."""

        return self.list_findings(
            audit_id,
            finding_type="confirmed_issue",
            severity=severity,
            priority=priority,
            status=status,
            limit=limit,
            offset=offset,
        )

    # --------------------------------------------------------
    # List findings by page
    # --------------------------------------------------------

    def get_findings_by_page(
        self,
        audit_id: str,
        page_id: str,
        *,
        limit: int = 100,
        offset: int = 0,
    ) -> list[dict[str, Any]]:
        """Retrieve findings associated with a page."""

        return self.list_findings(
            audit_id,
            page_id=page_id,
            limit=limit,
            offset=offset,
        )

    # --------------------------------------------------------
    # Count findings
    # --------------------------------------------------------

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
        """Count records matching the selected filters."""

        conditions, parameters = self._build_filters(
            audit_id=audit_id,
            finding_type=finding_type,
            severity=severity,
            priority=priority,
            category_id=category_id,
            rule_id=rule_id,
            status=status,
            entity_type=entity_type,
            entity_id=entity_id,
            page_id=page_id,
            source=source,
            search=search,
        )

        row = self.store.fetchone(
            f"""
            SELECT COUNT(*) AS total
            FROM findings
            WHERE {" AND ".join(conditions)}
            """,
            tuple(parameters),
        )

        return int(row["total"]) if row else 0

    # --------------------------------------------------------
    # Summary by classification
    # --------------------------------------------------------

    def get_finding_summary(
        self,
        audit_id: str,
    ) -> dict[str, Any]:
        """
        Return classification, severity and lifecycle counts.

        These totals preserve the distinction between
        confirmed SEO issues and analytical observations.
        """

        columns = self._table_columns()

        summary: dict[str, Any] = {
            "audit_id": audit_id,
            "total": self.count_findings(audit_id),
            "by_type": {},
            "by_severity": {},
            "by_status": {},
            "confirmed_issues": self.count_findings(
                audit_id,
                finding_type="confirmed_issue",
            ),
            "observations": self.count_findings(
                audit_id,
                finding_type="observation",
            ),
            "opportunities": self.count_findings(
                audit_id,
                finding_type="opportunity",
            ),
            "informational": self.count_findings(
                audit_id,
                finding_type="informational",
            ),
            "diagnostics": self.count_findings(
                audit_id,
                finding_type="diagnostic",
            ),
            "unverified": self.count_findings(
                audit_id,
                finding_type="unverified",
            ),
        }

        for field_name, destination in (
            ("finding_type", "by_type"),
            ("severity", "by_severity"),
            ("status", "by_status"),
        ):
            column = self._resolve_column((field_name,))

            if column is None:
                continue

            rows = self.store.fetchall(
                f"""
                SELECT {column} AS label, COUNT(*) AS total
                FROM findings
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
    # Update lifecycle status
    # --------------------------------------------------------

    def update_status(
        self,
        finding_id: str,
        *,
        audit_id: str,
        status: str,
        status_note: str | None = None,
    ) -> dict[str, Any]:
        """
        Update the lifecycle state of a finding.

        This changes tracking status only. It does not change
        the finding classification or severity.
        """

        if not status or not status.strip():
            raise ValueError(
                "Finding status cannot be empty."
            )

        existing = self.get_finding(
            finding_id,
            audit_id=audit_id,
        )

        if existing is None:
            raise LookupError(
                f"Finding '{finding_id}' does not exist."
            )

        columns = self._table_columns()

        status_column = self._resolve_column(
            ("status", "tracking_status")
        )

        if status_column is None:
            raise RuntimeError(
                "The findings table has no lifecycle status column."
            )

        updates: dict[str, Any] = {
            status_column: status,
        }

        if "updated_at" in columns:
            updates["updated_at"] = self._utc_now()

        if (
            status_note is not None
            and "status_note" in columns
        ):
            updates["status_note"] = status_note

        assignments = ", ".join(
            f"{column} = ?"
            for column in updates
        )

        parameters = list(updates.values())
        parameters.extend([finding_id, audit_id])

        self.store.execute(
            f"""
            UPDATE findings
            SET {assignments}
            WHERE finding_id = ?
              AND audit_id = ?
            """,
            tuple(parameters),
        )

        updated = self.get_finding(
            finding_id,
            audit_id=audit_id,
        )

        if updated is None:
            raise RuntimeError(
                "Updated finding could not be retrieved."
            )

        return updated

    # --------------------------------------------------------
    # Existence check
    # --------------------------------------------------------

    def finding_exists(
        self,
        finding_id: str,
        *,
        audit_id: str,
    ) -> bool:
        """Check whether a finding exists in an audit."""

        row = self.store.fetchone(
            """
            SELECT 1
            FROM findings
            WHERE finding_id = ?
              AND audit_id = ?
            LIMIT 1
            """,
            (finding_id, audit_id),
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
        """Validate and constrain pagination values."""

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
