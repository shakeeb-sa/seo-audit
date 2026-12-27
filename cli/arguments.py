
"""
Command-line argument definitions for SEO Auditor.

F053 - cli/arguments.py

Responsibilities:
- Define the main CLI parser.
- Define crawl and report subcommands.
- Expose crawl, rendering and output options.
- Validate common command-line inputs.
- Preserve the simple default execution path:
      python audit.py

This module only parses arguments.
It does not execute crawling, analysis or reporting.
"""

from __future__ import annotations

import argparse
import re
import sys

from pathlib import Path
from typing import Sequence
from urllib.parse import urlparse


# ============================================================
# VERSION AND DEFAULTS
# ============================================================

APP_NAME = "SEO Auditor"

APP_VERSION = "1.0.0"

DEFAULT_MAX_URLS = 10000
DEFAULT_MAX_DEPTH = 0
DEFAULT_CONCURRENCY = 8
DEFAULT_RENDER_CONCURRENCY = 2
DEFAULT_TIMEOUT = 30
DEFAULT_PAGE_TIMEOUT = 60
DEFAULT_RATE_LIMIT = 1.0

DEFAULT_USER_AGENT = (
    "SEOAuditor/1.0 "
    "(Pages SEO Audit; responsible crawler)"
)

DEFAULT_OUTPUT_DIR = Path("output")
DEFAULT_LOG_DIR = Path("logs")

DEFAULT_RENDER_MODE = "off"
DEFAULT_ROBOTS_POLICY = "respect"
DEFAULT_LOG_LEVEL = "INFO"


# ============================================================
# CUSTOM ARGUMENT TYPES
# ============================================================


def positive_int(value: str) -> int:
    """Accept integers greater than zero."""

    try:
        number = int(value)

    except ValueError as exc:

        raise argparse.ArgumentTypeError(
            "Value must be an integer."
        ) from exc

    if number <= 0:

        raise argparse.ArgumentTypeError(
            "Value must be greater than zero."
        )

    return number


def non_negative_int(value: str) -> int:
    """Accept zero or positive integers."""

    try:
        number = int(value)

    except ValueError as exc:

        raise argparse.ArgumentTypeError(
            "Value must be an integer."
        ) from exc

    if number < 0:

        raise argparse.ArgumentTypeError(
            "Value cannot be negative."
        )

    return number


def positive_float(value: str) -> float:
    """Accept finite positive floating-point values."""

    try:
        number = float(value)

    except ValueError as exc:

        raise argparse.ArgumentTypeError(
            "Value must be a number."
        ) from exc

    if number <= 0 or number == float("inf") or number != number:

        raise argparse.ArgumentTypeError(
            "Value must be a finite number greater than zero."
        )

    return number


def validate_url(value: str) -> str:
    """
    Validate an HTTP or HTTPS URL.

    Returns the original URL without silently changing it.
    URL normalization belongs to crawler/url_manager.py.
    """

    value = value.strip()

    if not value:

        raise argparse.ArgumentTypeError(
            "URL cannot be empty."
        )

    try:

        parsed = urlparse(value)

        if parsed.scheme.lower() not in ("http", "https"):

            raise argparse.ArgumentTypeError(
                "URL must use HTTP or HTTPS."
            )

        if not parsed.hostname:

            raise argparse.ArgumentTypeError(
                "URL must contain a valid hostname."
            )

        if any(character.isspace() for character in value):

            raise argparse.ArgumentTypeError(
                "URL cannot contain whitespace."
            )

        # Validate the port if one is provided.
        try:
            parsed.port

        except ValueError as exc:

            raise argparse.ArgumentTypeError(
                f"Invalid URL port: {exc}"
            ) from exc

    except argparse.ArgumentTypeError:
        raise

    except (ValueError, TypeError) as exc:

        raise argparse.ArgumentTypeError(
            f"Invalid URL: {exc}"
        ) from exc

    return value


def validate_output_path(value: str) -> Path:
    """Validate an output directory path."""

    if not value.strip():

        raise argparse.ArgumentTypeError(
            "Output directory cannot be empty."
        )

    return Path(value).expanduser()


def validate_pattern(value: str) -> str:
    """Validate a non-empty URL include/exclude pattern."""

    value = value.strip()

    if not value:

        raise argparse.ArgumentTypeError(
            "Pattern cannot be empty."
        )

    return value


def validate_user_agent(value: str) -> str:
    """Validate a non-empty HTTP user-agent."""

    value = value.strip()

    if not value:

        raise argparse.ArgumentTypeError(
            "User-agent cannot be empty."
        )

    if "\r" in value or "\n" in value:

        raise argparse.ArgumentTypeError(
            "User-agent cannot contain line breaks."
        )

    return value


# ============================================================
# ARGUMENT PARSER
# ============================================================


class SEOArgumentParser(argparse.ArgumentParser):
    """Argument parser with consistent error formatting."""

    def error(self, message: str) -> None:

        self.print_usage(sys.stderr)

        self.exit(
            2,
            f"{self.prog}: error: {message}\n",
        )


# ============================================================
# MAIN PARSER
# ============================================================


def create_parser() -> argparse.ArgumentParser:
    """
    Create the complete SEO Auditor argument parser.

    The parser supports:
    - Default execution.
    - crawl subcommand.
    - report subcommand.
    - Global help and version information.
    """

    parser = SEOArgumentParser(
        prog="seo-auditor",
        description=(
            "A modular website SEO and technical auditing tool."
        ),
        epilog=(
            "Examples:\n"
            "  python audit.py\n"
            "  python audit.py crawl https://example.com\n"
            "  python audit.py crawl https://example.com --max-urls 5000\n"
            "  python audit.py crawl https://example.com --render javascript\n"
            "  python audit.py report --input output/\n"
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )

    parser.add_argument(
        "--version",
        action="version",
        version=f"{APP_NAME} {APP_VERSION}",
    )

    parser.add_argument(
        "--verbose",
        action="store_true",
        help="Enable verbose console output.",
    )

    parser.add_argument(
        "--quiet",
        action="store_true",
        help="Display only warnings and errors.",
    )

    subparsers = parser.add_subparsers(
        dest="command",
        title="commands",
        description="Available application commands.",
    )

    # --------------------------------------------------------
    # CRAWL COMMAND
    # --------------------------------------------------------

    crawl_parser = subparsers.add_parser(
        "crawl",
        help="Crawl a website and perform its SEO audit.",
        description=(
            "Discover, crawl, extract and analyze website pages."
        ),
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )

    crawl_parser.add_argument(
        "url",
        type=validate_url,
        help="Website seed URL, including HTTP or HTTPS.",
    )

    _add_crawl_options(
        crawl_parser
    )

    # --------------------------------------------------------
    # REPORT COMMAND
    # --------------------------------------------------------

    report_parser = subparsers.add_parser(
        "report",
        help="Generate reports from previously collected data.",
        description=(
            "Generate Excel and HTML reports from existing "
            "audit datasets without starting a new crawl."
        ),
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )

    _add_report_options(
        report_parser
    )

    return parser


# ============================================================
# CRAWL OPTIONS
# ============================================================


def _add_crawl_options(
    parser: argparse.ArgumentParser,
) -> None:
    """Register all crawl-related arguments."""

    # --------------------------------------------------------
    # CRAWL SCOPE
    # --------------------------------------------------------

    scope_group = parser.add_argument_group(
        "crawl scope",
        "Control which pages are discovered and crawled.",
    )

    scope_group.add_argument(
        "--max-urls",
        type=non_negative_int,
        default=DEFAULT_MAX_URLS,
        metavar="N",
        help=(
            "Maximum number of pages to crawl. "
            "Use 0 for no configured URL-count limit."
        ),
    )

    scope_group.add_argument(
        "--max-depth",
        type=non_negative_int,
        default=DEFAULT_MAX_DEPTH,
        metavar="N",
        help=(
            "Maximum link depth from the seed URL. "
            "Use 0 for unlimited depth."
        ),
    )

    scope_group.add_argument(
        "--include",
        action="append",
        type=validate_pattern,
        default=None,
        metavar="PATTERN",
        help=(
            "Include URLs matching a pattern. "
            "Can be specified multiple times."
        ),
    )

    scope_group.add_argument(
        "--exclude",
        action="append",
        type=validate_pattern,
        default=None,
        metavar="PATTERN",
        help=(
            "Exclude URLs matching a pattern. "
            "Can be specified multiple times."
        ),
    )

    scope_group.add_argument(
        "--include-subdomains",
        action="store_true",
        help=(
            "Allow crawling eligible subdomains of the seed host."
        ),
    )

    scope_group.add_argument(
        "--follow-query-parameters",
        action="store_true",
        help=(
            "Allow eligible URLs containing query parameters."
        ),
    )

    # --------------------------------------------------------
    # HTTP SETTINGS
    # --------------------------------------------------------

    http_group = parser.add_argument_group(
        "HTTP and network",
        "Configure HTTP fetching and request behavior.",
    )

    http_group.add_argument(
        "--concurrency",
        type=positive_int,
        default=DEFAULT_CONCURRENCY,
        metavar="N",
        help="Maximum concurrent HTTP requests.",
    )

    http_group.add_argument(
        "--timeout",
        type=positive_float,
        default=DEFAULT_TIMEOUT,
        metavar="SECONDS",
        help="HTTP request timeout.",
    )

    http_group.add_argument(
        "--page-timeout",
        type=positive_float,
        default=DEFAULT_PAGE_TIMEOUT,
        metavar="SECONDS",
        help="Maximum page processing timeout.",
    )

    http_group.add_argument(
        "--rate-limit",
        type=positive_float,
        default=DEFAULT_RATE_LIMIT,
        metavar="SECONDS",
        help=(
            "Minimum configured delay between requests "
            "to the same host."
        ),
    )

    http_group.add_argument(
        "--retries",
        type=non_negative_int,
        default=3,
        metavar="N",
        help="Maximum retry attempts for eligible failures.",
    )

    http_group.add_argument(
        "--user-agent",
        type=validate_user_agent,
        default=DEFAULT_USER_AGENT,
        metavar="STRING",
        help="HTTP user-agent string.",
    )

    http_group.add_argument(
        "--follow-redirects",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="Follow HTTP redirects when fetching pages.",
    )

    # --------------------------------------------------------
    # ROBOTS POLICY
    # --------------------------------------------------------

    robots_group = parser.add_argument_group(
        "robots policy",
        "Configure robots.txt behavior.",
    )

    robots_group.add_argument(
        "--robots-policy",
        choices=("respect", "ignore"),
        default=DEFAULT_ROBOTS_POLICY,
        help=(
            "Robots.txt policy. Respect is the default. "
            "Ignoring restrictions must only be used where "
            "lawful and authorized."
        ),
    )

    # --------------------------------------------------------
    # JAVASCRIPT RENDERING
    # --------------------------------------------------------

    rendering_group = parser.add_argument_group(
        "browser rendering",
        "Configure optional JavaScript rendering.",
    )

    rendering_group.add_argument(
        "--render",
        choices=("off", "javascript"),
        default=DEFAULT_RENDER_MODE,
        help=(
            "Rendering mode. Use javascript to enable "
            "Playwright-based rendered DOM extraction."
        ),
    )

    rendering_group.add_argument(
        "--render-concurrency",
        type=positive_int,
        default=DEFAULT_RENDER_CONCURRENCY,
        metavar="N",
        help="Maximum concurrent browser rendering sessions.",
    )

    rendering_group.add_argument(
        "--browser",
        choices=("chromium",),
        default="chromium",
        help="Browser engine used for rendering.",
    )

    rendering_group.add_argument(
        "--render-timeout",
        type=positive_float,
        default=60.0,
        metavar="SECONDS",
        help="Maximum browser navigation/rendering timeout.",
    )

    # --------------------------------------------------------
    # OUTPUT SETTINGS
    # --------------------------------------------------------

    output_group = parser.add_argument_group(
        "output",
        "Configure generated report locations.",
    )

    output_group.add_argument(
        "--output-dir",
        type=validate_output_path,
        default=DEFAULT_OUTPUT_DIR,
        metavar="PATH",
        help="Main output directory.",
    )

    output_group.add_argument(
        "--excel-dir",
        type=validate_output_path,
        default=None,
        metavar="PATH",
        help=(
            "Excel output directory. "
            "Defaults to the main output directory."
        ),
    )

    output_group.add_argument(
        "--html-dir",
        type=validate_output_path,
        default=None,
        metavar="PATH",
        help=(
            "HTML dashboard output directory. "
            "Defaults to the main output directory."
        ),
    )

    output_group.add_argument(
        "--no-excel",
        action="store_true",
        help="Skip Excel report generation.",
    )

    output_group.add_argument(
        "--no-html",
        action="store_true",
        help="Skip HTML dashboard generation.",
    )

    output_group.add_argument(
        "--no-companion-json",
        action="store_true",
        help=(
            "Skip companion JSON dataset export "
            "for the HTML dashboard."
        ),
    )

    # --------------------------------------------------------
    # LOGGING
    # --------------------------------------------------------

    logging_group = parser.add_argument_group(
        "logging",
        "Configure application logging.",
    )

    logging_group.add_argument(
        "--log-level",
        choices=(
            "DEBUG",
            "INFO",
            "WARNING",
            "ERROR",
            "CRITICAL",
        ),
        default=DEFAULT_LOG_LEVEL,
        help="Logging level.",
    )

    logging_group.add_argument(
        "--log-dir",
        type=validate_output_path,
        default=DEFAULT_LOG_DIR,
        metavar="PATH",
        help="Directory for application log files.",
    )

    # --------------------------------------------------------
    # DISCOVERY OPTIONS
    # --------------------------------------------------------

    discovery_group = parser.add_argument_group(
        "discovery",
        "Configure URL discovery.",
    )

    discovery_group.add_argument(
        "--sitemap",
        action="append",
        type=validate_url,
        default=None,
        metavar="URL",
        help=(
            "Additional sitemap URL. "
            "Can be specified multiple times."
        ),
    )

    discovery_group.add_argument(
        "--no-sitemap-discovery",
        action="store_true",
        help="Disable automatic sitemap discovery.",
    )

    discovery_group.add_argument(
        "--no-shopify-discovery",
        action="store_true",
        help=(
            "Disable supported Shopify JSON endpoint discovery."
        ),
    )

    # --------------------------------------------------------
    # OPTIONAL ANALYSIS OPTIONS
    # --------------------------------------------------------

    analysis_group = parser.add_argument_group(
        "analysis",
        "Configure optional analysis behavior.",
    )

    analysis_group.add_argument(
        "--accessibility",
        action="store_true",
        help=(
            "Enable configured accessibility analysis "
            "when its dependencies are available."
        ),
    )

    analysis_group.add_argument(
        "--security-checks",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="Enable security-related page checks.",
    )

    analysis_group.add_argument(
        "--custom-config",
        type=validate_output_path,
        default=None,
        metavar="PATH",
        help=(
            "Optional custom extraction or analysis "
            "configuration file."
        ),
    )

    # --------------------------------------------------------
    # EXECUTION BEHAVIOR
    # --------------------------------------------------------

    execution_group = parser.add_argument_group(
        "execution",
        "Control execution and recovery behavior.",
    )

    execution_group.add_argument(
        "--resume",
        action="store_true",
        help=(
            "Resume from compatible previously saved crawl data "
            "when supported by the orchestration layer."
        ),
    )

    execution_group.add_argument(
        "--overwrite",
        action="store_true",
        help=(
            "Allow replacement of existing output artifacts "
            "when supported by the reporting layer."
        ),
    )

    execution_group.add_argument(
        "--dry-run",
        action="store_true",
        help=(
            "Validate configuration and display the planned "
            "crawl without fetching website pages."
        ),
    )


# ============================================================
# REPORT OPTIONS
# ============================================================


def _add_report_options(
    parser: argparse.ArgumentParser,
) -> None:
    """Register reporting-only arguments."""

    parser.add_argument(
        "--input",
        type=validate_output_path,
        default=DEFAULT_OUTPUT_DIR,
        metavar="PATH",
        help=(
            "Directory containing previously collected "
            "audit datasets."
        ),
    )

    parser.add_argument(
        "--output-dir",
        type=validate_output_path,
        default=DEFAULT_OUTPUT_DIR,
        metavar="PATH",
        help="Directory for generated reports.",
    )

    parser.add_argument(
        "--excel",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="Generate Excel reports.",
    )

    parser.add_argument(
        "--html",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="Generate the HTML dashboard.",
    )

    parser.add_argument(
        "--log-level",
        choices=(
            "DEBUG",
            "INFO",
            "WARNING",
            "ERROR",
            "CRITICAL",
        ),
        default=DEFAULT_LOG_LEVEL,
        help="Logging level.",
    )


# ============================================================
# ARGUMENT NORMALIZATION
# ============================================================


def normalize_arguments(
    args: argparse.Namespace,
) -> argparse.Namespace:
    """
    Normalize parsed arguments into predictable values.

    This function does not load application settings or
    execute any crawl/report operation.
    """

    # --------------------------------------------------------
    # GLOBAL ARGUMENT VALIDATION
    # --------------------------------------------------------

    if args.verbose and args.quiet:

        raise ValueError(
            "--verbose and --quiet cannot be used together."
        )

    # --------------------------------------------------------
    # DEFAULT EXECUTION
    # --------------------------------------------------------

    if args.command is None:

        args.command = "crawl"

        args.url = None

        # The no-subcommand path is intentionally lightweight.
        # F054 will resolve the configured seed URL and settings.
        args.use_configured_seed = True

        return args

    args.use_configured_seed = False

    # --------------------------------------------------------
    # CRAWL NORMALIZATION
    # --------------------------------------------------------

    if args.command == "crawl":

        if args.excel_dir is None:
            args.excel_dir = args.output_dir

        if args.html_dir is None:
            args.html_dir = args.output_dir



        if args.max_depth < 0 or args.max_urls < 0:

            raise ValueError(
                "Crawl limits cannot be negative."
            )

        if args.render == "off":
            args.render_concurrency = DEFAULT_RENDER_CONCURRENCY

        if args.no_excel and args.no_html:

            raise ValueError(
                "Both Excel and HTML reports are disabled. "
                "Enable at least one report format."
            )

    # --------------------------------------------------------
    # REPORT NORMALIZATION
    # --------------------------------------------------------

    elif args.command == "report":

        if not args.excel and not args.html:

            raise ValueError(
                "At least one report format must be enabled."
            )

    return args


# ============================================================
# PUBLIC PARSING FUNCTIONS
# ============================================================


def parse_arguments(
    argv: Sequence[str] | None = None,
) -> argparse.Namespace:
    """
    Parse and normalize command-line arguments.

    Parameters
    ----------
    argv:
        Optional argument list. If omitted, sys.argv is used.

    Returns
    -------
    argparse.Namespace
        Normalized application arguments.
    """

    parser = create_parser()

    args = parser.parse_args(
        argv
    )

    try:

        return normalize_arguments(
            args
        )

    except ValueError as exc:

        parser.error(
            str(exc)
        )

    # argparse.error exits the process.
    raise SystemExit(2)


def get_parser() -> argparse.ArgumentParser:
    """Return a newly created parser for help or inspection."""

    return create_parser()


# ============================================================
# CONFIGURATION CONVERSION
# ============================================================


def arguments_to_overrides(
    args: argparse.Namespace,
) -> dict[str, object]:
    """
    Convert parsed CLI arguments into configuration overrides.

    The settings module and command layer can consume this
    dictionary without depending on argparse internals.

    Only explicitly relevant runtime values are included.
    """

    if not isinstance(args, argparse.Namespace):

        raise TypeError(
            "args must be an argparse.Namespace."
        )

    overrides: dict[str, object] = {
        "command": args.command,
        "use_configured_seed": getattr(
            args,
            "use_configured_seed",
            False,
        ),
        "verbose": args.verbose,
        "quiet": args.quiet,
    }

    if args.command == "crawl":

        fields = (
            "url",
            "max_urls",
            "max_depth",
            "concurrency",
            "timeout",
            "page_timeout",
            "rate_limit",
            "retries",
            "user_agent",
            "follow_redirects",
            "robots_policy",
            "render",
            "render_concurrency",
            "browser",
            "render_timeout",
            "output_dir",
            "excel_dir",
            "html_dir",
            "no_excel",
            "no_html",
            "no_companion_json",
            "log_level",
            "log_dir",
            "include",
            "exclude",
            "include_subdomains",
            "follow_query_parameters",
            "sitemap",
            "no_sitemap_discovery",
            "no_shopify_discovery",
            "accessibility",
            "security_checks",
            "custom_config",
            "resume",
            "overwrite",
            "dry_run",
        )

        for field_name in fields:

            if hasattr(args, field_name):

                overrides[field_name] = getattr(
                    args,
                    field_name,
                )

    elif args.command == "report":

        fields = (
            "input",
            "output_dir",
            "excel",
            "html",
            "log_level",
        )

        for field_name in fields:

            if hasattr(args, field_name):

                overrides[field_name] = getattr(
                    args,
                    field_name,
                )

    return overrides


# ============================================================
# MODULE EXPORTS
# ============================================================


__all__ = [
    "APP_NAME",
    "APP_VERSION",
    "create_parser",
    "get_parser",
    "parse_arguments",
    "normalize_arguments",
    "arguments_to_overrides",
    "positive_int",
    "non_negative_int",
    "positive_float",
    "validate_url",
    "validate_output_path",
    "validate_pattern",
    "validate_user_agent",
]
