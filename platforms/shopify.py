
"""
SEO Auditor - Shopify Platform Adapter.

Extracts publicly observable Shopify storefront signals.

Responsibilities:
- Detect Shopify storefronts using public HTML evidence.
- Identify Shopify CDN and theme assets.
- Extract public product and variant information.
- Extract exposed prices, currencies, SKUs and availability.
- Inspect Product and Offer structured data.
- Identify collection, shop, product, blog, article and page URLs.
- Preserve source and rendered HTML observations separately.
- Return evidence and diagnostics without inventing information.

Safety:
- No Shopify authentication.
- No administrative API access.
- No checkout or purchase actions.
- No additional network requests.
- No extraction of private credentials or storefront tokens.

Python standard library only.
"""

from __future__ import annotations

import json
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

MAX_JSON_LD_CHARS = 500_000

MAX_ITEMS = 500

MAX_VALUE_LENGTH = 2_000

MAX_JSON_DEPTH = 20

MAX_JSON_NODES = 5_000

SHOPIFY_CDN_HOSTS = {
    "cdn.shopify.com",
    "shopifycdn.net",
}

SHOPIFY_GENERATOR_PATTERN = re.compile(
    r"\bshopify\b",
    re.IGNORECASE,
)

SHOPIFY_THEME_PATTERN = re.compile(
    r"(?:^|/)cdn/shop/t/"
    r"(\d+)",
    re.IGNORECASE,
)

SHOPIFY_ASSET_PATTERN = re.compile(
    r"(?:cdn\.shopify\.com|shopifycdn\.net)",
    re.IGNORECASE,
)

SHOPIFY_BODY_CLASS_PATTERN = re.compile(
    r"\bshopify\b"
    r"|\btemplate-product\b"
    r"|\btemplate-collection\b"
    r"|\btemplate-blog\b"
    r"|\btemplate-article\b",
    re.IGNORECASE,
)

STOCK_VALUES = {
    "instock": "in_stock",
    "in stock": "in_stock",
    "available": "in_stock",
    "outofstock": "out_of_stock",
    "out of stock": "out_of_stock",
    "unavailable": "out_of_stock",
    "onbackorder": "on_backorder",
    "on backorder": "on_backorder",
}

SUPPORTED_PAGE_TYPES = (
    "product",
    "collection",
    "shop",
    "blog",
    "article",
    "page",
    "cart",
    "search",
    "unknown",
)


# ============================================================
# GENERAL HELPERS
# ============================================================

def _clean_text(
    value: Any,
) -> str | None:
    """Normalize a value without fabricating missing information."""

    if value is None:
        return None

    if isinstance(value, bytes):

        value = value.decode(
            "utf-8",
            errors="replace",
        )

    if not isinstance(value, str):
        value = str(value)

    value = " ".join(
        value.split()
    ).strip()

    if not value:
        return None

    return value[:MAX_VALUE_LENGTH]


def _normalize_html(
    html: str | bytes | None,
) -> tuple[str | None, bool]:
    """Normalize HTML and apply an inspection-size limit."""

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


def _unique(
    values: list[Any],
) -> list[Any]:
    """Return unique primitive values in their original order."""

    result = []
    seen = set()

    for value in values:

        if value is None:
            continue

        if isinstance(value, (dict, list)):
            continue

        key = str(value).casefold()

        if key in seen:
            continue

        seen.add(key)
        result.append(value)

    return result


def _resolve_url(
    value: str | None,
    base_url: str,
) -> str | None:
    """Resolve an HTTP(S) URL without making a network request."""

    if not value:
        return None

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


def _normalize_currency(
    value: Any,
) -> str | None:
    """Return a valid exposed three-letter currency code."""

    if value is None:
        return None

    text = str(value).strip().upper()

    if re.fullmatch(
        r"[A-Z]{3}",
        text,
    ):

        return text

    return None


def _normalize_stock(
    value: Any,
) -> str | None:
    """Normalize public stock information."""

    if value is None:
        return None

    text = str(value).strip().casefold()

    text = text.rstrip("/")

    text = text.rsplit("/", 1)[-1]
    text = text.rsplit("#", 1)[-1]

    text = text.replace("-", " ")
    text = text.replace("_", " ")

    compact = re.sub(
        r"\s+",
        "",
        text,
    )

    return (
        STOCK_VALUES.get(compact)
        or STOCK_VALUES.get(text)
    )


# ============================================================
# JSON-LD HELPERS
# ============================================================

def _schema_types(
    value: Any,
) -> set[str]:
    """Collect Schema.org types from a structured-data object."""

    result = set()

    if isinstance(value, dict):

        raw_type = value.get("@type")

        if isinstance(raw_type, str):

            result.add(
                raw_type.casefold()
            )

        elif isinstance(raw_type, list):

            for item in raw_type:

                if isinstance(item, str):

                    result.add(
                        item.casefold()
                    )

        for child in value.values():

            result.update(
                _schema_types(child)
            )

    elif isinstance(value, list):

        for child in value:

            result.update(
                _schema_types(child)
            )

    return result


def _find_schema_objects(
    value: Any,
    *,
    depth: int = 0,
    budget: list[int] | None = None,
) -> list[dict[str, Any]]:
    """Find bounded Product, Offer and related Schema.org objects."""

    if budget is None:
        budget = [MAX_JSON_NODES]

    if depth > MAX_JSON_DEPTH or budget[0] <= 0:
        return []

    budget[0] -= 1

    results = []

    if isinstance(value, dict):

        types = _schema_types(value)

        if any(
            item in {
                "product",
                "offer",
                "aggregateoffer",
                "blog",
                "blogposting",
                "article",
                "organization",
            }
            for item in types
        ):

            results.append(value)

        for child in value.values():

            results.extend(
                _find_schema_objects(
                    child,
                    depth=depth + 1,
                    budget=budget,
                )
            )

    elif isinstance(value, list):

        for child in value:

            results.extend(
                _find_schema_objects(
                    child,
                    depth=depth + 1,
                    budget=budget,
                )
            )

    return results


def _extract_jsonld(
    scripts: list[str],
) -> tuple[list[dict[str, Any]], list[str]]:
    """Decode bounded JSON-LD scripts."""

    objects = []

    diagnostics = []

    for index, script in enumerate(scripts):

        if len(script) > MAX_JSON_LD_CHARS:

            diagnostics.append(
                f"JSON-LD script {index + 1} exceeded the "
                f"{MAX_JSON_LD_CHARS}-character inspection limit."
            )

            continue

        try:

            parsed = json.loads(
                script
            )

        except (
            json.JSONDecodeError,
            TypeError,
            ValueError,
        ) as exc:

            diagnostics.append(
                f"JSON-LD script {index + 1} could not be parsed: "
                f"{type(exc).__name__}."
            )

            continue

        objects.extend(
            _find_schema_objects(
                parsed
            )
        )

    return (
        objects[:MAX_ITEMS],
        diagnostics,
    )


def _schema_value(
    value: Any,
) -> Any:
    """Extract primitive values from common Schema.org structures."""

    if isinstance(value, (str, int, float, bool)):
        return value

    if isinstance(value, dict):

        for key in (
            "value",
            "name",
            "@id",
        ):

            if key in value:

                candidate = _schema_value(
                    value[key]
                )

                if candidate is not None:
                    return candidate

    return None


def _extract_offer(
    value: Any,
) -> dict[str, Any] | None:
    """Extract public Offer information."""

    if isinstance(value, list):

        for item in value:

            result = _extract_offer(
                item
            )

            if result:
                return result

        return None

    if not isinstance(value, dict):
        return None

    price = (
        value.get("price")
        or value.get("lowPrice")
    )

    currency = value.get(
        "priceCurrency"
    )

    availability = value.get(
        "availability"
    )

    if isinstance(availability, dict):

        availability = availability.get(
            "name"
        )

    return {
        "price": _clean_text(
            _schema_value(price)
        ),
        "currency": _normalize_currency(
            _schema_value(currency)
        ),
        "availability": _normalize_stock(
            _schema_value(availability)
        ),
        "raw_availability": _clean_text(
            _schema_value(availability)
        ),
    }


def _extract_product_schema(
    objects: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Normalize Product JSON-LD observations."""

    products = []

    for obj in objects:

        types = _schema_types(
            obj
        )

        if not any(
            item.endswith("product")
            for item in types
        ):
            continue

        brand = obj.get(
            "brand"
        )

        if isinstance(brand, dict):

            brand = brand.get(
                "name"
            )

        images = obj.get(
            "image",
            [],
        )

        if isinstance(images, str):
            images = [images]

        if not isinstance(images, list):
            images = []

        products.append(
            {
                "name": _clean_text(
                    _schema_value(
                        obj.get("name")
                    )
                ),
                "description": _clean_text(
                    _schema_value(
                        obj.get("description")
                    )
                ),
                "sku": _clean_text(
                    _schema_value(
                        obj.get("sku")
                    )
                ),
                "brand": _clean_text(
                    _schema_value(brand)
                ),
                "url": _clean_text(
                    _schema_value(
                        obj.get("url")
                    )
                ),
                "offers": _extract_offer(
                    obj.get("offers")
                ),
                "images": [
                    _clean_text(item)
                    for item in images[:MAX_ITEMS]
                    if isinstance(item, str)
                ],
            }
        )

    return products[:MAX_ITEMS]


# ============================================================
# SHOPIFY HTML PARSER
# ============================================================

class _ShopifyHTMLParser(HTMLParser):
    """Collect Shopify-specific public HTML observations."""

    def __init__(self) -> None:

        super().__init__(
            convert_charrefs=True
        )

        self.title_parts: list[str] = []

        self.title = ""

        self.title_active = False

        self.generator_values: list[str] = []

        self.body_classes: list[str] = []

        self.html_classes: list[str] = []

        self.resource_urls: list[str] = []

        self.canonical_urls: list[str] = []

        self.jsonld_scripts: list[str] = []

        self.jsonld_active = False

        self.jsonld_parts: list[str] = []

        self.product_names: list[str] = []

        self.product_descriptions: list[str] = []

        self.product_prices: list[str] = []

        self.product_currencies: list[str] = []

        self.product_skus: list[str] = []

        self.stock_values: list[str] = []

        self.variant_ids: list[str] = []

        self.product_ids: list[str] = []

        self.product_images: list[str] = []

        self.collection_names: list[str] = []

        self.shop_names: list[str] = []

        self.shopify_globals: list[str] = []

        self.shopify_meta_signals: list[str] = []

        self.product_forms = 0

        self.add_to_cart_controls = 0

        self.has_product_markup = False

        self.has_collection_markup = False

        self.has_blog_markup = False

        self.has_article_markup = False

        self.has_shopify_section = False

        self._active_itemprop: str | None = None

        self._active_itemprop_parts: list[str] = []

    # --------------------------------------------------------
    # START TAG
    # --------------------------------------------------------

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

        classes = attributes.get(
            "class",
            "",
        ).split()

        class_text = " ".join(
            classes
        ).casefold()

        if tag == "title":

            self.title_active = True
            self.title_parts = []

        if tag == "html":

            self.html_classes.extend(
                classes
            )

        if tag == "body":

            self.body_classes.extend(
                classes
            )

        if tag in {
            "script",
            "img",
            "iframe",
            "source",
        }:

            src = attributes.get(
                "src",
                "",
            ).strip()

            if src:
                self._add_resource(src)

        if tag == "link":

            href = attributes.get(
                "href",
                "",
            ).strip()

            rel = {
                item.casefold()
                for item in attributes.get(
                    "rel",
                    "",
                ).split()
            }

            if href:

                self._add_resource(href)

                if "canonical" in rel:

                    self.canonical_urls.append(
                        href[:MAX_VALUE_LENGTH]
                    )

        if tag == "a":

            href = attributes.get(
                "href",
                "",
            ).strip()

            if href:
                self._add_resource(href)

        if tag == "meta":

            self._process_meta(
                attributes
            )

        if tag == "script":

            script_type = attributes.get(
                "type",
                "",
            ).split(";")[0].strip().casefold()

            if script_type == "application/ld+json":

                self.jsonld_active = True
                self.jsonld_parts = []

        if (
            "shopify-section" in class_text
            or attributes.get("id", "").startswith(
                "shopify-section-"
            )
        ):

            self.has_shopify_section = True

        if (
            "product" in class_text
            or "product" in attributes.get(
                "itemtype",
                "",
            ).casefold()
        ):

            self.has_product_markup = True

        if (
            "collection" in class_text
            or "collection" in attributes.get(
                "itemtype",
                "",
            ).casefold()
        ):

            self.has_collection_markup = True

        if (
            "blog" in class_text
            or "blog" in attributes.get(
                "itemtype",
                "",
            ).casefold()
        ):

            self.has_blog_markup = True

        if (
            "article" in class_text
            or "article" in attributes.get(
                "itemtype",
                "",
            ).casefold()
        ):

            self.has_article_markup = True

        if tag == "form":

            form_action = attributes.get(
                "action",
                "",
            ).casefold()

            form_class = class_text

            if (
                "/cart/add" in form_action
                or "product-form" in form_class
            ):

                self.product_forms += 1

        if tag in {
            "button",
            "a",
            "input",
        }:

            control_text = " ".join(
                (
                    class_text,
                    attributes.get("name", ""),
                    attributes.get("id", ""),
                    attributes.get("value", ""),
                )
            ).casefold()

            if (
                "add-to-cart" in control_text
                or "add_to_cart" in control_text
                or "product-form__submit" in control_text
            ):

                self.add_to_cart_controls += 1

        if attributes.get("itemprop"):

            self._set_itemprop(
                attributes["itemprop"]
            )

            self._process_itemprop_attribute(
                attributes
            )

        self._process_product_attributes(
            attributes
        )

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

        tag = tag.casefold()

        if tag == "title":

            self.title = " ".join(
                " ".join(self.title_parts).split()
            )

            self.title_active = False

        if tag == "script" and self.jsonld_active:

            value = "".join(
                self.jsonld_parts
            ).strip()

            if value and len(self.jsonld_scripts) < MAX_ITEMS:

                self.jsonld_scripts.append(
                    value
                )

            self.jsonld_active = False
            self.jsonld_parts = []

        if self._active_itemprop is not None:

            value = " ".join(
                " ".join(
                    self._active_itemprop_parts
                ).split()
            )

            if value:

                self._store_itemprop(
                    self._active_itemprop,
                    value,
                )

            self._active_itemprop = None
            self._active_itemprop_parts = []

    # --------------------------------------------------------
    # TEXT
    # --------------------------------------------------------

    def handle_data(
        self,
        data: str,
    ) -> None:

        if self.title_active:
            self.title_parts.append(data)

        if self.jsonld_active:
            self.jsonld_parts.append(data)

        if self._active_itemprop is not None:
            self._active_itemprop_parts.append(data)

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

        key = property_name or name

        if not content:
            return

        if key == "generator":

            self.generator_values.append(
                content[:MAX_VALUE_LENGTH]
            )

        elif key in {
            "product:price:amount",
            "og:price:amount",
        }:

            self.product_prices.append(content)

        elif key in {
            "product:price:currency",
            "og:price:currency",
        }:

            self.product_currencies.append(content)

        elif key in {
            "product:availability",
            "og:availability",
        }:

            self.stock_values.append(content)

        elif key in {
            "product:retailer_item_id",
            "product:sku",
        }:

            self.product_skus.append(content)

        elif key in {
            "shopify-digital-wallet",
            "shopify-checkout-api-token",
        }:

            # Record only the presence of the meta signal.
            # Never retain or expose its content.
            self.shopify_meta_signals.append(
                key
            )

    # --------------------------------------------------------
    # PRODUCT ATTRIBUTES
    # --------------------------------------------------------

    def _process_product_attributes(
        self,
        attributes: dict[str, str],
    ) -> None:

        for key in (
            "data-product-id",
            "data-product",
            "data-variant-id",
            "data-product-variant-id",
        ):

            value = attributes.get(
                key,
                "",
            ).strip()

            if not value:
                continue

            if "variant" in key:

                self.variant_ids.append(
                    value
                )

            else:

                self.product_ids.append(
                    value
                )

        for key in (
            "data-product-price",
            "data-price",
        ):

            value = attributes.get(
                key,
                "",
            ).strip()

            if value:

                self.product_prices.append(
                    value
                )

        for key in (
            "data-product-sku",
            "data-sku",
        ):

            value = attributes.get(
                key,
                "",
            ).strip()

            if value:

                self.product_skus.append(
                    value
                )

        for key in (
            "data-product-availability",
            "data-availability",
        ):

            value = attributes.get(
                key,
                "",
            ).strip()

            if value:

                self.stock_values.append(
                    value
                )

        if attributes.get("data-product-title"):

            self.product_names.append(
                attributes["data-product-title"]
            )

        if attributes.get("data-collection-title"):

            self.collection_names.append(
                attributes["data-collection-title"]
            )

        if attributes.get("data-shop-name"):

            self.shop_names.append(
                attributes["data-shop-name"]
            )

        if attributes.get("data-product-image"):

            self.product_images.append(
                attributes["data-product-image"]
            )

        if attributes.get("itemprop"):

            self._process_itemprop_attribute(
                attributes
            )

    # --------------------------------------------------------
    # MICRODATA
    # --------------------------------------------------------

    def _set_itemprop(
        self,
        value: str,
    ) -> None:

        self._active_itemprop = (
            value.strip().casefold()
        )

        self._active_itemprop_parts = []

    def _process_itemprop_attribute(
        self,
        attributes: dict[str, str],
    ) -> None:

        name = attributes.get(
            "itemprop",
            "",
        ).strip().casefold()

        value = (
            attributes.get("content")
            or attributes.get("value")
            or attributes.get("href")
            or attributes.get("src")
            or ""
        ).strip()

        if value:

            self._store_itemprop(
                name,
                value,
            )

    def _store_itemprop(
        self,
        name: str,
        value: str,
    ) -> None:

        if name == "name":

            self.product_names.append(value)

        elif name == "description":

            self.product_descriptions.append(value)

        elif name == "sku":

            self.product_skus.append(value)

        elif name == "price":

            self.product_prices.append(value)

        elif name == "pricecurrency":

            self.product_currencies.append(value)

        elif name == "availability":

            self.stock_values.append(value)

        elif name == "image":

            self.product_images.append(value)

    # --------------------------------------------------------
    # RESOURCE COLLECTION
    # --------------------------------------------------------

    def _add_resource(
        self,
        value: str,
    ) -> None:

        if len(self.resource_urls) < MAX_ITEMS:

            self.resource_urls.append(
                value[:MAX_VALUE_LENGTH]
            )

    # --------------------------------------------------------
    # RESULT
    # --------------------------------------------------------

    def to_dict(self) -> dict[str, Any]:

        return {
            "title": self.title or None,
            "generator_values": _unique(
                self.generator_values
            ),
            "body_classes": _unique(
                self.body_classes
            ),
            "html_classes": _unique(
                self.html_classes
            ),
            "resource_urls": _unique(
                self.resource_urls
            ),
            "canonical_urls": _unique(
                self.canonical_urls
            ),
            "jsonld_scripts": list(
                self.jsonld_scripts
            ),
            "product_names": _unique(
                self.product_names
            ),
            "product_descriptions": _unique(
                self.product_descriptions
            ),
            "product_prices": _unique(
                self.product_prices
            ),
            "product_currencies": _unique(
                self.product_currencies
            ),
            "product_skus": _unique(
                self.product_skus
            ),
            "stock_values": _unique(
                self.stock_values
            ),
            "variant_ids": _unique(
                self.variant_ids
            ),
            "product_ids": _unique(
                self.product_ids
            ),
            "product_images": _unique(
                self.product_images
            ),
            "collection_names": _unique(
                self.collection_names
            ),
            "shop_names": _unique(
                self.shop_names
            ),
            "shopify_globals": _unique(
                self.shopify_globals
            ),
            "shopify_meta_signals": _unique(
                self.shopify_meta_signals
            ),
            "product_forms": self.product_forms,
            "add_to_cart_controls": self.add_to_cart_controls,
            "has_product_markup": self.has_product_markup,
            "has_collection_markup": self.has_collection_markup,
            "has_blog_markup": self.has_blog_markup,
            "has_article_markup": self.has_article_markup,
            "has_shopify_section": self.has_shopify_section,
        }


# ============================================================
# HTML PARSING
# ============================================================

def _parse_html(
    html: str | bytes | None,
) -> tuple[dict[str, Any] | None, list[str]]:
    """Parse one HTML document and return its observations."""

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

    parser = _ShopifyHTMLParser()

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

    observations = parser.to_dict()

    schema_objects, schema_diagnostics = _extract_jsonld(
        observations["jsonld_scripts"]
    )

    observations["schema_objects"] = schema_objects

    observations["products"] = _extract_product_schema(
        schema_objects
    )

    diagnostics.extend(
        schema_diagnostics
    )

    return (
        observations,
        diagnostics,
    )


# ============================================================
# SHOPIFY ASSET OBSERVATIONS
# ============================================================

def _extract_asset_observations(
    document: dict[str, Any],
    base_url: str,
) -> dict[str, Any]:
    """Identify publicly exposed Shopify CDN and theme assets."""

    cdn_urls = []

    theme_ids = []

    shopify_asset_count = 0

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

        parts = urlsplit(
            resolved
        )

        hostname = (
            parts.hostname or ""
        ).casefold()

        if (
            hostname in SHOPIFY_CDN_HOSTS
            or hostname.endswith(".shopifycdn.net")
            or hostname.endswith(".shopify.com")
        ):

            shopify_asset_count += 1

            if len(cdn_urls) < MAX_ITEMS:

                cdn_urls.append(
                    resolved
                )

        match = SHOPIFY_THEME_PATTERN.search(
            parts.path
        )

        if match:

            theme_ids.append(
                match.group(1)
            )

    return {
        "shopify_asset_count": shopify_asset_count,
        "cdn_urls": _unique(cdn_urls),
        "theme_ids": _unique(theme_ids),
    }


# ============================================================
# SHOPIFY PRODUCT OBSERVATIONS
# ============================================================

def _extract_product_data(
    document: dict[str, Any],
    page_url: str,
) -> dict[str, Any]:
    """Normalize publicly exposed Shopify product information."""

    schema_products = document.get(
        "products",
        [],
    )

    primary_schema = (
        schema_products[0]
        if schema_products
        else {}
    )

    schema_offer = primary_schema.get(
        "offers"
    ) or {}

    names = list(
        document.get(
            "product_names",
            [],
        )
    )

    if primary_schema.get("name"):
        names.insert(
            0,
            primary_schema["name"],
        )

    descriptions = list(
        document.get(
            "product_descriptions",
            [],
        )
    )

    if primary_schema.get("description"):
        descriptions.insert(
            0,
            primary_schema["description"],
        )

    prices = list(
        document.get(
            "product_prices",
            [],
        )
    )

    if schema_offer.get("price") is not None:
        prices.insert(
            0,
            schema_offer["price"],
        )

    currencies = list(
        document.get(
            "product_currencies",
            [],
        )
    )

    if schema_offer.get("currency"):
        currencies.insert(
            0,
            schema_offer["currency"],
        )

    skus = list(
        document.get(
            "product_skus",
            [],
        )
    )

    if primary_schema.get("sku"):
        skus.insert(
            0,
            primary_schema["sku"],
        )

    stock_values = list(
        document.get(
            "stock_values",
            [],
        )
    )

    if schema_offer.get("availability"):
        stock_values.insert(
            0,
            schema_offer["availability"],
        )

    stock_status = None

    for value in stock_values:

        stock_status = _normalize_stock(
            value
        )

        if stock_status:
            break

    image_values = list(
        document.get(
            "product_images",
            [],
        )
    )

    image_values.extend(
        primary_schema.get(
            "images",
            [],
        )
    )

    images = []

    for value in image_values:

        resolved = _resolve_url(
            value,
            page_url,
        )

        if resolved:
            images.append(resolved)

    return {
        "name": next(
            (
                _clean_text(item)
                for item in names
                if _clean_text(item)
            ),
            None,
        ),
        "description": next(
            (
                _clean_text(item)
                for item in descriptions
                if _clean_text(item)
            ),
            None,
        ),
        "price": next(
            (
                _clean_text(item)
                for item in prices
                if _clean_text(item)
            ),
            None,
        ),
        "currency": next(
            (
                _normalize_currency(item)
                for item in currencies
                if _normalize_currency(item)
            ),
            None,
        ),
        "sku": next(
            (
                _clean_text(item)
                for item in skus
                if _clean_text(item)
            ),
            None,
        ),
        "stock_status": stock_status,
        "raw_stock_values": _unique(
            stock_values
        ),
        "variant_ids": list(
            document.get(
                "variant_ids",
                [],
            )
        ),
        "product_ids": list(
            document.get(
                "product_ids",
                [],
            )
        ),
        "images": _unique(
            images
        ),
        "schema_product_count": len(
            schema_products
        ),
        "schema_offer_available": bool(
            schema_offer
        ),
    }


# ============================================================
# SHOPIFY DETECTION EVIDENCE
# ============================================================

def _collect_shopify_signals(
    document: dict[str, Any],
    base_url: str,
) -> list[dict[str, Any]]:
    """Collect explainable Shopify-specific detection evidence."""

    evidence = []

    seen = set()

    def add(
        signal: str,
        value: str,
        confidence: float,
        source: str,
    ) -> None:

        key = (
            signal,
            value.casefold(),
        )

        if key in seen:
            return

        evidence.append(
            {
                "signal": signal,
                "value": value[:MAX_VALUE_LENGTH],
                "confidence": confidence,
                "source": source,
            }
        )

        seen.add(key)

    for generator in document.get(
        "generator_values",
        [],
    ):

        if SHOPIFY_GENERATOR_PATTERN.search(
            generator
        ):

            add(
                "shopify_generator",
                generator,
                0.99,
                "metadata",
            )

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

        hostname = (
            urlsplit(resolved).hostname or ""
        ).casefold()

        if (
            hostname in SHOPIFY_CDN_HOSTS
            or hostname.endswith(".shopifycdn.net")
        ):

            add(
                "shopify_cdn_resource",
                resolved,
                0.94,
                "html",
            )

    classes = {
        item.casefold()
        for item in (
            document.get(
                "body_classes",
                [],
            )
            + document.get(
                "html_classes",
                [],
            )
        )
    }

    if any(
        item.startswith("shopify-section")
        for item in classes
    ):

        add(
            "shopify_section_markup",
            "Shopify section markup",
            0.88,
            "html",
        )

    if document.get(
        "has_shopify_section"
    ):

        add(
            "shopify_section_id",
            "shopify-section element or ID",
            0.88,
            "html",
        )

    if document.get(
        "shopify_meta_signals"
    ):

        add(
            "shopify_meta_signal",
            ", ".join(
                document["shopify_meta_signals"]
            ),
            0.85,
            "metadata",
        )

    for shop_name in document.get(
        "shop_names",
        [],
    ):

        add(
            "shopify_shop_name_attribute",
            shop_name,
            0.65,
            "html",
        )

    return evidence


# ============================================================
# SHOPIFY PAGE CLASSIFICATION
# ============================================================

def _classify_page(
    page_url: str,
    document: dict[str, Any],
) -> tuple[str, list[str]]:
    """Classify common Shopify storefront page types."""

    classes = {
        item.casefold()
        for item in (
            document.get(
                "body_classes",
                [],
            )
            + document.get(
                "html_classes",
                [],
            )
        )
    }

    try:

        path = urlsplit(
            page_url
        ).path.casefold()

    except (TypeError, ValueError):

        path = ""

    segments = [
        item
        for item in path.split("/")
        if item
    ]

    if (
        "template-product" in classes
        or "product" in segments
        or document.get("products")
    ):

        return (
            "product",
            ["Shopify product template, URL or Product structured data detected."],
        )

    if (
        "template-collection" in classes
        or "collections" in segments
        or document.get("has_collection_markup")
    ):

        return (
            "collection",
            ["Shopify collection template, URL or markup detected."],
        )

    if (
        "template-article" in classes
        or (
            len(segments) >= 3
            and segments[0] == "blogs"
        )
        or document.get("has_article_markup")
    ):

        return (
            "article",
            ["Shopify article template, blog URL or article markup detected."],
        )

    if (
        "template-blog" in classes
        or (
            segments
            and segments[0] == "blogs"
        )
        or document.get("has_blog_markup")
    ):

        return (
            "blog",
            ["Shopify blog template, URL or markup detected."],
        )

    if (
        "template-page" in classes
        or (
            segments
            and segments[0] == "pages"
        )
    ):

        return (
            "page",
            ["Shopify content page template or URL detected."],
        )

    if (
        "cart" in segments
        or "template-cart" in classes
    ):

        return (
            "cart",
            ["Shopify cart URL or template detected."],
        )

    if (
        "search" in segments
        or "template-search" in classes
    ):

        return (
            "search",
            ["Shopify search URL or template detected."],
        )

    if path in {
        "",
        "/",
    }:

        return (
            "shop",
            ["Storefront root URL detected."],
        )

    return (
        "unknown",
        [
            "No sufficiently reliable Shopify page-type signal was identified."
        ],
    )


# ============================================================
# SHOPIFY ADAPTER
# ============================================================

class ShopifyAdapter(BasePlatformAdapter):
    """
    Shopify-specific platform adapter.

    Usage:

        adapter = ShopifyAdapter()

        evidence = adapter.detect(context)

        result = adapter.extract(context)
    """

    name = "shopify"

    display_name = "Shopify"

    # --------------------------------------------------------
    # DETECTION
    # --------------------------------------------------------

    def detect(
        self,
        context: PlatformExtractionContext,
    ) -> tuple[DetectionEvidence, ...]:
        """Return publicly observable Shopify detection evidence."""

        if not isinstance(
            context,
            PlatformExtractionContext,
        ):

            raise TypeError(
                "context must be a PlatformExtractionContext instance."
            )

        evidence = []

        seen = set()

        for variant, html in (
            ("source", context.source_html),
            ("rendered", context.rendered_html),
        ):

            document, _ = _parse_html(
                html
            )

            if document is None:
                continue

            signals = _collect_shopify_signals(
                document,
                context.final_url or context.page_url,
            )

            for item in signals:

                key = (
                    item["signal"],
                    item["value"].casefold(),
                )

                if key in seen:
                    continue

                evidence.append(
                    DetectionEvidence(
                        platform="shopify",
                        signal=item["signal"],
                        value=item["value"],
                        source=item["source"],
                        confidence=item["confidence"],
                        details={
                            "html_variant": variant,
                        },
                    )
                )

                seen.add(key)

        return tuple(
            evidence
        )

    # --------------------------------------------------------
    # EXTRACTION
    # --------------------------------------------------------

    def extract(
        self,
        context: PlatformExtractionContext,
    ) -> PlatformExtractionResult:
        """Extract Shopify-specific storefront observations."""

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

        if (
            source_document is None
            and rendered_document is None
        ):

            diagnostics.append(
                "No usable source or rendered HTML was supplied. "
                "Shopify extraction is unavailable."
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
                    "product": None,
                    "assets": None,
                    "observations": {
                        "source": None,
                        "rendered": None,
                    },
                },
                diagnostics=tuple(
                    diagnostics
                ),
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

        product = _extract_product_data(
            preferred_document,
            page_url,
        )

        assets = _extract_asset_observations(
            preferred_document,
            page_url,
        )

        page_type, classification_reasons = _classify_page(
            page_url,
            preferred_document,
        )

        evidence = self.detect(
            context
        )

        data = {
            "page_url": context.page_url,
            "final_url": context.final_url,
            "html_available": True,
            "source_html_available": source_document is not None,
            "rendered_html_available": rendered_document is not None,
            "preferred_html_source": preferred_source,
            "shopify_signals": [
                {
                    "signal": item.signal,
                    "value": item.value,
                    "confidence": item.confidence,
                    "source": item.source,
                    "details": item.details,
                }
                for item in evidence
            ],
            "product": product,
            "assets": assets,
            "collection": {
                "names": list(
                    preferred_document.get(
                        "collection_names",
                        [],
                    )
                ),
                "markup_detected": bool(
                    preferred_document.get(
                        "has_collection_markup"
                    )
                ),
            },
            "shop": {
                "names": list(
                    preferred_document.get(
                        "shop_names",
                        [],
                    )
                ),
            },
            "canonical_urls": list(
                preferred_document.get(
                    "canonical_urls",
                    [],
                )
            ),
            "title": preferred_document.get(
                "title"
            ),
            "classification": {
                "page_type": page_type,
                "reasons": classification_reasons,
            },
            "observations": {
                "source": source_document,
                "rendered": rendered_document,
            },
        }

        if not evidence:

            diagnostics.append(
                "No strong Shopify-specific detection signal was "
                "identified. Product structured data alone does not "
                "confirm that the website uses Shopify."
            )

        return PlatformExtractionResult(
            platform=self.name,
            page_type=page_type,
            data=data,
            diagnostics=tuple(
                diagnostics
            ),
            evidence=evidence,
        )


# ============================================================
# CONVENIENCE FUNCTION
# ============================================================

def extract_shopify(
    context: PlatformExtractionContext,
) -> PlatformExtractionResult:
    """Convenience function for one-off Shopify extraction."""

    return ShopifyAdapter().extract(
        context
    )


# ============================================================
# PUBLIC EXPORTS
# ============================================================

__all__ = [
    "MAX_HTML_CHARS",
    "SUPPORTED_PAGE_TYPES",
    "ShopifyAdapter",
    "extract_shopify",
]
