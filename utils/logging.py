
"""
SEO Auditor - Centralized Logging System

Responsibilities:
- Configure application-wide console and file logging.
- Support configurable logging levels.
- Produce consistent, timestamped log messages.
- Rotate log files to prevent unlimited log growth.
- Include contextual information such as URL, crawl ID and stage.
- Capture exception tracebacks.
- Prevent duplicate SEO Auditor handlers.
- Handle logging initialization errors clearly.

Uses Python's standard logging library.
No additional third-party logging dependency is required.
"""

from __future__ import annotations

import logging
import sys

from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Any, Mapping


# ============================================================
# CONSTANTS
# ============================================================

LOGGER_NAME = "seo_auditor"

DEFAULT_LOG_LEVEL = "INFO"

DEFAULT_MAX_LOG_BYTES = 10 * 1024 * 1024  # 10 MB

DEFAULT_BACKUP_COUNT = 5

DEFAULT_LOG_FORMAT = (
    "%(asctime)s | %(levelname)-8s | %(name)s | %(message)s"
)

DEFAULT_DATE_FORMAT = "%Y-%m-%d %H:%M:%S"

HANDLER_MARKER = "_seo_auditor_handler"

CONTEXT_FIELDS = {
    "url",
    "final_url",
    "crawl_id",
    "page_id",
    "resource_id",
    "stage",
    "status",
    "attempt",
    "component",
    "event_id",
}

STANDARD_RECORD_FIELDS = set(
    logging.makeLogRecord({}).__dict__
)


# ============================================================
# EXCEPTIONS
# ============================================================


class LoggingSetupError(Exception):
    """Raised when the application logging system cannot initialize."""


# ============================================================
# FORMATTER
# ============================================================


class SEOLogFormatter(logging.Formatter):
    """
    Format log records consistently.

    Additional context fields are appended automatically.

    Example:

    2026-12-22 10:30:00 | INFO | seo_auditor.crawler |
    Page fetched successfully |
    url=https://example.com | stage=fetch
    """

    def __init__(
        self,
        fmt: str = DEFAULT_LOG_FORMAT,
        datefmt: str = DEFAULT_DATE_FORMAT,
    ) -> None:

        super().__init__(
            fmt=fmt,
            datefmt=datefmt,
        )

    def format(self, record: logging.LogRecord) -> str:
        """Format a record and append supported contextual fields."""

        formatted = super().format(record)

        context = {}

        for field in CONTEXT_FIELDS:
            value = getattr(record, field, None)

            if value is not None:
                context[field] = value

        # Include explicitly supplied additional context.
        for key, value in record.__dict__.items():

            if key in STANDARD_RECORD_FIELDS:
                continue

            if key in {
                "message",
                "asctime",
                "exc_info",
                "exc_text",
                "stack_info",
            }:
                continue

            if key.startswith("_") or value is None:
                continue

            context.setdefault(key, value)

        if context:
            formatted += " | " + " | ".join(
                f"{key}={self._safe_value(value)}"
                for key, value in sorted(context.items())
            )

        return formatted

    @staticmethod
    def _safe_value(value: Any) -> str:
        """Convert contextual values into safe, readable strings."""

        try:
            text = str(value)
        except Exception:
            text = "<unprintable>"

        # Prevent multiline context from breaking log formatting.
        text = text.replace("\r", "\\r").replace("\n", "\\n")

        return text


# ============================================================
# CONTEXT-AWARE LOGGER ADAPTER
# ============================================================


class SEOLoggerAdapter(logging.LoggerAdapter):
    """
    Logger adapter supporting persistent contextual information.

    Example:

        logger = get_logger(
            "crawler.fetcher",
            component="fetcher",
        )

        page_logger = bind_context(
            logger,
            url="https://example.com",
            stage="fetch",
        )

        page_logger.info("Page fetched successfully")
    """

    def process(self, msg: Any, kwargs: dict[str, Any]):
        """Merge adapter context with message-specific context."""

        supplied_extra = kwargs.get("extra") or {}

        merged_extra = {
            **self.extra,
            **supplied_extra,
        }

        kwargs["extra"] = merged_extra

        return msg, kwargs

    def bind(self, **context: Any) -> "SEOLoggerAdapter":
        """Return a new logger with additional persistent context."""

        return SEOLoggerAdapter(
            self.logger,
            {
                **self.extra,
                **context,
            },
        )


# ============================================================
# LOGGING LEVEL VALIDATION
# ============================================================


def _resolve_log_level(level: Any) -> int:
    """Convert a logging level name or integer into a valid level."""

    if isinstance(level, bool):
        raise LoggingSetupError(
            "Boolean values are not valid logging levels."
        )

    if isinstance(level, int):
        if level < 0:
            raise LoggingSetupError(
                f"Invalid logging level: {level}"
            )

        return level

    if not isinstance(level, str):
        raise LoggingSetupError(
            f"Logging level must be a string or integer, got "
            f"{type(level).__name__}."
        )

    normalized = level.strip().upper()

    if not normalized:
        raise LoggingSetupError(
            "Logging level cannot be empty."
        )

    resolved = logging.getLevelName(normalized)

    if not isinstance(resolved, int):
        raise LoggingSetupError(
            f"Unsupported logging level: {level!r}. "
            "Use DEBUG, INFO, WARNING, ERROR or CRITICAL."
        )

    return resolved


# ============================================================
# SETTINGS ACCESS
# ============================================================


def _read_setting(
    settings: Any,
    name: str,
    default: Any = None,
) -> Any:
    """Read a setting from an object or mapping."""

    if isinstance(settings, Mapping):
        return settings.get(name, default)

    return getattr(settings, name, default)


# ============================================================
# HANDLER MANAGEMENT
# ============================================================


def _mark_handler(handler: logging.Handler) -> logging.Handler:
    """Mark a handler as belonging to SEO Auditor."""

    setattr(handler, HANDLER_MARKER, True)

    return handler


def _remove_existing_handlers(
    logger: logging.Logger,
) -> None:
    """Remove and close previously installed SEO Auditor handlers."""

    for handler in logger.handlers[:]:

        if getattr(handler, HANDLER_MARKER, False):

            logger.removeHandler(handler)

            try:
                handler.flush()
            finally:
                handler.close()


def _create_console_handler(
    level: int,
    formatter: logging.Formatter,
) -> logging.Handler:
    """Create a console handler writing to stderr."""

    handler = logging.StreamHandler(sys.stderr)

    handler.setLevel(level)

    handler.setFormatter(formatter)

    return _mark_handler(handler)


def _create_file_handler(
    log_path: Path,
    level: int,
    formatter: logging.Formatter,
    encoding: str,
    max_bytes: int,
    backup_count: int,
) -> logging.Handler:
    """Create a rotating UTF-8 file handler."""

    try:
        log_path.parent.mkdir(
            parents=True,
            exist_ok=True,
        )

        handler = RotatingFileHandler(
            filename=log_path,
            maxBytes=max_bytes,
            backupCount=backup_count,
            encoding=encoding,
            delay=True,
        )

        handler.setLevel(level)

        handler.setFormatter(formatter)

        return _mark_handler(handler)

    except (OSError, ValueError) as exc:
        raise LoggingSetupError(
            f"Unable to initialize log file: {log_path}. "
            f"Reason: {exc}"
        ) from exc


# ============================================================
# MAIN CONFIGURATION FUNCTION
# ============================================================


def setup_logging(
    settings: Any,
    *,
    max_bytes: int = DEFAULT_MAX_LOG_BYTES,
    backup_count: int = DEFAULT_BACKUP_COUNT,
) -> logging.Logger:
    """
    Initialize application-wide logging.

    Args:
        settings:
            Validated Settings object from config.settings.

        max_bytes:
            Maximum size of an individual log file.

        backup_count:
            Number of rotated log files to retain.

    Returns:
        Configured root SEO Auditor logger.

    Raises:
        LoggingSetupError:
            If logging settings or handler initialization are invalid.

    Notes:
        - Uses settings.log_level.
        - Uses settings.log_to_console.
        - Uses settings.log_to_file.
        - Uses settings.log_dir.
        - Uses settings.log_file_name.
        - Uses settings.log_encoding.
    """

    if settings is None:
        raise LoggingSetupError(
            "Settings must be provided before logging initialization."
        )

    if isinstance(max_bytes, bool) or not isinstance(max_bytes, int):
        raise LoggingSetupError(
            "max_bytes must be a positive integer."
        )

    if isinstance(backup_count, bool) or not isinstance(
        backup_count,
        int,
    ):
        raise LoggingSetupError(
            "backup_count must be a non-negative integer."
        )

    if max_bytes <= 0 or backup_count < 0:
        raise LoggingSetupError(
            "Invalid log rotation configuration."
        )

    try:
        level = _resolve_log_level(
            _read_setting(
                settings,
                "log_level",
                DEFAULT_LOG_LEVEL,
            )
        )

        console_enabled = bool(
            _read_setting(
                settings,
                "log_to_console",
                True,
            )
        )

        file_enabled = bool(
            _read_setting(
                settings,
                "log_to_file",
                True,
            )
        )

        if not console_enabled and not file_enabled:
            raise LoggingSetupError(
                "At least one logging destination must be enabled."
            )

        formatter = SEOLogFormatter()

        new_handlers: list[logging.Handler] = []

        # ----------------------------------------------------
        # Prepare console handler.
        # ----------------------------------------------------

        if console_enabled:

            new_handlers.append(
                _create_console_handler(
                    level,
                    formatter,
                )
            )

        # ----------------------------------------------------
        # Prepare file handler.
        # ----------------------------------------------------

        if file_enabled:

            log_dir = Path(
                _read_setting(
                    settings,
                    "log_dir",
                    Path("logs"),
                )
            ).expanduser()

            log_file_name = str(
                _read_setting(
                    settings,
                    "log_file_name",
                    "seo_auditor.log",
                )
            ).strip()

            encoding = str(
                _read_setting(
                    settings,
                    "log_encoding",
                    "utf-8",
                )
            ).strip()

            if not log_file_name:
                raise LoggingSetupError(
                    "Log filename cannot be empty."
                )

            if Path(log_file_name).name != log_file_name:
                raise LoggingSetupError(
                    "Log filename must not contain directory paths."
                )

            if not encoding:
                raise LoggingSetupError(
                    "Log encoding cannot be empty."
                )

            log_path = log_dir / log_file_name

            new_handlers.append(
                _create_file_handler(
                    log_path=log_path,
                    level=level,
                    formatter=formatter,
                    encoding=encoding,
                    max_bytes=max_bytes,
                    backup_count=backup_count,
                )
            )

        # ----------------------------------------------------
        # Configure root logger.
        # ----------------------------------------------------

        root_logger = logging.getLogger()

        root_logger.setLevel(level)

        # Remove only handlers previously created by this module.
        _remove_existing_handlers(root_logger)

        for handler in new_handlers:
            root_logger.addHandler(handler)

        # Keep internal logger namespace consistent.
        application_logger = logging.getLogger(LOGGER_NAME)

        application_logger.setLevel(level)

        application_logger.propagate = True

        return application_logger

    except LoggingSetupError:
        raise

    except Exception as exc:

        raise LoggingSetupError(
            f"Unexpected logging initialization failure: {exc}"
        ) from exc


# ============================================================
# LOGGER FACTORY
# ============================================================


def get_logger(
    name: str | None = None,
    **context: Any,
) -> SEOLoggerAdapter:
    """
    Obtain a named application logger.

    Examples:

        logger = get_logger("crawler.fetcher")

        logger.info("Request started")

        page_logger = get_logger(
            "crawler.fetcher",
            url="https://example.com",
            stage="fetch",
        )

        page_logger.info("Request completed")
    """

    if not name:
        name = LOGGER_NAME

    if not isinstance(name, str) or not name.strip():
        raise ValueError(
            "Logger name must be a non-empty string."
        )

    name = name.strip()

    if name == LOGGER_NAME or name.startswith(
        f"{LOGGER_NAME}."
    ):
        logger_name = name
    else:
        logger_name = f"{LOGGER_NAME}.{name}"

    logger = logging.getLogger(logger_name)

    return SEOLoggerAdapter(
        logger,
        context,
    )


# ============================================================
# CONTEXT BINDING
# ============================================================


def bind_context(
    logger: logging.Logger | SEOLoggerAdapter,
    **context: Any,
) -> SEOLoggerAdapter:
    """
    Add persistent contextual information to an existing logger.

    The original logger remains unchanged.
    """

    if isinstance(logger, SEOLoggerAdapter):
        return logger.bind(**context)

    if isinstance(logger, logging.Logger):
        return SEOLoggerAdapter(
            logger,
            context,
        )

    raise TypeError(
        "logger must be a logging.Logger or SEOLoggerAdapter."
    )


# ============================================================
# EXCEPTION LOGGING
# ============================================================


def log_exception(
    logger: logging.Logger | SEOLoggerAdapter,
    message: str,
    exception: BaseException,
    *,
    level: int = logging.ERROR,
    **context: Any,
) -> None:
    """
    Log an exception with its original traceback.

    Useful when handling URL failures, extraction failures,
    browser crashes and reporting errors.
    """

    if not isinstance(exception, BaseException):
        raise TypeError(
            "exception must inherit from BaseException."
        )

    if isinstance(logger, SEOLoggerAdapter):
        active_logger = logger.bind(**context)
    elif isinstance(logger, logging.Logger):
        active_logger = SEOLoggerAdapter(
            logger,
            context,
        )
    else:
        raise TypeError(
            "logger must be a logging.Logger or SEOLoggerAdapter."
        )

    active_logger.log(
        level,
        "%s: %s",
        message,
        exception,
        exc_info=(
            type(exception),
            exception,
            exception.__traceback__,
        ),
    )


# ============================================================
# SHUTDOWN
# ============================================================


def shutdown_logging() -> None:
    """
    Flush, close and remove SEO Auditor-owned handlers.

    Call during application shutdown after crawl and reporting
    operations have finished.
    """

    root_logger = logging.getLogger()

    for handler in root_logger.handlers[:]:

        if getattr(handler, HANDLER_MARKER, False):

            root_logger.removeHandler(handler)

            try:
                handler.flush()
            finally:
                handler.close()


# ============================================================
# PUBLIC EXPORTS
# ============================================================


__all__ = [
    "LoggingSetupError",
    "SEOLogFormatter",
    "SEOLoggerAdapter",
    "setup_logging",
    "get_logger",
    "bind_context",
    "log_exception",
    "shutdown_logging",
]
