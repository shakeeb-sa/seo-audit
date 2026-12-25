
"""
SEO Auditor - Main application entry point.

F055 - audit.py

Responsibilities:
- Provide the single application entry point.
- Delegate CLI execution to cli.commands.
- Handle process-level errors and interruptions.
- Handle termination signals.
- Return meaningful exit codes.
- Keep application startup separate from business logic.

Normal execution:
    python audit.py

Other examples:
    python audit.py --help
    python audit.py --version
    python audit.py crawl https://example.com
    python audit.py report --input output/
"""

from __future__ import annotations

import logging
import signal
import sys

from pathlib import Path
from typing import Sequence


# ============================================================
# APPLICATION CONSTANTS
# ============================================================

APP_NAME = "SEO Auditor"

APP_VERSION = "1.0.0"

EXIT_SUCCESS = 0
EXIT_FAILURE = 1
EXIT_ARGUMENT_ERROR = 2
EXIT_INTERRUPTED = 130
_INTERRUPTION_REQUESTED = False

MINIMUM_PYTHON = (3, 11)

PROJECT_ROOT = Path(__file__).resolve().parent


# ============================================================
# STARTUP VALIDATION
# ============================================================


def validate_python_version() -> None:
    """
    Ensure the running interpreter meets project requirements.

    The project requires Python 3.11 or newer.
    """

    current_version = sys.version_info[:2]

    if current_version < MINIMUM_PYTHON:

        required = ".".join(
            str(part)
            for part in MINIMUM_PYTHON
        )

        current = ".".join(
            str(part)
            for part in current_version
        )

        raise RuntimeError(
            f"{APP_NAME} requires Python {required} or newer. "
            f"Current version: {current}."
        )


def prepare_project_environment() -> None:
    """
    Prepare the import environment.

    This allows audit.py to work when launched from the
    project directory or another working directory.

    The user's working directory is not changed.
    """

    project_root = str(
        PROJECT_ROOT
    )

    if project_root not in sys.path:

        sys.path.insert(
            0,
            project_root,
        )


# ============================================================
# PROCESS SIGNAL HANDLING
# ============================================================


def _termination_handler(
    signum: int,
    frame: object,
) -> None:
    """
    Convert a termination signal into a controlled interruption.

    Preserve the interruption state even when the CLI workflow
    catches KeyboardInterrupt internally.
    """

    global _INTERRUPTION_REQUESTED

    _INTERRUPTION_REQUESTED = True

    signal_name = (
        signal.Signals(signum).name
        if signum in signal.Signals._value2member_map_
        else str(signum)
    )

    raise KeyboardInterrupt(
        f"Received termination signal: {signal_name}"
    )


def install_signal_handlers() -> dict[int, object]:
    """
    Install graceful termination handlers.

    Returns the previous handlers so they can be restored.
    """

    previous_handlers: dict[int, object] = {}

    signals = [
        signal.SIGINT,
        signal.SIGTERM,
    ]

    for signum in signals:

        try:

            previous_handlers[signum] = signal.signal(
                signum,
                _termination_handler,
            )

        except (OSError, ValueError, AttributeError):

            # Some signals cannot be registered in certain
            # operating-system or execution contexts.
            continue

    return previous_handlers


def restore_signal_handlers(
    previous_handlers: dict[int, object],
) -> None:
    """Restore the process's original signal handlers."""

    for signum, previous_handler in previous_handlers.items():

        try:

            signal.signal(
                signum,
                previous_handler,
            )

        except (OSError, ValueError, AttributeError):

            pass


# ============================================================
# LOGGING AND ERROR OUTPUT
# ============================================================


def _report_startup_error(
    message: str,
    exc: BaseException | None = None,
) -> None:
    """Display a clear startup or fatal error."""

    print(
        f"\n{APP_NAME} error: {message}",
        file=sys.stderr,
    )

    if exc is not None:

        print(
            f"Details: {exc}",
            file=sys.stderr,
        )


def _report_interruption(
    exc: BaseException | None = None,
) -> None:
    """Display a controlled interruption message."""

    print(
        f"\n{APP_NAME}: execution interrupted.",
        file=sys.stderr,
    )

    if exc is not None and str(exc):

        print(
            f"Details: {exc}",
            file=sys.stderr,
        )


def _report_missing_dependency(
    exc: ModuleNotFoundError,
) -> None:
    """Explain missing project modules or dependencies."""

    missing_module = (
        exc.name
        or "unknown module"
    )

    _report_startup_error(
        "A required Python module could not be imported. "
        f"Missing module: {missing_module}. "
        "Install the project dependencies using "
        "'python -m pip install -r requirements.txt'. "
        "If the missing module belongs to the project, "
        "check that the corresponding source file exists."
    )


# ============================================================
# APPLICATION DISPATCH
# ============================================================


def run_application(
    argv: Sequence[str] | None = None,
) -> int:
    """
    Start the application and delegate execution to cli.commands.

    Parameters
    ----------
    argv:
        Optional command-line argument sequence.
        If omitted, cli.commands uses the process arguments.

    Returns
    -------
    int
        Application exit code.
    """

    global _INTERRUPTION_REQUESTED

    _INTERRUPTION_REQUESTED = False

    try:

        validate_python_version()

        prepare_project_environment()

        # Import the workflow only after basic startup checks.
        #
        # cli.commands owns configuration, crawling,
        # extraction, analysis, reporting and logging shutdown.

        from cli.commands import main as command_main

        if not callable(command_main):

            raise RuntimeError(
                "cli.commands.main is not callable. "
                "Check F054 implementation."
            )

        result = command_main(
            list(argv) if argv is not None else None
        )

        if _INTERRUPTION_REQUESTED:

            return EXIT_INTERRUPTED

        if result is None:

            return EXIT_SUCCESS

        if isinstance(result, bool):

            return (
                EXIT_SUCCESS
                if result
                else EXIT_FAILURE
            )

        if isinstance(result, int):

            return result

        raise RuntimeError(
            "The CLI workflow returned an invalid exit code. "
            f"Expected an integer, received {type(result).__name__}."
        )

    except ModuleNotFoundError as exc:

        _report_missing_dependency(
            exc
        )

        return EXIT_FAILURE

    except KeyboardInterrupt as exc:

        _report_interruption(
            exc
        )

        return EXIT_INTERRUPTED

    except BrokenPipeError:

        # Handle cases where output is piped into a command
        # that closes its input before the application finishes.
        return EXIT_SUCCESS

    except Exception as exc:

        _report_startup_error(
            "The application could not complete execution.",
            exc,
        )

        logging.getLogger(
            __name__
        ).exception(
            "Unhandled application-level exception."
        )

        return EXIT_FAILURE


# ============================================================
# PUBLIC ENTRY POINT
# ============================================================


def main(
    argv: Sequence[str] | None = None,
) -> int:
    """
    Main process entry point.

    Installs termination handlers, runs the application
    and restores the original handlers afterward.
    """

    previous_handlers = install_signal_handlers()

    try:

        return run_application(
            argv
        )

    finally:

        restore_signal_handlers(
            previous_handlers
        )


# ============================================================
# SCRIPT EXECUTION
# ============================================================


if __name__ == "__main__":

    raise SystemExit(
        main()
    )
