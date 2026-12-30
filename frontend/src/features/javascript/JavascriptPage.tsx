
/**
 * SEO Auditor - JavaScript Rendering Dashboard
 *
 * File:
 * frontend/src/features/javascript/JavascriptPage.tsx
 *
 * Phase 9 - Dashboard feature implementation.
 *
 * Existing backend integration:
 * - crawler/renderer.py
 * - extraction/page_data.py
 * - extraction/technical.py
 * - api/routes/pages.py
 * - storage/repositories/pages.py
 *
 * Existing API:
 * - GET /api/audits
 * - GET /api/audits/{audit_id}/pages
 * - GET /api/audits/{audit_id}/pages/{page_id}/profile
 *
 * Important:
 * Renderer telemetry is only displayed when it is actually
 * present in the returned page profile. Crawl-level diagnostics
 * are not falsely presented as page-level browser telemetry.
 */

import {
  useMemo,
  useState,
  type FormEvent,
} from 'react';

import {
  useQuery,
} from '@tanstack/react-query';

import {
  AlertCircle,
  AlertTriangle,
  ArrowDownUp,
  CheckCircle2,
  ChevronLeft,
  ChevronRight,
  Code2,
  FileCode2,
  FileSearch,
  Globe,
  Info,
  Loader2,
  RefreshCw,
  Search,
  ShieldAlert,
  Terminal,
  XCircle,
} from 'lucide-react';

import {
  auditApi,
  pageApi,
} from '../../lib/api-client';

// ============================================================
// CONSTANTS
// ============================================================

const QUERY_KEY = ['javascript-dashboard'] as const;

const PAGE_SIZE_OPTIONS = [
  25,
  50,
  100,
] as const;

const DEFAULT_PAGE_SIZE = 50;

// ============================================================
// TYPES
// ============================================================

type AuditRecord = {
  audit_id: string;
  target?: string | null;
  normalized_site?: string | null;
  status?: string | null;
  created_at?: string | null;
};

type PageRecord = {
  page_id: string;
  audit_id?: string;
  requested_url?: string | null;
  normalized_url?: string | null;
  final_url?: string | null;
  title?: string | null;
  http_status?: number | null;
  rendered?: boolean | null;
  source_html_available?: boolean | null;
  rendered_dom_available?: boolean | null;
  extraction_state?: string | null;
  fetched_at?: string | null;
  created_at?: string | null;
};

type PaginatedResponse<T> = {
  items: T[];
  total: number;
  limit: number;
  offset: number;
  has_more: boolean;
};

type ExtractionStatus = {
  extractor?: string;
  name?: string;
  source?: string;
  status?: string;
  state?: string;
  error_message?: string | null;
  message?: string | null;
  diagnostics?: unknown[];
};

type ProfileDiagnostic = {
  diagnostic_id?: string;
  category?: string;
  severity?: string;
  message?: string;
  stage?: string;
  source?: string;
  extractor?: string;
  page_url?: string;
  timestamp?: string;
  details?: Record<string, unknown>;
};

type PageProfile = {
  page_id?: string;
  audit_id?: string;
  requested_url?: string | null;
  normalized_url?: string | null;
  final_url?: string | null;
  title?: string | null;
  http_status?: number | null;

  rendered?: boolean;
  source_html_available?: boolean;
  rendered_dom_available?: boolean;

  extraction_status?: string;
  extraction_state?: string;

  extraction_results?: Record<string, unknown>;
  extraction_statuses?: ExtractionStatus[];

  source_results?: Record<string, unknown>;
  rendered_results?: Record<string, unknown>;

  canonical_extraction?: Record<string, unknown>;

  metadata?: Record<string, unknown>;

  diagnostics?: ProfileDiagnostic[];

  error_category?: string | null;
  error_message?: string | null;

  [key: string]: unknown;
};

type PageProfileResponse = {
  audit_id: string;
  page_id: string;
  profile: PageProfile;
};

type DatasetEntry = {
  name: string;
  sourceValue: unknown;
  renderedValue: unknown;
  sourceAvailable: boolean;
  renderedAvailable: boolean;
  identical: boolean | null;
};

type DetailTab =
  | 'overview'
  | 'datasets'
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

function getArray<T>(
  value: unknown,
): T[] {
  return Array.isArray(value)
    ? value as T[]
    : [];
}

function getBoolean(
  value: unknown,
): boolean | null {
  return typeof value === 'boolean'
    ? value
    : null;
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

  return new Intl.NumberFormat().format(value);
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

function getAuditLabel(
  audit: AuditRecord,
): string {
  return (
    getText(audit.target) ??
    getText(audit.normalized_site) ??
    audit.audit_id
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

function stableJson(
  value: unknown,
): string {
  if (value === null || typeof value !== 'object') {
    return JSON.stringify(value);
  }

  if (Array.isArray(value)) {
    return `[${value.map(stableJson).join(',')}]`;
  }

  const record = value as Record<string, unknown>;

  const keys = Object.keys(record).sort();

  return `{${keys.map(
    (key) =>
      `${JSON.stringify(key)}:${stableJson(record[key])}`,
  ).join(',')}}`;
}

function getStatusClass(
  value: unknown,
): string {
  const status = getText(value)?.toLowerCase();

  if (
    status === 'complete' ||
    status === 'success' ||
    status === 'completed' ||
    status === 'present'
  ) {
    return 'bg-green-50 text-green-700';
  }

  if (
    status === 'error' ||
    status === 'failed' ||
    status === 'failure'
  ) {
    return 'bg-red-50 text-red-700';
  }

  if (
    status === 'partial' ||
    status === 'warning' ||
    status === 'pending'
  ) {
    return 'bg-amber-50 text-amber-700';
  }

  return 'bg-slate-100 text-slate-600';
}

function getStatusIcon(
  value: boolean | null | undefined,
) {
  if (value === true) {
    return CheckCircle2;
  }

  if (value === false) {
    return XCircle;
  }

  return Info;
}

// ============================================================
// PROFILE NORMALIZATION
// ============================================================

function getNestedRecord(
  value: unknown,
  key: string,
): Record<string, unknown> {
  if (!isRecord(value)) {
    return {};
  }

  const result = value[key];

  return isRecord(result)
    ? result
    : {};
}

function getExtractionSources(
  profile: PageProfile,
) {
  const canonical = isRecord(
    profile.canonical_extraction,
  )
    ? profile.canonical_extraction
    : {};

  const extraction = isRecord(
    profile.extraction_results,
  )
    ? profile.extraction_results
    : {};

  const sourceResults =
    isRecord(profile.source_results)
      ? profile.source_results
      : isRecord(canonical.source_results)
        ? canonical.source_results
        : getNestedRecord(
            extraction,
            'source',
          );

  const renderedResults =
    isRecord(profile.rendered_results)
      ? profile.rendered_results
      : isRecord(canonical.rendered_results)
        ? canonical.rendered_results
        : getNestedRecord(
            extraction,
            'rendered',
          );

  return {
    sourceResults,
    renderedResults,
  };
}

function buildDatasetEntries(
  profile: PageProfile,
): DatasetEntry[] {
  const {
    sourceResults,
    renderedResults,
  } = getExtractionSources(profile);

  const names = Array.from(
    new Set([
      ...Object.keys(sourceResults),
      ...Object.keys(renderedResults),
    ]),
  ).sort();

  return names.map((name) => {
    const sourceAvailable =
      Object.prototype.hasOwnProperty.call(
        sourceResults,
        name,
      ) &&
      sourceResults[name] !== null &&
      sourceResults[name] !== undefined;

    const renderedAvailable =
      Object.prototype.hasOwnProperty.call(
        renderedResults,
        name,
      ) &&
      renderedResults[name] !== null &&
      renderedResults[name] !== undefined;

    let identical: boolean | null = null;

    if (
      sourceAvailable &&
      renderedAvailable
    ) {
      identical =
        stableJson(sourceResults[name]) ===
        stableJson(renderedResults[name]);
    }

    return {
      name,
      sourceValue: sourceResults[name],
      renderedValue: renderedResults[name],
      sourceAvailable,
      renderedAvailable,
      identical,
    };
  });
}

function getExtractionStatuses(
  profile: PageProfile,
): ExtractionStatus[] {
  const canonical = isRecord(
    profile.canonical_extraction,
  )
    ? profile.canonical_extraction
    : {};

  return getArray<ExtractionStatus>(
    profile.extraction_statuses ??
    canonical.extractor_statuses ??
    canonical.extraction_statuses,
  );
}

function getProfileDiagnostics(
  profile: PageProfile,
): ProfileDiagnostic[] {
  const canonical = isRecord(
    profile.canonical_extraction,
  )
    ? profile.canonical_extraction
    : {};

  return getArray<ProfileDiagnostic>(
    profile.diagnostics ??
    canonical.diagnostics,
  );
}

function getProfileUrl(
  profile: PageProfile,
): string {
  return (
    getText(profile.final_url) ??
    getText(profile.normalized_url) ??
    getText(profile.requested_url) ??
    'URL unavailable'
  );
}

// ============================================================
// UI COMPONENTS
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
  icon: React.ReactNode;
}) {
  return (
    <article className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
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
    </article>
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

function LoadingState({
  message = 'Loading JavaScript rendering information...',
}: {
  message?: string;
}) {
  return (
    <div
      role="status"
      className="flex min-h-44 items-center justify-center gap-2 text-xs text-slate-500"
    >
      <Loader2
        size={18}
        className="animate-spin"
      />

      {message}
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
  icon?: React.ReactNode;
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
            Unable to retrieve JavaScript page information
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

// ============================================================
// AVAILABILITY CARD
// ============================================================

function AvailabilityCard({
  label,
  value,
  description,
}: {
  label: string;
  value: boolean | null | undefined;
  description: string;
}) {
  const Icon = getStatusIcon(value);

  const statusText =
    value === true
      ? 'Available'
      : value === false
        ? 'Not available'
        : 'Not recorded';

  const iconClass =
    value === true
      ? 'text-green-600'
      : value === false
        ? 'text-amber-600'
        : 'text-slate-400';

  return (
    <div className="rounded-xl border border-slate-200 bg-white p-4">
      <div className="flex items-start justify-between gap-3">
        <div>
          <p className="text-xs font-semibold text-slate-800">
            {label}
          </p>

          <p className="mt-2 text-sm font-semibold text-slate-900">
            {statusText}
          </p>
        </div>

        <Icon
          size={20}
          className={iconClass}
        />
      </div>

      <p className="mt-2 text-[10px] leading-5 text-slate-500">
        {description}
      </p>
    </div>
  );
}

// ============================================================
// EXTRACTION DATASET COMPARISON
// ============================================================

function DatasetComparison({
  entry,
  onInspect,
}: {
  entry: DatasetEntry;
  onInspect: () => void;
}) {
  const comparisonLabel =
    entry.identical === null
      ? 'Comparison unavailable'
      : entry.identical
        ? 'Payloads identical'
        : 'Payloads differ';

  const comparisonClass =
    entry.identical === true
      ? 'bg-green-50 text-green-700'
      : entry.identical === false
        ? 'bg-amber-50 text-amber-700'
        : 'bg-slate-100 text-slate-600';

  return (
    <article className="rounded-lg border border-slate-200 p-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="min-w-0">
          <h3 className="text-xs font-semibold text-slate-900">
            {formatLabel(entry.name)}
          </h3>

          <p className="mt-1 text-[10px] text-slate-500">
            Extractor dataset: {entry.name}
          </p>
        </div>

        <span
          className={[
            'rounded-full px-2.5 py-1',
            'text-[10px] font-semibold',
            comparisonClass,
          ].join(' ')}
        >
          {comparisonLabel}
        </span>
      </div>

      <div className="mt-4 grid grid-cols-1 gap-3 sm:grid-cols-2">
        <div className="rounded-lg bg-slate-50 p-3">
          <p className="text-[10px] font-semibold text-slate-500">
            Source HTML
          </p>

          <p className="mt-2 text-xs font-semibold text-slate-800">
            {entry.sourceAvailable
              ? 'Extraction returned'
              : 'No result returned'}
          </p>
        </div>

        <div className="rounded-lg bg-slate-50 p-3">
          <p className="text-[10px] font-semibold text-slate-500">
            Rendered HTML
          </p>

          <p className="mt-2 text-xs font-semibold text-slate-800">
            {entry.renderedAvailable
              ? 'Extraction returned'
              : 'No result returned'}
          </p>
        </div>
      </div>

      <button
        type="button"
        onClick={onInspect}
        className="mt-4 rounded-md border border-slate-200 px-3 py-2 text-[10px] font-semibold text-blue-700 hover:bg-blue-50"
      >
        Inspect extraction payloads
      </button>
    </article>
  );
}

// ============================================================
// DATASET INSPECTOR
// ============================================================

function DatasetInspector({
  entry,
  onClose,
}: {
  entry: DatasetEntry;
  onClose: () => void;
}) {
  return (
    <section className="overflow-hidden rounded-xl border border-slate-200 bg-white shadow-sm">
      <header className="flex items-start justify-between gap-3 border-b border-slate-200 p-4">
        <div>
          <p className="text-[10px] font-semibold uppercase tracking-wide text-blue-600">
            Extraction evidence
          </p>

          <h2 className="mt-2 text-sm font-semibold text-slate-900">
            {formatLabel(entry.name)}
          </h2>
        </div>

        <button
          type="button"
          onClick={onClose}
          aria-label="Close dataset inspector"
          className="flex h-8 w-8 items-center justify-center rounded-md border border-slate-200 text-slate-500 hover:bg-slate-50"
        >
          <XCircle size={16} />
        </button>
      </header>

      <div className="grid grid-cols-1 gap-4 p-4 xl:grid-cols-2">
        <div>
          <p className="mb-2 text-xs font-semibold text-slate-800">
            Source extraction
          </p>

          <pre className="max-h-[500px] min-h-36 overflow-auto whitespace-pre-wrap break-all rounded-lg bg-slate-950 p-4 font-mono text-[10px] leading-5 text-slate-100">
            {entry.sourceAvailable
              ? safeJson(entry.sourceValue)
              : 'No source extraction payload was returned.'}
          </pre>
        </div>

        <div>
          <p className="mb-2 text-xs font-semibold text-slate-800">
            Rendered extraction
          </p>

          <pre className="max-h-[500px] min-h-36 overflow-auto whitespace-pre-wrap break-all rounded-lg bg-slate-950 p-4 font-mono text-[10px] leading-5 text-slate-100">
            {entry.renderedAvailable
              ? safeJson(entry.renderedValue)
              : 'No rendered extraction payload was returned.'}
          </pre>
        </div>
      </div>
    </section>
  );
}

// ============================================================
// EXTRACTION STATUS TABLE
// ============================================================

function ExtractionStatusTable({
  statuses,
}: {
  statuses: ExtractionStatus[];
}) {
  if (statuses.length === 0) {
    return (
      <EmptyState
        title="No extractor statuses recorded"
        description="The page profile did not return individual extractor execution statuses."
      />
    );
  }

  return (
    <div className="overflow-x-auto rounded-lg border border-slate-200">
      <table className="w-full min-w-[600px] text-left">
        <thead className="bg-slate-50">
          <tr>
            {[
              'Extractor',
              'Source',
              'Status',
              'Message',
            ].map((heading) => (
              <th
                key={heading}
                className="px-3 py-3 text-[10px] font-semibold uppercase tracking-wide text-slate-500"
              >
                {heading}
              </th>
            ))}
          </tr>
        </thead>

        <tbody className="divide-y divide-slate-100">
          {statuses.map((item, index) => (
            <tr key={`${item.extractor ?? item.name}-${index}`}>
              <td className="px-3 py-3 text-xs font-semibold text-slate-800">
                {formatLabel(item.extractor ?? item.name)}
              </td>

              <td className="px-3 py-3 text-xs text-slate-600">
                {formatLabel(item.source)}
              </td>

              <td className="px-3 py-3">
                <StatusBadge
                  value={item.status ?? item.state}
                />
              </td>

              <td className="max-w-[300px] break-words px-3 py-3 text-[10px] text-slate-500">
                {item.error_message ??
                  item.message ??
                  'No message supplied'}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

// ============================================================
// PAGE DIAGNOSTICS
// ============================================================

function DiagnosticsPanel({
  diagnostics,
}: {
  diagnostics: ProfileDiagnostic[];
}) {
  if (diagnostics.length === 0) {
    return (
      <EmptyState
        title="No page diagnostics returned"
        description="The selected page profile contains no page-level diagnostics. This does not mean that the browser emitted no console messages or network failures."
        icon={<CheckCircle2 size={20} />}
      />
    );
  }

  return (
    <div className="space-y-3">
      {diagnostics.map((diagnostic, index) => (
        <article
          key={
            diagnostic.diagnostic_id ??
            `${diagnostic.category}-${index}`
          }
          className="rounded-lg border border-slate-200 p-4"
        >
          <div className="flex flex-wrap items-center justify-between gap-2">
            <p className="text-xs font-semibold text-slate-800">
              {formatLabel(diagnostic.category)}
            </p>

            <StatusBadge
              value={diagnostic.severity}
            />
          </div>

          <p className="mt-2 text-xs leading-5 text-slate-600">
            {diagnostic.message ??
              'No diagnostic message supplied.'}
          </p>

          <div className="mt-3 flex flex-wrap gap-x-4 gap-y-2 text-[10px] text-slate-400">
            {diagnostic.stage && (
              <span>
                Stage: {formatLabel(diagnostic.stage)}
              </span>
            )}

            {diagnostic.source && (
              <span>
                Source: {diagnostic.source}
              </span>
            )}

            {diagnostic.extractor && (
              <span>
                Extractor: {diagnostic.extractor}
              </span>
            )}

            {diagnostic.timestamp && (
              <span>
                {formatDate(diagnostic.timestamp)}
              </span>
            )}
          </div>

          {diagnostic.details &&
            Object.keys(diagnostic.details).length > 0 && (
              <details className="mt-3">
                <summary className="cursor-pointer text-[10px] font-semibold text-blue-700">
                  View diagnostic details
                </summary>

                <pre className="mt-2 max-h-64 overflow-auto whitespace-pre-wrap break-all rounded-md bg-slate-50 p-3 text-[10px] text-slate-600">
                  {safeJson(diagnostic.details)}
                </pre>
              </details>
            )}
        </article>
      ))}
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
// MAIN PAGE
// ============================================================

export function JavascriptPage() {
  // ----------------------------------------------------------
  // AUDIT SELECTION
  // ----------------------------------------------------------

  const [selectedAuditId, setSelectedAuditId] =
    useState('');

  // ----------------------------------------------------------
  // SEARCH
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
  // DETAIL TABS
  // ----------------------------------------------------------

  const [activeTab, setActiveTab] =
    useState<DetailTab>('overview');

  const [selectedDatasetName, setSelectedDatasetName] =
    useState<string | null>(null);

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
  // PAGINATED PAGE LIST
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
  // SELECTED PAGE PROFILE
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
  // NORMALIZED DATA
  // ----------------------------------------------------------

  const datasets = useMemo(
    () =>
      profile
        ? buildDatasetEntries(profile)
        : [],
    [profile],
  );

  const statuses = useMemo(
    () =>
      profile
        ? getExtractionStatuses(profile)
        : [],
    [profile],
  );

  const diagnostics = useMemo(
    () =>
      profile
        ? getProfileDiagnostics(profile)
        : [],
    [profile],
  );

  const selectedDataset =
    selectedDatasetName
      ? datasets.find(
          (item) =>
            item.name === selectedDatasetName,
        ) ?? null
      : null;

  // ----------------------------------------------------------
  // PROFILE FLAGS
  // ----------------------------------------------------------

  const sourceAvailable =
    getBoolean(profile?.source_html_available);

  const renderedAvailable =
    getBoolean(profile?.rendered_dom_available);

  const renderedFlag =
    getBoolean(profile?.rendered);

  const renderedState =
    renderedAvailable === true
      ? 'Rendered DOM available'
      : renderedFlag === true
        ? 'Rendered, DOM availability not confirmed'
        : renderedAvailable === false
          ? 'Rendered DOM not available'
          : 'Rendering state not recorded';

  const sourceDatasetCount =
    datasets.filter(
      (item) => item.sourceAvailable,
    ).length;

  const renderedDatasetCount =
    datasets.filter(
      (item) => item.renderedAvailable,
    ).length;

  const differingDatasetCount =
    datasets.filter(
      (item) => item.identical === false,
    ).length;

  const comparableDatasetCount =
    datasets.filter(
      (item) => item.identical !== null,
    ).length;

  // ----------------------------------------------------------
  // EVENT HANDLERS
  // ----------------------------------------------------------

  function resetSelection() {
    setOffset(0);
    setSelectedPageId(null);
    setSelectedDatasetName(null);
    setActiveTab('overview');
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

  function handlePageSelect(
    pageId: string,
  ) {
    setSelectedPageId(pageId);
    setSelectedDatasetName(null);
    setActiveTab('overview');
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
        <div className="h-8 w-56 animate-pulse rounded bg-slate-200" />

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
          JavaScript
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
  // DASHBOARD
  // ----------------------------------------------------------

  return (
    <main className="mx-auto w-full max-w-[1600px] space-y-6 p-5 sm:p-6 lg:p-8">

      {/* PAGE HEADER */}

      <header className="flex flex-col justify-between gap-4 sm:flex-row sm:items-start">
        <div className="flex items-center gap-3">
          <div className="flex h-11 w-11 items-center justify-center rounded-xl bg-blue-50 text-blue-600">
            <Code2 size={22} />
          </div>

          <div>
            <h1 className="text-2xl font-semibold tracking-tight text-slate-900">
              JavaScript Rendering
            </h1>

            <p className="mt-1 text-xs text-slate-500">
              Inspect rendered HTML, source versus rendered
              extraction, JavaScript-dependent page signals
              and available rendering diagnostics.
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
          description="Choose a saved website audit to inspect its JavaScript rendering and extraction results."
        />

        {audits.length === 0 ? (
          <EmptyState
            title="No saved audits available"
            description="Create an audit before inspecting JavaScript rendering results."
          />
        ) : (
          <>
            <label
              htmlFor="javascript-audit-select"
              className="mb-2 block text-xs font-semibold text-slate-700"
            >
              Website audit
            </label>

            <select
              id="javascript-audit-select"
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

                <StatusBadge value={selectedAudit.status} />
              </div>
            )}
          </>
        )}
      </section>

      {activeAuditId && (
        <>
          {/* RENDERER CAPABILITY NOTICE */}

          <section className="rounded-xl border border-blue-200 bg-blue-50/50 p-4">
            <div className="flex items-start gap-3">
              <Info
                size={17}
                className="mt-0.5 shrink-0 text-blue-700"
              />

              <div>
                <h2 className="text-xs font-semibold text-blue-900">
                  JavaScript rendering evidence
                </h2>

                <p className="mt-1 text-[11px] leading-5 text-blue-800">
                  The existing Playwright renderer can capture
                  rendered DOM, browser console errors,
                  unhandled page errors, failed requests,
                  browser resources and rendering diagnostics.
                  This page displays canonical page-profile
                  evidence. Crawl-level renderer telemetry
                  is not automatically treated as page-level
                  evidence.
                </p>
              </div>
            </div>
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
                  Select a page to inspect its source and
                  rendered extraction evidence.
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
                      <tr className="border-b border-slate-200">
                        {[
                          'Page URL',
                          'Title',
                          'HTTP status',
                          'Extraction state',
                          'Inspect',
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
                      {pages.map((page) => {
                        const active =
                          selectedPageId === page.page_id;

                        return (
                          <tr
                            key={page.page_id}
                            className={[
                              'align-top',
                              active
                                ? 'bg-blue-50/60'
                                : 'hover:bg-slate-50',
                            ].join(' ')}
                          >
                            <td className="max-w-[340px] px-4 py-3">
                              <div className="break-all text-xs text-slate-700">
                                {page.requested_url ??
                                  page.normalized_url ??
                                  'URL unavailable'}
                              </div>
                            </td>

                            <td className="max-w-[220px] px-4 py-3 text-xs text-slate-600">
                              {page.title ??
                                'No title recorded'}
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
                    setSelectedDatasetName(null);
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
                    JavaScript rendering inspection
                  </h2>

                  <p className="mt-1 break-all text-[10px] text-slate-500">
                    {selectedPageId}
                  </p>
                </div>

                <button
                  type="button"
                  onClick={() => {
                    setSelectedPageId(null);
                    setSelectedDatasetName(null);
                  }}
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
                  description="The API did not return the canonical page profile."
                />
              ) : (
                <div className="space-y-5 p-5">

                  {/* PAGE INFORMATION */}

                  <div>
                    <p className="mb-2 text-[10px] font-semibold uppercase tracking-wide text-slate-400">
                      Final page URL
                    </p>

                    <p className="break-all text-xs font-medium text-slate-700">
                      {getProfileUrl(profile)}
                    </p>

                    <p className="mt-2 text-[10px] text-slate-400">
                      Page title: {profile.title ?? 'Not recorded'}
                    </p>
                  </div>

                  {/* RENDERING STATE */}

                  <section className="rounded-lg border border-slate-200 bg-slate-50 p-4">
                    <div className="flex flex-wrap items-center justify-between gap-3">
                      <div>
                        <p className="text-[10px] font-semibold uppercase tracking-wide text-slate-400">
                          JavaScript rendering state
                        </p>

                        <p className="mt-2 text-sm font-semibold text-slate-900">
                          {renderedState}
                        </p>
                      </div>

                      {renderedAvailable === true ? (
                        <CheckCircle2
                          size={21}
                          className="text-green-600"
                        />
                      ) : renderedFlag === true ? (
                        <AlertTriangle
                          size={21}
                          className="text-amber-600"
                        />
                      ) : (
                        <Info
                          size={21}
                          className="text-slate-400"
                        />
                      )}
                    </div>

                    <p className="mt-3 text-[11px] leading-5 text-slate-600">
                      A missing rendered DOM is not
                      automatically a JavaScript failure.
                      Rendering may have been disabled,
                      unavailable or unsuccessful. Inspect
                      the actual extraction status and
                      diagnostics before classifying it.
                    </p>
                  </section>

                  {/* AVAILABILITY */}

                  <section>
                    <SectionHeader
                      title="HTML evidence availability"
                      description="Availability flags come from the canonical page profile."
                    />

                    <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 xl:grid-cols-3">
                      <AvailabilityCard
                        label="Source HTML"
                        value={sourceAvailable}
                        description="Whether source HTML was available to the extraction pipeline."
                      />

                      <AvailabilityCard
                        label="Rendered DOM"
                        value={renderedAvailable}
                        description="Whether rendered DOM was available to the extraction pipeline."
                      />

                      <AvailabilityCard
                        label="JavaScript rendering"
                        value={renderedFlag}
                        description="Whether the canonical page record marks the page as rendered."
                      />
                    </div>
                  </section>

                  {/* EXTRACTION METRICS */}

                  <section>
                    <SectionHeader
                      title="Source versus rendered extraction"
                      description="These metrics describe the extractor payloads returned for this selected page."
                    />

                    <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 xl:grid-cols-4">
                      <MetricCard
                        label="Extractor datasets"
                        value={formatNumber(datasets.length)}
                        description="Distinct extractor datasets returned by either HTML source."
                        icon={<FileCode2 size={19} />}
                      />

                      <MetricCard
                        label="Source datasets"
                        value={formatNumber(sourceDatasetCount)}
                        description="Datasets with a returned source HTML payload."
                        icon={<Globe size={19} />}
                      />

                      <MetricCard
                        label="Rendered datasets"
                        value={formatNumber(renderedDatasetCount)}
                        description="Datasets with a returned rendered HTML payload."
                        icon={<Code2 size={19} />}
                      />

                      <MetricCard
                        label="Different payloads"
                        value={formatNumber(differingDatasetCount)}
                        description="Datasets whose source and rendered serialized payloads differ."
                        icon={<ArrowDownUp size={19} />}
                      />
                    </div>

                    <p className="mt-3 text-[10px] leading-5 text-slate-500">
                      Comparable datasets: {comparableDatasetCount}.
                      A different payload indicates an extraction
                      difference, not automatically an SEO issue.
                    </p>
                  </section>

                  {/* DETAIL TABS */}

                  <section className="overflow-hidden rounded-xl border border-slate-200">
                    <header className="border-b border-slate-200 p-4">
                      <h3 className="text-sm font-semibold text-slate-900">
                        Page rendering evidence
                      </h3>

                      <div className="mt-4 flex gap-2 overflow-x-auto pb-1">
                        {([
                          ['overview', 'Overview'],
                          ['datasets', 'Extraction datasets'],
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

                      {/* OVERVIEW TAB */}

                      {activeTab === 'overview' && (
                        <>
                          <div>
                            <SectionHeader
                              title="Source and rendered datasets"
                              description="A dataset is included only when its payload exists in the canonical page profile."
                            />

                            {datasets.length === 0 ? (
                              <EmptyState
                                title="No source/rendered extraction datasets"
                                description="The page profile did not return source_results, rendered_results or their extraction_results equivalents."
                              />
                            ) : (
                              <div className="space-y-3">
                                {datasets.map((entry) => (
                                  <DatasetComparison
                                    key={entry.name}
                                    entry={entry}
                                    onInspect={() => {
                                      setSelectedDatasetName(
                                        entry.name,
                                      );

                                      setActiveTab('datasets');
                                    }}
                                  />
                                ))}
                              </div>
                            )}
                          </div>

                          <div>
                            <SectionHeader
                              title="Extractor execution status"
                              description="Status records are shown as supplied by the page extraction pipeline."
                            />

                            <ExtractionStatusTable
                              statuses={statuses}
                            />
                          </div>
                        </>
                      )}

                      {/* DATASETS TAB */}

                      {activeTab === 'datasets' && (
                        <div className="space-y-4">
                          {datasets.length === 0 ? (
                            <EmptyState
                              title="No extraction datasets available"
                              description="No source or rendered extraction payloads were returned for this page."
                            />
                          ) : (
                            <>
                              <div className="space-y-3">
                                {datasets.map((entry) => (
                                  <DatasetComparison
                                    key={entry.name}
                                    entry={entry}
                                    onInspect={() =>
                                      setSelectedDatasetName(
                                        entry.name,
                                      )
                                    }
                                  />
                                ))}
                              </div>

                              {selectedDataset && (
                                <DatasetInspector
                                  entry={selectedDataset}
                                  onClose={() =>
                                    setSelectedDatasetName(null)
                                  }
                                />
                              )}
                            </>
                          )}
                        </div>
                      )}

                      {/* DIAGNOSTICS TAB */}

                      {activeTab === 'diagnostics' && (
                        <div className="space-y-5">
                          <section className="rounded-lg border border-amber-200 bg-amber-50/60 p-4">
                            <div className="flex items-start gap-3">
                              <Info
                                size={17}
                                className="mt-0.5 shrink-0 text-amber-700"
                              />

                              <div>
                                <p className="text-xs font-semibold text-amber-900">
                                  Browser telemetry coverage
                                </p>

                                <p className="mt-1 text-[11px] leading-5 text-amber-800">
                                  The renderer collects console
                                  errors, page errors and failed
                                  requests. The existing page-profile
                                  contract does not guarantee that
                                  these crawl-level observations
                                  are attached to each page.
                                  Only diagnostics actually returned
                                  in this page profile are displayed
                                  below.
                                </p>
                              </div>
                            </div>
                          </section>

                          <div>
                            <SectionHeader
                              title="Page-level diagnostics"
                              description="Actual diagnostic records returned in the selected page profile."
                            />

                            <DiagnosticsPanel
                              diagnostics={diagnostics}
                            />
                          </div>

                          <div>
                            <SectionHeader
                              title="Extractor execution statuses"
                            />

                            <ExtractionStatusTable
                              statuses={statuses}
                            />
                          </div>

                          {profile.error_category && (
                            <div className="rounded-lg border border-red-200 bg-red-50 p-4">
                              <p className="text-xs font-semibold text-red-800">
                                Page error category
                              </p>

                              <p className="mt-2 text-xs text-red-700">
                                {profile.error_category}
                              </p>

                              {profile.error_message && (
                                <p className="mt-2 break-words text-[11px] text-red-700">
                                  {profile.error_message}
                                </p>
                              )}
                            </div>
                          )}
                        </div>
                      )}

                      {/* RAW EVIDENCE TAB */}

                      {activeTab === 'evidence' && (
                        <div className="space-y-4">
                          <section>
                            <SectionHeader
                              title="Source extraction payload"
                              description="The exact source-side extraction result returned by the API."
                            />

                            <pre className="max-h-[500px] overflow-auto whitespace-pre-wrap break-all rounded-lg bg-slate-950 p-4 font-mono text-[10px] leading-5 text-slate-100">
                              {safeJson(
                                getExtractionSources(profile).sourceResults,
                              )}
                            </pre>
                          </section>

                          <section>
                            <SectionHeader
                              title="Rendered extraction payload"
                              description="The exact rendered-side extraction result returned by the API."
                            />

                            <pre className="max-h-[500px] overflow-auto whitespace-pre-wrap break-all rounded-lg bg-slate-950 p-4 font-mono text-[10px] leading-5 text-slate-100">
                              {safeJson(
                                getExtractionSources(profile).renderedResults,
                              )}
                            </pre>
                          </section>

                          <section>
                            <SectionHeader
                              title="Extractor statuses"
                            />

                            <pre className="max-h-[400px] overflow-auto whitespace-pre-wrap break-all rounded-lg bg-slate-950 p-4 font-mono text-[10px] leading-5 text-slate-100">
                              {safeJson(statuses)}
                            </pre>
                          </section>

                          <section>
                            <SectionHeader
                              title="Complete canonical page profile"
                            />

                            <details className="rounded-lg border border-slate-200">
                              <summary className="cursor-pointer px-4 py-3 text-xs font-semibold text-slate-700">
                                Expand complete page profile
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

                  {/* BROWSER TELEMETRY LIMITATION */}

                  <section className="rounded-xl border border-blue-200 bg-blue-50/50 p-4">
                    <div className="flex items-start gap-3">
                      <ShieldAlert
                        size={17}
                        className="mt-0.5 shrink-0 text-blue-600"
                      />

                      <div>
                        <h3 className="text-xs font-semibold text-blue-900">
                          Browser telemetry and persistence
                        </h3>

                        <p className="mt-1 text-[11px] leading-5 text-blue-800">
                          The renderer supports console error,
                          unhandled page error, failed request
                          and browser resource capture.
                          The current page-profile API does not
                          expose a guaranteed page-level
                          renderer telemetry collection.
                          Complete per-page browser diagnostics
                          require a canonical persisted
                          renderer-observation relationship
                          and a corresponding API response.
                        </p>
                      </div>
                    </div>
                  </section>

                  {/* EXTRACTION STATUS */}

                  <details className="rounded-lg border border-slate-200">
                    <summary className="cursor-pointer px-4 py-3 text-xs font-semibold text-slate-700">
                      View complete extraction status records
                    </summary>

                    <pre className="max-h-[450px] overflow-auto whitespace-pre-wrap break-all border-t border-slate-200 bg-slate-950 p-4 font-mono text-[10px] leading-5 text-slate-100">
                      {safeJson(statuses)}
                    </pre>
                  </details>
                </div>
              )}
            </section>
          )}

          {/* FEATURE EXPLANATION */}

          <section className="rounded-xl border border-slate-200 bg-white p-5">
            <SectionHeader
              title="JavaScript rendering inspection"
              description="Understand the signals this dashboard uses to compare original HTML and JavaScript-rendered HTML."
            />

            <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
              {[
                {
                  title: 'Source HTML',
                  description:
                    'The original HTML returned by the HTTP fetcher before browser JavaScript execution.',
                  icon: <Globe size={19} />,
                },
                {
                  title: 'Rendered DOM',
                  description:
                    'The browser DOM after Playwright navigation and the configured readiness process.',
                  icon: <Code2 size={19} />,
                },
                {
                  title: 'Extraction comparison',
                  description:
                    'Compares source-side and rendered-side extraction payloads without inventing SEO findings.',
                  icon: <ArrowDownUp size={19} />,
                },
              ].map((item) => (
                <article
                  key={item.title}
                  className="rounded-lg border border-slate-100 bg-slate-50 p-4"
                >
                  <div className="flex h-9 w-9 items-center justify-center rounded-lg bg-white text-blue-600">
                    {item.icon}
                  </div>

                  <h3 className="mt-3 text-xs font-semibold text-slate-800">
                    {item.title}
                  </h3>

                  <p className="mt-2 text-[11px] leading-5 text-slate-500">
                    {item.description}
                  </p>
                </article>
              ))}
            </div>
          </section>

          {/* SCOPE NOTICE */}

          <section className="rounded-xl border border-amber-200 bg-amber-50/60 p-4">
            <div className="flex items-start gap-3">
              <AlertTriangle
                size={17}
                className="mt-0.5 shrink-0 text-amber-700"
              />

              <div>
                <h3 className="text-xs font-semibold text-amber-900">
                  Evidence and classification scope
                </h3>

                <p className="mt-1 text-[11px] leading-5 text-amber-800">
                  Different source and rendered extraction
                  payloads are observations, not automatically
                  confirmed SEO issues. Missing rendered
                  evidence is not automatically a JavaScript
                  failure. Browser console errors and failed
                  requests must be connected to their
                  originating page before page-level
                  classification.
                </p>
              </div>
            </div>
          </section>
        </>
      )}

      {/* FOOTER */}

      <footer className="flex flex-wrap items-center justify-between gap-3 border-t border-slate-200 pt-4">
        <div className="flex items-center gap-2 text-[10px] text-slate-400">
          <Terminal size={13} />

          JavaScript rendering · Source HTML · Rendered DOM
        </div>

        <span className="text-[10px] text-slate-400">
          SEO Auditor · JavaScript
        </span>
      </footer>
    </main>
  );
}

export default JavascriptPage;
