# Project Architecture

## 1. Architectural approach
Use a modular Python application with one user-facing entry point. `audit.py` coordinates the workflow; specialized modules own discovery, fetching, extraction, analysis, storage and reporting.

The proposed structure is a starting point. Final filenames should be kept only where they represent a meaningful responsibility.

```text
seo-auditor/
├── audit.py
├── requirements.txt
├── pyproject.toml
├── .env.example
├── README.md
├── config/
│   ├── __init__.py
│   ├── settings.py
│   └── defaults.py
├── cli/
│   ├── __init__.py
│   ├── commands.py
│   └── arguments.py
├── crawler/
│   ├── __init__.py
│   ├── discovery.py
│   ├── fetcher.py
│   ├── renderer.py
│   ├── scheduler.py
│   ├── robots.py
│   └── url_manager.py
├── extraction/
│   ├── __init__.py
│   ├── page_data.py
│   ├── metadata.py
│   ├── headings.py
│   ├── content.py
│   ├── links.py
│   ├── images.py
│   ├── resources.py
│   ├── schema.py
│   ├── technical.py
│   ├── hreflang.py
│   ├── pagination.py
│   ├── forms.py
│   └── custom.py
├── analysis/
│   ├── __init__.py
│   ├── indexability.py
│   ├── duplicates.py
│   ├── canonicals.py
│   ├── internal_links.py
│   ├── content_analysis.py
│   ├── performance.py
│   ├── accessibility.py
│   ├── security.py
│   └── diagnostics.py
├── storage/
│   ├── __init__.py
│   ├── data_manager.py
│   └── excel_writer.py
├── reporting/
│   ├── __init__.py
│   ├── excel_report.py
│   ├── html_report.py
│   ├── charts.py
│   └── templates/
├── utils/
│   ├── __init__.py
│   ├── normalization.py
│   ├── logging.py
│   └── validators.py
├── output/
└── logs/
```

## 2. Responsibilities
- `audit.py`: initialize configuration, invoke the crawl pipeline and handle top-level errors.
- `config/`: defaults, validation and user-configurable settings.
- `cli/`: command parsing and help text.
- `crawler/`: URL discovery, robots policy, scheduling, HTTP fetching and browser rendering.
- `extraction/`: collect observed page and resource facts without deciding SEO severity.
- `analysis/`: derive classifications, checks, relationships and recommendations from extracted data.
- `storage/`: manage structured datasets and write persistent Excel output.
- `reporting/`: build readable Excel workbooks and local HTML dashboard.
- `utils/`: shared normalization, logging and validation helpers.
- `output/` and `logs/`: generated artifacts, not source code.

## 3. Data flow
1. Parse CLI arguments and load validated settings.
2. Discover seed URLs from sitemap, configured Shopify endpoints and crawlable links.
3. Normalize and schedule URLs while applying scope and robots rules.
4. Fetch HTTP response and optionally render in Chromium.
5. Extract page fields and resource relationships.
6. Analyze extracted datasets and create issue records.
7. Write data to Excel datasets/workbooks.
8. Generate the HTML dashboard from the same normalized data.
9. Write crawl summary and diagnostics.

## 4. Data model
Treat these as related datasets rather than one extremely wide row:
- Pages: one record per crawled page.
- Links: one record per observed link occurrence.
- Resources: one record per unique resource.
- PageResources: one relationship per page/resource pair.
- Images: image-specific details, linked to page and resource records.
- StructuredData: one record per markup block/entity where feasible.
- Findings: one record per issue occurrence.
- Diagnostics: one record per failed, skipped or partial operation.

Use stable internal IDs and retain source page URLs. Keep original extracted values and derived analysis fields distinguishable.

## 5. Concurrency and lifecycle
Use asynchronous HTTP crawling with bounded concurrency. Browser rendering should use a separately managed browser/context lifecycle and configurable concurrency. Avoid mixing synchronous Playwright operations into an active asynchronous event loop.

## 6. Error boundaries
A failure on one URL, resource or extraction field should not abort the entire crawl. Capture the failure, mark the relevant record as partial/failed and continue where safe.

## 7. No separate test suite
The user does not want separate test files. Do not create a test directory or test suite. Validate through direct CLI runs against real sites and inspect output/diagnostics. Keep validation commands and procedures in documentation if useful.
