# Data Extraction and Field Specification

## 1. General field conventions
Every extracted field should follow these principles:
- Preserve the observed raw value when practical.
- Store normalized/cleaned values separately.
- Distinguish absent, empty, invalid, blocked, not attempted and extraction error.
- Record source method: HTTP/source HTML, rendered DOM, response header, browser request, sitemap, Shopify endpoint or derived calculation.
- Record the page/resource to which the field belongs.
- Use UTC timestamps for crawl events.
- Do not silently substitute inferred values for observed values.

## 2. Core Pages dataset
Recommended core columns:
- `page_id`
- `requested_url`
- `normalized_url`
- `final_url`
- `status_code`
- `content_type`
- `content_encoding`
- `response_bytes`
- `ttfb_ms`
- `redirect_count`
- `redirect_chain`
- `crawl_timestamp_utc`
- `fetch_method`
- `rendered`
- `source_html_available`
- `rendered_dom_available`
- `extraction_status`
- `error_category`
- `error_message`

## 3. URL fields
- Scheme, host, registrable domain, subdomain, port.
- Path, path segments, depth and length.
- Query string, parameter names and parameter count.
- Fragment, trailing slash, uppercase path, repeated slash.
- Non-ASCII/percent-encoded indicators.
- Normalization flags and duplicate-variant group.
- URL classification and internal/external scope.

## 4. HTTP fields
- Status, reason, headers, MIME type and charset.
- Content length header and measured body bytes where available.
- ETag, Last-Modified, cache-control, expires, vary and content-language.
- Protocol version where the client exposes it.
- Redirect locations and chain.
- DNS/connect/TLS/TTFB/total timings where available.
- Retry count and final failure category.

## 5. Metadata fields
Represent metadata as a repeatable dataset as well as selected convenience columns on Pages.
- Element type, attribute name, attribute value, occurrence index.
- Title text, title length and estimated pixel width.
- Meta name/property/http-equiv, content and duplicates.
- Canonical href and rel values.
- Robots directives and X-Robots-Tag values.
- Open Graph and Twitter properties.
- Charset and viewport.

## 6. Heading and content fields
Headings dataset:
- Page ID, heading level, sequence, text, normalized text, length, empty flag, DOM selector/path where practical, source type.

Content dataset:
- Page ID, extracted text source, visible text, main content text, word count, character count, paragraph count, sentence count, language, content hash, readability metrics and extraction confidence.
- Very large content should not be forced into one Excel cell; use a documented external text artifact or split representation if necessary.

## 7. Link fields
- Link ID, source page ID/URL, destination raw URL, resolved URL, normalized URL.
- Anchor text, title, rel tokens, target, element type and DOM location.
- Internal/external classification.
- Link placement category where reliably inferred.
- Image-anchor indicator and associated image alt.
- Destination crawl status, redirect information and broken/unknown state.

## 8. Resource fields
- Resource ID, URL, normalized URL, resource type, MIME type, status.
- Initiator/source page, request method where available.
- Transfer/resource size where observable.
- Timing milestones, priority, cache indicators and redirect chain.
- Third-party host and relationship to all pages that requested it.
- Avoid duplicate resource rows while retaining every page-resource relationship.

## 9. Image fields
- Image ID, page ID, image URL, source attribute, srcset, sizes.
- Alt presence/value, title, width/height attributes.
- Natural dimensions when browser-accessible.
- Loading, decoding and fetchpriority.
- MIME type, format, bytes and status.
- Duplicate hash where image bytes are available.

## 10. Structured data fields
- Markup block ID, page ID, format, raw markup, parse status.
- Schema type, entity ID, property path, property value and graph relationships where practical.
- Parse/validation messages and validation method.
- Keep full raw JSON-LD or markup in a suitable output artifact when it exceeds Excel cell limits.

## 11. Findings dataset
Each issue should include:
- Finding ID, page ID, affected URL and feature category.
- Rule ID and concise issue title.
- Severity and priority.
- Evidence and observed value.
- Why it matters.
- Recommended action.
- Confidence and whether the result is automated or needs manual review.

## 12. Diagnostics dataset
- Event ID, page/resource ID, URL, stage, status and timestamp.
- Error category, message and retry count.
- Partial extraction fields.
- Block reason or skip reason.
- Whether the crawl continued.

## 13. Derived versus observed data
Clearly label calculated values such as estimated title pixel width, inferred page type, content similarity and issue severity. Store the underlying evidence so users can verify conclusions.
