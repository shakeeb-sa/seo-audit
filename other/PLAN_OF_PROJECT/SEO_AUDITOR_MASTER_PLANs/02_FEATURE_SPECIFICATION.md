# Feature Specification

This document defines the planned Pages feature inventory. Detailed field definitions belong in `04_DATA_EXTRACTION_SPEC.md`.

## 1. URL and page identity
- Requested URL, normalized URL, final URL and redirect destinations.
- Scheme, hostname, subdomain, path, query string, fragment and path segments.
- URL length, path depth, parameter names, trailing slash and normalization flags.
- Duplicate URL variants and canonical URL relationship.
- Page type classification where it can be inferred from URL and content.

## 2. HTTP response
- Status code, reason phrase, response headers and content type.
- Response body size, transfer size where observable, content encoding and protocol where exposed.
- TTFB and available timing milestones.
- Redirect count and full redirect chain.
- Last-Modified, ETag, cache headers and content-language.
- Request failures, timeout classification and retry history.

## 3. Titles and metadata
- All title elements and values, including multiple, empty and whitespace-only cases.
- Character length and estimated pixel width, clearly labelled as an estimate.
- All relevant meta tags, names, properties, values and duplicate occurrences.
- Description, robots, viewport, charset, author, generator, refresh and other metadata.
- Source versus rendered differences.

## 4. Headings
- All H1–H6 elements in document order.
- Text, normalized text, length, occurrence and DOM location.
- Empty headings, duplicate headings, multiple H1s and skipped hierarchy levels.
- Source versus rendered heading differences.

## 5. Content
- Visible text and main-content extraction where available.
- Word, character, paragraph and sentence counts.
- Readability metrics, text-to-HTML ratio and content hashes.
- Exact and near-duplicate comparisons.
- Language detection and keyword/phrase frequency as descriptive analysis.
- Thin-content indicators with transparent thresholds.
- Distinguish visible text, hidden text, navigation, footer and main content where possible.

## 6. Indexability and crawl directives
- Meta robots and bot-specific directives.
- X-Robots-Tag response directives, including header variants.
- Robots.txt permission result for the crawler's configured user agent.
- Effective indexability assessment with a reason and evidence.
- Conflicts between directives, canonical signals and HTTP status.

## 7. Canonicals
- All HTML canonical elements and canonical HTTP headers.
- Missing, multiple, empty, malformed and external canonicals.
- Canonical target status, redirect, indexability and reachability.
- Canonical chains and loops.
- Self-reference and consistency with internal links and sitemap data.

## 8. Links
- Every extracted anchor link with source page, destination, anchor text and element context.
- Link title, rel tokens, target, element type and placement.
- Internal/external classification, follow/nofollow/sponsored/UGC flags.
- Empty anchors, image anchors, repeated links and unique destinations.
- Destination status and redirect information when crawled.
- Inbound/outbound relationships, depth, orphan candidates and anchor-text distribution.

## 9. Images
- Image URL, source attribute, srcset candidates, sizes, picture sources and background-image URLs where observable.
- Alt, title, width, height, loading, decoding and fetchpriority attributes.
- Response status, MIME type, byte size, dimensions and file format when accessible.
- Missing/empty alt distinctions, broken images, duplicate images and oversized-image indicators.
- Distinguish decorative CSS images from content images where possible.

## 10. Social metadata
- Open Graph and Twitter Card properties, all occurrences and duplicate/conflicting values.
- Image and URL metadata, missing required/recommended fields and consistency checks.

## 11. Structured data
- JSON-LD, Microdata and RDFa extraction.
- Preserve full extracted markup and parsed objects where practical.
- Types, properties, nested entities, graph relationships and parse errors.
- Syntax checks and rule-based completeness checks.
- Do not claim official rich-result eligibility unless using the appropriate validator/ruleset.

## 12. Hreflang and pagination
- HTML and HTTP hreflang declarations and sitemap entries when available.
- Language/region parsing, duplicates, self-reference and return-link checks.
- Pagination links and sequence relationships.
- Destination status, redirects, canonical and indexability conflicts.

## 13. JavaScript and rendered DOM
- Source HTML versus rendered DOM comparison.
- Source/rendered text, metadata, headings, links and canonical differences.
- Browser console errors, page errors, failed requests and navigation errors.
- Rendered DOM size/depth and rendering duration.
- Interactions are not automatically exhaustive; configured interaction recipes may be added later.

## 14. Resources
- Per-page resource inventory for scripts, stylesheets, images, fonts, media, documents, XHR/fetch and other observed requests.
- Resource URL, type, initiator/source page, status, MIME type, size where available, timing and redirect information.
- Third-party host classification and failed-resource reporting.
- De-duplicate resource records while retaining every page-to-resource relationship.

## 15. Forms and interactive elements
- Forms, action, method, enctype and controls.
- Input types, names, labels, required flags and submit controls.
- Buttons, iframes and embedded applications.
- Accessibility-related labels and form issues.
- Do not submit forms automatically.

## 16. Accessibility
- Detailed axe findings for crawled pages when enabled.
- Rule ID, impact, description, help URL, WCAG tags and affected node details.
- Distinguish automated findings from issues requiring manual review.
- Sampling must be configurable; full-page coverage is the goal where practical.

## 17. Performance
- Navigation timing and resource timing.
- Core Web Vitals where valid measurement is available: LCP, INP and CLS.
- Supporting metrics such as FCP, TBT and Speed Index where collected by the chosen measurement method.
- Clearly distinguish lab measurements from field data.
- Record viewport, device profile, run conditions and measurement limitations.

## 18. Security and alternative versions
- Response security headers and cookie attributes.
- Mixed-content and insecure-resource observations.
- AMP references and validation signals where relevant.
- Alternate mobile URLs and version relationships.
- TLS details may remain a domain-level supporting report rather than a page field.

## 19. Custom extraction and diagnostics
- User-defined CSS selectors, XPath, regex and attribute extraction.
- Optional Shopify-specific product/collection/page extraction.
- Per-field extraction status, method, source and error.
- Blocked, skipped, failed and partial-page diagnostics.
- Preserve raw values separately from derived scores and issue labels.
