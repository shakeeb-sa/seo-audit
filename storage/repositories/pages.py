
"""
Page repository.

Responsibilities:
- Persist canonical page records.
- Retrieve individual pages and page profiles.
- List pages with filtering, sorting and pagination.
- Count pages without loading all records.
- Update existing page records.
- Preserve structured extraction data.

SQLite is the authoritative source of structured page data.
"""

from __future__ import annotations

import json

from dataclasses import asdict, is_dataclass
from datetime import date, datetime
from enum import Enum
from pathlib import Path
from typing import Any, Mapping


class PageRepository:
    """Repository for page-level database operations."""

    TABLE = "pages"
    MAX_PAGE_SIZE = 1000

    JSON_FIELDS = {
        "discovery_sources",
        "extraction_states",
        "http_response",
        "http_headers",
        "redirect_chain",
        "canonical_data",
        "indexability_data",
        "content_snapshot",
        "content_references",
        "extraction_results",
        "extraction_summary",
        "metadata",
        "source_results",
        "rendered_results",
        "diagnostics",
    }

    ALIASES = {
        "id": "page_id",
        "page_url": "requested_url",
        "url": "requested_url",
        "normalized_url": "normalized_url",
        "normalised_url": "normalized_url",
        "final_url": "final_url",
        "crawl_depth": "depth",
        "status_code": "http_status",
        "http_status_code": "http_status",
        "indexable": "is_indexable",
    }

    FILTER_COLUMNS = {
        "status": ("crawl_status", "fetch_status", "status"),
        "page_type": ("page_type",),
        "http_status": ("http_status", "http_status_code", "status_code"),
        "depth": ("depth", "crawl_depth"),
        "indexable": ("is_indexable", "indexable"),
    }

    SEARCH_COLUMNS = (
        "requested_url",
        "normalized_url",
        "final_url",
        "url",
        "title",
        "meta_title",
        "page_title",
    )

    # --------------------------------------------------------
    # Initialization
    # --------------------------------------------------------

    def __init__(self, store: Any) -> None:
        """
        Initialize the repository.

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
        """Read available columns from the pages table."""

        if self._columns_cache is not None:
            return self._columns_cache

        rows = self.store.fetchall(
            f"PRAGMA table_info({self.TABLE})"
        )

        if not rows:
            raise RuntimeError(
                "The pages table does not exist. "
                "Apply the database migrations first."
            )

        columns = set()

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
        """Return the first available column."""

        columns = self._table_columns()

        for candidate in candidates:
            if candidate in columns:
                return candidate

        return None

    # --------------------------------------------------------
    # Serialization helpers
    # --------------------------------------------------------

    @classmethod
    def _json_safe(cls, value: Any) -> Any:
        """Convert values into JSON-compatible objects."""

        if isinstance(value, Enum):
            return value.value

        if isinstance(value, (datetime, date)):
            return value.isoformat()

        if isinstance(value, Path):
            return str(value)

        if hasattr(value, "model_dump"):
            return cls._json_safe(
                value.model_dump(mode="json")
            )

        if is_dataclass(value) and not isinstance(value, type):
            return cls._json_safe(asdict(value))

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
        """Serialize a value into JSON text."""

        return json.dumps(
            cls._json_safe(value),
            ensure_ascii=False,
            sort_keys=True,
        )

    @staticmethod
    def _record_to_dict(page: Any) -> dict[str, Any]:
        """Convert a page model or mapping into a dictionary."""

        if isinstance(page, Mapping):
            return dict(page)

        if hasattr(page, "model_dump"):
            return page.model_dump(mode="json")

        if is_dataclass(page) and not isinstance(page, type):
            return asdict(page)

        if hasattr(page, "__dict__"):
            return dict(vars(page))

        raise TypeError(
            "Page must be a mapping, dataclass or model."
        )

    @classmethod
    def _deserialize(
        cls,
        row: Any,
    ) -> dict[str, Any] | None:
        """Convert a SQLite row into a page dictionary."""

        if row is None:
            return None

        record = dict(row)

        for key in list(record):
            if not key.endswith("_json"):
                continue

            raw_value = record.pop(key)

            application_key = key[:-5]

            if raw_value is None:
                record[application_key] = {}
                continue

            try:
                record[application_key] = json.loads(
                    raw_value
                )
            except (TypeError, ValueError):
                record[application_key] = {}

        for key in cls.JSON_FIELDS:
            value = record.get(key)

            if isinstance(value, str):
                try:
                    record[key] = json.loads(value)
                except (TypeError, ValueError):
                    pass

        return record

    # --------------------------------------------------------
    # Page payload preparation
    # --------------------------------------------------------

    def _prepare_payload(
        self,
        page: Any,
        audit_id: str | None = None,
        *,
        insert: bool = False,
    ) -> dict[str, Any]:
        """
        Prepare a page record using columns supported
        by the current database schema.
        """

        data = self._record_to_dict(page)
        columns = self._table_columns()

        if audit_id is not None:
            data["audit_id"] = audit_id

        # Normalize common legacy field names.
        for old_name, new_name in self.ALIASES.items():
            if old_name in data:
                if new_name not in data:
                    data[new_name] = data[old_name]

                if old_name != new_name:
                    data.pop(old_name, None)

        page_id = data.get("page_id")

        audit_id = data.get("audit_id")

        if not page_id:
            raise ValueError(
                "A page_id is required to save a page."
            )

        if not audit_id:
            raise ValueError(
                "An audit_id is required to save a page."
            )

        now = self._utc_now()

        if insert:
            if "created_at" in columns:
                data.setdefault("created_at", now)

        if "updated_at" in columns:
            data["updated_at"] = now

        # Map structured values to JSON database columns.
        for field in self.JSON_FIELDS:
            json_column = f"{field}_json"

            if field in data and json_column in columns:
                data[json_column] = self._json_dump(
                    data.pop(field)
                )

        # Preserve other unstructured page data if the
        # migration provides a general JSON payload column.
        payload_column = next(
            (
                name
                for name in (
                    "page_data_json",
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

        # Only send fields supported by the actual table.
        payload = {
            key: value
            for key, value in data.items()
            if key in columns
        }

        # Serialize nested values when stored in JSON columns.
        for key, value in list(payload.items()):
            if key.endswith("_json"):
                payload[key] = self._json_dump(value)

        return payload

    @staticmethod
    def _utc_now() -> str:
        """Return the current UTC timestamp."""

        return (
            datetime.now()
            .astimezone()
            .isoformat()
            .replace("+00:00", "Z")
        )

    # --------------------------------------------------------
    # Retrieve one page
    # --------------------------------------------------------

    def get_page(
        self,
        page_id: str,
        *,
        audit_id: str | None = None,
    ) -> dict[str, Any] | None:
        """Retrieve a page by its unique ID."""

        if not page_id:
            raise ValueError("page_id cannot be empty.")

        query = """
            SELECT *
            FROM pages
            WHERE page_id = ?
        """

        parameters: list[Any] = [page_id]

        if audit_id is not None:
            query += " AND audit_id = ?"
            parameters.append(audit_id)

        row = self.store.fetchone(
            query,
            tuple(parameters),
        )

        return self._deserialize(row)

    # --------------------------------------------------------
    # Retrieve page by URL
    # --------------------------------------------------------

    def get_page_by_url(
        self,
        audit_id: str,
        url: str,
    ) -> dict[str, Any] | None:
        """Retrieve a page using its URL within one audit."""

        if not audit_id or not url:
            raise ValueError(
                "Both audit_id and url are required."
            )

        columns = self._table_columns()

        url_columns = [
            name
            for name in (
                "requested_url",
                "normalized_url",
                "final_url",
                "url",
            )
            if name in columns
        ]

        if not url_columns:
            raise RuntimeError(
                "The pages table has no supported URL column."
            )

        conditions = " OR ".join(
            f"{name} = ?"
            for name in url_columns
        )

        parameters = [url] * len(url_columns)

        parameters.insert(0, audit_id)

        row = self.store.fetchone(
            f"""
            SELECT *
            FROM pages
            WHERE audit_id = ?
              AND ({conditions})
            LIMIT 1
            """,
            tuple(parameters),
        )

        return self._deserialize(row)

    # --------------------------------------------------------
    # Save or update one page
    # --------------------------------------------------------

    def save_page(
        self,
        page: Any,
        *,
        audit_id: str | None = None,
    ) -> dict[str, Any]:
        """
        Insert a new page or update an existing page.

        Existing page records are updated without replacing
        the row, preserving dependent database relationships.
        """

        data = self._record_to_dict(page)

        if audit_id is not None:
            data["audit_id"] = audit_id

        page_id = data.get(
            "page_id",
            data.get("id"),
        )

        if not page_id:
            raise ValueError(
                "A page_id is required."
            )

        audit_id = data.get("audit_id")

        if not audit_id:
            raise ValueError(
                "An audit_id is required."
            )

        existing = self.get_page(
            str(page_id),
            audit_id=str(audit_id),
        )

        payload = self._prepare_payload(
            data,
            audit_id=str(audit_id),
            insert=existing is None,
        )

        if existing is None:
            columns = list(payload)

            if not columns:
                raise ValueError(
                    "No compatible page fields were provided."
                )

            placeholders = ", ".join(
                "?" for _ in columns
            )

            column_sql = ", ".join(columns)

            self.store.execute(
                f"""
                INSERT INTO pages ({column_sql})
                VALUES ({placeholders})
                """,
                tuple(payload[column] for column in columns),
            )

        else:
            update_fields = {
                key: value
                for key, value in payload.items()
                if key not in {"page_id", "audit_id", "created_at"}
            }

            if update_fields:
                assignments = ", ".join(
                    f"{key} = ?"
                    for key in update_fields
                )

                parameters = list(update_fields.values())
                parameters.extend([page_id, audit_id])

                self.store.execute(
                    f"""
                    UPDATE pages
                    SET {assignments}
                    WHERE page_id = ?
                      AND audit_id = ?
                    """,
                    tuple(parameters),
                )

        return self._require_page(
            str(page_id),
            audit_id=str(audit_id),
        )

    # --------------------------------------------------------
    # Save multiple pages
    # --------------------------------------------------------

    def save_pages(
        self,
        pages: list[Any],
        *,
        audit_id: str | None = None,
    ) -> list[dict[str, Any]]:
        """Save multiple page records."""

        if not isinstance(pages, list):
            raise TypeError("pages must be a list.")

        saved = []

        for page in pages:
            saved.append(
                self.save_page(
                    page,
                    audit_id=audit_id,
                )
            )

        return saved

    # --------------------------------------------------------
    # Update page fields
    # --------------------------------------------------------

    def update_page(
        self,
        page_id: str,
        updates: Mapping[str, Any],
        *,
        audit_id: str,
    ) -> dict[str, Any]:
        """Update selected fields on an existing page."""

        if not isinstance(updates, Mapping):
            raise TypeError("updates must be a mapping.")

        if not updates:
            raise ValueError("updates cannot be empty.")

        self._require_page(
            page_id,
            audit_id=audit_id,
        )

        payload = self._prepare_payload(
            {
                **dict(updates),
                "page_id": page_id,
                "audit_id": audit_id,
            },
            audit_id=audit_id,
        )

        payload.pop("page_id", None)
        payload.pop("audit_id", None)
        payload.pop("created_at", None)

        if not payload:
            raise ValueError(
                "No supported page fields were supplied."
            )

        assignments = ", ".join(
            f"{column} = ?"
            for column in payload
        )

        parameters = list(payload.values())
        parameters.extend([page_id, audit_id])

        self.store.execute(
            f"""
            UPDATE pages
            SET {assignments}
            WHERE page_id = ?
              AND audit_id = ?
            """,
            tuple(parameters),
        )

        return self._require_page(
            page_id,
            audit_id=audit_id,
        )

    # --------------------------------------------------------
    # Build list filters
    # --------------------------------------------------------

    def _build_filters(
        self,
        *,
        audit_id: str,
        status: str | None = None,
        page_type: str | None = None,
        http_status: int | None = None,
        indexable: bool | None = None,
        depth: int | None = None,
        search: str | None = None,
    ) -> tuple[list[str], list[Any]]:
        """Build safe SQL conditions using known columns."""

        if not audit_id:
            raise ValueError("audit_id is required.")

        columns = self._table_columns()

        conditions = ["audit_id = ?"]
        parameters: list[Any] = [audit_id]

        filters = {
            "status": status,
            "page_type": page_type,
            "http_status": http_status,
            "indexable": indexable,
            "depth": depth,
        }

        for filter_name, value in filters.items():
            if value is None:
                continue

            column = self._resolve_column(
                self.FILTER_COLUMNS[filter_name]
            )

            if column is None:
                raise RuntimeError(
                    f"Cannot filter by {filter_name}: "
                    "the corresponding database column "
                    "does not exist."
                )

            if filter_name == "indexable":
                value = int(value)

            conditions.append(f"{column} = ?")
            parameters.append(value)

        if search:
            search_columns = [
                name
                for name in self.SEARCH_COLUMNS
                if name in columns
            ]

            if not search_columns:
                raise RuntimeError(
                    "No searchable page columns exist."
                )

            conditions.append(
                "("
                + " OR ".join(
                    f"{column} LIKE ?"
                    for column in search_columns
                )
                + ")"
            )

            parameters.extend(
                [f"%{search.strip()}%"] * len(search_columns)
            )

        return conditions, parameters

    # --------------------------------------------------------
    # List pages with filters and pagination
    # --------------------------------------------------------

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
        limit: int = 50,
        offset: int = 0,
    ) -> list[dict[str, Any]]:
        """
        Return filtered and paginated pages.

        Sorting is restricted to actual database columns.
        """

        limit, offset = self._validate_pagination(
            limit,
            offset,
        )

        conditions, parameters = self._build_filters(
            audit_id=audit_id,
            status=status,
            page_type=page_type,
            http_status=http_status,
            indexable=indexable,
            depth=depth,
            search=search,
        )

        columns = self._table_columns()

        if sort_by not in columns:
            raise ValueError(
                f"Unsupported sort column: {sort_by}"
            )

        sort_order = sort_order.strip().upper()

        if sort_order not in {"ASC", "DESC"}:
            raise ValueError(
                "sort_order must be ASC or DESC."
            )

        order_clause = f"{sort_by} {sort_order}"

        if sort_by != "page_id" and "page_id" in columns:
            order_clause += ", page_id ASC"

        parameters.extend([limit, offset])

        rows = self.store.fetchall(
            f"""
            SELECT *
            FROM pages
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
    # Count pages
    # --------------------------------------------------------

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
        """Count matching pages without loading page records."""

        conditions, parameters = self._build_filters(
            audit_id=audit_id,
            status=status,
            page_type=page_type,
            http_status=http_status,
            indexable=indexable,
            depth=depth,
            search=search,
        )

        row = self.store.fetchone(
            f"""
            SELECT COUNT(*) AS total
            FROM pages
            WHERE {" AND ".join(conditions)}
            """,
            tuple(parameters),
        )

        return int(row["total"]) if row else 0

    # --------------------------------------------------------
    # Complete page profile
    # --------------------------------------------------------

    def get_page_profile(
        self,
        audit_id: str,
        page_id: str,
    ) -> dict[str, Any] | None:
        """
        Retrieve the canonical page profile.

        The profile retains all page-level fields and
        deserialized extraction information stored on the
        page record.
        """

        if not audit_id or not page_id:
            raise ValueError(
                "Both audit_id and page_id are required."
            )

        return self.get_page(
            page_id,
            audit_id=audit_id,
        )

    # --------------------------------------------------------
    # Page existence
    # --------------------------------------------------------

    def page_exists(
        self,
        page_id: str,
        *,
        audit_id: str,
    ) -> bool:
        """Check whether a page exists within an audit."""

        row = self.store.fetchone(
            """
            SELECT 1
            FROM pages
            WHERE page_id = ?
              AND audit_id = ?
            LIMIT 1
            """,
            (page_id, audit_id),
        )

        return row is not None

    # --------------------------------------------------------
    # Internal validation helpers
    # --------------------------------------------------------

    def _require_page(
        self,
        page_id: str,
        *,
        audit_id: str,
    ) -> dict[str, Any]:
        """Retrieve a page or raise LookupError."""

        page = self.get_page(
            page_id,
            audit_id=audit_id,
        )

        if page is None:
            raise LookupError(
                f"Page '{page_id}' does not exist "
                f"in audit '{audit_id}'."
            )

        return page

    @classmethod
    def _validate_pagination(
        cls,
        limit: int,
        offset: int,
    ) -> tuple[int, int]:
        """Validate and constrain pagination parameters."""

        if isinstance(limit, bool) or not isinstance(limit, int):
            raise TypeError("limit must be an integer.")

        if isinstance(offset, bool) or not isinstance(offset, int):
            raise TypeError("offset must be an integer.")

        if limit < 1:
            raise ValueError("limit must be at least 1.")

        if offset < 0:
            raise ValueError("offset cannot be negative.")

        return min(limit, cls.MAX_PAGE_SIZE), offset
