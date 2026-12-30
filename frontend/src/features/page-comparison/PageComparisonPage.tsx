
/**
 * SEO Auditor - Page Comparison Dashboard
 *
 * File:
 * frontend/src/features/page-comparison/Page-ComparisonPage.tsx
 *
 * Uses existing backend endpoints:
 *
 * GET /audits
 * GET /audits/{audit_id}/pages
 * GET /audits/{audit_id}/pages/{page_id}/profile
 *
 * No dedicated comparison endpoint is assumed.
 * Comparison is performed against canonical page profiles
 * returned by the existing page API.
 */

import {
  useEffect,
  useMemo,
  useState,
} from 'react';

import {
  useQuery,
} from '@tanstack/react-query';

import {
  AlertCircle,
  ArrowDown,
  ArrowLeftRight,
  ArrowUp,
  Check,
  CheckCircle2,
  Clock,
  Code2,
  FileSearch,
  FileText,
  Gauge,
  Globe,
  Image,
  Info,
  Link2,
  LoaderCircle,
  Minus,
  RefreshCw,
  Search,
  Shield,
  X,
} from 'lucide-react';

import {
  auditApi,
  pageApi,
} from '../../lib/api-client';

// ============================================================================
// TYPES
// ============================================================================

interface AuditRecord {
  audit_id: string;
  target?: string | null;
  normalized_site?: string | null;
  status?: string | null;
  archived?: boolean;
  created_at?: string | null;
}

interface AuditListResponse {
  items: AuditRecord[];
  total: number;
  limit: number;
  offset: number;
}

interface PageSummary {
  page_id: string;
  audit_id: string;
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
  indexability?: string | null;
  is_indexable?: boolean | null;
  canonical_state?: string | null;
  extraction_state?: string | null;
  title?: string | null;
  meta_description?: string | null;
  h1?: string | null;
  word_count?: number | null;
  [key: string]: unknown;
}

interface PageListResponse {
  audit_id: string;
  items: PageSummary[];
  total: number;
  limit: number;
  offset: number;
  has_more: boolean;
}

interface PageProfileResponse {
  audit_id: string;
  page_id: string;
  profile: Record<string, unknown>;
}

interface ComparisonField {
  key: string;
  label: string;
  category: string;
  description?: string;
}

interface ComparisonGroup {
  id: string;
  title: string;
  description: string;
  icon: React.ReactNode;
  fields: ComparisonField[];
}

interface ComparisonRow {
  field: ComparisonField;
  leftValue: unknown;
  rightValue: unknown;
  different: boolean;
}

// ============================================================================
// CONSTANTS
// ============================================================================

const QUERY_ROOT = ['page-comparison'] as const;

const MAX_AUDITS = 1000;
const MAX_PAGES = 1000;

const COMPARISON_GROUPS = [
  {
    id: 'identity',
    title: 'Page identity',
    description:
      'Compare URLs, page type and crawl identity.',
    icon: <Globe size={16} />,
    fields: [
      ['requested_url', 'Requested URL'],
      ['normalized_url', 'Normalized URL'],
      ['final_url', 'Final URL'],
      ['page_type', 'Page type'],
      ['page_type_confidence', 'Page type confidence'],
      ['depth', 'Crawl depth'],
    ],
  },
  {
    id: 'metadata',
    title: 'SEO metadata',
    description:
      'Compare titles, descriptions and heading information.',
    icon: <FileText size={16} />,
    fields: [
      ['title', 'Title'],
      ['meta_title', 'Alternative meta title'],
      ['meta_description', 'Meta description'],
      ['h1', 'Primary H1'],
      ['h1_count', 'H1 count'],
      ['headings', 'Heading structure'],
      ['heading_count', 'Heading count'],
      ['word_count', 'Word count'],
    ],
  },
  {
    id: 'indexability',
    title: 'Indexability and HTTP',
    description:
      'Compare HTTP responses, robots directives and indexability.',
    icon: <Shield size={16} />,
    fields: [
      ['http_status', 'HTTP status'],
      ['content_type', 'Content type'],
      ['indexability', 'Indexability'],
      ['is_indexable', 'Is indexable'],
      ['canonical_state', 'Canonical state'],
      ['robots_meta', 'Robots meta directive'],
      ['x_robots_tag', 'X-Robots-Tag'],
      ['robots_directives', 'Robots directives'],
    ],
  },
  {
    id: 'canonicals',
    title: 'Canonical signals',
    description:
      'Compare canonical URLs and canonicalization information.',
    icon: <Link2 size={16} />,
    fields: [
      ['canonical_url', 'Canonical URL'],
      ['canonical_state', 'Canonical state'],
      ['canonical_type', 'Canonical type'],
      ['canonical_source', 'Canonical source'],
    ],
  },
  {
    id: 'content',
    title: 'Content',
    description:
      'Compare extracted content and content analysis information.',
    icon: <FileSearch size={16} />,
    fields: [
      ['word_count', 'Word count'],
      ['content_length', 'Content length'],
      ['content_type', 'Content type'],
      ['content_language', 'Content language'],
      ['language', 'Detected language'],
      ['content_quality', 'Content quality'],
      ['content_summary', 'Content summary'],
      ['extraction_state', 'Extraction state'],
      ['extraction_summary', 'Extraction summary'],
    ],
  },
  {
    id: 'performance',
    title: 'Performance',
    description:
      'Compare recorded request and response performance measurements.',
    icon: <Gauge size={16} />,
    fields: [
      ['response_time_ms', 'Response time'],
      ['response_bytes', 'Response size'],
      ['load_time_ms', 'Load time'],
      ['dom_content_loaded_ms', 'DOM content loaded'],
      ['resource_count', 'Resource count'],
    ],
  },
  {
    id: 'images',
    title: 'Images and resources',
    description:
      'Compare image and resource extraction information when available.',
    icon: <Image size={16} />,
    fields: [
      ['image_count', 'Image count'],
      ['images', 'Extracted images'],
      ['resource_count', 'Resource count'],
      ['resources', 'Extracted resources'],
      ['missing_alt_count', 'Images missing alt text'],
    ],
  },
  {
    id: 'structured-data',
    title: 'Structured data',
    description:
      'Compare structured data and schema extraction information.',
    icon: <Code2 size={16} />,
    fields: [
      ['structured_data', 'Structured data'],
      ['schema_types', 'Schema types'],
      ['json_ld', 'JSON-LD'],
      ['microdata', 'Microdata'],
      ['rdfa', 'RDFa'],
    ],
  },
] as const;

// ============================================================================
// GENERAL HELPERS
// ============================================================================

function isObject(
  value: unknown,
): value is Record<string, unknown> {
  return (
    typeof value === 'object' &&
    value !== null &&
    !Array.isArray(value)
  );
}

function stableStringify(
  value: unknown,
): string {
  if (value === undefined) {
    return '__undefined__';
  }

  if (value === null) {
    return '__null__';
  }

  if (Array.isArray(value)) {
    return (
      '[' +
      value.map(stableStringify).join(',') +
      ']'
    );
  }

  if (isObject(value)) {
    const keys = Object.keys(value).sort();

    return (
      '{' +
      keys
        .map(
          (key) =>
            `${JSON.stringify(key)}:${stableStringify(value[key])}`,
        )
        .join(',') +
      '}'
    );
  }

  return JSON.stringify(value) ?? String(value);
}

function areEqual(
  first: unknown,
  second: unknown,
): boolean {
  return (
    stableStringify(first) ===
    stableStringify(second)
  );
}

function hasValue(value: unknown): boolean {
  return (
    value !== undefined &&
    value !== null &&
    value !== ''
  );
}

function formatLabel(value: string): string {
  return value
    .replace(/([a-z])([A-Z])/g, '$1 $2')
    .replace(/[_-]/g, ' ')
    .replace(/\b\w/g, (character) =>
      character.toUpperCase(),
    );
}

function formatNumber(value: unknown): string {
  if (
    typeof value !== 'number' ||
    !Number.isFinite(value)
  ) {
    return 'Not available';
  }

  return new Intl.NumberFormat().format(value);
}

function formatValue(
  value: unknown,
): string {
  if (value === undefined) {
    return 'Not available';
  }

  if (value === null) {
    return 'Not available';
  }

  if (typeof value === 'boolean') {
    return value ? 'Yes' : 'No';
  }

  if (typeof value === 'number') {
    return Number.isFinite(value)
      ? formatNumber(value)
      : 'Not available';
  }

  if (typeof value === 'string') {
    return value.trim() || 'Empty';
  }

  if (Array.isArray(value)) {
    if (value.length === 0) {
      return 'Empty list';
    }

    return value
      .map((item) => {
        if (typeof item === 'string') {
          return item;
        }

        return stableStringify(item);
      })
      .join(', ');
  }

  if (isObject(value)) {
    return JSON.stringify(value, null, 2);
  }

  return String(value);
}

function getAuditTitle(
  audit: AuditRecord,
): string {
  return (
    audit.target ||
    audit.normalized_site ||
    audit.audit_id
  );
}

function getPageTitle(
  page: PageSummary,
): string {
  return (
    page.title ||
    page.requested_url ||
    page.normalized_url ||
    page.page_id
  );
}

function getPageUrl(
  page: PageSummary,
): string {
  return (
    page.requested_url ||
    page.normalized_url ||
    page.final_url ||
    page.page_id
  );
}

function getErrorMessage(
  error: unknown,
): string {
  if (error instanceof Error) {
    return error.message;
  }

  return 'An unexpected API error occurred.';
}

function isTechnicalField(
  key: string,
): boolean {
  const excluded = new Set([
    'audit_id',
    'page_id',
    'created_at',
    'updated_at',
    'first_seen_at',
    'fetched_at',
    'source_html_path',
    'rendered_html_path',
    'extracted_content_path',
    'payload',
    'payload_json',
    'source_html',
    'rendered_html',
    'html',
    'html_content',
  ]);

  return excluded.has(key);
}

function truncateValue(
  value: unknown,
  maxLength = 1500,
): string {
  const formatted = formatValue(value);

  if (formatted.length <= maxLength) {
    return formatted;
  }

  return `${formatted.slice(0, maxLength)}…`;
}

// ============================================================================
// BUILD COMPARISON GROUPS
// ============================================================================

function buildComparisonGroups(
  left: Record<string, unknown>,
  right: Record<string, unknown>,
): ComparisonGroup[] {
  const knownKeys = new Set<string>();

  const groups: ComparisonGroup[] = [];

  for (const definition of COMPARISON_GROUPS) {
    const fields: ComparisonField[] = [];

    for (const [key, label] of definition.fields) {
      knownKeys.add(key);

      const leftValue = left[key];
      const rightValue = right[key];

      if (
        !hasValue(leftValue) &&
        !hasValue(rightValue)
      ) {
        continue;
      }

      fields.push({
        key,
        label,
        category: definition.id,
      });
    }

    if (fields.length > 0) {
      groups.push({
        id: definition.id,
        title: definition.title,
        description: definition.description,
        icon: definition.icon,
        fields,
      });
    }
  }

  // Show additional scalar or extracted profile data.
  // This avoids silently discarding future backend fields.

  const extraKeys = new Set([
    ...Object.keys(left),
    ...Object.keys(right),
  ]);

  const extraFields: ComparisonField[] = [];

  for (const key of [...extraKeys].sort()) {
    if (
      knownKeys.has(key) ||
      isTechnicalField(key)
    ) {
      continue;
    }

    const leftValue = left[key];
    const rightValue = right[key];

    if (
      !hasValue(leftValue) &&
      !hasValue(rightValue)
    ) {
      continue;
    }

    extraFields.push({
      key,
      label: formatLabel(key),
      category: 'additional',
    });
  }

  if (extraFields.length > 0) {
    groups.push({
      id: 'additional',
      title: 'Additional profile information',
      description:
        'Other fields preserved in the canonical page profiles.',
      icon: <FileSearch size={16} />,
      fields: extraFields,
    });
  }

  return groups;
}

function buildComparisonRows(
  group: ComparisonGroup,
  left: Record<string, unknown>,
  right: Record<string, unknown>,
): ComparisonRow[] {
  return group.fields.map((field) => {
    const leftValue = left[field.key];
    const rightValue = right[field.key];

    return {
      field,
      leftValue,
      rightValue,
      different: !areEqual(
        leftValue,
        rightValue,
      ),
    };
  });
}

// ============================================================================
// VISUAL COMPONENTS
// ============================================================================

function Panel({
  children,
  className = '',
}: {
  children: React.ReactNode;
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

function Loading({
  label,
}: {
  label: string;
}) {
  return (
    <div
      className="flex min-h-36 items-center justify-center gap-2 text-xs text-slate-500"
      role="status"
    >
      <LoaderCircle
        size={16}
        className="animate-spin"
      />

      {label}
    </div>
  );
}

function ErrorNotice({
  error,
  onRetry,
}: {
  error: unknown;
  onRetry: () => void;
}) {
  return (
    <div
      className="rounded-lg border border-red-200 bg-red-50 p-4"
      role="alert"
    >
      <div className="flex items-start gap-3">
        <AlertCircle
          size={17}
          className="mt-0.5 shrink-0 text-red-600"
        />

        <div className="min-w-0 flex-1">
          <p className="text-xs font-semibold text-red-800">
            Unable to load comparison data
          </p>

          <p className="mt-1 break-words text-xs leading-5 text-red-700">
            {getErrorMessage(error)}
          </p>

          <button
            type="button"
            onClick={onRetry}
            className="mt-2 text-xs font-semibold text-red-800 underline"
          >
            Retry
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

        <span className="flex h-9 w-9 shrink-0 items-center justify-center rounded-lg bg-slate-100 text-slate-600">
          {icon}
        </span>
      </div>

      <p className="mt-2 text-[10px] leading-5 text-slate-500">
        {description}
      </p>
    </div>
  );
}

function PageSelector({
  label,
  value,
  pages,
  disabled,
  onChange,
}: {
  label: string;
  value: string;
  pages: PageSummary[];
  disabled: boolean;
  onChange: (value: string) => void;
}) {
  return (
    <div className="min-w-0">
      <label className="mb-2 block text-xs font-semibold text-slate-700">
        {label}
      </label>

      <select
        value={value}
        disabled={disabled || pages.length === 0}
        onChange={(event) =>
          onChange(event.target.value)
        }
        className="h-11 w-full rounded-lg border border-slate-200 bg-white px-3 text-xs text-slate-700 outline-none focus:border-blue-400 focus:ring-2 focus:ring-blue-100 disabled:cursor-not-allowed disabled:bg-slate-100"
      >
        <option value="">
          Select a page
        </option>

        {pages.map((page) => (
          <option
            key={page.page_id}
            value={page.page_id}
          >
            {getPageUrl(page)}
            {' — '}
            {page.http_status ?? 'No status'}
          </option>
        ))}
      </select>

      {pages.length === 0 && (
        <p className="mt-2 text-[10px] text-slate-400">
          No pages available.
        </p>
      )}
    </div>
  );
}

function PageIdentityCard({
  label,
  page,
}: {
  label: string;
  page: Record<string, unknown>;
}) {
  const title =
    typeof page.title === 'string'
      ? page.title
      : 'Title unavailable';

  const url =
    typeof page.requested_url === 'string'
      ? page.requested_url
      : typeof page.normalized_url === 'string'
        ? page.normalized_url
        : 'URL unavailable';

  return (
    <div className="min-w-0 rounded-lg border border-slate-200 bg-white p-4">
      <div className="mb-2 flex items-center justify-between gap-2">
        <span className="text-[10px] font-semibold uppercase tracking-wide text-slate-500">
          {label}
        </span>

        <span className="rounded-full bg-slate-100 px-2 py-1 text-[9px] font-semibold text-slate-600">
          {String(page.page_type ?? 'Unknown type')}
        </span>
      </div>

      <h3 className="break-words text-xs font-semibold leading-5 text-slate-900">
        {title}
      </h3>

      <p className="mt-2 break-all text-[10px] leading-5 text-slate-500">
        {url}
      </p>

      <div className="mt-3 flex flex-wrap gap-2">
        <span className="rounded-md bg-slate-100 px-2 py-1 text-[10px] text-slate-600">
          HTTP {String(page.http_status ?? 'N/A')}
        </span>

        <span className="rounded-md bg-slate-100 px-2 py-1 text-[10px] text-slate-600">
          {String(page.is_indexable === true
            ? 'Indexable'
            : page.is_indexable === false
              ? 'Non-indexable'
              : 'Indexability unknown')}
        </span>

        <span className="rounded-md bg-slate-100 px-2 py-1 text-[10px] text-slate-600">
          {formatValue(page.word_count)} words
        </span>
      </div>
    </div>
  );
}

function ComparisonValue({
  value,
  different,
}: {
  value: unknown;
  different: boolean;
}) {
  const available = hasValue(value);

  return (
    <div
      className={`min-w-0 rounded-lg border p-3 ${
        different
          ? 'border-amber-200 bg-amber-50/60'
          : 'border-slate-100 bg-slate-50'
      }`}
    >
      <div className="mb-2 flex items-center gap-2">
        {available ? (
          <CheckCircle2
            size={12}
            className="shrink-0 text-slate-400"
          />
        ) : (
          <Info
            size={12}
            className="shrink-0 text-slate-400"
          />
        )}

        <span className="text-[9px] font-semibold uppercase tracking-wide text-slate-400">
          {available ? 'Available' : 'Not available'}
        </span>
      </div>

      <pre className="max-h-48 overflow-auto whitespace-pre-wrap break-words font-sans text-[11px] leading-5 text-slate-700">
        {truncateValue(value)}
      </pre>
    </div>
  );
}

function ComparisonSection({
  group,
  left,
  right,
  differencesOnly,
}: {
  group: ComparisonGroup;
  left: Record<string, unknown>;
  right: Record<string, unknown>;
  differencesOnly: boolean;
}) {
  const rows = buildComparisonRows(
    group,
    left,
    right,
  ).filter(
    (row) =>
      !differencesOnly ||
      row.different,
  );

  if (rows.length === 0) {
    return null;
  }

  const differenceCount = rows.filter(
    (row) => row.different,
  ).length;

  return (
    <Panel>
      <div className="flex flex-col justify-between gap-2 border-b border-slate-100 p-4 sm:flex-row sm:items-center">
        <div className="flex items-start gap-3">
          <span className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-slate-100 text-slate-600">
            {group.icon}
          </span>

          <div>
            <h3 className="text-xs font-semibold text-slate-900">
              {group.title}
            </h3>

            <p className="mt-1 text-[10px] leading-5 text-slate-500">
              {group.description}
            </p>
          </div>
        </div>

        <span
          className={`w-fit rounded-full px-2.5 py-1 text-[9px] font-semibold ${
            differenceCount > 0
              ? 'bg-amber-100 text-amber-800'
              : 'bg-emerald-100 text-emerald-800'
          }`}
        >
          {differenceCount} differences
        </span>
      </div>

      <div className="divide-y divide-slate-100">
        {rows.map((row) => (
          <div
            key={row.field.key}
            className="grid grid-cols-1 gap-3 p-4 lg:grid-cols-[150px_minmax(0,1fr)_minmax(0,1fr)]"
          >
            <div className="min-w-0">
              <p className="break-words text-[11px] font-semibold text-slate-700">
                {row.field.label}
              </p>

              <p className="mt-1 break-all text-[9px] text-slate-400">
                {row.field.key}
              </p>

              <span
                className={`mt-2 inline-flex items-center gap-1 rounded-full px-2 py-1 text-[9px] font-semibold ${
                  row.different
                    ? 'bg-amber-100 text-amber-800'
                    : 'bg-emerald-100 text-emerald-800'
                }`}
              >
                {row.different ? (
                  <>
                    <ArrowLeftRight size={10} />
                    Different
                  </>
                ) : (
                  <>
                    <Check size={10} />
                    Matching
                  </>
                )}
              </span>
            </div>

            <ComparisonValue
              value={row.leftValue}
              different={row.different}
            />

            <ComparisonValue
              value={row.rightValue}
              different={row.different}
            />
          </div>
        ))}
      </div>
    </Panel>
  );
}

// ============================================================================
// MAIN PAGE
// ============================================================================

export function PageComparisonPage() {
  // --------------------------------------------------------------------------
  // STATE
  // --------------------------------------------------------------------------

  const [auditId, setAuditId] = useState('');

  const [leftPageId, setLeftPageId] =
    useState('');

  const [rightPageId, setRightPageId] =
    useState('');

  const [pageSearch, setPageSearch] =
    useState('');

  const [differencesOnly, setDifferencesOnly] =
    useState(false);

  // --------------------------------------------------------------------------
  // AUDITS
  // --------------------------------------------------------------------------

  const auditsQuery = useQuery({
    queryKey: [
      ...QUERY_ROOT,
      'audits',
    ],

    queryFn: ({ signal }) =>
      auditApi.list<AuditListResponse>(
        {
          limit: MAX_AUDITS,
          offset: 0,
          include_archived: true,
        },
        signal,
      ),

    staleTime: 30_000,
  });

  const audits = auditsQuery.data?.items ?? [];

  const activeAuditId =
    audits.some(
      (audit) => audit.audit_id === auditId,
    )
      ? auditId
      : audits.find(
          (audit) => !audit.archived,
        )?.audit_id ??
        audits[0]?.audit_id ??
        '';

  const activeAudit = audits.find(
    (audit) =>
      audit.audit_id === activeAuditId,
  );

  // --------------------------------------------------------------------------
  // PAGE LIST
  // --------------------------------------------------------------------------

  const pagesQuery = useQuery({
    queryKey: [
      ...QUERY_ROOT,
      activeAuditId,
      'pages',
      pageSearch,
    ],

    queryFn: ({ signal }) =>
      pageApi.list<PageListResponse>(
        activeAuditId,
        {
          limit: MAX_PAGES,
          offset: 0,
          search: pageSearch.trim() || undefined,
          sort_by: 'requested_url',
          sort_order: 'asc',
        },
        signal,
      ),

    enabled: Boolean(activeAuditId),

    staleTime: 30_000,
  });

  const pages = pagesQuery.data?.items ?? [];

  // --------------------------------------------------------------------------
  // AUTO-SELECT TWO DISTINCT PAGES
  // --------------------------------------------------------------------------

  useEffect(() => {
    if (pages.length === 0) {
      setLeftPageId('');
      setRightPageId('');

      return;
    }

    const availableIds = new Set(
      pages.map((page) => page.page_id),
    );

    if (!availableIds.has(leftPageId)) {
      setLeftPageId(
        pages[0].page_id,
      );
    }

    if (
      !availableIds.has(rightPageId) ||
      rightPageId === leftPageId
    ) {
      const secondPage = pages.find(
        (page) =>
          page.page_id !== leftPageId,
      );

      setRightPageId(
        secondPage?.page_id ?? '',
      );
    }
  }, [
    pages,
    leftPageId,
    rightPageId,
  ]);

  // --------------------------------------------------------------------------
  // PAGE PROFILE - LEFT
  // --------------------------------------------------------------------------

  const leftProfileQuery = useQuery({
    queryKey: [
      ...QUERY_ROOT,
      activeAuditId,
      'profile',
      leftPageId,
    ],

    queryFn: ({ signal }) =>
      pageApi.getProfile<PageProfileResponse>(
        activeAuditId,
        leftPageId,
        signal,
      ),

    enabled: Boolean(
      activeAuditId &&
      leftPageId &&
      leftPageId !== rightPageId,
    ),

    staleTime: 30_000,
  });

  // --------------------------------------------------------------------------
  // PAGE PROFILE - RIGHT
  // --------------------------------------------------------------------------

  const rightProfileQuery = useQuery({
    queryKey: [
      ...QUERY_ROOT,
      activeAuditId,
      'profile',
      rightPageId,
    ],

    queryFn: ({ signal }) =>
      pageApi.getProfile<PageProfileResponse>(
        activeAuditId,
        rightPageId,
        signal,
      ),

    enabled: Boolean(
      activeAuditId &&
      rightPageId &&
      rightPageId !== leftPageId,
    ),

    staleTime: 30_000,
  });

  // --------------------------------------------------------------------------
  // NORMALIZED PROFILES
  // --------------------------------------------------------------------------

  const leftProfile =
    leftProfileQuery.data?.profile ?? null;

  const rightProfile =
    rightProfileQuery.data?.profile ?? null;

  // --------------------------------------------------------------------------
  // COMPARISON GROUPS
  // --------------------------------------------------------------------------

  const comparisonGroups = useMemo(() => {
    if (!leftProfile || !rightProfile) {
      return [];
    }

    return buildComparisonGroups(
      leftProfile,
      rightProfile,
    );
  }, [
    leftProfile,
    rightProfile,
  ]);

  // --------------------------------------------------------------------------
  // COMPARISON COUNTS
  // --------------------------------------------------------------------------

  const comparisonRows = useMemo(() => {
    return comparisonGroups.flatMap(
      (group) =>
        buildComparisonRows(
          group,
          leftProfile ?? {},
          rightProfile ?? {},
        ),
    );
  }, [
    comparisonGroups,
    leftProfile,
    rightProfile,
  ]);

  const totalCompared =
    comparisonRows.length;

  const differentCount =
    comparisonRows.filter(
      (row) => row.different,
    ).length;

  const matchingCount =
    totalCompared - differentCount;

  const hasProfiles =
    Boolean(leftProfile && rightProfile);

  const samePage =
    Boolean(
      leftPageId &&
      rightPageId &&
      leftPageId === rightPageId,
    );

  // --------------------------------------------------------------------------
  // EVENT HANDLERS
  // --------------------------------------------------------------------------

  function handleAuditChange(
    nextAuditId: string,
  ) {
    setAuditId(nextAuditId);

    setLeftPageId('');
    setRightPageId('');

    setPageSearch('');

    setDifferencesOnly(false);
  }

  function handleLeftPageChange(
    nextPageId: string,
  ) {
    setLeftPageId(nextPageId);

    if (nextPageId === rightPageId) {
      const alternative = pages.find(
        (page) =>
          page.page_id !== nextPageId,
      );

      setRightPageId(
        alternative?.page_id ?? '',
      );
    }
  }

  function handleRightPageChange(
    nextPageId: string,
  ) {
    setRightPageId(nextPageId);

    if (nextPageId === leftPageId) {
      const alternative = pages.find(
        (page) =>
          page.page_id !== nextPageId,
      );

      setLeftPageId(
        alternative?.page_id ?? '',
      );
    }
  }

  async function refreshComparison() {
    await Promise.all([
      auditsQuery.refetch(),
      pagesQuery.refetch(),
      leftProfileQuery.refetch(),
      rightProfileQuery.refetch(),
    ]);
  }

  function swapPages() {
    setLeftPageId(rightPageId);
    setRightPageId(leftPageId);
  }

  // ==========================================================================
  // INITIAL LOADING
  // ==========================================================================

  if (
    auditsQuery.isLoading &&
    !auditsQuery.data
  ) {
    return (
      <main className="mx-auto max-w-[1600px] space-y-5 p-5 sm:p-7">
        <div className="h-8 w-56 animate-pulse rounded bg-slate-200" />

        <div className="h-32 animate-pulse rounded-xl bg-slate-100" />

        <div className="h-64 animate-pulse rounded-xl bg-slate-100" />
      </main>
    );
  }

  // ==========================================================================
  // AUDIT LOADING ERROR
  // ==========================================================================

  if (
    auditsQuery.isError &&
    !auditsQuery.data
  ) {
    return (
      <main className="mx-auto max-w-[1600px] space-y-5 p-5 sm:p-7">
        <h1 className="text-2xl font-semibold text-slate-900">
          Page Comparison
        </h1>

        <ErrorNotice
          error={auditsQuery.error}
          onRetry={() =>
            void auditsQuery.refetch()
          }
        />
      </main>
    );
  }

  // ==========================================================================
  // MAIN PAGE
  // ==========================================================================

  return (
    <main className="mx-auto w-full max-w-[1600px] space-y-5 p-5 sm:p-7">

      {/* ------------------------------------------------------------------ */}
      {/* HEADER */}
      {/* ------------------------------------------------------------------ */}

      <header className="flex flex-col justify-between gap-4 sm:flex-row sm:items-start">
        <div className="flex items-center gap-3">
          <div className="flex h-11 w-11 items-center justify-center rounded-xl bg-blue-50 text-blue-700">
            <ArrowLeftRight size={22} />
          </div>

          <div>
            <h1 className="text-2xl font-semibold tracking-tight text-slate-900">
              Page Comparison
            </h1>

            <p className="mt-1 text-xs text-slate-500">
              Compare two crawled pages using their canonical SEO profiles.
            </p>
          </div>
        </div>

        <button
          type="button"
          onClick={() =>
            void refreshComparison()
          }
          disabled={
            auditsQuery.isFetching ||
            pagesQuery.isFetching ||
            leftProfileQuery.isFetching ||
            rightProfileQuery.isFetching
          }
          className="inline-flex h-9 items-center justify-center gap-2 rounded-lg border border-slate-200 bg-white px-3 text-xs font-semibold text-slate-600 hover:bg-slate-50 disabled:opacity-50"
        >
          <RefreshCw
            size={14}
            className={
              leftProfileQuery.isFetching ||
              rightProfileQuery.isFetching
                ? 'animate-spin'
                : ''
            }
          />

          Refresh
        </button>
      </header>

      {/* ------------------------------------------------------------------ */}
      {/* ARCHITECTURE NOTICE */}
      {/* ------------------------------------------------------------------ */}

      <div className="rounded-lg border border-blue-200 bg-blue-50/60 p-4">
        <div className="flex items-start gap-3">
          <Info
            size={17}
            className="mt-0.5 shrink-0 text-blue-700"
          />

          <div>
            <p className="text-xs font-semibold text-blue-900">
              Canonical page-profile comparison
            </p>

            <p className="mt-1 text-[11px] leading-5 text-blue-800">
              Both pages are loaded from the existing page-profile API.
              Differences are calculated in the frontend. Missing fields
              are shown as unavailable rather than being treated as
              confirmed SEO errors.
            </p>
          </div>
        </div>
      </div>

      {/* ------------------------------------------------------------------ */}
      {/* AUDIT SELECTOR */}
      {/* ------------------------------------------------------------------ */}

      <Panel className="p-4 sm:p-5">
        <div className="mb-3 flex items-center gap-2">
          <Globe
            size={15}
            className="text-slate-500"
          />

          <h2 className="text-xs font-semibold text-slate-900">
            Select audit
          </h2>
        </div>

        {audits.length === 0 ? (
          <div className="py-6 text-center">
            <FileSearch
              size={24}
              className="mx-auto text-slate-400"
            />

            <p className="mt-3 text-xs font-semibold text-slate-800">
              No saved audits available
            </p>

            <p className="mt-1 text-[10px] text-slate-500">
              Create or complete an audit before comparing pages.
            </p>
          </div>
        ) : (
          <>
            <label
              htmlFor="comparison-audit"
              className="mb-2 block text-xs font-semibold text-slate-700"
            >
              Website audit
            </label>

            <select
              id="comparison-audit"
              value={activeAuditId}
              onChange={(event) =>
                handleAuditChange(
                  event.target.value,
                )
              }
              className="h-10 w-full rounded-lg border border-slate-200 bg-white px-3 text-xs text-slate-700 outline-none focus:border-blue-400 focus:ring-2 focus:ring-blue-100"
            >
              {audits.map((audit) => (
                <option
                  key={audit.audit_id}
                  value={audit.audit_id}
                >
                  {getAuditTitle(audit)}
                  {' — '}
                  {audit.audit_id}
                  {audit.archived
                    ? ' (Archived)'
                    : ''}
                </option>
              ))}
            </select>

            {activeAudit && (
              <div className="mt-3 flex flex-wrap items-center justify-between gap-2 border-t border-slate-100 pt-3">
                <span className="break-all text-[10px] text-slate-500">
                  Audit ID: {activeAudit.audit_id}
                </span>

                <span className="rounded-full bg-slate-100 px-2.5 py-1 text-[9px] font-semibold text-slate-600">
                  {formatLabel(
                    activeAudit.status ?? 'unknown',
                  )}
                </span>
              </div>
            )}
          </>
        )}
      </Panel>

      {/* ------------------------------------------------------------------ */}
      {/* PAGE SEARCH */}
      {/* ------------------------------------------------------------------ */}

      {activeAuditId && (
        <>
          {pagesQuery.isError && (
            <ErrorNotice
              error={pagesQuery.error}
              onRetry={() =>
                void pagesQuery.refetch()
              }
            />
          )}

          <Panel className="p-4 sm:p-5">
            <div className="mb-4 flex items-center gap-2">
              <Search
                size={15}
                className="text-slate-500"
              />

              <h2 className="text-xs font-semibold text-slate-900">
                Find pages
              </h2>
            </div>

            <div className="relative">
              <Search
                size={15}
                className="absolute left-3 top-1/2 -translate-y-1/2 text-slate-400"
              />

              <input
                type="search"
                value={pageSearch}
                onChange={(event) => {
                  setPageSearch(
                    event.target.value,
                  );
                }}
                placeholder="Search by URL or page title..."
                className="h-10 w-full rounded-lg border border-slate-200 bg-white pl-9 pr-3 text-xs outline-none focus:border-blue-400 focus:ring-2 focus:ring-blue-100"
              />
            </div>

            <div className="mt-2 flex flex-wrap items-center justify-between gap-2">
              <span className="text-[10px] text-slate-500">
                {pagesQuery.isFetching
                  ? 'Searching pages...'
                  : `${formatNumber(pagesQuery.data?.total ?? 0)} matching pages`}
              </span>

              {pagesQuery.data?.has_more && (
                <span className="text-[10px] text-amber-700">
                  First {MAX_PAGES} results shown. Refine your search for more.
                </span>
              )}
            </div>

            {/* ---------------------------------------------------------- */}
            {/* PAGE SELECTORS */}
            {/* ---------------------------------------------------------- */}

            {pagesQuery.isLoading &&
            !pagesQuery.data ? (
              <div className="mt-4">
                <Loading label="Loading pages..." />
              </div>
            ) : (
              <div className="mt-4 grid grid-cols-1 gap-4 lg:grid-cols-[1fr_auto_1fr] lg:items-end">
                <PageSelector
                  label="Page A"
                  value={leftPageId}
                  pages={pages}
                  disabled={pagesQuery.isFetching}
                  onChange={handleLeftPageChange}
                />

                <button
                  type="button"
                  onClick={swapPages}
                  disabled={
                    !leftPageId ||
                    !rightPageId ||
                    samePage ||
                    pagesQuery.isFetching
                  }
                  title="Swap selected pages"
                  className="inline-flex h-10 items-center justify-center gap-2 rounded-lg border border-slate-200 bg-white px-4 text-xs font-semibold text-slate-600 hover:bg-slate-50 disabled:cursor-not-allowed disabled:opacity-40"
                >
                  <ArrowLeftRight size={15} />
                  Swap
                </button>

                <PageSelector
                  label="Page B"
                  value={rightPageId}
                  pages={pages}
                  disabled={pagesQuery.isFetching}
                  onChange={handleRightPageChange}
                />
              </div>
            )}

            {pagesQuery.data?.has_more && (
              <p className="mt-3 text-[10px] leading-5 text-slate-500">
                The backend page endpoint limits each response to
                1,000 records. Search for a more specific URL if the
                required page is outside the current result set.
              </p>
            )}

            {samePage && (
              <div className="mt-4 rounded-lg border border-amber-200 bg-amber-50 p-3">
                <p className="text-xs font-semibold text-amber-800">
                  Select two different pages
                </p>

                <p className="mt-1 text-[10px] text-amber-700">
                  Page A and Page B currently reference the same page.
                </p>
              </div>
            )}
          </Panel>
        </>
      )}

      {/* ------------------------------------------------------------------ */}
      {/* PROFILE ERRORS */}
      {/* ------------------------------------------------------------------ */}

      {(leftProfileQuery.isError ||
        rightProfileQuery.isError) && (
        <ErrorNotice
          error={
            leftProfileQuery.error ??
            rightProfileQuery.error
          }
          onRetry={() => {
            void Promise.all([
              leftProfileQuery.refetch(),
              rightProfileQuery.refetch(),
            ]);
          }}
        />
      )}

      {/* ------------------------------------------------------------------ */}
      {/* COMPARISON LOADING */}
      {/* ------------------------------------------------------------------ */}

      {leftPageId &&
        rightPageId &&
        !samePage &&
        (leftProfileQuery.isLoading ||
          rightProfileQuery.isLoading) && (
          <Panel>
            <Loading label="Loading both canonical page profiles..." />
          </Panel>
        )}

      {/* ------------------------------------------------------------------ */}
      {/* COMPARISON RESULTS */}
      {/* ------------------------------------------------------------------ */}

      {hasProfiles &&
        leftProfile &&
        rightProfile &&
        !samePage && (
          <>
            {/* ---------------------------------------------------------- */}
            {/* PAGE IDENTITIES */}
            {/* ---------------------------------------------------------- */}

            <div className="grid grid-cols-1 gap-3 lg:grid-cols-2">
              <PageIdentityCard
                label="Page A"
                page={leftProfile}
              />

              <PageIdentityCard
                label="Page B"
                page={rightProfile}
              />
            </div>

            {/* ---------------------------------------------------------- */}
            {/* SUMMARY */}
            {/* ---------------------------------------------------------- */}

            <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
              <MetricCard
                label="Compared fields"
                value={formatNumber(totalCompared)}
                description="Fields available for comparison in the two profiles."
                icon={<FileSearch size={18} />}
              />

              <MetricCard
                label="Differences"
                value={formatNumber(differentCount)}
                description="Fields with different values or availability."
                icon={<ArrowLeftRight size={18} />}
              />

              <MetricCard
                label="Matching fields"
                value={formatNumber(matchingCount)}
                description="Fields with equal values in both profiles."
                icon={<CheckCircle2 size={18} />}
              />
            </div>

            {/* ---------------------------------------------------------- */}
            {/* COMPARISON STATUS */}
            {/* ---------------------------------------------------------- */}

            <Panel className="p-4">
              <div className="flex flex-col justify-between gap-3 sm:flex-row sm:items-center">
                <div>
                  <p className="text-xs font-semibold text-slate-900">
                    Comparison results
                  </p>

                  <p className="mt-1 text-[10px] leading-5 text-slate-500">
                    {differentCount === 0
                      ? 'No differences were detected among the available compared fields.'
                      : `${differentCount} field differences detected across the two page profiles.`}
                  </p>
                </div>

                <label className="inline-flex cursor-pointer items-center gap-2 text-xs text-slate-600">
                  <input
                    type="checkbox"
                    checked={differencesOnly}
                    onChange={(event) =>
                      setDifferencesOnly(
                        event.target.checked,
                      )
                    }
                    className="h-4 w-4 rounded accent-blue-600"
                  />

                  Show differences only
                </label>
              </div>

              <div className="mt-3 flex flex-wrap gap-3 border-t border-slate-100 pt-3">
                <span className="inline-flex items-center gap-1.5 text-[10px] text-amber-700">
                  <span className="h-2 w-2 rounded-full bg-amber-400" />
                  Different values
                </span>

                <span className="inline-flex items-center gap-1.5 text-[10px] text-emerald-700">
                  <span className="h-2 w-2 rounded-full bg-emerald-400" />
                  Matching values
                </span>

                <span className="inline-flex items-center gap-1.5 text-[10px] text-slate-500">
                  <Info size={11} />
                  Missing values are not assumed to be errors.
                </span>
              </div>
            </Panel>

            {/* ---------------------------------------------------------- */}
            {/* COLUMN HEADERS */}
            {/* ---------------------------------------------------------- */}

            <div className="hidden items-center gap-3 rounded-lg bg-slate-100 px-4 py-3 lg:grid lg:grid-cols-[150px_minmax(0,1fr)_minmax(0,1fr)]">
              <span className="text-[10px] font-semibold uppercase tracking-wide text-slate-500">
                Field
              </span>

              <span className="text-[10px] font-semibold uppercase tracking-wide text-slate-700">
                Page A
              </span>

              <span className="text-[10px] font-semibold uppercase tracking-wide text-slate-700">
                Page B
              </span>
            </div>

            {/* ---------------------------------------------------------- */}
            {/* COMPARISON GROUPS */}
            {/* ---------------------------------------------------------- */}

            {comparisonGroups.length === 0 ? (
              <Panel className="p-8 text-center">
                <Info
                  size={22}
                  className="mx-auto text-slate-400"
                />

                <h3 className="mt-3 text-sm font-semibold text-slate-800">
                  No comparable fields available
                </h3>

                <p className="mt-1 text-xs text-slate-500">
                  The selected page profiles do not contain
                  comparable values.
                </p>
              </Panel>
            ) : (
              <div className="space-y-3">
                {comparisonGroups.map((group) => (
                  <ComparisonSection
                    key={group.id}
                    group={group}
                    left={leftProfile}
                    right={rightProfile}
                    differencesOnly={differencesOnly}
                  />
                ))}
              </div>
            )}

            {differencesOnly &&
              differentCount === 0 && (
                <Panel className="p-8 text-center">
                  <CheckCircle2
                    size={24}
                    className="mx-auto text-emerald-600"
                  />

                  <h3 className="mt-3 text-sm font-semibold text-slate-800">
                    No differences to display
                  </h3>

                  <p className="mt-1 text-xs text-slate-500">
                    All available comparison fields match.
                  </p>
                </Panel>
              )}
          </>
        )}

      {/* ------------------------------------------------------------------ */}
      {/* EMPTY STATE */}
      {/* ------------------------------------------------------------------ */}

      {activeAuditId &&
        !pagesQuery.isLoading &&
        pages.length === 0 &&
        !pagesQuery.isError && (
          <Panel className="p-9 text-center">
            <FileSearch
              size={26}
              className="mx-auto text-slate-400"
            />

            <h3 className="mt-3 text-sm font-semibold text-slate-800">
              No pages found
            </h3>

            <p className="mt-1 text-xs text-slate-500">
              The selected audit does not contain matching page records.
              Try another search or select another audit.
            </p>
          </Panel>
        )}

      {/* ------------------------------------------------------------------ */}
      {/* SELECT SECOND PAGE */}
      {/* ------------------------------------------------------------------ */}

      {pages.length === 1 &&
        !pagesQuery.isLoading && (
          <Panel className="p-4">
            <div className="flex items-start gap-3">
              <Info
                size={16}
                className="mt-0.5 text-blue-600"
              />

              <div>
                <p className="text-xs font-semibold text-slate-800">
                  Only one page is currently available
                </p>

                <p className="mt-1 text-[10px] leading-5 text-slate-500">
                  Page comparison requires two different pages
                  from the selected audit.
                </p>
              </div>
            </div>
          </Panel>
        )}

      {/* ------------------------------------------------------------------ */}
      {/* FOOTER */}
      {/* ------------------------------------------------------------------ */}

      <footer className="flex flex-wrap items-center justify-between gap-2 border-t border-slate-200 pt-4 text-[10px] text-slate-400">
        <span className="inline-flex items-center gap-2">
          <ArrowLeftRight size={12} />
          Canonical page-profile comparison
        </span>

        <span>SEO Auditor</span>
      </footer>
    </main>
  );
}

export default PageComparisonPage;
