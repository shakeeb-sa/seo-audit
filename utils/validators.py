
"""
SEO Auditor - Input and Data Validation Utilities

Responsibilities:
- Validate absolute HTTP and HTTPS URLs.
- Validate domain names and IP addresses.
- Detect malformed URLs, invalid ports and unsafe URL syntax.
- Validate filesystem paths and output directories.
- Validate strings, integers, floats, booleans and enumerated values.
- Validate collections of URLs and domains.
- Validate common crawler configuration values.
- Produce clear, actionable validation errors.

Design principles:
- Do not silently modify user input.
- Preserve original URLs.
- Separate URL validation from URL normalization.
- Reject unsupported URL schemes.
- Allow individual invalid records to be reported without
  unnecessarily aborting an entire crawl.

Uses Python's standard library.
"""

from __future__ import annotations

import ipaddress
import math
import re

from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit


# ============================================================
# CONSTANTS
# ============================================================

ALLOWED_URL_SCHEMES = frozenset({
    "http",
    "https",
})

DEFAULT_MAX_URL_LENGTH = 16_384

DEFAULT_MAX_STRING_LENGTH = 100_000

DEFAULT_MAX_DOMAIN_LENGTH = 253

DEFAULT_MAX_PORT = 65_535

MIN_PORT = 1

INVALID_PERCENT_ESCAPE = re.compile(
    r"%(?![0-9a-fA-F]{2})"
)

CONTROL_CHARACTERS = re.compile(
    r"[\x00-\x20\x7f]"
)

VALID_LABEL = re.compile(
    r"^[a-zA-Z0-9](?:[a-zA-Z0-9-]*[a-zA-Z0-9])?$"
)

VALID_SCHEME = re.compile(
    r"^[a-zA-Z][a-zA-Z0-9+.-]*$"
)


# ============================================================
# EXCEPTIONS
# ============================================================


class ValidationError(ValueError):
    """Base exception for SEO Auditor input validation failures."""


class URLValidationError(ValidationError):
    """Raised when a URL is malformed or unsupported."""


class DomainValidationError(ValidationError):
    """Raised when a domain name or IP address is invalid."""


class PathValidationError(ValidationError):
    """Raised when a filesystem path is invalid or inaccessible."""


# ============================================================
# GENERAL STRING VALIDATION
# ============================================================


def validate_string(
    value: Any,
    *,
    field_name: str = "value",
    required: bool = True,
    min_length: int = 0,
    max_length: int = DEFAULT_MAX_STRING_LENGTH,
    strip: bool = True,
) -> str:
    """
    Validate a string.

    Args:
        value: Input value.
        field_name: Name used in error messages.
        required: Whether an empty value is allowed.
        min_length: Minimum accepted length.
        max_length: Maximum accepted length.
        strip: Remove surrounding whitespace from the result.

    Returns:
        Validated string.
    """

    if not isinstance(value, str):
        raise ValidationError(
            f"{field_name} must be a string."
        )

    result = value.strip() if strip else value

    if required and not result:
        raise ValidationError(
            f"{field_name} cannot be empty."
        )

    if len(result) < min_length:
        raise ValidationError(
            f"{field_name} must contain at least "
            f"{min_length} characters."
        )

    if len(result) > max_length:
        raise ValidationError(
            f"{field_name} exceeds the maximum length "
            f"of {max_length} characters."
        )

    if "\x00" in result:
        raise ValidationError(
            f"{field_name} contains a null character."
        )

    return result


# ============================================================
# INTEGER VALIDATION
# ============================================================


def validate_integer(
    value: Any,
    *,
    field_name: str = "value",
    minimum: int | None = None,
    maximum: int | None = None,
) -> int:
    """Validate an integer without accepting booleans."""

    if isinstance(value, bool) or not isinstance(value, int):
        raise ValidationError(
            f"{field_name} must be an integer."
        )

    if minimum is not None and value < minimum:
        raise ValidationError(
            f"{field_name} must be at least {minimum}."
        )

    if maximum is not None and value > maximum:
        raise ValidationError(
            f"{field_name} cannot exceed {maximum}."
        )

    return value


# ============================================================
# FLOAT VALIDATION
# ============================================================


def validate_float(
    value: Any,
    *,
    field_name: str = "value",
    minimum: float | None = None,
    maximum: float | None = None,
) -> float:
    """Validate a finite numeric value."""

    if isinstance(value, bool) or not isinstance(
        value,
        (int, float),
    ):
        raise ValidationError(
            f"{field_name} must be a number."
        )

    result = float(value)

    if not math.isfinite(result):
        raise ValidationError(
            f"{field_name} must be a finite number."
        )

    if minimum is not None and result < minimum:
        raise ValidationError(
            f"{field_name} must be at least {minimum}."
        )

    if maximum is not None and result > maximum:
        raise ValidationError(
            f"{field_name} cannot exceed {maximum}."
        )

    return result


# ============================================================
# BOOLEAN VALIDATION
# ============================================================


def validate_boolean(
    value: Any,
    *,
    field_name: str = "value",
) -> bool:
    """Validate a strict boolean value."""

    if not isinstance(value, bool):
        raise ValidationError(
            f"{field_name} must be True or False."
        )

    return value


# ============================================================
# ENUMERATION VALIDATION
# ============================================================


def validate_choice(
    value: Any,
    choices: Iterable[str],
    *,
    field_name: str = "value",
    case_sensitive: bool = False,
) -> str:
    """
    Validate a value against an approved collection of choices.

    Returns the canonical choice from the supplied collection.
    """

    result = validate_string(
        value,
        field_name=field_name,
    )

    available = tuple(choices)

    if case_sensitive:
        if result not in available:
            raise ValidationError(
                f"Invalid {field_name}: {result!r}. "
                f"Allowed values: {', '.join(available)}."
            )

        return result

    lookup = {
        choice.casefold(): choice
        for choice in available
    }

    canonical = lookup.get(result.casefold())

    if canonical is None:
        raise ValidationError(
            f"Invalid {field_name}: {result!r}. "
            f"Allowed values: {', '.join(available)}."
        )

    return canonical


# ============================================================
# DOMAIN AND IP ADDRESS VALIDATION
# ============================================================


def validate_domain(
    value: Any,
    *,
    field_name: str = "domain",
) -> str:
    """
    Validate a hostname or IP address.

    Accepts:
    - example.com
    - sub.example.com
    - localhost
    - IPv4 addresses
    - IPv6 addresses

    Does not accept:
    - URL schemes
    - paths
    - ports
    - credentials
    """

    domain = validate_string(
        value,
        field_name=field_name,
        max_length=DEFAULT_MAX_DOMAIN_LENGTH,
    )

    if any(char in domain for char in "/?#@"):
        raise DomainValidationError(
            f"{field_name} must be a hostname or IP address, "
            "not a complete URL."
        )

    if domain.startswith("[") and domain.endswith("]"):
        domain = domain[1:-1]

    # --------------------------------------------------------
    # IP address validation
    # --------------------------------------------------------

    try:
        address = ipaddress.ip_address(domain)

        return address.compressed.lower()

    except ValueError:
        pass

    # --------------------------------------------------------
    # Hostname validation
    # --------------------------------------------------------

    if domain.endswith("."):
        domain = domain[:-1]

    if not domain:
        raise DomainValidationError(
            f"{field_name} cannot be empty."
        )

    try:
        ascii_domain = domain.encode("idna").decode("ascii")
    except UnicodeError as exc:
        raise DomainValidationError(
            f"{field_name} contains an invalid internationalized "
            "domain name."
        ) from exc

    ascii_domain = ascii_domain.lower()

    if len(ascii_domain) > DEFAULT_MAX_DOMAIN_LENGTH:
        raise DomainValidationError(
            f"{field_name} exceeds the maximum hostname length."
        )

    labels = ascii_domain.split(".")

    for label in labels:

        if not label:
            raise DomainValidationError(
                f"{field_name} contains an empty hostname label."
            )

        if len(label) > 63:
            raise DomainValidationError(
                f"{field_name} contains a hostname label "
                "longer than 63 characters."
            )

        if not VALID_LABEL.fullmatch(label):
            raise DomainValidationError(
                f"{field_name} contains an invalid hostname label: "
                f"{label!r}."
            )

    return ascii_domain


# ============================================================
# URL VALIDATION
# ============================================================


def validate_url(
    value: Any,
    *,
    field_name: str = "URL",
    allowed_schemes: Iterable[str] = ALLOWED_URL_SCHEMES,
    max_length: int = DEFAULT_MAX_URL_LENGTH,
    allow_fragment: bool = True,
    allow_query: bool = True,
    allow_credentials: bool = False,
) -> str:
    """
    Validate an absolute HTTP or HTTPS URL.

    This function validates URL syntax only.

    It does not:
    - Fetch the URL.
    - Follow redirects.
    - Resolve DNS.
    - Normalize query parameters.
    - Determine crawl scope.
    - Determine robots.txt permissions.

    Those responsibilities belong to crawler modules.

    Returns:
        The original URL string, without normalization.
    """

    url = validate_string(
        value,
        field_name=field_name,
        max_length=max_length,
    )

    # --------------------------------------------------------
    # Reject whitespace and control characters.
    # --------------------------------------------------------

    if CONTROL_CHARACTERS.search(url):
        raise URLValidationError(
            f"{field_name} contains whitespace or control characters."
        )

    # --------------------------------------------------------
    # Reject malformed percent escapes.
    # --------------------------------------------------------

    if INVALID_PERCENT_ESCAPE.search(url):
        raise URLValidationError(
            f"{field_name} contains an invalid percent escape."
        )

    # --------------------------------------------------------
    # Validate URL structure.
    # --------------------------------------------------------

    try:
        parsed = urlsplit(url)

    except ValueError as exc:
        raise URLValidationError(
            f"{field_name} has an invalid URL structure: {exc}"
        ) from exc

    # --------------------------------------------------------
    # Validate scheme.
    # --------------------------------------------------------

    scheme = parsed.scheme.lower()

    approved_schemes = {
        item.lower()
        for item in allowed_schemes
    }

    if not VALID_SCHEME.fullmatch(parsed.scheme):
        raise URLValidationError(
            f"{field_name} must contain a valid URL scheme."
        )

    if scheme not in approved_schemes:
        raise URLValidationError(
            f"{field_name} uses unsupported scheme "
            f"{parsed.scheme!r}. Allowed schemes: "
            f"{', '.join(sorted(approved_schemes))}."
        )

    # --------------------------------------------------------
    # Require an authority/hostname.
    # --------------------------------------------------------

    if not parsed.netloc or not parsed.hostname:
        raise URLValidationError(
            f"{field_name} must contain a hostname."
        )

    # --------------------------------------------------------
    # Reject embedded credentials by default.
    # --------------------------------------------------------

    if not allow_credentials and (
        parsed.username is not None
        or parsed.password is not None
    ):
        raise URLValidationError(
            f"{field_name} must not contain embedded credentials."
        )

    # --------------------------------------------------------
    # Validate hostname.
    # --------------------------------------------------------

    try:
        validate_domain(
            parsed.hostname,
            field_name=f"{field_name} hostname",
        )

    except DomainValidationError as exc:
        raise URLValidationError(str(exc)) from exc

    # --------------------------------------------------------
    # Validate port.
    # --------------------------------------------------------

    try:
        port = parsed.port

    except ValueError as exc:
        raise URLValidationError(
            f"{field_name} contains an invalid port."
        ) from exc

    if port is not None and not (
        MIN_PORT <= port <= DEFAULT_MAX_PORT
    ):
        raise URLValidationError(
            f"{field_name} port must be between "
            f"{MIN_PORT} and {DEFAULT_MAX_PORT}."
        )

    # --------------------------------------------------------
    # Validate query and fragment policies.
    # --------------------------------------------------------

    if not allow_query and parsed.query:
        raise URLValidationError(
            f"{field_name} must not contain a query string."
        )

    if not allow_fragment and parsed.fragment:
        raise URLValidationError(
            f"{field_name} must not contain a fragment."
        )

    return url


# ============================================================
# URL COLLECTION VALIDATION
# ============================================================


def validate_url_list(
    values: Any,
    *,
    field_name: str = "URLs",
    allow_invalid: bool = False,
) -> list[str] | tuple[list[str], list[dict[str, Any]]]:
    """
    Validate a collection of URLs.

    When allow_invalid=False:
        Raises an error on the first invalid URL.

    When allow_invalid=True:
        Returns valid URLs and detailed invalid-record diagnostics.

    The function does not silently discard invalid records.
    """

    if isinstance(values, (str, bytes)):
        raise ValidationError(
            f"{field_name} must be a collection of URLs, "
            "not a single string."
        )

    if not isinstance(values, Iterable):
        raise ValidationError(
            f"{field_name} must be iterable."
        )

    valid_urls: list[str] = []
    invalid_urls: list[dict[str, Any]] = []

    for index, value in enumerate(values):

        try:
            valid_urls.append(
                validate_url(
                    value,
                    field_name=f"{field_name}[{index}]",
                )
            )

        except ValidationError as exc:

            if not allow_invalid:
                raise

            invalid_urls.append({
                "index": index,
                "value": value,
                "error": str(exc),
            })

    if allow_invalid:
        return valid_urls, invalid_urls

    return valid_urls


# ============================================================
# DOMAIN COLLECTION VALIDATION
# ============================================================


def validate_domain_list(
    values: Any,
    *,
    field_name: str = "domains",
) -> list[str]:
    """Validate and normalize a collection of domain names."""

    if isinstance(values, (str, bytes)):
        raise ValidationError(
            f"{field_name} must be a collection, not a string."
        )

    if not isinstance(values, Iterable):
        raise ValidationError(
            f"{field_name} must be iterable."
        )

    result = []

    for index, value in enumerate(values):

        result.append(
            validate_domain(
                value,
                field_name=f"{field_name}[{index}]",
            )
        )

    return list(dict.fromkeys(result))


# ============================================================
# FILESYSTEM PATH VALIDATION
# ============================================================


def validate_path(
    value: Any,
    *,
    field_name: str = "path",
    must_exist: bool = False,
    must_be_file: bool = False,
    must_be_directory: bool = False,
    create_directory: bool = False,
) -> Path:
    """
    Validate a filesystem path.

    Supports Windows paths and normal pathlib paths.

    Directory creation is opt-in.

    A file and directory requirement cannot be requested together.
    """

    if must_be_file and must_be_directory:
        raise PathValidationError(
            "A path cannot be required to be both a file "
            "and a directory."
        )

    if not isinstance(value, (str, Path)):
        raise PathValidationError(
            f"{field_name} must be a string or Path."
        )

    raw_value = str(value)

    if not raw_value.strip():
        raise PathValidationError(
            f"{field_name} cannot be empty."
        )

    if "\x00" in raw_value:
        raise PathValidationError(
            f"{field_name} contains a null character."
        )

    try:
        path = Path(value).expanduser()

        if create_directory:
            if must_be_file:
                raise PathValidationError(
                    "Cannot create a directory when a file is required."
                )

            path.mkdir(
                parents=True,
                exist_ok=True,
            )

        if must_exist and not path.exists():
            raise PathValidationError(
                f"{field_name} does not exist: {path}"
            )

        if must_be_file and not path.is_file():
            raise PathValidationError(
                f"{field_name} must point to an existing file: {path}"
            )

        if must_be_directory and not path.is_dir():
            raise PathValidationError(
                f"{field_name} must point to a directory: {path}"
            )

        if path.exists() and not (
            path.is_file() or path.is_dir()
        ):
            raise PathValidationError(
                f"{field_name} is not a regular file or directory."
            )

        return path

    except PathValidationError:
        raise

    except (OSError, RuntimeError, ValueError) as exc:
        raise PathValidationError(
            f"Unable to validate {field_name}: {exc}"
        ) from exc


# ============================================================
# OUTPUT DIRECTORY VALIDATION
# ============================================================


def validate_output_directory(
    value: Any,
    *,
    field_name: str = "output directory",
    create: bool = False,
) -> Path:
    """
    Validate a writable output directory.

    Optionally creates the directory.

    Checks the directory's parent when it does not yet exist
    and creation has not been requested.
    """

    path = validate_path(
        value,
        field_name=field_name,
        create_directory=create,
    )

    if path.exists() and not path.is_dir():
        raise PathValidationError(
            f"{field_name} must be a directory."
        )

    if not path.exists():
        parent = path.parent

        if not parent.exists() or not parent.is_dir():
            raise PathValidationError(
                f"{field_name} cannot be created because its "
                f"parent directory does not exist: {parent}"
            )

    # Check permissions without creating a test file.
    import os

    if path.exists() and not os.access(path, os.W_OK):
        raise PathValidationError(
            f"{field_name} is not writable: {path}"
        )

    if not path.exists() and not os.access(path.parent, os.W_OK):
        raise PathValidationError(
            f"Parent directory is not writable: {path.parent}"
        )

    return path


# ============================================================
# FILE EXTENSION VALIDATION
# ============================================================


def validate_extension(
    value: Any,
    *,
    field_name: str = "extension",
    allowed_extensions: Iterable[str] | None = None,
) -> str:
    """Validate and normalize a file extension."""

    extension = validate_string(
        value,
        field_name=field_name,
        max_length=32,
    ).lower()

    if not extension.startswith("."):
        extension = f".{extension}"

    if "/" in extension or "\\" in extension:
        raise ValidationError(
            f"{field_name} must not contain directory separators."
        )

    if extension.count(".") != 1:
        raise ValidationError(
            f"{field_name} must be a simple file extension."
        )

    if allowed_extensions is not None:

        allowed = {
            item.lower()
            if item.startswith(".")
            else f".{item.lower()}"
            for item in allowed_extensions
        }

        if extension not in allowed:
            raise ValidationError(
                f"Unsupported {field_name}: {extension}. "
                f"Allowed values: {', '.join(sorted(allowed))}."
            )

    return extension


# ============================================================
# SETTINGS VALIDATION
# ============================================================


def validate_settings(
    settings: Any,
) -> Any:
    """
    Validate an SEO Auditor Settings object.

    The primary configuration validation is performed by
    config.settings.Settings using Pydantic.

    This helper provides a stable validation boundary for
    modules receiving configuration objects.

    Returns the original validated settings object.
    """

    if settings is None:
        raise ValidationError(
            "Application settings cannot be None."
        )

    if isinstance(settings, Mapping):
        required_fields = (
            "log_level",
            "max_urls",
            "max_depth",
            "max_concurrent_requests",
            "http_timeout_seconds",
            "robots_policy",
            "output_dir",
        )

        missing = [
            name
            for name in required_fields
            if name not in settings
        ]

        if missing:
            raise ValidationError(
                "Settings are missing required fields: "
                + ", ".join(missing)
            )

        values = settings

    else:
        if not hasattr(settings, "model_dump"):
            raise ValidationError(
                "Settings must be a validated Settings model "
                "or a mapping."
            )

        try:
            values = settings.model_dump()

        except Exception as exc:
            raise ValidationError(
                f"Unable to inspect application settings: {exc}"
            ) from exc

    # Validate critical settings at the module boundary.
    validate_choice(
        values.get("log_level"),
        (
            "DEBUG",
            "INFO",
            "WARNING",
            "ERROR",
            "CRITICAL",
        ),
        field_name="log_level",
    )

    validate_integer(
        values.get("max_urls"),
        field_name="max_urls",
        minimum=1,
    )

    validate_integer(
        values.get("max_depth"),
        field_name="max_depth",
        minimum=0,
    )

    validate_integer(
        values.get("max_concurrent_requests"),
        field_name="max_concurrent_requests",
        minimum=1,
    )

    validate_float(
        values.get("http_timeout_seconds"),
        field_name="http_timeout_seconds",
        minimum=0.001,
    )

    validate_choice(
        values.get("robots_policy"),
        ("respect", "ignore"),
        field_name="robots_policy",
    )

    validate_path(
        values.get("output_dir"),
        field_name="output_dir",
    )

    return settings


# ============================================================
# COMMON INPUT VALIDATION
# ============================================================


def validate_positive_integer(
    value: Any,
    *,
    field_name: str = "value",
    allow_zero: bool = False,
) -> int:
    """Validate positive integer values commonly used by the crawler."""

    return validate_integer(
        value,
        field_name=field_name,
        minimum=0 if allow_zero else 1,
    )


def validate_non_negative_float(
    value: Any,
    *,
    field_name: str = "value",
) -> float:
    """Validate a finite non-negative numeric value."""

    return validate_float(
        value,
        field_name=field_name,
        minimum=0,
    )


def validate_http_status(
    value: Any,
    *,
    field_name: str = "HTTP status",
) -> int:
    """Validate an HTTP status code."""

    return validate_integer(
        value,
        field_name=field_name,
        minimum=100,
        maximum=599,
    )


# ============================================================
# PUBLIC EXPORTS
# ============================================================


__all__ = [
    "ValidationError",
    "URLValidationError",
    "DomainValidationError",
    "PathValidationError",
    "validate_string",
    "validate_integer",
    "validate_float",
    "validate_boolean",
    "validate_choice",
    "validate_domain",
    "validate_url",
    "validate_url_list",
    "validate_domain_list",
    "validate_path",
    "validate_output_directory",
    "validate_extension",
    "validate_settings",
    "validate_positive_integer",
    "validate_non_negative_float",
    "validate_http_status",
]
