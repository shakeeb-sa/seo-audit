# SEO Auditor — File-by-File Execution Plan

**Document:** `13_FILE_BY_FILE_EXECUTION_PLAN.md`  
**Version:** 1.0  
**Status:** Ready for implementation  
**Scope:** Complete Pages extraction and auditing system  
**Rule:** One file at a time, in the exact order below.

---

## 1. Purpose

The Master Plan defines what we are building. This document defines the exact coding order, each file's responsibility, dependencies, completion criteria, troubleshooting process and current progress. It is the operational checklist for every coding session.

## 2. Agreed decisions

- Build a new standalone project. Keep the original uploaded `audit.py` unchanged as a reference.
- Run the application through one entry point: `python audit.py`.
- Use a modular Python architecture.
- Initial scope is the complete Pages extraction and auditing system.
- Excel is the persistent report/storage format.
- Generate Excel workbooks and a local HTML dashboard.
- Do not create separate test files, a test directory or a formal test suite. Validate through direct real-world command runs and inspection of outputs.
- Preserve useful existing capabilities unless deliberately improved or retired with an explanation.
- Separate extraction from analysis and recommendations.
- Avoid arbitrary sampling by default. Make crawl limits, timeouts, concurrency, rendering and resource limits configurable.
- Respect robots.txt by default. Do not bypass authentication, CAPTCHA, WAF controls or other access restrictions.
- Never silently discard, truncate or mislabel data. Report limitations and use companion artifacts when Excel cannot represent a value.
- Ask before making a material scope or architecture change.

## 3. How every coding session must work

### 3.1 One file at a time

For each file:
1. State the exact path and its responsibility.
2. Explain dependencies and expected inputs/outputs.
3. Review relevant Master Plan requirements and current project files.
4. Implement the complete agreed responsibility, not a placeholder.
5. Check imports, interfaces, error handling and compatibility.
6. Provide the complete replacement file or a verified file artifact.
7. Give the exact location and any Windows command needed.
8. Wait for the user to run it or review the result.
9. Resolve questions or errors before advancing.
10. Once accepted, mark it DONE in the ledger at the end of this document.
11. Only then proceed to the next file.

Do not skip, reorder or mark a file complete merely because code was drafted. A file is complete when implemented, integrated and accepted after the relevant run or review.

### 3.2 Questions and discussion

The user may ask questions at any time. Pause the sequence, answer clearly, explain trade-offs, and resume at the same active file. Questions do not advance the file counter. Do not change an agreed decision without approval.

### 3.3 Error and troubleshooting protocol

When an error occurs:
1. Obtain the full traceback and exact command if not already available.
2. Identify the file, line, stage and likely cause.
3. Determine whether the cause is code, environment, dependency, configuration, network, website behavior or permissions.
4. Make the smallest safe correction that addresses the root cause.
5. Provide the complete corrected file, not an ambiguous snippet.
6. Give the exact Windows CMD or PowerShell command to rerun.
7. Wait for the result and confirm the fix.
8. Update the ledger only after the fix is verified or its unresolved status is clearly recorded.

Do not guess that an error is fixed. Avoid unrelated refactoring during troubleshooting. If an earlier completed file must change, mark it REOPENED, record why, fix it, re-verify it and then mark it DONE again.

### 3.4 Windows environment

- User environment: Windows 11.
- Virtual environment: `.venv`.
- Interpreter path: `.venv\Scripts\python.exe`.
- After activating the environment, the normal run command is `python audit.py`.
- Clearly label PowerShell-specific commands; otherwise provide Windows CMD-compatible commands.
- The user should not need to run individual modules manually.

## 4. Definition of DONE

A file is DONE only when:
- Its agreed responsibility is implemented.
- Public functions/classes and inputs/outputs are clear.
- Imports resolve to real modules and valid names.
- Expected errors are handled and useful diagnostics are produced.
- It does not duplicate another module's responsibility.
- Raw observations remain distinct from derived analysis.
- It integrates with completed files.
- The user has run the relevant command or explicitly accepted why a direct run is not yet possible.

A docstring-only placeholder, empty function, `pass` or unimplemented TODO is not DONE.

## 5. Exact implementation order

The setup BAT created placeholder files. The sequence below includes those existing project files so nothing is overlooked. The final number of tracked files is **55**.

### Phase 0 — Project foundation and package files

| ID | File | Responsibility |
|---|---|---|
| F001 | `requirements.txt` | Approve and declare compatible runtime dependencies. |
| F002 | `pyproject.toml` | Project metadata and Python compatibility. |
| F003 | `.gitignore` | Exclude virtual environment, logs, generated output and secrets. |
| F004 | `.env.example` | Document optional environment variables without real secrets. |
| F005 | `README.md` | Setup, usage, configuration and troubleshooting. |
| F006 | `config/__init__.py` | Configuration package marker. |
| F007 | `cli/__init__.py` | CLI package marker. |
| F008 | `crawler/__init__.py` | Crawler package marker. |
| F009 | `extraction/__init__.py` | Extraction package marker. |
| F010 | `analysis/__init__.py` | Analysis package marker. |
| F011 | `storage/__init__.py` | Storage package marker. |
| F012 | `reporting/__init__.py` | Reporting package marker. |
| F013 | `utils/__init__.py` | Utilities package marker. |

**Exit condition:** Dependencies and project metadata are valid, package imports work, and setup documentation is accurate. No test suite is created.

### Phase 1 — Configuration and shared utilities

| ID | File | Responsibility |
|---|---|---|
| F014 | `config/defaults.py` | Defaults for crawl scope, timeouts, concurrency, rendering and output. |
| F015 | `config/settings.py` | Load, validate and expose effective settings and CLI overrides. |
| F016 | `utils/logging.py` | Console/file logging, levels and consistent formatting. |
| F017 | `utils/validators.py` | Validate URLs, settings, paths and common inputs. |
| F018 | `utils/normalization.py` | Shared URL, host, text and value normalization. |

**Exit condition:** Settings load and validate; shared helpers have stable interfaces.

### Phase 2 — Data management and crawl foundations

| ID | File | Responsibility |
|---|---|---|
| F019 | `storage/data_manager.py` | In-memory datasets, stable IDs, relationships and export-ready records. |
| F020 | `crawler/url_manager.py` | URL normalization, scope, include/exclude rules, deduplication and crawl traps. |
| F021 | `crawler/robots.py` | Retrieve/parse robots.txt and report permission decisions. |
| F022 | `crawler/discovery.py` | Discover seed, sitemap, internal-link and supported Shopify URLs. |
| F023 | `crawler/fetcher.py` | Async HTTP fetching, response capture, redirects, retries and diagnostics. |
| F024 | `crawler/scheduler.py` | Queue, depth, concurrency, per-host rate limits and crawl lifecycle. |
| F025 | `crawler/renderer.py` | Playwright lifecycle, rendered DOM, browser errors and observed requests. |

**Exit condition:** The system discovers, normalizes, schedules and fetches pages, with optional browser rendering and crawl diagnostics.

### Phase 3 — Page extraction

| ID | File | Responsibility |
|---|---|---|
| F026 | `extraction/technical.py` | HTTP/page signals, canonical declarations, robots directives and technical attributes. |
| F027 | `extraction/metadata.py` | All title, meta, Open Graph and Twitter metadata occurrences. |
| F028 | `extraction/headings.py` | Every H1–H6 in document order, including empty and duplicate headings. |
| F029 | `extraction/content.py` | Visible/main content and descriptive content metrics. |
| F030 | `extraction/links.py` | Every link occurrence, anchor, rel/target attributes and placement. |
| F031 | `extraction/images.py` | Image references, alt, dimensions, srcset and available file metadata. |
| F032 | `extraction/resources.py` | Browser-observed and HTML-referenced resources and page-resource relationships. |
| F033 | `extraction/schema.py` | JSON-LD, Microdata and RDFa, raw markup and parse diagnostics. |
| F034 | `extraction/hreflang.py` | HTML/HTTP hreflang declarations and relationships. |
| F035 | `extraction/pagination.py` | Pagination declarations and destination relationships. |
| F036 | `extraction/forms.py` | Forms, controls, labels, actions and interactive details; never auto-submit. |
| F037 | `extraction/custom.py` | Configurable CSS selector, XPath, regex and attribute extraction. |
| F038 | `extraction/page_data.py` | Coordinate extraction and assemble canonical page records. |

**Exit condition:** Fetched pages produce structured page, metadata, heading, content, link, image, resource and technical datasets. Source and rendered data remain distinguishable.

### Phase 4 — SEO analysis and diagnostics

| ID | File | Responsibility |
|---|---|---|
| F039 | `analysis/diagnostics.py` | Crawl/extraction errors, partial results, blocked items and data-quality events. |
| F040 | `analysis/indexability.py` | Evidence-backed indexability from status, robots.txt and directives. |
| F041 | `analysis/canonicals.py` | Canonical presence, multiplicity, target status, redirects and conflicts. |
| F042 | `analysis/duplicates.py` | Duplicate URLs, titles/descriptions and exact/near-duplicate content. |
| F043 | `analysis/content_analysis.py` | Content length, readability, similarity and configured indicators. |
| F044 | `analysis/internal_links.py` | Link graph, depth, inbound/outbound relationships, orphan candidates and PageRank-style metrics. |
| F045 | `analysis/performance.py` | Available navigation/resource timing and valid lab metrics with limitations labelled. |
| F046 | `analysis/accessibility.py` | Configured axe checks and detailed violation/node records. |
| F047 | `analysis/security.py` | Security headers, cookie attributes and mixed/insecure resources. |

**Exit condition:** Extracted data produces evidence-backed findings. Raw observations are not overwritten by scores or recommendations.

### Phase 5 — Excel storage and reporting

| ID | File | Responsibility |
|---|---|---|
| F048 | `storage/excel_writer.py` | Write datasets, partition large outputs and report Excel-limit handling. |
| F049 | `reporting/charts.py` | Prepare chart and summary data. |
| F050 | `reporting/excel_report.py` | Formatted workbooks, filters, frozen panes, widths, hyperlinks and severity formatting. |

**Exit condition:** Organized Excel workbooks are generated. Row/cell limits and export warnings are handled transparently.

### Phase 6 — HTML dashboard

| ID | File | Responsibility |
|---|---|---|
| F051 | `reporting/templates/dashboard.html` | Main local dashboard template. |
| F052 | `reporting/html_report.py` | Generate summary, pages, links, resources, issues and diagnostics views. |

**Exit condition:** Dashboard opens locally, matches Excel totals and safely treats crawled content as untrusted data.

### Phase 7 — CLI and final integration

| ID | File | Responsibility |
|---|---|---|
| F053 | `cli/arguments.py` | Define CLI commands, options, defaults and help. |
| F054 | `cli/commands.py` | Connect configuration, discovery, crawl, extraction, analysis and reporting. |
| F055 | `audit.py` | Final entry point, workflow orchestration, shutdown/error handling and one-command execution. |

**Final file:** `audit.py` receives final end-to-end integration last. A minimal bootstrap may be added earlier only if needed to keep the project runnable; final integration remains the last implementation step.

**Final exit condition:** `python audit.py` completes a real crawl and produces Excel workbooks, the HTML dashboard and diagnostics.

## 6. Dependency and integration rules

```text
audit.py
  └── cli/
       ├── config/
       ├── crawler/
       │    ├── utils/
       │    └── extraction/
       ├── extraction/
       │    ├── utils/
       │    └── storage/data_manager.py
       ├── analysis/
       │    ├── extraction datasets
       │    └── storage/data_manager.py
       └── reporting/
            ├── storage/
            └── analysis findings
```

- Lower-level modules must not import top-level `audit.py`.
- Extraction modules do not generate Excel.
- Analysis modules do not independently crawl pages.
- Reporting consumes normalized datasets; it does not re-scrape websites.
- `data_manager.py` owns shared dataset handling and stable relationships.
- Avoid circular imports. Pass settings and data through explicit interfaces.
- HTTP and browser client lifecycle belongs to the crawler/orchestration layer.

## 7. Handling changes and interruptions

- **Question:** Pause, answer, resume at the same file. Do not advance the tracker.
- **Error:** Follow Section 3.3; request full traceback/command, diagnose, correct the complete file and verify.
- **Earlier file needs change:** Mark REOPENED, record reason, fix, verify and mark DONE again.
- **New feature request:** Decide whether it belongs in Pages scope; update this plan and dependencies before inserting it into the sequence.
- **Dependency issue:** Check active venv, Python version, compatibility and exact pip error. Do not randomly swap packages.
- **Session ends mid-file:** Leave it IN PROGRESS and write the exact next action in the ledger.

## 8. Status definitions

- **NOT STARTED** — no implementation work has begun.
- **IN PROGRESS** — currently being implemented.
- **BLOCKED** — cannot proceed until a named issue is resolved.
- **REOPENED** — previously completed but must change.
- **DONE** — implemented, integrated and accepted.
- **DEFERRED** — deliberately postponed with a recorded reason.

## 9. End-of-session handoff

At the end of every coding session, update the ledger at the end of this document and report:
1. Last file completed.
2. Current active file.
3. Exact next file.
4. Reopened/blocked files and reasons.
5. Pending questions or decisions.
6. Exact command the user should run next, if needed.

At the next session, resume from the latest ledger. Do not restart or infer progress from memory alone.

---

# 10. Live Progress Ledger — update after every file

**Initial setup state:** The setup BAT created the project tree and placeholder files. No application functionality has yet been implemented or accepted.

**Completed implementation files:** None.  
**Current phase:** Phase 0 — Project foundation and package files.  
**Current active file:** `requirements.txt` (F001).  
**Next file:** `requirements.txt` (F001).

## 10.1 File-by-file status graph

Legend: `[ ]` Not started · `[~]` In progress · `[x]` Done · `[!]` Blocked · `[R]` Reopened · `[-]` Deferred

### Phase 0 — Project foundation and package files
- [ ] F001 `requirements.txt`
- [ ] F002 `pyproject.toml`
- [ ] F003 `.gitignore`
- [ ] F004 `.env.example`
- [ ] F005 `README.md`
- [ ] F006 `config/__init__.py`
- [ ] F007 `cli/__init__.py`
- [ ] F008 `crawler/__init__.py`
- [ ] F009 `extraction/__init__.py`
- [ ] F010 `analysis/__init__.py`
- [ ] F011 `storage/__init__.py`
- [ ] F012 `reporting/__init__.py`
- [ ] F013 `utils/__init__.py`

### Phase 1 — Configuration and shared utilities
- [ ] F014 `config/defaults.py`
- [ ] F015 `config/settings.py`
- [ ] F016 `utils/logging.py`
- [ ] F017 `utils/validators.py`
- [ ] F018 `utils/normalization.py`

### Phase 2 — Data management and crawl foundations
- [ ] F019 `storage/data_manager.py`
- [ ] F020 `crawler/url_manager.py`
- [ ] F021 `crawler/robots.py`
- [ ] F022 `crawler/discovery.py`
- [ ] F023 `crawler/fetcher.py`
- [ ] F024 `crawler/scheduler.py`
- [ ] F025 `crawler/renderer.py`

### Phase 3 — Page extraction
- [ ] F026 `extraction/technical.py`
- [ ] F027 `extraction/metadata.py`
- [ ] F028 `extraction/headings.py`
- [ ] F029 `extraction/content.py`
- [ ] F030 `extraction/links.py`
- [ ] F031 `extraction/images.py`
- [ ] F032 `extraction/resources.py`
- [ ] F033 `extraction/schema.py`
- [ ] F034 `extraction/hreflang.py`
- [ ] F035 `extraction/pagination.py`
- [ ] F036 `extraction/forms.py`
- [ ] F037 `extraction/custom.py`
- [ ] F038 `extraction/page_data.py`

### Phase 4 — SEO analysis and diagnostics
- [ ] F039 `analysis/diagnostics.py`
- [ ] F040 `analysis/indexability.py`
- [ ] F041 `analysis/canonicals.py`
- [ ] F042 `analysis/duplicates.py`
- [ ] F043 `analysis/content_analysis.py`
- [ ] F044 `analysis/internal_links.py`
- [ ] F045 `analysis/performance.py`
- [ ] F046 `analysis/accessibility.py`
- [ ] F047 `analysis/security.py`

### Phase 5 — Excel storage and reporting
- [ ] F048 `storage/excel_writer.py`
- [ ] F049 `reporting/charts.py`
- [ ] F050 `reporting/excel_report.py`

### Phase 6 — HTML dashboard
- [ ] F051 `reporting/templates/dashboard.html`
- [ ] F052 `reporting/html_report.py`

### Phase 7 — CLI and final integration
- [ ] F053 `cli/arguments.py`
- [ ] F054 `cli/commands.py`
- [ ] F055 `audit.py`

## 10.2 Completion summary

| Metric | Count |
|---|---:|
| Total tracked files | 55 |
| Done | 0 |
| In progress | 0 |
| Blocked | 0 |
| Reopened | 0 |
| Deferred | 0 |
| Not started | 55 |

## 10.3 Session log

| Session | Files completed | Notes / unresolved issues |
|---|---|---|
| Initial setup | Project placeholders created by BAT only | Functional implementation has not started. |

**Mandatory update after each accepted file:** Change its checkbox/status, update the completion summary, add a session-log note when useful, and set the exact next file. Keep this ledger at the end of this document so the next session can resume without ambiguity.
