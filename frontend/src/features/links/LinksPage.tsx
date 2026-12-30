
/**
 * SEO Auditor — Links Dashboard
 *
 * Phase 9: Dashboard Feature Pages
 *
 * Uses the existing backend:
 * - extraction/links.py
 * - analysis/internal_links.py
 * - api/routes/links.py
 * - storage/repositories/links.py
 * - domain/link.py
 *
 * Existing API:
 * GET /audits/{audit_id}/links
 * GET /audits/{audit_id}/links/by-source/{source_page_id}
 * GET /audits/{audit_id}/links/by-destination/{destination_page_id}
 * GET /audits/{audit_id}/links/anchors
 * GET /audits/{audit_id}/links/anchors/summary
 * GET /audits/{audit_id}/links/{link_id}
 *
 * No invented aggregate endpoint or destination crawler is used.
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
  ArrowUpRight,
  ArrowDownLeft,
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
  Link2,
  Loader2,
  RefreshCw,
  Search,
  ShieldAlert,
  ShieldCheck,
  Unlink,
  X,
} from 'lucide-react';

import {
  apiRequest,
  auditApi,
  type QueryParams,
} from '../../lib/api-client';

// ============================================================
// CONSTANTS
// ============================================================

const QUERY_KEY = ['links'] as const;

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
  500,
  1000,
] as const;

const AUDIT_LIST_LIMIT = 50;

const ALLOWED_SORT_COLUMNS = [
  'link_id',
  'source_page_id',
  'destination_page_id',
  'source_url',
  'destination_url',
  'normalized_destination_url',
  'anchor_text',
  'link_kind',
  'placement',
  'is_internal',
  'nofollow',
  'destination_status',
  'occurrence_index',
  'created_at',
] as const;

type SortColumn =
  (typeof ALLOWED_SORT_COLUMNS)[number];

type SortOrder = 'asc' | 'desc';

type LinkScopeFilter =
  | 'all'
  | 'internal'
  | 'external'
  | 'unknown';

type FollowFilter =
  | 'all'
  | 'follow'
  | 'nofollow';

type DestinationFilter =
  | 'all'
  | 'known'
  | 'unknown'
  | 'redirected'
  | 'error';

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

interface LinkRecord {
  link_id: string;
  audit_id?: string;

  occurrence?: number;
  occurrence_index?: number;

  source_page_id?: string | null;
  source_page_url?: string | null;
  source_url?: string | null;

  destination_page_id?: string | null;

  raw_href?: string | null;
  href?: string | null;

  resolved_url?: string | null;
  destination_url?: string | null;

  normalized_url?: string | null;
  normalized_destination_url?: string | null;

  destination_final_url?: string | null;

  destination_status?: number | null;
  destination_redirect_count?: number | null;
  destination_status_state?: string | null;

  source?: string | null;
  link_type?: string | null;
  link_kind?: string | null;

  scope?: string | null;
  is_internal?: boolean | null;
  is_external?: boolean | null;

  anchor_text?: string | null;
  raw_anchor_text?: string | null;
  anchor_text_length?: number | null;
  anchor_word_count?: number | null;

  empty_anchor_text?: boolean;
  missing_href?: boolean;

  aria_label?: string | null;
  title?: string | null;

  rel_tokens?: string[] | null;

  follow?: boolean;
  nofollow?: boolean;
  sponsored?: boolean;
  ugc?: boolean;

  placement?: string | null;
  placement_detail?: string | null;

  dom_path?: string | null;
  element_type?: string | null;

  hidden?: boolean;

  image_anchor?: boolean;
  image_count?: number;
  image_alt_values?: string[];
  image_alt_text?: string;
  image_alt_missing_count?: number;

  scheme?: string | null;
  fragment?: string | null;
  query_string?: string | null;

  is_fragment_only?: boolean;
  is_query_only?: boolean;
  is_absolute?: boolean;
  is_relative?: boolean;
  is_special_scheme?: boolean;
  is_crawlable_http?: boolean;
  is_navigable?: boolean;

  resolution_error?: string | null;

  duplicate?: boolean;
  duplicate_group_id?: string | null;
  duplicate_of_occurrences?: number[];

  attributes?: Record<string, unknown>;

  created_at?: string | null;
  updated_at?: string | null;

  [key: string]: unknown;
}

interface LinkListResponse {
  audit_id: string;
  items: LinkRecord[];
  total: number;
  limit: number;
  offset: number;
  has_more: boolean;
  filters?: UnknownRecord;
  sorting?: {
    sort_by?: string;
    sort_order?: string;
  };
}

interface SingleLinkResponse {
  audit_id: string;
  link: LinkRecord;
}

interface AnchorSummaryRecord {
  anchor_text?: string | null;
  text?: string | null;
  normalized_anchor_text?: string | null;

  occurrence_count?: number;
  count?: number;

  distinct_source_pages?: number;
  distinct_destinations?: number;

  source_page_ids?: string[];
  destination_urls?: string[];

  [key: string]: unknown;
}

interface AnchorSummaryResponse {
  audit_id: string;
  items: AnchorSummaryRecord[];
  total: number;
  filters?: UnknownRecord;
}

interface LinkFilters {
  search: string;
  placement: string;
  destinationStatus: string;
  follow: FollowFilter;
  scope: LinkScopeFilter;
  destination: DestinationFilter;
}

interface LinkMetrics {
  total: number;
  internal: number;
  external: number;
  unknownScope: number;
  nofollow: number;
  emptyAnchor: number;
  missingHref: number;
  imageLinks: number;
  unknownDestination: number;
  brokenObserved: number;
  redirectedObserved: number;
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

function getString(
  value: unknown,
): string | null {
  return typeof value === 'string'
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

function getSourceUrl(
  link: LinkRecord,
): string {
  return (
    link.source_page_url ??
    link.source_url ??
    'Source URL unavailable'
  );
}

function getDestinationUrl(
  link: LinkRecord,
): string {
  return (
    link.normalized_destination_url ??
    link.normalized_url ??
    link.resolved_url ??
    link.destination_url ??
    link.raw_href ??
    link.href ??
    'Destination unavailable'
  );
}

function getAnchorText(
  link: LinkRecord,
): string {
  return (
    link.anchor_text ??
    link.raw_anchor_text ??
    ''
  );
}

function getLinkScope(
  link: LinkRecord,
): 'internal' | 'external' | 'unknown' {
  if (link.is_internal === true) {
    return 'internal';
  }

  if (link.is_external === true) {
    return 'external';
  }

  const scope = link.scope?.toLowerCase();

  if (
    scope === 'internal' ||
    scope === 'external'
  ) {
    return scope;
  }

  return 'unknown';
}

function getDestinationState(
  link: LinkRecord,
): string {
  const explicit =
    link.destination_status_state?.toLowerCase();

  if (explicit) {
    return explicit;
  }

  if (typeof link.destination_status !== 'number') {
    return 'unknown';
  }

  if (
    link.destination_status >= 200 &&
    link.destination_status < 300
  ) {
    return 'known';
  }

  if (
    link.destination_status >= 300 &&
    link.destination_status < 400
  ) {
    return 'redirected';
  }

  if (link.destination_status >= 400) {
    return 'error';
  }

  return 'unknown';
}

function isBrokenDestination(
  link: LinkRecord,
): boolean {
  const state = getDestinationState(link);

  return (
    state === 'error' ||
    (
      typeof link.destination_status === 'number' &&
      link.destination_status >= 400
    )
  );
}

function getDestinationStateLabel(
  link: LinkRecord,
): string {
  const state = getDestinationState(link);

  if (state === 'known') {
    return 'Successful';
  }

  if (state === 'redirected') {
    return 'Redirect';
  }

  if (state === 'error') {
    return 'HTTP error';
  }

  if (state === 'check_failed') {
    return 'Check failed';
  }

  if (state === 'not_checked') {
    return 'Not checked';
  }

  return 'Unknown';
}

function getDestinationClasses(
  link: LinkRecord,
): string {
  const state = getDestinationState(link);

  if (state === 'known') {
    return 'bg-green-50 text-green-700 ring-green-200';
  }

  if (state === 'redirected') {
    return 'bg-amber-50 text-amber-700 ring-amber-200';
  }

  if (state === 'error') {
    return 'bg-red-50 text-red-700 ring-red-200';
  }

  return 'bg-slate-100 text-slate-600 ring-slate-200';
}

function getScopeClasses(
  scope: string,
): string {
  switch (scope) {
    case 'internal':
      return 'bg-blue-50 text-blue-700 ring-blue-200';

    case 'external':
      return 'bg-purple-50 text-purple-700 ring-purple-200';

    default:
      return 'bg-slate-100 text-slate-600 ring-slate-200';
  }
}

function normalizeTokens(
  tokens: unknown,
): string[] {
  if (!Array.isArray(tokens)) {
    return [];
  }

  return tokens
    .filter(
      (token): token is string =>
        typeof token === 'string',
    )
    .map((token) => token.toLowerCase());
}

function filterByClientEvidence(
  links: LinkRecord[],
  scope: LinkScopeFilter,
  destination: DestinationFilter,
): LinkRecord[] {
  return links.filter((link) => {
    if (
      scope !== 'all' &&
      getLinkScope(link) !== scope
    ) {
      return false;
    }

    if (destination === 'all') {
      return true;
    }

    const state = getDestinationState(link);

    if (destination === 'known') {
      return state === 'known';
    }

    if (destination === 'unknown') {
      return (
        state === 'unknown' ||
        state === 'not_checked' ||
        state === 'check_failed' ||
        state === 'not_applicable'
      );
    }

    if (destination === 'redirected') {
      return state === 'redirected';
    }

    return state === 'error';
  });
}

// ============================================================
// BADGES
// ============================================================

function ScopeBadge({
  scope,
}: {
  scope: string;
}) {
  return (
    <span
      className={[
        'inline-flex rounded-full px-2.5 py-1',
        'text-[10px] font-semibold ring-1 ring-inset',
        getScopeClasses(scope),
      ].join(' ')}
    >
      {formatLabel(scope)}
    </span>
  );
}

function DestinationBadge({
  link,
}: {
  link: LinkRecord;
}) {
  return (
    <span
      className={[
        'inline-flex items-center gap-1.5 rounded-full',
        'px-2.5 py-1 text-[10px] font-semibold',
        'ring-1 ring-inset',
        getDestinationClasses(link),
      ].join(' ')}
    >
      {isBrokenDestination(link)
        ? <AlertCircle size={12} />
        : getDestinationState(link) === 'known'
          ? <CheckCircle2 size={12} />
          : <Info size={12} />}

      {getDestinationStateLabel(link)}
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
  variant?: 'blue' | 'green' | 'amber' | 'red' | 'purple';
}) {
  const iconClasses = {
    blue: 'bg-blue-50 text-blue-600',
    green: 'bg-green-50 text-green-600',
    amber: 'bg-amber-50 text-amber-600',
    red: 'bg-red-50 text-red-600',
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
// ERROR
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
        {icon ?? <Link2 size={22} />}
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
  filters: LinkFilters;
  onChange: (filters: LinkFilters) => void;
  onClear: () => void;
}) {
  const update = (
    key: keyof LinkFilters,
    value: string,
  ) => {
    onChange({
      ...filters,
      [key]: value,
    } as LinkFilters);
  };

  const activeCount =
    Object.entries(filters).filter(
      ([key, value]) =>
        key !== 'scope' &&
        key !== 'destination' &&
        value !== '' &&
        value !== 'all',
    ).length +
    (filters.scope === 'all' ? 0 : 1) +
    (filters.destination === 'all' ? 0 : 1);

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

        {activeCount > 0 && (
          <button
            type="button"
            onClick={onClear}
            className="text-[11px] font-medium text-blue-600 hover:text-blue-800"
          >
            Clear filters
          </button>
        )}
      </div>

      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 xl:grid-cols-6">
        <div className="sm:col-span-2">
          <label
            htmlFor="links-search"
            className="mb-1.5 block text-[10px] font-semibold text-slate-500"
          >
            Search links
          </label>

          <div className="relative">
            <Search
              size={15}
              className="absolute left-3 top-1/2 -translate-y-1/2 text-slate-400"
            />

            <input
              id="links-search"
              type="search"
              maxLength={500}
              value={filters.search}
              onChange={(event) =>
                update('search', event.target.value)
              }
              placeholder="URL or anchor text..."
              className="h-10 w-full rounded-lg border border-slate-200 bg-white pl-9 pr-3 text-xs text-slate-700 outline-none placeholder:text-slate-400 focus:border-blue-400 focus:ring-2 focus:ring-blue-100"
            />
          </div>
        </div>

        <div>
          <label
            htmlFor="links-scope"
            className="mb-1.5 block text-[10px] font-semibold text-slate-500"
          >
            Link scope
          </label>

          <select
            id="links-scope"
            value={filters.scope}
            onChange={(event) =>
              update('scope', event.target.value)
            }
            className="h-10 w-full rounded-lg border border-slate-200 bg-white px-3 text-xs text-slate-700 outline-none focus:border-blue-400"
          >
            <option value="all">All scopes</option>
            <option value="internal">Internal</option>
            <option value="external">External</option>
            <option value="unknown">Unknown</option>
          </select>
        </div>

        <div>
          <label
            htmlFor="links-placement"
            className="mb-1.5 block text-[10px] font-semibold text-slate-500"
          >
            Placement
          </label>

          <select
            id="links-placement"
            value={filters.placement}
            onChange={(event) =>
              update('placement', event.target.value)
            }
            className="h-10 w-full rounded-lg border border-slate-200 bg-white px-3 text-xs text-slate-700 outline-none focus:border-blue-400"
          >
            <option value="">All placements</option>
            <option value="header">Header</option>
            <option value="navigation">Navigation</option>
            <option value="main">Main content</option>
            <option value="footer">Footer</option>
            <option value="sidebar">Sidebar</option>
            <option value="breadcrumb">Breadcrumb</option>
            <option value="other">Other</option>
          </select>
        </div>

        <div>
          <label
            htmlFor="links-follow"
            className="mb-1.5 block text-[10px] font-semibold text-slate-500"
          >
            Follow attribute
          </label>

          <select
            id="links-follow"
            value={filters.follow}
            onChange={(event) =>
              update('follow', event.target.value)
            }
            className="h-10 w-full rounded-lg border border-slate-200 bg-white px-3 text-xs text-slate-700 outline-none focus:border-blue-400"
          >
            <option value="all">All links</option>
            <option value="follow">Follow</option>
            <option value="nofollow">Nofollow</option>
          </select>
        </div>

        <div>
          <label
            htmlFor="links-destination"
            className="mb-1.5 block text-[10px] font-semibold text-slate-500"
          >
            Destination evidence
          </label>

          <select
            id="links-destination"
            value={filters.destination}
            onChange={(event) =>
              update('destination', event.target.value)
            }
            className="h-10 w-full rounded-lg border border-slate-200 bg-white px-3 text-xs text-slate-700 outline-none focus:border-blue-400"
          >
            <option value="all">All states</option>
            <option value="known">Successful</option>
            <option value="redirected">Redirected</option>
            <option value="error">HTTP error</option>
            <option value="unknown">Unknown / unchecked</option>
          </select>
        </div>

        <div>
          <label
            htmlFor="links-destination-status"
            className="mb-1.5 block text-[10px] font-semibold text-slate-500"
          >
            HTTP status
          </label>

          <select
            id="links-destination-status"
            value={filters.destinationStatus}
            onChange={(event) =>
              update(
                'destinationStatus',
                event.target.value,
              )
            }
            className="h-10 w-full rounded-lg border border-slate-200 bg-white px-3 text-xs text-slate-700 outline-none focus:border-blue-400"
          >
            <option value="">Any status</option>
            <option value="200">200</option>
            <option value="301">301</option>
            <option value="302">302</option>
            <option value="307">307</option>
            <option value="308">308</option>
            <option value="400">400</option>
            <option value="401">401</option>
            <option value="403">403</option>
            <option value="404">404</option>
            <option value="410">410</option>
            <option value="429">429</option>
            <option value="500">500</option>
            <option value="502">502</option>
            <option value="503">503</option>
          </select>
        </div>
      </div>

      <p className="mt-3 text-[10px] text-slate-400">
        Search, placement, HTTP status and nofollow use backend filters.
        Scope and destination evidence are filtered against the returned page.
      </p>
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
// LINK INVENTORY TABLE
// ============================================================

function LinkInventoryTable({
  links,
  loading,
  selectedLinkId,
  sortBy,
  sortOrder,
  onSort,
  onSelect,
}: {
  links: LinkRecord[];
  loading: boolean;
  selectedLinkId: string;
  sortBy: SortColumn;
  sortOrder: SortOrder;
  onSort: (column: SortColumn) => void;
  onSelect: (link: LinkRecord) => void;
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

  if (links.length === 0) {
    return (
      <EmptyState
        title="No matching links"
        description="No link occurrences match the current filters. Try clearing some filters or changing your search."
      />
    );
  }

  return (
    <div className="overflow-x-auto">
      <table className="w-full min-w-[1150px] border-collapse text-left">
        <thead>
          <tr className="border-b border-slate-200 bg-slate-50/80">
            <th className="px-4 py-3">
              <SortHeader
                label="Destination"
                column="normalized_destination_url"
                activeColumn={sortBy}
                sortOrder={sortOrder}
                onSort={onSort}
              />
            </th>

            <th className="px-4 py-3">
              <SortHeader
                label="Anchor text"
                column="anchor_text"
                activeColumn={sortBy}
                sortOrder={sortOrder}
                onSort={onSort}
              />
            </th>

            <th className="px-4 py-3">
              Scope
            </th>

            <th className="px-4 py-3">
              <SortHeader
                label="Placement"
                column="placement"
                activeColumn={sortBy}
                sortOrder={sortOrder}
                onSort={onSort}
              />
            </th>

            <th className="px-4 py-3">
              Follow
            </th>

            <th className="px-4 py-3">
              <SortHeader
                label="HTTP status"
                column="destination_status"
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
          {links.map((link) => {
            const scope = getLinkScope(link);
            const anchor = getAnchorText(link);

            return (
              <tr
                key={link.link_id}
                className={[
                  'transition-colors hover:bg-slate-50',
                  selectedLinkId === link.link_id
                    ? 'bg-blue-50/60'
                    : '',
                ].join(' ')}
              >
                <td className="max-w-[300px] px-4 py-3">
                  <button
                    type="button"
                    onClick={() => onSelect(link)}
                    title={getDestinationUrl(link)}
                    className="block max-w-full truncate text-left text-xs font-semibold text-blue-700 hover:underline"
                  >
                    {getDestinationUrl(link)}
                  </button>

                  <p
                    className="mt-1 truncate text-[10px] text-slate-400"
                    title={getSourceUrl(link)}
                  >
                    From: {getSourceUrl(link)}
                  </p>
                </td>

                <td className="max-w-[190px] px-4 py-3">
                  <p
                    className="truncate text-xs text-slate-700"
                    title={anchor}
                  >
                    {anchor.trim() ||
                      (
                        link.image_anchor
                          ? 'Image link'
                          : 'Empty anchor'
                      )}
                  </p>

                  <p className="mt-1 text-[10px] text-slate-400">
                    {link.anchor_word_count ?? 0} words
                  </p>
                </td>

                <td className="px-4 py-3">
                  <ScopeBadge scope={scope} />
                </td>

                <td className="px-4 py-3 text-xs text-slate-600">
                  {link.placement
                    ? formatLabel(link.placement)
                    : 'Unknown'}
                </td>

                <td className="px-4 py-3">
                  {link.nofollow ? (
                    <span className="text-[10px] font-semibold text-amber-700">
                      Nofollow
                    </span>
                  ) : link.follow === true ? (
                    <span className="text-[10px] font-semibold text-green-700">
                      Follow
                    </span>
                  ) : (
                    <span className="text-[10px] text-slate-400">
                      Unknown
                    </span>
                  )}

                  {(link.sponsored || link.ugc) && (
                    <p className="mt-1 text-[9px] text-slate-400">
                      {[
                        link.sponsored ? 'Sponsored' : '',
                        link.ugc ? 'UGC' : '',
                      ].filter(Boolean).join(' · ')}
                    </p>
                  )}
                </td>

                <td className="px-4 py-3">
                  <DestinationBadge link={link} />

                  {link.destination_status != null && (
                    <p className="mt-1 text-[9px] text-slate-400">
                      HTTP {link.destination_status}
                    </p>
                  )}
                </td>

                <td className="px-4 py-3">
                  <button
                    type="button"
                    onClick={() => onSelect(link)}
                    aria-label={`Inspect link ${link.link_id}`}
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
          link occurrences
        </p>

        <div className="flex items-center gap-2">
          <label
            htmlFor="links-page-size"
            className="text-[10px] text-slate-500"
          >
            Per page
          </label>

          <select
            id="links-page-size"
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
// ANCHOR SUMMARY TABLE
// ============================================================

function AnchorSummaryTable({
  items,
  loading,
}: {
  items: AnchorSummaryRecord[];
  loading: boolean;
}) {
  if (loading) {
    return (
      <div className="space-y-2">
        {[1, 2, 3].map((item) => (
          <div
            key={item}
            className="h-10 animate-pulse rounded-lg bg-slate-100"
          />
        ))}
      </div>
    );
  }

  if (items.length === 0) {
    return (
      <EmptyState
        title="No anchor summary available"
        description="No grouped anchor-text observations were returned by the backend."
      />
    );
  }

  return (
    <div className="overflow-x-auto rounded-lg border border-slate-200">
      <table className="w-full min-w-[600px] text-left">
        <thead>
          <tr className="border-b border-slate-200 bg-slate-50">
            <th className="px-3 py-3 text-[10px] font-semibold uppercase tracking-wide text-slate-500">
              Anchor text
            </th>

            <th className="px-3 py-3 text-[10px] font-semibold uppercase tracking-wide text-slate-500">
              Occurrences
            </th>

            <th className="px-3 py-3 text-[10px] font-semibold uppercase tracking-wide text-slate-500">
              Source pages
            </th>

            <th className="px-3 py-3 text-[10px] font-semibold uppercase tracking-wide text-slate-500">
              Destinations
            </th>
          </tr>
        </thead>

        <tbody className="divide-y divide-slate-100">
          {items.map((item, index) => {
            const anchor =
              item.anchor_text ??
              item.normalized_anchor_text ??
              item.text ??
              '';

            return (
              <tr
                key={`${anchor}-${index}`}
                className="hover:bg-slate-50"
              >
                <td className="max-w-[320px] px-3 py-3">
                  <p className="truncate text-xs text-slate-700">
                    {anchor || 'Empty anchor'}
                  </p>
                </td>

                <td className="px-3 py-3 text-xs font-semibold tabular-nums text-slate-700">
                  {formatNumber(
                    item.occurrence_count ??
                    item.count,
                  )}
                </td>

                <td className="px-3 py-3 text-xs tabular-nums text-slate-600">
                  {formatNumber(
                    item.distinct_source_pages,
                  )}
                </td>

                <td className="px-3 py-3 text-xs tabular-nums text-slate-600">
                  {formatNumber(
                    item.distinct_destinations,
                  )}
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
// LINK DETAIL ROW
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
// DETAIL PANEL
// ============================================================

function LinkDetailPanel({
  auditId,
  link,
  onClose,
}: {
  auditId: string;
  link: LinkRecord;
  onClose: () => void;
}) {
  const linkQuery = useQuery({
    queryKey: [
      ...QUERY_KEY,
      auditId,
      'detail',
      link.link_id,
    ],

    queryFn: ({ signal }) =>
      apiRequest<SingleLinkResponse>(
        `/audits/${encodeURIComponent(auditId)}/links/${encodeURIComponent(link.link_id)}`,
        {
          method: 'GET',
          signal,
        },
      ),

    enabled: Boolean(
      auditId && link.link_id,
    ),

    staleTime: 30_000,
  });

  const outboundQuery = useQuery({
    queryKey: [
      ...QUERY_KEY,
      auditId,
      'outbound',
      link.source_page_id,
    ],

    queryFn: ({ signal }) =>
      apiRequest<LinkListResponse>(
        `/audits/${encodeURIComponent(auditId)}/links/by-source/${encodeURIComponent(link.source_page_id!)}`,
        {
          method: 'GET',
          query: {
            limit: 100,
            offset: 0,
          },
          signal,
        },
      ),

    enabled: Boolean(
      auditId && link.source_page_id,
    ),

    staleTime: 30_000,
  });

  const inboundQuery = useQuery({
    queryKey: [
      ...QUERY_KEY,
      auditId,
      'inbound',
      link.destination_page_id,
    ],

    queryFn: ({ signal }) =>
      apiRequest<LinkListResponse>(
        `/audits/${encodeURIComponent(auditId)}/links/by-destination/${encodeURIComponent(link.destination_page_id!)}`,
        {
          method: 'GET',
          query: {
            limit: 100,
            offset: 0,
          },
          signal,
        },
      ),

    enabled: Boolean(
      auditId && link.destination_page_id,
    ),

    staleTime: 30_000,
  });

  const record =
    linkQuery.data?.link ?? link;

  const relTokens =
    normalizeTokens(record.rel_tokens);

  const attributes =
    getRecord(record.attributes);

  const outboundLinks =
    outboundQuery.data?.items ?? [];

  const inboundLinks =
    inboundQuery.data?.items ?? [];

  const destinationStatus =
    record.destination_status;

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
        aria-labelledby="link-detail-title"
        className="flex h-full w-full max-w-3xl flex-col overflow-hidden bg-white shadow-2xl"
      >
        {/* HEADER */}

        <header className="flex items-start justify-between gap-3 border-b border-slate-200 p-5">
          <div className="min-w-0">
            <div className="flex items-center gap-2">
              <Link2
                size={16}
                className="text-blue-600"
              />

              <span className="text-[10px] font-semibold uppercase tracking-wide text-slate-400">
                Individual link occurrence
              </span>
            </div>

            <h2
              id="link-detail-title"
              className="mt-2 break-all text-sm font-semibold text-slate-900"
            >
              {getDestinationUrl(record)}
            </h2>

            <p className="mt-1 text-[11px] text-slate-500">
              Link ID: {record.link_id}
            </p>
          </div>

          <button
            type="button"
            onClick={onClose}
            aria-label="Close link inspection"
            className="flex h-9 w-9 shrink-0 items-center justify-center rounded-lg text-slate-500 hover:bg-slate-100"
          >
            <X size={17} />
          </button>
        </header>

        {/* BODY */}

        <div className="min-h-0 flex-1 overflow-y-auto p-5">
          {linkQuery.isLoading && (
            <div
              role="status"
              className="mb-4 flex items-center gap-2 rounded-lg bg-blue-50 p-3 text-xs text-blue-700"
            >
              <Loader2
                size={14}
                className="animate-spin"
              />

              Loading complete link record...
            </div>
          )}

          {linkQuery.isError && (
            <div className="mb-4">
              <InlineError
                title="Complete link record unavailable"
                message={getErrorMessage(
                  linkQuery.error,
                )}
                onRetry={() => {
                  void linkQuery.refetch();
                }}
              />
            </div>
          )}

          {/* SUMMARY */}

          <section>
            <SectionHeader
              title="Link classification"
              description="Classification based on the persisted link occurrence."
            />

            <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
              <div className="rounded-lg bg-slate-50 p-3">
                <p className="text-[10px] text-slate-500">
                  Scope
                </p>

                <div className="mt-2">
                  <ScopeBadge
                    scope={getLinkScope(record)}
                  />
                </div>
              </div>

              <div className="rounded-lg bg-slate-50 p-3">
                <p className="text-[10px] text-slate-500">
                  Follow
                </p>

                <p className="mt-2 text-sm font-semibold text-slate-800">
                  {record.nofollow
                    ? 'Nofollow'
                    : record.follow === true
                      ? 'Follow'
                      : 'Unknown'}
                </p>
              </div>

              <div className="rounded-lg bg-slate-50 p-3">
                <p className="text-[10px] text-slate-500">
                  Anchor words
                </p>

                <p className="mt-2 text-sm font-semibold text-slate-800">
                  {record.anchor_word_count ?? 0}
                </p>
              </div>

              <div className="rounded-lg bg-slate-50 p-3">
                <p className="text-[10px] text-slate-500">
                  HTTP status
                </p>

                <p className="mt-2 text-sm font-semibold text-slate-800">
                  {destinationStatus ?? 'Unknown'}
                </p>
              </div>
            </div>
          </section>

          {/* DESTINATION */}

          <section className="mt-6">
            <SectionHeader
              title="Destination information"
            />

            <dl className="rounded-xl border border-slate-200 px-4">
              <DetailRow
                label="Raw href"
                value={record.raw_href ?? record.href ?? 'Not available'}
              />

              <DetailRow
                label="Resolved URL"
                value={record.resolved_url ?? record.destination_url ?? 'Not available'}
              />

              <DetailRow
                label="Normalized URL"
                value={record.normalized_url ?? record.normalized_destination_url ?? 'Not available'}
              />

              <DetailRow
                label="Final destination URL"
                value={record.destination_final_url ?? 'Not available'}
              />

              <DetailRow
                label="HTTP status"
                value={destinationStatus ?? 'Not checked'}
              />

              <DetailRow
                label="Destination state"
                value={<DestinationBadge link={record} />}
              />

              <DetailRow
                label="Redirect count"
                value={record.destination_redirect_count ?? 'Not available'}
              />

              <DetailRow
                label="Resolution error"
                value={record.resolution_error ?? 'None recorded'}
              />
            </dl>
          </section>

          {/* SOURCE */}

          <section className="mt-6">
            <SectionHeader
              title="Source information"
            />

            <dl className="rounded-xl border border-slate-200 px-4">
              <DetailRow
                label="Source URL"
                value={getSourceUrl(record)}
              />

              <DetailRow
                label="Source page ID"
                value={record.source_page_id ?? 'Not available'}
              />

              <DetailRow
                label="Destination page ID"
                value={record.destination_page_id ?? 'Not matched to a known page'}
              />

              <DetailRow
                label="Source HTML"
                value={record.source ?? 'Unknown'}
              />

              <DetailRow
                label="DOM path"
                value={record.dom_path ?? 'Not available'}
              />

              <DetailRow
                label="Element type"
                value={record.element_type ?? 'Unknown'}
              />

              <DetailRow
                label="Placement"
                value={record.placement_detail ?? record.placement ?? 'Unknown'}
              />

              <DetailRow
                label="Hidden"
                value={
                  typeof record.hidden === 'boolean'
                    ? record.hidden ? 'Yes' : 'No'
                    : 'Unknown'
                }
              />
            </dl>
          </section>

          {/* ANCHOR */}

          <section className="mt-6">
            <SectionHeader
              title="Anchor text"
            />

            <dl className="rounded-xl border border-slate-200 px-4">
              <DetailRow
                label="Raw anchor text"
                value={record.raw_anchor_text ?? 'Not available'}
              />

              <DetailRow
                label="Normalized anchor text"
                value={
                  record.anchor_text?.trim() ||
                  'Empty anchor text'
                }
              />

              <DetailRow
                label="Anchor length"
                value={record.anchor_text_length ?? 'Not available'}
              />

              <DetailRow
                label="Word count"
                value={record.anchor_word_count ?? 'Not available'}
              />

              <DetailRow
                label="ARIA label"
                value={record.aria_label ?? 'Not available'}
              />

              <DetailRow
                label="Title attribute"
                value={record.title ?? 'Not available'}
              />

              <DetailRow
                label="Missing href"
                value={
                  typeof record.missing_href === 'boolean'
                    ? record.missing_href ? 'Yes' : 'No'
                    : 'Unknown'
                }
              />

              <DetailRow
                label="Empty anchor"
                value={
                  typeof record.empty_anchor_text === 'boolean'
                    ? record.empty_anchor_text ? 'Yes' : 'No'
                    : 'Unknown'
                }
              />
            </dl>
          </section>

          {/* ATTRIBUTES */}

          <section className="mt-6">
            <SectionHeader
              title="Link attributes"
            />

            <dl className="rounded-xl border border-slate-200 px-4">
              <DetailRow
                label="rel tokens"
                value={
                  relTokens.length > 0
                    ? relTokens.join(', ')
                    : 'No rel tokens recorded'
                }
              />

              <DetailRow
                label="Nofollow"
                value={record.nofollow ? 'Yes' : 'No'}
              />

              <DetailRow
                label="Sponsored"
                value={record.sponsored ? 'Yes' : 'No'}
              />

              <DetailRow
                label="UGC"
                value={record.ugc ? 'Yes' : 'No'}
              />

              <DetailRow
                label="Target"
                value={record.target ?? 'Not available'}
              />

              <DetailRow
                label="Attributes"
                value={
                  attributes
                    ? (
                      <pre className="max-h-48 overflow-auto whitespace-pre-wrap break-words text-[10px] leading-5">
                        {JSON.stringify(attributes, null, 2)}
                      </pre>
                    )
                    : 'No additional attributes recorded'
                }
              />
            </dl>
          </section>

          {/* IMAGE LINK */}

          {record.image_anchor && (
            <section className="mt-6">
              <SectionHeader
                title="Image link information"
              />

              <dl className="rounded-xl border border-slate-200 px-4">
                <DetailRow
                  label="Image count"
                  value={record.image_count ?? 0}
                />

                <DetailRow
                  label="Image alt text"
                  value={record.image_alt_text || 'Missing / unavailable'}
                />

                <DetailRow
                  label="Missing alt count"
                  value={record.image_alt_missing_count ?? 'Unknown'}
                />

                <DetailRow
                  label="Alt values"
                  value={
                    record.image_alt_values?.join(', ') ||
                    'Not available'
                  }
                />
              </dl>
            </section>
          )}

          {/* DUPLICATE */}

          <section className="mt-6">
            <SectionHeader
              title="Duplicate occurrence information"
            />

            <dl className="rounded-xl border border-slate-200 px-4">
              <DetailRow
                label="Duplicate"
                value={
                  typeof record.duplicate === 'boolean'
                    ? record.duplicate ? 'Yes' : 'No'
                    : 'Unknown'
                }
              />

              <DetailRow
                label="Duplicate group"
                value={record.duplicate_group_id ?? 'Not assigned'}
              />

              <DetailRow
                label="Duplicate occurrences"
                value={
                  record.duplicate_of_occurrences?.join(', ') ||
                  'None recorded'
                }
              />
            </dl>
          </section>

          {/* OUTBOUND LINKS */}

          <section className="mt-6">
            <SectionHeader
              title="Source page outbound links"
              description="Other persisted link occurrences originating from this source page."
            />

            {outboundQuery.isLoading && (
              <p className="text-xs text-slate-400">
                Loading outbound links...
              </p>
            )}

            {outboundQuery.isError && (
              <InlineError
                title="Outbound links unavailable"
                message={getErrorMessage(outboundQuery.error)}
                onRetry={() => {
                  void outboundQuery.refetch();
                }}
              />
            )}

            {!outboundQuery.isLoading &&
              !outboundQuery.isError && (
                <div className="rounded-lg border border-slate-200 p-3">
                  <p className="text-xs text-slate-700">
                    {formatNumber(
                      outboundQuery.data?.total ?? 0,
                    )}{' '}
                    outbound link occurrences
                  </p>

                  <p className="mt-1 text-[10px] text-slate-400">
                    Showing up to 100 records in this inspection.
                  </p>

                  {outboundLinks.slice(0, 5).map((item) => (
                    <p
                      key={item.link_id}
                      className="mt-2 truncate text-[10px] text-blue-700"
                    >
                      {getDestinationUrl(item)}
                    </p>
                  ))}
                </div>
              )}
          </section>

          {/* INBOUND LINKS */}

          {record.destination_page_id && (
            <section className="mt-6">
              <SectionHeader
                title="Destination page inbound links"
                description="Other persisted occurrences targeting this known destination page."
              />

              {inboundQuery.isLoading && (
                <p className="text-xs text-slate-400">
                  Loading inbound links...
                </p>
              )}

              {inboundQuery.isError && (
                <InlineError
                  title="Inbound links unavailable"
                  message={getErrorMessage(inboundQuery.error)}
                  onRetry={() => {
                    void inboundQuery.refetch();
                  }}
                />
              )}

              {!inboundQuery.isLoading &&
                !inboundQuery.isError && (
                  <div className="rounded-lg border border-slate-200 p-3">
                    <p className="text-xs text-slate-700">
                      {formatNumber(
                        inboundQuery.data?.total ?? 0,
                      )}{' '}
                      inbound link occurrences
                    </p>

                    {inboundLinks.slice(0, 5).map((item) => (
                      <p
                        key={item.link_id}
                        className="mt-2 truncate text-[10px] text-blue-700"
                      >
                        {getSourceUrl(item)}
                      </p>
                    ))}
                  </div>
                )}
            </section>
          )}

          {/* RAW RECORD */}

          <section className="mt-6">
            <details className="rounded-xl border border-slate-200 p-4">
              <summary className="cursor-pointer text-xs font-semibold text-slate-700">
                View complete link record JSON
              </summary>

              <pre className="mt-3 max-h-96 overflow-auto whitespace-pre-wrap break-words rounded-lg bg-slate-50 p-3 text-[10px] leading-5 text-slate-600">
                {JSON.stringify(record, null, 2)}
              </pre>
            </details>
          </section>
        </div>

        {/* FOOTER */}

        <footer className="border-t border-slate-200 p-4">
          <button
            type="button"
            onClick={onClose}
            className="h-9 w-full rounded-lg border border-slate-200 text-xs font-semibold text-slate-700 hover:bg-slate-50"
          >
            Close link inspection
          </button>
        </footer>
      </aside>
    </div>
  );
}

// ============================================================
// MAIN LINKS PAGE
// ============================================================

export function LinksPage() {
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
    useState<LinkFilters>({
      search: '',
      placement: '',
      destinationStatus: '',
      follow: 'all',
      scope: 'all',
      destination: 'all',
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
    useState<SortColumn>('occurrence_index');

  const [sortOrder, setSortOrder] =
    useState<SortOrder>('asc');

  // ----------------------------------------------------------
  // SELECTED LINK
  // ----------------------------------------------------------

  const [selectedLink, setSelectedLink] =
    useState<LinkRecord | null>(null);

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
      setSelectedLink(null);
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
        setSelectedLink(null);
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

  const audits =
    auditsQuery.data?.items ?? [];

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
  // NORMALIZED SERVER FILTERS
  // ----------------------------------------------------------

  const normalizedSearch =
    filters.search.trim();

  const normalizedPlacement =
    filters.placement.trim();

  const normalizedStatus =
    filters.destinationStatus.trim() === ''
      ? undefined
      : Number(filters.destinationStatus);

  const invalidStatus =
    normalizedStatus !== undefined &&
    (
      !Number.isInteger(normalizedStatus) ||
      normalizedStatus < 100 ||
      normalizedStatus > 599
    );

  const serverQuery = useMemo(
    (): QueryParams => ({
      search: normalizedSearch || undefined,

      placement:
        normalizedPlacement || undefined,

      destination_status:
        normalizedStatus,

      nofollow:
        filters.follow === 'nofollow'
          ? true
          : filters.follow === 'follow'
            ? false
            : undefined,

      sort_by: sortBy,
      sort_order: sortOrder,

      limit,
      offset,
    }),
    [
      normalizedSearch,
      normalizedPlacement,
      normalizedStatus,
      filters.follow,
      sortBy,
      sortOrder,
      limit,
      offset,
    ],
  );

  // ----------------------------------------------------------
  // LINKS QUERY
  // ----------------------------------------------------------

  const linksQuery = useQuery({
    queryKey: [
      ...QUERY_KEY,
      activeAuditId,
      serverQuery,
    ],

    queryFn: ({ signal }) =>
      apiRequest<LinkListResponse>(
        `/audits/${encodeURIComponent(activeAuditId)}/links`,
        {
          method: 'GET',
          query: serverQuery,
          signal,
        },
      ),

    enabled: Boolean(
      activeAuditId && !invalidStatus,
    ),

    staleTime: 10_000,

    placeholderData: (previousData) =>
      previousData,
  });

  const serverLinks =
    linksQuery.data?.items ?? [];

  // ----------------------------------------------------------
  // CLIENT EVIDENCE FILTERS
  // ----------------------------------------------------------

  const displayedLinks = useMemo(
    () =>
      filterByClientEvidence(
        serverLinks,
        filters.scope,
        filters.destination,
      ),
    [
      serverLinks,
      filters.scope,
      filters.destination,
    ],
  );

  // ----------------------------------------------------------
  // PAGE METRICS
  // ----------------------------------------------------------

  const metrics = useMemo((): LinkMetrics => {
    const current = displayedLinks;

    return {
      total: current.length,

      internal: current.filter(
        (link) =>
          getLinkScope(link) === 'internal',
      ).length,

      external: current.filter(
        (link) =>
          getLinkScope(link) === 'external',
      ).length,

      unknownScope: current.filter(
        (link) =>
          getLinkScope(link) === 'unknown',
      ).length,

      nofollow: current.filter(
        (link) => link.nofollow === true,
      ).length,

      emptyAnchor: current.filter(
        (link) =>
          link.empty_anchor_text === true ||
          (
            !getAnchorText(link).trim() &&
            link.image_anchor !== true
          ),
      ).length,

      missingHref: current.filter(
        (link) =>
          link.missing_href === true,
      ).length,

      imageLinks: current.filter(
        (link) =>
          link.image_anchor === true,
      ).length,

      unknownDestination: current.filter(
        (link) => {
          const state =
            getDestinationState(link);

          return (
            state === 'unknown' ||
            state === 'not_checked' ||
            state === 'check_failed'
          );
        },
      ).length,

      brokenObserved: current.filter(
        isBrokenDestination,
      ).length,

      redirectedObserved: current.filter(
        (link) =>
          getDestinationState(link) === 'redirected',
      ).length,
    };
  }, [displayedLinks]);

  // ----------------------------------------------------------
  // ANCHOR SUMMARY QUERY
  // ----------------------------------------------------------

  const anchorSummaryQuery = useQuery({
    queryKey: [
      ...QUERY_KEY,
      activeAuditId,
      'anchor-summary',
    ],

    queryFn: ({ signal }) =>
      apiRequest<AnchorSummaryResponse>(
        `/audits/${encodeURIComponent(activeAuditId)}/links/anchors/summary`,
        {
          method: 'GET',
          signal,
        },
      ),

    enabled: Boolean(activeAuditId),

    staleTime: 30_000,
  });

  const anchorSummary =
    anchorSummaryQuery.data?.items ?? [];

  // ----------------------------------------------------------
  // AUDIT SELECTION
  // ----------------------------------------------------------

  const handleAuditChange = useCallback(
    (auditId: string) => {
      setSelectedAuditId(auditId);
      setOffset(0);
      setSelectedLink(null);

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
    (nextFilters: LinkFilters) => {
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
      placement: '',
      destinationStatus: '',
      follow: 'all',
      scope: 'all',
      destination: 'all',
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
    (normalizedSearch ? 1 : 0) +
    (normalizedPlacement ? 1 : 0) +
    (normalizedStatus !== undefined ? 1 : 0) +
    (filters.follow === 'all' ? 0 : 1) +
    (filters.scope === 'all' ? 0 : 1) +
    (filters.destination === 'all' ? 0 : 1);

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
            Links
          </h1>

          <p className="mt-1 text-xs text-slate-500">
            Explore internal links, external links and anchor-text relationships.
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
              Links
            </h1>

            <p className="mt-1 text-xs text-slate-500">
              Explore internal links, external links, anchor text and link relationships.
            </p>
          </div>
        </div>

        <button
          type="button"
          onClick={handleRefresh}
          disabled={
            !activeAuditId ||
            linksQuery.isFetching
          }
          className="inline-flex h-9 items-center justify-center gap-2 rounded-lg border border-slate-200 bg-white px-3 text-xs font-medium text-slate-600 hover:bg-slate-50 disabled:cursor-not-allowed disabled:opacity-50"
        >
          <RefreshCw
            size={14}
            className={
              linksQuery.isFetching
                ? 'animate-spin'
                : ''
            }
          />

          Refresh links
        </button>
      </header>

      {/* AUDIT SELECTOR */}

      <section className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
        <SectionHeader
          title="Selected audit"
          description="Link observations are retrieved from the selected audit's saved SQLite records."
        />

        {audits.length === 0 ? (
          <EmptyState
            title="No saved audits available"
            description="Create or run an audit before inspecting link data."
          />
        ) : (
          <div className="grid grid-cols-1 gap-4 lg:grid-cols-[1fr_auto] lg:items-end">
            <div>
              <label
                htmlFor="links-audit-select"
                className="mb-2 block text-xs font-semibold text-slate-700"
              >
                Website audit
              </label>

              <select
                id="links-audit-select"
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
          title="No link data to display"
          description="Link records become available after pages have been crawled, extracted and saved."
        />
      )}

      {/* ACTIVE AUDIT */}

      {activeAuditId && (
        <>
          {/* METRICS */}

          <section>
            <SectionHeader
              title="Link inventory"
              description="Counts below describe the currently loaded and client-filtered page of link occurrences, not the complete audit-wide totals."
            />

            <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
              <MetricCard
                label="Matching occurrences"
                value={
                  linksQuery.isLoading &&
                  !linksQuery.data
                    ? '...'
                    : formatNumber(metrics.total)
                }
                description="Occurrences currently visible after applying filters."
                icon={<Link2 size={20} />}
              />

              <MetricCard
                label="Internal links"
                value={formatNumber(metrics.internal)}
                description="Current results classified as internal."
                icon={<ArrowDownLeft size={20} />}
                variant="green"
              />

              <MetricCard
                label="External links"
                value={formatNumber(metrics.external)}
                description="Current results classified as external."
                icon={<ArrowUpRight size={20} />}
                variant="purple"
              />

              <MetricCard
                label="Nofollow links"
                value={formatNumber(metrics.nofollow)}
                description="Current results with a persisted nofollow flag."
                icon={<ShieldAlert size={20} />}
                variant="amber"
              />

              <MetricCard
                label="Empty anchors"
                value={formatNumber(metrics.emptyAnchor)}
                description="Empty text observations in the current result set."
                icon={<Unlink size={20} />}
                variant="red"
              />

              <MetricCard
                label="Image links"
                value={formatNumber(metrics.imageLinks)}
                description="Link occurrences identified as image anchors."
                icon={<ExternalLink size={20} />}
              />

              <MetricCard
                label="Observed HTTP errors"
                value={formatNumber(metrics.brokenObserved)}
                description="Destination records with an observed HTTP error status."
                icon={<AlertCircle size={20} />}
                variant="red"
              />

              <MetricCard
                label="Unknown destination"
                value={formatNumber(metrics.unknownDestination)}
                description="Destinations without a known successful or error observation."
                icon={<Globe size={20} />}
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

          {/* STATUS VALIDATION */}

          {invalidStatus && (
            <InlineError
              title="Invalid destination HTTP status"
              message="The destination status must be a whole number between 100 and 599."
            />
          )}

          {/* LINK INVENTORY */}

          {!invalidStatus && (
            <section className="overflow-hidden rounded-xl border border-slate-200 bg-white shadow-sm">
              <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-200 p-4">
                <div>
                  <h2 className="text-sm font-semibold text-slate-900">
                    Link occurrences
                  </h2>

                  <p className="mt-1 text-[10px] text-slate-500">
                    Every link occurrence remains a separate record, including repeated destinations.
                  </p>
                </div>

                <div className="flex flex-wrap items-center gap-2">
                  {activeFilterCount > 0 && (
                    <span className="rounded-full bg-blue-50 px-2.5 py-1 text-[10px] font-semibold text-blue-700">
                      {activeFilterCount} active filters
                    </span>
                  )}

                  {linksQuery.isFetching && (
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

              {linksQuery.isError &&
                !linksQuery.data && (
                  <div className="p-4">
                    <InlineError
                      title="Unable to retrieve link records"
                      message={getErrorMessage(
                        linksQuery.error,
                      )}
                      onRetry={() => {
                        void linksQuery.refetch();
                      }}
                    />
                  </div>
                )}

              {linksQuery.isError &&
                linksQuery.data && (
                  <div className="p-4">
                    <InlineError
                      title="Link inventory refresh failed"
                      message="Previous results remain visible. The latest API request failed."
                      onRetry={() => {
                        void linksQuery.refetch();
                      }}
                    />
                  </div>
                )}

              <LinkInventoryTable
                links={displayedLinks}
                loading={
                  linksQuery.isLoading &&
                  !linksQuery.data
                }
                selectedLinkId={
                  selectedLink?.link_id ?? ''
                }
                sortBy={sortBy}
                sortOrder={sortOrder}
                onSort={handleSort}
                onSelect={setSelectedLink}
              />

              {linksQuery.data && (
                <Pagination
                  total={linksQuery.data.total}
                  limit={limit}
                  offset={offset}
                  onPageChange={setOffset}
                  onPageSizeChange={
                    handlePageSizeChange
                  }
                  disabled={linksQuery.isFetching}
                />
              )}
            </section>
          )}

          {/* ANCHOR TEXT SUMMARY */}

          <section className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
            <SectionHeader
              title="Anchor-text distribution"
              description="Grouped anchor-text statistics returned by the existing anchor summary API."
              action={
                anchorSummaryQuery.isFetching ? (
                  <span className="inline-flex items-center gap-1.5 text-[10px] text-slate-400">
                    <Loader2
                      size={12}
                      className="animate-spin"
                    />

                    Updating
                  </span>
                ) : undefined
              }
            />

            {anchorSummaryQuery.isError && (
              <InlineError
                title="Anchor summary unavailable"
                message={getErrorMessage(
                  anchorSummaryQuery.error,
                )}
                onRetry={() => {
                  void anchorSummaryQuery.refetch();
                }}
              />
            )}

            {!anchorSummaryQuery.isError && (
              <AnchorSummaryTable
                items={anchorSummary}
                loading={
                  anchorSummaryQuery.isLoading &&
                  !anchorSummaryQuery.data
                }
              />
            )}
          </section>

          {/* LINK INTERPRETATION */}

          <section className="rounded-xl border border-blue-200 bg-blue-50/50 p-4">
            <div className="flex items-start gap-3">
              <Info
                size={16}
                className="mt-0.5 shrink-0 text-blue-600"
              />

              <div>
                <h3 className="text-xs font-semibold text-blue-900">
                  Link status interpretation
                </h3>

                <p className="mt-1 text-[11px] leading-5 text-blue-800">
                  A link occurrence is not automatically a broken link.
                  Destination status is shown only when an HTTP observation
                  has been persisted. Unknown and unchecked destinations
                  remain separate from observed HTTP errors. Internal link
                  relationships and individual occurrences are also kept
                  separate so repeated anchors are not lost.
                </p>
              </div>
            </div>
          </section>
        </>
      )}

      {/* DETAIL PANEL */}

      {selectedLink && activeAuditId && (
        <LinkDetailPanel
          auditId={activeAuditId}
          link={selectedLink}
          onClose={() => setSelectedLink(null)}
        />
      )}

      {/* FOOTER */}

      <footer className="flex flex-wrap items-center justify-between gap-2 border-t border-slate-200 pt-4">
        <div className="flex items-center gap-2 text-[10px] text-slate-400">
          <ShieldCheck size={13} />

          <span>
            Link observations are read from the local audit archive.
          </span>
        </div>

        <span className="text-[10px] text-slate-400">
          Internal · External · Anchors · Relationships
        </span>
      </footer>
    </main>
  );
}

export default LinksPage;
