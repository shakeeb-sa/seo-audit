
/**
 * SEO Auditor — Metadata Dashboard
 *
 * Phase 9: Dashboard Feature Pages
 *
 * Responsibilities:
 * - Select a saved audit.
 * - Retrieve crawled page metadata.
 * - Search pages by URL or title.
 * - Filter by HTTP status and page type.
 * - Display title and meta description.
 * - Display title and description lengths.
 * - Identify unavailable and empty metadata.
 * - Inspect all extracted metadata occurrences.
 * - Display robots directives.
 * - Display Open Graph properties.
 * - Display Twitter Card properties.
 * - Identify duplicate and conflicting declarations
 *   when occurrence evidence is available.
 * - Compare original-source and rendered metadata.
 * - Display extraction diagnostics.
 * - Use server-side pagination and sorting.
 * - Load complete metadata profiles on demand.
 *
 * Existing backend endpoints:
 * GET /api/audits
 * GET /api/audits/{audit_id}/pages
 * GET /api/audits/{audit_id}/pages/{page_id}/profile
 *
 * Existing frontend infrastructure:
 * - React 19
 * - TanStack Query v5
 * - Lucide React
 * - Centralized pageApi and auditApi
 *
 * Important:
 * - Does not invent metadata extraction results.
 * - Does not request every page profile simultaneously.
 * - Distinguishes unavailable data from confirmed missing data.
 * - Metadata occurrence details come from the page profile.
 * - List filtering and pagination are handled by the backend.
 * - No unit tests are introduced.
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
  Code2,
  ExternalLink,
  FileSearch,
  Filter,
  Globe,
  Info,
  Loader2,
  RefreshCw,
  Search,
  ShieldCheck,
  Tag,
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

const METADATA_QUERY_KEY = [
  'metadata',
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
// API TYPES
// ============================================================

type UnknownRecord = Record<string, unknown>;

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
  meta_description?: string | null;

  indexability?: string | null;
  is_indexable?: boolean | null;

  extraction_state?: unknown;

  extraction_results?: UnknownRecord;
  extraction_summary?: UnknownRecord;

  metadata?: UnknownRecord;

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

interface MetadataOccurrence {
  occurrence?: number;
  source?: string;

  name?: string | null;
  property?: string | null;
  http_equiv?: string | null;
  charset?: string | null;

  content?: string | null;
  normalized_content?: string | null;

  raw_text?: string;
  normalized_text?: string;

  property_name?: string;
  raw_property_name?: string;

  category?: string;
  property_type?: string;
  property_group?: string;

  empty?: boolean;
  whitespace_only?: boolean;

  has_content_attribute?: boolean;

  text_length?: number;
  estimated_pixel_width?: number;

  width_estimation_method?: string;
  dom_path?: string;

  attributes?: UnknownRecord;

  platform?: string;
}

interface MetadataDiagnostic {
  category?: string;
  message?: string;
  source?: string;
  field_name?: string | null;
  occurrence?: number | null;
  severity?: string;
  details?: UnknownRecord;
  timestamp?: string;
}

interface MetadataHtmlResult {
  source?: string;
  html_available?: boolean;
  html_bytes?: number;

  title_occurrences?: MetadataOccurrence[];
  meta_occurrences?: MetadataOccurrence[];

  open_graph_occurrences?: MetadataOccurrence[];
  twitter_occurrences?: MetadataOccurrence[];

  metadata_groups?: UnknownRecord[];

  description_values?: Array<string | null>;
  keyword_values?: Array<string | null>;
  robots_values?: Array<string | null>;

  diagnostics?: MetadataDiagnostic[];
}

interface MetadataSummary {
  title?: string | null;
  title_length?: number | null;
  title_occurrence_count?: number;
  title_is_missing?: boolean;

  meta_description?: string | null;
  meta_description_length?: number | null;
  meta_description_occurrence_count?: number;

  meta_keywords?: string | null;
  meta_robots?: string | null;

  open_graph_count?: number;
  twitter_count?: number;

  has_open_graph?: boolean;
  has_twitter_metadata?: boolean;
}

interface MetadataPageData {
  page_url?: string;
  extracted_at?: string;

  source?: MetadataHtmlResult;
  rendered?: MetadataHtmlResult | null;

  summary?: MetadataSummary;

  source_rendered_differences?: UnknownRecord;

  diagnostics?: MetadataDiagnostic[];

  extraction_status?: string;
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
  return page.title?.trim() ||
    'Title not available';
}

function getDescription(
  page: PageRecord,
): string {
  return page.meta_description?.trim() ||
    'Description not available';
}

function normalizeValue(
  value: string | null | undefined,
): string {
  return value?.trim() ?? '';
}

function getErrorMessage(
  error: unknown,
): string {
  return error instanceof Error
    ? error.message
    : 'An unexpected API error occurred.';
}

// ============================================================
// METADATA EXTRACTION PAYLOAD NORMALIZATION
// ============================================================

/**
 * The canonical page profile stores extraction data in
 * extraction_results.metadata.
 *
 * Some older records may expose metadata through the
 * page-level metadata or extraction_summary fields.
 *
 * This helper supports those available representations
 * without fabricating metadata values.
 */

function getMetadataPayload(
  profile: PageRecord,
): MetadataPageData | null {
  const extractionResults =
    getRecord(profile.extraction_results);

  const extractionSummary =
    getRecord(profile.extraction_summary);

  const directMetadata =
    getRecord(extractionResults?.metadata);

  const summaryMetadata =
    getRecord(extractionSummary?.metadata);

  const pageMetadata =
    getRecord(profile.metadata);

  const candidates = [
    directMetadata,
    summaryMetadata,
    pageMetadata,
  ];

  for (const candidate of candidates) {
    if (
      candidate &&
      (
        isRecord(candidate.source) ||
        Array.isArray(candidate.title_occurrences) ||
        Array.isArray(candidate.meta_occurrences)
      )
    ) {
      return candidate as MetadataPageData;
    }
  }

  return null;
}

function getMetadataSource(
  data: MetadataPageData | null,
): MetadataHtmlResult | null {
  if (!data) {
    return null;
  }

  return getRecord(data.source) as
    MetadataHtmlResult | null;
}

function getMetadataRendered(
  data: MetadataPageData | null,
): MetadataHtmlResult | null {
  if (!data) {
    return null;
  }

  return getRecord(data.rendered) as
    MetadataHtmlResult | null;
}

function getMetadataSummary(
  data: MetadataPageData | null,
): MetadataSummary | null {
  if (!data) {
    return null;
  }

  return getRecord(data.summary) as
    MetadataSummary | null;
}

// ============================================================
// METADATA STATE HELPERS
// ============================================================

type FieldState =
  | 'present'
  | 'empty'
  | 'missing'
  | 'unavailable';

function getFieldState(
  value: string | null | undefined,
  extractionAvailable: boolean,
): FieldState {
  if (!extractionAvailable) {
    return 'unavailable';
  }

  if (value === null || value === undefined) {
    return 'missing';
  }

  if (value.trim() === '') {
    return 'empty';
  }

  return 'present';
}

function getFieldStateLabel(
  state: FieldState,
): string {
  const labels: Record<FieldState, string> = {
    present: 'Present',
    empty: 'Empty',
    missing: 'Missing',
    unavailable: 'Unavailable',
  };

  return labels[state];
}

function getFieldStateClasses(
  state: FieldState,
): string {
  const classes: Record<FieldState, string> = {
    present:
      'bg-green-50 text-green-700 ring-green-200',

    empty:
      'bg-amber-50 text-amber-700 ring-amber-200',

    missing:
      'bg-red-50 text-red-700 ring-red-200',

    unavailable:
      'bg-slate-100 text-slate-500 ring-slate-200',
  };

  return classes[state];
}

function getOccurrenceValue(
  occurrence: MetadataOccurrence,
): string {
  if (typeof occurrence.raw_text === 'string') {
    return occurrence.raw_text;
  }

  return (
    occurrence.content ??
    occurrence.normalized_content ??
    ''
  );
}

function getOccurrenceProperty(
  occurrence: MetadataOccurrence,
): string {
  return (
    occurrence.property ??
    occurrence.name ??
    occurrence.http_equiv ??
    occurrence.raw_property_name ??
    occurrence.property_name ??
    occurrence.charset ??
    'Unknown property'
  );
}

function isDuplicateGroup(
  group: UnknownRecord,
): boolean {
  return group.duplicate === true;
}

function isConflictingGroup(
  group: UnknownRecord,
): boolean {
  return group.conflicting === true;
}

// ============================================================
// STATUS BADGE
// ============================================================

interface FieldStateBadgeProps {
  state: FieldState;
}

function FieldStateBadge({
  state,
}: FieldStateBadgeProps) {
  return (
    <span
      className={[
        'inline-flex items-center rounded-full',
        'px-2 py-1 text-[10px] font-semibold',
        'ring-1 ring-inset',
        getFieldStateClasses(state),
      ].join(' ')}
    >
      {getFieldStateLabel(state)}
    </span>
  );
}

// ============================================================
// HTTP STATUS BADGE
// ============================================================

function HttpStatusBadge({
  status,
}: {
  status?: number | null;
}) {
  const valid =
    typeof status === 'number' &&
    Number.isFinite(status);

  const classes = !valid
    ? 'bg-slate-100 text-slate-500 ring-slate-200'
    : status >= 200 && status < 300
      ? 'bg-green-50 text-green-700 ring-green-200'
      : status >= 300 && status < 400
        ? 'bg-amber-50 text-amber-700 ring-amber-200'
        : 'bg-red-50 text-red-700 ring-red-200';

  return (
    <span
      className={[
        'inline-flex rounded-md px-2 py-1',
        'text-[10px] font-semibold',
        'ring-1 ring-inset tabular-nums',
        classes,
      ].join(' ')}
    >
      {valid ? status : '—'}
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
    <div className="flex min-h-56 flex-col items-center justify-center px-6 py-10 text-center">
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
// SEARCH AND FILTER BAR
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

      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 xl:grid-cols-3">
        <div className="sm:col-span-2">
          <label
            htmlFor="metadata-search"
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
              id="metadata-search"
              type="search"
              maxLength={500}
              value={filters.search}
              onChange={(event) =>
                update('search', event.target.value)
              }
              placeholder="Search pages..."
              className="h-10 w-full rounded-lg border border-slate-200 bg-white pl-9 pr-3 text-xs text-slate-700 outline-none placeholder:text-slate-400 focus:border-blue-400 focus:ring-2 focus:ring-blue-100"
            />
          </div>
        </div>

        <div>
          <label
            htmlFor="metadata-page-type"
            className="mb-1.5 block text-[10px] font-semibold text-slate-500"
          >
            Page type
          </label>

          <input
            id="metadata-page-type"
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
            htmlFor="metadata-http-status"
            className="mb-1.5 block text-[10px] font-semibold text-slate-500"
          >
            HTTP status
          </label>

          <select
            id="metadata-http-status"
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

interface SortHeaderProps {
  label: string;
  column: SortColumn;
  activeColumn: SortColumn;
  sortOrder: SortOrder;
  onSort: (column: SortColumn) => void;
}

function SortHeader({
  label,
  column,
  activeColumn,
  sortOrder,
  onSort,
}: SortHeaderProps) {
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
// PAGE METADATA TABLE
// ============================================================

interface MetadataTableProps {
  pages: PageRecord[];
  loading: boolean;
  selectedPageId: string;
  sortBy: SortColumn;
  sortOrder: SortOrder;
  onSort: (column: SortColumn) => void;
  onSelect: (page: PageRecord) => void;
}

function MetadataTable({
  pages,
  loading,
  selectedPageId,
  sortBy,
  sortOrder,
  onSort,
  onSelect,
}: MetadataTableProps) {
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
        description="No page records match the current filters. Try changing your search or selecting another audit."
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
              Title
            </th>

            <th className="px-4 py-3">
              Meta description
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
          {pages.map((page) => {
            const selected =
              selectedPageId === page.page_id;

            const titleState = getFieldState(
              page.title,
              true,
            );

            const descriptionState = getFieldState(
              page.meta_description,
              true,
            );

            return (
              <tr
                key={page.page_id}
                className={[
                  'transition-colors hover:bg-slate-50',
                  selected ? 'bg-blue-50/60' : '',
                ].join(' ')}
              >
                <td className="max-w-[260px] px-4 py-3">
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

                <td className="max-w-[230px] px-4 py-3">
                  <p
                    className="truncate text-xs text-slate-700"
                    title={page.title ?? ''}
                  >
                    {getPageTitle(page)}
                  </p>

                  <div className="mt-1.5">
                    <FieldStateBadge
                      state={titleState}
                    />
                  </div>
                </td>

                <td className="max-w-[260px] px-4 py-3">
                  <p
                    className="truncate text-xs text-slate-600"
                    title={page.meta_description ?? ''}
                  >
                    {getDescription(page)}
                  </p>

                  <div className="mt-1.5">
                    <FieldStateBadge
                      state={descriptionState}
                    />
                  </div>
                </td>

                <td className="px-4 py-3">
                  <HttpStatusBadge
                    status={page.http_status}
                  />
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
                    aria-label={`Inspect metadata for ${getPageUrl(page)}`}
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
            htmlFor="metadata-page-size"
            className="text-[10px] text-slate-500"
          >
            Per page
          </label>

          <select
            id="metadata-page-size"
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
// METADATA VALUE TABLE
// ============================================================

interface OccurrenceTableProps {
  title: string;
  description: string;
  occurrences: MetadataOccurrence[];
  emptyMessage: string;
}

function OccurrenceTable({
  title,
  description,
  occurrences,
  emptyMessage,
}: OccurrenceTableProps) {
  return (
    <section className="mt-6">
      <SectionHeader
        title={title}
        description={description}
      />

      {occurrences.length === 0 ? (
        <div className="rounded-lg border border-dashed border-slate-200 bg-slate-50 p-4">
          <p className="text-xs text-slate-500">
            {emptyMessage}
          </p>
        </div>
      ) : (
        <div className="overflow-x-auto rounded-lg border border-slate-200">
          <table className="w-full min-w-[620px] text-left">
            <thead>
              <tr className="border-b border-slate-200 bg-slate-50">
                <th className="px-3 py-2.5 text-[10px] font-semibold uppercase text-slate-500">
                  Property
                </th>

                <th className="px-3 py-2.5 text-[10px] font-semibold uppercase text-slate-500">
                  Value
                </th>

                <th className="px-3 py-2.5 text-[10px] font-semibold uppercase text-slate-500">
                  State
                </th>

                <th className="px-3 py-2.5 text-[10px] font-semibold uppercase text-slate-500">
                  Source
                </th>
              </tr>
            </thead>

            <tbody className="divide-y divide-slate-100">
              {occurrences.map(
                (occurrence, index) => {
                  const value =
                    getOccurrenceValue(occurrence);

                  const state: FieldState =
                    occurrence.empty
                      ? 'empty'
                      : occurrence.whitespace_only
                        ? 'empty'
                        : value.trim()
                          ? 'present'
                          : 'missing';

                  return (
                    <tr
                      key={`${occurrence.source ?? 'source'}-${occurrence.occurrence ?? index}-${index}`}
                    >
                      <td className="max-w-48 px-3 py-3 align-top">
                        <p className="break-all text-xs font-medium text-slate-700">
                          {getOccurrenceProperty(
                            occurrence,
                          )}
                        </p>

                        {occurrence.category && (
                          <p className="mt-1 text-[10px] text-slate-400">
                            {formatLabel(
                              occurrence.category,
                            )}
                          </p>
                        )}
                      </td>

                      <td className="max-w-80 px-3 py-3 align-top">
                        <p className="break-words whitespace-pre-wrap text-xs text-slate-600">
                          {value || '(empty value)'}
                        </p>
                      </td>

                      <td className="px-3 py-3 align-top">
                        <FieldStateBadge
                          state={state}
                        />
                      </td>

                      <td className="px-3 py-3 align-top text-[10px] text-slate-500">
                        {occurrence.source ??
                          'Not specified'}
                      </td>
                    </tr>
                  );
                },
              )}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}

// ============================================================
// DUPLICATE AND CONFLICT GROUPS
// ============================================================

interface MetadataGroupsProps {
  groups: UnknownRecord[];
}

function MetadataGroups({
  groups,
}: MetadataGroupsProps) {
  const flaggedGroups = groups.filter(
    (group) =>
      isDuplicateGroup(group) ||
      isConflictingGroup(group),
  );

  return (
    <section className="mt-6">
      <SectionHeader
        title="Repeated metadata declarations"
        description="Groups supplied by the metadata extractor. Original occurrences remain available above."
      />

      {flaggedGroups.length === 0 ? (
        <div className="rounded-lg border border-dashed border-slate-200 bg-slate-50 p-4">
          <p className="text-xs text-slate-500">
            No duplicate or conflicting metadata groups
            were reported in the available extraction data.
          </p>
        </div>
      ) : (
        <div className="space-y-3">
          {flaggedGroups.map((group, index) => {
            const key =
              getString(group.key) ??
              `Metadata group ${index + 1}`;

            const values = getArray<unknown>(
              group.values,
            );

            const duplicate =
              isDuplicateGroup(group);

            const conflicting =
              isConflictingGroup(group);

            return (
              <div
                key={`${key}-${index}`}
                className="rounded-lg border border-slate-200 p-4"
              >
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <p className="text-xs font-semibold text-slate-800">
                    {key}
                  </p>

                  <div className="flex flex-wrap gap-2">
                    {duplicate && (
                      <span className="rounded-full bg-amber-50 px-2 py-1 text-[10px] font-semibold text-amber-700">
                        Duplicate
                      </span>
                    )}

                    {conflicting && (
                      <span className="rounded-full bg-red-50 px-2 py-1 text-[10px] font-semibold text-red-700">
                        Conflicting values
                      </span>
                    )}
                  </div>
                </div>

                <div className="mt-3 space-y-2">
                  {values.map((value, valueIndex) => (
                    <p
                      key={valueIndex}
                      className="break-words rounded-md bg-slate-50 p-2 text-[11px] text-slate-600"
                    >
                      {typeof value === 'string'
                        ? value || '(empty value)'
                        : JSON.stringify(value) ?? 'Not available'}
                    </p>
                  ))}
                </div>

                <p className="mt-3 text-[10px] text-slate-400">
                  Occurrences: {formatNumber(
                    getNumber(group.occurrence_count),
                  )}
                  {' · '}
                  Distinct values: {formatNumber(
                    getNumber(group.distinct_value_count),
                  )}
                </p>
              </div>
            );
          })}
        </div>
      )}
    </section>
  );
}

// ============================================================
// METADATA DIAGNOSTICS
// ============================================================

function MetadataDiagnostics({
  diagnostics,
}: {
  diagnostics: MetadataDiagnostic[];
}) {
  return (
    <section className="mt-6">
      <SectionHeader
        title="Extraction diagnostics"
        description="Messages returned by the metadata extraction process."
      />

      {diagnostics.length === 0 ? (
        <div className="rounded-lg border border-dashed border-slate-200 bg-slate-50 p-4">
          <p className="text-xs text-slate-500">
            No metadata diagnostics were supplied in the
            available profile.
          </p>
        </div>
      ) : (
        <div className="space-y-2">
          {diagnostics.map((diagnostic, index) => {
            const severity =
              diagnostic.severity?.toLowerCase();

            const isError =
              severity === 'error';

            const isWarning =
              severity === 'warning';

            return (
              <div
                key={`${diagnostic.category ?? 'diagnostic'}-${index}`}
                className="flex items-start gap-3 rounded-lg border border-slate-200 p-3"
              >
                {isError ? (
                  <XCircle
                    size={15}
                    className="mt-0.5 shrink-0 text-red-600"
                  />
                ) : isWarning ? (
                  <AlertCircle
                    size={15}
                    className="mt-0.5 shrink-0 text-amber-600"
                  />
                ) : (
                  <Info
                    size={15}
                    className="mt-0.5 shrink-0 text-blue-600"
                  />
                )}

                <div className="min-w-0 flex-1">
                  <p className="text-xs font-semibold text-slate-700">
                    {formatLabel(
                      diagnostic.category ??
                      'Metadata diagnostic',
                    )}
                  </p>

                  <p className="mt-1 break-words text-xs leading-5 text-slate-500">
                    {diagnostic.message ??
                      'No diagnostic message supplied.'}
                  </p>

                  <p className="mt-2 text-[10px] text-slate-400">
                    Source: {diagnostic.source ?? 'Not specified'}
                    {' · '}
                    Severity: {diagnostic.severity ?? 'info'}
                  </p>
                </div>
              </div>
            );
          })}
        </div>
      )}
    </section>
  );
}

// ============================================================
// METADATA DETAIL DRAWER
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

interface MetadataDetailPanelProps {
  auditId: string;
  page: PageRecord;
  onClose: () => void;
}

function MetadataDetailPanel({
  auditId,
  page,
  onClose,
}: MetadataDetailPanelProps) {
  const profileQuery = useQuery({
    queryKey: [
      ...METADATA_QUERY_KEY,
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

  const metadataData =
    getMetadataPayload(profile);

  const source =
    getMetadataSource(metadataData);

  const rendered =
    getMetadataRendered(metadataData);

  const summary =
    getMetadataSummary(metadataData);

  const titleOccurrences =
    getArray<MetadataOccurrence>(
      source?.title_occurrences,
    );

  const metaOccurrences =
    getArray<MetadataOccurrence>(
      source?.meta_occurrences,
    );

  const openGraphOccurrences =
    getArray<MetadataOccurrence>(
      source?.open_graph_occurrences,
    );

  const twitterOccurrences =
    getArray<MetadataOccurrence>(
      source?.twitter_occurrences,
    );

  const renderedTitleOccurrences =
    getArray<MetadataOccurrence>(
      rendered?.title_occurrences,
    );

  const renderedMetaOccurrences =
    getArray<MetadataOccurrence>(
      rendered?.meta_occurrences,
    );

  const metadataGroups =
    getArray<UnknownRecord>(
      source?.metadata_groups,
    );

  const sourceDiagnostics =
    getArray<MetadataDiagnostic>(
      source?.diagnostics,
    );

  const pageDiagnostics =
    getArray<MetadataDiagnostic>(
      metadataData?.diagnostics,
    );

  const diagnostics = [
    ...sourceDiagnostics,
    ...pageDiagnostics,
  ];

  const extractionAvailable =
    Boolean(source?.html_available);

  const titleValue =
    summary?.title ??
    page.title ??
    null;

  const descriptionValue =
    summary?.meta_description ??
    page.meta_description ??
    null;

  const titleState = getFieldState(
    titleValue,
    extractionAvailable,
  );

  const descriptionState = getFieldState(
    descriptionValue,
    extractionAvailable,
  );

  const sourceTitle =
    titleOccurrences.length > 0
      ? getOccurrenceValue(titleOccurrences[0])
      : null;

  const renderedTitle =
    renderedTitleOccurrences.length > 0
      ? getOccurrenceValue(
          renderedTitleOccurrences[0],
        )
      : null;

  const differences =
    getRecord(
      metadataData?.source_rendered_differences,
    );

  const details: Array<{
    label: string;
    value: ReactNode;
  }> = [
    {
      label: 'Page URL',
      value: getPageUrl(profile),
    },
    {
      label: 'HTTP status',
      value: profile.http_status ?? 'Not available',
    },
    {
      label: 'Extraction status',
      value: metadataData?.extraction_status ??
        'Not supplied',
    },
    {
      label: 'Extraction timestamp',
      value: formatDate(metadataData?.extracted_at),
    },
    {
      label: 'Source HTML available',
      value: extractionAvailable
        ? 'Yes'
        : source
          ? 'No'
          : 'Not available',
    },
    {
      label: 'Source HTML bytes',
      value: formatNumber(source?.html_bytes),
    },
    {
      label: 'Title length',
      value: formatNumber(summary?.title_length),
    },
    {
      label: 'Title occurrences',
      value: formatNumber(
        summary?.title_occurrence_count ??
        titleOccurrences.length,
      ),
    },
    {
      label: 'Description length',
      value: formatNumber(
        summary?.meta_description_length,
      ),
    },
    {
      label: 'Description occurrences',
      value: formatNumber(
        summary?.meta_description_occurrence_count,
      ),
    },
    {
      label: 'Open Graph occurrences',
      value: formatNumber(
        summary?.open_graph_count ??
        openGraphOccurrences.length,
      ),
    },
    {
      label: 'Twitter occurrences',
      value: formatNumber(
        summary?.twitter_count ??
        twitterOccurrences.length,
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
        aria-labelledby="metadata-detail-title"
        className="flex h-full w-full max-w-3xl flex-col overflow-hidden bg-white shadow-2xl"
      >
        {/* Drawer header */}

        <header className="flex items-start justify-between gap-3 border-b border-slate-200 p-5">
          <div className="min-w-0">
            <div className="flex items-center gap-2">
              <Tag
                size={16}
                className="text-blue-600"
              />

              <span className="text-[10px] font-semibold uppercase tracking-wide text-slate-400">
                Metadata inspection
              </span>
            </div>

            <h2
              id="metadata-detail-title"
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
            aria-label="Close metadata inspection"
            className="flex h-9 w-9 shrink-0 items-center justify-center rounded-lg text-slate-500 hover:bg-slate-100"
          >
            <X size={17} />
          </button>
        </header>

        {/* Drawer content */}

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

              Retrieving complete metadata profile...
            </div>
          )}

          {profileQuery.isError && (
            <div className="mb-4">
              <InlineError
                title="Complete metadata profile unavailable"
                message={getErrorMessage(
                  profileQuery.error,
                )}
                onRetry={() => {
                  void profileQuery.refetch();
                }}
              />
            </div>
          )}

          {/* Title and description */}

          <section>
            <SectionHeader
              title="Primary metadata"
              description="Title and description values reported by the canonical page record and metadata extractor."
            />

            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
              <div className="rounded-xl border border-slate-200 p-4">
                <div className="flex items-center justify-between gap-2">
                  <p className="text-xs font-semibold text-slate-700">
                    Title tag
                  </p>

                  <FieldStateBadge
                    state={titleState}
                  />
                </div>

                <p className="mt-3 break-words text-sm leading-6 text-slate-800">
                  {titleValue ?? 'Not available'}
                </p>

                <p className="mt-3 text-[10px] text-slate-400">
                  Length: {formatNumber(
                    summary?.title_length ??
                    (
                      titleValue === null
                        ? null
                        : titleValue.length
                    ),
                  )}
                </p>
              </div>

              <div className="rounded-xl border border-slate-200 p-4">
                <div className="flex items-center justify-between gap-2">
                  <p className="text-xs font-semibold text-slate-700">
                    Meta description
                  </p>

                  <FieldStateBadge
                    state={descriptionState}
                  />
                </div>

                <p className="mt-3 break-words text-sm leading-6 text-slate-800">
                  {descriptionValue ??
                    'Not available'}
                </p>

                <p className="mt-3 text-[10px] text-slate-400">
                  Length: {formatNumber(
                    summary?.meta_description_length ??
                    (
                      descriptionValue === null
                        ? null
                        : descriptionValue.length
                    ),
                  )}
                </p>
              </div>
            </div>
          </section>

          {/* Extracted metadata overview */}

          <section className="mt-6">
            <SectionHeader
              title="Extraction overview"
              description="Metadata extractor summary and evidence availability."
            />

            <dl className="rounded-xl border border-slate-200 px-4">
              {details.map((item) => (
                <DetailRow
                  key={item.label}
                  label={item.label}
                  value={item.value}
                />
              ))}
            </dl>
          </section>

          {/* Title occurrences */}

          <OccurrenceTable
            title="Title occurrences"
            description="Every title element retained by the source HTML extractor."
            occurrences={titleOccurrences}
            emptyMessage={
              source
                ? 'The source metadata result contains no title occurrences.'
                : 'Source metadata occurrence evidence is unavailable in this profile.'
            }
          />

          {/* Meta elements */}

          <OccurrenceTable
            title="Meta element occurrences"
            description="All preserved meta element declarations, including repeated and empty values."
            occurrences={metaOccurrences}
            emptyMessage={
              source
                ? 'No meta element occurrences were returned.'
                : 'Meta element evidence is unavailable.'
            }
          />

          {/* Open Graph */}

          <OccurrenceTable
            title="Open Graph metadata"
            description="Social sharing properties extracted from the source HTML."
            occurrences={openGraphOccurrences}
            emptyMessage={
              source
                ? 'No Open Graph occurrences were returned.'
                : 'Open Graph evidence is unavailable.'
            }
          />

          {/* Twitter */}

          <OccurrenceTable
            title="Twitter Card metadata"
            description="Twitter Card properties extracted from the source HTML."
            occurrences={twitterOccurrences}
            emptyMessage={
              source
                ? 'No Twitter metadata occurrences were returned.'
                : 'Twitter metadata evidence is unavailable.'
            }
          />

          {/* Duplicate and conflicting groups */}

          <MetadataGroups
            groups={metadataGroups}
          />

          {/* Source versus rendered */}

          <section className="mt-6">
            <SectionHeader
              title="Source versus rendered metadata"
              description="Compare original HTML metadata with metadata captured from rendered HTML when rendering evidence exists."
            />

            {!rendered ? (
              <div className="rounded-lg border border-dashed border-slate-200 bg-slate-50 p-4">
                <p className="text-xs text-slate-500">
                  Rendered metadata evidence is not
                  available for this page. This is not
                  treated as proof that source and
                  rendered metadata are identical.
                </p>
              </div>
            ) : (
              <div className="space-y-3">
                <div className="rounded-lg border border-slate-200 p-4">
                  <p className="text-[10px] font-semibold uppercase tracking-wide text-slate-400">
                    Source title
                  </p>

                  <p className="mt-2 break-words text-xs text-slate-700">
                    {sourceTitle ??
                      'No source title occurrence'}
                  </p>
                </div>

                <div className="rounded-lg border border-slate-200 p-4">
                  <p className="text-[10px] font-semibold uppercase tracking-wide text-slate-400">
                    Rendered title
                  </p>

                  <p className="mt-2 break-words text-xs text-slate-700">
                    {renderedTitle ??
                      'No rendered title occurrence'}
                  </p>
                </div>

                <div className="rounded-lg border border-slate-200 p-4">
                  <p className="text-[10px] font-semibold uppercase tracking-wide text-slate-400">
                    Rendered metadata occurrences
                  </p>

                  <p className="mt-2 text-xs text-slate-700">
                    {formatNumber(
                      renderedMetaOccurrences.length,
                    )}
                  </p>
                </div>

                {differences && (
                  <div className="rounded-lg border border-slate-200 p-4">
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
              </div>
            )}
          </section>

          {/* Diagnostics */}

          <MetadataDiagnostics
            diagnostics={diagnostics}
          />

          {/* Raw extraction state */}

          <section className="mt-6">
            <SectionHeader
              title="Extraction evidence"
              description="Underlying metadata payload availability."
            />

            {!metadataData ? (
              <div className="rounded-lg border border-dashed border-slate-200 bg-slate-50 p-4">
                <p className="text-xs text-slate-500">
                  The complete metadata extraction payload
                  was not included in this page profile.
                  The compact page-level title and
                  description fields remain available
                  where supplied by the page API.
                </p>
              </div>
            ) : (
              <div className="rounded-lg border border-slate-200 p-4">
                <div className="flex items-center gap-2">
                  <Code2
                    size={15}
                    className="text-slate-500"
                  />

                  <p className="text-xs font-semibold text-slate-700">
                    Metadata extraction status
                  </p>
                </div>

                <p className="mt-2 text-xs text-slate-600">
                  {metadataData.extraction_status ??
                    'Not specified'}
                </p>

                <p className="mt-2 text-[10px] text-slate-400">
                  Original source and rendered evidence
                  remain separate.
                </p>
              </div>
            )}
          </section>
        </div>

        {/* Drawer footer */}

        <footer className="border-t border-slate-200 p-4">
          <button
            type="button"
            onClick={onClose}
            className="h-9 w-full rounded-lg border border-slate-200 text-xs font-semibold text-slate-700 hover:bg-slate-50"
          >
            Close metadata inspection
          </button>
        </footer>
      </aside>
    </div>
  );
}

// ============================================================
// MAIN METADATA PAGE
// ============================================================

export function MetadataPage() {
  const queryClient = useQueryClient();

  // ----------------------------------------------------------
  // SELECTED AUDIT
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
      ...METADATA_QUERY_KEY,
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
      ...METADATA_QUERY_KEY,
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
  // CURRENT PAGE METADATA COUNTS
  // ----------------------------------------------------------

  const metadataCounts = useMemo(() => {
    const titlePresent = pages.filter(
      (page) =>
        Boolean(page.title?.trim()),
    ).length;

    const descriptionPresent = pages.filter(
      (page) =>
        Boolean(page.meta_description?.trim()),
    ).length;

    return {
      titlePresent,
      descriptionPresent,
      titleUnavailable:
        pages.length - titlePresent,
      descriptionUnavailable:
        pages.length - descriptionPresent,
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
        ...METADATA_QUERY_KEY,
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
  // INITIAL LOADING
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
            Metadata
          </h1>

          <p className="mt-1 text-sm text-slate-500">
            Review page titles, descriptions and social metadata.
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
            <Tag size={20} />
          </div>

          <div>
            <h1 className="text-2xl font-semibold tracking-tight text-slate-900">
              Metadata
            </h1>

            <p className="mt-1 text-xs text-slate-500">
              Inspect titles, descriptions, robots directives and social metadata.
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

          Refresh metadata
        </button>
      </header>

      {/* ====================================================
          AUDIT SELECTOR
          ==================================================== */}

      <section className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
        <SectionHeader
          title="Selected audit"
          description="Metadata is retrieved from the selected audit's canonical page records."
        />

        {audits.length === 0 ? (
          <EmptyState
            title="No saved audits available"
            description="Create or run a website audit before inspecting extracted metadata."
            icon={<Globe size={22} />}
          />
        ) : (
          <div className="grid grid-cols-1 gap-4 lg:grid-cols-[1fr_auto] lg:items-end">
            <div>
              <label
                htmlFor="metadata-audit-select"
                className="mb-2 block text-xs font-semibold text-slate-700"
              >
                Website audit
              </label>

              <select
                id="metadata-audit-select"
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
          title="No metadata to display"
          description="Metadata records become available after pages have been crawled and their metadata extraction results have been stored."
        />
      )}

      {/* ====================================================
          METADATA DATA
          ==================================================== */}

      {activeAuditId && (
        <>
          {/* ==================================================
              METADATA METRICS
              ================================================== */}

          <section>
            <SectionHeader
              title="Metadata inventory"
              description="Availability counts describe the currently displayed page of results, not the entire audit."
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
                description="All page records matching the current backend filters."
                icon={<FileSearch size={20} />}
              />

              <MetricCard
                label="Titles available"
                value={
                  pagesQuery.isLoading &&
                  !pagesQuery.data
                    ? '...'
                    : formatNumber(
                        metadataCounts.titlePresent,
                      )
                }
                description="Pages with a non-empty title in the displayed page."
                icon={<CheckCircle2 size={20} />}
                variant="green"
              />

              <MetricCard
                label="Descriptions available"
                value={
                  pagesQuery.isLoading &&
                  !pagesQuery.data
                    ? '...'
                    : formatNumber(
                        metadataCounts.descriptionPresent,
                      )
                }
                description="Pages with a non-empty meta description in the displayed page."
                icon={<Activity size={20} />}
                variant="blue"
              />

              <MetricCard
                label="Unavailable or empty"
                value={
                  pagesQuery.isLoading &&
                  !pagesQuery.data
                    ? '...'
                    : formatNumber(
                        metadataCounts.titleUnavailable +
                        metadataCounts.descriptionUnavailable,
                      )
                }
                description="Combined title and description values not available in the displayed page."
                icon={<AlertCircle size={20} />}
                variant="amber"
              />
            </div>
          </section>

          {/* ==================================================
              SEARCH AND FILTERS
              ================================================== */}

          <FilterBar
            filters={filters}
            onChange={(nextFilters) => {
              handleFilterChange(nextFilters);
            }}
            onClear={handleClearFilters}
          />

          {/* ==================================================
              FILTER VALIDATION
              ================================================== */}

          {invalidHttpStatus && (
            <InlineError
              title="Invalid HTTP status"
              message="HTTP status must be a whole number between 100 and 599."
            />
          )}

          {/* ==================================================
              METADATA PAGE TABLE
              ================================================== */}

          {!invalidHttpStatus && (
            <section className="overflow-hidden rounded-xl border border-slate-200 bg-white shadow-sm">
              <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-200 p-4">
                <div>
                  <h2 className="text-sm font-semibold text-slate-900">
                    Page metadata
                  </h2>

                  <p className="mt-1 text-[10px] text-slate-500">
                    Select a page to inspect complete metadata extraction evidence.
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
                      title="Unable to retrieve page metadata"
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
                      title="Metadata refresh failed"
                      message="The previous results remain visible. The latest API request failed."
                      onRetry={() => {
                        void pagesQuery.refetch();
                      }}
                    />
                  </div>
                )}

              <MetadataTable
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
              DATA EXPLANATION
              ================================================== */}

          <section className="rounded-xl border border-slate-200 bg-white p-4">
            <div className="flex items-start gap-3">
              <Info
                size={16}
                className="mt-0.5 shrink-0 text-blue-600"
              />

              <div>
                <h3 className="text-xs font-semibold text-slate-700">
                  Metadata evidence and availability
                </h3>

                <p className="mt-1 text-[11px] leading-5 text-slate-500">
                  The page inventory uses compact metadata
                  fields from the page-list API. Individual
                  page profiles provide detailed title
                  occurrences, meta elements, Open Graph,
                  Twitter metadata, duplicate groups and
                  extraction diagnostics. An unavailable
                  extraction is not automatically classified
                  as a confirmed missing metadata issue.
                </p>
              </div>
            </div>
          </section>
        </>
      )}

      {/* ====================================================
          METADATA DETAIL DRAWER
          ==================================================== */}

      {selectedPage && activeAuditId && (
        <MetadataDetailPanel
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
            Metadata evidence is retrieved from the local audit archive.
          </span>
        </div>

        <span className="text-[10px] text-slate-400">
          Server-side pagination · On-demand page profiles
        </span>
      </footer>
    </main>
  );
}

export default MetadataPage;
