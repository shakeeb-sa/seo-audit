# HTML Dashboard Specification

## 1. Purpose
Generate a local HTML dashboard alongside Excel. It should provide an at-a-glance overview and make large crawl results easier to explore.

## 2. Delivery
- Generate static HTML, CSS and JavaScript assets locally.
- The dashboard should open in a normal browser without requiring a hosted service.
- Use Jinja2 templates for maintainable rendering.
- Keep the dashboard usable offline after generation.
- Avoid embedding all crawl data into one huge HTML file; partition or load data files as appropriate.

## 3. Main views
### Overview
- Site and crawl details.
- Crawl completion and coverage.
- Key SEO metrics.
- Severity breakdown.
- Charts for status codes and issue categories.

### Pages
- Searchable and sortable page table.
- Filter by status, indexability, page type and issue severity.
- Page detail view with metadata, headings, canonicals and diagnostics.

### Links
- Internal and external link summaries.
- Broken/redirecting link views.
- Anchor text and source/destination details.

### Resources
- Resource counts by type and status.
- Failed and large resource views.
- Third-party host summaries.

### Issues
- Issue title, severity, affected URL, evidence and recommendation.
- Filters by category and severity.
- Clear distinction between automated detection and manual-review recommendations.

### Diagnostics
- Failed, skipped and partially extracted pages/resources.
- Error categories and messages.
- Crawl configuration and limitations.

## 4. Usability
- Responsive layout.
- Clear typography and restrained colors.
- Tables with search, sorting and filtering.
- Clickable URLs.
- Consistent severity labels.
- Empty states and explanatory help.
- No misleading charts or unexplained scores.

## 5. Performance and safety
- Avoid huge inline datasets.
- Escape untrusted page content before rendering.
- Do not execute crawled website scripts in the report.
- Treat extracted content as untrusted data.
- Use local relative assets and data files.
- Show when a dashboard view is based on partial data.
