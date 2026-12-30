
/**
 * SEO Auditor - Accessibility Dashboard
 *
 * File:
 * frontend/src/features/accessibility/AccessibilityPage.tsx
 *
 * Phase 9 - Dashboard feature implementation.
 *
 * Backend integration:
 * - analysis/accessibility.py
 * - crawler/renderer.py
 * - extraction/images.py
 * - extraction/headings.py
 * - extraction/links.py
 * - api/routes/pages.py
 * - storage/repositories/pages.py
 *
 * The backend accessibility analyzer uses axe-core result
 * records and preserves:
 * - Violations
 * - Passes
 * - Incomplete checks
 * - Inapplicable checks
 * - Affected DOM nodes
 * - WCAG tags
 * - Impact levels
 * - Failure summaries
 * - Diagnostics
 * - Measurement context
 *
 * The current page-profile API does not establish that
 * complete accessibility results are always persisted.
 *
 * This component displays only data actually returned by
 * the API. It does not manufacture accessibility scores
 * or claim WCAG compliance.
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
  Accessibility,
  AlertCircle,
  AlertTriangle,
  ArrowUpDown,
  Check,
  CheckCircle2,
  ChevronDown,
  ChevronLeft,
  ChevronRight,
  CircleHelp,
  Clock3,
  Code2,
  Copy,
  Database,
  ExternalLink,
  Eye,
  FileCode2,
  FileSearch,
  Filter,
  Info,
  Loader2,
  RefreshCw,
  Search,
  ShieldAlert,
  ShieldCheck,
  ShieldX,
  XCircle,
} from 'lucide-react';

import {
  auditApi,
  pageApi,
} from '../../lib/api-client';

// ============================================================
// CONSTANTS
// ============================================================

const QUERY_KEY = [
  'accessibility-dashboard',
] as const;

const DEFAULT_PAGE_SIZE = 50;

const PAGE_SIZE_OPTIONS = [
  25,
  50,
  100,
] as const;

const IMPACT_LEVELS = [
  'critical',
  'serious',
  'moderate',
  'minor',
  'unknown',
] as const;

const RESULT_CATEGORIES = [
  'violations',
  'passes',
  'incomplete',
  'inapplicable',
] as const;

type ResultCategory =
  (typeof RESULT_CATEGORIES)[number];

type ImpactLevel =
  (typeof IMPACT_LEVELS)[number];

type AuditRecord = {
  audit_id: string;
  target?: string | null;
  normalized_site?: string | null;
  status?: string | null;
};

type PageRecord = {
  page_id: string;
  audit_id?: string;
  requested_url?: string | null;
  normalized_url?: string | null;
  final_url?: string | null;
  title?: string | null;
  http_status?: number | null;
  extraction_state?: string | null;
};

type PaginatedResponse<T> = {
  audit_id?: string;
  items: T[];
  total: number;
  limit: number;
  offset: number;
  has_more?: boolean;
};

type AccessibilityNode = {
  target?: string[];
  html?: string | null;
  impact?: string;
  failure_summary?: string | null;
  any_checks?: unknown[];
  all_checks?: unknown[];
  none_checks?: unknown[];
  node_index?: number;
  needs_manual_review?: boolean;
};

type AccessibilityRule = {
  rule_id?: string;
  impact?: string;
  description?: string;
  help?: string;
  help_url?: string | null;
  tags?: string[];
  result_type?: string;
  nodes?: AccessibilityNode[];
  node_count?: number;
  needs_manual_review?: boolean;
  source?: string;
};

type AccessibilityPageResult = {
  page_id?: string | null;
  url?: string;
  scan_status?: string;
  engine?: string;
  engine_version?: string | null;
  standards?: string[];
  violations?: AccessibilityRule[];
  passes?: AccessibilityRule[];
  incomplete?: AccessibilityRule[];
  inapplicable?: AccessibilityRule[];
  summary?: Record<string, unknown>;
  diagnostics?: AccessibilityDiagnostic[];
  measurement_context?: Record<string, unknown>;
  limitations?: string[];
  schema_version?: string;
};

type AccessibilityDiagnostic = {
  category?: string;
  severity?: string;
  message?: string;
  source?: string;
  rule_id?: string | null;
  page_url?: string | null;
  details?: Record<string, unknown>;
};

type AccessibilityAnalysisResult = {
  total_pages?: number;
  analyzed_pages?: number;
  successful_pages?: number;
  failed_pages?: number;
  sampled_pages?: number;
  total_violations?: number;
  total_affected_nodes?: number;
  critical_violations?: number;
  serious_violations?: number;
  moderate_violations?: number;
  minor_violations?: number;
  page_results?: AccessibilityPageResult[];
  aggregate_summary?: Record<string, unknown>;
  diagnostics?: AccessibilityDiagnostic[];
  configuration?: Record<string, unknown>;
  generated_at?: string;
  schema_version?: string;
};

type PageProfile = {
  page_id?: string;
  audit_id?: string;
  requested_url?: string | null;
  normalized_url?: string | null;
  final_url?: string | null;
  title?: string | null;
  extraction_results?: Record<string, unknown>;
  source_results?: Record<string, unknown>;
  rendered_results?: Record<string, unknown>;
  diagnostics?: AccessibilityDiagnostic[];
  accessibility?: AccessibilityPageResult | AccessibilityAnalysisResult;
  accessibility_analysis?: AccessibilityPageResult | AccessibilityAnalysisResult;
  accessibility_results?: AccessibilityPageResult | AccessibilityAnalysisResult;
  axe?: AccessibilityPageResult | AccessibilityAnalysisResult;
  axe_results?: AccessibilityPageResult | AccessibilityAnalysisResult;
  [key: string]: unknown;
};

type PageProfileResponse = {
  audit_id: string;
  page_id: string;
  profile: PageProfile;
};

type SeverityFilter =
  | 'all'
  | ImpactLevel;

type DetailTab =
  | 'overview'
  | 'violations'
  | 'passed'
  | 'incomplete'
  | 'inapplicable'
  | 'diagnostics'
  | 'evidence';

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

function getArray<T>(
  value: unknown,
): T[] {
  return Array.isArray(value)
    ? value as T[]
    : [];
}

function getErrorMessage(
  error: unknown,
): string {
  return error instanceof Error
    ? error.message
    : 'An unexpected API error occurred.';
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

function formatDate(
  value: unknown,
): string {
  const text = getText(value);

  if (!text) {
    return 'Unavailable';
  }

  const date = new Date(text);

  if (Number.isNaN(date.getTime())) {
    return text;
  }

  return date.toLocaleString();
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

function normalizeImpact(
  value: unknown,
): ImpactLevel {
  const normalized =
    getText(value)?.toLowerCase();

  if (
    IMPACT_LEVELS.includes(
      normalized as ImpactLevel,
    )
  ) {
    return normalized as ImpactLevel;
  }

  return 'unknown';
}

function getImpactClass(
  value: unknown,
): string {
  const impact = normalizeImpact(value);

  const classes: Record<ImpactLevel, string> = {
    critical: 'bg-red-100 text-red-800',
    serious: 'bg-orange-100 text-orange-800',
    moderate: 'bg-amber-100 text-amber-800',
    minor: 'bg-blue-100 text-blue-800',
    unknown: 'bg-slate-100 text-slate-600',
  };

  return classes[impact];
}

function getStatusClass(
  value: unknown,
): string {
  const status = getText(value)?.toLowerCase();

  if (
    status === 'complete' ||
    status === 'completed' ||
    status === 'success' ||
    status === 'successful'
  ) {
    return 'bg-green-50 text-green-700';
  }

  if (
    status === 'failed' ||
    status === 'error' ||
    status === 'failure'
  ) {
    return 'bg-red-50 text-red-700';
  }

  if (
    status === 'partial' ||
    status === 'warning'
  ) {
    return 'bg-amber-50 text-amber-700';
  }

  return 'bg-slate-100 text-slate-600';
}

function getCategoryLabel(
  category: ResultCategory,
): string {
  const labels: Record<ResultCategory, string> = {
    violations: 'Violations',
    passes: 'Passed checks',
    incomplete: 'Incomplete checks',
    inapplicable: 'Inapplicable checks',
  };

  return labels[category];
}

// ============================================================
// ACCESSIBILITY DATA NORMALIZATION
// ============================================================

function isAccessibilityPageResult(
  value: unknown,
): value is AccessibilityPageResult {
  if (!isRecord(value)) {
    return false;
  }

  return (
    Array.isArray(value.violations) ||
    Array.isArray(value.passes) ||
    Array.isArray(value.incomplete) ||
    Array.isArray(value.inapplicable)
  );
}

function findPageAccessibilityResult(
  value: unknown,
  pageId: string,
  pageUrl: string,
): AccessibilityPageResult | null {
  if (!isRecord(value)) {
    return null;
  }

  if (
    Array.isArray(value.page_results)
  ) {
    const pageResults =
      value.page_results as AccessibilityPageResult[];

    const matchById = pageResults.find(
      (item) =>
        item.page_id === pageId,
    );

    if (matchById) {
      return matchById;
    }

    const normalizedUrl =
      pageUrl.trim().replace(/\/+$/, '');

    const matchByUrl = pageResults.find(
      (item) =>
        typeof item.url === 'string' &&
        item.url.trim().replace(/\/+$/, '') ===
          normalizedUrl,
    );

    return matchByUrl ?? null;
  }

  if (isAccessibilityPageResult(value)) {
    const resultPageId =
      getText(value.page_id);

    const resultUrl =
      getText(value.url);

    if (
      resultPageId &&
      resultPageId !== pageId
    ) {
      return null;
    }

    if (
      resultUrl &&
      resultUrl.trim().replace(/\/+$/, '') !==
        pageUrl.trim().replace(/\/+$/, '')
    ) {
      return null;
    }

    return value;
  }

  return null;
}

function getAccessibilityResult(
  profile: PageProfile,
  pageId: string,
  pageUrl: string,
): AccessibilityPageResult | null {
  const candidates: unknown[] = [
    profile.accessibility,
    profile.accessibility_analysis,
    profile.accessibility_results,
    profile.axe,
    profile.axe_results,
    profile.extraction_results?.accessibility,
    profile.extraction_results?.accessibility_analysis,
    profile.extraction_results?.accessibility_results,
    profile.extraction_results?.axe,
    profile.source_results?.accessibility,
    profile.rendered_results?.accessibility,
  ];

  for (const candidate of candidates) {
    const result =
      findPageAccessibilityResult(
        candidate,
        pageId,
        pageUrl,
      );

    if (result) {
      return result;
    }
  }

  return null;
}

function getRuleList(
  result: AccessibilityPageResult,
  category: ResultCategory,
): AccessibilityRule[] {
  return getArray<AccessibilityRule>(
    result[category],
  );
}

function getRuleNodeCount(
  rule: AccessibilityRule,
): number {
  const actualNodes =
    getArray<AccessibilityNode>(rule.nodes);

  return (
    getNumber(rule.node_count) ??
    actualNodes.length
  );
}

function getTotalAffectedNodes(
  rules: AccessibilityRule[],
): number {
  return rules.reduce(
    (total, rule) =>
      total + getRuleNodeCount(rule),
    0,
  );
}

function getImpactCount(
  rules: AccessibilityRule[],
  impact: ImpactLevel,
): number {
  return rules.filter(
    (rule) =>
      normalizeImpact(rule.impact) === impact,
  ).length;
}

function getAllDiagnostics(
  result: AccessibilityPageResult,
): AccessibilityDiagnostic[] {
  return getArray<AccessibilityDiagnostic>(
    result.diagnostics,
  );
}

// ============================================================
// GENERAL COMPONENTS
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
    <div className="flex min-h-44 flex-col items-center justify-center px-6 py-10 text-center">
      <div className="flex h-12 w-12 items-center justify-center rounded-xl bg-slate-100 text-slate-500">
        {icon ?? <FileSearch size={22} />}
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
      <Loader2
        size={17}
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
            Unable to retrieve accessibility information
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
  return (
    <span
      className={[
        'inline-flex rounded-full px-2.5 py-1',
        'text-[10px] font-semibold',
        getStatusClass(value),
      ].join(' ')}
    >
      {formatLabel(value)}
    </span>
  );
}

function ImpactBadge({
  value,
}: {
  value: unknown;
}) {
  const impact = normalizeImpact(value);

  return (
    <span
      className={[
        'inline-flex rounded-full px-2.5 py-1',
        'text-[10px] font-semibold capitalize',
        getImpactClass(impact),
      ].join(' ')}
    >
      {impact}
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

// ============================================================
// RULE TAGS
// ============================================================

function StandardsTags({
  tags,
}: {
  tags: string[];
}) {
  if (tags.length === 0) {
    return (
      <span className="text-[10px] text-slate-400">
        No standards tags recorded
      </span>
    );
  }

  return (
    <div className="flex flex-wrap gap-1.5">
      {tags.map((tag, index) => (
        <span
          key={`${tag}-${index}`}
          className="rounded-full bg-blue-50 px-2 py-1 text-[9px] font-semibold text-blue-700"
        >
          {tag}
        </span>
      ))}
    </div>
  );
}

// ============================================================
// NODE INSPECTOR
// ============================================================

function NodeInspector({
  nodes,
}: {
  nodes: AccessibilityNode[];
}) {
  if (nodes.length === 0) {
    return (
      <EmptyState
        title="No affected DOM nodes recorded"
        description="The backend did not return affected-node records for this rule."
      />
    );
  }

  return (
    <div className="space-y-3">
      {nodes.map((node, index) => (
        <article
          key={node.node_index ?? index}
          className="rounded-lg border border-slate-200 p-3"
        >
          <div className="flex flex-wrap items-center justify-between gap-2">
            <p className="text-xs font-semibold text-slate-800">
              Affected node {node.node_index ?? index + 1}
            </p>

            {node.needs_manual_review && (
              <span className="rounded-full bg-amber-50 px-2 py-1 text-[9px] font-semibold text-amber-700">
                Manual review required
              </span>
            )}
          </div>

          {node.target && node.target.length > 0 && (
            <div className="mt-3">
              <p className="mb-1 text-[10px] font-semibold text-slate-500">
                CSS targets
              </p>

              <div className="space-y-1">
                {node.target.map((target, targetIndex) => (
                  <code
                    key={targetIndex}
                    className="block break-all rounded bg-slate-50 p-2 text-[10px] text-slate-700"
                  >
                    {target}
                  </code>
                ))}
              </div>
            </div>
          )}

          {node.failure_summary && (
            <div className="mt-3 rounded-lg bg-amber-50 p-3">
              <p className="text-[10px] font-semibold text-amber-800">
                Failure summary
              </p>

              <p className="mt-1 whitespace-pre-wrap text-[11px] leading-5 text-amber-900">
                {node.failure_summary}
              </p>
            </div>
          )}

          {node.html && (
            <details className="mt-3">
              <summary className="cursor-pointer text-[10px] font-semibold text-blue-700">
                View affected HTML
              </summary>

              <pre className="mt-2 max-h-64 overflow-auto whitespace-pre-wrap break-all rounded-lg bg-slate-950 p-3 font-mono text-[10px] leading-5 text-slate-100">
                {node.html}
              </pre>
            </details>
          )}

          <div className="mt-3 grid grid-cols-1 gap-2 sm:grid-cols-3">
            {[
              ['Any checks', node.any_checks],
              ['All checks', node.all_checks],
              ['None checks', node.none_checks],
            ].map(([label, checks]) => (
              <div
                key={String(label)}
                className="rounded-lg bg-slate-50 p-2"
              >
                <p className="text-[9px] font-semibold text-slate-500">
                  {label}
                </p>

                <p className="mt-1 text-xs font-semibold text-slate-800">
                  {getArray(checks).length}
                </p>
              </div>
            ))}
          </div>
        </article>
      ))}
    </div>
  );
}

// ============================================================
// ACCESSIBILITY RULE CARD
// ============================================================

function RuleCard({
  rule,
  category,
}: {
  rule: AccessibilityRule;
  category: ResultCategory;
}) {
  const [expanded, setExpanded] =
    useState(false);

  const nodes =
    getArray<AccessibilityNode>(rule.nodes);

  return (
    <article className="rounded-xl border border-slate-200 bg-white p-4">
      <div className="flex flex-col justify-between gap-3 sm:flex-row sm:items-start">
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-2">
            <code className="break-all text-xs font-semibold text-slate-900">
              {rule.rule_id ?? 'Unknown rule'}
            </code>

            {category === 'violations' && (
              <ImpactBadge value={rule.impact} />
            )}

            <StatusBadge value={category} />
          </div>

          <p className="mt-2 text-xs leading-5 text-slate-600">
            {rule.description ||
              'No rule description was supplied.'}
          </p>

          {rule.help && (
            <p className="mt-2 text-[11px] font-medium text-slate-700">
              {rule.help}
            </p>
          )}

          {rule.help_url && (
            <a
              href={rule.help_url}
              target="_blank"
              rel="noreferrer"
              className="mt-2 inline-flex items-center gap-1 text-[10px] font-semibold text-blue-700 hover:underline"
            >
              Read rule guidance
              <ExternalLink size={11} />
            </a>
          )}
        </div>

        <div className="flex shrink-0 flex-wrap items-center gap-2">
          <span className="rounded-lg bg-slate-100 px-2.5 py-1.5 text-[10px] font-semibold text-slate-600">
            {formatNumber(getRuleNodeCount(rule))}
            {' '}node(s)
          </span>

          <button
            type="button"
            onClick={() =>
              setExpanded((current) => !current)
            }
            aria-expanded={expanded}
            className="inline-flex items-center gap-1 rounded-lg border border-slate-200 px-3 py-1.5 text-[10px] font-semibold text-slate-600 hover:bg-slate-50"
          >
            {expanded
              ? 'Hide evidence'
              : 'View evidence'}

            <ChevronDown
              size={12}
              className={
                expanded ? 'rotate-180' : ''
              }
            />
          </button>
        </div>
      </div>

      {rule.tags && rule.tags.length > 0 && (
        <div className="mt-4">
          <StandardsTags tags={rule.tags} />
        </div>
      )}

      {rule.needs_manual_review && (
        <div className="mt-3 rounded-lg border border-amber-200 bg-amber-50 p-3">
          <div className="flex items-start gap-2">
            <AlertTriangle
              size={14}
              className="mt-0.5 shrink-0 text-amber-700"
            />

            <p className="text-[10px] leading-5 text-amber-800">
              This finding has been flagged by the
              analyzer for additional human review.
            </p>
          </div>
        </div>
      )}

      {expanded && (
        <div className="mt-4 space-y-4 border-t border-slate-100 pt-4">
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            <div className="rounded-lg bg-slate-50 p-3">
              <p className="text-[10px] font-semibold text-slate-500">
                Result type
              </p>

              <p className="mt-1 text-xs font-medium text-slate-800">
                {formatLabel(
                  rule.result_type ?? category,
                )}
              </p>
            </div>

            <div className="rounded-lg bg-slate-50 p-3">
              <p className="text-[10px] font-semibold text-slate-500">
                Analysis source
              </p>

              <p className="mt-1 text-xs font-medium text-slate-800">
                {rule.source ?? 'Not recorded'}
              </p>
            </div>
          </div>

          <SectionHeader
            title="Affected DOM nodes"
            description="The original node evidence supplied by the axe analyzer."
          />

          <NodeInspector nodes={nodes} />
        </div>
      )}
    </article>
  );
}

// ============================================================
// RULE COLLECTION
// ============================================================

function RuleCollection({
  rules,
  category,
  search,
  severity,
}: {
  rules: AccessibilityRule[];
  category: ResultCategory;
  search: string;
  severity: SeverityFilter;
}) {
  const filteredRules = useMemo(() => {
    const normalizedSearch =
      search.trim().toLowerCase();

    return rules.filter((rule) => {
      if (
        category === 'violations' &&
        severity !== 'all' &&
        normalizeImpact(rule.impact) !== severity
      ) {
        return false;
      }

      if (!normalizedSearch) {
        return true;
      }

      const searchable = [
        rule.rule_id,
        rule.description,
        rule.help,
        ...(rule.tags ?? []),
        ...(rule.nodes ?? []).flatMap((node) => [
          ...(node.target ?? []),
          node.failure_summary ?? '',
          node.html ?? '',
        ]),
      ]
        .filter(Boolean)
        .join(' ')
        .toLowerCase();

      return searchable.includes(normalizedSearch);
    });
  }, [
    rules,
    category,
    search,
    severity,
  ]);

  if (rules.length === 0) {
    return (
      <EmptyState
        title={`No ${getCategoryLabel(category).toLowerCase()} returned`}
        description="The accessibility analyzer did not return records for this result category. An empty result list alone does not establish a successful complete scan."
      />
    );
  }

  if (filteredRules.length === 0) {
    return (
      <EmptyState
        title="No matching accessibility rules"
        description="Try changing your search or impact filter."
        icon={<Search size={20} />}
      />
    );
  }

  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p className="text-[10px] text-slate-500">
          Showing {filteredRules.length} of {rules.length} rule(s)
        </p>

        {category === 'violations' && (
          <span className="text-[10px] text-slate-500">
            Affected nodes: {formatNumber(
              getTotalAffectedNodes(filteredRules),
            )}
          </span>
        )}
      </div>

      {filteredRules.map((rule, index) => (
        <RuleCard
          key={`${rule.rule_id ?? 'rule'}-${index}`}
          rule={rule}
          category={category}
        />
      ))}
    </div>
  );
}

// ============================================================
// DIAGNOSTICS
// ============================================================

function DiagnosticsPanel({
  diagnostics,
}: {
  diagnostics: AccessibilityDiagnostic[];
}) {
  if (diagnostics.length === 0) {
    return (
      <EmptyState
        title="No accessibility diagnostics returned"
        description="The accessibility result did not contain diagnostic records."
      />
    );
  }

  return (
    <div className="space-y-3">
      {diagnostics.map((item, index) => (
        <article
          key={`${item.category}-${index}`}
          className="rounded-xl border border-slate-200 p-4"
        >
          <div className="flex flex-wrap items-center justify-between gap-2">
            <p className="text-xs font-semibold text-slate-800">
              {formatLabel(item.category)}
            </p>

            <StatusBadge value={item.severity} />
          </div>

          <p className="mt-2 text-xs leading-5 text-slate-600">
            {item.message ??
              'No diagnostic message supplied.'}
          </p>

          {item.source && (
            <p className="mt-2 text-[10px] text-slate-500">
              Source: {item.source}
            </p>
          )}

          {item.rule_id && (
            <p className="mt-1 text-[10px] text-slate-500">
              Rule: {item.rule_id}
            </p>
          )}

          {item.details &&
            Object.keys(item.details).length > 0 && (
              <details className="mt-3">
                <summary className="cursor-pointer text-[10px] font-semibold text-blue-700">
                  View diagnostic details
                </summary>

                <pre className="mt-2 max-h-64 overflow-auto whitespace-pre-wrap break-all rounded-lg bg-slate-50 p-3 font-mono text-[10px] text-slate-600">
                  {safeJson(item.details)}
                </pre>
              </details>
            )}
        </article>
      ))}
    </div>
  );
}

// ============================================================
// MEASUREMENT CONTEXT
// ============================================================

function MeasurementContextPanel({
  context,
}: {
  context: Record<string, unknown> | null;
}) {
  if (!context || Object.keys(context).length === 0) {
    return (
      <EmptyState
        title="Measurement context unavailable"
        description="The analyzer did not return browser, engine or scan-environment information."
      />
    );
  }

  const excluded = new Set([
    'limitations',
  ]);

  const entries = Object.entries(context)
    .filter(
      ([key, value]) =>
        !excluded.has(key) &&
        value !== null &&
        value !== undefined &&
        typeof value !== 'object',
    );

  const limitations = getArray<string>(
    context.limitations,
  );

  return (
    <div className="space-y-4">
      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 xl:grid-cols-3">
        {entries.map(([key, value]) => (
          <div
            key={key}
            className="rounded-lg border border-slate-200 p-3"
          >
            <p className="text-[10px] font-semibold text-slate-500">
              {formatLabel(key)}
            </p>

            <p className="mt-2 break-words text-xs font-medium text-slate-800">
              {String(value)}
            </p>
          </div>
        ))}
      </div>

      {limitations.length > 0 && (
        <div className="rounded-lg border border-amber-200 bg-amber-50 p-4">
          <p className="text-[10px] font-semibold text-amber-800">
            Measurement limitations
          </p>

          <ul className="mt-2 list-disc space-y-1 pl-4">
            {limitations.map((item, index) => (
              <li
                key={index}
                className="text-[10px] leading-5 text-amber-900"
              >
                {item}
              </li>
            ))}
          </ul>
        </div>
      )}
    </div>
  );
}

// ============================================================
// PAGE PAGINATION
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
          pages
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
// MAIN ACCESSIBILITY PAGE
// ============================================================

export function AccessibilityPage() {
  // ----------------------------------------------------------
  // AUDIT SELECTION
  // ----------------------------------------------------------

  const [selectedAuditId, setSelectedAuditId] =
    useState('');

  // ----------------------------------------------------------
  // PAGE SEARCH
  // ----------------------------------------------------------

  const [search, setSearch] =
    useState('');

  const [appliedSearch, setAppliedSearch] =
    useState('');

  // ----------------------------------------------------------
  // PAGINATION
  // ----------------------------------------------------------

  const [limit, setLimit] =
    useState(DEFAULT_PAGE_SIZE);

  const [offset, setOffset] =
    useState(0);

  // ----------------------------------------------------------
  // PAGE SELECTION
  // ----------------------------------------------------------

  const [selectedPageId, setSelectedPageId] =
    useState<string | null>(null);

  // ----------------------------------------------------------
  // DETAIL FILTERS
  // ----------------------------------------------------------

  const [activeTab, setActiveTab] =
    useState<DetailTab>('overview');

  const [ruleSearch, setRuleSearch] =
    useState('');

  const [severity, setSeverity] =
    useState<SeverityFilter>('all');

  // ----------------------------------------------------------
  // AUDIT LIST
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
  // PAGE INVENTORY
  // ----------------------------------------------------------

  const pagesQuery = useQuery({
    queryKey: [
      ...QUERY_KEY,
      activeAuditId,
      'pages',
      appliedSearch,
      limit,
      offset,
    ],

    queryFn: ({ signal }) =>
      pageApi.list<
        PaginatedResponse<PageRecord>
      >(
        activeAuditId,
        {
          search: appliedSearch || undefined,
          sort_by: 'requested_url',
          sort_order: 'asc',
          limit,
          offset,
        },
        signal,
      ),

    enabled: Boolean(activeAuditId),
    staleTime: 15_000,
  });

  const pages =
    pagesQuery.data?.items ?? [];

  // ----------------------------------------------------------
  // PAGE PROFILE
  // ----------------------------------------------------------

  const profileQuery = useQuery({
    queryKey: [
      ...QUERY_KEY,
      activeAuditId,
      'profile',
      selectedPageId,
    ],

    queryFn: ({ signal }) =>
      pageApi.getProfile<PageProfileResponse>(
        activeAuditId,
        selectedPageId!,
        signal,
      ),

    enabled: Boolean(
      activeAuditId &&
      selectedPageId,
    ),

    staleTime: 30_000,
  });

  const profile =
    profileQuery.data?.profile ?? null;

  // ----------------------------------------------------------
  // SELECTED PAGE ACCESSIBILITY RESULT
  // ----------------------------------------------------------

  const pageUrl = profile
    ? (
        getText(profile.final_url) ??
        getText(profile.normalized_url) ??
        getText(profile.requested_url) ??
        ''
      )
    : '';

  const accessibilityResult = useMemo(
    () =>
      profile && selectedPageId
        ? getAccessibilityResult(
            profile,
            selectedPageId,
            pageUrl,
          )
        : null,
    [
      profile,
      selectedPageId,
      pageUrl,
    ],
  );

  const violations = useMemo(
    () =>
      accessibilityResult
        ? getRuleList(
            accessibilityResult,
            'violations',
          )
        : [],
    [accessibilityResult],
  );

  const passes = useMemo(
    () =>
      accessibilityResult
        ? getRuleList(
            accessibilityResult,
            'passes',
          )
        : [],
    [accessibilityResult],
  );

  const incomplete = useMemo(
    () =>
      accessibilityResult
        ? getRuleList(
            accessibilityResult,
            'incomplete',
          )
        : [],
    [accessibilityResult],
  );

  const inapplicable = useMemo(
    () =>
      accessibilityResult
        ? getRuleList(
            accessibilityResult,
            'inapplicable',
          )
        : [],
    [accessibilityResult],
  );

  const diagnostics = useMemo(
    () =>
      accessibilityResult
        ? getAllDiagnostics(
            accessibilityResult,
          )
        : [],
    [accessibilityResult],
  );

  // ----------------------------------------------------------
  // LOADED PAGE SAMPLE SUMMARY
  // ----------------------------------------------------------

  const sampleSummary = useMemo(() => {
    const result = {
      loadedPages: pages.length,
      pagesWithAccessibilityResults: 0,
      pagesWithoutAccessibilityResults: 0,
      sampledViolations: 0,
      sampledAffectedNodes: 0,
      sampledIncomplete: 0,
      sampledPasses: 0,
    };

    for (const page of pages) {
      // Page inventory records do not contain the
      // complete accessibility result. Therefore,
      // this summary does not claim audit-wide totals.
      if (
        isRecord(page) &&
        isRecord(
          (page as Record<string, unknown>)
            .accessibility,
        )
      ) {
        result.pagesWithAccessibilityResults += 1;
      }
    }

    result.pagesWithoutAccessibilityResults =
      result.loadedPages -
      result.pagesWithAccessibilityResults;

    return result;
  }, [pages]);

  // ----------------------------------------------------------
  // HANDLERS
  // ----------------------------------------------------------

  function resetSelection() {
    setOffset(0);
    setSelectedPageId(null);
    setActiveTab('overview');
    setRuleSearch('');
    setSeverity('all');
  }

  function handleAuditChange(
    auditId: string,
  ) {
    setSelectedAuditId(auditId);
    resetSelection();
  }

  function handleSearch(
    event: FormEvent<HTMLFormElement>,
  ) {
    event.preventDefault();

    setAppliedSearch(search.trim());
    resetSelection();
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
    resetSelection();
  }

  function handlePageSelect(
    pageId: string,
  ) {
    setSelectedPageId(pageId);
    setActiveTab('overview');
    setRuleSearch('');
    setSeverity('all');
  }

  function handleRefresh() {
    void auditsQuery.refetch();

    if (activeAuditId) {
      void pagesQuery.refetch();
    }

    if (selectedPageId) {
      void profileQuery.refetch();
    }
  }

  // ----------------------------------------------------------
  // INITIAL LOADING
  // ----------------------------------------------------------

  if (
    auditsQuery.isLoading &&
    !auditsQuery.data
  ) {
    return (
      <main className="mx-auto w-full max-w-[1600px] space-y-6 p-5 sm:p-6 lg:p-8">
        <div className="h-8 w-64 animate-pulse rounded bg-slate-200" />

        <div className="h-32 animate-pulse rounded-xl bg-slate-100" />

        <div className="h-56 animate-pulse rounded-xl bg-slate-100" />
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
        <h1 className="text-2xl font-semibold text-slate-900">
          Accessibility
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
  // DASHBOARD
  // ==========================================================

  return (
    <main className="mx-auto w-full max-w-[1600px] space-y-6 p-5 sm:p-6 lg:p-8">

      {/* PAGE HEADER */}

      <header className="flex flex-col justify-between gap-4 sm:flex-row sm:items-start">
        <div className="flex items-center gap-3">
          <div className="flex h-11 w-11 items-center justify-center rounded-xl bg-blue-50 text-blue-600">
            <Accessibility size={22} />
          </div>

          <div>
            <h1 className="text-2xl font-semibold tracking-tight text-slate-900">
              Accessibility
            </h1>

            <p className="mt-1 text-xs text-slate-500">
              Review automated accessibility findings,
              affected DOM nodes, WCAG references and
              checks requiring manual review.
            </p>
          </div>
        </div>

        <button
          type="button"
          onClick={handleRefresh}
          disabled={
            auditsQuery.isFetching ||
            pagesQuery.isFetching ||
            profileQuery.isFetching
          }
          className="inline-flex h-9 items-center justify-center gap-2 rounded-lg border border-slate-200 bg-white px-3 text-xs font-medium text-slate-600 hover:bg-slate-50 disabled:cursor-not-allowed disabled:opacity-50"
        >
          <RefreshCw
            size={14}
            className={
              auditsQuery.isFetching ||
              pagesQuery.isFetching ||
              profileQuery.isFetching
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
          description="Choose a saved website audit to inspect its accessibility evidence."
        />

        {audits.length === 0 ? (
          <EmptyState
            title="No saved audits available"
            description="Create a website audit before inspecting accessibility results."
          />
        ) : (
          <>
            <label
              htmlFor="accessibility-audit-select"
              className="mb-2 block text-xs font-semibold text-slate-700"
            >
              Website audit
            </label>

            <select
              id="accessibility-audit-select"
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

                <StatusBadge value={selectedAudit.status} />
              </div>
            )}
          </>
        )}
      </section>

      {activeAuditId && (
        <>
          {/* AUTOMATED ANALYSIS NOTICE */}

          <section className="rounded-xl border border-blue-200 bg-blue-50/50 p-4">
            <div className="flex items-start gap-3">
              <Info
                size={17}
                className="mt-0.5 shrink-0 text-blue-700"
              />

              <div>
                <h2 className="text-xs font-semibold text-blue-900">
                  Automated accessibility analysis
                </h2>

                <p className="mt-1 text-[11px] leading-5 text-blue-800">
                  Accessibility findings are automated
                  checks, not a complete legal or WCAG
                  compliance determination. Incomplete
                  checks and findings flagged for manual
                  review require human assessment.
                  Missing results are not interpreted
                  as zero violations.
                </p>
              </div>
            </div>
          </section>

          {/* ACCESSIBILITY CAPABILITIES */}

          <section>
            <SectionHeader
              title="Accessibility analysis coverage"
              description="Result categories supported by the backend axe-core analyzer."
            />

            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 xl:grid-cols-4">
              <MetricCard
                label="Violations"
                value={
                  accessibilityResult
                    ? formatNumber(violations.length)
                    : 'Unavailable'
                }
                description="Automated rule results classified as violations."
                icon={<ShieldX size={19} />}
              />

              <MetricCard
                label="Passed checks"
                value={
                  accessibilityResult
                    ? formatNumber(passes.length)
                    : 'Unavailable'
                }
                description="Rules that passed the automated checks."
                icon={<ShieldCheck size={19} />}
              />

              <MetricCard
                label="Incomplete checks"
                value={
                  accessibilityResult
                    ? formatNumber(incomplete.length)
                    : 'Unavailable'
                }
                description="Results requiring additional assessment."
                icon={<CircleHelp size={19} />}
              />

              <MetricCard
                label="Affected nodes"
                value={
                  accessibilityResult
                    ? formatNumber(
                        getTotalAffectedNodes(
                          violations,
                        ),
                      )
                    : 'Unavailable'
                }
                description="DOM nodes associated with returned violation rules."
                icon={<Code2 size={19} />}
              />
            </div>
          </section>

          {/* SEVERITY OVERVIEW */}

          <section className="rounded-xl border border-slate-200 bg-white p-5">
            <SectionHeader
              title="Violation impact distribution"
              description="Impact levels are taken from the actual axe rule results for the selected page."
            />

            {!accessibilityResult ? (
              <EmptyState
                title="Impact distribution unavailable"
                description="Select a page with a persisted accessibility result to see its impact distribution."
              />
            ) : (
              <div className="grid grid-cols-2 gap-3 sm:grid-cols-5">
                {IMPACT_LEVELS.map((impact) => (
                  <div
                    key={impact}
                    className="rounded-lg border border-slate-200 p-4"
                  >
                    <ImpactBadge value={impact} />

                    <p className="mt-3 text-2xl font-semibold tabular-nums text-slate-900">
                      {formatNumber(
                        getImpactCount(
                          violations,
                          impact,
                        ),
                      )}
                    </p>

                    <p className="mt-1 text-[10px] text-slate-500">
                      Violation rules
                    </p>
                  </div>
                ))}
              </div>
            )}
          </section>

          {/* PAGE SEARCH */}

          <section className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
            <div className="mb-4 flex items-center gap-2">
              <Search
                size={16}
                className="text-slate-500"
              />

              <h2 className="text-sm font-semibold text-slate-900">
                Find a page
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
                  placeholder="Search page URL or title..."
                  aria-label="Search pages"
                  className="h-10 w-full rounded-lg border border-slate-200 pl-9 pr-3 text-xs text-slate-700 outline-none focus:border-blue-400 focus:ring-2 focus:ring-blue-100"
                />
              </div>

              <button
                type="submit"
                className="h-10 rounded-lg bg-blue-600 px-5 text-xs font-semibold text-white hover:bg-blue-700"
              >
                Search pages
              </button>
            </form>
          </section>

          {/* PAGE INVENTORY */}

          <section className="overflow-hidden rounded-xl border border-slate-200 bg-white shadow-sm">
            <header className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-200 p-4">
              <div>
                <h2 className="text-sm font-semibold text-slate-900">
                  Audited pages
                </h2>

                <p className="mt-1 text-[10px] text-slate-500">
                  Select a page to inspect its detailed
                  accessibility analysis.
                </p>
              </div>

              {pagesQuery.isFetching && (
                <span className="inline-flex items-center gap-2 text-[10px] text-slate-500">
                  <Loader2
                    size={12}
                    className="animate-spin"
                  />

                  Updating
                </span>
              )}
            </header>

            {pagesQuery.isLoading ? (
              <LoadingState message="Loading audited pages..." />
            ) : pagesQuery.isError ? (
              <ErrorState
                error={pagesQuery.error}
                onRetry={() => {
                  void pagesQuery.refetch();
                }}
              />
            ) : pages.length === 0 ? (
              <EmptyState
                title="No pages found"
                description="The selected audit returned no pages matching this search."
              />
            ) : (
              <>
                <div className="overflow-x-auto">
                  <table className="w-full min-w-[900px] text-left">
                    <thead className="bg-slate-50">
                      <tr>
                        {[
                          'Page URL',
                          'HTTP status',
                          'Extraction state',
                          'Page ID',
                          'Inspect',
                        ].map((heading) => (
                          <th
                            key={heading}
                            className="px-4 py-3 text-[10px] font-semibold uppercase tracking-wide text-slate-500"
                          >
                            {heading}
                          </th>
                        ))}
                      </tr>
                    </thead>

                    <tbody className="divide-y divide-slate-100">
                      {pages.map((page) => {
                        const active =
                          selectedPageId === page.page_id;

                        return (
                          <tr
                            key={page.page_id}
                            className={
                              active
                                ? 'bg-blue-50/60'
                                : 'hover:bg-slate-50'
                            }
                          >
                            <td className="max-w-[400px] px-4 py-3">
                              <div className="break-all text-xs text-slate-700">
                                {getPageUrl(page)}
                              </div>

                              {page.title && (
                                <p className="mt-1 truncate text-[10px] text-slate-400">
                                  {page.title}
                                </p>
                              )}
                            </td>

                            <td className="px-4 py-3">
                              <span className="rounded-full bg-slate-100 px-2.5 py-1 text-[10px] font-semibold text-slate-700">
                                {page.http_status ??
                                  'Unknown'}
                              </span>
                            </td>

                            <td className="px-4 py-3">
                              <StatusBadge
                                value={page.extraction_state}
                              />
                            </td>

                            <td className="max-w-48 break-all px-4 py-3 text-[10px] text-slate-500">
                              {page.page_id}
                            </td>

                            <td className="px-4 py-3">
                              <button
                                type="button"
                                onClick={() =>
                                  handlePageSelect(
                                    page.page_id,
                                  )
                                }
                                className={[
                                  'rounded-md border px-3 py-1.5',
                                  'text-xs font-medium',
                                  active
                                    ? 'border-blue-600 bg-blue-600 text-white'
                                    : 'border-slate-200 bg-white text-blue-700 hover:bg-blue-50',
                                ].join(' ')}
                              >
                                {active
                                  ? 'Selected'
                                  : 'Inspect'}
                              </button>
                            </td>
                          </tr>
                        );
                      })}
                    </tbody>
                  </table>
                </div>

                <Pagination
                  total={pagesQuery.data?.total ?? 0}
                  limit={limit}
                  offset={offset}
                  onOffsetChange={(value) => {
                    setOffset(value);
                    setSelectedPageId(null);
                  }}
                  onLimitChange={handleLimitChange}
                />
              </>
            )}
          </section>

          {/* SELECTED PAGE */}

          {selectedPageId && (
            <section className="overflow-hidden rounded-xl border border-slate-200 bg-white shadow-sm">
              <header className="flex items-start justify-between gap-3 border-b border-slate-200 p-5">
                <div className="min-w-0">
                  <p className="text-[10px] font-semibold uppercase tracking-wide text-blue-600">
                    Selected page
                  </p>

                  <h2 className="mt-2 text-sm font-semibold text-slate-900">
                    Accessibility inspection
                  </h2>

                  <p className="mt-1 break-all text-[10px] text-slate-500">
                    {selectedPageId}
                  </p>
                </div>

                <button
                  type="button"
                  onClick={() =>
                    setSelectedPageId(null)
                  }
                  aria-label="Close selected page"
                  className="flex h-8 w-8 shrink-0 items-center justify-center rounded-md border border-slate-200 text-slate-500 hover:bg-slate-50"
                >
                  <XCircle size={16} />
                </button>
              </header>

              {profileQuery.isLoading ? (
                <LoadingState message="Loading canonical page profile..." />
              ) : profileQuery.isError ? (
                <ErrorState
                  error={profileQuery.error}
                  onRetry={() => {
                    void profileQuery.refetch();
                  }}
                />
              ) : !profile ? (
                <EmptyState
                  title="Page profile unavailable"
                  description="The API did not return the selected page's canonical profile."
                />
              ) : !accessibilityResult ? (
                <div className="p-5">
                  <EmptyState
                    title="Accessibility result not available in this page profile"
                    description="The selected page profile does not contain a matching accessibility result. The backend analyzer exists, but the current API does not demonstrate that its complete result is persisted and exposed in the page profile."
                    icon={<ShieldAlert size={22} />}
                  />

                  <div className="rounded-lg border border-amber-200 bg-amber-50 p-4">
                    <p className="text-xs font-semibold text-amber-900">
                      Backend integration required
                    </p>

                    <p className="mt-2 text-[11px] leading-5 text-amber-800">
                      Connect AccessibilityAnalyzer output
                      to the canonical page persistence
                      pipeline and expose the matching
                      page result through the API. Do not
                      treat this missing result as a
                      successful zero-violation scan.
                    </p                  </div>

                  <details className="mt-4 rounded-lg border border-slate-200">
                    <summary className="cursor-pointer px-4 py-3 text-xs font-semibold text-slate-700">
                      Inspect canonical page profile
                    </summary>

                    <pre className="max-h-[600px] overflow-auto whitespace-pre-wrap break-all border-t border-slate-200 bg-slate-950 p-4 font-mono text-[10px] leading-5 text-slate-100">
                      {safeJson(profile)}
                    </pre>
                  </details>
                </div>
              ) : (
                <div className="space-y-5 p-5">

                  {/* PAGE IDENTITY */}

                  <section>
                    <p className="text-[10px] font-semibold uppercase tracking-wide text-slate-400">
                      Page URL
                    </p>

                    <p className="mt-2 break-all text-xs font-medium text-slate-700">
                      {accessibilityResult.url ??
                        pageUrl}
                    </p>

                    <div className="mt-3 flex flex-wrap items-center gap-2">
                      <StatusBadge
                        value={accessibilityResult.scan_status}
                      />

                      {accessibilityResult.engine && (
                        <span className="rounded-full bg-blue-50 px-2.5 py-1 text-[10px] font-semibold text-blue-700">
                          {accessibilityResult.engine}
                        </span>
                      )}

                      {accessibilityResult.engine_version && (
                        <span className="rounded-full bg-slate-100 px-2.5 py-1 text-[10px] font-semibold text-slate-600">
                          Version {accessibilityResult.engine_version}
                        </span>
                      )}
                    </div>
                  </section>

                  {/* PAGE RESULT SUMMARY */}

                  <section>
                    <SectionHeader
                      title="Page accessibility summary"
                      description="Counts are based on the actual result arrays returned for this page."
                    />

                    <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 xl:grid-cols-4">
                      <MetricCard
                        label="Violations"
                        value={formatNumber(violations.length)}
                        description="Returned violation rule records."
                        icon={<ShieldX size={19} />}
                      />

                      <MetricCard
                        label="Passed rules"
                        value={formatNumber(passes.length)}
                        description="Returned passed rule records."
                        icon={<CheckCircle2 size={19} />}
                      />

                      <MetricCard
                        label="Incomplete rules"
                        value={formatNumber(incomplete.length)}
                        description="Rules that need further assessment."
                        icon={<CircleHelp size={19} />}
                      />

                      <MetricCard
                        label="Affected nodes"
                        value={formatNumber(
                          getTotalAffectedNodes(
                            violations,
                          ),
                        )}
                        description="Nodes attached to returned violation rules."
                        icon={<Code2 size={19} />}
                      />
                    </div>
                  </section>

                  {/* STANDARDS */}

                  <section className="rounded-xl border border-slate-200 p-4">
                    <SectionHeader
                      title="Standards references"
                      description="Standards and tags configured for the accessibility analysis."
                    />

                    <StandardsTags
                      tags={getArray<string>(
                        accessibilityResult.standards,
                      )}
                    />

                    <p className="mt-3 text-[10px] leading-5 text-slate-500">
                      Standards tags identify the rule
                      references included in the scan.
                      They do not certify conformance.
                    </p>
                  </section>

                  {/* RESULT TABS */}

                  <section className="overflow-hidden rounded-xl border border-slate-200">
                    <header className="border-b border-slate-200 p-4">
                      <h3 className="text-sm font-semibold text-slate-900">
                        Accessibility evidence inspector
                      </h3>

                      <div className="mt-4 flex gap-2 overflow-x-auto pb-1">
                        {([
                          ['overview', 'Overview'],
                          ['violations', 'Violations'],
                          ['passed', 'Passed'],
                          ['incomplete', 'Incomplete'],
                          ['inapplicable', 'Inapplicable'],
                          ['diagnostics', 'Diagnostics'],
                          ['evidence', 'Raw evidence'],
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
                              title="Impact distribution"
                            />

                            <div className="grid grid-cols-2 gap-3 sm:grid-cols-5">
                              {IMPACT_LEVELS.map((impact) => (
                                <div
                                  key={impact}
                                  className="rounded-lg border border-slate-200 p-3"
                                >
                                  <ImpactBadge value={impact} />

                                  <p className="mt-3 text-xl font-semibold text-slate-900">
                                    {formatNumber(
                                      getImpactCount(
                                        violations,
                                        impact,
                                      ),
                                    )}
                                  </p>
                                </div>
                              ))}
                            </div>
                          </section>

                          <section>
                            <SectionHeader
                              title="Rule category summary"
                            />

                            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                              {RESULT_CATEGORIES.map((category) => {
                                const rules =
                                  getRuleList(
                                    accessibilityResult,
                                    category,
                                  );

                                return (
                                  <div
                                    key={category}
                                    className="rounded-lg border border-slate-200 p-4"
                                  >
                                    <p className="text-xs font-semibold text-slate-800">
                                      {getCategoryLabel(category)}
                                    </p>

                                    <p className="mt-2 text-2xl font-semibold text-slate-900">
                                      {formatNumber(rules.length)}
                                    </p>

                                    <p className="mt-1 text-[10px] text-slate-500">
                                      {formatNumber(
                                        getTotalAffectedNodes(
                                          rules,
                                        ),
                                      )}
                                      {' '}associated node(s)
                                    </p>
                                  </div>
                                );
                              })}
                            </div>
                          </section>

                          <section>
                            <SectionHeader
                              title="Manual review"
                              description="Incomplete checks and violation rules explicitly flagged for human assessment."
                            />

                            <div className="rounded-lg border border-amber-200 bg-amber-50 p-4">
                              <div className="flex items-start gap-3">
                                <AlertTriangle
                                  size={17}
                                  className="mt-0.5 shrink-0 text-amber-700"
                                />

                                <div>
                                  <p className="text-xs font-semibold text-amber-900">
                                    Human review is still necessary
                                  </p>

                                  <p className="mt-1 text-[11px] leading-5 text-amber-800">
                                    Incomplete results and
                                    rules marked
                                    needs_manual_review
                                    must be assessed in
                                    their page context.
                                  </p>

                                  <p className="mt-2 text-xs font-semibold text-amber-900">
                                    {formatNumber(
                                      incomplete.length +
                                      violations.filter(
                                        (rule) =>
                                          rule.needs_manual_review,
                                      ).length,
                                    )}
                                    {' '}review item(s)
                                  </p>
                                </div>
                              </div>
                            </div>
                          </section>

                          <section>
                            <SectionHeader
                              title="Measurement context"
                            />

                            <MeasurementContextPanel
                              context={
                                accessibilityResult.measurement_context ??
                                null
                              }
                            />
                          </section>
                        </>
                      )}

                      {/* VIOLATIONS */}

                      {activeTab === 'violations' && (
                        <section>
                          <SectionHeader
                            title="Accessibility violations"
                            description="Inspect each violated rule, impact level, standards tags and affected DOM nodes."
                          />

                          <div className="mb-4 flex flex-col gap-3 sm:flex-row">
                            <div className="relative flex-1">
                              <Search
                                size={14}
                                className="absolute left-3 top-1/2 -translate-y-1/2 text-slate-400"
                              />

                              <input
                                type="search"
                                value={ruleSearch}
                                onChange={(event) =>
                                  setRuleSearch(
                                    event.target.value,
                                  )
                                }
                                placeholder="Search rule ID, description or selector..."
                                className="h-9 w-full rounded-lg border border-slate-200 pl-9 pr-3 text-xs outline-none focus:border-blue-400"
                              />
                            </div>

                            <label className="flex h-9 items-center gap-2 rounded-lg border border-slate-200 px-3 text-[10px] text-slate-600">
                              <Filter size={13} />

                              Impact

                              <select
                                value={severity}
                                onChange={(event) =>
                                  setSeverity(
                                    event.target.value as SeverityFilter,
                                  )
                                }
                                className="bg-transparent text-xs outline-none"
                              >
                                <option value="all">All</option>

                                {IMPACT_LEVELS.map((impact) => (
                                  <option
                                    key={impact}
                                    value={impact}
                                  >
                                    {formatLabel(impact)}
                                  </option>
                                ))}
                              </select>
                            </label>
                          </div>

                          <RuleCollection
                            rules={violations}
                            category="violations"
                            search={ruleSearch}
                            severity={severity}
                          />
                        </section>
                      )}

                      {/* PASSED */}

                      {activeTab === 'passed' && (
                        <section>
                          <SectionHeader
                            title="Passed accessibility checks"
                            description="Automated rules reported as passed by the analyzer."
                          />

                          <RuleCollection
                            rules={passes}
                            category="passes"
                            search={ruleSearch}
                            severity="all"
                          />
                        </section>
                      )}

                      {/* INCOMPLETE */}

                      {activeTab === 'incomplete' && (
                        <section>
                          <SectionHeader
                            title="Incomplete accessibility checks"
                            description="These results require additional human assessment."
                          />

                          <RuleCollection
                            rules={incomplete}
                            category="incomplete"
                            search={ruleSearch}
                            severity="all"
                          />
                        </section>
                      )}

                      {/* INAPPLICABLE */}

                      {activeTab === 'inapplicable' && (
                        <section>
                          <SectionHeader
                            title="Inapplicable accessibility checks"
                            description="Rules the analyzer reported as not applicable to this page."
                          />

                          <RuleCollection
                            rules={inapplicable}
                            category="inapplicable"
                            search={ruleSearch}
                            severity="all"
                          />
                        </section>
                      )}

                      {/* DIAGNOSTICS */}

                      {activeTab === 'diagnostics' && (
                        <section>
                          <SectionHeader
                            title="Accessibility diagnostics"
                            description="Technical diagnostics returned by the accessibility analyzer."
                          />

                          <DiagnosticsPanel
                            diagnostics={diagnostics}
                          />
                        </section>
                      )}

                      {/* RAW EVIDENCE */}

                      {activeTab === 'evidence' && (
                        <div className="space-y-5">
                          <section>
                            <SectionHeader
                              title="Complete page accessibility result"
                            />

                            <pre className="max-h-[600px] overflow-auto whitespace-pre-wrap break-all rounded-lg bg-slate-950 p-4 font-mono text-[10px] leading-5 text-slate-100">
                              {safeJson(
                                accessibilityResult,
                              )}
                            </pre>
                          </section>

                          <section>
                            <SectionHeader
                              title="Complete canonical page profile"
                            />

                            <details className="rounded-lg border border-slate-200">
                              <summary className="cursor-pointer px-4 py-3 text-xs font-semibold text-slate-700">
                                Expand canonical profile
                              </summary>

                              <pre className="max-h-[600px] overflow-auto whitespace-pre-wrap break-all border-t border-slate-200 bg-slate-950 p-4 font-mono text-[10px] leading-5 text-slate-100">
                                {safeJson(profile)}
                              </pre>
                            </details>
                          </section>
                        </div>
                      )}
                    </div>
                  </section>

                  {/* LIMITATIONS */}

                  <section className="rounded-xl border border-blue-200 bg-blue-50/50 p-4">
                    <div className="flex items-start gap-3">
                      <ShieldAlert
                        size={17}
                        className="mt-0.5 shrink-0 text-blue-600"
                      />

                      <div>
                        <h3 className="text-xs font-semibold text-blue-900">
                          Accessibility assessment limitations
                        </h3>

                        <p className="mt-1 text-[11px] leading-5 text-blue-800">
                          Automated axe-core checks do not
                          establish complete WCAG
                          conformance. Keyboard-only
                          workflows, screen-reader
                          usability, visual meaning,
                          context and other human
                          assessments may require
                          separate manual evaluation.
                        </p>

                        {accessibilityResult.limitations &&
                          accessibilityResult.limitations.length > 0 && (
                            <ul className="mt-3 list-disc space-y-1 pl-4">
                              {accessibilityResult.limitations.map(
                                (item, index) => (
                                  <li
                                    key={index}
                                    className="text-[10px] leading-5 text-blue-800"
                                  >
                                    {item}
                                  </li>
                                ),
                              )}
                            </ul>
                          )}
                      </div>
                    </div>
                  </section>

                  {/* RESULT FOOTER */}

                  <section className="flex flex-wrap items-center justify-between gap-3 border-t border-slate-100 pt-4">
                    <div className="flex items-center gap-2 text-[10px] text-slate-500">
                      <Accessibility size={13} />

                      {formatNumber(diagnostics.length)}
                      {' '}diagnostic(s) returned
                    </div>

                    <span className="text-[10px] text-slate-400">
                      Schema: {accessibilityResult.schema_version ?? 'Not recorded'}
                    </span>
                  </section>
                </div>
              )}
            </section>
          )}

          {/* BACKEND INTEGRATION STATUS */}

          <section className="rounded-xl border border-amber-200 bg-amber-50/60 p-4">
            <div className="flex items-start gap-3">
              <AlertTriangle
                size={17}
                className="mt-0.5 shrink-0 text-amber-700"
              />

              <div>
                <h3 className="text-xs font-semibold text-amber-900">
                  Accessibility API integration still requires verification
                </h3>

                <p className="mt-1 text-[11px] leading-5 text-amber-800">
                  The uploaded backend contains a
                  complete accessibility analysis module,
                  but its output is not exposed through a
                  dedicated accessibility API endpoint.
                  The current page-profile integration
                  displays results when persisted data is
                  available. Full audit-wide reporting
                  requires connecting the analyzer's
                  page_results and aggregate_summary to
                  canonical persistence and API responses.
                </p>
              </div>
            </div>
          </section>
        </>
      )}

      {/* FOOTER */}

      <footer className="flex flex-wrap items-center justify-between gap-3 border-t border-slate-200 pt-4">
        <div className="flex items-center gap-2 text-[10px] text-slate-400">
          <Accessibility size={13} />

          Accessibility · axe-core · WCAG references
        </div>

        <span className="text-[10px] text-slate-400">
          SEO Auditor · Accessibility
        </span>
      </footer>
    </main>
  );
}

export default AccessibilityPage;
