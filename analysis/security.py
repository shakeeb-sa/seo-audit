
"""
SEO Auditor - Security Analysis Engine.

File: analysis/security.py
Module: F047

Responsibilities:
- Analyze HTTP security response headers.
- Inspect cookie security attributes.
- Detect mixed content on HTTPS pages.
- Identify insecure HTTP and WebSocket resources.
- Preserve raw observations and source provenance.
- Produce evidence-backed security findings.
- Provide page-level and crawl-level summaries.
- Handle missing, malformed and unavailable observations.
- Support HTTP response headers and browser-observed cookies.
- Analyze HTML-referenced and browser-observed resources.

Architecture:
- This module does not crawl websites.
- HTTP fetching belongs to crawler/fetcher.py.
- Browser lifecycle belongs to crawler/renderer.py.
- Resource extraction belongs to extraction/resources.py.
- This module receives normalized or raw observations.
- No authentication, access-control or security bypass is attempted.

Important:
- Missing observations are not automatically treated as missing headers.
- Report-only CSP is not equivalent to enforcing CSP.
- TLS certificate and protocol analysis is domain-level supporting work.
- A security finding is evidence, not a complete penetration test.
- Recommendations are separate from observed values.
"""

from __future__ import annotations

import logging
import re

from collections import Counter
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from http.cookies import SimpleCookie
from typing import Any, Iterable, Mapping, Sequence
from urllib.parse import urljoin, urlsplit


LOGGER = logging.getLogger(__name__)


# ============================================================
# CONSTANTS
# ============================================================

SECURITY_SCHEMA_VERSION = "1.0"

SEVERITIES = {
    "critical",
    "high",
    "medium",
    "low",
    "info",
    "unknown",
}

SEVERITY_ORDER = {
    "critical": 0,
    "high": 1,
    "medium": 2,
    "low": 3,
    "info": 4,
    "unknown": 5,
}

HEADER_POLICIES = {
    "strict-transport-security": {
        "name": "Strict-Transport-Security",
        "category": "transport_security",
        "description": "Enforces HTTPS connections for supporting browsers.",
    },
    "content-security-policy": {
        "name": "Content-Security-Policy",
        "category": "content_security",
        "description": "Restricts the sources and behavior of page content.",
    },
    "x-frame-options": {
        "name": "X-Frame-Options",
        "category": "clickjacking_protection",
        "description": "Controls whether the page can be embedded in frames.",
    },
    "x-content-type-options": {
        "name": "X-Content-Type-Options",
        "category": "content_type_security",
        "description": "Prevents MIME type sniffing when configured as nosniff.",
    },
    "referrer-policy": {
        "name": "Referrer-Policy",
        "category": "privacy",
        "description": "Controls referrer information sent with requests.",
    },
    "permissions-policy": {
        "name": "Permissions-Policy",
        "category": "browser_permissions",
        "description": "Controls access to supported browser features.",
    },
    "cross-origin-opener-policy": {
        "name": "Cross-Origin-Opener-Policy",
        "category": "cross_origin_isolation",
        "description": "Controls cross-origin browsing context relationships.",
    },
    "cross-origin-embedder-policy": {
        "name": "Cross-Origin-Embedder-Policy",
        "category": "cross_origin_isolation",
        "description": "Controls cross-origin resources embedded by the document.",
    },
    "cross-origin-resource-policy": {
        "name": "Cross-Origin-Resource-Policy",
        "category": "cross_origin_isolation",
        "description": "Controls which origins can load the resource.",
    },
    "origin-agent-cluster": {
        "name": "Origin-Agent-Cluster",
        "category": "origin_isolation",
        "description": "Requests origin-keyed agent cluster isolation.",
    },
    "x-permitted-cross-domain-policies": {
        "name": "X-Permitted-Cross-Domain-Policies",
        "category": "legacy_plugin_security",
        "description": "Controls legacy cross-domain policy file behavior.",
    },
}

DEFAULT_HEADER_ALLOWLIST = list(
    HEADER_POLICIES.keys()
)

DEFAULT_REFERRER_POLICIES = {
    "no-referrer",
    "same-origin",
    "strict-origin",
    "strict-origin-when-cross-origin",
    "no-referrer-when-downgrade",
    "origin",
    "origin-when-cross-origin",
    "unsafe-url",
}

DEFAULT_CSP_DIRECTIVES = {
    "default-src",
    "script-src",
    "script-src-elem",
    "script-src-attr",
    "style-src",
    "style-src-elem",
    "style-src-attr",
    "img-src",
    "font-src",
    "connect-src",
    "media-src",
    "object-src",
    "frame-src",
    "child-src",
    "frame-ancestors",
    "base-uri",
    "form-action",
    "upgrade-insecure-requests",
    "block-all-mixed-content",
    "report-uri",
    "report-to",
    "sandbox",
    "worker-src",
    "manifest-src",
    "navigate-to",
    "trusted-types",
    "require-trusted-types-for",
}

ACTIVE_RESOURCE_TYPES = {
    "script",
    "stylesheet",
    "style",
    "font",
    "iframe",
    "frame",
    "object",
    "embed",
    "worker",
    "serviceworker",
    "xhr",
    "fetch",
    "xmlhttprequest",
    "websocket",
}

PASSIVE_RESOURCE_TYPES = {
    "image",
    "img",
    "media",
    "audio",
    "video",
    "track",
    "poster",
}

RESOURCE_TYPE_ALIASES = {
    "js": "script",
    "javascript": "script",
    "css": "stylesheet",
    "img": "image",
    "xhr": "xhr",
    "xmlhttprequest": "xhr",
    "fetch": "fetch",
    "font": "font",
    "document": "document",
    "subdocument": "iframe",
    "frame": "iframe",
    "worker": "worker",
}

DEFAULT_MAX_HEADERS = 500
DEFAULT_MAX_COOKIES = 10_000
DEFAULT_MAX_RESOURCES = 100_000
DEFAULT_MAX_FINDINGS = 100_000
DEFAULT_MAX_DIAGNOSTICS = 10_000
DEFAULT_MAX_VALUE_LENGTH = 20_000

SENSITIVE_HEADER_FRAGMENTS = {
    "authorization",
    "proxy-authorization",
    "cookie",
    "set-cookie",
}


# ============================================================
# GENERAL HELPERS
# ============================================================

def current_timestamp() -> str:
    """Return an ISO-8601 UTC timestamp."""

    return datetime.now(
        timezone.utc
    ).isoformat()


def normalize_text(
    value: Any,
    *,
    maximum: int | None = None,
) -> str:
    """Normalize whitespace and convert values to text."""

    if value is None:
        return ""

    result = " ".join(
        str(value).split()
    )

    if maximum is not None:
        result = result[:maximum]

    return result


def safe_mapping(
    value: Any,
) -> Mapping[str, Any]:

    if isinstance(value, Mapping):
        return value

    return {}


def safe_list(
    value: Any,
) -> list[Any]:

    if isinstance(value, list):
        return value

    if isinstance(value, tuple):
        return list(value)

    return []


def normalize_severity(
    value: Any,
) -> str:

    severity = normalize_text(
        value
    ).casefold()

    if severity not in SEVERITIES:
        return "unknown"

    return severity


def truncate(
    value: Any,
    maximum: int = DEFAULT_MAX_VALUE_LENGTH,
) -> str:

    result = str(value or "")

    if len(result) <= maximum:
        return result

    return result[:maximum] + "...[truncated]"


def normalize_header_name(
    value: Any,
) -> str:

    return normalize_text(
        value
    ).casefold()


def normalize_header_values(
    value: Any,
) -> list[str]:
    """Normalize a single or repeated HTTP header value."""

    if value is None:
        return []

    if isinstance(value, (list, tuple)):
        values = value

    else:
        values = [value]

    return [
        truncate(item)
        for item in values
        if item is not None
    ]


def normalize_url(
    value: Any,
) -> str | None:
    """Validate an HTTP or HTTPS URL."""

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

        return value

    except (
        ValueError,
        TypeError,
    ):
        return None


def safe_urlsplit(
    value: Any,
):
    """Safely split an arbitrary URL."""

    try:

        return urlsplit(
            str(value or "").strip()
        )

    except (
        ValueError,
        TypeError,
    ):

        return urlsplit("")


def is_https_url(
    value: Any,
) -> bool:

    return (
        safe_urlsplit(value).scheme.casefold()
        == "https"
    )


def get_value(
    obj: Any,
    *names: str,
    default: Any = None,
) -> Any:
    """Read a field from a mapping or object."""

    if isinstance(obj, Mapping):

        for name in names:

            value = obj.get(name)

            if value is not None:
                return value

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


def parse_boolean(
    value: Any,
) -> bool | None:
    """Parse a boolean while preserving unknown values."""

    if isinstance(value, bool):
        return value

    if value is None:
        return None

    if isinstance(value, (int, float)):
        return bool(value)

    normalized = normalize_text(
        value
    ).casefold()

    if normalized in {
        "true",
        "yes",
        "1",
        "on",
    }:
        return True

    if normalized in {
        "false",
        "no",
        "0",
        "off",
    }:
        return False

    return None


def json_compatible(
    value: Any,
) -> Any:
    """Convert values into JSON-compatible structures."""

    if value is None:
        return None

    if isinstance(
        value,
        (str, int, float, bool),
    ):
        return value

    if isinstance(value, Mapping):

        return {
            str(key): json_compatible(item)
            for key, item in value.items()
        }

    if isinstance(value, (list, tuple, set)):

        return [
            json_compatible(item)
            for item in value
        ]

    return str(value)


# ============================================================
# CONFIGURATION
# ============================================================

@dataclass(slots=True)
class SecurityConfig:
    """Configuration for security analysis."""

    enabled: bool = True

    header_names: list[str] = field(
        default_factory=lambda: list(
            DEFAULT_HEADER_ALLOWLIST
        )
    )

    inspect_cookies: bool = True

    inspect_mixed_content: bool = True

    inspect_csp: bool = True

    inspect_hsts: bool = True

    inspect_header_values: bool = True

    include_cookie_values: bool = False

    include_raw_headers: bool = False

    include_resource_urls: bool = True

    check_missing_headers: bool = True

    check_cookie_prefixes: bool = True

    check_cookie_expiry: bool = True

    check_external_resources: bool = True

    max_headers: int = DEFAULT_MAX_HEADERS

    max_cookies: int = DEFAULT_MAX_COOKIES

    max_resources: int = DEFAULT_MAX_RESOURCES

    max_findings: int = DEFAULT_MAX_FINDINGS

    max_diagnostics: int = DEFAULT_MAX_DIAGNOSTICS

    max_value_length: int = DEFAULT_MAX_VALUE_LENGTH

    def __post_init__(self) -> None:

        self.header_names = [
            normalize_header_name(item)
            for item in self.header_names
            if normalize_header_name(item)
        ]

        if self.max_headers < 1:
            raise ValueError(
                "max_headers must be positive."
            )

        if self.max_cookies < 1:
            raise ValueError(
                "max_cookies must be positive."
            )

        if self.max_resources < 1:
            raise ValueError(
                "max_resources must be positive."
            )

        if self.max_findings < 1:
            raise ValueError(
                "max_findings must be positive."
            )

        if self.max_diagnostics < 1:
            raise ValueError(
                "max_diagnostics must be positive."
            )

        if self.max_value_length < 1:
            raise ValueError(
                "max_value_length must be positive."
            )

    @classmethod
    def from_mapping(
        cls,
        value: Mapping[str, Any] | None,
    ) -> "SecurityConfig":

        if not value:
            return cls()

        from dataclasses import fields

        allowed = {
            item.name
            for item in fields(cls)
        }

        cleaned = {
            key: item
            for key, item in value.items()
            if key in allowed
        }

        return cls(
            **cleaned
        )

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


# ============================================================
# RESULT MODELS
# ============================================================

@dataclass(slots=True)
class SecurityDiagnostic:
    """A security collection or processing diagnostic."""

    code: str

    severity: str

    message: str

    page_url: str | None = None

    evidence: dict[str, Any] = field(
        default_factory=dict
    )

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(slots=True)
class SecurityFinding:
    """One evidence-backed security finding."""

    finding_id: str

    category: str

    rule_id: str

    title: str

    severity: str

    confidence: str

    message: str

    evidence: dict[str, Any]

    recommendation: str

    source_method: str

    manual_review_required: bool = False

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(slots=True)
class SecurityHeaderRecord:
    """Observed HTTP security header."""

    name: str

    normalized_name: str

    present: bool

    value: str | None

    values: list[str]

    source_method: str

    inspection_status: str

    category: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(slots=True)
class CookieRecord:
    """One cookie and its security attributes."""

    name: str

    value: str | None

    domain: str | None

    path: str | None

    secure: bool | None

    http_only: bool | None

    same_site: str | None

    expires: str | None

    max_age: int | None

    partitioned: bool | None

    priority: str | None

    host_only: bool | None

    prefix: str | None

    source_method: str

    inspection_status: str

    issues: list[str]

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(slots=True)
class ResourceSecurityRecord:
    """Security classification of one observed resource."""

    resource_url: str

    normalized_url: str | None

    resource_type: str

    page_url: str

    scheme: str

    is_mixed_content: bool

    is_insecure: bool

    classification: str

    status_code: int | None

    source_method: str

    initiator: str | None

    redirect_final_url: str | None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(slots=True)
class SecurityPageResult:
    """Security analysis for one crawled page."""

    page_id: str | None

    url: str

    final_url: str | None

    status: str

    headers: list[dict[str, Any]]

    cookies: list[dict[str, Any]]

    resources: list[dict[str, Any]]

    findings: list[dict[str, Any]]

    summary: dict[str, Any]

    diagnostics: list[dict[str, Any]]

    measurement_context: dict[str, Any]

    limitations: list[str]

    schema_version: str = SECURITY_SCHEMA_VERSION

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(slots=True)
class SecurityAnalysisResult:
    """Security analysis across a crawl."""

    total_pages: int

    analyzed_pages: int

    successful_pages: int

    failed_pages: int

    total_findings: int

    critical_findings: int

    high_findings: int

    medium_findings: int

    low_findings: int

    info_findings: int

    page_results: list[dict[str, Any]]

    aggregate_summary: dict[str, Any]

    diagnostics: list[dict[str, Any]]

    configuration: dict[str, Any]

    generated_at: str

    schema_version: str = SECURITY_SCHEMA_VERSION

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


# ============================================================
# HEADER NORMALIZATION
# ============================================================

def normalize_headers(
    headers: Any,
) -> tuple[dict[str, list[str]], str]:
    """
    Normalize HTTP headers.

    Supported inputs:
    - Mapping of header name to value.
    - Mapping with repeated values.
    - Sequence of (name, value) pairs.
    - httpx Headers-like objects.
    """

    result: dict[str, list[str]] = {}

    if headers is None:
        return result, "unavailable"

    if hasattr(headers, "multi_items"):

        try:
            items = list(
                headers.multi_items()
            )

        except Exception:
            items = []

    elif isinstance(headers, Mapping):

        items = list(
            headers.items()
        )

    elif isinstance(headers, (list, tuple)):

        items = list(
            headers
        )

    else:

        try:

            items = list(
                headers.items()
            )

        except Exception:

            return result, "invalid"

    if not items:
        return result, "available_empty"

    for item in items:

        if not isinstance(item, (list, tuple)):
            continue

        if len(item) != 2:
            continue

        name, value = item

        normalized_name = normalize_header_name(
            name
        )

        if not normalized_name:
            continue

        values = normalize_header_values(
            value
        )

        result.setdefault(
            normalized_name,
            [],
        ).extend(values)

    return result, "available"


# ============================================================
# CSP PARSING
# ============================================================

def parse_csp(
    value: str,
) -> dict[str, list[str]]:
    """Parse a CSP value into directives and their source expressions."""

    directives: dict[str, list[str]] = {}

    if not value:
        return directives

    for part in value.split(";"):

        tokens = part.strip().split()

        if not tokens:
            continue

        name = tokens[0].casefold()

        if name in directives:
            continue

        directives[name] = tokens[1:]

    return directives


def inspect_csp(
    value: str,
) -> list[dict[str, Any]]:
    """Return structural observations about a CSP policy."""

    findings = []

    directives = parse_csp(
        value
    )

    if not directives:
        findings.append({
            "code": "csp_empty_or_unparseable",
            "severity": "medium",
            "message": "The CSP value is empty or has no parseable directives.",
        })

        return findings

    if "default-src" not in directives:

        findings.append({
            "code": "csp_missing_default_src",
            "severity": "low",
            "message": "The policy does not define default-src.",
        })

    if (
        "object-src" not in directives
        and "default-src" not in directives
    ):

        findings.append({
            "code": "csp_missing_object_src",
            "severity": "medium",
            "message": "The policy does not explicitly restrict object sources.",
        })

    if (
        "frame-ancestors" not in directives
        and "x-frame-options" not in directives
    ):

        findings.append({
            "code": "csp_missing_frame_protection",
            "severity": "low",
            "message": "No frame-ancestors directive was observed in this policy.",
        })

    for directive in (
        "default-src",
        "script-src",
        "script-src-elem",
        "style-src",
        "style-src-elem",
        "object-src",
        "base-uri",
        "frame-ancestors",
    ):

        values = directives.get(
            directive,
            [],
        )

        if "'unsafe-inline'" in values:

            findings.append({
                "code": "csp_unsafe_inline",
                "severity": "medium",
                "message": (
                    f"{directive} permits unsafe-inline. "
                    "Review whether nonces or hashes can be used."
                ),
                "directive": directive,
            })

        if "'unsafe-eval'" in values:

            findings.append({
                "code": "csp_unsafe_eval",
                "severity": "medium",
                "message": (
                    f"{directive} permits unsafe-eval."
                ),
                "directive": directive,
            })

        if "*" in values:

            findings.append({
                "code": "csp_wildcard_source",
                "severity": "low",
                "message": (
                    f"{directive} contains a wildcard source."
                ),
                "directive": directive,
            })

    if (
        "upgrade-insecure-requests" not in directives
        and "block-all-mixed-content" not in directives
    ):

        findings.append({
            "code": "csp_no_mixed_content_directive",
            "severity": "info",
            "message": (
                "No mixed-content upgrade or blocking directive was observed."
            ),
        })

    return findings


# ============================================================
# COOKIE PARSING
# ============================================================

def parse_set_cookie_header(
    header_value: str,
) -> dict[str, Any] | None:
    """
    Parse a single Set-Cookie header.

    Each Set-Cookie field must be passed separately.
    Do not split combined cookie headers on commas because
    Expires attributes contain commas.
    """

    if not header_value:
        return None

    cookie = SimpleCookie()

    try:

        cookie.load(
            header_value
        )

    except Exception:

        return None

    if not cookie:
        return None

    # One Set-Cookie field normally defines one cookie.
    # If an invalid combined field produces multiple values,
    # preserve the first and report the parsing limitation.

    name, morsel = next(
        iter(cookie.items())
    )

    max_age = None

    raw_max_age = morsel["max-age"]

    if raw_max_age:

        try:

            max_age = int(
                raw_max_age
            )

        except (
            ValueError,
            TypeError,
        ):
            max_age = None

    expires = normalize_text(
        morsel["expires"]
    ) or None

    same_site = normalize_text(
        morsel["samesite"]
    ).casefold() or None

    return {
        "name": name,
        "value": morsel.value,
        "domain": normalize_text(
            morsel["domain"]
        ) or None,
        "path": normalize_text(
            morsel["path"]
        ) or None,
        "secure": bool(
            morsel["secure"]
        ),
        "http_only": bool(
            morsel["httponly"]
        ),
        "same_site": same_site,
        "expires": expires,
        "max_age": max_age,
        "partitioned": None,
        "priority": None,
        "host_only": not bool(
            morsel["domain"]
        ),
        "source_method": "set-cookie",
    }


def parse_cookie_expiry(
    value: str | None,
) -> datetime | None:
    """Parse a cookie Expires date where possible."""

    if not value:
        return None

    try:

        result = parsedate_to_datetime(
            value
        )

        if result.tzinfo is None:

            result = result.replace(
                tzinfo=timezone.utc
            )

        return result

    except (
        ValueError,
        TypeError,
        OverflowError,
    ):
        return None


# ============================================================
# SECURITY ANALYZER
# ============================================================

class SecurityAnalyzer:
    """
    Analyze security headers, cookies and resources.

    Example:

        analyzer = SecurityAnalyzer()

        result = analyzer.analyze_page(
            page_url="https://example.com",
            response_headers={
                "strict-transport-security":
                    "max-age=31536000; includeSubDomains",
                "content-security-policy":
                    "default-src 'self'",
            },
            cookies=[],
            resources=[],
        )

    No HTTP or browser requests are made by this class.
    """

    def __init__(
        self,
        config: SecurityConfig | Mapping[str, Any] | None = None,
    ) -> None:

        if isinstance(
            config,
            SecurityConfig,
        ):

            self.config = config

        else:

            self.config = SecurityConfig.from_mapping(
                config
            )

        self._findings: list[
            SecurityFinding
        ] = []

        self._diagnostics: list[
            SecurityDiagnostic
        ] = []

        self._finding_counter = 0

    # --------------------------------------------------------
    # RESET
    # --------------------------------------------------------

    def _reset(self) -> None:

        self._findings = []

        self._diagnostics = []

        self._finding_counter = 0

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
        evidence: Mapping[str, Any] | None = None,
    ) -> None:

        if len(self._diagnostics) >= self.config.max_diagnostics:
            return

        self._diagnostics.append(
            SecurityDiagnostic(
                code=code,
                severity=normalize_severity(
                    severity
                ),
                message=message,
                page_url=page_url,
                evidence=dict(
                    evidence or {}
                ),
            )
        )

    # --------------------------------------------------------
    # FINDINGS
    # --------------------------------------------------------

    def _add_finding(
        self,
        *,
        category: str,
        rule_id: str,
        title: str,
        severity: str,
        confidence: str,
        message: str,
        evidence: Mapping[str, Any],
        recommendation: str,
        source_method: str,
        manual_review_required: bool = False,
    ) -> None:

        if len(self._findings) >= self.config.max_findings:
            return

        self._finding_counter += 1

        finding = SecurityFinding(
            finding_id=(
                f"SEC-{self._finding_counter:07d}"
            ),
            category=category,
            rule_id=rule_id,
            title=title,
            severity=normalize_severity(
                severity
            ),
            confidence=confidence,
            message=message,
            evidence=json_compatible(
                dict(evidence)
            ),
            recommendation=recommendation,
            source_method=source_method,
            manual_review_required=manual_review_required,
        )

        self._findings.append(
            finding
        )

    # --------------------------------------------------------
    # HEADER RECORDS
    # --------------------------------------------------------

    def _header_records(
        self,
        headers: Mapping[str, Sequence[str]],
        *,
        inspection_status: str,
        source_method: str,
    ) -> list[dict[str, Any]]:

        records = []

        for name in self.config.header_names:

            values = list(
                headers.get(
                    name,
                    [],
                )
            )

            present = bool(
                values
            )

            policy = HEADER_POLICIES.get(
                name,
                {},
            )

            record = SecurityHeaderRecord(
                name=policy.get(
                    "name",
                    name,
                ),
                normalized_name=name,
                present=present,
                value=(
                    values[0]
                    if values
                    else None
                ),
                values=values,
                source_method=source_method,
                inspection_status=(
                    inspection_status
                ),
                category=policy.get(
                    "category",
                    "other",
                ),
            )

            records.append(
                record.to_dict()
            )

        return records

    # --------------------------------------------------------
    # HEADER ANALYSIS
    # --------------------------------------------------------

    def _analyze_headers(
        self,
        headers: Mapping[str, Sequence[str]],
        *,
        inspection_status: str,
        page_url: str,
        source_method: str,
    ) -> list[dict[str, Any]]:

        records = self._header_records(
            headers,
            inspection_status=inspection_status,
            source_method=source_method,
        )

        if inspection_status not in {
            "available",
            "available_empty",
        }:

            self._add_diagnostic(
                "security_headers_unavailable",
                "warning",
                "HTTP response headers could not be inspected.",
                page_url=page_url,
            )

            return records

        https_page = is_https_url(
            page_url
        )

        for record in records:

            name = record["normalized_name"]

            value = record["value"]

            present = record["present"]

            if not present:

                if not self.config.check_missing_headers:
                    continue

                # HSTS is meaningful for HTTPS origins.
                # Do not report its absence on HTTP pages.

                if (
                    name == "strict-transport-security"
                    and (
                        not https_page
                        or not self.config.inspect_hsts
                    )
                ):
                    continue

                self._evaluate_missing_header(
                    name,
                    page_url=page_url,
                )

                continue

            if not self.config.inspect_header_values:
                continue

            # Inspect every supplied value, not just the first.
            for header_value in record["values"]:

                self._evaluate_header_value(
                    name,
                    header_value,
                    page_url=page_url,
                    headers=headers,
                )

        return records

    # --------------------------------------------------------
    # MISSING HEADER RULES
    # --------------------------------------------------------

    def _evaluate_missing_header(
        self,
        name: str,
        *,
        page_url: str,
    ) -> None:

        missing_policies = {
            "strict-transport-security": (
                "medium",
                "HSTS is not present on this HTTPS response.",
                "Configure an appropriate Strict-Transport-Security policy after confirming HTTPS coverage and subdomain readiness.",
            ),
            "content-security-policy": (
                "medium",
                "No enforcing Content-Security-Policy header was observed.",
                "Develop and deploy a tested Content Security Policy. Begin with report-only evaluation if necessary.",
            ),
            "x-frame-options": (
                "low",
                "X-Frame-Options was not observed.",
                "Use CSP frame-ancestors or an appropriate X-Frame-Options policy to control framing.",
            ),
            "x-content-type-options": (
                "low",
                "X-Content-Type-Options was not observed.",
                "Configure X-Content-Type-Options: nosniff where appropriate.",
            ),
            "referrer-policy": (
                "low",
                "Referrer-Policy was not observed.",
                "Configure a privacy-conscious Referrer-Policy such as strict-origin-when-cross-origin.",
            ),
            "permissions-policy": (
                "info",
                "Permissions-Policy was not observed.",
                "Review whether Permissions-Policy restrictions are appropriate for the browser features used by the site.",
            ),
            "cross-origin-opener-policy": (
                "info",
                "Cross-Origin-Opener-Policy was not observed.",
                "Review whether cross-origin opener isolation is needed.",
            ),
            "cross-origin-embedder-policy": (
                "info",
                "Cross-Origin-Embedder-Policy was not observed.",
                "Review whether cross-origin embedder isolation is required by the application.",
            ),
            "cross-origin-resource-policy": (
                "info",
                "Cross-Origin-Resource-Policy was not observed.",
                "Review whether resource-level cross-origin restrictions are appropriate.",
            ),
            "origin-agent-cluster": (
                "info",
                "Origin-Agent-Cluster was not observed.",
                "Evaluate origin-keyed agent cluster behavior if relevant to the application.",
            ),
            "x-permitted-cross-domain-policies": (
                "info",
                "Legacy cross-domain policy header was not observed.",
                "Review legacy plugin support and configure restrictions if relevant.",
            ),
        }

        if name not in missing_policies:
            return

        severity, message, recommendation = (
            missing_policies[name]
        )

        self._add_finding(
            category="security_header",
            rule_id=f"missing_{name.replace('-', '_')}",
            title=f"Missing {name}",
            severity=severity,
            confidence="high",
            message=message,
            evidence={
                "header": name,
                "observed": False,
                "page_url": page_url,
                "inspection_status": "available",
            },
            recommendation=recommendation,
            source_method="http_response_headers",
        )

    # --------------------------------------------------------
    # HEADER VALUE RULES
    # --------------------------------------------------------

    def _evaluate_header_value(
        self,
        name: str,
        value: str,
        *,
        page_url: str,
        headers: Mapping[str, Sequence[str]],
    ) -> None:

        normalized = value.strip().casefold()

        evidence = {
            "header": name,
            "value": value,
            "page_url": page_url,
        }

        if name == "strict-transport-security":

            if not self.config.inspect_hsts:
                return

            if not is_https_url(page_url):
                return

            max_age_match = re.search(
                r"(?:^|;)\s*max-age\s*=\s*(\d+)",
                value,
                re.IGNORECASE,
            )

            if not max_age_match:

                self._add_finding(
                    category="security_header",
                    rule_id="hsts_missing_max_age",
                    title="HSTS max-age is missing or invalid",
                    severity="medium",
                    confidence="high",
                    message="The HSTS header does not contain a valid max-age directive.",
                    evidence=evidence,
                    recommendation="Set a deliberate HSTS max-age after verifying HTTPS readiness.",
                    source_method="http_response_headers",
                )

                return

            max_age = int(
                max_age_match.group(1)
            )

            if max_age == 0:

                self._add_finding(
                    category="security_header",
                    rule_id="hsts_disabled",
                    title="HSTS is explicitly disabled",
                    severity="medium",
                    confidence="high",
                    message="The HSTS max-age is zero.",
                    evidence={
                        **evidence,
                        "max_age": max_age,
                    },
                    recommendation="Review whether disabling HSTS is intentional.",
                    source_method="http_response_headers",
                )

            elif max_age < 15_552_000:

                self._add_finding(
                    category="security_header",
                    rule_id="hsts_short_max_age",
                    title="HSTS duration is relatively short",
                    severity="low",
                    confidence="high",
                    message="The HSTS max-age is shorter than approximately six months.",
                    evidence={
                        **evidence,
                        "max_age": max_age,
                    },
                    recommendation="Review whether a longer HSTS duration is appropriate after confirming HTTPS readiness.",
                    source_method="http_response_headers",
                )

            directives = {
                item.strip().casefold()
                for item in value.split(";")
                if item.strip()
            }

            if (
                "includesubdomains" not in directives
            ):

                self._add_finding(
                    category="security_header",
                    rule_id="hsts_no_include_subdomains",
                    title="HSTS does not include subdomains",
                    severity="info",
                    confidence="high",
                    message="The HSTS policy does not include includeSubDomains.",
                    evidence=evidence,
                    recommendation="Consider includeSubDomains only after verifying every affected subdomain supports HTTPS.",
                    source_method="http_response_headers",
                )

        elif name == "content-security-policy":

            if not self.config.inspect_csp:
                return

            for issue in inspect_csp(value):

                self._add_finding(
                    category="content_security",
                    rule_id=issue["code"],
                    title=issue["code"].replace(
                        "_",
                        " ",
                    ).title(),
                    severity=issue["severity"],
                    confidence="medium",
                    message=issue["message"],
                    evidence={
                        **evidence,
                        **{
                            key: item
                            for key, item in issue.items()
                            if key not in {
                                "code",
                                "severity",
                                "message",
                            }
                        },
                    },
                    recommendation="Review and strengthen the CSP directives without breaking required site functionality.",
                    source_method="http_response_headers",
                    manual_review_required=True,
                )

        elif name == "x-frame-options":

            if normalized not in {
                "deny",
                "sameorigin",
            }:

                self._add_finding(
                    category="security_header",
                    rule_id="x_frame_options_invalid",
                    title="X-Frame-Options has an unrecognized value",
                    severity="low",
                    confidence="high",
                    message="The X-Frame-Options value is not DENY or SAMEORIGIN.",
                    evidence=evidence,
                    recommendation="Use a supported value or configure CSP frame-ancestors.",
                    source_method="http_response_headers",
                )

        elif name == "x-content-type-options":

            if normalized != "nosniff":

                self._add_finding(
                    category="security_header",
                    rule_id="x_content_type_options_invalid",
                    title="X-Content-Type-Options is not nosniff",
                    severity="low",
                    confidence="high",
                    message="The header is present but does not contain the expected nosniff value.",
                    evidence=evidence,
                    recommendation="Configure X-Content-Type-Options: nosniff.",
                    source_method="http_response_headers",
                )

        elif name == "referrer-policy":

            tokens = [
                item.strip().casefold()
                for item in value.split(",")
                if item.strip()
            ]

            if (
                not tokens
                or any(
                    item not in DEFAULT_REFERRER_POLICIES
                    for item in tokens
                )
            ):

                self._add_finding(
                    category="security_header",
                    rule_id="referrer_policy_unrecognized",
                    title="Referrer-Policy value requires review",
                    severity="low",
                    confidence="medium",
                    message="The Referrer-Policy value contains an unrecognized token.",
                    evidence=evidence,
                    recommendation="Use a supported Referrer-Policy directive.",
                    source_method="http_response_headers",
                )

            elif tokens[-1] == "unsafe-url":

                self._add_finding(
                    category="privacy",
                    rule_id="referrer_policy_unsafe_url",
                    title="Referrer-Policy permits full referrer URLs",
                    severity="medium",
                    confidence="high",
                    message="The final Referrer-Policy token is unsafe-url.",
                    evidence=evidence,
                    recommendation="Consider strict-origin-when-cross-origin or a more restrictive policy.",
                    source_method="http_response_headers",
                )

        elif name == "permissions-policy":

            if not value.strip():

                self._add_finding(
                    category="security_header",
                    rule_id="permissions_policy_empty",
                    title="Permissions-Policy is empty",
                    severity="info",
                    confidence="high",
                    message="The Permissions-Policy header is present but empty.",
                    evidence=evidence,
                    recommendation="Configure explicit restrictions for browser features where appropriate.",
                    source_method="http_response_headers",
                )

    # --------------------------------------------------------
    # CSP REPORT-ONLY
    # --------------------------------------------------------

    def _inspect_report_only_csp(
        self,
        headers: Mapping[str, Sequence[str]],
        *,
        page_url: str,
    ) -> None:

        values = headers.get(
            "content-security-policy-report-only",
            [],
        )

        if not values:
            return

        self._add_finding(
            category="content_security",
            rule_id="csp_report_only_not_enforcing",
            title="CSP is present in report-only mode",
            severity="info",
            confidence="high",
            message=(
                "A Content-Security-Policy-Report-Only header was observed. "
                "It reports policy violations but does not enforce the policy."
            ),
            evidence={
                "header": "content-security-policy-report-only",
                "values": list(values),
                "page_url": page_url,
            },
            recommendation="Review reports and deploy an enforcing CSP when the policy is ready.",
            source_method="http_response_headers",
        )

    # --------------------------------------------------------
    # COOKIE NORMALIZATION
    # --------------------------------------------------------

    def _normalize_cookie(
        self,
        raw_cookie: Any,
        *,
        page_url: str,
        source_method: str,
    ) -> dict[str, Any] | None:

        raw = safe_mapping(
            raw_cookie
        )

        if not raw:
            return None

        name = normalize_text(
            raw.get("name")
        )

        if not name:
            self._add_diagnostic(
                "cookie_missing_name",
                "warning",
                "A cookie record did not contain a name.",
                page_url=page_url,
            )

            return None

        secure = parse_boolean(
            get_value(
                raw,
                "secure",
            )
        )

        http_only = parse_boolean(
            get_value(
                raw,
                "httpOnly",
                "httponly",
                "http_only",
            )
        )

        raw_same_site = normalize_text(
            get_value(
                raw,
                "sameSite",
                "samesite",
                "same_site",
            )
        )

        same_site = (
            raw_same_site.casefold()
            if raw_same_site
            else None
        )

        if same_site == "unspecified":
            same_site = None

        expires_value = get_value(
            raw,
            "expires",
        )

        expires = None

        if expires_value not in (
            None,
            "",
            -1,
            0,
        ):

            if isinstance(
                expires_value,
                (int, float),
            ):

                try:

                    expires = datetime.fromtimestamp(
                        expires_value,
                        tz=timezone.utc,
                    ).isoformat()

                except (
                    ValueError,
                    OverflowError,
                    OSError,
                ):
                    expires = str(
                        expires_value
                    )

            else:

                expires = str(
                    expires_value
                )

        max_age = get_value(
            raw,
            "max-age",
            "maxAge",
            "max_age",
        )

        if max_age is not None:

            try:
                max_age = int(max_age)

            except (
                ValueError,
                TypeError,
            ):
                max_age = None

        partitioned = parse_boolean(
            raw.get("partitioned")
        )

        host_only = parse_boolean(
            raw.get("hostOnly")
        )

        if host_only is None:
            host_only = not bool(
                raw.get("domain")
            )

        priority = normalize_text(
            raw.get("priority")
        ).casefold() or None

        prefix = None

        if name.startswith("__Host-"):
            prefix = "__Host-"

        elif name.startswith("__Secure-"):
            prefix = "__Secure-"

        cookie_value = None

        if self.config.include_cookie_values:

            cookie_value = truncate(
                raw.get("value"),
                self.config.max_value_length,
            )

        issues = []

        is_https = is_https_url(
            page_url
        )

        if (
            is_https
            and secure is False
        ):

            issues.append(
                "secure_missing"
            )

        if (
            is_https
            and http_only is False
        ):

            issues.append(
                "httponly_missing"
            )

        if same_site == "none" and secure is False:

            issues.append(
                "samesite_none_without_secure"
            )

        if (
            same_site
            and same_site not in {
                "strict",
                "lax",
                "none",
            }
        ):

            issues.append(
                "samesite_unrecognized"
            )

        # ----------------------------------------------------
        # COOKIE PREFIX VALIDATION
        # ----------------------------------------------------

        if self.config.check_cookie_prefixes:

            if (
                prefix == "__Secure-"
                and secure is not True
            ):

                issues.append(
                    "secure_prefix_without_secure"
                )

            if prefix == "__Host-":

                if secure is not True:
                    issues.append(
                        "host_prefix_without_secure"
                    )

                if raw.get("path") != "/":
                    issues.append(
                        "host_prefix_invalid_path"
                    )

                if raw.get("domain"):
                    issues.append(
                        "host_prefix_has_domain"
                    )

        return CookieRecord(
            name=name,
            value=cookie_value,
            domain=normalize_text(
                raw.get("domain")
            ) or None,
            path=normalize_text(
                raw.get("path")
            ) or None,
            secure=secure,
            http_only=http_only,
            same_site=same_site,
            expires=expires,
            max_age=max_age,
            partitioned=partitioned,
            priority=priority,
            host_only=host_only,
            prefix=prefix,
            source_method=source_method,
            inspection_status="available",
            issues=issues,
        ).to_dict()

    # --------------------------------------------------------
    # COOKIE FINDINGS
    # --------------------------------------------------------

    def _analyze_cookies(
        self,
        cookies: Any,
        *,
        page_url: str,
        cookie_source: str,
        cookie_inspection_status: str,
    ) -> list[dict[str, Any]]:

        if not self.config.inspect_cookies:
            return []

        if cookie_inspection_status not in {
            "available",
            "available_empty",
        }:

            self._add_diagnostic(
                "cookies_unavailable",
                "warning",
                "Cookie attributes could not be inspected.",
                page_url=page_url,
            )

            return []

        records = []

        if isinstance(cookies, Mapping):

            raw_cookies = [
                cookies
            ]

        else:

            raw_cookies = safe_list(
                cookies
            )

        if len(raw_cookies) > self.config.max_cookies:

            self._add_diagnostic(
                "cookie_limit_exceeded",
                "warning",
                "Cookie input exceeded the configured maximum.",
                page_url=page_url,
                evidence={
                    "observed": len(raw_cookies),
                    "maximum": self.config.max_cookies,
                },
            )

            raw_cookies = raw_cookies[
                :self.config.max_cookies
            ]

        for raw_cookie in raw_cookies:

            if isinstance(raw_cookie, str):

                parsed = parse_set_cookie_header(
                    raw_cookie
                )

                if parsed is None:

                    self._add_diagnostic(
                        "cookie_parse_error",
                        "warning",
                        "A Set-Cookie header could not be parsed.",
                        page_url=page_url,
                    )

                    continue

                raw_cookie = parsed

            record = self._normalize_cookie(
                raw_cookie,
                page_url=page_url,
                source_method=cookie_source,
            )

            if record is None:
                continue

            records.append(
                record
            )

            self._evaluate_cookie(
                record,
                page_url=page_url,
            )

        return records

    # --------------------------------------------------------
    # COOKIE RULES
    # --------------------------------------------------------

    def _evaluate_cookie(
        self,
        cookie: Mapping[str, Any],
        *,
        page_url: str,
    ) -> None:

        name = cookie["name"]

        evidence = {
            "cookie_name": name,
            "domain": cookie["domain"],
            "path": cookie["path"],
            "secure": cookie["secure"],
            "http_only": cookie["http_only"],
            "same_site": cookie["same_site"],
            "expires": cookie["expires"],
            "max_age": cookie["max_age"],
            "prefix": cookie["prefix"],
            "page_url": page_url,
            "source_method": cookie["source_method"],
        }

        if cookie["secure"] is False and is_https_url(page_url):

            self._add_finding(
                category="cookie_security",
                rule_id="cookie_missing_secure",
                title=f"Cookie {name} lacks Secure",
                severity="medium",
                confidence="high",
                message="The cookie was observed without the Secure attribute on an HTTPS page.",
                evidence=evidence,
                recommendation="Set the Secure attribute for cookies intended to be transmitted only over HTTPS.",
                source_method=cookie["source_method"],
            )

        if cookie["http_only"] is False and is_https_url(page_url):

            self._add_finding(
                category="cookie_security",
                rule_id="cookie_missing_httponly",
                title=f"Cookie {name} lacks HttpOnly",
                severity="low",
                confidence="high",
                message="The cookie is accessible to client-side scripts.",
                evidence=evidence,
                recommendation="Use HttpOnly for session or other sensitive cookies that do not need JavaScript access.",
                source_method=cookie["source_method"],
            )

        if cookie["same_site"] == "none" and cookie["secure"] is not True:

            self._add_finding(
                category="cookie_security",
                rule_id="cookie_samesite_none_without_secure",
                title=f"Cookie {name} uses SameSite=None without Secure",
                severity="high",
                confidence="high",
                message="SameSite=None cookies require Secure in modern browser behavior.",
                evidence=evidence,
                recommendation="Set Secure when using SameSite=None and verify the intended cross-site behavior.",
                source_method=cookie["source_method"],
            )

        if "samesite_unrecognized" in cookie["issues"]:

            self._add_finding(
                category="cookie_security",
                rule_id="cookie_samesite_unrecognized",
                title=f"Cookie {name} has an unrecognized SameSite value",
                severity="low",
                confidence="high",
                message="The cookie SameSite value is not Strict, Lax or None.",
                evidence=evidence,
                recommendation="Use a supported SameSite value and verify the desired cross-site behavior.",
                source_method=cookie["source_method"],
            )

        if "secure_prefix_without_secure" in cookie["issues"]:

            self._add_finding(
                category="cookie_security",
                rule_id="cookie_secure_prefix_invalid",
                title=f"Cookie {name} violates its Secure prefix requirement",
                severity="medium",
                confidence="high",
                message="A __Secure- cookie must be set with the Secure attribute.",
                evidence=evidence,
                recommendation="Set the Secure attribute or remove the misleading prefix.",
                source_method=cookie["source_method"],
            )

        if prefix := cookie["prefix"]:

            if prefix == "__Host-" and any(
                issue in cookie["issues"]
                for issue in (
                    "host_prefix_without_secure",
                    "host_prefix_invalid_path",
                    "host_prefix_has_domain",
                )
            ):

                self._add_finding(
                    category="cookie_security",
                    rule_id="cookie_host_prefix_invalid",
                    title=f"Cookie {name} violates __Host- requirements",
                    severity="medium",
                    confidence="high",
                    message="The __Host- cookie does not satisfy its required Secure, Path=/ and no-Domain attributes.",
                    evidence={
                        **evidence,
                        "issues": cookie["issues"],
                    },
                    recommendation="Set Secure, Path=/ and omit the Domain attribute for __Host- cookies.",
                    source_method=cookie["source_method"],
                )

        if self.config.check_cookie_expiry:

            if cookie["max_age"] is not None and cookie["max_age"] < 0:

                self._add_finding(
                    category="cookie_security",
                    rule_id="cookie_negative_max_age",
                    title=f"Cookie {name} has negative Max-Age",
                    severity="info",
                    confidence="high",
                    message="The cookie has a negative Max-Age and may be intended for deletion.",
                    evidence=evidence,
                    recommendation="Verify that the cookie deletion behavior is intentional.",
                    source_method=cookie["source_method"],
                )

            expiry = parse_cookie_expiry(
                cookie["expires"]
            )

            if expiry and expiry < datetime.now(
                timezone.utc
            ):

                self._add_finding(
                    category="cookie_security",
                    rule_id="cookie_expired",
                    title=f"Cookie {name} is expired",
                    severity="info",
                    confidence="high",
                    message="The observed cookie expiry is in the past.",
                    evidence=evidence,
                    recommendation="Verify that the expired cookie is intentionally retained or remove stale cookie configuration.",
                    source_method=cookie["source_method"],
                )

    # --------------------------------------------------------
    # SET-COOKIE RESPONSE HEADER EXTRACTION
    # --------------------------------------------------------

    def _extract_set_cookie_records(
        self,
        headers: Mapping[str, Sequence[str]],
    ) -> list[dict[str, Any]]:

        records = []

        for value in headers.get(
            "set-cookie",
            [],
        ):

            parsed = parse_set_cookie_header(
                value
            )

            if parsed is not None:

                records.append(
                    parsed
                )

            else:

                self._add_diagnostic(
                    "set_cookie_parse_error",
                    "warning",
                    "A Set-Cookie response header could not be parsed.",
                )

        return records

    # --------------------------------------------------------
    # RESOURCE CLASSIFICATION
    # --------------------------------------------------------

    @staticmethod
    def _normalize_resource_type(
        value: Any,
    ) -> str:

        result = normalize_text(
            value
        ).casefold()

        return RESOURCE_TYPE_ALIASES.get(
            result,
            result or "unknown",
        )

    def _normalize_resource(
        self,
        resource: Any,
        *,
        page_url: str,
        default_source: str,
    ) -> dict[str, Any] | None:

        raw = safe_mapping(
            resource
        )

        raw_url = get_value(
            raw,
            "resource_url",
            "url",
            "src",
            "href",
            "request_url",
        )

        raw_url = normalize_text(
            raw_url
        )

        if not raw_url:
            return None

        resolved_url = urljoin(
            page_url,
            raw_url,
        )

        parsed = safe_urlsplit(
            resolved_url
        )

        scheme = parsed.scheme.casefold()

        resource_type = self._normalize_resource_type(
            get_value(
                raw,
                "resource_type",
                "type",
                "kind",
                "initiator_type",
            )
        )

        page_is_https = is_https_url(
            page_url
        )

        resource_is_http = scheme == "http"

        resource_is_ws = scheme == "ws"

        resource_is_insecure = (
            resource_is_http
            or resource_is_ws
        )

        mixed_content = (
            page_is_https
            and resource_is_insecure
        )

        if mixed_content:

            if resource_type in ACTIVE_RESOURCE_TYPES:

                classification = "active_mixed_content"

            elif resource_type in PASSIVE_RESOURCE_TYPES:

                classification = "passive_mixed_content"

            else:

                classification = "mixed_content_type_unknown"

        elif resource_is_insecure:

            classification = "insecure_resource"

        elif scheme in {
            "https",
            "wss",
        }:

            classification = "secure_scheme"

        elif scheme in {
            "data",
            "blob",
            "about",
        }:

            classification = "non_network_scheme"

        else:

            classification = "unknown_scheme"

        status_code = get_value(
            raw,
            "status_code",
            "status",
            "response_status",
        )

        if isinstance(status_code, bool):
            status_code = None

        try:

            if status_code is not None:
                status_code = int(status_code)

        except (
            ValueError,
            TypeError,
        ):
            status_code = None

        initiator = normalize_text(
            get_value(
                raw,
                "initiator",
                "initiator_url",
                "source_url",
            )
        ) or None

        final_url = normalize_text(
            get_value(
                raw,
                "redirect_final_url",
                "final_url",
            )
        ) or None

        source_method = normalize_text(
            get_value(
                raw,
                "source_method",
                "source",
                default=default_source,
            )
        )

        return ResourceSecurityRecord(
            resource_url=raw_url,
            normalized_url=resolved_url,
            resource_type=resource_type,
            page_url=page_url,
            scheme=scheme,
            is_mixed_content=mixed_content,
            is_insecure=resource_is_insecure,
            classification=classification,
            status_code=status_code,
            source_method=source_method,
            initiator=initiator,
            redirect_final_url=final_url,
        ).to_dict()

    # --------------------------------------------------------
    # RESOURCE FINDINGS
    # --------------------------------------------------------

    def _analyze_resources(
        self,
        resources: Any,
        *,
        page_url: str,
        resource_source: str,
        resource_inspection_status: str,
    ) -> list[dict[str, Any]]:

        if not self.config.inspect_mixed_content:
            return []

        if resource_inspection_status not in {
            "available",
            "available_empty",
        }:

            self._add_diagnostic(
                "resources_unavailable",
                "warning",
                "Resource observations could not be inspected.",
                page_url=page_url,
            )

            return []

        if isinstance(resources, Mapping):

            raw_resources = [
                resources
            ]

        else:

            raw_resources = safe_list(
                resources
            )

        if len(raw_resources) > self.config.max_resources:

            self._add_diagnostic(
                "resource_limit_exceeded",
                "warning",
                "Resource observations exceeded the configured maximum.",
                page_url=page_url,
                evidence={
                    "observed": len(raw_resources),
                    "maximum": self.config.max_resources,
                },
            )

            raw_resources = raw_resources[
                :self.config.max_resources
            ]

        records = []

        seen = set()

        for raw_resource in raw_resources:

            try:

                record = self._normalize_resource(
                    raw_resource,
                    page_url=page_url,
                    default_source=resource_source,
                )

            except Exception as exc:

                self._add_diagnostic(
                    "resource_normalization_error",
                    "warning",
                    "A resource could not be normalized.",
                    page_url=page_url,
                    evidence={
                        "error": str(exc),
                    },
                )

                continue

            if record is None:
                continue

            # Deduplicate only identical resource URL/type
            # pairs within this page. Keep the first observation.

            identity = (
                record["normalized_url"],
                record["resource_type"],
            )

            if identity in seen:
                continue

            seen.add(identity)

            records.append(
                record
            )

            # ------------------------------------------------
            # EXTERNAL RESOURCE FILTER
            # ------------------------------------------------

            page_host = safe_urlsplit(
                page_url
            ).hostname

            resource_host = safe_urlsplit(
                record["normalized_url"]
            ).hostname

            is_external = (
                page_host is not None
                and resource_host is not None
                and page_host.casefold()
                != resource_host.casefold()
            )

            if (
                is_external
                and not self.config.check_external_resources
            ):
                continue

            if record["is_mixed_content"]:

                active = (
                    record["classification"]
                    == "active_mixed_content"
                )

                if active:

                    severity = "high"

                    title = "Active mixed content detected"

                    recommendation = (
                        "Serve the resource over HTTPS and verify that its redirects also remain secure."
                    )

                elif (
                    record["classification"]
                    == "passive_mixed_content"
                ):

                    severity = "medium"

                    title = "Passive mixed content detected"

                    recommendation = (
                        "Serve the resource over HTTPS and verify the final redirect destination."
                    )

                else:

                    severity = "medium"

                    title = "Mixed content with unknown resource type"

                    recommendation = (
                        "Identify the resource type and migrate the resource to HTTPS."
                    )

                self._add_finding(
                    category="mixed_content",
                    rule_id=record["classification"],
                    title=title,
                    severity=severity,
                    confidence="high",
                    message=(
                        "An insecure resource URL was observed on an HTTPS page."
                    ),
                    evidence={
                        "page_url": page_url,
                        "resource_url": record["resource_url"],
                        "normalized_url": record["normalized_url"],
                        "resource_type": record["resource_type"],
                        "scheme": record["scheme"],
                        "status_code": record["status_code"],
                        "redirect_final_url": record["redirect_final_url"],
                        "source_method": record["source_method"],
                    },
                    recommendation=recommendation,
                    source_method=record["source_method"],
                )

            elif record["is_insecure"]:

                self._add_finding(
                    category="insecure_resource",
                    rule_id="insecure_resource_scheme",
                    title="Insecure resource scheme detected",
                    severity="low",
                    confidence="high",
                    message=(
                        "An HTTP or unencrypted WebSocket resource was observed."
                    ),
                    evidence={
                        "page_url": page_url,
                        "resource_url": record["resource_url"],
                        "resource_type": record["resource_type"],
                        "scheme": record["scheme"],
                    },
                    recommendation="Use HTTPS or WSS for network resources wherever supported.",
                    source_method=record["source_method"],
                )

        return records

    # --------------------------------------------------------
    # SUMMARY
    # --------------------------------------------------------

    def _summarize(
        self,
        *,
        headers: Sequence[Mapping[str, Any]],
        cookies: Sequence[Mapping[str, Any]],
        resources: Sequence[Mapping[str, Any]],
        findings: Sequence[Mapping[str, Any]],
    ) -> dict[str, Any]:

        severity_counts = Counter(
            item["severity"]
            for item in findings
        )

        category_counts = Counter(
            item["category"]
            for item in findings
        )

        # ----------------------------------------------------
        # SECURITY HEADER COVERAGE
        # ----------------------------------------------------

        inspected_headers = [
            item
            for item in headers
            if item.get("inspection_status") in {
                "available",
                "available_empty",
            }
        ]

        header_present = sum(
            bool(item["present"])
            for item in inspected_headers
        )

        header_missing = sum(
            not bool(item["present"])
            for item in inspected_headers
        )

        cookie_issues = sum(
            len(item["issues"])
            for item in cookies
        )

        mixed_content = sum(
            bool(item["is_mixed_content"])
            for item in resources
        )

        insecure_resources = sum(
            bool(item["is_insecure"])
            for item in resources
        )

        return {
            "security_headers_checked": len(inspected_headers),
            "security_headers_present": header_present,
            "security_headers_missing": header_missing,
            "cookies_observed": len(cookies),
            "cookies_with_issues": sum(
                bool(item["issues"])
                for item in cookies
            ),
            "cookie_issue_count": cookie_issues,
            "resources_observed": len(resources),
            "mixed_content_resources": mixed_content,
            "insecure_resources": insecure_resources,
            "total_findings": len(findings),
            "critical_findings": severity_counts["critical"],
            "high_findings": severity_counts["high"],
            "medium_findings": severity_counts["medium"],
            "low_findings": severity_counts["low"],
            "info_findings": severity_counts["info"],
            "unknown_severity_findings": severity_counts["unknown"],
            "findings_by_category": dict(category_counts),
            "findings_by_severity": dict(severity_counts),
            "security_score": None,
            "penetration_test_status": "not_performed",
        }

    # --------------------------------------------------------
    # PAGE ANALYSIS
    # --------------------------------------------------------

    def analyze_page(
        self,
        *,
        page_url: str,
        response_headers: Any = None,
        cookies: Any = None,
        resources: Any = None,
        page_id: str | None = None,
        final_url: str | None = None,
        cookie_source: str | None = None,
        resource_source: str | None = None,
        header_source: str = "http_response_headers",
        cookie_inspection_status: str | None = None,
        resource_inspection_status: str | None = None,
        measurement_context: Mapping[str, Any] | None = None,
    ) -> SecurityPageResult:
        """
        Analyze security observations for one page.

        Missing input and an explicitly empty input are different:

        None:
            Data was not supplied.

        {} or []:
            Data was supplied and contained no observations.

        Explicit inspection status may override this distinction.
        """

        self._reset()

        normalized_url = normalize_url(
            page_url
        )

        if not normalized_url:

            self._add_diagnostic(
                "invalid_security_page_url",
                "error",
                "The supplied page URL is not a valid HTTP/HTTPS URL.",
            )

            return self._empty_page_result(
                page_url=str(page_url or ""),
                page_id=page_id,
                status="invalid_url",
            )

        if not self.config.enabled:

            return self._empty_page_result(
                page_url=normalized_url,
                page_id=page_id,
                status="disabled",
            )

        normalized_final_url = (
            normalize_url(final_url)
            if final_url
            else None
        )

        # ----------------------------------------------------
        # HEADER INSPECTION STATUS
        # ----------------------------------------------------

        # Always initialize headers so they are available
        # throughout the page analysis, even when no HTTP
        # response headers were supplied.

        normalized_headers: dict[str, list[str]] = {}

        if response_headers is None:

            header_status = "unavailable"

        else:

            normalized_headers, detected_status = normalize_headers(
                response_headers
            )

            header_status = detected_status

        if header_source == "":

            header_source = "unknown"

        if header_inspection_override := (
            measurement_context.get("header_inspection_status")
            if isinstance(measurement_context, Mapping)
            else None
        ):

            header_status = str(
                header_inspection_override
            )

        if header_status not in {
            "available",
            "available_empty",
            "unavailable",
            "invalid",
        }:

            header_status = "unavailable"

        if (
            response_headers is not None
            and not normalized_headers
            and header_status == "available"
        ):

            header_status = "available_empty"

        if (
            response_headers is not None
            and not normalized_headers
            and header_status == "invalid"
        ):

            self._add_diagnostic(
                "security_headers_invalid",
                "warning",
                "Response headers were supplied but could not be normalized.",
                page_url=normalized_url,
            )

        # ----------------------------------------------------
        # COOKIE INSPECTION STATUS
        # ----------------------------------------------------

        if cookie_inspection_status is None:

            if cookies is not None:

                cookie_inspection_status = "available"

            elif (
                "set-cookie" in normalized_headers
            ):

                cookie_inspection_status = "available"

            elif header_status in {
                "available",
                "available_empty",
            }:

                cookie_inspection_status = "available_empty"

            else:

                cookie_inspection_status = "unavailable"

        if cookie_source is None:

            if cookies is not None:
                cookie_source = "browser_cookie_store"

            else:
                cookie_source = "set-cookie"

        raw_cookies = cookies

        if (
            raw_cookies is None
            and cookie_inspection_status == "available"
        ):

            raw_cookies = self._extract_set_cookie_records(
                normalized_headers
            )

        # ----------------------------------------------------
        # RESOURCE INSPECTION STATUS
        # ----------------------------------------------------

        if resource_inspection_status is None:

            if resources is not None:
                resource_inspection_status = "available"

            else:
                resource_inspection_status = "unavailable"

        if resource_source is None:

            resource_source = "extracted_resource_records"

        # ----------------------------------------------------
        # HEADER ANALYSIS
        # ----------------------------------------------------

        header_records = self._analyze_headers(
            normalized_headers,
            inspection_status=header_status,
            page_url=normalized_url,
            source_method=header_source,
        )

        self._inspect_report_only_csp(
            normalized_headers,
            page_url=normalized_url,
        )

        # ----------------------------------------------------
        # COOKIE ANALYSIS
        # ----------------------------------------------------

        cookie_records = self._analyze_cookies(
            raw_cookies,
            page_url=normalized_url,
            cookie_source=cookie_source,
            cookie_inspection_status=cookie_inspection_status,
        )

        # ----------------------------------------------------
        # RESOURCE ANALYSIS
        # ----------------------------------------------------

        resource_records = self._analyze_resources(
            resources,
            page_url=normalized_url,
            resource_source=resource_source,
            resource_inspection_status=resource_inspection_status,
        )

        # ----------------------------------------------------
        # OPTIONAL RAW HEADER DATA
        # ----------------------------------------------------

        if self.config.include_raw_headers:

            raw_header_records = []

            for name, values in normalized_headers.items():

                if any(
                    fragment in name
                    for fragment in SENSITIVE_HEADER_FRAGMENTS
                ):
                    continue

                raw_header_records.append({
                    "name": name,
                    "values": values,
                })

            context = {
                **dict(
                    measurement_context or {}
                ),
                "raw_headers": raw_header_records,
            }

        else:

            context = dict(
                measurement_context or {}
            )

        # ----------------------------------------------------
        # FINDINGS AND SUMMARY
        # ----------------------------------------------------

        findings = [
            item.to_dict()
            for item in self._findings
        ]

        summary = self._summarize(
            headers=header_records,
            cookies=cookie_records,
            resources=resource_records,
            findings=findings,
        )

        limitations = [
            "This is a passive security configuration review, not a penetration test.",
            "Missing or unavailable observations are not proof that a control is absent.",
            "Cookie observations may represent response Set-Cookie headers or a browser cookie store; these are different evidence sources.",
            "A resource URL does not prove that a browser successfully loaded or blocked the resource.",
            "TLS certificate, protocol and cipher analysis is not performed by this page-level module.",
            "Security header suitability depends on application behavior and deployment context.",
        ]

        if header_status not in {
            "available",
            "available_empty",
        }:

            limitations.append(
                "HTTP response headers were unavailable; missing-header findings were not inferred."
            )

        if cookie_inspection_status == "unavailable":

            limitations.append(
                "Cookie attributes could not be inspected."
            )

        if resource_inspection_status == "unavailable":

            limitations.append(
                "Resource observations were unavailable; mixed-content coverage is incomplete."
            )

        # ----------------------------------------------------
        # SECURITY INSPECTION COMPLETION STATUS
        # ----------------------------------------------------

        inspection_statuses = [
            header_status,
        ]

        if self.config.inspect_cookies:

            inspection_statuses.append(
                cookie_inspection_status
            )

        if self.config.inspect_mixed_content:

            inspection_statuses.append(
                resource_inspection_status
            )

        available_statuses = {
            "available",
            "available_empty",
        }

        available_count = sum(
            status in available_statuses
            for status in inspection_statuses
        )

        if available_count == 0:

            page_status = "unavailable"

        elif available_count < len(inspection_statuses):

            page_status = "partial"

        else:

            page_status = "completed"


        return SecurityPageResult(
            page_id=(
                str(page_id)
                if page_id is not None
                else None
            ),
            url=normalized_url,
            final_url=normalized_final_url,
            status=page_status,
            headers=header_records,
            cookies=cookie_records,
            resources=resource_records,
            findings=findings,
            summary=summary,
            diagnostics=[
                item.to_dict()
                for item in self._diagnostics
            ],
            measurement_context=json_compatible(
                context
            ),
            limitations=limitations,
        )

    # --------------------------------------------------------
    # EMPTY RESULT
    # --------------------------------------------------------

    def _empty_page_result(
        self,
        *,
        page_url: str,
        page_id: str | None,
        status: str,
    ) -> SecurityPageResult:

        return SecurityPageResult(
            page_id=(
                str(page_id)
                if page_id is not None
                else None
            ),
            url=page_url,
            final_url=None,
            status=status,
            headers=[],
            cookies=[],
            resources=[],
            findings=[],
            summary={
                "total_findings": 0,
                "security_score": None,
                "penetration_test_status": "not_performed",
                "inspection_completed": False,
            },
            diagnostics=[
                item.to_dict()
                for item in self._diagnostics
            ],
            measurement_context={},
            limitations=[
                "Security inspection did not complete.",
                "Zero findings must not be inferred from an unavailable result.",
            ],
        )

    # --------------------------------------------------------
    # MULTI-PAGE ANALYSIS
    # --------------------------------------------------------

    def analyze(
        self,
        pages: Iterable[Any],
    ) -> SecurityAnalysisResult:
        """
        Analyze security observations across multiple pages.

        Accepted page record:

        {
            "page_id": "page_001",
            "url": "https://example.com/",
            "final_url": "https://example.com/",
            "response_headers": {...},
            "cookies": [...],
            "resources": [...],
            "measurement_context": {...}
        }
        """

        self._reset()

        page_records = list(
            pages
        )

        total_pages = len(
            page_records
        )

        page_results = []

        aggregate_findings = []

        aggregate_diagnostics = []

        for record in page_records:

            url = get_value(
                record,
                "url",
                "requested_url",
                "normalized_url",
                default="",
            )

            page_id = get_value(
                record,
                "page_id",
                "id",
            )

            headers = get_value(
                record,
                "response_headers",
                "headers",
            )

            cookies = get_value(
                record,
                "cookies",
                "browser_cookies",
            )

            resources = get_value(
                record,
                "resources",
                "resource_records",
            )

            final_url = get_value(
                record,
                "final_url",
            )

            context = get_value(
                record,
                "measurement_context",
                "context",
                default={},
            )

            header_status = get_value(
                record,
                "header_inspection_status",
            )

            cookie_status = get_value(
                record,
                "cookie_inspection_status",
            )

            resource_status = get_value(
                record,
                "resource_inspection_status",
            )

            cookie_source = get_value(
                record,
                "cookie_source",
            )

            resource_source = get_value(
                record,
                "resource_source",
            )

            header_source = get_value(
                record,
                "header_source",
                default="http_response_headers",
            )

            try:

                result = self.analyze_page(
                    page_url=str(url or ""),
                    response_headers=headers,
                    cookies=cookies,
                    resources=resources,
                    page_id=(
                        str(page_id)
                        if page_id is not None
                        else None
                    ),
                    final_url=final_url,
                    cookie_source=cookie_source,
                    resource_source=resource_source,
                    header_source=header_source,
                    cookie_inspection_status=cookie_status,
                    resource_inspection_status=resource_status,
                    measurement_context=safe_mapping(
                        context
                    ),
                )

                page_data = result.to_dict()

                page_results.append(
                    page_data
                )

                aggregate_findings.extend(
                    page_data["findings"]
                )

                aggregate_diagnostics.extend(
                    page_data["diagnostics"]
                )

            except Exception as exc:

                LOGGER.exception(
                    "Security analysis failed for %s",
                    url,
                )

                diagnostic = SecurityDiagnostic(
                    code="security_page_analysis_failed",
                    severity="error",
                    message="Security analysis failed for this page.",
                    page_url=str(url or "") or None,
                    evidence={
                        "page_id": page_id,
                        "error": str(exc),
                    },
                ).to_dict()

                aggregate_diagnostics.append(
                    diagnostic
                )

                page_results.append(
                    self._empty_page_result(
                        page_url=str(url or ""),
                        page_id=(
                            str(page_id)
                            if page_id is not None
                            else None
                        ),
                        status="failed",
                    ).to_dict()
                )

        # ----------------------------------------------------
        # CRAWL-LEVEL SUMMARY
        # ----------------------------------------------------

        severity_counts = Counter(
            finding["severity"]
            for finding in aggregate_findings
        )

        category_counts = Counter(
            finding["category"]
            for finding in aggregate_findings
        )

        status_counts = Counter(
            page["status"]
            for page in page_results
        )

        aggregate_summary = {
            "successful_pages": status_counts["completed"],
            "partial_pages": status_counts["partial"],
            "unavailable_pages": status_counts["unavailable"],
            "failed_pages": status_counts["failed"],
            "invalid_pages": status_counts["invalid_url"],
            "disabled_pages": status_counts["disabled"],
            "total_findings": len(aggregate_findings),
            "critical_findings": severity_counts["critical"],
            "high_findings": severity_counts["high"],
            "medium_findings": severity_counts["medium"],
            "low_findings": severity_counts["low"],
            "info_findings": severity_counts["info"],
            "unknown_severity_findings": severity_counts["unknown"],
            "findings_by_category": dict(category_counts),
            "findings_by_severity": dict(severity_counts),
            "penetration_test_status": "not_performed",
            "security_score": None,
            "limitations": [
                "This report does not establish that a website is secure.",
                "This analysis does not perform active vulnerability exploitation.",
                "Missing observations must not be interpreted as secure configuration.",
                "TLS analysis requires a separate domain-level measurement.",
                "Findings should be reviewed in application and deployment context.",
            ],
        }

        return SecurityAnalysisResult(
            total_pages=total_pages,
            analyzed_pages=len(page_results),
            successful_pages=status_counts["completed"],
            failed_pages=(
                status_counts["failed"]
                + status_counts["invalid_url"]
            ),
            total_findings=len(
                aggregate_findings
            ),
            critical_findings=severity_counts["critical"],
            high_findings=severity_counts["high"],
            medium_findings=severity_counts["medium"],
            low_findings=severity_counts["low"],
            info_findings=severity_counts["info"],
            page_results=page_results,
            aggregate_summary=aggregate_summary,
            diagnostics=aggregate_diagnostics,
            configuration=self.config.to_dict(),
            generated_at=current_timestamp(),
        )


# ============================================================
# REPORTING HELPERS
# ============================================================

def summarize_security(
    result: SecurityAnalysisResult | Mapping[str, Any],
) -> dict[str, Any]:
    """Return a compact security summary."""

    if isinstance(
        result,
        SecurityAnalysisResult,
    ):

        data = result.to_dict()

    elif isinstance(
        result,
        Mapping,
    ):

        data = dict(result)

    else:

        raise TypeError(
            "Expected SecurityAnalysisResult or mapping."
        )

    summary = data.get(
        "aggregate_summary",
        {},
    )

    return {
        "total_pages": data.get(
            "total_pages",
            0,
        ),
        "analyzed_pages": data.get(
            "analyzed_pages",
            0,
        ),
        "successful_pages": data.get(
            "successful_pages",
            0,
        ),
        "failed_pages": data.get(
            "failed_pages",
            0,
        ),
        "total_findings": data.get(
            "total_findings",
            0,
        ),
        "critical_findings": data.get(
            "critical_findings",
            0,
        ),
        "high_findings": data.get(
            "high_findings",
            0,
        ),
        "medium_findings": data.get(
            "medium_findings",
            0,
        ),
        "low_findings": data.get(
            "low_findings",
            0,
        ),
        "info_findings": data.get(
            "info_findings",
            0,
        ),
        "penetration_test_status": summary.get(
            "penetration_test_status",
            "not_performed",
        ),
        "security_score": summary.get(
            "security_score"
        ),
    }


def get_page_security(
    result: SecurityAnalysisResult | Mapping[str, Any],
    url: str,
) -> dict[str, Any] | None:
    """Find one page security result by URL."""

    if isinstance(
        result,
        SecurityAnalysisResult,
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


def get_security_findings(
    result: SecurityAnalysisResult | Mapping[str, Any],
    *,
    severity: str | None = None,
    category: str | None = None,
) -> list[dict[str, Any]]:
    """Filter findings by severity and/or category."""

    if isinstance(
        result,
        SecurityAnalysisResult,
    ):

        data = result.to_dict()

    elif isinstance(
        result,
        Mapping,
    ):

        data = result

    else:

        return []

    requested_severity = (
        normalize_severity(severity)
        if severity
        else None
    )

    requested_category = (
        normalize_text(category).casefold()
        if category
        else None
    )

    matches = []

    for page in data.get(
        "page_results",
        [],
    ):

        for finding in page.get(
            "findings",
            [],
        ):

            if (
                requested_severity
                and finding["severity"] != requested_severity
            ):
                continue

            if (
                requested_category
                and finding["category"].casefold()
                != requested_category
            ):
                continue

            matches.append({
                "page_url": page.get("url"),
                "page_id": page.get("page_id"),
                "finding": finding,
            })

    return matches


def get_mixed_content_resources(
    result: SecurityAnalysisResult | Mapping[str, Any],
) -> list[dict[str, Any]]:
    """Return all observed mixed-content resources."""

    if isinstance(
        result,
        SecurityAnalysisResult,
    ):

        data = result.to_dict()

    elif isinstance(
        result,
        Mapping,
    ):

        data = result

    else:

        return []

    matches = []

    for page in data.get(
        "page_results",
        [],
    ):

        for resource in page.get(
            "resources",
            [],
        ):

            if resource.get(
                "is_mixed_content"
            ):

                matches.append({
                    "page_url": page.get("url"),
                    "resource": resource,
                })

    return matches


def get_cookie_security_issues(
    result: SecurityAnalysisResult | Mapping[str, Any],
) -> list[dict[str, Any]]:
    """Return cookies with one or more security issues."""

    if isinstance(
        result,
        SecurityAnalysisResult,
    ):

        data = result.to_dict()

    elif isinstance(
        result,
        Mapping,
    ):

        data = result

    else:

        return []

    matches = []

    for page in data.get(
        "page_results",
        [],
    ):

        for cookie in page.get(
            "cookies",
            [],
        ):

            if cookie.get(
                "issues"
            ):

                matches.append({
                    "page_url": page.get("url"),
                    "cookie": cookie,
                })

    return matches


# ============================================================
# CONVENIENCE API
# ============================================================

def analyze_security(
    pages: Iterable[Any],
    *,
    config: SecurityConfig | Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Analyze security observations and return a dictionary."""

    analyzer = SecurityAnalyzer(
        config=config
    )

    return analyzer.analyze(
        pages
    ).to_dict()


def analyze_page_security(
    page_url: str,
    *,
    response_headers: Any = None,
    cookies: Any = None,
    resources: Any = None,
    config: SecurityConfig | Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Analyze security observations for a single page."""

    analyzer = SecurityAnalyzer(
        config=config
    )

    return analyzer.analyze_page(
        page_url=page_url,
        response_headers=response_headers,
        cookies=cookies,
        resources=resources,
    ).to_dict()


# ============================================================
# PUBLIC EXPORTS
# ============================================================

__all__ = [
    "SECURITY_SCHEMA_VERSION",
    "SEVERITIES",
    "HEADER_POLICIES",
    "SecurityConfig",
    "SecurityDiagnostic",
    "SecurityFinding",
    "SecurityHeaderRecord",
    "CookieRecord",
    "ResourceSecurityRecord",
    "SecurityPageResult",
    "SecurityAnalysisResult",
    "SecurityAnalyzer",
    "normalize_headers",
    "parse_csp",
    "inspect_csp",
    "parse_set_cookie_header",
    "analyze_security",
    "analyze_page_security",
    "summarize_security",
    "get_page_security",
    "get_security_findings",
    "get_mixed_content_resources",
    "get_cookie_security_issues",
]
