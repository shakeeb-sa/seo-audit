
/**
 * SEO Auditor - Robots Dashboard
 *
 * File:
 * frontend/src/features/robots/RobotsPage.tsx
 *
 * Phase 9 - Dashboard feature pages.
 *
 * Existing API dependencies:
 *
 * GET /api/audits
 * GET /api/audits/{audit_id}/diagnostics
 * GET /api/audits/{audit_id}/findings
 *
 * Existing backend engine:
 * crawler/robots.py
 *
 * Existing discovery integration:
 * crawler/discovery.py
 *
 * IMPORTANT:
 * The current backend does not expose an archived robots.txt
 * policy API or a dedicated robots inventory endpoint.
 *
 * This page therefore displays actual persisted robots
 * diagnostics and findings, and provides a link to the
 * live robots.txt file when the audit website is known.
 *
 * It does not fabricate:
 * - Robots policy reports.
 * - User-agent groups.
 * - Allow/Disallow directives.
 * - Blocked URL counts.
 * - Crawl-delay values.
 * - Historical robots.txt content.
 */

import {
  useMemo,
  useState,
  type ReactNode,
} from 'react';

import {
  useQuery,
} from '@tanstack/react-query';

import {
  AlertCircle,
  AlertTriangle,
  CheckCircle2,
  ChevronLeft,
  ChevronRight,
  ExternalLink,
  FileCode2,
  FileText,
  Globe,
  Info,
  Loader2,
  RefreshCw,
  Search,
  Shield,
  ShieldAlert,
  ShieldCheck,
  X,
} from 'lucide-react';

import {
  apiRequest,
  auditApi,
} from '../../lib/api-client';

// ============================================================
// CONSTANTS
// ============================================================

const QUERY_KEY = ['robots-dashboard'] as const;

const PAGE_SIZE_OPTIONS = [
  25,
  50,
  100,
  250,
  500,
] as const;

type DashboardTab =
  | 'diagnostics'
  | 'findings';

// ============================================================
// TYPES
// ============================================================

type JsonRecord = Record<string, unknown>;

interface AuditRecord {
  audit_id: string;
  target?: string | null;
  normalized_site?: string | null;
  status?: string | null;
  created_at?: string | null;
  archived?: boolean;
}

interface PaginatedResponse<T> {
  audit_id?: string;
  items: T[];
  total: number;
  limit: number;
  offset: number;
  has_more: boolean;
}

interface DiagnosticRecord extends JsonRecord {
  diagnostic_id?: string;
  audit_id?: string;
  category?: string;
  stage?: string;
  code?: string;
  severity?: string;
  status?: string;
  operation_outcome?: string;
  message?: string;
  title?: string;
  source?: string;
  extractor?: string;
  error_type?: string;
  url?: string;
  blocked?: boolean;
  partial?: boolean;
  retryable?: boolean;
  occurrence_count?: number;
  first_seen_at?: string;
  last_seen_at?: string;
  created_at?: string;
  details?: unknown;
}

interface FindingRecord extends JsonRecord {
  finding_id?: string;
  rule_id?: string;
  category_id?: string;
  finding_type?: string;
  severity?: string;
  priority?: string;
  status?: string;
  title?: string;
  description?: string;
  recommendation?: unknown;
  affected_url?: string;
  url?: string;
  source?: string;
  evidence?: unknown;
  created_at?: string;
}

interface InspectionRecord {
  title: string;
  subtitle: string;
  record: JsonRecord;
}

// ============================================================
// HELPERS
// ============================================================

function getText(
  value: unknown,
): string | null {
  if (
    typeof value === 'string' &&
    value.trim().length > 0
  ) {
    return value.trim();
  }

  return null;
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

  return new Intl.NumberFormat().format(value);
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

/**
 * Resolve the website origin without accepting
 * javascript:, data: or other unsafe protocols.
 *
 * The resulting robots.txt URL is a LIVE website URL,
 * not a stored historical audit artifact.
 */
function getLiveRobotsUrl(
  audit: AuditRecord | undefined,
): string | null {
  if (!audit) {
    return null;
  }

  const target =
    getText(audit.normalized_site) ??
    getText(audit.target);

  if (!target) {
    return null;
  }

  try {
    const candidate =
      /^[a-z][a-z\d+.-]*:\/\//i.test(target)
        ? target
        : `https://${target}`;

    const parsed = new URL(candidate);

    if (
      parsed.protocol !== 'http:' &&
      parsed.protocol !== 'https:'
    ) {
      return null;
    }

    return new URL(
      '/robots.txt',
      parsed.origin,
    ).href;
  } catch {
    return null;
  }
}

function getDiagnosticIdentity(
  diagnostic: DiagnosticRecord,
  index: number,
): string {
  return (
    getText(diagnostic.diagnostic_id) ??
    [
      getText(diagnostic.code) ?? 'diagnostic',
      getText(diagnostic.url) ?? 'unknown-url',
      index,
    ].join('-')
  );
}

function getFindingIdentity(
  finding: FindingRecord,
  index: number,
): string {
  return (
    getText(finding.finding_id) ??
    [
      getText(finding.rule_id) ?? 'finding',
      getText(finding.affected_url) ?? 'unknown-url',
      index,
    ].join('-')
  );
}

function getDiagnosticUrl(
  diagnostic: DiagnosticRecord,
): string {
  return (
    getText(diagnostic.url) ??
    'No URL recorded'
  );
}

function getFindingUrl(
  finding: FindingRecord,
): string {
  return (
    getText(finding.affected_url) ??
    getText(finding.url) ??
    'No affected URL recorded'
  );
}

function getDiagnosticMessage(
  diagnostic: DiagnosticRecord,
): string {
  return (
    getText(diagnostic.message) ??
    getText(diagnostic.title) ??
    'No diagnostic message recorded.'
  );
}

// ============================================================
// REUSABLE UI COMPONENTS
// ============================================================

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

        <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-blue-50 text-blue-600">
          {icon}
        </div>
      </div>

      <p className="mt-3 text-[11px] leading-5 text-slate-500">
        {description}
      </p>
    </div>
  );
}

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

function LoadingState() {
  return (
    <div
      role="status"
      className="flex min-h-48 items-center justify-center gap-2 text-xs text-slate-500"
    >
      <Loader2
        size={18}
        className="animate-spin"
      />

      Loading robots audit records...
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
    <div className="flex min-h-48 flex-col items-center justify-center px-6 py-10 text-center">
      <div className="flex h-12 w-12 items-center justify-center rounded-xl bg-slate-100 text-slate-500">
        {icon ?? <Shield size={22} />}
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
            Unable to retrieve audit records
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

function SeverityBadge({
  value,
}: {
  value: unknown;
}) {
  const severity =
    getText(value)?.toLowerCase() ?? '';

  let classes =
    'bg-slate-100 text-slate-600';

  if (
    severity === 'critical' ||
    severity === 'high'
  ) {
    classes = 'bg-red-50 text-red-700';
  } else if (severity === 'medium') {
    classes = 'bg-amber-50 text-amber-700';
  } else if (severity === 'low') {
    classes = 'bg-blue-50 text-blue-700';
  } else if (
    severity === 'info' ||
    severity === 'informational'
  ) {
    classes = 'bg-slate-100 text-slate-600';
  }

  return (
    <span
      className={[
        'inline-flex rounded-full px-2.5 py-1',
        'text-[10px] font-semibold',
        classes,
      ].join(' ')}
    >
      {formatLabel(value)}
    </span>
  );
}

function BooleanBadge({
  value,
  trueLabel,
  falseLabel,
}: {
  value: boolean | undefined;
  trueLabel: string;
  falseLabel: string;
}) {
  if (typeof value !== 'boolean') {
    return (
      <span className="rounded-full bg-slate-100 px-2.5 py-1 text-[10px] text-slate-500">
        Unknown
      </span>
    );
  }

  return (
    <span
      className={[
        'rounded-full px-2.5 py-1 text-[10px] font-semibold',
        value
          ? 'bg-amber-50 text-amber-700'
          : 'bg-green-50 text-green-700',
      ].join(' ')}
    >
      {value ? trueLabel : falseLabel}
    </span>
  );
}

function SafeUrl({
  value,
}: {
  value: string;
}) {
  let href: string | null = null;

  try {
    const parsed = new URL(value);

    if (
      parsed.protocol === 'http:' ||
      parsed.protocol === 'https:'
    ) {
      href = parsed.href;
    }
  } catch {
    href = null;
  }

  if (!href) {
    return (
      <span className="break-all text-xs text-slate-500">
        {value}
      </span>
    );
  }

  return (
    <a
      href={href}
      target="_blank"
      rel="noopener noreferrer"
      title={value}
      className="break-all text-xs text-blue-700 hover:underline"
    >
      {value}
    </a>
  );
}

// ============================================================
// LIVE ROBOTS.TXT CARD
// ============================================================

function LiveRobotsCard({
  audit,
}: {
  audit: AuditRecord | undefined;
}) {
  const robotsUrl = getLiveRobotsUrl(audit);

  return (
    <section className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
      <div className="flex items-start gap-3">
        <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-blue-50 text-blue-600">
          <Globe size={20} />
        </div>

        <div className="min-w-0 flex-1">
          <h2 className="text-sm font-semibold text-slate-900">
            Website robots.txt
          </h2>

          <p className="mt-1 text-xs leading-5 text-slate-500">
            Open the current robots.txt file for the selected
            website in a separate browser tab.
          </p>

          {robotsUrl ? (
            <>
              <div className="mt-3 break-all rounded-lg bg-slate-50 p-3 text-xs text-slate-600">
                {robotsUrl}
              </div>

              <a
                href={robotsUrl}
                target="_blank"
                rel="noopener noreferrer"
                className="mt-4 inline-flex h-9 items-center gap-2 rounded-lg bg-blue-600 px-3 text-xs font-semibold text-white hover:bg-blue-700"
              >
                <ExternalLink size={14} />

                Open live robots.txt
              </a>
            </>
          ) : (
            <div className="mt-3 rounded-lg bg-slate-50 p-3 text-xs text-slate-500">
              A valid HTTP or HTTPS website URL is not available
              for this audit.
            </div>
          )}
        </div>
      </div>

      <div className="mt-4 flex items-start gap-2 border-t border-slate-100 pt-4">
        <Info
          size={14}
          className="mt-0.5 shrink-0 text-amber-600"
        />

        <p className="text-[11px] leading-5 text-slate-500">
          This link opens the website's current live robots.txt.
          It is not a historical copy from the selected audit.
          Its contents and HTTP status have not been verified
          by the archived audit API.
        </p>
      </div>
    </section>
  );
}

// ============================================================
// BACKEND INTEGRATION NOTICE
// ============================================================

function IntegrationNotice() {
  return (
    <section className="rounded-xl border border-amber-200 bg-amber-50/60 p-5">
      <div className="flex items-start gap-3">
        <ShieldAlert
          size={19}
          className="mt-0.5 shrink-0 text-amber-700"
        />

        <div className="min-w-0">
          <h2 className="text-sm font-semibold text-amber-900">
            Robots policy API integration required
          </h2>

          <p className="mt-2 text-xs leading-6 text-amber-800">
            The existing Python RobotsManager already supports
            robots.txt retrieval, parsing, user-agent group
            selection, Allow and Disallow matching, Crawl-delay,
            Request-rate and evidence-backed URL permission
            decisions.
          </p>

          <div className="mt-3 rounded-lg border border-amber-200 bg-white/70 p-3">
            <p className="text-[10px] font-semibold uppercase tracking-wide text-amber-900">
              Existing engine
            </p>

            <code className="mt-2 block break-all text-xs text-slate-700">
              crawler/robots.py
            </code>

            <p className="mt-3 text-[10px] font-semibold uppercase tracking-wide text-amber-900">
              Required backend integration
            </p>

            <ul className="mt-2 space-y-2 text-[11px] leading-5 text-slate-700">
              <li>
                1. Instantiate and configure RobotsManager
                within the audit lifecycle.
              </li>

              <li>
                2. Connect RobotsManager to URLDiscovery and
                the crawl permission checks.
              </li>

              <li>
                3. Persist the retrieved robots policy and
                original content against the audit.
              </li>

              <li>
                4. Expose archived robots reports through
                a dedicated FastAPI endpoint.
              </li>

              <li>
                5. Expose user-agent groups, directives,
                sitemap declarations and policy decisions.
              </li>

              <li>
                6. Connect the archived policy report to
                this dashboard.
              </li>
            </ul>
          </div>

          <p className="mt-3 text-[11px] leading-5 text-amber-900">
            Until that integration is complete, missing
            diagnostics do not mean that robots.txt is valid,
            that crawling is permitted, or that the website
            has no restrictions.
          </p>
        </div>
      </div>
    </section>
  );
}

// ============================================================
// DIAGNOSTICS TABLE
// ============================================================

function DiagnosticsTable({
  diagnostics,
  onInspect,
}: {
  diagnostics: DiagnosticRecord[];
  onInspect: (record: InspectionRecord) => void;
}) {
  if (diagnostics.length === 0) {
    return (
      <EmptyState
        title="No persisted robots diagnostics"
        description="The diagnostics API returned no matching records. This does not establish that robots.txt retrieval, parsing or permission checks succeeded."
        icon={<ShieldCheck size={22} />}
      />
    );
  }

  return (
    <div className="overflow-x-auto">
      <table className="w-full min-w-[1000px] border-collapse text-left">
        <thead className="bg-slate-50">
          <tr className="border-b border-slate-200">
            {[
              'Diagnostic',
              'Severity',
              'Stage',
              'Status',
              'Blocked',
              'Retryable',
              'URL',
              'Evidence',
            ].map((heading) => (
              <th
                key={heading}
                scope="col"
                className="px-4 py-3 text-[10px] font-semibold uppercase tracking-wide text-slate-500"
              >
                {heading}
              </th>
            ))}
          </tr>
        </thead>

        <tbody className="divide-y divide-slate-100">
          {diagnostics.map((diagnostic, index) => (
            <tr
              key={getDiagnosticIdentity(
                diagnostic,
                index,
              )}
              className="align-top hover:bg-slate-50"
            >
              <td className="max-w-[280px] px-4 py-3">
                <p className="text-xs font-semibold text-slate-800">
                  {formatLabel(diagnostic.code)}
                </p>

                <p className="mt-1 text-[11px] leading-5 text-slate-500">
                  {getDiagnosticMessage(diagnostic)}
                </p>

                {diagnostic.occurrence_count !== undefined && (
                  <p className="mt-1 text-[10px] text-slate-400">
                    Occurrences:{' '}
                    {formatNumber(
                      diagnostic.occurrence_count,
                    )}
                  </p>
                )}
              </td>

              <td className="px-4 py-3">
                <SeverityBadge
                  value={diagnostic.severity}
                />
              </td>

              <td className="px-4 py-3 text-xs text-slate-600">
                {formatLabel(diagnostic.stage)}
              </td>

              <td className="px-4 py-3 text-xs text-slate-600">
                {formatLabel(
                  diagnostic.operation_outcome ??
                  diagnostic.status,
                )}
              </td>

              <td className="px-4 py-3">
                <BooleanBadge
                  value={diagnostic.blocked}
                  trueLabel="Blocked"
                  falseLabel="Not blocked"
                />
              </td>

              <td className="px-4 py-3">
                <BooleanBadge
                  value={diagnostic.retryable}
                  trueLabel="Retryable"
                  falseLabel="Not retryable"
                />
              </td>

              <td className="max-w-[220px] px-4 py-3">
                <SafeUrl
                  value={getDiagnosticUrl(diagnostic)}
                />
              </td>

              <td className="px-4 py-3">
                <button
                  type="button"
                  onClick={() =>
                    onInspect({
                      title:
                        getText(diagnostic.code) ??
                        'Robots diagnostic',
                      subtitle:
                        getDiagnosticUrl(diagnostic),
                      record: diagnostic,
                    })
                  }
                  className="rounded-md border border-slate-200 bg-white px-3 py-1.5 text-xs font-medium text-blue-700 hover:bg-blue-50"
                >
                  Inspect
                </button>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

// ============================================================
// FINDINGS TABLE
// ============================================================

function FindingsTable({
  findings,
  onInspect,
}: {
  findings: FindingRecord[];
  onInspect: (record: InspectionRecord) => void;
}) {
  if (findings.length === 0) {
    return (
      <EmptyState
        title="No matching robots-related findings"
        description="No finding records matching the current search were returned. This does not establish that all robots.txt checks passed."
        icon={<FileText size={22} />}
      />
    );
  }

  return (
    <div className="overflow-x-auto">
      <table className="w-full min-w-[950px] border-collapse text-left">
        <thead className="bg-slate-50">
          <tr className="border-b border-slate-200">
            {[
              'Rule',
              'Finding',
              'Classification',
              'Severity',
              'Priority',
              'Affected URL',
              'Evidence',
            ].map((heading) => (
              <th
                key={heading}
                scope="col"
                className="px-4 py-3 text-[10px] font-semibold uppercase tracking-wide text-slate-500"
              >
                {heading}
              </th>
            ))}
          </tr>
        </thead>

        <tbody className="divide-y divide-slate-100">
          {findings.map((finding, index) => (
            <tr
              key={getFindingIdentity(
                finding,
                index,
              )}
              className="align-top hover:bg-slate-50"
            >
              <td className="px-4 py-3 text-xs font-semibold text-slate-700">
                {finding.rule_id ?? 'Unknown'}
              </td>

              <td className="max-w-[260px] px-4 py-3">
                <p className="text-xs font-semibold text-slate-800">
                  {finding.title ??
                    'Persisted audit finding'}
                </p>

                <p className="mt-1 text-[11px] leading-5 text-slate-500">
                  {finding.description ??
                    'See the original finding evidence.'}
                </p>
              </td>

              <td className="px-4 py-3 text-xs text-slate-600">
                {formatLabel(finding.finding_type)}
              </td>

              <td className="px-4 py-3">
                <SeverityBadge
                  value={finding.severity}
                />
              </td>

              <td className="px-4 py-3">
                <SeverityBadge
                  value={finding.priority}
                />
              </td>

              <td className="max-w-[240px] px-4 py-3">
                <SafeUrl value={getFindingUrl(finding)} />
              </td>

              <td className="px-4 py-3">
                <button
                  type="button"
                  onClick={() =>
                    onInspect({
                      title:
                        finding.title ??
                        'Robots-related finding',
                      subtitle:
                        finding.rule_id ??
                        'Original finding record',
                      record: finding,
                    })
                  }
                  className="rounded-md border border-slate-200 bg-white px-3 py-1.5 text-xs font-medium text-blue-700 hover:bg-blue-50"
                >
                  Inspect
                </button>
              </td>
            </tr>
          ))}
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
  hasMore,
  disabled,
  onOffsetChange,
  onLimitChange,
}: {
  total: number;
  limit: number;
  offset: number;
  hasMore: boolean;
  disabled: boolean;
  onOffsetChange: (offset: number) => void;
  onLimitChange: (limit: number) => void;
}) {
  const currentPage =
    Math.floor(offset / limit) + 1;

  const totalPages = Math.max(
    1,
    Math.ceil(total / limit),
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
          </strong>
        </p>

        <label className="flex items-center gap-2 text-[10px] text-slate-500">
          Per page

          <select
            value={limit}
            disabled={disabled}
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
          disabled={disabled || offset === 0}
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
          disabled={disabled || !hasMore}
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
// EVIDENCE INSPECTOR
// ============================================================

function EvidenceInspector({
  inspection,
  onClose,
}: {
  inspection: InspectionRecord;
  onClose: () => void;
}) {
  return (
    <section
      aria-label="Robots evidence inspector"
      className="overflow-hidden rounded-xl border border-slate-200 bg-white shadow-sm"
    >
      <header className="flex items-start justify-between gap-3 border-b border-slate-200 p-5">
        <div className="min-w-0">
          <p className="text-[10px] font-semibold uppercase tracking-wide text-blue-600">
            Original archived evidence
          </p>

          <h2 className="mt-2 text-sm font-semibold text-slate-900">
            {inspection.title}
          </h2>

          <p className="mt-1 break-all text-xs text-slate-500">
            {inspection.subtitle}
          </p>
        </div>

        <button
          type="button"
          aria-label="Close evidence inspector"
          onClick={onClose}
          className="flex h-8 w-8 shrink-0 items-center justify-center rounded-md border border-slate-200 text-slate-500 hover:bg-slate-50"
        >
          <X size={16} />
        </button>
      </header>

      <div className="p-4">
        <pre className="max-h-[600px] overflow-auto whitespace-pre-wrap break-all rounded-lg bg-slate-950 p-4 font-mono text-[11px] leading-6 text-slate-100">
          {JSON.stringify(
            inspection.record,
            null,
            2,
          )}
        </pre>
      </div>
    </section>
  );
}

// ============================================================
// MAIN PAGE
// ============================================================

export function RobotsPage() {
  // ----------------------------------------------------------
  // AUDIT SELECTION
  // ----------------------------------------------------------

  const [selectedAuditId, setSelectedAuditId] =
    useState('');

  // ----------------------------------------------------------
  // TABS
  // ----------------------------------------------------------

  const [activeTab, setActiveTab] =
    useState<DashboardTab>('diagnostics');

  // ----------------------------------------------------------
  // SEARCH
  // ----------------------------------------------------------

  const [search, setSearch] =
    useState('robots');

  const [appliedSearch, setAppliedSearch] =
    useState('robots');

  // ----------------------------------------------------------
  // FILTERS
  // ----------------------------------------------------------

  const [severity, setSeverity] =
    useState('');

  // ----------------------------------------------------------
  // PAGINATION
  // ----------------------------------------------------------

  const [limit, setLimit] =
    useState<number>(50);

  const [offset, setOffset] =
    useState(0);

  // ----------------------------------------------------------
  // EVIDENCE INSPECTOR
  // ----------------------------------------------------------

  const [inspection, setInspection] =
    useState<InspectionRecord | null>(null);

  // ----------------------------------------------------------
  // AUDITS QUERY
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
  // DIAGNOSTICS QUERY
  //
  // Exact backend-supported filters:
  // category, severity, search, limit, offset.
  // ----------------------------------------------------------

  const diagnosticsQuery = useQuery({
    queryKey: [
      ...QUERY_KEY,
      activeAuditId,
      'diagnostics',
      severity,
      appliedSearch,
      limit,
      offset,
    ],

    queryFn: ({ signal }) =>
      apiRequest<
        PaginatedResponse<DiagnosticRecord>
      >(
        `/audits/${encodeURIComponent(activeAuditId)}/diagnostics`,
        {
          method: 'GET',

          query: {
            category: 'robots',

            severity:
              severity || undefined,

            search:
              appliedSearch || undefined,

            sort_by: 'first_seen_at',
            sort_order: 'desc',

            limit,
            offset,
          },

          signal,
        },
      ),

    enabled:
      Boolean(activeAuditId) &&
      activeTab === 'diagnostics',

    staleTime: 10_000,
  });

  // ----------------------------------------------------------
  // FINDINGS QUERY
  //
  // Exact backend-supported filters:
  // search, severity, limit, offset.
  // ----------------------------------------------------------

  const findingsQuery = useQuery({
    queryKey: [
      ...QUERY_KEY,
      activeAuditId,
      'findings',
      severity,
      appliedSearch,
      limit,
      offset,
    ],

    queryFn: ({ signal }) =>
      apiRequest<
        PaginatedResponse<FindingRecord>
      >(
        `/audits/${encodeURIComponent(activeAuditId)}/findings`,
        {
          method: 'GET',

          query: {
            search:
              appliedSearch || undefined,

            severity:
              severity || undefined,

            sort_by: 'created_at',
            sort_order: 'desc',

            limit,
            offset,
          },

          signal,
        },
      ),

    enabled:
      Boolean(activeAuditId) &&
      activeTab === 'findings',

    staleTime: 10_000,
  });

  // ----------------------------------------------------------
  // CURRENT DATA
  // ----------------------------------------------------------

  const diagnostics =
    diagnosticsQuery.data?.items ?? [];

  const findings =
    findingsQuery.data?.items ?? [];

  const diagnosticTotal =
    diagnosticsQuery.data?.total ?? 0;

  const findingTotal =
    findingsQuery.data?.total ?? 0;

  const activeQuery =
    activeTab === 'diagnostics'
      ? diagnosticsQuery
      : findingsQuery;

  const activeTotal =
    activeTab === 'diagnostics'
      ? diagnosticTotal
      : findingTotal;

  // ----------------------------------------------------------
  // CURRENT DIAGNOSTIC STATISTICS
  //
  // These values describe the currently loaded page only.
  // ----------------------------------------------------------

  const diagnosticStatistics = useMemo(
    () => ({
      loaded: diagnostics.length,

      blocked: diagnostics.filter(
        (item) => item.blocked === true,
      ).length,

      retryable: diagnostics.filter(
        (item) => item.retryable === true,
      ).length,

      partial: diagnostics.filter(
        (item) => item.partial === true,
      ).length,
    }),
    [diagnostics],
  );

  // ----------------------------------------------------------
  // EVENT HANDLERS
  // ----------------------------------------------------------

  function resetPosition() {
    setOffset(0);
    setInspection(null);
  }

  function handleAuditChange(
    auditId: string,
  ) {
    setSelectedAuditId(auditId);
    resetPosition();
  }

  function handleTabChange(
    tab: DashboardTab,
  ) {
    setActiveTab(tab);
    setSeverity('');
    setOffset(0);
    setInspection(null);

    if (tab === 'diagnostics') {
      setSearch('robots');
      setAppliedSearch('robots');
    } else {
      setSearch('robots');
      setAppliedSearch('robots');
    }
  }

  function handleSearch(
    event: React.FormEvent<HTMLFormElement>,
  ) {
    event.preventDefault();

    setAppliedSearch(search.trim());
    resetPosition();
  }

  function handleClearFilters() {
    setSearch('robots');
    setAppliedSearch('robots');
    setSeverity('');
    resetPosition();
  }

  function handleRefresh() {
    void auditsQuery.refetch();

    if (activeAuditId) {
      void activeQuery.refetch();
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
    resetPosition();
  }

  // ----------------------------------------------------------
  // LOADING STATE
  // ----------------------------------------------------------

  if (
    auditsQuery.isLoading &&
    !auditsQuery.data
  ) {
    return (
      <main className="mx-auto w-full max-w-[1600px] space-y-6 p-5 sm:p-6 lg:p-8">
        <div className="h-8 w-48 animate-pulse rounded bg-slate-200" />

        <div className="h-36 animate-pulse rounded-xl bg-slate-100" />

        <div className="h-56 animate-pulse rounded-xl bg-slate-100" />
      </main>
    );
  }

  // ----------------------------------------------------------
  // AUDIT ERROR STATE
  // ----------------------------------------------------------

  if (
    auditsQuery.isError &&
    !auditsQuery.data
  ) {
    return (
      <main className="mx-auto w-full max-w-[1600px] space-y-5 p-5 sm:p-6 lg:p-8">
        <h1 className="text-2xl font-semibold text-slate-900">
          Robots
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

  // ----------------------------------------------------------
  // MAIN PAGE
  // ----------------------------------------------------------

  return (
    <main className="mx-auto w-full max-w-[1600px] space-y-6 p-5 sm:p-6 lg:p-8">

      {/* HEADER */}

      <header className="flex flex-col justify-between gap-4 sm:flex-row sm:items-start">
        <div className="flex items-center gap-3">
          <div className="flex h-11 w-11 items-center justify-center rounded-xl bg-blue-50 text-blue-600">
            <Shield size={22} />
          </div>

          <div>
            <h1 className="text-2xl font-semibold tracking-tight text-slate-900">
              Robots
            </h1>

            <p className="mt-1 text-xs text-slate-500">
              Inspect robots.txt diagnostics, crawl restrictions
              and persisted audit findings.
            </p>
          </div>
        </div>

        <button
          type="button"
          onClick={handleRefresh}
          disabled={
            auditsQuery.isFetching ||
            activeQuery.isFetching
          }
          className="inline-flex h-9 items-center justify-center gap-2 rounded-lg border border-slate-200 bg-white px-3 text-xs font-medium text-slate-600 hover:bg-slate-50 disabled:cursor-not-allowed disabled:opacity-50"
        >
          <RefreshCw
            size={14}
            className={
              auditsQuery.isFetching ||
              activeQuery.isFetching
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
          description="Choose the archived website audit whose robots information you want to inspect."
        />

        {audits.length === 0 ? (
          <EmptyState
            title="No saved audits available"
            description="Create an audit before inspecting robots information."
          />
        ) : (
          <>
            <label
              htmlFor="robots-audit-select"
              className="mb-2 block text-xs font-semibold text-slate-700"
            >
              Website audit
            </label>

            <select
              id="robots-audit-select"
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
                <div className="min-w-0">
                  <p className="text-[10px] font-medium uppercase tracking-wide text-slate-400">
                    Current website
                  </p>

                  <p className="mt-1 break-all text-xs font-semibold text-slate-700">
                    {getAuditLabel(selectedAudit)}
                  </p>
                </div>

                <span className="rounded-full bg-slate-100 px-2.5 py-1 text-[10px] font-medium text-slate-600">
                  {formatLabel(selectedAudit.status)}
                </span>
              </div>
            )}
          </>
        )}
      </section>

      {/* SELECTED AUDIT CONTENT */}

      {activeAuditId && (
        <>
          {/* LIVE ROBOTS.TXT */}

          <LiveRobotsCard
            audit={selectedAudit}
          />

          {/* BACKEND NOTICE */}

          <IntegrationNotice />

          {/* DIAGNOSTIC METRICS */}

          {activeTab === 'diagnostics' && (
            <section>
              <SectionHeader
                title="Robots diagnostic coverage"
                description="These statistics describe the currently loaded diagnostic records, not the total number of blocked website URLs."
              />

              <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
                <MetricCard
                  label="Total matching diagnostics"
                  value={formatNumber(
                    diagnosticTotal,
                  )}
                  description="Total robots-category diagnostics matching the server filters."
                  icon={<FileCode2 size={20} />}
                />

                <MetricCard
                  label="Loaded diagnostics"
                  value={formatNumber(
                    diagnosticStatistics.loaded,
                  )}
                  description="Records currently loaded on this page."
                  icon={<FileText size={20} />}
                />

                <MetricCard
                  label="Blocked operations"
                  value={formatNumber(
                    diagnosticStatistics.blocked,
                  )}
                  description="Currently loaded diagnostics explicitly marked blocked."
                  icon={<ShieldAlert size={20} />}
                />

                <MetricCard
                  label="Retryable operations"
                  value={formatNumber(
                    diagnosticStatistics.retryable,
                  )}
                  description="Currently loaded diagnostics explicitly marked retryable."
                  icon={<RefreshCw size={20} />}
                />
              </div>
            </section>
          )}

          {/* FINDINGS METRICS */}

          {activeTab === 'findings' && (
            <section>
              <SectionHeader
                title="Robots-related findings"
                description="Persisted findings returned by the existing findings API. Classification and severity are preserved."
              />

              <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
                <MetricCard
                  label="Matching findings"
                  value={formatNumber(
                    findingTotal,
                  )}
                  description="Total finding records matching the current server-side search and severity filters."
                  icon={<FileText size={20} />}
                />

                <MetricCard
                  label="Loaded findings"
                  value={formatNumber(
                    findings.length,
                  )}
                  description="Finding records currently displayed on this page."
                  icon={<ShieldCheck size={20} />}
                />
              </div>
            </section>
          )}

          {/* TABS */}

          <nav
            aria-label="Robots dashboard sections"
            className="flex flex-wrap gap-2 border-b border-slate-200 pb-3"
          >
            <button
              type="button"
              aria-pressed={
                activeTab === 'diagnostics'
              }
              onClick={() =>
                handleTabChange('diagnostics')
              }
              className={[
                'rounded-lg px-4 py-2.5 text-xs font-semibold',
                activeTab === 'diagnostics'
                  ? 'bg-blue-600 text-white'
                  : 'bg-white text-slate-600 hover:bg-slate-100',
              ].join(' ')}
            >
              Robots diagnostics
            </button>

            <button
              type="button"
              aria-pressed={
                activeTab === 'findings'
              }
              onClick={() =>
                handleTabChange('findings')
              }
              className={[
                'rounded-lg px-4 py-2.5 text-xs font-semibold',
                activeTab === 'findings'
                  ? 'bg-blue-600 text-white'
                  : 'bg-white text-slate-600 hover:bg-slate-100',
              ].join(' ')}
            >
              Audit findings
            </button>
          </nav>

          {/* FILTERS */}

          <section className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
            <div className="mb-4 flex items-center justify-between gap-3">
              <div>
                <h2 className="text-sm font-semibold text-slate-900">
                  Search and filters
                </h2>

                <p className="mt-1 text-[10px] text-slate-500">
                  Filter the persisted records returned by the API.
                </p>
              </div>

              <button
                type="button"
                onClick={handleClearFilters}
                className="text-[11px] font-medium text-blue-600 hover:underline"
              >
                Reset filters
              </button>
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
                  placeholder={
                    activeTab === 'diagnostics'
                      ? 'Search robots diagnostics...'
                      : 'Search robots-related findings...'
                  }
                  aria-label="Search robots audit records"
                  className="h-10 w-full rounded-lg border border-slate-200 pl-9 pr-3 text-xs text-slate-700 outline-none focus:border-blue-400 focus:ring-2 focus:ring-blue-100"
                />
              </div>

              <button
                type="submit"
                className="h-10 rounded-lg bg-blue-600 px-5 text-xs font-semibold text-white hover:bg-blue-700"
              >
                Search
              </button>
            </form>

            <div className="mt-3 max-w-sm">
              <label
                htmlFor="robots-severity"
                className="mb-1.5 block text-[10px] font-semibold text-slate-500"
              >
                Severity
              </label>

              <select
                id="robots-severity"
                value={severity}
                onChange={(event) => {
                  setSeverity(event.target.value);
                  resetPosition();
                }}
                className="h-10 w-full rounded-lg border border-slate-200 bg-white px-3 text-xs text-slate-700 outline-none focus:border-blue-400"
              >
                <option value="">
                  All severities
                </option>

                <option value="critical">
                  Critical
                </option>

                <option value="high">
                  High
                </option>

                <option value="medium">
                  Medium
                </option>

                <option value="low">
                  Low
                </option>

                <option value="info">
                  Informational
                </option>
              </select>
            </div>
          </section>

          {/* RECORD TABLE */}

          <section className="overflow-hidden rounded-xl border border-slate-200 bg-white shadow-sm">
            <header className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-200 p-4">
              <div>
                <h2 className="text-sm font-semibold text-slate-900">
                  {activeTab === 'diagnostics'
                    ? 'Robots diagnostics'
                    : 'Robots-related audit findings'}
                </h2>

                <p className="mt-1 text-[10px] text-slate-500">
                  {activeTab === 'diagnostics'
                    ? 'Operational and retrieval diagnostics from the diagnostics repository.'
                    : 'SEO findings and observations from the findings repository.'}
                </p>
              </div>

              {activeQuery.isFetching && (
                <span className="inline-flex items-center gap-2 text-[10px] text-slate-500">
                  <Loader2
                    size={12}
                    className="animate-spin"
                  />

                  Updating
                </span>
              )}
            </header>

            {activeQuery.isLoading ? (
              <LoadingState />
            ) : activeQuery.isError ? (
              <ErrorState
                error={activeQuery.error}
                onRetry={() => {
                  void activeQuery.refetch();
                }}
              />
            ) : (
              <>
                {activeTab === 'diagnostics' && (
                  <DiagnosticsTable
                    diagnostics={diagnostics}
                    onInspect={setInspection}
                  />
                )}

                {activeTab === 'findings' && (
                  <FindingsTable
                    findings={findings}
                    onInspect={setInspection}
                  />
                )}

                {activeQuery.data && (
                  <Pagination
                    total={activeTotal}
                    limit={limit}
                    offset={offset}
                    hasMore={
                      activeQuery.data.has_more
                    }
                    disabled={
                      activeQuery.isFetching
                    }
                    onOffsetChange={(value) => {
                      setOffset(value);
                      setInspection(null);
                    }}
                    onLimitChange={
                      handleLimitChange
                    }
                  />
                )}
              </>
            )}
          </section>

          {/* EVIDENCE INSPECTOR */}

          {inspection && (
            <EvidenceInspector
              inspection={inspection}
              onClose={() =>
                setInspection(null)
              }
            />
          )}

          {/* BACKEND ENGINE CAPABILITIES */}

          <section className="rounded-xl border border-slate-200 bg-white p-5">
            <SectionHeader
              title="Existing RobotsManager capabilities"
              description="These capabilities are implemented in crawler/robots.py. Their availability as archived dashboard data still requires application and API integration."
            />

            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 xl:grid-cols-3">
              {[
                {
                  title: 'Robots.txt retrieval',
                  description:
                    'Retrieve robots.txt and handle redirects, HTTP errors and network failures.',
                },
                {
                  title: 'User-agent groups',
                  description:
                    'Parse user-agent groups and select applicable crawler policies.',
                },
                {
                  title: 'Allow and Disallow',
                  description:
                    'Parse and evaluate path rules with wildcard and end-anchor support.',
                },
                {
                  title: 'Rule precedence',
                  description:
                    'Evaluate matching rules by specificity, with Allow winning equal-specificity ties.',
                },
                {
                  title: 'Crawl-delay',
                  description:
                    'Parse the applicable Crawl-delay extension.',
                },
                {
                  title: 'Request-rate',
                  description:
                    'Parse requests-per-time-interval extensions.',
                },
                {
                  title: 'Sitemap declarations',
                  description:
                    'Extract Sitemap directives from robots.txt.',
                },
                {
                  title: 'Policy caching',
                  description:
                    'Cache robots policies to avoid unnecessary requests.',
                },
                {
                  title: 'Permission decisions',
                  description:
                    'Return evidence-backed allowed, disallowed or unknown decisions.',
                },
              ].map((item) => (
                <div
                  key={item.title}
                  className="rounded-lg border border-slate-100 bg-slate-50/70 p-3"
                >
                  <div className="flex items-center gap-2">
                    <CheckCircle2
                      size={14}
                      className="shrink-0 text-green-600"
                    />

                    <h3 className="text-xs font-semibold text-slate-800">
                      {item.title}
                    </h3>
                  </div>

                  <p className="mt-2 text-[11px] leading-5 text-slate-500">
                    {item.description}
                  </p>
                </div>
              ))}
            </div>
          </section>

          {/* DATA INTEGRITY NOTICE */}

          <section className="rounded-xl border border-blue-200 bg-blue-50/50 p-4">
            <div className="flex items-start gap-3">
              <Info
                size={16}
                className="mt-0.5 shrink-0 text-blue-600"
              />

              <div>
                <h3 className="text-xs font-semibold text-blue-900">
                  Robots policy and page indexability are different signals
                </h3>

                <p className="mt-1 text-[11px] leading-5 text-blue-800">
                  A robots.txt Disallow rule controls crawler
                  access to a URL. It does not itself establish
                  that the page is noindex. Page-level robots
                  meta directives and X-Robots-Tag headers are
                  separate signals and must be evaluated
                  independently.
                </p>
              </div>
            </div>
          </section>
        </>
      )}

      {/* FOOTER */}

      <footer className="flex flex-wrap items-center justify-between gap-3 border-t border-slate-200 pt-4">
        <div className="flex items-center gap-2 text-[10px] text-slate-400">
          <Shield size={13} />

          Robots.txt · Crawl permissions · Audit evidence
        </div>

        <span className="text-[10px] text-slate-400">
          SEO Auditor · Robots
        </span>
      </footer>
    </main>
  );
}

export default RobotsPage;
