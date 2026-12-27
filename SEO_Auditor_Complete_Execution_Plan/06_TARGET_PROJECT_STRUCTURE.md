# 6. Target project structure

This is the proposed end-state structure. It is intentionally a modular monolith, not a microservice system. Existing modules are retained and migrated gradually; new paths are introduced only when their phase is reached.

```text
seo-auditor/
├── audit.py                         # Existing terminal entry; extend with app commands
├── requirements.txt                 # Existing Python requirements; add verified packages
├── pyproject.toml                   # Existing packaging; extend package discovery/data
├── README.md                        # Rewrite after implementation is verified
├── .env.example                     # Extend only for optional integrations/local config
├── .gitignore                       # Ignore caches, venv, node_modules, build outputs
│
├── config/                          # Existing
│   ├── defaults.py                  # Modify
│   └── settings.py                  # Modify
├── cli/                             # Existing
│   ├── arguments.py                 # Modify
│   └── commands.py                  # Modify/refactor incrementally
├── crawler/                         # Existing; preserve core
│   ├── discovery.py                 # Extend
│   ├── fetcher.py                   # Extend adaptive/backoff metrics
│   ├── renderer.py                  # Extend conditional rendering/evidence
│   ├── robots.py                    # Validate and extend diagnostics
│   ├── scheduler.py                 # Extend progress/adaptive concurrency
│   └── url_manager.py               # Extend source/provenance and crawl state
├── extraction/                      # Existing; preserve extractors
│   ├── page_data.py                 # Modify integration contract
│   ├── custom.py                    # Extend safe custom JS / previews
│   ├── content.py                   # Extend canonical content blocks
│   ├── metadata.py                  # Validate and add evidence states
│   ├── headings.py                  # Validate and add evidence states
│   ├── technical.py                 # Validate raw/rendered signals
│   ├── links.py                     # Validate link and anchor records
│   ├── images.py                    # Validate image/alt records
│   ├── resources.py                 # Validate resource inventory
│   ├── schema.py                    # Validate schema graph/parse states
│   ├── hreflang.py                  # Validate reciprocity/codes
│   ├── pagination.py                # Extend crawl pagination signals
│   └── forms.py                     # Preserve; out of agreed audit scope
├── analysis/                        # Existing
│   ├── diagnostics.py               # Preserve; refine taxonomy if needed
│   ├── indexability.py              # Validate
│   ├── canonicals.py                # Validate
│   ├── duplicates.py                # Extend exact/near/semantic tiers
│   ├── content_analysis.py          # Extend topic/keyword/freshness analysis
│   ├── internal_links.py            # Extend graph/orphan/click depth
│   ├── performance.py               # Validate lab vs field distinction
│   ├── accessibility.py             # Validate scope and axe integration
│   ├── security.py                  # Passive-only validation
│   ├── issue_engine.py              # NEW: canonical 310-check rule execution
│   ├── finding_normalizer.py        # NEW: issue/observation/diagnostic separation
│   ├── content_similarity.py        # NEW: paragraph and similarity orchestration
│   └── keyword_intelligence.py      # NEW: local on-page keyword/topic mapping
├── platforms/                       # NEW: generic + optional platform adapters
│   ├── __init__.py
│   ├── base.py
│   ├── detector.py
│   ├── generic.py
│   ├── wordpress.py
│   ├── woocommerce.py
│   └── shopify.py
├── domain/                          # NEW: canonical typed data contracts
│   ├── __init__.py
│   ├── common.py
│   ├── audit.py
│   ├── page.py
│   ├── link.py
│   ├── finding.py
│   ├── diagnostic.py
│   └── extraction.py
├── storage/                         # Existing + new persistence layer
│   ├── data_manager.py              # Keep compatibility; bridge then reassess
│   ├── excel_writer.py              # Preserve and validate
│   ├── sqlite_store.py              # NEW: SQLite connection/schema/transactions
│   ├── audit_archive.py             # NEW: audit folder/manifest lifecycle
│   ├── migrations/                  # NEW: versioned SQL migrations
│   │   └── 001_initial_schema.sql
│   └── repositories/                # NEW: paginated query/persistence layer
│       ├── __init__.py
│       ├── audits.py
│       ├── pages.py
│       ├── links.py
│       ├── resources.py
│       ├── findings.py
│       └── diagnostics.py
├── services/                        # NEW: application orchestration services
│   ├── __init__.py
│   ├── audit_service.py
│   ├── task_manager.py
│   ├── query_service.py
│   ├── search_service.py
│   └── export_service.py
├── api/                             # NEW: local FastAPI interface
│   ├── __init__.py
│   ├── app.py
│   ├── dependencies.py
│   ├── events.py                    # SSE progress stream
│   └── routes/
│       ├── __init__.py
│       ├── audits.py
│       ├── pages.py
│       ├── links.py
│       ├── resources.py
│       ├── findings.py
│       ├── diagnostics.py
│       ├── search.py
│       ├── exports.py
│       └── settings.py
├── reporting/                       # Existing + new
│   ├── charts.py                    # Preserve/extend data builders
│   ├── excel_report.py              # Modify to query canonical data
│   ├── html_report.py               # Legacy fallback during transition
│   ├── static_dashboard.py          # NEW: direct-open offline HTML snapshot
│   ├── templates/dashboard.html     # Keep until React parity; no immediate delete
│   ├── docx_report.py               # NEW
│   ├── pdf_report.py                # NEW
│   ├── zip_report.py                # NEW
│   └── export_manager.py            # NEW: consistent export orchestration
├── frontend/                        # NEW: React + TypeScript + Vite
│   ├── package.json
│   ├── package-lock.json
│   ├── vite.config.ts
│   ├── tsconfig.json
│   ├── index.html
│   └── src/
│       ├── main.tsx
│       ├── App.tsx
│       ├── app/providers.tsx
│       ├── app/router.tsx
│       ├── lib/api-client.ts
│       ├── lib/query-client.ts
│       ├── lib/utils.ts
│       ├── stores/ui-store.ts
│       ├── types/api.ts
│       ├── styles/globals.css
│       ├── components/layout/ (sidebar, header, breadcrumbs, shell)
│       ├── components/data-table/ (table, toolbar, pagination, columns)
│       ├── components/page-profile/ (tabs, content-reader, html-viewer)
│       ├── components/charts/ (recharts and echarts wrappers)
│       └── features/ (overview, crawl, pages, metadata, headings, canonicals,
│                      indexability, links, images, content, duplicates,
│                      keywords, sitemaps, robots, redirects, schema, javascript,
│                      mobile, performance, accessibility, security, international,
│                      publishing, ecommerce, navigation, media, resources,
│                      issues, diagnostics, exports, settings)
├── tests/                           # NEW: Python tests and fixtures
│   ├── conftest.py
│   ├── fixtures/
│   ├── unit/
│   ├── integration/
│   ├── api/
│   └── regression/
├── frontend/tests/                  # NEW: frontend component/e2e tests
├── scripts/
│   ├── setup.py                     # NEW: verify/setup local environment
│   └── launch.py                    # NEW: local app launcher/open browser
├── audits/                          # NEW runtime archive root; not source-controlled data
├── output/                          # Existing compatibility outputs; preserve samples
└── logs/                            # Existing runtime logs; preserve sample, rotate new logs
```

The `features/` directories above should be implemented as normal folders with `index.ts`/component files per screen. They are shown compactly here; the exact initial page file list is in `11_NEW_FILE_SPECIFICATIONS.md`.
