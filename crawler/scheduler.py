
"""
SEO Auditor - Asynchronous Crawl Scheduler

File: crawler/scheduler.py
Module: F024

Responsibilities:
- URL queue management.
- Breadth-first, depth-aware scheduling.
- URL deduplication.
- Configurable maximum crawl depth and URL count.
- Global asynchronous concurrency.
- Per-host concurrency limits.
- Per-host request pacing.
- Robots.txt permission integration.
- URL scope integration.
- HTTP fetcher integration.
- Newly discovered URL scheduling.
- Crawl lifecycle management.
- Pause, resume and graceful shutdown.
- Crawl progress, statistics and diagnostics.

Integrates with:
- F020: crawler/url_manager.py
- F021: crawler/robots.py
- F022: crawler/discovery.py
- F023: crawler/fetcher.py
- F025: crawler/renderer.py

Python: 3.11+
External dependencies: None.
"""

from __future__ import annotations

import asyncio
import inspect
import itertools
import math
import time

from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from enum import Enum
from typing import Any, Callable, Iterable, Mapping
from urllib.parse import urlsplit, urlunsplit


# ============================================================
# DEFAULTS
# ============================================================

DEFAULT_CONCURRENCY = 4
DEFAULT_PER_HOST_CONCURRENCY = 1
DEFAULT_MAX_DEPTH = 10
DEFAULT_MAX_URLS = 10_000
DEFAULT_PER_HOST_DELAY = 3.0
DEFAULT_RESPECT_ROBOTS = True
DEFAULT_USER_AGENT = "SEO-Auditor"

# Stop requesting a host after repeated rate limiting.
DEFAULT_MAX_CONSECUTIVE_429 = 3

# Adaptive concurrency settings.
DEFAULT_ADAPTIVE_CONCURRENCY = True
DEFAULT_CONCURRENCY_RECOVERY_SUCCESSES = 5

# Never allow a malformed Retry-After header to block
# a host for an unlimited amount of time.
MAX_HOST_COOLDOWN_SECONDS = 300.0


# ============================================================
# EXCEPTIONS AND STATUSES   
# ============================================================

class SchedulerError(Exception):
    """Base scheduler exception."""


class SchedulerConfigurationError(SchedulerError):
    """Invalid scheduler configuration."""


class CrawlStatus(str, Enum):

    PENDING = "pending"
    FETCHING = "fetching"
    COMPLETED = "completed"
    FAILED = "failed"

    SKIPPED_ROBOTS = "skipped_robots"
    SKIPPED_SCOPE = "skipped_scope"
    SKIPPED_LIMIT = "skipped_limit"

    INTERRUPTED = "interrupted"


# ============================================================
# TIME HELPERS
# ============================================================

def utc_now() -> str:
    """Return an ISO-8601 UTC timestamp."""

    return datetime.now(timezone.utc).isoformat()


# ============================================================
# CRAWL DATA MODELS
# ============================================================

@dataclass(slots=True)
class CrawlRequest:
    """A URL waiting to be crawled."""

    url: str
    depth: int = 0
    discovered_from: str | None = None
    discovery_source: str = "seed"
    priority: int = 0

    queued_at: str = field(default_factory=utc_now)


@dataclass(slots=True)
class CrawlDiagnostic:
    """A scheduling, policy or execution diagnostic."""

    category: str
    message: str

    url: str | None = None

    timestamp: str = field(default_factory=utc_now)

    details: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:

        return {
            "category": self.category,
            "message": self.message,
            "url": self.url,
            "timestamp": self.timestamp,
            "details": dict(self.details),
        }


@dataclass(slots=True)
class CrawlRecord:
    """Outcome and provenance for one scheduled URL."""

    url: str

    depth: int

    discovered_from: str | None

    discovery_source: str

    status: CrawlStatus

    queued_at: str

    started_at: str | None = None

    completed_at: str | None = None

    final_url: str | None = None

    http_status: int | None = None

    error_category: str | None = None

    error_message: str | None = None

    robots_decision: str = "not_checked"

    response: Any = None

    diagnostics: list[CrawlDiagnostic] = field(
        default_factory=list
    )

    @property
    def duration_ms(self) -> float | None:

        if not self.started_at or not self.completed_at:
            return None

        try:

            start = datetime.fromisoformat(self.started_at)

            end = datetime.fromisoformat(self.completed_at)

            return round(
                (end - start).total_seconds() * 1000,
                3,
            )

        except (TypeError, ValueError):

            return None

    def to_dict(
        self,
        *,
        include_response: bool = False,
    ) -> dict[str, Any]:

        data = {
            "url": self.url,
            "depth": self.depth,
            "discovered_from": self.discovered_from,
            "discovery_source": self.discovery_source,
            "status": self.status.value,
            "queued_at": self.queued_at,
            "started_at": self.started_at,
            "completed_at": self.completed_at,
            "final_url": self.final_url,
            "http_status": self.http_status,
            "error_category": self.error_category,
            "error_message": self.error_message,
            "robots_decision": self.robots_decision,
            "duration_ms": self.duration_ms,
            "diagnostics": [
                item.to_dict()
                for item in self.diagnostics
            ],
        }

        if include_response and self.response is not None:

            converter = getattr(
                self.response,
                "to_record",
                None,
            )

            data["response"] = (
                converter()
                if callable(converter)
                else self.response
            )

        return data


@dataclass(slots=True)
class CrawlSummary:
    """Summary of a completed crawl."""

    started_at: str

    completed_at: str

    elapsed_seconds: float

    status_counts: dict[str, int]

    scheduled_count: int

    duplicate_count: int

    diagnostics_count: int

    stopped_by_request: bool

    @property
    def completed_count(self) -> int:

        return self.status_counts.get(
            CrawlStatus.COMPLETED.value,
            0,
        )

    @property
    def failed_count(self) -> int:

        return self.status_counts.get(
            CrawlStatus.FAILED.value,
            0,
        )

    @property
    def skipped_count(self) -> int:

        return sum(
            count
            for status, count in self.status_counts.items()
            if status.startswith("skipped_")
        )

    def to_dict(self) -> dict[str, Any]:

        return {
            "started_at": self.started_at,
            "completed_at": self.completed_at,
            "elapsed_seconds": self.elapsed_seconds,
            "status_counts": dict(self.status_counts),
            "scheduled_count": self.scheduled_count,
            "completed_count": self.completed_count,
            "failed_count": self.failed_count,
            "skipped_count": self.skipped_count,
            "duplicate_count": self.duplicate_count,
            "diagnostics_count": self.diagnostics_count,
            "stopped_by_request": self.stopped_by_request,
        }


# ============================================================
# CONFIGURATION HELPERS
# ============================================================

def _get_setting(
    settings: Any,
    names: str | tuple[str, ...],
    default: Any,
) -> Any:

    if isinstance(names, str):
        names = (names,)

    for name in names:

        if isinstance(settings, Mapping):

            if name in settings:
                return settings[name]

        if settings is not None and hasattr(settings, name):

            return getattr(settings, name)

    if settings is not None and callable(
        getattr(settings, "model_dump", None)
    ):

        try:

            values = settings.model_dump()

            for name in names:

                if name in values:
                    return values[name]

        except Exception:
            pass

    return default


def _positive_int(
    value: Any,
    name: str,
    *,
    allow_zero: bool = False,
) -> int:

    if isinstance(value, bool) or not isinstance(value, int):

        raise SchedulerConfigurationError(
            f"{name} must be an integer."
        )

    if value < 0 or (value == 0 and not allow_zero):

        raise SchedulerConfigurationError(
            f"{name} must be "
            f"{'non-negative' if allow_zero else 'positive'}."
        )

    return value


def _non_negative_float(
    value: Any,
    name: str,
) -> float:

    if isinstance(value, bool):

        raise SchedulerConfigurationError(
            f"{name} must be numeric."
        )

    try:

        result = float(value)

    except (TypeError, ValueError) as exc:

        raise SchedulerConfigurationError(
            f"{name} must be numeric."
        ) from exc

    if not math.isfinite(result) or result < 0:

        raise SchedulerConfigurationError(
            f"{name} must be a finite non-negative number."
        )

    return result


def _as_bool(
    value: Any,
    name: str,
) -> bool:

    if not isinstance(value, bool):

        raise SchedulerConfigurationError(
            f"{name} must be True or False."
        )

    return value


# ============================================================
# CRAWL SCHEDULER
# ============================================================

class CrawlScheduler:
    """
    Asynchronous crawl coordinator.

    Required:
        fetcher:
            Object exposing async fetch(url) or fetch_page(url).

    Optional:
        url_manager:
            URL normalization and scope manager.

        robots_checker:
            Robots permission checker.

        link_discoverer:
            Callback receiving a CrawlRecord and returning
            newly discovered URLs.

        on_result:
            Callback executed after a page response is captured.

        on_progress:
            Callback receiving crawl progress information.

    The scheduler controls concurrency and request pacing.

    HTTP retries and connection pooling belong to F023.
    """

    def __init__(
        self,
        settings: Any = None,
        *,
        fetcher: Any,
        url_manager: Any = None,
        robots_checker: Any = None,
        link_discoverer: Callable[[CrawlRecord], Any] | None = None,
        on_result: Callable[[CrawlRecord], Any] | None = None,
        on_progress: Callable[[dict[str, Any]], Any] | None = None,
    ) -> None:

        if fetcher is None:

            raise SchedulerConfigurationError(
                "A fetcher instance is required."
            )

        self.settings = settings or {}

        self.fetcher = fetcher

        self.url_manager = url_manager

        self.robots_checker = robots_checker

        self.link_discoverer = link_discoverer

        self.on_result = on_result

        self.on_progress = on_progress

        # ----------------------------------------------------
        # Global concurrency
        # ----------------------------------------------------

        self.concurrency = _positive_int(
            _get_setting(
                self.settings,
                (
                    "max_concurrent_requests",
                    "concurrency",
                    "max_concurrency",
                ),
                DEFAULT_CONCURRENCY,
            ),
            "max_concurrent_requests",
        )

        # ----------------------------------------------------
        # Per-host concurrency
        # ----------------------------------------------------

        self.per_host_concurrency = _positive_int(
            _get_setting(
                self.settings,
                (
                    "max_concurrent_requests_per_host",
                    "per_host_concurrency",
                ),
                DEFAULT_PER_HOST_CONCURRENCY,
            ),
            "max_concurrent_requests_per_host",
        )

        if self.per_host_concurrency > self.concurrency:

            raise SchedulerConfigurationError(
                "max_concurrent_requests_per_host cannot exceed "
                "max_concurrent_requests."
            )

        # ----------------------------------------------------
        # Crawl limits
        # ----------------------------------------------------

        self.max_depth = _positive_int(
            _get_setting(
                self.settings,
                "max_depth",
                DEFAULT_MAX_DEPTH,
            ),
            "max_depth",
            allow_zero=True,
        )

        max_urls = _get_setting(
            self.settings,
            ("max_urls", "max_pages"),
            DEFAULT_MAX_URLS,
        )

        self.max_urls = (
            None
            if max_urls is None
            else _positive_int(max_urls, "max_urls")
        )

        # ----------------------------------------------------
        # Request pacing
        # ----------------------------------------------------

        self.per_host_delay = _non_negative_float(
            _get_setting(
                self.settings,
                (
                    "per_host_delay_seconds",
                    "per_host_delay",
                    "host_min_interval",
                    "crawl_delay_seconds",
                ),
                DEFAULT_PER_HOST_DELAY,
            ),
            "per_host_delay",
        )

        # ----------------------------------------------------
        # Robots configuration
        # ----------------------------------------------------

        respect_robots_setting = _get_setting(
            self.settings,
            "respect_robots",
            None,
        )

        robots_policy = _get_setting(
            self.settings,
            "robots_policy",
            None,
        )

        if respect_robots_setting is None and robots_policy is not None:

            if not isinstance(robots_policy, str) or robots_policy.lower() not in {
                "respect",
                "ignore",
            }:

                raise SchedulerConfigurationError(
                    "robots_policy must be 'respect' or 'ignore'."
                )

            respect_robots_setting = robots_policy.lower() == "respect"

        if respect_robots_setting is None:
            respect_robots_setting = DEFAULT_RESPECT_ROBOTS

        self.respect_robots = _as_bool(
            respect_robots_setting,
            "respect_robots",
        )

        self.user_agent = str(
            _get_setting(
                self.settings,
                ("user_agent", "crawler_user_agent"),
                DEFAULT_USER_AGENT,
            )
        )

        # ----------------------------------------------------
        # Queue and lifecycle state
        # ----------------------------------------------------

        self._queue: asyncio.PriorityQueue = (
            asyncio.PriorityQueue()
        )

        self._sequence = itertools.count()

        self._enqueue_lock = asyncio.Lock()

        self._pause_event = asyncio.Event()

        self._pause_event.set()

        self._stop_requested = False

        self._running = False

        self._has_run = False

        # ----------------------------------------------------
        # URL tracking
        # ----------------------------------------------------

        self._seen: set[str] = set()

        self._records: list[CrawlRecord] = []

        self._record_by_url: dict[str, CrawlRecord] = {}

        self._diagnostics: list[CrawlDiagnostic] = []

        self._duplicate_count = 0

        self._scheduled_count = 0

        # ----------------------------------------------------
        # Host controls
        # ----------------------------------------------------

        self._host_semaphores: dict[
            str,
            asyncio.Semaphore,
        ] = {}

        self._host_rate_locks: dict[
            str,
            asyncio.Lock,
        ] = {}

        self._host_last_start: dict[
            str,
            float,
        ] = {}

        # Dynamic cooldown state for hosts returning HTTP 429.
        self._host_cooldown_until: dict[
            str,
            float,
        ] = {}

        # Consecutive HTTP 429 responses per host.
        self._host_429_count: dict[
            str,
            int,
        ] = {}

        # Hosts paused for the remainder of this crawl
        # after repeated HTTP 429 responses.
        self._host_circuit_open: set[str] = set()

        # ----------------------------------------------------
        # Adaptive concurrency state
        # ----------------------------------------------------

        self.adaptive_concurrency = _as_bool(
            _get_setting(
                self.settings,
                "adaptive_concurrency",
                DEFAULT_ADAPTIVE_CONCURRENCY,
            ),
            "adaptive_concurrency",
        )

        self._effective_concurrency = self.concurrency

        self._active_requests = 0

        self._successful_response_streak = 0

        self._concurrency_adjustments = 0

        self._concurrency_condition = asyncio.Condition()

        self._stats_lock = asyncio.Lock()

        # ----------------------------------------------------
        # Execution information
        # ----------------------------------------------------

        self._started_at: str | None = None

        self._elapsed_start: float | None = None

        self._worker_tasks: list[
            asyncio.Task[Any]
        ] = []

    # ========================================================
    # URL NORMALIZATION AND QUEUE MANAGEMENT
    # ========================================================

    async def _call_policy_method(
        self,
        names: tuple[str, ...],
        *args: Any,
    ) -> Any:
        """Call the first available URL-manager method."""

        if self.url_manager is None:
            return None

        for name in names:

            method = getattr(
                self.url_manager,
                name,
                None,
            )

            if callable(method):

                result = method(*args)

                if inspect.isawaitable(result):
                    return await result

                return result

        return None

    async def _normalize_url(
        self,
        url: str,
    ) -> str:
        """Use F020 normalization when available."""

        if not isinstance(url, str) or not url.strip():

            raise ValueError(
                "URL must be a non-empty string."
            )

        value = url.strip()

        normalized = await self._call_policy_method(
            (
                "normalize_url",
                "normalize",
                "canonicalize",
            ),
            value,
        )

        if isinstance(normalized, str) and normalized.strip():

            return normalized.strip()

        parsed = urlsplit(value)

        if (
            parsed.scheme.lower() not in {"http", "https"}
            or not parsed.hostname
        ):

            raise ValueError(
                "Only absolute HTTP and HTTPS URLs can be scheduled."
            )

        # Fallback identity only.
        # Full normalization belongs to F020.

        return urlunsplit(
            (
                parsed.scheme.lower(),
                parsed.netloc.lower(),
                parsed.path or "/",
                parsed.query,
                "",
            )
        )

    async def enqueue(
        self,
        url: str | CrawlRequest | Mapping[str, Any],
        *,
        depth: int | None = None,
        discovered_from: str | None = None,
        discovery_source: str = "discovered",
        priority: int = 0,
    ) -> bool:
        """
        Add a URL to the crawl queue.

        Returns False when the URL is duplicate, invalid,
        beyond maximum depth or beyond the URL limit.

        Lower numeric priority values are processed first.
        Crawl depth is the primary queue ordering key.
        """

        if self._stop_requested:
            return False

        if isinstance(url, CrawlRequest):

            request = url

        elif isinstance(url, Mapping):

            raw_url = (
                url.get("url")
                or url.get("requested_url")
            )

            request = CrawlRequest(
                url=str(raw_url or ""),
                depth=int(
                    url.get(
                        "depth",
                        depth if depth is not None else 0,
                    )
                ),
                discovered_from=url.get(
                    "discovered_from",
                    discovered_from,
                ),
                discovery_source=str(
                    url.get(
                        "discovery_source",
                        discovery_source,
                    )
                ),
                priority=int(
                    url.get("priority", priority)
                ),
            )

        else:

            request = CrawlRequest(
                url=str(url),
                depth=0 if depth is None else depth,
                discovered_from=discovered_from,
                discovery_source=discovery_source,
                priority=priority,
            )

        if request.depth < 0:

            self._add_diagnostic(
                "invalid_depth",
                "Crawl depth cannot be negative.",
                request.url,
            )

            return False

        if request.depth > self.max_depth:

            self._add_diagnostic(
                "maximum_depth",
                "URL exceeds maximum crawl depth.",
                request.url,
                {
                    "depth": request.depth,
                    "max_depth": self.max_depth,
                },
            )

            return False

        try:

            request.url = await self._normalize_url(
                request.url
            )

        except Exception as exc:

            self._add_diagnostic(
                "invalid_url",
                str(exc),
                request.url,
            )

            return False

        async with self._enqueue_lock:

            if request.url in self._seen:

                self._duplicate_count += 1

                return False

            if (
                self.max_urls is not None
                and self._scheduled_count >= self.max_urls
            ):

                self._add_diagnostic(
                    "maximum_urls",
                    "Configured URL limit reached.",
                    request.url,
                    {"max_urls": self.max_urls},
                )

                return False

            self._seen.add(request.url)

            self._scheduled_count += 1

            self._record_by_url[request.url] = CrawlRecord(
                url=request.url,
                depth=request.depth,
                discovered_from=request.discovered_from,
                discovery_source=request.discovery_source,
                status=CrawlStatus.PENDING,
                queued_at=request.queued_at,
            )

            await self._queue.put(
                (
                    request.depth,
                    request.priority,
                    next(self._sequence),
                    request,
                )
            )

        return True

    async def enqueue_many(
        self,
        urls: Iterable[
            str | CrawlRequest | Mapping[str, Any]
        ],
        *,
        depth: int = 0,
        discovered_from: str | None = None,
        discovery_source: str = "discovered",
    ) -> int:
        """Queue multiple URLs and return the accepted count."""

        added = 0

        for item in urls:

            if await self.enqueue(
                item,
                depth=depth,
                discovered_from=discovered_from,
                discovery_source=discovery_source,
            ):

                added += 1

        return added

    # ========================================================
    # CRAWL LIFECYCLE CONTROLS
    # ========================================================

    def pause(self) -> None:
        """Pause workers before their next URL."""

        self._pause_event.clear()

    def resume(self) -> None:
        """Resume a paused crawl."""

        self._pause_event.set()

    def request_stop(self) -> None:
        """
        Gracefully stop discovering and accepting new URLs.

        Already queued URLs are allowed to finish.
        """

        self._stop_requested = True

        # Do not leave a graceful stop blocked by a paused queue.

        self._pause_event.set()

    # ========================================================
    # URL SCOPE CHECKING
    # ========================================================

    async def _check_scope(
        self,
        request: CrawlRequest,
    ) -> tuple[bool, str | None]:
        """Use URLManager admission rules before fetching a URL."""

        manager = self.url_manager

        if manager is None:
            return True, None

        # URLManager's canonical admission API applies host scope,
        # include/exclude patterns, query policy and crawl-trap checks.
        add_url = getattr(manager, "add_url", None)

        if callable(add_url):

            try:

                result = add_url(
                    request.url,
                    parent_url=request.discovered_from,
                    depth=request.depth,
                    source=request.discovery_source,
                )

                if inspect.isawaitable(result):
                    result = await result

            except Exception as exc:

                return False, f"url_manager_error: {exc}"

            if isinstance(result, Mapping):
                status = str(result.get("status", "")).lower()
                allowed_value = result.get("crawlable")
                reason = result.get("reason")
            else:
                status = str(getattr(result, "status", "")).lower()
                allowed_value = getattr(result, "crawlable", None)
                reason = getattr(result, "reason", None)

            # Discovery may already have registered this URL.
            # Scheduler-level deduplication remains authoritative.
            if status == "duplicate":
                return True, "already_registered_by_url_manager"

            if status == "visited":
                return False, "already_visited_by_url_manager"

            if allowed_value is not None:
                allowed = bool(allowed_value)

                return (
                    allowed,
                    str(reason) if reason is not None else (
                        None if allowed else "URL manager rejected URL."
                    ),
                )

            return False, "URL manager returned an unsupported admission decision."

        # Compatibility with simpler policy adapters.
        result = await self._call_policy_method(
            (
                "is_allowed",
                "is_in_scope",
                "should_include",
                "allows",
            ),
            request.url,
        )

        if result is None:
            return False, "url_manager_has_no_supported_admission_method"

        if isinstance(result, tuple):

            allowed = bool(result[0])

            reason = (
                str(result[1])
                if len(result) > 1 and result[1] is not None
                else None
            )

            return allowed, reason

        if isinstance(result, Mapping):

            allowed = bool(
                result.get(
                    "allowed",
                    result.get("is_allowed", False),
                )
            )

            return allowed, result.get("reason")

        allowed = bool(result)

        return (
            allowed,
            None if allowed else "URL manager rejected URL.",
        )

    # ========================================================
    # ROBOTS PERMISSION CHECKING
    # ========================================================

    async def _check_robots(
        self,
        url: str,
    ) -> tuple[bool, str]:
        """Ask F021 whether the crawler can access a URL."""

        if not self.respect_robots:

            return True, "override_disabled"

        checker = self.robots_checker

        if checker is None:

            # Fail closed.
            # Never silently claim robots compliance when
            # no robots component has been connected.

            return False, "robots_checker_not_configured"

        method = None

        if callable(checker):

            method = checker

        else:

            for name in (
                "can_fetch",
                "is_allowed",
                "check_url",
                "allowed",
            ):

                candidate = getattr(
                    checker,
                    name,
                    None,
                )

                if callable(candidate):

                    method = candidate
                    break

        if method is None:

            return (
                False,
                "robots_checker_has_no_supported_method",
            )

        try:

            # Support both common signatures:
            # can_fetch(url, user_agent)
            # can_fetch(user_agent, url)

            try:

                parameters = list(
                    inspect.signature(method).parameters
                )

            except (TypeError, ValueError):

                parameters = []

            if (
                parameters
                and parameters[0].lower()
                in {
                    "useragent",
                    "user_agent",
                    "ua",
                    "agent",
                }
            ):

                result = method(
                    self.user_agent,
                    url,
                )

            else:

                try:

                    result = method(
                        url,
                        self.user_agent,
                    )

                except TypeError:

                    result = method(url)

            if inspect.isawaitable(result):

                result = await result

        except Exception as exc:

            return False, f"robots_check_error: {exc}"

        if isinstance(result, Mapping):

            allowed = bool(
                result.get(
                    "allowed",
                    result.get("can_fetch", False),
                )
            )

            reason = str(
                result.get(
                    "reason",
                    "allowed" if allowed else "disallowed",
                )
            )

            return allowed, reason

        if isinstance(result, tuple):

            allowed = bool(result[0])

            reason = (
                str(result[1])
                if len(result) > 1
                else ("allowed" if allowed else "disallowed")
            )

            return allowed, reason

        allowed = bool(
            getattr(result, "allowed", result)
        )

        reason = str(
            getattr(
                result,
                "reason",
                "allowed" if allowed else "disallowed",
            )
        )

        return allowed, reason

    # ========================================================
    # PER-HOST CONCURRENCY AND RATE LIMITING
    # ========================================================

    @staticmethod
    def _host_key(url: str) -> str:
        """Build a host identity including non-default ports."""

        parsed = urlsplit(url)

        host = (parsed.hostname or "").lower()

        port = parsed.port

        default_port = (
            443
            if parsed.scheme.lower() == "https"
            else 80
        )

        if port is None or port == default_port:

            return host

        return f"{host}:{port}"

    async def _host_semaphore(
        self,
        host: str,
    ) -> asyncio.Semaphore:
        """Get or create a semaphore for one host."""

        async with self._stats_lock:

            if host not in self._host_semaphores:

                self._host_semaphores[host] = (
                    asyncio.Semaphore(
                        self.per_host_concurrency
                    )
                )

    async def _acquire_global_request_slot(self) -> None:
        """Acquire a slot under the current adaptive concurrency limit."""

        async with self._concurrency_condition:

            await self._concurrency_condition.wait_for(
                lambda: self._active_requests < self._effective_concurrency
            )

            self._active_requests += 1

    async def _release_global_request_slot(self) -> None:
        """Release a global request slot and wake waiting workers."""

        async with self._concurrency_condition:

            self._active_requests = max(
                0,
                self._active_requests - 1,
            )

            self._concurrency_condition.notify_all()

    def _adjust_adaptive_concurrency(
        self,
        status_code: int,
        host: str,
        url: str,
    ) -> None:
        """Apply multiplicative decrease and gradual success recovery."""

        if not self.adaptive_concurrency:
            return

        previous = self._effective_concurrency

        if status_code == 429:

            self._successful_response_streak = 0

            self._effective_concurrency = max(
                1,
                self._effective_concurrency // 2,
            )

        elif 200 <= status_code < 400:

            self._successful_response_streak += 1

            if (
                self._successful_response_streak
                >= DEFAULT_CONCURRENCY_RECOVERY_SUCCESSES
                and self._effective_concurrency < self.concurrency
            ):

                self._effective_concurrency += 1
                self._successful_response_streak = 0

        else:

            self._successful_response_streak = 0

        if self._effective_concurrency == previous:
            return

        self._concurrency_adjustments += 1

        direction = (
            "reduced"
            if self._effective_concurrency < previous
            else "increased"
        )

        self._add_diagnostic(
            "adaptive_concurrency_changed",
            (
                f"Adaptive request concurrency {direction} from "
                f"{previous} to {self._effective_concurrency}."
            ),
            url,
            {
                "host": host,
                "status_code": status_code,
                "previous_limit": previous,
                "current_limit": self._effective_concurrency,
                "configured_limit": self.concurrency,
            },
        )

    async def _wait_for_host_slot(
        self,
        host: str,
    ) -> bool:
        """
        Enforce host request spacing and cooldown.

        Return False when the host circuit breaker
        has been opened after repeated HTTP 429 responses.
        """

        lock = self._host_rate_locks.setdefault(
            host,
            asyncio.Lock(),
        )

        async with lock:

            while True:

                # Never send another request to a paused host.
                if host in self._host_circuit_open:
                    return False

                now = time.monotonic()

                previous = self._host_last_start.get(
                    host
                )

                interval_wait = 0.0

                if previous is not None:

                    interval_wait = max(
                        0.0,
                        self.per_host_delay
                        - (now - previous),
                    )

                cooldown_until = (
                    self._host_cooldown_until.get(
                        host,
                        0.0,
                    )
                )

                cooldown_wait = max(
                    0.0,
                    cooldown_until - now,
                )

                wait_for = max(
                    interval_wait,
                    cooldown_wait,
                )

                if wait_for <= 0:
                    break

                await asyncio.sleep(wait_for)

            # Check again immediately before allowing a request.
            if host in self._host_circuit_open:
                return False

            self._host_last_start[host] = (
                time.monotonic()
            )

            return True


    def _apply_host_backoff(
        self,
        host: str,
        response: Any,
        url: str,
    ) -> None:
        """
        Apply adaptive host cooldown after HTTP 429.

        Open the circuit breaker after repeated
        consecutive HTTP 429 responses.
        """

        status = self._response_value(
            response,
            "status_code",
            "status",
        )

        try:
            status = int(status)
        except (TypeError, ValueError):
            return

        if status != 429:
            self._host_429_count[host] = 0
            self._adjust_adaptive_concurrency(
                status,
                host,
                url,
            )
            return

        self._adjust_adaptive_concurrency(
            status,
            host,
            url,
        )

        attempt = (
            self._host_429_count.get(host, 0) + 1
        )

        self._host_429_count[host] = attempt

        headers = self._response_value(
            response,
            "response_headers",
            "headers",
            default={},
        )

        retry_after = None

        if isinstance(headers, Mapping):
            for key, value in headers.items():
                if str(key).lower() == "retry-after":
                    retry_after = value
                    break

        delay = None

        if retry_after is not None:
            try:
                candidate_delay = float(retry_after)

                if math.isfinite(candidate_delay):
                    delay = max(0.0, candidate_delay)

            except (TypeError, ValueError, OverflowError):
                try:
                    retry_date = parsedate_to_datetime(
                        str(retry_after)
                    )

                    if retry_date.tzinfo is None:
                        retry_date = retry_date.replace(
                            tzinfo=timezone.utc
                        )

                    candidate_delay = (
                        retry_date - datetime.now(timezone.utc)
                    ).total_seconds()

                    if math.isfinite(candidate_delay):
                        delay = max(0.0, candidate_delay)

                except (
                    TypeError,
                    ValueError,
                    OverflowError,
                ):
                    delay = None

        if delay is None:
            delay = min(
                120.0,
                2.0 * (2 ** min(attempt - 1, 6)),
            )

        delay = min(
            MAX_HOST_COOLDOWN_SECONDS,
            max(0.0, delay),
        )

        self._host_cooldown_until[host] = max(
            self._host_cooldown_until.get(host, 0.0),
            time.monotonic() + delay,
        )

        self._add_diagnostic(
            "http_429_host_backoff",
            (
                f"Host returned HTTP 429. "
                f"Next request delayed by {delay:.2f} seconds."
            ),
            url,
            {
                "host": host,
                "attempt": attempt,
                "retry_after": retry_after,
                "delay_seconds": delay,
            },
        )

        if attempt >= DEFAULT_MAX_CONSECUTIVE_429:
            self._host_circuit_open.add(host)

            self._add_diagnostic(
                "host_rate_limit_circuit_open",
                (
                    "Further requests to this host were "
                    "paused after repeated HTTP 429 responses."
                ),
                url,
                {
                    "host": host,
                    "consecutive_429": attempt,
                },
            )

    # ========================================================
    # FETCHER INTEGRATION
    # ========================================================

    async def _fetch(
        self,
        url: str,
    ) -> Any:
        """Execute a request through F023."""

        method = getattr(
            self.fetcher,
            "fetch",
            None,
        )

        if not callable(method):

            method = getattr(
                self.fetcher,
                "fetch_page",
                None,
            )

        if not callable(method):

            raise SchedulerConfigurationError(
                "Fetcher must expose async "
                "fetch(url) or fetch_page(url)."
            )

        result = method(url)

        if inspect.isawaitable(result):

            return await result

        return result

    @staticmethod
    def _response_value(
        response: Any,
        *names: str,
        default: Any = None,
    ) -> Any:
        """Read response fields from objects or dictionaries."""

        if isinstance(response, Mapping):

            for name in names:

                if name in response:
                    return response[name]

        for name in names:

            if hasattr(response, name):

                return getattr(response, name)

        return default

    async def _invoke_callback(
        self,
        callback: Callable[..., Any] | None,
        *args: Any,
    ) -> Any:
        """Execute synchronous or asynchronous callbacks."""

        if callback is None:
            return None

        result = callback(*args)

        if inspect.isawaitable(result):

            return await result

        return result

    async def _enqueue_discovered_item(
        self,
        item: Any,
        parent_request: CrawlRequest,
    ) -> bool:
        """Normalize discovery result objects before queue admission."""

        if isinstance(item, str):
            discovered_url = item

        elif isinstance(item, CrawlRequest):
            discovered_url = item.url

        elif isinstance(item, Mapping):

            if item.get("accepted") is False:
                return False

            discovered_url = (
                item.get("normalized_url")
                or item.get("url")
                or item.get("requested_url")
            )

        else:

            if getattr(item, "accepted", True) is False:
                return False

            discovered_url = (
                getattr(item, "normalized_url", None)
                or getattr(item, "url", None)
            )

        if not isinstance(discovered_url, str) or not discovered_url.strip():

            self._add_diagnostic(
                "invalid_discovery_result",
                "Link discovery returned an item without a usable URL.",
                parent_request.url,
                {
                    "result_type": type(item).__name__,
                },
            )

            return False

        return await self.enqueue(
            discovered_url,
            depth=parent_request.depth + 1,
            discovered_from=parent_request.url,
            discovery_source="internal_link",
        )

    async def _process_request(
        self,
        request: CrawlRequest,
    ) -> CrawlRecord:
        """Run policy checks, fetch the URL and process callbacks."""

        record = self._record_by_url[request.url]

        record.status = CrawlStatus.FETCHING

        record.started_at = utc_now()

        # ----------------------------------------------------
        # Scope check
        # ----------------------------------------------------

        allowed, scope_reason = await self._check_scope(
            request
        )

        if not allowed:

            record.status = CrawlStatus.SKIPPED_SCOPE

            record.error_category = "out_of_scope"

            record.error_message = (
                scope_reason
                or "URL rejected by URL manager."
            )

            return self._finish_record(record)

        # ----------------------------------------------------
        # Robots check
        # ----------------------------------------------------

        robots_allowed, robots_reason = (
            await self._check_robots(request.url)
        )

        record.robots_decision = robots_reason

        if not robots_allowed:

            record.status = CrawlStatus.SKIPPED_ROBOTS

            record.error_category = "robots_disallowed"

            record.error_message = robots_reason

            self._add_diagnostic(
                "robots_disallowed",
                robots_reason,
                request.url,
            )

            return self._finish_record(record)

        # ----------------------------------------------------
        # Host controls and HTTP fetching
        # ----------------------------------------------------

        host = self._host_key(request.url)

        semaphore = await self._host_semaphore(host)

        try:

            async with semaphore:

                host_allowed = await self._wait_for_host_slot(
                    host
                )

                if not host_allowed:

                    record.status = CrawlStatus.FAILED

                    record.error_category = (
                        "host_rate_limit_circuit_open"
                    )

                    record.error_message = (
                        "Request skipped because this host "
                        "was paused after repeated HTTP 429 responses."
                    )

                    self._add_diagnostic(
                        "host_request_skipped",
                        record.error_message,
                        request.url,
                        {
                            "host": host,
                            "consecutive_429": (
                                self._host_429_count.get(
                                    host,
                                    0,
                                )
                            ),
                        },
                    )

                    return self._finish_record(record)

                await self._acquire_global_request_slot()

                try:

                    response = await self._fetch(request.url)

                    mark_visited = getattr(
                        self.url_manager,
                        "mark_visited",
                        None,
                    )

                    if callable(mark_visited):

                        try:

                            marked = mark_visited(request.url)

                            if inspect.isawaitable(marked):
                                await marked

                        except Exception as exc:

                            self._add_diagnostic(
                                "url_manager_visit_update_error",
                                str(exc),
                                request.url,
                            )

                    self._apply_host_backoff(
                        host,
                        response,
                        request.url,
                    )

                finally:

                    await self._release_global_request_slot()

            record.response = response

            raw_http_status = self._response_value(
                response,
                "status_code",
                "status",
            )

            try:
                record.http_status = (
                    int(raw_http_status)
                    if raw_http_status is not None
                    else None
                )
            except (TypeError, ValueError, OverflowError):
                record.http_status = None

            record.final_url = self._response_value(
                response,
                "final_url",
                "url",
                default=request.url,
            )

            error_category = self._response_value(
                response,
                "error_category",
            )

            error_message = self._response_value(
                response,
                "error_message",
            )

            # HTTP 429 is a rate-limit failure, not a
            # successfully crawled page.

            if record.http_status == 429:

                record.status = CrawlStatus.FAILED

                record.error_category = "rate_limited"

                record.error_message = (
                    "The server returned HTTP 429 Too Many Requests."
                )

            elif record.http_status is None:

                record.status = CrawlStatus.FAILED

                record.error_category = str(
                    error_category or "missing_http_status"
                )

                record.error_message = str(
                    error_message
                    or error_category
                    or "Fetcher returned no valid HTTP status."
                )

            else:

                # Other HTTP responses remain available
                # for SEO analysis, including 404 and 500.
                record.status = CrawlStatus.COMPLETED

            # ------------------------------------------------
            # Result callback
            # ------------------------------------------------

            if self.on_result is not None:

                try:

                    await self._invoke_callback(
                        self.on_result,
                        record,
                    )

                except Exception as exc:

                    record.diagnostics.append(
                        CrawlDiagnostic(
                            "result_callback_error",
                            str(exc),
                            request.url,
                        )
                    )

                    self._add_diagnostic(
                        "result_callback_error",
                        str(exc),
                        request.url,
                    )

            # ------------------------------------------------
            # Discover additional URLs
            # ------------------------------------------------

            if (
                not self._stop_requested
                and request.depth < self.max_depth
                and self.link_discoverer is not None
                and record.status == CrawlStatus.COMPLETED
            ):

                try:

                    discovered = await self._invoke_callback(
                        self.link_discoverer,
                        record,
                    )

                    if discovered:

                        if (
                            isinstance(
                                discovered,
                                (str, CrawlRequest, Mapping),
                            )
                            or hasattr(discovered, "normalized_url")
                        ):

                            discovered_items = [discovered]

                        else:

                            discovered_items = discovered

                        if hasattr(discovered_items, "__aiter__"):

                            async for item in discovered_items:

                                await self._enqueue_discovered_item(
                                    item,
                                    request,
                                )

                        else:

                            for item in discovered_items:

                                await self._enqueue_discovered_item(
                                    item,
                                    request,
                                )

                except Exception as exc:

                    record.diagnostics.append(
                        CrawlDiagnostic(
                            "link_discovery_error",
                            str(exc),
                            request.url,
                        )
                    )

                    self._add_diagnostic(
                        "link_discovery_error",
                        str(exc),
                        request.url,
                    )

        except asyncio.CancelledError:

            record.status = CrawlStatus.INTERRUPTED

            record.error_category = "cancelled"

            record.error_message = (
                "Worker was cancelled while processing this URL."
            )

            self._finish_record(record)

            raise

        except Exception as exc:

            record.status = CrawlStatus.FAILED

            record.error_category = "scheduler_or_fetch_error"

            record.error_message = str(exc)

            record.diagnostics.append(
                CrawlDiagnostic(
                    "request_failed",
                    str(exc),
                    request.url,
                )
            )

        return self._finish_record(record)

    # ========================================================
    # RECORDS AND DIAGNOSTICS
    # ========================================================

    def _finish_record(
        self,
        record: CrawlRecord,
    ) -> CrawlRecord:

        if record.completed_at is None:

            record.completed_at = utc_now()

        if record not in self._records:

            self._records.append(record)

        return record

    def _add_diagnostic(
        self,
        category: str,
        message: str,
        url: str | None = None,
        details: Mapping[str, Any] | None = None,
    ) -> None:

        self._diagnostics.append(
            CrawlDiagnostic(
                category=category,
                message=message,
                url=url,
                details=dict(details or {}),
            )
        )

    # ========================================================
    # WORKER POOL
    # ========================================================

    async def _worker(
        self,
        worker_id: int,
    ) -> None:
        """Consume queue items until shutdown sentinels arrive."""

        while True:

            await self._pause_event.wait()

            item = await self._queue.get()

            try:

                if item[3] is None:

                    return

                request = item[3]

                try:

                    await self._process_request(request)

                except asyncio.CancelledError:

                    raise

                except Exception as exc:

                    record = self._record_by_url[
                        request.url
                    ]

                    record.status = CrawlStatus.FAILED

                    record.error_category = "worker_error"

                    record.error_message = str(exc)

                    record.diagnostics.append(
                        CrawlDiagnostic(
                            "worker_error",
                            str(exc),
                            request.url,
                        )
                    )

                    self._finish_record(record)

                await self._notify_progress(worker_id)

            finally:

                self._queue.task_done()

    async def _notify_progress(
        self,
        worker_id: int,
    ) -> None:

        if self.on_progress is None:
            return

        current_records = list(self._record_by_url.values())

        counts = Counter(
            record.status.value
            for record in current_records
        )

        active_count = counts.get(CrawlStatus.FETCHING.value, 0)

        pending_count = counts.get(CrawlStatus.PENDING.value, 0)

        payload = {
            "worker_id": worker_id,
            "scheduled": self._scheduled_count,
            "processed": len(self._records),
            "pending": pending_count,
            "active": active_count,
            "queued": self._queue.qsize(),
            "status_counts": dict(counts),
            "duplicate_count": self._duplicate_count,
            "configured_concurrency": self.concurrency,
            "effective_concurrency": self._effective_concurrency,
            "active_requests": self._active_requests,
            "adaptive_concurrency": self.adaptive_concurrency,
            "concurrency_adjustments": self._concurrency_adjustments,
        }

        try:

            await self._invoke_callback(
                self.on_progress,
                payload,
            )

        except Exception as exc:

            self._add_diagnostic(
                "progress_callback_error",
                str(exc),
            )

    # ========================================================
    # MAIN CRAWL LIFECYCLE
    # ========================================================

    async def run(
        self,
        seed_urls: (
            Iterable[str | CrawlRequest | Mapping[str, Any]]
            | str
            | None
        ) = None,
    ) -> CrawlSummary:
        """
        Start the crawl.

        Accepts one seed URL or multiple seed URLs.

        Newly discovered URLs are added dynamically.

        A scheduler instance is single-use. Construct a new
        instance for a separate crawl to reset its state.
        """

        if self._running or self._has_run:

            raise SchedulerError(
                "A CrawlScheduler instance can only run once."
            )

        self._running = True

        self._has_run = True

        self._started_at = utc_now()

        self._elapsed_start = time.monotonic()

        # ----------------------------------------------------
        # Add seed URLs
        # ----------------------------------------------------

        if isinstance(seed_urls, str):

            seed_items: Iterable[Any] = [seed_urls]

        else:

            seed_items = seed_urls or []

        for seed in seed_items:

            await self.enqueue(
                seed,
                depth=0,
                discovery_source="seed",
            )

        if self._scheduled_count == 0:

            self._running = False

            return self._build_summary()

        # ----------------------------------------------------
        # Start workers
        # ----------------------------------------------------

        self._worker_tasks = [

            asyncio.create_task(
                self._worker(index + 1),
                name=f"seo-crawl-worker-{index + 1}",
            )

            for index in range(self.concurrency)
        ]

        try:

            # Queue.join also accounts for URLs added by
            # link_discoverer before the current item is
            # marked complete.

            await self._queue.join()

        except asyncio.CancelledError:

            for task in self._worker_tasks:

                task.cancel()

            await asyncio.gather(
                *self._worker_tasks,
                return_exceptions=True,
            )

            self._mark_unfinished_interrupted()

            raise

        finally:

            if all(
                task.done()
                for task in self._worker_tasks
            ):

                self._running = False

        # ----------------------------------------------------
        # Shut down idle workers
        # ----------------------------------------------------

        for _ in self._worker_tasks:

            await self._queue.put(
                (
                    10**12,
                    0,
                    next(self._sequence),
                    None,
                )
            )

        await asyncio.gather(
            *self._worker_tasks,
            return_exceptions=True,
        )

        self._running = False

        return self._build_summary()

    def _mark_unfinished_interrupted(self) -> None:
        """Mark queued and active URLs after cancellation."""

        for record in self._record_by_url.values():

            if record.status in {
                CrawlStatus.PENDING,
                CrawlStatus.FETCHING,
            }:

                record.status = CrawlStatus.INTERRUPTED

                record.completed_at = utc_now()

                record.error_category = "crawl_interrupted"

                record.error_message = (
                    "Crawl was cancelled before this URL completed."
                )

                if record not in self._records:

                    self._records.append(record)

    def _build_summary(self) -> CrawlSummary:

        counts = Counter(
            record.status.value
            for record in self._records
        )

        elapsed = (
            time.monotonic() - self._elapsed_start
            if self._elapsed_start is not None
            else 0.0
        )

        return CrawlSummary(
            started_at=self._started_at or utc_now(),
            completed_at=utc_now(),
            elapsed_seconds=round(elapsed, 3),
            status_counts=dict(counts),
            scheduled_count=self._scheduled_count,
            duplicate_count=self._duplicate_count,
            diagnostics_count=(
                len(self._diagnostics)
                + sum(
                    len(record.diagnostics)
                    for record in self._records
                )
            ),
            stopped_by_request=self._stop_requested,
        )

    # ========================================================
    # PUBLIC STATUS AND STATISTICS
    # ========================================================

    @property
    def records(self) -> list[CrawlRecord]:
        """Return a copy of all scheduled records, including live states."""

        return list(self._record_by_url.values())

    @property
    def diagnostics(self) -> list[CrawlDiagnostic]:
        """Return scheduler-level diagnostics."""

        return list(self._diagnostics)

    @property
    def pending_count(self) -> int:

        return sum(
            record.status == CrawlStatus.PENDING
            for record in self._record_by_url.values()
        )

    def get_status_counts(self) -> dict[str, int]:
        """Return counts grouped by crawl status."""

        return dict(
            Counter(
                record.status.value
                for record in self._record_by_url.values()
            )
        )

    def get_summary(self) -> dict[str, Any]:
        """Return a live crawl progress snapshot."""

        return {
            "running": self._running,
            "paused": not self._pause_event.is_set(),
            "stop_requested": self._stop_requested,
            "scheduled": self._scheduled_count,
            "processed": len(self._records),
            "pending": self.pending_count,
            "active": sum(
                record.status == CrawlStatus.FETCHING
                for record in self._record_by_url.values()
            ),
            "queued": self._queue.qsize(),
            "duplicate_count": self._duplicate_count,
            "status_counts": self.get_status_counts(),
            "diagnostics_count": len(self._diagnostics),
            "configured_concurrency": self.concurrency,
            "effective_concurrency": self._effective_concurrency,
            "active_requests": self._active_requests,
            "adaptive_concurrency": self.adaptive_concurrency,
            "concurrency_adjustments": self._concurrency_adjustments,
        }


# ============================================================
# FACTORY
# ============================================================

def create_scheduler(
    settings: Any = None,
    *,
    fetcher: Any,
    url_manager: Any = None,
    robots_checker: Any = None,
    link_discoverer: Callable[[CrawlRecord], Any] | None = None,
    on_result: Callable[[CrawlRecord], Any] | None = None,
    on_progress: Callable[[dict[str, Any]], Any] | None = None,
) -> CrawlScheduler:
    """Create a configured CrawlScheduler."""

    return CrawlScheduler(
        settings,
        fetcher=fetcher,
        url_manager=url_manager,
        robots_checker=robots_checker,
        link_discoverer=link_discoverer,
        on_result=on_result,
        on_progress=on_progress,
    )


# ============================================================
# PUBLIC EXPORTS
# ============================================================

__all__ = [
    "CrawlScheduler",
    "CrawlRequest",
    "CrawlRecord",
    "CrawlDiagnostic",
    "CrawlSummary",
    "CrawlStatus",
    "SchedulerError",
    "SchedulerConfigurationError",
    "create_scheduler",
    "utc_now",
]
