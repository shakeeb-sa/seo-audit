
"""
SEO Auditor - ZIP Report Generator.

File:
    reporting/zip_report.py

Responsibilities:
- Package selected PDF, DOCX, Excel and HTML reports.
- Export canonical datasets as JSON and CSV.
- Include optional audit evidence files.
- Generate a package manifest.
- Record SHA-256 checksums for package contents.
- Preserve audit identity and metadata.
- Validate ZIP archive integrity.
- Prevent unsafe archive paths.
- Protect CSV files against spreadsheet formula injection.
- Save ZIP files atomically.

This module does not crawl websites, perform SEO analysis,
or modify the source audit database.

Python:
    3.11+

Dependencies:
    Python standard library only.
"""

from __future__ import annotations

import csv
import hashlib
import io
import json
import logging
import os
import re
import tempfile
import zipfile

from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass, field, is_dataclass
from datetime import date, datetime, timezone
from decimal import Decimal
from enum import Enum
from pathlib import Path, PurePosixPath
from typing import Any


# ============================================================
# CONSTANTS
# ============================================================

LOGGER = logging.getLogger(__name__)

MODULE_NAME = "reporting.zip_report"

REPORT_VERSION = "1.0.0"

DEFAULT_OUTPUT_DIRECTORY = "output/zip"

DEFAULT_OUTPUT_FILENAME = "complete_audit.zip"

DEFAULT_DATASETS = (
    "audits",
    "pages",
    "links",
    "resources",
    "page_resources",
    "images",
    "structured_data",
    "findings",
    "issues",
    "diagnostics",
    "custom_extractions",
    "extraction_fields",
    "extraction_datasets",
    "extractor_runs",
    "relationships",
)

DEFAULT_EVIDENCE_DIRECTORIES = (
    "snapshots/raw_html",
    "snapshots/rendered_html",
    "screenshots",
    "extracted_content",
)

MAX_DATASET_RECORDS = 1_000_000

MAX_FILE_SIZE = 2 * 1024 * 1024 * 1024

MAX_TOTAL_SIZE = 10 * 1024 * 1024 * 1024

MAX_MANIFEST_SIZE = 20 * 1024 * 1024

CSV_FORMULA_PREFIXES = (
    "=",
    "+",
    "-",
    "@",
    "\t",
    "\r",
)


# ============================================================
# EXCEPTIONS
# ============================================================

class ZIPReportError(Exception):
    """Base ZIP report exception."""


class ZIPDataError(ZIPReportError):
    """Invalid package metadata or dataset."""


class ZIPExportError(ZIPReportError):
    """Package creation failed."""


class ZIPValidationError(ZIPReportError):
    """Generated or supplied archive failed validation."""


# ============================================================
# RESULT MODEL
# ============================================================

@dataclass
class ZIPReportResult:
    """Information about a generated ZIP report."""

    output_path: Path

    generated_at: str

    audit_id: str | None = None

    target: str | None = None

    included_files: list[str] = field(
        default_factory=list
    )

    dataset_counts: dict[str, int] = field(
        default_factory=dict
    )

    total_records: int = 0

    file_count: int = 0

    file_size_bytes: int = 0

    sha256: str = ""

    warnings: list[str] = field(
        default_factory=list
    )

    success: bool = True

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON-compatible result."""

        return {
            "success": self.success,
            "output_path": str(self.output_path),
            "generated_at": self.generated_at,
            "audit_id": self.audit_id,
            "target": self.target,
            "included_files": list(self.included_files),
            "dataset_counts": dict(self.dataset_counts),
            "total_records": self.total_records,
            "file_count": self.file_count,
            "file_size_bytes": self.file_size_bytes,
            "sha256": self.sha256,
            "warnings": list(self.warnings),
        }


# ============================================================
# GENERAL HELPERS
# ============================================================

def _utc_now() -> datetime:
    """Return the current UTC datetime."""

    return datetime.now(timezone.utc)


def _timestamp() -> str:
    """Return an ISO-8601 UTC timestamp."""

    return (
        _utc_now()
        .isoformat(timespec="seconds")
        .replace("+00:00", "Z")
    )


def _json_safe(value: Any) -> Any:
    """Convert supported Python objects into JSON-compatible values."""

    if value is None or isinstance(
        value,
        (str, int, bool),
    ):
        return value

    if isinstance(value, float):

        if (
            value != value
            or value in (
                float("inf"),
                float("-inf"),
            )
        ):
            return None

        return value

    if isinstance(value, Decimal):

        return (
            float(value)
            if value.is_finite()
            else str(value)
        )

    if isinstance(value, Enum):
        return _json_safe(value.value)

    if isinstance(value, (datetime, date)):
        return value.isoformat()

    if isinstance(value, Path):
        return value.as_posix()

    if hasattr(value, "model_dump"):

        return _json_safe(
            value.model_dump(mode="json")
        )

    if hasattr(value, "to_dict"):
        return _json_safe(value.to_dict())

    if is_dataclass(value) and not isinstance(value, type):

        return _json_safe(
            asdict(value)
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

    if hasattr(value, "item"):

        try:
            return _json_safe(value.item())

        except (TypeError, ValueError):
            pass

    raise ZIPDataError(
        f"Unsupported value type in export data: "
        f"{type(value).__name__}"
    )


def _json_bytes(value: Any) -> bytes:
    """Serialize data into UTF-8 JSON."""

    try:

        return (
            json.dumps(
                _json_safe(value),
                ensure_ascii=False,
                indent=2,
                sort_keys=True,
            )
            + "\n"
        ).encode("utf-8")

    except (TypeError, ValueError) as exc:

        raise ZIPDataError(
            f"Unable to serialize package data: {exc}"
        ) from exc


def _safe_archive_name(name: str) -> str:
    """Validate a relative ZIP archive member path."""

    if not isinstance(name, str) or not name.strip():

        raise ZIPDataError(
            "Archive member names must be non-empty strings."
        )

    normalized = name.replace("\\", "/")

    path = PurePosixPath(normalized)

    if (
        path.is_absolute()
        or normalized.startswith("/")
        or re.match(r"^[A-Za-z]:", normalized)
    ):

        raise ZIPDataError(
            f"Absolute archive path is not allowed: {name!r}"
        )

    if any(
        part in {"", ".", ".."}
        for part in path.parts
    ):

        raise ZIPDataError(
            f"Unsafe archive path: {name!r}"
        )

    if "\x00" in normalized:

        raise ZIPDataError(
            "Archive paths cannot contain NUL characters."
        )

    return path.as_posix()


def _safe_output_filename(filename: str) -> str:
    """Validate a plain ZIP output filename."""

    if (
        not isinstance(filename, str)
        or Path(filename).name != filename
    ):

        raise ZIPDataError(
            "output_filename must be a plain filename."
        )

    if (
        not filename.lower().endswith(".zip")
        or filename in {".", ".."}
    ):

        raise ZIPDataError(
            "output_filename must end with .zip."
        )

    return filename


# ============================================================
# DATASET NORMALIZATION
# ============================================================

def _normalise_datasets(
    datasets: Mapping[str, Any] | None,
    *,
    max_records: int,
) -> dict[str, list[dict[str, Any]]]:
    """Normalize canonical datasets without silently truncating records."""

    if datasets is None:
        return {}

    if not isinstance(datasets, Mapping):

        raise ZIPDataError(
            "datasets must be a mapping."
        )

    result: dict[str, list[dict[str, Any]]] = {}

    for name, values in datasets.items():

        dataset_name = str(name).strip()

        if (
            not dataset_name
            or not re.fullmatch(
                r"[A-Za-z0-9_.-]+",
                dataset_name,
            )
        ):

            raise ZIPDataError(
                f"Invalid dataset name: {name!r}"
            )

        if values is None:

            records = []

        elif isinstance(values, Mapping):

            records = [values]

        elif isinstance(values, (str, bytes, bytearray)):

            raise ZIPDataError(
                f"Dataset {dataset_name!r} must be "
                "a sequence of records."
            )

        else:

            try:
                records = list(values)

            except TypeError as exc:

                raise ZIPDataError(
                    f"Dataset {dataset_name!r} is not iterable."
                ) from exc

        if len(records) > max_records:

            raise ZIPDataError(
                f"Dataset {dataset_name!r} exceeds "
                f"the {max_records:,}-record limit."
            )

        clean: list[dict[str, Any]] = []

        for index, record in enumerate(records):

            if not isinstance(record, Mapping):

                raise ZIPDataError(
                    f"Record {index} in dataset "
                    f"{dataset_name!r} is not a mapping."
                )

            clean.append(
                _json_safe(dict(record))
            )

        result[dataset_name] = clean

    return result


def _extract_manager_data(
    data_manager: Any,
) -> dict[str, Any]:
    """Retrieve datasets from the existing DataManager."""

    if data_manager is None:

        raise ZIPDataError(
            "data_manager cannot be None."
        )

    if isinstance(data_manager, Mapping):
        return dict(data_manager)

    for method_name in (
        "export_all",
        "snapshot",
    ):

        method = getattr(
            data_manager,
            method_name,
            None,
        )

        if callable(method):

            value = method()

            if isinstance(value, Mapping):

                if (
                    method_name == "snapshot"
                    and isinstance(value.get("datasets"), Mapping)
                ):

                    return dict(value["datasets"])

                return dict(value)

    datasets = getattr(
        data_manager,
        "datasets",
        None,
    )

    if isinstance(datasets, Mapping):
        return dict(datasets)

    raise ZIPDataError(
        "Unable to obtain datasets from data_manager. "
        "Pass datasets explicitly."
    )


# ============================================================
# HASHING
# ============================================================

def _sha256_bytes(data: bytes) -> str:
    """Calculate SHA-256 for bytes."""

    return hashlib.sha256(data).hexdigest()


def _sha256_file(path: Path) -> str:
    """Calculate SHA-256 for a file using bounded memory."""

    digest = hashlib.sha256()

    with path.open("rb") as handle:

        for chunk in iter(
            lambda: handle.read(1024 * 1024),
            b"",
        ):

            digest.update(chunk)

    return digest.hexdigest()


# ============================================================
# CSV EXPORT
# ============================================================

def _csv_cell(value: Any) -> str:
    """
    Convert values to safe CSV cells.

    Nested structures are serialized as JSON.
    Formula-like values are prefixed to prevent
    spreadsheet formula execution.
    """

    if value is None:

        text = ""

    elif isinstance(value, (dict, list, tuple)):

        text = json.dumps(
            _json_safe(value),
            ensure_ascii=False,
            sort_keys=True,
        )

    elif isinstance(value, (datetime, date)):

        text = value.isoformat()

    else:

        text = str(value)

    if text.startswith(CSV_FORMULA_PREFIXES):

        text = "'" + text

    return text


def _dataset_csv(
    records: Sequence[Mapping[str, Any]],
) -> bytes:
    """Convert a dataset into UTF-8 CSV."""

    fieldnames: list[str] = []

    seen: set[str] = set()

    for record in records:

        for key in record:

            name = str(key)

            if name not in seen:

                seen.add(name)
                fieldnames.append(name)

    stream = io.StringIO(
        newline=""
    )

    writer = csv.DictWriter(
        stream,
        fieldnames=fieldnames,
        extrasaction="ignore",
        lineterminator="\n",
    )

    if fieldnames:

        writer.writeheader()

        for record in records:

            writer.writerow({
                key: _csv_cell(record.get(key))
                for key in fieldnames
            })

    return stream.getvalue().encode("utf-8-sig")


# ============================================================
# PACKAGE FILE COLLECTION
# ============================================================

def _add_bytes(
    entries: dict[str, bytes],
    archive_name: str,
    data: bytes,
) -> None:
    """Add a validated byte payload to the package."""

    safe_name = _safe_archive_name(
        archive_name
    )

    if safe_name in entries:

        raise ZIPDataError(
            f"Duplicate archive member path: {safe_name}"
        )

    if len(data) > MAX_FILE_SIZE:

        raise ZIPDataError(
            f"File {safe_name!r} exceeds "
            "the maximum permitted size."
        )

    entries[safe_name] = data


def _add_source_file(
    entries: dict[str, bytes],
    source: str | Path,
    archive_name: str,
) -> None:
    """Add an existing regular file to the package."""

    path = Path(source).expanduser()

    if not path.exists() or not path.is_file():

        raise ZIPDataError(
            f"Requested package file does not exist "
            f"or is not a file: {path}"
        )

    if path.is_symlink():

        raise ZIPDataError(
            f"Symbolic links are not allowed "
            f"in package inputs: {path}"
        )

    size = path.stat().st_size

    if size > MAX_FILE_SIZE:

        raise ZIPDataError(
            f"Requested file exceeds the maximum "
            f"permitted size: {path}"
        )

    try:

        resolved = path.resolve(
            strict=True
        )

    except OSError as exc:

        raise ZIPDataError(
            f"Unable to resolve requested file: {path}"
        ) from exc

    if not resolved.is_file():

        raise ZIPDataError(
            f"Requested path is not a regular file: {path}"
        )

    _add_bytes(
        entries,
        archive_name,
        resolved.read_bytes(),
    )


def _add_evidence_tree(
    entries: dict[str, bytes],
    audit_directory: str | Path,
    directories: Sequence[str],
) -> list[str]:
    """Add selected audit evidence directories safely."""

    root = Path(
        audit_directory
    ).expanduser().resolve(
        strict=True
    )

    if not root.is_dir():

        raise ZIPDataError(
            "audit_directory must be an existing directory."
        )

    added: list[str] = []

    for relative_directory in directories:

        safe_relative = _safe_archive_name(
            str(relative_directory)
        )

        source_directory = root.joinpath(
            *PurePosixPath(safe_relative).parts
        )

        if not source_directory.exists():
            continue

        if (
            source_directory.is_symlink()
            or not source_directory.is_dir()
        ):

            raise ZIPDataError(
                f"Evidence path is not a safe directory: "
                f"{source_directory}"
            )

        for path in sorted(
            source_directory.rglob("*")
        ):

            if path.is_symlink():

                raise ZIPDataError(
                    f"Symbolic link found in evidence tree: {path}"
                )

            if not path.is_file():
                continue

            resolved = path.resolve(
                strict=True
            )

            try:

                resolved.relative_to(root)

            except ValueError as exc:

                raise ZIPDataError(
                    f"Evidence file escapes audit directory: {path}"
                ) from exc

            archive_name = (
                PurePosixPath("evidence")
                / PurePosixPath(safe_relative)
                / path.relative_to(source_directory).as_posix()
            ).as_posix()

            _add_source_file(
                entries,
                resolved,
                archive_name,
            )

            added.append(
                archive_name
            )

    return added


# ============================================================
# PACKAGE MANIFEST
# ============================================================

def _manifest(
    metadata: Mapping[str, Any],
    entries: Mapping[str, bytes],
    dataset_counts: Mapping[str, int],
    generated_at: str,
) -> dict[str, Any]:
    """Build the package manifest and file checksums."""

    files = [
        {
            "path": name,
            "size_bytes": len(data),
            "sha256": _sha256_bytes(data),
        }
        for name, data in sorted(entries.items())
    ]

    return {
        "manifest_version": 1,
        "package_type": "seo_audit_export",
        "generator": {
            "module": MODULE_NAME,
            "version": REPORT_VERSION,
        },
        "generated_at": generated_at,
        "audit": {
            "audit_id": metadata.get("audit_id"),
            "target": metadata.get(
                "target",
                metadata.get(
                    "target_site",
                    metadata.get("site_url"),
                ),
            ),
            "normalized_site": metadata.get("normalized_site"),
            "status": metadata.get(
                "status",
                metadata.get("crawl_status"),
            ),
            "started_at": metadata.get("started_at"),
            "completed_at": metadata.get("completed_at"),
            "schema_version": metadata.get("schema_version"),
            "app_version": metadata.get("app_version"),
            "coverage": _json_safe(
                metadata.get("coverage", {})
            ),
        },
        "dataset_counts": dict(dataset_counts),
        "total_dataset_records": sum(
            dataset_counts.values()
        ),
        "file_count": len(files),
        "files": files,
        "integrity": {
            "algorithm": "sha256",
            "manifest_does_not_hash_itself": True,
        },
    }


# ============================================================
# MAIN ZIP GENERATOR
# ============================================================

def generate_zip_report(
    datasets: Mapping[str, Any] | None = None,
    output_dir: str | Path = DEFAULT_OUTPUT_DIRECTORY,
    *,
    data_manager: Any = None,
    metadata: Mapping[str, Any] | None = None,
    report_files: Mapping[str, str | Path] | None = None,
    additional_files: Mapping[str, str | Path] | None = None,
    include_datasets: bool = True,
    dataset_names: Sequence[str] | None = None,
    dataset_formats: Sequence[str] = ("json", "csv"),
    audit_directory: str | Path | None = None,
    include_evidence: bool = False,
    evidence_directories: Sequence[str] = DEFAULT_EVIDENCE_DIRECTORIES,
    output_filename: str = DEFAULT_OUTPUT_FILENAME,
    compression: str = "deflated",
    compression_level: int = 6,
    max_records: int = MAX_DATASET_RECORDS,
) -> ZIPReportResult:
    """
    Create a portable ZIP package of selected audit reports and data.

    Parameters
    ----------
    datasets:
        Canonical audit datasets.

    output_dir:
        Directory where the ZIP file is generated.

    data_manager:
        Existing DataManager. Used when datasets is not supplied.

    metadata:
        Audit ID, target, status, coverage and version information.

    report_files:
        Mapping of report labels to existing report paths.

        Example:
            {
                "pdf": "output/report.pdf",
                "word": "output/report.docx",
                "excel": "output/report.xlsx",
                "html": "output/dashboard.html",
            }

        Every supplied report file is required. Missing files
        cause the export to fail instead of being silently omitted.

    additional_files:
        Additional files keyed by their desired archive paths.

    include_datasets:
        Include canonical JSON/CSV datasets.

    dataset_names:
        Optional selection of datasets to include.

    dataset_formats:
        Supported values: "json" and "csv".

    audit_directory:
        Root of the saved audit evidence directory.

    include_evidence:
        Include selected screenshots, snapshots and extracted content.

    evidence_directories:
        Relative evidence directories to include.

    output_filename:
        ZIP filename.

    compression:
        stored, deflated, bzip2 or lzma.

    compression_level:
        Compression level from 0 to 9.

    max_records:
        Maximum accepted records per dataset.

    Returns
    -------
    ZIPReportResult
        Information about the generated archive.
    """

    LOGGER.info(
        "Starting ZIP report generation."
    )

    # --------------------------------------------------------
    # 1. Retrieve canonical datasets
    # --------------------------------------------------------

    if datasets is None and data_manager is not None:

        datasets = _extract_manager_data(
            data_manager
        )

    elif datasets is None:

        datasets = {}

    if metadata is not None and not isinstance(metadata, Mapping):

        raise ZIPDataError(
            "metadata must be a mapping."
        )

    clean_metadata = _json_safe(
        dict(metadata or {})
    )

    clean_datasets = _normalise_datasets(
        datasets,
        max_records=max_records,
    )

    # --------------------------------------------------------
    # 2. Select datasets
    # --------------------------------------------------------

    if dataset_names is not None:

        if isinstance(dataset_names, (str, bytes)):

            raise ZIPDataError(
                "dataset_names must be a sequence "
                "of dataset names."
            )

        requested = list(dataset_names)

        missing = sorted(
            set(requested) - set(clean_datasets)
        )

        if missing:

            raise ZIPDataError(
                "Requested datasets are unavailable: "
                + ", ".join(missing)
            )

        clean_datasets = {
            name: clean_datasets[name]
            for name in requested
        }

    # --------------------------------------------------------
    # 3. Validate export configuration
    # --------------------------------------------------------

    formats = tuple(
        str(item).lower().strip()
        for item in dataset_formats
    )

    if any(
        item not in {"json", "csv"}
        for item in formats
    ):

        raise ZIPDataError(
            "dataset_formats supports only 'json' and 'csv'."
        )

    if len(set(formats)) != len(formats):

        raise ZIPDataError(
            "dataset_formats contains duplicate formats."
        )

    if compression not in {
        "stored",
        "deflated",
        "bzip2",
        "lzma",
    }:

        raise ZIPDataError(
            "compression must be stored, deflated, "
            "bzip2 or lzma."
        )

    if (
        isinstance(compression_level, bool)
        or not isinstance(compression_level, int)
        or not 0 <= compression_level <= 9
    ):

        raise ZIPDataError(
            "compression_level must be an integer from 0 to 9."
        )

    filename = _safe_output_filename(
        output_filename
    )

    # --------------------------------------------------------
    # 4. Prepare output directory
    # --------------------------------------------------------

    destination_dir = Path(
        output_dir
    ).expanduser().resolve()

    try:

        destination_dir.mkdir(
            parents=True,
            exist_ok=True,
        )

    except OSError as exc:

        raise ZIPExportError(
            f"Unable to create ZIP output directory: {exc}"
        ) from exc

    output_path = destination_dir / filename

    if output_path.exists() and output_path.is_dir():

        raise ZIPExportError(
            f"ZIP output path is a directory: {output_path}"
        )

    # --------------------------------------------------------
    # 5. Collect package files
    # --------------------------------------------------------

    entries: dict[str, bytes] = {}

    warnings: list[str] = []

    generated_at = _timestamp()

    dataset_counts = {
        name: len(records)
        for name, records in clean_datasets.items()
    }

    # --------------------------------------------------------
    # 5A. Include selected report files
    # --------------------------------------------------------

    for label, source in (report_files or {}).items():

        safe_label = re.sub(
            r"[^A-Za-z0-9_.-]+",
            "_",
            str(label).strip(),
        ).strip("._")

        if not safe_label:

            raise ZIPDataError(
                f"Invalid report label: {label!r}"
            )

        source_path = Path(source)

        _add_source_file(
            entries,
            source_path,
            f"reports/{safe_label}{source_path.suffix.lower()}",
        )

    # --------------------------------------------------------
    # 5B. Include additional requested files
    # --------------------------------------------------------

    for archive_name, source in (additional_files or {}).items():

        _add_source_file(
            entries,
            source,
            archive_name,
        )

    # --------------------------------------------------------
    # 5C. Include machine-readable datasets
    # --------------------------------------------------------

    if include_datasets:

        for name, records in clean_datasets.items():

            for data_format in formats:

                archive_name = (
                    f"data/{name}.{data_format}"
                )

                if data_format == "json":

                    data = _json_bytes(
                        records
                    )

                else:

                    data = _dataset_csv(
                        records
                    )

                _add_bytes(
                    entries,
                    archive_name,
                    data,
                )

    # --------------------------------------------------------
    # 5D. Include optional audit evidence
    # --------------------------------------------------------

    if include_evidence:

        if audit_directory is None:

            raise ZIPDataError(
                "audit_directory is required "
                "when include_evidence=True."
            )

        evidence_added = _add_evidence_tree(
            entries,
            audit_directory,
            evidence_directories,
        )

        if not evidence_added:

            warnings.append(
                "No files were found in the selected evidence directories."
            )

    # --------------------------------------------------------
    # 6. Validate package contents
    # --------------------------------------------------------

    if not entries:

        raise ZIPDataError(
            "The ZIP package would be empty. "
            "Supply reports, datasets or evidence files."
        )

    total_size = sum(
        len(data)
        for data in entries.values()
    )

    if total_size > MAX_TOTAL_SIZE:

        raise ZIPDataError(
            f"Package input size exceeds "
            f"{MAX_TOTAL_SIZE:,} bytes."
        )

    # --------------------------------------------------------
    # 7. Create package manifest
    # --------------------------------------------------------

    manifest = _manifest(
        clean_metadata,
        entries,
        dataset_counts,
        generated_at,
    )

    manifest_bytes = _json_bytes(
        manifest
    )

    if len(manifest_bytes) > MAX_MANIFEST_SIZE:

        raise ZIPDataError(
            "Package manifest exceeds the maximum permitted size."
        )

    _add_bytes(
        entries,
        "manifest.json",
        manifest_bytes,
    )

    # --------------------------------------------------------
    # 8. Configure ZIP compression
    # --------------------------------------------------------

    compression_types = {
        "stored": zipfile.ZIP_STORED,
        "deflated": zipfile.ZIP_DEFLATED,
        "bzip2": zipfile.ZIP_BZIP2,
        "lzma": zipfile.ZIP_LZMA,
    }

    compression_type = compression_types[compression]

    # --------------------------------------------------------
    # 9. Write temporary ZIP and validate it
    # --------------------------------------------------------

    temporary_path: Path | None = None

    try:

        with tempfile.NamedTemporaryFile(
            prefix=".seo_audit_",
            suffix=".tmp.zip",
            dir=destination_dir,
            delete=False,
        ) as handle:

            temporary_path = Path(
                handle.name
            )

        with zipfile.ZipFile(
            temporary_path,
            mode="w",
            compression=compression_type,
            compresslevel=(
                compression_level
                if compression != "lzma"
                else None
            ),
            allowZip64=True,
        ) as archive:

            for archive_name, data in sorted(entries.items()):

                info = zipfile.ZipInfo(
                    archive_name
                )

                info.compress_type = compression_type

                info.external_attr = 0o100644 << 16

                info.create_system = 3

                archive.writestr(
                    info,
                    data,
                    compress_type=compression_type,
                    compresslevel=(
                        compression_level
                        if compression in {"deflated", "bzip2"}
                        else None
                    ),
                )

        # Verify the temporary archive before replacing
        # the destination file.
        verify_zip_report(
            temporary_path
        )

        # Atomic replacement.
        os.replace(
            temporary_path,
            output_path,
        )

        temporary_path = None

    except ZIPReportError:
        raise

    except (
        OSError,
        zipfile.BadZipFile,
        RuntimeError,
        ValueError,
    ) as exc:

        raise ZIPExportError(
            f"Unable to create ZIP package: {exc}"
        ) from exc

    finally:

        if temporary_path is not None:

            temporary_path.unlink(
                missing_ok=True
            )

    # --------------------------------------------------------
    # 10. Return generation result
    # --------------------------------------------------------

    file_size = output_path.stat().st_size

    result = ZIPReportResult(
        output_path=output_path,
        generated_at=generated_at,
        audit_id=(
            str(clean_metadata.get("audit_id"))
            if clean_metadata.get("audit_id") is not None
            else None
        ),
        target=(
            str(
                clean_metadata.get(
                    "target",
                    clean_metadata.get(
                        "target_site",
                        clean_metadata.get("site_url"),
                    ),
                )
            )
            if clean_metadata.get(
                "target",
                clean_metadata.get(
                    "target_site",
                    clean_metadata.get("site_url"),
                ),
            ) is not None
            else None
        ),
        included_files=sorted(entries),
        dataset_counts=dataset_counts,
        total_records=sum(dataset_counts.values()),
        file_count=len(entries),
        file_size_bytes=file_size,
        sha256=_sha256_file(output_path),
        warnings=warnings,
        success=True,
    )

    LOGGER.info(
        "ZIP report generated successfully: %s",
        output_path,
    )

    return result


# ============================================================
# ZIP VALIDATION
# ============================================================

def verify_zip_report(
    archive_path: str | Path,
) -> dict[str, Any]:
    """
    Validate ZIP structure, manifest, file inventory and checksums.

    Returns a validation summary when all checks pass.
    Raises ZIPValidationError when validation fails.
    """

    try:

        path = Path(
            archive_path
        ).expanduser().resolve(
            strict=True
        )

    except OSError as exc:

        raise ZIPValidationError(
            f"Archive does not exist: {archive_path}"
        ) from exc

    if not path.is_file() or path.stat().st_size == 0:

        raise ZIPValidationError(
            "Archive does not exist or is empty."
        )

    try:

        with zipfile.ZipFile(
            path,
            "r",
        ) as archive:

            # Verify CRC for every member.
            bad_member = archive.testzip()

            if bad_member is not None:

                raise ZIPValidationError(
                    f"Corrupt ZIP member: {bad_member}"
                )

            names = archive.namelist()

            if len(names) != len(set(names)):

                raise ZIPValidationError(
                    "Archive contains duplicate member names."
                )

            for name in names:

                _safe_archive_name(name)

            if "manifest.json" not in names:

                raise ZIPValidationError(
                    "manifest.json is missing from the archive."
                )

            manifest_info = archive.getinfo(
                "manifest.json"
            )

            if manifest_info.file_size > MAX_MANIFEST_SIZE:

                raise ZIPValidationError(
                    "Manifest exceeds the maximum permitted size."
                )

            manifest = json.loads(
                archive.read(
                    "manifest.json"
                ).decode("utf-8")
            )

            if manifest.get("package_type") != "seo_audit_export":

                raise ZIPValidationError(
                    "Unrecognized ZIP package type."
                )

            expected = manifest.get(
                "files"
            )

            if not isinstance(expected, list):

                raise ZIPValidationError(
                    "Manifest file inventory is invalid."
                )

            expected_names = set()

            for item in expected:

                if (
                    not isinstance(item, Mapping)
                    or not isinstance(item.get("path"), str)
                ):

                    raise ZIPValidationError(
                        "Manifest contains an invalid file entry."
                    )

                member = _safe_archive_name(
                    item["path"]
                )

                expected_names.add(
                    member
                )

                if member not in names:

                    raise ZIPValidationError(
                        f"Manifest file is missing: {member}"
                    )

                data = archive.read(
                    member
                )

                if len(data) != item.get("size_bytes"):

                    raise ZIPValidationError(
                        f"File size mismatch: {member}"
                    )

                if _sha256_bytes(data) != item.get("sha256"):

                    raise ZIPValidationError(
                        f"SHA-256 mismatch: {member}"
                    )

            actual_names = (
                set(names) - {"manifest.json"}
            )

            if actual_names != expected_names:

                raise ZIPValidationError(
                    "Archive contents do not match "
                    "the manifest inventory."
                )

            return {
                "valid": True,
                "archive_path": str(path),
                "file_count": len(names),
                "payload_file_count": len(expected_names),
                "audit_id": manifest.get(
                    "audit",
                    {},
                ).get("audit_id"),
                "target": manifest.get(
                    "audit",
                    {},
                ).get("target"),
                "dataset_counts": manifest.get(
                    "dataset_counts",
                    {},
                ),
                "total_dataset_records": manifest.get(
                    "total_dataset_records",
                    0,
                ),
            }

    except ZIPValidationError:
        raise

    except (
        OSError,
        zipfile.BadZipFile,
        UnicodeDecodeError,
        json.JSONDecodeError,
        KeyError,
        TypeError,
    ) as exc:

        raise ZIPValidationError(
            f"Unable to validate ZIP package: {exc}"
        ) from exc


# ============================================================
# DATA MANAGER CONVENIENCE FUNCTION
# ============================================================

def generate_zip_report_from_manager(
    data_manager: Any,
    output_dir: str | Path = DEFAULT_OUTPUT_DIRECTORY,
    **kwargs: Any,
) -> ZIPReportResult:
    """Generate a ZIP package from the existing DataManager."""

    return generate_zip_report(
        data_manager=data_manager,
        output_dir=output_dir,
        **kwargs,
    )


# ============================================================
# COMPATIBILITY ALIAS
# ============================================================

create_zip_report = generate_zip_report


# ============================================================
# PUBLIC EXPORTS
# ============================================================

__all__ = [
    "MODULE_NAME",
    "REPORT_VERSION",
    "DEFAULT_DATASETS",
    "ZIPReportError",
    "ZIPDataError",
    "ZIPExportError",
    "ZIPValidationError",
    "ZIPReportResult",
    "generate_zip_report",
    "generate_zip_report_from_manager",
    "create_zip_report",
    "verify_zip_report",
]
