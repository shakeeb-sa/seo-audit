
"""
SEO Auditor - Export API Routes.

Responsibilities:
- Create audit-specific CSV, XLSX and ZIP exports.
- Reserve DOCX and PDF export formats for Phase 7 reporting modules.
- List previously generated exports.
- Retrieve export status and metadata.
- Download generated export files.
- Maintain an export manifest inside each audit.
- Enforce audit isolation and safe file paths.

Storage:
- AuditArchive resolves audit directories.
- SQLiteStore reads canonical audit records.
- Export artifacts are stored in the audit's exports directory.
- Export metadata is stored in exports_manifest.json.

Python: 3.11+
"""

from __future__ import annotations

import csv
import io
import json
import logging
import re
import uuid
import zipfile

from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping

from fastapi import (
    APIRouter,
    HTTPException,
    Query,
    Request,
)
from fastapi.responses import FileResponse
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill
from openpyxl.utils import get_column_letter
from pydantic import BaseModel, ConfigDict, Field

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

DEFAULT_PAGE_SIZE = 50
MAX_PAGE_SIZE = 500

EXPORT_FORMATS = frozenset({
    "csv",
    "xlsx",
    "zip",
    "docx",
    "pdf",
})

SUPPORTED_FORMATS_NOW = frozenset({
    "csv",
    "xlsx",
    "zip",
})

DATASET_TABLES: dict[str, str] = {
    "pages": "pages",
    "links": "links",
    "resources": "resources",
    "images": "images",
    "structured_data": "structured_data",
    "findings": "findings",
    "diagnostics": "diagnostics",
}

EXPORT_CONTENT_TYPES = {
    "csv": "text/csv; charset=utf-8",
    "xlsx": (
        "application/vnd.openxmlformats-officedocument."
        "spreadsheetml.sheet"
    ),
    "zip": "application/zip",
    "docx": (
        "application/vnd.openxmlformats-officedocument."
        "wordprocessingml.document"
    ),
    "pdf": "application/pdf",
}

EXPORT_MANIFEST_NAME = "exports_manifest.json"

MAX_EXPORT_RECORDS = 100000
MAX_EXCEL_ROWS = 1048575
MAX_EXCEL_COLUMNS = 16384
MAX_CELL_LENGTH = 32767


# ============================================================
# ROUTER
# ============================================================

router = APIRouter(
    prefix="/audits/{audit_id}/exports",
    tags=["Exports"],
)


# ============================================================
# REQUEST MODELS
# ============================================================

class ExportCreateRequest(BaseModel):
    """Request body for creating an audit export."""

    model_config = ConfigDict(
        extra="forbid",
    )

    format: str = Field(
        min_length=1,
        max_length=20,
        description="Export format: csv, xlsx, zip, docx or pdf.",
    )

    datasets: list[str] = Field(
        default_factory=lambda: list(DATASET_TABLES),
        min_length=1,
        max_length=len(DATASET_TABLES),
        description="Datasets to include in the export.",
    )

    include_empty_datasets: bool = Field(
        default=False,
        description="Include datasets that contain no records.",
    )


# ============================================================
# VALIDATION
# ============================================================

def _utc_now() -> str:
    """Return a timezone-aware UTC timestamp."""

    return datetime.now(
        timezone.utc
    ).isoformat()


def _validate_audit_id(audit_id: str) -> str:
    """Validate an audit identifier."""

    if not isinstance(audit_id, str):
        raise HTTPException(
            status_code=422,
            detail="audit_id must be a string.",
        )

    normalized = audit_id.strip()

    if (
        not normalized
        or len(normalized) > 128
        or not all(
            character.isalnum()
            or character in "._-"
            for character in normalized
        )
    ):
        raise HTTPException(
            status_code=422,
            detail="Invalid audit identifier.",
        )

    return normalized


def _validate_export_id(export_id: str) -> str:
    """Validate a generated export identifier."""

    try:
        return uuid.UUID(hex=export_id).hex

    except (ValueError, AttributeError, TypeError) as exc:

        raise HTTPException(
            status_code=422,
            detail="Invalid export identifier.",
        ) from exc


def _validate_pagination(
    limit: int,
    offset: int,
) -> tuple[int, int]:
    """Validate export-list pagination."""

    if (
        isinstance(limit, bool)
        or not isinstance(limit, int)
        or not 1 <= limit <= MAX_PAGE_SIZE
    ):
        raise HTTPException(
            status_code=422,
            detail=f"limit must be between 1 and {MAX_PAGE_SIZE}.",
        )

    if (
        isinstance(offset, bool)
        or not isinstance(offset, int)
        or offset < 0
    ):
        raise HTTPException(
            status_code=422,
            detail="offset must be a non-negative integer.",
        )

    return limit, offset


def _validate_datasets(
    datasets: list[str],
) -> list[str]:
    """Validate and normalize requested datasets."""

    if not datasets:
        raise HTTPException(
            status_code=422,
            detail="At least one dataset must be selected.",
        )

    normalized: list[str] = []

    for dataset in datasets:

        name = dataset.strip().lower()

        if name not in DATASET_TABLES:
            raise HTTPException(
                status_code=422,
                detail=(
                    f"Unsupported dataset '{name}'. "
                    f"Allowed datasets: "
                    f"{', '.join(DATASET_TABLES)}."
                ),
            )

        if name not in normalized:
            normalized.append(name)

    return normalized


# ============================================================
# APPLICATION ARCHIVE
# ============================================================

def _get_archive(request: Request) -> AuditArchive:
    """Return the application's audit archive."""

    archive = getattr(
        request.app.state,
        "archive",
        None,
    )

    if not isinstance(archive, AuditArchive):
        raise HTTPException(
            status_code=503,
            detail="The audit archive is unavailable.",
        )

    return archive


def _open_audit(
    archive: AuditArchive,
    audit_id: str,
):
    """Resolve an audit archive entry."""

    try:

        return archive.open_audit(
            audit_id
        )

    except AuditNotFoundError as exc:

        raise HTTPException(
            status_code=404,
            detail=f"Audit '{audit_id}' was not found.",
        ) from exc

    except InvalidAuditError as exc:

        raise HTTPException(
            status_code=404,
            detail="The requested audit is invalid.",
        ) from exc

    except AuditArchiveError as exc:

        LOGGER.exception(
            "Unable to open audit %s.",
            audit_id,
        )

        raise HTTPException(
            status_code=500,
            detail="Unable to access the audit archive.",
        ) from exc


# ============================================================
# EXPORT MANIFEST
# ============================================================

def _manifest_path(exports_directory: Path) -> Path:
    """Return the audit-specific export manifest path."""

    return exports_directory / EXPORT_MANIFEST_NAME


def _read_manifest(
    exports_directory: Path,
) -> list[dict[str, Any]]:
    """Read existing export records."""

    path = _manifest_path(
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

        if not isinstance(data, list):
            raise ValueError(
                "Export manifest must contain a list."
            )

        return [
            item
            for item in data
            if isinstance(item, dict)
        ]

    except (OSError, json.JSONDecodeError, ValueError) as exc:

        LOGGER.exception(
            "Unable to read export manifest."
        )

        raise HTTPException(
            status_code=500,
            detail="The export manifest is unavailable or invalid.",
        ) from exc


def _write_manifest(
    exports_directory: Path,
    records: list[dict[str, Any]],
) -> None:
    """Atomically save export metadata."""

    exports_directory.mkdir(
        parents=True,
        exist_ok=True,
    )

    destination = _manifest_path(
        exports_directory
    )

    temporary = destination.with_name(
        destination.name + ".tmp"
    )

    try:

        temporary.write_text(
            json.dumps(
                records,
                ensure_ascii=False,
                indent=2,
                default=str,
            ),
            encoding="utf-8",
        )

        temporary.replace(
            destination
        )

    except OSError as exc:

        temporary.unlink(
            missing_ok=True
        )

        LOGGER.exception(
            "Unable to save export manifest."
        )

        raise HTTPException(
            status_code=500,
            detail="Unable to save export metadata.",
        ) from exc


# ============================================================
# DATASET RETRIEVAL
# ============================================================

def _quote_identifier(name: str) -> str:
    """Quote a trusted SQLite identifier."""

    return '"' + name.replace('"', '""') + '"'


def _table_exists(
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


def _load_dataset(
    store: Any,
    dataset_name: str,
) -> list[dict[str, Any]]:
    """
    Load all records for one dataset.

    Dataset table names come only from DATASET_TABLES.
    Every query is isolated by audit_id.
    """

    table = DATASET_TABLES[dataset_name]

    if not _table_exists(
        store,
        table,
    ):
        return []

    columns = store.fetchall(
        f"PRAGMA table_info({_quote_identifier(table)})"
    )

    available = {
        str(column["name"])
        for column in columns
    }

    if "audit_id" not in available:
        raise RuntimeError(
            f"Dataset table '{table}' has no audit_id column."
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
            store._audit_id if hasattr(store, "_audit_id") else "",
            MAX_EXPORT_RECORDS + 1,
        ),
    )

    return [
        dict(row)
        for row in rows
    ]


def _load_audit_datasets(
    archive: AuditArchive,
    audit_id: str,
    dataset_names: list[str],
    include_empty: bool,
) -> dict[str, list[dict[str, Any]]]:
    """Load the selected audit datasets."""

    try:

        with archive.open_store(
            audit_id,
            readonly=True,
        ) as store:

            result: dict[str, list[dict[str, Any]]] = {}

            for dataset_name in dataset_names:

                table = DATASET_TABLES[dataset_name]

                if not _table_exists(
                    store,
                    table,
                ):
                    if include_empty:
                        result[dataset_name] = []
                    continue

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
                        MAX_EXPORT_RECORDS + 1,
                    ),
                )

                if len(rows) > MAX_EXPORT_RECORDS:
                    raise HTTPException(
                        status_code=413,
                        detail=(
                            f"Dataset '{dataset_name}' exceeds "
                            f"the export limit of {MAX_EXPORT_RECORDS} records."
                        ),
                    )

                records = [
                    dict(row)
                    for row in rows
                ]

                if records or include_empty:
                    result[dataset_name] = records

            return result

    except HTTPException:
        raise

    except (AuditNotFoundError, InvalidAuditError):
        raise

    except Exception as exc:

        LOGGER.exception(
            "Unable to load export datasets for audit %s.",
            audit_id,
        )

        raise HTTPException(
            status_code=500,
            detail="Unable to read audit datasets.",
        ) from exc


# ============================================================
# DATA NORMALIZATION
# ============================================================

def _json_value(value: Any) -> Any:
    """Convert values into JSON-compatible representations."""

    if isinstance(value, bytes):
        return value.decode(
            "utf-8",
            errors="replace",
        )

    if isinstance(value, Path):
        return str(value)

    if isinstance(value, (str, int, float, bool)) or value is None:
        return value

    return str(value)


def _cell_value(value: Any) -> Any:
    """Normalize values for spreadsheet and CSV output."""

    if isinstance(value, (dict, list, tuple)):
        value = json.dumps(
            value,
            ensure_ascii=False,
            default=str,
        )

    if isinstance(value, bytes):
        value = value.decode(
            "utf-8",
            errors="replace",
        )

    if value is None:
        return ""

    if isinstance(value, str):

        # Prevent spreadsheet formula injection.
        if value.lstrip().startswith(
            ("=", "+", "-", "@")
        ):
            value = "'" + value

        return value[:MAX_CELL_LENGTH]

    return value


def _csv_bytes(
    records: list[dict[str, Any]],
) -> bytes:
    """Serialize records into UTF-8 CSV."""

    if not records:
        return b""

    fieldnames: list[str] = []

    for record in records:
        for key in record:
            if key not in fieldnames:
                fieldnames.append(key)

    buffer = io.StringIO(
        newline=""
    )

    writer = csv.DictWriter(
        buffer,
        fieldnames=fieldnames,
        extrasaction="ignore",
    )

    writer.writeheader()

    for record in records:

        writer.writerow({
            key: _cell_value(
                record.get(key)
            )
            for key in fieldnames
        })

    return (
        "\ufeff" + buffer.getvalue()
    ).encode("utf-8")


# ============================================================
# CSV EXPORT
# ============================================================

def _generate_csv(
    datasets: Mapping[str, list[dict[str, Any]]],
    destination: Path,
) -> None:
    """Generate one combined CSV containing selected datasets."""

    combined: list[dict[str, Any]] = []

    for dataset_name, records in datasets.items():

        for record in records:

            combined.append({
                "dataset": dataset_name,
                **record,
            })

    destination.write_bytes(
        _csv_bytes(combined)
    )


# ============================================================
# EXCEL EXPORT
# ============================================================

def _safe_sheet_name(
    name: str,
    used: set[str],
) -> str:
    """Create a valid unique Excel worksheet name."""

    cleaned = re.sub(
        r"[\[\]:*?/\\]",
        "_",
        name,
    ).strip("' ")

    if not cleaned:
        cleaned = "Dataset"

    base = cleaned[:31]
    candidate = base
    counter = 2

    while candidate.casefold() in used:

        suffix = f"_{counter}"

        candidate = (
            base[:31 - len(suffix)]
            + suffix
        )

        counter += 1

    used.add(
        candidate.casefold()
    )

    return candidate


def _generate_xlsx(
    datasets: Mapping[str, list[dict[str, Any]]],
    destination: Path,
    metadata: Mapping[str, Any],
) -> None:
    """Generate a multi-sheet Excel workbook."""

    workbook = Workbook()

    summary = workbook.active
    summary.title = "Export Summary"

    summary.append([
        "SEO Auditor Export",
    ])

    summary.append([
        "Audit ID",
        metadata.get("audit_id", ""),
    ])

    summary.append([
        "Target",
        metadata.get("target", ""),
    ])

    summary.append([
        "Generated At",
        metadata.get("created_at", ""),
    ])

    summary.append([
        "Dataset",
        "Record Count",
    ])

    for dataset_name, records in datasets.items():
        summary.append([
            dataset_name,
            len(records),
        ])

    header_fill = PatternFill(
        fill_type="solid",
        fgColor="17365D",
    )

    header_font = Font(
        bold=True,
        color="FFFFFF",
    )

    for cell in summary[1]:
        cell.fill = header_fill
        cell.font = header_font

    used_names = {
        "export summary",
    }

    for dataset_name, records in datasets.items():

        if not records:
            continue

        headers: list[str] = []

        for record in records:
            for key in record:
                if key not in headers:
                    headers.append(key)

        if len(headers) > MAX_EXCEL_COLUMNS:
            raise HTTPException(
                status_code=413,
                detail=(
                    f"Dataset '{dataset_name}' exceeds "
                    "Excel's column limit."
                ),
            )

        if len(records) > MAX_EXCEL_ROWS:
            raise HTTPException(
                status_code=413,
                detail=(
                    f"Dataset '{dataset_name}' exceeds "
                    "Excel's row limit."
                ),
            )

        sheet = workbook.create_sheet(
            _safe_sheet_name(
                dataset_name,
                used_names,
            )
        )

        sheet.append(headers)

        for cell in sheet[1]:
            cell.fill = header_fill
            cell.font = header_font

        for record in records:

            sheet.append([
                _cell_value(
                    record.get(header)
                )
                for header in headers
            ])

        sheet.freeze_panes = "A2"
        sheet.auto_filter.ref = sheet.dimensions

        for index, header in enumerate(
            headers,
            start=1,
        ):

            sheet.column_dimensions[
                get_column_letter(index)
            ].width = min(
                max(len(str(header)) + 3, 14),
                40,
            )

    summary.freeze_panes = "A5"

    for column in ("A", "B"):
        summary.column_dimensions[column].width = 28

    workbook.save(
        destination
    )

    workbook.close()


# ============================================================
# ZIP EXPORT
# ============================================================

def _generate_zip(
    datasets: Mapping[str, list[dict[str, Any]]],
    destination: Path,
    export_metadata: Mapping[str, Any],
) -> None:
    """Package CSV datasets and a machine-readable manifest."""

    manifest = {
        **dict(export_metadata),
        "datasets": {
            name: {
                "record_count": len(records),
                "file": f"{name}.csv",
            }
            for name, records in datasets.items()
        },
    }

    with zipfile.ZipFile(
        destination,
        mode="w",
        compression=zipfile.ZIP_DEFLATED,
        compresslevel=6,
    ) as archive:

        for dataset_name, records in datasets.items():

            archive.writestr(
                f"data/{dataset_name}.csv",
                _csv_bytes(records),
            )

        archive.writestr(
            "manifest.json",
            json.dumps(
                manifest,
                ensure_ascii=False,
                indent=2,
                default=str,
            ),
        )


# ============================================================
# EXPORT FORMAT DISPATCH
# ============================================================

def _generate_export(
    export_format: str,
    datasets: Mapping[str, list[dict[str, Any]]],
    destination: Path,
    metadata: Mapping[str, Any],
) -> None:
    """Generate the requested export format."""

    if export_format == "csv":

        _generate_csv(
            datasets,
            destination,
        )

        return

    if export_format == "xlsx":

        _generate_xlsx(
            datasets,
            destination,
            metadata,
        )

        return

    if export_format == "zip":

        _generate_zip(
            datasets,
            destination,
            metadata,
        )

        return

    if export_format in {"docx", "pdf"}:

        raise HTTPException(
            status_code=501,
            detail=(
                f"{export_format.upper()} generation will be enabled "
                "when its Phase 7 reporting module is implemented."
            ),
        )

    raise HTTPException(
        status_code=422,
        detail="Unsupported export format.",
    )


# ============================================================
# CREATE EXPORT
# ============================================================

@router.post(
    "",
    name="create_export",
    summary="Create an audit export",
    status_code=201,
)
def create_export(
    audit_id: str,
    payload: ExportCreateRequest,
    request: Request,
) -> dict[str, Any]:
    """
    Generate an export synchronously.

    Supported formats at this stage:
    - CSV
    - XLSX
    - ZIP

    DOCX and PDF are reserved for Phase 7.
    """

    normalized_id = _validate_audit_id(
        audit_id
    )

    export_format = payload.format.strip().lower()

    if export_format not in EXPORT_FORMATS:
        raise HTTPException(
            status_code=422,
            detail=(
                f"Unsupported export format. "
                f"Allowed formats: {', '.join(sorted(EXPORT_FORMATS))}."
            ),
        )

    if export_format not in SUPPORTED_FORMATS_NOW:
        raise HTTPException(
            status_code=501,
            detail=(
                f"{export_format.upper()} export is not available yet. "
                "It will be enabled during Phase 7."
            ),
        )

    datasets_requested = _validate_datasets(
        payload.datasets
    )

    archive = _get_archive(request)

    entry = _open_audit(
        archive,
        normalized_id,
    )

    exports_directory = entry.exports_path

    try:

        exports_directory.mkdir(
            parents=True,
            exist_ok=True,
        )

    except OSError as exc:

        raise HTTPException(
            status_code=500,
            detail="Unable to create the audit export directory.",
        ) from exc

    export_id = uuid.uuid4().hex

    created_at = _utc_now()

    extension = export_format

    file_name = (
        f"seo-audit-{export_id}.{extension}"
    )

    destination = exports_directory / file_name

    datasets = _load_audit_datasets(
        archive,
        normalized_id,
        datasets_requested,
        payload.include_empty_datasets,
    )

    if not datasets:
        raise HTTPException(
            status_code=422,
            detail="No requested datasets are available for export.",
        )

    record_counts = {
        name: len(records)
        for name, records in datasets.items()
    }

    metadata = {
        "export_id": export_id,
        "audit_id": normalized_id,
        "target": entry.target,
        "format": export_format,
        "created_at": created_at,
        "status": "completed",
    }

    try:

        _generate_export(
            export_format,
            datasets,
            destination,
            metadata,
        )

        if (
            not destination.is_file()
            or destination.stat().st_size == 0
        ):
            raise RuntimeError(
                "Export generation did not produce a valid file."
            )

        export_record = {
            **metadata,
            "file_name": file_name,
            "file_size_bytes": destination.stat().st_size,
            "datasets": list(datasets),
            "record_counts": record_counts,
            "download_path": (
                f"/api/audits/{normalized_id}/exports/"
                f"{export_id}/download"
            ),
            "completed_at": _utc_now(),
        }

        records = _read_manifest(
            exports_directory
        )

        records.insert(
            0,
            export_record,
        )

        _write_manifest(
            exports_directory,
            records,
        )

        return {
            "message": "Export created successfully.",
            "export": export_record,
        }

    except HTTPException:
        destination.unlink(
            missing_ok=True
        )
        raise

    except Exception as exc:

        destination.unlink(
            missing_ok=True
        )

        LOGGER.exception(
            "Export generation failed for audit %s.",
            normalized_id,
        )

        raise HTTPException(
            status_code=500,
            detail="Export generation failed.",
        ) from exc


# ============================================================
# LIST EXPORTS
# ============================================================

@router.get(
    "",
    name="list_exports",
    summary="List audit exports",
)
def list_exports(
    audit_id: str,
    request: Request,
    limit: int = Query(
        default=DEFAULT_PAGE_SIZE,
        ge=1,
        le=MAX_PAGE_SIZE,
    ),
    offset: int = Query(
        default=0,
        ge=0,
    ),
) -> dict[str, Any]:
    """List export records belonging to one audit."""

    normalized_id = _validate_audit_id(
        audit_id
    )

    limit, offset = _validate_pagination(
        limit,
        offset,
    )

    entry = _open_audit(
        _get_archive(request),
        normalized_id,
    )

    records = _read_manifest(
        entry.exports_path
    )

    total = len(records)

    items = records[
        offset:offset + limit
    ]

    return {
        "audit_id": normalized_id,
        "items": items,
        "total": total,
        "limit": limit,
        "offset": offset,
        "has_more": offset + len(items) < total,
    }


# ============================================================
# GET EXPORT STATUS
# ============================================================

@router.get(
    "/{export_id}",
    name="get_export_status",
    summary="Retrieve export status",
)
def get_export_status(
    audit_id: str,
    export_id: str,
    request: Request,
) -> dict[str, Any]:
    """Retrieve the status and metadata of one export."""

    normalized_id = _validate_audit_id(
        audit_id
    )

    normalized_export_id = _validate_export_id(
        export_id
    )

    entry = _open_audit(
        _get_archive(request),
        normalized_id,
    )

    records = _read_manifest(
        entry.exports_path
    )

    export_record = next(
        (
            record
            for record in records
            if record.get("export_id") == normalized_export_id
        ),
        None,
    )

    if export_record is None:
        raise HTTPException(
            status_code=404,
            detail="Export was not found.",
        )

    return {
        "audit_id": normalized_id,
        "export": export_record,
    }


# ============================================================
# DOWNLOAD EXPORT
# ============================================================

@router.get(
    "/{export_id}/download",
    name="download_export",
    summary="Download a generated export",
)
def download_export(
    audit_id: str,
    export_id: str,
    request: Request,
) -> FileResponse:
    """Download a generated export belonging to one audit."""

    normalized_id = _validate_audit_id(
        audit_id
    )

    normalized_export_id = _validate_export_id(
        export_id
    )

    entry = _open_audit(
        _get_archive(request),
        normalized_id,
    )

    records = _read_manifest(
        entry.exports_path
    )

    export_record = next(
        (
            record
            for record in records
            if record.get("export_id") == normalized_export_id
        ),
        None,
    )

    if export_record is None:
        raise HTTPException(
            status_code=404,
            detail="Export was not found.",
        )

    file_name = export_record.get(
        "file_name",
        "",
    )

    expected_name = (
        f"seo-audit-{normalized_export_id}."
        f"{export_record.get('format', '')}"
    )

    if file_name != expected_name:
        raise HTTPException(
            status_code=400,
            detail="Invalid export file reference.",
        )

    file_path = (
        entry.exports_path / expected_name
    ).resolve()

    try:

        file_path.relative_to(
            entry.exports_path.resolve()
        )

    except ValueError as exc:

        raise HTTPException(
            status_code=400,
            detail="Invalid export file path.",
        ) from exc

    if not file_path.is_file():
        raise HTTPException(
            status_code=404,
            detail="The generated export file is missing.",
        )

    return FileResponse(
        path=file_path,
        filename=expected_name,
        media_type=EXPORT_CONTENT_TYPES.get(
            export_record.get("format"),
            "application/octet-stream",
        ),
    )


# ============================================================
# PUBLIC EXPORTS
# ============================================================

__all__ = [
    "router",
    "ExportCreateRequest",
    "create_export",
    "list_exports",
    "get_export_status",
    "download_export",
]
