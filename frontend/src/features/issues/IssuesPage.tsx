
/**
 * SEO Auditor - Issues Dashboard
 *
 * File:
 * frontend/src/features/issues/IssuesPage.tsx
 *
 * Phase 9 - Dashboard feature pages.
 *
 * Backend contracts:
 * GET   /audits/{audit_id}/findings
 * GET   /audits/{audit_id}/findings/summary
 * GET   /audits/{audit_id}/findings/confirmed
 * GET   /audits/{audit_id}/findings/by-page/{page_id}
 * GET   /audits/{audit_id}/findings/{finding_id}
 * PATCH /audits/{audit_id}/findings/{finding_id}/status
 *
 * Important:
 * - Confirmed issues are never inferred by this component.
 * - Observations, opportunities, diagnostics and unverified
 *   records retain their original classification.
 * - Filtering and pagination are server-side.
 * - Status updates do not change severity or classification.
 */

import { useMemo, useState } from 'react';
import type { ReactNode } from 'react';

import {
  useMutation,
  useQuery,
  useQueryClient,
} from '@tanstack/react-query';

import {
  AlertCircle,
  AlertOctagon,
  AlertTriangle,
  ArrowDown,
  ArrowUp,
  Check,
  ChevronDown,
  ChevronLeft,
  ChevronRight,
  CircleHelp,
  ClipboardList,
  Clock3,
  ExternalLink,
  FileSearch,
  FileText,
  Filter,
  Info,
  LoaderCircle,
  RefreshCw,
  Search,
  ShieldAlert,
  ShieldCheck,
  Sparkles,
  Target,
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

const QUERY_ROOT = ['issues-dashboard'] as const;

const DEFAULT_PAGE_SIZE = 50;

const PAGE_SIZES = [25, 50, 100] as const;

const FINDING_TYPES = [
  {
    value: 'confirmed_issue',
    label: 'Confirmed issues',
    description: 'Evidence-backed actionable SEO problems.',
  },
  {
    value: 'opportunity',
    label: 'Opportunities',
    description: 'Potential improvements that are not confirmed defects.',
  },
  {
    value: 'observation',
    label: 'Observations',
    description: 'Descriptive analytical findings.',
  },
  {
    value: 'informational',
    label: 'Informational',
    description: 'Informational results without an actionable defect.',
  },
  {
    value: 'diagnostic',
    label: 'Diagnostics',
    description: 'Analysis-related diagnostic records.',
  },
  {
    value: 'unverified',
    label: 'Unverified',
    description: 'Results that cannot yet be confirmed.',
  },
] as const;

const SEVERITIES = [
  'critical',
  'high',
  'medium',
  'low',
  'info',
  'informational',
] as const;

const PRIORITIES = [
  'critical',
  'high',
  'medium',
  'low',
] as const;

/**
 * These values are accepted by the actual FindingRepository.
 *
 * The UI deliberately uses the repository's lifecycle values,
 * rather than assuming that the domain enum is the only
 * lifecycle vocabulary available in stored audit databases.
 */
const LIFECYCLE_STATUSES = [
  'open',
  'acknowledged',
  'in_progress',
  'resolved',
  'ignored',
  'reopened',
] as const;

/**
 * These are actual column names from the supplied initial
 * SQLite migration.
 *
 * The findings API validates sort_by against the real table.
 * Do not send arbitrary frontend property names.
 */
const SORT_FIELDS = [
  { value: 'created_at', label: 'Date created' },
  { value: 'updated_at', label: 'Last updated' },
  { value: 'first_seen_at', label: 'First observed' },
  { value: 'severity', label: 'Severity' },
  { value: 'priority', label: 'Priority' },
  { value: 'status', label: 'Tracking status' },
  { value: 'category', label: 'Category' },
  { value: 'rule_id', label: 'Rule ID' },
  { value: 'title', label: 'Finding title' },
] as const;

// ============================================================================
// API RESPONSE TYPES
// ============================================================================

interface AuditRecord {
  audit_id: string;
  target?: string | null;
  normalized_site?: string | null;
  status?: string | null;
  created_at?: string | null;
  is_archived?: boolean;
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

interface FindingEvidence {
  evidence_id?: string;
  source_type?: string;
  source_url?: string | null;
  field_path?: string | null;
  selector?: string | null;
  excerpt?: string | null;
  observed_value?: unknown;
  expected_value?: unknown;
  evidence_ref?: string | null;
  captured_at?: string | null;
  details?: Record<string, unknown>;
  [key: string]: unknown;
}

/**
 * The API returns actual SQLite columns and any supported
 * deserialized JSON payload fields.
 *
 * Both canonical domain names and legacy migration names
 * are accepted by the presentation layer.
 */
interface FindingRecord {
  finding_id: string;
  audit_id?: string;

  fingerprint?: string | null;

  rule_id?: string | null;

  category?: string | null;
  category_id?: string | null;

  finding_type?: string | null;

  severity?: string | null;
  priority?: string | number | null;

  status?: string | null;

  title?: string | null;
  name?: string | null;

  description?: string | null;
  message?: string | null;

  page_id?: string | null;

  resource_id?: string | null;

  url?: string | null;
  affected_url?: string | null;

  entity_type?: string | null;
  entity_id?: string | null;
  affected_entity_type?: string | null;
  affected_entity_id?: string | null;

  observed_value?: unknown;
  expected_value?: unknown;

  observed_value_json?: unknown;

  evidence?: FindingEvidence[] | Record<string, unknown> | null;
  evidence_json?: unknown;

  why_it_matters?: string | null;
  rationale?: string | null;

  recommended_action?: string | null;
  recommendation?: string | null;

  confidence?: number | null;

  first_seen_at?: string | null;
  last_seen_at?: string | null;
  created_at?: string | null;
  updated_at?: string | null;
  resolved_at?: string | null;

  source_module?: string | null;
  source?: string | null;
  analysis_module?: string | null;

  tags?: string[] | null;
  metadata?: Record<string, unknown> | null;
  payload?: Record<string, unknown> | null;

  [key: string]: unknown;
}

interface FindingsResponse extends PageResponse<FindingRecord> {
  audit_id: string;
  filters?: Record<string, unknown>;
  sorting?: {
    sort_by?: string;
    sort_order?: string;
  };
}

interface FindingSummary {
  audit_id: string;
  total: number;
  confirmed_issues: number;
  observations: number;
  opportunities: number;
  informational: number;
  diagnostics: number;
  unverified: number;

  by_type?: Record<string, number>;
  by_severity?: Record<string, number>;
  by_status?: Record<string, number>;
}

interface FindingDetailResponse {
  audit_id: string;
  finding: FindingRecord;
}

interface FindingStatusUpdateResponse {
  audit_id: string;
  finding: FindingRecord;
}

interface FindingsByPageResponse extends PageResponse<FindingRecord> {
  audit_id: string;
  page_id: string;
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
    return '—';
  }

  return new Intl.NumberFormat().format(number);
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

function formatConfidence(value: unknown): string {
  const confidence = asNumber(value);

  if (confidence === null) {
    return 'Not recorded';
  }

  const percentage =
    confidence <= 1
      ? confidence * 100
      : confidence;

  return `${percentage.toFixed(1)}%`;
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

function getFindingTitle(
  finding: FindingRecord,
): string {
  return (
    asText(finding.title) ??
    asText(finding.name) ??
    asText(finding.rule_id) ??
    'Untitled finding'
  );
}

function getFindingDescription(
  finding: FindingRecord,
): string {
  return (
    asText(finding.description) ??
    asText(finding.message) ??
    asText(finding.why_it_matters) ??
    asText(finding.rationale) ??
    'No description was recorded.'
  );
}

function getFindingCategory(
  finding: FindingRecord,
): string {
  return (
    asText(finding.category_id) ??
    asText(finding.category) ??
    'Uncategorized'
  );
}

function getFindingUrl(
  finding: FindingRecord,
): string {
  return (
    asText(finding.url) ??
    asText(finding.affected_url) ??
    'URL not recorded'
  );
}

function getRecommendation(
  finding: FindingRecord,
): string {
  return (
    asText(finding.recommended_action) ??
    asText(finding.recommendation) ??
    'No recommendation was recorded.'
  );
}

function getRationale(
  finding: FindingRecord,
): string {
  return (
    asText(finding.why_it_matters) ??
    asText(finding.rationale) ??
    'No additional rationale was recorded.'
  );
}

function getEvidence(
  finding: FindingRecord,
): FindingEvidence[] {
  const raw = finding.evidence ?? finding.evidence_json;

  if (Array.isArray(raw)) {
    return raw as FindingEvidence[];
  }

  if (
    raw &&
    typeof raw === 'object'
  ) {
    const object = raw as Record<string, unknown>;

    if (Array.isArray(object.items)) {
      return object.items as FindingEvidence[];
    }

    return [object as FindingEvidence];
  }

  return [];
}

function getObservedValue(
  finding: FindingRecord,
): unknown {
  return (
    finding.observed_value ??
    finding.observed_value_json ??
    null
  );
}

function getExpectedValue(
  finding: FindingRecord,
): unknown {
  return finding.expected_value ?? null;
}

function getFindingType(
  finding: FindingRecord,
): string {
  return (
    asText(finding.finding_type) ??
    'unverified'
  ).toLowerCase();
}

function getSeverity(
  finding: FindingRecord,
): string {
  return (
    asText(finding.severity) ??
    'unknown'
  ).toLowerCase();
}

function getStatus(
  finding: FindingRecord,
): string {
  return (
    asText(finding.status) ??
    'open'
  ).toLowerCase();
}

function getPriority(
  finding: FindingRecord,
): string {
  return asText(finding.priority) ?? 'Not assigned';
}

function getPageUrl(page: PageRecord): string {
  return (
    asText(page.final_url) ??
    asText(page.normalized_url) ??
    asText(page.requested_url) ??
    page.page_id
  );
}

function getAuditTitle(audit: AuditRecord): string {
  return (
    asText(audit.target) ??
    asText(audit.normalized_site) ??
    audit.audit_id
  );
}

function getErrorMessage(error: unknown): string {
  if (error instanceof Error) {
    return error.message;
  }

  return 'An unexpected API error occurred.';
}

function safeJson(value: unknown): string {
  try {
    return JSON.stringify(value, null, 2);
  } catch {
    return String(value);
  }
}

// ============================================================================
// VISUAL HELPERS
// ============================================================================

function severityStyle(severity: string): string {
  switch (severity.toLowerCase()) {
    case 'critical':
      return 'bg-red-100 text-red-800';

    case 'high':
      return 'bg-orange-100 text-orange-800';

    case 'medium':
      return 'bg-amber-100 text-amber-800';

    case 'low':
      return 'bg-blue-100 text-blue-800';

    case 'info':
    case 'informational':
      return 'bg-slate-100 text-slate-700';

    default:
      return 'bg-slate-100 text-slate-600';
  }
}

function severityIcon(severity: string): ReactNode {
  switch (severity.toLowerCase()) {
    case 'critical':
      return <AlertOctagon size={14} />;

    case 'high':
      return <AlertTriangle size={14} />;

    case 'medium':
      return <AlertCircle size={14} />;

    case 'low':
      return <Info size={14} />;

    default:
      return <CircleHelp size={14} />;
  }
}

function statusStyle(status: string): string {
  switch (status.toLowerCase()) {
    case 'resolved':
      return 'bg-emerald-50 text-emerald-700';

    case 'in_progress':
      return 'bg-blue-50 text-blue-700';

    case 'ignored':
      return 'bg-slate-200 text-slate-600';

    case 'acknowledged':
      return 'bg-violet-50 text-violet-700';

    case 'reopened':
      return 'bg-orange-50 text-orange-700';

    default:
      return 'bg-amber-50 text-amber-700';
  }
}

function classificationStyle(type: string): string {
  switch (type) {
    case 'confirmed_issue':
      return 'bg-red-50 text-red-700';

    case 'opportunity':
      return 'bg-blue-50 text-blue-700';

    case 'observation':
      return 'bg-violet-50 text-violet-700';

    case 'informational':
      return 'bg-slate-100 text-slate-700';

    case 'diagnostic':
      return 'bg-orange-50 text-orange-700';

    case 'unverified':
      return 'bg-amber-50 text-amber-700';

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

function ClassificationBadge({
  type,
}: {
  type: string;
}) {
  return (
    <span
      className={`inline-flex rounded-full px-2.5 py-1 text-[10px] font-semibold ${classificationStyle(type)}`}
    >
      {formatLabel(type)}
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

function Loading({
  label = 'Loading findings...',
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
            Unable to load findings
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
  icon = <FileSearch size={22} />,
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

export function IssuesPage() {
  const queryClient = useQueryClient();

  // --------------------------------------------------------------------------
  // Local UI state
  // --------------------------------------------------------------------------

  const [auditId, setAuditId] = useState('');

  const [findingType, setFindingType] = useState(
    'confirmed_issue',
  );

  const [searchInput, setSearchInput] = useState('');
  const [search, setSearch] = useState('');

  const [severity, setSeverity] = useState('');
  const [priority, setPriority] = useState('');
  const [trackingStatus, setTrackingStatus] = useState('');

  const [categoryId, setCategoryId] = useState('');
  const [ruleId, setRuleId] = useState('');

  const [pageId, setPageId] = useState('');

  const [sortBy, setSortBy] = useState('created_at');
  const [sortOrder, setSortOrder] = useState<'asc' | 'desc'>('desc');

  const [limit, setLimit] = useState(DEFAULT_PAGE_SIZE);
  const [offset, setOffset] = useState(0);

  const [selectedFindingId, setSelectedFindingId] = useState('');

  const [selectedStatus, setSelectedStatus] = useState('');
  const [statusNote, setStatusNote] = useState('');

  const [activeTab, setActiveTab] = useState<
    'all' | 'details' | 'page'
  >('all');

  // --------------------------------------------------------------------------
  // Load saved audits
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
  // Load finding summary
  // --------------------------------------------------------------------------

  const summaryQuery = useQuery({
    queryKey: [
      ...QUERY_ROOT,
      activeAuditId,
      'summary',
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
    staleTime: 20_000,
  });

  // --------------------------------------------------------------------------
  // Load findings using the actual server-side query contract
  // --------------------------------------------------------------------------

  const findingsQuery = useQuery({
    queryKey: [
      ...QUERY_ROOT,
      activeAuditId,
      'list',
      findingType,
      search,
      severity,
      priority,
      trackingStatus,
      categoryId,
      ruleId,
      pageId,
      sortBy,
      sortOrder,
      limit,
      offset,
    ],

    queryFn: ({ signal }) =>
      apiRequest<FindingsResponse>(
        `/audits/${encodeURIComponent(activeAuditId)}/findings`,
        {
          method: 'GET',

          query: {
            finding_type:
              findingType === 'all'
                ? undefined
                : findingType,

            search: search || undefined,

            severity: severity || undefined,

            priority: priority || undefined,

            status: trackingStatus || undefined,

            category_id: categoryId.trim() || undefined,

            rule_id: ruleId.trim() || undefined,

            page_id: pageId || undefined,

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

  const findings = findingsQuery.data?.items ?? [];

  const totalFindings =
    findingsQuery.data?.total ?? 0;

  // --------------------------------------------------------------------------
  // Load audited pages for page filtering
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
  // Load individual finding
  // --------------------------------------------------------------------------

  const detailQuery = useQuery({
    queryKey: [
      ...QUERY_ROOT,
      activeAuditId,
      'detail',
      selectedFindingId,
    ],

    queryFn: ({ signal }) =>
      apiRequest<FindingDetailResponse>(
        `/audits/${encodeURIComponent(activeAuditId)}/findings/${encodeURIComponent(selectedFindingId)}`,
        {
          method: 'GET',
          signal,
        },
      ),

    enabled: Boolean(
      activeAuditId && selectedFindingId,
    ),

    staleTime: 20_000,
  });

  const selectedFinding = detailQuery.data?.finding;

  // --------------------------------------------------------------------------
  // Findings associated with an individual page
  // --------------------------------------------------------------------------

  const pageFindingsQuery = useQuery({
    queryKey: [
      ...QUERY_ROOT,
      activeAuditId,
      'page-findings',
      pageId,
    ],

    queryFn: ({ signal }) =>
      apiRequest<FindingsByPageResponse>(
        `/audits/${encodeURIComponent(activeAuditId)}/findings/by-page/${encodeURIComponent(pageId)}`,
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
  // Update finding tracking status
  // --------------------------------------------------------------------------

  const statusMutation = useMutation({
    mutationFn: ({
      findingId,
      status,
    }: {
      findingId: string;
      status: string;
    }) =>
      apiRequest<FindingStatusUpdateResponse>(
        `/audits/${encodeURIComponent(activeAuditId)}/findings/${encodeURIComponent(findingId)}/status`,
        {
          method: 'PATCH',

          body: {
            status,
            status_note: statusNote.trim() || undefined,
          },
        },
      ),

    onSuccess: async (response) => {
      setSelectedStatus(response.finding.status ?? '');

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
            response.finding.finding_id,
          ],
        }),

        queryClient.invalidateQueries({
          queryKey: [
            ...QUERY_ROOT,
            activeAuditId,
            'page-findings',
          ],
        }),
      ]);

      setStatusNote('');
    },
  });

  // --------------------------------------------------------------------------
  // Current result metrics
  //
  // Summary counts come from the server.
  // These metrics are not recalculated from the current page.
  // --------------------------------------------------------------------------

  const summary = summaryQuery.data;

  const summaryMetrics = useMemo(() => {
    return {
      total: summary?.total ?? 0,
      confirmed: summary?.confirmed_issues ?? 0,
      opportunities: summary?.opportunities ?? 0,
      observations: summary?.observations ?? 0,
      unverified: summary?.unverified ?? 0,
      informational: summary?.informational ?? 0,
      diagnostics: summary?.diagnostics ?? 0,
    };
  }, [summary]);

  const selectedPage = pages.find(
    (page) => page.page_id === pageId,
  );

  // --------------------------------------------------------------------------
  // Event handlers
  // --------------------------------------------------------------------------

  function resetOffset() {
    setOffset(0);
  }

  function changeAudit(nextAuditId: string) {
    setAuditId(nextAuditId);

    setFindingType('confirmed_issue');

    setSearchInput('');
    setSearch('');

    setSeverity('');
    setPriority('');
    setTrackingStatus('');

    setCategoryId('');
    setRuleId('');

    setPageId('');

    setSortBy('created_at');
    setSortOrder('desc');

    setLimit(DEFAULT_PAGE_SIZE);
    setOffset(0);

    setSelectedFindingId('');
    setSelectedStatus('');
    setStatusNote('');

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
    setPriority('');
    setTrackingStatus('');

    setCategoryId('');
    setRuleId('');

    setPageId('');

    setSortBy('created_at');
    setSortOrder('desc');

    resetOffset();
  }

  function openFinding(finding: FindingRecord) {
    setSelectedFindingId(finding.finding_id);

    setSelectedStatus(getStatus(finding));

    setActiveTab('details');
  }

  function refresh() {
    void auditsQuery.refetch();

    if (activeAuditId) {
      void summaryQuery.refetch();
      void findingsQuery.refetch();
      void pagesQuery.refetch();
    }

    if (selectedFindingId) {
      void detailQuery.refetch();
    }

    if (pageId) {
      void pageFindingsQuery.refetch();
    }
  }

  // --------------------------------------------------------------------------
  // Initial loading
  // --------------------------------------------------------------------------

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
          Issues
        </h1>

        <ErrorNotice
          error={auditsQuery.error}
          retry={() => void auditsQuery.refetch()}
        />
      </main>
    );
  }

  // ==========================================================================
  // PAGE
  // ==========================================================================

  return (
    <main className="mx-auto w-full max-w-[1600px] space-y-5 p-5 sm:p-7">

      {/* ------------------------------------------------------------------ */}
      {/* Header */}
      {/* ------------------------------------------------------------------ */}

      <header className="flex flex-col justify-between gap-4 sm:flex-row sm:items-start">
        <div className="flex items-center gap-3">
          <div className="flex h-11 w-11 items-center justify-center rounded-xl bg-red-50 text-red-600">
            <ShieldAlert size={22} />
          </div>

          <div>
            <h1 className="text-2xl font-semibold tracking-tight text-slate-900">
              SEO Issues
            </h1>

            <p className="mt-1 text-xs text-slate-500">
              Investigate confirmed SEO issues, supporting evidence and improvement opportunities.
            </p>
          </div>
        </div>

        <button
          type="button"
          onClick={refresh}
          disabled={
            auditsQuery.isFetching ||
            findingsQuery.isFetching ||
            summaryQuery.isFetching
          }
          className="inline-flex h-9 items-center justify-center gap-2 rounded-lg border border-slate-200 bg-white px-3 text-xs font-semibold text-slate-600 hover:bg-slate-50 disabled:opacity-50"
        >
          <RefreshCw
            size={14}
            className={
              findingsQuery.isFetching
                ? 'animate-spin'
                : ''
            }
          />

          Refresh
        </button>
      </header>

      {/* ------------------------------------------------------------------ */}
      {/* Audit selector */}
      {/* ------------------------------------------------------------------ */}

      <Panel className="p-4 sm:p-5">
        <div className="mb-3 flex items-center gap-2">
          <ClipboardList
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
            description="Run or import an audit before reviewing SEO findings."
          />
        ) : (
          <>
            <label
              htmlFor="issues-audit"
              className="mb-2 block text-xs font-semibold text-slate-700"
            >
              Website audit
            </label>

            <select
              id="issues-audit"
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

                <span className="rounded-full bg-slate-100 px-2.5 py-1 text-[10px] font-semibold text-slate-600">
                  {formatLabel(activeAudit.status)}
                </span>
              </div>
            )}
          </>
        )}
      </Panel>

      {!activeAuditId ? (
        <EmptyState
          title="Select an audit"
          description="Choose an audit to load its findings."
        />
      ) : (
        <>
          {/* -------------------------------------------------------------- */}
          {/* Classification integrity notice */}
          {/* -------------------------------------------------------------- */}

          <div className="rounded-lg border border-blue-200 bg-blue-50/60 p-4">
            <div className="flex items-start gap-3">
              <ShieldCheck
                size={17}
                className="mt-0.5 shrink-0 text-blue-700"
              />

              <div>
                <p className="text-xs font-semibold text-blue-900">
                  Evidence-based finding classification
                </p>

                <p className="mt-1 text-[11px] leading-5 text-blue-800">
                  Confirmed issues are kept separate from observations,
                  opportunities, diagnostics and unverified results.
                  A finding is displayed according to its stored backend
                  classification. This dashboard does not promote
                  analytical results into confirmed SEO defects.
                </p>
              </div>
            </div>
          </div>

          {/* -------------------------------------------------------------- */}
          {/* Summary metrics */}
          {/* -------------------------------------------------------------- */}

          {summaryQuery.isError && (
            <ErrorNotice
              error={summaryQuery.error}
              retry={() => void summaryQuery.refetch()}
            />
          )}

          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 xl:grid-cols-4">
            <Metric
              label="All findings"
              value={formatNumber(summaryMetrics.total)}
              description="All stored finding classifications."
              icon={<ClipboardList size={18} />}
            />

            <Metric
              label="Confirmed issues"
              value={formatNumber(summaryMetrics.confirmed)}
              description="Explicitly classified, evidence-backed SEO issues."
              icon={<ShieldAlert size={18} />}
            />

            <Metric
              label="Opportunities"
              value={formatNumber(summaryMetrics.opportunities)}
              description="Potential improvements, not confirmed defects."
              icon={<Sparkles size={18} />}
            />

            <Metric
              label="Observations"
              value={formatNumber(summaryMetrics.observations)}
              description="Descriptive analysis results."
              icon={<FileSearch size={18} />}
            />
          </div>

          {/* -------------------------------------------------------------- */}
          {/* Classification breakdown */}
          {/* -------------------------------------------------------------- */}

          <Panel>
            <div className="border-b border-slate-100 px-4 py-4 sm:px-5">
              <h2 className="text-sm font-semibold text-slate-900">
                Finding classification breakdown
              </h2>

              <p className="mt-1 text-[11px] text-slate-500">
                Server-reported counts by finding classification.
              </p>
            </div>

            {summaryQuery.isLoading && !summary ? (
              <Loading label="Loading finding statistics..." />
            ) : summary ? (
              <div className="grid grid-cols-2 gap-3 p-4 sm:grid-cols-3 xl:grid-cols-6">
                {[
                  {
                    label: 'Confirmed issues',
                    value: summary.confirmed_issues,
                    type: 'confirmed_issue',
                  },
                  {
                    label: 'Opportunities',
                    value: summary.opportunities,
                    type: 'opportunity',
                  },
                  {
                    label: 'Observations',
                    value: summary.observations,
                    type: 'observation',
                  },
                  {
                    label: 'Informational',
                    value: summary.informational,
                    type: 'informational',
                  },
                  {
                    label: 'Diagnostics',
                    value: summary.diagnostics,
                    type: 'diagnostic',
                  },
                  {
                    label: 'Unverified',
                    value: summary.unverified,
                    type: 'unverified',
                  },
                ].map((item) => (
                  <button
                    key={item.type}
                    type="button"
                    onClick={() => {
                      setFindingType(item.type);
                      setOffset(0);
                      setActiveTab('all');
                    }}
                    className="rounded-lg border border-slate-200 p-3 text-left transition hover:border-blue-300 hover:bg-blue-50/40"
                  >
                    <span
                      className={`inline-flex rounded-full px-2 py-1 text-[9px] font-semibold ${classificationStyle(item.type)}`}
                    >
                      {formatLabel(item.type)}
                    </span>

                    <p className="mt-2 text-xl font-semibold text-slate-900">
                      {formatNumber(item.value)}
                    </p>

                    <p className="mt-1 text-[10px] text-slate-500">
                      {item.label}
                    </p>
                  </button>
                ))}
              </div>
            ) : (
              <EmptyState
                title="Summary unavailable"
                description="The findings summary endpoint did not return data."
              />
            )}
          </Panel>

          {/* -------------------------------------------------------------- */}
          {/* Search and filters */}
          {/* -------------------------------------------------------------- */}

          <Panel>
            <div className="border-b border-slate-100 px-4 py-4 sm:px-5">
              <div className="flex items-center gap-2">
                <Filter size={15} className="text-slate-500" />

                <h2 className="text-sm font-semibold text-slate-900">
                  Find and filter issues
                </h2>
              </div>

              <p className="mt-1 text-[11px] text-slate-500">
                Search and filter using the canonical findings API.
              </p>
            </div>

            <div className="grid grid-cols-1 gap-3 p-4 sm:grid-cols-2 xl:grid-cols-4">

              {/* Search */}

              <label className="sm:col-span-2">
                <span className="mb-1.5 block text-[10px] font-semibold text-slate-500">
                  Search findings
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
                      placeholder="Search title, URL, rule, evidence..."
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

              {/* Classification */}

              <label>
                <span className="mb-1.5 block text-[10px] font-semibold text-slate-500">
                  Classification
                </span>

                <select
                  value={findingType}
                  onChange={(event) => {
                    setFindingType(event.target.value);
                    resetOffset();
                  }}
                  className="h-10 w-full rounded-lg border border-slate-200 bg-white px-3 text-xs"
                >
                  <option value="all">
                    All classifications
                  </option>

                  {FINDING_TYPES.map((type) => (
                    <option
                      key={type.value}
                      value={type.value}
                    >
                      {type.label}
                    </option>
                  ))}
                </select>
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

              {/* Priority */}

              <label>
                <span className="mb-1.5 block text-[10px] font-semibold text-slate-500">
                  Priority
                </span>

                <select
                  value={priority}
                  onChange={(event) => {
                    setPriority(event.target.value);
                    resetOffset();
                  }}
                  className="h-10 w-full rounded-lg border border-slate-200 bg-white px-3 text-xs"
                >
                  <option value="">All priorities</option>

                  {PRIORITIES.map((item) => (
                    <option key={item} value={item}>
                      {formatLabel(item)}
                    </option>
                  ))}
                </select>
              </label>

              {/* Tracking status */}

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

                  {LIFECYCLE_STATUSES.map((item) => (
                    <option key={item} value={item}>
                      {formatLabel(item)}
                    </option>
                  ))}
                </select>
              </label>

              {/* Category */}

              <label>
                <span className="mb-1.5 block text-[10px] font-semibold text-slate-500">
                  Category ID
                </span>

                <input
                  value={categoryId}
                  maxLength={128}
                  onChange={(event) =>
                    setCategoryId(event.target.value)
                  }
                  onKeyDown={(event) => {
                    if (event.key === 'Enter') {
                      resetOffset();
                    }
                  }}
                  placeholder="e.g. metadata"
                  className="h-10 w-full rounded-lg border border-slate-200 px-3 text-xs outline-none focus:border-blue-400"
                />
              </label>

              {/* Rule */}

              <label>
                <span className="mb-1.5 block text-[10px] font-semibold text-slate-500">
                  Rule ID
                </span>

                <input
                  value={ruleId}
                  maxLength={128}
                  onChange={(event) =>
                    setRuleId(event.target.value)
                  }
                  onKeyDown={(event) => {
                    if (event.key === 'Enter') {
                      resetOffset();
                    }
                  }}
                  placeholder="e.g. META-001"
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

              {/* Sorting */}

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
                {formatNumber(totalFindings)} matching findings
              </span>

              {findingType !== 'all' && (
                <span className="rounded-full bg-blue-50 px-2 py-1 text-blue-700">
                  {formatLabel(findingType)}
                </span>
              )}

              {severity && (
                <span className="rounded-full bg-slate-100 px-2 py-1">
                  Severity: {formatLabel(severity)}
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
          {/* Main findings explorer */}
          {/* -------------------------------------------------------------- */}

          <Panel>
            <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-200 px-4 py-4 sm:px-5">
              <div>
                <h2 className="text-sm font-semibold text-slate-900">
                  Findings explorer
                </h2>

                <p className="mt-1 text-xs text-slate-500">
                  Inspect finding descriptions, classifications and evidence.
                </p>
              </div>

              <div className="flex flex-wrap gap-2">
                {([
                  ['all', 'Findings'],
                  ['details', 'Finding details'],
                  ['page', 'By page'],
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
            {/* Findings list */}
            {/* ========================================================== */}

            {activeTab === 'all' && (
              <>
                {findingsQuery.isLoading &&
                !findingsQuery.data ? (
                  <Loading label="Loading canonical findings..." />
                ) : findingsQuery.isError ? (
                  <ErrorNotice
                    error={findingsQuery.error}
                    retry={() => void findingsQuery.refetch()}
                  />
                ) : findings.length === 0 ? (
                  <EmptyState
                    title="No findings found"
                    description="No records match the selected classification and filters. Clear the filters or choose another classification."
                    icon={<ShieldCheck size={22} />}
                  />
                ) : (
                  <>
                    <div className="divide-y divide-slate-100">
                      {findings.map((finding) => {
                        const type = getFindingType(finding);
                        const currentSeverity = getSeverity(finding);
                        const currentStatus = getStatus(finding);

                        return (
                          <article
                            key={finding.finding_id}
                            className="flex flex-col gap-3 px-4 py-4 hover:bg-slate-50/70 sm:flex-row sm:items-start sm:px-5"
                          >
                            <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-lg bg-slate-100 text-slate-600">
                              {severityIcon(currentSeverity)}
                            </div>

                            <div className="min-w-0 flex-1">
                              <div className="flex flex-wrap items-center gap-2">
                                <ClassificationBadge type={type} />

                                <SeverityBadge
                                  severity={currentSeverity}
                                />

                                <StatusBadge
                                  status={currentStatus}
                                />
                              </div>

                              <h3 className="mt-2 text-xs font-semibold leading-5 text-slate-900">
                                {getFindingTitle(finding)}
                              </h3>

                              <p className="mt-1 line-clamp-2 text-[11px] leading-5 text-slate-600">
                                {getFindingDescription(finding)}
                              </p>

                              <div className="mt-2 flex flex-wrap gap-x-4 gap-y-1 text-[10px] text-slate-500">
                                <span>
                                  Category: {getFindingCategory(finding)}
                                </span>

                                <span>
                                  Rule: {asText(finding.rule_id) ?? 'Not recorded'}
                                </span>

                                <span>
                                  Priority: {formatLabel(getPriority(finding))}
                                </span>
                              </div>

                              <p className="mt-2 break-all text-[10px] text-slate-500">
                                {getFindingUrl(finding)}
                              </p>

                              <div className="mt-2 flex flex-wrap gap-x-4 gap-y-1 text-[10px] text-slate-400">
                                <span>
                                  ID: {finding.finding_id}
                                </span>

                                <span>
                                  Created: {formatDate(finding.created_at)}
                                </span>

                                <span>
                                  Confidence: {formatConfidence(finding.confidence)}
                                </span>

                                <span>
                                  Evidence records: {getEvidence(finding).length}
                                </span>
                              </div>
                            </div>

                            <button
                              type="button"
                              onClick={() => openFinding(finding)}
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
                      total={totalFindings}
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
            {/* Finding details */}
            {/* ========================================================== */}

            {activeTab === 'details' && (
              <div className="space-y-5 p-4 sm:p-5">
                {!selectedFindingId ? (
                  <EmptyState
                    title="No finding selected"
                    description="Select Inspect on a finding to view its complete details and evidence."
                  />
                ) : detailQuery.isLoading ? (
                  <Loading label="Loading finding details..." />
                ) : detailQuery.isError ? (
                  <ErrorNotice
                    error={detailQuery.error}
                    retry={() => void detailQuery.refetch()}
                  />
                ) : selectedFinding ? (
                  <>
                    {/* Finding heading */}

                    <div className="flex flex-wrap items-start justify-between gap-3">
                      <div className="min-w-0">
                        <div className="flex flex-wrap items-center gap-2">
                          <ClassificationBadge
                            type={getFindingType(selectedFinding)}
                          />

                          <SeverityBadge
                            severity={getSeverity(selectedFinding)}
                          />

                          <StatusBadge
                            status={getStatus(selectedFinding)}
                          />
                        </div>

                        <h3 className="mt-3 text-base font-semibold text-slate-900">
                          {getFindingTitle(selectedFinding)}
                        </h3>

                        <p className="mt-1 break-all text-[10px] text-slate-400">
                          {selectedFinding.finding_id}
                        </p>
                      </div>

                      <button
                        type="button"
                        onClick={() => {
                          setSelectedFindingId('');
                          setActiveTab('all');
                        }}
                        className="inline-flex h-8 items-center gap-1 rounded-lg border border-slate-200 px-3 text-[10px] font-semibold text-slate-600"
                      >
                        <X size={13} />
                        Close
                      </button>
                    </div>

                    {/* Finding summary */}

                    <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 xl:grid-cols-4">
                      <Metric
                        label="Severity"
                        value={formatLabel(getSeverity(selectedFinding))}
                        description="Stored finding severity."
                        icon={<AlertTriangle size={17} />}
                      />

                      <Metric
                        label="Priority"
                        value={formatLabel(getPriority(selectedFinding))}
                        description="Stored finding priority."
                        icon={<Target size={17} />}
                      />

                      <Metric
                        label="Confidence"
                        value={formatConfidence(selectedFinding.confidence)}
                        description="Recorded finding confidence."
                        icon={<ShieldCheck size={17} />}
                      />

                      <Metric
                        label="Evidence records"
                        value={formatNumber(getEvidence(selectedFinding).length)}
                        description="Supporting evidence objects returned by the API."
                        icon={<FileSearch size={17} />}
                      />
                    </div>

                    {/* Description */}

                    <section className="rounded-lg border border-slate-200 p-4">
                      <h4 className="text-xs font-semibold text-slate-800">
                        Finding description
                      </h4>

                      <p className="mt-2 whitespace-pre-wrap text-xs leading-6 text-slate-600">
                        {getFindingDescription(selectedFinding)}
                      </p>
                    </section>

                    {/* Affected entity */}

                    <section>
                      <h4 className="mb-3 text-xs font-semibold text-slate-800">
                        Affected entity
                      </h4>

                      <div className="grid grid-cols-1 gap-2 sm:grid-cols-2 xl:grid-cols-3">
                        {[
                          [
                            'Affected URL',
                            getFindingUrl(selectedFinding),
                          ],
                          [
                            'Page ID',
                            selectedFinding.page_id,
                          ],
                          [
                            'Entity type',
                            selectedFinding.entity_type ??
                              selectedFinding.affected_entity_type,
                          ],
                          [
                            'Entity ID',
                            selectedFinding.entity_id ??
                              selectedFinding.affected_entity_id,
                          ],
                          [
                            'Resource ID',
                            selectedFinding.resource_id,
                          ],
                          [
                            'Category',
                            getFindingCategory(selectedFinding),
                          ],
                          [
                            'Rule ID',
                            selectedFinding.rule_id,
                          ],
                          [
                            'Source module',
                            selectedFinding.source_module ??
                              selectedFinding.source ??
                              selectedFinding.analysis_module,
                          ],
                          [
                            'Fingerprint',
                            selectedFinding.fingerprint,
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

                    {/* Observed and expected values */}

                    <section>
                      <h4 className="mb-3 text-xs font-semibold text-slate-800">
                        Observed and expected values
                      </h4>

                      <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
                        <div className="min-w-0 rounded-lg border border-slate-200 p-3">
                          <p className="text-[10px] font-semibold text-slate-500">
                            Observed value
                          </p>

                          <pre className="mt-2 max-h-64 overflow-auto whitespace-pre-wrap break-all text-[10px] leading-5 text-slate-700">
                            {safeJson(getObservedValue(selectedFinding)) ??
                              'Not recorded'}
                          </pre>
                        </div>

                        <div className="min-w-0 rounded-lg border border-slate-200 p-3">
                          <p className="text-[10px] font-semibold text-slate-500">
                            Expected value
                          </p>

                          <pre className="mt-2 max-h-64 overflow-auto whitespace-pre-wrap break-all text-[10px] leading-5 text-slate-700">
                            {safeJson(getExpectedValue(selectedFinding)) ??
                              'Not recorded'}
                          </pre>
                        </div>
                      </div>
                    </section>

                    {/* Why it matters */}

                    <section className="rounded-lg border border-blue-200 bg-blue-50/40 p-4">
                      <h4 className="text-xs font-semibold text-blue-900">
                        Why this finding matters
                      </h4>

                      <p className="mt-2 whitespace-pre-wrap text-xs leading-6 text-blue-900/80">
                        {getRationale(selectedFinding)}
                      </p>
                    </section>

                    {/* Recommendation */}

                    <section className="rounded-lg border border-emerald-200 bg-emerald-50/40 p-4">
                      <h4 className="text-xs font-semibold text-emerald-900">
                        Recommended action
                      </h4>

                      <p className="mt-2 whitespace-pre-wrap text-xs leading-6 text-emerald-900/80">
                        {getRecommendation(selectedFinding)}
                      </p>
                    </section>

                    {/* Evidence */}

                    <section>
                      <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
                        <h4 className="text-xs font-semibold text-slate-800">
                          Supporting evidence
                        </h4>

                        <span className="rounded-full bg-blue-50 px-2.5 py-1 text-[10px] font-semibold text-blue-700">
                          {getEvidence(selectedFinding).length} records
                        </span>
                      </div>

                      {getEvidence(selectedFinding).length === 0 ? (
                        <div className="rounded-lg border border-amber-200 bg-amber-50 p-4">
                          <div className="flex items-start gap-2">
                            <AlertTriangle
                              size={15}
                              className="mt-0.5 text-amber-700"
                            />

                            <div>
                              <p className="text-xs font-semibold text-amber-900">
                                No structured evidence returned
                              </p>

                              <p className="mt-1 text-[11px] leading-5 text-amber-800">
                                The stored finding does not contain a
                                structured evidence record in the response.
                                Its classification is displayed unchanged;
                                the dashboard does not manufacture evidence.
                              </p>
                            </div>
                          </div>
                        </div>
                      ) : (
                        <div className="space-y-3">
                          {getEvidence(selectedFinding).map(
                            (evidence, index) => (
                              <article
                                key={
                                  evidence.evidence_id ??
                                  `evidence-${index}`
                                }
                                className="rounded-lg border border-slate-200 p-4"
                              >
                                <div className="flex flex-wrap items-center gap-2">
                                  <span className="rounded-full bg-slate-100 px-2 py-1 text-[10px] font-semibold text-slate-700">
                                    Evidence {index + 1}
                                  </span>

                                  <span className="rounded-full bg-blue-50 px-2 py-1 text-[10px] font-semibold text-blue-700">
                                    {formatLabel(evidence.source_type)}
                                  </span>
                                </div>

                                <div className="mt-3 grid grid-cols-1 gap-3 sm:grid-cols-2">
                                  <div>
                                    <p className="text-[10px] font-semibold text-slate-500">
                                      Source URL
                                    </p>

                                    <p className="mt-1 break-all text-[11px] text-slate-700">
                                      {asText(evidence.source_url) ??
                                        'Not recorded'}
                                    </p>
                                  </div>

                                  <div>
                                    <p className="text-[10px] font-semibold text-slate-500">
                                      Field path
                                    </p>

                                    <p className="mt-1 break-all text-[11px] text-slate-700">
                                      {asText(evidence.field_path) ??
                                        'Not recorded'}
                                    </p>
                                  </div>

                                  <div>
                                    <p className="text-[10px] font-semibold text-slate-500">
                                      Selector
                                    </p>

                                    <p className="mt-1 break-all text-[11px] text-slate-700">
                                      {asText(evidence.selector) ??
                                        'Not recorded'}
                                    </p>
                                  </div>

                                  <div>
                                    <p className="text-[10px] font-semibold text-slate-500">
                                      Captured at
                                    </p>

                                    <p className="mt-1 text-[11px] text-slate-700">
                                      {formatDate(evidence.captured_at)}
                                    </p>
                                  </div>
                                </div>

                                {evidence.excerpt && (
                                  <div className="mt-3 rounded-lg bg-slate-50 p-3">
                                    <p className="text-[10px] font-semibold text-slate-500">
                                      Evidence excerpt
                                    </p>

                                    <pre className="mt-2 whitespace-pre-wrap break-all text-[10px] leading-5 text-slate-700">
                                      {evidence.excerpt}
                                    </pre>
                                  </div>
                                )}

                                {(evidence.observed_value !== undefined ||
                                  evidence.expected_value !== undefined) && (
                                  <div className="mt-3 grid grid-cols-1 gap-2 sm:grid-cols-2">
                                    <div>
                                      <p className="text-[10px] font-semibold text-slate-500">
                                        Evidence observed value
                                      </p>

                                      <pre className="mt-1 whitespace-pre-wrap break-all text-[10px] text-slate-700">
                                        {safeJson(evidence.observed_value)}
                                      </pre>
                                    </div>

                                    <div>
                                      <p className="text-[10px] font-semibold text-slate-500">
                                        Evidence expected value
                                      </p>

                                      <pre className="mt-1 whitespace-pre-wrap break-all text-[10px] text-slate-700">
                                        {safeJson(evidence.expected_value)}
                                      </pre>
                                    </div>
                                  </div>
                                )}

                                {evidence.evidence_ref && (
                                  <p className="mt-3 break-all text-[10px] text-slate-500">
                                    Evidence reference: {evidence.evidence_ref}
                                  </p>
                                )}

                                {evidence.details &&
                                  Object.keys(evidence.details).length > 0 && (
                                    <details className="mt-3">
                                      <summary className="cursor-pointer text-[10px] font-semibold text-blue-700">
                                        Additional evidence details
                                      </summary>

                                      <pre className="mt-2 max-h-64 overflow-auto whitespace-pre-wrap break-all rounded-lg bg-slate-950 p-3 text-[10px] leading-5 text-slate-100">
                                        {safeJson(evidence.details)}
                                      </pre>
                                    </details>
                                  )}
                              </article>
                            ),
                          )}
                        </div>
                      )}
                    </section>

                    {/* Lifecycle management */}

                    <section className="rounded-xl border border-slate-200 p-4">
                      <div className="flex items-center gap-2">
                        <ShieldCheck
                          size={16}
                          className="text-slate-600"
                        />

                        <h4 className="text-xs font-semibold text-slate-800">
                          Finding tracking
                        </h4>
                      </div>

                      <p className="mt-1 text-[11px] leading-5 text-slate-500">
                        Update the tracking status without changing the
                        finding classification, severity, priority or evidence.
                      </p>

                      {activeAudit?.is_archived && (
                        <div className="mt-3 rounded-lg border border-amber-200 bg-amber-50 p-3 text-[11px] text-amber-800">
                          This audit is archived. Its finding status cannot be modified.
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
                              getStatus(selectedFinding)
                            }
                            onChange={(event) =>
                              setSelectedStatus(event.target.value)
                            }
                            disabled={
                              Boolean(activeAudit?.is_archived) ||
                              statusMutation.isPending
                            }
                            className="h-10 w-full rounded-lg border border-slate-200 bg-white px-3 text-xs"
                          >
                            {LIFECYCLE_STATUSES.map((item) => (
                              <option key={item} value={item}>
                                {formatLabel(item)}
                              </option>
                            ))}
                          </select>
                        </label>

                        <label>
                          <span className="mb-1.5 block text-[10px] font-semibold text-slate-500">
                            Status note (optional)
                          </span>

                          <input
                            value={statusNote}
                            maxLength={2000}
                            onChange={(event) =>
                              setStatusNote(event.target.value)
                            }
                            disabled={
                              Boolean(activeAudit?.is_archived) ||
                              statusMutation.isPending
                            }
                            placeholder="Add a tracking note..."
                            className="h-10 w-full rounded-lg border border-slate-200 px-3 text-xs"
                          />
                        </label>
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
                          Finding tracking status updated successfully.
                        </div>
                      )}

                      <div className="mt-4 flex justify-end">
                        <button
                          type="button"
                          disabled={
                            Boolean(activeAudit?.is_archived) ||
                            statusMutation.isPending ||
                            !selectedStatus ||
                            selectedStatus === getStatus(selectedFinding)
                          }
                          onClick={() =>
                            statusMutation.mutate({
                              findingId: selectedFinding.finding_id,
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

                          Save tracking status
                        </button>
                      </div>
                    </section>

                    {/* Timestamps */}

                    <section>
                      <h4 className="mb-3 text-xs font-semibold text-slate-800">
                        Finding history
                      </h4>

                      <div className="grid grid-cols-1 gap-2 sm:grid-cols-2 xl:grid-cols-3">
                        {[
                          [
                            'First seen',
                            selectedFinding.first_seen_at,
                          ],
                          [
                            'Last seen',
                            selectedFinding.last_seen_at,
                          ],
                          [
                            'Created',
                            selectedFinding.created_at,
                          ],
                          [
                            'Updated',
                            selectedFinding.updated_at,
                          ],
                          [
                            'Resolved',
                            selectedFinding.resolved_at,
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

                    {/* Tags and metadata */}

                    {(selectedFinding.tags ||
                      selectedFinding.metadata ||
                      selectedFinding.payload) && (
                      <section>
                        <h4 className="mb-3 text-xs font-semibold text-slate-800">
                          Additional finding metadata
                        </h4>

                        <pre className="max-h-96 overflow-auto whitespace-pre-wrap break-all rounded-lg bg-slate-950 p-4 text-[10px] leading-5 text-slate-100">
                          {safeJson({
                            tags: selectedFinding.tags,
                            metadata: selectedFinding.metadata,
                            payload: selectedFinding.payload,
                          })}
                        </pre>
                      </section>
                    )}
                  </>
                ) : (
                  <EmptyState
                    title="Finding record unavailable"
                    description="The selected finding was not returned by the detail endpoint."
                  />
                )}
              </div>
            )}

            {/* ========================================================== */}
            {/* Findings by page */}
            {/* ========================================================== */}

            {activeTab === 'page' && (
              <div className="p-4 sm:p-5">
                <div className="mb-4">
                  <h3 className="text-xs font-semibold text-slate-800">
                    Findings associated with a page
                  </h3>

                  <p className="mt-1 text-[11px] text-slate-500">
                    Retrieve findings linked to an individual crawled page.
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
                      htmlFor="issues-page-select"
                      className="mb-2 block text-[10px] font-semibold text-slate-500"
                    >
                      Audited page
                    </label>

                    <select
                      id="issues-page-select"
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

                    {selectedPage && (
                      <p className="mt-2 break-all text-[10px] text-slate-500">
                        Page ID: {selectedPage.page_id}
                      </p>
                    )}

                    {pageId && (
                      <div className="mt-5">
                        {pageFindingsQuery.isLoading ? (
                          <Loading label="Loading findings for this page..." />
                        ) : pageFindingsQuery.isError ? (
                          <ErrorNotice
                            error={pageFindingsQuery.error}
                            retry={() =>
                              void pageFindingsQuery.refetch()
                            }
                          />
                        ) : !pageFindingsQuery.data?.items.length ? (
                          <EmptyState
                            title="No findings associated with this page"
                            description="The page findings endpoint returned no associated records."
                          />
                        ) : (
                          <>
                            <div className="mb-3 text-[11px] text-slate-500">
                              {formatNumber(pageFindingsQuery.data.total)} associated findings
                            </div>

                            <div className="space-y-3">
                              {pageFindingsQuery.data.items.map(
                                (finding) => (
                                  <article
                                    key={finding.finding_id}
                                    className="rounded-lg border border-slate-200 p-4"
                                  >
                                    <div className="flex flex-wrap items-center gap-2">
                                      <ClassificationBadge
                                        type={getFindingType(finding)}
                                      />

                                      <SeverityBadge
                                        severity={getSeverity(finding)}
                                      />

                                      <StatusBadge
                                        status={getStatus(finding)}
                                      />
                                    </div>

                                    <h4 className="mt-2 text-xs font-semibold text-slate-800">
                                      {getFindingTitle(finding)}
                                    </h4>

                                    <p className="mt-1 text-[11px] leading-5 text-slate-500">
                                      {getFindingDescription(finding)}
                                    </p>

                                    <button
                                      type="button"
                                      onClick={() =>
                                        openFinding(finding)
                                      }
                                      className="mt-3 text-[10px] font-semibold text-blue-700 hover:underline"
                                    >
                                      Inspect finding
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
          </Panel>

          {/* -------------------------------------------------------------- */}
          {/* Severity explanation */}
          {/* -------------------------------------------------------------- */}

          <Panel className="p-4">
            <div className="flex items-start gap-3">
              <CircleHelp
                size={16}
                className="mt-0.5 shrink-0 text-slate-500"
              />

              <div>
                <h3 className="text-xs font-semibold text-slate-800">
                  Understanding finding severity and classification
                </h3>

                <p className="mt-1 text-[11px] leading-5 text-slate-500">
                  Classification describes what a record represents.
                  Severity describes its importance. Tracking status
                  describes what has happened to it operationally.
                  These are independent properties. An observation
                  does not become a confirmed issue because it has
                  high severity, and changing a status does not
                  change the original classification.
                </p>
              </div>
            </div>
          </Panel>
        </>
      )}

      {/* ------------------------------------------------------------------ */}
      {/* Footer */}
      {/* ------------------------------------------------------------------ */}

      <footer className="flex flex-wrap items-center justify-between gap-2 border-t border-slate-200 pt-4 text-[10px] text-slate-400">
        <span className="inline-flex items-center gap-2">
          <ShieldCheck size={12} />
          Issues · Evidence · Classification · Tracking
        </span>

        <span>SEO Auditor</span>
      </footer>
    </main>
  );
}

export default IssuesPage;
