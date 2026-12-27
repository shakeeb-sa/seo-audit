# 11. New file specifications

This is the proposed new-file register. It is intentionally staged: create only when its execution phase is reached. Paths may be consolidated during implementation if an equivalent tested module already exists; do not create duplicate abstractions just to match a diagram.

## 11.1 Canonical domain contracts

| New file | Responsibility |
|---|---|
| `domain/__init__.py` | Package marker. |
| `domain/common.py` | Shared IDs, timestamps, enums and extraction-state definitions. |
| `domain/audit.py` | Audit metadata/configuration/status model. |
| `domain/page.py` | Canonical page record and page-type confidence/evidence. |
| `domain/link.py` | Link occurrence and link relationship model. |
| `domain/finding.py` | Issue/opportunity/observation model with evidence and lifecycle state. |
| `domain/diagnostic.py` | Crawl/extraction/analysis diagnostic model. |
| `domain/extraction.py` | Extraction result/state/provenance model. |

## 11.2 Storage and repositories

| New file | Responsibility |
|---|---|
| `storage/sqlite_store.py` | SQLite connection, pragmas, transactions, schema version and backup. |
| `storage/audit_archive.py` | Create/open/list/archive per-audit folders and manifests. |
| `storage/migrations/001_initial_schema.sql` | Initial normalised schema, indexes and foreign keys. |
| `storage/repositories/__init__.py` | Repository package. |
| `storage/repositories/audits.py` | Audit create/read/list/status/configuration queries. |
| `storage/repositories/pages.py` | Page persistence, filters, pagination and page-profile queries. |
| `storage/repositories/links.py` | Link records, source/destination queries and anchor text. |
| `storage/repositories/resources.py` | Image/resource/page-resource queries. |
| `storage/repositories/findings.py` | Issue/observation persistence, counts, filtering and lifecycle status. |
| `storage/repositories/diagnostics.py` | Diagnostics persistence and filtering. |

Use Python's standard-library `sqlite3` initially to avoid a separate database server or mandatory extra async database package. If concurrency profiling later proves it necessary, revisit an async adapter without changing repository contracts.

## 11.3 Analysis and platform intelligence

| New file | Responsibility |
|---|---|
| `analysis/issue_engine.py` | Execute the 310-check rules against canonical extraction records. |
| `analysis/finding_normalizer.py` | Separate confirmed issues from observations, opportunities, info and diagnostics. |
| `analysis/content_similarity.py` | Paragraph overlap and similarity orchestration; reuse/extend `analysis/duplicates.py`. |
| `analysis/keyword_intelligence.py` | On-page term/topic extraction and page-keyword mapping; GSC evidence remains optional. |
| `platforms/__init__.py` | Platform adapter package. |
| `platforms/base.py` | Adapter protocol, detection evidence and extraction contract. |
| `platforms/detector.py` | Identify CMS/e-commerce hints with confidence. |
| `platforms/generic.py` | Generic HTML fallback adapter. |
| `platforms/wordpress.py` | Public WordPress-specific signals and page classification. |
| `platforms/woocommerce.py` | Public product/price/stock/schema signals where exposed. |
| `platforms/shopify.py` | Shopify products/collections/blog/page signals and public discovery. |

## 11.4 Services and API

| New file | Responsibility |
|---|---|
| `services/__init__.py` | Service package. |
| `services/audit_service.py` | Orchestrate create/start/complete/reopen audit use cases. |
| `services/task_manager.py` | In-process background tasks, progress, cancellation and checkpoint coordination. |
| `services/query_service.py` | Shared canonical read/query layer used by API and exports. |
| `services/search_service.py` | URL/title/description/issue search with indexed query strategy. |
| `services/export_service.py` | Coordinate export jobs and status. |
| `api/__init__.py` | API package. |
| `api/app.py` | FastAPI application factory, lifespan, CORS/local restrictions and static frontend mount. |
| `api/dependencies.py` | Inject audit/repository/service dependencies. |
| `api/events.py` | SSE progress stream. |
| `api/routes/__init__.py` | Route package. |
| `api/routes/audits.py` | List/open/start/cancel/reopen audits. |
| `api/routes/pages.py` | Page lists, detail profile, content and HTML evidence endpoints. |
| `api/routes/links.py` | Paginated link/anchor data and link relationships. |
| `api/routes/resources.py` | Images, resources and page-resource endpoints. |
| `api/routes/findings.py` | Issues, observations, severity, filters and tracking states. |
| `api/routes/diagnostics.py` | Crawl/extraction diagnostics. |
| `api/routes/search.py` | Global search endpoint. |
| `api/routes/exports.py` | Create/download Excel, DOCX, PDF, CSV and ZIP exports. |
| `api/routes/settings.py` | Read/update validated local audit settings. |

## 11.5 Reporting additions

| New file | Responsibility |
|---|---|
| `reporting/export_manager.py` | One export orchestration interface and export manifest. |
| `reporting/static_dashboard.py` | Generate the agreed direct-open HTML snapshot and local JS data assets from canonical records; no browser `fetch()` dependency for `file://` mode. |
| `reporting/docx_report.py` | Professional executive summary, detailed findings and appendices using python-docx. |
| `reporting/pdf_report.py` | Printable PDF report using ReportLab Platypus. |
| `reporting/zip_report.py` | Package selected report formats, machine-readable data and manifest. |

Existing Excel generators are adapted rather than replaced. CSV can be generated through the canonical query/export service without a new dedicated module if that remains simple.

## 11.6 Frontend foundation and shared components

| New file | Responsibility |
|---|---|
| `frontend/package.json` / `package-lock.json` | Reproducible frontend dependency manifest/lock. |
| `frontend/vite.config.ts` | Vite build config and dev API proxy. |
| `frontend/tsconfig.json` | TypeScript compiler settings. |
| `frontend/index.html` | React root HTML. |
| `frontend/src/main.tsx` | React bootstrap. |
| `frontend/src/App.tsx` | Application root. |
| `frontend/src/app/providers.tsx` | Query/router/notification providers. |
| `frontend/src/app/router.tsx` | Dashboard route definitions. |
| `frontend/src/lib/api-client.ts` | Typed local API client. |
| `frontend/src/lib/query-client.ts` | TanStack Query defaults. |
| `frontend/src/lib/utils.ts` | Shared UI utilities. |
| `frontend/src/stores/ui-store.ts` | Zustand interface state. |
| `frontend/src/types/api.ts` | API response types aligned to Python schemas. |
| `frontend/src/styles/globals.css` | Light design tokens and Tailwind entry. |
| `frontend/src/components/layout/AppShell.tsx` | Sidebar/header/content shell. |
| `frontend/src/components/layout/Sidebar.tsx` | Persistent audit navigation. |
| `frontend/src/components/layout/Header.tsx` | Audit selector, global search and actions. |
| `frontend/src/components/data-table/DataTable.tsx` | Reusable TanStack table + virtual rows. |
| `frontend/src/components/data-table/DataTableToolbar.tsx` | Search/filter/column controls. |
| `frontend/src/components/data-table/DataTablePagination.tsx` | Server-side paging controls. |
| `frontend/src/components/page-profile/PageProfile.tsx` | Complete URL inspection page. |
| `frontend/src/components/page-profile/ContentReader.tsx` | Readable rich-text content view. |
| `frontend/src/components/page-profile/HtmlInspector.tsx` | Raw/rendered HTML evidence viewer. |
| `frontend/src/components/charts/` | Reusable Recharts/ECharts wrappers. |

## 11.7 Initial frontend feature files

Create a folder per feature under `frontend/src/features/`. Each feature should have its page component, API hooks and typed columns/components where needed. Initial route/page files:

- `overview/OverviewPage.tsx`
- `page-comparison/PageComparisonPage.tsx`
- `crawl/CrawlPage.tsx`
- `pages/PagesPage.tsx`
- `metadata/MetadataPage.tsx`
- `headings/HeadingsPage.tsx`
- `canonicals/CanonicalsPage.tsx`
- `indexability/IndexabilityPage.tsx`
- `links/LinksPage.tsx`
- `images/ImagesPage.tsx`
- `content/ContentPage.tsx`
- `duplicates/DuplicatesPage.tsx`
- `keywords/KeywordsPage.tsx`
- `sitemaps/SitemapsPage.tsx`
- `robots/RobotsPage.tsx`
- `redirects/RedirectsPage.tsx`
- `schema/SchemaPage.tsx`
- `javascript/JavaScriptPage.tsx`
- `mobile/MobilePage.tsx`
- `performance/PerformancePage.tsx`
- `accessibility/AccessibilityPage.tsx`
- `security/SecurityPage.tsx`
- `international/InternationalPage.tsx`
- `publishing/PublishingPage.tsx`
- `ecommerce/EcommercePage.tsx`
- `navigation/NavigationPage.tsx`
- `media/MediaPage.tsx`
- `resources/ResourcesPage.tsx`
- `issues/IssuesPage.tsx`
- `diagnostics/DiagnosticsPage.tsx`
- `exports/ExportsPage.tsx`
- `settings/SettingsPage.tsx`

Do not hand-author 35 pages before APIs and canonical data exist. Build a reusable page/table pattern, then add categories in the execution sequence.

## 11.8 Tests and local launcher

| New file/folder | Responsibility |
|---|---|
| `tests/conftest.py` | Shared fixtures and test configuration. |
| `tests/fixtures/` | Controlled HTML, sitemap, robots, JSON-LD and crawl responses. |
| `tests/unit/` | Unit tests for existing/new modules. |
| `tests/integration/` | End-to-end crawl-to-database/export tests. |
| `tests/api/` | FastAPI contract and SSE tests. |
| `tests/regression/` | Supplied sample and previously fixed defects. |
| `frontend/tests/` | React component/hook/route tests. |
| `scripts/setup.py` | Check Python/Node versions, create venv, install dependencies and browser runtime. |
| `scripts/launch.py` | Start local FastAPI app, open browser and manage shutdown. |
