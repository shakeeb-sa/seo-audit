
"""
SEO Auditor - Central Data Manager.

Responsibilities:
- Maintain structured in-memory datasets for the existing crawler.
- Generate stable internal record IDs.
- Prevent accidental duplicate entity insertion.
- Preserve legitimate repeated observations.
- Maintain relationships between datasets.
- Support concurrent crawler and extraction operations.
- Preserve raw, normalized and derived values separately.
- Provide export-ready records and consistent audit snapshots.
- Bind records and relationships to an audit when audit_id is supplied.

This class remains the compatibility and assembly layer for existing
crawler/reporting code. Persistent structured storage is handled by the
SQLite storage layer; this class does not open database connections.
"""

from __future__ import annotations

import copy
import hashlib
import json
import math
import threading

from collections import Counter
from collections.abc import Iterable, Mapping
from dataclasses import asdict, is_dataclass
from datetime import date, datetime, timezone
from decimal import Decimal
from enum import Enum
from pathlib import Path
from typing import Any


# ============================================================
# CONSTANTS
# ============================================================

DEFAULT_DATASETS = (
    "pages",
    "links",
    "resources",
    "page_resources",
    "images",
    "structured_data",
    "findings",
    "diagnostics",
)

DATASET_ID_FIELDS = {
    "pages": "page_id",
    "links": "link_id",
    "resources": "resource_id",
    "page_resources": "relationship_id",
    "images": "image_id",
    "structured_data": "structured_data_id",
    "findings": "finding_id",
    "diagnostics": "diagnostic_id",
}

DEFAULT_IDENTITY_FIELDS = {
    "pages": ("normalized_url",),
    "resources": ("normalized_url",),
}

RESERVED_RELATIONSHIP_DATASET = "relationships"

SUPPORTED_DUPLICATE_POLICIES = frozenset({
    "return",
    "raise",
    "replace",
})

ID_PREFIXES = {
    "pages": "page",
    "links": "link",
    "resources": "resource",
    "page_resources": "pr",
    "images": "image",
    "structured_data": "schema",
    "findings": "finding",
    "diagnostics": "diagnostic",
    "relationships": "rel",
}

HASH_LENGTH = 24

MAX_RECORD_ID_LENGTH = 256


# ============================================================
# EXCEPTIONS
# ============================================================


class DataManagerError(Exception):
    """Base exception for data-management failures."""


class DatasetNotFoundError(DataManagerError):
    """Raised when a requested dataset does not exist."""


class RecordNotFoundError(DataManagerError):
    """Raised when a requested record does not exist."""


class DuplicateRecordError(DataManagerError):
    """Raised when a duplicate record is rejected."""


class InvalidRecordError(DataManagerError):
    """Raised when a record is structurally invalid."""


class RelationshipError(DataManagerError):
    """Raised when a relationship cannot be created."""


# ============================================================
# SERIALIZATION AND HASHING
# ============================================================


def _canonical_value(value: Any) -> Any:
    """
    Convert supported Python objects into deterministic JSON values.

    Original stored records are not modified by this conversion.

    Supports:
    - Strings and primitive values.
    - Dictionaries and mappings.
    - Lists and tuples.
    - Sets.
    - Dataclasses.
    - Date and datetime objects.
    - Decimal values.
    - Paths.
    - Enums.
    - Bytes.
    """

    if value is None:
        return None

    if isinstance(value, Enum):
        return _canonical_value(value.value)

    if isinstance(value, str):
        return value

    if isinstance(value, bool):
        return value

    if isinstance(value, int):
        return value

    if isinstance(value, float):

        if math.isnan(value):
            return {"__type__": "float", "value": "NaN"}

        if math.isinf(value):
            return {
                "__type__": "float",
                "value": "Infinity" if value > 0 else "-Infinity",
            }

        return value

    if isinstance(value, Decimal):
        return {
            "__type__": "decimal",
            "value": str(value),
        }

    if isinstance(value, datetime):
        return {
            "__type__": "datetime",
            "value": value.isoformat(),
        }

    if isinstance(value, date):
        return {
            "__type__": "date",
            "value": value.isoformat(),
        }

    if isinstance(value, Path):
        return str(value)

    if isinstance(value, bytes):
        return {
            "__type__": "bytes",
            "sha256": hashlib.sha256(value).hexdigest(),
            "length": len(value),
        }

    if is_dataclass(value) and not isinstance(value, type):
        return _canonical_value(asdict(value))

    if isinstance(value, Mapping):
        return {
            str(key): _canonical_value(item)
            for key, item in sorted(
                value.items(),
                key=lambda pair: str(pair[0]),
            )
        }

    if isinstance(value, (list, tuple)):
        return [
            _canonical_value(item)
            for item in value
        ]

    if isinstance(value, (set, frozenset)):
        normalized = [
            _canonical_value(item)
            for item in value
        ]

        return sorted(
            normalized,
            key=lambda item: json.dumps(
                item,
                sort_keys=True,
                ensure_ascii=False,
                separators=(",", ":"),
            ),
        )

    if hasattr(value, "model_dump"):
        return _canonical_value(value.model_dump())

    if hasattr(value, "isoformat"):
        try:
            return value.isoformat()
        except Exception:
            pass

    raise InvalidRecordError(
        f"Unsupported value type for deterministic serialization: "
        f"{type(value).__name__}."
    )


def _canonical_json(value: Any) -> str:
    """Create deterministic JSON representation."""

    try:
        return json.dumps(
            _canonical_value(value),
            sort_keys=True,
            ensure_ascii=False,
            separators=(",", ":"),
            allow_nan=False,
        )

    except InvalidRecordError:
        raise

    except (TypeError, ValueError) as exc:
        raise InvalidRecordError(
            f"Unable to serialize record deterministically: {exc}"
        ) from exc


def _stable_hash(value: Any) -> str:
    """Generate a stable SHA-256-based identifier component."""

    serialized = _canonical_json(value)

    return hashlib.sha256(
        serialized.encode("utf-8")
    ).hexdigest()[:HASH_LENGTH]


def _validate_identifier(value: Any, field_name: str) -> str:
    """Validate an explicitly supplied record identifier."""

    if not isinstance(value, str):
        raise InvalidRecordError(
            f"{field_name} must be a string."
        )

    result = value.strip()

    if not result:
        raise InvalidRecordError(
            f"{field_name} cannot be empty."
        )

    if len(result) > MAX_RECORD_ID_LENGTH:
        raise InvalidRecordError(
            f"{field_name} exceeds {MAX_RECORD_ID_LENGTH} characters."
        )

    return result


# ============================================================
# DATA MANAGER
# ============================================================


class DataManager:
    """
    Central in-memory storage manager for the SEO Auditor.

    Each dataset is stored separately.

    Records are stored by stable internal identifier while
    preserving insertion order.

    Thread safety:
        Public read and write operations use a re-entrant lock.

    Duplicate handling:
        Explicit identity fields provide deterministic entity IDs.

        Without explicit identity fields, record content and its
        occurrence number within the dataset are used. Identical
        repeated observations therefore remain separate records.

    Example:

        manager = DataManager()

        page_id = manager.add_record(
            "pages",
            {
                "requested_url": "https://example.com",
                "normalized_url": "https://example.com/",
                "status_code": 200,
            },
        )

        pages = manager.get_dataset("pages")
    """

    def __init__(
        self,
        datasets: Iterable[str] | None = None,
        *,
        strict_relationships: bool = True,
        audit_id: str | None = None,
    ) -> None:

        self._lock = threading.RLock()

        self._strict_relationships = strict_relationships

        self._audit_id = (
            _validate_identifier(audit_id, "audit_id")
            if audit_id is not None
            else None
        )

        self._datasets: dict[
            str,
            dict[str, dict[str, Any]],
        ] = {}

        self._occurrences: Counter[str] = Counter()

        self._identity_indexes: dict[
            str,
            dict[str, str],
        ] = {}

        self._relationships: dict[
            str,
            dict[str, Any],
        ] = {}

        self._statistics: Counter[str] = Counter()

        self._created_at = datetime.now(
            timezone.utc
        ).isoformat()

        self._updated_at = self._created_at

        initial_datasets = (
            DEFAULT_DATASETS
            if datasets is None
            else datasets
        )

        for name in initial_datasets:
            self.register_dataset(name)

        # Relationships are maintained independently of ordinary
        # observation datasets.
        self.register_dataset(
            RESERVED_RELATIONSHIP_DATASET
        )

    # ========================================================
    # DATASET MANAGEMENT
    # ========================================================

    @staticmethod
    def _validate_dataset_name(name: Any) -> str:
        """Validate a dataset name."""

        if not isinstance(name, str):
            raise InvalidRecordError(
                "Dataset name must be a string."
            )

        result = name.strip()

        if not result:
            raise InvalidRecordError(
                "Dataset name cannot be empty."
            )

        if result.startswith("_"):
            raise InvalidRecordError(
                "Dataset names cannot start with an underscore."
            )

        return result

    def register_dataset(
        self,
        name: str,
    ) -> str:
        """
        Register a new dataset.

        Calling this method repeatedly for an existing dataset
        is safe and does not erase its records.
        """

        dataset = self._validate_dataset_name(name)

        with self._lock:

            if dataset not in self._datasets:
                self._datasets[dataset] = {}

                self._identity_indexes[dataset] = {}

                self._statistics[
                    f"datasets_registered"
                ] += 1

                self._touch()

        return dataset

    def dataset_exists(
        self,
        name: str,
    ) -> bool:
        """Check whether a dataset has been registered."""

        with self._lock:
            return name in self._datasets

    def list_datasets(self) -> list[str]:
        """Return registered dataset names."""

        with self._lock:
            return list(self._datasets.keys())

    def clear_dataset(
        self,
        name: str,
    ) -> int:
        """
        Clear all records from a dataset.

        Relationships are retained when clearing ordinary datasets.

        When explicitly clearing the reserved relationships dataset,
        both internal relationship stores are cleared together.
        """

        dataset = self._require_dataset(name)

        with self._lock:

            count = len(self._datasets[dataset])

            self._datasets[dataset].clear()

            self._identity_indexes[dataset].clear()

            self._occurrences[dataset] = 0

            # Keep both relationship stores synchronized.
            if dataset == RESERVED_RELATIONSHIP_DATASET:

                self._relationships.clear()

            self._statistics["records_cleared"] += count

            self._touch()

            return count

    def _require_dataset(self, name: str) -> str:
        """Validate dataset existence."""

        dataset = self._validate_dataset_name(name)

        if dataset not in self._datasets:
            raise DatasetNotFoundError(
                f"Dataset {dataset!r} has not been registered."
            )

        return dataset

    # ========================================================
    # RECORD IDENTIFICATION
    # ========================================================

    def _record_id_field(
        self,
        dataset: str,
    ) -> str:
        """Return the appropriate identifier field."""

        return DATASET_ID_FIELDS.get(
            dataset,
            "record_id",
        )

    def _identity_key(
        self,
        dataset: str,
        record: Mapping[str, Any],
        identity_fields: Iterable[str] | None,
    ) -> str | None:
        """Generate a deterministic identity key."""

        fields = identity_fields

        if fields is None:
            fields = DEFAULT_IDENTITY_FIELDS.get(dataset)

        if fields is None:
            return None

        fields = tuple(fields)

        if not fields:
            raise InvalidRecordError(
                "identity_fields cannot be empty."
            )

        missing = [
            field
            for field in fields
            if field not in record or record[field] is None
        ]

        if missing:
            raise InvalidRecordError(
                f"Cannot generate stable identity for {dataset!r}. "
                f"Missing identity fields: {', '.join(missing)}."
            )

        identity_data = {
            field: record[field]
            for field in fields
        }

        return _stable_hash(identity_data)

    def _generate_record_id(
        self,
        dataset: str,
        record: Mapping[str, Any],
        identity_fields: Iterable[str] | None,
    ) -> tuple[str, str | None]:
        """Generate an identifier and optional identity index key."""

        identity_key = self._identity_key(
            dataset,
            record,
            identity_fields,
        )

        prefix = ID_PREFIXES.get(
            dataset,
            dataset.replace("_", "-"),
        )

        if identity_key is not None:

            return (
                f"{prefix}_{identity_key}",
                identity_key,
            )

        # Preserve identical observations as separate records.
        # The occurrence number makes the identifier unique
        # within the dataset and repeatable for the same order.
        content_hash = _stable_hash(record)

        occurrence_key = f"{content_hash}:{self._occurrences[dataset]}"

        occurrence_hash = _stable_hash(occurrence_key)

        return (
            f"{prefix}_{occurrence_hash}",
            None,
        )

    # ========================================================
    # RECORD INSERTION
    # ========================================================

    def add_record(
        self,
        dataset: str,
        record: Mapping[str, Any],
        *,
        record_id: str | None = None,
        identity_fields: Iterable[str] | None = None,
        on_duplicate: str = "return",
    ) -> str:
        """
        Add one record to a dataset.

        Args:
            dataset:
                Registered dataset name.

            record:
                Record mapping.

            record_id:
                Optional explicitly supplied stable ID.

            identity_fields:
                Fields defining entity identity.

            on_duplicate:
                "return"  -> return existing record ID.
                "raise"   -> raise DuplicateRecordError.
                "replace" -> replace existing record data.

        Returns:
            Internal record ID.

        Notes:
            - Records are deep-copied on insertion.
            - Caller-owned objects are not modified.
            - Repeated observations are not automatically discarded.
        """

        dataset = self._require_dataset(dataset)

        if dataset == RESERVED_RELATIONSHIP_DATASET:
            raise InvalidRecordError(
                "Use add_relationship() to create relationship records."
            )

        if not isinstance(record, Mapping):
            raise InvalidRecordError(
                "Record must be a mapping."
            )

        if on_duplicate not in SUPPORTED_DUPLICATE_POLICIES:
            raise InvalidRecordError(
                f"Unsupported duplicate policy: {on_duplicate!r}."
            )

        prepared = copy.deepcopy(dict(record))

        if self._audit_id is not None:
            supplied_audit_id = prepared.get("audit_id")

            if (
                supplied_audit_id is not None
                and supplied_audit_id != self._audit_id
            ):
                raise InvalidRecordError(
                    "Record audit_id does not match this DataManager."
                )

            prepared["audit_id"] = self._audit_id

        id_field = self._record_id_field(dataset)

        supplied_record_id = record_id or prepared.get(id_field)

        with self._lock:

            identity_key = self._identity_key(
                dataset,
                prepared,
                identity_fields,
            )

            if supplied_record_id is not None:

                generated_id = _validate_identifier(
                    supplied_record_id,
                    id_field,
                )

            else:

                generated_id, identity_key = (
                    self._generate_record_id(
                        dataset,
                        prepared,
                        identity_fields,
                    )
                )

            existing = self._datasets[dataset].get(
                generated_id
            )

            if existing is not None:

                if on_duplicate == "raise":
                    raise DuplicateRecordError(
                        f"Record {generated_id!r} already exists "
                        f"in dataset {dataset!r}."
                    )

                if on_duplicate == "return":
                    self._statistics["duplicate_records"] += 1

                    return generated_id

                if on_duplicate == "replace":

                    prepared[id_field] = generated_id

                    self._datasets[dataset][generated_id] = prepared

                    if identity_key is not None:
                        self._identity_indexes[dataset][
                            identity_key
                        ] = generated_id

                    self._statistics["records_replaced"] += 1

                    self._touch()

                    return generated_id

            # Avoid overwriting an existing ID supplied in another
            # record field or from an inconsistent identity.
            if generated_id in self._datasets[dataset]:
                raise DuplicateRecordError(
                    f"Record ID collision in dataset {dataset!r}: "
                    f"{generated_id!r}."
                )

            prepared[id_field] = generated_id

            self._datasets[dataset][generated_id] = prepared

            if identity_key is not None:
                self._identity_indexes[dataset][
                    identity_key
                ] = generated_id

            self._occurrences[dataset] += 1

            self._statistics["records_added"] += 1

            self._touch()

            return generated_id

    def add_records(
        self,
        dataset: str,
        records: Iterable[Mapping[str, Any]],
        *,
        identity_fields: Iterable[str] | None = None,
        on_duplicate: str = "return",
    ) -> list[str]:
        """Add multiple records and return their IDs."""

        if isinstance(records, (str, bytes, Mapping)):
            raise InvalidRecordError(
                "records must be an iterable of record mappings."
            )

        identifiers = []

        for record in records:

            identifiers.append(
                self.add_record(
                    dataset,
                    record,
                    identity_fields=identity_fields,
                    on_duplicate=on_duplicate,
                )
            )

        return identifiers

    # ========================================================
    # RECORD RETRIEVAL
    # ========================================================

    def get_record(
        self,
        dataset: str,
        record_id: str,
    ) -> dict[str, Any] | None:
        """Retrieve a record by ID."""

        dataset = self._require_dataset(dataset)

        with self._lock:

            record = self._datasets[dataset].get(record_id)

            if record is None:
                return None

            return copy.deepcopy(record)

    def require_record(
        self,
        dataset: str,
        record_id: str,
    ) -> dict[str, Any]:
        """Retrieve a record or raise RecordNotFoundError."""

        record = self.get_record(
            dataset,
            record_id,
        )

        if record is None:
            raise RecordNotFoundError(
                f"Record {record_id!r} does not exist "
                f"in dataset {dataset!r}."
            )

        return record

    def get_dataset(
        self,
        dataset: str,
    ) -> list[dict[str, Any]]:
        """
        Retrieve all records in insertion order.

        Returns deep copies to protect internal state.
        """

        dataset = self._require_dataset(dataset)

        with self._lock:

            return copy.deepcopy(
                list(self._datasets[dataset].values())
            )

    def find_records(
        self,
        dataset: str,
        **criteria: Any,
    ) -> list[dict[str, Any]]:
        """
        Find records matching exact field values.

        Example:

            manager.find_records(
                "pages",
                status_code=404,
            )
        """

        records = self.get_dataset(dataset)

        return [
            record
            for record in records
            if all(
                record.get(field) == expected
                for field, expected in criteria.items()
            )
        ]

    def count_records(
        self,
        dataset: str,
    ) -> int:
        """Return the number of records in a dataset."""

        dataset = self._require_dataset(dataset)

        with self._lock:
            return len(self._datasets[dataset])

    # ========================================================
    # RECORD UPDATES
    # ========================================================

    def update_record(
        self,
        dataset: str,
        record_id: str,
        updates: Mapping[str, Any],
    ) -> dict[str, Any]:
        """
        Update an existing record.

        The internal record ID cannot be changed.

        Reserved relationship records must be managed through
        relationship-specific operations to prevent inconsistent
        copies between internal relationship stores.
        """

        dataset = self._require_dataset(dataset)

        if dataset == RESERVED_RELATIONSHIP_DATASET:
            raise InvalidRecordError(
                "Relationship records cannot be modified through "
                "update_record(). Use relationship-specific "
                "operations instead."
            )

        if not isinstance(updates, Mapping):
            raise InvalidRecordError(
                "updates must be a mapping."
            )

        id_field = self._record_id_field(dataset)

        with self._lock:

            existing = self._datasets[dataset].get(record_id)

            if existing is None:
                raise RecordNotFoundError(
                    f"Record {record_id!r} not found in {dataset!r}."
                )

            if id_field in updates and updates[id_field] != record_id:
                raise InvalidRecordError(
                    "Record identifiers cannot be changed."
                )

            if self._audit_id is not None:
                supplied_audit_id = updates.get(
                    "audit_id",
                    self._audit_id,
                )

                if supplied_audit_id != self._audit_id:
                    raise InvalidRecordError(
                        "Record audit_id cannot be changed."
                    )

            identity_fields = DEFAULT_IDENTITY_FIELDS.get(dataset, ())

            if any(field in updates for field in identity_fields):
                raise InvalidRecordError(
                    "Identity fields cannot be changed through "
                    "update_record(). Use a deliberate replacement "
                    "or create a new record."
                )

            updated = copy.deepcopy(existing)

            updated.update(
                copy.deepcopy(dict(updates))
            )

            updated[id_field] = record_id

            if self._audit_id is not None:
                updated["audit_id"] = self._audit_id

            self._datasets[dataset][record_id] = updated

            self._statistics["records_updated"] += 1

            self._touch()

            return copy.deepcopy(updated)

    # ========================================================
    # RECORD REMOVAL
    # ========================================================

    def remove_record(
        self,
        dataset: str,
        record_id: str,
        *,
        remove_relationships: bool = False,
    ) -> bool:
        """
        Remove a record.

        Relationships are retained by default when removing
        ordinary records.

        Removing a reserved relationship record removes it from
        both internal relationship stores.
        """

        dataset = self._require_dataset(dataset)

        with self._lock:

            if record_id not in self._datasets[dataset]:
                return False

            # Relationship records have two internal representations.
            # Remove both to prevent inconsistent relationship data.
            if dataset == RESERVED_RELATIONSHIP_DATASET:

                self._datasets[dataset].pop(record_id)

                self._relationships.pop(
                    record_id,
                    None,
                )

                self._statistics["records_removed"] += 1

                self._touch()

                return True

            if remove_relationships:

                linked = [
                    relationship_id
                    for relationship_id, relationship
                    in self._relationships.items()
                    if (
                        relationship["source_dataset"] == dataset
                        and relationship["source_id"] == record_id
                    )
                    or (
                        relationship["target_dataset"] == dataset
                        and relationship["target_id"] == record_id
                    )
                ]

                for relationship_id in linked:

                    self._relationships.pop(
                        relationship_id,
                        None,
                    )

                    self._datasets[
                        RESERVED_RELATIONSHIP_DATASET
                    ].pop(
                        relationship_id,
                        None,
                    )

            self._datasets[dataset].pop(record_id)

            self._rebuild_identity_index(dataset)

            self._statistics["records_removed"] += 1

            self._touch()

            return True

    def _rebuild_identity_index(
        self,
        dataset: str,
    ) -> None:
        """Rebuild explicit identity indexes after removal."""

        self._identity_indexes[dataset].clear()

        identity_fields = DEFAULT_IDENTITY_FIELDS.get(dataset)

        if identity_fields is None:
            return

        for record_id, record in self._datasets[dataset].items():

            try:
                key = self._identity_key(
                    dataset,
                    record,
                    identity_fields,
                )

            except InvalidRecordError:
                continue

            if key is not None:
                self._identity_indexes[dataset][key] = record_id

    # ========================================================
    # RELATIONSHIP MANAGEMENT
    # ========================================================

    def add_relationship(
        self,
        source_dataset: str,
        source_id: str,
        relationship: str,
        target_dataset: str,
        target_id: str,
        *,
        metadata: Mapping[str, Any] | None = None,
        relationship_id: str | None = None,
    ) -> str:
        """
        Create a relationship between two existing records.

        Examples:
            Page -> Resource
            Page -> Link
            Page -> Finding
            Page -> StructuredData

        Relationships are stored independently from source records.

        Duplicate relationships are idempotent.
        """

        source_dataset = self._require_dataset(source_dataset)

        target_dataset = self._require_dataset(target_dataset)

        if source_dataset == RESERVED_RELATIONSHIP_DATASET:
            raise RelationshipError(
                "Relationships cannot originate from the "
                "relationships dataset."
            )

        if target_dataset == RESERVED_RELATIONSHIP_DATASET:
            raise RelationshipError(
                "Relationships cannot target the relationships dataset."
            )

        source_id = _validate_identifier(
            source_id,
            "source_id",
        )

        target_id = _validate_identifier(
            target_id,
            "target_id",
        )

        relationship = str(relationship).strip()

        if not relationship:
            raise RelationshipError(
                "Relationship type cannot be empty."
            )

        relationship_metadata = copy.deepcopy(
            dict(metadata or {})
        )

        identity = {
            "source_dataset": source_dataset,
            "source_id": source_id,
            "relationship": relationship,
            "target_dataset": target_dataset,
            "target_id": target_id,
            "metadata": relationship_metadata,
        }

        if self._audit_id is not None:
            identity["audit_id"] = self._audit_id

        generated_id = (
            _validate_identifier(
                relationship_id,
                "relationship_id",
            )
            if relationship_id is not None
            else f"rel_{_stable_hash(identity)}"
        )

        with self._lock:

            if self._strict_relationships:

                if source_id not in self._datasets[source_dataset]:
                    raise RelationshipError(
                        f"Source record {source_id!r} does not exist "
                        f"in {source_dataset!r}."
                    )

                if target_id not in self._datasets[target_dataset]:
                    raise RelationshipError(
                        f"Target record {target_id!r} does not exist "
                        f"in {target_dataset!r}."
                    )

            existing = self._relationships.get(generated_id)

            if existing is not None:
                return generated_id

            record = {
                "relationship_id": generated_id,
                "audit_id": self._audit_id,
                "source_dataset": source_dataset,
                "source_id": source_id,
                "relationship": relationship,
                "target_dataset": target_dataset,
                "target_id": target_id,
                "metadata": relationship_metadata,
            }

            if self._audit_id is None:
                record.pop("audit_id")

            self._relationships[generated_id] = record

            self._datasets[
                RESERVED_RELATIONSHIP_DATASET
            ][generated_id] = copy.deepcopy(record)

            self._statistics["relationships_added"] += 1

            self._touch()

            return generated_id

    def get_relationships(
        self,
        *,
        source_dataset: str | None = None,
        source_id: str | None = None,
        relationship: str | None = None,
        target_dataset: str | None = None,
        target_id: str | None = None,
    ) -> list[dict[str, Any]]:
        """
        Retrieve relationships using optional filters.
        """

        with self._lock:

            records = list(
                self._relationships.values()
            )

            filters = {
                "source_dataset": source_dataset,
                "source_id": source_id,
                "relationship": relationship,
                "target_dataset": target_dataset,
                "target_id": target_id,
            }

            return copy.deepcopy([
                record
                for record in records
                if all(
                    expected is None
                    or record.get(field) == expected
                    for field, expected in filters.items()
                )
            ])

    # ========================================================
    # EXPORT-READY DATA
    # ========================================================

    def export_records(
        self,
        dataset: str,
    ) -> list[dict[str, Any]]:
        """
        Return export-ready copies of dataset records.

        This does not write files or modify stored observations.
        Excel serialization is handled by F048.
        """

        return self.get_dataset(dataset)

    def export_all(
        self,
    ) -> dict[str, list[dict[str, Any]]]:
        """Return all registered datasets as export-ready records."""

        with self._lock:

            return {
                name: copy.deepcopy(
                    list(records.values())
                )
                for name, records in self._datasets.items()
            }

    def snapshot(
        self,
    ) -> dict[str, Any]:
        """
        Capture a consistent in-memory snapshot.

        Useful for reporting and diagnostics.
        """

        with self._lock:

            snapshot = {
                "created_at": self._created_at,
                "updated_at": self._updated_at,
                "datasets": self.export_all(),
                "statistics": dict(self._statistics),
                "dataset_counts": {
                    name: len(records)
                    for name, records in self._datasets.items()
                },
            }

            if self._audit_id is not None:
                snapshot["audit_id"] = self._audit_id

            return snapshot

    # ========================================================
    # DATASET STATISTICS
    # ========================================================

    def dataset_summary(
        self,
    ) -> dict[str, dict[str, int]]:
        """Return record counts for every dataset."""

        with self._lock:

            return {
                name: {
                    "record_count": len(records),
                }
                for name, records in self._datasets.items()
            }

    def get_statistics(
        self,
    ) -> dict[str, Any]:
        """
        Return operational statistics.

        Counts are cumulative for the lifetime of this manager,
        except current dataset counts.
        """

        with self._lock:

            return {
                "created_at": self._created_at,
                "updated_at": self._updated_at,
                "dataset_count": len(self._datasets),
                "total_records": sum(
                    len(records)
                    for records in self._datasets.values()
                ),
                "relationship_count": len(self._relationships),
                "dataset_counts": {
                    name: len(records)
                    for name, records in self._datasets.items()
                },
                "operations": dict(self._statistics),
            }

    # ========================================================
    # LIFECYCLE
    # ========================================================

    def clear_all(
        self,
        *,
        reset_statistics: bool = False,
    ) -> None:
        """
        Clear all datasets and relationships.

        Dataset registrations are retained.
        """

        with self._lock:

            for dataset in self._datasets:
                self._datasets[dataset].clear()
                self._identity_indexes[dataset].clear()

            self._relationships.clear()

            self._occurrences.clear()

            if reset_statistics:
                self._statistics.clear()

            self._touch()

    def _touch(self) -> None:
        """Update the manager's last-modified timestamp."""

        self._updated_at = datetime.now(
            timezone.utc
        ).isoformat()


# ============================================================
# CONVENIENCE FACTORY
# ============================================================


def create_data_manager(
    *,
    strict_relationships: bool = True,
    audit_id: str | None = None,
) -> DataManager:
    """
    Create a standard SEO Auditor data manager.

    The default datasets are registered automatically.
    An optional audit ID scopes all records to one audit.
    """

    return DataManager(
        strict_relationships=strict_relationships,
        audit_id=audit_id,
    )


# ============================================================
# PUBLIC EXPORTS
# ============================================================


__all__ = [
    "DEFAULT_DATASETS",
    "DataManager",
    "DataManagerError",
    "DatasetNotFoundError",
    "RecordNotFoundError",
    "DuplicateRecordError",
    "InvalidRecordError",
    "RelationshipError",
    "create_data_manager",
]
