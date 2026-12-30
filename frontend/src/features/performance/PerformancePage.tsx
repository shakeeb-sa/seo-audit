
/**
 * SEO Auditor - Performance Dashboard
 *
 * File:
 * frontend/src/features/performance/PerformancePage.tsx
 *
 * Phase 9 - Dashboard feature implementation.
 *
 * Existing backend integrations:
 * - analysis/performance.py
 * - extraction/page_data.py
 * - crawler/renderer.py
 * - api/routes/pages.py
 * - storage/repositories/pages.py
 *
 * The canonical page-profile API currently supplies HTTP
 * response observations and extraction records.
 *
 * Full PerformanceAnalyzer output is displayed when it is
 * available in the returned page profile. This component
 * does not fabricate missing Lighthouse, CrUX or Web Vitals
 * measurements.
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
  Activity,
  AlertCircle,
  AlertTriangle,
  ArrowDown,
  ArrowDownUp,
  CheckCircle2,
  ChevronLeft,
  ChevronRight,
  Clock3,
  Code2,
  Database,
  Download,
  FileCode2,
  FileSearch,
  Gauge,
  HardDrive,
  Info,
  Loader2,
  RefreshCw,
  Search,
  Server,
  ShieldAlert,
  XCircle,
  Zap,
} from 'lucide-react';

import {
  auditApi,
  pageApi,
} from '../../lib/api-client';

// ============================================================
// CONSTANTS
// ============================================================

const QUERY_KEY = ['performance-dashboard'] as const;

const DEFAULT_PAGE_SIZE = 50;

const PAGE_SIZE_OPTIONS = [
  25,
  50,
  100,
] as const;

const METRIC_ORDER = [
  'ttfb',
  'fcp',
  'lcp',
  'inp',
  'cls',
  'tbt',
  'speed_index',
  'dom_interactive',
  'dom_content_loaded',
  'load_event',
] as const;

// ============================================================
// TYPES
// ============================================================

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
  response_bytes?: number | null;
  response_time_ms?: number | null;
  extraction_state?: string | null;
};

type PaginatedResponse<T> = {
  items: T[];
  total: number;
  limit: number;
  offset: number;
  has_more?: boolean;
};

type PerformanceMetric = {
  name?: string;
  value?: number | null;
  unit?: string;
  measurement_type?: string;
  source?: string;
  status?: string;
  rating?: string;
  confidence?: string;
  observed_at?: string | null;
  limitations?: string[];
  raw_value?: unknown;
};

type PerformanceResource = {
  resource_url?: string;
  initiator_type?: string | null;
  duration_ms?: number | null;
  start_time_ms?: number | null;
  response_end_ms?: number | null;
  transfer_size_bytes?: number | null;
  encoded_body_size_bytes?: number | null;
  decoded_body_size_bytes?: number | null;
  status_code?: number | null;
  mime_type?: string | null;
  protocol?: string | null;
  is_third_party?: boolean | null;
  is_failed?: boolean;
  is_slow?: boolean;
  is_large?: boolean;
  timing_available?: boolean;
  source?: string;
  limitations?: string[];
};

type PerformanceDiagnostic = {
  code?: string;
  severity?: string;
  message?: string;
  page_url?: string | null;
  resource_url?: string | null;
  metric_name?: string | null;
  evidence?: Record<string, unknown>;
};

type NavigationTiming = {
  available?: boolean;
  source?: string;
  measurement_type?: string;
  [key: string]: unknown;
};

type ResourceSummary = {
  total_resources?: number;
  failed_resources?: number;
  slow_resources?: number;
  large_resources?: number;
  total_transfer_size_bytes?: number | null;
  [key: string]: unknown;
};

type MeasurementCoverage = {
  available_metric_count?: number;
  supported_metric_count?: number;
  available_metrics?: string[];
  unavailable_metrics?: string[];
  core_web_vitals_available?: string[];
  core_web_vitals_complete?: boolean;
  core_web_vitals_provenance_consistent?: boolean;
  navigation_timing_available?: boolean;
  resource_timing_available?: boolean;
};

type PerformanceContext = {
  browser?: string | null;
  browser_version?: string | null;
  device?: string | null;
  viewport_width?: number | null;
  viewport_height?: number | null;
  network_profile?: string | null;
  cpu_throttling?: string | null;
  measurement_method?: string | null;
  measurement_timestamp?: string | null;
  notes?: string[];
};

type PerformanceAnalysis = {
  page_id?: string | null;
  url?: string;
  metrics?: Record<string, PerformanceMetric>;
  navigation_timing?: NavigationTiming;
  resource_summary?: ResourceSummary;
  resources?: PerformanceResource[];
  third_party_summary?: Record<string, unknown>;
  performance_score?: number | null;
  performance_rating?: string;
  measurement_coverage?: MeasurementCoverage;
  diagnostics?: PerformanceDiagnostic[];
  measurement_context?: PerformanceContext;
  schema_version?: string;
};

type PageProfile = {
  page_id?: string;
  audit_id?: string;
  requested_url?: string | null;
  normalized_url?: string | null;
  final_url?: string | null;
  title?: string | null;
  http_status?: number | null;
  response_bytes?: number | null;
  response_time_ms?: number | null;
  ttfb_ms?: number | null;
  total_time_ms?: number | null;
  http_observations?: Record<string, unknown>;
  extraction_results?: Record<string, unknown>;
  diagnostics?: PerformanceDiagnostic[];
  extraction_statuses?: Array<Record<string, unknown>>;
  performance?: PerformanceAnalysis;
  performance_analysis?: PerformanceAnalysis;
  performance_data?: PerformanceAnalysis;
  [key: string]: unknown;
};

type PageProfileResponse = {
  audit_id: string;
  page_id: string;
  profile: PageProfile;
};

type DetailTab =
  | 'overview'
  | 'metrics'
  | 'navigation'
  | 'resources'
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

function getBoolean(
  value: unknown,
): boolean | null {
  return typeof value === 'boolean'
    ? value
    : null;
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
  digits = 2,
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
      maximumFractionDigits: digits,
    },
  ).format(value);
}

function formatBytes(
  value: number | null | undefined,
): string {
  if (
    typeof value !== 'number' ||
    !Number.isFinite(value) ||
    value < 0
  ) {
    return 'Unavailable';
  }

  if (value < 1024) {
    return `${formatNumber(value, 0)} B`;
  }

  if (value < 1024 * 1024) {
    return `${formatNumber(value / 1024)} KB`;
  }

  if (value < 1024 * 1024 * 1024) {
    return `${formatNumber(
      value / (1024 * 1024),
    )} MB`;
  }

  return `${formatNumber(
    value / (1024 * 1024 * 1024),
  )} GB`;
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

function getStatusClass(
  value: unknown,
): string {
  const status = getText(value)?.toLowerCase();

  if (
    status === 'good' ||
    status === 'success' ||
    status === 'complete' ||
    status === 'completed'
  ) {
    return 'bg-green-50 text-green-700';
  }

  if (
    status === 'poor' ||
    status === 'error' ||
    status === 'failed' ||
    status === 'failure'
  ) {
    return 'bg-red-50 text-red-700';
  }

  if (
    status === 'needs_improvement' ||
    status === 'warning' ||
    status === 'partial'
  ) {
    return 'bg-amber-50 text-amber-700';
  }

  return 'bg-slate-100 text-slate-600';
}

function getMetricLabel(
  name: string,
): string {
  const labels: Record<string, string> = {
    ttfb: 'Time to First Byte',
    fcp: 'First Contentful Paint',
    lcp: 'Largest Contentful Paint',
    inp: 'Interaction to Next Paint',
    cls: 'Cumulative Layout Shift',
    tbt: 'Total Blocking Time',
    speed_index: 'Speed Index',
    dom_interactive: 'DOM Interactive',
    dom_content_loaded: 'DOM Content Loaded',
    load_event: 'Load Event',
  };

  return labels[name] ?? formatLabel(name);
}

function formatMetricValue(
  metric: PerformanceMetric | undefined,
): string {
  if (
    !metric ||
    metric.value === null ||
    metric.value === undefined ||
    !Number.isFinite(metric.value)
  ) {
    return 'Not collected';
  }

  const value = formatNumber(metric.value, 3);

  return metric.unit === 'unitless'
    ? value
    : `${value} ${metric.unit ?? ''}`.trim();
}

// ============================================================
// PERFORMANCE DATA ACCESS
// ============================================================

function getPerformanceAnalysis(
  profile: PageProfile,
): PerformanceAnalysis | null {
  const candidates = [
    profile.performance_analysis,
    profile.performance,
    profile.performance_data,
    profile.extraction_results?.performance,
  ];

  for (const candidate of candidates) {
    if (isRecord(candidate)) {
      return candidate as PerformanceAnalysis;
    }
  }

  return null;
}

function getHttpObservations(
  profile: PageProfile,
): Record<string, unknown> {
  return isRecord(profile.http_observations)
    ? profile.http_observations
    : {};
}

function getTtfb(
  profile: PageProfile,
): number | null {
  const http = getHttpObservations(profile);

  return (
    getNumber(profile.ttfb_ms) ??
    getNumber(http.ttfb_ms) ??
    getNumber(http.time_to_first_byte_ms)
  );
}

function getTotalFetchTime(
  profile: PageProfile,
): number | null {
  const http = getHttpObservations(profile);

  return (
    getNumber(profile.total_time_ms) ??
    getNumber(http.total_time_ms) ??
    getNumber(http.total_ms) ??
    getNumber(profile.response_time_ms)
  );
}

function getResponseBytes(
  profile: PageProfile,
): number | null {
  const http = getHttpObservations(profile);

  return (
    getNumber(profile.response_bytes) ??
    getNumber(http.response_bytes) ??
    getNumber(http.body_bytes)
  );
}

function getProfileResources(
  profile: PageProfile,
  analysis: PerformanceAnalysis | null,
): PerformanceResource[] {
  if (analysis) {
    return getArray<PerformanceResource>(
      analysis.resources,
    );
  }

  const extraction = profile.extraction_results;

  if (!isRecord(extraction)) {
    return [];
  }

  return getArray<PerformanceResource>(
    extraction.resources,
  );
}

function getProfileDiagnostics(
  profile: PageProfile,
  analysis: PerformanceAnalysis | null,
): PerformanceDiagnostic[] {
  if (analysis?.diagnostics) {
    return analysis.diagnostics;
  }

  return getArray<PerformanceDiagnostic>(
    profile.diagnostics,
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
            Unable to retrieve performance information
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
// MEASUREMENT PROVENANCE
// ============================================================

function ProvenanceBadge({
  source,
  measurementType,
}: {
  source?: string | null;
  measurementType?: string | null;
}) {
  return (
    <div className="flex flex-wrap gap-1.5">
      {source && (
        <span className="rounded-full bg-blue-50 px-2 py-1 text-[9px] font-semibold text-blue-700">
          {formatLabel(source)}
        </span>
      )}

      {measurementType && (
        <span className="rounded-full bg-slate-100 px-2 py-1 text-[9px] font-semibold text-slate-600">
          {formatLabel(measurementType)}
        </span>
      )}
    </div>
  );
}

// ============================================================
// PERFORMANCE METRICS TABLE
// ============================================================

function MetricsTable({
  metrics,
}: {
  metrics: Record<string, PerformanceMetric>;
}) {
  const entries = METRIC_ORDER
    .filter((name) => metrics[name])
    .map((name) => [
      name,
      metrics[name],
    ] as const);

  const additional = Object.entries(metrics)
    .filter(
      ([name]) =>
        !METRIC_ORDER.includes(
          name as (typeof METRIC_ORDER)[number],
        ),
    );

  const allEntries = [
    ...entries,
    ...additional,
  ];

  if (allEntries.length === 0) {
    return (
      <EmptyState
        title="No performance metrics available"
        description="The selected page profile does not contain a serialized PerformanceAnalyzer metric result."
        icon={<Gauge size={20} />}
      />
    );
  }

  return (
    <div className="overflow-x-auto rounded-lg border border-slate-200">
      <table className="w-full min-w-[750px] text-left">
        <thead className="bg-slate-50">
          <tr>
            {[
              'Metric',
              'Value',
              'Rating',
              'Measurement type',
              'Source',
              'Status',
            ].map((label) => (
              <th
                key={label}
                className="px-3 py-3 text-[10px] font-semibold uppercase tracking-wide text-slate-500"
              >
                {label}
              </th>
            ))}
          </tr>
        </thead>

        <tbody className="divide-y divide-slate-100">
          {allEntries.map(([name, metric]) => (
            <tr key={name}>
              <td className="px-3 py-3 text-xs font-semibold text-slate-800">
                {getMetricLabel(name)}
              </td>

              <td className="px-3 py-3 text-xs font-semibold tabular-nums text-slate-900">
                {formatMetricValue(metric)}
              </td>

              <td className="px-3 py-3">
                <StatusBadge value={metric.rating} />
              </td>

              <td className="px-3 py-3 text-[10px] text-slate-600">
                {formatLabel(metric.measurement_type)}
              </td>

              <td className="px-3 py-3 text-[10px] text-slate-600">
                {formatLabel(metric.source)}
              </td>

              <td className="px-3 py-3">
                <StatusBadge value={metric.status} />
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

// ============================================================
// HTTP FETCH OBSERVATIONS
// ============================================================

function HttpTimingPanel({
  profile,
}: {
  profile: PageProfile;
}) {
  const ttfb = getTtfb(profile);
  const totalTime = getTotalFetchTime(profile);
  const bytes = getResponseBytes(profile);

  const observations = getHttpObservations(profile);

  const hasObservations =
    ttfb !== null ||
    totalTime !== null ||
    bytes !== null;

  if (!hasObservations) {
    return (
      <EmptyState
        title="HTTP timing observations unavailable"
        description="No valid TTFB, total fetch duration or response-size observation was returned for this page."
        icon={<Server size={20} />}
      />
    );
  }

  return (
    <div className="space-y-4">
      <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
        <MetricCard
          label="HTTP TTFB"
          value={
            ttfb === null
              ? 'Unavailable'
              : `${formatNumber(ttfb)} ms`
          }
          description="Time to first byte reported by the HTTP fetch layer."
          icon={<Zap size={19} />}
        />

        <MetricCard
          label="Total fetch duration"
          value={
            totalTime === null
              ? 'Unavailable'
              : `${formatNumber(totalTime)} ms`
          }
          description="Total HTTP fetch duration. It is not browser rendering time."
          icon={<Clock3 size={19} />}
        />

        <MetricCard
          label="Response size"
          value={formatBytes(bytes)}
          description="Recorded response body size."
          icon={<HardDrive size={19} />}
        />
      </div>

      <div className="rounded-xl border border-slate-200 bg-white p-4">
        <SectionHeader
          title="HTTP response evidence"
          description="Original observations preserved by the canonical page record."
        />

        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
          {[
            ['TTFB', ttfb === null ? null : `${formatNumber(ttfb)} ms`],
            ['Total fetch duration', totalTime === null ? null : `${formatNumber(totalTime)} ms`],
            ['Response bytes', bytes === null ? null : formatBytes(bytes)],
            ['Content type', observations.content_type],
            ['Content encoding', observations.content_encoding],
            ['Content length header', observations.content_length_header],
            ['Retry count', observations.retry_count],
            ['Fetch method', observations.fetch_method],
          ].map(([label, value]) => (
            <div
              key={String(label)}
              className="rounded-lg bg-slate-50 p-3"
            >
              <p className="text-[10px] font-semibold text-slate-500">
                {label}
              </p>

              <p className="mt-1 break-all text-xs font-medium text-slate-800">
                {value === null ||
                value === undefined ||
                value === ''
                  ? 'Not recorded'
                  : String(value)}
              </p>
            </div>
          ))}
        </div>

        <div className="mt-4">
          <ProvenanceBadge
            source="HTTP fetch response"
            measurementType="HTTP"
          />
        </div>
      </div>
    </div>
  );
}

// ============================================================
// RESOURCE TABLE
// ============================================================

function ResourceTable({
  resources,
}: {
  resources: PerformanceResource[];
}) {
  if (resources.length === 0) {
    return (
      <EmptyState
        title="No resource timing records available"
        description="The selected profile does not contain detailed PerformanceAnalyzer resource records. Resource extraction alone does not establish browser Resource Timing."
        icon={<Database size={20} />}
      />
    );
  }

  return (
    <div className="overflow-x-auto rounded-lg border border-slate-200">
      <table className="w-full min-w-[1000px] text-left">
        <thead className="bg-slate-50">
          <tr>
            {[
              'Resource URL',
              'Type',
              'Duration',
              'Transfer size',
              'Status',
              'Flags',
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
          {resources.map((resource, index) => (
            <tr
              key={`${resource.resource_url}-${index}`}
              className="hover:bg-slate-50"
            >
              <td className="max-w-[350px] break-all px-3 py-3 text-xs text-slate-700">
                {resource.resource_url ??
                  'URL unavailable'}
              </td>

              <td className="px-3 py-3 text-xs text-slate-600">
                {formatLabel(resource.initiator_type)}
              </td>

              <td className="px-3 py-3 text-xs tabular-nums text-slate-700">
                {resource.duration_ms == null
                  ? 'Unavailable'
                  : `${formatNumber(resource.duration_ms)} ms`}
              </td>

              <td className="px-3 py-3 text-xs text-slate-700">
                {formatBytes(resource.transfer_size_bytes)}
              </td>

              <td className="px-3 py-3 text-xs text-slate-600">
                {resource.status_code ?? 'Unknown'}
              </td>

              <td className="px-3 py-3">
                <div className="flex flex-wrap gap-1">
                  {resource.is_failed && (
                    <StatusBadge value="failed" />
                  )}

                  {resource.is_slow && (
                    <StatusBadge value="warning" />
                  )}

                  {resource.is_large && (
                    <StatusBadge value="large" />
                  )}

                  {resource.is_third_party && (
                    <StatusBadge value="third_party" />
                  )}

                  {!resource.is_failed &&
                    !resource.is_slow &&
                    !resource.is_large &&
                    !resource.is_third_party && (
                      <span className="text-[10px] text-slate-400">
                        No flags
                      </span>
                    )}
                </div>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

// ============================================================
// RESOURCE SUMMARY
// ============================================================

function ResourceSummaryPanel({
  summary,
}: {
  summary: ResourceSummary | null;
}) {
  if (!summary) {
    return (
      <EmptyState
        title="Resource summary unavailable"
        description="No PerformanceAnalyzer resource summary was returned in the selected page profile."
      />
    );
  }

  const items = [
    {
      label: 'Total resources',
      value: summary.total_resources,
    },
    {
      label: 'Failed resources',
      value: summary.failed_resources,
    },
    {
      label: 'Slow resources',
      value: summary.slow_resources,
    },
    {
      label: 'Large resources',
      value: summary.large_resources,
    },
  ];

  return (
    <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 xl:grid-cols-4">
      {items.map((item) => (
        <div
          key={item.label}
          className="rounded-xl border border-slate-200 bg-white p-4"
        >
          <p className="text-[10px] font-semibold text-slate-500">
            {item.label}
          </p>

          <p className="mt-2 text-2xl font-semibold text-slate-900">
            {formatNumber(item.value)}
          </p>
        </div>
      ))}

      <div className="rounded-xl border border-slate-200 bg-white p-4 sm:col-span-2 xl:col-span-4">
        <p className="text-[10px] font-semibold text-slate-500">
          Total resource transfer size
        </p>

        <p className="mt-2 text-xl font-semibold text-slate-900">
          {formatBytes(summary.total_transfer_size_bytes)}
        </p>
      </div>
    </div>
  );
}

// ============================================================
// NAVIGATION TIMING
// ============================================================

function NavigationTimingPanel({
  timing,
}: {
  timing: NavigationTiming | null;
}) {
  if (!timing || timing.available !== true) {
    return (
      <EmptyState
        title="Browser Navigation Timing unavailable"
        description="No available browser Navigation Timing record was returned. HTTP fetch duration must not be substituted for browser navigation timing."
        icon={<Clock3 size={20} />}
      />
    );
  }

  const excluded = new Set([
    'available',
    'source',
    'measurement_type',
  ]);

  const entries = Object.entries(timing)
    .filter(([key, value]) => (
      !excluded.has(key) &&
      value !== null &&
      value !== undefined &&
      typeof value !== 'object'
    ));

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <p className="text-xs font-semibold text-slate-800">
            Browser navigation timing
          </p>

          <p className="mt-1 text-[10px] text-slate-500">
            Measurements supplied by the browser timing collector.
          </p>
        </div>

        <ProvenanceBadge
          source={timing.source}
          measurementType={timing.measurement_type}
        />
      </div>

      {entries.length === 0 ? (
        <EmptyState
          title="No timing milestones returned"
          description="The navigation timing record is marked available but contains no displayable timing values."
        />
      ) : (
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 xl:grid-cols-3">
          {entries.map(([key, value]) => (
            <div
              key={key}
              className="rounded-lg border border-slate-200 p-4"
            >
              <p className="text-[10px] font-semibold text-slate-500">
                {formatLabel(key)}
              </p>

              <p className="mt-2 break-all text-sm font-semibold text-slate-900">
                {typeof value === 'number'
                  ? `${formatNumber(value)} ms`
                  : String(value)}
              </p>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}

// ============================================================
// DIAGNOSTICS
// ============================================================

function DiagnosticsPanel({
  diagnostics,
}: {
  diagnostics: PerformanceDiagnostic[];
}) {
  if (diagnostics.length === 0) {
    return (
      <EmptyState
        title="No performance diagnostics returned"
        description="The selected page profile did not return performance-specific diagnostic records."
      />
    );
  }

  return (
    <div className="space-y-3">
      {diagnostics.map((item, index) => (
        <article
          key={`${item.code}-${index}`}
          className="rounded-lg border border-slate-200 p-4"
        >
          <div className="flex flex-wrap items-center justify-between gap-2">
            <p className="text-xs font-semibold text-slate-800">
              {formatLabel(item.code)}
            </p>

            <StatusBadge value={item.severity} />
          </div>

          <p className="mt-2 text-xs leading-5 text-slate-600">
            {item.message ??
              'No diagnostic message supplied.'}
          </p>

          {item.metric_name && (
            <p className="mt-2 text-[10px] text-slate-500">
              Metric: {formatLabel(item.metric_name)}
            </p>
          )}

          {item.resource_url && (
            <p className="mt-2 break-all text-[10px] text-slate-500">
              Resource: {item.resource_url}
            </p>
          )}

          {item.evidence &&
            Object.keys(item.evidence).length > 0 && (
              <details className="mt-3">
                <summary className="cursor-pointer text-[10px] font-semibold text-blue-700">
                  View diagnostic evidence
                </summary>

                <pre className="mt-2 max-h-64 overflow-auto whitespace-pre-wrap break-all rounded-md bg-slate-50 p-3 text-[10px] text-slate-600">
                  {safeJson(item.evidence)}
                </pre>
              </details>
            )}
        </article>
      ))}
    </div>
  );
}

// ============================================================
// MEASUREMENT COVERAGE
// ============================================================

function CoveragePanel({
  coverage,
}: {
  coverage: MeasurementCoverage | null;
}) {
  if (!coverage) {
    return (
      <EmptyState
        title="Measurement coverage unavailable"
        description="The complete performance analyzer coverage object has not been returned by the current page-profile API."
      />
    );
  }

  const available =
    getArray<string>(coverage.available_metrics);

  const unavailable =
    getArray<string>(coverage.unavailable_metrics);

  const coreAvailable =
    getArray<string>(
      coverage.core_web_vitals_available,
    );

  return (
    <div className="rounded-xl border border-slate-200 bg-white p-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <p className="text-xs font-semibold text-slate-900">
            Performance measurement coverage
          </p>

          <p className="mt-1 text-[10px] text-slate-500">
            Actual analyzer coverage, not a synthetic score.
          </p>
        </div>

        <span className="rounded-full bg-blue-50 px-2.5 py-1 text-[10px] font-semibold text-blue-700">
          {formatNumber(coverage.available_metric_count)} / {formatNumber(coverage.supported_metric_count)}
        </span>
      </div>

      <div className="mt-4 grid grid-cols-1 gap-4 sm:grid-cols-2">
        <div>
          <p className="mb-2 text-[10px] font-semibold text-green-700">
            Available metrics
          </p>

          <div className="flex flex-wrap gap-2">
            {available.length > 0
              ? available.map((name) => (
                  <span
                    key={name}
                    className="rounded-full bg-green-50 px-2.5 py-1 text-[10px] text-green-700"
                  >
                    {name.toUpperCase()}
                  </span>
                ))
              : <span className="text-[10px] text-slate-400">None recorded</span>}
          </div>
        </div>

        <div>
          <p className="mb-2 text-[10px] font-semibold text-slate-500">
            Unavailable metrics
          </p>

          <div className="flex flex-wrap gap-2">
            {unavailable.length > 0
              ? unavailable.map((name) => (
                  <span
                    key={name}
                    className="rounded-full bg-slate-100 px-2.5 py-1 text-[10px] text-slate-600"
                  >
                    {name.toUpperCase()}
                  </span>
                ))
              : <span className="text-[10px] text-slate-400">None recorded</span>}
          </div>
        </div>
      </div>

      <div className="mt-4 border-t border-slate-100 pt-4">
        <p className="text-[10px] font-semibold text-slate-600">
          Core Web Vitals availability
        </p>

        <div className="mt-2 flex flex-wrap gap-2">
          {['LCP', 'INP', 'CLS'].map((name) => {
            const availableMetric =
              coreAvailable.includes(name.toLowerCase());

            return (
              <span
                key={name}
                className={[
                  'rounded-full px-2.5 py-1 text-[10px] font-semibold',
                  availableMetric
                    ? 'bg-green-50 text-green-700'
                    : 'bg-slate-100 text-slate-500',
                ].join(' ')}
              >
                {name}: {availableMetric ? 'Available' : 'Unavailable'}
              </span>
            );
          })}
        </div>

        <p className="mt-3 text-[10px] text-slate-500">
          Complete, provenance-consistent Core Web Vitals:{' '}
          <strong>
            {coverage.core_web_vitals_complete === true
              ? 'Yes'
              : coverage.core_web_vitals_complete === false
                ? 'No'
                : 'Not recorded'}
          </strong>
        </p>
      </div>
    </div>
  );
}

// ============================================================
// MEASUREMENT CONTEXT
// ============================================================

function MeasurementContextPanel({
  context,
}: {
  context: PerformanceContext | null;
}) {
  if (!context) {
    return (
      <EmptyState
        title="Measurement context unavailable"
        description="The performance measurement environment was not included in this page profile."
      />
    );
  }

  const fields: Array<[string, unknown]> = [
    ['Browser', context.browser],
    ['Browser version', context.browser_version],
    ['Device', context.device],
    [
      'Viewport width',
      context.viewport_width == null
        ? null
        : `${context.viewport_width}px`,
    ],
    [
      'Viewport height',
      context.viewport_height == null
        ? null
        : `${context.viewport_height}px`,
    ],
    ['Network profile', context.network_profile],
    ['CPU throttling', context.cpu_throttling],
    ['Measurement method', context.measurement_method],
    [
      'Measurement timestamp',
      context.measurement_timestamp
        ? formatDate(context.measurement_timestamp)
        : null,
    ],
  ];

  return (
    <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 xl:grid-cols-3">
      {fields.map(([label, value]) => (
        <div
          key={label}
          className="rounded-lg border border-slate-200 p-3"
        >
          <p className="text-[10px] font-semibold text-slate-500">
            {label}
          </p>

          <p className="mt-2 break-words text-xs font-medium text-slate-800">
            {value === null ||
            value === undefined ||
            value === ''
              ? 'Not recorded'
              : String(value)}
          </p>
        </div>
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
            {formatNumber(first, 0)}–{formatNumber(last, 0)}
          </strong>{' '}
          of{' '}
          <strong className="text-slate-700">
            {formatNumber(total, 0)}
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
// MAIN PERFORMANCE PAGE
// ============================================================

export function PerformancePage() {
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
  // SELECTED PAGE
  // ----------------------------------------------------------

  const [selectedPageId, setSelectedPageId] =
    useState<string | null>(null);

  const [activeTab, setActiveTab] =
    useState<DetailTab>('overview');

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
  // PERFORMANCE DATA
  // ----------------------------------------------------------

  const performance = useMemo(
    () =>
      profile
        ? getPerformanceAnalysis(profile)
        : null,
    [profile],
  );

  const metrics =
    performance?.metrics ?? {};

  const resources = useMemo(
    () =>
      profile
        ? getProfileResources(
            profile,
            performance,
          )
        : [],
    [profile, performance],
  );

  const diagnostics = useMemo(
    () =>
      profile
        ? getProfileDiagnostics(
            profile,
            performance,
          )
        : [],
    [profile, performance],
  );

  const navigationTiming =
    performance?.navigation_timing ?? null;

  const resourceSummary =
    performance?.resource_summary ?? null;

  const coverage =
    performance?.measurement_coverage ?? null;

  const measurementContext =
    performance?.measurement_context ?? null;

  // ----------------------------------------------------------
  // CURRENT PAGE INVENTORY SUMMARY
  // ----------------------------------------------------------

  const inventorySummary = useMemo(() => {
    const measuredTimes = pages
      .map((page) =>
        getNumber(page.response_time_ms),
      )
      .filter(
        (value): value is number =>
          value !== null &&
          value >= 0,
      );

    const knownBytes = pages
      .map((page) =>
        getNumber(page.response_bytes),
      )
      .filter(
        (value): value is number =>
          value !== null &&
          value >= 0,
      );

    const totalMeasuredTime =
      measuredTimes.reduce(
        (total, value) => total + value,
        0,
      );

    const totalKnownBytes =
      knownBytes.reduce(
        (total, value) => total + value,
        0,
      );

    return {
      loadedPages: pages.length,
      measuredPages: measuredTimes.length,
      averageResponseTime:
        measuredTimes.length > 0
          ? totalMeasuredTime / measuredTimes.length
          : null,
      knownResponseBytes:
        knownBytes.length > 0
          ? totalKnownBytes
          : null,
    };
  }, [pages]);

  // ----------------------------------------------------------
  // EVENT HANDLERS
  // ----------------------------------------------------------

  function resetSelection() {
    setOffset(0);
    setSelectedPageId(null);
    setActiveTab('overview');
  }

  function handleAuditChange(
    auditId: string,
  ) {
    setSelectedAuditId(auditId);
    resetSelection();
  }

  function handleSearch(
    event: React.FormEvent<HTMLFormElement>,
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
          Performance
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
            <Gauge size={22} />
          </div>

          <div>
            <h1 className="text-2xl font-semibold tracking-tight text-slate-900">
              Performance
            </h1>

            <p className="mt-1 text-xs text-slate-500">
              Inspect HTTP timing, browser navigation
              measurements, Core Web Vitals and resource
              performance evidence.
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
          description="Choose a saved website audit to inspect its page-level performance evidence."
        />

        {audits.length === 0 ? (
          <EmptyState
            title="No saved audits available"
            description="Create a website audit before inspecting performance measurements."
          />
        ) : (
          <>
            <label
              htmlFor="performance-audit-select"
              className="mb-2 block text-xs font-semibold text-slate-700"
            >
              Website audit
            </label>

            <select
              id="performance-audit-select"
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
          {/* MEASUREMENT NOTICE */}

          <section className="rounded-xl border border-blue-200 bg-blue-50/50 p-4">
            <div className="flex items-start gap-3">
              <Info
                size={17}
                className="mt-0.5 shrink-0 text-blue-700"
              />

              <div>
                <h2 className="text-xs font-semibold text-blue-900">
                  Measurement provenance matters
                </h2>

                <p className="mt-1 text-[11px] leading-5 text-blue-800">
                  HTTP fetch timings, browser Navigation
                  Timing, laboratory measurements and field
                  measurements are different evidence
                  sources. This dashboard keeps them
                  separate. Missing measurements remain
                  unavailable rather than being treated
                  as zero.
                </p>
              </div>
            </div>
          </section>

          {/* INVENTORY SUMMARY */}

          <section>
            <SectionHeader
              title="Current page inventory"
              description="Summary of the currently loaded page-list sample. These figures are not whole-audit aggregates."
            />

            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 xl:grid-cols-4">
              <MetricCard
                label="Loaded pages"
                value={formatNumber(
                  inventorySummary.loadedPages,
                  0,
                )}
                description="Pages in the current server-side result page."
                icon={<FileSearch size={19} />}
              />

              <MetricCard
                label="Pages with response timing"
                value={formatNumber(
                  inventorySummary.measuredPages,
                  0,
                )}
                description="Current page-list records containing response_time_ms."
                icon={<Clock3 size={19} />}
              />

              <MetricCard
                label="Average response time"
                value={
                  inventorySummary.averageResponseTime === null
                    ? 'Unavailable'
                    : `${formatNumber(
                        inventorySummary.averageResponseTime,
                      )} ms`
                }
                description="Average of known response times in the current loaded sample."
                icon={<Activity size={19} />}
              />

              <MetricCard
                label="Known response bytes"
                value={formatBytes(
                  inventorySummary.knownResponseBytes,
                )}
                description="Sum of known response sizes in the current loaded sample."
                icon={<HardDrive size={19} />}
              />
            </div>
          </section>

          {/* PERFORMANCE CAPABILITIES */}

          <section className="grid grid-cols-1 gap-3 sm:grid-cols-3">
            <article className="rounded-xl border border-slate-200 bg-white p-4">
              <div className="flex h-10 w-10 items-center justify-center rounded-lg bg-blue-50 text-blue-600">
                <Server size={20} />
              </div>

              <h3 className="mt-3 text-xs font-semibold text-slate-800">
                HTTP fetch performance
              </h3>

              <p className="mt-2 text-[10px] leading-5 text-slate-500">
                TTFB, total HTTP fetch duration and
                response body size from canonical page
                records.
              </p>
            </article>

            <article className="rounded-xl border border-slate-200 bg-white p-4">
              <div className="flex h-10 w-10 items-center justify-center rounded-lg bg-blue-50 text-blue-600">
                <Activity size={20} />
              </div>

              <h3 className="mt-3 text-xs font-semibold text-slate-800">
                Browser performance
              </h3>

              <p className="mt-2 text-[10px] leading-5 text-slate-500">
                Navigation Timing, browser metrics and
                measurement context when actually
                collected and returned.
              </p>
            </article>

            <article className="rounded-xl border border-slate-200 bg-white p-4">
              <div className="flex h-10 w-10 items-center justify-center rounded-lg bg-blue-50 text-blue-600">
                <Database size={20} />
              </div>

              <h3 className="mt-3 text-xs font-semibold text-slate-800">
                Resource performance
              </h3>

              <p className="mt-2 text-[10px] leading-5 text-slate-500">
                Resource duration, transfer size,
                failed resources and slow or large
                resource observations when available.
              </p>
            </article>
          </section>

          {/* SEARCH */}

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
                  performance observations.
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
                  <table className="w-full min-w-[950px] text-left">
                    <thead className="bg-slate-50">
                      <tr>
                        {[
                          'Page URL',
                          'HTTP status',
                          'Response time',
                          'Response size',
                          'Extraction state',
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
                            <td className="max-w-[360px] px-4 py-3">
                              <div className="break-all text-xs text-slate-700">
                                {page.requested_url ??
                                  page.normalized_url ??
                                  'URL unavailable'}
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

                            <td className="px-4 py-3 text-xs tabular-nums text-slate-700">
                              {page.response_time_ms == null
                                ? 'Unavailable'
                                : `${formatNumber(page.response_time_ms)} ms`}
                            </td>

                            <td className="px-4 py-3 text-xs text-slate-700">
                              {formatBytes(page.response_bytes)}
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
                  }}
                  onLimitChange={handleLimitChange}
                />
              </>
            )}
          </section>

          {/* SELECTED PAGE PROFILE */}

          {selectedPageId && (
            <section className="overflow-hidden rounded-xl border border-slate-200 bg-white shadow-sm">
              <header className="flex items-start justify-between gap-3 border-b border-slate-200 p-5">
                <div className="min-w-0">
                  <p className="text-[10px] font-semibold uppercase tracking-wide text-blue-600">
                    Selected page
                  </p>

                  <h2 className="mt-2 text-sm font-semibold text-slate-900">
                    Performance inspection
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
              ) : (
                <div className="space-y-5 p-5">

                  {/* PAGE IDENTITY */}

                  <section>
                    <p className="text-[10px] font-semibold uppercase tracking-wide text-slate-400">
                      Final page URL
                    </p>

                    <p className="mt-2 break-all text-xs font-medium text-slate-700">
                      {getText(profile.final_url) ??
                        getText(profile.normalized_url) ??
                        getText(profile.requested_url) ??
                        'URL unavailable'}
                    </p>

                    <p className="mt-2 text-[10px] text-slate-400">
                      Title: {profile.title ?? 'Not recorded'}
                    </p>
                  </section>

                  {/* HTTP PERFORMANCE */}

                  <section>
                    <SectionHeader
                      title="HTTP fetch performance"
                      description="Measurements from the canonical HTTP response record."
                    />

                    <HttpTimingPanel profile={profile} />
                  </section>

                  {/* PERFORMANCE ANALYZER STATUS */}

                  <section className="rounded-xl border border-slate-200 bg-white p-4">
                    <div className="flex flex-wrap items-center justify-between gap-3">
                      <div>
                        <p className="text-xs font-semibold text-slate-900">
                          Detailed performance analysis
                        </p>

                        <p className="mt-1 text-[10px] text-slate-500">
                          Serialized output from analysis/performance.py.
                        </p>
                      </div>

                      <StatusBadge
                        value={
                          performance
                            ? 'available'
                            : 'not_collected'
                        }
                      />
                    </div>

                    {!performance && (
                      <p className="mt-3 text-[11px] leading-5 text-slate-600">
                        The selected page profile does not
                        currently contain the complete
                        PerformanceAnalyzer result. The
                        backend has a dedicated analysis
                        module, but its result is not
                        demonstrated as part of the current
                        page-profile response.
                      </p>
                    )}

                    {performance && (
                      <div className="mt-3 grid grid-cols-1 gap-3 sm:grid-cols-3">
                        <div className="rounded-lg bg-slate-50 p-3">
                          <p className="text-[10px] text-slate-500">
                            Internal performance score
                          </p>

                          <p className="mt-1 text-xl font-semibold text-slate-900">
                            {performance.performance_score == null
                              ? 'Unavailable'
                              : formatNumber(
                                  performance.performance_score,
                                )}
                          </p>
                        </div>

                        <div className="rounded-lg bg-slate-50 p-3">
                          <p className="text-[10px] text-slate-500">
                            Internal rating
                          </p>

                          <div className="mt-2">
                            <StatusBadge
                              value={performance.performance_rating}
                            />
                          </div>
                        </div>

                        <div className="rounded-lg bg-slate-50 p-3">
                          <p className="text-[10px] text-slate-500">
                            Analyzer schema
                          </p>

                          <p className="mt-2 text-xs font-semibold text-slate-800">
                            {performance.schema_version ??
                              'Not recorded'}
                          </p>
                        </div>
                      </div>
                    )}

                    <p className="mt-3 text-[10px] leading-5 text-slate-500">
                      Any internal composite score is not
                      presented as a Lighthouse score or
                      Google ranking signal.
                    </p>
                  </section>

                  {/* DETAIL TABS */}

                  <section className="overflow-hidden rounded-xl border border-slate-200">
                    <header className="border-b border-slate-200 p-4">
                      <h3 className="text-sm font-semibold text-slate-900">
                        Performance evidence inspector
                      </h3>

                      <div className="mt-4 flex gap-2 overflow-x-auto pb-1">
                        {([
                          ['overview', 'Overview'],
                          ['metrics', 'Web Vitals & metrics'],
                          ['navigation', 'Navigation timing'],
                          ['resources', 'Resources'],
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
                              title="Available performance measurements"
                              description="Only metrics returned by the backend are displayed as measured values."
                            />

                            {performance ? (
                              <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 xl:grid-cols-4">
                                {[
                                  'ttfb',
                                  'fcp',
                                  'lcp',
                                  'inp',
                                  'cls',
                                  'tbt',
                                  'speed_index',
                                  'load_event',
                                ].map((name) => {
                                  const metric =
                                    metrics[name];

                                  return (
                                    <article
                                      key={name}
                                      className="rounded-xl border border-slate-200 bg-white p-4"
                                    >
                                      <p className="text-[10px] font-semibold text-slate-500">
                                        {getMetricLabel(name)}
                                      </p>

                                      <p className="mt-3 text-lg font-semibold text-slate-900">
                                        {formatMetricValue(metric)}
                                      </p>

                                      <div className="mt-3">
                                        <StatusBadge
                                          value={metric?.rating ??
                                            metric?.status}
                                        />
                                      </div>

                                      {metric && (
                                        <div className="mt-2">
                                          <ProvenanceBadge
                                            source={metric.source}
                                            measurementType={metric.measurement_type}
                                          />
                                        </div>
                                      )}
                                    </article>
                                  );
                                })}
                              </div>
                            ) : (
                              <EmptyState
                                title="Detailed metrics not connected to page profile"
                                description="The current profile exposes HTTP timing observations, but does not contain the complete serialized performance analysis."
                              />
                            )}
                          </section>

                          <section>
                            <SectionHeader
                              title="HTTP fetch observations"
                            />

                            <HttpTimingPanel
                              profile={profile}
                            />
                          </section>

                          <section>
                            <SectionHeader
                              title="Measurement coverage"
                            />

                            <CoveragePanel
                              coverage={coverage ?? null}
                            />
                          </section>

                          <section>
                            <SectionHeader
                              title="Resource summary"
                            />

                            <ResourceSummaryPanel
                              summary={resourceSummary ?? null}
                            />
                          </section>
                        </>
                      )}

                      {/* METRICS */}

                      {activeTab === 'metrics' && (
                        <div className="space-y-5">
                          <section>
                            <SectionHeader
                              title="Core Web Vitals and supporting metrics"
                              description="Values, measurement types, source, status and rating supplied by the performance analyzer."
                            />

                            <MetricsTable
                              metrics={metrics}
                            />
                          </section>

                          <section>
                            <SectionHeader
                              title="Measurement coverage"
                            />

                            <CoveragePanel
                              coverage={coverage ?? null}
                            />
                          </section>

                          <section className="rounded-lg border border-blue-200 bg-blue-50/50 p-4">
                            <div className="flex items-start gap-3">
                              <Info
                                size={16}
                                className="mt-0.5 shrink-0 text-blue-700"
                              />

                              <p className="text-[11px] leading-5 text-blue-800">
                                LCP, INP and CLS are never
                                derived from unrelated HTTP
                                timings. Lab and field
                                measurements must remain
                                separate.
                              </p>
                            </div>
                          </section>
                        </div>
                      )}

                      {/* NAVIGATION */}

                      {activeTab === 'navigation' && (
                        <div className="space-y-5">
                          <section>
                            <SectionHeader
                              title="Browser Navigation Timing"
                            />

                            <NavigationTimingPanel
                              timing={navigationTiming}
                            />
                          </section>

                          <section>
                            <SectionHeader
                              title="HTTP fetch timing"
                            />

                            <HttpTimingPanel
                              profile={profile}
                            />
                          </section>

                          <section>
                            <SectionHeader
                              title="Measurement environment"
                            />

                            <MeasurementContextPanel
                              context={measurementContext}
                            />
                          </section>
                        </div>
                      )}

                      {/* RESOURCES */}

                      {activeTab === 'resources' && (
                        <div className="space-y-5">
                          <section>
                            <SectionHeader
                              title="Resource performance summary"
                            />

                            <ResourceSummaryPanel
                              summary={resourceSummary ?? null}
                            />
                          </section>

                          <section>
                            <SectionHeader
                              title="Resource timing records"
                              description="Detailed resource timing is displayed only when returned by the performance analyzer."
                            />

                            <ResourceTable
                              resources={resources}
                            />
                          </section>

                          {performance?.third_party_summary && (
                            <section>
                              <SectionHeader
                                title="Third-party resource summary"
                              />

                              <pre className="max-h-96 overflow-auto whitespace-pre-wrap break-all rounded-lg bg-slate-950 p-4 font-mono text-[10px] leading-5 text-slate-100">
                                {safeJson(
                                  performance.third_party_summary,
                                )}
                              </pre>
                            </section>
                          )}
                        </div>
                      )}

                      {/* DIAGNOSTICS */}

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
                                  Performance diagnostic interpretation
                                </p>

                                <p className="mt-1 text-[11px] leading-5 text-amber-800">
                                  Missing metrics are
                                  unavailable observations.
                                  They are not automatically
                                  poor performance results.
                                </p>
                              </div>
                            </div>
                          </section>

                          <section>
                            <SectionHeader
                              title="Performance diagnostics"
                            />

                            <DiagnosticsPanel
                              diagnostics={diagnostics}
                            />
                          </section>
                        </div>
                      )}

                      {/* RAW EVIDENCE */}

                      {activeTab === 'evidence' && (
                        <div className="space-y-5">
                          <section>
                            <SectionHeader
                              title="Complete performance analysis"
                            />

                            {performance ? (
                              <pre className="max-h-[600px] overflow-auto whitespace-pre-wrap break-all rounded-lg bg-slate-950 p-4 font-mono text-[10px] leading-5 text-slate-100">
                                {safeJson(performance)}
                              </pre>
                            ) : (
                              <EmptyState
                                title="No serialized performance analysis"
                                description="The current page profile does not contain a performance analysis object."
                              />
                            )}
                          </section>

                          <section>
                            <SectionHeader
                              title="HTTP response observations"
                            />

                            <pre className="max-h-[400px] overflow-auto whitespace-pre-wrap break-all rounded-lg bg-slate-950 p-4 font-mono text-[10px] leading-5 text-slate-100">
                              {safeJson(
                                getHttpObservations(profile),
                              )}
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

                  {/* MEASUREMENT CONTEXT */}

                  <section>
                    <SectionHeader
                      title="Measurement environment"
                      description="Browser, device, viewport and network context when recorded."
                    />

                    <MeasurementContextPanel
                      context={measurementContext}
                    />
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
                          Performance measurement limitations
                        </h3>

                        <p className="mt-1 text-[11px] leading-5 text-blue-800">
                          HTTP fetch duration does not
                          measure full browser rendering.
                          Browser Navigation Timing does
                          not automatically establish
                          Core Web Vitals field data.
                          Lighthouse and CrUX results
                          must be collected separately
                          and retain their measurement
                          provenance.
                        </p>

                        {performance?.metrics && (
                          <div className="mt-3 space-y-2">
                            {Object.entries(
                              performance.metrics,
                            ).flatMap(([name, metric]) =>
                              getArray<string>(
                                metric.limitations,
                              ).map((limitation, index) => (
                                <p
                                  key={`${name}-${index}`}
                                  className="text-[10px] leading-5 text-blue-800"
                                >
                                  <strong>
                                    {name.toUpperCase()}:
                                  </strong>{' '}
                                  {limitation}
                                </p>
                              )),
                            )}
                          </div>
                        )}
                      </div>
                    </div>
                  </section>

                  {/* PAGE DIAGNOSTIC COUNT */}

                  <section className="flex flex-wrap items-center justify-between gap-3 border-t border-slate-100 pt-4">
                    <div className="flex items-center gap-2 text-[10px] text-slate-500">
                      <AlertTriangle size={13} />

                      {formatNumber(diagnostics.length, 0)}
                      {' '}diagnostic(s) returned
                    </div>

                    <span className="text-[10px] text-slate-400">
                      Performance evidence · {profile.page_id}
                    </span>
                  </section>
                </div>
              )}
            </section>
          )}

          {/* FEATURE CAPABILITIES */}

          <section className="rounded-xl border border-slate-200 bg-white p-5">
            <SectionHeader
              title="Performance inspection capabilities"
              description="Performance evidence supported by the existing analysis architecture."
            />

            <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
              {[
                {
                  title: 'HTTP timing',
                  description:
                    'Inspect response TTFB, fetch duration, response bytes and HTTP metadata.',
                  icon: <Server size={19} />,
                },
                {
                  title: 'Core Web Vitals',
                  description:
                    'Display LCP, INP and CLS only when valid measurements are supplied with provenance.',
                  icon: <Activity size={19} />,
                },
                {
                  title: 'Resource analysis',
                  description:
                    'Review slow, large, failed and third-party resource observations.',
                  icon: <Database size={19} />,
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

          {/* BACKEND INTEGRATION NOTICE */}

          <section className="rounded-xl border border-amber-200 bg-amber-50/60 p-4">
            <div className="flex items-start gap-3">
              <AlertTriangle
                size={17}
                className="mt-0.5 shrink-0 text-amber-700"
              />

              <div>
                <h3 className="text-xs font-semibold text-amber-900">
                  Full performance API integration still required
                </h3>

                <p className="mt-1 text-[11px] leading-5 text-amber-800">
                  The current backend contains
                  analysis/performance.py, but the
                  uploaded page-profile route does not
                  demonstrate a dedicated persisted
                  performance result. To populate
                  Core Web Vitals, browser navigation
                  timings and detailed resource analysis,
                  the backend must connect the analyzer
                  to the canonical page data and expose
                  its serialized output through the API.
                </p>
              </div>
            </div>
          </section>
        </>
      )}

      {/* FOOTER */}

      <footer className="flex flex-wrap items-center justify-between gap-3 border-t border-slate-200 pt-4">
        <div className="flex items-center gap-2 text-[10px] text-slate-400">
          <Gauge size={13} />

          Performance · HTTP · Browser · Resources
        </div>

        <span className="text-[10px] text-slate-400">
          SEO Auditor · Performance
        </span>
      </footer>
    </main>
  );
}

export default PerformancePage;
