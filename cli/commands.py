
"""
SEO Auditor - CLI application workflow.

F054 - cli/commands.py

Connects:
- Configuration and logging
- URL management and discovery
- Robots policy and HTTP fetching
- Crawl scheduling
- Optional Playwright rendering
- Page extraction
- SEO analysis and diagnostics
- Data management
- Excel and HTML reporting

This module coordinates existing project modules.
It does not duplicate their core responsibilities.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import signal
import sys
import time

from collections import Counter
from dataclasses import asdict, is_dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping

from analysis.diagnostics import (
    build_diagnostic,
    diagnostic_from_exception,
)
from analysis.indexability import analyze_indexability
from analysis.canonicals import analyze_canonicals
from analysis.duplicates import analyze_duplicates
from analysis.content_analysis import analyze_content
from analysis.internal_links import analyze_internal_links
from analysis.performance import analyze_performance
from analysis.accessibility import analyze_accessibility
from analysis.security import analyze_security

from cli.arguments import (
    arguments_to_overrides,
    parse_arguments,
)

from config.settings import (
    SettingsError,
    load_settings,
)

from crawler.discovery import (
    URLDiscovery,
)
from crawler.fetcher import (
    HTTPFetcher,
)
from crawler.renderer import (
    BrowserRenderer,
)
from crawler.robots import (
    RobotsManager,
)
from crawler.scheduler import (
    CrawlScheduler,
)
from crawler.url_manager import (
    URLManager,
)

from extraction.page_data import (
    PageDataAssembler,
)

from reporting.charts import (
    prepare_chart_data,
)

from reporting.excel_report import (
    generate_excel_report,
)

from reporting.html_report import (
    generate_html_report,
)

from storage.data_manager import (
    DataManager,
)

from utils.logging import (
    get_logger,
    setup_logging,
    shutdown_logging,
)


LOGGER = logging.getLogger(__name__)

APPLICATION_DATASETS = (
    "pages",
    "links",
    "resources",
    "page_resources",
    "images",
    "structured_data",
    "findings",
    "diagnostics",
)

APPLICATION_NAME = "SEO Auditor"


# ============================================================
# EXCEPTIONS
# ============================================================


class CommandError(Exception):
    """Base exception for CLI command failures."""


class CrawlCommandError(CommandError):
    """Raised when crawl execution cannot continue."""


class ReportCommandError(CommandError):
    """Raised when report generation fails."""


# ============================================================
# GENERAL HELPERS
# ============================================================


def utc_now() -> str:
    """Return an ISO-8601 UTC timestamp."""

    return datetime.now(
        timezone.utc
    ).isoformat()


def _value(
    obj: Any,
    *names: str,
    default: Any = None,
) -> Any:
    """Read a value from a mapping or object."""

    if isinstance(obj, Mapping):

        for name in names:

            if name in obj and obj[name] is not None:
                return obj[name]

    for name in names:

        result = getattr(
            obj,
            name,
            None,
        )

        if result is not None:
            return result

    return default


def _to_dict(value: Any) -> dict[str, Any]:
    """Convert supported record objects into dictionaries."""

    if isinstance(value, Mapping):
        return dict(value)

    if is_dataclass(value) and not isinstance(value, type):
        return asdict(value)

    converter = getattr(
        value,
        "to_dict",
        None,
    )

    if callable(converter):

        result = converter()

        if isinstance(result, Mapping):
            return dict(result)

    if hasattr(value, "model_dump"):

        result = value.model_dump()

        if isinstance(result, Mapping):
            return dict(result)

    if hasattr(value, "__dict__"):

        return {
            key: item
            for key, item in vars(value).items()
            if not key.startswith("_")
        }

    return {"value": str(value)}


def _records(value: Any) -> list[dict[str, Any]]:
    """Normalize an analysis result into record dictionaries."""

    if value is None:
        return []

    if isinstance(value, Mapping):

        for key in (
            "records",
            "findings",
            "issues",
            "pages",
            "diagnostics",
            "results",
            "items",
        ):

            nested = value.get(key)

            if isinstance(nested, (list, tuple)):

                return [
                    _to_dict(item)
                    for item in nested
                ]

        return [dict(value)]

    for attribute in (
        "records",
        "findings",
        "issues",
        "pages",
        "diagnostics",
        "results",
        "items",
    ):

        nested = getattr(
            value,
            attribute,
            None,
        )

        if isinstance(nested, (list, tuple)):

            return [
                _to_dict(item)
                for item in nested
            ]

    if isinstance(value, (list, tuple)):

        return [
            _to_dict(item)
            for item in value
        ]

    return [_to_dict(value)]


def _safe_json_value(value: Any) -> Any:
    """Convert nested records into JSON-compatible data."""

    if value is None:
        return None

    if isinstance(value, (str, int, float, bool)):
        return value

    if isinstance(value, Path):
        return str(value)

    if isinstance(value, (datetime,)):
        return value.isoformat()

    if isinstance(value, Mapping):

        return {
            str(key): _safe_json_value(item)
            for key, item in value.items()
        }

    if isinstance(value, (list, tuple, set)):

        return [
            _safe_json_value(item)
            for item in value
        ]

    return _to_dict(value)


def _setting(
    settings: Any,
    name: str,
    default: Any = None,
) -> Any:
    """Read a setting with a safe fallback."""

    return _value(
        settings,
        name,
        default=default,
    )


def _ensure_directory(path: str | Path) -> Path:
    """Create and return a directory."""

    result = Path(path).expanduser()

    result.mkdir(
        parents=True,
        exist_ok=True,
    )

    return result.resolve()


# ============================================================
# CLI CONFIGURATION MAPPING
# ============================================================


def _build_settings_overrides(
    args: Any,
) -> dict[str, Any]:
    """
    Translate CLI arguments into actual Settings model fields.

    The CLI uses friendly argument names. The Settings model
    uses explicit configuration field names.
    """

    raw = arguments_to_overrides(args)

    if args.command == "report":
        return {
            "log_level": raw.get(
                "log_level",
                "INFO",
            ),
            "output_dir": raw.get(
                "output_dir",
                Path("output"),
            ),
        }

    mapping = {
        "max_urls": "max_urls",
        "max_depth": "max_depth",
        "concurrency": "max_concurrent_requests",
        "timeout": "http_timeout_seconds",
        "page_timeout": "read_timeout_seconds",
        "rate_limit": "per_host_delay_seconds",
        "retries": "max_retries",
        "user_agent": "user_agent",
        "follow_redirects": "follow_redirects",
        "robots_policy": "robots_policy",
        "render": "render_mode",
        "render_concurrency": "browser_concurrency",
        "browser": "browser",
        "render_timeout": "browser_timeout_seconds",
        "include_subdomains": "include_subdomains",
        "follow_query_parameters": "crawl_query_parameters",
        "log_level": "log_level",
        "log_dir": "log_dir",
        "output_dir": "output_dir",
        "excel_dir": "excel_output_dir",
        "html_dir": "html_output_dir",
        "no_excel": "excel_enabled",
        "no_html": "html_report_enabled",
        "security_checks": "analyze_security",
        "accessibility": "analyze_accessibility",
    }

    overrides: dict[str, Any] = {}

    for cli_name, setting_name in mapping.items():

        if cli_name not in raw:
            continue

        value = raw[cli_name]

        if cli_name in ("no_excel", "no_html"):
            value = not bool(value)

        overrides[setting_name] = value

    if "include" in raw and raw["include"] is not None:
        overrides["include_patterns"] = tuple(raw["include"])

    if "exclude" in raw and raw["exclude"] is not None:
        overrides["exclude_patterns"] = tuple(raw["exclude"])

    # Explicit output switches take precedence over defaults.
    if raw.get("no_excel"):
        overrides["excel_enabled"] = False

    if raw.get("no_html"):
        overrides["html_report_enabled"] = False

    return overrides


def _load_effective_settings(
    args: Any,
) -> Any:
    """Load and validate the effective application settings."""

    overrides = _build_settings_overrides(
        args
    )

    try:

        return load_settings(
            cli_overrides=overrides
        )

    except (SettingsError, ValueError) as exc:

        raise CommandError(
            f"Configuration validation failed: {exc}"
        ) from exc


# ============================================================
# LOGGING
# ============================================================


def _initialize_logging(
    settings: Any,
) -> logging.Logger:
    """Initialize project logging."""

    try:

        setup_logging(
            settings
        )

    except Exception as exc:

        raise CommandError(
            f"Unable to initialize application logging: {exc}"
        ) from exc

    return get_logger(
        "seo_auditor"
    )


# ============================================================
# DATASET MANAGEMENT
# ============================================================


def _create_data_manager() -> DataManager:
    """Create the application's central dataset manager."""

    return DataManager(
        datasets=APPLICATION_DATASETS,
        strict_relationships=False,
    )


def _append_records(
    manager: DataManager,
    dataset: str,
    records: Any,
) -> None:
    """Append normalized records to the selected dataset."""

    if records is None:
        return

    for record in _records(records):

        try:

            manager.add_record(
                dataset,
                record,
                on_duplicate="return",
            )

        except Exception:

            LOGGER.exception(
                "Could not store a record in dataset '%s'.",
                dataset,
            )


def _export_datasets(
    manager: DataManager,
) -> dict[str, list[dict[str, Any]]]:
    """Export all application datasets."""

    result = {}

    for dataset in APPLICATION_DATASETS:

        try:

            result[dataset] = [
                _to_dict(record)
                for record in manager.export_records(
                    dataset
                )
            ]

        except Exception:

            LOGGER.exception(
                "Unable to export dataset '%s'.",
                dataset,
            )

            result[dataset] = []

    return result


# ============================================================
# CRAWL RECORD HELPERS
# ============================================================


def _response_html(
    response: Any,
) -> str | None:
    """Extract HTML text from an HTTP fetch result."""

    if response is None:
        return None

    body_text = getattr(
        response,
        "body_text",
        None,
    )

    if callable(body_text):

        try:
            return body_text()

        except Exception:
            LOGGER.debug(
                "Could not decode response body.",
                exc_info=True,
            )

    body = _value(
        response,
        "body",
        "content",
        default=None,
    )

    if isinstance(body, bytes):

        try:
            return body.decode(
                "utf-8",
                errors="replace",
            )

        except Exception:
            return None

    if isinstance(body, str):
        return body

    return None


def _response_headers(
    response: Any,
) -> dict[str, Any]:
    """Extract HTTP response headers."""

    headers = _value(
        response,
        "response_headers",
        "headers",
        default={},
    )

    if isinstance(headers, Mapping):
        return dict(headers)

    return {}


def _browser_requests(
    render_result: Any,
) -> list[dict[str, Any]]:
    """Convert browser request observations into dictionaries."""

    if render_result is None:
        return []

    requests = _value(
        render_result,
        "requests",
        default=[],
    )

    return [
        _to_dict(item)
        for item in (requests or [])
    ]


def _browser_errors(
    render_result: Any,
) -> list[dict[str, Any]]:
    """Collect browser diagnostics."""

    if render_result is None:
        return []

    result = []

    for name in (
        "diagnostics",
        "page_errors",
        "failed_requests",
        "console_errors",
    ):

        values = _value(
            render_result,
            name,
            default=[],
        )

        if isinstance(values, (list, tuple)):

            result.extend(
                _to_dict(item)
                for item in values
            )

    return result


# ============================================================
# DISCOVERY
# ============================================================


def _build_seed_urls(
    args: Any,
    settings: Any,
) -> list[str]:
    """
    Resolve seed URLs.

    An explicit CLI URL takes priority.
    Default execution can use SEO_AUDITOR_SEED_URL.
    """

    url = getattr(
        args,
        "url",
        None,
    )

    if url:
        return [str(url)]

    configured = os.getenv(
        "SEO_AUDITOR_SEED_URL",
        "",
    ).strip()

    if configured:
        return [configured]

    raise CrawlCommandError(
        "No seed URL was supplied. Run:\n"
        "python audit.py crawl https://example.com\n\n"
        "For default execution, set SEO_AUDITOR_SEED_URL "
        "in your .env file."
    )


async def _discover_initial_urls(
    settings: Any,
    url_manager: URLManager,
    robots_manager: RobotsManager,
    seed_urls: list[str],
    sitemap_urls: list[str] | None = None,
) -> tuple[URLDiscovery, list[str]]:
    """Discover seed and sitemap URLs."""

    discovery = URLDiscovery(
        settings,
        url_manager,
        robots_manager=robots_manager,
    )

    await discovery.discover(
        seed_urls=seed_urls,
        user_urls=sitemap_urls,
        discover_shopify=True,
    )

    discovered = url_manager.get_pending_urls()

    LOGGER.info(
        "Initial URL discovery registered %s pending URLs.",
        len(discovered),
    )

    return discovery, list(discovered)


# ============================================================
# PAGE EXTRACTION
# ============================================================


def _build_page_assembler(
    manager: DataManager,
    settings: Any,
) -> PageDataAssembler:
    """Initialize the configured extraction pipeline."""

    assembler = PageDataAssembler(
        data_manager=manager,
        auto_load_extractors=True,
        fail_on_missing_extractor=False,
    )

    assembler.load_default_extractors()

    LOGGER.info(
        "Page extraction pipeline initialized."
    )

    return assembler


def _extract_page(
    assembler: PageDataAssembler,
    record: Any,
    rendered_html: str | None,
    render_result: Any,
) -> Any:
    """Run the canonical page extraction pipeline."""

    response = _value(
        record,
        "response",
    )

    requested_url = str(
        _value(
            record,
            "url",
            default="",
        )
    )

    final_url = _value(
        record,
        "final_url",
        default=requested_url,
    )

    source_html = _response_html(
        response
    )

    headers = _response_headers(
        response
    )

    redirect_chain = _value(
        response,
        "redirect_chain",
        default=[],
    )

    page_result = assembler.extract_page(
        requested_url=requested_url,
        response=response,
        source_html=source_html,
        rendered_html=rendered_html,
        final_url=final_url,
        headers=headers,
        redirect_chain=redirect_chain,
        browser_requests=_browser_requests(
            render_result
        ),
        rendered=rendered_html is not None,
        persist=False,
    )

    return page_result


# ============================================================
# CRAWL CALLBACKS
# ============================================================


class CrawlWorkflow:
    """
    Coordinates per-page rendering, extraction and discovery.

    Scheduler callbacks run after an HTTP response is captured.
    """

    def __init__(
        self,
        *,
        settings: Any,
        discovery: URLDiscovery,
        assembler: PageDataAssembler,
        renderer: BrowserRenderer | None,
        manager: DataManager,
    ) -> None:

        self.settings = settings
        self.discovery = discovery
        self.assembler = assembler
        self.renderer = renderer
        self.manager = manager

        self.page_results: dict[str, Any] = {}

        self.render_results: dict[str, Any] = {}

        self.diagnostics: list[dict[str, Any]] = []

        self.partial_data = False

    async def on_result(
        self,
        crawl_record: Any,
    ) -> None:
        """Render and extract one successfully fetched page."""

        url = str(
            _value(
                crawl_record,
                "url",
                default="",
            )
        )

        response = _value(
            crawl_record,
            "response",
        )

        status = _value(
            crawl_record,
            "status",
            default="",
        )

        if response is None:
            return

        source_html = _response_html(
            response
        )

        if source_html is None:
            return

        content_type = str(
            _value(
                response,
                "content_type",
                default="",
            )
        ).lower()

        if "html" not in content_type and content_type:
            return

        rendered_html = None
        render_result = None

        # ----------------------------------------------------
        # Optional JavaScript rendering
        # ----------------------------------------------------

        if (
            self.renderer is not None
            and _setting(
                self.settings,
                "render_mode",
                "off",
            ) == "javascript"
        ):

            try:

                render_result = await self.renderer.render(
                    url
                )

                rendered_html = _value(
                    render_result,
                    "html",
                    "rendered_html",
                )

                self.render_results[url] = render_result

                for diagnostic in _browser_errors(
                    render_result
                ):

                    self.diagnostics.append(
                        build_diagnostic(
                            message=str(
                                diagnostic.get(
                                    "message",
                                    diagnostic.get(
                                        "error",
                                        "Browser diagnostic.",
                                    ),
                                )
                            ),
                            category="browser",
                            severity="warning",
                            stage="rendering",
                            url=url,
                            source="crawler.renderer",
                            details=diagnostic,
                        ).to_dict()
                    )

            except Exception as exc:

                self.partial_data = True

                LOGGER.warning(
                    "JavaScript rendering failed for %s: %s",
                    url,
                    exc,
                )

                self.diagnostics.append(
                    diagnostic_from_exception(
                        exc,
                        stage="rendering",
                        url=url,
                        source="crawler.renderer",
                    ).to_dict()
                )

        # ----------------------------------------------------
        # Page extraction
        # ----------------------------------------------------

        try:

            result = _extract_page(
                self.assembler,
                crawl_record,
                rendered_html,
                render_result,
            )

            result_dict = _to_dict(
                result
            )

            self.page_results[url] = result_dict

            page_record = _value(
                result,
                "page",
                "page_record",
            )

            if page_record is not None:

                _append_records(
                    self.manager,
                    "pages",
                    [page_record],
                )

            # Persist extractor-produced datasets from the
            # assembler's central data manager.
            self._collect_assembler_datasets()

            page_diagnostics = _value(
                result,
                "diagnostics",
                default=[],
            )

            for item in page_diagnostics or []:

                diagnostic = _to_dict(item)

                self.diagnostics.append(
                    diagnostic
                )

        except Exception as exc:

            self.partial_data = True

            LOGGER.exception(
                "Page extraction failed for %s.",
                url,
            )

            self.diagnostics.append(
                diagnostic_from_exception(
                    exc,
                    stage="extraction",
                    url=url,
                    source="extraction.page_data",
                ).to_dict()
            )

    def _collect_assembler_datasets(self) -> None:
        """Copy available extraction datasets from the assembler."""

        source_manager = getattr(
            self.assembler,
            "data_manager",
            None,
        )

        if source_manager is None:
            return

        dataset_mapping = {
            "links": "links",
            "resources": "resources",
            "page_resources": "page_resources",
            "images": "images",
            "structured_data": "structured_data",
            "diagnostics": "diagnostics",
        }

        for source_name, target_name in dataset_mapping.items():

            try:

                if not source_manager.dataset_exists(
                    source_name
                ):
                    continue

                records = source_manager.export_records(
                    source_name
                )

                existing = {
                    str(
                        item.get(
                            "record_id",
                            item.get(
                                "link_id",
                                item.get(
                                    "resource_id",
                                    item.get(
                                        "image_id",
                                        "",
                                    ),
                                ),
                            ),
                        )
                    )
                    for item in self.manager.export_records(
                        target_name
                    )
                }

                for record in records:

                    converted = _to_dict(
                        record
                    )

                    identifier = str(
                        _value(
                            converted,
                            "record_id",
                            "link_id",
                            "resource_id",
                            "relationship_id",
                            "image_id",
                            "structured_data_id",
                            default="",
                        )
                    )

                    if identifier and identifier in existing:
                        continue

                    try:

                        self.manager.add_record(
                            target_name,
                            converted,
                            on_duplicate="return",
                        )

                    except Exception:

                        LOGGER.debug(
                            "Dataset record copy skipped.",
                            exc_info=True,
                        )

            except Exception:

                LOGGER.debug(
                    "Could not collect assembler dataset %s.",
                    source_name,
                    exc_info=True,
                )

    async def discover_links(
        self,
        crawl_record: Any,
    ) -> list[str]:
        """Discover internal links from fetched page HTML."""

        html = _response_html(
            _value(
                crawl_record,
                "response",
            )
        )

        if not html:
            return []

        url = str(
            _value(
                crawl_record,
                "final_url",
                "url",
                default="",
            )
        )

        depth = int(
            _value(
                crawl_record,
                "depth",
                default=0,
            )
        )

        try:

            result = self.discovery.discover_internal_links(
                html,
                url,
                depth=depth + 1,
            )

            return list(
                result or []
            )

        except Exception as exc:

            LOGGER.warning(
                "Internal link discovery failed for %s: %s",
                url,
                exc,
            )

            self.diagnostics.append(
                diagnostic_from_exception(
                    exc,
                    stage="discovery",
                    url=url,
                    source="crawler.discovery",
                ).to_dict()
            )

            self.partial_data = True

            return []


# ============================================================
# SEO ANALYSIS
# ============================================================


def _run_analysis(
    datasets: dict[str, list[dict[str, Any]]],
    settings: Any,
) -> tuple[dict[str, list[dict[str, Any]]], list[str]]:
    """
    Run enabled analysis modules.

    Raw observations remain in their own datasets.
    Derived results are stored as findings.
    """

    pages = datasets["pages"]
    links = datasets["links"]
    resources = datasets["resources"]

    findings: list[dict[str, Any]] = []

    diagnostics: list[str] = []

    analyses = (
        (
            "analyze_indexability",
            "analyze_indexability",
            lambda: analyze_indexability(
                pages,
            ),
        ),
        (
            "analyze_canonicals",
            "analyze_canonicals",
            lambda: analyze_canonicals(
                pages
            ),
        ),
        (
            "analyze_duplicates",
            "analyze_duplicates",
            lambda: analyze_duplicates(
                pages
            ),
        ),
        (
            "analyze_content",
            "analyze_content",
            lambda: analyze_content(
                pages
            ),
        ),
        (
            "analyze_internal_links",
            "analyze_internal_links",
            lambda: analyze_internal_links(
                pages,
                links,
            ),
        ),
        (
            "analyze_performance",
            "analyze_performance",
            lambda: analyze_performance(
                pages
            ),
        ),
        (
            "analyze_accessibility",
            "analyze_accessibility",
            lambda: analyze_accessibility(
                pages
            ),
        ),
        (
            "analyze_security",
            "analyze_security",
            lambda: analyze_security(
                pages
            ),
        ),
    )

    for setting_name, module_name, operation in analyses:

        if not _setting(
            settings,
            setting_name,
            True,
        ):
            continue

        try:

            LOGGER.info(
                "Running analysis: %s",
                module_name,
            )

            result = operation()

            result_records = _records(
                result
            )

            for item in result_records:

                item.setdefault(
                    "analysis_module",
                    module_name,
                )

                item.setdefault(
                    "record_type",
                    "analysis_result",
                )

                findings.append(
                    item
                )

        except Exception as exc:

            message = (
                f"{module_name} failed: {exc}"
            )

            LOGGER.exception(
                message
            )

            diagnostics.append(
                message
            )

    # --------------------------------------------------------
    # Resource availability is preserved separately.
    # --------------------------------------------------------

    if not resources:
        diagnostics.append(
            "No resource records were collected."
        )

    datasets["findings"] = findings

    return datasets, diagnostics


# ============================================================
# DIAGNOSTIC CONSOLIDATION
# ============================================================


def _build_diagnostic_records(
    crawl_records: list[Any],
    workflow: CrawlWorkflow,
    analysis_errors: list[str],
    scheduler_diagnostics: list[Any] | None = None,
) -> list[dict[str, Any]]:
    """Consolidate crawl, scheduler, extraction and analysis diagnostics."""

    diagnostics = [
        _to_dict(item)
        for item in workflow.diagnostics
    ]

    # --------------------------------------------------------
    # Scheduler-level diagnostics
    # --------------------------------------------------------

    for item in scheduler_diagnostics or []:

        converted = _to_dict(item)

        message = converted.get("message")

        if not message:
            continue

        diagnostics.append(
            build_diagnostic(
                message=str(message),
                category=converted.get(
                    "category",
                    "crawl_scheduler",
                ),
                severity="warning",
                stage="crawl",
                url=converted.get("url"),
                source="crawler.scheduler",
                details={
                    **(
                        converted.get("details", {})
                        if isinstance(
                            converted.get("details"),
                            Mapping,
                        )
                        else {}
                    ),
                    "timestamp": converted.get("timestamp"),
                },
            ).to_dict()
        )

    # --------------------------------------------------------
    # Individual crawl records
    # --------------------------------------------------------

    for record in crawl_records:

        converted = _to_dict(
            record
        )

        error_message = converted.get(
            "error_message"
        )

        if error_message:

            diagnostics.append(
                build_diagnostic(
                    message=str(error_message),
                    category=converted.get(
                        "error_category",
                        "crawl_failure",
                    ),
                    severity="error",
                    stage="crawl",
                    url=converted.get("url"),
                    source="crawler.scheduler",
                    details=converted,
                ).to_dict()
            )

        for item in converted.get(
            "diagnostics",
            [],
        ):

            diagnostics.append(
                _to_dict(item)
            )

    # --------------------------------------------------------
    # Analysis diagnostics
    # --------------------------------------------------------

    for message in analysis_errors:

        diagnostics.append(
            build_diagnostic(
                message=message,
                category="analysis_failure",
                severity="error",
                stage="analysis",
                source="cli.commands",
            ).to_dict()
        )

    return diagnostics


# ============================================================
# REPORT METADATA
# ============================================================


def _build_report_metadata(
    seed_urls: list[str],
    crawl_summary: Any = None,
) -> dict[str, Any]:
    """Build report metadata."""

    return {
        "application": APPLICATION_NAME,
        "generated_at": utc_now(),
        "target_site": seed_urls[0] if seed_urls else None,
        "seed_urls": seed_urls,
        "crawl_summary": (
            _to_dict(crawl_summary)
            if crawl_summary is not None
            else {}
        ),
    }


# ============================================================
# REPORT GENERATION
# ============================================================


def _generate_reports(
    datasets: dict[str, list[dict[str, Any]]],
    settings: Any,
    *,
    metadata: Mapping[str, Any],
    partial_data: bool = False,
) -> dict[str, Any]:
    """Generate enabled Excel and HTML reports."""

    result: dict[str, Any] = {
        "excel": None,
        "html": None,
        "warnings": [],
    }

    output_dir = _ensure_directory(
        _setting(
            settings,
            "output_dir",
            Path("output"),
        )
    )

    chart_data = prepare_chart_data(
        datasets,
        metadata=metadata,
    )

    # --------------------------------------------------------
    # Excel report
    # --------------------------------------------------------

    if _setting(
        settings,
        "excel_enabled",
        True,
    ):

        excel_dir = _ensure_directory(
            _setting(
                settings,
                "excel_output_dir",
                output_dir,
            )
        )

        try:

            excel_result = generate_excel_report(
                datasets,
                excel_dir,
                chart_data=chart_data,
                metadata=metadata,
            )

            result["excel"] = _safe_json_value(
                excel_result
            )

            LOGGER.info(
                "Excel report generated in %s.",
                excel_dir,
            )

        except Exception as exc:

            message = (
                f"Excel report generation failed: {exc}"
            )

            result["warnings"].append(
                message
            )

            LOGGER.exception(
                message
            )

    # --------------------------------------------------------
    # HTML report
    # --------------------------------------------------------

    if _setting(
        settings,
        "html_report_enabled",
        True,
    ):

        html_dir = _ensure_directory(
            _setting(
                settings,
                "html_output_dir",
                output_dir / "html",
            )
        )

        try:

            html_result = generate_html_report(
                datasets=datasets,
                output_dir=html_dir,
                metadata=metadata,
                chart_data=chart_data,
                crawl_configuration=(
                    settings.model_dump()
                    if hasattr(settings, "model_dump")
                    else {}
                ),
                crawl_status=(
                    "Partial crawl"
                    if partial_data
                    else "Completed"
                ),
                partial_data=partial_data,
                export_companion_json=True,
            )

            result["html"] = _safe_json_value(
                html_result
            )

            LOGGER.info(
                "HTML dashboard generated: %s",
                _value(
                    html_result,
                    "output_path",
                    default=html_dir,
                ),
            )

        except Exception as exc:

            message = (
                f"HTML dashboard generation failed: {exc}"
            )

            result["warnings"].append(
                message
            )

            LOGGER.exception(
                message
            )

    return result


# ============================================================
# CRAWL EXECUTION
# ============================================================


async def _execute_crawl(
    args: Any,
    settings: Any,
) -> dict[str, Any]:
    """Execute the complete crawl, extraction and reporting workflow."""

    started_at = time.monotonic()

    seed_urls = _build_seed_urls(
        args,
        settings,
    )

    logger = _initialize_logging(
        settings
    )

    logger.info(
        "Starting SEO Auditor for %s.",
        seed_urls[0],
    )

    manager = _create_data_manager()

    url_manager = URLManager(
        settings,
        seed_urls=seed_urls,
    )

    robots_manager = RobotsManager(
        settings
    )

    fetcher = HTTPFetcher(
        settings
    )

    renderer: BrowserRenderer | None = None

    discovery: URLDiscovery | None = None

    crawl_summary = None

    workflow: CrawlWorkflow | None = None

    partial_data = False

    analysis_errors: list[str] = []

    try:

        # ----------------------------------------------------
        # URL discovery
        # ----------------------------------------------------

        discovery, initial_urls = await _discover_initial_urls(
            settings,
            url_manager,
            robots_manager,
            seed_urls,
            sitemap_urls=getattr(
                args,
                "sitemap",
                None,
            ),
        )

        if not initial_urls:
            initial_urls = list(seed_urls)

        max_urls = int(
            _setting(
                settings,
                "max_urls",
                1000,
            )
        )

        if max_urls > 0:
            initial_urls = initial_urls[:max_urls]

        # ----------------------------------------------------
        # Data and extraction initialization
        # ----------------------------------------------------

        assembler = _build_page_assembler(
            manager,
            settings,
        )

        # ----------------------------------------------------
        # Optional browser renderer
        # ----------------------------------------------------

        if _setting(
            settings,
            "render_mode",
            "off",
        ) == "javascript":

            renderer = BrowserRenderer(
                settings,
                browser_type=_setting(
                    settings,
                    "browser",
                    "chromium",
                ),
            )

            await renderer.start()

        workflow = CrawlWorkflow(
            settings=settings,
            discovery=discovery,
            assembler=assembler,
            renderer=renderer,
            manager=manager,
        )

        # ----------------------------------------------------
        # Scheduler
        # ----------------------------------------------------

        scheduler = CrawlScheduler(
            settings,
            fetcher=fetcher,
            url_manager=url_manager,
            robots_checker=robots_manager,
            link_discoverer=workflow.discover_links,
            on_result=workflow.on_result,
        )

        if getattr(args, "dry_run", False):

            return {
                "success": True,
                "mode": "dry_run",
                "seed_urls": seed_urls,
                "initial_discovered_urls": initial_urls,
                "discovery": discovery.get_report().to_dict(),
                "message": (
                    "Configuration and initial discovery "
                    "completed. No crawl requests were executed."
                ),
            }

        LOGGER.info(
            "Starting crawl with %s initial URLs.",
            len(initial_urls),
        )

        crawl_summary = await scheduler.run(
            initial_urls
        )

        crawl_records = list(
            scheduler.records
        )

        # ----------------------------------------------------
        # ACCURATE CRAWL COMPLETION STATUS
        # ----------------------------------------------------

        status_counts = _value(
            crawl_summary,
            "status_counts",
            default={},
        )

        if not isinstance(status_counts, Mapping):
            status_counts = {}

        scheduled_count = int(
            _value(
                crawl_summary,
                "scheduled_count",
                default=0,
            ) or 0
        )

        recorded_count = sum(
            int(count or 0)
            for count in status_counts.values()
        )

        pending_count = max(
            scheduled_count - recorded_count,
            0,
        )

        partial_data = (
            workflow.partial_data
            or bool(
                _value(
                    crawl_summary,
                    "failed_count",
                    default=0,
                )
            )
            or bool(
                _value(
                    crawl_summary,
                    "skipped_count",
                    default=0,
                )
            )
            or pending_count > 0
            or bool(
                _value(
                    crawl_summary,
                    "stopped_by_request",
                    default=False,
                )
            )
        )

        # ----------------------------------------------------
        # Store crawl diagnostics
        # ----------------------------------------------------

        diagnostic_records = _build_diagnostic_records(
            crawl_records,
            workflow,
            analysis_errors,
            scheduler_diagnostics=scheduler.diagnostics,
        )

        _append_records(
            manager,
            "diagnostics",
            diagnostic_records,
        )

        # ----------------------------------------------------
        # Run analysis
        # ----------------------------------------------------

        datasets = _export_datasets(
            manager
        )

        # Ensure canonical page results are retained even
        # if a module's optional persistence was disabled.
        if not datasets["pages"]:

            datasets["pages"] = [
                _to_dict(
                    _value(
                        item,
                        "page",
                        default=item,
                    )
                )
                for item in workflow.page_results.values()
            ]

        datasets, analysis_errors = _run_analysis(
            datasets,
            settings,
        )

        if analysis_errors:

            partial_data = True

            extra_diagnostics = [
                build_diagnostic(
                    message=message,
                    category="analysis_failure",
                    severity="error",
                    stage="analysis",
                    source="cli.commands",
                ).to_dict()
                for message in analysis_errors
            ]

            datasets["diagnostics"].extend(
                extra_diagnostics
            )

        # ----------------------------------------------------
        # Reporting
        # ----------------------------------------------------

        metadata = _build_report_metadata(
            seed_urls,
            crawl_summary,
        )

        reports = _generate_reports(
            datasets,
            settings,
            metadata=metadata,
            partial_data=partial_data,
        )

        elapsed = round(
            time.monotonic() - started_at,
            3,
        )

        result = {
            "success": True,
            "command": "crawl",
            "started_at": None,
            "completed_at": utc_now(),
            "elapsed_seconds": elapsed,
            "seed_urls": seed_urls,
            "crawl_summary": _to_dict(
                crawl_summary
            ),
            "discovery": discovery.get_report().to_dict(),
            "dataset_counts": {
                name: len(records)
                for name, records in datasets.items()
            },
            "partial_data": partial_data,
            "reports": reports,
            "analysis_errors": analysis_errors,
        }

        LOGGER.info(
            "SEO audit finished in %.2f seconds.",
            elapsed,
        )

        return result

    except asyncio.CancelledError:

        LOGGER.warning(
            "Crawl cancellation requested."
        )

        raise

    except Exception as exc:

        LOGGER.exception(
            "SEO audit workflow failed."
        )

        raise CrawlCommandError(
            f"SEO audit workflow failed: {exc}"
        ) from exc

    finally:

        # ----------------------------------------------------
        # Graceful resource cleanup
        # ----------------------------------------------------

        if renderer is not None:

            try:
                await renderer.close()

            except Exception:
                LOGGER.exception(
                    "Browser renderer cleanup failed."
                )

        if discovery is not None:

            try:
                await discovery.close()

            except Exception:
                LOGGER.exception(
                    "Discovery cleanup failed."
                )

        try:
            await fetcher.close()

        except Exception:
            LOGGER.exception(
                "HTTP fetcher cleanup failed."
            )

        try:
            await robots_manager.close()

        except Exception:
            LOGGER.exception(
                "Robots manager cleanup failed."
            )


# ============================================================
# EXISTING DATASET LOADING
# ============================================================


def _load_json_dataset(
    path: Path,
) -> list[dict[str, Any]]:
    """Load one JSON dataset safely."""

    if not path.is_file():
        return []

    try:

        with path.open(
            "r",
            encoding="utf-8",
        ) as handle:

            value = json.load(
                handle
            )

    except (OSError, json.JSONDecodeError) as exc:

        raise ReportCommandError(
            f"Unable to load dataset {path}: {exc}"
        ) from exc

    if not isinstance(value, list):

        raise ReportCommandError(
            f"Expected a list of records in {path}."
        )

    return [
        dict(item)
        for item in value
        if isinstance(item, Mapping)
    ]


def _load_existing_datasets(
    input_dir: str | Path,
) -> dict[str, list[dict[str, Any]]]:
    """Load companion JSON datasets produced by the dashboard."""

    directory = Path(
        input_dir
    ).expanduser().resolve()

    if not directory.is_dir():

        raise ReportCommandError(
            f"Input directory does not exist: {directory}"
        )

    candidates = (
        directory / "dashboard_data",
        directory,
    )

    data_directory = next(
        (
            candidate
            for candidate in candidates
            if candidate.is_dir()
            and any(
                (candidate / f"{name}.json").is_file()
                for name in (
                    "pages",
                    "links",
                    "resources",
                    "issues",
                    "diagnostics",
                )
            )
        ),
        None,
    )

    if data_directory is None:

        raise ReportCommandError(
            "No supported companion JSON datasets were found. "
            "Expected a dashboard_data directory or JSON files "
            "in the input directory."
        )

    datasets = {}

    for name in (
        "pages",
        "links",
        "resources",
        "issues",
        "diagnostics",
    ):

        datasets[name] = _load_json_dataset(
            data_directory / f"{name}.json"
        )

    # Map dashboard issue records into the application's
    # findings dataset without discarding the original issue set.
    datasets["findings"] = list(
        datasets["issues"]
    )

    datasets["page_resources"] = []
    datasets["images"] = []
    datasets["structured_data"] = []

    return datasets


# ============================================================
# REPORT-ONLY COMMAND
# ============================================================


def _execute_report(
    args: Any,
    settings: Any,
) -> dict[str, Any]:
    """Regenerate reports from previously exported JSON datasets."""

    logger = _initialize_logging(
        settings
    )

    logger.info(
        "Loading existing audit datasets."
    )

    datasets = _load_existing_datasets(
        args.input
    )

    metadata = {
        "application": APPLICATION_NAME,
        "generated_at": utc_now(),
        "source_directory": str(
            Path(args.input).resolve()
        ),
        "report_mode": "existing_data",
    }

    # Honor report-only CLI switches.
    class ReportSettings:
        pass

    report_settings = ReportSettings()

    report_settings.output_dir = Path(
        args.output_dir
    )

    report_settings.excel_output_dir = Path(
        args.output_dir
    )

    report_settings.html_output_dir = (
        Path(args.output_dir) / "html"
    )

    report_settings.excel_enabled = bool(
        args.excel
    )

    report_settings.html_report_enabled = bool(
        args.html
    )

    report_settings.log_level = args.log_level

    reports = _generate_reports(
        datasets,
        report_settings,
        metadata=metadata,
        partial_data=False,
    )

    return {
        "success": True,
        "command": "report",
        "dataset_counts": {
            name: len(records)
            for name, records in datasets.items()
        },
        "reports": reports,
    }


# ============================================================
# PUBLIC COMMAND DISPATCH
# ============================================================


def execute_command(
    args: Any,
) -> dict[str, Any]:
    """
    Execute the selected CLI command.

    This is the main public entry point used by audit.py.
    """

    if args is None:
        raise CommandError(
            "Command arguments are required."
        )

    settings = _load_effective_settings(
        args
    )

    try:

        if args.command == "report":

            return _execute_report(
                args,
                settings,
            )

        if args.command == "crawl":

            return asyncio.run(
                _execute_crawl(
                    args,
                    settings,
                )
            )

        raise CommandError(
            f"Unsupported command: {args.command}"
        )

    except KeyboardInterrupt:

        LOGGER.warning(
            "Execution interrupted by the user."
        )

        return {
            "success": False,
            "interrupted": True,
        }


def main(
    argv: list[str] | None = None,
) -> int:
    """
    Application CLI entry point.

    Returns:
        0 for successful execution.
        1 for application/runtime failure.
        2 for argument parsing failure.
    """

    try:

        args = parse_arguments(
            argv
        )

        result = execute_command(
            args
        )

        print(
            json.dumps(
                _safe_json_value(result),
                ensure_ascii=False,
                indent=2,
            )
        )

        return (
            0
            if result.get("success", False)
            else 1
        )

    except SystemExit as exc:

        return int(
            exc.code
            if isinstance(exc.code, int)
            else 0
        )

    except Exception as exc:

        print(
            f"\n{APPLICATION_NAME} error: {exc}",
            file=sys.stderr,
        )

        return 1

    finally:

        try:
            shutdown_logging()

        except Exception:
            pass


# ============================================================
# PUBLIC EXPORTS
# ============================================================


__all__ = [
    "CommandError",
    "CrawlCommandError",
    "ReportCommandError",
    "execute_command",
    "main",
]
