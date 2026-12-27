
"""
SEO Auditor - Robots.txt Manager

Responsibilities:
- Retrieve robots.txt for website origins.
- Parse user-agent groups and crawl directives.
- Apply RFC 9309 matching and rule precedence.
- Support wildcard (*) and end-anchor ($) rules.
- Extract sitemap declarations.
- Support Crawl-delay and Request-rate extensions.
- Cache robots policies to avoid unnecessary requests.
- Handle redirects, HTTP failures and network errors.
- Produce evidence-backed permission decisions.
- Fail closed when robots policy cannot safely be determined.

Architecture:
- URL discovery belongs to crawler.discovery.
- HTTP page fetching belongs to crawler.fetcher.
- URL scope and deduplication belong to crawler.url_manager.
- Crawl scheduling and rate limiting belong to crawler.scheduler.
- Page-level robots meta directives belong to extraction.technical.

Robots.txt permissions and page-level noindex directives
are separate SEO signals.

Python:
- Python 3.10+
- httpx is an existing project dependency.
"""

from __future__ import annotations

import asyncio
import fnmatch
import math
import re
import threading
import time

from collections import defaultdict
from dataclasses import dataclass, field
from typing import Any, Mapping
from urllib.parse import urlsplit, urlunsplit

import httpx


# ============================================================
# CONSTANTS
# ============================================================

DEFAULT_USER_AGENT = "SEO-Auditor"

DEFAULT_TIMEOUT = 20.0

DEFAULT_CACHE_TTL = 3600.0

DEFAULT_MAX_REDIRECTS = 5

DEFAULT_MAX_ROBOTS_BYTES = 2 * 1024 * 1024

DEFAULT_FAIL_CLOSED = True

DEFAULT_RESPECT_ROBOTS = True

DEFAULT_CACHE_ERRORS_TTL = 300.0

DEFAULT_MAX_RULES = 100_000

DEFAULT_ENCODING = "utf-8"

SUPPORTED_SCHEMES = frozenset({
    "http",
    "https",
})

ROBOTS_AVAILABLE_STATUSES = frozenset({
    404,
    410,
})

ROBOTS_PROTECTED_STATUSES = frozenset({
    401,
    403,
    429,
})

ROBOTS_SUCCESS_MIN = 200

ROBOTS_SUCCESS_MAX = 300

ROBOTS_RULE_DIRECTIVES = frozenset({
    "allow",
    "disallow",
})

ROBOTS_EXTENSION_DIRECTIVES = frozenset({
    "crawl-delay",
    "request-rate",
})

USER_AGENT_DIRECTIVE = "user-agent"

SITEMAP_DIRECTIVE = "sitemap"


# ============================================================
# EXCEPTIONS
# ============================================================


class RobotsError(Exception):
    """Base robots manager exception."""


class RobotsFetchError(RobotsError):
    """Raised when robots.txt cannot be retrieved."""


class RobotsParseError(RobotsError):
    """Raised when robots.txt cannot be parsed."""


class RobotsConfigurationError(RobotsError):
    """Raised when robots configuration is invalid."""


# ============================================================
# DATA STRUCTURES
# ============================================================


@dataclass(frozen=True, slots=True)
class RobotsRule:
    """
    One robots.txt allow/disallow rule.

    Specificity:
        Number of non-wildcard matching characters.

    Longer matching rules take precedence.
    Allow wins when matching rules have equal specificity.
    """

    directive: str

    pattern: str

    line_number: int

    specificity: int

    def to_dict(self) -> dict[str, Any]:
        return {
            "directive": self.directive,
            "pattern": self.pattern,
            "line_number": self.line_number,
            "specificity": self.specificity,
        }


@dataclass(slots=True)
class RobotsGroup:
    """
    Robots user-agent group.

    A group can contain multiple user-agent declarations.
    """

    user_agents: list[str] = field(default_factory=list)

    rules: list[RobotsRule] = field(default_factory=list)

    crawl_delay: float | None = None

    request_rate: tuple[int, int] | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "user_agents": list(self.user_agents),
            "rules": [
                rule.to_dict()
                for rule in self.rules
            ],
            "crawl_delay": self.crawl_delay,
            "request_rate": (
                {
                    "requests": self.request_rate[0],
                    "seconds": self.request_rate[1],
                }
                if self.request_rate
                else None
            ),
        }


@dataclass(frozen=True, slots=True)
class RobotsDecision:
    """
    Evidence-backed permission decision.

    allowed:
        Whether the URL is permitted by the selected policy.

    status:
        allowed, disallowed or unknown.

    reason:
        Machine-readable decision reason.

    matched_rule:
        The applicable rule, if one exists.

    source:
        How the policy was obtained.
    """

    url: str

    allowed: bool

    status: str

    reason: str

    user_agent: str

    robots_url: str

    matched_rule: RobotsRule | None = None

    robots_http_status: int | None = None

    warnings: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return {
            "url": self.url,
            "allowed": self.allowed,
            "status": self.status,
            "reason": self.reason,
            "user_agent": self.user_agent,
            "robots_url": self.robots_url,
            "matched_rule": (
                self.matched_rule.to_dict()
                if self.matched_rule
                else None
            ),
            "robots_http_status": self.robots_http_status,
            "warnings": list(self.warnings),
        }


@dataclass(slots=True)
class RobotsPolicy:
    """
    Parsed robots policy for one origin.

    Rules from all groups matching the configured crawler
    user-agent are combined.

    If no specific group matches, wildcard groups are used.
    """

    origin: str

    robots_url: str

    user_agent: str

    groups: list[RobotsGroup] = field(default_factory=list)

    sitemap_urls: list[str] = field(default_factory=list)

    http_status: int | None = None

    retrieval_status: str = "not_fetched"

    fetched_at: float | None = None

    expires_at: float | None = None

    crawl_delay: float | None = None

    request_rate: tuple[int, int] | None = None

    error: str | None = None

    warnings: list[str] = field(default_factory=list)

    source_url: str | None = None

    _applicable_groups: list[RobotsGroup] = field(
        default_factory=list,
        repr=False,
    )

    _applicable_rules: list[RobotsRule] = field(
        default_factory=list,
        repr=False,
    )

    @property
    def is_available(self) -> bool:
        return self.retrieval_status == "success"

    @property
    def is_unavailable(self) -> bool:
        return self.retrieval_status == "unavailable"

    @property
    def is_unreachable(self) -> bool:
        return self.retrieval_status == "unreachable"

    def to_dict(self) -> dict[str, Any]:
        return {
            "origin": self.origin,
            "robots_url": self.robots_url,
            "user_agent": self.user_agent,
            "retrieval_status": self.retrieval_status,
            "http_status": self.http_status,
            "fetched_at": self.fetched_at,
            "expires_at": self.expires_at,
            "crawl_delay": self.crawl_delay,
            "request_rate": (
                {
                    "requests": self.request_rate[0],
                    "seconds": self.request_rate[1],
                }
                if self.request_rate
                else None
            ),
            "sitemap_urls": list(self.sitemap_urls),
            "groups": [
                group.to_dict()
                for group in self.groups
            ],
            "error": self.error,
            "warnings": list(self.warnings),
            "source_url": self.source_url,
        }


# ============================================================
# CONFIGURATION HELPERS
# ============================================================


def _setting(
    settings: Any,
    names: str | tuple[str, ...],
    default: Any = None,
) -> Any:
    """Read a setting from a mapping or settings object."""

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


def _positive_number(
    value: Any,
    name: str,
    *,
    allow_zero: bool = False,
) -> float:
    """Validate positive finite numeric settings."""

    if isinstance(value, bool):
        raise RobotsConfigurationError(
            f"{name} must be numeric."
        )

    try:
        result = float(value)

    except (TypeError, ValueError) as exc:
        raise RobotsConfigurationError(
            f"{name} must be numeric."
        ) from exc

    if not math.isfinite(result):
        raise RobotsConfigurationError(
            f"{name} must be a finite number."
        )

    if result < 0 or (result == 0 and not allow_zero):
        raise RobotsConfigurationError(
            f"{name} must be positive."
        )

    return result


def _strict_bool(
    value: Any,
    name: str,
) -> bool:
    if not isinstance(value, bool):
        raise RobotsConfigurationError(
            f"{name} must be True or False."
        )

    return value


# ============================================================
# ROBOTS PARSER
# ============================================================


class RobotsParser:
    """
    RFC 9309-oriented robots.txt parser.

    Features:
    - User-agent groups.
    - Allow and Disallow rules.
    - Wildcard matching.
    - End-of-pattern anchors.
    - Longest matching rule precedence.
    - Allow wins equal-specificity ties.
    - Sitemap extraction.
    - Crawl-delay extension.
    - Request-rate extension.

    Unknown directives are ignored rather than treated as rules.
    """

    def __init__(
        self,
        *,
        max_rules: int = DEFAULT_MAX_RULES,
    ) -> None:

        if isinstance(max_rules, bool) or not isinstance(max_rules, int) or max_rules < 1:
            raise RobotsConfigurationError(
                "max_rules must be a positive integer."
            )

        self.max_rules = max_rules

    # --------------------------------------------------------
    # MAIN PARSER
    # --------------------------------------------------------

    def parse(
        self,
        content: str | bytes,
        *,
        origin: str = "",
        robots_url: str = "",
        user_agent: str = DEFAULT_USER_AGENT,
        http_status: int | None = 200,
    ) -> RobotsPolicy:
        """Parse robots.txt content into a RobotsPolicy."""

        if isinstance(content, bytes):

            content = content.decode(
                DEFAULT_ENCODING,
                errors="replace",
            )

        if not isinstance(content, str):
            raise RobotsParseError(
                "Robots content must be text or bytes."
            )

        # Remove a UTF-8 BOM if present at the beginning.
        content = content.lstrip("\ufeff")

        policy = RobotsPolicy(
            origin=origin,
            robots_url=robots_url,
            user_agent=user_agent,
            http_status=http_status,
            retrieval_status="success",
            fetched_at=time.time(),
        )

        current_group: RobotsGroup | None = None

        groups: list[RobotsGroup] = []

        rule_count = 0

        for line_number, raw_line in enumerate(
            content.splitlines(),
            start=1,
        ):

            # Remove comments.
            line = raw_line.split("#", 1)[0].strip()

            if not line:
                continue

            if ":" not in line:
                policy.warnings.append(
                    f"Malformed directive at line {line_number}."
                )
                continue

            directive, value = line.split(":", 1)

            directive = directive.strip().lower()

            value = value.strip()

            if not directive:
                continue

            # ------------------------------------------------
            # Sitemap is independent of user-agent groups.
            # ------------------------------------------------

            if directive == SITEMAP_DIRECTIVE:

                if value:
                    policy.sitemap_urls.append(value)

                continue

            # ------------------------------------------------
            # User-agent group.
            # ------------------------------------------------

            if directive == USER_AGENT_DIRECTIVE:

                if not value:
                    policy.warnings.append(
                        f"Empty user-agent at line {line_number}."
                    )
                    continue

                # A new user-agent after rules begins a new group.
                if (
                    current_group is None
                    or current_group.rules
                    or current_group.crawl_delay is not None
                    or current_group.request_rate is not None
                ):

                    current_group = RobotsGroup()

                    groups.append(current_group)

                current_group.user_agents.append(
                    value.casefold()
                )

                continue

            if current_group is None:
                policy.warnings.append(
                    f"Directive before user-agent at line {line_number}."
                )
                continue

            # ------------------------------------------------
            # Allow / Disallow.
            # ------------------------------------------------

            if directive in ROBOTS_RULE_DIRECTIVES:

                # Empty Disallow means no restriction.
                # Empty Allow does not add a meaningful rule.
                if not value:
                    continue

                rule_count += 1

                if rule_count > self.max_rules:
                    raise RobotsParseError(
                        "Robots file exceeds configured rule limit."
                    )

                specificity = sum(
                    1
                    for character in value
                    if character != "*"
                )

                current_group.rules.append(
                    RobotsRule(
                        directive=directive,
                        pattern=value,
                        line_number=line_number,
                        specificity=specificity,
                    )
                )

                continue

            # ------------------------------------------------
            # Crawl-delay extension.
            # ------------------------------------------------

            if directive == "crawl-delay":

                try:
                    delay = float(value)

                    if not math.isfinite(delay) or delay < 0:
                        raise ValueError(
                            "Crawl delay must be finite and non-negative."
                        )

                    current_group.crawl_delay = delay

                except ValueError:
                    policy.warnings.append(
                        f"Invalid Crawl-delay at line {line_number}."
                    )

                continue

            # ------------------------------------------------
            # Request-rate extension.
            # ------------------------------------------------

            if directive == "request-rate":

                match = re.fullmatch(
                    r"\s*(\d+)\s*/\s*(\d+(?:\.\d+)?)\s*",
                    value,
                )

                if not match:
                    policy.warnings.append(
                        f"Invalid Request-rate at line {line_number}."
                    )
                    continue

                requests = int(match.group(1))

                seconds = float(match.group(2))

                if (
                    requests < 1
                    or not math.isfinite(seconds)
                    or seconds <= 0
                ):
                    policy.warnings.append(
                        f"Invalid Request-rate at line {line_number}."
                    )
                    continue

                current_group.request_rate = (
                    requests,
                    seconds,
                )

                continue

            # Unknown directives are deliberately ignored.

        policy.groups = groups

        policy.sitemap_urls = list(
            dict.fromkeys(policy.sitemap_urls)
        )

        self._select_applicable_policy(policy)

        return policy

    # --------------------------------------------------------
    # USER-AGENT MATCHING
    # --------------------------------------------------------

    @staticmethod
    def _product_token(
        user_agent: str,
    ) -> str:
        """Return normalized User-Agent text for product-token matching."""

        return user_agent.strip().casefold()

    @classmethod
    def _matching_groups(
        cls,
        groups: list[RobotsGroup],
        user_agent: str,
    ) -> list[RobotsGroup]:
        """
        Select groups for the configured crawler.

        Specific product-token matches take precedence over '*'.

        All groups matching the same most-specific product token
        are combined.
        """

        token = cls._product_token(user_agent)

        exact_matches = []

        wildcard_matches = []

        for group in groups:

            for agent in group.user_agents:

                agent = agent.casefold()

                if agent == "*":
                    wildcard_matches.append(group)

                elif agent and agent in token:
                    exact_matches.append(
                        (len(agent), group)
                    )

        if exact_matches:

            best_specificity = max(
                specificity
                for specificity, _ in exact_matches
            )

            selected = [
                group
                for specificity, group in exact_matches
                if specificity == best_specificity
            ]

            return list({
                id(group): group
                for group in selected
            }.values())

        return list({
            id(group): group
            for group in wildcard_matches
        }.values())

    @classmethod
    def _select_applicable_policy(
        cls,
        policy: RobotsPolicy,
    ) -> None:
        """Combine the selected user-agent groups."""

        matching = cls._matching_groups(
            policy.groups,
            policy.user_agent,
        )

        policy._applicable_groups = matching

        if not matching:
            policy.crawl_delay = None
            policy.request_rate = None
            return

        rules = [
            rule
            for group in matching
            for rule in group.rules
        ]

        policy._applicable_rules = rules

        delays = [
            group.crawl_delay
            for group in matching
            if group.crawl_delay is not None
        ]

        rates = [
            group.request_rate
            for group in matching
            if group.request_rate is not None
        ]

        # Conservative delay: use the largest declared delay.
        policy.crawl_delay = (
            max(delays)
            if delays
            else None
        )

        # Conservative rate: use the slowest declared rate.
        if rates:

            policy.request_rate = min(
                rates,
                key=lambda item: item[0] / item[1],
            )

        else:
            policy.request_rate = None

    # --------------------------------------------------------
    # RULE MATCHING
    # --------------------------------------------------------

    @staticmethod
    def _rule_to_regex(
        pattern: str,
    ) -> re.Pattern[str]:
        """
        Convert robots pattern into a regular expression.

        '*' matches any sequence.

        '$' anchors the end of the URL path.

        Other characters are treated literally.
        """

        anchored = pattern.endswith("$")

        if anchored:
            pattern = pattern[:-1]

        pieces = []

        for character in pattern:

            if character == "*":
                pieces.append(".*")

            else:
                pieces.append(
                    re.escape(character)
                )

        expression = "^" + "".join(pieces)

        if anchored:
            expression += "$"

        return re.compile(expression)

    @classmethod
    def _rule_matches(
        cls,
        rule: RobotsRule,
        path: str,
    ) -> bool:
        """Determine whether one robots rule matches a URL path."""

        try:
            pattern = cls._rule_to_regex(
                rule.pattern
            )

            return bool(
                pattern.search(path)
            )

        except re.error:
            return False

    @classmethod
    def evaluate(
        cls,
        policy: RobotsPolicy,
        url: str,
    ) -> RobotsDecision:
        """
        Evaluate whether a URL is allowed.

        The most-specific matching rule wins.

        If two matching rules have equal specificity,
        Allow takes precedence over Disallow.

        No matching rule means allowed.
        """

        try:
            parsed = urlsplit(url)

            path = parsed.path or "/"

            # RFC 9309 matching includes the URI query component.
            if parsed.query:
                path += "?" + parsed.query

        except ValueError:
            return RobotsDecision(
                url=url,
                allowed=False,
                status="unknown",
                reason="invalid_url",
                user_agent=policy.user_agent,
                robots_url=policy.robots_url,
                robots_http_status=policy.http_status,
            )

        if policy.retrieval_status == "unreachable":

            return RobotsDecision(
                url=url,
                allowed=False,
                status="unknown",
                reason="robots_unreachable_fail_closed",
                user_agent=policy.user_agent,
                robots_url=policy.robots_url,
                robots_http_status=policy.http_status,
                warnings=tuple(policy.warnings),
            )

        if policy.retrieval_status == "not_fetched":

            return RobotsDecision(
                url=url,
                allowed=False,
                status="unknown",
                reason="robots_not_retrieved",
                user_agent=policy.user_agent,
                robots_url=policy.robots_url,
                robots_http_status=policy.http_status,
            )

        if policy.retrieval_status == "protected":

            return RobotsDecision(
                url=url,
                allowed=False,
                status="unknown",
                reason="robots_access_denied_fail_closed",
                user_agent=policy.user_agent,
                robots_url=policy.robots_url,
                robots_http_status=policy.http_status,
                warnings=tuple(policy.warnings),
            )

        if policy.retrieval_status == "unavailable":

            return RobotsDecision(
                url=url,
                allowed=True,
                status="allowed",
                reason="robots_file_unavailable",
                user_agent=policy.user_agent,
                robots_url=policy.robots_url,
                robots_http_status=policy.http_status,
                warnings=tuple(policy.warnings),
            )

        matching_rules = []

        for rule in getattr(
            policy,
            "_applicable_rules",
            [],
        ):

            if cls._rule_matches(rule, path):
                matching_rules.append(rule)

        if not matching_rules:

            return RobotsDecision(
                url=url,
                allowed=True,
                status="allowed",
                reason="no_matching_rule",
                user_agent=policy.user_agent,
                robots_url=policy.robots_url,
                robots_http_status=policy.http_status,
                warnings=tuple(policy.warnings),
            )

        # Highest specificity wins.
        highest = max(
            rule.specificity
            for rule in matching_rules
        )

        best_rules = [
            rule
            for rule in matching_rules
            if rule.specificity == highest
        ]

        # Allow wins equal-specificity ties.
        selected = next(
            (
                rule
                for rule in best_rules
                if rule.directive == "allow"
            ),
            best_rules[0],
        )

        allowed = selected.directive == "allow"

        return RobotsDecision(
            url=url,
            allowed=allowed,
            status="allowed" if allowed else "disallowed",
            reason=(
                "matched_allow_rule"
                if allowed
                else "matched_disallow_rule"
            ),
            user_agent=policy.user_agent,
            robots_url=policy.robots_url,
            matched_rule=selected,
            robots_http_status=policy.http_status,
            warnings=tuple(policy.warnings),
        )


# ============================================================
# ROBOTS MANAGER
# ============================================================


class RobotsManager:
    """
    Retrieve, cache and evaluate robots.txt policies.

    Async interface:

        manager = RobotsManager(settings)

        policy = await manager.get_policy(
            "https://example.com/products/"
        )

        decision = await manager.check_url(
            "https://example.com/private/"
        )

        if decision.allowed:
            print("Crawling permitted")

    An externally managed httpx.AsyncClient can be injected.

    The manager never closes an externally owned client.
    """

    def __init__(
        self,
        settings: Any = None,
        *,
        user_agent: str | None = None,
        client: httpx.AsyncClient | None = None,
    ) -> None:

        self.settings = settings or {}

        self.user_agent = str(
            user_agent
            or _setting(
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
            raise RobotsConfigurationError(
                "Crawler user-agent cannot be empty."
            )

        self.timeout = _positive_number(
            _setting(
                self.settings,
                (
                    "robots_timeout",
                    "request_timeout",
                    "timeout",
                ),
                DEFAULT_TIMEOUT,
            ),
            "robots_timeout",
        )

        self.cache_ttl = _positive_number(
            _setting(
                self.settings,
                "robots_cache_ttl",
                DEFAULT_CACHE_TTL,
            ),
            "robots_cache_ttl",
            allow_zero=True,
        )

        self.error_cache_ttl = _positive_number(
            _setting(
                self.settings,
                "robots_error_cache_ttl",
                DEFAULT_CACHE_ERRORS_TTL,
            ),
            "robots_error_cache_ttl",
            allow_zero=True,
        )

        self.max_redirects = int(
            _setting(
                self.settings,
                "robots_max_redirects",
                DEFAULT_MAX_REDIRECTS,
            )
        )

        if self.max_redirects < 0:
            raise RobotsConfigurationError(
                "robots_max_redirects cannot be negative."
            )

        self.max_robots_bytes = int(
            _setting(
                self.settings,
                "max_robots_bytes",
                DEFAULT_MAX_ROBOTS_BYTES,
            )
        )

        if self.max_robots_bytes < 1:
            raise RobotsConfigurationError(
                "max_robots_bytes must be positive."
            )

        self.max_rules = int(
            _setting(
                self.settings,
                "max_robots_rules",
                DEFAULT_MAX_RULES,
            )
        )

        self.respect_robots = _strict_bool(
            _setting(
                self.settings,
                "respect_robots",
                DEFAULT_RESPECT_ROBOTS,
            ),
            "respect_robots",
        )

        self.fail_closed = _strict_bool(
            _setting(
                self.settings,
                "robots_fail_closed",
                DEFAULT_FAIL_CLOSED,
            ),
            "robots_fail_closed",
        )

        self.parser = RobotsParser(
            max_rules=self.max_rules
        )

        self._client = client

        self._owns_client = False

        self._cache: dict[str, RobotsPolicy] = {}

        self._cache_lock = threading.RLock()

        self._origin_locks: dict[str, asyncio.Lock] = {}

        self._origin_locks_lock = threading.Lock()

        self._statistics = defaultdict(int)

    # ========================================================
    # URL AND ORIGIN HELPERS
    # ========================================================

    @staticmethod
    def _origin_from_url(
        url: str,
    ) -> str:
        """Return normalized scheme and authority."""

        try:
            parsed = urlsplit(url)

            scheme = parsed.scheme.lower()

            if scheme not in SUPPORTED_SCHEMES:
                raise ValueError(
                    "Only HTTP and HTTPS URLs are supported."
                )

            if not parsed.hostname:
                raise ValueError(
                    "URL must include a hostname."
                )

            # Accessing port validates malformed ports.
            port = parsed.port

            host = parsed.hostname.encode(
                "idna"
            ).decode("ascii").lower()

            if ":" in host:
                host = f"[{host}]"

            authority = host

            if port is not None:
                default_port = (
                    80 if scheme == "http" else 443
                )

                if port != default_port:
                    authority += f":{port}"

            return f"{scheme}://{authority}"

        except (ValueError, UnicodeError) as exc:
            raise RobotsError(
                f"Invalid robots origin for {url!r}: {exc}"
            ) from exc

    @classmethod
    def robots_url_for(
        cls,
        url: str,
    ) -> str:
        """Construct the origin's robots.txt URL."""

        origin = cls._origin_from_url(url)

        return origin + "/robots.txt"

    def _origin_lock(
        self,
        origin: str,
    ) -> asyncio.Lock:
        """Return one asynchronous lock per origin."""

        with self._origin_locks_lock:

            lock = self._origin_locks.get(origin)

            if lock is None:
                lock = asyncio.Lock()

                self._origin_locks[origin] = lock

            return lock

    # ========================================================
    # HTTP CLIENT LIFECYCLE
    # ========================================================

    async def _get_client(self) -> httpx.AsyncClient:
        """Get or create the HTTP client."""

        if self._client is not None:
            return self._client

        self._client = httpx.AsyncClient(
            timeout=httpx.Timeout(self.timeout),
            follow_redirects=True,
            max_redirects=self.max_redirects,
            headers={
                "User-Agent": self.user_agent,
                "Accept": "text/plain, */*",
            },
        )

        self._owns_client = True

        return self._client

    async def close(self) -> None:
        """Close only a client owned by this manager."""

        if self._owns_client and self._client is not None:

            await self._client.aclose()

            self._client = None

            self._owns_client = False

    async def __aenter__(self) -> "RobotsManager":
        return self

    async def __aexit__(
        self,
        exc_type: Any,
        exc_value: Any,
        traceback: Any,
    ) -> None:
        await self.close()

    # ========================================================
    # CACHE
    # ========================================================

    def _cache_is_valid(
        self,
        policy: RobotsPolicy,
    ) -> bool:
        """Check policy cache expiration."""

        if policy.expires_at is None:
            return False

        return time.time() < policy.expires_at

    def _get_cached(
        self,
        origin: str,
    ) -> RobotsPolicy | None:
        """Return a valid cached policy."""

        with self._cache_lock:

            policy = self._cache.get(origin)

            if policy is None:
                return None

            if not self._cache_is_valid(policy):

                self._cache.pop(origin, None)

                return None

            self._statistics["cache_hits"] += 1

            return policy

    def _store_cache(
        self,
        origin: str,
        policy: RobotsPolicy,
    ) -> None:
        """Store policy with appropriate expiration."""

        ttl = (
            self.cache_ttl
            if policy.retrieval_status in {
                "success",
                "unavailable",
            }
            else self.error_cache_ttl
        )

        policy.expires_at = time.time() + ttl

        with self._cache_lock:
            self._cache[origin] = policy

    def clear_cache(
        self,
        url: str | None = None,
    ) -> None:
        """Clear one origin or the complete robots cache."""

        with self._cache_lock:

            if url is None:
                self._cache.clear()

            else:
                origin = self._origin_from_url(url)

                self._cache.pop(
                    origin,
                    None,
                )

    # ========================================================
    # RETRIEVAL
    # ========================================================

    async def get_policy(
        self,
        url: str,
        *,
        force_refresh: bool = False,
    ) -> RobotsPolicy:
        """
        Retrieve and parse robots.txt for a URL's origin.

        Concurrent requests to the same origin share one retrieval.

        HTTP outcomes:

        2xx:
            Parse robots.txt.

        404 / 410:
            Treat robots.txt as unavailable.

        401 / 403:
            Treat access denial conservatively as unknown.

        429:
            Treat as temporary restriction and fail closed.

        5xx:
            Treat robots.txt as unreachable and fail closed.

        Network errors:
            Treat as unreachable and fail closed.
        """

        origin = self._origin_from_url(url)

        robots_url = origin + "/robots.txt"

        if not force_refresh:

            cached = self._get_cached(origin)

            if cached is not None:
                return cached

        lock = self._origin_lock(origin)

        async with lock:

            if not force_refresh:

                cached = self._get_cached(origin)

                if cached is not None:
                    return cached

            self._statistics["fetch_attempts"] += 1

            try:

                client = await self._get_client()

                async with client.stream(
                    "GET",
                    robots_url,
                    follow_redirects=True,
                ) as response:

                    status = response.status_code

                    response_url = str(response.url)

                    body = bytearray()

                    if (
                        ROBOTS_SUCCESS_MIN
                        <= status
                        < ROBOTS_SUCCESS_MAX
                    ):

                        async for chunk in response.aiter_bytes():

                            body.extend(chunk)

                            if len(body) > self.max_robots_bytes:
                                raise RobotsFetchError(
                                    "robots.txt exceeds configured "
                                    "maximum response size."
                                )

                    policy = self._handle_response(
                        origin=origin,
                        robots_url=robots_url,
                        response_url=response_url,
                        status=status,
                        content=bytes(body),
                    )

            except httpx.TooManyRedirects as exc:

                policy = self._unreachable_policy(
                    origin,
                    robots_url,
                    "robots_redirect_limit_exceeded",
                    str(exc),
                )

            except httpx.TimeoutException as exc:

                policy = self._unreachable_policy(
                    origin,
                    robots_url,
                    "robots_request_timeout",
                    str(exc),
                )

            except httpx.RequestError as exc:

                policy = self._unreachable_policy(
                    origin,
                    robots_url,
                    "robots_network_error",
                    str(exc),
                )

            except RobotsFetchError as exc:

                policy = self._unreachable_policy(
                    origin,
                    robots_url,
                    "robots_response_limit_exceeded",
                    str(exc),
                )

            except Exception as exc:

                policy = self._unreachable_policy(
                    origin,
                    robots_url,
                    "robots_unexpected_error",
                    str(exc),
                )

            self._store_cache(
                origin,
                policy,
            )

            return policy

    # ========================================================
    # HTTP RESPONSE INTERPRETATION
    # ========================================================

    def _handle_response(
        self,
        *,
        origin: str,
        robots_url: str,
        response_url: str,
        status: int,
        content: bytes,
    ) -> RobotsPolicy:
        """Interpret HTTP status and create the correct policy."""

        if (
            ROBOTS_SUCCESS_MIN
            <= status
            < ROBOTS_SUCCESS_MAX
        ):

            policy = self.parser.parse(
                content,
                origin=origin,
                robots_url=robots_url,
                user_agent=self.user_agent,
                http_status=status,
            )

            policy.source_url = response_url

            self._statistics["successful_fetches"] += 1

            return policy

        if status in ROBOTS_AVAILABLE_STATUSES:

            self._statistics["unavailable_fetches"] += 1

            return RobotsPolicy(
                origin=origin,
                robots_url=robots_url,
                user_agent=self.user_agent,
                http_status=status,
                retrieval_status="unavailable",
                fetched_at=time.time(),
                source_url=response_url,
                warnings=[
                    "Robots file is unavailable. "
                    "No robots restrictions were supplied."
                ],
            )

        if status in ROBOTS_PROTECTED_STATUSES:

            self._statistics["protected_fetches"] += 1

            return RobotsPolicy(
                origin=origin,
                robots_url=robots_url,
                user_agent=self.user_agent,
                http_status=status,
                retrieval_status="protected",
                fetched_at=time.time(),
                source_url=response_url,
                error=f"HTTP {status}",
                warnings=[
                    "Access restriction or rate limit encountered. "
                    "Crawling is conservatively blocked."
                ],
            )

        if 400 <= status < 500:

            # RFC 9309 treats other 4xx responses as unavailable.
            # Record the exact status for transparency.
            self._statistics["unavailable_fetches"] += 1

            return RobotsPolicy(
                origin=origin,
                robots_url=robots_url,
                user_agent=self.user_agent,
                http_status=status,
                retrieval_status="unavailable",
                fetched_at=time.time(),
                source_url=response_url,
                warnings=[
                    f"Robots endpoint returned HTTP {status}; "
                    "treated as unavailable under RFC 9309."
                ],
            )

        # 5xx and other unexpected server responses fail closed.
        return self._unreachable_policy(
            origin,
            robots_url,
            "robots_server_error",
            f"HTTP {status}",
            http_status=status,
        )

    def _unreachable_policy(
        self,
        origin: str,
        robots_url: str,
        reason: str,
        error: str,
        *,
        http_status: int | None = None,
    ) -> RobotsPolicy:
        """Create a fail-closed policy for retrieval failures."""

        self._statistics["failed_fetches"] += 1

        return RobotsPolicy(
            origin=origin,
            robots_url=robots_url,
            user_agent=self.user_agent,
            http_status=http_status,
            retrieval_status="unreachable",
            fetched_at=time.time(),
            error=f"{reason}: {error}",
            warnings=[
                "Robots policy could not be established. "
                "Crawling is blocked by the default fail-closed policy."
            ],
        )

    # ========================================================
    # PERMISSION DECISIONS
    # ========================================================

    async def check_url(
        self,
        url: str,
        *,
        force_refresh: bool = False,
    ) -> RobotsDecision:
        """
        Retrieve applicable policy and evaluate one URL.

        If respect_robots=False, the decision is explicitly
        marked as an override rather than silently bypassing rules.
        """

        try:
            origin = self._origin_from_url(url)

        except RobotsError:

            return RobotsDecision(
                url=url,
                allowed=False,
                status="unknown",
                reason="invalid_url",
                user_agent=self.user_agent,
                robots_url="",
            )

        if not self.respect_robots:

            self._statistics["overrides"] += 1

            return RobotsDecision(
                url=url,
                allowed=True,
                status="allowed",
                reason="robots_policy_explicitly_disabled",
                user_agent=self.user_agent,
                robots_url=origin + "/robots.txt",
                warnings=(
                    "Robots restrictions were explicitly disabled "
                    "by configuration.",
                ),
            )

        policy = await self.get_policy(
            url,
            force_refresh=force_refresh,
        )

        decision = self.parser.evaluate(
            policy,
            url,
        )

        if not self.fail_closed and decision.status == "unknown":

            decision = RobotsDecision(
                url=url,
                allowed=True,
                status="allowed",
                reason="unknown_policy_allowed_by_explicit_override",
                user_agent=self.user_agent,
                robots_url=policy.robots_url,
                robots_http_status=policy.http_status,
                warnings=(
                    "Fail-closed behavior was explicitly disabled.",
                    *policy.warnings,
                ),
            )

        with self._cache_lock:

            if decision.allowed:
                self._statistics["allowed_decisions"] += 1

            elif decision.status == "disallowed":
                self._statistics["disallowed_decisions"] += 1

            else:
                self._statistics["unknown_decisions"] += 1

        return decision

    async def can_fetch(
        self,
        url: str,
    ) -> bool:
        """
        Convenience method returning only the permission boolean.

        For diagnostics and reports, prefer check_url().
        """

        decision = await self.check_url(url)

        return decision.allowed

    # ========================================================
    # SITEMAP DISCOVERY
    # ========================================================

    async def get_sitemaps(
        self,
        url: str,
    ) -> list[str]:
        """
        Return Sitemap directives from robots.txt.

        Sitemap declarations are not restricted to one
        user-agent group.

        Sitemap URL scope validation belongs to URLManager.
        """

        policy = await self.get_policy(url)

        return list(policy.sitemap_urls)

    # ========================================================
    # CRAWL RATE INFORMATION
    # ========================================================

    async def get_crawl_delay(
        self,
        url: str,
    ) -> float | None:
        """Return the applicable Crawl-delay extension."""

        policy = await self.get_policy(url)

        return policy.crawl_delay

    async def get_request_rate(
        self,
        url: str,
    ) -> tuple[int, float] | None:
        """
        Return request-rate as (requests, seconds).

        The scheduler is responsible for enforcing the rate.
        """

        policy = await self.get_policy(url)

        if policy.request_rate is None:
            return None

        requests, seconds = policy.request_rate

        return requests, seconds

    # ========================================================
    # POLICY EXPORT
    # ========================================================

    async def get_policy_report(
        self,
        url: str,
        *,
        force_refresh: bool = False,
    ) -> dict[str, Any]:
        """Return policy details suitable for diagnostics/reporting."""

        policy = await self.get_policy(
            url,
            force_refresh=force_refresh,
        )

        return policy.to_dict()

    def get_statistics(self) -> dict[str, int]:
        """Return robots manager operational statistics."""

        with self._cache_lock:

            return {
                "cached_origins": len(self._cache),
                **dict(self._statistics),
            }


# ============================================================
# CONVENIENCE FACTORY
# ============================================================


def create_robots_manager(
    settings: Any = None,
    *,
    user_agent: str | None = None,
    client: httpx.AsyncClient | None = None,
) -> RobotsManager:
    """Create a configured RobotsManager."""

    return RobotsManager(
        settings,
        user_agent=user_agent,
        client=client,
    )


# ============================================================
# PUBLIC EXPORTS
# ============================================================


__all__ = [
    "RobotsRule",
    "RobotsGroup",
    "RobotsDecision",
    "RobotsPolicy",
    "RobotsParser",
    "RobotsManager",
    "RobotsError",
    "RobotsFetchError",
    "RobotsParseError",
    "RobotsConfigurationError",
    "create_robots_manager",
]
