# Excel Reporting Specification

## 1. Goal
Excel is the selected persistent report format. Workbooks must be readable, filterable, navigable and suitable for practical SEO analysis—not merely raw DataFrame dumps.

## 2. Proposed workbook package
1. `01_Pages.xlsx`
   - Pages
   - Titles
   - Metadata
   - Headings
   - Content
2. `02_Links.xlsx`
   - Internal Links
   - External Links
   - Inbound Links
3. `03_Resources.xlsx`
   - Images
   - CSS
   - JavaScript
   - Fonts
   - Media
   - Other Resources
   - Page Resource Relationships
4. `04_Technical.xlsx`
   - Indexability
   - Canonicals
   - Robots
   - Hreflang
   - Pagination
   - Redirects
5. `05_Advanced.xlsx`
   - Structured Data
   - Forms
   - Accessibility
   - Performance
   - Security
   - Diagnostics
6. `06_Audit_Summary.xlsx`
   - Overview
   - Issues
   - Recommendations
   - Crawl Statistics

The exact sheet split may be adjusted to avoid oversized workbooks and duplicated data.

## 3. Formatting standards
- Freeze header row and, where useful, key identifier columns.
- Enable autofilters on all tabular sheets.
- Use clear, consistent headers and table styles.
- Set practical column widths and wrap long text.
- Use alternating row fills.
- Apply conditional formatting for severity and status.
- Make URL fields clickable hyperlinks.
- Use consistent date/time and numeric formats.
- Add legends for severity and status.
- Avoid merged cells in data tables.
- Keep summary/dashboard sheets separate from raw data sheets.
- Include crawl timestamp, target site and configuration summary.

## 4. Readability and navigation
- Use concise sheet names within Excel's naming limits.
- Keep column names understandable.
- Put important identifiers and URLs near the left.
- Group related columns logically.
- Avoid one enormous worksheet containing unrelated data.
- Include a README/Guide worksheet explaining each workbook and field groups.
- Include a data dictionary or field descriptions where practical.

## 5. Excel technical limits
Excel worksheets have a maximum of 1,048,576 rows and cells have a maximum text length of 32,767 characters. Excel is not a database and is not suitable for arbitrary binary content or unlimited raw HTML.

Therefore:
- Partition large datasets across numbered workbook parts or files.
- Never silently truncate a field.
- For values exceeding cell limits, store a reference to a companion text/HTML/JSON artifact and mark the export status.
- Do not embed image binaries in the workbook by default.
- Report row counts, omitted/partitioned data and export warnings.
- Use streaming/write-only techniques where appropriate to reduce memory pressure.

## 6. Data quality
Every workbook should distinguish:
- Observed value.
- Normalized value.
- Derived value.
- Missing value.
- Not applicable.
- Not attempted.
- Extraction error.
- Blocked or inaccessible.

## 7. Summary metrics
Include useful totals and issue counts such as:
- URLs discovered, crawled, successful, redirected, failed and skipped.
- HTML pages and non-HTML resources.
- Missing/duplicate titles and descriptions.
- H1 anomalies.
- Non-indexable pages and canonical problems.
- Broken links and images.
- Structured-data parse errors.
- Resource failures.
- Accessibility findings.
- Crawl errors and partial extractions.

Avoid presenting a metric as an error unless its rule and threshold are defined.
