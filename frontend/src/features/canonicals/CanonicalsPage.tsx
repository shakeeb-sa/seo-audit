
/**
 * SEO Auditor — Canonicals Dashboard
 *
 * Phase 9: Dashboard Feature Pages
 *
 * Existing backend sources:
 * - extraction/technical.py
 * - analysis/canonicals.py
 * - storage/repositories/pages.py
 * - api/routes/pages.py
 *
 * Existing API:
 * GET /api/audits
 * GET /api/audits/{audit_id}/pages
 * GET /api/audits/{audit_id}/pages/{page_id}/profile
 *
 * Architecture:
 * - SQLite remains the authoritative data source.
 * - Canonical declarations come from technical extraction.
 * - Source and rendered HTML remain separate.
 * - HTTP header declarations remain identifiable.
 * - Complete evidence is loaded on demand.
 * - No target status is invented.
 * - No unimplemented analysis endpoint is assumed.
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
  ExternalLink,
  FileSearch,
  Filter,
  Globe,
  Info,
  Loader2,
  RefreshCw,
  Search,
  ShieldCheck,
  TriangleAlert,
  X,
  XCircle,
  Link2,
  Hash,
  Code2,
} from 'lucide-react';

import {
  auditApi,
  pageApi,
} from '../../lib/api-client';

// ============================================================
// CONSTANTS
// ============================================================

const QUERY_KEY = ['canonicals'] as const;

const SELECTED_AUDIT_STORAGE_KEY =
  'seo-auditor:selected-audit-id';

const AUDIT_SELECTION_EVENT =
  'seo-auditor:audit-selection-changed';

const DEFAULT_PAGE_SIZE = 50;

const PAGE_SIZE_OPTIONS = [
  25,
  50,
  100,
  250,
] as const;

const AUDIT_LIST_LIMIT = 50;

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

type CanonicalSource =
  | 'source'
  | 'rendered'
  | 'combined';

type UnknownRecord = Record<string, unknown>;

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
  audit_id?: string | null;

  requested_url?: string | null;
  normalized_url?: string | null;
  final_url?: string | null;
  canonical_url?: string | null;

  canonical_state?: string | null;

  page_type?: string | null;
  http_status?: number | null;

  title?: string | null;
  indexability?: string | null;
  is_indexable?: boolean | null;

  extraction_state?: unknown;
  extraction_results?: unknown;
  extraction_summary?: unknown;

  source_results?: unknown;
  rendered_results?: unknown;

  diagnostics?: unknown;

  [key: string]: unknown;
}

interface PageListResponse {
  audit_id: string;
  items: PageRecord[];
  total: number;
  limit: number;
  offset: number;
  has_more: boolean;
}

interface PageProfileResponse {
  audit_id: string;
  page_id: string;
  profile: PageRecord;
}

interface PageFilters {
  search: string;
  pageType: string;
  httpStatus: string;
  canonicalState: string;
}

interface CanonicalDeclaration {
  source: string;
  occurrence: number;

  raw_href: string | null;
  resolved_href: string | null;

  rel: string[];

  raw_header: string | null;

  status: string;

  is_external: boolean | null;

  attributes: Record<string, unknown>;
}

interface CanonicalDiagnostic {
  category: string;
  message: string;
  source?: string;
  field_name?: string | null;
  occurrence?: number | null;
  timestamp?: string;
  details?: UnknownRecord;
}

interface TechnicalHTMLSignals {
  source: string;
  html_available: boolean;
  html_bytes: number;

  canonical_declarations: CanonicalDeclaration[];
}

interface TechnicalPageData {
  page_url: string;
  requested_url?: string | null;
  final_url?: string | null;
  extracted_at?: string;

  source_html?: TechnicalHTMLSignals | null;
  rendered_html?: TechnicalHTMLSignals | null;

  canonical_declarations: CanonicalDeclaration[];

  source_rendered_differences?: UnknownRecord;

  diagnostics: CanonicalDiagnostic[];

  extraction_status: string;
}

interface CanonicalSummary {
  total_pages?: number;
  pages_with_canonical?: number;
  pages_without_canonical?: number;
  pages_with_unknown_canonical_evidence?: number;
  pages_with_multiple_canonicals?: number;
  pages_with_empty_canonical?: number;
  pages_with_malformed_canonical?: number;
  pages_with_external_canonical?: number;
  pages_with_self_referencing_canonical?: number;
  pages_with_redirecting_targets?: number;
  pages_with_error_targets?: number;
  pages_with_blocked_targets?: number;
  pages_with_non_indexable_targets?: number;
  pages_with_canonical_conflicts?: number;
  pages_with_canonical_loops?: number;
  pages_with_unknown_targets?: number;
}

// ============================================================
// GENERAL HELPERS
// ============================================================

function isRecord(
  value: unknown,
): value is UnknownRecord {
  return (
    typeof value === 'object' &&
    value !== null &&
    !Array.isArray(value)
  );
}

function getRecord(
  value: unknown,
): UnknownRecord | null {
  return isRecord(value) ? value : null;
}

function getArray<T>(
  value: unknown,
): T[] {
  return Array.isArray(value)
    ? value as T[]
    : [];
}

function getString(
  value: unknown,
): string | null {
  return typeof value === 'string'
    ? value
    : null;
}

function getNumber(
  value: unknown,
): number | null {
  return (
    typeof value === 'number' &&
    Number.isFinite(value)
  )
    ? value
    : null;
}

function getBoolean(
  value: unknown,
): boolean | null {
  return typeof value === 'boolean'
    ? value
    : null;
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

function getErrorMessage(
  error: unknown,
): string {
  return error instanceof Error
    ? error.message
    : 'An unexpected API error occurred.';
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

function isValidHttpUrl(
  value: string | null | undefined,
): boolean {
  if (!value) {
    return false;
  }

  try {
    const url = new URL(value);

    return (
      url.protocol === 'http:' ||
      url.protocol === 'https:'
    );
  } catch {
    return false;
  }
}

function getCanonicalStatusClasses(
  status: string,
): string {
  const normalized = status.toLowerCase();

  if (
    normalized === 'valid' ||
    normalized === 'complete' ||
    normalized === 'ok'
  ) {
    return 'bg-green-50 text-green-700 ring-green-200';
  }

  if (
    normalized === 'missing' ||
    normalized === 'empty' ||
    normalized === 'multiple' ||
    normalized === 'conflict'
  ) {
    return 'bg-amber-50 text-amber-700 ring-amber-200';
  }

  if (
    normalized === 'malformed' ||
    normalized === 'error'
  ) {
    return 'bg-red-50 text-red-700 ring-red-200';
  }

  return 'bg-slate-100 text-slate-600 ring-slate-200';
}

// ============================================================
// CANONICAL EXTRACTION NORMALIZATION
// ============================================================

/**
 * Actual persisted extraction structure:
 *
 * profile.extraction_results.source.technical
 * profile.extraction_results.rendered.technical
 *
 * TechnicalPageData:
 *
 * canonical_declarations
 * source_html.canonical_declarations
 * rendered_html.canonical_declarations
 * diagnostics
 * source_rendered_differences
 *
 * This component deliberately does not expect an
 * analysis/canonicals.py result to exist in the profile.
 */

function getTechnicalData(
  profile: PageRecord,
  source: 'source' | 'rendered',
): TechnicalPageData | null {
  const extractionResults =
    getRecord(profile.extraction_results);

  const sourceResults =
    getRecord(profile.source_results);

  const renderedResults =
    getRecord(profile.rendered_results);

  const container =
    source === 'source'
      ? getRecord(extractionResults?.source) ??
        sourceResults
      : getRecord(extractionResults?.rendered) ??
        renderedResults;

  if (!container) {
    return null;
  }

  const technical =
    getRecord(container.technical);

  if (
    !technical ||
    !Array.isArray(
      technical.canonical_declarations,
    )
  ) {
    return null;
  }

  return technical as unknown as TechnicalPageData;
}

function getCanonicalDeclarations(
  technical: TechnicalPageData | null,
): CanonicalDeclaration[] {
  if (!technical) {
    return [];
  }

  return getArray<CanonicalDeclaration>(
    technical.canonical_declarations,
  );
}

function getSourceDeclarations(
  technical: TechnicalPageData | null,
): CanonicalDeclaration[] {
  return getArray<CanonicalDeclaration>(
    technical?.source_html?.canonical_declarations,
  );
}

function getRenderedDeclarations(
  technical: TechnicalPageData | null,
): CanonicalDeclaration[] {
  return getArray<CanonicalDeclaration>(
    technical?.rendered_html?.canonical_declarations,
  );
}

function getTechnicalDiagnostics(
  technical: TechnicalPageData | null,
): CanonicalDiagnostic[] {
  return getArray<CanonicalDiagnostic>(
    technical?.diagnostics,
  );
}

function getTechnicalDifferences(
  source: TechnicalPageData | null,
  rendered: TechnicalPageData | null,
): UnknownRecord | null {
  if (source?.source_rendered_differences) {
    return source.source_rendered_differences;
  }

  if (rendered?.source_rendered_differences) {
    return rendered.source_rendered_differences;
  }

  return null;
}

function getPageCanonicalState(
  page: PageRecord,
): string {
  return (
    getString(page.canonical_state) ??
    'unknown'
  );
}

// ============================================================
// UI COMPONENTS
// ============================================================

function StatusBadge({
  status,
}: {
  status: string;
}) {
  return (
    <span
      className={[
        'inline-flex rounded-full px-2.5 py-1',
        'text-[10px] font-semibold ring-1 ring-inset',
        getCanonicalStatusClasses(status),
      ].join(' ')}
    >
      {formatLabel(status)}
    </span>
  );
}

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
  variant?: 'blue' | 'green' | 'amber' | 'red';
}) {
  const iconClasses = {
    blue: 'bg-blue-50 text-blue-600',
    green: 'bg-green-50 text-green-600',
    amber: 'bg-amber-50 text-amber-600',
    red: 'bg-red-50 text-red-600',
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

function SectionHeader({
  title,
  description,
  action,
}: {
  title: string;
  description?: string;
  action?: ReactNode;
}) {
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

function InlineError({
  title = 'Unable to retrieve information',
  message,
  onRetry,
}: {
  title?: string;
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

function FilterBar({
  filters,
  onChange,
  onClear,
}: {
  filters: PageFilters;
  onChange: (filters: PageFilters) => void;
  onClear: () => void;
}) {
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
            className="text-[11px] font-medium text-blue-600 hover:text-blue-800"
          >
            Clear filters
          </button>
        )}
      </div>

      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 xl:grid-cols-4">
        <div className="sm:col-span-2">
          <label
            htmlFor="canonicals-search"
            className="mb-1.5 block text-[10px] font-semibold text-slate-500"
          >
            Search URL or page title
          </label>

          <div className="relative">
            <Search
              size={15}
              className="absolute left-3 top-1/2 -translate-y-1/2 text-slate-400"
            />

            <input
              id="canonicals-search"
              type="search"
              maxLength={500}
              value={filters.search}
              onChange={(event) =>
                update('search', event.target.value)
              }
              placeholder="Search crawled pages..."
              className="h-10 w-full rounded-lg border border-slate-200 bg-white pl-9 pr-3 text-xs text-slate-700 outline-none placeholder:text-slate-400 focus:border-blue-400 focus:ring-2 focus:ring-blue-100"
            />
          </div>
        </div>

        <div>
          <label
            htmlFor="canonicals-page-type"
            className="mb-1.5 block text-[10px] font-semibold text-slate-500"
          >
            Page type
          </label>

          <input
            id="canonicals-page-type"
            type="text"
            maxLength={80}
            value={filters.pageType}
            onChange={(event) =>
              update('pageType', event.target.value)
            }
            placeholder="e.g. html"
            className="h-10 w-full rounded-lg border border-slate-200 bg-white px-3 text-xs text-slate-700 outline-none placeholder:text-slate-400 focus:border-blue-400 focus:ring-2 focus:ring-blue-100"
          />
        </div>

        <div>
          <label
            htmlFor="canonicals-http-status"
            className="mb-1.5 block text-[10px] font-semibold text-slate-500"
          >
            HTTP status
          </label>

          <select
            id="canonicals-http-status"
            value={filters.httpStatus}
            onChange={(event) =>
              update('httpStatus', event.target.value)
            }
            className="h-10 w-full rounded-lg border border-slate-200 bg-white px-3 text-xs text-slate-700 outline-none focus:border-blue-400"
          >
            <option value="">All statuses</option>
            <option value="200">200 — OK</option>
            <option value="301">301 — Moved</option>
            <option value="302">302 — Found</option>
            <option value="304">304 — Not Modified</option>
            <option value="307">307 — Temporary Redirect</option>
            <option value="308">308 — Permanent Redirect</option>
            <option value="400">400 — Bad Request</option>
            <option value="403">403 — Forbidden</option>
            <option value="404">404 — Not Found</option>
            <option value="410">410 — Gone</option>
            <option value="429">429 — Too Many Requests</option>
            <option value="500">500 — Server Error</option>
            <option value="502">502 — Bad Gateway</option>
            <option value="503">503 — Unavailable</option>
          </select>
        </div>

        <div>
          <label
            htmlFor="canonicals-state"
            className="mb-1.5 block text-[10px] font-semibold text-slate-500"
          >
            Stored canonical state
          </label>

          <select
            id="canonicals-state"
            value={filters.canonicalState}
            onChange={(event) =>
              update(
                'canonicalState',
                event.target.value,
              )
            }
            className="h-10 w-full rounded-lg border border-slate-200 bg-white px-3 text-xs text-slate-700 outline-none focus:border-blue-400"
          >
            <option value="">All states</option>
            <option value="valid">Valid</option>
            <option value="missing">Missing</option>
            <option value="empty">Empty</option>
            <option value="malformed">Malformed</option>
            <option value="multiple">Multiple</option>
            <option value="conflict">Conflict</option>
            <option value="unknown">Unknown</option>
          </select>
        </div>
      </div>
    </section>
  );
}

// ============================================================
// SORT HEADER
// ============================================================

function SortHeader({
  label,
  column,
  activeColumn,
  sortOrder,
  onSort,
}: {
  label: string;
  column: SortColumn;
  activeColumn: SortColumn;
  sortOrder: SortOrder;
  onSort: (column: SortColumn) => void;
}) {
  const active = activeColumn === column;

  return (
    <button
      type="button"
      onClick={() => onSort(column)}
      className="inline-flex items-center gap-1.5 text-[10px] font-semibold uppercase tracking-wide text-slate-500 hover:text-slate-900"
    >
      {label}

      {active ? (
        sortOrder === 'asc'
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
// PAGE INVENTORY
// ============================================================

function PageInventoryTable({
  pages,
  loading,
  selectedPageId,
  sortBy,
  sortOrder,
  onSort,
  onSelect,
}: {
  pages: PageRecord[];
  loading: boolean;
  selectedPageId: string;
  sortBy: SortColumn;
  sortOrder: SortOrder;
  onSort: (column: SortColumn) => void;
  onSelect: (page: PageRecord) => void;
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
        title="No matching pages"
        description="No page records match the current filters. Try another search or select a different audit."
      />
    );
  }

  return (
    <div className="overflow-x-auto">
      <table className="w-full min-w-[1050px] border-collapse text-left">
        <thead>
          <tr className="border-b border-slate-200 bg-slate-50/80">
            <th className="px-4 py-3">
              <SortHeader
                label="Page URL"
                column="requested_url"
                activeColumn={sortBy}
                sortOrder={sortOrder}
                onSort={onSort}
              />
            </th>

            <th className="px-4 py-3">
              Page title
            </th>

            <th className="px-4 py-3">
              Canonical URL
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
              <SortHeader
                label="Canonical state"
                column="canonical_url"
                activeColumn={sortBy}
                sortOrder={sortOrder}
                onSort={onSort}
              />
            </th>

            <th className="px-4 py-3">
              Details
            </th>
          </tr>
        </thead>

        <tbody className="divide-y divide-slate-100">
          {pages.map((page) => {
            const state =
              getPageCanonicalState(page);

            return (
              <tr
                key={page.page_id}
                className={[
                  'transition-colors hover:bg-slate-50',
                  selectedPageId === page.page_id
                    ? 'bg-blue-50/60'
                    : '',
                ].join(' ')}
              >
                <td className="max-w-[280px] px-4 py-3">
                  <button
                    type="button"
                    onClick={() => onSelect(page)}
                    title={getPageUrl(page)}
                    className="block max-w-full truncate text-left text-xs font-semibold text-blue-700 hover:underline"
                  >
                    {getPageUrl(page)}
                  </button>

                  <p className="mt-1 text-[10px] text-slate-400">
                    ID: {page.page_id}
                  </p>
                </td>

                <td className="max-w-[200px] px-4 py-3">
                  <p
                    className="truncate text-xs text-slate-700"
                    title={page.title ?? ''}
                  >
                    {page.title?.trim() ||
                      'Title not available'}
                  </p>
                </td>

                <td className="max-w-[260px] px-4 py-3">
                  {page.canonical_url ? (
                    <p
                      className="truncate text-xs text-slate-700"
                      title={page.canonical_url}
                    >
                      {page.canonical_url}
                    </p>
                  ) : (
                    <span className="text-xs text-slate-400">
                      Not available in summary
                    </span>
                  )}
                </td>

                <td className="px-4 py-3">
                  {typeof page.http_status === 'number' ? (
                    <span
                      className={[
                        'inline-flex rounded-md px-2 py-1',
                        'text-[10px] font-semibold ring-1 ring-inset',
                        page.http_status >= 200 &&
                        page.http_status < 300
                          ? 'bg-green-50 text-green-700 ring-green-200'
                          : page.http_status >= 300 &&
                            page.http_status < 400
                            ? 'bg-amber-50 text-amber-700 ring-amber-200'
                            : 'bg-red-50 text-red-700 ring-red-200',
                      ].join(' ')}
                    >
                      {page.http_status}
                    </span>
                  ) : (
                    <span className="text-xs text-slate-400">
                      —
                    </span>
                  )}
                </td>

                <td className="px-4 py-3">
                  <StatusBadge status={state} />
                </td>

                <td className="px-4 py-3">
                  <button
                    type="button"
                    onClick={() => onSelect(page)}
                    aria-label={`Inspect canonical evidence for ${getPageUrl(page)}`}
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

function Pagination({
  total,
  limit,
  offset,
  onPageChange,
  onPageSizeChange,
  disabled = false,
}: {
  total: number;
  limit: number;
  offset: number;
  onPageChange: (offset: number) => void;
  onPageSizeChange: (limit: number) => void;
  disabled?: boolean;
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
            htmlFor="canonicals-page-size"
            className="text-[10px] text-slate-500"
          >
            Per page
          </label>

          <select
            id="canonicals-page-size"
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
// CANONICAL DECLARATION TABLE
// ============================================================

function DeclarationTable({
  declarations,
  title,
  description,
}: {
  declarations: CanonicalDeclaration[];
  title: string;
  description: string;
}) {
  return (
    <section className="mt-6">
      <SectionHeader
        title={title}
        description={description}
      />

      {declarations.length === 0 ? (
        <div className="rounded-lg border border-dashed border-slate-200 bg-slate-50 p-4">
          <p className="text-xs text-slate-500">
            No canonical declarations were supplied for this representation.
          </p>
        </div>
      ) : (
        <div className="overflow-x-auto rounded-lg border border-slate-200">
          <table className="w-full min-w-[850px] text-left">
            <thead>
              <tr className="border-b border-slate-200 bg-slate-50">
                <th className="px-3 py-3 text-[10px] font-semibold uppercase tracking-wide text-slate-500">
                  #
                </th>

                <th className="px-3 py-3 text-[10px] font-semibold uppercase tracking-wide text-slate-500">
                  Source
                </th>

                <th className="px-3 py-3 text-[10px] font-semibold uppercase tracking-wide text-slate-500">
                  Raw href
                </th>

                <th className="px-3 py-3 text-[10px] font-semibold uppercase tracking-wide text-slate-500">
                  Resolved href
                </th>

                <th className="px-3 py-3 text-[10px] font-semibold uppercase tracking-wide text-slate-500">
                  Rel
                </th>

                <th className="px-3 py-3 text-[10px] font-semibold uppercase tracking-wide text-slate-500">
                  Status
                </th>

                <th className="px-3 py-3 text-[10px] font-semibold uppercase tracking-wide text-slate-500">
                  External
                </th>
              </tr>
            </thead>

            <tbody className="divide-y divide-slate-100">
              {declarations.map(
                (declaration, index) => (
                  <tr
                    key={`${declaration.source}-${declaration.occurrence}-${index}`}
                    className="align-top hover:bg-slate-50"
                  >
                    <td className="px-3 py-3 text-xs tabular-nums text-slate-500">
                      {declaration.occurrence}
                    </td>

                    <td className="px-3 py-3">
                      <span className="rounded-md bg-slate-100 px-2 py-1 text-[10px] font-medium text-slate-600">
                        {formatLabel(
                          declaration.source,
                        )}
                      </span>
                    </td>

                    <td className="max-w-64 px-3 py-3">
                      <p className="break-all text-xs text-slate-600">
                        {declaration.raw_href ?? '—'}
                      </p>
                    </td>

                    <td className="max-w-64 px-3 py-3">
                      {declaration.resolved_href ? (
                        <div className="space-y-1">
                          <p className="break-all text-xs text-slate-700">
                            {declaration.resolved_href}
                          </p>

                          {isValidHttpUrl(
                            declaration.resolved_href,
                          ) && (
                            <a
                              href={declaration.resolved_href}
                              target="_blank"
                              rel="noopener noreferrer"
                              className="inline-flex items-center gap-1 text-[10px] font-medium text-blue-600 hover:underline"
                            >
                              Open target
                              <ExternalLink size={10} />
                            </a>
                          )}
                        </div>
                      ) : (
                        <span className="text-xs text-slate-400">
                          Not resolved
                        </span>
                      )}
                    </td>

                    <td className="px-3 py-3">
                      <div className="flex flex-wrap gap-1">
                        {declaration.rel?.length ? (
                          declaration.rel.map(
                            (rel, relIndex) => (
                              <span
                                key={`${rel}-${relIndex}`}
                                className="rounded bg-blue-50 px-2 py-1 text-[10px] text-blue-700"
                              >
                                {rel}
                              </span>
                            ),
                          )
                        ) : (
                          <span className="text-xs text-slate-400">
                            —
                          </span>
                        )}
                      </div>
                    </td>

                    <td className="px-3 py-3">
                      <StatusBadge
                        status={
                          declaration.status ||
                          'unknown'
                        }
                      />
                    </td>

                    <td className="px-3 py-3 text-xs">
                      {declaration.is_external === true ? (
                        <span className="text-amber-700">
                          Yes
                        </span>
                      ) : declaration.is_external === false ? (
                        <span className="text-green-700">
                          No
                        </span>
                      ) : (
                        <span className="text-slate-400">
                          Unknown
                        </span>
                      )}
                    </td>
                  </tr>
                ),
              )}
            </tbody>
          </table>
        </div>
      )}

      <p className="mt-2 text-[10px] text-slate-400">
        {formatNumber(declarations.length)}
        {' '}declaration occurrences.
      </p>
    </section>
  );
}

// ============================================================
// SOURCE / RENDERED COMPARISON
// ============================================================

function SourceRenderedComparison({
  source,
  rendered,
  differences,
}: {
  source: TechnicalPageData | null;
  rendered: TechnicalPageData | null;
  differences: UnknownRecord | null;
}) {
  const sourceDeclarations =
    getSourceDeclarations(source);

  const renderedDeclarations =
    getRenderedDeclarations(rendered);

  return (
    <section className="mt-6">
      <SectionHeader
        title="Source versus rendered canonical declarations"
        description="The original HTML and rendered DOM are kept separate. A missing rendered result is not interpreted as a match."
      />

      {!rendered ? (
        <div className="rounded-lg border border-dashed border-slate-200 bg-slate-50 p-4">
          <p className="text-xs text-slate-500">
            Rendered technical extraction evidence is unavailable.
            A source/rendered comparison cannot be established.
          </p>
        </div>
      ) : (
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
          <div className="rounded-lg border border-slate-200 p-4">
            <p className="text-xs font-semibold text-slate-700">
              Source HTML
            </p>

            <p className="mt-2 text-2xl font-semibold tabular-nums text-slate-900">
              {formatNumber(
                sourceDeclarations.length,
              )}
            </p>

            <p className="mt-1 text-[10px] text-slate-400">
              Canonical declarations
            </p>

            <p className="mt-3 text-[10px] text-slate-500">
              HTML available:{' '}
              {source?.source_html?.html_available === true
                ? 'Yes'
                : source?.source_html?.html_available === false
                  ? 'No'
                  : 'Unknown'}
            </p>
          </div>

          <div className="rounded-lg border border-slate-200 p-4">
            <p className="text-xs font-semibold text-slate-700">
              Rendered HTML
            </p>

            <p className="mt-2 text-2xl font-semibold tabular-nums text-slate-900">
              {formatNumber(
                renderedDeclarations.length,
              )}
            </p>

            <p className="mt-1 text-[10px] text-slate-400">
              Canonical declarations
            </p>

            <p className="mt-3 text-[10px] text-slate-500">
              HTML available:{' '}
              {rendered.rendered_html?.html_available === true
                ? 'Yes'
                : rendered.rendered_html?.html_available === false
                  ? 'No'
                  : 'Unknown'}
            </p>
          </div>
        </div>
      )}

      {differences && (
        <div className="mt-3 rounded-lg border border-slate-200 p-4">
          <p className="text-xs font-semibold text-slate-700">
            Extractor-reported differences
          </p>

          <pre className="mt-3 max-h-72 overflow-auto whitespace-pre-wrap break-words rounded-lg bg-slate-50 p-3 text-[10px] leading-5 text-slate-600">
            {JSON.stringify(
              differences,
              null,
              2,
            )}
          </pre>
        </div>
      )}
    </section>
  );
}

// ============================================================
// HTTP HEADER DECLARATIONS
// ============================================================

function HttpHeaderDeclarations({
  declarations,
}: {
  declarations: CanonicalDeclaration[];
}) {
  const headerDeclarations =
    declarations.filter((item) =>
      item.source.toLowerCase().includes('header'),
    );

  return (
    <section className="mt-6">
      <SectionHeader
        title="HTTP Link header canonicals"
        description="Canonical declarations identified by the technical extractor from HTTP response headers."
      />

      {headerDeclarations.length === 0 ? (
        <div className="rounded-lg border border-dashed border-slate-200 bg-slate-50 p-4">
          <p className="text-xs text-slate-500">
            No HTTP Link header canonical declarations were supplied.
          </p>
        </div>
      ) : (
        <DeclarationTable
          declarations={headerDeclarations}
          title="Header declarations"
          description="Original header-based canonical observations."
        />
      )}
    </section>
  );
}

// ============================================================
// DIAGNOSTICS
// ============================================================

function CanonicalDiagnostics({
  diagnostics,
}: {
  diagnostics: CanonicalDiagnostic[];
}) {
  return (
    <section className="mt-6">
      <SectionHeader
        title="Canonical extraction diagnostics"
        description="Messages reported by technical extraction. These are not independently calculated canonical target findings."
      />

      {diagnostics.length === 0 ? (
        <div className="rounded-lg border border-dashed border-slate-200 bg-slate-50 p-4">
          <p className="text-xs text-slate-500">
            No canonical extraction diagnostics were supplied.
          </p>
        </div>
      ) : (
        <div className="space-y-2">
          {diagnostics.map((diagnostic, index) => (
            <div
              key={`${diagnostic.category}-${index}`}
              className="flex items-start gap-3 rounded-lg border border-slate-200 p-3"
            >
              <div className="mt-0.5">
                {diagnostic.category.includes('error') ? (
                  <XCircle
                    size={15}
                    className="text-red-600"
                  />
                ) : diagnostic.category.includes('conflict') ? (
                  <TriangleAlert
                    size={15}
                    className="text-amber-600"
                  />
                ) : (
                  <Info
                    size={15}
                    className="text-blue-600"
                  />
                )}
              </div>

              <div className="min-w-0 flex-1">
                <p className="text-xs font-semibold text-slate-800">
                  {formatLabel(
                    diagnostic.category,
                  )}
                </p>

                <p className="mt-1 break-words text-xs leading-5 text-slate-600">
                  {diagnostic.message}
                </p>

                <p className="mt-2 text-[10px] text-slate-400">
                  {diagnostic.source
                    ? `Source: ${diagnostic.source}`
                    : 'Source unavailable'}
                  {diagnostic.field_name
                    ? ` · Field: ${diagnostic.field_name}`
                    : ''}
                  {diagnostic.occurrence !== null &&
                    diagnostic.occurrence !== undefined
                    ? ` · Occurrence: #${diagnostic.occurrence}`
                    : ''}
                  {diagnostic.timestamp
                    ? ` · ${formatDate(diagnostic.timestamp)}`
                    : ''}
                </p>

                {diagnostic.details && (
                  <details className="mt-2">
                    <summary className="cursor-pointer text-[10px] font-medium text-blue-600">
                      View diagnostic details
                    </summary>

                    <pre className="mt-2 max-h-48 overflow-auto whitespace-pre-wrap break-words rounded-lg bg-slate-50 p-3 text-[10px] leading-5 text-slate-600">
                      {JSON.stringify(
                        diagnostic.details,
                        null,
                        2,
                      )}
                    </pre>
                  </details>
                )}
              </div>
            </div>
          ))}
        </div>
      )}
    </section>
  );
}

// ============================================================
// CANONICAL ATTRIBUTES
// ============================================================

function CanonicalAttributes({
  declarations,
}: {
  declarations: CanonicalDeclaration[];
}) {
  const [selectedOccurrence, setSelectedOccurrence] =
    useState<number | null>(null);

  const selectedDeclaration =
    declarations.find(
      (item) =>
        item.occurrence === selectedOccurrence,
    );

  return (
    <section className="mt-6">
      <SectionHeader
        title="Canonical declaration attributes"
        description="Inspect attributes retained for individual canonical declarations."
      />

      {declarations.length === 0 ? (
        <div className="rounded-lg border border-dashed border-slate-200 bg-slate-50 p-4">
          <p className="text-xs text-slate-500">
            No canonical declaration attributes are available.
          </p>
        </div>
      ) : (
        <div className="space-y-3">
          <select
            aria-label="Select canonical declaration"
            value={selectedOccurrence ?? ''}
            onChange={(event) =>
              setSelectedOccurrence(
                event.target.value
                  ? Number(event.target.value)
                  : null,
              )
            }
            className="h-9 w-full rounded-lg border border-slate-200 bg-white px-3 text-xs outline-none focus:border-blue-400 sm:max-w-md"
          >
            <option value="">
              Select a declaration
            </option>

            {declarations.map(
              (declaration, index) => (
                <option
                  key={`${declaration.source}-${declaration.occurrence}-${index}`}
                  value={declaration.occurrence}
                >
                  #{declaration.occurrence}
                  {' — '}
                  {formatLabel(declaration.source)}
                  {' — '}
                  {declaration.resolved_href ??
                    declaration.raw_href ??
                    'No href'}
                </option>
              ),
            )}
          </select>

          {selectedDeclaration && (
            <div className="rounded-lg border border-slate-200 p-4">
              <p className="text-xs font-semibold text-slate-700">
                Declaration attributes
              </p>

              <pre className="mt-3 max-h-72 overflow-auto whitespace-pre-wrap break-words rounded-lg bg-slate-50 p-3 text-[10px] leading-5 text-slate-600">
                {JSON.stringify(
                  selectedDeclaration.attributes,
                  null,
                  2,
                )}
              </pre>

              {selectedDeclaration.raw_header && (
                <>
                  <p className="mt-4 text-xs font-semibold text-slate-700">
                    Original HTTP header
                  </p>

                  <pre className="mt-2 whitespace-pre-wrap break-all rounded-lg bg-slate-50 p-3 text-[10px] leading-5 text-slate-600">
                    {selectedDeclaration.raw_header}
                  </pre>
                </>
              )}
            </div>
          )}
        </div>
      )}
    </section>
  );
}

// ============================================================
// DETAIL ROW
// ============================================================

function DetailRow({
  label,
  value,
}: {
  label: string;
  value: ReactNode;
}) {
  return (
    <div className="grid grid-cols-1 gap-1 border-b border-slate-100 py-3 sm:grid-cols-[165px_1fr] sm:gap-3">
      <dt className="text-[10px] font-medium uppercase tracking-wide text-slate-400">
        {label}
      </dt>

      <dd className="min-w-0 break-words text-xs text-slate-700">
        {value}
      </dd>
    </div>
  );
}

// ============================================================
// PAGE DETAIL PANEL
// ============================================================

function CanonicalDetailPanel({
  auditId,
  page,
  onClose,
}: {
  auditId: string;
  page: PageRecord;
  onClose: () => void;
}) {
  const profileQuery = useQuery({
    queryKey: [
      ...QUERY_KEY,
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

    enabled: Boolean(
      auditId && page.page_id,
    ),

    staleTime: 30_000,
  });

  const profile =
    profileQuery.data?.profile ?? page;

  const sourceTechnical =
    getTechnicalData(profile, 'source');

  const renderedTechnical =
    getTechnicalData(profile, 'rendered');

  const sourceDeclarations =
    getSourceDeclarations(sourceTechnical);

  const renderedDeclarations =
    getRenderedDeclarations(renderedTechnical);

  const combinedDeclarations = [
    ...getCanonicalDeclarations(sourceTechnical),
    ...getCanonicalDeclarations(renderedTechnical),
  ];

  const uniqueDeclarations = useMemo(() => {
    const seen = new Set<string>();

    return combinedDeclarations.filter(
      (item, index) => {
        const key = [
          item.source,
          item.occurrence,
          item.raw_href,
          item.resolved_href,
          index,
        ].join('|');

        if (seen.has(key)) {
          return false;
        }

        seen.add(key);

        return true;
      },
    );
  }, [combinedDeclarations]);

  const diagnostics = [
    ...getTechnicalDiagnostics(sourceTechnical),
    ...getTechnicalDiagnostics(renderedTechnical),
  ];

  const differences =
    getTechnicalDifferences(
      sourceTechnical,
      renderedTechnical,
    );

  const sourceAvailable =
    sourceTechnical?.source_html?.html_available === true;

  const sourceHeaderDeclarations =
    uniqueDeclarations.filter((item) =>
      item.source.toLowerCase().includes('header'),
    );

  const storedCanonicalState =
    getPageCanonicalState(profile);

  const canonicalUrl =
    profile.canonical_url ?? null;

  const sourceCanonicalCount =
    sourceDeclarations.length;

  const renderedCanonicalCount =
    renderedDeclarations.length;

  const technicalExtractionStatus =
    sourceTechnical?.extraction_status ??
    'unavailable';

  const details = [
    {
      label: 'Page URL',
      value: getPageUrl(profile),
    },
    {
      label: 'Final URL',
      value: profile.final_url ?? 'Not available',
    },
    {
      label: 'Canonical URL',
      value: canonicalUrl ?? 'Not available',
    },
    {
      label: 'HTTP status',
      value: profile.http_status ?? 'Not available',
    },
    {
      label: 'Stored canonical state',
      value: <StatusBadge status={storedCanonicalState} />,
    },
    {
      label: 'Technical extraction status',
      value: formatLabel(technicalExtractionStatus),
    },
    {
      label: 'Source HTML available',
      value: sourceTechnical
        ? sourceAvailable
          ? 'Yes'
          : 'No'
        : 'Not available',
    },
    {
      label: 'Source canonical declarations',
      value: formatNumber(sourceCanonicalCount),
    },
    {
      label: 'Rendered canonical declarations',
      value: formatNumber(renderedCanonicalCount),
    },
    {
      label: 'HTTP header declarations',
      value: formatNumber(
        sourceHeaderDeclarations.length,
      ),
    },
    {
      label: 'Extraction timestamp',
      value: formatDate(
        sourceTechnical?.extracted_at,
      ),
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
        aria-labelledby="canonical-detail-title"
        className="flex h-full w-full max-w-4xl flex-col overflow-hidden bg-white shadow-2xl"
      >
        {/* Header */}

        <header className="flex items-start justify-between gap-3 border-b border-slate-200 p-5">
          <div className="min-w-0">
            <div className="flex items-center gap-2">
              <Link2
                size={16}
                className="text-blue-600"
              />

              <span className="text-[10px] font-semibold uppercase tracking-wide text-slate-400">
                Canonical inspection
              </span>
            </div>

            <h2
              id="canonical-detail-title"
              className="mt-2 break-all text-sm font-semibold text-slate-900"
            >
              {getPageUrl(page)}
            </h2>

            <p className="mt-1 text-[11px] text-slate-500">
              {profile.title?.trim() ||
                'Page title not available'}
            </p>
          </div>

          <button
            type="button"
            onClick={onClose}
            aria-label="Close canonical inspection"
            className="flex h-9 w-9 shrink-0 items-center justify-center rounded-lg text-slate-500 hover:bg-slate-100"
          >
            <X size={17} />
          </button>
        </header>

        {/* Body */}

        <div className="min-h-0 flex-1 overflow-y-auto p-5">
          {profileQuery.isLoading && (
            <div
              role="status"
              className="mb-4 flex items-center gap-2 rounded-lg bg-blue-50 p-3 text-xs text-blue-700"
            >
              <Loader2
                size={15}
                className="animate-spin"
              />

              Retrieving complete canonical extraction evidence...
            </div>
          )}

          {profileQuery.isError && (
            <div className="mb-4">
              <InlineError
                title="Complete page profile unavailable"
                message={getErrorMessage(
                  profileQuery.error,
                )}
                onRetry={() => {
                  void profileQuery.refetch();
                }}
              />
            </div>
          )}

          {!sourceTechnical &&
            !profileQuery.isLoading && (
              <div className="mb-5">
                <InlineError
                  title="Technical canonical extraction unavailable"
                  message="The page profile did not expose the expected source technical extraction record. This does not establish that the page has no canonical declaration."
                />
              </div>
            )}

          {/* Summary */}

          {sourceTechnical && (
            <>
              <section>
                <SectionHeader
                  title="Canonical evidence summary"
                  description="Counts below describe extracted declarations, not independently verified canonical target outcomes."
                />

                <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
                  <MetricCard
                    label="Source declarations"
                    value={formatNumber(
                      sourceCanonicalCount,
                    )}
                    description="Declarations found in source HTML and associated technical extraction."
                    icon={<Code2 size={19} />}
                  />

                  <MetricCard
                    label="Rendered declarations"
                    value={formatNumber(
                      renderedCanonicalCount,
                    )}
                    description="Declarations found in rendered HTML."
                    icon={<Activity size={19} />}
                    variant="blue"
                  />

                  <MetricCard
                    label="HTTP header declarations"
                    value={formatNumber(
                      sourceHeaderDeclarations.length,
                    )}
                    description="Canonical declarations identified from HTTP Link headers."
                    icon={<Globe size={19} />}
                    variant="green"
                  />

                  <MetricCard
                    label="Extraction diagnostics"
                    value={formatNumber(
                      diagnostics.length,
                    )}
                    description="Technical extraction messages."
                    icon={<AlertCircle size={19} />}
                    variant="amber"
                  />
                </div>
              </section>

              {/* Canonical URL */}

              <section className="mt-6">
                <SectionHeader
                  title="Stored canonical URL"
                  description="Canonical URL stored in the compact canonical page record."
                />

                <div className="rounded-xl border border-slate-200 p-4">
                  {canonicalUrl ? (
                    <>
                      <p className="break-all text-xs font-medium text-slate-800">
                        {canonicalUrl}
                      </p>

                      {isValidHttpUrl(canonicalUrl) && (
                        <a
                          href={canonicalUrl}
                          target="_blank"
                          rel="noopener noreferrer"
                          className="mt-3 inline-flex items-center gap-1.5 text-[11px] font-medium text-blue-600 hover:underline"
                        >
                          Open canonical URL
                          <ExternalLink size={12} />
                        </a>
                      )}
                    </>
                  ) : (
                    <p className="text-xs text-slate-500">
                      No canonical URL is present in the compact page record.
                      Complete declaration evidence is shown separately below.
                    </p>
                  )}

                  <div className="mt-3">
                    <StatusBadge
                      status={storedCanonicalState}
                    />
                  </div>
                </div>
              </section>

              {/* Source declarations */}

              <DeclarationTable
                declarations={sourceDeclarations}
                title="Source HTML canonical declarations"
                description="Every source HTML canonical occurrence returned by the technical extractor."
              />

              {/* HTTP headers */}

              <HttpHeaderDeclarations
                declarations={uniqueDeclarations}
              />

              {/* Rendered declarations */}

              <DeclarationTable
                declarations={renderedDeclarations}
                title="Rendered HTML canonical declarations"
                description="Canonical occurrences returned by rendered DOM extraction."
              />

              {/* Source / rendered */}

              <SourceRenderedComparison
                source={sourceTechnical}
                rendered={renderedTechnical}
                differences={differences}
              />

              {/* Attributes */}

              <CanonicalAttributes
                declarations={uniqueDeclarations}
              />

              {/* Diagnostics */}

              <CanonicalDiagnostics
                diagnostics={diagnostics}
              />

              {/* Extraction details */}

              <section className="mt-6">
                <SectionHeader
                  title="Technical extraction details"
                  description="Underlying page and canonical extraction information."
                />

                <dl className="rounded-xl border border-slate-200 px-4">
                  {details.map((item) => (
                    <DetailRow
                      key={item.label}
                      label={item.label}
                      value={item.value}
                    />
                  ))}

                  <DetailRow
                    label="Total inspected declarations"
                    value={formatNumber(
                      uniqueDeclarations.length,
                    )}
                  />

                  <DetailRow
                    label="Source HTML bytes"
                    value={formatNumber(
                      sourceTechnical.source_html?.html_bytes,
                    )}
                  />

                  <DetailRow
                    label="Rendered HTML bytes"
                    value={formatNumber(
                      renderedTechnical?.rendered_html?.html_bytes,
                    )}
                  />

                  <DetailRow
                    label="Extraction diagnostics"
                    value={formatNumber(
                      diagnostics.length,
                    )}
                  />
                </dl>
              </section>

              {/* Analysis integration notice */}

              <section className="mt-6 rounded-xl border border-blue-200 bg-blue-50/50 p-4">
                <div className="flex items-start gap-3">
                  <Info
                    size={16}
                    className="mt-0.5 shrink-0 text-blue-600"
                  />

                  <div>
                    <h3 className="text-xs font-semibold text-blue-900">
                      Canonical target analysis
                    </h3>

                    <p className="mt-1 text-[11px] leading-5 text-blue-800">
                      The Python canonical analysis engine supports
                      target HTTP status, indexability, redirect,
                      chain, loop, sitemap and internal-link analysis.
                      Those results are not exposed by the current
                      page-profile API contract inspected for this
                      implementation. They are therefore not reported
                      here as completed findings.
                    </p>
                  </div>
                </div>
              </section>
            </>
          )}

          {!sourceTechnical &&
            !profileQuery.isLoading &&
            !profileQuery.isError && (
              <EmptyState
                title="No technical canonical result"
                description="The complete page profile did not expose the expected technical extraction record. The dashboard cannot determine canonical declaration counts from the compact page record alone."
              />
            )}
        </div>

        {/* Footer */}

        <footer className="border-t border-slate-200 p-4">
          <button
            type="button"
            onClick={onClose}
            className="h-9 w-full rounded-lg border border-slate-200 text-xs font-semibold text-slate-700 hover:bg-slate-50"
          >
            Close canonical inspection
          </button>
        </footer>
      </aside>
    </div>
  );
}

// ============================================================
// MAIN CANONICALS PAGE
// ============================================================

export function CanonicalsPage() {
  const queryClient = useQueryClient();

  // ----------------------------------------------------------
  // AUDIT SELECTION
  // ----------------------------------------------------------

  const [
    selectedAuditId,
    setSelectedAuditId,
  ] = useState(readSelectedAuditId);

  // ----------------------------------------------------------
  // FILTERS
  // ----------------------------------------------------------

  const [filters, setFilters] =
    useState<PageFilters>({
      search: '',
      pageType: '',
      httpStatus: '',
      canonicalState: '',
    });

  // ----------------------------------------------------------
  // PAGINATION
  // ----------------------------------------------------------

  const [limit, setLimit] =
    useState<number>(DEFAULT_PAGE_SIZE);

  const [offset, setOffset] =
    useState(0);

  // ----------------------------------------------------------
  // SORTING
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
      ...QUERY_KEY,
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
  // NORMALIZED FILTERS
  // ----------------------------------------------------------

  const normalizedFilters = useMemo(
    () => ({
      search: filters.search.trim(),
      pageType:
        filters.pageType.trim(),
      httpStatus:
        filters.httpStatus.trim() === ''
          ? undefined
          : Number(filters.httpStatus),
      canonicalState:
        filters.canonicalState.trim().toLowerCase(),
    }),
    [filters],
  );

  const invalidHttpStatus =
    normalizedFilters.httpStatus !== undefined &&
    (
      !Number.isInteger(
        normalizedFilters.httpStatus,
      ) ||
      normalizedFilters.httpStatus < 100 ||
      normalizedFilters.httpStatus > 599
    );

  // ----------------------------------------------------------
  // SERVER-SIDE PAGE LIST QUERY
  // ----------------------------------------------------------

  const pagesQuery = useQuery({
    queryKey: [
      ...QUERY_KEY,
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
          search:
            normalizedFilters.search || undefined,

          page_type:
            normalizedFilters.pageType || undefined,

          http_status:
            normalizedFilters.httpStatus,

          sort_by: sortBy,
          sort_order: sortOrder,

          limit,
          offset,
        },
        signal,
      ),

    enabled: Boolean(
      activeAuditId &&
      !invalidHttpStatus,
    ),

    staleTime: 10_000,

    placeholderData: (previousData) =>
      previousData,
  });

  const pages =
    pagesQuery.data?.items ?? [];

  const totalPages =
    pagesQuery.data?.total ?? 0;

  // ----------------------------------------------------------
  // PAGE-LEVEL INVENTORY METRICS
  // ----------------------------------------------------------

  const pageMetrics = useMemo(() => {
    const withStoredCanonical = pages.filter(
      (page) =>
        Boolean(
          page.canonical_url?.trim(),
        ),
    ).length;

    const withStoredState = pages.filter(
      (page) =>
        Boolean(
          page.canonical_state?.trim(),
        ),
    ).length;

    const externalOrUnknown =
      pages.filter((page) =>
        ['unknown', 'external'].includes(
          getPageCanonicalState(page).toLowerCase(),
        ),
      ).length;

    return {
      withStoredCanonical,
      withStoredState,
      externalOrUnknown,
      withoutStoredCanonical:
        pages.length - withStoredCanonical,
    };
  }, [pages]);

  // ----------------------------------------------------------
  // AUDIT SELECTION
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
        // Component state retains the selection.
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
      httpStatus: '',
      canonicalState: '',
    });

    setOffset(0);
  }, []);

  // ----------------------------------------------------------
  // SORTING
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
          current === 'asc'
            ? 'desc'
            : 'asc',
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
    void queryClient.invalidateQueries({
      queryKey: [
        ...QUERY_KEY,
        activeAuditId,
      ],
    });
  }, [
    queryClient,
    activeAuditId,
  ]);

  // ----------------------------------------------------------
  // FILTER COUNT
  // ----------------------------------------------------------

  const activeFilterCount =
    Object.values(filters).filter(
      (value) => value.trim() !== '',
    ).length;

  // ----------------------------------------------------------
  // INITIAL AUDIT LOADING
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
            Canonicals
          </h1>

          <p className="mt-1 text-xs text-slate-500">
            Inspect canonical declarations and canonicalization evidence.
          </p>
        </header>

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
  // MAIN RENDER
  // ----------------------------------------------------------

  return (
    <main className="mx-auto w-full max-w-[1600px] space-y-6 p-5 sm:p-6 lg:p-8">

      {/* HEADER */}

      <header className="flex flex-col justify-between gap-4 sm:flex-row sm:items-start">
        <div className="flex items-center gap-3">
          <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-blue-50 text-blue-600">
            <Link2 size={20} />
          </div>

          <div>
            <h1 className="text-2xl font-semibold tracking-tight text-slate-900">
              Canonicals
            </h1>

            <p className="mt-1 text-xs text-slate-500">
              Inspect canonical URLs, declarations, HTTP headers and source/rendered differences.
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

          Refresh canonicals
        </button>
      </header>

      {/* AUDIT SELECTOR */}

      <section className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
        <SectionHeader
          title="Selected audit"
          description="Canonical evidence is retrieved from the selected audit's canonical page records."
        />

        {audits.length === 0 ? (
          <EmptyState
            title="No saved audits available"
            description="Create or run a website audit before inspecting canonical declarations."
          />
        ) : (
          <div className="grid grid-cols-1 gap-4 lg:grid-cols-[1fr_auto] lg:items-end">
            <div>
              <label
                htmlFor="canonicals-audit-select"
                className="mb-2 block text-xs font-semibold text-slate-700"
              >
                Website audit
              </label>

              <select
                id="canonicals-audit-select"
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

      {/* NO AUDITS */}

      {audits.length === 0 && (
        <EmptyState
          title="No canonical data to display"
          description="Canonical evidence becomes available after pages have been crawled and technical extraction has processed their responses."
        />
      )}

      {/* ACTIVE AUDIT */}

      {activeAuditId && (
        <>
          {/* INVENTORY METRICS */}

          <section>
            <SectionHeader
              title="Canonical inventory"
              description="These counts describe the currently displayed page of results. They use fields returned by the existing page-list API."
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
                description="Pages matching the current server-side filters."
                icon={<FileSearch size={20} />}
              />

              <MetricCard
                label="Stored canonical URL"
                value={
                  pagesQuery.isLoading &&
                  !pagesQuery.data
                    ? '...'
                    : formatNumber(
                        pageMetrics.withStoredCanonical,
                      )
                }
                description="Current result pages with a canonical_url value in the compact record."
                icon={<CheckCircle2 size={20} />}
                variant="green"
              />

              <MetricCard
                label="Stored canonical state"
                value={
                  pagesQuery.isLoading &&
                  !pagesQuery.data
                    ? '...'
                    : formatNumber(
                        pageMetrics.withStoredState,
                      )
                }
                description="Current result pages with a canonical_state value."
                icon={<Activity size={20} />}
                variant="blue"
              />

              <MetricCard
                label="Canonical URL unavailable"
                value={
                  pagesQuery.isLoading &&
                  !pagesQuery.data
                    ? '...'
                    : formatNumber(
                        pageMetrics.withoutStoredCanonical,
                      )
                }
                description="Compact records without canonical_url. Full extraction evidence must be inspected before classifying a page."
                icon={<AlertCircle size={20} />}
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

          {/* INVALID STATUS */}

          {invalidHttpStatus && (
            <InlineError
              title="Invalid HTTP status"
              message="HTTP status must be a whole number between 100 and 599."
            />
          )}

          {/* PAGE INVENTORY */}

          {!invalidHttpStatus && (
            <section className="overflow-hidden rounded-xl border border-slate-200 bg-white shadow-sm">
              <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-200 p-4">
                <div>
                  <h2 className="text-sm font-semibold text-slate-900">
                    Crawled page inventory
                  </h2>

                  <p className="mt-1 text-[10px] text-slate-500">
                    Select a page to retrieve its complete canonical extraction evidence.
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
                      title="Unable to retrieve page records"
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
                      title="Page inventory refresh failed"
                      message="The previous results remain visible. The latest API request failed."
                      onRetry={() => {
                        void pagesQuery.refetch();
                      }}
                    />
                  </div>
                )}

              <PageInventoryTable
                pages={pages}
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

          {/* EVIDENCE EXPLANATION */}

          <section className="rounded-xl border border-slate-200 bg-white p-4">
            <div className="flex items-start gap-3">
              <Info
                size={16}
                className="mt-0.5 shrink-0 text-blue-600"
              />

              <div>
                <h3 className="text-xs font-semibold text-slate-700">
                  Canonical evidence and analysis
                </h3>

                <p className="mt-1 text-[11px] leading-5 text-slate-500">
                  The technical extractor preserves HTML and HTTP
                  canonical declarations. The Python canonical
                  analysis engine provides additional target-level
                  checks, but those results are not currently
                  exposed through the inspected page-profile
                  contract. This dashboard does not infer target
                  HTTP status, target indexability, redirect
                  chains or sitemap consistency from a URL alone.
                </p>
              </div>
            </div>
          </section>
        </>
      )}

      {/* DETAIL PANEL */}

      {selectedPage && activeAuditId && (
        <CanonicalDetailPanel
          auditId={activeAuditId}
          page={selectedPage}
          onClose={() => setSelectedPage(null)}
        />
      )}

      {/* FOOTER */}

      <footer className="flex flex-wrap items-center justify-between gap-2 border-t border-slate-200 pt-4">
        <div className="flex items-center gap-2 text-[10px] text-slate-400">
          <ShieldCheck size={13} />

          <span>
            Canonical evidence is read from the local audit archive.
          </span>
        </div>

        <span className="text-[10px] text-slate-400">
          HTML · HTTP Link headers · Source/rendered evidence
        </span>
      </footer>
    </main>
  );
}

export default CanonicalsPage;
