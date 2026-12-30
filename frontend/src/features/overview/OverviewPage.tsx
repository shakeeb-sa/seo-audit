
/**
 * SEO Auditor — Overview Page
 *
 * Execution Step 9: Dashboard Feature Pages
 *
 * Responsibilities:
 * - Display the selected audit overview.
 * - Retrieve saved audits from the FastAPI backend.
 * - Display audit status and target website.
 * - Display total crawled pages.
 * - Display confirmed SEO issues.
 * - Display opportunities and observations separately.
 * - Display extraction and crawl diagnostics.
 * - Display finding classifications and severity breakdowns.
 * - Display available audit coverage information.
 * - Display recent saved audits.
 * - Allow switching between saved audits.
 * - Refresh overview data through TanStack Query.
 *
 * Backend endpoints:
 * GET /api/audits
 * GET /api/audits/{audit_id}
 * GET /api/audits/{audit_id}/pages
 * GET /api/audits/{audit_id}/findings/summary
 * GET /api/audits/{audit_id}/diagnostics/summary
 *
 * Existing frontend dependencies:
 * - React 19
 * - TanStack Query v5
 * - Lucide React
 *
 * Security:
 * - Uses the existing centralized API client.
 * - Does not execute external website content.
 * - Does not fabricate missing audit statistics.
 * - Uses bounded API requests.
 */

import {
  useCallback,
  useEffect,
  useMemo,
  useState,
} from 'react';

import {
  useQuery,
  useQueryClient,
} from '@tanstack/react-query';

import {
  Activity,
  AlertCircle,
  AlertTriangle,
  ArrowDownRight,
  ArrowRight,
  ArrowUpRight,
  BarChart3,
  CheckCircle2,
  ChevronRight,
  Clock3,
  Database,
  FileSearch,
  Globe,
  Info,
  Layers3,
  RefreshCw,
  ShieldAlert,
  Target,
  TrendingUp,
  Wifi,
  XCircle,
} from 'lucide-react';

import {
  apiRequest,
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

const OVERVIEW_QUERY_KEY = [
  'overview',
] as const;

const AUDIT_LIST_LIMIT = 50;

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
  configuration?: Record<string, unknown>;
  coverage?: Record<string, unknown>;
  metadata?: Record<string, unknown>;
  archived?: boolean;
  database?: string;
}

interface AuditListResponse {
  items: AuditRecord[];
  total: number;
  limit: number;
  offset: number;
  has_more: boolean;
}

interface AuditDetailResponse {
  audit: AuditRecord;
}

interface PageListResponse {
  audit_id: string;
  items: unknown[];
  total: number;
  limit: number;
  offset: number;
  has_more: boolean;
}

interface FindingSummary {
  audit_id?: string;
  total: number;
  confirmed_issues: number;
  observations: number;
  opportunities: number;
  informational: number;
  diagnostics: number;
  unverified: number;
  by_type: Record<string, number>;
  by_severity: Record<string, number>;
  by_status: Record<string, number>;
}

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

// ============================================================
// GENERIC HELPERS
// ============================================================

function isRecord(
  value: unknown,
): value is Record<string, unknown> {
  return (
    typeof value === 'object' &&
    value !== null &&
    !Array.isArray(value)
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

function formatNumber(
  value: number | undefined,
): string {
  if (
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

function formatRelativeDate(
  value: string | null | undefined,
): string {
  if (!value) {
    return 'Date unavailable';
  }

  const date = new Date(value);

  if (Number.isNaN(date.getTime())) {
    return 'Date unavailable';
  }

  const difference =
    Date.now() - date.getTime();

  const seconds = Math.floor(
    difference / 1000,
  );

  if (seconds < 0) {
    return formatDate(value);
  }

  if (seconds < 60) {
    return 'Just now';
  }

  const minutes = Math.floor(
    seconds / 60,
  );

  if (minutes < 60) {
    return `${minutes} minutes ago`;
  }

  const hours = Math.floor(
    minutes / 60,
  );

  if (hours < 24) {
    return `${hours} hours ago`;
  }

  const days = Math.floor(
    hours / 24,
  );

  if (days < 30) {
    return `${days} days ago`;
  }

  return formatDate(value);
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

function getAuditDate(
  audit: AuditRecord,
): string | null {
  return (
    audit.updated_at ??
    audit.completed_at ??
    audit.started_at ??
    audit.created_at ??
    null
  );
}

function getCoverageEntries(
  coverage: Record<string, unknown> | undefined,
): Array<[string, string]> {
  if (!coverage) {
    return [];
  }

  return Object.entries(coverage)
    .filter(([, value]) => {
      return (
        typeof value === 'string' ||
        typeof value === 'number' ||
        typeof value === 'boolean'
      );
    })
    .map(([key, value]) => [
      formatLabel(key),
      typeof value === 'boolean'
        ? value
          ? 'Yes'
          : 'No'
        : String(value),
    ]);
}

// ============================================================
// AUDIT STATUS
// ============================================================

type StatusVariant =
  | 'success'
  | 'warning'
  | 'error'
  | 'neutral'
  | 'info';

function getStatusVariant(
  status: string | null | undefined,
): StatusVariant {
  const normalized =
    status?.toLowerCase() ?? '';

  if (
    [
      'completed',
      'complete',
      'success',
      'finished',
    ].includes(normalized)
  ) {
    return 'success';
  }

  if (
    [
      'running',
      'crawling',
      'analyzing',
      'queued',
      'pending',
    ].includes(normalized)
  ) {
    return 'info';
  }

  if (
    [
      'failed',
      'error',
      'cancelled',
    ].includes(normalized)
  ) {
    return 'error';
  }

  if (
    [
      'partial',
      'partially_completed',
    ].includes(normalized)
  ) {
    return 'warning';
  }

  return 'neutral';
}

function getStatusLabel(
  status: string | null | undefined,
): string {
  if (!status) {
    return 'Unknown';
  }

  return formatLabel(status);
}

// ============================================================
// VISUAL COMPONENTS
// ============================================================

interface SectionHeaderProps {
  title: string;
  description?: string;
  action?: React.ReactNode;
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
// STATUS BADGE
// ============================================================

interface StatusBadgeProps {
  status?: string | null;
}

function StatusBadge({
  status,
}: StatusBadgeProps) {
  const variant = getStatusVariant(status);

  const classes: Record<
    StatusVariant,
    string
  > = {
    success:
      'bg-green-50 text-green-700 ring-green-200',

    warning:
      'bg-amber-50 text-amber-700 ring-amber-200',

    error:
      'bg-red-50 text-red-700 ring-red-200',

    neutral:
      'bg-slate-100 text-slate-600 ring-slate-200',

    info:
      'bg-blue-50 text-blue-700 ring-blue-200',
  };

  return (
    <span
      className={[
        'inline-flex items-center rounded-full',
        'px-2.5 py-1 text-[10px] font-semibold',
        'ring-1 ring-inset',
        classes[variant],
      ].join(' ')}
    >
      {getStatusLabel(status)}
    </span>
  );
}

// ============================================================
// METRIC CARD
// ============================================================

interface MetricCardProps {
  label: string;
  value: number | undefined;
  description: string;
  icon: React.ReactNode;
  loading?: boolean;
  variant?: 'default' | 'danger' | 'warning' | 'success';
}

function MetricCard({
  label,
  value,
  description,
  icon,
  loading = false,
  variant = 'default',
}: MetricCardProps) {
  const iconClasses = {
    default: 'bg-blue-50 text-blue-600',
    danger: 'bg-red-50 text-red-600',
    warning: 'bg-amber-50 text-amber-600',
    success: 'bg-green-50 text-green-600',
  };

  return (
    <div className="min-w-0 rounded-xl border border-slate-200 bg-white p-4 shadow-sm transition-shadow hover:shadow-md">
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0">
          <p className="text-xs font-medium text-slate-500">
            {label}
          </p>

          <p className="mt-3 text-2xl font-semibold tracking-tight text-slate-900">
            {loading
              ? '...'
              : formatNumber(value)}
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
// BREAKDOWN PANEL
// ============================================================

interface BreakdownPanelProps {
  title: string;
  description: string;
  values: Record<string, number> | undefined;
  emptyMessage: string;
  loading?: boolean;
}

function BreakdownPanel({
  title,
  description,
  values,
  emptyMessage,
  loading = false,
}: BreakdownPanelProps) {
  const entries = useMemo(
    () =>
      Object.entries(values ?? {})
        .filter(([, value]) =>
          Number.isFinite(value),
        )
        .sort(
          ([, a], [, b]) => b - a,
        ),

    [values],
  );

  const total = entries.reduce(
    (sum, [, value]) => sum + value,
    0,
  );

  return (
    <section className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
      <SectionHeader
        title={title}
        description={description}
      />

      {loading ? (
        <div className="space-y-3">
          {[1, 2, 3].map((item) => (
            <div
              key={item}
              className="h-8 animate-pulse rounded-lg bg-slate-100"
            />
          ))}
        </div>
      ) : entries.length === 0 ? (
        <div className="rounded-lg border border-dashed border-slate-200 p-5 text-center">
          <Info
            size={19}
            className="mx-auto text-slate-400"
          />

          <p className="mt-2 text-xs text-slate-500">
            {emptyMessage}
          </p>
        </div>
      ) : (
        <div className="space-y-4">
          {entries.map(([key, value]) => {
            const percentage =
              total > 0
                ? (value / total) * 100
                : 0;

            return (
              <div key={key}>
                <div className="mb-2 flex items-center justify-between gap-3">
                  <span className="min-w-0 truncate text-xs font-medium text-slate-600">
                    {formatLabel(key)}
                  </span>

                  <span className="shrink-0 text-xs font-semibold tabular-nums text-slate-800">
                    {formatNumber(value)}
                  </span>
                </div>

                <div
                  className="h-2 overflow-hidden rounded-full bg-slate-100"
                  role="progressbar"
                  aria-label={formatLabel(key)}
                  aria-valuenow={value}
                  aria-valuemin={0}
                  aria-valuemax={total}
                >
                  <div
                    className="h-full rounded-full bg-blue-500 transition-all"
                    style={{
                      width: `${percentage}%`,
                    }}
                  />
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
// AUDIT DETAILS PANEL
// ============================================================

interface AuditDetailsProps {
  audit: AuditRecord;
}

function AuditDetails({
  audit,
}: AuditDetailsProps) {
  const details = [
    {
      label: 'Audit ID',
      value: audit.audit_id,
      icon: <Database size={14} />,
    },
    {
      label: 'Created',
      value: formatDate(audit.created_at),
      icon: <Clock3 size={14} />,
    },
    {
      label: 'Started',
      value: formatDate(audit.started_at),
      icon: <Activity size={14} />,
    },
    {
      label: 'Completed',
      value: formatDate(audit.completed_at),
      icon: <CheckCircle2 size={14} />,
    },
    {
      label: 'Archive',
      value: audit.archived
        ? 'Archived'
        : 'Active',
      icon: <Layers3 size={14} />,
    },
  ];

  return (
    <section className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
      <SectionHeader
        title="Audit information"
        description="Details retrieved from the selected audit archive."
      />

      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-3">
        {details.map((item) => (
          <div
            key={item.label}
            className="min-w-0"
          >
            <div className="flex items-center gap-2 text-slate-400">
              {item.icon}

              <span className="text-[10px] font-medium uppercase tracking-wide">
                {item.label}
              </span>
            </div>

            <p className="mt-2 break-all text-xs font-medium text-slate-700">
              {item.value}
            </p>
          </div>
        ))}
      </div>
    </section>
  );
}

// ============================================================
// COVERAGE PANEL
// ============================================================

interface CoveragePanelProps {
  coverage?: Record<string, unknown>;
}

function CoveragePanel({
  coverage,
}: CoveragePanelProps) {
  const entries = useMemo(
    () => getCoverageEntries(coverage),
    [coverage],
  );

  return (
    <section className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
      <SectionHeader
        title="Audit coverage"
        description="Coverage information reported by the audit archive."
      />

      {entries.length === 0 ? (
        <div className="rounded-lg border border-dashed border-slate-200 p-5 text-center">
          <Target
            size={20}
            className="mx-auto text-slate-400"
          />

          <p className="mt-2 text-xs text-slate-500">
            No additional coverage metrics were supplied by the backend.
          </p>
        </div>
      ) : (
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 xl:grid-cols-3">
          {entries.map(([label, value]) => (
            <div
              key={label}
              className="rounded-lg bg-slate-50 p-3"
            >
              <p className="text-[10px] font-medium uppercase tracking-wide text-slate-400">
                {label}
              </p>

              <p className="mt-2 break-words text-sm font-semibold text-slate-700">
                {value}
              </p>
            </div>
          ))}
        </div>
      )}
    </section>
  );
}

// ============================================================
// RECENT AUDITS PANEL
// ============================================================

interface RecentAuditsProps {
  audits: AuditRecord[];
  selectedAuditId: string;
  onSelect: (auditId: string) => void;
}

function RecentAudits({
  audits,
  selectedAuditId,
  onSelect,
}: RecentAuditsProps) {
  return (
    <section className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
      <SectionHeader
        title="Saved audits"
        description="Open another saved audit without running a new crawl."
      />

      {audits.length === 0 ? (
        <p className="rounded-lg border border-dashed border-slate-200 p-5 text-center text-xs text-slate-500">
          No saved audits were returned.
        </p>
      ) : (
        <div className="divide-y divide-slate-100">
          {audits.map((audit) => {
            const selected =
              audit.audit_id === selectedAuditId;

            return (
              <button
                key={audit.audit_id}
                type="button"
                onClick={() =>
                  onSelect(audit.audit_id)
                }
                className={[
                  'flex w-full items-center justify-between',
                  'gap-3 rounded-lg px-3 py-3 text-left',
                  'transition-colors hover:bg-slate-50',
                  selected ? 'bg-blue-50/60' : '',
                ].join(' ')}
              >
                <div className="min-w-0 flex-1">
                  <p className="truncate text-xs font-semibold text-slate-800">
                    {audit.target ??
                      audit.normalized_site ??
                      audit.audit_id}
                  </p>

                  <div className="mt-2 flex flex-wrap items-center gap-2">
                    <StatusBadge
                      status={audit.status}
                    />

                    <span className="text-[10px] text-slate-400">
                      {formatRelativeDate(
                        getAuditDate(audit),
                      )}
                    </span>
                  </div>
                </div>

                <ChevronRight
                  size={16}
                  className="shrink-0 text-slate-400"
                />
              </button>
            );
          })}
        </div>
      )}
    </section>
  );
}

// ============================================================
// API ERROR PANEL
// ============================================================

interface InlineErrorProps {
  message: string;
  onRetry?: () => void;
}

function InlineError({
  message,
  onRetry,
}: InlineErrorProps) {
  return (
    <div
      role="alert"
      className="flex items-start gap-3 rounded-lg border border-red-200 bg-red-50 p-4"
    >
      <AlertCircle
        size={17}
        className="mt-0.5 shrink-0 text-red-600"
      />

      <div className="min-w-0 flex-1">
        <p className="text-xs font-semibold text-red-800">
          Unable to retrieve dashboard information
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
// EMPTY AUDIT STATE
// ============================================================

function EmptyAuditState() {
  return (
    <div className="flex min-h-[420px] flex-col items-center justify-center rounded-xl border border-dashed border-slate-300 bg-white px-6 text-center">
      <div className="flex h-14 w-14 items-center justify-center rounded-2xl bg-blue-50 text-blue-600">
        <Globe size={26} />
      </div>

      <h2 className="mt-5 text-base font-semibold text-slate-800">
        No saved audits available
      </h2>

      <p className="mt-2 max-w-md text-xs leading-6 text-slate-500">
        The audit archive did not return any saved audits. Start a website audit through the terminal application and reopen it here to view its overview.
      </p>
    </div>
  );
}

// ============================================================
// MAIN OVERVIEW PAGE
// ============================================================

export function OverviewPage() {
  const queryClient = useQueryClient();

  // ----------------------------------------------------------
  // SELECTED AUDIT STATE
  // ----------------------------------------------------------

  const [
    selectedAuditId,
    setSelectedAuditId,
  ] = useState(readSelectedAuditId);

  useEffect(() => {
    const handleAuditSelection = (
      event: Event,
    ) => {
      const customEvent = event as CustomEvent<{
        auditId?: string;
        audit_id?: string;
      }>;

      setSelectedAuditId(
        customEvent.detail?.auditId ??
        customEvent.detail?.audit_id ??
        readSelectedAuditId(),
      );
    };

    const handleStorageChange = (
      event: StorageEvent,
    ) => {
      if (
        event.key ===
        SELECTED_AUDIT_STORAGE_KEY
      ) {
        setSelectedAuditId(
          event.newValue ?? '',
        );
      }
    };

    window.addEventListener(
      AUDIT_SELECTION_EVENT,
      handleAuditSelection,
    );

    window.addEventListener(
      'storage',
      handleStorageChange,
    );

    return () => {
      window.removeEventListener(
        AUDIT_SELECTION_EVENT,
        handleAuditSelection,
      );

      window.removeEventListener(
        'storage',
        handleStorageChange,
      );
    };
  }, []);

  // ----------------------------------------------------------
  // AUDIT LIST QUERY
  // ----------------------------------------------------------

  const auditsQuery = useQuery({
    queryKey: [
      ...OVERVIEW_QUERY_KEY,
      'audits',
    ],

    queryFn: ({ signal }) =>
      auditApi.list<AuditListResponse>(
        {
          limit: AUDIT_LIST_LIMIT,
          offset: 0,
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
  // ACTIVE AUDIT IDENTIFIER
  // ----------------------------------------------------------

  const activeAuditId =
    selectedAuditId ||
    audits[0]?.audit_id ||
    '';

  // ----------------------------------------------------------
  // SELECTED AUDIT QUERY
  // ----------------------------------------------------------

  const auditQuery = useQuery({
    queryKey: [
      ...OVERVIEW_QUERY_KEY,
      'audit',
      activeAuditId,
    ],

    queryFn: ({ signal }) =>
      auditApi.get<AuditDetailResponse>(
        activeAuditId,
        signal,
      ),

    enabled: Boolean(activeAuditId),

    staleTime: 30_000,
  });

  const selectedAudit =
    auditQuery.data?.audit ??
    audits.find(
      (audit) =>
        audit.audit_id === activeAuditId,
    );

  // ----------------------------------------------------------
  // PAGE COUNT QUERY
  // ----------------------------------------------------------

  const pagesQuery = useQuery({
    queryKey: [
      ...OVERVIEW_QUERY_KEY,
      activeAuditId,
      'page-count',
    ],

    queryFn: ({ signal }) =>
      pageApi.list<PageListResponse>(
        activeAuditId,
        {
          limit: 1,
          offset: 0,
        },
        signal,
      ),

    enabled: Boolean(activeAuditId),

    staleTime: 30_000,
  });

  // ----------------------------------------------------------
  // FINDING SUMMARY QUERY
  // ----------------------------------------------------------

  const findingsQuery = useQuery({
    queryKey: [
      ...OVERVIEW_QUERY_KEY,
      activeAuditId,
      'findings-summary',
    ],

    queryFn: ({ signal }) =>
      apiRequest<FindingSummary>(
        `/audits/${encodeURIComponent(activeAuditId)}/findings/summary`,
        {
          method: 'GET',
          signal,
        },
      ),

    enabled: Boolean(activeAuditId),

    staleTime: 30_000,
  });

  // ----------------------------------------------------------
  // DIAGNOSTIC SUMMARY QUERY
  // ----------------------------------------------------------

  const diagnosticsQuery = useQuery({
    queryKey: [
      ...OVERVIEW_QUERY_KEY,
      activeAuditId,
      'diagnostics-summary',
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

    staleTime: 30_000,
  });

  // ----------------------------------------------------------
  // AUDIT SELECTION HANDLER
  // ----------------------------------------------------------

  const handleSelectAudit = useCallback(
    (auditId: string) => {
      if (!auditId) {
        return;
      }

      setSelectedAuditId(auditId);

      try {
        window.localStorage.setItem(
          SELECTED_AUDIT_STORAGE_KEY,
          auditId,
        );
      } catch {
        // The selected audit remains available
        // for the current page session.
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
  // REFRESH HANDLER
  // ----------------------------------------------------------

  const handleRefresh = useCallback(() => {
    void queryClient.invalidateQueries({
      queryKey: OVERVIEW_QUERY_KEY,
    });
  }, [
    queryClient,
  ]);

  // ----------------------------------------------------------
  // ERROR RESOLUTION
  // ----------------------------------------------------------

  const auditListError =
    auditsQuery.isError
      ? auditsQuery.error instanceof Error
        ? auditsQuery.error.message
        : 'Unable to retrieve saved audits.'
      : null;

  const auditError =
    auditQuery.isError
      ? auditQuery.error instanceof Error
        ? auditQuery.error.message
        : 'Unable to retrieve audit details.'
      : null;

  // ----------------------------------------------------------
  // FINDING BREAKDOWNS
  // ----------------------------------------------------------

  const findingBreakdown =
    findingsQuery.data?.by_type;

  const severityBreakdown =
    findingsQuery.data?.by_severity;

  const diagnosticBreakdown =
    diagnosticsQuery.data?.by_severity;

  // ----------------------------------------------------------
  // COVERAGE
  // ----------------------------------------------------------

  const coverage =
    selectedAudit?.coverage;

  // ----------------------------------------------------------
  // INITIAL LOADING
  // ----------------------------------------------------------

  if (
    auditsQuery.isLoading &&
    !auditsQuery.data
  ) {
    return (
      <section className="mx-auto w-full max-w-[1600px] space-y-6 p-5 sm:p-6 lg:p-8">
        <div className="animate-pulse space-y-3">
          <div className="h-7 w-48 rounded bg-slate-200" />

          <div className="h-4 w-80 rounded bg-slate-100" />
        </div>

        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
          {[1, 2, 3, 4].map((item) => (
            <div
              key={item}
              className="h-36 animate-pulse rounded-xl border border-slate-200 bg-white"
            />
          ))}
        </div>

        <div className="h-64 animate-pulse rounded-xl border border-slate-200 bg-white" />
      </section>
    );
  }

  // ----------------------------------------------------------
  // AUDIT LIST FAILURE
  // ----------------------------------------------------------

  if (
    auditsQuery.isError &&
    !auditsQuery.data
  ) {
    return (
      <section className="mx-auto w-full max-w-7xl p-6">
        <InlineError
          message={auditListError ?? 'Unable to retrieve saved audits.'}
          onRetry={() => {
            void auditsQuery.refetch();
          }}
        />
      </section>
    );
  }

  // ----------------------------------------------------------
  // EMPTY STATE
  // ----------------------------------------------------------

  if (!activeAuditId || !selectedAudit) {
    if (
      auditQuery.isLoading &&
      activeAuditId
    ) {
      return (
        <section className="mx-auto w-full max-w-7xl p-6">
          <div className="flex min-h-64 items-center justify-center">
            <RefreshCw
              size={22}
              className="animate-spin text-blue-600"
            />
          </div>
        </section>
      );
    }

    return (
      <section className="mx-auto w-full max-w-[1600px] space-y-6 p-5 sm:p-6 lg:p-8">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight text-slate-900">
            Overview
          </h1>

          <p className="mt-2 text-sm text-slate-500">
            Your SEO audit intelligence dashboard.
          </p>
        </div>

        {auditError && (
          <InlineError
            message={auditError}
            onRetry={() => {
              void auditQuery.refetch();
            }}
          />
        )}

        <EmptyAuditState />
      </section>
    );
  }

  // ----------------------------------------------------------
  // METRIC LOADING STATES
  // ----------------------------------------------------------

  const pagesLoading =
    pagesQuery.isLoading &&
    !pagesQuery.data;

  const findingsLoading =
    findingsQuery.isLoading &&
    !findingsQuery.data;

  const diagnosticsLoading =
    diagnosticsQuery.isLoading &&
    !diagnosticsQuery.data;

  // ----------------------------------------------------------
  // DISPLAY VALUES
  // ----------------------------------------------------------

  const pageTotal =
    pagesQuery.data?.total;

  const confirmedIssues =
    findingsQuery.data?.confirmed_issues;

  const opportunities =
    findingsQuery.data?.opportunities;

  const diagnosticTotal =
    diagnosticsQuery.data?.total ??
    findingsQuery.data?.diagnostics;

  const auditTarget =
    selectedAudit.target ??
    selectedAudit.normalized_site ??
    'Website target unavailable';

  const auditLastUpdated =
    getAuditDate(selectedAudit);

  // ----------------------------------------------------------
  // RENDER
  // ----------------------------------------------------------

  return (
    <main className="mx-auto w-full max-w-[1600px] space-y-6 p-5 sm:p-6 lg:p-8">

      {/* ====================================================
          PAGE HEADER
          ==================================================== */}

      <header className="flex flex-col justify-between gap-4 sm:flex-row sm:items-start">

        <div className="min-w-0">
          <div className="flex items-center gap-2">
            <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-blue-50 text-blue-600">
              <BarChart3 size={19} />
            </div>

            <div>
              <h1 className="text-2xl font-semibold tracking-tight text-slate-900">
                Overview
              </h1>

              <p className="mt-1 text-xs text-slate-500">
                Your SEO audit intelligence dashboard.
              </p>
            </div>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <div className="flex items-center gap-2 rounded-lg border border-slate-200 bg-white px-3 py-2">
            <Wifi
              size={14}
              className="text-green-600"
            />

            <span className="text-[11px] font-medium text-slate-600">
              Local API data
            </span>
          </div>

          <button
            type="button"
            onClick={handleRefresh}
            disabled={
              auditsQuery.isFetching ||
              auditQuery.isFetching ||
              pagesQuery.isFetching ||
              findingsQuery.isFetching ||
              diagnosticsQuery.isFetching
            }
            className="inline-flex h-9 items-center gap-2 rounded-lg border border-slate-200 bg-white px-3 text-xs font-medium text-slate-600 hover:bg-slate-50 disabled:cursor-not-allowed disabled:opacity-50"
          >
            <RefreshCw
              size={14}
              className={
                auditsQuery.isFetching ||
                auditQuery.isFetching ||
                pagesQuery.isFetching ||
                findingsQuery.isFetching ||
                diagnosticsQuery.isFetching
                  ? 'animate-spin'
                  : ''
              }
            />

            Refresh
          </button>
        </div>
      </header>

      {/* ====================================================
          SELECTED WEBSITE
          ==================================================== */}

      <section className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
        <div className="flex flex-col justify-between gap-4 lg:flex-row lg:items-center">
          <div className="min-w-0">
            <div className="flex flex-wrap items-center gap-2">
              <Globe
                size={17}
                className="text-slate-400"
              />

              <span className="text-[10px] font-semibold uppercase tracking-wider text-slate-400">
                Selected website
              </span>

              <StatusBadge
                status={selectedAudit.status}
              />
            </div>

            <h2 className="mt-2 break-all text-lg font-semibold text-slate-900">
              {auditTarget}
            </h2>

            <p className="mt-2 text-[11px] text-slate-500">
              Last recorded audit activity:{' '}
              {formatDate(auditLastUpdated)}
            </p>
          </div>

          <div className="flex flex-wrap items-center gap-3">
            <div className="rounded-lg bg-slate-50 px-4 py-3">
              <p className="text-[10px] font-medium uppercase tracking-wide text-slate-400">
                Audit status
              </p>

              <p className="mt-1 text-sm font-semibold text-slate-800">
                {getStatusLabel(
                  selectedAudit.status,
                )}
              </p>
            </div>

            <div className="rounded-lg bg-slate-50 px-4 py-3">
              <p className="text-[10px] font-medium uppercase tracking-wide text-slate-400">
                Archived
              </p>

              <p className="mt-1 text-sm font-semibold text-slate-800">
                {selectedAudit.archived
                  ? 'Yes'
                  : 'No'}
              </p>
            </div>
          </div>
        </div>
      </section>

      {/* ====================================================
          API ERRORS
          ==================================================== */}

      {(auditError ||
        pagesQuery.isError ||
        findingsQuery.isError ||
        diagnosticsQuery.isError) && (
        <div className="space-y-3">
          {auditError && (
            <InlineError
              message={auditError}
              onRetry={() => {
                void auditQuery.refetch();
              }}
            />
          )}

          {pagesQuery.isError && (
            <InlineError
              message="Page statistics could not be retrieved. The page total is unavailable."
              onRetry={() => {
                void pagesQuery.refetch();
              }}
            />
          )}

          {findingsQuery.isError && (
            <InlineError
              message="Finding statistics could not be retrieved."
              onRetry={() => {
                void findingsQuery.refetch();
              }}
            />
          )}

          {diagnosticsQuery.isError && (
            <InlineError
              message="Diagnostic statistics could not be retrieved."
              onRetry={() => {
                void diagnosticsQuery.refetch();
              }}
            />
          )}
        </div>
      )}

      {/* ====================================================
          PRIMARY METRICS
          ==================================================== */}

      <section>
        <SectionHeader
          title="Audit at a glance"
          description="Statistics retrieved from the selected audit's API records."
        />

        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
          <MetricCard
            label="Crawled pages"
            value={pageTotal}
            description="Total page records stored in the audit archive."
            icon={<FileSearch size={20} />}
            loading={pagesLoading}
          />

          <MetricCard
            label="Confirmed SEO issues"
            value={confirmedIssues}
            description="Findings classified as confirmed issues."
            icon={<ShieldAlert size={20} />}
            variant="danger"
            loading={findingsLoading}
          />

          <MetricCard
            label="Opportunities"
            value={opportunities}
            description="Improvement candidates, separate from confirmed defects."
            icon={<TrendingUp size={20} />}
            variant="warning"
            loading={findingsLoading}
          />

          <MetricCard
            label="Diagnostics"
            value={diagnosticTotal}
            description="Crawl, extraction and analysis operation diagnostics."
            icon={<Activity size={20} />}
            variant="success"
            loading={
              diagnosticsLoading &&
              !findingsQuery.data
            }
          />
        </div>
      </section>

      {/* ====================================================
          FINDINGS BREAKDOWNS
          ==================================================== */}

      <section>
        <SectionHeader
          title="Finding analysis"
          description="Confirmed issues, opportunities and descriptive findings are kept separate."
        />

        <div className="grid grid-cols-1 gap-5 xl:grid-cols-2">
          <BreakdownPanel
            title="Finding classifications"
            description="Distribution returned by the findings summary endpoint."
            values={findingBreakdown}
            emptyMessage="No finding classification data is currently available."
            loading={findingsLoading}
          />

          <BreakdownPanel
            title="Finding severity"
            description="Severity distribution of stored findings."
            values={severityBreakdown}
            emptyMessage="No severity breakdown is currently available."
            loading={findingsLoading}
          />
        </div>
      </section>

      {/* ====================================================
          DIAGNOSTICS
          ==================================================== */}

      <section>
        <SectionHeader
          title="Crawl and extraction diagnostics"
          description="Operational problems are displayed separately from confirmed SEO issues."
        />

        <div className="grid grid-cols-1 gap-5 xl:grid-cols-2">
          <BreakdownPanel
            title="Diagnostic severity"
            description="Diagnostics grouped by severity."
            values={diagnosticBreakdown}
            emptyMessage="No diagnostic severity breakdown is available."
            loading={diagnosticsLoading}
          />

          <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
            <SectionHeader
              title="Diagnostic indicators"
              description="Additional diagnostic counts supplied by the backend."
            />

            <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
              <div className="rounded-lg bg-slate-50 p-4">
                <div className="flex items-center gap-2 text-slate-400">
                  <XCircle size={15} />

                  <span className="text-[10px] font-medium uppercase tracking-wide">
                    Blocked
                  </span>
                </div>

                <p className="mt-3 text-xl font-semibold text-slate-800">
                  {diagnosticsLoading
                    ? '...'
                    : formatNumber(
                        diagnosticsQuery.data?.blocked,
                      )}
                </p>
              </div>

              <div className="rounded-lg bg-slate-50 p-4">
                <div className="flex items-center gap-2 text-slate-400">
                  <AlertTriangle size={15} />

                  <span className="text-[10px] font-medium uppercase tracking-wide">
                    Partial
                  </span>
                </div>

                <p className="mt-3 text-xl font-semibold text-slate-800">
                  {diagnosticsLoading
                    ? '...'
                    : formatNumber(
                        diagnosticsQuery.data?.partial,
                      )}
                </p>
              </div>

              <div className="rounded-lg bg-slate-50 p-4">
                <div className="flex items-center gap-2 text-slate-400">
                  <RefreshCw size={15} />

                  <span className="text-[10px] font-medium uppercase tracking-wide">
                    Retryable
                  </span>
                </div>

                <p className="mt-3 text-xl font-semibold text-slate-800">
                  {diagnosticsLoading
                    ? '...'
                    : formatNumber(
                        diagnosticsQuery.data?.retryable,
                      )}
                </p>
              </div>
            </div>
          </div>
        </div>
      </section>

      {/* ====================================================
          AUDIT COVERAGE
          ==================================================== */}

      <CoveragePanel
        coverage={coverage}
      />

      {/* ====================================================
          AUDIT INFORMATION
          ==================================================== */}

      <AuditDetails
        audit={selectedAudit}
      />

      {/* ====================================================
          SAVED AUDITS
          ==================================================== */}

      <RecentAudits
        audits={audits}
        selectedAuditId={activeAuditId}
        onSelect={handleSelectAudit}
      />

      {/* ====================================================
          FOOTER
          ==================================================== */}

      <footer className="flex flex-wrap items-center justify-between gap-2 border-t border-slate-200 pt-4">
        <div className="flex items-center gap-2 text-[10px] text-slate-400">
          <Database size={13} />

          <span>
            Statistics sourced from the local audit archive.
          </span>
        </div>

        <span className="text-[10px] text-slate-400">
          Audit ID: {selectedAudit.audit_id}
        </span>
      </footer>
    </main>
  );
}

export default OverviewPage;
