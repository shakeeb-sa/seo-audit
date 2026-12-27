
"""
SEO Auditor - WooCommerce Platform Adapter.

Extracts publicly observable WooCommerce product, price, stock,
catalogue and structured-data signals.

Responsibilities:
- Detect WooCommerce-specific public HTML signals.
- Identify product, category, shop and cart pages.
- Extract product names and descriptions where exposed.
- Extract prices and currencies where exposed.
- Identify stock availability where exposed.
- Extract SKUs and product identifiers where exposed.
- Inspect Product and Offer JSON-LD.
- Inspect Product and Offer microdata.
- Identify WooCommerce plugin resources and body classes.
- Preserve source and rendered HTML independently.

Safety:
- No authentication.
- No administrative access.
- No cart submissions or purchases.
- No network requests.
- No invented prices, stock status or product information.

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

MAX_ITEMS = 500

MAX_VALUE_LENGTH = 2_000

MAX_JSON_LD_CHARS = 500_000

MAX_JSON_DEPTH = 20

MAX_JSON_NODES = 5_000

WOOCOMMERCE_PLUGIN_PATTERN = re.compile(
    r"/wp-content/plugins/woocommerce(?:/|$)",
    re.IGNORECASE,
)

WOOCOMMERCE_BLOCKS_PATTERN = re.compile(
    r"\bwc-block-components\b"
    r"|\bwc-block-grid\b"
    r"|\bwp-block-woocommerce\b",
    re.IGNORECASE,
)

WOOCOMMERCE_PRICE_PATTERN = re.compile(
    r"\bwoocommerce-Price-amount\b"
    r"|\bwoocommerce-Price-currencySymbol\b",
    re.IGNORECASE,
)

PRICE_CLASS_PATTERN = re.compile(
    r"\bwoocommerce-Price-amount\b"
    r"|\bprice\b",
    re.IGNORECASE,
)

PRODUCT_BODY_CLASSES = {
    "single-product",
    "product-template-default",
}

CATEGORY_BODY_CLASSES = {
    "tax-product_cat",
    "post-type-archive-product",
}

CART_BODY_CLASSES = {
    "woocommerce-cart",
}

SHOP_BODY_CLASSES = {
    "woocommerce-shop",
}

SUPPORTED_PAGE_TYPES = (
    "product",
    "category",
    "shop",
    "cart",
    "checkout",
    "unknown",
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


# ============================================================
# GENERAL HELPERS
# ============================================================

def _clean_text(
    value: Any,
) -> str | None:
    """Normalize a text value without inventing missing information."""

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
    """Normalize HTML and apply a bounded inspection limit."""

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
    """Return unique values while preserving their original order."""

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
    """Resolve a public URL without requesting it."""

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


def _normalize_stock(
    value: Any,
) -> str | None:
    """Normalize a publicly exposed stock status."""

    if value is None:
        return None

    text = str(value).strip().casefold()

    text = text.rstrip("/")

    # Support Schema.org URLs such as:
    # https://schema.org/InStock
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


def _normalize_currency(
    value: Any,
) -> str | None:
    """Return an exposed currency code without guessing."""

    if value is None:
        return None

    text = str(value).strip().upper()

    if re.fullmatch(
        r"[A-Z]{3}",
        text,
    ):

        return text

    return None


# ============================================================
# JSON-LD HELPERS
# ============================================================

def _schema_types(
    value: Any,
) -> set[str]:
    """Collect Schema.org types from a JSON-LD object."""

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
    """Find bounded Product, Offer and related JSON-LD objects."""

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
                "organization",
                "brand",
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
    """Decode bounded JSON-LD scripts and collect schema objects."""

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
    """Extract a primitive value from common Schema.org structures."""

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
    """Extract publicly exposed Offer or AggregateOffer fields."""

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
    """Convert Product JSON-LD objects into normalized observations."""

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

        offers = _extract_offer(
            obj.get("offers")
        )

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
                "offers": offers,
                "images": [
                    _clean_text(item)
                    for item in images[:MAX_ITEMS]
                    if isinstance(item, str)
                ],
            }
        )

    return products[:MAX_ITEMS]


# ============================================================
# HTML PARSER
# ============================================================

class _WooCommerceHTMLParser(HTMLParser):
    """Collect WooCommerce and product-related HTML observations."""

    def __init__(self) -> None:

        super().__init__(
            convert_charrefs=True
        )

        self.title_parts: list[str] = []

        self.title = ""

        self.title_active = False

        self.body_classes: list[str] = []

        self.html_classes: list[str] = []

        self.product_classes: list[str] = []

        self.resource_urls: list[str] = []

        self.canonical_urls: list[str] = []

        self.generator_values: list[str] = []

        self.jsonld_scripts: list[str] = []

        self.jsonld_active = False

        self.jsonld_parts: list[str] = []

        self.product_names: list[str] = []

        self.product_prices: list[str] = []

        self.product_currencies: list[str] = []

        self.product_skus: list[str] = []

        self.product_descriptions: list[str] = []

        self.stock_values: list[str] = []

        self.product_ids: list[str] = []

        self.product_images: list[str] = []

        self.add_to_cart_buttons = 0

        self.product_forms = 0

        self.has_product_summary = False

        self.has_cart = False

        self.has_checkout = False

        self.has_product_loop = False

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

        if any(
            "product" in item.casefold()
            or "woocommerce" in item.casefold()
            for item in classes
        ):

            self.product_classes.extend(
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

        if tag == "a":

            href = attributes.get(
                "href",
                "",
            ).strip()

            if href:
                self._add_resource(href)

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

                self._add_resource(
                    href
                )

                if "canonical" in rel:

                    self.canonical_urls.append(
                        href[:MAX_VALUE_LENGTH]
                    )

        if tag == "meta":

            name = attributes.get(
                "name",
                "",
            ).casefold()

            property_name = attributes.get(
                "property",
                "",
            ).casefold()

            content = attributes.get(
                "content",
                "",
            ).strip()

            if (
                name == "generator"
                and content
            ):

                self.generator_values.append(
                    content[:MAX_VALUE_LENGTH]
                )

            self._process_meta_product_value(
                name,
                property_name,
                content,
            )

        if tag == "script":

            script_type = attributes.get(
                "type",
                "",
            ).split(";")[0].strip().casefold()

            if script_type == "application/ld+json":

                self.jsonld_active = True
                self.jsonld_parts = []

        if tag in {
            "button",
            "a",
            "input",
        }:

            button_text = " ".join(
                (
                    class_text,
                    attributes.get("name", ""),
                    attributes.get("id", ""),
                    attributes.get("value", ""),
                )
            ).casefold()

            if (
                "add_to_cart_button" in button_text
                or "single_add_to_cart_button" in button_text
                or "add-to-cart" in button_text
            ):

                self.add_to_cart_buttons += 1

        if (
            "product" in attributes.get(
                "itemtype",
                "",
            ).casefold()
        ):

            self.has_product_summary = True

        if (
            "offer" in attributes.get(
                "itemtype",
                "",
            ).casefold()
        ):

            pass

        if tag == "form":

            form_class = class_text

            if (
                "cart" in form_class
                or attributes.get("action", "").find("add-to-cart") >= 0
            ):

                self.product_forms += 1

        if (
            "product" in class_text
            and (
                "product" in tag
                or tag in {"li", "div", "article"}
            )
        ):

            self.has_product_loop = True

        if (
            "product_title" in class_text
            or "product_title" in attributes.get(
                "itemprop",
                "",
            ).casefold()
        ):

            self._set_itemprop(
                "name"
            )

        if attributes.get("itemprop"):

            self._set_itemprop(
                attributes["itemprop"]
            )

            self._process_itemprop_attribute(
                attributes
            )

        if (
            "price" in attributes.get(
                "class",
                "",
            ).casefold()
            or attributes.get(
                "itemprop",
                "",
            ).casefold() == "price"
        ):

            self._process_price_attribute(
                attributes
            )

        if (
            "stock" in class_text
            or "availability" in attributes.get(
                "itemprop",
                "",
            ).casefold()
        ):

            self._process_stock_attribute(
                attributes
            )

        if tag == "img":

            alt = attributes.get(
                "alt",
                "",
            )

            if attributes.get("data-product_image") or (
                "wp-post-image" in class_text
            ):

                self.product_images.append(
                    attributes.get(
                        "src",
                        "",
                    )
                )

            if (
                "product" in class_text
                or "woocommerce" in class_text
            ):

                self.product_images.append(
                    attributes.get(
                        "src",
                        "",
                    )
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
    # INTERNAL ATTRIBUTE HELPERS
    # --------------------------------------------------------

    def _add_resource(
        self,
        value: str,
    ) -> None:

        if len(self.resource_urls) < MAX_ITEMS:

            self.resource_urls.append(
                value[:MAX_VALUE_LENGTH]
            )

    def _set_itemprop(
        self,
        value: str,
    ) -> None:

        self._active_itemprop = (
            value.strip().casefold()
        )

        self._active_itemprop_parts = []

    def _store_itemprop(
        self,
        name: str,
        value: str,
    ) -> None:

        if name in {
            "name",
        }:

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

    def _process_itemprop_attribute(
        self,
        attributes: dict[str, str],
    ) -> None:

        name = attributes.get(
            "itemprop",
            "",
        ).casefold()

        value = (
            attributes.get("content")
            or attributes.get("value")
            or attributes.get("href")
            or attributes.get("src")
            or ""
        ).strip()

        if not value:
            return

        self._store_itemprop(
            name,
            value,
        )

    def _process_price_attribute(
        self,
        attributes: dict[str, str],
    ) -> None:

        value = (
            attributes.get("content")
            or attributes.get("data-price")
            or attributes.get("value")
            or ""
        ).strip()

        if value:

            self.product_prices.append(
                value
            )

    def _process_stock_attribute(
        self,
        attributes: dict[str, str],
    ) -> None:

        value = (
            attributes.get("content")
            or attributes.get("data-stock")
            or attributes.get("class")
            or ""
        ).strip()

        if value:

            self.stock_values.append(
                value
            )

    def _process_meta_product_value(
        self,
        name: str,
        property_name: str,
        content: str,
    ) -> None:

        if not content:
            return

        key = (
            property_name
            or name
        )

        if key in {
            "product:price:amount",
            "og:price:amount",
        }:

            self.product_prices.append(
                content
            )

        elif key in {
            "product:price:currency",
            "og:price:currency",
        }:

            self.product_currencies.append(
                content
            )

        elif key in {
            "product:availability",
            "og:availability",
        }:

            self.stock_values.append(
                content
            )

        elif key in {
            "product:retailer_item_id",
            "product:sku",
        }:

            self.product_skus.append(
                content
            )

    # --------------------------------------------------------
    # RESULT
    # --------------------------------------------------------

    def to_dict(self) -> dict[str, Any]:

        return {
            "title": self.title or None,
            "body_classes": _unique(
                self.body_classes
            ),
            "html_classes": _unique(
                self.html_classes
            ),
            "product_classes": _unique(
                self.product_classes
            ),
            "resource_urls": _unique(
                self.resource_urls
            ),
            "canonical_urls": _unique(
                self.canonical_urls
            ),
            "generator_values": _unique(
                self.generator_values
            ),
            "jsonld_scripts": list(
                self.jsonld_scripts
            ),
            "product_names": _unique(
                self.product_names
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
            "product_descriptions": _unique(
                self.product_descriptions
            ),
            "stock_values": _unique(
                self.stock_values
            ),
            "product_ids": _unique(
                self.product_ids
            ),
            "product_images": _unique(
                self.product_images
            ),
            "add_to_cart_buttons": self.add_to_cart_buttons,
            "product_forms": self.product_forms,
            "has_product_summary": self.has_product_summary,
            "has_cart": self.has_cart,
            "has_checkout": self.has_checkout,
            "has_product_loop": self.has_product_loop,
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

    parser = _WooCommerceHTMLParser()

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
# PRODUCT DATA NORMALIZATION
# ============================================================

def _extract_product_data(
    document: dict[str, Any],
    page_url: str,
) -> dict[str, Any]:
    """Normalize exposed product data from HTML and structured data."""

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
        "stock_status": stock_status,
        "raw_stock_values": _unique(
            stock_values
        ),
        "sku": next(
            (
                _clean_text(item)
                for item in skus
                if _clean_text(item)
            ),
            None,
        ),
        "brand": primary_schema.get(
            "brand"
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
# WOOCOMMERCE SIGNALS
# ============================================================

def _collect_woocommerce_signals(
    document: dict[str, Any],
    base_url: str,
) -> list[dict[str, Any]]:
    """Collect explainable WooCommerce-specific evidence."""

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

        if re.search(
            r"\bwoocommerce\b",
            generator,
            re.IGNORECASE,
        ):

            add(
                "woocommerce_generator",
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

        path = urlsplit(
            resolved
        ).path

        if WOOCOMMERCE_PLUGIN_PATTERN.search(
            path
        ):

            add(
                "woocommerce_plugin_path",
                resolved,
                0.95,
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
            + document.get(
                "product_classes",
                [],
            )
        )
    }

    if (
        "woocommerce" in classes
        or "woocommerce-page" in classes
    ):

        add(
            "woocommerce_body_class",
            "woocommerce",
            0.88,
            "html",
        )

    if any(
        item in classes
        for item in (
            "single-product",
            "woocommerce-product-gallery",
            "woocommerce-product-details__short-description",
        )
    ):

        add(
            "woocommerce_product_markup",
            "WooCommerce product-specific HTML classes",
            0.85,
            "html",
        )

    if WOOCOMMERCE_BLOCKS_PATTERN.search(
        " ".join(classes)
    ):

        add(
            "woocommerce_blocks_markup",
            "WooCommerce block-specific HTML classes",
            0.90,
            "html",
        )

    if WOOCOMMERCE_PRICE_PATTERN.search(
        " ".join(
            document.get(
                "product_classes",
                [],
            )
        )
    ):

        add(
            "woocommerce_price_markup",
            "WooCommerce price HTML class",
            0.90,
            "html",
        )

    if document.get(
        "add_to_cart_buttons",
        0,
    ):

        add(
            "woocommerce_add_to_cart_markup",
            "Add to cart control",
            0.78,
            "html",
        )

    # Product and Offer structured data are platform-independent.
    # They are extracted as product observations but must not,
    # by themselves, identify a website as WooCommerce.

    return evidence


# ============================================================
# PAGE CLASSIFICATION
# ============================================================

def _classify_page(
    page_url: str,
    document: dict[str, Any],
) -> tuple[str, list[str]]:
    """Classify publicly observable WooCommerce page types."""

    reasons = []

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

    segments = {
        item
        for item in path.split("/")
        if item
    }

    if classes.intersection(
        CART_BODY_CLASSES
    ) or "cart" in segments:

        return (
            "cart",
            ["WooCommerce cart page signal detected."],
        )

    if (
        "woocommerce-checkout" in classes
        or "checkout" in segments
    ):

        return (
            "checkout",
            ["WooCommerce checkout page signal detected."],
        )

    if classes.intersection(
        PRODUCT_BODY_CLASSES
    ):

        return (
            "product",
            ["WooCommerce single product body class detected."],
        )

    if (
        document.get("has_product_summary")
        or document.get("products")
    ):

        return (
            "product",
            ["Product structured-data or microdata detected."],
        )

    if classes.intersection(
        CATEGORY_BODY_CLASSES
    ):

        return (
            "category",
            ["WooCommerce category/archive body class detected."],
        )

    if (
        "product-category" in segments
        or "product_cat" in segments
    ):

        return (
            "category",
            ["Product category URL path detected."],
        )

    if (
        "woocommerce-shop" in classes
        or "shop" in segments
    ):

        return (
            "shop",
            ["WooCommerce shop page signal detected."],
        )

    if document.get(
        "has_product_loop"
    ):

        return (
            "shop",
            ["Product listing markup detected."],
        )

    reasons.append(
        "No sufficiently reliable WooCommerce page-type signal was identified."
    )

    return (
        "unknown",
        reasons,
    )


# ============================================================
# ADAPTER
# ============================================================

class WooCommerceAdapter(BasePlatformAdapter):
    """
    WooCommerce-specific platform adapter.

    Usage:

        adapter = WooCommerceAdapter()

        evidence = adapter.detect(context)

        result = adapter.extract(context)
    """

    name = "woocommerce"

    display_name = "WooCommerce"

    # --------------------------------------------------------
    # DETECTION
    # --------------------------------------------------------

    def detect(
        self,
        context: PlatformExtractionContext,
    ) -> tuple[DetectionEvidence, ...]:
        """Return public WooCommerce detection evidence."""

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

            signals = _collect_woocommerce_signals(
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
                        platform="woocommerce",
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
        """Extract WooCommerce-specific product and page observations."""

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
                "WooCommerce extraction is unavailable."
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

        page_type, classification_reasons = _classify_page(
            page_url,
            preferred_document,
        )

        signals = self.detect(
            context
        )

        evidence = tuple(
            signals
        )

        data = {
            "page_url": context.page_url,
            "final_url": context.final_url,
            "html_available": True,
            "source_html_available": source_document is not None,
            "rendered_html_available": rendered_document is not None,
            "preferred_html_source": preferred_source,
            "product": product,
            "classification": {
                "page_type": page_type,
                "reasons": classification_reasons,
            },
            "woocommerce_signals": [
                {
                    "signal": item.signal,
                    "value": item.value,
                    "confidence": item.confidence,
                    "source": item.source,
                    "details": item.details,
                }
                for item in evidence
            ],
            "observations": {
                "source": source_document,
                "rendered": rendered_document,
            },
        }

        if not evidence:

            diagnostics.append(
                "No strong WooCommerce-specific detection signal "
                "was identified in the supplied HTML. The returned "
                "observations should not be treated as confirmation "
                "that the website uses WooCommerce."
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

def extract_woocommerce(
    context: PlatformExtractionContext,
) -> PlatformExtractionResult:
    """Convenience function for one-off WooCommerce extraction."""

    return WooCommerceAdapter().extract(
        context
    )


# ============================================================
# PUBLIC EXPORTS
# ============================================================

__all__ = [
    "MAX_HTML_CHARS",
    "SUPPORTED_PAGE_TYPES",
    "WooCommerceAdapter",
    "extract_woocommerce",
]
