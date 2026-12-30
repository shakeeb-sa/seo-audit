
/**
 * SEO Auditor — Content Dashboard
 *
 * File:
 * frontend/src/features/content/ContentPage.tsx
 *
 * Backend integration:
 * - extraction/content.py
 * - analysis/content_analysis.py
 * - api/routes/pages.py
 * - storage/repositories/pages.py
 *
 * Existing API:
 * GET /api/audits
 * GET /api/audits/{audit_id}/pages
 * GET /api/audits/{audit_id}/pages/{page_id}/content
 *
 * Design:
 * - Server-side page pagination and search.
 * - On-demand content inspection.
 * - Source and rendered content support.
 * - No invented API endpoints.
 * - No fabricated content metrics.
 */

import {
  useCallback,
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
  BookOpen,
  CheckCircle2,
  ChevronLeft,
  ChevronRight,
  ChevronsLeft,
  ChevronsRight,
  Clock,
  Code2,
  FileText,
  Globe,
  Hash,
  Info,
  Languages,
  Loader2,
  RefreshCw,
  Search,
  ShieldCheck,
  Type,
  X,
} from 'lucide-react';

import {
  auditApi,
  pageApi,
  type QueryParams,
} from '../../lib/api-client';

// ============================================================
// CONSTANTS
// ============================================================

const QUERY_KEY = ['content-dashboard'] as const;

const DEFAULT_PAGE_SIZE = 50;

const MAX_PAGE_SIZE = 1000;

const PAGE_SIZE_OPTIONS = [
  25,
  50,
  100,
  250,
  500,
  1000,
] as const;

type SortColumn =
  | 'requested_url'
  | 'word_count'
  | 'http_status'
  | 'response_time_ms'
  | 'created_at';

type SortOrder = 'asc' | 'desc';

type UnknownRecord = Record<string, unknown>;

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

interface PageRecord {
  page_id: string;
  audit_id?: string;

  requested_url?: string | null;
  normalized_url?: string | null;
  final_url?: string | null;

  page_type?: string | null;

  http_status?: number | null;
  content_type?: string | null;

  response_bytes?: number | null;
  response_time_ms?: number | null;

  depth?: number | null;

  indexability?: string | null;
  is_indexable?: boolean | null;

  canonical_url?: string | null;

  title?: string | null;
  meta_description?: string | null;
  h1?: string | null;

  word_count?: number | null;

  extraction_state?: unknown;

  first_seen_at?: string | null;
  fetched_at?: string | null;
  created_at?: string | null;
  updated_at?: string | null;

  [key: string]: unknown;
}

interface PageListResponse {
  audit_id: string;
  items: PageRecord[];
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

interface PageContentResponse {
  audit_id: string;
  page_id: string;
  requested_url?: string | null;
  content: UnknownRecord;
}

interface ContentFilters {
  search: string;
  minimumWords: string;
  maximumWords: string;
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

function asRecord(
  value: unknown,
): UnknownRecord {
  return isRecord(value) ? value : {};
}

function getValue(
  record: UnknownRecord,
  ...keys: string[]
): unknown {
  for (const key of keys) {
    if (
      Object.prototype.hasOwnProperty.call(
        record,
        key,
      )
    ) {
      return record[key];
    }
  }

  return undefined;
}

function getString(
  value: unknown,
): string | null {
  if (
    typeof value === 'string' &&
    value.trim()
  ) {
    return value;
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
    value === null ||
    value === undefined ||
    !Number.isFinite(value)
  ) {
    return '—';
  }

  return new Intl.NumberFormat().format(value);
}

function formatBytes(
  value: number | null | undefined,
): string {
  if (
    value === null ||
    value === undefined ||
    !Number.isFinite(value) ||
    value < 0
  ) {
    return 'Unknown';
  }

  if (value < 1024) {
    return `${value} B`;
  }

  const units = [
    'KB',
    'MB',
    'GB',
  ];

  let size = value / 1024;
  let index = 0;

  while (
    size >= 1024 &&
    index < units.length - 1
  ) {
    size /= 1024;
    index += 1;
  }

  return `${size.toFixed(2)} ${units[index]}`;
}

function formatPercent(
  value: unknown,
): string {
  const number = getNumber(value);

  if (number === null) {
    return 'Not available';
  }

  return `${number.toFixed(2)}%`;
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

function getPageUrl(
  page: PageRecord,
): string {
  return (
    page.final_url ??
    page.normalized_url ??
    page.requested_url ??
    'URL unavailable'
  );
}

function getWordCount(
  page: PageRecord,
): number | null {
  return getNumber(page.word_count);
}

function getPageTitle(
  page: PageRecord,
): string {
  return (
    page.title ??
    page.h1 ??
    'Untitled page'
  );
}

function getWordCategory(
  count: number | null,
): string {
  if (count === null) {
    return 'Unknown';
  }

  if (count === 0) {
    return 'No recorded words';
  }

  if (count < 100) {
    return 'Very short';
  }

  if (count < 300) {
    return 'Short';
  }

  if (count < 1000) {
    return 'Moderate';
  }

  return 'Long';
}

function getHttpStatusState(
  status: number | null | undefined,
): 'success' | 'redirect' | 'error' | 'unknown' {
  if (typeof status !== 'number') {
    return 'unknown';
  }

  if (status >= 200 && status < 300) {
    return 'success';
  }

  if (status >= 300 && status < 400) {
    return 'redirect';
  }

  if (status >= 400) {
    return 'error';
  }

  return 'unknown';
}

function getHttpClasses(
  state: string,
): string {
  if (state === 'success') {
    return 'bg-green-50 text-green-700 ring-green-200';
  }

  if (state === 'redirect') {
    return 'bg-amber-50 text-amber-700 ring-amber-200';
  }

  if (state === 'error') {
    return 'bg-red-50 text-red-700 ring-red-200';
  }

  return 'bg-slate-100 text-slate-600 ring-slate-200';
}

function getWordClasses(
  count: number | null,
): string {
  if (count === null) {
    return 'bg-slate-100 text-slate-600';
  }

  if (count < 100) {
    return 'bg-amber-50 text-amber-700';
  }

  return 'bg-blue-50 text-blue-700';
}

// ============================================================
// CONTENT DATA NORMALIZATION
// ============================================================

interface NormalizedContent {
  content: UnknownRecord;

  extractionResults: UnknownRecord;

  sourceData: UnknownRecord;
  renderedData: UnknownRecord;

  source: UnknownRecord;
  rendered: UnknownRecord;

  summary: UnknownRecord;

  sourceSummary: UnknownRecord;
  renderedSummary: UnknownRecord;

  differences: UnknownRecord;

  diagnostics: unknown[];

  mainText: string;
  visibleText: string;
  hiddenText: string;

  textBlocks: unknown[];
}

function normalizeContent(
  input: unknown,
): NormalizedContent {
  const response = asRecord(input);

  const content = asRecord(
    response.content,
  );

  const extractionResults = asRecord(
    content.extraction_results,
  );

  const sourceData = asRecord(
    getValue(
      extractionResults,
      'source',
    ),
  );

  const renderedData = asRecord(
    getValue(
      extractionResults,
      'rendered',
    ),
  );

  const sourceContent = asRecord(
    sourceData.content,
  );

  const renderedContent = asRecord(
    renderedData.content,
  );

  const source = asRecord(
    sourceContent.source ??
    sourceContent,
  );

  const rendered = asRecord(
    renderedContent.rendered ??
    renderedContent.source ??
    renderedContent,
  );

  const summary = asRecord(
    content.extraction_summary ??
    sourceContent.summary ??
    sourceContent.summary_data,
  );

  const sourceSummary = asRecord(
    source.visible_statistics,
  );

  const renderedSummary = asRecord(
    rendered.visible_statistics,
  );

  const differences = asRecord(
    sourceContent.source_rendered_differences ??
    content.source_rendered_differences ??
    extractionResults.source_rendered_differences,
  );

  const diagnosticsValue =
    content.diagnostics ??
    source.diagnostics ??
    [];

  const diagnostics = Array.isArray(
    diagnosticsValue,
  )
    ? diagnosticsValue
    : [];

  const mainText =
    getString(
      source.main_content_text,
    ) ??
    getString(
      content.main_content_text,
    ) ??
    getString(
      content.main_content,
    ) ??
    '';

  const visibleText =
    getString(source.visible_text) ??
    getString(content.visible_text) ??
    '';

  const hiddenText =
    getString(source.hidden_text) ??
    getString(content.hidden_text) ??
    '';

  const blocksValue =
    source.text_blocks ??
    content.text_blocks ??
    [];

  const textBlocks = Array.isArray(
    blocksValue,
  )
    ? blocksValue
    : [];

  return {
    content,
    extractionResults,

    sourceData,
    renderedData,

    source,
    rendered,

    summary,
    sourceSummary,
    renderedSummary,

    differences,

    diagnostics,

    mainText,
    visibleText,
    hiddenText,

    textBlocks,
  };
}

function getStatistics(
  source: UnknownRecord,
  name: string,
): UnknownRecord {
  return asRecord(source[name]);
}

function getMetric(
  primary: UnknownRecord,
  secondary: UnknownRecord,
  key: string,
): number | null {
  return (
    getNumber(primary[key]) ??
    getNumber(secondary[key])
  );
}

function getReadability(
  content: NormalizedContent,
): UnknownRecord {
  return asRecord(
    content.source.readability ??
    content.content.readability,
  );
}

function getLanguage(
  content: NormalizedContent,
): UnknownRecord {
  return asRecord(
    content.source.language ??
    content.content.language ??
    content.summary.language,
  );
}

function getTextHtmlRatio(
  content: NormalizedContent,
): UnknownRecord {
  return asRecord(
    content.source.text_html_ratio ??
    content.content.text_html_ratio,
  );
}

function getContentConfidence(
  content: NormalizedContent,
): number | null {
  return (
    getNumber(
      content.source.extraction_confidence,
    ) ??
    getNumber(
      content.summary.extraction_confidence,
    )
  );
}

// ============================================================
// BADGES
// ============================================================

function HttpBadge({
  status,
}: {
  status?: number | null;
}) {
  const state = getHttpStatusState(status);

  return (
    <span
      className={[
        'inline-flex items-center rounded-full px-2.5 py-1',
        'text-[10px] font-semibold ring-1 ring-inset',
        getHttpClasses(state),
      ].join(' ')}
    >
      {status ?? 'Unknown'}
    </span>
  );
}

function WordBadge({
  count,
}: {
  count: number | null;
}) {
  return (
    <span
      className={[
        'inline-flex rounded-full px-2.5 py-1',
        'text-[10px] font-semibold',
        getWordClasses(count),
      ].join(' ')}
    >
      {formatNumber(count)}
    </span>
  );
}

function StateBadge({
  value,
}: {
  value: unknown;
}) {
  if (
    typeof value !== 'string' ||
    !value.trim()
  ) {
    return (
      <span className="text-[10px] text-slate-400">
        Unknown
      </span>
    );
  }

  return (
    <span className="inline-flex rounded-full bg-slate-100 px-2.5 py-1 text-[10px] font-medium text-slate-600">
      {formatLabel(value)}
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
// ERROR STATE
// ============================================================

function InlineError({
  title,
  message,
  onRetry,
}: {
  title: string;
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
        {icon ?? <FileText size={22} />}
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
// FILTER BAR
// ============================================================

function FilterBar({
  filters,
  onChange,
  onClear,
}: {
  filters: ContentFilters;
  onChange: (filters: ContentFilters) => void;
  onClear: () => void;
}) {
  const update = (
    key: keyof ContentFilters,
    value: string,
  ) => {
    onChange({
      ...filters,
      [key]: value,
    });
  };

  const activeCount =
    (filters.search.trim() ? 1 : 0) +
    (filters.minimumWords ? 1 : 0) +
    (filters.maximumWords ? 1 : 0);

  return (
    <section className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
      <div className="mb-4 flex items-center justify-between gap-3">
        <div className="flex items-center gap-2">
          <Search
            size={15}
            className="text-slate-500"
          />

          <h3 className="text-xs font-semibold text-slate-800">
            Content search and filters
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

      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 xl:grid-cols-4">
        <div className="sm:col-span-2">
          <label
            htmlFor="content-search"
            className="mb-1.5 block text-[10px] font-semibold text-slate-500"
          >
            Search pages
          </label>

          <div className="relative">
            <Search
              size={15}
              className="absolute left-3 top-1/2 -translate-y-1/2 text-slate-400"
            />

            <input
              id="content-search"
              type="search"
              maxLength={500}
              value={filters.search}
              onChange={(event) =>
                update('search', event.target.value)
              }
              placeholder="Search URL, page title or page address..."
              className="h-10 w-full rounded-lg border border-slate-200 bg-white pl-9 pr-3 text-xs text-slate-700 outline-none placeholder:text-slate-400 focus:border-blue-400 focus:ring-2 focus:ring-blue-100"
            />
          </div>
        </div>

        <div>
          <label
            htmlFor="content-min-words"
            className="mb-1.5 block text-[10px] font-semibold text-slate-500"
          >
            Minimum words
          </label>

          <input
            id="content-min-words"
            type="number"
            min="0"
            step="1"
            value={filters.minimumWords}
            onChange={(event) =>
              update('minimumWords', event.target.value)
            }
            placeholder="Minimum"
            className="h-10 w-full rounded-lg border border-slate-200 bg-white px-3 text-xs text-slate-700 outline-none focus:border-blue-400"
          />
        </div>

        <div>
          <label
            htmlFor="content-max-words"
            className="mb-1.5 block text-[10px] font-semibold text-slate-500"
          >
            Maximum words
          </label>

          <input
            id="content-max-words"
            type="number"
            min="0"
            step="1"
            value={filters.maximumWords}
            onChange={(event) =>
              update('maximumWords', event.target.value)
            }
            placeholder="Maximum"
            className="h-10 w-full rounded-lg border border-slate-200 bg-white px-3 text-xs text-slate-700 outline-none focus:border-blue-400"
          />
        </div>
      </div>

      <p className="mt-3 text-[10px] leading-5 text-slate-400">
        Page search uses the existing backend search endpoint.
        Word-count ranges are applied to the currently fetched page.
      </p>
    </section>
  );
}

// ============================================================
// CONTENT INVENTORY TABLE
// ============================================================

function ContentInventoryTable({
  pages,
  loading,
  selectedPageId,
  sortBy,
  sortOrder,
  onSort,
  onSelect,
}: {
  pages: PageRecord[];
  loading: boolean;
  selectedPageId: string;
  sortBy: SortColumn;
  sortOrder: SortOrder;
  onSort: (column: SortColumn) => void;
  onSelect: (page: PageRecord) => void;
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

  if (pages.length === 0) {
    return (
      <EmptyState
        title="No matching pages"
        description="No pages match the current search or word-count filters. Try clearing the filters."
      />
    );
  }

  return (
    <div className="overflow-x-auto">
      <table className="w-full min-w-[1050px] border-collapse text-left">
        <thead>
          <tr className="border-b border-slate-200 bg-slate-50/80">
            <th className="px-4 py-3">
              <SortHeader
                label="Page URL"
                column="requested_url"
                activeColumn={sortBy}
                sortOrder={sortOrder}
                onSort={onSort}
              />
            </th>

            <th className="px-4 py-3">
              Page title
            </th>

            <th className="px-4 py-3">
              <SortHeader
                label="Word count"
                column="word_count"
                activeColumn={sortBy}
                sortOrder={sortOrder}
                onSort={onSort}
              />
            </th>

            <th className="px-4 py-3">
              Content length
            </th>

            <th className="px-4 py-3">
              <SortHeader
                label="HTTP status"
                column="http_status"
                activeColumn={sortBy}
                sortOrder={sortOrder}
                onSort={onSort}
              />
            </th>

            <th className="px-4 py-3">
              Page type
            </th>

            <th className="px-4 py-3">
              Details
            </th>
          </tr>
        </thead>

        <tbody className="divide-y divide-slate-100">
          {pages.map((page) => {
            const wordCount = getWordCount(page);

            return (
              <tr
                key={page.page_id}
                className={[
                  'transition-colors hover:bg-slate-50',
                  selectedPageId === page.page_id
                    ? 'bg-blue-50/60'
                    : '',
                ].join(' ')}
              >
                <td className="max-w-[300px] px-4 py-3">
                  <button
                    type="button"
                    onClick={() => onSelect(page)}
                    title={getPageUrl(page)}
                    className="block max-w-full truncate text-left text-xs font-semibold text-blue-700 hover:underline"
                  >
                    {getPageUrl(page)}
                  </button>

                  <p className="mt-1 truncate text-[10px] text-slate-400">
                    ID: {page.page_id}
                  </p>
                </td>

                <td className="max-w-[220px] px-4 py-3">
                  <p
                    className="truncate text-xs text-slate-700"
                    title={getPageTitle(page)}
                  >
                    {getPageTitle(page)}
                  </p>

                  <p className="mt-1 truncate text-[10px] text-slate-400">
                    {page.h1 ?? 'H1 unavailable'}
                  </p>
                </td>

                <td className="px-4 py-3">
                  <WordBadge count={wordCount} />
                </td>

                <td className="px-4 py-3 text-xs text-slate-600">
                  {getWordCategory(wordCount)}
                </td>

                <td className="px-4 py-3">
                  <HttpBadge status={page.http_status} />
                </td>

                <td className="px-4 py-3 text-xs text-slate-600">
                  {page.page_type
                    ? formatLabel(page.page_type)
                    : 'Unknown'}
                </td>

                <td className="px-4 py-3">
                  <button
                    type="button"
                    onClick={() => onSelect(page)}
                    aria-label={`Inspect content for ${getPageUrl(page)}`}
                    className="inline-flex h-8 items-center gap-1.5 rounded-lg border border-slate-200 px-2.5 text-[10px] font-semibold text-slate-600 hover:border-blue-200 hover:bg-blue-50 hover:text-blue-700"
                  >
                    <BookOpen size={13} />
                    Inspect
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
          pages
        </p>

        <div className="flex items-center gap-2">
          <label
            htmlFor="content-page-size"
            className="text-[10px] text-slate-500"
          >
            Per page
          </label>

          <select
            id="content-page-size"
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
    <div className="grid grid-cols-1 gap-1 border-b border-slate-100 py-3 sm:grid-cols-[190px_1fr] sm:gap-3">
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
// TEXT PREVIEW
// ============================================================

function TextPreview({
  title,
  text,
  emptyMessage,
  maxHeight = 'max-h-80',
}: {
  title: string;
  text: string;
  emptyMessage: string;
  maxHeight?: string;
}) {
  return (
    <section className="mt-5">
      <h3 className="mb-2 text-xs font-semibold text-slate-800">
        {title}
      </h3>

      {text ? (
        <pre
          className={[
            'overflow-auto whitespace-pre-wrap break-words',
            'rounded-xl border border-slate-200 bg-slate-50',
            'p-4 text-[11px] leading-6 text-slate-700',
            maxHeight,
          ].join(' ')}
        >
          {text}
        </pre>
      ) : (
        <div className="rounded-xl border border-dashed border-slate-200 p-4 text-xs text-slate-400">
          {emptyMessage}
        </div>
      )}
    </section>
  );
}

// ============================================================
// STATISTICS PANEL
// ============================================================

function StatisticsPanel({
  statistics,
}: {
  statistics: UnknownRecord;
}) {
  const rows = [
    ['Words', 'word_count'],
    ['Characters', 'character_count'],
    ['Characters without spaces', 'character_count_without_spaces'],
    ['Sentences', 'sentence_count'],
    ['Paragraphs', 'paragraph_count'],
    ['Average word length', 'average_word_length'],
    ['Average sentence length', 'average_sentence_length'],
  ] as const;

  return (
    <div className="overflow-hidden rounded-xl border border-slate-200">
      <div className="border-b border-slate-200 bg-slate-50 px-4 py-3">
        <h4 className="text-xs font-semibold text-slate-700">
          Text statistics
        </h4>
      </div>

      <div className="divide-y divide-slate-100">
        {rows.map(([label, key]) => (
          <div
            key={key}
            className="flex items-center justify-between gap-3 px-4 py-3"
          >
            <span className="text-[11px] text-slate-500">
              {label}
            </span>

            <span className="text-xs font-semibold tabular-nums text-slate-800">
              {formatNumber(
                getNumber(statistics[key]),
              )}
            </span>
          </div>
        ))}
      </div>
    </div>
  );
}

// ============================================================
// CONTENT BLOCKS TABLE
// ============================================================

function ContentBlocksTable({
  blocks,
}: {
  blocks: unknown[];
}) {
  if (blocks.length === 0) {
    return (
      <EmptyState
        title="No text blocks recorded"
        description="The extracted content record does not contain individual paragraph or DOM text-block observations."
        icon={<Type size={22} />}
      />
    );
  }

  return (
    <div className="overflow-x-auto rounded-xl border border-slate-200">
      <table className="w-full min-w-[750px] text-left">
        <thead>
          <tr className="border-b border-slate-200 bg-slate-50">
            <th className="px-3 py-3 text-[10px] font-semibold uppercase text-slate-500">
              Element
            </th>

            <th className="px-3 py-3 text-[10px] font-semibold uppercase text-slate-500">
              Text
            </th>

            <th className="px-3 py-3 text-[10px] font-semibold uppercase text-slate-500">
              Words
            </th>

            <th className="px-3 py-3 text-[10px] font-semibold uppercase text-slate-500">
              Region
            </th>

            <th className="px-3 py-3 text-[10px] font-semibold uppercase text-slate-500">
              Visibility
            </th>
          </tr>
        </thead>

        <tbody className="divide-y divide-slate-100">
          {blocks.map((item, index) => {
            const block = asRecord(item);

            const text =
              getString(block.text) ?? '';

            return (
              <tr key={index}>
                <td className="px-3 py-3 text-xs font-semibold text-slate-700">
                  {String(
                    block.tag_name ?? 'Unknown',
                  )}
                </td>

                <td className="max-w-[360px] px-3 py-3">
                  <p
                    className="line-clamp-3 text-[11px] leading-5 text-slate-600"
                    title={text}
                  >
                    {text || 'Empty text'}
                  </p>

                  <p className="mt-1 text-[10px] text-slate-400">
                    {String(
                      block.dom_path ?? 'DOM path unavailable',
                    )}
                  </p>
                </td>

                <td className="px-3 py-3 text-xs tabular-nums text-slate-600">
                  {formatNumber(
                    getNumber(block.word_count),
                  )}
                </td>

                <td className="px-3 py-3 text-[10px] text-slate-600">
                  {String(
                    block.region ?? 'Unknown',
                  )}
                </td>

                <td className="px-3 py-3">
                  {block.hidden === true ? (
                    <span className="rounded-full bg-amber-50 px-2 py-1 text-[10px] text-amber-700">
                      Hidden
                    </span>
                  ) : block.hidden === false ? (
                    <span className="rounded-full bg-green-50 px-2 py-1 text-[10px] text-green-700">
                      Visible
                    </span>
                  ) : (
                    <span className="text-[10px] text-slate-400">
                      Unknown
                    </span>
                  )}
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
// READABILITY PANEL
// ============================================================

function ReadabilityPanel({
  readability,
}: {
  readability: UnknownRecord;
}) {
  const entries = Object.entries(
    readability,
  );

  if (entries.length === 0) {
    return (
      <EmptyState
        title="Readability metrics unavailable"
        description="The extractor has not stored readability metrics for this content record."
        icon={<BookOpen size={22} />}
      />
    );
  }

  return (
    <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
      {entries.map(([key, value]) => {
        const displayValue =
          typeof value === 'number'
            ? Number.isInteger(value)
              ? formatNumber(value)
              : value.toFixed(3)
            : typeof value === 'boolean'
              ? value ? 'Yes' : 'No'
              : value == null
                ? 'Unknown'
                : String(value);

        return (
          <div
            key={key}
            className="rounded-lg border border-slate-200 p-3"
          >
            <p className="text-[10px] font-medium text-slate-500">
              {formatLabel(key)}
            </p>

            <p className="mt-2 break-words text-sm font-semibold text-slate-800">
              {displayValue}
            </p>
          </div>
        );
      })}
    </div>
  );
}

// ============================================================
// DIAGNOSTICS
// ============================================================

function DiagnosticsPanel({
  diagnostics,
}: {
  diagnostics: unknown[];
}) {
  if (diagnostics.length === 0) {
    return (
      <div className="rounded-xl border border-slate-200 p-4">
        <div className="flex items-center gap-2 text-xs font-semibold text-slate-700">
          <CheckCircle2
            size={15}
            className="text-green-600"
          />

          No content diagnostics recorded
        </div>

        <p className="mt-2 text-[11px] leading-5 text-slate-500">
          This means no diagnostics were included in the returned record.
          It does not independently certify that all content checks passed.
        </p>
      </div>
    );
  }

  return (
    <div className="space-y-3">
      {diagnostics.map((item, index) => {
        const diagnostic = asRecord(item);

        const severity = String(
          diagnostic.severity ?? 'info',
        ).toLowerCase();

        const isError =
          severity === 'error' ||
          severity === 'critical';

        const isWarning =
          severity === 'warning' ||
          severity === 'warn';

        return (
          <div
            key={index}
            className="rounded-xl border border-slate-200 p-4"
          >
            <div className="flex items-start gap-3">
              <div
                className={[
                  'mt-0.5',
                  isError
                    ? 'text-red-600'
                    : isWarning
                      ? 'text-amber-600'
                      : 'text-blue-600',
                ].join(' ')}
              >
                {isError
                  ? <AlertCircle size={16} />
                  : isWarning
                    ? <Info size={16} />
                    : <Activity size={16} />}
              </div>

              <div className="min-w-0 flex-1">
                <div className="flex flex-wrap items-center gap-2">
                  <p className="text-xs font-semibold text-slate-800">
                    {String(
                      diagnostic.category ??
                      'Content diagnostic',
                    )}
                  </p>

                  <StateBadge value={severity} />
                </div>

                <p className="mt-2 text-[11px] leading-5 text-slate-600">
                  {String(
                    diagnostic.message ??
                    'No diagnostic message supplied.',
                  )}
                </p>

                {diagnostic.field_name != null && (
                  <p className="mt-2 text-[10px] text-slate-400">
                    Field: {String(diagnostic.field_name)}
                  </p>
                )}

                {diagnostic.source != null && (
                  <p className="mt-1 text-[10px] text-slate-400">
                    Source: {String(diagnostic.source)}
                  </p>
                )}

                {isRecord(diagnostic.details) && (
                  <details className="mt-3">
                    <summary className="cursor-pointer text-[10px] font-medium text-blue-600">
                      Diagnostic evidence
                    </summary>

                    <pre className="mt-2 overflow-auto whitespace-pre-wrap break-words rounded-lg bg-slate-50 p-3 text-[10px] leading-5 text-slate-600">
                      {JSON.stringify(
                        diagnostic.details,
                        null,
                        2,
                      )}
                    </pre>
                  </details>
                )}
              </div>
            </div>
          </div>
        );
      })}
    </div>
  );
}

// ============================================================
// DETAIL PANEL
// ============================================================

function ContentDetailPanel({
  auditId,
  page,
  onClose,
}: {
  auditId: string;
  page: PageRecord;
  onClose: () => void;
}) {
  const contentQuery = useQuery({
    queryKey: [
      ...QUERY_KEY,
      auditId,
      'content',
      page.page_id,
    ],

    queryFn: ({ signal }) =>
      pageApi.getContent<PageContentResponse>(
        auditId,
        page.page_id,
        signal,
      ),

    enabled: Boolean(
      auditId && page.page_id,
    ),

    staleTime: 30_000,
  });

  const normalized = useMemo(
    () =>
      normalizeContent(
        contentQuery.data,
      ),
    [contentQuery.data],
  );

  const visibleStatistics = getStatistics(
    normalized.source,
    'visible_statistics',
  );

  const mainStatistics = getStatistics(
    normalized.source,
    'main_content_statistics',
  );

  const hiddenStatistics = getStatistics(
    normalized.source,
    'hidden_statistics',
  );

  const readability = getReadability(
    normalized,
  );

  const language = getLanguage(
    normalized,
  );

  const textHtmlRatio = getTextHtmlRatio(
    normalized,
  );

  const confidence = getContentConfidence(
    normalized,
  );

  const summary = normalized.summary;

  const content = normalized.content;

  const sourceAvailable =
    normalized.source.html_available === true;

  const renderedAvailable =
    normalized.rendered.html_available === true;

  const visibleWords =
    getMetric(
      visibleStatistics,
      summary,
      'word_count',
    );

  const mainWords =
    getMetric(
      mainStatistics,
      summary,
      'main_content_word_count',
    );

  const hiddenWords =
    getMetric(
      hiddenStatistics,
      summary,
      'hidden_word_count',
    );

  const languageValue =
    getString(language.detected_language) ??
    getString(language.normalized_declared_language) ??
    getString(language.declared_language) ??
    getString(summary.detected_language) ??
    getString(summary.declared_language);

  const ratioValue =
    getValue(
      textHtmlRatio,
      'ratio_percent',
      'text_html_ratio_percent',
      'percentage',
      'percent',
    ) ??
    summary.text_html_ratio_percent;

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
        aria-labelledby="content-detail-title"
        className="flex h-full w-full max-w-4xl flex-col overflow-hidden bg-white shadow-2xl"
      >
        {/* HEADER */}

        <header className="flex items-start justify-between gap-3 border-b border-slate-200 p-5">
          <div className="min-w-0">
            <div className="flex items-center gap-2">
              <BookOpen
                size={16}
                className="text-blue-600"
              />

              <span className="text-[10px] font-semibold uppercase tracking-wide text-slate-400">
                Page content inspection
              </span>
            </div>

            <h2
              id="content-detail-title"
              className="mt-2 break-all text-sm font-semibold text-slate-900"
            >
              {getPageUrl(page)}
            </h2>

            <p className="mt-1 text-[10px] text-slate-400">
              Page ID: {page.page_id}
            </p>
          </div>

          <button
            type="button"
            onClick={onClose}
            aria-label="Close content inspection"
            className="flex h-9 w-9 shrink-0 items-center justify-center rounded-lg text-slate-500 hover:bg-slate-100"
          >
            <X size={17} />
          </button>
        </header>

        {/* CONTENT */}

        <div className="min-h-0 flex-1 overflow-y-auto p-5">
          {contentQuery.isLoading && (
            <div
              role="status"
              className="mb-4 flex items-center gap-2 rounded-lg bg-blue-50 p-3 text-xs text-blue-700"
            >
              <Loader2
                size={14}
                className="animate-spin"
              />

              Retrieving extracted page content...
            </div>
          )}

          {contentQuery.isError && (
            <div className="mb-4">
              <InlineError
                title="Unable to retrieve page content"
                message={getErrorMessage(
                  contentQuery.error,
                )}
                onRetry={() => {
                  void contentQuery.refetch();
                }}
              />
            </div>
          )}

          {contentQuery.data && (
            <>
              {/* OVERVIEW */}

              <section>
                <SectionHeader
                  title="Content overview"
                  description="Metrics taken from the saved extraction record."
                />

                <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
                  <div className="rounded-lg bg-slate-50 p-3">
                    <p className="text-[10px] text-slate-500">
                      Visible words
                    </p>

                    <p className="mt-2 text-lg font-semibold text-slate-800">
                      {formatNumber(visibleWords)}
                    </p>
                  </div>

                  <div className="rounded-lg bg-slate-50 p-3">
                    <p className="text-[10px] text-slate-500">
                      Main content words
                    </p>

                    <p className="mt-2 text-lg font-semibold text-slate-800">
                      {formatNumber(mainWords)}
                    </p>
                  </div>

                  <div className="rounded-lg bg-slate-50 p-3">
                    <p className="text-[10px] text-slate-500">
                      Hidden words
                    </p>

                    <p className="mt-2 text-lg font-semibold text-slate-800">
                      {formatNumber(hiddenWords)}
                    </p>
                  </div>

                  <div className="rounded-lg bg-slate-50 p-3">
                    <p className="text-[10px] text-slate-500">
                      Extraction confidence
                    </p>

                    <p className="mt-2 text-lg font-semibold text-slate-800">
                      {confidence === null
                        ? 'Unknown'
                        : `${(confidence * 100).toFixed(1)}%`}
                    </p>
                  </div>
                </div>
              </section>

              {/* EXTRACTION STATE */}

              <DetailSection title="Extraction information">
                <DetailRow
                  label="Extraction state"
                  value={
                    <StateBadge
                      value={content.extraction_state}
                    />
                  }
                />

                <DetailRow
                  label="Extraction states"
                  value={
                    <pre className="whitespace-pre-wrap break-words text-[10px]">
                      {JSON.stringify(
                        content.extraction_states ??
                        {},
                        null,
                        2,
                      )}
                    </pre>
                  }
                />

                <DetailRow
                  label="Extraction status"
                  value={
                    String(
                      normalized.content.extraction_status ??
                      normalized.sourceData.extraction_status ??
                      'Not recorded',
                    )
                  }
                />

                <DetailRow
                  label="Source HTML available"
                  value={sourceAvailable ? 'Yes' : 'Unknown'}
                />

                <DetailRow
                  label="Rendered HTML available"
                  value={renderedAvailable ? 'Yes' : 'Unknown'}
                />

                <DetailRow
                  label="Extraction method"
                  value={
                    String(
                      normalized.source.extraction_method ??
                      summary.extraction_method ??
                      'Not recorded',
                    )
                  }
                />

                <DetailRow
                  label="Extraction confidence"
                  value={
                    confidence === null
                      ? 'Unknown'
                      : `${(confidence * 100).toFixed(2)}%`
                  }
                />

                <DetailRow
                  label="Extraction DOM path"
                  value={
                    String(
                      normalized.source.extraction_dom_path ??
                      'Not recorded',
                    )
                  }
                />

                <DetailRow
                  label="Fallback used"
                  value={
                    typeof normalized.source.fallback_used === 'boolean'
                      ? normalized.source.fallback_used
                        ? 'Yes'
                        : 'No'
                      : 'Unknown'
                  }
                />
              </DetailSection>

              {/* TEXT STATISTICS */}

              <section className="mt-6">
                <SectionHeader
                  title="Visible content statistics"
                  description="Statistics calculated from extracted visible page text."
                />

                <StatisticsPanel
                  statistics={visibleStatistics}
                />
              </section>

              <section className="mt-6">
                <SectionHeader
                  title="Main content statistics"
                  description="Statistics for the primary extracted content."
                />

                <StatisticsPanel
                  statistics={mainStatistics}
                />
              </section>

              <section className="mt-6">
                <SectionHeader
                  title="Hidden content statistics"
                  description="Descriptive statistics for separately extracted hidden text."
                />

                <StatisticsPanel
                  statistics={hiddenStatistics}
                />
              </section>

              {/* CONTENT TEXT */}

              <TextPreview
                title="Main extracted content"
                text={normalized.mainText}
                emptyMessage="No main content text was included in this extraction record."
                maxHeight="max-h-[500px]"
              />

              <TextPreview
                title="Visible page text"
                text={normalized.visibleText}
                emptyMessage="Visible text is unavailable in the saved record."
              />

              <TextPreview
                title="Hidden page text"
                text={normalized.hiddenText}
                emptyMessage="No separate hidden text was included in the saved record."
              />

              {/* TEXT BLOCKS */}

              <section className="mt-6">
                <SectionHeader
                  title="Content blocks"
                  description={`${formatNumber(normalized.textBlocks.length)} recorded text-block occurrences.`}
                />

                <ContentBlocksTable
                  blocks={normalized.textBlocks}
                />
              </section>

              {/* READABILITY */}

              <section className="mt-6">
                <SectionHeader
                  title="Readability analysis"
                  description="Only metrics actually returned by the extractor are displayed."
                />

                <ReadabilityPanel
                  readability={readability}
                />
              </section>

              {/* LANGUAGE */}

              <DetailSection title="Language information">
                <DetailRow
                  label="Detected language"
                  value={
                    languageValue ??
                    'Not detected'
                  }
                />

                <DetailRow
                  label="Declared language"
                  value={
                    getString(language.declared_language) ??
                    getString(language.normalized_declared_language) ??
                    getString(summary.declared_language) ??
                    'Not recorded'
                  }
                />

                <DetailRow
                  label="Language detection method"
                  value={
                    String(
                      language.method ??
                      language.detection_method ??
                      'Not recorded',
                    )
                  }
                />

                <DetailRow
                  label="Language confidence"
                  value={
                    language.confidence == null
                      ? 'Not available'
                      : String(language.confidence)
                  }
                />
              </DetailSection>

              {/* TEXT HTML RATIO */}

              <DetailSection title="Text-to-HTML ratio">
                <DetailRow
                  label="Ratio"
                  value={formatPercent(ratioValue)}
                />

                <DetailRow
                  label="HTML bytes"
                  value={formatBytes(
                    getNumber(
                      textHtmlRatio.html_bytes ??
                      normalized.source.html_bytes,
                    ),
                  )}
                />

                <DetailRow
                  label="Text characters"
                  value={formatNumber(
                    getNumber(
                      textHtmlRatio.text_characters ??
                      textHtmlRatio.visible_text_characters,
                    ),
                  )}
                />

                <DetailRow
                  label="Ratio method"
                  value={
                    String(
                      textHtmlRatio.method ??
                      'Not recorded',
                    )
                  }
                />
              </DetailSection>

              {/* SOURCE AND RENDERED DIFFERENCES */}

              <DetailSection title="Source and rendered comparison">
                <DetailRow
                  label="Source content available"
                  value={
                    normalized.sourceData.content != null
                      ? 'Yes'
                      : 'Not recorded'
                  }
                />

                <DetailRow
                  label="Rendered content available"
                  value={
                    normalized.renderedData.content != null
                      ? 'Yes'
                      : 'Not recorded'
                  }
                />

                <DetailRow
                  label="Visible word-count difference"
                  value={
                    getNumber(
                      normalized.differences.visible_word_count_difference,
                    ) ?? 'Not available'
                  }
                />

                <DetailRow
                  label="Main-content word-count difference"
                  value={
                    getNumber(
                      normalized.differences.main_content_word_count_difference,
                    ) ?? 'Not available'
                  }
                />

                <DetailRow
                  label="Comparison details"
                  value={
                    <details>
                      <summary className="cursor-pointer text-[10px] font-medium text-blue-600">
                        View comparison data
                      </summary>

                      <pre className="mt-2 overflow-auto whitespace-pre-wrap break-words rounded-lg bg-slate-50 p-3 text-[10px] leading-5 text-slate-600">
                        {JSON.stringify(
                          normalized.differences,
                          null,
                          2,
                        )}
                      </pre>
                    </details>
                  }
                />
              </DetailSection>

              {/* CONTENT FINGERPRINTS */}

              <DetailSection title="Content fingerprints">
                <DetailRow
                  label="Content hash"
                  value={
                    String(
                      normalized.source.content_hash ??
                      summary.content_hash ??
                      'Not available',
                    )
                  }
                />

                <DetailRow
                  label="Main content hash"
                  value={
                    String(
                      normalized.source.main_content_hash ??
                      summary.main_content_hash ??
                      'Not available',
                    )
                  }
                />

                <DetailRow
                  label="Hash algorithm"
                  value="SHA-256 (as defined by the content extractor)"
                />
              </DetailSection>

              {/* CONTENT DIAGNOSTICS */}

              <section className="mt-6">
                <SectionHeader
                  title="Content diagnostics"
                  description="Extraction observations and warnings. These are not automatically confirmed SEO issues."
                />

                <DiagnosticsPanel
                  diagnostics={normalized.diagnostics}
                />
              </section>

              {/* LARGE CONTENT */}

              <DetailSection title="Content preservation">
                <DetailRow
                  label="Exceeds Excel cell limit"
                  value={
                    typeof normalized.source.content_exceeds_excel_cell_limit === 'boolean'
                      ? normalized.source.content_exceeds_excel_cell_limit
                        ? 'Yes'
                        : 'No'
                      : 'Unknown'
                  }
                />

                <DetailRow
                  label="Exceeds large-content threshold"
                  value={
                    typeof normalized.source.content_exceeds_large_content_threshold === 'boolean'
                      ? normalized.source.content_exceeds_large_content_threshold
                        ? 'Yes'
                        : 'No'
                      : 'Unknown'
                  }
                />

                <DetailRow
                  label="Extracted content path"
                  value={
                    getString(content.extracted_content_path) ??
                    'Not recorded'
                  }
                />

                <DetailRow
                  label="Content references"
                  value={
                    <pre className="whitespace-pre-wrap break-words text-[10px]">
                      {JSON.stringify(
                        content.content_references ?? [],
                        null,
                        2,
                      )}
                    </pre>
                  }
                />
              </DetailSection>

              {/* RAW JSON */}

              <section className="mt-6 space-y-3">
                <details className="rounded-xl border border-slate-200 p-4">
                  <summary className="cursor-pointer text-xs font-semibold text-slate-700">
                    View complete extracted content JSON
                  </summary>

                  <pre className="mt-3 max-h-[500px] overflow-auto whitespace-pre-wrap break-words rounded-lg bg-slate-50 p-3 text-[10px] leading-5 text-slate-600">
                    {JSON.stringify(
                      content,
                      null,
                      2,
                    )}
                  </pre>
                </details>

                <details className="rounded-xl border border-slate-200 p-4">
                  <summary className="cursor-pointer text-xs font-semibold text-slate-700">
                    View complete source extraction JSON
                  </summary>

                  <pre className="mt-3 max-h-[500px] overflow-auto whitespace-pre-wrap break-words rounded-lg bg-slate-50 p-3 text-[10px] leading-5 text-slate-600">
                    {JSON.stringify(
                      normalized.source,
                      null,
                      2,
                    )}
                  </pre>
                </details>

                <details className="rounded-xl border border-slate-200 p-4">
                  <summary className="cursor-pointer text-xs font-semibold text-slate-700">
                    View complete rendered extraction JSON
                  </summary>

                  <pre className="mt-3 max-h-[500px] overflow-auto whitespace-pre-wrap break-words rounded-lg bg-slate-50 p-3 text-[10px] leading-5 text-slate-600">
                    {JSON.stringify(
                      normalized.rendered,
                      null,
                      2,
                    )}
                  </pre>
                </details>
              </section>
            </>
          )}
        </div>

        {/* FOOTER */}

        <footer className="border-t border-slate-200 p-4">
          <button
            type="button"
            onClick={onClose}
            className="h-9 w-full rounded-lg border border-slate-200 text-xs font-semibold text-slate-700 hover:bg-slate-50"
          >
            Close content inspection
          </button>
        </footer>
      </aside>
    </div>
  );
}

// ============================================================
// MAIN CONTENT PAGE
// ============================================================

export function ContentPage() {
  const queryClient = useQueryClient();

  // ----------------------------------------------------------
  // AUDIT SELECTION
  // ----------------------------------------------------------

  const [selectedAuditId, setSelectedAuditId] =
    useState('');

  // ----------------------------------------------------------
  // FILTERS
  // ----------------------------------------------------------

  const [filters, setFilters] =
    useState<ContentFilters>({
      search: '',
      minimumWords: '',
      maximumWords: '',
    });

  // ----------------------------------------------------------
  // PAGINATION
  // ----------------------------------------------------------

  const [limit, setLimit] =
    useState(DEFAULT_PAGE_SIZE);

  const [offset, setOffset] =
    useState(0);

  // ----------------------------------------------------------
  // SORTING
  // ----------------------------------------------------------

  const [sortBy, setSortBy] =
    useState<SortColumn>('requested_url');

  const [sortOrder, setSortOrder] =
    useState<SortOrder>('asc');

  // ----------------------------------------------------------
  // SELECTED PAGE
  // ----------------------------------------------------------

  const [selectedPage, setSelectedPage] =
    useState<PageRecord | null>(null);

  // ----------------------------------------------------------
  // AUDIT LIST
  // ----------------------------------------------------------

  const auditsQuery = useQuery({
    queryKey: [
      ...QUERY_KEY,
      'audits',
    ],

    queryFn: ({ signal }) =>
      auditApi.list<AuditListResponse>(
        {
          include_archived: true,
          limit: MAX_PAGE_SIZE,
          offset: 0,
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
  // VALIDATE WORD FILTERS
  // ----------------------------------------------------------

  const minimumWords =
    filters.minimumWords.trim() === ''
      ? null
      : Number(filters.minimumWords);

  const maximumWords =
    filters.maximumWords.trim() === ''
      ? null
      : Number(filters.maximumWords);

  const invalidWordFilters =
    (
      minimumWords !== null &&
      (
        !Number.isInteger(minimumWords) ||
        minimumWords < 0
      )
    ) ||
    (
      maximumWords !== null &&
      (
        !Number.isInteger(maximumWords) ||
        maximumWords < 0
      )
    ) ||
    (
      minimumWords !== null &&
      maximumWords !== null &&
      minimumWords > maximumWords
    );

  // ----------------------------------------------------------
  // PAGE QUERY PARAMETERS
  // ----------------------------------------------------------

  const normalizedSearch =
    filters.search.trim();

  const pageQuery = useMemo(
    (): QueryParams => ({
      search:
        normalizedSearch || undefined,

      sort_by: sortBy,
      sort_order: sortOrder,

      limit,
      offset,
    }),
    [
      normalizedSearch,
      sortBy,
      sortOrder,
      limit,
      offset,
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
      pageQuery,
    ],

    queryFn: ({ signal }) =>
      pageApi.list<PageListResponse>(
        activeAuditId,
        pageQuery,
        signal,
      ),

    enabled: Boolean(activeAuditId),

    staleTime: 10_000,

    placeholderData: (previousData) =>
      previousData,
  });

  const serverPages =
    pagesQuery.data?.items ?? [];

  // ----------------------------------------------------------
  // CLIENT WORD FILTERS
  // ----------------------------------------------------------

  const displayedPages = useMemo(
    () =>
      serverPages.filter((page) => {
        const words = getWordCount(page);

        if (
          minimumWords !== null &&
          (
            words === null ||
            words < minimumWords
          )
        ) {
          return false;
        }

        if (
          maximumWords !== null &&
          (
            words === null ||
            words > maximumWords
          )
        ) {
          return false;
        }

        return true;
      }),
    [
      serverPages,
      minimumWords,
      maximumWords,
    ],
  );

  // ----------------------------------------------------------
  // CURRENT PAGE METRICS
  // ----------------------------------------------------------

  const metrics = useMemo(() => {
    const current = displayedPages;

    const wordCounts = current
      .map(getWordCount)
      .filter(
        (value): value is number =>
          value !== null,
      );

    const totalWords = wordCounts.reduce(
      (total, value) => total + value,
      0,
    );

    const averageWords =
      wordCounts.length > 0
        ? totalWords / wordCounts.length
        : null;

    return {
      total: current.length,

      knownWordCounts: wordCounts.length,

      totalWords,

      averageWords,

      unknownWordCounts:
        current.length - wordCounts.length,

      veryShort: current.filter(
        (page) => {
          const words = getWordCount(page);
          return words !== null && words < 100;
        },
      ).length,

      short: current.filter(
        (page) => {
          const words = getWordCount(page);
          return (
            words !== null &&
            words >= 100 &&
            words < 300
          );
        },
      ).length,

      long: current.filter(
        (page) => {
          const words = getWordCount(page);
          return words !== null && words >= 1000;
        },
      ).length,

      unknownHttpStatus: current.filter(
        (page) => page.http_status == null,
      ).length,

      observedHttpErrors: current.filter(
        (page) =>
          getHttpStatusState(page.http_status) === 'error',
      ).length,
    };
  }, [displayedPages]);

  // ----------------------------------------------------------
  // AUDIT CHANGE
  // ----------------------------------------------------------

  const handleAuditChange = useCallback(
    (auditId: string) => {
      setSelectedAuditId(auditId);
      setOffset(0);
      setSelectedPage(null);
    },
    [],
  );

  // ----------------------------------------------------------
  // FILTER CHANGE
  // ----------------------------------------------------------

  const handleFilterChange = useCallback(
    (nextFilters: ContentFilters) => {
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
      minimumWords: '',
      maximumWords: '',
    });

    setOffset(0);
  }, []);

  // ----------------------------------------------------------
  // SORT
  // ----------------------------------------------------------

  const handleSort = useCallback(
    (column: SortColumn) => {
      const allowed: SortColumn[] = [
        'requested_url',
        'word_count',
        'http_status',
        'response_time_ms',
        'created_at',
      ];

      if (!allowed.includes(column)) {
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
            Content
          </h1>

          <p className="mt-1 text-xs text-slate-500">
            Analyze extracted page content and content quality signals.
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
  // MAIN PAGE
  // ----------------------------------------------------------

  return (
    <main className="mx-auto w-full max-w-[1600px] space-y-6 p-5 sm:p-6 lg:p-8">

      {/* HEADER */}

      <header className="flex flex-col justify-between gap-4 sm:flex-row sm:items-start">
        <div className="flex items-center gap-3">
          <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-blue-50 text-blue-600">
            <BookOpen size={20} />
          </div>

          <div>
            <h1 className="text-2xl font-semibold tracking-tight text-slate-900">
              Content
            </h1>

            <p className="mt-1 text-xs text-slate-500">
              Analyze page content, word counts, readability and extraction quality.
            </p>
          </div>
        </div>

        <button
          type="button"
          onClick={handleRefresh}
          disabled={
            !activeAuditId ||
            pagesQuery.isFetching
          }
          className="inline-flex h-9 items-center justify-center gap-2 rounded-lg border border-slate-200 bg-white px-3 text-xs font-medium text-slate-600 hover:bg-slate-50 disabled:cursor-not-allowed disabled:opacity-50"
        >
          <RefreshCw
            size={14}
            className={
              pagesQuery.isFetching
                ? 'animate-spin'
                : ''
            }
          />

          Refresh content
        </button>
      </header>

      {/* AUDIT SELECTOR */}

      <section className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
        <SectionHeader
          title="Selected audit"
          description="Content records are retrieved from pages stored in the selected audit archive."
        />

        {audits.length === 0 ? (
          <EmptyState
            title="No saved audits available"
            description="Create or run an audit before inspecting page content."
          />
        ) : (
          <div className="grid grid-cols-1 gap-4 lg:grid-cols-[1fr_auto] lg:items-end">
            <div>
              <label
                htmlFor="content-audit-select"
                className="mb-2 block text-xs font-semibold text-slate-700"
              >
                Website audit
              </label>

              <select
                id="content-audit-select"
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

            <StateBadge value={selectedAudit.status} />
          </div>
        )}
      </section>

      {/* NO AUDITS */}

      {audits.length === 0 && (
        <EmptyState
          title="No content data available"
          description="Run an audit to extract and persist page content."
        />
      )}

      {/* ACTIVE AUDIT */}

      {activeAuditId && (
        <>
          {/* METRICS */}

          <section>
            <SectionHeader
              title="Content inventory"
              description="These metrics describe the currently loaded and filtered page of records, not guaranteed audit-wide content totals."
            />

            <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
              <MetricCard
                label="Matching pages"
                value={
                  pagesQuery.isLoading &&
                  !pagesQuery.data
                    ? '...'
                    : formatNumber(metrics.total)
                }
                description="Pages currently visible after filtering."
                icon={<FileText size={20} />}
              />

              <MetricCard
                label="Known word counts"
                value={formatNumber(metrics.knownWordCounts)}
                description="Visible page records with a persisted word count."
                icon={<Hash size={20} />}
                variant="green"
              />

              <MetricCard
                label="Total recorded words"
                value={formatNumber(metrics.totalWords)}
                description="Sum of known word counts on the current page."
                icon={<Type size={20} />}
              />

              <MetricCard
                label="Average words"
                value={
                  metrics.averageWords === null
                    ? 'Unknown'
                    : formatNumber(
                        Math.round(metrics.averageWords),
                      )
                }
                description="Average among pages with known word counts."
                icon={<Activity size={20} />}
                variant="purple"
              />

              <MetricCard
                label="Very short pages"
                value={formatNumber(metrics.veryShort)}
                description="Pages with fewer than 100 recorded words."
                icon={<AlertCircle size={20} />}
                variant="amber"
              />

              <MetricCard
                label="Short pages"
                value={formatNumber(metrics.short)}
                description="Pages with 100–299 recorded words."
                icon={<BookOpen size={20} />}
                variant="amber"
              />

              <MetricCard
                label="Long pages"
                value={formatNumber(metrics.long)}
                description="Pages with at least 1,000 recorded words."
                icon={<CheckCircle2 size={20} />}
                variant="green"
              />

              <MetricCard
                label="Unknown word counts"
                value={formatNumber(metrics.unknownWordCounts)}
                description="Pages without a recorded word count."
                icon={<Info size={20} />}
              />
            </div>
          </section>

          {/* FILTERS */}

          <FilterBar
            filters={filters}
            onChange={handleFilterChange}
            onClear={handleClearFilters}
          />

          {/* FILTER VALIDATION */}

          {invalidWordFilters && (
            <InlineError
              title="Invalid word-count filters"
              message="Enter non-negative whole numbers. The minimum word count cannot exceed the maximum."
            />
          )}

          {/* PAGE INVENTORY */}

          {!invalidWordFilters && (
            <section className="overflow-hidden rounded-xl border border-slate-200 bg-white shadow-sm">
              <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-200 p-4">
                <div>
                  <h2 className="text-sm font-semibold text-slate-900">
                    Page content inventory
                  </h2>

                  <p className="mt-1 text-[10px] text-slate-500">
                    Select a page to retrieve its detailed extraction record.
                  </p>
                </div>

                {pagesQuery.isFetching && (
                  <span className="inline-flex items-center gap-1.5 text-[10px] text-slate-400">
                    <Loader2
                      size={12}
                      className="animate-spin"
                    />

                    Updating
                  </span>
                )}
              </div>

              {pagesQuery.isError &&
                !pagesQuery.data && (
                  <div className="p-4">
                    <InlineError
                      title="Unable to retrieve pages"
                      message={getErrorMessage(
                        pagesQuery.error,
                      )}
                      onRetry={() => {
                        void pagesQuery.refetch();
                      }}
                    />
                  </div>
                )}

              {pagesQuery.isError &&
                pagesQuery.data && (
                  <div className="p-4">
                    <InlineError
                      title="Page refresh failed"
                      message="Previous page results remain visible. The latest API request failed."
                      onRetry={() => {
                        void pagesQuery.refetch();
                      }}
                    />
                  </div>
                )}

              <ContentInventoryTable
                pages={displayedPages}
                loading={
                  pagesQuery.isLoading &&
                  !pagesQuery.data
                }
                selectedPageId={
                  selectedPage?.page_id ?? ''
                }
                sortBy={sortBy}
                sortOrder={sortOrder}
                onSort={handleSort}
                onSelect={setSelectedPage}
              />

              {pagesQuery.data && (
                <Pagination
                  total={pagesQuery.data.total}
                  limit={limit}
                  offset={offset}
                  onPageChange={setOffset}
                  onPageSizeChange={
                    handlePageSizeChange
                  }
                  disabled={pagesQuery.isFetching}
                />
              )}
            </section>
          )}

          {/* INTERPRETATION */}

          <section className="rounded-xl border border-blue-200 bg-blue-50/50 p-4">
            <div className="flex items-start gap-3">
              <Info
                size={16}
                className="mt-0.5 shrink-0 text-blue-600"
              />

              <div>
                <h3 className="text-xs font-semibold text-blue-900">
                  Content metrics interpretation
                </h3>

                <p className="mt-1 text-[11px] leading-5 text-blue-800">
                  Word-count categories are descriptive filters, not
                  universal SEO quality thresholds. A short page is not
                  automatically a content issue. Readability formulas
                  depend on language, and text-to-HTML ratio is only a
                  descriptive measurement.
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
                  Content extraction availability
                </h3>

                <p className="mt-1 text-[11px] leading-5 text-slate-500">
                  Missing extraction data is not automatically interpreted
                  as an empty page. Source and rendered content may differ.
                  The detail panel shows the stored extraction state,
                  diagnostics and evidence so these cases can be distinguished.
                </p>
              </div>
            </div>
          </section>
        </>
      )}

      {/* DETAIL PANEL */}

      {selectedPage && activeAuditId && (
        <ContentDetailPanel
          auditId={activeAuditId}
          page={selectedPage}
          onClose={() => setSelectedPage(null)}
        />
      )}

      {/* FOOTER */}

      <footer className="flex flex-wrap items-center justify-between gap-2 border-t border-slate-200 pt-4">
        <div className="flex items-center gap-2 text-[10px] text-slate-400">
          <ShieldCheck size={13} />

          <span>
            Content data is retrieved from the local audit archive.
          </span>
        </div>

        <span className="text-[10px] text-slate-400">
          Content inventory · Readability · Text analysis · Extraction
        </span>
      </footer>
    </main>
  );
}

export default ContentPage;
