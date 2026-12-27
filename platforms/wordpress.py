
"""
SEO Auditor - WordPress Platform Adapter.

Extracts publicly observable WordPress-specific signals and
classifies common WordPress page types.

Responsibilities:
- Detect WordPress generator metadata.
- Identify wp-content and wp-includes resources.
- Discover publicly advertised REST API endpoints.
- Identify publicly exposed theme and plugin asset paths.
- Inspect WordPress body classes.
- Classify common WordPress page types.
- Keep source and rendered HTML observations separate.

The adapter performs no network requests, authentication,
administrative access or website modifications.

Python standard library only.
"""

from __future__ import annotations

import re

from html.parser import HTMLParser
from typing import Any
from urllib.parse import urljoin, urlsplit

from platforms.base import (
    BasePlatformAdapter,
    DetectionEvidence,
    PlatformExtractionContext,
    PlatformExtractionResult,
)


# ============================================================
# CONSTANTS
# ============================================================

MAX_HTML_CHARS = 2 * 1024 * 1024

MAX_ITEMS = 500

MAX_VALUE_LENGTH = 2_000

WORDPRESS_ASSET_PATTERN = re.compile(
    r"/wp-content/(?:themes|plugins)/"
    r"([a-zA-Z0-9._-]+)",
    re.IGNORECASE,
)

WORDPRESS_THEME_PATTERN = re.compile(
    r"/wp-content/themes/"
    r"([a-zA-Z0-9._-]+)",
    re.IGNORECASE,
)

WORDPRESS_PLUGIN_PATTERN = re.compile(
    r"/wp-content/plugins/"
    r"([a-zA-Z0-9._-]+)",
    re.IGNORECASE,
)

WORDPRESS_ASSET_ROOT_PATTERN = re.compile(
    r"/wp-content/",
    re.IGNORECASE,
)

WORDPRESS_INCLUDES_PATTERN = re.compile(
    r"/wp-includes/",
    re.IGNORECASE,
)

WORDPRESS_REST_PATTERN = re.compile(
    r"/wp-json(?:/|$|[?#])",
    re.IGNORECASE,
)


# ============================================================
# HTML PARSER
# ============================================================

class _WordPressHTMLParser(HTMLParser):
    """Collect WordPress-related signals from one HTML document."""

    def __init__(self) -> None:

        super().__init__(
            convert_charrefs=True
        )

        self.generator_values: list[str] = []

        self.resource_urls: list[str] = []

        self.body_classes: list[str] = []

        self.rest_api_urls: list[str] = []

        self.rest_api_link_present = False

        self.canonical_urls: list[str] = []

        self.structured_data_types: list[str] = []

        self.title_parts: list[str] = []

        self.title = ""

        self.title_active = False

        self.heading_counts = {
            f"h{level}": 0
            for level in range(1, 7)
        }

        self.has_article = False

        self.has_main = False

    def handle_starttag(
        self,
        tag: str,
        attrs: list[tuple[str, str | None]],
    ) -> None:

        tag = tag.casefold()

        attributes = {
            str(key).casefold(): value or ""
            for key, value in attrs
            if key
        }

        if tag == "title":

            self.title_active = True
            self.title_parts = []

        elif tag == "meta":

            if (
                attributes.get("name", "").casefold()
                == "generator"
            ):

                value = attributes.get(
                    "content",
                    "",
                ).strip()

                if value and len(self.generator_values) < MAX_ITEMS:

                    self.generator_values.append(
                        value[:MAX_VALUE_LENGTH]
                    )

        elif tag == "body":

            classes = attributes.get(
                "class",
                "",
            ).split()

            self.body_classes.extend(
                item[:200]
                for item in classes[:MAX_ITEMS]
            )

        elif tag == "link":

            self._process_link(
                attributes
            )

        elif tag in {"script", "img", "iframe", "source"}:

            src = attributes.get(
                "src",
                "",
            ).strip()

            if src:
                self._add_resource(src)

        elif tag == "a":

            href = attributes.get(
                "href",
                "",
            ).strip()

            if href:
                self._add_resource(href)

        if tag in self.heading_counts:

            self.heading_counts[tag] += 1

        if tag == "article":
            self.has_article = True

        if tag == "main":
            self.has_main = True

        itemtype = attributes.get(
            "itemtype",
            "",
        ).strip()

        if itemtype and len(self.structured_data_types) < MAX_ITEMS:

            self.structured_data_types.append(
                itemtype[:MAX_VALUE_LENGTH]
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

        self.handle_endtag(
            tag
        )

    def handle_endtag(
        self,
        tag: str,
    ) -> None:

        if tag.casefold() == "title":

            self.title = " ".join(
                " ".join(self.title_parts).split()
            )

            self.title_active = False

    def handle_data(
        self,
        data: str,
    ) -> None:

        if self.title_active:
            self.title_parts.append(data)

    def _add_resource(
        self,
        value: str,
    ) -> None:

        if len(self.resource_urls) >= MAX_ITEMS:
            return

        self.resource_urls.append(
            value[:MAX_VALUE_LENGTH]
        )

    def _process_link(
        self,
        attributes: dict[str, str],
    ) -> None:

        href = attributes.get(
            "href",
            "",
        ).strip()

        rel_values = {
            item.casefold()
            for item in attributes.get(
                "rel",
                "",
            ).split()
        }

        if not href:
            return

        self._add_resource(href)

        if "canonical" in rel_values:

            if len(self.canonical_urls) < MAX_ITEMS:

                self.canonical_urls.append(
                    href[:MAX_VALUE_LENGTH]
                )

        if any(
            item in {
                "https://api.w.org/",
                "https://api.w.org",
            }
            for item in rel_values
        ):

            self.rest_api_link_present = True

            if len(self.rest_api_urls) < MAX_ITEMS:

                self.rest_api_urls.append(
                    href[:MAX_VALUE_LENGTH]
                )

        if WORDPRESS_REST_PATTERN.search(href):

            if len(self.rest_api_urls) < MAX_ITEMS:

                self.rest_api_urls.append(
                    href[:MAX_VALUE_LENGTH]
                )

    def to_dict(self) -> dict[str, Any]:

        return {
            "generator_values": list(
                self.generator_values
            ),
            "resource_urls": list(
                self.resource_urls
            ),
            "body_classes": list(
                self.body_classes
            ),
            "rest_api_urls": list(
                dict.fromkeys(self.rest_api_urls)
            ),
            "rest_api_link_present": (
                self.rest_api_link_present
            ),
            "canonical_urls": list(
                self.canonical_urls
            ),
            "structured_data_types": list(
                self.structured_data_types
            ),
            "title": self.title or None,
            "heading_counts": dict(
                self.heading_counts
            ),
            "has_article": self.has_article,
            "has_main": self.has_main,
        }


# ============================================================
# HTML HELPERS
# ============================================================

def _normalize_html(
    html: str | bytes | None,
) -> tuple[str | None, bool]:
    """Decode HTML and apply a bounded inspection limit."""

    if html is None:
        return None, False

    if isinstance(html, bytes):

        html = html.decode(
            "utf-8",
            errors="replace",
        )

    if not isinstance(html, str):

        raise TypeError(
            "HTML must be a string, bytes or None."
        )

    if not html.strip():
        return None, False

    truncated = len(html) > MAX_HTML_CHARS

    if truncated:

        html = html[
            :MAX_HTML_CHARS
        ]

    return html, truncated


def _parse_html(
    html: str | bytes | None,
) -> tuple[dict[str, Any] | None, list[str]]:
    """Parse one HTML document and return observations."""

    diagnostics = []

    try:

        normalized, truncated = _normalize_html(
            html
        )

    except (TypeError, ValueError) as exc:

        return (
            None,
            [
                f"HTML input error: {exc}"
            ],
        )

    if normalized is None:
        return None, diagnostics

    if truncated:

        diagnostics.append(
            f"HTML inspection was limited to "
            f"{MAX_HTML_CHARS} characters."
        )

    parser = _WordPressHTMLParser()

    try:

        parser.feed(
            normalized
        )

        parser.close()

    except Exception as exc:

        diagnostics.append(
            "HTML parsing warning: "
            f"{type(exc).__name__}: {exc}"
        )

    return (
        parser.to_dict(),
        diagnostics,
    )


def _normalize_headers(
    headers: Any,
) -> dict[str, str]:
    """Normalize HTTP response header names."""

    if not isinstance(headers, dict) and not hasattr(
        headers,
        "items",
    ):
        return {}

    result = {}

    try:

        for key, value in headers.items():

            if value is None:
                continue

            result[
                str(key).strip().casefold()
            ] = str(value).strip()

    except Exception:

        return {}

    return result


def _resolve_url(
    value: str,
    base_url: str,
) -> str | None:
    """Resolve an observed URL without performing a request."""

    try:

        resolved = urljoin(
            base_url,
            value,
        )

        parts = urlsplit(
            resolved
        )

        if parts.scheme.casefold() not in {
            "http",
            "https",
        }:
            return None

        if not parts.hostname:
            return None

        return resolved

    except (TypeError, ValueError):

        return None


def _unique(
    values: list[str],
) -> list[str]:

    return list(
        dict.fromkeys(
            value
            for value in values
            if value
        )
    )


# ============================================================
# WORDPRESS OBSERVATION HELPERS
# ============================================================

def _extract_asset_observations(
    document: dict[str, Any],
    base_url: str,
) -> dict[str, Any]:
    """Identify publicly exposed WordPress theme and plugin assets."""

    theme_names = []

    plugin_names = []

    wp_content_urls = []

    wp_includes_urls = []

    for resource in document.get(
        "resource_urls",
        [],
    ):

        resolved = _resolve_url(
            resource,
            base_url,
        )

        if resolved is None:
            continue

        path = urlsplit(
            resolved
        ).path

        if WORDPRESS_ASSET_ROOT_PATTERN.search(path):

            wp_content_urls.append(
                resolved
            )

        if WORDPRESS_INCLUDES_PATTERN.search(path):

            wp_includes_urls.append(
                resolved
            )

        theme_match = WORDPRESS_THEME_PATTERN.search(
            path
        )

        if theme_match:

            theme_names.append(
                theme_match.group(1)
            )

        plugin_match = WORDPRESS_PLUGIN_PATTERN.search(
            path
        )

        if plugin_match:

            plugin_names.append(
                plugin_match.group(1)
            )

    return {
        "wp_content_resource_count": len(
            wp_content_urls
        ),
        "wp_includes_resource_count": len(
            wp_includes_urls
        ),
        "wp_content_urls": _unique(
            wp_content_urls
        ),
        "wp_includes_urls": _unique(
            wp_includes_urls
        ),
        "theme_names": _unique(
            theme_names
        ),
        "plugin_names": _unique(
            plugin_names
        ),
    }


def _extract_rest_observations(
    document: dict[str, Any],
    base_url: str,
) -> dict[str, Any]:
    """Collect publicly advertised WordPress REST API URLs."""

    endpoints = []

    for value in document.get(
        "rest_api_urls",
        [],
    ):

        resolved = _resolve_url(
            value,
            base_url,
        )

        if resolved:

            endpoints.append(
                resolved
            )

    return {
        "advertised": bool(
            document.get("rest_api_link_present")
            or endpoints
        ),
        "endpoints": _unique(
            endpoints
        ),
        "endpoint_count": len(
            _unique(endpoints)
        ),
    }


# ============================================================
# WORDPRESS PAGE CLASSIFICATION
# ============================================================

def _classify_wordpress_page(
    page_url: str,
    document: dict[str, Any],
) -> tuple[str, list[str]]:
    """
    Classify common WordPress page types.

    Classification is descriptive and uses publicly observable
    WordPress body classes, structured-data types and URL paths.
    """

    reasons = []

    classes = {
        item.casefold()
        for item in document.get(
            "body_classes",
            [],
        )
    }

    try:

        path = urlsplit(
            page_url
        ).path.casefold()

    except (TypeError, ValueError):

        path = ""

    segments = [
        segment
        for segment in path.split("/")
        if segment
    ]

    schema_types = " ".join(
        document.get(
            "structured_data_types",
            [],
        )
    ).casefold()

    if (
        "error404" in classes
        or "error-404" in classes
        or "404" in classes
    ):

        return (
            "not_found",
            ["WordPress 404 body class detected."],
        )

    if (
        "search" in classes
        or "search-results" in classes
    ):

        return (
            "search",
            ["WordPress search body class detected."],
        )

    if (
        "woocommerce" in classes
        and (
            "single-product" in classes
            or "product" in classes
        )
    ):

        return (
            "product",
            ["WordPress WooCommerce product classes detected."],
        )

    if (
        "single" in classes
        or any(
            value in classes
            for value in (
                "single-post",
                "single-post-type",
            )
        )
    ):

        if "product" in classes:
            return (
                "product",
                ["WordPress single product body class detected."],
            )

        return (
            "article",
            ["WordPress single content body class detected."],
        )

    if "page" in classes:

        return (
            "page",
            ["WordPress page body class detected."],
        )

    if (
        "category" in classes
        or "category-archive" in classes
    ):

        return (
            "category",
            ["WordPress category archive body class detected."],
        )

    if "tag" in classes:

        return (
            "tag_archive",
            ["WordPress tag archive body class detected."],
        )

    if "author" in classes:

        return (
            "author_archive",
            ["WordPress author archive body class detected."],
        )

    if "date" in classes:

        return (
            "date_archive",
            ["WordPress date archive body class detected."],
        )

    if "archive" in classes:

        return (
            "archive",
            ["WordPress archive body class detected."],
        )

    if "home" in classes:

        return (
            "blog_home",
            ["WordPress home body class detected."],
        )

    if "blog" in classes:

        return (
            "blog_home",
            ["WordPress blog body class detected."],
        )

    if (
        "schema.org/product" in schema_types
        or "schema.org/individualproduct" in schema_types
    ):

        return (
            "product",
            ["Product structured-data type detected."],
        )

    if (
        "schema.org/article" in schema_types
        or "schema.org/blogposting" in schema_types
        or "schema.org/newsarticle" in schema_types
    ):

        return (
            "article",
            ["Article structured-data type detected."],
        )

    if any(
        segment in {
            "category",
            "categories",
        }
        for segment in segments
    ):

        return (
            "category",
            ["Category-like URL path detected."],
        )

    if any(
        segment in {
            "tag",
            "tags",
        }
        for segment in segments
    ):

        return (
            "tag_archive",
            ["Tag-like URL path detected."],
        )

    if path in {
        "",
        "/",
    }:

        return (
            "homepage",
            ["Root URL path detected."],
        )

    if document.get("has_article"):

        return (
            "article",
            ["Semantic article element detected."],
        )

    reasons.append(
        "No reliable WordPress page-type signal was identified."
    )

    return (
        "unknown",
        reasons,
    )


# ============================================================
# WORDPRESS ADAPTER
# ============================================================

class WordPressAdapter(BasePlatformAdapter):
    """
    WordPress-specific platform adapter.

    Detects publicly visible WordPress signals and collects
    WordPress-specific page observations.

    Usage:

        adapter = WordPressAdapter()

        evidence = adapter.detect(context)

        result = adapter.extract(context)
    """

    name = "wordpress"

    display_name = "WordPress"

    # --------------------------------------------------------
    # DETECTION
    # --------------------------------------------------------

    def detect(
        self,
        context: PlatformExtractionContext,
    ) -> tuple[DetectionEvidence, ...]:
        """Return observable WordPress detection evidence."""

        if not isinstance(
            context,
            PlatformExtractionContext,
        ):

            raise TypeError(
                "context must be a PlatformExtractionContext instance."
            )

        evidence = []

        seen = set()

        documents = (
            ("source", context.source_html),
            ("rendered", context.rendered_html),
        )

        for variant, html in documents:

            document, _ = _parse_html(
                html
            )

            if document is None:
                continue

            for generator in document.get(
                "generator_values",
                [],
            ):

                if re.search(
                    r"\bwordpress\b",
                    generator,
                    re.IGNORECASE,
                ):

                    self._add_evidence(
                        evidence,
                        seen,
                        signal="wordpress_generator",
                        value=generator,
                        source="metadata",
                        confidence=0.98,
                        variant=variant,
                    )

            resources = document.get(
                "resource_urls",
                [],
            )

            for resource in resources:

                if WORDPRESS_ASSET_ROOT_PATTERN.search(
                    resource
                ):

                    self._add_evidence(
                        evidence,
                        seen,
                        signal="wp_content_path",
                        value=resource,
                        source="html",
                        confidence=0.72,
                        variant=variant,
                    )

                if WORDPRESS_INCLUDES_PATTERN.search(
                    resource
                ):

                    self._add_evidence(
                        evidence,
                        seen,
                        signal="wp_includes_path",
                        value=resource,
                        source="html",
                        confidence=0.80,
                        variant=variant,
                    )

                if WORDPRESS_REST_PATTERN.search(
                    resource
                ):

                    self._add_evidence(
                        evidence,
                        seen,
                        signal="wp_rest_api_path",
                        value=resource,
                        source="html",
                        confidence=0.78,
                        variant=variant,
                    )

            if document.get(
                "rest_api_link_present"
            ):

                self._add_evidence(
                    evidence,
                    seen,
                    signal="wp_rest_api_discovery_link",
                    value="https://api.w.org/",
                    source="html",
                    confidence=0.90,
                    variant=variant,
                )

            body_classes = document.get(
                "body_classes",
                [],
            )

            if any(
                item.casefold() in {
                    "wp-singular",
                    "wp-theme",
                    "wordpress",
                }
                for item in body_classes
            ):

                self._add_evidence(
                    evidence,
                    seen,
                    signal="wordpress_body_class",
                    value="WordPress-specific body class",
                    source="html",
                    confidence=0.75,
                    variant=variant,
                )

        return tuple(evidence)

    @staticmethod
    def _add_evidence(
        evidence: list[DetectionEvidence],
        seen: set[tuple[str, str]],
        *,
        signal: str,
        value: str,
        source: str,
        confidence: float,
        variant: str,
    ) -> None:
        """Append one distinct detection observation."""

        key = (
            signal,
            value.casefold(),
        )

        if key in seen:
            return

        evidence.append(
            DetectionEvidence(
                platform="wordpress",
                signal=signal,
                value=value[:MAX_VALUE_LENGTH],
                source=source,
                confidence=confidence,
                details={
                    "html_variant": variant,
                },
            )
        )

        seen.add(key)

    # --------------------------------------------------------
    # EXTRACTION
    # --------------------------------------------------------

    def extract(
        self,
        context: PlatformExtractionContext,
    ) -> PlatformExtractionResult:
        """Extract WordPress-specific page observations."""

        if not isinstance(
            context,
            PlatformExtractionContext,
        ):

            raise TypeError(
                "context must be a PlatformExtractionContext instance."
            )

        diagnostics = []

        page_url = (
            context.final_url
            or context.page_url
        )

        source_document, source_diagnostics = _parse_html(
            context.source_html
        )

        rendered_document, rendered_diagnostics = _parse_html(
            context.rendered_html
        )

        diagnostics.extend(
            f"Source: {item}"
            for item in source_diagnostics
        )

        diagnostics.extend(
            f"Rendered: {item}"
            for item in rendered_diagnostics
        )

        if source_document is None and rendered_document is None:

            diagnostics.append(
                "No usable source or rendered HTML was supplied. "
                "WordPress-specific extraction is unavailable."
            )

            return PlatformExtractionResult(
                platform=self.name,
                page_type="unknown",
                data={
                    "page_url": context.page_url,
                    "final_url": context.final_url,
                    "html_available": False,
                    "source_html_available": False,
                    "rendered_html_available": False,
                    "observations": {
                        "source": None,
                        "rendered": None,
                    },
                },
                diagnostics=tuple(diagnostics),
                evidence=(),
            )

        preferred_document = (
            rendered_document
            if rendered_document is not None
            else source_document
        )

        preferred_source = (
            "rendered"
            if rendered_document is not None
            else "source"
        )

        assets = _extract_asset_observations(
            preferred_document,
            page_url,
        )

        rest_api = _extract_rest_observations(
            preferred_document,
            page_url,
        )

        page_type, classification_reasons = (
            _classify_wordpress_page(
                page_url,
                preferred_document,
            )
        )

        headers = _normalize_headers(
            context.headers
        )

        server_header = headers.get(
            "server"
        )

        wordpress_evidence = self.detect(
            context
        )

        data = {
            "page_url": context.page_url,
            "final_url": context.final_url,
            "html_available": True,
            "source_html_available": source_document is not None,
            "rendered_html_available": rendered_document is not None,
            "preferred_html_source": preferred_source,
            "generator_values": list(
                preferred_document.get(
                    "generator_values",
                    [],
                )
            ),
            "body_classes": list(
                preferred_document.get(
                    "body_classes",
                    [],
                )
            ),
            "assets": assets,
            "rest_api": rest_api,
            "canonical_urls": list(
                preferred_document.get(
                    "canonical_urls",
                    [],
                )
            ),
            "title": preferred_document.get(
                "title"
            ),
            "heading_counts": dict(
                preferred_document.get(
                    "heading_counts",
                    {},
                )
            ),
            "classification": {
                "page_type": page_type,
                "reasons": classification_reasons,
            },
            "server_header_observed": bool(
                server_header
            ),
            "observations": {
                "source": source_document,
                "rendered": rendered_document,
            },
        }

        return PlatformExtractionResult(
            platform=self.name,
            page_type=page_type,
            data=data,
            diagnostics=tuple(diagnostics),
            evidence=wordpress_evidence,
        )


# ============================================================
# CONVENIENCE FUNCTION
# ============================================================

def extract_wordpress(
    context: PlatformExtractionContext,
) -> PlatformExtractionResult:
    """Convenience function for one-off WordPress extraction."""

    return WordPressAdapter().extract(
        context
    )


# ============================================================
# PUBLIC EXPORTS
# ============================================================

__all__ = [
    "MAX_HTML_CHARS",
    "WordPressAdapter",
    "extract_wordpress",
]
