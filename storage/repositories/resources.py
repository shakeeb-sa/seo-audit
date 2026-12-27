
"""
Resource repository.

Responsibilities:
- Persist unique resource records.
- Preserve individual resource occurrences.
- Persist page-resource relationships.
- Retrieve resources by ID, page and audit.
- Filter resources by type, status and host.
- Retrieve pages using a resource.
- Search resource URLs and MIME types.
- Summarise resource usage and duplicate references.

The repository does not download resources or make
independent HTTP requests. Crawler observations are supplied
by extraction/resources.py.
"""

from __future__ import annotations

import json

from datetime import datetime, timezone
from typing import Any, Iterable, Mapping


class ResourceRepository:
    """SQLite repository for extracted website resources."""

    RESOURCE_TABLE = "resources"
    OCCURRENCE_TABLE = "resource_occurrences"
    RELATIONSHIP_TABLE = "page_resources"

    MAX_PAGE_SIZE = 1000

    JSON_FIELDS = {
        "source_types",
        "page_ids",
        "page_urls",
        "request_initiators",
        "redirect_chain",
        "timing",
        "request_headers",
        "response_headers",
        "metadata",
        "occurrence_ids",
        "reference_sources",
        "reference_types",
        "source_details",
    }

    ALIASES = {
        "normalized_resource_url": "normalized_url",
        "normalised_url": "normalized_url",
        "mime": "mime_type",
        "size_bytes": "file_size_bytes",
        "transfer_bytes": "transfer_size_bytes",
        "http_status": "status_code",
        "status": "status_state",
        "method": "request_method",
        "is_third_party": "third_party",
        "first_seen": "first_seen_at",
        "last_seen": "last_seen_at",
        "sources": "source_types",
        "browser_requested": "browser_observed",
        "resource_url_id": "resource_id",
        "parent_page_id": "page_id",
        "parent_page_url": "page_url",
        "resource_url_value": "resource_url",
    }

    SEARCH_COLUMNS = (
        "url",
        "normalized_url",
        "hostname",
        "mime_type",
        "resource_type",
        "resource_key",
    )

    # --------------------------------------------------------
    # Initialization
    # --------------------------------------------------------

    def __init__(self, store: Any) -> None:
        """
        Initialize the resource repository.

        Parameters
        ----------
        store:
            Initialized SQLiteStore instance.
        """

        self.store = store
        self._schema_cache: dict[str, set[str]] = {}

    # --------------------------------------------------------
    # Schema helpers
    # --------------------------------------------------------

    def _table_columns(
        self,
        table: str,
        *,
        required: bool = True,
    ) -> set[str]:
        """Return columns available in a SQLite table."""

        if table in self._schema_cache:
            return self._schema_cache[table]

        rows = self.store.fetchall(
            f"PRAGMA table_info({table})"
        )

        if not rows:
            if required:
                raise RuntimeError(
                    f"Database table '{table}' does not exist. "
                    "Apply the database migrations first."
                )

            return set()

        columns = set()

        for row in rows:
            if isinstance(row, Mapping):
                columns.add(str(row["name"]))
            else:
                columns.add(str(row[1]))

        self._schema_cache[table] = columns

        return columns

    def _resolve_column(
        self,
        table: str,
        candidates: tuple[str, ...],
    ) -> str | None:
        """Resolve a column against the actual schema."""

        columns = self._table_columns(table)

        for candidate in candidates:
            if candidate in columns:
                return candidate

        return None

    def _audit_filter(
        self,
        table: str,
        audit_id: str | None,
    ) -> tuple[str, list[Any]]:
        """Build an audit filter when the table supports it."""

        columns = self._table_columns(table)

        if "audit_id" not in columns:
            return "", []

        if audit_id is None:
            raise ValueError(
                "audit_id is required for this repository query."
            )

        return "audit_id = ?", [audit_id]

    # --------------------------------------------------------
    # Conversion helpers
    # --------------------------------------------------------

    @classmethod
    def _to_dict(cls, value: Any) -> dict[str, Any]:
        """Convert a mapping or compatible model to a dictionary."""

        if isinstance(value, Mapping):
            return dict(value)

        if hasattr(value, "to_dict"):
            return value.to_dict()

        if hasattr(value, "model_dump"):
            return value.model_dump(mode="json")

        if hasattr(value, "__dataclass_fields__"):
            from dataclasses import asdict

            return asdict(value)

        if hasattr(value, "__dict__"):
            return dict(vars(value))

        raise TypeError(
            "Expected a mapping, dataclass or compatible model."
        )

    @classmethod
    def _json_safe(cls, value: Any) -> Any:
        """Convert nested values into JSON-compatible data."""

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
        """Serialize structured data."""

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
        """Convert a database row to a dictionary."""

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

        for key in cls.JSON_FIELDS:
            value = record.get(key)

            if isinstance(value, str):
                try:
                    record[key] = json.loads(value)
                except (ValueError, TypeError):
                    pass

        return record

    # --------------------------------------------------------
    # Payload preparation
    # --------------------------------------------------------

    def _prepare_payload(
        self,
        table: str,
        record: Any,
        *,
        audit_id: str | None = None,
        insert: bool = False,
    ) -> dict[str, Any]:
        """Prepare a record using columns supported by the table."""

        data = self._to_dict(record)
        columns = self._table_columns(table)

        for old_name, new_name in self.ALIASES.items():
            if old_name in data:
                if new_name not in data:
                    data[new_name] = data[old_name]

                if old_name != new_name:
                    data.pop(old_name, None)

        if audit_id is not None and "audit_id" in columns:
            data["audit_id"] = audit_id

        now = self._utc_now()

        if insert and "created_at" in columns:
            data.setdefault("created_at", now)

        if "updated_at" in columns:
            data["updated_at"] = now

        # Map nested fields to dedicated JSON columns.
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

        # Preserve remaining extractor fields when a payload
        # column is available.
        payload_column = next(
            (
                name
                for name in (
                    "resource_data_json",
                    "occurrence_data_json",
                    "relationship_data_json",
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

        for key, value in list(payload.items()):
            if key.endswith("_json") and not isinstance(value, str):
                payload[key] = self._json_dump(value)

        return payload

    # --------------------------------------------------------
    # Generic record persistence
    # --------------------------------------------------------

    def _save_record(
        self,
        table: str,
        record: Any,
        *,
        identity_column: str,
        audit_id: str | None = None,
    ) -> dict[str, Any]:
        """Insert or update one record."""

        data = self._to_dict(record)

        identity = data.get(identity_column)

        if not identity:
            raise ValueError(
                f"{identity_column} is required."
            )

        columns = self._table_columns(table)

        if identity_column not in columns:
            raise RuntimeError(
                f"Table '{table}' does not contain "
                f"'{identity_column}'."
            )

        if audit_id is not None:
            data["audit_id"] = audit_id

        existing_query = (
            f"SELECT * FROM {table} "
            f"WHERE {identity_column} = ?"
        )

        parameters: list[Any] = [identity]

        if "audit_id" in columns:
            if audit_id is None:
                raise ValueError(
                    "audit_id is required for this record."
                )

            existing_query += " AND audit_id = ?"
            parameters.append(audit_id)

        existing = self.store.fetchone(
            existing_query,
            tuple(parameters),
        )

        payload = self._prepare_payload(
            table,
            data,
            audit_id=audit_id,
            insert=existing is None,
        )

        if not payload:
            raise ValueError(
                f"No compatible columns supplied for '{table}'."
            )

        if existing is None:
            names = list(payload)

            placeholders = ", ".join(
                "?" for _ in names
            )

            self.store.execute(
                f"""
                INSERT INTO {table} ({", ".join(names)})
                VALUES ({placeholders})
                """,
                tuple(payload[name] for name in names),
            )

        else:
            updates = {
                key: value
                for key, value in payload.items()
                if key not in {
                    identity_column,
                    "audit_id",
                    "created_at",
                }
            }

            if updates:
                assignments = ", ".join(
                    f"{key} = ?"
                    for key in updates
                )

                values = list(updates.values())
                values.append(identity)

                where = f"{identity_column} = ?"

                if "audit_id" in columns:
                    where += " AND audit_id = ?"
                    values.append(audit_id)

                self.store.execute(
                    f"""
                    UPDATE {table}
                    SET {assignments}
                    WHERE {where}
                    """,
                    tuple(values),
                )

        return self._get_record(
            table,
            identity_column,
            identity,
            audit_id=audit_id,
        )

    def _get_record(
        self,
        table: str,
        identity_column: str,
        identity: str,
        *,
        audit_id: str | None = None,
    ) -> dict[str, Any]:
        """Retrieve one record by its identity."""

        columns = self._table_columns(table)

        query = (
            f"SELECT * FROM {table} "
            f"WHERE {identity_column} = ?"
        )

        parameters: list[Any] = [identity]

        if "audit_id" in columns:
            if audit_id is None:
                raise ValueError("audit_id is required.")

            query += " AND audit_id = ?"
            parameters.append(audit_id)

        row = self.store.fetchone(
            query,
            tuple(parameters),
        )

        result = self._deserialize(row)

        if result is None:
            raise RuntimeError(
                f"Could not retrieve saved record "
                f"'{identity}'."
            )

        return result

    # --------------------------------------------------------
    # Unique resource records
    # --------------------------------------------------------

    def save_resource(
        self,
        resource: Any,
        *,
        audit_id: str | None = None,
    ) -> dict[str, Any]:
        """Save one unique resource record."""

        return self._save_record(
            self.RESOURCE_TABLE,
            resource,
            identity_column="resource_id",
            audit_id=audit_id,
        )

    def save_resources(
        self,
        resources: Iterable[Any],
        *,
        audit_id: str,
    ) -> list[dict[str, Any]]:
        """Save multiple unique resource records."""

        if isinstance(resources, (str, bytes, Mapping)):
            raise TypeError(
                "resources must be an iterable of records."
            )

        return [
            self.save_resource(
                resource,
                audit_id=audit_id,
            )
            for resource in resources
        ]

    def get_resource(
        self,
        resource_id: str,
        *,
        audit_id: str | None = None,
    ) -> dict[str, Any] | None:
        """Retrieve a resource by ID."""

        columns = self._table_columns(
            self.RESOURCE_TABLE
        )

        query = """
            SELECT *
            FROM resources
            WHERE resource_id = ?
        """

        parameters: list[Any] = [resource_id]

        if "audit_id" in columns:
            if audit_id is None:
                raise ValueError("audit_id is required.")

            query += " AND audit_id = ?"
            parameters.append(audit_id)

        row = self.store.fetchone(
            query,
            tuple(parameters),
        )

        return self._deserialize(row)

    def resource_exists(
        self,
        resource_id: str,
        *,
        audit_id: str | None = None,
    ) -> bool:
        """Check whether a resource exists."""

        return self.get_resource(
            resource_id,
            audit_id=audit_id,
        ) is not None

    # --------------------------------------------------------
    # Resource occurrences
    # --------------------------------------------------------

    def save_occurrence(
        self,
        occurrence: Any,
        *,
        audit_id: str | None = None,
    ) -> dict[str, Any]:
        """Save one individual resource occurrence."""

        self._table_columns(
            self.OCCURRENCE_TABLE
        )

        return self._save_record(
            self.OCCURRENCE_TABLE,
            occurrence,
            identity_column="occurrence_id",
            audit_id=audit_id,
        )

    def save_occurrences(
        self,
        occurrences: Iterable[Any],
        *,
        audit_id: str,
    ) -> list[dict[str, Any]]:
        """Save individual occurrences without deduplication."""

        if isinstance(occurrences, (str, bytes, Mapping)):
            raise TypeError(
                "occurrences must be an iterable of records."
            )

        return [
            self.save_occurrence(
                occurrence,
                audit_id=audit_id,
            )
            for occurrence in occurrences
        ]

    def list_occurrences(
        self,
        audit_id: str,
        *,
        resource_id: str | None = None,
        page_id: str | None = None,
        source: str | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> list[dict[str, Any]]:
        """Retrieve individual resource observations."""

        limit, offset = self._validate_pagination(
            limit,
            offset,
        )

        table = self.OCCURRENCE_TABLE
        columns = self._table_columns(table)

        conditions = []
        parameters: list[Any] = []

        if "audit_id" in columns:
            conditions.append("audit_id = ?")
            parameters.append(audit_id)

        if resource_id is not None:
            conditions.append("resource_id = ?")
            parameters.append(resource_id)

        if page_id is not None:
            conditions.append("page_id = ?")
            parameters.append(page_id)

        if source is not None:
            conditions.append("source = ?")
            parameters.append(source)

        parameters.extend([limit, offset])

        rows = self.store.fetchall(
            f"""
            SELECT *
            FROM {table}
            WHERE {" AND ".join(conditions) if conditions else "1 = 1"}
            ORDER BY timestamp ASC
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
    # Page-resource relationships
    # --------------------------------------------------------

    def save_relationship(
        self,
        relationship: Any,
        *,
        audit_id: str | None = None,
    ) -> dict[str, Any]:
        """Save one page-resource relationship."""

        self._table_columns(
            self.RELATIONSHIP_TABLE
        )

        return self._save_record(
            self.RELATIONSHIP_TABLE,
            relationship,
            identity_column="relationship_id",
            audit_id=audit_id,
        )

    def save_relationships(
        self,
        relationships: Iterable[Any],
        *,
        audit_id: str,
    ) -> list[dict[str, Any]]:
        """Save multiple page-resource relationships."""

        if isinstance(relationships, (str, bytes, Mapping)):
            raise TypeError(
                "relationships must be an iterable of records."
            )

        return [
            self.save_relationship(
                relationship,
                audit_id=audit_id,
            )
            for relationship in relationships
        ]

    def get_page_resources(
        self,
        audit_id: str,
        page_id: str,
        *,
        limit: int = 100,
        offset: int = 0,
    ) -> list[dict[str, Any]]:
        """Retrieve resource relationships for one page."""

        limit, offset = self._validate_pagination(
            limit,
            offset,
        )

        table = self.RELATIONSHIP_TABLE
        columns = self._table_columns(table)

        conditions = ["page_id = ?"]
        parameters: list[Any] = [page_id]

        if "audit_id" in columns:
            conditions.insert(0, "audit_id = ?")
            parameters.insert(0, audit_id)

        parameters.extend([limit, offset])

        rows = self.store.fetchall(
            f"""
            SELECT *
            FROM {table}
            WHERE {" AND ".join(conditions)}
            ORDER BY first_seen_at ASC
            LIMIT ?
            OFFSET ?
            """,
            tuple(parameters),
        )

        return [
            self._deserialize(row)
            for row in rows
        ]

    def get_resource_pages(
        self,
        audit_id: str,
        resource_id: str,
        *,
        limit: int = 100,
        offset: int = 0,
    ) -> list[dict[str, Any]]:
        """Retrieve pages that reference a resource."""

        limit, offset = self._validate_pagination(
            limit,
            offset,
        )

        table = self.RELATIONSHIP_TABLE
        columns = self._table_columns(table)

        conditions = ["resource_id = ?"]
        parameters: list[Any] = [resource_id]

        if "audit_id" in columns:
            conditions.insert(0, "audit_id = ?")
            parameters.insert(0, audit_id)

        parameters.extend([limit, offset])

        rows = self.store.fetchall(
            f"""
            SELECT *
            FROM {table}
            WHERE {" AND ".join(conditions)}
            ORDER BY page_url ASC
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
    # Save complete extraction result
    # --------------------------------------------------------

    def save_extraction(
        self,
        extraction: Any,
        *,
        audit_id: str,
    ) -> dict[str, Any]:
        """
        Persist a complete ResourceExtractionResult.

        Saves:
        - Unique resource records.
        - Individual resource occurrences.
        - Page-resource relationships.

        The three datasets retain their separate identities.
        """

        data = self._to_dict(extraction)

        resources = data.get("resources", [])
        occurrences = data.get("occurrences", [])
        relationships = data.get("relationships", [])

        saved_resources = self.save_resources(
            resources,
            audit_id=audit_id,
        )

        saved_occurrences = self.save_occurrences(
            occurrences,
            audit_id=audit_id,
        )

        saved_relationships = self.save_relationships(
            relationships,
            audit_id=audit_id,
        )

        return {
            "audit_id": audit_id,
            "page_id": data.get("page_id"),
            "page_url": data.get("page_url"),
            "resource_count": len(saved_resources),
            "occurrence_count": len(saved_occurrences),
            "relationship_count": len(saved_relationships),
            "extracted_at": data.get("extracted_at"),
            "extraction_status": data.get(
                "extraction_status"
            ),
        }

    # --------------------------------------------------------
    # Resource filtering
    # --------------------------------------------------------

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
        limit: int = 100,
        offset: int = 0,
    ) -> list[dict[str, Any]]:
        """Retrieve filtered and paginated unique resources."""

        limit, offset = self._validate_pagination(
            limit,
            offset,
        )

        table = self.RESOURCE_TABLE
        columns = self._table_columns(table)

        conditions = []
        parameters: list[Any] = []

        if "audit_id" in columns:
            conditions.append("audit_id = ?")
            parameters.append(audit_id)

        filters = {
            "resource_type": resource_type,
            "status_state": status_state,
            "hostname": hostname,
            "third_party": third_party,
            "browser_observed": browser_observed,
            "html_referenced": html_referenced,
        }

        for column, value in filters.items():
            if value is None:
                continue

            if column not in columns:
                raise RuntimeError(
                    f"Cannot filter by {column}: "
                    "the column is unavailable."
                )

            if isinstance(value, bool):
                value = int(value)

            conditions.append(f"{column} = ?")
            parameters.append(value)

        if page_id is not None:
            relationship_columns = self._table_columns(
                self.RELATIONSHIP_TABLE
            )

            if (
                "page_id" not in relationship_columns
                or "resource_id" not in relationship_columns
            ):
                raise RuntimeError(
                    "Page-resource relationships are unavailable."
                )

            join = """
                resource_id IN (
                    SELECT resource_id
                    FROM page_resources
                    WHERE page_id = ?
            """

            join_parameters: list[Any] = [page_id]

            if "audit_id" in relationship_columns:
                join += " AND audit_id = ?"
                join_parameters.append(audit_id)

            join += ")"

            conditions.append(join)
            parameters.extend(join_parameters)

        if search:
            searchable = [
                column
                for column in self.SEARCH_COLUMNS
                if column in columns
            ]

            if not searchable:
                raise RuntimeError(
                    "No searchable resource columns exist."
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

        if sort_by not in columns:
            raise ValueError(
                f"Unsupported sort column: {sort_by}"
            )

        sort_order = sort_order.strip().upper()

        if sort_order not in {"ASC", "DESC"}:
            raise ValueError(
                "sort_order must be ASC or DESC."
            )

        parameters.extend([limit, offset])

        rows = self.store.fetchall(
            f"""
            SELECT *
            FROM resources
            WHERE {" AND ".join(conditions) if conditions else "1 = 1"}
            ORDER BY {sort_by} {sort_order}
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
    # Count resources
    # --------------------------------------------------------

    def count_resources(
        self,
        audit_id: str,
        *,
        resource_type: str | None = None,
        status_state: str | None = None,
        third_party: bool | None = None,
        search: str | None = None,
    ) -> int:
        """Count resources matching selected filters."""

        table = self.RESOURCE_TABLE
        columns = self._table_columns(table)

        conditions = []
        parameters: list[Any] = []

        if "audit_id" in columns:
            conditions.append("audit_id = ?")
            parameters.append(audit_id)

        for column, value in {
            "resource_type": resource_type,
            "status_state": status_state,
            "third_party": third_party,
        }.items():

            if value is None:
                continue

            if column not in columns:
                raise RuntimeError(
                    f"Column '{column}' is unavailable."
                )

            if isinstance(value, bool):
                value = int(value)

            conditions.append(f"{column} = ?")
            parameters.append(value)

        if search:
            searchable = [
                column
                for column in self.SEARCH_COLUMNS
                if column in columns
            ]

            if searchable:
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

        row = self.store.fetchone(
            f"""
            SELECT COUNT(*) AS total
            FROM resources
            WHERE {" AND ".join(conditions) if conditions else "1 = 1"}
            """,
            tuple(parameters),
        )

        return int(row["total"]) if row else 0

    # --------------------------------------------------------
    # Count occurrences
    # --------------------------------------------------------

    def count_occurrences(
        self,
        audit_id: str,
        *,
        resource_id: str | None = None,
        page_id: str | None = None,
    ) -> int:
        """Count individual resource observations."""

        table = self.OCCURRENCE_TABLE
        columns = self._table_columns(table)

        conditions = []
        parameters: list[Any] = []

        if "audit_id" in columns:
            conditions.append("audit_id = ?")
            parameters.append(audit_id)

        if resource_id is not None:
            conditions.append("resource_id = ?")
            parameters.append(resource_id)

        if page_id is not None:
            conditions.append("page_id = ?")
            parameters.append(page_id)

        row = self.store.fetchone(
            f"""
            SELECT COUNT(*) AS total
            FROM {table}
            WHERE {" AND ".join(conditions) if conditions else "1 = 1"}
            """,
            tuple(parameters),
        )

        return int(row["total"]) if row else 0

    # --------------------------------------------------------
    # Pagination validation
    # --------------------------------------------------------

    @classmethod
    def _validate_pagination(
        cls,
        limit: int,
        offset: int,
    ) -> tuple[int, int]:
        """Validate pagination parameters."""

        if isinstance(limit, bool) or not isinstance(limit, int):
            raise TypeError("limit must be an integer.")

        if isinstance(offset, bool) or not isinstance(offset, int):
            raise TypeError("offset must be an integer.")

        if limit < 1:
            raise ValueError(
                "limit must be at least 1."
            )

        if offset < 0:
            raise ValueError(
                "offset cannot be negative."
            )

        return min(limit, cls.MAX_PAGE_SIZE), offset
