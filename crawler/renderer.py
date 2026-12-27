
"""
SEO Auditor - Playwright Browser Renderer

File: crawler/renderer.py
Module: F025

Responsibilities:
- Manage Playwright and Chromium lifecycle.
- Reuse browser and browser context.
- Render JavaScript-enabled pages.
- Capture rendered DOM and visible text.
- Capture page titles and final URLs.
- Capture HTTP navigation status and redirects.
- Record browser console errors and warnings.
- Record JavaScript page errors.
- Observe browser requests and responses.
- Record failed network requests.
- Capture navigation and rendering timings.
- Enforce browser rendering concurrency.
- Handle navigation and readiness timeouts.
- Preserve partial results and diagnostics.
- Close browser resources safely.

Integration:
- F023 crawler/fetcher.py handles HTTP fetching.
- F024 crawler/scheduler.py handles crawl scheduling.
- F025 crawler/renderer.py handles browser rendering.

Python: 3.11+
Browser library: Playwright (optional until rendering is enabled).

This module does not bypass CAPTCHA, authentication,
WAF protections or other website access restrictions.
"""

from __future__ import annotations

import asyncio
import inspect
import math
import time

from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from typing import Any, Iterable, Mapping
from urllib.parse import urlsplit


# ============================================================
# DEFAULT SETTINGS
# ============================================================

DEFAULT_HEADLESS = True

DEFAULT_BROWSER = "chromium"

DEFAULT_RENDER_CONCURRENCY = 3

DEFAULT_NAVIGATION_TIMEOUT = 45000

DEFAULT_READINESS_TIMEOUT = 15000

DEFAULT_WAIT_UNTIL = "domcontentloaded"

DEFAULT_POST_LOAD_WAIT_MS = 0

DEFAULT_VIEWPORT_WIDTH = 1366

DEFAULT_VIEWPORT_HEIGHT = 768

DEFAULT_LOCALE = "en-US"

DEFAULT_USER_AGENT = "SEO-Auditor"

# Browser evidence is bounded by default to prevent unbounded result growth.
DEFAULT_MAX_OBSERVED_REQUESTS = 5000

DEFAULT_MAX_CONSOLE_MESSAGES = 500

DEFAULT_MAX_RENDERED_DOM_BYTES = 5 * 1024 * 1024

MAX_BROWSER_TIMEOUT_MS = 120000

MAX_POST_LOAD_WAIT_MS = 10000


# ============================================================
# EXCEPTIONS
# ============================================================

class RendererError(Exception):
    """Base browser renderer exception."""


class RendererConfigurationError(RendererError):
    """Invalid renderer configuration."""


class RendererStartupError(RendererError):
    """Playwright or browser startup failure."""


class RendererClosedError(RendererError):
    """Operation attempted after renderer shutdown."""


# ============================================================
# HELPERS
# ============================================================

def utc_now() -> str:
    """Return the current UTC timestamp."""

    return datetime.now(timezone.utc).isoformat()


def elapsed_ms(start: float) -> float:
    """Return elapsed monotonic time in milliseconds."""

    return round(
        (time.perf_counter() - start) * 1000,
        3,
    )


def get_setting(
    settings: Any,
    names: str | tuple[str, ...],
    default: Any,
) -> Any:
    """Read a setting from dictionaries or settings objects."""

    if isinstance(names, str):

        names = (names,)

    for name in names:

        if isinstance(settings, Mapping):

            if name in settings:

                return settings[name]

        if settings is not None and hasattr(settings, name):

            return getattr(settings, name)

    if settings is not None:

        model_dump = getattr(
            settings,
            "model_dump",
            None,
        )

        if callable(model_dump):

            try:

                values = model_dump()

                for name in names:

                    if name in values:

                        return values[name]

            except Exception:
                pass

    return default


def validate_positive_int(
    value: Any,
    name: str,
    *,
    allow_zero: bool = False,
) -> int:
    """Validate integer configuration."""

    if isinstance(value, bool) or not isinstance(value, int):

        raise RendererConfigurationError(
            f"{name} must be an integer."
        )

    if value < 0 or (value == 0 and not allow_zero):

        raise RendererConfigurationError(
            f"{name} must be "
            f"{'non-negative' if allow_zero else 'positive'}."
        )

    return value


def validate_timeout(
    value: Any,
    name: str,
) -> float:
    """Validate a finite timeout in milliseconds."""

    if isinstance(value, bool):

        raise RendererConfigurationError(
            f"{name} must be numeric."
        )

    try:

        result = float(value)

    except (TypeError, ValueError) as exc:

        raise RendererConfigurationError(
            f"{name} must be numeric."
        ) from exc

    if (
        not math.isfinite(result)
        or result <= 0
        or result > MAX_BROWSER_TIMEOUT_MS
    ):

        raise RendererConfigurationError(
            f"{name} must be greater than zero and no more than "
            f"{MAX_BROWSER_TIMEOUT_MS} milliseconds."
        )

    return result

def validate_positive_float(
    value: Any,
    name: str,
) -> float:
    """Validate a finite positive floating-point setting."""

    if isinstance(value, bool):

        raise RendererConfigurationError(
            f"{name} must be numeric."
        )

    try:

        result = float(value)

    except (TypeError, ValueError) as exc:

        raise RendererConfigurationError(
            f"{name} must be numeric."
        ) from exc

    if not math.isfinite(result) or result <= 0:

        raise RendererConfigurationError(
            f"{name} must be a finite number greater than zero."
        )

    return result


def validate_url(url: str) -> str:
    """Validate an absolute HTTP or HTTPS URL."""

    if not isinstance(url, str) or not url.strip():

        raise ValueError(
            "URL must be a non-empty string."
        )

    value = url.strip()

    parsed = urlsplit(value)

    if (
        parsed.scheme.lower() not in {"http", "https"}
        or not parsed.hostname
    ):

        raise ValueError(
            "Only absolute HTTP and HTTPS URLs are supported."
        )

    try:

        _ = parsed.port

    except ValueError as exc:

        raise ValueError(
            f"Invalid URL port: {exc}"
        ) from exc

    return value


def safe_value(value: Any) -> Any:
    """Convert common browser values into serializable values."""

    if value is None:

        return None

    if isinstance(
        value,
        (str, int, float, bool),
    ):

        return value

    return str(value)

def _truncate_utf8(
    value: str,
    max_bytes: int,
) -> tuple[str, int, bool]:
    """Limit stored UTF-8 text without returning a broken code point."""

    encoded = value.encode(
        "utf-8",
        errors="replace",
    )

    actual_bytes = len(encoded)

    if actual_bytes <= max_bytes:
        return value, actual_bytes, False

    truncated = encoded[:max_bytes].decode(
        "utf-8",
        errors="ignore",
    )

    return truncated, actual_bytes, True


# ============================================================
# RESULT MODELS
# ============================================================

@dataclass(slots=True)
class BrowserRequestRecord:
    """A request observed by the browser."""

    url: str

    method: str

    resource_type: str

    is_navigation: bool = False

    is_redirected_request: bool = False

    redirected_from: str | None = None

    timestamp: str = field(default_factory=utc_now)

    def to_dict(self) -> dict[str, Any]:

        return asdict(self)


@dataclass(slots=True)
class BrowserResponseRecord:
    """A response observed by the browser."""

    url: str

    status: int

    status_text: str

    resource_type: str

    content_type: str = ""

    content_length: str = ""

    from_service_worker: bool = False

    timestamp: str = field(default_factory=utc_now)

    def to_dict(self) -> dict[str, Any]:

        return asdict(self)


@dataclass(slots=True)
class BrowserConsoleRecord:
    """A console message emitted by a browser page."""

    message_type: str

    text: str

    url: str = ""

    line_number: int | None = None

    column_number: int | None = None

    timestamp: str = field(default_factory=utc_now)

    def to_dict(self) -> dict[str, Any]:

        return asdict(self)


@dataclass(slots=True)
class BrowserPageError:
    """A JavaScript or browser page exception."""

    message: str

    name: str = ""

    stack: str = ""

    timestamp: str = field(default_factory=utc_now)

    def to_dict(self) -> dict[str, Any]:

        return asdict(self)


@dataclass(slots=True)
class BrowserFailedRequest:
    """A network request that failed."""

    url: str

    method: str

    resource_type: str

    failure: str

    timestamp: str = field(default_factory=utc_now)

    def to_dict(self) -> dict[str, Any]:

        return asdict(self)


@dataclass(slots=True)
class RenderDiagnostic:
    """A rendering warning, error or partial-result explanation."""

    category: str

    message: str

    timestamp: str = field(default_factory=utc_now)

    details: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:

        return asdict(self)


@dataclass(slots=True)
class RenderResult:
    """
    Complete result of one browser rendering operation.

    rendered_html:
        Rendered DOM after JavaScript execution.

    rendered_text:
        Visible text extracted from the rendered page.

    Source HTTP HTML should remain a separate dataset
    supplied by F023.
    """

    requested_url: str

    final_url: str

    rendered: bool

    rendered_html: str = ""

    rendered_text: str = ""

    page_title: str = ""

    navigation_status: int | None = None

    navigation_status_text: str = ""

    redirect_chain: list[str] = field(
        default_factory=list
    )

    navigation_timing_ms: float | None = None

    rendering_duration_ms: float = 0.0

    total_duration_ms: float = 0.0

    dom_bytes: int = 0

    dom_truncated: bool = False

    rendered_dom_available: bool = False

    readiness_state: str = ""

    navigation_timeout: bool = False

    readiness_timeout: bool = False

    browser_requests: list[BrowserRequestRecord] = field(
        default_factory=list
    )

    browser_responses: list[BrowserResponseRecord] = field(
        default_factory=list
    )

    console_messages: list[BrowserConsoleRecord] = field(
        default_factory=list
    )

    console_errors: list[BrowserConsoleRecord] = field(
        default_factory=list
    )

    page_errors: list[BrowserPageError] = field(
        default_factory=list
    )

    failed_requests: list[BrowserFailedRequest] = field(
        default_factory=list
    )

    diagnostics: list[RenderDiagnostic] = field(
        default_factory=list
    )

    render_profile: dict[str, Any] = field(
        default_factory=dict
    )

    error_category: str | None = None

    error_message: str | None = None

    started_at: str = field(default_factory=utc_now)

    completed_at: str = field(default_factory=utc_now)

    def to_dict(
        self,
        *,
        include_html: bool = True,
        include_text: bool = True,
    ) -> dict[str, Any]:
        """Return an export-ready representation."""

        data = asdict(self)

        if not include_html:

            data.pop("rendered_html", None)

        if not include_text:

            data.pop("rendered_text", None)

        return data


# ============================================================
# PLAYWRIGHT RENDERER
# ============================================================

class BrowserRenderer:
    """
    Reusable asynchronous Playwright renderer.

    Example:

        async with BrowserRenderer(settings) as renderer:

            result = await renderer.render(
                "https://example.com"
            )

            print(result.final_url)
            print(result.page_title)
            print(result.rendered_html)

    The renderer launches one browser process and reuses
    a browser context across page-rendering operations.

    Each rendering operation receives its own page.

    Playwright is imported lazily so applications can use
    HTTP-only crawling without importing browser dependencies.
    """

    def __init__(
        self,
        settings: Any = None,
        *,
        browser_type: str | None = None,
        on_result: Any = None,
    ) -> None:

        self.settings = settings or {}

        # ----------------------------------------------------
        # Browser configuration
        # ----------------------------------------------------

        self.browser_type_name = str(
            browser_type
            or get_setting(
                self.settings,
                (
                    "browser",
                    "browser_type",
                ),
                DEFAULT_BROWSER,
            )
        ).lower()

        if self.browser_type_name not in {
            "chromium",
            "firefox",
            "webkit",
        }:

            raise RendererConfigurationError(
                "browser_type must be chromium, firefox or webkit."
            )

        self.headless = get_setting(
            self.settings,
            ("headless", "browser_headless"),
            DEFAULT_HEADLESS,
        )

        if not isinstance(self.headless, bool):

            raise RendererConfigurationError(
                "headless must be True or False."
            )

        # ----------------------------------------------------
        # Concurrency
        # ----------------------------------------------------

        self.concurrency = validate_positive_int(
            get_setting(
                self.settings,
                (
                    "render_concurrency",
                    "browser_concurrency",
                ),
                DEFAULT_RENDER_CONCURRENCY,
            ),
            "render_concurrency",
        )

        # ----------------------------------------------------
        # Timeouts
        # ----------------------------------------------------

        browser_timeout_seconds = get_setting(
            self.settings,
            "browser_timeout_seconds",
            None,
        )

        if browser_timeout_seconds is not None:

            self.navigation_timeout = validate_timeout(
                validate_positive_float(
                    browser_timeout_seconds,
                    "browser_timeout_seconds",
                ) * 1000,
                "navigation_timeout",
            )

        else:

            self.navigation_timeout = validate_timeout(
                get_setting(
                    self.settings,
                    (
                        "render_timeout",
                        "navigation_timeout",
                        "browser_timeout",
                    ),
                    DEFAULT_NAVIGATION_TIMEOUT,
                ),
                "navigation_timeout",
            )

        self.readiness_timeout = validate_timeout(
            get_setting(
                self.settings,
                "readiness_timeout",
                DEFAULT_READINESS_TIMEOUT,
            ),
            "readiness_timeout",
        )

        # ----------------------------------------------------
        # Readiness strategy
        # ----------------------------------------------------

        self.wait_until = str(
            get_setting(
                self.settings,
                (
                    "navigation_wait_until",
                    "wait_until",
                ),
                DEFAULT_WAIT_UNTIL,
            )
        ).lower()

        if self.wait_until not in {
            "commit",
            "domcontentloaded",
            "load",
            "networkidle",
        }:

            raise RendererConfigurationError(
                "wait_until must be commit, domcontentloaded, "
                "load or networkidle."
            )

        self.post_load_wait_ms = validate_positive_int(
            get_setting(
                self.settings,
                "post_load_wait_ms",
                DEFAULT_POST_LOAD_WAIT_MS,
            ),
            "post_load_wait_ms",
            allow_zero=True,
        )

        if self.post_load_wait_ms > MAX_POST_LOAD_WAIT_MS:

            raise RendererConfigurationError(
                f"post_load_wait_ms cannot exceed "
                f"{MAX_POST_LOAD_WAIT_MS} milliseconds."
            )

        self.ready_selector = get_setting(
            self.settings,
            (
                "render_ready_selector",
                "ready_selector",
            ),
            None,
        )

        # ----------------------------------------------------
        # Browser context
        # ----------------------------------------------------

        self.viewport_width = validate_positive_int(
            get_setting(
                self.settings,
                "viewport_width",
                DEFAULT_VIEWPORT_WIDTH,
            ),
            "viewport_width",
        )

        self.viewport_height = validate_positive_int(
            get_setting(
                self.settings,
                "viewport_height",
                DEFAULT_VIEWPORT_HEIGHT,
            ),
            "viewport_height",
        )

        self.device_scale_factor = validate_positive_float(
            get_setting(
                self.settings,
                "device_scale_factor",
                1.0,
            ),
            "device_scale_factor",
        )

        self.locale = str(
            get_setting(
                self.settings,
                "locale",
                DEFAULT_LOCALE,
            )
        )

        self.user_agent = str(
            get_setting(
                self.settings,
                ("user_agent", "crawler_user_agent"),
                DEFAULT_USER_AGENT,
            )
        )

        verify_tls = get_setting(
            self.settings,
            "verify_tls",
            None,
        )

        if verify_tls is not None:

            if not isinstance(verify_tls, bool):

                raise RendererConfigurationError(
                    "verify_tls must be boolean."
                )

            self.ignore_https_errors = not verify_tls

        else:

            self.ignore_https_errors = get_setting(
                self.settings,
                "ignore_https_errors",
                False,
            )

        if not isinstance(self.ignore_https_errors, bool):

            raise RendererConfigurationError(
                "ignore_https_errors must be boolean."
            )

        # ----------------------------------------------------
        # Browser evidence controls
        # ----------------------------------------------------

        self.capture_console_errors = get_setting(
            self.settings,
            "capture_console_errors",
            True,
        )

        self.capture_failed_requests = get_setting(
            self.settings,
            "capture_failed_requests",
            True,
        )

        self.capture_browser_resources = get_setting(
            self.settings,
            "capture_browser_resources",
            True,
        )

        for setting_name in (
            "capture_console_errors",
            "capture_failed_requests",
            "capture_browser_resources",
        ):

            if not isinstance(
                getattr(self, setting_name),
                bool,
            ):

                raise RendererConfigurationError(
                    f"{setting_name} must be boolean."
                )

        # ----------------------------------------------------
        # Resource capture limits
        # ----------------------------------------------------

        self.max_observed_requests = validate_positive_int(
            get_setting(
                self.settings,
                "max_observed_requests",
                DEFAULT_MAX_OBSERVED_REQUESTS,
            ),
            "max_observed_requests",
            allow_zero=True,
        )

        self.max_console_messages = validate_positive_int(
            get_setting(
                self.settings,
                "max_console_messages",
                DEFAULT_MAX_CONSOLE_MESSAGES,
            ),
            "max_console_messages",
            allow_zero=True,
        )

        self.max_rendered_dom_bytes = validate_positive_int(
            get_setting(
                self.settings,
                "max_rendered_dom_bytes",
                DEFAULT_MAX_RENDERED_DOM_BYTES,
            ),
            "max_rendered_dom_bytes",
        )

        # Zero means unlimited for request and console event counts.
        # Rendered DOM storage always has a finite byte limit.

        # ----------------------------------------------------
        # Optional result callback
        # ----------------------------------------------------

        self.on_result = on_result

        # ----------------------------------------------------
        # Runtime resources
        # ----------------------------------------------------

        self._playwright: Any = None

        self._browser: Any = None

        self._context: Any = None

        self._render_semaphore = asyncio.Semaphore(
            self.concurrency
        )

        self._lifecycle_lock = asyncio.Lock()

        self._started = False

        self._closed = False

        self._startup_error: str | None = None

    # ========================================================
    # STARTUP
    # ========================================================

    async def start(self) -> "BrowserRenderer":
        """
        Start Playwright, browser and reusable context.

        Safe to call repeatedly while already started.
        """

        async with self._lifecycle_lock:

            if self._closed:

                raise RendererClosedError(
                    "Renderer has already been closed."
                )

            if self._started:

                return self

            try:

                try:

                    from playwright.async_api import (
                        async_playwright,
                    )

                except ImportError as exc:

                    raise RendererStartupError(
                        "Playwright is not installed. "
                        "Install it inside the project virtual "
                        "environment with: "
                        "python -m pip install playwright"
                    ) from exc

                self._playwright = await (
                    async_playwright().start()
                )

                browser_factory = getattr(
                    self._playwright,
                    self.browser_type_name,
                    None,
                )

                if browser_factory is None:

                    raise RendererStartupError(
                        f"Unsupported browser: "
                        f"{self.browser_type_name}"
                    )

                self._browser = await browser_factory.launch(
                    headless=self.headless,
                )

                self._context = (
                    await self._browser.new_context(
                        viewport={
                            "width": self.viewport_width,
                            "height": self.viewport_height,
                        },
                        device_scale_factor=self.device_scale_factor,
                        locale=self.locale,
                        user_agent=self.user_agent,
                        ignore_https_errors=(
                            self.ignore_https_errors
                        ),
                    )
                )

                self._started = True

                return self

            except Exception as exc:

                self._startup_error = str(exc)

                await self._cleanup_resources()

                if isinstance(exc, RendererError):

                    raise

                raise RendererStartupError(
                    f"Could not start browser renderer: {exc}"
                ) from exc

    # ========================================================
    # RUNTIME STATUS
    # ========================================================

    @property
    def is_started(self) -> bool:

        return self._started

    @property
    def is_closed(self) -> bool:

        return self._closed

    @property
    def browser(self) -> Any:

        return self._browser

    @property
    def context(self) -> Any:

        return self._context

    # ========================================================
    # REQUEST OBSERVATION
    # ========================================================

    def _capture_request(
        self,
        request: Any,
        result: RenderResult,
    ) -> None:
        """Record a browser request without downloading its body."""

        if (
            self.max_observed_requests
            and len(result.browser_requests)
            >= self.max_observed_requests
        ):

            return

        redirected_from = getattr(
            request,
            "redirected_from",
            None,
        )

        result.browser_requests.append(
            BrowserRequestRecord(
                url=str(request.url),
                method=str(request.method),
                resource_type=str(request.resource_type),
                is_navigation=bool(
                    request.is_navigation_request()
                ),
                is_redirected_request=(
                    redirected_from is not None
                ),
                redirected_from=(
                    str(redirected_from.url)
                    if redirected_from is not None
                    else None
                ),
            )
        )

    def _capture_response(
        self,
        response: Any,
        result: RenderResult,
    ) -> None:
        """Record response metadata within the configured event limit."""

        if (
            self.max_observed_requests
            and len(result.browser_responses)
            >= self.max_observed_requests
        ):

            return

        request = response.request

        headers = {}

        try:

            headers = response.headers or {}

        except Exception:
            pass

        result.browser_responses.append(
            BrowserResponseRecord(
                url=str(response.url),
                status=int(response.status),
                status_text=str(response.status_text),
                resource_type=str(request.resource_type),
                content_type=str(
                    headers.get("content-type", "")
                ),
                content_length=str(
                    headers.get("content-length", "")
                ),
                from_service_worker=bool(
                    getattr(
                        response,
                        "from_service_worker",
                        False,
                    )
                ),
            )
        )

    def _capture_failed_request(
        self,
        request: Any,
        result: RenderResult,
    ) -> None:
        """Record failed network requests within the event limit."""

        if (
            self.max_observed_requests
            and len(result.failed_requests)
            >= self.max_observed_requests
        ):

            return

        failure = getattr(
            request,
            "failure",
            None,
        )

        if failure is None:

            failure = "Request failed without a reported reason."

        result.failed_requests.append(
            BrowserFailedRequest(
                url=str(request.url),
                method=str(request.method),
                resource_type=str(request.resource_type),
                failure=str(failure),
            )
        )

    # ========================================================
    # CONSOLE AND JAVASCRIPT ERRORS
    # ========================================================

    def _capture_console(
        self,
        message: Any,
        result: RenderResult,
    ) -> None:
        """Capture browser console output."""

        if (
            self.max_console_messages
            and len(result.console_messages)
            >= self.max_console_messages
        ):

            return

        location = getattr(
            message,
            "location",
            {},
        ) or {}

        record = BrowserConsoleRecord(
            message_type=str(message.type),
            text=str(message.text),
            url=str(location.get("url", "")),
            line_number=location.get("lineNumber"),
            column_number=location.get("columnNumber"),
        )

        result.console_messages.append(record)

        if record.message_type == "error":

            result.console_errors.append(record)

    def _capture_page_error(
        self,
        error: Any,
        result: RenderResult,
    ) -> None:
        """Capture unhandled JavaScript errors within the console limit."""

        if (
            self.max_console_messages
            and len(result.page_errors)
            >= self.max_console_messages
        ):

            return

        result.page_errors.append(
            BrowserPageError(
                message=str(error),
                name=str(
                    getattr(error, "name", "")
                ),
                stack=str(
                    getattr(error, "stack", "")
                ),
            )
        )

    # ========================================================
    # REDIRECT CHAIN
    # ========================================================

    @staticmethod
    def _get_redirect_chain(
        response: Any,
    ) -> list[str]:
        """Walk the navigation request redirect history."""

        if response is None:

            return []

        try:

            request = response.request

            chain = []

            while request is not None:

                previous = getattr(
                    request,
                    "redirected_from",
                    None,
                )

                if previous is None:

                    break

                chain.append(str(previous.url))

                request = previous

            chain.reverse()

            return chain

        except Exception:

            return []

    # ========================================================
    # RENDER ONE PAGE
    # ========================================================

    async def render(
        self,
        url: str,
        *,
        wait_until: str | None = None,
        ready_selector: str | None = None,
        timeout_ms: float | None = None,
        post_load_wait_ms: int | None = None,
    ) -> RenderResult:
        """
        Render a URL and capture its browser observations.

        A navigation timeout does not automatically discard
        useful DOM that may already have loaded.

        Returns a RenderResult even when individual page
        navigation or rendering operations fail.
        """

        if self._closed:

            raise RendererClosedError(
                "Cannot render after renderer shutdown."
            )

        requested_url = validate_url(url)

        if not self._started:

            await self.start()

        selected_wait = (
            wait_until or self.wait_until
        ).lower()

        if selected_wait not in {
            "commit",
            "domcontentloaded",
            "load",
            "networkidle",
        }:

            raise RendererConfigurationError(
                f"Unsupported readiness strategy: {selected_wait}"
            )

        selected_timeout = (
            self.navigation_timeout
            if timeout_ms is None
            else validate_timeout(
                timeout_ms,
                "timeout_ms",
            )
        )

        selected_post_wait = (
            self.post_load_wait_ms
            if post_load_wait_ms is None
            else validate_positive_int(
                post_load_wait_ms,
                "post_load_wait_ms",
                allow_zero=True,
            )
        )

        if selected_post_wait > MAX_POST_LOAD_WAIT_MS:

            raise RendererConfigurationError(
                f"post_load_wait_ms cannot exceed "
                f"{MAX_POST_LOAD_WAIT_MS} milliseconds."
            )

        selected_selector = (
            ready_selector
            if ready_selector is not None
            else self.ready_selector
        )

        started_clock = time.perf_counter()

        result = RenderResult(
            requested_url=requested_url,
            final_url=requested_url,
            rendered=False,
            render_profile={
                "browser": self.browser_type_name,
                "headless": self.headless,
                "viewport_width": self.viewport_width,
                "viewport_height": self.viewport_height,
                "device_scale_factor": self.device_scale_factor,
                "wait_until": selected_wait,
                "navigation_timeout_ms": selected_timeout,
                "readiness_timeout_ms": self.readiness_timeout,
                "capture_browser_resources": (
                    self.capture_browser_resources
                ),
                "capture_failed_requests": (
                    self.capture_failed_requests
                ),
                "capture_console_errors": (
                    self.capture_console_errors
                ),
                "max_observed_requests": (
                    self.max_observed_requests
                ),
                "max_console_messages": (
                    self.max_console_messages
                ),
                "max_rendered_dom_bytes": (
                    self.max_rendered_dom_bytes
                ),
            },
            started_at=utc_now(),
        )

        # ----------------------------------------------------
        # Acquire browser rendering capacity
        # ----------------------------------------------------

        async with self._render_semaphore:

            if self._closed:

                raise RendererClosedError(
                    "Renderer was closed before rendering."
                )

            page = None

            navigation_start = time.perf_counter()

            try:

                page = await self._context.new_page()

                page.set_default_navigation_timeout(
                    selected_timeout
                )

                page.set_default_timeout(
                    self.readiness_timeout
                )

                # ------------------------------------------------
                # Register browser event listeners
                # ------------------------------------------------

                if self.capture_browser_resources:

                    page.on(
                        "request",
                        lambda request: self._capture_request(
                            request,
                            result,
                        ),
                    )

                    page.on(
                        "response",
                        lambda response: self._capture_response(
                            response,
                            result,
                        ),
                    )

                if self.capture_failed_requests:

                    page.on(
                        "requestfailed",
                        lambda request: self._capture_failed_request(
                            request,
                            result,
                        ),
                    )

                if self.capture_console_errors:

                    page.on(
                        "console",
                        lambda message: self._capture_console(
                            message,
                            result,
                        ),
                    )

                page.on(
                    "pageerror",
                    lambda error: self._capture_page_error(
                        error,
                        result,
                    ),
                )

                # ------------------------------------------------
                # Navigation
                # ------------------------------------------------

                navigation_response = None

                navigation_error = None

                try:

                    navigation_response = await page.goto(
                        requested_url,
                        wait_until=selected_wait,
                        timeout=selected_timeout,
                    )

                except Exception as exc:

                    navigation_error = exc

                    result.navigation_timeout = (
                        "Timeout" in type(exc).__name__
                        or "timeout" in str(exc).lower()
                    )

                    result.diagnostics.append(
                        RenderDiagnostic(
                            category=(
                                "navigation_timeout"
                                if result.navigation_timeout
                                else "navigation_error"
                            ),
                            message=str(exc),
                            details={
                                "requested_url": requested_url,
                                "wait_until": selected_wait,
                                "timeout_ms": selected_timeout,
                            },
                        )
                    )

                result.navigation_timing_ms = elapsed_ms(
                    navigation_start
                )

                # ------------------------------------------------
                # Navigation response
                # ------------------------------------------------

                if navigation_response is not None:

                    result.navigation_status = int(
                        navigation_response.status
                    )

                    result.navigation_status_text = str(
                        navigation_response.status_text
                    )

                    result.redirect_chain = (
                        self._get_redirect_chain(
                            navigation_response
                        )
                    )

                # ------------------------------------------------
                # Final page URL
                # ------------------------------------------------

                try:

                    result.final_url = str(page.url)

                except Exception:
                    pass

                # ------------------------------------------------
                # Optional readiness selector
                # ------------------------------------------------

                if selected_selector:

                    try:

                        await page.locator(
                            selected_selector
                        ).first.wait_for(
                            state="visible",
                            timeout=self.readiness_timeout,
                        )

                    except Exception as exc:

                        result.readiness_timeout = (
                            "Timeout" in type(exc).__name__
                            or "timeout" in str(exc).lower()
                        )

                        result.diagnostics.append(
                            RenderDiagnostic(
                                category="readiness_selector_error",
                                message=str(exc),
                                details={
                                    "selector": selected_selector,
                                },
                            )
                        )

                # ------------------------------------------------
                # Optional post-load delay
                # ------------------------------------------------

                if selected_post_wait:

                    try:

                        await page.wait_for_timeout(
                            selected_post_wait
                        )

                    except Exception as exc:

                        result.diagnostics.append(
                            RenderDiagnostic(
                                "post_load_wait_error",
                                str(exc),
                            )
                        )

                # ------------------------------------------------
                # Readiness state
                # ------------------------------------------------

                try:

                    result.readiness_state = (
                        await page.evaluate(
                            "() => document.readyState"
                        )
                    )

                except Exception as exc:

                    result.diagnostics.append(
                        RenderDiagnostic(
                            "readiness_state_error",
                            str(exc),
                        )
                    )

                # ------------------------------------------------
                # Rendered DOM
                # ------------------------------------------------

                try:

                    html_start = time.perf_counter()

                    full_rendered_html = await page.content()

                    (
                        result.rendered_html,
                        result.dom_bytes,
                        result.dom_truncated,
                    ) = _truncate_utf8(
                        full_rendered_html,
                        self.max_rendered_dom_bytes,
                    )

                    if result.dom_truncated:

                        result.diagnostics.append(
                            RenderDiagnostic(
                                category="rendered_dom_truncated",
                                message=(
                                    "Rendered DOM exceeded the configured "
                                    "storage limit and was truncated."
                                ),
                                details={
                                    "actual_bytes": result.dom_bytes,
                                    "stored_limit_bytes": (
                                        self.max_rendered_dom_bytes
                                    ),
                                },
                            )
                        )

                    result.rendering_duration_ms = (
                        elapsed_ms(html_start)
                    )

                    result.rendered_dom_available = True

                    result.rendered = True

                except Exception as exc:

                    result.diagnostics.append(
                        RenderDiagnostic(
                            "dom_capture_error",
                            str(exc),
                        )
                    )

                # ------------------------------------------------
                # Page title
                # ------------------------------------------------

                try:

                    result.page_title = (
                        await page.title()
                    )

                except Exception as exc:

                    result.diagnostics.append(
                        RenderDiagnostic(
                            "title_capture_error",
                            str(exc),
                        )
                    )

                # ------------------------------------------------
                # Visible text
                # ------------------------------------------------

                try:

                    result.rendered_text = (
                        await page.locator(
                            "body"
                        ).inner_text(
                            timeout=self.readiness_timeout
                        )
                    )

                except Exception as exc:

                    result.diagnostics.append(
                        RenderDiagnostic(
                            "visible_text_capture_error",
                            str(exc),
                        )
                    )

                # ------------------------------------------------
                # Navigation failure classification
                # ------------------------------------------------

                if navigation_error is not None:

                    result.error_category = (
                        "navigation_timeout"
                        if result.navigation_timeout
                        else "navigation_error"
                    )

                    result.error_message = str(
                        navigation_error
                    )

                    # Preserve successfully captured partial DOM.

                elif (
                    navigation_response is None
                    and not result.rendered
                ):

                    result.error_category = (
                        "navigation_no_response"
                    )

                    result.error_message = (
                        "Navigation produced no response "
                        "and no rendered DOM was captured."
                    )

                elif not result.rendered:

                    result.error_category = (
                        "rendered_dom_unavailable"
                    )

                    result.error_message = (
                        "Navigation completed but rendered DOM "
                        "could not be captured."
                    )

            except Exception as exc:

                result.error_category = (
                    "browser_render_error"
                )

                result.error_message = str(exc)

                result.diagnostics.append(
                    RenderDiagnostic(
                        "browser_render_error",
                        str(exc),
                    )
                )

            finally:

                # ------------------------------------------------
                # Close the individual page
                # ------------------------------------------------

                if page is not None:

                    try:

                        await page.close()

                    except Exception as exc:

                        result.diagnostics.append(
                            RenderDiagnostic(
                                "page_close_error",
                                str(exc),
                            )
                        )

                result.total_duration_ms = elapsed_ms(
                    started_clock
                )

                result.completed_at = utc_now()

        # ----------------------------------------------------
        # Result callback
        # ----------------------------------------------------

        if self.on_result is not None:

            try:

                callback_result = self.on_result(result)

                if inspect.isawaitable(callback_result):

                    await callback_result

            except Exception as exc:

                result.diagnostics.append(
                    RenderDiagnostic(
                        "result_callback_error",
                        str(exc),
                    )
                )

        return result

    # ========================================================
    # RENDER MULTIPLE URLS
    # ========================================================

    async def render_many(
        self,
        urls: Iterable[str],
        *,
        wait_until: str | None = None,
        ready_selector: str | None = None,
        timeout_ms: float | None = None,
    ) -> list[RenderResult]:
        """
        Render multiple URLs with bounded concurrency.

        Each URL produces its own result.

        A failure on one URL does not cancel other URLs.
        """

        if self._closed:

            raise RendererClosedError(
                "Renderer has already been closed."
            )

        await self.start()

        url_list = list(urls)

        async def render_one(
            url: str,
        ) -> RenderResult:

            try:

                return await self.render(
                    url,
                    wait_until=wait_until,
                    ready_selector=ready_selector,
                    timeout_ms=timeout_ms,
                )

            except Exception as exc:

                return RenderResult(
                    requested_url=str(url),
                    final_url=str(url),
                    rendered=False,
                    error_category="render_operation_error",
                    error_message=str(exc),
                    diagnostics=[
                        RenderDiagnostic(
                            "render_operation_error",
                            str(exc),
                        )
                    ],
                )

        return await asyncio.gather(
            *[
                render_one(url)
                for url in url_list
            ]
        )

    # ========================================================
    # RESOURCE CLEANUP
    # ========================================================

    async def _cleanup_resources(self) -> None:
        """Close browser context, browser and Playwright."""

        self._started = False

        if self._context is not None:

            try:

                await self._context.close()

            except Exception:
                pass

            self._context = None

        if self._browser is not None:

            try:

                await self._browser.close()

            except Exception:
                pass

            self._browser = None

        if self._playwright is not None:

            try:

                await self._playwright.stop()

            except Exception:
                pass

            self._playwright = None

    async def close(self) -> None:
        """
        Close browser resources safely.

        This method is idempotent.
        """

        async with self._lifecycle_lock:

            if self._closed:

                return

            self._closed = True

            await self._cleanup_resources()

    # ========================================================
    # CONTEXT MANAGER
    # ========================================================

    async def __aenter__(self) -> "BrowserRenderer":

        await self.start()

        return self

    async def __aexit__(
        self,
        exc_type: Any,
        exc_value: Any,
        traceback: Any,
    ) -> None:

        await self.close()


# ============================================================
# FACTORY
# ============================================================

def create_renderer(
    settings: Any = None,
    *,
    browser_type: str | None = None,
    on_result: Any = None,
) -> BrowserRenderer:
    """Create a configured browser renderer."""

    return BrowserRenderer(
        settings,
        browser_type=browser_type,
        on_result=on_result,
    )


# ============================================================
# CONVENIENCE FUNCTION
# ============================================================

async def render_url(
    url: str,
    settings: Any = None,
    **kwargs: Any,
) -> RenderResult:
    """
    Render one URL using a temporary browser lifecycle.

    Use BrowserRenderer directly when rendering multiple
    pages so the browser process can be reused.
    """

    async with BrowserRenderer(settings) as renderer:

        return await renderer.render(
            url,
            **kwargs,
        )


# ============================================================
# PUBLIC EXPORTS
# ============================================================

__all__ = [
    "BrowserRenderer",
    "RenderResult",
    "BrowserRequestRecord",
    "BrowserResponseRecord",
    "BrowserConsoleRecord",
    "BrowserPageError",
    "BrowserFailedRequest",
    "RenderDiagnostic",
    "RendererError",
    "RendererConfigurationError",
    "RendererStartupError",
    "RendererClosedError",
    "create_renderer",
    "render_url",
    "utc_now",
]
