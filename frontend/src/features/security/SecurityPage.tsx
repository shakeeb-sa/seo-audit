
/**
 * SEO Auditor - Security Dashboard
 *
 * File:
 * frontend/src/features/security/SecurityPage.tsx
 *
 * Phase 9 - Dashboard feature implementation.
 *
 * Backend source:
 * - analysis/security.py
 * - extraction/technical.py
 * - extraction/page_data.py
 * - api/routes/pages.py
 * - api/routes/findings.py
 * - storage/repositories/pages.py
 *
 * Security result contract:
 * - SecurityAnalysisResult
 * - SecurityPageResult
 * - SecurityHeaderRecord
 * - CookieRecord
 * - ResourceSecurityRecord
 * - SecurityFinding
 * - SecurityDiagnostic
 *
 * Important:
 * - No active penetration testing is performed.
 * - No security score is invented.
 * - Missing observations are not treated as secure.
 * - Raw HTTP headers are distinguished from analyzed
 *   security-header records.
 * - Cookie values are never displayed by this page.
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
  ArrowUpDown,
  CheckCircle2,
  ChevronDown,
  ChevronLeft,
  ChevronRight,
  CircleHelp,
  Code2,
  ExternalLink,
  FileSearch,
  Filter,
  Globe,
  Info,
  Loader2,
  Lock,
  RefreshCw,
  Search,
  Shield,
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
  'security-dashboard',
] as const;

const DEFAULT_PAGE_SIZE = 50;

const PAGE_SIZE_OPTIONS = [
  25,
  50,
  100,
] as const;

const SECURITY_HEADERS = [
  {
    name: 'Strict-Transport-Security',
    key: 'strict-transport-security',
    category: 'Transport security',
  },
  {
    name: 'Content-Security-Policy',
    key: 'content-security-policy',
    category: 'Content security',
  },
  {
    name: 'X-Frame-Options',
    key: 'x-frame-options',
    category: 'Clickjacking protection',
  },
  {
    name: 'X-Content-Type-Options',
    key: 'x-content-type-options',
    category: 'Content type security',
  },
  {
    name: 'Referrer-Policy',
    key: 'referrer-policy',
    category: 'Privacy',
  },
  {
    name: 'Permissions-Policy',
    key: 'permissions-policy',
    category: 'Browser permissions',
  },
  {
    name: 'Cross-Origin-Opener-Policy',
    key: 'cross-origin-opener-policy',
    category: 'Cross-origin isolation',
  },
  {
    name: 'Cross-Origin-Embedder-Policy',
    key: 'cross-origin-embedder-policy',
    category: 'Cross-origin isolation',
  },
  {
    name: 'Cross-Origin-Resource-Policy',
    key: 'cross-origin-resource-policy',
    category: 'Cross-origin isolation',
  },
  {
    name: 'Origin-Agent-Cluster',
    key: 'origin-agent-cluster',
    category: 'Origin isolation',
  },
  {
    name: 'X-Permitted-Cross-Domain-Policies',
    key: 'x-permitted-cross-domain-policies',
    category: 'Legacy plugin security',
  },
] as const;

type Severity =
  | 'critical'
  | 'high'
  | 'medium'
  | 'low'
  | 'info'
  | 'unknown';

type SeverityFilter =
  | 'all'
  | Severity;

type SecurityTab =
  | 'overview'
  | 'findings'
  | 'headers'
  | 'cookies'
  | 'resources'
  | 'diagnostics'
  | 'evidence';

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

type SecurityHeaderRecord = {
  name?: string;
  normalized_name?: string;
  present?: boolean;
  value?: string | null;
  values?: string[];
  source_method?: string;
  inspection_status?: string;
  category?: string;
};

type SecurityCookieRecord = {
  name?: string;
  domain?: string | null;
  path?: string | null;
  secure?: boolean | null;
  http_only?: boolean | null;
  same_site?: string | null;
  expires?: string | null;
  max_age?: number | null;
  partitioned?: boolean | null;
  priority?: string | null;
  host_only?: boolean | null;
  prefix?: string | null;
  source_method?: string;
  inspection_status?: string;
  issues?: string[];
};

type SecurityResourceRecord = {
  resource_url?: string;
  normalized_url?: string | null;
  resource_type?: string;
  page_url?: string;
  scheme?: string;
  is_mixed_content?: boolean;
  is_insecure?: boolean;
  classification?: string;
  status_code?: number | null;
  source_method?: string;
  initiator?: string | null;
  redirect_final_url?: string | null;
};

type SecurityFinding = {
  finding_id?: string;
  category?: string;
  rule_id?: string;
  title?: string;
  severity?: string;
  confidence?: string;
  message?: string;
  evidence?: Record<string, unknown>;
  recommendation?: string;
  source_method?: string;
  manual_review_required?: boolean;
};

type SecurityDiagnostic = {
  code?: string;
  severity?: string;
  message?: string;
  page_url?: string | null;
  evidence?: Record<string, unknown>;
};

type SecurityPageResult = {
  page_id?: string | null;
  url?: string;
  final_url?: string | null;
  status?: string;
  headers?: SecurityHeaderRecord[];
  cookies?: SecurityCookieRecord[];
  resources?: SecurityResourceRecord[];
  findings?: SecurityFinding[];
  summary?: Record<string, unknown>;
  diagnostics?: SecurityDiagnostic[];
  measurement_context?: Record<string, unknown>;
  limitations?: string[];
  schema_version?: string;
};

type SecurityAnalysisResult = {
  total_pages?: number;
  analyzed_pages?: number;
  successful_pages?: number;
  failed_pages?: number;
  total_findings?: number;
  critical_findings?: number;
  high_findings?: number;
  medium_findings?: number;
  low_findings?: number;
  info_findings?: number;
  page_results?: SecurityPageResult[];
  aggregate_summary?: Record<string, unknown>;
  diagnostics?: SecurityDiagnostic[];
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
  http_observations?: Record<string, unknown>;
  extraction_results?: Record<string, unknown>;
  metadata?: Record<string, unknown>;
  security?: SecurityPageResult | SecurityAnalysisResult;
  security_analysis?: SecurityPageResult | SecurityAnalysisResult;
  security_results?: SecurityPageResult | SecurityAnalysisResult;
  [key: string]: unknown;
};

type PageProfileResponse = {
  audit_id: string;
  page_id: string;
  profile: PageProfile;
};

type HeaderDisplayRecord = {
  name: string;
  key: string;
  category: string;
  present: boolean | null;
  value: string | null;
  inspectionStatus: string;
  source: string;
};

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

function normalizeSeverity(
  value: unknown,
): Severity {
  const normalized =
    getText(value)?.toLowerCase();

  if (
    normalized === 'critical' ||
    normalized === 'high' ||
    normalized === 'medium' ||
    normalized === 'low' ||
    normalized === 'info'
  ) {
    return normalized;
  }

  return 'unknown';
}

function getSeverityClass(
  value: unknown,
): string {
  const severity = normalizeSeverity(value);

  const classes: Record<Severity, string> = {
    critical: 'bg-red-100 text-red-800',
    high: 'bg-orange-100 text-orange-800',
    medium: 'bg-amber-100 text-amber-800',
    low: 'bg-blue-100 text-blue-800',
    info: 'bg-slate-100 text-slate-700',
    unknown: 'bg-slate-100 text-slate-500',
  };

  return classes[severity];
}

function getStatusClass(
  value: unknown,
): string {
  const status = getText(value)?.toLowerCase();

  if (
    status === 'completed' ||
    status === 'complete' ||
    status === 'success' ||
    status === 'successful' ||
    status === 'available'
  ) {
    return 'bg-green-50 text-green-700';
  }

  if (
    status === 'failed' ||
    status === 'error' ||
    status === 'invalid_url'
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

// ============================================================
// SECURITY RESULT NORMALIZATION
// ============================================================

function isSecurityPageResult(
  value: unknown,
): value is SecurityPageResult {
  if (!isRecord(value)) {
    return false;
  }

  return (
    Array.isArray(value.headers) ||
    Array.isArray(value.cookies) ||
    Array.isArray(value.resources) ||
    Array.isArray(value.findings)
  );
}

function findPageSecurityResult(
  value: unknown,
  pageId: string,
  pageUrl: string,
): SecurityPageResult | null {
  if (!isRecord(value)) {
    return null;
  }

  if (Array.isArray(value.page_results)) {
    const pageResults =
      value.page_results as SecurityPageResult[];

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

  if (isSecurityPageResult(value)) {
    if (
      value.page_id &&
      value.page_id !== pageId
    ) {
      return null;
    }

    if (
      value.url &&
      value.url.trim().replace(/\/+$/, '') !==
        pageUrl.trim().replace(/\/+$/, '')
    ) {
      return null;
    }

    return value;
  }

  return null;
}

function getSecurityResult(
  profile: PageProfile,
  pageId: string,
  pageUrl: string,
): SecurityPageResult | null {
  const candidates: unknown[] = [
    profile.security,
    profile.security_analysis,
    profile.security_results,
    profile.extraction_results?.security,
    profile.extraction_results?.security_analysis,
    profile.extraction_results?.security_results,
    profile.metadata?.security,
    profile.metadata?.security_analysis,
  ];

  for (const candidate of candidates) {
    const result =
      findPageSecurityResult(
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

// ============================================================
// RAW HTTP HEADER OBSERVATIONS
// ============================================================

function normalizeHeaderMap(
  value: unknown,
): Record<string, string[]> {
  if (!isRecord(value)) {
    return {};
  }

  const result: Record<string, string[]> = {};

  for (const [key, rawValue] of Object.entries(value)) {
    const normalizedKey = key.toLowerCase();

    const values = Array.isArray(rawValue)
      ? rawValue.map(String)
      : rawValue === null ||
          rawValue === undefined
        ? []
        : [String(rawValue)];

    result[normalizedKey] = values;
  }

  return result;
}

function buildHeaderDisplay(
  securityResult: SecurityPageResult | null,
  profile: PageProfile | null,
): HeaderDisplayRecord[] {
  const analyzedHeaders =
    getArray<SecurityHeaderRecord>(
      securityResult?.headers,
    );

  const analyzedByName = new Map(
    analyzedHeaders.map((header) => [
      (
        getText(header.normalized_name) ??
        getText(header.name) ??
        ''
      ).toLowerCase(),
      header,
    ]),
  );

  const rawHttp = profile?.http_observations;

  const rawHeaderMap = normalizeHeaderMap(
    isRecord(rawHttp)
      ? rawHttp.headers
      : undefined,
  );

  const securityInspectionAvailable =
    analyzedHeaders.some(
      (header) =>
        header.inspection_status === 'available' ||
        header.inspection_status === 'available_empty',
    );

  return SECURITY_HEADERS.map((definition) => {
    const analyzed =
      analyzedByName.get(definition.key);

    if (analyzed) {
      return {
        name: definition.name,
        key: definition.key,
        category: definition.category,
        present: analyzed.present ?? null,
        value:
          getText(analyzed.value) ??
          (analyzed.values?.length
            ? analyzed.values.join(', ')
            : null),
        inspectionStatus:
          analyzed.inspection_status ?? 'unknown',
        source:
          analyzed.source_method ?? 'security analyzer',
      };
    }

    const rawValues =
      rawHeaderMap[definition.key];

    if (rawValues && rawValues.length > 0) {
      return {
        name: definition.name,
        key: definition.key,
        category: definition.category,
        present: true,
        value: rawValues.join(', '),
        inspectionStatus: 'observed',
        source: 'HTTP response observations',
      };
    }

    return {
      name: definition.name,
      key: definition.key,
      category: definition.category,
      present: securityInspectionAvailable
        ? false
        : null,
      value: null,
      inspectionStatus: securityInspectionAvailable
        ? 'not_present_in_inspected_headers'
        : 'not_inspected',
      source: securityInspectionAvailable
        ? 'security analyzer'
        : 'not available',
    };
  });
}

// ============================================================
// SUMMARY HELPERS
// ============================================================

function getSummaryNumber(
  result: SecurityPageResult | null,
  key: string,
): number | null {
  if (!result || !isRecord(result.summary)) {
    return null;
  }

  return getNumber(result.summary[key]);
}

function getFindingCount(
  findings: SecurityFinding[],
  severity: Severity,
): number {
  return findings.filter(
    (finding) =>
      normalizeSeverity(finding.severity) === severity,
  ).length;
}

function getCookieIssueCount(
  cookies: SecurityCookieRecord[],
): number {
  return cookies.reduce(
    (total, cookie) =>
      total + getArray(cookie.issues).length,
    0,
  );
}

function getResourceCount(
  resources: SecurityResourceRecord[],
  predicate: (resource: SecurityResourceRecord) => boolean,
): number {
  return resources.filter(predicate).length;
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
    <div className="flex min-h-40 flex-col items-center justify-center px-6 py-10 text-center">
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
            Unable to retrieve security information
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

function SeverityBadge({
  value,
}: {
  value: unknown;
}) {
  return (
    <span
      className={[
        'inline-flex rounded-full px-2.5 py-1',
        'text-[10px] font-semibold capitalize',
        getSeverityClass(value),
      ].join(' ')}
    >
      {normalizeSeverity(value)}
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
// SECURITY FINDING CARD
// ============================================================

function FindingCard({
  finding,
}: {
  finding: SecurityFinding;
}) {
  const [expanded, setExpanded] =
    useState(false);

  return (
    <article className="rounded-xl border border-slate-200 bg-white p-4">
      <div className="flex flex-col justify-between gap-3 sm:flex-row sm:items-start">
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-2">
            <SeverityBadge value={finding.severity} />

            <span className="rounded-full bg-slate-100 px-2.5 py-1 text-[10px] font-semibold text-slate-600">
              {formatLabel(finding.category)}
            </span>

            {finding.confidence && (
              <span className="text-[10px] text-slate-400">
                Confidence: {formatLabel(finding.confidence)}
              </span>
            )}
          </div>

          <h3 className="mt-3 text-xs font-semibold text-slate-900">
            {finding.title ?? finding.rule_id ?? 'Security finding'}
          </h3>

          <p className="mt-2 text-xs leading-5 text-slate-600">
            {finding.message ?? 'No finding description supplied.'}
          </p>

          {finding.rule_id && (
            <p className="mt-2 text-[10px] text-slate-400">
              Rule: {finding.rule_id}
            </p>
          )}
        </div>

        <button
          type="button"
          onClick={() =>
            setExpanded((current) => !current)
          }
          aria-expanded={expanded}
          className="inline-flex shrink-0 items-center gap-1 rounded-lg border border-slate-200 px-3 py-2 text-[10px] font-semibold text-slate-600 hover:bg-slate-50"
        >
          {expanded ? 'Hide details' : 'View details'}

          <ChevronDown
            size={12}
            className={expanded ? 'rotate-180' : ''}
          />
        </button>
      </div>

      {finding.manual_review_required && (
        <div className="mt-3 rounded-lg border border-amber-200 bg-amber-50 p-3">
          <p className="text-[10px] font-semibold text-amber-800">
            Manual review required
          </p>
        </div>
      )}

      {expanded && (
        <div className="mt-4 space-y-4 border-t border-slate-100 pt-4">
          {finding.recommendation && (
            <div className="rounded-lg border border-blue-100 bg-blue-50 p-3">
              <p className="text-[10px] font-semibold text-blue-800">
                Recommendation
              </p>

              <p className="mt-2 whitespace-pre-wrap text-[11px] leading-5 text-blue-900">
                {finding.recommendation}
              </p>
            </div>
          )}

          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            <div className="rounded-lg bg-slate-50 p-3">
              <p className="text-[10px] font-semibold text-slate-500">
                Source method
              </p>

              <p className="mt-1 break-words text-xs text-slate-800">
                {finding.source_method ?? 'Not recorded'}
              </p>
            </div>

            <div className="rounded-lg bg-slate-50 p-3">
              <p className="text-[10px] font-semibold text-slate-500">
                Finding ID
              </p>

              <p className="mt-1 break-all text-xs text-slate-800">
                {finding.finding_id ?? 'Not recorded'}
              </p>
            </div>
          </div>

          {finding.evidence && (
            <details>
              <summary className="cursor-pointer text-[10px] font-semibold text-blue-700">
                View finding evidence
              </summary>

              <pre className="mt-2 max-h-64 overflow-auto whitespace-pre-wrap break-all rounded-lg bg-slate-950 p-3 font-mono text-[10px] leading-5 text-slate-100">
                {safeJson(finding.evidence)}
              </pre>
            </details>
          )}
        </div>
      )}
    </article>
  );
}

// ============================================================
// SECURITY HEADER TABLE
// ============================================================

function SecurityHeadersPanel({
  headers,
}: {
  headers: HeaderDisplayRecord[];
}) {
  return (
    <div className="overflow-x-auto rounded-lg border border-slate-200">
      <table className="w-full min-w-[800px] text-left">
        <thead className="bg-slate-50">
          <tr>
            {[
              'Header',
              'Category',
              'Observation',
              'Value',
              'Source',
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
          {headers.map((header) => (
            <tr key={header.key}>
              <td className="px-4 py-3">
                <code className="break-all text-[10px] font-semibold text-slate-800">
                  {header.name}
                </code>
              </td>

              <td className="px-4 py-3 text-[10px] text-slate-500">
                {header.category}
              </td>

              <td className="px-4 py-3">
                {header.present === true ? (
                  <span className="inline-flex items-center gap-1 text-[10px] font-semibold text-green-700">
                    <CheckCircle2 size={12} />
                    Present
                  </span>
                ) : header.present === false ? (
                  <span className="inline-flex items-center gap-1 text-[10px] font-semibold text-red-700">
                    <AlertTriangle size={12} />
                    Not present
                  </span>
                ) : (
                  <span className="inline-flex items-center gap-1 text-[10px] text-slate-500">
                    <CircleHelp size={12} />
                    Not inspected
                  </span>
                )}
              </td>

              <td className="max-w-[300px] px-4 py-3">
                <p className="break-all text-[10px] text-slate-600">
                  {header.value ?? 'Not available'}
                </p>
              </td>

              <td className="px-4 py-3">
                <span className="text-[10px] text-slate-500">
                  {header.source}
                </span>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

// ============================================================
// COOKIE SECURITY PANEL
// ============================================================

function CookieCard({
  cookie,
}: {
  cookie: SecurityCookieRecord;
}) {
  const issues = getArray<string>(
    cookie.issues,
  );

  const attributes = [
    {
      label: 'Secure',
      value: cookie.secure,
    },
    {
      label: 'HttpOnly',
      value: cookie.http_only,
    },
    {
      label: 'Partitioned',
      value: cookie.partitioned,
    },
    {
      label: 'Host only',
      value: cookie.host_only,
    },
  ];

  return (
    <article className="rounded-xl border border-slate-200 p-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <Lock
            size={15}
            className="text-slate-500"
          />

          <code className="break-all text-xs font-semibold text-slate-900">
            {cookie.name ?? 'Unnamed cookie'}
          </code>
        </div>

        <StatusBadge value={cookie.inspection_status} />
      </div>

      <div className="mt-4 grid grid-cols-2 gap-3 sm:grid-cols-4">
        {attributes.map((attribute) => (
          <div
            key={attribute.label}
            className="rounded-lg bg-slate-50 p-3"
          >
            <p className="text-[10px] text-slate-500">
              {attribute.label}
            </p>

            <p className="mt-1 text-xs font-semibold text-slate-800">
              {attribute.value === null ||
              attribute.value === undefined
                ? 'Unknown'
                : attribute.value
                  ? 'Yes'
                  : 'No'}
            </p>
          </div>
        ))}
      </div>

      <div className="mt-3 grid grid-cols-1 gap-3 sm:grid-cols-3">
        <div>
          <p className="text-[10px] text-slate-400">
            SameSite
          </p>

          <p className="mt-1 text-xs text-slate-700">
            {cookie.same_site ?? 'Unknown'}
          </p>
        </div>

        <div>
          <p className="text-[10px] text-slate-400">
            Domain
          </p>

          <p className="mt-1 break-all text-xs text-slate-700">
            {cookie.domain ?? 'Unknown'}
          </p>
        </div>

        <div>
          <p className="text-[10px] text-slate-400">
            Path
          </p>

          <p className="mt-1 text-xs text-slate-700">
            {cookie.path ?? 'Unknown'}
          </p>
        </div>
      </div>

      {issues.length > 0 && (
        <div className="mt-4 rounded-lg border border-amber-200 bg-amber-50 p-3">
          <p className="text-[10px] font-semibold text-amber-800">
            Cookie security observations
          </p>

          <ul className="mt-2 list-disc space-y-1 pl-4">
            {issues.map((issue, index) => (
              <li
                key={index}
                className="text-[10px] leading-5 text-amber-900"
              >
                {issue}
              </li>
            ))}
          </ul>
        </div>
      )}

      <p className="mt-3 text-[9px] text-slate-400">
        Cookie values are intentionally not displayed.
      </p>
    </article>
  );
}

// ============================================================
// RESOURCE SECURITY CARD
// ============================================================

function ResourceCard({
  resource,
}: {
  resource: SecurityResourceRecord;
}) {
  const isMixed = Boolean(
    resource.is_mixed_content,
  );

  const isInsecure = Boolean(
    resource.is_insecure,
  );

  return (
    <article className="rounded-lg border border-slate-200 p-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <Globe
            size={14}
            className="text-slate-500"
          />

          <span className="text-xs font-semibold text-slate-800">
            {formatLabel(resource.resource_type)}
          </span>
        </div>

        {isMixed ? (
          <span className="rounded-full bg-red-50 px-2.5 py-1 text-[10px] font-semibold text-red-700">
            Mixed content
          </span>
        ) : isInsecure ? (
          <span className="rounded-full bg-amber-50 px-2.5 py-1 text-[10px] font-semibold text-amber-700">
            Insecure resource
          </span>
        ) : (
          <span className="rounded-full bg-slate-100 px-2.5 py-1 text-[10px] font-semibold text-slate-600">
            {formatLabel(resource.classification)}
          </span>
        )}
      </div>

      <p className="mt-3 break-all text-[11px] leading-5 text-slate-700">
        {resource.resource_url ?? 'Resource URL unavailable'}
      </p>

      <div className="mt-3 grid grid-cols-2 gap-3 sm:grid-cols-4">
        {[
          ['Scheme', resource.scheme],
          ['Status', resource.status_code],
          ['Initiator', resource.initiator],
          ['Source', resource.source_method],
        ].map(([label, value]) => (
          <div key={String(label)}>
            <p className="text-[9px] text-slate-400">
              {label}
            </p>

            <p className="mt-1 break-words text-[10px] text-slate-700">
              {value === null ||
              value === undefined
                ? 'Unknown'
                : String(value)}
            </p>
          </div>
        ))}
      </div>

      {resource.redirect_final_url && (
        <div className="mt-3">
          <p className="text-[9px] text-slate-400">
            Redirect destination
          </p>

          <p className="mt-1 break-all text-[10px] text-slate-700">
            {resource.redirect_final_url}
          </p>
        </div>
      )}
    </article>
  );
}

// ============================================================
// DIAGNOSTICS PANEL
// ============================================================

function DiagnosticsPanel({
  diagnostics,
}: {
  diagnostics: SecurityDiagnostic[];
}) {
  if (diagnostics.length === 0) {
    return (
      <EmptyState
        title="No security diagnostics returned"
        description="The selected security result does not contain diagnostic records."
      />
    );
  }

  return (
    <div className="space-y-3">
      {diagnostics.map((diagnostic, index) => (
        <article
          key={`${diagnostic.code}-${index}`}
          className="rounded-lg border border-slate-200 p-4"
        >
          <div className="flex flex-wrap items-center justify-between gap-2">
            <code className="break-all text-xs font-semibold text-slate-800">
              {diagnostic.code ?? 'Unknown diagnostic'}
            </code>

            <SeverityBadge value={diagnostic.severity} />
          </div>

          <p className="mt-2 text-xs leading-5 text-slate-600">
            {diagnostic.message ?? 'No diagnostic message supplied.'}
          </p>

          {diagnostic.page_url && (
            <p className="mt-2 break-all text-[10px] text-slate-500">
              Page: {diagnostic.page_url}
            </p>
          )}

          {diagnostic.evidence &&
            Object.keys(diagnostic.evidence).length > 0 && (
              <details className="mt-3">
                <summary className="cursor-pointer text-[10px] font-semibold text-blue-700">
                  View diagnostic evidence
                </summary>

                <pre className="mt-2 max-h-64 overflow-auto whitespace-pre-wrap break-all rounded-lg bg-slate-950 p-3 font-mono text-[10px] leading-5 text-slate-100">
                  {safeJson(diagnostic.evidence)}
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
        description="The security analyzer did not return measurement-context information."
      />
    );
  }

  return (
    <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 xl:grid-cols-3">
      {Object.entries(context).map(([key, value]) => (
        <div
          key={key}
          className="rounded-lg border border-slate-200 p-3"
        >
          <p className="text-[10px] font-semibold text-slate-500">
            {formatLabel(key)}
          </p>

          <p className="mt-2 break-words text-xs text-slate-800">
            {typeof value === 'object'
              ? safeJson(value)
              : String(value ?? 'Unavailable')}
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
// MAIN SECURITY PAGE
// ============================================================

export function SecurityPage() {
  // ----------------------------------------------------------
  // AUDIT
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
  // DETAIL STATE
  // ----------------------------------------------------------

  const [activeTab, setActiveTab] =
    useState<SecurityTab>('overview');

  const [findingSearch, setFindingSearch] =
    useState('');

  const [severity, setSeverity] =
    useState<SeverityFilter>('all');

  // ----------------------------------------------------------
  // AUDIT QUERY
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
  // PAGE QUERY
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
  // CANONICAL PAGE PROFILE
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

  const pageUrl = profile
    ? (
        getText(profile.final_url) ??
        getText(profile.normalized_url) ??
        getText(profile.requested_url) ??
        ''
      )
    : '';

  // ----------------------------------------------------------
  // SECURITY RESULT
  // ----------------------------------------------------------

  const securityResult = useMemo(
    () =>
      profile && selectedPageId
        ? getSecurityResult(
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

  const findings = useMemo(
    () =>
      getArray<SecurityFinding>(
        securityResult?.findings,
      ),
    [securityResult],
  );

  const headers = useMemo(
    () =>
      buildHeaderDisplay(
        securityResult,
        profile,
      ),
    [
      securityResult,
      profile,
    ],
  );

  const cookies = useMemo(
    () =>
      getArray<SecurityCookieRecord>(
        securityResult?.cookies,
      ),
    [securityResult],
  );

  const resources = useMemo(
    () =>
      getArray<SecurityResourceRecord>(
        securityResult?.resources,
      ),
    [securityResult],
  );

  const diagnostics = useMemo(
    () =>
      getArray<SecurityDiagnostic>(
        securityResult?.diagnostics,
      ),
    [securityResult],
  );

  const filteredFindings = useMemo(() => {
    const normalizedSearch =
      findingSearch.trim().toLowerCase();

    return findings.filter((finding) => {
      if (
        severity !== 'all' &&
        normalizeSeverity(finding.severity) !== severity
      ) {
        return false;
      }

      if (!normalizedSearch) {
        return true;
      }

      const searchable = [
        finding.title,
        finding.rule_id,
        finding.category,
        finding.message,
        finding.recommendation,
      ]
        .filter(Boolean)
        .join(' ')
        .toLowerCase();

      return searchable.includes(normalizedSearch);
    });
  }, [
    findings,
    findingSearch,
    severity,
  ]);

  // ----------------------------------------------------------
  // HANDLERS
  // ----------------------------------------------------------

  function resetSelection() {
    setOffset(0);
    setSelectedPageId(null);
    setActiveTab('overview');
    setFindingSearch('');
    setSeverity('all');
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

  function handlePageSelect(
    pageId: string,
  ) {
    setSelectedPageId(pageId);
    setActiveTab('overview');
    setFindingSearch('');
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
  // AUDIT QUERY ERROR
  // ----------------------------------------------------------

  if (
    auditsQuery.isError &&
    !auditsQuery.data
  ) {
    return (
      <main className="mx-auto w-full max-w-[1600px] space-y-5 p-5 sm:p-6 lg:p-8">
        <h1 className="text-2xl font-semibold text-slate-900">
          Security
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

      {/* HEADER */}

      <header className="flex flex-col justify-between gap-4 sm:flex-row sm:items-start">
        <div className="flex items-center gap-3">
          <div className="flex h-11 w-11 items-center justify-center rounded-xl bg-blue-50 text-blue-600">
            <Shield size={22} />
          </div>

          <div>
            <h1 className="text-2xl font-semibold tracking-tight text-slate-900">
              Security
            </h1>

            <p className="mt-1 text-xs text-slate-500">
              Inspect HTTP security headers, cookie
              attributes, mixed content, insecure
              resources and evidence-backed findings.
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
          description="Choose a saved website audit to inspect its security observations."
        />

        {audits.length === 0 ? (
          <EmptyState
            title="No saved audits available"
            description="Create a website audit before inspecting its security information."
          />
        ) : (
          <>
            <label
              htmlFor="security-audit-select"
              className="mb-2 block text-xs font-semibold text-slate-700"
            >
              Website audit
            </label>

            <select
              id="security-audit-select"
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
          {/* SCOPE AND SAFETY NOTICE */}

          <section className="rounded-xl border border-blue-200 bg-blue-50/50 p-4">
            <div className="flex items-start gap-3">
              <Info
                size={17}
                className="mt-0.5 shrink-0 text-blue-700"
              />

              <div>
                <h2 className="text-xs font-semibold text-blue-900">
                  Passive security inspection
                </h2>

                <p className="mt-1 text-[11px] leading-5 text-blue-800">
                  This section reports observed HTTP
                  response headers, cookie attributes,
                  resource schemes and analyzer findings.
                  It does not exploit vulnerabilities,
                  perform penetration testing or certify
                  that a website is secure.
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
                  Select a page to inspect its security
                  observations and analysis.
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
                    Security inspection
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
                      Page URL
                    </p>

                    <p className="mt-2 break-all text-xs font-medium text-slate-700">
                      {pageUrl || 'URL unavailable'}
                    </p>
                  </section>

                  {/* SECURITY RESULT AVAILABILITY */}

                  {securityResult ? (
                    <>
                      <div className="flex flex-wrap items-center gap-2">
                        <StatusBadge
                          value={securityResult.status}
                        />

                        <span className="text-[10px] text-slate-400">
                          Schema: {securityResult.schema_version ?? 'Not recorded'}
                        </span>
                      </div>

                      {/* METRICS */}

                      <section>
                        <SectionHeader
                          title="Security analysis summary"
                          description="Values are taken from the selected page's stored security analysis."
                        />

                        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 xl:grid-cols-4">
                          <MetricCard
                            label="Total findings"
                            value={formatNumber(
                              getSummaryNumber(
                                securityResult,
                                'total_findings',
                              ) ??
                              findings.length,
                            )}
                            description="Evidence-backed security findings."
                            icon={<ShieldAlert size={19} />}
                          />

                          <MetricCard
                            label="Security headers checked"
                            value={formatNumber(
                              getSummaryNumber(
                                securityResult,
                                'security_headers_checked',
                              ),
                            )}
                            description="Headers explicitly inspected by the analyzer."
                            icon={<ShieldCheck size={19} />}
                          />

                          <MetricCard
                            label="Cookies observed"
                            value={formatNumber(
                              getSummaryNumber(
                                securityResult,
                                'cookies_observed',
                              ) ??
                              cookies.length,
                            )}
                            description="Cookies included in the security result."
                            icon={<Lock size={19} />}
                          />

                          <MetricCard
                            label="Mixed-content resources"
                            value={formatNumber(
                              getSummaryNumber(
                                securityResult,
                                'mixed_content_resources',
                              ) ??
                              getResourceCount(
                                resources,
                                (resource) =>
                                  Boolean(
                                    resource.is_mixed_content,
                                  ),
                              ),
                            )}
                            description="Observed mixed-content resources."
                            icon={<Globe size={19} />}
                          />
                        </div>
                      </section>

                      {/* SEVERITY */}

                      <section className="rounded-xl border border-slate-200 p-4">
                        <SectionHeader
                          title="Finding severity distribution"
                        />

                        <div className="grid grid-cols-2 gap-3 sm:grid-cols-5">
                          {([
                            'critical',
                            'high',
                            'medium',
                            'low',
                            'info',
                          ] as Severity[]).map((level) => (
                            <div
                              key={level}
                              className="rounded-lg border border-slate-200 p-3"
                            >
                              <SeverityBadge value={level} />

                              <p className="mt-3 text-xl font-semibold text-slate-900">
                                {formatNumber(
                                  getSummaryNumber(
                                    securityResult,
                                    `${level}_findings`,
                                  ) ??
                                  getFindingCount(
                                    findings,
                                    level,
                                  ),
                                )}
                              </p>
                            </div>
                          ))}
                        </div>
                      </section>
                    </>
                  ) : (
                    <section className="rounded-xl border border-amber-200 bg-amber-50 p-4">
                      <div className="flex items-start gap-3">
                        <AlertTriangle
                          size={18}
                          className="mt-0.5 shrink-0 text-amber-700"
                        />

                        <div>
                          <h3 className="text-xs font-semibold text-amber-900">
                            Complete security analysis is not available in this page profile
                          </h3>

                          <p className="mt-2 text-[11px] leading-5 text-amber-800">
                            The uploaded backend contains
                            SecurityAnalyzer, but the
                            current canonical page
                            profile does not establish
                            that the complete security
                            result has been persisted.
                            Raw HTTP header observations
                            may still be available below.
                          </p>

                          <p className="mt-2 text-[11px] leading-5 text-amber-800">
                            Missing analyzer output is
                            not interpreted as zero
                            findings or a secure page.
                          </p>
                        </div>
                      </div>
                    </section>
                  )}

                  {/* RAW HEADER OBSERVATIONS */}

                  <section>
                    <SectionHeader
                      title="HTTP security headers"
                      description="Observed response-header values and analyzer inspection states."
                    />

                    <SecurityHeadersPanel
                      headers={headers}
                    />

                    {!securityResult && (
                      <p className="mt-3 text-[10px] leading-5 text-slate-500">
                        Without a persisted analyzer
                        result, absence from this
                        display means not inspected
                        here. It does not establish
                        that the origin omitted the
                        header.
                      </p>
                    )}
                  </section>

                  {/* SECURITY RESULT TABS */}

                  {securityResult && (
                    <section className="overflow-hidden rounded-xl border border-slate-200">
                      <header className="border-b border-slate-200 p-4">
                        <h3 className="text-sm font-semibold text-slate-900">
                          Security evidence inspector
                        </h3>

                        <div className="mt-4 flex gap-2 overflow-x-auto pb-1">
                          {([
                            ['overview', 'Overview'],
                            ['findings', 'Findings'],
                            ['headers', 'Headers'],
                            ['cookies', 'Cookies'],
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
                                title="Inspection coverage"
                              />

                              <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                                {[
                                  [
                                    'Headers inspected',
                                    getSummaryNumber(
                                      securityResult,
                                      'security_headers_checked',
                                    ),
                                  ],
                                  [
                                    'Headers present',
                                    getSummaryNumber(
                                      securityResult,
                                      'security_headers_present',
                                    ),
                                  ],
                                  [
                                    'Headers missing',
                                    getSummaryNumber(
                                      securityResult,
                                      'security_headers_missing',
                                    ),
                                  ],
                                  [
                                    'Cookie issues',
                                    getSummaryNumber(
                                      securityResult,
                                      'cookie_issue_count',
                                    ),
                                  ],
                                  [
                                    'Resources observed',
                                    getSummaryNumber(
                                      securityResult,
                                      'resources_observed',
                                    ),
                                  ],
                                  [
                                    'Insecure resources',
                                    getSummaryNumber(
                                      securityResult,
                                      'insecure_resources',
                                    ),
                                  ],
                                ].map(([label, value]) => (
                                  <div
                                    key={String(label)}
                                    className="rounded-lg border border-slate-200 p-3"
                                  >
                                    <p className="text-[10px] text-slate-500">
                                      {label}
                                    </p>

                                    <p className="mt-2 text-xl font-semibold text-slate-900">
                                      {formatNumber(
                                        value as number | null,
                                      )}
                                    </p>
                                  </div>
                                ))}
                              </div>
                            </section>

                            <section>
                              <SectionHeader
                                title="Analysis limitations"
                              />

                              <div className="rounded-lg border border-blue-200 bg-blue-50 p-4">
                                <p className="text-[11px] leading-5 text-blue-900">
                                  Security analysis is
                                  passive and evidence-based.
                                  A missing header is not
                                  automatically a confirmed
                                  exploitable vulnerability.
                                  Deployment architecture,
                                  application behavior and
                                  browser context matter.
                                </p>

                                <p className="mt-2 text-[10px] font-semibold text-blue-800">
                                  Penetration testing status:
                                  {' '}
                                  {formatLabel(
                                    securityResult.summary?.penetration_test_status ??
                                    'not_performed',
                                  )}
                                </p>
                              </div>
                            </section>

                            <section>
                              <SectionHeader
                                title="Measurement context"
                              />

                              <MeasurementContextPanel
                                context={
                                  securityResult.measurement_context ??
                                  null
                                }
                              />
                            </section>
                          </>
                        )}

                        {/* FINDINGS */}

                        {activeTab === 'findings' && (
                          <section>
                            <SectionHeader
                              title="Security findings"
                              description="Inspect evidence, severity, confidence, source and recommendations."
                            />

                            <div className="mb-4 flex flex-col gap-3 sm:flex-row">
                              <div className="relative flex-1">
                                <Search
                                  size={14}
                                  className="absolute left-3 top-1/2 -translate-y-1/2 text-slate-400"
                                />

                                <input
                                  type="search"
                                  value={findingSearch}
                                  onChange={(event) =>
                                    setFindingSearch(
                                      event.target.value,
                                    )
                                  }
                                  placeholder="Search security findings..."
                                  className="h-9 w-full rounded-lg border border-slate-200 pl-9 pr-3 text-xs outline-none focus:border-blue-400"
                                />
                              </div>

                              <label className="flex h-9 items-center gap-2 rounded-lg border border-slate-200 px-3 text-[10px] text-slate-600">
                                <Filter size={13} />

                                Severity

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

                                  {([
                                    'critical',
                                    'high',
                                    'medium',
                                    'low',
                                    'info',
                                  ] as Severity[]).map((level) => (
                                    <option
                                      key={level}
                                      value={level}
                                    >
                                      {formatLabel(level)}
                                    </option>
                                  ))}
                                </select>
                              </label>
                            </div>

                            {filteredFindings.length === 0 ? (
                              <EmptyState
                                title="No matching findings"
                                description={
                                  findings.length === 0
                                    ? 'The security result contains no finding records.'
                                    : 'Try another search or severity filter.'
                                }
                              />
                            ) : (
                              <div className="space-y-3">
                                <p className="text-[10px] text-slate-500">
                                  Showing {filteredFindings.length}
                                  {' '}of {findings.length} findings
                                </p>

                                {filteredFindings.map(
                                  (finding, index) => (
                                    <FindingCard
                                      key={
                                        finding.finding_id ??
                                        `${finding.rule_id}-${index}`
                                      }
                                      finding={finding}
                                    />
                                  ),
                                )}
                              </div>
                            )}
                          </section>
                        )}

                        {/* HEADERS */}

                        {activeTab === 'headers' && (
                          <section>
                            <SectionHeader
                              title="Analyzed security headers"
                              description="Security-header records returned by SecurityAnalyzer."
                            />

                            {getArray(
                              securityResult.headers,
                            ).length === 0 ? (
                              <EmptyState
                                title="No analyzed header records"
                                description="The security result did not include analyzed security-header records."
                              />
                            ) : (
                              <SecurityHeadersPanel
                                headers={headers}
                              />
                            )}
                          </section>
                        )}

                        {/* COOKIES */}

                        {activeTab === 'cookies' && (
                          <section>
                            <SectionHeader
                              title="Cookie security"
                              description="Review cookie attributes and analyzer-reported issues. Cookie values are intentionally hidden."
                            />

                            <div className="mb-4 grid grid-cols-1 gap-3 sm:grid-cols-3">
                              <MetricCard
                                label="Cookies observed"
                                value={formatNumber(cookies.length)}
                                description="Cookie records supplied by the analyzer."
                                icon={<Lock size={18} />}
                              />

                              <MetricCard
                                label="Cookies with issues"
                                value={formatNumber(
                                  cookies.filter(
                                    (cookie) =>
                                      getArray(cookie.issues).length > 0,
                                  ).length,
                                )}
                                description="Cookie records with one or more issues."
                                icon={<ShieldAlert size={18} />}
                              />

                              <MetricCard
                                label="Cookie issue count"
                                value={formatNumber(
                                  getCookieIssueCount(cookies),
                                )}
                                description="Total issue entries across observed cookies."
                                icon={<AlertTriangle size={18} />}
                              />
                            </div>

                            {cookies.length === 0 ? (
                              <EmptyState
                                title="No cookie records returned"
                                description="Cookie inspection may not have been performed or no cookie records were observed. Check the inspection status and diagnostics."
                              />
                            ) : (
                              <div className="space-y-3">
                                {cookies.map((cookie, index) => (
                                  <CookieCard
                                    key={`${cookie.name}-${index}`}
                                    cookie={cookie}
                                  />
                                ))}
                              </div>
                            )}
                          </section>
                        )}

                        {/* RESOURCES */}

                        {activeTab === 'resources' && (
                          <section>
                            <SectionHeader
                              title="Resource security"
                              description="Review insecure and mixed-content resource observations."
                            />

                            <div className="mb-4 grid grid-cols-1 gap-3 sm:grid-cols-3">
                              <MetricCard
                                label="Resources observed"
                                value={formatNumber(resources.length)}
                                description="Resource security records."
                                icon={<Globe size={18} />}
                              />

                              <MetricCard
                                label="Mixed content"
                                value={formatNumber(
                                  getResourceCount(
                                    resources,
                                    (resource) =>
                                      Boolean(resource.is_mixed_content),
                                  ),
                                )}
                                description="Resources classified as mixed content."
                                icon={<AlertTriangle size={18} />}
                              />

                              <MetricCard
                                label="Insecure resources"
                                value={formatNumber(
                                  getResourceCount(
                                    resources,
                                    (resource) =>
                                      Boolean(resource.is_insecure),
                                  ),
                                )}
                                description="Resources classified as insecure."
                                icon={<ShieldX size={18} />}
                              />
                            </div>

                            {resources.length === 0 ? (
                              <EmptyState
                                title="No resource security records returned"
                                description="Resource inspection may not have been available for this page."
                              />
                            ) : (
                              <div className="space-y-3">
                                {resources.map((resource, index) => (
                                  <ResourceCard
                                    key={`${resource.resource_url}-${index}`}
                                    resource={resource}
                                  />
                                ))}
                              </div>
                            )}
                          </section>
                        )}

                        {/* DIAGNOSTICS */}

                        {activeTab === 'diagnostics' && (
                          <section>
                            <SectionHeader
                              title="Security diagnostics"
                              description="Collection and processing diagnostics returned by the analyzer."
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
                                title="Complete security analysis result"
                              />

                              <pre className="max-h-[600px] overflow-auto whitespace-pre-wrap break-all rounded-lg bg-slate-950 p-4 font-mono text-[10px] leading-5 text-slate-100">
                                {safeJson(securityResult)}
                              </pre>
                            </section>

                            <section>
                              <SectionHeader
                                title="Complete canonical page profile"
                              />

                              <details className="rounded-lg border border-slate-200">
                                <summary className="cursor-pointer px-4 py-3 text-xs font-semibold text-slate-700">
                                  Expand canonical page profile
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
                  )}

                  {/* SECURITY LIMITATIONS */}

                  {securityResult?.limitations &&
                    securityResult.limitations.length > 0 && (
                      <section className="rounded-xl border border-amber-200 bg-amber-50 p-4">
                        <h3 className="text-xs font-semibold text-amber-900">
                          Analyzer limitations
                        </h3>

                        <ul className="mt-2 list-disc space-y-1 pl-4">
                          {securityResult.limitations.map(
                            (item, index) => (
                              <li
                                key={index}
                                className="text-[10px] leading-5 text-amber-900"
                              >
                                {item}
                              </li>
                            ),
                          )}
                        </ul>
                      </section>
                    )}

                  {/* RAW HTTP EVIDENCE */}

                  <section className="rounded-xl border border-slate-200 p-4">
                    <SectionHeader
                      title="Raw HTTP observations"
                      description="Original normalized HTTP response observations retained in the canonical page profile."
                    />

                    {isRecord(profile.http_observations) ? (
                      <details>
                        <summary className="cursor-pointer text-[10px] font-semibold text-blue-700">
                          Inspect HTTP response evidence
                        </summary>

                        <pre className="mt-3 max-h-[500px] overflow-auto whitespace-pre-wrap break-all rounded-lg bg-slate-950 p-4 font-mono text-[10px] leading-5 text-slate-100">
                          {safeJson(
                            profile.http_observations,
                          )}
                        </pre>
                      </details>
                    ) : (
                      <p className="text-[11px] text-slate-500">
                        HTTP response observations are not
                        available in this page profile.
                      </p>
                    )}
                  </section>

                </div>
              )}
            </section>
          )}

          {/* BACKEND INTEGRATION NOTICE */}

          <section className="rounded-xl border border-amber-200 bg-amber-50/60 p-4">
            <div className="flex items-start gap-3">
              <AlertTriangle
                size={17}
                className="mt-0.5 shrink-0 text-amber-700"
              />

              <div>
                <h3 className="text-xs font-semibold text-amber-900">
                  Security analyzer persistence integration requires verification
                </h3>

                <p className="mt-1 text-[11px] leading-5 text-amber-800">
                  The backend contains a complete
                  SecurityAnalyzer and the CLI invokes
                  analyze_security(). However, the
                  current generic CLI _records()
                  normalization does not include
                  page_results among its recognized
                  result attributes. This means the
                  security analyzer's page-level
                  results are not demonstrably passed
                  into the normal findings dataset.
                  A separate integration correction is
                  required before audit-wide security
                  reporting can be considered complete.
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

          Security · Passive analysis · Evidence-based
        </div>

        <span className="text-[10px] text-slate-400">
          SEO Auditor · Security
        </span>
      </footer>
    </main>
  );
}

export default SecurityPage;
