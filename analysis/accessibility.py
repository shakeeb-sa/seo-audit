
"""
SEO Auditor - Accessibility Analysis Engine.

File: analysis/accessibility.py
Module: F046

Responsibilities:
- Integrate with axe-playwright-python when installed.
- Accept raw axe-core JSON results.
- Support synchronous and asynchronous Playwright pages.
- Preserve detailed violation and affected-node records.
- Record axe rule IDs, impact, descriptions and help URLs.
- Preserve WCAG tags and other standards references.
- Record node HTML, selectors, targets and failure summaries.
- Separate violations, passes, incomplete and inapplicable results.
- Support configurable rule IDs, tags and impact filters.
- Support page sampling and explicit exclusions.
- Identify findings requiring manual accessibility review.
- Produce page-level and crawl-level summaries.
- Preserve scan provenance, limitations and diagnostics.

Architecture:
- This module does not crawl websites.
- Browser lifecycle belongs to crawler/renderer.py.
- This module receives an existing Playwright page or axe JSON.
- It does not modify the page or interact with page controls.
- It does not submit forms.
- It does not claim that automated checks establish WCAG compliance.

Important:
- An axe violation is an automated finding, not a complete legal
  or WCAG compliance determination.
- Incomplete axe results require manual review.
- Missing results must never be interpreted as zero violations.
- Preserve all affected nodes, including multiple nodes per rule.
"""

from __future__ import annotations

import asyncio
import inspect
import logging
import re

from collections import Counter, defaultdict
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from typing import Any, Callable, Iterable, Mapping, Sequence


LOGGER = logging.getLogger(__name__)


# ============================================================
# CONSTANTS
# ============================================================

ACCESSIBILITY_SCHEMA_VERSION = "1.0"

AXE_RESULTS_SCHEMA = "axe-core"

VALID_IMPACTS = {
    "critical",
    "serious",
    "moderate",
    "minor",
    "unknown",
}

IMPACT_ORDER = {
    "critical": 0,
    "serious": 1,
    "moderate": 2,
    "minor": 3,
    "unknown": 4,
}

AXE_RESULT_CATEGORIES = {
    "violations",
    "passes",
    "incomplete",
    "inapplicable",
}

DEFAULT_AXE_TAGS = [
    "wcag2a",
    "wcag2aa",
    "wcag21a",
    "wcag21aa",
    "wcag22aa",
]

DEFAULT_MAX_PAGES = 100_000

DEFAULT_MAX_RULES_PER_PAGE = 20_000

DEFAULT_MAX_NODES_PER_RULE = 10_000

DEFAULT_MAX_DIAGNOSTICS = 10_000

DEFAULT_MAX_HTML_LENGTH = 20_000

DEFAULT_MAX_FAILURE_SUMMARY_LENGTH = 20_000

DEFAULT_MAX_TEXT_LENGTH = 10_000

DEFAULT_MAX_SELECTOR_LENGTH = 10_000

DEFAULT_SAMPLE_SIZE = 0

DEFAULT_ROUND_DIGITS = 3

MANUAL_REVIEW_KEYWORDS = {
    "manual",
    "human",
    "review",
    "visual",
    "meaning",
    "context",
    "subjective",
    "understand",
    "appropriate",
    "purpose",
    "intent",
    "quality",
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
    max_length: int | None = None,
) -> str:
    """Convert a value into normalized text."""

    if value is None:
        return ""

    result = " ".join(
        str(value).split()
    )

    if max_length is not None:
        result = result[:max_length]

    return result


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


def safe_mapping(
    value: Any,
) -> Mapping[str, Any]:

    if isinstance(value, Mapping):
        return value

    return {}


def safe_list(
    value: Any,
) -> list[Any]:

    if value is None:
        return []

    if isinstance(value, list):
        return value

    if isinstance(value, tuple):
        return list(value)

    return []


def normalize_impact(
    value: Any,
) -> str:

    result = normalize_text(
        value
    ).casefold()

    return (
        result
        if result in VALID_IMPACTS
        else "unknown"
    )


def normalize_tags(
    value: Any,
) -> list[str]:

    if isinstance(value, str):
        values = [value]

    elif isinstance(value, (list, tuple, set)):
        values = list(value)

    else:
        return []

    result = []

    seen = set()

    for item in values:

        tag = normalize_text(
            item
        ).casefold()

        if not tag or tag in seen:
            continue

        seen.add(tag)

        result.append(tag)

    return result


def normalize_selectors(
    value: Any,
) -> list[str]:
    """Normalize selector or target arrays without losing order."""

    if isinstance(value, str):
        values = [value]

    elif isinstance(value, (list, tuple)):
        values = list(value)

    else:
        return []

    result = []

    for item in values:

        text = normalize_text(
            item,
            max_length=DEFAULT_MAX_SELECTOR_LENGTH,
        )

        if text:
            result.append(text)

    return result


def truncate(
    value: Any,
    maximum: int,
) -> str:

    result = str(value or "")

    if len(result) <= maximum:
        return result

    return result[:maximum] + "...[truncated]"


def normalize_url(
    value: Any,
) -> str | None:
    """Validate a supplied page URL without inventing one."""

    from urllib.parse import urlsplit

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


def json_compatible(
    value: Any,
) -> Any:
    """Convert common axe result values into JSON-compatible values."""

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
class AccessibilityConfig:
    """Configuration for accessibility analysis."""

    enabled: bool = True

    tags: list[str] = field(
        default_factory=lambda: list(DEFAULT_AXE_TAGS)
    )

    rule_ids: list[str] = field(
        default_factory=list
    )

    excluded_rule_ids: list[str] = field(
        default_factory=list
    )

    impacts: list[str] = field(
        default_factory=lambda: [
            "critical",
            "serious",
            "moderate",
            "minor",
            "unknown",
        ]
    )

    excluded_selectors: list[str] = field(
        default_factory=list
    )

    sample_size: int = DEFAULT_SAMPLE_SIZE

    sample_seed: int = 42

    max_pages: int = DEFAULT_MAX_PAGES

    max_rules_per_page: int = DEFAULT_MAX_RULES_PER_PAGE

    max_nodes_per_rule: int = DEFAULT_MAX_NODES_PER_RULE

    max_diagnostics: int = DEFAULT_MAX_DIAGNOSTICS

    max_html_length: int = DEFAULT_MAX_HTML_LENGTH

    max_failure_summary_length: int = (
        DEFAULT_MAX_FAILURE_SUMMARY_LENGTH
    )

    max_text_length: int = DEFAULT_MAX_TEXT_LENGTH

    include_passes: bool = True

    include_incomplete: bool = True

    include_inapplicable: bool = True

    include_node_html: bool = True

    include_failure_summaries: bool = True

    manual_review_enabled: bool = True

    def __post_init__(self) -> None:

        self.tags = normalize_tags(
            self.tags
        )

        self.rule_ids = [
            normalize_text(item)
            for item in self.rule_ids
            if normalize_text(item)
        ]

        self.excluded_rule_ids = [
            normalize_text(item)
            for item in self.excluded_rule_ids
            if normalize_text(item)
        ]

        self.impacts = [
            normalize_impact(item)
            for item in self.impacts
        ]

        self.excluded_selectors = normalize_selectors(
            self.excluded_selectors
        )

        if self.sample_size < 0:
            raise ValueError(
                "sample_size cannot be negative."
            )

        if self.max_pages < 1:
            raise ValueError(
                "max_pages must be positive."
            )

        if self.max_rules_per_page < 1:
            raise ValueError(
                "max_rules_per_page must be positive."
            )

        if self.max_nodes_per_rule < 1:
            raise ValueError(
                "max_nodes_per_rule must be positive."
            )

        if self.max_diagnostics < 1:
            raise ValueError(
                "max_diagnostics must be positive."
            )

        if self.max_html_length < 1:
            raise ValueError(
                "max_html_length must be positive."
            )

        if self.max_failure_summary_length < 1:
            raise ValueError(
                "max_failure_summary_length must be positive."
            )

        if self.max_text_length < 1:
            raise ValueError(
                "max_text_length must be positive."
            )

    @classmethod
    def from_mapping(
        cls,
        value: Mapping[str, Any] | None,
    ) -> "AccessibilityConfig":
        """Build configuration from a dictionary."""

        if not value:
            return cls()

        allowed = {
            item.name
            for item in __import__(
                "dataclasses"
            ).fields(cls)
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
class AccessibilityDiagnostic:
    """A scan or processing diagnostic."""

    code: str

    severity: str

    message: str

    page_url: str | None = None

    rule_id: str | None = None

    evidence: dict[str, Any] = field(
        default_factory=dict
    )

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(slots=True)
class AccessibilityNode:
    """One DOM node affected by an axe rule."""

    target: list[str]

    html: str | None

    impact: str

    failure_summary: str | None

    any_checks: list[dict[str, Any]]

    all_checks: list[dict[str, Any]]

    none_checks: list[dict[str, Any]]

    node_index: int

    needs_manual_review: bool

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(slots=True)
class AccessibilityRule:
    """One axe rule result and its affected nodes."""

    rule_id: str

    impact: str

    description: str

    help: str

    help_url: str | None

    tags: list[str]

    result_type: str

    nodes: list[dict[str, Any]]

    node_count: int

    needs_manual_review: bool

    source: str = AXE_RESULTS_SCHEMA

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(slots=True)
class AccessibilityPageResult:
    """Accessibility analysis for one page."""

    page_id: str | None

    url: str

    scan_status: str

    engine: str

    engine_version: str | None

    standards: list[str]

    violations: list[dict[str, Any]]

    passes: list[dict[str, Any]]

    incomplete: list[dict[str, Any]]

    inapplicable: list[dict[str, Any]]

    summary: dict[str, Any]

    diagnostics: list[dict[str, Any]]

    measurement_context: dict[str, Any]

    limitations: list[str]

    schema_version: str = ACCESSIBILITY_SCHEMA_VERSION

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(slots=True)
class AccessibilityAnalysisResult:
    """Accessibility analysis across a crawl."""

    total_pages: int

    analyzed_pages: int

    successful_pages: int

    failed_pages: int

    sampled_pages: int

    total_violations: int

    total_affected_nodes: int

    critical_violations: int

    serious_violations: int

    moderate_violations: int

    minor_violations: int

    page_results: list[dict[str, Any]]

    aggregate_summary: dict[str, Any]

    diagnostics: list[dict[str, Any]]

    configuration: dict[str, Any]

    generated_at: str

    schema_version: str = ACCESSIBILITY_SCHEMA_VERSION

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


# ============================================================
# AXE RESULT NORMALIZATION
# ============================================================

def normalize_axe_payload(
    payload: Any,
) -> Mapping[str, Any]:
    """
    Normalize common axe-playwright result formats.

    Accepted:
    - Standard axe-core result dictionary.
    - Wrapper containing a results dictionary.
    - Object exposing a response or results attribute.
    - JSON string containing an axe result.
    """

    import json

    if isinstance(payload, str):

        try:

            payload = json.loads(
                payload
            )

        except (
            ValueError,
            TypeError,
        ):

            return {}

    if not isinstance(payload, Mapping):

        payload = get_value(
            payload,
            "response",
            "results",
            "data",
        )

        if isinstance(payload, str):

            try:
                payload = json.loads(
                    payload
                )

            except (
                ValueError,
                TypeError,
            ):
                return {}

    if not isinstance(payload, Mapping):
        return {}

    nested = payload.get(
        "results"
    )

    if isinstance(nested, Mapping):

        if any(
            key in nested
            for key in AXE_RESULT_CATEGORIES
        ):

            return nested

    return payload


# ============================================================
# CHECK NORMALIZATION
# ============================================================

def normalize_check(
    check: Any,
    *,
    maximum_text_length: int,
) -> dict[str, Any]:
    """Preserve the useful details of one axe check."""

    raw = safe_mapping(
        check
    )

    return {
        "id": normalize_text(
            raw.get("id"),
        ),
        "data": json_compatible(
            raw.get("data")
        ),
        "related_nodes": json_compatible(
            safe_list(
                raw.get("relatedNodes")
            )
        ),
        "impact": normalize_impact(
            raw.get("impact")
        ),
        "message": truncate(
            raw.get("message"),
            maximum_text_length,
        ),
        "is_help": bool(
            raw.get("isHelp")
        ),
    }


# ============================================================
# ACCESSIBILITY ANALYZER
# ============================================================

class AccessibilityAnalyzer:
    """
    Analyze axe-core accessibility results.

    This class supports two operating modes:

    1. Analyze already collected axe JSON.
    2. Run axe through axe-playwright-python on an existing page.

    Example:

        analyzer = AccessibilityAnalyzer()

        result = analyzer.analyze_page(
            page_url="https://example.com",
            axe_results=axe_json,
        )

    The module does not create or own the browser lifecycle.
    """

    def __init__(
        self,
        config: AccessibilityConfig | Mapping[str, Any] | None = None,
    ) -> None:

        if isinstance(
            config,
            AccessibilityConfig,
        ):

            self.config = config

        else:

            self.config = AccessibilityConfig.from_mapping(
                config
            )

        self._diagnostics: list[
            AccessibilityDiagnostic
        ] = []

    # --------------------------------------------------------
    # CONFIGURATION
    # --------------------------------------------------------

    def configuration(self) -> dict[str, Any]:

        return self.config.to_dict()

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
        rule_id: str | None = None,
        evidence: Mapping[str, Any] | None = None,
    ) -> None:

        if len(self._diagnostics) >= self.config.max_diagnostics:
            return

        self._diagnostics.append(
            AccessibilityDiagnostic(
                code=code,
                severity=severity,
                message=message,
                page_url=page_url,
                rule_id=rule_id,
                evidence=dict(
                    evidence or {}
                ),
            )
        )

    # --------------------------------------------------------
    # RULE FILTERING
    # --------------------------------------------------------

    def _rule_is_included(
        self,
        rule: Mapping[str, Any],
        *,
        result_type: str,
    ) -> bool:
        """Apply configured rule, tag and impact filters."""

        rule_id = normalize_text(
            rule.get("id")
        )

        if not rule_id:
            return False

        if rule_id in self.config.excluded_rule_ids:
            return False

        if (
            self.config.rule_ids
            and rule_id not in self.config.rule_ids
        ):
            return False

        if (
            result_type == "violations"
            and normalize_impact(
                rule.get("impact")
            ) not in self.config.impacts
        ):
            return False

        # Tags filter rules for the selected standards.
        # Rules with no tags are retained only when no tag
        # filter has been configured.

        rule_tags = normalize_tags(
            rule.get("tags")
        )

        if self.config.tags:

            if not rule_tags:
                return False

            if not set(rule_tags).intersection(
                self.config.tags
            ):
                return False

        return True

    # --------------------------------------------------------
    # MANUAL REVIEW CLASSIFICATION
    # --------------------------------------------------------

    def _needs_manual_review(
        self,
        rule: Mapping[str, Any],
        *,
        result_type: str,
        node: Mapping[str, Any] | None = None,
    ) -> bool:
        """
        Determine whether additional human review is needed.

        All incomplete results require manual review.

        Automated violations are not automatically classified
        as manual-only issues.
        """

        if not self.config.manual_review_enabled:
            return False

        if result_type == "incomplete":
            return True

        if result_type != "violations":
            return False

        rule_id = normalize_text(
            rule.get("id")
        ).casefold()

        description = normalize_text(
            rule.get("description")
        ).casefold()

        help_text = normalize_text(
            rule.get("help")
        ).casefold()

        combined = " ".join(
            [
                rule_id,
                description,
                help_text,
            ]
        )

        if any(
            keyword in combined
            for keyword in MANUAL_REVIEW_KEYWORDS
        ):

            return True

        if node:

            checks = (
                safe_list(node.get("any"))
                + safe_list(node.get("all"))
                + safe_list(node.get("none"))
            )

            for check in checks:

                message = normalize_text(
                    get_value(
                        check,
                        "message",
                        default="",
                    )
                ).casefold()

                if any(
                    keyword in message
                    for keyword in MANUAL_REVIEW_KEYWORDS
                ):
                    return True

        return False

    # --------------------------------------------------------
    # NODE NORMALIZATION
    # --------------------------------------------------------

    def _normalize_node(
        self,
        node: Any,
        *,
        rule: Mapping[str, Any],
        result_type: str,
        node_index: int,
    ) -> dict[str, Any]:
        """Preserve the details of an affected DOM node."""

        raw = safe_mapping(
            node
        )

        target = normalize_selectors(
            raw.get("target")
        )

        html = None

        if self.config.include_node_html:

            raw_html = raw.get(
                "html"
            )

            if raw_html is not None:

                html = truncate(
                    raw_html,
                    self.config.max_html_length,
                )

        failure_summary = None

        if self.config.include_failure_summaries:

            raw_summary = raw.get(
                "failureSummary"
            )

            if raw_summary is not None:

                failure_summary = truncate(
                    raw_summary,
                    self.config.max_failure_summary_length,
                )

        any_checks = [
            normalize_check(
                item,
                maximum_text_length=self.config.max_text_length,
            )
            for item in safe_list(
                raw.get("any")
            )
        ]

        all_checks = [
            normalize_check(
                item,
                maximum_text_length=self.config.max_text_length,
            )
            for item in safe_list(
                raw.get("all")
            )
        ]

        none_checks = [
            normalize_check(
                item,
                maximum_text_length=self.config.max_text_length,
            )
            for item in safe_list(
                raw.get("none")
            )
        ]

        impact = normalize_impact(
            raw.get(
                "impact",
                rule.get("impact"),
            )
        )

        return AccessibilityNode(
            target=target,
            html=html,
            impact=impact,
            failure_summary=failure_summary,
            any_checks=any_checks,
            all_checks=all_checks,
            none_checks=none_checks,
            node_index=node_index,
            needs_manual_review=self._needs_manual_review(
                rule,
                result_type=result_type,
                node=raw,
            ),
        ).to_dict()

    # --------------------------------------------------------
    # RULE NORMALIZATION
    # --------------------------------------------------------

    def _normalize_rule(
        self,
        rule: Any,
        *,
        result_type: str,
    ) -> dict[str, Any] | None:
        """Normalize one axe rule and all affected nodes."""

        raw = safe_mapping(
            rule
        )

        rule_id = normalize_text(
            raw.get("id")
        )

        if not rule_id:

            self._add_diagnostic(
                "axe_rule_missing_id",
                "warning",
                "An axe result did not contain a rule ID.",
            )

            return None

        if not self._rule_is_included(
            raw,
            result_type=result_type,
        ):
            return None

        raw_nodes = safe_list(
            raw.get("nodes")
        )

        if len(raw_nodes) > self.config.max_nodes_per_rule:

            self._add_diagnostic(
                "axe_node_limit_exceeded",
                "warning",
                "A rule exceeded the configured affected-node limit.",
                rule_id=rule_id,
                evidence={
                    "observed": len(raw_nodes),
                    "maximum": self.config.max_nodes_per_rule,
                },
            )

            raw_nodes = raw_nodes[
                :self.config.max_nodes_per_rule
            ]

        nodes = []

        for index, node in enumerate(raw_nodes):

            try:

                nodes.append(
                    self._normalize_node(
                        node,
                        rule=raw,
                        result_type=result_type,
                        node_index=index,
                    )
                )

            except Exception as exc:

                self._add_diagnostic(
                    "axe_node_normalization_error",
                    "warning",
                    "An axe node could not be normalized.",
                    rule_id=rule_id,
                    evidence={
                        "node_index": index,
                        "error": str(exc),
                    },
                )

        impact = normalize_impact(
            raw.get("impact")
        )

        rule_tags = normalize_tags(
            raw.get("tags")
        )

        return AccessibilityRule(
            rule_id=rule_id,
            impact=impact,
            description=truncate(
                raw.get("description"),
                self.config.max_text_length,
            ),
            help=truncate(
                raw.get("help"),
                self.config.max_text_length,
            ),
            help_url=normalize_text(
                raw.get("helpUrl")
            ) or None,
            tags=rule_tags,
            result_type=result_type,
            nodes=nodes,
            node_count=len(nodes),
            needs_manual_review=(
                result_type == "incomplete"
                or any(
                    item["needs_manual_review"]
                    for item in nodes
                )
            ),
        ).to_dict()

    # --------------------------------------------------------
    # CATEGORY PROCESSING
    # --------------------------------------------------------

    def _normalize_category(
        self,
        payload: Mapping[str, Any],
        *,
        category: str,
        page_url: str,
    ) -> list[dict[str, Any]]:
        """Normalize one axe result category."""

        if category == "passes" and not self.config.include_passes:
            return []

        if category == "incomplete" and not self.config.include_incomplete:
            return []

        if category == "inapplicable" and not self.config.include_inapplicable:
            return []

        raw_rules = safe_list(
            payload.get(category)
        )

        if len(raw_rules) > self.config.max_rules_per_page:

            self._add_diagnostic(
                "axe_rule_limit_exceeded",
                "warning",
                "Axe results exceeded the configured rule limit.",
                page_url=page_url,
                evidence={
                    "category": category,
                    "observed": len(raw_rules),
                    "maximum": self.config.max_rules_per_page,
                },
            )

            raw_rules = raw_rules[
                :self.config.max_rules_per_page
            ]

        results = []

        for rule in raw_rules:

            try:

                normalized = self._normalize_rule(
                    rule,
                    result_type=category,
                )

                if normalized is not None:
                    results.append(normalized)

            except Exception as exc:

                rule_id = normalize_text(
                    get_value(
                        rule,
                        "id",
                    )
                )

                self._add_diagnostic(
                    "axe_rule_normalization_error",
                    "warning",
                    "An axe rule could not be normalized.",
                    page_url=page_url,
                    rule_id=rule_id or None,
                    evidence={
                        "category": category,
                        "error": str(exc),
                    },
                )

                LOGGER.debug(
                    "Axe rule normalization failed: %s",
                    exc,
                )

        return results

    # --------------------------------------------------------
    # AXE ENGINE METADATA
    # --------------------------------------------------------

    @staticmethod
    def _extract_engine(
        payload: Mapping[str, Any],
    ) -> tuple[str, str | None]:

        engine = safe_mapping(
            payload.get("testEngine")
        )

        name = normalize_text(
            engine.get("name")
        ) or "axe-core"

        version = normalize_text(
            engine.get("version")
        ) or None

        return name, version

    # --------------------------------------------------------
    # STANDARD IDENTIFICATION
    # --------------------------------------------------------

    @staticmethod
    def _extract_standards(
        categories: Mapping[str, Sequence[Mapping[str, Any]]],
    ) -> list[str]:

        standards = set()

        for rules in categories.values():

            for rule in rules:

                for tag in rule.get(
                    "tags",
                    [],
                ):

                    if (
                        tag.startswith("wcag")
                        or tag.startswith("best-practice")
                        or tag.startswith("section508")
                        or tag.startswith("EN-")
                    ):

                        standards.add(tag)

        return sorted(
            standards
        )

    # --------------------------------------------------------
    # SUMMARY
    # --------------------------------------------------------

    @staticmethod
    def _summarize(
        categories: Mapping[str, Sequence[Mapping[str, Any]]],
    ) -> dict[str, Any]:

        violations = list(
            categories.get(
                "violations",
                [],
            )
        )

        passes = list(
            categories.get(
                "passes",
                [],
            )
        )

        incomplete = list(
            categories.get(
                "incomplete",
                [],
            )
        )

        inapplicable = list(
            categories.get(
                "inapplicable",
                [],
            )
        )

        impact_counts = Counter()

        rule_counts = Counter()

        affected_nodes = 0

        manual_review_rules = 0

        manual_review_nodes = 0

        # ----------------------------------------------------
        # CONFIRMED VIOLATIONS
        # ----------------------------------------------------

        for rule in violations:

            impact_counts[
                rule["impact"]
            ] += 1

            rule_counts[
                rule["rule_id"]
            ] += 1

            affected_nodes += rule[
                "node_count"
            ]

        # ----------------------------------------------------
        # MANUAL REVIEW REQUIREMENTS
        # Include both violations and incomplete checks.
        # ----------------------------------------------------

        for rule in violations + incomplete:

            if rule["needs_manual_review"]:
                manual_review_rules += 1

            manual_review_nodes += sum(
                bool(
                    node["needs_manual_review"]
                )
                for node in rule["nodes"]
            )

        incomplete_nodes = sum(
            rule["node_count"]
            for rule in incomplete
        )

        return {
            "violations": len(violations),
            "passes": len(passes),
            "incomplete": len(incomplete),
            "inapplicable": len(inapplicable),
            "affected_nodes": affected_nodes,
            "incomplete_nodes": incomplete_nodes,
            "critical_violations": impact_counts["critical"],
            "serious_violations": impact_counts["serious"],
            "moderate_violations": impact_counts["moderate"],
            "minor_violations": impact_counts["minor"],
            "unknown_impact_violations": impact_counts["unknown"],
            "rules_requiring_manual_review": manual_review_rules,
            "nodes_requiring_manual_review": manual_review_nodes,
            "unique_violation_rules": len(rule_counts),
            "violation_rules": dict(rule_counts),
            "impact_distribution": dict(impact_counts),
            "automated_scan_only": True,
            "compliance_status": "not_determined",
        }

    # --------------------------------------------------------
    # PAGE ANALYSIS
    # --------------------------------------------------------

    def analyze_page(
        self,
        *,
        page_url: str,
        axe_results: Any = None,
        page_id: str | None = None,
        measurement_context: Mapping[str, Any] | None = None,
        scan_error: str | None = None,
    ) -> AccessibilityPageResult:
        """
        Analyze axe results for a single page.

        A missing payload is not treated as a successful scan.
        """

        self._diagnostics = []

        normalized_url = normalize_url(
            page_url
        )

        if not normalized_url:

            normalized_url = normalize_text(
                page_url
            )

            self._add_diagnostic(
                "invalid_accessibility_page_url",
                "error",
                "The supplied page URL is not a valid HTTP/HTTPS URL.",
                page_url=normalized_url or None,
            )

            return self._empty_page_result(
                page_url=normalized_url,
                page_id=page_id,
                status="invalid_url",
                context=measurement_context,
            )

        if not self.config.enabled:

            return self._empty_page_result(
                page_url=normalized_url,
                page_id=page_id,
                status="disabled",
                context=measurement_context,
            )

        if scan_error:

            self._add_diagnostic(
                "accessibility_scan_failed",
                "error",
                "The accessibility scan failed.",
                page_url=normalized_url,
                evidence={
                    "error": str(scan_error),
                },
            )

            return self._empty_page_result(
                page_url=normalized_url,
                page_id=page_id,
                status="failed",
                context=measurement_context,
            )

        payload = normalize_axe_payload(
            axe_results
        )

        if not payload:

            self._add_diagnostic(
                "accessibility_results_missing",
                "warning",
                "No valid axe result payload was supplied.",
                page_url=normalized_url,
            )

            return self._empty_page_result(
                page_url=normalized_url,
                page_id=page_id,
                status="unavailable",
                context=measurement_context,
            )

        # ----------------------------------------------------
        # VALIDATE AXE RESULT CATEGORIES
        # ----------------------------------------------------

        missing_categories = [
            category
            for category in AXE_RESULT_CATEGORIES
            if category not in payload
        ]

        malformed_categories = [
            category
            for category in AXE_RESULT_CATEGORIES
            if (
                category in payload
                and not isinstance(
                    payload[category],
                    (list, tuple),
                )
            )
        ]

        if missing_categories or malformed_categories:

            self._add_diagnostic(
                "incomplete_axe_payload",
                "warning",
                (
                    "The axe payload is incomplete or contains "
                    "invalid result categories."
                ),
                page_url=normalized_url,
                evidence={
                    "missing_categories": missing_categories,
                    "malformed_categories": malformed_categories,
                },
            )

        categories = {}

        for category in AXE_RESULT_CATEGORIES:

            categories[category] = self._normalize_category(
                payload,
                category=category,
                page_url=normalized_url,
            )

        engine, engine_version = self._extract_engine(
            payload
        )

        standards = self._extract_standards(
            categories
        )

        summary = self._summarize(
            categories
        )

        scan_status = (
            "partial"
            if (
                missing_categories
                or malformed_categories
            )
            else "completed"
        )

        limitations = [
            "Automated axe checks do not prove full WCAG compliance.",
            "Keyboard-only interaction, screen-reader behavior, content meaning and visual usability can require manual review.",
            "Only the configured tags, rules, exclusions and scan scope are represented in this result.",
            "A scan represents the DOM state at the time it was collected.",
        ]

        if categories["incomplete"]:

            limitations.append(
                "One or more axe checks were incomplete and require manual review."
            )

        if missing_categories or malformed_categories:

            limitations.append(
                "The supplied axe payload was incomplete or malformed; missing or invalid categories must not be interpreted as zero findings."
            )

        if not standards:

            limitations.append(
                "No recognized WCAG or accessibility standard tags were present in the retained results."
            )

        context = json_compatible(
            dict(
                measurement_context or {}
            )
        )

        return AccessibilityPageResult(
            page_id=(
                str(page_id)
                if page_id is not None
                else None
            ),
            url=normalized_url,
            scan_status=scan_status,
            engine=engine,
            engine_version=engine_version,
            standards=standards,
            violations=categories["violations"],
            passes=categories["passes"],
            incomplete=categories["incomplete"],
            inapplicable=categories["inapplicable"],
            summary=summary,
            diagnostics=[
                item.to_dict()
                for item in self._diagnostics
            ],
            measurement_context=context,
            limitations=limitations,
        )

    # --------------------------------------------------------
    # EMPTY PAGE RESULT
    # --------------------------------------------------------

    def _empty_page_result(
        self,
        *,
        page_url: str,
        page_id: str | None,
        status: str,
        context: Mapping[str, Any] | None,
    ) -> AccessibilityPageResult:

        empty_categories = {
            "violations": [],
            "passes": [],
            "incomplete": [],
            "inapplicable": [],
        }

        return AccessibilityPageResult(
            page_id=(
                str(page_id)
                if page_id is not None
                else None
            ),
            url=page_url,
            scan_status=status,
            engine="axe-core",
            engine_version=None,
            standards=[],
            violations=[],
            passes=[],
            incomplete=[],
            inapplicable=[],
            summary={
                **self._summarize(
                    empty_categories
                ),
                "scan_completed": False,
            },
            diagnostics=[
                item.to_dict()
                for item in self._diagnostics
            ],
            measurement_context=json_compatible(
                dict(context or {})
            ),
            limitations=[
                "No completed accessibility result is available.",
                "Zero violations must not be inferred from a missing or failed scan.",
                "Compliance status has not been determined.",
            ],
        )

    # --------------------------------------------------------
    # SYNC AXE PLAYWRIGHT INTEGRATION
    # --------------------------------------------------------

    def scan_page_sync(
        self,
        page: Any,
        *,
        page_url: str | None = None,
        page_id: str | None = None,
        measurement_context: Mapping[str, Any] | None = None,
    ) -> AccessibilityPageResult:
        """
        Run axe through axe-playwright-python synchronously.

        The supplied page must already be a valid synchronous
        Playwright Page object.

        The browser and page remain owned by the caller.
        """

        url = (
            page_url
            or get_value(
                page,
                "url",
                default="",
            )
        )

        normalized_url = normalize_url(
            url
        )

        if not normalized_url:

            return self.analyze_page(
                page_url=str(url or ""),
                page_id=page_id,
                scan_error="A valid page URL could not be determined.",
                measurement_context=measurement_context,
            )

        try:

            from axe_playwright_python.sync_playwright import Axe

        except ImportError as exc:

            return self.analyze_page(
                page_url=normalized_url,
                page_id=page_id,
                scan_error=(
                    "axe-playwright-python is not installed or its synchronous adapter is unavailable."
                ),
                measurement_context=measurement_context,
            )

        try:

            axe = Axe()

            raw_result = axe.run(
                page
            )

            if inspect.isawaitable(raw_result):

                return self.analyze_page(
                    page_url=normalized_url,
                    page_id=page_id,
                    scan_error=(
                        "The synchronous axe adapter unexpectedly returned an awaitable result."
                    ),
                    measurement_context=measurement_context,
                )

            return self.analyze_page(
                page_url=normalized_url,
                axe_results=raw_result,
                page_id=page_id,
                measurement_context=measurement_context,
            )

        except Exception as exc:

            LOGGER.exception(
                "Synchronous accessibility scan failed for %s",
                normalized_url,
            )

            return self.analyze_page(
                page_url=normalized_url,
                page_id=page_id,
                scan_error=str(exc),
                measurement_context=measurement_context,
            )

    # --------------------------------------------------------
    # ASYNC AXE PLAYWRIGHT INTEGRATION
    # --------------------------------------------------------

    async def scan_page_async(
        self,
        page: Any,
        *,
        page_url: str | None = None,
        page_id: str | None = None,
        measurement_context: Mapping[str, Any] | None = None,
    ) -> AccessibilityPageResult:
        """
        Run axe through axe-playwright-python asynchronously.

        The supplied page must already be a valid asynchronous
        Playwright Page object.

        The browser and page remain owned by the caller.
        """

        url = (
            page_url
            or get_value(
                page,
                "url",
                default="",
            )
        )

        normalized_url = normalize_url(
            url
        )

        if not normalized_url:

            return self.analyze_page(
                page_url=str(url or ""),
                page_id=page_id,
                scan_error="A valid page URL could not be determined.",
                measurement_context=measurement_context,
            )

        try:

            from axe_playwright_python.async_playwright import Axe

        except ImportError:

            # Some installations may expose only the synchronous
            # adapter. Do not silently call it on an async page.

            return self.analyze_page(
                page_url=normalized_url,
                page_id=page_id,
                scan_error=(
                    "axe-playwright-python asynchronous adapter is unavailable."
                ),
                measurement_context=measurement_context,
            )

        try:

            axe = Axe()

            raw_result = axe.run(
                page
            )

            if inspect.isawaitable(raw_result):

                raw_result = await raw_result

            return self.analyze_page(
                page_url=normalized_url,
                axe_results=raw_result,
                page_id=page_id,
                measurement_context=measurement_context,
            )

        except Exception as exc:

            LOGGER.exception(
                "Asynchronous accessibility scan failed for %s",
                normalized_url,
            )

            return self.analyze_page(
                page_url=normalized_url,
                page_id=page_id,
                scan_error=str(exc),
                measurement_context=measurement_context,
            )

    # --------------------------------------------------------
    # MULTI-PAGE ANALYSIS
    # --------------------------------------------------------

    def analyze(
        self,
        pages: Iterable[Any],
    ) -> AccessibilityAnalysisResult:
        """
        Analyze supplied page accessibility records.

        Accepted page record:

        {
            "page_id": "page_001",
            "url": "https://example.com/",
            "axe_results": {...},
            "measurement_context": {...}
        }

        Pages without axe results are reported as unavailable.
        """

        self._diagnostics = []

        page_records = list(
            pages
        )

        total_pages = len(
            page_records
        )

        if total_pages > self.config.max_pages:

            self._add_diagnostic(
                "accessibility_page_limit_exceeded",
                "warning",
                "Accessibility input exceeded the configured page limit.",
                evidence={
                    "observed": total_pages,
                    "maximum": self.config.max_pages,
                },
            )

            page_records = page_records[
                :self.config.max_pages
            ]

        # Deterministic page sampling.
        #
        # The sample is selected by stable input position and
        # configured seed. It is not a claim of statistical
        # representativeness.

        sampled = False

        if (
            self.config.sample_size > 0
            and len(page_records) > self.config.sample_size
        ):

            import random

            rng = random.Random(
                self.config.sample_seed
            )

            selected_indices = sorted(
                rng.sample(
                    range(len(page_records)),
                    self.config.sample_size,
                )
            )

            page_records = [
                page_records[index]
                for index in selected_indices
            ]

            sampled = True

        # Preserve diagnostics generated before page processing.
        # analyze_page() resets its own diagnostic list for each page,
        # so crawl-level diagnostics must be stored separately.

        crawl_diagnostics = [
            item.to_dict()
            for item in self._diagnostics
        ]

        page_results = []

        for record in page_records:

            url = get_value(
                record,
                "url",
                "final_url",
                "requested_url",
                default="",
            )

            page_id = get_value(
                record,
                "page_id",
                "id",
            )

            axe_results = get_value(
                record,
                "axe_results",
                "accessibility_results",
                "axe",
                "results",
            )

            scan_error = get_value(
                record,
                "scan_error",
                "accessibility_error",
            )

            context = get_value(
                record,
                "measurement_context",
                "scan_context",
                default={},
            )

            try:

                result = self.analyze_page(
                    page_url=str(url or ""),
                    axe_results=axe_results,
                    page_id=(
                        str(page_id)
                        if page_id is not None
                        else None
                    ),
                    measurement_context=safe_mapping(
                        context
                    ),
                    scan_error=(
                        str(scan_error)
                        if scan_error
                        else None
                    ),
                )

                page_results.append(
                    result.to_dict()
                )

                # Preserve diagnostics from every analyzed page.
                # Do not store them in self._diagnostics because
                # analyze_page() resets that list on each call.

                remaining_slots = (
                    self.config.max_diagnostics
                    - len(crawl_diagnostics)
                )

                if remaining_slots > 0:

                    crawl_diagnostics.extend(
                        result.diagnostics[:remaining_slots]
                    )

            except Exception as exc:

                if len(crawl_diagnostics) < self.config.max_diagnostics:

                    crawl_diagnostics.append({
                        "code": "accessibility_page_analysis_failed",
                        "severity": "error",
                        "message": (
                            "Accessibility analysis failed for a page."
                        ),
                        "page_url": normalize_url(url),
                        "rule_id": None,
                        "evidence": {
                            "page_id": page_id,
                            "error": str(exc),
                        },
                    })

                page_results.append(
                    self._empty_page_result(
                        page_url=str(url or ""),
                        page_id=(
                            str(page_id)
                            if page_id is not None
                            else None
                        ),
                        status="failed",
                        context=safe_mapping(context),
                    ).to_dict()
                )

        # ----------------------------------------------------
        # AGGREGATE SUMMARY
        # ----------------------------------------------------

        status_counts = Counter(
            page["scan_status"]
            for page in page_results
        )

        impact_counts = Counter()

        rule_counts = Counter()

        total_violations = 0

        total_affected_nodes = 0

        total_passes = 0

        total_incomplete = 0

        total_inapplicable = 0

        manual_review_rules = 0

        for page in page_results:

            summary = page["summary"]

            total_violations += summary.get(
                "violations",
                0,
            )

            total_affected_nodes += summary.get(
                "affected_nodes",
                0,
            )

            total_passes += summary.get(
                "passes",
                0,
            )

            total_incomplete += summary.get(
                "incomplete",
                0,
            )

            total_inapplicable += summary.get(
                "inapplicable",
                0,
            )

            manual_review_rules += summary.get(
                "rules_requiring_manual_review",
                0,
            )

            for impact, count in summary.get(
                "impact_distribution",
                {},
            ).items():

                impact_counts[impact] += count

            for rule_id, count in summary.get(
                "violation_rules",
                {},
            ).items():

                rule_counts[rule_id] += count

        aggregate_summary = {
            "successful_scans": status_counts["completed"],
            "partial_scans": status_counts["partial"],
            "failed_scans": status_counts["failed"],
            "unavailable_scans": status_counts["unavailable"],
            "disabled_scans": status_counts["disabled"],
            "total_violations": total_violations,
            "total_affected_nodes": total_affected_nodes,
            "total_passes": total_passes,
            "total_incomplete": total_incomplete,
            "total_inapplicable": total_inapplicable,
            "critical_violations": impact_counts["critical"],
            "serious_violations": impact_counts["serious"],
            "moderate_violations": impact_counts["moderate"],
            "minor_violations": impact_counts["minor"],
            "unknown_impact_violations": impact_counts["unknown"],
            "rules_requiring_manual_review": manual_review_rules,
            "violation_rule_frequency": dict(rule_counts),
            "impact_distribution": dict(impact_counts),
            "compliance_status": "not_determined",
            "limitations": [
                "Automated accessibility results are not a complete WCAG audit.",
                "Incomplete checks require human review.",
                "Sampled pages do not represent guaranteed full-site coverage.",
                "Pages not scanned must not be counted as pages with zero violations.",
                "The number of violations is not itself a complete accessibility score.",
            ],
        }

        successful = status_counts["completed"]

        failed = (
            status_counts["failed"]
            + status_counts["partial"]
            + status_counts["unavailable"]
        )

        return AccessibilityAnalysisResult(
            total_pages=total_pages,
            analyzed_pages=len(page_results),
            successful_pages=successful,
            failed_pages=failed,
            sampled_pages=(
                len(page_results)
                if sampled
                else 0
            ),
            total_violations=total_violations,
            total_affected_nodes=total_affected_nodes,
            critical_violations=impact_counts["critical"],
            serious_violations=impact_counts["serious"],
            moderate_violations=impact_counts["moderate"],
            minor_violations=impact_counts["minor"],
            page_results=page_results,
            aggregate_summary=aggregate_summary,
            diagnostics=crawl_diagnostics,
            configuration=self.configuration(),
            generated_at=current_timestamp(),
        )


# ============================================================
# REPORTING HELPERS
# ============================================================

def summarize_accessibility(
    result: AccessibilityAnalysisResult | Mapping[str, Any],
) -> dict[str, Any]:
    """Produce a compact crawl-level accessibility summary."""

    if isinstance(
        result,
        AccessibilityAnalysisResult,
    ):

        data = result.to_dict()

    elif isinstance(
        result,
        Mapping,
    ):

        data = dict(result)

    else:

        raise TypeError(
            "Expected AccessibilityAnalysisResult or mapping."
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
        "sampled_pages": data.get(
            "sampled_pages",
            0,
        ),
        "total_violations": data.get(
            "total_violations",
            0,
        ),
        "total_affected_nodes": data.get(
            "total_affected_nodes",
            0,
        ),
        "critical_violations": data.get(
            "critical_violations",
            0,
        ),
        "serious_violations": data.get(
            "serious_violations",
            0,
        ),
        "moderate_violations": data.get(
            "moderate_violations",
            0,
        ),
        "minor_violations": data.get(
            "minor_violations",
            0,
        ),
        "compliance_status": summary.get(
            "compliance_status",
            "not_determined",
        ),
        "limitations": summary.get(
            "limitations",
            [],
        ),
    }


def get_page_accessibility(
    result: AccessibilityAnalysisResult | Mapping[str, Any],
    url: str,
) -> dict[str, Any] | None:
    """Find a page's accessibility result by URL."""

    if isinstance(
        result,
        AccessibilityAnalysisResult,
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


def get_violations_by_impact(
    result: AccessibilityAnalysisResult | Mapping[str, Any],
    impact: str,
) -> list[dict[str, Any]]:
    """Return all rule records matching an impact level."""

    requested_impact = normalize_impact(
        impact
    )

    if isinstance(
        result,
        AccessibilityAnalysisResult,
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

        for violation in page.get(
            "violations",
            [],
        ):

            if violation.get(
                "impact"
            ) == requested_impact:

                matches.append({
                    "page_url": page.get("url"),
                    "page_id": page.get("page_id"),
                    "rule": violation,
                })

    return matches


def get_manual_review_items(
    result: AccessibilityAnalysisResult | Mapping[str, Any],
) -> list[dict[str, Any]]:
    """Return incomplete rules and findings flagged for human review."""

    if isinstance(
        result,
        AccessibilityAnalysisResult,
    ):

        data = result.to_dict()

    elif isinstance(
        result,
        Mapping,
    ):

        data = result

    else:

        return []

    items = []

    for page in data.get(
        "page_results",
        [],
    ):

        for category in (
            "incomplete",
            "violations",
        ):

            for rule in page.get(
                category,
                [],
            ):

                if (
                    category == "incomplete"
                    or rule.get("needs_manual_review")
                ):

                    items.append({
                        "page_url": page.get("url"),
                        "page_id": page.get("page_id"),
                        "result_type": category,
                        "rule": rule,
                    })

    return items


# ============================================================
# CONVENIENCE API
# ============================================================

def analyze_accessibility(
    pages: Iterable[Any],
    *,
    config: AccessibilityConfig | Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Analyze supplied axe result records and return a dictionary."""

    analyzer = AccessibilityAnalyzer(
        config=config
    )

    return analyzer.analyze(
        pages
    ).to_dict()


def analyze_page_accessibility(
    page_url: str,
    axe_results: Any,
    *,
    config: AccessibilityConfig | Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Analyze one already-collected axe result."""

    analyzer = AccessibilityAnalyzer(
        config=config
    )

    return analyzer.analyze_page(
        page_url=page_url,
        axe_results=axe_results,
    ).to_dict()


# ============================================================
# PUBLIC EXPORTS
# ============================================================

__all__ = [
    "ACCESSIBILITY_SCHEMA_VERSION",
    "AXE_RESULTS_SCHEMA",
    "VALID_IMPACTS",
    "DEFAULT_AXE_TAGS",
    "AccessibilityConfig",
    "AccessibilityDiagnostic",
    "AccessibilityNode",
    "AccessibilityRule",
    "AccessibilityPageResult",
    "AccessibilityAnalysisResult",
    "AccessibilityAnalyzer",
    "normalize_axe_payload",
    "normalize_impact",
    "normalize_tags",
    "analyze_accessibility",
    "analyze_page_accessibility",
    "summarize_accessibility",
    "get_page_accessibility",
    "get_violations_by_impact",
    "get_manual_review_items",
]
