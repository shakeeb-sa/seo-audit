
"""Canonical finding classification and normalization.

Converts issue-engine candidates and legacy analysis records into six
separate canonical collections:

    confirmed_issue
    opportunity
    observation
    informational
    diagnostic
    unverified

The normalizer is deliberately conservative:
- It never upgrades an unverified record into a confirmed issue without
  sufficient evidence.
- It never treats diagnostics as SEO issues.
- It never invents recommendations, evidence or affected URLs.
- It preserves original fields and source provenance.
- It produces deterministic IDs and deduplicates repeated records.

This module performs no database writes and no crawling.
"""

from __future__ import annotations

import hashlib
import json
import logging
import re

from collections import Counter
from dataclasses import asdict, dataclass, field, is_dataclass
from datetime import datetime, timezone
from typing import Any, Iterable, Mapping, Sequence


LOGGER = logging.getLogger(__name__)

NORMALIZER_VERSION = "1.0"
SUPPORTED_TYPES = {
    "confirmed_issue",
    "opportunity",
    "observation",
    "informational",
    "diagnostic",
    "unverified",
}

SEVERITIES = {
    "critical",
    "high",
    "medium",
    "low",
    "info",
    "unknown",
}

STATUSES = {
    "open",
    "in_progress",
    "resolved",
    "dismissed",
    "accepted",
    "ignored",
    "unknown",
}

DIAGNOSTIC_TERMS = {
    "diagnostic",
    "diagnostics",
    "crawl_error",
    "fetch_error",
    "fetch_failed",
    "extraction_error",
    "extractor_error",
    "parse_error",
    "analysis_error",
    "operation_failed",
    "retry",
    "timeout",
    "blocked",
}

TYPE_ALIASES = {
    "issue": "confirmed_issue",
    "confirmed": "confirmed_issue",
    "error": "confirmed_issue",
    "problem": "confirmed_issue",
    "seo_issue": "confirmed_issue",
    "confirmed_issue": "confirmed_issue",

    "recommendation": "opportunity",
    "improvement": "opportunity",
    "suggestion": "opportunity",
    "opportunity": "opportunity",

    "analysis": "observation",
    "analytical": "observation",
    "similarity": "observation",
    "observation": "observation",

    "info": "informational",
    "informational": "informational",

    "warning": "diagnostic",
    "diagnostic": "diagnostic",
    "diagnostics": "diagnostic",

    "unknown": "unverified",
    "uncertain": "unverified",
    "unverified": "unverified",
}

STATUS_ALIASES = {
    "new": "open",
    "active": "open",
    "pending": "open",
    "open": "open",

    "working": "in_progress",
    "in-progress": "in_progress",
    "in_progress": "in_progress",

    "fixed": "resolved",
    "complete": "resolved",
    "completed": "resolved",
    "resolved": "resolved",

    "dismiss": "dismissed",
    "false_positive": "dismissed",
    "false-positive": "dismissed",
    "dismissed": "dismissed",

    "accepted": "accepted",
    "wont_fix": "accepted",
    "won't_fix": "accepted",

    "ignored": "ignored",
}


# ============================================================
# GENERAL HELPERS
# ============================================================

def _mapping(value: Any) -> dict[str, Any]:
    """Convert mappings, dataclasses and Pydantic objects to dictionaries."""

    if isinstance(value, Mapping):
        return dict(value)

    if is_dataclass(value) and not isinstance(value, type):
        try:
            return asdict(value)
        except Exception:
            pass

    for method_name in ("model_dump", "to_dict", "dict"):
        method = getattr(value, method_name, None)

        if callable(method):
            try:
                result = method()

                if isinstance(result, Mapping):
                    return dict(result)

            except Exception:
                LOGGER.debug(
                    "Unable to convert %s using %s",
                    type(value).__name__,
                    method_name,
                    exc_info=True,
                )

    if hasattr(value, "__dict__"):
        return {
            key: item
            for key, item in vars(value).items()
            if not key.startswith("_")
        }

    return {}


def _first(
    data: Mapping[str, Any],
    *names: str,
    default: Any = None,
) -> Any:
    """Return the first available non-None field."""

    for name in names:
        value = data.get(name)

        if value is not None:
            return value

    return default


def _clean(value: Any) -> str:
    if value is None:
        return ""

    return re.sub(
        r"\s+",
        " ",
        str(value),
    ).strip()


def _normal(value: Any) -> str:
    return _clean(value).casefold().replace(" ", "_")


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _json_safe(value: Any) -> Any:
    """Convert values to JSON-compatible structures."""

    if value is None or isinstance(
        value,
        (str, int, float, bool),
    ):
        return value

    if isinstance(value, Mapping):
        return {
            str(key): _json_safe(item)
            for key, item in value.items()
        }

    if isinstance(value, (list, tuple, set)):
        return [
            _json_safe(item)
            for item in value
        ]

    if hasattr(value, "isoformat"):
        try:
            return value.isoformat()
        except Exception:
            pass

    if is_dataclass(value) and not isinstance(value, type):
        return _json_safe(asdict(value))

    return str(value)


def _stable_id(*parts: Any) -> str:
    raw = "|".join(
        _clean(part)
        for part in parts
    )

    return hashlib.sha256(
        raw.encode("utf-8", errors="replace")
    ).hexdigest()[:24]


def _nonempty_mapping(value: Any) -> bool:
    if isinstance(value, Mapping):
        return bool(value)

    if isinstance(value, (list, tuple, set)):
        return bool(value)

    return bool(_clean(value))


def _unique_urls(value: Any) -> list[str]:
    """Normalize affected URL collections without inventing URLs."""

    if value is None:
        return []

    if isinstance(value, str):
        candidates = [value]

    elif isinstance(value, Mapping):
        candidates = [
            _first(
                value,
                "url",
                "page_url",
                "affected_url",
                "final_url",
            )
        ]

    elif isinstance(value, Iterable):
        candidates = list(value)

    else:
        candidates = [value]

    result = []

    for candidate in candidates:

        if isinstance(candidate, Mapping):
            candidate = _first(
                candidate,
                "url",
                "page_url",
                "affected_url",
                "final_url",
            )

        url = _clean(candidate)

        if url and url not in result:
            result.append(url)

    return result


# ============================================================
# NORMALIZED RECORD MODEL
# ============================================================

@dataclass(slots=True)
class NormalizedFinding:
    """One canonical finding or analytical record."""

    finding_id: str

    rule_id: str | None
    category_id: str | None
    category_name: str | None

    finding_type: str
    name: str

    severity: str
    priority: int | None

    entity_type: str
    entity_id: str | None
    url: str | None
    affected_urls: list[str]

    affected_page_count: int

    observed_value: Any
    evidence: dict[str, Any]

    why_it_matters: str
    recommended_action: str | None

    confidence: float | None

    status: str

    source_module: str | None
    source_record_id: str | None

    detected_at: str
    updated_at: str

    normalizer_version: str = NORMALIZER_VERSION

    def to_dict(self) -> dict[str, Any]:
        return _json_safe(asdict(self))


@dataclass(slots=True)
class NormalizationResult:
    """Result of a complete normalization run."""

    audit_id: str | None

    confirmed_issues: list[dict[str, Any]]
    opportunities: list[dict[str, Any]]
    observations: list[dict[str, Any]]
    informational: list[dict[str, Any]]
    diagnostics: list[dict[str, Any]]
    unverified: list[dict[str, Any]]

    summary: dict[str, Any]
    warnings: list[dict[str, Any]]

    normalizer_version: str = NORMALIZER_VERSION
    generated_at: str = field(default_factory=_utc_now)

    @property
    def total_findings(self) -> int:
        return (
            len(self.confirmed_issues)
            + len(self.opportunities)
            + len(self.observations)
            + len(self.informational)
            + len(self.unverified)
        )

    @property
    def total_records(self) -> int:
        return self.total_findings + len(self.diagnostics)

    def to_dict(self) -> dict[str, Any]:
        return _json_safe(asdict(self))


# ============================================================
# MAIN NORMALIZER
# ============================================================

class FindingNormalizer:
    """Normalize and classify SEO analysis records."""

    def __init__(
        self,
        *,
        minimum_confidence: float = 0.0,
        require_evidence_for_confirmed: bool = True,
        require_rule_id_for_confirmed: bool = True,
        deduplicate: bool = True,
        preserve_unknown_fields: bool = True,
        strict: bool = False,
    ) -> None:

        if not 0.0 <= minimum_confidence <= 1.0:
            raise ValueError(
                "minimum_confidence must be between 0 and 1."
            )

        self.minimum_confidence = minimum_confidence

        self.require_evidence_for_confirmed = (
            require_evidence_for_confirmed
        )

        self.require_rule_id_for_confirmed = (
            require_rule_id_for_confirmed
        )

        self.deduplicate = deduplicate
        self.preserve_unknown_fields = preserve_unknown_fields
        self.strict = strict

    # --------------------------------------------------------
    # INPUT EXTRACTION
    # --------------------------------------------------------

    def _extract_input(
        self,
        data: Any,
    ) -> tuple[
        dict[str, Any],
        dict[str, list[Any]],
        list[Any],
    ]:

        root = _mapping(data)

        # IssueEngineResult is a dataclass, Pydantic model,
        # or mapping. All three are supported.
        collections = {
            "confirmed_issue": [],
            "opportunity": [],
            "observation": [],
            "informational": [],
            "diagnostic": [],
            "unverified": [],
        }

        aliases = {
            "confirmed_issue": (
                "confirmed_issues",
                "findings",
                "issues",
            ),
            "opportunity": (
                "opportunities",
            ),
            "observation": (
                "observations",
            ),
            "informational": (
                "informational",
                "information",
            ),
            "diagnostic": (
                "diagnostics",
            ),
            "unverified": (
                "unverified",
                "unverified_findings",
            ),
        }

        # First read explicit normalized collections.
        for kind, names in aliases.items():

            for name in names:

                value = root.get(name)

                if value is None:
                    continue

                if isinstance(value, Mapping):
                    value = list(value.values())

                if isinstance(value, Iterable) and not isinstance(
                    value,
                    (str, bytes),
                ):
                    collections[kind].extend(value)

                else:
                    collections[kind].append(value)

                # Only use the first matching alias.
                break

        # Some legacy systems use a single mixed records list.
        mixed = (
            root.get("records")
            or root.get("analysis_records")
            or root.get("analysis_results")
        )

        if isinstance(mixed, Mapping):
            mixed = list(mixed.values())

        if isinstance(mixed, Iterable) and not isinstance(
            mixed,
            (str, bytes),
        ):
            for item in mixed:
                collections["unverified"].append(item)

        # Some engines return a list directly.
        if isinstance(data, Iterable) and not isinstance(
            data,
            (str, bytes, Mapping),
        ):
            collections["unverified"].extend(data)

        diagnostics = collections.pop("diagnostic")

        return root, collections, diagnostics

    # --------------------------------------------------------
    # CLASSIFICATION
    # --------------------------------------------------------

    @staticmethod
    def _classify(
        record: Mapping[str, Any],
        default_type: str,
    ) -> str:

        raw_type = _normal(
            _first(
                record,
                "finding_type",
                "record_type",
                "issue_type",
                "classification",
                "type",
                default=default_type,
            )
        )

        raw_category = _normal(
            _first(
                record,
                "category",
                "stage",
                "diagnostic_category",
                default="",
            )
        )

        raw_name = _normal(
            _first(
                record,
                "name",
                "title",
                "message",
                default="",
            )
        )

        if (
            raw_type in DIAGNOSTIC_TERMS
            or raw_category in DIAGNOSTIC_TERMS
            or any(
                term in raw_name
                for term in (
                    "fetch_failed",
                    "extraction_failed",
                    "parse_error",
                    "timeout",
                    "operation_failed",
                )
            )
        ):
            return "diagnostic"

        return TYPE_ALIASES.get(
            raw_type,
            "unverified",
        )

    # --------------------------------------------------------
    # RECORD NORMALIZATION
    # --------------------------------------------------------

    def _normalize_record(
        self,
        raw: Any,
        *,
        default_type: str,
        audit_id: str | None,
    ) -> NormalizedFinding:

        source = _mapping(raw)

        if not source:
            source = {
                "observed_value": _json_safe(raw),
            }

        kind = self._classify(
            source,
            default_type,
        )

        rule_id = _clean(
            _first(
                source,
                "rule_id",
                "check_id",
                "rule",
                default="",
            )
        ) or None

        if rule_id and rule_id.startswith("CHK-"):
            rule_id = f"SEO-{rule_id}"

        category_id = _clean(
            _first(
                source,
                "category_id",
                "category",
                default="",
            )
        ) or None

        category_name = _clean(
            _first(
                source,
                "category_name",
                "category_label",
                default="",
            )
        ) or None

        name = _clean(
            _first(
                source,
                "name",
                "title",
                "issue_name",
                "message",
                "description",
                default="Unclassified analysis record",
            )
        )

        severity = _normal(
            _first(
                source,
                "severity",
                "level",
                default="unknown",
            )
        )

        if severity not in SEVERITIES:
            severity = "unknown"

        raw_priority = _first(
            source,
            "priority",
            "priority_score",
        )

        try:
            priority = (
                int(raw_priority)
                if raw_priority is not None
                else None
            )
        except (TypeError, ValueError):
            priority = None

        entity_type = _normal(
            _first(
                source,
                "entity_type",
                "record_entity_type",
                default="unknown",
            )
        )

        entity_id = _clean(
            _first(
                source,
                "entity_id",
                "page_id",
                "link_id",
                "image_id",
                "resource_id",
            )
        ) or None

        url = _clean(
            _first(
                source,
                "url",
                "page_url",
                "affected_url",
            )
        ) or None

        affected_urls = _unique_urls(
            _first(
                source,
                "affected_urls",
                "urls",
                "affected_pages",
                default=[],
            )
        )

        if url and url not in affected_urls:
            affected_urls.insert(0, url)

        # Preserve deterministic ordering and avoid duplicates.
        affected_urls = list(dict.fromkeys(affected_urls))

        if entity_type == "unknown":
            if url or affected_urls:
                entity_type = "page"

        raw_count = _first(
            source,
            "affected_page_count",
            "affected_count",
        )

        try:
            affected_count = max(
                int(raw_count),
                len(affected_urls),
            ) if raw_count is not None else len(affected_urls)
        except (TypeError, ValueError):
            affected_count = len(affected_urls)

        observed = _json_safe(
            _first(
                source,
                "observed_value",
                "observed",
                "value",
                "actual_value",
            )
        )

        evidence_value = _first(
            source,
            "evidence",
            "proof",
            "details",
            default={},
        )

        evidence = _mapping(evidence_value)

        if not evidence and _nonempty_mapping(evidence_value):
            evidence = {
                "source_evidence": _json_safe(evidence_value),
            }

        # Keep the original evidence intact.
        if self.preserve_unknown_fields:
            evidence.setdefault(
                "source_module",
                _first(
                    source,
                    "source_module",
                    "analysis_module",
                    "extractor",
                ),
            )

        why = _clean(
            _first(
                source,
                "why_it_matters",
                "reason",
                "explanation",
                "impact",
                default="",
            )
        )

        action = _clean(
            _first(
                source,
                "recommended_action",
                "recommendation",
                "suggested_fix",
                "fix",
                default="",
            )
        ) or None

        raw_confidence = _first(
            source,
            "confidence",
            "confidence_score",
        )

        try:
            confidence = (
                max(
                    0.0,
                    min(1.0, float(raw_confidence)),
                )
                if raw_confidence is not None
                else None
            )
        except (TypeError, ValueError):
            confidence = None

        status = _normal(
            _first(
                source,
                "status",
                "lifecycle_status",
                default="open",
            )
        )

        status = STATUS_ALIASES.get(
            status,
            status,
        )

        if status not in STATUSES:
            status = "unknown"

        detected_at = _clean(
            _first(
                source,
                "detected_at",
                "created_at",
                "timestamp",
                default="",
            )
        ) or _utc_now()

        updated_at = _clean(
            _first(
                source,
                "updated_at",
                "modified_at",
                default="",
            )
        ) or detected_at

        source_module = _clean(
            _first(
                source,
                "source_module",
                "analysis_module",
                "extractor",
                default="",
            )
        ) or None

        source_record_id = _clean(
            _first(
                source,
                "source_record_id",
                "original_id",
                "finding_id",
                "id",
                default="",
            )
        ) or None

        # ----------------------------------------------------
        # CONFIRMED ISSUE VALIDATION
        # ----------------------------------------------------

        if kind == "confirmed_issue":

            has_evidence = bool(evidence) or (
                observed is not None
            )

            has_entity = bool(
                entity_id
                or url
                or affected_urls
            )

            has_rule = bool(rule_id)

            sufficient_confidence = (
                confidence is None
                or confidence >= self.minimum_confidence
            )

            valid = (
                has_entity
                and sufficient_confidence
            )

            if (
                self.require_evidence_for_confirmed
                and not has_evidence
            ):
                valid = False

            if (
                self.require_rule_id_for_confirmed
                and not has_rule
            ):
                valid = False

            if not valid:
                kind = "unverified"

        # An observation cannot silently become an issue.
        # Recommendations remain optional.

        finding_id = _clean(
            _first(
                source,
                "finding_id",
                "id",
                default="",
            )
        )

        if not finding_id:
            finding_id = _stable_id(
                audit_id,
                rule_id,
                kind,
                entity_type,
                entity_id,
                url,
                name,
                json.dumps(
                    _json_safe(observed),
                    sort_keys=True,
                    ensure_ascii=False,
                    default=str,
                ),
            )

        return NormalizedFinding(
            finding_id=finding_id,
            rule_id=rule_id,
            category_id=category_id,
            category_name=category_name,
            finding_type=kind,
            name=name,
            severity=severity,
            priority=priority,
            entity_type=entity_type,
            entity_id=entity_id,
            url=url,
            affected_urls=affected_urls,
            affected_page_count=affected_count,
            observed_value=observed,
            evidence=evidence,
            why_it_matters=why,
            recommended_action=action,
            confidence=confidence,
            status=status,
            source_module=source_module,
            source_record_id=source_record_id,
            detected_at=detected_at,
            updated_at=updated_at,
        )

    # --------------------------------------------------------
    # DEDUPLICATION
    # --------------------------------------------------------

    @staticmethod
    def _deduplicate_records(
        records: list[NormalizedFinding],
    ) -> list[NormalizedFinding]:

        unique: dict[str, NormalizedFinding] = {}

        for record in records:

            key = record.finding_id

            existing = unique.get(key)

            if existing is None:
                unique[key] = record
                continue

            # Keep the record with richer evidence.
            existing_score = (
                len(existing.evidence)
                + len(existing.affected_urls)
                + int(existing.observed_value is not None)
            )

            new_score = (
                len(record.evidence)
                + len(record.affected_urls)
                + int(record.observed_value is not None)
            )

            if new_score > existing_score:
                unique[key] = record

        return list(unique.values())

    # --------------------------------------------------------
    # MAIN NORMALIZATION
    # --------------------------------------------------------

    def normalize(
        self,
        data: Any,
        *,
        audit_id: str | None = None,
    ) -> NormalizationResult:
        """Normalize one issue-engine result or mixed analysis dataset."""

        root, collections, raw_diagnostics = (
            self._extract_input(data)
        )

        resolved_audit_id = (
            audit_id
            or _clean(root.get("audit_id"))
            or None
        )

        buckets: dict[
            str,
            list[NormalizedFinding]
        ] = {
            name: []
            for name in SUPPORTED_TYPES
        }

        warnings: list[dict[str, Any]] = []

        # Normalize the explicit collections.
        for default_type, records in collections.items():

            for index, raw in enumerate(records):

                try:

                    record = self._normalize_record(
                        raw,
                        default_type=default_type,
                        audit_id=resolved_audit_id,
                    )

                    buckets[
                        record.finding_type
                    ].append(record)

                except Exception as exc:

                    message = (
                        f"Could not normalize {default_type} "
                        f"record at index {index}: "
                        f"{type(exc).__name__}: {exc}"
                    )

                    if self.strict:
                        raise ValueError(message) from exc

                    warnings.append({
                        "category": "normalization_error",
                        "record_type": default_type,
                        "record_index": index,
                        "message": message,
                    })

        # Diagnostics have their own independent collection.
        for index, raw in enumerate(raw_diagnostics):

            try:

                record = self._normalize_record(
                    raw,
                    default_type="diagnostic",
                    audit_id=resolved_audit_id,
                )

                # Always enforce diagnostic classification.
                record.finding_type = "diagnostic"

                buckets["diagnostic"].append(record)

            except Exception as exc:

                message = (
                    f"Could not normalize diagnostic at index "
                    f"{index}: {type(exc).__name__}: {exc}"
                )

                if self.strict:
                    raise ValueError(message) from exc

                warnings.append({
                    "category": "diagnostic_normalization_error",
                    "record_index": index,
                    "message": message,
                })

        # Deduplicate within each category.
        if self.deduplicate:
            for kind in buckets:
                buckets[kind] = self._deduplicate_records(
                    buckets[kind]
                )

        # Convert to serializable dictionaries.
        result_buckets = {
            kind: [
                item.to_dict()
                for item in records
            ]
            for kind, records in buckets.items()
        }

        # Count unique IDs across categories.
        all_records = [
            item
            for records in buckets.values()
            for item in records
        ]

        severity_counts = Counter(
            item.severity
            for item in all_records
        )

        category_counts = Counter(
            item.category_id or "uncategorized"
            for item in all_records
        )

        summary = {
            "total_records": len(all_records),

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

            "diagnostic_count": len(
                buckets["diagnostic"]
            ),

            "unverified_count": len(
                buckets["unverified"]
            ),

            "severity_counts": dict(severity_counts),

            "category_counts": dict(category_counts),

            "unique_affected_url_count": len({
                url
                for record in all_records
                for url in record.affected_urls
            }),

            "deduplication_enabled": self.deduplicate,

            "normalization_warning_count": len(warnings),

            "confirmed_issues_require_evidence": (
                self.require_evidence_for_confirmed
            ),

            "confirmed_issues_require_rule_id": (
                self.require_rule_id_for_confirmed
            ),

            "diagnostics_excluded_from_issue_count": True,
        }

        return NormalizationResult(
            audit_id=resolved_audit_id,

            confirmed_issues=result_buckets[
                "confirmed_issue"
            ],

            opportunities=result_buckets[
                "opportunity"
            ],

            observations=result_buckets[
                "observation"
            ],

            informational=result_buckets[
                "informational"
            ],

            diagnostics=result_buckets[
                "diagnostic"
            ],

            unverified=result_buckets[
                "unverified"
            ],

            summary=summary,
            warnings=warnings,
        )

    def run(
        self,
        data: Any,
        *,
        audit_id: str | None = None,
    ) -> NormalizationResult:
        """Alias for normalize()."""

        return self.normalize(
            data,
            audit_id=audit_id,
        )


# ============================================================
# PUBLIC CONVENIENCE FUNCTIONS
# ============================================================

def normalize_findings(
    data: Any,
    *,
    audit_id: str | None = None,
    normalizer: FindingNormalizer | None = None,
) -> NormalizationResult:
    """Normalize findings using the default or supplied normalizer."""

    instance = normalizer or FindingNormalizer()

    return instance.normalize(
        data,
        audit_id=audit_id,
    )


def classify_finding(
    record: Any,
    *,
    default_type: str = "unverified",
) -> dict[str, Any]:
    """Normalize one record and return its canonical representation."""

    normalizer = FindingNormalizer()

    normalized = normalizer._normalize_record(
        record,
        default_type=default_type,
        audit_id=None,
    )

    return normalized.to_dict()


__all__ = [
    "NORMALIZER_VERSION",
    "SUPPORTED_TYPES",
    "NormalizedFinding",
    "NormalizationResult",
    "FindingNormalizer",
    "normalize_findings",
    "classify_finding",
]
