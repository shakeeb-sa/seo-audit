
"""
SEO Auditor - Application Settings

Responsibilities:
- Load application defaults from config.defaults.
- Load optional environment variables from the project .env file.
- Apply command-line overrides.
- Validate effective settings using Pydantic.
- Expose a single typed Settings object to the application.

Configuration precedence:
    1. Command-line overrides
    2. Environment variables / .env
    3. Application defaults

This module does not create output directories or start crawling.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any, Literal, Mapping

from dotenv import load_dotenv
from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    ValidationError,
    field_validator,
    model_validator,
)

from config import defaults


# ============================================================
# CONSTANTS
# ============================================================

PROJECT_ROOT = defaults.BASE_DIR

DEFAULT_ENV_FILE = PROJECT_ROOT / ".env"

ENV_PREFIX = "SEO_AUDITOR_"

CSV_FIELDS = {
    "allowed_domains",
    "include_patterns",
    "exclude_patterns",
    "query_parameter_allowlist",
    "query_parameter_denylist",
    "excluded_extensions",
}

ENV_ALIASES = {
    "environment": "ENV",
    "max_concurrent_requests": "MAX_CONCURRENCY",
}

# ============================================================
# EXCEPTIONS
# ============================================================


class SettingsError(Exception):
    """Raised when application settings cannot be loaded or validated."""


# ============================================================
# SETTINGS MODEL
# ============================================================


class Settings(BaseModel):
    """
    Validated SEO Auditor application configuration.

    Settings are immutable in normal application use.
    Use with_overrides() to create a separately validated configuration.
    """

    model_config = ConfigDict(
        extra="forbid",
        frozen=True,
        str_strip_whitespace=True,
        validate_default=True,
    )

    # --------------------------------------------------------
    # Application
    # --------------------------------------------------------

    app_name: str = defaults.APP_NAME
    app_version: str = defaults.APP_VERSION

    environment: str = defaults.DEFAULT_ENVIRONMENT

    log_level: Literal[
        "DEBUG",
        "INFO",
        "WARNING",
        "ERROR",
        "CRITICAL",
    ] = defaults.DEFAULT_LOG_LEVEL

    user_agent: str = defaults.DEFAULT_USER_AGENT

    # --------------------------------------------------------
    # Crawl scope and URL discovery
    # --------------------------------------------------------

    max_urls: int = Field(
        default=defaults.DEFAULT_MAX_URLS,
        ge=1,
    )

    max_depth: int = Field(
        default=defaults.DEFAULT_MAX_DEPTH,
        ge=0,
    )

    max_sitemap_urls: int = Field(
        default=defaults.DEFAULT_MAX_SITEMAP_URLS,
        ge=1,
    )

    max_sitemap_size_bytes: int = Field(
        default=defaults.DEFAULT_MAX_SITEMAP_SIZE_BYTES,
        ge=1,
    )

    allowed_domains: tuple[str, ...] = ()

    include_subdomains: bool = defaults.DEFAULT_INCLUDE_SUBDOMAINS

    follow_external_links: bool = defaults.DEFAULT_FOLLOW_EXTERNAL_LINKS

    include_patterns: tuple[str, ...] = ()

    exclude_patterns: tuple[str, ...] = ()

    crawl_query_parameters: bool = defaults.DEFAULT_CRAWL_QUERY_PARAMETERS

    query_parameter_allowlist: tuple[str, ...] = ()

    query_parameter_denylist: tuple[str, ...] = ()

    crawl_fragments: bool = defaults.DEFAULT_CRAWL_FRAGMENTS

    normalize_trailing_slashes: bool = (
        defaults.DEFAULT_NORMALIZE_TRAILING_SLASHES
    )

    excluded_extensions: tuple[str, ...] = (
        defaults.DEFAULT_EXCLUDED_EXTENSIONS
    )

    # --------------------------------------------------------
    # HTTP request settings
    # --------------------------------------------------------

    http_timeout_seconds: float = Field(
        default=defaults.DEFAULT_HTTP_TIMEOUT_SECONDS,
        gt=0,
    )

    connect_timeout_seconds: float = Field(
        default=defaults.DEFAULT_CONNECT_TIMEOUT_SECONDS,
        gt=0,
    )

    read_timeout_seconds: float = Field(
        default=defaults.DEFAULT_READ_TIMEOUT_SECONDS,
        gt=0,
    )

    write_timeout_seconds: float = Field(
        default=defaults.DEFAULT_WRITE_TIMEOUT_SECONDS,
        gt=0,
    )

    pool_timeout_seconds: float = Field(
        default=defaults.DEFAULT_POOL_TIMEOUT_SECONDS,
        gt=0,
    )

    max_redirects: int = Field(
        default=defaults.DEFAULT_MAX_REDIRECTS,
        ge=0,
    )

    max_response_bytes: int = Field(
        default=defaults.DEFAULT_MAX_RESPONSE_BYTES,
        ge=1,
    )

    max_concurrent_requests: int = Field(
        default=defaults.DEFAULT_MAX_CONCURRENT_REQUESTS,
        ge=1,
    )

    max_concurrent_requests_per_host: int = Field(
        default=defaults.DEFAULT_MAX_CONCURRENT_REQUESTS_PER_HOST,
        ge=1,
    )

    per_host_delay_seconds: float = Field(
        default=defaults.DEFAULT_PER_HOST_DELAY_SECONDS,
        ge=0,
    )

    max_retries: int = Field(
        default=defaults.DEFAULT_MAX_RETRIES,
        ge=0,
    )

    retry_backoff_seconds: float = Field(
        default=defaults.DEFAULT_RETRY_BACKOFF_SECONDS,
        ge=0,
    )

    retry_max_backoff_seconds: float = Field(
        default=defaults.DEFAULT_RETRY_MAX_BACKOFF_SECONDS,
        ge=0,
    )

    follow_redirects: bool = defaults.DEFAULT_FOLLOW_REDIRECTS

    verify_tls: bool = defaults.DEFAULT_VERIFY_TLS

    # --------------------------------------------------------
    # Robots.txt
    # --------------------------------------------------------

    robots_policy: Literal[
        "respect",
        "ignore",
    ] = defaults.DEFAULT_ROBOTS_POLICY

    robots_timeout_seconds: float = Field(
        default=defaults.DEFAULT_ROBOTS_TIMEOUT_SECONDS,
        gt=0,
    )

    robots_cache_seconds: int = Field(
        default=defaults.DEFAULT_ROBOTS_CACHE_SECONDS,
        ge=0,
    )

    # --------------------------------------------------------
    # Browser rendering
    # --------------------------------------------------------

    render_mode: Literal[
        "off",
        "javascript",
    ] = defaults.DEFAULT_RENDER_MODE

    browser: Literal[
        "chromium",
        "firefox",
        "webkit",
    ] = defaults.DEFAULT_BROWSER

    headless: bool = defaults.DEFAULT_HEADLESS

    browser_concurrency: int = Field(
        default=defaults.DEFAULT_BROWSER_CONCURRENCY,
        ge=1,
    )

    browser_timeout_seconds: float = Field(
        default=defaults.DEFAULT_BROWSER_TIMEOUT_SECONDS,
        gt=0,
    )

    navigation_wait_until: Literal[
        "commit",
        "domcontentloaded",
        "load",
        "networkidle",
    ] = defaults.DEFAULT_NAVIGATION_WAIT_UNTIL

    viewport_width: int = Field(
        default=defaults.DEFAULT_VIEWPORT_WIDTH,
        ge=1,
    )

    viewport_height: int = Field(
        default=defaults.DEFAULT_VIEWPORT_HEIGHT,
        ge=1,
    )

    device_scale_factor: float = Field(
        default=defaults.DEFAULT_DEVICE_SCALE_FACTOR,
        gt=0,
    )

    capture_console_errors: bool = (
        defaults.DEFAULT_CAPTURE_CONSOLE_ERRORS
    )

    capture_failed_requests: bool = (
        defaults.DEFAULT_CAPTURE_FAILED_REQUESTS
    )

    capture_browser_resources: bool = (
        defaults.DEFAULT_CAPTURE_BROWSER_RESOURCES
    )

    # --------------------------------------------------------
    # Resource collection
    # --------------------------------------------------------

    collect_resources: bool = defaults.DEFAULT_COLLECT_RESOURCES

    collect_images: bool = defaults.DEFAULT_COLLECT_IMAGES

    collect_stylesheets: bool = defaults.DEFAULT_COLLECT_STYLESHEETS

    collect_javascript: bool = defaults.DEFAULT_COLLECT_JAVASCRIPT

    collect_fonts: bool = defaults.DEFAULT_COLLECT_FONTS

    collect_media: bool = defaults.DEFAULT_COLLECT_MEDIA

    download_binary_resources: bool = (
        defaults.DEFAULT_DOWNLOAD_BINARY_RESOURCES
    )

    max_resource_size_bytes: int = Field(
        default=defaults.DEFAULT_MAX_RESOURCE_SIZE_BYTES,
        ge=1,
    )

    check_resource_status: bool = (
        defaults.DEFAULT_CHECK_RESOURCE_STATUS
    )

    # --------------------------------------------------------
    # Extraction settings
    # --------------------------------------------------------

    extract_source_html: bool = defaults.DEFAULT_EXTRACT_SOURCE_HTML

    extract_rendered_dom: bool = defaults.DEFAULT_EXTRACT_RENDERED_DOM

    extract_metadata: bool = defaults.DEFAULT_EXTRACT_METADATA

    extract_headings: bool = defaults.DEFAULT_EXTRACT_HEADINGS

    extract_content: bool = defaults.DEFAULT_EXTRACT_CONTENT

    extract_links: bool = defaults.DEFAULT_EXTRACT_LINKS

    extract_images: bool = defaults.DEFAULT_EXTRACT_IMAGES

    extract_structured_data: bool = (
        defaults.DEFAULT_EXTRACT_STRUCTURED_DATA
    )

    extract_hreflang: bool = defaults.DEFAULT_EXTRACT_HREFLANG

    extract_forms: bool = defaults.DEFAULT_EXTRACT_FORMS

    extract_social_metadata: bool = (
        defaults.DEFAULT_EXTRACT_SOCIAL_METADATA
    )

    extract_custom_fields: bool = (
        defaults.DEFAULT_EXTRACT_CUSTOM_FIELDS
    )

    # --------------------------------------------------------
    # SEO analysis
    # --------------------------------------------------------

    analyze_indexability: bool = defaults.DEFAULT_ANALYZE_INDEXABILITY

    analyze_canonicals: bool = defaults.DEFAULT_ANALYZE_CANONICALS

    analyze_duplicates: bool = defaults.DEFAULT_ANALYZE_DUPLICATES

    analyze_internal_links: bool = (
        defaults.DEFAULT_ANALYZE_INTERNAL_LINKS
    )

    analyze_content: bool = defaults.DEFAULT_ANALYZE_CONTENT

    analyze_performance: bool = defaults.DEFAULT_ANALYZE_PERFORMANCE

    analyze_accessibility: bool = (
        defaults.DEFAULT_ANALYZE_ACCESSIBILITY
    )

    analyze_security: bool = defaults.DEFAULT_ANALYZE_SECURITY

    # --------------------------------------------------------
    # Performance and accessibility
    # --------------------------------------------------------

    run_accessibility_audit: bool = (
        defaults.DEFAULT_RUN_ACCESSIBILITY_AUDIT
    )

    run_tls_analysis: bool = defaults.DEFAULT_RUN_TLS_ANALYSIS

    performance_measurement_mode: Literal[
        "lab",
    ] = defaults.DEFAULT_PERFORMANCE_MEASUREMENT_MODE

    performance_mobile_profile: bool = (
        defaults.DEFAULT_PERFORMANCE_MOBILE_PROFILE
    )

    # --------------------------------------------------------
    # Output paths
    # --------------------------------------------------------

    output_dir: Path = defaults.OUTPUT_DIR

    log_dir: Path = defaults.LOG_DIR

    excel_output_dir: Path = defaults.DEFAULT_EXCEL_OUTPUT_DIR

    html_output_dir: Path = defaults.DEFAULT_HTML_OUTPUT_DIR

    artifact_dir: Path = defaults.DEFAULT_ARTIFACT_DIR

    # --------------------------------------------------------
    # Excel reporting
    # --------------------------------------------------------

    excel_enabled: bool = defaults.DEFAULT_EXCEL_ENABLED

    excel_max_rows_per_sheet: int = Field(
        default=defaults.DEFAULT_EXCEL_MAX_ROWS_PER_SHEET,
        ge=2,
        le=1_048_576,
    )

    excel_max_cell_characters: int = Field(
        default=defaults.DEFAULT_EXCEL_MAX_CELL_CHARACTERS,
        ge=1,
        le=32_767,
    )

    excel_freeze_headers: bool = defaults.DEFAULT_EXCEL_FREEZE_HEADERS

    excel_enable_filters: bool = defaults.DEFAULT_EXCEL_ENABLE_FILTERS

    excel_enable_hyperlinks: bool = (
        defaults.DEFAULT_EXCEL_ENABLE_HYPERLINKS
    )

    excel_enable_conditional_formatting: bool = (
        defaults.DEFAULT_EXCEL_ENABLE_CONDITIONAL_FORMATTING
    )

    # --------------------------------------------------------
    # HTML dashboard
    # --------------------------------------------------------

    html_report_enabled: bool = defaults.DEFAULT_HTML_REPORT_ENABLED

    html_report_open_after_generation: bool = (
        defaults.DEFAULT_HTML_REPORT_OPEN_AFTER_GENERATION
    )

    html_data_page_size: int = Field(
        default=defaults.DEFAULT_HTML_DATA_PAGE_SIZE,
        ge=1,
    )

    # --------------------------------------------------------
    # Diagnostics and logging
    # --------------------------------------------------------

    save_diagnostics: bool = defaults.DEFAULT_SAVE_DIAGNOSTICS

    verbose_errors: bool = defaults.DEFAULT_VERBOSE_ERRORS

    log_to_file: bool = defaults.DEFAULT_LOG_TO_FILE

    log_to_console: bool = defaults.DEFAULT_LOG_TO_CONSOLE

    log_file_name: str = defaults.DEFAULT_LOG_FILE_NAME

    log_encoding: str = defaults.DEFAULT_LOG_ENCODING

    graceful_shutdown: bool = defaults.DEFAULT_GRACEFUL_SHUTDOWN

    # --------------------------------------------------------
    # Checkpoints and recovery
    # --------------------------------------------------------

    enable_checkpoints: bool = defaults.DEFAULT_ENABLE_CHECKPOINTS

    checkpoint_interval: int = Field(
        default=defaults.DEFAULT_CHECKPOINT_INTERVAL,
        ge=1,
    )

    preserve_partial_results: bool = (
        defaults.DEFAULT_PRESERVE_PARTIAL_RESULTS
    )

    # ========================================================
    # FIELD VALIDATION
    # ========================================================

    @field_validator("user_agent", "log_file_name", "log_encoding")
    @classmethod
    def validate_required_text(cls, value: str) -> str:
        """Reject empty values for required text settings."""
        if not value:
            raise ValueError("This setting cannot be empty.")
        return value

    @field_validator("excluded_extensions")
    @classmethod
    def normalize_extensions(
        cls,
        value: tuple[str, ...],
    ) -> tuple[str, ...]:
        """Normalize file extensions."""
        normalized = []

        for extension in value:
            extension = extension.strip().lower()

            if not extension:
                continue

            if not extension.startswith("."):
                extension = f".{extension}"

            normalized.append(extension)

        return tuple(dict.fromkeys(normalized))

    @field_validator("allowed_domains")
    @classmethod
    def normalize_domains(
        cls,
        value: tuple[str, ...],
    ) -> tuple[str, ...]:
        """Normalize configured domain names."""
        normalized = []

        for domain in value:
            domain = domain.strip().lower().rstrip(".")

            if not domain:
                continue

            if "://" in domain or "/" in domain:
                raise ValueError(
                    "Allowed domains must be hostnames, not full URLs."
                )

            normalized.append(domain)

        return tuple(dict.fromkeys(normalized))

    @field_validator(
        "include_patterns",
        "exclude_patterns",
        "query_parameter_allowlist",
        "query_parameter_denylist",
    )
    @classmethod
    def clean_string_tuples(
        cls,
        value: tuple[str, ...],
    ) -> tuple[str, ...]:
        """Remove empty entries and surrounding whitespace."""
        return tuple(
            dict.fromkeys(
                item.strip()
                for item in value
                if item.strip()
            )
        )

    @field_validator(
        "output_dir",
        "log_dir",
        "excel_output_dir",
        "html_output_dir",
        "artifact_dir",
    )
    @classmethod
    def normalize_paths(cls, value: Path) -> Path:
        """Expand user home references in filesystem paths."""
        return value.expanduser()

    # ========================================================
    # CROSS-FIELD VALIDATION
    # ========================================================

    @model_validator(mode="after")
    def validate_related_settings(self) -> "Settings":
        """Validate relationships between settings."""

        if self.retry_max_backoff_seconds < self.retry_backoff_seconds:
            raise ValueError(
                "retry_max_backoff_seconds cannot be smaller than "
                "retry_backoff_seconds."
            )

        if self.max_concurrent_requests_per_host > (
            self.max_concurrent_requests
        ):
            raise ValueError(
                "max_concurrent_requests_per_host cannot exceed "
                "max_concurrent_requests."
            )

        if self.render_mode == "javascript" and (
            self.browser_concurrency < 1
        ):
            raise ValueError(
                "Browser concurrency must be at least 1."
            )

        if not self.log_to_file and not self.log_to_console:
            raise ValueError(
                "At least one logging destination must be enabled."
            )

        return self

    # ========================================================
    # SETTINGS OVERRIDES
    # ========================================================

    def with_overrides(
        self,
        overrides: Mapping[str, Any],
    ) -> "Settings":
        """
        Return a new validated Settings instance with overrides.

        The original Settings object remains unchanged.
        """

        if not overrides:
            return self

        updated = self.model_dump()
        updated.update(dict(overrides))

        try:
            return Settings.model_validate(updated)
        except ValidationError as exc:
            raise _format_validation_error(exc) from exc


# ============================================================
# ENVIRONMENT VARIABLE LOADING
# ============================================================


def _environment_variable_name(field_name: str) -> str:
    """Convert a Settings field name into its environment variable."""

    alias = ENV_ALIASES.get(
        field_name,
        field_name.upper(),
    )

    return f"{ENV_PREFIX}{alias}"


def _parse_csv_environment_value(value: str) -> tuple[str, ...]:
    """Convert a comma-separated environment value into a tuple."""

    if not value.strip():
        return ()

    return tuple(
        item.strip()
        for item in value.split(",")
        if item.strip()
    )


def _read_environment_values() -> dict[str, Any]:
    """Read recognized SEO Auditor environment variables."""

    values: dict[str, Any] = {}

    for field_name in Settings.model_fields:
        env_name = _environment_variable_name(field_name)

        if env_name not in os.environ:
            continue

        raw_value = os.environ[env_name]

        if field_name in CSV_FIELDS:
            values[field_name] = _parse_csv_environment_value(
                raw_value
            )
        else:
            values[field_name] = raw_value

    return values


# ============================================================
# VALIDATION ERROR FORMATTING
# ============================================================


def _format_validation_error(
    exc: ValidationError,
) -> SettingsError:
    """Convert Pydantic errors into readable application errors."""

    messages = []

    for error in exc.errors(include_url=False):
        location = ".".join(
            str(part)
            for part in error["loc"]
        )

        messages.append(
            f"- {location}: {error['msg']}"
        )

    details = "\n".join(messages)

    return SettingsError(
        "SEO Auditor configuration is invalid:\n"
        f"{details}"
    )


# ============================================================
# PUBLIC SETTINGS LOADER
# ============================================================


def load_settings(
    cli_overrides: Mapping[str, Any] | None = None,
    env_file: str | Path | None = None,
) -> Settings:
    """
    Load and validate the effective application settings.

    Precedence:
        CLI overrides > environment variables > defaults.

    Args:
        cli_overrides:
            Optional mapping of Settings field names to new values.

        env_file:
            Optional path to a .env file.
            Defaults to the project's root .env file.

    Returns:
        A fully validated Settings instance.

    Raises:
        SettingsError:
            If configuration values are invalid.
        FileNotFoundError:
            If an explicitly supplied environment file does not exist.
    """

    selected_env_file = (
        Path(env_file).expanduser()
        if env_file is not None
        else DEFAULT_ENV_FILE
    )

    if env_file is not None and not selected_env_file.is_file():
        raise FileNotFoundError(
            f"Environment file does not exist: {selected_env_file}"
        )

    if selected_env_file.is_file():
        load_dotenv(
            dotenv_path=selected_env_file,
            override=False,
            encoding="utf-8",
        )

    environment_values = _read_environment_values()

    override_values = dict(cli_overrides or {})

    effective_values = {
        **environment_values,
        **override_values,
    }

    try:
        return Settings.model_validate(effective_values)

    except ValidationError as exc:
        raise _format_validation_error(exc) from exc


# ============================================================
# PUBLIC CONVENIENCE FUNCTION
# ============================================================


def get_settings(
    cli_overrides: Mapping[str, Any] | None = None,
) -> Settings:
    """
    Load settings using the project's default .env location.

    This convenience function is intended for application modules.
    """

    return load_settings(
        cli_overrides=cli_overrides,
    )
