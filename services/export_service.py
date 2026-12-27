
"""
SEO Auditor - Export Service.

Coordinates audit report generation, export jobs, status tracking,
temporary output, atomic final-file replacement and ZIP packaging.

Supported formats:
    csv
    xlsx
    html
    zip

DOCX and PDF are reserved for their dedicated report generators.
They fail explicitly when those generators are not installed.

All report datasets are obtained through the injected QueryService.
"""

from __future__ import annotations

import csv
import json
import os
import re
import shutil
import threading
import zipfile

from concurrent.futures import Future, ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping
from uuid import uuid4

# ============================================================
# CONSTANTS
# ============================================================

SUPPORTED_FORMATS = frozenset({
    "csv",
    "xlsx",
    "html",
    "zip",
})

RESERVED_FORMATS = frozenset({
    "docx",
    "pdf",
})

DATASET_METHODS = {
    "pages": "list_pages",
    "findings": "list_findings",
    "links": "list_links",
    "resources": "list_resources",
    "diagnostics": "list_diagnostics",
}

DEFAULT_PAGE_SIZE = 500
MAX_EXPORT_RECORDS = 100_000
MAX_EXPORT_WORKERS = 2

EXPORT_FORMAT_EXTENSIONS = {
    "csv": ".csv",
    "xlsx": ".xlsx",
    "html": ".html",
    "zip": ".zip",
}

# ============================================================
# EXCEPTIONS
# ============================================================

class ExportServiceError(Exception):
    """Base exception for export service operations."""

class ExportConfigurationError(ExportServiceError):
    """Raised when an export request is invalid."""

class ExportNotFoundError(ExportServiceError):
    """Raised when an export job cannot be found."""

class ExportCancelledError(ExportServiceError):
    """Raised when an export is cancelled."""

class ExportGenerationError(ExportServiceError):
    """Raised when an export generator fails."""

# ============================================================
# GENERAL HELPERS
# ============================================================

def _utc_now() -> str:
    """Return the current UTC timestamp."""

    return datetime.now(
        timezone.utc
    ).isoformat()

def _safe_filename(value: str) -> str:
    """Convert a value into a safe filename component."""

    result = re.sub(
        r"[^A-Za-z0-9._-]+",
        "_",
        str(value).strip(),
    )

    result = result.strip("._-")

    if not result:
        return "audit"

    return result[:100]

def _json_safe(value: Any) -> Any:
    """Convert common application values into JSON-compatible values."""

    if value is None:
        return None

    if isinstance(value, (str, int, float, bool)):
        return value

    if isinstance(value, Path):
        return str(value)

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

    if hasattr(value, "model_dump"):
        return _json_safe(
            value.model_dump(mode="json")
        )

    if hasattr(value, "to_dict"):
        return _json_safe(
            value.to_dict()
        )

    if hasattr(value, "isoformat"):
        try:
            return value.isoformat()
        except (TypeError, ValueError):
            pass

    return str(value)

def _normalize_records(
    records: Any,
) -> list[dict[str, Any]]:
    """Normalize repository/query results into dictionaries."""

    if records is None:
        return []

    if isinstance(records, Mapping):

        if isinstance(records.get("results"), list):
            records = records["results"]

        else:
            records = [records]

    if not isinstance(records, (list, tuple)):
        records = list(records)

    normalized = []

    for record in records:

        if isinstance(record, Mapping):
            item = dict(record)

        elif hasattr(record, "model_dump"):
            item = record.model_dump(mode="json")

        elif hasattr(record, "to_dict"):
            item = record.to_dict()

        elif hasattr(record, "__dict__"):
            item = vars(record)

        else:
            raise ExportGenerationError(
                "Unsupported export record type: "
                f"{type(record).__name__}"
            )

        normalized.append(
            _json_safe(item)
        )

    return normalized

# ============================================================
# EXPORT SERVICE
# ============================================================

class ExportService:
    """
    Coordinate audit exports and export jobs.

    Parameters
    ----------
    query_service:
        Canonical QueryService instance.

    archive:
        Optional AuditArchive. If omitted, the service attempts
        to use query_service.archive.

    max_workers:
        Maximum number of simultaneous background export jobs.

    Example
    -------

        service = ExportService(
            query_service=query_service,
        )

        result = service.create_export(
            audit_id="audit-123",
            export_format="csv",
        )

        job = service.submit_export(
            audit_id="audit-123",
            export_format="zip",
        )

        status = service.get_export_status(
            job["job_id"]
        )
    """

    def __init__(
        self,
        query_service: Any,
        *,
        archive: Any = None,
        max_workers: int = MAX_EXPORT_WORKERS,
    ) -> None:

        if query_service is None:
            raise TypeError(
                "query_service is required."
            )

        if (
            isinstance(max_workers, bool)
            or not isinstance(max_workers, int)
            or not 1 <= max_workers <= 8
        ):
            raise ExportConfigurationError(
                "max_workers must be between 1 and 8."
            )

        resolved_archive = (
            archive
            if archive is not None
            else getattr(query_service, "archive", None)
        )

        if resolved_archive is None:
            raise ExportConfigurationError(
                "An AuditArchive is required. Supply archive "
                "or use a QueryService with an archive attribute."
            )

        self.query_service = query_service
        self.archive = resolved_archive

        self._executor = ThreadPoolExecutor(
            max_workers=max_workers,
            thread_name_prefix="seo-export",
        )

        self._lock = threading.RLock()

        self._jobs: dict[str, dict[str, Any]] = {}

        self._futures: dict[str, Future[Any]] = {}

        self._cancel_events: dict[str, threading.Event] = {}

        self._closed = False

    # --------------------------------------------------------
    # VALIDATION
    # --------------------------------------------------------

    @staticmethod
    def _validate_audit_id(
        audit_id: str,
    ) -> str:

        if not isinstance(audit_id, str):
            raise ExportConfigurationError(
                "audit_id must be a string."
            )

        value = audit_id.strip()

        if (
            not value
            or len(value) > 128
            or not re.fullmatch(
                r"[A-Za-z0-9._-]+",
                value,
            )
        ):
            raise ExportConfigurationError(
                "Invalid audit_id."
            )

        return value

    @staticmethod
    def _validate_format(
        export_format: str,
    ) -> str:

        if not isinstance(export_format, str):
            raise ExportConfigurationError(
                "export_format must be a string."
            )

        normalized = export_format.strip().lower()

        if normalized in RESERVED_FORMATS:

            raise ExportConfigurationError(
                f"The {normalized.upper()} generator is not "
                "installed yet. Add its reporting module before "
                "requesting this format."
            )

        if normalized not in SUPPORTED_FORMATS:

            raise ExportConfigurationError(
                "Unsupported export format. Supported formats: "
                + ", ".join(sorted(SUPPORTED_FORMATS))
            )

        return normalized

    @staticmethod
    def _validate_datasets(
        datasets: list[str] | tuple[str, ...] | None,
    ) -> tuple[str, ...]:

        available = tuple(DATASET_METHODS)

        if datasets is None:
            return available

        if isinstance(datasets, str):
            raise ExportConfigurationError(
                "datasets must be a collection of dataset names."
            )

        try:
            selected = tuple(
                dict.fromkeys(
                    str(item).strip().lower()
                    for item in datasets
                )
            )

        except TypeError as exc:
            raise ExportConfigurationError(
                "datasets must be iterable."
            ) from exc

        if not selected:
            raise ExportConfigurationError(
                "At least one dataset must be selected."
            )

        unsupported = set(selected) - set(available)

        if unsupported:
            raise ExportConfigurationError(
                "Unsupported datasets: "
                + ", ".join(sorted(unsupported))
            )

        return selected

    # --------------------------------------------------------
    # JOB STATE
    # --------------------------------------------------------

    def _set_job(
        self,
        job_id: str,
        **updates: Any,
    ) -> None:

        with self._lock:

            if job_id not in self._jobs:
                return

            self._jobs[job_id].update(
                updates
            )

            self._jobs[job_id]["updated_at"] = _utc_now()

    def _new_job(
        self,
        audit_id: str,
        export_format: str,
    ) -> str:

        job_id = str(uuid4())

        now = _utc_now()

        with self._lock:

            if self._closed:
                raise ExportServiceError(
                    "ExportService has been shut down."
                )

            self._jobs[job_id] = {
                "job_id": job_id,
                "audit_id": audit_id,
                "format": export_format,
                "status": "queued",
                "progress": 0,
                "output_path": None,
                "error": None,
                "created_at": now,
                "updated_at": now,
                "completed_at": None,
            }

            self._cancel_events[job_id] = threading.Event()

        return job_id

    def get_export_status(
        self,
        job_id: str,
    ) -> dict[str, Any]:
        """Return the current status of an export job."""

        if not isinstance(job_id, str) or not job_id.strip():
            raise ExportConfigurationError(
                "job_id must be a non-empty string."
            )

        with self._lock:

            job = self._jobs.get(job_id)

            if job is None:
                raise ExportNotFoundError(
                    f"Export job '{job_id}' was not found."
                )

            return dict(job)

    def list_export_jobs(
        self,
        *,
        audit_id: str | None = None,
        status: str | None = None,
    ) -> list[dict[str, Any]]:
        """List in-memory export jobs."""

        normalized_audit = (
            self._validate_audit_id(audit_id)
            if audit_id is not None
            else None
        )

        normalized_status = (
            status.strip().lower()
            if isinstance(status, str)
            else None
        )

        with self._lock:

            jobs = []

            for job in self._jobs.values():

                if (
                    normalized_audit is not None
                    and job["audit_id"] != normalized_audit
                ):
                    continue

                if (
                    normalized_status is not None
                    and job["status"] != normalized_status
                ):
                    continue

                jobs.append(
                    dict(job)
                )

        return sorted(
            jobs,
            key=lambda item: item["created_at"],
            reverse=True,
        )

    # --------------------------------------------------------
    # CANONICAL DATA RETRIEVAL
    # --------------------------------------------------------

    def _call_query_method(
        self,
        method_name: str,
        audit_id: str,
    ) -> list[dict[str, Any]]:
        """
        Read a complete dataset through QueryService pagination.

        QueryService is the authoritative read layer. No direct
        SQLite queries are performed by this service.
        """

        method = getattr(
            self.query_service,
            method_name,
            None,
        )

        if not callable(method):
            raise ExportGenerationError(
                f"QueryService does not provide {method_name}()."
            )

        records: list[dict[str, Any]] = []

        offset = 0

        while True:

            try:

                batch = method(
                    audit_id,
                    limit=DEFAULT_PAGE_SIZE,
                    offset=offset,
                )

            except TypeError as exc:

                raise ExportGenerationError(
                    f"QueryService.{method_name}() must support "
                    "limit and offset pagination."
                ) from exc

            normalized = _normalize_records(
                batch
            )

            records.extend(
                normalized
            )

            if len(records) > MAX_EXPORT_RECORDS:

                raise ExportGenerationError(
                    f"The {method_name} dataset exceeds the "
                    f"{MAX_EXPORT_RECORDS:,} record export limit."
                )

            if len(normalized) < DEFAULT_PAGE_SIZE:
                break

            offset += DEFAULT_PAGE_SIZE

        return records

    def _load_datasets(
        self,
        audit_id: str,
        selected: tuple[str, ...],
    ) -> dict[str, list[dict[str, Any]]]:

        datasets = {}

        for name in selected:

            method_name = DATASET_METHODS[name]

            datasets[name] = self._call_query_method(
                method_name,
                audit_id,
            )

        return datasets

    def _get_metadata(
        self,
        audit_id: str,
    ) -> dict[str, Any]:

        method = getattr(
            self.query_service,
            "get_audit",
            None,
        )

        if not callable(method):
            raise ExportGenerationError(
                "QueryService must provide get_audit()."
            )

        audit = method(
            audit_id
        )

        if not isinstance(audit, Mapping):
            audit = _json_safe(audit)

        if not isinstance(audit, Mapping):
            raise ExportGenerationError(
                "QueryService.get_audit() returned invalid audit metadata."
            )

        metadata = dict(audit)

        metadata.setdefault(
            "audit_id",
            audit_id,
        )

        metadata.setdefault(
            "generated_at",
            _utc_now(),
        )

        return _json_safe(metadata)

    # --------------------------------------------------------
    # CSV GENERATION
    # --------------------------------------------------------

    @staticmethod
    def _write_csv(
        datasets: Mapping[str, list[dict[str, Any]]],
        destination: Path,
    ) -> Path:
        """
        Write a combined CSV containing a dataset column.

        JSON serialization preserves nested record values.
        """

        destination.parent.mkdir(
            parents=True,
            exist_ok=True,
        )

        all_fields = {"dataset"}

        for records in datasets.values():

            for record in records:
                all_fields.update(record.keys())

        fieldnames = [
            "dataset",
            *sorted(all_fields - {"dataset"}),
        ]

        temporary = destination.with_name(
            destination.name + ".tmp"
        )

        try:

            with temporary.open(
                "w",
                newline="",
                encoding="utf-8-sig",
            ) as handle:

                writer = csv.DictWriter(
                    handle,
                    fieldnames=fieldnames,
                    extrasaction="ignore",
                )

                writer.writeheader()

                for dataset_name, records in datasets.items():

                    for record in records:

                        row = {
                            "dataset": dataset_name,
                        }

                        for key, value in record.items():

                            if isinstance(value, (dict, list)):
                                value = json.dumps(
                                    value,
                                    ensure_ascii=False,
                                )

                            row[key] = value

                        writer.writerow(row)

                handle.flush()
                os.fsync(handle.fileno())

            os.replace(
                temporary,
                destination,
            )

        except Exception:

            temporary.unlink(
                missing_ok=True
            )

            raise

        return destination

    # --------------------------------------------------------
    # XLSX GENERATION
    # --------------------------------------------------------

    @staticmethod
    def _write_xlsx(
        datasets: Mapping[str, list[dict[str, Any]]],
        metadata: Mapping[str, Any],
        destination: Path,
    ) -> Path:

        try:

            from reporting.excel_report import (
                ExcelReportGenerator,
            )

        except ImportError as exc:

            raise ExportGenerationError(
                "The Excel report generator could not be imported."
            ) from exc

        output_directory = destination.parent / (
            destination.stem + "_workbooks"
        )

        generator = ExcelReportGenerator(
            output_directory,
            metadata=metadata,
        )

        result = generator.generate(
            datasets=datasets,
        )

        summary_path = result.get(
            "summary_workbook"
        )

        if not summary_path:

            raise ExportGenerationError(
                "Excel generation completed without a summary workbook."
            )

        source = Path(summary_path)

        if not source.is_file():

            raise ExportGenerationError(
                "The generated Excel summary workbook does not exist."
            )

        temporary = destination.with_name(
            destination.name + ".tmp"
        )

        shutil.copy2(
            source,
            temporary,
        )

        os.replace(
            temporary,
            destination,
        )

        return destination

    # --------------------------------------------------------
    # HTML GENERATION
    # --------------------------------------------------------

    @staticmethod
    def _write_html(
        datasets: Mapping[str, list[dict[str, Any]]],
        metadata: Mapping[str, Any],
        destination: Path,
    ) -> Path:

        try:

            from reporting.html_report import (
                generate_html_report,
            )

        except ImportError as exc:

            raise ExportGenerationError(
                "The HTML report generator could not be imported."
            ) from exc

        output_directory = destination.parent / (
            destination.stem + "_html"
        )

        result = generate_html_report(
            datasets=datasets,
            output_dir=output_directory,
            metadata=metadata,
        )

        output_path = Path(
            result.output_path
        )

        if not output_path.is_file():

            raise ExportGenerationError(
                "HTML report generation did not produce its output file."
            )

        temporary = destination.with_name(
            destination.name + ".tmp"
        )

        shutil.copy2(
            output_path,
            temporary,
        )

        os.replace(
            temporary,
            destination,
        )

        return destination

    # --------------------------------------------------------
    # ZIP GENERATION
    # --------------------------------------------------------

    @staticmethod
    def _write_zip(
        source_directory: Path,
        destination: Path,
        manifest: Mapping[str, Any],
    ) -> Path:

        temporary = destination.with_name(
            destination.name + ".tmp"
        )

        try:

            manifest_path = (
                source_directory / "export_manifest.json"
            )

            manifest_path.write_text(
                json.dumps(
                    _json_safe(manifest),
                    ensure_ascii=False,
                    indent=2,
                ),
                encoding="utf-8",
            )

            with zipfile.ZipFile(
                temporary,
                mode="w",
                compression=zipfile.ZIP_DEFLATED,
                compresslevel=6,
            ) as archive:

                for path in sorted(
                    source_directory.rglob("*")
                ):

                    if not path.is_file():
                        continue

                    if path == temporary:
                        continue

                    archive.write(
                        path,
                        arcname=path.relative_to(
                            source_directory
                        ).as_posix(),
                    )

            # Verify the ZIP before publishing it.

            with zipfile.ZipFile(temporary, "r") as archive:

                bad_file = archive.testzip()

                if bad_file is not None:

                    raise ExportGenerationError(
                        f"ZIP integrity check failed: {bad_file}"
                    )

            os.replace(
                temporary,
                destination,
            )

        except Exception:

            temporary.unlink(
                missing_ok=True
            )

            raise

        return destination

    # --------------------------------------------------------
    # FORMAT DISPATCH
    # --------------------------------------------------------

    def _generate_format(
        self,
        export_format: str,
        datasets: Mapping[str, list[dict[str, Any]]],
        metadata: Mapping[str, Any],
        destination: Path,
    ) -> Path:

        if export_format == "csv":

            return self._write_csv(
                datasets,
                destination,
            )

        if export_format == "xlsx":

            return self._write_xlsx(
                datasets,
                metadata,
                destination,
            )

        if export_format == "html":

            return self._write_html(
                datasets,
                metadata,
                destination,
            )

        raise ExportConfigurationError(
            f"Unsupported generator format: {export_format}"
        )

    # --------------------------------------------------------
    # INTERNAL EXPORT EXECUTION
    # --------------------------------------------------------

    def _execute_export(
        self,
        *,
        job_id: str,
        audit_id: str,
        export_format: str,
        selected_datasets: tuple[str, ...],
    ) -> dict[str, Any]:

        cancel_event = self._cancel_events[job_id]

        entry = self.archive.open_audit(
            audit_id
        )

        exports_directory = entry.exports_path

        exports_directory.mkdir(
            parents=True,
            exist_ok=True,
        )

        staging_directory = (
            exports_directory / f".tmp_{job_id}"
        )

        filename = (
            f"{_safe_filename(audit_id)}_"
            f"{_safe_filename(job_id[:8])}"
            f"{EXPORT_FORMAT_EXTENSIONS[export_format]}"
        )

        final_path = exports_directory / filename

        try:

            self._set_job(
                job_id,
                status="running",
                progress=5,
            )

            if cancel_event.is_set():
                raise ExportCancelledError(
                    "Export cancelled before generation."
                )

            staging_directory.mkdir(
                parents=True,
                exist_ok=False,
            )

            metadata = self._get_metadata(
                audit_id
            )

            self._set_job(
                job_id,
                progress=15,
            )

            datasets = self._load_datasets(
                audit_id,
                selected_datasets,
            )

            if cancel_event.is_set():
                raise ExportCancelledError(
                    "Export cancelled during data collection."
                )

            self._set_job(
                job_id,
                progress=45,
            )

            manifest = {
                "export_version": 1,
                "job_id": job_id,
                "audit_id": audit_id,
                "format": export_format,
                "generated_at": _utc_now(),
                "metadata": metadata,
                "dataset_counts": {
                    name: len(records)
                    for name, records in datasets.items()
                },
                "datasets": list(selected_datasets),
            }

            if export_format == "zip":

                component_paths = []

                for component_format in (
                    "csv",
                    "xlsx",
                    "html",
                ):

                    if cancel_event.is_set():
                        raise ExportCancelledError(
                            "Export cancelled during ZIP generation."
                        )

                    component_destination = (
                        staging_directory
                        / f"report.{component_format}"
                    )

                    generated = self._generate_format(
                        component_format,
                        datasets,
                        metadata,
                        component_destination,
                    )

                    component_paths.append(
                        str(generated.name)
                    )

                manifest["included_files"] = component_paths

                self._set_job(
                    job_id,
                    progress=85,
                )

                generated_path = self._write_zip(
                    staging_directory,
                    staging_directory / filename,
                    manifest,
                )

            else:

                generated_path = self._generate_format(
                    export_format,
                    datasets,
                    metadata,
                    staging_directory / filename,
                )

                manifest["included_files"] = [
                    generated_path.name
                ]

                (staging_directory / "export_manifest.json").write_text(
                    json.dumps(
                        _json_safe(manifest),
                        ensure_ascii=False,
                        indent=2,
                    ),
                    encoding="utf-8",
                )

            if cancel_event.is_set():
                raise ExportCancelledError(
                    "Export cancelled before final publication."
                )

            if not generated_path.is_file():
                raise ExportGenerationError(
                    "The export generator did not create a file."
                )

            # The final file is published only after generation
            # has succeeded and the cancellation check has passed.

            os.replace(
                generated_path,
                final_path,
            )

            self._set_job(
                job_id,
                status="completed",
                progress=100,
                output_path=str(final_path),
                completed_at=_utc_now(),
                error=None,
            )

            return self.get_export_status(
                job_id
            )

        except ExportCancelledError:

            self._set_job(
                job_id,
                status="cancelled",
                completed_at=_utc_now(),
            )

            raise

        except Exception as exc:

            self._set_job(
                job_id,
                status="failed",
                error=str(exc),
                completed_at=_utc_now(),
            )

            if isinstance(exc, ExportServiceError):
                raise

            raise ExportGenerationError(
                f"Export generation failed: {exc}"
            ) from exc

        finally:

            shutil.rmtree(
                staging_directory,
                ignore_errors=True,
            )

    # --------------------------------------------------------
    # SYNCHRONOUS EXPORT
    # --------------------------------------------------------

    def create_export(
        self,
        audit_id: str,
        export_format: str,
        *,
        datasets: list[str] | tuple[str, ...] | None = None,
    ) -> dict[str, Any]:
        """
        Generate an export synchronously.

        Returns the completed job record.
        """

        normalized_id = self._validate_audit_id(
            audit_id
        )

        normalized_format = self._validate_format(
            export_format
        )

        selected_datasets = self._validate_datasets(
            datasets
        )

        job_id = self._new_job(
            normalized_id,
            normalized_format,
        )

        try:

            return self._execute_export(
                job_id=job_id,
                audit_id=normalized_id,
                export_format=normalized_format,
                selected_datasets=selected_datasets,
            )

        except Exception:
            raise

    # --------------------------------------------------------
    # BACKGROUND EXPORT
    # --------------------------------------------------------

    def submit_export(
        self,
        audit_id: str,
        export_format: str,
        *,
        datasets: list[str] | tuple[str, ...] | None = None,
    ) -> dict[str, Any]:
        """
        Queue an export in the in-process thread pool.

        The returned job ID can be used with get_export_status().
        """

        normalized_id = self._validate_audit_id(
            audit_id
        )

        normalized_format = self._validate_format(
            export_format
        )

        selected_datasets = self._validate_datasets(
            datasets
        )

        job_id = self._new_job(
            normalized_id,
            normalized_format,
        )

        future = self._executor.submit(
            self._execute_export,
            job_id=job_id,
            audit_id=normalized_id,
            export_format=normalized_format,
            selected_datasets=selected_datasets,
        )

        with self._lock:
            self._futures[job_id] = future

        return self.get_export_status(
            job_id
        )

    # --------------------------------------------------------
    # CANCELLATION
    # --------------------------------------------------------

    def cancel_export(
        self,
        job_id: str,
    ) -> dict[str, Any]:
        """Request cancellation of a queued or running export."""

        if not isinstance(job_id, str) or not job_id.strip():
            raise ExportConfigurationError(
                "job_id must be a non-empty string."
            )

        with self._lock:

            job = self._jobs.get(job_id)

            if job is None:
                raise ExportNotFoundError(
                    f"Export job '{job_id}' was not found."
                )

            if job["status"] in {
                "completed",
                "failed",
                "cancelled",
            }:
                return dict(job)

            event = self._cancel_events[job_id]

            event.set()

            future = self._futures.get(
                job_id
            )

            if future is not None and future.cancel():

                job["status"] = "cancelled"
                job["completed_at"] = _utc_now()
                job["updated_at"] = _utc_now()

        return self.get_export_status(
            job_id
        )

    # --------------------------------------------------------
    # SERVICE SHUTDOWN
    # --------------------------------------------------------

    def shutdown(
        self,
        *,
        wait: bool = True,
        cancel_pending: bool = False,
    ) -> None:
        """
        Shut down the background export executor.

        Running exports finish normally unless their cancellation
        event has been set.
        """

        with self._lock:

            if self._closed:
                return

            self._closed = True

            if cancel_pending:

                for job_id, job in self._jobs.items():

                    if job["status"] in {
                        "queued",
                        "running",
                    }:

                        self._cancel_events[job_id].set()

        self._executor.shutdown(
            wait=wait,
            cancel_futures=cancel_pending,
        )

    def __enter__(self) -> "ExportService":
        return self

    def __exit__(
        self,
        exc_type: Any,
        exc_value: Any,
        traceback: Any,
    ) -> None:

        self.shutdown(
            wait=True,
            cancel_pending=False,
        )

# ============================================================
# PUBLIC EXPORTS
# ============================================================

__all__ = [
    "SUPPORTED_FORMATS",
    "RESERVED_FORMATS",
    "DEFAULT_PAGE_SIZE",
    "MAX_EXPORT_RECORDS",
    "MAX_EXPORT_WORKERS",
    "ExportServiceError",
    "ExportConfigurationError",
    "ExportNotFoundError",
    "ExportCancelledError",
    "ExportGenerationError",
    "ExportService",
]