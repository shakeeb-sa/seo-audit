
/**
 * SEO Auditor - Diagnostics Dashboard
 *
 * File:
 * frontend/src/features/diagnostics/DiagnosticsPage.tsx
 *
 * Phase 9 - Dashboard feature pages.
 *
 * Uses actual backend contracts:
 *
 * GET   /audits
 * GET   /audits/{audit_id}/pages
 * GET   /audits/{audit_id}/diagnostics
 * GET   /audits/{audit_id}/diagnostics/summary
 * GET   /audits/{audit_id}/diagnostics/by-page/{page_id}
 * GET   /audits/{audit_id}/diagnostics/by-resource/{resource_id}
 * GET   /audits/{audit_id}/diagnostics/{diagnostic_id}
 * PATCH /audits/{audit_id}/diagnostics/{diagnostic_id}/status
 *
 * Important:
 * - Diagnostics are operational records, not SEO findings.
 * - All filtering and pagination are server-side.
 * - Status updates use the backend's exact request contract.
 * - Severity, stage, outcome and tracking status remain independent.
 * - Original evidence and diagnostic details are preserved.
 */

import { useMemo, useState } from 'react';
import type { ReactNode } from 'react';

import {
  useMutation,
  useQuery,
  useQueryClient,
} from '@tanstack/react-query';

import {
  Activity,
  AlertCircle,
  AlertOctagon,
  AlertTriangle,
  ArrowDown,
  ArrowUp,
  Ban,
  Check,
  ChevronLeft,
  ChevronRight,
  CircleHelp,
  Clock,
  FileSearch,
  Filter,
  Info,
  LoaderCircle,
  RefreshCw,
  Search,
  ShieldAlert,
  ShieldCheck,
  Timer,
  X,
} from 'lucide-react';

import {
  apiRequest,
  auditApi,
  pageApi,
} from '../../lib/api-client';

// ============================================================================
// CONSTANTS
// ============================================================================

const QUERY_ROOT = ['diagnostics-dashboard'] as const;

const DEFAULT_PAGE_SIZE = 50;

const PAGE_SIZES = [25, 50, 100] as const;

/**
 * Actual values from domain/diagnostic.py.
 */

const SEVERITIES = [
  'critical',
  'error',
  'warning',
  'info',
  'unknown',
] as const;

const DIAGNOSTIC_STAGES = [
  'discovery',
  'scheduling',
  'robots',
  'fetch',
  'redirect',
  'render',
  'extraction',
  'analysis',
  'storage',
  'reporting',
  'configuration',
  'api',
  'unknown',
] as const;

const OPERATION_OUTCOMES = [
  'completed',
  'failed',
  'blocked',
  'skipped',
  'partial',
  'unknown',
] as const;

const DIAGNOSTIC_STATUSES = [
  'open',
  'acknowledged',
  'resolved',
  'ignored',
] as const;

/**
 * Actual sortable database columns accepted by
 * api/routes/diagnostics.py.
 *
 * Do not replace these with arbitrary frontend fields.
 */

const SORT_FIELDS = [
  { value: 'first_seen_at', label: 'First seen' },
  { value: 'last_seen_at', label: 'Last seen' },
  { value: 'created_at', label: 'Date created' },
  { value: 'severity', label: 'Severity' },
  { value: 'status', label: 'Tracking status' },
  { value: 'stage', label: 'Pipeline stage' },
  { value: 'operation_outcome', label: 'Operation outcome' },
  { value: 'category', label: 'Category' },
  { value: 'occurrence_count', label: 'Occurrences' },
  { value: 'title', label: 'Diagnostic title' },
  { value: 'diagnostic_id', label: 'Diagnostic ID' },
] as const;

// ============================================================================
// API TYPES
// ============================================================================

interface AuditRecord {
  audit_id: string;
  target?: string | null;
  normalized_site?: string | null;
  status?: string | null;
  created_at?: string | null;
  archived?: boolean;
}

interface PageRecord {
  page_id: string;
  requested_url?: string | null;
  normalized_url?: string | null;
  final_url?: string | null;
  title?: string | null;
  http_status?: number | null;
}

interface PageResponse<T> {
  items: T[];
  total: number;
  limit: number;
  offset: number;
  has_more?: boolean;
}

/**
 * The repository deserializes details_json, evidence_json,
 * tags_json and payload_json into their corresponding
 * properties before returning diagnostic records.
 */

interface DiagnosticRecord {
  diagnostic_id: string;
  audit_id?: string | null;

  crawl_id?: string | null;

  page_id?: string | null;
  resource_id?: string | null;

  url?: string | null;

  category?: string | null;
  code?: string | null;

  severity?: string | null;
  stage?: string | null;
  operation_outcome?: string | null;
  status?: string | null;

  title?: string | null;
  message?: string | null;

  source?: string | null;
  extractor?: string | null;
  error_type?: string | null;

  retryable?: boolean | number | null;
  partial?: boolean | number | null;
  blocked?: boolean | number | null;

  occurrence_count?: number | null;

  first_seen_at?: string | null;
  last_seen_at?: string | null;
  created_at?: string | null;
  updated_at?: string | null;

  details?: Record<string, unknown> | null;
  evidence?: Record<string, unknown> | null;
  tags?: string[] | null;
  payload?: Record<string, unknown> | null;

  [key: string]: unknown;
}

interface DiagnosticsResponse extends PageResponse<DiagnosticRecord> {
  audit_id: string;

  filters?: Record<string, unknown>;

  sorting?: {
    sort_by?: string;
    sort_order?: string;
  };
}

/**
 * Exact summary response returned by
 * api/routes/diagnostics.py.
 */

interface DiagnosticSummary {
  audit_id?: string;
  total: number;

  blocked: number;
  partial: number;
  retryable: number;

  by_severity: Record<string, number>;
  by_category: Record<string, number>;
  by_stage: Record<string, number>;
  by_status: Record<string, number>;
  by_outcome: Record<string, number>;
}

interface DiagnosticDetailResponse {
  audit_id: string;
  diagnostic: DiagnosticRecord;
}

interface DiagnosticStatusResponse {
  message: string;
  audit_id: string;
  diagnostic: DiagnosticRecord;
}

interface DiagnosticsByPageResponse extends PageResponse<DiagnosticRecord> {
  audit_id: string;
  page_id: string;
}

interface DiagnosticsByResourceResponse extends PageResponse<DiagnosticRecord> {
  audit_id: string;
  resource_id: string;
}

// ============================================================================
// NORMALIZATION HELPERS
// ============================================================================

function asText(value: unknown): string | null {
  if (typeof value === 'string' && value.trim()) {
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

function asNumber(value: unknown): number | null {
  if (
    typeof value === 'number' &&
    Number.isFinite(value)
  ) {
    return value;
  }

  if (
    typeof value === 'string' &&
    value.trim()
  ) {
    const parsed = Number(value);

    return Number.isFinite(parsed)
      ? parsed
      : null;
  }

  return null;
}

function formatNumber(value: unknown): string {
  const number = asNumber(value);

  if (number === null) {
    return '0';
  }

  return new Intl.NumberFormat().format(number);
}

function formatLabel(value: unknown): string {
  const raw = asText(value);

  if (!raw) {
    return 'Unknown';
  }

  return raw
    .replace(/[_-]/g, ' ')
    .replace(/\b\w/g, (character) =>
      character.toUpperCase(),
    );
}

function formatDate(value: unknown): string {
  const raw = asText(value);

  if (!raw) {
    return 'Not recorded';
  }

  const date = new Date(raw);

  if (Number.isNaN(date.getTime())) {
    return raw;
  }

  return date.toLocaleString();
}

function getDiagnosticTitle(
  diagnostic: DiagnosticRecord,
): string {
  return (
    asText(diagnostic.title) ??
    asText(diagnostic.code) ??
    'Untitled diagnostic'
  );
}

function getDiagnosticMessage(
  diagnostic: DiagnosticRecord,
): string {
  return (
    asText(diagnostic.message) ??
    'No diagnostic message was recorded.'
  );
}

function getDiagnosticUrl(
  diagnostic: DiagnosticRecord,
): string {
  return (
    asText(diagnostic.url) ??
    'URL not associated'
  );
}

function getSeverity(
  diagnostic: DiagnosticRecord,
): string {
  return (
    asText(diagnostic.severity) ??
    'unknown'
  ).toLowerCase();
}

function getStage(
  diagnostic: DiagnosticRecord,
): string {
  return (
    asText(diagnostic.stage) ??
    'unknown'
  ).toLowerCase();
}

function getOutcome(
  diagnostic: DiagnosticRecord,
): string {
  return (
    asText(diagnostic.operation_outcome) ??
    'unknown'
  ).toLowerCase();
}

function getStatus(
  diagnostic: DiagnosticRecord,
): string {
  return (
    asText(diagnostic.status) ??
    'open'
  ).toLowerCase();
}

function getOccurrenceCount(
  diagnostic: DiagnosticRecord,
): number {
  return Math.max(
    1,
    asNumber(diagnostic.occurrence_count) ?? 1,
  );
}

function getAuditTitle(audit: AuditRecord): string {
  return (
    asText(audit.target) ??
    asText(audit.normalized_site) ??
    audit.audit_id
  );
}

function getPageUrl(page: PageRecord): string {
  return (
    asText(page.final_url) ??
    asText(page.normalized_url) ??
    asText(page.requested_url) ??
    page.page_id
  );
}

function isTrue(value: unknown): boolean {
  return value === true || value === 1 || value === '1';
}

function getErrorMessage(error: unknown): string {
  if (error instanceof Error) {
    return error.message;
  }

  return 'An unexpected API error occurred.';
}

function safeJson(value: unknown): string {
  try {
    return JSON.stringify(value, null, 2) ?? 'Not recorded';
  } catch {
    return String(value);
  }
}

function getRecordObject(
  value: unknown,
): Record<string, unknown> {
  if (
    value &&
    typeof value === 'object' &&
    !Array.isArray(value)
  ) {
    return value as Record<string, unknown>;
  }

  return {};
}

// ============================================================================
// VISUAL HELPERS
// ============================================================================

function severityStyle(severity: string): string {
  switch (severity.toLowerCase()) {
    case 'critical':
      return 'bg-red-100 text-red-800';

    case 'error':
      return 'bg-orange-100 text-orange-800';

    case 'warning':
      return 'bg-amber-100 text-amber-800';

    case 'info':
      return 'bg-blue-100 text-blue-800';

    default:
      return 'bg-slate-100 text-slate-700';
  }
}

function severityIcon(severity: string): ReactNode {
  switch (severity.toLowerCase()) {
    case 'critical':
      return <AlertOctagon size={14} />;

    case 'error':
      return <AlertCircle size={14} />;

    case 'warning':
      return <AlertTriangle size={14} />;

    case 'info':
      return <Info size={14} />;

    default:
      return <CircleHelp size={14} />;
  }
}

function statusStyle(status: string): string {
  switch (status.toLowerCase()) {
    case 'resolved':
      return 'bg-emerald-50 text-emerald-700';

    case 'acknowledged':
      return 'bg-blue-50 text-blue-700';

    case 'ignored':
      return 'bg-slate-200 text-slate-700';

    default:
      return 'bg-amber-50 text-amber-800';
  }
}

function outcomeStyle(outcome: string): string {
  switch (outcome.toLowerCase()) {
    case 'completed':
      return 'bg-emerald-50 text-emerald-700';

    case 'failed':
      return 'bg-red-50 text-red-700';

    case 'blocked':
      return 'bg-orange-50 text-orange-700';

    case 'partial':
      return 'bg-amber-50 text-amber-700';

    case 'skipped':
      return 'bg-slate-100 text-slate-700';

    default:
      return 'bg-slate-100 text-slate-600';
  }
}

function Panel({
  children,
  className = '',
}: {
  children: ReactNode;
  className?: string;
}) {
  return (
    <section
      className={`rounded-xl border border-slate-200 bg-white shadow-sm ${className}`}
    >
      {children}
    </section>
  );
}

function Metric({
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

          <p className="mt-2 text-2xl font-semibold tracking-tight text-slate-900">
            {value}
          </p>
        </div>

        <span className="flex h-9 w-9 shrink-0 items-center justify-center rounded-lg bg-slate-100 text-slate-600">
          {icon}
        </span>
      </div>

      <p className="mt-2 text-[11px] leading-5 text-slate-500">
        {description}
      </p>
    </div>
  );
}

function SeverityBadge({
  severity,
}: {
  severity: string;
}) {
  return (
    <span
      className={`inline-flex items-center gap-1 rounded-full px-2.5 py-1 text-[10px] font-semibold ${severityStyle(severity)}`}
    >
      {severityIcon(severity)}
      {formatLabel(severity)}
    </span>
  );
}

function StatusBadge({
  status,
}: {
  status: string;
}) {
  return (
    <span
      className={`inline-flex rounded-full px-2.5 py-1 text-[10px] font-semibold ${statusStyle(status)}`}
    >
      {formatLabel(status)}
    </span>
  );
}

function OutcomeBadge({
  outcome,
}: {
  outcome: string;
}) {
  return (
    <span
      className={`inline-flex rounded-full px-2.5 py-1 text-[10px] font-semibold ${outcomeStyle(outcome)}`}
    >
      {formatLabel(outcome)}
    </span>
  );
}

function BooleanBadge({
  label,
  active,
}: {
  label: string;
  active: boolean;
}) {
  if (!active) {
    return null;
  }

  return (
    <span className="inline-flex rounded-full bg-orange-50 px-2 py-1 text-[9px] font-semibold text-orange-700">
      {label}
    </span>
  );
}

function Loading({
  label = 'Loading diagnostics...',
}: {
  label?: string;
}) {
  return (
    <div
      className="flex min-h-32 items-center justify-center gap-2 text-xs text-slate-500"
      role="status"
    >
      <LoaderCircle size={15} className="animate-spin" />
      {label}
    </div>
  );
}

function ErrorNotice({
  error,
  retry,
}: {
  error: unknown;
  retry: () => void;
}) {
  return (
    <div
      className="m-4 rounded-lg border border-red-200 bg-red-50 p-4"
      role="alert"
    >
      <div className="flex items-start gap-3">
        <AlertCircle
          size={17}
          className="mt-0.5 shrink-0 text-red-600"
        />

        <div className="min-w-0 flex-1">
          <p className="text-xs font-semibold text-red-800">
            Unable to load diagnostics
          </p>

          <p className="mt-1 break-words text-xs leading-5 text-red-700">
            {getErrorMessage(error)}
          </p>

          <button
            type="button"
            onClick={retry}
            className="mt-2 text-xs font-semibold text-red-800 underline"
          >
            Retry
          </button>
        </div>
      </div>
    </div>
  );
}

function EmptyState({
  title,
  description,
  icon = <Activity size={22} />,
}: {
  title: string;
  description: string;
  icon?: ReactNode;
}) {
  return (
    <div className="flex min-h-44 flex-col items-center justify-center px-6 py-10 text-center">
      <div className="flex h-11 w-11 items-center justify-center rounded-xl bg-slate-100 text-slate-500">
        {icon}
      </div>

      <h3 className="mt-3 text-sm font-semibold text-slate-800">
        {title}
      </h3>

      <p className="mt-1 max-w-lg text-xs leading-5 text-slate-500">
        {description}
      </p>
    </div>
  );
}

function Pagination({
  total,
  limit,
  offset,
  onPage,
  onLimit,
}: {
  total: number;
  limit: number;
  offset: number;
  onPage: (next: number) => void;
  onLimit: (next: number) => void;
}) {
  const totalPages = Math.max(
    1,
    Math.ceil(total / limit),
  );

  const currentPage =
    Math.floor(offset / limit) + 1;

  const first =
    total === 0
      ? 0
      : offset + 1;

  const last = Math.min(
    offset + limit,
    total,
  );

  return (
    <div className="flex flex-col justify-between gap-3 border-t border-slate-200 px-4 py-4 sm:flex-row sm:items-center">
      <div className="flex flex-wrap items-center gap-3 text-[11px] text-slate-500">
        <span>
          Showing{' '}
          <strong className="text-slate-700">
            {formatNumber(first)}–{formatNumber(last)}
          </strong>{' '}
          of{' '}
          <strong className="text-slate-700">
            {formatNumber(total)}
          </strong>
        </span>

        <label className="flex items-center gap-2">
          Rows

          <select
            value={limit}
            onChange={(event) =>
              onLimit(Number(event.target.value))
            }
            className="h-8 rounded-md border border-slate-200 bg-white px-2 text-xs"
          >
            {PAGE_SIZES.map((size) => (
              <option key={size} value={size}>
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
          disabled={offset <= 0}
          onClick={() =>
            onPage(Math.max(0, offset - limit))
          }
          className="flex h-8 w-8 items-center justify-center rounded-md border border-slate-200 text-slate-600 disabled:opacity-40"
        >
          <ChevronLeft size={15} />
        </button>

        <span className="min-w-24 text-center text-[11px] tabular-nums text-slate-600">
          Page {currentPage} of {totalPages}
        </span>

        <button
          type="button"
          aria-label="Next page"
          disabled={offset + limit >= total}
          onClick={() => onPage(offset + limit)}
          className="flex h-8 w-8 items-center justify-center rounded-md border border-slate-200 text-slate-600 disabled:opacity-40"
        >
          <ChevronRight size={15} />
        </button>
      </div>
    </div>
  );
}

// ============================================================================
// MAIN PAGE
// ============================================================================

export function DiagnosticsPage() {
  const queryClient = useQueryClient();

  // --------------------------------------------------------------------------
  // UI STATE
  // --------------------------------------------------------------------------

  const [auditId, setAuditId] = useState('');

  const [searchInput, setSearchInput] = useState('');
  const [search, setSearch] = useState('');

  const [severity, setSeverity] = useState('');
  const [category, setCategory] = useState('');
  const [stage, setStage] = useState('');
  const [trackingStatus, setTrackingStatus] = useState('');
  const [outcome, setOutcome] = useState('');
  const [source, setSource] = useState('');

  const [pageId, setPageId] = useState('');
  const [resourceId, setResourceId] = useState('');
  const [url, setUrl] = useState('');

  const [blocked, setBlocked] = useState('');
  const [partial, setPartial] = useState('');
  const [retryable, setRetryable] = useState('');

  const [sortBy, setSortBy] = useState('first_seen_at');
  const [sortOrder, setSortOrder] = useState<'asc' | 'desc'>('desc');

  const [limit, setLimit] = useState(DEFAULT_PAGE_SIZE);
  const [offset, setOffset] = useState(0);

  const [selectedDiagnosticId, setSelectedDiagnosticId] = useState('');

  const [selectedStatus, setSelectedStatus] = useState('');

  const [activeTab, setActiveTab] = useState<
    'all' | 'details' | 'page' | 'resource'
  >('all');

  // --------------------------------------------------------------------------
  // LOAD SAVED AUDITS
  // --------------------------------------------------------------------------

  const auditsQuery = useQuery({
    queryKey: [...QUERY_ROOT, 'audits'],

    queryFn: ({ signal }) =>
      auditApi.list<PageResponse<AuditRecord>>(
        {
          limit: 1000,
          offset: 0,
        },
        signal,
      ),

    staleTime: 30_000,
  });

  const audits = auditsQuery.data?.items ?? [];

  const activeAuditId =
    auditId &&
    audits.some((audit) => audit.audit_id === auditId)
      ? auditId
      : audits[0]?.audit_id ?? '';

  const activeAudit = audits.find(
    (audit) => audit.audit_id === activeAuditId,
  );

  // --------------------------------------------------------------------------
  // LOAD DIAGNOSTIC SUMMARY
  // --------------------------------------------------------------------------

  const summaryQuery = useQuery({
    queryKey: [
      ...QUERY_ROOT,
      activeAuditId,
      'summary',
    ],

    queryFn: ({ signal }) =>
      apiRequest<DiagnosticSummary>(
        `/audits/${encodeURIComponent(activeAuditId)}/diagnostics/summary`,
        {
          method: 'GET',
          signal,
        },
      ),

    enabled: Boolean(activeAuditId),
    staleTime: 20_000,
  });

  // --------------------------------------------------------------------------
  // LOAD DIAGNOSTICS
  //
  // Query parameter names match api/routes/diagnostics.py:
  // status, outcome, blocked, partial, retryable.
  // --------------------------------------------------------------------------

  const diagnosticsQuery = useQuery({
    queryKey: [
      ...QUERY_ROOT,
      activeAuditId,
      'list',
      search,
      severity,
      category,
      stage,
      trackingStatus,
      outcome,
      source,
      pageId,
      resourceId,
      url,
      blocked,
      partial,
      retryable,
      sortBy,
      sortOrder,
      limit,
      offset,
    ],

    queryFn: ({ signal }) =>
      apiRequest<DiagnosticsResponse>(
        `/audits/${encodeURIComponent(activeAuditId)}/diagnostics`,
        {
          method: 'GET',

          query: {
            search: search || undefined,

            severity: severity || undefined,

            category: category.trim() || undefined,

            stage: stage || undefined,

            status: trackingStatus || undefined,

            outcome: outcome || undefined,

            source: source.trim() || undefined,

            page_id: pageId || undefined,

            resource_id: resourceId.trim() || undefined,

            url: url.trim() || undefined,

            blocked:
              blocked === ''
                ? undefined
                : blocked === 'true',

            partial:
              partial === ''
                ? undefined
                : partial === 'true',

            retryable:
              retryable === ''
                ? undefined
                : retryable === 'true',

            sort_by: sortBy,

            sort_order: sortOrder,

            limit,

            offset,
          },

          signal,
        },
      ),

    enabled: Boolean(activeAuditId),
    staleTime: 20_000,
    placeholderData: (previous) => previous,
  });

  const diagnostics =
    diagnosticsQuery.data?.items ?? [];

  const totalDiagnostics =
    diagnosticsQuery.data?.total ?? 0;

  // --------------------------------------------------------------------------
  // LOAD AUDITED PAGES
  // --------------------------------------------------------------------------

  const pagesQuery = useQuery({
    queryKey: [
      ...QUERY_ROOT,
      activeAuditId,
      'pages',
    ],

    queryFn: ({ signal }) =>
      pageApi.list<PageResponse<PageRecord>>(
        activeAuditId,
        {
          limit: 1000,
          offset: 0,
        },
        signal,
      ),

    enabled: Boolean(activeAuditId),
    staleTime: 30_000,
  });

  const pages = pagesQuery.data?.items ?? [];

  // --------------------------------------------------------------------------
  // LOAD INDIVIDUAL DIAGNOSTIC
  // --------------------------------------------------------------------------

  const detailQuery = useQuery({
    queryKey: [
      ...QUERY_ROOT,
      activeAuditId,
      'detail',
      selectedDiagnosticId,
    ],

    queryFn: ({ signal }) =>
      apiRequest<DiagnosticDetailResponse>(
        `/audits/${encodeURIComponent(activeAuditId)}/diagnostics/${encodeURIComponent(selectedDiagnosticId)}`,
        {
          method: 'GET',
          signal,
        },
      ),

    enabled: Boolean(
      activeAuditId && selectedDiagnosticId,
    ),

    staleTime: 20_000,
  });

  const selectedDiagnostic =
    detailQuery.data?.diagnostic;

  // --------------------------------------------------------------------------
  // LOAD DIAGNOSTICS BY PAGE
  // --------------------------------------------------------------------------

  const pageDiagnosticsQuery = useQuery({
    queryKey: [
      ...QUERY_ROOT,
      activeAuditId,
      'page-diagnostics',
      pageId,
    ],

    queryFn: ({ signal }) =>
      apiRequest<DiagnosticsByPageResponse>(
        `/audits/${encodeURIComponent(activeAuditId)}/diagnostics/by-page/${encodeURIComponent(pageId)}`,
        {
          method: 'GET',

          query: {
            limit: 100,
            offset: 0,
          },

          signal,
        },
      ),

    enabled: Boolean(activeAuditId && pageId),
    staleTime: 20_000,
  });

  // --------------------------------------------------------------------------
  // LOAD DIAGNOSTICS BY RESOURCE
  // --------------------------------------------------------------------------

  const resourceDiagnosticsQuery = useQuery({
    queryKey: [
      ...QUERY_ROOT,
      activeAuditId,
      'resource-diagnostics',
      resourceId,
    ],

    queryFn: ({ signal }) =>
      apiRequest<DiagnosticsByResourceResponse>(
        `/audits/${encodeURIComponent(activeAuditId)}/diagnostics/by-resource/${encodeURIComponent(resourceId)}`,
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
      activeAuditId &&
      resourceId.trim() &&
      activeTab === 'resource',
    ),

    staleTime: 20_000,
  });

  // --------------------------------------------------------------------------
  // UPDATE DIAGNOSTIC STATUS
  //
  // Actual backend accepts exactly:
  // { status: "open" | "resolved" | "ignored" | "acknowledged" }
  //
  // No status note is sent because the actual request model
  // has extra="forbid".
  // --------------------------------------------------------------------------

  const statusMutation = useMutation({
    mutationFn: ({
      diagnosticId,
      status,
    }: {
      diagnosticId: string;
      status: string;
    }) =>
      apiRequest<DiagnosticStatusResponse>(
        `/audits/${encodeURIComponent(activeAuditId)}/diagnostics/${encodeURIComponent(diagnosticId)}/status`,
        {
          method: 'PATCH',

          body: {
            status,
          },
        },
      ),

    onSuccess: async (response) => {
      setSelectedStatus(response.diagnostic.status ?? '');

      await Promise.all([
        queryClient.invalidateQueries({
          queryKey: [
            ...QUERY_ROOT,
            activeAuditId,
            'summary',
          ],
        }),

        queryClient.invalidateQueries({
          queryKey: [
            ...QUERY_ROOT,
            activeAuditId,
            'list',
          ],
        }),

        queryClient.invalidateQueries({
          queryKey: [
            ...QUERY_ROOT,
            activeAuditId,
            'detail',
            response.diagnostic.diagnostic_id,
          ],
        }),

        queryClient.invalidateQueries({
          queryKey: [
            ...QUERY_ROOT,
            activeAuditId,
            'page-diagnostics',
          ],
        }),

        queryClient.invalidateQueries({
          queryKey: [
            ...QUERY_ROOT,
            activeAuditId,
            'resource-diagnostics',
          ],
        }),
      ]);
    },
  });

  // --------------------------------------------------------------------------
  // SUMMARY METRICS
  // --------------------------------------------------------------------------

  const summary = summaryQuery.data;

  const summaryMetrics = useMemo(() => {
    const bySeverity = summary?.by_severity ?? {};

    return {
      total: summary?.total ?? 0,

      critical: bySeverity.critical ?? 0,

      errors: bySeverity.error ?? 0,

      warnings: bySeverity.warning ?? 0,

      blocked: summary?.blocked ?? 0,

      partial: summary?.partial ?? 0,

      retryable: summary?.retryable ?? 0,
    };
  }, [summary]);

  // --------------------------------------------------------------------------
  // EVENT HANDLERS
  // --------------------------------------------------------------------------

  function resetOffset() {
    setOffset(0);
  }

  function changeAudit(nextAuditId: string) {
    setAuditId(nextAuditId);

    setSearchInput('');
    setSearch('');

    setSeverity('');
    setCategory('');
    setStage('');
    setTrackingStatus('');
    setOutcome('');
    setSource('');

    setPageId('');
    setResourceId('');
    setUrl('');

    setBlocked('');
    setPartial('');
    setRetryable('');

    setSortBy('first_seen_at');
    setSortOrder('desc');

    setLimit(DEFAULT_PAGE_SIZE);
    setOffset(0);

    setSelectedDiagnosticId('');
    setSelectedStatus('');

    setActiveTab('all');
  }

  function applySearch() {
    setSearch(searchInput.trim());
    resetOffset();
  }

  function clearFilters() {
    setSearchInput('');
    setSearch('');

    setSeverity('');
    setCategory('');
    setStage('');
    setTrackingStatus('');
    setOutcome('');
    setSource('');

    setPageId('');
    setResourceId('');
    setUrl('');

    setBlocked('');
    setPartial('');
    setRetryable('');

    setSortBy('first_seen_at');
    setSortOrder('desc');

    resetOffset();
  }

  function openDiagnostic(
    diagnostic: DiagnosticRecord,
  ) {
    setSelectedDiagnosticId(
      diagnostic.diagnostic_id,
    );

    setSelectedStatus(getStatus(diagnostic));

    setActiveTab('details');
  }

  function refresh() {
    void auditsQuery.refetch();

    if (activeAuditId) {
      void summaryQuery.refetch();
      void diagnosticsQuery.refetch();
      void pagesQuery.refetch();
    }

    if (selectedDiagnosticId) {
      void detailQuery.refetch();
    }

    if (pageId) {
      void pageDiagnosticsQuery.refetch();
    }

    if (
      resourceId.trim() &&
      activeTab === 'resource'
    ) {
      void resourceDiagnosticsQuery.refetch();
    }
  }

  // ==========================================================================
  // INITIAL LOADING AND ERRORS
  // ==========================================================================

  if (auditsQuery.isLoading && !auditsQuery.data) {
    return (
      <main className="mx-auto max-w-[1600px] space-y-5 p-5 sm:p-7">
        <div className="h-8 w-56 animate-pulse rounded bg-slate-200" />

        <div className="grid grid-cols-1 gap-3 sm:grid-cols-4">
          {[1, 2, 3, 4].map((item) => (
            <div
              key={item}
              className="h-28 animate-pulse rounded-xl bg-slate-100"
            />
          ))}
        </div>

        <div className="h-64 animate-pulse rounded-xl bg-slate-100" />
      </main>
    );
  }

  if (auditsQuery.isError && !auditsQuery.data) {
    return (
      <main className="mx-auto max-w-[1600px] p-5 sm:p-7">
        <h1 className="mb-5 text-2xl font-semibold text-slate-900">
          Diagnostics
        </h1>

        <ErrorNotice
          error={auditsQuery.error}
          retry={() => void auditsQuery.refetch()}
        />
      </main>
    );
  }

  // ==========================================================================
  // MAIN PAGE
  // ==========================================================================

  return (
    <main className="mx-auto w-full max-w-[1600px] space-y-5 p-5 sm:p-7">

      {/* ------------------------------------------------------------------ */}
      {/* HEADER */}
      {/* ------------------------------------------------------------------ */}

      <header className="flex flex-col justify-between gap-4 sm:flex-row sm:items-start">
        <div className="flex items-center gap-3">
          <div className="flex h-11 w-11 items-center justify-center rounded-xl bg-orange-50 text-orange-600">
            <Activity size={22} />
          </div>

          <div>
            <h1 className="text-2xl font-semibold tracking-tight text-slate-900">
              Diagnostics
            </h1>

            <p className="mt-1 text-xs text-slate-500">
              Investigate crawl, network, extraction and application diagnostics.
            </p>
          </div>
        </div>

        <button
          type="button"
          onClick={refresh}
          disabled={
            auditsQuery.isFetching ||
            diagnosticsQuery.isFetching ||
            summaryQuery.isFetching
          }
          className="inline-flex h-9 items-center justify-center gap-2 rounded-lg border border-slate-200 bg-white px-3 text-xs font-semibold text-slate-600 hover:bg-slate-50 disabled:opacity-50"
        >
          <RefreshCw
            size={14}
            className={
              diagnosticsQuery.isFetching
                ? 'animate-spin'
                : ''
            }
          />

          Refresh
        </button>
      </header>

      {/* ------------------------------------------------------------------ */}
      {/* ARCHITECTURE NOTICE */}
      {/* ------------------------------------------------------------------ */}

      <div className="rounded-lg border border-orange-200 bg-orange-50/60 p-4">
        <div className="flex items-start gap-3">
          <ShieldAlert
            size={17}
            className="mt-0.5 shrink-0 text-orange-700"
          />

          <div>
            <p className="text-xs font-semibold text-orange-900">
              Operational diagnostics are separate from SEO findings
            </p>

            <p className="mt-1 text-[11px] leading-5 text-orange-800">
              These records describe crawl operations, network activity,
              extraction failures and application behavior. They are not
              automatically classified as confirmed SEO issues. A failed
              fetch or parser warning must not be counted as an SEO defect
              without separate evidence and classification.
            </p>
          </div>
        </div>
      </div>

      {/* ------------------------------------------------------------------ */}
      {/* AUDIT SELECTOR */}
      {/* ------------------------------------------------------------------ */}

      <Panel className="p-4 sm:p-5">
        <div className="mb-3 flex items-center gap-2">
          <Activity
            size={15}
            className="text-slate-500"
          />

          <h2 className="text-sm font-semibold text-slate-900">
            Selected audit
          </h2>
        </div>

        {audits.length === 0 ? (
          <EmptyState
            title="No saved audits"
            description="Run or import an audit before reviewing its diagnostics."
          />
        ) : (
          <>
            <label
              htmlFor="diagnostics-audit"
              className="mb-2 block text-xs font-semibold text-slate-700"
            >
              Website audit
            </label>

            <select
              id="diagnostics-audit"
              value={activeAuditId}
              onChange={(event) =>
                changeAudit(event.target.value)
              }
              className="h-10 w-full rounded-lg border border-slate-200 bg-white px-3 text-xs text-slate-700 outline-none focus:border-blue-400 focus:ring-2 focus:ring-blue-100"
            >
              {audits.map((audit) => (
                <option
                  key={audit.audit_id}
                  value={audit.audit_id}
                >
                  {getAuditTitle(audit)} — {audit.audit_id}
                </option>
              ))}
            </select>

            {activeAudit && (
              <div className="mt-3 flex flex-wrap items-center justify-between gap-2 border-t border-slate-100 pt-3">
                <span className="break-all text-xs text-slate-600">
                  {getAuditTitle(activeAudit)}
                </span>

                <div className="flex flex-wrap gap-2">
                  <span className="rounded-full bg-slate-100 px-2.5 py-1 text-[10px] font-semibold text-slate-600">
                    {formatLabel(activeAudit.status)}
                  </span>

                  {activeAudit.archived && (
                    <span className="rounded-full bg-amber-100 px-2.5 py-1 text-[10px] font-semibold text-amber-800">
                      Archived
                    </span>
                  )}
                </div>
              </div>
            )}
          </>
        )}
      </Panel>

      {!activeAuditId ? (
        <EmptyState
          title="Select an audit"
          description="Choose an audit to load its operational diagnostics."
        />
      ) : (
        <>
          {/* -------------------------------------------------------------- */}
          {/* SUMMARY */}
          {/* -------------------------------------------------------------- */}

          {summaryQuery.isError && (
            <ErrorNotice
              error={summaryQuery.error}
              retry={() => void summaryQuery.refetch()}
            />
          )}

          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 xl:grid-cols-4">
            <Metric
              label="Total diagnostics"
              value={formatNumber(summaryMetrics.total)}
              description="All stored operational diagnostic records."
              icon={<Activity size={18} />}
            />

            <Metric
              label="Critical diagnostics"
              value={formatNumber(summaryMetrics.critical)}
              description="Records classified with critical severity."
              icon={<AlertOctagon size={18} />}
            />

            <Metric
              label="Errors"
              value={formatNumber(summaryMetrics.errors)}
              description="Operational errors requiring investigation."
              icon={<AlertCircle size={18} />}
            />

            <Metric
              label="Warnings"
              value={formatNumber(summaryMetrics.warnings)}
              description="Operational warnings recorded by the system."
              icon={<AlertTriangle size={18} />}
            />
          </div>

          {/* -------------------------------------------------------------- */}
          {/* OPERATIONAL FLAGS */}
          {/* -------------------------------------------------------------- */}

          <Panel>
            <div className="border-b border-slate-100 px-4 py-4 sm:px-5">
              <h2 className="text-sm font-semibold text-slate-900">
                Operational conditions
              </h2>

              <p className="mt-1 text-[11px] text-slate-500">
                Counts supplied by the diagnostics summary endpoint.
              </p>
            </div>

            {summaryQuery.isLoading && !summary ? (
              <Loading label="Loading operational statistics..." />
            ) : summary ? (
              <div className="grid grid-cols-1 gap-3 p-4 sm:grid-cols-3">
                <div className="rounded-lg border border-orange-200 bg-orange-50/50 p-4">
                  <div className="flex items-center justify-between gap-2">
                    <p className="text-xs font-semibold text-orange-900">
                      Blocked operations
                    </p>

                    <Ban
                      size={17}
                      className="text-orange-700"
                    />
                  </div>

                  <p className="mt-2 text-2xl font-semibold text-orange-900">
                    {formatNumber(summaryMetrics.blocked)}
                  </p>

                  <p className="mt-1 text-[10px] text-orange-800">
                    Operations explicitly recorded as blocked.
                  </p>
                </div>

                <div className="rounded-lg border border-amber-200 bg-amber-50/50 p-4">
                  <div className="flex items-center justify-between gap-2">
                    <p className="text-xs font-semibold text-amber-900">
                      Partial operations
                    </p>

                    <Timer
                      size={17}
                      className="text-amber-700"
                    />
                  </div>

                  <p className="mt-2 text-2xl font-semibold text-amber-900">
                    {formatNumber(summaryMetrics.partial)}
                  </p>

                  <p className="mt-1 text-[10px] text-amber-800">
                    Operations that produced partial results.
                  </p>
                </div>

                <div className="rounded-lg border border-blue-200 bg-blue-50/50 p-4">
                  <div className="flex items-center justify-between gap-2">
                    <p className="text-xs font-semibold text-blue-900">
                      Retryable operations
                    </p>

                    <RefreshCw
                      size={17}
                      className="text-blue-700"
                    />
                  </div>

                  <p className="mt-2 text-2xl font-semibold text-blue-900">
                    {formatNumber(summaryMetrics.retryable)}
                  </p>

                  <p className="mt-1 text-[10px] text-blue-800">
                    Diagnostics explicitly marked as retryable.
                  </p>
                </div>
              </div>
            ) : (
              <EmptyState
                title="Summary unavailable"
                description="The diagnostics summary endpoint did not return data."
              />
            )}
          </Panel>

          {/* -------------------------------------------------------------- */}
          {/* BREAKDOWNS */}
          {/* -------------------------------------------------------------- */}

          {summary && (
            <div className="grid grid-cols-1 gap-4 xl:grid-cols-2">
              <Panel>
                <div className="border-b border-slate-100 px-4 py-4">
                  <h2 className="text-xs font-semibold text-slate-900">
                    Severity breakdown
                  </h2>
                </div>

                <div className="space-y-3 p-4">
                  {SEVERITIES.map((item) => {
                    const count =
                      summary.by_severity?.[item] ?? 0;

                    const total = Math.max(
                      1,
                      summary.total,
                    );

                    const percentage = Math.min(
                      100,
                      (count / total) * 100,
                    );

                    return (
                      <div key={item}>
                        <div className="mb-1 flex items-center justify-between">
                          <span className="text-[11px] font-medium text-slate-600">
                            {formatLabel(item)}
                          </span>

                          <span className="text-[11px] font-semibold tabular-nums text-slate-800">
                            {formatNumber(count)}
                          </span>
                        </div>

                        <div className="h-2 overflow-hidden rounded-full bg-slate-100">
                          <div
                            className="h-full rounded-full bg-slate-500"
                            style={{
                              width: `${percentage}%`,
                            }}
                          />
                        </div>
                      </div>
                    );
                  })}
                </div>
              </Panel>

              <Panel>
                <div className="border-b border-slate-100 px-4 py-4">
                  <h2 className="text-xs font-semibold text-slate-900">
                    Lifecycle status breakdown
                  </h2>
                </div>

                <div className="space-y-3 p-4">
                  {DIAGNOSTIC_STATUSES.map((item) => {
                    const count =
                      summary.by_status?.[item] ?? 0;

                    const total = Math.max(
                      1,
                      summary.total,
                    );

                    const percentage = Math.min(
                      100,
                      (count / total) * 100,
                    );

                    return (
                      <div key={item}>
                        <div className="mb-1 flex items-center justify-between">
                          <span className="text-[11px] font-medium text-slate-600">
                            {formatLabel(item)}
                          </span>

                          <span className="text-[11px] font-semibold tabular-nums text-slate-800">
                            {formatNumber(count)}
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
                  })}
                </div>
              </Panel>

              <Panel>
                <div className="border-b border-slate-100 px-4 py-4">
                  <h2 className="text-xs font-semibold text-slate-900">
                    Pipeline stage breakdown
                  </h2>
                </div>

                <div className="space-y-2 p-4">
                  {Object.entries(summary.by_stage ?? {})
                    .sort((a, b) => b[1] - a[1])
                    .map(([name, count]) => (
                      <div
                        key={name}
                        className="flex items-center justify-between gap-3 rounded-lg bg-slate-50 px-3 py-2"
                      >
                        <span className="text-[11px] text-slate-600">
                          {formatLabel(name)}
                        </span>

                        <span className="text-[11px] font-semibold tabular-nums text-slate-800">
                          {formatNumber(count)}
                        </span>
                      </div>
                    ))}

                  {Object.keys(summary.by_stage ?? {}).length === 0 && (
                    <p className="text-xs text-slate-500">
                      No stage statistics recorded.
                    </p>
                  )}
                </div>
              </Panel>

              <Panel>
                <div className="border-b border-slate-100 px-4 py-4">
                  <h2 className="text-xs font-semibold text-slate-900">
                    Operation outcome breakdown
                  </h2>
                </div>

                <div className="space-y-2 p-4">
                  {Object.entries(summary.by_outcome ?? {})
                    .sort((a, b) => b[1] - a[1])
                    .map(([name, count]) => (
                      <div
                        key={name}
                        className="flex items-center justify-between gap-3 rounded-lg bg-slate-50 px-3 py-2"
                      >
                        <span className="text-[11px] text-slate-600">
                          {formatLabel(name)}
                        </span>

                        <span className="text-[11px] font-semibold tabular-nums text-slate-800">
                          {formatNumber(count)}
                        </span>
                      </div>
                    ))}

                  {Object.keys(summary.by_outcome ?? {}).length === 0 && (
                    <p className="text-xs text-slate-500">
                      No operation outcome statistics recorded.
                    </p>
                  )}
                </div>
              </Panel>
            </div>
          )}

          {/* -------------------------------------------------------------- */}
          {/* SEARCH AND FILTERS */}
          {/* -------------------------------------------------------------- */}

          <Panel>
            <div className="border-b border-slate-100 px-4 py-4 sm:px-5">
              <div className="flex items-center gap-2">
                <Filter size={15} className="text-slate-500" />

                <h2 className="text-sm font-semibold text-slate-900">
                  Find and filter diagnostics
                </h2>
              </div>

              <p className="mt-1 text-[11px] text-slate-500">
                All filters are passed to the existing server-side diagnostics endpoint.
              </p>
            </div>

            <div className="grid grid-cols-1 gap-3 p-4 sm:grid-cols-2 xl:grid-cols-4">

              {/* Search */}

              <label className="sm:col-span-2">
                <span className="mb-1.5 block text-[10px] font-semibold text-slate-500">
                  Search diagnostics
                </span>

                <div className="flex gap-2">
                  <div className="relative min-w-0 flex-1">
                    <Search
                      size={14}
                      className="absolute left-3 top-1/2 -translate-y-1/2 text-slate-400"
                    />

                    <input
                      value={searchInput}
                      maxLength={500}
                      onChange={(event) =>
                        setSearchInput(event.target.value)
                      }
                      onKeyDown={(event) => {
                        if (event.key === 'Enter') {
                          applySearch();
                        }
                      }}
                      placeholder="Search title, message, URL, error type..."
                      className="h-10 w-full rounded-lg border border-slate-200 pl-9 pr-3 text-xs outline-none focus:border-blue-400 focus:ring-2 focus:ring-blue-100"
                    />
                  </div>

                  <button
                    type="button"
                    onClick={applySearch}
                    className="h-10 rounded-lg bg-blue-600 px-4 text-xs font-semibold text-white hover:bg-blue-700"
                  >
                    Search
                  </button>
                </div>
              </label>

              {/* Severity */}

              <label>
                <span className="mb-1.5 block text-[10px] font-semibold text-slate-500">
                  Severity
                </span>

                <select
                  value={severity}
                  onChange={(event) => {
                    setSeverity(event.target.value);
                    resetOffset();
                  }}
                  className="h-10 w-full rounded-lg border border-slate-200 bg-white px-3 text-xs"
                >
                  <option value="">All severities</option>

                  {SEVERITIES.map((item) => (
                    <option key={item} value={item}>
                      {formatLabel(item)}
                    </option>
                  ))}
                </select>
              </label>

              {/* Stage */}

              <label>
                <span className="mb-1.5 block text-[10px] font-semibold text-slate-500">
                  Pipeline stage
                </span>

                <select
                  value={stage}
                  onChange={(event) => {
                    setStage(event.target.value);
                    resetOffset();
                  }}
                  className="h-10 w-full rounded-lg border border-slate-200 bg-white px-3 text-xs"
                >
                  <option value="">All stages</option>

                  {DIAGNOSTIC_STAGES.map((item) => (
                    <option key={item} value={item}>
                      {formatLabel(item)}
                    </option>
                  ))}
                </select>
              </label>

              {/* Outcome */}

              <label>
                <span className="mb-1.5 block text-[10px] font-semibold text-slate-500">
                  Operation outcome
                </span>

                <select
                  value={outcome}
                  onChange={(event) => {
                    setOutcome(event.target.value);
                    resetOffset();
                  }}
                  className="h-10 w-full rounded-lg border border-slate-200 bg-white px-3 text-xs"
                >
                  <option value="">All outcomes</option>

                  {OPERATION_OUTCOMES.map((item) => (
                    <option key={item} value={item}>
                      {formatLabel(item)}
                    </option>
                  ))}
                </select>
              </label>

              {/* Status */}

              <label>
                <span className="mb-1.5 block text-[10px] font-semibold text-slate-500">
                  Tracking status
                </span>

                <select
                  value={trackingStatus}
                  onChange={(event) => {
                    setTrackingStatus(event.target.value);
                    resetOffset();
                  }}
                  className="h-10 w-full rounded-lg border border-slate-200 bg-white px-3 text-xs"
                >
                  <option value="">All statuses</option>

                  {DIAGNOSTIC_STATUSES.map((item) => (
                    <option key={item} value={item}>
                      {formatLabel(item)}
                    </option>
                  ))}
                </select>
              </label>

              {/* Category */}

              <label>
                <span className="mb-1.5 block text-[10px] font-semibold text-slate-500">
                  Category
                </span>

                <input
                  value={category}
                  maxLength={128}
                  onChange={(event) =>
                    setCategory(event.target.value)
                  }
                  onKeyDown={(event) => {
                    if (event.key === 'Enter') {
                      resetOffset();
                    }
                  }}
                  placeholder="Diagnostic category"
                  className="h-10 w-full rounded-lg border border-slate-200 px-3 text-xs outline-none focus:border-blue-400"
                />
              </label>

              {/* Source */}

              <label>
                <span className="mb-1.5 block text-[10px] font-semibold text-slate-500">
                  Source / extractor
                </span>

                <input
                  value={source}
                  maxLength={128}
                  onChange={(event) =>
                    setSource(event.target.value)
                  }
                  onKeyDown={(event) => {
                    if (event.key === 'Enter') {
                      resetOffset();
                    }
                  }}
                  placeholder="Source component"
                  className="h-10 w-full rounded-lg border border-slate-200 px-3 text-xs outline-none focus:border-blue-400"
                />
              </label>

              {/* Page */}

              <label>
                <span className="mb-1.5 block text-[10px] font-semibold text-slate-500">
                  Affected page
                </span>

                <select
                  value={pageId}
                  onChange={(event) => {
                    setPageId(event.target.value);
                    resetOffset();
                  }}
                  className="h-10 w-full rounded-lg border border-slate-200 bg-white px-3 text-xs"
                >
                  <option value="">All pages</option>

                  {pages.map((page) => (
                    <option
                      key={page.page_id}
                      value={page.page_id}
                    >
                      {getPageUrl(page)}
                    </option>
                  ))}
                </select>
              </label>

              {/* Resource */}

              <label>
                <span className="mb-1.5 block text-[10px] font-semibold text-slate-500">
                  Resource ID
                </span>

                <input
                  value={resourceId}
                  maxLength={256}
                  onChange={(event) =>
                    setResourceId(event.target.value)
                  }
                  placeholder="Resource identifier"
                  className="h-10 w-full rounded-lg border border-slate-200 px-3 text-xs outline-none focus:border-blue-400"
                />
              </label>

              {/* URL */}

              <label>
                <span className="mb-1.5 block text-[10px] font-semibold text-slate-500">
                  Affected URL
                </span>

                <input
                  value={url}
                  maxLength={2048}
                  onChange={(event) =>
                    setUrl(event.target.value)
                  }
                  placeholder="Exact diagnostic URL"
                  className="h-10 w-full rounded-lg border border-slate-200 px-3 text-xs outline-none focus:border-blue-400"
                />
              </label>

              {/* Blocked */}

              <label>
                <span className="mb-1.5 block text-[10px] font-semibold text-slate-500">
                  Blocked operations
                </span>

                <select
                  value={blocked}
                  onChange={(event) => {
                    setBlocked(event.target.value);
                    resetOffset();
                  }}
                  className="h-10 w-full rounded-lg border border-slate-200 bg-white px-3 text-xs"
                >
                  <option value="">All</option>
                  <option value="true">Blocked only</option>
                  <option value="false">Not blocked</option>
                </select>
              </label>

              {/* Partial */}

              <label>
                <span className="mb-1.5 block text-[10px] font-semibold text-slate-500">
                  Partial results
                </span>

                <select
                  value={partial}
                  onChange={(event) => {
                    setPartial(event.target.value);
                    resetOffset();
                  }}
                  className="h-10 w-full rounded-lg border border-slate-200 bg-white px-3 text-xs"
                >
                  <option value="">All</option>
                  <option value="true">Partial only</option>
                  <option value="false">Not partial</option>
                </select>
              </label>

              {/* Retryable */}

              <label>
                <span className="mb-1.5 block text-[10px] font-semibold text-slate-500">
                  Retryable operations
                </span>

                <select
                  value={retryable}
                  onChange={(event) => {
                    setRetryable(event.target.value);
                    resetOffset();
                  }}
                  className="h-10 w-full rounded-lg border border-slate-200 bg-white px-3 text-xs"
                >
                  <option value="">All</option>
                  <option value="true">Retryable only</option>
                  <option value="false">Not retryable</option>
                </select>
              </label>

              {/* Sort */}

              <label>
                <span className="mb-1.5 block text-[10px] font-semibold text-slate-500">
                  Sort by
                </span>

                <select
                  value={sortBy}
                  onChange={(event) => {
                    setSortBy(event.target.value);
                    resetOffset();
                  }}
                  className="h-10 w-full rounded-lg border border-slate-200 bg-white px-3 text-xs"
                >
                  {SORT_FIELDS.map((field) => (
                    <option
                      key={field.value}
                      value={field.value}
                    >
                      {field.label}
                    </option>
                  ))}
                </select>
              </label>

              {/* Sort order */}

              <label>
                <span className="mb-1.5 block text-[10px] font-semibold text-slate-500">
                  Sort order
                </span>

                <select
                  value={sortOrder}
                  onChange={(event) => {
                    setSortOrder(
                      event.target.value as 'asc' | 'desc',
                    );

                    resetOffset();
                  }}
                  className="h-10 w-full rounded-lg border border-slate-200 bg-white px-3 text-xs"
                >
                  <option value="desc">Descending</option>
                  <option value="asc">Ascending</option>
                </select>
              </label>

              {/* Clear */}

              <div className="flex items-end">
                <button
                  type="button"
                  onClick={clearFilters}
                  className="inline-flex h-10 w-full items-center justify-center gap-2 rounded-lg border border-slate-200 px-3 text-xs font-semibold text-slate-600 hover:bg-slate-50"
                >
                  <X size={13} />
                  Clear filters
                </button>
              </div>
            </div>

            <div className="flex flex-wrap items-center gap-2 border-t border-slate-100 px-4 py-3 text-[10px] text-slate-500">
              <Filter size={13} />

              <span>
                {formatNumber(totalDiagnostics)} matching diagnostics
              </span>

              {severity && (
                <span className="rounded-full bg-slate-100 px-2 py-1">
                  Severity: {formatLabel(severity)}
                </span>
              )}

              {stage && (
                <span className="rounded-full bg-slate-100 px-2 py-1">
                  Stage: {formatLabel(stage)}
                </span>
              )}

              {outcome && (
                <span className="rounded-full bg-slate-100 px-2 py-1">
                  Outcome: {formatLabel(outcome)}
                </span>
              )}

              {trackingStatus && (
                <span className="rounded-full bg-slate-100 px-2 py-1">
                  Status: {formatLabel(trackingStatus)}
                </span>
              )}
            </div>
          </Panel>

          {/* -------------------------------------------------------------- */}
          {/* DIAGNOSTICS EXPLORER */}
          {/* -------------------------------------------------------------- */}

          <Panel>
            <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-200 px-4 py-4 sm:px-5">
              <div>
                <h2 className="text-sm font-semibold text-slate-900">
                  Diagnostics explorer
                </h2>

                <p className="mt-1 text-xs text-slate-500">
                  Inspect operational records, evidence and lifecycle status.
                </p>
              </div>

              <div className="flex flex-wrap gap-2">
                {([
                  ['all', 'All diagnostics'],
                  ['details', 'Diagnostic details'],
                  ['page', 'By page'],
                  ['resource', 'By resource'],
                ] as const).map(([value, label]) => (
                  <button
                    key={value}
                    type="button"
                    onClick={() => setActiveTab(value)}
                    className={`rounded-lg px-3 py-2 text-[10px] font-semibold ${
                      activeTab === value
                        ? 'bg-blue-600 text-white'
                        : 'border border-slate-200 text-slate-600 hover:bg-slate-50'
                    }`}
                  >
                    {label}
                  </button>
                ))}
              </div>
            </div>

            {/* ========================================================== */}
            {/* ALL DIAGNOSTICS */}
            {/* ========================================================== */}

            {activeTab === 'all' && (
              <>
                {diagnosticsQuery.isLoading &&
                !diagnosticsQuery.data ? (
                  <Loading label="Loading diagnostic records..." />
                ) : diagnosticsQuery.isError ? (
                  <ErrorNotice
                    error={diagnosticsQuery.error}
                    retry={() => void diagnosticsQuery.refetch()}
                  />
                ) : diagnostics.length === 0 ? (
                  <EmptyState
                    title="No diagnostics found"
                    description="No diagnostic records match the selected filters. Clear the filters or select another audit."
                    icon={<ShieldCheck size={22} />}
                  />
                ) : (
                  <>
                    <div className="divide-y divide-slate-100">
                      {diagnostics.map((diagnostic) => {
                        const currentSeverity =
                          getSeverity(diagnostic);

                        const currentOutcome =
                          getOutcome(diagnostic);

                        const currentStatus =
                          getStatus(diagnostic);

                        return (
                          <article
                            key={diagnostic.diagnostic_id}
                            className="flex flex-col gap-3 px-4 py-4 hover:bg-slate-50/70 sm:flex-row sm:items-start sm:px-5"
                          >
                            <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-lg bg-slate-100 text-slate-600">
                              {severityIcon(currentSeverity)}
                            </div>

                            <div className="min-w-0 flex-1">
                              <div className="flex flex-wrap items-center gap-2">
                                <SeverityBadge
                                  severity={currentSeverity}
                                />

                                <StatusBadge
                                  status={currentStatus}
                                />

                                <OutcomeBadge
                                  outcome={currentOutcome}
                                />

                                <BooleanBadge
                                  label="Blocked"
                                  active={isTrue(diagnostic.blocked)}
                                />

                                <BooleanBadge
                                  label="Partial"
                                  active={isTrue(diagnostic.partial)}
                                />

                                <BooleanBadge
                                  label="Retryable"
                                  active={isTrue(diagnostic.retryable)}
                                />
                              </div>

                              <h3 className="mt-2 text-xs font-semibold leading-5 text-slate-900">
                                {getDiagnosticTitle(diagnostic)}
                              </h3>

                              <p className="mt-1 line-clamp-2 text-[11px] leading-5 text-slate-600">
                                {getDiagnosticMessage(diagnostic)}
                              </p>

                              <div className="mt-2 flex flex-wrap gap-x-4 gap-y-1 text-[10px] text-slate-500">
                                <span>
                                  Category: {formatLabel(diagnostic.category)}
                                </span>

                                <span>
                                  Code: {asText(diagnostic.code) ?? 'Not recorded'}
                                </span>

                                <span>
                                  Stage: {formatLabel(diagnostic.stage)}
                                </span>

                                <span>
                                  Source: {asText(diagnostic.source) ??
                                    asText(diagnostic.extractor) ??
                                    'Not recorded'}
                                </span>
                              </div>

                              <p className="mt-2 break-all text-[10px] text-slate-500">
                                {getDiagnosticUrl(diagnostic)}
                              </p>

                              <div className="mt-2 flex flex-wrap gap-x-4 gap-y-1 text-[10px] text-slate-400">
                                <span>
                                  ID: {diagnostic.diagnostic_id}
                                </span>

                                <span>
                                  Occurrences: {formatNumber(
                                    getOccurrenceCount(diagnostic),
                                  )}
                                </span>

                                <span>
                                  First seen: {formatDate(
                                    diagnostic.first_seen_at,
                                  )}
                                </span>

                                <span>
                                  Last seen: {formatDate(
                                    diagnostic.last_seen_at,
                                  )}
                                </span>
                              </div>
                            </div>

                            <button
                              type="button"
                              onClick={() =>
                                openDiagnostic(diagnostic)
                              }
                              className="inline-flex h-8 shrink-0 items-center justify-center gap-2 rounded-lg border border-slate-200 px-3 text-[10px] font-semibold text-blue-700 hover:bg-blue-50"
                            >
                              <FileSearch size={13} />
                              Inspect
                            </button>
                          </article>
                        );
                      })}
                    </div>

                    <Pagination
                      total={totalDiagnostics}
                      limit={limit}
                      offset={offset}
                      onPage={setOffset}
                      onLimit={(next) => {
                        setLimit(next);
                        setOffset(0);
                      }}
                    />
                  </>
                )}
              </>
            )}

            {/* ========================================================== */}
            {/* DIAGNOSTIC DETAILS */}
            {/* ========================================================== */}

            {activeTab === 'details' && (
              <div className="space-y-5 p-4 sm:p-5">
                {!selectedDiagnosticId ? (
                  <EmptyState
                    title="No diagnostic selected"
                    description="Select Inspect on a diagnostic to view its full details."
                  />
                ) : detailQuery.isLoading ? (
                  <Loading label="Loading diagnostic details..." />
                ) : detailQuery.isError ? (
                  <ErrorNotice
                    error={detailQuery.error}
                    retry={() => void detailQuery.refetch()}
                  />
                ) : selectedDiagnostic ? (
                  <>
                    {/* Heading */}

                    <div className="flex flex-wrap items-start justify-between gap-3">
                      <div className="min-w-0">
                        <div className="flex flex-wrap items-center gap-2">
                          <SeverityBadge
                            severity={getSeverity(selectedDiagnostic)}
                          />

                          <StatusBadge
                            status={getStatus(selectedDiagnostic)}
                          />

                          <OutcomeBadge
                            outcome={getOutcome(selectedDiagnostic)}
                          />
                        </div>

                        <h3 className="mt-3 text-base font-semibold text-slate-900">
                          {getDiagnosticTitle(selectedDiagnostic)}
                        </h3>

                        <p className="mt-1 break-all text-[10px] text-slate-400">
                          {selectedDiagnostic.diagnostic_id}
                        </p>
                      </div>

                      <button
                        type="button"
                        onClick={() => {
                          setSelectedDiagnosticId('');
                          setActiveTab('all');
                        }}
                        className="inline-flex h-8 items-center gap-1 rounded-lg border border-slate-200 px-3 text-[10px] font-semibold text-slate-600"
                      >
                        <X size={13} />
                        Close
                      </button>
                    </div>

                    {/* Summary cards */}

                    <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 xl:grid-cols-4">
                      <Metric
                        label="Severity"
                        value={formatLabel(
                          getSeverity(selectedDiagnostic),
                        )}
                        description="Recorded operational severity."
                        icon={<AlertTriangle size={17} />}
                      />

                      <Metric
                        label="Operation outcome"
                        value={formatLabel(
                          getOutcome(selectedDiagnostic),
                        )}
                        description="Recorded result of the operation."
                        icon={<Activity size={17} />}
                      />

                      <Metric
                        label="Occurrences"
                        value={formatNumber(
                          getOccurrenceCount(selectedDiagnostic),
                        )}
                        description="Recorded occurrence count."
                        icon={<Clock size={17} />}
                      />

                      <Metric
                        label="Pipeline stage"
                        value={formatLabel(
                          getStage(selectedDiagnostic),
                        )}
                        description="Application pipeline stage."
                        icon={<ShieldCheck size={17} />}
                      />
                    </div>

                    {/* Description */}

                    <section className="rounded-lg border border-slate-200 p-4">
                      <h4 className="text-xs font-semibold text-slate-800">
                        Diagnostic message
                      </h4>

                      <p className="mt-2 whitespace-pre-wrap break-words text-xs leading-6 text-slate-600">
                        {getDiagnosticMessage(selectedDiagnostic)}
                      </p>
                    </section>

                    {/* Classification and source */}

                    <section>
                      <h4 className="mb-3 text-xs font-semibold text-slate-800">
                        Diagnostic classification and origin
                      </h4>

                      <div className="grid grid-cols-1 gap-2 sm:grid-cols-2 xl:grid-cols-3">
                        {[
                          [
                            'Category',
                            selectedDiagnostic.category,
                          ],
                          [
                            'Diagnostic code',
                            selectedDiagnostic.code,
                          ],
                          [
                            'Severity',
                            selectedDiagnostic.severity,
                          ],
                          [
                            'Pipeline stage',
                            selectedDiagnostic.stage,
                          ],
                          [
                            'Operation outcome',
                            selectedDiagnostic.operation_outcome,
                          ],
                          [
                            'Tracking status',
                            selectedDiagnostic.status,
                          ],
                          [
                            'Source component',
                            selectedDiagnostic.source,
                          ],
                          [
                            'Extractor',
                            selectedDiagnostic.extractor,
                          ],
                          [
                            'Error type',
                            selectedDiagnostic.error_type,
                          ],
                          [
                            'Crawl ID',
                            selectedDiagnostic.crawl_id,
                          ],
                        ].map(([label, value]) => (
                          <div
                            key={String(label)}
                            className="min-w-0 rounded-lg bg-slate-50 p-3"
                          >
                            <p className="text-[10px] font-semibold text-slate-500">
                              {String(label)}
                            </p>

                            <p className="mt-1 break-all text-[11px] leading-5 text-slate-800">
                              {asText(value) ?? 'Not recorded'}
                            </p>
                          </div>
                        ))}
                      </div>
                    </section>

                    {/* Affected entities */}

                    <section>
                      <h4 className="mb-3 text-xs font-semibold text-slate-800">
                        Affected entities
                      </h4>

                      <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
                        {[
                          [
                            'Affected URL',
                            selectedDiagnostic.url,
                          ],
                          [
                            'Page ID',
                            selectedDiagnostic.page_id,
                          ],
                          [
                            'Resource ID',
                            selectedDiagnostic.resource_id,
                          ],
                          [
                            'Audit ID',
                            selectedDiagnostic.audit_id,
                          ],
                        ].map(([label, value]) => (
                          <div
                            key={String(label)}
                            className="min-w-0 rounded-lg border border-slate-200 p-3"
                          >
                            <p className="text-[10px] font-semibold text-slate-500">
                              {String(label)}
                            </p>

                            <p className="mt-1 break-all text-[11px] leading-5 text-slate-800">
                              {asText(value) ?? 'Not recorded'}
                            </p>
                          </div>
                        ))}
                      </div>
                    </section>

                    {/* Operational flags */}

                    <section>
                      <h4 className="mb-3 text-xs font-semibold text-slate-800">
                        Operational characteristics
                      </h4>

                      <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
                        {[
                          {
                            label: 'Blocked',
                            value: isTrue(selectedDiagnostic.blocked),
                            description: 'Operation was explicitly blocked.',
                          },
                          {
                            label: 'Partial',
                            value: isTrue(selectedDiagnostic.partial),
                            description: 'Operation produced partial results.',
                          },
                          {
                            label: 'Retryable',
                            value: isTrue(selectedDiagnostic.retryable),
                            description: 'Operation is marked as retryable.',
                          },
                        ].map((item) => (
                          <div
                            key={item.label}
                            className="rounded-lg border border-slate-200 p-3"
                          >
                            <div className="flex items-center justify-between gap-2">
                              <p className="text-xs font-semibold text-slate-800">
                                {item.label}
                              </p>

                              <span
                                className={`rounded-full px-2 py-1 text-[10px] font-semibold ${
                                  item.value
                                    ? 'bg-orange-100 text-orange-800'
                                    : 'bg-slate-100 text-slate-600'
                                }`}
                              >
                                {item.value ? 'Yes' : 'No'}
                              </span>
                            </div>

                            <p className="mt-2 text-[10px] leading-5 text-slate-500">
                              {item.description}
                            </p>
                          </div>
                        ))}
                      </div>
                    </section>

                    {/* Evidence */}

                    <section>
                      <h4 className="mb-3 text-xs font-semibold text-slate-800">
                        Diagnostic evidence
                      </h4>

                      <div className="rounded-lg border border-slate-200 p-4">
                        <pre className="max-h-96 overflow-auto whitespace-pre-wrap break-all text-[10px] leading-5 text-slate-700">
                          {safeJson(
                            getRecordObject(
                              selectedDiagnostic.evidence,
                            ),
                          )}
                        </pre>

                        {Object.keys(
                          getRecordObject(
                            selectedDiagnostic.evidence,
                          ),
                        ).length === 0 && (
                          <p className="mt-2 text-[11px] text-slate-500">
                            No structured evidence was recorded.
                          </p>
                        )}
                      </div>
                    </section>

                    {/* Details */}

                    <section>
                      <h4 className="mb-3 text-xs font-semibold text-slate-800">
                        Diagnostic details
                      </h4>

                      <div className="rounded-lg border border-slate-200 p-4">
                        <pre className="max-h-96 overflow-auto whitespace-pre-wrap break-all text-[10px] leading-5 text-slate-700">
                          {safeJson(
                            getRecordObject(
                              selectedDiagnostic.details,
                            ),
                          )}
                        </pre>

                        {Object.keys(
                          getRecordObject(
                            selectedDiagnostic.details,
                          ),
                        ).length === 0 && (
                          <p className="mt-2 text-[11px] text-slate-500">
                            No additional structured details were recorded.
                          </p>
                        )}
                      </div>
                    </section>

                    {/* Tags */}

                    <section>
                      <h4 className="mb-3 text-xs font-semibold text-slate-800">
                        Diagnostic tags
                      </h4>

                      {selectedDiagnostic.tags?.length ? (
                        <div className="flex flex-wrap gap-2">
                          {selectedDiagnostic.tags.map(
                            (tag, index) => (
                              <span
                                key={`${tag}-${index}`}
                                className="rounded-full bg-slate-100 px-3 py-1.5 text-[10px] font-medium text-slate-700"
                              >
                                {tag}
                              </span>
                            ),
                          )}
                        </div>
                      ) : (
                        <p className="text-[11px] text-slate-500">
                          No tags recorded.
                        </p>
                      )}
                    </section>

                    {/* Additional payload */}

                    {selectedDiagnostic.payload &&
                      Object.keys(selectedDiagnostic.payload).length > 0 && (
                        <details className="rounded-lg border border-slate-200 p-4">
                          <summary className="cursor-pointer text-xs font-semibold text-slate-800">
                            Additional diagnostic payload
                          </summary>

                          <pre className="mt-3 max-h-96 overflow-auto whitespace-pre-wrap break-all rounded-lg bg-slate-950 p-3 text-[10px] leading-5 text-slate-100">
                            {safeJson(selectedDiagnostic.payload)}
                          </pre>
                        </details>
                      )}

                    {/* Timestamps */}

                    <section>
                      <h4 className="mb-3 text-xs font-semibold text-slate-800">
                        Occurrence history
                      </h4>

                      <div className="grid grid-cols-1 gap-2 sm:grid-cols-2 xl:grid-cols-3">
                        {[
                          [
                            'First seen',
                            selectedDiagnostic.first_seen_at,
                          ],
                          [
                            'Last seen',
                            selectedDiagnostic.last_seen_at,
                          ],
                          [
                            'Created',
                            selectedDiagnostic.created_at,
                          ],
                          [
                            'Updated',
                            selectedDiagnostic.updated_at,
                          ],
                        ].map(([label, value]) => (
                          <div
                            key={String(label)}
                            className="rounded-lg bg-slate-50 p-3"
                          >
                            <p className="text-[10px] font-semibold text-slate-500">
                              {String(label)}
                            </p>

                            <p className="mt-1 text-[11px] text-slate-800">
                              {formatDate(value)}
                            </p>
                          </div>
                        ))}
                      </div>
                    </section>

                    {/* Lifecycle management */}

                    <section className="rounded-xl border border-slate-200 p-4">
                      <div className="flex items-center gap-2">
                        <ShieldCheck
                          size={16}
                          className="text-slate-600"
                        />

                        <h4 className="text-xs font-semibold text-slate-800">
                          Diagnostic tracking
                        </h4>
                      </div>

                      <p className="mt-1 text-[11px] leading-5 text-slate-500">
                        Update the operational diagnostic lifecycle.
                        This action does not modify severity, stage,
                        operation outcome, evidence or the original message.
                      </p>

                      {activeAudit?.archived && (
                        <div className="mt-3 rounded-lg border border-amber-200 bg-amber-50 p-3 text-[11px] text-amber-800">
                          This audit is archived. Diagnostic status updates are disabled.
                        </div>
                      )}

                      <div className="mt-4 grid grid-cols-1 gap-3 sm:grid-cols-2">
                        <label>
                          <span className="mb-1.5 block text-[10px] font-semibold text-slate-500">
                            New tracking status
                          </span>

                          <select
                            value={
                              selectedStatus ||
                              getStatus(selectedDiagnostic)
                            }
                            onChange={(event) =>
                              setSelectedStatus(event.target.value)
                            }
                            disabled={
                              Boolean(activeAudit?.archived) ||
                              statusMutation.isPending
                            }
                            className="h-10 w-full rounded-lg border border-slate-200 bg-white px-3 text-xs"
                          >
                            {DIAGNOSTIC_STATUSES.map((item) => (
                              <option key={item} value={item}>
                                {formatLabel(item)}
                              </option>
                            ))}
                          </select>
                        </label>

                        <div>
                          <span className="mb-1.5 block text-[10px] font-semibold text-slate-500">
                            Current tracking status
                          </span>

                          <div className="flex h-10 items-center">
                            <StatusBadge
                              status={getStatus(selectedDiagnostic)}
                            />
                          </div>
                        </div>
                      </div>

                      {statusMutation.isError && (
                        <div
                          className="mt-3 rounded-lg border border-red-200 bg-red-50 p-3 text-[11px] text-red-700"
                          role="alert"
                        >
                          Status update failed:{' '}
                          {getErrorMessage(statusMutation.error)}
                        </div>
                      )}

                      {statusMutation.isSuccess && (
                        <div className="mt-3 flex items-center gap-2 rounded-lg border border-emerald-200 bg-emerald-50 p-3 text-[11px] text-emerald-800">
                          <Check size={14} />
                          Diagnostic status updated successfully.
                        </div>
                      )}

                      <div className="mt-4 flex justify-end">
                        <button
                          type="button"
                          disabled={
                            Boolean(activeAudit?.archived) ||
                            statusMutation.isPending ||
                            !selectedStatus ||
                            selectedStatus === getStatus(selectedDiagnostic)
                          }
                          onClick={() =>
                            statusMutation.mutate({
                              diagnosticId:
                                selectedDiagnostic.diagnostic_id,

                              status: selectedStatus,
                            })
                          }
                          className="inline-flex h-9 items-center justify-center gap-2 rounded-lg bg-blue-600 px-4 text-xs font-semibold text-white hover:bg-blue-700 disabled:cursor-not-allowed disabled:opacity-50"
                        >
                          {statusMutation.isPending ? (
                            <LoaderCircle
                              size={14}
                              className="animate-spin"
                            />
                          ) : (
                            <Check size={14} />
                          )}

                          Save diagnostic status
                        </button>
                      </div>
                    </section>
                  </>
                ) : (
                  <EmptyState
                    title="Diagnostic record unavailable"
                    description="The selected diagnostic was not returned by the detail endpoint."
                  />
                )}
              </div>
            )}

            {/* ========================================================== */}
            {/* DIAGNOSTICS BY PAGE */}
            {/* ========================================================== */}

            {activeTab === 'page' && (
              <div className="p-4 sm:p-5">
                <div className="mb-4">
                  <h3 className="text-xs font-semibold text-slate-800">
                    Diagnostics associated with a page
                  </h3>

                  <p className="mt-1 text-[11px] text-slate-500">
                    Retrieve operational diagnostics associated with an audited page.
                  </p>
                </div>

                {pagesQuery.isLoading ? (
                  <Loading label="Loading audited pages..." />
                ) : pagesQuery.isError ? (
                  <ErrorNotice
                    error={pagesQuery.error}
                    retry={() => void pagesQuery.refetch()}
                  />
                ) : (
                  <>
                    <label
                      htmlFor="diagnostics-page-select"
                      className="mb-2 block text-[10px] font-semibold text-slate-500"
                    >
                      Audited page
                    </label>

                    <select
                      id="diagnostics-page-select"
                      value={pageId}
                      onChange={(event) =>
                        setPageId(event.target.value)
                      }
                      className="h-10 w-full rounded-lg border border-slate-200 bg-white px-3 text-xs"
                    >
                      <option value="">
                        Select a crawled page
                      </option>

                      {pages.map((page) => (
                        <option
                          key={page.page_id}
                          value={page.page_id}
                        >
                          {getPageUrl(page)}
                        </option>
                      ))}
                    </select>

                    {pageId && (
                      <div className="mt-5">
                        {pageDiagnosticsQuery.isLoading ? (
                          <Loading label="Loading page diagnostics..." />
                        ) : pageDiagnosticsQuery.isError ? (
                          <ErrorNotice
                            error={pageDiagnosticsQuery.error}
                            retry={() =>
                              void pageDiagnosticsQuery.refetch()
                            }
                          />
                        ) : !pageDiagnosticsQuery.data?.items.length ? (
                          <EmptyState
                            title="No diagnostics associated with this page"
                            description="The page diagnostics endpoint returned no associated records."
                          />
                        ) : (
                          <>
                            <p className="mb-3 text-[11px] text-slate-500">
                              {formatNumber(
                                pageDiagnosticsQuery.data.total,
                              )}{' '}
                              associated diagnostics
                            </p>

                            <div className="space-y-3">
                              {pageDiagnosticsQuery.data.items.map(
                                (diagnostic) => (
                                  <article
                                    key={diagnostic.diagnostic_id}
                                    className="rounded-lg border border-slate-200 p-4"
                                  >
                                    <div className="flex flex-wrap items-center gap-2">
                                      <SeverityBadge
                                        severity={getSeverity(diagnostic)}
                                      />

                                      <StatusBadge
                                        status={getStatus(diagnostic)}
                                      />

                                      <OutcomeBadge
                                        outcome={getOutcome(diagnostic)}
                                      />
                                    </div>

                                    <h4 className="mt-2 text-xs font-semibold text-slate-800">
                                      {getDiagnosticTitle(diagnostic)}
                                    </h4>

                                    <p className="mt-1 text-[11px] leading-5 text-slate-500">
                                      {getDiagnosticMessage(diagnostic)}
                                    </p>

                                    <button
                                      type="button"
                                      onClick={() =>
                                        openDiagnostic(diagnostic)
                                      }
                                      className="mt-3 text-[10px] font-semibold text-blue-700 hover:underline"
                                    >
                                      Inspect diagnostic
                                    </button>
                                  </article>
                                ),
                              )}
                            </div>
                          </>
                        )}
                      </div>
                    )}
                  </>
                )}
              </div>
            )}

            {/* ========================================================== */}
            {/* DIAGNOSTICS BY RESOURCE */}
            {/* ========================================================== */}

            {activeTab === 'resource' && (
              <div className="p-4 sm:p-5">
                <div className="mb-4">
                  <h3 className="text-xs font-semibold text-slate-800">
                    Diagnostics associated with a resource
                  </h3>

                  <p className="mt-1 text-[11px] text-slate-500">
                    Retrieve operational diagnostics using the resource identifier.
                  </p>
                </div>

                <label
                  htmlFor="diagnostics-resource-id"
                  className="mb-2 block text-[10px] font-semibold text-slate-500"
                >
                  Resource ID
                </label>

                <div className="flex flex-col gap-2 sm:flex-row">
                  <input
                    id="diagnostics-resource-id"
                    value={resourceId}
                    maxLength={256}
                    onChange={(event) =>
                      setResourceId(event.target.value)
                    }
                    onKeyDown={(event) => {
                      if (event.key === 'Enter') {
                        void resourceDiagnosticsQuery.refetch();
                      }
                    }}
                    placeholder="Enter an existing resource ID"
                    className="h-10 min-w-0 flex-1 rounded-lg border border-slate-200 px-3 text-xs outline-none focus:border-blue-400"
                  />

                  <button
                    type="button"
                    disabled={!resourceId.trim()}
                    onClick={() =>
                      void resourceDiagnosticsQuery.refetch()
                    }
                    className="h-10 rounded-lg bg-blue-600 px-4 text-xs font-semibold text-white hover:bg-blue-700 disabled:opacity-50"
                  >
                    Load diagnostics
                  </button>
                </div>

                {resourceId.trim() && (
                  <div className="mt-5">
                    {resourceDiagnosticsQuery.isLoading ? (
                      <Loading label="Loading resource diagnostics..." />
                    ) : resourceDiagnosticsQuery.isError ? (
                      <ErrorNotice
                        error={resourceDiagnosticsQuery.error}
                        retry={() =>
                          void resourceDiagnosticsQuery.refetch()
                        }
                      />
                    ) : !resourceDiagnosticsQuery.data?.items.length ? (
                      <EmptyState
                        title="No diagnostics associated with this resource"
                        description="The resource diagnostics endpoint returned no associated records."
                      />
                    ) : (
                      <>
                        <p className="mb-3 text-[11px] text-slate-500">
                          {formatNumber(
                            resourceDiagnosticsQuery.data.total,
                          )}{' '}
                          associated diagnostics
                        </p>

                        <div className="space-y-3">
                          {resourceDiagnosticsQuery.data.items.map(
                            (diagnostic) => (
                              <article
                                key={diagnostic.diagnostic_id}
                                className="rounded-lg border border-slate-200 p-4"
                              >
                                <div className="flex flex-wrap items-center gap-2">
                                  <SeverityBadge
                                    severity={getSeverity(diagnostic)}
                                  />

                                  <StatusBadge
                                    status={getStatus(diagnostic)}
                                  />

                                  <OutcomeBadge
                                    outcome={getOutcome(diagnostic)}
                                  />
                                </div>

                                <h4 className="mt-2 text-xs font-semibold text-slate-800">
                                  {getDiagnosticTitle(diagnostic)}
                                </h4>

                                <p className="mt-1 text-[11px] leading-5 text-slate-500">
                                  {getDiagnosticMessage(diagnostic)}
                                </p>

                                <button
                                  type="button"
                                  onClick={() =>
                                    openDiagnostic(diagnostic)
                                  }
                                  className="mt-3 text-[10px] font-semibold text-blue-700 hover:underline"
                                >
                                  Inspect diagnostic
                                </button>
                              </article>
                            ),
                          )}
                        </div>
                      </>
                    )}
                  </div>
                )}
              </div>
            )}
          </Panel>

          {/* -------------------------------------------------------------- */}
          {/* EXPLANATION */}
          {/* -------------------------------------------------------------- */}

          <Panel className="p-4">
            <div className="flex items-start gap-3">
              <CircleHelp
                size={16}
                className="mt-0.5 shrink-0 text-slate-500"
              />

              <div>
                <h3 className="text-xs font-semibold text-slate-800">
                  Understanding operational diagnostics
                </h3>

                <p className="mt-1 text-[11px] leading-5 text-slate-500">
                  Severity describes the importance of an operational
                  event. Pipeline stage describes where it occurred.
                  Operation outcome describes what happened. Tracking
                  status describes its investigation lifecycle. Blocked,
                  partial and retryable are independent operational
                  properties. None of these properties automatically
                  establish an SEO issue.
                </p>
              </div>
            </div>
          </Panel>
        </>
      )}

      {/* ------------------------------------------------------------------ */}
      {/* FOOTER */}
      {/* ------------------------------------------------------------------ */}

      <footer className="flex flex-wrap items-center justify-between gap-2 border-t border-slate-200 pt-4 text-[10px] text-slate-400">
        <span className="inline-flex items-center gap-2">
          <ShieldCheck size={12} />
          Diagnostics · Operations · Extraction · Evidence
        </span>

        <span>SEO Auditor</span>
      </footer>
    </main>
  );
}

export default DiagnosticsPage;
