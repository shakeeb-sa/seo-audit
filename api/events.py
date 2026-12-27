
"""
SEO Auditor - Server-Sent Events (SSE).

Responsibilities:
- Publish live audit and crawl progress events.
- Maintain bounded per-audit event history.
- Support multiple simultaneous event subscribers.
- Support Last-Event-ID replay after reconnection.
- Safely publish events from background worker threads.
- Send periodic SSE heartbeat messages.
- Handle disconnected clients and slow subscribers.
- Expose an SSE endpoint for the local dashboard.

Event publishing is independent of the crawler and task manager.
Background workers can publish through EventBroker without
depending on FastAPI request objects.

Example:

    broker.publish(
        audit_id,
        "progress",
        {
            "stage": "crawling",
            "completed": 25,
            "total": 100,
            "percent": 25,
        },
    )

SSE endpoint, when its router is registered:

    GET /api/audits/{audit_id}/events

Python: 3.11+
"""

from __future__ import annotations

import asyncio
import json
import logging
import re
import threading

from collections import defaultdict, deque
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, AsyncIterator, Mapping
from uuid import uuid4

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import StreamingResponse


# ============================================================
# CONSTANTS
# ============================================================

EVENTS_API_VERSION = "1.0.0"

DEFAULT_EVENT_HISTORY = 500
DEFAULT_SUBSCRIBER_QUEUE_SIZE = 100
DEFAULT_HEARTBEAT_SECONDS = 15.0

MAX_EVENT_HISTORY = 10_000
MAX_SUBSCRIBER_QUEUE_SIZE = 2_000
MAX_HEARTBEAT_SECONDS = 120.0

EVENT_BROKER_STATE_ATTRIBUTE = "event_broker"

AUDIT_ID_PATTERN = re.compile(
    r"^[A-Za-z0-9._-]{1,128}$"
)

EVENT_NAME_PATTERN = re.compile(
    r"^[A-Za-z][A-Za-z0-9_.-]{0,63}$"
)

EVENT_TYPES = frozenset({
    "connected",
    "progress",
    "status",
    "stage_started",
    "stage_completed",
    "completed",
    "failed",
    "cancelled",
    "diagnostic",
    "heartbeat",
})

LOGGER = logging.getLogger(__name__)


# ============================================================
# EXCEPTIONS
# ============================================================

class EventBrokerError(Exception):
    """Base exception for event broker operations."""


class InvalidEventError(EventBrokerError):
    """Raised when an event or event payload is invalid."""


class EventBrokerClosedError(EventBrokerError):
    """Raised when publishing or subscribing to a closed broker."""


# ============================================================
# EVENT DATA STRUCTURE
# ============================================================

@dataclass(frozen=True, slots=True)
class AuditEvent:
    """
    Immutable event record.

    Event IDs are monotonically increasing integers represented
    as strings for compatibility with the SSE specification.
    """

    id: str
    audit_id: str
    event: str
    data: dict[str, Any]
    timestamp: str

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON-compatible event representation."""

        return {
            "id": self.id,
            "audit_id": self.audit_id,
            "event": self.event,
            "data": self.data,
            "timestamp": self.timestamp,
        }


@dataclass(slots=True)
class _Subscriber:
    """Internal subscriber information."""

    loop: asyncio.AbstractEventLoop
    queue: asyncio.Queue[AuditEvent]


# ============================================================
# VALIDATION HELPERS
# ============================================================

def _validate_audit_id(audit_id: str) -> str:
    """Validate an audit identifier."""

    if (
        not isinstance(audit_id, str)
        or not AUDIT_ID_PATTERN.fullmatch(audit_id.strip())
    ):
        raise InvalidEventError(
            "audit_id must contain 1-128 letters, numbers, "
            "periods, underscores or hyphens."
        )

    return audit_id.strip()


def _validate_event_name(event: str) -> str:
    """Validate an SSE event name."""

    if (
        not isinstance(event, str)
        or not EVENT_NAME_PATTERN.fullmatch(event)
    ):
        raise InvalidEventError(
            "Event name must start with a letter and contain "
            "only letters, numbers, periods, underscores "
            "or hyphens."
        )

    return event


def _validate_event_id(event_id: str | int | None) -> int:
    """Convert a replay cursor into a non-negative integer."""

    if event_id is None or event_id == "":
        return 0

    try:
        value = int(event_id)

    except (TypeError, ValueError) as exc:
        raise InvalidEventError(
            "Last-Event-ID must be a non-negative integer."
        ) from exc

    if value < 0:
        raise InvalidEventError(
            "Last-Event-ID must be a non-negative integer."
        )

    return value


def _json_safe(value: Any) -> Any:
    """Convert supported values into JSON-compatible values."""

    if value is None or isinstance(
        value,
        (str, int, float, bool),
    ):
        return value

    if isinstance(value, Mapping):
        return {
            str(key): _json_safe(item)
            for key, item in value.items()
        }

    if isinstance(value, (list, tuple, set, frozenset)):
        return [
            _json_safe(item)
            for item in value
        ]

    if hasattr(value, "model_dump"):
        return _json_safe(
            value.model_dump(mode="json")
        )

    if hasattr(value, "to_dict"):
        return _json_safe(
            value.to_dict()
        )

    if hasattr(value, "isoformat"):
        return value.isoformat()

    raise InvalidEventError(
        "Event payload contains an unsupported value: "
        f"{type(value).__name__}"
    )


def _utc_now() -> str:
    """Return a timezone-aware UTC timestamp."""

    return datetime.now(
        timezone.utc
    ).isoformat()


# ============================================================
# EVENT BROKER
# ============================================================

class EventBroker:
    """
    Thread-safe, in-process audit event broker.

    Each audit has its own bounded event history.

    Subscribers receive only events belonging to their audit.

    Publishing is synchronous and safe to call from worker
    threads. Subscriber queues are updated on their owning
    asyncio event loops.

    This broker is intentionally process-local. The project
    uses a single local Python application process rather
    than a distributed message broker.
    """

    def __init__(
        self,
        *,
        history_size: int = DEFAULT_EVENT_HISTORY,
        subscriber_queue_size: int = DEFAULT_SUBSCRIBER_QUEUE_SIZE,
    ) -> None:

        if (
            isinstance(history_size, bool)
            or not isinstance(history_size, int)
            or not 1 <= history_size <= MAX_EVENT_HISTORY
        ):
            raise ValueError(
                f"history_size must be between 1 and {MAX_EVENT_HISTORY}."
            )

        if (
            isinstance(subscriber_queue_size, bool)
            or not isinstance(subscriber_queue_size, int)
            or not 1 <= subscriber_queue_size <= MAX_SUBSCRIBER_QUEUE_SIZE
        ):
            raise ValueError(
                "subscriber_queue_size must be between "
                f"1 and {MAX_SUBSCRIBER_QUEUE_SIZE}."
            )

        self.history_size = history_size

        self.subscriber_queue_size = subscriber_queue_size

        self._lock = threading.RLock()

        self._history: dict[
            str,
            deque[AuditEvent],
        ] = defaultdict(
            lambda: deque(maxlen=self.history_size)
        )

        self._subscribers: dict[
            str,
            dict[str, _Subscriber],
        ] = defaultdict(dict)

        self._next_event_id = 1

        self._closed = False

    # --------------------------------------------------------
    # STATE
    # --------------------------------------------------------

    @property
    def closed(self) -> bool:
        """Return whether the broker has been closed."""

        with self._lock:
            return self._closed

    @property
    def subscriber_count(self) -> int:
        """Return the total number of active subscribers."""

        with self._lock:
            return sum(
                len(subscribers)
                for subscribers in self._subscribers.values()
            )

    # --------------------------------------------------------
    # INTERNAL QUEUE OPERATIONS
    # --------------------------------------------------------

    @staticmethod
    def _enqueue(
        subscriber: _Subscriber,
        event: AuditEvent,
    ) -> None:
        """
        Add an event to a subscriber queue.

        When a subscriber is too slow, its oldest queued event
        is discarded rather than blocking the crawler.
        """

        queue = subscriber.queue

        if queue.full():

            try:
                queue.get_nowait()

            except asyncio.QueueEmpty:
                pass

        try:
            queue.put_nowait(event)

        except asyncio.QueueFull:
            LOGGER.warning(
                "Unable to queue event %s for subscriber.",
                event.id,
            )

    # --------------------------------------------------------
    # EVENT PUBLISHING
    # --------------------------------------------------------

    def publish(
        self,
        audit_id: str,
        event: str,
        data: Mapping[str, Any] | None = None,
    ) -> dict[str, Any]:
        """
        Publish an event for an audit.

        This method is synchronous and thread-safe.

        Parameters
        ----------
        audit_id:
            Audit identifier.

        event:
            SSE event name, such as progress, completed or failed.

        data:
            JSON-compatible event payload.

        Returns
        -------
        dict
            The published event.
        """

        normalized_audit_id = _validate_audit_id(
            audit_id
        )

        normalized_event = _validate_event_name(
            event
        )

        if data is None:
            data = {}

        if not isinstance(data, Mapping):
            raise InvalidEventError(
                "Event data must be a mapping."
            )

        normalized_data = _json_safe(
            data
        )

        with self._lock:

            if self._closed:
                raise EventBrokerClosedError(
                    "Cannot publish to a closed EventBroker."
                )

            event_id = str(
                self._next_event_id
            )

            self._next_event_id += 1

            record = AuditEvent(
                id=event_id,
                audit_id=normalized_audit_id,
                event=normalized_event,
                data=normalized_data,
                timestamp=_utc_now(),
            )

            self._history[
                normalized_audit_id
            ].append(record)

            subscribers = list(
                self._subscribers[
                    normalized_audit_id
                ].values()
            )

        # Notify subscriber loops outside the broker lock.

        for subscriber in subscribers:

            try:

                subscriber.loop.call_soon_threadsafe(
                    self._enqueue,
                    subscriber,
                    record,
                )

            except RuntimeError:

                # A subscriber event loop may have shut down.

                LOGGER.debug(
                    "Subscriber event loop is no longer available."
                )

        return record.to_dict()

    # --------------------------------------------------------
    # STANDARD PROGRESS EVENTS
    # --------------------------------------------------------

    def publish_progress(
        self,
        audit_id: str,
        *,
        stage: str,
        completed: int,
        total: int,
        message: str | None = None,
        **extra: Any,
    ) -> dict[str, Any]:
        """Publish a standardized crawl progress event."""

        if (
            isinstance(completed, bool)
            or not isinstance(completed, int)
            or completed < 0
        ):
            raise InvalidEventError(
                "completed must be a non-negative integer."
            )

        if (
            isinstance(total, bool)
            or not isinstance(total, int)
            or total < 0
        ):
            raise InvalidEventError(
                "total must be a non-negative integer."
            )

        if not isinstance(stage, str) or not stage.strip():
            raise InvalidEventError(
                "stage must be a non-empty string."
            )

        percent = (
            round(completed / total * 100, 2)
            if total > 0
            else 0.0
        )

        payload = {
            "stage": stage.strip(),
            "completed": completed,
            "total": total,
            "percent": min(percent, 100.0),
            **extra,
        }

        if message is not None:
            payload["message"] = str(message)

        return self.publish(
            audit_id,
            "progress",
            payload,
        )

    def publish_status(
        self,
        audit_id: str,
        status: str,
        **extra: Any,
    ) -> dict[str, Any]:
        """Publish an audit status change."""

        if not isinstance(status, str) or not status.strip():
            raise InvalidEventError(
                "status must be a non-empty string."
            )

        return self.publish(
            audit_id,
            "status",
            {
                "status": status.strip(),
                **extra,
            },
        )

    def publish_completed(
        self,
        audit_id: str,
        **extra: Any,
    ) -> dict[str, Any]:
        """Publish successful audit completion."""

        return self.publish(
            audit_id,
            "completed",
            {
                "status": "completed",
                **extra,
            },
        )

    def publish_failed(
        self,
        audit_id: str,
        error: str,
        **extra: Any,
    ) -> dict[str, Any]:
        """Publish an audit failure."""

        if not isinstance(error, str) or not error.strip():
            raise InvalidEventError(
                "error must be a non-empty string."
            )

        return self.publish(
            audit_id,
            "failed",
            {
                "status": "failed",
                "error": error.strip(),
                **extra,
            },
        )

    def publish_cancelled(
        self,
        audit_id: str,
        **extra: Any,
    ) -> dict[str, Any]:
        """Publish audit cancellation."""

        return self.publish(
            audit_id,
            "cancelled",
            {
                "status": "cancelled",
                **extra,
            },
        )

    # --------------------------------------------------------
    # HISTORY
    # --------------------------------------------------------

    def get_history(
        self,
        audit_id: str,
        *,
        after_event_id: str | int | None = None,
        limit: int | None = None,
    ) -> list[dict[str, Any]]:
        """Return retained events for one audit."""

        normalized_audit_id = _validate_audit_id(
            audit_id
        )

        cursor = _validate_event_id(
            after_event_id
        )

        if limit is not None:

            if (
                isinstance(limit, bool)
                or not isinstance(limit, int)
                or limit < 1
            ):
                raise ValueError(
                    "limit must be a positive integer."
                )

        with self._lock:

            events = [
                event
                for event in self._history.get(
                    normalized_audit_id,
                    (),
                )
                if int(event.id) > cursor
            ]

        if limit is not None:
            events = events[-limit:]

        return [
            event.to_dict()
            for event in events
        ]

    # --------------------------------------------------------
    # ASYNC SUBSCRIPTIONS
    # --------------------------------------------------------

    async def subscribe(
        self,
        audit_id: str,
        *,
        last_event_id: str | int | None = None,
        heartbeat_seconds: float = DEFAULT_HEARTBEAT_SECONDS,
    ) -> AsyncIterator[AuditEvent | None]:
        """
        Subscribe to one audit's event stream.

        Previously retained events after last_event_id are
        replayed before newly published events.

        Yields None when a heartbeat interval expires.
        """

        normalized_audit_id = _validate_audit_id(
            audit_id
        )

        cursor = _validate_event_id(
            last_event_id
        )

        if (
            isinstance(heartbeat_seconds, bool)
            or not isinstance(heartbeat_seconds, (int, float))
            or not 0.1 <= heartbeat_seconds <= MAX_HEARTBEAT_SECONDS
        ):
            raise ValueError(
                "heartbeat_seconds must be between "
                f"0.1 and {MAX_HEARTBEAT_SECONDS}."
            )

        loop = asyncio.get_running_loop()

        subscriber_id = str(uuid4())

        queue: asyncio.Queue[AuditEvent] = asyncio.Queue(
            maxsize=self.subscriber_queue_size
        )

        subscriber = _Subscriber(
            loop=loop,
            queue=queue,
        )

        # Register the subscriber and snapshot replay history
        # under the same lock to prevent a missed-event race.

        with self._lock:

            if self._closed:
                raise EventBrokerClosedError(
                    "Cannot subscribe to a closed EventBroker."
                )

            replay = [
                event
                for event in self._history.get(
                    normalized_audit_id,
                    (),
                )
                if int(event.id) > cursor
            ]

            self._subscribers[
                normalized_audit_id
            ][subscriber_id] = subscriber

        try:

            # Replay retained events first.

            for event in replay:
                yield event

            # Then deliver live events.

            while True:

                try:

                    event = await asyncio.wait_for(
                        queue.get(),
                        timeout=float(heartbeat_seconds),
                    )

                    yield event

                except asyncio.TimeoutError:

                    yield None

        finally:

            with self._lock:

                subscribers = self._subscribers.get(
                    normalized_audit_id
                )

                if subscribers is not None:

                    subscribers.pop(
                        subscriber_id,
                        None,
                    )

                    if not subscribers:
                        self._subscribers.pop(
                            normalized_audit_id,
                            None,
                        )

    # --------------------------------------------------------
    # SHUTDOWN
    # --------------------------------------------------------

    def close(self) -> None:
        """Prevent new events and subscriptions."""

        with self._lock:
            self._closed = True

            # Existing subscribers leave through their normal
            # disconnect or cancellation cleanup paths.

    def __enter__(self) -> EventBroker:
        return self

    def __exit__(
        self,
        exc_type: Any,
        exc_value: Any,
        traceback: Any,
    ) -> None:
        self.close()


# ============================================================
# SSE SERIALIZATION
# ============================================================

def format_sse(
    event: AuditEvent,
) -> str:
    """
    Format an event according to the Server-Sent Events format.

    JSON is serialized onto a single data line to avoid
    ambiguity when payload strings contain newlines.
    """

    payload = json.dumps(
        event.data,
        ensure_ascii=False,
        separators=(",", ":"),
        allow_nan=False,
    )

    return (
        f"id: {event.id}\n"
        f"event: {event.event}\n"
        f"data: {payload}\n\n"
    )


def format_sse_heartbeat() -> str:
    """Return an SSE comment heartbeat."""

    return ": heartbeat\n\n"


# ============================================================
# APPLICATION BROKER ACCESS
# ============================================================

def get_event_broker(
    request: Request,
) -> EventBroker:
    """
    Return the application's shared EventBroker.

    The broker is initialized lazily and stored in
    application.state.event_broker.
    """

    application = request.app

    state = application.state

    broker = getattr(
        state,
        EVENT_BROKER_STATE_ATTRIBUTE,
        None,
    )

    if broker is not None:

        if not isinstance(broker, EventBroker):
            raise HTTPException(
                status_code=500,
                detail="The application event broker is invalid.",
            )

        return broker

    # The state attribute lock ensures only one broker is created.

    lock = getattr(
        state,
        "_event_broker_lock",
        None,
    )

    if lock is None:

        lock = threading.RLock()

        setattr(
            state,
            "_event_broker_lock",
            lock,
        )

    with lock:

        broker = getattr(
            state,
            EVENT_BROKER_STATE_ATTRIBUTE,
            None,
        )

        if broker is None:

            broker = EventBroker()

            setattr(
                state,
                EVENT_BROKER_STATE_ATTRIBUTE,
                broker,
            )

        return broker


# ============================================================
# SSE ROUTER
# ============================================================

router = APIRouter(
    tags=["Audit Events"],
)


@router.get(
    "/audits/{audit_id}/events",
    name="stream_audit_events",
    summary="Stream live audit progress events",
)
async def stream_audit_events(
    audit_id: str,
    request: Request,
    last_event_id: str | None = Query(
        default=None,
        alias="last_event_id",
    ),
):
    """
    Stream progress events for one audit using SSE.

    Browsers automatically reconnect to EventSource endpoints
    and send the Last-Event-ID header.

    The query parameter is also supported for clients that
    need to explicitly supply a replay cursor.
    """

    if not AUDIT_ID_PATTERN.fullmatch(
        audit_id.strip()
    ):
        raise HTTPException(
            status_code=422,
            detail="Invalid audit_id.",
        )

    # Confirm that the requested audit exists.

    archive = getattr(
        request.app.state,
        "archive",
        None,
    )

    if archive is None:

        raise HTTPException(
            status_code=503,
            detail="The audit archive is unavailable.",
        )

    try:

        archive.open_audit(
            audit_id
        )

    except Exception as exc:

        from storage.audit_archive import (
            AuditNotFoundError,
            InvalidAuditError,
        )

        if isinstance(
            exc,
            (
                AuditNotFoundError,
                InvalidAuditError,
            ),
        ):

            raise HTTPException(
                status_code=404,
                detail=f"Audit '{audit_id}' was not found.",
            ) from exc

        LOGGER.exception(
            "Unable to validate audit before SSE subscription."
        )

        raise HTTPException(
            status_code=500,
            detail="Unable to validate the requested audit.",
        ) from exc

    header_cursor = request.headers.get(
        "last-event-id"
    )

    cursor = (
        last_event_id
        if last_event_id is not None
        else header_cursor
    )

    try:

        normalized_cursor = _validate_event_id(
            cursor
        )

    except InvalidEventError as exc:

        raise HTTPException(
            status_code=400,
            detail=str(exc),
        ) from exc

    broker = get_event_broker(
        request
    )

    async def event_stream():

        try:

            async for event in broker.subscribe(
                audit_id,
                last_event_id=normalized_cursor,
            ):

                if await request.is_disconnected():
                    break

                if event is None:

                    yield format_sse_heartbeat()

                    continue

                yield format_sse(event)

        except asyncio.CancelledError:
            raise

        except EventBrokerClosedError:

            LOGGER.debug(
                "Event stream ended because the broker closed."
            )

        except Exception:

            LOGGER.exception(
                "Unexpected error while streaming audit events."
            )

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache, no-transform",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


# ============================================================
# PUBLIC EXPORTS
# ============================================================

__all__ = [
    "EVENTS_API_VERSION",
    "DEFAULT_EVENT_HISTORY",
    "DEFAULT_SUBSCRIBER_QUEUE_SIZE",
    "DEFAULT_HEARTBEAT_SECONDS",
    "EVENT_TYPES",
    "AuditEvent",
    "EventBroker",
    "EventBrokerError",
    "InvalidEventError",
    "EventBrokerClosedError",
    "format_sse",
    "format_sse_heartbeat",
    "get_event_broker",
    "router",
    "stream_audit_events",
]
