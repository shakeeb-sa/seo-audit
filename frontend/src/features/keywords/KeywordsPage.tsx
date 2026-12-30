
/**
 * SEO Auditor — Keywords Dashboard
 *
 * File:
 * frontend/src/features/keywords/KeywordsPage.tsx
 *
 * Existing backend:
 * - analysis/keyword_intelligence.py
 * - analysis/content_analysis.py
 * - api/routes/pages.py
 * - api/routes/audits.py
 * - frontend/src/lib/api-client.ts
 *
 * Existing API endpoints:
 * GET /api/audits
 * GET /api/audits/{audit_id}/pages
 *
 * IMPORTANT:
 * The uploaded backend does not yet expose a dedicated
 * keyword-intelligence API or persisted keyword results.
 *
 * This page therefore displays actual page inventory data
 * and clearly identifies unavailable keyword analytics.
 * It does not fabricate keyword metrics.
 */

import {
  useCallback,
  useMemo,
  useState,
  type ReactNode,
} from 'react';

import {
  useQuery,
} from '@tanstack/react-query';

import {
  Activity,
  AlertCircle,
  ArrowDown,
  ArrowDownUp,
  ArrowUp,
  CheckCircle2,
  ChevronLeft,
  ChevronRight,
  ChevronsLeft,
  ChevronsRight,
  FileText,
  Info,
  KeyRound,
  Loader2,
  RefreshCw,
  Search,
  ShieldAlert,
  Tag,
} from 'lucide-react';

import {
  auditApi,
  pageApi,
  type QueryParams,
} from '../../lib/api-client';

// ============================================================
// CONSTANTS
// ============================================================

const QUERY_KEY = ['keywords-dashboard'] as const;

const DEFAULT_PAGE_SIZE = 50;

const PAGE_SIZE_OPTIONS = [
  25,
  50,
  100,
  250,
  500,
  1000,
] as const;

type SortField =
  | 'requested_url'
  | 'word_count';

type SortOrder = 'asc' | 'desc';

// ============================================================
// API TYPES
// ============================================================

interface AuditRecord {
  audit_id: string;
  target?: string | null;
  normalized_site?: string | null;
  status?: string | null;
  created_at?: string | null;
  archived?: boolean;
}

interface AuditListResponse {
  items: AuditRecord[];
  total: number;
  limit: number;
  offset: number;
  has_more: boolean;
}

interface PageRecord {
  page_id: string;
  audit_id?: string;

  requested_url?: string | null;
  normalized_url?: string | null;
  final_url?: string | null;

  page_type?: string | null;

  http_status?: number | null;

  indexability?: string | null;
  is_indexable?: boolean | null;

  title?: string | null;
  meta_description?: string | null;

  h1?: unknown;

  word_count?: number | null;

  first_seen_at?: string | null;
  fetched_at?: string | null;
}

interface PageListResponse {
  audit_id: string;
  items: PageRecord[];
  total: number;
  limit: number;
  offset: number;
  has_more: boolean;
}

interface PageFilters {
  search: string;
  pageType: string;
  indexability: string;
}

interface PageStatistics {
  total: number;
  withTitle: number;
  withDescription: number;
  withH1: number;
  withWordCount: number;
}

// ============================================================
// HELPERS
// ============================================================

function formatNumber(
  value: number | null | undefined,
): string {
  if (
    value === null ||
    value === undefined ||
    !Number.isFinite(value)
  ) {
    return '—';
  }

  return new Intl.NumberFormat().format(value);
}

function getString(
  value: unknown,
): string | null {
  if (
    typeof value === 'string' &&
    value.trim()
  ) {
    return value.trim();
  }

  return null;
}

function getH1Text(
  value: unknown,
): string[] {
  if (typeof value === 'string') {
    return value.trim()
      ? [value.trim()]
      : [];
  }

  if (Array.isArray(value)) {
    return value
      .map((item) => {
        if (typeof item === 'string') {
          return item.trim();
        }

        if (
          typeof item === 'object' &&
          item !== null &&
          'text' in item
        ) {
          return getString(
            (item as { text?: unknown }).text,
          ) ?? '';
        }

        return '';
      })
      .filter(Boolean);
  }

  return [];
}

function getAuditTarget(
  audit: AuditRecord,
): string {
  return (
    audit.target ??
    audit.normalized_site ??
    audit.audit_id
  );
}

function getPageUrl(
  page: PageRecord,
): string {
  return (
    page.final_url ??
    page.normalized_url ??
    page.requested_url ??
    'URL unavailable'
  );
}

function getErrorMessage(
  error: unknown,
): string {
  return error instanceof Error
    ? error.message
    : 'An unexpected API error occurred.';
}

function formatLabel(
  value: string,
): string {
  return value
    .replace(/([a-z])([A-Z])/g, '$1 $2')
    .replace(/[-_]/g, ' ')
    .replace(/\b\w/g, (character) =>
      character.toUpperCase(),
    );
}

function getIndexabilityLabel(
  page: PageRecord,
): string {
  if (typeof page.is_indexable === 'boolean') {
    return page.is_indexable
      ? 'Indexable'
      : 'Not indexable';
  }

  return page.indexability
    ? formatLabel(page.indexability)
    : 'Unknown';
}

function getIndexabilityClasses(
  page: PageRecord,
): string {
  if (page.is_indexable === true) {
    return 'bg-green-50 text-green-700';
  }

  if (page.is_indexable === false) {
    return 'bg-amber-50 text-amber-700';
  }

  return 'bg-slate-100 text-slate-500';
}

function getPercentage(
  numerator: number,
  denominator: number,
): string {
  if (denominator <= 0) {
    return '—';
  }

  return `${(
    numerator / denominator * 100
  ).toFixed(1)}%`;
}

// ============================================================
// METRIC CARD
// ============================================================

function MetricCard({
  label,
  value,
  description,
  icon,
  variant = 'blue',
}: {
  label: string;
  value: string;
  description: string;
  icon: ReactNode;
  variant?: 'blue' | 'green' | 'amber' | 'purple';
}) {
  const variants = {
    blue: 'bg-blue-50 text-blue-600',
    green: 'bg-green-50 text-green-600',
    amber: 'bg-amber-50 text-amber-600',
    purple: 'bg-purple-50 text-purple-600',
  };

  return (
    <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0">
          <p className="text-xs font-medium text-slate-500">
            {label}
          </p>

          <p className="mt-3 text-2xl font-semibold tracking-tight text-slate-900">
            {value}
          </p>
        </div>

        <div
          className={[
            'flex h-10 w-10 shrink-0 items-center justify-center',
            'rounded-xl',
            variants[variant],
          ].join(' ')}
        >
          {icon}
        </div>
      </div>

      <p className="mt-3 text-[11px] leading-5 text-slate-400">
        {description}
      </p>
    </div>
  );
}

// ============================================================
// SECTION HEADER
// ============================================================

function SectionHeader({
  title,
  description,
}: {
  title: string;
  description?: string;
}) {
  return (
    <div className="mb-4">
      <h2 className="text-sm font-semibold text-slate-900">
        {title}
      </h2>

      {description && (
        <p className="mt-1 text-xs leading-5 text-slate-500">
          {description}
        </p>
      )}
    </div>
  );
}

// ============================================================
// EMPTY STATE
// ============================================================

function EmptyState({
  title,
  description,
  icon,
}: {
  title: string;
  description: string;
  icon?: ReactNode;
}) {
  return (
    <div className="flex min-h-48 flex-col items-center justify-center px-6 py-10 text-center">
      <div className="flex h-12 w-12 items-center justify-center rounded-xl bg-slate-100 text-slate-500">
        {icon ?? <KeyRound size={22} />}
      </div>

      <h3 className="mt-4 text-sm font-semibold text-slate-800">
        {title}
      </h3>

      <p className="mt-2 max-w-md text-xs leading-5 text-slate-500">
        {description}
      </p>
    </div>
  );
}

// ============================================================
// ERROR STATE
// ============================================================

function InlineError({
  title,
  message,
  onRetry,
}: {
  title: string;
  message: string;
  onRetry?: () => void;
}) {
  return (
    <div
      role="alert"
      className="flex items-start gap-3 rounded-xl border border-red-200 bg-red-50 p-4"
    >
      <AlertCircle
        size={18}
        className="mt-0.5 shrink-0 text-red-600"
      />

      <div className="min-w-0 flex-1">
        <p className="text-xs font-semibold text-red-800">
          {title}
        </p>

        <p className="mt-1 break-words text-xs leading-5 text-red-700">
          {message}
        </p>

        {onRetry && (
          <button
            type="button"
            onClick={onRetry}
            className="mt-3 text-xs font-semibold text-red-800 underline"
          >
            Retry
          </button>
        )}
      </div>
    </div>
  );
}

// ============================================================
// KEYWORD INTEGRATION NOTICE
// ============================================================

function KeywordIntegrationNotice() {
  return (
    <section className="rounded-xl border border-amber-200 bg-amber-50/60 p-5">
      <div className="flex items-start gap-3">
        <ShieldAlert
          size={19}
          className="mt-0.5 shrink-0 text-amber-700"
        />

        <div className="min-w-0">
          <h2 className="text-sm font-semibold text-amber-900">
            Keyword intelligence API integration required
          </h2>

          <p className="mt-2 text-xs leading-6 text-amber-800">
            Your Python keyword intelligence engine already
            calculates keyword frequency, density, keyword-to-page
            mappings, topic candidates and potential cannibalization.
            However, the current FastAPI application does not expose
            these results through a dedicated keyword endpoint.
          </p>

          <div className="mt-4 rounded-lg border border-amber-200 bg-white/70 p-3">
            <p className="text-[10px] font-semibold uppercase tracking-wide text-amber-900">
              Existing backend engine
            </p>

            <code className="mt-2 block break-all text-xs text-slate-700">
              analysis/keyword_intelligence.py
            </code>

            <p className="mt-3 text-[10px] font-semibold uppercase tracking-wide text-amber-900">
              Required integration
            </p>

            <ul className="mt-2 space-y-1.5 text-[11px] leading-5 text-slate-700">
              <li>1. Execute keyword analysis against archived page records.</li>
              <li>2. Persist versioned keyword results for each audit.</li>
              <li>3. Expose paginated keyword and page mappings through FastAPI.</li>
              <li>4. Expose topic and cannibalization candidates with evidence.</li>
              <li>5. Connect the resulting API to this dashboard.</li>
            </ul>
          </div>

          <p className="mt-3 text-[11px] leading-5 text-amber-900">
            Search volume and ranking positions must remain unavailable
            unless actual Search Console or other verified external
            evidence is supplied. Keyword density is descriptive,
            not a Google ranking score.
          </p>
        </div>
      </div>
    </section>
  );
}

// ============================================================
// FILTER BAR
// ============================================================

function FilterBar({
  filters,
  onChange,
  onClear,
}: {
  filters: PageFilters;
  onChange: (filters: PageFilters) => void;
  onClear: () => void;
}) {
  const hasFilters =
    Boolean(filters.search.trim()) ||
    Boolean(filters.pageType) ||
    Boolean(filters.indexability);

  return (
    <section className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
      <div className="mb-4 flex items-center justify-between gap-3">
        <div className="flex items-center gap-2">
          <Search
            size={15}
            className="text-slate-500"
          />

          <h3 className="text-xs font-semibold text-slate-800">
            Page inventory filters
          </h3>
        </div>

        {hasFilters && (
          <button
            type="button"
            onClick={onClear}
            className="text-[11px] font-medium text-blue-600 hover:text-blue-800"
          >
            Clear filters
          </button>
        )}
      </div>

      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
        <div>
          <label
            htmlFor="keywords-page-search"
            className="mb-1.5 block text-[10px] font-semibold text-slate-500"
          >
            Search URL or page title
          </label>

          <div className="relative">
            <Search
              size={14}
              className="absolute left-3 top-1/2 -translate-y-1/2 text-slate-400"
            />

            <input
              id="keywords-page-search"
              type="search"
              maxLength={500}
              value={filters.search}
              onChange={(event) =>
                onChange({
                  ...filters,
                  search: event.target.value,
                })
              }
              placeholder="Search URLs and titles..."
              className="h-10 w-full rounded-lg border border-slate-200 bg-white pl-9 pr-3 text-xs text-slate-700 outline-none focus:border-blue-400 focus:ring-2 focus:ring-blue-100"
            />
          </div>
        </div>

        <div>
          <label
            htmlFor="keywords-page-type"
            className="mb-1.5 block text-[10px] font-semibold text-slate-500"
          >
            Page type
          </label>

          <select
            id="keywords-page-type"
            value={filters.pageType}
            onChange={(event) =>
              onChange({
                ...filters,
                pageType: event.target.value,
              })
            }
            className="h-10 w-full rounded-lg border border-slate-200 bg-white px-3 text-xs text-slate-700 outline-none focus:border-blue-400"
          >
            <option value="">All page types</option>
            <option value="html">HTML</option>
            <option value="product">Product</option>
            <option value="category">Category</option>
            <option value="article">Article</option>
            <option value="blog">Blog</option>
            <option value="homepage">Homepage</option>
          </select>
        </div>

        <div>
          <label
            htmlFor="keywords-indexability"
            className="mb-1.5 block text-[10px] font-semibold text-slate-500"
          >
            Indexability
          </label>

          <select
            id="keywords-indexability"
            value={filters.indexability}
            onChange={(event) =>
              onChange({
                ...filters,
                indexability: event.target.value,
              })
            }
            className="h-10 w-full rounded-lg border border-slate-200 bg-white px-3 text-xs text-slate-700 outline-none focus:border-blue-400"
          >
            <option value="">All pages</option>
            <option value="true">Indexable</option>
            <option value="false">Not indexable</option>
          </select>
        </div>
      </div>

      <p className="mt-3 text-[10px] leading-5 text-slate-400">
        URL and title search, page type and indexability filters
        are provided by the existing pages API.
      </p>
    </section>
  );
}

// ============================================================
// SORT HEADER
// ============================================================

function SortHeader({
  label,
  active,
  order,
  onClick,
}: {
  label: string;
  active: boolean;
  order: SortOrder;
  onClick: () => void;
}) {
  return (
    <button
      type="button"
      onClick={onClick}
      className="inline-flex items-center gap-1.5 text-[10px] font-semibold uppercase tracking-wide text-slate-500 hover:text-slate-900"
    >
      {label}

      {active ? (
        order === 'asc'
          ? <ArrowUp size={12} />
          : <ArrowDown size={12} />
      ) : (
        <ArrowDownUp
          size={12}
          className="opacity-40"
        />
      )}
    </button>
  );
}

// ============================================================
// PAGE TABLE
// ============================================================

function PageTable({
  pages,
  loading,
  sortBy,
  sortOrder,
  onSort,
}: {
  pages: PageRecord[];
  loading: boolean;
  sortBy: SortField;
  sortOrder: SortOrder;
  onSort: (field: SortField) => void;
}) {
  if (loading) {
    return (
      <div
        role="status"
        className="space-y-3 p-5"
      >
        {[1, 2, 3, 4, 5].map((item) => (
          <div
            key={item}
            className="h-16 animate-pulse rounded-lg bg-slate-100"
          />
        ))}
      </div>
    );
  }

  if (pages.length === 0) {
    return (
      <EmptyState
        title="No pages found"
        description="No page records match the selected audit and filters."
        icon={<FileText size={22} />}
      />
    );
  }

  return (
    <div className="overflow-x-auto">
      <table className="w-full min-w-[1000px] border-collapse text-left">
        <thead>
          <tr className="border-b border-slate-200 bg-slate-50/80">
            <th className="px-4 py-3">
              <span className="text-[10px] font-semibold uppercase tracking-wide text-slate-500">
                Page
              </span>
            </th>

            <th className="px-4 py-3">
              <span className="text-[10px] font-semibold uppercase tracking-wide text-slate-500">
                Title
              </span>
            </th>

            <th className="px-4 py-3">
              <span className="text-[10px] font-semibold uppercase tracking-wide text-slate-500">
                H1
              </span>
            </th>

            <th className="px-4 py-3">
              <SortHeader
                label="Word count"
                active={sortBy === 'word_count'}
                order={sortOrder}
                onClick={() => onSort('word_count')}
              />
            </th>

            <th className="px-4 py-3">
              <span className="text-[10px] font-semibold uppercase tracking-wide text-slate-500">
                Page type
              </span>
            </th>

            <th className="px-4 py-3">
              <span className="text-[10px] font-semibold uppercase tracking-wide text-slate-500">
                Indexability
              </span>
            </th>

            <th className="px-4 py-3">
              <SortHeader
                label="URL"
                active={sortBy === 'requested_url'}
                order={sortOrder}
                onClick={() => onSort('requested_url')}
              />
            </th>
          </tr>
        </thead>

        <tbody className="divide-y divide-slate-100">
          {pages.map((page) => {
            const h1Values = getH1Text(page.h1);

            return (
              <tr
                key={page.page_id}
                className="transition-colors hover:bg-slate-50"
              >
                <td className="px-4 py-3">
                  <p className="text-xs font-semibold text-slate-800">
                    {page.page_id}
                  </p>

                  <p className="mt-1 text-[10px] text-slate-400">
                    HTTP {page.http_status ?? 'Unknown'}
                  </p>
                </td>

                <td className="max-w-[220px] px-4 py-3">
                  <p
                    className="truncate text-xs text-slate-700"
                    title={page.title ?? ''}
                  >
                    {page.title || 'No title'}
                  </p>

                  <p className="mt-1 text-[10px] text-slate-400">
                    {page.meta_description
                      ? 'Description available'
                      : 'No description'}
                  </p>
                </td>

                <td className="max-w-[180px] px-4 py-3">
                  <p
                    className="truncate text-xs text-slate-700"
                    title={h1Values.join(', ')}
                  >
                    {h1Values[0] ?? 'No H1'}
                  </p>

                  {h1Values.length > 1 && (
                    <p className="mt-1 text-[10px] text-amber-600">
                      {h1Values.length} H1 elements
                    </p>
                  )}
                </td>

                <td className="px-4 py-3">
                  <span className="text-xs font-semibold tabular-nums text-slate-700">
                    {formatNumber(page.word_count)}
                  </span>
                </td>

                <td className="px-4 py-3">
                  <span className="rounded-md bg-slate-100 px-2 py-1 text-[10px] text-slate-600">
                    {page.page_type
                      ? formatLabel(page.page_type)
                      : 'Unknown'}
                  </span>
                </td>

                <td className="px-4 py-3">
                  <span
                    className={[
                      'rounded-full px-2.5 py-1 text-[10px] font-semibold',
                      getIndexabilityClasses(page),
                    ].join(' ')}
                  >
                    {getIndexabilityLabel(page)}
                  </span>
                </td>

                <td className="max-w-[260px] px-4 py-3">
                  <a
                    href={getPageUrl(page)}
                    target="_blank"
                    rel="noreferrer"
                    title={getPageUrl(page)}
                    className="block truncate text-xs text-blue-700 hover:underline"
                  >
                    {getPageUrl(page)}
                  </a>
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
// PAGINATION
// ============================================================

function Pagination({
  total,
  limit,
  offset,
  onPageChange,
  onPageSizeChange,
  disabled,
}: {
  total: number;
  limit: number;
  offset: number;
  onPageChange: (offset: number) => void;
  onPageSizeChange: (limit: number) => void;
  disabled: boolean;
}) {
  const totalPages = Math.max(
    1,
    Math.ceil(total / limit),
  );

  const currentPage = Math.min(
    totalPages,
    Math.floor(offset / limit) + 1,
  );

  const firstRecord =
    total === 0 ? 0 : offset + 1;

  const lastRecord = Math.min(
    offset + limit,
    total,
  );

  return (
    <div className="flex flex-col justify-between gap-4 border-t border-slate-200 px-4 py-4 sm:flex-row sm:items-center">
      <div className="flex flex-wrap items-center gap-3">
        <p className="text-[11px] text-slate-500">
          Showing{' '}
          <strong className="text-slate-700">
            {formatNumber(firstRecord)}–{formatNumber(lastRecord)}
          </strong>{' '}
          of{' '}
          <strong className="text-slate-700">
            {formatNumber(total)}
          </strong>{' '}
          pages
        </p>

        <div className="flex items-center gap-2">
          <label
            htmlFor="keywords-page-size"
            className="text-[10px] text-slate-500"
          >
            Per page
          </label>

          <select
            id="keywords-page-size"
            value={limit}
            disabled={disabled}
            onChange={(event) =>
              onPageSizeChange(
                Number(event.target.value),
              )
            }
            className="h-8 rounded-md border border-slate-200 bg-white px-2 text-[11px] text-slate-700 outline-none disabled:opacity-50"
          >
            {PAGE_SIZE_OPTIONS.map((size) => (
              <option
                key={size}
                value={size}
              >
                {size}
              </option>
            ))}
          </select>
        </div>
      </div>

      <div className="flex items-center gap-1">
        <button
          type="button"
          disabled={disabled || currentPage <= 1}
          onClick={() => onPageChange(0)}
          aria-label="First page"
          className="flex h-8 w-8 items-center justify-center rounded-md border border-slate-200 text-slate-500 hover:bg-slate-50 disabled:opacity-40"
        >
          <ChevronsLeft size={14} />
        </button>

        <button
          type="button"
          disabled={disabled || currentPage <= 1}
          onClick={() =>
            onPageChange(
              Math.max(0, offset - limit),
            )
          }
          aria-label="Previous page"
          className="flex h-8 w-8 items-center justify-center rounded-md border border-slate-200 text-slate-500 hover:bg-slate-50 disabled:opacity-40"
        >
          <ChevronLeft size={14} />
        </button>

        <span className="min-w-24 px-2 text-center text-[11px] font-medium tabular-nums text-slate-600">
          Page {currentPage} of {totalPages}
        </span>

        <button
          type="button"
          disabled={
            disabled ||
            offset + limit >= total
          }
          onClick={() =>
            onPageChange(offset + limit)
          }
          aria-label="Next page"
          className="flex h-8 w-8 items-center justify-center rounded-md border border-slate-200 text-slate-500 hover:bg-slate-50 disabled:opacity-40"
        >
          <ChevronRight size={14} />
        </button>

        <button
          type="button"
          disabled={
            disabled ||
            currentPage >= totalPages
          }
          onClick={() =>
            onPageChange(
              (totalPages - 1) * limit,
            )
          }
          aria-label="Last page"
          className="flex h-8 w-8 items-center justify-center rounded-md border border-slate-200 text-slate-500 hover:bg-slate-50 disabled:opacity-40"
        >
          <ChevronsRight size={14} />
        </button>
      </div>
    </div>
  );
}

// ============================================================
// MAIN PAGE
// ============================================================

export function KeywordsPage() {
  // ----------------------------------------------------------
  // AUDIT SELECTION
  // ----------------------------------------------------------

  const [selectedAuditId, setSelectedAuditId] =
    useState('');

  // ----------------------------------------------------------
  // FILTERS
  // ----------------------------------------------------------

  const [filters, setFilters] =
    useState<PageFilters>({
      search: '',
      pageType: '',
      indexability: '',
    });

  // ----------------------------------------------------------
  // PAGINATION
  // ----------------------------------------------------------

  const [limit, setLimit] =
    useState(DEFAULT_PAGE_SIZE);

  const [offset, setOffset] =
    useState(0);

  // ----------------------------------------------------------
  // SORTING
  // ----------------------------------------------------------

  const [sortBy, setSortBy] =
    useState<SortField>('requested_url');

  const [sortOrder, setSortOrder] =
    useState<SortOrder>('asc');

  // ----------------------------------------------------------
  // AUDIT QUERY
  // ----------------------------------------------------------

  const auditsQuery = useQuery({
    queryKey: [
      ...QUERY_KEY,
      'audits',
    ],

    queryFn: ({ signal }) =>
      auditApi.list<AuditListResponse>(
        {
          include_archived: true,
          limit: 1000,
          offset: 0,
        },
        signal,
      ),

    staleTime: 30_000,
  });

  const audits =
    auditsQuery.data?.items ?? [];

  const activeAuditId =
    selectedAuditId ||
    audits[0]?.audit_id ||
    '';

  const selectedAudit = useMemo(
    () =>
      audits.find(
        (audit) =>
          audit.audit_id === activeAuditId,
      ),
    [
      audits,
      activeAuditId,
    ],
  );

  // ----------------------------------------------------------
  // PAGE QUERY PARAMETERS
  // ----------------------------------------------------------

  const pageParams = useMemo(
    (): QueryParams => ({
      ...(filters.search.trim()
        ? { search: filters.search.trim() }
        : {}),

      ...(filters.pageType
        ? { page_type: filters.pageType }
        : {}),

      ...(filters.indexability
        ? {
            indexable:
              filters.indexability === 'true',
          }
        : {}),

      sort_by: sortBy,
      sort_order: sortOrder,

      limit,
      offset,
    }),
    [
      filters.search,
      filters.pageType,
      filters.indexability,
      sortBy,
      sortOrder,
      limit,
      offset,
    ],
  );

  // ----------------------------------------------------------
  // PAGE QUERY
  // ----------------------------------------------------------

  const pagesQuery = useQuery({
    queryKey: [
      ...QUERY_KEY,
      activeAuditId,
      'pages',
      pageParams,
    ],

    queryFn: ({ signal }) =>
      pageApi.list<PageListResponse>(
        activeAuditId,
        pageParams,
        signal,
      ),

    enabled: Boolean(activeAuditId),

    staleTime: 10_000,

    placeholderData: (previousData) =>
      previousData,
  });

  const pages =
    pagesQuery.data?.items ?? [];

  const totalPages =
    pagesQuery.data?.total ?? 0;

  // ----------------------------------------------------------
  // CURRENT PAGE STATISTICS
  // ----------------------------------------------------------

  const statistics: PageStatistics =
    useMemo(() => {
      const records = pages;

      return {
        total: records.length,

        withTitle: records.filter(
          (page) => Boolean(
            getString(page.title),
          ),
        ).length,

        withDescription: records.filter(
          (page) => Boolean(
            getString(page.meta_description),
          ),
        ).length,

        withH1: records.filter(
          (page) => getH1Text(page.h1).length > 0,
        ).length,

        withWordCount: records.filter(
          (page) =>
            typeof page.word_count === 'number' &&
            Number.isFinite(page.word_count),
        ).length,
      };
    }, [pages]);

  // ----------------------------------------------------------
  // AUDIT CHANGE
  // ----------------------------------------------------------

  const handleAuditChange = useCallback(
    (auditId: string) => {
      setSelectedAuditId(auditId);
      setOffset(0);
    },
    [],
  );

  // ----------------------------------------------------------
  // FILTER CHANGE
  // ----------------------------------------------------------

  const handleFilterChange = useCallback(
    (nextFilters: PageFilters) => {
      setFilters(nextFilters);
      setOffset(0);
    },
    [],
  );

  // ----------------------------------------------------------
  // CLEAR FILTERS
  // ----------------------------------------------------------

  const handleClearFilters = useCallback(() => {
    setFilters({
      search: '',
      pageType: '',
      indexability: '',
    });

    setOffset(0);
  }, []);

  // ----------------------------------------------------------
  // SORT CHANGE
  // ----------------------------------------------------------

  const handleSort = useCallback(
    (field: SortField) => {
      if (sortBy === field) {
        setSortOrder((current) =>
          current === 'asc'
            ? 'desc'
            : 'asc',
        );
      } else {
        setSortBy(field);
        setSortOrder(
          field === 'word_count'
            ? 'desc'
            : 'asc',
        );
      }

      setOffset(0);
    },
    [sortBy],
  );

  // ----------------------------------------------------------
  // PAGE SIZE
  // ----------------------------------------------------------

  const handlePageSizeChange = useCallback(
    (nextLimit: number) => {
      if (
        !PAGE_SIZE_OPTIONS.includes(
          nextLimit as (typeof PAGE_SIZE_OPTIONS)[number],
        )
      ) {
        return;
      }

      setLimit(nextLimit);
      setOffset(0);
    },
    [],
  );

  // ----------------------------------------------------------
  // REFRESH
  // ----------------------------------------------------------

  const handleRefresh = useCallback(() => {
    void auditsQuery.refetch();

    if (activeAuditId) {
      void pagesQuery.refetch();
    }
  }, [
    auditsQuery,
    pagesQuery,
    activeAuditId,
  ]);

  // ----------------------------------------------------------
  // AUDIT LOADING
  // ----------------------------------------------------------

  if (
    auditsQuery.isLoading &&
    !auditsQuery.data
  ) {
    return (
      <main className="mx-auto w-full max-w-[1600px] space-y-6 p-5 sm:p-6 lg:p-8">
        <div className="h-8 w-48 animate-pulse rounded bg-slate-200" />

        <div className="h-32 animate-pulse rounded-xl bg-slate-100" />

        <div className="h-64 animate-pulse rounded-xl bg-slate-100" />
      </main>
    );
  }

  // ----------------------------------------------------------
  // AUDIT ERROR
  // ----------------------------------------------------------

  if (
    auditsQuery.isError &&
    !auditsQuery.data
  ) {
    return (
      <main className="mx-auto w-full max-w-[1600px] space-y-5 p-5 sm:p-6 lg:p-8">
        <h1 className="text-2xl font-semibold text-slate-900">
          Keywords
        </h1>

        <InlineError
          title="Unable to load saved audits"
          message={getErrorMessage(
            auditsQuery.error,
          )}
          onRetry={() => {
            void auditsQuery.refetch();
          }}
        />
      </main>
    );
  }

  // ----------------------------------------------------------
  // MAIN PAGE
  // ----------------------------------------------------------

  return (
    <main className="mx-auto w-full max-w-[1600px] space-y-6 p-5 sm:p-6 lg:p-8">

      {/* HEADER */}

      <header className="flex flex-col justify-between gap-4 sm:flex-row sm:items-start">
        <div className="flex items-center gap-3">
          <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-blue-50 text-blue-600">
            <KeyRound size={20} />
          </div>

          <div>
            <h1 className="text-2xl font-semibold tracking-tight text-slate-900">
              Keywords
            </h1>

            <p className="mt-1 text-xs text-slate-500">
              Explore page-level keyword intelligence and content coverage.
            </p>
          </div>
        </div>

        <button
          type="button"
          onClick={handleRefresh}
          disabled={
            !activeAuditId ||
            pagesQuery.isFetching
          }
          className="inline-flex h-9 items-center justify-center gap-2 rounded-lg border border-slate-200 bg-white px-3 text-xs font-medium text-slate-600 hover:bg-slate-50 disabled:cursor-not-allowed disabled:opacity-50"
        >
          <RefreshCw
            size={14}
            className={
              pagesQuery.isFetching
                ? 'animate-spin'
                : ''
            }
          />

          Refresh
        </button>
      </header>

      {/* AUDIT SELECTOR */}

      <section className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
        <SectionHeader
          title="Selected audit"
          description="Choose the archived website audit whose page inventory you want to inspect."
        />

        {audits.length === 0 ? (
          <EmptyState
            title="No saved audits available"
            description="Run an audit before inspecting its page inventory."
          />
        ) : (
          <div className="grid grid-cols-1 gap-4 lg:grid-cols-[1fr_auto] lg:items-end">
            <div>
              <label
                htmlFor="keywords-audit-select"
                className="mb-2 block text-xs font-semibold text-slate-700"
              >
                Website audit
              </label>

              <select
                id="keywords-audit-select"
                value={activeAuditId}
                onChange={(event) =>
                  handleAuditChange(
                    event.target.value,
                  )
                }
                className="h-11 w-full rounded-lg border border-slate-200 bg-white px-3 text-xs text-slate-700 outline-none focus:border-blue-400 focus:ring-2 focus:ring-blue-100"
              >
                {audits.map((audit) => (
                  <option
                    key={audit.audit_id}
                    value={audit.audit_id}
                  >
                    {getAuditTarget(audit)}
                    {' — '}
                    {audit.audit_id}
                  </option>
                ))}
              </select>
            </div>

            <div className="rounded-lg bg-slate-50 px-4 py-3">
              <p className="text-[10px] font-medium uppercase tracking-wide text-slate-400">
                Saved audits
              </p>

              <p className="mt-1 text-lg font-semibold text-slate-800">
                {formatNumber(
                  auditsQuery.data?.total,
                )}
              </p>
            </div>
          </div>
        )}

        {selectedAudit && (
          <div className="mt-4 flex flex-wrap items-center justify-between gap-2 border-t border-slate-100 pt-4">
            <div className="min-w-0">
              <p className="text-[10px] font-medium uppercase tracking-wide text-slate-400">
                Current website
              </p>

              <p className="mt-1 break-all text-xs font-semibold text-slate-700">
                {getAuditTarget(selectedAudit)}
              </p>
            </div>

            <span className="rounded-full bg-slate-100 px-2.5 py-1 text-[10px] font-medium text-slate-600">
              {selectedAudit.status
                ? formatLabel(selectedAudit.status)
                : 'Status unknown'}
            </span>
          </div>
        )}
      </section>

      {/* EMPTY AUDIT STATE */}

      {audits.length === 0 && (
        <EmptyState
          title="No keyword data available"
          description="Create an audit before using the Keywords dashboard."
        />
      )}

      {/* ACTIVE AUDIT */}

      {activeAuditId && (
        <>
          {/* KEYWORD ENGINE STATUS */}

          <KeywordIntegrationNotice />

          {/* PAGE INVENTORY METRICS */}

          <section>
            <SectionHeader
              title="Page content coverage"
              description="These cards describe the current server page only. They are not keyword frequency or ranking measurements."
            />

            <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
              <MetricCard
                label="Total audited pages"
                value={formatNumber(totalPages)}
                description="Total page records returned by the pages API."
                icon={<FileText size={20} />}
                variant="blue"
              />

              <MetricCard
                label="Pages with titles"
                value={formatNumber(statistics.withTitle)}
                description={`${getPercentage(statistics.withTitle, statistics.total)} of currently loaded pages.`}
                icon={<Tag size={20} />}
                variant="green"
              />

              <MetricCard
                label="Pages with descriptions"
                value={formatNumber(statistics.withDescription)}
                description={`${getPercentage(statistics.withDescription, statistics.total)} of currently loaded pages.`}
                icon={<FileText size={20} />}
                variant="purple"
              />

              <MetricCard
                label="Pages with H1"
                value={formatNumber(statistics.withH1)}
                description={`${getPercentage(statistics.withH1, statistics.total)} of currently loaded pages.`}
                icon={<Activity size={20} />}
                variant="amber"
              />
            </div>
          </section>

          {/* FILTERS */}

          <FilterBar
            filters={filters}
            onChange={handleFilterChange}
            onClear={handleClearFilters}
          />

          {/* PAGE INVENTORY */}

          <section className="overflow-hidden rounded-xl border border-slate-200 bg-white shadow-sm">
            <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-200 p-4">
              <div>
                <h2 className="text-sm font-semibold text-slate-900">
                  Page keyword inventory
                </h2>

                <p className="mt-1 text-[10px] text-slate-500">
                  Actual page metadata from the archived audit.
                </p>
              </div>

              {pagesQuery.isFetching && (
                <span className="inline-flex items-center gap-1.5 text-[10px] text-slate-400">
                  <Loader2
                    size={12}
                    className="animate-spin"
                  />
                  Updating
                </span>
              )}
            </div>

            {pagesQuery.isError &&
              !pagesQuery.data && (
                <div className="p-4">
                  <InlineError
                    title="Unable to retrieve page inventory"
                    message={getErrorMessage(
                      pagesQuery.error,
                    )}
                    onRetry={() => {
                      void pagesQuery.refetch();
                    }}
                  />
                </div>
              )}

            {pagesQuery.isError &&
              pagesQuery.data && (
                <div className="p-4">
                  <InlineError
                    title="Page refresh failed"
                    message="Previously loaded page records remain visible."
                    onRetry={() => {
                      void pagesQuery.refetch();
                    }}
                  />
                </div>
              )}

            <PageTable
              pages={pages}
              loading={
                pagesQuery.isLoading &&
                !pagesQuery.data
              }
              sortBy={sortBy}
              sortOrder={sortOrder}
              onSort={handleSort}
            />

            {pagesQuery.data && (
              <Pagination
                total={totalPages}
                limit={limit}
                offset={offset}
                onPageChange={setOffset}
                onPageSizeChange={
                  handlePageSizeChange
                }
                disabled={pagesQuery.isFetching}
              />
            )}
          </section>

          {/* ANALYSIS INFORMATION */}

          <section className="rounded-xl border border-blue-200 bg-blue-50/50 p-4">
            <div className="flex items-start gap-3">
              <Info
                size={16}
                className="mt-0.5 shrink-0 text-blue-600"
              />

              <div>
                <h3 className="text-xs font-semibold text-blue-900">
                  Keyword analysis versus page metadata
                </h3>

                <p className="mt-1 text-[11px] leading-5 text-blue-800">
                  Titles, descriptions, H1 values and word counts
                  are page-level extraction fields. They do not
                  independently establish keyword frequency,
                  density, keyword relevance or cannibalization.
                  Those measurements must come from the existing
                  KeywordIntelligence engine.
                </p>
              </div>
            </div>
          </section>

          {/* DATA AVAILABILITY */}

          <section className="rounded-xl border border-slate-200 bg-white p-4">
            <div className="flex items-start gap-3">
              <CheckCircle2
                size={16}
                className="mt-0.5 shrink-0 text-slate-500"
              />

              <div>
                <h3 className="text-xs font-semibold text-slate-800">
                  Data integrity
                </h3>

                <p className="mt-1 text-[11px] leading-5 text-slate-500">
                  Page inventory values come from the canonical
                  pages API. Keyword metrics that are not exposed
                  by the backend are explicitly marked unavailable.
                  No estimated search volume, keyword rankings or
                  fabricated keyword density is displayed.
                </p>
              </div>
            </div>
          </section>
        </>
      )}

      {/* FOOTER */}

      <footer className="flex flex-wrap items-center justify-between gap-2 border-t border-slate-200 pt-4">
        <div className="flex items-center gap-2 text-[10px] text-slate-400">
          <KeyRound size={13} />

          <span>
            Keyword intelligence integration is the next backend task.
          </span>
        </div>

        <span className="text-[10px] text-slate-400">
          Page inventory · Metadata · Content coverage
        </span>
      </footer>
    </main>
  );
}

export default KeywordsPage;
