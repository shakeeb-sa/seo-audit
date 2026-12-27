
"""
SEO Auditor - Audit Archive Manager.

Responsibilities:
- Create one dedicated folder per audit.
- Create and maintain audit manifests.
- Open existing audits.
- List saved audits.
- Update audit metadata and lifecycle status.
- Manage raw HTML, rendered HTML, screenshots,
  extracted-content and export directories.
- Safely resolve evidence file paths.
- Write JSON evidence snapshots.
- Create portable ZIP archives of completed audits.
- Preserve SQLite data using the SQLite backup API.

SQLite remains the authoritative structured data store.
The manifest and external evidence files are supporting
metadata and evidence, not competing databases.
"""

from __future__ import annotations

import json
import os
import re
import tempfile
import threading
import zipfile

from dataclasses import dataclass
from datetime import datetime, timezone
from enum import Enum
from pathlib import Path, PurePosixPath
from typing import Any, Mapping
from urllib.parse import urlsplit
from uuid import uuid4

from storage.sqlite_store import SQLiteStore


# ============================================================
# EXCEPTIONS
# ============================================================


class AuditArchiveError(Exception):
    """Base exception for audit archive failures."""


class AuditNotFoundError(AuditArchiveError):
    """Raised when an audit cannot be located."""


class AuditAlreadyExistsError(AuditArchiveError):
    """Raised when an audit directory already exists."""


class InvalidAuditError(AuditArchiveError):
    """Raised when audit metadata or identifiers are invalid."""


class InvalidArchivePathError(AuditArchiveError):
    """Raised when an evidence path escapes its audit directory."""


# ============================================================
# CONSTANTS
# ============================================================


MANIFEST_FILENAME = "manifest.json"

DATABASE_FILENAME = "audit.db"

ARCHIVE_FILENAME = "complete_audit.zip"

MANIFEST_VERSION = 1

AUDIT_DIRECTORIES = (
    "snapshots/raw_html",
    "snapshots/rendered_html",
    "screenshots",
    "extracted_content",
    "exports",
)

RESERVED_MANIFEST_FIELDS = frozenset({
    "audit_id",
    "target",
    "normalized_site",
    "created_at",
    "manifest_version",
    "database",
    "directories",
})


# ============================================================
# SERIALIZATION HELPERS
# ============================================================


def utc_now() -> str:
    """Return the current UTC timestamp in ISO 8601 format."""

    return datetime.now(
        timezone.utc
    ).isoformat()


def json_safe(value: Any) -> Any:
    """
    Convert supported Python values into JSON-compatible values.

    Supports:
    - Datetimes and dates.
    - Enums.
    - UUIDs.
    - Paths.
    - Pydantic models.
    - Dataclasses.
    - Dictionaries and mappings.
    - Lists, tuples and sets.
    - Primitive values.
    """

    if value is None:
        return None

    if isinstance(value, Enum):
        return json_safe(value.value)

    if isinstance(value, (str, int, float, bool)):
        return value

    if isinstance(value, datetime):
        return value.isoformat()

    if isinstance(value, Path):
        return value.as_posix()

    if hasattr(value, "model_dump"):
        return json_safe(
            value.model_dump(mode="json")
        )

    if hasattr(value, "to_dict"):
        return json_safe(value.to_dict())

    if hasattr(value, "isoformat"):
        try:
            return value.isoformat()
        except (TypeError, ValueError):
            pass

    if isinstance(value, Mapping):
        return {
            str(key): json_safe(item)
            for key, item in value.items()
        }

    if isinstance(value, (list, tuple, set, frozenset)):
        return [
            json_safe(item)
            for item in value
        ]

    if hasattr(value, "__dataclass_fields__"):
        from dataclasses import asdict

        return json_safe(asdict(value))

    raise InvalidAuditError(
        "Unsupported manifest value type: "
        f"{type(value).__name__}"
    )


def atomic_write_json(
    destination: Path,
    data: Mapping[str, Any],
) -> None:
    """
    Write JSON atomically.

    A temporary file is written in the same directory and
    then replaced into the destination.
    """

    destination.parent.mkdir(
        parents=True,
        exist_ok=True,
    )

    temporary_path = None

    try:

        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            newline="\n",
            dir=destination.parent,
            prefix=".manifest_",
            suffix=".tmp",
            delete=False,
        ) as handle:

            temporary_path = Path(handle.name)

            json.dump(
                json_safe(data),
                handle,
                ensure_ascii=False,
                indent=2,
                sort_keys=True,
            )

            handle.write("\n")

            handle.flush()

            os.fsync(handle.fileno())

        os.replace(
            temporary_path,
            destination,
        )

    except (OSError, TypeError, ValueError) as exc:

        if temporary_path is not None:
            temporary_path.unlink(missing_ok=True)

        raise AuditArchiveError(
            f"Unable to write manifest: {exc}"
        ) from exc


# ============================================================
# AUDIT ENTRY
# ============================================================


@dataclass(slots=True)
class AuditArchiveEntry:
    """
    Represents one saved audit archive directory.

    The manifest is loaded into memory.
    Changes must be persisted through AuditArchive methods.
    """

    audit_id: str

    target: str

    path: Path

    manifest: dict[str, Any]

    @property
    def database_path(self) -> Path:
        """Return the audit's SQLite database path."""

        return self.path / DATABASE_FILENAME

    @property
    def manifest_path(self) -> Path:
        """Return the audit manifest path."""

        return self.path / MANIFEST_FILENAME

    @property
    def exports_path(self) -> Path:
        """Return the exports directory."""

        return self.path / "exports"

    @property
    def is_archived(self) -> bool:
        """Return whether the audit has been archived."""

        return bool(
            self.manifest.get("archived", False)
        )

    @property
    def status(self) -> str:
        """Return the current audit status."""

        return str(
            self.manifest.get("status", "unknown")
        )


# ============================================================
# AUDIT ARCHIVE MANAGER
# ============================================================


class AuditArchive:
    """
    Manages the lifecycle of per-audit folders.

    Suggested usage:

        archive = AuditArchive("audits")

        entry = archive.create_audit(
            "https://example.com"
        )

        print(entry.audit_id)
        print(entry.database_path)

        existing = archive.open_audit(
            entry.audit_id
        )

        audits = archive.list_audits()

    Each audit receives its own:
        - audit.db
        - manifest.json
        - evidence directories
        - exports directory
    """

    def __init__(
        self,
        root_dir: str | Path = "audits",
        *,
        migrations_dir: str | Path | None = None,
        app_version: str = "1.0.0",
        schema_version: int = 0,
        sqlite_timeout: float = 30.0,
    ) -> None:

        self.root_dir = Path(root_dir).expanduser().resolve()

        self.migrations_dir = (
            Path(migrations_dir).expanduser().resolve()
            if migrations_dir is not None
            else Path(__file__).parent / "migrations"
        )

        self.app_version = app_version

        self.schema_version = schema_version

        self.sqlite_timeout = sqlite_timeout

        if sqlite_timeout <= 0:
            raise ValueError(
                "SQLite timeout must be greater than zero."
            )

        if schema_version < 0:
            raise ValueError(
                "Schema version cannot be negative."
            )

        self._lock = threading.RLock()

        self.root_dir.mkdir(
            parents=True,
            exist_ok=True,
        )

    # ========================================================
    # TARGET AND IDENTIFIER VALIDATION
    # ========================================================

    @staticmethod
    def _normalize_target(
        target: str,
    ) -> tuple[str, str]:
        """
        Validate a target URL and return:

            (original_target, normalized_site)

        The normalized site is used for directory organisation.
        """

        if not isinstance(target, str):
            raise InvalidAuditError(
                "Audit target must be a string."
            )

        original = target.strip()

        if not original:
            raise InvalidAuditError(
                "Audit target cannot be empty."
            )

        parsed = urlsplit(
            original if "://" in original else f"https://{original}"
        )

        if parsed.scheme.lower() not in {"http", "https"}:
            raise InvalidAuditError(
                "Audit target must use HTTP or HTTPS."
            )

        if not parsed.hostname:
            raise InvalidAuditError(
                "Audit target must contain a valid hostname."
            )

        if parsed.username or parsed.password:
            raise InvalidAuditError(
                "Audit target cannot contain embedded credentials."
            )

        try:
            hostname = parsed.hostname.encode(
                "idna"
            ).decode("ascii").lower()

        except UnicodeError as exc:
            raise InvalidAuditError(
                "Audit target contains an invalid hostname."
            ) from exc

        if not hostname:
            raise InvalidAuditError(
                "Audit target hostname cannot be empty."
            )

        if len(hostname) > 253:
            raise InvalidAuditError(
                "Audit target hostname is too long."
            )

        normalized_site = re.sub(
            r"[^a-z0-9._-]+",
            "_",
            hostname,
        ).strip("._-")

        if not normalized_site:
            raise InvalidAuditError(
                "Unable to create an audit directory name."
            )

        return original, normalized_site

    @staticmethod
    def _validate_audit_id(
        audit_id: str,
    ) -> str:
        """Validate an audit identifier."""

        if not isinstance(audit_id, str):
            raise InvalidAuditError(
                "Audit ID must be a string."
            )

        result = audit_id.strip()

        if not result or len(result) > 128:
            raise InvalidAuditError(
                "Audit ID must contain between 1 and 128 characters."
            )

        if not re.fullmatch(
            r"[A-Za-z0-9._-]+",
            result,
        ):
            raise InvalidAuditError(
                "Audit ID contains unsupported characters."
            )

        return result

    # ========================================================
    # DIRECTORY CREATION
    # ========================================================

    @staticmethod
    def _create_audit_directories(
        audit_path: Path,
    ) -> None:
        """Create the standard audit directory structure."""

        for relative_directory in AUDIT_DIRECTORIES:

            (audit_path / relative_directory).mkdir(
                parents=True,
                exist_ok=True,
            )

    # ========================================================
    # MANIFEST CREATION
    # ========================================================

    def _initial_manifest(
        self,
        *,
        audit_id: str,
        target: str,
        normalized_site: str,
        audit_config: Mapping[str, Any] | None,
        metadata: Mapping[str, Any] | None,
    ) -> dict[str, Any]:
        """Build the initial audit manifest."""

        created_at = utc_now()

        return {
            "manifest_version": MANIFEST_VERSION,
            "audit_id": audit_id,
            "target": target,
            "normalized_site": normalized_site,
            "created_at": created_at,
            "updated_at": created_at,
            "started_at": None,
            "completed_at": None,
            "archived": False,
            "archived_at": None,
            "archive_file": None,
            "status": "created",
            "app_version": self.app_version,
            "schema_version": self.schema_version,
            "database": DATABASE_FILENAME,
            "directories": list(AUDIT_DIRECTORIES),
            "audit_config": json_safe(
                audit_config or {}
            ),
            "metadata": json_safe(
                metadata or {}
            ),
            "coverage": {},
            "evidence": {},
        }

    # ========================================================
    # CREATE AUDIT
    # ========================================================

    def create_audit(
        self,
        target: str,
        *,
        audit_id: str | None = None,
        audit_config: Mapping[str, Any] | None = None,
        metadata: Mapping[str, Any] | None = None,
    ) -> AuditArchiveEntry:
        """
        Create a new audit directory and SQLite database.

        The database is created through SQLiteStore.
        Versioned migrations are applied separately after
        the initial schema migration file exists.
        """

        original_target, normalized_site = (
            self._normalize_target(target)
        )

        identifier = self._validate_audit_id(
            audit_id or str(uuid4())
        )

        timestamp = datetime.now(
            timezone.utc
        ).strftime("%Y%m%dT%H%M%SZ")

        site_directory = (
            self.root_dir / normalized_site
        )

        audit_path = (
            site_directory / f"{timestamp}_{identifier}"
        )

        with self._lock:

            if audit_path.exists():
                raise AuditAlreadyExistsError(
                    f"Audit directory already exists: {audit_path}"
                )

            site_directory.mkdir(
                parents=True,
                exist_ok=True,
            )

            try:

                audit_path.mkdir(
                    parents=False,
                    exist_ok=False,
                )

                self._create_audit_directories(
                    audit_path
                )

                manifest = self._initial_manifest(
                    audit_id=identifier,
                    target=original_target,
                    normalized_site=normalized_site,
                    audit_config=audit_config,
                    metadata=metadata,
                )

                atomic_write_json(
                    audit_path / MANIFEST_FILENAME,
                    manifest,
                )

                # Create the per-audit SQLite database.
                store = SQLiteStore(
                    audit_path / DATABASE_FILENAME,
                    migrations_dir=self.migrations_dir,
                    timeout=self.sqlite_timeout,
                )

                store.close()

                return AuditArchiveEntry(
                    audit_id=identifier,
                    target=original_target,
                    path=audit_path,
                    manifest=manifest,
                )

            except Exception:

                # Do not leave an incomplete audit directory
                # that could be mistaken for a valid archive.
                import shutil

                shutil.rmtree(
                    audit_path,
                    ignore_errors=True,
                )

                raise

    # ========================================================
    # FIND AUDIT DIRECTORY
    # ========================================================

    def _find_audit_path(
        self,
        audit_id: str,
    ) -> Path:
        """Find an audit by its manifest identifier."""

        identifier = self._validate_audit_id(
            audit_id
        )

        if not self.root_dir.exists():
            raise AuditNotFoundError(
                f"Audit archive root does not exist: {self.root_dir}"
            )

        for manifest_path in self.root_dir.rglob(
            MANIFEST_FILENAME
        ):

            try:

                manifest = json.loads(
                    manifest_path.read_text(
                        encoding="utf-8"
                    )
                )

            except (OSError, json.JSONDecodeError):
                continue

            if manifest.get("audit_id") == identifier:

                return manifest_path.parent

        raise AuditNotFoundError(
            f"Audit {identifier!r} was not found."
        )

    # ========================================================
    # OPEN AUDIT
    # ========================================================

    def open_audit(
        self,
        audit_id: str,
    ) -> AuditArchiveEntry:
        """
        Open an existing audit.

        Does not create a new audit or overwrite its manifest.
        """

        with self._lock:

            audit_path = self._find_audit_path(
                audit_id
            )

            manifest_path = (
                audit_path / MANIFEST_FILENAME
            )

            try:

                manifest = json.loads(
                    manifest_path.read_text(
                        encoding="utf-8"
                    )
                )

            except (OSError, json.JSONDecodeError) as exc:

                raise AuditArchiveError(
                    f"Unable to read audit manifest: {exc}"
                ) from exc

            identifier = self._validate_audit_id(
                manifest.get("audit_id")
            )

            database_path = (
                audit_path / DATABASE_FILENAME
            )

            if not database_path.is_file():
                raise AuditArchiveError(
                    f"Audit database is missing: {database_path}"
                )

            return AuditArchiveEntry(
                audit_id=identifier,
                target=str(manifest.get("target", "")),
                path=audit_path,
                manifest=manifest,
            )

    # ========================================================
    # OPEN SQLITE STORE
    # ========================================================

    def open_store(
        self,
        audit_id: str,
        *,
        readonly: bool = False,
    ) -> SQLiteStore:
        """Open the SQLite database belonging to an audit."""

        entry = self.open_audit(
            audit_id
        )

        return SQLiteStore(
            entry.database_path,
            migrations_dir=self.migrations_dir,
            timeout=self.sqlite_timeout,
            readonly=readonly,
        )

    # ========================================================
    # LIST AUDITS
    # ========================================================

    def list_audits(
        self,
        *,
        include_archived: bool = True,
        normalized_site: str | None = None,
    ) -> list[AuditArchiveEntry]:
        """
        List saved audits.

        Results are sorted newest first.
        """

        entries: list[AuditArchiveEntry] = []

        if not self.root_dir.exists():
            return entries

        with self._lock:

            for manifest_path in self.root_dir.rglob(
                MANIFEST_FILENAME
            ):

                try:

                    manifest = json.loads(
                        manifest_path.read_text(
                            encoding="utf-8"
                        )
                    )

                    identifier = self._validate_audit_id(
                        manifest.get("audit_id")
                    )

                    target = str(
                        manifest.get("target", "")
                    )

                    archived = bool(
                        manifest.get("archived", False)
                    )

                    site = str(
                        manifest.get("normalized_site", "")
                    )

                    if not include_archived and archived:
                        continue

                    if (
                        normalized_site is not None
                        and site != normalized_site
                    ):
                        continue

                    database_path = (
                        manifest_path.parent / DATABASE_FILENAME
                    )

                    if not database_path.is_file():
                        continue

                    entries.append(
                        AuditArchiveEntry(
                            audit_id=identifier,
                            target=target,
                            path=manifest_path.parent,
                            manifest=manifest,
                        )
                    )

                except (
                    OSError,
                    ValueError,
                    InvalidAuditError,
                    json.JSONDecodeError,
                ):
                    continue

        entries.sort(
            key=lambda entry: str(
                entry.manifest.get("created_at", "")
            ),
            reverse=True,
        )

        return entries

    # ========================================================
    # UPDATE MANIFEST
    # ========================================================

    def update_manifest(
        self,
        audit_id: str,
        updates: Mapping[str, Any],
    ) -> AuditArchiveEntry:
        """
        Update mutable audit manifest fields.

        Identity and directory fields cannot be overwritten.
        """

        if not isinstance(updates, Mapping):
            raise InvalidAuditError(
                "Manifest updates must be a mapping."
            )

        forbidden = (
            RESERVED_MANIFEST_FIELDS.intersection(
                updates.keys()
            )
        )

        if forbidden:
            raise InvalidAuditError(
                "Cannot modify reserved manifest fields: "
                + ", ".join(sorted(forbidden))
            )

        with self._lock:

            entry = self.open_audit(
                audit_id
            )

            manifest = dict(
                entry.manifest
            )

            manifest.update(
                json_safe(updates)
            )

            manifest["updated_at"] = utc_now()

            atomic_write_json(
                entry.manifest_path,
                manifest,
            )

            return AuditArchiveEntry(
                audit_id=entry.audit_id,
                target=entry.target,
                path=entry.path,
                manifest=manifest,
            )

    # ========================================================
    # EVIDENCE PATH MANAGEMENT
    # ========================================================

    def evidence_path(
        self,
        audit_id: str,
        relative_path: str | Path,
    ) -> Path:
        """
        Resolve an evidence path inside an audit directory.

        Absolute paths, parent traversal and paths outside
        the audit directory are rejected.
        """

        entry = self.open_audit(
            audit_id
        )

        relative = PurePosixPath(
            str(relative_path).replace("\\", "/")
        )

        if relative.is_absolute():
            raise InvalidArchivePathError(
                "Evidence paths must be relative."
            )

        if any(
            part in {"..", ""}
            for part in relative.parts
        ):
            raise InvalidArchivePathError(
                "Evidence path contains an unsafe component."
            )

        destination = (
            entry.path.joinpath(*relative.parts)
        ).resolve()

        try:

            destination.relative_to(
                entry.path.resolve()
            )

        except ValueError as exc:

            raise InvalidArchivePathError(
                "Evidence path escapes its audit directory."
            ) from exc

        return destination

    # ========================================================
    # WRITE JSON SNAPSHOT
    # ========================================================

    def write_json_snapshot(
        self,
        audit_id: str,
        relative_path: str | Path,
        data: Any,
    ) -> Path:
        """Write a JSON evidence snapshot inside an audit."""

        destination = self.evidence_path(
            audit_id,
            relative_path,
        )

        if destination.suffix.lower() != ".json":
            raise InvalidArchivePathError(
                "JSON snapshots must use the .json extension."
            )

        if destination.exists():
            raise AuditArchiveError(
                f"Snapshot already exists: {destination}"
            )

        atomic_write_json(
            destination,
            {"data": json_safe(data)},
        )

        return destination

    # ========================================================
    # ARCHIVE AUDIT
    # ========================================================

    def archive_audit(
        self,
        audit_id: str,
        *,
        create_zip: bool = True,
    ) -> AuditArchiveEntry:
        """
        Mark an audit as archived and optionally create
        a portable ZIP containing its database, manifest
        and evidence files.

        The original audit directory is retained.

        SQLite's backup API is used to capture a consistent
        database snapshot, including committed WAL content.
        """

        with self._lock:

            entry = self.open_audit(
                audit_id
            )

            if entry.is_archived and not create_zip:
                return entry

            updates = {
                "archived": True,
                "archived_at": (
                    entry.manifest.get("archived_at")
                    or utc_now()
                ),
            }

            if create_zip:
                updates["archive_file"] = (
                    f"exports/{ARCHIVE_FILENAME}"
                )

            updated_entry = self.update_manifest(
                audit_id,
                updates,
            )

            if not create_zip:
                return updated_entry

            archive_path = (
                updated_entry.exports_path / ARCHIVE_FILENAME
            )

            temporary_archive = (
                updated_entry.exports_path
                / f".{ARCHIVE_FILENAME}.tmp"
            )

            temporary_database = None

            try:

                # Create a consistent database snapshot.
                with tempfile.TemporaryDirectory(
                    prefix="seo_audit_backup_"
                ) as temporary_directory:

                    temporary_database = (
                        Path(temporary_directory) / DATABASE_FILENAME
                    )

                    store = SQLiteStore(
                        updated_entry.database_path,
                        migrations_dir=self.migrations_dir,
                        timeout=self.sqlite_timeout,
                    )

                    try:
                        store.backup(
                            temporary_database
                        )
                    finally:
                        store.close()

                    # Build the ZIP without including WAL/SHM files
                    # or recursively including the ZIP itself.
                    with zipfile.ZipFile(
                        temporary_archive,
                        mode="w",
                        compression=zipfile.ZIP_DEFLATED,
                        compresslevel=6,
                    ) as archive:

                        for file_path in updated_entry.path.rglob("*"):

                            if not file_path.is_file():
                                continue

                            if file_path.resolve() in {
                                archive_path.resolve(),
                                temporary_archive.resolve(),
                            }:
                                continue

                            if file_path.name in {
                                f"{DATABASE_FILENAME}-wal",
                                f"{DATABASE_FILENAME}-shm",
                            }:
                                continue

                            if file_path == updated_entry.database_path:
                                archive.write(
                                    temporary_database,
                                    arcname=DATABASE_FILENAME,
                                )
                                continue

                            archive.write(
                                file_path,
                                arcname=file_path.relative_to(
                                    updated_entry.path
                                ).as_posix(),
                            )

                os.replace(
                    temporary_archive,
                    archive_path,
                )

            except Exception as exc:

                temporary_archive.unlink(
                    missing_ok=True
                )

                # Revert the archived flag if packaging failed.
                self.update_manifest(
                    audit_id,
                    {
                        "archived": False,
                        "archived_at": None,
                        "archive_file": None,
                    },
                )

                if isinstance(exc, AuditArchiveError):
                    raise

                raise AuditArchiveError(
                    f"Unable to archive audit {audit_id!r}: {exc}"
                ) from exc

            return self.open_audit(
                audit_id
            )
