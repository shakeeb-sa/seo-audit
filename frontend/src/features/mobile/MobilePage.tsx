
/**
 * SEO Auditor - Mobile SEO Dashboard
 *
 * File:
 * frontend/src/features/mobile/MobilePage.tsx
 *
 * Phase 9 - Dashboard feature implementation.
 *
 * Existing backend integration:
 * - crawler/renderer.py
 * - extraction/technical.py
 * - extraction/metadata.py
 * - extraction/page_data.py
 * - api/routes/pages.py
 * - storage/repositories/pages.py
 *
 * Existing API:
 * - GET /api/audits
 * - GET /api/audits/{audit_id}/pages
 * - GET /api/audits/{audit_id}/pages/{page_id}/profile
 *
 * Scope:
 * - Inspect actual viewport declarations.
 * - Compare source and rendered viewport declarations.
 * - Inspect mobile-related technical metadata.
 * - Preserve extraction diagnostics and original evidence.
 * - Do not fabricate mobile device testing or mobile scores.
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
  Info,
  Loader2,
  Monitor,
  RefreshCw,
  Search,
  ShieldAlert,
  Smartphone,
  Tablet,
  XCircle,
} from 'lucide-react';

import {
  auditApi,
  pageApi,
} from '../../lib/api-client';

// ============================================================
// CONSTANTS
// ============================================================

const QUERY_KEY = ['mobile-dashboard'] as const;

const DEFAULT_PAGE_SIZE = 50;

const PAGE_SIZE_OPTIONS = [
  25,
  50,
  100,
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
  extraction_state?: string | null;
};

type PaginatedResponse<T> = {
  items: T[];
  total: number;
  limit: number;
  offset: number;
  has_more: boolean;
};

type TechnicalAttribute = {
  name?: string;
  value?: string | null;
  source?: string;
  occurrence?: number;
  element?: string | null;
  attribute_name?: string | null;
  normalized_value?: string | null;
};

type TechnicalHtmlSignals = {
  source?: string;
  html_available?: boolean;
  html_bytes?: number;
  viewport?: string[];
  technical_metadata?: TechnicalAttribute[];
  technical_attributes?: TechnicalAttribute[];
  html_lang?: string[];
};

type ViewportDifference = {
  source_values?: unknown[];
  rendered_values?: unknown[];
  source_count?: number;
  rendered_count?: number;
  changed?: boolean;
  added_in_rendered?: unknown[];
  missing_from_rendered?: unknown[];
};

type TechnicalPageData = {
  page_url?: string;
  requested_url?: string | null;
  final_url?: string | null;
  http?: Record<string, unknown>;
  source_html?: TechnicalHtmlSignals | null;
  rendered_html?: TechnicalHtmlSignals | null;
  source_rendered_differences?: Record<string, unknown>;
  diagnostics?: Diagnostic[];
  extraction_status?: string;
};

type Diagnostic = {
  diagnostic_id?: string;
  category?: string;
  severity?: string;
  message?: string;
  stage?: string;
  source?: string;
  timestamp?: string;
  details?: Record<string, unknown>;
};

type ExtractionStatus = {
  extractor?: string;
  source?: string;
  status?: string;
  state?: string;
  error_message?: string | null;
  message?: string | null;
};

type CanonicalExtraction = {
  source_html_available?: boolean;
  rendered_html_available?: boolean;
  source_results?: Record<string, unknown>;
  rendered_results?: Record<string, unknown>;
  extraction_results?: Record<string, unknown>;
  extractor_statuses?: ExtractionStatus[];
  extraction_statuses?: ExtractionStatus[];
  diagnostics?: Diagnostic[];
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
  diagnostics?: Diagnostic[];
  canonical_extraction?: CanonicalExtraction | null;
  error_category?: string | null;
  error_message?: string | null;
  [key: string]: unknown;
};

type PageProfileResponse = {
  audit_id: string;
  page_id: string;
  profile: PageProfile;
};

type ViewportSetting = {
  name: string;
  value: string;
};

type ViewportAnalysis = {
  raw: string;
  settings: ViewportSetting[];
  duplicateNames: string[];
  hasDeviceWidth: boolean;
  initialScale: string | null;
  userScalable: string | null;
  minimumScale: string | null;
  maximumScale: string | null;
};

type DetailTab =
  | 'overview'
  | 'viewport'
  | 'metadata'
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

function stableJson(
  value: unknown,
): string {
  if (
    value === null ||
    typeof value !== 'object'
  ) {
    return JSON.stringify(value);
  }

  if (Array.isArray(value)) {
    return `[${value.map(stableJson).join(',')}]`;
  }

  const record = value as Record<string, unknown>;

  return `{${Object.keys(record)
    .sort()
    .map(
      (key) =>
        `${JSON.stringify(key)}:${stableJson(record[key])}`,
    )
    .join(',')}}`;
}

function formatStatusClass(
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

function getAuditLabel(
  audit: AuditRecord,
): string {
  return (
    getText(audit.target) ??
    getText(audit.normalized_site) ??
    audit.audit_id
  );
}

// ============================================================
// CANONICAL EXTRACTION ACCESS
// ============================================================

function getCanonicalExtraction(
  profile: PageProfile,
): CanonicalExtraction {
  return isRecord(profile.canonical_extraction)
    ? profile.canonical_extraction as CanonicalExtraction
    : {};
}

function getSourceResults(
  profile: PageProfile,
): Record<string, unknown> {
  const canonical = getCanonicalExtraction(profile);

  if (isRecord(canonical.source_results)) {
    return canonical.source_results;
  }

  const extraction = isRecord(
    canonical.extraction_results,
  )
    ? canonical.extraction_results
    : profile.extraction_results;

  if (isRecord(extraction)) {
    return isRecord(extraction.source)
      ? extraction.source
      : {};
  }

  return {};
}

function getRenderedResults(
  profile: PageProfile,
): Record<string, unknown> {
  const canonical = getCanonicalExtraction(profile);

  if (isRecord(canonical.rendered_results)) {
    return canonical.rendered_results;
  }

  const extraction = isRecord(
    canonical.extraction_results,
  )
    ? canonical.extraction_results
    : profile.extraction_results;

  if (isRecord(extraction)) {
    return isRecord(extraction.rendered)
      ? extraction.rendered
      : {};
  }

  return {};
}

function getTechnicalData(
  results: Record<string, unknown>,
): TechnicalPageData | null {
  const value = results.technical;

  if (!isRecord(value)) {
    return null;
  }

  return value as TechnicalPageData;
}

function getTechnicalComparison(
  profile: PageProfile,
): ViewportDifference | null {
  const source = getTechnicalData(
    getSourceResults(profile),
  );

  if (!source) {
    return null;
  }

  const differences =
    source.source_rendered_differences;

  if (!isRecord(differences)) {
    return null;
  }

  const viewport = differences.viewport;

  return isRecord(viewport)
    ? viewport as ViewportDifference
    : null;
}

function getTechnicalSignals(
  profile: PageProfile,
) {
  const sourceTechnical = getTechnicalData(
    getSourceResults(profile),
  );

  const renderedTechnical = getTechnicalData(
    getRenderedResults(profile),
  );

  return {
    sourceTechnical,
    renderedTechnical,
    sourceHtml: sourceTechnical?.source_html ?? null,
    renderedHtml:
      renderedTechnical?.source_html ??
      renderedTechnical?.rendered_html ??
      null,
    comparison: getTechnicalComparison(profile),
  };
}

// ============================================================
// VIEWPORT META PARSER
// ============================================================

function analyzeViewport(
  raw: string,
): ViewportAnalysis {
  const settings: ViewportSetting[] = [];

  const counts = new Map<string, number>();

  for (const segment of raw.split(',')) {
    const trimmed = segment.trim();

    if (!trimmed) {
      continue;
    }

    const separator = trimmed.indexOf('=');

    if (separator === -1) {
      settings.push({
        name: trimmed.toLowerCase(),
        value: '',
      });

      continue;
    }

    const name = trimmed
      .slice(0, separator)
      .trim()
      .toLowerCase();

    const value = trimmed
      .slice(separator + 1)
      .trim();

    settings.push({
      name,
      value,
    });

    counts.set(
      name,
      (counts.get(name) ?? 0) + 1,
    );
  }

  const findValue = (
    name: string,
  ): string | null =>
    settings.find(
      (item) => item.name === name,
    )?.value ?? null;

  return {
    raw,
    settings,
    duplicateNames: Array.from(counts.entries())
      .filter(([, count]) => count > 1)
      .map(([name]) => name),
    hasDeviceWidth:
      findValue('width')?.toLowerCase() ===
      'device-width',
    initialScale: findValue('initial-scale'),
    userScalable: findValue('user-scalable'),
    minimumScale: findValue('minimum-scale'),
    maximumScale: findValue('maximum-scale'),
  };
}

// ============================================================
// MOBILE METADATA
// ============================================================

const MOBILE_METADATA_NAMES = new Set([
  'viewport',
  'format-detection',
  'mobile-web-app-capable',
  'apple-mobile-web-app-capable',
  'apple-mobile-web-app-status-bar-style',
  'apple-mobile-web-app-title',
  'msapplication-tap-highlight',
  'msapplication-tilecolor',
  'msapplication-config',
]);

function getMobileMetadata(
  signals: TechnicalHtmlSignals | null,
): TechnicalAttribute[] {
  if (!signals) {
    return [];
  }

  const candidates = [
    ...getArray<TechnicalAttribute>(
      signals.technical_metadata,
    ),
    ...getArray<TechnicalAttribute>(
      signals.technical_attributes,
    ),
  ];

  const seen = new Set<string>();

  return candidates.filter((item) => {
    const name = (
      getText(item.name) ??
      getText(item.attribute_name) ??
      ''
    ).toLowerCase();

    const key = [
      name,
      item.value ?? '',
      item.occurrence ?? '',
    ].join('|');

    if (
      !MOBILE_METADATA_NAMES.has(name) ||
      seen.has(key)
    ) {
      return false;
    }

    seen.add(key);

    return true;
  });
}

function getViewportValues(
  signals: TechnicalHtmlSignals | null,
): string[] {
  return getArray<string>(
    signals?.viewport,
  ).filter(
    (value): value is string =>
      typeof value === 'string',
  );
}

// ============================================================
// COMPONENTS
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
        formatStatusClass(value),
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
            Unable to retrieve mobile SEO information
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
  value: boolean | null;
  description: string;
}) {
  const Icon =
    value === true
      ? CheckCircle2
      : value === false
        ? XCircle
        : Info;

  const color =
    value === true
      ? 'text-green-600'
      : value === false
        ? 'text-amber-600'
        : 'text-slate-400';

  const status =
    value === true
      ? 'Available'
      : value === false
        ? 'Not available'
        : 'Not recorded';

  return (
    <article className="rounded-xl border border-slate-200 bg-white p-4">
      <div className="flex items-start justify-between gap-3">
        <div>
          <p className="text-xs font-semibold text-slate-800">
            {label}
          </p>

          <p className="mt-2 text-sm font-semibold text-slate-900">
            {status}
          </p>
        </div>

        <Icon
          size={20}
          className={color}
        />
      </div>

      <p className="mt-2 text-[10px] leading-5 text-slate-500">
        {description}
      </p>
    </article>
  );
}

// ============================================================
// VIEWPORT DECLARATION CARD
// ============================================================

function ViewportCard({
  label,
  values,
  onInspect,
}: {
  label: string;
  values: string[];
  onInspect: () => void;
}) {
  return (
    <article className="rounded-xl border border-slate-200 bg-white p-4">
      <div className="flex items-center justify-between gap-3">
        <p className="text-xs font-semibold text-slate-800">
          {label}
        </p>

        <span className="rounded-full bg-slate-100 px-2.5 py-1 text-[10px] font-semibold text-slate-600">
          {values.length} declaration(s)
        </span>
      </div>

      {values.length === 0 ? (
        <p className="mt-3 text-xs text-slate-400">
          No viewport declaration returned.
        </p>
      ) : (
        <div className="mt-3 space-y-2">
          {values.map((value, index) => (
            <pre
              key={`${value}-${index}`}
              className="overflow-x-auto whitespace-pre-wrap break-all rounded-lg bg-slate-50 p-3 font-mono text-[10px] leading-5 text-slate-700"
            >
              {value}
            </pre>
          ))}
        </div>
      )}

      <button
        type="button"
        onClick={onInspect}
        className="mt-3 text-[10px] font-semibold text-blue-700 hover:underline"
      >
        Inspect declarations
      </button>
    </article>
  );
}

// ============================================================
// VIEWPORT SETTINGS TABLE
// ============================================================

function ViewportSettingsTable({
  analysis,
}: {
  analysis: ViewportAnalysis;
}) {
  if (analysis.settings.length === 0) {
    return (
      <EmptyState
        title="No viewport settings available"
        description="The returned viewport declaration did not contain any parseable settings."
      />
    );
  }

  return (
    <div className="overflow-x-auto rounded-lg border border-slate-200">
      <table className="w-full min-w-[400px] text-left">
        <thead className="bg-slate-50">
          <tr>
            <th className="px-3 py-3 text-[10px] font-semibold uppercase tracking-wide text-slate-500">
              Setting
            </th>

            <th className="px-3 py-3 text-[10px] font-semibold uppercase tracking-wide text-slate-500">
              Value
            </th>
          </tr>
        </thead>

        <tbody className="divide-y divide-slate-100">
          {analysis.settings.map((item, index) => (
            <tr key={`${item.name}-${index}`}>
              <td className="px-3 py-3 text-xs font-semibold text-slate-800">
                {item.name}
              </td>

              <td className="break-all px-3 py-3 font-mono text-xs text-slate-600">
                {item.value || '(empty)'}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

// ============================================================
// MOBILE METADATA TABLE
// ============================================================

function MobileMetadataTable({
  records,
}: {
  records: TechnicalAttribute[];
}) {
  if (records.length === 0) {
    return (
      <EmptyState
        title="No mobile-specific metadata returned"
        description="The technical extractor did not return any of the recognized mobile-related metadata declarations for this HTML representation."
      />
    );
  }

  return (
    <div className="overflow-x-auto rounded-lg border border-slate-200">
      <table className="w-full min-w-[600px] text-left">
        <thead className="bg-slate-50">
          <tr>
            {[
              'Metadata name',
              'Value',
              'Source',
              'Occurrence',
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
          {records.map((item, index) => (
            <tr key={`${item.name}-${index}`}>
              <td className="px-3 py-3 text-xs font-semibold text-slate-800">
                {item.name ??
                  item.attribute_name ??
                  'Unknown'}
              </td>

              <td className="max-w-[300px] break-all px-3 py-3 text-xs text-slate-600">
                {item.value ?? 'Empty'}
              </td>

              <td className="px-3 py-3 text-xs text-slate-500">
                {formatLabel(item.source)}
              </td>

              <td className="px-3 py-3 text-xs text-slate-500">
                {item.occurrence ?? 'Not recorded'}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

// ============================================================
// SOURCE / RENDERED COMPARISON
// ============================================================

function ComparisonPanel({
  comparison,
}: {
  comparison: ViewportDifference | null;
}) {
  if (!comparison) {
    return (
      <EmptyState
        title="Viewport comparison unavailable"
        description="The selected page does not contain a recorded technical source-versus-rendered viewport comparison."
        icon={<ArrowDownUp size={20} />}
      />
    );
  }

  const sourceValues =
    getArray<unknown>(comparison.source_values);

  const renderedValues =
    getArray<unknown>(comparison.rendered_values);

  const changed =
    getBoolean(comparison.changed);

  return (
    <div className="rounded-xl border border-slate-200 bg-white p-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <p className="text-xs font-semibold text-slate-900">
            Viewport declaration comparison
          </p>

          <p className="mt-1 text-[10px] text-slate-500">
            Technical extractor comparison result
          </p>
        </div>

        <StatusBadge
          value={
            changed === true
              ? 'warning'
              : changed === false
                ? 'success'
                : 'unknown'
          }
        />
      </div>

      <div className="mt-4 grid grid-cols-1 gap-3 sm:grid-cols-2">
        <div className="rounded-lg bg-slate-50 p-3">
          <p className="text-[10px] font-semibold text-slate-500">
            Source declarations
          </p>

          <p className="mt-2 text-xl font-semibold text-slate-900">
            {formatNumber(
              comparison.source_count ??
              sourceValues.length,
            )}
          </p>

          {sourceValues.map((value, index) => (
            <pre
              key={index}
              className="mt-2 whitespace-pre-wrap break-all text-[10px] text-slate-600"
            >
              {String(value)}
            </pre>
          ))}
        </div>

        <div className="rounded-lg bg-slate-50 p-3">
          <p className="text-[10px] font-semibold text-slate-500">
            Rendered declarations
          </p>

          <p className="mt-2 text-xl font-semibold text-slate-900">
            {formatNumber(
              comparison.rendered_count ??
              renderedValues.length,
            )}
          </p>

          {renderedValues.map((value, index) => (
            <pre
              key={index}
              className="mt-2 whitespace-pre-wrap break-all text-[10px] text-slate-600"
            >
              {String(value)}
            </pre>
          ))}
        </div>
      </div>

      <div className="mt-4 grid grid-cols-1 gap-3 sm:grid-cols-2">
        <div>
          <p className="text-[10px] font-semibold text-slate-500">
            Added in rendered HTML
          </p>

          <p className="mt-1 text-xs text-slate-700">
            {formatNumber(
              getArray(comparison.added_in_rendered).length,
            )}
          </p>
        </div>

        <div>
          <p className="text-[10px] font-semibold text-slate-500">
            Missing from rendered HTML
          </p>

          <p className="mt-1 text-xs text-slate-700">
            {formatNumber(
              getArray(comparison.missing_from_rendered).length,
            )}
          </p>
        </div>
      </div>

      <p className="mt-3 text-[10px] leading-5 text-slate-500">
        A difference is an observed extraction difference,
        not automatically a mobile SEO issue.
      </p>
    </div>
  );
}

// ============================================================
// DIAGNOSTICS
// ============================================================

function DiagnosticsPanel({
  diagnostics,
}: {
  diagnostics: Diagnostic[];
}) {
  if (diagnostics.length === 0) {
    return (
      <EmptyState
        title="No page diagnostics returned"
        description="The selected page profile did not return any page-level diagnostics."
      />
    );
  }

  return (
    <div className="space-y-3">
      {diagnostics.map((item, index) => (
        <article
          key={
            item.diagnostic_id ??
            `${item.category}-${index}`
          }
          className="rounded-lg border border-slate-200 p-4"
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

          <div className="mt-3 flex flex-wrap gap-x-4 gap-y-2 text-[10px] text-slate-400">
            {item.stage && (
              <span>
                Stage: {formatLabel(item.stage)}
              </span>
            )}

            {item.source && (
              <span>
                Source: {item.source}
              </span>
            )}

            {item.timestamp && (
              <span>
                {formatDate(item.timestamp)}
              </span>
            )}
          </div>

          {item.details &&
            Object.keys(item.details).length > 0 && (
              <details className="mt-3">
                <summary className="cursor-pointer text-[10px] font-semibold text-blue-700">
                  View diagnostic details
                </summary>

                <pre className="mt-2 max-h-64 overflow-auto whitespace-pre-wrap break-all rounded-md bg-slate-50 p-3 text-[10px] text-slate-600">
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
        title="No extractor statuses returned"
        description="The page profile did not return individual extractor execution statuses."
      />
    );
  }

  return (
    <div className="overflow-x-auto rounded-lg border border-slate-200">
      <table className="w-full min-w-[550px] text-left">
        <thead className="bg-slate-50">
          <tr>
            {[
              'Extractor',
              'Source',
              'Status',
              'Message',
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
          {statuses.map((item, index) => (
            <tr key={`${item.extractor}-${index}`}>
              <td className="px-3 py-3 text-xs font-semibold text-slate-800">
                {formatLabel(item.extractor)}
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
// MAIN MOBILE PAGE
// ============================================================

export function MobilePage() {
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

  // ----------------------------------------------------------
  // DETAIL TABS
  // ----------------------------------------------------------

  const [activeTab, setActiveTab] =
    useState<DetailTab>('overview');

  const [selectedViewportSource, setSelectedViewportSource] =
    useState<'source' | 'rendered'>('source');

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
  // PAGINATED PAGE INVENTORY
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
  // TECHNICAL EXTRACTION
  // ----------------------------------------------------------

  const technical = useMemo(
    () =>
      profile
        ? getTechnicalSignals(profile)
        : {
            sourceTechnical: null,
            renderedTechnical: null,
            sourceHtml: null,
            renderedHtml: null,
            comparison: null,
          },
    [profile],
  );

  const sourceViewportValues = useMemo(
    () =>
      getViewportValues(
        technical.sourceHtml,
      ),
    [technical.sourceHtml],
  );

  const renderedViewportValues = useMemo(
    () =>
      getViewportValues(
        technical.renderedHtml,
      ),
    [technical.renderedHtml],
  );

  const sourceMobileMetadata = useMemo(
    () =>
      getMobileMetadata(
        technical.sourceHtml,
      ),
    [technical.sourceHtml],
  );

  const renderedMobileMetadata = useMemo(
    () =>
      getMobileMetadata(
        technical.renderedHtml,
      ),
    [technical.renderedHtml],
  );

  const sourceViewportAnalysis = useMemo(
    () =>
      sourceViewportValues.map(analyzeViewport),
    [sourceViewportValues],
  );

  const renderedViewportAnalysis = useMemo(
    () =>
      renderedViewportValues.map(analyzeViewport),
    [renderedViewportValues],
  );

  // ----------------------------------------------------------
  // DIAGNOSTICS AND STATUSES
  // ----------------------------------------------------------

  const canonical = profile
    ? getCanonicalExtraction(profile)
    : {};

  const diagnostics = useMemo(
    () =>
      profile
        ? getArray<Diagnostic>(
            profile.diagnostics ??
            canonical.diagnostics,
          )
        : [],
    [profile, canonical.diagnostics],
  );

  const statuses = useMemo(
    () =>
      profile
        ? getArray<ExtractionStatus>(
            profile.extraction_statuses ??
            canonical.extractor_statuses ??
            canonical.extraction_statuses,
          )
        : [],
    [
      profile,
      canonical.extractor_statuses,
      canonical.extraction_statuses,
    ],
  );

  // ----------------------------------------------------------
  // COUNTS AND FLAGS
  // ----------------------------------------------------------

  const sourceAvailable =
    getBoolean(
      profile?.source_html_available ??
      canonical.source_html_available,
    );

  const renderedAvailable =
    getBoolean(
      profile?.rendered_dom_available ??
      canonical.rendered_html_available,
    );

  const sourceViewportCount =
    sourceViewportValues.length;

  const renderedViewportCount =
    renderedViewportValues.length;

  const sourceMobileMetadataCount =
    sourceMobileMetadata.length;

  const renderedMobileMetadataCount =
    renderedMobileMetadata.length;

  const duplicateViewportCount =
    sourceViewportAnalysis.filter(
      (item) =>
        item.duplicateNames.length > 0,
    ).length;

  const viewportComparisonChanged =
    getBoolean(
      technical.comparison?.changed,
    );

  const sourceDeviceWidthCount =
    sourceViewportAnalysis.filter(
      (item) => item.hasDeviceWidth,
    ).length;

  const renderedDeviceWidthCount =
    renderedViewportAnalysis.filter(
      (item) => item.hasDeviceWidth,
    ).length;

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
    setSelectedViewportSource('source');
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
          Mobile SEO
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
            <Smartphone size={22} />
          </div>

          <div>
            <h1 className="text-2xl font-semibold tracking-tight text-slate-900">
              Mobile SEO
            </h1>

            <p className="mt-1 text-xs text-slate-500">
              Inspect viewport declarations, mobile-related
              metadata and source versus rendered technical
              evidence.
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
          description="Choose a saved audit to inspect mobile-related technical signals."
        />

        {audits.length === 0 ? (
          <EmptyState
            title="No saved audits available"
            description="Create a website audit before inspecting mobile SEO information."
          />
        ) : (
          <>
            <label
              htmlFor="mobile-audit-select"
              className="mb-2 block text-xs font-semibold text-slate-700"
            >
              Website audit
            </label>

            <select
              id="mobile-audit-select"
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
          {/* SCOPE NOTICE */}

          <section className="rounded-xl border border-blue-200 bg-blue-50/50 p-4">
            <div className="flex items-start gap-3">
              <Info
                size={17}
                className="mt-0.5 shrink-0 text-blue-700"
              />

              <div>
                <h2 className="text-xs font-semibold text-blue-900">
                  Mobile inspection coverage
                </h2>

                <p className="mt-1 text-[11px] leading-5 text-blue-800">
                  This dashboard currently inspects recorded
                  HTML viewport declarations, mobile-related
                  technical metadata and source/rendered
                  extraction differences. It does not claim
                  to perform independent mobile-device
                  emulation, real-device testing or visual
                  responsive-layout verification.
                </p>
              </div>
            </div>
          </section>

          {/* DEVICE VIEWPORT EXPLANATION */}

          <section className="grid grid-cols-1 gap-3 sm:grid-cols-3">
            <article className="rounded-xl border border-slate-200 bg-white p-4">
              <div className="flex h-10 w-10 items-center justify-center rounded-lg bg-blue-50 text-blue-600">
                <Smartphone size={20} />
              </div>

              <h3 className="mt-3 text-xs font-semibold text-slate-800">
                Mobile viewport
              </h3>

              <p className="mt-2 text-[10px] leading-5 text-slate-500">
                Inspects the declared viewport width,
                initial scale and other viewport settings.
              </p>
            </article>

            <article className="rounded-xl border border-slate-200 bg-white p-4">
              <div className="flex h-10 w-10 items-center justify-center rounded-lg bg-blue-50 text-blue-600">
                <Tablet size={20} />
              </div>

              <h3 className="mt-3 text-xs font-semibold text-slate-800">
                Responsive declarations
              </h3>

              <p className="mt-2 text-[10px] leading-5 text-slate-500">
                Reviews the viewport declarations preserved
                in source and rendered HTML.
              </p>
            </article>

            <article className="rounded-xl border border-slate-200 bg-white p-4">
              <div className="flex h-10 w-10 items-center justify-center rounded-lg bg-blue-50 text-blue-600">
                <Monitor size={20} />
              </div>

              <h3 className="mt-3 text-xs font-semibold text-slate-800">
                Rendering configuration
              </h3>

              <p className="mt-2 text-[10px] leading-5 text-slate-500">
                The existing renderer's default viewport
                is 1366 × 768, not a mobile-device profile.
              </p>
            </article>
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
                  Select an audited page to inspect its
                  mobile-related technical evidence.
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
                  <table className="w-full min-w-[850px] text-left">
                    <thead className="bg-slate-50">
                      <tr>
                        {[
                          'Page URL',
                          'Title',
                          'HTTP status',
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
                    Mobile technical inspection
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

                  {/* AVAILABILITY */}

                  <section>
                    <SectionHeader
                      title="HTML evidence availability"
                      description="Availability flags come from the canonical page extraction record."
                    />

                    <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                      <AvailabilityCard
                        label="Source HTML"
                        value={sourceAvailable}
                        description="Original HTTP source HTML availability."
                      />

                      <AvailabilityCard
                        label="Rendered DOM"
                        value={renderedAvailable}
                        description="Browser-rendered DOM availability."
                      />
                    </div>
                  </section>

                  {/* MOBILE METRICS */}

                  <section>
                    <SectionHeader
                      title="Mobile-related technical evidence"
                      description="Counts reflect the actual extraction results returned by the backend."
                    />

                    <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 xl:grid-cols-4">
                      <MetricCard
                        label="Source viewport"
                        value={formatNumber(sourceViewportCount)}
                        description="Viewport declarations extracted from source HTML."
                        icon={<Smartphone size={19} />}
                      />

                      <MetricCard
                        label="Rendered viewport"
                        value={formatNumber(renderedViewportCount)}
                        description="Viewport declarations extracted from rendered HTML."
                        icon={<Code2 size={19} />}
                      />

                      <MetricCard
                        label="Mobile metadata"
                        value={formatNumber(
                          sourceMobileMetadataCount +
                          renderedMobileMetadataCount,
                        )}
                        description="Recognized mobile metadata occurrences across both representations."
                        icon={<FileCode2 size={19} />}
                      />

                      <MetricCard
                        label="Duplicate viewport sets"
                        value={formatNumber(duplicateViewportCount)}
                        description="Source viewport declarations containing repeated setting names."
                        icon={<AlertTriangle size={19} />}
                      />
                    </div>

                    <p className="mt-3 text-[10px] leading-5 text-slate-500">
                      These are extraction counts, not mobile
                      compatibility scores.
                    </p>
                  </section>

                  {/* VIEWPORT PRESENCE */}

                  <section className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                    <div className="rounded-xl border border-slate-200 bg-white p-4">
                      <p className="text-[10px] font-semibold uppercase tracking-wide text-slate-400">
                        Source device-width declarations
                      </p>

                      <p className="mt-2 text-2xl font-semibold text-slate-900">
                        {formatNumber(sourceDeviceWidthCount)}
                      </p>

                      <p className="mt-1 text-[10px] text-slate-500">
                        Source viewport declarations with width=device-width.
                      </p>
                    </div>

                    <div className="rounded-xl border border-slate-200 bg-white p-4">
                      <p className="text-[10px] font-semibold uppercase tracking-wide text-slate-400">
                        Rendered device-width declarations
                      </p>

                      <p className="mt-2 text-2xl font-semibold text-slate-900">
                        {formatNumber(renderedDeviceWidthCount)}
                      </p>

                      <p className="mt-1 text-[10px] text-slate-500">
                        Rendered viewport declarations with width=device-width.
                      </p>
                    </div>
                  </section>

                  {/* SOURCE / RENDERED COMPARISON */}

                  <section>
                    <SectionHeader
                      title="Source versus rendered viewport"
                      description="Uses the technical extractor's recorded viewport comparison."
                    />

                    <ComparisonPanel
                      comparison={technical.comparison}
                    />

                    {viewportComparisonChanged !== null && (
                      <p className="mt-3 text-[10px] text-slate-500">
                        Recorded comparison changed:{' '}
                        <strong>
                          {viewportComparisonChanged
                            ? 'Yes'
                            : 'No'}
                        </strong>
                      </p>
                    )}
                  </section>

                  {/* DETAIL TABS */}

                  <section className="overflow-hidden rounded-xl border border-slate-200">
                    <header className="border-b border-slate-200 p-4">
                      <h3 className="text-sm font-semibold text-slate-900">
                        Mobile evidence inspector
                      </h3>

                      <div className="mt-4 flex gap-2 overflow-x-auto pb-1">
                        {([
                          ['overview', 'Overview'],
                          ['viewport', 'Viewport'],
                          ['metadata', 'Mobile metadata'],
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
                          <section>
                            <SectionHeader
                              title="Viewport declarations"
                              description="Original declarations returned by the technical extractor."
                            />

                            <div className="grid grid-cols-1 gap-3 xl:grid-cols-2">
                              <ViewportCard
                                label="Source HTML"
                                values={sourceViewportValues}
                                onInspect={() => {
                                  setSelectedViewportSource('source');
                                  setActiveTab('viewport');
                                }}
                              />

                              <ViewportCard
                                label="Rendered HTML"
                                values={renderedViewportValues}
                                onInspect={() => {
                                  setSelectedViewportSource('rendered');
                                  setActiveTab('viewport');
                                }}
                              />
                            </div>
                          </section>

                          <section>
                            <SectionHeader
                              title="Mobile-related metadata"
                              description="Extracted mobile-specific declarations."
                            />

                            <div className="grid grid-cols-1 gap-3 xl:grid-cols-2">
                              <div>
                                <p className="mb-2 text-[10px] font-semibold text-slate-600">
                                  Source metadata
                                </p>

                                <MobileMetadataTable
                                  records={sourceMobileMetadata}
                                />
                              </div>

                              <div>
                                <p className="mb-2 text-[10px] font-semibold text-slate-600">
                                  Rendered metadata
                                </p>

                                <MobileMetadataTable
                                  records={renderedMobileMetadata}
                                />
                              </div>
                            </div>
                          </section>
                        </>
                      )}

                      {/* VIEWPORT TAB */}

                      {activeTab === 'viewport' && (
                        <div className="space-y-4">
                          <div className="flex flex-wrap gap-2">
                            <button
                              type="button"
                              onClick={() =>
                                setSelectedViewportSource('source')
                              }
                              className={[
                                'rounded-lg px-3 py-2 text-[10px] font-semibold',
                                selectedViewportSource === 'source'
                                  ? 'bg-blue-600 text-white'
                                  : 'border border-slate-200 text-slate-600',
                              ].join(' ')}
                            >
                              Source HTML
                            </button>

                            <button
                              type="button"
                              onClick={() =>
                                setSelectedViewportSource('rendered')
                              }
                              className={[
                                'rounded-lg px-3 py-2 text-[10px] font-semibold',
                                selectedViewportSource === 'rendered'
                                  ? 'bg-blue-600 text-white'
                                  : 'border border-slate-200 text-slate-600',
                              ].join(' ')}
                            >
                              Rendered HTML
                            </button>
                          </div>

                          {(() => {
                            const analyses =
                              selectedViewportSource === 'source'
                                ? sourceViewportAnalysis
                                : renderedViewportAnalysis;

                            return analyses.length === 0 ? (
                              <EmptyState
                                title="No viewport declarations"
                                description={`No viewport declaration was returned for ${selectedViewportSource} HTML.`}
                              />
                            ) : (
                              <div className="space-y-4">
                                {analyses.map(
                                  (analysis, index) => (
                                    <article
                                      key={`${analysis.raw}-${index}`}
                                      className="rounded-xl border border-slate-200 p-4"
                                    >
                                      <div className="flex flex-wrap items-center justify-between gap-2">
                                        <h4 className="text-xs font-semibold text-slate-800">
                                          Viewport declaration {index + 1}
                                        </h4>

                                        <span className="text-[10px] text-slate-400">
                                          {selectedViewportSource} HTML
                                        </span>
                                      </div>

                                      <pre className="mt-3 whitespace-pre-wrap break-all rounded-lg bg-slate-950 p-3 font-mono text-[10px] leading-5 text-slate-100">
                                        {analysis.raw}
                                      </pre>

                                      <div className="mt-4">
                                        <SectionHeader
                                          title="Parsed settings"
                                        />

                                        <ViewportSettingsTable
                                          analysis={analysis}
                                        />
                                      </div>

                                      <div className="mt-4 grid grid-cols-1 gap-3 sm:grid-cols-2">
                                        <div className="rounded-lg bg-slate-50 p-3">
                                          <p className="text-[10px] text-slate-500">
                                            Device width
                                          </p>

                                          <p className="mt-1 text-xs font-semibold text-slate-800">
                                            {analysis.hasDeviceWidth
                                              ? 'device-width declared'
                                              : 'device-width not declared'}
                                          </p>
                                        </div>

                                        <div className="rounded-lg bg-slate-50 p-3">
                                          <p className="text-[10px] text-slate-500">
                                            Initial scale
                                          </p>

                                          <p className="mt-1 text-xs font-semibold text-slate-800">
                                            {analysis.initialScale ??
                                              'Not declared'}
                                          </p>
                                        </div>

                                        <div className="rounded-lg bg-slate-50 p-3">
                                          <p className="text-[10px] text-slate-500">
                                            User scalable
                                          </p>

                                          <p className="mt-1 text-xs font-semibold text-slate-800">
                                            {analysis.userScalable ??
                                              'Not declared'}
                                          </p>
                                        </div>

                                        <div className="rounded-lg bg-slate-50 p-3">
                                          <p className="text-[10px] text-slate-500">
                                            Duplicate setting names
                                          </p>

                                          <p className="mt-1 break-all text-xs font-semibold text-slate-800">
                                            {analysis.duplicateNames.length > 0
                                              ? analysis.duplicateNames.join(', ')
                                              : 'None detected'}
                                          </p>
                                        </div>
                                      </div>
                                    </article>
                                  ),
                                )}
                              </div>
                            );
                          })()}
                        </div>
                      )}

                      {/* MOBILE METADATA TAB */}

                      {activeTab === 'metadata' && (
                        <div className="space-y-5">
                          <section>
                            <SectionHeader
                              title="Source HTML mobile metadata"
                              description="Mobile-related technical metadata extracted from the original HTML."
                            />

                            <MobileMetadataTable
                              records={sourceMobileMetadata}
                            />
                          </section>

                          <section>
                            <SectionHeader
                              title="Rendered HTML mobile metadata"
                              description="Mobile-related technical metadata extracted from the rendered HTML."
                            />

                            <MobileMetadataTable
                              records={renderedMobileMetadata}
                            />
                          </section>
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
                                  Diagnostic interpretation
                                </p>

                                <p className="mt-1 text-[11px] leading-5 text-amber-800">
                                  Missing viewport declarations
                                  and source/rendered differences
                                  are observations. They are not
                                  automatically proof of a mobile
                                  usability failure.
                                </p>
                              </div>
                            </div>
                          </section>

                          <section>
                            <SectionHeader
                              title="Page extraction diagnostics"
                            />

                            <DiagnosticsPanel
                              diagnostics={diagnostics}
                            />
                          </section>

                          <section>
                            <SectionHeader
                              title="Extractor execution statuses"
                            />

                            <ExtractionStatusTable
                              statuses={statuses}
                            />
                          </section>

                          {profile.error_category && (
                            <section className="rounded-lg border border-red-200 bg-red-50 p-4">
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
                            </section>
                          )}
                        </div>
                      )}

                      {/* RAW EVIDENCE TAB */}

                      {activeTab === 'evidence' && (
                        <div className="space-y-4">
                          <section>
                            <SectionHeader
                              title="Source technical extraction"
                            />

                            <pre className="max-h-[500px] overflow-auto whitespace-pre-wrap break-all rounded-lg bg-slate-950 p-4 font-mono text-[10px] leading-5 text-slate-100">
                              {safeJson(
                                technical.sourceTechnical,
                              )}
                            </pre>
                          </section>

                          <section>
                            <SectionHeader
                              title="Rendered technical extraction"
                            />

                            <pre className="max-h-[500px] overflow-auto whitespace-pre-wrap break-all rounded-lg bg-slate-950 p-4 font-mono text-[10px] leading-5 text-slate-100">
                              {safeJson(
                                technical.renderedTechnical,
                              )}
                            </pre>
                          </section>

                          <section>
                            <SectionHeader
                              title="Viewport comparison evidence"
                            />

                            <pre className="max-h-[400px] overflow-auto whitespace-pre-wrap break-all rounded-lg bg-slate-950 p-4 font-mono text-[10px] leading-5 text-slate-100">
                              {safeJson(
                                technical.comparison,
                              )}
                            </pre>
                          </section>

                          <section>
                            <SectionHeader
                              title="Complete canonical extraction record"
                            />

                            <details className="rounded-lg border border-slate-200">
                              <summary className="cursor-pointer px-4 py-3 text-xs font-semibold text-slate-700">
                                Expand canonical extraction
                              </summary>

                              <pre className="max-h-[600px] overflow-auto whitespace-pre-wrap break-all border-t border-slate-200 bg-slate-950 p-4 font-mono text-[10px] leading-5 text-slate-100">
                                {safeJson(canonical)}
                              </pre>
                            </details>
                          </section>

                          <section>
                            <SectionHeader
                              title="Complete page profile"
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

                  {/* MOBILE TESTING LIMITATION */}

                  <section className="rounded-xl border border-blue-200 bg-blue-50/50 p-4">
                    <div className="flex items-start gap-3">
                      <ShieldAlert
                        size={17}
                        className="mt-0.5 shrink-0 text-blue-600"
                      />

                      <div>
                        <h3 className="text-xs font-semibold text-blue-900">
                          Actual mobile-device testing
                        </h3>

                        <p className="mt-1 text-[11px] leading-5 text-blue-800">
                          The existing renderer's default
                          browser viewport is 1366 × 768.
                          The current canonical page-profile
                          API does not establish a separate
                          mobile-emulation result. Therefore,
                          this page does not claim to have
                          tested mobile layout overflow,
                          touch targets, device-specific
                          screenshots or real mobile
                          rendering.
                        </p>
                      </div>
                    </div>
                  </section>

                  {/* ERROR EVIDENCE */}

                  {profile.error_message && (
                    <section className="rounded-xl border border-amber-200 bg-amber-50/60 p-4">
                      <div className="flex items-start gap-3">
                        <AlertTriangle
                          size={17}
                          className="mt-0.5 shrink-0 text-amber-700"
                        />

                        <div>
                          <p className="text-xs font-semibold text-amber-900">
                            Recorded page error
                          </p>

                          <p className="mt-2 break-words text-[11px] leading-5 text-amber-800">
                            {profile.error_message}
                          </p>
                        </div>
                      </div>
                    </section>
                  )}
                </div>
              )}
            </section>
          )}

          {/* FEATURE EXPLANATION */}

          <section className="rounded-xl border border-slate-200 bg-white p-5">
            <SectionHeader
              title="Mobile SEO inspection capabilities"
              description="The current dashboard uses the technical extraction evidence already available in the project."
            />

            <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
              {[
                {
                  title: 'Viewport declaration',
                  description:
                    'Inspect width, initial scale, user scaling and other declared viewport properties.',
                  icon: <Smartphone size={19} />,
                },
                {
                  title: 'Mobile metadata',
                  description:
                    'Review recognized mobile-specific metadata declarations and their original values.',
                  icon: <FileCode2 size={19} />,
                },
                {
                  title: 'Source/rendered differences',
                  description:
                    'Identify viewport declarations that changed or appeared during HTML rendering.',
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
                  Viewport declarations, mobile metadata
                  and extraction differences are preserved
                  as technical observations. A complete
                  mobile usability audit requires additional
                  mobile-device rendering and layout
                  inspection capabilities. This dashboard
                  does not invent those results.
                </p>
              </div>
            </div>
          </section>
        </>
      )}

      {/* FOOTER */}

      <footer className="flex flex-wrap items-center justify-between gap-3 border-t border-slate-200 pt-4">
        <div className="flex items-center gap-2 text-[10px] text-slate-400">
          <Smartphone size={13} />

          Mobile SEO · Viewport · Technical metadata
        </div>

        <span className="text-[10px] text-slate-400">
          SEO Auditor · Mobile
        </span>
      </footer>
    </main>
  );
}

export default MobilePage;
