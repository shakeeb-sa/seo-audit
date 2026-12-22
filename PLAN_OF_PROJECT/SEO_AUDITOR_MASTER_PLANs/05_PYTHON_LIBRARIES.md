# Python Libraries and Technology Decisions

## 1. Existing libraries to retain where useful
| Library | Role | Reason |
|---|---|---|
| Playwright | Browser automation/rendering | Captures rendered DOM and browser requests |
| httpx | HTTP client | Async requests, connection pooling and timeouts |
| BeautifulSoup | HTML parsing | Familiar, tolerant extraction |
| lxml | HTML/XML parser | Efficient parsing and sitemap/XML support |
| pandas | Tabular data processing | DataFrame transformation and Excel integration |
| openpyxl | Excel writing/formatting | Workbook styling, filters, widths and hyperlinks |
| NetworkX | Link graph | PageRank, graph relationships and depth analysis |
| datasketch | Similarity | MinHash near-duplicate detection |
| tqdm | CLI progress | Crawl progress visibility |
| axe-playwright-python | Accessibility | Automated axe checks where compatible |
| sslyze | TLS analysis | Domain-level TLS checks if retained in the Pages support tooling |

## 2. Proposed additions
| Library | Role | Reason |
|---|---|---|
| Pydantic | Settings/data validation | Validated configuration and structured records |
| Typer | CLI | Clear commands, options and help output |
| Jinja2 | HTML templates | Maintainable dashboard rendering |
| Pillow | Image inspection | Image dimensions and format when bytes are available |
| tldextract | Domain parsing | More reliable host/domain classification |
| Trafilatura | Main-content extraction | Main text extraction support |
| pytest | Not planned | User explicitly does not want separate test files or a test suite |

## 3. Evaluate before adding
- `selectolax`: benchmark fast HTML parsing against BeautifulSoup/lxml before adopting.
- Additional readability/language libraries: add only if the metric is useful, maintained and its output can be explained.
- Lighthouse or Web Vitals tooling: select a compatible measurement approach and distinguish lab from field metrics.
- Schema validators: choose based on desired validation scope and licensing/maintenance.

## 4. Dependency principles
- Keep the dependency list as small as practical.
- Pin or constrain versions for reproducibility.
- Verify Python and Playwright compatibility.
- Avoid two libraries doing the same job without a measured reason.
- Do not add dependencies solely to increase the package count.
- Document optional dependencies separately where possible.

## 5. Installation
The eventual project should provide one clear installation procedure in README. Browser binaries required by Playwright must be installed explicitly. The application should check for missing optional dependencies and explain how to install them.

## 6. Excel-only storage implications
The chosen persistent storage is Excel. Do not make SQLite a mandatory dependency in the initial version. Use in-memory structured datasets during a crawl and write them to appropriately partitioned workbooks. For exceptionally large or binary/raw artifacts, use clearly documented companion files only when needed to avoid Excel's hard limits.
