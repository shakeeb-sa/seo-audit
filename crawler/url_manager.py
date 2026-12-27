
"""
SEO Auditor - URL Manager

Responsibilities:
- Normalize and resolve discovered URLs.
- Establish exact domain and optional subdomain scope.
- Apply configurable include/exclude rules.
- Apply configurable query parameter policies.
- Deduplicate URLs without losing meaningful page variants.
- Enforce configurable URL and crawl-depth limits.
- Detect common crawl traps.
- Track discovery sources and parent-page relationships.
- Maintain pending, accepted, rejected and visited URL states.
- Provide structured decisions and diagnostics.

Architecture:
- URL normalization belongs to utils.normalization.
- Input validation belongs to utils.validators.
- URL scheduling and concurrency belong to crawler.scheduler.
- robots.txt permissions belong to crawler.robots.
- URL discovery belongs to crawler.discovery.

This module does not perform HTTP requests or browser operations.

Python standard library only.
"""

from __future__ import annotations

import fnmatch
import re
import threading

from collections import Counter, defaultdict
from dataclasses import dataclass, field
from typing import Any, Iterable, Mapping
from urllib.parse import parse_qsl, urlsplit

from utils.normalization import (
    normalize_host,
    normalize_url,
    resolve_url,
)


# ============================================================
# CONSTANTS
# ============================================================

DEFAULT_MAX_URLS = 10_000

DEFAULT_MAX_DEPTH = 10

DEFAULT_MAX_URL_LENGTH = 16_384

DEFAULT_MAX_PATH_SEGMENTS = 30

DEFAULT_MAX_QUERY_PARAMETERS = 30

DEFAULT_MAX_PATH_QUERY_VARIANTS = 100

DEFAULT_MAX_REPEATED_SEGMENTS = 4

DEFAULT_MAX_PAGINATION_VARIANTS = 100

DEFAULT_MAX_TRACKING_PARAMETERS = 50

DEFAULT_REMOVE_FRAGMENTS = True

DEFAULT_ALLOW_SUBDOMAINS = False

DEFAULT_REMOVE_TRAILING_SLASH = False

DEFAULT_NORMALIZE_DEFAULT_PORTS = True

DEFAULT_SESSION_PARAMETER_POLICY = "flag"

DEFAULT_IGNORE_TRACKING_PARAMETERS = False

DEFAULT_QUERY_PARAMETER_CASE_SENSITIVE = False

DEFAULT_COUNT_QUERY_VARIANTS = True

DEFAULT_DETECT_CALENDAR_TRAPS = True

DEFAULT_DETECT_FACET_TRAPS = True

DEFAULT_DETECT_REPEATED_PATHS = True

DEFAULT_DETECT_PAGINATION_TRAPS = True

DEFAULT_DETECT_INFINITE_PATHS = True


TRACKING_PARAMETER_PREFIXES = (
    "utm_",
    "mtm_",
)

TRACKING_PARAMETERS = frozenset({
    "gclid",
    "dclid",
    "fbclid",
    "msclkid",
    "yclid",
    "gbraid",
    "wbraid",
    "igshid",
    "mc_cid",
    "mc_eid",
    "_ga",
    "_gl",
    "ref_src",
    "vero_id",
})

SESSION_PARAMETERS = frozenset({
    "sessionid",
    "session_id",
    "phpsessid",
    "jsessionid",
    "aspsessionid",
    "sid",
    "sessid",
    "token_session",
})

PAGINATION_PARAMETERS = frozenset({
    "page",
    "paged",
    "p",
    "page_num",
    "page_number",
    "offset",
    "start",
})

DEFAULT_NON_HTML_EXTENSIONS = frozenset({
    ".jpg",
    ".jpeg",
    ".png",
    ".gif",
    ".webp",
    ".avif",
    ".svg",
    ".ico",
    ".pdf",
    ".zip",
    ".rar",
    ".7z",
    ".gz",
    ".tar",
    ".mp3",
    ".mp4",
    ".avi",
    ".mov",
    ".webm",
    ".woff",
    ".woff2",
    ".ttf",
    ".otf",
    ".eot",
    ".css",
    ".js",
    ".mjs",
    ".map",
    ".xml",
    ".json",
})

DEFAULT_CALENDAR_PATTERNS = (
    r"/calendar/(?:day|week|month|year)/",
    r"/calendar/\d{4}/\d{1,2}/",
    r"/events/calendar/",
)

DEFAULT_FACET_PARAMETERS = frozenset({
    "filter",
    "filters",
    "facet",
    "facets",
    "filter_by",
    "sort_by",
    "sort",
    "order",
    "color",
    "colour",
    "size",
    "brand",
    "category",
    "price",
    "min_price",
    "max_price",
    "availability",
})

URL_STATES = frozenset({
    "accepted",
    "duplicate",
    "visited",
    "rejected",
})

CRAWL_STATES = frozenset({
    "discovered",
    "queued",
    "started",
    "completed",
    "failed",
    "skipped",
})

CRAWL_STATE_TRANSITIONS = {
    "discovered": frozenset({
        "queued",
        "started",
        "failed",
        "skipped",
    }),
    "queued": frozenset({
        "started",
        "failed",
        "skipped",
    }),
    "started": frozenset({
        "completed",
        "failed",
        "skipped",
    }),
    "completed": frozenset(),
    "failed": frozenset({
        "queued",
    }),
    "skipped": frozenset({
        "queued",
    }),
}


# ============================================================
# EXCEPTIONS
# ============================================================


class URLManagerError(Exception):
    """Base URL manager exception."""


class URLScopeError(URLManagerError):
    """Raised when URL scope configuration is invalid."""


class URLConfigurationError(URLManagerError):
    """Raised when URL manager configuration is invalid."""


# ============================================================
# DATA STRUCTURES
# ============================================================


@dataclass(frozen=True, slots=True)
class URLDecision:
    """
    Structured result of a URL admission decision.

    crawlable:
        True when the URL is accepted for crawling.

    status:
        accepted, duplicate, visited or rejected.

    reason:
        Machine-readable decision reason.

    warnings:
        Non-blocking observations such as tracking parameters.

    original_url:
        Original discovered URL.

    normalized_url:
        Canonical crawl identity URL.
    """

    crawlable: bool

    status: str

    reason: str

    original_url: str

    normalized_url: str | None = None

    depth: int | None = None

    source: str | None = None

    parent_url: str | None = None

    warnings: tuple[str, ...] = ()

    details: Mapping[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        """Convert the decision into an export-ready dictionary."""

        return {
            "crawlable": self.crawlable,
            "status": self.status,
            "reason": self.reason,
            "original_url": self.original_url,
            "normalized_url": self.normalized_url,
            "depth": self.depth,
            "source": self.source,
            "parent_url": self.parent_url,
            "warnings": list(self.warnings),
            "details": dict(self.details),
        }


@dataclass(slots=True)
class URLRecord:
    """Persistent crawl inventory state for one canonical URL identity."""

    original_url: str
    normalized_url: str
    depth: int
    source: str
    parent_url: str | None

    status: str = "accepted"

    discovered_count: int = 1

    warnings: list[str] = field(default_factory=list)

    canonical_identity_url: str | None = None

    crawl_state: str = "discovered"

    crawl_state_reason: str | None = None

    discovery_sources: list[dict[str, Any]] = field(
        default_factory=list
    )

    def to_dict(self) -> dict[str, Any]:
        """Return a serializable URL record with full discovery provenance."""

        return {
            "original_url": self.original_url,
            "normalized_url": self.normalized_url,
            "canonical_identity_url": (
                self.canonical_identity_url or self.normalized_url
            ),
            "depth": self.depth,
            "source": self.source,
            "parent_url": self.parent_url,
            "status": self.status,
            "crawl_state": self.crawl_state,
            "crawl_state_reason": self.crawl_state_reason,
            "discovered_count": self.discovered_count,
            "discovery_sources": [
                dict(item)
                for item in self.discovery_sources
            ],
            "warnings": list(self.warnings),
        }


# ============================================================
# CONFIGURATION HELPERS
# ============================================================


def _read_setting(
    settings: Any,
    names: str | Iterable[str],
    default: Any = None,
) -> Any:
    """Read the first available setting from an object or mapping."""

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


def _as_list(
    value: Any,
    *,
    field_name: str,
) -> list[Any]:
    """Convert configuration collections into lists safely."""

    if value is None:
        return []

    if isinstance(value, str):
        return [value]

    if isinstance(value, (bytes, bytearray, Mapping)):
        raise URLConfigurationError(
            f"{field_name} must be a string or iterable of values."
        )

    try:
        return list(value)

    except TypeError as exc:

        raise URLConfigurationError(
            f"{field_name} must be a string or iterable of values."
        ) from exc


def _as_bool(
    value: Any,
    *,
    field_name: str,
) -> bool:
    """Validate a strict boolean configuration value."""

    if not isinstance(value, bool):
        raise URLConfigurationError(
            f"{field_name} must be True or False."
        )

    return value


def _as_integer(
    value: Any,
    *,
    field_name: str,
    minimum: int = 0,
) -> int:
    """Validate an integer configuration value."""

    if isinstance(value, bool) or not isinstance(value, int):
        raise URLConfigurationError(
            f"{field_name} must be an integer."
        )

    if value < minimum:
        raise URLConfigurationError(
            f"{field_name} must be at least {minimum}."
        )

    return value


def _normalise_parameter_name(
    value: str,
    *,
    case_sensitive: bool = False,
) -> str:
    """Normalize query parameter names for rule matching."""

    result = str(value).strip()

    if not case_sensitive:
        result = result.casefold()

    return result


# ============================================================
# URL MANAGER
# ============================================================


class URLManager:
    """
    Central URL admission, normalization and deduplication manager.

    Example:

        manager = URLManager(
            settings,
            seed_urls=["https://example.com/"],
        )

        decision = manager.add_url(
            "/products/example",
            parent_url="https://example.com/",
            depth=1,
            source="internal_link",
        )

        if decision.crawlable:
            print(decision.normalized_url)

    Important:
        The URL manager controls admission and identity.

        It does not fetch URLs, schedule tasks, or check robots.txt.
    """

    def __init__(
        self,
        settings: Any = None,
        *,
        seed_urls: Iterable[str] | None = None,
        allowed_domains: Iterable[str] | None = None,
    ) -> None:

        self.settings = settings or {}

        self._lock = threading.RLock()

        self._records: dict[str, URLRecord] = {}

        self._visited: set[str] = set()

        self._rejected: list[dict[str, Any]] = []

        self._path_query_variants: Counter[str] = Counter()

        self._pagination_variants: dict[
            tuple[str, str],
            set[str],
        ] = defaultdict(set)

        self._source_counts: Counter[str] = Counter()

        self._discovery_source_counts: Counter[str] = Counter()

        self._reason_counts: Counter[str] = Counter()

        self._statistics: Counter[str] = Counter()

        self._configure()

        supplied_seeds = _as_list(
            seed_urls
            if seed_urls is not None
            else _read_setting(
                self.settings,
                ("seed_urls", "seed_url", "start_urls"),
                [],
            ),
            field_name="seed_urls",
        )

        configured_domains = (
            allowed_domains
            if allowed_domains is not None
            else _read_setting(
                self.settings,
                (
                    "allowed_domains",
                    "allowed_hosts",
                    "crawl_domains",
                    "domain",
                ),
                None,
            )
        )

        if configured_domains is None:
            configured_domains = []

        self.allowed_domains = self._prepare_domains(
            configured_domains
        )

        self.seed_urls: list[str] = []

        for seed in supplied_seeds:

            normalized_seed = self.normalize(seed)

            host = urlsplit(normalized_seed).hostname

            if not host:
                raise URLScopeError(
                    f"Seed URL has no hostname: {seed!r}"
                )

            if not self.allowed_domains:
                self.allowed_domains.add(
                    normalize_host(host)
                )

            if not self._host_is_allowed(host):
                raise URLScopeError(
                    f"Seed URL {seed!r} is outside configured "
                    "allowed_domains."
                )

            if normalized_seed not in self.seed_urls:
                self.seed_urls.append(normalized_seed)

        if not self.allowed_domains:
            raise URLScopeError(
                "Cannot establish crawl scope. Supply seed_urls "
                "or configure allowed_domains."
            )

    # ========================================================
    # CONFIGURATION
    # ========================================================

    def _configure(self) -> None:
        """Load and validate URL manager settings."""

        settings = self.settings

        self.max_urls = _as_integer(
            _read_setting(
                settings,
                ("max_urls", "max_pages", "crawl_limit"),
                DEFAULT_MAX_URLS,
            ),
            field_name="max_urls",
            minimum=1,
        )

        self.max_depth = _as_integer(
            _read_setting(
                settings,
                ("max_depth", "crawl_depth"),
                DEFAULT_MAX_DEPTH,
            ),
            field_name="max_depth",
            minimum=0,
        )

        self.max_url_length = _as_integer(
            _read_setting(
                settings,
                "max_url_length",
                DEFAULT_MAX_URL_LENGTH,
            ),
            field_name="max_url_length",
            minimum=1,
        )

        self.max_path_segments = _as_integer(
            _read_setting(
                settings,
                "max_path_segments",
                DEFAULT_MAX_PATH_SEGMENTS,
            ),
            field_name="max_path_segments",
            minimum=1,
        )

        self.max_query_parameters = _as_integer(
            _read_setting(
                settings,
                "max_query_parameters",
                DEFAULT_MAX_QUERY_PARAMETERS,
            ),
            field_name="max_query_parameters",
            minimum=0,
        )

        self.max_path_query_variants = _as_integer(
            _read_setting(
                settings,
                "max_path_query_variants",
                DEFAULT_MAX_PATH_QUERY_VARIANTS,
            ),
            field_name="max_path_query_variants",
            minimum=1,
        )

        self.max_repeated_segments = _as_integer(
            _read_setting(
                settings,
                "max_repeated_path_segments",
                DEFAULT_MAX_REPEATED_SEGMENTS,
            ),
            field_name="max_repeated_path_segments",
            minimum=2,
        )

        self.max_pagination_variants = _as_integer(
            _read_setting(
                settings,
                "max_pagination_variants",
                DEFAULT_MAX_PAGINATION_VARIANTS,
            ),
            field_name="max_pagination_variants",
            minimum=1,
        )

        self.allow_subdomains = _as_bool(
            _read_setting(
                settings,
                ("allow_subdomains", "include_subdomains"),
                DEFAULT_ALLOW_SUBDOMAINS,
            ),
            field_name="allow_subdomains",
        )

        self.remove_fragments = _as_bool(
            _read_setting(
                settings,
                "remove_fragments",
                DEFAULT_REMOVE_FRAGMENTS,
            ),
            field_name="remove_fragments",
        )

        self.remove_trailing_slash = _as_bool(
            _read_setting(
                settings,
                "remove_trailing_slash",
                DEFAULT_REMOVE_TRAILING_SLASH,
            ),
            field_name="remove_trailing_slash",
        )

        self.normalize_default_ports = _as_bool(
            _read_setting(
                settings,
                "normalize_default_ports",
                DEFAULT_NORMALIZE_DEFAULT_PORTS,
            ),
            field_name="normalize_default_ports",
        )

        self.ignore_tracking_parameters = _as_bool(
            _read_setting(
                settings,
                "ignore_tracking_parameters",
                DEFAULT_IGNORE_TRACKING_PARAMETERS,
            ),
            field_name="ignore_tracking_parameters",
        )

        self.count_query_variants = _as_bool(
            _read_setting(
                settings,
                "count_query_variants",
                DEFAULT_COUNT_QUERY_VARIANTS,
            ),
            field_name="count_query_variants",
        )

        self.detect_calendar_traps = _as_bool(
            _read_setting(
                settings,
                "detect_calendar_traps",
                DEFAULT_DETECT_CALENDAR_TRAPS,
            ),
            field_name="detect_calendar_traps",
        )

        self.detect_facet_traps = _as_bool(
            _read_setting(
                settings,
                "detect_facet_traps",
                DEFAULT_DETECT_FACET_TRAPS,
            ),
            field_name="detect_facet_traps",
        )

        self.detect_repeated_paths = _as_bool(
            _read_setting(
                settings,
                "detect_repeated_paths",
                DEFAULT_DETECT_REPEATED_PATHS,
            ),
            field_name="detect_repeated_paths",
        )

        self.detect_pagination_traps = _as_bool(
            _read_setting(
                settings,
                "detect_pagination_traps",
                DEFAULT_DETECT_PAGINATION_TRAPS,
            ),
            field_name="detect_pagination_traps",
        )

        self.detect_infinite_paths = _as_bool(
            _read_setting(
                settings,
                "detect_infinite_paths",
                DEFAULT_DETECT_INFINITE_PATHS,
            ),
            field_name="detect_infinite_paths",
        )

        self.session_parameter_policy = str(
            _read_setting(
                settings,
                "session_parameter_policy",
                DEFAULT_SESSION_PARAMETER_POLICY,
            )
        ).strip().lower()

        if self.session_parameter_policy not in {
            "allow",
            "flag",
            "block",
        }:
            raise URLConfigurationError(
                "session_parameter_policy must be "
                "'allow', 'flag' or 'block'."
            )

        # ----------------------------------------------------
        # Include/exclude patterns.
        # ----------------------------------------------------

        self.include_patterns = [
            str(item)
            for item in _as_list(
                _read_setting(
                    settings,
                    ("include_patterns", "url_include_patterns"),
                    [],
                ),
                field_name="include_patterns",
            )
        ]

        self.exclude_patterns = [
            str(item)
            for item in _as_list(
                _read_setting(
                    settings,
                    ("exclude_patterns", "url_exclude_patterns"),
                    [],
                ),
                field_name="exclude_patterns",
            )
        ]

        # ----------------------------------------------------
        # Query parameter rules.
        # ----------------------------------------------------

        self.query_parameter_case_sensitive = _as_bool(
            _read_setting(
                settings,
                "query_parameter_case_sensitive",
                DEFAULT_QUERY_PARAMETER_CASE_SENSITIVE,
            ),
            field_name="query_parameter_case_sensitive",
        )

        self.query_allowlist = {
            _normalise_parameter_name(
                item,
                case_sensitive=self.query_parameter_case_sensitive,
            )
            for item in _as_list(
                _read_setting(
                    settings,
                    (
                        "query_parameter_allowlist",
                        "allowed_query_parameters",
                    ),
                    [],
                ),
                field_name="query_parameter_allowlist",
            )
        }

        self.query_denylist = {
            _normalise_parameter_name(
                item,
                case_sensitive=self.query_parameter_case_sensitive,
            )
            for item in _as_list(
                _read_setting(
                    settings,
                    (
                        "query_parameter_denylist",
                        "blocked_query_parameters",
                    ),
                    [],
                ),
                field_name="query_parameter_denylist",
            )
        }

        # ----------------------------------------------------
        # Tracking and session parameters.
        # ----------------------------------------------------

        custom_tracking = _as_list(
            _read_setting(
                settings,
                "tracking_parameters",
                [],
            ),
            field_name="tracking_parameters",
        )

        self.tracking_parameters = (
            TRACKING_PARAMETERS
            | {
                _normalise_parameter_name(item)
                for item in custom_tracking
            }
        )

        custom_session = _as_list(
            _read_setting(
                settings,
                "session_parameters",
                [],
            ),
            field_name="session_parameters",
        )

        self.session_parameters = (
            SESSION_PARAMETERS
            | {
                _normalise_parameter_name(item)
                for item in custom_session
            }
        )

        self.facet_parameters = (
            DEFAULT_FACET_PARAMETERS
            | {
                _normalise_parameter_name(item)
                for item in _as_list(
                    _read_setting(
                        settings,
                        "facet_parameters",
                        [],
                    ),
                    field_name="facet_parameters",
                )
            }
        )

        # ----------------------------------------------------
        # File extensions.
        # ----------------------------------------------------

        self.excluded_extensions = {
            str(item).lower()
            if str(item).startswith(".")
            else f".{str(item).lower()}"
            for item in _as_list(
                _read_setting(
                    settings,
                    (
                        "excluded_extensions",
                        "non_html_extensions",
                    ),
                    list(DEFAULT_NON_HTML_EXTENSIONS),
                ),
                field_name="excluded_extensions",
            )
        }

        self.allowed_extensions = {
            str(item).lower()
            if str(item).startswith(".")
            else f".{str(item).lower()}"
            for item in _as_list(
                _read_setting(
                    settings,
                    "allowed_extensions",
                    [],
                ),
                field_name="allowed_extensions",
            )
        }

        # ----------------------------------------------------
        # Custom calendar patterns.
        # ----------------------------------------------------

        self.calendar_patterns = []

        for pattern in _as_list(
            _read_setting(
                settings,
                "calendar_patterns",
                list(DEFAULT_CALENDAR_PATTERNS),
            ),
            field_name="calendar_patterns",
        ):

            try:
                self.calendar_patterns.append(
                    re.compile(
                        str(pattern),
                        re.IGNORECASE,
                    )
                )

            except re.error as exc:
                raise URLConfigurationError(
                    f"Invalid calendar regex {pattern!r}: {exc}"
                ) from exc

        # ----------------------------------------------------
        # Configurable pagination and trap thresholds.
        # ----------------------------------------------------

        self.max_tracking_parameters = _as_integer(
            _read_setting(
                settings,
                "max_tracking_parameters",
                DEFAULT_MAX_TRACKING_PARAMETERS,
            ),
            field_name="max_tracking_parameters",
            minimum=1,
        )

    # ========================================================
    # DOMAIN SCOPE
    # ========================================================

    def _prepare_domains(
        self,
        domains: Any,
    ) -> set[str]:
        """Normalize configured allowed domains."""

        prepared = set()

        for domain in _as_list(
            domains,
            field_name="allowed_domains",
        ):

            try:
                prepared.add(
                    normalize_host(str(domain))
                )

            except (ValueError, TypeError) as exc:
                raise URLScopeError(
                    f"Invalid allowed domain {domain!r}: {exc}"
                ) from exc

        return prepared

    def _host_is_allowed(
        self,
        host: str,
    ) -> bool:
        """Check exact host or explicitly permitted subdomain scope."""

        try:
            normalized_host = normalize_host(host)

        except ValueError:
            return False

        if normalized_host in self.allowed_domains:
            return True

        if not self.allow_subdomains:
            return False

        return any(
            normalized_host.endswith(
                "." + allowed_domain
            )
            for allowed_domain in self.allowed_domains
        )

    def is_internal(
        self,
        url: str,
    ) -> bool:
        """
        Determine whether a URL belongs to configured crawl scope.

        Does not imply robots permission or fetchability.
        """

        try:
            parsed = urlsplit(url)

            if parsed.scheme.lower() not in {"http", "https"}:
                return False

            if not parsed.hostname:
                return False

            return self._host_is_allowed(
                parsed.hostname
            )

        except (ValueError, TypeError):
            return False

    def is_external(
        self,
        url: str,
    ) -> bool:
        """Return whether a valid HTTP(S) URL is outside crawl scope."""

        try:
            parsed = urlsplit(url)

            if parsed.scheme.lower() not in {"http", "https"}:
                return False

            return not self.is_internal(url)

        except (ValueError, TypeError):
            return False

    # ========================================================
    # URL NORMALIZATION
    # ========================================================

    def normalize(
        self,
        url: str,
    ) -> str:
        """
        Normalize a URL using shared normalization utilities.

        Query strings are preserved unless a later configured
        identity policy explicitly ignores tracking parameters.
        """

        if not isinstance(url, str):
            raise ValueError(
                "URL must be a string."
            )

        value = url.strip()

        if not value:
            raise ValueError(
                "URL cannot be empty."
            )

        if len(value) > self.max_url_length:
            raise ValueError(
                "URL exceeds configured maximum length."
            )

        return normalize_url(
            value,
            remove_fragment=self.remove_fragments,
            remove_trailing_slash=self.remove_trailing_slash,
            normalize_default_ports=self.normalize_default_ports,
        )

    def resolve(
        self,
        reference: str,
        base_url: str,
    ) -> str:
        """
        Resolve a discovered relative reference against its base URL.

        Non-HTTP schemes such as mailto:, javascript: and data:
        are not crawlable and are rejected.
        """

        return resolve_url(
            reference,
            base_url,
            normalize=True,
            remove_fragment=self.remove_fragments,
        )

    # ========================================================
    # PATTERN MATCHING
    # ========================================================

    @staticmethod
    def _matches_pattern(
        url: str,
        pattern: str,
    ) -> bool:
        """
        Match URL against glob or regex patterns.

        Supported:
            /products/*
            https://example.com/products/*
            re:^https://example\\.com/products/

        Glob patterns are matched against the full URL and path.
        """

        pattern = pattern.strip()

        if not pattern:
            return False

        if pattern.startswith("re:"):

            try:
                return bool(
                    re.search(
                        pattern[3:],
                        url,
                        re.IGNORECASE,
                    )
                )

            except re.error as exc:
                raise URLConfigurationError(
                    f"Invalid URL matching regex {pattern!r}: {exc}"
                ) from exc

        parsed = urlsplit(url)

        return (
            fnmatch.fnmatchcase(url, pattern)
            or fnmatch.fnmatchcase(parsed.path, pattern)
        )

    def _matches_any(
        self,
        url: str,
        patterns: Iterable[str],
    ) -> bool:
        """Return True when at least one pattern matches."""

        return any(
            self._matches_pattern(url, pattern)
            for pattern in patterns
        )

    # ========================================================
    # QUERY PARAMETER ANALYSIS
    # ========================================================

    def _query_parameters(
        self,
        url: str,
    ) -> list[tuple[str, str]]:
        """Extract query parameter occurrences without losing duplicates."""

        return parse_qsl(
            urlsplit(url).query,
            keep_blank_values=True,
            strict_parsing=False,
        )

    def _parameter_names(
        self,
        url: str,
    ) -> list[str]:
        """Return normalized parameter names."""

        return [
            _normalise_parameter_name(name)
            for name, _ in self._query_parameters(url)
        ]

    def _tracking_parameter_names(
        self,
        url: str,
    ) -> list[str]:
        """Identify known tracking parameters."""

        names = self._parameter_names(url)

        return [
            name
            for name in names
            if (
                name in self.tracking_parameters
                or any(
                    name.startswith(prefix)
                    for prefix in TRACKING_PARAMETER_PREFIXES
                )
            )
        ]

    def _session_parameter_names(
        self,
        url: str,
    ) -> list[str]:
        """Identify likely session identifiers."""

        names = self._parameter_names(url)

        return [
            name
            for name in names
            if name in self.session_parameters
        ]

    def _query_policy_failure(
        self,
        url: str,
    ) -> tuple[str | None, dict[str, Any]]:
        """Apply configured query allowlist and denylist rules."""

        names = [
            _normalise_parameter_name(
                name,
                case_sensitive=self.query_parameter_case_sensitive,
            )
            for name, _ in self._query_parameters(url)
        ]

        denied = [
            name
            for name in names
            if name in self.query_denylist
        ]

        if denied:
            return (
                "blocked_query_parameter",
                {"parameters": denied},
            )

        if self.query_allowlist:

            disallowed = [
                name
                for name in names
                if name not in self.query_allowlist
            ]

            if disallowed:
                return (
                    "query_parameter_not_allowed",
                    {"parameters": disallowed},
                )

        return None, {}

    # ========================================================
    # DEDUPLICATION
    # ========================================================

    def _identity_url(
        self,
        normalized_url: str,
    ) -> str:
        """
        Produce a deduplication identity.

        Tracking parameters are retained by default.

        If explicitly configured to ignore tracking parameters,
        only those parameters are removed from the identity key.
        The original normalized URL remains unchanged in records.
        """

        if not self.ignore_tracking_parameters:
            return normalized_url

        parsed = urlsplit(normalized_url)

        kept_parameters = [
            (name, value)
            for name, value in self._query_parameters(normalized_url)
            if (
                _normalise_parameter_name(name)
                not in self.tracking_parameters
                and not any(
                    _normalise_parameter_name(name).startswith(prefix)
                    for prefix in TRACKING_PARAMETER_PREFIXES
                )
            )
        ]

        from urllib.parse import urlencode, urlunsplit

        normalized_query = urlencode(
            kept_parameters,
            doseq=True,
        )

        return urlunsplit((
            parsed.scheme,
            parsed.netloc,
            parsed.path,
            normalized_query,
            parsed.fragment,
        ))

    # ========================================================
    # PATH ANALYSIS
    # ========================================================

    @staticmethod
    def _path_segments(
        url: str,
    ) -> list[str]:
        """Return non-empty path segments."""

        return [
            segment
            for segment in urlsplit(url).path.split("/")
            if segment
        ]

    def _path_key(
        self,
        url: str,
    ) -> str:
        """
        Generate a path-level key for query-combination detection.

        The query string is intentionally excluded.
        """

        parsed = urlsplit(url)

        return (
            parsed.scheme.lower()
            + "://"
            + (parsed.hostname or "").lower()
            + parsed.path
        )

    def _detect_repeated_segments(
        self,
        url: str,
    ) -> bool:
        """Detect suspicious repeated path segments."""

        segments = [
            segment.casefold()
            for segment in self._path_segments(url)
        ]

        if not segments:
            return False

        counts = Counter(segments)

        return any(
            count >= self.max_repeated_segments
            for count in counts.values()
        )

    def _detect_infinite_path(
        self,
        url: str,
    ) -> tuple[bool, dict[str, Any]]:
        """Detect excessive or recursively repeating URL paths."""

        segments = self._path_segments(url)

        if len(segments) > self.max_path_segments:
            return True, {
                "path_segment_count": len(segments),
                "maximum": self.max_path_segments,
            }

        if (
            self.detect_repeated_paths
            and self._detect_repeated_segments(url)
        ):
            return True, {
                "reason": "repeated_path_segments",
                "segments": segments,
            }

        return False, {}

    # ========================================================
    # CALENDAR AND FACET TRAP DETECTION
    # ========================================================

    def _detect_calendar_trap(
        self,
        url: str,
    ) -> bool:
        """Detect configured calendar URL patterns."""

        if not self.detect_calendar_traps:
            return False

        parsed = urlsplit(url)

        for pattern in self.calendar_patterns:

            if pattern.search(parsed.path):
                return True

        return False

    def _detect_facet_trap(
        self,
        url: str,
    ) -> tuple[bool, dict[str, Any]]:
        """Detect likely faceted-navigation combinations."""

        if not self.detect_facet_traps:
            return False, {}

        parameters = self._parameter_names(url)

        facets = [
            name
            for name in parameters
            if name in self.facet_parameters
        ]

        if len(facets) >= 4:
            return True, {
                "facet_parameters": facets,
                "facet_count": len(facets),
            }

        return False, {}

    # ========================================================
    # PAGINATION TRAP DETECTION
    # ========================================================

    def _pagination_value(
        self,
        url: str,
    ) -> tuple[str, str] | None:
        """Extract a pagination parameter and value."""

        for name, value in self._query_parameters(url):

            normalized_name = _normalise_parameter_name(name)

            if normalized_name in PAGINATION_PARAMETERS:
                return normalized_name, value

        return None

    def _check_pagination_trap(
        self,
        url: str,
    ) -> tuple[bool, dict[str, Any]]:
        """Check whether pagination is generating too many variants."""

        if not self.detect_pagination_traps:
            return False, {}

        pagination = self._pagination_value(url)

        if pagination is None:
            return False, {}

        name, value = pagination

        path_key = self._path_key(url)

        key = (path_key, name)

        existing_values = self._pagination_variants[key]

        if value in existing_values:
            return False, {}

        if len(existing_values) >= self.max_pagination_variants:
            return True, {
                "parameter": name,
                "existing_variant_count": len(existing_values),
                "maximum": self.max_pagination_variants,
            }

        return False, {}

    # ========================================================
    # CRAWL TRAP ANALYSIS
    # ========================================================

    def _check_traps(
        self,
        url: str,
        *,
        identity_url: str | None = None,
    ) -> tuple[str | None, dict[str, Any], list[str]]:
        """Evaluate URL against common crawl trap rules."""

        warnings = []

        parsed = urlsplit(url)

        # ----------------------------------------------------
        # Excessive query parameters.
        # ----------------------------------------------------

        query_parameters = self._query_parameters(url)

        if len(query_parameters) > self.max_query_parameters:
            return (
                "excessive_query_parameters",
                {
                    "count": len(query_parameters),
                    "maximum": self.max_query_parameters,
                },
                warnings,
            )

        # ----------------------------------------------------
        # Session parameters.
        # ----------------------------------------------------

        session_names = self._session_parameter_names(url)

        if session_names:

            if self.session_parameter_policy == "block":
                return (
                    "session_parameter_blocked",
                    {"parameters": session_names},
                    warnings,
                )

            if self.session_parameter_policy == "flag":
                warnings.append(
                    "session_parameters_detected"
                )

        # ----------------------------------------------------
        # Tracking parameters.
        # ----------------------------------------------------

        tracking_names = self._tracking_parameter_names(url)

        if tracking_names:
            warnings.append(
                "tracking_parameters_detected"
            )

            if len(tracking_names) > self.max_tracking_parameters:
                return (
                    "excessive_tracking_parameters",
                    {
                        "parameters": tracking_names,
                        "maximum": self.max_tracking_parameters,
                    },
                    warnings,
                )

        # ----------------------------------------------------
        # Calendar trap.
        # ----------------------------------------------------

        if self._detect_calendar_trap(url):
            return (
                "calendar_trap",
                {"path": parsed.path},
                warnings,
            )

        # ----------------------------------------------------
        # Faceted navigation.
        # ----------------------------------------------------

        facet_trap, facet_details = self._detect_facet_trap(url)

        if facet_trap:
            return (
                "faceted_navigation_trap",
                facet_details,
                warnings,
            )

        # ----------------------------------------------------
        # Infinite path.
        # ----------------------------------------------------

        if self.detect_infinite_paths:

            infinite, path_details = self._detect_infinite_path(url)

            if infinite:
                return (
                    "infinite_path_detected",
                    path_details,
                    warnings,
                )

        # ----------------------------------------------------
        # Excessive pagination.
        # ----------------------------------------------------

        pagination_trap, pagination_details = (
            self._check_pagination_trap(url)
        )

        if pagination_trap:
            return (
                "pagination_variant_limit",
                pagination_details,
                warnings,
            )

        # ----------------------------------------------------
        # Query combination explosion.
        # ----------------------------------------------------

        if self.count_query_variants and parsed.query:

            path_key = self._path_key(url)

            current_count = self._path_query_variants[path_key]

            with self._lock:
                already_registered = (
                    identity_url is not None
                    and identity_url in self._records
                )

            if (
                not already_registered
                and current_count >= self.max_path_query_variants
            ):
                return (
                    "query_combination_limit",
                    {
                        "path": path_key,
                        "existing_variants": current_count,
                        "maximum": self.max_path_query_variants,
                    },
                    warnings,
                )

        return None, {}, warnings

    # ========================================================
    # REJECTION RECORDING
    # ========================================================

    def _reject(
        self,
        original_url: str,
        reason: str,
        *,
        normalized_url: str | None = None,
        depth: int | None = None,
        source: str | None = None,
        parent_url: str | None = None,
        details: Mapping[str, Any] | None = None,
        warnings: Iterable[str] = (),
    ) -> URLDecision:
        """Create and retain a structured rejection decision."""

        decision = URLDecision(
            crawlable=False,
            status="rejected",
            reason=reason,
            original_url=original_url,
            normalized_url=normalized_url,
            depth=depth,
            source=source,
            parent_url=parent_url,
            warnings=tuple(warnings),
            details=dict(details or {}),
        )

        with self._lock:

            self._rejected.append(
                decision.to_dict()
            )

            self._reason_counts[reason] += 1

            self._statistics["rejected"] += 1

        return decision

    # ========================================================
    # URL ADMISSION
    # ========================================================

    def add_url(
        self,
        url: str,
        *,
        parent_url: str | None = None,
        depth: int = 0,
        source: str = "unknown",
        allow_external: bool = False,
    ) -> URLDecision:
        """
        Evaluate and register a discovered URL.

        Args:
            url:
                Absolute or parent-relative URL.

            parent_url:
                Source page URL for relative resolution.

            depth:
                Crawl depth. Seed pages should use depth=0.

            source:
                Discovery source, e.g. seed, sitemap,
                internal_link, redirect, shopify_json.

            allow_external:
                Permit an external URL for observation.
                External URLs are not added to the crawl set.

        Returns:
            URLDecision.

        Rejection reasons include:
            invalid_url
            out_of_scope
            excluded_pattern
            not_included
            blocked_query_parameter
            query_parameter_not_allowed
            excluded_extension
            max_depth_exceeded
            max_urls_reached
            calendar_trap
            faceted_navigation_trap
            infinite_path_detected
            query_combination_limit
            pagination_variant_limit
            session_parameter_blocked
        """

        original_url = url

        if not isinstance(url, str):
            return self._reject(
                str(url),
                "invalid_url",
                details={"error": "URL must be a string."},
            )

        value = url.strip()

        if not value:
            return self._reject(
                original_url,
                "invalid_url",
                details={"error": "URL cannot be empty."},
            )

        if isinstance(depth, bool) or not isinstance(depth, int) or depth < 0:
            return self._reject(
                original_url,
                "invalid_depth",
                details={"depth": depth},
            )

        if not isinstance(source, str) or not source.strip():
            source = "unknown"

        source = source.strip()

        # ----------------------------------------------------
        # Resolve relative URL.
        # ----------------------------------------------------

        try:

            if parent_url:
                resolved_url = self.resolve(
                    value,
                    parent_url,
                )
            else:
                resolved_url = self.normalize(value)

        except Exception as exc:
            return self._reject(
                original_url,
                "invalid_url",
                depth=depth,
                source=source,
                parent_url=parent_url,
                details={"error": str(exc)},
            )

        # ----------------------------------------------------
        # Scope validation.
        # ----------------------------------------------------

        parsed = urlsplit(resolved_url)

        if not parsed.hostname:
            return self._reject(
                original_url,
                "invalid_url",
                normalized_url=resolved_url,
                depth=depth,
                source=source,
                parent_url=parent_url,
                details={"error": "URL has no hostname."},
            )

        if not self._host_is_allowed(parsed.hostname):

            if allow_external:

                return URLDecision(
                    crawlable=False,
                    status="rejected",
                    reason="external_observation_only",
                    original_url=original_url,
                    normalized_url=resolved_url,
                    depth=depth,
                    source=source,
                    parent_url=parent_url,
                    details={
                        "hostname": parsed.hostname,
                        "allowed_domains": sorted(self.allowed_domains),
                    },
                )

            return self._reject(
                original_url,
                "out_of_scope",
                normalized_url=resolved_url,
                depth=depth,
                source=source,
                parent_url=parent_url,
                details={
                    "hostname": parsed.hostname,
                    "allowed_domains": sorted(self.allowed_domains),
                },
            )

        # ----------------------------------------------------
        # Maximum URL length.
        # ----------------------------------------------------

        if len(resolved_url) > self.max_url_length:
            return self._reject(
                original_url,
                "url_too_long",
                normalized_url=resolved_url,
                depth=depth,
                source=source,
                parent_url=parent_url,
                details={"maximum": self.max_url_length},
            )

        # ----------------------------------------------------
        # Depth limit.
        # ----------------------------------------------------

        if depth > self.max_depth:
            return self._reject(
                original_url,
                "max_depth_exceeded",
                normalized_url=resolved_url,
                depth=depth,
                source=source,
                parent_url=parent_url,
                details={"maximum": self.max_depth},
            )

        # ----------------------------------------------------
        # Exclusion patterns take precedence.
        # ----------------------------------------------------

        if self._matches_any(
            resolved_url,
            self.exclude_patterns,
        ):
            return self._reject(
                original_url,
                "excluded_pattern",
                normalized_url=resolved_url,
                depth=depth,
                source=source,
                parent_url=parent_url,
            )

        # ----------------------------------------------------
        # Inclusion patterns.
        # ----------------------------------------------------

        if (
            self.include_patterns
            and not self._matches_any(
                resolved_url,
                self.include_patterns,
            )
        ):
            return self._reject(
                original_url,
                "not_included",
                normalized_url=resolved_url,
                depth=depth,
                source=source,
                parent_url=parent_url,
            )

        # ----------------------------------------------------
        # Query parameter policy.
        # ----------------------------------------------------

        query_failure, query_details = (
            self._query_policy_failure(resolved_url)
        )

        if query_failure:
            return self._reject(
                original_url,
                query_failure,
                normalized_url=resolved_url,
                depth=depth,
                source=source,
                parent_url=parent_url,
                details=query_details,
            )

        # ----------------------------------------------------
        # Extension policy.
        # ----------------------------------------------------

        extension = self._get_extension(parsed.path)

        if extension in self.excluded_extensions:

            if extension not in self.allowed_extensions:
                return self._reject(
                    original_url,
                    "excluded_extension",
                    normalized_url=resolved_url,
                    depth=depth,
                    source=source,
                    parent_url=parent_url,
                    details={"extension": extension},
                )

        # ----------------------------------------------------
        # Deduplication identity.
        # ----------------------------------------------------

        identity_url = self._identity_url(
            resolved_url
        )

        # ----------------------------------------------------
        # Crawl trap detection.
        # ----------------------------------------------------

        trap_reason, trap_details, warnings = (
            self._check_traps(
                resolved_url,
                identity_url=identity_url,
            )
        )

        if trap_reason:
            return self._reject(
                original_url,
                trap_reason,
                normalized_url=resolved_url,
                depth=depth,
                source=source,
                parent_url=parent_url,
                details=trap_details,
                warnings=warnings,
            )

        with self._lock:

            existing = self._records.get(identity_url)

            if existing is not None:

                existing.discovered_count += 1

                provenance = {
                    "original_url": original_url,
                    "source": source,
                    "parent_url": parent_url,
                    "depth": depth,
                }

                if provenance not in existing.discovery_sources:

                    existing.discovery_sources.append(provenance)

                    self._discovery_source_counts[source] += 1

                if depth < existing.depth:

                    existing.depth = depth

                    if parent_url:
                        existing.parent_url = parent_url

                self._statistics["duplicates"] += 1

                self._reason_counts["duplicate_normalized_url"] += 1

                return URLDecision(
                    crawlable=False,
                    status=(
                        "visited"
                        if existing.status == "visited"
                        else "duplicate"
                    ),
                    reason="duplicate_normalized_url",
                    original_url=original_url,
                    normalized_url=existing.normalized_url,
                    depth=depth,
                    source=source,
                    parent_url=parent_url,
                    warnings=tuple(warnings),
                    details={
                        "existing_depth": existing.depth,
                        "existing_source": existing.source,
                        "discovered_count": existing.discovered_count,
                        "discovery_sources_count": len(
                            existing.discovery_sources
                        ),
                    },
                )

            # ------------------------------------------------
            # Global URL limit.
            # ------------------------------------------------

            if len(self._records) >= self.max_urls:
                self._statistics["limit_reached"] += 1

                return self._reject(
                    original_url,
                    "max_urls_reached",
                    normalized_url=resolved_url,
                    depth=depth,
                    source=source,
                    parent_url=parent_url,
                    details={"maximum": self.max_urls},
                    warnings=warnings,
                )

            # ------------------------------------------------
            # Register URL.
            # ------------------------------------------------

            record = URLRecord(
                original_url=original_url,
                normalized_url=resolved_url,
                canonical_identity_url=identity_url,
                depth=depth,
                source=source,
                parent_url=parent_url,
                discovery_sources=[
                    {
                        "original_url": original_url,
                        "source": source,
                        "parent_url": parent_url,
                        "depth": depth,
                    }
                ],
                warnings=list(warnings),
            )

            self._records[identity_url] = record

            self._source_counts[source] += 1

            self._discovery_source_counts[source] += 1

            self._statistics["accepted"] += 1

            if resolved_url != original_url:
                self._statistics["normalized"] += 1

            # ------------------------------------------------
            # Track query combinations and pagination values.
            # ------------------------------------------------

            if self.count_query_variants and parsed.query:
                self._path_query_variants[
                    self._path_key(resolved_url)
                ] += 1

            pagination = self._pagination_value(
                resolved_url
            )

            if pagination:

                name, pagination_value = pagination

                key = (
                    self._path_key(resolved_url),
                    name,
                )

                self._pagination_variants[key].add(
                    pagination_value
                )

            self._reason_counts["accepted"] += 1

            return URLDecision(
                crawlable=True,
                status="accepted",
                reason="accepted",
                original_url=original_url,
                normalized_url=resolved_url,
                depth=depth,
                source=source,
                parent_url=parent_url,
                warnings=tuple(warnings),
            )

    # ========================================================
    # EXTENSION HELPERS
    # ========================================================

    @staticmethod
    def _get_extension(
        path: str,
    ) -> str:
        """Return lowercase final file extension."""

        final_segment = path.rsplit("/", 1)[-1]

        if "." not in final_segment:
            return ""

        return "." + final_segment.rsplit(".", 1)[-1].lower()

    # ========================================================
    # VISIT AND CRAWL STATE
    # ========================================================

    def set_crawl_state(
        self,
        url: str,
        state: str,
        *,
        reason: str | None = None,
    ) -> bool:
        """Update the lifecycle state of a previously accepted URL."""

        if state not in CRAWL_STATES:

            raise ValueError(
                f"Unsupported crawl state: {state!r}. "
                f"Expected one of {sorted(CRAWL_STATES)}."
            )

        try:
            normalized = self.normalize(url)
            identity = self._identity_url(normalized)

        except Exception:
            return False

        with self._lock:

            record = self._records.get(identity)

            if record is None:
                return False

            current = record.crawl_state

            if (
                current != state
                and state not in CRAWL_STATE_TRANSITIONS[current]
            ):

                raise URLManagerError(
                    f"Invalid crawl-state transition for {normalized!r}: "
                    f"{current!r} -> {state!r}."
                )

            record.crawl_state = state
            record.crawl_state_reason = reason

            return True

    def mark_queued(self, url: str) -> bool:
        """Mark a discovered URL as waiting in the crawl queue."""

        return self.set_crawl_state(url, "queued")

    def mark_started(self, url: str) -> bool:
        """Mark a queued URL as having started processing."""

        return self.set_crawl_state(url, "started")

    def mark_completed(self, url: str) -> bool:
        """Mark a URL as successfully fetched/processed."""

        return self.set_crawl_state(url, "completed")

    def mark_failed(
        self,
        url: str,
        reason: str | None = None,
    ) -> bool:
        """Mark a URL as failed, retaining the failure reason."""

        return self.set_crawl_state(
            url,
            "failed",
            reason=reason,
        )

    def mark_skipped(
        self,
        url: str,
        reason: str | None = None,
    ) -> bool:
        """Mark a registered URL as skipped, retaining the reason."""

        return self.set_crawl_state(
            url,
            "skipped",
            reason=reason,
        )

    def mark_visited(
        self,
        url: str,
    ) -> bool:
        """Mark an accepted URL as visited; repeated calls are idempotent."""

        normalized = self.normalize(url)
        identity = self._identity_url(normalized)

        with self._lock:

            record = self._records.get(identity)

            if record is None:
                return False

            if record.status != "visited":

                record.status = "visited"

                self._visited.add(identity)

                self._statistics["visited"] += 1

            if record.crawl_state != "completed":

                record.crawl_state = "completed"

                record.crawl_state_reason = None

            return True

    def is_visited(
        self,
        url: str,
    ) -> bool:
        """Check whether a URL has been visited."""

        try:
            normalized = self.normalize(url)
            identity = self._identity_url(normalized)

        except Exception:
            return False

        with self._lock:
            return identity in self._visited

    def is_known(
        self,
        url: str,
    ) -> bool:
        """Check whether a URL has been accepted previously."""

        try:
            normalized = self.normalize(url)
            identity = self._identity_url(normalized)

        except Exception:
            return False

        with self._lock:
            return identity in self._records

    # ========================================================
    # RECORD RETRIEVAL
    # ========================================================

    def get_record(
        self,
        url: str,
    ) -> dict[str, Any] | None:
        """Retrieve a URL record using its normalized identity."""

        try:
            normalized = self.normalize(url)

            identity = self._identity_url(normalized)

        except Exception:
            return None

        with self._lock:

            record = self._records.get(identity)

            if record is None:
                return None

            return record.to_dict()

    def get_all_records(
        self,
        *,
        status: str | None = None,
        crawl_state: str | None = None,
    ) -> list[dict[str, Any]]:
        """Retrieve URL records filtered by admission or crawl state."""

        if status is not None and status not in URL_STATES:

            raise ValueError(
                f"Unsupported URL status: {status!r}"
            )

        if crawl_state is not None and crawl_state not in CRAWL_STATES:

            raise ValueError(
                f"Unsupported crawl state: {crawl_state!r}"
            )

        with self._lock:

            return [
                record.to_dict()
                for record in self._records.values()
                if (
                    status is None
                    or record.status == status
                )
                and (
                    crawl_state is None
                    or record.crawl_state == crawl_state
                )
            ]

    def get_pending_urls(self) -> list[str]:
        """Return discovered or queued URLs that have not completed."""

        with self._lock:

            return [
                record.normalized_url
                for record in self._records.values()
                if record.crawl_state in {
                    "discovered",
                    "queued",
                }
            ]

    def get_visited_urls(self) -> list[str]:
        """Return normalized URLs already visited in registration order."""

        with self._lock:

            return [
                record.normalized_url
                for record in self._records.values()
                if record.status == "visited"
            ]

    def get_rejected_urls(self) -> list[dict[str, Any]]:
        """Return recorded rejection diagnostics."""

        with self._lock:
            return list(self._rejected)

    def get_seed_urls(self) -> list[str]:
        """Return normalized seed URLs."""

        return list(self.seed_urls)

    # ========================================================
    # BATCH PROCESSING
    # ========================================================

    def add_urls(
        self,
        urls: Iterable[str],
        *,
        parent_url: str | None = None,
        depth: int = 0,
        source: str = "batch_discovery",
    ) -> list[URLDecision]:
        """
        Evaluate multiple URLs.

        Each URL receives its own decision.

        An invalid URL does not stop processing the remaining URLs.
        """

        if isinstance(urls, (str, bytes)):
            raise ValueError(
                "urls must be an iterable of URL strings, "
                "not one string."
            )

        decisions = []

        for url in urls:

            decisions.append(
                self.add_url(
                    url,
                    parent_url=parent_url,
                    depth=depth,
                    source=source,
                )
            )

        return decisions

    # ========================================================
    # STATISTICS
    # ========================================================

    def get_statistics(self) -> dict[str, Any]:
        """Return URL manager operational statistics."""

        with self._lock:

            status_counts = Counter(
                record.status
                for record in self._records.values()
            )

            crawl_state_counts = Counter(
                record.crawl_state
                for record in self._records.values()
            )

            return {
                "allowed_domains": sorted(self.allowed_domains),

                "allow_subdomains": self.allow_subdomains,

                "max_urls": self.max_urls,

                "max_depth": self.max_depth,

                "total_registered": len(self._records),

                "pending": (
                    crawl_state_counts.get("discovered", 0)
                    + crawl_state_counts.get("queued", 0)
                ),

                "discovered": crawl_state_counts.get("discovered", 0),

                "queued": crawl_state_counts.get("queued", 0),

                "started": crawl_state_counts.get("started", 0),

                "completed": crawl_state_counts.get("completed", 0),

                "failed": crawl_state_counts.get("failed", 0),

                "skipped": crawl_state_counts.get("skipped", 0),

                "crawl_state_counts": dict(crawl_state_counts),

                "visited": status_counts.get("visited", 0),

                "rejected": len(self._rejected),

                "duplicates": self._statistics["duplicates"],

                "normalized": self._statistics["normalized"],

                "accepted": self._statistics["accepted"],

                "limit_reached": self._statistics["limit_reached"],

                "source_counts": dict(self._source_counts),

                "discovery_source_counts": dict(
                    self._discovery_source_counts
                ),

                "reason_counts": dict(self._reason_counts),
            }

    # ========================================================
    # RESET
    # ========================================================

    def clear(
        self,
        *,
        clear_seeds: bool = False,
    ) -> None:
        """
        Clear URL state and counters.

        Configured scope and rules remain unchanged.

        Seeds are retained by default.
        """

        with self._lock:

            self._records.clear()

            self._visited.clear()

            self._rejected.clear()

            self._path_query_variants.clear()

            self._pagination_variants.clear()

            self._source_counts.clear()

            self._discovery_source_counts.clear()

            self._reason_counts.clear()

            self._statistics.clear()

            if clear_seeds:
                self.seed_urls.clear()


# ============================================================
# CONVENIENCE FUNCTIONS
# ============================================================


def create_url_manager(
    settings: Any,
    *,
    seed_urls: Iterable[str] | None = None,
) -> URLManager:
    """Create a configured URL manager."""

    return URLManager(
        settings,
        seed_urls=seed_urls,
    )


def normalize_crawl_url(
    url: str,
    *,
    remove_fragment: bool = True,
) -> str:
    """
    Standalone URL normalization convenience function.

    Full scope and deduplication behavior requires URLManager.
    """

    return normalize_url(
        url,
        remove_fragment=remove_fragment,
    )


# ============================================================
# PUBLIC EXPORTS
# ============================================================


__all__ = [
    "URLDecision",
    "URLRecord",
    "URLManager",
    "URLManagerError",
    "URLScopeError",
    "URLConfigurationError",
    "create_url_manager",
    "normalize_crawl_url",
]
