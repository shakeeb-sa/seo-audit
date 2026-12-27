
"""
SEO Auditor - Google Analytics 4 Integration.

Provides an optional, explicitly enabled integration with the
Google Analytics Data API (GA4).

Responsibilities:
- Execute GA4 runReport requests.
- Support configurable dimensions and metrics.
- Support explicit date ranges.
- Extract landing-page and traffic reports.
- Normalize GA4 response rows and totals.
- Handle API, authentication and transport errors.
- Apply request timeouts and response-size limits.
- Support injected transports for offline testing.

Security and architecture:
- Disabled by default.
- No authentication flow is implemented here.
- Access tokens must be explicitly supplied by the caller.
- Access tokens are never persisted by this module.
- No network request occurs during import or initialization.
- No automatic retries or background requests.
- No credentials are written to disk.
- Normal SEO auditing does not require this integration.

Python standard library only.
"""

from __future__ import annotations

import json
import re

from datetime import date
from typing import Any, Callable, Mapping, Sequence
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


# ============================================================
# CONSTANTS
# ============================================================

GA4_API_BASE_URL = (
    "https://analyticsdata.googleapis.com/v1beta"
)

DEFAULT_TIMEOUT = 30.0

DEFAULT_LIMIT = 10_000

MAX_LIMIT = 250_000

MAX_RESPONSE_BYTES = 10 * 1024 * 1024

MAX_DIMENSIONS = 9

MAX_METRICS = 10

MAX_DATE_RANGES = 4

MAX_ERROR_MESSAGE_LENGTH = 500

MAX_PROPERTY_ID_LENGTH = 30

PROPERTY_ID_PATTERN = re.compile(
    r"^\d{1,30}$"
)

FIELD_NAME_PATTERN = re.compile(
    r"^[A-Za-z][A-Za-z0-9_]*$"
)

RELATIVE_DATE_PATTERN = re.compile(
    r"^(?:today|yesterday|\d+daysAgo)$",
)

CURRENCY_PATTERN = re.compile(
    r"^[A-Z]{3}$"
)


# ============================================================
# EXCEPTIONS
# ============================================================

class AnalyticsError(Exception):
    """Base exception for Analytics integration errors."""


class AnalyticsConfigurationError(AnalyticsError):
    """Raised when Analytics configuration is invalid."""


class AnalyticsDisabledError(AnalyticsError):
    """Raised when the integration has not been explicitly enabled."""


class AnalyticsAuthenticationError(AnalyticsError):
    """Raised when GA4 rejects the supplied credentials."""


class AnalyticsAPIError(AnalyticsError):
    """Raised when the GA4 API returns an unsuccessful response."""

    def __init__(
        self,
        message: str,
        status_code: int | None = None,
    ) -> None:

        self.status_code = status_code

        super().__init__(
            message
        )


class AnalyticsTransportError(AnalyticsError):
    """Raised when an Analytics API request cannot be completed."""


class AnalyticsResponseError(AnalyticsError):
    """Raised when the GA4 response is invalid or malformed."""


# ============================================================
# VALIDATION HELPERS
# ============================================================

def _validate_property_id(
    property_id: str,
) -> str:
    """Validate and normalize a GA4 property ID."""

    if not isinstance(property_id, str):

        raise AnalyticsConfigurationError(
            "GA4 property ID must be a string."
        )

    value = property_id.strip()

    if value.startswith("properties/"):

        value = value.removeprefix(
            "properties/"
        )

    if len(value) > MAX_PROPERTY_ID_LENGTH:

        raise AnalyticsConfigurationError(
            "GA4 property ID exceeds the allowed length."
        )

    if not PROPERTY_ID_PATTERN.fullmatch(value):

        raise AnalyticsConfigurationError(
            "GA4 property ID must contain only numeric digits."
        )

    return value


def _validate_field_names(
    values: Sequence[str] | None,
    field_type: str,
    maximum: int,
    *,
    required: bool = False,
) -> list[str]:
    """Validate GA4 dimension or metric names."""

    if values is None:
        values = []

    if isinstance(values, str):

        raise AnalyticsConfigurationError(
            f"{field_type} must be a sequence of names, not a string."
        )

    if not isinstance(values, (list, tuple)):

        raise AnalyticsConfigurationError(
            f"{field_type} must be a list or tuple."
        )

    if required and not values:

        raise AnalyticsConfigurationError(
            f"At least one {field_type[:-1].lower()} is required."
        )

    if len(values) > maximum:

        raise AnalyticsConfigurationError(
            f"A maximum of {maximum} {field_type.lower()} is allowed."
        )

    result = []

    seen = set()

    for value in values:

        if not isinstance(value, str):

            raise AnalyticsConfigurationError(
                f"Every {field_type[:-1].lower()} must be a string."
            )

        name = value.strip()

        if not FIELD_NAME_PATTERN.fullmatch(name):

            raise AnalyticsConfigurationError(
                f"Invalid GA4 {field_type[:-1].lower()} name: {name!r}."
            )

        if name in seen:

            raise AnalyticsConfigurationError(
                f"Duplicate GA4 {field_type[:-1].lower()}: {name}."
            )

        seen.add(name)
        result.append(name)

    return result


def _validate_date(
    value: str,
    field_name: str,
) -> str:
    """Validate absolute or supported GA4 relative date expressions."""

    if not isinstance(value, str):

        raise AnalyticsConfigurationError(
            f"{field_name} must be a string."
        )

    value = value.strip()

    if RELATIVE_DATE_PATTERN.fullmatch(value):
        return value

    try:

        date.fromisoformat(
            value
        )

    except ValueError as exc:

        raise AnalyticsConfigurationError(
            f"{field_name} must be YYYY-MM-DD, today, yesterday "
            "or a GA4 relative date such as 30daysAgo."
        ) from exc

    return value


def _validate_date_range(
    start_date: str,
    end_date: str,
) -> tuple[str, str]:
    """Validate a GA4 reporting date range."""

    start = _validate_date(
        start_date,
        "start_date",
    )

    end = _validate_date(
        end_date,
        "end_date",
    )

    absolute_start = None
    absolute_end = None

    if not RELATIVE_DATE_PATTERN.fullmatch(start):

        absolute_start = date.fromisoformat(
            start
        )

    if not RELATIVE_DATE_PATTERN.fullmatch(end):

        absolute_end = date.fromisoformat(
            end
        )

    if (
        absolute_start is not None
        and absolute_end is not None
        and absolute_start > absolute_end
    ):

        raise AnalyticsConfigurationError(
            "start_date cannot be later than end_date."
        )

    return (
        start,
        end,
    )


def _validate_timeout(
    timeout: float,
) -> float:
    """Validate the network request timeout."""

    if isinstance(timeout, bool) or not isinstance(
        timeout,
        (int, float),
    ):

        raise AnalyticsConfigurationError(
            "timeout must be a positive number."
        )

    if timeout <= 0 or timeout > 300:

        raise AnalyticsConfigurationError(
            "timeout must be greater than zero and no more than 300 seconds."
        )

    return float(timeout)


def _validate_limit(
    limit: int,
) -> int:
    """Validate the maximum number of GA4 rows."""

    if isinstance(limit, bool) or not isinstance(limit, int):

        raise AnalyticsConfigurationError(
            "limit must be an integer."
        )

    if not 1 <= limit <= MAX_LIMIT:

        raise AnalyticsConfigurationError(
            f"limit must be between 1 and {MAX_LIMIT}."
        )

    return limit


def _validate_offset(
    offset: int,
) -> int:
    """Validate the GA4 row offset."""

    if isinstance(offset, bool) or not isinstance(offset, int):

        raise AnalyticsConfigurationError(
            "offset must be a non-negative integer."
        )

    if not 0 <= offset <= 2_147_483_647:

        raise AnalyticsConfigurationError(
            "offset is outside the supported range."
        )

    return offset


def _validate_currency(
    currency_code: str | None,
) -> str | None:
    """Validate an optional reporting currency."""

    if currency_code is None:
        return None

    if not isinstance(currency_code, str):

        raise AnalyticsConfigurationError(
            "currency_code must be a string."
        )

    value = currency_code.strip().upper()

    if not CURRENCY_PATTERN.fullmatch(value):

        raise AnalyticsConfigurationError(
            "currency_code must be a three-letter currency code."
        )

    return value


# ============================================================
# RESPONSE HELPERS
# ============================================================

def _safe_error_message(
    message: Any,
    access_token: str | None = None,
) -> str:
    """Normalize an API error without exposing credentials."""

    if not isinstance(message, str):

        message = "The Analytics API returned an unspecified error."

    message = " ".join(
        message.split()
    ).strip()

    if access_token:

        message = message.replace(
            access_token,
            "[REDACTED]",
        )

    if not message:

        message = "The Analytics API returned an unspecified error."

    return message[
        :MAX_ERROR_MESSAGE_LENGTH
    ]


def _extract_api_error(
    body: bytes,
    access_token: str | None = None,
) -> str:
    """Extract a safe error message from a Google API response."""

    try:

        parsed = json.loads(
            body.decode(
                "utf-8",
                errors="replace",
            )
        )

    except (
        json.JSONDecodeError,
        TypeError,
        ValueError,
    ):

        return "The Analytics API returned an unreadable error response."

    if not isinstance(parsed, dict):

        return "The Analytics API returned an invalid error response."

    error = parsed.get(
        "error",
        {},
    )

    if isinstance(error, dict):

        return _safe_error_message(
            error.get("message"),
            access_token,
        )

    return "The Analytics API returned an unspecified error."


# ============================================================
# DEFAULT HTTP TRANSPORT
# ============================================================

def _http_transport(
    url: str,
    headers: dict[str, str],
    payload: bytes,
    timeout: float,
) -> Mapping[str, Any]:
    """
    Send an explicitly requested GA4 API request.

    This function is called only when run_report() is invoked
    on an enabled AnalyticsClient.
    """

    request = Request(
        url=url,
        data=payload,
        headers=headers,
        method="POST",
    )

    try:

        with urlopen(
            request,
            timeout=timeout,
        ) as response:

            body = response.read(
                MAX_RESPONSE_BYTES + 1
            )

            if len(body) > MAX_RESPONSE_BYTES:

                raise AnalyticsResponseError(
                    "Analytics API response exceeded the configured size limit."
                )

            try:

                parsed = json.loads(
                    body.decode("utf-8")
                )

            except (
                json.JSONDecodeError,
                UnicodeDecodeError,
            ) as exc:

                raise AnalyticsResponseError(
                    "Analytics API returned invalid JSON."
                ) from exc

            if not isinstance(parsed, dict):

                raise AnalyticsResponseError(
                    "Analytics API returned an unexpected response structure."
                )

            return parsed

    except HTTPError as exc:

        body = exc.read(
            MAX_RESPONSE_BYTES
        )

        message = _extract_api_error(
            body
        )

        if exc.code in {
            401,
            403,
        }:

            raise AnalyticsAuthenticationError(
                f"Google Analytics authentication or permission failure "
                f"(HTTP {exc.code}): {message}"
            ) from exc

        raise AnalyticsAPIError(
            f"Google Analytics API request failed: {message}",
            status_code=exc.code,
        ) from exc

    except URLError as exc:

        raise AnalyticsTransportError(
            "Could not connect to the Google Analytics Data API."
        ) from exc

    except TimeoutError as exc:

        raise AnalyticsTransportError(
            "Google Analytics API request timed out."
        ) from exc


# ============================================================
# RESPONSE NORMALIZATION
# ============================================================

def _normalize_headers(
    response: Mapping[str, Any],
    key: str,
) -> list[str]:
    """Extract ordered header names from a GA4 response."""

    raw_headers = response.get(
        key,
        [],
    )

    if not isinstance(raw_headers, list):

        raise AnalyticsResponseError(
            f"GA4 response field {key!r} must be a list."
        )

    result = []

    for item in raw_headers:

        if not isinstance(item, dict):

            raise AnalyticsResponseError(
                f"GA4 response contains an invalid {key} entry."
            )

        name = item.get(
            "name"
        )

        if not isinstance(name, str):

            raise AnalyticsResponseError(
                f"GA4 response contains a header without a valid name."
            )

        result.append(name)

    return result


def _normalize_value_list(
    value: Any,
    expected_length: int,
    field_name: str,
) -> list[str | None]:
    """Normalize dimensionValues or metricValues."""

    if not isinstance(value, list):

        raise AnalyticsResponseError(
            f"GA4 response field {field_name!r} must be a list."
        )

    if len(value) != expected_length:

        raise AnalyticsResponseError(
            f"GA4 response field {field_name!r} does not match its headers."
        )

    result = []

    for item in value:

        if not isinstance(item, dict):

            raise AnalyticsResponseError(
                f"GA4 response contains an invalid value in {field_name!r}."
            )

        raw_value = item.get(
            "value"
        )

        if raw_value is None:
            result.append(None)

        elif isinstance(raw_value, (str, int, float, bool)):

            result.append(
                str(raw_value)
            )

        else:

            raise AnalyticsResponseError(
                f"GA4 response contains an unsupported value in {field_name!r}."
            )

    return result


def _normalize_rows(
    response: Mapping[str, Any],
    dimensions: list[str],
    metrics: list[str],
) -> list[dict[str, Any]]:
    """Convert GA4 rows into named dimension and metric dictionaries."""

    raw_rows = response.get(
        "rows",
        [],
    )

    if not isinstance(raw_rows, list):

        raise AnalyticsResponseError(
            "GA4 response rows must be a list."
        )

    rows = []

    for index, row in enumerate(raw_rows):

        if not isinstance(row, dict):

            raise AnalyticsResponseError(
                f"GA4 response row {index} is invalid."
            )

        dimension_values = _normalize_value_list(
            row.get(
                "dimensionValues",
                [],
            ),
            len(dimensions),
            "dimensionValues",
        )

        metric_values = _normalize_value_list(
            row.get(
                "metricValues",
                [],
            ),
            len(metrics),
            "metricValues",
        )

        rows.append(
            {
                "dimensions": dict(
                    zip(
                        dimensions,
                        dimension_values,
                    )
                ),
                "metrics": dict(
                    zip(
                        metrics,
                        metric_values,
                    )
                ),
            }
        )

    return rows


def _normalize_totals(
    response: Mapping[str, Any],
    metrics: list[str],
    field_name: str,
) -> list[dict[str, str | None]]:
    """Normalize totals, maximums or minimums from GA4."""

    raw_values = response.get(
        field_name,
        [],
    )

    if not isinstance(raw_values, list):

        raise AnalyticsResponseError(
            f"GA4 response field {field_name!r} must be a list."
        )

    results = []

    for item in raw_values:

        if not isinstance(item, dict):

            raise AnalyticsResponseError(
                f"GA4 response contains an invalid {field_name!r} entry."
            )

        values = _normalize_value_list(
            item.get(
                "metricValues",
                [],
            ),
            len(metrics),
            f"{field_name}.metricValues",
        )

        results.append(
            dict(
                zip(
                    metrics,
                    values,
                )
            )
        )

    return results


# ============================================================
# ANALYTICS CLIENT
# ============================================================

class AnalyticsClient:
    """
    Optional Google Analytics 4 Data API client.

    The integration is disabled by default.

    Example:

        client = AnalyticsClient(
            property_id="123456789",
            enabled=True,
        )

        report = client.run_report(
            access_token=access_token,
            dimensions=["date", "pagePath"],
            metrics=["sessions", "totalUsers"],
            start_date="30daysAgo",
            end_date="yesterday",
        )

    The access token must be supplied explicitly by the caller.

    No token is stored in the client.
    """

    def __init__(
        self,
        property_id: str,
        *,
        enabled: bool = False,
        timeout: float = DEFAULT_TIMEOUT,
        transport: Callable[..., Mapping[str, Any]] | None = None,
    ) -> None:
        """Initialize the Analytics client without making a request."""

        self.property_id = _validate_property_id(
            property_id
        )

        if not isinstance(enabled, bool):

            raise AnalyticsConfigurationError(
                "enabled must be a boolean."
            )

        self.enabled = enabled

        self.timeout = _validate_timeout(
            timeout
        )

        if transport is not None and not callable(transport):

            raise AnalyticsConfigurationError(
                "transport must be callable."
            )

        self._transport = (
            transport
            if transport is not None
            else _http_transport
        )

    # --------------------------------------------------------
    # CONFIGURATION
    # --------------------------------------------------------

    def enable(self) -> None:
        """Explicitly enable external Analytics requests."""

        self.enabled = True

    def disable(self) -> None:
        """Disable external Analytics requests."""

        self.enabled = False

    @property
    def is_enabled(self) -> bool:
        """Return the current integration-enabled state."""

        return self.enabled

    # --------------------------------------------------------
    # REPORT REQUEST
    # --------------------------------------------------------

    def run_report(
        self,
        *,
        access_token: str,
        dimensions: Sequence[str] | None,
        metrics: Sequence[str],
        start_date: str,
        end_date: str,
        limit: int = DEFAULT_LIMIT,
        offset: int = 0,
        currency_code: str | None = None,
        keep_empty_rows: bool = False,
        return_property_quota: bool = False,
    ) -> dict[str, Any]:
        """
        Execute a GA4 runReport request.

        External network communication occurs only when:
        - The integration is explicitly enabled.
        - The caller supplies an access token.
        - The caller invokes this method.

        Returns normalized report data.
        """

        if not self.enabled:

            raise AnalyticsDisabledError(
                "Google Analytics integration is disabled. "
                "Explicitly enable it before requesting external data."
            )

        if not isinstance(access_token, str) or not access_token.strip():

            raise AnalyticsConfigurationError(
                "A valid Google access token must be supplied."
            )

        token = access_token.strip()

        if "\r" in token or "\n" in token:

            raise AnalyticsConfigurationError(
                "Access token contains invalid header characters."
            )

        normalized_dimensions = _validate_field_names(
            dimensions,
            "dimensions",
            MAX_DIMENSIONS,
        )

        normalized_metrics = _validate_field_names(
            metrics,
            "metrics",
            MAX_METRICS,
            required=True,
        )

        normalized_start, normalized_end = _validate_date_range(
            start_date,
            end_date,
        )

        normalized_limit = _validate_limit(
            limit
        )

        normalized_offset = _validate_offset(
            offset
        )

        normalized_currency = _validate_currency(
            currency_code
        )

        if not isinstance(keep_empty_rows, bool):

            raise AnalyticsConfigurationError(
                "keep_empty_rows must be a boolean."
            )

        if not isinstance(return_property_quota, bool):

            raise AnalyticsConfigurationError(
                "return_property_quota must be a boolean."
            )

        # ----------------------------------------------------
        # BUILD REQUEST
        # ----------------------------------------------------

        payload: dict[str, Any] = {
            "dateRanges": [
                {
                    "startDate": normalized_start,
                    "endDate": normalized_end,
                }
            ],
            "metrics": [
                {
                    "name": name,
                }
                for name in normalized_metrics
            ],
            "limit": str(
                normalized_limit
            ),
            "offset": str(
                normalized_offset
            ),
            "keepEmptyRows": keep_empty_rows,
            "returnPropertyQuota": return_property_quota,
        }

        if normalized_dimensions:

            payload["dimensions"] = [
                {
                    "name": name,
                }
                for name in normalized_dimensions
            ]

        if normalized_currency:

            payload["currencyCode"] = normalized_currency

        url = (
            f"{GA4_API_BASE_URL}/properties/"
            f"{self.property_id}:runReport"
        )

        headers = {
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
            "Accept": "application/json",
        }

        encoded_payload = json.dumps(
            payload,
            separators=(",", ":"),
        ).encode("utf-8")

        # ----------------------------------------------------
        # EXECUTE REQUEST
        # ----------------------------------------------------

        try:

            response = self._transport(
                url,
                headers,
                encoded_payload,
                self.timeout,
            )

        except AnalyticsError:

            raise

        except Exception as exc:

            raise AnalyticsTransportError(
                "Google Analytics transport failed: "
                f"{type(exc).__name__}."
            ) from exc

        if not isinstance(response, Mapping):

            raise AnalyticsResponseError(
                "Google Analytics transport returned an invalid response."
            )

        # ----------------------------------------------------
        # NORMALIZE RESPONSE
        # ----------------------------------------------------

        dimension_headers = _normalize_headers(
            response,
            "dimensionHeaders",
        )

        metric_headers = _normalize_headers(
            response,
            "metricHeaders",
        )

        if dimension_headers != normalized_dimensions:

            raise AnalyticsResponseError(
                "GA4 dimension headers do not match the requested dimensions."
            )

        if metric_headers != normalized_metrics:

            raise AnalyticsResponseError(
                "GA4 metric headers do not match the requested metrics."
            )

        rows = _normalize_rows(
            response,
            dimension_headers,
            metric_headers,
        )

        totals = _normalize_totals(
            response,
            metric_headers,
            "totals",
        )

        maximums = _normalize_totals(
            response,
            metric_headers,
            "maximums",
        )

        minimums = _normalize_totals(
            response,
            metric_headers,
            "minimums",
        )

        raw_row_count = response.get(
            "rowCount",
            len(rows),
        )

        if isinstance(raw_row_count, bool) or not isinstance(
            raw_row_count,
            int,
        ):

            raise AnalyticsResponseError(
                "GA4 response contains an invalid rowCount."
            )

        if raw_row_count < 0:

            raise AnalyticsResponseError(
                "GA4 response rowCount cannot be negative."
            )

        metadata = response.get(
            "metadata"
        )

        if metadata is not None and not isinstance(metadata, dict):

            raise AnalyticsResponseError(
                "GA4 response metadata must be an object."
            )

        property_quota = response.get(
            "propertyQuota"
        )

        if (
            property_quota is not None
            and not isinstance(property_quota, dict)
        ):

            raise AnalyticsResponseError(
                "GA4 response propertyQuota must be an object."
            )

        return {
            "provider": "google_analytics_4",
            "api": "analyticsdata.googleapis.com",
            "property_id": self.property_id,
            "date_range": {
                "start_date": normalized_start,
                "end_date": normalized_end,
            },
            "dimensions": dimension_headers,
            "metrics": metric_headers,
            "row_count": raw_row_count,
            "returned_rows": len(rows),
            "limit": normalized_limit,
            "offset": normalized_offset,
            "rows": rows,
            "totals": totals,
            "maximums": maximums,
            "minimums": minimums,
            "metadata": metadata or {},
            "property_quota": property_quota,
        }

    # --------------------------------------------------------
    # LANDING PAGE REPORT
    # --------------------------------------------------------

    def get_landing_page_report(
        self,
        *,
        access_token: str,
        start_date: str,
        end_date: str,
        limit: int = DEFAULT_LIMIT,
        offset: int = 0,
    ) -> dict[str, Any]:
        """
        Retrieve a GA4 landing-page report.

        Uses the GA4 landingPagePlusQueryString dimension.
        """

        return self.run_report(
            access_token=access_token,
            dimensions=[
                "landingPagePlusQueryString",
            ],
            metrics=[
                "sessions",
                "totalUsers",
                "newUsers",
                "engagedSessions",
                "bounceRate",
                "engagementRate",
                "averageSessionDuration",
                "conversions",
            ],
            start_date=start_date,
            end_date=end_date,
            limit=limit,
            offset=offset,
        )

    # --------------------------------------------------------
    # TRAFFIC ACQUISITION REPORT
    # --------------------------------------------------------

    def get_traffic_report(
        self,
        *,
        access_token: str,
        start_date: str,
        end_date: str,
        limit: int = DEFAULT_LIMIT,
        offset: int = 0,
    ) -> dict[str, Any]:
        """
        Retrieve a GA4 traffic acquisition report.

        Reports session source, medium and campaign performance.
        """

        return self.run_report(
            access_token=access_token,
            dimensions=[
                "sessionSource",
                "sessionMedium",
                "sessionCampaignName",
            ],
            metrics=[
                "sessions",
                "totalUsers",
                "newUsers",
                "engagedSessions",
                "engagementRate",
                "bounceRate",
                "conversions",
            ],
            start_date=start_date,
            end_date=end_date,
            limit=limit,
            offset=offset,
        )


# ============================================================
# CONVENIENCE FUNCTIONS
# ============================================================

def create_analytics_client(
    property_id: str,
    *,
    enabled: bool = False,
    timeout: float = DEFAULT_TIMEOUT,
    transport: Callable[..., Mapping[str, Any]] | None = None,
) -> AnalyticsClient:
    """Create a GA4 client without performing network requests."""

    return AnalyticsClient(
        property_id=property_id,
        enabled=enabled,
        timeout=timeout,
        transport=transport,
    )


def get_analytics_report(
    *,
    property_id: str,
    access_token: str,
    dimensions: Sequence[str] | None,
    metrics: Sequence[str],
    start_date: str,
    end_date: str,
    enabled: bool = False,
    limit: int = DEFAULT_LIMIT,
    offset: int = 0,
    transport: Callable[..., Mapping[str, Any]] | None = None,
) -> dict[str, Any]:
    """Convenience function for a single explicitly enabled GA4 report."""

    client = create_analytics_client(
        property_id,
        enabled=enabled,
        transport=transport,
    )

    return client.run_report(
        access_token=access_token,
        dimensions=dimensions,
        metrics=metrics,
        start_date=start_date,
        end_date=end_date,
        limit=limit,
        offset=offset,
    )


# ============================================================
# PUBLIC EXPORTS
# ============================================================

__all__ = [
    "GA4_API_BASE_URL",
    "DEFAULT_TIMEOUT",
    "DEFAULT_LIMIT",
    "MAX_LIMIT",
    "AnalyticsError",
    "AnalyticsConfigurationError",
    "AnalyticsDisabledError",
    "AnalyticsAuthenticationError",
    "AnalyticsAPIError",
    "AnalyticsTransportError",
    "AnalyticsResponseError",
    "AnalyticsClient",
    "create_analytics_client",
    "get_analytics_report",
]
