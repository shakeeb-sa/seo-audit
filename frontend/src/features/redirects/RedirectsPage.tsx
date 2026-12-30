
/**
 * SEO Auditor - Redirects Dashboard
 *
 * File:
 * frontend/src/features/redirects/RedirectsPage.tsx
 *
 * Phase 9 - Dashboard feature implementation.
 *
 * Existing backend endpoints:
 *
 * GET /api/audits
 * GET /api/audits/{audit_id}/pages
 * GET /api/audits/{audit_id}/pages/{page_id}
 *
 * Existing redirect implementation:
 * crawler/fetcher.py
 *
 * IMPORTANT:
 * The compact page-list response exposes requested_url,
 * final_url and http_status.
 *
 * Full redirect-chain evidence is retrieved from the
 * individual archived page record when available.
 *
 * This component does not invent redirect hops or
 * assume that a missing chain means zero redirects.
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
  ArrowDown,
  ArrowRight,
  CheckCircle2,
  ChevronLeft,
  ChevronRight,
  ExternalLink,
  FileSearch,
  Filter,
  GitBranch,
  Globe,
  Info,
  Loader2,
  RefreshCw,
  Search,
  ShieldAlert,
  X,
} from 'lucide-react';

import {
  apiRequest,
  auditApi,
} from '../../lib/api-client';

// ============================================================
// CONSTANTS
// ============================================================

const QUERY_KEY = ['redirects-dashboard'] as const;

const PAGE_SIZE_OPTIONS = [
  25,
  50,
  100,
  250,
] as const;

const MAX_LIST_RECORDS = 1000;

type RedirectFilter =
  | 'all'
  | 'internal'
  | 'external';

type AuditRecord = {
  audit_id: string;
  target?: string | null;
  normalized_site?: string | null;
  status?: string | null;
  created_at?: string | null;
};

type PaginatedResponse<T> = {
  audit_id?: string;
  items: T[];
  total: number;
  limit: number;
  offset: number;
  has_more: boolean;
};

type PageRecord = {
  page_id: string;
  audit_id?: string;
  requested_url?: string | null;
  normalized_url?: string | null;
  final_url?: string | null;
  canonical_url?: string | null;
  page_type?: string | null;
  http_status?: number | null;
  content_type?: string | null;
  response_bytes?: number | null;
  response_time_ms?: number | null;
  depth?: number | null;
  title?: string | null;
  created_at?: string | null;
  fetched_at?: string | null;
  updated_at?: string | null;
  redirect_count?: number | null;
  redirect_chain?: RedirectHop[] | null;
  payload?: Record<string, unknown> | null;
  [key: string]: unknown;
};

type RedirectHop = {
  url?: string | null;
  status_code?: number | null;
  location?: string | null;
  destination_url?: string | null;
};

type PageDetailResponse = {
  audit_id: string;
  page: PageRecord;
};

type RedirectCandidate = {
  page: PageRecord;
  sourceUrl: string;
  destinationUrl: string;
  internal: boolean;
};

type RedirectType =
  | '301'
  | '302'
  | '303'
  | '307'
  | '308'
  | 'other'
  | 'unknown';

// ============================================================
// URL HELPERS
// ============================================================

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

function normalizeUrl(
  value: unknown,
): URL | null {
  const text = getText(value);

  if (!text) {
    return null;
  }

  try {
    const parsed = new URL(text);

    if (
      parsed.protocol !== 'http:' &&
      parsed.protocol !== 'https:'
    ) {
      return null;
    }

    return parsed;
  } catch {
    return null;
  }
}

function getComparableUrl(
  value: unknown,
): string | null {
  const parsed = normalizeUrl(value);

  if (!parsed) {
    return null;
  }

  // Fragments are not sent to the HTTP server.
  // They are therefore excluded from redirect comparison.
  parsed.hash = '';

  return parsed.href;
}

function isRedirectCandidate(
  page: PageRecord,
): boolean {
  const requested =
    getComparableUrl(page.requested_url);

  const final =
    getComparableUrl(page.final_url);

  if (!requested || !final) {
    return false;
  }

  return requested !== final;
}

function isInternalRedirect(
  source: string,
  destination: string,
): boolean {
  const sourceUrl = normalizeUrl(source);
  const destinationUrl = normalizeUrl(destination);

  if (!sourceUrl || !destinationUrl) {
    return false;
  }

  return (
    sourceUrl.hostname.toLowerCase() ===
    destinationUrl.hostname.toLowerCase()
  );
}

function getRedirectCandidate(
  page: PageRecord,
): RedirectCandidate | null {
  if (!isRedirectCandidate(page)) {
    return null;
  }

  const sourceUrl = getText(page.requested_url);
  const destinationUrl = getText(page.final_url);

  if (!sourceUrl || !destinationUrl) {
    return null;
  }

  return {
    page,
    sourceUrl,
    destinationUrl,
    internal: isInternalRedirect(
      sourceUrl,
      destinationUrl,
    ),
  };
}

function getRedirectHops(
  page: PageRecord | undefined,
): RedirectHop[] | null {
  if (!page) {
    return null;
  }

  if (Array.isArray(page.redirect_chain)) {
    return page.redirect_chain as RedirectHop[];
  }

  if (
    page.payload &&
    typeof page.payload === 'object' &&
    Array.isArray(page.payload.redirect_chain)
  ) {
    return page.payload.redirect_chain as RedirectHop[];
  }

  return null;
}

function getRedirectType(
  hops: RedirectHop[] | null,
): RedirectType {
  if (!hops || hops.length === 0) {
    return 'unknown';
  }

  const statusCodes = hops
    .map((hop) => hop.status_code)
    .filter(
      (status): status is number =>
        typeof status === 'number',
    );

  if (statusCodes.length === 0) {
    return 'unknown';
  }

  const first = statusCodes[0];

  if (
    first === 301 ||
    first === 302 ||
    first === 303 ||
    first === 307 ||
    first === 308
  ) {
    return String(first) as RedirectType;
  }

  return 'other';
}

function getRedirectIdentity(
  page: PageRecord,
  index: number,
): string {
  return (
    getText(page.page_id) ??
    `${page.requested_url ?? 'redirect'}-${index}`
  );
}

function getStatusColor(
  status: number | null,
): string {
  if (status === null) {
    return 'bg-slate-100 text-slate-600';
  }

  if (status >= 200 && status < 300) {
    return 'bg-green-50 text-green-700';
  }

  if (status >= 300 && status < 400) {
    return 'bg-blue-50 text-blue-700';
  }

  if (status >= 400) {
    return 'bg-red-50 text-red-700';
  }

  return 'bg-slate-100 text-slate-600';
}

// ============================================================
// REUSABLE COMPONENTS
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

function StatusBadge({
  value,
}: {
  value: number | null | undefined;
}) {
  const status =
    typeof value === 'number'
      ? value
      : null;

  return (
    <span
      className={[
        'inline-flex rounded-full px-2.5 py-1',
        'text-[10px] font-semibold',
        getStatusColor(status),
      ].join(' ')}
    >
      {status === null
        ? 'Unknown'
        : status}
    </span>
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

      Loading archived page records...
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
    <div className="flex min-h-48 flex-col items-center justify-center px-6 py-10 text-center">
      <div className="flex h-12 w-12 items-center justify-center rounded-xl bg-slate-100 text-slate-500">
        {icon ?? <GitBranch size={22} />}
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
            Unable to retrieve redirect records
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

function SafeUrl({
  value,
}: {
  value: string;
}) {
  const parsed = normalizeUrl(value);

  if (!parsed) {
    return (
      <span className="break-all text-xs text-slate-500">
        {value}
      </span>
    );
  }

  return (
    <a
      href={parsed.href}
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
// REDIRECT CHAIN VISUALIZATION
// ============================================================

function RedirectChain({
  page,
}: {
  page: PageRecord;
}) {
  const hops = getRedirectHops(page);

  if (hops === null) {
    return (
      <div className="rounded-lg border border-amber-200 bg-amber-50 p-4">
        <div className="flex items-start gap-2">
          <Info
            size={15}
            className="mt-0.5 shrink-0 text-amber-700"
          />

          <div>
            <p className="text-xs font-semibold text-amber-900">
              Historical redirect-chain evidence unavailable
            </p>

            <p className="mt-2 text-[11px] leading-5 text-amber-800">
              The archived page record does not contain a
              redirect_chain field. The requested and final
              URLs differ, but individual historical hops
              cannot be reconstructed from this record.
            </p>
          </div>
        </div>
      </div>
    );
  }

  if (hops.length === 0) {
    return (
      <div className="rounded-lg border border-amber-200 bg-amber-50 p-4">
        <p className="text-xs font-semibold text-amber-900">
          Empty redirect-chain evidence
        </p>

        <p className="mt-2 text-[11px] leading-5 text-amber-800">
          The archived record contains an empty redirect
          chain. Because the requested and final URLs differ,
          the available evidence is inconsistent and requires
          backend verification.
        </p>
      </div>
    );
  }

  const firstStatus =
    hops.find(
      (hop) =>
        typeof hop.status_code === 'number',
    )?.status_code ?? null;

  return (
    <div className="rounded-xl border border-slate-200 bg-white p-4">
      <div className="mb-4 flex flex-wrap items-center justify-between gap-2">
        <h3 className="text-xs font-semibold text-slate-800">
          Archived redirect chain
        </h3>

        <span className="rounded-full bg-blue-50 px-2.5 py-1 text-[10px] font-semibold text-blue-700">
          {hops.length} recorded hop{hops.length === 1 ? '' : 's'}
        </span>
      </div>

      <div className="space-y-3">
        <div className="rounded-lg border border-slate-200 bg-slate-50 p-3">
          <p className="text-[10px] font-semibold uppercase tracking-wide text-slate-400">
            Original request
          </p>

          <div className="mt-2">
            <SafeUrl
              value={
                getText(page.requested_url) ??
                'Unavailable'
              }
            />
          </div>
        </div>

        {hops.map((hop, index) => (
          <div key={`${hop.url ?? index}-${index}`}>
            <div className="flex justify-center py-1">
              <ArrowDown
                size={15}
                className="text-slate-400"
              />
            </div>

            <div className="rounded-lg border border-blue-100 bg-blue-50/40 p-3">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <p className="text-[10px] font-semibold uppercase tracking-wide text-blue-700">
                  Redirect hop {index + 1}
                </p>

                <StatusBadge
                  value={getNumber(hop.status_code)}
                />
              </div>

              <div className="mt-2">
                <p className="text-[10px] text-slate-400">
                  Source URL
                </p>

                {hop.url ? (
                  <SafeUrl value={hop.url} />
                ) : (
                  <span className="text-xs text-slate-500">
                    Unavailable
                  </span>
                )}
              </div>

              {hop.location && (
                <div className="mt-3">
                  <p className="text-[10px] text-slate-400">
                    Location header
                  </p>

                  <p className="mt-1 break-all text-xs text-slate-700">
                    {hop.location}
                  </p>
                </div>
              )}

              {hop.destination_url && (
                <div className="mt-3">
                  <p className="text-[10px] text-slate-400">
                    Destination URL
                  </p>

                  <SafeUrl
                    value={hop.destination_url}
                  />
                </div>
              )}
            </div>
          </div>
        ))}

        <div className="flex justify-center py-1">
          <ArrowDown
            size={15}
            className="text-slate-400"
          />
        </div>

        <div className="rounded-lg border border-green-200 bg-green-50 p-3">
          <p className="text-[10px] font-semibold uppercase tracking-wide text-green-700">
            Final destination
          </p>

          <div className="mt-2">
            <SafeUrl
              value={
                getText(page.final_url) ??
                'Unavailable'
              }
            />
          </div>
        </div>
      </div>

      {firstStatus !== null && (
        <p className="mt-4 text-[10px] text-slate-500">
          First recorded redirect status:{' '}
          <strong className="text-slate-700">
            {firstStatus}
          </strong>
        </p>
      )}
    </div>
  );
}

// ============================================================
// REDIRECT DETAIL INSPECTOR
// ============================================================

function RedirectInspector({
  candidate,
  auditId,
  onClose,
}: {
  candidate: RedirectCandidate;
  auditId: string;
  onClose: () => void;
}) {
  const pageId = candidate.page.page_id;

  const detailQuery = useQuery({
    queryKey: [
      ...QUERY_KEY,
      auditId,
      'page-detail',
      pageId,
    ],

    queryFn: ({ signal }) =>
      apiRequest<PageDetailResponse>(
        `/audits/${encodeURIComponent(auditId)}/pages/${encodeURIComponent(pageId)}`,
        {
          method: 'GET',
          signal,
        },
      ),

    enabled: Boolean(auditId && pageId),
    staleTime: 30_000,
  });

  const page =
    detailQuery.data?.page;

  const hops = getRedirectHops(page);

  const redirectType =
    getRedirectType(hops);

  return (
    <section className="overflow-hidden rounded-xl border border-slate-200 bg-white shadow-sm">
      <header className="flex items-start justify-between gap-3 border-b border-slate-200 p-5">
        <div className="min-w-0">
          <p className="text-[10px] font-semibold uppercase tracking-wide text-blue-600">
            Redirect inspection
          </p>

          <h2 className="mt-2 text-sm font-semibold text-slate-900">
            Archived page redirect details
          </h2>

          <p className="mt-1 break-all text-xs text-slate-500">
            {candidate.sourceUrl}
          </p>
        </div>

        <button
          type="button"
          aria-label="Close redirect inspector"
          onClick={onClose}
          className="flex h-8 w-8 shrink-0 items-center justify-center rounded-md border border-slate-200 text-slate-500 hover:bg-slate-50"
        >
          <X size={16} />
        </button>
      </header>

      <div className="space-y-5 p-5">
        {detailQuery.isLoading && (
          <LoadingState />
        )}

        {detailQuery.isError && (
          <ErrorState
            error={detailQuery.error}
            onRetry={() => {
              void detailQuery.refetch();
            }}
          />
        )}

        {page && (
          <>
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
              <div className="rounded-lg bg-slate-50 p-3">
                <p className="text-[10px] text-slate-500">
                  First redirect status
                </p>

                <p className="mt-2 text-lg font-semibold text-slate-900">
                  {redirectType === 'unknown'
                    ? 'Unknown'
                    : redirectType}
                </p>
              </div>

              <div className="rounded-lg bg-slate-50 p-3">
                <p className="text-[10px] text-slate-500">
                  Recorded hops
                </p>

                <p className="mt-2 text-lg font-semibold text-slate-900">
                  {hops === null
                    ? 'Unavailable'
                    : hops.length}
                </p>
              </div>

              <div className="rounded-lg bg-slate-50 p-3">
                <p className="text-[10px] text-slate-500">
                  Final HTTP status
                </p>

                <div className="mt-2">
                  <StatusBadge
                    value={getNumber(page.http_status)}
                  />
                </div>
              </div>
            </div>

            <div className="space-y-3">
              <div>
                <p className="text-[10px] font-semibold uppercase tracking-wide text-slate-400">
                  Original URL
                </p>

                <div className="mt-1">
                  <SafeUrl
                    value={
                      getText(page.requested_url) ??
                      'Unavailable'
                    }
                  />
                </div>
              </div>

              <div className="flex justify-center">
                <ArrowDown
                  size={16}
                  className="text-slate-400"
                />
              </div>

              <div>
                <p className="text-[10px] font-semibold uppercase tracking-wide text-slate-400">
                  Final URL
                </p>

                <div className="mt-1">
                  <SafeUrl
                    value={
                      getText(page.final_url) ??
                      'Unavailable'
                    }
                  />
                </div>
              </div>
            </div>

            <RedirectChain page={page} />

            <div className="border-t border-slate-100 pt-4">
              <h3 className="mb-3 text-xs font-semibold text-slate-800">
                Archived page metadata
              </h3>

              <dl className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                {[
                  [
                    'Page ID',
                    page.page_id,
                  ],
                  [
                    'HTTP status',
                    page.http_status,
                  ],
                  [
                    'Page type',
                    page.page_type,
                  ],
                  [
                    'Content type',
                    page.content_type,
                  ],
                  [
                    'Response time',
                    page.response_time_ms,
                  ],
                  [
                    'Response bytes',
                    page.response_bytes,
                  ],
                  [
                    'Crawl depth',
                    page.depth,
                  ],
                  [
                    'Fetched at',
                    formatDate(page.fetched_at),
                  ],
                ].map(([label, value]) => (
                  <div
                    key={String(label)}
                    className="rounded-lg bg-slate-50 p-3"
                  >
                    <dt className="text-[10px] text-slate-400">
                      {label}
                    </dt>

                    <dd className="mt-1 break-all text-xs font-medium text-slate-700">
                      {value === null ||
                      value === undefined ||
                      value === ''
                        ? 'Unavailable'
                        : String(value)}
                    </dd>
                  </div>
                ))}
              </dl>
            </div>

            <details className="rounded-lg border border-slate-200">
              <summary className="cursor-pointer px-4 py-3 text-xs font-semibold text-slate-700">
                View complete archived page record
              </summary>

              <pre className="max-h-[500px] overflow-auto whitespace-pre-wrap break-all border-t border-slate-200 bg-slate-950 p-4 font-mono text-[10px] leading-5 text-slate-100">
                {JSON.stringify(page, null, 2)}
              </pre>
            </details>
          </>
        )}
      </div>
    </section>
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
  const currentPage =
    Math.floor(offset / limit) + 1;

  const totalPages = Math.max(
    1,
    Math.ceil(total / limit),
  );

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
          redirect candidates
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

export function RedirectsPage() {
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
  // FILTERS
  // ----------------------------------------------------------

  const [redirectFilter, setRedirectFilter] =
    useState<RedirectFilter>('all');

  // ----------------------------------------------------------
  // PAGINATION
  // ----------------------------------------------------------

  const [limit, setLimit] =
    useState<number>(50);

  const [offset, setOffset] =
    useState(0);

  // ----------------------------------------------------------
  // INSPECTOR
  // ----------------------------------------------------------

  const [selectedPageId, setSelectedPageId] =
    useState<string | null>(null);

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
  // PAGE RECORD QUERY
  //
  // Uses the real page-list endpoint.
  //
  // The API supports a maximum limit of 1000.
  // Redirect candidates are derived from actual
  // requested_url and final_url values.
  // ----------------------------------------------------------

  const pagesQuery = useQuery({
    queryKey: [
      ...QUERY_KEY,
      activeAuditId,
      'pages',
      appliedSearch,
    ],

    queryFn: ({ signal }) =>
      apiRequest<
        PaginatedResponse<PageRecord>
      >(
        `/audits/${encodeURIComponent(activeAuditId)}/pages`,
        {
          method: 'GET',

          query: {
            search:
              appliedSearch || undefined,

            sort_by: 'requested_url',
            sort_order: 'asc',

            limit: MAX_LIST_RECORDS,
            offset: 0,
          },

          signal,
        },
      ),

    enabled: Boolean(activeAuditId),
    staleTime: 15_000,
  });

  // ----------------------------------------------------------
  // DERIVE REDIRECT CANDIDATES
  // ----------------------------------------------------------

  const allPages =
    pagesQuery.data?.items ?? [];

  const candidates = useMemo(
    () =>
      allPages
        .map(getRedirectCandidate)
        .filter(
          (
            candidate,
          ): candidate is RedirectCandidate =>
            candidate !== null,
        ),
    [allPages],
  );

  const filteredCandidates = useMemo(
    () => {
      if (redirectFilter === 'internal') {
        return candidates.filter(
          (candidate) => candidate.internal,
        );
      }

      if (redirectFilter === 'external') {
        return candidates.filter(
          (candidate) => !candidate.internal,
        );
      }

      return candidates;
    },
    [
      candidates,
      redirectFilter,
    ],
  );

  // ----------------------------------------------------------
  // LOCAL PAGINATION
  //
  // The server returns a maximum of 1000 page records.
  // Pagination here applies to redirect candidates
  // within that returned dataset.
  // ----------------------------------------------------------

  const totalCandidates =
    filteredCandidates.length;

  const visibleCandidates =
    filteredCandidates.slice(
      offset,
      offset + limit,
    );

  const currentPageIds = useMemo(
    () =>
      new Set(
        visibleCandidates.map(
          (candidate) =>
            candidate.page.page_id,
        ),
      ),
    [visibleCandidates],
  );

  const selectedCandidate =
    selectedPageId
      ? candidates.find(
          (candidate) =>
            candidate.page.page_id ===
            selectedPageId,
        ) ?? null
      : null;

  // ----------------------------------------------------------
  // METRICS
  //
  // These statistics are explicitly limited to
  // the records returned by the current page API query.
  // ----------------------------------------------------------

  const metrics = useMemo(
    () => {
      const internal = candidates.filter(
        (candidate) => candidate.internal,
      ).length;

      const external =
        candidates.length - internal;

      const withFinalStatus =
        candidates.filter(
          (candidate) =>
            typeof candidate.page.http_status ===
            'number',
        );

      const finalErrors =
        withFinalStatus.filter(
          (candidate) =>
            (candidate.page.http_status ?? 0) >= 400,
        ).length;

      return {
        loadedPages: allPages.length,
        candidates: candidates.length,
        internal,
        external,
        finalErrors,
      };
    },
    [
      allPages,
      candidates,
    ],
  );

  // ----------------------------------------------------------
  // EVENT HANDLERS
  // ----------------------------------------------------------

  function resetPosition() {
    setOffset(0);
    setSelectedPageId(null);
  }

  function handleAuditChange(
    auditId: string,
  ) {
    setSelectedAuditId(auditId);
    resetPosition();
  }

  function handleSearch(
    event: FormEvent<HTMLFormElement>,
  ) {
    event.preventDefault();

    setAppliedSearch(search.trim());
    resetPosition();
  }

  function handleFilterChange(
    filter: RedirectFilter,
  ) {
    setRedirectFilter(filter);
    resetPosition();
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

  function handleRefresh() {
    void auditsQuery.refetch();

    if (activeAuditId) {
      void pagesQuery.refetch();
    }
  }

  // ----------------------------------------------------------
  // LOADING
  // ----------------------------------------------------------

  if (
    auditsQuery.isLoading &&
    !auditsQuery.data
  ) {
    return (
      <main className="mx-auto w-full max-w-[1600px] space-y-6 p-5 sm:p-6 lg:p-8">
        <div className="h-8 w-48 animate-pulse rounded bg-slate-200" />
        <div className="h-32 animate-pulse rounded-xl bg-slate-100" />
        <div className="h-56 animate-pulse rounded-xl bg-slate-100" />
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
          Redirects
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
  // MAIN DASHBOARD
  // ----------------------------------------------------------

  return (
    <main className="mx-auto w-full max-w-[1600px] space-y-6 p-5 sm:p-6 lg:p-8">

      {/* PAGE HEADER */}

      <header className="flex flex-col justify-between gap-4 sm:flex-row sm:items-start">
        <div className="flex items-center gap-3">
          <div className="flex h-11 w-11 items-center justify-center rounded-xl bg-blue-50 text-blue-600">
            <GitBranch size={22} />
          </div>

          <div>
            <h1 className="text-2xl font-semibold tracking-tight text-slate-900">
              Redirects
            </h1>

            <p className="mt-1 text-xs text-slate-500">
              Inspect redirected pages, final destinations,
              HTTP responses and archived redirect-chain evidence.
            </p>
          </div>
        </div>

        <button
          type="button"
          onClick={handleRefresh}
          disabled={
            auditsQuery.isFetching ||
            pagesQuery.isFetching
          }
          className="inline-flex h-9 items-center justify-center gap-2 rounded-lg border border-slate-200 bg-white px-3 text-xs font-medium text-slate-600 hover:bg-slate-50 disabled:cursor-not-allowed disabled:opacity-50"
        >
          <RefreshCw
            size={14}
            className={
              auditsQuery.isFetching ||
              pagesQuery.isFetching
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
          description="Choose the archived audit whose page redirects you want to inspect."
        />

        {audits.length === 0 ? (
          <EmptyState
            title="No saved audits available"
            description="Create an audit before inspecting redirect information."
          />
        ) : (
          <>
            <label
              htmlFor="redirect-audit-select"
              className="mb-2 block text-xs font-semibold text-slate-700"
            >
              Website audit
            </label>

            <select
              id="redirect-audit-select"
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

      {activeAuditId && (
        <>
          {/* DATA COVERAGE NOTICE */}

          <section className="rounded-xl border border-blue-200 bg-blue-50/50 p-4">
            <div className="flex items-start gap-3">
              <Info
                size={16}
                className="mt-0.5 shrink-0 text-blue-600"
              />

              <div>
                <h2 className="text-xs font-semibold text-blue-900">
                  Redirect detection and evidence coverage
                </h2>

                <p className="mt-1 text-[11px] leading-5 text-blue-800">
                  Redirect candidates are identified by comparing
                  archived requested_url and final_url values.
                  The existing page-list API returns a maximum of
                  {` ${MAX_LIST_RECORDS} `}records per request.
                  Statistics and pagination on this screen apply
                  to that returned dataset, not necessarily the
                  entire audit archive.
                </p>
              </div>
            </div>
          </section>

          {/* METRICS */}

          <section>
            <SectionHeader
              title="Redirect overview"
              description="Counts derived from the currently loaded archived page records."
            />

            <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
              <MetricCard
                label="Redirect candidates"
                value={formatNumber(
                  metrics.candidates,
                )}
                description="Loaded pages where requested and final URLs differ."
                icon={<GitBranch size={20} />}
              />

              <MetricCard
                label="Internal redirects"
                value={formatNumber(
                  metrics.internal,
                )}
                description="Candidate redirects whose source and destination hostnames match."
                icon={<Globe size={20} />}
              />

              <MetricCard
                label="External redirects"
                value={formatNumber(
                  metrics.external,
                )}
                description="Candidate redirects whose source and destination hostnames differ."
                icon={<ExternalLink size={20} />}
              />

              <MetricCard
                label="Final HTTP errors"
                value={formatNumber(
                  metrics.finalErrors,
                )}
                description="Candidates whose archived final HTTP response is 400 or higher."
                icon={<AlertTriangle size={20} />}
              />
            </div>
          </section>

          {/* SEARCH AND FILTERS */}

          <section className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
            <div className="mb-4 flex items-center gap-2">
              <Filter
                size={16}
                className="text-slate-500"
              />

              <h2 className="text-sm font-semibold text-slate-900">
                Search and filters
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
                  placeholder="Search page URLs and titles..."
                  aria-label="Search redirect source pages"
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

            <div className="mt-4">
              <p className="mb-2 text-[10px] font-semibold uppercase tracking-wide text-slate-500">
                Redirect scope
              </p>

              <div className="flex flex-wrap gap-2">
                {([
                  ['all', 'All redirects'],
                  ['internal', 'Internal'],
                  ['external', 'External'],
                ] as const).map(([value, label]) => (
                  <button
                    key={value}
                    type="button"
                    aria-pressed={
                      redirectFilter === value
                    }
                    onClick={() =>
                      handleFilterChange(value)
                    }
                    className={[
                      'rounded-lg px-3 py-2 text-[11px] font-semibold',
                      redirectFilter === value
                        ? 'bg-blue-600 text-white'
                        : 'border border-slate-200 bg-white text-slate-600 hover:bg-slate-50',
                    ].join(' ')}
                  >
                    {label}
                  </button>
                ))}
              </div>
            </div>
          </section>

          {/* REDIRECT RECORDS */}

          <section className="overflow-hidden rounded-xl border border-slate-200 bg-white shadow-sm">
            <header className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-200 p-4">
              <div>
                <h2 className="text-sm font-semibold text-slate-900">
                  Redirect records
                </h2>

                <p className="mt-1 text-[10px] text-slate-500">
                  Requested URLs, final destinations and archived response status.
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
              <LoadingState />
            ) : pagesQuery.isError ? (
              <ErrorState
                error={pagesQuery.error}
                onRetry={() => {
                  void pagesQuery.refetch();
                }}
              />
            ) : allPages.length === 0 ? (
              <EmptyState
                title="No archived pages found"
                description="The selected audit did not return any page records."
                icon={<FileSearch size={22} />}
              />
            ) : filteredCandidates.length === 0 ? (
              <EmptyState
                title="No matching redirect candidates"
                description="No loaded page records have different requested and final URLs under the selected filter. This does not prove that the entire audit contains no redirects."
                icon={<CheckCircle2 size={22} />}
              />
            ) : (
              <>
                <div className="overflow-x-auto">
                  <table className="w-full min-w-[1050px] border-collapse text-left">
                    <thead className="bg-slate-50">
                      <tr className="border-b border-slate-200">
                        {[
                          'Source URL',
                          'Destination URL',
                          'Scope',
                          'Final HTTP',
                          'Recorded hops',
                          'Page type',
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
                      {visibleCandidates.map(
                        (candidate, index) => {
                          const page =
                            candidate.page;

                          const identity =
                            getRedirectIdentity(
                              page,
                              index,
                            );

                          const loadedHops =
                            getRedirectHops(page);

                          return (
                            <tr
                              key={identity}
                              className="align-top hover:bg-slate-50"
                            >
                              <td className="max-w-[260px] px-4 py-3">
                                <SafeUrl
                                  value={
                                    candidate.sourceUrl
                                  }
                                />
                              </td>

                              <td className="max-w-[260px] px-4 py-3">
                                <div className="mb-1 text-slate-400">
                                  <ArrowRight size={13} />
                                </div>

                                <SafeUrl
                                  value={
                                    candidate.destinationUrl
                                  }
                                />
                              </td>

                              <td className="px-4 py-3">
                                <span
                                  className={[
                                    'rounded-full px-2.5 py-1',
                                    'text-[10px] font-semibold',
                                    candidate.internal
                                      ? 'bg-blue-50 text-blue-700'
                                      : 'bg-purple-50 text-purple-700',
                                  ].join(' ')}
                                >
                                  {candidate.internal
                                    ? 'Internal'
                                    : 'External'}
                                </span>
                              </td>

                              <td className="px-4 py-3">
                                <StatusBadge
                                  value={getNumber(
                                    page.http_status,
                                  )}
                                />
                              </td>

                              <td className="px-4 py-3 text-xs text-slate-600">
                                {loadedHops === null
                                  ? 'Not in summary'
                                  : loadedHops.length}
                              </td>

                              <td className="px-4 py-3 text-xs text-slate-600">
                                {formatLabel(
                                  page.page_type,
                                )}
                              </td>

                              <td className="px-4 py-3">
                                <button
                                  type="button"
                                  onClick={() =>
                                    setSelectedPageId(
                                      page.page_id,
                                    )
                                  }
                                  className="rounded-md border border-slate-200 bg-white px-3 py-1.5 text-xs font-medium text-blue-700 hover:bg-blue-50"
                                >
                                  Inspect
                                </button>
                              </td>
                            </tr>
                          );
                        },
                      )}
                    </tbody>
                  </table>
                </div>

                <Pagination
                  total={totalCandidates}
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

          {/* REDIRECT INSPECTOR */}

          {selectedCandidate && (
            <RedirectInspector
              key={selectedCandidate.page.page_id}
              candidate={selectedCandidate}
              auditId={activeAuditId}
              onClose={() =>
                setSelectedPageId(null)
              }
            />
          )}

          {/* REDIRECT STATUS REFERENCE */}

          <section className="rounded-xl border border-slate-200 bg-white p-5">
            <SectionHeader
              title="HTTP redirect status reference"
              description="Standard HTTP redirect response meanings. These are reference definitions, not claims that the selected website returned every status."
            />

            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 xl:grid-cols-5">
              {[
                {
                  code: 301,
                  name: 'Moved Permanently',
                  description:
                    'Permanent redirection to another URI.',
                },
                {
                  code: 302,
                  name: 'Found',
                  description:
                    'Temporary redirection.',
                },
                {
                  code: 303,
                  name: 'See Other',
                  description:
                    'Redirect to another resource, commonly using GET.',
                },
                {
                  code: 307,
                  name: 'Temporary Redirect',
                  description:
                    'Temporary redirect preserving the request method.',
                },
                {
                  code: 308,
                  name: 'Permanent Redirect',
                  description:
                    'Permanent redirect preserving the request method.',
                },
              ].map((item) => (
                <div
                  key={item.code}
                  className="rounded-lg border border-slate-100 bg-slate-50 p-3"
                >
                  <span className="text-lg font-semibold text-slate-800">
                    {item.code}
                  </span>

                  <p className="mt-1 text-xs font-semibold text-slate-700">
                    {item.name}
                  </p>

                  <p className="mt-2 text-[11px] leading-5 text-slate-500">
                    {item.description}
                  </p>
                </div>
              ))}
            </div>
          </section>

          {/* BACKEND INTEGRATION NOTICE */}

          <section className="rounded-xl border border-amber-200 bg-amber-50/60 p-5">
            <div className="flex items-start gap-3">
              <ShieldAlert
                size={19}
                className="mt-0.5 shrink-0 text-amber-700"
              />

              <div className="min-w-0">
                <h2 className="text-sm font-semibold text-amber-900">
                  Redirect reporting integration requirements
                </h2>

                <p className="mt-2 text-xs leading-6 text-amber-800">
                  The existing fetcher captures redirect chains,
                  but the page-list API does not expose the
                  chain in its compact response. Complete
                  redirect reporting requires reliable
                  persistence and retrieval of that evidence.
                </p>

                <ul className="mt-3 space-y-2 text-[11px] leading-5 text-slate-700">
                  <li>
                    1. Verify redirect_chain is persisted in
                    the canonical page payload.
                  </li>

                  <li>
                    2. Preserve every redirect hop and its
                    HTTP status, Location and destination.
                  </li>

                  <li>
                    3. Add a server-side redirect inventory
                    query for complete archive coverage.
                  </li>

                  <li>
                    4. Add server-side redirect-type,
                    chain-depth and destination filters.
                  </li>

                  <li>
                    5. Detect and persist redirect loops,
                    broken destinations and chain anomalies.
                  </li>

                  <li>
                    6. Expose aggregate redirect statistics
                    without relying on a 1000-page sample.
                  </li>
                </ul>
              </div>
            </div>
          </section>

          {/* DATA INTEGRITY NOTE */}

          <section className="rounded-xl border border-blue-200 bg-blue-50/50 p-4">
            <div className="flex items-start gap-3">
              <Info
                size={16}
                className="mt-0.5 shrink-0 text-blue-600"
              />

              <div>
                <h3 className="text-xs font-semibold text-blue-900">
                  Redirect candidates versus verified redirect hops
                </h3>

                <p className="mt-1 text-[11px] leading-5 text-blue-800">
                  A difference between requested_url and
                  final_url identifies a redirect candidate.
                  The recorded HTTP status of the final page
                  is not necessarily the status of the first
                  redirect. Use the archived redirect_chain
                  to establish individual redirect status codes.
                </p>
              </div>
            </div>
          </section>
        </>
      )}

      {/* FOOTER */}

      <footer className="flex flex-wrap items-center justify-between gap-3 border-t border-slate-200 pt-4">
        <div className="flex items-center gap-2 text-[10px] text-slate-400">
          <GitBranch size={13} />

          Redirects · HTTP status · Destination evidence
        </div>

        <span className="text-[10px] text-slate-400">
          SEO Auditor · Redirects
        </span>
      </footer>
    </main>
  );
}

export default RedirectsPage;
