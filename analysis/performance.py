
"""
SEO Auditor - Performance Analysis Engine.

File: analysis/performance.py
Module: F045

Responsibilities:
- Analyze available browser navigation timing.
- Analyze browser resource timing records.
- Extract valid TTFB and supporting timing milestones.
- Process available Core Web Vitals: LCP, INP and CLS.
- Process supporting metrics such as FCP, TBT and Speed Index.
- Analyze slow, large and failed resources.
- Distinguish laboratory measurements from field measurements.
- Preserve measurement provenance and collection conditions.
- Report missing, invalid and incomplete measurements.
- Generate page-level and crawl-level performance summaries.

Architecture:
- This module analyzes supplied observations only.
- It does not fetch URLs or launch browsers.
- It does not independently run Lighthouse.
- Browser lifecycle belongs to crawler/renderer.py.
- Resource extraction belongs to extraction/resources.py.
- Raw observations remain distinguishable from derived metrics.

Important measurement rules:
- Never infer INP from TBT.
- Never infer CLS from unrelated layout information.
- Never label a Lighthouse result as field data.
- Never label a browser timing observation as CrUX field data.
- Missing metrics remain unavailable, not zero.
- Unsupported measurements remain explicitly unsupported.
- All thresholds and classifications are configurable.
"""

from __future__ import annotations

import logging

from collections import Counter, defaultdict
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from typing import Any, Iterable, Mapping, Sequence
from urllib.parse import urlsplit


LOGGER = logging.getLogger(__name__)


# ============================================================
# CONSTANTS
# ============================================================

PERFORMANCE_SCHEMA_VERSION = "1.0"

SUPPORTED_METRICS = {
    "ttfb",
    "fcp",
    "lcp",
    "inp",
    "cls",
    "tbt",
    "speed_index",
    "dom_interactive",
    "dom_content_loaded",
    "load_event",
}

CORE_WEB_VITALS = {
    "lcp",
    "inp",
    "cls",
}

METRIC_UNITS = {
    "ttfb": "ms",
    "fcp": "ms",
    "lcp": "ms",
    "inp": "ms",
    "cls": "unitless",
    "tbt": "ms",
    "speed_index": "ms",
    "dom_interactive": "ms",
    "dom_content_loaded": "ms",
    "load_event": "ms",
}

# Thresholds represent commonly used web performance
# assessment boundaries. They are configurable and should
# be interpreted with the measurement methodology.

DEFAULT_THRESHOLDS = {
    "ttfb": {
        "good": 800,
        "poor": 1800,
        "unit": "ms",
    },
    "fcp": {
        "good": 1800,
        "poor": 3000,
        "unit": "ms",
    },
    "lcp": {
        "good": 2500,
        "poor": 4000,
        "unit": "ms",
    },
    "inp": {
        "good": 200,
        "poor": 500,
        "unit": "ms",
    },
    "cls": {
        "good": 0.10,
        "poor": 0.25,
        "unit": "unitless",
    },
    "tbt": {
        "good": 200,
        "poor": 600,
        "unit": "ms",
    },
}

DEFAULT_RESOURCE_SIZE_WARNING_BYTES = 500_000

DEFAULT_SLOW_RESOURCE_MS = 1_000

DEFAULT_MAX_RESOURCES_PER_PAGE = 100_000

DEFAULT_MAX_DIAGNOSTICS = 10_000

DEFAULT_MAX_PAGES = 1_000_000

DEFAULT_TOP_RESOURCE_COUNT = 10

DEFAULT_ROUND_DIGITS = 3

VALID_MEASUREMENT_TYPES = {
    "navigation",
    "resource",
    "lab",
    "field",
    "browser",
    "http",
    "unknown",
}

VALID_CONFIDENCE_LEVELS = {
    "high",
    "medium",
    "low",
    "unknown",
}


# ============================================================
# GENERAL HELPERS
# ============================================================

def get_value(
    obj: Any,
    *names: str,
    default: Any = None,
) -> Any:
    """Read a field from a mapping or Python object."""

    if obj is None:
        return default

    if isinstance(obj, Mapping):

        for name in names:

            value = obj.get(name)

            if value is not None:
                return value

        return default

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


def safe_float(
    value: Any,
    default: float | None = None,
) -> float | None:
    """Convert a value into a finite float."""

    if value is None:
        return default

    try:

        result = float(value)

        if not (
            result == result
            and abs(result) != float("inf")
        ):
            return default

        return result

    except (
        ValueError,
        TypeError,
        OverflowError,
    ):

        return default


def safe_int(
    value: Any,
    default: int = 0,
) -> int:

    try:
        return int(value)

    except (
        ValueError,
        TypeError,
        OverflowError,
    ):
        return default


def normalize_text(
    value: Any,
) -> str:

    if value is None:
        return ""

    return " ".join(
        str(value).split()
    )


def normalize_metric_name(
    name: str,
) -> str | None:
    """Map common external metric names to canonical names."""

    key = (
        normalize_text(name)
        .casefold()
        .replace("-", "_")
        .replace(" ", "_")
    )

    aliases = {
        "time_to_first_byte": "ttfb",
        "time_to_first_byte_ms": "ttfb",
        "first_byte": "ttfb",
        "first_contentful_paint": "fcp",
        "first_contentful_paint_ms": "fcp",
        "largest_contentful_paint": "lcp",
        "largest_contentful_paint_ms": "lcp",
        "interaction_to_next_paint": "inp",
        "interaction_to_next_paint_ms": "inp",
        "cumulative_layout_shift": "cls",
        "total_blocking_time": "tbt",
        "total_blocking_time_ms": "tbt",
        "speedindex": "speed_index",
        "speed_index_ms": "speed_index",
        "dominteractive": "dom_interactive",
        "domcontentloaded": "dom_content_loaded",
        "loadevent": "load_event",
    }

    key = aliases.get(
        key,
        key,
    )

    return (
        key
        if key in SUPPORTED_METRICS
        else None
    )


def normalize_measurement_type(
    value: Any,
) -> str:

    raw = normalize_text(
        value
    ).casefold()

    aliases = {
        "lab_data": "lab",
        "laboratory": "lab",
        "lighthouse": "lab",
        "crux": "field",
        "crux_field": "field",
        "real_user": "field",
        "real_user_monitoring": "field",
        "rum": "field",
        "navigation_timing": "navigation",
        "resource_timing": "resource",
        "performance_api": "browser",
    }

    raw = aliases.get(
        raw,
        raw,
    )

    return (
        raw
        if raw in VALID_MEASUREMENT_TYPES
        else "unknown"
    )


def normalize_url(
    value: Any,
) -> str | None:
    """Validate and normalize a URL without changing its identity."""

    if not isinstance(value, str):
        return None

    value = value.strip()

    if not value:
        return None

    try:

        parsed = urlsplit(
            value
        )

        if parsed.scheme.casefold() not in {
            "http",
            "https",
        }:
            return None

        if not parsed.hostname:
            return None

        hostname = parsed.hostname.casefold().rstrip(".")

        port = parsed.port

        if port == 80 and parsed.scheme.casefold() == "http":
            port = None

        if port == 443 and parsed.scheme.casefold() == "https":
            port = None

        netloc = hostname

        if port is not None:
            netloc += f":{port}"

        return parsed._replace(
            scheme=parsed.scheme.casefold(),
            netloc=netloc,
        ).geturl()

    except (
        ValueError,
        TypeError,
    ):
        return None


def current_timestamp() -> str:
    """Return an ISO-8601 UTC timestamp."""

    return datetime.now(
        timezone.utc
    ).isoformat()


# ============================================================
# RESULT MODELS
# ============================================================

@dataclass(slots=True)
class PerformanceDiagnostic:
    """A measurement or processing diagnostic."""

    code: str

    severity: str

    message: str

    page_url: str | None = None

    resource_url: str | None = None

    metric_name: str | None = None

    evidence: dict[str, Any] = field(
        default_factory=dict
    )

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(slots=True)
class PerformanceMetric:
    """One performance metric with provenance."""

    name: str

    value: float | None

    unit: str

    measurement_type: str

    source: str

    status: str

    rating: str

    confidence: str = "unknown"

    observed_at: str | None = None

    limitations: list[str] = field(
        default_factory=list
    )

    raw_value: Any = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(slots=True)
class ResourcePerformance:
    """Performance information for one resource request."""

    resource_url: str

    initiator_type: str | None

    duration_ms: float | None

    start_time_ms: float | None

    response_end_ms: float | None

    transfer_size_bytes: int | None

    encoded_body_size_bytes: int | None

    decoded_body_size_bytes: int | None

    status_code: int | None

    mime_type: str | None

    protocol: str | None

    is_third_party: bool | None

    is_failed: bool

    is_slow: bool

    is_large: bool

    timing_available: bool

    source: str

    limitations: list[str] = field(
        default_factory=list
    )

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(slots=True)
class PagePerformanceResult:
    """Performance analysis for one page."""

    page_id: str | None

    url: str

    metrics: dict[str, dict[str, Any]]

    navigation_timing: dict[str, Any]

    resource_summary: dict[str, Any]

    resources: list[dict[str, Any]]

    third_party_summary: dict[str, Any]

    performance_score: float | None

    performance_rating: str

    measurement_coverage: dict[str, Any]

    diagnostics: list[dict[str, Any]]

    measurement_context: dict[str, Any]

    schema_version: str = PERFORMANCE_SCHEMA_VERSION

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(slots=True)
class PerformanceAnalysisResult:
    """Complete performance analysis across a crawl."""

    total_pages: int

    analyzed_pages: int

    pages_with_navigation_timing: int

    pages_with_resource_timing: int

    pages_with_core_web_vitals: int

    total_resources: int

    failed_resources: int

    slow_resources: int

    large_resources: int

    page_results: list[dict[str, Any]]

    aggregate_summary: dict[str, Any]

    diagnostics: list[dict[str, Any]]

    configuration: dict[str, Any]

    generated_at: str

    schema_version: str = PERFORMANCE_SCHEMA_VERSION

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


# ============================================================
# PERFORMANCE ANALYZER
# ============================================================

class PerformanceAnalyzer:
    """
    Analyze available navigation, resource and lab measurements.

    Accepted page input:

    {
        "page_id": "page_001",
        "url": "https://example.com/",
        "navigation_timing": {...},
        "resource_timing": [...],
        "performance_metrics": {...},
        "lab_metrics": {...},
        "field_metrics": {...},
        "measurement_context": {...}
    }

    The analyzer also accepts alternate common field names.

    It never launches a browser or requests an external API.
    """

    def __init__(
        self,
        *,
        thresholds: Mapping[str, Mapping[str, Any]] | None = None,
        slow_resource_ms: float = DEFAULT_SLOW_RESOURCE_MS,
        large_resource_bytes: int = DEFAULT_RESOURCE_SIZE_WARNING_BYTES,
        max_resources_per_page: int = DEFAULT_MAX_RESOURCES_PER_PAGE,
        max_diagnostics: int = DEFAULT_MAX_DIAGNOSTICS,
        max_pages: int = DEFAULT_MAX_PAGES,
        top_resource_count: int = DEFAULT_TOP_RESOURCE_COUNT,
        include_resource_details: bool = True,
        calculate_composite_score: bool = True,
    ) -> None:

        if slow_resource_ms < 0:
            raise ValueError(
                "slow_resource_ms cannot be negative."
            )

        if large_resource_bytes < 0:
            raise ValueError(
                "large_resource_bytes cannot be negative."
            )

        if max_resources_per_page < 1:
            raise ValueError(
                "max_resources_per_page must be positive."
            )

        if max_diagnostics < 1:
            raise ValueError(
                "max_diagnostics must be positive."
            )

        if max_pages < 1:
            raise ValueError(
                "max_pages must be positive."
            )

        self.thresholds = {
            key: dict(value)
            for key, value in DEFAULT_THRESHOLDS.items()
        }

        if thresholds:

            for key, value in thresholds.items():

                metric = normalize_metric_name(
                    key
                )

                if metric is None:
                    continue

                self.thresholds[metric] = {
                    **self.thresholds.get(
                        metric,
                        {},
                    ),
                    **dict(value),
                }

        self.slow_resource_ms = float(
            slow_resource_ms
        )

        self.large_resource_bytes = int(
            large_resource_bytes
        )

        self.max_resources_per_page = int(
            max_resources_per_page
        )

        self.max_diagnostics = int(
            max_diagnostics
        )

        self.max_pages = int(
            max_pages
        )

        self.top_resource_count = int(
            top_resource_count
        )

        self.include_resource_details = bool(
            include_resource_details
        )

        self.calculate_composite_score = bool(
            calculate_composite_score
        )

        self._diagnostics: list[
            PerformanceDiagnostic
        ] = []

    # --------------------------------------------------------
    # CONFIGURATION
    # --------------------------------------------------------

    def configuration(self) -> dict[str, Any]:

        return {
            "thresholds": self.thresholds,
            "slow_resource_ms": self.slow_resource_ms,
            "large_resource_bytes": self.large_resource_bytes,
            "max_resources_per_page": self.max_resources_per_page,
            "max_diagnostics": self.max_diagnostics,
            "max_pages": self.max_pages,
            "top_resource_count": self.top_resource_count,
            "include_resource_details": self.include_resource_details,
            "calculate_composite_score": self.calculate_composite_score,
        }

    # --------------------------------------------------------
    # DIAGNOSTICS
    # --------------------------------------------------------

    def _add_diagnostic(
        self,
        code: str,
        severity: str,
        message: str,
        *,
        page_url: str | None = None,
        resource_url: str | None = None,
        metric_name: str | None = None,
        evidence: Mapping[str, Any] | None = None,
    ) -> None:

        if len(self._diagnostics) >= self.max_diagnostics:
            return

        self._diagnostics.append(
            PerformanceDiagnostic(
                code=code,
                severity=severity,
                message=message,
                page_url=page_url,
                resource_url=resource_url,
                metric_name=metric_name,
                evidence=dict(
                    evidence or {}
                ),
            )
        )

    # --------------------------------------------------------
    # INPUT DISCOVERY
    # --------------------------------------------------------

    @staticmethod
    def _get_navigation_data(
        page: Any,
    ) -> Mapping[str, Any] | None:

        value = get_value(
            page,
            "navigation_timing",
            "navigation",
            "navigation_data",
            "timing",
            "performance_navigation",
        )

        if isinstance(value, Mapping) and value:
            return value

        extraction_results = get_value(
            page,
            "extraction_results",
            default={},
        )

        if not isinstance(extraction_results, Mapping):
            return None

        for representation in (
            "rendered",
            "source",
        ):

            representation_data = extraction_results.get(
                representation,
                {},
            )

            if not isinstance(representation_data, Mapping):
                continue

            candidate = get_value(
                representation_data,
                "navigation_timing",
                "navigation",
                "performance",
            )

            if isinstance(candidate, Mapping):
                return candidate

        return None

    @staticmethod
    def _get_resource_data(
        page: Any,
    ) -> list[Any]:
        """
        Retrieve resource timing observations from direct
        fields or nested PageDataResult extraction results.

        Source representation is preferred. Rendered is
        used only as a fallback to avoid double-counting
        the same resource observations.
        """

        def extract_records(
            value: Any,
        ) -> list[Any]:

            if value is None:
                return []

            if not isinstance(
                value,
                Mapping,
            ):

                nested = get_value(
                    value,
                    "entries",
                    "resources",
                    "resource_timing",
                    "resource_timings",
                    default=None,
                )

                if nested is not None and nested is not value:

                    return extract_records(
                        nested
                    )

            if isinstance(value, Mapping):

                for key in (
                    "entries",
                    "resources",
                    "resource_timing",
                    "resource_timings",
                ):

                    candidate = value.get(key)

                    if candidate is not None:
                        return extract_records(candidate)

                return []

            if isinstance(value, Sequence) and not isinstance(
                value,
                (str, bytes),
            ):
                return list(value)

            if isinstance(value, Iterable) and not isinstance(
                value,
                (str, bytes, Mapping),
            ):
                return list(value)

            return []

        # ----------------------------------------------------
        # DIRECT RESOURCE INPUT
        # ----------------------------------------------------

        direct = get_value(
            page,
            "resource_timing",
            "resource_timings",
            "resources_timing",
            "performance_resources",
            "resources",
        )

        records = extract_records(
            direct
        )

        if records:
            return records

        # ----------------------------------------------------
        # NESTED EXTRACTION RESULTS
        # ----------------------------------------------------

        extraction_results = get_value(
            page,
            "extraction_results",
            default={},
        )

        if not isinstance(extraction_results, Mapping):
            return []

        for representation in (
            "source",
            "rendered",
        ):

            representation_data = extraction_results.get(
                representation,
                {},
            )

            if not isinstance(representation_data, Mapping):
                continue

            resource_result = representation_data.get(
                "resources"
            )

            records = extract_records(
                resource_result
            )

            if records:
                return records

        return []

    # --------------------------------------------------------
    # METRIC VALIDATION
    # --------------------------------------------------------

    @staticmethod
    def _valid_metric_value(
        name: str,
        value: Any,
    ) -> float | None:

        result = safe_float(
            value
        )

        if result is None:
            return None

        if result < 0:
            return None

        # CLS is a unitless metric and cannot be negative.
        if name == "cls" and result < 0:
            return None

        return result

    # --------------------------------------------------------
    # RATING
    # --------------------------------------------------------

    def _rate_metric(
        self,
        name: str,
        value: float | None,
    ) -> str:

        if value is None:
            return "unavailable"

        threshold = self.thresholds.get(
            name
        )

        if not threshold:
            return "unrated"

        good = safe_float(
            threshold.get("good")
        )

        poor = safe_float(
            threshold.get("poor")
        )

        if good is None or poor is None:
            return "unrated"

        if good > poor:
            return "unrated"

        if value <= good:
            return "good"

        if value <= poor:
            return "needs_improvement"

        return "poor"

    # --------------------------------------------------------
    # METRIC CREATION
    # --------------------------------------------------------

    def _make_metric(
        self,
        name: str,
        value: Any,
        *,
        measurement_type: str,
        source: str,
        confidence: str = "unknown",
        observed_at: str | None = None,
        limitations: Sequence[str] | None = None,
        raw_value: Any = None,
    ) -> PerformanceMetric:

        name = normalize_metric_name(
            name
        ) or name

        normalized_type = normalize_measurement_type(
            measurement_type
        )

        normalized_confidence = (
            confidence
            if confidence in VALID_CONFIDENCE_LEVELS
            else "unknown"
        )

        parsed_value = self._valid_metric_value(
            name,
            value,
        )

        issues = list(
            limitations or []
        )

        if parsed_value is None:

            if value is not None:

                issues.append(
                    "The supplied value was missing, invalid or outside the supported numeric range."
                )

                self._add_diagnostic(
                    "invalid_performance_metric",
                    "warning",
                    "A supplied performance metric could not be validated.",
                    metric_name=name,
                    evidence={
                        "raw_value": str(value),
                        "source": source,
                    },
                )

            status = (
                "invalid"
                if value is not None
                else "unavailable"
            )

        else:
            status = "available"

        # A browser observation is not automatically a
        # field measurement from real-user monitoring.
        if (
            normalized_type == "unknown"
            and name in CORE_WEB_VITALS
        ):

            issues.append(
                "Measurement type was not established; this value must not be interpreted as a verified field metric."
            )

        rating = self._rate_metric(
            name,
            parsed_value,
        )

        return PerformanceMetric(
            name=name,
            value=parsed_value,
            unit=METRIC_UNITS.get(
                name,
                "unknown",
            ),
            measurement_type=normalized_type,
            source=source,
            status=status,
            rating=rating,
            confidence=normalized_confidence,
            observed_at=observed_at,
            limitations=issues,
            raw_value=raw_value if raw_value is not None else value,
        )

    # --------------------------------------------------------
    # NAVIGATION TIMING
    # --------------------------------------------------------

    def _analyze_navigation(
        self,
        navigation: Mapping[str, Any] | None,
        *,
        page_url: str,
    ) -> tuple[dict[str, Any], dict[str, PerformanceMetric]]:
        """
        Analyze PerformanceNavigationTiming-style records.

        Browser Performance API timestamps are normally relative
        to the navigation time origin and expressed in milliseconds.
        """

        if not navigation:

            self._add_diagnostic(
                "navigation_timing_unavailable",
                "info",
                "Navigation Timing data was not supplied for this page.",
                page_url=page_url,
            )

            return {
                "available": False,
                "source": None,
                "timings": {},
                "limitations": [
                    "Navigation Timing data was not supplied."
                ],
            }, {}

        raw = dict(
            navigation
        )

        start = safe_float(
            get_value(
                raw,
                "startTime",
                "start_time",
                default=0,
            )
        )

        if start is None:
            start = 0.0

        fields = {
            "fetch_start": (
                "fetchStart",
                "fetch_start",
            ),
            "domain_lookup_start": (
                "domainLookupStart",
                "domain_lookup_start",
            ),
            "domain_lookup_end": (
                "domainLookupEnd",
                "domain_lookup_end",
            ),
            "connect_start": (
                "connectStart",
                "connect_start",
            ),
            "connect_end": (
                "connectEnd",
                "connect_end",
            ),
            "secure_connection_start": (
                "secureConnectionStart",
                "secure_connection_start",
            ),
            "request_start": (
                "requestStart",
                "request_start",
            ),
            "response_start": (
                "responseStart",
                "response_start",
            ),
            "response_end": (
                "responseEnd",
                "response_end",
            ),
            "dom_interactive": (
                "domInteractive",
                "dom_interactive",
            ),
            "dom_content_loaded_start": (
                "domContentLoadedEventStart",
                "dom_content_loaded_start",
            ),
            "dom_content_loaded_end": (
                "domContentLoadedEventEnd",
                "dom_content_loaded_end",
            ),
            "load_event_start": (
                "loadEventStart",
                "load_event_start",
            ),
            "load_event_end": (
                "loadEventEnd",
                "load_event_end",
            ),
        }

        timestamps = {}

        for output_name, aliases in fields.items():

            value = safe_float(
                get_value(
                    raw,
                    *aliases,
                )
            )

            if value is not None and value >= 0:
                timestamps[output_name] = value

        durations = {}

        def duration(
            name: str,
            start_name: str,
            end_name: str,
        ) -> float | None:

            first = timestamps.get(
                start_name
            )

            last = timestamps.get(
                end_name
            )

            if first is None or last is None:
                return None

            result = last - first

            if result < 0:
                return None

            return round(
                result,
                DEFAULT_ROUND_DIGITS,
            )

        durations["dns_lookup_ms"] = duration(
            "dns_lookup_ms",
            "domain_lookup_start",
            "domain_lookup_end",
        )

        durations["connection_ms"] = duration(
            "connection_ms",
            "connect_start",
            "connect_end",
        )

        durations["tls_handshake_ms"] = duration(
            "tls_handshake_ms",
            "secure_connection_start",
            "connect_end",
        )

        durations["request_ms"] = duration(
            "request_ms",
            "request_start",
            "response_start",
        )

        durations["response_ms"] = duration(
            "response_ms",
            "response_start",
            "response_end",
        )

        # ----------------------------------------------------
        # ELAPSED NAVIGATION MILESTONES
        # ----------------------------------------------------

        def elapsed_from_navigation_start(
            timestamp_name: str,
        ) -> float | None:

            timestamp = timestamps.get(
                timestamp_name
            )

            if timestamp is None:
                return None

            elapsed = timestamp - start

            if elapsed < 0:
                return None

            return round(
                elapsed,
                DEFAULT_ROUND_DIGITS,
            )

        durations["dom_interactive_ms"] = (
            elapsed_from_navigation_start(
                "dom_interactive"
            )
        )

        durations["dom_content_loaded_ms"] = (
            elapsed_from_navigation_start(
                "dom_content_loaded_end"
            )
        )

        durations["load_event_ms"] = (
            elapsed_from_navigation_start(
                "load_event_end"
            )
        )

        # ----------------------------------------------------
        # NAVIGATION TTFB
        # ----------------------------------------------------

        response_start = timestamps.get(
            "response_start"
        )

        ttfb = None

        # Navigation TTFB is measured from the navigation start
        # to the first response byte. This includes exposed redirect,
        # connection and request setup time, not only server wait time.

        if (
            response_start is not None
            and response_start > start
        ):

            ttfb = round(
                response_start - start,
                DEFAULT_ROUND_DIGITS,
            )

        else:

            explicit_ttfb = safe_float(
                get_value(
                    raw,
                    "ttfb_ms",
                    "time_to_first_byte_ms",
                )
            )

            if (
                explicit_ttfb is not None
                and explicit_ttfb >= 0
            ):
                ttfb = explicit_ttfb

        # ----------------------------------------------------
        # OBSERVATION AVAILABILITY
        # ----------------------------------------------------

        timing_observed = any(
            value > start
            for value in timestamps.values()
        )

        metrics = {}

        # ----------------------------------------------------
        # TTFB
        # ----------------------------------------------------

        if ttfb is not None:

            metrics["ttfb"] = self._make_metric(
                "ttfb",
                ttfb,
                measurement_type="navigation",
                source="browser_navigation_timing",
                confidence="high",
                limitations=[
                    "Browser navigation TTFB is based on navigation startTime and responseStart; exposed redirect and connection setup time is included."
                ],
            )

        # ----------------------------------------------------
        # DOM INTERACTIVE
        # ----------------------------------------------------

        if (
            timestamps.get("dom_interactive", 0) > start
            and durations["dom_interactive_ms"] is not None
        ):

            metrics["dom_interactive"] = self._make_metric(
                "dom_interactive",
                durations["dom_interactive_ms"],
                measurement_type="navigation",
                source="browser_navigation_timing",
                confidence="high",
            )

        # ----------------------------------------------------
        # DOM CONTENT LOADED
        # ----------------------------------------------------

        if (
            timestamps.get("dom_content_loaded_end", 0) > start
            and durations["dom_content_loaded_ms"] is not None
        ):

            metrics["dom_content_loaded"] = self._make_metric(
                "dom_content_loaded",
                durations["dom_content_loaded_ms"],
                measurement_type="navigation",
                source="browser_navigation_timing",
                confidence="high",
            )

        # ----------------------------------------------------
        # LOAD EVENT
        # ----------------------------------------------------

        if (
            timestamps.get("load_event_end", 0) > start
            and durations["load_event_ms"] is not None
        ):

            metrics["load_event"] = self._make_metric(
                "load_event",
                durations["load_event_ms"],
                measurement_type="navigation",
                source="browser_navigation_timing",
                confidence="high",
            )

        return {
            "available": any(
                value > start
                for value in timestamps.values()
            ),
            "source": "browser_navigation_timing",
            "timings": durations,
            "timestamps": timestamps,
            "transfer_size_bytes": safe_int(
                get_value(
                    raw,
                    "transferSize",
                    "transfer_size",
                    default=0,
                )
            ),
            "encoded_body_size_bytes": safe_int(
                get_value(
                    raw,
                    "encodedBodySize",
                    "encoded_body_size",
                    default=0,
                )
            ),
            "decoded_body_size_bytes": safe_int(
                get_value(
                    raw,
                    "decodedBodySize",
                    "decoded_body_size",
                    default=0,
                )
            ),
            "protocol": get_value(
                raw,
                "nextHopProtocol",
                "next_hop_protocol",
                "protocol",
            ),
            "redirect_count": safe_int(
                get_value(
                    raw,
                    "redirectCount",
                    "redirect_count",
                    default=0,
                )
            ),
            "type": get_value(
                raw,
                "type",
                "navigation_type",
            ),
            "limitations": [
                "Navigation timing depends on the browser, collection method and resource timing exposure.",
                "A browser navigation measurement is not a population-level field metric.",
                "Some timing values may be zero or unavailable due to redirects, caching or browser security restrictions.",
            ],
        }, metrics

    # --------------------------------------------------------
    # RESOURCE TIMING
    # --------------------------------------------------------

    def _analyze_resource(
        self,
        resource: Any,
        *,
        page_url: str,
    ) -> ResourcePerformance | None:
        """Analyze one resource timing observation."""

        raw_url = get_value(
            resource,
            "normalized_url",
            "name",
            "url",
            "resource_url",
            "href",
        )

        resource_url = normalize_url(
            raw_url
        )

        if not resource_url:

            self._add_diagnostic(
                "invalid_resource_url",
                "warning",
                "Resource timing record has no valid HTTP/HTTPS URL.",
                page_url=page_url,
            )

            return None

        # ----------------------------------------------------
        # NESTED RESOURCE TIMING
        # ----------------------------------------------------

        timing = get_value(
            resource,
            "timing",
            "timings",
            "resource_timing",
            default={},
        )

        if not isinstance(timing, Mapping):
            timing = {}

        start = safe_float(
            get_value(
                resource,
                "startTime",
                "start_time",
                default=get_value(
                    timing,
                    "startTime",
                    "start_time",
                ),
            )
        )

        end = safe_float(
            get_value(
                resource,
                "responseEnd",
                "response_end",
                default=get_value(
                    timing,
                    "responseEnd",
                    "response_end",
                ),
            )
        )

        duration = safe_float(
            get_value(
                resource,
                "duration",
                "duration_ms",
                default=get_value(
                    timing,
                    "duration",
                    "duration_ms",
                    "total_ms",
                ),
            )
        )

        if duration is None:

            if start is not None and end is not None:

                calculated = end - start

                if calculated >= 0:

                    duration = calculated

        if duration is not None and duration < 0:
            duration = None

         # ----------------------------------------------------
        # RESOURCE SIZE
        # ----------------------------------------------------

        transfer = safe_int(
            get_value(
                resource,
                "transferSize",
                "transfer_size",
                "transfer_size_bytes",
                default=get_value(
                    timing,
                    "transfer_size",
                    "transfer_size_bytes",
                    default=-1,
                ),
            ),
            default=-1,
        )

        encoded = safe_int(
            get_value(
                resource,
                "encodedBodySize",
                "encoded_body_size",
                "encoded_body_size_bytes",
                default=get_value(
                    timing,
                    "encoded_body_size",
                    "encoded_body_size_bytes",
                    default=-1,
                ),
            ),
            default=-1,
        )

        decoded = safe_int(
            get_value(
                resource,
                "decodedBodySize",
                "decoded_body_size",
                "decoded_body_size_bytes",
                default=get_value(
                    timing,
                    "decoded_body_size",
                    "decoded_body_size_bytes",
                    default=-1,
                ),
            ),
            default=-1,
        )

        transfer = (
            transfer
            if transfer >= 0
            else None
        )

        encoded = (
            encoded
            if encoded >= 0
            else None
        )

        decoded = (
            decoded
            if decoded >= 0
            else None
        )


        status = safe_int(
            get_value(
                resource,
                "status",
                "status_code",
                "http_status",
                default=0,
            )
        )

        if status <= 0:
            status = None

        initiator = normalize_text(
            get_value(
                resource,
                "initiatorType",
                "initiator_type",
                "resource_type",
                "type",
            )
        )

        mime_type = normalize_text(
            get_value(
                resource,
                "mimeType",
                "mime_type",
                "content_type",
            )
        )

        protocol = normalize_text(
            get_value(
                resource,
                "nextHopProtocol",
                "next_hop_protocol",
                "protocol",
            )
        )

        # ----------------------------------------------------
        # THIRD-PARTY CLASSIFICATION
        # ----------------------------------------------------

        explicit_third_party = get_value(
            resource,
            "third_party",
            "is_third_party",
        )

        if isinstance(
            explicit_third_party,
            bool,
        ):

            third_party = explicit_third_party

        else:

            page_host = urlsplit(
                page_url
            ).hostname

            resource_host = urlsplit(
                resource_url
            ).hostname

            third_party = None

            if page_host and resource_host:

                third_party = (
                    page_host.casefold()
                    != resource_host.casefold()
                )

        # ----------------------------------------------------
        # FAILURE CLASSIFICATION
        # ----------------------------------------------------

        explicit_failed = get_value(
            resource,
            "failed",
            "is_failed",
        )

        status_state = normalize_text(
            get_value(
                resource,
                "status_state",
                default="",
            )
        ).casefold()

        if isinstance(
            explicit_failed,
            bool,
        ):

            failed = explicit_failed

        else:

            failed = status_state in {
                "failed",
                "observed_failure",
                "http_error",
                "network_error",
            }

        if status is not None and status >= 400:
            failed = True

        slow = (
            duration is not None
            and duration >= self.slow_resource_ms
        )

        large = any(
            value is not None
            and value > self.large_resource_bytes
            for value in (
                transfer,
                encoded,
                decoded,
            )
        )

        limitations = []

        if all(
            value is None or value == 0
            for value in (
                transfer,
                encoded,
                decoded,
            )
        ):

            limitations.append(
                "Resource size may be unavailable, hidden by cache behavior or restricted by browser timing policy."
            )

        if status is None:

            limitations.append(
                "HTTP response status was not supplied in the timing record."
            )

        if duration is None:

            limitations.append(
                "Resource duration could not be derived from available timing timestamps."
            )

        return ResourcePerformance(
            resource_url=resource_url,
            initiator_type=initiator or None,
            duration_ms=duration,
            start_time_ms=start,
            response_end_ms=end,
            transfer_size_bytes=transfer,
            encoded_body_size_bytes=encoded,
            decoded_body_size_bytes=decoded,
            status_code=status,
            mime_type=mime_type or None,
            protocol=protocol or None,
            is_third_party=third_party,
            is_failed=failed,
            is_slow=slow,
            is_large=large,
            timing_available=duration is not None,
            source="browser_resource_timing",
            limitations=limitations,
        )

    # --------------------------------------------------------
    # RESOURCE COLLECTION
    # --------------------------------------------------------

    def _analyze_resources(
        self,
        resources: Sequence[Any],
        *,
        page_url: str,
    ) -> tuple[list[dict[str, Any]], dict[str, Any], dict[str, Any]]:
        """Analyze page resource timing and aggregate the results."""

        if len(resources) > self.max_resources_per_page:

            self._add_diagnostic(
                "resource_limit_exceeded",
                "warning",
                "Resource timing records exceeded the configured maximum.",
                page_url=page_url,
                evidence={
                    "observed": len(resources),
                    "maximum": self.max_resources_per_page,
                },
            )

            resources = resources[
                :self.max_resources_per_page
            ]

        analyzed = []

        for resource in resources:

            try:

                item = self._analyze_resource(
                    resource,
                    page_url=page_url,
                )

                if item is not None:

                    analyzed.append(
                        item.to_dict()
                    )

            except Exception as exc:

                self._add_diagnostic(
                    "resource_analysis_error",
                    "warning",
                    "A resource timing record could not be analyzed.",
                    page_url=page_url,
                    evidence={
                        "error": str(exc),
                    },
                )

                LOGGER.debug(
                    "Resource analysis error: %s",
                    exc,
                )

        durations = [
            item["duration_ms"]
            for item in analyzed
            if item["duration_ms"] is not None
        ]

        transfers = [
            item["transfer_size_bytes"]
            for item in analyzed
            if item["transfer_size_bytes"] is not None
        ]

        failed = [
            item
            for item in analyzed
            if item["is_failed"]
        ]

        slow = [
            item
            for item in analyzed
            if item["is_slow"]
        ]

        large = [
            item
            for item in analyzed
            if item["is_large"]
        ]

        third_party = [
            item
            for item in analyzed
            if item["is_third_party"] is True
        ]

        first_party = [
            item
            for item in analyzed
            if item["is_third_party"] is False
        ]

        by_type = Counter(
            item["initiator_type"] or "unknown"
            for item in analyzed
        )

        by_host = Counter()

        for item in analyzed:

            host = urlsplit(
                item["resource_url"]
            ).hostname

            if host:
                by_host[host] += 1

        total_transfer = sum(
            transfers
        )

        summary = {
            "available": bool(analyzed),
            "total_resources": len(analyzed),
            "resources_with_timing": len(durations),
            "failed_resources": len(failed),
            "slow_resources": len(slow),
            "large_resources": len(large),
            "third_party_resources": len(third_party),
            "first_party_resources": len(first_party),
            "unknown_party_resources": (
                len(analyzed)
                - len(third_party)
                - len(first_party)
            ),
            "total_transfer_size_bytes": (
                total_transfer
                if transfers
                else None
            ),
            "average_resource_duration_ms": (
                round(
                    sum(durations) / len(durations),
                    DEFAULT_ROUND_DIGITS,
                )
                if durations
                else None
            ),
            "maximum_resource_duration_ms": (
                round(
                    max(durations),
                    DEFAULT_ROUND_DIGITS,
                )
                if durations
                else None
            ),
            "resource_types": dict(
                by_type
            ),
            "resource_hosts": dict(
                by_host
            ),
            "limitations": [
                "Resource timing does not necessarily expose every resource requested by the browser.",
                "Cross-origin timing detail can be restricted without suitable Timing-Allow-Origin headers.",
                "Transfer sizes may be zero or incomplete for cached resources.",
                "A failed resource is not always identifiable from timing entries alone.",
            ],
        }

        top_resources = sorted(
            analyzed,
            key=lambda item: (
                item["duration_ms"] is None,
                -(item["duration_ms"] or 0),
            ),
        )[:self.top_resource_count]

        top_large_resources = sorted(
            analyzed,
            key=lambda item: (
                -(
                    item["transfer_size_bytes"]
                    or item["encoded_body_size_bytes"]
                    or 0
                )
            ),
        )[:self.top_resource_count]

        third_party_summary = {
            "total": len(third_party),
            "hosts": dict(
                Counter(
                    urlsplit(item["resource_url"]).hostname
                    for item in third_party
                    if item["resource_url"]
                )
            ),
            "slow": sum(
                item["is_slow"]
                for item in third_party
            ),
            "failed": sum(
                item["is_failed"]
                for item in third_party
            ),
        }

        summary["top_slowest_resources"] = top_resources

        summary["top_largest_resources"] = top_large_resources

        return analyzed, summary, third_party_summary

    # --------------------------------------------------------
    # EXPLICIT METRIC INPUTS
    # --------------------------------------------------------

    def _extract_explicit_metrics(
        self,
        page: Any,
        *,
        page_url: str,
    ) -> dict[str, list[PerformanceMetric]]:
        """
        Read explicit lab, field and browser metrics.

        Supported inputs:

        lab_metrics:
            {"lcp": 2400, "fcp": 1500}

        field_metrics:
            {"lcp": {"value": 2100, "percentile": "p75"}}

        performance_metrics:
            {
                "metrics": {...},
                "measurement_type": "lab"
            }

        Metrics are never assigned a measurement type
        based solely on their names.
        """

        grouped = defaultdict(
            list
        )

        containers = [
            (
                "lab_metrics",
                "lab",
                "supplied_lab_metrics",
            ),
            (
                "field_metrics",
                "field",
                "supplied_field_metrics",
            ),
            (
                "performance_metrics",
                "unknown",
                "supplied_performance_metrics",
            ),
            (
                "web_vitals",
                "unknown",
                "supplied_web_vitals",
            ),
            (
                "lighthouse_metrics",
                "lab",
                "supplied_lighthouse_metrics",
            ),
        ]

        for container_name, default_type, source in containers:

            raw = get_value(
                page,
                container_name,
            )

            if not isinstance(raw, Mapping):
                continue

            container_type = normalize_measurement_type(
                get_value(
                    raw,
                    "measurement_type",
                    "data_type",
                    "type",
                    default=default_type,
                )
            )

            metrics = get_value(
                raw,
                "metrics",
                "values",
                default=raw,
            )

            if not isinstance(metrics, Mapping):
                continue

            for raw_name, raw_value in metrics.items():

                name = normalize_metric_name(
                    str(raw_name)
                )

                if name is None:
                    continue

                # Ignore container metadata.
                if name in {
                    "dom_interactive",
                    "dom_content_loaded",
                    "load_event",
                }:
                    continue

                metadata = {}

                if isinstance(raw_value, Mapping):

                    metadata = dict(
                        raw_value
                    )

                    value = get_value(
                        metadata,
                        "value",
                        "numeric_value",
                        "metric_value",
                    )

                    measurement_type = normalize_measurement_type(
                        get_value(
                            metadata,
                            "measurement_type",
                            "data_type",
                            default=container_type,
                        )
                    )

                    confidence = normalize_text(
                        get_value(
                            metadata,
                            "confidence",
                            default="unknown",
                        )
                    ).casefold()

                    observed_at = get_value(
                        metadata,
                        "observed_at",
                        "timestamp",
                    )

                    limitations = get_value(
                        metadata,
                        "limitations",
                        default=[],
                    )

                    if isinstance(limitations, str):
                        limitations = [limitations]

                else:

                    value = raw_value

                    measurement_type = container_type

                    confidence = "unknown"

                    observed_at = None

                    limitations = []

                if (
                    name in CORE_WEB_VITALS
                    and measurement_type == "unknown"
                ):

                    limitations = list(
                        limitations
                    )

                    limitations.append(
                        "The supplied metric has no verified lab or field provenance."
                    )

                metric = self._make_metric(
                    name,
                    value,
                    measurement_type=measurement_type,
                    source=source,
                    confidence=confidence,
                    observed_at=(
                        str(observed_at)
                        if observed_at is not None
                        else None
                    ),
                    limitations=limitations,
                    raw_value=raw_value,
                )

                grouped[name].append(
                    metric
                )

        return dict(
            grouped
        )

    # --------------------------------------------------------
    # METRIC SELECTION
    # --------------------------------------------------------

    @staticmethod
    def _select_preferred_metric(
        candidates: Sequence[PerformanceMetric],
    ) -> PerformanceMetric | None:
        """
        Select a preferred value without mixing lab and field data.

        Priority:
        1. Valid field measurement.
        2. Valid lab measurement.
        3. Explicit browser/navigation observation.
        4. Unknown provenance.

        All observations remain in the full analysis output.
        """

        valid = [
            item
            for item in candidates
            if item.value is not None
        ]

        if not valid:
            return candidates[0] if candidates else None

        priority = {
            "field": 0,
            "lab": 1,
            "navigation": 2,
            "http": 3,
            "browser": 4,
            "resource": 5,
            "unknown": 6,
        }

        return min(
            valid,
            key=lambda item: priority.get(
                item.measurement_type,
                99,
            ),
        )

    # --------------------------------------------------------
    # PAGE ANALYSIS
    # --------------------------------------------------------

    def analyze_page(
        self,
        page: Any,
    ) -> PagePerformanceResult | None:
        """Analyze the supplied performance data for one page."""

        # ----------------------------------------------------
        # UNWRAP PAGEDATARESULT
        # ----------------------------------------------------

        diagnostic_start = len(self._diagnostics)

        wrapper = page

        page = get_value(
            wrapper,
            "page",
            default=wrapper,
        )

        # ----------------------------------------------------
        # PAGE URL
        # ----------------------------------------------------

        raw_url = get_value(
            page,
            "final_url",
            "normalized_url",
            "url",
            "requested_url",
        )

        page_url = normalize_url(
            raw_url
        )

        if not page_url:

            self._add_diagnostic(
                "invalid_page_url",
                "error",
                "Page performance record does not contain a valid URL.",
            )

            return None

        # ----------------------------------------------------
        # PAGE ID
        # ----------------------------------------------------

        page_id = get_value(
            page,
            "page_id",
            "id",
        )

        # ----------------------------------------------------
        # HTTP OBSERVATIONS
        # ----------------------------------------------------

        http_observations = get_value(
            page,
            "http_observations",
            default={},
        )

        if not isinstance(
            http_observations,
            Mapping,
        ):
            http_observations = {}

        http_ttfb = get_value(
            page,
            "ttfb_ms",
            default=get_value(
                http_observations,
                "ttfb_ms",
                "time_to_first_byte_ms",
            ),
        )

        http_total_time = get_value(
            page,
            "total_time_ms",
            default=get_value(
                http_observations,
                "total_time_ms",
                "total_ms",
            ),
        )

        http_download_time = get_value(
            http_observations,
            "download_ms",
        )

        navigation = self._get_navigation_data(
            page
        )

        navigation_summary, navigation_metrics = (
            self._analyze_navigation(
                navigation,
                page_url=page_url,
            )
        )

                # ----------------------------------------------------
        # HTTP FETCH TIMING CONTEXT
        # ----------------------------------------------------

        navigation_summary["http_fetch_timing"] = {
            "available": any(
                safe_float(value) is not None
                and safe_float(value) >= 0
                for value in (
                    http_ttfb,
                    http_download_time,
                    http_total_time,
                )
            ),
            "ttfb_ms": safe_float(
                http_ttfb
            ),
            "download_ms": safe_float(
                http_download_time
            ),
            "total_time_ms": safe_float(
                http_total_time
            ),
            "source": "http_fetch_response",
            "measurement_type": "http",
            "limitations": [
                "HTTP client timing is separate from browser Navigation Timing.",
                "HTTP fetch duration does not measure DOM rendering or user interaction.",
            ],
        }

        resources_raw = self._get_resource_data(
            page
        )

        resource_results, resource_summary, third_party_summary = (
            self._analyze_resources(
                resources_raw,
                page_url=page_url,
            )
        )

        explicit_metrics = self._extract_explicit_metrics(
            page,
            page_url=page_url,
        )

        all_metrics = defaultdict(
            list
        )

        for name, metric in navigation_metrics.items():

            all_metrics[name].append(
                metric
            )

        # ----------------------------------------------------
        # HTTP FETCH TTFB
        # ----------------------------------------------------

        parsed_http_ttfb = safe_float(
            http_ttfb
        )

        if (
            parsed_http_ttfb is not None
            and parsed_http_ttfb >= 0
        ):

            all_metrics["ttfb"].append(
                self._make_metric(
                    "ttfb",
                    parsed_http_ttfb,
                    measurement_type="http",
                    source="http_fetch_response",
                    confidence="medium",
                    limitations=[
                        "Measured by the HTTP crawler rather than browser Navigation Timing.",
                        "This value must not be presented as CrUX field data.",
                        "Its measurement conditions may differ from browser-based TTFB.",
                    ],
                )
            )

        for name, candidates in explicit_metrics.items():

            all_metrics[name].extend(
                candidates
            )

        # Supporting metrics may also be supplied in a direct
        # page-level performance data object.
        #
        # Never derive INP from TBT.
        # Never derive CLS from layout counts.
        # Never derive LCP from load event timing.

        metric_results = {}

        for name in sorted(
            SUPPORTED_METRICS
        ):

            candidates = all_metrics.get(
                name,
                [],
            )

            selected = self._select_preferred_metric(
                candidates
            )

            if selected is None:

                metric = self._make_metric(
                    name,
                    None,
                    measurement_type="unknown",
                    source="not_collected",
                    limitations=[
                        "No valid observation was supplied.",
                        "The analyzer did not collect this measurement.",
                        "This metric was not inferred from unrelated timing measurements.",
                        "Its absence does not establish poor performance.",
                    ],
                )

                metric.status = "not_collected"

            else:
                metric = selected

            metric_results[name] = metric.to_dict()

            if (
                name in CORE_WEB_VITALS
                and metric.value is None
            ):

                self._add_diagnostic(
                    "core_web_vital_unavailable",
                    "info",
                    (
                        f"{name.upper()} was not available as a valid measurement."
                    ),
                    page_url=page_url,
                    metric_name=name,
                )

        # ----------------------------------------------------
        # COVERAGE
        # ----------------------------------------------------

        available_metrics = [
            name
            for name, metric in metric_results.items()
            if metric["value"] is not None
        ]

        core_available = [
            name
            for name in CORE_WEB_VITALS
            if metric_results[name]["value"] is not None
        ]

        core_measurement_types = {
            metric_results[name]["measurement_type"]
            for name in core_available
        }

        core_provenance_consistent = (
            len(core_available) == len(CORE_WEB_VITALS)
            and len(core_measurement_types) == 1
            and next(
                iter(core_measurement_types),
                None,
            ) in {
                "lab",
                "field",
            }
        )

        coverage = {
            "available_metric_count": len(
                available_metrics
            ),
            "supported_metric_count": len(
                SUPPORTED_METRICS
            ),
            "available_metrics": available_metrics,
            "unavailable_metrics": [
                name
                for name in SUPPORTED_METRICS
                if name not in available_metrics
            ],
            "core_web_vitals_available": core_available,
            "core_web_vitals_complete": (
                core_provenance_consistent
            ),
            "core_web_vitals_provenance_consistent": (
                core_provenance_consistent
            ),
            "core_web_vitals_measurement_types": sorted(
                core_measurement_types
            ),
            "navigation_timing_available": navigation_summary[
                "available"
            ],
            "resource_timing_available": bool(
                resource_results
            ),
        }

        # ----------------------------------------------------
        # COMPOSITE SCORE
        # ----------------------------------------------------

        score, score_rating = self._calculate_score(
            metric_results
        )

        # ----------------------------------------------------
        # MEASUREMENT CONTEXT
        # ----------------------------------------------------

        context = get_value(
            page,
            "measurement_context",
            "performance_context",
            "browser_context",
            default={},
        )

        if not isinstance(context, Mapping):
            context = {}

        context_result = {
            "browser": get_value(
                context,
                "browser",
                "browser_name",
            ),
            "browser_version": get_value(
                context,
                "browser_version",
            ),
            "device": get_value(
                context,
                "device",
                "device_profile",
            ),
            "viewport_width": safe_int(
                get_value(
                    context,
                    "viewport_width",
                    "width",
                    default=0,
                )
            ) or None,
            "viewport_height": safe_int(
                get_value(
                    context,
                    "viewport_height",
                    "height",
                    default=0,
                )
            ) or None,
            "network_profile": get_value(
                context,
                "network_profile",
                "network",
            ),
            "cpu_throttling": get_value(
                context,
                "cpu_throttling",
            ),
            "run_number": get_value(
                context,
                "run_number",
            ),
            "measurement_timestamp": get_value(
                context,
                "measurement_timestamp",
                "timestamp",
            ),
            "measurement_method": get_value(
                context,
                "measurement_method",
                "method",
            ),
            "notes": get_value(
                context,
                "notes",
                default=[],
            ),
        }

        return PagePerformanceResult(
            page_id=(
                str(page_id)
                if page_id is not None
                else None
            ),
            url=page_url,
            metrics=metric_results,
            navigation_timing=navigation_summary,
            resource_summary=resource_summary,
            resources=(
                resource_results
                if self.include_resource_details
                else []
            ),
            third_party_summary=third_party_summary,
            performance_score=score,
            performance_rating=score_rating,
            measurement_coverage=coverage,
            diagnostics=[
                item.to_dict()
                for item in self._diagnostics[diagnostic_start:]
            ],
            measurement_context=context_result,
        )

    # --------------------------------------------------------
    # COMPOSITE SCORE
    # --------------------------------------------------------

    def _calculate_score(
        self,
        metrics: Mapping[str, Mapping[str, Any]],
    ) -> tuple[float | None, str]:
        """
        Calculate an explicitly internal, indicative score.

        This is not a Lighthouse score or Google ranking signal.

        Only valid LCP, INP and CLS observations are used.
        Field and lab observations are not mixed.

        A score is unavailable unless all three metrics have
        the same measurement type.
        """

        if not self.calculate_composite_score:
            return None, "disabled"

        names = [
            "lcp",
            "inp",
            "cls",
        ]

        selected = [
            metrics.get(name, {})
            for name in names
        ]

        if any(
            item.get("value") is None
            for item in selected
        ):
            return None, "insufficient_data"

        types = {
            item.get("measurement_type")
            for item in selected
        }

        if len(types) != 1:
            return None, "mixed_measurement_types"

        measurement_type = next(
            iter(types)
        )

        if measurement_type not in {
            "lab",
            "field",
        }:
            return None, "unverified_measurement_type"

        ratings = [
            item.get("rating")
            for item in selected
        ]

        # The score is a simple transparent diagnostic,
        # not Google's official performance scoring model.

        points = {
            "good": 100,
            "needs_improvement": 50,
            "poor": 0,
        }

        if any(
            rating not in points
            for rating in ratings
        ):
            return None, "unrated_metrics"

        score = round(
            sum(
                points[rating]
                for rating in ratings
            ) / len(ratings),
            2,
        )

        if score >= 90:
            rating = "good"

        elif score >= 50:
            rating = "needs_improvement"

        else:
            rating = "poor"

        return score, rating

    # --------------------------------------------------------
    # COMPLETE CRAWL ANALYSIS
    # --------------------------------------------------------

    def analyze(
        self,
        pages: Iterable[Any],
    ) -> PerformanceAnalysisResult:
        """Analyze performance observations for multiple pages."""

        self._diagnostics = []

        page_records = []

        page_limit_exceeded = False

        for page in pages:

            if len(page_records) >= self.max_pages:

                page_limit_exceeded = True
                break

            page_records.append(page)

        if page_limit_exceeded:

            self._add_diagnostic(
                "page_limit_exceeded",
                "warning",
                "Page records exceeded the configured maximum.",
                evidence={
                    "observed_at_least": self.max_pages + 1,
                    "maximum": self.max_pages,
                },
            )

        page_results = []

        for page in page_records:

            try:

                result = self.analyze_page(
                    page
                )

                if result is not None:

                    page_results.append(
                        result.to_dict()
                    )

            except Exception as exc:

                raw_url = get_value(
                    page,
                    "url",
                    "final_url",
                )

                page_url = normalize_url(
                    raw_url
                )

                self._add_diagnostic(
                    "page_performance_analysis_failed",
                    "error",
                    "Performance analysis failed for this page; other pages will continue.",
                    page_url=page_url,
                    evidence={
                        "error": str(exc),
                    },
                )

                LOGGER.exception(
                    "Performance analysis failed for %s",
                    page_url,
                )

        # ----------------------------------------------------
        # AGGREGATE COUNTS
        # ----------------------------------------------------

        pages_with_navigation = sum(
            bool(
                item["navigation_timing"]["available"]
            )
            for item in page_results
        )

        pages_with_resources = sum(
            bool(
                item["resource_summary"]["available"]
            )
            for item in page_results
        )

        pages_with_vitals = sum(
            bool(
                item.get(
                    "measurement_coverage",
                    {},
                ).get(
                    "core_web_vitals_complete",
                    False,
                )
            )
            for item in page_results
        )

        all_resources = [
            resource
            for page in page_results
            for resource in page["resources"]
        ]

        failed_resources = sum(
            resource["is_failed"]
            for resource in all_resources
        )

        slow_resources = sum(
            resource["is_slow"]
            for resource in all_resources
        )

        large_resources = sum(
            resource["is_large"]
            for resource in all_resources
        )

        # ----------------------------------------------------
        # METRIC AGGREGATION
        # ----------------------------------------------------

        aggregate_metrics = {}

        for metric_name in SUPPORTED_METRICS:

            observations = []

            for page in page_results:

                metric = page["metrics"].get(
                    metric_name,
                    {},
                )

                if metric.get("value") is not None:

                    observations.append(
                        metric
                    )

            # ------------------------------------------------
            # GROUP BY MEASUREMENT TYPE
            # ------------------------------------------------

            grouped = defaultdict(list)

            for observation in observations:

                measurement_type = observation.get(
                    "measurement_type",
                    "unknown",
                )

                grouped[measurement_type].append(
                    observation["value"]
                )

            # ------------------------------------------------
            # SEPARATE STATISTICS
            # ------------------------------------------------

            by_measurement_type = {}

            for measurement_type, values in grouped.items():

                by_measurement_type[measurement_type] = {
                    "count": len(values),
                    "average": round(
                        sum(values) / len(values),
                        DEFAULT_ROUND_DIGITS,
                    ),
                    "minimum": min(values),
                    "maximum": max(values),
                    "unit": METRIC_UNITS.get(
                        metric_name,
                        "unknown",
                    ),
                }

            # ------------------------------------------------
            # OVERALL STATISTICS
            # ------------------------------------------------

            measurement_types = set(
                grouped.keys()
            )

            comparable = (
                len(measurement_types) <= 1
            )

            values = [
                observation["value"]
                for observation in observations
            ]

            aggregate_metrics[metric_name] = {
                "available_count": len(values),
                "unavailable_count": (
                    len(page_results) - len(values)
                ),
                "measurement_types": dict(
                    Counter(
                        observation.get(
                            "measurement_type",
                            "unknown",
                        )
                        for observation in observations
                    )
                ),
                "measurement_types_comparable": comparable,
                "average": (
                    round(
                        sum(values) / len(values),
                        DEFAULT_ROUND_DIGITS,
                    )
                    if values and comparable
                    else None
                ),
                "minimum": (
                    min(values)
                    if values and comparable
                    else None
                ),
                "maximum": (
                    max(values)
                    if values and comparable
                    else None
                ),
                "by_measurement_type": by_measurement_type,
                "unit": METRIC_UNITS.get(
                    metric_name,
                    "unknown",
                ),
                "limitations": [
                    (
                        "Statistics are separated by measurement type."
                    ),
                    (
                        "Overall statistics are unavailable when multiple "
                        "measurement types are present."
                    ),
                    (
                        "Averages are descriptive summaries, not "
                        "population-level field percentiles."
                    ),
                ],
            }

        resource_types = Counter()

        resource_hosts = Counter()

        total_transfer = 0

        transfer_known_count = 0

        for resource in all_resources:

            resource_types[
                resource["initiator_type"] or "unknown"
            ] += 1

            host = urlsplit(
                resource["resource_url"]
            ).hostname

            if host:
                resource_hosts[host] += 1

            transfer = resource[
                "transfer_size_bytes"
            ]

            if transfer is not None:

                total_transfer += transfer

                transfer_known_count += 1

        aggregate_summary = {
            "total_pages": len(page_records),
            "analyzed_pages": len(page_results),
            "pages_with_navigation_timing": pages_with_navigation,
            "pages_with_resource_timing": pages_with_resources,
            "pages_with_complete_core_web_vitals": pages_with_vitals,
            "total_resources": len(all_resources),
            "failed_resources": failed_resources,
            "slow_resources": slow_resources,
            "large_resources": large_resources,
            "total_transfer_size_bytes": (
                total_transfer
                if transfer_known_count
                else None
            ),
            "resources_with_known_transfer_size": transfer_known_count,
            "resource_types": dict(resource_types),
            "resource_hosts": dict(resource_hosts),
            "metrics": aggregate_metrics,
            "performance_score_available_pages": sum(
                item["performance_score"] is not None
                for item in page_results
            ),
            "limitations": [
                "Not every page necessarily has browser timing data.",
                "Resource Timing visibility depends on browser security and collection conditions.",
                "Lab, browser and field measurements must be evaluated separately.",
                "Aggregate averages do not replace percentile-based field reporting.",
                "This analyzer does not independently perform Lighthouse or CrUX collection.",
            ],
        }

        return PerformanceAnalysisResult(
            total_pages=len(page_records),
            analyzed_pages=len(page_results),
            pages_with_navigation_timing=pages_with_navigation,
            pages_with_resource_timing=pages_with_resources,
            pages_with_core_web_vitals=pages_with_vitals,
            total_resources=len(all_resources),
            failed_resources=failed_resources,
            slow_resources=slow_resources,
            large_resources=large_resources,
            page_results=page_results,
            aggregate_summary=aggregate_summary,
            diagnostics=[
                item.to_dict()
                for item in self._diagnostics
            ],
            configuration=self.configuration(),
            generated_at=current_timestamp(),
        )


# ============================================================
# SUMMARY HELPERS
# ============================================================

def summarize_performance(
    result: PerformanceAnalysisResult | Mapping[str, Any],
) -> dict[str, Any]:
    """Produce a compact performance summary for reporting."""

    if isinstance(
        result,
        PerformanceAnalysisResult,
    ):

        data = result.to_dict()

    elif isinstance(
        result,
        Mapping,
    ):

        data = dict(result)

    else:

        raise TypeError(
            "Expected PerformanceAnalysisResult or mapping."
        )

    pages = data.get(
        "page_results",
        [],
    )

    summary = data.get(
        "aggregate_summary",
        {},
    )

    metric_summary = summary.get(
        "metrics",
        {},
    )

    return {
        "total_pages": data.get(
            "total_pages",
            len(pages),
        ),
        "analyzed_pages": data.get(
            "analyzed_pages",
            len(pages),
        ),
        "pages_with_navigation_timing": data.get(
            "pages_with_navigation_timing",
            0,
        ),
        "pages_with_resource_timing": data.get(
            "pages_with_resource_timing",
            0,
        ),
        "pages_with_core_web_vitals": data.get(
            "pages_with_core_web_vitals",
            0,
        ),
        "total_resources": data.get(
            "total_resources",
            0,
        ),
        "failed_resources": data.get(
            "failed_resources",
            0,
        ),
        "slow_resources": data.get(
            "slow_resources",
            0,
        ),
        "large_resources": data.get(
            "large_resources",
            0,
        ),
        "metric_summary": metric_summary,
        "limitations": summary.get(
            "limitations",
            [],
        ),
        "diagnostic_count": len(
            data.get(
                "diagnostics",
                [],
            )
        ),
    }


def get_page_performance(
    result: PerformanceAnalysisResult | Mapping[str, Any],
    url: str,
) -> dict[str, Any] | None:
    """Find a page's performance record by normalized URL."""

    if isinstance(
        result,
        PerformanceAnalysisResult,
    ):

        data = result.to_dict()

    elif isinstance(
        result,
        Mapping,
    ):

        data = result

    else:

        return None

    target = normalize_url(
        url
    )

    if not target:
        return None

    for page in data.get(
        "page_results",
        [],
    ):

        if normalize_url(
            page.get("url")
        ) == target:

            return page

    return None


# ============================================================
# CONVENIENCE API
# ============================================================

def analyze_performance(
    pages: Iterable[Any],
    *,
    thresholds: Mapping[str, Mapping[str, Any]] | None = None,
) -> dict[str, Any]:
    """
    Analyze supplied performance records.

    Returns a JSON-compatible dictionary.
    """

    analyzer = PerformanceAnalyzer(
        thresholds=thresholds,
    )

    return analyzer.analyze(
        pages
    ).to_dict()


def analyze_page_performance(
    page: Any,
    *,
    thresholds: Mapping[str, Mapping[str, Any]] | None = None,
) -> dict[str, Any] | None:
    """Convenience function for analyzing one page."""

    analyzer = PerformanceAnalyzer(
        thresholds=thresholds,
    )

    result = analyzer.analyze_page(
        page
    )

    return (
        result.to_dict()
        if result is not None
        else None
    )


# ============================================================
# PUBLIC EXPORTS
# ============================================================

__all__ = [
    "PERFORMANCE_SCHEMA_VERSION",
    "SUPPORTED_METRICS",
    "CORE_WEB_VITALS",
    "METRIC_UNITS",
    "DEFAULT_THRESHOLDS",
    "PerformanceDiagnostic",
    "PerformanceMetric",
    "ResourcePerformance",
    "PagePerformanceResult",
    "PerformanceAnalysisResult",
    "PerformanceAnalyzer",
    "normalize_metric_name",
    "normalize_measurement_type",
    "normalize_url",
    "summarize_performance",
    "get_page_performance",
    "analyze_performance",
    "analyze_page_performance",
]
