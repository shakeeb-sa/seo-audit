@echo off
setlocal EnableExtensions
title SEO Auditor - Project Setup

echo.
echo ============================================================
echo              SEO AUDITOR PROJECT SETUP
echo ============================================================
echo.

REM Create the project in the folder where this BAT file is run.
set "ROOT=%~dp0"
cd /d "%ROOT%"

echo Project location:
echo %ROOT%
echo.

REM Check for Python.
where py >nul 2>nul
if errorlevel 1 (
    echo ERROR: Python Launcher "py" was not found.
    echo Install Python 3.11 or newer from https://www.python.org/downloads/
    echo During installation, enable the Python Launcher and PATH options.
    pause
    exit /b 1
)

py -3 --version
if errorlevel 1 (
    echo ERROR: Python 3 could not be started.
    pause
    exit /b 1
)

echo.
echo [1/5] Creating project folders...

for %%D in (
    config
    cli
    crawler
    extraction
    analysis
    storage
    reporting
    reporting\templates
    utils
    output
    logs
) do (
    if not exist "%%D" mkdir "%%D"
)

echo [2/5] Creating Python module files...

call :CreatePy "audit.py" "Main command-line entry point for the SEO Auditor."
call :CreatePy "config\__init__.py" "Configuration package."
call :CreatePy "config\settings.py" "Validated application settings and crawl configuration."
call :CreatePy "config\defaults.py" "Default values for the SEO Auditor."

call :CreatePy "cli\__init__.py" "Command-line interface package."
call :CreatePy "cli\commands.py" "CLI commands and application workflow."
call :CreatePy "cli\arguments.py" "Command-line argument definitions."

call :CreatePy "crawler\__init__.py" "Crawler package."
call :CreatePy "crawler\discovery.py" "URL discovery from seeds, sitemaps, Shopify endpoints and links."
call :CreatePy "crawler\fetcher.py" "Asynchronous HTTP fetching, response capture and retries."
call :CreatePy "crawler\renderer.py" "Playwright browser rendering and rendered DOM capture."
call :CreatePy "crawler\scheduler.py" "Crawl queue, concurrency and scheduling controls."
call :CreatePy "crawler\robots.py" "robots.txt retrieval and crawl-permission handling."
call :CreatePy "crawler\url_manager.py" "URL normalization, scope checks and duplicate control."

call :CreatePy "extraction\__init__.py" "Extraction package."
call :CreatePy "extraction\page_data.py" "Core page-level data extraction."
call :CreatePy "extraction\metadata.py" "Title, meta and social metadata extraction."
call :CreatePy "extraction\headings.py" "H1 through H6 extraction and structure."
call :CreatePy "extraction\content.py" "Visible text, main content and content metrics."
call :CreatePy "extraction\links.py" "Internal and external link extraction."
call :CreatePy "extraction\images.py" "Image URLs, attributes and image metadata extraction."
call :CreatePy "extraction\resources.py" "CSS, JavaScript, fonts, media and other resource extraction."
call :CreatePy "extraction\schema.py" "JSON-LD, Microdata and RDFa extraction."
call :CreatePy "extraction\technical.py" "Canonical, robots and technical page signals."
call :CreatePy "extraction\hreflang.py" "Hreflang declarations and relationships."
call :CreatePy "extraction\pagination.py" "Pagination relationship extraction."
call :CreatePy "extraction\forms.py" "Form and interactive element extraction."
call :CreatePy "extraction\custom.py" "Configurable CSS, XPath, regex and custom extraction."

call :CreatePy "analysis\__init__.py" "SEO analysis package."
call :CreatePy "analysis\indexability.py" "Indexability and crawl-directive analysis."
call :CreatePy "analysis\duplicates.py" "Duplicate and near-duplicate analysis."
call :CreatePy "analysis\canonicals.py" "Canonical validation and relationship analysis."
call :CreatePy "analysis\internal_links.py" "Internal link graph and site architecture analysis."
call :CreatePy "analysis\content_analysis.py" "Content quality and similarity analysis."
call :CreatePy "analysis\performance.py" "Page and resource performance analysis."
call :CreatePy "analysis\accessibility.py" "Accessibility findings and issue details."
call :CreatePy "analysis\security.py" "Page and resource security analysis."
call :CreatePy "analysis\diagnostics.py" "Crawl, extraction and data-quality diagnostics."

call :CreatePy "storage\__init__.py" "Storage package."
call :CreatePy "storage\data_manager.py" "In-memory datasets and data relationships."
call :CreatePy "storage\excel_writer.py" "Excel workbook writing and partitioning."

call :CreatePy "reporting\__init__.py" "Reporting package."
call :CreatePy "reporting\excel_report.py" "Formatted Excel report generation."
call :CreatePy "reporting\html_report.py" "Local HTML dashboard generation."
call :CreatePy "reporting\charts.py" "Dashboard chart data and chart generation."

call :CreatePy "utils\__init__.py" "Shared utility package."
call :CreatePy "utils\normalization.py" "Shared URL and text normalization helpers."
call :CreatePy "utils\logging.py" "Application logging configuration."
call :CreatePy "utils\validators.py" "Shared input and data validation helpers."

echo.
echo [3/5] Creating configuration and documentation files...

if not exist "requirements.txt" (
    >"requirements.txt" echo httpx
    >>"requirements.txt" echo playwright
    >>"requirements.txt" echo playwright-stealth
    >>"requirements.txt" echo beautifulsoup4
    >>"requirements.txt" echo lxml
    >>"requirements.txt" echo pandas
    >>"requirements.txt" echo openpyxl
    >>"requirements.txt" echo networkx
    >>"requirements.txt" echo datasketch
    >>"requirements.txt" echo tqdm
    >>"requirements.txt" echo axe-playwright-python
    >>"requirements.txt" echo sslyze
    >>"requirements.txt" echo pydantic
    >>"requirements.txt" echo typer
    >>"requirements.txt" echo jinja2
    >>"requirements.txt" echo Pillow
    >>"requirements.txt" echo tldextract
    >>"requirements.txt" echo trafilatura
)

if not exist "pyproject.toml" (
    >"pyproject.toml" echo [project]
    >>"pyproject.toml" echo name = "seo-auditor"
    >>"pyproject.toml" echo version = "0.1.0"
    >>"pyproject.toml" echo description = "Modular command-line SEO auditing tool"
    >>"pyproject.toml" echo requires-python = ">=3.11"
)

if not exist ".gitignore" (
    >".gitignore" echo .venv/
    >>".gitignore" echo __pycache__/
    >>".gitignore" echo *.py[cod]
    >>".gitignore" echo output/*
    >>".gitignore" echo logs/*
    >>".gitignore" echo .env
)

if not exist ".env.example" (
    >".env.example" echo # Optional environment settings. Do not put secrets in source control.
)

if not exist "README.md" (
    >"README.md" echo # SEO Auditor
    >>"README.md" echo.
    >>"README.md" echo Standalone modular SEO auditing command-line project.
    >>"README.md" echo Run the application with: `python audit.py`
)

if not exist "reporting\templates\dashboard.html" (
    >"reporting\templates\dashboard.html" echo ^<!doctype html^>
    >>"reporting\templates\dashboard.html" echo ^<html lang="en"^>
    >>"reporting\templates\dashboard.html" echo ^<head^>^<meta charset="utf-8"^>^<title^>SEO Auditor^</title^>^</head^>
    >>"reporting\templates\dashboard.html" echo ^<body^>^<h1^>SEO Auditor Dashboard Template^</h1^>^</body^>
    >>"reporting\templates\dashboard.html" echo ^</html^>
)

echo.
echo [4/5] Creating Python virtual environment...

if not exist ".venv\Scripts\python.exe" (
    py -3 -m venv .venv
    if errorlevel 1 (
        echo ERROR: Could not create the virtual environment.
        pause
        exit /b 1
    )
) else (
    echo Existing .venv found; reusing it.
)

echo.
echo [5/5] Installing Python libraries...
".venv\Scripts\python.exe" -m pip install --upgrade pip
if errorlevel 1 (
    echo ERROR: Could not upgrade pip.
    pause
    exit /b 1
)

".venv\Scripts\python.exe" -m pip install -r requirements.txt
if errorlevel 1 (
    echo ERROR: One or more Python libraries failed to install.
    echo Review the error above. You can rerun this BAT file after fixing it.
    pause
    exit /b 1
)

echo.
echo Installing Playwright Chromium browser...
".venv\Scripts\python.exe" -m playwright install chromium
if errorlevel 1 (
    echo WARNING: Playwright Chromium installation did not complete.
    echo You can retry with: .venv\Scripts\python.exe -m playwright install chromium
)

echo.
echo ============================================================
echo                 PROJECT SETUP COMPLETE
echo ============================================================
echo.
echo Project folder: %ROOT%
echo Virtual environment: .venv
echo.
echo To activate the environment in CMD:
echo   .venv\Scripts\activate.bat
echo.
echo The Python files currently contain safe placeholders.
echo The application is NOT implemented yet.
echo.
echo Next step: we will implement the modules according to the
echo approved SEO Auditor Master Plan.
echo.
pause
exit /b 0

:CreatePy
if not exist "%~1" (
    >"%~1" echo """%~2"""
    >>"%~1" echo.
    >>"%~1" echo # Implementation will be added according to the project master plan.
) else (
    echo Keeping existing file: %~1
)
exit /b 0
