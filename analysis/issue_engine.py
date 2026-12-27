"""Evidence-backed SEO issue engine for canonical audit records.

The engine is analysis-only: it does not crawl, make network requests, write
files, or modify audited websites. The 310-check specification contains
metrics, diagnostics and export requirements as well as SEO rules. Only checks
with executable logic are registered here; unimplemented checks are reported
explicitly and are never marked as passed.
"""
from __future__ import annotations

import hashlib
import logging
import re
from collections import defaultdict
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from typing import Any, Callable, Iterable, Mapping, Sequence
from urllib.parse import urlparse

LOGGER = logging.getLogger(__name__)
SCHEMA_VERSION = "1.0"
EXPECTED_CHECKLIST_CHECK_COUNT = 310

UNKNOWN_STATES = {
    "not_checked", "not_available", "fetch_failed", "parse_failed",
    "blocked", "failed", "error", "unknown", "not_applicable",
}

SUCCESS_STATES = {
    "complete", "completed", "success", "successful", "present",
    "complete_with_diagnostics", "partial_success",
}

WORD_RE = re.compile(r"[^\W_]+(?:['’][^\W_]+)*", re.UNICODE)
SPACE_RE = re.compile(r"\s+")


# ============================================================
# SAFE DATA ACCESS
# ============================================================

def _map(value: Any) -> Mapping[str, Any]:
    if isinstance(value, Mapping):
        return value

    for name in ("model_dump", "to_dict", "dict"):
        method = getattr(value, name, None)

        if callable(method):
            try:
                result = method()

                if isinstance(result, Mapping):
                    return result

            except Exception:
                LOGGER.debug(
                    "Unable to convert %s",
                    type(value).__name__,
                    exc_info=True,
                )

    return {}


def _get(
    value: Any,
    *names: str,
    default: Any = None,
) -> Any:
    data = _map(value)

    for name in names:
        if name in data and data[name] is not None:
            return data[name]

    for name in names:
        try:
            result = getattr(value, name)

            if result is not None:
                return result

        except (AttributeError, TypeError):
            pass

    return default


def _state(value: Any) -> str | None:
    if value is None:
        return None

    raw = _get(
        value,
        "state",
        "status",
        "value",
        default=value,
    )

    return (
        str(raw)
        .split(".")[-1]
        .strip()
        .casefold()
        .replace("-", "_")
    )


def _text(value: Any) -> str:
    return SPACE_RE.sub(
        " ",
        str(value or ""),
    ).strip()


def _normal(value: Any) -> str:
    return _text(value).casefold()


def _words(value: Any) -> list[str]:
    return WORD_RE.findall(_text(value))


def _safe(value: Any) -> Any:
    if value is None or isinstance(
        value,
        (str, int, float, bool),
    ):
        return value

    if isinstance(value, Mapping):
        return {
            str(k): _safe(v)
            for k, v in value.items()
        }

    if isinstance(value, (list, tuple, set)):
        return [_safe(v) for v in value]

    if hasattr(value, "isoformat"):
        try:
            return value.isoformat()
        except Exception:
            pass

    return str(value)


def _stable_id(*parts: Any) -> str:
    raw = "|".join(
        str(part or "")
        for part in parts
    )

    return hashlib.sha256(
        raw.encode("utf-8", errors="replace")
    ).hexdigest()[:24]


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


# ============================================================
# PAGE AND EXTRACTION NORMALIZATION
# ============================================================

def _unwrap(
    record: Any,
) -> tuple[Any, Mapping[str, Any]]:
    wrapper = _map(record)

    if wrapper.get("page") is not None:
        return wrapper["page"], wrapper

    return record, wrapper


def _results(
    page: Any,
    wrapper: Mapping[str, Any],
) -> Mapping[str, Any]:
    return _map(
        wrapper.get("extraction_results")
        or _get(
            page,
            "extraction_results",
            default={},
        )
    )


def _payload(
    block: Mapping[str, Any],
) -> Mapping[str, Any]:
    return (
        _map(block.get("source"))
        or _map(block.get("rendered"))
        or block
    )


def _summary(
    block: Mapping[str, Any],
) -> Mapping[str, Any]:
    return (
        _map(block.get("summary"))
        or _map(_payload(block).get("summary"))
    )


def _module(
    page: Any,
    wrapper: Mapping[str, Any],
    name: str,
) -> Mapping[str, Any]:

    results = _results(page, wrapper)

    source = _map(
        results.get("source", {})
    ).get(name)

    rendered = _map(
        results.get("rendered", {})
    ).get(name)

    def usable(candidate: Any) -> bool:
        block = _map(candidate)

        if not block:
            return False

        status = _state(
            _get(
                block,
                "status",
                "extraction_status",
                default=None,
            )
        )

        if status in UNKNOWN_STATES:
            return False

        body = _payload(block)

        return (
            status in SUCCESS_STATES
            or body.get("html_available") is True
            or bool(_summary(block))
        )

    # Prefer successful source extraction.
    if usable(source):
        return _map(source)

    # Fall back to rendered extraction if source extraction failed.
    if usable(rendered):
        return _map(rendered)

    if isinstance(source, Mapping):
        return source

    if isinstance(rendered, Mapping):
        return rendered

    return _map(
        _get(page, name, default={})
    )


def _extractor_ok(
    page: Any,
    wrapper: Mapping[str, Any],
    name: str,
    block: Mapping[str, Any],
) -> bool:

    if not block:
        return False

    status = _state(
        _get(
            block,
            "status",
            "extraction_status",
            default=None,
        )
    )

    if status in UNKNOWN_STATES:
        return False

    if status in SUCCESS_STATES:
        return True

    body = _payload(block)

    if (
        body.get("html_available") is True
        or _summary(block)
    ):
        return True

    records = _get(
        page,
        "extractor_statuses",
        "extraction_statuses",
        default=[],
    )

    if isinstance(records, Sequence) and not isinstance(
        records,
        (str, bytes),
    ):
        return any(
            _text(
                _get(
                    item,
                    "extractor",
                    "name",
                    "field_name",
                    default="",
                )
            ).casefold() == name.casefold()
            and _state(
                _get(item, "status", "state", default=None)
            ) in SUCCESS_STATES
            for item in records
        )

    return False


def _field_state(
    page: Any,
    wrapper: Mapping[str, Any],
    field_name: str,
) -> str | None:

    for source in (wrapper, _map(page)):
        fields = _map(
            source.get("fields")
            or source.get("field_states")
        )

        if field_name in fields:
            return _state(fields[field_name])

    return None


def _ready(
    page: Any,
    wrapper: Mapping[str, Any],
    field_name: str,
    module_name: str,
    block: Mapping[str, Any],
) -> bool:

    page_status = _state(
        _get(
            page,
            "extraction_status",
            "fetch_status",
            default=None,
        )
    )

    wrapper_status = _state(
        _get(
            wrapper,
            "extraction_status",
            "fetch_status",
            default=None,
        )
    )

    failed_states = {
        "fetch_failed",
        "blocked",
        "failed",
        "error",
        "parse_failed",
    }

    if (
        page_status in failed_states
        or wrapper_status in failed_states
    ):
        return False

    module_status = (
        _state(
            _get(
                block,
                "status",
                "extraction_status",
                default=None,
            )
        )
        if block
        else None
    )

    if module_status in UNKNOWN_STATES:
        return False

    field_status = _field_state(
        page,
        wrapper,
        field_name,
    )

    if field_status in UNKNOWN_STATES:
        return False

    return (
        field_status in {
            "missing",
            "empty",
            "present",
        }
        or _extractor_ok(
            page,
            wrapper,
            module_name,
            block,
        )
    )


def _page_id(
    page: Any,
    index: int,
) -> str:
    return str(
        _get(
            page,
            "page_id",
            "id",
            default=f"page_{index + 1}",
        )
    )


def _page_url(page: Any) -> str | None:
    value = _get(
        page,
        "final_url",
        "normalized_url",
        "requested_url",
        "url",
        default=None,
    )

    return str(value) if value else None


def _headings(
    page: Any,
    wrapper: Mapping[str, Any],
) -> tuple[
    Mapping[str, Any],
    Mapping[str, Any],
    list[Any],
]:

    block = _module(
        page,
        wrapper,
        "headings",
    )

    body = _payload(block)

    summary = (
        _summary(block)
        or _map(
            _get(page, "headings", default={})
        )
    )

    items = (
        body.get("headings")
        or _map(
            _get(page, "headings", default={})
        ).get("headings")
        or []
    )

    return (
        block,
        summary,
        list(items)
        if isinstance(items, Sequence)
        and not isinstance(items, (str, bytes))
        else [],
    )


def _links_for(
    page: Any,
    wrapper: Mapping[str, Any],
) -> list[Mapping[str, Any]]:

    block = _module(page, wrapper, "links")

    items = (
        _payload(block).get("links")
        or block.get("links")
        or []
    )

    return [
        x for x in items
        if isinstance(x, Mapping)
    ] if (
        isinstance(items, Sequence)
        and not isinstance(items, (str, bytes))
    ) else []


def _images_for(
    page: Any,
    wrapper: Mapping[str, Any],
) -> list[Mapping[str, Any]]:

    block = _module(page, wrapper, "images")

    items = (
        _payload(block).get("images")
        or block.get("images")
        or []
    )

    return [
        x for x in items
        if isinstance(x, Mapping)
    ] if (
        isinstance(items, Sequence)
        and not isinstance(items, (str, bytes))
    ) else []


# ============================================================
# PUBLIC DATA MODELS
# ============================================================

@dataclass(frozen=True, slots=True)
class RuleDefinition:
    check_id: str
    category_id: str
    category_name: str
    name: str
    description: str

    scope: str = "page"
    finding_type: str = "confirmed_issue"
    severity: str = "medium"
    priority: int = 2
    enabled: bool = True

    evaluator: Callable[
        ["IssueContext"],
        Iterable[Mapping[str, Any]]
    ] | None = field(
        default=None,
        compare=False,
        repr=False,
    )

    @property
    def rule_id(self) -> str:
        return f"SEO-{self.check_id}"


@dataclass(slots=True)
class IssueContext:
    pages: list[dict[str, Any]]
    links: list[dict[str, Any]]
    images: list[dict[str, Any]]
    analysis_results: Mapping[str, Any]
    diagnostics: list[dict[str, Any]]
    audit_id: str | None = None


@dataclass(slots=True)
class FindingCandidate:
    finding_id: str
    rule_id: str
    check_id: str
    category_id: str
    category_name: str
    finding_type: str
    name: str
    severity: str
    priority: int
    entity_type: str
    entity_id: str | None
    url: str | None
    affected_urls: list[str]
    affected_page_count: int
    observed_value: Any
    evidence: dict[str, Any]
    why_it_matters: str
    recommended_action: str | None
    confidence: float
    status: str = "open"
    detected_at: str = field(default_factory=_now)

    def to_dict(self) -> dict[str, Any]:
        return _safe(asdict(self))


@dataclass(slots=True)
class IssueEngineResult:
    audit_id: str | None
    total_pages: int
    findings: list[dict[str, Any]]
    opportunities: list[dict[str, Any]]
    observations: list[dict[str, Any]]
    informational: list[dict[str, Any]]
    unverified: list[dict[str, Any]]
    diagnostics: list[dict[str, Any]]
    check_results: list[dict[str, Any]]
    coverage: dict[str, Any]
    summary: dict[str, Any]
    schema_version: str = SCHEMA_VERSION
    generated_at: str = field(default_factory=_now)

    def to_dict(self) -> dict[str, Any]:
        return _safe(asdict(self))


# ============================================================
# BUILT-IN RULE REGISTRY
# ============================================================

_DEFAULT_RULES = (
    RuleDefinition(
        "CHK-025", "02", "HTTP status & page health",
        "Near-empty page",
        "Main content is effectively empty after successful extraction.",
        finding_type="opportunity",
    ),
    RuleDefinition(
        "CHK-029", "03", "Meta title audit",
        "Missing page title",
        "Metadata extraction completed and found no usable title.",
        severity="high", priority=1,
    ),
    RuleDefinition(
        "CHK-030", "03", "Meta title audit",
        "Empty page title",
        "A title element exists but contains no usable text.",
    ),
    RuleDefinition(
        "CHK-031", "03", "Meta title audit",
        "Multiple title elements",
        "More than one title declaration was extracted.",
        finding_type="observation",
        severity="low", priority=4,
    ),
    RuleDefinition(
        "CHK-032", "03", "Meta title audit",
        "Duplicate page titles",
        "Two or more pages use the same normalized title.",
        scope="site", finding_type="opportunity",
    ),
    RuleDefinition(
        "CHK-034", "03", "Meta title audit",
        "Title length outside review range",
        "Title length is outside configured review thresholds; "
        "this is not a ranking prediction.",
        finding_type="opportunity",
        severity="low", priority=3,
    ),
    RuleDefinition(
        "CHK-038", "04", "Meta description audit",
        "Missing meta description",
        "Metadata extraction completed and found no meta description.",
    ),
    RuleDefinition(
        "CHK-039", "04", "Meta description audit",
        "Empty meta description",
        "A meta description element exists but contains no usable text.",
        finding_type="opportunity",
        severity="low", priority=3,
    ),
    RuleDefinition(
        "CHK-040", "04", "Meta description audit",
        "Duplicate meta descriptions",
        "Two or more pages use the same normalized meta description.",
        scope="site", finding_type="opportunity",
        severity="low", priority=3,
    ),
    RuleDefinition(
        "CHK-042", "04", "Meta description audit",
        "Meta description length outside review range",
        "Description length is outside configurable review thresholds.",
        finding_type="opportunity",
        severity="low", priority=3,
    ),
    RuleDefinition(
        "CHK-043", "04", "Meta description audit",
        "Multiple meta description tags",
        "More than one description declaration was extracted.",
        finding_type="observation",
        severity="low", priority=4,
    ),
    RuleDefinition(
        "CHK-052", "06", "Heading structure audit",
        "Missing H1 heading",
        "Heading extraction completed and no meaningful H1 was found.",
    ),
    RuleDefinition(
        "CHK-053", "06", "Heading structure audit",
        "Multiple H1 headings",
        "More than one H1 was extracted; review the page outline.",
        finding_type="observation",
        severity="low", priority=4,
    ),
    RuleDefinition(
        "CHK-054", "06", "Heading structure audit",
        "Empty headings",
        "One or more heading elements contain no meaningful text.",
        finding_type="opportunity",
        severity="low", priority=3,
    ),
    RuleDefinition(
        "CHK-060", "07", "Canonicalisation audit",
        "Missing canonical declaration",
        "Technical extraction completed and found no canonical declaration.",
        finding_type="opportunity",
    ),
    RuleDefinition(
        "CHK-061", "07", "Canonicalisation audit",
        "Multiple canonical declarations",
        "More than one canonical declaration was extracted.",
        severity="high", priority=1,
    ),
    RuleDefinition(
        "CHK-065", "07", "Canonicalisation audit",
        "Cross-domain canonical",
        "The canonical URL points to another host; this may be intentional.",
        finding_type="observation",
        severity="low", priority=4,
    ),
    RuleDefinition(
        "CHK-078", "09", "Internal link audit",
        "Empty internal link anchor",
        "An internal link has no visible text or accessible name.",
        scope="site",
    ),
    RuleDefinition(
        "CHK-080", "09", "Internal link audit",
        "Broken internal link destination",
        "A crawled internal link destination returned a known 4xx or 5xx status.",
        scope="site", severity="high", priority=1,
    ),
    RuleDefinition(
        "CHK-081", "09", "Internal link audit",
        "Internal link points to a redirect",
        "An internal link points to a URL that redirects.",
        scope="site", finding_type="opportunity",
        severity="low", priority=3,
    ),
    RuleDefinition(
        "CHK-098", "11", "Image SEO audit",
        "Missing image alt text",
        "An informative image has no alt attribute.",
        scope="site",
    ),
    RuleDefinition(
        "CHK-099", "11", "Image SEO audit",
        "Empty image alt text",
        "An informative image has an empty alt attribute.",
        scope="site", finding_type="opportunity",
        severity="low", priority=3,
    ),
    RuleDefinition(
        "CHK-123", "13", "Duplicate & similarity analysis",
        "Exact duplicate main content",
        "Pages share a verified main-content fingerprint.",
        scope="site", finding_type="observation",
        severity="low", priority=4,
    ),
    RuleDefinition(
        "CHK-124", "13", "Duplicate & similarity analysis",
        "Near-duplicate main content",
        "A supplied duplicate-analysis result identifies a "
        "near-duplicate page group.",
        scope="site", finding_type="observation",
        severity="low", priority=4,
    ),
    RuleDefinition(
        "CHK-272", "31", "Content quality & on-page review",
        "Thin content candidate",
        "Main-content word count is below a configurable review threshold.",
        finding_type="opportunity",
        severity="low", priority=3,
    ),
)


# ============================================================
# MAIN ISSUE ENGINE
# ============================================================

class IssueEngine:
    """Evaluate registered SEO checks against page, link and image records."""

    def __init__(
        self,
        *,
        rules: Iterable[RuleDefinition] | None = None,
        title_min_length: int = 15,
        title_max_length: int = 60,
        description_min_length: int = 70,
        description_max_length: int = 160,
        thin_content_words: int = 100,
        empty_content_words: int = 5,
        max_link_findings: int = 5000,
        max_image_findings: int = 5000,
        fail_on_rule_error: bool = False,
    ) -> None:

        if (
            title_min_length < 0
            or title_max_length < title_min_length
        ):
            raise ValueError("Invalid title length thresholds.")

        if (
            description_min_length < 0
            or description_max_length < description_min_length
        ):
            raise ValueError("Invalid description length thresholds.")

        if thin_content_words < 1 or empty_content_words < 0:
            raise ValueError("Invalid content word thresholds.")

        if max_link_findings < 1 or max_image_findings < 1:
            raise ValueError("Finding limits must be positive.")

        self.title_min_length = title_min_length
        self.title_max_length = title_max_length

        self.description_min_length = description_min_length
        self.description_max_length = description_max_length

        self.thin_content_words = thin_content_words
        self.empty_content_words = empty_content_words

        self.max_link_findings = max_link_findings
        self.max_image_findings = max_image_findings

        self.fail_on_rule_error = fail_on_rule_error

        self._rules: dict[str, RuleDefinition] = {}

        for rule in (
            _DEFAULT_RULES if rules is None else rules
        ):
            self.register_rule(rule)

    @property
    def rules(self) -> tuple[RuleDefinition, ...]:
        return tuple(self._rules.values())

    def register_rule(
        self,
        rule: RuleDefinition,
        *,
        replace: bool = False,
    ) -> None:

        if not isinstance(rule, RuleDefinition):
            raise TypeError(
                "rule must be a RuleDefinition instance."
            )

        if not re.fullmatch(r"CHK-\d{3}", rule.check_id):
            raise ValueError(
                "check_id must use the CHK-001 format."
            )

        if rule.scope not in {"page", "site"}:
            raise ValueError(
                "rule scope must be 'page' or 'site'."
            )

        if rule.finding_type not in {
            "confirmed_issue",
            "opportunity",
            "observation",
            "informational",
            "unverified",
        }:
            raise ValueError("Unsupported finding_type.")

        if rule.check_id in self._rules and not replace:
            raise ValueError(
                f"Rule {rule.check_id} is already registered."
            )

        self._rules[rule.check_id] = rule

    # --------------------------------------------------------
    # INPUT NORMALIZATION
    # --------------------------------------------------------

    def _context(
        self,
        data: Any,
        links: Iterable[Any] | None,
        images: Iterable[Any] | None,
        analysis_results: Mapping[str, Any] | None,
        diagnostics: Iterable[Any] | None,
        audit_id: str | None,
    ) -> IssueContext:

        root = _map(data)

        if isinstance(data, Mapping):
            raw_pages = (
                root.get("pages")
                or root.get("page_records")
                or []
            )
        elif isinstance(data, Iterable) and not isinstance(
            data,
            (str, bytes),
        ):
            raw_pages = data
        else:
            raw_pages = []

        if not isinstance(raw_pages, Iterable) or isinstance(
            raw_pages,
            (str, bytes, Mapping),
        ):
            raw_pages = []

        pages = []
        all_links: list[dict[str, Any]] = []
        all_images: list[dict[str, Any]] = []

        for index, item in enumerate(raw_pages):
            page, wrapper = _unwrap(item)

            pages.append({
                "page_id": _page_id(page, index),
                "url": _page_url(page),
                "raw": page,
                "wrapper": wrapper,
            })

            all_links.extend(
                dict(x)
                for x in _links_for(page, wrapper)
            )

            all_images.extend(
                dict(x)
                for x in _images_for(page, wrapper)
            )

        supplied_links = (
            links if links is not None
            else root.get("links", [])
        )

        supplied_images = (
            images if images is not None
            else root.get("images", [])
        )

        all_links.extend(
            dict(_map(x))
            for x in (supplied_links or [])
            if _map(x)
        )

        all_images.extend(
            dict(_map(x))
            for x in (supplied_images or [])
            if _map(x)
        )

        supplied_diagnostics = (
            diagnostics if diagnostics is not None
            else root.get("diagnostics", [])
        )

        return IssueContext(
            pages=pages,
            links=all_links,
            images=all_images,
            analysis_results=_map(
                analysis_results
                if analysis_results is not None
                else root.get("analysis_results")
            ),
            diagnostics=[
                dict(_map(x))
                for x in (supplied_diagnostics or [])
                if _map(x)
            ],
            audit_id=audit_id or root.get("audit_id"),
        )

    # --------------------------------------------------------
    # FINDING CREATION
    # --------------------------------------------------------

    def _emit(
        self,
        rule: RuleDefinition,
        *,
        entity_type: str,
        entity_id: str | None,
        url: str | None,
        observed: Any,
        evidence: Mapping[str, Any],
        urls: Sequence[str] | None = None,
        confidence: float = 0.95,
        action: str | None = None,
        finding_type: str | None = None,
    ) -> dict[str, Any]:

        affected = list(dict.fromkeys(
            str(x)
            for x in (urls or ([url] if url else []))
        ))

        record = FindingCandidate(
            finding_id=_stable_id(
                rule.rule_id,
                entity_type,
                entity_id,
                url,
                observed,
            ),
            rule_id=rule.rule_id,
            check_id=rule.check_id,
            category_id=rule.category_id,
            category_name=rule.category_name,
            finding_type=finding_type or rule.finding_type,
            name=rule.name,
            severity=rule.severity,
            priority=rule.priority,
            entity_type=entity_type,
            entity_id=entity_id,
            url=url,
            affected_urls=affected,
            affected_page_count=len(affected),
            observed_value=_safe(observed),
            evidence=_safe(dict(evidence)),
            why_it_matters=rule.description,
            recommended_action=action,
            confidence=max(
                0.0,
                min(1.0, float(confidence)),
            ),
        )

        return record.to_dict()

    # --------------------------------------------------------
    # PAGE-LEVEL RULES
    # --------------------------------------------------------

    def _page_rule(
        self,
        rule: RuleDefinition,
        context: IssueContext,
        record: dict[str, Any],
    ) -> list[dict[str, Any]]:

        page = record["raw"]
        wrapper = record["wrapper"]

        pid = record["page_id"]
        url = record["url"]
        cid = rule.check_id

        out: list[dict[str, Any]] = []

        # ----------------------------------------------------
        # TITLE AND DESCRIPTION RULES
        # ----------------------------------------------------

        if cid in {
            "CHK-029", "CHK-030", "CHK-031", "CHK-034",
            "CHK-038", "CHK-039", "CHK-042", "CHK-043",
        }:

            block = _module(page, wrapper, "metadata")

            summary = (
                _summary(block)
                or _map(
                    _get(page, "metadata", default={})
                )
            )

            field_name = (
                "title"
                if cid in {
                    "CHK-029", "CHK-030", "CHK-031", "CHK-034"
                }
                else "meta_description"
            )

            if not _ready(
                page,
                wrapper,
                field_name,
                "metadata",
                block,
            ):
                return out

            value = _get(
                summary,
                field_name,
                default=_get(page, field_name, default=None),
            )

            value_text = _text(value)

            if field_name == "title":

                count = _get(
                    summary,
                    "title_occurrence_count",
                    default=None,
                )

                if count is None:
                    occurrences = _payload(block).get(
                        "title_occurrences",
                        [],
                    )

                    count = (
                        len(occurrences)
                        if isinstance(occurrences, Sequence)
                        else None
                    )

                field_status = _field_state(
                    page,
                    wrapper,
                    field_name,
                )

                if (
                    cid == "CHK-029"
                    and value is None
                    and not (count is not None and int(count) > 0)
                    and field_status != "empty"
                ):
                    out.append(self._emit(
                        rule,
                        entity_type="page",
                        entity_id=pid,
                        url=url,
                        observed=None,
                        evidence={
                            "field": field_name,
                            "extractor_completed": True,
                            "field_state": field_status or "missing",
                        },
                        action=(
                            "Add one descriptive title that accurately "
                            "reflects the page's main topic."
                        ),
                    ))

                elif (
                    cid == "CHK-030"
                    and (
                        (value is not None and not value_text)
                        or (
                            value is None
                            and count is not None
                            and int(count) > 0
                        )
                        or field_status == "empty"
                    )
                ):
                    out.append(self._emit(
                        rule,
                        entity_type="page",
                        entity_id=pid,
                        url=url,
                        observed=value,
                        evidence={
                            "field": field_name,
                            "extractor_completed": True,
                            "field_state": field_status or "empty",
                        },
                        action=(
                            "Replace the empty title with a concise, "
                            "descriptive page title."
                        ),
                    ))

                elif (
                    cid == "CHK-031"
                    and count is not None
                    and int(count) > 1
                ):
                    out.append(self._emit(
                        rule,
                        entity_type="page",
                        entity_id=pid,
                        url=url,
                        observed={
                            "occurrence_count": int(count),
                        },
                        evidence={
                            "field": field_name,
                            "occurrence_count": int(count),
                        },
                        action=(
                            "Review duplicate title declarations and "
                            "retain one authoritative title element."
                        ),
                    ))

                elif (
                    cid == "CHK-034"
                    and value_text
                    and (
                        len(value_text) < self.title_min_length
                        or len(value_text) > self.title_max_length
                    )
                ):
                    out.append(self._emit(
                        rule,
                        entity_type="page",
                        entity_id=pid,
                        url=url,
                        observed={
                            "title": value_text,
                            "character_count": len(value_text),
                        },
                        evidence={
                            "field": field_name,
                            "review_range": [
                                self.title_min_length,
                                self.title_max_length,
                            ],
                        },
                        confidence=0.85,
                        action=(
                            "Review the title for clarity and search-result "
                            "presentation; the threshold is not a ranking rule."
                        ),
                    ))

            else:

                count = _get(
                    summary,
                    "meta_description_occurrence_count",
                    default=None,
                )

                if count is None:
                    occurrences = _payload(block).get(
                        "meta_occurrences",
                        [],
                    )

                    count = (
                        sum(
                            1
                            for x in occurrences
                            if _text(
                                _get(
                                    x,
                                    "name",
                                    "property",
                                    "key",
                                    default="",
                                )
                            ).casefold()
                            in {"description", "meta_description"}
                        )
                        if isinstance(occurrences, Sequence)
                        else None
                    )

                field_status = _field_state(
                    page,
                    wrapper,
                    field_name,
                )

                if (
                    cid == "CHK-038"
                    and value is None
                    and not (count is not None and int(count) > 0)
                    and field_status != "empty"
                ):
                    out.append(self._emit(
                        rule,
                        entity_type="page",
                        entity_id=pid,
                        url=url,
                        observed=None,
                        evidence={
                            "field": field_name,
                            "extractor_completed": True,
                            "field_state": field_status or "missing",
                        },
                        action=(
                            "Add a unique, accurate meta description "
                            "summarising the page."
                        ),
                    ))

                elif (
                    cid == "CHK-039"
                    and (
                        (value is not None and not value_text)
                        or (
                            value is None
                            and count is not None
                            and int(count) > 0
                        )
                        or field_status == "empty"
                    )
                ):
                    out.append(self._emit(
                        rule,
                        entity_type="page",
                        entity_id=pid,
                        url=url,
                        observed=value,
                        evidence={
                            "field": field_name,
                            "extractor_completed": True,
                            "field_state": field_status or "empty",
                        },
                        action=(
                            "Replace the empty description with a useful "
                            "summary or remove the empty tag."
                        ),
                    ))

                elif (
                    cid == "CHK-042"
                    and value_text
                    and (
                        len(value_text) < self.description_min_length
                        or len(value_text) > self.description_max_length
                    )
                ):
                    out.append(self._emit(
                        rule,
                        entity_type="page",
                        entity_id=pid,
                        url=url,
                        observed={
                            "character_count": len(value_text),
                            "description": value_text,
                        },
                        evidence={
                            "field": field_name,
                            "review_range": [
                                self.description_min_length,
                                self.description_max_length,
                            ],
                        },
                        confidence=0.8,
                        action=(
                            "Review the description for clarity; snippet "
                            "length varies by query and device."
                        ),
                    ))

                elif (
                    cid == "CHK-043"
                    and count is not None
                    and int(count) > 1
                ):
                    out.append(self._emit(
                        rule,
                        entity_type="page",
                        entity_id=pid,
                        url=url,
                        observed={
                            "occurrence_count": int(count),
                        },
                        evidence={
                            "field": field_name,
                            "occurrence_count": int(count),
                        },
                        action=(
                            "Retain one authoritative meta description "
                            "declaration."
                        ),
                    ))

        # ----------------------------------------------------
        # HEADING RULES
        # ----------------------------------------------------

        elif cid in {"CHK-052", "CHK-053", "CHK-054"}:

            block, summary, items = _headings(
                page,
                wrapper,
            )

            if not _extractor_ok(
                page,
                wrapper,
                "headings",
                block,
            ):
                return out

            h1_count = _get(
                summary,
                "h1_count",
                default=None,
            )

            if h1_count is None:
                h1_count = sum(
                    1
                    for x in items
                    if str(
                        _get(
                            x,
                            "tag_name",
                            "tag",
                            default="",
                        )
                    ).casefold() == "h1"
                )

            if (
                cid == "CHK-052"
                and (
                    _get(summary, "has_h1", default=None) is False
                    or h1_count == 0
                )
            ):
                out.append(self._emit(
                    rule,
                    entity_type="page",
                    entity_id=pid,
                    url=url,
                    observed={"h1_count": 0},
                    evidence={
                        "extractor": "headings",
                        "completed": True,
                    },
                    action=(
                        "Add a clear primary heading describing the page."
                    ),
                ))

            elif (
                cid == "CHK-053"
                and h1_count is not None
                and int(h1_count) > 1
            ):
                out.append(self._emit(
                    rule,
                    entity_type="page",
                    entity_id=pid,
                    url=url,
                    observed={
                        "h1_count": int(h1_count),
                        "h1_texts": _get(
                            summary,
                            "all_h1_texts",
                            default=[],
                        ),
                    },
                    evidence={"extractor": "headings"},
                    action=(
                        "Review the page outline and make the primary "
                        "heading unambiguous."
                    ),
                ))

            elif cid == "CHK-054":

                empty = _get(
                    summary,
                    "empty_headings",
                    default=None,
                )

                empty_items = [
                    x for x in items
                    if bool(
                        _get(
                            x,
                            "empty",
                            "whitespace_only",
                            default=False,
                        )
                    )
                ]

                empty = (
                    len(empty_items)
                    if empty is None
                    else int(empty)
                )

                if empty > 0:
                    out.append(self._emit(
                        rule,
                        entity_type="page",
                        entity_id=pid,
                        url=url,
                        observed={
                            "empty_heading_count": empty,
                        },
                        evidence={
                            "extractor": "headings",
                            "empty_headings": empty_items[:20],
                        },
                        action=(
                            "Add meaningful text to headings or remove "
                            "empty heading elements."
                        ),
                    ))

        # ----------------------------------------------------
        # CANONICAL RULES
        # ----------------------------------------------------

        elif cid in {"CHK-060", "CHK-061", "CHK-065"}:

            block = _module(
                page,
                wrapper,
                "technical",
            )

            if not _extractor_ok(
                page,
                wrapper,
                "technical",
                block,
            ):
                return out

            declarations = _get(
                _payload(block),
                "canonical_declarations",
                default=_get(
                    page,
                    "canonical_elements",
                    default=[],
                ),
            )

            declarations = (
                list(declarations)
                if isinstance(declarations, Sequence)
                and not isinstance(declarations, (str, bytes))
                else []
            )

            valid = [
                x for x in declarations
                if _text(
                    _get(
                        x,
                        "resolved_href",
                        "href",
                        "canonical_url",
                        default="",
                    )
                )
            ]

            if cid == "CHK-060" and not declarations:
                out.append(self._emit(
                    rule,
                    entity_type="page",
                    entity_id=pid,
                    url=url,
                    observed={"canonical_count": 0},
                    evidence={
                        "extractor": "technical",
                        "completed": True,
                    },
                    action=(
                        "Add a canonical declaration if the page needs one; "
                        "verify intended URL variants."
                    ),
                ))

            elif cid == "CHK-061" and len(valid) > 1:
                out.append(self._emit(
                    rule,
                    entity_type="page",
                    entity_id=pid,
                    url=url,
                    observed={
                        "canonical_count": len(valid),
                    },
                    evidence={"declarations": valid},
                    action=(
                        "Resolve conflicting canonical declarations so "
                        "one intended canonical URL remains."
                    ),
                ))

            elif cid == "CHK-065" and url:

                source_host = (
                    urlparse(url).hostname or ""
                ).casefold()

                for item in valid:
                    target = _text(
                        _get(
                            item,
                            "resolved_href",
                            "href",
                            "canonical_url",
                            default="",
                        )
                    )

                    target_host = (
                        urlparse(target).hostname or ""
                    ).casefold()

                    if (
                        source_host
                        and target_host
                        and source_host != target_host
                    ):
                        out.append(self._emit(
                            rule,
                            entity_type="page",
                            entity_id=pid,
                            url=url,
                            observed={
                                "canonical_url": target,
                                "source_host": source_host,
                                "target_host": target_host,
                            },
                            evidence={"declaration": item},
                            confidence=0.9,
                            action=(
                                "Confirm that the cross-domain canonical "
                                "is intentional and points to the preferred "
                                "equivalent page."
                            ),
                        ))
                        break

        # ----------------------------------------------------
        # CONTENT RULES
        # ----------------------------------------------------

        elif cid in {"CHK-025", "CHK-272"}:

            block = _module(
                page,
                wrapper,
                "content",
            )

            if not _extractor_ok(
                page,
                wrapper,
                "content",
                block,
            ):
                return out

            summary = _summary(block)

            count = _get(
                summary,
                "main_content_word_count",
                "word_count",
                default=None,
            )

            if count is None:
                count = len(
                    _words(
                        _get(
                            _payload(block),
                            "main_content_text",
                            "main_content",
                            default=_get(
                                page,
                                "main_content",
                                default="",
                            ),
                        )
                    )
                )

            try:
                count = int(count)
            except (TypeError, ValueError):
                return out

            if (
                cid == "CHK-025"
                and count <= self.empty_content_words
            ):
                out.append(self._emit(
                    rule,
                    entity_type="page",
                    entity_id=pid,
                    url=url,
                    observed={
                        "main_content_word_count": count,
                    },
                    evidence={
                        "extractor": "content",
                        "completed": True,
                    },
                    confidence=0.9,
                    action=(
                        "Review whether the page is intentionally empty, "
                        "blocked, or missing its main content."
                    ),
                ))

            elif (
                cid == "CHK-272"
                and self.empty_content_words
                < count
                < self.thin_content_words
            ):
                out.append(self._emit(
                    rule,
                    entity_type="page",
                    entity_id=pid,
                    url=url,
                    observed={
                        "main_content_word_count": count,
                        "page_type": _get(
                            page,
                            "page_type",
                            default="unknown",
                        ),
                    },
                    evidence={
                        "extractor": "content",
                        "threshold": self.thin_content_words,
                    },
                    confidence=0.75,
                    action=(
                        "Review content depth against page purpose and type; "
                        "do not add text just to reach a word count."
                    ),
                ))

        return out

    # --------------------------------------------------------
    # SITE-LEVEL RULES
    # --------------------------------------------------------

    def _site_rule(
        self,
        rule: RuleDefinition,
        context: IssueContext,
    ) -> list[dict[str, Any]]:

        cid = rule.check_id
        out: list[dict[str, Any]] = []

        # ----------------------------------------------------
        # DUPLICATE TITLE / DESCRIPTION GROUPS
        # ----------------------------------------------------

        if cid in {"CHK-032", "CHK-040"}:

            field_name = (
                "title"
                if cid == "CHK-032"
                else "meta_description"
            )

            groups: dict[
                str,
                list[dict[str, Any]]
            ] = defaultdict(list)

            for record in context.pages:

                page = record["raw"]
                wrapper = record["wrapper"]

                block = _module(
                    page,
                    wrapper,
                    "metadata",
                )

                if not _ready(
                    page,
                    wrapper,
                    field_name,
                    "metadata",
                    block,
                ):
                    continue

                value = _get(
                    _summary(block),
                    field_name,
                    default=_get(
                        page,
                        field_name,
                        default=None,
                    ),
                )

                if _normal(value):
                    groups[_normal(value)].append({
                        "page_id": record["page_id"],
                        "url": record["url"],
                        "value": _text(value),
                    })

            for normalized, members in groups.items():

                if len(members) <= 1:
                    continue

                urls = [
                    x["url"]
                    for x in members
                    if x["url"]
                ]

                out.append(self._emit(
                    rule,
                    entity_type="page_group",
                    entity_id=_stable_id(cid, normalized),
                    url=urls[0] if urls else None,
                    urls=urls,
                    observed={
                        "value": members[0]["value"],
                        "page_count": len(members),
                    },
                    evidence={
                        "field": field_name,
                        "members": members,
                    },
                    confidence=0.99,
                    action=(
                        "Review affected pages and make metadata distinct "
                        "where their content or search intent differs."
                    ),
                ))

        # ----------------------------------------------------
        # EXACT DUPLICATE CONTENT
        # ----------------------------------------------------

        elif cid == "CHK-123":

            groups: dict[
                str,
                list[dict[str, Any]]
            ] = defaultdict(list)

            for record in context.pages:

                page = record["raw"]
                wrapper = record["wrapper"]

                block = _module(
                    page,
                    wrapper,
                    "content",
                )

                if _extractor_ok(
                    page,
                    wrapper,
                    "content",
                    block,
                ):
                    fingerprint = _get(
                        _payload(block),
                        "main_content_hash",
                        "content_hash",
                        default=None,
                    )

                    if fingerprint:
                        groups[str(fingerprint)].append({
                            "page_id": record["page_id"],
                            "url": record["url"],
                        })

            for fingerprint, members in groups.items():

                if len(members) <= 1:
                    continue

                urls = [
                    x["url"]
                    for x in members
                    if x["url"]
                ]

                out.append(self._emit(
                    rule,
                    entity_type="page_group",
                    entity_id=_stable_id(cid, fingerprint),
                    url=urls[0] if urls else None,
                    urls=urls,
                    observed={
                        "fingerprint": fingerprint,
                        "page_count": len(members),
                    },
                    evidence={
                        "method": "extracted_main_content_hash",
                        "members": members,
                    },
                    confidence=0.99,
                    action=(
                        "Review whether repeated main content is intentional "
                        "or should be consolidated."
                    ),
                ))

        # ----------------------------------------------------
        # NEAR-DUPLICATE CONTENT
        # ----------------------------------------------------

        elif cid == "CHK-124":

            result = _map(
                context.analysis_results.get(
                    "content_similarity"
                )
            )

            duplicate_result = _map(
                context.analysis_results.get("duplicates")
            )

            groups = (
                result.get("near_duplicate_groups")
                or duplicate_result.get("near_duplicate_groups")
                or result.get("near_duplicate_comparisons")
                or []
            )

            for group in groups:

                item = _map(group)

                members = (
                    item.get("members")
                    or item.get("pages")
                    or []
                )

                urls = [
                    str(
                        _get(
                            x,
                            "url",
                            "page_url",
                            default="",
                        )
                    )
                    for x in members
                    if _get(
                        x,
                        "url",
                        "page_url",
                        default=None,
                    )
                ]

                if len(urls) < 2:
                    urls = [
                        str(item.get("url_a") or ""),
                        str(item.get("url_b") or ""),
                    ]

                    urls = [
                        x for x in urls if x
                    ]

                if len(urls) > 1:
                    out.append(self._emit(
                        rule,
                        entity_type="page_group",
                        entity_id=_stable_id(cid, *urls),
                        url=urls[0],
                        urls=urls,
                        observed={
                            "similarity_score": item.get(
                                "similarity_score",
                                item.get("score"),
                            ),
                            "method": item.get("method"),
                        },
                        evidence={
                            "analysis_source": "content_similarity",
                            "group": item,
                        },
                        confidence=0.8,
                        action=(
                            "Review shared content and page intent; "
                            "similarity alone does not prove keyword "
                            "cannibalisation."
                        ),
                    ))

        # ----------------------------------------------------
        # INTERNAL LINK RULES
        # ----------------------------------------------------

        elif cid in {"CHK-078", "CHK-080", "CHK-081"}:

            for link in context.links[
                :self.max_link_findings
            ]:

                internal_flag = _get(
                    link,
                    "is_internal",
                    default=None,
                )

                link_scope = _text(
                    _get(link, "scope", default="")
                ).casefold()

                link_type = _text(
                    _get(link, "link_type", default="")
                ).casefold()

                if (
                    internal_flag is not True
                    and link_scope != "internal"
                    and link_type != "internal"
                ) or _get(link, "hidden", default=False):
                    continue

                status = _get(
                    link,
                    "destination_status",
                    "http_status",
                    default=None,
                )

                try:
                    status = (
                        int(status)
                        if status is not None
                        else None
                    )
                except (TypeError, ValueError):
                    status = None

                if cid == "CHK-078":

                    anchor = _text(
                        _get(
                            link,
                            "anchor_text",
                            "normalized_anchor_text",
                            "text",
                            default="",
                        )
                    )

                    accessible = (
                        _text(
                            _get(
                                link,
                                "aria_label",
                                "aria-label",
                                default="",
                            )
                        )
                        or _text(
                            _get(
                                link,
                                "image_alt_text",
                                default="",
                            )
                        )
                    )

                    if not anchor and not accessible:
                        out.append(self._emit(
                            rule,
                            entity_type="link",
                            entity_id=str(
                                _get(
                                    link,
                                    "link_id",
                                    "id",
                                    default="",
                                )
                            ) or None,
                            url=_get(
                                link,
                                "source_page_url",
                                "page_url",
                                default=None,
                            ),
                            observed={
                                "destination_url": _get(
                                    link,
                                    "resolved_url",
                                    "normalized_url",
                                    default=None,
                                ),
                                "anchor_text": "",
                            },
                            evidence={
                                "link": link,
                                "accessible_name_present": False,
                            },
                            action=(
                                "Add descriptive visible anchor text "
                                "or an appropriate accessible name."
                            ),
                        ))

                elif (
                    cid == "CHK-080"
                    and status is not None
                    and 400 <= status <= 599
                    and _state(
                        _get(
                            link,
                            "destination_status_state",
                            default="known",
                        )
                    ) not in UNKNOWN_STATES
                ):
                    out.append(self._emit(
                        rule,
                        entity_type="link",
                        entity_id=str(
                            _get(
                                link,
                                "link_id",
                                "id",
                                default="",
                            )
                        ) or None,
                        url=_get(
                            link,
                            "source_page_url",
                            "page_url",
                            default=None,
                        ),
                        observed={
                            "destination_url": _get(
                                link,
                                "resolved_url",
                                "normalized_url",
                                default=None,
                            ),
                            "destination_status": status,
                        },
                        evidence={
                            "link": link,
                            "status_state": _state(
                                _get(
                                    link,
                                    "destination_status_state",
                                    default="known",
                                )
                            ),
                        },
                        action=(
                            "Check the destination and update or remove "
                            "the internal link if the target is genuinely "
                            "unavailable."
                        ),
                    ))

                elif (
                    cid == "CHK-081"
                    and status is not None
                    and 300 <= status <= 399
                ):
                    out.append(self._emit(
                        rule,
                        entity_type="link",
                        entity_id=str(
                            _get(
                                link,
                                "link_id",
                                "id",
                                default="",
                            )
                        ) or None,
                        url=_get(
                            link,
                            "source_page_url",
                            "page_url",
                            default=None,
                        ),
                        observed={
                            "destination_url": _get(
                                link,
                                "resolved_url",
                                "normalized_url",
                                default=None,
                            ),
                            "destination_status": status,
                            "final_url": _get(
                                link,
                                "destination_final_url",
                                "final_url",
                                default=None,
                            ),
                        },
                        evidence={"link": link},
                        action=(
                            "Where appropriate, update the link to point "
                            "directly to its final destination."
                        ),
                    ))

        # ----------------------------------------------------
        # IMAGE ALT RULES
        # ----------------------------------------------------

        elif cid in {"CHK-098", "CHK-099"}:

            allowed_types = {
                "content",
                "informative",
                "logo",
                "product",
                "hero",
            }

            for image in context.images[
                :self.max_image_findings
            ]:

                if (
                    _get(image, "hidden", default=False)
                    or _text(
                        _get(
                            image,
                            "classification",
                            default="unknown",
                        )
                    ).casefold() not in allowed_types
                ):
                    continue

                # Empty alt is valid for decorative images.
                present = _get(
                    image,
                    "alt_attribute_present",
                    default=None,
                )

                alt = _get(
                    image,
                    "alt",
                    "alt_text",
                    default=None,
                )

                missing = bool(
                    _get(
                        image,
                        "alt_missing",
                        default=present is False,
                    )
                )

                empty = (
                    present is True
                    and not _text(alt)
                )

                if (
                    (cid == "CHK-098" and missing)
                    or (cid == "CHK-099" and empty)
                ):
                    page_url = _get(
                        image,
                        "page_url",
                        "parent_page_url",
                        default=None,
                    )

                    out.append(self._emit(
                        rule,
                        entity_type="image",
                        entity_id=str(
                            _get(
                                image,
                                "image_id",
                                "id",
                                default="",
                            )
                        ) or None,
                        url=page_url,
                        observed={
                            "image_url": _get(
                                image,
                                "resolved_url",
                                "normalized_url",
                                "url",
                                default=None,
                            ),
                            "alt": alt,
                            "alt_attribute_present": present,
                        },
                        evidence={
                            "image": image,
                            "classification": _get(
                                image,
                                "classification",
                                default=None,
                            ),
                        },
                        action=(
                            "Provide concise alternative text describing "
                            "the image's purpose; use empty alt only for "
                            "decorative images."
                        ),
                    ))

        return out

    # --------------------------------------------------------
    # RUN ALL REGISTERED RULES
    # --------------------------------------------------------

    def analyze(
        self,
        data: Any,
        *,
        links: Iterable[Any] | None = None,
        images: Iterable[Any] | None = None,
        analysis_results: Mapping[str, Any] | None = None,
        diagnostics: Iterable[Any] | None = None,
        audit_id: str | None = None,
    ) -> IssueEngineResult:
        """Run executable rules against pages or an audit mapping."""

        context = self._context(
            data,
            links,
            images,
            analysis_results,
            diagnostics,
            audit_id,
        )

        buckets = {
            name: []
            for name in (
                "confirmed_issue",
                "opportunity",
                "observation",
                "informational",
                "unverified",
            )
        }

        check_results: list[dict[str, Any]] = []
        engine_diagnostics = list(context.diagnostics)
        failed: list[str] = []

        for rule in self._rules.values():

            if not rule.enabled:
                check_results.append({
                    "check_id": rule.check_id,
                    "rule_id": rule.rule_id,
                    "status": "disabled",
                })
                continue

            try:

                if rule.evaluator is not None:
                    candidates = [
                        dict(x)
                        for x in (rule.evaluator(context) or [])
                        if isinstance(x, Mapping)
                    ]

                elif rule.scope == "page":
                    candidates = [
                        candidate
                        for page in context.pages
                        for candidate in self._page_rule(
                            rule,
                            context,
                            page,
                        )
                    ]

                else:
                    candidates = self._site_rule(
                        rule,
                        context,
                    )

                for candidate in candidates:
                    kind = str(
                        candidate.get(
                            "finding_type",
                            rule.finding_type,
                        )
                    )

                    buckets[
                        kind if kind in buckets else "unverified"
                    ].append(candidate)

                check_results.append({
                    "check_id": rule.check_id,
                    "rule_id": rule.rule_id,
                    "name": rule.name,
                    "status": (
                        "candidate_found"
                        if candidates
                        else "executed_no_candidate"
                    ),
                    "candidate_count": len(candidates),
                    "scope": rule.scope,
                    "note": (
                        "No candidate does not prove the check passed "
                        "when required evidence was unavailable."
                    ),
                })

            except Exception as exc:

                failed.append(rule.check_id)

                engine_diagnostics.append({
                    "stage": "analysis",
                    "category": "issue_rule_execution_failed",
                    "severity": "error",
                    "rule_id": rule.rule_id,
                    "message": (
                        f"Rule {rule.check_id} failed: "
                        f"{type(exc).__name__}: {exc}"
                    ),
                    "retryable": False,
                })

                check_results.append({
                    "check_id": rule.check_id,
                    "rule_id": rule.rule_id,
                    "status": "error",
                    "error_type": type(exc).__name__,
                })

                if self.fail_on_rule_error:
                    raise

        registered = set(self._rules)

        missing = [
            f"CHK-{n:03d}"
            for n in range(
                1,
                EXPECTED_CHECKLIST_CHECK_COUNT + 1,
            )
            if f"CHK-{n:03d}" not in registered
        ]

        coverage = {
            "expected_checklist_checks": (
                EXPECTED_CHECKLIST_CHECK_COUNT
            ),
            "registered_rules": len(registered),
            "checks_executed": (
                len(check_results)
                - sum(
                    x.get("status") == "disabled"
                    for x in check_results
                )
            ),
            "checks_failed": len(failed),
            "checks_without_registered_rule": len(missing),
            "unimplemented_check_ids": missing,
            "registry_complete": not missing,
            "analysis_complete": not missing and not failed,
            "note": (
                "The 310-check workbook includes measurements, "
                "observations, diagnostics and export requirements. "
                "Only registered executable rules are evaluated; "
                "unimplemented checks are not marked passed."
            ),
        }

        summary = {
            "confirmed_issue_count": len(
                buckets["confirmed_issue"]
            ),
            "opportunity_count": len(
                buckets["opportunity"]
            ),
            "observation_count": len(
                buckets["observation"]
            ),
            "informational_count": len(
                buckets["informational"]
            ),
            "unverified_count": len(
                buckets["unverified"]
            ),
            "diagnostic_count": len(engine_diagnostics),
            "total_candidate_count": sum(
                map(len, buckets.values())
            ),
            "affected_page_count": len({
                x.get("entity_id")
                for x in buckets["confirmed_issue"]
                if (
                    x.get("entity_type") == "page"
                    and x.get("entity_id")
                )
            }),
        }

        return IssueEngineResult(
            context.audit_id,
            len(context.pages),
            buckets["confirmed_issue"],
            buckets["opportunity"],
            buckets["observation"],
            buckets["informational"],
            buckets["unverified"],
            engine_diagnostics,
            check_results,
            coverage,
            summary,
        )

    def run(
        self,
        data: Any,
        **kwargs: Any,
    ) -> IssueEngineResult:
        """Alias for analyze()."""
        return self.analyze(data, **kwargs)


# ============================================================
# CONVENIENCE FUNCTION
# ============================================================

def analyze_issues(
    data: Any,
    *,
    engine: IssueEngine | None = None,
    **run_options: Any,
) -> IssueEngineResult:
    """Convenience wrapper for a one-off issue-engine run."""

    return (
        engine or IssueEngine()
    ).analyze(data, **run_options)


__all__ = [
    "SCHEMA_VERSION",
    "EXPECTED_CHECKLIST_CHECK_COUNT",
    "RuleDefinition",
    "IssueContext",
    "FindingCandidate",
    "IssueEngineResult",
    "IssueEngine",
    "analyze_issues",
]