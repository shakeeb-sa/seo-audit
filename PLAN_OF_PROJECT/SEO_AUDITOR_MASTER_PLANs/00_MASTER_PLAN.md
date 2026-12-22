# SEO Auditor — Master Plan
**Version:** 1.0  
**Status:** Approved planning baseline; implementation has not started.

## 1. Purpose
Build a standalone, command-line SEO auditing tool that aims to replace the need for Screaming Frog in the intended workflow. The initial delivery is focused exclusively on a comprehensive **Pages** crawl, extraction, analysis, and reporting system.

The tool should collect as much useful and technically accessible page data as practical, retain useful raw extraction results, explain crawl and extraction limitations, and produce readable reports.

## 2. Decisions already agreed
- Create a new, independent project from scratch.
- Keep the existing uploaded `audit.py` unchanged as a reference for useful existing functionality.
- Run the complete application through one entry point: `python audit.py`.
- Use a modular Python project rather than one large script.
- Initial scope: the complete Pages extraction and auditing system.
- Persistent report output: Excel workbooks.
- User-facing reporting: Excel plus a local HTML dashboard.
- No separate test files or test suite are required by the user. Validate through direct real-world command runs and fix issues based on observed results.
- Avoid arbitrary sampling restrictions. Make crawl limits, resource limits, concurrency, timeouts and rendering choices configurable.
- Preserve useful existing capabilities rather than silently dropping them.
- Separate data extraction from SEO analysis.
- Do not silently truncate or discard data. Where a target format cannot represent all data, report the limitation and preserve it in an appropriate output representation.

## 3. Project objective
For each discovered page, the system should:
1. Discover and normalize URLs.
2. Fetch HTTP responses and optionally render pages in Chromium.
3. Capture source HTML and rendered-page information where practical.
4. Extract page metadata, content, headings, links, images, structured data and other page properties.
5. Discover resources requested by each page.
6. Analyze extracted information for technical and on-page SEO issues.
7. Preserve page-level data and findings in organized Excel workbooks.
8. Generate a local HTML dashboard.
9. Record failures, partial extraction and crawl boundaries clearly.

## 4. Core engineering principles
- **Coverage:** broad extraction across every crawled page; configurable safeguards rather than hidden caps.
- **Accuracy:** distinguish observed facts from inferred or estimated metrics.
- **Traceability:** retain source URL, final URL, extraction method and relevant diagnostics.
- **Separation of concerns:** crawler, extraction, analysis, storage and reporting are independent layers.
- **Transparency:** blocked, skipped, failed and partially extracted items must be visible.
- **Resilience:** timeouts, retries, rate limits and interruptions should not corrupt completed results.
- **Usability:** reports must be readable, filterable and actionable.
- **Responsible crawling:** respect robots.txt by default, use sensible rate limits, and do not attempt to bypass authentication, CAPTCHAs or access controls.

## 5. Scope boundaries
### In scope for the initial release
The Pages system and the supporting functionality it needs: URL discovery, HTTP/browser crawling, page extraction, resource discovery, page-level SEO analysis, Excel output, HTML dashboard and diagnostics.

### Not a commitment for the initial release
A complete replacement for every Screaming Frog feature, enterprise log-file analysis, backlink analysis, rank tracking, Google Search Console integration, scheduled cloud crawling or every specialized audit type. These can be considered later as separate scope decisions.

## 6. Definition of done
The initial Pages release is ready when:
- It runs from `python audit.py`.
- It can crawl a user-specified site within configurable boundaries.
- It extracts the agreed page fields and page-associated resources.
- It distinguishes missing values from extraction failures.
- It produces organized Excel output and a usable local HTML dashboard.
- Large or unsupported values are handled transparently, not silently lost.
- A real crawl can be run, inspected and refined without requiring the user to run individual modules.
- The existing reference script's useful capabilities have been reviewed for retention or intentional replacement.

## 7. Document map
- `01_PROJECT_OBJECTIVES.md` — goals, scope and success criteria.
- `02_FEATURE_SPECIFICATION.md` — existing capabilities and planned feature inventory.
- `03_PROJECT_ARCHITECTURE.md` — proposed folder structure and module responsibilities.
- `04_DATA_EXTRACTION_SPEC.md` — data model and extraction-field conventions.
- `05_PYTHON_LIBRARIES.md` — proposed dependencies and rationale.
- `06_CRAWLING_STRATEGY.md` — discovery, fetching, rendering and crawl controls.
- `07_EXCEL_REPORTING.md` — workbook design and Excel constraints.
- `08_HTML_DASHBOARD.md` — dashboard behavior and presentation.
- `09_EDGE_CASES.md` — failure modes and handling requirements.
- `10_TESTING_AND_VALIDATION.md` — validation approach using direct runs, not a separate test suite.
- `11_SCREAMING_FROG_BENCHMARK.md` — fair comparison method.
- `12_IMPLEMENTATION_ROADMAP.md` — execution order and deliverables.

## 8. Change control
This package is the planning baseline. If a decision changes, update the relevant document and this master plan. Do not silently change the storage choice, initial scope, execution model or no-test-suite preference.
