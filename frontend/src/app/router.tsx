
import { Route, Routes } from 'react-router-dom';

import { AppShell } from '../components/layout/AppShell';

interface RoutePlaceholderProps {
  title: string;
  description: string;
}

function RoutePlaceholder({
  title,
  description,
}: RoutePlaceholderProps) {
  return (
    <section className="mx-auto w-full max-w-7xl p-6">
      <div className="rounded-xl border border-slate-200 bg-white p-8 shadow-sm">
        <p className="mb-2 text-sm font-medium text-slate-500">
          SEO Auditor
        </p>

        <h1 className="text-2xl font-semibold tracking-tight text-slate-900">
          {title}
        </h1>

        <p className="mt-3 max-w-2xl text-sm leading-6 text-slate-600">
          {description}
        </p>

        <div className="mt-6 rounded-lg bg-slate-50 p-4">
          <p className="text-sm text-slate-600">
            This dashboard section is registered and will become available
            as its feature implementation is completed.
          </p>
        </div>
      </div>
    </section>
  );
}

function NotFoundPage() {
  return (
    <RoutePlaceholder
      title="Page not found"
      description="The requested SEO Auditor page does not exist."
    />
  );
}

export function AppRouter() {
  return (
    <Routes>
      <Route path="/" element={<AppShell />}>
        <Route
          index
          element={
            <RoutePlaceholder
              title="Overview"
              description="Your central SEO audit dashboard, including audit health, crawl statistics, findings and performance summaries."
            />
          }
        />

        <Route
          path="crawl"
          element={
            <RoutePlaceholder
              title="Crawl"
              description="Monitor website crawling, discovered URLs, crawl progress and crawl diagnostics."
            />
          }
        />

        <Route
          path="pages"
          element={
            <RoutePlaceholder
              title="Pages"
              description="Explore crawled pages, page-level SEO data, indexability and page inspection details."
            />
          }
        />

        <Route
          path="metadata"
          element={
            <RoutePlaceholder
              title="Metadata"
              description="Review title tags, meta descriptions and other page metadata."
            />
          }
        />

        <Route
          path="headings"
          element={
            <RoutePlaceholder
              title="Headings"
              description="Inspect heading structures, heading hierarchy and heading-related SEO issues."
            />
          }
        />

        <Route
          path="canonicals"
          element={
            <RoutePlaceholder
              title="Canonicals"
              description="Review canonical URLs, canonical conflicts and canonicalization signals."
            />
          }
        />

        <Route
          path="indexability"
          element={
            <RoutePlaceholder
              title="Indexability"
              description="Analyze indexability, robots directives, HTTP status codes and crawl accessibility."
            />
          }
        />

        <Route
          path="links"
          element={
            <RoutePlaceholder
              title="Links"
              description="Explore internal links, external links, broken links and internal link architecture."
            />
          }
        />

        <Route
          path="images"
          element={
            <RoutePlaceholder
              title="Images"
              description="Review image resources, alternative text, image attributes and image SEO opportunities."
            />
          }
        />

        <Route
          path="content"
          element={
            <RoutePlaceholder
              title="Content"
              description="Analyze page content, content quality, relevance and content optimization opportunities."
            />
          }
        />

        <Route
          path="duplicates"
          element={
            <RoutePlaceholder
              title="Duplicates"
              description="Investigate duplicate pages, similar content and duplicate content groups."
            />
          }
        />

        <Route
          path="keywords"
          element={
            <RoutePlaceholder
              title="Keywords"
              description="Explore on-page keywords, topic coverage and page-to-keyword relationships."
            />
          }
        />

        <Route
          path="sitemaps"
          element={
            <RoutePlaceholder
              title="Sitemaps"
              description="Inspect XML sitemaps, discovered URLs and sitemap coverage."
            />
          }
        />

        <Route
          path="robots"
          element={
            <RoutePlaceholder
              title="Robots"
              description="Review robots.txt directives and their effects on crawl access."
            />
          }
        />

        <Route
          path="redirects"
          element={
            <RoutePlaceholder
              title="Redirects"
              description="Analyze redirect responses, redirect chains and redirect destinations."
            />
          }
        />

        <Route
          path="schema"
          element={
            <RoutePlaceholder
              title="Schema"
              description="Inspect structured data, Schema.org markup and JSON-LD validation results."
            />
          }
        />

        <Route
          path="javascript"
          element={
            <RoutePlaceholder
              title="JavaScript"
              description="Review JavaScript rendering, rendered content and JavaScript-dependent page signals."
            />
          }
        />

        <Route
          path="mobile"
          element={
            <RoutePlaceholder
              title="Mobile"
              description="Review mobile usability signals and mobile-related technical SEO findings."
            />
          }
        />

        <Route
          path="performance"
          element={
            <RoutePlaceholder
              title="Performance"
              description="Review page performance measurements, loading signals and performance diagnostics."
            />
          }
        />

        <Route
          path="accessibility"
          element={
            <RoutePlaceholder
              title="Accessibility"
              description="Review accessibility findings and page-level accessibility diagnostics."
            />
          }
        />

        <Route
          path="security"
          element={
            <RoutePlaceholder
              title="Security"
              description="Review passive security checks, security headers and related diagnostics."
            />
          }
        />

        <Route
          path="international"
          element={
            <RoutePlaceholder
              title="International SEO"
              description="Inspect hreflang annotations, language targeting and international SEO signals."
            />
          }
        />

        <Route
          path="publishing"
          element={
            <RoutePlaceholder
              title="Publishing"
              description="Review publishing-related page signals and content publication information."
            />
          }
        />

        <Route
          path="ecommerce"
          element={
            <RoutePlaceholder
              title="Ecommerce"
              description="Inspect ecommerce pages, products, product structured data and commerce-related SEO signals."
            />
          }
        />

        <Route
          path="navigation"
          element={
            <RoutePlaceholder
              title="Navigation"
              description="Analyze website navigation, internal architecture and navigation-related links."
            />
          }
        />

        <Route
          path="media"
          element={
            <RoutePlaceholder
              title="Media"
              description="Explore media resources and media-related page information."
            />
          }
        />

        <Route
          path="resources"
          element={
            <RoutePlaceholder
              title="Resources"
              description="Inspect discovered website resources, resource types and resource relationships."
            />
          }
        />

        <Route
          path="issues"
          element={
            <RoutePlaceholder
              title="Issues"
              description="Review confirmed SEO issues, affected URLs, evidence and recommended actions."
            />
          }
        />

        <Route
          path="diagnostics"
          element={
            <RoutePlaceholder
              title="Diagnostics"
              description="Review crawl, extraction and analysis diagnostics separately from confirmed SEO issues."
            />
          }
        />

        <Route
          path="exports"
          element={
            <RoutePlaceholder
              title="Exports"
              description="Generate and access Excel, Word, PDF, CSV and ZIP audit reports."
            />
          }
        />

        <Route
          path="settings"
          element={
            <RoutePlaceholder
              title="Settings"
              description="Configure audit preferences, crawl settings and application options."
            />
          }
        />

        <Route
          path="page-comparison"
          element={
            <RoutePlaceholder
              title="Page Comparison"
              description="Compare pages and review differences in their SEO signals and content."
            />
          }
        />

        <Route path="*" element={<NotFoundPage />} />
      </Route>
    </Routes>
  );
}