
"""
SEO Auditor - Central Export Manager.

Responsibilities:
- Provide one consistent export orchestration interface.
- Read audit data through the canonical query service when supplied.
- Provide a SQLite fallback for the current canonical schema.
- Generate CSV, JSON, Excel, HTML, DOCX, PDF and ZIP exports.
- Reuse the existing Excel and HTML report generators.
- Load DOCX and PDF generators lazily.
- Maintain an audit-specific export manifest.
- Track export status, files, sizes, datasets and warnings.
- Prevent cross-audit access and unsafe file paths.
- Preserve all records without silent truncation.

Storage:
    audits/<site>/<timestamp>_<audit-id>/
        audit.db
        manifest.json
        exports/
            exports_manifest.json
            <export-id>/
                data.json
                data.csv
                excel/
                html/
                report.docx
                report.pdf
                complete_audit.zip

The SQLite database remains the authoritative structured data store.
Export files and manifests are derived artifacts.

Python: 3.11+
"""

from __future__ import annotations

import csv
import importlib
import io
import json
import logging
import os
import re
import shutil
import threading
import uuid
import zipfile

from collections.abc import Callable, Mapping, Sequence
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


from storage.audit_archive import (
    AuditArchive,
    AuditArchiveError,
    AuditNotFoundError,
    InvalidAuditError,
)


# ============================================================
# CONSTANTS
# ============================================================

LOGGER = logging.getLogger(__name__)

EXPORT_MANIFEST_NAME = "exports_manifest.json"

EXPORT_MANIFEST_VERSION = 1

MAX_EXPORT_RECORDS = 1_000_000

MAX_EXPORT_NAME_LENGTH = 100

SUPPORTED_FORMATS = frozenset({
    "csv",
    "json",
    "xlsx",
    "html",
    "docx",
    "pdf",
    "zip",
})

DATASET_TABLES = {
    "pages": "pages",
    "links": "links",
    "resources": "resources",
    "page_resources": "page_resources",
    "images": "images",
    "structured_data": "structured_data",
    "findings": "findings",
    "diagnostics": "diagnostics",
    "custom_extractions": "custom_extractions",
    "evidence_assets": "evidence_assets",
    "extraction_fields": "extraction_fields",
    "extraction_datasets": "extraction_datasets",
    "extractor_runs": "extractor_runs",
}

DEFAULT_DATASETS = tuple(DATASET_TABLES)

EXPORT_CONTENT_TYPES = {
    "csv": "text/csv; charset=utf-8",
    "json": "application/json",
    "xlsx": (
        "application/vnd.openxmlformats-officedocument."
        "spreadsheetml.sheet"
    ),
    "html": "text/html; charset=utf-8",
    "docx": (
        "application/vnd.openxmlformats-officedocument."
        "wordprocessingml.document"
    ),
    "pdf": "application/pdf",
    "zip": "application/zip",
}


# ============================================================
# EXCEPTIONS
# ============================================================

class ExportManagerError(Exception):
    """Base exception for export manager failures."""


class ExportNotFoundError(ExportManagerError):
    """Raised when an export does not exist."""


class ExportValidationError(ExportManagerError):
    """Raised when export input is invalid."""


class ExportGenerationError(ExportManagerError):
    """Raised when export generation fails."""


class ExportFormatUnavailableError(ExportManagerError):
    """Raised when an optional generator is unavailable."""


# ============================================================
# GENERAL HELPERS
# ============================================================

def utc_now() -> str:
    """Return an ISO-8601 UTC timestamp."""

    return datetime.now(
        timezone.utc
    ).isoformat(timespec="seconds")


def _json_safe(value: Any) -> Any:
    """Convert supported values into JSON-compatible values."""

    if value is None:
        return None

    if isinstance(value, (str, int, float, bool)):
        return value

    if isinstance(value, Path):
        return value.as_posix()

    if isinstance(value, bytes):
        return value.decode(
            "utf-8",
            errors="replace",
        )

    if isinstance(value, datetime):
        return value.isoformat()

    if hasattr(value, "model_dump"):
        return _json_safe(
            value.model_dump(mode="json")
        )

    if hasattr(value, "to_dict"):
        return _json_safe(
            value.to_dict()
        )

    if isinstance(value, Mapping):
        return {
            str(key): _json_safe(item)
            for key, item in value.items()
        }

    if isinstance(value, (list, tuple, set, frozenset)):
        return [
            _json_safe(item)
            for item in value
        ]

    if hasattr(value, "isoformat"):
        try:
            return value.isoformat()
        except (TypeError, ValueError):
            pass

    return str(value)


def _validate_audit_id(audit_id: str) -> str:
    """Validate an audit identifier."""

    if not isinstance(audit_id, str):
        raise ExportValidationError(
            "audit_id must be a string."
        )

    result = audit_id.strip()

    if (
        not result
        or len(result) > 128
        or not all(
            character.isalnum()
            or character in "._-"
            for character in result
        )
    ):
        raise ExportValidationError(
            "Invalid audit identifier."
        )

    return result


def _validate_export_id(export_id: str) -> str:
    """Validate a UUID export identifier."""

    try:
        return uuid.UUID(
            hex=export_id
        ).hex

    except (ValueError, TypeError, AttributeError) as exc:

        raise ExportValidationError(
            "Invalid export identifier."
        ) from exc


def _validate_formats(
    formats: str | Sequence[str],
) -> list[str]:
    """Validate and normalize export formats."""

    if isinstance(formats, str):
        requested = [formats]

    elif isinstance(formats, Sequence):
        requested = list(formats)

    else:
        raise ExportValidationError(
            "formats must be a string or a sequence of strings."
        )

    if not requested:
        raise ExportValidationError(
            "At least one export format must be selected."
        )

    result: list[str] = []

    for item in requested:

        if not isinstance(item, str):
            raise ExportValidationError(
                "Every export format must be a string."
            )

        normalized = item.strip().lower()

        if normalized not in SUPPORTED_FORMATS:
            raise ExportValidationError(
                f"Unsupported export format: {normalized!r}. "
                f"Allowed formats: {', '.join(sorted(SUPPORTED_FORMATS))}."
            )

        if normalized not in result:
            result.append(normalized)

    # ZIP must run last so it can include the other generated files.
    if "zip" in result:
        result.remove("zip")
        result.append("zip")

    return result


def _validate_dataset_names(
    dataset_names: Sequence[str] | None,
) -> list[str]:
    """Validate the selected canonical dataset names."""

    if dataset_names is None:
        return list(DEFAULT_DATASETS)

    if isinstance(dataset_names, (str, bytes)):
        raise ExportValidationError(
            "dataset_names must be a sequence of dataset names."
        )

    if not dataset_names:
        raise ExportValidationError(
            "At least one dataset must be selected."
        )

    result: list[str] = []

    for name in dataset_names:

        if not isinstance(name, str):
            raise ExportValidationError(
                "Dataset names must be strings."
            )

        normalized = name.strip().lower()

        if normalized not in DATASET_TABLES:
            raise ExportValidationError(
                f"Unknown dataset: {normalized!r}. "
                f"Allowed datasets: {', '.join(DATASET_TABLES)}."
            )

        if normalized not in result:
            result.append(normalized)

    return result


def _safe_filename(value: str) -> str:
    """Create a safe cross-platform filename."""

    cleaned = re.sub(
        r'[<>:"/\\|?*\x00-\x1f]',
        "_",
        value,
    )

    cleaned = cleaned.strip(
        " ._"
    )

    return (
        cleaned[:MAX_EXPORT_NAME_LENGTH]
        or "seo-audit-export"
    )


def _quote_identifier(value: str) -> str:
    """Quote a trusted SQLite identifier."""

    return '"' + value.replace('"', '""') + '"'


def _atomic_write_json(
    destination: Path,
    data: Any,
) -> None:
    """Write JSON atomically."""

    destination.parent.mkdir(
        parents=True,
        exist_ok=True,
    )

    temporary = destination.with_name(
        destination.name + ".tmp"
    )

    try:

        with temporary.open(
            "w",
            encoding="utf-8",
            newline="\n",
        ) as handle:

            json.dump(
                _json_safe(data),
                handle,
                ensure_ascii=False,
                indent=2,
                allow_nan=False,
            )

            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())

        os.replace(
            temporary,
            destination,
        )

    except (OSError, TypeError, ValueError) as exc:

        temporary.unlink(
            missing_ok=True
        )

        raise ExportManagerError(
            f"Unable to write export metadata: {exc}"
        ) from exc


# ============================================================
# EXPORT MANAGER
# ============================================================

class ExportManager:
    """
    Central orchestration interface for audit exports.

    Parameters
    ----------
    archive:
        The application's AuditArchive instance.

    query_service:
        Optional canonical query service.

        When supplied, it must implement:

            get_export_datasets(
                audit_id,
                dataset_names=...,
            )

        It may additionally implement:

            get_audit_metadata(audit_id)

        Without a query service, the manager reads the
        allowlisted tables from the audit's SQLite database.

    generators:
        Optional custom format generators.

        A custom generator receives:

            datasets
            output_directory
            metadata

        It must return a path or a sequence of paths.

    Example
    -------
        manager = ExportManager(archive)

        result = manager.create_export(
            audit_id,
            formats=["csv", "xlsx", "zip"],
        )
    """

    def __init__(
        self,
        archive: AuditArchive,
        *,
        query_service: Any = None,
        generators: Mapping[str, Callable[..., Any]] | None = None,
        max_records: int = MAX_EXPORT_RECORDS,
    ) -> None:

        if not isinstance(
            archive,
            AuditArchive,
        ):
            raise TypeError(
                "archive must be an AuditArchive instance."
            )

        if (
            isinstance(max_records, bool)
            or not isinstance(max_records, int)
            or max_records < 1
        ):
            raise ValueError(
                "max_records must be a positive integer."
            )

        self.archive = archive

        self.query_service = query_service

        self.generators = dict(
            generators or {}
        )

        self.max_records = max_records

        self._lock = threading.RLock()

    # ========================================================
    # AUDIT ACCESS
    # ========================================================

    def _open_audit(self, audit_id: str):
        """Open one existing audit."""

        try:

            return self.archive.open_audit(
                audit_id
            )

        except AuditNotFoundError:
            raise

        except AuditArchiveError:
            raise

    # ========================================================
    # CANONICAL DATA ACCESS
    # ========================================================

    def _load_from_query_service(
        self,
        audit_id: str,
        dataset_names: list[str],
    ) -> dict[str, list[dict[str, Any]]]:
        """Load datasets through the injected canonical query service."""

        method = getattr(
            self.query_service,
            "get_export_datasets",
            None,
        )

        if not callable(method):
            raise ExportValidationError(
                "The query service must implement "
                "get_export_datasets(audit_id, dataset_names=...)."
            )

        result = method(
            audit_id,
            dataset_names=dataset_names,
        )

        if not isinstance(result, Mapping):
            raise ExportGenerationError(
                "The canonical query service returned an invalid dataset mapping."
            )

        return self._normalize_datasets(
            result,
            dataset_names,
        )

    def _table_exists(
        self,
        store: Any,
        table: str,
    ) -> bool:
        """Check whether a canonical dataset table exists."""

        row = store.fetchone(
            """
            SELECT name
            FROM sqlite_master
            WHERE type = 'table'
              AND name = ?
            """,
            (table,),
        )

        return row is not None

    def _load_from_sqlite(
        self,
        audit_id: str,
        dataset_names: list[str],
    ) -> dict[str, list[dict[str, Any]]]:
        """
        Read canonical records from the audit SQLite database.

        Table names are selected exclusively from DATASET_TABLES.
        Every query is filtered by the requested audit_id.
        """

        result: dict[str, list[dict[str, Any]]] = {}

        try:

            with self.archive.open_store(
                audit_id,
                readonly=True,
            ) as store:

                for dataset_name in dataset_names:

                    table = DATASET_TABLES[dataset_name]

                    if not self._table_exists(
                        store,
                        table,
                    ):
                        result[dataset_name] = []
                        continue

                    columns = store.fetchall(
                        f"PRAGMA table_info({_quote_identifier(table)})"
                    )

                    available_columns = {
                        str(column["name"])
                        for column in columns
                    }

                    if "audit_id" not in available_columns:
                        raise ExportGenerationError(
                            f"Canonical table '{table}' "
                            "does not contain audit_id."
                        )

                    rows = store.fetchall(
                        f"""
                        SELECT *
                        FROM {_quote_identifier(table)}
                        WHERE audit_id = ?
                        ORDER BY rowid
                        LIMIT ?
                        """,
                        (
                            audit_id,
                            self.max_records + 1,
                        ),
                    )

                    if len(rows) > self.max_records:
                        raise ExportGenerationError(
                            f"Dataset '{dataset_name}' exceeds "
                            f"the configured limit of {self.max_records} records. "
                            "No records were silently truncated."
                        )

                    result[dataset_name] = [
                        dict(row)
                        for row in rows
                    ]

            return result

        except (
            ExportManagerError,
            AuditArchiveError,
        ):
            raise

        except Exception as exc:

            LOGGER.exception(
                "Unable to load canonical export datasets for %s.",
                audit_id,
            )

            raise ExportGenerationError(
                "Unable to load audit datasets from SQLite."
            ) from exc

    def _normalize_datasets(
        self,
        datasets: Mapping[str, Any],
        selected_names: list[str],
    ) -> dict[str, list[dict[str, Any]]]:
        """Normalize and validate canonical dataset records."""

        result: dict[str, list[dict[str, Any]]] = {}

        for name in selected_names:

            records = datasets.get(name, [])

            if records is None:
                records = []

            if isinstance(records, Mapping):
                raise ExportGenerationError(
                    f"Dataset '{name}' must contain a sequence of records."
                )

            if isinstance(records, (str, bytes)):
                raise ExportGenerationError(
                    f"Dataset '{name}' cannot be a string."
                )

            if not isinstance(records, Sequence):
                try:
                    records = list(records)
                except TypeError as exc:
                    raise ExportGenerationError(
                        f"Dataset '{name}' is not iterable."
                    ) from exc

            if len(records) > self.max_records:
                raise ExportGenerationError(
                    f"Dataset '{name}' exceeds the configured "
                    f"limit of {self.max_records} records."
                )

            normalized_records: list[dict[str, Any]] = []

            for index, record in enumerate(records):

                if not isinstance(record, Mapping):
                    raise ExportGenerationError(
                        f"Invalid record at {name}[{index}]. "
                        "Every record must be a mapping."
                    )

                normalized_records.append(
                    dict(record)
                )

            result[name] = normalized_records

        return result

    def load_datasets(
        self,
        audit_id: str,
        dataset_names: Sequence[str] | None = None,
    ) -> dict[str, list[dict[str, Any]]]:
        """
        Public canonical dataset loading method.

        Uses the shared query service when supplied.
        Otherwise uses the current canonical SQLite schema.
        """

        normalized_id = _validate_audit_id(
            audit_id
        )

        selected = _validate_dataset_names(
            dataset_names
        )

        self._open_audit(
            normalized_id
        )

        if self.query_service is not None:
            return self._load_from_query_service(
                normalized_id,
                selected,
            )

        return self._load_from_sqlite(
            normalized_id,
            selected,
        )

    # ========================================================
    # AUDIT METADATA
    # ========================================================

    def _get_metadata(
        self,
        audit_id: str,
        entry: Any,
    ) -> dict[str, Any]:
        """Build common metadata shared by all export formats."""

        metadata: dict[str, Any] = {
            "audit_id": audit_id,
            "target": entry.target,
            "target_site": entry.target,
            "generated_at": utc_now(),
            "created_at": entry.manifest.get(
                "created_at"
            ),
            "crawl_status": entry.status,
            "coverage": entry.manifest.get(
                "coverage",
                {},
            ),
            "schema_version": entry.manifest.get(
                "schema_version",
                entry.manifest.get(
                    "manifest_version",
                    1,
                ),
            ),
            "app_version": entry.manifest.get(
                "app_version"
            ),
        }

        if self.query_service is not None:

            method = getattr(
                self.query_service,
                "get_audit_metadata",
                None,
            )

            if callable(method):

                supplied = method(
                    audit_id
                )

                if isinstance(supplied, Mapping):
                    metadata.update(
                        supplied
                    )

        else:

            try:

                with self.archive.open_store(
                    audit_id,
                    readonly=True,
                ) as store:

                    row = store.fetchone(
                        """
                        SELECT *
                        FROM audits
                        WHERE audit_id = ?
                        """,
                        (audit_id,),
                    )

                    if row is not None:

                        audit_record = dict(row)

                        for json_field in (
                            "configuration_json",
                            "coverage_json",
                            "metadata_json",
                        ):

                            raw_value = audit_record.get(
                                json_field
                            )

                            if isinstance(raw_value, str):
                                try:
                                    audit_record[
                                        json_field.removesuffix("_json")
                                    ] = json.loads(raw_value)
                                except json.JSONDecodeError:
                                    pass

                        metadata["audit_record"] = audit_record

                        metadata["crawl_status"] = (
                            audit_record.get("status")
                            or metadata["crawl_status"]
                        )

                        metadata["coverage"] = (
                            audit_record.get("coverage")
                            or metadata["coverage"]
                        )

            except Exception:

                LOGGER.warning(
                    "Could not retrieve the audit database metadata "
                    "for %s.",
                    audit_id,
                    exc_info=True,
                )

        return _json_safe(metadata)

    # ========================================================
    # EXPORT MANIFEST
    # ========================================================

    def _manifest_path(
        self,
        exports_directory: Path,
    ) -> Path:
        """Return the export manifest path."""

        return exports_directory / EXPORT_MANIFEST_NAME

    def _read_manifest(
        self,
        exports_directory: Path,
    ) -> list[dict[str, Any]]:
        """Read the audit-specific export manifest."""

        path = self._manifest_path(
            exports_directory
        )

        if not path.exists():
            return []

        try:

            data = json.loads(
                path.read_text(
                    encoding="utf-8"
                )
            )

            if isinstance(data, list):
                return [
                    item
                    for item in data
                    if isinstance(item, dict)
                ]

            if isinstance(data, Mapping):
                records = data.get(
                    "exports",
                    [],
                )

                if isinstance(records, list):
                    return [
                        item
                        for item in records
                        if isinstance(item, dict)
                    ]

            raise ValueError(
                "Unrecognized export manifest structure."
            )

        except (OSError, json.JSONDecodeError, ValueError) as exc:

            raise ExportManagerError(
                "Unable to read the audit export manifest."
            ) from exc

    def _write_manifest(
        self,
        exports_directory: Path,
        records: list[dict[str, Any]],
    ) -> None:
        """Persist the export manifest atomically."""

        _atomic_write_json(
            self._manifest_path(exports_directory),
            records,
        )

    # ========================================================
    # DATA SERIALIZATION
    # ========================================================

    @staticmethod
    def _csv_cell(value: Any) -> Any:
        """Normalize CSV values and protect spreadsheet formulas."""

        if isinstance(value, (dict, list, tuple)):
            value = json.dumps(
                _json_safe(value),
                ensure_ascii=False,
            )

        if isinstance(value, bytes):
            value = value.decode(
                "utf-8",
                errors="replace",
            )

        if value is None:
            return ""

        if isinstance(value, str):

            if value.lstrip().startswith(
                ("=", "+", "-", "@")
            ):
                value = "'" + value

        return value

    def _write_csv(
        self,
        datasets: Mapping[str, list[dict[str, Any]]],
        destination: Path,
    ) -> Path:
        """Write all selected datasets to one combined CSV."""

        fieldnames = ["dataset"]

        for records in datasets.values():

            for record in records:

                for key in record:

                    if key not in fieldnames:
                        fieldnames.append(key)

        destination.parent.mkdir(
            parents=True,
            exist_ok=True,
        )

        buffer = io.StringIO(
            newline=""
        )

        writer = csv.DictWriter(
            buffer,
            fieldnames=fieldnames,
            extrasaction="ignore",
        )

        writer.writeheader()

        for dataset_name, records in datasets.items():

            for record in records:

                row = {
                    "dataset": dataset_name,
                }

                row.update({
                    key: self._csv_cell(value)
                    for key, value in record.items()
                })

                writer.writerow(row)

        destination.write_text(
            "\ufeff" + buffer.getvalue(),
            encoding="utf-8",
            newline="",
        )

        return destination

    def _write_json(
        self,
        datasets: Mapping[str, list[dict[str, Any]]],
        metadata: Mapping[str, Any],
        destination: Path,
    ) -> Path:
        """Write a complete machine-readable audit export."""

        payload = {
            "schema_version": EXPORT_MANIFEST_VERSION,
            "metadata": _json_safe(metadata),
            "dataset_counts": {
                name: len(records)
                for name, records in datasets.items()
            },
            "datasets": _json_safe(datasets),
        }

        _atomic_write_json(
            destination,
            payload,
        )

        return destination

    # ========================================================
    # FORMAT GENERATORS
    # ========================================================

    def _custom_generator(
        self,
        export_format: str,
        datasets: Mapping[str, list[dict[str, Any]]],
        output_directory: Path,
        metadata: Mapping[str, Any],
    ) -> list[Path] | None:
        """Run an explicitly injected custom format generator."""

        generator = self.generators.get(
            export_format
        )

        if generator is None:
            return None

        result = generator(
            datasets=datasets,
            output_directory=output_directory,
            metadata=metadata,
        )

        if result is None:
            raise ExportGenerationError(
                f"The custom {export_format} generator returned no output."
            )

        if isinstance(result, (str, Path)):
            paths = [Path(result)]

        else:
            try:
                paths = [
                    Path(item)
                    for item in result
                ]
            except TypeError as exc:
                raise ExportGenerationError(
                    f"The custom {export_format} generator "
                    "returned an invalid result."
                ) from exc

        for path in paths:

            if not path.is_file():
                raise ExportGenerationError(
                    f"The custom generator did not create: {path}"
                )

        return paths

    def _generate_excel(
        self,
        datasets: Mapping[str, list[dict[str, Any]]],
        output_directory: Path,
        metadata: Mapping[str, Any],
    ) -> list[Path]:
        """Reuse the existing formatted Excel report generator."""

        custom = self._custom_generator(
            "xlsx",
            datasets,
            output_directory,
            metadata,
        )

        if custom is not None:
            return custom

        try:

            from reporting.excel_report import (
                generate_excel_report,
            )

        except ImportError as exc:

            raise ExportFormatUnavailableError(
                "The existing Excel report generator is unavailable."
            ) from exc

        output_directory.mkdir(
            parents=True,
            exist_ok=True,
        )

        result = generate_excel_report(
            datasets=datasets,
            output_directory=output_directory,
            metadata=metadata,
        )

        paths = sorted(
            output_directory.rglob("*.xlsx")
        )

        if not paths:
            raise ExportGenerationError(
                "The Excel generator completed without producing a workbook."
            )

        invalid = [
            path
            for path in paths
            if not path.is_file()
            or path.stat().st_size == 0
        ]

        if invalid:
            raise ExportGenerationError(
                "The Excel generator produced an empty or invalid workbook."
            )

        LOGGER.info(
            "Generated %s Excel workbook(s) for audit %s.",
            len(paths),
            metadata.get("audit_id"),
        )

        return paths

    def _generate_html(
        self,
        datasets: Mapping[str, list[dict[str, Any]]],
        output_directory: Path,
        metadata: Mapping[str, Any],
    ) -> list[Path]:
        """Reuse the existing standalone HTML dashboard generator."""

        custom = self._custom_generator(
            "html",
            datasets,
            output_directory,
            metadata,
        )

        if custom is not None:
            return custom

        try:

            from reporting.html_report import (
                generate_html_report,
            )

        except ImportError as exc:

            raise ExportFormatUnavailableError(
                "The existing HTML report generator is unavailable."
            ) from exc

        output_directory.mkdir(
            parents=True,
            exist_ok=True,
        )

        result = generate_html_report(
            datasets=datasets,
            output_dir=output_directory,
            metadata=metadata,
            crawl_status=str(
                metadata.get(
                    "crawl_status",
                    "Available data",
                )
            ),
            export_companion_json=True,
        )

        if not result.success:
            raise ExportGenerationError(
                "The HTML report generator reported failure."
            )

        paths = [
            Path(result.output_path),
            *[
                Path(path)
                for path in result.companion_files
            ],
        ]

        valid_paths = [
            path
            for path in paths
            if path.is_file()
        ]

        if not valid_paths:
            raise ExportGenerationError(
                "The HTML generator did not create its dashboard."
            )

        return valid_paths

    def _generate_document(
        self,
        export_format: str,
        datasets: Mapping[str, list[dict[str, Any]]],
        output_directory: Path,
        metadata: Mapping[str, Any],
    ) -> list[Path]:
        """
        Load the dedicated DOCX or PDF generator lazily.

        Expected generator contracts:

            reporting.docx_report.generate_docx_report(
                datasets=...,
                output_path=...,
                metadata=...,
            )

            reporting.pdf_report.generate_pdf_report(
                datasets=...,
                output_path=...,
                metadata=...,
            )
        """

        custom = self._custom_generator(
            export_format,
            datasets,
            output_directory,
            metadata,
        )

        if custom is not None:
            return custom

        module_name = (
            "reporting.docx_report"
            if export_format == "docx"
            else "reporting.pdf_report"
        )

        function_name = (
            "generate_docx_report"
            if export_format == "docx"
            else "generate_pdf_report"
        )

        try:

            module = importlib.import_module(
                module_name
            )

        except ImportError as exc:

            raise ExportFormatUnavailableError(
                f"The {export_format.upper()} reporting module "
                "has not been implemented or installed."
            ) from exc

        generator = getattr(
            module,
            function_name,
            None,
        )

        if not callable(generator):
            raise ExportFormatUnavailableError(
                f"{module_name} must expose {function_name}()."
            )

        output_directory.mkdir(
            parents=True,
            exist_ok=True,
        )

        output_path = (
            output_directory
            / f"report.{export_format}"
        )

        result = generator(
            datasets=datasets,
            output_path=output_path,
            metadata=metadata,
        )

        if isinstance(result, (str, Path)):
            output_path = Path(result)

        elif isinstance(result, Mapping):
            returned_path = result.get(
                "output_path"
            )

            if returned_path:
                output_path = Path(
                    returned_path
                )

        if not output_path.is_file():
            raise ExportGenerationError(
                f"The {export_format.upper()} generator "
                "did not create its expected output file."
            )

        return [output_path]

    # ========================================================
    # ZIP PACKAGING
    # ========================================================

    def _generate_zip(
        self,
        datasets: Mapping[str, list[dict[str, Any]]],
        metadata: Mapping[str, Any],
        output_directory: Path,
        existing_files: Sequence[Path],
        export_id: str,
    ) -> Path:
        """Package generated reports, canonical data and manifest."""

        custom = self._custom_generator(
            "zip",
            datasets,
            output_directory,
            metadata,
        )

        if custom is not None:
            if len(custom) != 1:
                raise ExportGenerationError(
                    "The ZIP generator must produce exactly one archive."
                )
            return custom[0]

        destination = (
            output_directory / "complete_audit.zip"
        )

        zip_manifest = {
            "export_id": export_id,
            "audit_id": metadata.get("audit_id"),
            "target": metadata.get("target"),
            "generated_at": utc_now(),
            "schema_version": metadata.get("schema_version"),
            "dataset_counts": {
                name: len(records)
                for name, records in datasets.items()
            },
            "included_files": [],
        }

        with zipfile.ZipFile(
            destination,
            mode="w",
            compression=zipfile.ZIP_DEFLATED,
            compresslevel=6,
        ) as archive:

            data_payload = {
                "metadata": _json_safe(metadata),
                "datasets": _json_safe(datasets),
            }

            archive.writestr(
                "data/audit_data.json",
                json.dumps(
                    data_payload,
                    ensure_ascii=False,
                    indent=2,
                    default=str,
                ),
            )

            for path in existing_files:

                if not path.is_file():
                    continue

                if path.resolve() == destination.resolve():
                    continue

                try:
                    relative = path.relative_to(
                        output_directory
                    )
                except ValueError:
                    relative = Path(path.name)

                archive.write(
                    path,
                    arcname=(
                        Path("reports") / relative
                    ).as_posix(),
                )

                zip_manifest["included_files"].append(
                    (
                        Path("reports") / relative
                    ).as_posix()
                )

            archive.writestr(
                "manifest.json",
                json.dumps(
                    zip_manifest,
                    ensure_ascii=False,
                    indent=2,
                ),
            )

        if not zipfile.is_zipfile(destination):
            raise ExportGenerationError(
                "The generated ZIP archive is invalid."
            )

        with zipfile.ZipFile(destination) as archive:
            corrupt_member = archive.testzip()

        if corrupt_member is not None:
            raise ExportGenerationError(
                f"The ZIP archive contains a corrupt member: {corrupt_member}"
            )

        return destination

    # ========================================================
    # ARTIFACT COLLECTION
    # ========================================================

    def _collect_artifacts(
        self,
        export_id: str,
        staging_directory: Path,
        final_directory: Path,
        generated: Mapping[str, Sequence[Path]],
    ) -> list[dict[str, Any]]:
        """Collect generated files and their metadata."""

        artifacts: list[dict[str, Any]] = []

        for export_format, paths in generated.items():

            for path in paths:

                if not path.is_file():
                    continue

                try:
                    relative = path.relative_to(
                        staging_directory
                    )
                except ValueError as exc:
                    raise ExportGenerationError(
                        "A generator produced a file outside "
                        "the export staging directory."
                    ) from exc

                final_path = (
                    final_directory / relative
                )

                if not final_path.is_file():
                    raise ExportGenerationError(
                        "An export artifact was not moved into "
                        "its final directory."
                    )

                artifacts.append({
                    "format": export_format,
                    "file_name": final_path.name,
                    "relative_path": (
                        Path(export_id) / relative
                    ).as_posix(),
                    "file_size_bytes": final_path.stat().st_size,
                    "content_type": EXPORT_CONTENT_TYPES.get(
                        export_format,
                        "application/octet-stream",
                    ),
                })

        return artifacts

    # ========================================================
    # CREATE EXPORT
    # ========================================================

    def create_export(
        self,
        audit_id: str,
        *,
        formats: str | Sequence[str],
        dataset_names: Sequence[str] | None = None,
        export_name: str | None = None,
    ) -> dict[str, Any]:
        """
        Generate one export job containing one or more formats.

        All generated files are placed in an isolated export
        directory belonging to the requested audit.

        The export manifest is updated only after the generated
        artifacts have been moved into their final location.
        """

        normalized_id = _validate_audit_id(
            audit_id
        )

        selected_formats = _validate_formats(
            formats
        )

        selected_datasets = _validate_dataset_names(
            dataset_names
        )

        if export_name is not None:

            if not isinstance(export_name, str):
                raise ExportValidationError(
                    "export_name must be a string."
                )

            normalized_name = _safe_filename(
                export_name.strip()
            )

        else:
            normalized_name = "seo-audit-export"

        with self._lock:

            entry = self._open_audit(
                normalized_id
            )

            exports_directory = entry.exports_path

            exports_directory.mkdir(
                parents=True,
                exist_ok=True,
            )

            export_id = uuid.uuid4().hex

            staging_directory = (
                exports_directory / f".tmp-{export_id}"
            )

            final_directory = (
                exports_directory / export_id
            )

            staging_directory.mkdir(
                parents=True,
                exist_ok=False,
            )

            generated: dict[str, list[Path]] = {}

            warnings: list[dict[str, str]] = []

            created_at = utc_now()

            try:

                datasets = self.load_datasets(
                    normalized_id,
                    selected_datasets,
                )

                metadata = self._get_metadata(
                    normalized_id,
                    entry,
                )

                metadata.update({
                    "export_id": export_id,
                    "export_name": normalized_name,
                    "generated_at": created_at,
                    "selected_datasets": selected_datasets,
                })

                # Generate all non-ZIP formats first.
                for export_format in selected_formats:

                    if export_format == "zip":
                        continue

                    try:

                        if export_format == "csv":

                            path = self._write_csv(
                                datasets,
                                staging_directory / "data.csv",
                            )

                            generated["csv"] = [path]

                        elif export_format == "json":

                            path = self._write_json(
                                datasets,
                                metadata,
                                staging_directory / "data.json",
                            )

                            generated["json"] = [path]

                        elif export_format == "xlsx":

                            generated["xlsx"] = self._generate_excel(
                                datasets,
                                staging_directory / "excel",
                                metadata,
                            )

                        elif export_format == "html":

                            generated["html"] = self._generate_html(
                                datasets,
                                staging_directory / "html",
                                metadata,
                            )

                        elif export_format in {"docx", "pdf"}:

                            generated[export_format] = (
                                self._generate_document(
                                    export_format,
                                    datasets,
                                    staging_directory,
                                    metadata,
                                )
                            )

                    except ExportFormatUnavailableError as exc:

                        warnings.append({
                            "format": export_format,
                            "message": str(exc),
                        })

                        LOGGER.warning(
                            "Export format %s is unavailable: %s",
                            export_format,
                            exc,
                        )

                    except Exception as exc:

                        warnings.append({
                            "format": export_format,
                            "message": str(exc),
                        })

                        LOGGER.exception(
                            "Export format %s failed for audit %s.",
                            export_format,
                            normalized_id,
                        )

                existing_files = [
                    path
                    for paths in generated.values()
                    for path in paths
                    if path.is_file()
                ]

                if "zip" in selected_formats:

                    try:

                        zip_path = self._generate_zip(
                            datasets,
                            metadata,
                            staging_directory,
                            existing_files,
                            export_id,
                        )

                        generated["zip"] = [
                            zip_path,
                        ]

                    except Exception as exc:

                        warnings.append({
                            "format": "zip",
                            "message": str(exc),
                        })

                        LOGGER.exception(
                            "ZIP generation failed for audit %s.",
                            normalized_id,
                        )

                if not generated:
                    raise ExportGenerationError(
                        "No requested export format could be generated. "
                        + "; ".join(
                            warning["message"]
                            for warning in warnings
                        )
                    )

                # Store a portable summary inside the export directory.
                export_summary = {
                    "export_id": export_id,
                    "audit_id": normalized_id,
                    "target": entry.target,
                    "generated_at": created_at,
                    "formats_requested": selected_formats,
                    "formats_generated": list(generated),
                    "dataset_counts": {
                        name: len(records)
                        for name, records in datasets.items()
                    },
                    "warnings": warnings,
                }

                _atomic_write_json(
                    staging_directory / "export_summary.json",
                    export_summary,
                )

                # Move the complete export into its permanent directory.
                os.replace(
                    staging_directory,
                    final_directory,
                )

                artifacts = self._collect_artifacts(
                    export_id,
                    staging_directory,
                    final_directory,
                    generated,
                )

                summary_path = (
                    final_directory / "export_summary.json"
                )

                artifacts.append({
                    "format": "manifest",
                    "file_name": summary_path.name,
                    "relative_path": (
                        Path(export_id) / summary_path.name
                    ).as_posix(),
                    "file_size_bytes": summary_path.stat().st_size,
                    "content_type": "application/json",
                })

                status = (
                    "completed_with_warnings"
                    if warnings
                    else "completed"
                )

                record = {
                    "export_id": export_id,
                    "audit_id": normalized_id,
                    "export_name": normalized_name,
                    "status": status,
                    "formats_requested": selected_formats,
                    "formats_generated": list(generated),
                    "datasets": list(datasets),
                    "record_counts": {
                        name: len(records)
                        for name, records in datasets.items()
                    },
                    "file_count": len(artifacts),
                    "total_size_bytes": sum(
                        item["file_size_bytes"]
                        for item in artifacts
                    ),
                    "files": artifacts,
                    "warnings": warnings,
                    "created_at": created_at,
                    "completed_at": utc_now(),
                    "relative_directory": export_id,
                }

                records = self._read_manifest(
                    exports_directory
                )

                records.insert(
                    0,
                    record,
                )

                self._write_manifest(
                    exports_directory,
                    records,
                )

                return record

            except Exception:

                shutil.rmtree(
                    staging_directory,
                    ignore_errors=True,
                )

                # If final files were created but manifest persistence
                # failed, remove the incomplete export directory.
                if final_directory.exists():

                    shutil.rmtree(
                        final_directory,
                        ignore_errors=True,
                    )

                raise

    # ========================================================
    # LIST EXPORTS
    # ========================================================

    def list_exports(
        self,
        audit_id: str,
        *,
        limit: int = 50,
        offset: int = 0,
    ) -> dict[str, Any]:
        """List exports belonging to one audit."""

        normalized_id = _validate_audit_id(
            audit_id
        )

        if (
            isinstance(limit, bool)
            or not isinstance(limit, int)
            or not 1 <= limit <= 500
        ):
            raise ExportValidationError(
                "limit must be between 1 and 500."
            )

        if (
            isinstance(offset, bool)
            or not isinstance(offset, int)
            or offset < 0
        ):
            raise ExportValidationError(
                "offset must be a non-negative integer."
            )

        entry = self._open_audit(
            normalized_id
        )

        records = self._read_manifest(
            entry.exports_path
        )

        items = records[
            offset:offset + limit
        ]

        return {
            "audit_id": normalized_id,
            "items": items,
            "total": len(records),
            "limit": limit,
            "offset": offset,
            "has_more": offset + len(items) < len(records),
        }

    # ========================================================
    # GET EXPORT
    # ========================================================

    def get_export(
        self,
        audit_id: str,
        export_id: str,
    ) -> dict[str, Any]:
        """Retrieve export metadata for one audit."""

        normalized_id = _validate_audit_id(
            audit_id
        )

        normalized_export_id = _validate_export_id(
            export_id
        )

        entry = self._open_audit(
            normalized_id
        )

        records = self._read_manifest(
            entry.exports_path
        )

        result = next(
            (
                item
                for item in records
                if item.get("export_id") == normalized_export_id
            ),
            None,
        )

        if result is None:
            raise ExportNotFoundError(
                f"Export {normalized_export_id!r} was not found."
            )

        return result

    # ========================================================
    # RESOLVE EXPORT FILE
    # ========================================================

    def resolve_export_file(
        self,
        audit_id: str,
        export_id: str,
        relative_path: str,
    ) -> Path:
        """
        Resolve a file belonging to an export.

        Only paths recorded in the export manifest are accepted.
        """

        normalized_id = _validate_audit_id(
            audit_id
        )

        normalized_export_id = _validate_export_id(
            export_id
        )

        if not isinstance(relative_path, str) or not relative_path.strip():
            raise ExportValidationError(
                "relative_path must be a non-empty string."
            )

        record = self.get_export(
            normalized_id,
            normalized_export_id,
        )

        allowed = {
            item.get("relative_path")
            for item in record.get("files", [])
        }

        if relative_path not in allowed:
            raise ExportNotFoundError(
                "The requested file is not registered in this export."
            )

        entry = self._open_audit(
            normalized_id
        )

        root = entry.exports_path.resolve()

        path = (
            root / relative_path
        ).resolve()

        try:
            path.relative_to(root)
        except ValueError as exc:
            raise ExportValidationError(
                "The requested file path escapes the audit export directory."
            ) from exc

        if not path.is_file():
            raise ExportNotFoundError(
                "The registered export file is missing."
            )

        return path

    # ========================================================
    # CONVENIENCE API
    # ========================================================

    def generate_export(
        self,
        audit_id: str,
        *,
        formats: str | Sequence[str],
        dataset_names: Sequence[str] | None = None,
        export_name: str | None = None,
    ) -> dict[str, Any]:
        """Compatibility alias for create_export()."""

        return self.create_export(
            audit_id,
            formats=formats,
            dataset_names=dataset_names,
            export_name=export_name,
        )


# ============================================================
# PUBLIC EXPORTS
# ============================================================

__all__ = [
    "ExportManager",
    "ExportManagerError",
    "ExportNotFoundError",
    "ExportValidationError",
    "ExportGenerationError",
    "ExportFormatUnavailableError",
    "SUPPORTED_FORMATS",
    "DATASET_TABLES",
    "DEFAULT_DATASETS",
    "utc_now",
]
