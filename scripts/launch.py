
"""
SEO Auditor - Local Application Launcher

File:
    scripts/launch.py

Responsibilities:
    - Locate the project root independently of the working directory.
    - Select the project virtual-environment interpreter.
    - Validate the API runtime dependencies.
    - Validate the production frontend build.
    - Start the FastAPI application using its application factory.
    - Bind exclusively to 127.0.0.1 by default.
    - Wait for the API health endpoint.
    - Open the local dashboard in the default browser.
    - Manage application shutdown and child processes.

Normal usage:
    python scripts/launch.py

Additional usage:
    python scripts/launch.py --no-browser
    python scripts/launch.py --port 8010
    python scripts/launch.py --api-only
    python scripts/launch.py --check-only

Security:
    The launcher does not expose the application to the LAN.
    The server binds exclusively to the loopback interface.

Python:
    3.11+
"""

from __future__ import annotations

import argparse
import importlib.util
import os
import shutil
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
import webbrowser

from pathlib import Path
from typing import Sequence


# ============================================================================
# PROJECT CONFIGURATION
# ============================================================================

PROJECT_ROOT = Path(__file__).resolve().parents[1]

VENV_DIRECTORY = PROJECT_ROOT / ".venv"

FRONTEND_DIRECTORY = PROJECT_ROOT / "frontend"

FRONTEND_BUILD_DIRECTORY = (
    FRONTEND_DIRECTORY / "dist"
)

FRONTEND_INDEX = (
    FRONTEND_BUILD_DIRECTORY / "index.html"
)

API_MODULE = "api.app:create_app"

DEFAULT_HOST = "127.0.0.1"

DEFAULT_PORT = 8000

DEFAULT_STARTUP_TIMEOUT = 45.0

DEFAULT_SHUTDOWN_TIMEOUT = 10.0

MINIMUM_PYTHON = (3, 11)

APPLICATION_NAME = "SEO Auditor"


# ============================================================================
# EXCEPTIONS
# ============================================================================

class LauncherError(RuntimeError):
    """Raised when application startup or shutdown cannot proceed."""


# ============================================================================
# CONSOLE OUTPUT
# ============================================================================

def print_header() -> None:
    print()
    print("=" * 68)
    print("SEO AUDITOR - LOCAL APPLICATION LAUNCHER")
    print("=" * 68)
    print(f"Project root: {PROJECT_ROOT}")
    print()


def print_step(message: str) -> None:
    print(f"\n[LAUNCH] {message}", flush=True)


def print_success(message: str) -> None:
    print(f"[OK] {message}", flush=True)


def print_warning(message: str) -> None:
    print(f"[WARNING] {message}", flush=True)


def print_error(message: str) -> None:
    print(f"[ERROR] {message}", file=sys.stderr, flush=True)


# ============================================================================
# PROJECT VALIDATION
# ============================================================================

def validate_project_structure() -> None:
    """Verify that the essential project files exist."""

    if not PROJECT_ROOT.is_dir():
        raise LauncherError(
            f"Project directory does not exist: {PROJECT_ROOT}"
        )

    required_files = [
        PROJECT_ROOT / "audit.py",
        PROJECT_ROOT / "api" / "__init__.py",
        PROJECT_ROOT / "api" / "app.py",
        PROJECT_ROOT / "requirements.txt",
        FRONTEND_DIRECTORY / "package.json",
    ]

    missing = [
        path
        for path in required_files
        if not path.is_file()
    ]

    if missing:
        details = "\n".join(
            f"  - {path}"
            for path in missing
        )

        raise LauncherError(
            "Required project files are missing:\n"
            f"{details}"
        )

    print_success(
        "Required project files are present."
    )


def validate_python_version() -> None:
    """Check the interpreter running the launcher."""

    current = sys.version_info[:3]

    if current[:2] < MINIMUM_PYTHON:

        required = ".".join(
            map(str, MINIMUM_PYTHON)
        )

        actual = ".".join(
            map(str, current)
        )

        raise LauncherError(
            f"Python {required} or newer is required. "
            f"Current interpreter: {actual}."
        )

    print_success(
        f"Python {'.'.join(map(str, current))} is compatible."
    )


# ============================================================================
# PYTHON INTERPRETER SELECTION
# ============================================================================

def get_project_python() -> Path:
    """
    Select the existing project virtual-environment interpreter.

    If no virtual environment exists, use the current interpreter.

    This function does not create or modify the virtual environment.
    """

    if os.name == "nt":

        candidate = (
            VENV_DIRECTORY
            / "Scripts"
            / "python.exe"
        )

    else:

        candidate = (
            VENV_DIRECTORY
            / "bin"
            / "python"
        )

    if candidate.is_file():

        print_success(
            f"Using project virtual environment: {candidate}"
        )

        return candidate.resolve()

    current_python = Path(
        sys.executable
    ).resolve()

    print_warning(
        "Project virtual environment was not found. "
        f"Using the current Python interpreter: {current_python}"
    )

    return current_python


# ============================================================================
# RUNTIME DEPENDENCY CHECKS
# ============================================================================

def check_python_module(
    module_name: str,
    display_name: str,
) -> None:
    """Check whether a required Python module is installed."""

    try:

        spec = importlib.util.find_spec(
            module_name
        )

    except (ImportError, ValueError, AttributeError):

        spec = None

    if spec is None:

        raise LauncherError(
            f"{display_name} is not installed in the selected "
            "Python environment.\n"
            f"Install it using:\n"
            f'  "{get_project_python()}" -m pip install '
            f"{module_name}"
        )

    print_success(
        f"{display_name} is available."
    )


def validate_api_dependencies() -> None:
    """Validate the actual API server dependencies."""

    print_step(
        "Checking FastAPI and Uvicorn dependencies"
    )

    check_python_module(
        "fastapi",
        "FastAPI",
    )

    check_python_module(
        "uvicorn",
        "Uvicorn",
    )


def validate_frontend_build(
    api_only: bool,
) -> None:
    """Verify the production React build before starting."""

    print_step(
        "Checking production frontend build"
    )

    if api_only:

        print_warning(
            "API-only mode enabled. "
            "The React frontend is not required."
        )

        return

    if not FRONTEND_DIRECTORY.is_dir():

        raise LauncherError(
            f"Frontend directory is missing: {FRONTEND_DIRECTORY}"
        )

    if not FRONTEND_INDEX.is_file():

        raise LauncherError(
            "The production React frontend has not been built.\n"
            "Build it first using these commands:\n\n"
            '  cd /d "'
            f"{FRONTEND_DIRECTORY}"
            '"\n'
            "  npm install\n"
            "  npm run build\n\n"
            "Then return to the project root and run:\n"
            "  python scripts/launch.py"
        )

    print_success(
        f"Production frontend found: {FRONTEND_BUILD_DIRECTORY}"
    )


# ============================================================================
# NETWORK VALIDATION
# ============================================================================

def validate_port(
    host: str,
    port: int,
) -> None:
    """Verify that the requested local port is available."""

    if not 1 <= port <= 65535:

        raise LauncherError(
            f"Invalid TCP port: {port}"
        )

    try:

        with socket.socket(
            socket.AF_INET,
            socket.SOCK_STREAM,
        ) as server_socket:

            server_socket.setsockopt(
                socket.SOL_SOCKET,
                socket.SO_REUSEADDR,
                1,
            )

            server_socket.bind(
                (host, port)
            )

    except OSError as exc:

        raise LauncherError(
            f"Port {port} is unavailable on {host}.\n"
            "Another application may already be using it.\n"
            "Choose another port using:\n"
            f"  python scripts/launch.py --port {port + 1}"
        ) from exc

    print_success(
        f"Local port {port} is available."
    )


# ============================================================================
# URL HELPERS
# ============================================================================

def get_application_urls(
    host: str,
    port: int,
    api_only: bool,
) -> tuple[str, str]:

    base_url = (
        f"http://{host}:{port}"
    )

    health_url = (
        f"{base_url}/api/health"
    )

    if api_only:

        application_url = (
            f"{base_url}/api/docs"
        )

    else:

        application_url = base_url + "/"

    return (
        application_url,
        health_url,
    )


# ============================================================================
# CHILD PROCESS MANAGEMENT
# ============================================================================

def build_server_command(
    python_executable: Path,
    host: str,
    port: int,
    log_level: str,
    api_only: bool,
) -> list[str]:
    """Build the Uvicorn application-factory command."""

    command = [
        str(python_executable),
        "-m",
        "uvicorn",
        API_MODULE,
        "--factory",
        "--host",
        host,
        "--port",
        str(port),
        "--log-level",
        log_level,
        "--access-log",
    ]

    if not api_only:

        # api.app.create_app() automatically mounts
        # frontend/dist when it exists.

        pass

    return command


def start_server(
    command: Sequence[str],
) -> subprocess.Popen:

    print_step(
        "Starting the FastAPI application"
    )

    print(
        "Command: "
        + subprocess.list2cmdline(list(command))
    )

    environment = os.environ.copy()

    environment["PYTHONUNBUFFERED"] = "1"

    # Keep project-local imports reliable even when
    # the launcher was started from another directory.

    existing_pythonpath = environment.get(
        "PYTHONPATH",
        "",
    )

    environment["PYTHONPATH"] = (
        str(PROJECT_ROOT)
        if not existing_pythonpath
        else (
            str(PROJECT_ROOT)
            + os.pathsep
            + existing_pythonpath
        )
    )

    try:

        process = subprocess.Popen(
            list(command),
            cwd=str(PROJECT_ROOT),
            env=environment,
        )

    except FileNotFoundError as exc:

        raise LauncherError(
            "Could not start Uvicorn. "
            "Verify that the selected Python interpreter exists "
            "and Uvicorn is installed."
        ) from exc

    except OSError as exc:

        raise LauncherError(
            f"Could not start the FastAPI process: {exc}"
        ) from exc

    print_success(
        f"FastAPI process started with PID {process.pid}."
    )

    return process


def stop_server(
    process: subprocess.Popen | None,
) -> None:
    """Stop the child server and wait for its termination."""

    if process is None:
        return

    if process.poll() is not None:
        return

    print_step(
        "Stopping the FastAPI server"
    )

    try:

        process.terminate()

        try:

            process.wait(
                timeout=DEFAULT_SHUTDOWN_TIMEOUT
            )

        except subprocess.TimeoutExpired:

            print_warning(
                "Graceful shutdown timed out. "
                "Forcing server termination."
            )

            process.kill()

            process.wait(
                timeout=5
            )

    except OSError as exc:

        print_warning(
            f"An error occurred while stopping the server: {exc}"
        )

    if process.poll() is not None:

        print_success(
            "FastAPI server stopped."
        )


# ============================================================================
# SERVER READINESS
# ============================================================================

def check_health_endpoint(
    health_url: str,
) -> bool:
    """Check whether the local API health endpoint responds."""

    request = urllib.request.Request(
        health_url,
        headers={
            "Accept": "application/json",
        },
        method="GET",
    )

    try:

        with urllib.request.urlopen(
            request,
            timeout=2.0,
        ) as response:

            if response.status != 200:
                return False

            return True

    except (
        urllib.error.URLError,
        TimeoutError,
        OSError,
    ):

        return False


def wait_for_server(
    process: subprocess.Popen,
    health_url: str,
    timeout: float,
) -> None:
    """Wait until the application health endpoint is available."""

    print_step(
        "Waiting for the API health endpoint"
    )

    started_at = time.monotonic()

    while (
        time.monotonic() - started_at
        < timeout
    ):

        exit_code = process.poll()

        if exit_code is not None:

            raise LauncherError(
                "The FastAPI process exited before becoming ready.\n"
                f"Process exit code: {exit_code}\n"
                "Review the Uvicorn startup output above."
            )

        if check_health_endpoint(
            health_url
        ):

            print_success(
                "FastAPI health endpoint responded successfully."
            )

            return

        time.sleep(0.5)

    raise LauncherError(
        f"FastAPI did not become ready within {timeout:.1f} seconds.\n"
        f"Health endpoint: {health_url}\n"
        "Check the application startup logs and archive configuration."
    )


# ============================================================================
# BROWSER
# ============================================================================

def open_dashboard(
    application_url: str,
) -> None:
    """Open the local application in the default browser."""

    print_step(
        "Opening the SEO Auditor dashboard"
    )

    try:

        opened = webbrowser.open(
            application_url,
            new=2,
            autoraise=True,
        )

    except Exception as exc:

        print_warning(
            f"Could not open the default browser: {exc}"
        )

        print(
            f"Open this address manually: {application_url}"
        )

        return

    if opened:

        print_success(
            "Dashboard opened in the default browser."
        )

    else:

        print_warning(
            "The browser could not be opened automatically."
        )

        print(
            f"Open this address manually: {application_url}"
        )


# ============================================================================
# CHECK-ONLY MODE
# ============================================================================

def perform_checks(
    args: argparse.Namespace,
) -> Path:

    print_step(
        "Checking project structure"
    )

    validate_project_structure()

    print_step(
        "Checking Python compatibility"
    )

    validate_python_version()

    python_executable = get_project_python()

    validate_api_dependencies()

    validate_frontend_build(
        args.api_only
    )

    validate_port(
        DEFAULT_HOST,
        args.port,
    )

    print_success(
        f"Selected Python interpreter: {python_executable}"
    )

    return python_executable


# ============================================================================
# ARGUMENT PARSER
# ============================================================================

def build_argument_parser() -> argparse.ArgumentParser:

    parser = argparse.ArgumentParser(
        description=(
            "Start the local SEO Auditor application "
            "and manage its lifecycle."
        ),
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )

    parser.add_argument(
        "--port",
        type=int,
        default=DEFAULT_PORT,
        help="Local HTTP server port.",
    )

    parser.add_argument(
        "--no-browser",
        action="store_true",
        help="Start the server without opening a browser.",
    )

    parser.add_argument(
        "--api-only",
        action="store_true",
        help=(
            "Start the API without requiring "
            "the production React frontend."
        ),
    )

    parser.add_argument(
        "--check-only",
        action="store_true",
        help=(
            "Check project dependencies, frontend build "
            "and port availability without starting the server."
        ),
    )

    parser.add_argument(
        "--startup-timeout",
        type=float,
        default=DEFAULT_STARTUP_TIMEOUT,
        help="Maximum time to wait for API readiness.",
    )

    parser.add_argument(
        "--log-level",
        choices=[
            "critical",
            "error",
            "warning",
            "info",
            "debug",
            "trace",
        ],
        default="info",
        help="Uvicorn logging level.",
    )

    return parser


# ============================================================================
# MAIN APPLICATION LIFECYCLE
# ============================================================================

def run_launcher(
    args: argparse.Namespace,
) -> int:

    process: subprocess.Popen | None = None

    try:

        print_header()

        # --------------------------------------------------------
        # Validate configuration
        # --------------------------------------------------------

        if args.startup_timeout <= 0:

            raise LauncherError(
                "Startup timeout must be greater than zero."
            )

        python_executable = perform_checks(
            args
        )

        if args.check_only:

            print()
            print("=" * 68)

            print_success(
                "All launcher preflight checks passed."
            )

            print(
                "No server was started and no application data was changed."
            )

            print("=" * 68)

            return 0

        # --------------------------------------------------------
        # Build URLs
        # --------------------------------------------------------

        application_url, health_url = (
            get_application_urls(
                DEFAULT_HOST,
                args.port,
                args.api_only,
            )
        )

        # --------------------------------------------------------
        # Start FastAPI
        # --------------------------------------------------------

        command = build_server_command(
            python_executable,
            DEFAULT_HOST,
            args.port,
            args.log_level,
            args.api_only,
        )

        process = start_server(
            command
        )

        # --------------------------------------------------------
        # Wait for readiness
        # --------------------------------------------------------

        wait_for_server(
            process,
            health_url,
            args.startup_timeout,
        )

        # --------------------------------------------------------
        # Open browser
        # --------------------------------------------------------

        if not args.no_browser:

            open_dashboard(
                application_url
            )

        # --------------------------------------------------------
        # Display running information
        # --------------------------------------------------------

        print()
        print("=" * 68)

        print_success(
            f"{APPLICATION_NAME} is running."
        )

        print(
            f"Dashboard: {application_url}"
        )

        print(
            f"API health: {health_url}"
        )

        print(
            f"API documentation: "
            f"http://{DEFAULT_HOST}:{args.port}/api/docs"
        )

        print(
            "Network access: localhost only"
        )

        print()
        print(
            "Press CTRL+C to stop the application."
        )

        print("=" * 68)

        # --------------------------------------------------------
        # Keep the application running
        # --------------------------------------------------------

        exit_code = process.wait()

        if exit_code != 0:

            raise LauncherError(
                "The FastAPI process stopped unexpectedly. "
                f"Exit code: {exit_code}."
            )

        print_success(
            "Application process exited normally."
        )

        return 0

    except KeyboardInterrupt:

        print()
        print_warning(
            "Shutdown requested by the user."
        )

        return 130

    finally:

        stop_server(
            process
        )


# ============================================================================
# PUBLIC ENTRY POINT
# ============================================================================

def main(
    argv: Sequence[str] | None = None,
) -> int:

    parser = build_argument_parser()

    args = parser.parse_args(
        argv
    )

    try:

        return run_launcher(
            args
        )

    except LauncherError as exc:

        print_error(
            str(exc)
        )

        print_error(
            "Application startup was not completed."
        )

        return 1

    except OSError as exc:

        print_error(
            f"Operating-system error: {exc}"
        )

        return 1

    except Exception as exc:

        print_error(
            f"Unexpected launcher error: {exc}"
        )

        return 1


# ============================================================================
# SCRIPT ENTRY POINT
# ============================================================================

if __name__ == "__main__":

    raise SystemExit(
        main()
    )
