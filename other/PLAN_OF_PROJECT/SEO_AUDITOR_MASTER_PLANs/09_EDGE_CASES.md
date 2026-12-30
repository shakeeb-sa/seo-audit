# Edge Cases, Failure Modes and Safeguards

## 1. URL discovery and crawl traps
- Infinite calendars, faceted navigation and parameter combinations.
- Tracking/session parameters.
- Repeated slashes, encoded paths and non-ASCII URLs.
- Redirect chains and loops.
- Duplicate URLs differing by case, slash, query or host.
- Pagination loops and malformed sitemap indexes.
**Handling:** normalization, scope rules, parameter controls, maximum depth/URL limits and explicit diagnostics.

## 2. Server and network behavior
- DNS failures, TLS failures, connection resets and timeouts.
- 429 rate limiting and Retry-After.
- 5xx temporary errors.
- 403/401 access denial.
- WAF, CAPTCHA and bot protection.
- Slow or stalled responses.
**Handling:** bounded retries, adaptive throttling, timeouts, clear block classifications and no access-control bypass.

## 3. HTML and content
- Invalid or malformed HTML.
- Empty body and non-HTML responses.
- Very large documents.
- Missing charset or unusual encodings.
- Duplicate or conflicting metadata.
- Hidden text and text generated after load.
- Extremely long text fields.
**Handling:** tolerant parsers, byte/size limits, encoding fallback, raw-value preservation and explicit partial/truncated status.

## 4. JavaScript and browser
- Delayed rendering and hydration.
- Navigation timeout after useful content has loaded.
- Browser crash or process exhaustion.
- Console exceptions and failed script requests.
- Content loaded only after interaction.
- Different mobile and desktop DOMs.
**Handling:** configurable readiness strategy, browser concurrency limits, source/rendered distinction and transparent interaction limitations.

## 5. Links and resources
- `javascript:`, `mailto:`, `tel:`, data and fragment URLs.
- External destinations outside crawl scope.
- Redirecting and broken links.
- Resource requests initiated by scripts.
- Duplicate resources requested by many pages.
- Cross-origin restrictions and opaque responses.
- Large binaries and unsupported media.
**Handling:** classify schemes, retain source relationships, deduplicate resources, record unknown status when it cannot be checked.

## 6. SEO-specific conflicts
- Noindex with canonical.
- Canonical to redirect, error, blocked or non-indexable destination.
- Conflicting HTML and HTTP robots directives.
- Hreflang return-link failures.
- Structured data that parses but is semantically incomplete.
- Sitemap URLs that redirect or are non-canonical.
**Handling:** retain all signals and explain conflicts; do not reduce complex cases to a misleading single boolean.

## 7. Data and reporting limits
- Excel worksheet row limit.
- Excel cell text limit.
- Large workbook memory usage.
- Invalid characters in cell values.
- Duplicate sheet names.
- Formula injection from untrusted crawled strings.
- HTML dashboard size and browser memory.
**Handling:** partition outputs, sanitize cells, escape HTML, avoid formula interpretation, stream writes where possible and issue export warnings.

## 8. Operational resilience
- User interrupts crawl.
- Disk full or permission denied.
- Missing optional dependency.
- Playwright browser not installed.
- Partial output after exception.
**Handling:** graceful shutdown, clear preflight checks, incremental output where feasible, and explicit completion status.

## 9. Ethical and operational boundaries
- Respect robots.txt by default.
- Do not bypass authentication, CAPTCHA or access controls.
- Do not overload target servers.
- Make domain scope and subdomain behavior explicit.
- Provide clear user-agent identification and configurable request rate.
