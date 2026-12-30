
/**
 * SEO Auditor — Crawl Page
 *
 * Execution Step 9: Dashboard Feature Pages
 *
 * Responsibilities:
 * - List and select saved audits.
 * - Create a new audit for one website.
 * - Start an audit through the FastAPI backend.
 * - Request cancellation of an active audit.
 * - Monitor audit lifecycle status.
 * - Display the number of stored crawled pages.
 * - Display audit timestamps and target information.
 * - Refresh audit information.
 * - Poll the backend while an audit is active.
 * - Display loading, empty and error states.
 *
 * Existing backend endpoints:
 * GET    /api/audits
 * POST   /api/audits
 * GET    /api/audits/{audit_id}
 * POST   /api/audits/{audit_id}/start
 * POST   /api/audits/{audit_id}/cancel
 * GET    /api/audits/{audit_id}/pages
 *
 * Existing frontend dependencies:
 * - React 19
 * - TanStack Query v5
 * - Lucide React
 *
 * Important:
 * - Uses the existing centralized API client.
 * - Does not invent crawl progress percentages.
 * - Does not claim SSE is connected.
 * - Uses API polling because the events router is not
 *   registered in the supplied api/app.py.
 * - Does not introduce unit tests.
 */

import {
  useCallback,
  useEffect,
  useMemo,
  useState,
  type FormEvent,
  type ReactNode,
} from 'react';

import {
  useMutation,
  useQuery,
  useQueryClient,
} from '@tanstack/react-query';

import {
  Activity,
  AlertCircle,
  AlertTriangle,
  ArrowRight,
  Ban,
  CheckCircle2,
  Clock3,
  Database,
  ExternalLink,
  Globe,
  Loader2,
  Play,
  Plus,
  RefreshCw,
  Server,
  ShieldCheck,
  StopCircle,
  XCircle,
} from 'lucide-react';

import {
  ApiError,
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

const CRAWL_QUERY_KEY = [
  'crawl',
] as const;

const AUDIT_LIST_LIMIT = 50;

const AUDIT_POLL_INTERVAL = 5_000;

const ACTIVE_AUDIT_STATUSES = new Set([
  'queued',
  'pending',
  'running',
  'crawling',
  'analyzing',
]);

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

interface AuditCreateResponse {
  message: string;
  audit: AuditRecord;
}

interface AuditActionResponse {
  message: string;
  audit_id: string;
  status: string;
  result?: unknown;
}

interface PageListResponse {
  audit_id: string;
  items: unknown[];
  total: number;
  limit: number;
  offset: number;
  has_more: boolean;
}

interface AuditCreatePayload {
  target: string;
  configuration: Record<string, unknown>;
  metadata: Record<string, unknown>;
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
    return 'Not available';
  }

  const date = new Date(value);

  if (Number.isNaN(date.getTime())) {
    return 'Not available';
  }

  const elapsed =
    Date.now() - date.getTime();

  if (elapsed < 0) {
    return formatDate(value);
  }

  const minutes = Math.floor(
    elapsed / 60_000,
  );

  if (minutes < 1) {
    return 'Just now';
  }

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

function normalizeStatus(
  status: string | null | undefined,
): string {
  return status?.trim().toLowerCase() ?? 'unknown';
}

function isActiveStatus(
  status: string | null | undefined,
): boolean {
  return ACTIVE_AUDIT_STATUSES.has(
    normalizeStatus(status),
  );
}

function getStatusLabel(
  status: string | null | undefined,
): string {
  const normalized = normalizeStatus(status);

  const labels: Record<string, string> = {
    created: 'Created',
    queued: 'Queued',
    pending: 'Pending',
    running: 'Running',
    crawling: 'Crawling',
    analyzing: 'Analyzing',
    completed: 'Completed',
    failed: 'Failed',
    cancelled: 'Cancelled',
    paused: 'Paused',
    unknown: 'Unknown',
  };

  return labels[normalized] ??
    normalized
      .replace(/[_-]/g, ' ')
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

function getAuditTimestamp(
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

function getErrorMessage(
  error: unknown,
): string {
  if (error instanceof Error) {
    return error.message;
  }

  return 'An unexpected API error occurred.';
}

function validateWebsiteUrl(
  value: string,
): string | null {
  const normalized = value.trim();

  if (!normalized) {
    return 'Enter a website URL.';
  }

  try {
    const url = new URL(normalized);

    if (
      url.protocol !== 'http:' &&
      url.protocol !== 'https:'
    ) {
      return 'Only HTTP and HTTPS website URLs are supported.';
    }

    if (!url.hostname.includes('.')) {
      return 'Enter a valid website hostname.';
    }

    return null;
  } catch {
    return 'Enter a valid website URL, including https://.';
  }
}

// ============================================================
// STATUS BADGE
// ============================================================

type StatusVariant =
  | 'success'
  | 'info'
  | 'warning'
  | 'danger'
  | 'neutral';

function getStatusVariant(
  status: string | null | undefined,
): StatusVariant {
  switch (normalizeStatus(status)) {
    case 'completed':
      return 'success';

    case 'running':
    case 'crawling':
    case 'analyzing':
    case 'queued':
    case 'pending':
      return 'info';

    case 'failed':
      return 'danger';

    case 'cancelled':
    case 'paused':
      return 'warning';

    default:
      return 'neutral';
  }
}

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

    info:
      'bg-blue-50 text-blue-700 ring-blue-200',

    warning:
      'bg-amber-50 text-amber-700 ring-amber-200',

    danger:
      'bg-red-50 text-red-700 ring-red-200',

    neutral:
      'bg-slate-100 text-slate-600 ring-slate-200',
  };

  return (
    <span
      className={[
        'inline-flex items-center gap-1.5',
        'rounded-full px-2.5 py-1',
        'text-[10px] font-semibold',
        'ring-1 ring-inset',
        classes[variant],
      ].join(' ')}
    >
      {isActiveStatus(status) && (
        <span className="h-1.5 w-1.5 animate-pulse rounded-full bg-current" />
      )}

      {getStatusLabel(status)}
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
// INFORMATION CARD
// ============================================================

interface InfoCardProps {
  label: string;
  value: string;
  description?: string;
  icon: ReactNode;
}

function InfoCard({
  label,
  value,
  description,
  icon,
}: InfoCardProps) {
  return (
    <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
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

      {description && (
        <p className="mt-3 text-[11px] leading-5 text-slate-400">
          {description}
        </p>
      )}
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
  title = 'Request unsuccessful',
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
// LOADING STATE
// ============================================================

function LoadingState() {
  return (
    <div
      role="status"
      className="flex min-h-64 flex-col items-center justify-center gap-3"
    >
      <Loader2
        size={25}
        className="animate-spin text-blue-600"
      />

      <p className="text-sm font-medium text-slate-700">
        Loading crawl information...
      </p>

      <p className="text-xs text-slate-400">
        Retrieving saved audit records from the local API.
      </p>
    </div>
  );
}

// ============================================================
// CREATE AUDIT FORM
// ============================================================

interface CreateAuditFormProps {
  isCreating: boolean;
  onCreate: (target: string) => void;
}

function CreateAuditForm({
  isCreating,
  onCreate,
}: CreateAuditFormProps) {
  const [target, setTarget] = useState('');

  const [validationError, setValidationError] =
    useState<string | null>(null);

  const handleSubmit = (
    event: FormEvent<HTMLFormElement>,
  ) => {
    event.preventDefault();

    const error = validateWebsiteUrl(target);

    setValidationError(error);

    if (error) {
      return;
    }

    onCreate(target.trim());
  };

  return (
    <section className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
      <SectionHeader
        title="Create a new website audit"
        description="Create an audit archive first, then start its crawl using the backend."
      />

      <form
        onSubmit={handleSubmit}
        className="space-y-4"
      >
        <div>
          <label
            htmlFor="crawl-target"
            className="mb-2 block text-xs font-semibold text-slate-700"
          >
            Website URL
          </label>

          <div className="flex flex-col gap-2 sm:flex-row">
            <div className="relative min-w-0 flex-1">
              <Globe
                size={16}
                className="absolute left-3 top-1/2 -translate-y-1/2 text-slate-400"
              />

              <input
                id="crawl-target"
                type="url"
                value={target}
                onChange={(event) => {
                  setTarget(event.target.value);

                  if (validationError) {
                    setValidationError(null);
                  }
                }}
                placeholder="https://example.com"
                disabled={isCreating}
                autoComplete="url"
                className="h-11 w-full rounded-lg border border-slate-200 bg-white pl-10 pr-3 text-sm text-slate-800 outline-none transition-colors placeholder:text-slate-400 focus:border-blue-400 focus:ring-2 focus:ring-blue-100 disabled:bg-slate-50"
              />
            </div>

            <button
              type="submit"
              disabled={
                isCreating ||
                !target.trim()
              }
              className="inline-flex h-11 shrink-0 items-center justify-center gap-2 rounded-lg bg-blue-600 px-5 text-xs font-semibold text-white hover:bg-blue-700 disabled:cursor-not-allowed disabled:opacity-50"
            >
              {isCreating ? (
                <Loader2
                  size={15}
                  className="animate-spin"
                />
              ) : (
                <Plus size={15} />
              )}

              {isCreating
                ? 'Creating...'
                : 'Create audit'}
            </button>
          </div>

          {validationError && (
            <p
              role="alert"
              className="mt-2 text-xs text-red-600"
            >
              {validationError}
            </p>
          )}
        </div>

        <p className="text-[11px] leading-5 text-slate-400">
          Only publicly accessible HTTP and HTTPS websites
          should be audited. Creating an audit does not
          automatically start crawling.
        </p>
      </form>
    </section>
  );
}

// ============================================================
// AUDIT ACTIVITY TIMELINE
// ============================================================

interface ActivityItem {
  label: string;
  timestamp?: string | null;
  completed: boolean;
  active: boolean;
}

interface ActivityTimelineProps {
  audit: AuditRecord;
}

function ActivityTimeline({
  audit,
}: ActivityTimelineProps) {
  const status = normalizeStatus(audit.status);

  const created = Boolean(audit.created_at);

  const started = Boolean(audit.started_at);

  const completed = Boolean(audit.completed_at);

  const failed = status === 'failed';

  const cancelled = status === 'cancelled';

  const items: ActivityItem[] = [
    {
      label: 'Audit created',
      timestamp: audit.created_at,
      completed: created,
      active: false,
    },
    {
      label: 'Execution started',
      timestamp: audit.started_at,
      completed: started,
      active: isActiveStatus(status),
    },
    {
      label: failed
        ? 'Execution failed'
        : cancelled
          ? 'Cancellation recorded'
          : 'Execution completed',
      timestamp: audit.completed_at,
      completed: completed || failed || cancelled,
      active: false,
    },
  ];

  return (
    <section className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
      <SectionHeader
        title="Audit activity"
        description="Lifecycle timestamps reported by the audit database."
      />

      <div className="space-y-5">
        {items.map((item, index) => (
          <div
            key={item.label}
            className="flex items-start gap-3"
          >
            <div className="flex flex-col items-center">
              <div
                className={[
                  'flex h-7 w-7 items-center justify-center rounded-full',
                  item.completed
                    ? 'bg-green-50 text-green-600'
                    : item.active
                      ? 'bg-blue-50 text-blue-600'
                      : 'bg-slate-100 text-slate-400',
                ].join(' ')}
              >
                {item.completed ? (
                  <CheckCircle2 size={15} />
                ) : item.active ? (
                  <Loader2
                    size={15}
                    className="animate-spin"
                  />
                ) : (
                  <Clock3 size={15} />
                )}
              </div>

              {index !== items.length - 1 && (
                <div className="mt-1 h-5 w-px bg-slate-200" />
              )}
            </div>

            <div className="min-w-0 flex-1 pt-1">
              <p className="text-xs font-semibold text-slate-700">
                {item.label}
              </p>

              <p className="mt-1 text-[10px] text-slate-400">
                {formatDate(item.timestamp)}
              </p>
            </div>
          </div>
        ))}
      </div>
    </section>
  );
}

// ============================================================
// EMPTY STATE
// ============================================================

function EmptyAuditState() {
  return (
    <div className="flex min-h-64 flex-col items-center justify-center rounded-xl border border-dashed border-slate-300 bg-white px-6 text-center">
      <div className="flex h-12 w-12 items-center justify-center rounded-xl bg-slate-100 text-slate-500">
        <Database size={23} />
      </div>

      <h3 className="mt-4 text-sm font-semibold text-slate-800">
        No saved audits found
      </h3>

      <p className="mt-2 max-w-md text-xs leading-5 text-slate-500">
        Create a new audit using the website URL form,
        or verify that the local backend has access to
        your existing audit archive.
      </p>
    </div>
  );
}

// ============================================================
// MAIN CRAWL PAGE
// ============================================================

export function CrawlPage() {
  const queryClient = useQueryClient();

  // ----------------------------------------------------------
  // SELECTED AUDIT
  // ----------------------------------------------------------

  const [
    selectedAuditId,
    setSelectedAuditId,
  ] = useState(readSelectedAuditId);

  const [showCreateForm, setShowCreateForm] =
    useState(false);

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
      ...CRAWL_QUERY_KEY,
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

    staleTime: 5_000,

    refetchInterval: AUDIT_POLL_INTERVAL,
  });

  const audits = useMemo(
    () => auditsQuery.data?.items ?? [],
    [auditsQuery.data],
  );

  // ----------------------------------------------------------
  // ACTIVE AUDIT ID
  // ----------------------------------------------------------

  const activeAuditId =
    selectedAuditId ||
    audits[0]?.audit_id ||
    '';

  // ----------------------------------------------------------
  // AUDIT DETAIL QUERY
  // ----------------------------------------------------------

  const auditQuery = useQuery({
    queryKey: [
      ...CRAWL_QUERY_KEY,
      'audit',
      activeAuditId,
    ],

    queryFn: ({ signal }) =>
      auditApi.get<AuditDetailResponse>(
        activeAuditId,
        signal,
      ),

    enabled: Boolean(activeAuditId),

    staleTime: 2_000,

    refetchInterval: (query) => {
      const status =
        query.state.data?.audit?.status;

      return isActiveStatus(status)
        ? AUDIT_POLL_INTERVAL
        : false;
    },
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
      ...CRAWL_QUERY_KEY,
      activeAuditId,
      'pages',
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

    staleTime: 2_000,

    refetchInterval: isActiveStatus(
      selectedAudit?.status,
    )
      ? AUDIT_POLL_INTERVAL
      : false,
  });

  // ----------------------------------------------------------
  // CREATE AUDIT MUTATION
  // ----------------------------------------------------------

  const createAuditMutation = useMutation({
    mutationFn: (
      payload: AuditCreatePayload,
    ) =>
      auditApi.create<AuditCreateResponse>(
        payload,
      ),

    onSuccess: async (response) => {
      const auditId =
        response.audit.audit_id;

      setSelectedAuditId(auditId);

      setShowCreateForm(false);

      try {
        window.localStorage.setItem(
          SELECTED_AUDIT_STORAGE_KEY,
          auditId,
        );
      } catch {
        // Current component state still retains the ID.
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

      await queryClient.invalidateQueries({
        queryKey: [
          ...CRAWL_QUERY_KEY,
          'audits',
        ],
      });

      await queryClient.invalidateQueries({
        queryKey: [
          ...CRAWL_QUERY_KEY,
          'audit',
          auditId,
        ],
      });
    },
  });

  // ----------------------------------------------------------
  // START AUDIT MUTATION
  // ----------------------------------------------------------

  const startAuditMutation = useMutation({
    mutationFn: (auditId: string) =>
      auditApi.start<AuditActionResponse>(
        auditId,
        {
          options: {},
        },
      ),

    onSuccess: async (_, auditId) => {
      await queryClient.invalidateQueries({
        queryKey: [
          ...CRAWL_QUERY_KEY,
          'audit',
          auditId,
        ],
      });

      await queryClient.invalidateQueries({
        queryKey: [
          ...CRAWL_QUERY_KEY,
          'audits',
        ],
      });
    },
  });

  // ----------------------------------------------------------
  // CANCEL AUDIT MUTATION
  // ----------------------------------------------------------

  const cancelAuditMutation = useMutation({
    mutationFn: (auditId: string) =>
      auditApi.cancel<AuditActionResponse>(
        auditId,
      ),

    onSuccess: async (_, auditId) => {
      await queryClient.invalidateQueries({
        queryKey: [
          ...CRAWL_QUERY_KEY,
          'audit',
          auditId,
        ],
      });

      await queryClient.invalidateQueries({
        queryKey: [
          ...CRAWL_QUERY_KEY,
          'audits',
        ],
      });
    },
  });

  // ----------------------------------------------------------
  // AUDIT SELECTION HANDLER
  // ----------------------------------------------------------

  const handleSelectAudit = useCallback(
    (auditId: string) => {
      setSelectedAuditId(auditId);

      try {
        window.localStorage.setItem(
          SELECTED_AUDIT_STORAGE_KEY,
          auditId,
        );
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

      setShowCreateForm(false);
    },
    [],
  );

  // ----------------------------------------------------------
  // CREATE HANDLER
  // ----------------------------------------------------------

  const handleCreateAudit = useCallback(
    (target: string) => {
      createAuditMutation.mutate({
        target,
        configuration: {},
        metadata: {},
      });
    },
    [createAuditMutation],
  );

  // ----------------------------------------------------------
  // REFRESH HANDLER
  // ----------------------------------------------------------

  const handleRefresh = useCallback(() => {
    void queryClient.invalidateQueries({
      queryKey: CRAWL_QUERY_KEY,
    });
  }, [
    queryClient,
  ]);

  // ----------------------------------------------------------
  // START HANDLER
  // ----------------------------------------------------------

  const handleStart = () => {
    if (!activeAuditId) {
      return;
    }

    startAuditMutation.mutate(
      activeAuditId,
    );
  };

  // ----------------------------------------------------------
  // CANCEL HANDLER
  // ----------------------------------------------------------

  const handleCancel = () => {
    if (!activeAuditId) {
      return;
    }

    const confirmed = window.confirm(
      'Request cancellation of this audit? The backend will attempt to stop the active background task safely.',
    );

    if (!confirmed) {
      return;
    }

    cancelAuditMutation.mutate(
      activeAuditId,
    );
  };

  // ----------------------------------------------------------
  // STATUS
  // ----------------------------------------------------------

  const currentStatus =
    selectedAudit?.status;

  const auditIsActive =
    isActiveStatus(currentStatus);

  const auditIsCompleted =
    normalizeStatus(currentStatus) ===
    'completed';

  const auditIsFailed =
    normalizeStatus(currentStatus) ===
    'failed';

  const auditIsCancelled =
    normalizeStatus(currentStatus) ===
    'cancelled';

  const auditIsArchived =
    selectedAudit?.archived === true;

  const canStart =
    Boolean(selectedAudit) &&
    !auditIsActive &&
    !auditIsArchived &&
    !startAuditMutation.isPending;

  const canCancel =
    Boolean(selectedAudit) &&
    auditIsActive &&
    !cancelAuditMutation.isPending;

  // ----------------------------------------------------------
  // API ERROR MESSAGES
  // ----------------------------------------------------------

  const createError =
    createAuditMutation.isError
      ? getErrorMessage(
          createAuditMutation.error,
        )
      : null;

  const startError =
    startAuditMutation.isError
      ? getErrorMessage(
          startAuditMutation.error,
        )
      : null;

  const cancelError =
    cancelAuditMutation.isError
      ? getErrorMessage(
          cancelAuditMutation.error,
        )
      : null;

  const auditError =
    auditQuery.isError
      ? getErrorMessage(
          auditQuery.error,
        )
      : null;

  const pagesError =
    pagesQuery.isError
      ? getErrorMessage(
          pagesQuery.error,
        )
      : null;

  // ----------------------------------------------------------
  // PAGE COUNT
  // ----------------------------------------------------------

  const crawledPages =
    pagesQuery.data?.total;

  // ----------------------------------------------------------
  // INITIAL LOADING
  // ----------------------------------------------------------

  if (
    auditsQuery.isLoading &&
    !auditsQuery.data
  ) {
    return (
      <main className="mx-auto w-full max-w-[1600px] p-5 sm:p-6 lg:p-8">
        <LoadingState />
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
            Crawl
          </h1>

          <p className="mt-1 text-sm text-slate-500">
            Manage and monitor website audits.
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
  // RENDER
  // ----------------------------------------------------------

  return (
    <main className="mx-auto w-full max-w-[1600px] space-y-6 p-5 sm:p-6 lg:p-8">

      {/* ====================================================
          PAGE HEADER
          ==================================================== */}

      <header className="flex flex-col justify-between gap-4 sm:flex-row sm:items-start">
        <div>
          <div className="flex items-center gap-2">
            <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-blue-50 text-blue-600">
              <Activity size={20} />
            </div>

            <div>
              <h1 className="text-2xl font-semibold tracking-tight text-slate-900">
                Crawl
              </h1>

              <p className="mt-1 text-xs text-slate-500">
                Create, start and monitor website audits.
              </p>
            </div>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <div className="flex h-9 items-center gap-2 rounded-lg border border-slate-200 bg-white px-3">
            <Server
              size={14}
              className="text-green-600"
            />

            <span className="text-[11px] font-medium text-slate-600">
              Local API
            </span>
          </div>

          <button
            type="button"
            onClick={handleRefresh}
            disabled={
              auditsQuery.isFetching ||
              auditQuery.isFetching ||
              pagesQuery.isFetching
            }
            className="inline-flex h-9 items-center gap-2 rounded-lg border border-slate-200 bg-white px-3 text-xs font-medium text-slate-600 hover:bg-slate-50 disabled:opacity-50"
          >
            <RefreshCw
              size={14}
              className={
                auditsQuery.isFetching ||
                auditQuery.isFetching ||
                pagesQuery.isFetching
                  ? 'animate-spin'
                  : ''
              }
            />

            Refresh
          </button>
        </div>
      </header>

      {/* ====================================================
          CREATE AUDIT
          ==================================================== */}

      <div className="flex items-center justify-between gap-3">
        <div>
          <h2 className="text-sm font-semibold text-slate-800">
            Website audit management
          </h2>

          <p className="mt-1 text-xs text-slate-500">
            One manually initiated website audit at a time.
          </p>
        </div>

        <button
          type="button"
          onClick={() => {
            setShowCreateForm(
              (current) => !current,
            );

            createAuditMutation.reset();
          }}
          className="inline-flex h-9 items-center gap-2 rounded-lg bg-blue-600 px-4 text-xs font-semibold text-white hover:bg-blue-700"
        >
          <Plus size={14} />

          New audit
        </button>
      </div>

      {showCreateForm && (
        <CreateAuditForm
          isCreating={
            createAuditMutation.isPending
          }
          onCreate={handleCreateAudit}
        />
      )}

      {createError && (
        <InlineError
          title="Could not create audit"
          message={createError}
        />
      )}

      {/* ====================================================
          AUDIT SELECTOR
          ==================================================== */}

      <section className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
        <SectionHeader
          title="Select saved audit"
          description="Choose an existing audit archive to inspect or continue."
        />

        {audits.length === 0 ? (
          <EmptyAuditState />
        ) : (
          <div className="space-y-3">
            <label
              htmlFor="crawl-audit-select"
              className="block text-xs font-semibold text-slate-700"
            >
              Saved audits
            </label>

            <select
              id="crawl-audit-select"
              value={activeAuditId}
              onChange={(event) =>
                handleSelectAudit(
                  event.target.value,
                )
              }
              className="h-11 w-full rounded-lg border border-slate-200 bg-white px-3 text-sm text-slate-700 outline-none focus:border-blue-400 focus:ring-2 focus:ring-blue-100"
            >
              {audits.map((audit) => (
                <option
                  key={audit.audit_id}
                  value={audit.audit_id}
                >
                  {getAuditTarget(audit)} —{' '}
                  {getStatusLabel(audit.status)}
                </option>
              ))}
            </select>

            <div className="flex flex-wrap items-center justify-between gap-2">
              <span className="text-[10px] text-slate-400">
                {formatNumber(
                  auditsQuery.data?.total,
                )}{' '}
                saved audits returned
              </span>

              <span className="text-[10px] text-slate-400">
                Archive list refreshes automatically.
              </span>
            </div>
          </div>
        )}
      </section>

      {/* ====================================================
          SELECTED AUDIT LOADING
          ==================================================== */}

      {activeAuditId &&
        auditQuery.isLoading &&
        !selectedAudit && (
          <LoadingState />
        )}

      {/* ====================================================
          SELECTED AUDIT ERROR
          ==================================================== */}

      {auditError && (
        <InlineError
          title="Unable to retrieve selected audit"
          message={auditError}
          onRetry={() => {
            void auditQuery.refetch();
          }}
        />
      )}

      {/* ====================================================
          SELECTED AUDIT INFORMATION
          ==================================================== */}

      {selectedAudit && (
        <>
          <section className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
            <div className="flex flex-col justify-between gap-5 lg:flex-row lg:items-center">
              <div className="min-w-0">
                <div className="flex flex-wrap items-center gap-2">
                  <Globe
                    size={16}
                    className="text-slate-400"
                  />

                  <span className="text-[10px] font-semibold uppercase tracking-wider text-slate-400">
                    Selected website
                  </span>

                  <StatusBadge
                    status={currentStatus}
                  />
                </div>

                <h2 className="mt-3 break-all text-lg font-semibold text-slate-900">
                  {getAuditTarget(selectedAudit)}
                </h2>

                <p className="mt-2 break-all text-[10px] text-slate-400">
                  Audit ID: {selectedAudit.audit_id}
                </p>
              </div>

              {/* Start / Cancel controls */}

              <div className="flex flex-wrap items-center gap-2">
                {canStart && (
                  <button
                    type="button"
                    onClick={handleStart}
                    className="inline-flex h-10 items-center gap-2 rounded-lg bg-green-600 px-4 text-xs font-semibold text-white hover:bg-green-700"
                  >
                    {startAuditMutation.isPending ? (
                      <Loader2
                        size={15}
                        className="animate-spin"
                      />
                    ) : (
                      <Play size={15} />
                    )}

                    {startAuditMutation.isPending
                      ? 'Starting...'
                      : 'Start audit'}
                  </button>
                )}

                {canCancel && (
                  <button
                    type="button"
                    onClick={handleCancel}
                    disabled={
                      cancelAuditMutation.isPending
                    }
                    className="inline-flex h-10 items-center gap-2 rounded-lg bg-red-600 px-4 text-xs font-semibold text-white hover:bg-red-700 disabled:opacity-50"
                  >
                    {cancelAuditMutation.isPending ? (
                      <Loader2
                        size={15}
                        className="animate-spin"
                      />
                    ) : (
                      <StopCircle size={15} />
                    )}

                    {cancelAuditMutation.isPending
                      ? 'Cancelling...'
                      : 'Cancel audit'}
                  </button>
                )}

                {auditIsArchived && (
                  <span className="rounded-lg bg-amber-50 px-3 py-2 text-xs font-medium text-amber-700">
                    Archived audits cannot be started.
                  </span>
                )}

                {auditIsCompleted && (
                  <span className="inline-flex items-center gap-2 rounded-lg bg-green-50 px-3 py-2 text-xs font-medium text-green-700">
                    <CheckCircle2 size={14} />
                    Audit completed
                  </span>
                )}

                {auditIsFailed && (
                  <span className="inline-flex items-center gap-2 rounded-lg bg-red-50 px-3 py-2 text-xs font-medium text-red-700">
                    <XCircle size={14} />
                    Audit failed
                  </span>
                )}

                {auditIsCancelled && (
                  <span className="inline-flex items-center gap-2 rounded-lg bg-amber-50 px-3 py-2 text-xs font-medium text-amber-700">
                    <Ban size={14} />
                    Audit cancelled
                  </span>
                )}
              </div>
            </div>
          </section>

          {/* ==================================================
              ACTION ERRORS
              ================================================== */}

          {startError && (
            <InlineError
              title="Unable to start audit"
              message={startError}
            />
          )}

          {cancelError && (
            <InlineError
              title="Unable to cancel audit"
              message={cancelError}
            />
          )}

          {/* ==================================================
              CRAWL METRICS
              ================================================== */}

          <section>
            <SectionHeader
              title="Crawl statistics"
              description="Counts are taken from the selected audit's persisted API records."
            />

            <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
              <InfoCard
                label="Pages recorded"
                value={
                  pagesQuery.isLoading
                    ? '...'
                    : formatNumber(
                        crawledPages,
                      )
                }
                description="Total page records returned by the backend."
                icon={<Database size={20} />}
              />

              <InfoCard
                label="Audit status"
                value={getStatusLabel(
                  currentStatus,
                )}
                description="Current lifecycle status in the audit database."
                icon={<Activity size={20} />}
              />

              <InfoCard
                label="Started"
                value={
                  selectedAudit.started_at
                    ? formatDate(
                        selectedAudit.started_at,
                      )
                    : 'Not started'
                }
                description="Recorded execution start time."
                icon={<Play size={20} />}
              />

              <InfoCard
                label="Last activity"
                value={formatRelativeDate(
                  getAuditTimestamp(
                    selectedAudit,
                  ),
                )}
                description="Most recent audit timestamp available."
                icon={<Clock3 size={20} />}
              />
            </div>

            {pagesError && (
              <div className="mt-4">
                <InlineError
                  title="Page count unavailable"
                  message={pagesError}
                  onRetry={() => {
                    void pagesQuery.refetch();
                  }}
                />
              </div>
            )}
          </section>

          {/* ==================================================
              CRAWL STATUS
              ================================================== */}

          <section className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
            <SectionHeader
              title="Execution status"
              description="Current audit lifecycle information."
            />

            <div className="flex flex-col gap-4 sm:flex-row sm:items-center sm:justify-between">
              <div className="flex items-center gap-3">
                <div
                  className={[
                    'flex h-11 w-11 items-center justify-center rounded-xl',
                    auditIsCompleted
                      ? 'bg-green-50 text-green-600'
                      : auditIsFailed
                        ? 'bg-red-50 text-red-600'
                        : auditIsCancelled
                          ? 'bg-amber-50 text-amber-600'
                          : auditIsActive
                            ? 'bg-blue-50 text-blue-600'
                            : 'bg-slate-100 text-slate-500',
                  ].join(' ')}
                >
                  {auditIsCompleted ? (
                    <CheckCircle2 size={21} />
                  ) : auditIsFailed ? (
                    <XCircle size={21} />
                  ) : auditIsCancelled ? (
                    <Ban size={21} />
                  ) : auditIsActive ? (
                    <Loader2
                      size={21}
                      className="animate-spin"
                    />
                  ) : (
                    <Activity size={21} />
                  )}
                </div>

                <div>
                  <p className="text-sm font-semibold text-slate-800">
                    {getStatusLabel(currentStatus)}
                  </p>

                  <p className="mt-1 text-[11px] text-slate-500">
                    {auditIsActive
                      ? 'The backend reports an active audit state.'
                      : auditIsCompleted
                        ? 'The backend reports that execution has completed.'
                        : auditIsFailed
                          ? 'The backend reports an execution failure.'
                          : auditIsCancelled
                            ? 'The backend reports a cancelled audit.'
                            : 'The audit is available for execution.'}
                  </p>
                </div>
              </div>

              <div className="flex flex-wrap items-center gap-2 text-[10px] text-slate-400">
                <RefreshCw
                  size={13}
                  className={
                    auditQuery.isFetching
                      ? 'animate-spin'
                      : ''
                  }
                />

                {auditIsActive
                  ? 'Status polling enabled'
                  : 'Automatic status polling paused'}
              </div>
            </div>

            {auditIsActive && (
              <div className="mt-5 rounded-lg border border-blue-100 bg-blue-50/60 p-3">
                <div className="flex items-start gap-2">
                  <Info
                    size={15}
                    className="mt-0.5 shrink-0 text-blue-600"
                  />

                  <p className="text-[11px] leading-5 text-blue-800">
                    The application checks the audit
                    status periodically. An exact crawl
                    percentage is not displayed because
                    the current audit detail endpoint
                    does not provide a verified progress
                    percentage.
                  </p>
                </div>
              </div>
            )}
          </section>

          {/* ==================================================
              ACTIVITY TIMELINE
              ================================================== */}

          <ActivityTimeline
            audit={selectedAudit}
          />

          {/* ==================================================
              AUDIT DETAILS
              ================================================== */}

          <section className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
            <SectionHeader
              title="Audit details"
              description="Lifecycle and archive metadata."
            />

            <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-3">
              <div>
                <p className="text-[10px] font-medium uppercase tracking-wide text-slate-400">
                  Created
                </p>

                <p className="mt-2 text-xs font-medium text-slate-700">
                  {formatDate(
                    selectedAudit.created_at,
                  )}
                </p>
              </div>

              <div>
                <p className="text-[10px] font-medium uppercase tracking-wide text-slate-400">
                  Started
                </p>

                <p className="mt-2 text-xs font-medium text-slate-700">
                  {formatDate(
                    selectedAudit.started_at,
                  )}
                </p>
              </div>

              <div>
                <p className="text-[10px] font-medium uppercase tracking-wide text-slate-400">
                  Completed
                </p>

                <p className="mt-2 text-xs font-medium text-slate-700">
                  {formatDate(
                    selectedAudit.completed_at,
                  )}
                </p>
              </div>

              <div>
                <p className="text-[10px] font-medium uppercase tracking-wide text-slate-400">
                  Archive state
                </p>

                <p className="mt-2 text-xs font-medium text-slate-700">
                  {auditIsArchived
                    ? 'Archived'
                    : 'Active archive'}
                </p>
              </div>

              <div>
                <p className="text-[10px] font-medium uppercase tracking-wide text-slate-400">
                  Database
                </p>

                <p className="mt-2 break-all text-xs font-medium text-slate-700">
                  {selectedAudit.database ??
                    'Not supplied'}
                </p>
              </div>

              <div>
                <p className="text-[10px] font-medium uppercase tracking-wide text-slate-400">
                  Audit identifier
                </p>

                <p className="mt-2 break-all text-xs font-medium text-slate-700">
                  {selectedAudit.audit_id}
                </p>
              </div>
            </div>
          </section>
        </>
      )}

      {/* ====================================================
          NO SELECTED AUDIT
          ==================================================== */}

      {!activeAuditId &&
        audits.length === 0 &&
        !showCreateForm && (
          <EmptyAuditState />
        )}

      {/* ====================================================
          FOOTER
          ==================================================== */}

      <footer className="flex flex-wrap items-center justify-between gap-3 border-t border-slate-200 pt-4">
        <div className="flex items-center gap-2 text-[10px] text-slate-400">
          <ShieldCheck size={13} />

          <span>
            Audit operations are handled by the local Python backend.
          </span>
        </div>

        <span className="text-[10px] text-slate-400">
          Automatic polling: 5 seconds while active
        </span>
      </footer>
    </main>
  );
}

export default CrawlPage;
