
"""
Link repository.

Responsibilities:
- Persist individual link occurrences.
- Preserve repeated links as separate records.
- Retrieve links by ID and audit.
- Retrieve links by source and destination page.
- Search and summarize anchor text.
- Filter links by scope, placement and destination status.
- Update destination crawl information.
- Support pagination and counting.

The repository stores extracted observations.
It does not independently crawl link destinations
or determine whether a destination is broken.
"""

from __future__ import annotations

import json
import uuid

from datetime import datetime, timezone
from typing import Any, Iterable, Mapping


class LinkRepository:
    """SQLite repository for individual link occurrences."""

    TABLE = "links"
    MAX_PAGE_SIZE = 1000

    JSON_FIELDS = {
        "attributes",
        "rel_tokens",
        "image_alt_values",
        "duplicate_of_occurrences",
        "details",
        "metadata",
    }

    ALIASES = {
        "id": "link_id",
        "occurrence_id": "link_id",
        "occurrence_number": "occurrence",
        "source_url": "source_page_url",
        "page_url": "source_page_url",
        "href": "raw_href",
        "destination_url": "resolved_url",
        "target_url": "resolved_url",
        "normalized_destination": "normalized_url",
        "normalised_url": "normalized_url",
        "anchor": "anchor_text",
        "rel": "rel_tokens",
        "link_scope": "scope",
        "link_placement": "placement",
        "is_nofollow": "nofollow",
        "is_sponsored": "sponsored",
        "is_ugc": "ugc",
    }

    FILTER_COLUMNS = {
        "scope": ("scope", "link_scope"),
        "link_type": ("link_type", "type"),
        "placement": ("placement", "link_placement"),
        "source": ("source", "extraction_source"),
        "destination_status": (
            "destination_status",
            "destination_status_state",
        ),
        "nofollow": ("nofollow", "is_nofollow"),
        "sponsored": ("sponsored", "is_sponsored"),
        "ugc": ("ugc", "is_ugc"),
        "image_anchor": ("image_anchor", "is_image_anchor"),
        "hidden": ("hidden", "is_hidden"),
    }

    SEARCH_COLUMNS = (
        "raw_href",
        "resolved_url",
        "normalized_url",
        "anchor_text",
        "raw_anchor_text",
        "title",
        "aria_label",
        "destination_final_url",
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
        """Return the actual columns available in links."""

        if self._columns_cache is not None:
            return self._columns_cache

        rows = self.store.fetchall(
            f"PRAGMA table_info({self.TABLE})"
        )

        if not rows:
            raise RuntimeError(
                "The links table does not exist. "
                "Apply the database migrations first."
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
        """Resolve a column against the current database schema."""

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
        """Convert values into JSON-compatible structures."""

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
        """Serialize nested data into JSON text."""

        return json.dumps(
            cls._json_safe(value),
            ensure_ascii=False,
            sort_keys=True,
        )

    @staticmethod
    def _record_to_dict(link: Any) -> dict[str, Any]:
        """Convert a link model or mapping into a dictionary."""

        if isinstance(link, Mapping):
            return dict(link)

        if hasattr(link, "to_dict"):
            return link.to_dict()

        if hasattr(link, "model_dump"):
            return link.model_dump(mode="json")

        if hasattr(link, "__dataclass_fields__"):
            from dataclasses import asdict

            return asdict(link)

        if hasattr(link, "__dict__"):
            return dict(vars(link))

        raise TypeError(
            "Link must be a mapping or compatible model."
        )

    @classmethod
    def _deserialize(
        cls,
        row: Any,
    ) -> dict[str, Any] | None:
        """Convert a database row into a link dictionary."""

        if row is None:
            return None

        record = dict(row)

        for key in list(record):
            if key.endswith("_json"):
                raw_value = record.pop(key)
                application_key = key[:-5]

                if raw_value is None:
                    record[application_key] = None
                    continue

                try:
                    record[application_key] = json.loads(
                        raw_value
                    )
                except (TypeError, ValueError):
                    record[application_key] = raw_value

        for key in cls.JSON_FIELDS:
            value = record.get(key)

            if isinstance(value, str):
                try:
                    record[key] = json.loads(value)
                except (TypeError, ValueError):
                    pass

        return record

    # --------------------------------------------------------
    # Timestamp helper
    # --------------------------------------------------------

    @staticmethod
    def _utc_now() -> str:
        """Return a timezone-aware UTC timestamp."""

        return datetime.now(
            timezone.utc
        ).isoformat()

    # --------------------------------------------------------
    # Normalize link payload
    # --------------------------------------------------------

    def _prepare_payload(
        self,
        link: Any,
        *,
        audit_id: str | None = None,
        source_page_id: str | None = None,
        insert: bool = False,
    ) -> dict[str, Any]:
        """
        Prepare an individual link occurrence for persistence.

        Unknown fields are retained when the migration offers
        a general JSON payload column.
        """

        data = self._record_to_dict(link)

        if audit_id is not None:
            data["audit_id"] = audit_id

        if source_page_id is not None:
            data["source_page_id"] = source_page_id

        # Normalize common legacy field names.
        for old_name, new_name in self.ALIASES.items():
            if old_name in data:
                if new_name not in data:
                    data[new_name] = data[old_name]

                if old_name != new_name:
                    data.pop(old_name, None)

        if not data.get("link_id"):
            data["link_id"] = str(uuid.uuid4())

        if not data.get("audit_id"):
            raise ValueError(
                "audit_id is required to save a link."
            )

        if not data.get("source_page_id"):
            raise ValueError(
                "source_page_id is required to save a link."
            )

        columns = self._table_columns()

        now = self._utc_now()

        if insert and "created_at" in columns:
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

        # Preserve any additional extractor information.
        payload_column = next(
            (
                name
                for name in (
                    "link_data_json",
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

        # Only use columns supported by the real database.
        payload = {
            key: value
            for key, value in data.items()
            if key in columns
        }

        # Serialize values for JSON-suffixed columns.
        for key, value in list(payload.items()):
            if key.endswith("_json"):
                payload[key] = self._json_dump(value)

        return payload

    # --------------------------------------------------------
    # Retrieve one link
    # --------------------------------------------------------

    def get_link(
        self,
        link_id: str,
        *,
        audit_id: str | None = None,
    ) -> dict[str, Any] | None:
        """Retrieve one link occurrence by its ID."""

        if not link_id:
            raise ValueError("link_id cannot be empty.")

        query = """
            SELECT *
            FROM links
            WHERE link_id = ?
        """

        parameters: list[Any] = [link_id]

        if audit_id is not None:
            query += " AND audit_id = ?"
            parameters.append(audit_id)

        row = self.store.fetchone(
            query,
            tuple(parameters),
        )

        return self._deserialize(row)

    # --------------------------------------------------------
    # Save one link occurrence
    # --------------------------------------------------------

    def save_link(
        self,
        link: Any,
        *,
        audit_id: str | None = None,
        source_page_id: str | None = None,
    ) -> dict[str, Any]:
        """
        Insert or update one individual link occurrence.

        Repeated destinations are not merged. Each occurrence
        retains its own link ID and extraction information.
        """

        data = self._record_to_dict(link)

        if audit_id is not None:
            data["audit_id"] = audit_id

        if source_page_id is not None:
            data["source_page_id"] = source_page_id

        link_id = data.get(
            "link_id",
            data.get("id"),
        )

        if not link_id:
            link_id = str(uuid.uuid4())

        data["link_id"] = str(link_id)

        audit_id = data.get("audit_id")
        source_page_id = data.get("source_page_id")

        if not audit_id:
            raise ValueError("audit_id is required.")

        if not source_page_id:
            raise ValueError("source_page_id is required.")

        existing = self.get_link(
            str(link_id),
            audit_id=str(audit_id),
        )

        payload = self._prepare_payload(
            data,
            audit_id=str(audit_id),
            source_page_id=str(source_page_id),
            insert=existing is None,
        )

        if existing is None:
            columns = list(payload)

            if not columns:
                raise ValueError(
                    "No compatible link fields were provided."
                )

            placeholders = ", ".join(
                "?" for _ in columns
            )

            self.store.execute(
                f"""
                INSERT INTO links ({", ".join(columns)})
                VALUES ({placeholders})
                """,
                tuple(payload[column] for column in columns),
            )

        else:
            update_fields = {
                key: value
                for key, value in payload.items()
                if key not in {
                    "link_id",
                    "audit_id",
                    "source_page_id",
                    "created_at",
                }
            }

            if update_fields:
                assignments = ", ".join(
                    f"{column} = ?"
                    for column in update_fields
                )

                parameters = list(update_fields.values())
                parameters.extend([link_id, audit_id])

                self.store.execute(
                    f"""
                    UPDATE links
                    SET {assignments}
                    WHERE link_id = ?
                      AND audit_id = ?
                    """,
                    tuple(parameters),
                )

        saved = self.get_link(
            str(link_id),
            audit_id=str(audit_id),
        )

        if saved is None:
            raise RuntimeError(
                "Link persistence completed but the "
                "saved record could not be retrieved."
            )

        return saved

    # --------------------------------------------------------
    # Save multiple link occurrences
    # --------------------------------------------------------

    def save_links(
        self,
        links: Iterable[Any],
        *,
        audit_id: str,
        source_page_id: str | None = None,
    ) -> list[dict[str, Any]]:
        """
        Save multiple individual link occurrences.

        Duplicate destinations remain separate records.
        """

        if isinstance(links, (str, bytes, Mapping)):
            raise TypeError(
                "links must be an iterable of link records."
            )

        saved = []

        for link in links:
            saved.append(
                self.save_link(
                    link,
                    audit_id=audit_id,
                    source_page_id=source_page_id,
                )
            )

        return saved

    # --------------------------------------------------------
    # Save complete page extraction result
    # --------------------------------------------------------

    def save_page_links(
        self,
        page_data: Any,
        *,
        audit_id: str,
        source_page_id: str | None = None,
    ) -> list[dict[str, Any]]:
        """
        Save links from a LinkPageData extraction result.

        Source and rendered link occurrences are both retained.
        If the same occurrence is present in both representations,
        its extractor-provided link ID determines its identity.
        """

        data = self._record_to_dict(page_data)

        page_id = (
            source_page_id
            or data.get("page_id")
        )

        if not page_id:
            raise ValueError(
                "source_page_id is required."
            )

        saved = []

        for representation in (
            "source",
            "rendered",
        ):
            result = data.get(representation)

            if result is None:
                continue

            if not isinstance(result, Mapping):
                result = self._record_to_dict(result)

            occurrences = result.get("links", [])

            saved.extend(
                self.save_links(
                    occurrences,
                    audit_id=audit_id,
                    source_page_id=str(page_id),
                )
            )

        return saved

    # --------------------------------------------------------
    # Build filters
    # --------------------------------------------------------

    def _build_filters(
        self,
        *,
        audit_id: str,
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
    ) -> tuple[list[str], list[Any]]:
        """Build safe, schema-aware SQL filters."""

        if not audit_id:
            raise ValueError("audit_id is required.")

        columns = self._table_columns()

        conditions = ["audit_id = ?"]
        parameters: list[Any] = [audit_id]

        if source_page_id is not None:
            column = self._resolve_column(
                ("source_page_id", "page_id")
            )

            if column is None:
                raise RuntimeError(
                    "Source page filtering is unavailable."
                )

            conditions.append(f"{column} = ?")
            parameters.append(source_page_id)

        if destination_page_id is not None:
            column = self._resolve_column(
                ("destination_page_id", "target_page_id")
            )

            if column is None:
                raise RuntimeError(
                    "The links table does not contain a "
                    "destination page relationship column."
                )

            conditions.append(f"{column} = ?")
            parameters.append(destination_page_id)

        filters = {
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
                    "the corresponding column is unavailable."
                )

            if isinstance(value, bool):
                value = int(value)

            conditions.append(f"{column} = ?")
            parameters.append(value)

        if search:
            search_columns = [
                column
                for column in self.SEARCH_COLUMNS
                if column in columns
            ]

            if not search_columns:
                raise RuntimeError(
                    "No searchable link columns exist."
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
    # List links
    # --------------------------------------------------------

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
        limit: int = 50,
        offset: int = 0,
    ) -> list[dict[str, Any]]:
        """Return filtered and paginated link occurrences."""

        limit, offset = self._validate_pagination(
            limit,
            offset,
        )

        conditions, parameters = self._build_filters(
            audit_id=audit_id,
            source_page_id=source_page_id,
            destination_page_id=destination_page_id,
            scope=scope,
            link_type=link_type,
            placement=placement,
            source=source,
            destination_status=destination_status,
            nofollow=nofollow,
            sponsored=sponsored,
            ugc=ugc,
            image_anchor=image_anchor,
            hidden=hidden,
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

        if sort_by != "link_id" and "link_id" in columns:
            order_clause += ", link_id ASC"

        parameters.extend([limit, offset])

        rows = self.store.fetchall(
            f"""
            SELECT *
            FROM links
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
    # Source-page links
    # --------------------------------------------------------

    def get_links_by_source_page(
        self,
        audit_id: str,
        source_page_id: str,
        *,
        limit: int = 100,
        offset: int = 0,
    ) -> list[dict[str, Any]]:
        """Retrieve all links originating from a page."""

        return self.list_links(
            audit_id,
            source_page_id=source_page_id,
            limit=limit,
            offset=offset,
        )

    # --------------------------------------------------------
    # Destination-page links
    # --------------------------------------------------------

    def get_links_by_destination_page(
        self,
        audit_id: str,
        destination_page_id: str,
        *,
        limit: int = 100,
        offset: int = 0,
    ) -> list[dict[str, Any]]:
        """Retrieve links targeting a known page record."""

        return self.list_links(
            audit_id,
            destination_page_id=destination_page_id,
            limit=limit,
            offset=offset,
        )

    # --------------------------------------------------------
    # Anchor-text retrieval
    # --------------------------------------------------------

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
        """
        Retrieve anchor-text observations.

        Returns individual occurrences rather than collapsing
        repeated anchor text into one result.
        """

        if destination_page_id is not None:
            return self.list_links(
                audit_id,
                destination_page_id=destination_page_id,
                source_page_id=source_page_id,
                limit=limit,
                offset=offset,
            )

        if destination_url is not None:
            columns = self._table_columns()

            url_column = self._resolve_column(
                (
                    "normalized_url",
                    "resolved_url",
                    "destination_url",
                )
            )

            if url_column is None:
                raise RuntimeError(
                    "No destination URL column is available."
                )

            conditions = [
                "audit_id = ?",
                f"{url_column} = ?",
            ]

            parameters: list[Any] = [
                audit_id,
                destination_url,
            ]

            if source_page_id is not None:
                source_column = self._resolve_column(
                    ("source_page_id", "page_id")
                )

                if source_column is None:
                    raise RuntimeError(
                        "Source page filtering is unavailable."
                    )

                conditions.append(
                    f"{source_column} = ?"
                )

                parameters.append(source_page_id)

            parameters.extend([
                min(limit, self.MAX_PAGE_SIZE),
                offset,
            ])

            rows = self.store.fetchall(
                f"""
                SELECT *
                FROM links
                WHERE {" AND ".join(conditions)}
                ORDER BY occurrence ASC
                LIMIT ?
                OFFSET ?
                """,
                tuple(parameters),
            )

            return [
                self._deserialize(row)
                for row in rows
            ]

        if source_page_id is not None:
            return self.get_links_by_source_page(
                audit_id,
                source_page_id,
                limit=limit,
                offset=offset,
            )

        raise ValueError(
            "Provide destination_url, destination_page_id "
            "or source_page_id."
        )

    # --------------------------------------------------------
    # Anchor-text summary
    # --------------------------------------------------------

    def get_anchor_text_summary(
        self,
        audit_id: str,
        *,
        destination_page_id: str | None = None,
        destination_url: str | None = None,
    ) -> list[dict[str, Any]]:
        """
        Group anchor text by value and count occurrences.

        Individual link records remain unchanged.
        """

        if destination_page_id is not None:
            links = self.get_links_by_destination_page(
                audit_id,
                destination_page_id,
                limit=self.MAX_PAGE_SIZE,
            )

        elif destination_url is not None:
            links = self.get_anchor_texts(
                audit_id,
                destination_url=destination_url,
                limit=self.MAX_PAGE_SIZE,
            )

        else:
            links = self.list_links(
                audit_id,
                limit=self.MAX_PAGE_SIZE,
            )

        summary: dict[str, dict[str, Any]] = {}

        for link in links:
            anchor = (
                link.get("anchor_text")
                or link.get("raw_anchor_text")
                or ""
            )

            key = str(anchor).strip()

            if key not in summary:
                summary[key] = {
                    "anchor_text": key,
                    "occurrences": 0,
                    "source_page_ids": set(),
                    "destinations": set(),
                }

            item = summary[key]

            item["occurrences"] += 1

            source_id = link.get("source_page_id")

            if source_id:
                item["source_page_ids"].add(
                    str(source_id)
                )

            destination = (
                link.get("normalized_url")
                or link.get("resolved_url")
            )

            if destination:
                item["destinations"].add(
                    str(destination)
                )

        results = []

        for item in summary.values():
            results.append({
                "anchor_text": item["anchor_text"],
                "occurrences": item["occurrences"],
                "source_page_count": len(
                    item["source_page_ids"]
                ),
                "destination_count": len(
                    item["destinations"]
                ),
                "source_page_ids": sorted(
                    item["source_page_ids"]
                ),
                "destinations": sorted(
                    item["destinations"]
                ),
            })

        return sorted(
            results,
            key=lambda item: (
                -item["occurrences"],
                item["anchor_text"].casefold(),
            ),
        )

    # --------------------------------------------------------
    # Update destination status
    # --------------------------------------------------------

    def update_destination_status(
        self,
        link_id: str,
        *,
        audit_id: str,
        status: str,
        destination_status: int | None = None,
        final_url: str | None = None,
        redirect_count: int | None = None,
    ) -> dict[str, Any]:
        """
        Update destination crawl information.

        This method records information supplied by the crawler.
        It does not perform an HTTP request.
        """

        existing = self.get_link(
            link_id,
            audit_id=audit_id,
        )

        if existing is None:
            raise LookupError(
                f"Link '{link_id}' does not exist."
            )

        columns = self._table_columns()

        updates: dict[str, Any] = {}

        status_column = self._resolve_column(
            (
                "destination_status_state",
                "destination_status_label",
            )
        )

        if status_column:
            updates[status_column] = status

        if "destination_status" in columns:
            updates["destination_status"] = destination_status

        final_column = self._resolve_column(
            (
                "destination_final_url",
                "final_destination_url",
            )
        )

        if final_column:
            updates[final_column] = final_url

        redirect_column = self._resolve_column(
            (
                "destination_redirect_count",
                "redirect_count",
            )
        )

        if redirect_column:
            updates[redirect_column] = redirect_count

        if "updated_at" in columns:
            updates["updated_at"] = self._utc_now()

        if not updates:
            raise RuntimeError(
                "The links table has no destination status "
                "columns available."
            )

        assignments = ", ".join(
            f"{column} = ?"
            for column in updates
        )

        parameters = list(updates.values())
        parameters.extend([link_id, audit_id])

        self.store.execute(
            f"""
            UPDATE links
            SET {assignments}
            WHERE link_id = ?
              AND audit_id = ?
            """,
            tuple(parameters),
        )

        updated = self.get_link(
            link_id,
            audit_id=audit_id,
        )

        if updated is None:
            raise RuntimeError(
                "Updated link could not be retrieved."
            )

        return updated

    # --------------------------------------------------------
    # Count links
    # --------------------------------------------------------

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
        """Count matching link occurrences."""

        conditions, parameters = self._build_filters(
            audit_id=audit_id,
            source_page_id=source_page_id,
            destination_page_id=destination_page_id,
            scope=scope,
            link_type=link_type,
            placement=placement,
            destination_status=destination_status,
            nofollow=nofollow,
            sponsored=sponsored,
            ugc=ugc,
            search=search,
        )

        row = self.store.fetchone(
            f"""
            SELECT COUNT(*) AS total
            FROM links
            WHERE {" AND ".join(conditions)}
            """,
            tuple(parameters),
        )

        return int(row["total"]) if row else 0

    # --------------------------------------------------------
    # Existence check
    # --------------------------------------------------------

    def link_exists(
        self,
        link_id: str,
        *,
        audit_id: str,
    ) -> bool:
        """Check whether a link occurrence exists."""

        row = self.store.fetchone(
            """
            SELECT 1
            FROM links
            WHERE link_id = ?
              AND audit_id = ?
            LIMIT 1
            """,
            (link_id, audit_id),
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
        """Validate and constrain pagination parameters."""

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
