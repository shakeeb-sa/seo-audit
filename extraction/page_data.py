
"""
SEO Auditor - Canonical Page Data Coordinator.

File: extraction/page_data.py
Module: F038

Coordinates F026-F037 and assembles canonical page records.

Responsibilities:
- Coordinate individual extraction modules.
- Build one canonical record per crawled page.
- Preserve requested, normalized and final URLs.
- Capture HTTP response observations.
- Keep source and rendered extraction separate.
- Preserve all extraction datasets.
- Generate stable page IDs.
- Record extractor statuses and diagnostics.
- Continue after individual extraction failures.
- Support optional DataManager integration.
- Produce serialization-friendly records.

This module never:
- Crawls or fetches URLs.
- Submits forms.
- Executes website JavaScript.
- Performs SEO scoring.
- Generates Excel reports.

Dependencies:
- Python standard library.
- Individual extraction modules.
"""

from __future__ import annotations

import hashlib
import importlib
import inspect
import logging

from collections import Counter
from dataclasses import asdict, dataclass, field, is_dataclass
from datetime import datetime, timezone
from typing import Any, Callable, Mapping, Sequence
from urllib.parse import parse_qsl, urlsplit

from domain.extraction import (
    ExtractionDatasetRecord as CanonicalExtractionDatasetRecord,
    ExtractionRunState,
    ExtractionSource,
    ExtractorExecutionRecord as CanonicalExtractorExecutionRecord,
    ExtractorExecutionStatus,
    PageExtractionRecord,
)


LOGGER = logging.getLogger(__name__)


# ============================================================
# CONSTANTS
# ============================================================

DEFAULT_EXTRACTOR_MODULES = {
    "technical": "extraction.technical",
    "metadata": "extraction.metadata",
    "headings": "extraction.headings",
    "content": "extraction.content",
    "links": "extraction.links",
    "images": "extraction.images",
    "resources": "extraction.resources",
    "schema": "extraction.schema",
    "hreflang": "extraction.hreflang",
    "pagination": "extraction.pagination",
    "forms": "extraction.forms",
    "custom": "extraction.custom",
}

DEFAULT_EXTRACTOR_CLASSES = {
    "technical": "TechnicalExtractor",
    "metadata": "MetadataExtractor",
    "headings": "HeadingExtractor",
    "content": "ContentExtractor",
    "links": "LinkExtractor",
    "images": "ImageExtractor",
    "resources": "ResourceExtractor",
    "schema": "SchemaExtractor",
    "hreflang": "HreflangExtractor",
    "pagination": "PaginationExtractor",
    "forms": "FormExtractor",
    "custom": "CustomExtractor",
}

DEFAULT_EXTRACTOR_FUNCTIONS = {
    "technical": (
        "extract_page_technical",
        "extract_technical",
        "extract_technical_data",
    ),
    "metadata": (
        "extract_page_metadata",
        "extract_metadata",
        "extract_metadata_data",
    ),
    "headings": (
        "extract_page_headings",
        "extract_headings",
    ),
    "content": (
        "extract_page_content",
        "extract_content",
    ),
    "links": (
        "extract_page_links",
        "extract_links",
    ),
    "images": (
        "extract_page_images",
        "extract_images",
    ),
    "resources": (
        "extract_page_resources",
        "extract_resources",
    ),
    "schema": (
        "extract_page_schema",
        "extract_schema",
        "extract_structured_data",
    ),
    "hreflang": (
        "extract_page_hreflang",
        "extract_hreflang",
    ),
    "pagination": (
        "extract_page_pagination",
        "extract_pagination",
    ),
    "forms": (
        "extract_page_forms",
        "extract_forms",
    ),
    "custom": (
        "extract_custom_fields",
        "extract_page_custom",
    ),
}

EXTRACTION_ORDER = (
    "technical",
    "metadata",
    "headings",
    "content",
    "links",
    "images",
    "resources",
    "schema",
    "hreflang",
    "pagination",
    "forms",
    "custom",
)

SUPPORTED_HTML_SOURCES = {
    "source",
    "rendered",
}

MAX_DIAGNOSTICS = 200000
MAX_REDIRECT_CHAIN = 1000
MAX_EXTRACTOR_NAME_LENGTH = 200


# ============================================================
# GENERAL HELPERS
# ============================================================

def utc_now() -> str:
    """Return a timezone-aware UTC timestamp."""

    return datetime.now(
        timezone.utc
    ).isoformat()


def sha256_text(value: str) -> str:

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
    """Create deterministic identifiers."""

    identity = "|".join(
        str(part)
        for part in parts
    )

    return (
        f"{prefix}_"
        + sha256_text(identity)[:24]
    )


def get_value(
    obj: Any,
    *names: str,
    default: Any = None,
) -> Any:
    """Read values from mappings or objects."""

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


def extract_html(
    value: Any,
) -> str | None:
    """
    Extract non-empty HTML from common response representations.

    Empty and whitespace-only documents are treated as unavailable
    so extraction modules do not receive empty HTML input.
    """

    if value is None:
        return None

    def normalize_candidate(
        candidate: Any,
    ) -> str | None:

        if isinstance(candidate, bytes):

            candidate = candidate.decode(
                "utf-8",
                errors="replace",
            )

        if isinstance(candidate, str):

            if not candidate.strip():
                return None

            return candidate

        return None

    # Direct string or byte input.
    direct_value = normalize_candidate(
        value
    )

    if direct_value is not None:
        return direct_value

    # Mapping-based response representations.
    if isinstance(value, Mapping):

        for key in (
            "rendered_html",
            "html",
            "body",
            "content",
            "text",
        ):

            candidate = normalize_candidate(
                value.get(key)
            )

            if candidate is not None:
                return candidate

        return None

    # Object-based response representations.
    for name in (
        "rendered_html",
        "html",
        "body",
        "content",
        "text",
    ):

        try:

            candidate = getattr(
                value,
                name,
                None,
            )

        except (
            AttributeError,
            TypeError,
        ):

            continue

        normalized = normalize_candidate(
            candidate
        )

        if normalized is not None:
            return normalized

    return None


def json_safe(
    value: Any,
) -> Any:
    """Convert Python structures into JSON-compatible values."""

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

    if is_dataclass(value):

        return json_safe(
            asdict(value)
        )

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

    if hasattr(value, "to_dict"):

        try:

            return json_safe(
                value.to_dict()
            )

        except Exception:
            pass

    if hasattr(value, "model_dump"):

        try:

            return json_safe(
                value.model_dump()
            )

        except Exception:
            pass

    return str(value)


def get_callable_signature(
    callable_object: Callable[..., Any],
) -> inspect.Signature | None:

    try:

        return inspect.signature(
            callable_object
        )

    except (
        TypeError,
        ValueError,
    ):

        return None


def call_with_supported_arguments(
    callable_object: Callable[..., Any],
    arguments: Mapping[str, Any],
) -> Any:
    """
    Invoke an extractor using supported named arguments.

    Different extraction modules can have different signatures.
    """

    signature = get_callable_signature(
        callable_object
    )

    if signature is None:

        return callable_object(
            **dict(arguments)
        )

    parameters = signature.parameters

    accepts_kwargs = any(
        parameter.kind
        == inspect.Parameter.VAR_KEYWORD
        for parameter in parameters.values()
    )

    if accepts_kwargs:

        selected = dict(arguments)

    else:

        selected = {
            key: value
            for key, value in arguments.items()
            if key in parameters
        }

    return callable_object(
        **selected
    )


# ============================================================
# HTTP HEADER NORMALIZATION
# ============================================================

def normalize_header_mapping(
    headers: Any,
) -> dict[str, Any]:
    """Normalize header names while preserving observed values."""

    if headers is None:
        return {}

    result = {}

    if isinstance(headers, Mapping):

        iterator = headers.items()

    else:

        multi_items = getattr(
            headers,
            "multi_items",
            None,
        )

        if callable(multi_items):

            try:
                iterator = multi_items()

            except Exception:
                iterator = []

        else:
            iterator = []

    for key, value in iterator:

        normalized_key = str(
            key
        ).strip().lower()

        if normalized_key in result:

            existing = result[
                normalized_key
            ]

            if not isinstance(existing, list):

                existing = [
                    existing
                ]

            if isinstance(value, (list, tuple)):

                existing.extend(value)

            else:

                existing.append(value)

            result[
                normalized_key
            ] = existing

        else:

            result[
                normalized_key
            ] = value

    return result


def extract_body_bytes(
    response: Any,
) -> int | None:
    """Measure bytes only when the response body is available."""

    if response is None:
        return None

    body = get_value(
        response,
        "body",
        "content",
        "response_body",
    )

    if isinstance(body, (bytes, bytearray)):
        return len(body)

    if isinstance(body, str):

        return len(
            body.encode(
                "utf-8",
                errors="replace",
            )
        )

    return None


# ============================================================
# URL OBSERVATIONS
# ============================================================

def build_url_observations(
    requested_url: str,
    normalized_url: str,
    final_url: str | None,
) -> dict[str, Any]:
    """Build descriptive URL fields without SEO classification."""

    parts = urlsplit(
        requested_url
    )

    normalized_parts = urlsplit(
        normalized_url
    )

    query_pairs = parse_qsl(
        parts.query,
        keep_blank_values=True,
    )

    try:
        port = parts.port

    except ValueError:
        port = None

    path = parts.path or "/"

    segments = [
        segment
        for segment in path.split("/")
        if segment
    ]

    host = (
        parts.hostname.lower()
        if parts.hostname
        else None
    )

    return {
        "scheme": parts.scheme.lower(),
        "host": host,
        "hostname": host,
        "subdomain": None,
        "registrable_domain": None,
        "port": port,
        "path": path,
        "path_segments": segments,
        "path_depth": len(segments),
        "path_length": len(path),
        "query_string": parts.query,
        "query_parameter_names": [
            key
            for key, _ in query_pairs
        ],
        "query_parameter_count": len(query_pairs),
        "fragment": parts.fragment,
        "has_fragment": bool(parts.fragment),
        "has_trailing_slash": path.endswith("/"),
        "has_uppercase_path": path != path.lower(),
        "has_repeated_slash": "//" in path,
        "has_non_ascii_url": any(
            ord(character) > 127
            for character in requested_url
        ),
        "normalized_scheme": normalized_parts.scheme.lower(),
        "normalized_host": (
            normalized_parts.hostname.lower()
            if normalized_parts.hostname
            else None
        ),
        "normalized_path": normalized_parts.path or "/",
        "requested_url": requested_url,
        "normalized_url": normalized_url,
        "final_url": final_url,
    }


# ============================================================
# DATA MODELS
# ============================================================

@dataclass(slots=True)
class PageDiagnostic:
    """One page-level extraction or coordination diagnostic."""

    diagnostic_id: str
    page_id: str
    page_url: str
    stage: str
    category: str
    severity: str
    message: str
    extractor: str | None
    source: str | None
    extraction_timestamp: str
    details: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(slots=True)
class ExtractorStatus:
    """Execution status for one extractor and source."""

    extractor: str
    source: str
    status: str
    record_count: int
    diagnostic_count: int
    started_at: str
    completed_at: str
    duration_ms: float | None
    error: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(slots=True)
class CanonicalPageRecord:
    """
    One canonical page record.

    Repeated observations remain in their respective datasets.
    This record holds page-level facts and relationships.
    """

    page_id: str
    requested_url: str
    normalized_url: str
    final_url: str | None

    status_code: int | None
    status_reason: str | None

    content_type: str | None
    content_encoding: str | None
    response_bytes: int | None
    content_length_header: str | None

    ttfb_ms: float | None
    total_time_ms: float | None

    redirect_count: int
    redirect_chain: list[Any]

    crawl_timestamp_utc: str
    fetch_method: str | None

    rendered: bool
    source_html_available: bool
    rendered_dom_available: bool

    extraction_status: str
    error_category: str | None
    error_message: str | None

    url_observations: dict[str, Any]
    http_observations: dict[str, Any]

    extraction_results: dict[str, Any]
    extraction_statuses: list[dict[str, Any]]
    diagnostics: list[dict[str, Any]]

    metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(slots=True)
class PageDataResult:
    """Complete coordinator result for one crawled page."""

    page: CanonicalPageRecord

    extraction_results: dict[str, Any]

    diagnostics: list[PageDiagnostic]

    extractor_statuses: list[ExtractorStatus]

    summary: dict[str, Any]

    # New canonical typed extraction record.
    # Original fields above remain available for compatibility.

    canonical_extraction: PageExtractionRecord | None = None

    def to_dict(self) -> dict[str, Any]:

        return {
            "page": self.page.to_dict(),
            "extraction_results": json_safe(
                self.extraction_results
            ),
            "diagnostics": [
                item.to_dict()
                for item in self.diagnostics
            ],
            "extractor_statuses": [
                item.to_dict()
                for item in self.extractor_statuses
            ],
            "summary": json_safe(
                self.summary
            ),
            "canonical_extraction": (
                self.canonical_extraction.model_dump(
                    mode="json"
                )
                if self.canonical_extraction is not None
                else None
            ),
        }


# ============================================================
# DIAGNOSTICS
# ============================================================

def make_diagnostic(
    *,
    page_id: str,
    page_url: str,
    category: str,
    severity: str,
    message: str,
    stage: str = "extraction",
    extractor: str | None = None,
    source: str | None = None,
    index: int = 1,
    details: dict[str, Any] | None = None,
) -> PageDiagnostic:

    return PageDiagnostic(
        diagnostic_id=stable_id(
            "page_diagnostic",
            page_id,
            stage,
            category,
            extractor,
            source,
            index,
            message,
        ),
        page_id=page_id,
        page_url=page_url,
        stage=stage,
        category=category,
        severity=severity,
        message=message,
        extractor=extractor,
        source=source,
        extraction_timestamp=utc_now(),
        details=details or {},
    )


# ============================================================
# EXTRACTOR ADAPTER
# ============================================================

class ExtractorAdapter:
    """
    Adapt extraction modules, classes and functions.

    Supported interfaces:
    - Object exposing extract().
    - Callable accepting named arguments.
    - Module with a recognized extractor class.
    - Module with a recognized extraction function.
    """

    def __init__(
        self,
        name: str,
        extractor: Any,
        *,
        source: str = "source",
        rules: Sequence[Any] | None = None,
        optional: bool = False,
    ) -> None:

        if (
            not isinstance(name, str)
            or not name.strip()
            or len(name) > MAX_EXTRACTOR_NAME_LENGTH
        ):

            raise ValueError(
                "Extractor name must be a valid non-empty string."
            )

        if source not in SUPPORTED_HTML_SOURCES:

            raise ValueError(
                "Extractor source must be source or rendered."
            )

        self.name = name.strip()
        self.extractor = extractor
        self.source = source
        self.rules = rules
        self.optional = optional

    @classmethod
    def from_module(
        cls,
        name: str,
        module_path: str,
        *,
        source: str = "source",
        rules: Sequence[Any] | None = None,
    ) -> "ExtractorAdapter":

        module = importlib.import_module(
            module_path
        )

        class_name = DEFAULT_EXTRACTOR_CLASSES.get(
            name
        )

        if class_name:

            extractor_class = getattr(
                module,
                class_name,
                None,
            )

            if inspect.isclass(extractor_class):

                return cls(
                    name,
                    extractor_class(),
                    source=source,
                    rules=rules,
                )

        for function_name in DEFAULT_EXTRACTOR_FUNCTIONS.get(
            name,
            (),
        ):

            function = getattr(
                module,
                function_name,
                None,
            )

            if callable(function):

                return cls(
                    name,
                    function,
                    source=source,
                    rules=rules,
                )

        raise AttributeError(
            f"No recognized extractor class or function "
            f"was found in {module_path}."
        )

    def execute(
        self,
        *,
        page_url: str,
        page_id: str,
        html: str,
        response: Any = None,
        headers: Any = None,
        final_url: str | None = None,
        browser_requests: Sequence[Any] | None = None,
        custom_rules: Sequence[Any] | None = None,
    ) -> Any:

        target = self.extractor

        if inspect.isclass(target):
            target = target()

        method = getattr(
            target,
            "extract",
            None,
        )

        if callable(method):

            callable_object = method

        elif callable(target):

            callable_object = target

        else:

            raise TypeError(
                f"Extractor {self.name} is not callable "
                "and does not expose extract()."
            )

        arguments = {
            "page_url": page_url,
            "page_id": page_id,
            "html": html,
            "response": response,
            "headers": headers,
            "final_url": final_url,
            "source": self.source,
            "browser_requests": browser_requests,
            "observed_requests": browser_requests,
            "rules": (
                self.rules
                if self.rules is not None
                else custom_rules
            ),
            "custom_rules": custom_rules,
        }

        return call_with_supported_arguments(
            callable_object,
            arguments,
        )


# ============================================================
# EXTRACTOR RESULT NORMALIZATION
# ============================================================

def normalize_extractor_result(
    result: Any,
) -> dict[str, Any]:

    if result is None:

        return {
            "result": None,
            "status": "empty",
            "record_count": 0,
            "diagnostics": [],
        }

    normalized = json_safe(
        result
    )

    if isinstance(normalized, Mapping):

        output = dict(normalized)

    else:

        output = {
            "result": normalized,
        }

    diagnostics = output.get(
        "diagnostics",
        [],
    )

    if not isinstance(diagnostics, list):
        diagnostics = [diagnostics]

    output["diagnostics"] = diagnostics

    record_count = 0

    for key in (
        "records",
        "declarations",
        "relationships",
        "headings",
        "links",
        "images",
        "options",
        "controls",
        "forms",
        "labels",
        "resources",
        "items",
        "data",
    ):

        value = output.get(key)

        if isinstance(value, list):
            record_count += len(value)

    output.setdefault(
        "record_count",
        record_count,
    )

    status = output.get(
        "extraction_status",
        output.get(
            "status",
            "complete",
        ),
    )

    output["status"] = str(status)

    return output


def extract_result_diagnostics(
    result: Mapping[str, Any],
) -> list[dict[str, Any]]:

    values = result.get(
        "diagnostics",
        [],
    )

    if not isinstance(values, list):
        return []

    normalized = []

    for value in values:

        item = json_safe(value)

        if isinstance(item, Mapping):

            normalized.append(
                dict(item)
            )

        else:

            normalized.append({
                "message": str(item),
            })

    return normalized


# ============================================================
# CANONICAL EXTRACTION CONVERSION
# ============================================================

def canonical_run_state(value: Any) -> ExtractionRunState:
    """Convert legacy extraction outcomes to canonical run states."""

    status = str(value or "").strip().lower()

    mapping = {
        "complete": ExtractionRunState.COMPLETE,
        "success": ExtractionRunState.COMPLETE,
        "complete_with_diagnostics": (
            ExtractionRunState.COMPLETE_WITH_DIAGNOSTICS
        ),
        "partial": ExtractionRunState.PARTIAL,
        "error": ExtractionRunState.FAILED,
        "failed": ExtractionRunState.FAILED,
        "empty": ExtractionRunState.NOT_AVAILABLE,
        "skipped": ExtractionRunState.NOT_CHECKED,
        "not_available": ExtractionRunState.NOT_AVAILABLE,
        "not_checked": ExtractionRunState.NOT_CHECKED,
    }

    return mapping.get(
        status,
        ExtractionRunState.NOT_CHECKED,
    )


def canonical_extractor_status(
    value: Any,
) -> ExtractorExecutionStatus:
    """Convert legacy extractor statuses to canonical statuses."""

    status = str(value or "").strip().lower()

    mapping = {
        "complete": ExtractorExecutionStatus.COMPLETE,
        "success": ExtractorExecutionStatus.COMPLETE,
        "complete_with_diagnostics": (
            ExtractorExecutionStatus.COMPLETE_WITH_DIAGNOSTICS
        ),
        "partial": ExtractorExecutionStatus.PARTIAL,
        "error": ExtractorExecutionStatus.ERROR,
        "failed": ExtractorExecutionStatus.ERROR,
        "skipped": ExtractorExecutionStatus.SKIPPED,
        "empty": ExtractorExecutionStatus.NOT_AVAILABLE,
        "not_available": ExtractorExecutionStatus.NOT_AVAILABLE,
        "not_checked": ExtractorExecutionStatus.NOT_CHECKED,
    }

    return mapping.get(
        status,
        ExtractorExecutionStatus.NOT_CHECKED,
    )


def canonical_extraction_source(
    value: Any,
) -> ExtractionSource:
    """Convert legacy HTML source names to canonical source types."""

    source = str(value or "").strip().lower()

    mapping = {
        "source": ExtractionSource.SOURCE_HTML,
        "source_html": ExtractionSource.SOURCE_HTML,
        "rendered": ExtractionSource.RENDERED_HTML,
        "rendered_html": ExtractionSource.RENDERED_HTML,
        "http": ExtractionSource.HTTP_RESPONSE,
        "browser": ExtractionSource.BROWSER,
        "custom": ExtractionSource.CUSTOM,
    }

    return mapping.get(
        source,
        ExtractionSource.UNKNOWN,
    )


def build_canonical_extraction_record(
    *,
    page_id: str,
    page_url: str,
    extraction_results: Mapping[str, Any],
    extractor_statuses: Sequence[ExtractorStatus],
    extraction_status: str,
    source_html_available: bool,
    rendered_html_available: bool,
    http_results: Mapping[str, Any] | None = None,
    http_response_available: bool = False,
    diagnostics: Sequence[Any] | None = None,
    summary: Mapping[str, Any] | None = None,
    metadata: Mapping[str, Any] | None = None,
) -> PageExtractionRecord:
    """
    Build a canonical Pydantic extraction record.

    Original extractor payloads and legacy coordinator results
    are preserved. Unknown field-level states are not invented.
    """

    source_results = extraction_results.get(
        "source",
        {},
    )

    rendered_results = extraction_results.get(
        "rendered",
        {},
    )

    if not isinstance(source_results, Mapping):
        source_results = {}

    if not isinstance(rendered_results, Mapping):
        rendered_results = {}

    datasets = []

    # --------------------------------------------------------
    # Convert individual extraction datasets
    # --------------------------------------------------------

    for source_name, source_payloads in extraction_results.items():

        if not isinstance(source_payloads, Mapping):
            continue

        canonical_source = canonical_extraction_source(
            source_name
        )

        for extractor_name, raw_result in source_payloads.items():

            if isinstance(raw_result, Mapping):

                payload = dict(
                    json_safe(raw_result)
                )

            else:

                payload = {
                    "result": json_safe(raw_result),
                }

            raw_diagnostics = payload.get(
                "diagnostics",
                [],
            )

            if not isinstance(raw_diagnostics, list):
                raw_diagnostics = [raw_diagnostics]

            normalized_diagnostics = []

            for item in raw_diagnostics:

                safe_item = json_safe(item)

                if isinstance(safe_item, Mapping):
                    normalized_diagnostics.append(
                        dict(safe_item)
                    )
                else:
                    normalized_diagnostics.append({
                        "message": str(safe_item),
                    })

            try:
                record_count = max(
                    0,
                    int(payload.get("record_count", 0)),
                )
            except (TypeError, ValueError):
                record_count = 0

            datasets.append(
                CanonicalExtractionDatasetRecord(
                    extractor=str(extractor_name),
                    source=canonical_source,
                    state=canonical_run_state(
                        payload.get("status")
                    ),
                    data=payload,
                    record_count=record_count,
                    diagnostics=normalized_diagnostics,
                )
            )

    # --------------------------------------------------------
    # Convert individual extractor execution statuses
    # --------------------------------------------------------

    canonical_statuses = []

    for item in extractor_statuses:

        canonical_statuses.append(
            CanonicalExtractorExecutionRecord(
                extractor=item.extractor,
                source=canonical_extraction_source(
                    item.source
                ),
                status=canonical_extractor_status(
                    item.status
                ),
                record_count=max(
                    0,
                    int(item.record_count or 0),
                ),
                diagnostic_count=max(
                    0,
                    int(item.diagnostic_count or 0),
                ),
                started_at=item.started_at,
                completed_at=item.completed_at,
                duration_ms=item.duration_ms,
                error=item.error,
            )
        )

    # --------------------------------------------------------
    # Convert page-level diagnostics
    # --------------------------------------------------------

    canonical_diagnostics = []

    for item in diagnostics or []:

        if hasattr(item, "to_dict"):

            canonical_diagnostics.append(
                json_safe(item.to_dict())
            )

        elif isinstance(item, Mapping):

            canonical_diagnostics.append(
                dict(json_safe(item))
            )

        else:

            canonical_diagnostics.append({
                "message": str(item),
            })

    # --------------------------------------------------------
    # Preserve custom extraction results separately
    # --------------------------------------------------------

    custom_results = {}

    for source_name, source_payloads in (
        ("source", source_results),
        ("rendered", rendered_results),
    ):

        if "custom" in source_payloads:

            custom_results[source_name] = json_safe(
                source_payloads["custom"]
            )

    # --------------------------------------------------------
    # Build canonical page extraction record
    # --------------------------------------------------------

    return PageExtractionRecord(
        page_id=page_id,
        page_url=page_url,
        extraction_state=canonical_run_state(
            extraction_status
        ),
        source_html_available=source_html_available,
        rendered_html_available=rendered_html_available,
        http_response_available=http_response_available,
        source_results=dict(
            json_safe(source_results)
        ),
        rendered_results=dict(
            json_safe(rendered_results)
        ),
        http_results=dict(
            json_safe(http_results or {})
        ),
        custom_results=custom_results,
        extraction_results=dict(
            json_safe(extraction_results)
        ),
        datasets=datasets,
        extractor_statuses=canonical_statuses,
        diagnostics=canonical_diagnostics,
        summary=dict(
            json_safe(summary or {})
        ),
        metadata=dict(
            json_safe(metadata or {})
        ),
    )



# ============================================================
# HTTP RESPONSE OBSERVATIONS
# ============================================================

def build_http_observations(
    response: Any,
    *,
    explicit_headers: Any = None,
) -> dict[str, Any]:
    """Capture existing HTTP observations without network access."""

    if response is None:
        response = {}

    headers = (
        explicit_headers
        if explicit_headers is not None
        else get_value(
            response,
            "headers",
        )
    )

    normalized_headers = normalize_header_mapping(
        headers
    )

    status_code = get_value(
        response,
        "status_code",
        "status",
        "http_status",
    )

    status_reason = get_value(
        response,
        "reason_phrase",
        "reason",
        "status_reason",
    )

    timings = get_value(
        response,
        "timings",
        "timing",
        "metrics",
        default={},
    )

    if not isinstance(timings, Mapping):
        timings = {}

    response_bytes = get_value(
        response,
        "response_bytes",
        "body_bytes",
        "downloaded_bytes",
    )

    if response_bytes is None:

        response_bytes = extract_body_bytes(
            response
        )

    return {
        "status_code": status_code,
        "status_reason": status_reason,
        "content_type": normalized_headers.get(
            "content-type"
        ),
        "content_encoding": normalized_headers.get(
            "content-encoding"
        ),
        "content_length_header": (
            str(normalized_headers["content-length"])
            if normalized_headers.get("content-length") is not None
            else None
        ),
        "response_bytes": response_bytes,
        "ttfb_ms": get_value(
            response,
            "ttfb_ms",
            "time_to_first_byte_ms",
            default=timings.get("ttfb_ms"),
        ),
        "total_time_ms": get_value(
            response,
            "total_time_ms",
            "duration_ms",
            default=timings.get("total_time_ms"),
        ),
        "headers": normalized_headers,
        "etag": normalized_headers.get("etag"),
        "last_modified": normalized_headers.get("last-modified"),
        "cache_control": normalized_headers.get("cache-control"),
        "expires": normalized_headers.get("expires"),
        "vary": normalized_headers.get("vary"),
        "content_language": normalized_headers.get("content-language"),
        "retry_count": get_value(
            response,
            "retry_count",
            "retries",
        ),
        "fetch_error": get_value(
            response,
            "error",
            "error_message",
        ),
        "error_category": get_value(
            response,
            "error_category",
        ),
        "protocol_version": get_value(
            response,
            "http_version",
            "protocol_version",
        ),
    }


# ============================================================
# PAGE DATA COORDINATOR
# ============================================================

class PageDataAssembler:
    """
    Coordinate page extraction and assemble canonical records.

    Source and rendered HTML are processed independently.

    An individual extractor failure does not stop other
    extraction modules from processing the page.
    """

    def __init__(
        self,
        *,
        extractor_modules: Mapping[str, str] | None = None,
        extractors: Sequence[ExtractorAdapter] | None = None,
        custom_rules: Sequence[Any] | None = None,
        data_manager: Any = None,
        auto_load_extractors: bool = True,
        fail_on_missing_extractor: bool = False,
        max_diagnostics: int = MAX_DIAGNOSTICS,
    ) -> None:

        self.extractor_modules = dict(
            extractor_modules
            or DEFAULT_EXTRACTOR_MODULES
        )

        self.extractors = list(
            extractors or []
        )

        self.custom_rules = custom_rules

        self.data_manager = data_manager

        self.auto_load_extractors = (
            auto_load_extractors
        )

        self.fail_on_missing_extractor = (
            fail_on_missing_extractor
        )

        if max_diagnostics < 1:

            raise ValueError(
                "max_diagnostics must be at least 1."
            )

        self.max_diagnostics = max_diagnostics

        # Explicitly supplied adapters are already registered.
        self._loaded = extractors is not None

    # --------------------------------------------------------
    # EXTRACTOR REGISTRATION
    # --------------------------------------------------------

    def register_extractor(
        self,
        name: str,
        extractor: Any,
        *,
        source: str = "source",
        rules: Sequence[Any] | None = None,
        optional: bool = False,
    ) -> None:

        adapter = ExtractorAdapter(
            name,
            extractor,
            source=source,
            rules=rules,
            optional=optional,
        )

        self.extractors.append(
            adapter
        )

        self._loaded = True

    def clear_extractors(self) -> None:

        self.extractors.clear()

        self._loaded = True

    # --------------------------------------------------------
    # DEFAULT EXTRACTOR LOADING
    # --------------------------------------------------------

    def load_default_extractors(
        self,
        *,
        page_id: str = "",
        page_url: str = "",
    ) -> list[PageDiagnostic]:
        """
        Load F026-F037 for source and rendered HTML.

        Missing modules become diagnostics rather than
        stopping the whole page extraction process.
        """

        diagnostics = []

        if self._loaded:
            return diagnostics

        for name in EXTRACTION_ORDER:

            module_path = self.extractor_modules.get(
                name
            )

            if not module_path:
                continue

            rules = (
                self.custom_rules
                if name == "custom"
                else None
            )

            for source in (
                "source",
                "rendered",
            ):

                try:

                    adapter = ExtractorAdapter.from_module(
                        name,
                        module_path,
                        source=source,
                        rules=rules,
                    )

                    self.extractors.append(
                        adapter
                    )

                except Exception as exc:

                    message = (
                        f"Could not load {name} extractor "
                        f"for {source} HTML: "
                        f"{type(exc).__name__}: {exc}"
                    )

                    LOGGER.warning(
                        message
                    )

                    diagnostics.append(
                        PageDiagnostic(
                            diagnostic_id=stable_id(
                                "extractor_load_error",
                                name,
                                source,
                                module_path,
                                message,
                            ),
                            page_id=page_id,
                            page_url=page_url,
                            stage="extractor_loading",
                            category="extractor_unavailable",
                            severity=(
                                "error"
                                if self.fail_on_missing_extractor
                                else "warning"
                            ),
                            message=message,
                            extractor=name,
                            source=source,
                            extraction_timestamp=utc_now(),
                            details={
                                "module_path": module_path,
                            },
                        )
                    )

                    if self.fail_on_missing_extractor:

                        raise RuntimeError(
                            message
                        ) from exc

        self._loaded = True

        return diagnostics

    # --------------------------------------------------------
    # DATA MANAGER INTEGRATION
    # --------------------------------------------------------

    def persist_page(
        self,
        page: CanonicalPageRecord,
    ) -> None:
        """
        Pass the canonical page to DataManager.

        Supported interfaces:
        - add_page_record(record)
        - add_page(record)

        DataManager remains responsible for storage.
        """

        if self.data_manager is None:
            return

        payload = page.to_dict()

        method = getattr(
            self.data_manager,
            "add_page_record",
            None,
        )

        if not callable(method):

            method = getattr(
                self.data_manager,
                "add_page",
                None,
            )

        if not callable(method):

            raise TypeError(
                "DataManager must expose add_page_record(record) "
                "or add_page(record)."
            )

        signature = get_callable_signature(
            method
        )

        if signature is not None:

            parameters = list(
                signature.parameters.values()
            )

            if parameters:

                first_name = parameters[0].name

                if first_name in {
                    "record",
                    "page",
                    "data",
                    "page_record",
                }:

                    method(payload)

                    return

        method(**payload)


    def persist_extractor_result(
        self,
        *,
        extractor_name: str,
        result: Mapping[str, Any],
        page_id: str,
    ) -> None:
        """
        Persist extractor-produced records into the central
        DataManager.

        Supported datasets:
        - links
        - images
        - resources
        - page_resources
        - structured_data
        """

        if self.data_manager is None:
            return

        if not isinstance(result, Mapping):
            return

        manager = self.data_manager

        def save_records(
            dataset: str,
            records: Any,
            *,
            record_type: str | None = None,
            extraction_source: str | None = None,
        ) -> None:

            if not isinstance(records, list):
                return

            if not manager.dataset_exists(dataset):
                LOGGER.warning(
                    "Dataset %s is unavailable.",
                    dataset,
                )
                return

            for record in records:

                if not isinstance(record, Mapping):
                    continue

                payload = dict(record)

                payload.setdefault(
                    "page_id",
                    page_id,
                )

                if record_type:
                    payload.setdefault(
                        "structured_data_type",
                        record_type,
                    )

                if extraction_source:
                    payload.setdefault(
                        "extraction_source",
                        extraction_source,
                    )

                manager.add_record(
                    dataset,
                    payload,
                    on_duplicate="return",
                )

        # ------------------------------------------------
        # LINKS
        # ------------------------------------------------

        if extractor_name == "links":

            for source_name in (
                "source",
                "rendered",
            ):

                source_result = result.get(
                    source_name,
                    {},
                )

                if isinstance(source_result, Mapping):

                    save_records(
                        "links",
                        source_result.get("links", []),
                        extraction_source=source_name,
                    )

        # ------------------------------------------------
        # IMAGES
        # ------------------------------------------------

        elif extractor_name == "images":

            for source_name in (
                "source",
                "rendered",
            ):

                source_result = result.get(
                    source_name,
                    {},
                )

                if isinstance(source_result, Mapping):

                    save_records(
                        "images",
                        source_result.get("images", []),
                        extraction_source=source_name,
                    )

        # ------------------------------------------------
        # RESOURCES
        # ------------------------------------------------

        elif extractor_name == "resources":

            save_records(
                "resources",
                result.get("resources", []),
            )

            save_records(
                "page_resources",
                result.get("relationships", []),
            )

        # ------------------------------------------------
        # STRUCTURED DATA
        # ------------------------------------------------

        elif extractor_name == "schema":

            for record_type in (
                "blocks",
                "entities",
                "properties",
                "relationships",
            ):

                save_records(
                    "structured_data",
                    result.get(record_type, []),
                    record_type=record_type,
                )

    # --------------------------------------------------------
    # SOURCE NORMALIZATION
    # --------------------------------------------------------

    @staticmethod
    def normalize_page_sources(
        *,
        response: Any,
        source_html: str | bytes | None,
        rendered_html: str | bytes | None,
    ) -> tuple[str | None, str | None]:

        if source_html is None:

            source_html = get_value(
                response,
                "source_html",
                "html",
                "body",
            )

        if rendered_html is None:

            rendered_html = get_value(
                response,
                "rendered_html",
                "rendered_dom",
            )

        return (
            extract_html(source_html),
            extract_html(rendered_html),
        )

    # --------------------------------------------------------
    # SINGLE EXTRACTOR EXECUTION
    # --------------------------------------------------------

    def run_extractor(
        self,
        adapter: ExtractorAdapter,
        *,
        page_url: str,
        page_id: str,
        html: str,
        response: Any,
        headers: Any,
        final_url: str | None,
        browser_requests: Sequence[Any] | None,
    ) -> tuple[dict[str, Any], ExtractorStatus]:

        started = datetime.now(
            timezone.utc
        )

        started_at = started.isoformat()

        # Custom extraction requires configured rules.
        rules = (
            adapter.rules
            if adapter.rules is not None
            else self.custom_rules
        )

        if adapter.name == "custom" and not rules:

            completed = datetime.now(
                timezone.utc
            )

            return (
                {
                    "status": "skipped",
                    "record_count": 0,
                    "diagnostics": [],
                    "reason": "No custom extraction rules configured.",
                },
                ExtractorStatus(
                    extractor=adapter.name,
                    source=adapter.source,
                    status="skipped",
                    record_count=0,
                    diagnostic_count=0,
                    started_at=started_at,
                    completed_at=completed.isoformat(),
                    duration_ms=0.0,
                    error=None,
                ),
            )

        try:

            raw_result = adapter.execute(
                page_url=page_url,
                page_id=page_id,
                html=html,
                response=response,
                headers=headers,
                final_url=final_url,
                browser_requests=browser_requests,
                custom_rules=rules,
            )

            normalized = normalize_extractor_result(
                raw_result
            )

            status = normalized.get(
                "status",
                "complete",
            )

            allowed_statuses = {
                "complete",
                "complete_with_diagnostics",
                "success",
                "partial",
                "error",
                "empty",
                "skipped",
            }

            if status not in allowed_statuses:
                status = "complete"

            completed = datetime.now(
                timezone.utc
            )

            duration_ms = (
                completed - started
            ).total_seconds() * 1000

            return (
                normalized,
                ExtractorStatus(
                    extractor=adapter.name,
                    source=adapter.source,
                    status=str(status),
                    record_count=int(
                        normalized.get(
                            "record_count",
                            0,
                        )
                    ),
                    diagnostic_count=len(
                        normalized.get(
                            "diagnostics",
                            [],
                        )
                    ),
                    started_at=started_at,
                    completed_at=completed.isoformat(),
                    duration_ms=round(
                        duration_ms,
                        3,
                    ),
                ),
            )

        except Exception as exc:

            LOGGER.exception(
                "Extractor %s failed on %s.",
                adapter.name,
                page_url,
            )

            completed = datetime.now(
                timezone.utc
            )

            duration_ms = (
                completed - started
            ).total_seconds() * 1000

            message = (
                f"{type(exc).__name__}: {exc}"
            )

            return (
                {
                    "status": "error",
                    "record_count": 0,
                    "diagnostics": [],
                    "error": message,
                },
                ExtractorStatus(
                    extractor=adapter.name,
                    source=adapter.source,
                    status="error",
                    record_count=0,
                    diagnostic_count=1,
                    started_at=started_at,
                    completed_at=completed.isoformat(),
                    duration_ms=round(
                        duration_ms,
                        3,
                    ),
                    error=message,
                ),
            )

    # --------------------------------------------------------
    # MAIN PAGE EXTRACTION
    # --------------------------------------------------------

    def extract_page(
        self,
        *,
        requested_url: str,
        response: Any = None,
        source_html: str | bytes | None = None,
        rendered_html: str | bytes | None = None,
        page_id: str | None = None,
        normalized_url: str | None = None,
        final_url: str | None = None,
        fetch_method: str | None = None,
        rendered: bool | None = None,
        headers: Any = None,
        redirect_chain: Sequence[Any] | None = None,
        redirect_count: int | None = None,
        browser_requests: Sequence[Any] | None = None,
        extra_metadata: Mapping[str, Any] | None = None,
        persist: bool = False,
    ) -> PageDataResult:
        """
        Coordinate extraction and assemble one canonical page.

        No network requests are performed by this method.
        """

        if (
            not isinstance(requested_url, str)
            or not requested_url.strip()
        ):

            raise ValueError(
                "requested_url must be a non-empty string."
            )

        requested_url = requested_url.strip()

        normalized_url = (
            normalized_url
            or requested_url
        )

        if final_url is None:

            final_url = get_value(
                response,
                "final_url",
                "url",
            )

        if final_url is not None:
            final_url = str(final_url)

        effective_url = (
            final_url
            or normalized_url
        )

        page_id = (
            page_id
            or stable_id(
                "page",
                normalized_url,
            )
        )

        source_html_value, rendered_html_value = (
            self.normalize_page_sources(
                response=response,
                source_html=source_html,
                rendered_html=rendered_html,
            )
        )

        if rendered is None:

            rendered = (
                rendered_html_value is not None
            )

        # ----------------------------------------------------
        # Load extractors
        # ----------------------------------------------------

        load_diagnostics = []

        if self.auto_load_extractors:

            load_diagnostics = (
                self.load_default_extractors(
                    page_id=page_id,
                    page_url=effective_url,
                )
            )

        diagnostics = list(
            load_diagnostics
        )

        # ----------------------------------------------------
        # HTTP observations
        # ----------------------------------------------------

        http = build_http_observations(
            response,
            explicit_headers=headers,
        )

        # ----------------------------------------------------
        # Redirect observations
        # ----------------------------------------------------

        if redirect_chain is None:

            redirect_chain = get_value(
                response,
                "redirect_chain",
                "redirects",
                default=[],
            )

        if not isinstance(
            redirect_chain,
            (list, tuple),
        ):

            redirect_chain = (
                [redirect_chain]
                if redirect_chain
                else []
            )

        redirect_chain = list(
            redirect_chain
        )

        if len(redirect_chain) > MAX_REDIRECT_CHAIN:

            diagnostics.append(
                make_diagnostic(
                    page_id=page_id,
                    page_url=effective_url,
                    category="redirect_chain_limit",
                    severity="warning",
                    message=(
                        "Redirect chain exceeded the configured safety limit."
                    ),
                    stage="response",
                    index=1,
                    details={
                        "observed": len(redirect_chain),
                        "maximum": MAX_REDIRECT_CHAIN,
                    },
                )
            )

            redirect_chain = redirect_chain[
                :MAX_REDIRECT_CHAIN
            ]

        if redirect_count is None:

            redirect_count = get_value(
                response,
                "redirect_count",
                default=len(redirect_chain),
            )

        try:

            redirect_count = max(
                0,
                int(
                    redirect_count
                    if redirect_count is not None
                    else len(redirect_chain)
                ),
            )

        except (
            ValueError,
            TypeError,
        ):

            redirect_count = len(
                redirect_chain
            )

        # ----------------------------------------------------
        # URL observations
        # ----------------------------------------------------

        url_observations = build_url_observations(
            requested_url,
            normalized_url,
            final_url,
        )

        # ----------------------------------------------------
        # Available HTML sources
        # ----------------------------------------------------

        source_inputs = {}

        if source_html_value is not None:

            source_inputs["source"] = (
                source_html_value
            )

        if rendered_html_value is not None:

            source_inputs["rendered"] = (
                rendered_html_value
            )

        if not source_inputs:

            diagnostics.append(
                make_diagnostic(
                    page_id=page_id,
                    page_url=effective_url,
                    category="html_unavailable",
                    severity="warning",
                    message=(
                        "Neither source HTML nor rendered DOM "
                        "was available for extraction."
                    ),
                    stage="extraction",
                )
            )

        # ----------------------------------------------------
        # Run extraction modules independently
        # ----------------------------------------------------

        extraction_results = {}

        extractor_statuses = []

        for source_name, html_value in source_inputs.items():

            extraction_results[source_name] = {}

            for adapter in self.extractors:

                if adapter.source != source_name:
                    continue

                result, status = self.run_extractor(
                    adapter,
                    page_url=effective_url,
                    page_id=page_id,
                    html=html_value,
                    response=response,
                    headers=(
                        headers
                        if headers is not None
                        else http["headers"]
                    ),
                    final_url=final_url,
                    browser_requests=browser_requests,
                )


                extraction_results[
                    source_name
                ][
                    adapter.name
                ] = result

                extractor_statuses.append(
                    status
                )

                # Persist extractor-produced records into the
                # central DataManager so the CLI can export them.
                try:
                    self.persist_extractor_result(
                        extractor_name=adapter.name,
                        result=result,
                        page_id=page_id,
                    )

                except Exception:

                    LOGGER.exception(
                        "Could not persist %s extraction "
                        "records for %s.",
                        adapter.name,
                        effective_url,
                    )

                    diagnostics.append(
                        make_diagnostic(
                            page_id=page_id,
                            page_url=effective_url,
                            category="extractor_persistence_error",
                            severity="error",
                            message=(
                                f"Could not persist {adapter.name} "
                                "extraction records."
                            ),
                            stage="storage",
                            extractor=adapter.name,
                            source=source_name,
                            index=len(diagnostics) + 1,
                        )
                    )

                for item in extract_result_diagnostics(
                    result
                ):

                    diagnostics.append(
                        make_diagnostic(
                            page_id=page_id,
                            page_url=effective_url,
                            category=str(
                                item.get(
                                    "category",
                                    "extractor_diagnostic",
                                )
                            ),
                            severity=str(
                                item.get(
                                    "severity",
                                    "warning",
                                )
                            ),
                            message=str(
                                item.get(
                                    "message",
                                    item.get(
                                        "error",
                                        "Extractor reported a diagnostic.",
                                    ),
                                )
                            ),
                            stage="extraction",
                            extractor=adapter.name,
                            source=source_name,
                            index=len(diagnostics) + 1,
                            details=dict(item),
                        )
                    )


        # ----------------------------------------------------
        # Missing source diagnostics
        # ----------------------------------------------------

        for adapter in self.extractors:

            if adapter.source not in source_inputs:

                if adapter.optional:
                    continue

                diagnostics.append(
                    make_diagnostic(
                        page_id=page_id,
                        page_url=effective_url,
                        category="extractor_source_unavailable",
                        severity="warning",
                        message=(
                            f"Extractor {adapter.name} was not run "
                            f"because {adapter.source} HTML was unavailable."
                        ),
                        stage="extraction",
                        extractor=adapter.name,
                        source=adapter.source,
                        index=len(diagnostics) + 1,
                    )
                )

        # ----------------------------------------------------
        # Determine extraction status
        # ----------------------------------------------------

        error_count = sum(
            item.status == "error"
            for item in extractor_statuses
        )

        partial_count = sum(
            item.status == "partial"
            for item in extractor_statuses
        )

        successful_count = sum(
            item.status in {
                "complete",
                "complete_with_diagnostics",
                "success",
            }
            for item in extractor_statuses
        )

        if not source_inputs:

            extraction_status = "partial"

        elif error_count or partial_count:

            extraction_status = "partial"

        elif (
            self.extractors
            and successful_count == 0
            and not all(
                item.status == "skipped"
                for item in extractor_statuses
            )
        ):

            extraction_status = "partial"

        elif diagnostics:

            extraction_status = "complete_with_diagnostics"

        else:

            extraction_status = "complete"

        # ----------------------------------------------------
        # Core page record
        # ----------------------------------------------------

        crawl_timestamp = get_value(
            response,
            "crawl_timestamp_utc",
            "fetched_at",
            "timestamp",
        ) or utc_now()

        page_record = CanonicalPageRecord(
            page_id=page_id,
            requested_url=requested_url,
            normalized_url=normalized_url,
            final_url=final_url,
            status_code=http["status_code"],
            status_reason=http["status_reason"],
            content_type=http["content_type"],
            content_encoding=http["content_encoding"],
            response_bytes=http["response_bytes"],
            content_length_header=http["content_length_header"],
            ttfb_ms=http["ttfb_ms"],
            total_time_ms=http["total_time_ms"],
            redirect_count=redirect_count,
            redirect_chain=json_safe(
                redirect_chain
            ),
            crawl_timestamp_utc=str(
                crawl_timestamp
            ),
            fetch_method=(
                fetch_method
                or get_value(
                    response,
                    "fetch_method",
                    "method",
                )
            ),
            rendered=bool(rendered),
            source_html_available=(
                source_html_value is not None
            ),
            rendered_dom_available=(
                rendered_html_value is not None
            ),
            extraction_status=extraction_status,
            error_category=http["error_category"],
            error_message=http["fetch_error"],
            url_observations=url_observations,
            http_observations=http,
            extraction_results=json_safe(
                extraction_results
            ),
            extraction_statuses=[
                item.to_dict()
                for item in extractor_statuses
            ],
            diagnostics=[
                item.to_dict()
                for item in diagnostics
            ],
            metadata=json_safe(
                dict(extra_metadata or {})
            ),
        )

        # ----------------------------------------------------
        # Optional DataManager integration
        # ----------------------------------------------------

        if persist:

            try:

                self.persist_page(
                    page_record
                )

            except Exception as exc:

                message = (
                    f"{type(exc).__name__}: {exc}"
                )

                diagnostics.append(
                    make_diagnostic(
                        page_id=page_id,
                        page_url=effective_url,
                        category="data_manager_error",
                        severity="error",
                        message=message,
                        stage="storage",
                        index=len(diagnostics) + 1,
                    )
                )

                page_record.extraction_status = "partial"

        # ----------------------------------------------------
        # Diagnostic limit
        # ----------------------------------------------------

        if len(diagnostics) > self.max_diagnostics:

            omitted = (
                len(diagnostics)
                - self.max_diagnostics
            )

            diagnostics = diagnostics[
                :self.max_diagnostics
            ]

            diagnostics.append(
                make_diagnostic(
                    page_id=page_id,
                    page_url=effective_url,
                    category="diagnostic_limit_reached",
                    severity="warning",
                    message=(
                        "Page diagnostic processing limit was reached."
                    ),
                    stage="extraction",
                    index=self.max_diagnostics,
                    details={
                        "omitted_diagnostics": omitted,
                        "maximum": self.max_diagnostics,
                    },
                )
            )

        # Keep the canonical record synchronized.
        page_record.diagnostics = [
            item.to_dict()
            for item in diagnostics
        ]

        summary = {
            "page_id": page_id,
            "requested_url": requested_url,
            "final_url": final_url,
            "extraction_status": extraction_status,
            "source_html_available": (
                source_html_value is not None
            ),
            "rendered_dom_available": (
                rendered_html_value is not None
            ),
            "extractors_registered": len(
                self.extractors
            ),
            "extractors_executed": len(
                extractor_statuses
            ),
            "extractors_succeeded": successful_count,
            "extractors_failed": error_count,
            "extractors_partial": partial_count,
            "diagnostic_count": len(diagnostics),
            "diagnostics_by_category": dict(
                Counter(
                    item.category
                    for item in diagnostics
                )
            ),
        }

        canonical_extraction = build_canonical_extraction_record(
            page_id=page_id,
            page_url=effective_url,
            extraction_results=extraction_results,
            extractor_statuses=extractor_statuses,
            extraction_status=extraction_status,
            source_html_available=(
                source_html_value is not None
            ),
            rendered_html_available=(
                rendered_html_value is not None
            ),
            http_results=http,
            diagnostics=diagnostics,
            summary=summary,
            metadata=extra_metadata,
        )

        canonical_extraction = build_canonical_extraction_record(
            page_id=page_id,
            page_url=effective_url,
            extraction_results=extraction_results,
            extractor_statuses=extractor_statuses,
            extraction_status=extraction_status,
            source_html_available=(
                source_html_value is not None
            ),
            rendered_html_available=(
                rendered_html_value is not None
            ),
            http_results=http,
            diagnostics=diagnostics,
            summary=summary,
            metadata=extra_metadata,
        )

        return PageDataResult(
            page=page_record,
            extraction_results=extraction_results,
            diagnostics=diagnostics,
            extractor_statuses=extractor_statuses,
            summary=summary,
            canonical_extraction=canonical_extraction,
        )

# ============================================================
# CONVENIENCE FUNCTIONS
# ============================================================

def assemble_page_data(
    *,
    requested_url: str,
    response: Any = None,
    source_html: str | bytes | None = None,
    rendered_html: str | bytes | None = None,
    page_id: str | None = None,
    normalized_url: str | None = None,
    final_url: str | None = None,
    fetch_method: str | None = None,
    rendered: bool | None = None,
    headers: Any = None,
    redirect_chain: Sequence[Any] | None = None,
    redirect_count: int | None = None,
    browser_requests: Sequence[Any] | None = None,
    extra_metadata: Mapping[str, Any] | None = None,
    custom_rules: Sequence[Any] | None = None,
    data_manager: Any = None,
    extractors: Sequence[ExtractorAdapter] | None = None,
    auto_load_extractors: bool = True,
    persist: bool = False,
) -> PageDataResult:
    """Convenience entry point for page data assembly."""

    assembler = PageDataAssembler(
        extractors=extractors,
        custom_rules=custom_rules,
        data_manager=data_manager,
        auto_load_extractors=auto_load_extractors,
    )

    return assembler.extract_page(
        requested_url=requested_url,
        response=response,
        source_html=source_html,
        rendered_html=rendered_html,
        page_id=page_id,
        normalized_url=normalized_url,
        final_url=final_url,
        fetch_method=fetch_method,
        rendered=rendered,
        headers=headers,
        redirect_chain=redirect_chain,
        redirect_count=redirect_count,
        browser_requests=browser_requests,
        extra_metadata=extra_metadata,
        persist=persist,
    )


def page_result_to_dict(
    result: PageDataResult,
) -> dict[str, Any]:

    return result.to_dict()


# ============================================================
# PUBLIC EXPORTS
# ============================================================

__all__ = [
    "CanonicalPageRecord",
    "PageDiagnostic",
    "ExtractorStatus",
    "PageDataResult",
    "ExtractorAdapter",
    "PageDataAssembler",
    "assemble_page_data",
    "page_result_to_dict",
    "build_url_observations",
    "build_http_observations",
    "normalize_header_mapping",
    "normalize_extractor_result",
    "extract_result_diagnostics",
    "call_with_supported_arguments",
    "json_safe",
    "stable_id",
    "utc_now",
    "DEFAULT_EXTRACTOR_MODULES",
    "EXTRACTION_ORDER",
]
