
"""
SEO Auditor - Local Environment Setup

File:
    scripts/setup.py

Purpose:
    1. Check Python, Node.js and npm versions.
    2. Create the project virtual environment.
    3. Install Python dependencies.
    4. Install Playwright Chromium.
    5. Install frontend dependencies.

Run from the project root or any working directory:

    python scripts/setup.py

Optional commands:

    python scripts/setup.py --check-only
    python scripts/setup.py --skip-browser
    python scripts/setup.py --skip-frontend

The script does not modify source files, audit archives,
existing reports or historical audit data.
"""

from __future__ import annotations

import argparse
import os
import re
import shutil
import subprocess
import sys
import venv

from pathlib import Path
from typing import Sequence


# ============================================================================
# PROJECT CONFIGURATION
# ============================================================================

PROJECT_ROOT = Path(__file__).resolve().parents[1]

PYTHON_MINIMUM = (3, 11)

NODE_20_MINIMUM = (20, 19, 0)
NODE_22_MINIMUM = (22, 12, 0)

NPM_MINIMUM = (10, 0, 0)


# ============================================================================
# CUSTOM EXCEPTION
# ============================================================================

class SetupError(RuntimeError):
    """Raised when a required setup operation cannot be completed."""


# ============================================================================
# OUTPUT HELPERS
# ============================================================================

def print_step(message: str) -> None:
    print(f"\n[SETUP] {message}", flush=True)


def print_success(message: str) -> None:
    print(f"[OK] {message}", flush=True)


def print_warning(message: str) -> None:
    print(f"[WARNING] {message}", flush=True)


# ============================================================================
# VERSION PARSING
# ============================================================================

def parse_version(
    output: str,
    tool_name: str,
) -> tuple[int, int, int]:
    """Extract a three-part numeric version from command output."""

    match = re.search(
        r"(?<!\d)(\d+)\.(\d+)(?:\.(\d+))?",
        output,
    )

    if not match:
        raise SetupError(
            f"Could not read the {tool_name} version "
            f"from: {output.strip()!r}"
        )

    major, minor, patch = match.groups()

    return (
        int(major),
        int(minor),
        int(patch or 0),
    )


# ============================================================================
# COMMAND EXECUTION
# ============================================================================

def run_command(
    command: Sequence[str],
    *,
    cwd: Path | None = None,
    description: str,
    capture_output: bool = False,
) -> subprocess.CompletedProcess[str]:
    """Run a system command and report useful errors."""

    printable = " ".join(str(part) for part in command)

    print_step(f"{description}: {printable}")

    try:

        # Windows commonly exposes npm as npm.cmd.
        # Execute the command shim through cmd.exe.

        executable_name = (
            Path(command[0]).name.lower()
            if command
            else ""
        )

        if os.name == "nt" and executable_name in {
            "npm",
            "npm.cmd",
        }:

            completed = subprocess.run(
                [
                    os.environ.get("COMSPEC", "cmd.exe"),
                    "/d",
                    "/s",
                    "/c",
                    subprocess.list2cmdline(list(command)),
                ],
                cwd=str(cwd) if cwd else None,
                text=True,
                capture_output=capture_output,
                check=False,
            )

        else:

            completed = subprocess.run(
                list(command),
                cwd=str(cwd) if cwd else None,
                text=True,
                capture_output=capture_output,
                check=False,
            )

    except FileNotFoundError as exc:

        raise SetupError(
            f"Required command was not found: {command[0]}. "
            "Install the required software and make sure "
            "it is available on PATH."
        ) from exc

    except OSError as exc:

        raise SetupError(
            f"Could not start {command[0]}: {exc}"
        ) from exc

    if completed.returncode != 0:

        if capture_output:
            details = (
                completed.stderr
                or completed.stdout
                or ""
            ).strip()

        else:
            details = (
                "See the command output above for details."
            )

        raise SetupError(
            f"{description} failed with exit code "
            f"{completed.returncode}. {details}"
        )

    return completed


# ============================================================================
# TOOL VERSION CHECKS
# ============================================================================

def get_tool_version(
    executable: str,
    version_arguments: Sequence[str],
    display_name: str,
) -> tuple[int, int, int]:
    """Find a tool and retrieve its version."""

    resolved = shutil.which(executable)

    if not resolved:

        raise SetupError(
            f"{display_name} was not found on PATH. "
            f"Install {display_name} and reopen CMD "
            "so the updated PATH is loaded."
        )

    result = run_command(
        [resolved, *version_arguments],
        description=f"Checking {display_name} version",
        capture_output=True,
    )

    output = (
        result.stdout.strip()
        or result.stderr.strip()
    )

    version = parse_version(
        output,
        display_name,
    )

    print_success(
        f"{display_name} "
        f"{'.'.join(map(str, version))} detected."
    )

    return version


def check_python_version() -> None:
    """Require Python 3.11 or newer."""

    current = sys.version_info[:3]

    if current < PYTHON_MINIMUM:

        required = ".".join(
            map(str, PYTHON_MINIMUM)
        )

        actual = ".".join(
            map(str, current)
        )

        raise SetupError(
            f"Python {required} or newer is required; "
            f"found Python {actual}. "
            "Install a supported Python version "
            "and rerun this script."
        )

    print_success(
        f"Python {'.'.join(map(str, current))} "
        "is compatible."
    )


def check_node_and_npm() -> None:
    """Validate the frontend Node.js and npm requirements."""

    node_version = get_tool_version(
        "node",
        ["--version"],
        "Node.js",
    )

    node_supported = (
        NODE_20_MINIMUM <= node_version < (21, 0, 0)
        or node_version >= NODE_22_MINIMUM
    )

    if not node_supported:

        raise SetupError(
            "The frontend requires Node.js "
            "^20.19.0 or >=22.12.0; "
            f"found {'.'.join(map(str, node_version))}."
        )

    npm_version = get_tool_version(
        "npm",
        ["--version"],
        "npm",
    )

    if npm_version < NPM_MINIMUM:

        raise SetupError(
            "The frontend requires npm 10.0.0 or newer; "
            f"found {'.'.join(map(str, npm_version))}."
        )

    print_success(
        "Node.js and npm meet the frontend requirements."
    )


# ============================================================================
# VIRTUAL ENVIRONMENT
# ============================================================================

def get_venv_python(
    venv_directory: Path,
) -> Path:
    """Return the Python executable inside the virtual environment."""

    if os.name == "nt":

        return (
            venv_directory
            / "Scripts"
            / "python.exe"
        )

    return (
        venv_directory
        / "bin"
        / "python"
    )


def create_virtual_environment(
    venv_directory: Path,
) -> Path:
    """Create the virtual environment if it does not exist."""

    python_executable = get_venv_python(
        venv_directory
    )

    if python_executable.is_file():

        print_success(
            f"Existing virtual environment found: "
            f"{venv_directory}"
        )

        return python_executable

    print_step(
        f"Creating virtual environment: {venv_directory}"
    )

    try:

        venv.EnvBuilder(
            system_site_packages=False,
            clear=False,
            symlinks=False,
            with_pip=True,
            upgrade=False,
        ).create(venv_directory)

    except (
        OSError,
        subprocess.SubprocessError,
    ) as exc:

        raise SetupError(
            f"Could not create the virtual environment "
            f"at {venv_directory}: {exc}"
        ) from exc

    if not python_executable.is_file():

        raise SetupError(
            "Virtual environment creation finished, "
            "but its Python executable was not found at "
            f"{python_executable}."
        )

    print_success(
        "Virtual environment created successfully."
    )

    return python_executable


# ============================================================================
# PYTHON DEPENDENCIES
# ============================================================================

def install_python_dependencies(
    python_executable: Path,
    requirements_file: Path,
) -> None:
    """Install dependencies declared in requirements.txt."""

    if not requirements_file.is_file():

        raise SetupError(
            f"Python dependency file is missing: "
            f"{requirements_file}"
        )

    run_command(
        [
            str(python_executable),
            "-m",
            "pip",
            "install",
            "--upgrade",
            "pip",
        ],
        cwd=PROJECT_ROOT,
        description="Upgrading pip in the project environment",
    )

    run_command(
        [
            str(python_executable),
            "-m",
            "pip",
            "install",
            "-r",
            str(requirements_file),
        ],
        cwd=PROJECT_ROOT,
        description="Installing Python project dependencies",
    )

    print_success(
        "Python dependencies installed."
    )


# ============================================================================
# PLAYWRIGHT BROWSER
# ============================================================================

def install_playwright_browser(
    python_executable: Path,
) -> None:
    """Install the Chromium browser required by Playwright."""

    run_command(
        [
            str(python_executable),
            "-m",
            "playwright",
            "install",
            "chromium",
        ],
        cwd=PROJECT_ROOT,
        description="Installing the Playwright Chromium browser",
    )

    print_success(
        "Playwright Chromium installation completed."
    )


# ============================================================================
# FRONTEND DEPENDENCIES
# ============================================================================

def install_frontend_dependencies(
    frontend_directory: Path,
) -> None:
    """Install frontend packages using the committed lockfile."""

    package_file = (
        frontend_directory
        / "package.json"
    )

    lock_file = (
        frontend_directory
        / "package-lock.json"
    )

    if not package_file.is_file():

        raise SetupError(
            f"Frontend package manifest is missing: "
            f"{package_file}"
        )

    if not lock_file.is_file():

        raise SetupError(
            f"Frontend lockfile is missing: {lock_file}. "
            "A lockfile is required so npm ci can "
            "install dependencies reproducibly."
        )

    run_command(
        [
            "npm",
            "ci",
            "--no-audit",
            "--no-fund",
        ],
        cwd=frontend_directory,
        description=(
            "Installing frontend dependencies "
            "from package-lock.json"
        ),
    )

    print_success(
        "Frontend dependencies installed."
    )


# ============================================================================
# ARGUMENT PARSER
# ============================================================================

def build_argument_parser() -> argparse.ArgumentParser:

    parser = argparse.ArgumentParser(
        description=(
            "Check and prepare the local SEO Auditor "
            "environment. Run this script from any directory."
        ),
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )

    parser.add_argument(
        "--check-only",
        action="store_true",
        help=(
            "Check Python, Node.js and npm versions "
            "without installing anything."
        ),
    )

    parser.add_argument(
        "--skip-browser",
        action="store_true",
        help=(
            "Skip Playwright Chromium browser installation."
        ),
    )

    parser.add_argument(
        "--skip-frontend",
        action="store_true",
        help=(
            "Skip frontend dependency installation "
            "and Node.js/npm checks."
        ),
    )

    return parser


# ============================================================================
# MAIN SETUP
# ============================================================================

def main() -> int:

    args = build_argument_parser().parse_args()

    print("=" * 68)

    print(
        "SEO AUDITOR - ENVIRONMENT SETUP"
    )

    print(
        f"Project root: {PROJECT_ROOT}"
    )

    print("=" * 68)

    try:

        if not PROJECT_ROOT.is_dir():

            raise SetupError(
                f"Project directory does not exist: "
                f"{PROJECT_ROOT}"
            )

        requirements_file = (
            PROJECT_ROOT
            / "requirements.txt"
        )

        frontend_directory = (
            PROJECT_ROOT
            / "frontend"
        )

        venv_directory = (
            PROJECT_ROOT
            / ".venv"
        )

        if not requirements_file.is_file():

            raise SetupError(
                f"Required file is missing: "
                f"{requirements_file}"
            )

        # --------------------------------------------------------
        # PYTHON CHECK
        # --------------------------------------------------------

        print_step(
            "Checking the Python version"
        )

        check_python_version()

        # --------------------------------------------------------
        # NODE AND NPM CHECK
        # --------------------------------------------------------

        if not args.skip_frontend:

            print_step(
                "Checking frontend runtime versions"
            )

            check_node_and_npm()

        # --------------------------------------------------------
        # CHECK-ONLY MODE
        # --------------------------------------------------------

        if args.check_only:

            print("\n" + "=" * 68)

            print_success(
                "Environment version checks completed. "
                "No files were changed."
            )

            print("=" * 68)

            return 0

        # --------------------------------------------------------
        # CREATE VIRTUAL ENVIRONMENT
        # --------------------------------------------------------

        python_executable = (
            create_virtual_environment(
                venv_directory
            )
        )

        # --------------------------------------------------------
        # INSTALL PYTHON PACKAGES
        # --------------------------------------------------------

        install_python_dependencies(
            python_executable,
            requirements_file,
        )

        # --------------------------------------------------------
        # INSTALL PLAYWRIGHT CHROMIUM
        # --------------------------------------------------------

        if not args.skip_browser:

            install_playwright_browser(
                python_executable
            )

        else:

            print_warning(
                "Playwright Chromium installation was skipped."
            )

        # --------------------------------------------------------
        # INSTALL FRONTEND PACKAGES
        # --------------------------------------------------------

        if not args.skip_frontend:

            install_frontend_dependencies(
                frontend_directory
            )

        else:

            print_warning(
                "Frontend dependency installation was skipped."
            )

        # --------------------------------------------------------
        # COMPLETION
        # --------------------------------------------------------

        print("\n" + "=" * 68)

        print_success(
            "SEO Auditor environment setup completed successfully."
        )

        print(
            f"Virtual environment: {venv_directory}"
        )

        print(
            "Next step: run the project's documented application launcher."
        )

        print("=" * 68)

        return 0

    except SetupError as exc:

        print(
            f"\n[ERROR] {exc}",
            file=sys.stderr,
        )

        print(
            "[ERROR] Setup did not complete. "
            "Correct the issue above and rerun the command.",
            file=sys.stderr,
        )

        return 1

    except KeyboardInterrupt:

        print(
            "\n[WARNING] Setup was interrupted by the user.",
            file=sys.stderr,
        )

        return 130


# ============================================================================
# ENTRY POINT
# ============================================================================

if __name__ == "__main__":
    raise SystemExit(main())
