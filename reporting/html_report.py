
"""
HTML reporting module for SEO Auditor.

F052 - reporting/html_report.py

Responsibilities:
- Normalize reporting datasets.
- Build dashboard summary metrics.
- Prepare chart data.
- Render the F051 Jinja2 dashboard template.
- Generate a standalone local HTML report.
- Export companion JSON datasets for large reports.
- Preserve partial-data and diagnostic information.
- Safely handle untrusted crawled website content.

This module does not crawl websites or perform SEO analysis.
"""

from __future__ import annotations

import json
import logging
import math
import os
import re
import tempfile

from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date, datetime, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any
from urllib.parse import urlparse


LOGGER = logging.getLogger(__name__)

DEFAULT_TEMPLATE_NAME = "dashboard.html"
DEFAULT_OUTPUT_NAME = "dashboard.html"
DEFAULT_DATA_DIRECTORY = "dashboard_data"

SUPPORTED_DATASETS = (
    "pages",
    "links",
    "resources",
    "page_resources",
    "images",
    "structured_data",
    "issues",
    "findings",
    "diagnostics",
)

MAX_TEMPLATE_FILE_SIZE = 20 * 1024 * 1024
MAX_JSON_FILE_SIZE = 100 * 1024 * 1024

DEFAULT_TEMPLATE_ROWS = 50000

SEVERITY_LEVELS = (
    "critical",
    "high",
    "medium",
    "low",
    "info",
)


# ============================================================
# EXCEPTIONS
# ============================================================


class HTMLReportError(Exception):
    """Base exception for HTML report generation."""


class HTMLTemplateError(HTMLReportError):
    """Raised when the dashboard template cannot be loaded."""


class HTMLDataError(HTMLReportError):
    """Raised when reporting data cannot be normalized."""


class HTMLExportError(HTMLReportError):
    """Raised when the dashboard cannot be written."""


# ============================================================
# RESULT MODEL
# ============================================================


@dataclass
class HTMLReportResult:
    """Information about a generated HTML report."""

    output_path: Path

    generated_at: str

    dataset_counts: dict[str, int] = field(
        default_factory=dict
    )

    summary: dict[str, Any] = field(
        default_factory=dict
    )

    companion_files: list[Path] = field(
        default_factory=list
    )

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
            "dataset_counts": self.dataset_counts,
            "summary": self.summary,
            "companion_files": [
                str(path)
                for path in self.companion_files
            ],
            "warnings": self.warnings,
        }


# ============================================================
# GENERAL HELPERS
# ============================================================


def _utc_now() -> datetime:
    """Return the current UTC datetime."""

    return datetime.now(timezone.utc)


def _timestamp() -> str:
    """Return an ISO-8601 UTC timestamp."""

    return _utc_now().isoformat(timespec="seconds")


def _is_missing(value: Any) -> bool:
    """Check whether a value represents missing information."""

    return value is None


def _to_number(value: Any, default: float = 0.0) -> float:
    """Convert a value to a finite floating-point number."""

    if value is None:
        return default

    try:
        number = float(value)

    except (TypeError, ValueError, OverflowError):
        return default

    if not math.isfinite(number):
        return default

    return number


def _to_int(value: Any, default: int = 0) -> int:
    """Convert a value to an integer safely."""

    try:
        return int(value)

    except (TypeError, ValueError, OverflowError):
        return default


def _get(record: Any, *keys: str, default: Any = None) -> Any:
    """Retrieve the first available field from a record."""

    if isinstance(record, Mapping):

        for key in keys:

            value = record.get(key)

            if value is not None:
                return value

    return default


def _as_records(value: Any, dataset_name: str) -> list[dict[str, Any]]:
    """
    Normalize a dataset into a list of dictionaries.

    Supported inputs:
    - list of dictionaries
    - tuple of dictionaries
    - list of mapping-compatible records
    - None for an empty dataset

    Strings and arbitrary iterators are intentionally rejected.
    """

    if value is None:
        return []

    if isinstance(value, Mapping):
        raise HTMLDataError(
            f"Dataset '{dataset_name}' must be a sequence "
            "of records, not a single dictionary."
        )

    if isinstance(value, (str, bytes)):
        raise HTMLDataError(
            f"Dataset '{dataset_name}' cannot be a string."
        )

    if not isinstance(value, Sequence):
        raise HTMLDataError(
            f"Dataset '{dataset_name}' must be a list or tuple."
        )

    records: list[dict[str, Any]] = []

    for index, record in enumerate(value):

        if not isinstance(record, Mapping):

            raise HTMLDataError(
                f"Invalid record at {dataset_name}[{index}]. "
                "Each record must be a mapping."
            )

        records.append(dict(record))

    return records


def _json_safe(value: Any) -> Any:
    """
    Convert Python values into JSON-compatible values.

    Handles datetime, Decimal, Path, sets and nested records.
    """

    if value is None:
        return None

    if isinstance(value, (str, int, bool)):
        return value

    if isinstance(value, float):

        if not math.isfinite(value):
            return None

        return value

    if isinstance(value, Decimal):

        if not value.is_finite():
            return None

        return float(value)

    if isinstance(value, (datetime, date)):
        return value.isoformat()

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

    if hasattr(value, "item"):

        try:
            return _json_safe(value.item())

        except (TypeError, ValueError):
            pass

    return str(value)


def _safe_filename(value: str) -> str:
    """Create a safe filename component."""

    cleaned = re.sub(
        r"[^a-zA-Z0-9_-]+",
        "_",
        str(value)
    )

    return cleaned.strip("_") or "report"


def _safe_output_path(
    output_dir: Path,
    filename: str,
) -> Path:
    """Resolve an output path and prevent directory traversal."""

    output_dir = output_dir.resolve()

    candidate = (
        output_dir / filename
    ).resolve()

    if candidate.parent != output_dir:

        raise HTMLExportError(
            "The requested output filename escapes "
            "the configured output directory."
        )

    return candidate


# ============================================================
# DATASET NORMALIZATION
# ============================================================


def normalize_datasets(
    datasets: Mapping[str, Any],
) -> dict[str, list[dict[str, Any]]]:
    """
    Normalize all dashboard datasets.

    Missing datasets are represented by empty lists.
    Unknown datasets are ignored with a warning at the caller.

    Findings are also exposed as issues when no separate
    issues dataset has been supplied, preserving compatibility
    with the existing dashboard template.
    """

    if not isinstance(datasets, Mapping):

        raise HTMLDataError(
            "datasets must be a dictionary or mapping."
        )

    normalized: dict[str, list[dict[str, Any]]] = {}

    for name in SUPPORTED_DATASETS:

        normalized[name] = _as_records(
            datasets.get(name),
            name,
        )

    # The existing dashboard uses the "issues" dataset.
    # Analysis modules may instead supply "findings".
    # Preserve both datasets while providing a fallback.
    if not normalized["issues"] and normalized["findings"]:

        normalized["issues"] = list(
            normalized["findings"]
        )

    return normalized


def _extract_datasets_from_manager(
    manager: Any,
) -> dict[str, Any]:
    """
    Retrieve datasets from a data manager when possible.

    Supported manager interfaces:
    - get_dataset(name)
    - get_all_datasets()
    - datasets attribute
    - data attribute

    Explicit datasets supplied by the caller take precedence.
    """

    if manager is None:
        return {}

    if isinstance(manager, Mapping):
        return dict(manager)

    if hasattr(manager, "get_all_datasets"):

        method = getattr(
            manager,
            "get_all_datasets"
        )

        if callable(method):

            result = method()

            if isinstance(result, Mapping):
                return dict(result)

    for attribute in ("datasets", "data"):

        value = getattr(
            manager,
            attribute,
            None
        )

        if isinstance(value, Mapping):
            return dict(value)

    if hasattr(manager, "get_dataset"):

        method = getattr(
            manager,
            "get_dataset"
        )

        if callable(method):

            result = {}

            for name in SUPPORTED_DATASETS:

                try:

                    result[name] = method(name)

                except (KeyError, LookupError):
                    result[name] = []

            return result

    raise HTMLDataError(
        "Unable to retrieve datasets from the supplied "
        "data manager. Supply a datasets dictionary instead."
    )


# ============================================================
# SUMMARY METRICS
# ============================================================

def _is_actionable_issue(
    issue: Mapping[str, Any],
) -> bool:
    """
    Determine whether a record is a sufficiently supported
    actionable SEO issue.

    Analysis results and informational observations are
    not automatically counted as confirmed issues.
    """

    record_type = str(
        _get(
            issue,
            "record_type",
            "finding_type",
            default="",
        )
    ).strip().lower()

    explicit_issue = (
        record_type in {
            "issue",
            "finding",
            "seo_issue",
            "actionable_issue",
        }
        or issue.get("is_issue") is True
    )

    if not explicit_issue:
        return False

    title = _get(
        issue,
        "title",
        "name",
        "rule_name",
    )

    severity = _get(
        issue,
        "severity",
    )

    evidence = _get(
        issue,
        "evidence",
        default=None,
    )

    recommendation = _get(
        issue,
        "recommendation",
        "recommended_action",
        "fix",
    )

    affected_scope = _get(
        issue,
        "url",
        "page_url",
        "page_id",
    )

    site_wide = issue.get("site_wide") is True

    return bool(
        title
        and severity
        and evidence
        and recommendation
        and (affected_scope or site_wide)
    )

def _count_status(
    pages: list[dict[str, Any]],
    predicate: Any,
) -> int:
    """Count page records matching an HTTP status predicate."""

    count = 0

    for page in pages:

        status = _to_int(
            _get(
                page,
                "status_code",
                "status",
                "http_status",
                default=0,
            )
        )

        if predicate(status):
            count += 1

    return count


def _is_indexable(page: Mapping[str, Any]) -> bool | None:
    """Interpret an indexability field without guessing missing values."""

    value = _get(
        page,
        "indexable",
        "is_indexable",
        "indexability",
    )

    if isinstance(value, bool):
        return value

    if value is None:
        return None

    normalized = str(value).strip().lower()

    if normalized in (
        "true",
        "yes",
        "indexable",
        "1",
    ):
        return True

    if normalized in (
        "false",
        "no",
        "non-indexable",
        "not indexable",
        "0",
    ):
        return False

    return None


def _build_summary(
    datasets: dict[str, list[dict[str, Any]]],
    supplied_summary: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """
    Build summary metrics from normalized records.

    Explicitly supplied summary metrics take precedence.
    """

    supplied = (
        dict(supplied_summary)
        if isinstance(supplied_summary, Mapping)
        else {}
    )

    pages = datasets["pages"]
    links = datasets["links"]
    resources = datasets["resources"]
    issues = datasets["issues"]
    diagnostics = datasets["diagnostics"]

    internal_links = 0
    external_links = 0
    unknown_scope_links = 0
    broken_links = 0

    for link in links:

        scope = str(
            _get(
                link,
                "scope",
                default="",
            )
        ).strip().lower()

        is_internal = _get(
            link,
            "is_internal",
            default=None,
        )

        is_external = _get(
            link,
            "is_external",
            default=None,
        )

        # Explicit boolean fields take precedence.
        if is_internal is True:
            internal_links += 1

        elif is_external is True:
            external_links += 1

        elif scope == "internal":
            internal_links += 1

        elif scope == "external":
            external_links += 1

        else:

            # Fall back to comparing actual source and
            # destination hosts when classification is absent.
            source = _get(
                link,
                "source_page_url",
                "source_url",
                "source",
                "from",
                default="",
            )

            destination = _get(
                link,
                "resolved_url",
                "destination_url",
                "target_url",
                "normalized_url",
                "to",
                default="",
            )

            source_host = urlparse(
                str(source)
            ).netloc.lower()

            destination_host = urlparse(
                str(destination)
            ).netloc.lower()

            if (
                source_host
                and destination_host
                and source_host == destination_host
            ):
                internal_links += 1

            elif destination_host:
                external_links += 1

            else:
                unknown_scope_links += 1

        # Only count a broken link when an actual destination
        # HTTP response status has been observed.
        destination_status = _get(
            link,
            "destination_status",
            "status_code",
            "status",
            default=None,
        )

        destination_state = str(
            _get(
                link,
                "destination_status_state",
                default="",
            )
        ).strip().lower()

        if (
            destination_status is not None
            and destination_state not in (
                "not_observed",
                "not_checked",
                "unknown",
                "not_applicable",
            )
            and _to_int(destination_status) >= 400
        ):
            broken_links += 1

    successful_pages = _count_status(
        pages,
        lambda status: 200 <= status < 300,
    )

    redirected_pages = _count_status(
        pages,
        lambda status: 300 <= status < 400,
    )

    failed_pages = _count_status(
        pages,
        lambda status: status >= 400,
    )

    indexability_values = [
        _is_indexable(page)
        for page in pages
    ]

    known_indexability = [
        value
        for value in indexability_values
        if value is not None
    ]

    indexable_pages = sum(
        value is True
        for value in known_indexability
    )

    non_indexable_pages = sum(
        value is False
        for value in known_indexability
    )

    actionable_issues = [
        issue
        for issue in issues
        if _is_actionable_issue(issue)
    ]

    analysis_records = [
        issue
        for issue in issues
        if not _is_actionable_issue(issue)
    ]

    severity_counts = Counter()

    for issue in actionable_issues:

        severity = str(
            _get(
                issue,
                "severity",
                default="unknown",
            )
        ).strip().lower()

        severity_counts[severity] += 1

    analysis_severity_counts = Counter()

    for record in analysis_records:

        severity = str(
            _get(
                record,
                "severity",
                default="unknown",
            )
        ).strip().lower()

        analysis_severity_counts[severity] += 1

    diagnostic_status_counts = Counter()

    for diagnostic in diagnostics:

        details = _get(
            diagnostic,
            "details",
            default={},
        )

        if not isinstance(details, Mapping):
            details = {}

        status = str(
            _get(
                diagnostic,
                "status",
                default=_get(
                    details,
                    "status",
                    default="unknown",
                ),
            )
        ).strip().lower()

        category = str(
            _get(
                diagnostic,
                "category",
                "code",
                default="",
            )
        ).strip().lower()

        blocked_flag = (
            diagnostic.get("blocked") is True
        )

        is_rate_limited = (
            "rate_limit" in category
            or "rate-limited" in category
            or "rate_limited" in category
            or "circuit_open" in category
        )

        is_blocked = (
            blocked_flag
            or status == "blocked"
            or is_rate_limited
        )

        is_partial = (
            diagnostic.get("partial") is True
            or status == "partial"
        )

        is_skipped = (
            status == "skipped"
            or status.startswith("skipped_")
        )

        is_failed = (
            status in ("failed", "error")
            and not is_blocked
            and not is_skipped
        )

        if is_blocked:
            diagnostic_status_counts["blocked"] += 1

        elif is_partial:
            diagnostic_status_counts["partial"] += 1

        elif is_skipped:
            diagnostic_status_counts["skipped"] += 1

        elif is_failed:
            diagnostic_status_counts["failed"] += 1

        else:
            diagnostic_status_counts["other"] += 1

    failed_resources = sum(
        _to_int(
            _get(
                resource,
                "status_code",
                "status",
                default=0,
            )
        ) >= 400
        for resource in resources
    )

    # Use a real discovery count when available.
    # Never assume that the number of stored page records
    # equals the number of discovered or scheduled URLs.

    discovered_raw = supplied.get(
        "total_discovered",
        supplied.get("discovered_count"),
    )

    scheduled_raw = supplied.get(
        "crawl_scheduled_count",
        supplied.get("scheduled_count"),
    )

    total_discovered = (
        _to_int(discovered_raw)
        if discovered_raw is not None
        else None
    )

    total_scheduled = (
        _to_int(scheduled_raw)
        if scheduled_raw is not None
        else None
    )

    coverage_denominator = (
        total_discovered
        if total_discovered is not None and total_discovered > 0
        else total_scheduled
    )

    crawl_coverage = supplied.get(
        "crawl_coverage_percent"
    )

    if crawl_coverage is None:

        if (
            coverage_denominator is not None
            and coverage_denominator > 0
        ):

            crawl_coverage = (
                len(pages) / coverage_denominator
            ) * 100

        else:
            crawl_coverage = None

    calculated = {
        "total_pages": len(pages),
        "successful_pages": successful_pages,
        "redirected_pages": redirected_pages,
        "failed_pages": failed_pages,
        "total_links": len(links),
        "internal_links": internal_links,
        "external_links": external_links,
        "broken_links": broken_links,
        "total_resources": len(resources),
        "failed_resources": failed_resources,
        "total_images": sum(
            "image" in str(
                _get(
                    resource,
                    "resource_type",
                    "type",
                    default="",
                )
            ).lower()
            for resource in resources
        ),
        "third_party_resources": sum(
            (
                resource.get("third_party") is True
                or resource.get("is_third_party") is True
            )
            for resource in resources
        ),
        # Confirmed actionable issues only.
        "total_issues": len(actionable_issues),

        "critical_issues": severity_counts["critical"],
        "high_issues": severity_counts["high"],
        "medium_issues": severity_counts["medium"],
        "low_issues": severity_counts["low"],

        # Preserve analysis results separately.
        "total_analysis_records": len(analysis_records),
        "analysis_info_records": analysis_severity_counts["info"],
        "analysis_warning_records": analysis_severity_counts["warning"],
        "analysis_unknown_records": analysis_severity_counts["unknown"],
        "total_diagnostics": len(diagnostics),
        "failed_operations": (
            diagnostic_status_counts["failed"]
            + diagnostic_status_counts["error"]
        ),
        "blocked_operations": diagnostic_status_counts["blocked"],
        "skipped_operations": diagnostic_status_counts["skipped"],
        "partial_operations": diagnostic_status_counts["partial"],
        "indexable_pages": indexable_pages,
        "non_indexable_pages": non_indexable_pages,
        "known_indexability_pages": len(known_indexability),
        "total_discovered": total_discovered,
        "total_scheduled": total_scheduled,
        "crawl_coverage_denominator": coverage_denominator,

        "crawl_coverage_percent": (
            round(_to_number(crawl_coverage), 2)
            if crawl_coverage is not None
            else None
        ),
    }

    category_counts = Counter()

    for issue in issues:

        if not _is_actionable_issue(issue):
            continue

        category = str(
            _get(
                issue,
                "category",
                default="",
            )
        ).strip()

        if category:
            category_counts[category] += 1

    return calculated


# ============================================================
# CHART DATA
# ============================================================


def _build_chart_data(
    datasets: dict[str, list[dict[str, Any]]],
    supplied_chart_data: Mapping[str, Any] | None = None,
) -> dict[str, list[dict[str, Any]]]:
    """
    Prepare chart data for the dashboard.

    Chart values are counts derived from observed records.
    """

    supplied = (
        dict(supplied_chart_data)
        if isinstance(supplied_chart_data, Mapping)
        else {}
    )

    pages = datasets["pages"]
    issues = datasets["issues"]

    status_counts = Counter()

    for page in pages:

        status = _to_int(
            _get(
                page,
                "status_code",
                "status",
                "http_status",
                default=0,
            )
        )

        if status:
            status_counts[str(status)] += 1

        else:
            status_counts["Unknown"] += 1

    severity_counts = Counter()

    for issue in issues:

        if not _is_actionable_issue(issue):
            continue

        severity = str(
            _get(
                issue,
                "severity",
                default="Unknown",
            )
        ).strip().title()

        severity_counts[severity] += 1

    category_counts = Counter()

    for issue in issues:

        if not _is_actionable_issue(issue):
            continue

        category = str(
            _get(
                issue,
                "category",
                default="",
            )
        ).strip()

        if category:
            category_counts[category] += 1

    def build_items(counter: Counter) -> list[dict[str, Any]]:

        total = sum(counter.values())

        result = []

        for label, count in sorted(
            counter.items(),
            key=lambda item: item[1],
            reverse=True,
        ):

            result.append({
                "label": label,
                "value": count,
                "percent": (
                    round(count / total * 100, 2)
                    if total
                    else 0
                ),
            })

        return result

    result = {
        "status_codes": build_items(status_counts),
        "severity": build_items(severity_counts),
        "categories": build_items(category_counts),
    }

    # Preserve explicitly supplied chart groups when valid.
    for key in ("status_codes", "severity", "categories"):

        custom_items = supplied.get(key)

        if isinstance(custom_items, Sequence) and not isinstance(
            custom_items,
            (str, bytes),
        ):

            result[key] = [
                dict(item)
                for item in custom_items
                if isinstance(item, Mapping)
            ]

    return result


# ============================================================
# ISSUE CATEGORIES
# ============================================================


def _build_issue_categories(
    issues: list[dict[str, Any]],
) -> list[str]:
    """Return unique sorted issue categories."""

    categories = set()

    for issue in issues:

        category = _get(
            issue,
            "category",
            default=None,
        )

        if category is not None:

            text = str(category).strip()

            if text:
                categories.add(text)

    return sorted(
        categories,
        key=str.casefold,
    )


# ============================================================
# DATA EXPORT
# ============================================================


def _write_json_atomic(
    path: Path,
    payload: Any,
) -> None:
    """
    Write JSON through a temporary file and atomic replacement.

    This reduces the chance of leaving a partially written
    companion file if generation fails.
    """

    path.parent.mkdir(
        parents=True,
        exist_ok=True,
    )

    temporary_path: Path | None = None

    try:

        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            newline="\n",
            suffix=".tmp",
            prefix=".seo_audit_",
            dir=path.parent,
            delete=False,
        ) as handle:

            temporary_path = Path(
                handle.name
            )

            json.dump(
                _json_safe(payload),
                handle,
                ensure_ascii=False,
                indent=2,
                allow_nan=False,
            )

            handle.write("\n")

            handle.flush()

            os.fsync(
                handle.fileno()
            )

        os.replace(
            temporary_path,
            path,
        )

    except (OSError, TypeError, ValueError) as exc:

        if temporary_path is not None:

            try:
                temporary_path.unlink(
                    missing_ok=True
                )

            except OSError:
                pass

        raise HTMLExportError(
            f"Unable to write JSON file '{path}': {exc}"
        ) from exc


def export_companion_datasets(
    datasets: dict[str, list[dict[str, Any]]],
    output_dir: Path,
) -> list[Path]:
    """
    Export normalized datasets as separate JSON files.

    The files provide a machine-readable companion to the
    dashboard and help avoid making the HTML the only copy
    of the report data.
    """

    data_dir = (
        output_dir / DEFAULT_DATA_DIRECTORY
    )

    data_dir.mkdir(
        parents=True,
        exist_ok=True,
    )

    written_files: list[Path] = []

    for dataset_name in SUPPORTED_DATASETS:

        records = datasets[dataset_name]

        filename = (
            f"{dataset_name}.json"
        )

        path = _safe_output_path(
            data_dir,
            filename,
        )

        _write_json_atomic(
            path,
            records,
        )

        written_files.append(path)

    manifest = {
        "generated_at": _timestamp(),
        "format": "json",
        "datasets": {
            name: {
                "file": f"{name}.json",
                "record_count": len(records),
            }
            for name, records in datasets.items()
        },
    }

    manifest_path = _safe_output_path(
        data_dir,
        "manifest.json",
    )

    _write_json_atomic(
        manifest_path,
        manifest,
    )

    written_files.append(
        manifest_path
    )

    return written_files


# ============================================================
# TEMPLATE LOADING
# ============================================================


def _resolve_template_path(
    template_path: str | Path | None = None,
) -> Path:
    """Locate the dashboard template."""

    if template_path is not None:

        candidate = Path(
            template_path
        ).expanduser().resolve()

        if not candidate.is_file():

            raise HTMLTemplateError(
                f"Dashboard template does not exist: {candidate}"
            )

        return candidate

    project_root = Path(__file__).resolve().parent.parent

    candidate = (
        project_root
        / "reporting"
        / "templates"
        / DEFAULT_TEMPLATE_NAME
    )

    if candidate.is_file():
        return candidate

    raise HTMLTemplateError(
        "Dashboard template was not found. Expected: "
        f"{candidate}"
    )


def _load_jinja_environment(template_path: Path):
    """Create a Jinja2 environment with HTML autoescaping."""

    try:

        from jinja2 import (
            Environment,
            FileSystemLoader,
            StrictUndefined,
            select_autoescape,
        )

    except ImportError as exc:

        raise HTMLTemplateError(
            "Jinja2 is required for HTML report generation. "
            "Install the dependencies from requirements.txt."
        ) from exc

    environment = Environment(
        loader=FileSystemLoader(
            str(template_path.parent)
        ),
        autoescape=select_autoescape(
            enabled_extensions=("html", "htm", "xml"),
            default_for_string=True,
        ),
        undefined=StrictUndefined,
        trim_blocks=True,
        lstrip_blocks=True,
    )

    return environment


# ============================================================
# TEMPLATE CONTEXT
# ============================================================


def build_template_context(
    datasets: dict[str, list[dict[str, Any]]],
    metadata: Mapping[str, Any] | None = None,
    summary: Mapping[str, Any] | None = None,
    chart_data: Mapping[str, Any] | None = None,
    crawl_configuration: Mapping[str, Any] | None = None,
    limitations: Sequence[str] | None = None,
    export_warnings: Sequence[str] | None = None,
    crawl_status: str = "Available data",
    partial_data: bool = False,
    dashboard_version: str = "1.0",
) -> dict[str, Any]:
    """Build all variables expected by dashboard.html."""

    metadata_dict = (
        dict(metadata)
        if isinstance(metadata, Mapping)
        else {}
    )

    configuration_dict = (
        dict(crawl_configuration)
        if isinstance(crawl_configuration, Mapping)
        else {}
    )

    limitations_list = [
        str(item)
        for item in (limitations or [])
        if item is not None
    ]

    warnings_list = [
        str(item)
        for item in (export_warnings or [])
        if item is not None
    ]

    summary_data = _build_summary(
        datasets,
        summary,
    )

    charts = _build_chart_data(
        datasets,
        chart_data,
    )

    generated_at = _timestamp()

    return {
        "metadata": metadata_dict,
        "summary": summary_data,
        "chart_data": charts,

        "pages": datasets["pages"],
        "links": datasets["links"],
        "resources": datasets["resources"],
        "page_resources": datasets["page_resources"],
        "images": datasets["images"],
        "structured_data": datasets["structured_data"],
        "issues": datasets["issues"],
        "findings": datasets["findings"],
        "diagnostics": datasets["diagnostics"],

        "issue_categories": _build_issue_categories(
            datasets["issues"]
        ),

        "generated_at": generated_at,

        "crawl_status": crawl_status,
        "partial_data": bool(partial_data),

        "crawl_configuration": configuration_dict,
        "limitations": limitations_list,
        "export_warnings": warnings_list,

        "dashboard_version": dashboard_version,
    }


# ============================================================
# HTML RENDERING
# ============================================================


def render_dashboard(
    context: Mapping[str, Any],
    template_path: str | Path | None = None,
) -> str:
    """
    Render the dashboard template into HTML.

    Jinja2 autoescaping protects HTML text and attributes
    containing untrusted crawled website content.
    """

    if not isinstance(context, Mapping):

        raise HTMLDataError(
            "Dashboard context must be a mapping."
        )

    resolved_template = _resolve_template_path(
        template_path
    )

    try:

        file_size = resolved_template.stat().st_size

    except OSError as exc:

        raise HTMLTemplateError(
            f"Unable to inspect dashboard template: {exc}"
        ) from exc

    if file_size > MAX_TEMPLATE_FILE_SIZE:

        raise HTMLTemplateError(
            "Dashboard template exceeds the configured "
            "maximum file size."
        )

    environment = _load_jinja_environment(
        resolved_template
    )

    try:

        template = environment.get_template(
            resolved_template.name
        )

        rendered_html = template.render(
            **dict(context)
        )

    except Exception as exc:

        raise HTMLTemplateError(
            f"Dashboard template rendering failed: {exc}"
        ) from exc

    if not rendered_html.strip():

        raise HTMLTemplateError(
            "The rendered dashboard is empty."
        )

    if not rendered_html.lstrip().upper().startswith(
        "<!DOCTYPE HTML>"
    ):

        LOGGER.warning(
            "Rendered dashboard does not begin with a standard "
            "HTML document declaration."
        )

    return rendered_html


# ============================================================
# HTML FILE WRITING
# ============================================================


def _write_html_atomic(
    output_path: Path,
    html_content: str,
) -> None:
    """Write HTML using a temporary file and atomic replacement."""

    output_path.parent.mkdir(
        parents=True,
        exist_ok=True,
    )

    temporary_path: Path | None = None

    try:

        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            newline="\n",
            suffix=".tmp",
            prefix=".seo_dashboard_",
            dir=output_path.parent,
            delete=False,
        ) as handle:

            temporary_path = Path(
                handle.name
            )

            handle.write(
                html_content
            )

            handle.flush()

            os.fsync(
                handle.fileno()
            )

        os.replace(
            temporary_path,
            output_path,
        )

    except OSError as exc:

        if temporary_path is not None:

            try:
                temporary_path.unlink(
                    missing_ok=True
                )

            except OSError:
                pass

        raise HTMLExportError(
            f"Unable to write HTML report '{output_path}': {exc}"
        ) from exc


# ============================================================
# MAIN REPORT GENERATION
# ============================================================


def generate_html_report(
    datasets: Mapping[str, Any] | None = None,
    output_dir: str | Path = "output/html",
    *,
    data_manager: Any = None,
    template_path: str | Path | None = None,
    output_filename: str = DEFAULT_OUTPUT_NAME,
    metadata: Mapping[str, Any] | None = None,
    summary: Mapping[str, Any] | None = None,
    chart_data: Mapping[str, Any] | None = None,
    crawl_configuration: Mapping[str, Any] | None = None,
    limitations: Sequence[str] | None = None,
    crawl_status: str = "Available data",
    partial_data: bool = False,
    export_companion_json: bool = True,
    dashboard_version: str = "1.0",
) -> HTMLReportResult:
    """
    Generate the complete local SEO dashboard.

    Parameters
    ----------
    datasets:
        Mapping containing pages, links, resources,
        issues and diagnostics.

    output_dir:
        Directory where the dashboard will be generated.

    data_manager:
        Optional project data manager. Used only when datasets
        is not supplied.

    template_path:
        Optional explicit path to dashboard.html.

    output_filename:
        Dashboard HTML filename.

    metadata:
        Target site and crawl metadata.

    summary:
        Optional externally calculated summary metrics.

    chart_data:
        Optional externally prepared chart datasets.

    crawl_configuration:
        Effective crawl configuration for reporting.

    limitations:
        Known limitations of the crawl or analysis.

    crawl_status:
        Human-readable crawl completion status.

    partial_data:
        Whether the crawl contains incomplete data.

    export_companion_json:
        Whether to export normalized datasets separately.

    dashboard_version:
        Dashboard version label.

    Returns
    -------
    HTMLReportResult
        Generated report location, counts, warnings and
        companion dataset files.
    """

    warnings: list[str] = []

    LOGGER.info(
        "Starting HTML dashboard generation."
    )

    # --------------------------------------------------------
    # 1. Retrieve datasets
    # --------------------------------------------------------

    if datasets is None:

        datasets = _extract_datasets_from_manager(
            data_manager
        )

    elif not isinstance(datasets, Mapping):

        raise HTMLDataError(
            "datasets must be supplied as a mapping."
        )

    # --------------------------------------------------------
    # 2. Normalize records
    # --------------------------------------------------------

    normalized = normalize_datasets(
        datasets
    )

    for name in datasets:

        if name not in SUPPORTED_DATASETS:

            warning = (
                f"Unsupported dataset '{name}' was ignored."
            )

            warnings.append(warning)

            LOGGER.warning(
                warning
            )

    dataset_counts = {
        name: len(records)
        for name, records in normalized.items()
    }

    LOGGER.info(
        "Normalized dashboard datasets: %s",
        dataset_counts,
    )

    # --------------------------------------------------------
    # 3. Prepare output directory
    # --------------------------------------------------------

    try:

        destination = Path(
            output_dir
        ).expanduser().resolve()

        destination.mkdir(
            parents=True,
            exist_ok=True,
        )

    except OSError as exc:

        raise HTMLExportError(
            f"Unable to create report output directory: {exc}"
        ) from exc

    filename = Path(
        output_filename
    ).name

    if filename != output_filename or not filename.lower().endswith(".html"):

        raise HTMLExportError(
            "output_filename must be a plain HTML filename "
            "without directory components."
        )

    output_path = _safe_output_path(
        destination,
        filename,
    )

    # --------------------------------------------------------
    # 4. Build summary and context
    # --------------------------------------------------------


    # Preserve explicitly supplied summary information.
    summary_input = (
        dict(summary)
        if isinstance(summary, Mapping)
        else {}
    )

    # Recover authoritative crawl statistics from scheduler metadata.
    if isinstance(metadata, Mapping):

        crawl_summary = metadata.get(
            "crawl_summary",
            {},
        )

        if isinstance(crawl_summary, Mapping):

            status_counts = crawl_summary.get(
                "status_counts",
                {},
            )

            if not isinstance(status_counts, Mapping):
                status_counts = {}

            completed_count = _to_int(
                crawl_summary.get(
                    "completed_count",
                    status_counts.get("completed", 0),
                )
            )

            failed_count = _to_int(
                crawl_summary.get(
                    "failed_count",
                    status_counts.get("failed", 0),
                )
            )

            scheduled_count = _to_int(
                crawl_summary.get(
                    "scheduled_count",
                    0,
                )
            )

            skipped_count = _to_int(
                crawl_summary.get(
                    "skipped_count",
                    sum(
                        _to_int(count)
                        for status, count in status_counts.items()
                        if str(status).startswith("skipped_")
                    ),
                )
            )

            summary_input.setdefault(
                "crawl_scheduled_count",
                scheduled_count,
            )

            summary_input.setdefault(
                "crawl_completed_count",
                completed_count,
            )

            summary_input.setdefault(
                "crawl_failed_count",
                failed_count,
            )

            summary_input.setdefault(
                "crawl_skipped_count",
                skipped_count,
            )

            summary_input.setdefault(
                "crawl_status_counts",
                dict(status_counts),
            )

    summary_data = _build_summary(
        normalized,
        summary_input,
    )

    context = build_template_context(
        datasets=normalized,
        metadata=metadata,
        summary=summary_data,
        chart_data=chart_data,
        crawl_configuration=crawl_configuration,
        limitations=limitations,
        export_warnings=warnings,
        crawl_status=crawl_status,
        partial_data=partial_data,
        dashboard_version=dashboard_version,
    )


    # --------------------------------------------------------
    # 5. Render HTML
    # --------------------------------------------------------

    rendered_html = render_dashboard(
        context=context,
        template_path=template_path,
    )

    # --------------------------------------------------------
    # 6. Write companion datasets
    # --------------------------------------------------------

    companion_files: list[Path] = []

    if export_companion_json:

        try:

            companion_files = export_companion_datasets(
                normalized,
                destination,
            )

        except HTMLExportError as exc:

            warning = (
                "Companion JSON export failed: "
                f"{exc}"
            )

            warnings.append(warning)

            LOGGER.exception(
                warning
            )

            # The HTML report can still be generated.
            companion_files = []

    # --------------------------------------------------------
    # 7. Write dashboard
    # --------------------------------------------------------

    _write_html_atomic(
        output_path,
        rendered_html,
    )

    LOGGER.info(
        "HTML dashboard generated successfully: %s",
        output_path,
    )

    # --------------------------------------------------------
    # 8. Return result
    # --------------------------------------------------------

    return HTMLReportResult(
        output_path=output_path,
        generated_at=context["generated_at"],
        dataset_counts=dataset_counts,
        summary=summary_data,
        companion_files=companion_files,
        warnings=warnings,
        success=True,
    )


# ============================================================
# CONVENIENCE FUNCTION
# ============================================================


def generate_html_report_from_manager(
    data_manager: Any,
    output_dir: str | Path = "output/html",
    **kwargs: Any,
) -> HTMLReportResult:
    """
    Generate a dashboard directly from a compatible data manager.
    """

    return generate_html_report(
        datasets=None,
        data_manager=data_manager,
        output_dir=output_dir,
        **kwargs,
    )


# ============================================================
# MODULE EXPORTS
# ============================================================


__all__ = [
    "HTMLReportError",
    "HTMLTemplateError",
    "HTMLDataError",
    "HTMLExportError",
    "HTMLReportResult",
    "normalize_datasets",
    "build_template_context",
    "render_dashboard",
    "export_companion_datasets",
    "generate_html_report",
    "generate_html_report_from_manager",
]
