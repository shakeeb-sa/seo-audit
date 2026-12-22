# Crawling and Discovery Strategy

## 1. Discovery sources
Use a layered discovery process:
1. User-provided seed URL(s).
2. robots.txt sitemap declarations.
3. Sitemap indexes and nested XML sitemaps.
4. Standard sitemap locations.
5. Internal HTML links discovered during crawling.
6. Shopify JSON endpoints when the site is identified/configured as Shopify.
7. Optional user-provided URL lists.

Record the source that discovered each URL.

## 2. URL normalization
Normalize consistently while retaining the original requested URL:
- Remove fragments for crawl identity unless fragment crawling is explicitly enabled.
- Normalize default ports.
- Resolve relative links against the correct base URL.
- Preserve query strings by default.
- Make query-parameter handling configurable; do not blindly strip parameters because they may identify distinct content.
- Normalize host casing and scheme/host representation.
- Avoid treating subdomains as internal unless the configured scope allows them.

## 3. Crawl scope
Configurable controls should include:
- Allowed domains and subdomains.
- Maximum URLs.
- Maximum crawl depth.
- Include/exclude patterns.
- Query parameter allow/deny rules.
- File extensions and resource types.
- Maximum response size.
- Request timeout and total page timeout.
- Concurrency and per-host rate limits.
- Browser rendering on/off and rendering concurrency.
- Robots policy and user-agent string.

Defaults should be safe and practical, not silently unlimited. The user can raise or remove configurable limits.

## 4. Robots and responsible crawling
- Fetch and parse robots.txt.
- Apply rules for the configured crawler user agent.
- Record disallowed URLs and the applicable rule.
- Do not bypass CAPTCHA, authentication or access controls.
- Respect rate limits and server responses.
- Provide explicit configuration for any robots override only where lawful and appropriate; report its use.

## 5. HTTP fetching
- Use async httpx with connection pooling.
- Set explicit connect/read/write/pool timeouts.
- Follow redirects within a configurable maximum.
- Record every redirect hop.
- Retry transient failures with bounded exponential backoff and jitter.
- Do not endlessly retry permanent 4xx errors.
- Record response headers and body size.
- Detect content type before parsing.
- Handle compressed responses safely.

## 6. Browser rendering
- Use Playwright for pages requiring rendered DOM extraction.
- Reuse browser processes and contexts carefully.
- Capture console errors, page errors and failed requests.
- Record navigation and rendering timing.
- Wait for a configurable readiness condition; avoid assuming network idle is always suitable.
- Keep source HTML and rendered DOM separate.
- Make desktop/mobile viewport profiles configurable.
- Do not claim exhaustive interaction testing unless interaction recipes are explicitly implemented.

## 7. Resource collection
- Observe browser requests and response events.
- Extract static resource references from HTML as well as browser-observed requests.
- Record initiator page and resource type.
- De-duplicate resource records but retain page-resource relationships.
- Apply configurable resource-type and size limits.
- Do not download every binary resource by default if metadata can be obtained from response/request observation. Download bytes only when required and permitted for image/hash analysis.

## 8. Crawl traps and duplicate control
Detect or constrain:
- Calendar and faceted-navigation traps.
- Endless query combinations.
- Session IDs and tracking parameters.
- Repeated pagination.
- Infinite URL paths.
- Redirect loops.
- Duplicate normalized URLs.
- Excessive URL generation from forms or scripts.

## 9. Recovery and interruption
- Save completed page records incrementally to the in-memory/report pipeline where feasible.
- Support graceful shutdown and report partial completion.
- Record pending, completed, failed and skipped URLs.
- A resumable checkpoint mechanism may be added if it can be implemented reliably without introducing a database dependency.

## 10. CLI examples
```bash
python audit.py
python audit.py crawl https://example.com
python audit.py crawl https://example.com --max-urls 5000
python audit.py crawl https://example.com --render javascript
python audit.py report --input output/
```
The final command syntax will be defined in the CLI implementation plan. The default `python audit.py` remains the simplest execution path.
