
"""
SEO Auditor - Platform Adapter Contracts.

Provides the shared interfaces and data contracts used by CMS and
e-commerce platform adapters.

Responsibilities:
- Define a common platform adapter protocol.
- Represent platform detection evidence.
- Represent platform detection results.
- Provide a consistent extraction context.
- Provide a consistent platform extraction result.
- Supply a reusable base adapter class.

Platform adapters enrich generic extraction. They must not replace
the canonical extraction pipeline or generate SEO findings directly.

This module intentionally uses only the Python standard library.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from math import isfinite
from types import MappingProxyType
from typing import (
    Any,
    Mapping,
    Protocol,
    Sequence,
    runtime_checkable,
)


# ============================================================
# CONSTANTS
# ============================================================

MIN_CONFIDENCE = 0.0
MAX_CONFIDENCE = 1.0

DEFAULT_PLATFORM_CONFIDENCE = 0.0

SUPPORTED_EVIDENCE_SOURCES = frozenset(
    {
        "html",
        "header",
        "url",
        "metadata",
        "structured_data",
        "response",
        "other",
    }
)


# ============================================================
# VALIDATION HELPERS
# ============================================================

def normalize_platform_name(name: str) -> str:
    """
    Normalize a platform identifier.

    Platform identifiers use lowercase ASCII letters, numbers,
    underscores and hyphens.
    """

    if not isinstance(name, str):
        raise TypeError(
            "Platform name must be a string."
        )

    normalized = name.strip().casefold()

    if not normalized:
        raise ValueError(
            "Platform name cannot be empty."
        )

    if not all(
        character.isascii()
        and (
            character.isalnum()
            or character in {"_", "-"}
        )
        for character in normalized
    ):
        raise ValueError(
            "Platform name may contain only ASCII letters, "
            "numbers, underscores and hyphens."
        )

    return normalized


def validate_confidence(
    confidence: float,
) -> float:
    """Validate and normalize a detection confidence value."""

    if isinstance(confidence, bool) or not isinstance(
        confidence,
        (int, float),
    ):
        raise TypeError(
            "Confidence must be a numeric value."
        )

    normalized = float(confidence)

    if not isfinite(normalized):
        raise ValueError(
            "Confidence must be finite."
        )

    if not MIN_CONFIDENCE <= normalized <= MAX_CONFIDENCE:
        raise ValueError(
            "Confidence must be between 0.0 and 1.0."
        )

    return normalized


def _freeze_mapping(
    value: Mapping[str, Any] | None,
) -> Mapping[str, Any]:
    """Return a read-only shallow copy of a mapping."""

    if value is None:
        return MappingProxyType({})

    if not isinstance(value, Mapping):
        raise TypeError(
            "Expected a mapping."
        )

    return MappingProxyType(
        dict(value)
    )


# ============================================================
# PLATFORM DETECTION EVIDENCE
# ============================================================

@dataclass(frozen=True, slots=True)
class DetectionEvidence:
    """
    One observable signal supporting a platform detection.

    Examples:
    - A WordPress generator meta tag.
    - A Shopify response header.
    - A WooCommerce-specific HTML class.

    Evidence is descriptive. One signal alone does not guarantee
    that the website uses a particular platform.
    """

    platform: str

    signal: str

    value: str

    source: str

    confidence: float = 0.5

    details: Mapping[str, Any] = field(
        default_factory=dict
    )

    def __post_init__(self) -> None:

        object.__setattr__(
            self,
            "platform",
            normalize_platform_name(
                self.platform
            ),
        )

        for field_name in (
            "signal",
            "value",
        ):

            field_value = getattr(
                self,
                field_name,
            )

            if not isinstance(field_value, str):
                raise TypeError(
                    f"{field_name} must be a string."
                )

            if not field_value.strip():
                raise ValueError(
                    f"{field_name} cannot be empty."
                )

        if self.source not in SUPPORTED_EVIDENCE_SOURCES:
            raise ValueError(
                f"Unsupported evidence source: {self.source!r}."
            )

        object.__setattr__(
            self,
            "confidence",
            validate_confidence(
                self.confidence
            ),
        )

        object.__setattr__(
            self,
            "details",
            _freeze_mapping(
                self.details
            ),
        )

    def to_dict(self) -> dict[str, Any]:
        """Return a serialization-friendly evidence dictionary."""

        return {
            "platform": self.platform,
            "signal": self.signal,
            "value": self.value,
            "source": self.source,
            "confidence": self.confidence,
            "details": dict(self.details),
        }


# ============================================================
# PLATFORM DETECTION RESULT
# ============================================================

@dataclass(frozen=True, slots=True)
class PlatformDetection:
    """
    Result of evaluating available platform detection evidence.

    A None platform means that no specific platform was identified.
    The generic adapter can then provide the extraction fallback.
    """

    platform: str | None

    confidence: float = DEFAULT_PLATFORM_CONFIDENCE

    evidence: tuple[DetectionEvidence, ...] = ()

    reason: str | None = None

    def __post_init__(self) -> None:

        if self.platform is not None:

            object.__setattr__(
                self,
                "platform",
                normalize_platform_name(
                    self.platform
                ),
            )

        object.__setattr__(
            self,
            "confidence",
            validate_confidence(
                self.confidence
            ),
        )

        object.__setattr__(
            self,
            "evidence",
            tuple(self.evidence),
        )

        if not all(
            isinstance(item, DetectionEvidence)
            for item in self.evidence
        ):
            raise TypeError(
                "Evidence must contain DetectionEvidence instances."
            )

        if self.platform is None and self.confidence != 0.0:
            raise ValueError(
                "An unidentified platform must have zero confidence."
            )

    @property
    def detected(self) -> bool:
        """Return whether a specific platform was identified."""

        return self.platform is not None

    @property
    def is_generic(self) -> bool:
        """Return whether generic extraction should be used."""

        return self.platform is None or self.platform == "generic"

    def to_dict(self) -> dict[str, Any]:

        return {
            "platform": self.platform,
            "confidence": self.confidence,
            "detected": self.detected,
            "is_generic": self.is_generic,
            "reason": self.reason,
            "evidence": [
                item.to_dict()
                for item in self.evidence
            ],
        }


# ============================================================
# PLATFORM EXTRACTION CONTEXT
# ============================================================

@dataclass(frozen=True, slots=True)
class PlatformExtractionContext:
    """
    Input context supplied to a platform adapter.

    Source HTML and rendered HTML are kept separate so that
    adapter observations do not accidentally mix their origins.

    An adapter may use rendered HTML when available, but must
    retain the ability to distinguish it from source HTML.
    """

    page_url: str

    source_html: str | bytes | None = None

    rendered_html: str | bytes | None = None

    final_url: str | None = None

    headers: Mapping[str, Any] = field(
        default_factory=dict
    )

    content_type: str | None = None

    page_metadata: Mapping[str, Any] = field(
        default_factory=dict
    )

    def __post_init__(self) -> None:

        if (
            not isinstance(self.page_url, str)
            or not self.page_url.strip()
        ):
            raise ValueError(
                "page_url must be a non-empty string."
            )

        if self.final_url is not None and not isinstance(
            self.final_url,
            str,
        ):
            raise TypeError(
                "final_url must be a string or None."
            )

        for field_name in (
            "source_html",
            "rendered_html",
        ):

            html = getattr(
                self,
                field_name,
            )

            if html is not None and not isinstance(
                html,
                (str, bytes),
            ):
                raise TypeError(
                    f"{field_name} must be str, bytes or None."
                )

        object.__setattr__(
            self,
            "headers",
            _freeze_mapping(
                self.headers
            ),
        )

        object.__setattr__(
            self,
            "page_metadata",
            _freeze_mapping(
                self.page_metadata
            ),
        )

    @property
    def source_html_available(self) -> bool:
        """Whether source HTML was supplied."""

        return self.source_html is not None

    @property
    def rendered_html_available(self) -> bool:
        """Whether rendered HTML was supplied."""

        return self.rendered_html is not None

    @property
    def preferred_html(self) -> str | bytes | None:
        """
        Return rendered HTML when available, otherwise source HTML.

        Callers should still use the availability properties
        to record which source produced their observations.
        """

        if self.rendered_html is not None:
            return self.rendered_html

        return self.source_html


# ============================================================
# PLATFORM EXTRACTION RESULT
# ============================================================

@dataclass(frozen=True, slots=True)
class PlatformExtractionResult:
    """
    Standard result returned by a platform adapter.

    The data mapping contains platform-specific enrichment.
    It is not a replacement for canonical SEO extraction records.

    Diagnostics describe adapter limitations or extraction problems.
    They must not be presented as confirmed SEO issues.
    """

    platform: str

    page_type: str | None = None

    data: Mapping[str, Any] = field(
        default_factory=dict
    )

    diagnostics: tuple[str, ...] = ()

    evidence: tuple[DetectionEvidence, ...] = ()

    def __post_init__(self) -> None:

        object.__setattr__(
            self,
            "platform",
            normalize_platform_name(
                self.platform
            ),
        )

        if self.page_type is not None:

            if not isinstance(self.page_type, str):
                raise TypeError(
                    "page_type must be a string or None."
                )

            if not self.page_type.strip():
                raise ValueError(
                    "page_type cannot be an empty string."
                )

        object.__setattr__(
            self,
            "data",
            _freeze_mapping(
                self.data
            ),
        )

        object.__setattr__(
            self,
            "diagnostics",
            tuple(self.diagnostics),
        )

        if not all(
            isinstance(item, str)
            for item in self.diagnostics
        ):
            raise TypeError(
                "Diagnostics must contain strings."
            )

        object.__setattr__(
            self,
            "evidence",
            tuple(self.evidence),
        )

        if not all(
            isinstance(item, DetectionEvidence)
            for item in self.evidence
        ):
            raise TypeError(
                "Evidence must contain DetectionEvidence instances."
            )

    def to_dict(self) -> dict[str, Any]:

        return {
            "platform": self.platform,
            "page_type": self.page_type,
            "data": dict(self.data),
            "diagnostics": list(self.diagnostics),
            "evidence": [
                item.to_dict()
                for item in self.evidence
            ],
        }


# ============================================================
# PLATFORM ADAPTER PROTOCOL
# ============================================================

@runtime_checkable
class PlatformAdapter(Protocol):
    """
    Structural interface required by every platform adapter.

    An adapter must expose:
    - name
    - display_name
    - detect()
    - extract()

    Detection returns observable evidence rather than a
    hard-coded platform assumption.
    """

    name: str

    display_name: str

    def detect(
        self,
        context: PlatformExtractionContext,
    ) -> Sequence[DetectionEvidence]:
        """Return evidence supporting this adapter's platform."""
        ...

    def extract(
        self,
        context: PlatformExtractionContext,
    ) -> PlatformExtractionResult:
        """Return platform-specific enrichment for one page."""
        ...


# ============================================================
# BASE PLATFORM ADAPTER
# ============================================================

class BasePlatformAdapter(ABC):
    """
    Reusable base class for platform-specific adapters.

    Subclasses provide their platform name and implement extract().
    They may override detect() to identify platform-specific signals.

    The default detection implementation returns no evidence.
    """

    name: str = "unknown"

    display_name: str = "Unknown platform"

    def __init__(self) -> None:

        self.name = normalize_platform_name(
            self.name
        )

        if (
            not isinstance(self.display_name, str)
            or not self.display_name.strip()
        ):
            raise ValueError(
                "display_name must be a non-empty string."
            )

    def detect(
        self,
        context: PlatformExtractionContext,
    ) -> Sequence[DetectionEvidence]:
        """
        Return no evidence by default.

        Concrete adapters override this method when they
        have reliable platform-specific detection signals.
        """

        return ()

    @abstractmethod
    def extract(
        self,
        context: PlatformExtractionContext,
    ) -> PlatformExtractionResult:
        """
        Extract platform-specific page enrichment.

        Subclasses must implement this method.
        """

        raise NotImplementedError


# ============================================================
# PUBLIC EXPORTS
# ============================================================

__all__ = [
    "BasePlatformAdapter",
    "DetectionEvidence",
    "PlatformAdapter",
    "PlatformDetection",
    "PlatformExtractionContext",
    "PlatformExtractionResult",
    "SUPPORTED_EVIDENCE_SOURCES",
    "normalize_platform_name",
    "validate_confidence",
]
