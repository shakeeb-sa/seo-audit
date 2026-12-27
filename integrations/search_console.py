
"""
SEO Auditor - Google Search Console Integration.

Optional, explicitly enabled, read-only access to the Google Search Console
Search Analytics API.

Responsibilities:
- Retrieve search query performance.
- Retrieve page performance.
- Retrieve page and query combinations.
- Extract clicks, impressions, CTR and average position.
- Support date, country, device and search appearance dimensions.
- Support search types and aggregation options.
- Support pagination and dimension filters.
- Normalize API responses.
- Handle authentication, API and transport errors.

Security:
- Disabled by default.
- No network requests during import or initialization.
- Access tokens are explicitly supplied by the caller.
- Access tokens are never persisted.
- No Google credentials are stored.
- No automatic background requests.
- No automatic retries.

Python standard library only.
"""

from __future__ import annotations

import json
import re

from datetime import date
from typing import Any, Callable, Mapping, Sequence
from urllib.error import HTTPError, URLError
from urllib.parse import quote
from urllib.parse import urlsplit
from urllib.request import Request, urlopen


# ============================================================
# CONSTANTS
# ============================================================

SEARCH_CONSOLE_API_BASE_URL = (
    "https://www.googleapis.com/webmasters/v3"
)

DEFAULT_TIMEOUT = 30.0

DEFAULT_ROW_LIMIT = 1000

MAX_ROW_LIMIT = 25_000

MAX_RESPONSE_BYTES = 10 * 1024 * 1024

MAX_TOKEN_LENGTH = 16_384

MAX_FILTER_GROUPS = 20

MAX_FILTERS_PER_GROUP = 20

MAX_DIMENSIONS = 6

MAX_ERROR_MESSAGE_LENGTH = 500

SUPPORTED_DIMENSIONS = frozenset({
    "query",
    "page",
    "country",
    "device",
    "searchAppearance",
    "date",
})

SUPPORTED_SEARCH_TYPES = frozenset({
    "web",
    "image",
    "video",
    "news",
    "discover",
    "googleNews",
})

SUPPORTED_AGGREGATION_TYPES = frozenset({
    "auto",
    "byPage",
    "byProperty",
})

SUPPORTED_DATA_STATES = frozenset({
    "all",
    "final",
})

SUPPORTED_FILTER_OPERATORS = frozenset({
    "equals",
    "notEquals",
    "contains",
    "notContains",
    "includingRegex",
    "excludingRegex",
})

SUPPORTED_FILTER_DIMENSIONS = frozenset({
    "query",
    "page",
    "country",
    "device",
    "searchAppearance",
})

DATE_PATTERN = re.compile(
    r"^\d{4}-\d{2}-\d{2}$"
)


# ============================================================
# EXCEPTIONS
# ============================================================

class SearchConsoleError(Exception):
    """Base exception for Search Console integration errors."""


class SearchConsoleConfigurationError(SearchConsoleError):
    """Raised when request configuration is invalid."""


class SearchConsoleDisabledError(SearchConsoleError):
    """Raised when the optional integration is disabled."""


class SearchConsoleAuthenticationError(SearchConsoleError):
    """Raised when Google rejects authentication or permissions."""


class SearchConsoleAPIError(SearchConsoleError):
    """Raised when the Search Console API returns an unsuccessful response."""

    def __init__(
        self,
        message: str,
        status_code: int | None = None,
    ) -> None:

        self.status_code = status_code

        super().__init__(
            message
        )


class SearchConsoleTransportError(SearchConsoleError):
    """Raised when the API request cannot be completed."""


class SearchConsoleResponseError(SearchConsoleError):
    """Raised when the API response is malformed."""


# ============================================================
# VALIDATION HELPERS
# ============================================================

def _validate_site_url(
    site_url: str,
) -> str:
    """Validate a Search Console URL-prefix or sc-domain property."""

    if not isinstance(site_url, str):

        raise SearchConsoleConfigurationError(
            "site_url must be a string."
        )

    value = site_url.strip()

    if (
        not value
        or len(value) > 2048
        or "\r" in value
        or "\n" in value
    ):

        raise SearchConsoleConfigurationError(
            "site_url is empty, too long or malformed."
        )

    if value.startswith("sc-domain:"):

        domain = value[len("sc-domain:"):].strip()

        if (
            not domain
            or "/" in domain
            or "?" in domain
            or "#" in domain
            or "@" in domain
        ):

            raise SearchConsoleConfigurationError(
                "Invalid Search Console domain property."
            )

        try:

            parsed = urlsplit(
                "//" + domain
            )

            if (
                not parsed.hostname
                or parsed.port is not None
                or parsed.username
                or parsed.password
            ):

                raise ValueError(
                    "invalid domain"
                )

        except ValueError as exc:

            raise SearchConsoleConfigurationError(
                "Invalid Search Console domain property."
            ) from exc

        return "sc-domain:" + domain.casefold()

    try:

        parsed = urlsplit(value)

        _ = parsed.port

    except ValueError as exc:

        raise SearchConsoleConfigurationError(
            "site_url is malformed."
        ) from exc

    if (
        parsed.scheme not in {
            "http",
            "https",
        }
        or not parsed.hostname
    ):

        raise SearchConsoleConfigurationError(
            "URL-prefix property must use HTTP or HTTPS "
            "and include a host."
        )

    if (
        parsed.username
        or parsed.password
        or parsed.query
        or parsed.fragment
    ):

        raise SearchConsoleConfigurationError(
            "site_url cannot contain credentials, a query or a fragment."
        )

    return value


def _validate_date(
    value: str,
    field_name: str,
) -> str:
    """Validate a YYYY-MM-DD calendar date."""

    if (
        not isinstance(value, str)
        or not DATE_PATTERN.fullmatch(value.strip())
    ):

        raise SearchConsoleConfigurationError(
            f"{field_name} must use YYYY-MM-DD format."
        )

    normalized = value.strip()

    try:

        date.fromisoformat(
            normalized
        )

    except ValueError as exc:

        raise SearchConsoleConfigurationError(
            f"{field_name} is not a valid calendar date."
        ) from exc

    return normalized


def _validate_timeout(
    timeout: float,
) -> float:
    """Validate the network timeout."""

    if (
        isinstance(timeout, bool)
        or not isinstance(timeout, (int, float))
        or not 0 < timeout <= 300
    ):

        raise SearchConsoleConfigurationError(
            "timeout must be greater than zero and "
            "no more than 300 seconds."
        )

    return float(timeout)


def _validate_integer(
    value: int,
    name: str,
    minimum: int,
    maximum: int,
) -> int:
    """Validate an integer request parameter."""

    if (
        isinstance(value, bool)
        or not isinstance(value, int)
        or not minimum <= value <= maximum
    ):

        raise SearchConsoleConfigurationError(
            f"{name} must be an integer between "
            f"{minimum} and {maximum}."
        )

    return value


def _validate_dimensions(
    dimensions: Sequence[str] | None,
) -> list[str]:
    """Validate Search Console reporting dimensions."""

    if dimensions is None:
        return []

    if (
        isinstance(dimensions, str)
        or not isinstance(dimensions, (list, tuple))
    ):

        raise SearchConsoleConfigurationError(
            "dimensions must be a list or tuple of dimension names."
        )

    if len(dimensions) > MAX_DIMENSIONS:

        raise SearchConsoleConfigurationError(
            f"A maximum of {MAX_DIMENSIONS} dimensions is allowed."
        )

    result = []

    seen = set()

    for dimension in dimensions:

        if (
            not isinstance(dimension, str)
            or dimension not in SUPPORTED_DIMENSIONS
        ):

            raise SearchConsoleConfigurationError(
                f"Unsupported Search Console dimension: {dimension!r}."
            )

        if dimension in seen:

            raise SearchConsoleConfigurationError(
                f"Duplicate Search Console dimension: {dimension}."
            )

        seen.add(dimension)

        result.append(dimension)

    return result


def _validate_filters(
    groups: Sequence[Mapping[str, Any]] | None,
) -> list[dict[str, Any]]:
    """Validate Search Console dimensionFilterGroups."""

    if groups is None:
        return []

    if (
        isinstance(groups, (str, bytes))
        or not isinstance(groups, (list, tuple))
    ):

        raise SearchConsoleConfigurationError(
            "dimension_filter_groups must be a list or tuple."
        )

    if len(groups) > MAX_FILTER_GROUPS:

        raise SearchConsoleConfigurationError(
            f"A maximum of {MAX_FILTER_GROUPS} filter groups is allowed."
        )

    normalized = []

    for group_index, group in enumerate(groups):

        if not isinstance(group, Mapping):

            raise SearchConsoleConfigurationError(
                f"Filter group {group_index} must be an object."
            )

        group_type = group.get(
            "groupType",
            "and",
        )

        if group_type not in {
            "and",
            "or",
        }:

            raise SearchConsoleConfigurationError(
                "Filter groupType must be 'and' or 'or'."
            )

        filters = group.get(
            "filters",
            [],
        )

        if (
            not isinstance(filters, (list, tuple))
            or len(filters) > MAX_FILTERS_PER_GROUP
        ):

            raise SearchConsoleConfigurationError(
                "Each filter group must contain a valid filters list."
            )

        normalized_filters = []

        for filter_index, item in enumerate(filters):

            if not isinstance(item, Mapping):

                raise SearchConsoleConfigurationError(
                    f"Filter {filter_index} in group "
                    f"{group_index} must be an object."
                )

            dimension = item.get(
                "dimension"
            )

            operator = item.get(
                "operator",
                "equals",
            )

            expression = item.get(
                "expression"
            )

            if dimension not in SUPPORTED_FILTER_DIMENSIONS:

                raise SearchConsoleConfigurationError(
                    f"Unsupported filter dimension: {dimension!r}."
                )

            if operator not in SUPPORTED_FILTER_OPERATORS:

                raise SearchConsoleConfigurationError(
                    f"Unsupported filter operator: {operator!r}."
                )

            if (
                not isinstance(expression, str)
                or not expression.strip()
                or len(expression) > 2048
            ):

                raise SearchConsoleConfigurationError(
                    "Filter expression must be a non-empty string "
                    "of at most 2048 characters."
                )

            normalized_filters.append(
                {
                    "dimension": dimension,
                    "operator": operator,
                    "expression": expression,
                }
            )

        normalized.append(
            {
                "groupType": group_type,
                "filters": normalized_filters,
            }
        )

    return normalized


# ============================================================
# ERROR RESPONSE HELPERS
# ============================================================

def _safe_error_message(
    message: Any,
    access_token: str | None = None,
) -> str:
    """Normalize an API error without exposing credentials."""

    if not isinstance(message, str):

        message = (
            "The Search Console API returned an unspecified error."
        )

    message = " ".join(
        message.split()
    ).strip()

    if access_token:

        message = message.replace(
            access_token,
            "[REDACTED]",
        )

    return (
        message
        or "The Search Console API returned an unspecified error."
    )[:MAX_ERROR_MESSAGE_LENGTH]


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

        return (
            "The Search Console API returned an unreadable error response."
        )

    if not isinstance(parsed, dict):

        return (
            "The Search Console API returned an invalid error response."
        )

    error = parsed.get(
        "error",
        {},
    )

    if isinstance(error, dict):

        return _safe_error_message(
            error.get("message"),
            access_token,
        )

    return (
        "The Search Console API returned an unspecified error."
    )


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
    Send an explicitly requested Search Console API request.

    No requests are made during module import or client creation.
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

            raise SearchConsoleResponseError(
                "Search Console response exceeded the configured size limit."
            )

        try:

            parsed = json.loads(
                body.decode("utf-8")
            )

        except (
            json.JSONDecodeError,
            UnicodeDecodeError,
        ) as exc:

            raise SearchConsoleResponseError(
                "Search Console returned invalid JSON."
            ) from exc

        if not isinstance(parsed, dict):

            raise SearchConsoleResponseError(
                "Search Console returned an unexpected response structure."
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

            raise SearchConsoleAuthenticationError(
                "Google Search Console authentication or permission "
                f"failure (HTTP {exc.code}): {message}"
            ) from exc

        raise SearchConsoleAPIError(
            f"Google Search Console API request failed: {message}",
            status_code=exc.code,
        ) from exc

    except URLError as exc:

        raise SearchConsoleTransportError(
            "Could not connect to the Google Search Console API."
        ) from exc

    except TimeoutError as exc:

        raise SearchConsoleTransportError(
            "Google Search Console request timed out."
        ) from exc


# ============================================================
# SEARCH CONSOLE CLIENT
# ============================================================

class SearchConsoleClient:
    """
    Optional Google Search Console Search Analytics API client.

    The integration is disabled by default.

    Example:

        client = SearchConsoleClient(
            "https://example.com/",
            enabled=True,
        )

        report = client.query_search_analytics(
            access_token=access_token,
            start_date="2026-12-01",
            end_date="2026-12-28",
            dimensions=["query", "page"],
        )

    The access token must be supplied explicitly by the caller.
    """

    def __init__(
        self,
        site_url: str,
        *,
        enabled: bool = False,
        timeout: float = DEFAULT_TIMEOUT,
        transport: Callable[..., Mapping[str, Any]] | None = None,
    ) -> None:
        """Initialize the client without making a network request."""

        self.site_url = _validate_site_url(
            site_url
        )

        if not isinstance(enabled, bool):

            raise SearchConsoleConfigurationError(
                "enabled must be a boolean."
            )

        if transport is not None and not callable(transport):

            raise SearchConsoleConfigurationError(
                "transport must be callable."
            )

        self.enabled = enabled

        self.timeout = _validate_timeout(
            timeout
        )

        self._transport = (
            transport
            if transport is not None
            else _http_transport
        )

    # --------------------------------------------------------
    # ENABLE / DISABLE
    # --------------------------------------------------------

    def enable(self) -> None:
        """Explicitly enable external Search Console requests."""

        self.enabled = True

    def disable(self) -> None:
        """Disable external Search Console requests."""

        self.enabled = False

    @property
    def is_enabled(self) -> bool:
        """Return the current integration-enabled state."""

        return self.enabled

    # --------------------------------------------------------
    # SEARCH ANALYTICS REPORT
    # --------------------------------------------------------

    def query_search_analytics(
        self,
        *,
        access_token: str,
        start_date: str,
        end_date: str,
        dimensions: Sequence[str] | None = None,
        dimension_filter_groups: Sequence[Mapping[str, Any]] | None = None,
        search_type: str = "web",
        aggregation_type: str = "auto",
        data_state: str = "final",
        row_limit: int = DEFAULT_ROW_LIMIT,
        start_row: int = 0,
    ) -> dict[str, Any]:
        """
        Run a read-only Search Analytics query.

        Returns normalized rows containing:
        - dimensions
        - clicks
        - impressions
        - CTR
        - average position
        """

        if not self.enabled:

            raise SearchConsoleDisabledError(
                "Google Search Console integration is disabled. "
                "Explicitly enable it before requesting external data."
            )

        if (
            not isinstance(access_token, str)
            or not access_token.strip()
        ):

            raise SearchConsoleConfigurationError(
                "A valid Google access token must be supplied."
            )

        token = access_token.strip()

        if (
            len(token) > MAX_TOKEN_LENGTH
            or "\r" in token
            or "\n" in token
        ):

            raise SearchConsoleConfigurationError(
                "Access token is invalid or exceeds the allowed size."
            )

        start = _validate_date(
            start_date,
            "start_date",
        )

        end = _validate_date(
            end_date,
            "end_date",
        )

        if date.fromisoformat(start) > date.fromisoformat(end):

            raise SearchConsoleConfigurationError(
                "start_date cannot be later than end_date."
            )

        normalized_dimensions = _validate_dimensions(
            dimensions
        )

        filters = _validate_filters(
            dimension_filter_groups
        )

        if search_type not in SUPPORTED_SEARCH_TYPES:

            raise SearchConsoleConfigurationError(
                f"Unsupported search_type: {search_type!r}."
            )

        if aggregation_type not in SUPPORTED_AGGREGATION_TYPES:

            raise SearchConsoleConfigurationError(
                f"Unsupported aggregation_type: {aggregation_type!r}."
            )

        if data_state not in SUPPORTED_DATA_STATES:

            raise SearchConsoleConfigurationError(
                f"Unsupported data_state: {data_state!r}."
            )

        normalized_limit = _validate_integer(
            row_limit,
            "row_limit",
            1,
            MAX_ROW_LIMIT,
        )

        normalized_offset = _validate_integer(
            start_row,
            "start_row",
            0,
            2_147_483_647,
        )

        # ----------------------------------------------------
        # BUILD REQUEST
        # ----------------------------------------------------

        payload: dict[str, Any] = {
            "startDate": start,
            "endDate": end,
            "type": search_type,
            "aggregationType": aggregation_type,
            "dataState": data_state,
            "rowLimit": normalized_limit,
            "startRow": normalized_offset,
        }

        if normalized_dimensions:

            payload["dimensions"] = (
                normalized_dimensions
            )

        if filters:

            payload["dimensionFilterGroups"] = (
                filters
            )

        encoded_site = quote(
            self.site_url,
            safe="",
        )

        url = (
            f"{SEARCH_CONSOLE_API_BASE_URL}/sites/"
            f"{encoded_site}/searchAnalytics/query"
        )

        headers = {
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
            "Accept": "application/json",
        }

        body = json.dumps(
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
                body,
                self.timeout,
            )

        except SearchConsoleError:

            raise

        except Exception as exc:

            raise SearchConsoleTransportError(
                "Google Search Console transport failed: "
                f"{type(exc).__name__}."
            ) from exc

        if not isinstance(response, Mapping):

            raise SearchConsoleResponseError(
                "Search Console transport returned an invalid response."
            )

        # ----------------------------------------------------
        # NORMALIZE RESPONSE
        # ----------------------------------------------------

        raw_rows = response.get(
            "rows",
            [],
        )

        if not isinstance(raw_rows, list):

            raise SearchConsoleResponseError(
                "Search Console response rows must be a list."
            )

        rows = []

        for index, row in enumerate(raw_rows):

            if not isinstance(row, Mapping):

                raise SearchConsoleResponseError(
                    f"Search Console row {index} is invalid."
                )

            keys = row.get(
                "keys",
                [],
            )

            if (
                not isinstance(keys, list)
                or len(keys) != len(normalized_dimensions)
            ):

                raise SearchConsoleResponseError(
                    f"Search Console row {index} keys "
                    "do not match the requested dimensions."
                )

            if any(
                not isinstance(item, (str, int, float))
                for item in keys
            ):

                raise SearchConsoleResponseError(
                    f"Search Console row {index} "
                    "contains an invalid dimension value."
                )

            metrics = {}

            for metric in (
                "clicks",
                "impressions",
                "ctr",
                "position",
            ):

                value = row.get(metric)

                if (
                    value is not None
                    and (
                        isinstance(value, bool)
                        or not isinstance(value, (int, float))
                    )
                ):

                    raise SearchConsoleResponseError(
                        f"Search Console row {index} "
                        f"contains an invalid {metric} value."
                    )

                metrics[metric] = value

            rows.append(
                {
                    "dimensions": dict(
                        zip(
                            normalized_dimensions,
                            keys,
                        )
                    ),
                    "metrics": metrics,
                }
            )

        return {
            "provider": "google_search_console",
            "api": "searchconsole.googleapis.com",
            "site_url": self.site_url,
            "date_range": {
                "start_date": start,
                "end_date": end,
            },
            "search_type": search_type,
            "aggregation_type": aggregation_type,
            "data_state": data_state,
            "dimensions": normalized_dimensions,
            "row_limit": normalized_limit,
            "start_row": normalized_offset,
            "returned_rows": len(rows),
            "rows": rows,
            "response_metadata": {
                key: value
                for key, value in response.items()
                if key != "rows"
            },
        }

    # --------------------------------------------------------
    # PAGE REPORT
    # --------------------------------------------------------

    def get_page_report(
        self,
        *,
        access_token: str,
        start_date: str,
        end_date: str,
        row_limit: int = DEFAULT_ROW_LIMIT,
        start_row: int = 0,
        search_type: str = "web",
    ) -> dict[str, Any]:
        """Retrieve clicks, impressions, CTR and position grouped by page."""

        return self.query_search_analytics(
            access_token=access_token,
            start_date=start_date,
            end_date=end_date,
            dimensions=["page"],
            row_limit=row_limit,
            start_row=start_row,
            search_type=search_type,
        )

    # --------------------------------------------------------
    # QUERY REPORT
    # --------------------------------------------------------

    def get_query_report(
        self,
        *,
        access_token: str,
        start_date: str,
        end_date: str,
        row_limit: int = DEFAULT_ROW_LIMIT,
        start_row: int = 0,
        search_type: str = "web",
    ) -> dict[str, Any]:
        """Retrieve clicks, impressions, CTR and position grouped by query."""

        return self.query_search_analytics(
            access_token=access_token,
            start_date=start_date,
            end_date=end_date,
            dimensions=["query"],
            row_limit=row_limit,
            start_row=start_row,
            search_type=search_type,
        )

    # --------------------------------------------------------
    # PAGE + QUERY REPORT
    # --------------------------------------------------------

    def get_page_query_report(
        self,
        *,
        access_token: str,
        start_date: str,
        end_date: str,
        row_limit: int = DEFAULT_ROW_LIMIT,
        start_row: int = 0,
        search_type: str = "web",
    ) -> dict[str, Any]:
        """Retrieve query performance grouped by page and search query."""

        return self.query_search_analytics(
            access_token=access_token,
            start_date=start_date,
            end_date=end_date,
            dimensions=[
                "page",
                "query",
            ],
            row_limit=row_limit,
            start_row=start_row,
            search_type=search_type,
        )


# ============================================================
# CONVENIENCE FUNCTIONS
# ============================================================

def create_search_console_client(
    site_url: str,
    *,
    enabled: bool = False,
    timeout: float = DEFAULT_TIMEOUT,
    transport: Callable[..., Mapping[str, Any]] | None = None,
) -> SearchConsoleClient:
    """Create a Search Console client without making network requests."""

    return SearchConsoleClient(
        site_url,
        enabled=enabled,
        timeout=timeout,
        transport=transport,
    )


def get_search_analytics_report(
    *,
    site_url: str,
    access_token: str,
    start_date: str,
    end_date: str,
    dimensions: Sequence[str] | None = None,
    enabled: bool = False,
    row_limit: int = DEFAULT_ROW_LIMIT,
    start_row: int = 0,
    transport: Callable[..., Mapping[str, Any]] | None = None,
) -> dict[str, Any]:
    """Convenience function for one explicitly enabled Search Console query."""

    client = create_search_console_client(
        site_url,
        enabled=enabled,
        transport=transport,
    )

    return client.query_search_analytics(
        access_token=access_token,
        start_date=start_date,
        end_date=end_date,
        dimensions=dimensions,
        row_limit=row_limit,
        start_row=start_row,
    )


# ============================================================
# PUBLIC EXPORTS
# ============================================================

__all__ = [
    "SEARCH_CONSOLE_API_BASE_URL",
    "DEFAULT_TIMEOUT",
    "DEFAULT_ROW_LIMIT",
    "MAX_ROW_LIMIT",
    "SUPPORTED_DIMENSIONS",
    "SUPPORTED_SEARCH_TYPES",
    "SearchConsoleError",
    "SearchConsoleConfigurationError",
    "SearchConsoleDisabledError",
    "SearchConsoleAuthenticationError",
    "SearchConsoleAPIError",
    "SearchConsoleTransportError",
    "SearchConsoleResponseError",
    "SearchConsoleClient",
    "create_search_console_client",
    "get_search_analytics_report",
]
