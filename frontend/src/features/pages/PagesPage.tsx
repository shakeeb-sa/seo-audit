
/**
 * SEO Auditor — Pages Management
 *
 * Execution Step 9: Dashboard Feature Pages
 *
 * Responsibilities:
 * - Select a saved audit.
 * - Retrieve crawled pages from the canonical API.
 * - Search pages by URL and title.
 * - Filter pages by page type.
 * - Filter pages by HTTP status.
 * - Filter indexable and non-indexable pages.
 * - Filter pages by crawl depth.
 * - Sort supported page columns.
 * - Use server-side pagination.
 * - Display page-level SEO information.
 * - Retrieve and display individual page profiles.
 * - Refresh page records.
 * - Handle loading, empty and error states.
 *
 * Existing backend endpoints:
 * GET /api/audits
 * GET /api/audits/{audit_id}
 * GET /api/audits/{audit_id}/pages
 * GET /api/audits/{audit_id}/pages/{page_id}/profile
 *
 * Existing frontend dependencies:
 * - React 19
 * - TanStack Query v5
 * - Lucide React
 *
 * Important:
 * - Uses the existing centralized API client.
 * - Uses the actual page-list response contract.
 * - Does not fabricate missing SEO information.
 * - Uses server-side filtering, sorting and pagination.
 * - Does not introduce unit tests.
 */

import {
  useCallback,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from 'react';

import {
  useQuery,
  useQueryClient,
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
  Clock3,
  ExternalLink,
  FileSearch,
  Filter,
  Globe,
  Info,
  Loader2,
  RefreshCw,
  Search,
  X,
  XCircle,
} from 'lucide-react';

import {
  auditApi,
  pageApi,
} from '../../lib/api-client';

// ============================================================
// CONSTANTS
// ============================================================

const SELECTED_AUDIT_STORAGE_KEY =
  'seo-auditor:selected-audit-id';

const AUDIT_SELECTION_EVENT =
  'seo-auditor:audit-selection-changed';

const PAGES_QUERY_KEY = [
  'pages',
] as const;

const AUDIT_LIST_LIMIT = 50;

const DEFAULT_PAGE_SIZE = 50;

const PAGE_SIZE_OPTIONS = [
  25,
  50,
  100,
  250,
] as const;

const ALLOWED_SORT_COLUMNS = [
  'requested_url',
  'normalized_url',
  'final_url',
  'canonical_url',
  'page_type',
  'http_status',
  'depth',
  'is_indexable',
  'word_count',
  'response_time_ms',
  'created_at',
  'updated_at',
  'first_seen_at',
  'fetched_at',
  'page_id',
] as const;

type SortColumn =
  (typeof ALLOWED_SORT_COLUMNS)[number];

type SortOrder = 'asc' | 'desc';

// ============================================================
// API RESPONSE TYPES
// ============================================================

interface AuditRecord {
  audit_id: string;
  target?: string | null;
  normalized_site?: string | null;
  status?: string | null;
  created_at?: string | null;
  started_at?: string | null;
  completed_at?: string | null;
  updated_at?: string | null;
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
  audit_id?: string | null;

  requested_url?: string | null;
  normalized_url?: string | null;
  final_url?: string | null;
  canonical_url?: string | null;

  page_type?: string | null;
  page_type_confidence?: number | null;

  http_status?: number | null;
  content_type?: string | null;

  response_bytes?: number | null;
  response_time_ms?: number | null;

  depth?: number | null;

  indexability?: string | null;
  is_indexable?: boolean | null;

  canonical_state?: string | null;
  extraction_state?: string | null;

  title?: string | null;
  meta_description?: string | null;
  h1?: string | null;

  word_count?: number | null;

  first_seen_at?: string | null;
  fetched_at?: string | null;
  created_at?: string | null;
  updated_at?: string | null;

  [key: string]: unknown;
}

interface PageListResponse {
  audit_id: string;
  items: PageRecord[];
  total: number;
  limit: number;
  offset: number;
  has_more: boolean;

  filters?: {
    page_type?: string | null;
    http_status?: number | null;
    indexable?: boolean | null;
    depth?: number | null;
    search?: string | null;
  };

  sorting?: {
    sort_by?: string;
    sort_order?: string;
  };
}

interface PageProfileResponse {
  page_id: string;
  profile: PageRecord;
}

interface PageFilters {
  search: string;
  pageType: string;
  httpStatus: string;
  indexable: string;
  depth: string;
}

// ============================================================
// GENERAL HELPERS
// ============================================================

function readSelectedAuditId(): string {
  if (typeof window === 'undefined') {
    return '';
  }

  try {
    return (
      window.localStorage.getItem(
        SELECTED_AUDIT_STORAGE_KEY,
      ) ?? ''
    );
  } catch {
    return '';
  }
}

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

function formatBytes(
  value: number | null | undefined,
): string {
  if (
    value === null ||
    value === undefined ||
    !Number.isFinite(value) ||
    value < 0
  ) {
    return '—';
  }

  if (value < 1024) {
    return `${value} B`;
  }

  if (value < 1024 * 1024) {
    return `${(value / 1024).toFixed(1)} KB`;
  }

  if (value < 1024 * 1024 * 1024) {
    return `${(value / (1024 * 1024)).toFixed(2)} MB`;
  }

  return `${(
    value /
    (1024 * 1024 * 1024)
  ).toFixed(2)} GB`;
}

function formatDuration(
  value: number | null | undefined,
): string {
  if (
    value === null ||
    value === undefined ||
    !Number.isFinite(value) ||
    value < 0
  ) {
    return '—';
  }

  if (value < 1000) {
    return `${Math.round(value)} ms`;
  }

  return `${(value / 1000).toFixed(2)} s`;
}

function formatDate(
  value: string | null | undefined,
): string {
  if (!value) {
    return 'Not available';
  }

  const date = new Date(value);

  if (Number.isNaN(date.getTime())) {
    return 'Not available';
  }

  return new Intl.DateTimeFormat(
    undefined,
    {
      dateStyle: 'medium',
      timeStyle: 'short',
    },
  ).format(date);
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
    page.requested_url ??
    page.normalized_url ??
    page.final_url ??
    'URL unavailable'
  );
}

function getPageTitle(
  page: PageRecord,
): string {
  return page.title?.trim() || 'No title available';
}

function getIndexabilityLabel(
  page: PageRecord,
): string {
  if (typeof page.is_indexable === 'boolean') {
    return page.is_indexable
      ? 'Indexable'
      : 'Non-indexable';
  }

  if (page.indexability) {
    return formatLabel(page.indexability);
  }

  return 'Not available';
}

function isIndexable(
  page: PageRecord,
): boolean | null {
  if (typeof page.is_indexable === 'boolean') {
    return page.is_indexable;
  }

  const normalized =
    page.indexability?.toLowerCase();

  if (
    normalized === 'indexable' ||
    normalized === 'indexable_allowed'
  ) {
    return true;
  }

  if (
    normalized === 'non_indexable' ||
    normalized === 'noindex' ||
    normalized === 'not_indexable'
  ) {
    return false;
  }

  return null;
}

function getHttpStatusVariant(
  status: number | null | undefined,
): 'success' | 'redirect' | 'error' | 'unknown' {
  if (
    status === null ||
    status === undefined ||
    !Number.isFinite(status)
  ) {
    return 'unknown';
  }

  if (status >= 200 && status < 300) {
    return 'success';
  }

  if (status >= 300 && status < 400) {
    return 'redirect';
  }

  return 'error';
}

function getStatusText(
  status: number | null | undefined,
): string {
  if (
    status === null ||
    status === undefined ||
    !Number.isFinite(status)
  ) {
    return '—';
  }

  return String(status);
}

function getPageTypeLabel(
  pageType: string | null | undefined,
): string {
  if (!pageType) {
    return 'Unknown';
  }

  return formatLabel(pageType);
}

function getInitials(
  value: string,
): string {
  return value
    .replace(/^https?:\/\//i, '')
    .split(/[./]/)
    .filter(Boolean)
    .slice(0, 2)
    .map((part) => part.charAt(0).toUpperCase())
    .join('');
}

// ============================================================
// STATUS BADGES
// ============================================================

interface HttpStatusBadgeProps {
  status?: number | null;
}

function HttpStatusBadge({
  status,
}: HttpStatusBadgeProps) {
  const variant = getHttpStatusVariant(status);

  const classes = {
    success:
      'bg-green-50 text-green-700 ring-green-200',

    redirect:
      'bg-amber-50 text-amber-700 ring-amber-200',

    error:
      'bg-red-50 text-red-700 ring-red-200',

    unknown:
      'bg-slate-100 text-slate-500 ring-slate-200',
  };

  return (
    <span
      className={[
        'inline-flex items-center rounded-md',
        'px-2 py-1 text-[10px] font-semibold',
        'ring-1 ring-inset tabular-nums',
        classes[variant],
      ].join(' ')}
    >
      {getStatusText(status)}
    </span>
  );
}

// ============================================================
// INDEXABILITY BADGE
// ============================================================

interface IndexabilityBadgeProps {
  page: PageRecord;
}

function IndexabilityBadge({
  page,
}: IndexabilityBadgeProps) {
  const value = isIndexable(page);

  const classes =
    value === true
      ? 'bg-green-50 text-green-700 ring-green-200'
      : value === false
        ? 'bg-red-50 text-red-700 ring-red-200'
        : 'bg-slate-100 text-slate-500 ring-slate-200';

  return (
    <span
      className={[
        'inline-flex items-center gap-1.5 rounded-full',
        'px-2 py-1 text-[10px] font-medium',
        'ring-1 ring-inset',
        classes,
      ].join(' ')}
    >
      {value === true ? (
        <CheckCircle2 size={11} />
      ) : value === false ? (
        <XCircle size={11} />
      ) : (
        <Info size={11} />
      )}

      {getIndexabilityLabel(page)}
    </span>
  );
}

// ============================================================
// SECTION HEADER
// ============================================================

interface SectionHeaderProps {
  title: string;
  description?: string;
  action?: ReactNode;
}

function SectionHeader({
  title,
  description,
  action,
}: SectionHeaderProps) {
  return (
    <div className="mb-4 flex flex-wrap items-start justify-between gap-3">
      <div>
        <h2 className="text-sm font-semibold text-slate-900">
          {title}
        </h2>

        {description && (
          <p className="mt-1 text-xs leading-5 text-slate-500">
            {description}
          </p>
        )}
      </div>

      {action}
    </div>
  );
}

// ============================================================
// METRIC CARD
// ============================================================

interface MetricCardProps {
  label: string;
  value: string;
  description: string;
  icon: ReactNode;
  variant?: 'blue' | 'green' | 'red' | 'amber';
}

function MetricCard({
  label,
  value,
  description,
  icon,
  variant = 'blue',
}: MetricCardProps) {
  const iconClasses = {
    blue: 'bg-blue-50 text-blue-600',
    green: 'bg-green-50 text-green-600',
    red: 'bg-red-50 text-red-600',
    amber: 'bg-amber-50 text-amber-600',
  };

  return (
    <div className="min-w-0 rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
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
            iconClasses[variant],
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
// INLINE ERROR
// ============================================================

interface InlineErrorProps {
  title?: string;
  message: string;
  onRetry?: () => void;
}

function InlineError({
  title = 'Unable to retrieve information',
  message,
  onRetry,
}: InlineErrorProps) {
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
            Try again
          </button>
        )}
      </div>
    </div>
  );
}

// ============================================================
// LOADING STATE
// ============================================================

function LoadingRows() {
  return (
    <div
      role="status"
      className="space-y-3 p-5"
    >
      <div className="h-5 w-48 animate-pulse rounded bg-slate-100" />

      {[1, 2, 3, 4, 5].map((item) => (
        <div
          key={item}
          className="h-14 animate-pulse rounded-lg bg-slate-100"
        />
      ))}
    </div>
  );
}

// ============================================================
// EMPTY STATE
// ============================================================

interface EmptyStateProps {
  title: string;
  description: string;
  icon?: ReactNode;
}

function EmptyState({
  title,
  description,
  icon,
}: EmptyStateProps) {
  return (
    <div className="flex min-h-64 flex-col items-center justify-center px-6 py-10 text-center">
      <div className="flex h-12 w-12 items-center justify-center rounded-xl bg-slate-100 text-slate-500">
        {icon ?? <FileSearch size={22} />}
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
// FILTER BAR
// ============================================================

interface FilterBarProps {
  filters: PageFilters;
  onChange: (filters: PageFilters) => void;
  onClear: () => void;
}

function FilterBar({
  filters,
  onChange,
  onClear,
}: FilterBarProps) {
  const update = (
    key: keyof PageFilters,
    value: string,
  ) => {
    onChange({
      ...filters,
      [key]: value,
    });
  };

  const hasFilters = Object.values(filters).some(
    (value) => value.trim() !== '',
  );

  return (
    <section className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
      <div className="mb-4 flex items-center justify-between gap-3">
        <div className="flex items-center gap-2">
          <Filter
            size={15}
            className="text-slate-500"
          />

          <h3 className="text-xs font-semibold text-slate-800">
            Search and filters
          </h3>
        </div>

        {hasFilters && (
          <button
            type="button"
            onClick={onClear}
            className="inline-flex items-center gap-1 text-[11px] font-medium text-blue-600 hover:text-blue-800"
          >
            <X size={13} />
            Clear filters
          </button>
        )}
      </div>

      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 xl:grid-cols-5">
        {/* Search */}

        <div className="sm:col-span-2 xl:col-span-2">
          <label
            htmlFor="pages-search"
            className="mb-1.5 block text-[10px] font-semibold text-slate-500"
          >
            Search URL or title
          </label>

          <div className="relative">
            <Search
              size={15}
              className="absolute left-3 top-1/2 -translate-y-1/2 text-slate-400"
            />

            <input
              id="pages-search"
              type="search"
              value={filters.search}
              onChange={(event) =>
                update('search', event.target.value)
              }
              placeholder="Search crawled pages..."
              maxLength={500}
              className="h-10 w-full rounded-lg border border-slate-200 bg-white pl-9 pr-3 text-xs text-slate-700 outline-none placeholder:text-slate-400 focus:border-blue-400 focus:ring-2 focus:ring-blue-100"
            />
          </div>
        </div>

        {/* Page type */}

        <div>
          <label
            htmlFor="pages-type"
            className="mb-1.5 block text-[10px] font-semibold text-slate-500"
          >
            Page type
          </label>

          <input
            id="pages-type"
            type="text"
            value={filters.pageType}
            onChange={(event) =>
              update('pageType', event.target.value)
            }
            placeholder="e.g. html"
            maxLength={80}
            className="h-10 w-full rounded-lg border border-slate-200 bg-white px-3 text-xs text-slate-700 outline-none placeholder:text-slate-400 focus:border-blue-400 focus:ring-2 focus:ring-blue-100"
          />
        </div>

        {/* HTTP status */}

        <div>
          <label
            htmlFor="pages-http-status"
            className="mb-1.5 block text-[10px] font-semibold text-slate-500"
          >
            HTTP status
          </label>

          <select
            id="pages-http-status"
            value={filters.httpStatus}
            onChange={(event) =>
              update(
                'httpStatus',
                event.target.value,
              )
            }
            className="h-10 w-full rounded-lg border border-slate-200 bg-white px-3 text-xs text-slate-700 outline-none focus:border-blue-400 focus:ring-2 focus:ring-blue-100"
          >
            <option value="">All statuses</option>
            <option value="200">200 — OK</option>
            <option value="201">201 — Created</option>
            <option value="204">204 — No Content</option>
            <option value="301">301 — Moved</option>
            <option value="302">302 — Found</option>
            <option value="304">304 — Not Modified</option>
            <option value="307">307 — Temporary Redirect</option>
            <option value="308">308 — Permanent Redirect</option>
            <option value="400">400 — Bad Request</option>
            <option value="401">401 — Unauthorized</option>
            <option value="403">403 — Forbidden</option>
            <option value="404">404 — Not Found</option>
            <option value="410">410 — Gone</option>
            <option value="429">429 — Too Many Requests</option>
            <option value="500">500 — Server Error</option>
            <option value="502">502 — Bad Gateway</option>
            <option value="503">503 — Unavailable</option>
          </select>
        </div>

        {/* Indexability */}

        <div>
          <label
            htmlFor="pages-indexability"
            className="mb-1.5 block text-[10px] font-semibold text-slate-500"
          >
            Indexability
          </label>

          <select
            id="pages-indexability"
            value={filters.indexable}
            onChange={(event) =>
              update(
                'indexable',
                event.target.value,
              )
            }
            className="h-10 w-full rounded-lg border border-slate-200 bg-white px-3 text-xs text-slate-700 outline-none focus:border-blue-400 focus:ring-2 focus:ring-blue-100"
          >
            <option value="">All pages</option>
            <option value="true">Indexable</option>
            <option value="false">Non-indexable</option>
          </select>
        </div>

        {/* Depth */}

        <div>
          <label
            htmlFor="pages-depth"
            className="mb-1.5 block text-[10px] font-semibold text-slate-500"
          >
            Crawl depth
          </label>

          <input
            id="pages-depth"
            type="number"
            min="0"
            step="1"
            value={filters.depth}
            onChange={(event) =>
              update('depth', event.target.value)
            }
            placeholder="Any depth"
            className="h-10 w-full rounded-lg border border-slate-200 bg-white px-3 text-xs text-slate-700 outline-none placeholder:text-slate-400 focus:border-blue-400 focus:ring-2 focus:ring-blue-100"
          />
        </div>
      </div>
    </section>
  );
}

// ============================================================
// SORTABLE COLUMN HEADER
// ============================================================

interface SortHeaderProps {
  label: string;
  column: SortColumn;
  activeColumn: SortColumn;
  sortOrder: SortOrder;
  onSort: (column: SortColumn) => void;
  align?: 'left' | 'right';
}

function SortHeader({
  label,
  column,
  activeColumn,
  sortOrder,
  onSort,
  align = 'left',
}: SortHeaderProps) {
  const active = activeColumn === column;

  return (
    <button
      type="button"
      onClick={() => onSort(column)}
      className={[
        'inline-flex items-center gap-1.5',
        'text-[10px] font-semibold uppercase tracking-wide',
        'text-slate-500 hover:text-slate-900',
        align === 'right' ? 'justify-end' : '',
      ].join(' ')}
      aria-label={`Sort by ${label}`}
    >
      {label}

      {active ? (
        sortOrder === 'asc' ? (
          <ArrowUp size={12} />
        ) : (
          <ArrowDown size={12} />
        )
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

interface PageTableProps {
  pages: PageRecord[];
  loading: boolean;
  selectedPageId: string;
  sortBy: SortColumn;
  sortOrder: SortOrder;
  onSort: (column: SortColumn) => void;
  onSelect: (page: PageRecord) => void;
}

function PageTable({
  pages,
  loading,
  selectedPageId,
  sortBy,
  sortOrder,
  onSort,
  onSelect,
}: PageTableProps) {
  if (loading) {
    return <LoadingRows />;
  }

  if (pages.length === 0) {
    return (
      <EmptyState
        title="No pages found"
        description="No pages match the current search and filter criteria. Try changing your filters or selecting another audit."
      />
    );
  }

  return (
    <div className="overflow-x-auto">
      <table className="w-full min-w-[1120px] border-collapse text-left">
        <thead>
          <tr className="border-b border-slate-200 bg-slate-50/80">
            <th className="px-4 py-3">
              <SortHeader
                label="Page"
                column="requested_url"
                activeColumn={sortBy}
                sortOrder={sortOrder}
                onSort={onSort}
              />
            </th>

            <th className="px-4 py-3">
              <SortHeader
                label="Type"
                column="page_type"
                activeColumn={sortBy}
                sortOrder={sortOrder}
                onSort={onSort}
              />
            </th>

            <th className="px-4 py-3">
              <SortHeader
                label="HTTP"
                column="http_status"
                activeColumn={sortBy}
                sortOrder={sortOrder}
                onSort={onSort}
              />
            </th>

            <th className="px-4 py-3">
              Indexability
            </th>

            <th className="px-4 py-3">
              <SortHeader
                label="Depth"
                column="depth"
                activeColumn={sortBy}
                sortOrder={sortOrder}
                onSort={onSort}
              />
            </th>

            <th className="px-4 py-3 text-right">
              <SortHeader
                label="Words"
                column="word_count"
                activeColumn={sortBy}
                sortOrder={sortOrder}
                onSort={onSort}
                align="right"
              />
            </th>

            <th className="px-4 py-3 text-right">
              <SortHeader
                label="Response"
                column="response_time_ms"
                activeColumn={sortBy}
                sortOrder={sortOrder}
                onSort={onSort}
                align="right"
              />
            </th>

            <th className="px-4 py-3 text-right">
              Details
            </th>
          </tr>
        </thead>

        <tbody className="divide-y divide-slate-100">
          {pages.map((page) => {
            const selected =
              page.page_id === selectedPageId;

            const url = getPageUrl(page);

            return (
              <tr
                key={page.page_id}
                className={[
                  'transition-colors hover:bg-slate-50',
                  selected ? 'bg-blue-50/60' : '',
                ].join(' ')}
              >
                {/* Page URL and title */}

                <td className="max-w-[380px] px-4 py-3">
                  <div className="flex min-w-0 items-start gap-3">
                    <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-slate-100 text-[10px] font-semibold text-slate-600">
                      {getInitials(url) || 'URL'}
                    </div>

                    <div className="min-w-0 flex-1">
                      <button
                        type="button"
                        onClick={() => onSelect(page)}
                        className="block max-w-full truncate text-left text-xs font-semibold text-blue-700 hover:text-blue-900 hover:underline"
                        title={url}
                      >
                        {url}
                      </button>

                      <p
                        className="mt-1 truncate text-[10px] text-slate-500"
                        title={page.title ?? ''}
                      >
                        {getPageTitle(page)}
                      </p>
                    </div>
                  </div>
                </td>

                {/* Page type */}

                <td className="px-4 py-3">
                  <span className="inline-flex rounded-md bg-slate-100 px-2 py-1 text-[10px] font-medium text-slate-600">
                    {getPageTypeLabel(page.page_type)}
                  </span>
                </td>

                {/* HTTP status */}

                <td className="px-4 py-3">
                  <HttpStatusBadge
                    status={page.http_status}
                  />
                </td>

                {/* Indexability */}

                <td className="px-4 py-3">
                  <IndexabilityBadge page={page} />
                </td>

                {/* Depth */}

                <td className="px-4 py-3 text-xs tabular-nums text-slate-600">
                  {formatNumber(page.depth)}
                </td>

                {/* Word count */}

                <td className="px-4 py-3 text-right text-xs tabular-nums text-slate-600">
                  {formatNumber(page.word_count)}
                </td>

                {/* Response time */}

                <td className="px-4 py-3 text-right text-xs tabular-nums text-slate-600">
                  {formatDuration(page.response_time_ms)}
                </td>

                {/* Details */}

                <td className="px-4 py-3 text-right">
                  <button
                    type="button"
                    onClick={() => onSelect(page)}
                    aria-label={`Inspect ${url}`}
                    className="inline-flex h-8 w-8 items-center justify-center rounded-lg text-slate-500 hover:bg-blue-50 hover:text-blue-700"
                  >
                    <ExternalLink size={15} />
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
// PAGINATION
// ============================================================

interface PaginationProps {
  total: number;
  limit: number;
  offset: number;
  onPageChange: (offset: number) => void;
  onPageSizeChange: (limit: number) => void;
  disabled?: boolean;
}

function Pagination({
  total,
  limit,
  offset,
  onPageChange,
  onPageSizeChange,
  disabled = false,
}: PaginationProps) {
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

  const previousOffset = Math.max(
    0,
    offset - limit,
  );

  const nextOffset = offset + limit;

  return (
    <div className="flex flex-col justify-between gap-4 border-t border-slate-200 px-4 py-4 sm:flex-row sm:items-center">
      <div className="flex flex-wrap items-center gap-3">
        <p className="text-[11px] text-slate-500">
          Showing{' '}
          <span className="font-semibold text-slate-700">
            {formatNumber(firstRecord)}–{formatNumber(lastRecord)}
          </span>{' '}
          of{' '}
          <span className="font-semibold text-slate-700">
            {formatNumber(total)}
          </span>{' '}
          pages
        </p>

        <div className="flex items-center gap-2">
          <label
            htmlFor="pages-page-size"
            className="text-[10px] text-slate-500"
          >
            Per page
          </label>

          <select
            id="pages-page-size"
            value={limit}
            disabled={disabled}
            onChange={(event) =>
              onPageSizeChange(
                Number(event.target.value),
              )
            }
            className="h-8 rounded-md border border-slate-200 bg-white px-2 text-[11px] text-slate-700 outline-none focus:border-blue-400 disabled:opacity-50"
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
          className="flex h-8 w-8 items-center justify-center rounded-md border border-slate-200 text-slate-500 hover:bg-slate-50 disabled:cursor-not-allowed disabled:opacity-40"
        >
          <ChevronsLeft size={14} />
        </button>

        <button
          type="button"
          disabled={disabled || currentPage <= 1}
          onClick={() =>
            onPageChange(previousOffset)
          }
          aria-label="Previous page"
          className="flex h-8 w-8 items-center justify-center rounded-md border border-slate-200 text-slate-500 hover:bg-slate-50 disabled:cursor-not-allowed disabled:opacity-40"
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
            nextOffset >= total
          }
          onClick={() =>
            onPageChange(nextOffset)
          }
          aria-label="Next page"
          className="flex h-8 w-8 items-center justify-center rounded-md border border-slate-200 text-slate-500 hover:bg-slate-50 disabled:cursor-not-allowed disabled:opacity-40"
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
          className="flex h-8 w-8 items-center justify-center rounded-md border border-slate-200 text-slate-500 hover:bg-slate-50 disabled:cursor-not-allowed disabled:opacity-40"
        >
          <ChevronsRight size={14} />
        </button>
      </div>
    </div>
  );
}

// ============================================================
// PAGE DETAIL PANEL
// ============================================================

interface DetailRowProps {
  label: string;
  value: ReactNode;
}

function DetailRow({
  label,
  value,
}: DetailRowProps) {
  return (
    <div className="grid grid-cols-1 gap-1 border-b border-slate-100 py-3 sm:grid-cols-[140px_1fr] sm:gap-3">
      <dt className="text-[10px] font-medium uppercase tracking-wide text-slate-400">
        {label}
      </dt>

      <dd className="min-w-0 break-all text-xs text-slate-700">
        {value}
      </dd>
    </div>
  );
}

interface PageDetailPanelProps {
  auditId: string;
  page: PageRecord;
  onClose: () => void;
}

function PageDetailPanel({
  auditId,
  page,
  onClose,
}: PageDetailPanelProps) {
  const profileQuery = useQuery({
    queryKey: [
      ...PAGES_QUERY_KEY,
      auditId,
      'profile',
      page.page_id,
    ],

    queryFn: ({ signal }) =>
      pageApi.getProfile<PageProfileResponse>(
        auditId,
        page.page_id,
        signal,
      ),

    enabled: Boolean(auditId && page.page_id),

    staleTime: 30_000,
  });

  const profile =
    profileQuery.data?.profile ?? page;

  const details: Array<{
    label: string;
    value: ReactNode;
  }> = [
    {
      label: 'Page ID',
      value: profile.page_id,
    },
    {
      label: 'Requested URL',
      value: profile.requested_url ?? 'Not available',
    },
    {
      label: 'Normalized URL',
      value: profile.normalized_url ?? 'Not available',
    },
    {
      label: 'Final URL',
      value: profile.final_url ?? 'Not available',
    },
    {
      label: 'Canonical URL',
      value: profile.canonical_url ?? 'Not available',
    },
    {
      label: 'Page title',
      value: profile.title ?? 'Not available',
    },
    {
      label: 'Meta description',
      value: profile.meta_description ?? 'Not available',
    },
    {
      label: 'H1',
      value: profile.h1 ?? 'Not available',
    },
    {
      label: 'Page type',
      value: getPageTypeLabel(profile.page_type),
    },
    {
      label: 'HTTP status',
      value: getStatusText(profile.http_status),
    },
    {
      label: 'Content type',
      value: profile.content_type ?? 'Not available',
    },
    {
      label: 'Indexability',
      value: getIndexabilityLabel(profile),
    },
    {
      label: 'Canonical state',
      value: profile.canonical_state ?? 'Not available',
    },
    {
      label: 'Extraction state',
      value: profile.extraction_state ?? 'Not available',
    },
    {
      label: 'Crawl depth',
      value: formatNumber(profile.depth),
    },
    {
      label: 'Word count',
      value: formatNumber(profile.word_count),
    },
    {
      label: 'Response size',
      value: formatBytes(profile.response_bytes),
    },
    {
      label: 'Response time',
      value: formatDuration(profile.response_time_ms),
    },
    {
      label: 'First seen',
      value: formatDate(profile.first_seen_at),
    },
    {
      label: 'Last fetched',
      value: formatDate(profile.fetched_at),
    },
  ];

  return (
    <div
      className="fixed inset-0 z-50 flex justify-end bg-slate-950/30"
      role="presentation"
      onMouseDown={(event) => {
        if (event.target === event.currentTarget) {
          onClose();
        }
      }}
    >
      <aside
        role="dialog"
        aria-modal="true"
        aria-labelledby="page-detail-title"
        className="flex h-full w-full max-w-2xl flex-col overflow-hidden bg-white shadow-2xl"
      >
        <header className="flex items-start justify-between gap-3 border-b border-slate-200 p-5">
          <div className="min-w-0">
            <div className="flex items-center gap-2">
              <Globe
                size={16}
                className="text-blue-600"
              />

              <span className="text-[10px] font-semibold uppercase tracking-wide text-slate-400">
                Page inspection
              </span>
            </div>

            <h2
              id="page-detail-title"
              className="mt-2 break-all text-sm font-semibold text-slate-900"
            >
              {getPageUrl(page)}
            </h2>

            <p className="mt-1 text-[11px] text-slate-500">
              {getPageTitle(page)}
            </p>
          </div>

          <button
            type="button"
            onClick={onClose}
            aria-label="Close page inspection"
            className="flex h-9 w-9 shrink-0 items-center justify-center rounded-lg text-slate-500 hover:bg-slate-100"
          >
            <X size={17} />
          </button>
        </header>

        <div className="min-h-0 flex-1 overflow-y-auto p-5">
          {profileQuery.isLoading && (
            <div className="mb-4 flex items-center gap-2 rounded-lg bg-blue-50 p-3 text-xs text-blue-700">
              <Loader2
                size={15}
                className="animate-spin"
              />

              Loading complete page profile...
            </div>
          )}

          {profileQuery.isError && (
            <div className="mb-4">
              <InlineError
                title="Complete profile unavailable"
                message={
                  profileQuery.error instanceof Error
                    ? profileQuery.error.message
                    : 'Unable to retrieve the page profile. The available page-list information is still displayed.'
                }
                onRetry={() => {
                  void profileQuery.refetch();
                }}
              />
            </div>
          )}

          <section>
            <SectionHeader
              title="Page information"
              description="Canonical page record and available extraction information."
            />

            <dl>
              {details.map((item) => (
                <DetailRow
                  key={item.label}
                  label={item.label}
                  value={item.value}
                />
              ))}
            </dl>
          </section>
        </div>

        <footer className="border-t border-slate-200 p-4">
          <button
            type="button"
            onClick={onClose}
            className="h-9 w-full rounded-lg border border-slate-200 text-xs font-semibold text-slate-700 hover:bg-slate-50"
          >
            Close inspection
          </button>
        </footer>
      </aside>
    </div>
  );
}

// ============================================================
// MAIN PAGES PAGE
// ============================================================

export function PagesPage() {
  const queryClient = useQueryClient();

  // ----------------------------------------------------------
  // AUDIT SELECTION
  // ----------------------------------------------------------

  const [
    selectedAuditId,
    setSelectedAuditId,
  ] = useState(readSelectedAuditId);

  // ----------------------------------------------------------
  // FILTER STATE
  // ----------------------------------------------------------

  const [filters, setFilters] =
    useState<PageFilters>({
      search: '',
      pageType: '',
      httpStatus: '',
      indexable: '',
      depth: '',
    });

  // ----------------------------------------------------------
  // PAGINATION STATE
  // ----------------------------------------------------------

  const [limit, setLimit] =
    useState<number>(DEFAULT_PAGE_SIZE);

  const [offset, setOffset] =
    useState(0);

  // ----------------------------------------------------------
  // SORT STATE
  // ----------------------------------------------------------

  const [sortBy, setSortBy] =
    useState<SortColumn>('requested_url');

  const [sortOrder, setSortOrder] =
    useState<SortOrder>('asc');

  // ----------------------------------------------------------
  // SELECTED PAGE
  // ----------------------------------------------------------

  const [selectedPage, setSelectedPage] =
    useState<PageRecord | null>(null);

  // ----------------------------------------------------------
  // AUDIT SELECTION SYNCHRONIZATION
  // ----------------------------------------------------------

  useEffect(() => {
    const handleSelection = (event: Event) => {
      const customEvent = event as CustomEvent<{
        auditId?: string;
        audit_id?: string;
      }>;

      setSelectedAuditId(
        customEvent.detail?.auditId ??
        customEvent.detail?.audit_id ??
        readSelectedAuditId(),
      );

      setOffset(0);
      setSelectedPage(null);
    };

    const handleStorage = (
      event: StorageEvent,
    ) => {
      if (
        event.key ===
        SELECTED_AUDIT_STORAGE_KEY
      ) {
        setSelectedAuditId(
          event.newValue ?? '',
        );

        setOffset(0);
        setSelectedPage(null);
      }
    };

    window.addEventListener(
      AUDIT_SELECTION_EVENT,
      handleSelection,
    );

    window.addEventListener(
      'storage',
      handleStorage,
    );

    return () => {
      window.removeEventListener(
        AUDIT_SELECTION_EVENT,
        handleSelection,
      );

      window.removeEventListener(
        'storage',
        handleStorage,
      );
    };
  }, []);

  // ----------------------------------------------------------
  // AUDIT LIST QUERY
  // ----------------------------------------------------------

  const auditsQuery = useQuery({
    queryKey: [
      ...PAGES_QUERY_KEY,
      'audits',
    ],

    queryFn: ({ signal }) =>
      auditApi.list<AuditListResponse>(
        {
          limit: AUDIT_LIST_LIMIT,
          offset: 0,
          include_archived: true,
        },
        signal,
      ),

    staleTime: 30_000,
  });

  const audits = useMemo(
    () => auditsQuery.data?.items ?? [],
    [auditsQuery.data],
  );

  // ----------------------------------------------------------
  // ACTIVE AUDIT
  // ----------------------------------------------------------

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
  // FILTER NORMALIZATION
  // ----------------------------------------------------------

  const normalizedFilters = useMemo(
    () => ({
      search: filters.search.trim(),
      page_type: filters.pageType.trim() || undefined,
      http_status:
        filters.httpStatus.trim() === ''
          ? undefined
          : Number(filters.httpStatus),
      indexable:
        filters.indexable === ''
          ? undefined
          : filters.indexable === 'true',
      depth:
        filters.depth.trim() === ''
          ? undefined
          : Number(filters.depth),
    }),
    [filters],
  );

  // ----------------------------------------------------------
  // FILTER VALIDATION
  // ----------------------------------------------------------

  const invalidHttpStatus =
    normalizedFilters.http_status !== undefined &&
    (
      !Number.isInteger(
        normalizedFilters.http_status,
      ) ||
      normalizedFilters.http_status < 100 ||
      normalizedFilters.http_status > 599
    );

  const invalidDepth =
    normalizedFilters.depth !== undefined &&
    (
      !Number.isInteger(
        normalizedFilters.depth,
      ) ||
      normalizedFilters.depth < 0
    );

  const filtersInvalid =
    invalidHttpStatus || invalidDepth;

  // ----------------------------------------------------------
  // PAGE LIST QUERY
  // ----------------------------------------------------------

  const pagesQuery = useQuery({
    queryKey: [
      ...PAGES_QUERY_KEY,
      activeAuditId,
      {
        ...normalizedFilters,
        limit,
        offset,
        sortBy,
        sortOrder,
      },
    ],

    queryFn: ({ signal }) =>
      pageApi.list<PageListResponse>(
        activeAuditId,
        {
          search: normalizedFilters.search || undefined,
          page_type: normalizedFilters.page_type,
          http_status: normalizedFilters.http_status,
          indexable: normalizedFilters.indexable,
          depth: normalizedFilters.depth,
          sort_by: sortBy,
          sort_order: sortOrder,
          limit,
          offset,
        },
        signal,
      ),

    enabled: Boolean(
      activeAuditId && !filtersInvalid,
    ),

    staleTime: 10_000,

    placeholderData: (previousData) =>
      previousData,
  });

  const pageItems =
    pagesQuery.data?.items ?? [];

  const totalPages =
    pagesQuery.data?.total ?? 0;

  // ----------------------------------------------------------
  // METRIC VALUES
  // ----------------------------------------------------------

  const indexableCount = useMemo(
    () =>
      pageItems.filter(
        (page) => isIndexable(page) === true,
      ).length,
    [pageItems],
  );

  const nonIndexableCount = useMemo(
    () =>
      pageItems.filter(
        (page) => isIndexable(page) === false,
      ).length,
    [pageItems],
  );

  // ----------------------------------------------------------
  // AUDIT SELECTION HANDLER
  // ----------------------------------------------------------

  const handleAuditChange = useCallback(
    (auditId: string) => {
      setSelectedAuditId(auditId);

      setOffset(0);

      setSelectedPage(null);

      try {
        if (auditId) {
          window.localStorage.setItem(
            SELECTED_AUDIT_STORAGE_KEY,
            auditId,
          );
        } else {
          window.localStorage.removeItem(
            SELECTED_AUDIT_STORAGE_KEY,
          );
        }
      } catch {
        // Selection remains available in component state.
      }

      window.dispatchEvent(
        new CustomEvent(
          AUDIT_SELECTION_EVENT,
          {
            detail: {
              auditId,
            },
          },
        ),
      );
    },
    [],
  );

  // ----------------------------------------------------------
  // FILTER CHANGE HANDLER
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
      httpStatus: '',
      indexable: '',
      depth: '',
    });

    setOffset(0);
  }, []);

  // ----------------------------------------------------------
  // SORT HANDLER
  // ----------------------------------------------------------

  const handleSort = useCallback(
    (column: SortColumn) => {
      if (
        !ALLOWED_SORT_COLUMNS.includes(column)
      ) {
        return;
      }

      if (sortBy === column) {
        setSortOrder((current) =>
          current === 'asc' ? 'desc' : 'asc',
        );
      } else {
        setSortBy(column);
        setSortOrder('asc');
      }

      setOffset(0);
    },
    [sortBy],
  );

  // ----------------------------------------------------------
  // PAGE SIZE HANDLER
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
  // REFRESH HANDLER
  // ----------------------------------------------------------

  const handleRefresh = useCallback(() => {
    void queryClient.invalidateQueries({
      queryKey: [
        ...PAGES_QUERY_KEY,
        activeAuditId,
      ],
    });
  }, [
    queryClient,
    activeAuditId,
  ]);

  // ----------------------------------------------------------
  // ACTIVE FILTER COUNT
  // ----------------------------------------------------------

  const activeFilterCount = Object.values(
    filters,
  ).filter(
    (value) => value.trim() !== '',
  ).length;

  // ----------------------------------------------------------
  // INITIAL LOADING
  // ----------------------------------------------------------

  if (
    auditsQuery.isLoading &&
    !auditsQuery.data
  ) {
    return (
      <main className="mx-auto w-full max-w-[1600px] space-y-6 p-5 sm:p-6 lg:p-8">
        <div className="h-8 w-40 animate-pulse rounded bg-slate-200" />

        <div className="h-36 animate-pulse rounded-xl bg-slate-100" />

        <LoadingRows />
      </main>
    );
  }

  // ----------------------------------------------------------
  // AUDIT LIST ERROR
  // ----------------------------------------------------------

  if (
    auditsQuery.isError &&
    !auditsQuery.data
  ) {
    return (
      <main className="mx-auto w-full max-w-[1600px] space-y-5 p-5 sm:p-6 lg:p-8">
        <header>
          <h1 className="text-2xl font-semibold text-slate-900">
            Pages
          </h1>

          <p className="mt-1 text-sm text-slate-500">
            Explore and inspect crawled website pages.
          </p>
        </header>

        <InlineError
          title="Unable to retrieve saved audits"
          message={
            auditsQuery.error instanceof Error
              ? auditsQuery.error.message
              : 'The audit list is unavailable.'
          }
          onRetry={() => {
            void auditsQuery.refetch();
          }}
        />
      </main>
    );
  }

  // ----------------------------------------------------------
  // MAIN RENDER
  // ----------------------------------------------------------

  return (
    <main className="mx-auto w-full max-w-[1600px] space-y-6 p-5 sm:p-6 lg:p-8">

      {/* ====================================================
          PAGE HEADER
          ==================================================== */}

      <header className="flex flex-col justify-between gap-4 sm:flex-row sm:items-start">
        <div className="flex items-center gap-3">
          <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-blue-50 text-blue-600">
            <FileSearch size={20} />
          </div>

          <div>
            <h1 className="text-2xl font-semibold tracking-tight text-slate-900">
              Pages
            </h1>

            <p className="mt-1 text-xs text-slate-500">
              Explore crawled pages and inspect page-level SEO information.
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

          Refresh pages
        </button>
      </header>

      {/* ====================================================
          AUDIT SELECTOR
          ==================================================== */}

      <section className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
        <SectionHeader
          title="Selected audit"
          description="Pages are retrieved from the selected audit archive."
        />

        {audits.length === 0 ? (
          <EmptyState
            title="No saved audits available"
            description="Create or run a website audit before exploring crawled pages."
            icon={<Globe size={22} />}
          />
        ) : (
          <div className="grid grid-cols-1 gap-4 lg:grid-cols-[1fr_auto] lg:items-end">
            <div>
              <label
                htmlFor="pages-audit-select"
                className="mb-2 block text-xs font-semibold text-slate-700"
              >
                Website audit
              </label>

              <select
                id="pages-audit-select"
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

            <span className="rounded-full bg-slate-100 px-3 py-1 text-[10px] font-medium text-slate-600">
              {selectedAudit.status
                ? formatLabel(selectedAudit.status)
                : 'Status unavailable'}
            </span>
          </div>
        )}
      </section>

      {/* ====================================================
          NO AUDITS
          ==================================================== */}

      {audits.length === 0 && (
        <EmptyState
          title="Nothing to display yet"
          description="The page listing becomes available after an audit has stored page records in its database."
        />
      )}

      {/* ====================================================
          PAGE DATA
          ==================================================== */}

      {activeAuditId && (
        <>
          {/* ==================================================
              PAGE METRICS
              ================================================== */}

          <section>
            <SectionHeader
              title="Page inventory"
              description="The total represents all pages matching the current server-side filters."
            />

            <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
              <MetricCard
                label="Matching pages"
                value={
                  pagesQuery.isLoading &&
                  !pagesQuery.data
                    ? '...'
                    : formatNumber(totalPages)
                }
                description="Total records matching the current filters."
                icon={<FileSearch size={20} />}
              />

              <MetricCard
                label="Indexable on current page"
                value={
                  pagesQuery.isLoading &&
                  !pagesQuery.data
                    ? '...'
                    : formatNumber(indexableCount)
                }
                description="Indexable records on the displayed page only."
                icon={<CheckCircle2 size={20} />}
                variant="green"
              />

              <MetricCard
                label="Non-indexable on current page"
                value={
                  pagesQuery.isLoading &&
                  !pagesQuery.data
                    ? '...'
                    : formatNumber(nonIndexableCount)
                }
                description="Non-indexable records on the displayed page only."
                icon={<XCircle size={20} />}
                variant="red"
              />

              <MetricCard
                label="Current crawl depth"
                value={
                  filters.depth || 'All'
                }
                description="Selected crawl-depth filter."
                icon={<Activity size={20} />}
                variant="amber"
              />
            </div>
          </section>

          {/* ==================================================
              FILTERS
              ================================================== */}

          <FilterBar
            filters={filters}
            onChange={handleFilterChange}
            onClear={handleClearFilters}
          />

          {/* ==================================================
              FILTER VALIDATION
              ================================================== */}

          {filtersInvalid && (
            <InlineError
              title="Invalid filter values"
              message={
                invalidHttpStatus
                  ? 'HTTP status must be a whole number between 100 and 599.'
                  : 'Crawl depth must be a non-negative whole number.'
              }
            />
          )}

          {/* ==================================================
              PAGE TABLE
              ================================================== */}

          {!filtersInvalid && (
            <section className="overflow-hidden rounded-xl border border-slate-200 bg-white shadow-sm">
              <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-200 p-4">
                <div>
                  <h2 className="text-sm font-semibold text-slate-900">
                    Crawled pages
                  </h2>

                  <p className="mt-1 text-[10px] text-slate-500">
                    Search, sort and inspect the canonical page records.
                  </p>
                </div>

                <div className="flex flex-wrap items-center gap-2">
                  {activeFilterCount > 0 && (
                    <span className="rounded-full bg-blue-50 px-2.5 py-1 text-[10px] font-semibold text-blue-700">
                      {activeFilterCount} active filters
                    </span>
                  )}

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
              </div>

              {pagesQuery.isError &&
                !pagesQuery.data && (
                  <div className="p-4">
                    <InlineError
                      title="Unable to load crawled pages"
                      message={
                        pagesQuery.error instanceof Error
                          ? pagesQuery.error.message
                          : 'The page-list API returned an error.'
                      }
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
                      message="The previous page results are still displayed. The latest refresh request failed."
                      onRetry={() => {
                        void pagesQuery.refetch();
                      }}
                    />
                  </div>
                )}

              <PageTable
                pages={pageItems}
                loading={
                  pagesQuery.isLoading &&
                  !pagesQuery.data
                }
                selectedPageId={
                  selectedPage?.page_id ?? ''
                }
                sortBy={sortBy}
                sortOrder={sortOrder}
                onSort={handleSort}
                onSelect={setSelectedPage}
              />

              {pagesQuery.data && (
                <Pagination
                  total={pagesQuery.data.total}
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
          )}

          {/* ==================================================
              DATA PROVENANCE
              ================================================== */}

          <section className="rounded-xl border border-slate-200 bg-white p-4">
            <div className="flex items-start gap-3">
              <Info
                size={16}
                className="mt-0.5 shrink-0 text-blue-600"
              />

              <div>
                <h3 className="text-xs font-semibold text-slate-700">
                  Data and pagination
                </h3>

                <p className="mt-1 text-[11px] leading-5 text-slate-500">
                  Page records are retrieved directly from
                  the selected audit's SQLite-backed API.
                  Filtering, sorting and pagination are
                  performed by the backend. The indexability
                  metric above describes only the currently
                  displayed page, not the entire audit.
                </p>
              </div>
            </div>
          </section>
        </>
      )}

      {/* ====================================================
          PAGE DETAIL DRAWER
          ==================================================== */}

      {selectedPage && activeAuditId && (
        <PageDetailPanel
          auditId={activeAuditId}
          page={selectedPage}
          onClose={() => setSelectedPage(null)}
        />
      )}

      {/* ====================================================
          FOOTER
          ==================================================== */}

      <footer className="flex flex-wrap items-center justify-between gap-2 border-t border-slate-200 pt-4">
        <div className="flex items-center gap-2 text-[10px] text-slate-400">
          <Activity size={13} />

          <span>
            Page information from the local SEO audit archive.
          </span>
        </div>

        <span className="text-[10px] text-slate-400">
          Server-side pagination · Maximum API page size: 1,000
        </span>
      </footer>
    </main>
  );
}

export default PagesPage;
