
/**
 * SEO Auditor - XML Sitemaps Dashboard
 *
 * File:
 * frontend/src/features/sitemaps/SitemapsPage.tsx
 *
 * Phase 9 - Dashboard feature pages.
 *
 * Existing API dependencies:
 * GET /api/audits
 * GET /api/audits/{audit_id}/pages
 * GET /api/audits/{audit_id}/findings
 * GET /api/audits/{audit_id}/diagnostics
 *
 * The current backend does not expose a complete,
 * dedicated XML sitemap inventory endpoint.
 *
 * This dashboard displays persisted discovery evidence,
 * archived page records, sitemap-related findings
 * and sitemap diagnostics without fabricating data.
 */

import {
  useMemo,
  useState,
  type ReactNode,
} from 'react';

import {
  useQuery,
} from '@tanstack/react-query';

import {
  AlertCircle,
  AlertTriangle,
  CheckCircle2,
  ChevronLeft,
  ChevronRight,
  FileCode2,
  FileText,
  Globe,
  Info,
  Loader2,
  Network,
  RefreshCw,
  Search,
  X,
} from 'lucide-react';

import {
  apiRequest,
  auditApi,
  pageApi,
} from '../../lib/api-client';

// ============================================================
// CONSTANTS
// ============================================================

const QUERY_KEY = ['sitemaps-dashboard'] as const;

const PAGE_SIZES = [25, 50, 100, 250] as const;

const SITEMAP_RULES = [
  { id: 'CHK-002', label: 'Sitemap-discovered URLs' },
  { id: 'CHK-003', label: 'Robots.txt sitemap discovery' },
  { id: 'CHK-066', label: 'Canonical versus sitemap mismatch' },
  { id: 'CHK-148', label: 'Sitemap discovery' },
  { id: 'CHK-149', label: 'Sitemap index parsing' },
  { id: 'CHK-150', label: 'Sitemap URL extraction' },
  { id: 'CHK-151', label: 'Last-modified values' },
  { id: 'CHK-152', label: 'Sitemap versus crawl comparison' },
  { id: 'CHK-153', label: 'Non-200 sitemap URLs' },
  { id: 'CHK-154', label: 'Non-indexable sitemap URLs' },
  { id: 'CHK-155', label: 'Sitemap canonical mismatch' },
  { id: 'CHK-160', label: 'Sitemap declarations' },
] as const;

// ============================================================
// TYPES
// ============================================================

type JsonRecord = Record<string, unknown>;

type DashboardTab =
  | 'pages'
  | 'findings'
  | 'diagnostics';

type DiscoveryFilter =
  | 'all'
  | 'sitemap'
  | 'other'
  | 'unknown';

type IndexabilityFilter =
  | ''
  | 'true'
  | 'false';

interface PaginatedResponse<T> {
  items: T[];
  total: number;
  limit: number;
  offset: number;
  has_more: boolean;
}

interface AuditRecord extends JsonRecord {
  audit_id: string;
  target?: string | null;
  normalized_site?: string | null;
  status?: string | null;
  created_at?: string | null;
}

interface PageRecord extends JsonRecord {
  page_id: string;
  requested_url?: string | null;
  normalized_url?: string | null;
  final_url?: string | null;
  canonical_url?: string | null;
  http_status?: number | null;
  is_indexable?: boolean | number | null;
  indexability?: string | null;
  discovery_sources?: unknown;
  fetched_at?: string | null;
  page_type?: string | null;
}

interface FindingRecord extends JsonRecord {
  finding_id?: string;
  rule_id?: string;
  finding_type?: string;
  severity?: string;
  title?: string;
  description?: string;
  recommendation?: unknown;
  affected_url?: string;
  url?: string;
  page_id?: string;
  evidence?: unknown;
}

interface DiagnosticRecord extends JsonRecord {
  diagnostic_id?: string;
  category?: string;
  stage?: string;
  source?: string;
  code?: string;
  severity?: string;
  message?: string;
  url?: string;
  first_seen_at?: string;
  details?: unknown;
}

interface InspectionRecord {
  title: string;
  subtitle: string;
  record: JsonRecord;
}

// ============================================================
// HELPERS
// ============================================================

function textValue(value: unknown): string | null {
  if (
    typeof value === 'string' &&
    value.trim().length > 0
  ) {
    return value.trim();
  }

  return null;
}

function formatNumber(
  value: number | null | undefined,
): string {
  if (
    typeof value !== 'number' ||
    !Number.isFinite(value)
  ) {
    return 'Unavailable';
  }

  return new Intl.NumberFormat().format(value);
}

function formatLabel(value: unknown): string {
  const text = textValue(value);

  if (!text) {
    return 'Unknown';
  }

  return text
    .replace(/[_-]/g, ' ')
    .replace(/\b\w/g, (character) =>
      character.toUpperCase(),
    );
}

function errorMessage(error: unknown): string {
  return error instanceof Error
    ? error.message
    : 'An unexpected API error occurred.';
}

function getPageUrl(page: PageRecord): string {
  return (
    textValue(page.requested_url) ??
    textValue(page.normalized_url) ??
    textValue(page.final_url) ??
    'URL unavailable'
  );
}

function getAuditLabel(audit: AuditRecord): string {
  return (
    textValue(audit.target) ??
    textValue(audit.normalized_site) ??
    audit.audit_id
  );
}

function safeHttpUrl(value: unknown): string | null {
  const text = textValue(value);

  if (!text) {
    return null;
  }

  try {
    const parsed = new URL(text);

    if (
      parsed.protocol !== 'http:' &&
      parsed.protocol !== 'https:'
    ) {
      return null;
    }

    return parsed.href;
  } catch {
    return null;
  }
}

function formatDate(value: unknown): string {
  const text = textValue(value);

  if (!text) {
    return 'Unavailable';
  }

  const parsed = new Date(text);

  if (Number.isNaN(parsed.getTime())) {
    return text;
  }

  return parsed.toLocaleString();
}

function getDiscoverySources(
  value: unknown,
): string[] {
  if (typeof value === 'string') {
    const trimmed = value.trim();

    if (!trimmed) {
      return [];
    }

    if (
      trimmed.startsWith('[') ||
      trimmed.startsWith('{')
    ) {
      try {
        return getDiscoverySources(
          JSON.parse(trimmed) as unknown,
        );
      } catch {
        return [];
      }
    }

    return [trimmed];
  }

  if (Array.isArray(value)) {
    const sources = value.flatMap(
      (item): string[] => {
        if (typeof item === 'string') {
          return item.trim()
            ? [item.trim()]
            : [];
        }

        if (
          item !== null &&
          typeof item === 'object'
        ) {
          const record = item as JsonRecord;

          const source =
            textValue(record.source) ??
            textValue(record.source_type);

          return source ? [source] : [];
        }

        return [];
      },
    );

    return [...new Set(sources)];
  }

  if (
    value !== null &&
    typeof value === 'object'
  ) {
    const record = value as JsonRecord;

    const source =
      textValue(record.source) ??
      textValue(record.source_type);

    return source ? [source] : [];
  }

  return [];
}

function isSitemapSource(source: string): boolean {
  const normalized = source
    .trim()
    .toLowerCase()
    .replace(/-/g, '_');

  return (
    normalized === 'sitemap' ||
    normalized === 'xml_sitemap' ||
    normalized === 'sitemap_xml'
  );
}

function hasSitemapSource(
  page: PageRecord,
): boolean {
  return getDiscoverySources(
    page.discovery_sources,
  ).some(isSitemapSource);
}

function getIndexability(
  page: PageRecord,
): boolean | null {
  if (
    page.is_indexable === true ||
    page.is_indexable === 1
  ) {
    return true;
  }

  if (
    page.is_indexable === false ||
    page.is_indexable === 0
  ) {
    return false;
  }

  return null;
}

function hasKnownNon200Status(
  page: PageRecord,
): boolean {
  return (
    typeof page.http_status === 'number' &&
    Number.isInteger(page.http_status) &&
    page.http_status >= 100 &&
    page.http_status <= 599 &&
    page.http_status !== 200
  );
}

function getFindingUrl(
  finding: FindingRecord,
): string {
  return (
    textValue(finding.affected_url) ??
    textValue(finding.url) ??
    'See finding evidence'
  );
}

// ============================================================
// REUSABLE UI COMPONENTS
// ============================================================

function MetricCard({
  label,
  value,
  description,
  icon,
}: {
  label: string;
  value: string;
  description: string;
  icon: ReactNode;
}) {
  return (
    <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0">
          <p className="text-xs font-medium text-slate-500">
            {label}
          </p>

          <p className="mt-3 text-2xl font-semibold tabular-nums text-slate-900">
            {value}
          </p>
        </div>

        <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-blue-50 text-blue-600">
          {icon}
        </div>
      </div>

      <p className="mt-3 text-[11px] leading-5 text-slate-500">
        {description}
      </p>
    </div>
  );
}

function LoadingState() {
  return (
    <div
      role="status"
      className="flex min-h-48 items-center justify-center gap-2 text-xs text-slate-500"
    >
      <Loader2
        size={18}
        className="animate-spin"
      />

      Loading audit records...
    </div>
  );
}

function EmptyState({
  title,
  description,
}: {
  title: string;
  description: string;
}) {
  return (
    <div className="flex min-h-48 flex-col items-center justify-center px-6 py-10 text-center">
      <div className="flex h-12 w-12 items-center justify-center rounded-xl bg-slate-100 text-slate-500">
        <FileCode2 size={22} />
      </div>

      <h3 className="mt-4 text-sm font-semibold text-slate-800">
        {title}
      </h3>

      <p className="mt-2 max-w-lg text-xs leading-5 text-slate-500">
        {description}
      </p>
    </div>
  );
}

function ErrorState({
  error,
  onRetry,
}: {
  error: unknown;
  onRetry: () => void;
}) {
  return (
    <div
      role="alert"
      className="m-4 rounded-lg border border-red-200 bg-red-50 p-4"
    >
      <div className="flex items-start gap-3">
        <AlertCircle
          size={18}
          className="shrink-0 text-red-600"
        />

        <div className="min-w-0">
          <p className="text-xs font-semibold text-red-800">
            Unable to retrieve audit data
          </p>

          <p className="mt-2 break-words text-xs text-red-700">
            {errorMessage(error)}
          </p>

          <button
            type="button"
            onClick={onRetry}
            className="mt-3 text-xs font-semibold text-red-800 underline"
          >
            Retry request
          </button>
        </div>
      </div>
    </div>
  );
}

function UrlText({
  value,
}: {
  value: string;
}) {
  const href = safeHttpUrl(value);

  if (!href) {
    return (
      <span className="break-all text-xs text-slate-600">
        {value}
      </span>
    );
  }

  return (
    <a
      href={href}
      target="_blank"
      rel="noopener noreferrer"
      title={value}
      className="break-all text-xs text-blue-700 hover:underline"
    >
      {value}
    </a>
  );
}

function HttpStatusBadge({
  status,
}: {
  status: number | null | undefined;
}) {
  let classes = 'bg-slate-100 text-slate-500';

  if (typeof status === 'number') {
    if (status >= 200 && status < 300) {
      classes = 'bg-green-50 text-green-700';
    } else if (status >= 300 && status < 400) {
      classes = 'bg-amber-50 text-amber-700';
    } else if (status >= 400 && status <= 599) {
      classes = 'bg-red-50 text-red-700';
    }
  }

  return (
    <span
      className={[
        'inline-flex rounded-full px-2.5 py-1',
        'text-[10px] font-semibold',
        classes,
      ].join(' ')}
    >
      {status ?? 'Unknown'}
    </span>
  );
}

function IndexabilityBadge({
  page,
}: {
  page: PageRecord;
}) {
  const value = getIndexability(page);

  const classes =
    value === true
      ? 'bg-green-50 text-green-700'
      : value === false
        ? 'bg-amber-50 text-amber-700'
        : 'bg-slate-100 text-slate-500';

  return (
    <span
      className={[
        'inline-flex rounded-full px-2.5 py-1',
        'text-[10px] font-semibold',
        classes,
      ].join(' ')}
    >
      {value === true
        ? 'Indexable'
        : value === false
          ? 'Not indexable'
          : formatLabel(page.indexability)}
    </span>
  );
}

function SeverityBadge({
  value,
}: {
  value: unknown;
}) {
  const severity =
    textValue(value)?.toLowerCase() ?? '';

  let classes = 'bg-slate-100 text-slate-600';

  if (
    severity === 'critical' ||
    severity === 'high'
  ) {
    classes = 'bg-red-50 text-red-700';
  } else if (severity === 'medium') {
    classes = 'bg-amber-50 text-amber-700';
  } else if (severity === 'low') {
    classes = 'bg-blue-50 text-blue-700';
  }

  return (
    <span
      className={[
        'rounded-full px-2.5 py-1',
        'text-[10px] font-semibold',
        classes,
      ].join(' ')}
    >
      {formatLabel(value)}
    </span>
  );
}

// ============================================================
// PAGINATION
// ============================================================

function Pagination({
  total,
  offset,
  limit,
  hasMore,
  disabled,
  onOffsetChange,
  onLimitChange,
}: {
  total: number;
  offset: number;
  limit: number;
  hasMore: boolean;
  disabled: boolean;
  onOffsetChange: (value: number) => void;
  onLimitChange: (value: number) => void;
}) {
  const page = Math.floor(offset / limit) + 1;

  const pageCount = Math.max(
    1,
    Math.ceil(total / limit),
  );

  return (
    <div className="flex flex-wrap items-center justify-between gap-3 border-t border-slate-200 p-4">
      <div className="flex flex-wrap items-center gap-3">
        <p className="text-xs text-slate-500">
          {formatNumber(total)} matching server records
        </p>

        <label className="flex items-center gap-2 text-xs text-slate-500">
          Per page

          <select
            value={limit}
            disabled={disabled}
            onChange={(event) =>
              onLimitChange(
                Number(event.target.value),
              )
            }
            className="h-8 rounded-md border border-slate-200 bg-white px-2 text-xs"
          >
            {PAGE_SIZES.map((size) => (
              <option
                key={size}
                value={size}
              >
                {size}
              </option>
            ))}
          </select>
        </label>
      </div>

      <div className="flex items-center gap-2">
        <button
          type="button"
          aria-label="Previous page"
          disabled={disabled || offset === 0}
          onClick={() =>
            onOffsetChange(
              Math.max(0, offset - limit),
            )
          }
          className="flex h-8 w-8 items-center justify-center rounded-md border border-slate-200 hover:bg-slate-50 disabled:opacity-40"
        >
          <ChevronLeft size={15} />
        </button>

        <span className="text-xs tabular-nums text-slate-600">
          Page {page} of {pageCount}
        </span>

        <button
          type="button"
          aria-label="Next page"
          disabled={disabled || !hasMore}
          onClick={() =>
            onOffsetChange(offset + limit)
          }
          className="flex h-8 w-8 items-center justify-center rounded-md border border-slate-200 hover:bg-slate-50 disabled:opacity-40"
        >
          <ChevronRight size={15} />
        </button>
      </div>
    </div>
  );
}

// ============================================================
// INTEGRATION STATUS
// ============================================================

function IntegrationNotice() {
  return (
    <section className="rounded-xl border border-amber-200 bg-amber-50/60 p-4">
      <div className="flex items-start gap-3">
        <Info
          size={18}
          className="mt-0.5 shrink-0 text-amber-700"
        />

        <div>
          <h2 className="text-sm font-semibold text-amber-900">
            Sitemap inventory availability
          </h2>

          <p className="mt-2 text-xs leading-6 text-amber-800">
            This dashboard uses archived page discovery sources,
            persisted findings and diagnostic records. A complete
            XML sitemap inventory is not currently exposed by
            the backend.
          </p>

          <p className="mt-2 text-xs leading-6 text-amber-800">
            Parent and child sitemap relationships, original
            last-modified values, rejected sitemap URLs and
            complete sitemap-to-crawl coverage require dedicated
            sitemap persistence and retrieval.
          </p>

          <p className="mt-2 text-xs font-medium text-amber-900">
            A page without a recorded sitemap source must not
            automatically be classified as missing from the sitemap.
          </p>
        </div>
      </div>
    </section>
  );
}

// ============================================================
// PAGE INVENTORY TABLE
// ============================================================

function PageInventoryTable({
  pages,
  onInspect,
}: {
  pages: PageRecord[];
  onInspect: (record: InspectionRecord) => void;
}) {
  if (pages.length === 0) {
    return (
      <EmptyState
        title="No matching page records"
        description="No records match the current filters on this server page. This does not establish that the website has no sitemap URLs."
      />
    );
  }

  return (
    <div className="overflow-x-auto">
      <table className="w-full min-w-[1150px] border-collapse text-left">
        <thead className="bg-slate-50">
          <tr className="border-b border-slate-200">
            {[
              'Requested URL',
              'Discovery sources',
              'HTTP status',
              'Indexability',
              'Canonical URL',
              'Fetched at',
              'Evidence',
            ].map((heading) => (
              <th
                key={heading}
                scope="col"
                className="px-4 py-3 text-[10px] font-semibold uppercase tracking-wide text-slate-500"
              >
                {heading}
              </th>
            ))}
          </tr>
        </thead>

        <tbody className="divide-y divide-slate-100">
          {pages.map((page) => {
            const sources = getDiscoverySources(
              page.discovery_sources,
            );

            const sitemapDiscovered =
              hasSitemapSource(page);

            return (
              <tr
                key={page.page_id}
                className="align-top hover:bg-slate-50"
              >
                <td className="max-w-[280px] px-4 py-3">
                  <UrlText value={getPageUrl(page)} />

                  <p className="mt-1 break-all text-[10px] text-slate-400">
                    {page.page_id}
                  </p>
                </td>

                <td className="max-w-[220px] px-4 py-3">
                  {sources.length === 0 ? (
                    <span className="text-xs text-slate-400">
                      Not recorded
                    </span>
                  ) : (
                    <div className="flex flex-wrap gap-1">
                      {sources.map((source) => (
                        <span
                          key={source}
                          className={[
                            'rounded-md px-2 py-1 text-[10px]',
                            isSitemapSource(source)
                              ? 'bg-blue-50 text-blue-700'
                              : 'bg-slate-100 text-slate-600',
                          ].join(' ')}
                        >
                          {formatLabel(source)}
                        </span>
                      ))}
                    </div>
                  )}

                  {sitemapDiscovered && (
                    <p className="mt-2 text-[10px] font-medium text-blue-600">
                      Sitemap source recorded
                    </p>
                  )}
                </td>

                <td className="px-4 py-3">
                  <HttpStatusBadge
                    status={page.http_status}
                  />
                </td>

                <td className="px-4 py-3">
                  <IndexabilityBadge page={page} />
                </td>

                <td className="max-w-[240px] px-4 py-3">
                  <UrlText
                    value={
                      textValue(page.canonical_url) ??
                      'Not recorded'
                    }
                  />
                </td>

                <td className="px-4 py-3 text-xs text-slate-500">
                  {formatDate(page.fetched_at)}
                </td>

                <td className="px-4 py-3">
                  <button
                    type="button"
                    onClick={() =>
                      onInspect({
                        title: 'Page discovery evidence',
                        subtitle: getPageUrl(page),
                        record: page,
                      })
                    }
                    className="rounded-md border border-slate-200 bg-white px-3 py-1.5 text-xs font-medium text-blue-700 hover:bg-blue-50"
                  >
                    Inspect
                  </button>
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}

// ============================================================
// FINDINGS TABLE
// ============================================================

function FindingsTable({
  findings,
  onInspect,
}: {
  findings: FindingRecord[];
  onInspect: (record: InspectionRecord) => void;
}) {
  if (findings.length === 0) {
    return (
      <EmptyState
        title="No persisted findings for this rule"
        description="No matching finding records were returned. This does not establish that the sitemap check passed or was executed."
      />
    );
  }

  return (
    <div className="overflow-x-auto">
      <table className="w-full min-w-[900px] text-left">
        <thead className="bg-slate-50">
          <tr className="border-b border-slate-200">
            {[
              'Rule',
              'Finding',
              'Classification',
              'Severity',
              'Affected URL',
              'Evidence',
            ].map((heading) => (
              <th
                key={heading}
                scope="col"
                className="px-4 py-3 text-[10px] font-semibold uppercase tracking-wide text-slate-500"
              >
                {heading}
              </th>
            ))}
          </tr>
        </thead>

        <tbody className="divide-y divide-slate-100">
          {findings.map((finding, index) => (
            <tr
              key={
                finding.finding_id ??
                `${finding.rule_id ?? 'finding'}-${index}`
              }
              className="align-top hover:bg-slate-50"
            >
              <td className="px-4 py-3 text-xs font-medium text-slate-700">
                {finding.rule_id ?? 'Unknown'}
              </td>

              <td className="max-w-[280px] px-4 py-3">
                <p className="text-xs font-semibold text-slate-800">
                  {finding.title ??
                    'Persisted sitemap finding'}
                </p>

                <p className="mt-1 text-[11px] leading-5 text-slate-500">
                  {finding.description ??
                    'See the original finding record.'}
                </p>
              </td>

              <td className="px-4 py-3 text-xs text-slate-600">
                {formatLabel(finding.finding_type)}
              </td>

              <td className="px-4 py-3">
                <SeverityBadge value={finding.severity} />
              </td>

              <td className="max-w-[240px] px-4 py-3">
                <UrlText value={getFindingUrl(finding)} />
              </td>

              <td className="px-4 py-3">
                <button
                  type="button"
                  onClick={() =>
                    onInspect({
                      title:
                        finding.title ??
                        'Sitemap finding',
                      subtitle:
                        finding.rule_id ??
                        'Original finding record',
                      record: finding,
                    })
                  }
                  className="rounded-md border border-slate-200 px-3 py-1.5 text-xs font-medium text-blue-700 hover:bg-blue-50"
                >
                  Inspect
                </button>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

// ============================================================
// DIAGNOSTICS TABLE
// ============================================================

function DiagnosticsTable({
  diagnostics,
  onInspect,
}: {
  diagnostics: DiagnosticRecord[];
  onInspect: (record: InspectionRecord) => void;
}) {
  if (diagnostics.length === 0) {
    return (
      <EmptyState
        title="No matching sitemap diagnostics"
        description="No persisted diagnostics were returned for the sitemap category. This does not prove that all sitemap retrieval and parsing operations succeeded."
      />
    );
  }

  return (
    <div className="overflow-x-auto">
      <table className="w-full min-w-[850px] text-left">
        <thead className="bg-slate-50">
          <tr className="border-b border-slate-200">
            {[
              'Diagnostic',
              'Category',
              'Severity',
              'URL',
              'First seen',
              'Evidence',
            ].map((heading) => (
              <th
                key={heading}
                scope="col"
                className="px-4 py-3 text-[10px] font-semibold uppercase tracking-wide text-slate-500"
              >
                {heading}
              </th>
            ))}
          </tr>
        </thead>

        <tbody className="divide-y divide-slate-100">
          {diagnostics.map((diagnostic, index) => (
            <tr
              key={
                diagnostic.diagnostic_id ??
                `diagnostic-${index}`
              }
              className="align-top hover:bg-slate-50"
            >
              <td className="max-w-[300px] px-4 py-3">
                <p className="text-xs font-semibold text-slate-800">
                  {formatLabel(diagnostic.code)}
                </p>

                <p className="mt-1 text-[11px] leading-5 text-slate-500">
                  {diagnostic.message ??
                    'See diagnostic evidence.'}
                </p>
              </td>

              <td className="px-4 py-3 text-xs text-slate-600">
                {formatLabel(diagnostic.category)}
              </td>

              <td className="px-4 py-3">
                <SeverityBadge value={diagnostic.severity} />
              </td>

              <td className="max-w-[240px] px-4 py-3">
                <UrlText
                  value={
                    textValue(diagnostic.url) ??
                    'Not recorded'
                  }
                />
              </td>

              <td className="px-4 py-3 text-xs text-slate-500">
                {formatDate(diagnostic.first_seen_at)}
              </td>

              <td className="px-4 py-3">
                <button
                  type="button"
                  onClick={() =>
                    onInspect({
                      title: 'Sitemap diagnostic',
                      subtitle:
                        diagnostic.code ??
                        'Original diagnostic record',
                      record: diagnostic,
                    })
                  }
                  className="rounded-md border border-slate-200 px-3 py-1.5 text-xs font-medium text-blue-700 hover:bg-blue-50"
                >
                  Inspect
                </button>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

// ============================================================
// EVIDENCE INSPECTOR
// ============================================================

function EvidenceInspector({
  inspection,
  onClose,
}: {
  inspection: InspectionRecord;
  onClose: () => void;
}) {
  return (
    <section
      aria-label="Evidence inspector"
      className="overflow-hidden rounded-xl border border-slate-200 bg-white shadow-sm"
    >
      <header className="flex items-start justify-between gap-3 border-b border-slate-200 p-5">
        <div className="min-w-0">
          <p className="text-[10px] font-semibold uppercase tracking-wide text-blue-600">
            Original persisted evidence
          </p>

          <h2 className="mt-2 text-sm font-semibold text-slate-900">
            {inspection.title}
          </h2>

          <p className="mt-1 break-all text-xs text-slate-500">
            {inspection.subtitle}
          </p>
        </div>

        <button
          type="button"
          aria-label="Close evidence inspector"
          onClick={onClose}
          className="flex h-8 w-8 shrink-0 items-center justify-center rounded-md border border-slate-200 hover:bg-slate-50"
        >
          <X size={17} />
        </button>
      </header>

      <div className="p-4">
        <pre className="max-h-[600px] overflow-auto whitespace-pre-wrap break-all rounded-lg bg-slate-950 p-4 font-mono text-[11px] leading-6 text-slate-100">
          {JSON.stringify(
            inspection.record,
            null,
            2,
          )}
        </pre>
      </div>
    </section>
  );
}

// ============================================================
// MAIN DASHBOARD
// ============================================================

export function SitemapsPage() {
  const [selectedAuditId, setSelectedAuditId] =
    useState('');

  const [activeTab, setActiveTab] =
    useState<DashboardTab>('pages');

  const [search, setSearch] =
    useState('');

  const [appliedSearch, setAppliedSearch] =
    useState('');

  const [discoveryFilter, setDiscoveryFilter] =
    useState<DiscoveryFilter>('all');

  const [indexability, setIndexability] =
    useState<IndexabilityFilter>('');

  const [httpStatus, setHttpStatus] =
    useState('');

  const [ruleId, setRuleId] =
    useState<string>('CHK-152');

  const [severity, setSeverity] =
    useState('');

  const [limit, setLimit] =
    useState<number>(50);

  const [offset, setOffset] =
    useState(0);

  const [auditOffset, setAuditOffset] =
    useState(0);

  const [inspection, setInspection] =
    useState<InspectionRecord | null>(null);

  // ----------------------------------------------------------
  // AUDITS
  // ----------------------------------------------------------

  const auditsQuery = useQuery({
    queryKey: [
      ...QUERY_KEY,
      'audits',
      auditOffset,
    ],

    queryFn: ({ signal }) =>
      auditApi.list<
        PaginatedResponse<AuditRecord>
      >(
        {
          include_archived: true,
          limit: 100,
          offset: auditOffset,
        },
        signal,
      ),

    staleTime: 30_000,
  });

  const audits = auditsQuery.data?.items ?? [];

  const activeAuditId =
    audits.some(
      (audit) =>
        audit.audit_id === selectedAuditId,
    )
      ? selectedAuditId
      : audits[0]?.audit_id ?? '';

  const selectedAudit = audits.find(
    (audit) =>
      audit.audit_id === activeAuditId,
  );

  // ----------------------------------------------------------
  // ARCHIVED PAGE INVENTORY
  // ----------------------------------------------------------

  const pagesQuery = useQuery({
    queryKey: [
      ...QUERY_KEY,
      activeAuditId,
      'pages',
      appliedSearch,
      indexability,
      httpStatus,
      limit,
      offset,
    ],

    queryFn: ({ signal }) =>
      pageApi.list<
        PaginatedResponse<PageRecord>
      >(
        activeAuditId,
        {
          search:
            appliedSearch || undefined,

          indexable:
            indexability === ''
              ? undefined
              : indexability === 'true',

          http_status:
            httpStatus
              ? Number(httpStatus)
              : undefined,

          sort_by: 'requested_url',
          sort_order: 'asc',

          limit,
          offset,
        },
        signal,
      ),

    enabled:
      Boolean(activeAuditId) &&
      activeTab === 'pages',

    staleTime: 10_000,
  });

  // ----------------------------------------------------------
  // SITEMAP FINDINGS
  // ----------------------------------------------------------

  const findingsQuery = useQuery({
    queryKey: [
      ...QUERY_KEY,
      activeAuditId,
      'findings',
      ruleId,
      severity,
      appliedSearch,
      limit,
      offset,
    ],

    queryFn: ({ signal }) =>
      apiRequest<
        PaginatedResponse<FindingRecord>
      >(
        `/audits/${encodeURIComponent(activeAuditId)}/findings`,
        {
          method: 'GET',

          query: {
            rule_id: ruleId,
            severity: severity || undefined,
            search: appliedSearch || undefined,
            limit,
            offset,
          },

          signal,
        },
      ),

    enabled:
      Boolean(activeAuditId) &&
      activeTab === 'findings',

    staleTime: 10_000,
  });

  // ----------------------------------------------------------
  // SITEMAP DIAGNOSTICS
  // ----------------------------------------------------------

  const diagnosticsQuery = useQuery({
    queryKey: [
      ...QUERY_KEY,
      activeAuditId,
      'diagnostics',
      severity,
      appliedSearch,
      limit,
      offset,
    ],

    queryFn: ({ signal }) =>
      apiRequest<
        PaginatedResponse<DiagnosticRecord>
      >(
        `/audits/${encodeURIComponent(activeAuditId)}/diagnostics`,
        {
          method: 'GET',

          query: {
            category: 'sitemap',
            severity: severity || undefined,
            search: appliedSearch || undefined,
            limit,
            offset,
          },

          signal,
        },
      ),

    enabled:
      Boolean(activeAuditId) &&
      activeTab === 'diagnostics',

    staleTime: 10_000,
  });

  // ----------------------------------------------------------
  // CURRENT SERVER PAGE STATISTICS
  // ----------------------------------------------------------

  const statistics = useMemo(() => {
    const records =
      pagesQuery.data?.items ?? [];

    const sitemapPages = records.filter(
      hasSitemapSource,
    );

    return {
      loaded: records.length,

      sitemapDiscovered:
        sitemapPages.length,

      non200:
        sitemapPages.filter(
          hasKnownNon200Status,
        ).length,

      nonIndexable:
        sitemapPages.filter(
          (page) =>
            getIndexability(page) === false,
        ).length,

      unknownSources:
        records.filter(
          (page) =>
            getDiscoverySources(
              page.discovery_sources,
            ).length === 0,
        ).length,
    };
  }, [pagesQuery.data]);

  // ----------------------------------------------------------
  // LOCAL DISCOVERY FILTER
  //
  // The pages API does not support a discovery-source
  // filter. This filter applies only to loaded records.
  // ----------------------------------------------------------

  const visiblePages = useMemo(() => {
    const records =
      pagesQuery.data?.items ?? [];

    if (discoveryFilter === 'sitemap') {
      return records.filter(
        hasSitemapSource,
      );
    }

    if (discoveryFilter === 'other') {
      return records.filter(
        (page) =>
          getDiscoverySources(
            page.discovery_sources,
          ).length > 0 &&
          !hasSitemapSource(page),
      );
    }

    if (discoveryFilter === 'unknown') {
      return records.filter(
        (page) =>
          getDiscoverySources(
            page.discovery_sources,
          ).length === 0,
      );
    }

    return records;
  }, [
    pagesQuery.data,
    discoveryFilter,
  ]);

  // ----------------------------------------------------------
  // ACTIVE QUERY STATE
  // ----------------------------------------------------------

  const activeQuery =
    activeTab === 'pages'
      ? pagesQuery
      : activeTab === 'findings'
        ? findingsQuery
        : diagnosticsQuery;

  // ----------------------------------------------------------
  // EVENT HANDLERS
  // ----------------------------------------------------------

  function resetPosition() {
    setOffset(0);
    setInspection(null);
  }

  function handleAuditChange(
    auditId: string,
  ) {
    setSelectedAuditId(auditId);
    resetPosition();
  }

  function handleTabChange(
    tab: DashboardTab,
  ) {
    setActiveTab(tab);
    setSearch('');
    setAppliedSearch('');
    setSeverity('');
    resetPosition();
  }

  function handleClearFilters() {
    setSearch('');
    setAppliedSearch('');
    setDiscoveryFilter('all');
    setIndexability('');
    setHttpStatus('');
    setSeverity('');
    resetPosition();
  }

  function handleRefresh() {
    void auditsQuery.refetch();

    if (activeAuditId) {
      void activeQuery.refetch();
    }
  }

  function handleAuditPageChange(
    nextOffset: number,
  ) {
    setAuditOffset(nextOffset);
    setSelectedAuditId('');
    resetPosition();
  }

  // ----------------------------------------------------------
  // RENDER
  // ----------------------------------------------------------

  return (
    <main className="mx-auto w-full max-w-[1600px] space-y-6 p-5 sm:p-6 lg:p-8">

      {/* PAGE HEADER */}

      <header className="flex flex-col justify-between gap-4 sm:flex-row sm:items-start">
        <div className="flex items-center gap-3">
          <div className="flex h-11 w-11 items-center justify-center rounded-xl bg-blue-50 text-blue-600">
            <Network size={22} />
          </div>

          <div>
            <h1 className="text-2xl font-semibold tracking-tight text-slate-900">
              Sitemaps
            </h1>

            <p className="mt-1 text-xs text-slate-500">
              Inspect XML sitemap discovery, archived URL evidence
              and sitemap-related findings.
            </p>
          </div>
        </div>

        <button
          type="button"
          onClick={handleRefresh}
          disabled={
            auditsQuery.isFetching ||
            activeQuery.isFetching
          }
          className="inline-flex h-9 items-center justify-center gap-2 rounded-lg border border-slate-200 bg-white px-3 text-xs font-medium text-slate-600 hover:bg-slate-50 disabled:opacity-50"
        >
          <RefreshCw
            size={14}
            className={
              auditsQuery.isFetching ||
              activeQuery.isFetching
                ? 'animate-spin'
                : ''
            }
          />

          Refresh
        </button>
      </header>

      {/* AUDIT SELECTOR */}

      <section className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
        <h2 className="text-sm font-semibold text-slate-900">
          Selected audit
        </h2>

        <p className="mt-1 text-xs text-slate-500">
          Select a saved website audit.
        </p>

        {auditsQuery.isLoading ? (
          <LoadingState />
        ) : auditsQuery.isError ? (
          <ErrorState
            error={auditsQuery.error}
            onRetry={() => {
              void auditsQuery.refetch();
            }}
          />
        ) : audits.length === 0 ? (
          <EmptyState
            title="No audits available on this page"
            description="Create an audit or return to an earlier audit-list page."
          />
        ) : (
          <div className="mt-4">
            <label
              htmlFor="sitemaps-audit"
              className="mb-2 block text-xs font-medium text-slate-600"
            >
              Website audit
            </label>

            <select
              id="sitemaps-audit"
              value={activeAuditId}
              onChange={(event) =>
                handleAuditChange(
                  event.target.value,
                )
              }
              className="h-11 w-full rounded-lg border border-slate-200 bg-white px-3 text-xs text-slate-700 outline-none focus:border-blue-400"
            >
              {audits.map((audit) => (
                <option
                  key={audit.audit_id}
                  value={audit.audit_id}
                >
                  {getAuditLabel(audit)}
                  {' — '}
                  {audit.audit_id}
                </option>
              ))}
            </select>

            {selectedAudit && (
              <div className="mt-3 flex flex-wrap items-center justify-between gap-2">
                <span className="break-all text-xs text-slate-500">
                  {getAuditLabel(selectedAudit)}
                </span>

                <span className="rounded-full bg-slate-100 px-2.5 py-1 text-[10px] font-medium text-slate-600">
                  {formatLabel(selectedAudit.status)}
                </span>
              </div>
            )}
          </div>
        )}

        {auditsQuery.data && (
          <div className="mt-4 flex flex-wrap items-center justify-between gap-3 border-t border-slate-100 pt-3">
            <span className="text-xs text-slate-500">
              {formatNumber(auditsQuery.data.total)} saved audits
            </span>

            <div className="flex items-center gap-2">
              <button
                type="button"
                disabled={
                  auditOffset === 0 ||
                  auditsQuery.isFetching
                }
                onClick={() =>
                  handleAuditPageChange(
                    Math.max(0, auditOffset - 100),
                  )
                }
                className="rounded-md border border-slate-200 px-3 py-1.5 text-xs disabled:opacity-40"
              >
                Previous audits
              </button>

              <button
                type="button"
                disabled={
                  !auditsQuery.data.has_more ||
                  auditsQuery.isFetching
                }
                onClick={() =>
                  handleAuditPageChange(
                    auditOffset + 100,
                  )
                }
                className="rounded-md border border-slate-200 px-3 py-1.5 text-xs disabled:opacity-40"
              >
                Next audits
              </button>
            </div>
          </div>
        )}
      </section>

      {/* ACTIVE AUDIT CONTENT */}

      {activeAuditId && (
        <>
          <IntegrationNotice />

          {/* NAVIGATION TABS */}

          <nav
            aria-label="Sitemap dashboard sections"
            className="flex flex-wrap gap-2 border-b border-slate-200 pb-3"
          >
            {(
              [
                {
                  id: 'pages',
                  label: 'URL inventory',
                },
                {
                  id: 'findings',
                  label: 'Sitemap findings',
                },
                {
                  id: 'diagnostics',
                  label: 'Diagnostics',
                },
              ] as const
            ).map((tab) => (
              <button
                key={tab.id}
                type="button"
                aria-pressed={activeTab === tab.id}
                onClick={() =>
                  handleTabChange(tab.id)
                }
                className={[
                  'rounded-lg px-4 py-2.5',
                  'text-xs font-semibold transition-colors',
                  activeTab === tab.id
                    ? 'bg-blue-600 text-white'
                    : 'bg-white text-slate-600 hover:bg-slate-100',
                ].join(' ')}
              >
                {tab.label}
              </button>
            ))}
          </nav>

          {/* PAGE METRICS */}

          {activeTab === 'pages' && (
            <section>
              <div className="mb-4">
                <h2 className="text-sm font-semibold text-slate-900">
                  Sitemap discovery evidence
                </h2>

                <p className="mt-1 text-xs leading-5 text-slate-500">
                  Discovery metrics below describe only the
                  currently loaded server page, not the complete
                  website sitemap.
                </p>
              </div>

              <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
                <MetricCard
                  label="Matching archived pages"
                  value={formatNumber(
                    pagesQuery.data?.total,
                  )}
                  description="Total archived page records matching server-side filters."
                  icon={<Globe size={20} />}
                />

                <MetricCard
                  label="Sitemap-discovered pages"
                  value={formatNumber(
                    pagesQuery.data
                      ? statistics.sitemapDiscovered
                      : undefined,
                  )}
                  description="Loaded records with an explicit sitemap discovery source."
                  icon={<FileCode2 size={20} />}
                />

                <MetricCard
                  label="Non-200 sitemap pages"
                  value={formatNumber(
                    pagesQuery.data
                      ? statistics.non200
                      : undefined,
                  )}
                  description="Loaded sitemap-discovered records with a known non-200 HTTP status."
                  icon={<AlertTriangle size={20} />}
                />

                <MetricCard
                  label="Non-indexable sitemap pages"
                  value={formatNumber(
                    pagesQuery.data
                      ? statistics.nonIndexable
                      : undefined,
                  )}
                  description="Loaded sitemap-discovered records explicitly marked non-indexable."
                  icon={<AlertCircle size={20} />}
                />
              </div>
            </section>
          )}

          {/* FILTERS */}

          <section className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
            <div className="mb-4 flex items-center justify-between gap-3">
              <h2 className="text-sm font-semibold text-slate-800">
                Filters
              </h2>

              <button
                type="button"
                onClick={handleClearFilters}
                className="text-xs font-medium text-blue-600 hover:underline"
              >
                Clear filters
              </button>
            </div>

            <form
              onSubmit={(event) => {
                event.preventDefault();
                setAppliedSearch(search.trim());
                resetPosition();
              }}
              className="flex flex-col gap-2 sm:flex-row"
            >
              <div className="relative flex-1">
                <Search
                  size={15}
                  className="absolute left-3 top-1/2 -translate-y-1/2 text-slate-400"
                />

                <input
                  type="search"
                  aria-label="Search audit records"
                  value={search}
                  maxLength={500}
                  onChange={(event) =>
                    setSearch(event.target.value)
                  }
                  placeholder={
                    activeTab === 'pages'
                      ? 'Search URL or title...'
                      : 'Search records...'
                  }
                  className="h-10 w-full rounded-lg border border-slate-200 pl-9 pr-3 text-xs outline-none focus:border-blue-400"
                />
              </div>

              <button
                type="submit"
                className="rounded-lg bg-blue-600 px-4 py-2 text-xs font-semibold text-white hover:bg-blue-700"
              >
                Search
              </button>
            </form>

            <div className="mt-4 grid grid-cols-1 gap-3 sm:grid-cols-2 xl:grid-cols-3">

              {/* PAGE FILTERS */}

              {activeTab === 'pages' && (
                <>
                  <label className="block text-xs text-slate-600">
                    Discovery source — loaded records

                    <select
                      value={discoveryFilter}
                      onChange={(event) => {
                        setDiscoveryFilter(
                          event.target.value as DiscoveryFilter,
                        );

                        setInspection(null);
                      }}
                      className="mt-2 h-10 w-full rounded-lg border border-slate-200 bg-white px-3 text-xs"
                    >
                      <option value="all">
                        All loaded records
                      </option>

                      <option value="sitemap">
                        Sitemap source recorded
                      </option>

                      <option value="other">
                        Other recorded sources
                      </option>

                      <option value="unknown">
                        Discovery source unknown
                      </option>
                    </select>
                  </label>

                  <label className="block text-xs text-slate-600">
                    HTTP status

                    <select
                      value={httpStatus}
                      onChange={(event) => {
                        setHttpStatus(
                          event.target.value,
                        );

                        resetPosition();
                      }}
                      className="mt-2 h-10 w-full rounded-lg border border-slate-200 bg-white px-3 text-xs"
                    >
                      <option value="">
                        All HTTP statuses
                      </option>

                      {[
                        200,
                        201,
                        204,
                        301,
                        302,
                        307,
                        308,
                        400,
                        401,
                        403,
                        404,
                        410,
                        429,
                        500,
                        502,
                        503,
                        504,
                      ].map((status) => (
                        <option
                          key={status}
                          value={status}
                        >
                          HTTP {status}
                        </option>
                      ))}
                    </select>
                  </label>

                  <label className="block text-xs text-slate-600">
                    Indexability

                    <select
                      value={indexability}
                      onChange={(event) => {
                        setIndexability(
                          event.target.value as IndexabilityFilter,
                        );

                        resetPosition();
                      }}
                      className="mt-2 h-10 w-full rounded-lg border border-slate-200 bg-white px-3 text-xs"
                    >
                      <option value="">
                        All records
                      </option>

                      <option value="true">
                        Indexable
                      </option>

                      <option value="false">
                        Not indexable
                      </option>
                    </select>
                  </label>
                </>
              )}

              {/* FINDING RULE FILTER */}

              {activeTab === 'findings' && (
                <label className="block text-xs text-slate-600">
                  Sitemap checklist rule

                  <select
                    value={ruleId}
                    onChange={(event) => {
                      setRuleId(event.target.value);
                      resetPosition();
                    }}
                    className="mt-2 h-10 w-full rounded-lg border border-slate-200 bg-white px-3 text-xs"
                  >
                    {SITEMAP_RULES.map((rule) => (
                      <option
                        key={rule.id}
                        value={rule.id}
                      >
                        {rule.id} — {rule.label}
                      </option>
                    ))}
                  </select>
                </label>
              )}

              {/* SEVERITY FILTER */}

              {activeTab !== 'pages' && (
                <label className="block text-xs text-slate-600">
                  Severity

                  <select
                    value={severity}
                    onChange={(event) => {
                      setSeverity(event.target.value);
                      resetPosition();
                    }}
                    className="mt-2 h-10 w-full rounded-lg border border-slate-200 bg-white px-3 text-xs"
                  >
                    <option value="">
                      All severities
                    </option>

                    <option value="critical">
                      Critical
                    </option>

                    <option value="high">
                      High
                    </option>

                    <option value="medium">
                      Medium
                    </option>

                    <option value="low">
                      Low
                    </option>

                    <option value="info">
                      Info
                    </option>
                  </select>
                </label>
              )}
            </div>

            {activeTab === 'pages' && (
              <p className="mt-3 text-[11px] leading-5 text-slate-500">
                Search, HTTP status and indexability use
                server-side filtering. Discovery-source filtering
                applies only to the currently loaded records.
              </p>
            )}
          </section>

          {/* ACTIVE TABLE */}

          <section className="overflow-hidden rounded-xl border border-slate-200 bg-white shadow-sm">
            <header className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-200 p-4">
              <div>
                <h2 className="text-sm font-semibold text-slate-900">
                  {activeTab === 'pages'
                    ? 'Archived URL inventory'
                    : activeTab === 'findings'
                      ? 'Sitemap checklist findings'
                      : 'Sitemap diagnostics'}
                </h2>

                <p className="mt-1 text-[11px] text-slate-500">
                  {activeTab === 'pages'
                    ? pagesQuery.data
                      ? `${visiblePages.length} visible of ${statistics.loaded} loaded records; ${statistics.unknownSources} with unknown discovery sources.`
                      : 'Archived page records and discovery evidence.'
                    : activeTab === 'findings'
                      ? 'Original findings, without changing their classification.'
                      : 'Persisted diagnostics in the sitemap category.'}
                </p>
              </div>

              {activeQuery.isFetching && (
                <span className="inline-flex items-center gap-2 text-xs text-slate-500">
                  <Loader2
                    size={13}
                    className="animate-spin"
                  />

                  Updating
                </span>
              )}
            </header>

            {activeQuery.isLoading ? (
              <LoadingState />
            ) : activeQuery.isError ? (
              <ErrorState
                error={activeQuery.error}
                onRetry={() => {
                  void activeQuery.refetch();
                }}
              />
            ) : (
              <>
                {activeTab === 'pages' && (
                  <PageInventoryTable
                    pages={visiblePages}
                    onInspect={setInspection}
                  />
                )}

                {activeTab === 'findings' && (
                  <FindingsTable
                    findings={
                      findingsQuery.data?.items ?? []
                    }
                    onInspect={setInspection}
                  />
                )}

                {activeTab === 'diagnostics' && (
                  <DiagnosticsTable
                    diagnostics={
                      diagnosticsQuery.data?.items ?? []
                    }
                    onInspect={setInspection}
                  />
                )}

                {activeQuery.data && (
                  <Pagination
                    total={activeQuery.data.total}
                    offset={offset}
                    limit={limit}
                    hasMore={
                      activeQuery.data.has_more
                    }
                    disabled={
                      activeQuery.isFetching
                    }
                    onOffsetChange={(value) => {
                      setOffset(value);
                      setInspection(null);
                    }}
                    onLimitChange={(value) => {
                      setLimit(value);
                      resetPosition();
                    }}
                  />
                )}
              </>
            )}
          </section>

          {/* EVIDENCE INSPECTOR */}

          {inspection && (
            <EvidenceInspector
              inspection={inspection}
              onClose={() =>
                setInspection(null)
              }
            />
          )}

          {/* DATA AVAILABILITY */}

          <section className="rounded-xl border border-slate-200 bg-white p-5">
            <div className="flex items-center gap-2">
              <CheckCircle2
                size={17}
                className="text-slate-500"
              />

              <h2 className="text-sm font-semibold text-slate-800">
                Sitemap data availability
              </h2>
            </div>

            <div className="mt-4 overflow-x-auto">
              <table className="w-full min-w-[500px] text-left">
                <thead>
                  <tr className="border-b border-slate-200">
                    <th className="px-2 py-3 text-xs font-semibold text-slate-500">
                      Capability
                    </th>

                    <th className="px-2 py-3 text-xs font-semibold text-slate-500">
                      Data source
                    </th>
                  </tr>
                </thead>

                <tbody className="divide-y divide-slate-100">
                  {[
                    [
                      'Archived page discovery sources',
                      'Pages API',
                    ],
                    [
                      'Page HTTP status',
                      'Pages API',
                    ],
                    [
                      'Page indexability',
                      'Pages API',
                    ],
                    [
                      'Page canonical URL',
                      'Pages API',
                    ],
                    [
                      'Sitemap checklist findings',
                      'Findings API, when persisted',
                    ],
                    [
                      'Sitemap diagnostics',
                      'Diagnostics API, when persisted',
                    ],
                    [
                      'Complete sitemap file inventory',
                      'Dedicated integration required',
                    ],
                    [
                      'Parent and child sitemap mapping',
                      'Dedicated integration required',
                    ],
                    [
                      'Original sitemap lastmod values',
                      'Dedicated integration required',
                    ],
                    [
                      'Rejected or uncrawled sitemap URLs',
                      'Dedicated integration required',
                    ],
                    [
                      'Duplicate XML sitemap entries',
                      'Dedicated integration required',
                    ],
                    [
                      'Complete sitemap coverage percentage',
                      'Dedicated integration required',
                    ],
                  ].map(([capability, source]) => (
                    <tr key={capability}>
                      <td className="px-2 py-3 text-xs text-slate-700">
                        {capability}
                      </td>

                      <td className="px-2 py-3 text-xs text-slate-500">
                        {source}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </section>
        </>
      )}

      {/* FOOTER */}

      <footer className="flex flex-wrap items-center justify-between gap-3 border-t border-slate-200 pt-4">
        <div className="flex items-center gap-2 text-[11px] text-slate-400">
          <FileText size={14} />

          XML sitemap discovery and persisted audit evidence
        </div>

        <span className="text-[11px] text-slate-400">
          SEO Auditor · Sitemaps
        </span>
      </footer>
    </main>
  );
}

export default SitemapsPage;
