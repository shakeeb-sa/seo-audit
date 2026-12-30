
/**
 * SEO Auditor — Headings Dashboard
 *
 * Phase 9: Dashboard Feature Pages
 *
 * Uses the existing extraction/headings.py implementation
 * through the canonical page-profile API.
 *
 * Features:
 * - Audit selection.
 * - Server-side page pagination.
 * - Server-side URL/title search.
 * - Page-type and HTTP-status filters.
 * - H1-H6 heading inventory.
 * - Heading level counts.
 * - Empty and whitespace-only heading inspection.
 * - Duplicate heading groups.
 * - Multiple H1 observations.
 * - Heading hierarchy events.
 * - Skipped heading levels.
 * - Original heading text.
 * - Normalized heading text.
 * - Heading occurrence numbers.
 * - DOM paths.
 * - Heading HTML attributes.
 * - Source/rendered heading separation.
 * - Source/rendered comparison.
 * - Extraction diagnostics.
 * - On-demand page-profile retrieval.
 *
 * Existing API:
 * GET /api/audits
 * GET /api/audits/{audit_id}/pages
 * GET /api/audits/{audit_id}/pages/{page_id}/profile
 *
 * Existing extractor:
 * extraction/headings.py
 *
 * Important:
 * - Does not calculate SEO scores.
 * - Does not invent missing heading evidence.
 * - Does not merge source and rendered headings.
 * - Does not remove duplicate occurrences.
 * - Does not treat unavailable extraction as an empty heading result.
 * - Uses only backend-supported page filters and sort columns.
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
  Code2,
  ExternalLink,
  FileSearch,
  Filter,
  GitBranch,
  Hash,
  Info,
  Loader2,
  RefreshCw,
  Search,
  ShieldCheck,
  TriangleAlert,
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

const QUERY_KEY = [
  'headings',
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

const HEADING_LEVELS = [
  'H1',
  'H2',
  'H3',
  'H4',
  'H5',
  'H6',
] as const;

type HeadingLevel =
  (typeof HEADING_LEVELS)[number];

type SortColumn =
  (typeof ALLOWED_SORT_COLUMNS)[number];

type SortOrder = 'asc' | 'desc';

type HeadingSource =
  | 'source'
  | 'rendered';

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
  http_status?: number | null;
  content_type?: string | null;

  title?: string | null;
  h1?: string | null;

  indexability?: string | null;
  is_indexable?: boolean | null;

  depth?: number | null;
  word_count?: number | null;

  extraction_state?: unknown;
  extraction_results?: unknown;
  extraction_summary?: unknown;

  source_results?: unknown;
  rendered_results?: unknown;

  diagnostics?: unknown;

  created_at?: string | null;
  updated_at?: string | null;
  first_seen_at?: string | null;
  fetched_at?: string | null;

  [key: string]: unknown;
}

interface PageListResponse {
  audit_id: string;
  items: PageRecord[];
  total: number;
  limit: number;
  offset: number;
  has_more: boolean;
  filters?: UnknownRecord;
  sorting?: UnknownRecord;
}

interface PageProfileResponse {
  audit_id?: string;
  page_id: string;
  profile: PageRecord;
}

interface PageFilters {
  search: string;
  pageType: string;
  httpStatus: string;
}

interface HeadingOccurrence {
  occurrence: number;
  level: number;
  tag_name: string;
  level_occurrence: number;

  raw_text: string;
  normalized_text: string;

  text_length: number;

  empty: boolean;
  whitespace_only: boolean;

  duplicate: boolean;
  duplicate_group_id: string | null;
  duplicate_of_occurrences: number[];

  source: string;
  dom_path: string;

  attributes: Record<string, unknown>;

  text_hash?: string;
}

interface HeadingDuplicateGroup {
  group_id: string;
  normalized_text: string;

  original_values: string[];

  occurrences: number[];
  levels: number[];

  count: number;
  cross_level: boolean;
}

interface HeadingHierarchyEvent {
  event_type: string;
  message: string;

  occurrence: number | null;

  previous_level: number | null;
  current_level: number | null;

  skipped_levels: number[];

  severity: string;
}

interface HeadingDiagnostic {
  category: string;
  message: string;
  source: string;
  severity: string;

  occurrence?: number | null;
  field_name?: string | null;

  details?: UnknownRecord;
  timestamp?: string;
}

interface HeadingHTMLResult {
  source: string;
  html_available: boolean;
  html_bytes: number;

  headings: HeadingOccurrence[];

  duplicate_groups: HeadingDuplicateGroup[];

  hierarchy_events: HeadingHierarchyEvent[];

  diagnostics: HeadingDiagnostic[];

  heading_counts: Record<string, number>;

  total_headings: number;
  total_empty_headings: number;
  total_duplicate_headings: number;
  total_unique_heading_texts: number;
}

interface HeadingSummary {
  h1_count: number;
  h2_count: number;
  h3_count: number;
  h4_count: number;
  h5_count: number;
  h6_count: number;

  total_headings: number;
  empty_headings: number;
  duplicate_headings: number;
  unique_heading_texts: number;

  multiple_h1: boolean;
  has_h1: boolean;

  skipped_hierarchy_levels: number;

  first_h1_text: string | null;
  all_h1_texts: string[];
}

interface HeadingPageData {
  page_url: string;
  extracted_at: string;

  source: HeadingHTMLResult;
  rendered: HeadingHTMLResult | null;

  summary: HeadingSummary;

  source_rendered_differences: UnknownRecord;

  diagnostics: HeadingDiagnostic[];

  extraction_status: string;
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

function getPageTitle(
  page: PageRecord,
): string {
  return page.title?.trim() ||
    'Title not available';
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

// ============================================================
// HEADING LEVEL HELPERS
// ============================================================

function getHeadingLevel(
  level: number,
): HeadingLevel | null {
  if (
    !Number.isInteger(level) ||
    level < 1 ||
    level > 6
  ) {
    return null;
  }

  return `H${level}` as HeadingLevel;
}

function getHeadingLevelClasses(
  level: number,
): string {
  const classes: Record<number, string> = {
    1: 'bg-blue-50 text-blue-700 ring-blue-200',
    2: 'bg-indigo-50 text-indigo-700 ring-indigo-200',
    3: 'bg-violet-50 text-violet-700 ring-violet-200',
    4: 'bg-purple-50 text-purple-700 ring-purple-200',
    5: 'bg-slate-100 text-slate-700 ring-slate-200',
    6: 'bg-gray-100 text-gray-600 ring-gray-200',
  };

  return classes[level] ??
    'bg-slate-100 text-slate-600 ring-slate-200';
}

function getSeverityClasses(
  severity: string,
): string {
  const normalized = severity.toLowerCase();

  if (
    normalized === 'error' ||
    normalized === 'critical'
  ) {
    return 'bg-red-50 text-red-700 ring-red-200';
  }

  if (
    normalized === 'warning' ||
    normalized === 'high'
  ) {
    return 'bg-amber-50 text-amber-700 ring-amber-200';
  }

  return 'bg-blue-50 text-blue-700 ring-blue-200';
}

function getOccurrenceState(
  heading: HeadingOccurrence,
): 'empty' | 'whitespace' | 'present' {
  if (heading.empty) {
    return 'empty';
  }

  if (heading.whitespace_only) {
    return 'whitespace';
  }

  return 'present';
}

// ============================================================
// HEADING PAYLOAD NORMALIZATION
// ============================================================

/**
 * The page coordinator stores extractor results independently
 * under source and rendered extraction representations.
 *
 * Expected canonical locations:
 *
 * profile.extraction_results.source.headings
 * profile.extraction_results.rendered.headings
 *
 * The extractor returns HeadingHTMLResult for each HTML
 * representation. It does not return a merged result.
 *
 * This function also recognizes the expanded profile's
 * source_results and rendered_results compatibility fields.
 */

function getHeadingResult(
  profile: PageRecord,
  source: HeadingSource,
): HeadingHTMLResult | null {
  const extractionResults =
    getRecord(profile.extraction_results);

  const sourceResults =
    getRecord(profile.source_results);

  const renderedResults =
    getRecord(profile.rendered_results);

  const primaryContainer =
    source === 'source'
      ? getRecord(extractionResults?.source)
      : getRecord(extractionResults?.rendered);

  const compatibilityContainer =
    source === 'source'
      ? sourceResults
      : renderedResults;

  const candidates: unknown[] = [
    primaryContainer?.headings,
    compatibilityContainer?.headings,
    primaryContainer?.heading,
    compatibilityContainer?.heading,
  ];

  // Some stored profile versions may expose the complete
  // heading page-data object at the top level.
  candidates.push(
    extractionResults?.headings,
  );

  for (const candidate of candidates) {
    const record = getRecord(candidate);

    if (!record) {
      continue;
    }

    // A complete HeadingPageData wrapper contains source
    // and rendered. Select the correct representation.
    const wrappedResult =
      source === 'source'
        ? getRecord(record.source)
        : getRecord(record.rendered);

    if (
      wrappedResult &&
      Array.isArray(wrappedResult.headings)
    ) {
      return wrappedResult as unknown as HeadingHTMLResult;
    }

    // A source-specific HeadingHTMLResult contains
    // html_available and headings.
    if (
      Array.isArray(record.headings) &&
      (
        typeof record.html_available === 'boolean' ||
        typeof record.source === 'string'
      )
    ) {
      return record as unknown as HeadingHTMLResult;
    }
  }

  return null;
}

function getHeadingSummary(
  profile: PageRecord,
): HeadingSummary | null {
  const extractionSummary =
    getRecord(profile.extraction_summary);

  const extractionResults =
    getRecord(profile.extraction_results);

  const candidates = [
    extractionSummary?.headings,
    extractionSummary,
    extractionResults?.heading_summary,
  ];

  for (const candidate of candidates) {
    const record = getRecord(candidate);

    if (
      record &&
      (
        typeof record.h1_count === 'number' ||
        typeof record.total_headings === 'number'
      )
    ) {
      return record as unknown as HeadingSummary;
    }
  }

  return null;
}

function getHeadingPageData(
  profile: PageRecord,
): HeadingPageData | null {
  const extractionResults =
    getRecord(profile.extraction_results);

  const candidates = [
    extractionResults?.heading_page_data,
    extractionResults?.headings,
    getRecord(profile.extraction_summary)?.heading_page_data,
  ];

  for (const candidate of candidates) {
    const record = getRecord(candidate);

    if (
      record &&
      isRecord(record.source) &&
      (
        Array.isArray(
          getRecord(record.source)?.headings,
        ) ||
        typeof record.extraction_status === 'string'
      )
    ) {
      return record as unknown as HeadingPageData;
    }
  }

  return null;
}

function getSourceRenderedDifferences(
  profile: PageRecord,
): UnknownRecord | null {
  const pageData =
    getHeadingPageData(profile);

  if (pageData) {
    return getRecord(
      pageData.source_rendered_differences,
    );
  }

  const extractionSummary =
    getRecord(profile.extraction_summary);

  return getRecord(
    extractionSummary?.source_rendered_differences,
  );
}

function getCombinedHeadingDiagnostics(
  profile: PageRecord,
  sourceResult: HeadingHTMLResult | null,
  renderedResult: HeadingHTMLResult | null,
): HeadingDiagnostic[] {
  const pageData =
    getHeadingPageData(profile);

  const pageDiagnostics =
    getArray<HeadingDiagnostic>(
      pageData?.diagnostics,
    );

  const sourceDiagnostics =
    getArray<HeadingDiagnostic>(
      sourceResult?.diagnostics,
    );

  const renderedDiagnostics =
    getArray<HeadingDiagnostic>(
      renderedResult?.diagnostics,
    );

  return [
    ...sourceDiagnostics,
    ...renderedDiagnostics,
    ...pageDiagnostics,
  ];
}

// ============================================================
// BADGES
// ============================================================

function LevelBadge({
  level,
}: {
  level: number;
}) {
  return (
    <span
      className={[
        'inline-flex rounded-md px-2 py-1',
        'text-[10px] font-bold ring-1 ring-inset',
        getHeadingLevelClasses(level),
      ].join(' ')}
    >
      {getHeadingLevel(level) ?? 'Unknown'}
    </span>
  );
}

function SeverityBadge({
  severity,
}: {
  severity: string;
}) {
  return (
    <span
      className={[
        'inline-flex rounded-full px-2 py-1',
        'text-[10px] font-semibold ring-1 ring-inset',
        getSeverityClasses(severity),
      ].join(' ')}
    >
      {formatLabel(severity)}
    </span>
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
  variant?: 'blue' | 'green' | 'amber' | 'red';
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
// ERROR COMPONENT
// ============================================================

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

      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 xl:grid-cols-3">
        <div className="sm:col-span-2">
          <label
            htmlFor="headings-search"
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
              id="headings-search"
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
            htmlFor="headings-page-type"
            className="mb-1.5 block text-[10px] font-semibold text-slate-500"
          >
            Page type
          </label>

          <input
            id="headings-page-type"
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
            htmlFor="headings-http-status"
            className="mb-1.5 block text-[10px] font-semibold text-slate-500"
          >
            HTTP status
          </label>

          <select
            id="headings-http-status"
            value={filters.httpStatus}
            onChange={(event) =>
              update('httpStatus', event.target.value)
            }
            className="h-10 w-full rounded-lg border border-slate-200 bg-white px-3 text-xs text-slate-700 outline-none focus:border-blue-400 focus:ring-2 focus:ring-blue-100"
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
      </div>
    </section>
  );
}

// ============================================================
// SORTABLE TABLE HEADER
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
// PAGE INVENTORY TABLE
// ============================================================

interface HeadingPageRowProps {
  page: PageRecord;
  selected: boolean;
  onSelect: (page: PageRecord) => void;
}

function HeadingPageRow({
  page,
  selected,
  onSelect,
}: HeadingPageRowProps) {
  const h1 = page.h1?.trim() ?? '';

  return (
    <tr
      className={[
        'transition-colors hover:bg-slate-50',
        selected ? 'bg-blue-50/60' : '',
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

      <td className="max-w-[220px] px-4 py-3">
        <p
          className="truncate text-xs text-slate-700"
          title={page.title ?? ''}
        >
          {getPageTitle(page)}
        </p>
      </td>

      <td className="max-w-[280px] px-4 py-3">
        {h1 ? (
          <p
            className="truncate text-xs text-slate-700"
            title={h1}
          >
            {h1}
          </p>
        ) : (
          <span className="text-xs text-slate-400">
            Not available in page summary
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
        <span className="rounded-md bg-slate-100 px-2 py-1 text-[10px] font-medium text-slate-600">
          {page.page_type
            ? formatLabel(page.page_type)
            : 'Unknown'}
        </span>
      </td>

      <td className="px-4 py-3">
        <button
          type="button"
          onClick={() => onSelect(page)}
          aria-label={`Inspect headings for ${getPageUrl(page)}`}
          className="inline-flex h-8 w-8 items-center justify-center rounded-lg text-slate-500 hover:bg-blue-50 hover:text-blue-700"
        >
          <ExternalLink size={15} />
        </button>
      </td>
    </tr>
  );
}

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
        description="No page records match the current filters. Try changing the search or selecting another audit."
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
              H1 preview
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
                label="Page type"
                column="page_type"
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
          {pages.map((page) => (
            <HeadingPageRow
              key={page.page_id}
              page={page}
              selected={
                selectedPageId === page.page_id
              }
              onSelect={onSelect}
            />
          ))}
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
            htmlFor="headings-page-size"
            className="text-[10px] text-slate-500"
          >
            Per page
          </label>

          <select
            id="headings-page-size"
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
// HEADING LEVEL SUMMARY
// ============================================================

function HeadingLevelSummary({
  result,
}: {
  result: HeadingHTMLResult;
}) {
  return (
    <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 xl:grid-cols-6">
      {HEADING_LEVELS.map((level) => {
        const count = getNumber(
          result.heading_counts[level],
        ) ?? 0;

        const numericLevel = Number(
          level.substring(1),
        );

        return (
          <div
            key={level}
            className="rounded-lg border border-slate-200 bg-white p-3"
          >
            <div className="flex items-center justify-between gap-2">
              <LevelBadge
                level={numericLevel}
              />

              <Hash
                size={13}
                className="text-slate-300"
              />
            </div>

            <p className="mt-3 text-xl font-semibold tabular-nums text-slate-900">
              {formatNumber(count)}
            </p>

            <p className="mt-1 text-[10px] text-slate-400">
              Heading occurrences
            </p>
          </div>
        );
      })}
    </div>
  );
}

// ============================================================
// HEADING OCCURRENCE TABLE
// ============================================================

function HeadingOccurrenceTable({
  headings,
}: {
  headings: HeadingOccurrence[];
}) {
  const [levelFilter, setLevelFilter] =
    useState<string>('');

  const [stateFilter, setStateFilter] =
    useState<string>('');

  const [search, setSearch] =
    useState('');

  const filteredHeadings = useMemo(() => {
    return headings.filter((heading) => {
      const levelMatches =
        !levelFilter ||
        String(heading.level) === levelFilter;

      const state = getOccurrenceState(heading);

      const stateMatches =
        !stateFilter ||
        state === stateFilter;

      const searchValue = search.trim().toLowerCase();

      const searchMatches =
        !searchValue ||
        heading.raw_text.toLowerCase().includes(searchValue) ||
        heading.normalized_text.toLowerCase().includes(searchValue) ||
        heading.dom_path.toLowerCase().includes(searchValue);

      return (
        levelMatches &&
        stateMatches &&
        searchMatches
      );
    });
  }, [
    headings,
    levelFilter,
    stateFilter,
    search,
  ]);

  return (
    <section className="mt-6">
      <SectionHeader
        title="Heading occurrences"
        description="Every extracted H1–H6 occurrence in document order. Duplicate and empty occurrences are preserved."
      />

      <div className="mb-3 grid grid-cols-1 gap-2 sm:grid-cols-3">
        <input
          type="search"
          value={search}
          onChange={(event) =>
            setSearch(event.target.value)
          }
          placeholder="Search heading text or DOM path..."
          aria-label="Search heading occurrences"
          className="h-9 rounded-lg border border-slate-200 px-3 text-xs outline-none focus:border-blue-400 focus:ring-2 focus:ring-blue-100"
        />

        <select
          value={levelFilter}
          onChange={(event) =>
            setLevelFilter(event.target.value)
          }
          aria-label="Filter heading level"
          className="h-9 rounded-lg border border-slate-200 bg-white px-3 text-xs outline-none focus:border-blue-400"
        >
          <option value="">All heading levels</option>

          {HEADING_LEVELS.map((level) => (
            <option
              key={level}
              value={String(
                Number(level.substring(1)),
              )}
            >
              {level}
            </option>
          ))}
        </select>

        <select
          value={stateFilter}
          onChange={(event) =>
            setStateFilter(event.target.value)
          }
          aria-label="Filter heading state"
          className="h-9 rounded-lg border border-slate-200 bg-white px-3 text-xs outline-none focus:border-blue-400"
        >
          <option value="">All heading states</option>
          <option value="present">Present</option>
          <option value="empty">Empty</option>
          <option value="whitespace">Whitespace only</option>
        </select>
      </div>

      {filteredHeadings.length === 0 ? (
        <EmptyState
          title="No matching heading occurrences"
          description="No extracted heading matches the selected level, state and search filters."
        />
      ) : (
        <div className="overflow-x-auto rounded-lg border border-slate-200">
          <table className="w-full min-w-[950px] text-left">
            <thead>
              <tr className="border-b border-slate-200 bg-slate-50">
                <th className="px-3 py-3 text-[10px] font-semibold uppercase tracking-wide text-slate-500">
                  #
                </th>

                <th className="px-3 py-3 text-[10px] font-semibold uppercase tracking-wide text-slate-500">
                  Level
                </th>

                <th className="px-3 py-3 text-[10px] font-semibold uppercase tracking-wide text-slate-500">
                  Raw heading text
                </th>

                <th className="px-3 py-3 text-[10px] font-semibold uppercase tracking-wide text-slate-500">
                  Normalized text
                </th>

                <th className="px-3 py-3 text-[10px] font-semibold uppercase tracking-wide text-slate-500">
                  Length
                </th>

                <th className="px-3 py-3 text-[10px] font-semibold uppercase tracking-wide text-slate-500">
                  State
                </th>

                <th className="px-3 py-3 text-[10px] font-semibold uppercase tracking-wide text-slate-500">
                  Duplicate
                </th>

                <th className="px-3 py-3 text-[10px] font-semibold uppercase tracking-wide text-slate-500">
                  DOM path
                </th>
              </tr>
            </thead>

            <tbody className="divide-y divide-slate-100">
              {filteredHeadings.map(
                (heading, index) => {
                  const state =
                    getOccurrenceState(heading);

                  return (
                    <tr
                      key={`${heading.source}-${heading.occurrence}-${index}`}
                      className="align-top hover:bg-slate-50"
                    >
                      <td className="px-3 py-3 text-xs tabular-nums text-slate-500">
                        {heading.occurrence}
                      </td>

                      <td className="px-3 py-3">
                        <LevelBadge
                          level={heading.level}
                        />
                      </td>

                      <td className="max-w-64 px-3 py-3">
                        <p className="break-words whitespace-pre-wrap text-xs text-slate-700">
                          {heading.raw_text ||
                            (heading.whitespace_only
                              ? '(whitespace only)'
                              : '(empty heading)')}
                        </p>
                      </td>

                      <td className="max-w-64 px-3 py-3">
                        <p className="break-words text-xs text-slate-600">
                          {heading.normalized_text ||
                            '—'}
                        </p>
                      </td>

                      <td className="px-3 py-3 text-xs tabular-nums text-slate-600">
                        {formatNumber(
                          heading.text_length,
                        )}
                      </td>

                      <td className="px-3 py-3">
                        {state === 'present' ? (
                          <span className="rounded-full bg-green-50 px-2 py-1 text-[10px] font-semibold text-green-700">
                            Present
                          </span>
                        ) : state === 'whitespace' ? (
                          <span className="rounded-full bg-amber-50 px-2 py-1 text-[10px] font-semibold text-amber-700">
                            Whitespace
                          </span>
                        ) : (
                          <span className="rounded-full bg-red-50 px-2 py-1 text-[10px] font-semibold text-red-700">
                            Empty
                          </span>
                        )}
                      </td>

                      <td className="px-3 py-3">
                        {heading.duplicate ? (
                          <div>
                            <span className="rounded-full bg-amber-50 px-2 py-1 text-[10px] font-semibold text-amber-700">
                              Duplicate
                            </span>

                            {heading.duplicate_of_occurrences.length > 0 && (
                              <p className="mt-1 text-[10px] text-slate-400">
                                Matches: {heading.duplicate_of_occurrences.join(', ')}
                              </p>
                            )}
                          </div>
                        ) : (
                          <span className="text-[10px] text-slate-400">
                            —
                          </span>
                        )}
                      </td>

                      <td className="max-w-56 px-3 py-3">
                        <p
                          className="break-all text-[10px] text-slate-500"
                          title={heading.dom_path}
                        >
                          {heading.dom_path || '—'}
                        </p>
                      </td>
                    </tr>
                  );
                },
              )}
            </tbody>
          </table>
        </div>
      )}

      <p className="mt-2 text-[10px] text-slate-400">
        Showing {formatNumber(filteredHeadings.length)}
        {' '}of {formatNumber(headings.length)}
        {' '}heading occurrences.
      </p>
    </section>
  );
}

// ============================================================
// DUPLICATE HEADING GROUPS
// ============================================================

function DuplicateHeadingGroups({
  groups,
}: {
  groups: HeadingDuplicateGroup[];
}) {
  return (
    <section className="mt-6">
      <SectionHeader
        title="Duplicate heading groups"
        description="Groups reported by the existing Python heading extractor. Original occurrences remain intact."
      />

      {groups.length === 0 ? (
        <div className="rounded-lg border border-dashed border-slate-200 bg-slate-50 p-4">
          <p className="text-xs text-slate-500">
            No duplicate heading groups were reported.
          </p>
        </div>
      ) : (
        <div className="space-y-3">
          {groups.map((group) => (
            <div
              key={group.group_id}
              className="rounded-lg border border-slate-200 p-4"
            >
              <div className="flex flex-wrap items-start justify-between gap-3">
                <div className="min-w-0">
                  <p className="break-words text-xs font-semibold text-slate-800">
                    {group.original_values[0] ||
                      group.normalized_text}
                  </p>

                  <p className="mt-1 break-words text-[10px] text-slate-400">
                    Normalized key: {group.normalized_text}
                  </p>
                </div>

                <span className="rounded-full bg-amber-50 px-2.5 py-1 text-[10px] font-semibold text-amber-700">
                  {formatNumber(group.count)} occurrences
                </span>
              </div>

              <div className="mt-3 flex flex-wrap gap-2">
                {group.levels.map((level) => (
                  <LevelBadge
                    key={level}
                    level={level}
                  />
                ))}

                {group.cross_level && (
                  <span className="rounded-full bg-indigo-50 px-2 py-1 text-[10px] font-semibold text-indigo-700">
                    Cross-level duplicate
                  </span>
                )}
              </div>

              <div className="mt-3 flex flex-wrap gap-2">
                {group.occurrences.map(
                  (occurrence) => (
                    <span
                      key={occurrence}
                      className="rounded-md bg-slate-100 px-2 py-1 text-[10px] text-slate-600"
                    >
                      Occurrence #{occurrence}
                    </span>
                  ),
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
// HEADING HIERARCHY EVENTS
// ============================================================

function HeadingHierarchyEvents({
  events,
}: {
  events: HeadingHierarchyEvent[];
}) {
  return (
    <section className="mt-6">
      <SectionHeader
        title="Heading hierarchy"
        description="Structural observations generated by the existing heading hierarchy analyzer."
      />

      {events.length === 0 ? (
        <div className="rounded-lg border border-dashed border-slate-200 bg-slate-50 p-4">
          <p className="text-xs text-slate-500">
            No heading hierarchy events were reported.
          </p>
        </div>
      ) : (
        <div className="space-y-2">
          {events.map((event, index) => (
            <div
              key={`${event.event_type}-${event.occurrence ?? 'none'}-${index}`}
              className="flex items-start gap-3 rounded-lg border border-slate-200 p-3"
            >
              <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-amber-50 text-amber-600">
                <GitBranch size={15} />
              </div>

              <div className="min-w-0 flex-1">
                <div className="flex flex-wrap items-center gap-2">
                  <p className="text-xs font-semibold text-slate-800">
                    {formatLabel(event.event_type)}
                  </p>

                  <SeverityBadge
                    severity={event.severity}
                  />
                </div>

                <p className="mt-1 text-xs leading-5 text-slate-600">
                  {event.message}
                </p>

                <div className="mt-2 flex flex-wrap gap-3 text-[10px] text-slate-400">
                  {event.previous_level !== null && (
                    <span>
                      Previous: H{event.previous_level}
                    </span>
                  )}

                  {event.current_level !== null && (
                    <span>
                      Current: H{event.current_level}
                    </span>
                  )}

                  {event.occurrence !== null && (
                    <span>
                      Occurrence: #{event.occurrence}
                    </span>
                  )}

                  {event.skipped_levels.length > 0 && (
                    <span>
                      Skipped: {event.skipped_levels
                        .map((level) => `H${level}`)
                        .join(', ')}
                    </span>
                  )}
                </div>
              </div>
            </div>
          ))}
        </div>
      )}
    </section>
  );
}

// ============================================================
// EXTRACTION DIAGNOSTICS
// ============================================================

function HeadingDiagnostics({
  diagnostics,
}: {
  diagnostics: HeadingDiagnostic[];
}) {
  return (
    <section className="mt-6">
      <SectionHeader
        title="Extraction diagnostics"
        description="Messages reported by the heading extraction process, separate from confirmed SEO findings."
      />

      {diagnostics.length === 0 ? (
        <div className="rounded-lg border border-dashed border-slate-200 bg-slate-50 p-4">
          <p className="text-xs text-slate-500">
            No heading extraction diagnostics were supplied.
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
                {diagnostic.severity === 'error' ? (
                  <XCircle
                    size={15}
                    className="text-red-600"
                  />
                ) : diagnostic.severity === 'warning' ? (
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
                <div className="flex flex-wrap items-center gap-2">
                  <p className="text-xs font-semibold text-slate-800">
                    {formatLabel(
                      diagnostic.category,
                    )}
                  </p>

                  <SeverityBadge
                    severity={diagnostic.severity}
                  />
                </div>

                <p className="mt-1 break-words text-xs leading-5 text-slate-600">
                  {diagnostic.message}
                </p>

                <p className="mt-2 text-[10px] text-slate-400">
                  Source: {diagnostic.source}
                  {diagnostic.occurrence !== null &&
                    diagnostic.occurrence !== undefined
                    ? ` · Occurrence: #${diagnostic.occurrence}`
                    : ''}
                  {diagnostic.timestamp
                    ? ` · ${formatDate(diagnostic.timestamp)}`
                    : ''}
                </p>
              </div>
            </div>
          ))}
        </div>
      )}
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
  source: HeadingHTMLResult | null;
  rendered: HeadingHTMLResult | null;
  differences: UnknownRecord | null;
}) {
  return (
    <section className="mt-6">
      <SectionHeader
        title="Source versus rendered headings"
        description="Original HTML and rendered DOM observations are shown independently."
      />

      {!rendered ? (
        <div className="rounded-lg border border-dashed border-slate-200 bg-slate-50 p-4">
          <p className="text-xs text-slate-500">
            Rendered heading evidence is unavailable for
            this page. This does not establish that source
            and rendered headings are identical.
          </p>
        </div>
      ) : (
        <div className="space-y-3">
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            <div className="rounded-lg border border-slate-200 p-4">
              <p className="text-xs font-semibold text-slate-700">
                Source HTML
              </p>

              <p className="mt-2 text-xl font-semibold tabular-nums text-slate-900">
                {formatNumber(
                  source?.total_headings,
                )}
              </p>

              <p className="mt-1 text-[10px] text-slate-400">
                Extracted heading occurrences
              </p>
            </div>

            <div className="rounded-lg border border-slate-200 p-4">
              <p className="text-xs font-semibold text-slate-700">
                Rendered HTML
              </p>

              <p className="mt-2 text-xl font-semibold tabular-nums text-slate-900">
                {formatNumber(
                  rendered.total_headings,
                )}
              </p>

              <p className="mt-1 text-[10px] text-slate-400">
                Extracted heading occurrences
              </p>
            </div>
          </div>

          <div className="overflow-x-auto rounded-lg border border-slate-200">
            <table className="w-full min-w-[420px] text-left">
              <thead>
                <tr className="border-b border-slate-200 bg-slate-50">
                  <th className="px-3 py-2.5 text-[10px] font-semibold uppercase text-slate-500">
                    Level
                  </th>

                  <th className="px-3 py-2.5 text-[10px] font-semibold uppercase text-slate-500">
                    Source
                  </th>

                  <th className="px-3 py-2.5 text-[10px] font-semibold uppercase text-slate-500">
                    Rendered
                  </th>

                  <th className="px-3 py-2.5 text-[10px] font-semibold uppercase text-slate-500">
                    Difference
                  </th>
                </tr>
              </thead>

              <tbody className="divide-y divide-slate-100">
                {HEADING_LEVELS.map((level) => {
                  const sourceCount =
                    getNumber(
                      source?.heading_counts[level],
                    ) ?? 0;

                  const renderedCount =
                    getNumber(
                      rendered.heading_counts[level],
                    ) ?? 0;

                  const difference =
                    renderedCount - sourceCount;

                  return (
                    <tr key={level}>
                      <td className="px-3 py-2.5">
                        <LevelBadge
                          level={Number(
                            level.substring(1),
                          )}
                        />
                      </td>

                      <td className="px-3 py-2.5 text-xs tabular-nums text-slate-600">
                        {sourceCount}
                      </td>

                      <td className="px-3 py-2.5 text-xs tabular-nums text-slate-600">
                        {renderedCount}
                      </td>

                      <td className="px-3 py-2.5 text-xs tabular-nums text-slate-600">
                        {difference > 0
                          ? `+${difference}`
                          : difference}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>

          {differences && (
            <div className="rounded-lg border border-slate-200 p-4">
              <p className="text-xs font-semibold text-slate-700">
                Extractor comparison details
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
        </div>
      )}
    </section>
  );
}

// ============================================================
// HEADING ATTRIBUTES
// ============================================================

function HeadingAttributes({
  headings,
}: {
  headings: HeadingOccurrence[];
}) {
  const [selectedOccurrence, setSelectedOccurrence] =
    useState<number | null>(null);

  const selectedHeading = headings.find(
    (heading) =>
      heading.occurrence === selectedOccurrence,
  );

  return (
    <section className="mt-6">
      <SectionHeader
        title="Heading HTML attributes"
        description="Inspect the original attributes preserved for individual heading elements."
      />

      {headings.length === 0 ? (
        <div className="rounded-lg border border-dashed border-slate-200 bg-slate-50 p-4">
          <p className="text-xs text-slate-500">
            No heading occurrences are available.
          </p>
        </div>
      ) : (
        <div className="space-y-3">
          <select
            aria-label="Select heading occurrence"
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
              Select a heading occurrence
            </option>

            {headings.map((heading) => (
              <option
                key={heading.occurrence}
                value={heading.occurrence}
              >
                #{heading.occurrence} — H{heading.level} — {heading.normalized_text || '(empty)'}
              </option>
            ))}
          </select>

          {selectedHeading && (
            <div className="rounded-lg border border-slate-200 p-4">
              <div className="flex items-center gap-2">
                <LevelBadge
                  level={selectedHeading.level}
                />

                <p className="text-xs font-semibold text-slate-700">
                  Occurrence #{selectedHeading.occurrence}
                </p>
              </div>

              <pre className="mt-3 max-h-72 overflow-auto whitespace-pre-wrap break-words rounded-lg bg-slate-50 p-3 text-[10px] leading-5 text-slate-600">
                {JSON.stringify(
                  selectedHeading.attributes,
                  null,
                  2,
                )}
              </pre>
            </div>
          )}
        </div>
      )}
    </section>
  );
}

// ============================================================
// DETAIL PANEL
// ============================================================

function DetailRow({
  label,
  value,
}: {
  label: string;
  value: ReactNode;
}) {
  return (
    <div className="grid grid-cols-1 gap-1 border-b border-slate-100 py-3 sm:grid-cols-[145px_1fr] sm:gap-3">
      <dt className="text-[10px] font-medium uppercase tracking-wide text-slate-400">
        {label}
      </dt>

      <dd className="min-w-0 break-words text-xs text-slate-700">
        {value}
      </dd>
    </div>
  );
}

function HeadingDetailPanel({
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

  const sourceResult =
    getHeadingResult(profile, 'source');

  const renderedResult =
    getHeadingResult(profile, 'rendered');

  const summary =
    getHeadingSummary(profile);

  const sourceHeadings =
    getArray<HeadingOccurrence>(
      sourceResult?.headings,
    );

  const renderedHeadings =
    getArray<HeadingOccurrence>(
      renderedResult?.headings,
    );

  const duplicateGroups =
    getArray<HeadingDuplicateGroup>(
      sourceResult?.duplicate_groups,
    );

  const hierarchyEvents =
    getArray<HeadingHierarchyEvent>(
      sourceResult?.hierarchy_events,
    );

  const diagnostics =
    getCombinedHeadingDiagnostics(
      profile,
      sourceResult,
      renderedResult,
    );

  const differences =
    getSourceRenderedDifferences(profile);

  const sourceAvailable =
    sourceResult?.html_available === true;

  const details = [
    {
      label: 'Page URL',
      value: getPageUrl(profile),
    },
    {
      label: 'HTTP status',
      value: profile.http_status ?? 'Not available',
    },
    {
      label: 'Extraction state',
      value: getString(
        profile.extraction_state,
      ) ?? 'Not available',
    },
    {
      label: 'Source HTML available',
      value: sourceResult
        ? sourceAvailable
          ? 'Yes'
          : 'No'
        : 'Not available',
    },
    {
      label: 'Source HTML bytes',
      value: formatNumber(
        sourceResult?.html_bytes,
      ),
    },
    {
      label: 'Total headings',
      value: formatNumber(
        summary?.total_headings ??
        sourceResult?.total_headings,
      ),
    },
    {
      label: 'Empty headings',
      value: formatNumber(
        summary?.empty_headings ??
        sourceResult?.total_empty_headings,
      ),
    },
    {
      label: 'Duplicate headings',
      value: formatNumber(
        summary?.duplicate_headings ??
        sourceResult?.total_duplicate_headings,
      ),
    },
    {
      label: 'Unique heading texts',
      value: formatNumber(
        summary?.unique_heading_texts ??
        sourceResult?.total_unique_heading_texts,
      ),
    },
    {
      label: 'Extraction timestamp',
      value: formatDate(
        getString(
          getRecord(
            profile.extraction_results,
          )?.headings,
        ) ?? undefined,
      ),
    },
  ];

  const h1Count =
    summary?.h1_count ??
    getNumber(sourceResult?.heading_counts.H1) ??
    0;

  const multipleH1 =
    summary?.multiple_h1 ??
    hierarchyEvents.some(
      (event) =>
        event.event_type === 'multiple_h1',
    );

  const hasH1 =
    summary?.has_h1 ??
    h1Count > 0;

  const emptyCount =
    sourceResult?.total_empty_headings ?? 0;

  const duplicateCount =
    sourceResult?.total_duplicate_headings ?? 0;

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
        aria-labelledby="heading-detail-title"
        className="flex h-full w-full max-w-4xl flex-col overflow-hidden bg-white shadow-2xl"
      >
        {/* Header */}

        <header className="flex items-start justify-between gap-3 border-b border-slate-200 p-5">
          <div className="min-w-0">
            <div className="flex items-center gap-2">
              <Hash
                size={16}
                className="text-blue-600"
              />

              <span className="text-[10px] font-semibold uppercase tracking-wide text-slate-400">
                Heading inspection
              </span>
            </div>

            <h2
              id="heading-detail-title"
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
            aria-label="Close heading inspection"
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

              Retrieving complete heading extraction...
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

          {/* Source evidence availability */}

          {!sourceResult && !profileQuery.isLoading && (
            <div className="mb-5">
              <InlineError
                title="Heading extraction evidence unavailable"
                message="The page profile did not contain the expected source heading extraction result. This is not classified as a page with zero headings."
              />
            </div>
          )}

          {/* Summary metrics */}

          {sourceResult && (
            <>
              <section>
                <SectionHeader
                  title="Heading summary"
                  description="Summary values are supplied by the Python heading extractor."
                />

                <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
                  <MetricCard
                    label="Total headings"
                    value={formatNumber(
                      sourceResult.total_headings,
                    )}
                    description="All H1–H6 occurrences."
                    icon={<Hash size={19} />}
                  />

                  <MetricCard
                    label="Empty headings"
                    value={formatNumber(
                      sourceResult.total_empty_headings,
                    )}
                    description="Empty and whitespace-only occurrences."
                    icon={<AlertCircle size={19} />}
                    variant="amber"
                  />

                  <MetricCard
                    label="Duplicate headings"
                    value={formatNumber(
                      sourceResult.total_duplicate_headings,
                    )}
                    description="Occurrences marked as duplicate."
                    icon={<GitBranch size={19} />}
                    variant="amber"
                  />

                  <MetricCard
                    label="Unique heading texts"
                    value={formatNumber(
                      sourceResult.total_unique_heading_texts,
                    )}
                    description="Distinct normalized heading texts."
                    icon={<CheckCircle2 size={19} />}
                    variant="green"
                  />
                </div>
              </section>

              {/* H1 observations */}

              <section className="mt-6">
                <SectionHeader
                  title="H1 assessment"
                  description="Structural observations from the source heading summary."
                />

                <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
                  <div className="rounded-lg border border-slate-200 p-4">
                    <p className="text-[10px] font-semibold uppercase tracking-wide text-slate-400">
                      H1 count
                    </p>

                    <p className="mt-2 text-2xl font-semibold tabular-nums text-slate-900">
                      {formatNumber(h1Count)}
                    </p>
                  </div>

                  <div className="rounded-lg border border-slate-200 p-4">
                    <p className="text-[10px] font-semibold uppercase tracking-wide text-slate-400">
                      H1 availability
                    </p>

                    <p
                      className={[
                        'mt-2 text-sm font-semibold',
                        hasH1
                          ? 'text-green-700'
                          : 'text-amber-700',
                      ].join(' ')}
                    >
                      {hasH1
                        ? 'H1 found'
                        : 'No H1 reported'}
                    </p>
                  </div>

                  <div className="rounded-lg border border-slate-200 p-4">
                    <p className="text-[10px] font-semibold uppercase tracking-wide text-slate-400">
                      Multiple H1
                    </p>

                    <p
                      className={[
                        'mt-2 text-sm font-semibold',
                        multipleH1
                          ? 'text-amber-700'
                          : 'text-green-700',
                      ].join(' ')}
                    >
                      {multipleH1
                        ? 'Multiple H1 detected'
                        : 'Not reported'}
                    </p>
                  </div>
                </div>

                {summary?.all_h1_texts &&
                  summary.all_h1_texts.length > 0 && (
                    <div className="mt-3 rounded-lg border border-slate-200 p-4">
                      <p className="text-xs font-semibold text-slate-700">
                        Extracted H1 text values
                      </p>

                      <div className="mt-3 space-y-2">
                        {summary.all_h1_texts.map(
                          (text, index) => (
                            <p
                              key={index}
                              className="break-words rounded-md bg-slate-50 p-2 text-xs text-slate-600"
                            >
                              {text || '(empty H1)'}
                            </p>
                          ),
                        )}
                      </div>
                    </div>
                  )}
              </section>

              {/* Heading level counts */}

              <section className="mt-6">
                <SectionHeader
                  title="Heading level distribution"
                  description="Actual occurrence counts for each heading level."
                />

                <HeadingLevelSummary
                  result={sourceResult}
                />
              </section>

              {/* All heading occurrences */}

              <HeadingOccurrenceTable
                headings={sourceHeadings}
              />

              {/* Duplicate groups */}

              <DuplicateHeadingGroups
                groups={duplicateGroups}
              />

              {/* Hierarchy events */}

              <HeadingHierarchyEvents
                events={hierarchyEvents}
              />

              {/* HTML attributes */}

              <HeadingAttributes
                headings={sourceHeadings}
              />

              {/* Source/rendered comparison */}

              <SourceRenderedComparison
                source={sourceResult}
                rendered={renderedResult}
                differences={differences}
              />

              {/* Rendered heading inventory */}

              {renderedResult && (
                <section className="mt-6">
                  <SectionHeader
                    title="Rendered heading occurrences"
                    description="The rendered DOM has its own heading inventory and occurrence order."
                  />

                  <div className="mb-3 grid grid-cols-2 gap-3 sm:grid-cols-3">
                    <div className="rounded-lg border border-slate-200 p-3">
                      <p className="text-[10px] text-slate-400">
                        Rendered total
                      </p>

                      <p className="mt-1 text-lg font-semibold text-slate-900">
                        {formatNumber(
                          renderedResult.total_headings,
                        )}
                      </p>
                    </div>

                    <div className="rounded-lg border border-slate-200 p-3">
                      <p className="text-[10px] text-slate-400">
                        Rendered empty
                      </p>

                      <p className="mt-1 text-lg font-semibold text-slate-900">
                        {formatNumber(
                          renderedResult.total_empty_headings,
                        )}
                      </p>
                    </div>

                    <div className="rounded-lg border border-slate-200 p-3">
                      <p className="text-[10px] text-slate-400">
                        Rendered duplicates
                      </p>

                      <p className="mt-1 text-lg font-semibold text-slate-900">
                        {formatNumber(
                          renderedResult.total_duplicate_headings,
                        )}
                      </p>
                    </div>
                  </div>

                  <HeadingOccurrenceTable
                    headings={renderedHeadings}
                  />
                </section>
              )}

              {/* Diagnostics */}

              <HeadingDiagnostics
                diagnostics={diagnostics}
              />

              {/* Technical extraction details */}

              <section className="mt-6">
                <SectionHeader
                  title="Extraction details"
                  description="Underlying heading extraction information."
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
                    label="Source heading records"
                    value={formatNumber(
                      sourceHeadings.length,
                    )}
                  />

                  <DetailRow
                    label="Rendered HTML available"
                    value={renderedResult
                      ? renderedResult.html_available
                        ? 'Yes'
                        : 'No'
                      : 'Not available'}
                  />

                  <DetailRow
                    label="Hierarchy events"
                    value={formatNumber(
                      hierarchyEvents.length,
                    )}
                  />

                  <DetailRow
                    label="Duplicate groups"
                    value={formatNumber(
                      duplicateGroups.length,
                    )}
                  />

                  <DetailRow
                    label="Diagnostics"
                    value={formatNumber(
                      diagnostics.length,
                    )}
                  />

                  <DetailRow
                    label="Empty heading count"
                    value={formatNumber(emptyCount)}
                  />

                  <DetailRow
                    label="Duplicate heading count"
                    value={formatNumber(duplicateCount)}
                  />
                </dl>
              </section>
            </>
          )}

          {/* No fabricated heading evidence */}

          {!sourceResult &&
            !profileQuery.isLoading &&
            !profileQuery.isError && (
              <EmptyState
                title="No heading extraction result"
                description="The complete page profile did not expose the expected source heading result. The dashboard cannot determine the H1–H6 counts from the compact page record alone."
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
            Close heading inspection
          </button>
        </footer>
      </aside>
    </div>
  );
}

// ============================================================
// MAIN HEADINGS PAGE
// ============================================================

export function HeadingsPage() {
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
  // FILTER NORMALIZATION
  // ----------------------------------------------------------

  const normalizedFilters = useMemo(
    () => ({
      search: filters.search.trim(),
      page_type:
        filters.pageType.trim() || undefined,
      http_status:
        filters.httpStatus.trim() === ''
          ? undefined
          : Number(filters.httpStatus),
    }),
    [filters],
  );

  const invalidHttpStatus =
    normalizedFilters.http_status !== undefined &&
    (
      !Number.isInteger(
        normalizedFilters.http_status,
      ) ||
      normalizedFilters.http_status < 100 ||
      normalizedFilters.http_status > 599
    );

  // ----------------------------------------------------------
  // PAGE LIST QUERY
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
            normalizedFilters.page_type,
          http_status:
            normalizedFilters.http_status,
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
  // CURRENT PAGE INVENTORY METRICS
  // ----------------------------------------------------------

  const pageMetrics = useMemo(() => {
    const h1Available = pages.filter(
      (page) =>
        Boolean(page.h1?.trim()),
    ).length;

    const titleAvailable = pages.filter(
      (page) =>
        Boolean(page.title?.trim()),
    ).length;

    return {
      h1Available,
      titleAvailable,
      h1Unavailable:
        pages.length - h1Available,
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
  // ACTIVE FILTER COUNT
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
            Headings
          </h1>

          <p className="mt-1 text-xs text-slate-500">
            Inspect H1–H6 structure, duplicates and heading hierarchy.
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

      {/* ====================================================
          HEADER
          ==================================================== */}

      <header className="flex flex-col justify-between gap-4 sm:flex-row sm:items-start">
        <div className="flex items-center gap-3">
          <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-blue-50 text-blue-600">
            <Hash size={20} />
          </div>

          <div>
            <h1 className="text-2xl font-semibold tracking-tight text-slate-900">
              Headings
            </h1>

            <p className="mt-1 text-xs text-slate-500">
              Inspect heading structure, H1–H6 hierarchy and extraction evidence.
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

          Refresh headings
        </button>
      </header>

      {/* ====================================================
          AUDIT SELECTOR
          ==================================================== */}

      <section className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
        <SectionHeader
          title="Selected audit"
          description="Heading records are retrieved from the selected audit's canonical page records."
        />

        {audits.length === 0 ? (
          <EmptyState
            title="No saved audits available"
            description="Create or run a website audit before inspecting extracted heading structures."
          />
        ) : (
          <div className="grid grid-cols-1 gap-4 lg:grid-cols-[1fr_auto] lg:items-end">
            <div>
              <label
                htmlFor="headings-audit-select"
                className="mb-2 block text-xs font-semibold text-slate-700"
              >
                Website audit
              </label>

              <select
                id="headings-audit-select"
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
          title="No heading data to display"
          description="Heading records become available after pages have been crawled and the heading extractor has processed their HTML."
        />
      )}

      {/* ====================================================
          AUDIT DATA
          ==================================================== */}

      {activeAuditId && (
        <>
          {/* ==================================================
              INVENTORY METRICS
              ================================================== */}

          <section>
            <SectionHeader
              title="Heading inventory"
              description="These inventory counts describe the currently displayed page of results. Complete H1–H6 counts are retrieved when inspecting an individual page."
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
                label="Pages with H1 preview"
                value={
                  pagesQuery.isLoading &&
                  !pagesQuery.data
                    ? '...'
                    : formatNumber(
                        pageMetrics.h1Available,
                      )
                }
                description="Pages whose compact record includes a non-empty H1 field."
                icon={<CheckCircle2 size={20} />}
                variant="green"
              />

              <MetricCard
                label="Pages with title"
                value={
                  pagesQuery.isLoading &&
                  !pagesQuery.data
                    ? '...'
                    : formatNumber(
                        pageMetrics.titleAvailable,
                      )
                }
                description="Pages with a non-empty page title in the current result."
                icon={<Activity size={20} />}
                variant="blue"
              />

              <MetricCard
                label="H1 preview unavailable"
                value={
                  pagesQuery.isLoading &&
                  !pagesQuery.data
                    ? '...'
                    : formatNumber(
                        pageMetrics.h1Unavailable,
                      )
                }
                description="Compact page records without an H1 preview. This does not confirm missing H1 elements."
                icon={<AlertCircle size={20} />}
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
              INVALID FILTER
              ================================================== */}

          {invalidHttpStatus && (
            <InlineError
              title="Invalid HTTP status"
              message="HTTP status must be a whole number between 100 and 599."
            />
          )}

          {/* ==================================================
              PAGE INVENTORY
              ================================================== */}

          {!invalidHttpStatus && (
            <section className="overflow-hidden rounded-xl border border-slate-200 bg-white shadow-sm">
              <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-200 p-4">
                <div>
                  <h2 className="text-sm font-semibold text-slate-900">
                    Crawled page inventory
                  </h2>

                  <p className="mt-1 text-[10px] text-slate-500">
                    Select a page to retrieve its complete H1–H6 heading evidence.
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

          {/* ==================================================
              EXPLANATION
              ================================================== */}

          <section className="rounded-xl border border-slate-200 bg-white p-4">
            <div className="flex items-start gap-3">
              <Info
                size={16}
                className="mt-0.5 shrink-0 text-blue-600"
              />

              <div>
                <h3 className="text-xs font-semibold text-slate-700">
                  Heading evidence and availability
                </h3>

                <p className="mt-1 text-[11px] leading-5 text-slate-500">
                  The compact page-list endpoint supplies
                  the page-level H1 preview. Complete H1–H6
                  occurrences, heading counts, duplicate
                  groups, hierarchy events and DOM paths
                  are retrieved from the full page profile.
                  Missing profile evidence is kept separate
                  from a confirmed empty heading result.
                </p>
              </div>
            </div>
          </section>
        </>
      )}

      {/* ====================================================
          DETAIL PANEL
          ==================================================== */}

      {selectedPage && activeAuditId && (
        <HeadingDetailPanel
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
          <ShieldCheck size={13} />

          <span>
            Heading evidence is retrieved from the local audit archive.
          </span>
        </div>

        <span className="text-[10px] text-slate-400">
          H1–H6 · Source/rendered separation · On-demand profiles
        </span>
      </footer>
    </main>
  );
}

export default HeadingsPage;
