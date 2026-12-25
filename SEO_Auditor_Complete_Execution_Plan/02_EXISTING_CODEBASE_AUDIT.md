# 2. Existing codebase audit

## 2.1 Source archive reviewed

The supplied `seo-audit-current.zip` contains the following application source/configuration areas: `audit.py`, `cli/`, `config/`, `crawler/`, `extraction/`, `analysis/`, `storage/`, `reporting/`, `utils/`, `README.md`, `requirements.txt`, `pyproject.toml`, `.env.example`, `.gitignore`, and generated `output/` / `logs/` artifacts. Python source files were inventoried for classes, functions and imports. The archive also contains `__pycache__` bytecode, which is generated runtime material rather than source.

## 2.2 Existing implementation foundations

| Area | Existing files | Observed foundation | Required action |
|---|---|---|---|
| Entry point / CLI | `audit.py`, `cli/arguments.py`, `cli/commands.py` | Terminal `crawl` and `report` workflows, settings overrides, graceful interruption, crawl orchestration | Extend with local app launch/reopen commands while preserving current CLI compatibility. |
| Configuration | `config/defaults.py`, `config/settings.py`, `.env.example` | Pydantic settings, environment loading, crawl/render/report options | Add API, SQLite, audit archive, UI and retention settings; remove stale placeholder text. |
| Discovery | `crawler/discovery.py`, `crawler/url_manager.py`, `crawler/robots.py` | Sitemap/robots/internal discovery, URL scope/normalisation, Shopify discovery foundation | Validate coverage; add import sources and dynamic discovery hooks as specified. |
| Fetch/schedule | `crawler/fetcher.py`, `crawler/scheduler.py` | HTTPX fetching, status/redirects, retry/backoff, concurrent crawl scheduling | Add adaptive concurrency policy and structured progress events; keep scheduler distinct from recurring scheduled audits. |
| Rendering | `crawler/renderer.py` | Playwright browser lifecycle, network/console/page-error capture | Add conditional-render strategy, render-vs-raw evidence and resource controls. |
| Page extraction | `extraction/page_data.py` | Assembler/adapter pattern for page-level extraction | Make it the stable integration seam; add extraction state/evidence contracts. |
| SEO extraction | `extraction/metadata.py`, `headings.py`, `technical.py`, `links.py`, `images.py`, `content.py` | Titles/descriptions/social metadata, H1-H6, canonical/robots/HTTP signals, anchor text, alt text, content blocks | Preserve; validate fields and connect to dedicated issue rules and page profile. |
| Other extraction | `extraction/resources.py`, `schema.py`, `hreflang.py`, `pagination.py`, `custom.py` | Resource relationships, structured data, international tags, pagination, CSS/XPath/Regex custom extraction | Extend dynamic interactions, custom JS safety, and CMS adapters. |
| Excluded extraction | `extraction/forms.py` | Forms extraction exists | Preserve source; do not expand/wire into agreed Forms/Conversion audit module unless scope changes. |
| Analysis | `analysis/indexability.py`, `canonicals.py`, `duplicates.py`, `content_analysis.py`, `internal_links.py`, `performance.py`, `accessibility.py`, `security.py` | Existing analytical foundations | Validate accuracy and schema; add missing rule coverage, content similarity layers and output integration. |
| Diagnostics | `analysis/diagnostics.py` | Structured diagnostics with stage/category/severity/outcome | Keep separate from SEO issue records; use explicit diagnostic states. |
| Storage | `storage/data_manager.py` | Custom in-memory dataset/relationship manager and JSON export/snapshot methods | Preserve as compatibility/assembly layer initially; add SQLite repositories and migration path. SQLite is not present in current source. |
| Excel | `storage/excel_writer.py`, `reporting/excel_report.py`, `reporting/charts.py` | Substantial workbook writing, formatting, chart-data preparation and raw workbook export | Preserve and adapt to canonical repository queries; do not replace before parity tests. |
| HTML dashboard | `reporting/html_report.py`, `reporting/templates/dashboard.html` | Jinja2-generated standalone HTML with JSON companion datasets | Keep as legacy/fallback while React is built; fix issue classification and data mapping. |
| Missing planned layers | No `api/`, `frontend/`, SQLite repository, DOCX/PDF/ZIP generator or test suite found | Not implemented in archive | Add in staged phases. |

## 2.3 Confirmed reporting defect to investigate first

The current crawl analysis function `_run_analysis()` in `cli/commands.py` stores analytical outputs in `datasets["findings"]` and applies a default `record_type` of `analysis_result`. The HTML report's `_is_actionable_issue()` in `reporting/html_report.py` accepts explicit issue-like record types (`issue`, `finding`, `seo_issue`, `actionable_issue`) or `is_issue=True`, and additionally requires title, severity, evidence, recommendation and affected scope. The sample dashboard shows 1,289 analysis/finding records but zero confirmed SEO issues. This is consistent with an issue-schema/classification mismatch, not proof that the site has no issues.

**Fix:** create a normalisation/classification stage that maps individual analysis outputs to one of: confirmed actionable issue, observation/opportunity, informational result, diagnostic, or unknown/unverified. Do not blindly relabel all 1,289 records as issues. Require rule-specific evidence and affected entities. Add regression tests for the exact sample pattern.

## 2.4 Sample output included in the ZIP

The supplied sample audit contains:

| Dataset | Sample count |
|---|---:|
| Page records | 49 |
| Link records | 2,029 |
| Image records | 898 |
| Resource records | 3,695 |
| Page-resource relationships | 8,838 |
| Structured-data records | 4,465 |
| Findings / analysis records | 1,289 |
| Diagnostics | 3,542 |

The dashboard manifest records the same major datasets. The dashboard currently provides Overview, Pages, Links, Resources, SEO Findings and Diagnostics sections. Page-level extraction is often nested in companion JSON rather than directly surfaced as simple columns. This demonstrates that the project already collects substantial data; the upgrade must improve its classification, persistence, discoverability and reporting.

Counts above describe only the uploaded sample, not guaranteed output for every website.

## 2.5 Dependency and packaging findings

- `requirements.txt` declares HTTPX, Playwright, BeautifulSoup, lxml, pandas, openpyxl, NetworkX, datasketch, tqdm, Pydantic, Typer, Jinja2, Trafilatura, tldextract, Pillow, axe-playwright-python and SSLyze.
- Source imports `dotenv` and `langdetect`, but the uploaded `requirements.txt` does not declare `python-dotenv` or `langdetect`. Add these as explicit dependencies (or remove/guard the imports only if a tested design decision supports that).
- `pyproject.toml` packages the existing Python packages and includes `reporting/templates/*.html`; it has no frontend build/package configuration.
- No React/Vite `package.json`, FastAPI app, Uvicorn runtime, SQLite store, DOCX/PDF report generator or frontend test setup is present in the archive.
- The environment's actual installed packages on the user's PC cannot be inferred from the ZIP. “Declared in requirements” is not the same as “installed on your machine”.

## 2.6 Documentation and generated files

- `README.md` describes the project as a foundation with core functionality not yet implemented; this is stale relative to the substantial modules and generated sample outputs. Update after baseline verification.
- `config/defaults.py` begins with a stale placeholder comment before the actual constants.
- `output/dashboard.html`, `output/dashboard_data/*`, Excel outputs and `logs/seo_auditor.log` are generated evidence/sample outputs, not source modules. Preserve the supplied sample; do not hand-edit generated reports.
- The uploaded `html dashboard.txt` is a text/browser-view snapshot, not an application source file. Keep it as a reference only.
- No automated `tests/` directory was found in the source ZIP.
