# 9. Scope, exclusions and technical risks

## 9.1 In scope

The functional scope is the 35-category, 310-check workbook, governed by the 50 agreed product decisions. It includes crawl coverage, HTTP health, titles, descriptions, social metadata, headings, canonicals, indexability, internal/external links, images, full page content, duplicate/similarity analysis, keyword intelligence, URL architecture, XML sitemaps, robots.txt, redirects, structured data, JavaScript rendering, mobile, performance, accessibility, passive security, international SEO, publishing/blog, e-commerce, navigation, media, resources, content quality, recommendations, crawl diagnostics and complete reporting, as enumerated in the checklist workbook.

## 9.2 Explicit exclusions

- Scheduled recurring audits.
- Competitor crawl/competitor comparison module.
- Authenticated/private page crawling and login/session access.
- Automatic historical audit comparison/change detection.
- Mandatory GSC/GA4.
- Mandatory paid AI/API services.
- Active penetration testing/exploitation.
- Full WCAG compliance certification.
- Guaranteed Google rankings/traffic.
- Unlimited crawl coverage or guaranteed access to every URL.
- Guaranteed full CMS-specific support for every platform on day one.
- Full text extraction and SEO audit of PDF/DOCX resources as a committed module.
- Forms/conversion-element audit module.
- Automatic editing/publishing of fixes to the target website.
- AI-generated semantic similarity as an assumed current feature; it must be built and validated as an optional local capability without a mandatory paid service.
- Real-user Core Web Vitals without field data. Browser lab metrics must be labelled as lab measurements.

## 9.3 Key technical risks and mitigations

| Risk | Mitigation |
|---|---|
| Existing extraction fields are nested/heterogeneous | Define canonical Pydantic contracts and explicit adapters; preserve raw source payload. |
| Current dashboard reports zero confirmed issues despite many analysis records | Fix record classification with rule-level evidence; don't promote all observations to issues. |
| SQLite file grows with HTML and screenshots | Store large blobs as files; SQLite stores paths, metadata and hashes; configurable evidence retention. |
| Browser rendering consumes RAM | Conditional rendering, separate worker limits, browser lifecycle reuse, timeouts and resource caps. |
| Target website rate-limits or slows | Adaptive concurrency, per-host limits, backoff, 429 handling, robots policy and conservative defaults. |
| Frontend loads huge datasets | Server-side filters/pagination, TanStack Virtual and lazy detail loading. |
| Export mismatch | Shared repository/query layer and reconciliation tests. |
| Optional dependencies are missing from requirements | Add explicit dependency declarations and clean-install test. |
| Semantic similarity requires large models | Start with exact/near/paragraph overlap; assess local optional model size before adopting; no mandatory model download. |
| CMS-specific markup changes | Generic HTML fallback, versioned adapter tests and graceful partial detection. |
| React migration breaks old report workflow | Keep Jinja dashboard and current Excel generator until parity gates pass. |
| Local API accidentally exposed | Bind to `127.0.0.1` by default; no wildcard host unless explicit advanced configuration. |

## 9.4 Honest coverage language

The UI must distinguish “not discovered”, “discovered but not crawled”, “blocked by policy”, “fetch failed”, “parsed”, “rendered”, “not applicable” and “not checked”. “Website has N pages” must be phrased as “N pages discovered/crawled in this audit” unless the crawler has a verified complete inventory source. Product/blog/category classification is an inference with confidence and evidence, not guaranteed truth.
