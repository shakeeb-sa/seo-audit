
"""
SEO Auditor - In-Process Background Task Manager.

Responsibilities:
- Execute background application tasks.
- Track task lifecycle and progress.
- Associate tasks with audit IDs.
- Support cooperative cancellation.
- Coordinate task checkpoints.
- Expose task status and results.
- Support synchronous and asynchronous callables.
- Shut down worker threads gracefully.

Architecture:
- Uses concurrent.futures.ThreadPoolExecutor.
- Does not require Redis, Celery or an external worker.
- Task state is maintained in process memory.
- Checkpoint persistence is delegated through an optional callback.
- Audit persistence remains the responsibility of storage services.

Python: 3.11+
External dependencies: None.
"""

from __future__ import annotations

import asyncio
import inspect
import threading
import time
import uuid

from concurrent.futures import (
    Future,
    ThreadPoolExecutor,
    TimeoutError as FutureTimeoutError,
)

from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Any, Callable, Mapping


# ============================================================
# DEFAULTS
# ============================================================

DEFAULT_MAX_WORKERS = 4
MAX_MAX_WORKERS = 64
MAX_TASK_MESSAGE_LENGTH = 2000
MAX_TASK_TYPE_LENGTH = 100
MAX_AUDIT_ID_LENGTH = 200


# ============================================================
# EXCEPTIONS
# ============================================================

class TaskManagerError(Exception):
    """Base exception for task manager operations."""


class TaskNotFoundError(TaskManagerError):
    """Raised when a task ID cannot be found."""


class TaskManagerShutdownError(TaskManagerError):
    """Raised when new tasks are submitted after shutdown."""


class TaskCancelledError(TaskManagerError):
    """Raised when a task detects a cancellation request."""


class TaskConfigurationError(TaskManagerError):
    """Raised when task configuration is invalid."""


class TaskCheckpointError(TaskManagerError):
    """Raised when checkpoint coordination fails."""


# ============================================================
# TASK STATUS
# ============================================================

class TaskStatus(str, Enum):
    """Supported background task lifecycle states."""

    PENDING = "pending"
    RUNNING = "running"
    CANCELLING = "cancelling"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


TERMINAL_STATUSES = frozenset({
    TaskStatus.COMPLETED,
    TaskStatus.FAILED,
    TaskStatus.CANCELLED,
})


# ============================================================
# TIME HELPERS
# ============================================================

def utc_now() -> str:
    """Return a timezone-aware UTC timestamp."""

    return (
        datetime.now(timezone.utc)
        .isoformat()
        .replace("+00:00", "Z")
    )


# ============================================================
# VALIDATION HELPERS
# ============================================================

def _validate_text(
    value: str,
    field_name: str,
    maximum_length: int,
    *,
    allow_empty: bool = False,
) -> str:
    """Validate a text value."""

    if not isinstance(value, str):

        raise TaskConfigurationError(
            f"{field_name} must be a string."
        )

    normalized = value.strip()

    if not allow_empty and not normalized:

        raise TaskConfigurationError(
            f"{field_name} cannot be empty."
        )

    if len(normalized) > maximum_length:

        raise TaskConfigurationError(
            f"{field_name} exceeds the maximum length."
        )

    return normalized


def _validate_max_workers(
    value: int,
) -> int:
    """Validate worker pool size."""

    if (
        isinstance(value, bool)
        or not isinstance(value, int)
        or not 1 <= value <= MAX_MAX_WORKERS
    ):

        raise TaskConfigurationError(
            f"max_workers must be between 1 and "
            f"{MAX_MAX_WORKERS}."
        )

    return value


def _validate_progress(
    current: int | float | None,
    total: int | float | None,
    percentage: float | None,
) -> tuple[float | None, float | None, float | None]:
    """Validate and calculate task progress."""

    normalized_current = None
    normalized_total = None
    normalized_percentage = None

    if current is not None:

        if (
            isinstance(current, bool)
            or not isinstance(current, (int, float))
            or current < 0
        ):

            raise TaskConfigurationError(
                "Progress current must be a non-negative number."
            )

        normalized_current = float(current)

    if total is not None:

        if (
            isinstance(total, bool)
            or not isinstance(total, (int, float))
            or total <= 0
        ):

            raise TaskConfigurationError(
                "Progress total must be a positive number."
            )

        normalized_total = float(total)

    if (
        normalized_current is not None
        and normalized_total is not None
        and normalized_current > normalized_total
    ):

        raise TaskConfigurationError(
            "Progress current cannot exceed total."
        )

    if percentage is not None:

        if (
            isinstance(percentage, bool)
            or not isinstance(percentage, (int, float))
            or not 0 <= percentage <= 100
        ):

            raise TaskConfigurationError(
                "Progress percentage must be between 0 and 100."
            )

        normalized_percentage = float(percentage)

    elif (
        normalized_current is not None
        and normalized_total is not None
    ):

        normalized_percentage = (
            normalized_current / normalized_total
        ) * 100

    return (
        normalized_current,
        normalized_total,
        normalized_percentage,
    )


# ============================================================
# TASK RECORD
# ============================================================

@dataclass
class TaskRecord:
    """Internal representation of a background task."""

    task_id: str

    task_type: str

    audit_id: str | None = None

    status: TaskStatus = TaskStatus.PENDING

    progress: float = 0.0

    current: float | None = None

    total: float | None = None

    message: str = "Task queued."

    created_at: str = field(default_factory=utc_now)

    started_at: str | None = None

    completed_at: str | None = None

    updated_at: str = field(default_factory=utc_now)

    result: Any = None

    error: str | None = None

    error_type: str | None = None

    checkpoint_count: int = 0

    last_checkpoint_at: str | None = None

    checkpoint_metadata: dict[str, Any] = field(
        default_factory=dict
    )

    cancellation_requested: bool = False

    future: Future[Any] | None = field(
        default=None,
        repr=False,
    )

    cancel_event: threading.Event = field(
        default_factory=threading.Event,
        repr=False,
    )

    def to_dict(
        self,
        *,
        include_result: bool = True,
    ) -> dict[str, Any]:
        """Return a public task snapshot."""

        result = {
            "task_id": self.task_id,
            "task_type": self.task_type,
            "audit_id": self.audit_id,
            "status": self.status.value,
            "progress": round(self.progress, 2),
            "current": self.current,
            "total": self.total,
            "message": self.message,
            "created_at": self.created_at,
            "started_at": self.started_at,
            "completed_at": self.completed_at,
            "updated_at": self.updated_at,
            "error": self.error,
            "error_type": self.error_type,
            "checkpoint_count": self.checkpoint_count,
            "last_checkpoint_at": self.last_checkpoint_at,
            "checkpoint_metadata": dict(
                self.checkpoint_metadata
            ),
            "cancellation_requested": self.cancellation_requested,
        }

        if include_result:
            result["result"] = self.result

        return result


# ============================================================
# TASK CONTEXT
# ============================================================

class TaskContext:
    """
    Context passed to a background task.

    Task functions receive this object as their first argument
    when submit() is called with pass_context=True.

    Example:

        def run_audit(context, audit_id):

            for index in range(100):

                context.raise_if_cancelled()

                # Perform one unit of work.

                context.report_progress(
                    current=index + 1,
                    total=100,
                    message="Processing pages",
                )

                if (index + 1) % 10 == 0:

                    context.checkpoint(
                        metadata={
                            "processed_pages": index + 1,
                        }
                    )

            return {"processed": 100}
    """

    def __init__(
        self,
        manager: TaskManager,
        task_id: str,
    ) -> None:

        self._manager = manager
        self.task_id = task_id

    @property
    def task(self) -> dict[str, Any]:
        """Return the current task snapshot."""

        return self._manager.get_task(
            self.task_id
        )

    @property
    def audit_id(self) -> str | None:
        """Return the associated audit ID."""

        return self.task.get(
            "audit_id"
        )

    @property
    def cancellation_requested(self) -> bool:
        """Check whether cancellation has been requested."""

        return self._manager.is_cancellation_requested(
            self.task_id
        )

    def raise_if_cancelled(self) -> None:
        """Stop execution when cancellation is requested."""

        if self.cancellation_requested:

            raise TaskCancelledError(
                f"Task '{self.task_id}' was cancelled."
            )

    def report_progress(
        self,
        *,
        current: int | float | None = None,
        total: int | float | None = None,
        percentage: float | None = None,
        message: str | None = None,
    ) -> dict[str, Any]:
        """Update task progress."""

        self.raise_if_cancelled()

        return self._manager.update_progress(
            self.task_id,
            current=current,
            total=total,
            percentage=percentage,
            message=message,
        )

    def checkpoint(
        self,
        *,
        payload: Any = None,
        metadata: Mapping[str, Any] | None = None,
    ) -> dict[str, Any]:
        """
        Coordinate a task checkpoint.

        Payload is passed to the optional checkpoint handler.
        It is not automatically stored in task memory.

        Metadata is retained in the task snapshot.
        """

        self.raise_if_cancelled()

        return self._manager.record_checkpoint(
            self.task_id,
            payload=payload,
            metadata=metadata,
        )

    def wait_if_cancelled(
        self,
        timeout: float | None = None,
    ) -> bool:
        """
        Wait for cancellation.

        Returns True when cancellation was requested.
        Returns False when the timeout expires.
        """

        return self._manager._wait_for_cancellation(
            self.task_id,
            timeout,
        )


# ============================================================
# TASK MANAGER
# ============================================================

class TaskManager:
    """
    Thread-safe in-process background task manager.

    The manager maintains task state in memory and delegates
    optional checkpoint persistence to a caller-provided handler.

    A task function receives TaskContext as its first argument
    by default.

    Example:

        manager = TaskManager(max_workers=4)

        task_id = manager.submit(
            run_audit,
            "audit-123",
            audit_id="audit-123",
            task_type="audit",
        )

        task = manager.get_task(task_id)

        manager.shutdown()
    """

    def __init__(
        self,
        max_workers: int = DEFAULT_MAX_WORKERS,
        *,
        checkpoint_handler: Callable[..., Any] | None = None,
        on_update: Callable[[dict[str, Any]], Any] | None = None,
    ) -> None:
        """Initialize the worker pool and task registry."""

        self.max_workers = _validate_max_workers(
            max_workers
        )

        if (
            checkpoint_handler is not None
            and not callable(checkpoint_handler)
        ):

            raise TaskConfigurationError(
                "checkpoint_handler must be callable."
            )

        if (
            on_update is not None
            and not callable(on_update)
        ):

            raise TaskConfigurationError(
                "on_update must be callable."
            )

        self._checkpoint_handler = checkpoint_handler
        self._on_update = on_update

        self._executor = ThreadPoolExecutor(
            max_workers=self.max_workers,
            thread_name_prefix="seo-audit-task",
        )

        self._tasks: dict[str, TaskRecord] = {}

        self._lock = threading.RLock()

        self._shutdown = False

    # --------------------------------------------------------
    # INTERNAL HELPERS
    # --------------------------------------------------------

    def _get_record(
        self,
        task_id: str,
    ) -> TaskRecord:
        """Retrieve a task record under the manager lock."""

        record = self._tasks.get(
            task_id
        )

        if record is None:

            raise TaskNotFoundError(
                f"Task '{task_id}' was not found."
            )

        return record

    def _notify(
        self,
        snapshot: dict[str, Any],
    ) -> None:
        """Notify the optional observer without breaking task execution."""

        if self._on_update is None:
            return

        try:

            self._on_update(
                snapshot
            )

        except Exception:
            # Observer errors must not corrupt task state.
            pass

    def _snapshot(
        self,
        task_id: str,
    ) -> dict[str, Any]:

        with self._lock:

            return self._get_record(
                task_id
            ).to_dict()

    def _set_status(
        self,
        task_id: str,
        status: TaskStatus,
        *,
        message: str | None = None,
    ) -> None:
        """Update task lifecycle state."""

        with self._lock:

            record = self._get_record(
                task_id
            )

            if record.status in TERMINAL_STATUSES:
                return

            record.status = status

            if message is not None:
                record.message = message

            if status == TaskStatus.RUNNING:
                record.started_at = (
                    record.started_at or utc_now()
                )

            if status in TERMINAL_STATUSES:
                record.completed_at = utc_now()

            record.updated_at = utc_now()

            snapshot = record.to_dict()

        self._notify(
            snapshot
        )

    def _execute_task(
        self,
        task_id: str,
        function: Callable[..., Any],
        args: tuple[Any, ...],
        kwargs: dict[str, Any],
        pass_context: bool,
    ) -> Any:
        """Execute one synchronous or asynchronous background task."""

        context = TaskContext(
            self,
            task_id,
        )

        with self._lock:

            record = self._get_record(
                task_id
            )

            if record.cancel_event.is_set():

                record.status = TaskStatus.CANCELLED
                record.message = "Task cancelled before execution."
                record.completed_at = utc_now()
                record.updated_at = utc_now()

                snapshot = record.to_dict()

                cancelled_before_start = True

            else:

                record.status = TaskStatus.RUNNING
                record.started_at = utc_now()
                record.message = "Task running."
                record.updated_at = utc_now()

                snapshot = record.to_dict()

                cancelled_before_start = False

        self._notify(
            snapshot
        )

        if cancelled_before_start:

            raise TaskCancelledError(
                f"Task '{task_id}' was cancelled before execution."
            )

        try:

            context.raise_if_cancelled()

            call_args = (
                (context,) + args
                if pass_context
                else args
            )

            result = function(
                *call_args,
                **kwargs,
            )

            if inspect.isawaitable(result):

                result = asyncio.run(
                    result
                )

            context.raise_if_cancelled()

            with self._lock:

                record = self._get_record(
                    task_id
                )

                if record.cancel_event.is_set():

                    record.status = TaskStatus.CANCELLED
                    record.message = "Task cancelled."
                    record.completed_at = utc_now()
                    record.updated_at = utc_now()

                    snapshot = record.to_dict()

                    cancelled = True

                else:

                    record.status = TaskStatus.COMPLETED
                    record.progress = 100.0
                    record.message = "Task completed."
                    record.result = result
                    record.completed_at = utc_now()
                    record.updated_at = utc_now()

                    snapshot = record.to_dict()

                    cancelled = False

            self._notify(
                snapshot
            )

            if cancelled:

                raise TaskCancelledError(
                    f"Task '{task_id}' was cancelled."
                )

            return result

        except TaskCancelledError:

            with self._lock:

                record = self._get_record(
                    task_id
                )

                if record.status not in TERMINAL_STATUSES:

                    record.status = TaskStatus.CANCELLED
                    record.message = "Task cancelled."
                    record.completed_at = utc_now()
                    record.updated_at = utc_now()

                snapshot = record.to_dict()

            self._notify(
                snapshot
            )

            raise

        except Exception as exc:

            with self._lock:

                record = self._get_record(
                    task_id
                )

                if record.status not in TERMINAL_STATUSES:

                    if record.cancel_event.is_set():

                        record.status = TaskStatus.CANCELLED
                        record.message = "Task cancelled."
                        record.error = None
                        record.error_type = None

                    else:

                        record.status = TaskStatus.FAILED
                        record.message = "Task failed."
                        record.error = str(exc)[:MAX_TASK_MESSAGE_LENGTH]
                        record.error_type = type(exc).__name__

                    record.completed_at = utc_now()
                    record.updated_at = utc_now()

                snapshot = record.to_dict()

            self._notify(
                snapshot
            )

            raise

    # --------------------------------------------------------
    # SUBMIT TASK
    # --------------------------------------------------------

    def submit(
        self,
        function: Callable[..., Any],
        *args: Any,
        audit_id: str | None = None,
        task_type: str = "general",
        kwargs: Mapping[str, Any] | None = None,
        pass_context: bool = True,
    ) -> str:
        """
        Submit a task to the background worker pool.

        Parameters
        ----------
        function:
            Synchronous or asynchronous callable.

        *args:
            Positional arguments passed to the callable.

        audit_id:
            Optional audit associated with the task.

        task_type:
            Task classification such as audit, export or analysis.

        kwargs:
            Keyword arguments passed to the callable.

        pass_context:
            When True, TaskContext is passed as the first argument.

        Returns
        -------
        str
            Unique task ID.
        """

        if not callable(function):

            raise TaskConfigurationError(
                "function must be callable."
            )

        if not isinstance(pass_context, bool):

            raise TaskConfigurationError(
                "pass_context must be a boolean."
            )

        normalized_type = _validate_text(
            task_type,
            "task_type",
            MAX_TASK_TYPE_LENGTH,
        )

        normalized_audit_id = None

        if audit_id is not None:

            normalized_audit_id = _validate_text(
                audit_id,
                "audit_id",
                MAX_AUDIT_ID_LENGTH,
            )

        if kwargs is None:
            normalized_kwargs = {}

        elif isinstance(kwargs, Mapping):
            normalized_kwargs = dict(kwargs)

        else:

            raise TaskConfigurationError(
                "kwargs must be a mapping."
            )

        task_id = str(
            uuid.uuid4()
        )

        record = TaskRecord(
            task_id=task_id,
            task_type=normalized_type,
            audit_id=normalized_audit_id,
        )

        with self._lock:

            if self._shutdown:

                raise TaskManagerShutdownError(
                    "Cannot submit tasks after manager shutdown."
                )

            self._tasks[task_id] = record

            try:

                future = self._executor.submit(
                    self._execute_task,
                    task_id,
                    function,
                    tuple(args),
                    normalized_kwargs,
                    pass_context,
                )

                record.future = future

            except Exception:

                self._tasks.pop(
                    task_id,
                    None,
                )

                raise

            snapshot = record.to_dict()

        self._notify(
            snapshot
        )

        return task_id

    # --------------------------------------------------------
    # PROGRESS
    # --------------------------------------------------------

    def update_progress(
        self,
        task_id: str,
        *,
        current: int | float | None = None,
        total: int | float | None = None,
        percentage: float | None = None,
        message: str | None = None,
    ) -> dict[str, Any]:
        """Update the progress of a running task."""

        normalized_current, normalized_total, normalized_percentage = (
            _validate_progress(
                current,
                total,
                percentage,
            )
        )

        normalized_message = None

        if message is not None:

            normalized_message = _validate_text(
                message,
                "message",
                MAX_TASK_MESSAGE_LENGTH,
                allow_empty=True,
            )

        with self._lock:

            record = self._get_record(
                task_id
            )

            if record.status != TaskStatus.RUNNING:

                raise TaskManagerError(
                    "Progress can only be updated while a task is running."
                )

            if normalized_current is not None:
                record.current = normalized_current

            if normalized_total is not None:
                record.total = normalized_total

            if normalized_percentage is not None:
                record.progress = normalized_percentage

            elif (
                normalized_current is not None
                and normalized_total is not None
            ):

                record.progress = (
                    normalized_current / normalized_total
                ) * 100

            if normalized_message is not None:
                record.message = normalized_message

            record.updated_at = utc_now()

            snapshot = record.to_dict()

        self._notify(
            snapshot
        )

        return snapshot

    # --------------------------------------------------------
    # CANCELLATION
    # --------------------------------------------------------

    def cancel(
        self,
        task_id: str,
    ) -> bool:
        """
        Request cooperative cancellation.

        Returns False when the task is already terminal.
        A running Python function must check TaskContext
        to stop its own work safely.
        """

        with self._lock:

            record = self._get_record(
                task_id
            )

            if record.status in TERMINAL_STATUSES:
                return False

            record.cancel_event.set()

            record.cancellation_requested = True

            if record.status == TaskStatus.PENDING:

                record.message = (
                    "Cancellation requested before execution."
                )

                if (
                    record.future is not None
                    and record.future.cancel()
                ):

                    record.status = TaskStatus.CANCELLED
                    record.completed_at = utc_now()
                    record.message = "Task cancelled before execution."

                else:

                    record.status = TaskStatus.CANCELLING

            else:

                record.status = TaskStatus.CANCELLING
                record.message = "Cancellation requested."

            record.updated_at = utc_now()

            snapshot = record.to_dict()

        self._notify(
            snapshot
        )

        return True

    def is_cancellation_requested(
        self,
        task_id: str,
    ) -> bool:
        """Return the task cancellation flag."""

        with self._lock:

            return self._get_record(
                task_id
            ).cancel_event.is_set()

    def _wait_for_cancellation(
        self,
        task_id: str,
        timeout: float | None = None,
    ) -> bool:
        """Wait for a task's cancellation event."""

        if timeout is not None:

            if (
                isinstance(timeout, bool)
                or not isinstance(timeout, (int, float))
                or timeout < 0
            ):

                raise TaskConfigurationError(
                    "timeout must be a non-negative number."
                )

        with self._lock:

            event = self._get_record(
                task_id
            ).cancel_event

        return event.wait(
            timeout
        )

    # --------------------------------------------------------
    # CHECKPOINT COORDINATION
    # --------------------------------------------------------

    def record_checkpoint(
        self,
        task_id: str,
        *,
        payload: Any = None,
        metadata: Mapping[str, Any] | None = None,
    ) -> dict[str, Any]:
        """
        Record a checkpoint and invoke the optional persistence handler.

        The handler signature is:

            handler(task_id, audit_id, payload, metadata)

        Checkpoint handler errors raise TaskCheckpointError.
        """

        if metadata is None:
            normalized_metadata = {}

        elif isinstance(metadata, Mapping):
            normalized_metadata = dict(metadata)

        else:

            raise TaskConfigurationError(
                "checkpoint metadata must be a mapping."
            )

        with self._lock:

            record = self._get_record(
                task_id
            )

            if record.status != TaskStatus.RUNNING:

                raise TaskManagerError(
                    "Checkpoints can only be recorded "
                    "while a task is running."
                )

            audit_id = record.audit_id

        if self._checkpoint_handler is not None:

            try:

                self._checkpoint_handler(
                    task_id,
                    audit_id,
                    payload,
                    normalized_metadata,
                )

            except Exception as exc:

                raise TaskCheckpointError(
                    "Checkpoint persistence failed: "
                    f"{type(exc).__name__}: {exc}"
                ) from exc

        timestamp = utc_now()

        with self._lock:

            record = self._get_record(
                task_id
            )

            if record.status != TaskStatus.RUNNING:

                raise TaskManagerError(
                    "Task stopped before checkpoint registration."
                )

            record.checkpoint_count += 1

            record.last_checkpoint_at = timestamp

            record.checkpoint_metadata = (
                normalized_metadata
            )

            record.updated_at = timestamp

            snapshot = record.to_dict()

        self._notify(
            snapshot
        )

        return snapshot

    # --------------------------------------------------------
    # TASK RETRIEVAL
    # --------------------------------------------------------

    def get_task(
        self,
        task_id: str,
        *,
        include_result: bool = True,
    ) -> dict[str, Any]:
        """Return one task's current state."""

        with self._lock:

            return self._get_record(
                task_id
            ).to_dict(
                include_result=include_result
            )

    def list_tasks(
        self,
        *,
        audit_id: str | None = None,
        status: TaskStatus | str | None = None,
        task_type: str | None = None,
        limit: int = 100,
    ) -> list[dict[str, Any]]:
        """Return filtered task snapshots, newest first."""

        if (
            isinstance(limit, bool)
            or not isinstance(limit, int)
            or not 1 <= limit <= 1000
        ):

            raise TaskConfigurationError(
                "limit must be between 1 and 1000."
            )

        normalized_status = None

        if status is not None:

            try:

                normalized_status = TaskStatus(
                    status
                )

            except ValueError as exc:

                raise TaskConfigurationError(
                    f"Unsupported task status: {status!r}."
                ) from exc

        normalized_type = None

        if task_type is not None:

            normalized_type = _validate_text(
                task_type,
                "task_type",
                MAX_TASK_TYPE_LENGTH,
            )

        with self._lock:

            records = list(
                self._tasks.values()
            )

            filtered = []

            for record in records:

                if (
                    audit_id is not None
                    and record.audit_id != audit_id
                ):
                    continue

                if (
                    normalized_status is not None
                    and record.status != normalized_status
                ):
                    continue

                if (
                    normalized_type is not None
                    and record.task_type != normalized_type
                ):
                    continue

                filtered.append(
                    record
                )

            filtered.sort(
                key=lambda item: item.created_at,
                reverse=True,
            )

            return [
                record.to_dict()
                for record in filtered[:limit]
            ]

    # --------------------------------------------------------
    # WAIT FOR TASK
    # --------------------------------------------------------

    def wait(
        self,
        task_id: str,
        timeout: float | None = None,
    ) -> dict[str, Any]:
        """
        Wait for task completion and return its final snapshot.

        A timeout does not cancel the task.
        """

        if timeout is not None:

            if (
                isinstance(timeout, bool)
                or not isinstance(timeout, (int, float))
                or timeout < 0
            ):

                raise TaskConfigurationError(
                    "timeout must be a non-negative number."
                )

        with self._lock:

            record = self._get_record(
                task_id
            )

            future = record.future

            if future is None:

                return record.to_dict()

        try:

            future.result(
                timeout=timeout
            )

        except FutureTimeoutError:

            raise

        except TaskCancelledError:

            pass

        except Exception:

            # Failure information is already recorded
            # in the task snapshot.

            pass

        return self.get_task(
            task_id
        )

    # --------------------------------------------------------
    # MANAGER INFORMATION
    # --------------------------------------------------------

    @property
    def is_shutdown(self) -> bool:
        """Return whether the manager has been shut down."""

        with self._lock:
            return self._shutdown

    def statistics(self) -> dict[str, Any]:
        """Return aggregate task counts."""

        with self._lock:

            counts = {
                status.value: 0
                for status in TaskStatus
            }

            for record in self._tasks.values():

                counts[
                    record.status.value
                ] += 1

            return {
                "total_tasks": len(self._tasks),
                "max_workers": self.max_workers,
                "is_shutdown": self._shutdown,
                "status_counts": counts,
            }

    # --------------------------------------------------------
    # SHUTDOWN
    # --------------------------------------------------------

    def shutdown(
        self,
        *,
        wait: bool = True,
        cancel_pending: bool = False,
    ) -> None:
        """
        Shut down the worker pool.

        Running Python functions are not forcibly terminated.
        They must cooperate by checking TaskContext cancellation.
        """

        if not isinstance(wait, bool):
            raise TaskConfigurationError(
                "wait must be a boolean."
            )

        if not isinstance(cancel_pending, bool):
            raise TaskConfigurationError(
                "cancel_pending must be a boolean."
            )

        with self._lock:

            if self._shutdown:
                return

            self._shutdown = True

            if cancel_pending:

                for record in self._tasks.values():

                    if record.status == TaskStatus.PENDING:

                        record.cancel_event.set()

                        record.cancellation_requested = True

                        if (
                            record.future is not None
                            and record.future.cancel()
                        ):

                            record.status = TaskStatus.CANCELLED

                            record.message = (
                                "Task cancelled during manager shutdown."
                            )

                            record.completed_at = utc_now()

                            record.updated_at = utc_now()

        self._executor.shutdown(
            wait=wait,
            cancel_futures=cancel_pending,
        )

    # --------------------------------------------------------
    # CONTEXT MANAGER
    # --------------------------------------------------------

    def __enter__(self) -> TaskManager:
        """Support with-statement usage."""

        if self.is_shutdown:

            raise TaskManagerShutdownError(
                "Task manager has already been shut down."
            )

        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc_value: BaseException | None,
        traceback: Any,
    ) -> None:
        """Gracefully shut down the worker pool."""

        self.shutdown(
            wait=True,
            cancel_pending=False,
        )


# ============================================================
# PUBLIC EXPORTS
# ============================================================

__all__ = [
    "DEFAULT_MAX_WORKERS",
    "TaskManagerError",
    "TaskNotFoundError",
    "TaskManagerShutdownError",
    "TaskCancelledError",
    "TaskConfigurationError",
    "TaskCheckpointError",
    "TaskStatus",
    "TaskRecord",
    "TaskContext",
    "TaskManager",
    "utc_now",
]
