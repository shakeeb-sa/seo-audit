# Validation Strategy (No Separate Test Suite)

## 1. User preference
The user will run the application directly and does not want separate test files or a formal test suite. Do not create a `tests/` directory or require the user to run test commands.

## 2. Validation approach
Validate the implementation through direct command-line runs against real websites and inspect the generated Excel and HTML outputs. Fix issues based on observed failures and repeat the relevant crawl.

## 3. Practical validation sequence
For each major implementation milestone:
1. Run the relevant command through the main entry point.
2. Confirm the process starts and configuration is loaded.
3. Inspect console output and logs.
4. Inspect generated workbook sheets and row counts.
5. Open the HTML dashboard.
6. Compare a selection of extracted pages against browser source/rendered DOM.
7. Confirm failures are reported rather than silently ignored.
8. Re-run after fixes.

## 4. Representative page scenarios
Use real pages that include:
- Standard HTML page.
- Product and collection page on Shopify, where available.
- Page with query parameters.
- Page with redirects.
- Page with noindex or canonical directives.
- Page with many links and images.
- JavaScript-rendered content.
- Non-HTML resource.
- Page with structured data.
- Page with missing metadata.
- Page with slow or failed resources.

Do not deliberately stress a third-party website without permission. Use a controlled site or modest crawl scope for intensive checks.

## 5. Data validation
Manually verify:
- URL and final URL accuracy.
- Status and redirect chain.
- Title and metadata values.
- Heading order and text.
- Link destinations and anchor text.
- Image source and alt.
- Schema raw markup and parse status.
- Robots and canonical interpretation.
- Resource-to-page relationships.
- Excel counts against crawl logs.
- Dashboard totals against workbook totals.

## 6. Regression discipline
When changing a module, re-run a representative crawl and confirm previously working fields remain present. Keep a small known-good crawl output as a manual comparison reference if useful; this is not a test suite.

## 7. Completion criteria
A feature is accepted when it has been observed working in a real run, its output is understandable, errors are visible, and its effect on existing functionality has been checked.
