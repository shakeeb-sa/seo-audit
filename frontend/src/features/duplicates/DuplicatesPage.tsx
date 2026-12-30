
/**
 * SEO Auditor — Duplicate Analysis Dashboard
 *
 * File:
 * frontend/src/features/duplicates/DuplicatesPage.tsx
 *
 * Backend integration:
 * - analysis/duplicates.py
 * - analysis/content_similarity.py
 * - analysis/issue_engine.py
 * - analysis/finding_normalizer.py
 * - api/routes/findings.py
 * - storage/repositories/findings.py
 *
 * Existing API:
 * GET /api/audits
 * GET /api/audits/{audit_id}/findings
 * GET /api/audits/{audit_id}/findings/summary
 *
 * Supported persisted duplicate rules:
 * CHK-032: Duplicate page titles
 * CHK-040: Duplicate meta descriptions
 * CHK-123: Exact duplicate main content
 * CHK-124: Near-duplicate main content
 *
 * No invented endpoints or similarity measurements.
 */

import {
  useCallback,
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
  ClipboardList,
  Copy,
  FileText,
  Fingerprint,
  Globe,
  Info,
  Layers,
  Loader2,
  RefreshCw,
  Search,
  ShieldCheck,
  Tag,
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

const QUERY_KEY = ['duplicates-dashboard'] as const;

const DEFAULT_PAGE_SIZE = 50;

const MAX_PAGE_SIZE = 1000;

const PAGE_SIZE_OPTIONS = [
  25,
  50,
  100,
  250,
  500,
  1000,
] as const;

const DUPLICATE_RULES = {
  duplicate_title: 'CHK-032',
  duplicate_description: 'CHK-040',
  exact_content: 'CHK-123',
  near_duplicate_content: 'CHK-124',
} as const;

type DuplicateCategory =
  | 'all'
  | keyof typeof DUPLICATE_RULES;

type DuplicateRuleId =
  (typeof DUPLICATE_RULES)[keyof typeof DUPLICATE_RULES];

type SortOrder = 'asc' | 'desc';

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

interface FindingMember {
  page_id?: string | null;
  url?: string | null;
  page_url?: string | null;

  original_value?: string | null;
  normalized_value?: string | null;
  value?: string | null;

  content_hash?: string | null;
  word_count?: number | null;

  [key: string]: unknown;
}

interface FindingRecord {
  finding_id: string;

  audit_id?: string;

  rule_id?: string | null;
  check_id?: string | null;

  category_id?: string | null;
  category_name?: string | null;

  name?: string | null;
  message?: string | null;
  description?: string | null;

  finding_type?: string | null;

  severity?: string | null;
  priority?: string | number | null;

  status?: string | null;

  entity_type?: string | null;
  entity_id?: string | null;

  url?: string | null;
  affected_urls?: string[] | null;
  affected_page_count?: number | null;

  observed_value?: unknown;
  evidence?: unknown;

  confidence?: number | null;

  recommended_action?: string | null;
  why_it_matters?: string | null;

  source?: string | null;
  analysis_module?: string | null;

  created_at?: string | null;
  updated_at?: string | null;

  [key: string]: unknown;
}

interface FindingListResponse {
  audit_id: string;
  items: FindingRecord[];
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

interface FindingSummaryResponse {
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

interface DuplicateCounts {
  duplicate_title: number;
  duplicate_description: number;
  exact_content: number;
  near_duplicate_content: number;
  total: number;
}

interface DuplicateFilters {
  search: string;
  severity: string;
  findingType: string;
}

interface DuplicateMemberView {
  pageId: string;
  url: string;
  originalValue: string | null;
  normalizedValue: string | null;
  contentHash: string | null;
  wordCount: number | null;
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

function asRecord(
  value: unknown,
): UnknownRecord {
  return isRecord(value) ? value : {};
}

function getString(
  value: unknown,
): string | null {
  if (
    typeof value === 'string' &&
    value.trim()
  ) {
    return value;
  }

  return null;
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

function getAuditTarget(
  audit: AuditRecord,
): string {
  return (
    audit.target ??
    audit.normalized_site ??
    audit.audit_id
  );
}

function getErrorMessage(
  error: unknown,
): string {
  return error instanceof Error
    ? error.message
    : 'An unexpected API error occurred.';
}

function formatDate(
  value: string | null | undefined,
): string {
  if (!value) {
    return 'Not recorded';
  }

  const date = new Date(value);

  if (Number.isNaN(date.getTime())) {
    return value;
  }

  return new Intl.DateTimeFormat(
    undefined,
    {
      dateStyle: 'medium',
      timeStyle: 'short',
    },
  ).format(date);
}

function getFindingRule(
  finding: FindingRecord,
): string {
  return (
    finding.rule_id ??
    finding.check_id ??
    ''
  ).toUpperCase();
}

function getDuplicateCategory(
  finding: FindingRecord,
): Exclude<DuplicateCategory, 'all'> | null {
  const ruleId = getFindingRule(finding);

  for (const [
    category,
    expectedRule,
  ] of Object.entries(DUPLICATE_RULES)) {
    if (ruleId === expectedRule) {
      return category as Exclude<
        DuplicateCategory,
        'all'
      >;
    }
  }

  return null;
}

function getCategoryLabel(
  category: DuplicateCategory,
): string {
  switch (category) {
    case 'duplicate_title':
      return 'Duplicate titles';

    case 'duplicate_description':
      return 'Duplicate descriptions';

    case 'exact_content':
      return 'Exact content';

    case 'near_duplicate_content':
      return 'Near-duplicate content';

    default:
      return 'All duplicates';
  }
}

function getFindingCategoryLabel(
  finding: FindingRecord,
): string {
  const category = getDuplicateCategory(finding);

  if (category) {
    return getCategoryLabel(category);
  }

  return finding.name ?? 'Duplicate finding';
}

function getSeverityClasses(
  severity: string | null | undefined,
): string {
  switch (severity?.toLowerCase()) {
    case 'critical':
      return 'bg-red-100 text-red-800 ring-red-200';

    case 'high':
      return 'bg-orange-50 text-orange-700 ring-orange-200';

    case 'medium':
      return 'bg-amber-50 text-amber-700 ring-amber-200';

    case 'low':
      return 'bg-blue-50 text-blue-700 ring-blue-200';

    case 'info':
    case 'informational':
      return 'bg-slate-100 text-slate-600 ring-slate-200';

    default:
      return 'bg-slate-100 text-slate-600 ring-slate-200';
  }
}

function getFindingTypeClasses(
  type: string | null | undefined,
): string {
  switch (type?.toLowerCase()) {
    case 'confirmed_issue':
      return 'bg-red-50 text-red-700';

    case 'opportunity':
      return 'bg-amber-50 text-amber-700';

    case 'observation':
      return 'bg-blue-50 text-blue-700';

    case 'informational':
      return 'bg-slate-100 text-slate-600';

    default:
      return 'bg-slate-100 text-slate-600';
  }
}

function getPriorityLabel(
  priority: string | number | null | undefined,
): string {
  if (priority === null || priority === undefined) {
    return 'Not assigned';
  }

  if (typeof priority === 'number') {
    const labels: Record<number, string> = {
      1: 'Priority 1',
      2: 'Priority 2',
      3: 'Priority 3',
      4: 'Priority 4',
    };

    return labels[priority] ?? `Priority ${priority}`;
  }

  return formatLabel(priority);
}

function formatSimilarity(
  value: unknown,
): string {
  const number = getNumber(value);

  if (number === null) {
    return 'Not supplied';
  }

  const percentage =
    number >= 0 && number <= 1
      ? number * 100
      : number;

  return `${percentage.toFixed(2)}%`;
}

function getObservedValue(
  finding: FindingRecord,
): UnknownRecord {
  return asRecord(
    finding.observed_value,
  );
}

function getEvidence(
  finding: FindingRecord,
): UnknownRecord {
  return asRecord(
    finding.evidence,
  );
}

function getFindingSimilarity(
  finding: FindingRecord,
): number | null {
  const observed = getObservedValue(finding);
  const evidence = getEvidence(finding);

  const group = asRecord(
    evidence.group,
  );

  return (
    getNumber(observed.similarity_score) ??
    getNumber(observed.score) ??
    getNumber(group.similarity_score) ??
    getNumber(group.score) ??
    getNumber(finding.similarity_score)
  );
}

// ============================================================
// DUPLICATE MEMBERS
// ============================================================

function normalizeMembers(
  finding: FindingRecord,
): DuplicateMemberView[] {
  const evidence = getEvidence(finding);

  const observed = getObservedValue(finding);

  const group = asRecord(
    evidence.group,
  );

  const possibleMembers =
    evidence.members ??
    group.members ??
    group.pages ??
    evidence.pages ??
    [];

  const members: DuplicateMemberView[] = [];

  if (Array.isArray(possibleMembers)) {
    for (const item of possibleMembers) {
      const member = asRecord(item);

      const url =
        getString(member.url) ??
        getString(member.page_url);

      if (!url) {
        continue;
      }

      members.push({
        pageId:
          getString(member.page_id) ?? 'Unknown',

        url,

        originalValue:
          getString(member.original_value) ??
          getString(member.value),

        normalizedValue:
          getString(member.normalized_value),

        contentHash:
          getString(member.content_hash),

        wordCount:
          getNumber(member.word_count),
      });
    }
  }

  // The issue engine also stores affected URLs at
  // the finding level. Use them when detailed members
  // are not included in the evidence object.

  if (members.length === 0) {
    const urls = [
      ...(finding.affected_urls ?? []),
    ];

    if (
      finding.url &&
      !urls.includes(finding.url)
    ) {
      urls.unshift(finding.url);
    }

    for (const url of urls) {
      members.push({
        pageId: 'Not supplied',
        url,
        originalValue: null,
        normalizedValue: null,
        contentHash:
          getString(observed.fingerprint) ??
          getString(observed.content_hash),
        wordCount: null,
      });
    }
  }

  const seen = new Set<string>();

  return members.filter((member) => {
    if (seen.has(member.url)) {
      return false;
    }

    seen.add(member.url);
    return true;
  });
}

// ============================================================
// DUPLICATE VALUE
// ============================================================

function getDuplicateValue(
  finding: FindingRecord,
): string | null {
  const observed = getObservedValue(finding);
  const evidence = getEvidence(finding);

  const members = normalizeMembers(finding);

  return (
    getString(observed.value) ??
    getString(observed.normalized_value) ??
    getString(evidence.normalized_value) ??
    members.find(
      (member) => member.originalValue,
    )?.originalValue ??
    null
  );
}

function getFingerprint(
  finding: FindingRecord,
): string | null {
  const observed = getObservedValue(finding);
  const evidence = getEvidence(finding);

  const members = normalizeMembers(finding);

  return (
    getString(observed.fingerprint) ??
    getString(observed.content_hash) ??
    getString(evidence.content_hash) ??
    members.find(
      (member) => member.contentHash,
    )?.contentHash ??
    null
  );
}

function getAffectedPageCount(
  finding: FindingRecord,
): number {
  return (
    getNumber(finding.affected_page_count) ??
    normalizeMembers(finding).length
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
  variant?: 'blue' | 'green' | 'amber' | 'purple';
}) {
  const variants = {
    blue: 'bg-blue-50 text-blue-600',
    green: 'bg-green-50 text-green-600',
    amber: 'bg-amber-50 text-amber-600',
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
            variants[variant],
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
// BADGES
// ============================================================

function SeverityBadge({
  severity,
}: {
  severity?: string | null;
}) {
  return (
    <span
      className={[
        'inline-flex items-center rounded-full px-2.5 py-1',
        'text-[10px] font-semibold ring-1 ring-inset',
        getSeverityClasses(severity),
      ].join(' ')}
    >
      {severity
        ? formatLabel(severity)
        : 'Unknown'}
    </span>
  );
}

function FindingTypeBadge({
  findingType,
}: {
  findingType?: string | null;
}) {
  return (
    <span
      className={[
        'inline-flex items-center rounded-full px-2.5 py-1',
        'text-[10px] font-semibold',
        getFindingTypeClasses(findingType),
      ].join(' ')}
    >
      {findingType
        ? formatLabel(findingType)
        : 'Unclassified'}
    </span>
  );
}

// ============================================================
// ERROR STATE
// ============================================================

function InlineError({
  title,
  message,
  onRetry,
}: {
  title: string;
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
        {icon ?? <Copy size={22} />}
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
// CATEGORY TABS
// ============================================================

function CategoryTabs({
  value,
  onChange,
  counts,
}: {
  value: DuplicateCategory;
  onChange: (value: DuplicateCategory) => void;
  counts: DuplicateCounts;
}) {
  const tabs: {
    id: DuplicateCategory;
    label: string;
    count: number;
  }[] = [
    {
      id: 'all',
      label: 'All duplicates',
      count: counts.total,
    },
    {
      id: 'duplicate_title',
      label: 'Titles',
      count: counts.duplicate_title,
    },
    {
      id: 'duplicate_description',
      label: 'Descriptions',
      count: counts.duplicate_description,
    },
    {
      id: 'exact_content',
      label: 'Exact content',
      count: counts.exact_content,
    },
    {
      id: 'near_duplicate_content',
      label: 'Near duplicates',
      count: counts.near_duplicate_content,
    },
  ];

  return (
    <div className="flex flex-wrap gap-2">
      {tabs.map((tab) => {
        const active = value === tab.id;

        return (
          <button
            key={tab.id}
            type="button"
            onClick={() => onChange(tab.id)}
            aria-pressed={active}
            className={[
              'inline-flex min-h-9 items-center gap-2 rounded-lg px-3',
              'text-[11px] font-semibold transition-colors',
              active
                ? 'bg-slate-900 text-white'
                : 'border border-slate-200 bg-white text-slate-600 hover:bg-slate-50',
            ].join(' ')}
          >
            {tab.label}

            <span
              className={[
                'rounded-md px-1.5 py-0.5 text-[10px]',
                active
                  ? 'bg-white/15 text-white'
                  : 'bg-slate-100 text-slate-500',
              ].join(' ')}
            >
              {formatNumber(tab.count)}
            </span>
          </button>
        );
      })}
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
  filters: DuplicateFilters;
  onChange: (filters: DuplicateFilters) => void;
  onClear: () => void;
}) {
  const activeFilters =
    Number(Boolean(filters.search.trim())) +
    Number(Boolean(filters.severity)) +
    Number(Boolean(filters.findingType));

  return (
    <section className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
      <div className="mb-4 flex items-center justify-between gap-3">
        <div className="flex items-center gap-2">
          <Search
            size={15}
            className="text-slate-500"
          />

          <h3 className="text-xs font-semibold text-slate-800">
            Search and filters
          </h3>
        </div>

        {activeFilters > 0 && (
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
        <div>
          <label
            htmlFor="duplicates-search"
            className="mb-1.5 block text-[10px] font-semibold text-slate-500"
          >
            Search loaded results
          </label>

          <div className="relative">
            <Search
              size={14}
              className="absolute left-3 top-1/2 -translate-y-1/2 text-slate-400"
            />

            <input
              id="duplicates-search"
              type="search"
              maxLength={500}
              value={filters.search}
              onChange={(event) =>
                onChange({
                  ...filters,
                  search: event.target.value,
                })
              }
              placeholder="Search URLs, titles, descriptions..."
              className="h-10 w-full rounded-lg border border-slate-200 bg-white pl-9 pr-3 text-xs text-slate-700 outline-none focus:border-blue-400 focus:ring-2 focus:ring-blue-100"
            />
          </div>
        </div>

        <div>
          <label
            htmlFor="duplicates-severity"
            className="mb-1.5 block text-[10px] font-semibold text-slate-500"
          >
            Severity
          </label>

          <select
            id="duplicates-severity"
            value={filters.severity}
            onChange={(event) =>
              onChange({
                ...filters,
                severity: event.target.value,
              })
            }
            className="h-10 w-full rounded-lg border border-slate-200 bg-white px-3 text-xs text-slate-700 outline-none focus:border-blue-400"
          >
            <option value="">All severities</option>
            <option value="critical">Critical</option>
            <option value="high">High</option>
            <option value="medium">Medium</option>
            <option value="low">Low</option>
            <option value="info">Informational</option>
          </select>
        </div>

        <div>
          <label
            htmlFor="duplicates-finding-type"
            className="mb-1.5 block text-[10px] font-semibold text-slate-500"
          >
            Classification
          </label>

          <select
            id="duplicates-finding-type"
            value={filters.findingType}
            onChange={(event) =>
              onChange({
                ...filters,
                findingType: event.target.value,
              })
            }
            className="h-10 w-full rounded-lg border border-slate-200 bg-white px-3 text-xs text-slate-700 outline-none focus:border-blue-400"
          >
            <option value="">All classifications</option>
            <option value="confirmed_issue">
              Confirmed issue
            </option>
            <option value="opportunity">
              Opportunity
            </option>
            <option value="observation">
              Observation
            </option>
            <option value="informational">
              Informational
            </option>
            <option value="unverified">
              Unverified
            </option>
          </select>
        </div>
      </div>

      <p className="mt-3 text-[10px] leading-5 text-slate-400">
        The search field filters the currently loaded server page.
        Category, severity and classification filters use the backend API.
      </p>
    </section>
  );
}

// ============================================================
// SORT HEADER
// ============================================================

function SortHeader({
  label,
  active,
  order,
  onClick,
}: {
  label: string;
  active: boolean;
  order: SortOrder;
  onClick: () => void;
}) {
  return (
    <button
      type="button"
      onClick={onClick}
      className="inline-flex items-center gap-1.5 text-[10px] font-semibold uppercase tracking-wide text-slate-500 hover:text-slate-900"
    >
      {label}

      {active ? (
        order === 'asc'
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
// DUPLICATE TABLE
// ============================================================

function DuplicateTable({
  findings,
  loading,
  onSelect,
}: {
  findings: FindingRecord[];
  loading: boolean;
  onSelect: (finding: FindingRecord) => void;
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

  if (findings.length === 0) {
    return (
      <EmptyState
        title="No duplicate groups found"
        description="No persisted duplicate findings match the selected category and filters. This does not establish that all duplicate analysis completed successfully."
      />
    );
  }

  return (
    <div className="overflow-x-auto">
      <table className="w-full min-w-[1050px] border-collapse text-left">
        <thead>
          <tr className="border-b border-slate-200 bg-slate-50/80">
            <th className="px-4 py-3">
              <span className="text-[10px] font-semibold uppercase tracking-wide text-slate-500">
                Duplicate group
              </span>
            </th>

            <th className="px-4 py-3">
              <span className="text-[10px] font-semibold uppercase tracking-wide text-slate-500">
                Rule
              </span>
            </th>

            <th className="px-4 py-3">
              <span className="text-[10px] font-semibold uppercase tracking-wide text-slate-500">
                Affected pages
              </span>
            </th>

            <th className="px-4 py-3">
              <span className="text-[10px] font-semibold uppercase tracking-wide text-slate-500">
                Similarity
              </span>
            </th>

            <th className="px-4 py-3">
              <span className="text-[10px] font-semibold uppercase tracking-wide text-slate-500">
                Classification
              </span>
            </th>

            <th className="px-4 py-3">
              <span className="text-[10px] font-semibold uppercase tracking-wide text-slate-500">
                Severity
              </span>
            </th>

            <th className="px-4 py-3">
              <span className="text-[10px] font-semibold uppercase tracking-wide text-slate-500">
                Inspection
              </span>
            </th>
          </tr>
        </thead>

        <tbody className="divide-y divide-slate-100">
          {findings.map((finding) => {
            const category = getDuplicateCategory(finding);

            const pageCount =
              getAffectedPageCount(finding);

            const similarity =
              getFindingSimilarity(finding);

            return (
              <tr
                key={finding.finding_id}
                className="transition-colors hover:bg-slate-50"
              >
                <td className="max-w-[330px] px-4 py-3">
                  <p
                    className="truncate text-xs font-semibold text-slate-800"
                    title={finding.name ?? ''}
                  >
                    {finding.name ?? 'Duplicate finding'}
                  </p>

                  <p className="mt-1 truncate text-[10px] text-slate-400">
                    {finding.url ?? 'Group URL not recorded'}
                  </p>

                  <p className="mt-1 text-[10px] text-slate-400">
                    ID: {finding.finding_id}
                  </p>
                </td>

                <td className="px-4 py-3">
                  <span className="rounded-md bg-slate-100 px-2 py-1 text-[10px] font-semibold text-slate-600">
                    {getFindingRule(finding) || 'Unknown'}
                  </span>

                  <p className="mt-1 text-[10px] text-slate-400">
                    {category
                      ? getCategoryLabel(category)
                      : 'Other'}
                  </p>
                </td>

                <td className="px-4 py-3">
                  <span className="text-sm font-semibold tabular-nums text-slate-800">
                    {formatNumber(pageCount)}
                  </span>

                  <p className="text-[10px] text-slate-400">
                    affected pages
                  </p>
                </td>

                <td className="px-4 py-3">
                  <span className="text-xs font-semibold text-slate-700">
                    {formatSimilarity(similarity)}
                  </span>
                </td>

                <td className="px-4 py-3">
                  <FindingTypeBadge
                    findingType={finding.finding_type}
                  />
                </td>

                <td className="px-4 py-3">
                  <SeverityBadge
                    severity={finding.severity}
                  />
                </td>

                <td className="px-4 py-3">
                  <button
                    type="button"
                    onClick={() => onSelect(finding)}
                    className="inline-flex h-8 items-center gap-1.5 rounded-lg border border-slate-200 px-2.5 text-[10px] font-semibold text-slate-600 hover:border-blue-200 hover:bg-blue-50 hover:text-blue-700"
                  >
                    <FileText size={13} />
                    Inspect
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
  disabled,
}: {
  total: number;
  limit: number;
  offset: number;
  onPageChange: (offset: number) => void;
  onPageSizeChange: (limit: number) => void;
  disabled: boolean;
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
          findings
        </p>

        <div className="flex items-center gap-2">
          <label
            htmlFor="duplicates-page-size"
            className="text-[10px] text-slate-500"
          >
            Per page
          </label>

          <select
            id="duplicates-page-size"
            value={limit}
            disabled={disabled}
            onChange={(event) =>
              onPageSizeChange(
                Number(event.target.value),
              )
            }
            className="h-8 rounded-md border border-slate-200 bg-white px-2 text-[11px] text-slate-700 outline-none disabled:opacity-50"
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
    <div className="grid grid-cols-1 gap-1 border-b border-slate-100 py-3 sm:grid-cols-[180px_1fr] sm:gap-3">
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
// DETAIL SECTION
// ============================================================

function DetailSection({
  title,
  children,
}: {
  title: string;
  children: ReactNode;
}) {
  return (
    <section className="mt-6">
      <h3 className="mb-3 text-xs font-semibold text-slate-800">
        {title}
      </h3>

      <dl className="rounded-xl border border-slate-200 px-4">
        {children}
      </dl>
    </section>
  );
}

// ============================================================
// URL MEMBER TABLE
// ============================================================

function MemberTable({
  members,
}: {
  members: DuplicateMemberView[];
}) {
  if (members.length === 0) {
    return (
      <div className="rounded-xl border border-dashed border-slate-200 p-4 text-xs text-slate-400">
        No affected page URLs were included in this finding.
      </div>
    );
  }

  return (
    <div className="overflow-x-auto rounded-xl border border-slate-200">
      <table className="w-full min-w-[650px] text-left">
        <thead>
          <tr className="border-b border-slate-200 bg-slate-50">
            <th className="px-3 py-3 text-[10px] font-semibold uppercase text-slate-500">
              Affected page
            </th>

            <th className="px-3 py-3 text-[10px] font-semibold uppercase text-slate-500">
              Page ID
            </th>

            <th className="px-3 py-3 text-[10px] font-semibold uppercase text-slate-500">
              Word count
            </th>
          </tr>
        </thead>

        <tbody className="divide-y divide-slate-100">
          {members.map((member, index) => (
            <tr key={`${member.url}-${index}`}>
              <td className="max-w-[400px] px-3 py-3">
                <a
                  href={member.url}
                  target="_blank"
                  rel="noreferrer"
                  title={member.url}
                  className="block truncate text-xs font-medium text-blue-700 hover:underline"
                >
                  {member.url}
                </a>

                {member.originalValue && (
                  <p className="mt-1 line-clamp-2 text-[10px] text-slate-400">
                    {member.originalValue}
                  </p>
                )}
              </td>

              <td className="px-3 py-3 text-[10px] text-slate-500">
                {member.pageId}
              </td>

              <td className="px-3 py-3 text-xs tabular-nums text-slate-600">
                {formatNumber(member.wordCount)}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

// ============================================================
// DETAIL PANEL
// ============================================================

function DuplicateDetailPanel({
  finding,
  onClose,
}: {
  finding: FindingRecord;
  onClose: () => void;
}) {
  const category = getDuplicateCategory(finding);

  const evidence = getEvidence(finding);

  const observed = getObservedValue(finding);

  const members = normalizeMembers(finding);

  const value = getDuplicateValue(finding);

  const fingerprint = getFingerprint(finding);

  const similarity = getFindingSimilarity(finding);

  const group = asRecord(evidence.group);

  const analysisMethod =
    getString(evidence.method) ??
    getString(group.comparison_method) ??
    getString(group.method) ??
    getString(observed.method);

  const isContentCategory =
    category === 'exact_content' ||
    category === 'near_duplicate_content';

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
        aria-labelledby="duplicate-detail-title"
        className="flex h-full w-full max-w-4xl flex-col overflow-hidden bg-white shadow-2xl"
      >
        {/* HEADER */}

        <header className="flex items-start justify-between gap-3 border-b border-slate-200 p-5">
          <div className="min-w-0">
            <div className="flex items-center gap-2">
              <Copy
                size={16}
                className="text-blue-600"
              />

              <span className="text-[10px] font-semibold uppercase tracking-wide text-slate-400">
                Duplicate group inspection
              </span>
            </div>

            <h2
              id="duplicate-detail-title"
              className="mt-2 text-base font-semibold text-slate-900"
            >
              {finding.name ?? 'Duplicate finding'}
            </h2>

            <p className="mt-1 break-all text-[10px] text-slate-400">
              Finding ID: {finding.finding_id}
            </p>
          </div>

          <button
            type="button"
            onClick={onClose}
            aria-label="Close duplicate inspection"
            className="flex h-9 w-9 shrink-0 items-center justify-center rounded-lg text-slate-500 hover:bg-slate-100"
          >
            <X size={17} />
          </button>
        </header>

        {/* CONTENT */}

        <div className="min-h-0 flex-1 overflow-y-auto p-5">
          {/* SUMMARY */}

          <section>
            <SectionHeader
              title="Group overview"
              description="Information from the persisted canonical finding."
            />

            <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
              <div className="rounded-lg bg-slate-50 p-3">
                <p className="text-[10px] text-slate-500">
                  Affected pages
                </p>

                <p className="mt-2 text-xl font-semibold text-slate-800">
                  {formatNumber(
                    getAffectedPageCount(finding),
                  )}
                </p>
              </div>

              <div className="rounded-lg bg-slate-50 p-3">
                <p className="text-[10px] text-slate-500">
                  Similarity
                </p>

                <p className="mt-2 text-lg font-semibold text-slate-800">
                  {formatSimilarity(similarity)}
                </p>
              </div>

              <div className="rounded-lg bg-slate-50 p-3">
                <p className="text-[10px] text-slate-500">
                  Confidence
                </p>

                <p className="mt-2 text-lg font-semibold text-slate-800">
                  {finding.confidence == null
                    ? 'Unknown'
                    : `${(finding.confidence * 100).toFixed(1)}%`}
                </p>
              </div>

              <div className="rounded-lg bg-slate-50 p-3">
                <p className="text-[10px] text-slate-500">
                  Rule ID
                </p>

                <p className="mt-2 text-lg font-semibold text-slate-800">
                  {getFindingRule(finding) || 'Unknown'}
                </p>
              </div>
            </div>
          </section>

          {/* CLASSIFICATION */}

          <DetailSection title="Finding classification">
            <DetailRow
              label="Duplicate category"
              value={
                category
                  ? getCategoryLabel(category)
                  : 'Not identified'
              }
            />

            <DetailRow
              label="Rule ID"
              value={getFindingRule(finding) || 'Not recorded'}
            />

            <DetailRow
              label="Category ID"
              value={finding.category_id ?? 'Not recorded'}
            />

            <DetailRow
              label="Category name"
              value={finding.category_name ?? 'Not recorded'}
            />

            <DetailRow
              label="Finding type"
              value={
                <FindingTypeBadge
                  findingType={finding.finding_type}
                />
              }
            />

            <DetailRow
              label="Severity"
              value={
                <SeverityBadge
                  severity={finding.severity}
                />
              }
            />

            <DetailRow
              label="Priority"
              value={getPriorityLabel(finding.priority)}
            />

            <DetailRow
              label="Tracking status"
              value={
                finding.status
                  ? formatLabel(finding.status)
                  : 'Not recorded'
              }
            />

            <DetailRow
              label="Analysis source"
              value={
                finding.source ??
                finding.analysis_module ??
                'Not recorded'
              }
            />

            <DetailRow
              label="Created"
              value={formatDate(finding.created_at)}
            />

            <DetailRow
              label="Updated"
              value={formatDate(finding.updated_at)}
            />
          </DetailSection>

          {/* DESCRIPTION */}

          <DetailSection title="Why this was detected">
            <DetailRow
              label="Finding message"
              value={
                finding.message ??
                finding.description ??
                finding.name ??
                'No message supplied.'
              }
            />

            <DetailRow
              label="Why it matters"
              value={
                finding.why_it_matters ??
                'No explanation supplied.'
              }
            />

            <DetailRow
              label="Recommended action"
              value={
                finding.recommended_action ??
                'No recommendation supplied.'
              }
            />
          </DetailSection>

          {/* ORIGINAL VALUE */}

          {value && (
            <section className="mt-6">
              <SectionHeader
                title={
                  category === 'duplicate_title'
                    ? 'Duplicated title'
                    : category === 'duplicate_description'
                      ? 'Duplicated meta description'
                      : 'Observed duplicate value'
                }
                description="Original or normalized value supplied by the analysis engine."
              />

              <div className="rounded-xl border border-slate-200 bg-slate-50 p-4">
                <p className="whitespace-pre-wrap break-words text-xs leading-6 text-slate-700">
                  {value}
                </p>
              </div>
            </section>
          )}

          {/* CONTENT COMPARISON */}

          {isContentCategory && (
            <DetailSection title="Content comparison">
              <DetailRow
                label="Comparison method"
                value={analysisMethod ?? 'Not recorded'}
              />

              <DetailRow
                label="Similarity score"
                value={formatSimilarity(similarity)}
              />

              <DetailRow
                label="Content fingerprint"
                value={
                  fingerprint ?? 'Not supplied'
                }
              />

              <DetailRow
                label="Content word count"
                value={
                  members.some(
                    (member) => member.wordCount !== null,
                  )
                    ? members
                        .map(
                          (member) =>
                            `${member.pageId}: ${formatNumber(member.wordCount)}`,
                        )
                        .join(' | ')
                    : 'Not supplied'
                }
              />
            </DetailSection>
          )}

          {/* AFFECTED URLS */}

          <section className="mt-6">
            <SectionHeader
              title="Affected pages"
              description={`${formatNumber(members.length)} unique page URLs included in the finding evidence.`}
            />

            <MemberTable members={members} />
          </section>

          {/* OBSERVED DATA */}

          <section className="mt-6">
            <details className="rounded-xl border border-slate-200 p-4">
              <summary className="cursor-pointer text-xs font-semibold text-slate-700">
                View observed values
              </summary>

              <pre className="mt-3 max-h-72 overflow-auto whitespace-pre-wrap break-words rounded-lg bg-slate-50 p-3 text-[10px] leading-5 text-slate-600">
                {JSON.stringify(
                  finding.observed_value ?? {},
                  null,
                  2,
                )}
              </pre>
            </details>
          </section>

          {/* COMPLETE EVIDENCE */}

          <section className="mt-4">
            <details className="rounded-xl border border-slate-200 p-4">
              <summary className="cursor-pointer text-xs font-semibold text-slate-700">
                View complete finding evidence
              </summary>

              <pre className="mt-3 max-h-[500px] overflow-auto whitespace-pre-wrap break-words rounded-lg bg-slate-50 p-3 text-[10px] leading-5 text-slate-600">
                {JSON.stringify(
                  finding.evidence ?? {},
                  null,
                  2,
                )}
              </pre>
            </details>
          </section>

          {/* COMPLETE RECORD */}

          <section className="mt-4">
            <details className="rounded-xl border border-slate-200 p-4">
              <summary className="cursor-pointer text-xs font-semibold text-slate-700">
                View complete finding record JSON
              </summary>

              <pre className="mt-3 max-h-[500px] overflow-auto whitespace-pre-wrap break-words rounded-lg bg-slate-50 p-3 text-[10px] leading-5 text-slate-600">
                {JSON.stringify(
                  finding,
                  null,
                  2,
                )}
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
            Close inspection
          </button>
        </footer>
      </aside>
    </div>
  );
}

// ============================================================
// API HELPERS
// ============================================================

function findingsPath(
  auditId: string,
): string {
  if (!auditId.trim()) {
    throw new Error('A valid audit ID is required.');
  }

  return `/audits/${encodeURIComponent(auditId)}/findings`;
}

async function getDuplicateFindings(
  auditId: string,
  params: QueryParams,
  signal?: AbortSignal,
): Promise<FindingListResponse> {
  return apiRequest<FindingListResponse>(
    findingsPath(auditId),
    {
      method: 'GET',
      query: params,
      signal,
    },
  );
}

async function getDuplicateRuleCounts(
  auditId: string,
  signal?: AbortSignal,
): Promise<DuplicateCounts> {
  const entries = Object.entries(
    DUPLICATE_RULES,
  ) as [
    Exclude<DuplicateCategory, 'all'>,
    DuplicateRuleId,
  ][];

  const results = await Promise.all(
    entries.map(
      async ([category, ruleId]) => {
        const response = await getDuplicateFindings(
          auditId,
          {
            rule_id: ruleId,
            limit: 1,
            offset: 0,
            sort_by: 'created_at',
            sort_order: 'desc',
          },
          signal,
        );

        return [
          category,
          response.total,
        ] as const;
      },
    ),
  );

  const counts: DuplicateCounts = {
    duplicate_title: 0,
    duplicate_description: 0,
    exact_content: 0,
    near_duplicate_content: 0,
    total: 0,
  };

  for (const [category, total] of results) {
    counts[category] = total;
    counts.total += total;
  }

  return counts;
}

// ============================================================
// MAIN PAGE
// ============================================================

export function DuplicatesPage() {
  const queryClient = useQueryClient();

  // ----------------------------------------------------------
  // AUDIT
  // ----------------------------------------------------------

  const [selectedAuditId, setSelectedAuditId] =
    useState('');

  // ----------------------------------------------------------
  // CATEGORY
  // ----------------------------------------------------------

  const [category, setCategory] =
    useState<DuplicateCategory>('all');

  // ----------------------------------------------------------
  // FILTERS
  // ----------------------------------------------------------

  const [filters, setFilters] =
    useState<DuplicateFilters>({
      search: '',
      severity: '',
      findingType: '',
    });

  // ----------------------------------------------------------
  // PAGINATION
  // ----------------------------------------------------------

  const [limit, setLimit] =
    useState(DEFAULT_PAGE_SIZE);

  const [offset, setOffset] =
    useState(0);

  // ----------------------------------------------------------
  // SORTING
  // ----------------------------------------------------------

  const [sortOrder, setSortOrder] =
    useState<SortOrder>('desc');

  // ----------------------------------------------------------
  // DETAIL PANEL
  // ----------------------------------------------------------

  const [selectedFinding, setSelectedFinding] =
    useState<FindingRecord | null>(null);

  // ----------------------------------------------------------
  // AUDIT LIST
  // ----------------------------------------------------------

  const auditsQuery = useQuery({
    queryKey: [
      ...QUERY_KEY,
      'audits',
    ],

    queryFn: ({ signal }) =>
      auditApi.list<AuditListResponse>(
        {
          include_archived: true,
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
  // CATEGORY RULE
  // ----------------------------------------------------------

  const selectedRuleId =
    category === 'all'
      ? undefined
      : DUPLICATE_RULES[category];

  // ----------------------------------------------------------
  // DUPLICATE COUNTS
  // ----------------------------------------------------------

  const countsQuery = useQuery({
    queryKey: [
      ...QUERY_KEY,
      activeAuditId,
      'duplicate-counts',
    ],

    queryFn: ({ signal }) =>
      getDuplicateRuleCounts(
        activeAuditId,
        signal,
      ),

    enabled: Boolean(activeAuditId),

    staleTime: 15_000,
  });

  const counts: DuplicateCounts =
    countsQuery.data ?? {
      duplicate_title: 0,
      duplicate_description: 0,
      exact_content: 0,
      near_duplicate_content: 0,
      total: 0,
    };

  // ----------------------------------------------------------
  // FINDINGS QUERY PARAMETERS
  // ----------------------------------------------------------

  const findingsParams = useMemo(
    (): QueryParams => ({
      ...(selectedRuleId
        ? { rule_id: selectedRuleId }
        : { search: 'duplicate' }),

      ...(filters.severity
        ? { severity: filters.severity }
        : {}),

      ...(filters.findingType
        ? { finding_type: filters.findingType }
        : {}),

      sort_by: 'created_at',
      sort_order: sortOrder,

      limit,
      offset,
    }),
    [
      selectedRuleId,
      filters.severity,
      filters.findingType,
      sortOrder,
      limit,
      offset,
    ],
  );

  // ----------------------------------------------------------
  // FINDINGS QUERY
  // ----------------------------------------------------------

  const findingsQuery = useQuery({
    queryKey: [
      ...QUERY_KEY,
      activeAuditId,
      'findings',
      category,
      findingsParams,
    ],

    queryFn: ({ signal }) =>
      getDuplicateFindings(
        activeAuditId,
        findingsParams,
        signal,
      ),

    enabled: Boolean(activeAuditId),

    staleTime: 10_000,

    placeholderData: (previousData) =>
      previousData,
  });

  const serverFindings =
    findingsQuery.data?.items ?? [];

  // ----------------------------------------------------------
  // CONFIRM DUPLICATE RULES
  // ----------------------------------------------------------

  const recognizedFindings = useMemo(
    () =>
      serverFindings.filter(
        (finding) =>
          getDuplicateCategory(finding) !== null,
      ),
    [serverFindings],
  );

  // ----------------------------------------------------------
  // CLIENT SEARCH
  // ----------------------------------------------------------

  const displayedFindings = useMemo(
    () => {
      const query = filters.search
        .trim()
        .toLowerCase();

      if (!query) {
        return recognizedFindings;
      }

      return recognizedFindings.filter(
        (finding) => {
          const members = normalizeMembers(
            finding,
          );

          const searchable = [
            finding.finding_id,
            finding.rule_id,
            finding.check_id,
            finding.name,
            finding.message,
            finding.description,
            finding.url,
            finding.recommended_action,
            finding.why_it_matters,
            getDuplicateValue(finding),
            ...members.map(
              (member) => member.url,
            ),
          ]
            .filter(Boolean)
            .join(' ')
            .toLowerCase();

          return searchable.includes(query);
        },
      );
    },
    [
      recognizedFindings,
      filters.search,
    ],
  );

  // ----------------------------------------------------------
  // SUMMARY FROM CURRENT PAGE
  // ----------------------------------------------------------

  const currentPageSummary = useMemo(
    () => {
      const current = displayedFindings;

      const affectedPageIds = new Set<string>();

      let affectedUrlCount = 0;

      let similarityTotal = 0;
      let similarityCount = 0;

      for (const finding of current) {
        const members = normalizeMembers(
          finding,
        );

        affectedUrlCount += members.length;

        for (const member of members) {
          if (
            member.pageId !== 'Not supplied'
          ) {
            affectedPageIds.add(member.pageId);
          }
        }

        const similarity =
          getFindingSimilarity(finding);

        if (similarity !== null) {
          similarityTotal += similarity;
          similarityCount += 1;
        }
      }

      return {
        groups: current.length,

        affectedUrlCount,

        uniquePageIds:
          affectedPageIds.size,

        averageSimilarity:
          similarityCount > 0
            ? similarityTotal / similarityCount
            : null,
      };
    },
    [displayedFindings],
  );

  // ----------------------------------------------------------
  // AUDIT CHANGE
  // ----------------------------------------------------------

  const handleAuditChange = useCallback(
    (auditId: string) => {
      setSelectedAuditId(auditId);
      setOffset(0);
      setSelectedFinding(null);
    },
    [],
  );

  // ----------------------------------------------------------
  // CATEGORY CHANGE
  // ----------------------------------------------------------

  const handleCategoryChange = useCallback(
    (nextCategory: DuplicateCategory) => {
      setCategory(nextCategory);
      setOffset(0);
      setFilters((current) => ({
        ...current,
        search: '',
      }));
      setSelectedFinding(null);
    },
    [],
  );

  // ----------------------------------------------------------
  // FILTER CHANGE
  // ----------------------------------------------------------

  const handleFilterChange = useCallback(
    (nextFilters: DuplicateFilters) => {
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
      severity: '',
      findingType: '',
    });

    setOffset(0);
  }, []);

  // ----------------------------------------------------------
  // SORT
  // ----------------------------------------------------------

  const handleSort = useCallback(() => {
    setSortOrder((current) =>
      current === 'asc'
        ? 'desc'
        : 'asc',
    );

    setOffset(0);
  }, []);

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
  // AUDIT LOADING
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
  // AUDIT ERROR
  // ----------------------------------------------------------

  if (
    auditsQuery.isError &&
    !auditsQuery.data
  ) {
    return (
      <main className="mx-auto w-full max-w-[1600px] space-y-5 p-5 sm:p-6 lg:p-8">
        <h1 className="text-2xl font-semibold text-slate-900">
          Duplicates
        </h1>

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
  // MAIN PAGE
  // ----------------------------------------------------------

  return (
    <main className="mx-auto w-full max-w-[1600px] space-y-6 p-5 sm:p-6 lg:p-8">

      {/* HEADER */}

      <header className="flex flex-col justify-between gap-4 sm:flex-row sm:items-start">
        <div className="flex items-center gap-3">
          <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-blue-50 text-blue-600">
            <Copy size={20} />
          </div>

          <div>
            <h1 className="text-2xl font-semibold tracking-tight text-slate-900">
              Duplicates
            </h1>

            <p className="mt-1 text-xs text-slate-500">
              Investigate repeated titles, descriptions and page content.
            </p>
          </div>
        </div>

        <button
          type="button"
          onClick={handleRefresh}
          disabled={
            !activeAuditId ||
            findingsQuery.isFetching
          }
          className="inline-flex h-9 items-center justify-center gap-2 rounded-lg border border-slate-200 bg-white px-3 text-xs font-medium text-slate-600 hover:bg-slate-50 disabled:cursor-not-allowed disabled:opacity-50"
        >
          <RefreshCw
            size={14}
            className={
              findingsQuery.isFetching
                ? 'animate-spin'
                : ''
            }
          />

          Refresh duplicates
        </button>
      </header>

      {/* AUDIT SELECTOR */}

      <section className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
        <SectionHeader
          title="Selected audit"
          description="Duplicate findings are retrieved from the selected audit's persisted findings repository."
        />

        {audits.length === 0 ? (
          <EmptyState
            title="No saved audits available"
            description="Run an audit before inspecting duplicate findings."
          />
        ) : (
          <div className="grid grid-cols-1 gap-4 lg:grid-cols-[1fr_auto] lg:items-end">
            <div>
              <label
                htmlFor="duplicates-audit-select"
                className="mb-2 block text-xs font-semibold text-slate-700"
              >
                Website audit
              </label>

              <select
                id="duplicates-audit-select"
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

            <span className="rounded-full bg-slate-100 px-2.5 py-1 text-[10px] font-medium text-slate-600">
              {selectedAudit.status
                ? formatLabel(selectedAudit.status)
                : 'Status unknown'}
            </span>
          </div>
        )}
      </section>

      {/* NO AUDITS */}

      {audits.length === 0 && (
        <EmptyState
          title="No duplicate data available"
          description="Create an audit and complete its analysis before using this dashboard."
        />
      )}

      {/* ACTIVE AUDIT */}

      {activeAuditId && (
        <>
          {/* SUMMARY */}

          <section>
            <SectionHeader
              title="Duplicate overview"
              description="The four cards below count persisted findings for the actual duplicate-analysis rule IDs."
            />

            {countsQuery.isError && (
              <div className="mb-4">
                <InlineError
                  title="Unable to load duplicate totals"
                  message={getErrorMessage(
                    countsQuery.error,
                  )}
                  onRetry={() => {
                    void countsQuery.refetch();
                  }}
                />
              </div>
            )}

            <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
              <MetricCard
                label="Duplicate title groups"
                value={
                  countsQuery.isLoading
                    ? '...'
                    : formatNumber(counts.duplicate_title)
                }
                description="CHK-032 · Repeated normalized page titles."
                icon={<Tag size={20} />}
                variant="blue"
              />

              <MetricCard
                label="Duplicate descriptions"
                value={
                  countsQuery.isLoading
                    ? '...'
                    : formatNumber(counts.duplicate_description)
                }
                description="CHK-040 · Repeated normalized meta descriptions."
                icon={<FileText size={20} />}
                variant="purple"
              />

              <MetricCard
                label="Exact content groups"
                value={
                  countsQuery.isLoading
                    ? '...'
                    : formatNumber(counts.exact_content)
                }
                description="CHK-123 · Shared main-content fingerprints."
                icon={<Fingerprint size={20} />}
                variant="amber"
              />

              <MetricCard
                label="Near-duplicate groups"
                value={
                  countsQuery.isLoading
                    ? '...'
                    : formatNumber(counts.near_duplicate_content)
                }
                description="CHK-124 · Groups supplied by similarity analysis."
                icon={<Layers size={20} />}
                variant="green"
              />
            </div>
          </section>

          {/* CURRENT PAGE METRICS */}

          <section>
            <SectionHeader
              title="Loaded findings"
              description="These statistics describe the currently displayed server page after local text filtering."
            />

            <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
              <MetricCard
                label="Displayed groups"
                value={formatNumber(
                  currentPageSummary.groups,
                )}
                description="Recognized duplicate findings in the current result page."
                icon={<Copy size={20} />}
              />

              <MetricCard
                label="Affected URL occurrences"
                value={formatNumber(
                  currentPageSummary.affectedUrlCount,
                )}
                description="URL occurrences supplied in the loaded finding evidence."
                icon={<Globe size={20} />}
                variant="green"
              />

              <MetricCard
                label="Unique page IDs"
                value={formatNumber(
                  currentPageSummary.uniquePageIds,
                )}
                description="Distinct page IDs supplied in the loaded evidence."
                icon={<FileText size={20} />}
                variant="purple"
              />

              <MetricCard
                label="Average similarity"
                value={
                  currentPageSummary.averageSimilarity === null
                    ? 'Not available'
                    : formatSimilarity(
                        currentPageSummary.averageSimilarity,
                      )
                }
                description="Average of supplied similarity scores only."
                icon={<Activity size={20} />}
                variant="amber"
              />
            </div>
          </section>

          {/* CATEGORY TABS */}

          <section className="space-y-3">
            <SectionHeader
              title="Duplicate categories"
              description="Choose which duplicate-analysis rule to inspect."
            />

            <CategoryTabs
              value={category}
              onChange={handleCategoryChange}
              counts={counts}
            />
          </section>

          {/* FILTERS */}

          <FilterBar
            filters={filters}
            onChange={handleFilterChange}
            onClear={handleClearFilters}
          />

          {/* FINDINGS TABLE */}

          <section className="overflow-hidden rounded-xl border border-slate-200 bg-white shadow-sm">
            <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-200 p-4">
              <div>
                <h2 className="text-sm font-semibold text-slate-900">
                  {getCategoryLabel(category)}
                </h2>

                <p className="mt-1 text-[10px] text-slate-500">
                  Select a finding to inspect its affected URLs and evidence.
                </p>
              </div>

              <div className="flex items-center gap-3">
                <button
                  type="button"
                  onClick={handleSort}
                  className="inline-flex h-8 items-center gap-1.5 rounded-lg border border-slate-200 px-2.5 text-[10px] font-medium text-slate-600 hover:bg-slate-50"
                >
                  <ArrowDownUp size={12} />
                  Created date
                  {sortOrder === 'asc'
                    ? <ArrowUp size={12} />
                    : <ArrowDown size={12} />}
                </button>

                {findingsQuery.isFetching && (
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

            {findingsQuery.isError &&
              !findingsQuery.data && (
                <div className="p-4">
                  <InlineError
                    title="Unable to retrieve duplicate findings"
                    message={getErrorMessage(
                      findingsQuery.error,
                    )}
                    onRetry={() => {
                      void findingsQuery.refetch();
                    }}
                  />
                </div>
              )}

            {findingsQuery.isError &&
              findingsQuery.data && (
                <div className="p-4">
                  <InlineError
                    title="Duplicate refresh failed"
                    message="Previous findings remain visible. The latest API request failed."
                    onRetry={() => {
                      void findingsQuery.refetch();
                    }}
                  />
                </div>
              )}

            <DuplicateTable
              findings={displayedFindings}
              loading={
                findingsQuery.isLoading &&
                !findingsQuery.data
              }
              onSelect={setSelectedFinding}
            />

            {findingsQuery.data && (
              <Pagination
                total={findingsQuery.data.total}
                limit={limit}
                offset={offset}
                onPageChange={setOffset}
                onPageSizeChange={
                  handlePageSizeChange
                }
                disabled={findingsQuery.isFetching}
              />
            )}
          </section>

          {/* ANALYSIS LIMITATIONS */}

          <section className="rounded-xl border border-blue-200 bg-blue-50/50 p-4">
            <div className="flex items-start gap-3">
              <Info
                size={16}
                className="mt-0.5 shrink-0 text-blue-600"
              />

              <div>
                <h3 className="text-xs font-semibold text-blue-900">
                  How duplicate findings are classified
                </h3>

                <p className="mt-1 text-[11px] leading-5 text-blue-800">
                  Duplicate titles and descriptions are opportunities.
                  Exact and near-duplicate content are observations.
                  These classifications are retained from the issue engine;
                  similarity alone does not prove keyword cannibalisation
                  or establish a search-engine penalty.
                </p>
              </div>
            </div>
          </section>

          {/* COVERAGE LIMITATION */}

          <section className="rounded-xl border border-amber-200 bg-amber-50/50 p-4">
            <div className="flex items-start gap-3">
              <AlertCircle
                size={16}
                className="mt-0.5 shrink-0 text-amber-600"
              />

              <div>
                <h3 className="text-xs font-semibold text-amber-900">
                  Duplicate analysis coverage
                </h3>

                <p className="mt-1 text-[11px] leading-5 text-amber-800">
                  This page displays persisted CHK-032, CHK-040,
                  CHK-123 and CHK-124 findings. The current findings
                  API does not expose the complete URL-duplicate,
                  URL-variant and paragraph-comparison result sets
                  from DuplicateAnalyzer as separate queryable groups.
                  Their absence here must not be interpreted as proof
                  that those comparisons found no matches.
                </p>
              </div>
            </div>
          </section>

          {/* DATA AVAILABILITY */}

          <section className="rounded-xl border border-slate-200 bg-white p-4">
            <div className="flex items-start gap-3">
              <ShieldCheck
                size={16}
                className="mt-0.5 shrink-0 text-slate-500"
              />

              <div>
                <h3 className="text-xs font-semibold text-slate-800">
                  Evidence-based duplicate reporting
                </h3>

                <p className="mt-1 text-[11px] leading-5 text-slate-500">
                  Similarity scores, fingerprints, original values,
                  affected URLs and confidence are shown only when
                  they are supplied by persisted findings. Missing
                  evidence is not replaced with estimated values.
                </p>
              </div>
            </div>
          </section>
        </>
      )}

      {/* DETAIL PANEL */}

      {selectedFinding && (
        <DuplicateDetailPanel
          finding={selectedFinding}
          onClose={() => setSelectedFinding(null)}
        />
      )}

      {/* FOOTER */}

      <footer className="flex flex-wrap items-center justify-between gap-2 border-t border-slate-200 pt-4">
        <div className="flex items-center gap-2 text-[10px] text-slate-400">
          <ShieldCheck size={13} />

          <span>
            Duplicate findings retrieved from the local audit archive.
          </span>
        </div>

        <span className="text-[10px] text-slate-400">
          Titles · Descriptions · Exact content · Near duplicates
        </span>
      </footer>
    </main>
  );
}

export default DuplicatesPage;
