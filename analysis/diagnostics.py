
"""
SEO Auditor - Central Diagnostics and Data Quality Engine.

File: analysis/diagnostics.py
Module: F039

Responsibilities:
- Collect crawl and network failures.
- Collect extraction and parser errors.
- Record blocked and skipped operations.
- Track partial page and resource results.
- Capture browser errors and failed requests.
- Detect and report data-quality events.
- Normalize diagnostic records.
- Classify diagnostic severity.
- Preserve evidence and source context.
- Deduplicate repeated diagnostic events.
- Aggregate diagnostics by severity, category and page.
- Support DataManager integration.
- Produce export-ready diagnostic datasets.

Architecture:
- This module records operational and data-quality events.
- It does not perform crawling or extraction.
- It does not make indexability decisions.
- It does not calculate SEO scores.
- It does not generate Excel or HTML reports.

Dependencies:
- Python standard library only.

Important:
- Never silently discard an error.
- Never interpret an unknown result as success.
- Preserve original error messages.
- Keep unavailable information as None.
- Do not bypass robots.txt, authentication, CAPTCHA or WAF.
"""

from __future__ import annotations

import hashlib
import json
import logging
import re

from collections import Counter, defaultdict
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from enum import Enum
from threading import RLock
from typing import Any, Iterable, Mapping, Sequence

from domain.diagnostic import (
    DiagnosticRecord as CanonicalDiagnosticRecord,
    DiagnosticStatus,
)


LOGGER = logging.getLogger(__name__)


# ============================================================
# CONSTANTS
# ============================================================

DIAGNOSTICS_SCHEMA_VERSION = "1.1"

DEFAULT_MAX_DIAGNOSTICS = 500000

DEFAULT_MESSAGE_LENGTH = 20000

DEFAULT_SOURCE_LENGTH = 2000

DEFAULT_CATEGORY = "general"

VALID_SEVERITIES = {
    "critical",
    "error",
    "warning",
    "info",
    "unknown",
}

VALID_STATUSES = {
    "open",
    "resolved",
    "ignored",
    "acknowledged",
}

VALID_OPERATION_OUTCOMES = {
    "completed",
    "failed",
    "blocked",
    "skipped",
    "partial",
    "unknown",
}

VALID_STAGES = {
    "discovery",
    "scheduling",
    "robots",
    "fetch",
    "redirect",
    "render",
    "extraction",
    "analysis",
    "storage",
    "reporting",
    "configuration",
    "unknown",
}

CATEGORY_SEVERITY = {
    "security": "critical",
    "data_corruption": "critical",
    "crawl_failure": "error",
    "network_failure": "error",
    "http_failure": "error",
    "tls_failure": "error",
    "dns_failure": "error",
    "timeout": "warning",
    "blocked": "warning",
    "robots_blocked": "warning",
    "authentication_required": "warning",
    "rate_limited": "warning",
    "captcha_detected": "warning",
    "waf_detected": "warning",
    "browser_failure": "error",
    "extraction_failure": "error",
    "parser_failure": "warning",
    "partial_result": "warning",
    "missing_data": "warning",
    "invalid_data": "warning",
    "conflicting_data": "warning",
    "truncated_data": "warning",
    "unsupported_content": "info",
    "skipped_operation": "info",
    "configuration": "warning",
    "storage_failure": "error",
    "reporting_failure": "error",
    "general": "info",
}

CATEGORY_KEYWORDS = {
    "dns_failure": (
        "dns",
        "name resolution",
        "getaddrinfo",
        "host not found",
    ),
    "tls_failure": (
        "ssl",
        "tls",
        "certificate verify",
        "certificate expired",
        "handshake failure",
    ),
    "timeout": (
        "timeout",
        "timed out",
        "deadline exceeded",
    ),
    "rate_limited": (
        "429",
        "too many requests",
        "rate limit",
    ),
    "authentication_required": (
        "401",
        "unauthorized",
        "authentication required",
    ),
    "robots_blocked": (
        "robots.txt",
        "disallowed by robots",
        "blocked by robots",
    ),
    "captcha_detected": (
        "captcha",
        "challenge page",
    ),
    "waf_detected": (
        "web application firewall",
        "waf",
        "bot protection",
    ),
    "storage_failure": (
        "disk full",
        "permission denied",
        "database error",
        "storage failure",
    ),
}


# ============================================================
# ENUMERATIONS
# ============================================================

class DiagnosticSeverity(str, Enum):
    """Diagnostic severity levels."""

    CRITICAL = "critical"
    ERROR = "error"
    WARNING = "warning"
    INFO = "info"
    UNKNOWN = "unknown"


class DiagnosticOperationOutcome(str, Enum):
    """Outcome of the operation that generated a diagnostic."""

    COMPLETED = "completed"
    FAILED = "failed"
    BLOCKED = "blocked"
    SKIPPED = "skipped"
    PARTIAL = "partial"
    UNKNOWN = "unknown"


class DiagnosticStage(str, Enum):
    """Pipeline stages where diagnostics originate."""

    DISCOVERY = "discovery"
    SCHEDULING = "scheduling"
    ROBOTS = "robots"
    FETCH = "fetch"
    REDIRECT = "redirect"
    RENDER = "render"
    EXTRACTION = "extraction"
    ANALYSIS = "analysis"
    STORAGE = "storage"
    REPORTING = "reporting"
    CONFIGURATION = "configuration"
    UNKNOWN = "unknown"


# ============================================================
# GENERAL HELPERS
# ============================================================

def utc_now() -> str:
    """Return an ISO-8601 UTC timestamp."""

    return datetime.now(
        timezone.utc
    ).isoformat()


def sha256_text(
    value: str,
) -> str:

    return hashlib.sha256(
        value.encode(
            "utf-8",
            errors="replace",
        )
    ).hexdigest()


def stable_id(
    prefix: str,
    *parts: Any,
) -> str:
    """Generate a deterministic identifier."""

    identity = "|".join(
        str(part)
        for part in parts
    )

    return (
        f"{prefix}_"
        + sha256_text(identity)[:24]
    )


def safe_string(
    value: Any,
    *,
    maximum: int = DEFAULT_MESSAGE_LENGTH,
) -> str | None:
    """Safely convert a value into a bounded string."""

    if value is None:
        return None

    if isinstance(value, bytes):

        value = value.decode(
            "utf-8",
            errors="replace",
        )

    result = str(value)

    if len(result) > maximum:

        result = (
            result[:maximum]
            + "... [truncated]"
        )

    return result


def normalize_text(
    value: Any,
) -> str:

    if value is None:
        return ""

    return re.sub(
        r"\s+",
        " ",
        str(value),
    ).strip()


def normalize_category(
    value: Any,
) -> str:
    """Normalize diagnostic category names."""

    normalized = normalize_text(
        value
    ).lower()

    normalized = re.sub(
        r"[^a-z0-9]+",
        "_",
        normalized,
    ).strip("_")

    return (
        normalized
        or DEFAULT_CATEGORY
    )


def normalize_severity(
    value: Any,
    *,
    default: str = "unknown",
) -> str:
    """
    Normalize diagnostic severity without inventing certainty.

    Unknown or unsupported severity values remain unknown unless
    an explicit valid fallback is supplied.
    """

    normalized = normalize_text(
        value
    ).lower()

    aliases = {
        "fatal": "critical",
        "high": "error",
        "medium": "warning",
        "low": "info",
        "notice": "info",
        "informational": "info",
        "n/a": "unknown",
        "n.a.": "unknown",
        "": "unknown",
    }

    normalized = aliases.get(
        normalized,
        normalized,
    )

    if normalized not in VALID_SEVERITIES:

        fallback = normalize_text(
            default
        ).lower()

        return (
            fallback
            if fallback in VALID_SEVERITIES
            else "unknown"
        )

    return normalized

def normalize_operation_outcome(
    value: Any,
    *,
    default: str = "unknown",
) -> str:
    """
    Normalize the result of an operation.

    Operation outcome is deliberately separate from
    diagnostic severity and diagnostic lifecycle status.
    """

    normalized = normalize_text(
        value
    ).lower()

    aliases = {
        "success": "completed",
        "succeeded": "completed",
        "successful": "completed",
        "complete": "completed",
        "error": "failed",
        "failure": "failed",
        "unsuccessful": "failed",
        "forbidden": "blocked",
        "rate_limited": "blocked",
        "rate limited": "blocked",
        "not_run": "skipped",
        "not executed": "skipped",
        "incomplete": "partial",
        "partially_completed": "partial",
        "": "unknown",
    }

    normalized = aliases.get(
        normalized,
        normalized,
    )

    if normalized not in VALID_OPERATION_OUTCOMES:

        fallback = normalize_text(
            default
        ).lower()

        return (
            fallback
            if fallback in VALID_OPERATION_OUTCOMES
            else "unknown"
        )

    return normalized

def normalize_stage(
    value: Any,
) -> str:

    normalized = normalize_text(
        value
    ).lower()

    aliases = {
        "crawl": "fetch",
        "crawler": "fetch",
        "http": "fetch",
        "browser": "render",
        "rendering": "render",
        "extract": "extraction",
        "analysis_engine": "analysis",
        "excel": "reporting",
    }

    normalized = aliases.get(
        normalized,
        normalized,
    )

    if normalized not in VALID_STAGES:
        return "unknown"

    return normalized


def json_safe(
    value: Any,
) -> Any:
    """Convert values into JSON-compatible representations."""

    if value is None:
        return None

    if isinstance(
        value,
        (str, int, float, bool),
    ):
        return value

    if isinstance(value, bytes):

        return value.decode(
            "utf-8",
            errors="replace",
        )

    if isinstance(value, Enum):
        return value.value

    if hasattr(value, "to_dict"):

        try:

            return json_safe(
                value.to_dict()
            )

        except Exception:
            pass

    if hasattr(value, "__dataclass_fields__"):

        try:

            return json_safe(
                asdict(value)
            )

        except Exception:
            pass

    if isinstance(value, Mapping):

        return {
            str(key): json_safe(item)
            for key, item in value.items()
        }

    if isinstance(value, (list, tuple, set)):

        return [
            json_safe(item)
            for item in value
        ]

    return str(value)


def get_value(
    obj: Any,
    *names: str,
    default: Any = None,
) -> Any:
    """Read a value from a dictionary or object."""

    if obj is None:
        return default

    if isinstance(obj, Mapping):

        for name in names:

            if name in obj:
                return obj[name]

    for name in names:

        try:

            value = getattr(
                obj,
                name,
            )

            if value is not None:
                return value

        except (
            AttributeError,
            TypeError,
        ):

            continue

    return default


def normalize_url(
    value: Any,
) -> str | None:
    """
    Preserve a URL as an observation.

    Do not remove query parameters or fragments because they
    may be relevant to diagnosing the original event.
    """

    if value is None:
        return None

    return safe_string(
        normalize_text(value),
        maximum=DEFAULT_SOURCE_LENGTH,
    )


# ============================================================
# DIAGNOSTIC CLASSIFICATION
# ============================================================

def infer_category(
    message: str,
    *,
    stage: str = "unknown",
    error_type: str | None = None,
    explicit_category: str | None = None,
) -> str:
    """
    Infer a category when the originating module did not
    provide one.

    Explicit categories always take precedence.
    """

    if explicit_category:

        return normalize_category(
            explicit_category
        )

    combined = " ".join((
        message,
        stage,
        error_type or "",
    )).lower()

    for category, keywords in CATEGORY_KEYWORDS.items():

        if any(
            keyword in combined
            for keyword in keywords
        ):

            return category

    if stage == "render":
        return "browser_failure"

    if stage == "extraction":
        return "extraction_failure"

    if stage == "storage":
        return "storage_failure"

    if stage == "reporting":
        return "reporting_failure"

    if stage == "fetch":
        return "network_failure"

    if stage == "robots":
        return "robots_blocked"

    if stage == "configuration":
        return "configuration"

    return DEFAULT_CATEGORY


def infer_severity(
    category: str,
    *,
    explicit_severity: str | None = None,
) -> str:

    if explicit_severity:

        return normalize_severity(
            explicit_severity
        )

    return CATEGORY_SEVERITY.get(
        category,
        "warning",
    )


def classify_http_status(
    status_code: int | None,
) -> tuple[str, str] | None:
    """
    Classify HTTP responses for diagnostics.

    A non-200 response is not automatically an error:
    redirects, 304 and legitimate 404 responses must remain
    distinguishable observations.
    """

    if status_code is None:
        return None

    try:

        code = int(
            status_code
        )

    except (
        ValueError,
        TypeError,
    ):

        return None

    if code in (401, 403):

        return (
            "blocked",
            "warning",
        )

    if code == 429:

        return (
            "rate_limited",
            "warning",
        )

    if 500 <= code <= 599:

        return (
            "http_failure",
            "error",
        )

    if code == 404:

        return (
            "http_not_found",
            "warning",
        )

    if 400 <= code <= 499:

        return (
            "http_client_error",
            "warning",
        )

    if 300 <= code <= 399:

        return (
            "http_redirect",
            "info",
        )

    return None


# ============================================================
# DATA MODELS
# ============================================================

@dataclass(slots=True)
class DiagnosticRecord:
    """
    One normalized diagnostic event.

    Stable IDs allow deduplication and relationships across
    the Pages, Resources, Findings and Diagnostics datasets.
    """

    diagnostic_id: str

    crawl_id: str | None

    page_id: str | None

    resource_id: str | None

    url: str | None

    category: str

    code: str

    severity: str

    status: str

    stage: str

    title: str

    message: str

    source: str | None

    error_type: str | None

    first_seen_at: str

    last_seen_at: str

    occurrence_count: int

    retryable: bool | None

    partial: bool

    blocked: bool

    operation_outcome: str = "unknown"

    details: dict[str, Any] = field(
        default_factory=dict
    )

    evidence: dict[str, Any] = field(
        default_factory=dict
    )

    tags: list[str] = field(
        default_factory=list
    )

    def to_dict(self) -> dict[str, Any]:

        return json_safe(
            asdict(self)
        )


def to_canonical_diagnostic(
    record: DiagnosticRecord,
    *,
    audit_id: Any = None,
) -> CanonicalDiagnosticRecord:
    """
    Convert an existing diagnostic dataclass into the
    canonical Pydantic diagnostic model.

    Preserves the original diagnostic information,
    including occurrence counts and evidence.
    """

    return CanonicalDiagnosticRecord(
        diagnostic_id=record.diagnostic_id,
        audit_id=audit_id,
        crawl_id=record.crawl_id,
        page_id=record.page_id,
        resource_id=record.resource_id,
        url=record.url,
        category=record.category,
        code=record.code,
        severity=record.severity,
        status=record.status,
        stage=record.stage,
        title=record.title,
        message=record.message,
        source=record.source,
        extractor=record.details.get("extractor"),
        error_type=record.error_type,
        first_seen_at=record.first_seen_at,
        last_seen_at=record.last_seen_at,
        occurrence_count=record.occurrence_count,
        retryable=record.retryable,
        partial=record.partial,
        blocked=record.blocked,
        operation_outcome=record.operation_outcome,
        details=json_safe(record.details),
        evidence=json_safe(record.evidence),
        tags=list(record.tags),
    )


def to_canonical_diagnostic(
    record: DiagnosticRecord,
    *,
    audit_id: Any = None,
) -> CanonicalDiagnosticRecord:
    """
    Convert an existing diagnostic dataclass into the
    canonical Pydantic diagnostic model.

    Preserves the original diagnostic information,
    including occurrence counts and evidence.
    """

    return CanonicalDiagnosticRecord(
        diagnostic_id=record.diagnostic_id,
        audit_id=audit_id,
        crawl_id=record.crawl_id,
        page_id=record.page_id,
        resource_id=record.resource_id,
        url=record.url,
        category=record.category,
        code=record.code,
        severity=record.severity,
        status=record.status,
        stage=record.stage,
        title=record.title,
        message=record.message,
        source=record.source,
        extractor=record.details.get("extractor"),
        error_type=record.error_type,
        first_seen_at=record.first_seen_at,
        last_seen_at=record.last_seen_at,
        occurrence_count=record.occurrence_count,
        retryable=record.retryable,
        partial=record.partial,
        blocked=record.blocked,
        operation_outcome=record.operation_outcome,
        details=json_safe(record.details),
        evidence=json_safe(record.evidence),
        tags=list(record.tags),
    )


@dataclass(slots=True)
class DiagnosticSummary:
    """Aggregated diagnostic statistics."""

    total: int

    critical: int

    errors: int

    warnings: int

    info: int

    open: int

    resolved: int

    ignored: int

    acknowledged: int

    blocked: int

    partial: int

    retryable: int

    failed: int

    skipped: int

    completed: int

    operation_unknown: int

    affected_pages: int

    affected_resources: int

    by_category: dict[str, int]

    by_stage: dict[str, int]

    by_severity: dict[str, int]

    by_status: dict[str, int]

    by_operation_outcome: dict[str, int]

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(slots=True)
class DiagnosticIngestionResult:
    """Result of importing diagnostics from another module."""

    received: int

    created: int

    deduplicated: int

    rejected: int

    diagnostics: list[str]

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


# ============================================================
# DIAGNOSTIC FACTORY
# ============================================================

def build_diagnostic(
    *,
    message: str,
    category: str | None = None,
    code: str | None = None,
    severity: str | None = None,
    stage: str = "unknown",
    title: str | None = None,
    crawl_id: str | None = None,
    page_id: str | None = None,
    resource_id: str | None = None,
    url: str | None = None,
    source: str | None = None,
    error_type: str | None = None,
    status: str = "open",
    retryable: bool | None = None,
    partial: bool = False,
    blocked: bool = False,
    operation_outcome: str = "unknown",
    details: Mapping[str, Any] | None = None,
    evidence: Mapping[str, Any] | None = None,
    tags: Sequence[str] | None = None,
    diagnostic_id: str | None = None,
) -> DiagnosticRecord:
    """Create one normalized diagnostic record."""

    clean_message = safe_string(
        message
    ) or "Diagnostic event without a message."

    clean_stage = normalize_stage(
        stage
    )

    clean_category = infer_category(
        clean_message,
        stage=clean_stage,
        error_type=error_type,
        explicit_category=category,
    )

    clean_severity = infer_severity(
        clean_category,
        explicit_severity=severity,
    )

    clean_status = normalize_text(
        status
    ).lower()

    if clean_status not in VALID_STATUSES:

        clean_status = "open"

    clean_operation_outcome = normalize_operation_outcome(
        operation_outcome
    )

    # Explicit blocked/partial flags provide a safe fallback
    # when older callers have not yet supplied an outcome.
    if clean_operation_outcome == "unknown":

        if blocked:

            clean_operation_outcome = "blocked"

        elif partial:

            clean_operation_outcome = "partial"

    clean_code = (
        normalize_category(code)
        if code
        else clean_category.upper()
    )

    clean_url = normalize_url(
        url
    )

    clean_source = safe_string(
        source,
        maximum=DEFAULT_SOURCE_LENGTH,
    )

    now = utc_now()

    identity = (
        crawl_id,
        page_id,
        resource_id,
        clean_url,
        clean_category,
        clean_code,
        clean_stage,
        clean_source,
        error_type,
        clean_message,
    )

    return DiagnosticRecord(
        diagnostic_id=(
            diagnostic_id
            or stable_id(
                "diagnostic",
                *identity,
            )
        ),
        crawl_id=crawl_id,
        page_id=page_id,
        resource_id=resource_id,
        url=clean_url,
        category=clean_category,
        code=clean_code,
        severity=clean_severity,
        status=clean_status,
        stage=clean_stage,
        title=safe_string(
            title or clean_category.replace(
                "_",
                " ",
            ).title(),
            maximum=500,
        ) or "Diagnostic",
        message=clean_message,
        source=clean_source,
        error_type=safe_string(
            error_type,
            maximum=500,
        ),
        first_seen_at=now,
        last_seen_at=now,
        occurrence_count=1,
        retryable=retryable,
        partial=bool(partial),
        blocked=bool(blocked),
        operation_outcome=clean_operation_outcome,
        details=json_safe(
            dict(details or {})
        ),
        evidence=json_safe(
            dict(evidence or {})
        ),
        tags=[
            normalize_category(tag)
            for tag in (tags or [])
            if normalize_text(tag)
        ],
    )


# ============================================================
# INPUT ADAPTERS
# ============================================================

def diagnostic_from_exception(
    exc: BaseException,
    *,
    stage: str,
    url: str | None = None,
    page_id: str | None = None,
    crawl_id: str | None = None,
    source: str | None = None,
    retryable: bool | None = None,
    details: Mapping[str, Any] | None = None,
) -> DiagnosticRecord:
    """Create a diagnostic from a Python exception."""

    error_type = type(exc).__name__

    message = safe_string(
        str(exc)
    ) or error_type

    return build_diagnostic(
        message=message,
        stage=stage,
        error_type=error_type,
        url=url,
        page_id=page_id,
        crawl_id=crawl_id,
        source=source,
        retryable=retryable,
        operation_outcome="failed",
        details=details,
        evidence={
            "exception_type": error_type,
        },
    )


def diagnostic_from_http(
    status_code: int,
    *,
    url: str,
    page_id: str | None = None,
    crawl_id: str | None = None,
    reason: str | None = None,
    headers: Mapping[str, Any] | None = None,
    source: str = "crawler.fetcher",
) -> DiagnosticRecord | None:
    """Create an HTTP diagnostic when the response warrants one."""

    classification = classify_http_status(
        status_code
    )

    if classification is None:
        return None

    category, severity = classification

    if category == "http_redirect":

        # Redirects are observations, not automatically failures.
        return None

    blocked = category in {
        "blocked",
        "rate_limited",
    }

    if blocked:

        operation_outcome = "blocked"

    elif 400 <= status_code <= 599:

        operation_outcome = "failed"

    else:

        operation_outcome = "unknown"

    message = (
        f"HTTP {status_code}"
        + (
            f": {reason}"
            if reason
            else ""
        )
    )

    return build_diagnostic(
        message=message,
        category=category,
        severity=severity,
        code=f"HTTP_{status_code}",
        stage="fetch",
        url=url,
        page_id=page_id,
        crawl_id=crawl_id,
        source=source,
        blocked=blocked,
        retryable=(
            True
            if status_code in (429, 500, 502, 503, 504)
            else False
        ),
        operation_outcome=operation_outcome,
        details={
            "status_code": status_code,
            "reason": reason,
        },
        evidence={
            "response_headers": json_safe(
                dict(headers or {})
            ),
        },
    )


def diagnostic_from_extraction(
    extractor: str,
    result: Any,
    *,
    page_url: str,
    page_id: str | None = None,
    crawl_id: str | None = None,
    source: str = "extraction",
) -> list[DiagnosticRecord]:
    """
    Import diagnostics and failures from an extraction result.

    Accepts dictionaries or objects exposing to_dict().
    """

    normalized = json_safe(
        result
    )

    if not isinstance(normalized, Mapping):

        return [
            build_diagnostic(
                message=(
                    f"Extractor {extractor} returned "
                    "an unsupported result representation."
                ),
                category="invalid_data",
                stage="extraction",
                url=page_url,
                page_id=page_id,
                crawl_id=crawl_id,
                source=source,
                details={
                    "extractor": extractor,
                    "result_type": type(result).__name__,
                },
            )
        ]

    diagnostics = []

    status = normalize_text(
        normalized.get(
            "status",
            normalized.get(
                "extraction_status",
                "",
            ),
        )
    ).lower()

    error = normalized.get(
        "error",
        normalized.get(
            "error_message"
        ),
    )

    if error or status in {
        "error",
        "failed",
        "failure",
    }:

        diagnostics.append(
            build_diagnostic(
                message=str(
                    error
                    or f"Extractor {extractor} reported status: {status}."
                ),
                category="extraction_failure",
                severity="error",
                stage="extraction",
                url=page_url,
                page_id=page_id,
                crawl_id=crawl_id,
                source=source,
                operation_outcome="failed",
                details={
                    "extractor": extractor,
                    "result_status": status,
                },
            )
        )

    if status in {
        "partial",
        "incomplete",
        "complete_with_diagnostics",
    }:

        diagnostics.append(
            build_diagnostic(
                message=(
                    f"Extractor {extractor} produced "
                    f"a {status} result."
                ),
                category="partial_result",
                severity="warning",
                stage="extraction",
                url=page_url,
                page_id=page_id,
                crawl_id=crawl_id,
                source=source,
                partial=True,
                operation_outcome="partial",
                details={
                    "extractor": extractor,
                    "result_status": status,
                },
            )
        )

    if status in {
        "skipped",
        "blocked",
    }:

        diagnostics.append(
            build_diagnostic(
                message=(
                    f"Extractor {extractor} was {status}."
                ),
                category=(
                    "blocked"
                    if status == "blocked"
                    else "skipped_operation"
                ),
                severity="warning" if status == "blocked" else "info",
                stage="extraction",
                url=page_url,
                page_id=page_id,
                crawl_id=crawl_id,
                source=source,
                blocked=status == "blocked",
                partial=status == "blocked",
                operation_outcome=(
                    "blocked"
                    if status == "blocked"
                    else "skipped"
                ),
                details={
                    "extractor": extractor,
                    "result_status": status,
                },
            )
        )

    raw_diagnostics = normalized.get(
        "diagnostics",
        [],
    )

    if not isinstance(raw_diagnostics, list):
        raw_diagnostics = [raw_diagnostics]

    for item in raw_diagnostics:

        if isinstance(item, Mapping):

            diagnostics.append(
                build_diagnostic(
                    message=str(
                        item.get(
                            "message",
                            item.get(
                                "error",
                                "Extractor diagnostic.",
                            ),
                        )
                    ),
                    category=item.get(
                        "category"
                    ),
                    severity=item.get(
                        "severity"
                    ),
                    code=item.get(
                        "code"
                    ),
                    stage="extraction",
                    url=page_url,
                    page_id=page_id,
                    crawl_id=crawl_id,
                    source=source,
                    operation_outcome=item.get(
                        "operation_outcome",
                        item.get("outcome", "unknown"),
                    ),
                    details={
                        "extractor": extractor,
                        **dict(item),
                    },
                )
            )

        else:

            diagnostics.append(
                build_diagnostic(
                    message=str(item),
                    category="extraction_failure",
                    stage="extraction",
                    url=page_url,
                    page_id=page_id,
                    crawl_id=crawl_id,
                    source=source,
                    details={
                        "extractor": extractor,
                    },
                )
            )

    return diagnostics


# ============================================================
# DIAGNOSTIC COLLECTOR
# ============================================================

class DiagnosticCollector:
    """
    Central diagnostic registry.

    Features:
    - Thread-safe ingestion.
    - Stable event IDs.
    - Duplicate aggregation.
    - Filtering.
    - Lifecycle management.
    - Summary generation.
    - Export-ready records.

    Repeated identical events increment occurrence_count
    rather than creating duplicate rows.
    """

    def __init__(
        self,
        *,
        crawl_id: str | None = None,
        max_diagnostics: int = DEFAULT_MAX_DIAGNOSTICS,
        data_manager: Any = None,
    ) -> None:

        if max_diagnostics < 1:

            raise ValueError(
                "max_diagnostics must be at least 1."
            )

        self.crawl_id = crawl_id

        self.max_diagnostics = max_diagnostics

        self.data_manager = data_manager

        self._records: dict[
            str,
            DiagnosticRecord,
        ] = {}

        self._lock = RLock()

        self._dropped_count = 0

    # --------------------------------------------------------
    # BASIC PROPERTIES
    # --------------------------------------------------------

    @property
    def total(self) -> int:

        with self._lock:

            return len(
                self._records
            )

    @property
    def dropped_count(self) -> int:

        with self._lock:

            return self._dropped_count

    # --------------------------------------------------------
    # RECORD CREATION
    # --------------------------------------------------------

    def add(
        self,
        *,
        message: str,
        category: str | None = None,
        code: str | None = None,
        severity: str | None = None,
        stage: str = "unknown",
        title: str | None = None,
        page_id: str | None = None,
        resource_id: str | None = None,
        url: str | None = None,
        source: str | None = None,
        error_type: str | None = None,
        status: str = "open",
        retryable: bool | None = None,
        partial: bool = False,
        blocked: bool = False,
        operation_outcome: str = "unknown",
        details: Mapping[str, Any] | None = None,
        evidence: Mapping[str, Any] | None = None,
        tags: Sequence[str] | None = None,
        diagnostic_id: str | None = None,
        deduplicate: bool = True,
    ) -> DiagnosticRecord:

        record = build_diagnostic(
            message=message,
            category=category,
            code=code,
            severity=severity,
            stage=stage,
            title=title,
            crawl_id=self.crawl_id,
            page_id=page_id,
            resource_id=resource_id,
            url=url,
            source=source,
            error_type=error_type,
            status=status,
            retryable=retryable,
            partial=partial,
            blocked=blocked,
            operation_outcome=operation_outcome,
            details=details,
            evidence=evidence,
            tags=tags,
            diagnostic_id=diagnostic_id,
        )

        return self.add_record(
            record,
            deduplicate=deduplicate,
        )

    # --------------------------------------------------------
    # RECORD INGESTION
    # --------------------------------------------------------

    def add_record(
        self,
        record: DiagnosticRecord | Mapping[str, Any],
        *,
        deduplicate: bool = True,
    ) -> DiagnosticRecord:
        """Add a normalized record or dictionary."""

        if isinstance(record, Mapping):

            record = self.record_from_mapping(
                record
            )

        if not isinstance(
            record,
            DiagnosticRecord,
        ):

            raise TypeError(
                "record must be DiagnosticRecord or a mapping."
            )

        with self._lock:

            existing = self._records.get(
                record.diagnostic_id
            )

            if existing is not None and deduplicate:

                existing.occurrence_count += (
                    record.occurrence_count
                )

                existing.last_seen_at = (
                    record.last_seen_at
                )

                existing.details = self._merge_mappings(
                    existing.details,
                    record.details,
                )

                existing.evidence = self._merge_mappings(
                    existing.evidence,
                    record.evidence,
                )

                existing.tags = sorted(
                    set(existing.tags)
                    | set(record.tags)
                )

                # A later critical/error observation must not
                # be downgraded by a lower-severity duplicate.
                existing.severity = self._highest_severity(
                    existing.severity,
                    record.severity,
                )

                existing.partial = (
                    existing.partial
                    or record.partial
                )

                existing.blocked = (
                    existing.blocked
                    or record.blocked
                )

                if existing.retryable is None:
                    existing.retryable = record.retryable

                existing.operation_outcome = (
                    self._highest_operation_outcome(
                        existing.operation_outcome,
                        record.operation_outcome,
                    )
                )

                return existing

            # When deduplication is disabled, preserve the new
            # event using a separate stable identifier.
            if existing is not None and not deduplicate:

                original_id = record.diagnostic_id

                record.diagnostic_id = stable_id(
                    "diagnostic",
                    original_id,
                    record.first_seen_at,
                    len(self._records),
                    self._dropped_count,
                )

                while record.diagnostic_id in self._records:

                    record.diagnostic_id = stable_id(
                        "diagnostic",
                        record.diagnostic_id,
                        utc_now(),
                    )

            if len(self._records) >= self.max_diagnostics:

                self._dropped_count += 1

                raise OverflowError(
                    "Diagnostic capacity reached. "
                    "Increase max_diagnostics or export and "
                    "clear the current diagnostic dataset."
                )

            self._records[
                record.diagnostic_id
            ] = record

            return record

    # --------------------------------------------------------
    # MAPPING CONVERSION
    # --------------------------------------------------------

    @staticmethod
    def record_from_mapping(
        data: Mapping[str, Any],
    ) -> DiagnosticRecord:

        message = (
            data.get("message")
            or data.get("error")
            or data.get("title")
            or "Imported diagnostic event."
        )

        record = build_diagnostic(
            message=str(message),
            category=data.get("category"),
            code=data.get("code"),
            severity=data.get("severity"),
            stage=data.get(
                "stage",
                data.get(
                    "source_stage",
                    "unknown",
                ),
            ),
            title=data.get("title"),
            crawl_id=data.get("crawl_id"),
            page_id=data.get("page_id"),
            resource_id=data.get("resource_id"),
            url=data.get(
                "url",
                data.get("page_url"),
            ),
            source=data.get("source"),
            error_type=data.get(
                "error_type"
            ),
            status=data.get(
                "status",
                "open",
            ),
            retryable=data.get(
                "retryable"
            ),
            partial=data.get(
                "partial",
                False,
            ),
            blocked=data.get(
                "blocked",
                False,
            ),
            operation_outcome=data.get(
                "operation_outcome",
                data.get(
                    "outcome",
                    "unknown",
                ),
            ),
            details=data.get(
                "details",
                {},
            ),
            evidence=data.get(
                "evidence",
                {},
            ),
            tags=data.get(
                "tags",
                [],
            ),
            diagnostic_id=data.get(
                "diagnostic_id"
            ),
        )

        first_seen = data.get(
            "first_seen_at"
        )

        last_seen = data.get(
            "last_seen_at"
        )

        occurrence_count = data.get(
            "occurrence_count",
            1,
        )

        if first_seen:
            record.first_seen_at = str(first_seen)

        if last_seen:
            record.last_seen_at = str(last_seen)

        try:

            record.occurrence_count = max(
                1,
                int(occurrence_count),
            )

        except (
            ValueError,
            TypeError,
        ):

            record.occurrence_count = 1

        return record

    # --------------------------------------------------------
    # INGESTION FROM OTHER MODULES
    # --------------------------------------------------------

    def ingest(
        self,
        items: Any,
        *,
        default_stage: str = "unknown",
        default_source: str | None = None,
        page_id: str | None = None,
        url: str | None = None,
        deduplicate: bool = True,
    ) -> DiagnosticIngestionResult:
        """
        Ingest one diagnostic or a collection of diagnostics.

        Supports:
        - DiagnosticRecord
        - Mapping
        - Lists and tuples
        - Objects exposing to_dict()
        - PageDataResult-like objects
        """

        if items is None:

            return DiagnosticIngestionResult(
                received=0,
                created=0,
                deduplicated=0,
                rejected=0,
                diagnostics=[],
            )

        # Accept result objects with a diagnostics property.
        nested = get_value(
            items,
            "diagnostics",
        )

        if nested is not None:

            items = nested

        elif hasattr(items, "to_dict"):

            try:

                converted = items.to_dict()

                if isinstance(converted, Mapping):

                    items = converted.get(
                        "diagnostics",
                        converted,
                    )

            except Exception:
                pass

        if isinstance(items, (str, bytes, Mapping, DiagnosticRecord)):

            items = [items]

        if not isinstance(items, Iterable):

            items = [items]

        received = 0
        created = 0
        deduplicated_count = 0
        rejected = 0
        errors = []

        for item in items:

            received += 1

            try:

                if isinstance(item, DiagnosticRecord):

                    record = item

                elif isinstance(item, Mapping):

                    data = dict(item)

                    data.setdefault(
                        "stage",
                        default_stage,
                    )

                    data.setdefault(
                        "source",
                        default_source,
                    )

                    data.setdefault(
                        "page_id",
                        page_id,
                    )

                    data.setdefault(
                        "url",
                        url,
                    )

                    if self.crawl_id:

                        data.setdefault(
                            "crawl_id",
                            self.crawl_id,
                        )

                    record = self.record_from_mapping(
                        data
                    )

                else:

                    raise TypeError(
                        "Unsupported diagnostic input: "
                        f"{type(item).__name__}"
                    )

                with self._lock:

                    existed = (
                        record.diagnostic_id
                        in self._records
                    )

                self.add_record(
                    record,
                    deduplicate=deduplicate,
                )

                if existed and deduplicate:

                    deduplicated_count += 1

                else:

                    created += 1

            except Exception as exc:

                rejected += 1

                error_message = (
                    f"{type(exc).__name__}: {exc}"
                )

                errors.append(
                    error_message
                )

                LOGGER.warning(
                    "Diagnostic ingestion failed: %s",
                    error_message,
                )

        return DiagnosticIngestionResult(
            received=received,
            created=created,
            deduplicated=deduplicated_count,
            rejected=rejected,
            diagnostics=errors,
        )

    # --------------------------------------------------------
    # EXCEPTION HANDLING
    # --------------------------------------------------------

    def capture_exception(
        self,
        exc: BaseException,
        *,
        stage: str,
        url: str | None = None,
        page_id: str | None = None,
        source: str | None = None,
        retryable: bool | None = None,
        details: Mapping[str, Any] | None = None,
    ) -> DiagnosticRecord:

        record = diagnostic_from_exception(
            exc,
            stage=stage,
            url=url,
            page_id=page_id,
            crawl_id=self.crawl_id,
            source=source,
            retryable=retryable,
            details=details,
        )

        return self.add_record(
            record
        )

    # --------------------------------------------------------
    # HTTP RESPONSE HANDLING
    # --------------------------------------------------------

    def capture_http(
        self,
        status_code: int,
        *,
        url: str,
        page_id: str | None = None,
        reason: str | None = None,
        headers: Mapping[str, Any] | None = None,
        source: str = "crawler.fetcher",
    ) -> DiagnosticRecord | None:

        record = diagnostic_from_http(
            status_code,
            url=url,
            page_id=page_id,
            crawl_id=self.crawl_id,
            reason=reason,
            headers=headers,
            source=source,
        )

        if record is None:
            return None

        return self.add_record(
            record
        )

    # --------------------------------------------------------
    # PARTIAL RESULT HANDLING
    # --------------------------------------------------------

    def record_partial_result(
        self,
        *,
        message: str,
        stage: str,
        url: str | None = None,
        page_id: str | None = None,
        source: str | None = None,
        details: Mapping[str, Any] | None = None,
    ) -> DiagnosticRecord:

        return self.add(
            message=message,
            category="partial_result",
            severity="warning",
            stage=stage,
            url=url,
            page_id=page_id,
            source=source,
            partial=True,
            operation_outcome="partial",
            details=details,
        )

    # --------------------------------------------------------
    # BLOCKED OPERATION HANDLING
    # --------------------------------------------------------

    def record_blocked(
        self,
        *,
        message: str,
        stage: str,
        url: str | None = None,
        page_id: str | None = None,
        source: str | None = None,
        category: str = "blocked",
        details: Mapping[str, Any] | None = None,
    ) -> DiagnosticRecord:

        return self.add(
            message=message,
            category=category,
            severity="warning",
            stage=stage,
            url=url,
            page_id=page_id,
            source=source,
            blocked=True,
            partial=True,
            operation_outcome="blocked",
            details=details,
            tags=[
                "access_boundary",
            ],
        )

    # --------------------------------------------------------
    # DATA QUALITY HANDLING
    # --------------------------------------------------------

    def record_data_quality(
        self,
        *,
        message: str,
        category: str = "invalid_data",
        url: str | None = None,
        page_id: str | None = None,
        source: str | None = None,
        severity: str = "warning",
        details: Mapping[str, Any] | None = None,
    ) -> DiagnosticRecord:

        allowed = {
            "missing_data",
            "invalid_data",
            "conflicting_data",
            "truncated_data",
            "data_corruption",
        }

        if category not in allowed:

            category = "invalid_data"

        return self.add(
            message=message,
            category=category,
            severity=severity,
            stage="analysis",
            url=url,
            page_id=page_id,
            source=source,
            details=details,
            tags=[
                "data_quality",
            ],
        )

    # --------------------------------------------------------
    # DEDUPLICATION HELPERS
    # --------------------------------------------------------

    @staticmethod
    def _merge_mappings(
        existing: dict[str, Any],
        incoming: dict[str, Any],
    ) -> dict[str, Any]:

        merged = dict(existing)

        for key, value in incoming.items():

            if key not in merged:

                merged[key] = value

            elif merged[key] != value:

                existing_value = merged[key]

                if not isinstance(existing_value, list):

                    existing_value = [
                        existing_value
                    ]

                if value not in existing_value:

                    existing_value.append(
                        value
                    )

                merged[key] = existing_value

        return merged

    @staticmethod
    def _highest_severity(
        first: str,
        second: str,
    ) -> str:

        priority = {
            "info": 1,
            "warning": 2,
            "error": 3,
            "critical": 4,
        }

    @staticmethod
    def _highest_operation_outcome(
        first: str,
        second: str,
    ) -> str:
        """
        Preserve the most consequential outcome when
        identical diagnostic events are deduplicated.
        """

        priority = {
            "unknown": 0,
            "completed": 1,
            "skipped": 2,
            "partial": 3,
            "blocked": 4,
            "failed": 5,
        }

        first = normalize_operation_outcome(first)

        second = normalize_operation_outcome(second)

        return max(
            (first, second),
            key=lambda item: priority[item],
        )

    # --------------------------------------------------------
    # QUERY AND FILTERING
    # --------------------------------------------------------

    def get(
        self,
        diagnostic_id: str,
    ) -> DiagnosticRecord | None:

        with self._lock:

            return self._records.get(
                diagnostic_id
            )

    def all(
        self,
    ) -> list[DiagnosticRecord]:

        with self._lock:

            return sorted(
                self._records.values(),
                key=lambda item: (
                    item.first_seen_at,
                    item.diagnostic_id,
                ),
            )

    def filter(
        self,
        *,
        severity: str | None = None,
        category: str | None = None,
        stage: str | None = None,
        status: str | None = None,
        page_id: str | None = None,
        resource_id: str | None = None,
        url: str | None = None,
        blocked: bool | None = None,
        partial: bool | None = None,
        retryable: bool | None = None,
    ) -> list[DiagnosticRecord]:

        records = self.all()

        result = []

        for item in records:

            if severity and item.severity != normalize_severity(severity):
                continue

            if category and item.category != normalize_category(category):
                continue

            if stage and item.stage != normalize_stage(stage):
                continue

            if status and item.status != status:
                continue

            if page_id is not None and item.page_id != page_id:
                continue

            if resource_id is not None and item.resource_id != resource_id:
                continue

            if url is not None and item.url != url:
                continue

            if blocked is not None and item.blocked != blocked:
                continue

            if partial is not None and item.partial != partial:
                continue

            if retryable is not None and item.retryable != retryable:
                continue

            result.append(item)

        return result

    # --------------------------------------------------------
    # LIFECYCLE MANAGEMENT
    # --------------------------------------------------------

    def update_status(
        self,
        diagnostic_id: str,
        status: str,
    ) -> DiagnosticRecord:

        if status not in VALID_STATUSES:

            raise ValueError(
                f"Invalid diagnostic status: {status}"
            )

        with self._lock:

            record = self._records.get(
                diagnostic_id
            )

            if record is None:

                raise KeyError(
                    f"Diagnostic not found: {diagnostic_id}"
                )

            record.status = status

            record.last_seen_at = utc_now()

            return record

    def resolve(
        self,
        diagnostic_id: str,
    ) -> DiagnosticRecord:

        return self.update_status(
            diagnostic_id,
            "resolved",
        )

    def acknowledge(
        self,
        diagnostic_id: str,
    ) -> DiagnosticRecord:

        return self.update_status(
            diagnostic_id,
            "acknowledged",
        )

    def ignore(
        self,
        diagnostic_id: str,
    ) -> DiagnosticRecord:

        return self.update_status(
            diagnostic_id,
            "ignored",
        )

    # --------------------------------------------------------
    # AGGREGATION
    # --------------------------------------------------------

    def summary(self) -> DiagnosticSummary:
        """Build a complete diagnostic summary."""

        records = self.all()

        severity_counts = Counter(
            item.severity
            for item in records
        )

        category_counts = Counter(
            item.category
            for item in records
        )

        stage_counts = Counter(
            item.stage
            for item in records
        )

        status_counts = Counter(
            item.status
            for item in records
        )

        # Count operation occurrences, not just unique
        # diagnostic records. Deduplicated events retain
        # their original occurrence_count.
        operation_counts = Counter()

        for item in records:

            outcome = normalize_operation_outcome(
                item.operation_outcome
            )

            try:

                occurrences = max(
                    1,
                    int(item.occurrence_count),
                )

            except (
                ValueError,
                TypeError,
            ):

                occurrences = 1

            operation_counts[outcome] += occurrences

        return DiagnosticSummary(
            total=len(records),

            critical=severity_counts["critical"],
            errors=severity_counts["error"],
            warnings=severity_counts["warning"],
            info=severity_counts["info"],

            open=status_counts["open"],
            resolved=status_counts["resolved"],
            ignored=status_counts["ignored"],
            acknowledged=status_counts["acknowledged"],

            blocked=operation_counts["blocked"],
            partial=operation_counts["partial"],

            retryable=sum(
                item.retryable is True
                for item in records
            ),

            failed=operation_counts["failed"],
            skipped=operation_counts["skipped"],
            completed=operation_counts["completed"],
            operation_unknown=operation_counts["unknown"],

            affected_pages=len({
                item.page_id
                for item in records
                if item.page_id
            }),

            affected_resources=len({
                item.resource_id
                for item in records
                if item.resource_id
            }),

            by_category=dict(
                sorted(category_counts.items())
            ),

            by_stage=dict(
                sorted(stage_counts.items())
            ),

            by_severity=dict(
                sorted(severity_counts.items())
            ),

            by_status=dict(
                sorted(status_counts.items())
            ),

            by_operation_outcome=dict(
                sorted(operation_counts.items())
            ),
        )

    def summary_by_page(
        self,
    ) -> dict[str, dict[str, Any]]:
        """Aggregate diagnostic counts for each affected page."""

        grouped = defaultdict(list)

        for item in self.all():

            if item.page_id:

                grouped[
                    item.page_id
                ].append(item)

        result = {}

        for page_id, records in grouped.items():

            result[page_id] = {
                "page_id": page_id,
                "diagnostic_count": len(records),
                "critical": sum(
                    item.severity == "critical"
                    for item in records
                ),
                "errors": sum(
                    item.severity == "error"
                    for item in records
                ),
                "warnings": sum(
                    item.severity == "warning"
                    for item in records
                ),
                "info": sum(
                    item.severity == "info"
                    for item in records
                ),
                "blocked": sum(
                    item.blocked
                    for item in records
                ),
                "partial": sum(
                    item.partial
                    for item in records
                ),
                "categories": dict(
                    Counter(
                        item.category
                        for item in records
                    )
                ),
            }

        return result

    def summary_by_url(
        self,
    ) -> dict[str, dict[str, Any]]:

        grouped = defaultdict(list)

        for item in self.all():

            if item.url:

                grouped[
                    item.url
                ].append(item)

        return {
            url: {
                "url": url,
                "diagnostic_count": len(records),
                "categories": dict(
                    Counter(
                        item.category
                        for item in records
                    )
                ),
                "severities": dict(
                    Counter(
                        item.severity
                        for item in records
                    )
                ),
            }
            for url, records in grouped.items()
        }

    # --------------------------------------------------------
    # DATA MANAGER INTEGRATION
    # --------------------------------------------------------

    def persist(
        self,
        data_manager: Any = None,
    ) -> int:
        """
        Persist diagnostics through an explicit DataManager API.

        Supported interfaces:
        - add_diagnostic_record(record)
        - add_diagnostic(record)
        - add_records("diagnostics", records)

        Does not guess arbitrary storage method names.
        """

        manager = (
            data_manager
            if data_manager is not None
            else self.data_manager
        )

        if manager is None:

            raise ValueError(
                "A DataManager instance is required."
            )

        records = [
            item.to_dict()
            for item in self.all()
        ]

        if not records:
            return 0

        method = getattr(
            manager,
            "add_diagnostic_record",
            None,
        )

        if callable(method):

            for record in records:

                method(
                    record
                )

            return len(records)

        method = getattr(
            manager,
            "add_diagnostic",
            None,
        )

        if callable(method):

            for record in records:

                method(
                    record
                )

            return len(records)

        method = getattr(
            manager,
            "add_records",
            None,
        )

        if callable(method):

            method(
                "diagnostics",
                records,
            )

            return len(records)

        raise TypeError(
            "DataManager must implement add_diagnostic_record(), "
            "add_diagnostic(), or add_records(dataset, records)."
        )

    # --------------------------------------------------------
    # EXPORT
    # --------------------------------------------------------

    def to_records(
        self,
    ) -> list[dict[str, Any]]:

        return [
            item.to_dict()
            for item in self.all()
        ]

    def to_canonical_records(
        self,
        *,
        audit_id: Any = None,
    ) -> list[CanonicalDiagnosticRecord]:
        """
        Return all collected diagnostics as canonical
        Pydantic records.

        The original to_records() method remains unchanged
        for backward compatibility.
        """

        return [
            to_canonical_diagnostic(
                item,
                audit_id=audit_id,
            )
            for item in self.all()
        ]

    def to_dict(
        self,
    ) -> dict[str, Any]:

        return {
            "schema_version": DIAGNOSTICS_SCHEMA_VERSION,
            "crawl_id": self.crawl_id,
            "generated_at": utc_now(),
            "summary": self.summary().to_dict(),
            "records": self.to_records(),
            "by_page": self.summary_by_page(),
            "dropped_count": self.dropped_count,
        }

    def to_json(
        self,
        *,
        indent: int | None = 2,
    ) -> str:

        return json.dumps(
            self.to_dict(),
            ensure_ascii=False,
            indent=indent,
            default=str,
        )

    # --------------------------------------------------------
    # CLEAR
    # --------------------------------------------------------

    def clear(
        self,
    ) -> int:
        """Clear in-memory diagnostics and return removed count."""

        with self._lock:

            removed = len(
                self._records
            )

            self._records.clear()

            return removed


# ============================================================
# CONVENIENCE FUNCTIONS
# ============================================================

def create_diagnostic(
    *,
    message: str,
    category: str | None = None,
    severity: str | None = None,
    stage: str = "unknown",
    url: str | None = None,
    page_id: str | None = None,
    source: str | None = None,
    details: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Create a diagnostic dictionary."""

    return build_diagnostic(
        message=message,
        category=category,
        severity=severity,
        stage=stage,
        url=url,
        page_id=page_id,
        source=source,
        details=details,
    ).to_dict()


def aggregate_diagnostics(
    records: Iterable[
        DiagnosticRecord | Mapping[str, Any]
    ],
) -> dict[str, Any]:
    """Aggregate an existing diagnostic collection."""

    collector = DiagnosticCollector()

    collector.ingest(
        records
    )

    return collector.to_dict()


def diagnose_http_status(
    status_code: int,
    *,
    url: str,
    page_id: str | None = None,
) -> dict[str, Any] | None:

    record = diagnostic_from_http(
        status_code,
        url=url,
        page_id=page_id,
    )

    return (
        record.to_dict()
        if record
        else None
    )


# ============================================================
# PUBLIC EXPORTS
# ============================================================

__all__ = [
    "DiagnosticSeverity",
    "DiagnosticStatus",
    "DiagnosticOperationOutcome",
    "DiagnosticStage",
    "DiagnosticRecord",
    "CanonicalDiagnosticRecord",
    "DiagnosticSummary",
    "DiagnosticIngestionResult",
    "DiagnosticCollector",
    "build_diagnostic",
    "create_diagnostic",
    "to_canonical_diagnostic",
    "diagnostic_from_exception",
    "diagnostic_from_http",
    "diagnostic_from_extraction",
    "classify_http_status",
    "infer_category",
    "infer_severity",
    "normalize_category",
    "normalize_severity",
    "normalize_operation_outcome",
    "normalize_stage",
    "aggregate_diagnostics",
    "diagnose_http_status",
    "json_safe",
    "stable_id",
    "utc_now",
    "DIAGNOSTICS_SCHEMA_VERSION",
    "DEFAULT_MAX_DIAGNOSTICS",
    "VALID_OPERATION_OUTCOMES",
]