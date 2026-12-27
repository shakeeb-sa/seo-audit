
"""
SEO Auditor - Platform Detector.

Identifies publicly observable CMS and e-commerce platform signals.

Supported detections:
- WordPress
- WooCommerce
- Shopify
- Generic fallback

The detector:
- Uses existing page HTML, URL and HTTP headers.
- Examines source and rendered HTML independently.
- Collects explainable detection evidence.
- Calculates confidence from independent signals.
- Prefers WooCommerce over generic WordPress when appropriate.
- Performs no network requests or browser execution.

Detection is advisory. It does not guarantee that a website is
currently running a particular platform.
"""

from __future__ import annotations

import re

from dataclasses import dataclass
from html.parser import HTMLParser
from typing import Any, Iterable, Mapping
from urllib.parse import urlsplit

from platforms.base import (
    DetectionEvidence,
    PlatformDetection,
    PlatformExtractionContext,
    normalize_platform_name,
)


# ============================================================
# CONSTANTS
# ============================================================

DEFAULT_CONFIDENCE_THRESHOLD = 0.45

MAX_HTML_SCAN_BYTES = 5 * 1024 * 1024

SUPPORTED_PLATFORMS = (
    "woocommerce",
    "shopify",
    "wordpress",
)

PLATFORM_DISPLAY_NAMES = {
    "wordpress": "WordPress",
    "woocommerce": "WooCommerce",
    "shopify": "Shopify",
    "generic": "Generic HTML",
}

# Weights represent the strength of individual observable signals.
# They are combined rather than added directly.

WORDPRESS_SIGNAL_WEIGHTS = {
    "wordpress_generator": 0.95,
    "wp_content_path": 0.65,
    "wp_includes_path": 0.75,
    "wp_json_endpoint": 0.75,
    "wp_admin_path": 0.70,
}

WOOCOMMERCE_SIGNAL_WEIGHTS = {
    "woocommerce_generator": 0.98,
    "woocommerce_plugin_path": 0.90,
    "woocommerce_product_markup": 0.85,
    "woocommerce_cart_markup": 0.75,
    "woocommerce_body_class": 0.75,
}

SHOPIFY_SIGNAL_WEIGHTS = {
    "myshopify_domain": 0.99,
    "shopify_theme_object": 0.95,
    "shopify_header": 0.90,
    "shopify_storefront_global": 0.90,
    "shopify_cdn_resource": 0.80,
    "shopify_section_markup": 0.75,
}


# ============================================================
# HTML SIGNAL PARSER
# ============================================================

class _PlatformHTMLParser(HTMLParser):
    """
    Collect limited HTML attributes and metadata for platform detection.

    This parser does not retain the full document or execute scripts.
    """

    def __init__(self) -> None:

        super().__init__(
            convert_charrefs=True
        )

        self.generator_values: list[str] = []

        self.attribute_values: list[str] = []

        self.class_values: list[str] = []

        self.script_content: list[str] = []

        self._inside_script = False

    def handle_starttag(
        self,
        tag: str,
        attrs: list[tuple[str, str | None]],
    ) -> None:

        tag_name = tag.lower()

        attributes = {
            str(key).lower(): (
                value or ""
            )
            for key, value in attrs
            if key
        }

        if tag_name == "script":
            self._inside_script = True

        if tag_name == "meta":

            if (
                attributes.get("name", "").casefold()
                == "generator"
            ):

                generator = attributes.get(
                    "content",
                    "",
                ).strip()

                if generator:
                    self.generator_values.append(
                        generator
                    )

        for key in (
            "src",
            "href",
            "action",
            "id",
            "data-shopify",
            "data-product-id",
            "data-section-id",
        ):

            value = attributes.get(
                key,
                "",
            ).strip()

            if value:
                self.attribute_values.append(
                    value
                )

        class_value = attributes.get(
            "class",
            "",
        ).strip()

        if class_value:
            self.class_values.append(
                class_value
            )

    def handle_startendtag(
        self,
        tag: str,
        attrs: list[tuple[str, str | None]],
    ) -> None:

        self.handle_starttag(
            tag,
            attrs,
        )

        if tag.lower() == "script":
            self._inside_script = False

    def handle_endtag(
        self,
        tag: str,
    ) -> None:

        if tag.lower() == "script":
            self._inside_script = False

    def handle_data(
        self,
        data: str,
    ) -> None:

        if self._inside_script and data.strip():

            self.script_content.append(
                data[:100_000]
            )


# ============================================================
# INTERNAL DATA STRUCTURES
# ============================================================

@dataclass(frozen=True, slots=True)
class _HTMLSignals:
    """Signals extracted from one HTML document."""

    generator_values: tuple[str, ...]

    attributes: tuple[str, ...]

    classes: tuple[str, ...]

    script_content: tuple[str, ...]

    combined_text: str


# ============================================================
# GENERAL HELPERS
# ============================================================

def _normalize_text(
    value: Any,
) -> str:
    """Convert an optional value to normalized lowercase text."""

    if value is None:
        return ""

    if isinstance(value, bytes):

        value = value.decode(
            "utf-8",
            errors="replace",
        )

    if not isinstance(value, str):
        value = str(value)

    return value.casefold()


def _normalize_html(
    html: str | bytes | None,
) -> str:
    """Decode and limit HTML before inspection."""

    if html is None:
        return ""

    if isinstance(html, bytes):

        html = html[:MAX_HTML_SCAN_BYTES].decode(
            "utf-8",
            errors="replace",
        )

    if not isinstance(html, str):
        return ""

    encoded = html.encode(
        "utf-8",
        errors="replace",
    )

    if len(encoded) > MAX_HTML_SCAN_BYTES:

        html = encoded[
            :MAX_HTML_SCAN_BYTES
        ].decode(
            "utf-8",
            errors="replace",
        )

    return html


def _parse_html(
    html: str | bytes | None,
) -> _HTMLSignals:
    """Extract HTML attributes and platform-related metadata."""

    normalized_html = _normalize_html(
        html
    )

    if not normalized_html:

        return _HTMLSignals(
            generator_values=(),
            attributes=(),
            classes=(),
            script_content=(),
            combined_text="",
        )

    parser = _PlatformHTMLParser()

    try:

        parser.feed(
            normalized_html
        )

        parser.close()

    except Exception:
        # HTML detection must remain best-effort.
        # Raw text inspection below still provides useful evidence.
        pass

    combined_text = normalized_html.casefold()

    return _HTMLSignals(
        generator_values=tuple(
            parser.generator_values
        ),
        attributes=tuple(
            parser.attribute_values
        ),
        classes=tuple(
            parser.class_values
        ),
        script_content=tuple(
            parser.script_content
        ),
        combined_text=combined_text,
    )


def _normalize_headers(
    headers: Mapping[str, Any] | None,
) -> dict[str, str]:
    """Normalize HTTP header names without assuming header casing."""

    if not isinstance(headers, Mapping):
        return {}

    normalized = {}

    for key, value in headers.items():

        if value is None:
            continue

        normalized[str(key).strip().casefold()] = str(
            value
        ).strip()

    return normalized


def _combine_confidence(
    weights: Iterable[float],
) -> float:
    """
    Combine independent signal weights.

    The calculation is:

        1 - product(1 - signal_weight)

    This rewards multiple independent observations without
    simply adding confidence values above 1.0.
    """

    remaining_probability = 1.0

    for weight in weights:

        normalized_weight = max(
            0.0,
            min(
                1.0,
                float(weight),
            ),
        )

        remaining_probability *= (
            1.0 - normalized_weight
        )

    return round(
        1.0 - remaining_probability,
        4,
    )


def _make_evidence(
    *,
    platform: str,
    signal: str,
    value: str,
    source: str,
    confidence: float,
    details: Mapping[str, Any] | None = None,
) -> DetectionEvidence:

    return DetectionEvidence(
        platform=platform,
        signal=signal,
        value=value[:500],
        source=source,
        confidence=confidence,
        details=dict(details or {}),
    )


# ============================================================
# PLATFORM DETECTOR
# ============================================================

class PlatformDetector:
    """
    Detect WordPress, WooCommerce and Shopify using observable signals.

    The detector accepts an existing PlatformExtractionContext.
    It never fetches pages or executes JavaScript.

    Usage:

        detector = PlatformDetector()

        result = detector.detect(context)

        print(result.platform)
        print(result.confidence)
        print(result.evidence)
    """

    def __init__(
        self,
        *,
        confidence_threshold: float = DEFAULT_CONFIDENCE_THRESHOLD,
    ) -> None:

        if isinstance(confidence_threshold, bool) or not isinstance(
            confidence_threshold,
            (int, float),
        ):

            raise TypeError(
                "confidence_threshold must be numeric."
            )

        confidence_threshold = float(
            confidence_threshold
        )

        if not 0.0 <= confidence_threshold <= 1.0:

            raise ValueError(
                "confidence_threshold must be between 0.0 and 1.0."
            )

        self.confidence_threshold = (
            confidence_threshold
        )

    # --------------------------------------------------------
    # PUBLIC API
    # --------------------------------------------------------

    def detect(
        self,
        context: PlatformExtractionContext,
    ) -> PlatformDetection:
        """
        Detect the most likely platform for a page.

        Returns a generic fallback result when no candidate
        reaches the configured confidence threshold.
        """

        if not isinstance(
            context,
            PlatformExtractionContext,
        ):

            raise TypeError(
                "context must be a PlatformExtractionContext instance."
            )

        source_signals = _parse_html(
            context.source_html
        )

        rendered_signals = _parse_html(
            context.rendered_html
        )

        headers = _normalize_headers(
            context.headers
        )

        page_url = context.final_url or context.page_url

        url_parts = urlsplit(
            page_url
        )

        hostname = (
            url_parts.hostname or ""
        ).casefold()

        candidates = {
            "wordpress": [],
            "woocommerce": [],
            "shopify": [],
        }

        self._detect_wordpress(
            candidates["wordpress"],
            source_signals,
            rendered_signals,
        )

        self._detect_woocommerce(
            candidates["woocommerce"],
            source_signals,
            rendered_signals,
        )

        self._detect_shopify(
            candidates["shopify"],
            source_signals,
            rendered_signals,
            headers,
            hostname,
        )

        scores = {
            platform: _combine_confidence(
                item.confidence
                for item in evidence
            )
            for platform, evidence in candidates.items()
        }

        selected_platform = self._select_platform(
            scores
        )

        if selected_platform is None:

            return PlatformDetection(
                platform=None,
                confidence=0.0,
                evidence=(),
                reason=(
                    "No supported platform produced sufficient "
                    "detection evidence. Generic HTML extraction "
                    "should be used."
                ),
            )

        selected_evidence = tuple(
            candidates[selected_platform]
        )

        return PlatformDetection(
            platform=selected_platform,
            confidence=scores[selected_platform],
            evidence=selected_evidence,
            reason=(
                f"{PLATFORM_DISPLAY_NAMES[selected_platform]} "
                "was identified using observable page signals."
            ),
        )

    # --------------------------------------------------------
    # PLATFORM SELECTION
    # --------------------------------------------------------

    def _select_platform(
        self,
        scores: Mapping[str, float],
    ) -> str | None:
        """Select the strongest qualifying platform candidate."""

        qualifying = [
            platform
            for platform, confidence in scores.items()
            if confidence >= self.confidence_threshold
        ]

        if not qualifying:
            return None

        # WooCommerce is more specific than WordPress.
        # When WooCommerce has qualifying evidence, prefer it.
        if "woocommerce" in qualifying:
            return "woocommerce"

        # Shopify has distinct storefront signals.
        if "shopify" in qualifying:
            return "shopify"

        if "wordpress" in qualifying:
            return "wordpress"

        return None

    # --------------------------------------------------------
    # WORDPRESS DETECTION
    # --------------------------------------------------------

    def _detect_wordpress(
        self,
        evidence: list[DetectionEvidence],
        source: _HTMLSignals,
        rendered: _HTMLSignals,
    ) -> None:

        documents = (
            ("source", source),
            ("rendered", rendered),
        )

        seen_signals = set()

        for variant, signals in documents:

            for generator in signals.generator_values:

                if re.search(
                    r"\bwordpress\b",
                    generator,
                    re.IGNORECASE,
                ):

                    key = (
                        "wordpress_generator",
                        generator.casefold(),
                    )

                    if key not in seen_signals:

                        evidence.append(
                            _make_evidence(
                                platform="wordpress",
                                signal="wordpress_generator",
                                value=generator,
                                source="metadata",
                                confidence=WORDPRESS_SIGNAL_WEIGHTS[
                                    "wordpress_generator"
                                ],
                                details={
                                    "html_variant": variant,
                                },
                            )
                        )

                        seen_signals.add(key)

            text = signals.combined_text

            checks = (
                (
                    "wp_content_path",
                    r"(?:/|\\b)wp-content/",
                ),
                (
                    "wp_includes_path",
                    r"(?:/|\\b)wp-includes/",
                ),
                (
                    "wp_json_endpoint",
                    r"/wp-json(?:/|\\b|[?#])",
                ),
                (
                    "wp_admin_path",
                    r"/wp-admin(?:/|\\b|[?#])",
                ),
            )

            for signal_name, pattern in checks:

                if re.search(
                    pattern,
                    text,
                    re.IGNORECASE,
                ):

                    key = (
                        signal_name,
                        variant,
                    )

                    if key not in seen_signals:

                        evidence.append(
                            _make_evidence(
                                platform="wordpress",
                                signal=signal_name,
                                value=pattern,
                                source="html",
                                confidence=WORDPRESS_SIGNAL_WEIGHTS[
                                    signal_name
                                ],
                                details={
                                    "html_variant": variant,
                                },
                            )
                        )

                        seen_signals.add(key)

    # --------------------------------------------------------
    # WOOCOMMERCE DETECTION
    # --------------------------------------------------------

    def _detect_woocommerce(
        self,
        evidence: list[DetectionEvidence],
        source: _HTMLSignals,
        rendered: _HTMLSignals,
    ) -> None:

        documents = (
            ("source", source),
            ("rendered", rendered),
        )

        seen_signals = set()

        for variant, signals in documents:

            text = signals.combined_text

            if re.search(
                r"\bwoocommerce\b",
                text,
                re.IGNORECASE,
            ):

                generator_match = re.search(
                    r"woocommerce[^\"'<>\s]*",
                    text,
                    re.IGNORECASE,
                )

                signal_name = (
                    "woocommerce_generator"
                    if generator_match
                    else "woocommerce_plugin_path"
                )

                value = (
                    generator_match.group(0)
                    if generator_match
                    else "woocommerce marker"
                )

                key = (
                    signal_name,
                    variant,
                )

                if key not in seen_signals:

                    evidence.append(
                        _make_evidence(
                            platform="woocommerce",
                            signal=signal_name,
                            value=value,
                            source="html",
                            confidence=WOOCOMMERCE_SIGNAL_WEIGHTS[
                                signal_name
                            ],
                            details={
                                "html_variant": variant,
                            },
                        )
                    )

                    seen_signals.add(key)

            if re.search(
                r"\bproduct-type-(?:simple|variable|grouped|external)\b"
                r"|\bwoocommerce-Price-amount\b"
                r"|\bwc-block-components\b",
                text,
                re.IGNORECASE,
            ):

                key = (
                    "woocommerce_product_markup",
                    variant,
                )

                if key not in seen_signals:

                    evidence.append(
                        _make_evidence(
                            platform="woocommerce",
                            signal="woocommerce_product_markup",
                            value="WooCommerce product markup",
                            source="html",
                            confidence=WOOCOMMERCE_SIGNAL_WEIGHTS[
                                "woocommerce_product_markup"
                            ],
                            details={
                                "html_variant": variant,
                            },
                        )
                    )

                    seen_signals.add(key)

            if re.search(
                r"\bwoocommerce-cart\b"
                r"|\bwc-proceed-to-checkout\b"
                r"|\badd_to_cart\b",
                text,
                re.IGNORECASE,
            ):

                key = (
                    "woocommerce_cart_markup",
                    variant,
                )

                if key not in seen_signals:

                    evidence.append(
                        _make_evidence(
                            platform="woocommerce",
                            signal="woocommerce_cart_markup",
                            value="WooCommerce cart markup",
                            source="html",
                            confidence=WOOCOMMERCE_SIGNAL_WEIGHTS[
                                "woocommerce_cart_markup"
                            ],
                            details={
                                "html_variant": variant,
                            },
                        )
                    )

                    seen_signals.add(key)

            class_text = " ".join(
                signals.classes
            ).casefold()

            if re.search(
                r"\bwoocommerce\b",
                class_text,
            ):

                key = (
                    "woocommerce_body_class",
                    variant,
                )

                if key not in seen_signals:

                    evidence.append(
                        _make_evidence(
                            platform="woocommerce",
                            signal="woocommerce_body_class",
                            value="woocommerce HTML class",
                            source="html",
                            confidence=WOOCOMMERCE_SIGNAL_WEIGHTS[
                                "woocommerce_body_class"
                            ],
                            details={
                                "html_variant": variant,
                            },
                        )
                    )

                    seen_signals.add(key)

    # --------------------------------------------------------
    # SHOPIFY DETECTION
    # --------------------------------------------------------

    def _detect_shopify(
        self,
        evidence: list[DetectionEvidence],
        source: _HTMLSignals,
        rendered: _HTMLSignals,
        headers: Mapping[str, str],
        hostname: str,
    ) -> None:

        seen_signals = set()

        def add(
            signal: str,
            value: str,
            source_name: str,
            variant: str | None = None,
        ) -> None:

            key = (
                signal,
                value.casefold(),
            )

            if key in seen_signals:
                return

            details = {}

            if variant:
                details["html_variant"] = variant

            evidence.append(
                _make_evidence(
                    platform="shopify",
                    signal=signal,
                    value=value,
                    source=source_name,
                    confidence=SHOPIFY_SIGNAL_WEIGHTS[
                        signal
                    ],
                    details=details,
                )
            )

            seen_signals.add(key)

        # Storefront domain.
        if hostname.endswith(".myshopify.com"):

            add(
                "myshopify_domain",
                hostname,
                "url",
            )

        # Shopify-specific HTTP response headers.
        for header_name, header_value in headers.items():

            if (
                header_name.startswith("x-shopify-")
                or header_name in {
                    "x-sorting-hat-podid",
                    "x-sorting-hat-shopid",
                }
            ):

                add(
                    "shopify_header",
                    f"{header_name}: {header_value}",
                    "header",
                )

        # Inspect source and rendered documents independently.
        for variant, signals in (
            ("source", source),
            ("rendered", rendered),
        ):

            text = signals.combined_text

            script_text = " ".join(
                signals.script_content
            ).casefold()

            if re.search(
                r"\bshopify\.theme\b",
                text,
                re.IGNORECASE,
            ):

                add(
                    "shopify_theme_object",
                    "Shopify.theme",
                    "html",
                    variant,
                )

            if re.search(
                r"\bshopifyanalytics\b"
                r"|\bshopify\.routes\b"
                r"|\bshopify\.shop\b",
                text,
                re.IGNORECASE,
            ):

                add(
                    "shopify_storefront_global",
                    "Shopify storefront JavaScript global",
                    "html",
                    variant,
                )

            if re.search(
                r"(?:https?:)?//cdn\.shopify\.com/"
                r"|cdn\.shopify\.com/",
                text,
                re.IGNORECASE,
            ):

                add(
                    "shopify_cdn_resource",
                    "cdn.shopify.com",
                    "html",
                    variant,
                )

            if re.search(
                r"\bshopify-section-[a-z0-9_-]+"
                r"|\bshopify-section\b",
                text,
                re.IGNORECASE,
            ):

                add(
                    "shopify_section_markup",
                    "Shopify section markup",
                    "html",
                    variant,
                )

            if re.search(
                r"\bshopify\.theme\b",
                script_text,
                re.IGNORECASE,
            ):

                add(
                    "shopify_theme_object",
                    "Shopify.theme script content",
                    "html",
                    variant,
                )


# ============================================================
# CONVENIENCE FUNCTION
# ============================================================

def detect_platform(
    context: PlatformExtractionContext,
    *,
    confidence_threshold: float = DEFAULT_CONFIDENCE_THRESHOLD,
) -> PlatformDetection:
    """
    Convenience function for one-off platform detection.

    Example:

        result = detect_platform(context)

        if result.platform is None:
            # Use generic HTML extraction.
            ...
    """

    detector = PlatformDetector(
        confidence_threshold=confidence_threshold
    )

    return detector.detect(
        context
    )


# ============================================================
# PUBLIC EXPORTS
# ============================================================

__all__ = [
    "DEFAULT_CONFIDENCE_THRESHOLD",
    "PLATFORM_DISPLAY_NAMES",
    "SUPPORTED_PLATFORMS",
    "PlatformDetector",
    "detect_platform",
]
