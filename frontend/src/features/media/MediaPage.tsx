
/**
 * SEO Auditor - Media Dashboard
 *
 * File:
 * frontend/src/features/media/MediaPage.tsx
 *
 * Phase 9 - Media feature.
 *
 * Backend integration:
 * - extraction/resources.py
 * - extraction/images.py
 * - extraction/page_data.py
 * - storage/repositories/resources.py
 * - api/routes/resources.py
 *
 * API:
 * - GET /audits
 * - GET /audits/{audit_id}/pages
 * - GET /audits/{audit_id}/resources
 * - GET /audits/{audit_id}/resources/{resource_id}
 * - GET /audits/{audit_id}/resources/{resource_id}/pages
 * - GET /audits/{audit_id}/resources/{resource_id}/occurrences
 * - GET /audits/{audit_id}/pages/{page_id}/resources
 *
 * Important:
 * - Media resources use the canonical resource_type="media".
 * - Video/audio classification uses recorded MIME types.
 * - Unknown metadata is not fabricated.
 * - Optional occurrence storage is handled gracefully.
 * - Resources are not independently downloaded by this page.
 */

import {
  useMemo,
  useState,
} from 'react';

import {
  useQuery,
} from '@tanstack/react-query';

import {
  Activity,
  AlertCircle,
  AudioLines,
  ArrowDownToLine,
  ArrowUpRight,
  CheckCircle2,
  ChevronLeft,
  ChevronRight,
  Clock,
  Database,
  ExternalLink,
  FileAudio,
  FileSearch,
  FileVideo,
  Filter,
  Globe,
  HardDrive,
  Info,
  Layers,
  Link2,
  ListFilter,
  MonitorPlay,
  Network,
  RefreshCw,
  Search,
  Server,
  ShieldCheck,
  ShieldOff,
  X,
} from 'lucide-react';

import {
  apiRequest,
  auditApi,
  pageApi,
} from '../../lib/api-client';

// ============================================================
// CONSTANTS
// ============================================================

const QUERY_KEY = [
  'media-dashboard',
] as const;

const DEFAULT_PAGE_SIZE = 50;

const MAX_PAGE_SIZE = 1000;

const PAGE_SIZE_OPTIONS = [
  25,
  50,
  100,
] as const;

const RESOURCE_SORT_OPTIONS = [
  {
    value: 'url',
    label: 'Resource URL',
  },
  {
    value: 'host',
    label: 'Hostname',
  },
  {
    value: 'mime_type',
    label: 'MIME type',
  },
  {
    value: 'http_status',
    label: 'HTTP status',
  },
  {
    value: 'size_bytes',
    label: 'File size',
  },
  {
    value: 'duration_ms',
    label: 'Duration',
  },
  {
    value: 'first_seen_at',
    label: 'First discovered',
  },
] as const;

type MediaCategory =
  | 'all'
  | 'video'
  | 'audio'
  | 'other';

type MediaTab =
  | 'overview'
  | 'resources'
  | 'relationships'
  | 'evidence';

type ThirdPartyFilter =
  | 'all'
  | 'first-party'
  | 'third-party';

// ============================================================
// API CONTRACTS
// ============================================================

interface AuditRecord {
  audit_id: string;
  target?: string | null;
  normalized_site?: string | null;
  status?: string | null;
  created_at?: string | null;
}

interface PageRecord {
  page_id: string;
  audit_id?: string;
  requested_url?: string | null;
  normalized_url?: string | null;
  final_url?: string | null;
  title?: string | null;
  http_status?: number | null;
}

interface PaginatedResponse<T> {
  audit_id?: string;
  items: T[];
  total: number;
  limit: number;
  offset: number;
  has_more?: boolean;
}

interface MediaResource {
  resource_id: string;
  audit_id?: string;

  url?: string | null;
  normalized_url?: string | null;
  host?: string | null;

  resource_type?: string | null;
  mime_type?: string | null;

  http_status?: number | null;

  size_bytes?: number | null;
  duration_ms?: number | null;

  is_third_party?: boolean | number | null;

  discovered_from_page_id?: string | null;

  first_seen_at?: string | null;
  created_at?: string | null;

  payload_json?: string | Record<string, unknown> | null;

  [key: string]: unknown;
}

interface ResourceDetailResponse {
  audit_id?: string;
  resource: MediaResource;
  relationship_count?: number;
}

interface ResourcePagesResponse
  extends PaginatedResponse<Record<string, unknown>> {
  resource?: Record<string, unknown>;
  resource_id?: string;
}

interface ResourceOccurrencesResponse
  extends PaginatedResponse<Record<string, unknown>> {
  resource_id?: string;
}

interface PageResourcesResponse
  extends PaginatedResponse<Record<string, unknown>> {
  page_id?: string;
}

// ============================================================
// GENERAL HELPERS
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

  if (
    typeof value === 'number' ||
    typeof value === 'boolean'
  ) {
    return String(value);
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

  return new Intl.NumberFormat(
    undefined,
    {
      maximumFractionDigits: 2,
    },
  ).format(value);
}

function formatBytes(
  value: unknown,
): string {
  const bytes = getNumber(value);

  if (bytes === null || bytes < 0) {
    return 'Unavailable';
  }

  if (bytes === 0) {
    return '0 Bytes';
  }

  const units = [
    'Bytes',
    'KB',
    'MB',
    'GB',
    'TB',
  ];

  const index = Math.min(
    Math.floor(
      Math.log(bytes) / Math.log(1024),
    ),
    units.length - 1,
  );

  const formatted =
    bytes / Math.pow(1024, index);

  return `${formatted.toFixed(index === 0 ? 0 : 2)} ${units[index]}`;
}

function formatDuration(
  value: unknown,
): string {
  const milliseconds = getNumber(value);

  if (
    milliseconds === null ||
    milliseconds < 0
  ) {
    return 'Unavailable';
  }

  if (milliseconds < 1000) {
    return `${milliseconds.toFixed(1)} ms`;
  }

  return `${(milliseconds / 1000).toFixed(2)} s`;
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

function getResourceUrl(
  resource: MediaResource,
): string {
  return (
    getText(resource.url) ??
    getText(resource.normalized_url) ??
    'URL unavailable'
  );
}

function getMimeType(
  resource: MediaResource,
): string {
  return (
    getText(resource.mime_type) ??
    'application/octet-stream'
  ).toLowerCase();
}

function getHostname(
  resource: MediaResource,
): string {
  const stored = getText(resource.host);

  if (stored) {
    return stored;
  }

  try {
    return new URL(
      getResourceUrl(resource),
    ).hostname;
  } catch {
    return 'Unknown host';
  }
}

function getResourceCategory(
  resource: MediaResource,
): Exclude<MediaCategory, 'all'> {
  const mime = getMimeType(resource);

  if (mime.startsWith('video/')) {
    return 'video';
  }

  if (mime.startsWith('audio/')) {
    return 'audio';
  }

  return 'other';
}

function getResourceId(
  resource: MediaResource,
): string {
  return resource.resource_id;
}

function isThirdParty(
  resource: MediaResource,
): boolean | null {
  const value = resource.is_third_party;

  if (typeof value === 'boolean') {
    return value;
  }

  if (value === 1) {
    return true;
  }

  if (value === 0) {
    return false;
  }

  return null;
}

function getStatusLabel(
  status: unknown,
): string {
  const value = getNumber(status);

  return value === null
    ? 'Not recorded'
    : String(value);
}

function getStatusClass(
  status: unknown,
): string {
  const value = getNumber(status);

  if (value === null) {
    return 'bg-slate-100 text-slate-600';
  }

  if (value >= 200 && value < 300) {
    return 'bg-green-50 text-green-700';
  }

  if (value >= 300 && value < 400) {
    return 'bg-amber-50 text-amber-700';
  }

  if (value >= 400) {
    return 'bg-red-50 text-red-700';
  }

  return 'bg-slate-100 text-slate-600';
}

function getPayload(
  resource: MediaResource,
): Record<string, unknown> {
  const payload = resource.payload_json;

  if (
    payload &&
    typeof payload === 'object' &&
    !Array.isArray(payload)
  ) {
    return payload;
  }

  if (typeof payload === 'string') {
    try {
      const parsed: unknown = JSON.parse(payload);

      if (
        parsed &&
        typeof parsed === 'object' &&
        !Array.isArray(parsed)
      ) {
        return parsed as Record<string, unknown>;
      }
    } catch {
      return {};
    }
  }

  return {};
}

// ============================================================
// PRESENTATION COMPONENTS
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
  icon?: React.ReactNode;
}) {
  return (
    <div className="flex min-h-40 flex-col items-center justify-center px-6 py-10 text-center">
      <div className="flex h-12 w-12 items-center justify-center rounded-xl bg-slate-100 text-slate-500">
        {icon ?? <MonitorPlay size={22} />}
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
      className="flex min-h-36 items-center justify-center gap-2 text-xs text-slate-500"
    >
      <RefreshCw
        size={15}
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
      className="rounded-xl border border-red-200 bg-red-50 p-4"
    >
      <div className="flex items-start gap-3">
        <AlertCircle
          size={18}
          className="mt-0.5 shrink-0 text-red-600"
        />

        <div className="min-w-0 flex-1">
          <p className="text-xs font-semibold text-red-800">
            Unable to retrieve media information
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

function DataValue({
  label,
  value,
}: {
  label: string;
  value: unknown;
}) {
  return (
    <div className="min-w-0 rounded-lg bg-slate-50 p-3">
      <p className="text-[10px] font-semibold text-slate-500">
        {label}
      </p>

      <p className="mt-2 break-words text-[11px] leading-5 text-slate-800">
        {getText(value) ?? 'Unavailable'}
      </p>
    </div>
  );
}

function StatusBadge({
  status,
}: {
  status: unknown;
}) {
  return (
    <span
      className={[
        'inline-flex rounded-full px-2.5 py-1',
        'text-[10px] font-semibold',
        getStatusClass(status),
      ].join(' ')}
    >
      {getStatusLabel(status)}
    </span>
  );
}

function CategoryBadge({
  category,
}: {
  category: string;
}) {
  const styles: Record<string, string> = {
    video: 'bg-purple-50 text-purple-700',
    audio: 'bg-blue-50 text-blue-700',
    other: 'bg-slate-100 text-slate-600',
  };

  return (
    <span
      className={[
        'inline-flex rounded-full px-2.5 py-1',
        'text-[10px] font-semibold capitalize',
        styles[category] ?? styles.other,
      ].join(' ')}
    >
      {category}
    </span>
  );
}

// ============================================================
// RESOURCE CARD
// ============================================================

function ResourceCard({
  resource,
  onSelect,
}: {
  resource: MediaResource;
  onSelect: (resource: MediaResource) => void;
}) {
  const category =
    getResourceCategory(resource);

  const Icon =
    category === 'video'
      ? FileVideo
      : category === 'audio'
        ? FileAudio
        : MonitorPlay;

  const thirdParty =
    isThirdParty(resource);

  return (
    <article className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
      <div className="flex flex-col gap-4 sm:flex-row sm:items-start">
        <div className="flex h-11 w-11 shrink-0 items-center justify-center rounded-xl bg-blue-50 text-blue-600">
          <Icon size={21} />
        </div>

        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-2">
            <CategoryBadge category={category} />

            <StatusBadge
              status={resource.http_status}
            />

            {thirdParty !== null && (
              <span
                className={[
                  'rounded-full px-2.5 py-1 text-[10px] font-semibold',
                  thirdParty
                    ? 'bg-amber-50 text-amber-700'
                    : 'bg-green-50 text-green-700',
                ].join(' ')}
              >
                {thirdParty
                  ? 'Third party'
                  : 'First party'}
              </span>
            )}
          </div>

          <p className="mt-3 break-all text-xs font-semibold leading-5 text-slate-800">
            {getResourceUrl(resource)}
          </p>

          <div className="mt-2 flex flex-wrap gap-x-4 gap-y-2 text-[10px] text-slate-500">
            <span>
              MIME: {getMimeType(resource)}
            </span>

            <span>
              Host: {getHostname(resource)}
            </span>
          </div>

          <div className="mt-3 grid grid-cols-2 gap-2 sm:grid-cols-4">
            <DataValue
              label="File size"
              value={formatBytes(
                resource.size_bytes,
              )}
            />

            <DataValue
              label="Duration"
              value={formatDuration(
                resource.duration_ms,
              )}
            />

            <DataValue
              label="Resource type"
              value={resource.resource_type}
            />

            <DataValue
              label="First discovered"
              value={formatDate(
                resource.first_seen_at,
              )}
            />
          </div>
        </div>

        <button
          type="button"
          onClick={() => onSelect(resource)}
          className="inline-flex h-9 shrink-0 items-center justify-center gap-2 rounded-lg border border-slate-200 px-3 text-[10px] font-semibold text-blue-700 hover:bg-blue-50"
        >
          <FileSearch size={13} />
          Inspect
        </button>
      </div>
    </article>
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
    total === 0
      ? 0
      : offset + 1;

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
          media resources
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
// MAIN MEDIA PAGE
// ============================================================

export function MediaPage() {
  // ----------------------------------------------------------
  // AUDIT SELECTION
  // ----------------------------------------------------------

  const [selectedAuditId, setSelectedAuditId] =
    useState('');

  // ----------------------------------------------------------
  // SEARCH AND FILTERS
  // ----------------------------------------------------------

  const [search, setSearch] =
    useState('');

  const [appliedSearch, setAppliedSearch] =
    useState('');

  const [category, setCategory] =
    useState<MediaCategory>('all');

  const [thirdParty, setThirdParty] =
    useState<ThirdPartyFilter>('all');

  const [httpStatus, setHttpStatus] =
    useState('');

  const [sortBy, setSortBy] =
    useState('url');

  const [sortOrder, setSortOrder] =
    useState<'asc' | 'desc'>('asc');

  // ----------------------------------------------------------
  // PAGINATION
  // ----------------------------------------------------------

  const [limit, setLimit] =
    useState(DEFAULT_PAGE_SIZE);

  const [offset, setOffset] =
    useState(0);

  // ----------------------------------------------------------
  // PAGE RELATIONSHIPS
  // ----------------------------------------------------------

  const [selectedPageId, setSelectedPageId] =
    useState('');

  // ----------------------------------------------------------
  // TABS
  // ----------------------------------------------------------

  const [activeTab, setActiveTab] =
    useState<MediaTab>('overview');

  // ----------------------------------------------------------
  // RESOURCE SELECTION
  // ----------------------------------------------------------

  const [selectedResource, setSelectedResource] =
    useState<MediaResource | null>(null);

  // ----------------------------------------------------------
  // AUDITS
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
  // PAGES
  // ----------------------------------------------------------

  const pagesQuery = useQuery({
    queryKey: [
      ...QUERY_KEY,
      activeAuditId,
      'pages',
    ],

    queryFn: ({ signal }) =>
      pageApi.list<
        PaginatedResponse<PageRecord>
      >(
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

  const pages =
    pagesQuery.data?.items ?? [];

  // ----------------------------------------------------------
  // MEDIA RESOURCE LIST
  // ----------------------------------------------------------

  const resourcesQuery = useQuery({
    queryKey: [
      ...QUERY_KEY,
      activeAuditId,
      'resources',
      appliedSearch,
      category,
      thirdParty,
      httpStatus,
      sortBy,
      sortOrder,
      limit,
      offset,
    ],

    queryFn: ({ signal }) =>
      apiRequest<PaginatedResponse<MediaResource>>(
        `/audits/${encodeURIComponent(activeAuditId)}/resources`,
        {
          method: 'GET',
          query: {
            resource_type: 'media',

            search:
              appliedSearch || undefined,

            third_party:
              thirdParty === 'all'
                ? undefined
                : thirdParty === 'third-party',

            http_status:
              httpStatus
                ? Number(httpStatus)
                : undefined,

            sort_by: sortBy,
            sort_order: sortOrder,

            limit: MAX_PAGE_SIZE,
            offset: 0,
          },
          signal,
        },
      ),

    enabled: Boolean(activeAuditId),

    staleTime: 20_000,
  });

  const allMatchingResources =
    resourcesQuery.data?.items ?? [];

  // ----------------------------------------------------------
  // CATEGORY FILTER
  //
  // Category is derived from the stored MIME type.
  // It is not sent as a server filter because the
  // backend exposes resource_type="media".
  // ----------------------------------------------------------

  const categoryResources = useMemo(
    () =>
      allMatchingResources.filter(
        (resource) =>
          category === 'all' ||
          getResourceCategory(resource) === category,
      ),
    [
      allMatchingResources,
      category,
    ],
  );

  const totalMatching =
    categoryResources.length;

  const visibleResources =
    categoryResources.slice(
      offset,
      offset + limit,
    );

  // ----------------------------------------------------------
  // PAGE RESOURCE RELATIONSHIPS
  // ----------------------------------------------------------

  const pageResourcesQuery = useQuery({
    queryKey: [
      ...QUERY_KEY,
      activeAuditId,
      'page-resources',
      selectedPageId,
    ],

    queryFn: ({ signal }) =>
      apiRequest<PageResourcesResponse>(
        `/audits/${encodeURIComponent(activeAuditId)}/pages/${encodeURIComponent(selectedPageId)}/resources`,
        {
          method: 'GET',
          query: {
            limit: 1000,
            offset: 0,
          },
          signal,
        },
      ),

    enabled: Boolean(
      activeAuditId &&
      selectedPageId,
    ),

    staleTime: 20_000,
  });

  // ----------------------------------------------------------
  // RESOURCE DETAIL
  // ----------------------------------------------------------

  const resourceDetailQuery = useQuery({
    queryKey: [
      ...QUERY_KEY,
      activeAuditId,
      'resource-detail',
      selectedResource?.resource_id,
    ],

    queryFn: ({ signal }) =>
      apiRequest<ResourceDetailResponse>(
        `/audits/${encodeURIComponent(activeAuditId)}/resources/${encodeURIComponent(selectedResource!.resource_id)}`,
        {
          method: 'GET',
          signal,
        },
      ),

    enabled: Boolean(
      activeAuditId &&
      selectedResource?.resource_id,
    ),

    staleTime: 30_000,
  });

  // ----------------------------------------------------------
  // RESOURCE PAGES
  // ----------------------------------------------------------

  const resourcePagesQuery = useQuery({
    queryKey: [
      ...QUERY_KEY,
      activeAuditId,
      'resource-pages',
      selectedResource?.resource_id,
    ],

    queryFn: ({ signal }) =>
      apiRequest<ResourcePagesResponse>(
        `/audits/${encodeURIComponent(activeAuditId)}/resources/${encodeURIComponent(selectedResource!.resource_id)}/pages`,
        {
          method: 'GET',
          query: {
            limit: 1000,
            offset: 0,
          },
          signal,
        },
      ),

    enabled: Boolean(
      activeAuditId &&
      selectedResource?.resource_id,
    ),

    staleTime: 30_000,
  });

  // ----------------------------------------------------------
  // RESOURCE OCCURRENCES
  //
  // The initial migration does not create this table.
  // A 501 response is treated as optional unavailability.
  // ----------------------------------------------------------

  const occurrencesQuery = useQuery({
    queryKey: [
      ...QUERY_KEY,
      activeAuditId,
      'resource-occurrences',
      selectedResource?.resource_id,
    ],

    queryFn: ({ signal }) =>
      apiRequest<ResourceOccurrencesResponse>(
        `/audits/${encodeURIComponent(activeAuditId)}/resources/${encodeURIComponent(selectedResource!.resource_id)}/occurrences`,
        {
          method: 'GET',
          query: {
            limit: 100,
            offset: 0,
          },
          signal,
        },
      ),

    enabled: Boolean(
      activeAuditId &&
      selectedResource?.resource_id,
    ),

    retry: false,

    staleTime: 30_000,
  });

  // ----------------------------------------------------------
  // SUMMARY
  //
  // These statistics describe returned records,
  // not necessarily the entire audit when the
  // backend returns more than the 1000-record cap.
  // ----------------------------------------------------------

  const summary = useMemo(() => {
    const result = {
      total: categoryResources.length,
      video: 0,
      audio: 0,
      other: 0,
      firstParty: 0,
      thirdParty: 0,
      unknownParty: 0,
      successful: 0,
      redirects: 0,
      errors: 0,
      unknownStatus: 0,
      knownSize: 0,
      totalBytes: 0,
      knownDuration: 0,
      totalDuration: 0,
      knownMime: 0,
    };

    for (const resource of categoryResources) {
      const resourceCategory =
        getResourceCategory(resource);

      result[resourceCategory] += 1;

      const party =
        isThirdParty(resource);

      if (party === true) {
        result.thirdParty += 1;
      } else if (party === false) {
        result.firstParty += 1;
      } else {
        result.unknownParty += 1;
      }

      const status =
        getNumber(resource.http_status);

      if (status === null) {
        result.unknownStatus += 1;
      } else if (status >= 200 && status < 300) {
        result.successful += 1;
      } else if (status >= 300 && status < 400) {
        result.redirects += 1;
      } else if (status >= 400) {
        result.errors += 1;
      }

      const size =
        getNumber(resource.size_bytes);

      if (size !== null) {
        result.knownSize += 1;
        result.totalBytes += size;
      }

      const duration =
        getNumber(resource.duration_ms);

      if (duration !== null) {
        result.knownDuration += 1;
        result.totalDuration += duration;
      }

      if (
        getText(resource.mime_type)
      ) {
        result.knownMime += 1;
      }
    }

    return result;
  }, [categoryResources]);

  // ----------------------------------------------------------
  // CATEGORY COUNTS
  // ----------------------------------------------------------

  const categoryCounts = useMemo(() => {
    return {
      all: allMatchingResources.length,

      video: allMatchingResources.filter(
        (resource) =>
          getResourceCategory(resource) === 'video',
      ).length,

      audio: allMatchingResources.filter(
        (resource) =>
          getResourceCategory(resource) === 'audio',
      ).length,

      other: allMatchingResources.filter(
        (resource) =>
          getResourceCategory(resource) === 'other',
      ).length,
    };
  }, [allMatchingResources]);

  // ----------------------------------------------------------
  // FILTERED HOST SUMMARY
  // ----------------------------------------------------------

  const hostSummary = useMemo(() => {
    const hosts = new Map<string, number>();

    for (const resource of categoryResources) {
      const host = getHostname(resource);

      hosts.set(
        host,
        (hosts.get(host) ?? 0) + 1,
      );
    }

    return [...hosts.entries()]
      .sort((a, b) => b[1] - a[1])
      .slice(0, 10);
  }, [categoryResources]);

  // ----------------------------------------------------------
  // HANDLERS
  // ----------------------------------------------------------

  function resetFilters() {
    setSearch('');
    setAppliedSearch('');
    setCategory('all');
    setThirdParty('all');
    setHttpStatus('');
    setSortBy('url');
    setSortOrder('asc');
    setLimit(DEFAULT_PAGE_SIZE);
    setOffset(0);
    setSelectedPageId('');
    setSelectedResource(null);
    setActiveTab('overview');
  }

  function handleAuditChange(
    auditId: string,
  ) {
    setSelectedAuditId(auditId);
    resetFilters();
  }

  function handleRefresh() {
    void auditsQuery.refetch();

    if (activeAuditId) {
      void pagesQuery.refetch();
      void resourcesQuery.refetch();
    }

    if (selectedPageId) {
      void pageResourcesQuery.refetch();
    }

    if (selectedResource) {
      void resourceDetailQuery.refetch();
      void resourcePagesQuery.refetch();
      void occurrencesQuery.refetch();
    }
  }

  function handleSearch() {
    setAppliedSearch(search.trim());
    setOffset(0);
    setSelectedResource(null);
  }

  function handleCategoryChange(
    nextCategory: MediaCategory,
  ) {
    setCategory(nextCategory);
    setOffset(0);
    setSelectedResource(null);
  }

  function handleThirdPartyChange(
    value: ThirdPartyFilter,
  ) {
    setThirdParty(value);
    setOffset(0);
    setSelectedResource(null);
  }

  function handleStatusChange(
    value: string,
  ) {
    setHttpStatus(value);
    setOffset(0);
    setSelectedResource(null);
  }

  function handleSortChange(
    value: string,
  ) {
    setSortBy(value);
    setOffset(0);
  }

  function handleSortOrderChange(
    value: 'asc' | 'desc',
  ) {
    setSortOrder(value);
    setOffset(0);
  }

  function handleLimitChange(
    value: number,
  ) {
    if (
      !PAGE_SIZE_OPTIONS.includes(
        value as (typeof PAGE_SIZE_OPTIONS)[number],
      )
    ) {
      return;
    }

    setLimit(value);
    setOffset(0);
  }

  function selectResource(
    resource: MediaResource,
  ) {
    setSelectedResource(resource);
    setActiveTab('evidence');
  }

  // ==========================================================
  // INITIAL LOADING
  // ==========================================================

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

  // ==========================================================
  // AUDIT ERROR
  // ==========================================================

  if (
    auditsQuery.isError &&
    !auditsQuery.data
  ) {
    return (
      <main className="mx-auto w-full max-w-[1600px] space-y-5 p-5 sm:p-6 lg:p-8">
        <h1 className="text-2xl font-semibold text-slate-900">
          Media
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
            <MonitorPlay size={22} />
          </div>

          <div>
            <h1 className="text-2xl font-semibold tracking-tight text-slate-900">
              Media
            </h1>

            <p className="mt-1 text-xs text-slate-500">
              Inspect discovered video, audio and
              other media resources across audited pages.
            </p>
          </div>
        </div>

        <button
          type="button"
          onClick={handleRefresh}
          disabled={
            auditsQuery.isFetching ||
            resourcesQuery.isFetching ||
            pagesQuery.isFetching
          }
          className="inline-flex h-9 items-center justify-center gap-2 rounded-lg border border-slate-200 bg-white px-3 text-xs font-medium text-slate-600 hover:bg-slate-50 disabled:opacity-50"
        >
          <RefreshCw
            size={14}
            className={
              auditsQuery.isFetching ||
              resourcesQuery.isFetching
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
          description="Choose a saved website audit to inspect its media resources."
        />

        {audits.length === 0 ? (
          <EmptyState
            title="No saved audits available"
            description="Create a website audit before inspecting media resources."
          />
        ) : (
          <>
            <label
              htmlFor="media-audit-select"
              className="mb-2 block text-xs font-semibold text-slate-700"
            >
              Website audit
            </label>

            <select
              id="media-audit-select"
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

                <span className="rounded-full bg-slate-100 px-3 py-1 text-[10px] font-semibold text-slate-600">
                  {formatLabel(selectedAudit.status)}
                </span>
              </div>
            )}
          </>
        )}
      </section>

      {activeAuditId && (
        <>
          {/* DATA SCOPE NOTICE */}

          <section className="rounded-xl border border-blue-200 bg-blue-50/50 p-4">
            <div className="flex items-start gap-3">
              <Info
                size={17}
                className="mt-0.5 shrink-0 text-blue-700"
              />

              <div>
                <h2 className="text-xs font-semibold text-blue-900">
                  Media extraction information
                </h2>

                <p className="mt-1 text-[11px] leading-5 text-blue-800">
                  Media resources are loaded from
                  the persisted resources dataset
                  using resource_type=media.
                  Audio and video classifications
                  use the recorded MIME type.
                  File sizes, durations, HTTP
                  responses and third-party status
                  are displayed only when recorded.
                </p>
              </div>
            </div>
          </section>

          {/* SEARCH */}

          <section className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
            <div className="mb-4 flex items-center gap-2">
              <Search
                size={16}
                className="text-slate-500"
              />

              <h2 className="text-sm font-semibold text-slate-900">
                Find media resources
              </h2>
            </div>

            <div className="flex flex-col gap-3 sm:flex-row">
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
                  onKeyDown={(event) => {
                    if (event.key === 'Enter') {
                      handleSearch();
                    }
                  }}
                  placeholder="Search media URL, hostname or MIME type..."
                  className="h-10 w-full rounded-lg border border-slate-200 pl-9 pr-3 text-xs text-slate-700 outline-none focus:border-blue-400 focus:ring-2 focus:ring-blue-100"
                />
              </div>

              <button
                type="button"
                onClick={handleSearch}
                className="h-10 rounded-lg bg-blue-600 px-5 text-xs font-semibold text-white hover:bg-blue-700"
              >
                Search
              </button>

              <button
                type="button"
                onClick={resetFilters}
                className="h-10 rounded-lg border border-slate-200 px-4 text-xs font-semibold text-slate-600 hover:bg-slate-50"
              >
                Reset
              </button>
            </div>
          </section>

          {/* CATEGORY FILTERS */}

          <section className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
            <SectionHeader
              title="Media category"
              description="Filter media resources using their recorded MIME type."
            />

            <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
              {([
                ['all', 'All media', categoryCounts.all],
                ['video', 'Video', categoryCounts.video],
                ['audio', 'Audio', categoryCounts.audio],
                ['other', 'Other media', categoryCounts.other],
              ] as const).map(
                ([value, label, count]) => (
                  <button
                    key={value}
                    type="button"
                    onClick={() =>
                      handleCategoryChange(value)
                    }
                    className={[
                      'rounded-xl border p-4 text-left transition-colors',
                      category === value
                        ? 'border-blue-300 bg-blue-50'
                        : 'border-slate-200 bg-white hover:bg-slate-50',
                    ].join(' ')}
                  >
                    <p className="text-[10px] font-semibold text-slate-500">
                      {label}
                    </p>

                    <p className="mt-2 text-xl font-semibold text-slate-900">
                      {formatNumber(count)}
                    </p>
                  </button>
                ),
              )}
            </div>
          </section>

          {/* FILTERS */}

          <section className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
            <div className="mb-4 flex items-center gap-2">
              <ListFilter
                size={15}
                className="text-slate-500"
              />

              <h2 className="text-xs font-semibold text-slate-800">
                Resource filters
              </h2>
            </div>

            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 xl:grid-cols-3">
              <label className="block">
                <span className="mb-2 block text-[10px] font-semibold text-slate-500">
                  Resource origin
                </span>

                <select
                  value={thirdParty}
                  onChange={(event) =>
                    handleThirdPartyChange(
                      event.target.value as ThirdPartyFilter,
                    )
                  }
                  className="h-10 w-full rounded-lg border border-slate-200 bg-white px-3 text-xs text-slate-700"
                >
                  <option value="all">
                    All resources
                  </option>

                  <option value="first-party">
                    First-party
                  </option>

                  <option value="third-party">
                    Third-party
                  </option>
                </select>
              </label>

              <label className="block">
                <span className="mb-2 block text-[10px] font-semibold text-slate-500">
                  HTTP status
                </span>

                <select
                  value={httpStatus}
                  onChange={(event) =>
                    handleStatusChange(
                      event.target.value,
                    )
                  }
                  className="h-10 w-full rounded-lg border border-slate-200 bg-white px-3 text-xs text-slate-700"
                >
                  <option value="">
                    All statuses
                  </option>

                  <option value="200">
                    200
                  </option>

                  <option value="206">
                    206 Partial Content
                  </option>

                  <option value="301">
                    301
                  </option>

                  <option value="302">
                    302
                  </option>

                  <option value="403">
                    403
                  </option>

                  <option value="404">
                    404
                  </option>

                  <option value="500">
                    500
                  </option>
                </select>
              </label>

              <label className="block">
                <span className="mb-2 block text-[10px] font-semibold text-slate-500">
                  Sort by
                </span>

                <select
                  value={sortBy}
                  onChange={(event) =>
                    handleSortChange(
                      event.target.value,
                    )
                  }
                  className="h-10 w-full rounded-lg border border-slate-200 bg-white px-3 text-xs text-slate-700"
                >
                  {RESOURCE_SORT_OPTIONS.map(
                    (option) => (
                      <option
                        key={option.value}
                        value={option.value}
                      >
                        {option.label}
                      </option>
                    ),
                  )}
                </select>
              </label>
            </div>

            <div className="mt-4 flex flex-wrap items-center gap-3 border-t border-slate-100 pt-4">
              <label className="flex items-center gap-2 text-[10px] text-slate-500">
                Sort order

                <select
                  value={sortOrder}
                  onChange={(event) =>
                    handleSortOrderChange(
                      event.target.value as 'asc' | 'desc',
                    )
                  }
                  className="h-8 rounded-md border border-slate-200 bg-white px-2 text-xs"
                >
                  <option value="asc">
                    Ascending
                  </option>

                  <option value="desc">
                    Descending
                  </option>
                </select>
              </label>
            </div>
          </section>

          {/* TABS */}

          <section className="overflow-hidden rounded-xl border border-slate-200 bg-white shadow-sm">
            <header className="border-b border-slate-200 p-4">
              <h2 className="text-sm font-semibold text-slate-900">
                Media analysis
              </h2>

              <div className="mt-4 flex gap-2 overflow-x-auto pb-1">
                {([
                  ['overview', 'Overview'],
                  ['resources', 'Media resources'],
                  ['relationships', 'Page relationships'],
                  ['evidence', 'Resource evidence'],
                ] as const).map(
                  ([value, label]) => (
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
                  ),
                )}
              </div>
            </header>

            <div className="space-y-5 p-4">

              {/* OVERVIEW */}

              {activeTab === 'overview' && (
                <>
                  <section>
                    <SectionHeader
                      title="Media resource summary"
                      description="Metrics describe the currently returned resource dataset and selected filters."
                    />

                    {resourcesQuery.isLoading ? (
                      <LoadingState message="Loading media resources..." />
                    ) : resourcesQuery.isError ? (
                      <ErrorState
                        error={resourcesQuery.error}
                        onRetry={() => {
                          void resourcesQuery.refetch();
                        }}
                      />
                    ) : (
                      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 xl:grid-cols-4">
                        <MetricCard
                          label="Media resources"
                          value={formatNumber(
                            summary.total,
                          )}
                          description="Resources in the currently loaded media dataset."
                          icon={<MonitorPlay size={19} />}
                        />

                        <MetricCard
                          label="Video resources"
                          value={formatNumber(
                            summary.video,
                          )}
                          description="Resources with video MIME types."
                          icon={<FileVideo size={19} />}
                        />

                        <MetricCard
                          label="Audio resources"
                          value={formatNumber(
                            summary.audio,
                          )}
                          description="Resources with audio MIME types."
                          icon={<AudioLines size={19} />}
                        />

                        <MetricCard
                          label="Other media"
                          value={formatNumber(
                            summary.other,
                          )}
                          description="Media resources without video/audio MIME classification."
                          icon={<Layers size={19} />}
                        />

                        <MetricCard
                          label="First-party"
                          value={formatNumber(
                            summary.firstParty,
                          )}
                          description="Resources recorded as not third-party."
                          icon={<ShieldCheck size={19} />}
                        />

                        <MetricCard
                          label="Third-party"
                          value={formatNumber(
                            summary.thirdParty,
                          )}
                          description="Resources recorded as third-party."
                          icon={<ExternalLink size={19} />}
                        />

                        <MetricCard
                          label="HTTP errors"
                          value={formatNumber(
                            summary.errors,
                          )}
                          description="Recorded destination responses with status 400 or higher."
                          icon={<AlertCircle size={19} />}
                        />

                        <MetricCard
                          label="Known file sizes"
                          value={formatNumber(
                            summary.knownSize,
                          )}
                          description="Resources with a recorded size in bytes."
                          icon={<HardDrive size={19} />}
                        />
                      </div>
                    )}
                  </section>

                  <section className="rounded-xl border border-slate-200 p-4">
                    <SectionHeader
                      title="HTTP response observations"
                      description="Response status distribution for resources with available observations."
                    />

                    <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
                      <DataValue
                        label="Successful responses"
                        value={summary.successful}
                      />

                      <DataValue
                        label="Redirect responses"
                        value={summary.redirects}
                      />

                      <DataValue
                        label="Error responses"
                        value={summary.errors}
                      />

                      <DataValue
                        label="Unknown status"
                        value={summary.unknownStatus}
                      />
                    </div>
                  </section>

                  <section className="rounded-xl border border-slate-200 p-4">
                    <SectionHeader
                      title="Recorded media measurements"
                      description="Aggregated values from resource records that contain these fields."
                    />

                    <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
                      <DataValue
                        label="Known file-size records"
                        value={summary.knownSize}
                      />

                      <DataValue
                        label="Sum of recorded file sizes"
                        value={formatBytes(
                          summary.totalBytes,
                        )}
                      />

                      <DataValue
                        label="Known duration records"
                        value={summary.knownDuration}
                      />

                      <DataValue
                        label="Sum of recorded durations"
                        value={formatDuration(
                          summary.totalDuration,
                        )}
                      />

                      <DataValue
                        label="MIME type available"
                        value={summary.knownMime}
                      />

                      <DataValue
                        label="Missing MIME type"
                        value={
                          summary.total -
                          summary.knownMime
                        }
                      />
                    </div>
                  </section>

                  <section>
                    <SectionHeader
                      title="Media resource hosts"
                      description="Most frequently represented hostnames in the currently loaded dataset."
                    />

                    {hostSummary.length === 0 ? (
                      <EmptyState
                        title="No host observations"
                        description="No media resource hostnames are available."
                        icon={<Globe size={22} />}
                      />
                    ) : (
                      <div className="space-y-3">
                        {hostSummary.map(
                          ([host, count]) => {
                            const percentage =
                              summary.total > 0
                                ? (
                                    count /
                                    summary.total
                                  ) * 100
                                : 0;

                            return (
                              <div key={host}>
                                <div className="mb-2 flex items-center justify-between gap-3">
                                  <span className="break-all text-xs font-medium text-slate-700">
                                    {host}
                                  </span>

                                  <span className="shrink-0 text-[10px] tabular-nums text-slate-500">
                                    {count}
                                    {' · '}
                                    {percentage.toFixed(1)}%
                                  </span>
                                </div>

                                <div className="h-2 overflow-hidden rounded-full bg-slate-100">
                                  <div
                                    className="h-full rounded-full bg-blue-500"
                                    style={{
                                      width: `${percentage}%`,
                                    }}
                                  />
                                </div>
                              </div>
                            );
                          },
                        )}
                      </div>
                    )}
                  </section>

                  <section className="rounded-xl border border-blue-100 bg-blue-50/40 p-4">
                    <div className="flex items-start gap-3">
                      <Info
                        size={16}
                        className="mt-0.5 shrink-0 text-blue-700"
                      />

                      <div>
                        <h3 className="text-xs font-semibold text-blue-900">
                          Media inspection limitations
                        </h3>

                        <p className="mt-1 text-[11px] leading-5 text-blue-800">
                          Resource duration is the
                          recorded resource timing
                          duration, when supplied.
                          It is not necessarily the
                          playback duration of a
                          video or audio file.
                          Resource records also do
                          not establish whether a
                          media player is visible or
                          playable.
                        </p>
                      </div>
                    </div>
                  </section>
                </>
              )}

              {/* MEDIA RESOURCES */}

              {activeTab === 'resources' && (
                <section>
                  <SectionHeader
                    title="Individual media resources"
                    description="Inspect each unique resource record returned by the backend."
                  />

                  {resourcesQuery.isLoading ? (
                    <LoadingState message="Loading media resources..." />
                  ) : resourcesQuery.isError ? (
                    <ErrorState
                      error={resourcesQuery.error}
                      onRetry={() => {
                        void resourcesQuery.refetch();
                      }}
                    />
                  ) : visibleResources.length === 0 ? (
                    <EmptyState
                      title="No matching media resources"
                      description="No video, audio or other media resources match the current filters."
                    />
                  ) : (
                    <div className="space-y-3">
                      {visibleResources.map(
                        (resource) => (
                          <ResourceCard
                            key={getResourceId(resource)}
                            resource={resource}
                            onSelect={selectResource}
                          />
                        ),
                      )}
                    </div>
                  )}
                </section>
              )}

              {/* PAGE RELATIONSHIPS */}

              {activeTab === 'relationships' && (
                <section>
                  <SectionHeader
                    title="Page and media relationships"
                    description="Inspect which resources are associated with a selected audited page."
                  />

                  {pagesQuery.isLoading ? (
                    <LoadingState message="Loading audited pages..." />
                  ) : pagesQuery.isError ? (
                    <ErrorState
                      error={pagesQuery.error}
                      onRetry={() => {
                        void pagesQuery.refetch();
                      }}
                    />
                  ) : (
                    <>
                      <label
                        htmlFor="media-page-select"
                        className="mb-2 block text-xs font-semibold text-slate-700"
                      >
                        Select audited page
                      </label>

                      <select
                        id="media-page-select"
                        value={selectedPageId}
                        onChange={(event) =>
                          setSelectedPageId(
                            event.target.value,
                          )
                        }
                        className="h-10 w-full rounded-lg border border-slate-200 bg-white px-3 text-xs text-slate-700"
                      >
                        <option value="">
                          Select a page
                        </option>

                        {pages.map((page) => (
                          <option
                            key={page.page_id}
                            value={page.page_id}
                          >
                            {page.title
                              ? `${page.title} — ${getPageUrl(page)}`
                              : getPageUrl(page)}
                          </option>
                        ))}
                      </select>

                      {selectedPageId && (
                        <div className="mt-5">
                          {pageResourcesQuery.isLoading ? (
                            <LoadingState message="Loading page resource relationships..." />
                          ) : pageResourcesQuery.isError ? (
                            <ErrorState
                              error={pageResourcesQuery.error}
                              onRetry={() => {
                                void pageResourcesQuery.refetch();
                              }}
                            />
                          ) : (
                            <>
                              <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
                                <h3 className="text-xs font-semibold text-slate-800">
                                  Recorded page-resource relationships
                                </h3>

                                <span className="rounded-full bg-blue-50 px-3 py-1 text-[10px] font-semibold text-blue-700">
                                  {formatNumber(
                                    pageResourcesQuery.data?.total ?? 0,
                                  )} relationships
                                </span>
                              </div>

                              {!pageResourcesQuery.data?.items?.length ? (
                                <EmptyState
                                  title="No resource relationships"
                                  description="The selected page has no persisted resource relationships."
                                />
                              ) : (
                                <div className="space-y-2">
                                  {pageResourcesQuery.data.items.map(
                                    (item, index) => {
                                      const url =
                                        getText(item.resource_url) ??
                                        getText(item.url) ??
                                        getText(item.normalized_url) ??
                                        'URL unavailable';

                                      return (
                                        <article
                                          key={
                                            getText(item.relationship_id) ??
                                            `${url}-${index}`
                                          }
                                          className="rounded-lg border border-slate-200 p-3"
                                        >
                                          <p className="break-all text-xs font-semibold text-slate-800">
                                            {url}
                                          </p>

                                          <div className="mt-2 flex flex-wrap gap-3 text-[10px] text-slate-500">
                                            <span>
                                              Type:{' '}
                                              {getText(item.resource_type) ??
                                                'Unavailable'}
                                            </span>

                                            <span>
                                              Relation:{' '}
                                              {getText(item.relation_type) ??
                                                'Unavailable'}
                                            </span>

                                            <span>
                                              Occurrences:{' '}
                                              {getText(item.occurrence_count) ??
                                                'Unavailable'}
                                            </span>
                                          </div>

                                          {getText(item.resource_id) && (
                                            <button
                                              type="button"
                                              onClick={() => {
                                                const matching =
                                                  allMatchingResources.find(
                                                    (resource) =>
                                                      resource.resource_id ===
                                                      item.resource_id,
                                                  );

                                                if (matching) {
                                                  selectResource(matching);
                                                }
                                              }}
                                              className="mt-3 text-[10px] font-semibold text-blue-700 hover:underline"
                                            >
                                              Inspect if present in media results
                                            </button>
                                          )}
                                        </article>
                                      );
                                    },
                                  )}
                                </div>
                              )}
                            </>
                          )}
                        </div>
                      )}

                      {!selectedPageId && (
                        <div className="mt-5">
                          <EmptyState
                            title="Select a page"
                            description="Choose an audited page to inspect its persisted resource relationships."
                            icon={<Network size={22} />}
                          />
                        </div>
                      )}
                    </>
                  )}
                </section>
              )}

              {/* RESOURCE EVIDENCE */}

              {activeTab === 'evidence' && (
                <section className="space-y-5">
                  {!selectedResource ? (
                    <EmptyState
                      title="No resource selected"
                      description="Select Inspect on a media resource to view its complete evidence."
                      icon={<FileSearch size={22} />}
                    />
                  ) : (
                    <>
                      <div className="flex flex-wrap items-start justify-between gap-3">
                        <div className="min-w-0">
                          <p className="text-[10px] font-semibold uppercase tracking-wide text-blue-600">
                            Selected media resource
                          </p>

                          <h3 className="mt-2 break-all text-xs font-semibold leading-5 text-slate-800">
                            {getResourceUrl(selectedResource)}
                          </h3>

                          <p className="mt-1 break-all text-[10px] text-slate-400">
                            {selectedResource.resource_id}
                          </p>
                        </div>

                        <button
                          type="button"
                          onClick={() =>
                            setSelectedResource(null)
                          }
                          className="flex h-8 w-8 shrink-0 items-center justify-center rounded-md border border-slate-200 text-slate-500 hover:bg-slate-50"
                          aria-label="Clear selected resource"
                        >
                          <X size={15} />
                        </button>
                      </div>

                      {resourceDetailQuery.isLoading ? (
                        <LoadingState message="Loading resource details..." />
                      ) : resourceDetailQuery.isError ? (
                        <ErrorState
                          error={resourceDetailQuery.error}
                          onRetry={() => {
                            void resourceDetailQuery.refetch();
                          }}
                        />
                      ) : (
                        <>
                          <section>
                            <SectionHeader
                              title="Resource metadata"
                            />

                            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 xl:grid-cols-3">
                              <DataValue
                                label="Resource ID"
                                value={selectedResource.resource_id}
                              />

                              <DataValue
                                label="Resource URL"
                                value={getResourceUrl(selectedResource)}
                              />

                              <DataValue
                                label="Normalized URL"
                                value={selectedResource.normalized_url}
                              />

                              <DataValue
                                label="Hostname"
                                value={getHostname(selectedResource)}
                              />

                              <DataValue
                                label="Resource type"
                                value={selectedResource.resource_type}
                              />

                              <DataValue
                                label="MIME type"
                                value={selectedResource.mime_type}
                              />

                              <DataValue
                                label="HTTP status"
                                value={selectedResource.http_status}
                              />

                              <DataValue
                                label="File size"
                                value={formatBytes(
                                  selectedResource.size_bytes,
                                )}
                              />

                              <DataValue
                                label="Resource duration"
                                value={formatDuration(
                                  selectedResource.duration_ms,
                                )}
                              />

                              <DataValue
                                label="Third party"
                                value={isThirdParty(selectedResource)}
                              />

                              <DataValue
                                label="First discovered"
                                value={formatDate(
                                  selectedResource.first_seen_at,
                                )}
                              />

                              <DataValue
                                label="Created at"
                                value={formatDate(
                                  selectedResource.created_at,
                                )}
                              />
                            </div>
                          </section>

                          <section>
                            <SectionHeader
                              title="Referencing pages"
                              description="Pages returned by the resource-to-pages relationship endpoint."
                            />

                            {resourcePagesQuery.isLoading ? (
                              <LoadingState message="Loading referencing pages..." />
                            ) : resourcePagesQuery.isError ? (
                              <ErrorState
                                error={resourcePagesQuery.error}
                                onRetry={() => {
                                  void resourcePagesQuery.refetch();
                                }}
                              />
                            ) : !resourcePagesQuery.data?.items?.length ? (
                              <EmptyState
                                title="No referencing pages returned"
                                description="The backend did not return page-resource relationship records for this resource."
                              />
                            ) : (
                              <div className="space-y-2">
                                {resourcePagesQuery.data.items.map(
                                  (item, index) => (
                                    <article
                                      key={
                                        getText(item.page_id) ??
                                        `page-${index}`
                                      }
                                      className="rounded-lg border border-slate-200 p-3"
                                    >
                                      <p className="break-all text-xs font-semibold text-slate-800">
                                        {getText(item.requested_url) ??
                                          getText(item.normalized_url) ??
                                          getText(item.url) ??
                                          'Page URL unavailable'}
                                      </p>

                                      <p className="mt-2 text-[10px] text-slate-500">
                                        Page ID:{' '}
                                        {getText(item.page_id) ??
                                          'Unavailable'}
                                      </p>

                                      <p className="mt-1 text-[10px] text-slate-500">
                                        Relationship type:{' '}
                                        {getText(item.relation_type) ??
                                          'Unavailable'}
                                      </p>
                                    </article>
                                  ),
                                )}
                              </div>
                            )}
                          </section>

                          <section>
                            <SectionHeader
                              title="Individual resource occurrences"
                              description="This optional endpoint depends on the resource_occurrences database table."
                            />

                            {occurrencesQuery.isLoading ? (
                              <LoadingState message="Checking resource occurrence availability..." />
                            ) : occurrencesQuery.isError ? (
                              <div className="rounded-lg border border-amber-200 bg-amber-50 p-4">
                                <div className="flex items-start gap-3">
                                  <Info
                                    size={16}
                                    className="mt-0.5 shrink-0 text-amber-700"
                                  />

                                  <div>
                                    <p className="text-xs font-semibold text-amber-900">
                                      Individual occurrences unavailable
                                    </p>

                                    <p className="mt-1 text-[11px] leading-5 text-amber-800">
                                      The optional occurrence
                                      dataset may not exist in
                                      the current database
                                      schema. The unique
                                      resource record and
                                      page relationships
                                      remain available.
                                    </p>
                                  </div>
                                </div>
                              </div>
                            ) : (
                              <div className="rounded-lg border border-green-200 bg-green-50 p-4">
                                <p className="text-xs font-semibold text-green-800">
                                  Occurrence records available
                                </p>

                                <p className="mt-1 text-[11px] text-green-700">
                                  {formatNumber(
                                    occurrencesQuery.data?.total ?? 0,
                                  )}{' '}
                                  individual observations returned.
                                </p>

                                <pre className="mt-3 max-h-72 overflow-auto whitespace-pre-wrap break-all rounded-lg bg-slate-950 p-3 font-mono text-[10px] leading-5 text-slate-100">
                                  {safeJson(
                                    occurrencesQuery.data,
                                  )}
                                </pre>
                              </div>
                            )}
                          </section>

                          <section>
                            <SectionHeader
                              title="Complete resource API evidence"
                            />

                            <pre className="max-h-[600px] overflow-auto whitespace-pre-wrap break-all rounded-lg bg-slate-950 p-4 font-mono text-[10px] leading-5 text-slate-100">
                              {safeJson(
                                resourceDetailQuery.data,
                              )}
                            </pre>
                          </section>

                          <section>
                            <SectionHeader
                              title="Stored resource metadata"
                              description="Additional extraction metadata from the resource payload when available."
                            />

                            <pre className="max-h-96 overflow-auto whitespace-pre-wrap break-all rounded-lg bg-slate-950 p-4 font-mono text-[10px] leading-5 text-slate-100">
                              {safeJson(
                                getPayload(selectedResource),
                              )}
                            </pre>
                          </section>
                        </>
                      )}
                    </>
                  )}
                </section>
              )}
            </div>

            {/* PAGINATION */}

            {activeTab === 'resources' &&
              !resourcesQuery.isError && (
                <Pagination
                  total={totalMatching}
                  limit={limit}
                  offset={offset}
                  onOffsetChange={setOffset}
                  onLimitChange={handleLimitChange}
                />
              )}
          </section>
        </>
      )}

      {/* FOOTER */}

      <footer className="flex flex-wrap items-center justify-between gap-3 border-t border-slate-200 pt-4">
        <div className="flex items-center gap-2 text-[10px] text-slate-400">
          <MonitorPlay size={13} />

          Media · Video · Audio · Resource relationships
        </div>

        <span className="text-[10px] text-slate-400">
          SEO Auditor · Media
        </span>
      </footer>
    </main>
  );
}

export default MediaPage;
