# SEO Auditor — Repair & Validation Specification
Version: 1.0  
Prepared: 2026-12-25  
Status: Implementation handoff — specification only; no source code has been modified.

## 1. Purpose and governing rule

This document is the authoritative repair specification for the current SEO Auditor baseline (`seo-audit-current.zip`) and its captured run (`output.zip` plus `html dashboard.txt`).

Do not rewrite the application wholesale. Preserve working discovery, extraction, dataset storage, diagnostics capture, workbook generation, and standalone dashboard generation. Repair the data contracts and evidence flow first, then improve the reports.

**Governing rule:** a metric or finding must never imply more certainty or completeness than the collected evidence supports.

## 2. Evidence baseline

The supplied run was generated on 2026-12-25 and reports a partial crawl of `https://www.balmshot.com/`.

Observed in the supplied dashboard/output:
- 50 discovered initial URLs are referenced by the run diagnostics/log.
- 11 page records are shown in the dashboard.
- 8 successful HTTP responses and 3 HTTP 429 responses are shown.
- 335 link occurrences are recorded.
- Link records classify as 287 internal and 48 external in the captured dataset.
- 1,472 resource records are recorded.
- 2,259 page-resource relationship records are recorded.
- 278 image records and 844 structured-data records are reported in the captured datasets.
- 270 finding records and 764 diagnostic records are shown.
- Dashboard crawl status is Partial crawl, while its crawl coverage KPI displays 100.0%.
- Dashboard internal and external link KPIs display 0 despite the 335 link records and their classifications.
- Severity summary uses Info/Warning/Unknown, while dashboard priority cards use Critical/High/Medium/Low and display zero.
- Several content findings state that no usable extracted content was available.
- Dashboard diagnostics counters show zero failed/blocked/skipped/partial even though the crawl has rate-limit and partial-data evidence.
- The generated summary workbook contains a Charts sheet with no populated chart rows; summary/issue/statistics presentation needs review.
- Some large Excel values are externalized into companion JSON files. Preserve the full data; improve the user-facing reference and summaries.

Counts are run-specific. They are not universal site facts and must not be hardcoded.

## 3. Confirmed reporting defects to repair

### RPT-01 — Crawl coverage is misleading
**Observed:** 11 page records are treated as a 100.0% coverage denominator in the dashboard despite only 11 records and evidence of 50 discovered URLs plus an incomplete crawl.

**Required behavior:**
- Preserve `discovered_url_count`, `queued_url_count`, `attempted_url_count`, `completed_url_count`, `successful_fetch_count`, `failed_fetch_count`, `blocked_count`, `skipped_count`, and `pending_count` as distinct metrics.
- Calculate discovery coverage only when a trustworthy discovered-URL denominator exists.
- Define each ratio in the UI and use the correct numerator/denominator.
- If the denominator is missing, display `Not available`, never default it to the number of page records.
- Show `Partial crawl` prominently when work remains or was interrupted.

**Acceptance tests:** 50 discovered / 11 page records must not produce 100% crawl coverage. Missing denominator must produce N/A.

### RPT-02 — Link KPI field mapping is incorrect
**Observed:** the dashboard shows 0 internal and 0 external links while the link dataset has 335 records classified as 287 internal and 48 external.

**Required behavior:**
- Use canonical normalized fields (`is_internal` / `is_external` or a single canonical `scope`) consistently.
- Do not infer link scope from `link_type`; that field may describe fragment/relative/absolute URL form.
- Count occurrences and unique destinations separately.
- Ensure dashboard totals reconcile with the link export.

**Acceptance tests:** fixture with 287 internal + 48 external records produces 335 total, 287 internal, 48 external. Unknown scope is counted separately, not silently dropped.

### RPT-03 — Severity vocabulary mismatch
**Observed:** finding data uses values such as `info`, `warning`, and `unknown`; dashboard priority cards expect `critical`, `high`, `medium`, and `low`.

**Required behavior:**
- Define one documented severity enum and one explicit mapping policy.
- Keep informational observations distinct from actionable issues.
- Keep `unknown` unknown; do not silently map it to low.
- If priority tiers are displayed, derive them through an explicit, tested mapping and show unclassified counts.
- Display counts by actual normalized severity.

**Acceptance tests:** Info/Warning/Unknown fixture reconciles to dashboard values and never yields misleading all-zero priority cards.

### RPT-04 — Finding records are not consistently actionable or traceable
**Observed:** some displayed records have generic titles, `Uncategorized`, missing URL/page relationships, empty evidence, or no useful description.

**Required behavior:**
- Validate finding schema at creation and before report generation.
- Minimum fields: stable finding ID, rule ID, title, category, severity/status, affected URL or explicit site-wide scope, evidence, recommendation, source analyzer, confidence/evidence state, and timestamp.
- If evidence is insufficient, classify as `insufficient_evidence` / `unknown` and do not present it as a confirmed issue.
- Separate confirmed issues, informational observations, unavailable checks, and analyzer execution/data-quality events.
- De-duplicate repeated findings according to a documented key; retain occurrence count and affected URLs.

**Acceptance tests:** findings without URL/evidence cannot appear as confirmed page-level issues; report explains why they are unknown.

### RPT-05 — Diagnostics summary does not reflect diagnostic records
**Observed:** diagnostic detail includes data-quality and crawl limitation events, but dashboard operational counters show zero for failed/blocked/skipped/partial.

**Required behavior:**
- Derive operational counts from canonical diagnostic/crawl status fields, not an assumed field name.
- Separate crawl operation outcomes from extraction/data-quality warnings and SEO observations.
- Keep event severity separate from event status.
- Link diagnostics to page/request/stage when available.
- Display unavailable counts distinctly from zero.

**Acceptance tests:** fixtures containing rate-limit, blocked, skipped, extraction-warning, and partial events produce correct separate counters.

### RPT-06 — Unobserved is confused with failed/unknown
**Observed:** many discovered resources have no observed HTTP status. This is not proof that the resource is broken.

**Required behavior:**
- Use explicit states: `observed_success`, `observed_failure`, `not_checked`, `not_observed`, `not_applicable`, `unknown`.
- Never label an unobserved resource as broken.
- Show whether a status came from an actual request or HTML reference only.

**Acceptance tests:** resource referenced in HTML but never requested is `not_observed`, not broken.

### RPT-07 — Content analysis lacks usable input
**Observed:** repeated findings say no usable extracted content was available even though extraction is enabled in configuration.

**Required investigation:**
- Trace raw source HTML → content extraction → normalized page/content dataset → analyzer input → findings.
- Verify Shopify product description/main-content selectors and fallback behavior.
- Keep source HTML, rendered DOM, and extracted main content distinct.
- Record a specific reason when extraction is unavailable (blocked response, empty body, parser failure, unsupported content type, rendering not run, selector failure, etc.).
- Do not calculate content quality metrics from navigation/footer-only text.

**Acceptance tests:** HTML fixtures for homepage, product page, empty body, blocked response, and malformed markup produce usable content or an explicit reason.

## 4. Crawler reliability work

### CRAWL-01 — Responsible HTTP 429 handling
- Honor a valid `Retry-After` header.
- Use bounded exponential backoff with jitter when no valid header exists.
- Apply per-host cooldown; do not retry aggressively.
- Distinguish rate-limited from permanently failed.
- Keep pending URLs visible and resumable where supported.
- Circuit breaker must stop or pause safely and report its reason and affected host.
- Respect robots policy and site access restrictions; do not attempt to bypass them.

### CRAWL-02 — Accurate crawl accounting
Maintain separate discovered, normalized, deduplicated, queued, attempted, completed, successful, redirected, failed, blocked, skipped, and pending counts. Define status transitions and ensure every enqueued URL reaches a terminal or pending state.

### CRAWL-03 — Partial-run persistence
Ensure checkpoints preserve queue state, page results, diagnostics, and crawl summary. Resume must not duplicate page/link/resource records.

## 5. Data contract and analysis work

Before changing individual analyzers, document canonical schemas for:
- pages
- links
- resources
- images
- page-resource relationships
- structured data
- findings
- diagnostics
- crawl events/statistics

For every dataset specify: stable ID, required fields, nullable fields, enum values, relationships, source/provenance, and meaning of missing values.

### Analysis requirements
- Indexability: require actual status/directive/robots evidence; return unknown with reason if absent.
- Canonicals: distinguish missing, multiple, invalid, redirected, conflicting, and unverified targets.
- Internal links: preserve link scope and target relationships; distinguish occurrence counts from unique URL counts.
- Performance: separate measured values, unsupported measurements, and not-run states; label lab/field mode and limitations.
- Security: unavailable headers/cookies are not automatically security vulnerabilities.
- Content: only analyze normalized main content; record extraction completeness.
- Accessibility: do not imply an audit ran when the configured/actual run did not.
- All analyzers: findings must reference evidence and source records.

## 6. Excel reporting redesign

Keep full technical datasets and companion JSON functionality. Improve the presentation rather than deleting evidence.

### Summary workbook
Recommended first-sheet order:
1. Audit Overview
2. Crawl Coverage & Limitations
3. Priority Findings
4. KPI / Chart Data
5. Charts
6. Data Dictionary
7. Guide

The Overview should include target, run timestamp, crawl status, discovered/attempted/successful/blocked/pending counts, confirmed issue counts by severity, unavailable checks, and key limitations.

### Detailed workbooks
- Pages: readable URL, HTTP state, title, description, canonical, indexability, content extraction state, key findings, evidence links.
- Links: source URL, destination URL, anchor, internal/external scope, link form, observed status, check state, rel attributes.
- Resources: resource URL/type, source page, observed status/check state, MIME type, size, relationship counts.
- Advanced: findings, diagnostics, crawl events in separate sheets.
- Additional: images, page-resource relationships, structured data, with readable summaries.

### Spreadsheet usability
- Freeze header rows, filters, sensible widths, clickable URLs, consistent date/number formats.
- Complete Data Dictionary descriptions and examples.
- Keep raw serialized payloads in dedicated raw/evidence sheets or companion JSON, with a concise summary and a valid record reference in user-facing sheets.
- Never truncate or externalize a value without a clear companion reference and manifest entry.
- Populate Charts only from validated chart data; if unavailable, explain why.

## 7. HTML dashboard redesign

Preserve the standalone/local dashboard approach and existing navigation where practical.

Recommended sections:
1. Overview
2. Crawl Coverage
3. Pages
4. Links
5. Resources & Images
6. SEO Findings
7. Content
8. Performance
9. Security
10. Structured Data
11. Diagnostics
12. Configuration / Run Details

Requirements:
- Every KPI has a definition, unit, denominator, and source.
- Distinguish records from issues.
- Distinguish zero from unavailable.
- Make partial crawl status visible.
- Filters/search must operate on actual normalized fields.
- Findings show title, severity, category, URL, evidence, why it matters, recommendation, confidence, and source analyzer.
- Diagnostics grouped by operational stage/type.
- No generic “SEO Finding” cards when a rule title/description is available.
- Dashboard totals reconcile with workbook totals and exported JSON manifest.

## 8. Implementation order and ownership

### Stage 0 — Baseline and contracts
Files: `storage/data_manager.py`, `utils/normalization.py`, relevant dataset models.
Deliverable: schema/enum/data-contract document and representative fixtures.
Do not begin dashboard redesign until the canonical fields are agreed.

### Stage 1 — Metric and reporting correctness
Files: `reporting/html_report.py`, `reporting/charts.py`, `reporting/excel_report.py`, `storage/excel_writer.py`, `reporting/templates/dashboard.html`.
Deliverable: correct metrics and matching dashboard/Excel totals.

### Stage 2 — Finding and diagnostic integrity
Files: `analysis/diagnostics.py`, `analysis/indexability.py`, `analysis/internal_links.py`, `analysis/canonicals.py`, `analysis/content_analysis.py`, `analysis/performance.py`, `analysis/security.py`.
Deliverable: evidence-backed findings and separated event types.

### Stage 3 — Crawl and extraction reliability
Files: `crawler/fetcher.py`, `crawler/scheduler.py`, `crawler/discovery.py`, `crawler/url_manager.py`, `extraction/content.py`, `extraction/page_data.py`, `cli/commands.py`.
Deliverable: accurate crawl accounting, safe 429 handling, reliable content pipeline, resumability.

### Stage 4 — End-to-end validation and final integration
Files: `audit.py`, tests, packaging/docs.
Deliverable: repeatable run with validated metrics, six workbooks, dashboard, JSON datasets, and diagnostics.

The ordering is dependency-based, not a requirement to edit every listed file. Inspect actual call paths before modifying code. `audit.py` should receive final integration changes after lower-level contracts and modules are stable.

## 9. Required automated tests / acceptance gates

1. Partial crawl: 50 discovered, 11 recorded must never show 100% coverage.
2. Link scope: 287 internal + 48 external = 335; dashboard and Excel match.
3. Severity: Info/Warning/Unknown remain correctly represented; no silent severity conversion.
4. Missing evidence: findings without required evidence are unknown/unverified, not confirmed issues.
5. Diagnostics: rate-limit, blocked, skipped, extraction warning, and partial states appear in the correct counters.
6. Resource state: not-observed resources are not classified as broken.
7. Content extraction: valid main content reaches analysis; empty/blocked cases explain why.
8. Workbook: all expected sheets exist; Charts is populated when chart data exists; dictionaries are complete; companion references resolve.
9. Dashboard: all KPIs reconcile to JSON datasets and Excel.
10. Regression: existing sitemap discovery, robots handling, link/image/resource/schema extraction, and standalone report generation continue to work.
11. Security: crawled HTML/text is treated as untrusted; output is escaped; spreadsheet formula injection is prevented.
12. Reproducibility: tests use deterministic fixtures and do not depend on a live target website.

## 10. Definition of done

A repair is complete only when:
- The relevant automated tests pass.
- The same fixture yields identical counts in JSON, HTML, and Excel.
- Partial/unavailable data is clearly labelled.
- Every confirmed issue is traceable to evidence and an affected URL or explicit site-wide scope.
- No metric invents a denominator or converts missing data to zero.
- A fresh end-to-end run produces all expected artifacts.
- Existing working extraction behavior has regression coverage.

## 11. Explicit non-goals

- Do not rewrite the crawler or reporting system from scratch.
- Do not hardcode this Balmshot run's counts into application logic.
- Do not treat all 270 findings as confirmed SEO issues.
- Do not treat all 764 diagnostics as failures.
- Do not treat every unobserved resource as broken.
- Do not bypass robots.txt, rate limits, authentication, or site access controls.
- Do not delete raw datasets or companion JSON merely to make reports look cleaner.
- Do not modify source code until a baseline test run and backup are preserved.
