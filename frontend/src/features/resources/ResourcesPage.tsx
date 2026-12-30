
/**
 * SEO Auditor - Resources Dashboard
 *
 * File: frontend/src/features/resources/ResourcesPage.tsx
 * Phase 9 - Dashboard feature pages.
 *
 * Uses the existing FastAPI resource contract:
 * GET /audits/{audit_id}/resources
 * GET /audits/{audit_id}/resources/{resource_id}
 * GET /audits/{audit_id}/resources/{resource_id}/pages
 * GET /audits/{audit_id}/resources/{resource_id}/occurrences (optional)
 * GET /audits/{audit_id}/pages/{page_id}/resources
 *
 * Resource-list filters, sorting and pagination are server-side.
 * Resource metadata is read from canonical columns and the merged payload.
 */

import { useMemo, useState } from 'react';
import type { ReactNode } from 'react';
import { useQuery } from '@tanstack/react-query';
import {
  Activity,
  AlertCircle,
  ChevronLeft,
  ChevronRight,
  CircleHelp,
  Clock3,
  Code2,
  Database,
  ExternalLink,
  File,
  FileText,
  FileVideo,
  Filter,
  HardDrive,
  Image as ImageIcon,
  Layers3,
  LoaderCircle,
  Network,
  RefreshCw,
  Search,
  Server,
  X,
} from 'lucide-react';

import { apiRequest, auditApi, pageApi } from '../../lib/api-client';

// -----------------------------------------------------------------------------
// Constants and API contracts
// -----------------------------------------------------------------------------

const QUERY_ROOT = ['resources-dashboard'] as const;
const PAGE_SIZES = [25, 50, 100] as const;
const DEFAULT_PAGE_SIZE = 50;

const RESOURCE_TYPES = [
  { value: 'document', label: 'Documents' },
  { value: 'script', label: 'JavaScript' },
  { value: 'stylesheet', label: 'Stylesheets' },
  { value: 'image', label: 'Images' },
  { value: 'font', label: 'Fonts' },
  { value: 'media', label: 'Audio / video / media' },
  { value: 'fetch', label: 'Fetch' },
  { value: 'xhr', label: 'XHR' },
  { value: 'websocket', label: 'WebSocket' },
  { value: 'eventsource', label: 'EventSource' },
  { value: 'manifest', label: 'Manifests' },
  { value: 'other', label: 'Other' },
  { value: 'connection', label: 'Connections' },
  { value: 'unknown', label: 'Unknown' },
] as const;

const SORT_FIELDS = [
  { value: 'url', label: 'Resource URL' },
  { value: 'host', label: 'Hostname' },
  { value: 'resource_type', label: 'Resource type' },
  { value: 'mime_type', label: 'MIME type' },
  { value: 'http_status', label: 'HTTP status' },
  { value: 'size_bytes', label: 'File size' },
  { value: 'duration_ms', label: 'Duration' },
  { value: 'is_third_party', label: 'Third-party status' },
  { value: 'first_seen_at', label: 'First discovered' },
  { value: 'created_at', label: 'Record created' },
] as const;

interface AuditRecord {
  audit_id: string;
  target?: string | null;
  normalized_site?: string | null;
  status?: string | null;
  created_at?: string | null;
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

interface ResourceRecord {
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
  payload?: Record<string, unknown> | null;
  [key: string]: unknown;
}

interface ResourceListResponse extends PageResponse<ResourceRecord> {
  audit_id: string;
  filters?: Record<string, unknown>;
  sorting?: { sort_by?: string; sort_order?: string };
}

interface ResourceDetailResponse {
  audit_id: string;
  resource: ResourceRecord;
  relationship_count: number;
}

interface ResourcePageRelationship {
  relationship_id: string;
  page_id: string;
  resource_id: string;
  relation_type?: string | null;
  occurrence_count?: number | null;
  relationship_created_at?: string | null;
  page_url?: string | null;
}

interface ResourcePagesResponse extends PageResponse<ResourcePageRelationship> {
  audit_id: string;
  resource: ResourceRecord;
}

interface PageResourceRelationship {
  relationship_id: string;
  page_id: string;
  resource_id: string;
  relation_type?: string | null;
  occurrence_count?: number | null;
  relationship_created_at?: string | null;
  resource_url?: string | null;
  normalized_url?: string | null;
  host?: string | null;
  resource_type?: string | null;
  mime_type?: string | null;
  http_status?: number | null;
  size_bytes?: number | null;
  is_third_party?: boolean | number | null;
  resource_payload?: Record<string, unknown> | null;
}

interface PageResourcesResponse extends PageResponse<PageResourceRelationship> {
  audit_id: string;
  page_id: string;
}

interface OccurrencesResponse extends PageResponse<Record<string, unknown>> {
  audit_id?: string;
  resource_id?: string;
}

type ResourceTab = 'list' | 'page' | 'detail';
type PartyFilter = 'all' | 'first' | 'third';

// -----------------------------------------------------------------------------
// Helpers
// -----------------------------------------------------------------------------

function textValue(value: unknown): string | null {
  if (typeof value === 'string' && value.trim()) return value.trim();
  if (typeof value === 'number' || typeof value === 'boolean') return String(value);
  return null;
}

function numberValue(value: unknown): number | null {
  return typeof value === 'number' && Number.isFinite(value) ? value : null;
}

function formatNumber(value: number | null | undefined): string {
  if (typeof value !== 'number' || !Number.isFinite(value)) return '—';
  return new Intl.NumberFormat().format(value);
}

function formatBytes(value: unknown): string {
  const bytes = numberValue(value);
  if (bytes === null || bytes < 0) return 'Not recorded';
  if (bytes === 0) return '0 B';

  const units = ['B', 'KB', 'MB', 'GB', 'TB'];
  const unitIndex = Math.min(
    Math.floor(Math.log(bytes) / Math.log(1024)),
    units.length - 1,
  );

  const amount = bytes / 1024 ** unitIndex;

  return `${amount.toFixed(unitIndex === 0 ? 0 : 2)} ${units[unitIndex]}`;
}

function formatDuration(value: unknown): string {
  const milliseconds = numberValue(value);

  if (milliseconds === null || milliseconds < 0) {
    return 'Not recorded';
  }

  return milliseconds < 1000
    ? `${milliseconds.toFixed(1)} ms`
    : `${(milliseconds / 1000).toFixed(2)} s`;
}

function formatDate(value: unknown): string {
  const raw = textValue(value);

  if (!raw) return 'Not recorded';

  const date = new Date(raw);

  return Number.isNaN(date.getTime())
    ? raw
    : date.toLocaleString();
}

function hostnameOf(resource: ResourceRecord): string {
  const host = textValue(resource.host);

  if (host) return host;

  const url =
    textValue(resource.url) ??
    textValue(resource.normalized_url);

  if (!url) return 'Unknown host';

  try {
    return new URL(url).hostname;
  } catch {
    return 'Unknown host';
  }
}

function urlOf(resource: ResourceRecord): string {
  return (
    textValue(resource.url) ??
    textValue(resource.normalized_url) ??
    'URL unavailable'
  );
}

function partyOf(value: unknown): boolean | null {
  if (typeof value === 'boolean') return value;
  if (value === 1) return true;
  if (value === 0) return false;
  return null;
}

function titleOfAudit(audit: AuditRecord): string {
  return (
    textValue(audit.target) ??
    textValue(audit.normalized_site) ??
    audit.audit_id
  );
}

function titleOfPage(page: PageRecord): string {
  return (
    textValue(page.title) ??
    textValue(page.final_url) ??
    textValue(page.normalized_url) ??
    page.requested_url ??
    page.page_id
  );
}

function displayPageUrl(page: PageRecord): string {
  return (
    textValue(page.final_url) ??
    textValue(page.normalized_url) ??
    textValue(page.requested_url) ??
    'URL unavailable'
  );
}

function typeLabel(value: unknown): string {
  const raw = textValue(value);

  if (!raw) return 'Unknown';

  return raw
    .replace(/[_-]/g, ' ')
    .replace(/\b\w/g, (char) => char.toUpperCase());
}

function typeIcon(type: unknown): ReactNode {
  const value = textValue(type)?.toLowerCase();
  const iconProps = { size: 16 };

  switch (value) {
    case 'image':
      return <ImageIcon {...iconProps} />;

    case 'script':
      return <Code2 {...iconProps} />;

    case 'stylesheet':
      return <Layers3 {...iconProps} />;

    case 'font':
      return <FileText {...iconProps} />;

    case 'media':
      return <FileVideo {...iconProps} />;

    case 'document':
      return <File {...iconProps} />;

    case 'fetch':
    case 'xhr':
      return <Activity {...iconProps} />;

    case 'websocket':
    case 'eventsource':
    case 'connection':
      return <Network {...iconProps} />;

    default:
      return <Database {...iconProps} />;
  }
}

function errorMessage(error: unknown): string {
  return error instanceof Error
    ? error.message
    : 'An unexpected API error occurred.';
}

function statusClass(status: unknown): string {
  const code = numberValue(status);

  if (code === null) return 'bg-slate-100 text-slate-600';

  if (code >= 200 && code < 300) {
    return 'bg-emerald-50 text-emerald-700';
  }

  if (code >= 300 && code < 400) {
    return 'bg-amber-50 text-amber-700';
  }

  if (code >= 400) {
    return 'bg-red-50 text-red-700';
  }

  return 'bg-slate-100 text-slate-600';
}

function payloadOf(resource: ResourceRecord): Record<string, unknown> {
  // The API merges payload_json keys into the top-level resource record.
  // Preserve a nested payload if a future API version returns one;
  // otherwise expose non-canonical fields as additional extractor metadata.

  const payload = resource.payload;

  if (
    payload &&
    typeof payload === 'object' &&
    !Array.isArray(payload)
  ) {
    return payload;
  }

  const canonical = new Set([
    'resource_id',
    'audit_id',
    'url',
    'normalized_url',
    'host',
    'resource_type',
    'mime_type',
    'http_status',
    'size_bytes',
    'duration_ms',
    'is_third_party',
    'discovered_from_page_id',
    'first_seen_at',
    'created_at',
    'payload',
  ]);

  return Object.fromEntries(
    Object.entries(resource).filter(
      ([key]) => !canonical.has(key),
    ),
  );
}

function prettyJson(value: unknown): string {
  try {
    return JSON.stringify(value, null, 2);
  } catch {
    return String(value);
  }
}

// -----------------------------------------------------------------------------
// Small reusable UI components
// -----------------------------------------------------------------------------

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

function PanelHeading({
  title,
  description,
  action,
}: {
  title: string;
  description?: string;
  action?: ReactNode;
}) {
  return (
    <div className="flex flex-wrap items-start justify-between gap-3 border-b border-slate-100 px-4 py-4 sm:px-5">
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

function Metric({
  label,
  value,
  detail,
  icon,
}: {
  label: string;
  value: string;
  detail: string;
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

        <span className="flex h-9 w-9 shrink-0 items-center justify-center rounded-lg bg-blue-50 text-blue-600">
          {icon}
        </span>
      </div>

      <p className="mt-2 text-[11px] leading-5 text-slate-500">
        {detail}
      </p>
    </div>
  );
}

function EmptyState({
  title,
  description,
  icon = <CircleHelp size={22} />,
}: {
  title: string;
  description: string;
  icon?: ReactNode;
}) {
  return (
    <div className="flex min-h-40 flex-col items-center justify-center px-6 py-10 text-center">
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

function Loading({
  label = 'Loading data...',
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
            Unable to load resource data
          </p>

          <p className="mt-1 break-words text-xs leading-5 text-red-700">
            {errorMessage(error)}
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

function StatusBadge({
  status,
}: {
  status: unknown;
}) {
  const label = numberValue(status);

  return (
    <span
      className={`inline-flex rounded-full px-2 py-1 text-[10px] font-semibold ${statusClass(status)}`}
    >
      {label === null ? 'Not observed' : label}
    </span>
  );
}

function ResourceTypeBadge({
  value,
}: {
  value: unknown;
}) {
  return (
    <span className="inline-flex items-center gap-1.5 rounded-full bg-slate-100 px-2.5 py-1 text-[10px] font-semibold text-slate-700">
      {typeIcon(value)}
      {typeLabel(value)}
    </span>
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
  const pages = Math.max(1, Math.ceil(total / limit));
  const current = Math.floor(offset / limit) + 1;
  const first = total === 0 ? 0 : offset + 1;
  const last = Math.min(offset + limit, total);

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
          </strong>{' '}
          resources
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
          Page {current} of {pages}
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

// -----------------------------------------------------------------------------
// Main page
// -----------------------------------------------------------------------------

export function ResourcesPage() {
  const [auditId, setAuditId] = useState('');
  const [searchInput, setSearchInput] = useState('');
  const [search, setSearch] = useState('');
  const [resourceType, setResourceType] = useState('');
  const [status, setStatus] = useState('');
  const [host, setHost] = useState('');
  const [party, setParty] = useState<PartyFilter>('all');
  const [sortBy, setSortBy] = useState('url');
  const [sortOrder, setSortOrder] = useState<'asc' | 'desc'>('asc');
  const [limit, setLimit] = useState(DEFAULT_PAGE_SIZE);
  const [offset, setOffset] = useState(0);
  const [tab, setTab] = useState<ResourceTab>('list');
  const [selectedResourceId, setSelectedResourceId] = useState('');
  const [selectedPageId, setSelectedPageId] = useState('');

  // ---------------------------------------------------------------------------
  // Audits
  // ---------------------------------------------------------------------------

  const auditsQuery = useQuery({
    queryKey: [...QUERY_ROOT, 'audits'],
    queryFn: ({ signal }) =>
      auditApi.list<PageResponse<AuditRecord>>(
        { limit: 1000, offset: 0 },
        signal,
      ),
    staleTime: 30_000,
  });

  const audits = auditsQuery.data?.items ?? [];

  const activeAuditId =
    auditId && audits.some((item) => item.audit_id === auditId)
      ? auditId
      : audits[0]?.audit_id ?? '';

  const activeAudit = audits.find(
    (item) => item.audit_id === activeAuditId,
  );

  // ---------------------------------------------------------------------------
  // Audited pages
  // ---------------------------------------------------------------------------

  const pagesQuery = useQuery({
    queryKey: [...QUERY_ROOT, activeAuditId, 'pages'],
    queryFn: ({ signal }) =>
      pageApi.list<PageResponse<PageRecord>>(
        activeAuditId,
        { limit: 1000, offset: 0 },
        signal,
      ),
    enabled: Boolean(activeAuditId),
    staleTime: 30_000,
  });

  const pages = pagesQuery.data?.items ?? [];

  // ---------------------------------------------------------------------------
  // Server-side resource listing
  // ---------------------------------------------------------------------------

  const resourcesQuery = useQuery({
    queryKey: [
      ...QUERY_ROOT,
      activeAuditId,
      'list',
      search,
      resourceType,
      status,
      host.trim(),
      party,
      sortBy,
      sortOrder,
      limit,
      offset,
    ],

    queryFn: ({ signal }) =>
      apiRequest<ResourceListResponse>(
        `/audits/${encodeURIComponent(activeAuditId)}/resources`,
        {
          method: 'GET',

          query: {
            search: search || undefined,
            resource_type: resourceType || undefined,
            http_status: status ? Number(status) : undefined,
            host: host.trim() || undefined,

            third_party:
              party === 'all'
                ? undefined
                : party === 'third',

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

  const resourceItems = resourcesQuery.data?.items ?? [];
  const resourceTotal = resourcesQuery.data?.total ?? 0;

  // ---------------------------------------------------------------------------
  // Individual resource detail
  // ---------------------------------------------------------------------------

  const detailQuery = useQuery({
    queryKey: [
      ...QUERY_ROOT,
      activeAuditId,
      'detail',
      selectedResourceId,
    ],

    queryFn: ({ signal }) =>
      apiRequest<ResourceDetailResponse>(
        `/audits/${encodeURIComponent(activeAuditId)}/resources/${encodeURIComponent(selectedResourceId)}`,
        {
          method: 'GET',
          signal,
        },
      ),

    enabled: Boolean(activeAuditId && selectedResourceId),
    staleTime: 30_000,
  });

  // ---------------------------------------------------------------------------
  // Pages referencing the selected resource
  // ---------------------------------------------------------------------------

  const resourcePagesQuery = useQuery({
    queryKey: [
      ...QUERY_ROOT,
      activeAuditId,
      'resource-pages',
      selectedResourceId,
    ],

    queryFn: ({ signal }) =>
      apiRequest<ResourcePagesResponse>(
        `/audits/${encodeURIComponent(activeAuditId)}/resources/${encodeURIComponent(selectedResourceId)}/pages`,
        {
          method: 'GET',
          query: {
            limit: 100,
            offset: 0,
          },
          signal,
        },
      ),

    enabled: Boolean(activeAuditId && selectedResourceId),
    staleTime: 30_000,
  });

  // ---------------------------------------------------------------------------
  // Optional resource occurrence records
  // ---------------------------------------------------------------------------

  const occurrencesQuery = useQuery({
    queryKey: [
      ...QUERY_ROOT,
      activeAuditId,
      'occurrences',
      selectedResourceId,
    ],

    queryFn: ({ signal }) =>
      apiRequest<OccurrencesResponse>(
        `/audits/${encodeURIComponent(activeAuditId)}/resources/${encodeURIComponent(selectedResourceId)}/occurrences`,
        {
          method: 'GET',
          query: {
            limit: 100,
            offset: 0,
          },
          signal,
        },
      ),

    enabled: Boolean(activeAuditId && selectedResourceId),
    retry: false,
    staleTime: 30_000,
  });

  // ---------------------------------------------------------------------------
  // Resources belonging to a selected page
  // ---------------------------------------------------------------------------

  const pageResourcesQuery = useQuery({
    queryKey: [
      ...QUERY_ROOT,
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
            limit: 100,
            offset: 0,
          },
          signal,
        },
      ),

    enabled: Boolean(activeAuditId && selectedPageId),
    staleTime: 20_000,
  });

  // ---------------------------------------------------------------------------
  // Current page metrics
  //
  // These describe the currently loaded result page, not the entire audit.
  // The complete matching total comes from the server response.
  // ---------------------------------------------------------------------------

  const pageMetrics = useMemo(() => {
    const byType = new Map<string, number>();

    let knownBytes = 0;
    let knownBytesCount = 0;
    let thirdPartyCount = 0;
    let firstPartyCount = 0;
    let unknownPartyCount = 0;
    let statusErrors = 0;
    let statusUnknown = 0;

    for (const item of resourceItems) {
      const type =
        textValue(item.resource_type) ?? 'unknown';

      byType.set(
        type,
        (byType.get(type) ?? 0) + 1,
      );

      const bytes = numberValue(item.size_bytes);

      if (bytes !== null) {
        knownBytes += bytes;
        knownBytesCount += 1;
      }

      const isThird = partyOf(item.is_third_party);

      if (isThird === true) {
        thirdPartyCount += 1;
      } else if (isThird === false) {
        firstPartyCount += 1;
      } else {
        unknownPartyCount += 1;
      }

      const code = numberValue(item.http_status);

      if (code === null) {
        statusUnknown += 1;
      } else if (code >= 400) {
        statusErrors += 1;
      }
    }

    return {
      byType,
      knownBytes,
      knownBytesCount,
      thirdPartyCount,
      firstPartyCount,
      unknownPartyCount,
      statusErrors,
      statusUnknown,
    };
  }, [resourceItems]);

  const selectedResource = detailQuery.data?.resource;

  const selectedPage = pages.find(
    (page) => page.page_id === selectedPageId,
  );

  // ---------------------------------------------------------------------------
  // Event handlers
  // ---------------------------------------------------------------------------

  function resetPage() {
    setOffset(0);
  }

  function changeAudit(nextAuditId: string) {
    setAuditId(nextAuditId);

    setSearchInput('');
    setSearch('');
    setResourceType('');
    setStatus('');
    setHost('');
    setParty('all');

    setSortBy('url');
    setSortOrder('asc');
    setLimit(DEFAULT_PAGE_SIZE);
    setOffset(0);

    setSelectedResourceId('');
    setSelectedPageId('');
    setTab('list');
  }

  function applySearch() {
    setSearch(searchInput.trim());
    setOffset(0);
  }

  function clearFilters() {
    setSearchInput('');
    setSearch('');
    setResourceType('');
    setStatus('');
    setHost('');
    setParty('all');

    setSortBy('url');
    setSortOrder('asc');
    setOffset(0);
  }

  function openResource(resource: ResourceRecord) {
    setSelectedResourceId(resource.resource_id);
    setTab('detail');
  }

  function refresh() {
    void auditsQuery.refetch();

    if (activeAuditId) {
      void pagesQuery.refetch();
      void resourcesQuery.refetch();
    }

    if (selectedResourceId) {
      void detailQuery.refetch();
      void resourcePagesQuery.refetch();
      void occurrencesQuery.refetch();
    }

    if (selectedPageId) {
      void pageResourcesQuery.refetch();
    }
  }

  // ---------------------------------------------------------------------------
  // Initial loading and audit error states
  // ---------------------------------------------------------------------------

  if (auditsQuery.isLoading && !auditsQuery.data) {
    return (
      <main className="mx-auto max-w-[1600px] space-y-5 p-5 sm:p-7">
        <div className="h-8 w-56 animate-pulse rounded bg-slate-200" />
        <div className="h-32 animate-pulse rounded-xl bg-slate-100" />
        <div className="h-64 animate-pulse rounded-xl bg-slate-100" />
      </main>
    );
  }

  if (auditsQuery.isError && !auditsQuery.data) {
    return (
      <main className="mx-auto max-w-[1600px] p-5 sm:p-7">
        <h1 className="mb-5 text-2xl font-semibold text-slate-900">
          Resources
        </h1>

        <ErrorNotice
          error={auditsQuery.error}
          retry={() => void auditsQuery.refetch()}
        />
      </main>
    );
  }

  // ---------------------------------------------------------------------------
  // Dashboard
  // ---------------------------------------------------------------------------

  return (
    <main className="mx-auto w-full max-w-[1600px] space-y-5 p-5 sm:p-7">

      {/* Page header */}

      <header className="flex flex-col justify-between gap-4 sm:flex-row sm:items-start">
        <div className="flex items-center gap-3">
          <div className="flex h-11 w-11 items-center justify-center rounded-xl bg-blue-50 text-blue-600">
            <Database size={22} />
          </div>

          <div>
            <h1 className="text-2xl font-semibold tracking-tight text-slate-900">
              Resources
            </h1>

            <p className="mt-1 text-xs text-slate-500">
              Explore discovered website resources, technical metadata and page relationships.
            </p>
          </div>
        </div>

        <button
          type="button"
          onClick={refresh}
          disabled={auditsQuery.isFetching || resourcesQuery.isFetching}
          className="inline-flex h-9 items-center justify-center gap-2 rounded-lg border border-slate-200 bg-white px-3 text-xs font-semibold text-slate-600 hover:bg-slate-50 disabled:opacity-50"
        >
          <RefreshCw
            size={14}
            className={resourcesQuery.isFetching ? 'animate-spin' : ''}
          />
          Refresh
        </button>
      </header>

      {/* Audit selector */}

      <Panel className="p-4 sm:p-5">
        <div className="mb-3 flex items-center gap-2">
          <Server size={15} className="text-slate-500" />
          <h2 className="text-sm font-semibold text-slate-900">
            Selected audit
          </h2>
        </div>

        {audits.length === 0 ? (
          <EmptyState
            title="No saved audits"
            description="Run or import an audit before exploring its resources."
          />
        ) : (
          <>
            <label
              htmlFor="resources-audit"
              className="mb-2 block text-xs font-semibold text-slate-700"
            >
              Website audit
            </label>

            <select
              id="resources-audit"
              value={activeAuditId}
              onChange={(event) => changeAudit(event.target.value)}
              className="h-10 w-full rounded-lg border border-slate-200 bg-white px-3 text-xs text-slate-700 outline-none focus:border-blue-400 focus:ring-2 focus:ring-blue-100"
            >
              {audits.map((audit) => (
                <option key={audit.audit_id} value={audit.audit_id}>
                  {titleOfAudit(audit)} — {audit.audit_id}
                </option>
              ))}
            </select>

            {activeAudit && (
              <div className="mt-3 flex flex-wrap items-center justify-between gap-2 border-t border-slate-100 pt-3">
                <span className="break-all text-xs text-slate-600">
                  {titleOfAudit(activeAudit)}
                </span>

                <span className="rounded-full bg-slate-100 px-2.5 py-1 text-[10px] font-semibold text-slate-600">
                  {typeLabel(activeAudit.status)}
                </span>
              </div>
            )}
          </>
        )}
      </Panel>

      {!activeAuditId ? null : (
        <>
          {/* Data coverage notice */}

          <div className="rounded-lg border border-blue-200 bg-blue-50/60 p-4">
            <div className="flex items-start gap-3">
              <CircleHelp size={16} className="mt-0.5 shrink-0 text-blue-700" />

              <div>
                <p className="text-xs font-semibold text-blue-900">
                  Data coverage
                </p>

                <p className="mt-1 text-[11px] leading-5 text-blue-800">
                  The list is read from the saved resources table.
                  Filters and pagination are handled by the API.
                  Fields not present in the audit database or resource
                  payload are shown as not recorded rather than inferred.
                </p>
              </div>
            </div>
          </div>

          {/* Summary metrics */}

          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 xl:grid-cols-4">
            <Metric
              label="Matching resources"
              value={formatNumber(resourceTotal)}
              detail="Total matching the active server-side filters."
              icon={<Database size={18} />}
            />

            <Metric
              label="Resource types on page"
              value={formatNumber(pageMetrics.byType.size)}
              detail="Distinct resource types in the currently loaded page."
              icon={<Layers3 size={18} />}
            />

            <Metric
              label="Third-party on page"
              value={formatNumber(pageMetrics.thirdPartyCount)}
              detail="Records marked third-party on this page."
              icon={<ExternalLink size={18} />}
            />

            <Metric
              label="Known sizes on page"
              value={formatNumber(pageMetrics.knownBytesCount)}
              detail={`Combined recorded size: ${formatBytes(pageMetrics.knownBytes)}.`}
              icon={<HardDrive size={18} />}
            />
          </div>

          {/* Search and filters */}

          <Panel>
            <PanelHeading
              title="Find resources"
              description="Search URLs, hostnames and MIME types, then narrow the results using the saved resource fields."
            />

            <div className="grid grid-cols-1 gap-3 p-4 sm:grid-cols-2 xl:grid-cols-4">

              <label className="sm:col-span-2">
                <span className="mb-1.5 block text-[10px] font-semibold text-slate-500">
                  Search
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
                      onChange={(event) => setSearchInput(event.target.value)}
                      onKeyDown={(event) => {
                        if (event.key === 'Enter') applySearch();
                      }}
                      placeholder="URL, hostname, MIME type..."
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

              <label>
                <span className="mb-1.5 block text-[10px] font-semibold text-slate-500">
                  Resource type
                </span>

                <select
                  value={resourceType}
                  onChange={(event) => {
                    setResourceType(event.target.value);
                    resetPage();
                  }}
                  className="h-10 w-full rounded-lg border border-slate-200 bg-white px-3 text-xs"
                >
                  <option value="">All resource types</option>

                  {RESOURCE_TYPES.map((type) => (
                    <option key={type.value} value={type.value}>
                      {type.label}
                    </option>
                  ))}
                </select>
              </label>

              <label>
                <span className="mb-1.5 block text-[10px] font-semibold text-slate-500">
                  HTTP status
                </span>

                <select
                  value={status}
                  onChange={(event) => {
                    setStatus(event.target.value);
                    resetPage();
                  }}
                  className="h-10 w-full rounded-lg border border-slate-200 bg-white px-3 text-xs"
                >
                  <option value="">All statuses</option>

                  {[200, 201, 204, 206, 301, 302, 304, 400, 401, 403, 404, 429, 500, 502, 503].map(
                    (code) => (
                      <option key={code} value={code}>
                        {code}
                      </option>
                    ),
                  )}
                </select>
              </label>

              <label>
                <span className="mb-1.5 block text-[10px] font-semibold text-slate-500">
                  Hostname
                </span>

                <input
                  value={host}
                  onChange={(event) => {
                    setHost(event.target.value);
                    resetPage();
                  }}
                  onKeyDown={(event) => {
                    if (event.key === 'Enter') resetPage();
                  }}
                  maxLength={255}
                  placeholder="example.com"
                  className="h-10 w-full rounded-lg border border-slate-200 px-3 text-xs outline-none focus:border-blue-400"
                />
              </label>

              <label>
                <span className="mb-1.5 block text-[10px] font-semibold text-slate-500">
                  Resource origin
                </span>

                <select
                  value={party}
                  onChange={(event) => {
                    setParty(event.target.value as PartyFilter);
                    resetPage();
                  }}
                  className="h-10 w-full rounded-lg border border-slate-200 bg-white px-3 text-xs"
                >
                  <option value="all">All resources</option>
                  <option value="first">First-party</option>
                  <option value="third">Third-party</option>
                </select>
              </label>

              <label>
                <span className="mb-1.5 block text-[10px] font-semibold text-slate-500">
                  Sort by
                </span>

                <select
                  value={sortBy}
                  onChange={(event) => {
                    setSortBy(event.target.value);
                    resetPage();
                  }}
                  className="h-10 w-full rounded-lg border border-slate-200 bg-white px-3 text-xs"
                >
                  {SORT_FIELDS.map((field) => (
                    <option key={field.value} value={field.value}>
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
                    setSortOrder(event.target.value as 'asc' | 'desc');
                    resetPage();
                  }}
                  className="h-10 w-full rounded-lg border border-slate-200 bg-white px-3 text-xs"
                >
                  <option value="asc">Ascending</option>
                  <option value="desc">Descending</option>
                </select>
              </label>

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
              <span>{resourceTotal.toLocaleString()} matching records</span>

              {search && (
                <span className="rounded-full bg-blue-50 px-2 py-1 text-blue-700">
                  Search: {search}
                </span>
              )}

              {resourceType && (
                <span className="rounded-full bg-slate-100 px-2 py-1">
                  Type: {typeLabel(resourceType)}
                </span>
              )}
            </div>
          </Panel>

          {/* Resource explorer */}

          <Panel>
            <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-200 px-4 py-4 sm:px-5">
              <div>
                <h2 className="text-sm font-semibold text-slate-900">
                  Resource explorer
                </h2>

                <p className="mt-1 text-xs text-slate-500">
                  Select a resource to inspect its stored metadata and page references.
                </p>
              </div>

              <div className="flex flex-wrap gap-2">
                {([
                  ['list', 'All resources'],
                  ['page', 'By page'],
                  ['detail', 'Resource details'],
                ] as const).map(([value, label]) => (
                  <button
                    key={value}
                    type="button"
                    onClick={() => setTab(value)}
                    className={`rounded-lg px-3 py-2 text-[10px] font-semibold ${
                      tab === value
                        ? 'bg-blue-600 text-white'
                        : 'border border-slate-200 text-slate-600 hover:bg-slate-50'
                    }`}
                  >
                    {label}
                  </button>
                ))}
              </div>
            </div>

            {/* All resources */}

            {tab === 'list' && (
              <>
                {resourcesQuery.isLoading && !resourcesQuery.data ? (
                  <Loading label="Loading resources from the audit database..." />
                ) : resourcesQuery.isError ? (
                  <ErrorNotice
                    error={resourcesQuery.error}
                    retry={() => void resourcesQuery.refetch()}
                  />
                ) : resourceItems.length === 0 ? (
                  <EmptyState
                    title="No resources found"
                    description="No resource records match the current audit and filters. Clear the filters or select another audit."
                    icon={<Database size={22} />}
                  />
                ) : (
                  <>
                    <div className="divide-y divide-slate-100">
                      {resourceItems.map((resource) => {
                        const isThird = partyOf(resource.is_third_party);

                        return (
                          <article
                            key={resource.resource_id}
                            className="flex flex-col gap-3 px-4 py-4 hover:bg-slate-50/70 sm:flex-row sm:items-start sm:px-5"
                          >
                            <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-lg bg-slate-100 text-slate-600">
                              {typeIcon(resource.resource_type)}
                            </div>

                            <div className="min-w-0 flex-1">
                              <div className="flex flex-wrap items-center gap-2">
                                <ResourceTypeBadge value={resource.resource_type} />
                                <StatusBadge status={resource.http_status} />

                                {isThird !== null && (
                                  <span
                                    className={`rounded-full px-2 py-1 text-[10px] font-semibold ${
                                      isThird
                                        ? 'bg-amber-50 text-amber-700'
                                        : 'bg-emerald-50 text-emerald-700'
                                    }`}
                                  >
                                    {isThird ? 'Third-party' : 'First-party'}
                                  </span>
                                )}
                              </div>

                              <p className="mt-2 break-all text-xs font-semibold leading-5 text-slate-800">
                                {urlOf(resource)}
                              </p>

                              <div className="mt-1 flex flex-wrap gap-x-4 gap-y-1 text-[10px] text-slate-500">
                                <span>Host: {hostnameOf(resource)}</span>
                                <span>
                                  MIME: {textValue(resource.mime_type) ?? 'Not recorded'}
                                </span>
                                <span>Size: {formatBytes(resource.size_bytes)}</span>
                                <span>
                                  Duration: {formatDuration(resource.duration_ms)}
                                </span>
                              </div>

                              <div className="mt-2 flex flex-wrap gap-x-4 gap-y-1 text-[10px] text-slate-400">
                                <span>ID: {resource.resource_id}</span>
                                <span>
                                  First seen: {formatDate(resource.first_seen_at)}
                                </span>
                                <span>
                                  Created: {formatDate(resource.created_at)}
                                </span>
                              </div>
                            </div>

                            <button
                              type="button"
                              onClick={() => openResource(resource)}
                              className="inline-flex h-8 shrink-0 items-center justify-center gap-2 rounded-lg border border-slate-200 px-3 text-[10px] font-semibold text-blue-700 hover:bg-blue-50"
                            >
                              <FileText size={13} />
                              Inspect
                            </button>
                          </article>
                        );
                      })}
                    </div>

                    <Pagination
                      total={resourceTotal}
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

            {/* Resources by page */}

            {tab === 'page' && (
              <div className="p-4 sm:p-5">
                <div className="mb-4">
                  <h3 className="text-xs font-semibold text-slate-800">
                    Resources used by a page
                  </h3>

                  <p className="mt-1 text-[11px] text-slate-500">
                    Choose a crawled page to retrieve its saved resource relationships.
                  </p>
                </div>

                {pagesQuery.isLoading ? (
                  <Loading label="Loading crawled pages..." />
                ) : pagesQuery.isError ? (
                  <ErrorNotice
                    error={pagesQuery.error}
                    retry={() => void pagesQuery.refetch()}
                  />
                ) : (
                  <>
                    <label
                      htmlFor="resource-page-select"
                      className="mb-2 block text-[10px] font-semibold text-slate-500"
                    >
                      Audited page
                    </label>

                    <select
                      id="resource-page-select"
                      value={selectedPageId}
                      onChange={(event) => setSelectedPageId(event.target.value)}
                      className="h-10 w-full rounded-lg border border-slate-200 bg-white px-3 text-xs"
                    >
                      <option value="">Select a crawled page</option>

                      {pages.map((page) => (
                        <option key={page.page_id} value={page.page_id}>
                          {titleOfPage(page)} — {page.page_id}
                        </option>
                      ))}
                    </select>

                    {selectedPage && (
                      <p className="mt-2 break-all text-[10px] text-slate-500">
                        {displayPageUrl(selectedPage)}
                      </p>
                    )}

                    {selectedPageId && (
                      <div className="mt-5">
                        {pageResourcesQuery.isLoading ? (
                          <Loading label="Loading page-resource relationships..." />
                        ) : pageResourcesQuery.isError ? (
                          <ErrorNotice
                            error={pageResourcesQuery.error}
                            retry={() => void pageResourcesQuery.refetch()}
                          />
                        ) : !pageResourcesQuery.data?.items.length ? (
                          <EmptyState
                            title="No resource relationships"
                            description="The API returned no saved page-resource relationships for this page."
                          />
                        ) : (
                          <>
                            <div className="mb-3 text-[11px] text-slate-500">
                              {formatNumber(pageResourcesQuery.data.total)} relationships
                            </div>

                            <div className="space-y-2">
                              {pageResourcesQuery.data.items.map((item) => (
                                <div
                                  key={item.relationship_id}
                                  className="rounded-lg border border-slate-200 p-3"
                                >
                                  <div className="flex flex-wrap items-center gap-2">
                                    <ResourceTypeBadge value={item.resource_type} />
                                    <StatusBadge status={item.http_status} />
                                  </div>

                                  <p className="mt-2 break-all text-xs font-semibold text-slate-800">
                                    {textValue(item.resource_url) ??
                                      textValue(item.normalized_url) ??
                                      'Resource URL unavailable'}
                                  </p>

                                  <div className="mt-2 flex flex-wrap gap-x-4 gap-y-1 text-[10px] text-slate-500">
                                    <span>
                                      Host: {textValue(item.host) ?? 'Not recorded'}
                                    </span>
                                    <span>
                                      MIME: {textValue(item.mime_type) ?? 'Not recorded'}
                                    </span>
                                    <span>
                                      Relation: {textValue(item.relation_type) ?? 'Not recorded'}
                                    </span>
                                    <span>
                                      Occurrences: {formatNumber(item.occurrence_count)}
                                    </span>
                                    <span>Size: {formatBytes(item.size_bytes)}</span>
                                  </div>

                                  <button
                                    type="button"
                                    onClick={() => {
                                      setSelectedResourceId(item.resource_id);
                                      setTab('detail');
                                    }}
                                    className="mt-3 text-[10px] font-semibold text-blue-700 hover:underline"
                                  >
                                    Open resource details
                                  </button>
                                </div>
                              ))}
                            </div>
                          </>
                        )}
                      </div>
                    )}
                  </>
                )}
              </div>
            )}

            {/* Resource details */}

            {tab === 'detail' && (
              <div className="space-y-5 p-4 sm:p-5">
                {!selectedResourceId ? (
                  <EmptyState
                    title="No resource selected"
                    description="Choose Inspect on a resource or open one from the page relationship view."
                    icon={<FileText size={22} />}
                  />
                ) : (
                  <>
                    {detailQuery.isLoading ? (
                      <Loading label="Loading resource details..." />
                    ) : detailQuery.isError ? (
                      <ErrorNotice
                        error={detailQuery.error}
                        retry={() => void detailQuery.refetch()}
                      />
                    ) : selectedResource ? (
                      <>
                        <div className="flex flex-wrap items-start justify-between gap-3">
                          <div className="min-w-0">
                            <div className="flex flex-wrap items-center gap-2">
                              <ResourceTypeBadge value={selectedResource.resource_type} />
                              <StatusBadge status={selectedResource.http_status} />
                            </div>

                            <h3 className="mt-2 break-all text-xs font-semibold leading-5 text-slate-800">
                              {urlOf(selectedResource)}
                            </h3>

                            <p className="mt-1 break-all text-[10px] text-slate-400">
                              {selectedResource.resource_id}
                            </p>
                          </div>

                          <button
                            type="button"
                            onClick={() => {
                              setSelectedResourceId('');
                              setTab('list');
                            }}
                            className="inline-flex h-8 items-center gap-1 rounded-lg border border-slate-200 px-3 text-[10px] font-semibold text-slate-600"
                          >
                            <X size={13} />
                            Close
                          </button>
                        </div>

                        {/* Main detail metrics */}

                        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 xl:grid-cols-3">
                          <Metric
                            label="HTTP status"
                            value={
                              numberValue(selectedResource.http_status)?.toString() ??
                              'Not recorded'
                            }
                            detail="Stored response status code."
                            icon={<Activity size={17} />}
                          />

                          <Metric
                            label="File size"
                            value={formatBytes(selectedResource.size_bytes)}
                            detail="Stored resource size in bytes."
                            icon={<HardDrive size={17} />}
                          />

                          <Metric
                            label="Resource duration"
                            value={formatDuration(selectedResource.duration_ms)}
                            detail="Stored resource timing duration, not media playback duration."
                            icon={<Clock3 size={17} />}
                          />
                        </div>

                        {/* Canonical fields */}

                        <section>
                          <h4 className="mb-3 text-xs font-semibold text-slate-800">
                            Canonical resource fields
                          </h4>

                          <div className="grid grid-cols-1 gap-2 sm:grid-cols-2 xl:grid-cols-3">
                            {[
                              ['Resource ID', selectedResource.resource_id],
                              ['URL', urlOf(selectedResource)],
                              ['Normalized URL', selectedResource.normalized_url],
                              ['Hostname', hostnameOf(selectedResource)],
                              ['Resource type', selectedResource.resource_type],
                              ['MIME type', selectedResource.mime_type],
                              ['HTTP status', selectedResource.http_status],
                              ['File size', formatBytes(selectedResource.size_bytes)],
                              ['Duration', formatDuration(selectedResource.duration_ms)],
                              [
                                'Third-party',
                                partyOf(selectedResource.is_third_party) === null
                                  ? 'Not recorded'
                                  : partyOf(selectedResource.is_third_party)
                                    ? 'Yes'
                                    : 'No',
                              ],
                              ['Discovered from page ID', selectedResource.discovered_from_page_id],
                              ['First seen', formatDate(selectedResource.first_seen_at)],
                              ['Created at', formatDate(selectedResource.created_at)],
                            ].map(([label, value]) => (
                              <div
                                key={label}
                                className="min-w-0 rounded-lg bg-slate-50 p-3"
                              >
                                <p className="text-[10px] font-semibold text-slate-500">
                                  {label}
                                </p>

                                <p className="mt-1 break-all text-[11px] leading-5 text-slate-800">
                                  {textValue(value) ?? 'Not recorded'}
                                </p>
                              </div>
                            ))}
                          </div>
                        </section>

                        {/* Referencing pages */}

                        <section>
                          <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
                            <h4 className="text-xs font-semibold text-slate-800">
                              Pages referencing this resource
                            </h4>

                            <span className="rounded-full bg-blue-50 px-2.5 py-1 text-[10px] font-semibold text-blue-700">
                              {formatNumber(detailQuery.data.relationship_count)} relationships
                            </span>
                          </div>

                          {resourcePagesQuery.isLoading ? (
                            <Loading label="Loading referencing pages..." />
                          ) : resourcePagesQuery.isError ? (
                            <ErrorNotice
                              error={resourcePagesQuery.error}
                              retry={() => void resourcePagesQuery.refetch()}
                            />
                          ) : !resourcePagesQuery.data?.items.length ? (
                            <EmptyState
                              title="No referencing pages returned"
                              description="No page-resource relationships were returned for this resource."
                            />
                          ) : (
                            <div className="space-y-2">
                              {resourcePagesQuery.data.items.map((item) => (
                                <div
                                  key={item.relationship_id}
                                  className="rounded-lg border border-slate-200 p-3"
                                >
                                  <p className="break-all text-xs font-medium text-slate-800">
                                    {textValue(item.page_url) ?? 'Page URL unavailable'}
                                  </p>

                                  <div className="mt-2 flex flex-wrap gap-3 text-[10px] text-slate-500">
                                    <span>Page ID: {item.page_id}</span>
                                    <span>
                                      Relation: {textValue(item.relation_type) ?? 'Not recorded'}
                                    </span>
                                    <span>
                                      Occurrences: {formatNumber(item.occurrence_count)}
                                    </span>
                                  </div>
                                </div>
                              ))}
                            </div>
                          )}
                        </section>

                        {/* Optional occurrence records */}

                        <section>
                          <h4 className="mb-3 text-xs font-semibold text-slate-800">
                            Individual resource occurrences
                          </h4>

                          {occurrencesQuery.isLoading ? (
                            <Loading label="Checking optional occurrence records..." />
                          ) : occurrencesQuery.isError ? (
                            <div className="rounded-lg border border-amber-200 bg-amber-50 p-4">
                              <div className="flex items-start gap-2">
                                <CircleHelp
                                  size={15}
                                  className="mt-0.5 text-amber-700"
                                />

                                <div>
                                  <p className="text-xs font-semibold text-amber-900">
                                    Occurrence data unavailable
                                  </p>

                                  <p className="mt-1 text-[11px] leading-5 text-amber-800">
                                    The optional resource_occurrences dataset is not
                                    available in every audit schema. The unique
                                    resource and page relationships remain
                                    independently inspectable.
                                  </p>
                                </div>
                              </div>
                            </div>
                          ) : (
                            <pre className="max-h-80 overflow-auto whitespace-pre-wrap break-all rounded-lg bg-slate-950 p-3 font-mono text-[10px] leading-5 text-slate-100">
                              {prettyJson(occurrencesQuery.data)}
                            </pre>
                          )}
                        </section>

                        {/* Additional extractor metadata */}

                        <section>
                          <h4 className="mb-3 text-xs font-semibold text-slate-800">
                            Additional extractor metadata
                          </h4>

                          <pre className="max-h-[480px] overflow-auto whitespace-pre-wrap break-all rounded-lg bg-slate-950 p-4 font-mono text-[10px] leading-5 text-slate-100">
                            {prettyJson(payloadOf(selectedResource))}
                          </pre>
                        </section>

                        {/* Complete API response */}

                        <section>
                          <h4 className="mb-3 text-xs font-semibold text-slate-800">
                            Complete API record
                          </h4>

                          <pre className="max-h-[480px] overflow-auto whitespace-pre-wrap break-all rounded-lg bg-slate-950 p-4 font-mono text-[10px] leading-5 text-slate-100">
                            {prettyJson(detailQuery.data)}
                          </pre>
                        </section>
                      </>
                    ) : (
                      <EmptyState
                        title="Resource record unavailable"
                        description="The selected resource was not returned by the detail endpoint."
                      />
                    )}
                  </>
                )}
              </div>
            )}
          </Panel>

          {/* Interpretation notice */}

          <Panel className="p-4">
            <div className="flex items-start gap-3">
              <CircleHelp size={16} className="mt-0.5 shrink-0 text-slate-500" />

              <div>
                <h3 className="text-xs font-semibold text-slate-800">
                  Interpreting resource measurements
                </h3>

                <p className="mt-1 text-[11px] leading-5 text-slate-500">
                  Resource size and duration are shown only when recorded
                  in the saved audit. A resource duration is not the
                  playback length of an audio or video file. The resource
                  list's metric breakdown describes the currently loaded
                  page; the matching total is supplied separately by the server.
                </p>
              </div>
            </div>
          </Panel>
        </>
      )}

      {/* Footer */}

      <footer className="flex flex-wrap items-center justify-between gap-2 border-t border-slate-200 pt-4 text-[10px] text-slate-400">
        <span className="inline-flex items-center gap-2">
          <Database size={12} />
          Resources · Resource types · Page relationships
        </span>

        <span>SEO Auditor</span>
      </footer>
    </main>
  );
}

export default ResourcesPage;
