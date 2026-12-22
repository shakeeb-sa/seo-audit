
# SEO Auditor

A standalone, modular, command-line SEO auditing application built with Python.

The objective is to develop a comprehensive website crawler and SEO auditing tool capable of collecting, extracting, analyzing and reporting extensive technical and on-page SEO information.

The project is designed to provide a practical alternative to Screaming Frog SEO Spider through extensive extraction capabilities, configurable crawling, detailed analysis and professional reporting.

**Project status:** Foundation and architecture setup. Core auditing functionality is not yet implemented.

---

## 1. Project Objectives

The SEO Auditor aims to:

- Discover and crawl website URLs.
- Extract comprehensive page-level SEO information.
- Support HTTP crawling and JavaScript-rendered pages.
- Collect internal and external links.
- Discover images and other page resources.
- Analyze metadata, headings and content.
- Evaluate indexability and canonical signals.
- Extract structured data.
- Analyze hreflang and pagination.
- Collect browser-observed resources.
- Analyze accessibility, performance and security.
- Identify technical SEO problems.
- Generate actionable recommendations.
- Preserve extracted datasets in Excel.
- Generate an interactive local HTML dashboard.

The initial development scope is the complete **Pages auditing system**.

---

## 2. Main Technology Stack

| Technology | Purpose |
|---|---|
| Python | Main programming language |
| HTTPX | Asynchronous HTTP crawling |
| Playwright | Browser rendering and JavaScript extraction |
| BeautifulSoup | HTML parsing |
| lxml | HTML and XML processing |
| Pandas | Data processing |
| OpenPyXL | Excel reporting |
| NetworkX | Internal link graph analysis |
| Datasketch | Near-duplicate detection |
| Pydantic | Configuration and data validation |
| Typer | Command-line interface |
| Jinja2 | HTML dashboard templates |
| Trafilatura | Main content extraction |
| Pillow | Image inspection |
| tldextract | Domain classification |
| axe-playwright-python | Accessibility analysis |
| SSLyze | TLS analysis |

The approved dependencies are maintained in `requirements.txt`.

---

## 3. Project Architecture

The application uses a modular architecture.

```text
seo-auditor/
│
├── audit.py
├── requirements.txt
├── pyproject.toml
├── README.md
├── .env.example
├── .gitignore
│
├── config/
├── cli/
├── crawler/
├── extraction/
├── analysis/
├── storage/
├── reporting/
│   └── templates/
│
├── utils/
├── output/
└── logs/
```

### Module responsibilities

| Directory | Responsibility |
|---|---|
| config | Application settings and defaults |
| cli | Command-line interface |
| crawler | URL discovery, HTTP requests and browser rendering |
| extraction | Page, link, image and resource extraction |
| analysis | SEO validation, diagnostics and findings |
| storage | Dataset management and Excel writing |
| reporting | Excel reports and HTML dashboard |
| utils | Shared utilities and validation |
| output | Generated reports and crawl data |
| logs | Application logs |

See the project Master Plan for the complete folder and file specification.

---

## 4. Installation

### Requirements

- Windows 11 or another supported operating system.
- Python 3.11 or newer.
- Internet access for package installation.
- Playwright Chromium browser.

### Windows setup

The project setup script creates the project structure and virtual environment.

If the environment has already been created, open PowerShell in the project directory.

Activate the virtual environment:

```powershell
.\.venv\Scripts\Activate.ps1
```

Install Python dependencies:

```powershell
python -m pip install -r requirements.txt
```

Install Playwright Chromium:

```powershell
python -m playwright install chromium
```

Alternatively, execute these commands using the virtual environment's Python directly:

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

```powershell
.\.venv\Scripts\python.exe -m playwright install chromium
```

---

## 5. Running the Application

The intended main execution command is:

```bash
python audit.py
```

The planned command-line interface will support operations such as:

### Start a website crawl

```bash
python audit.py crawl https://example.com
```

### Configure maximum URLs

```bash
python audit.py crawl https://example.com --max-urls 5000
```

### Enable JavaScript rendering

```bash
python audit.py crawl https://example.com --render javascript
```

### Generate reports from existing crawl data

```bash
python audit.py report --input output/
```

**Implementation note:** These are planned CLI commands. They will become available as the corresponding modules are implemented. They are not yet functional.

---

## 6. Crawling Capabilities

The planned crawler will support:

- Seed URL discovery.
- robots.txt processing.
- XML sitemap discovery.
- Sitemap index traversal.
- Internal link discovery.
- Shopify-specific discovery where applicable.
- URL normalization.
- Domain and subdomain scope controls.
- Configurable crawl depth.
- Configurable URL limits.
- HTTP redirects and redirect chains.
- Retry and timeout handling.
- Asynchronous crawling.
- Configurable concurrency.
- Browser-rendered extraction.
- Resource discovery.
- Crawl diagnostics.

Crawl limits and safeguards will be configurable.

The crawler will respect robots.txt by default and will not bypass authentication, CAPTCHA or other access controls.

---

## 7. Page Extraction Capabilities

The planned Pages system includes:

| Category | Extraction |
|---|---|
| URL | URL structure, parameters and normalization |
| HTTP | Status, headers, redirects and response size |
| Titles | All title elements, length and duplicates |
| Metadata | Meta tags, descriptions and social metadata |
| Headings | H1–H6, hierarchy and duplicates |
| Content | Visible text, main content and content metrics |
| Indexability | Robots directives and crawl permissions |
| Canonicals | Canonical URLs and target validation |
| Links | Internal and external links |
| Images | Image URLs, alt, dimensions and attributes |
| Structured data | JSON-LD, Microdata and RDFa |
| Hreflang | Language declarations and relationships |
| Pagination | Pagination relationships |
| JavaScript | Source HTML and rendered DOM comparison |
| Resources | CSS, JS, fonts, images and other requests |
| Forms | Forms, controls and labels |
| Accessibility | Automated accessibility findings |
| Performance | Navigation timing and available Web Vitals |
| Security | Headers, cookies and mixed content |
| Custom extraction | CSS, XPath, regex and attributes |

Extraction and analysis will remain separate responsibilities.

---

## 8. Data Storage and Reporting

### Excel reporting

Excel is the selected persistent reporting format.

The planned report package includes:

- Pages workbook.
- Links workbook.
- Resources workbook.
- Technical workbook.
- Advanced analysis workbook.
- Audit summary workbook.

Reports will include:

- Readable column widths.
- Frozen headers.
- Automatic filters.
- Conditional formatting.
- Clickable URLs.
- Severity indicators.
- Summary metrics.
- Recommendations.
- Data dictionaries.

Large datasets will be partitioned where necessary.

Excel row and cell limits will be handled transparently. Data must never be silently discarded or truncated.

### HTML dashboard

A local interactive HTML dashboard will provide:

- Crawl overview.
- Page-level details.
- Link analysis.
- Resource analysis.
- SEO issue summaries.
- Severity filtering.
- Search and sorting.
- Diagnostics.
- Charts and visual summaries.

The dashboard will be generated locally and designed to open in a browser without requiring a hosted server.

---

## 9. Configuration

Optional environment settings are documented in:

```text
.env.example
```

The eventual application configuration will be managed through:

```text
config/defaults.py
config/settings.py
```

Configuration will cover:

- Crawl identity.
- HTTP timeouts.
- Concurrency.
- Per-host delays.
- Response size limits.
- Robots policy.
- Browser rendering.
- Output directories.
- Resource collection.
- Diagnostics.

The `.env.example` file is a reference template. Environment-variable loading will be implemented in the configuration module.

---

## 10. Development Methodology

Development follows:

```text
Master Plan
     |
     v
Feature Specification
     |
     v
Architecture
     |
     v
File-by-File Execution Plan
     |
     v
Module Implementation
     |
     v
Integration
     |
     v
Real Website Crawling
     |
     v
Excel and HTML Validation
     |
     v
Screaming Frog Benchmark
```

### File-by-file implementation

The project contains 55 tracked implementation files.

We will:

1. Follow the approved execution order.
2. Implement one file at a time.
3. Preserve existing functionality where appropriate.
4. Handle questions and errors before proceeding.
5. Verify integration with completed modules.
6. Update the execution progress ledger.
7. Continue until the final `audit.py` integration.

There will be no separate test files or formal test suite. Validation will be performed through direct application runs and inspection of real crawl results.

---

## 11. Screaming Frog Benchmark

The project will be benchmarked against Screaming Frog SEO Spider.

Comparison areas include:

- URL discovery.
- Extraction coverage.
- HTTP accuracy.
- Metadata accuracy.
- Heading extraction.
- Link discovery.
- Image extraction.
- Structured data.
- JavaScript rendering.
- Resource collection.
- Indexability.
- Canonical validation.
- Reporting quality.
- Crawl performance.

We will compare equivalent crawl conditions and investigate discrepancies.

Any claim of superiority must be supported by actual benchmark results.

---

## 12. Important Project Documents

The following documents define the approved engineering requirements:

| Document | Purpose |
|---|---|
| `00_MASTER_PLAN.md` | Central engineering blueprint |
| `01_PROJECT_OBJECTIVES.md` | Project goals and scope |
| `02_FEATURE_SPECIFICATION.md` | Feature inventory |
| `03_PROJECT_ARCHITECTURE.md` | Folder and module architecture |
| `04_DATA_EXTRACTION_SPEC.md` | Extraction fields and data model |
| `05_PYTHON_LIBRARIES.md` | Dependency decisions |
| `06_CRAWLING_STRATEGY.md` | Crawling methodology |
| `07_EXCEL_REPORTING.md` | Excel specifications |
| `08_HTML_DASHBOARD.md` | Dashboard specifications |
| `09_EDGE_CASES.md` | Failure handling |
| `10_TESTING_AND_VALIDATION.md` | Direct-run validation strategy |
| `11_SCREAMING_FROG_BENCHMARK.md` | Benchmark methodology |
| `12_IMPLEMENTATION_ROADMAP.md` | Development stages |
| `13_FILE_BY_FILE_EXECUTION_PLAN.md` | Exact coding sequence and progress tracking |

---

## 13. Development Status

**Current stage:** Project foundation and architecture setup.

**Initial scope:** Complete Pages extraction and auditing.

**Persistent reporting:** Excel.

**Additional reporting:** Local HTML dashboard.

**Application entry point:** `audit.py`.

**Implementation tracking:** `13_FILE_BY_FILE_EXECUTION_PLAN.md`.

**Current implementation status:** Core auditing functionality has not yet been implemented.

---

## 14. Project Development Principles

- Modular, maintainable Python code.
- Comprehensive practical data extraction.
- Configurable crawling safeguards.
- No silent data loss.
- Accurate and transparent SEO findings.
- Clear separation of extraction and analysis.
- Professional reporting.
- Responsible crawling behavior.
- One main application entry point.
- File-by-file development with documented progress.

---

**SEO Auditor — Building a comprehensive, transparent and practical technical SEO auditing tool.**
