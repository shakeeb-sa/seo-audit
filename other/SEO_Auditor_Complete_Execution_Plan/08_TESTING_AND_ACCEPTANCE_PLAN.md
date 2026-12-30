# 8. Testing and acceptance plan

## 8.1 Test folders to add

- `tests/unit/`: URL normalisation, settings, field states, extraction rules, classifiers, similarity, repository methods and report formatting.
- `tests/integration/`: crawl pipeline from discovery through persistence and exports using controlled local fixtures.
- `tests/api/`: FastAPI endpoint contracts, pagination, filters, SSE and export downloads.
- `tests/regression/`: frozen fixtures derived from the supplied sample dataset and known page fixtures.
- `frontend/tests/`: React components, stores, query hooks, route navigation and table behaviour.

No test directory was found in the uploaded ZIP; create it before changing existing behaviour.

## 8.2 Essential regression fixtures

Create deterministic HTML fixtures for:

- Valid title/description/canonical/H1.
- Missing versus empty title/description.
- Duplicate title and description across URLs.
- Multiple H1 and heading hierarchy anomalies.
- Missing/empty/decorative image alt states.
- Internal/external links, empty anchors, redirects and broken destinations.
- `noindex`, X-Robots-Tag and robots.txt blocked states.
- Raw HTML vs JavaScript-rendered metadata/content/links.
- Sitemap index, nested sitemap and robots sitemap declarations.
- JSON-LD, Microdata and RDFa examples.
- Hreflang reciprocal and invalid-code cases.
- WordPress/WooCommerce/Shopify-like public markup and generic unknown CMS markup.
- 429/rate-limit, timeout, TLS failure, malformed HTML and oversized response.
- URL traps, pagination and infinite-scroll fixture pages.

## 8.3 Critical acceptance tests

1. Crawl the same controlled site twice with deterministic configuration; canonical record schema and counts must be stable (timestamps excluded).
2. Missing metadata is only confirmed when fetch and extraction states prove it is genuinely missing.
3. Fetch/parse failures appear as diagnostics and are not converted into missing metadata issues.
4. The sample case with 1,289 analysis records and zero visible issues is diagnosed by tests; legitimate rule outputs become typed issues only when evidence and rule conditions pass.
5. Dashboard, Excel, Word, PDF and ZIP summaries reconcile exactly for page/link/image/resource/finding/diagnostic counts and affected URL lists.
6. Every dashboard category links to filtered affected records and the full page profile.
7. Page profile includes rich-text content, anchors/destinations, image gallery/alt, metadata, headings, canonicals, indexability, schema, resources and available raw/rendered HTML evidence.
8. Server-side pagination returns stable pages and does not load all records into React.
9. SSE streams crawl state; REST controls start/cancel and any implemented pause/resume operation.
10. A completed audit can be closed and reopened without recrawling.
11. Local server binds to loopback by default and no public hosting is required.
12. Existing CLI crawl/report commands continue working during migration until replacement commands are fully validated.
13. Optional GSC/GA4 absence does not prevent a normal audit.
14. Optional AI services are not required for baseline functionality.
15. Export cancellation/failure leaves no corrupt partial final file; use temporary output and atomic rename.

## 8.4 Performance tests

Use synthetic datasets at 10k, 50k and 100k page scale and larger link/resource records. Measure SQLite query latency, index usage, memory, API pagination, table virtualisation and export generation. Do not promise these sizes until measured on target hardware. Add response size, browser worker and concurrency caps.

## 8.5 Manual release checklist

- Fresh setup from clean Windows environment.
- One-command local launch.
- Run a public website audit.
- Open dashboard automatically in default browser.
- Navigate every implemented category.
- Search a URL and open page profile.
- Download Excel, DOCX, PDF and ZIP.
- Close and reopen an old audit.
- Verify no cloud account or deployment required.
- Verify cleanup does not delete audit history.
