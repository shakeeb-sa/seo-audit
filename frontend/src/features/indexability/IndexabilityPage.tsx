
/**
 * SEO Auditor — Indexability Dashboard
 *
 * Phase 9: Dashboard Feature Pages
 *
 * Backend sources:
 * - analysis/indexability.py
 * - crawler/robots.py
 * - extraction/technical.py
 * - api/routes/pages.py
 * - api/routes/findings.py
 * - storage/repositories/pages.py
 *
 * Existing API contracts:
 * GET /audits
 * GET /audits/{audit_id}/pages
 * GET /audits/{audit_id}/pages/{page_id}/profile
 * GET /audits/{audit_id}/findings
 * GET /audits/{audit_id}/findings/summary
 * GET /audits/{audit_id}/findings/page/{page_id}
 *
 * Design principles:
 * - SQLite remains the authoritative source.
 * - Page inventory uses existing server-side filters.
 * - Indexability classifications are never fabricated.
 * - Raw robots evidence is distinguished from analysis results.
 * - robots.txt disallow is not automatically treated as noindex.
 * - nofollow is not treated as noindex.
 * - Unknown evidence remains unknown.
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
  AlertTriangle,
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
  ShieldAlert,
  ShieldCheck,
  ShieldQuestion,
  X,
} from 'lucide-react';

import {
  auditApi,
  pageApi,
} from '../../lib/api-client';

// ============================================================
// CONSTANTS
// ============================================================

const QUERY_KEY = ['indexability'] as const;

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

type IndexabilityFilter =
  | 'all'
  | 'indexable'
  | 'non_indexable'
  | 'unknown';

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

  page_type?: string | null;
  http_status?: number | null;
  content_type?: string | null;

  title?: string | null;

  indexability?: unknown;
  is_indexable?: boolean | null;
  indexability_status?: string | null;

  depth?: number | null;

  extraction_results?: unknown;
  extraction_summary?: unknown;
  source_results?: unknown;
  rendered_results?: unknown;

  indexability_data?: unknown;
  robots_permission?: unknown;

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
  filters?: UnknownRecord;
}

interface PageProfileResponse {
  audit_id: string;
  page_id: string;
  profile: PageRecord;
}

interface RobotsDirective {
  name?: string;
  value?: string | null;
  source?: string;
  user_agent?: string | null;
  raw_value?: string | null;

  occurrence?: number;

  directives?: string[];
  effective_tokens?: string[];

  [key: string]: unknown;
}

interface ExtractedRobotsDirective {
  source: string;
  occurrence: number;
  user_agent: string;
  raw_value: string;
  directives: string[];
  effective_tokens: string[];
}

interface RobotsDecision {
  allowed?: boolean | null;
  decision?: string | null;
  reason?: string | null;

  robots_url?: string | null;
  robots_http_status?: number | null;

  matched_rule?: unknown;
  user_agent?: string | null;

  [key: string]: unknown;
}

interface IndexabilityEvidence {
  status_code?: number | null;
  response_url?: string | null;
  final_url?: string | null;
  content_type?: string | null;

  meta_robots?: string[];
  bot_meta_robots?: Record<string, string[]>;

  x_robots_tag?: string[];

  robots_decision?: string;
  robots_user_agent?: string | null;
  robots_matched_rule?: string | null;
  robots_reason?: string | null;

  source_available?: boolean | null;
  rendered_dom_available?: boolean | null;

  evidence_sources?: string[];
  warnings?: string[];
}

interface IndexabilityResult {
  page_id?: string | null;
  url?: string | null;

  indexability_status:
    | 'indexable'
    | 'non_indexable'
    | 'blocked'
    | 'unknown'
    | string;

  is_indexable?: boolean | null;
  is_blocked?: boolean;
  is_redirect?: boolean;

  has_noindex?: boolean;
  has_nofollow?: boolean;

  robots_allowed?: boolean | null;

  status_code?: number | null;

  reason?: string;
  reasons?: string[];

  directives?: RobotsDirective[];
  conflicts?: string[];

  evidence?: IndexabilityEvidence;
  warnings?: string[];

  schema_version?: string;
}

interface IndexabilitySummary {
  total_pages?: number;

  indexable?: number;
  non_indexable?: number;
  blocked?: number;
  unknown?: number;

  with_noindex?: number;
  with_nofollow?: number;

  redirects?: number;
  robots_disallowed?: number;

  conflicting_signals?: number;

  by_status_code?: Record<string, number>;
}

interface FindingRecord {
  finding_id?: string;
  page_id?: string;
  entity_id?: string;

  category_id?: string;
  rule_id?: string;

  finding_type?: string;
  severity?: string;
  priority?: string;

  title?: string;
  message?: string;
  description?: string;

  evidence?: unknown;
  details?: unknown;
  metadata?: unknown;

  [key: string]: unknown;
}

interface FindingListResponse {
  audit_id: string;
  items: FindingRecord[];
  total: number;
  limit: number;
  offset: number;
  has_more: boolean;
}

interface FindingSummaryResponse {
  audit_id?: string;
  total?: number;

  confirmed_issues?: number;
  observations?: number;
  opportunities?: number;
  informational?: number;
  diagnostics?: number;
  unverified?: number;

  by_type?: Record<string, number>;
  by_severity?: Record<string, number>;
  by_status?: Record<string, number>;
}

interface IndexabilityFilters {
  search: string;
  pageType: string;
  httpStatus: string;
  depth: string;
}

interface RobotsExtraction {
  source: string;
  html_available?: boolean;
  robots_directives: ExtractedRobotsDirective[];
}

interface TechnicalExtraction {
  source_html?: RobotsExtraction | null;
  rendered_html?: RobotsExtraction | null;

  http_robots_directives?: RobotsDirective[];
  all_robots_directives?: RobotsDirective[];

  robots_permission?: RobotsDecision | null;

  diagnostics?: UnknownRecord[];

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

function getPageIndexabilityStatus(
  page: PageRecord,
): string {
  const explicitStatus =
    getString(page.indexability_status);

  if (explicitStatus) {
    return explicitStatus.toLowerCase();
  }

  const indexability =
    getRecord(page.indexability);

  const nestedStatus =
    getString(indexability?.indexability_status) ??
    getString(indexability?.status);

  if (nestedStatus) {
    return nestedStatus.toLowerCase();
  }

  if (page.is_indexable === true) {
    return 'indexable';
  }

  if (page.is_indexable === false) {
    return 'non_indexable';
  }

  if (typeof page.is_indexable === 'boolean') {
    return 'unknown';
  }

  return 'unknown';
}

function isIndexablePage(
  page: PageRecord,
): boolean | null {
  const explicit = getBoolean(page.is_indexable);

  if (explicit !== null) {
    return explicit;
  }

  const indexability =
    getRecord(page.indexability);

  return getBoolean(indexability?.is_indexable);
}

function getIndexabilityStatusClasses(
  status: string,
): string {
  switch (status.toLowerCase()) {
    case 'indexable':
      return 'bg-green-50 text-green-700 ring-green-200';

    case 'non_indexable':
    case 'non-indexable':
      return 'bg-red-50 text-red-700 ring-red-200';

    case 'blocked':
      return 'bg-amber-50 text-amber-700 ring-amber-200';

    case 'unknown':
    default:
      return 'bg-slate-100 text-slate-600 ring-slate-200';
  }
}

function getStatusIcon(
  status: string,
): ReactNode {
  switch (status.toLowerCase()) {
    case 'indexable':
      return (
        <CheckCircle2
          size={14}
          className="text-green-600"
        />
      );

    case 'non_indexable':
    case 'non-indexable':
      return (
        <ShieldAlert
          size={14}
          className="text-red-600"
        />
      );

    case 'blocked':
      return (
        <AlertTriangle
          size={14}
          className="text-amber-600"
        />
      );

    default:
      return (
        <ShieldQuestion
          size={14}
          className="text-slate-500"
        />
      );
  }
}

function getTechnicalExtraction(
  profile: PageRecord,
  representation: 'source' | 'rendered',
): TechnicalExtraction | null {
  const extractionResults =
    getRecord(profile.extraction_results);

  const results =
    representation === 'source'
      ? getRecord(extractionResults?.source) ??
        getRecord(profile.source_results)
      : getRecord(extractionResults?.rendered) ??
        getRecord(profile.rendered_results);

  if (!results) {
    return null;
  }

  const technical =
    getRecord(results.technical);

  if (!technical) {
    return null;
  }

  return technical as unknown as TechnicalExtraction;
}

function getIndexabilityResult(
  page: PageRecord,
): IndexabilityResult | null {
  const direct = getRecord(
    page.indexability_data,
  );

  if (direct) {
    const result =
      getRecord(direct.result) ?? direct;

    if (
      typeof result.indexability_status === 'string'
    ) {
      return result as unknown as IndexabilityResult;
    }
  }

  const nested =
    getRecord(page.indexability);

  if (
    nested &&
    typeof nested.indexability_status === 'string'
  ) {
    return nested as unknown as IndexabilityResult;
  }

  return null;
}

function getRobotsDirectives(
  technical: TechnicalExtraction | null,
): RobotsDirective[] {
  if (!technical) {
    return [];
  }

  const source = getArray<RobotsDirective>(
    technical.source_html?.robots_directives,
  );

  const rendered = getArray<RobotsDirective>(
    technical.rendered_html?.robots_directives,
  );

  const headers = getArray<RobotsDirective>(
    technical.http_robots_directives,
  );

  return [
    ...source,
    ...rendered,
    ...headers,
  ];
}

function getRobotsDecision(
  technical: TechnicalExtraction | null,
): RobotsDecision | null {
  const decision = getRecord(
    technical?.robots_permission,
  );

  return decision
    ? decision as RobotsDecision
    : null;
}

function getDirectiveTokens(
  directive: RobotsDirective,
): string[] {
  const tokens = [
    ...getArray<string>(directive.directives),
    ...getArray<string>(directive.effective_tokens),
  ];

  if (tokens.length > 0) {
    return [...new Set(
      tokens.map((item) => item.toLowerCase()),
    )];
  }

  const raw =
    directive.raw_value ??
    directive.value ??
    '';

  return raw
    .split(/[,\s]+/)
    .map((item) => item.trim().toLowerCase())
    .filter(Boolean);
}

function hasToken(
  directives: RobotsDirective[],
  token: string,
): boolean {
  return directives.some((directive) =>
    getDirectiveTokens(directive).some(
      (value) =>
        value === token ||
        value.startsWith(`${token}:`),
    ),
  );
}

function getAnalysisEvidence(
  result: IndexabilityResult | null,
): IndexabilityEvidence | null {
  const evidence = getRecord(result?.evidence);

  return evidence
    ? evidence as IndexabilityEvidence
    : null;
}

// ============================================================
// STATUS BADGE
// ============================================================

function StatusBadge({
  status,
}: {
  status: string;
}) {
  return (
    <span
      className={[
        'inline-flex items-center gap-1.5 rounded-full',
        'px-2.5 py-1 text-[10px] font-semibold',
        'ring-1 ring-inset',
        getIndexabilityStatusClasses(status),
      ].join(' ')}
    >
      {getStatusIcon(status)}
      {formatLabel(status)}
    </span>
  );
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

// ============================================================
// SECTION HEADER
// ============================================================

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
  indexabilityFilter,
  onChange,
  onIndexabilityChange,
  onClear,
}: {
  filters: IndexabilityFilters;
  indexabilityFilter: IndexabilityFilter;

  onChange: (
    filters: IndexabilityFilters,
  ) => void;

  onIndexabilityChange: (
    value: IndexabilityFilter,
  ) => void;

  onClear: () => void;
}) {
  const update = (
    key: keyof IndexabilityFilters,
    value: string,
  ) => {
    onChange({
      ...filters,
      [key]: value,
    });
  };

  const hasFilters =
    Object.values(filters).some(
      (value) => value.trim() !== '',
    ) ||
    indexabilityFilter !== 'all';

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

      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 xl:grid-cols-5">
        <div className="sm:col-span-2">
          <label
            htmlFor="indexability-search"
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
              id="indexability-search"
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
            htmlFor="indexability-state"
            className="mb-1.5 block text-[10px] font-semibold text-slate-500"
          >
            Indexability
          </label>

          <select
            id="indexability-state"
            value={indexabilityFilter}
            onChange={(event) =>
              onIndexabilityChange(
                event.target.value as IndexabilityFilter,
              )
            }
            className="h-10 w-full rounded-lg border border-slate-200 bg-white px-3 text-xs text-slate-700 outline-none focus:border-blue-400"
          >
            <option value="all">All classifications</option>
            <option value="indexable">Indexable</option>
            <option value="non_indexable">Non-indexable</option>
            <option value="unknown">Unknown / unavailable</option>
          </select>
        </div>

        <div>
          <label
            htmlFor="indexability-page-type"
            className="mb-1.5 block text-[10px] font-semibold text-slate-500"
          >
            Page type
          </label>

          <input
            id="indexability-page-type"
            type="text"
            maxLength={80}
            value={filters.pageType}
            onChange={(event) =>
              update('pageType', event.target.value)
            }
            placeholder="e.g. html"
            className="h-10 w-full rounded-lg border border-slate-200 bg-white px-3 text-xs text-slate-700 outline-none placeholder:text-slate-400 focus:border-blue-400"
          />
        </div>

        <div>
          <label
            htmlFor="indexability-status-code"
            className="mb-1.5 block text-[10px] font-semibold text-slate-500"
          >
            HTTP status
          </label>

          <select
            id="indexability-status-code"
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
            <option value="401">401 — Unauthorized</option>
            <option value="403">403 — Forbidden</option>
            <option value="404">404 — Not Found</option>
            <option value="410">410 — Gone</option>
            <option value="429">429 — Too Many Requests</option>
            <option value="500">500 — Server Error</option>
            <option value="503">503 — Unavailable</option>
          </select>
        </div>

        <div>
          <label
            htmlFor="indexability-depth"
            className="mb-1.5 block text-[10px] font-semibold text-slate-500"
          >
            Crawl depth
          </label>

          <input
            id="indexability-depth"
            type="number"
            min={0}
            max={100000}
            value={filters.depth}
            onChange={(event) =>
              update('depth', event.target.value)
            }
            placeholder="Any depth"
            className="h-10 w-full rounded-lg border border-slate-200 bg-white px-3 text-xs text-slate-700 outline-none placeholder:text-slate-400 focus:border-blue-400"
          />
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
// PAGE INVENTORY TABLE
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
        description="No page records match the current filters. Try a different search, status or indexability classification."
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
              <SortHeader
                label="HTTP status"
                column="http_status"
                activeColumn={sortBy}
                sortOrder={sortOrder}
                onSort={onSort}
              />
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

            <th className="px-4 py-3">
              Indexability
            </th>

            <th className="px-4 py-3">
              Robots
            </th>

            <th className="px-4 py-3">
              Details
            </th>
          </tr>
        </thead>

        <tbody className="divide-y divide-slate-100">
          {pages.map((page) => {
            const status =
              getPageIndexabilityStatus(page);

            const indexable =
              isIndexablePage(page);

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
                <td className="max-w-[300px] px-4 py-3">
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
                      'Title unavailable'}
                  </p>
                </td>

                <td className="px-4 py-3">
                  {typeof page.http_status === 'number' ? (
                    <span className="rounded-md bg-slate-100 px-2 py-1 text-[10px] font-semibold text-slate-700">
                      {page.http_status}
                    </span>
                  ) : (
                    <span className="text-xs text-slate-400">
                      —
                    </span>
                  )}
                </td>

                <td className="px-4 py-3 text-xs tabular-nums text-slate-600">
                  {page.depth ?? '—'}
                </td>

                <td className="px-4 py-3">
                  <StatusBadge status={status} />

                  {indexable === null && (
                    <p className="mt-1 text-[9px] text-slate-400">
                      Not classified
                    </p>
                  )}
                </td>

                <td className="px-4 py-3">
                  {indexable === false ? (
                    <span className="text-[10px] font-medium text-red-700">
                      Non-indexable
                    </span>
                  ) : indexable === true ? (
                    <span className="text-[10px] font-medium text-green-700">
                      Indexable
                    </span>
                  ) : (
                    <span className="text-[10px] text-slate-400">
                      Unknown
                    </span>
                  )}
                </td>

                <td className="px-4 py-3">
                  <button
                    type="button"
                    onClick={() => onSelect(page)}
                    aria-label={`Inspect indexability for ${getPageUrl(page)}`}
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
            htmlFor="indexability-page-size"
            className="text-[10px] text-slate-500"
          >
            Per page
          </label>

          <select
            id="indexability-page-size"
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
// ROBOTS DIRECTIVE TABLE
// ============================================================

function DirectiveTable({
  title,
  description,
  directives,
}: {
  title: string;
  description: string;
  directives: RobotsDirective[];
}) {
  return (
    <section className="mt-6">
      <SectionHeader
        title={title}
        description={description}
      />

      {directives.length === 0 ? (
        <div className="rounded-lg border border-dashed border-slate-200 bg-slate-50 p-4">
          <p className="text-xs text-slate-500">
            No directive occurrences were supplied for this evidence source.
            This does not prove that all indexing signals are absent.
          </p>
        </div>
      ) : (
        <div className="overflow-x-auto rounded-lg border border-slate-200">
          <table className="w-full min-w-[700px] text-left">
            <thead>
              <tr className="border-b border-slate-200 bg-slate-50">
                <th className="px-3 py-3 text-[10px] font-semibold uppercase tracking-wide text-slate-500">
                  Source
                </th>

                <th className="px-3 py-3 text-[10px] font-semibold uppercase tracking-wide text-slate-500">
                  User agent
                </th>

                <th className="px-3 py-3 text-[10px] font-semibold uppercase tracking-wide text-slate-500">
                  Raw directive
                </th>

                <th className="px-3 py-3 text-[10px] font-semibold uppercase tracking-wide text-slate-500">
                  Effective tokens
                </th>
              </tr>
            </thead>

            <tbody className="divide-y divide-slate-100">
              {directives.map((directive, index) => {
                const tokens =
                  getDirectiveTokens(directive);

                const source =
                  directive.source || 'unknown';

                return (
                  <tr
                    key={`${source}-${directive.occurrence ?? index}-${index}`}
                    className="align-top hover:bg-slate-50"
                  >
                    <td className="px-3 py-3">
                      <span className="rounded-md bg-slate-100 px-2 py-1 text-[10px] font-medium text-slate-600">
                        {formatLabel(source)}
                      </span>
                    </td>

                    <td className="px-3 py-3 text-xs text-slate-600">
                      {directive.user_agent || 'All / unspecified'}
                    </td>

                    <td className="max-w-72 px-3 py-3">
                      <p className="break-words text-xs text-slate-700">
                        {directive.raw_value ??
                          directive.value ??
                          '—'}
                      </p>
                    </td>

                    <td className="px-3 py-3">
                      <div className="flex flex-wrap gap-1">
                        {tokens.length > 0 ? (
                          tokens.map((token, tokenIndex) => (
                            <span
                              key={`${token}-${tokenIndex}`}
                              className={[
                                'rounded px-2 py-1 text-[10px] font-medium',
                                token === 'noindex' ||
                                token === 'none'
                                  ? 'bg-red-50 text-red-700'
                                  : token === 'nofollow'
                                    ? 'bg-amber-50 text-amber-700'
                                    : 'bg-blue-50 text-blue-700',
                              ].join(' ')}
                            >
                              {token}
                            </span>
                          ))
                        ) : (
                          <span className="text-xs text-slate-400">
                            No parsed tokens
                          </span>
                        )}
                      </div>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}

      <p className="mt-2 text-[10px] text-slate-400">
        {formatNumber(directives.length)} directive occurrences.
      </p>
    </section>
  );
}

// ============================================================
// ROBOTS PERMISSION PANEL
// ============================================================

function RobotsPermissionPanel({
  decision,
}: {
  decision: RobotsDecision | null;
}) {
  if (!decision) {
    return (
      <section className="mt-6">
        <SectionHeader
          title="Robots.txt permission"
          description="Crawler access decision supplied by the robots manager."
        />

        <div className="rounded-lg border border-dashed border-slate-200 bg-slate-50 p-4">
          <p className="text-xs text-slate-500">
            No robots permission result was supplied in this technical profile.
            The permission status is unknown.
          </p>
        </div>
      </section>
    );
  }

  const decisionLabel =
    decision.decision ??
    (decision.allowed === true
      ? 'allowed'
      : decision.allowed === false
        ? 'disallowed'
        : 'unknown');

  const matchedRule =
    getRecord(decision.matched_rule);

  return (
    <section className="mt-6">
      <SectionHeader
        title="Robots.txt permission"
        description="Crawler access is distinct from page indexability. A robots.txt disallow does not itself establish a noindex directive."
      />

      <div className="rounded-xl border border-slate-200 p-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-2">
            <Globe
              size={16}
              className="text-slate-500"
            />

            <span className="text-xs font-semibold text-slate-800">
              Crawl permission
            </span>
          </div>

          <StatusBadge status={decisionLabel} />
        </div>

        <dl className="mt-3 divide-y divide-slate-100">
          <div className="grid grid-cols-1 gap-1 py-3 sm:grid-cols-[160px_1fr] sm:gap-3">
            <dt className="text-[10px] font-medium uppercase tracking-wide text-slate-400">
              Robots URL
            </dt>

            <dd className="break-all text-xs text-slate-700">
              {decision.robots_url ?? 'Not available'}
            </dd>
          </div>

          <div className="grid grid-cols-1 gap-1 py-3 sm:grid-cols-[160px_1fr] sm:gap-3">
            <dt className="text-[10px] font-medium uppercase tracking-wide text-slate-400">
              Robots HTTP status
            </dt>

            <dd className="text-xs text-slate-700">
              {decision.robots_http_status ?? 'Not available'}
            </dd>
          </div>

          <div className="grid grid-cols-1 gap-1 py-3 sm:grid-cols-[160px_1fr] sm:gap-3">
            <dt className="text-[10px] font-medium uppercase tracking-wide text-slate-400">
              User agent
            </dt>

            <dd className="text-xs text-slate-700">
              {decision.user_agent ?? 'Not available'}
            </dd>
          </div>

          <div className="grid grid-cols-1 gap-1 py-3 sm:grid-cols-[160px_1fr] sm:gap-3">
            <dt className="text-[10px] font-medium uppercase tracking-wide text-slate-400">
              Reason
            </dt>

            <dd className="break-words text-xs text-slate-700">
              {decision.reason ?? 'Not available'}
            </dd>
          </div>

          <div className="grid grid-cols-1 gap-1 py-3 sm:grid-cols-[160px_1fr] sm:gap-3">
            <dt className="text-[10px] font-medium uppercase tracking-wide text-slate-400">
              Matched rule
            </dt>

            <dd className="break-words text-xs text-slate-700">
              {matchedRule
                ? JSON.stringify(matchedRule)
                : typeof decision.matched_rule === 'string'
                  ? decision.matched_rule
                  : 'Not available'}
            </dd>
          </div>
        </dl>
      </div>
    </section>
  );
}

// ============================================================
// ANALYSIS RESULT PANEL
// ============================================================

function AnalysisResultPanel({
  result,
}: {
  result: IndexabilityResult | null;
}) {
  if (!result) {
    return (
      <section className="mt-6 rounded-xl border border-amber-200 bg-amber-50/50 p-4">
        <div className="flex items-start gap-3">
          <Info
            size={16}
            className="mt-0.5 shrink-0 text-amber-700"
          />

          <div>
            <h3 className="text-xs font-semibold text-amber-900">
              Complete indexability result unavailable
            </h3>

            <p className="mt-1 text-[11px] leading-5 text-amber-800">
              The page profile did not expose a complete IndexabilityResult.
              The stored page classification and raw extraction evidence are
              shown separately. No complete analysis result is inferred.
            </p>
          </div>
        </div>
      </section>
    );
  }

  const evidence =
    getAnalysisEvidence(result);

  return (
    <section className="mt-6">
      <SectionHeader
        title="Indexability analysis result"
        description="Structured result from the indexability analysis engine, when persisted with the page profile."
      />

      <div className="rounded-xl border border-slate-200 p-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <p className="text-xs font-semibold text-slate-800">
              Analysis classification
            </p>

            <p className="mt-1 text-[10px] text-slate-400">
              Schema version: {result.schema_version ?? 'Not available'}
            </p>
          </div>

          <StatusBadge
            status={result.indexability_status}
          />
        </div>

        <div className="mt-4 grid grid-cols-2 gap-3 sm:grid-cols-4">
          <div className="rounded-lg bg-slate-50 p-3">
            <p className="text-[10px] text-slate-500">
              Noindex
            </p>

            <p className="mt-2 text-sm font-semibold text-slate-800">
              {result.has_noindex === true
                ? 'Yes'
                : result.has_noindex === false
                  ? 'No'
                  : 'Unknown'}
            </p>
          </div>

          <div className="rounded-lg bg-slate-50 p-3">
            <p className="text-[10px] text-slate-500">
              Nofollow
            </p>

            <p className="mt-2 text-sm font-semibold text-slate-800">
              {result.has_nofollow === true
                ? 'Yes'
                : result.has_nofollow === false
                  ? 'No'
                  : 'Unknown'}
            </p>
          </div>

          <div className="rounded-lg bg-slate-50 p-3">
            <p className="text-[10px] text-slate-500">
              Robots allowed
            </p>

            <p className="mt-2 text-sm font-semibold text-slate-800">
              {result.robots_allowed === true
                ? 'Yes'
                : result.robots_allowed === false
                  ? 'No'
                  : 'Unknown'}
            </p>
          </div>

          <div className="rounded-lg bg-slate-50 p-3">
            <p className="text-[10px] text-slate-500">
              Redirect
            </p>

            <p className="mt-2 text-sm font-semibold text-slate-800">
              {result.is_redirect === true
                ? 'Yes'
                : result.is_redirect === false
                  ? 'No'
                  : 'Unknown'}
            </p>
          </div>
        </div>

        <div className="mt-4">
          <p className="text-[10px] font-semibold uppercase tracking-wide text-slate-400">
            Primary explanation
          </p>

          <p className="mt-2 text-xs leading-5 text-slate-700">
            {result.reason ||
              'No explanation was supplied.'}
          </p>
        </div>

        {result.reasons &&
          result.reasons.length > 0 && (
            <div className="mt-4">
              <p className="text-[10px] font-semibold uppercase tracking-wide text-slate-400">
                Analysis reasons
              </p>

              <ul className="mt-2 space-y-2">
                {result.reasons.map((reason, index) => (
                  <li
                    key={`${reason}-${index}`}
                    className="flex items-start gap-2 text-xs leading-5 text-slate-600"
                  >
                    <span className="mt-1.5 h-1 w-1 shrink-0 rounded-full bg-slate-400" />

                    {reason}
                  </li>
                ))}
              </ul>
            </div>
          )}

        {result.conflicts &&
          result.conflicts.length > 0 && (
            <div className="mt-4 rounded-lg border border-amber-200 bg-amber-50 p-3">
              <p className="text-xs font-semibold text-amber-900">
                Conflicting signals
              </p>

              <ul className="mt-2 space-y-2">
                {result.conflicts.map((conflict, index) => (
                  <li
                    key={`${conflict}-${index}`}
                    className="text-xs leading-5 text-amber-800"
                  >
                    {conflict}
                  </li>
                ))}
              </ul>
            </div>
          )}

        {result.warnings &&
          result.warnings.length > 0 && (
            <div className="mt-4 rounded-lg bg-slate-50 p-3">
              <p className="text-xs font-semibold text-slate-700">
                Analysis warnings
              </p>

              <ul className="mt-2 space-y-2">
                {result.warnings.map((warning, index) => (
                  <li
                    key={`${warning}-${index}`}
                    className="text-xs leading-5 text-slate-600"
                  >
                    {warning}
                  </li>
                ))}
              </ul>
            </div>
          )}

        {evidence && (
          <details className="mt-4">
            <summary className="cursor-pointer text-[11px] font-semibold text-blue-600">
              Inspect complete analysis evidence
            </summary>

            <pre className="mt-3 max-h-80 overflow-auto whitespace-pre-wrap break-words rounded-lg bg-slate-50 p-3 text-[10px] leading-5 text-slate-600">
              {JSON.stringify(
                evidence,
                null,
                2,
              )}
            </pre>
          </details>
        )}
      </div>
    </section>
  );
}

// ============================================================
// FINDING DETAILS
// ============================================================

function FindingDetails({
  findings,
}: {
  findings: FindingRecord[];
}) {
  return (
    <section className="mt-6">
      <SectionHeader
        title="Associated findings"
        description="Findings returned by the existing page-specific findings endpoint."
      />

      {findings.length === 0 ? (
        <div className="rounded-lg border border-dashed border-slate-200 bg-slate-50 p-4">
          <p className="text-xs text-slate-500">
            No associated findings were returned for this page.
            This does not independently prove that the page has no indexability problems.
          </p>
        </div>
      ) : (
        <div className="space-y-2">
          {findings.map((finding, index) => (
            <div
              key={
                finding.finding_id ??
                `${finding.rule_id}-${index}`
              }
              className="rounded-lg border border-slate-200 p-3"
            >
              <div className="flex flex-wrap items-start justify-between gap-2">
                <div className="min-w-0">
                  <p className="text-xs font-semibold text-slate-800">
                    {finding.title ??
                      finding.message ??
                      finding.rule_id ??
                      'Finding'}
                  </p>

                  {finding.description && (
                    <p className="mt-1 text-xs leading-5 text-slate-500">
                      {finding.description}
                    </p>
                  )}
                </div>

                {finding.severity && (
                  <span className="rounded-full bg-slate-100 px-2.5 py-1 text-[10px] font-semibold text-slate-600">
                    {formatLabel(finding.severity)}
                  </span>
                )}
              </div>

              <div className="mt-3 flex flex-wrap gap-2 text-[10px] text-slate-400">
                {finding.category_id && (
                  <span>
                    Category: {finding.category_id}
                  </span>
                )}

                {finding.rule_id && (
                  <span>
                    Rule: {finding.rule_id}
                  </span>
                )}

                {finding.finding_type && (
                  <span>
                    Type: {finding.finding_type}
                  </span>
                )}
              </div>

              {(finding.evidence ||
                finding.details) && (
                <details className="mt-3">
                  <summary className="cursor-pointer text-[10px] font-medium text-blue-600">
                    View finding evidence
                  </summary>

                  <pre className="mt-2 max-h-60 overflow-auto whitespace-pre-wrap break-words rounded-lg bg-slate-50 p-3 text-[10px] leading-5 text-slate-600">
                    {JSON.stringify(
                      finding.evidence ??
                      finding.details,
                      null,
                      2,
                    )}
                  </pre>
                </details>
              )}
            </div>
          ))}
        </div>
      )}
    </section>
  );
}

// ============================================================
// PAGE DETAIL PANEL
// ============================================================

function IndexabilityDetailPanel({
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

  const findingsQuery = useQuery({
    queryKey: [
      ...QUERY_KEY,
      auditId,
      'page-findings',
      page.page_id,
    ],

    queryFn: async ({ signal }) => {
      const response = await fetch(
        `/api/audits/${encodeURIComponent(auditId)}/findings/page/${encodeURIComponent(page.page_id)}`,
        {
          method: 'GET',
          headers: {
            Accept: 'application/json',
          },
          credentials: 'same-origin',
          signal,
        },
      );

      if (!response.ok) {
        throw new Error(
          `Page findings request failed with HTTP ${response.status}.`,
        );
      }

      return await response.json() as {
        items?: FindingRecord[];
        findings?: FindingRecord[];
      };
    },

    enabled: Boolean(
      auditId && page.page_id,
    ),

    staleTime: 30_000,
    retry: 1,
  });

  const profile =
    profileQuery.data?.profile ?? page;

  const sourceTechnical =
    getTechnicalExtraction(
      profile,
      'source',
    );

  const renderedTechnical =
    getTechnicalExtraction(
      profile,
      'rendered',
    );

  const sourceDirectives =
    getArray<RobotsDirective>(
      sourceTechnical?.source_html?.robots_directives,
    );

  const renderedDirectives =
    getArray<RobotsDirective>(
      renderedTechnical?.rendered_html?.robots_directives,
    );

  const httpDirectives =
    getArray<RobotsDirective>(
      sourceTechnical?.http_robots_directives,
    );

  const allDirectives = [
    ...sourceDirectives,
    ...renderedDirectives,
    ...httpDirectives,
  ];

  const result =
    getIndexabilityResult(profile);

  const evidence =
    getAnalysisEvidence(result);

  const decision =
    getRobotsDecision(sourceTechnical) ??
    getRobotsDecision(renderedTechnical);

  const hasNoindex =
    result?.has_noindex ??
    hasToken(allDirectives, 'noindex') ||
    hasToken(allDirectives, 'none');

  const hasNofollow =
    result?.has_nofollow ??
    hasToken(allDirectives, 'nofollow');

  const status =
    result?.indexability_status ??
    getPageIndexabilityStatus(profile);

  const findings =
    findingsQuery.data?.items ??
    findingsQuery.data?.findings ??
    [];

  const pageDetails = [
    {
      label: 'Page URL',
      value: getPageUrl(profile),
    },
    {
      label: 'Final URL',
      value: profile.final_url ?? 'Not available',
    },
    {
      label: 'HTTP status',
      value: profile.http_status ?? 'Not available',
    },
    {
      label: 'Content type',
      value: profile.content_type ?? 'Not available',
    },
    {
      label: 'Page type',
      value: profile.page_type ?? 'Not available',
    },
    {
      label: 'Crawl depth',
      value: profile.depth ?? 'Not available',
    },
    {
      label: 'Stored indexability',
      value: <StatusBadge status={status} />,
    },
    {
      label: 'Stored is_indexable',
      value:
        typeof profile.is_indexable === 'boolean'
          ? profile.is_indexable
            ? 'True'
            : 'False'
          : 'Unknown',
    },
    {
      label: 'Noindex observed',
      value:
        hasNoindex === true
          ? 'Yes'
          : hasNoindex === false
            ? 'No'
            : 'Unknown',
    },
    {
      label: 'Nofollow observed',
      value:
        hasNofollow === true
          ? 'Yes'
          : hasNofollow === false
            ? 'No'
            : 'Unknown',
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
        aria-labelledby="indexability-detail-title"
        className="flex h-full w-full max-w-4xl flex-col overflow-hidden bg-white shadow-2xl"
      >
        {/* HEADER */}

        <header className="flex items-start justify-between gap-3 border-b border-slate-200 p-5">
          <div className="min-w-0">
            <div className="flex items-center gap-2">
              <ShieldCheck
                size={16}
                className="text-blue-600"
              />

              <span className="text-[10px] font-semibold uppercase tracking-wide text-slate-400">
                Indexability inspection
              </span>
            </div>

            <h2
              id="indexability-detail-title"
              className="mt-2 break-all text-sm font-semibold text-slate-900"
            >
              {getPageUrl(page)}
            </h2>

            <p className="mt-1 text-[11px] text-slate-500">
              {profile.title?.trim() ||
                'Page title unavailable'}
            </p>
          </div>

          <button
            type="button"
            onClick={onClose}
            aria-label="Close indexability inspection"
            className="flex h-9 w-9 shrink-0 items-center justify-center rounded-lg text-slate-500 hover:bg-slate-100"
          >
            <X size={17} />
          </button>
        </header>

        {/* BODY */}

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

              Retrieving page profile and indexing evidence...
            </div>
          )}

          {profileQuery.isError && (
            <div className="mb-4">
              <InlineError
                title="Page profile unavailable"
                message={getErrorMessage(
                  profileQuery.error,
                )}
                onRetry={() => {
                  void profileQuery.refetch();
                }}
              />
            </div>
          )}

          {/* ANALYSIS */}

          <AnalysisResultPanel
            result={result}
          />

          {/* PAGE DETAILS */}

          <section className="mt-6">
            <SectionHeader
              title="Page information"
              description="Page properties returned by the existing page-profile API."
            />

            <dl className="rounded-xl border border-slate-200 px-4">
              {pageDetails.map((item) => (
                <div
                  key={item.label}
                  className="grid grid-cols-1 gap-1 border-b border-slate-100 py-3 sm:grid-cols-[160px_1fr] sm:gap-3"
                >
                  <dt className="text-[10px] font-medium uppercase tracking-wide text-slate-400">
                    {item.label}
                  </dt>

                  <dd className="min-w-0 break-words text-xs text-slate-700">
                    {item.value}
                  </dd>
                </div>
              ))}
            </dl>
          </section>

          {/* ROBOTS SUMMARY */}

          <section className="mt-6">
            <SectionHeader
              title="Robots directive summary"
              description="Observed directive signals from available source, rendered and HTTP extraction evidence."
            />

            <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
              <MetricCard
                label="Noindex"
                value={
                  hasNoindex === true
                    ? 'Yes'
                    : hasNoindex === false
                      ? 'No'
                      : 'Unknown'
                }
                description="Applicable noindex evidence when confirmed by the analysis result."
                icon={<ShieldAlert size={18} />}
                variant={
                  hasNoindex === true
                    ? 'red'
                    : 'blue'
                }
              />

              <MetricCard
                label="Nofollow"
                value={
                  hasNofollow === true
                    ? 'Yes'
                    : hasNofollow === false
                      ? 'No'
                      : 'Unknown'
                }
                description="Observed nofollow directive. This is not the same as noindex."
                icon={<Activity size={18} />}
                variant="amber"
              />

              <MetricCard
                label="Directive occurrences"
                value={formatNumber(
                  allDirectives.length,
                )}
                description="Source, rendered and HTTP directive records."
                icon={<FileSearch size={18} />}
              />

              <MetricCard
                label="Robots permission"
                value={
                  decision?.decision ??
                  (decision?.allowed === true
                    ? 'Allowed'
                    : decision?.allowed === false
                      ? 'Disallowed'
                      : 'Unknown')
                }
                description="Crawler permission result, when present."
                icon={<Globe size={18} />}
                variant={
                  decision?.allowed === false
                    ? 'amber'
                    : 'green'
                }
              />
            </div>
          </section>

          {/* SOURCE ROBOTS */}

          <DirectiveTable
            title="Source HTML meta robots"
            description="Meta robots declarations extracted from the original source HTML."
            directives={sourceDirectives}
          />

          {/* RENDERED ROBOTS */}

          <DirectiveTable
            title="Rendered DOM meta robots"
            description="Meta robots declarations extracted from the rendered DOM."
            directives={renderedDirectives}
          />

          {/* HTTP ROBOTS */}

          <DirectiveTable
            title="HTTP X-Robots-Tag"
            description="Robots directives extracted from HTTP response headers."
            directives={httpDirectives}
          />

          {/* ROBOTS PERMISSION */}

          <RobotsPermissionPanel
            decision={decision}
          />

          {/* FINDINGS */}

          {findingsQuery.isLoading && (
            <div
              role="status"
              className="mt-6 flex items-center gap-2 text-xs text-slate-500"
            >
              <Loader2
                size={14}
                className="animate-spin"
              />

              Loading associated findings...
            </div>
          )}

          {findingsQuery.isError && (
            <div className="mt-6">
              <InlineError
                title="Associated findings unavailable"
                message={getErrorMessage(
                  findingsQuery.error,
                )}
                onRetry={() => {
                  void findingsQuery.refetch();
                }}
              />
            </div>
          )}

          {!findingsQuery.isLoading &&
            !findingsQuery.isError && (
              <FindingDetails
                findings={findings}
              />
            )}

          {/* EXTRACTION INFORMATION */}

          <section className="mt-6 rounded-xl border border-slate-200 p-4">
            <SectionHeader
              title="Extraction information"
              description="Technical extraction availability and raw evidence."
            />

            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
              <div className="rounded-lg bg-slate-50 p-3">
                <p className="text-[10px] font-semibold uppercase tracking-wide text-slate-400">
                  Source extraction
                </p>

                <p className="mt-2 text-xs font-semibold text-slate-700">
                  {sourceTechnical
                    ? sourceTechnical.extraction_status ??
                      'Available'
                    : 'Unavailable'}
                </p>

                <p className="mt-1 text-[10px] text-slate-500">
                  HTML available:{' '}
                  {sourceTechnical?.source_html?.html_available === true
                    ? 'Yes'
                    : sourceTechnical?.source_html?.html_available === false
                      ? 'No'
                      : 'Unknown'}
                </p>
              </div>

              <div className="rounded-lg bg-slate-50 p-3">
                <p className="text-[10px] font-semibold uppercase tracking-wide text-slate-400">
                  Rendered extraction
                </p>

                <p className="mt-2 text-xs font-semibold text-slate-700">
                  {renderedTechnical
                    ? renderedTechnical.extraction_status ??
                      'Available'
                    : 'Unavailable'}
                </p>

                <p className="mt-1 text-[10px] text-slate-500">
                  HTML available:{' '}
                  {renderedTechnical?.rendered_html?.html_available === true
                    ? 'Yes'
                    : renderedTechnical?.rendered_html?.html_available === false
                      ? 'No'
                      : 'Unknown'}
                </p>
              </div>
            </div>

            {profile.diagnostics && (
              <details className="mt-4">
                <summary className="cursor-pointer text-[11px] font-semibold text-blue-600">
                  Inspect page diagnostics
                </summary>

                <pre className="mt-3 max-h-72 overflow-auto whitespace-pre-wrap break-words rounded-lg bg-slate-50 p-3 text-[10px] leading-5 text-slate-600">
                  {JSON.stringify(
                    profile.diagnostics,
                    null,
                    2,
                  )}
                </pre>
              </details>
            )}
          </section>

          {/* RAW ANALYSIS */}

          {result && (
            <section className="mt-6">
              <details className="rounded-xl border border-slate-200 p-4">
                <summary className="cursor-pointer text-xs font-semibold text-slate-700">
                  View complete indexability result JSON
                </summary>

                <pre className="mt-3 max-h-96 overflow-auto whitespace-pre-wrap break-words rounded-lg bg-slate-50 p-3 text-[10px] leading-5 text-slate-600">
                  {JSON.stringify(
                    result,
                    null,
                    2,
                  )}
                </pre>
              </details>
            </section>
          )}
        </div>

        {/* FOOTER */}

        <footer className="border-t border-slate-200 p-4">
          <button
            type="button"
            onClick={onClose}
            className="h-9 w-full rounded-lg border border-slate-200 text-xs font-semibold text-slate-700 hover:bg-slate-50"
          >
            Close indexability inspection
          </button>
        </footer>
      </aside>
    </div>
  );
}

// ============================================================
// MAIN INDEXABILITY PAGE
// ============================================================

export function IndexabilityPage() {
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
    useState<IndexabilityFilters>({
      search: '',
      pageType: '',
      httpStatus: '',
      depth: '',
    });

  const [
    indexabilityFilter,
    setIndexabilityFilter,
  ] = useState<IndexabilityFilter>('all');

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

      depth:
        filters.depth.trim() === ''
          ? undefined
          : Number(filters.depth),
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

  const invalidDepth =
    normalizedFilters.depth !== undefined &&
    (
      !Number.isInteger(
        normalizedFilters.depth,
      ) ||
      normalizedFilters.depth < 0
    );

  const invalidFilters =
    invalidHttpStatus || invalidDepth;

  // ----------------------------------------------------------
  // SERVER-SIDE PAGE LIST QUERY
  // ----------------------------------------------------------

  const pagesQuery = useQuery({
    queryKey: [
      ...QUERY_KEY,
      activeAuditId,
      {
        ...normalizedFilters,
        indexabilityFilter,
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

          depth:
            normalizedFilters.depth,

          indexable:
            indexabilityFilter === 'indexable'
              ? true
              : indexabilityFilter === 'non_indexable'
                ? false
                : undefined,

          sort_by: sortBy,
          sort_order: sortOrder,

          limit,
          offset,
        },
        signal,
      ),

    enabled: Boolean(
      activeAuditId &&
      !invalidFilters,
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
  // PAGE-LEVEL METRICS
  // ----------------------------------------------------------

  const pageMetrics = useMemo(() => {
    const indexable = pages.filter(
      (page) =>
        isIndexablePage(page) === true,
    ).length;

    const nonIndexable = pages.filter(
      (page) =>
        isIndexablePage(page) === false,
    ).length;

    const unknown = pages.filter(
      (page) =>
        isIndexablePage(page) === null,
    ).length;

    return {
      indexable,
      nonIndexable,
      unknown,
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
    (nextFilters: IndexabilityFilters) => {
      setFilters(nextFilters);
      setOffset(0);
    },
    [],
  );

  // ----------------------------------------------------------
  // INDEXABILITY FILTER
  // ----------------------------------------------------------

  const handleIndexabilityChange =
    useCallback(
      (value: IndexabilityFilter) => {
        setIndexabilityFilter(value);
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
      depth: '',
    });

    setIndexabilityFilter('all');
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
    ).length +
    (indexabilityFilter === 'all' ? 0 : 1);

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
            Indexability
          </h1>

          <p className="mt-1 text-xs text-slate-500">
            Analyze indexability, robots directives and crawler access.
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
            <ShieldCheck size={20} />
          </div>

          <div>
            <h1 className="text-2xl font-semibold tracking-tight text-slate-900">
              Indexability
            </h1>

            <p className="mt-1 text-xs text-slate-500">
              Analyze indexability, robots directives, HTTP signals and crawl permissions.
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

          Refresh indexability
        </button>
      </header>

      {/* AUDIT SELECTOR */}

      <section className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
        <SectionHeader
          title="Selected audit"
          description="Indexability evidence is retrieved from the selected audit's saved page records."
        />

        {audits.length === 0 ? (
          <EmptyState
            title="No saved audits available"
            description="Create or run an audit before inspecting page indexability."
          />
        ) : (
          <div className="grid grid-cols-1 gap-4 lg:grid-cols-[1fr_auto] lg:items-end">
            <div>
              <label
                htmlFor="indexability-audit-select"
                className="mb-2 block text-xs font-semibold text-slate-700"
              >
                Website audit
              </label>

              <select
                id="indexability-audit-select"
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
          title="No indexability data to display"
          description="Indexability evidence becomes available after pages are crawled and their technical extraction and analysis have been processed."
        />
      )}

      {/* ACTIVE AUDIT */}

      {activeAuditId && (
        <>
          {/* INVENTORY METRICS */}

          <section>
            <SectionHeader
              title="Indexability inventory"
              description="Classification counts below represent the currently displayed page of results, not the complete audit-wide totals."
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
                label="Indexable"
                value={
                  pagesQuery.isLoading &&
                  !pagesQuery.data
                    ? '...'
                    : formatNumber(
                        pageMetrics.indexable,
                      )
                }
                description="Current result pages with an explicit true indexability value."
                icon={<CheckCircle2 size={20} />}
                variant="green"
              />

              <MetricCard
                label="Non-indexable"
                value={
                  pagesQuery.isLoading &&
                  !pagesQuery.data
                    ? '...'
                    : formatNumber(
                        pageMetrics.nonIndexable,
                      )
                }
                description="Current result pages with an explicit false indexability value."
                icon={<ShieldAlert size={20} />}
                variant="red"
              />

              <MetricCard
                label="Unknown"
                value={
                  pagesQuery.isLoading &&
                  !pagesQuery.data
                    ? '...'
                    : formatNumber(
                        pageMetrics.unknown,
                      )
                }
                description="Current result pages without an explicit boolean classification."
                icon={<ShieldQuestion size={20} />}
                variant="amber"
              />
            </div>
          </section>

          {/* FILTERS */}

          <FilterBar
            filters={filters}
            indexabilityFilter={indexabilityFilter}
            onChange={handleFilterChange}
            onIndexabilityChange={
              handleIndexabilityChange
            }
            onClear={handleClearFilters}
          />

          {/* FILTER VALIDATION */}

          {invalidHttpStatus && (
            <InlineError
              title="Invalid HTTP status"
              message="HTTP status must be a whole number between 100 and 599."
            />
          )}

          {invalidDepth && (
            <InlineError
              title="Invalid crawl depth"
              message="Crawl depth must be a non-negative whole number."
            />
          )}

          {/* PAGE INVENTORY */}

          {!invalidFilters && (
            <section className="overflow-hidden rounded-xl border border-slate-200 bg-white shadow-sm">
              <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-200 p-4">
                <div>
                  <h2 className="text-sm font-semibold text-slate-900">
                    Crawled page inventory
                  </h2>

                  <p className="mt-1 text-[10px] text-slate-500">
                    Select a page to inspect its complete indexability and robots evidence.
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
                      message="Previous results remain visible. The latest API request failed."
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

          {/* IMPORTANT SEO INTERPRETATION */}

          <section className="rounded-xl border border-blue-200 bg-blue-50/50 p-4">
            <div className="flex items-start gap-3">
              <Info
                size={16}
                className="mt-0.5 shrink-0 text-blue-600"
              />

              <div>
                <h3 className="text-xs font-semibold text-blue-900">
                  Indexability interpretation
                </h3>

                <p className="mt-1 text-[11px] leading-5 text-blue-800">
                  Robots.txt disallow, noindex, nofollow,
                  HTTP redirects and HTTP error responses
                  represent different signals. A blocked
                  crawler does not necessarily mean that a
                  URL is non-indexable. The dashboard
                  preserves unknown classifications when
                  the required analysis evidence is missing.
                </p>
              </div>
            </div>
          </section>
        </>
      )}

      {/* DETAIL PANEL */}

      {selectedPage && activeAuditId && (
        <IndexabilityDetailPanel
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
            Indexability evidence is read from the local audit archive.
          </span>
        </div>

        <span className="text-[10px] text-slate-400">
          Meta robots · X-Robots-Tag · Robots.txt · HTTP status
        </span>
      </footer>
    </main>
  );
}

export default IndexabilityPage;
