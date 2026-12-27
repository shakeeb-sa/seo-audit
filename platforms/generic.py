
"""
SEO Auditor - Generic HTML Platform Adapter.

Provides platform-independent fallback observations for websites
where no supported CMS or e-commerce platform is identified.

Responsibilities:
- Inspect source and rendered HTML independently.
- Collect basic document metadata.
- Count headings, links, images, forms and structured-data scripts.
- Identify common semantic page structures.
- Classify common page types conservatively.
- Preserve extraction diagnostics.

This adapter enriches the canonical extraction pipeline.
It does not replace specialized SEO extractors or generate findings.

Python standard library only.
"""

from __future__ import annotations

from html.parser import HTMLParser
from typing import Any
from urllib.parse import urljoin, urlsplit

from platforms.base import (
    BasePlatformAdapter,
    PlatformExtractionContext,
    PlatformExtractionResult,
)


# ============================================================
# CONSTANTS
# ============================================================

MAX_HTML_CHARS = 2 * 1024 * 1024

MAX_METADATA_LENGTH = 2_000

MAX_HEADING_LENGTH = 500

MAX_CANONICALS = 100

MAX_LINKS_TO_INSPECT = 100_000

SUPPORTED_PAGE_TYPES = (
    "homepage",
    "article",
    "product",
    "category",
    "search",
    "contact",
    "about",
    "unknown",
)


# ============================================================
# HTML PARSER
# ============================================================

class _GenericHTMLParser(HTMLParser):
    """
    Collect platform-independent HTML observations.

    The parser does not execute scripts, fetch resources or retain
    the complete HTML document.
    """

    def __init__(
        self,
        page_url: str,
    ) -> None:

        super().__init__(
            convert_charrefs=True
        )

        self.page_url = page_url

        self.title_parts: list[str] = []

        self.title = ""

        self.title_active = False

        self.heading_counts = {
            f"h{level}": 0
            for level in range(1, 7)
        }

        self.headings: list[dict[str, str]] = []

        self.heading_active: str | None = None

        self.heading_parts: list[str] = []

        self.meta_description: str | None = None

        self.meta_robots: str | None = None

        self.meta_generator: str | None = None

        self.og_type: str | None = None

        self.language: str | None = None

        self.canonical_urls: list[str] = []

        self.internal_links = 0

        self.external_links = 0

        self.unresolved_links = 0

        self.link_count = 0

        self.image_count = 0

        self.images_without_alt = 0

        self.forms_count = 0

        self.scripts_count = 0

        self.stylesheets_count = 0

        self.structured_data_scripts = 0

        self.microdata_items = 0

        self.rdfa_items = 0

        self.has_main = False

        self.has_article = False

        self.has_navigation = False

        self.has_header = False

        self.has_footer = False

        self.has_product_schema = False

        self.has_article_schema = False

        self.has_breadcrumb_schema = False

        self._inside_title = False

        self._inside_heading = False

    # --------------------------------------------------------
    # START TAG
    # --------------------------------------------------------

    def handle_starttag(
        self,
        tag: str,
        attrs: list[tuple[str, str | None]],
    ) -> None:

        tag = tag.lower()

        attributes = {
            str(key).lower(): (
                value or ""
            )
            for key, value in attrs
            if key
        }

        if tag == "html":

            self.language = (
                attributes.get("lang", "").strip()
                or None
            )

        elif tag == "title":

            self._inside_title = True
            self.title_parts = []

        elif tag == "meta":

            self._process_meta(
                attributes
            )

        elif tag == "link":

            self._process_link(
                attributes
            )

        elif tag == "a":

            self._process_anchor(
                attributes
            )

        elif tag == "img":

            self.image_count += 1

            if not attributes.get(
                "alt",
                "",
            ).strip():

                self.images_without_alt += 1

        elif tag == "form":

            self.forms_count += 1

        elif tag == "script":

            self.scripts_count += 1

            script_type = attributes.get(
                "type",
                "",
            ).split(";")[0].strip().casefold()

            if script_type == "application/ld+json":

                self.structured_data_scripts += 1

        elif tag == "main":

            self.has_main = True

        elif tag == "article":

            self.has_article = True

        elif tag == "nav":

            self.has_navigation = True

        elif tag == "header":

            self.has_header = True

        elif tag == "footer":

            self.has_footer = True

        if tag in self.heading_counts:

            self.heading_counts[tag] += 1

            self.heading_active = tag
            self.heading_parts = []

            self._inside_heading = True

        itemtype = attributes.get(
            "itemtype",
            "",
        ).casefold()

        if itemtype:

            self.microdata_items += 1

            self._inspect_schema_type(
                itemtype
            )

        if attributes.get("typeof", "").strip():

            self.rdfa_items += 1

    # --------------------------------------------------------
    # SELF-CLOSING TAG
    # --------------------------------------------------------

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

    # --------------------------------------------------------
    # END TAG
    # --------------------------------------------------------

    def handle_endtag(
        self,
        tag: str,
    ) -> None:

        tag = tag.lower()

        if tag == "title":

            self.title = self._clean_text(
                " ".join(self.title_parts)
            )

            self._inside_title = False

        if (
            self._inside_heading
            and self.heading_active == tag
        ):

            heading_text = self._clean_text(
                " ".join(self.heading_parts)
            )

            self.headings.append(
                {
                    "level": tag,
                    "text": heading_text[:MAX_HEADING_LENGTH],
                }
            )

            self.heading_active = None
            self.heading_parts = []
            self._inside_heading = False

    # --------------------------------------------------------
    # TEXT DATA
    # --------------------------------------------------------

    def handle_data(
        self,
        data: str,
    ) -> None:

        if self._inside_title:

            self.title_parts.append(
                data
            )

        if self._inside_heading:

            self.heading_parts.append(
                data
            )

    # --------------------------------------------------------
    # META TAGS
    # --------------------------------------------------------

    def _process_meta(
        self,
        attributes: dict[str, str],
    ) -> None:

        name = attributes.get(
            "name",
            "",
        ).strip().casefold()

        property_name = attributes.get(
            "property",
            "",
        ).strip().casefold()

        content = attributes.get(
            "content",
            "",
        ).strip()

        if not content:
            return

        if name == "description":

            self.meta_description = (
                content[:MAX_METADATA_LENGTH]
            )

        elif name == "robots":

            self.meta_robots = (
                content[:MAX_METADATA_LENGTH]
            )

        elif name == "generator":

            self.meta_generator = (
                content[:MAX_METADATA_LENGTH]
            )

        elif property_name == "og:type":

            self.og_type = (
                content[:MAX_METADATA_LENGTH]
            )

    # --------------------------------------------------------
    # LINK TAGS
    # --------------------------------------------------------

    def _process_link(
        self,
        attributes: dict[str, str],
    ) -> None:

        rel = {
            item.casefold()
            for item in attributes.get(
                "rel",
                "",
            ).split()
        }

        href = attributes.get(
            "href",
            "",
        ).strip()

        if "canonical" in rel and href:

            if len(self.canonical_urls) < MAX_CANONICALS:

                self.canonical_urls.append(
                    href[:MAX_METADATA_LENGTH]
                )

        if "stylesheet" in rel:

            self.stylesheets_count += 1

    # --------------------------------------------------------
    # ANCHOR TAGS
    # --------------------------------------------------------

    def _process_anchor(
        self,
        attributes: dict[str, str],
    ) -> None:

        href = attributes.get(
            "href",
            "",
        ).strip()

        if not href:
            return

        self.link_count += 1

        if self.link_count > MAX_LINKS_TO_INSPECT:

            self.unresolved_links += 1
            return

        try:

            absolute_url = urljoin(
                self.page_url,
                href,
            )

            target = urlsplit(
                absolute_url
            )

            origin = urlsplit(
                self.page_url
            )

            if target.scheme.casefold() not in {
                "http",
                "https",
            }:

                self.unresolved_links += 1
                return

            if (
                target.hostname
                and origin.hostname
                and target.hostname.casefold()
                == origin.hostname.casefold()
            ):

                self.internal_links += 1

            else:

                self.external_links += 1

        except (
            TypeError,
            ValueError,
        ):

            self.unresolved_links += 1

    # --------------------------------------------------------
    # STRUCTURED DATA TYPE
    # --------------------------------------------------------

    def _inspect_schema_type(
        self,
        itemtype: str,
    ) -> None:

        if "schema.org/product" in itemtype:

            self.has_product_schema = True

        if any(
            value in itemtype
            for value in (
                "schema.org/article",
                "schema.org/newsarticle",
                "schema.org/blogposting",
            )
        ):

            self.has_article_schema = True

        if "schema.org/breadcrumb" in itemtype:

            self.has_breadcrumb_schema = True

    # --------------------------------------------------------
    # NORMALIZATION
    # --------------------------------------------------------

    @staticmethod
    def _clean_text(
        value: str,
    ) -> str:

        return " ".join(
            value.split()
        )

    # --------------------------------------------------------
    # RESULT
    # --------------------------------------------------------

    def to_dict(self) -> dict[str, Any]:

        return {
            "title": self.title or None,
            "meta_description": self.meta_description,
            "meta_robots": self.meta_robots,
            "meta_generator": self.meta_generator,
            "og_type": self.og_type,
            "language": self.language,
            "canonical_urls": list(
                self.canonical_urls
            ),
            "heading_counts": dict(
                self.heading_counts
            ),
            "headings": list(
                self.headings
            ),
            "link_count": self.link_count,
            "internal_links": self.internal_links,
            "external_links": self.external_links,
            "unresolved_links": self.unresolved_links,
            "image_count": self.image_count,
            "images_without_alt": self.images_without_alt,
            "forms_count": self.forms_count,
            "scripts_count": self.scripts_count,
            "stylesheets_count": self.stylesheets_count,
            "structured_data_scripts": self.structured_data_scripts,
            "microdata_items": self.microdata_items,
            "rdfa_items": self.rdfa_items,
            "has_main": self.has_main,
            "has_article": self.has_article,
            "has_navigation": self.has_navigation,
            "has_header": self.has_header,
            "has_footer": self.has_footer,
            "has_product_schema": self.has_product_schema,
            "has_article_schema": self.has_article_schema,
            "has_breadcrumb_schema": self.has_breadcrumb_schema,
        }


# ============================================================
# HTML INPUT HELPERS
# ============================================================

def _normalize_html(
    html: str | bytes | None,
) -> tuple[str | None, bool]:
    """
    Normalize HTML input.

    Returns:
        (normalized_html, was_truncated)
    """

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


def _parse_document(
    html: str | bytes | None,
    page_url: str,
    source_name: str,
) -> tuple[dict[str, Any] | None, list[str]]:
    """Parse one HTML source and return its observations and diagnostics."""

    diagnostics = []

    try:

        normalized_html, truncated = _normalize_html(
            html
        )

    except (TypeError, ValueError) as exc:

        return (
            None,
            [
                f"{source_name} HTML input error: {exc}"
            ],
        )

    if normalized_html is None:
        return None, diagnostics

    if truncated:

        diagnostics.append(
            f"{source_name} HTML was truncated at "
            f"{MAX_HTML_CHARS} characters."
        )

    parser = _GenericHTMLParser(
        page_url
    )

    try:

        parser.feed(
            normalized_html
        )

        parser.close()

    except Exception as exc:

        diagnostics.append(
            f"{source_name} HTML parsing warning: "
            f"{type(exc).__name__}: {exc}"
        )

    return (
        parser.to_dict(),
        diagnostics,
    )


# ============================================================
# PAGE TYPE CLASSIFICATION
# ============================================================

def _classify_page(
    page_url: str,
    observations: dict[str, Any],
) -> tuple[str, list[str]]:
    """
    Classify common page types using conservative evidence.

    This is descriptive classification, not an SEO judgment.
    """

    reasons = []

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

    og_type = str(
        observations.get("og_type") or ""
    ).casefold()

    if observations.get("has_product_schema"):

        return (
            "product",
            ["Product structured-data type detected."],
        )

    if observations.get("has_article_schema"):

        return (
            "article",
            ["Article structured-data type detected."],
        )

    if og_type in {
        "article",
        "article:article",
    }:

        return (
            "article",
            ["Open Graph article type detected."],
        )

    if (
        observations.get("has_article")
        and (
            observations.get("heading_counts", {}).get("h1", 0)
            or observations.get("title")
        )
    ):

        return (
            "article",
            ["Semantic article element detected."],
        )

    if any(
        segment in {
            "product",
            "products",
            "item",
        }
        for segment in segments
    ):

        return (
            "product",
            ["Product-like URL path detected."],
        )

    if any(
        segment in {
            "category",
            "categories",
            "collection",
            "collections",
            "shop",
        }
        for segment in segments
    ):

        return (
            "category",
            ["Category or collection URL path detected."],
        )

    if any(
        segment in {
            "search",
            "results",
        }
        for segment in segments
    ):

        return (
            "search",
            ["Search-like URL path detected."],
        )

    if any(
        segment in {
            "contact",
            "contact-us",
        }
        for segment in segments
    ):

        return (
            "contact",
            ["Contact URL path detected."],
        )

    if any(
        segment in {
            "about",
            "about-us",
        }
        for segment in segments
    ):

        return (
            "about",
            ["About URL path detected."],
        )

    if path in {
        "",
        "/",
    }:

        return (
            "homepage",
            ["Root URL path detected."],
        )

    reasons.append(
        "No sufficiently reliable page-type signal was identified."
    )

    return (
        "unknown",
        reasons,
    )


# ============================================================
# GENERIC HTML ADAPTER
# ============================================================

class GenericHTMLAdapter(BasePlatformAdapter):
    """
    Platform-independent fallback adapter.

    This adapter should be available even when no CMS is detected.

    It collects generic HTML observations and returns them through
    the shared PlatformExtractionResult contract.

    Usage:

        adapter = GenericHTMLAdapter()

        result = adapter.extract(context)
    """

    name = "generic"

    display_name = "Generic HTML"

    def extract(
        self,
        context: PlatformExtractionContext,
    ) -> PlatformExtractionResult:
        """Extract platform-independent HTML observations."""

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

        source_data, source_diagnostics = _parse_document(
            context.source_html,
            page_url,
            "Source",
        )

        rendered_data, rendered_diagnostics = _parse_document(
            context.rendered_html,
            page_url,
            "Rendered",
        )

        diagnostics.extend(
            source_diagnostics
        )

        diagnostics.extend(
            rendered_diagnostics
        )

        if source_data is None and rendered_data is None:

            diagnostics.append(
                "No usable source or rendered HTML was supplied. "
                "Generic HTML observations are unavailable."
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
                    "preferred_html_source": None,
                    "observations": {
                        "source": None,
                        "rendered": None,
                    },
                },
                diagnostics=tuple(diagnostics),
            )

        if rendered_data is not None:

            preferred_data = rendered_data
            preferred_source = "rendered"

        else:

            preferred_data = source_data
            preferred_source = "source"

        page_type, classification_reasons = _classify_page(
            page_url,
            preferred_data,
        )

        result_data = {
            "page_url": context.page_url,
            "final_url": context.final_url,
            "html_available": True,
            "source_html_available": source_data is not None,
            "rendered_html_available": rendered_data is not None,
            "preferred_html_source": preferred_source,
            "classification": {
                "page_type": page_type,
                "reasons": classification_reasons,
            },
            "observations": {
                "source": source_data,
                "rendered": rendered_data,
            },
        }

        return PlatformExtractionResult(
            platform=self.name,
            page_type=page_type,
            data=result_data,
            diagnostics=tuple(diagnostics),
        )


# ============================================================
# CONVENIENCE FUNCTION
# ============================================================

def extract_generic_html(
    context: PlatformExtractionContext,
) -> PlatformExtractionResult:
    """Convenience function for generic HTML extraction."""

    return GenericHTMLAdapter().extract(
        context
    )


# ============================================================
# PUBLIC EXPORTS
# ============================================================

__all__ = [
    "GenericHTMLAdapter",
    "MAX_HTML_CHARS",
    "SUPPORTED_PAGE_TYPES",
    "extract_generic_html",
]
