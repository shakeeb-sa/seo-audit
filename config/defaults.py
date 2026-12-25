"""Default values for the SEO Auditor."""

# Implementation will be added according to the project master plan.

"""
SEO Auditor - Default Configuration

Central source of default application settings.

Responsibilities:
- Crawl scope and URL discovery defaults.
- HTTP request and timeout settings.
- Concurrency and rate limiting.
- Browser rendering configuration.
- Resource collection settings.
- Robots.txt policy.
- Output and logging configuration.

These are application defaults, not user-specific overrides.
Configuration loading and validation are handled by config/settings.py.
"""

from pathlib import Path
from typing import Final


# ============================================================
# APPLICATION
# ============================================================

APP_NAME: Final[str] = "SEO Auditor"
APP_VERSION: Final[str] = "0.1.0"

DEFAULT_ENVIRONMENT: Final[str] = "development"

DEFAULT_LOG_LEVEL: Final[str] = "INFO"

DEFAULT_USER_AGENT: Final[str] = (
    "SEO-Auditor/0.1 (+https://example.com/bot)"
)


# ============================================================
# PROJECT PATHS
# ============================================================

BASE_DIR: Final[Path] = Path(__file__).resolve().parent.parent

CONFIG_DIR: Final[Path] = BASE_DIR / "config"

OUTPUT_DIR: Final[Path] = BASE_DIR / "output"

LOG_DIR: Final[Path] = BASE_DIR / "logs"

DEFAULT_EXCEL_OUTPUT_DIR: Final[Path] = OUTPUT_DIR / "excel"

DEFAULT_HTML_OUTPUT_DIR: Final[Path] = OUTPUT_DIR / "html"

DEFAULT_ARTIFACT_DIR: Final[Path] = OUTPUT_DIR / "artifacts"


# ============================================================
# CRAWL SCOPE AND URL DISCOVERY
# ============================================================

DEFAULT_MAX_URLS: Final[int] = 10_000

DEFAULT_MAX_DEPTH: Final[int] = 10

DEFAULT_MAX_SITEMAP_URLS: Final[int] = 100_000

DEFAULT_MAX_SITEMAP_SIZE_BYTES: Final[int] = 52_428_800

DEFAULT_INCLUDE_SUBDOMAINS: Final[bool] = False

DEFAULT_FOLLOW_EXTERNAL_LINKS: Final[bool] = False

DEFAULT_CRAWL_QUERY_PARAMETERS: Final[bool] = True

DEFAULT_CRAWL_FRAGMENTS: Final[bool] = False

DEFAULT_NORMALIZE_TRAILING_SLASHES: Final[bool] = False

DEFAULT_EXCLUDED_EXTENSIONS: Final[tuple[str, ...]] = (
    ".pdf",
    ".zip",
    ".rar",
    ".7z",
    ".exe",
    ".dmg",
    ".iso",
    ".mp4",
    ".mp3",
    ".avi",
    ".mov",
)


# ============================================================
# HTTP REQUEST SETTINGS
# ============================================================

DEFAULT_HTTP_TIMEOUT_SECONDS: Final[float] = 30.0

DEFAULT_CONNECT_TIMEOUT_SECONDS: Final[float] = 10.0

DEFAULT_READ_TIMEOUT_SECONDS: Final[float] = 30.0

DEFAULT_WRITE_TIMEOUT_SECONDS: Final[float] = 30.0

DEFAULT_POOL_TIMEOUT_SECONDS: Final[float] = 10.0

DEFAULT_MAX_REDIRECTS: Final[int] = 10

DEFAULT_MAX_RESPONSE_BYTES: Final[int] = 52_428_800

# Conservative crawling defaults.
DEFAULT_MAX_CONCURRENT_REQUESTS: Final[int] = 4

DEFAULT_MAX_CONCURRENT_REQUESTS_PER_HOST: Final[int] = 1

DEFAULT_PER_HOST_DELAY_SECONDS: Final[float] = 3.0

# Conservative retry settings for temporary network errors.
DEFAULT_MAX_RETRIES: Final[int] = 2

DEFAULT_RETRY_BACKOFF_SECONDS: Final[float] = 3.0

DEFAULT_RETRY_MAX_BACKOFF_SECONDS: Final[float] = 60.0

DEFAULT_FOLLOW_REDIRECTS: Final[bool] = True

DEFAULT_VERIFY_TLS: Final[bool] = True


# ============================================================
# ROBOTS.TXT POLICY
# ============================================================

DEFAULT_RESPECT_ROBOTS_TXT: Final[bool] = True

DEFAULT_ROBOTS_POLICY: Final[str] = "respect"

DEFAULT_ROBOTS_TIMEOUT_SECONDS: Final[float] = 15.0

DEFAULT_ROBOTS_CACHE_SECONDS: Final[int] = 3600


# ============================================================
# BROWSER RENDERING
# ============================================================

DEFAULT_RENDER_MODE: Final[str] = "off"

DEFAULT_BROWSER: Final[str] = "chromium"

DEFAULT_HEADLESS: Final[bool] = True

DEFAULT_BROWSER_CONCURRENCY: Final[int] = 2

DEFAULT_BROWSER_TIMEOUT_SECONDS: Final[float] = 45.0

DEFAULT_NAVIGATION_WAIT_UNTIL: Final[str] = "domcontentloaded"

DEFAULT_VIEWPORT_WIDTH: Final[int] = 1366

DEFAULT_VIEWPORT_HEIGHT: Final[int] = 768

DEFAULT_DEVICE_SCALE_FACTOR: Final[float] = 1.0

DEFAULT_CAPTURE_CONSOLE_ERRORS: Final[bool] = True

DEFAULT_CAPTURE_FAILED_REQUESTS: Final[bool] = True

DEFAULT_CAPTURE_BROWSER_RESOURCES: Final[bool] = True


# ============================================================
# RESOURCE COLLECTION
# ============================================================

DEFAULT_COLLECT_RESOURCES: Final[bool] = True

DEFAULT_COLLECT_IMAGES: Final[bool] = True

DEFAULT_COLLECT_STYLESHEETS: Final[bool] = True

DEFAULT_COLLECT_JAVASCRIPT: Final[bool] = True

DEFAULT_COLLECT_FONTS: Final[bool] = True

DEFAULT_COLLECT_MEDIA: Final[bool] = True

DEFAULT_DOWNLOAD_BINARY_RESOURCES: Final[bool] = False

DEFAULT_MAX_RESOURCE_SIZE_BYTES: Final[int] = 52_428_800

DEFAULT_CHECK_RESOURCE_STATUS: Final[bool] = True


# ============================================================
# EXTRACTION SETTINGS
# ============================================================

DEFAULT_EXTRACT_SOURCE_HTML: Final[bool] = True

DEFAULT_EXTRACT_RENDERED_DOM: Final[bool] = True

DEFAULT_EXTRACT_METADATA: Final[bool] = True

DEFAULT_EXTRACT_HEADINGS: Final[bool] = True

DEFAULT_EXTRACT_CONTENT: Final[bool] = True

DEFAULT_EXTRACT_LINKS: Final[bool] = True

DEFAULT_EXTRACT_IMAGES: Final[bool] = True

DEFAULT_EXTRACT_STRUCTURED_DATA: Final[bool] = True

DEFAULT_EXTRACT_HREFLANG: Final[bool] = True

DEFAULT_EXTRACT_FORMS: Final[bool] = True

DEFAULT_EXTRACT_SOCIAL_METADATA: Final[bool] = True

DEFAULT_EXTRACT_CUSTOM_FIELDS: Final[bool] = True


# ============================================================
# SEO ANALYSIS
# ============================================================

DEFAULT_ANALYZE_INDEXABILITY: Final[bool] = True

DEFAULT_ANALYZE_CANONICALS: Final[bool] = True

DEFAULT_ANALYZE_DUPLICATES: Final[bool] = True

DEFAULT_ANALYZE_INTERNAL_LINKS: Final[bool] = True

DEFAULT_ANALYZE_CONTENT: Final[bool] = True

DEFAULT_ANALYZE_PERFORMANCE: Final[bool] = True

DEFAULT_ANALYZE_ACCESSIBILITY: Final[bool] = True

DEFAULT_ANALYZE_SECURITY: Final[bool] = True


# ============================================================
# PERFORMANCE AND ACCESSIBILITY
# ============================================================

DEFAULT_RUN_ACCESSIBILITY_AUDIT: Final[bool] = True

DEFAULT_RUN_TLS_ANALYSIS: Final[bool] = True

DEFAULT_PERFORMANCE_MEASUREMENT_MODE: Final[str] = "lab"

DEFAULT_PERFORMANCE_MOBILE_PROFILE: Final[bool] = False


# ============================================================
# EXCEL REPORTING
# ============================================================

DEFAULT_EXCEL_ENABLED: Final[bool] = True

DEFAULT_EXCEL_MAX_ROWS_PER_SHEET: Final[int] = 1_048_576

DEFAULT_EXCEL_MAX_CELL_CHARACTERS: Final[int] = 32_767

DEFAULT_EXCEL_FREEZE_HEADERS: Final[bool] = True

DEFAULT_EXCEL_ENABLE_FILTERS: Final[bool] = True

DEFAULT_EXCEL_ENABLE_HYPERLINKS: Final[bool] = True

DEFAULT_EXCEL_ENABLE_CONDITIONAL_FORMATTING: Final[bool] = True


# ============================================================
# HTML DASHBOARD
# ============================================================

DEFAULT_HTML_REPORT_ENABLED: Final[bool] = True

DEFAULT_HTML_REPORT_OPEN_AFTER_GENERATION: Final[bool] = False

DEFAULT_HTML_DATA_PAGE_SIZE: Final[int] = 1_000


# ============================================================
# DIAGNOSTICS AND LOGGING
# ============================================================

DEFAULT_SAVE_DIAGNOSTICS: Final[bool] = True

DEFAULT_VERBOSE_ERRORS: Final[bool] = False

DEFAULT_LOG_TO_FILE: Final[bool] = True

DEFAULT_LOG_TO_CONSOLE: Final[bool] = True

DEFAULT_LOG_FILE_NAME: Final[str] = "seo_auditor.log"

DEFAULT_LOG_ENCODING: Final[str] = "utf-8"

DEFAULT_GRACEFUL_SHUTDOWN: Final[bool] = True


# ============================================================
# CHECKPOINT AND RECOVERY
# ============================================================

DEFAULT_ENABLE_CHECKPOINTS: Final[bool] = True

DEFAULT_CHECKPOINT_INTERVAL: Final[int] = 100

DEFAULT_PRESERVE_PARTIAL_RESULTS: Final[bool] = True


# ============================================================
# GENERAL VALIDATION
# ============================================================

VALID_LOG_LEVELS: Final[tuple[str, ...]] = (
    "DEBUG",
    "INFO",
    "WARNING",
    "ERROR",
    "CRITICAL",
)

VALID_RENDER_MODES: Final[tuple[str, ...]] = (
    "off",
    "javascript",
)

VALID_ROBOTS_POLICIES: Final[tuple[str, ...]] = (
    "respect",
    "ignore",
)

VALID_BROWSERS: Final[tuple[str, ...]] = (
    "chromium",
    "firefox",
    "webkit",
)
