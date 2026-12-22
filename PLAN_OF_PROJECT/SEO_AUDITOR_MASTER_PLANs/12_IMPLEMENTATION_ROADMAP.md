# Implementation Roadmap

## Guiding rule
Complete the planning artifacts before coding. Build incrementally, keep the application runnable through `audit.py`, and validate with direct real-world runs. Do not create a separate test suite.

## Stage 1 — Master Feature Specification
**Deliverable:** Approved field-by-field feature inventory.
- Inventory every existing field in the reference `audit.py`.
- Mark existing, improved, new and deferred capabilities.
- Define purpose and extraction source for each field.
- Define analysis rules and output destination.
- Identify dependencies and limitations.

## Stage 2 — Architecture finalization
**Deliverable:** Final folder tree and module responsibilities.
- Confirm modules and interfaces.
- Confirm data flow.
- Confirm async/browser lifecycle.
- Confirm CLI entry point.
- Remove unnecessary modules and avoid overengineering.

## Stage 3 — Data and reporting design
**Deliverable:** Data dictionary and workbook/dashboard layouts.
- Define Pages, Links, Resources, Findings and Diagnostics datasets.
- Define IDs and relationships.
- Define Excel workbook partitioning and formatting.
- Define dashboard views.
- Define handling of oversized fields and artifacts.

## Stage 4 — Dependency and environment plan
**Deliverable:** Reproducible environment.
- Select compatible Python version.
- Finalize dependencies and versions.
- Install Playwright browser binaries.
- Provide setup instructions and dependency preflight checks.

## Stage 5 — CLI and configuration foundation
**Deliverable:** Working `python audit.py`.
- Parse seed URL and options.
- Validate configuration.
- Set output directory and crawl defaults.
- Initialize logging and graceful shutdown.

## Stage 6 — URL discovery and crawl engine
**Deliverable:** Reliable discovered URL set and page fetch records.
- Implement sitemap/robots discovery.
- Implement internal link discovery.
- Implement Shopify discovery when applicable.
- Implement normalization, scope and crawl-trap controls.
- Implement HTTP fetcher, retries and status tracking.
- Add browser rendering with configurable limits.

## Stage 7 — Pages extraction
**Deliverable:** Complete page-level datasets.
Implement and integrate:
- URL/HTTP.
- Titles and metadata.
- Headings.
- Content.
- Indexability and robots.
- Canonicals.
- Social metadata.
- Hreflang and pagination.
- Structured data.
- Forms and custom extraction.
- Source/rendered comparison.

## Stage 8 — Links and resource extraction
**Deliverable:** Complete link and page-resource inventories.
- Extract every link occurrence.
- Discover browser-observed and HTML-referenced resources.
- Extract image details.
- Track resource relationships and status.
- Add duplicate and broken-resource analysis.

## Stage 9 — SEO analysis
**Deliverable:** Findings dataset with evidence and recommendations.
- Indexability and canonical checks.
- Duplicate and content checks.
- Internal linking analysis.
- Metadata and heading checks.
- Structured-data checks.
- Accessibility, performance and security findings.
- Diagnostics and confidence indicators.

## Stage 10 — Excel reporting
**Deliverable:** Readable, partitioned Excel report package.
- Add workbook and worksheet structure.
- Apply formatting, filters, hyperlinks and conditional formatting.
- Add summaries and data dictionary.
- Handle row/cell limits without silent loss.

## Stage 11 — HTML dashboard
**Deliverable:** Local interactive dashboard.
- Build summary, pages, links, resources, issues and diagnostics views.
- Add filtering, sorting and search.
- Escape untrusted content.
- Verify dashboard totals against Excel output.

## Stage 12 — Real-world validation and refinement
**Deliverable:** Stable initial Pages release.
- Run real crawls with controlled scope.
- Inspect representative pages.
- Fix extraction and reporting issues.
- Confirm prior functionality remains available.
- Document limitations and configuration.

## Stage 13 — Screaming Frog benchmark
**Deliverable:** Evidence-based comparison report.
- Crawl the same site with comparable settings.
- Compare field-level data and coverage.
- Investigate discrepancies.
- Prioritize improvements based on measured gaps.

## Execution discipline
- Do not start coding before Stages 1–4 are approved.
- Implement one coherent module or feature group at a time.
- Keep the main command operational as early as practical.
- Do not expand into unrelated audit domains before the Pages system is complete.
- Record changed decisions in the relevant planning documents.
