
/**
 * SEO Auditor - Navigation Dashboard
 *
 * File:
 * frontend/src/features/navigation/NavigationPage.tsx
 *
 * Phase 9 - Navigation feature.
 *
 * Backend integration:
 * - extraction/links.py
 * - extraction/page_data.py
 * - analysis/internal_links.py
 * - api/routes/links.py
 * - storage/repositories/links.py
 *
 * API:
 * - GET /audits
 * - GET /audits/{audit_id}/pages
 * - GET /audits/{audit_id}/links
 * - GET /audits/{audit_id}/links/by-source/{source_page_id}
 * - GET /audits/{audit_id}/links/by-destination/{destination_page_id}
 * - GET /audits/{audit_id}/links/anchors
 * - GET /audits/{audit_id}/links/anchors/summary
 *
 * Important:
 * - Individual link occurrences are preserved.
 * - Repeated destinations are not silently deduplicated.
 * - Unknown destination status is not reported as broken.
 * - Navigation graph metrics are not invented.
 */

import {
  useMemo,
  useState,
  type FormEvent,
  type ReactNode,
} from 'react';

import {
  useQuery,
} from '@tanstack/react-query';

import {
  Activity,
  AlertCircle,
  AlertTriangle,
  ArrowDownRight,
  ArrowUpRight,
  CheckCircle2,
  ChevronDown,
  ChevronLeft,
  ChevronRight,
  ExternalLink,
  FileSearch,
  Filter,
  GitBranch,
  Globe,
  Hash,
  Info,
  Link2,
  Link2Off,
  ListTree,
  MousePointerClick,
  Network,
  RefreshCw,
  Search,
  ShieldCheck,
  ShieldOff,
  Tags,
  TextSearch,
  Unlink,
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

const QUERY_KEY = [
  'navigation-dashboard',
] as const;

const DEFAULT_PAGE_SIZE = 50;

const MAX_LINK_PAGE_SIZE = 1000;

const PAGE_SIZE_OPTIONS = [
  25,
  50,
  100,
] as const;

const SORT_OPTIONS = [
  {
    value: 'occurrence_index',
    label: 'Extraction order',
  },
  {
    value: 'source_url',
    label: 'Source URL',
  },
  {
    value: 'destination_url',
    label: 'Destination URL',
  },
  {
    value: 'anchor_text',
    label: 'Anchor text',
  },
  {
    value: 'placement',
    label: 'Placement',
  },
  {
    value: 'destination_status',
    label: 'Destination status',
  },
] as const;

const PLACEMENT_OPTIONS = [
  'navigation',
  'header',
  'footer',
  'content',
  'main',
  'article',
  'section',
  'aside',
  'sidebar',
  'breadcrumb',
  'unknown',
] as const;

type ScopeFilter =
  | 'all'
  | 'internal'
  | 'external'
  | 'unknown';

type LinkView =
  | 'all'
  | 'internal'
  | 'external'
  | 'inbound'
  | 'outbound';

type NavigationTab =
  | 'overview'
  | 'links'
  | 'anchors'
  | 'placements'
  | 'attributes'
  | 'evidence';

// ============================================================
// API CONTRACTS
// ============================================================

interface AuditRecord {
  audit_id: string;
  target?: string | null;
  normalized_site?: string | null;
  status?: string | null;
  created_at?: string | null;
}

interface PageRecord {
  page_id: string;
  audit_id?: string;
  requested_url?: string | null;
  normalized_url?: string | null;
  final_url?: string | null;
  canonical_url?: string | null;
  title?: string | null;
  http_status?: number | null;
  page_type?: string | null;
  extraction_state?: string | null;
}

interface PaginatedResponse<T> {
  audit_id?: string;
  items: T[];
  total: number;
  limit: number;
  offset: number;
  has_more?: boolean;
}

interface LinkRecord {
  link_id?: string;
  occurrence?: number;
  occurrence_index?: number;

  audit_id?: string;

  source_page_id?: string | null;
  destination_page_id?: string | null;

  source_url?: string | null;
  source_page_url?: string | null;

  destination_url?: string | null;
  resolved_url?: string | null;
  normalized_url?: string | null;

  raw_href?: string | null;

  anchor_text?: string | null;
  raw_anchor_text?: string | null;
  anchor_text_length?: number | null;
  anchor_word_count?: number | null;

  title?: string | null;
  aria_label?: string | null;

  scope?: string | null;
  link_scope?: string | null;
  link_type?: string | null;
  element_type?: string | null;

  placement?: string | null;
  placement_detail?: string | null;

  source?: string | null;
  extraction_source?: string | null;

  rel?: string[] | string | null;
  rel_tokens?: string[] | string | null;

  target?: string | null;

  follow?: boolean | null;
  is_followed?: boolean | null;
  nofollow?: boolean | null;
  is_nofollow?: boolean | null;

  sponsored?: boolean | null;
  is_sponsored?: boolean | null;

  ugc?: boolean | null;
  is_ugc?: boolean | null;

  is_internal?: boolean | null;
  is_external?: boolean | null;
  is_self_link?: boolean | null;

  image_anchor?: boolean | null;
  is_image_anchor?: boolean | null;

  image_count?: number | null;
  image_alt_text?: string | null;
  image_alt_values?: string[];

  empty_anchor_text?: boolean | null;
  missing_href?: boolean | null;
  hidden?: boolean | null;

  scheme?: string | null;
  fragment?: string | null;
  query_string?: string | null;

  is_fragment_only?: boolean | null;
  is_query_only?: boolean | null;
  is_special_scheme?: boolean | null;
  is_crawlable_http?: boolean | null;
  is_navigable?: boolean | null;

  resolution_error?: string | null;

  destination_status?: number | null;
  destination_final_url?: string | null;
  destination_known?: boolean | null;

  redirected_destination?: string | null;

  dom_path?: string | null;
  attributes?: Record<string, unknown>;

  metadata?: Record<string, unknown>;

  [key: string]: unknown;
}

interface LinkListResponse
  extends PaginatedResponse<LinkRecord> {
  filters?: Record<string, unknown>;

  sorting?: {
    sort_by?: string;
    sort_order?: string;
  };
}

interface AnchorSummary {
  anchor_text?: string | null;
  normalized_anchor_text?: string | null;
  occurrence_count?: number;
  count?: number;
  source_page_count?: number;
  destination_count?: number;
  source_page_ids?: string[];
  destination_urls?: string[];
  items?: unknown[];
  [key: string]: unknown;
}

interface AnchorSummaryResponse {
  audit_id?: string;
  items: AnchorSummary[];
  total?: number;
}

interface AnchorResponse {
  audit_id?: string;
  items: LinkRecord[];
  total_returned?: number;
  total?: number;
  limit?: number;
  offset?: number;
}

interface LinkDetailResponse {
  audit_id?: string;
  link?: LinkRecord;
}

// ============================================================
// GENERAL HELPERS
// ============================================================

function isRecord(
  value: unknown,
): value is Record<string, unknown> {
  return (
    value !== null &&
    typeof value === 'object' &&
    !Array.isArray(value)
  );
}

function getText(
  value: unknown,
): string | null {
  if (
    typeof value === 'string' &&
    value.trim()
  ) {
    return value.trim();
  }

  if (
    typeof value === 'number' ||
    typeof value === 'boolean'
  ) {
    return String(value);
  }

  return null;
}

function getNumber(
  value: unknown,
): number | null {
  if (
    typeof value === 'number' &&
    Number.isFinite(value)
  ) {
    return value;
  }

  return null;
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
    typeof value !== 'number' ||
    !Number.isFinite(value)
  ) {
    return 'Unavailable';
  }

  return new Intl.NumberFormat(
    undefined,
    {
      maximumFractionDigits: 0,
    },
  ).format(value);
}

function formatLabel(
  value: unknown,
): string {
  const text = getText(value);

  if (!text) {
    return 'Unknown';
  }

  return text
    .replace(/[_-]/g, ' ')
    .replace(/\b\w/g, (character) =>
      character.toUpperCase(),
    );
}

function safeJson(
  value: unknown,
): string {
  try {
    return JSON.stringify(
      value,
      null,
      2,
    );
  } catch {
    return String(value);
  }
}

function getErrorMessage(
  error: unknown,
): string {
  return error instanceof Error
    ? error.message
    : 'An unexpected API error occurred.';
}

function getAuditLabel(
  audit: AuditRecord,
): string {
  return (
    getText(audit.target) ??
    getText(audit.normalized_site) ??
    audit.audit_id
  );
}

function getPageUrl(
  page: PageRecord,
): string {
  return (
    getText(page.final_url) ??
    getText(page.normalized_url) ??
    getText(page.requested_url) ??
    'URL unavailable'
  );
}

function normalizeScope(
  link: LinkRecord,
): ScopeFilter {
  const scope = (
    getText(link.scope) ??
    getText(link.link_scope) ??
    ''
  ).toLowerCase();

  if (
    scope === 'internal' ||
    link.is_internal === true
  ) {
    return 'internal';
  }

  if (
    scope === 'external' ||
    link.is_external === true
  ) {
    return 'external';
  }

  return 'unknown';
}

function isNofollow(
  link: LinkRecord,
): boolean {
  if (link.nofollow === true ||
      link.is_nofollow === true) {
    return true;
  }

  const rel = normalizeRel(link);

  return rel.includes('nofollow');
}

function isSponsored(
  link: LinkRecord,
): boolean {
  return (
    link.sponsored === true ||
    link.is_sponsored === true ||
    normalizeRel(link).includes('sponsored')
  );
}

function isUgc(
  link: LinkRecord,
): boolean {
  return (
    link.ugc === true ||
    link.is_ugc === true ||
    normalizeRel(link).includes('ugc')
  );
}

function normalizeRel(
  link: LinkRecord,
): string[] {
  const raw =
    link.rel_tokens ??
    link.rel;

  if (Array.isArray(raw)) {
    return raw
      .map((item) =>
        String(item).toLowerCase(),
      );
  }

  if (typeof raw === 'string') {
    return raw
      .toLowerCase()
      .split(/\s+/)
      .filter(Boolean);
  }

  return [];
}

function isImageAnchor(
  link: LinkRecord,
): boolean {
  return (
    link.image_anchor === true ||
    link.is_image_anchor === true
  );
}

function getSourceUrl(
  link: LinkRecord,
): string {
  return (
    getText(link.source_url) ??
    getText(link.source_page_url) ??
    'Source unavailable'
  );
}

function getDestinationUrl(
  link: LinkRecord,
): string {
  return (
    getText(link.destination_url) ??
    getText(link.resolved_url) ??
    getText(link.normalized_url) ??
    getText(link.raw_href) ??
    'Destination unavailable'
  );
}

function getAnchorText(
  link: LinkRecord,
): string {
  return (
    getText(link.anchor_text) ??
    getText(link.raw_anchor_text) ??
    getText(link.aria_label) ??
    ''
  );
}

function getPlacement(
  link: LinkRecord,
): string {
  return (
    getText(link.placement) ??
    'unknown'
  ).toLowerCase();
}

function getLinkSource(
  link: LinkRecord,
): string {
  return (
    getText(link.source) ??
    getText(link.extraction_source) ??
    'Unknown'
  );
}

function getLinkId(
  link: LinkRecord,
): string {
  return (
    getText(link.link_id) ??
    `${getSourceUrl(link)}-${getDestinationUrl(link)}-${link.occurrence ?? link.occurrence_index ?? 0}`
  );
}

function getDestinationStatus(
  link: LinkRecord,
): number | null {
  return getNumber(
    link.destination_status,
  );
}

function getStatusLabel(
  link: LinkRecord,
): string {
  const status = getDestinationStatus(link);

  if (status === null) {
    return 'Not checked';
  }

  if (status >= 200 && status < 300) {
    return `${status} OK`;
  }

  if (status >= 300 && status < 400) {
    return `${status} Redirect`;
  }

  if (status >= 400) {
    return `${status} Error`;
  }

  return String(status);
}

function getStatusClass(
  link: LinkRecord,
): string {
  const status = getDestinationStatus(link);

  if (status === null) {
    return 'bg-slate-100 text-slate-600';
  }

  if (status >= 200 && status < 300) {
    return 'bg-green-50 text-green-700';
  }

  if (status >= 300 && status < 400) {
    return 'bg-amber-50 text-amber-700';
  }

  if (status >= 400) {
    return 'bg-red-50 text-red-700';
  }

  return 'bg-slate-100 text-slate-600';
}

function getPageLabel(
  page: PageRecord,
): string {
  const url = getPageUrl(page);

  return page.title
    ? `${page.title} — ${url}`
    : url;
}

// ============================================================
// UI COMPONENTS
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
    <div className="flex min-h-40 flex-col items-center justify-center px-6 py-10 text-center">
      <div className="flex h-12 w-12 items-center justify-center rounded-xl bg-slate-100 text-slate-500">
        {icon ?? <Link2 size={22} />}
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

function LoadingState({
  message,
}: {
  message: string;
}) {
  return (
    <div
      role="status"
      className="flex min-h-40 items-center justify-center gap-2 text-xs text-slate-500"
    >
      <RefreshCw
        size={16}
        className="animate-spin"
      />

      {message}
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
      className="m-4 rounded-xl border border-red-200 bg-red-50 p-4"
    >
      <div className="flex items-start gap-3">
        <AlertCircle
          size={18}
          className="mt-0.5 shrink-0 text-red-600"
        />

        <div className="min-w-0 flex-1">
          <p className="text-xs font-semibold text-red-800">
            Unable to retrieve navigation information
          </p>

          <p className="mt-2 break-words text-xs leading-5 text-red-700">
            {getErrorMessage(error)}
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

function StatusBadge({
  value,
}: {
  value: unknown;
}) {
  const text = getText(value);

  const normalized = text?.toLowerCase();

  const successful = [
    'complete',
    'completed',
    'success',
    'available',
  ].includes(normalized ?? '');

  const warning = [
    'partial',
    'warning',
  ].includes(normalized ?? '');

  const className = successful
    ? 'bg-green-50 text-green-700'
    : warning
      ? 'bg-amber-50 text-amber-800'
      : 'bg-slate-100 text-slate-600';

  return (
    <span
      className={[
        'inline-flex rounded-full px-2.5 py-1',
        'text-[10px] font-semibold',
        className,
      ].join(' ')}
    >
      {formatLabel(value)}
    </span>
  );
}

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
    <article className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0">
          <p className="text-xs font-medium text-slate-500">
            {label}
          </p>

          <p className="mt-3 break-words text-2xl font-semibold tracking-tight text-slate-900">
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
    </article>
  );
}

function DataValue({
  label,
  value,
}: {
  label: string;
  value: unknown;
}) {
  return (
    <div className="min-w-0 rounded-lg bg-slate-50 p-3">
      <p className="text-[10px] font-semibold text-slate-500">
        {label}
      </p>

      <p className="mt-2 break-words text-[11px] leading-5 text-slate-800">
        {getText(value) ?? 'Unavailable'}
      </p>
    </div>
  );
}

function LinkStatusBadge({
  link,
}: {
  link: LinkRecord;
}) {
  return (
    <span
      className={[
        'inline-flex rounded-full px-2.5 py-1',
        'text-[10px] font-semibold',
        getStatusClass(link),
      ].join(' ')}
    >
      {getStatusLabel(link)}
    </span>
  );
}

function ScopeBadge({
  scope,
}: {
  scope: ScopeFilter;
}) {
  const className =
    scope === 'internal'
      ? 'bg-green-50 text-green-700'
      : scope === 'external'
        ? 'bg-blue-50 text-blue-700'
        : 'bg-slate-100 text-slate-600';

  return (
    <span
      className={[
        'inline-flex rounded-full px-2.5 py-1',
        'text-[10px] font-semibold capitalize',
        className,
      ].join(' ')}
    >
      {scope}
    </span>
  );
}

// ============================================================
// LINK DETAIL CARD
// ============================================================

function LinkDetailCard({
  link,
  onSelect,
}: {
  link: LinkRecord;
  onSelect: (link: LinkRecord) => void;
}) {
  const scope = normalizeScope(link);

  const anchor = getAnchorText(link);

  return (
    <article className="rounded-xl border border-slate-200 bg-white p-4">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-start">
        <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-lg bg-slate-100 text-slate-600">
          {isImageAnchor(link)
            ? <MousePointerClick size={17} />
            : <Link2 size={17} />}
        </div>

        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-2">
            <ScopeBadge scope={scope} />

            <span className="rounded-full bg-slate-100 px-2.5 py-1 text-[10px] font-semibold text-slate-600">
              {formatLabel(getPlacement(link))}
            </span>

            <LinkStatusBadge link={link} />
          </div>

          <p className="mt-3 break-all text-xs font-semibold text-slate-800">
            {getDestinationUrl(link)}
          </p>

          <p className="mt-2 text-[11px] text-slate-500">
            Anchor:{' '}
            <span className="font-medium text-slate-700">
              {anchor || 'Empty anchor text'}
            </span>
          </p>

          <p className="mt-2 break-all text-[10px] text-slate-400">
            From: {getSourceUrl(link)}
          </p>

          <div className="mt-3 flex flex-wrap gap-2">
            {isNofollow(link) && (
              <span className="rounded-full bg-amber-50 px-2 py-1 text-[9px] font-semibold text-amber-700">
                Nofollow
              </span>
            )}

            {isSponsored(link) && (
              <span className="rounded-full bg-purple-50 px-2 py-1 text-[9px] font-semibold text-purple-700">
                Sponsored
              </span>
            )}

            {isUgc(link) && (
              <span className="rounded-full bg-indigo-50 px-2 py-1 text-[9px] font-semibold text-indigo-700">
                UGC
              </span>
            )}

            {isImageAnchor(link) && (
              <span className="rounded-full bg-slate-100 px-2 py-1 text-[9px] font-semibold text-slate-600">
                Image link
              </span>
            )}

            {link.is_self_link === true && (
              <span className="rounded-full bg-orange-50 px-2 py-1 text-[9px] font-semibold text-orange-700">
                Self link
              </span>
            )}
          </div>
        </div>

        <button
          type="button"
          onClick={() => onSelect(link)}
          className="inline-flex h-9 shrink-0 items-center justify-center gap-2 rounded-lg border border-slate-200 px-3 text-[10px] font-semibold text-blue-700 hover:bg-blue-50"
        >
          <FileSearch size={13} />
          Evidence
        </button>
      </div>
    </article>
  );
}

// ============================================================
// ANCHOR SUMMARY CARD
// ============================================================

function AnchorSummaryCard({
  item,
  index,
}: {
  item: AnchorSummary;
  index: number;
}) {
  const anchor =
    getText(item.anchor_text) ??
    getText(item.normalized_anchor_text) ??
    '(empty anchor)';

  const count =
    getNumber(item.occurrence_count) ??
    getNumber(item.count) ??
    0;

  return (
    <article className="flex items-center justify-between gap-4 rounded-lg border border-slate-200 p-3">
      <div className="flex min-w-0 items-center gap-3">
        <span className="flex h-7 w-7 shrink-0 items-center justify-center rounded-full bg-slate-100 text-[10px] font-semibold text-slate-600">
          {index + 1}
        </span>

        <div className="min-w-0">
          <p className="break-words text-xs font-semibold text-slate-800">
            {anchor}
          </p>

          <p className="mt-1 text-[10px] text-slate-500">
            {formatNumber(
              item.source_page_count,
            )} source pages
            {' · '}
            {formatNumber(
              item.destination_count,
            )} destinations
          </p>
        </div>
      </div>

      <div className="shrink-0 text-right">
        <p className="text-lg font-semibold text-slate-900">
          {formatNumber(count)}
        </p>

        <p className="text-[9px] text-slate-400">
          occurrences
        </p>
      </div>
    </article>
  );
}

// ============================================================
// PAGINATION
// ============================================================

function Pagination({
  total,
  limit,
  offset,
  onOffsetChange,
  onLimitChange,
}: {
  total: number;
  limit: number;
  offset: number;
  onOffsetChange: (value: number) => void;
  onLimitChange: (value: number) => void;
}) {
  const totalPages = Math.max(
    1,
    Math.ceil(total / limit),
  );

  const currentPage =
    Math.floor(offset / limit) + 1;

  const first =
    total === 0 ? 0 : offset + 1;

  const last = Math.min(
    offset + limit,
    total,
  );

  return (
    <div className="flex flex-col justify-between gap-4 border-t border-slate-200 px-4 py-4 sm:flex-row sm:items-center">
      <div className="flex flex-wrap items-center gap-3">
        <p className="text-[11px] text-slate-500">
          Showing{' '}
          <strong className="text-slate-700">
            {formatNumber(first)}–{formatNumber(last)}
          </strong>{' '}
          of{' '}
          <strong className="text-slate-700">
            {formatNumber(total)}
          </strong>{' '}
          link occurrences
        </p>

        <label className="flex items-center gap-2 text-[10px] text-slate-500">
          Per page

          <select
            value={limit}
            onChange={(event) =>
              onLimitChange(
                Number(event.target.value),
              )
            }
            className="h-8 rounded-md border border-slate-200 bg-white px-2 text-xs"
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
        </label>
      </div>

      <div className="flex items-center gap-1">
        <button
          type="button"
          aria-label="Previous page"
          disabled={offset === 0}
          onClick={() =>
            onOffsetChange(
              Math.max(0, offset - limit),
            )
          }
          className="flex h-8 w-8 items-center justify-center rounded-md border border-slate-200 text-slate-500 hover:bg-slate-50 disabled:opacity-40"
        >
          <ChevronLeft size={14} />
        </button>

        <span className="min-w-24 px-2 text-center text-[11px] tabular-nums text-slate-600">
          Page {currentPage} of {totalPages}
        </span>

        <button
          type="button"
          aria-label="Next page"
          disabled={offset + limit >= total}
          onClick={() =>
            onOffsetChange(offset + limit)
          }
          className="flex h-8 w-8 items-center justify-center rounded-md border border-slate-200 text-slate-500 hover:bg-slate-50 disabled:opacity-40"
        >
          <ChevronRight size={14} />
        </button>
      </div>
    </div>
  );
}

// ============================================================
// MAIN NAVIGATION PAGE
// ============================================================

export function NavigationPage() {
  // ----------------------------------------------------------
  // AUDIT SELECTION
  // ----------------------------------------------------------

  const [selectedAuditId, setSelectedAuditId] =
    useState('');

  // ----------------------------------------------------------
  // LINK SEARCH AND PAGINATION
  // ----------------------------------------------------------

  const [search, setSearch] =
    useState('');

  const [appliedSearch, setAppliedSearch] =
    useState('');

  const [limit, setLimit] =
    useState(DEFAULT_PAGE_SIZE);

  const [offset, setOffset] =
    useState(0);

  // ----------------------------------------------------------
  // SERVER FILTERS
  // ----------------------------------------------------------

  const [placement, setPlacement] =
    useState('');

  const [nofollow, setNofollow] =
    useState('');

  const [destinationStatus, setDestinationStatus] =
    useState('');

  const [sortBy, setSortBy] =
    useState('occurrence_index');

  const [sortOrder, setSortOrder] =
    useState<'asc' | 'desc'>('asc');

  // ----------------------------------------------------------
  // CLIENT VIEW FILTERS
  // ----------------------------------------------------------

  const [scopeFilter, setScopeFilter] =
    useState<ScopeFilter>('all');

  const [linkView, setLinkView] =
    useState<LinkView>('all');

  // ----------------------------------------------------------
  // PAGE FILTER
  // ----------------------------------------------------------

  const [selectedPageId, setSelectedPageId] =
    useState('');

  // ----------------------------------------------------------
  // NAVIGATION TABS
  // ----------------------------------------------------------

  const [activeTab, setActiveTab] =
    useState<NavigationTab>('overview');

  // ----------------------------------------------------------
  // LINK EVIDENCE
  // ----------------------------------------------------------

  const [selectedLink, setSelectedLink] =
    useState<LinkRecord | null>(null);

  // ----------------------------------------------------------
  // AUDIT QUERY
  // ----------------------------------------------------------

  const auditsQuery = useQuery({
    queryKey: [
      ...QUERY_KEY,
      'audits',
    ],

    queryFn: ({ signal }) =>
      auditApi.list<
        PaginatedResponse<AuditRecord>
      >(
        {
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
    selectedAuditId &&
    audits.some(
      (audit) =>
        audit.audit_id === selectedAuditId,
    )
      ? selectedAuditId
      : audits[0]?.audit_id ?? '';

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
  // PAGE QUERY
  // ----------------------------------------------------------

  const pagesQuery = useQuery({
    queryKey: [
      ...QUERY_KEY,
      activeAuditId,
      'pages',
    ],

    queryFn: ({ signal }) =>
      pageApi.list<
        PaginatedResponse<PageRecord>
      >(
        activeAuditId,
        {
          limit: 1000,
          offset: 0,
          sort_by: 'requested_url',
          sort_order: 'asc',
        },
        signal,
      ),

    enabled: Boolean(activeAuditId),

    staleTime: 30_000,
  });

  const pages =
    pagesQuery.data?.items ?? [];

  // ----------------------------------------------------------
  // LINKS QUERY
  // ----------------------------------------------------------

  const linksQuery = useQuery({
    queryKey: [
      ...QUERY_KEY,
      activeAuditId,
      'links',
      appliedSearch,
      placement,
      nofollow,
      destinationStatus,
      selectedPageId,
      limit,
      offset,
      sortBy,
      sortOrder,
    ],

    queryFn: ({ signal }) => {
      const params: Record<
        string,
        string | number | boolean | undefined
      > = {
        search: appliedSearch || undefined,
        placement: placement || undefined,
        nofollow:
          nofollow === ''
            ? undefined
            : nofollow === 'true',
        destination_status:
          destinationStatus === ''
            ? undefined
            : Number(destinationStatus),
        source_page_id:
          linkView === 'outbound'
            ? selectedPageId || undefined
            : undefined,
        destination_page_id:
          linkView === 'inbound'
            ? selectedPageId || undefined
            : undefined,
        sort_by: sortBy,
        sort_order: sortOrder,
        limit,
        offset,
      };

      return apiRequest<LinkListResponse>(
        `/audits/${encodeURIComponent(activeAuditId)}/links`,
        {
          method: 'GET',
          query: params,
          signal,
        },
      );
    },

    enabled: Boolean(
      activeAuditId &&
      linkView !== 'inbound' &&
      linkView !== 'outbound',
    ),

    staleTime: 15_000,
  });

  // ----------------------------------------------------------
  // INBOUND / OUTBOUND QUERY
  // ----------------------------------------------------------

  const directionalLinksQuery = useQuery({
    queryKey: [
      ...QUERY_KEY,
      activeAuditId,
      'directional-links',
      linkView,
      selectedPageId,
      limit,
      offset,
    ],

    queryFn: ({ signal }) => {
      const endpoint =
        linkView === 'outbound'
          ? 'by-source'
          : 'by-destination';

      return apiRequest<LinkListResponse>(
        `/audits/${encodeURIComponent(activeAuditId)}/links/${endpoint}/${encodeURIComponent(selectedPageId)}`,
        {
          method: 'GET',
          query: {
            limit,
            offset,
          },
          signal,
        },
      );
    },

    enabled: Boolean(
      activeAuditId &&
      selectedPageId &&
      (
        linkView === 'inbound' ||
        linkView === 'outbound'
      ),
    ),

    staleTime: 15_000,
  });

  const activeLinksQuery =
    linkView === 'inbound' ||
    linkView === 'outbound'
      ? directionalLinksQuery
      : linksQuery;

  const links =
    activeLinksQuery.data?.items ?? [];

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

  const anchorSummaries =
    anchorSummaryQuery.data?.items ?? [];

  // ----------------------------------------------------------
  // LINK DETAIL QUERY
  // ----------------------------------------------------------

  const detailQuery = useQuery({
    queryKey: [
      ...QUERY_KEY,
      activeAuditId,
      'link-detail',
      selectedLink?.link_id,
    ],

    queryFn: ({ signal }) =>
      apiRequest<LinkDetailResponse>(
        `/audits/${encodeURIComponent(activeAuditId)}/links/${encodeURIComponent(selectedLink!.link_id!)}`,
        {
          method: 'GET',
          signal,
        },
      ),

    enabled: Boolean(
      activeAuditId &&
      selectedLink?.link_id,
    ),

    staleTime: 30_000,
  });

  // ----------------------------------------------------------
  // CLIENT-SIDE SCOPE FILTER
  // ----------------------------------------------------------

  const filteredLinks = useMemo(() => {
    return links.filter((link) => {
      if (
        scopeFilter !== 'all' &&
        normalizeScope(link) !== scopeFilter
      ) {
        return false;
      }

      if (
        linkView === 'internal' &&
        normalizeScope(link) !== 'internal'
      ) {
        return false;
      }

      if (
        linkView === 'external' &&
        normalizeScope(link) !== 'external'
      ) {
        return false;
      }

      return true;
    });
  }, [
    links,
    scopeFilter,
    linkView,
  ]);

  // ----------------------------------------------------------
  // CURRENT PAGE STATISTICS
  // ----------------------------------------------------------

  const summary = useMemo(() => {
    const result = {
      total: filteredLinks.length,
      internal: 0,
      external: 0,
      unknown: 0,
      nofollow: 0,
      followed: 0,
      sponsored: 0,
      ugc: 0,
      image: 0,
      emptyAnchor: 0,
      missingHref: 0,
      hidden: 0,
      checked: 0,
      errors: 0,
      redirects: 0,
      uniqueDestinations: 0,
    };

    const destinations = new Set<string>();

    for (const link of filteredLinks) {
      const scope = normalizeScope(link);

      if (scope === 'internal') {
        result.internal += 1;
      } else if (scope === 'external') {
        result.external += 1;
      } else {
        result.unknown += 1;
      }

      if (isNofollow(link)) {
        result.nofollow += 1;
      } else {
        result.followed += 1;
      }

      if (isSponsored(link)) {
        result.sponsored += 1;
      }

      if (isUgc(link)) {
        result.ugc += 1;
      }

      if (isImageAnchor(link)) {
        result.image += 1;
      }

      if (
        link.empty_anchor_text === true ||
        !getAnchorText(link)
      ) {
        result.emptyAnchor += 1;
      }

      if (link.missing_href === true) {
        result.missingHref += 1;
      }

      if (link.hidden === true) {
        result.hidden += 1;
      }

      const status = getDestinationStatus(link);

      if (status !== null) {
        result.checked += 1;

        if (status >= 400) {
          result.errors += 1;
        }

        if (status >= 300 && status < 400) {
          result.redirects += 1;
        }
      }

      const destination =
        getDestinationUrl(link);

      if (
        destination !== 'Destination unavailable'
      ) {
        destinations.add(destination);
      }
    }

    result.uniqueDestinations =
      destinations.size;

    return result;
  }, [filteredLinks]);

  // ----------------------------------------------------------
  // PLACEMENT SUMMARY
  // ----------------------------------------------------------

  const placementSummary = useMemo(() => {
    const counts = new Map<string, number>();

    for (const link of filteredLinks) {
      const key = getPlacement(link);

      counts.set(
        key,
        (counts.get(key) ?? 0) + 1,
      );
    }

    return [...counts.entries()]
      .sort((a, b) => b[1] - a[1]);
  }, [filteredLinks]);

  // ----------------------------------------------------------
  // DUPLICATE DESTINATION OBSERVATIONS
  // ----------------------------------------------------------

  const duplicateDestinations = useMemo(() => {
    const groups = new Map<
      string,
      LinkRecord[]
    >();

    for (const link of filteredLinks) {
      const destination =
        getDestinationUrl(link);

      if (
        destination === 'Destination unavailable'
      ) {
        continue;
      }

      const current =
        groups.get(destination) ?? [];

      current.push(link);

      groups.set(destination, current);
    }

    return [...groups.entries()]
      .filter(([, records]) =>
        records.length > 1,
      )
      .sort(
        (a, b) =>
          b[1].length - a[1].length,
      );
  }, [filteredLinks]);

  // ----------------------------------------------------------
  // HANDLERS
  // ----------------------------------------------------------

  function resetFilters() {
    setSearch('');
    setAppliedSearch('');
    setPlacement('');
    setNofollow('');
    setDestinationStatus('');
    setScopeFilter('all');
    setLinkView('all');
    setSelectedPageId('');
    setOffset(0);
    setActiveTab('overview');
    setSelectedLink(null);
  }

  function handleAuditChange(
    auditId: string,
  ) {
    setSelectedAuditId(auditId);
    resetFilters();
  }

  function handleSearch(
    event: FormEvent<HTMLFormElement>,
  ) {
    event.preventDefault();

    setAppliedSearch(search.trim());
    setOffset(0);
    setSelectedLink(null);
  }

  function handleServerFilterChange(
    callback: (value: string) => void,
    value: string,
  ) {
    callback(value);
    setOffset(0);
    setSelectedLink(null);
  }

  function handleViewChange(
    view: LinkView,
  ) {
    setLinkView(view);
    setOffset(0);
    setSelectedLink(null);

    if (
      view === 'inbound' ||
      view === 'outbound'
    ) {
      setScopeFilter('all');
    }
  }

  function handleRefresh() {
    void auditsQuery.refetch();

    if (activeAuditId) {
      void pagesQuery.refetch();
      void linksQuery.refetch();
      void anchorSummaryQuery.refetch();
    }

    if (
      linkView === 'inbound' ||
      linkView === 'outbound'
    ) {
      void directionalLinksQuery.refetch();
    }

    if (selectedLink?.link_id) {
      void detailQuery.refetch();
    }
  }

  function handleLimitChange(
    nextLimit: number,
  ) {
    if (
      !PAGE_SIZE_OPTIONS.includes(
        nextLimit as (typeof PAGE_SIZE_OPTIONS)[number],
      )
    ) {
      return;
    }

    setLimit(nextLimit);
    setOffset(0);
    setSelectedLink(null);
  }

  function handleSelectPage(
    pageId: string,
  ) {
    setSelectedPageId(pageId);
    setOffset(0);
    setSelectedLink(null);
  }

  // ==========================================================
  // INITIAL LOADING
  // ==========================================================

  if (
    auditsQuery.isLoading &&
    !auditsQuery.data
  ) {
    return (
      <main className="mx-auto w-full max-w-[1600px] space-y-6 p-5 sm:p-6 lg:p-8">
        <div className="h-8 w-72 animate-pulse rounded bg-slate-200" />

        <div className="h-32 animate-pulse rounded-xl bg-slate-100" />

        <div className="h-56 animate-pulse rounded-xl bg-slate-100" />
      </main>
    );
  }

  // ==========================================================
  // AUDIT ERROR
  // ==========================================================

  if (
    auditsQuery.isError &&
    !auditsQuery.data
  ) {
    return (
      <main className="mx-auto w-full max-w-[1600px] space-y-5 p-5 sm:p-6 lg:p-8">
        <h1 className="text-2xl font-semibold text-slate-900">
          Navigation
        </h1>

        <ErrorState
          error={auditsQuery.error}
          onRetry={() => {
            void auditsQuery.refetch();
          }}
        />
      </main>
    );
  }

  // ==========================================================
  // MAIN DASHBOARD
  // ==========================================================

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
              Navigation
            </h1>

            <p className="mt-1 text-xs text-slate-500">
              Inspect website navigation,
              internal link architecture,
              inbound and outbound links,
              anchor text and link relationships.
            </p>
          </div>
        </div>

        <button
          type="button"
          onClick={handleRefresh}
          disabled={
            auditsQuery.isFetching ||
            linksQuery.isFetching ||
            directionalLinksQuery.isFetching ||
            anchorSummaryQuery.isFetching
          }
          className="inline-flex h-9 items-center justify-center gap-2 rounded-lg border border-slate-200 bg-white px-3 text-xs font-medium text-slate-600 hover:bg-slate-50 disabled:cursor-not-allowed disabled:opacity-50"
        >
          <RefreshCw
            size={14}
            className={
              auditsQuery.isFetching ||
              linksQuery.isFetching ||
              directionalLinksQuery.isFetching ||
              anchorSummaryQuery.isFetching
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
          description="Choose a saved website audit to inspect its extracted navigation links."
        />

        {audits.length === 0 ? (
          <EmptyState
            title="No saved audits available"
            description="Create a website audit before inspecting navigation information."
          />
        ) : (
          <>
            <label
              htmlFor="navigation-audit-select"
              className="mb-2 block text-xs font-semibold text-slate-700"
            >
              Website audit
            </label>

            <select
              id="navigation-audit-select"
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
                  {getAuditLabel(audit)}
                  {' — '}
                  {audit.audit_id}
                </option>
              ))}
            </select>

            {selectedAudit && (
              <div className="mt-4 flex flex-wrap items-center justify-between gap-3 border-t border-slate-100 pt-4">
                <div>
                  <p className="text-[10px] font-medium uppercase tracking-wide text-slate-400">
                    Current website
                  </p>

                  <p className="mt-1 break-all text-xs font-semibold text-slate-700">
                    {getAuditLabel(selectedAudit)}
                  </p>
                </div>

                <StatusBadge
                  value={selectedAudit.status}
                />
              </div>
            )}
          </>
        )}
      </section>

      {activeAuditId && (
        <>
          {/* DATA SCOPE NOTICE */}

          <section className="rounded-xl border border-blue-200 bg-blue-50/50 p-4">
            <div className="flex items-start gap-3">
              <Info
                size={17}
                className="mt-0.5 shrink-0 text-blue-700"
              />

              <div>
                <h2 className="text-xs font-semibold text-blue-900">
                  Navigation data scope
                </h2>

                <p className="mt-1 text-[11px] leading-5 text-blue-800">
                  This dashboard reads persisted link
                  occurrences and anchor summaries.
                  Destination status is displayed
                  only when a status was recorded.
                  Unknown status is not treated as
                  a broken link. Link graph depth,
                  PageRank and orphan analysis are
                  not inferred from a paginated
                  occurrence list.
                </p>
              </div>
            </div>
          </section>

          {/* LINK SEARCH */}

          <section className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
            <div className="mb-4 flex items-center gap-2">
              <Search
                size={16}
                className="text-slate-500"
              />

              <h2 className="text-sm font-semibold text-slate-900">
                Find navigation links
              </h2>
            </div>

            <form
              onSubmit={handleSearch}
              className="flex flex-col gap-3 sm:flex-row"
            >
              <div className="relative flex-1">
                <Search
                  size={14}
                  className="absolute left-3 top-1/2 -translate-y-1/2 text-slate-400"
                />

                <input
                  type="search"
                  maxLength={500}
                  value={search}
                  onChange={(event) =>
                    setSearch(event.target.value)
                  }
                  placeholder="Search URL, destination or anchor text..."
                  aria-label="Search navigation links"
                  className="h-10 w-full rounded-lg border border-slate-200 pl-9 pr-3 text-xs text-slate-700 outline-none focus:border-blue-400 focus:ring-2 focus:ring-blue-100"
                />
              </div>

              <button
                type="submit"
                className="h-10 rounded-lg bg-blue-600 px-5 text-xs font-semibold text-white hover:bg-blue-700"
              >
                Search links
              </button>

              <button
                type="button"
                onClick={resetFilters}
                className="h-10 rounded-lg border border-slate-200 px-4 text-xs font-semibold text-slate-600 hover:bg-slate-50"
              >
                Reset
              </button>
            </form>
          </section>

          {/* NAVIGATION VIEW SELECTOR */}

          <section className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
            <SectionHeader
              title="Link relationship view"
              description="Select which link relationships you want to inspect."
            />

            <div className="flex flex-wrap gap-2">
              {([
                ['all', 'All links'],
                ['internal', 'Internal links'],
                ['external', 'External links'],
                ['inbound', 'Inbound links'],
                ['outbound', 'Outbound links'],
              ] as const).map(([value, label]) => (
                <button
                  key={value}
                  type="button"
                  onClick={() =>
                    handleViewChange(value)
                  }
                  className={[
                    'rounded-lg px-4 py-2.5',
                    'text-xs font-semibold',
                    linkView === value
                      ? 'bg-blue-600 text-white'
                      : 'border border-slate-200 bg-white text-slate-600 hover:bg-slate-50',
                  ].join(' ')}
                >
                  {label}
                </button>
              ))}
            </div>

            {(linkView === 'inbound' ||
              linkView === 'outbound') && (
              <div className="mt-4">
                <label
                  htmlFor="navigation-page-select"
                  className="mb-2 block text-xs font-semibold text-slate-700"
                >
                  Select source page
                </label>

                {pagesQuery.isLoading ? (
                  <LoadingState message="Loading audit pages..." />
                ) : pagesQuery.isError ? (
                  <ErrorState
                    error={pagesQuery.error}
                    onRetry={() => {
                      void pagesQuery.refetch();
                    }}
                  />
                ) : (
                  <select
                    id="navigation-page-select"
                    value={selectedPageId}
                    onChange={(event) =>
                      handleSelectPage(
                        event.target.value,
                      )
                    }
                    className="h-10 w-full rounded-lg border border-slate-200 bg-white px-3 text-xs text-slate-700 outline-none focus:border-blue-400"
                  >
                    <option value="">
                      Select an audited page
                    </option>

                    {pages.map((page) => (
                      <option
                        key={page.page_id}
                        value={page.page_id}
                      >
                        {getPageLabel(page)}
                      </option>
                    ))}
                  </select>
                )}

                <p className="mt-2 text-[10px] leading-5 text-slate-500">
                  {linkView === 'inbound'
                    ? 'Shows links whose recorded destination page matches the selected page.'
                    : 'Shows links originating from the selected page.'}
                </p>
              </div>
            )}
          </section>

          {/* SERVER FILTERS */}

          <section className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
            <div className="mb-4 flex items-center gap-2">
              <Filter
                size={15}
                className="text-slate-500"
              />

              <h2 className="text-xs font-semibold text-slate-800">
                Link filters
              </h2>
            </div>

            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 xl:grid-cols-4">
              <label className="block">
                <span className="mb-2 block text-[10px] font-semibold text-slate-500">
                  Placement
                </span>

                <select
                  value={placement}
                  onChange={(event) =>
                    handleServerFilterChange(
                      setPlacement,
                      event.target.value,
                    )
                  }
                  className="h-10 w-full rounded-lg border border-slate-200 bg-white px-3 text-xs text-slate-700"
                >
                  <option value="">
                    All placements
                  </option>

                  {PLACEMENT_OPTIONS.map((item) => (
                    <option
                      key={item}
                      value={item}
                    >
                      {formatLabel(item)}
                    </option>
                  ))}
                </select>
              </label>

              <label className="block">
                <span className="mb-2 block text-[10px] font-semibold text-slate-500">
                  Follow attribute
                </span>

                <select
                  value={nofollow}
                  onChange={(event) =>
                    handleServerFilterChange(
                      setNofollow,
                      event.target.value,
                    )
                  }
                  className="h-10 w-full rounded-lg border border-slate-200 bg-white px-3 text-xs text-slate-700"
                >
                  <option value="">
                    All links
                  </option>

                  <option value="false">
                    Followed links
                  </option>

                  <option value="true">
                    Nofollow links
                  </option>
                </select>
              </label>

              <label className="block">
                <span className="mb-2 block text-[10px] font-semibold text-slate-500">
                  Destination HTTP status
                </span>

                <select
                  value={destinationStatus}
                  onChange={(event) =>
                    handleServerFilterChange(
                      setDestinationStatus,
                      event.target.value,
                    )
                  }
                  className="h-10 w-full rounded-lg border border-slate-200 bg-white px-3 text-xs text-slate-700"
                >
                  <option value="">
                    All statuses
                  </option>

                  <option value="200">
                    200
                  </option>

                  <option value="301">
                    301
                  </option>

                  <option value="302">
                    302
                  </option>

                  <option value="404">
                    404
                  </option>

                  <option value="410">
                    410
                  </option>

                  <option value="500">
                    500
                  </option>
                </select>
              </label>

              <label className="block">
                <span className="mb-2 block text-[10px] font-semibold text-slate-500">
                  Scope
                </span>

                <select
                  value={scopeFilter}
                  onChange={(event) =>
                    setScopeFilter(
                      event.target.value as ScopeFilter,
                    )
                  }
                  className="h-10 w-full rounded-lg border border-slate-200 bg-white px-3 text-xs text-slate-700"
                >
                  <option value="all">
                    All scopes
                  </option>

                  <option value="internal">
                    Internal
                  </option>

                  <option value="external">
                    External
                  </option>

                  <option value="unknown">
                    Unknown
                  </option>
                </select>
              </label>
            </div>

            <div className="mt-4 flex flex-wrap items-center gap-3 border-t border-slate-100 pt-4">
              <label className="flex items-center gap-2 text-[10px] text-slate-500">
                Sort by

                <select
                  value={sortBy}
                  onChange={(event) => {
                    setSortBy(event.target.value);
                    setOffset(0);
                  }}
                  className="h-8 rounded-md border border-slate-200 bg-white px-2 text-xs"
                >
                  {SORT_OPTIONS.map((option) => (
                    <option
                      key={option.value}
                      value={option.value}
                    >
                      {option.label}
                    </option>
                  ))}
                </select>
              </label>

              <label className="flex items-center gap-2 text-[10px] text-slate-500">
                Order

                <select
                  value={sortOrder}
                  onChange={(event) => {
                    setSortOrder(
                      event.target.value as 'asc' | 'desc',
                    );

                    setOffset(0);
                  }}
                  className="h-8 rounded-md border border-slate-200 bg-white px-2 text-xs"
                >
                  <option value="asc">
                    Ascending
                  </option>

                  <option value="desc">
                    Descending
                  </option>
                </select>
              </label>
            </div>
          </section>

          {/* DASHBOARD TABS */}

          <section className="overflow-hidden rounded-xl border border-slate-200 bg-white shadow-sm">
            <header className="border-b border-slate-200 p-4">
              <h2 className="text-sm font-semibold text-slate-900">
                Navigation analysis
              </h2>

              <div className="mt-4 flex gap-2 overflow-x-auto pb-1">
                {([
                  ['overview', 'Overview'],
                  ['links', 'Link occurrences'],
                  ['anchors', 'Anchor text'],
                  ['placements', 'Placements'],
                  ['attributes', 'Link attributes'],
                  ['evidence', 'Evidence'],
                ] as const).map(([value, label]) => (
                  <button
                    key={value}
                    type="button"
                    onClick={() =>
                      setActiveTab(value)
                    }
                    className={[
                      'shrink-0 rounded-lg px-3 py-2',
                      'text-[10px] font-semibold',
                      activeTab === value
                        ? 'bg-blue-600 text-white'
                        : 'border border-slate-200 bg-white text-slate-600 hover:bg-slate-50',
                    ].join(' ')}
                  >
                    {label}
                  </button>
                ))}
              </div>
            </header>

            <div className="space-y-5 p-4">

              {/* OVERVIEW */}

              {activeTab === 'overview' && (
                <>
                  <section>
                    <SectionHeader
                      title="Current result summary"
                      description="Metrics below describe the currently loaded and filtered link occurrences, not the complete audit unless the result set is complete."
                    />

                    <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 xl:grid-cols-4">
                      <MetricCard
                        label="Loaded occurrences"
                        value={formatNumber(
                          summary.total,
                        )}
                        description="Individual link records in the current result page."
                        icon={<Link2 size={19} />}
                      />

                      <MetricCard
                        label="Internal links"
                        value={formatNumber(
                          summary.internal,
                        )}
                        description="Loaded records classified as internal."
                        icon={<GitBranch size={19} />}
                      />

                      <MetricCard
                        label="External links"
                        value={formatNumber(
                          summary.external,
                        )}
                        description="Loaded records classified as external."
                        icon={<ExternalLink size={19} />}
                      />

                      <MetricCard
                        label="Unique destinations"
                        value={formatNumber(
                          summary.uniqueDestinations,
                        )}
                        description="Distinct destination URLs in the loaded records."
                        icon={<Globe size={19} />}
                      />

                      <MetricCard
                        label="Nofollow links"
                        value={formatNumber(
                          summary.nofollow,
                        )}
                        description="Loaded occurrences carrying nofollow."
                        icon={<ShieldOff size={19} />}
                      />

                      <MetricCard
                        label="Followed links"
                        value={formatNumber(
                          summary.followed,
                        )}
                        description="Loaded occurrences without a nofollow signal."
                        icon={<ShieldCheck size={19} />}
                      />

                      <MetricCard
                        label="Image links"
                        value={formatNumber(
                          summary.image,
                        )}
                        description="Occurrences identified as image anchors."
                        icon={<MousePointerClick size={19} />}
                      />

                      <MetricCard
                        label="Empty anchors"
                        value={formatNumber(
                          summary.emptyAnchor,
                        )}
                        description="Loaded links without usable text."
                        icon={<Link2Off size={19} />}
                      />
                    </div>
                  </section>

                  <section className="rounded-xl border border-slate-200 p-4">
                    <SectionHeader
                      title="Destination status observations"
                      description="Status metrics only count links with an actual recorded destination HTTP status."
                    />

                    <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
                      <DataValue
                        label="Checked occurrences"
                        value={summary.checked}
                      />

                      <DataValue
                        label="HTTP errors"
                        value={summary.errors}
                      />

                      <DataValue
                        label="Redirect responses"
                        value={summary.redirects}
                      />

                      <DataValue
                        label="Unknown status"
                        value={
                          summary.total -
                          summary.checked
                        }
                      />
                    </div>

                    <p className="mt-3 text-[10px] leading-5 text-slate-500">
                      An unknown status means the
                      destination status was not
                      recorded. It does not mean
                      the destination is broken.
                    </p>
                  </section>

                  <section>
                    <SectionHeader
                      title="Navigation placement distribution"
                      description="Distribution across currently loaded link occurrences."
                    />

                    {placementSummary.length === 0 ? (
                      <EmptyState
                        title="No placement observations"
                        description="No link records were returned for the selected filters."
                      />
                    ) : (
                      <div className="space-y-3">
                        {placementSummary.map(
                          ([name, count]) => {
                            const percentage =
                              summary.total > 0
                                ? (
                                    count /
                                    summary.total
                                  ) * 100
                                : 0;

                            return (
                              <div key={name}>
                                <div className="mb-2 flex items-center justify-between gap-3">
                                  <span className="text-xs font-medium text-slate-700">
                                    {formatLabel(name)}
                                  </span>

                                  <span className="text-[10px] tabular-nums text-slate-500">
                                    {count}
                                    {' · '}
                                    {percentage.toFixed(1)}%
                                  </span>
                                </div>

                                <div className="h-2 overflow-hidden rounded-full bg-slate-100">
                                  <div
                                    className="h-full rounded-full bg-blue-500"
                                    style={{
                                      width: `${percentage}%`,
                                    }}
                                  />
                                </div>
                              </div>
                            );
                          },
                        )}
                      </div>
                    )}
                  </section>

                  <section>
                    <SectionHeader
                      title="Repeated destination observations"
                      description="Repeated occurrences are retained as separate links. The groups below are calculated only from the currently loaded records."
                    />

                    {duplicateDestinations.length === 0 ? (
                      <EmptyState
                        title="No repeated destinations in this result"
                        description="No destination URL appeared more than once in the currently loaded result set."
                      />
                    ) : (
                      <div className="space-y-2">
                        {duplicateDestinations
                          .slice(0, 10)
                          .map(
                            ([destination, records]) => (
                              <div
                                key={destination}
                                className="rounded-lg border border-slate-200 p-3"
                              >
                                <div className="flex flex-wrap items-center justify-between gap-3">
                                  <p className="min-w-0 break-all text-xs font-medium text-slate-700">
                                    {destination}
                                  </p>

                                  <span className="shrink-0 rounded-full bg-blue-50 px-2.5 py-1 text-[10px] font-semibold text-blue-700">
                                    {records.length} occurrences
                                  </span>
                                </div>
                              </div>
                            ),
                          )}
                      </div>
                    )}
                  </section>

                  <section className="rounded-xl border border-blue-100 bg-blue-50/40 p-4">
                    <div className="flex items-start gap-3">
                      <Info
                        size={16}
                        className="mt-0.5 shrink-0 text-blue-700"
                      />

                      <div>
                        <h3 className="text-xs font-semibold text-blue-900">
                          Graph analysis availability
                        </h3>

                        <p className="mt-1 text-[11px] leading-5 text-blue-800">
                          The backend contains an
                          InternalLinkAnalyzer capable
                          of computing graph metrics.
                          This page currently reads
                          the persisted link occurrence
                          API. It does not claim that
                          PageRank, navigation depth or
                          orphan analysis is available
                          through this endpoint.
                        </p>
                      </div>
                    </div>
                  </section>
                </>
              )}

              {/* LINK OCCURRENCES */}

              {activeTab === 'links' && (
                <section>
                  <SectionHeader
                    title="Individual link occurrences"
                    description="Every occurrence remains a separate record, including repeated links to the same destination."
                  />

                  {activeLinksQuery.isLoading ? (
                    <LoadingState message="Loading link occurrences..." />
                  ) : activeLinksQuery.isError ? (
                    <ErrorState
                      error={activeLinksQuery.error}
                      onRetry={() => {
                        void activeLinksQuery.refetch();
                      }}
                    />
                  ) : filteredLinks.length === 0 ? (
                    <EmptyState
                      title="No link occurrences found"
                      description="No persisted link records match your current filters."
                    />
                  ) : (
                    <div className="space-y-3">
                      {filteredLinks.map((link) => (
                        <LinkDetailCard
                          key={getLinkId(link)}
                          link={link}
                          onSelect={setSelectedLink}
                        />
                      ))}
                    </div>
                  )}
                </section>
              )}

              {/* ANCHOR TEXT */}

              {activeTab === 'anchors' && (
                <section>
                  <SectionHeader
                    title="Anchor text analysis"
                    description="Grouped anchor observations returned by the backend anchor summary endpoint."
                  />

                  {anchorSummaryQuery.isLoading ? (
                    <LoadingState message="Loading anchor summaries..." />
                  ) : anchorSummaryQuery.isError ? (
                    <ErrorState
                      error={anchorSummaryQuery.error}
                      onRetry={() => {
                        void anchorSummaryQuery.refetch();
                      }}
                    />
                  ) : anchorSummaries.length === 0 ? (
                    <EmptyState
                      title="No anchor summary available"
                      description="The backend returned no grouped anchor text observations for this audit."
                      icon={<TextSearch size={22} />}
                    />
                  ) : (
                    <div className="space-y-2">
                      {anchorSummaries.map(
                        (item, index) => (
                          <AnchorSummaryCard
                            key={`${item.anchor_text ?? item.normalized_anchor_text ?? 'anchor'}-${index}`}
                            item={item}
                            index={index}
                          />
                        ),
                      )}
                    </div>
                  )}

                  <div className="mt-5 rounded-lg border border-slate-200 p-4">
                    <SectionHeader
                      title="Anchor text quality observations"
                    />

                    <div className="grid grid-cols-2 gap-3 sm:grid-cols-3">
                      <DataValue
                        label="Loaded empty anchors"
                        value={summary.emptyAnchor}
                      />

                      <DataValue
                        label="Loaded image anchors"
                        value={summary.image}
                      />

                      <DataValue
                        label="Loaded generic anchors"
                        value="Not independently calculated"
                      />
                    </div>

                    <p className="mt-3 text-[10px] leading-5 text-slate-500">
                      Anchor quality classification
                      requires the dedicated analysis
                      output. This page does not
                      automatically classify every
                      phrase as good or bad.
                    </p>
                  </div>
                </section>
              )}

              {/* PLACEMENTS */}

              {activeTab === 'placements' && (
                <section>
                  <SectionHeader
                    title="Navigation placement analysis"
                    description="Inspect recorded link placements such as navigation, header, footer, content and sidebar."
                  />

                  {placementSummary.length === 0 ? (
                    <EmptyState
                      title="No placement data available"
                      description="The selected result does not contain placement observations."
                    />
                  ) : (
                    <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 xl:grid-cols-3">
                      {placementSummary.map(
                        ([name, count]) => (
                          <article
                            key={name}
                            className="rounded-xl border border-slate-200 p-4"
                          >
                            <div className="flex items-center justify-between gap-3">
                              <div className="flex h-9 w-9 items-center justify-center rounded-lg bg-blue-50 text-blue-600">
                                <ListTree size={17} />
                              </div>

                              <span className="text-xl font-semibold text-slate-900">
                                {count}
                              </span>
                            </div>

                            <h3 className="mt-3 text-xs font-semibold text-slate-800">
                              {formatLabel(name)}
                            </h3>

                            <p className="mt-1 text-[10px] text-slate-500">
                              Link occurrences in current result
                            </p>
                          </article>
                        ),
                      )}
                    </div>
                  )}

                  <div className="mt-5 rounded-lg border border-slate-200 p-4">
                    <SectionHeader
                      title="Placement interpretation"
                    />

                    <div className="space-y-3 text-[11px] leading-5 text-slate-600">
                      <p>
                        <strong>Navigation:</strong>{' '}
                        Links explicitly classified
                        as navigation elements by
                        the extractor.
                      </p>

                      <p>
                        <strong>Header and footer:</strong>{' '}
                        Links located in the
                        corresponding page regions.
                      </p>

                      <p>
                        <strong>Content:</strong>{' '}
                        Links associated with
                        the main page content.
                      </p>

                      <p>
                        <strong>Unknown:</strong>{' '}
                        The placement could not
                        be established.
                      </p>
                    </div>
                  </div>
                </section>
              )}

              {/* LINK ATTRIBUTES */}

              {activeTab === 'attributes' && (
                <section>
                  <SectionHeader
                    title="Link relationship attributes"
                    description="Inspect rel attributes, follow state, sponsored and UGC relationships, image anchors and hidden elements."
                  />

                  <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 xl:grid-cols-3">
                    <MetricCard
                      label="Nofollow"
                      value={formatNumber(
                        summary.nofollow,
                      )}
                      description="Loaded occurrences marked nofollow."
                      icon={<ShieldOff size={19} />}
                    />

                    <MetricCard
                      label="Followed"
                      value={formatNumber(
                        summary.followed,
                      )}
                      description="Loaded occurrences without nofollow."
                      icon={<ShieldCheck size={19} />}
                    />

                    <MetricCard
                      label="Sponsored"
                      value={formatNumber(
                        summary.sponsored,
                      )}
                      description="Loaded occurrences marked sponsored."
                      icon={<Tags size={19} />}
                    />

                    <MetricCard
                      label="UGC"
                      value={formatNumber(
                        summary.ugc,
                      )}
                      description="Loaded occurrences marked user-generated content."
                      icon={<Activity size={19} />}
                    />

                    <MetricCard
                      label="Image anchors"
                      value={formatNumber(
                        summary.image,
                      )}
                      description="Loaded occurrences containing image links."
                      icon={<MousePointerClick size={19} />}
                    />

                    <MetricCard
                      label="Hidden links"
                      value={formatNumber(
                        summary.hidden,
                      )}
                      description="Loaded occurrences identified as hidden."
                      icon={<Unlink size={19} />}
                    />
                  </div>

                  <div className="mt-5 space-y-3">
                    {filteredLinks.map((link) => (
                      <article
                        key={getLinkId(link)}
                        className="rounded-lg border border-slate-200 p-4"
                      >
                        <div className="flex flex-wrap items-center justify-between gap-3">
                          <p className="min-w-0 break-all text-xs font-semibold text-slate-800">
                            {getDestinationUrl(link)}
                          </p>

                          <button
                            type="button"
                            onClick={() =>
                              setSelectedLink(link)
                            }
                            className="text-[10px] font-semibold text-blue-700 hover:underline"
                          >
                            View evidence
                          </button>
                        </div>

                        <div className="mt-3 flex flex-wrap gap-2">
                          {normalizeRel(link).length > 0
                            ? normalizeRel(link).map((token) => (
                                <span
                                  key={token}
                                  className="rounded-full bg-slate-100 px-2.5 py-1 text-[9px] font-semibold text-slate-600"
                                >
                                  {token}
                                </span>
                              ))
                            : (
                              <span className="text-[10px] text-slate-400">
                                No rel tokens recorded
                              </span>
                            )}
                        </div>
                      </article>
                    ))}
                  </div>
                </section>
              )}

              {/* RAW EVIDENCE */}

              {activeTab === 'evidence' && (
                <section className="space-y-5">
                  <div>
                    <SectionHeader
                      title="Current link API response"
                      description="The actual records returned by the backend for the selected query."
                    />

                    {activeLinksQuery.data ? (
                      <pre className="max-h-[600px] overflow-auto whitespace-pre-wrap break-all rounded-lg bg-slate-950 p-4 font-mono text-[10px] leading-5 text-slate-100">
                        {safeJson(
                          activeLinksQuery.data,
                        )}
                      </pre>
                    ) : (
                      <EmptyState
                        title="No link response available"
                        description="Load link records to inspect their raw API response."
                      />
                    )}
                  </div>

                  <div>
                    <SectionHeader
                      title="Anchor summary API response"
                    />

                    {anchorSummaryQuery.data ? (
                      <pre className="max-h-96 overflow-auto whitespace-pre-wrap break-all rounded-lg bg-slate-950 p-4 font-mono text-[10px] leading-5 text-slate-100">
                        {safeJson(
                          anchorSummaryQuery.data,
                        )}
                      </pre>
                    ) : (
                      <EmptyState
                        title="No anchor response available"
                        description="The anchor summary has not returned data."
                      />
                    )}
                  </div>
                </section>
              )}
            </div>

            {/* PAGINATION */}

            {(activeTab === 'links' ||
              activeTab === 'attributes') && (
              <Pagination
                total={
                  activeLinksQuery.data?.total ?? 0
                }
                limit={limit}
                offset={offset}
                onOffsetChange={(value) => {
                  setOffset(value);
                  setSelectedLink(null);
                }}
                onLimitChange={handleLimitChange}
              />
            )}
          </section>

          {/* SELECTED LINK EVIDENCE */}

          {selectedLink && (
            <section className="overflow-hidden rounded-xl border border-slate-200 bg-white shadow-sm">
              <header className="flex items-start justify-between gap-3 border-b border-slate-200 p-4">
                <div>
                  <p className="text-[10px] font-semibold uppercase tracking-wide text-blue-600">
                    Selected link occurrence
                  </p>

                  <h2 className="mt-2 text-sm font-semibold text-slate-900">
                    Link evidence
                  </h2>

                  <p className="mt-1 break-all text-[10px] text-slate-500">
                    {getLinkId(selectedLink)}
                  </p>
                </div>

                <button
                  type="button"
                  onClick={() =>
                    setSelectedLink(null)
                  }
                  aria-label="Close link evidence"
                  className="flex h-8 w-8 shrink-0 items-center justify-center rounded-md border border-slate-200 text-slate-500 hover:bg-slate-50"
                >
                  <X size={15} />
                </button>
              </header>

              <div className="space-y-4 p-4">
                {detailQuery.isFetching && (
                  <LoadingState message="Loading individual link record..." />
                )}

                {detailQuery.isError && (
                  <div className="rounded-lg border border-amber-200 bg-amber-50 p-3">
                    <p className="text-[11px] leading-5 text-amber-800">
                      The individual detail request
                      failed. The selected list
                      occurrence is still available
                      below.
                    </p>
                  </div>
                )}

                <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 xl:grid-cols-3">
                  <DataValue
                    label="Link ID"
                    value={selectedLink.link_id}
                  />

                  <DataValue
                    label="Occurrence"
                    value={
                      selectedLink.occurrence ??
                      selectedLink.occurrence_index
                    }
                  />

                  <DataValue
                    label="Scope"
                    value={normalizeScope(selectedLink)}
                  />

                  <DataValue
                    label="Source URL"
                    value={getSourceUrl(selectedLink)}
                  />

                  <DataValue
                    label="Source page ID"
                    value={selectedLink.source_page_id}
                  />

                  <DataValue
                    label="Destination page ID"
                    value={selectedLink.destination_page_id}
                  />

                  <DataValue
                    label="Destination URL"
                    value={getDestinationUrl(selectedLink)}
                  />

                  <DataValue
                    label="Raw href"
                    value={selectedLink.raw_href}
                  />

                  <DataValue
                    label="Anchor text"
                    value={getAnchorText(selectedLink)}
                  />

                  <DataValue
                    label="ARIA label"
                    value={selectedLink.aria_label}
                  />

                  <DataValue
                    label="Title"
                    value={selectedLink.title}
                  />

                  <DataValue
                    label="Element type"
                    value={selectedLink.element_type}
                  />

                  <DataValue
                    label="Placement"
                    value={selectedLink.placement}
                  />

                  <DataValue
                    label="Placement detail"
                    value={selectedLink.placement_detail}
                  />

                  <DataValue
                    label="Extraction source"
                    value={getLinkSource(selectedLink)}
                  />

                  <DataValue
                    label="HTTP status"
                    value={getDestinationStatus(selectedLink)}
                  />

                  <DataValue
                    label="Final destination URL"
                    value={selectedLink.destination_final_url}
                  />

                  <DataValue
                    label="Target"
                    value={selectedLink.target}
                  />

                  <DataValue
                    label="Scheme"
                    value={selectedLink.scheme}
                  />

                  <DataValue
                    label="DOM path"
                    value={selectedLink.dom_path}
                  />

                  <DataValue
                    label="Resolution error"
                    value={selectedLink.resolution_error}
                  />
                </div>

                <section>
                  <SectionHeader
                    title="Relationship attributes"
                  />

                  <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
                    <DataValue
                      label="Nofollow"
                      value={isNofollow(selectedLink)}
                    />

                    <DataValue
                      label="Sponsored"
                      value={isSponsored(selectedLink)}
                    />

                    <DataValue
                      label="UGC"
                      value={isUgc(selectedLink)}
                    />

                    <DataValue
                      label="Image anchor"
                      value={isImageAnchor(selectedLink)}
                    />

                    <DataValue
                      label="Followed"
                      value={selectedLink.follow}
                    />

                    <DataValue
                      label="Hidden"
                      value={selectedLink.hidden}
                    />

                    <DataValue
                      label="Missing href"
                      value={selectedLink.missing_href}
                    />

                    <DataValue
                      label="Empty anchor"
                      value={selectedLink.empty_anchor_text}
                    />
                  </div>
                </section>

                <section>
                  <SectionHeader
                    title="Complete link record"
                    description="Original record returned by the list API or individual link endpoint."
                  />

                  <pre className="max-h-[600px] overflow-auto whitespace-pre-wrap break-all rounded-lg bg-slate-950 p-4 font-mono text-[10px] leading-5 text-slate-100">
                    {safeJson(
                      detailQuery.data?.link ??
                      selectedLink,
                    )}
                  </pre>
                </section>
              </div>
            </section>
          )}
        </>
      )}

      {/* FOOTER */}

      <footer className="flex flex-wrap items-center justify-between gap-3 border-t border-slate-200 pt-4">
        <div className="flex items-center gap-2 text-[10px] text-slate-400">
          <Network size={13} />

          Navigation · Internal links · Anchor text
        </div>

        <span className="text-[10px] text-slate-400">
          SEO Auditor · Navigation
        </span>
      </footer>
    </main>
  );
}

export default NavigationPage;
