
"""
SEO Auditor - URL Discovery Engine

Responsibilities:
- Register user-provided seed URLs.
- Discover sitemap URLs from robots.txt.
- Discover standard sitemap locations.
- Parse sitemap XML and nested sitemap indexes.
- Discover URLs from internal HTML links.
- Discover supported Shopify products, collections and pages.
- Support Shopify pagination.
- Accept optional user-provided URL lists.
- Track URL discovery sources.
- Preserve individual discovery errors and diagnostics.
- Send discovered URLs through the central URLManager.

Architecture:
- URL normalization and crawl scope: crawler.url_manager
- robots.txt: crawler.robots
- HTTP page fetching: crawler.fetcher
- Scheduling: crawler.scheduler
- HTML parsing: BeautifulSoup
- XML parsing: ElementTree

Discovery does not fetch ordinary website pages for crawling.
Internal links are extracted from HTML supplied by the crawler.

Python 3.10+
"""

from __future__ import annotations

import asyncio
import gzip
import io
import json
import re
import time

import xml.etree.ElementTree as ET

from collections import Counter
from dataclasses import dataclass, field
from typing import Any, Iterable, Mapping
from urllib.parse import (
    parse_qs,
    urlencode,
    urljoin,
    urlsplit,
    urlunsplit,
)

import httpx

from bs4 import BeautifulSoup

from crawler.url_manager import URLManager


# ============================================================
# CONSTANTS
# ============================================================

DEFAULT_TIMEOUT = 30.0

DEFAULT_MAX_REDIRECTS = 5

DEFAULT_MAX_SITEMAPS = 5_000

DEFAULT_MAX_SITEMAP_URLS = 100_000

DEFAULT_MAX_SITEMAP_BYTES = 50 * 1024 * 1024

DEFAULT_MAX_DISCOVERY_URLS = 100_000

DEFAULT_MAX_SHOPIFY_PAGES = 100

DEFAULT_SHOPIFY_PAGE_SIZE = 250

DEFAULT_SHOPIFY_MODE = "auto"

DEFAULT_USER_AGENT = "SEO-Auditor"

STANDARD_SITEMAP_PATHS = (
    "/sitemap.xml",
    "/sitemap_index.xml",
    "/sitemap-index.xml",
    "/sitemaps.xml",
)

SHOPIFY_ENDPOINTS = {
    "products": {
        "path": "/products.json",
        "key": "products",
        "url_prefix": "/products/",
    },
    "collections": {
        "path": "/collections.json",
        "key": "collections",
        "url_prefix": "/collections/",
    },
    "pages": {
        "path": "/pages.json",
        "key": "pages",
        "url_prefix": "/pages/",
    },
}

NON_DISCOVERABLE_SCHEMES = (
    "javascript:",
    "mailto:",
    "tel:",
    "sms:",
    "data:",
    "blob:",
    "file:",
)

SHOPIFY_INDICATORS = (
    "cdn.shopify.com",
    "shopify.theme",
    "shopify-features",
    "myshopify.com",
    "shopify-section",
)

SITEMAP_ROOT_NAMES = {
    "urlset",
    "sitemapindex",
}

# ============================================================
# EXCEPTIONS
# ============================================================


class DiscoveryError(Exception):
    """Base URL discovery exception."""


class SitemapError(DiscoveryError):
    """Sitemap retrieval or parsing failure."""


class ShopifyDiscoveryError(DiscoveryError):
    """Shopify discovery failure."""


class DiscoveryConfigurationError(DiscoveryError):
    """Invalid discovery configuration."""


# ============================================================
# DATA STRUCTURES
# ============================================================


@dataclass(frozen=True, slots=True)
class DiscoveryResult:
    """Result of one URL discovery attempt."""

    url: str

    source: str

    accepted: bool

    reason: str

    normalized_url: str | None = None

    parent_url: str | None = None

    depth: int = 0

    details: Mapping[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "url": self.url,
            "source": self.source,
            "accepted": self.accepted,
            "reason": self.reason,
            "normalized_url": self.normalized_url,
            "parent_url": self.parent_url,
            "depth": self.depth,
            "details": dict(self.details),
        }


@dataclass(slots=True)
class DiscoveryReport:
    """Aggregated discovery results and diagnostics."""

    started_at: float = field(default_factory=time.time)

    completed_at: float | None = None

    results: list[DiscoveryResult] = field(default_factory=list)

    diagnostics: list[dict[str, Any]] = field(default_factory=list)

    sitemap_urls: list[str] = field(default_factory=list)

    source_counts: Counter[str] = field(default_factory=Counter)

    accepted_count: int = 0

    rejected_count: int = 0

    duplicate_count: int = 0

    discovered_count: int = 0

    @property
    def duration_seconds(self) -> float:
        end = self.completed_at or time.time()

        return round(
            end - self.started_at,
            3,
        )

    @property
    def accepted_urls(self) -> list[str]:
        return [
            result.normalized_url
            for result in self.results
            if result.accepted and result.normalized_url
        ]

    def add_result(
        self,
        result: DiscoveryResult,
    ) -> None:
        """Record an individual discovery decision."""

        self.results.append(result)

        self.discovered_count += 1

        self.source_counts[result.source] += 1

        if result.accepted:
            self.accepted_count += 1

        else:
            self.rejected_count += 1

            if result.reason.startswith("duplicate"):
                self.duplicate_count += 1

    def add_diagnostic(
        self,
        source: str,
        reason: str,
        message: str,
        *,
        url: str | None = None,
        details: Mapping[str, Any] | None = None,
    ) -> None:
        """Record a discovery problem without stopping other sources."""

        self.diagnostics.append({
            "timestamp": time.time(),
            "source": source,
            "reason": reason,
            "message": message,
            "url": url,
            "details": dict(details or {}),
        })

    def finish(self) -> None:
        """Mark discovery completion."""

        self.completed_at = time.time()

    def to_dict(self) -> dict[str, Any]:
        return {
            "started_at": self.started_at,
            "completed_at": self.completed_at,
            "duration_seconds": self.duration_seconds,
            "discovered_count": self.discovered_count,
            "accepted_count": self.accepted_count,
            "rejected_count": self.rejected_count,
            "duplicate_count": self.duplicate_count,
            "source_counts": dict(self.source_counts),
            "sitemap_count": len(self.sitemap_urls),
            "sitemap_urls": list(self.sitemap_urls),
            "diagnostic_count": len(self.diagnostics),
            "diagnostics": list(self.diagnostics),
        }


# ============================================================
# CONFIGURATION HELPERS
# ============================================================


def _setting(
    settings: Any,
    names: str | tuple[str, ...],
    default: Any = None,
) -> Any:
    """Read configuration from a mapping or settings object."""

    if isinstance(names, str):
        names = (names,)

    for name in names:

        if isinstance(settings, Mapping):

            if name in settings:
                return settings[name]

        elif hasattr(settings, name):

            return getattr(settings, name)

    if hasattr(settings, "model_dump"):

        try:
            values = settings.model_dump()

            for name in names:
                if name in values:
                    return values[name]

        except Exception:
            pass

    return default


def _positive_integer(
    value: Any,
    name: str,
    *,
    minimum: int = 1,
) -> int:
    """Validate an integer configuration value."""

    if isinstance(value, bool) or not isinstance(value, int):
        raise DiscoveryConfigurationError(
            f"{name} must be an integer."
        )

    if value < minimum:
        raise DiscoveryConfigurationError(
            f"{name} must be at least {minimum}."
        )

    return value


def _positive_float(
    value: Any,
    name: str,
) -> float:
    """Validate a positive numeric configuration value."""

    if isinstance(value, bool):
        raise DiscoveryConfigurationError(
            f"{name} must be numeric."
        )

    try:
        result = float(value)

    except (TypeError, ValueError) as exc:
        raise DiscoveryConfigurationError(
            f"{name} must be numeric."
        ) from exc

    if result <= 0:
        raise DiscoveryConfigurationError(
            f"{name} must be positive."
        )

    return result


def _as_list(
    value: Any,
    name: str,
) -> list[Any]:
    """Convert supported collection settings into lists."""

    if value is None:
        return []

    if isinstance(value, str):
        return [value]

    if isinstance(value, (list, tuple, set, frozenset)):
        return list(value)

    raise DiscoveryConfigurationError(
        f"{name} must be a string or collection."
    )


# ============================================================
# DISCOVERY ENGINE
# ============================================================


class URLDiscovery:
    """
    Multi-source URL discovery engine.

    Dependencies:
        URLManager:
            Required for normalization, deduplication and scope.

        RobotsManager:
            Optional. Used to obtain sitemap declarations.

        httpx.AsyncClient:
            Optional. Externally managed clients are never closed
            by this class.

    Main usage:

        discovery = URLDiscovery(
            settings,
            url_manager,
            robots_manager=robots_manager,
        )

        report = await discovery.discover(
            seed_urls=["https://example.com/"],
        )

        print(report.to_dict())

    Internal-link usage:

        results = discovery.discover_internal_links(
            html,
            page_url,
            depth=1,
        )
    """

    def __init__(
        self,
        settings: Any,
        url_manager: URLManager,
        *,
        robots_manager: Any = None,
        client: httpx.AsyncClient | None = None,
    ) -> None:

        if url_manager is None:
            raise DiscoveryConfigurationError(
                "URLManager is required."
            )

        self.settings = settings or {}

        self.url_manager = url_manager

        self.robots_manager = robots_manager

        self._client = client

        self._owns_client = False

        self.timeout = _positive_float(
            _setting(
                self.settings,
                (
                    "discovery_timeout",
                    "request_timeout",
                    "timeout",
                ),
                DEFAULT_TIMEOUT,
            ),
            "discovery_timeout",
        )

        self.max_redirects = _positive_integer(
            _setting(
                self.settings,
                "discovery_max_redirects",
                DEFAULT_MAX_REDIRECTS,
            ),
            "discovery_max_redirects",
        )

        self.max_sitemaps = _positive_integer(
            _setting(
                self.settings,
                "max_sitemaps",
                DEFAULT_MAX_SITEMAPS,
            ),
            "max_sitemaps",
        )

        self.max_sitemap_urls = _positive_integer(
            _setting(
                self.settings,
                "max_sitemap_urls",
                DEFAULT_MAX_SITEMAP_URLS,
            ),
            "max_sitemap_urls",
        )

        self.max_sitemap_bytes = _positive_integer(
            _setting(
                self.settings,
                "max_sitemap_bytes",
                DEFAULT_MAX_SITEMAP_BYTES,
            ),
            "max_sitemap_bytes",
        )

        self.max_discovery_urls = _positive_integer(
            _setting(
                self.settings,
                "max_discovery_urls",
                DEFAULT_MAX_DISCOVERY_URLS,
            ),
            "max_discovery_urls",
        )

        self.max_shopify_pages = _positive_integer(
            _setting(
                self.settings,
                "max_shopify_pages",
                DEFAULT_MAX_SHOPIFY_PAGES,
            ),
            "max_shopify_pages",
        )

        self.shopify_page_size = _positive_integer(
            _setting(
                self.settings,
                "shopify_page_size",
                DEFAULT_SHOPIFY_PAGE_SIZE,
            ),
            "shopify_page_size",
        )

        self.user_agent = str(
            _setting(
                self.settings,
                (
                    "user_agent",
                    "crawler_user_agent",
                ),
                DEFAULT_USER_AGENT,
            )
        )

        self.shopify_mode = str(
            _setting(
                self.settings,
                "shopify_mode",
                DEFAULT_SHOPIFY_MODE,
            )
        ).strip().lower()

        if self.shopify_mode not in {
            "auto",
            "enabled",
            "disabled",
        }:
            raise DiscoveryConfigurationError(
                "shopify_mode must be auto, enabled or disabled."
            )

        self.standard_sitemap_paths = _as_list(
            _setting(
                self.settings,
                "standard_sitemap_paths",
                list(STANDARD_SITEMAP_PATHS),
            ),
            "standard_sitemap_paths",
        )

        self.custom_shopify_endpoints = (
            _setting(
                self.settings,
                "shopify_endpoints",
                None,
            )
        )

        self._active_report: DiscoveryReport | None = None

        self._seen_sitemaps: set[str] = set()

        self._seen_discovery_urls: set[str] = set()

        self._sitemap_url_count = 0

        # Conservative discovery request pacing.
        self.discovery_request_delay = _positive_float(
            _setting(
                self.settings,
                (
                    "per_host_delay_seconds",
                    "per_host_delay",
                ),
                3.0,
            ),
            "discovery_request_delay",
        )

        # Per-host discovery request tracking.
        self._discovery_host_locks: dict[
            str,
            asyncio.Lock,
        ] = {}

        self._discovery_host_last_request: dict[
            str,
            float,
        ] = {}

        # Stop further discovery requests to hosts that
        # explicitly return HTTP 429 (rate limited).
        self._discovery_blocked_hosts: set[str] = set()

        self._shopify_enabled_for_run = False


    def _discovery_host_key(
        self,
        url: str,
    ) -> str:
        """Return a normalized origin for discovery pacing."""

        parsed = urlsplit(url)

        return (
            parsed.scheme.lower()
            + "://"
            + parsed.netloc.lower()
        )

    async def _wait_for_discovery_host(
        self,
        url: str,
    ) -> bool:
        """
        Enforce per-host spacing for discovery requests.

        Return False when discovery has been blocked
        for the host after HTTP 429.
        """

        host = self._discovery_host_key(url)

        lock = self._discovery_host_locks.setdefault(
            host,
            asyncio.Lock(),
        )

        async with lock:

            if host in self._discovery_blocked_hosts:
                return False

            previous = (
                self._discovery_host_last_request.get(
                    host
                )
            )

            if previous is not None:

                wait_for = max(
                    0.0,
                    self.discovery_request_delay
                    - (time.monotonic() - previous),
                )

                if wait_for > 0:
                    await asyncio.sleep(wait_for)

            if host in self._discovery_blocked_hosts:
                return False

            self._discovery_host_last_request[host] = (
                time.monotonic()
            )

            return True

    def _record_discovery_response(
        self,
        url: str,
        status_code: int,
        source: str,
    ) -> None:
        """
        Stop additional discovery requests to a host
        after an explicit HTTP 429 rate-limit response.

        HTTP 403 is treated as a resource-level denial because
        it does not prove that every discovery path is blocked.
        """

        if status_code != 429:
            return

        host = self._discovery_host_key(url)

        self._discovery_blocked_hosts.add(host)

        self._diagnostic(
            source,
            "discovery_host_blocked",
            (
                "Discovery stopped for this host after HTTP 429. "
                "No additional discovery requests will be sent "
                "during this run."
            ),
            url=url,
            details={
                "host": host,
                "status_code": status_code,
            },
        )

    # ========================================================
    # HTTP CLIENT LIFECYCLE
    # ========================================================

    async def _get_client(self) -> httpx.AsyncClient:
        """Get an existing client or create a managed client."""

        if self._client is not None:
            return self._client

        self._client = httpx.AsyncClient(
            timeout=httpx.Timeout(self.timeout),
            follow_redirects=True,
            max_redirects=self.max_redirects,
            headers={
                "User-Agent": self.user_agent,
                "Accept": (
                    "text/html,application/xml,"
                    "application/json,*/*"
                ),
            },
        )

        self._owns_client = True

        return self._client

    async def close(self) -> None:
        """Close only the HTTP client owned by this instance."""

        if self._owns_client and self._client is not None:

            await self._client.aclose()

            self._client = None

            self._owns_client = False

    async def __aenter__(self) -> "URLDiscovery":
        return self

    async def __aexit__(
        self,
        exc_type: Any,
        exc_value: Any,
        traceback: Any,
    ) -> None:
        await self.close()

    # ========================================================
    # REPORT HELPERS
    # ========================================================

    def _report(self) -> DiscoveryReport:
        """Return the active report."""

        if self._active_report is None:
            raise DiscoveryError(
                "Discovery has not been initialized."
            )

        return self._active_report

    def _diagnostic(
        self,
        source: str,
        reason: str,
        message: str,
        *,
        url: str | None = None,
        details: Mapping[str, Any] | None = None,
    ) -> None:
        """Add a diagnostic to the active discovery report."""

        self._report().add_diagnostic(
            source,
            reason,
            message,
            url=url,
            details=details,
        )

    # ========================================================
    # REGISTER DISCOVERED URL
    # ========================================================

    def _register_url(
        self,
        url: str,
        *,
        source: str,
        parent_url: str | None = None,
        depth: int = 0,
        details: Mapping[str, Any] | None = None,
    ) -> DiscoveryResult | None:
        """
        Pass a discovered URL through URLManager.

        The URL manager owns crawl scope and deduplication.

        Every distinct discovery source can be recorded without
        creating a second crawl record for the same URL.
        """

        if len(self._seen_discovery_urls) >= self.max_discovery_urls:

            self._diagnostic(
                source,
                "discovery_limit_reached",
                "Configured discovery URL limit reached.",
                url=url,
                details={
                    "maximum": self.max_discovery_urls,
                },
            )

            return None

        original = str(url).strip()

        if not original:
            return None

        try:

            decision = self.url_manager.add_url(
                original,
                parent_url=parent_url,
                depth=depth,
                source=source,
            )

        except Exception as exc:

            self._diagnostic(
                source,
                "url_registration_error",
                str(exc),
                url=original,
            )

            return None

        normalized = decision.normalized_url

        identity = normalized or original

        is_new_discovery = identity not in self._seen_discovery_urls

        if is_new_discovery:
            self._seen_discovery_urls.add(identity)

        accepted = (
            decision.crawlable
            and decision.status == "accepted"
        )

        result = DiscoveryResult(
            url=original,
            source=source,
            accepted=accepted,
            reason=decision.reason,
            normalized_url=normalized,
            parent_url=parent_url,
            depth=depth,
            details=dict(details or {}),
        )

        self._report().add_result(result)

        return result

    # ========================================================
    # SEED DISCOVERY
    # ========================================================

    def discover_seeds(
        self,
        seed_urls: Iterable[str],
    ) -> list[DiscoveryResult]:
        """
        Register user-provided seed URLs.

        Seed URLs begin at depth zero.
        """

        results = []

        for url in seed_urls:

            result = self._register_url(
                url,
                source="seed",
                depth=0,
            )

            if result is not None:
                results.append(result)

        return results

    # ========================================================
    # USER-PROVIDED URL LISTS
    # ========================================================

    def discover_url_list(
        self,
        urls: Iterable[str],
        *,
        source: str = "user_url_list",
    ) -> list[DiscoveryResult]:
        """Register URLs supplied by a user or imported list."""

        results = []

        for url in urls:

            result = self._register_url(
                url,
                source=source,
                depth=0,
            )

            if result is not None:
                results.append(result)

        return results

    # ========================================================
    # ROBOTS.TXT SITEMAP DISCOVERY
    # ========================================================

    async def discover_robots_sitemaps(
        self,
        seed_urls: Iterable[str],
    ) -> list[str]:
        """
        Retrieve sitemap declarations from robots.txt.

        Robots retrieval is delegated to F021.

        Robots failures are recorded without aborting discovery.
        """

        if self.robots_manager is None:
            self._diagnostic(
                "robots",
                "robots_manager_unavailable",
                "RobotsManager was not supplied. "
                "Robots sitemap declarations could not be discovered.",
            )

            return []

        discovered = []

        origins = set()

        for seed in seed_urls:

            try:
                parsed = urlsplit(seed)

                origin = (
                    parsed.scheme.lower()
                    + "://"
                    + parsed.netloc.lower()
                )

                origins.add(origin)

            except ValueError:
                continue

        for origin in sorted(origins):

            try:

                sitemap_urls = (
                    await self.robots_manager.get_sitemaps(origin)
                )

                for sitemap in sitemap_urls:

                    sitemap = sitemap.strip()

                    if sitemap and sitemap not in discovered:
                        discovered.append(sitemap)

            except Exception as exc:

                self._diagnostic(
                    "robots",
                    "robots_sitemap_discovery_failed",
                    str(exc),
                    url=origin,
                )

        return discovered

    # ========================================================
    # STANDARD SITEMAP LOCATIONS
    # ========================================================

    def discover_standard_sitemap_locations(
        self,
        seed_urls: Iterable[str],
    ) -> list[str]:
        """
        Generate standard sitemap candidates for seed origins.

        Candidates are checked individually. A missing standard
        sitemap does not prevent other discovery sources.
        """

        candidates = []

        origins = set()

        for seed in seed_urls:

            try:

                parsed = urlsplit(seed)

                origin = (
                    parsed.scheme.lower()
                    + "://"
                    + parsed.netloc.lower()
                )

                origins.add(origin)

            except ValueError:
                continue

        for origin in sorted(origins):

            for path in self.standard_sitemap_paths:

                candidate = urljoin(
                    origin + "/",
                    str(path).lstrip("/"),
                )

                if candidate not in candidates:
                    candidates.append(candidate)

        return candidates

    # ========================================================
    # SITEMAP XML PARSING
    # ========================================================

    @staticmethod
    def _local_xml_name(
        tag: str,
    ) -> str:
        """Remove an XML namespace from a tag name."""

        if "}" in tag:
            return tag.rsplit("}", 1)[-1].lower()

        return tag.lower()

    @classmethod
    def _extract_loc_values(
        cls,
        root: ET.Element,
    ) -> list[str]:
        """Extract page or sitemap locations from sitemap XML."""

        locations = []

        for entry in root:

            if cls._local_xml_name(entry.tag) not in {
                "url",
                "sitemap",
            }:
                continue

            for element in entry:

                if cls._local_xml_name(element.tag) != "loc":
                    continue

                value = (element.text or "").strip()

                if value:
                    locations.append(value)

                break

        return locations

    @staticmethod
    def _decode_sitemap(
        content: bytes,
        url: str,
        *,
        max_output_bytes: int,
    ) -> bytes:
        """Decode gzip content without exceeding the output size limit."""

        if content.startswith(b"\x1f\x8b") or url.lower().endswith(".gz"):

            try:
                decompressed = bytearray()

                with gzip.GzipFile(
                    fileobj=io.BytesIO(content),
                    mode="rb",
                ) as stream:

                    while True:

                        remaining = (
                            max_output_bytes - len(decompressed)
                        )

                        chunk = stream.read(
                            min(64 * 1024, remaining + 1)
                        )

                        if not chunk:
                            break

                        decompressed.extend(chunk)

                        if len(decompressed) > max_output_bytes:
                            raise SitemapError(
                                "Decompressed sitemap exceeds "
                                "configured size limit."
                            )

                return bytes(decompressed)

            except SitemapError:
                raise

            except (OSError, EOFError) as exc:
                raise SitemapError(
                    f"Unable to decompress sitemap: {exc}"
                ) from exc

        return content

    def parse_sitemap(
        self,
        content: bytes | str,
        *,
        sitemap_url: str,
    ) -> tuple[str, list[str]]:
        """
        Parse one sitemap XML document.

        Returns:
            ("urlset", page_urls)
            ("sitemapindex", nested_sitemap_urls)

        Supports sitemap namespaces and gzip content.

        XML is parsed with the standard library and external
        entity resolution is not enabled.
        """

        if isinstance(content, str):
            raw = content.encode("utf-8")

        elif isinstance(content, bytes):
            raw = content

        else:
            raise SitemapError(
                "Sitemap content must be bytes or text."
            )

        if len(raw) > self.max_sitemap_bytes:
            raise SitemapError(
                "Sitemap exceeds configured uncompressed size limit."
            )

        raw = self._decode_sitemap(
            raw,
            sitemap_url,
            max_output_bytes=self.max_sitemap_bytes,
        )

        if len(raw) > self.max_sitemap_bytes:
            raise SitemapError(
                "Decompressed sitemap exceeds configured size limit."
            )

        try:
            root = ET.fromstring(raw)

        except ET.ParseError as exc:
            raise SitemapError(
                f"Malformed sitemap XML: {exc}"
            ) from exc

        root_type = self._local_xml_name(
            root.tag
        )

        if root_type not in SITEMAP_ROOT_NAMES:
            raise SitemapError(
                f"Unsupported sitemap root element: {root_type!r}"
            )

        locations = self._extract_loc_values(root)

        return root_type, locations

    # ========================================================
    # SITEMAP RETRIEVAL
    # ========================================================

    async def _fetch_sitemap(
        self,
        sitemap_url: str,
    ) -> tuple[bytes, int, str] | None:
        """Fetch one sitemap with bounded response size."""

        client = await self._get_client()

        try:

            allowed = await self._wait_for_discovery_host(
                sitemap_url
            )

            if not allowed:

                self._diagnostic(
                    "sitemap",
                    "sitemap_request_skipped",
                    (
                        "Sitemap request skipped because "
                        "discovery was blocked for this host."
                    ),
                    url=sitemap_url,
                )

                return None

            async with client.stream(
                "GET",
                sitemap_url,
                headers={
                    "Accept": (
                        "application/xml,text/xml,"
                        "application/gzip,*/*"
                    ),
                },
            ) as response:

                status = response.status_code

                final_url = str(response.url)

                self._record_discovery_response(
                    sitemap_url,
                    status,
                    "sitemap",
                )

                if status != 200:

                    self._diagnostic(
                        "sitemap",
                        "sitemap_http_error",
                        f"Sitemap returned HTTP {status}.",
                        url=sitemap_url,
                        details={
                            "status": status,
                            "final_url": final_url,
                        },
                    )

                    return None

                body = bytearray()

                async for chunk in response.aiter_bytes():

                    body.extend(chunk)

                    # Compressed and uncompressed transfer limits
                    # are both checked to avoid oversized responses.
                    if len(body) > self.max_sitemap_bytes:

                        raise SitemapError(
                            "Sitemap response exceeds configured "
                            "download size limit."
                        )

                return bytes(body), status, final_url

        except (
            httpx.HTTPError,
            SitemapError,
            OSError,
        ) as exc:

            self._diagnostic(
                "sitemap",
                "sitemap_fetch_failed",
                str(exc),
                url=sitemap_url,
            )

            return None

    async def discover_sitemaps(
        self,
        sitemap_urls: Iterable[str],
    ) -> list[DiscoveryResult]:
        """
        Recursively process sitemap files and nested indexes.

        Duplicate sitemap URLs are processed only once.

        Sitemap page URLs are passed through URLManager.
        """

        queue = list(sitemap_urls)

        results = []

        while queue:

            if len(self._seen_sitemaps) >= self.max_sitemaps:

                self._diagnostic(
                    "sitemap",
                    "sitemap_limit_reached",
                    "Maximum sitemap document count reached.",
                    details={
                        "maximum": self.max_sitemaps,
                        "remaining": len(queue),
                    },
                )

                break

            current = queue.pop(0)

            try:

                normalized_sitemap = self.url_manager.normalize(
                    current
                )

            except Exception as exc:

                self._diagnostic(
                    "sitemap",
                    "invalid_sitemap_url",
                    str(exc),
                    url=current,
                )

                continue

            if normalized_sitemap in self._seen_sitemaps:
                continue

            self._seen_sitemaps.add(
                normalized_sitemap
            )

            fetched = await self._fetch_sitemap(
                normalized_sitemap
            )

            if fetched is None:
                continue

            content, _, final_url = fetched

            try:

                sitemap_type, locations = self.parse_sitemap(
                    content,
                    sitemap_url=final_url,
                )

            except SitemapError as exc:

                self._diagnostic(
                    "sitemap",
                    "sitemap_parse_failed",
                    str(exc),
                    url=final_url,
                )

                continue

            self._report().sitemap_urls.append(
                final_url
            )

            if sitemap_type == "sitemapindex":

                for location in locations:

                    if len(self._seen_sitemaps) + len(queue) >= self.max_sitemaps:
                        break

                    if location not in self._seen_sitemaps:
                        queue.append(location)

                continue

            # ------------------------------------------------
            # Sitemap URL set.
            # ------------------------------------------------

            for location in locations:

                if self._sitemap_url_count >= self.max_sitemap_urls:

                    self._diagnostic(
                        "sitemap",
                        "sitemap_url_limit_reached",
                        "Maximum sitemap page URL count reached.",
                        url=final_url,
                        details={
                            "maximum": self.max_sitemap_urls,
                        },
                    )

                    break

                self._sitemap_url_count += 1

                result = self._register_url(
                    location,
                    source="sitemap",
                    depth=0,
                    details={
                        "sitemap_url": final_url,
                    },
                )

                if result is not None:
                    results.append(result)

        return results

    # ========================================================
    # INTERNAL LINK DISCOVERY
    # ========================================================

    @staticmethod
    def _is_non_crawlable_reference(
        href: str,
    ) -> bool:
        """Identify link schemes that are not HTTP crawl targets."""

        value = href.strip().lower()

        return (
            not value
            or value.startswith(NON_DISCOVERABLE_SCHEMES)
            or value.startswith("#")
        )

    def discover_internal_links(
        self,
        html: str,
        page_url: str,
        *,
        depth: int,
    ) -> list[str]:
        """
        Discover internal links from supplied HTML.

        Supports:
            - Anchor href attributes.
            - Area href attributes.
            - Relative URLs.
            - Root-relative URLs.
            - Protocol-relative URLs.
            - HTML base href.

        External links are not registered for crawling.

        ``depth`` is the depth assigned to each discovered link.
        Only accepted normalized URL strings are returned so the
        crawl scheduler can enqueue them directly.

        Every link occurrence is examined, while URLManager
        handles crawl identity and duplicate control.
        """

        if not isinstance(html, str):
            raise DiscoveryError(
                "HTML content must be a string."
            )

        if isinstance(depth, bool) or not isinstance(depth, int) or depth < 0:
            raise DiscoveryError(
                "Link discovery depth must be a non-negative integer."
            )

        results: list[str] = []

        try:
            soup = BeautifulSoup(
                html,
                "lxml",
            )

        except Exception:
            soup = BeautifulSoup(
                html,
                "html.parser",
            )

        base_url = page_url

        base_element = soup.find("base", href=True)

        if base_element:

            candidate = base_element.get("href", "").strip()

            if candidate and not self._is_non_crawlable_reference(candidate):

                try:

                    base_url = self.url_manager.resolve(
                        candidate,
                        page_url,
                    )

                except Exception:

                    self._diagnostic(
                        "internal_link",
                        "invalid_base_href",
                        "HTML base href could not be resolved.",
                        url=page_url,
                        details={"base_href": candidate},
                    )

        # Anchor and area links are both valid navigational links.
        for element in soup.find_all(
            ["a", "area"],
            href=True,
        ):

            href = element.get("href")

            if not isinstance(href, str):
                continue

            href = href.strip()

            if self._is_non_crawlable_reference(href):
                continue

            try:

                absolute_url = self.url_manager.resolve(
                    href,
                    base_url,
                )

            except Exception as exc:

                self._diagnostic(
                    "internal_link",
                    "invalid_link_reference",
                    str(exc),
                    url=page_url,
                    details={"href": href},
                )

                continue

            if not self.url_manager.is_internal(absolute_url):
                continue

            result = self._register_url(
                absolute_url,
                source="internal_link",
                parent_url=page_url,
                depth=depth,
                details={
                    "element": element.name,
                    "anchor_text": element.get_text(
                        " ",
                        strip=True,
                    ),
                    "rel": element.get("rel", []),
                    "target": element.get("target"),
                },
            )

            if (
                result is not None
                and result.accepted
                and result.normalized_url
            ):
                results.append(result.normalized_url)

        return results

    # ========================================================
    # SHOPIFY IDENTIFICATION
    # ========================================================

    @staticmethod
    def identify_shopify(
        html: str,
        *,
        headers: Mapping[str, Any] | None = None,
    ) -> bool:
        """
        Identify likely Shopify storefronts.

        Detection uses multiple indicators rather than one
        generic keyword.
        """

        content = html.casefold()

        indicators = sum(
            indicator in content
            for indicator in SHOPIFY_INDICATORS
        )

        if indicators >= 1:
            return True

        if headers:

            header_text = " ".join(
                f"{key}:{value}"
                for key, value in headers.items()
            ).casefold()

            if "shopify" in header_text:
                return True

        return False

    # ========================================================
    # SHOPIFY ENDPOINT CONFIGURATION
    # ========================================================

    def _shopify_endpoint_definitions(
        self,
    ) -> dict[str, dict[str, str]]:
        """
        Return configured Shopify endpoint definitions.

        Custom format:

        {
            "products": {
                "path": "/products.json",
                "key": "products",
                "url_prefix": "/products/"
            }
        }
        """

        custom = self.custom_shopify_endpoints

        if custom is None:
            return dict(SHOPIFY_ENDPOINTS)

        if not isinstance(custom, Mapping):
            raise DiscoveryConfigurationError(
                "shopify_endpoints must be a mapping."
            )

        endpoints = {}

        for name, definition in custom.items():

            if not isinstance(definition, Mapping):
                raise DiscoveryConfigurationError(
                    f"Shopify endpoint {name!r} must be a mapping."
                )

            required = (
                "path",
                "key",
                "url_prefix",
            )

            if any(field not in definition for field in required):
                raise DiscoveryConfigurationError(
                    f"Shopify endpoint {name!r} is missing required "
                    "path, key or url_prefix."
                )

            endpoints[str(name)] = {
                field: str(definition[field])
                for field in required
            }

        return endpoints

    # ========================================================
    # SHOPIFY RESPONSE PARSING
    # ========================================================

    @staticmethod
    def _shopify_item_url(
        item: Mapping[str, Any],
        *,
        base_url: str,
        endpoint: Mapping[str, str],
    ) -> str | None:
        """Convert a Shopify item into its public storefront URL."""

        # Prefer a public URL when a supported endpoint supplies one.
        public_url = (
            item.get("online_store_url")
            or item.get("url")
        )

        if isinstance(public_url, str) and public_url.strip():

            return urljoin(
                base_url,
                public_url.strip(),
            )

        handle = item.get("handle")

        if not isinstance(handle, str) or not handle.strip():
            return None

        prefix = endpoint["url_prefix"]

        return urljoin(
            base_url,
            prefix.rstrip("/") + "/" + handle.strip().lstrip("/"),
        )

    # ========================================================
    # SHOPIFY DISCOVERY
    # ========================================================

    async def discover_shopify(
        self,
        base_url: str,
    ) -> list[DiscoveryResult]:
        """
        Discover public Shopify product, collection and page URLs.

        Supports:
            - products.json
            - collections.json
            - pages.json
            - Configured custom public JSON endpoints
            - Page-based pagination
            - HTTP Link-header next-page pagination

        Does not attempt private Admin API access.

        Shopify endpoints are only queried when Shopify is
        explicitly enabled or detected.
        """

        if not self._shopify_enabled_for_run:
            return []

        results = []

        try:
            parsed = urlsplit(base_url)

            origin = (
                parsed.scheme
                + "://"
                + parsed.netloc
            )

        except ValueError as exc:

            self._diagnostic(
                "shopify",
                "invalid_shopify_origin",
                str(exc),
                url=base_url,
            )

            return results

        try:

            endpoints = self._shopify_endpoint_definitions()

        except DiscoveryConfigurationError as exc:

            self._diagnostic(
                "shopify",
                "invalid_shopify_configuration",
                str(exc),
                url=base_url,
            )

            return results

        client = await self._get_client()

        for resource_name, endpoint in endpoints.items():

            next_url = urljoin(
                origin,
                endpoint["path"],
            )

            page_number = 1

            seen_endpoint_urls = set()

            while page_number <= self.max_shopify_pages:

                if next_url in seen_endpoint_urls:
                    self._diagnostic(
                        "shopify",
                        "shopify_pagination_loop",
                        "Repeated Shopify pagination URL detected.",
                        url=next_url,
                    )
                    break

                seen_endpoint_urls.add(next_url)

                # Page-based pagination is used for the initial
                # request and when the response does not provide
                # a cursor-based next link.
                request_url = next_url

                if page_number == 1:
                    separator = "&" if "?" in request_url else "?"

                    request_url += (
                        f"{separator}"
                        + urlencode({
                            "limit": self.shopify_page_size,
                            "page": page_number,
                        })
                    )

                try:

                    allowed = await self._wait_for_discovery_host(
                        request_url
                    )

                    if not allowed:

                        self._diagnostic(
                            "shopify",
                            "shopify_request_skipped",
                            (
                                "Shopify discovery request skipped "
                                "because the host was blocked."
                            ),
                            url=request_url,
                        )

                        break

                    response = await client.get(
                        request_url,
                    )

                    self._record_discovery_response(
                        request_url,
                        response.status_code,
                        "shopify",
                    )

                except httpx.HTTPError as exc:

                    self._diagnostic(
                        "shopify",
                        "shopify_request_failed",
                        str(exc),
                        url=request_url,
                        details={
                            "resource": resource_name,
                            "page": page_number,
                        },
                    )

                    break

                if response.status_code != 200:

                    self._diagnostic(
                        "shopify",
                        "shopify_http_error",
                        f"Shopify endpoint returned "
                        f"HTTP {response.status_code}.",
                        url=request_url,
                        details={
                            "resource": resource_name,
                            "page": page_number,
                        },
                    )

                    break

                try:

                    payload = response.json()

                except (ValueError, json.JSONDecodeError) as exc:

                    self._diagnostic(
                        "shopify",
                        "shopify_invalid_json",
                        str(exc),
                        url=request_url,
                    )

                    break

                if not isinstance(payload, Mapping):

                    self._diagnostic(
                        "shopify",
                        "shopify_invalid_response",
                        "Shopify response is not a JSON object.",
                        url=request_url,
                    )

                    break

                items = payload.get(
                    endpoint["key"],
                    [],
                )

                if not isinstance(items, list):

                    self._diagnostic(
                        "shopify",
                        "shopify_invalid_resource_list",
                        f"Expected a list under {endpoint['key']!r}.",
                        url=request_url,
                    )

                    break

                self._report().source_counts[
                    f"shopify_{resource_name}_items"
                ] += len(items)

                for item in items:

                    if not isinstance(item, Mapping):
                        continue

                    item_url = self._shopify_item_url(
                        item,
                        base_url=origin,
                        endpoint=endpoint,
                    )

                    if not item_url:
                        continue

                    result = self._register_url(
                        item_url,
                        source=f"shopify_{resource_name}",
                        depth=0,
                        details={
                            "shopify_resource": resource_name,
                            "shopify_id": item.get("id"),
                            "handle": item.get("handle"),
                            "endpoint": request_url,
                        },
                    )

                    if result is not None:
                        results.append(result)

                # ------------------------------------------------
                # Cursor pagination, when supplied by the server.
                # ------------------------------------------------

                next_link = response.links.get("next", {}).get("url")

                if next_link:

                    next_url = urljoin(
                        request_url,
                        next_link,
                    )

                    page_number += 1

                    continue

                # ------------------------------------------------
                # Legacy page pagination.
                # ------------------------------------------------

                if len(items) < self.shopify_page_size:
                    break

                page_number += 1

                from urllib.parse import urlsplit, urlunsplit

                parts = urlsplit(
                    urljoin(origin, endpoint["path"])
                )

                query = parse_qs(
                    parts.query,
                    keep_blank_values=True,
                )

                query.update({
                    "limit": [str(self.shopify_page_size)],
                    "page": [str(page_number)],
                })

                next_url = urlunsplit((
                    parts.scheme,
                    parts.netloc,
                    parts.path,
                    urlencode(query, doseq=True),
                    "",
                ))

            if page_number > self.max_shopify_pages:

                self._diagnostic(
                    "shopify",
                    "shopify_page_limit_reached",
                    "Configured Shopify pagination limit reached.",
                    url=origin,
                    details={
                        "resource": resource_name,
                        "maximum_pages": self.max_shopify_pages,
                    },
                )

        return results

    # ========================================================
    # MAIN DISCOVERY WORKFLOW
    # ========================================================

    async def discover(
        self,
        *,
        seed_urls: Iterable[str] | None = None,
        user_urls: Iterable[str] | None = None,
        homepage_html: str | None = None,
        homepage_headers: Mapping[str, Any] | None = None,
        discover_shopify: bool = True,
    ) -> DiscoveryReport:
        """
        Execute initial multi-source URL discovery.

        Sequence:
            1. Register seeds.
            2. Discover robots.txt sitemap declarations.
            3. Add standard sitemap candidates.
            4. Recursively process sitemap indexes.
            5. Discover supported Shopify endpoints.
            6. Register optional user-provided URL lists.

        Internal links are discovered separately as pages are
        fetched and HTML becomes available.

        The URLManager remains responsible for scope and limits.
        """

        self._active_report = DiscoveryReport()

        self._seen_sitemaps.clear()

        self._seen_discovery_urls.clear()

        self._sitemap_url_count = 0

        self._discovery_host_last_request.clear()

        self._discovery_blocked_hosts.clear()

        self._discovery_host_locks.clear()

        self._shopify_enabled_for_run = False

        if seed_urls is None:
            seed_urls = self.url_manager.get_seed_urls()

        seed_urls = list(seed_urls)

        if not seed_urls:

            self._diagnostic(
                "seed",
                "missing_seed_urls",
                "No seed URLs were provided.",
            )

            self._report().finish()

            return self._report()

        # ----------------------------------------------------
        # 1. User-provided seed URLs.
        # ----------------------------------------------------

        self.discover_seeds(seed_urls)

        # ----------------------------------------------------
        # 2. Robots.txt sitemap declarations.
        # ----------------------------------------------------

        robots_sitemaps = await self.discover_robots_sitemaps(
            seed_urls
        )

        # ----------------------------------------------------
        # 3. Standard sitemap candidates.
        # ----------------------------------------------------

        if robots_sitemaps:

            # robots.txt already supplied sitemap locations.
            # Avoid unnecessary requests to alternative paths.
            sitemap_candidates = list(
                dict.fromkeys(robots_sitemaps)
            )

        else:

            sitemap_candidates = (
                self.discover_standard_sitemap_locations(
                    seed_urls
                )
            )

        # ----------------------------------------------------
        # 4. Sitemap indexes and nested sitemap documents.
        # ----------------------------------------------------

        self._report().sitemap_urls = []

        await self.discover_sitemaps(
            sitemap_candidates
        )

        # ----------------------------------------------------
        # 5. Shopify discovery.
        # ----------------------------------------------------

        if discover_shopify and self.shopify_mode != "disabled":

            if self.shopify_mode == "enabled":
                self._shopify_enabled_for_run = True

            elif self.shopify_mode == "auto":

                if homepage_html is not None:

                    self._shopify_enabled_for_run = (
                        self.identify_shopify(
                            homepage_html,
                            headers=homepage_headers,
                        )
                    )

                else:

                    self._diagnostic(
                        "shopify",
                        "shopify_detection_unavailable",
                        "Automatic Shopify detection requires "
                        "homepage HTML or explicit shopify_mode='enabled'.",
                    )

            if self._shopify_enabled_for_run:

                for seed in seed_urls:

                    await self.discover_shopify(
                        seed
                    )

        # ----------------------------------------------------
        # 6. Optional user URL list.
        # ----------------------------------------------------

        if user_urls is not None:

            self.discover_url_list(
                user_urls
            )

        self._report().finish()

        return self._report()

    # ========================================================
    # REPORT ACCESS
    # ========================================================

    def get_report(self) -> DiscoveryReport | None:
        """Return the most recent discovery report."""

        return self._active_report


# ============================================================
# CONVENIENCE FACTORY
# ============================================================


def create_discovery(
    settings: Any,
    url_manager: URLManager,
    *,
    robots_manager: Any = None,
    client: httpx.AsyncClient | None = None,
) -> URLDiscovery:
    """Create a configured URLDiscovery instance."""

    return URLDiscovery(
        settings,
        url_manager,
        robots_manager=robots_manager,
        client=client,
    )


# ============================================================
# PUBLIC EXPORTS
# ============================================================


__all__ = [
    "DiscoveryResult",
    "DiscoveryReport",
    "URLDiscovery",
    "DiscoveryError",
    "SitemapError",
    "ShopifyDiscoveryError",
    "DiscoveryConfigurationError",
    "create_discovery",
]
