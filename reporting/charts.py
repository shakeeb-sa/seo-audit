
"""
SEO Auditor - Chart and Summary Data Preparation.

File: reporting/charts.py
Module: F049

Responsibilities:
- Prepare chart-ready data for Excel reports and HTML dashboards.
- Calculate crawl summary KPIs.
- Summarize HTTP status distributions.
- Summarize indexability classifications.
- Summarize SEO issue severity and categories.
- Summarize resource types and statuses.
- Summarize internal and external links.
- Summarize crawl diagnostics and extraction quality.
- Identify top pages by link relationships.
- Preserve distinctions between observed and derived metrics.
- Report unavailable datasets and metric limitations.
- Export JSON-compatible summary and chart payloads.

Architecture:
- Does not crawl websites.
- Does not extract page content.
- Does not independently calculate SEO findings.
- Does not render graphical charts.
- Consumes normalized datasets from storage/data_manager.py.
- Supplies prepared data to reporting/excel_report.py
  and reporting/html_report.py.

Python requirement:
- Python 3.10+
- Standard library only.

No separate test suite is created.
"""

from __future__ import annotations

import json
import logging
import math

from collections import Counter, defaultdict
from dataclasses import asdict, dataclass, field, is_dataclass
from datetime import date, datetime, time, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any, Iterable, Mapping, Sequence


LOGGER = logging.getLogger(__name__)


# ============================================================
# MODULE CONSTANTS
# ============================================================

MODULE_ID = "F049"

MODULE_NAME = "reporting.charts"

SCHEMA_VERSION = "1.0"


# ------------------------------------------------------------
# DATASET ALIASES
# ------------------------------------------------------------

DATASET_ALIASES = {
    "pages": (
        "pages",
        "page",
        "crawled pages",
        "html pages",
    ),

    "links": (
        "links",
        "all links",
        "link occurrences",
        "internal links",
        "external links",
    ),

    "internal_links": (
        "internal links",
        "internal_links",
        "internal",
    ),

    "external_links": (
        "external links",
        "external_links",
        "external",
    ),

    "resources": (
        "resources",
        "resource",
        "all resources",
    ),

    "page_resources": (
        "page resources",
        "pageresources",
        "page_resources",
        "resource relationships",
        "page resource relationships",
    ),

    "images": (
        "images",
        "image",
    ),

    "findings": (
        "findings",
        "issues",
        "seo findings",
        "audit findings",
    ),

    "diagnostics": (
        "diagnostics",
        "errors",
        "crawl diagnostics",
        "crawl errors",
    ),

    "indexability": (
        "indexability",
        "indexability findings",
    ),

    "canonicals": (
        "canonicals",
        "canonical findings",
    ),

    "metadata": (
        "metadata",
        "meta",
    ),

    "headings": (
        "headings",
    ),

    "content": (
        "content",
        "content analysis",
    ),

    "performance": (
        "performance",
        "performance metrics",
    ),

    "accessibility": (
        "accessibility",
        "accessibility findings",
    ),

    "security": (
        "security",
        "security findings",
    ),

    "structured_data": (
        "structured data",
        "structured_data",
        "schema",
    ),

    "redirects": (
        "redirects",
        "redirect chains",
    ),
}


# ------------------------------------------------------------
# FIELD ALIASES
# ------------------------------------------------------------

FIELD_ALIASES = {

    "status_code": (
        "status_code",
        "http_status",
        "response_status",
        "status",
    ),

    "url": (
        "url",
        "requested_url",
        "normalized_url",
        "final_url",
        "page_url",
    ),

    "page_id": (
        "page_id",
        "source_page_id",
        "id",
    ),

    "extraction_status": (
        "extraction_status",
        "crawl_status",
        "fetch_status",
    ),

    "severity": (
        "severity",
        "priority",
        "issue_severity",
    ),

    "category": (
        "category",
        "category_id",
        "feature_category",
        "issue_category",
        "rule_category",
    ),

    "issue_title": (
        "issue_title",
        "title",
        "finding_title",
        "name",
    ),

    "resource_type": (
        "resource_type",
        "type",
        "category",
        "mime_type",
    ),

    "resource_status": (
        "status_code",
        "http_status",
        "resource_status",
        "status",
    ),

    "indexability": (
        "indexability",
        "indexable",
        "indexability_status",
        "is_indexable",
    ),

    "source_url": (
        "source_url",
        "source_page_url",
        "from_url",
    ),

    "destination_url": (
        "destination_url",
        "target_url",
        "resolved_url",
        "normalized_url",
        "href",
    ),

    "error_category": (
        "error_category",
        "error_type",
        "exception_type",
        "category",
    ),

    "diagnostic_status": (
        "status",
        "event_status",
        "result",
    ),

    "depth": (
        "depth",
        "crawl_depth",
        "url_depth",
    ),

    "inbound_count": (
        "inbound_count",
        "inlinks",
        "inbound_links",
    ),

    "outbound_count": (
        "outbound_count",
        "outlinks",
        "outbound_links",
    ),

    "redirect_count": (
        "redirect_count",
    ),
}


# ------------------------------------------------------------
# STATUS CLASSIFICATIONS
# ------------------------------------------------------------

SUCCESS_HTTP_STATUSES = {
    200,
    201,
    202,
    203,
    204,
    206,
}

REDIRECT_HTTP_STATUSES = {
    300,
    301,
    302,
    303,
    304,
    305,
    307,
    308,
}

CLIENT_ERROR_HTTP_STATUSES = set(
    range(400, 500)
)

SERVER_ERROR_HTTP_STATUSES = set(
    range(500, 600)
)

DEFAULT_SEVERITY_ORDER = (
    "critical",
    "high",
    "medium",
    "low",
    "info",
    "informational",
    "unknown",
)


# ============================================================
# RESULT MODELS
# ============================================================

@dataclass(slots=True)
class Metric:
    """
    One summary KPI.

    A value of None means unavailable.
    A value of zero means measured zero.
    """

    key: str

    label: str

    value: int | float | None

    unit: str = "count"

    available: bool = True

    source_dataset: str | None = None

    description: str = ""

    limitation: str | None = None

    metric_type: str = "observed"

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(slots=True)
class ChartData:
    """
    Chart-ready data structure.

    No rendering library is required.

    Consumers may use this object to create:
    - Excel charts.
    - HTML dashboard charts.
    - JSON visualizations.
    - Summary tables.
    """

    chart_id: str

    title: str

    chart_type: str

    labels: list[str] = field(
        default_factory=list
    )

    values: list[int | float] = field(
        default_factory=list
    )

    series: list[dict[str, Any]] = field(
        default_factory=list
    )

    available: bool = True

    source_dataset: str | None = None

    description: str = ""

    limitations: list[str] = field(
        default_factory=list
    )

    metric_type: str = "observed"

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(slots=True)
class ChartPreparationResult:
    """Complete chart and summary preparation result."""

    schema_version: str

    module: str

    generated_at: str

    target_site: str | None

    crawl_timestamp_utc: str | None

    summary: dict[str, Any]

    metrics: list[dict[str, Any]]

    charts: list[dict[str, Any]]

    diagnostics: dict[str, Any]

    source_datasets: dict[str, Any]

    limitations: list[str]

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    def to_json(
        self,
        *,
        indent: int = 2,
    ) -> str:

        return json.dumps(
            self.to_dict(),
            ensure_ascii=False,
            indent=indent,
            default=json_default,
        )


# ============================================================
# GENERAL HELPERS
# ============================================================

def utc_now() -> str:
    """Return an ISO-8601 UTC timestamp."""

    return datetime.now(
        timezone.utc
    ).isoformat()


def normalize_text(
    value: Any,
) -> str:
    """Normalize text for field matching."""

    if value is None:
        return ""

    return " ".join(
        str(value).strip().split()
    )


def normalize_key(
    value: Any,
) -> str:
    """Normalize a field or dataset name."""

    return normalize_text(
        value
    ).casefold().replace(
        "-",
        "_",
    ).replace(
        " ",
        "_",
    )


def json_default(
    value: Any,
) -> Any:
    """Convert non-standard values into JSON-compatible data."""

    if isinstance(
        value,
        (datetime, date, time),
    ):

        return value.isoformat()

    if isinstance(value, Decimal):
        return float(value)

    if isinstance(value, Path):
        return str(value)

    if isinstance(value, set):
        return list(value)

    if isinstance(value, bytes):

        return {
            "__type__": "bytes",
            "size": len(value),
        }

    if is_dataclass(value):
        return asdict(value)

    if isinstance(value, Mapping):

        return {
            str(key): item
            for key, item in value.items()
        }

    return str(value)


def normalize_record(
    record: Any,
) -> dict[str, Any]:
    """Convert one record to a dictionary."""

    if isinstance(record, Mapping):

        return {
            str(key): value
            for key, value in record.items()
        }

    if is_dataclass(record) and not isinstance(
        record,
        type,
    ):

        return asdict(record)

    for method_name in (
        "to_dict",
        "model_dump",
    ):

        method = getattr(
            record,
            method_name,
            None,
        )

        if callable(method):

            try:

                result = method()

                if isinstance(result, Mapping):

                    return dict(result)

            except Exception:

                LOGGER.debug(
                    "Record conversion failed using %s.",
                    method_name,
                    exc_info=True,
                )

    if hasattr(record, "_asdict"):

        try:
            return dict(
                record._asdict()
            )

        except Exception:
            pass

    if hasattr(record, "__dict__"):

        try:

            return {
                str(key): value
                for key, value in vars(record).items()
                if not key.startswith("_")
            }

        except Exception:
            pass

    return {
        "value": record
    }


def normalize_records(
    records: Any,
) -> list[dict[str, Any]]:
    """Convert a dataset into normalized record dictionaries."""

    if records is None:
        return []

    # Support pandas DataFrames without requiring pandas.

    if (
        hasattr(records, "columns")
        and callable(
            getattr(records, "to_dict", None)
        )
    ):

        try:

            return [
                normalize_record(record)
                for record in records.to_dict(
                    orient="records"
                )
            ]

        except Exception:

            LOGGER.debug(
                "DataFrame normalization failed.",
                exc_info=True,
            )

    if isinstance(records, Mapping):

        return [
            normalize_record(records)
        ]

    if isinstance(
        records,
        (str, bytes, bytearray),
    ):

        return [
            normalize_record(records)
        ]

    if isinstance(records, Iterable):

        return [
            normalize_record(record)
            for record in records
        ]

    return [
        normalize_record(records)
    ]


def safe_int(
    value: Any,
) -> int | None:
    """Convert a value to an integer without inventing zero."""

    if value is None:
        return None

    if isinstance(value, bool):
        return int(value)

    try:

        number = float(value)

        if not math.isfinite(number):
            return None

        return int(number)

    except (
        ValueError,
        TypeError,
        OverflowError,
    ):

        return None


def safe_float(
    value: Any,
) -> float | None:
    """Convert a value to a finite float."""

    if value is None:
        return None

    try:

        result = float(value)

        if not math.isfinite(result):
            return None

        return result

    except (
        ValueError,
        TypeError,
        OverflowError,
    ):

        return None


def parse_bool(
    value: Any,
) -> bool | None:
    """Interpret common boolean representations."""

    if isinstance(value, bool):
        return value

    if value is None:
        return None

    if isinstance(value, (int, float)):

        if value == 1:
            return True

        if value == 0:
            return False

    normalized = normalize_text(
        value
    ).casefold()

    if normalized in {
        "true",
        "yes",
        "y",
        "1",
        "indexable",
        "allowed",
    }:

        return True

    if normalized in {
        "false",
        "no",
        "n",
        "0",
        "non-indexable",
        "nonindexable",
        "not indexable",
        "blocked",
    }:

        return False

    return None


# ============================================================
# DATASET NORMALIZATION
# ============================================================

class DatasetRegistry:
    """
    Resolve normalized datasets and their aliases.

    The original supplied dataset names are retained.
    """

    def __init__(
        self,
        datasets: Mapping[str, Any],
    ) -> None:

        self.datasets: dict[
            str,
            list[dict[str, Any]]
        ] = {}

        self.original_names: dict[
            str,
            str
        ] = {}

        for name, records in datasets.items():

            normalized_name = normalize_key(
                name
            )

            if not normalized_name:
                continue

            self.datasets[
                normalized_name
            ] = normalize_records(
                records
            )

            self.original_names[
                normalized_name
            ] = str(name)

        self.alias_lookup = {}

        for logical_name, aliases in DATASET_ALIASES.items():

            for alias in aliases:

                self.alias_lookup[
                    normalize_key(alias)
                ] = logical_name

        self.resolved: dict[
            str,
            str
        ] = {}

        for actual_name in self.datasets:

            logical_name = self.alias_lookup.get(
                actual_name
            )

            if logical_name and logical_name not in self.resolved:

                self.resolved[
                    logical_name
                ] = actual_name

    def has(
        self,
        logical_name: str,
    ) -> bool:

        return logical_name in self.resolved

    def get(
        self,
        logical_name: str,
    ) -> list[dict[str, Any]] | None:

        actual_name = self.resolved.get(
            logical_name
        )

        if actual_name is None:
            return None

        return self.datasets[
            actual_name
        ]

    def actual_name(
        self,
        logical_name: str,
    ) -> str | None:

        actual_name = self.resolved.get(
            logical_name
        )

        if actual_name is None:
            return None

        return self.original_names[
            actual_name
        ]

    def available_datasets(
        self,
    ) -> dict[str, int]:

        return {
            self.original_names[name]: len(records)
            for name, records in self.datasets.items()
        }


# ============================================================
# FIELD ACCESS
# ============================================================

def get_field(
    record: Mapping[str, Any],
    logical_field: str,
    default: Any = None,
) -> Any:
    """Retrieve a field using known aliases."""

    aliases = FIELD_ALIASES.get(
        logical_field,
        (logical_field,),
    )

    normalized = {
        normalize_key(key): value
        for key, value in record.items()
    }

    for alias in aliases:

        key = normalize_key(
            alias
        )

        if key in normalized:

            return normalized[key]

    return default


def get_first_present(
    record: Mapping[str, Any],
    candidates: Sequence[str],
) -> Any:

    normalized = {
        normalize_key(key): value
        for key, value in record.items()
    }

    for candidate in candidates:

        key = normalize_key(
            candidate
        )

        if key in normalized:

            return normalized[key]

    return None


def detect_field(
    records: Sequence[Mapping[str, Any]],
    candidates: Sequence[str],
) -> str | None:
    """Find the first available field among candidate aliases."""

    if not records:
        return None

    available = {
        normalize_key(key)
        for record in records
        for key in record.keys()
    }

    for candidate in candidates:

        key = normalize_key(
            candidate
        )

        if key in available:
            return key

    return None

def is_actionable_finding(
    finding: Mapping[str, Any],
) -> bool:
    """
    Identify explicitly classified, evidence-backed SEO issues.

    The canonical confirmed_issue type is supported alongside
    legacy issue types. Analysis results, opportunities,
    observations, informational records, diagnostics and
    unverified records are never promoted to confirmed issues.
    """

    record_type = normalize_text(
        finding.get("record_type") or finding.get("finding_type")
    ).casefold()

    if record_type in {
        "analysis_result",
        "opportunity",
        "observation",
        "informational",
        "diagnostic",
        "unverified",
    }:
        return False

    explicit_issue = (
        record_type in {
            "confirmed_issue",
            "issue",
            "finding",
            "seo_issue",
            "actionable_issue",
        }
        or finding.get("is_issue") is True
    )

    if not explicit_issue:
        return False

    title = get_first_present(
        finding,
        (
            "rule_name",
            "issue_title",
            "title",
            "finding_title",
            "name",
            "rule_id",
        ),
    )

    category = get_first_present(
        finding,
        (
            "category_id",
            "category",
            "issue_category",
            "rule_category",
        ),
    )

    severity = normalize_text(
        finding.get("severity")
    ).casefold()

    evidence = finding.get("evidence")

    recommendation = get_first_present(
        finding,
        (
            "recommended_action",
            "recommendation",
            "fix",
        ),
    )

    affected_entity = get_first_present(
        finding,
        (
            "entity_id",
            "affected_entity_id",
            "url",
            "entity_url",
            "page_url",
            "affected_url",
            "page_id",
        ),
    )

    site_wide = (
        finding.get("site_wide") is True
        or normalize_text(
            finding.get("entity_type")
        ).casefold() == "site"
    )

    return bool(
        title
        and category
        and severity
        and severity not in {
            "unknown",
            "info",
            "informational",
        }
        and evidence
        and recommendation
        and (affected_entity or site_wide)
    )

# ============================================================
# CHART BUILDER
# ============================================================

class ChartDataBuilder:
    """
    Prepare summary metrics and chart-ready datasets.

    Example:

        builder = ChartDataBuilder(
            datasets={
                "Pages": pages,
                "Internal Links": internal_links,
                "External Links": external_links,
                "Resources": resources,
                "Findings": findings,
                "Diagnostics": diagnostics,
            },
            metadata={
                "target_site": "https://example.com",
                "crawl_timestamp_utc": "2026-01-01T10:00:00Z",
            },
        )

        result = builder.build()

        payload = result.to_dict()
    """

    def __init__(
        self,
        datasets: Mapping[str, Any],
        *,
        metadata: Mapping[str, Any] | None = None,
        custom_summary: Mapping[str, Any] | None = None,
        include_empty_charts: bool = False,
        top_n: int = 10,
    ) -> None:

        if not isinstance(datasets, Mapping):

            raise TypeError(
                "datasets must be a mapping."
            )

        self.registry = DatasetRegistry(
            datasets
        )

        self.metadata = dict(
            metadata or {}
        )

        self.custom_summary = dict(
            custom_summary or {}
        )

        self.include_empty_charts = bool(
            include_empty_charts
        )

        self.top_n = max(
            1,
            int(top_n),
        )

        self.metrics: list[Metric] = []

        self.charts: list[ChartData] = []

        self.limitations: list[str] = []

        self.warnings: list[dict[str, Any]] = []

    # --------------------------------------------------------
    # LIMITATIONS
    # --------------------------------------------------------

    def _add_limitation(
        self,
        message: str,
    ) -> None:

        if message not in self.limitations:

            self.limitations.append(
                message
            )

    # --------------------------------------------------------
    # METRICS
    # --------------------------------------------------------

    def _add_metric(
        self,
        key: str,
        label: str,
        value: int | float | None,
        *,
        unit: str = "count",
        dataset: str | None = None,
        description: str = "",
        limitation: str | None = None,
        metric_type: str = "observed",
    ) -> None:

        available = value is not None

        metric = Metric(
            key=key,
            label=label,
            value=value,
            unit=unit,
            available=available,
            source_dataset=dataset,
            description=description,
            limitation=limitation,
            metric_type=metric_type,
        )

        self.metrics.append(
            metric
        )

        if limitation:

            self._add_limitation(
                limitation
            )

    # --------------------------------------------------------
    # CHARTS
    # --------------------------------------------------------

    def _add_chart(
        self,
        chart_id: str,
        title: str,
        chart_type: str,
        labels: Sequence[str],
        values: Sequence[int | float],
        *,
        dataset: str | None,
        description: str,
        limitations: Sequence[str] = (),
        metric_type: str = "observed",
        series: Sequence[Mapping[str, Any]] = (),
    ) -> None:

        chart = ChartData(
            chart_id=chart_id,
            title=title,
            chart_type=chart_type,
            labels=list(labels),
            values=list(values),
            series=[
                dict(item)
                for item in series
            ],
            available=bool(labels),
            source_dataset=dataset,
            description=description,
            limitations=list(limitations),
            metric_type=metric_type,
        )

        if chart.available or self.include_empty_charts:

            self.charts.append(
                chart
            )

        for limitation in limitations:

            self._add_limitation(
                limitation
            )

    # --------------------------------------------------------
    # CUSTOM SUMMARY
    # --------------------------------------------------------

    def _build_custom_metrics(self) -> None:
        """Include explicitly supplied summary metrics."""

        for key, value in self.custom_summary.items():

            if isinstance(value, Mapping):

                metric_value = value.get(
                    "value"
                )

                self._add_metric(
                    key=key,
                    label=value.get(
                        "label",
                        key.replace("_", " ").title(),
                    ),
                    value=metric_value,
                    unit=value.get(
                        "unit",
                        "count",
                    ),
                    dataset=value.get(
                        "source_dataset"
                    ),
                    description=value.get(
                        "description",
                        "",
                    ),
                    limitation=value.get(
                        "limitation"
                    ),
                    metric_type=value.get(
                        "metric_type",
                        "provided",
                    ),
                )

            else:

                numeric = safe_float(
                    value
                )

                self._add_metric(
                    key=key,
                    label=key.replace(
                        "_",
                        " ",
                    ).title(),
                    value=numeric,
                    metric_type="provided",
                )

    # --------------------------------------------------------
    # CRAWL SUMMARY
    # --------------------------------------------------------

    def _build_crawl_summary(self) -> None:

        pages = self.registry.get(
            "pages"
        )

        if pages is None:

            self._add_metric(
                "total_pages",
                "Total Pages",
                None,
                dataset=None,
                limitation="Pages dataset was not supplied.",
            )

            return

        total = len(pages)

        self._add_metric(
            "total_pages",
            "Total Pages",
            total,
            dataset=self.registry.actual_name(
                "pages"
            ),
            description="Number of page records supplied to the reporting layer.",
        )

        crawl_summary = self.metadata.get(
            "crawl_summary",
            {},
        )

        if not isinstance(crawl_summary, Mapping):
            crawl_summary = {}

        discovered = self.metadata.get(
            "urls_discovered"
        )

        if discovered is None:
            discovered = self.metadata.get(
                "discovered_urls"
            )

        if discovered is None:
            discovered = crawl_summary.get(
                "discovered_count"
            )

        scheduled = crawl_summary.get(
            "scheduled_count",
            self.metadata.get("crawl_scheduled_count"),
        )

        completed = crawl_summary.get(
            "completed_count"
        )

        failed = crawl_summary.get(
            "failed_count"
        )

        skipped = crawl_summary.get(
            "skipped_count"
        )

        self._add_metric(
            "urls_discovered",
            "URLs Discovered",
            safe_int(discovered),
            dataset=None,
            limitation=(
                "URL discovery total was not supplied separately."
                if discovered is None
                else None
            ),
        )

        self._add_metric(
            "scheduled_urls",
            "URLs Scheduled",
            safe_int(scheduled),
            dataset=None,
            limitation=(
                "Scheduler URL count was not supplied."
                if scheduled is None
                else None
            ),
        )

        self._add_metric(
            "completed_urls",
            "Completed Crawl Tasks",
            safe_int(completed),
            dataset=None,
            limitation=(
                "Completed task count was not supplied."
                if completed is None
                else None
            ),
        )

        self._add_metric(
            "failed_urls",
            "Failed Crawl Tasks",
            safe_int(failed),
            dataset=None,
            limitation=(
                "Failed task count was not supplied."
                if failed is None
                else None
            ),
        )

        self._add_metric(
            "skipped_urls",
            "Skipped Crawl Tasks",
            safe_int(skipped),
            dataset=None,
            limitation=(
                "Skipped task count was not supplied."
                if skipped is None
                else None
            ),
        )

        coverage_denominator = (
            safe_int(scheduled)
            if scheduled is not None
            else safe_int(discovered)
        )

        coverage = None

        if coverage_denominator and coverage_denominator > 0:

            coverage = round(
                (total / coverage_denominator) * 100,
                2,
            )

        self._add_metric(
            "recorded_page_coverage_percent",
            "Recorded Page Coverage",
            coverage,
            unit="percent",
            dataset=self.registry.actual_name(
                "pages"
            ),
            description=(
                "Page records divided by scheduled URLs, or discovered "
                "URLs when scheduling information is unavailable. "
                "This is not the successful HTTP response rate."
            ),
            limitation=(
                None
                if coverage is not None
                else "No reliable scheduled or discovered URL denominator was supplied."
            ),
            metric_type="derived",
        )

        status_values = []

        for page in pages:

            status = safe_int(
                get_field(
                    page,
                    "status_code",
                )
            )

            if status is not None:

                status_values.append(
                    status
                )

        if status_values:

            successful = sum(
                status in SUCCESS_HTTP_STATUSES
                for status in status_values
            )

            redirected = sum(
                status in REDIRECT_HTTP_STATUSES
                for status in status_values
            )

            client_errors = sum(
                status in CLIENT_ERROR_HTTP_STATUSES
                for status in status_values
            )

            server_errors = sum(
                status in SERVER_ERROR_HTTP_STATUSES
                for status in status_values
            )

            self._add_metric(
                "successful_pages",
                "Successful HTTP Pages",
                successful,
                dataset=self.registry.actual_name(
                    "pages"
                ),
            )

            self._add_metric(
                "redirected_pages",
                "Redirected Pages",
                redirected,
                dataset=self.registry.actual_name(
                    "pages"
                ),
            )

            self._add_metric(
                "client_error_pages",
                "Client Error Pages",
                client_errors,
                dataset=self.registry.actual_name(
                    "pages"
                ),
            )

            self._add_metric(
                "server_error_pages",
                "Server Error Pages",
                server_errors,
                dataset=self.registry.actual_name(
                    "pages"
                ),
            )

        else:

            self._add_metric(
                "successful_pages",
                "Successful HTTP Pages",
                None,
                limitation="No usable HTTP status codes were found.",
            )

        extraction_statuses = Counter()

        extraction_field = detect_field(
            pages,
            (
                "extraction_status",
                "crawl_status",
                "fetch_status",
            ),
        )

        if extraction_field:

            for page in pages:

                value = page.get(
                    extraction_field
                )

                normalized = normalize_text(
                    value
                ).casefold()

                if normalized:
                    extraction_statuses[
                        normalized
                    ] += 1

        if extraction_statuses:

            failed = sum(
                count
                for status, count in extraction_statuses.items()
                if any(
                    term in status
                    for term in (
                        "fail",
                        "error",
                    )
                )
            )

            skipped = sum(
                count
                for status, count in extraction_statuses.items()
                if "skip" in status
            )

            self._add_metric(
                "failed_pages",
                "Failed Pages",
                failed,
                dataset=self.registry.actual_name(
                    "pages"
                ),
            )

            self._add_metric(
                "skipped_pages",
                "Skipped Pages",
                skipped,
                dataset=self.registry.actual_name(
                    "pages"
                ),
            )

        else:

            self._add_metric(
                "failed_pages",
                "Failed Pages",
                None,
                limitation="Page extraction status was not available.",
            )

            self._add_metric(
                "skipped_pages",
                "Skipped Pages",
                None,
                limitation="Page extraction status was not available.",
            )

        html_count = sum(
            1
            for page in pages
            if "html" in normalize_text(
                get_first_present(
                    page,
                    (
                        "content_type",
                        "mime_type",
                    ),
                )
            ).casefold()
        )

        content_type_available = any(
            get_first_present(
                page,
                (
                    "content_type",
                    "mime_type",
                ),
            ) is not None
            for page in pages
        )

        self._add_metric(
            "html_pages",
            "HTML Pages",
            html_count if content_type_available else None,
            dataset=self.registry.actual_name(
                "pages"
            ),
            limitation=(
                None
                if content_type_available
                else "Page content-type information was not supplied."
            ),
        )

        resources = self.registry.get(
            "resources"
        )

        self._add_metric(
            "total_resources",
            "Unique Resources",
            len(resources) if resources is not None else None,
            dataset=self.registry.actual_name(
                "resources"
            ),
            limitation=(
                None
                if resources is not None
                else "Resources dataset was not supplied."
            ),
        )

        links = self.registry.get(
            "links"
        )

        self._add_metric(
            "total_links",
            "Observed Links",
            len(links) if links is not None else None,
            dataset=self.registry.actual_name(
                "links"
            ),
            limitation=(
                None
                if links is not None
                else "Links dataset was not supplied."
            ),
        )

        findings = self.registry.get(
            "findings"
        )

        if findings is not None:

            actionable_findings = [
                finding
                for finding in findings
                if is_actionable_finding(finding)
            ]

            self._add_metric(
                "total_findings",
                "Confirmed Actionable SEO Issues",
                len(actionable_findings),
                dataset=self.registry.actual_name(
                    "findings"
                ),
                description=(
                    "Number of explicitly classified, evidence-backed "
                    "actionable SEO findings."
                ),
                metric_type="confirmed_issue",
            )

            self._add_metric(
                "total_analysis_records",
                "Total Analysis Records",
                len(findings),
                dataset=self.registry.actual_name(
                    "findings"
                ),
                description=(
                    "All supplied analysis records, including informational "
                    "observations and results with insufficient evidence."
                ),
                metric_type="observed",
            )

        else:

            self._add_metric(
                "total_findings",
                "Confirmed Actionable SEO Issues",
                None,
                limitation="Findings dataset was not supplied.",
            )

            self._add_metric(
                "total_analysis_records",
                "Total Analysis Records",
                None,
                limitation="Findings dataset was not supplied.",
            )

        diagnostics = self.registry.get(
            "diagnostics"
        )

        self._add_metric(
            "total_diagnostics",
            "Diagnostic Events",
            len(diagnostics) if diagnostics is not None else None,
            dataset=self.registry.actual_name(
                "diagnostics"
            ),
            limitation=(
                None
                if diagnostics is not None
                else "Diagnostics dataset was not supplied."
            ),
        )

    # --------------------------------------------------------
    # HTTP STATUS CHART
    # --------------------------------------------------------

    def _build_http_status_chart(self) -> None:

        pages = self.registry.get(
            "pages"
        )

        if pages is None:
            return

        counts = Counter()

        found_status = False

        for page in pages:

            status = safe_int(
                get_field(
                    page,
                    "status_code",
                )
            )

            if status is None:
                continue

            found_status = True

            counts[str(status)] += 1

        if not found_status:

            self._add_limitation(
                "HTTP status chart unavailable: no usable page status codes."
            )

            return

        ordered = sorted(
            counts.items(),
            key=lambda item: int(item[0]),
        )

        self._add_chart(
            chart_id="http_status_distribution",
            title="HTTP Status Distribution",
            chart_type="bar",
            labels=[
                item[0]
                for item in ordered
            ],
            values=[
                item[1]
                for item in ordered
            ],
            dataset=self.registry.actual_name(
                "pages"
            ),
            description="Count of page records grouped by observed HTTP response status.",
        )

    # --------------------------------------------------------
    # INDEXABILITY CHART
    # --------------------------------------------------------

    def _build_indexability_chart(self) -> None:

        records = self.registry.get(
            "indexability"
        )

        dataset_name = self.registry.actual_name(
            "indexability"
        )

        # Some analysis modules store indexability results in
        # the canonical findings dataset rather than a separate
        # indexability dataset. Use only records with an actual
        # indexability value; do not count unrelated findings.
        if records is None:

            findings = self.registry.get(
                "findings"
            )

            indexability_findings = []

            for record in findings or []:

                has_indexability_value = any(
                    get_first_present(record, (field_name,)) is not None
                    for field_name in (
                        "indexability_status",
                        "indexability",
                        "is_indexable",
                        "indexable",
                    )
                )

                if has_indexability_value:
                    indexability_findings.append(record)

            if indexability_findings:

                records = indexability_findings

                dataset_name = self.registry.actual_name(
                    "findings"
                )

        # Retain the existing page-dataset fallback when neither
        # a dedicated indexability dataset nor finding records
        # contain indexability classifications.
        if records is None:

            records = self.registry.get(
                "pages"
            )

            dataset_name = self.registry.actual_name(
                "pages"
            )

        if records is None:
            return

        counts = Counter()

        found = False

        for record in records:

            raw = None

            for field_name in (
                "indexability_status",
                "indexability",
                "is_indexable",
                "indexable",
            ):

                candidate = get_first_present(
                    record,
                    (field_name,),
                )

                if candidate is not None:
                    raw = candidate
                    break

            if raw is None:
                continue

            found = True

            parsed = parse_bool(
                raw
            )

            if parsed is True:

                counts["Indexable"] += 1

            elif parsed is False:

                counts["Non-indexable"] += 1

            else:

                counts["Unknown"] += 1

        if not found:

            self._add_limitation(
                "Indexability chart unavailable: no usable indexability classifications."
            )

            return

        self._add_chart(
            chart_id="indexability_distribution",
            title="Indexability Distribution",
            chart_type="pie",
            labels=list(counts.keys()),
            values=list(counts.values()),
            dataset=dataset_name,
            description=(
                "Distribution of explicitly supplied indexability classifications. "
                "Unknown classifications are retained separately."
            ),
        )

    # --------------------------------------------------------
    # ISSUE SEVERITY CHART
    # --------------------------------------------------------

    def _build_severity_chart(self) -> None:

        findings = self.registry.get(
            "findings"
        )

        if findings is None:
            return

        actionable = [
            finding
            for finding in findings
            if is_actionable_finding(finding)
        ]

        counts = Counter()

        for finding in actionable:

            severity = normalize_text(
                get_field(
                    finding,
                    "severity",
                )
            ).casefold()

            counts[severity] += 1

        if not counts:
            self._add_limitation(
                "SEO severity chart unavailable: "
                "no evidence-backed actionable findings were supplied."
            )
            return

        order = {
            value: index
            for index, value in enumerate(
                DEFAULT_SEVERITY_ORDER
            )
        }

        ordered = sorted(
            counts.items(),
            key=lambda item: (
                order.get(
                    item[0],
                    len(order),
                ),
                item[0],
            ),
        )

        self._add_chart(
            chart_id="issue_severity_distribution",
            title="Confirmed SEO Issues by Severity",
            chart_type="bar",
            labels=[
                item[0].title()
                for item in ordered
            ],
            values=[
                item[1]
                for item in ordered
            ],
            dataset=self.registry.actual_name(
                "findings"
            ),
            description=(
                "Evidence-backed actionable SEO findings grouped "
                "by their supplied severity."
            ),
            metric_type="confirmed_issue",
        )

        for severity, count in ordered:

            self._add_metric(
                key=f"findings_{severity}",
                label=f"{severity.title()} Findings",
                value=count,
                dataset=self.registry.actual_name(
                    "findings"
                ),
                metric_type="confirmed_issue",
            )

    # --------------------------------------------------------
    # FINDINGS BY CATEGORY
    # --------------------------------------------------------

    def _build_category_chart(self) -> None:

        findings = self.registry.get(
            "findings"
        )

        if findings is None:
            return

        counts = Counter()

        for finding in findings:

            if not is_actionable_finding(finding):
                continue

            category = normalize_text(
                get_field(
                    finding,
                    "category",
                )
            )

            if category:
                counts[category] += 1

        if not counts:

            self._add_limitation(
                "SEO category chart unavailable: "
                "no evidence-backed categorized issues were supplied."
            )

            return

        ordered = sorted(
            counts.items(),
            key=lambda item: (
                -item[1],
                item[0].casefold(),
            ),
        )

        self._add_chart(
            chart_id="findings_by_category",
            title="Confirmed SEO Issues by Category",
            chart_type="bar",
            labels=[
                item[0]
                for item in ordered[:self.top_n]
            ],
            values=[
                item[1]
                for item in ordered[:self.top_n]
            ],
            dataset=self.registry.actual_name(
                "findings"
            ),
            description=(
                f"Top {self.top_n} evidence-backed SEO issue categories."
            ),
            limitations=(
                [
                    f"Only the top {self.top_n} categories are displayed."
                ]
                if len(ordered) > self.top_n
                else []
            ),
            metric_type="confirmed_issue",
        )

    # --------------------------------------------------------
    # RESOURCE TYPE CHART
    # --------------------------------------------------------

    def _build_resource_type_chart(self) -> None:

        resources = self.registry.get(
            "resources"
        )

        if resources is None:
            return

        counts = Counter()

        found = False

        for resource in resources:

            resource_type = normalize_text(
                get_first_present(
                    resource,
                    (
                        "resource_type",
                        "type",
                        "category",
                    ),
                )
            )

            mime_type = normalize_text(
                get_first_present(
                    resource,
                    (
                        "mime_type",
                        "content_type",
                    ),
                )
            )

            if not resource_type and mime_type:

                mime = mime_type.casefold()

                if "image/" in mime:
                    resource_type = "Images"

                elif "javascript" in mime:
                    resource_type = "JavaScript"

                elif "css" in mime:
                    resource_type = "CSS"

                elif "font" in mime:
                    resource_type = "Fonts"

                elif "video" in mime or "audio" in mime:
                    resource_type = "Media"

                else:
                    resource_type = "Other"

            if not resource_type:
                continue

            found = True

            counts[
                resource_type
            ] += 1

        if not found:
            return

        ordered = sorted(
            counts.items(),
            key=lambda item: (
                -item[1],
                item[0].casefold(),
            ),
        )

        self._add_chart(
            chart_id="resource_type_distribution",
            title="Resources by Type",
            chart_type="pie",
            labels=[
                item[0]
                for item in ordered
            ],
            values=[
                item[1]
                for item in ordered
            ],
            dataset=self.registry.actual_name(
                "resources"
            ),
            description="Count of resource records grouped by supplied resource type or MIME classification.",
        )

    # --------------------------------------------------------
    # RESOURCE STATUS CHART
    # --------------------------------------------------------

    def _build_resource_status_chart(self) -> None:

        resources = self.registry.get(
            "resources"
        )

        if resources is None:
            return

        counts = Counter()

        found = False

        for resource in resources:

            status = safe_int(
                get_field(
                    resource,
                    "resource_status",
                )
            )

            if status is not None:

                found = True

                counts[str(status)] += 1

        if not found:
            return

        ordered = sorted(
            counts.items(),
            key=lambda item: int(item[0]),
        )

        self._add_chart(
            chart_id="resource_http_status",
            title="Resource HTTP Status Distribution",
            chart_type="bar",
            labels=[
                item[0]
                for item in ordered
            ],
            values=[
                item[1]
                for item in ordered
            ],
            dataset=self.registry.actual_name(
                "resources"
            ),
            description="Observed resource HTTP response codes.",
        )

    # --------------------------------------------------------
    # LINKS SUMMARY
    # --------------------------------------------------------

    def _build_link_summary(self) -> None:
        """
        Summarize internal and external link occurrences.

        Canonical classification fields are is_internal,
        is_external and scope.

        link_type describes URL/link form and must never
        be used to determine internal versus external scope.
        """

        links = self.registry.get(
            "links"
        )

        internal = self.registry.get(
            "internal_links"
        )

        external = self.registry.get(
            "external_links"
        )

        internal_count = None
        external_count = None
        unknown_scope_count = None

        if internal is not None:

            internal_count = len(internal)

        if external is not None:

            external_count = len(external)

        if links is not None:

            if internal is None or external is None:

                calculated_internal = 0
                calculated_external = 0
                calculated_unknown = 0

                for link in links:

                    is_internal = link.get(
                        "is_internal"
                    )

                    is_external = link.get(
                        "is_external"
                    )

                    scope = normalize_text(
                        link.get("scope")
                    ).casefold()

                    if is_internal is True or scope == "internal":

                        calculated_internal += 1

                    elif is_external is True or scope == "external":

                        calculated_external += 1

                    else:

                        calculated_unknown += 1

                if internal is None:
                    internal_count = calculated_internal

                if external is None:
                    external_count = calculated_external

                unknown_scope_count = calculated_unknown

            else:

                unknown_scope_count = max(
                    0,
                    len(links)
                    - internal_count
                    - external_count,
                )

        self._add_metric(
            "internal_links",
            "Internal Link Occurrences",
            internal_count,
            dataset=self.registry.actual_name(
                "internal_links"
            ) or self.registry.actual_name(
                "links"
            ),
            limitation=(
                "Internal link classification was unavailable."
                if internal_count is None
                else None
            ),
        )

        self._add_metric(
            "external_links",
            "External Link Occurrences",
            external_count,
            dataset=self.registry.actual_name(
                "external_links"
            ) or self.registry.actual_name(
                "links"
            ),
            limitation=(
                "External link classification was unavailable."
                if external_count is None
                else None
            ),
        )

        self._add_metric(
            "unknown_scope_links",
            "Links with Unknown Scope",
            unknown_scope_count,
            dataset=self.registry.actual_name(
                "links"
            ),
        )

        if (
            internal_count is not None
            and external_count is not None
        ):

            self._add_chart(
                chart_id="internal_external_links",
                title="Internal vs External Links",
                chart_type="pie",
                labels=[
                    "Internal",
                    "External",
                ],
                values=[
                    internal_count,
                    external_count,
                ],
                dataset=self.registry.actual_name(
                    "links"
                ),
                description=(
                    "Distribution of classified internal and external "
                    "link occurrences. Unknown scope is reported separately."
                ),
            )

    # --------------------------------------------------------
    # LINK QUALITY
    # --------------------------------------------------------

    def _build_link_quality_summary(self) -> None:
        """
        Summarize link destination status only when it was observed.

        Unknown or unobserved destinations are not classified
        as broken links.
        """

        links = self.registry.get(
            "links"
        )

        if links is None:
            return

        broken = 0
        redirecting = 0
        checked = 0
        rate_limited = 0
        blocked = 0

        for link in links:

            state = normalize_text(
                link.get(
                    "destination_status_state"
                )
            ).casefold()

            if state in {
                "unknown",
                "not_observed",
                "not_checked",
                "not_requested",
                "not_applicable",
            }:
                continue

            raw_status = None

            for field_name in (
                "destination_status",
                "target_status",
                "status_code",
                "http_status",
            ):

                value = link.get(field_name)

                if value is not None:
                    raw_status = value
                    break

            status = safe_int(raw_status)

            if status is None:
                continue

            checked += 1

            if status == 429:

                rate_limited += 1

            elif status in (401, 403):

                blocked += 1

            elif status >= 400:

                broken += 1

            elif status in REDIRECT_HTTP_STATUSES:

                redirecting += 1

        dataset_name = self.registry.actual_name(
            "links"
        )

        self._add_metric(
            "checked_links",
            "Links with Observed Destination Status",
            checked,
            dataset=dataset_name,
        )

        self._add_metric(
            "broken_links",
            "Broken Links",
            broken if checked else None,
            dataset=dataset_name,
            limitation=(
                None
                if checked
                else "No verified destination HTTP statuses were available."
            ),
        )

        self._add_metric(
            "redirecting_links",
            "Redirecting Links",
            redirecting if checked else None,
            dataset=dataset_name,
        )

        self._add_metric(
            "rate_limited_links",
            "Rate-Limited Destinations",
            rate_limited if checked else None,
            dataset=dataset_name,
        )

        self._add_metric(
            "blocked_links",
            "Blocked Destinations",
            blocked if checked else None,
            dataset=dataset_name,
        )

    # --------------------------------------------------------
    # DIAGNOSTICS SUMMARY
    # --------------------------------------------------------

    def _build_diagnostics_chart(self) -> None:

        diagnostics = self.registry.get(
            "diagnostics"
        )

        if diagnostics is None:
            return

        counts = Counter()

        for record in diagnostics:

            category = normalize_text(
                get_field(
                    record,
                    "error_category",
                )
            )

            if not category:

                category = normalize_text(
                    get_first_present(
                        record,
                        (
                            "stage",
                            "event_type",
                            "status",
                        ),
                    )
                )

            if not category:
                category = "Unclassified"

            counts[category] += 1

        if not counts:
            return

        ordered = sorted(
            counts.items(),
            key=lambda item: (
                -item[1],
                item[0].casefold(),
            ),
        )

        self._add_chart(
            chart_id="diagnostics_by_category",
            title="Crawl Diagnostics by Category",
            chart_type="bar",
            labels=[
                item[0]
                for item in ordered[:self.top_n]
            ],
            values=[
                item[1]
                for item in ordered[:self.top_n]
            ],
            dataset=self.registry.actual_name(
                "diagnostics"
            ),
            description=(
                "Recorded diagnostic events grouped by error category or event classification."
            ),
        )

    # --------------------------------------------------------
    # IMAGE SUMMARY
    # --------------------------------------------------------

    def _build_image_summary(self) -> None:

        images = self.registry.get(
            "images"
        )

        if images is None:
            return

        total = len(images)

        missing_alt = 0

        missing_alt_data_available = False

        for image in images:

            missing_flag = get_first_present(
                image,
                (
                    "alt_missing",
                    "missing_alt",
                ),
            )

            empty_flag = get_first_present(
                image,
                (
                    "alt_empty",
                    "empty_alt",
                ),
            )

            # Explicit extraction flags are authoritative and
            # distinguish a missing attribute from an empty one.
            if missing_flag is not None or empty_flag is not None:

                missing_alt_data_available = True

                if (
                    parse_bool(missing_flag) is True
                    or parse_bool(empty_flag) is True
                ):
                    missing_alt += 1

                continue

            alt_fields = {
                normalize_key(key)
                for key in image
            }

            alt_field_names = {
                "alt",
                "alt_text",
                "alt_value",
            }

            if alt_fields.intersection(alt_field_names):

                missing_alt_data_available = True

                alt = get_first_present(
                    image,
                    (
                        "alt",
                        "alt_text",
                        "alt_value",
                    ),
                )

                if alt is None or not normalize_text(alt):
                    missing_alt += 1

        self._add_metric(
            "total_images",
            "Image Records",
            total,
            dataset=self.registry.actual_name(
                "images"
            ),
        )

        self._add_metric(
            "images_missing_alt",
            "Images Missing Alt Text",
            missing_alt if missing_alt_data_available else None,
            dataset=self.registry.actual_name(
                "images"
            ),
            limitation=(
                None
                if missing_alt_data_available
                else "Image alt fields were not supplied."
            ),
        )

    # --------------------------------------------------------
    # CONTENT SUMMARY
    # --------------------------------------------------------

    def _build_content_summary(self) -> None:

        content = self.registry.get(
            "content"
        )

        if content is None:
            return

        word_values = []

        for record in content:

            value = safe_int(
                get_first_present(
                    record,
                    (
                        "word_count",
                        "words",
                        "total_words",
                    ),
                )
            )

            if value is not None:
                word_values.append(value)

        self._add_metric(
            "content_records",
            "Content Records",
            len(content),
            dataset=self.registry.actual_name(
                "content"
            ),
        )

        self._add_metric(
            "total_content_words",
            "Total Extracted Words",
            sum(word_values) if word_values else None,
            dataset=self.registry.actual_name(
                "content"
            ),
            limitation=(
                None
                if word_values
                else "Word-count fields were not supplied."
            ),
        )

        self._add_metric(
            "average_words_per_record",
            "Average Words per Content Record",
            (
                round(
                    sum(word_values) / len(word_values),
                    2,
                )
                if word_values
                else None
            ),
            unit="words",
            dataset=self.registry.actual_name(
                "content"
            ),
            metric_type="derived",
            limitation=(
                None
                if word_values
                else "Average unavailable because usable word counts were not supplied."
            ),
        )

    # --------------------------------------------------------
    # TOP PAGES BY INTERNAL LINKS
    # --------------------------------------------------------

    def _build_top_linked_pages_chart(self) -> None:

        links = self.registry.get(
            "internal_links"
        )

        if links is None:

            links = self.registry.get(
                "links"
            )

        if links is None:
            return

        counts = Counter()

        for link in links:

            destination = normalize_text(
                get_first_present(
                    link,
                    (
                        "destination_url",
                        "target_url",
                        "resolved_url",
                        "normalized_url",
                    ),
                )
            )

            if destination:
                counts[destination] += 1

        if not counts:
            return

        ordered = counts.most_common(
            self.top_n
        )

        self._add_chart(
            chart_id="top_inbound_link_destinations",
            title="Top Pages by Observed Inbound Link Occurrences",
            chart_type="bar",
            labels=[
                url
                for url, _ in ordered
            ],
            values=[
                count
                for _, count in ordered
            ],
            dataset=self.registry.actual_name(
                "internal_links"
            ) or self.registry.actual_name(
                "links"
            ),
            description=(
                "Destination occurrence counts calculated from supplied internal link records. "
                "This is not a PageRank score."
            ),
            metric_type="derived",
            limitations=[
                "Counts reflect supplied link records only.",
                "Duplicate link occurrences are counted separately.",
                "This chart does not represent PageRank or search-engine ranking.",
            ],
        )

    # --------------------------------------------------------
    # CRAWL DEPTH
    # --------------------------------------------------------

    def _build_depth_chart(self) -> None:

        pages = self.registry.get(
            "pages"
        )

        if pages is None:
            return

        counts = Counter()

        found = False

        for page in pages:

            depth = safe_int(
                get_first_present(
                    page,
                    (
                        "depth",
                        "crawl_depth",
                        "url_depth",
                    ),
                )
            )

            if depth is None or depth < 0:
                continue

            found = True

            counts[depth] += 1

        if not found:
            return

        ordered = sorted(
            counts.items()
        )

        self._add_chart(
            chart_id="crawl_depth_distribution",
            title="Pages by Crawl Depth",
            chart_type="bar",
            labels=[
                str(depth)
                for depth, _ in ordered
            ],
            values=[
                count
                for _, count in ordered
            ],
            dataset=self.registry.actual_name(
                "pages"
            ),
            description=(
                "Number of page records at each recorded crawl depth."
            ),
        )

    # --------------------------------------------------------
    # RESOURCE SIZE
    # --------------------------------------------------------

    def _build_resource_size_summary(self) -> None:

        resources = self.registry.get(
            "resources"
        )

        if resources is None:
            return

        sizes = []

        for resource in resources:

            size = None

            for field_name in (
                "transfer_size_bytes",
                "file_size_bytes",
                "response_bytes",
                "transfer_size",
                "resource_size_bytes",
                "size_bytes",
                "content_length",
                "content_length_header",
            ):

                candidate = get_first_present(
                    resource,
                    (field_name,),
                )

                parsed_size = safe_float(candidate)

                if parsed_size is not None and parsed_size >= 0:
                    size = parsed_size
                    break

            if size is not None:
                sizes.append(size)

        self._add_metric(
            "total_resource_bytes",
            "Total Recorded Resource Bytes",
            (
                sum(sizes)
                if sizes
                else None
            ),
            unit="bytes",
            dataset=self.registry.actual_name(
                "resources"
            ),
            metric_type="derived",
            limitation=(
                None
                if sizes
                else "Resource size measurements were not supplied."
            ),
        )

    # --------------------------------------------------------
    # INDEXABILITY AND TECHNICAL METRICS
    # --------------------------------------------------------

    def _build_technical_metrics(self) -> None:

        canonicals = self.registry.get(
            "canonicals"
        )

        self._add_metric(
            "canonical_records",
            "Canonical Analysis Records",
            (
                len(canonicals)
                if canonicals is not None
                else None
            ),
            dataset=self.registry.actual_name(
                "canonicals"
            ),
            limitation=(
                None
                if canonicals is not None
                else "Canonical analysis dataset was not supplied."
            ),
        )

        redirects = self.registry.get(
            "redirects"
        )

        self._add_metric(
            "redirect_records",
            "Redirect Records",
            (
                len(redirects)
                if redirects is not None
                else None
            ),
            dataset=self.registry.actual_name(
                "redirects"
            ),
            limitation=(
                None
                if redirects is not None
                else "Separate redirect dataset was not supplied."
            ),
        )

        structured = self.registry.get(
            "structured_data"
        )

        self._add_metric(
            "structured_data_records",
            "Structured Data Records",
            (
                len(structured)
                if structured is not None
                else None
            ),
            dataset=self.registry.actual_name(
                "structured_data"
            ),
            limitation=(
                None
                if structured is not None
                else "Structured data dataset was not supplied."
            ),
        )

        accessibility = self.registry.get(
            "accessibility"
        )

        self._add_metric(
            "accessibility_records",
            "Accessibility Records",
            (
                len(accessibility)
                if accessibility is not None
                else None
            ),
            dataset=self.registry.actual_name(
                "accessibility"
            ),
            limitation=(
                None
                if accessibility is not None
                else "Accessibility dataset was not supplied."
            ),
        )

        security = self.registry.get(
            "security"
        )

        self._add_metric(
            "security_records",
            "Security Records",
            (
                len(security)
                if security is not None
                else None
            ),
            dataset=self.registry.actual_name(
                "security"
            ),
            limitation=(
                None
                if security is not None
                else "Security dataset was not supplied."
            ),
        )

    # --------------------------------------------------------
    # CHART AND METRIC REGISTRY
    # --------------------------------------------------------

    def _build_all_charts(self) -> None:

        self._build_http_status_chart()

        self._build_indexability_chart()

        self._build_severity_chart()

        self._build_category_chart()

        self._build_resource_type_chart()

        self._build_resource_status_chart()

        self._build_link_summary()

        self._build_diagnostics_chart()

        self._build_top_linked_pages_chart()

        self._build_depth_chart()

    # --------------------------------------------------------
    # FINAL SUMMARY
    # --------------------------------------------------------

    def _build_summary_dict(self) -> dict[str, Any]:

        return {
            metric.key: {
                "label": metric.label,
                "value": metric.value,
                "unit": metric.unit,
                "available": metric.available,
                "source_dataset": metric.source_dataset,
                "metric_type": metric.metric_type,
                "limitation": metric.limitation,
            }
            for metric in self.metrics
        }

    # --------------------------------------------------------
    # DIAGNOSTICS
    # --------------------------------------------------------

    def _build_diagnostics(self) -> dict[str, Any]:

        available = self.registry.available_datasets()

        return {
            "module": MODULE_NAME,
            "module_id": MODULE_ID,
            "generated_at": utc_now(),
            "available_dataset_count": len(
                available
            ),
            "available_datasets": available,
            "chart_count": len(
                self.charts
            ),
            "available_chart_count": sum(
                chart.available
                for chart in self.charts
            ),
            "metric_count": len(
                self.metrics
            ),
            "available_metric_count": sum(
                metric.available
                for metric in self.metrics
            ),
            "warning_count": len(
                self.warnings
            ),
            "warnings": list(
                self.warnings
            ),
            "limitations": list(
                self.limitations
            ),
        }

    # --------------------------------------------------------
    # MAIN PUBLIC METHOD
    # --------------------------------------------------------

    def build(self) -> ChartPreparationResult:
        """
        Build the complete chart and summary payload.

        Returns:
            ChartPreparationResult

        Repeated calls reset generated state before rebuilding.
        """

        self.metrics.clear()

        self.charts.clear()

        self.limitations.clear()

        self.warnings.clear()

        self._build_custom_metrics()

        self._build_crawl_summary()

        self._build_link_quality_summary()

        self._build_image_summary()

        self._build_content_summary()

        self._build_resource_size_summary()

        self._build_technical_metrics()

        self._build_all_charts()

        target_site = self.metadata.get(
            "target_site"
        ) or self.metadata.get(
            "seed_url"
        )

        crawl_timestamp = self.metadata.get(
            "crawl_timestamp_utc"
        )

        return ChartPreparationResult(
            schema_version=SCHEMA_VERSION,
            module=MODULE_NAME,
            generated_at=utc_now(),
            target_site=(
                str(target_site)
                if target_site is not None
                else None
            ),
            crawl_timestamp_utc=(
                str(crawl_timestamp)
                if crawl_timestamp is not None
                else None
            ),
            summary=self._build_summary_dict(),
            metrics=[
                metric.to_dict()
                for metric in self.metrics
            ],
            charts=[
                chart.to_dict()
                for chart in self.charts
            ],
            diagnostics=self._build_diagnostics(),
            source_datasets=self.registry.available_datasets(),
            limitations=list(
                self.limitations
            ),
        )


# ============================================================
# PUBLIC CONVENIENCE FUNCTIONS
# ============================================================

def prepare_chart_data(
    datasets: Mapping[str, Any],
    *,
    metadata: Mapping[str, Any] | None = None,
    custom_summary: Mapping[str, Any] | None = None,
    include_empty_charts: bool = False,
    top_n: int = 10,
) -> dict[str, Any]:
    """
    Prepare chart and summary data.

    Example:

        chart_data = prepare_chart_data(
            datasets={
                "Pages": pages,
                "Links": links,
                "Internal Links": internal_links,
                "External Links": external_links,
                "Resources": resources,
                "Findings": findings,
                "Diagnostics": diagnostics,
            },
            metadata={
                "target_site": "https://example.com",
                "crawl_timestamp_utc": crawl_timestamp,
            },
        )
    """

    builder = ChartDataBuilder(
        datasets,
        metadata=metadata,
        custom_summary=custom_summary,
        include_empty_charts=include_empty_charts,
        top_n=top_n,
    )

    return builder.build().to_dict()


def prepare_summary_data(
    datasets: Mapping[str, Any],
    *,
    metadata: Mapping[str, Any] | None = None,
    custom_summary: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Prepare summary metrics without requiring chart rendering."""

    result = ChartDataBuilder(
        datasets,
        metadata=metadata,
        custom_summary=custom_summary,
    ).build()

    return {
        "target_site": result.target_site,
        "crawl_timestamp_utc": result.crawl_timestamp_utc,
        "generated_at": result.generated_at,
        "summary": result.summary,
        "metrics": result.metrics,
        "limitations": result.limitations,
        "diagnostics": result.diagnostics,
    }


def prepare_charts(
    datasets: Mapping[str, Any],
    *,
    metadata: Mapping[str, Any] | None = None,
    top_n: int = 10,
) -> list[dict[str, Any]]:
    """Return chart-ready structures only."""

    result = ChartDataBuilder(
        datasets,
        metadata=metadata,
        top_n=top_n,
    ).build()

    return result.charts


def save_chart_data_json(
    chart_data: Mapping[str, Any],
    output_path: str | Path,
    *,
    indent: int = 2,
) -> str:
    """
    Save prepared chart data as a JSON artifact.

    This is useful for the HTML dashboard and debugging.
    """

    path = Path(
        output_path
    ).expanduser()

    path.parent.mkdir(
        parents=True,
        exist_ok=True,
    )

    with path.open(
        "w",
        encoding="utf-8",
    ) as handle:

        json.dump(
            chart_data,
            handle,
            ensure_ascii=False,
            indent=indent,
            default=json_default,
        )

    LOGGER.info(
        "Chart data saved: %s",
        path,
    )

    return str(path)


# ============================================================
# PUBLIC EXPORTS
# ============================================================

__all__ = [
    "MODULE_ID",
    "MODULE_NAME",
    "SCHEMA_VERSION",
    "Metric",
    "ChartData",
    "ChartPreparationResult",
    "DatasetRegistry",
    "ChartDataBuilder",
    "normalize_record",
    "normalize_records",
    "prepare_chart_data",
    "prepare_summary_data",
    "prepare_charts",
    "save_chart_data_json",
]
