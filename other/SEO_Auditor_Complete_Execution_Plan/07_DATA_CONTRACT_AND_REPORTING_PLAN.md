# 7. Canonical data contract and report parity

## 7.1 Single source of truth

Every audit gets a unique `audit_id` and a dedicated directory. SQLite is the authoritative structured store for that audit. JSON manifest/snapshots and external evidence files are derivatives or portable snapshots, not competing authorities. Exports must query the same repository/service layer used by FastAPI.

Suggested audit directory:

```text
audits/<normalised-site>/<timestamp>_<audit-id>/
├── audit.db
├── manifest.json
├── snapshots/raw_html/<page-id>.html
├── snapshots/rendered_html/<page-id>.html
├── screenshots/<page-id>.png
├── extracted_content/<page-id>.json
├── exports/report.xlsx
├── exports/report.docx
├── exports/report.pdf
├── exports/report.csv
└── exports/complete_audit.zip
```

Large HTML/screenshot/content blobs stay outside SQLite. SQLite stores their relative path, hash, size, MIME/type, capture state and owning page ID.

## 7.2 Minimum canonical entities

- `audits`: ID, target, started/completed timestamps, status, configuration snapshot, app/schema version, crawl coverage summary.
- `urls/pages`: requested/normalised/final URL, depth, discovery sources, page type, HTTP response, content type, extraction states, canonical/indexability fields, content snapshot references.
- `links`: source page, destination, anchor text, link kind, rel, placement, destination status, occurrence identity.
- `images`: page, image URL, alt state/value, dimensions, format/bytes, loading/srcset, status.
- `resources`: URL, type, host, MIME, status, size/timing, third-party marker.
- `page_resources`: relationship between pages and resources.
- `structured_data`: format, schema types/entities/properties, parse status and evidence.
- `findings`: rule ID, category, issue/observation type, severity, priority, affected entity, observed value, evidence, explanation, recommendation, confidence, lifecycle status.
- `diagnostics`: stage, category, severity, operation outcome, URL, extractor/source, details, retryability.
- `custom_extractions`: rule ID/name/method/selector, page, extracted value, execution status and diagnostics.
- `assets/evidence`: file references, checksums and capture metadata.

## 7.3 Explicit state model

Do not use `None` or an empty string to mean every possible failure. For each key extraction field use a state such as:

- `present`: value successfully extracted.
- `missing`: extraction succeeded and the source element is genuinely absent.
- `empty`: element exists but value is empty/whitespace.
- `not_checked`: this check was not run.
- `not_available`: not applicable or not exposed by this page/source.
- `fetch_failed`: page/network retrieval failed.
- `parse_failed`: relevant source was obtained but parsing failed.
- `blocked`: access was denied/robots policy prevented retrieval.
- `not_applicable`: check does not apply to this page type.

A missing title issue is only created if the page was fetched and metadata extraction completed successfully and found no title. If fetch or parse failed, report that state instead.

## 7.4 Finding versus diagnostic classification

The issue engine must not equate every analysis result with a confirmed SEO issue. The normalised output types are:

1. `confirmed_issue`: rule threshold met and evidence present.
2. `opportunity`: improvement candidate, not a definite defect.
3. `observation`: descriptive analytical output (e.g. similarity pair).
4. `informational`: useful context, no corrective action implied.
5. `diagnostic`: crawl/extractor/analysis operation outcome or failure.
6. `unverified`: cannot determine due to insufficient evidence.

Each finding needs `rule_id`, `category_id`, `entity_type`, `entity_id` or URL, `severity`, `priority`, `evidence`, `observed_value`, `why_it_matters`, `recommended_action`, `confidence`, `status` and timestamps. A recommendation can be absent for informational records; it must not be fabricated to force classification.

## 7.5 Export consistency rules

- All export generators read from the same canonical query layer.
- Every export includes audit ID, target, generation time, crawl status, coverage and schema version.
- Summary totals are computed from canonical records, not recomputed differently in each renderer.
- Excel filters and worksheets use the same finding IDs and affected URLs as dashboard tables.
- Word/PDF contain executive summary plus detailed findings and appendices as agreed.
- ZIP contains all selected report formats plus a manifest and optional machine-readable data export.
- If an export exceeds a format limit (e.g. Excel worksheet row limits), split into numbered sheets/files and record the split in the manifest; never silently truncate.
- Exports must protect against spreadsheet formula injection and sanitise HTML/URLs.

## 7.6 API pagination contract

Every large-list endpoint should accept `page`, `page_size`, sort and filter parameters (or a cursor contract if later selected), enforce maximum page size, return `items`, `total`, `page`, `page_size`, `has_next`, and preserve stable sort order. The React table must not fetch all rows for a large dataset.
