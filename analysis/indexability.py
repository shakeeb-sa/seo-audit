
"""
SEO Auditor - Indexability Analysis Engine.

File: analysis/indexability.py
Module: F040

Responsibilities:
- Evaluate page indexability using HTTP status.
- Parse HTML meta robots directives.
- Parse bot-specific meta robots directives.
- Parse X-Robots-Tag response headers.
- Support multiple and repeated X-Robots-Tag headers.
- Evaluate robots.txt permission observations.
- Respect the configured crawler user agent.
- Apply restrictive directive precedence.
- Detect conflicting indexing signals.
- Preserve raw evidence and source information.
- Explain every indexability decision.
- Produce normalized, export-ready results.
- Support individual pages and batch analysis.

Architecture:
- This module performs analysis only.
- It does not fetch pages.
- It does not retrieve robots.txt.
- It does not parse HTML documents.
- It does not independently crawl canonical destinations.
- It does not generate reports or Excel files.

Important SEO rules:
- robots.txt disallow is not equivalent to noindex.
- nofollow is not equivalent to noindex.
- HTTP X-Robots-Tag noindex is a restrictive signal.
- HTML and HTTP noindex signals are both considered.
- A restrictive applicable directive takes precedence.
- Redirects must not be treated as indexable page content.
- Unknown evidence must remain unknown.
- Access restrictions must not be bypassed.

Dependencies:
- Python standard library only.
"""

from __future__ import annotations

import logging
import re

from dataclasses import asdict, dataclass, field
from enum import Enum
from typing import Any, Iterable, Mapping, Sequence


LOGGER = logging.getLogger(__name__)


# ============================================================
# CONSTANTS
# ============================================================

INDEXABILITY_SCHEMA_VERSION = "1.0"

VALID_INDEXABILITY_STATUSES = {
    "indexable",
    "non_indexable",
    "blocked",
    "unknown",
}

VALID_ROBOTS_DECISIONS = {
    "allowed",
    "disallowed",
    "unknown",
}

NON_INDEXABLE_HTTP_CODES = {
    404,
    410,
}

REDIRECT_HTTP_CODES = {
    300,
    301,
    302,
    303,
    304,
    305,
    307,
    308,
}

SERVER_ERROR_RANGE = range(
    500,
    600,
)

AUTH_RESTRICTED_CODES = {
    401,
    403,
}

RATE_LIMITED_HTTP_CODES = {
    429,
}

TEMPORARY_HTTP_CODES = {
    408,
    425,
}

NOINDEX_TOKENS = {
    "noindex",
}

NOFOLLOW_TOKENS = {
    "nofollow",
}

KNOWN_ROBOTS_TOKENS = {
    "all",
    "none",
    "index",
    "noindex",
    "follow",
    "nofollow",
    "noarchive",
    "nocache",
    "nosnippet",
    "max-snippet",
    "max-image-preview",
    "max-video-preview",
    "notranslate",
    "noimageindex",
    "unavailable_after",
    "indexifembedded",
    "notranslate",
}

BOT_ALIASES = {
    "google": (
        "googlebot",
        "google-inspectiontool",
    ),
    "googlebot": (
        "googlebot",
    ),
    "bing": (
        "bingbot",
    ),
    "bingbot": (
        "bingbot",
    ),
    "yandex": (
        "yandexbot",
    ),
    "duckduckgo": (
        "duckduckbot",
    ),
}

BOT_IDENTIFIERS = {
    "googlebot",
    "googlebot-news",
    "google-inspectiontool",
    "bingbot",
    "yandexbot",
    "duckduckbot",
    "baiduspider",
    "facebookexternalhit",
    "twitterbot",
    "applebot",
    "slurp",
}


# ============================================================
# ENUMERATIONS
# ============================================================

class IndexabilityStatus(str, Enum):
    """Final indexability assessment."""

    INDEXABLE = "indexable"
    NON_INDEXABLE = "non_indexable"
    BLOCKED = "blocked"
    UNKNOWN = "unknown"


class RobotsDecision(str, Enum):
    """Observed robots.txt permission."""

    ALLOWED = "allowed"
    DISALLOWED = "disallowed"
    UNKNOWN = "unknown"


class DirectiveSource(str, Enum):
    """Origin of an indexing directive."""

    META_ROBOTS = "meta_robots"
    BOT_META_ROBOTS = "bot_meta_robots"
    X_ROBOTS_TAG = "x_robots_tag"
    HTTP_STATUS = "http_status"
    ROBOTS_TXT = "robots_txt"


# ============================================================
# GENERAL HELPERS
# ============================================================

def normalize_text(
    value: Any,
) -> str:
    """Normalize whitespace without changing the original value."""

    if value is None:
        return ""

    return re.sub(
        r"\s+",
        " ",
        str(value),
    ).strip()


def normalize_bot_name(
    value: Any,
) -> str:
    """Normalize a crawler or bot identifier."""

    return normalize_text(
        value
    ).lower()


def safe_int(
    value: Any,
) -> int | None:
    """Convert a value into an integer safely."""

    if value is None:
        return None

    if isinstance(value, bool):
        return None

    try:

        return int(value)

    except (
        ValueError,
        TypeError,
        OverflowError,
    ):

        return None


def json_safe(
    value: Any,
) -> Any:
    """Convert data into JSON-compatible representations."""

    if value is None:
        return None

    if isinstance(
        value,
        (str, int, float, bool),
    ):

        return value

    if isinstance(value, Enum):
        return value.value

    if hasattr(value, "to_dict"):

        try:

            return json_safe(
                value.to_dict()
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


def normalize_user_agent(
    user_agent: str | None,
) -> str:
    """Extract the configured user-agent product identifier."""

    value = normalize_text(
        user_agent
    ).lower()

    if not value:
        return "*"

    # Example:
    # SEOAuditorBot/1.0 (+https://example.com/bot)
    #
    # The first product token is used for directive matching.

    match = re.match(
        r"([a-z0-9_-]+)",
        value,
    )

    return (
        match.group(1)
        if match
        else value
    )


def unique_preserving_order(
    values: Iterable[str],
) -> list[str]:

    result = []

    seen = set()

    for value in values:

        if value not in seen:

            seen.add(value)

            result.append(value)

    return result


# ============================================================
# DATA MODELS
# ============================================================

@dataclass(slots=True)
class RobotsDirective:
    """
    One parsed robots directive.

    Examples:
        noindex
        nofollow
        none
        index
        follow
    """

    name: str

    value: str | None

    source: str

    user_agent: str | None = None

    raw_value: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(slots=True)
class IndexabilityEvidence:
    """Evidence used to determine indexability."""

    status_code: int | None = None

    response_url: str | None = None

    content_type: str | None = None

    meta_robots: list[str] = field(
        default_factory=list
    )

    bot_meta_robots: dict[str, list[str]] = field(
        default_factory=dict
    )

    x_robots_tag: list[str] = field(
        default_factory=list
    )

    robots_decision: str = "unknown"

    robots_user_agent: str | None = None

    robots_matched_rule: str | None = None

    robots_reason: str | None = None

    final_url: str | None = None

    redirect_location: str | None = None

    source_available: bool | None = None

    rendered_dom_available: bool | None = None

    evidence_sources: list[str] = field(
        default_factory=list
    )

    warnings: list[str] = field(
        default_factory=list
    )

    def to_dict(self) -> dict[str, Any]:
        return json_safe(
            asdict(self)
        )


@dataclass(slots=True)
class IndexabilityResult:
    """
    Complete indexability assessment for one page.

    The result contains:
    - Final classification.
    - Detailed explanation.
    - Applied directives.
    - Raw evidence.
    - Conflict information.
    - Robots access information.
    """

    page_id: str | None

    url: str | None

    indexability_status: str

    is_indexable: bool | None

    is_blocked: bool

    is_redirect: bool

    has_noindex: bool

    has_nofollow: bool

    robots_allowed: bool | None

    status_code: int | None

    reason: str

    reasons: list[str]

    directives: list[dict[str, Any]]

    conflicts: list[str]

    evidence: dict[str, Any]

    warnings: list[str]

    schema_version: str = INDEXABILITY_SCHEMA_VERSION

    def to_dict(self) -> dict[str, Any]:
        return json_safe(
            asdict(self)
        )


@dataclass(slots=True)
class IndexabilitySummary:
    """Aggregated indexability statistics."""

    total_pages: int

    indexable: int

    non_indexable: int

    blocked: int

    unknown: int

    with_noindex: int

    with_nofollow: int

    redirects: int

    robots_disallowed: int

    conflicting_signals: int

    by_status_code: dict[str, int]

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


# ============================================================
# HTTP HEADER HELPERS
# ============================================================

def get_header_values(
    headers: Any,
    header_name: str,
) -> list[str]:
    """
    Read a response header without assuming one header format.

    Supports:
    - Dictionary headers.
    - Case-insensitive header names.
    - Mapping-like objects.
    - Lists of (name, value) pairs.
    - Lists of repeated header values.
    """

    if headers is None:
        return []

    target = header_name.lower()

    values = []

    if isinstance(headers, Mapping):

        for key, value in headers.items():

            if str(key).lower() != target:
                continue

            if isinstance(value, (list, tuple)):

                values.extend(
                    str(item)
                    for item in value
                    if item is not None
                )

            elif value is not None:

                values.append(
                    str(value)
                )

        return values

    if isinstance(headers, (list, tuple)):

        for item in headers:

            if not isinstance(item, (list, tuple)):
                continue

            if len(item) < 2:
                continue

            name, value = item[0], item[1]

            if str(name).lower() == target:

                if value is not None:
                    values.append(str(value))

        return values

    getter = getattr(
        headers,
        "get_all",
        None,
    )

    if callable(getter):

        try:

            result = getter(
                header_name
            )

            if result:
                return [
                    str(item)
                    for item in result
                ]

        except Exception:
            pass

    getter = getattr(
        headers,
        "get",
        None,
    )

    if callable(getter):

        try:

            result = getter(
                header_name
            )

            if result is not None:
                return [str(result)]

        except Exception:
            pass

    return []


# ============================================================
# DIRECTIVE PARSING
# ============================================================

def parse_directive_tokens(
    raw_value: Any,
    *,
    source: str,
    user_agent: str | None = None,
) -> list[RobotsDirective]:
    """
    Parse robots directive values.

    Examples:
        noindex, nofollow
        index, follow
        none
        noindex, max-snippet:50

    Directive names are case-insensitive.
    """

    if raw_value is None:
        return []

    text = normalize_text(
        raw_value
    )

    if not text:
        return []

    directives = []

    # Robots directives are comma-separated.
    # Do not split on colons because values such as
    # unavailable_after contain additional information.

    tokens = re.split(
        r"\s*,\s*",
        text,
    )

    for token in tokens:

        token = normalize_text(
            token
        )

        if not token:
            continue

        name, separator, value = token.partition(":")

        normalized_name = normalize_text(
            name
        ).lower()

        normalized_value = (
            normalize_text(value)
            if separator
            else None
        )

        if not normalized_name:
            continue

        directives.append(
            RobotsDirective(
                name=normalized_name,
                value=normalized_value,
                source=source,
                user_agent=user_agent,
                raw_value=token,
            )
        )

    return directives


def parse_extracted_robots_directives(
    technical_data: Any,
) -> list[RobotsDirective]:
    """
    Parse structured robots directives produced by
    extraction/technical.py.

    Supports TechnicalPageData.to_dict() output.

    Generic robots directives apply to all crawlers.
    Bot-specific directives retain their user-agent.
    """

    if not isinstance(technical_data, Mapping):

        return []

    raw_directives = technical_data.get(
        "all_robots_directives",
        [],
    )

    if not isinstance(raw_directives, (list, tuple)):

        return []

    output = []

    for item in raw_directives:

        if not isinstance(item, Mapping):

            continue

        source = normalize_text(
            item.get("source", "meta_robots")
        ).lower()

        if source in {
            "source",
            "source_html",
            "rendered",
            "rendered_html",
        }:

            source = "meta_robots"

        elif source not in {
            "meta_robots",
            "bot_meta_robots",
            "x_robots_tag",
        }:

            source = "meta_robots"

        user_agent = normalize_bot_name(
            item.get("user_agent")
        )

        if user_agent in {
            "",
            "*",
            "robots",
        }:

            user_agent = None

        tokens = (
            item.get("effective_tokens")
            or item.get("directives")
            or item.get("raw_value")
            or ""
        )

        if isinstance(tokens, (list, tuple, set)):

            raw_value = ", ".join(
                str(token)
                for token in tokens
                if token is not None
            )

        else:

            raw_value = str(tokens)

        output.extend(
            parse_directive_tokens(
                raw_value,
                source=source,
                user_agent=user_agent,
            )
        )

    return output

def parse_meta_robots(
    meta_robots: Any,
    *,
    source: str = "meta_robots",
) -> list[RobotsDirective]:
    """
    Parse HTML meta robots values.

    Supports:
        "noindex,nofollow"
        ["noindex", "nofollow"]
        [{"content": "noindex"}]
    """

    if meta_robots is None:
        return []

    values = []

    if isinstance(meta_robots, str):

        values = [meta_robots]

    elif isinstance(meta_robots, Mapping):

        values = [
            meta_robots.get(
                "content",
                meta_robots.get(
                    "value",
                    "",
                ),
            )
        ]

    elif isinstance(meta_robots, Iterable):

        for item in meta_robots:

            if isinstance(item, Mapping):

                name = normalize_text(
                    item.get(
                        "name",
                        "robots",
                    )
                ).lower()

                content = item.get(
                    "content",
                    item.get(
                        "value",
                        "",
                    ),
                )

                if name == "robots":

                    values.append(content)

            else:

                values.append(item)

    directives = []

    for value in values:

        directives.extend(
            parse_directive_tokens(
                value,
                source=source,
            )
        )

    return directives


def parse_bot_specific_meta(
    bot_meta_robots: Any,
) -> dict[str, list[RobotsDirective]]:
    """
    Parse bot-specific meta directives.

    Supports:
    - String values.
    - Multiple directive values in lists or tuples.
    - Structured mappings containing content/value.
    - Repeated values for the same bot.

    Example:
        {
            "googlebot": ["noindex", "nofollow"],
            "bingbot": "nofollow"
        }
    """

    result: dict[str, list[RobotsDirective]] = {}

    if not isinstance(bot_meta_robots, Mapping):
        return result

    for bot, raw_values in bot_meta_robots.items():

        bot_name = normalize_bot_name(
            bot
        )

        if not bot_name:
            continue

        if isinstance(raw_values, Mapping):

            raw_values = raw_values.get(
                "content",
                raw_values.get("value", ""),
            )

        values = (
            list(raw_values)
            if isinstance(raw_values, (list, tuple, set))
            else [raw_values]
        )

        parsed: list[RobotsDirective] = []

        for raw_value in values:

            parsed.extend(
                parse_directive_tokens(
                    raw_value,
                    source="bot_meta_robots",
                    user_agent=bot_name,
                )
            )

        result.setdefault(bot_name, []).extend(parsed)

    return result


# ============================================================
# X-ROBOTS-TAG PARSING
# ============================================================

def parse_x_robots_tag(
    headers: Any,
) -> list[RobotsDirective]:
    """
    Parse one or multiple X-Robots-Tag headers.

    Examples:

        X-Robots-Tag: noindex
        X-Robots-Tag: googlebot: noindex
        X-Robots-Tag: noindex, nofollow
        X-Robots-Tag: bingbot: noindex

    Multiple header occurrences are preserved.
    """

    values = get_header_values(
        headers,
        "X-Robots-Tag",
    )

    directives = []

    for raw_value in values:

        raw = normalize_text(
            raw_value
        )

        if not raw:
            continue

        user_agent = None
        directive_value = raw

        # Bot-specific header syntax:
        # googlebot: noindex, nofollow

        match = re.match(
            r"^([a-z0-9_-]+)\s*:\s*(.+)$",
            raw,
            flags=re.IGNORECASE,
        )

        if match:

            user_agent = normalize_bot_name(
                match.group(1)
            )

            directive_value = match.group(2)

        directives.extend(
            parse_directive_tokens(
                directive_value,
                source="x_robots_tag",
                user_agent=user_agent,
            )
        )

    return directives


# ============================================================
# USER-AGENT MATCHING
# ============================================================

def get_matching_bot_names(
    user_agent: str | None,
) -> set[str]:
    """Return aliases used for matching bot-specific directives."""

    product = normalize_user_agent(
        user_agent
    )

    names = {
        product,
    }

    names.update(
        BOT_ALIASES.get(
            product,
            (),
        )
    )

    return names


def directive_applies(
    directive: RobotsDirective,
    *,
    user_agent: str | None,
) -> bool:
    """
    Determine whether a directive applies to the configured bot.

    General robots directives apply to every bot.

    Bot-specific directives apply only to matching user agents.
    """

    if directive.user_agent is None:
        return True

    configured_names = get_matching_bot_names(
        user_agent
    )

    target = normalize_bot_name(
        directive.user_agent
    )

    return (
        target in configured_names
        or target == "*"
    )


def select_applicable_directives(
    directives: Sequence[RobotsDirective],
    *,
    user_agent: str | None,
) -> list[RobotsDirective]:
    """
    Select the directives that apply to the configured bot.

    General and wildcard directives apply to every crawler.

    Matching bot-specific rules override general rules from
    the same directive source.

    HTTP and HTML sources are evaluated independently.
    """

    general = [
        item
        for item in directives
        if (
            item.user_agent is None
            or normalize_bot_name(item.user_agent) == "*"
        )
    ]

    specific = [
        item
        for item in directives
        if (
            item.user_agent is not None
            and normalize_bot_name(item.user_agent) != "*"
            and directive_applies(
                item,
                user_agent=user_agent,
            )
        )
    ]

    if not specific:
        return list(general)

    # Matching bot-specific directives take precedence over
    # general directives from the same source.

    specific_sources = {
        item.source
        for item in specific
    }

    selected_general = [
        item
        for item in general
        if item.source not in specific_sources
    ]

    return selected_general + specific


# ============================================================
# ROBOTS.TXT DECISION NORMALIZATION
# ============================================================

def normalize_robots_decision(
    robots_result: Any,
) -> tuple[str, str | None, str | None]:
    """
    Normalize a robots permission result.

    Supported inputs:

        "allowed"
        "disallowed"

        {
            "allowed": True,
            "matched_rule": "Disallow: /private"
        }

        {
            "decision": "disallowed",
            "reason": "Blocked by robots.txt"
        }

    Missing evidence remains unknown.

    This function does not parse robots.txt or independently
    calculate path matching.
    """

    if robots_result is None:

        return (
            "unknown",
            None,
            None,
        )

    if isinstance(robots_result, str):

        value = normalize_text(
            robots_result
        ).lower()

        aliases = {
            "allow": "allowed",
            "disallow": "disallowed",
            "true": "allowed",
            "false": "disallowed",
        }

        value = aliases.get(
            value,
            value,
        )

        if value in VALID_ROBOTS_DECISIONS:

            return (
                value,
                None,
                None,
            )

        return (
            "unknown",
            None,
            None,
        )

    if isinstance(robots_result, bool):

        return (
            "allowed" if robots_result else "disallowed",
            None,
            None,
        )

    if isinstance(robots_result, Mapping):

        explicit = robots_result.get(
            "decision",
            robots_result.get(
                "status"
            ),
        )

        if explicit is not None:

            normalized = normalize_text(
                explicit
            ).lower()

            aliases = {
                "allow": "allowed",
                "disallow": "disallowed",
            }

            normalized = aliases.get(
                normalized,
                normalized,
            )

            if normalized in VALID_ROBOTS_DECISIONS:

                return (
                    normalized,
                    robots_result.get(
                        "matched_rule"
                    ),
                    robots_result.get(
                        "reason"
                    ),
                )

        allowed = robots_result.get(
            "allowed"
        )

        if isinstance(allowed, bool):

            return (
                "allowed" if allowed else "disallowed",
                robots_result.get(
                    "matched_rule"
                ),
                robots_result.get(
                    "reason"
                ),
            )

        return (
            "unknown",
            robots_result.get(
                "matched_rule"
            ),
            robots_result.get(
                "reason"
            ),
        )

    # Support objects exposing permission attributes.

    allowed = getattr(
        robots_result,
        "allowed",
        None,
    )

    if isinstance(allowed, bool):

        return (
            "allowed" if allowed else "disallowed",
            getattr(
                robots_result,
                "matched_rule",
                None,
            ),
            getattr(
                robots_result,
                "reason",
                None,
            ),
        )

    return (
        "unknown",
        None,
        None,
    )


# ============================================================
# DIRECTIVE INTERPRETATION
# ============================================================

def interpret_directives(
    directives: Sequence[RobotsDirective],
) -> dict[str, Any]:
    """
    Interpret applicable directives.

    Only noindex controls the indexability classification.

    nofollow and other directives are retained as evidence.
    """

    tokens = [
        item.name.lower()
        for item in directives
    ]

    has_none = (
        "none" in tokens
    )

    has_noindex = (
        "noindex" in tokens
        or has_none
    )

    has_index = (
        "index" in tokens
    )

    has_nofollow = (
        "nofollow" in tokens
        or has_none
    )

    has_follow = (
        "follow" in tokens
    )

    conflicts = []

    if has_noindex and has_index:

        conflicts.append(
            "Both index and noindex directives were observed."
        )

    if has_nofollow and has_follow:

        conflicts.append(
            "Both follow and nofollow directives were observed."
        )

    return {
        "has_noindex": has_noindex,
        "has_index": has_index,
        "has_nofollow": has_nofollow,
        "has_follow": has_follow,
        "conflicts": conflicts,
        "tokens": unique_preserving_order(tokens),
    }


# ============================================================
# MAIN ANALYSIS ENGINE
# ============================================================

class IndexabilityAnalyzer:
    """
    Analyze indexability from extracted page evidence.

    Inputs are observations from:
    - extraction/technical.py
    - extraction/metadata.py
    - crawler/robots.py
    - crawler/fetcher.py
    - extraction/page_data.py

    This class does not perform network requests.
    """

    def __init__(
        self,
        *,
        user_agent: str = "SEOAuditorBot",
        treat_auth_restrictions_as_blocked: bool = True,
    ) -> None:

        self.user_agent = normalize_text(
            user_agent
        ) or "SEOAuditorBot"

        self.treat_auth_restrictions_as_blocked = (
            bool(treat_auth_restrictions_as_blocked)
        )

    # --------------------------------------------------------
    # MAIN PAGE ANALYSIS
    # --------------------------------------------------------

    def analyze(
        self,
        page: Mapping[str, Any] | Any,
        *,
        robots_result: Any = None,
        user_agent: str | None = None,
    ) -> IndexabilityResult:
        """
        Analyze one extracted page.

        Accepts dictionaries or objects.

        Common page fields:
            page_id
            requested_url
            normalized_url
            final_url
            status_code
            response_headers
            headers
            meta_robots
            robots_meta
            bot_meta_robots
            content_type
            extraction_status

        Robots evidence may be passed separately or supplied
        inside the page record as robots_decision/robots_result.
        """

        if page is None:

            return self._unknown_result(
                page_id=None,
                url=None,
                reason="No page data was supplied.",
            )

        configured_agent = (
            normalize_text(user_agent)
            if user_agent
            else self.user_agent
        )

        page_id = self._get(
            page,
            "page_id",
            "id",
        )

        url = self._get(
            page,
            "final_url",
            "requested_url",
            "normalized_url",
            "url",
        )

        # ----------------------------------------------------
        # CANONICAL PAGE OBSERVATIONS
        # ----------------------------------------------------

        http_observations = self._get(
            page,
            "http_observations",
            default={},
        )

        extraction_results = self._get(
            page,
            "extraction_results",
            default={},
        )

        if not isinstance(http_observations, Mapping):

            http_observations = {}

        if not isinstance(extraction_results, Mapping):

            extraction_results = {}

        status_code = safe_int(
            self._get(
                page,
                "status_code",
                "http_status",
                "response_status",
                default=self._get(
                    http_observations,
                    "status_code",
                ),
            )
        )

        headers = self._get(
            page,
            "response_headers",
            "headers",
        )

        if headers is None:

            headers = self._get(
                http_observations,
                "headers",
                default={},
            )

        content_type = self._get(
            page,
            "content_type",
            "mime_type",
            default=self._get(
                http_observations,
                "content_type",
            ),
        )

        meta_value = self._get(
            page,
            "meta_robots",
            "robots_meta",
            "meta_robots_content",
            "robots_directives",
        )

        bot_meta_value = self._get(
            page,
            "bot_meta_robots",
            "bot_specific_robots",
            default={},
        )

        # ----------------------------------------------------
        # TECHNICAL EXTRACTION RESULTS
        # ----------------------------------------------------

        technical_results = []

        direct_technical = extraction_results.get(
            "technical"
        )

        if isinstance(direct_technical, Mapping):

            technical_results.append(
                direct_technical
            )

        for source_name in (
            "source",
            "rendered",
        ):

            source_results = extraction_results.get(
                source_name,
                {},
            )

            if not isinstance(source_results, Mapping):

                continue

            technical_result = source_results.get(
                "technical"
            )

            if isinstance(technical_result, Mapping):

                technical_results.append(
                    technical_result
                )

        # Remove duplicate technical objects while preserving order.
        technical_results = list({
            id(item): item
            for item in technical_results
        }.values())

        # Recover robots permission from technical extraction
        # when it was not supplied directly.
        if robots_result is None:

            for technical_result in technical_results:

                candidate = technical_result.get(
                    "robots_permission"
                )

                if candidate is not None:

                    robots_result = candidate

                    break

        source_available = self._get(
            page,
            "source_html_available",
            default=None,
        )

        rendered_available = self._get(
            page,
            "rendered_dom_available",
            default=None,
        )

        extraction_status = normalize_text(
            self._get(
                page,
                "extraction_status",
                default="",
            )
        ).lower()

        final_url = self._get(
            page,
            "final_url",
        )

        redirect_location = self._get(
            page,
            "redirect_location",
            default=self._get(
                http_observations,
                "redirect_location",
            ),
        )

        # ----------------------------------------------------
        # PARSE DIRECTIVES
        # ----------------------------------------------------

        meta_directives = parse_meta_robots(
            meta_value
        )

        bot_directives = parse_bot_specific_meta(
            bot_meta_value
        )

        http_directives = parse_x_robots_tag(
            headers
        )

        # ----------------------------------------------------
        # PARSE NESTED TECHNICAL EXTRACTION DIRECTIVES
        # ----------------------------------------------------

        technical_directives = []

        for technical_result in technical_results:

            technical_directives.extend(
                parse_extracted_robots_directives(
                    technical_result
                )
            )

        # ----------------------------------------------------
        # COMBINE ALL DIRECTIVE SOURCES
        # ----------------------------------------------------

        all_directives = (
            meta_directives
            + technical_directives
            + http_directives
        )

        for values in bot_directives.values():

            all_directives.extend(
                values
            )

        # ----------------------------------------------------
        # SELECT APPLICABLE DIRECTIVES
        # ----------------------------------------------------

        applicable_directives = select_applicable_directives(
            all_directives,
            user_agent=configured_agent,
        )

        directive_result = interpret_directives(
            applicable_directives
        )

        # ----------------------------------------------------
        # ROBOTS.TXT PERMISSION
        # ----------------------------------------------------

        if robots_result is None:

            robots_result = self._get(
                page,
                "robots_result",
                "robots_decision",
                "robots_permission",
            )

        (
            robots_decision,
            robots_matched_rule,
            robots_reason,
        ) = normalize_robots_decision(
            robots_result
        )

        robots_allowed = (
            True
            if robots_decision == "allowed"
            else (
                False
                if robots_decision == "disallowed"
                else None
            )
        )



        # ----------------------------------------------------
        # EVIDENCE AND EXPLANATIONS
        # ----------------------------------------------------

        reasons = []

        warnings = []

        conflicts = list(
            directive_result["conflicts"]
        )

        has_noindex = (
            directive_result["has_noindex"]
        )

        has_nofollow = (
            directive_result["has_nofollow"]
        )

        is_redirect = (
            status_code in REDIRECT_HTTP_CODES
            and status_code != 304
        )

        is_blocked = (
            robots_decision == "disallowed"
        )

        status: str

        is_indexable: bool | None

        # ----------------------------------------------------
        # CASE 1: HTTP STATUS MISSING
        # ----------------------------------------------------

        if status_code is None:

            status = "unknown"

            is_indexable = None

            reasons.append(
                "HTTP status is unavailable; "
                "indexability cannot be confirmed."
            )

        # ----------------------------------------------------
        # CASE 2: HTTP 304
        # ----------------------------------------------------

        elif status_code == 304:

            status = "unknown"

            is_indexable = None

            reasons.append(
                "HTTP 304 indicates a cached representation; "
                "the stored page content and directives must "
                "be evaluated using the corresponding cached response."
            )

        # ----------------------------------------------------
        # CASE 3: AUTHENTICATION OR ACCESS DENIAL
        # ----------------------------------------------------

        elif (
            status_code in AUTH_RESTRICTED_CODES
            and self.treat_auth_restrictions_as_blocked
        ):

            status = "blocked"

            is_indexable = None

            reasons.append(
                f"HTTP {status_code} indicates restricted access. "
                "The page's indexability cannot be confirmed."
            )

            is_blocked = True

        # ----------------------------------------------------
        # CASE 4: HTTP RATE LIMITING
        # ----------------------------------------------------

        elif status_code in RATE_LIMITED_HTTP_CODES:

            status = "blocked"

            is_indexable = None

            is_blocked = True

            reasons.append(
                "HTTP 429 indicates that the server is "
                "rate-limiting requests. This is a crawler "
                "access restriction, not proof that the URL "
                "is non-indexable."
            )

        # ----------------------------------------------------
        # CASE 5: TEMPORARY CLIENT CONDITIONS
        # ----------------------------------------------------

        elif status_code in TEMPORARY_HTTP_CODES:

            status = "unknown"

            is_indexable = None

            reasons.append(
                f"HTTP {status_code} represents a temporary "
                "request condition. Indexability cannot be "
                "established from this response."
            )

        # ----------------------------------------------------
        # CASE 4: ROBOTS.TXT DISALLOW
        # ----------------------------------------------------

        elif robots_decision == "disallowed":

            status = "blocked"

            is_indexable = None

            reasons.append(
                "The configured crawler is disallowed "
                "by robots.txt."
            )

            reasons.append(
                "Robots.txt disallow does not prove that "
                "search engines cannot index the URL."
            )

        # ----------------------------------------------------
        # CASE 5: CLEAR NOINDEX DIRECTIVE
        # ----------------------------------------------------

        elif has_noindex:

            status = "non_indexable"

            is_indexable = False

            sources = unique_preserving_order(
                item.source
                for item in applicable_directives
                if item.name in {
                    "noindex",
                    "none",
                }
            )

            reasons.append(
                "An applicable noindex directive was found."
            )

            if sources:

                reasons.append(
                    "Restrictive directive source(s): "
                    + ", ".join(sources)
                    + "."
                )

            if status_code >= 400:

                warnings.append(
                    "A noindex directive was observed on "
                    "an HTTP error response. The HTTP status "
                    "also independently affects indexability."
                )

        # ----------------------------------------------------
        # CASE 6: REDIRECT
        # ----------------------------------------------------

        elif is_redirect:

            status = "non_indexable"

            is_indexable = False

            reasons.append(
                f"HTTP {status_code} is a redirect response. "
                "Evaluate the destination separately."
            )

            if redirect_location:

                reasons.append(
                    f"Redirect destination: {redirect_location}"
                )

        # ----------------------------------------------------
        # CASE 7: NOT FOUND / GONE
        # ----------------------------------------------------

        elif status_code in NON_INDEXABLE_HTTP_CODES:

            status = "non_indexable"

            is_indexable = False

            reasons.append(
                f"HTTP {status_code} indicates a missing "
                "or permanently removed resource."
            )

        # ----------------------------------------------------
        # CASE 8: SERVER ERROR
        # ----------------------------------------------------

        elif status_code in SERVER_ERROR_RANGE:

            status = "unknown"

            is_indexable = None

            reasons.append(
                f"HTTP {status_code} is a server error. "
                "The page's indexability cannot be established "
                "from this failed response."
            )

        # ----------------------------------------------------
        # OTHER CLIENT ERRORS
        # ----------------------------------------------------

        elif 400 <= status_code <= 499:

            status = "unknown"

            is_indexable = None

            reasons.append(
                f"HTTP {status_code} is a client error. "
                "The available response does not establish "
                "that the URL is permanently non-indexable."
            )

        # ----------------------------------------------------
        # CASE 10: SUCCESSFUL RESPONSE
        # ----------------------------------------------------

        elif 200 <= status_code <= 299:

            if (
                robots_decision == "unknown"
                and has_noindex is False
            ):

                warnings.append(
                    "Robots.txt permission was not supplied. "
                    "Indexability is evaluated from available "
                    "page evidence only."
                )

            if extraction_status in {
                "failed",
                "error",
                "fetch_failed",
                "parse_failed",
                "blocked",
            }:

                status = "unknown"

                is_indexable = None

                reasons.append(
                    "Page retrieval or extraction failed or was blocked; "
                    "required indexability evidence may be incomplete."
                )

            elif extraction_status in {
                "partial",
                "incomplete",
                "not_started",
                "not_checked",
                "not_available",
                "not_applicable",
                "pending",
            }:

                status = "unknown"

                is_indexable = None

                reasons.append(
                    "Indexability extraction is incomplete or has not been "
                    "performed. Missing directives cannot safely be "
                    "interpreted as an absence of noindex."
                )

                reasons.append(
                    "Page extraction is partial. "
                    "Missing directives cannot safely be "
                    "interpreted as an absence of noindex."
                )

            elif extraction_status in {
                "not_started",
                "not_run",
                "pending",
                "skipped",
            }:

                status = "unknown"

                is_indexable = None

                reasons.append(
                    "Page extraction has not been completed. "
                    "The absence of a noindex directive "
                    "cannot yet be established."
                )

                warnings.append(
                    "Indexability analysis requires completed "
                    "HTML extraction evidence."
                )

            elif (
                source_available is not True
                and rendered_available is not True
            ):

                status = "unknown"

                is_indexable = None

                reasons.append(
                    "Neither source HTML nor rendered DOM "
                    "has been confirmed available. "
                    "The absence of a noindex directive "
                    "cannot be established."
                )

                warnings.append(
                    "Indexability was not confirmed because "
                    "HTML extraction availability is unknown "
                    "or unavailable."
                )

            else:

                status = "indexable"

                is_indexable = True

                reasons.append(
                    "Successful HTTP response with no "
                    "applicable noindex directive in the "
                    "available evidence."
                )

                reasons.append(
                    "Successful HTTP response with no "
                    "applicable noindex directive in the "
                    "available evidence."
                )

        # ----------------------------------------------------
        # CASE 11: INFORMATIONAL / UNEXPECTED STATUS
        # ----------------------------------------------------

        else:

            status = "unknown"

            is_indexable = None

            reasons.append(
                f"HTTP {status_code} is not covered by "
                "the supported indexability rules."
            )

        # ----------------------------------------------------
        # DIRECTIVE WARNINGS
        # ----------------------------------------------------

        if has_nofollow:

            reasons.append(
                "A nofollow directive was found. "
                "It affects link-following behavior, not "
                "the page's noindex classification."
            )

        if has_noindex and is_redirect:

            conflicts.append(
                "A noindex directive and an HTTP redirect "
                "were observed together."
            )

        if has_noindex and robots_decision == "disallowed":

            conflicts.append(
                "A noindex directive was observed, but "
                "robots.txt disallows the crawler from "
                "accessing the URL. Search engines that "
                "cannot fetch the page may not see the directive."
            )

        if status_code in AUTH_RESTRICTED_CODES and has_noindex:

            conflicts.append(
                "The response is access-restricted and "
                "also contains a noindex observation. "
                "Verify whether the directive belongs to "
                "the actual page response or an intermediary."
            )

        if (
            status == "indexable"
            and content_type
            and "html" not in str(content_type).lower()
        ):

            warnings.append(
                "The response is not identified as HTML. "
                "Indexability may depend on resource type "
                "and additional content-specific signals."
            )

        if (
            status == "unknown"
            and extraction_status in {
                "partial",
                "incomplete",
                "failed",
                "error",
            }
        ):

            warnings.append(
                "Do not interpret missing extracted directives "
                "as proof that no restrictive directives exist."
            )

        # ----------------------------------------------------
        # EVIDENCE MODEL
        # ----------------------------------------------------

        evidence = IndexabilityEvidence(
            status_code=status_code,
            response_url=url,
            content_type=(
                str(content_type)
                if content_type is not None
                else None
            ),
            meta_robots=[
                str(item)
                for item in (
                    meta_value
                    if isinstance(meta_value, list)
                    else [meta_value]
                )
                if item is not None
            ],
            bot_meta_robots={
                str(key): (
                    [str(value)]
                    if isinstance(value, str)
                    else [
                        str(item)
                        for item in value
                    ]
                )
                for key, value in (
                    bot_meta_value.items()
                    if isinstance(bot_meta_value, Mapping)
                    else []
                )
            },
            x_robots_tag=get_header_values(
                headers,
                "X-Robots-Tag",
            ),
            robots_decision=robots_decision,
            robots_user_agent=configured_agent,
            robots_matched_rule=(
                str(robots_matched_rule)
                if robots_matched_rule is not None
                else None
            ),
            robots_reason=(
                str(robots_reason)
                if robots_reason is not None
                else None
            ),
            final_url=(
                str(final_url)
                if final_url is not None
                else None
            ),
            redirect_location=(
                str(redirect_location)
                if redirect_location is not None
                else None
            ),
            source_available=source_available,
            rendered_dom_available=rendered_available,
            evidence_sources=unique_preserving_order(
                [
                    item.source
                    for item in applicable_directives
                ]
                + (
                    ["http_status"]
                    if status_code is not None
                    else []
                )
                + (
                    ["robots_txt"]
                    if robots_decision != "unknown"
                    else []
                )
            ),
            warnings=warnings,
        )

        return IndexabilityResult(
            page_id=(
                str(page_id)
                if page_id is not None
                else None
            ),
            url=(
                str(url)
                if url is not None
                else None
            ),
            indexability_status=status,
            is_indexable=is_indexable,
            is_blocked=is_blocked,
            is_redirect=is_redirect,
            has_noindex=has_noindex,
            has_nofollow=has_nofollow,
            robots_allowed=robots_allowed,
            status_code=status_code,
            reason=reasons[0] if reasons else "No reason available.",
            reasons=reasons,
            directives=[
                item.to_dict()
                for item in applicable_directives
            ],
            conflicts=unique_preserving_order(
                conflicts
            ),
            evidence=evidence.to_dict(),
            warnings=unique_preserving_order(
                warnings
            ),
        )

    # --------------------------------------------------------
    # UNKNOWN RESULT
    # --------------------------------------------------------

    @staticmethod
    def _unknown_result(
        *,
        page_id: str | None,
        url: str | None,
        reason: str,
    ) -> IndexabilityResult:

        return IndexabilityResult(
            page_id=page_id,
            url=url,
            indexability_status="unknown",
            is_indexable=None,
            is_blocked=False,
            is_redirect=False,
            has_noindex=False,
            has_nofollow=False,
            robots_allowed=None,
            status_code=None,
            reason=reason,
            reasons=[reason],
            directives=[],
            conflicts=[],
            evidence=IndexabilityEvidence().to_dict(),
            warnings=[],
        )

    # --------------------------------------------------------
    # OBJECT / DICTIONARY ACCESS
    # --------------------------------------------------------

    @staticmethod
    def _get(
        obj: Any,
        *names: str,
        default: Any = None,
    ) -> Any:
        """
        Retrieve the first available non-None value.

        Supports mappings and ordinary objects.

        A present field containing None does not prevent
        fallback to the next requested field.
        """

        if isinstance(obj, Mapping):

            for name in names:

                if name in obj and obj[name] is not None:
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

    # --------------------------------------------------------
    # BATCH ANALYSIS
    # --------------------------------------------------------

    def analyze_many(
        self,
        pages: Iterable[
            Mapping[str, Any] | Any
        ],
        *,
        robots_results: Mapping[str, Any] | None = None,
    ) -> list[IndexabilityResult]:
        """
        Analyze multiple pages.

        robots_results may map page_id or URL to robots
        permission observations.
        """

        results = []

        robots_results = (
            robots_results or {}
        )

        for page in pages:

            page_id = self._get(
                page,
                "page_id",
                "id",
            )

            url = self._get(
                page,
                "final_url",
                "requested_url",
                "normalized_url",
                "url",
            )

            robots_result = (
                robots_results.get(
                    str(page_id)
                )
                if page_id is not None
                else None
            )

            if robots_result is None and url is not None:

                robots_result = robots_results.get(
                    str(url)
                )

            try:

                results.append(
                    self.analyze(
                        page,
                        robots_result=robots_result,
                    )
                )

            except Exception as exc:

                LOGGER.exception(
                    "Indexability analysis failed for %s",
                    url,
                )

                results.append(
                    self._unknown_result(
                        page_id=(
                            str(page_id)
                            if page_id is not None
                            else None
                        ),
                        url=(
                            str(url)
                            if url is not None
                            else None
                        ),
                        reason=(
                            "Indexability analysis failed: "
                            f"{type(exc).__name__}: {exc}"
                        ),
                    )
                )

        return results


# ============================================================
# SUMMARY AND AGGREGATION
# ============================================================

def summarize_indexability(
    results: Iterable[
        IndexabilityResult | Mapping[str, Any]
    ],
) -> IndexabilitySummary:
    """Aggregate indexability classifications."""

    counts = {
        "indexable": 0,
        "non_indexable": 0,
        "blocked": 0,
        "unknown": 0,
    }

    status_codes = {}

    with_noindex = 0

    with_nofollow = 0

    redirects = 0

    robots_disallowed = 0

    conflicting = 0

    total = 0

    for item in results:

        if isinstance(item, IndexabilityResult):

            data = item.to_dict()

        elif isinstance(item, Mapping):

            data = dict(item)

        else:

            continue

        total += 1

        status = data.get(
            "indexability_status",
            "unknown",
        )

        if status not in counts:

            status = "unknown"

        counts[status] += 1

        status_code = data.get(
            "status_code"
        )

        if status_code is not None:

            key = str(status_code)

            status_codes[key] = (
                status_codes.get(key, 0) + 1
            )

        with_noindex += bool(
            data.get(
                "has_noindex",
                False,
            )
        )

        with_nofollow += bool(
            data.get(
                "has_nofollow",
                False,
            )
        )

        redirects += bool(
            data.get(
                "is_redirect",
                False,
            )
        )

        evidence = data.get(
            "evidence",
            {},
        )

        if isinstance(evidence, Mapping):

            robots_disallowed += (
                evidence.get(
                    "robots_decision"
                )
                == "disallowed"
            )

        conflicting += bool(
            data.get(
                "conflicts",
                [],
            )
        )

    return IndexabilitySummary(
        total_pages=total,
        indexable=counts["indexable"],
        non_indexable=counts["non_indexable"],
        blocked=counts["blocked"],
        unknown=counts["unknown"],
        with_noindex=with_noindex,
        with_nofollow=with_nofollow,
        redirects=redirects,
        robots_disallowed=robots_disallowed,
        conflicting_signals=conflicting,
        by_status_code=dict(
            sorted(status_codes.items())
        ),
    )


# ============================================================
# CONVENIENCE API
# ============================================================

def analyze_indexability(
    page: Mapping[str, Any] | Any,
    *,
    user_agent: str = "SEOAuditorBot",
    robots_result: Any = None,
    robots_results: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """
    Analyze one page or multiple pages.

    Single-page input:
        Returns one normalized indexability result.

    Iterable input:
        Returns normalized results and an aggregate summary.

    robots_result:
        Optional robots permission for one page.

    robots_results:
        Optional mapping of page IDs or URLs to robots
        permission observations for batch analysis.
    """

    analyzer = IndexabilityAnalyzer(
        user_agent=user_agent
    )

    # --------------------------------------------------------
    # SINGLE-PAGE ANALYSIS
    # --------------------------------------------------------

    if (
        isinstance(page, Mapping)
        or page is None
        or isinstance(page, (str, bytes, bytearray))
        or not isinstance(page, Iterable)
    ):

        return analyzer.analyze(
            page,
            robots_result=robots_result,
        ).to_dict()

    # --------------------------------------------------------
    # BATCH ANALYSIS
    # --------------------------------------------------------

    results = analyzer.analyze_many(
        page,
        robots_results=robots_results,
    )

    normalized_results = [
        item.to_dict()
        for item in results
    ]

    summary = summarize_indexability(
        results
    )

    return {
        "results": normalized_results,
        "summary": summary.to_dict(),
        "total_pages": len(normalized_results),
    }


def analyze_pages(
    pages: Iterable[
        Mapping[str, Any] | Any
    ],
    *,
    user_agent: str = "SEOAuditorBot",
) -> list[dict[str, Any]]:
    """Analyze multiple pages and return dictionaries."""

    analyzer = IndexabilityAnalyzer(
        user_agent=user_agent
    )

    return [
        item.to_dict()
        for item in analyzer.analyze_many(
            pages
        )
    ]


def get_indexability_status(
    page: Mapping[str, Any] | Any,
    *,
    user_agent: str = "SEOAuditorBot",
) -> str:

    result = analyze_indexability(
        page,
        user_agent=user_agent,
    )

    return result[
        "indexability_status"
    ]


# ============================================================
# PUBLIC EXPORTS
# ============================================================

__all__ = [
    "IndexabilityStatus",
    "RobotsDecision",
    "DirectiveSource",
    "RobotsDirective",
    "IndexabilityEvidence",
    "IndexabilityResult",
    "IndexabilitySummary",
    "IndexabilityAnalyzer",
    "parse_directive_tokens",
    "parse_meta_robots",
    "parse_bot_specific_meta",
    "parse_x_robots_tag",
    "parse_extracted_robots_directives",
    "select_applicable_directives",
    "normalize_robots_decision",
    "interpret_directives",
    "get_header_values",
    "normalize_user_agent",
    "analyze_indexability",
    "analyze_pages",
    "get_indexability_status",
    "summarize_indexability",
    "INDEXABILITY_SCHEMA_VERSION",
    "VALID_INDEXABILITY_STATUSES",
]
