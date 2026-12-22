# Project Objectives and Scope

## 1. Product vision
Create a capable local SEO crawler and auditing command-line tool. Its purpose is to collect rich, reliable page and resource data, analyze SEO properties and produce practical reports without requiring a separate GUI crawler for routine work.

## 2. Primary goals
- Crawl discoverable URLs within an explicitly configured scope.
- Support HTTP fetching and browser-rendered extraction.
- Capture both source-response information and rendered DOM information where available.
- Extract page metadata and content comprehensively.
- Inventory links and page-associated resources.
- Evaluate indexability, canonicals, metadata, headings, content, structured data and other page properties.
- Explain why a page or field could not be collected.
- Produce useful Excel workbooks and a local HTML dashboard.
- Make advanced behavior configurable from the CLI and settings.

## 3. Initial scope: Pages
The first milestone is not a general-purpose audit suite covering every SEO discipline. It is the complete Pages system and the supporting crawler, extraction, analysis and reporting capabilities required to make that system useful.

A page is the primary crawl entity. Related entities include links, images, other resources, structured-data objects, forms and extraction findings. These should be represented as separate datasets connected to their source page.

## 4. Existing functionality to review and preserve
The reference `audit.py` already includes:
- Seed URL and domain configuration.
- Shopify products, collections and pages JSON endpoint discovery.
- robots.txt sitemap discovery and sitemap traversal.
- Bounded HTML-link discovery.
- Chromium-based page fetching.
- HTTP status, final URL and redirect-chain information.
- TTFB measurement.
- Selected response security headers and X-Robots-Tag.
- Cookie counts and selected cookie flags.
- Title, meta description and canonical extraction.
- Meta robots and hreflang extraction.
- H1–H6 counts and H1 text.
- Word/token count.
- Image counts, missing/empty alt counts and lazy-image count.
- Internal and external link counts.
- Open Graph and Twitter metadata counts.
- Basic JSON-LD count, type extraction and parse-error count.
- Shopify theme marker, HTML language and main landmark presence.
- Sampled Playwright request statistics and axe checks.
- TLS scan.
- NetworkX PageRank and in-degree.
- MinHash near-duplicate clustering.
- Multi-sheet Excel export.

These features should be retained, improved or explicitly retired with a reason. Do not assume every current implementation is correct; review the behavior and fix inaccuracies during implementation.

## 5. Non-goals for the first release
Unless separately approved, do not expand the initial milestone into:
- Backlink index or link intelligence.
- Keyword rank tracking.
- Search-volume research.
- Search Console or Analytics integrations.
- Log-file analytics.
- Automated content rewriting.
- Cloud-hosted scheduled crawling.
- Full equivalence with every commercial crawler feature.

## 6. Success criteria
- One-command execution through `python audit.py`.
- Configurable crawl scope and safeguards.
- Clear separation between extraction and analysis.
- Complete, traceable page and resource datasets within the crawl scope.
- Readable Excel workbooks.
- A useful local HTML dashboard.
- Clear reporting of blocked, failed, skipped and partial work.
- Repeatable real-world crawl runs with comparable outputs.
- Benchmark results based on measured coverage and accuracy, not marketing claims.

## 7. Practical meaning of “maximum collection”
The tool should attempt to collect all relevant information exposed by accessible pages and resources. “Maximum” does not mean infinite crawling or bypassing protections. It means:
- no arbitrary sampling by default;
- configurable URL, depth, size, time and concurrency limits;
- duplicate and crawl-trap controls;
- transparent handling of robots rules, rate limits, authentication and access denials;
- clear reporting when a technical or format limit prevents complete retention.
