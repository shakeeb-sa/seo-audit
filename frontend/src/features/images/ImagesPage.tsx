
/**
 * SEO Auditor — Images Dashboard
 *
 * Phase 9: Dashboard Feature Pages
 *
 * Uses the existing backend:
 * - extraction/images.py
 * - extraction/resources.py
 * - api/routes/resources.py
 * - storage/repositories/resources.py
 * - storage/migrations/001_initial_schema.sql
 *
 * Existing API:
 * GET /audits/{audit_id}/images
 * GET /audits/{audit_id}/images/{image_id}
 *
 * No independent image downloads or invented API endpoints.
 */

import {
  useCallback,
  useEffect,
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
  FileImage,
  Filter,
  Globe,
  Image as ImageIcon,
  Info,
  Loader2,
  RefreshCw,
  Search,
  ShieldCheck,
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

const QUERY_KEY = ['images'] as const;

const SELECTED_AUDIT_STORAGE_KEY =
  'seo-auditor:selected-audit-id';

const AUDIT_SELECTION_EVENT =
  'seo-auditor:audit-selection-changed';

const DEFAULT_PAGE_SIZE = 50;

const AUDIT_LIST_LIMIT = 50;

const PAGE_SIZE_OPTIONS = [
  25,
  50,
  100,
  250,
  500,
  1000,
] as const;

const IMAGE_SORT_COLUMNS = [
  'image_id',
  'page_id',
  'image_url',
  'normalized_url',
  'alt_text',
  'alt_state',
  'width',
  'height',
  'image_format',
  'size_bytes',
  'loading',
  'http_status',
  'created_at',
] as const;

type SortColumn =
  (typeof IMAGE_SORT_COLUMNS)[number];

type SortOrder = 'asc' | 'desc';

type AltFilter =
  | 'all'
  | 'missing'
  | 'empty'
  | 'present';

type StatusFilter =
  | 'all'
  | 'known'
  | 'unknown'
  | 'error';

type UnknownRecord =
  Record<string, unknown>;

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

interface ImageRecord {
  image_id: string;
  audit_id?: string;

  page_id?: string | null;
  page_url?: string | null;

  image_url: string;
  normalized_url?: string | null;

  alt_text?: string | null;
  alt_state?: string | null;

  alt?: string | null;
  alt_normalized?: string | null;

  alt_attribute_present?: boolean;
  alt_missing?: boolean;
  alt_empty?: boolean;

  width?: number | null;
  height?: number | null;

  declared_width?: number | null;
  declared_height?: number | null;

  natural_width?: number | null;
  natural_height?: number | null;

  aspect_ratio?: number | null;

  image_format?: string | null;
  file_format?: string | null;
  mime_type?: string | null;

  size_bytes?: number | null;
  file_size_bytes?: number | null;

  loading?: string | null;
  decoding?: string | null;
  fetchpriority?: string | null;

  src_attribute?: string | null;
  srcset?: unknown;
  srcset_candidates?: unknown;

  sizes?: string | null;

  http_status?: number | null;
  http_status_state?: string | null;

  resource_id?: string | null;

  content_hash?: string | null;
  content_hash_method?: string | null;

  file_metadata_available?: boolean;
  oversized_image?: boolean | null;

  metadata_source?: string | null;
  image_inspection_error?: string | null;

  source?: string | null;
  element_type?: string | null;
  tag_name?: string | null;
  dom_path?: string | null;

  classification?: string | null;
  classification_confidence?: string | null;

  hidden?: boolean;

  url_valid?: boolean;
  url_error?: string | null;
  url_scheme?: string | null;

  raw_url?: string | null;
  resolved_url?: string | null;

  width_attribute?: string | null;
  height_attribute?: string | null;

  declared_dimensions_valid?: boolean;

  image_group_id?: string | null;

  attributes?: Record<string, unknown>;

  picture_parent_path?: string | null;
  css_declaration?: string | null;

  source_rendered_differences?: UnknownRecord;

  created_at?: string | null;

  [key: string]: unknown;
}

interface ImageListResponse {
  audit_id: string;
  items: ImageRecord[];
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

interface SingleImageResponse {
  audit_id: string;
  image: ImageRecord;
}

interface ImageFilters {
  search: string;
  pageId: string;
  alt: AltFilter;
  httpStatus: string;
  status: StatusFilter;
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
    value === null ||
    value === undefined ||
    !Number.isFinite(value)
  ) {
    return '—';
  }

  return new Intl.NumberFormat().format(value);
}

function formatBytes(
  bytes: number | null | undefined,
): string {
  if (
    bytes === null ||
    bytes === undefined ||
    !Number.isFinite(bytes) ||
    bytes < 0
  ) {
    return 'Unknown';
  }

  if (bytes < 1024) {
    return `${bytes} B`;
  }

  const units = [
    'KB',
    'MB',
    'GB',
  ];

  let value = bytes / 1024;
  let unitIndex = 0;

  while (
    value >= 1024 &&
    unitIndex < units.length - 1
  ) {
    value /= 1024;
    unitIndex += 1;
  }

  return `${value.toFixed(2)} ${units[unitIndex]}`;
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

function readSelectedAuditId(): string {
  if (typeof window === 'undefined') {
    return '';
  }

  try {
    return (
      window.localStorage.getItem(
        SELECTED_AUDIT_STORAGE_KEY,
      ) ?? ''
    );
  } catch {
    return '';
  }
}

function getImageUrl(
  image: ImageRecord,
): string {
  return (
    image.normalized_url ??
    image.image_url ??
    image.resolved_url ??
    image.raw_url ??
    'Image URL unavailable'
  );
}

function getAltText(
  image: ImageRecord,
): string {
  return (
    image.alt_text ??
    image.alt_normalized ??
    image.alt ??
    ''
  );
}

function getAltState(
  image: ImageRecord,
): 'missing' | 'empty' | 'present' | 'unknown' {
  const explicit = image.alt_state?.toLowerCase();

  if (
    explicit === 'missing' ||
    explicit === 'empty' ||
    explicit === 'present'
  ) {
    return explicit;
  }

  if (image.alt_missing === true) {
    return 'missing';
  }

  if (image.alt_empty === true) {
    return 'empty';
  }

  if (
    image.alt_attribute_present === true &&
    getAltText(image).trim()
  ) {
    return 'present';
  }

  if (image.alt_attribute_present === false) {
    return 'missing';
  }

  if (
    image.alt_attribute_present === true &&
    !getAltText(image).trim()
  ) {
    return 'empty';
  }

  if (
    image.alt_text !== undefined &&
    image.alt_text !== null
  ) {
    return image.alt_text.trim()
      ? 'present'
      : 'empty';
  }

  return 'unknown';
}

function getHttpStatusState(
  image: ImageRecord,
): 'known' | 'error' | 'unknown' {
  if (
    typeof image.http_status !== 'number'
  ) {
    return 'unknown';
  }

  if (
    image.http_status >= 200 &&
    image.http_status < 400
  ) {
    return 'known';
  }

  if (image.http_status >= 400) {
    return 'error';
  }

  return 'unknown';
}

function getStatusClasses(
  state: string,
): string {
  if (state === 'known') {
    return 'bg-green-50 text-green-700 ring-green-200';
  }

  if (state === 'error') {
    return 'bg-red-50 text-red-700 ring-red-200';
  }

  return 'bg-slate-100 text-slate-600 ring-slate-200';
}

function getAltClasses(
  state: string,
): string {
  if (state === 'present') {
    return 'bg-green-50 text-green-700 ring-green-200';
  }

  if (
    state === 'missing' ||
    state === 'empty'
  ) {
    return 'bg-amber-50 text-amber-700 ring-amber-200';
  }

  return 'bg-slate-100 text-slate-600 ring-slate-200';
}

function getSrcsetCandidates(
  image: ImageRecord,
): unknown[] {
  const value =
    image.srcset_candidates ??
    image.srcset;

  if (Array.isArray(value)) {
    return value;
  }

  if (typeof value === 'string') {
    try {
      const parsed: unknown = JSON.parse(value);

      return Array.isArray(parsed)
        ? parsed
        : [];
    } catch {
      return [];
    }
  }

  return [];
}

function getPageIdentifier(
  image: ImageRecord,
): string {
  return image.page_id ?? 'Page unavailable';
}

function filterByStatus(
  images: ImageRecord[],
  status: StatusFilter,
): ImageRecord[] {
  if (status === 'all') {
    return images;
  }

  return images.filter((image) => {
    const state = getHttpStatusState(image);

    if (status === 'known') {
      return state === 'known';
    }

    if (status === 'error') {
      return state === 'error';
    }

    return state === 'unknown';
  });
}

// ============================================================
// BADGES
// ============================================================

function AltBadge({
  image,
}: {
  image: ImageRecord;
}) {
  const state = getAltState(image);

  const labels = {
    missing: 'Missing',
    empty: 'Empty',
    present: 'Present',
    unknown: 'Unknown',
  };

  return (
    <span
      className={[
        'inline-flex items-center rounded-full px-2.5 py-1',
        'text-[10px] font-semibold ring-1 ring-inset',
        getAltClasses(state),
      ].join(' ')}
    >
      {labels[state]}
    </span>
  );
}

function HttpStatusBadge({
  image,
}: {
  image: ImageRecord;
}) {
  const state = getHttpStatusState(image);

  return (
    <span
      className={[
        'inline-flex items-center gap-1.5 rounded-full',
        'px-2.5 py-1 text-[10px] font-semibold',
        'ring-1 ring-inset',
        getStatusClasses(state),
      ].join(' ')}
    >
      {state === 'known'
        ? <CheckCircle2 size={12} />
        : state === 'error'
          ? <AlertCircle size={12} />
          : <Info size={12} />}

      {image.http_status ?? 'Unknown'}
    </span>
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
  variant?: 'blue' | 'green' | 'amber' | 'red' | 'purple';
}) {
  const iconClasses = {
    blue: 'bg-blue-50 text-blue-600',
    green: 'bg-green-50 text-green-600',
    amber: 'bg-amber-50 text-amber-600',
    red: 'bg-red-50 text-red-600',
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
            iconClasses[variant],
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
// ERROR
// ============================================================

function InlineError({
  title = 'Unable to retrieve information',
  message,
  onRetry,
}: {
  title?: string;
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
        {icon ?? <ImageIcon size={22} />}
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
// FILTER BAR
// ============================================================

function FilterBar({
  filters,
  onChange,
  onClear,
}: {
  filters: ImageFilters;
  onChange: (filters: ImageFilters) => void;
  onClear: () => void;
}) {
  const update = (
    key: keyof ImageFilters,
    value: string,
  ) => {
    onChange({
      ...filters,
      [key]: value,
    } as ImageFilters);
  };

  const activeCount =
    Object.entries(filters).filter(
      ([key, value]) =>
        key !== 'alt' &&
        key !== 'status' &&
        value !== '',
    ).length +
    (filters.alt === 'all' ? 0 : 1) +
    (filters.status === 'all' ? 0 : 1);

  return (
    <section className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
      <div className="mb-4 flex items-center justify-between gap-3">
        <div className="flex items-center gap-2">
          <Filter
            size={15}
            className="text-slate-500"
          />

          <h3 className="text-xs font-semibold text-slate-800">
            Search and filters
          </h3>
        </div>

        {activeCount > 0 && (
          <button
            type="button"
            onClick={onClear}
            className="text-[11px] font-medium text-blue-600 hover:text-blue-800"
          >
            Clear filters
          </button>
        )}
      </div>

      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 xl:grid-cols-5">
        <div className="sm:col-span-2">
          <label
            htmlFor="images-search"
            className="mb-1.5 block text-[10px] font-semibold text-slate-500"
          >
            Search images
          </label>

          <div className="relative">
            <Search
              size={15}
              className="absolute left-3 top-1/2 -translate-y-1/2 text-slate-400"
            />

            <input
              id="images-search"
              type="search"
              maxLength={500}
              value={filters.search}
              onChange={(event) =>
                update('search', event.target.value)
              }
              placeholder="Image URL, alt text or format..."
              className="h-10 w-full rounded-lg border border-slate-200 bg-white pl-9 pr-3 text-xs text-slate-700 outline-none placeholder:text-slate-400 focus:border-blue-400 focus:ring-2 focus:ring-blue-100"
            />
          </div>
        </div>

        <div>
          <label
            htmlFor="images-page-id"
            className="mb-1.5 block text-[10px] font-semibold text-slate-500"
          >
            Source page ID
          </label>

          <input
            id="images-page-id"
            type="text"
            maxLength={256}
            value={filters.pageId}
            onChange={(event) =>
              update('pageId', event.target.value)
            }
            placeholder="Filter by page ID..."
            className="h-10 w-full rounded-lg border border-slate-200 bg-white px-3 text-xs text-slate-700 outline-none placeholder:text-slate-400 focus:border-blue-400"
          />
        </div>

        <div>
          <label
            htmlFor="images-alt"
            className="mb-1.5 block text-[10px] font-semibold text-slate-500"
          >
            Alternative text
          </label>

          <select
            id="images-alt"
            value={filters.alt}
            onChange={(event) =>
              update('alt', event.target.value)
            }
            className="h-10 w-full rounded-lg border border-slate-200 bg-white px-3 text-xs text-slate-700 outline-none focus:border-blue-400"
          >
            <option value="all">All alt states</option>
            <option value="missing">Missing alt</option>
            <option value="empty">Empty alt</option>
            <option value="present">Present alt</option>
          </select>
        </div>

        <div>
          <label
            htmlFor="images-http-status"
            className="mb-1.5 block text-[10px] font-semibold text-slate-500"
          >
            HTTP status
          </label>

          <select
            id="images-http-status"
            value={filters.httpStatus}
            onChange={(event) =>
              update('httpStatus', event.target.value)
            }
            className="h-10 w-full rounded-lg border border-slate-200 bg-white px-3 text-xs text-slate-700 outline-none focus:border-blue-400"
          >
            <option value="">Any status</option>
            <option value="200">200</option>
            <option value="201">201</option>
            <option value="301">301</option>
            <option value="302">302</option>
            <option value="304">304</option>
            <option value="400">400</option>
            <option value="401">401</option>
            <option value="403">403</option>
            <option value="404">404</option>
            <option value="410">410</option>
            <option value="429">429</option>
            <option value="500">500</option>
            <option value="502">502</option>
            <option value="503">503</option>
          </select>
        </div>
      </div>

      <div className="mt-3 flex flex-wrap items-center gap-3">
        <label
          htmlFor="images-status-state"
          className="text-[10px] font-semibold text-slate-500"
        >
          Displayed status
        </label>

        <select
          id="images-status-state"
          value={filters.status}
          onChange={(event) =>
            update('status', event.target.value)
          }
          className="h-8 rounded-md border border-slate-200 bg-white px-2 text-[11px] text-slate-700 outline-none focus:border-blue-400"
        >
          <option value="all">All states</option>
          <option value="known">Observed successful</option>
          <option value="error">Observed error</option>
          <option value="unknown">Unknown / unchecked</option>
        </select>

        <p className="text-[10px] text-slate-400">
          Search, page ID, alt state and HTTP status use backend filters.
          Displayed status is filtered against the returned page.
        </p>
      </div>
    </section>
  );
}

// ============================================================
// SORT HEADER
// ============================================================

function SortHeader({
  label,
  column,
  activeColumn,
  sortOrder,
  onSort,
}: {
  label: string;
  column: SortColumn;
  activeColumn: SortColumn;
  sortOrder: SortOrder;
  onSort: (column: SortColumn) => void;
}) {
  const active = activeColumn === column;

  return (
    <button
      type="button"
      onClick={() => onSort(column)}
      className="inline-flex items-center gap-1.5 text-[10px] font-semibold uppercase tracking-wide text-slate-500 hover:text-slate-900"
    >
      {label}

      {active ? (
        sortOrder === 'asc'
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
// IMAGE INVENTORY TABLE
// ============================================================

function ImageInventoryTable({
  images,
  loading,
  selectedImageId,
  sortBy,
  sortOrder,
  onSort,
  onSelect,
}: {
  images: ImageRecord[];
  loading: boolean;
  selectedImageId: string;
  sortBy: SortColumn;
  sortOrder: SortOrder;
  onSort: (column: SortColumn) => void;
  onSelect: (image: ImageRecord) => void;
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

  if (images.length === 0) {
    return (
      <EmptyState
        title="No matching images"
        description="No image records match the current filters. Try clearing filters or changing your search."
      />
    );
  }

  return (
    <div className="overflow-x-auto">
      <table className="w-full min-w-[1100px] border-collapse text-left">
        <thead>
          <tr className="border-b border-slate-200 bg-slate-50/80">
            <th className="px-4 py-3">
              <SortHeader
                label="Image URL"
                column="image_url"
                activeColumn={sortBy}
                sortOrder={sortOrder}
                onSort={onSort}
              />
            </th>

            <th className="px-4 py-3">
              <SortHeader
                label="Alt text"
                column="alt_text"
                activeColumn={sortBy}
                sortOrder={sortOrder}
                onSort={onSort}
              />
            </th>

            <th className="px-4 py-3">
              Alternative text
            </th>

            <th className="px-4 py-3">
              <SortHeader
                label="Dimensions"
                column="width"
                activeColumn={sortBy}
                sortOrder={sortOrder}
                onSort={onSort}
              />
            </th>

            <th className="px-4 py-3">
              <SortHeader
                label="Format"
                column="image_format"
                activeColumn={sortBy}
                sortOrder={sortOrder}
                onSort={onSort}
              />
            </th>

            <th className="px-4 py-3">
              <SortHeader
                label="File size"
                column="size_bytes"
                activeColumn={sortBy}
                sortOrder={sortOrder}
                onSort={onSort}
              />
            </th>

            <th className="px-4 py-3">
              HTTP status
            </th>

            <th className="px-4 py-3">
              Details
            </th>
          </tr>
        </thead>

        <tbody className="divide-y divide-slate-100">
          {images.map((image) => {
            const alt = getAltText(image);

            const width =
              image.width ??
              image.declared_width ??
              image.natural_width;

            const height =
              image.height ??
              image.declared_height ??
              image.natural_height;

            const size =
              image.size_bytes ??
              image.file_size_bytes;

            return (
              <tr
                key={image.image_id}
                className={[
                  'transition-colors hover:bg-slate-50',
                  selectedImageId === image.image_id
                    ? 'bg-blue-50/60'
                    : '',
                ].join(' ')}
              >
                <td className="max-w-[280px] px-4 py-3">
                  <button
                    type="button"
                    onClick={() => onSelect(image)}
                    title={getImageUrl(image)}
                    className="block max-w-full truncate text-left text-xs font-semibold text-blue-700 hover:underline"
                  >
                    {getImageUrl(image)}
                  </button>

                  <p className="mt-1 truncate text-[10px] text-slate-400">
                    Page: {getPageIdentifier(image)}
                  </p>
                </td>

                <td className="max-w-[180px] px-4 py-3">
                  <p
                    className="truncate text-xs text-slate-700"
                    title={alt}
                  >
                    {alt || 'No alt text'}
                  </p>

                  <p className="mt-1 text-[10px] text-slate-400">
                    {alt.length} characters
                  </p>
                </td>

                <td className="px-4 py-3">
                  <AltBadge image={image} />
                </td>

                <td className="px-4 py-3 text-xs tabular-nums text-slate-600">
                  {width != null && height != null
                    ? `${width} × ${height}`
                    : 'Unknown'}
                </td>

                <td className="px-4 py-3 text-xs text-slate-600">
                  {(
                    image.file_format ??
                    image.image_format ??
                    'Unknown'
                  ).toUpperCase()}
                </td>

                <td className="px-4 py-3 text-xs text-slate-600">
                  {formatBytes(size)}
                </td>

                <td className="px-4 py-3">
                  <HttpStatusBadge image={image} />
                </td>

                <td className="px-4 py-3">
                  <button
                    type="button"
                    onClick={() => onSelect(image)}
                    aria-label={`Inspect image ${image.image_id}`}
                    className="inline-flex h-8 w-8 items-center justify-center rounded-lg text-slate-500 hover:bg-blue-50 hover:text-blue-700"
                  >
                    <FileImage size={15} />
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
  disabled = false,
}: {
  total: number;
  limit: number;
  offset: number;
  onPageChange: (offset: number) => void;
  onPageSizeChange: (limit: number) => void;
  disabled?: boolean;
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
          image records
        </p>

        <div className="flex items-center gap-2">
          <label
            htmlFor="images-page-size"
            className="text-[10px] text-slate-500"
          >
            Per page
          </label>

          <select
            id="images-page-size"
            value={limit}
            disabled={disabled}
            onChange={(event) =>
              onPageSizeChange(
                Number(event.target.value),
              )
            }
            className="h-8 rounded-md border border-slate-200 bg-white px-2 text-[11px] text-slate-700 outline-none focus:border-blue-400 disabled:opacity-50"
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
    <div className="grid grid-cols-1 gap-1 border-b border-slate-100 py-3 sm:grid-cols-[175px_1fr] sm:gap-3">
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
// SRCSET TABLE
// ============================================================

function SrcsetDetails({
  candidates,
}: {
  candidates: unknown[];
}) {
  if (candidates.length === 0) {
    return (
      <p className="text-xs text-slate-400">
        No responsive source candidates recorded.
      </p>
    );
  }

  return (
    <div className="overflow-x-auto rounded-lg border border-slate-200">
      <table className="w-full min-w-[400px] text-left">
        <thead>
          <tr className="border-b border-slate-200 bg-slate-50">
            <th className="px-3 py-2 text-[10px] font-semibold text-slate-500">
              Candidate URL
            </th>

            <th className="px-3 py-2 text-[10px] font-semibold text-slate-500">
              Descriptor
            </th>
          </tr>
        </thead>

        <tbody className="divide-y divide-slate-100">
          {candidates.map((candidate, index) => {
            const record = isRecord(candidate)
              ? candidate
              : {};

            const url =
              record.url ??
              record.raw_url ??
              record.resolved_url ??
              record.src ??
              'Unavailable';

            const descriptor =
              record.descriptor ??
              record.width_descriptor ??
              record.density ??
              record.value ??
              'Unknown';

            return (
              <tr key={index}>
                <td className="max-w-[280px] px-3 py-2">
                  <p className="truncate text-[10px] text-slate-700">
                    {String(url)}
                  </p>
                </td>

                <td className="px-3 py-2 text-[10px] text-slate-500">
                  {String(descriptor)}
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
// IMAGE DETAIL PANEL
// ============================================================

function ImageDetailPanel({
  auditId,
  image,
  onClose,
}: {
  auditId: string;
  image: ImageRecord;
  onClose: () => void;
}) {
  const imageQuery = useQuery({
    queryKey: [
      ...QUERY_KEY,
      auditId,
      'detail',
      image.image_id,
    ],

    queryFn: ({ signal }) =>
      apiRequest<SingleImageResponse>(
        `/audits/${encodeURIComponent(auditId)}/images/${encodeURIComponent(image.image_id)}`,
        {
          method: 'GET',
          signal,
        },
      ),

    enabled: Boolean(
      auditId && image.image_id,
    ),

    staleTime: 30_000,
  });

  const record =
    imageQuery.data?.image ?? image;

  const candidates =
    getSrcsetCandidates(record);

  const attributes =
    record.attributes ?? {};

  const width =
    record.width ??
    record.declared_width ??
    record.natural_width;

  const height =
    record.height ??
    record.declared_height ??
    record.natural_height;

  const size =
    record.size_bytes ??
    record.file_size_bytes;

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
        aria-labelledby="image-detail-title"
        className="flex h-full w-full max-w-3xl flex-col overflow-hidden bg-white shadow-2xl"
      >
        {/* HEADER */}

        <header className="flex items-start justify-between gap-3 border-b border-slate-200 p-5">
          <div className="min-w-0">
            <div className="flex items-center gap-2">
              <FileImage
                size={16}
                className="text-blue-600"
              />

              <span className="text-[10px] font-semibold uppercase tracking-wide text-slate-400">
                Individual image inspection
              </span>
            </div>

            <h2
              id="image-detail-title"
              className="mt-2 break-all text-sm font-semibold text-slate-900"
            >
              {getImageUrl(record)}
            </h2>

            <p className="mt-1 text-[11px] text-slate-500">
              Image ID: {record.image_id}
            </p>
          </div>

          <button
            type="button"
            onClick={onClose}
            aria-label="Close image inspection"
            className="flex h-9 w-9 shrink-0 items-center justify-center rounded-lg text-slate-500 hover:bg-slate-100"
          >
            <X size={17} />
          </button>
        </header>

        {/* BODY */}

        <div className="min-h-0 flex-1 overflow-y-auto p-5">
          {imageQuery.isLoading && (
            <div
              role="status"
              className="mb-4 flex items-center gap-2 rounded-lg bg-blue-50 p-3 text-xs text-blue-700"
            >
              <Loader2
                size={14}
                className="animate-spin"
              />

              Loading complete image record...
            </div>
          )}

          {imageQuery.isError && (
            <div className="mb-4">
              <InlineError
                title="Complete image record unavailable"
                message={getErrorMessage(
                  imageQuery.error,
                )}
                onRetry={() => {
                  void imageQuery.refetch();
                }}
              />
            </div>
          )}

          {/* SUMMARY */}

          <section>
            <SectionHeader
              title="Image overview"
              description="Image information from the persisted image record."
            />

            <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
              <div className="rounded-lg bg-slate-50 p-3">
                <p className="text-[10px] text-slate-500">
                  Alt state
                </p>

                <div className="mt-2">
                  <AltBadge image={record} />
                </div>
              </div>

              <div className="rounded-lg bg-slate-50 p-3">
                <p className="text-[10px] text-slate-500">
                  Dimensions
                </p>

                <p className="mt-2 text-sm font-semibold text-slate-800">
                  {width != null && height != null
                    ? `${width} × ${height}`
                    : 'Unknown'}
                </p>
              </div>

              <div className="rounded-lg bg-slate-50 p-3">
                <p className="text-[10px] text-slate-500">
                  File size
                </p>

                <p className="mt-2 text-sm font-semibold text-slate-800">
                  {formatBytes(size)}
                </p>
              </div>

              <div className="rounded-lg bg-slate-50 p-3">
                <p className="text-[10px] text-slate-500">
                  HTTP status
                </p>

                <div className="mt-2">
                  <HttpStatusBadge image={record} />
                </div>
              </div>
            </div>
          </section>

          {/* IMAGE PREVIEW */}

          <DetailSection title="Image reference">
            <DetailRow
              label="Image URL"
              value={record.image_url}
            />

            <DetailRow
              label="Normalized URL"
              value={record.normalized_url ?? 'Not available'}
            />

            <DetailRow
              label="Raw URL"
              value={record.raw_url ?? 'Not available'}
            />

            <DetailRow
              label="Resolved URL"
              value={record.resolved_url ?? 'Not available'}
            />

            <DetailRow
              label="Source attribute"
              value={record.src_attribute ?? 'Not available'}
            />

            <DetailRow
              label="URL scheme"
              value={record.url_scheme ?? 'Unknown'}
            />

            <DetailRow
              label="URL valid"
              value={
                typeof record.url_valid === 'boolean'
                  ? record.url_valid ? 'Yes' : 'No'
                  : 'Unknown'
              }
            />

            <DetailRow
              label="URL error"
              value={record.url_error ?? 'None recorded'}
            />
          </DetailSection>

          {/* ALT TEXT */}

          <DetailSection title="Alternative text">
            <DetailRow
              label="Alt text"
              value={record.alt_text ?? record.alt ?? 'Not available'}
            />

            <DetailRow
              label="Normalized alt"
              value={record.alt_normalized ?? 'Not available'}
            />

            <DetailRow
              label="Alt state"
              value={<AltBadge image={record} />}
            />

            <DetailRow
              label="Attribute present"
              value={
                typeof record.alt_attribute_present === 'boolean'
                  ? record.alt_attribute_present ? 'Yes' : 'No'
                  : 'Unknown'
              }
            />

            <DetailRow
              label="Missing alt"
              value={
                typeof record.alt_missing === 'boolean'
                  ? record.alt_missing ? 'Yes' : 'No'
                  : 'Unknown'
              }
            />

            <DetailRow
              label="Empty alt"
              value={
                typeof record.alt_empty === 'boolean'
                  ? record.alt_empty ? 'Yes' : 'No'
                  : 'Unknown'
              }
            />
          </DetailSection>

          {/* DIMENSIONS */}

          <DetailSection title="Image dimensions">
            <DetailRow
              label="Stored width"
              value={record.width ?? 'Not available'}
            />

            <DetailRow
              label="Stored height"
              value={record.height ?? 'Not available'}
            />

            <DetailRow
              label="Declared width"
              value={record.declared_width ?? 'Not available'}
            />

            <DetailRow
              label="Declared height"
              value={record.declared_height ?? 'Not available'}
            />

            <DetailRow
              label="Natural width"
              value={record.natural_width ?? 'Not available'}
            />

            <DetailRow
              label="Natural height"
              value={record.natural_height ?? 'Not available'}
            />

            <DetailRow
              label="Aspect ratio"
              value={
                typeof record.aspect_ratio === 'number'
                  ? record.aspect_ratio.toFixed(4)
                  : 'Not available'
              }
            />

            <DetailRow
              label="Dimensions valid"
              value={
                typeof record.declared_dimensions_valid === 'boolean'
                  ? record.declared_dimensions_valid ? 'Yes' : 'No'
                  : 'Unknown'
              }
            />
          </DetailSection>

          {/* FILE METADATA */}

          <DetailSection title="File metadata">
            <DetailRow
              label="Image format"
              value={
                record.image_format ??
                record.file_format ??
                'Not available'
              }
            />

            <DetailRow
              label="MIME type"
              value={record.mime_type ?? 'Not available'}
            />

            <DetailRow
              label="File size"
              value={formatBytes(size)}
            />

            <DetailRow
              label="HTTP status"
              value={record.http_status ?? 'Not observed'}
            />

            <DetailRow
              label="HTTP status state"
              value={record.http_status_state ?? 'Unknown'}
            />

            <DetailRow
              label="Resource ID"
              value={record.resource_id ?? 'Not linked'}
            />

            <DetailRow
              label="Metadata available"
              value={
                typeof record.file_metadata_available === 'boolean'
                  ? record.file_metadata_available ? 'Yes' : 'No'
                  : 'Unknown'
              }
            />

            <DetailRow
              label="Metadata source"
              value={record.metadata_source ?? 'Not recorded'}
            />

            <DetailRow
              label="Oversized image"
              value={
                typeof record.oversized_image === 'boolean'
                  ? record.oversized_image ? 'Yes' : 'No'
                  : 'Unknown'
              }
            />

            <DetailRow
              label="Content hash"
              value={record.content_hash ?? 'Not available'}
            />

            <DetailRow
              label="Hash method"
              value={record.content_hash_method ?? 'Not available'}
            />

            <DetailRow
              label="Inspection error"
              value={record.image_inspection_error ?? 'None recorded'}
            />
          </DetailSection>

          {/* RESPONSIVE IMAGE */}

          <DetailSection title="Responsive image attributes">
            <DetailRow
              label="Loading"
              value={record.loading ?? 'Not specified'}
            />

            <DetailRow
              label="Decoding"
              value={record.decoding ?? 'Not specified'}
            />

            <DetailRow
              label="Fetch priority"
              value={record.fetchpriority ?? 'Not specified'}
            />

            <DetailRow
              label="Sizes"
              value={record.sizes ?? 'Not specified'}
            />

            <DetailRow
              label="Srcset candidates"
              value={candidates.length}
            />
          </DetailSection>

          <section className="mt-4">
            <SrcsetDetails candidates={candidates} />
          </section>

          {/* SOURCE PAGE */}

          <DetailSection title="Source page information">
            <DetailRow
              label="Page ID"
              value={record.page_id ?? 'Not available'}
            />

            <DetailRow
              label="Page URL"
              value={record.page_url ?? 'Not available in image record'}
            />

            <DetailRow
              label="Extraction source"
              value={record.source ?? 'Not available'}
            />

            <DetailRow
              label="Element type"
              value={record.element_type ?? 'Not available'}
            />

            <DetailRow
              label="HTML tag"
              value={record.tag_name ?? 'Not available'}
            />

            <DetailRow
              label="DOM path"
              value={record.dom_path ?? 'Not available'}
            />

            <DetailRow
              label="Classification"
              value={record.classification ?? 'Not classified'}
            />

            <DetailRow
              label="Classification confidence"
              value={record.classification_confidence ?? 'Unknown'}
            />

            <DetailRow
              label="Hidden"
              value={
                typeof record.hidden === 'boolean'
                  ? record.hidden ? 'Yes' : 'No'
                  : 'Unknown'
              }
            />

            <DetailRow
              label="Picture parent"
              value={record.picture_parent_path ?? 'Not available'}
            />

            <DetailRow
              label="CSS declaration"
              value={record.css_declaration ?? 'Not available'}
            />
          </DetailSection>

          {/* RAW ATTRIBUTES */}

          <section className="mt-6">
            <details className="rounded-xl border border-slate-200 p-4">
              <summary className="cursor-pointer text-xs font-semibold text-slate-700">
                View original HTML attributes
              </summary>

              <pre className="mt-3 max-h-72 overflow-auto whitespace-pre-wrap break-words rounded-lg bg-slate-50 p-3 text-[10px] leading-5 text-slate-600">
                {JSON.stringify(attributes, null, 2)}
              </pre>
            </details>
          </section>

          {/* COMPLETE RECORD */}

          <section className="mt-4">
            <details className="rounded-xl border border-slate-200 p-4">
              <summary className="cursor-pointer text-xs font-semibold text-slate-700">
                View complete image record JSON
              </summary>

              <pre className="mt-3 max-h-96 overflow-auto whitespace-pre-wrap break-words rounded-lg bg-slate-50 p-3 text-[10px] leading-5 text-slate-600">
                {JSON.stringify(record, null, 2)}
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
            Close image inspection
          </button>
        </footer>
      </aside>
    </div>
  );
}

// ============================================================
// MAIN IMAGES PAGE
// ============================================================

export function ImagesPage() {
  const queryClient = useQueryClient();

  // ----------------------------------------------------------
  // AUDIT SELECTION
  // ----------------------------------------------------------

  const [
    selectedAuditId,
    setSelectedAuditId,
  ] = useState(readSelectedAuditId);

  // ----------------------------------------------------------
  // FILTERS
  // ----------------------------------------------------------

  const [filters, setFilters] =
    useState<ImageFilters>({
      search: '',
      pageId: '',
      alt: 'all',
      httpStatus: '',
      status: 'all',
    });

  // ----------------------------------------------------------
  // PAGINATION
  // ----------------------------------------------------------

  const [limit, setLimit] =
    useState<number>(DEFAULT_PAGE_SIZE);

  const [offset, setOffset] =
    useState(0);

  // ----------------------------------------------------------
  // SORTING
  // ----------------------------------------------------------

  const [sortBy, setSortBy] =
    useState<SortColumn>('image_url');

  const [sortOrder, setSortOrder] =
    useState<SortOrder>('asc');

  // ----------------------------------------------------------
  // SELECTED IMAGE
  // ----------------------------------------------------------

  const [selectedImage, setSelectedImage] =
    useState<ImageRecord | null>(null);

  // ----------------------------------------------------------
  // AUDIT SELECTION SYNCHRONIZATION
  // ----------------------------------------------------------

  useEffect(() => {
    const handleSelection = (event: Event) => {
      const customEvent = event as CustomEvent<{
        auditId?: string;
        audit_id?: string;
      }>;

      setSelectedAuditId(
        customEvent.detail?.auditId ??
        customEvent.detail?.audit_id ??
        readSelectedAuditId(),
      );

      setOffset(0);
      setSelectedImage(null);
    };

    const handleStorage = (
      event: StorageEvent,
    ) => {
      if (
        event.key ===
        SELECTED_AUDIT_STORAGE_KEY
      ) {
        setSelectedAuditId(
          event.newValue ?? '',
        );

        setOffset(0);
        setSelectedImage(null);
      }
    };

    window.addEventListener(
      AUDIT_SELECTION_EVENT,
      handleSelection,
    );

    window.addEventListener(
      'storage',
      handleStorage,
    );

    return () => {
      window.removeEventListener(
        AUDIT_SELECTION_EVENT,
        handleSelection,
      );

      window.removeEventListener(
        'storage',
        handleStorage,
      );
    };
  }, []);

  // ----------------------------------------------------------
  // AUDIT LIST QUERY
  // ----------------------------------------------------------

  const auditsQuery = useQuery({
    queryKey: [
      ...QUERY_KEY,
      'audits',
    ],

    queryFn: ({ signal }) =>
      auditApi.list<AuditListResponse>(
        {
          limit: AUDIT_LIST_LIMIT,
          offset: 0,
          include_archived: true,
        },
        signal,
      ),

    staleTime: 30_000,
  });

  const audits =
    auditsQuery.data?.items ?? [];

  // ----------------------------------------------------------
  // ACTIVE AUDIT
  // ----------------------------------------------------------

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
  // SERVER FILTERS
  // ----------------------------------------------------------

  const normalizedSearch =
    filters.search.trim();

  const normalizedPageId =
    filters.pageId.trim();

  const normalizedStatus =
    filters.httpStatus.trim() === ''
      ? undefined
      : Number(filters.httpStatus);

  const invalidStatus =
    normalizedStatus !== undefined &&
    (
      !Number.isInteger(normalizedStatus) ||
      normalizedStatus < 100 ||
      normalizedStatus > 599
    );

  const serverQuery = useMemo(
    (): QueryParams => ({
      search:
        normalizedSearch || undefined,

      page_id:
        normalizedPageId || undefined,

      alt_state:
        filters.alt === 'all'
          ? undefined
          : filters.alt,

      http_status:
        normalizedStatus,

      sort_by: sortBy,
      sort_order: sortOrder,

      limit,
      offset,
    }),
    [
      normalizedSearch,
      normalizedPageId,
      filters.alt,
      normalizedStatus,
      sortBy,
      sortOrder,
      limit,
      offset,
    ],
  );

  // ----------------------------------------------------------
  // IMAGE INVENTORY QUERY
  // ----------------------------------------------------------

  const imagesQuery = useQuery({
    queryKey: [
      ...QUERY_KEY,
      activeAuditId,
      serverQuery,
    ],

    queryFn: ({ signal }) =>
      apiRequest<ImageListResponse>(
        `/audits/${encodeURIComponent(activeAuditId)}/images`,
        {
          method: 'GET',
          query: serverQuery,
          signal,
        },
      ),

    enabled: Boolean(
      activeAuditId && !invalidStatus,
    ),

    staleTime: 10_000,

    placeholderData: (previousData) =>
      previousData,
  });

  const serverImages =
    imagesQuery.data?.items ?? [];

  // ----------------------------------------------------------
  // CLIENT STATUS FILTER
  // ----------------------------------------------------------

  const displayedImages = useMemo(
    () =>
      filterByStatus(
        serverImages,
        filters.status,
      ),
    [
      serverImages,
      filters.status,
    ],
  );

  // ----------------------------------------------------------
  // PAGE METRICS
  // ----------------------------------------------------------

  const metrics = useMemo(() => {
    const current = displayedImages;

    return {
      total: current.length,

      missingAlt: current.filter(
        (image) =>
          getAltState(image) === 'missing',
      ).length,

      emptyAlt: current.filter(
        (image) =>
          getAltState(image) === 'empty',
      ).length,

      presentAlt: current.filter(
        (image) =>
          getAltState(image) === 'present',
      ).length,

      unknownAlt: current.filter(
        (image) =>
          getAltState(image) === 'unknown',
      ).length,

      missingDimensions: current.filter(
        (image) =>
          (
            image.width ??
            image.declared_width ??
            image.natural_width
          ) == null ||
          (
            image.height ??
            image.declared_height ??
            image.natural_height
          ) == null,
      ).length,

      lazyLoaded: current.filter(
        (image) =>
          image.loading?.toLowerCase() === 'lazy',
      ).length,

      responsive: current.filter(
        (image) =>
          getSrcsetCandidates(image).length > 0,
      ).length,

      observedErrors: current.filter(
        (image) =>
          getHttpStatusState(image) === 'error',
      ).length,

      unknownStatus: current.filter(
        (image) =>
          getHttpStatusState(image) === 'unknown',
      ).length,

      oversized: current.filter(
        (image) =>
          image.oversized_image === true,
      ).length,
    };
  }, [displayedImages]);

  // ----------------------------------------------------------
  // AUDIT SELECTION
  // ----------------------------------------------------------

  const handleAuditChange = useCallback(
    (auditId: string) => {
      setSelectedAuditId(auditId);
      setOffset(0);
      setSelectedImage(null);

      try {
        if (auditId) {
          window.localStorage.setItem(
            SELECTED_AUDIT_STORAGE_KEY,
            auditId,
          );
        } else {
          window.localStorage.removeItem(
            SELECTED_AUDIT_STORAGE_KEY,
          );
        }
      } catch {
        // Component state retains the selection.
      }

      window.dispatchEvent(
        new CustomEvent(
          AUDIT_SELECTION_EVENT,
          {
            detail: {
              auditId,
            },
          },
        ),
      );
    },
    [],
  );

  // ----------------------------------------------------------
  // FILTER CHANGE
  // ----------------------------------------------------------

  const handleFilterChange = useCallback(
    (nextFilters: ImageFilters) => {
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
      pageId: '',
      alt: 'all',
      httpStatus: '',
      status: 'all',
    });

    setOffset(0);
  }, []);

  // ----------------------------------------------------------
  // SORTING
  // ----------------------------------------------------------

  const handleSort = useCallback(
    (column: SortColumn) => {
      if (
        !IMAGE_SORT_COLUMNS.includes(column)
      ) {
        return;
      }

      if (sortBy === column) {
        setSortOrder((current) =>
          current === 'asc'
            ? 'desc'
            : 'asc',
        );
      } else {
        setSortBy(column);
        setSortOrder('asc');
      }

      setOffset(0);
    },
    [sortBy],
  );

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
  // FILTER COUNT
  // ----------------------------------------------------------

  const activeFilterCount =
    (normalizedSearch ? 1 : 0) +
    (normalizedPageId ? 1 : 0) +
    (normalizedStatus !== undefined ? 1 : 0) +
    (filters.alt === 'all' ? 0 : 1) +
    (filters.status === 'all' ? 0 : 1);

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
  // AUDIT LIST ERROR
  // ----------------------------------------------------------

  if (
    auditsQuery.isError &&
    !auditsQuery.data
  ) {
    return (
      <main className="mx-auto w-full max-w-[1600px] space-y-5 p-5 sm:p-6 lg:p-8">
        <header>
          <h1 className="text-2xl font-semibold text-slate-900">
            Images
          </h1>

          <p className="mt-1 text-xs text-slate-500">
            Inspect image resources, alternative text and image metadata.
          </p>
        </header>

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
  // MAIN RENDER
  // ----------------------------------------------------------

  return (
    <main className="mx-auto w-full max-w-[1600px] space-y-6 p-5 sm:p-6 lg:p-8">

      {/* HEADER */}

      <header className="flex flex-col justify-between gap-4 sm:flex-row sm:items-start">
        <div className="flex items-center gap-3">
          <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-blue-50 text-blue-600">
            <ImageIcon size={20} />
          </div>

          <div>
            <h1 className="text-2xl font-semibold tracking-tight text-slate-900">
              Images
            </h1>

            <p className="mt-1 text-xs text-slate-500">
              Inspect image resources, alternative text, dimensions and image metadata.
            </p>
          </div>
        </div>

        <button
          type="button"
          onClick={handleRefresh}
          disabled={
            !activeAuditId ||
            imagesQuery.isFetching
          }
          className="inline-flex h-9 items-center justify-center gap-2 rounded-lg border border-slate-200 bg-white px-3 text-xs font-medium text-slate-600 hover:bg-slate-50 disabled:cursor-not-allowed disabled:opacity-50"
        >
          <RefreshCw
            size={14}
            className={
              imagesQuery.isFetching
                ? 'animate-spin'
                : ''
            }
          />

          Refresh images
        </button>
      </header>

      {/* AUDIT SELECTOR */}

      <section className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
        <SectionHeader
          title="Selected audit"
          description="Image records are retrieved from the selected audit's saved SQLite image table."
        />

        {audits.length === 0 ? (
          <EmptyState
            title="No saved audits available"
            description="Create or run an audit before inspecting image records."
          />
        ) : (
          <div className="grid grid-cols-1 gap-4 lg:grid-cols-[1fr_auto] lg:items-end">
            <div>
              <label
                htmlFor="images-audit-select"
                className="mb-2 block text-xs font-semibold text-slate-700"
              >
                Website audit
              </label>

              <select
                id="images-audit-select"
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

            <span className="rounded-full bg-slate-100 px-3 py-1 text-[10px] font-medium text-slate-600">
              {selectedAudit.status
                ? formatLabel(selectedAudit.status)
                : 'Status unavailable'}
            </span>
          </div>
        )}
      </section>

      {/* NO AUDITS */}

      {audits.length === 0 && (
        <EmptyState
          title="No image data to display"
          description="Image records become available after image extraction results have been persisted to the audit database."
        />
      )}

      {/* ACTIVE AUDIT */}

      {activeAuditId && (
        <>
          {/* METRICS */}

          <section>
            <SectionHeader
              title="Image inventory"
              description="These counts describe the currently loaded and filtered page of image records, not guaranteed audit-wide totals."
            />

            <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
              <MetricCard
                label="Matching image records"
                value={
                  imagesQuery.isLoading &&
                  !imagesQuery.data
                    ? '...'
                    : formatNumber(metrics.total)
                }
                description="Image records currently visible after filters."
                icon={<ImageIcon size={20} />}
              />

              <MetricCard
                label="Missing alt text"
                value={formatNumber(metrics.missingAlt)}
                description="Images with an explicitly missing alt attribute."
                icon={<AlertCircle size={20} />}
                variant="red"
              />

              <MetricCard
                label="Empty alt text"
                value={formatNumber(metrics.emptyAlt)}
                description="Images with an explicitly empty alt attribute."
                icon={<Info size={20} />}
                variant="amber"
              />

              <MetricCard
                label="Populated alt text"
                value={formatNumber(metrics.presentAlt)}
                description="Images with non-empty alternative text."
                icon={<CheckCircle2 size={20} />}
                variant="green"
              />

              <MetricCard
                label="Missing dimensions"
                value={formatNumber(metrics.missingDimensions)}
                description="Records without both known width and height."
                icon={<Activity size={20} />}
                variant="amber"
              />

              <MetricCard
                label="Lazy-loaded images"
                value={formatNumber(metrics.lazyLoaded)}
                description="Records with loading='lazy'."
                icon={<Globe size={20} />}
              />

              <MetricCard
                label="Responsive images"
                value={formatNumber(metrics.responsive)}
                description="Records with responsive source candidates."
                icon={<FileImage size={20} />}
                variant="purple"
              />

              <MetricCard
                label="Observed HTTP errors"
                value={formatNumber(metrics.observedErrors)}
                description="Image records with an observed HTTP error status."
                icon={<AlertCircle size={20} />}
                variant="red"
              />
            </div>
          </section>

          {/* FILTERS */}

          <FilterBar
            filters={filters}
            onChange={handleFilterChange}
            onClear={handleClearFilters}
          />

          {/* STATUS VALIDATION */}

          {invalidStatus && (
            <InlineError
              title="Invalid HTTP status"
              message="The image HTTP status must be a whole number between 100 and 599."
            />
          )}

          {/* IMAGE INVENTORY */}

          {!invalidStatus && (
            <section className="overflow-hidden rounded-xl border border-slate-200 bg-white shadow-sm">
              <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-200 p-4">
                <div>
                  <h2 className="text-sm font-semibold text-slate-900">
                    Image records
                  </h2>

                  <p className="mt-1 text-[10px] text-slate-500">
                    Each stored image occurrence is displayed as its own record.
                  </p>
                </div>

                <div className="flex flex-wrap items-center gap-2">
                  {activeFilterCount > 0 && (
                    <span className="rounded-full bg-blue-50 px-2.5 py-1 text-[10px] font-semibold text-blue-700">
                      {activeFilterCount} active filters
                    </span>
                  )}

                  {imagesQuery.isFetching && (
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

              {imagesQuery.isError &&
                !imagesQuery.data && (
                  <div className="p-4">
                    <InlineError
                      title="Unable to retrieve image records"
                      message={getErrorMessage(
                        imagesQuery.error,
                      )}
                      onRetry={() => {
                        void imagesQuery.refetch();
                      }}
                    />
                  </div>
                )}

              {imagesQuery.isError &&
                imagesQuery.data && (
                  <div className="p-4">
                    <InlineError
                      title="Image inventory refresh failed"
                      message="Previous results remain visible. The latest API request failed."
                      onRetry={() => {
                        void imagesQuery.refetch();
                      }}
                    />
                  </div>
                )}

              <ImageInventoryTable
                images={displayedImages}
                loading={
                  imagesQuery.isLoading &&
                  !imagesQuery.data
                }
                selectedImageId={
                  selectedImage?.image_id ?? ''
                }
                sortBy={sortBy}
                sortOrder={sortOrder}
                onSort={handleSort}
                onSelect={setSelectedImage}
              />

              {imagesQuery.data && (
                <Pagination
                  total={imagesQuery.data.total}
                  limit={limit}
                  offset={offset}
                  onPageChange={setOffset}
                  onPageSizeChange={
                    handlePageSizeChange
                  }
                  disabled={imagesQuery.isFetching}
                />
              )}
            </section>
          )}

          {/* DATA AVAILABILITY */}

          <section className="rounded-xl border border-blue-200 bg-blue-50/50 p-4">
            <div className="flex items-start gap-3">
              <Info
                size={16}
                className="mt-0.5 shrink-0 text-blue-600"
              />

              <div>
                <h3 className="text-xs font-semibold text-blue-900">
                  Image data availability
                </h3>

                <p className="mt-1 text-[11px] leading-5 text-blue-800">
                  The image extractor can produce additional information
                  such as natural dimensions, image hashes, responsive
                  candidates and file metadata. These details are displayed
                  when they exist in the saved image payload. An unavailable
                  field is not interpreted as a failed image check.
                </p>
              </div>
            </div>
          </section>

          {/* STATUS INTERPRETATION */}

          <section className="rounded-xl border border-slate-200 bg-white p-4">
            <div className="flex items-start gap-3">
              <ShieldCheck
                size={16}
                className="mt-0.5 shrink-0 text-slate-500"
              />

              <div>
                <h3 className="text-xs font-semibold text-slate-800">
                  Image status interpretation
                </h3>

                <p className="mt-1 text-[11px] leading-5 text-slate-500">
                  HTTP errors are displayed only when an image HTTP status
                  was actually observed. Unknown status does not mean the
                  image is broken. Missing alt and empty alt are separate
                  classifications; an empty alt can be intentional for
                  decorative images.
                </p>
              </div>
            </div>
          </section>
        </>
      )}

      {/* DETAIL PANEL */}

      {selectedImage && activeAuditId && (
        <ImageDetailPanel
          auditId={activeAuditId}
          image={selectedImage}
          onClose={() => setSelectedImage(null)}
        />
      )}

      {/* FOOTER */}

      <footer className="flex flex-wrap items-center justify-between gap-2 border-t border-slate-200 pt-4">
        <div className="flex items-center gap-2 text-[10px] text-slate-400">
          <ShieldCheck size={13} />

          <span>
            Image records are read from the local audit archive.
          </span>
        </div>

        <span className="text-[10px] text-slate-400">
          Image inventory · Alt text · Dimensions · Resources
        </span>
      </footer>
    </main>
  );
}

export default ImagesPage;
