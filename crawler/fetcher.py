
"""
SEO Auditor - Asynchronous HTTP Fetcher

File: crawler/fetcher.py
Module: F023

Responsibilities:
- Asynchronous HTTP requests using HTTPX.
- Connection pooling and configurable timeouts.
- Redirect following and complete redirect-chain capture.
- Bounded retries with exponential backoff and jitter.
- Retry-After support.
- Response headers, body and metadata capture.
- Content type and charset detection.
- Response-size protection.
- HTTP timing measurements.
- Network and HTTP error classification.
- Structured diagnostics and retry history.

Architecture:
- F021 robots.py: robots.txt permission decisions.
- F022 discovery.py: URL discovery.
- F023 fetcher.py: HTTP requests and response capture.
- F024 scheduler.py: queue, concurrency and host rate limits.
- F025 renderer.py: JavaScript rendering.

The fetcher does not independently schedule URLs or decide
whether a page is indexable.

Python: 3.11+
Dependencies: httpx (already included in requirements.txt).
"""

from __future__ import annotations

import asyncio
import math
import random
import re
import time

from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from typing import Any, Mapping
from urllib.parse import urljoin, urlsplit

import httpx


# ============================================================
# CONSTANTS
# ============================================================

DEFAULT_USER_AGENT = "SEO-Auditor"

DEFAULT_CONNECT_TIMEOUT = 10.0
DEFAULT_READ_TIMEOUT = 30.0
DEFAULT_WRITE_TIMEOUT = 15.0
DEFAULT_POOL_TIMEOUT = 10.0

DEFAULT_MAX_REDIRECTS = 10

# Conservative retry defaults.
DEFAULT_MAX_RETRIES = 2

DEFAULT_RETRY_BACKOFF_BASE = 3.0
DEFAULT_RETRY_BACKOFF_MAX = 60.0
DEFAULT_RETRY_JITTER = 1.0

DEFAULT_MAX_RESPONSE_BYTES = 20 * 1024 * 1024

DEFAULT_MAX_CONNECTIONS = 100
DEFAULT_MAX_KEEPALIVE_CONNECTIONS = 20

DEFAULT_VERIFY_SSL = True
DEFAULT_HTTP2 = False

SUPPORTED_SCHEMES = frozenset({
    "http",
    "https",
})

RETRYABLE_STATUSES = frozenset({
    408,
    425,
    500,
    502,
    503,
    504,
})

RETRYABLE_METHODS = frozenset({
    "GET",
    "HEAD",
    "OPTIONS",
})

BLOCKED_STATUSES = frozenset({
    401,
    403,
    407,
    451,
})

SUCCESS_STATUS_MIN = 200
SUCCESS_STATUS_MAX = 300


DEFAULT_ENCODING = "utf-8"


# ============================================================
# EXCEPTIONS
# ============================================================

class FetcherError(Exception):
    """Base HTTP fetcher exception."""


class FetchConfigurationError(FetcherError):
    """Invalid fetcher configuration."""


class InvalidRequestURLError(FetcherError):
    """Invalid or unsupported HTTP request URL."""


class ResponseSizeLimitError(FetcherError):
    """Response exceeded its configured size limit."""


# ============================================================
# CONFIGURATION HELPERS
# ============================================================

def _setting(
    settings: Any,
    names: str | tuple[str, ...],
    default: Any = None,
) -> Any:
    """Read configuration from a mapping or settings object."""

    if isinstance(names, str):
        names = (names,)

    for name in names:

        if isinstance(settings, Mapping):

            if name in settings:
                return settings[name]

        elif hasattr(settings, name):

            return getattr(settings, name)

    if hasattr(settings, "model_dump"):

        try:

            values = settings.model_dump()

            for name in names:

                if name in values:
                    return values[name]

        except Exception:
            pass

    return default


def _positive_float(
    value: Any,
    name: str,
    *,
    allow_zero: bool = False,
) -> float:
    """Validate finite positive numeric settings."""

    if isinstance(value, bool):
        raise FetchConfigurationError(
            f"{name} must be numeric."
        )

    try:
        result = float(value)

    except (TypeError, ValueError) as exc:
        raise FetchConfigurationError(
            f"{name} must be numeric."
        ) from exc

    if not math.isfinite(result) or result < 0 or (
        result == 0 and not allow_zero
    ):
        raise FetchConfigurationError(
            f"{name} must be a finite positive number."
        )

    return result


def _positive_integer(
    value: Any,
    name: str,
    *,
    allow_zero: bool = False,
) -> int:
    """Validate positive integer settings."""

    if isinstance(value, bool) or not isinstance(value, int):
        raise FetchConfigurationError(
            f"{name} must be an integer."
        )

    if value < 0 or (
        value == 0 and not allow_zero
    ):
        raise FetchConfigurationError(
            f"{name} must be positive."
        )

    return value


def _strict_boolean(
    value: Any,
    name: str,
) -> bool:
    """Validate boolean configuration."""

    if not isinstance(value, bool):
        raise FetchConfigurationError(
            f"{name} must be True or False."
        )

    return value


# ============================================================
# DATA STRUCTURES
# ============================================================

class RedirectHop:
    """One HTTP redirect in a redirect chain."""

    def __init__(
        self,
        *,
        url: str,
        status_code: int,
        location: str | None,
        destination_url: str | None,
    ) -> None:

        self.url = url
        self.status_code = status_code
        self.location = location
        self.destination_url = destination_url

    def to_dict(self) -> dict[str, Any]:
        return {
            "url": self.url,
            "status_code": self.status_code,
            "location": self.location,
            "destination_url": self.destination_url,
        }


class FetchDiagnostic:
    """Structured diagnostic for an HTTP request."""

    def __init__(
        self,
        *,
        category: str,
        message: str,
        attempt: int,
        timestamp: str | None = None,
        retryable: bool = False,
        details: Mapping[str, Any] | None = None,
    ) -> None:

        self.category = category
        self.message = message
        self.attempt = attempt

        self.timestamp = (
            timestamp or utc_now()
        )

        self.retryable = retryable

        self.details = dict(details or {})

    def to_dict(self) -> dict[str, Any]:
        return {
            "category": self.category,
            "message": self.message,
            "attempt": self.attempt,
            "timestamp": self.timestamp,
            "retryable": self.retryable,
            "details": dict(self.details),
        }


class FetchResult:
    """
    Complete HTTP response and request record.

    Raw response body is preserved as bytes.

    Text decoding is exposed separately so extraction modules
    can use the original bytes when needed.
    """

    def __init__(
        self,
        *,
        requested_url: str,
        method: str = "GET",
        status_code: int | None = None,
        reason_phrase: str | None = None,
        final_url: str | None = None,
        response_headers: Mapping[str, str] | None = None,
        header_items: tuple[tuple[str, str], ...] = (),
        body: bytes = b"",
        content_type: str | None = None,
        charset: str | None = None,
        content_encoding: str | None = None,
        content_length_header: int | None = None,
        response_bytes: int = 0,
        body_truncated: bool = False,
        protocol: str | None = None,
        redirect_chain: list[RedirectHop] | None = None,
        retry_count: int = 0,
        retry_history: list[dict[str, Any]] | None = None,
        diagnostics: list[FetchDiagnostic] | None = None,
        error_category: str | None = None,
        error_message: str | None = None,
        started_at: str | None = None,
        completed_at: str | None = None,
        ttfb_ms: float | None = None,
        download_ms: float | None = None,
        total_ms: float | None = None,
        dns_ms: float | None = None,
        connect_ms: float | None = None,
        tls_ms: float | None = None,
    ) -> None:

        self.requested_url = requested_url
        self.method = method.upper()

        self.status_code = status_code
        self.reason_phrase = reason_phrase

        self.final_url = final_url or requested_url

        self.response_headers = dict(
            response_headers or {}
        )

        # Retains duplicate headers such as Set-Cookie.
        self.header_items = tuple(header_items)

        self.body = body

        self.content_type = content_type
        self.charset = charset
        self.content_encoding = content_encoding

        self.content_length_header = content_length_header

        self.response_bytes = response_bytes

        self.body_truncated = body_truncated

        self.protocol = protocol

        self.redirect_chain = list(
            redirect_chain or []
        )

        self.redirect_count = len(
            self.redirect_chain
        )

        self.retry_count = retry_count

        self.retry_history = list(
            retry_history or []
        )

        self.diagnostics = list(
            diagnostics or []
        )

        self.error_category = error_category
        self.error_message = error_message

        self.started_at = started_at
        self.completed_at = completed_at

        self.ttfb_ms = ttfb_ms
        self.download_ms = download_ms
        self.total_ms = total_ms

        # HTTPX does not expose reliable DNS, TCP and TLS
        # timing milestones through its standard public API.
        self.dns_ms = dns_ms
        self.connect_ms = connect_ms
        self.tls_ms = tls_ms

        self.fetch_method = "http"

        self.rendered = False

    @property
    def success(self) -> bool:
        """Whether an HTTP response was successfully obtained."""

        return (
            self.status_code is not None
            and self.error_category is None
        )

    @property
    def is_http_success(self) -> bool:
        """Whether the HTTP status is in the 2xx range."""

        return (
            self.status_code is not None
            and SUCCESS_STATUS_MIN
            <= self.status_code
            < SUCCESS_STATUS_MAX
        )

    @property
    def is_redirect(self) -> bool:
        """Whether the request followed at least one redirect."""

        return self.redirect_count > 0

    @property
    def is_html(self) -> bool:
        """Whether the response is identified as HTML."""

        return (
            self.content_type is not None
            and (
                self.content_type.lower() == "text/html"
                or self.content_type.lower() == "application/xhtml+xml"
            )
        )

    @property
    def is_blocked(self) -> bool:
        """Whether the server explicitly denied access."""

        return self.status_code in BLOCKED_STATUSES

    @property
    def is_truncated(self) -> bool:
        """Whether the response body was truncated."""

        return self.body_truncated

    @property
    def body_text(self) -> str:
        """
        Decode response body using the declared charset.

        UTF-8 is the fallback.

        Invalid byte sequences are replaced rather than
        silently deleting the entire response.
        """

        encoding = self.charset or DEFAULT_ENCODING

        try:

            return self.body.decode(
                encoding,
                errors="replace",
            )

        except LookupError:

            return self.body.decode(
                DEFAULT_ENCODING,
                errors="replace",
            )

    def to_record(
        self,
        *,
        include_body: bool = False,
        include_headers: bool = True,
    ) -> dict[str, Any]:
        """
        Return a reporting-friendly record.

        Body bytes are excluded by default to avoid creating
        enormous in-memory or Excel records.

        Use include_body=True when explicitly required.
        """

        record = {
            "requested_url": self.requested_url,
            "normalized_url": None,
            "final_url": self.final_url,
            "method": self.method,
            "status_code": self.status_code,
            "reason_phrase": self.reason_phrase,
            "content_type": self.content_type,
            "charset": self.charset,
            "content_encoding": self.content_encoding,
            "content_length_header": self.content_length_header,
            "response_bytes": self.response_bytes,
            "body_truncated": self.body_truncated,
            "protocol": self.protocol,
            "redirect_count": self.redirect_count,
            "redirect_chain": [
                hop.to_dict()
                for hop in self.redirect_chain
            ],
            "retry_count": self.retry_count,
            "retry_history": list(self.retry_history),
            "crawl_timestamp_utc": self.started_at,
            "completed_at_utc": self.completed_at,
            "ttfb_ms": self.ttfb_ms,
            "download_ms": self.download_ms,
            "total_ms": self.total_ms,
            "dns_ms": self.dns_ms,
            "connect_ms": self.connect_ms,
            "tls_ms": self.tls_ms,
            "fetch_method": self.fetch_method,
            "rendered": self.rendered,
            "source_html_available": (
                self.is_html and bool(self.body)
            ),
            "extraction_status": (
                "partial"
                if self.body_truncated
                else "not_started"
            ),
            "error_category": self.error_category,
            "error_message": self.error_message,
            "fetch_state": (
                "fetch_failed"
                if self.status_code is None
                or self.status_code == 429
                else "blocked"
                if self.is_blocked
                else "fetched"
            ),
            "is_http_success": self.is_http_success,
            "is_blocked": self.is_blocked,
        }

        if include_headers:
            record["response_headers"] = dict(
                self.response_headers
            )

            record["response_header_items"] = list(
                self.header_items
            )

        if include_body:
            record["body"] = self.body
            record["body_text"] = self.body_text

        return record


# ============================================================
# TIME HELPERS
# ============================================================

def utc_now() -> str:
    """Return the current UTC timestamp in ISO-8601 format."""

    return datetime.now(
        timezone.utc
    ).isoformat()


def _milliseconds(
    seconds: float,
) -> float:
    """Convert seconds into milliseconds."""

    return round(seconds * 1000, 3)


# ============================================================
# URL VALIDATION
# ============================================================

def validate_request_url(url: str) -> str:
    """
    Validate an HTTP request URL.

    Only HTTP and HTTPS are supported.

    URLs containing embedded credentials are rejected.
    """

    if not isinstance(url, str) or not url.strip():
        raise InvalidRequestURLError(
            "Request URL cannot be empty."
        )

    value = url.strip()

    try:

        parsed = urlsplit(value)

        scheme = parsed.scheme.lower()

        if scheme not in SUPPORTED_SCHEMES:
            raise InvalidRequestURLError(
                "Only HTTP and HTTPS URLs are supported."
            )

        if not parsed.hostname:
            raise InvalidRequestURLError(
                "URL must contain a valid hostname."
            )

        if parsed.username is not None or parsed.password is not None:
            raise InvalidRequestURLError(
                "URLs containing embedded credentials are not allowed."
            )

        # Validate port syntax.
        _ = parsed.port

        return value

    except InvalidRequestURLError:
        raise

    except ValueError as exc:
        raise InvalidRequestURLError(
            f"Invalid request URL: {exc}"
        ) from exc


# ============================================================
# HEADER HELPERS
# ============================================================

def _extract_content_type(
    headers: Mapping[str, str],
) -> tuple[str | None, str | None]:
    """Extract MIME type and charset from Content-Type."""

    value = headers.get("content-type")

    if not value:
        return None, None

    parts = [
        part.strip()
        for part in value.split(";")
    ]

    mime_type = parts[0].lower() or None

    charset = None

    for part in parts[1:]:

        match = re.match(
            r"charset\s*=\s*[\"']?([^\"';\s]+)",
            part,
            re.IGNORECASE,
        )

        if match:
            charset = match.group(1).strip()
            break

    return mime_type, charset


def _extract_content_length(
    headers: Mapping[str, str],
) -> int | None:
    """Extract and validate the Content-Length header."""

    value = headers.get("content-length")

    if not value:
        return None

    try:

        result = int(value)

        if result < 0:
            return None

        return result

    except (TypeError, ValueError):
        return None



def _retry_after_seconds(
    value: str | None,
) -> float | None:
    """
    Parse Retry-After as delta seconds or HTTP date.

    Preserve the full valid server-requested delay.
    Never silently shorten Retry-After.
    """

    if not value:
        return None

    try:

        seconds = float(value.strip())

        if not math.isfinite(seconds) or seconds < 0:
            return None

        return seconds

    except ValueError:
        pass

    try:

        retry_date = parsedate_to_datetime(value)

        if retry_date.tzinfo is None:

            retry_date = retry_date.replace(
                tzinfo=timezone.utc
            )

        seconds = (
            retry_date
            - datetime.now(timezone.utc)
        ).total_seconds()

        return max(
            seconds,
            0.0,
        )

    except (
        TypeError,
        ValueError,
        OverflowError,
    ):
        return None



# ============================================================
# REDIRECT CAPTURE
# ============================================================

def _capture_redirect_chain(
    response: httpx.Response,
) -> list[RedirectHop]:
    """Capture every redirect recorded by HTTPX."""

    chain = []

    for previous in response.history:

        location = previous.headers.get("location")

        destination = (
            urljoin(
                str(previous.url),
                location,
            )
            if location
            else None
        )

        chain.append(
            RedirectHop(
                url=str(previous.url),
                status_code=previous.status_code,
                location=location,
                destination_url=destination,
            )
        )

    return chain


# ============================================================
# ERROR CLASSIFICATION
# ============================================================

def classify_http_error(
    exception: BaseException,
) -> str:
    """Classify network exceptions into useful categories."""

    if isinstance(
        exception,
        httpx.TimeoutException,
    ):
        return "timeout"

    if isinstance(
        exception,
        httpx.TooManyRedirects,
    ):
        return "redirect_limit"

    if isinstance(
        exception,
        httpx.ConnectError,
    ):

        message = str(exception).lower()

        if any(
            term in message
            for term in (
                "certificate",
                "ssl",
                "tls",
            )
        ):
            return "tls_error"

        if any(
            term in message
            for term in (
                "name or service not known",
                "name resolution",
                "getaddrinfo",
                "nodename nor servname",
                "temporary failure in name resolution",
            )
        ):
            return "dns_error"

        return "connection_error"

    if isinstance(
        exception,
        httpx.RemoteProtocolError,
    ):
        return "protocol_error"

    if isinstance(
        exception,
        httpx.UnsupportedProtocol,
    ):
        return "unsupported_protocol"

    if isinstance(
        exception,
        httpx.NetworkError,
    ):
        return "network_error"

    if isinstance(
        exception,
        httpx.InvalidURL,
    ):
        return "invalid_url"

    return "request_error"


def classify_http_status(
    status_code: int,
) -> str | None:
    """Classify HTTP status without changing the response."""

    if status_code in BLOCKED_STATUSES:
        return "access_denied"

    if status_code == 404:
        return "not_found"

    if status_code == 410:
        return "gone"

    if status_code == 429:
        return "rate_limited"

    if 400 <= status_code < 500:
        return "client_error"

    if status_code >= 500:
        return "server_error"

    return None


# ============================================================
# ASYNC HTTP FETCHER
# ============================================================

class HTTPFetcher:
    """
    Asynchronous HTTP fetching engine.

    Main usage:

        async with HTTPFetcher(settings) as fetcher:

            result = await fetcher.fetch(
                "https://example.com/"
            )

            print(result.status_code)
            print(result.final_url)
            print(result.body_text)

    An externally supplied AsyncClient can be injected.

    The fetcher closes only clients it owns.

    Concurrency and per-host rate limits belong to F024.
    """

    def __init__(
        self,
        settings: Any = None,
        *,
        client: httpx.AsyncClient | None = None,
    ) -> None:

        self.settings = settings or {}

        self._client = client

        self._owns_client = False

        # ----------------------------------------------------
        # User agent
        # ----------------------------------------------------

        self.user_agent = str(
            _setting(
                self.settings,
                (
                    "user_agent",
                    "crawler_user_agent",
                    "http_user_agent",
                ),
                DEFAULT_USER_AGENT,
            )
        ).strip()

        if not self.user_agent:
            raise FetchConfigurationError(
                "User-Agent cannot be empty."
            )

        # ----------------------------------------------------
        # Timeouts
        # ----------------------------------------------------

        self.connect_timeout = _positive_float(
            _setting(
                self.settings,
                (
                    "connect_timeout_seconds",
                    "connect_timeout",
                ),
                DEFAULT_CONNECT_TIMEOUT,
            ),
            "connect_timeout",
        )

        self.read_timeout = _positive_float(
            _setting(
                self.settings,
                (
                    "read_timeout_seconds",
                    "read_timeout",
                    "request_timeout",
                ),
                DEFAULT_READ_TIMEOUT,
            ),
            "read_timeout",
        )

        self.write_timeout = _positive_float(
            _setting(
                self.settings,
                (
                    "write_timeout_seconds",
                    "write_timeout",
                ),
                DEFAULT_WRITE_TIMEOUT,
            ),
            "write_timeout",
        )

        self.pool_timeout = _positive_float(
            _setting(
                self.settings,
                (
                    "pool_timeout_seconds",
                    "pool_timeout",
                ),
                DEFAULT_POOL_TIMEOUT,
            ),
            "pool_timeout",
        )

        # ----------------------------------------------------
        # Redirect configuration
        # ----------------------------------------------------

        self.max_redirects = _positive_integer(
            _setting(
                self.settings,
                "max_redirects",
                DEFAULT_MAX_REDIRECTS,
            ),
            "max_redirects",
            allow_zero=True,
        )

        self.follow_redirects = _setting(
            self.settings,
            "follow_redirects",
            True,
        )

        self.follow_redirects = _strict_boolean(
            self.follow_redirects,
            "follow_redirects",
        )

        # ----------------------------------------------------
        # Retry configuration
        # ----------------------------------------------------

        self.max_retries = _positive_integer(
            _setting(
                self.settings,
                "max_retries",
                DEFAULT_MAX_RETRIES,
            ),
            "max_retries",
            allow_zero=True,
        )

        self.retry_backoff_base = _positive_float(
            _setting(
                self.settings,
                (
                    "retry_backoff_seconds",
                    "retry_backoff_base",
                ),
                DEFAULT_RETRY_BACKOFF_BASE,
            ),
            "retry_backoff_base",
            allow_zero=True,
        )

        self.retry_backoff_max = _positive_float(
            _setting(
                self.settings,
                (
                    "retry_max_backoff_seconds",
                    "retry_backoff_max",
                ),
                DEFAULT_RETRY_BACKOFF_MAX,
            ),
            "retry_backoff_max",
        )

        self.retry_jitter = _positive_float(
            _setting(
                self.settings,
                "retry_jitter",
                DEFAULT_RETRY_JITTER,
            ),
            "retry_jitter",
            allow_zero=True,
        )

        # ----------------------------------------------------
        # Response size
        # ----------------------------------------------------

        self.max_response_bytes = _positive_integer(
            _setting(
                self.settings,
                (
                    "max_response_bytes",
                    "max_page_bytes",
                ),
                DEFAULT_MAX_RESPONSE_BYTES,
            ),
            "max_response_bytes",
        )

        # ----------------------------------------------------
        # Connection pooling
        # ----------------------------------------------------

        self.max_connections = _positive_integer(
            _setting(
                self.settings,
                "max_connections",
                DEFAULT_MAX_CONNECTIONS,
            ),
            "max_connections",
        )

        self.max_keepalive_connections = _positive_integer(
            _setting(
                self.settings,
                "max_keepalive_connections",
                DEFAULT_MAX_KEEPALIVE_CONNECTIONS,
            ),
            "max_keepalive_connections",
        )

        if self.max_keepalive_connections > self.max_connections:
            raise FetchConfigurationError(
                "max_keepalive_connections cannot exceed "
                "max_connections."
            )

        # ----------------------------------------------------
        # TLS and HTTP/2
        # ----------------------------------------------------

        self.verify_ssl = _strict_boolean(
            _setting(
                self.settings,
                (
                    "verify_tls",
                    "verify_ssl",
                ),
                DEFAULT_VERIFY_SSL,
            ),
            "verify_ssl",
        )

        self.http2 = _strict_boolean(
            _setting(
                self.settings,
                "http2",
                DEFAULT_HTTP2,
            ),
            "http2",
        )

        # ----------------------------------------------------
        # Statistics
        # ----------------------------------------------------

        self._statistics: dict[str, int | float] = {
            "requests_started": 0,
            "requests_completed": 0,
            "requests_failed": 0,
            "requests_retried": 0,
            "http_status_retries": 0,
            "retry_after_retries": 0,
            "scheduled_retry_wait_ms": 0.0,
            "http_429_responses": 0,
            "http_successes": 0,
            "http_errors": 0,
            "access_denied": 0,
            "redirected_requests": 0,
            "truncated_responses": 0,
        }

        self._statistics_lock = asyncio.Lock()

    # ========================================================
    # CLIENT LIFECYCLE
    # ========================================================

    async def _get_client(self) -> httpx.AsyncClient:
        """Get or create the pooled HTTP client."""

        if self._client is not None:
            return self._client

        timeout = httpx.Timeout(
            connect=self.connect_timeout,
            read=self.read_timeout,
            write=self.write_timeout,
            pool=self.pool_timeout,
        )

        limits = httpx.Limits(
            max_connections=self.max_connections,
            max_keepalive_connections=(
                self.max_keepalive_connections
            ),
        )

        self._client = httpx.AsyncClient(
            timeout=timeout,
            limits=limits,
            follow_redirects=False,
            max_redirects=self.max_redirects,
            verify=self.verify_ssl,
            http2=self.http2,
            headers={
                "User-Agent": self.user_agent,
                "Accept": (
                    "text/html,application/xhtml+xml,"
                    "application/xml;q=0.9,*/*;q=0.8"
                ),
                "Accept-Encoding": "gzip, deflate",
            },
        )

        self._owns_client = True

        return self._client

    async def close(self) -> None:
        """Close only the HTTP client owned by this fetcher."""

        if self._owns_client and self._client is not None:

            await self._client.aclose()

            self._client = None

            self._owns_client = False

    async def __aenter__(self) -> "HTTPFetcher":
        return self

    async def __aexit__(
        self,
        exc_type: Any,
        exc_value: Any,
        traceback: Any,
    ) -> None:
        await self.close()

    # ========================================================
    # RETRY HELPERS
    # ========================================================


    def _backoff_delay(
        self,
        attempt: int,
        retry_after: float | None = None,
    ) -> float:
        """
        Calculate exponential backoff with jitter.

        Retry-After takes precedence over the local
        backoff limit and must not be shortened.
        """

        exponential = (
            self.retry_backoff_base
            * (2 ** max(attempt - 1, 0))
        )

        exponential = min(
            exponential,
            self.retry_backoff_max,
        )

        jitter = random.uniform(
            0.0,
            self.retry_jitter,
        )

        calculated = min(
            exponential + jitter,
            self.retry_backoff_max,
        )

        if retry_after is not None:

            calculated = max(
                calculated,
                retry_after,
            )

        return calculated


    @staticmethod
    def _can_retry_method(
        method: str,
    ) -> bool:
        """Only retry safe HTTP methods automatically."""

        return method.upper() in RETRYABLE_METHODS

    async def _record_retry_metrics(
        self,
        delay: float,
        *,
        retry_after: float | None = None,
        http_status_retry: bool = False,
    ) -> None:
        """Record retry counts and scheduled backoff time."""

        async with self._statistics_lock:

            self._statistics["requests_retried"] += 1

            self._statistics["scheduled_retry_wait_ms"] += (
                _milliseconds(delay)
            )

            if http_status_retry:
                self._statistics["http_status_retries"] += 1

            if retry_after is not None:
                self._statistics["retry_after_retries"] += 1

    # ========================================================
    # RESPONSE BODY READING
    # ========================================================

    async def _read_response_body(
        self,
        response: httpx.Response,
        *,
        max_bytes: int,
        method: str,
    ) -> tuple[bytes, bool]:
        """
        Read the response body with a decoded-size limit.

        HTTPX automatically decodes supported content encodings
        when using aiter_bytes().

        The returned body is therefore the decoded representation.

        HEAD responses do not contain a response body.
        """

        if method.upper() == "HEAD":
            return b"", False

        body = bytearray()

        truncated = False

        async for chunk in response.aiter_bytes():

            remaining = max_bytes - len(body)

            if len(chunk) > remaining:

                if remaining > 0:
                    body.extend(chunk[:remaining])

                truncated = True

                break

            body.extend(chunk)

            if len(body) >= max_bytes:

                # One additional chunk is needed to establish
                # whether the body actually exceeds the limit.
                continue

        return bytes(body), truncated

    # ========================================================
    # RESPONSE CONSTRUCTION
    # ========================================================

    def _build_result(
        self,
        *,
        requested_url: str,
        method: str,
        response: httpx.Response,
        body: bytes,
        body_truncated: bool,
        started_at: str,
        request_started: float,
        headers_received: float,
        body_completed: float,
        retry_count: int,
        retry_history: list[dict[str, Any]],
        diagnostics: list[FetchDiagnostic],
    ) -> FetchResult:
        """Construct the complete response record."""

        headers = dict(response.headers)

        header_items = tuple(
            response.headers.multi_items()
        )

        content_type, charset = _extract_content_type(
            headers
        )

        content_length = _extract_content_length(
            headers
        )

        redirect_chain = _capture_redirect_chain(
            response
        )

        final_url = str(response.url)

        total_seconds = (
            body_completed - request_started
        )

        ttfb_seconds = (
            headers_received - request_started
        )

        download_seconds = max(
            body_completed - headers_received,
            0.0,
        )

        return FetchResult(
            requested_url=requested_url,
            method=method,
            status_code=response.status_code,
            reason_phrase=response.reason_phrase,
            final_url=final_url,
            response_headers=headers,
            header_items=header_items,
            body=body,
            content_type=content_type,
            charset=charset,
            content_encoding=headers.get(
                "content-encoding"
            ),
            content_length_header=content_length,
            response_bytes=len(body),
            body_truncated=body_truncated,
            protocol=response.http_version,
            redirect_chain=redirect_chain,
            retry_count=retry_count,
            retry_history=retry_history,
            diagnostics=diagnostics,
            started_at=started_at,
            completed_at=utc_now(),
            ttfb_ms=_milliseconds(ttfb_seconds),
            download_ms=_milliseconds(download_seconds),
            total_ms=_milliseconds(total_seconds),
        )

    # ========================================================
    # MAIN FETCH METHOD
    # ========================================================

    async def fetch(
        self,
        url: str,
        *,
        method: str = "GET",
        headers: Mapping[str, str] | None = None,
        params: Mapping[str, Any] | None = None,
        max_retries: int | None = None,
        max_redirects: int | None = None,
        max_response_bytes: int | None = None,
        timeout: float | None = None,
        follow_redirects: bool | None = None,
    ) -> FetchResult:
        """
        Fetch one HTTP resource asynchronously.

        Parameters:
            url:
                Requested HTTP/HTTPS URL.

            method:
                GET, HEAD or another HTTP method.

            headers:
                Additional request headers.

            params:
                Optional query parameters.

            max_retries:
                Per-request retry override.

            max_redirects:
                Per-request redirect limit.

            max_response_bytes:
                Maximum decoded response body size.

            timeout:
                Per-request overall timeout value.

            follow_redirects:
                Whether HTTP redirects should be followed.

        Returns:
            FetchResult containing response evidence,
            timings, redirects, retry history and diagnostics.

        Network failures are returned as structured results
        instead of aborting the entire crawl.
        """

        started_at = utc_now()

        request_started = time.perf_counter()

        request_method = str(method).strip().upper()

        diagnostics: list[FetchDiagnostic] = []

        retry_history: list[dict[str, Any]] = []

        # ----------------------------------------------------
        # Validate request URL.
        # ----------------------------------------------------

        try:

            request_url = validate_request_url(url)

        except InvalidRequestURLError as exc:

            return FetchResult(
                requested_url=str(url),
                method=request_method,
                error_category="invalid_url",
                error_message=str(exc),
                started_at=started_at,
                completed_at=utc_now(),
                total_ms=_milliseconds(
                    time.perf_counter() - request_started
                ),
            )

        if not request_method.isalpha():

            return FetchResult(
                requested_url=request_url,
                method=request_method,
                error_category="invalid_method",
                error_message="Invalid HTTP method.",
                started_at=started_at,
                completed_at=utc_now(),
            )

        # ----------------------------------------------------
        # Resolve per-request settings.
        # ----------------------------------------------------

        retries = (
            self.max_retries
            if max_retries is None
            else _positive_integer(
                max_retries,
                "max_retries",
                allow_zero=True,
            )
        )

        redirects = (
            self.max_redirects
            if max_redirects is None
            else _positive_integer(
                max_redirects,
                "max_redirects",
                allow_zero=True,
            )
        )

        response_limit = (
            self.max_response_bytes
            if max_response_bytes is None
            else _positive_integer(
                max_response_bytes,
                "max_response_bytes",
            )
        )

        redirect_setting = (
            self.follow_redirects
            if follow_redirects is None
            else _strict_boolean(
                follow_redirects,
                "follow_redirects",
            )
        )

        if timeout is not None:

            request_timeout = httpx.Timeout(
                _positive_float(
                    timeout,
                    "timeout",
                )
            )

        else:

            request_timeout = None

        request_headers = dict(headers or {})

        # ----------------------------------------------------
        # HTTP client.
        # ----------------------------------------------------

        try:

            client = await self._get_client()

        except Exception as exc:

            return FetchResult(
                requested_url=request_url,
                method=request_method,
                error_category="client_initialization_error",
                error_message=str(exc),
                started_at=started_at,
                completed_at=utc_now(),
            )

        # ----------------------------------------------------
        # Statistics.
        # ----------------------------------------------------

        async with self._statistics_lock:
            self._statistics["requests_started"] += 1

        # ----------------------------------------------------
        # Request attempts.
        # ----------------------------------------------------

        last_result: FetchResult | None = None

        for attempt in range(1, retries + 2):

            attempt_started = time.perf_counter()

            response: httpx.Response | None = None

            try:

                # --------------------------------------------
                # Send HTTP request and follow redirects.
                # --------------------------------------------

                async with client.stream(
                    request_method,
                    request_url,
                    headers=request_headers,
                    params=params,
                    timeout=request_timeout,
                    follow_redirects=redirect_setting,
                ) as response:

                    headers_received = time.perf_counter()

                    status_code = response.status_code

                    response_headers = dict(
                        response.headers
                    )

                    retry_after = _retry_after_seconds(
                        response_headers.get("retry-after")
                    )

                    retryable_status = (
                        self._can_retry_status(
                            status_code,
                            request_method,
                        )
                    )

                    should_retry = (
                        retryable_status
                        and attempt <= retries
                    )

                    # ----------------------------------------
                    # Retry temporary HTTP responses.
                    # ----------------------------------------

                    if should_retry:

                        delay = self._backoff_delay(
                            attempt,
                            retry_after,
                        )

                        retry_history.append({
                            "attempt": attempt,
                            "status_code": status_code,
                            "reason": "retryable_http_status",
                            "retry_after_seconds": retry_after,
                            "delay_seconds": delay,
                        })

                        diagnostics.append(
                            FetchDiagnostic(
                                category="http_retry",
                                message=(
                                    f"HTTP {status_code}; "
                                    "retrying request."
                                ),
                                attempt=attempt,
                                retryable=True,
                                details={
                                    "retry_after": retry_after,
                                    "delay_seconds": delay,
                                },
                            )
                        )

                        async with self._statistics_lock:
                            self._statistics["requests_retried"] += 1

                        # Release the streaming response and its
                        # connection before waiting for the retry.
                        await response.aclose()

                        await asyncio.sleep(delay)

                        continue

                    # ----------------------------------------
                    # Read final response body.
                    # ----------------------------------------

                    body, truncated = await self._read_response_body(
                        response,
                        max_bytes=response_limit,
                        method=request_method,
                    )

                    body_completed = time.perf_counter()

                    last_result = self._build_result(
                        requested_url=request_url,
                        method=request_method,
                        response=response,
                        body=body,
                        body_truncated=truncated,
                        started_at=started_at,
                        request_started=request_started,
                        headers_received=headers_received,
                        body_completed=body_completed,
                        retry_count=len(retry_history),
                        retry_history=retry_history,
                        diagnostics=diagnostics,
                    )

                    # ----------------------------------------
                    # HTTP status diagnostics.
                    # ----------------------------------------

                    category = classify_http_status(
                        status_code
                    )

                    if category:

                        last_result.error_category = category

                        last_result.error_message = (
                            f"HTTP {status_code} "
                            f"{response.reason_phrase}"
                        )

                        diagnostics.append(
                            FetchDiagnostic(
                                category=category,
                                message=last_result.error_message,
                                attempt=attempt,
                                retryable=False,
                                details={
                                    "status_code": status_code,
                                    "final_url": str(response.url),
                                },
                            )
                        )

                    if truncated:

                        diagnostics.append(
                            FetchDiagnostic(
                                category="response_truncated",
                                message=(
                                    "Response body exceeded the "
                                    "configured decoded-size limit."
                                ),
                                attempt=attempt,
                                details={
                                    "maximum_bytes": response_limit,
                                    "captured_bytes": len(body),
                                },
                            )
                        )

                    break

            except httpx.TooManyRedirects as exc:

                category = "redirect_limit"

                message = str(exc)

                diagnostics.append(
                    FetchDiagnostic(
                        category=category,
                        message=message,
                        attempt=attempt,
                    )
                )

                last_result = FetchResult(
                    requested_url=request_url,
                    method=request_method,
                    retry_count=len(retry_history),
                    retry_history=retry_history,
                    diagnostics=diagnostics,
                    error_category=category,
                    error_message=message,
                    started_at=started_at,
                    completed_at=utc_now(),
                    total_ms=_milliseconds(
                        time.perf_counter() - request_started
                    ),
                )

                break

            except httpx.HTTPError as exc:

                category = classify_http_error(exc)

                message = str(exc)

                retryable_error = (
                    self._can_retry_method(request_method)
                    and not isinstance(
                        exc,
                        (
                            httpx.InvalidURL,
                            httpx.UnsupportedProtocol,
                            httpx.TooManyRedirects,
                        ),
                    )
                )

                should_retry = (
                    retryable_error
                    and attempt <= retries
                )

                if should_retry:

                    delay = self._backoff_delay(
                        attempt
                    )

                    retry_history.append({
                        "attempt": attempt,
                        "error_category": category,
                        "error_message": message,
                        "delay_seconds": delay,
                    })

                    diagnostics.append(
                        FetchDiagnostic(
                            category=category,
                            message=message,
                            attempt=attempt,
                            retryable=True,
                            details={
                                "delay_seconds": delay,
                            },
                        )
                    )

                    await self._record_retry_metrics(
                        delay
                    )

                    await asyncio.sleep(delay)

                    continue

                diagnostics.append(
                    FetchDiagnostic(
                        category=category,
                        message=message,
                        attempt=attempt,
                        retryable=False,
                    )
                )

                last_result = FetchResult(
                    requested_url=request_url,
                    method=request_method,
                    retry_count=len(retry_history),
                    retry_history=retry_history,
                    diagnostics=diagnostics,
                    error_category=category,
                    error_message=message,
                    started_at=started_at,
                    completed_at=utc_now(),
                    total_ms=_milliseconds(
                        time.perf_counter() - request_started
                    ),
                )

                break

            except asyncio.CancelledError:
                # Cancellation must propagate to the scheduler.
                raise

            except Exception as exc:

                category = "unexpected_fetch_error"

                diagnostics.append(
                    FetchDiagnostic(
                        category=category,
                        message=str(exc),
                        attempt=attempt,
                    )
                )

                last_result = FetchResult(
                    requested_url=request_url,
                    method=request_method,
                    retry_count=len(retry_history),
                    retry_history=retry_history,
                    diagnostics=diagnostics,
                    error_category=category,
                    error_message=str(exc),
                    started_at=started_at,
                    completed_at=utc_now(),
                    total_ms=_milliseconds(
                        time.perf_counter() - request_started
                    ),
                )

                break

        # ----------------------------------------------------
        # Defensive fallback.
        # ----------------------------------------------------

        if last_result is None:

            last_result = FetchResult(
                requested_url=request_url,
                method=request_method,
                retry_count=len(retry_history),
                retry_history=retry_history,
                diagnostics=diagnostics,
                error_category="fetch_incomplete",
                error_message=(
                    "Request ended without a complete response."
                ),
                started_at=started_at,
                completed_at=utc_now(),
            )

        # ----------------------------------------------------
        # Final statistics.
        # ----------------------------------------------------

        async with self._statistics_lock:

            self._statistics["requests_completed"] += 1

            if not last_result.success:
                self._statistics["requests_failed"] += 1

            if last_result.is_http_success:
                self._statistics["http_successes"] += 1

            if (
                last_result.status_code is not None
                and last_result.status_code >= 400
            ):
                self._statistics["http_errors"] += 1

            if last_result.status_code == 429:
                self._statistics["http_429_responses"] += 1

            if last_result.is_blocked:
                self._statistics["access_denied"] += 1

            if last_result.redirect_count:
                self._statistics["redirected_requests"] += 1

            if last_result.body_truncated:
                self._statistics["truncated_responses"] += 1

        return last_result

    # ========================================================
    # CONVENIENCE METHODS
    # ========================================================

    async def fetch_page(
        self,
        url: str,
        **kwargs: Any,
    ) -> FetchResult:
        """Fetch a web page using GET."""

        return await self.fetch(
            url,
            method="GET",
            **kwargs,
        )

    async def head(
        self,
        url: str,
        **kwargs: Any,
    ) -> FetchResult:
        """Fetch response headers without downloading a body."""

        return await self.fetch(
            url,
            method="HEAD",
            **kwargs,
        )

    async def get(
        self,
        url: str,
        **kwargs: Any,
    ) -> FetchResult:
        """Perform a GET request."""

        return await self.fetch(
            url,
            method="GET",
            **kwargs,
        )

    # ========================================================
    # STATISTICS
    # ========================================================

    def get_statistics(self) -> dict[str, int | float]:
        """Return a snapshot of HTTP fetching statistics."""

        return dict(self._statistics)


# ============================================================
# FACTORY
# ============================================================

def create_fetcher(
    settings: Any = None,
    *,
    client: httpx.AsyncClient | None = None,
) -> HTTPFetcher:
    """Create a configured HTTPFetcher."""

    return HTTPFetcher(
        settings,
        client=client,
    )


# ============================================================
# PUBLIC EXPORTS
# ============================================================

__all__ = [
    "HTTPFetcher",
    "FetchResult",
    "FetchDiagnostic",
    "RedirectHop",
    "FetcherError",
    "FetchConfigurationError",
    "InvalidRequestURLError",
    "ResponseSizeLimitError",
    "validate_request_url",
    "classify_http_error",
    "classify_http_status",
    "create_fetcher",
]
