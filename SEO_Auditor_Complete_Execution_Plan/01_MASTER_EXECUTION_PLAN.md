# 1. Master execution plan

## 1.1 Product objective

Upgrade the existing Python terminal SEO auditor into a local, single-website-at-a-time SEO Intelligence Platform. The terminal remains the product entry point. Python remains the crawler, extractor, analysis, persistence and reporting backend. React + TypeScript becomes the dashboard frontend. FastAPI runs locally and serves API data and the built frontend. In addition, retain the agreed direct-open HTML report mode: generate a self-contained/static snapshot from the same canonical audit data that can be opened with `file://` without a server; the full large-dataset interactive mode uses FastAPI. No Vercel, Netlify, cloud hosting or hosted database is required.

The functional target is the agreed **50 product decisions**, the **35 audit categories / 310 checklist checks**, and the **30 architecture decisions**. The three source documents are included in `references/` and remain the authoritative planning inputs.

## 1.2 Locked product constraints

- Dashboard access supports both direct-open HTML snapshot mode and local FastAPI server mode. The static snapshot is a report view; full large-dataset filtering/live progress uses local server mode.

- One manually initiated target website per audit.
- Publicly accessible pages only; no authentication/session crawling or access-control bypass.
- Manual audits only; no recurring scheduled audits.
- No competitor crawling module.
- No automatic audit-to-audit change detection. Historical audits are retained independently.
- GSC and GA4 are optional enrichments, never prerequisites for a standard audit.
- No mandatory paid AI/API service.
- Passive security diagnostics only; no penetration testing or exploit scanning.
- The tool may recommend changes but must not edit or publish changes to the audited website.
- No promise of unlimited crawl coverage, universal day-one CMS support, ranking gains, full WCAG certification, or real-user Core Web Vitals without field data.
- Forms/conversion-element audit is excluded from the agreed product scope even though `extraction/forms.py` exists.
- Full PDF/DOCX document text auditing is not committed; document URLs may be discovered as resources.

## 1.3 Locked technology decisions

| Area | Agreed choice |
|---|---|
| Frontend | React + TypeScript |
| Build tooling | Vite + Node.js/npm for frontend development/build only |
| Styling | Tailwind CSS + CSS Modules |
| UI | shadcn/ui + custom React components |
| Charts | Recharts + Apache ECharts |
| Icons | Lucide React |
| Theme | Light mode only |
| State | Zustand + TanStack Query |
| Routing | React Router |
| Tables | TanStack Table + virtualisation |
| Forms | React Hook Form + Zod |
| Notifications | Sonner |
| Backend | Python only |
| Local API | FastAPI |
| HTTP crawling | Existing Python HTTPX crawler, extended |
| Browser rendering | Existing Playwright renderer, extended |
| Live progress | Server-Sent Events (SSE); REST for commands |
| Storage | One SQLite database per audit + JSON/files for bulky evidence |
| Architecture | Modular monolith; no microservices |
| Processing | Python background task manager; no Redis/Celery initially |

The frontend's React/TypeScript toolchain does not make Node.js a second backend. Node is a build/development dependency; the running application backend remains Python.

## 1.4 Architecture principles

1. **One validated audit dataset:** Dashboard, Excel, Word, PDF, CSV and ZIP must be generated from the same canonical audit records.
2. **No silent data loss:** Detailed extraction remains accessible even when overview screens summarise it.
3. **Unknown is not missing:** distinguish `not_checked`, `not_available`, `fetch_failed`, `parse_failed`, `blocked`, `not_applicable`, `empty`, and `present`.
4. **Diagnostics are not SEO issues:** crawl failures, parser warnings, informational observations and confirmed SEO issues have separate record types.
5. **Evidence-backed issues:** every confirmed issue needs a rule ID, affected URL/entity, observed value/evidence, severity, rationale and recommended action.
6. **Platform-independent crawl core:** generic HTML is always the fallback; platform adapters enrich extraction where signals allow.
7. **Safe migration:** old HTML/Excel reports remain available until React and new exports reach parity.
8. **Local-first:** bind the API to loopback by default, do not expose it to the LAN, and do not transmit audit data to third-party services unless the user explicitly enables an integration.
9. **Bounded resource use:** pagination, streaming, bounded concurrency, response-size caps and on-demand loading are required.
10. **No AI slop:** specific findings, evidence, restrained language and actionable recommendations; no generic fabricated “SEO scores”.

## 1.5 High-level runtime flow

1. User starts a crawl through the terminal launcher.
2. Python validates configuration and creates an audit ID and audit folder.
3. Discovery, robots policy, URL manager, HTTP fetcher and optional Playwright rendering collect page evidence.
4. Existing extractors assemble page, link, image, resource, schema and content records.
5. Analysis modules and the new issue engine produce typed findings, observations and diagnostics.
6. Canonical records are committed to that audit's SQLite database; large raw/rendered HTML and screenshots are stored as files; JSON snapshots/manifests support portability.
7. Python generates all exports from the same canonical records.
8. The local FastAPI server exposes paginated API endpoints and SSE progress; it serves the Vite-built React dashboard.
9. Python also generates a direct-open static HTML snapshot with local JS data assets (no `fetch()` from `file://`); document the static mode's practical size limits.
10. User can reopen a saved audit without recrawling.

## 1.6 Build strategy

Do not rebuild the crawler from scratch and do not start by designing dashboard screens. Start with a baseline and canonical data contracts. Repair data classification and persistence. Then connect APIs, reports and React. Keep the existing Jinja dashboard as a compatibility fallback until parity is proven.

## 1.7 Release gates

- Gate 0: baseline inventory, syntax/import/test baseline, sample output preserved.
- Gate 1: canonical schemas and explicit record states agreed and tested.
- Gate 2: SQLite persistence round-trips all existing datasets without field loss.
- Gate 3: issue classifier separates actionable issues from analysis observations and diagnostics.
- Gate 4: existing crawler/extractors pass regression tests.
- Gate 5: API pagination/search/detail endpoints pass contract tests.
- Gate 6: Excel/Word/PDF/ZIP exports reconcile with canonical DB counts.
- Gate 7: React dashboard sections and page profile reach report-data parity.
- Gate 8: installer/launcher starts local app, old audits reopen, and no cloud deployment is required.
