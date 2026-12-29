
"""
SEO Auditor - Static Offline Dashboard Generator.

File:
    reporting/static_dashboard.py

Responsibilities:
- Generate a portable, direct-open HTML dashboard.
- Generate local JavaScript data assets.
- Work without an internet connection.
- Work when opened using file://.
- Avoid browser fetch() and XMLHttpRequest dependencies.
- Display audit summary metrics and visualizations.
- Display searchable and paginated audit datasets.
- Preserve canonical records and audit metadata.
- Reuse reporting.charts for summary and chart preparation.
- Safely serialize untrusted crawled website content.
- Write output files atomically.

Output structure:
    output/static_dashboard/
        dashboard.html
        dashboard_data/
            audit-data.js
            manifest.json

The HTML file and dashboard_data directory must remain
together when the dashboard is moved.

SQLite remains the authoritative structured data store.
This module generates a portable reporting snapshot.

Python: 3.11+
Standard library required.
"""

from __future__ import annotations

import json
import logging
import math
import os
import re

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date, datetime, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any


# ============================================================
# MODULE CONSTANTS
# ============================================================

LOGGER = logging.getLogger(__name__)

MODULE_NAME = "reporting.static_dashboard"

DASHBOARD_VERSION = "1.0.0"

DEFAULT_OUTPUT_FILENAME = "dashboard.html"

DEFAULT_DATA_DIRECTORY = "dashboard_data"

DEFAULT_DATA_FILENAME = "audit-data.js"

DATA_MANIFEST_FILENAME = "manifest.json"

MAX_DATASET_RECORDS = 1_000_000

MAX_DATA_ASSET_BYTES = 250 * 1024 * 1024

DEFAULT_PAGE_SIZE = 25

ALLOWED_PAGE_SIZES = (10, 25, 50, 100)

SUPPORTED_DATASETS = (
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
    "evidence_assets",
    "extraction_fields",
    "extraction_datasets",
    "extractor_runs",
)

DISPLAY_DATASETS = (
    "pages",
    "links",
    "findings",
    "resources",
    "images",
    "structured_data",
    "diagnostics",
)

DATASET_LABELS = {
    "pages": "Pages",
    "links": "Links",
    "resources": "Resources",
    "page_resources": "Page Resources",
    "images": "Images",
    "structured_data": "Structured Data",
    "findings": "Findings",
    "issues": "Issues",
    "diagnostics": "Diagnostics",
    "custom_extractions": "Custom Extractions",
    "evidence_assets": "Evidence Assets",
    "extraction_fields": "Extraction Fields",
    "extraction_datasets": "Extraction Datasets",
    "extractor_runs": "Extractor Runs",
}


# ============================================================
# EXCEPTIONS
# ============================================================

class StaticDashboardError(Exception):
    """Base exception for static dashboard generation."""


class StaticDashboardDataError(StaticDashboardError):
    """Raised when dashboard input data is invalid."""


class StaticDashboardExportError(StaticDashboardError):
    """Raised when dashboard files cannot be generated."""


# ============================================================
# RESULT MODEL
# ============================================================

@dataclass
class StaticDashboardResult:
    """Result returned after generating an offline dashboard."""

    output_path: Path

    data_path: Path

    manifest_path: Path

    generated_at: str

    dataset_counts: dict[str, int] = field(
        default_factory=dict
    )

    summary: dict[str, Any] = field(
        default_factory=dict
    )

    total_records: int = 0

    total_size_bytes: int = 0

    warnings: list[str] = field(
        default_factory=list
    )

    success: bool = True

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON-compatible result."""

        return {
            "success": self.success,
            "output_path": str(self.output_path),
            "data_path": str(self.data_path),
            "manifest_path": str(self.manifest_path),
            "generated_at": self.generated_at,
            "dataset_counts": self.dataset_counts,
            "summary": self.summary,
            "total_records": self.total_records,
            "total_size_bytes": self.total_size_bytes,
            "warnings": list(self.warnings),
        }


# ============================================================
# GENERAL HELPERS
# ============================================================

def _utc_now() -> datetime:
    """Return the current UTC datetime."""

    return datetime.now(
        timezone.utc
    )


def _timestamp() -> str:
    """Return an ISO-8601 UTC timestamp."""

    return _utc_now().isoformat(
        timespec="seconds"
    )


def _json_safe(value: Any) -> Any:
    """
    Convert supported Python values into JSON-compatible values.

    Supports:
    - Datetime and date.
    - Decimal.
    - Path.
    - Pydantic models.
    - Dataclasses.
    - Mappings.
    - Lists, tuples and sets.
    - Non-finite floating-point values.
    """

    if value is None:
        return None

    if isinstance(value, (str, int, bool)):
        return value

    if isinstance(value, float):
        return value if math.isfinite(value) else None

    if isinstance(value, Decimal):
        return (
            float(value)
            if value.is_finite()
            else None
        )

    if isinstance(value, (datetime, date)):
        return value.isoformat()

    if isinstance(value, Path):
        return value.as_posix()

    if hasattr(value, "model_dump"):
        return _json_safe(
            value.model_dump(mode="json")
        )

    if hasattr(value, "to_dict"):
        return _json_safe(
            value.to_dict()
        )

    if hasattr(value, "__dataclass_fields__"):
        from dataclasses import asdict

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
            return _json_safe(
                value.item()
            )
        except (TypeError, ValueError):
            pass

    return str(value)


def _safe_json_text(value: Any) -> str:
    """
    Serialize data safely for use in a JavaScript asset.

    Escaping HTML-sensitive characters prevents crawled content
    from becoming executable markup if serialization is reused
    in an HTML context.
    """

    text = json.dumps(
        _json_safe(value),
        ensure_ascii=False,
        allow_nan=False,
        separators=(",", ":"),
    )

    return (
        text
        .replace("<", "\\u003c")
        .replace(">", "\\u003e")
        .replace("&", "\\u0026")
        .replace("\u2028", "\\u2028")
        .replace("\u2029", "\\u2029")
    )


def _safe_filename(value: str) -> str:
    """Convert a filename into a safe plain filename."""

    cleaned = re.sub(
        r'[<>:"/\\|?*\x00-\x1f]',
        "_",
        str(value),
    )

    cleaned = cleaned.strip(
        " ._"
    )

    return cleaned or DEFAULT_OUTPUT_FILENAME


def _validate_output_filename(
    filename: str,
) -> str:
    """Validate the dashboard HTML filename."""

    if not isinstance(filename, str):
        raise StaticDashboardDataError(
            "output_filename must be a string."
        )

    if (
        Path(filename).name != filename
        or not filename.lower().endswith(".html")
        or filename in {"", ".", ".."}
    ):
        raise StaticDashboardDataError(
            "output_filename must be a plain HTML filename."
        )

    return filename


def _write_text_atomic(
    destination: Path,
    content: str,
) -> None:
    """Write text to disk using an atomic replacement."""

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

            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())

        os.replace(
            temporary,
            destination,
        )

    except OSError as exc:

        temporary.unlink(
            missing_ok=True
        )

        raise StaticDashboardExportError(
            f"Unable to write {destination.name}: {exc}"
        ) from exc


def _write_json_atomic(
    destination: Path,
    data: Any,
) -> None:
    """Write formatted JSON atomically."""

    content = json.dumps(
        _json_safe(data),
        ensure_ascii=False,
        indent=2,
        allow_nan=False,
    ) + "\n"

    _write_text_atomic(
        destination,
        content,
    )


# ============================================================
# DATASET NORMALIZATION
# ============================================================

def normalize_datasets(
    datasets: Mapping[str, Any],
    *,
    max_records: int = MAX_DATASET_RECORDS,
) -> dict[str, list[dict[str, Any]]]:
    """
    Normalize canonical audit datasets.

    All supported datasets are included, even when empty.

    Unknown datasets are ignored with a warning at the
    generation layer.
    """

    if not isinstance(datasets, Mapping):
        raise StaticDashboardDataError(
            "datasets must be a mapping."
        )

    if (
        isinstance(max_records, bool)
        or not isinstance(max_records, int)
        or max_records < 1
    ):
        raise StaticDashboardDataError(
            "max_records must be a positive integer."
        )

    normalized: dict[str, list[dict[str, Any]]] = {}

    for name in SUPPORTED_DATASETS:

        value = datasets.get(
            name,
            [],
        )

        if value is None:
            value = []

        if isinstance(value, Mapping):
            raise StaticDashboardDataError(
                f"Dataset '{name}' must be a sequence of records."
            )

        if isinstance(value, (str, bytes)):
            raise StaticDashboardDataError(
                f"Dataset '{name}' cannot be a string."
            )

        if not isinstance(value, Sequence):
            try:
                value = list(value)
            except TypeError as exc:
                raise StaticDashboardDataError(
                    f"Dataset '{name}' is not iterable."
                ) from exc

        if len(value) > max_records:
            raise StaticDashboardDataError(
                f"Dataset '{name}' contains {len(value)} records; "
                f"the configured limit is {max_records}. "
                "No records have been silently truncated."
            )

        records: list[dict[str, Any]] = []

        for index, record in enumerate(value):

            if not isinstance(record, Mapping):
                raise StaticDashboardDataError(
                    f"Invalid record at {name}[{index}]. "
                    "Every record must be a mapping."
                )

            records.append(
                _json_safe(dict(record))
            )

        normalized[name] = records

    # Preserve compatibility between the old issues name
    # and the canonical findings dataset.
    if not normalized["findings"] and normalized["issues"]:
        normalized["findings"] = list(
            normalized["issues"]
        )

    if not normalized["issues"] and normalized["findings"]:
        normalized["issues"] = list(
            normalized["findings"]
        )

    return normalized


# ============================================================
# DATA MANAGER SUPPORT
# ============================================================

def _extract_from_data_manager(
    data_manager: Any,
) -> dict[str, Any]:
    """Extract datasets from a compatible data manager."""

    if data_manager is None:
        return {}

    if isinstance(data_manager, Mapping):
        return dict(data_manager)

    get_all = getattr(
        data_manager,
        "get_all_datasets",
        None,
    )

    if callable(get_all):

        result = get_all()

        if isinstance(result, Mapping):
            return dict(result)

    for attribute in ("datasets", "data"):

        result = getattr(
            data_manager,
            attribute,
            None,
        )

        if isinstance(result, Mapping):
            return dict(result)

    get_dataset = getattr(
        data_manager,
        "get_dataset",
        None,
    )

    if callable(get_dataset):

        result = {}

        for name in SUPPORTED_DATASETS:

            try:
                result[name] = get_dataset(name)
            except (KeyError, LookupError):
                result[name] = []

        return result

    raise StaticDashboardDataError(
        "The supplied data manager does not expose "
        "get_all_datasets(), get_dataset(), datasets or data."
    )


def _load_query_service_data(
    query_service: Any,
    audit_id: str,
) -> dict[str, Any]:
    """Retrieve canonical datasets from the query service."""

    method = getattr(
        query_service,
        "get_export_datasets",
        None,
    )

    if not callable(method):
        raise StaticDashboardDataError(
            "The query service must implement "
            "get_export_datasets(audit_id, dataset_names=...)."
        )

    result = method(
        audit_id,
        dataset_names=list(SUPPORTED_DATASETS),
    )

    if not isinstance(result, Mapping):
        raise StaticDashboardDataError(
            "The query service returned an invalid dataset mapping."
        )

    return dict(result)


# ============================================================
# SUMMARY AND CHART PREPARATION
# ============================================================

def _build_summary(
    datasets: Mapping[str, list[dict[str, Any]]],
    metadata: Mapping[str, Any],
) -> dict[str, Any]:
    """Build stable dashboard summary metrics."""

    counts = {
        name: len(records)
        for name, records in datasets.items()
    }

    pages = datasets.get(
        "pages",
        [],
    )

    links = datasets.get(
        "links",
        [],
    )

    resources = datasets.get(
        "resources",
        [],
    )

    images = datasets.get(
        "images",
        [],
    )

    findings = datasets.get(
        "findings",
        [],
    )

    diagnostics = datasets.get(
        "diagnostics",
        [],
    )

    severity_counts: dict[str, int] = {}

    for finding in findings:

        severity = str(
            finding.get(
                "severity",
                "unknown",
            )
        ).strip().lower()

        severity_counts[severity] = (
            severity_counts.get(severity, 0) + 1
        )

    status_counts: dict[str, int] = {}

    for page in pages:

        status = (
            page.get("status_code")
            or page.get("http_status")
            or page.get("status")
        )

        if status is None:
            continue

        status_key = str(status)

        status_counts[status_key] = (
            status_counts.get(status_key, 0) + 1
        )

    return {
        "pages": len(pages),
        "links": len(links),
        "resources": len(resources),
        "images": len(images),
        "findings": len(findings),
        "diagnostics": len(diagnostics),
        "total_records": sum(counts.values()),
        "severity_counts": severity_counts,
        "http_status_counts": status_counts,
        "crawl_status": metadata.get(
            "crawl_status",
            metadata.get(
                "status",
                "Available data",
            ),
        ),
    }


def _prepare_charts(
    datasets: Mapping[str, list[dict[str, Any]]],
    metadata: Mapping[str, Any],
    warnings: list[str],
) -> dict[str, Any]:
    """
    Reuse the existing reporting.charts preparation module.

    Chart preparation failure does not prevent a dashboard
    from being generated. Summary metrics remain available.
    """

    try:

        from reporting.charts import (
            prepare_chart_data,
        )

        result = prepare_chart_data(
            datasets,
            metadata=metadata,
            include_empty_charts=False,
        )

        if isinstance(result, Mapping):
            return dict(result)

        warnings.append(
            "Chart preparation returned an unsupported result."
        )

    except Exception as exc:

        LOGGER.warning(
            "Chart preparation could not be completed.",
            exc_info=True,
        )

        warnings.append(
            f"Chart preparation was unavailable: {exc}"
        )

    return {}


# ============================================================
# LOCAL JAVASCRIPT DATA ASSET
# ============================================================

def _build_data_asset(
    datasets: Mapping[str, list[dict[str, Any]]],
    metadata: Mapping[str, Any],
    summary: Mapping[str, Any],
    chart_data: Mapping[str, Any],
    generated_at: str,
) -> str:
    """Build a local JavaScript data asset."""

    payload = {
        "schema_version": DASHBOARD_VERSION,
        "generated_at": generated_at,
        "metadata": _json_safe(metadata),
        "summary": _json_safe(summary),
        "chart_data": _json_safe(chart_data),
        "dataset_counts": {
            name: len(records)
            for name, records in datasets.items()
        },
        "datasets": _json_safe(datasets),
    }

    return (
        "/* SEO Auditor offline dashboard data. */\n"
        "window.SEO_AUDIT_SNAPSHOT = "
        + _safe_json_text(payload)
        + ";\n"
    )


# ============================================================
# HTML DOCUMENT
# ============================================================

def _build_html(
    *,
    output_filename: str,
    target: str,
    generated_at: str,
    data_script_path: str,
    page_size: int,
) -> str:
    """Build the responsive offline dashboard document."""

    safe_title = "SEO Audit Dashboard"

    return r'''<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="color-scheme" content="light">
<meta name="description" content="Offline SEO audit dashboard snapshot">
<title>''' + safe_title + r'''</title>
<style>
:root {
    color-scheme: light;
    --bg: #f4f6fa;
    --surface: #ffffff;
    --surface-soft: #f8fafc;
    --text: #172033;
    --muted: #68758a;
    --border: #e3e8f0;
    --primary: #3157c8;
    --primary-soft: #edf2ff;
    --success: #16845b;
    --warning: #b7791f;
    --danger: #c43c4b;
    --shadow: 0 3px 16px rgba(24, 39, 75, .055);
    font-family: Inter, "Segoe UI", Arial, sans-serif;
}
* { box-sizing: border-box; }
body {
    margin: 0;
    background: var(--bg);
    color: var(--text);
    font-size: 14px;
    line-height: 1.5;
}
button, input, select { font: inherit; }
button { cursor: pointer; }
.app { min-height: 100vh; }
.topbar {
    background: var(--surface);
    border-bottom: 1px solid var(--border);
    padding: 17px 26px;
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 18px;
    position: sticky;
    top: 0;
    z-index: 5;
}
.brand { display: flex; align-items: center; gap: 12px; }
.brand-mark {
    width: 38px; height: 38px; border-radius: 11px;
    background: var(--primary); color: white;
    display: grid; place-items: center;
    font-weight: 800; font-size: 17px;
}
.brand h1 { font-size: 16px; margin: 0; }
.brand p { margin: 2px 0 0; color: var(--muted); font-size: 12px; }
.top-actions { display: flex; gap: 9px; align-items: center; }
.pill {
    display: inline-flex; align-items: center; gap: 6px;
    border: 1px solid var(--border); border-radius: 30px;
    padding: 6px 11px; background: var(--surface-soft);
    color: var(--muted); font-size: 12px;
}
.layout {
    display: grid;
    grid-template-columns: 218px minmax(0, 1fr);
    max-width: 1800px;
    margin: 0 auto;
}
.sidebar {
    padding: 23px 13px;
    border-right: 1px solid var(--border);
    min-height: calc(100vh - 72px);
    background: var(--surface);
}
.nav-label {
    color: #929bad; font-size: 10px; font-weight: 700;
    text-transform: uppercase; letter-spacing: .1em;
    padding: 9px 12px;
}
.nav-button {
    display: flex; width: 100%; border: 0;
    background: transparent; color: #58657a;
    padding: 10px 12px; border-radius: 8px;
    text-align: left; margin: 2px 0; gap: 10px;
    align-items: center;
}
.nav-button:hover { background: var(--surface-soft); }
.nav-button.active {
    background: var(--primary-soft); color: var(--primary);
    font-weight: 650;
}
.nav-count {
    margin-left: auto; color: var(--muted);
    font-size: 11px; font-variant-numeric: tabular-nums;
}
.main { padding: 27px; min-width: 0; }
.page-heading {
    display: flex; justify-content: space-between;
    align-items: flex-start; gap: 18px; margin-bottom: 22px;
}
.page-heading h2 { font-size: 23px; margin: 0 0 5px; }
.page-heading p { color: var(--muted); margin: 0; }
.section { display: none; }
.section.active { display: block; }
.cards {
    display: grid; grid-template-columns: repeat(5, minmax(0, 1fr));
    gap: 13px; margin-bottom: 20px;
}
.card, .panel {
    background: var(--surface); border: 1px solid var(--border);
    border-radius: 11px; box-shadow: var(--shadow);
}
.card { padding: 17px; }
.card-label { color: var(--muted); font-size: 12px; }
.card-value {
    font-size: 27px; font-weight: 750; margin-top: 5px;
    letter-spacing: -.03em; font-variant-numeric: tabular-nums;
}
.card-foot { color: var(--muted); font-size: 11px; margin-top: 3px; }
.panel { padding: 19px; margin-bottom: 17px; min-width: 0; }
.panel h3 { font-size: 15px; margin: 0 0 15px; }
.grid-two {
    display: grid; grid-template-columns: 1fr 1fr;
    gap: 16px;
}
.bar-row {
    display: grid; grid-template-columns: 110px minmax(50px, 1fr) 45px;
    gap: 10px; align-items: center; margin: 12px 0;
    font-size: 12px;
}
.bar-label { color: var(--muted); overflow-wrap: anywhere; }
.bar-track { background: #edf0f5; height: 9px; border-radius: 9px; overflow: hidden; }
.bar-fill { height: 100%; background: var(--primary); border-radius: 9px; }
.bar-value { text-align: right; font-variant-numeric: tabular-nums; }
.toolbar {
    display: flex; align-items: center; gap: 9px;
    flex-wrap: wrap; margin-bottom: 14px;
}
.search {
    min-width: 220px; flex: 1;
    border: 1px solid var(--border); border-radius: 8px;
    padding: 9px 11px; outline: none; background: white;
}
.search:focus, select:focus {
    border-color: var(--primary);
    box-shadow: 0 0 0 3px rgba(49,87,200,.1);
}
select, .action {
    border: 1px solid var(--border); border-radius: 8px;
    padding: 9px 11px; background: white; color: var(--text);
}
.action.primary {
    color: white; background: var(--primary);
    border-color: var(--primary);
}
.table-wrap {
    overflow: auto; border: 1px solid var(--border);
    border-radius: 9px; background: white;
}
table { width: 100%; border-collapse: collapse; min-width: 720px; }
th {
    text-align: left; padding: 11px 12px;
    background: #f7f9fc; color: #647087;
    font-size: 11px; text-transform: uppercase;
    letter-spacing: .04em; white-space: nowrap;
    border-bottom: 1px solid var(--border);
    cursor: pointer;
}
td {
    padding: 11px 12px; border-bottom: 1px solid #edf0f4;
    vertical-align: top; max-width: 360px;
    overflow-wrap: anywhere; font-size: 12px;
}
tbody tr:hover { background: #fafbfe; }
tbody tr:last-child td { border-bottom: 0; }
.cell-muted { color: var(--muted); }
.severity {
    display: inline-block; padding: 3px 8px;
    border-radius: 20px; background: #f0f2f6;
    color: #536075; font-size: 11px;
}
.severity.critical, .severity.high {
    color: var(--danger); background: #fff0f1;
}
.severity.medium { color: var(--warning); background: #fff7e8; }
.severity.low { color: var(--success); background: #eaf8f1; }
.pagination {
    display: flex; align-items: center; justify-content: space-between;
    gap: 12px; margin-top: 13px; color: var(--muted); font-size: 12px;
}
.pagination-actions { display: flex; gap: 7px; }
.pagination button {
    border: 1px solid var(--border); border-radius: 7px;
    padding: 7px 11px; background: white;
}
.pagination button:disabled { opacity: .4; cursor: default; }
.empty {
    padding: 35px 15px; text-align: center; color: var(--muted);
}
.meta-grid {
    display: grid; grid-template-columns: 160px 1fr;
    gap: 9px 14px; font-size: 12px;
}
.meta-grid strong { color: var(--muted); font-weight: 550; }
.notice {
    border: 1px solid #dce6ff; background: #f3f6ff;
    color: #3d548e; padding: 12px 14px;
    border-radius: 9px; margin-bottom: 16px; font-size: 12px;
}
.footer {
    color: #929bad; text-align: center;
    padding: 20px 10px; font-size: 11px;
}
@media(max-width:1100px) {
    .cards { grid-template-columns: repeat(3, minmax(0,1fr)); }
}
@media(max-width:760px) {
    .layout { grid-template-columns: 1fr; }
    .sidebar {
        min-height: auto; border-right: 0;
        border-bottom: 1px solid var(--border);
        padding: 8px; display: flex; overflow-x: auto;
    }
    .nav-label { display: none; }
    .nav-button { width: auto; white-space: nowrap; }
    .nav-count { display: none; }
    .main { padding: 17px; }
    .topbar { padding: 12px 15px; }
    .top-actions .pill { display: none; }
    .cards { grid-template-columns: repeat(2, minmax(0,1fr)); }
    .grid-two { grid-template-columns: 1fr; }
    .page-heading { display: block; }
}
@media(max-width:420px) {
    .cards { grid-template-columns: 1fr 1fr; gap: 8px; }
    .card { padding: 12px; }
    .card-value { font-size: 22px; }
    .main { padding: 12px; }
}
</style>
</head>
<body>
<div class="app">
<header class="topbar">
    <div class="brand">
        <div class="brand-mark">S</div>
        <div>
            <h1>SEO Auditor</h1>
            <p>Offline audit snapshot</p>
        </div>
    </div>
    <div class="top-actions">
        <span class="pill">● Local report</span>
        <span class="pill" id="generatedAt">Generated: —</span>
    </div>
</header>

<div class="layout">
<aside class="sidebar">
    <div>
        <div class="nav-label">Audit workspace</div>
        <button class="nav-button active" data-section="overview">◫ Overview</button>
        <button class="nav-button" data-section="pages">▤ Pages <span class="nav-count" id="count-pages">0</span></button>
        <button class="nav-button" data-section="links">↗ Links <span class="nav-count" id="count-links">0</span></button>
        <button class="nav-button" data-section="findings">⚑ Findings <span class="nav-count" id="count-findings">0</span></button>
        <button class="nav-button" data-section="resources">▧ Resources <span class="nav-count" id="count-resources">0</span></button>
        <button class="nav-button" data-section="images">▣ Images <span class="nav-count" id="count-images">0</span></button>
        <button class="nav-button" data-section="structured_data">◇ Structured data <span class="nav-count" id="count-structured_data">0</span></button>
        <button class="nav-button" data-section="diagnostics">⚙ Diagnostics <span class="nav-count" id="count-diagnostics">0</span></button>
    </div>
</aside>

<main class="main">
<section class="section active" id="section-overview">
    <div class="page-heading">
        <div>
            <h2>Audit overview</h2>
            <p id="targetSite">Your SEO audit at a glance.</p>
        </div>
        <span class="pill" id="crawlStatus">Status: —</span>
    </div>

    <div class="notice">
        This is a portable offline snapshot. Its data is stored in a local
        JavaScript asset beside this HTML file. No internet connection or
        web server is required.
    </div>

    <div class="cards" id="summaryCards"></div>

    <div class="grid-two">
        <div class="panel">
            <h3>Finding severity</h3>
            <div id="severityChart"></div>
        </div>
        <div class="panel">
            <h3>HTTP status distribution</h3>
            <div id="statusChart"></div>
        </div>
    </div>

    <div class="panel">
        <h3>Audit information</h3>
        <div class="meta-grid" id="auditMetadata"></div>
    </div>
</section>

<section class="section" id="section-pages">
    <div class="page-heading"><div><h2>Pages</h2><p>Discovered and processed URLs.</p></div></div>
    <div id="table-pages"></div>
</section>

<section class="section" id="section-links">
    <div class="page-heading"><div><h2>Links</h2><p>Internal and external link occurrences.</p></div></div>
    <div id="table-links"></div>
</section>

<section class="section" id="section-findings">
    <div class="page-heading"><div><h2>Findings</h2><p>SEO issues, observations and improvement opportunities.</p></div></div>
    <div id="table-findings"></div>
</section>

<section class="section" id="section-resources">
    <div class="page-heading"><div><h2>Resources</h2><p>Discovered scripts, stylesheets and other resources.</p></div></div>
    <div id="table-resources"></div>
</section>

<section class="section" id="section-images">
    <div class="page-heading"><div><h2>Images</h2><p>Image URLs and extracted attributes.</p></div></div>
    <div id="table-images"></div>
</section>

<section class="section" id="section-structured_data">
    <div class="page-heading"><div><h2>Structured data</h2><p>Extracted structured data records.</p></div></div>
    <div id="table-structured_data"></div>
</section>

<section class="section" id="section-diagnostics">
    <div class="page-heading"><div><h2>Diagnostics</h2><p>Crawl, extraction and analysis operation outcomes.</p></div></div>
    <div id="table-diagnostics"></div>
</section>

<div class="footer">
    SEO Auditor · Offline report · Generated locally
</div>
</main>
</div>
</div>

<script src="''' + data_script_path + r'''"></script>
<script>
(function () {
"use strict";

const snapshot = window.SEO_AUDIT_SNAPSHOT;

if (!snapshot || !snapshot.datasets) {
    document.querySelector(".main").innerHTML =
        '<div class="panel"><h2>Dashboard data unavailable</h2>' +
        '<p>Keep the dashboard_data folder beside this HTML file and reopen the dashboard.</p></div>';
    return;
}

const datasets = snapshot.datasets;
const summary = snapshot.summary || {};
const metadata = snapshot.metadata || {};

const numberFormat = new Intl.NumberFormat();

function formatNumber(value) {
    const number = Number(value || 0);
    return numberFormat.format(Number.isFinite(number) ? number : 0);
}

function safeValue(value) {
    if (value === null || value === undefined) return "";
    if (typeof value === "object") {
        try { return JSON.stringify(value); }
        catch (_) { return String(value); }
    }
    return String(value);
}

function makeCell(value, className) {
    const td = document.createElement("td");
    td.textContent = safeValue(value);
    if (className) td.className = className;
    return td;
}

function pick(record, keys, fallback) {
    for (const key of keys) {
        if (record && record[key] !== undefined && record[key] !== null) {
            return record[key];
        }
    }
    return fallback === undefined ? "" : fallback;
}

function addSummaryCard(label, value, foot) {
    const card = document.createElement("div");
    card.className = "card";

    const name = document.createElement("div");
    name.className = "card-label";
    name.textContent = label;

    const number = document.createElement("div");
    number.className = "card-value";
    number.textContent = formatNumber(value);

    const detail = document.createElement("div");
    detail.className = "card-foot";
    detail.textContent = foot || "Records in this audit";

    card.append(name, number, detail);
    document.getElementById("summaryCards").appendChild(card);
}

function renderBarChart(containerId, values) {
    const container = document.getElementById(containerId);
    container.replaceChildren();

    const entries = Object.entries(values || {});
    if (!entries.length) {
        const empty = document.createElement("div");
        empty.className = "empty";
        empty.textContent = "No data available.";
        container.appendChild(empty);
        return;
    }

    const maximum = Math.max(1, ...entries.map(item => Number(item[1]) || 0));

    for (const [label, value] of entries) {
        const row = document.createElement("div");
        row.className = "bar-row";

        const title = document.createElement("div");
        title.className = "bar-label";
        title.textContent = label;

        const track = document.createElement("div");
        track.className = "bar-track";

        const fill = document.createElement("div");
        fill.className = "bar-fill";
        fill.style.width = Math.max(0, (Number(value) || 0) / maximum * 100) + "%";
        track.appendChild(fill);

        const amount = document.createElement("div");
        amount.className = "bar-value";
        amount.textContent = formatNumber(value);

        row.append(title, track, amount);
        container.appendChild(row);
    }
}

function renderMetadata() {
    const container = document.getElementById("auditMetadata");
    const entries = [
        ["Target website", pick(metadata, ["target", "target_site", "site_url"], "Not supplied")],
        ["Audit ID", pick(metadata, ["audit_id"], "Not supplied")],
        ["Crawl status", pick(metadata, ["crawl_status", "status"], "Available data")],
        ["Created at", pick(metadata, ["created_at"], "Not supplied")],
        ["Generated at", snapshot.generated_at || "Not supplied"],
        ["Schema version", pick(metadata, ["schema_version"], snapshot.schema_version)]
    ];

    for (const [label, value] of entries) {
        const key = document.createElement("strong");
        key.textContent = label;

        const content = document.createElement("div");
        content.textContent = safeValue(value);

        container.append(key, content);
    }
}

function getColumns(name) {
    const columns = {
        pages: [
            ["URL", ["url", "requested_url", "normalized_url", "final_url"]],
            ["Status", ["status_code", "http_status", "status"]],
            ["Title", ["title", "meta_title"]],
            ["Description", ["meta_description", "description"]],
            ["Canonical", ["canonical_url", "canonical"]],
            ["Indexability", ["indexability", "indexable"]],
            ["Word count", ["word_count"]],
            ["Depth", ["depth"]]
        ],
        links: [
            ["Source URL", ["source_url", "source"]],
            ["Destination URL", ["destination_url", "target_url", "href"]],
            ["Anchor text", ["anchor_text", "text"]],
            ["Type", ["link_type", "type"]],
            ["Rel", ["rel"]],
            ["Status", ["destination_status", "status_code"]]
        ],
        findings: [
            ["Finding", ["title", "name", "rule_name", "message", "description"]],
            ["Classification", ["classification", "finding_type", "type"]],
            ["Severity", ["severity"]],
            ["Category", ["category", "category_id"]],
            ["Affected URL", ["url", "affected_url", "entity_url"]],
            ["Recommendation", ["recommended_action", "recommendation"]]
        ],
        resources: [
            ["Resource URL", ["url", "resource_url"]],
            ["Type", ["resource_type", "type"]],
            ["Status", ["status_code", "http_status", "status"]],
            ["Content type", ["content_type", "mime_type"]],
            ["Size", ["size_bytes", "content_length"]],
            ["Host", ["host"]]
        ],
        images: [
            ["Image URL", ["url", "image_url", "src"]],
            ["Alt text", ["alt", "alt_text"]],
            ["Width", ["width"]],
            ["Height", ["height"]],
            ["Status", ["status_code", "status"]],
            ["Page URL", ["page_url", "source_url"]]
        ],
        structured_data: [
            ["Page URL", ["page_url", "url"]],
            ["Format", ["format", "syntax"]],
            ["Type", ["schema_type", "type"]],
            ["Parse status", ["parse_status", "status"]],
            ["Entity", ["entity_name", "name"]]
        ],
        diagnostics: [
            ["Stage", ["stage"]],
            ["Category", ["category"]],
            ["Severity", ["severity"]],
            ["Message", ["message", "description", "details"]],
            ["URL", ["url"]],
            ["Source", ["source", "extractor"]],
            ["Retryable", ["retryable"]]
        ]
    };

    return columns[name] || [];
}

function renderDatasetTable(name) {
    const container = document.getElementById("table-" + name);
    if (!container) return;

    container.replaceChildren();

    const records = Array.isArray(datasets[name]) ? datasets[name] : [];
    const columns = getColumns(name);

    const toolbar = document.createElement("div");
    toolbar.className = "toolbar";

    const search = document.createElement("input");
    search.className = "search";
    search.type = "search";
    search.placeholder = "Search " + name.replaceAll("_", " ") + "...";
    search.setAttribute("aria-label", "Search " + name);

    const pageSize = document.createElement("select");
    pageSize.setAttribute("aria-label", "Rows per page");

    [10, 25, 50, 100].forEach(size => {
        const option = document.createElement("option");
        option.value = String(size);
        option.textContent = size + " rows";
        if (size === ''' + str(page_size) + r''') option.selected = true;
        pageSize.appendChild(option);
    });

    toolbar.append(search, pageSize);
    container.appendChild(toolbar);

    const tableWrap = document.createElement("div");
    tableWrap.className = "table-wrap";

    const table = document.createElement("table");
    const thead = document.createElement("thead");
    const headRow = document.createElement("tr");

    columns.forEach((column, index) => {
        const th = document.createElement("th");
        th.textContent = column[0];
        th.title = "Sort by " + column[0];
        th.addEventListener("click", () => {
            sortColumn = index;
            ascending = !ascending;
            render();
        });
        headRow.appendChild(th);
    });

    thead.appendChild(headRow);
    const tbody = document.createElement("tbody");
    table.append(thead, tbody);
    tableWrap.appendChild(table);
    container.appendChild(tableWrap);

    const pagination = document.createElement("div");
    pagination.className = "pagination";

    const pageInfo = document.createElement("span");
    const controls = document.createElement("div");
    controls.className = "pagination-actions";

    const previous = document.createElement("button");
    previous.textContent = "Previous";

    const next = document.createElement("button");
    next.textContent = "Next";

    controls.append(previous, next);
    pagination.append(pageInfo, controls);
    container.appendChild(pagination);

    let currentPage = 1;
    let sortColumn = -1;
    let ascending = true;

    function filteredRecords() {
        const query = search.value.trim().toLowerCase();

        let filtered = records.filter(record => {
            if (!query) return true;
            return columns.some(column =>
                safeValue(pick(record, column[1])).toLowerCase().includes(query)
            ) || safeValue(record).toLowerCase().includes(query);
        });

        if (sortColumn >= 0) {
            const keys = columns[sortColumn][1];
            filtered = filtered.slice().sort((a, b) => {
                const left = safeValue(pick(a, keys)).toLowerCase();
                const right = safeValue(pick(b, keys)).toLowerCase();
                const comparison = left.localeCompare(right, undefined, {
                    numeric: true,
                    sensitivity: "base"
                });
                return ascending ? comparison : -comparison;
            });
        }

        return filtered;
    }

    function render() {
        const filtered = filteredRecords();
        const size = Number(pageSize.value);
        const totalPages = Math.max(1, Math.ceil(filtered.length / size));

        currentPage = Math.min(currentPage, totalPages);

        const start = (currentPage - 1) * size;
        const visible = filtered.slice(start, start + size);

        tbody.replaceChildren();

        for (const record of visible) {
            const row = document.createElement("tr");

            for (const column of columns) {
                const value = pick(record, column[1]);

                if (column[0] === "Severity") {
                    const cell = document.createElement("td");
                    const badge = document.createElement("span");
                    const severity = safeValue(value).toLowerCase();
                    badge.className = "severity " + severity.replace(/[^a-z]/g, "");
                    badge.textContent = safeValue(value) || "Unknown";
                    cell.appendChild(badge);
                    row.appendChild(cell);
                } else {
                    row.appendChild(makeCell(value));
                }
            }

            tbody.appendChild(row);
        }

        if (!visible.length) {
            const row = document.createElement("tr");
            const cell = document.createElement("td");
            cell.colSpan = columns.length || 1;
            cell.className = "empty";
            cell.textContent = records.length
                ? "No matching records."
                : "No records available.";
            row.appendChild(cell);
            tbody.appendChild(row);
        }

        pageInfo.textContent = filtered.length
            ? "Showing " + (start + 1) + "–" +
              Math.min(start + visible.length, filtered.length) +
              " of " + formatNumber(filtered.length)
            : "0 records";

        previous.disabled = currentPage <= 1;
        next.disabled = currentPage >= totalPages;
    }

    search.addEventListener("input", () => {
        currentPage = 1;
        render();
    });

    pageSize.addEventListener("change", () => {
        currentPage = 1;
        render();
    });

    previous.addEventListener("click", () => {
        currentPage--;
        render();
    });

    next.addEventListener("click", () => {
        currentPage++;
        render();
    });

    render();
}

function initialize() {
    const target = pick(
        metadata,
        ["target", "target_site", "site_url"],
        "SEO audit"
    );

    document.getElementById("targetSite").textContent = safeValue(target);
    document.getElementById("generatedAt").textContent =
        "Generated: " + (snapshot.generated_at || "—");

    document.getElementById("crawlStatus").textContent =
        "Status: " + safeValue(summary.crawl_status || "Available data");

    addSummaryCard("Pages", summary.pages, "Discovered pages");
    addSummaryCard("Links", summary.links, "Link occurrences");
    addSummaryCard("Findings", summary.findings, "Analysis findings");
    addSummaryCard("Resources", summary.resources, "Discovered resources");
    addSummaryCard("Diagnostics", summary.diagnostics, "Operational records");

    const severityCounts = summary.severity_counts || {};
    const statusCounts = summary.http_status_counts || {};

    renderBarChart("severityChart", severityCounts);
    renderBarChart("statusChart", statusCounts);
    renderMetadata();

    for (const name of [
        "pages", "links", "findings", "resources",
        "images", "structured_data", "diagnostics"
    ]) {
        const count = (datasets[name] || []).length;
        const badge = document.getElementById("count-" + name);
        if (badge) badge.textContent = formatNumber(count);
        renderDatasetTable(name);
    }

    document.querySelectorAll("[data-section]").forEach(button => {
        button.addEventListener("click", () => {
            const section = button.dataset.section;

            document.querySelectorAll(".nav-button").forEach(item => {
                item.classList.toggle("active", item === button);
            });

            document.querySelectorAll(".section").forEach(item => {
                item.classList.toggle(
                    "active",
                    item.id === "section-" + section
                );
            });
        });
    });
}

initialize();
})();
</script>
</body>
</html>
'''


# ============================================================
# MAIN GENERATION FUNCTION
# ============================================================

def generate_static_dashboard(
    datasets: Mapping[str, Any] | None = None,
    output_dir: str | Path = "output/static_dashboard",
    *,
    data_manager: Any = None,
    query_service: Any = None,
    audit_id: str | None = None,
    metadata: Mapping[str, Any] | None = None,
    summary: Mapping[str, Any] | None = None,
    chart_data: Mapping[str, Any] | None = None,
    output_filename: str = DEFAULT_OUTPUT_FILENAME,
    max_records: int = MAX_DATASET_RECORDS,
    max_asset_bytes: int = MAX_DATA_ASSET_BYTES,
) -> StaticDashboardResult:
    """
    Generate a direct-open, offline HTML dashboard.

    Data sources, in order of precedence:
    1. Explicit datasets mapping.
    2. Canonical query service with audit_id.
    3. Compatible data_manager.

    The dashboard references a local JavaScript data asset.
    It does not need fetch(), XMLHttpRequest or an HTTP server.

    Parameters
    ----------
    datasets:
        Mapping of canonical dataset names to record sequences.

    output_dir:
        Destination directory for the HTML file and data folder.

    data_manager:
        Optional legacy or compatible data manager.

    query_service:
        Optional canonical query service implementing
        get_export_datasets(audit_id, dataset_names=...).

    audit_id:
        Required when query_service is used.

    metadata:
        Audit identity, target, crawl status and coverage metadata.

    summary:
        Optional authoritative summary values.

    chart_data:
        Optional precomputed chart payload.

    output_filename:
        Plain HTML filename.

    max_records:
        Maximum records accepted per dataset.

    max_asset_bytes:
        Maximum serialized JavaScript data asset size.

    Returns
    -------
    StaticDashboardResult
        HTML path, JavaScript data path, manifest path,
        dataset counts and generation metadata.
    """

    LOGGER.info(
        "Starting static offline dashboard generation."
    )

    filename = _validate_output_filename(
        output_filename
    )

    if (
        isinstance(max_asset_bytes, bool)
        or not isinstance(max_asset_bytes, int)
        or max_asset_bytes < 1
    ):
        raise StaticDashboardDataError(
            "max_asset_bytes must be a positive integer."
        )

    warnings: list[str] = []

    # --------------------------------------------------------
    # 1. Retrieve canonical datasets
    # --------------------------------------------------------

    if datasets is not None:

        if not isinstance(datasets, Mapping):
            raise StaticDashboardDataError(
                "datasets must be a mapping."
            )

        source_datasets = dict(datasets)

    elif query_service is not None:

        if not isinstance(audit_id, str) or not audit_id.strip():
            raise StaticDashboardDataError(
                "audit_id is required when using query_service."
            )

        source_datasets = _load_query_service_data(
            query_service,
            audit_id.strip(),
        )

    elif data_manager is not None:

        source_datasets = _extract_from_data_manager(
            data_manager
        )

    else:

        raise StaticDashboardDataError(
            "Supply datasets, query_service with audit_id, "
            "or a compatible data_manager."
        )

    # --------------------------------------------------------
    # 2. Normalize canonical records
    # --------------------------------------------------------

    normalized = normalize_datasets(
        source_datasets,
        max_records=max_records,
    )

    unknown_datasets = sorted(
        str(name)
        for name in source_datasets
        if name not in SUPPORTED_DATASETS
    )

    if unknown_datasets:

        warnings.append(
            "Unsupported datasets were ignored: "
            + ", ".join(unknown_datasets)
        )

    dataset_counts = {
        name: len(records)
        for name, records in normalized.items()
    }

    total_records = sum(
        dataset_counts.values()
    )

    # --------------------------------------------------------
    # 3. Normalize metadata
    # --------------------------------------------------------

    if metadata is not None and not isinstance(metadata, Mapping):
        raise StaticDashboardDataError(
            "metadata must be a mapping."
        )

    normalized_metadata = _json_safe(
        dict(metadata or {})
    )

    if not isinstance(normalized_metadata, dict):
        normalized_metadata = {}

    if audit_id and "audit_id" not in normalized_metadata:
        normalized_metadata["audit_id"] = audit_id

    if "target" not in normalized_metadata:
        normalized_metadata["target"] = (
            normalized_metadata.get("target_site")
            or normalized_metadata.get("site_url")
            or "Not supplied"
        )

    if "crawl_status" not in normalized_metadata:
        normalized_metadata["crawl_status"] = (
            normalized_metadata.get("status")
            or "Available data"
        )

    generated_at = _timestamp()

    normalized_metadata.setdefault(
        "generated_at",
        generated_at,
    )

    # --------------------------------------------------------
    # 4. Build summary and chart data
    # --------------------------------------------------------

    calculated_summary = _build_summary(
        normalized,
        normalized_metadata,
    )

    if summary is not None:

        if not isinstance(summary, Mapping):
            raise StaticDashboardDataError(
                "summary must be a mapping."
            )

        # Supplied canonical summary values take precedence.
        calculated_summary.update(
            _json_safe(dict(summary))
        )

    if chart_data is not None:

        if not isinstance(chart_data, Mapping):
            raise StaticDashboardDataError(
                "chart_data must be a mapping."
            )

        prepared_chart_data = _json_safe(
            dict(chart_data)
        )

    else:

        prepared_chart_data = _prepare_charts(
            normalized,
            normalized_metadata,
            warnings,
        )

    # --------------------------------------------------------
    # 5. Build JavaScript asset
    # --------------------------------------------------------

    data_asset = _build_data_asset(
        normalized,
        normalized_metadata,
        calculated_summary,
        prepared_chart_data,
        generated_at,
    )

    data_size = len(
        data_asset.encode("utf-8")
    )

    if data_size > max_asset_bytes:
        raise StaticDashboardDataError(
            f"The generated dashboard data asset is {data_size:,} bytes, "
            f"exceeding the configured limit of {max_asset_bytes:,} bytes. "
            "Increase max_asset_bytes or export a smaller dataset."
        )

    # --------------------------------------------------------
    # 6. Prepare output paths
    # --------------------------------------------------------

    try:

        destination = Path(
            output_dir
        ).expanduser().resolve()

        data_directory = (
            destination / DEFAULT_DATA_DIRECTORY
        )

        destination.mkdir(
            parents=True,
            exist_ok=True,
        )

        data_directory.mkdir(
            parents=True,
            exist_ok=True,
        )

    except OSError as exc:

        raise StaticDashboardExportError(
            f"Unable to create dashboard output directories: {exc}"
        ) from exc

    output_path = destination / filename

    data_path = (
        data_directory / DEFAULT_DATA_FILENAME
    )

    manifest_path = (
        data_directory / DATA_MANIFEST_FILENAME
    )

    # The fixed relative path works for file:// and HTTP serving.
    relative_data_path = (
        f"{DEFAULT_DATA_DIRECTORY}/{DEFAULT_DATA_FILENAME}"
    )

    # --------------------------------------------------------
    # 7. Build HTML
    # --------------------------------------------------------

    html = _build_html(
        output_filename=filename,
        target=str(
            normalized_metadata.get("target", "")
        ),
        generated_at=generated_at,
        data_script_path=relative_data_path,
        page_size=DEFAULT_PAGE_SIZE,
    )

    # --------------------------------------------------------
    # 8. Build data manifest
    # --------------------------------------------------------

    data_manifest = {
        "dashboard_version": DASHBOARD_VERSION,
        "generated_at": generated_at,
        "audit_id": normalized_metadata.get(
            "audit_id"
        ),
        "target": normalized_metadata.get(
            "target"
        ),
        "data_file": DEFAULT_DATA_FILENAME,
        "data_file_bytes": data_size,
        "load_method": "relative-local-script",
        "requires_http_server": False,
        "requires_internet": False,
        "requires_browser_fetch": False,
        "dataset_counts": dataset_counts,
        "total_records": total_records,
    }

    # --------------------------------------------------------
    # 9. Write assets
    # --------------------------------------------------------

    try:

        _write_text_atomic(
            data_path,
            data_asset,
        )

        _write_json_atomic(
            manifest_path,
            data_manifest,
        )

        _write_text_atomic(
            output_path,
            html,
        )

    except Exception:

        LOGGER.exception(
            "Static dashboard generation failed."
        )

        raise

    total_size = (
        output_path.stat().st_size
        + data_path.stat().st_size
        + manifest_path.stat().st_size
    )

    LOGGER.info(
        "Static offline dashboard generated: %s",
        output_path,
    )

    return StaticDashboardResult(
        output_path=output_path,
        data_path=data_path,
        manifest_path=manifest_path,
        generated_at=generated_at,
        dataset_counts=dataset_counts,
        summary=calculated_summary,
        total_records=total_records,
        total_size_bytes=total_size,
        warnings=warnings,
        success=True,
    )


# ============================================================
# CONVENIENCE FUNCTIONS
# ============================================================

def generate_static_dashboard_from_manager(
    data_manager: Any,
    output_dir: str | Path = "output/static_dashboard",
    **kwargs: Any,
) -> StaticDashboardResult:
    """Generate an offline dashboard from a compatible data manager."""

    return generate_static_dashboard(
        datasets=None,
        data_manager=data_manager,
        output_dir=output_dir,
        **kwargs,
    )


def generate_static_dashboard_from_query_service(
    query_service: Any,
    audit_id: str,
    output_dir: str | Path = "output/static_dashboard",
    **kwargs: Any,
) -> StaticDashboardResult:
    """Generate an offline dashboard from the canonical query service."""

    return generate_static_dashboard(
        datasets=None,
        query_service=query_service,
        audit_id=audit_id,
        output_dir=output_dir,
        **kwargs,
    )


# ============================================================
# PUBLIC EXPORTS
# ============================================================

__all__ = [
    "StaticDashboardError",
    "StaticDashboardDataError",
    "StaticDashboardExportError",
    "StaticDashboardResult",
    "SUPPORTED_DATASETS",
    "DISPLAY_DATASETS",
    "normalize_datasets",
    "generate_static_dashboard",
    "generate_static_dashboard_from_manager",
    "generate_static_dashboard_from_query_service",
]
