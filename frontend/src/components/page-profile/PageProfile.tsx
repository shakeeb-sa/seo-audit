
/**
 * SEO Auditor — Page Profile
 *
 * Execution Step 9: Dashboard Feature Pages & Shared Components
 *
 * Responsibilities:
 * - Display the complete profile of an audited URL.
 * - Load page profile information from FastAPI.
 * - Load extracted content from FastAPI.
 * - Display HTTP, indexability and canonical information.
 * - Display title, description and heading information.
 * - Display page extraction states and diagnostics.
 * - Display structured page evidence.
 * - Support Overview, Content and Technical tabs.
 * - Support audit selection through the shared application contract.
 *
 * Backend endpoints:
 * GET /api/audits/{audit_id}/pages/{page_id}/profile
 * GET /api/audits/{audit_id}/pages/{page_id}/content
 *
 * Dependencies:
 * - React
 * - React Router
 * - TanStack Query
 * - Lucide React
 * - Existing pageApi client
 *
 * This component does not perform crawling or extraction.
 */

import {
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from 'react';

import {
  useQuery,
} from '@tanstack/react-query';

import {
  useParams,
  useSearchParams,
} from 'react-router-dom';

import {
  Activity,
  AlertCircle,
  ArrowLeft,
  CheckCircle2,
  ChevronDown,
  ChevronRight,
  Clock,
  Copy,
  ExternalLink,
  FileCode2,
  FileText,
  Globe,
  Info,
  Link2,
  Loader2,
  RefreshCw,
  Search,
  ShieldCheck,
  XCircle,
} from 'lucide-react';

import { toast } from 'sonner';

import { pageApi } from '../../lib/api-client';

// ============================================================
// SHARED APPLICATION CONTRACT
// ============================================================

/**
 * Must match the selected audit storage key used by Header.tsx.
 */
const SELECTED_AUDIT_STORAGE_KEY =
  'seo-auditor:selected-audit-id';

/**
 * Must match the audit selection event used by Header.tsx.
 */
const AUDIT_SELECTION_EVENT =
  'seo-auditor:audit-selection-changed';

// ============================================================
// RESPONSE TYPES
// ============================================================

type UnknownRecord = Record<string, unknown>;

interface PageProfileResponse {
  audit_id?: string;
  page_id?: string;
  profile?: UnknownRecord;
}

interface PageContentResponse {
  audit_id?: string;
  page_id?: string;
  requested_url?: string;
  content?: UnknownRecord;
}

type ProfileTab =
  | 'overview'
  | 'content'
  | 'technical';

// ============================================================
// COMPONENT PROPS
// ============================================================

export interface PageProfileProps {
  /**
   * Optional explicit audit identifier.
   *
   * When omitted, the component uses the shared
   * selected-audit local-storage contract.
   */
  auditId?: string;

  /**
   * Optional explicit page identifier.
   *
   * When omitted, page_id is read from the URL query
   * or pageId is read from the route parameters.
   */
  pageId?: string;

  /**
   * Optional callback to return to the page listing.
   */
  onBack?: () => void;

  /**
   * Additional outer container CSS classes.
   */
  className?: string;
}

// ============================================================
// CONSTANTS
// ============================================================

const TAB_ITEMS: {
  id: ProfileTab;
  label: string;
  icon: typeof FileText;
}[] = [
  {
    id: 'overview',
    label: 'Overview',
    icon: Activity,
  },
  {
    id: 'content',
    label: 'Content',
    icon: FileText,
  },
  {
    id: 'technical',
    label: 'Technical SEO',
    icon: ShieldCheck,
  },
];

const FIELD_LABELS: Record<string, string> = {
  requested_url: 'Requested URL',
  normalized_url: 'Normalized URL',
  final_url: 'Final URL',
  canonical_url: 'Canonical URL',
  page_type: 'Page type',
  http_status: 'HTTP status',
  content_type: 'Content type',
  response_bytes: 'Response size',
  response_time_ms: 'Response time',
  depth: 'Crawl depth',
  indexability: 'Indexability',
  is_indexable: 'Indexable',
  title: 'Title',
  meta_title: 'Meta title',
  meta_description: 'Meta description',
  h1: 'H1 heading',
  word_count: 'Word count',
  fetched_at: 'Last fetched',
  first_seen_at: 'First discovered',
  extraction_state: 'Extraction state',
  canonical_state: 'Canonical state',
};

const STATE_COLORS: Record<string, string> = {
  present: 'bg-green-50 text-green-700 ring-green-200',
  missing: 'bg-amber-50 text-amber-700 ring-amber-200',
  empty: 'bg-amber-50 text-amber-700 ring-amber-200',
  not_checked: 'bg-slate-100 text-slate-600 ring-slate-200',
  not_available: 'bg-slate-100 text-slate-600 ring-slate-200',
  fetch_failed: 'bg-red-50 text-red-700 ring-red-200',
  parse_failed: 'bg-red-50 text-red-700 ring-red-200',
  blocked: 'bg-amber-50 text-amber-700 ring-amber-200',
  not_applicable: 'bg-slate-100 text-slate-600 ring-slate-200',
  completed: 'bg-green-50 text-green-700 ring-green-200',
  failed: 'bg-red-50 text-red-700 ring-red-200',
};

// ============================================================
// VALUE HELPERS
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

function getValue(
  record: UnknownRecord,
  ...keys: string[]
): unknown {
  for (const key of keys) {
    if (
      record[key] !== undefined &&
      record[key] !== null
    ) {
      return record[key];
    }
  }

  return undefined;
}

function formatLabel(value: string): string {
  return value
    .replace(/([a-z])([A-Z])/g, '$1 $2')
    .replace(/[-_]/g, ' ')
    .replace(/\b\w/g, (character) =>
      character.toUpperCase(),
    );
}

function formatValue(
  value: unknown,
): string {
  if (value === null || value === undefined) {
    return 'Not available';
  }

  if (typeof value === 'boolean') {
    return value ? 'Yes' : 'No';
  }

  if (typeof value === 'number') {
    return new Intl.NumberFormat().format(value);
  }

  if (typeof value === 'string') {
    return value.trim() || 'Empty';
  }

  if (Array.isArray(value)) {
    return `${value.length} items`;
  }

  if (isRecord(value)) {
    return `${Object.keys(value).length} properties`;
  }

  return String(value);
}

function formatBytes(value: unknown): string {
  if (
    typeof value !== 'number' ||
    !Number.isFinite(value) ||
    value < 0
  ) {
    return formatValue(value);
  }

  if (value < 1024) {
    return `${value} B`;
  }

  if (value < 1024 * 1024) {
    return `${(value / 1024).toFixed(1)} KB`;
  }

  return `${(value / (1024 * 1024)).toFixed(2)} MB`;
}

function getStateClass(
  state: string,
): string {
  return (
    STATE_COLORS[state.toLowerCase()] ??
    'bg-slate-100 text-slate-600 ring-slate-200'
  );
}

function getHttpStatusClass(
  status: unknown,
): string {
  if (typeof status !== 'number') {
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

  return 'bg-amber-50 text-amber-700';
}

function getSelectedAuditId(): string {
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

function getPageTitle(
  profile: UnknownRecord,
): string {
  const value = getValue(
    profile,
    'title',
    'meta_title',
    'page_title',
  );

  return typeof value === 'string' && value.trim()
    ? value.trim()
    : 'Untitled page';
}

function getPageUrl(
  profile: UnknownRecord,
): string {
  const value = getValue(
    profile,
    'final_url',
    'requested_url',
    'normalized_url',
    'url',
  );

  return typeof value === 'string'
    ? value
    : '';
}

function getStatusLabel(
  profile: UnknownRecord,
): string {
  const value = getValue(
    profile,
    'http_status',
    'status_code',
    'http_status_code',
  );

  return value === undefined
    ? 'Unknown'
    : String(value);
}

function stringifyEvidence(
  value: unknown,
): string {
  try {
    return JSON.stringify(value, null, 2);
  } catch {
    return String(value);
  }
}

// ============================================================
// SHARED SMALL COMPONENTS
// ============================================================

interface SectionHeadingProps {
  title: string;
  description?: string;
  icon?: ReactNode;
}

function SectionHeading({
  title,
  description,
  icon,
}: SectionHeadingProps) {
  return (
    <div className="mb-4 flex items-start gap-3">
      {icon && (
        <div className="mt-0.5 text-slate-400">
          {icon}
        </div>
      )}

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
    </div>
  );
}

interface InfoCardProps {
  label: string;
  value: ReactNode;
  description?: string;
  icon?: ReactNode;
}

function InfoCard({
  label,
  value,
  description,
  icon,
}: InfoCardProps) {
  return (
    <div className="min-w-0 rounded-xl border border-slate-200 bg-white p-4">
      <div className="flex items-center justify-between gap-2">
        <p className="text-xs font-medium text-slate-500">
          {label}
        </p>

        {icon && (
          <span className="text-slate-400">
            {icon}
          </span>
        )}
      </div>

      <div className="mt-2 break-words text-lg font-semibold text-slate-900">
        {value}
      </div>

      {description && (
        <p className="mt-1 text-[11px] text-slate-400">
          {description}
        </p>
      )}
    </div>
  );
}

interface DetailRowProps {
  label: string;
  value: unknown;
  copyable?: boolean;
}

function DetailRow({
  label,
  value,
  copyable = false,
}: DetailRowProps) {
  const formatted = formatValue(value);

  const handleCopy = async () => {
    try {
      await navigator.clipboard.writeText(
        String(value ?? ''),
      );

      toast.success(`${label} copied.`);
    } catch {
      toast.error('Unable to copy this value.');
    }
  };

  return (
    <div className="grid min-w-0 grid-cols-1 gap-1 border-b border-slate-100 py-3 last:border-b-0 sm:grid-cols-[180px_minmax(0,1fr)] sm:gap-4">
      <span className="text-xs font-medium text-slate-500">
        {label}
      </span>

      <div className="flex min-w-0 items-start justify-between gap-2">
        <span className="break-all text-xs leading-5 text-slate-700">
          {formatted}
        </span>

        {copyable && typeof value === 'string' && (
          <button
            type="button"
            onClick={handleCopy}
            aria-label={`Copy ${label}`}
            className="shrink-0 rounded p-1 text-slate-400 hover:bg-slate-100 hover:text-slate-700"
          >
            <Copy size={13} />
          </button>
        )}
      </div>
    </div>
  );
}

interface StateBadgeProps {
  value: unknown;
}

function StateBadge({
  value,
}: StateBadgeProps) {
  const state =
    typeof value === 'string'
      ? value
      : 'not_available';

  return (
    <span
      className={[
        'inline-flex items-center rounded-full',
        'px-2.5 py-1 text-[10px] font-semibold',
        'ring-1 ring-inset',
        getStateClass(state),
      ].join(' ')}
    >
      {formatLabel(state)}
    </span>
  );
}

interface EvidenceBlockProps {
  title: string;
  value: unknown;
}

function EvidenceBlock({
  title,
  value,
}: EvidenceBlockProps) {
  const [expanded, setExpanded] = useState(false);

  if (
    value === undefined ||
    value === null
  ) {
    return null;
  }

  return (
    <div className="overflow-hidden rounded-lg border border-slate-200">
      <button
        type="button"
        onClick={() =>
          setExpanded((current) => !current)
        }
        aria-expanded={expanded}
        className="flex w-full items-center justify-between gap-3 bg-slate-50 px-3 py-3 text-left hover:bg-slate-100"
      >
        <span className="text-xs font-semibold text-slate-700">
          {title}
        </span>

        <ChevronDown
          size={15}
          className={[
            'shrink-0 text-slate-400 transition-transform',
            expanded ? 'rotate-180' : '',
          ].join(' ')}
        />
      </button>

      {expanded && (
        <pre className="max-h-[420px] overflow-auto whitespace-pre-wrap break-words bg-white p-4 text-[11px] leading-5 text-slate-600">
          {stringifyEvidence(value)}
        </pre>
      )}
    </div>
  );
}

// ============================================================
// LOADING STATE
// ============================================================

function PageProfileLoading() {
  return (
    <div
      role="status"
      className="flex min-h-[420px] flex-col items-center justify-center gap-3"
    >
      <Loader2
        size={28}
        className="animate-spin text-blue-600"
      />

      <p className="text-sm font-medium text-slate-700">
        Loading page profile...
      </p>

      <p className="text-xs text-slate-400">
        Retrieving page information from the selected audit.
      </p>
    </div>
  );
}

// ============================================================
// ERROR STATE
// ============================================================

interface PageProfileErrorProps {
  title: string;
  description: string;
  onRetry: () => void;
}

function PageProfileError({
  title,
  description,
  onRetry,
}: PageProfileErrorProps) {
  return (
    <div
      role="alert"
      className="flex min-h-[420px] flex-col items-center justify-center px-6 text-center"
    >
      <div className="mb-4 flex h-12 w-12 items-center justify-center rounded-xl bg-red-50 text-red-500">
        <AlertCircle size={24} />
      </div>

      <h2 className="text-base font-semibold text-slate-900">
        {title}
      </h2>

      <p className="mt-2 max-w-lg text-sm leading-6 text-slate-500">
        {description}
      </p>

      <button
        type="button"
        onClick={onRetry}
        className="mt-5 inline-flex h-9 items-center gap-2 rounded-lg bg-blue-600 px-4 text-sm font-medium text-white hover:bg-blue-700"
      >
        <RefreshCw size={15} />
        Try again
      </button>
    </div>
  );
}

// ============================================================
// OVERVIEW TAB
// ============================================================

interface OverviewTabProps {
  profile: UnknownRecord;
}

function OverviewTab({
  profile,
}: OverviewTabProps) {
  const status = getValue(
    profile,
    'http_status',
    'status_code',
    'http_status_code',
  );

  const indexable = getValue(
    profile,
    'is_indexable',
    'indexable',
  );

  const wordCount = getValue(
    profile,
    'word_count',
  );

  const responseTime = getValue(
    profile,
    'response_time_ms',
  );

  const canonical = getValue(
    profile,
    'canonical_url',
  );

  const requestedUrl = getValue(
    profile,
    'requested_url',
  );

  const finalUrl = getValue(
    profile,
    'final_url',
  );

  const overviewFields = [
    'requested_url',
    'normalized_url',
    'final_url',
    'canonical_url',
    'page_type',
    'content_type',
    'depth',
    'first_seen_at',
    'fetched_at',
  ];

  return (
    <div className="space-y-6">

      {/* Summary cards */}

      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 xl:grid-cols-4">
        <InfoCard
          label="HTTP status"
          value={
            <span
              className={[
                'inline-flex rounded-md px-2 py-1 text-sm',
                getHttpStatusClass(status),
              ].join(' ')}
            >
              {getStatusLabel(profile)}
            </span>
          }
          icon={<Globe size={17} />}
        />

        <InfoCard
          label="Indexability"
          value={
            typeof indexable === 'boolean'
              ? indexable
                ? 'Indexable'
                : 'Non-indexable'
              : formatValue(
                  getValue(profile, 'indexability'),
                )
          }
          icon={<Search size={17} />}
        />

        <InfoCard
          label="Word count"
          value={formatValue(wordCount)}
          icon={<FileText size={17} />}
        />

        <InfoCard
          label="Response time"
          value={
            typeof responseTime === 'number'
              ? `${responseTime.toLocaleString()} ms`
              : formatValue(responseTime)
          }
          icon={<Clock size={17} />}
        />
      </div>

      {/* Main page information */}

      <section className="rounded-xl border border-slate-200 bg-white p-5">
        <SectionHeading
          title="Page information"
          description="Primary URL and classification details recorded by the crawler."
          icon={<Globe size={17} />}
        />

        <div>
          {overviewFields.map((key) => {
            const value = profile[key];

            if (
              value === undefined ||
              value === null
            ) {
              return null;
            }

            return (
              <DetailRow
                key={key}
                label={
                  FIELD_LABELS[key] ??
                  formatLabel(key)
                }
                value={value}
                copyable={
                  key.includes('url')
                }
              />
            );
          })}
        </div>
      </section>

      {/* Metadata preview */}

      <section className="rounded-xl border border-slate-200 bg-white p-5">
        <SectionHeading
          title="Search appearance"
          description="The primary metadata values extracted from this page."
          icon={<Search size={17} />}
        />

        <div className="space-y-4">
          <div>
            <p className="mb-1 text-[10px] font-semibold uppercase tracking-wide text-slate-400">
              Page title
            </p>

            <p className="break-words text-sm font-semibold text-blue-700">
              {formatValue(
                getValue(
                  profile,
                  'title',
                  'meta_title',
                  'page_title',
                ),
              )}
            </p>
          </div>

          <div>
            <p className="mb-1 text-[10px] font-semibold uppercase tracking-wide text-slate-400">
              Meta description
            </p>

            <p className="break-words text-sm leading-6 text-slate-600">
              {formatValue(
                getValue(
                  profile,
                  'meta_description',
                  'description',
                ),
              )}
            </p>
          </div>

          <div>
            <p className="mb-1 text-[10px] font-semibold uppercase tracking-wide text-slate-400">
              H1 heading
            </p>

            <p className="break-words text-sm text-slate-700">
              {formatValue(
                getValue(profile, 'h1'),
              )}
            </p>
          </div>
        </div>
      </section>

      {/* Canonical information */}

      <section className="rounded-xl border border-slate-200 bg-white p-5">
        <SectionHeading
          title="Canonical information"
          description="Canonical URL and the crawler's recorded canonical state."
          icon={<Link2 size={17} />}
        />

        <DetailRow
          label="Canonical URL"
          value={canonical}
          copyable={typeof canonical === 'string'}
        />

        <DetailRow
          label="Requested URL"
          value={requestedUrl}
          copyable={typeof requestedUrl === 'string'}
        />

        <DetailRow
          label="Final URL"
          value={finalUrl}
          copyable={typeof finalUrl === 'string'}
        />

        <div className="flex items-center justify-between gap-3 border-t border-slate-100 py-3">
          <span className="text-xs font-medium text-slate-500">
            Canonical state
          </span>

          <StateBadge
            value={getValue(profile, 'canonical_state')}
          />
        </div>
      </section>
    </div>
  );
}

// ============================================================
// CONTENT TAB
// ============================================================

interface ContentTabProps {
  profile: UnknownRecord;
  content: UnknownRecord;
  loading: boolean;
}

function ContentTab({
  profile,
  content,
  loading,
}: ContentTabProps) {
  const snapshot = getValue(
    content,
    'content_snapshot',
  ) ?? getValue(
    profile,
    'content_snapshot',
  );

  const extractionResults = getValue(
    content,
    'extraction_results',
  ) ?? getValue(
    profile,
    'extraction_results',
  );

  const extractionSummary = getValue(
    content,
    'extraction_summary',
  ) ?? getValue(
    profile,
    'extraction_summary',
  );

  const contentReferences = getValue(
    content,
    'content_references',
  ) ?? getValue(
    profile,
    'content_references',
  );

  const wordCount = getValue(
    profile,
    'word_count',
  );

  return (
    <div className="space-y-6">

      {/* Content summary */}

      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
        <InfoCard
          label="Word count"
          value={formatValue(wordCount)}
          icon={<FileText size={17} />}
        />

        <InfoCard
          label="Content extraction"
          value={
            <StateBadge
              value={getValue(
                profile,
                'extraction_state',
              )}
            />
          }
          icon={<Activity size={17} />}
        />
      </div>

      {/* Content loading */}

      {loading && (
        <div className="flex items-center gap-2 rounded-lg border border-slate-200 bg-white p-4 text-xs text-slate-500">
          <Loader2
            size={15}
            className="animate-spin"
          />
          Loading extracted content...
        </div>
      )}

      {/* Content snapshot */}

      <section className="rounded-xl border border-slate-200 bg-white p-5">
        <SectionHeading
          title="Extracted content"
          description="Content evidence returned by the page content endpoint."
          icon={<FileText size={17} />}
        />

        {typeof snapshot === 'string' ? (
          <div className="max-h-[520px] overflow-auto whitespace-pre-wrap break-words rounded-lg bg-slate-50 p-4 text-sm leading-7 text-slate-700">
            {snapshot || 'Content snapshot is empty.'}
          </div>
        ) : snapshot !== undefined ? (
          <EvidenceBlock
            title="Content snapshot data"
            value={snapshot}
          />
        ) : (
          <div className="rounded-lg border border-dashed border-slate-200 p-6 text-center">
            <Info
              size={22}
              className="mx-auto mb-2 text-slate-400"
            />

            <p className="text-sm font-medium text-slate-700">
              No content snapshot available
            </p>

            <p className="mt-1 text-xs text-slate-500">
              This does not establish that the page has no content. The content snapshot may not have been captured or stored.
            </p>
          </div>
        )}
      </section>

      {/* Extraction information */}

      <section className="rounded-xl border border-slate-200 bg-white p-5">
        <SectionHeading
          title="Content extraction details"
          description="Preserved extraction results and supporting information."
          icon={<FileCode2 size={17} />}
        />

        <div className="space-y-3">
          <EvidenceBlock
            title="Extraction results"
            value={extractionResults}
          />

          <EvidenceBlock
            title="Extraction summary"
            value={extractionSummary}
          />

          <EvidenceBlock
            title="Content references"
            value={contentReferences}
          />
        </div>
      </section>
    </div>
  );
}

// ============================================================
// TECHNICAL TAB
// ============================================================

interface TechnicalTabProps {
  profile: UnknownRecord;
}

function TechnicalTab({
  profile,
}: TechnicalTabProps) {
  const technicalFields = [
    'http_status',
    'content_type',
    'response_bytes',
    'response_time_ms',
    'depth',
    'indexability',
    'is_indexable',
    'canonical_state',
    'extraction_state',
    'fetched_at',
  ];

  const extractionStates = getValue(
    profile,
    'extraction_states',
  );

  const httpResponse = getValue(
    profile,
    'http_response',
  );

  const httpHeaders = getValue(
    profile,
    'http_headers',
  );

  const redirectChain = getValue(
    profile,
    'redirect_chain',
  );

  const canonicalData = getValue(
    profile,
    'canonical_data',
  );

  const indexabilityData = getValue(
    profile,
    'indexability_data',
  );

  const diagnostics = getValue(
    profile,
    'diagnostics',
  );

  return (
    <div className="space-y-6">

      {/* Technical fields */}

      <section className="rounded-xl border border-slate-200 bg-white p-5">
        <SectionHeading
          title="Technical response"
          description="HTTP response, crawl and indexability information."
          icon={<ShieldCheck size={17} />}
        />

        {technicalFields.map((key) => {
          const value = profile[key];

          if (
            value === undefined ||
            value === null
          ) {
            return null;
          }

          return (
            <DetailRow
              key={key}
              label={
                FIELD_LABELS[key] ??
                formatLabel(key)
              }
              value={
                key === 'response_bytes'
                  ? formatBytes(value)
                  : value
              }
            />
          );
        })}
      </section>

      {/* Extraction states */}

      <section className="rounded-xl border border-slate-200 bg-white p-5">
        <SectionHeading
          title="Extraction states"
          description="The state of individual extraction operations. Unknown or unprocessed fields are not treated as missing."
          icon={<Activity size={17} />}
        />

        {isRecord(extractionStates) &&
        Object.keys(extractionStates).length > 0 ? (
          <div className="divide-y divide-slate-100">
            {Object.entries(extractionStates).map(
              ([key, value]) => (
                <div
                  key={key}
                  className="flex flex-wrap items-center justify-between gap-3 py-3"
                >
                  <span className="text-xs font-medium text-slate-600">
                    {formatLabel(key)}
                  </span>

                  <StateBadge
                    value={
                      isRecord(value)
                        ? getValue(
                            value,
                            'state',
                            'status',
                          )
                        : value
                    }
                  />
                </div>
              ),
            )}
          </div>
        ) : (
          <p className="text-xs leading-5 text-slate-500">
            No individual extraction-state records were returned for this page.
          </p>
        )}
      </section>

      {/* Technical evidence */}

      <section className="rounded-xl border border-slate-200 bg-white p-5">
        <SectionHeading
          title="Technical evidence"
          description="Structured HTTP and SEO evidence preserved by the audit."
          icon={<FileCode2 size={17} />}
        />

        <div className="space-y-3">
          <EvidenceBlock
            title="HTTP response"
            value={httpResponse}
          />

          <EvidenceBlock
            title="HTTP headers"
            value={httpHeaders}
          />

          <EvidenceBlock
            title="Redirect chain"
            value={redirectChain}
          />

          <EvidenceBlock
            title="Canonical data"
            value={canonicalData}
          />

          <EvidenceBlock
            title="Indexability data"
            value={indexabilityData}
          />
        </div>
      </section>

      {/* Diagnostics */}

      <section className="rounded-xl border border-slate-200 bg-white p-5">
        <SectionHeading
          title="Page diagnostics"
          description="Technical extraction and crawl diagnostics. These are not automatically classified as confirmed SEO issues."
          icon={<AlertCircle size={17} />}
        />

        {Array.isArray(diagnostics) &&
        diagnostics.length > 0 ? (
          <div className="space-y-3">
            {diagnostics.map((diagnostic, index) => (
              <div
                key={index}
                className="rounded-lg border border-slate-200 bg-slate-50 p-3"
              >
                <p className="text-xs font-medium text-slate-700">
                  {isRecord(diagnostic)
                    ? formatValue(
                        getValue(
                          diagnostic,
                          'message',
                          'description',
                          'category',
                        ),
                      )
                    : formatValue(diagnostic)}
                </p>

                {isRecord(diagnostic) && (
                  <pre className="mt-2 whitespace-pre-wrap break-words text-[10px] leading-5 text-slate-500">
                    {stringifyEvidence(diagnostic)}
                  </pre>
                )}
              </div>
            ))}
          </div>
        ) : (
          <p className="text-xs leading-5 text-slate-500">
            No page diagnostics were returned. This does not imply that every technical check passed.
          </p>
        )}
      </section>
    </div>
  );
}

// ============================================================
// MAIN PAGE PROFILE
// ============================================================

export function PageProfile({
  auditId: providedAuditId,
  pageId: providedPageId,
  onBack,
  className = '',
}: PageProfileProps) {
  // ----------------------------------------------------------
  // ROUTER CONTEXT
  // ----------------------------------------------------------

  const params = useParams<{
    pageId: string;
    page_id: string;
  }>();

  const [searchParams] = useSearchParams();

  const routePageId =
    providedPageId ??
    params.pageId ??
    params.page_id ??
    searchParams.get('page_id') ??
    '';

  // ----------------------------------------------------------
  // SELECTED AUDIT STATE
  // ----------------------------------------------------------

  const [storedAuditId, setStoredAuditId] = useState(
    getSelectedAuditId,
  );

  const [activeTab, setActiveTab] =
    useState<ProfileTab>('overview');

  useEffect(() => {
    const handleAuditChange = (
      event: Event,
    ) => {
      const customEvent = event as CustomEvent<{
        auditId?: string;
      }>;

      setStoredAuditId(
        customEvent.detail?.auditId ?? '',
      );
    };

    const handleStorageChange = () => {
      setStoredAuditId(getSelectedAuditId());
    };

    window.addEventListener(
      AUDIT_SELECTION_EVENT,
      handleAuditChange,
    );

    window.addEventListener(
      'storage',
      handleStorageChange,
    );

    return () => {
      window.removeEventListener(
        AUDIT_SELECTION_EVENT,
        handleAuditChange,
      );

      window.removeEventListener(
        'storage',
        handleStorageChange,
      );
    };
  }, []);

  const auditId =
    providedAuditId ?? storedAuditId;

  const pageId = routePageId;

  // ----------------------------------------------------------
  // PAGE PROFILE QUERY
  // ----------------------------------------------------------

  const profileQuery = useQuery({
    queryKey: [
      'audit-specific',
      auditId,
      'page-profile',
      pageId,
    ],

    queryFn: ({ signal }) =>
      pageApi.getProfile<PageProfileResponse>(
        auditId,
        pageId,
        signal,
      ),

    enabled:
      Boolean(auditId) &&
      Boolean(pageId),

    staleTime: 30_000,
    retry: 1,
  });

  // ----------------------------------------------------------
  // PAGE CONTENT QUERY
  // ----------------------------------------------------------

  const contentQuery = useQuery({
    queryKey: [
      'audit-specific',
      auditId,
      'page-content',
      pageId,
    ],

    queryFn: ({ signal }) =>
      pageApi.getContent<PageContentResponse>(
        auditId,
        pageId,
        signal,
      ),

    enabled:
      Boolean(auditId) &&
      Boolean(pageId) &&
      activeTab === 'content' &&
      profileQuery.isSuccess,

    staleTime: 30_000,
    retry: 1,
  });

  // ----------------------------------------------------------
  // RESOLVE API RESPONSES
  // ----------------------------------------------------------

  const profile = useMemo<UnknownRecord>(
    () => {
      const response = profileQuery.data;

      if (!response) {
        return {};
      }

      if (isRecord(response.profile)) {
        return response.profile;
      }

      return response as UnknownRecord;
    },
    [profileQuery.data],
  );

  const content = useMemo<UnknownRecord>(
    () => {
      const response = contentQuery.data;

      if (!response) {
        return {};
      }

      if (isRecord(response.content)) {
        return response.content;
      }

      return response as UnknownRecord;
    },
    [contentQuery.data],
  );

  // ----------------------------------------------------------
  // NAVIGATION AND ACTIONS
  // ----------------------------------------------------------

  const handleBack = () => {
    if (onBack) {
      onBack();
      return;
    }

    window.history.back();
  };

  const handleRefresh = () => {
    void profileQuery.refetch();

    if (activeTab === 'content') {
      void contentQuery.refetch();
    }
  };

  const handleOpenPage = () => {
    const url = getPageUrl(profile);

    if (!url) {
      toast.error('No page URL is available.');
      return;
    }

    try {
      const parsedUrl = new URL(url);

      if (
        parsedUrl.protocol !== 'http:' &&
        parsedUrl.protocol !== 'https:'
      ) {
        toast.error('This page URL is not safe to open.');
        return;
      }

      window.open(
        parsedUrl.toString(),
        '_blank',
        'noopener,noreferrer',
      );
    } catch {
      toast.error('The page URL is invalid.');
    }
  };

  const handleCopyUrl = async () => {
    const url = getPageUrl(profile);

    if (!url) {
      toast.error('No page URL is available.');
      return;
    }

    try {
      await navigator.clipboard.writeText(url);
      toast.success('Page URL copied.');
    } catch {
      toast.error('Unable to copy the page URL.');
    }
  };

  // ----------------------------------------------------------
  // MISSING CONTEXT
  // ----------------------------------------------------------

  if (!auditId) {
    return (
      <div className="mx-auto w-full max-w-7xl p-6">
        <PageProfileError
          title="No audit selected"
          description="Select an audit from the application header before opening a page profile."
          onRetry={() => {
            setStoredAuditId(getSelectedAuditId());
          }}
        />
      </div>
    );
  }

  if (!pageId) {
    return (
      <div className="mx-auto w-full max-w-7xl p-6">
        <PageProfileError
          title="Page identifier is missing"
          description="Provide a page ID through the pageId prop, route parameter or page_id query parameter."
          onRetry={handleBack}
        />
      </div>
    );
  }

  // ----------------------------------------------------------
  // LOADING STATE
  // ----------------------------------------------------------

  if (profileQuery.isLoading) {
    return (
      <div className="mx-auto w-full max-w-7xl p-6">
        <PageProfileLoading />
      </div>
    );
  }

  // ----------------------------------------------------------
  // ERROR STATE
  // ----------------------------------------------------------

  if (profileQuery.isError) {
    const message =
      profileQuery.error instanceof Error
        ? profileQuery.error.message
        : 'Unable to retrieve the page profile.';

    return (
      <div className="mx-auto w-full max-w-7xl p-6">
        <PageProfileError
          title="Unable to load page profile"
          description={message}
          onRetry={() => {
            void profileQuery.refetch();
          }}
        />
      </div>
    );
  }

  // ----------------------------------------------------------
  // EMPTY RESPONSE
  // ----------------------------------------------------------

  if (
    !profileQuery.data ||
    Object.keys(profile).length === 0
  ) {
    return (
      <div className="mx-auto w-full max-w-7xl p-6">
        <PageProfileError
          title="Page profile is empty"
          description="The backend did not return a usable page profile for this page."
          onRetry={() => {
            void profileQuery.refetch();
          }}
        />
      </div>
    );
  }

  // ----------------------------------------------------------
  // PAGE INFORMATION
  // ----------------------------------------------------------

  const pageTitle = getPageTitle(profile);

  const pageUrl = getPageUrl(profile);

  const httpStatus = getStatusLabel(profile);

  const pageType = formatValue(
    getValue(profile, 'page_type'),
  );

  // ----------------------------------------------------------
  // RENDER
  // ----------------------------------------------------------

  return (
    <main
      className={[
        'mx-auto w-full max-w-7xl min-w-0 p-4 sm:p-6',
        className,
      ]
        .filter(Boolean)
        .join(' ')}
    >

      {/* ====================================================
          PAGE HEADER
          ==================================================== */}

      <div className="mb-6">

        {/* Breadcrumb and actions */}

        <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
          <button
            type="button"
            onClick={handleBack}
            className="inline-flex items-center gap-2 text-xs font-medium text-slate-500 transition-colors hover:text-blue-600"
          >
            <ArrowLeft size={15} />
            Back to pages
          </button>

          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              onClick={handleCopyUrl}
              className="inline-flex h-9 items-center gap-2 rounded-lg border border-slate-200 bg-white px-3 text-xs font-medium text-slate-600 hover:bg-slate-50"
            >
              <Copy size={14} />
              Copy URL
            </button>

            <button
              type="button"
              onClick={handleOpenPage}
              disabled={!pageUrl}
              className="inline-flex h-9 items-center gap-2 rounded-lg border border-slate-200 bg-white px-3 text-xs font-medium text-slate-600 hover:bg-slate-50 disabled:cursor-not-allowed disabled:opacity-50"
            >
              <ExternalLink size={14} />
              Open page
            </button>

            <button
              type="button"
              onClick={handleRefresh}
              disabled={profileQuery.isFetching}
              aria-label="Refresh page profile"
              className="flex h-9 w-9 items-center justify-center rounded-lg border border-slate-200 bg-white text-slate-500 hover:bg-slate-50 disabled:opacity-50"
            >
              <RefreshCw
                size={15}
                className={
                  profileQuery.isFetching
                    ? 'animate-spin'
                    : ''
                }
              />
            </button>
          </div>
        </div>

        {/* Main page identity */}

        <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
          <div className="flex flex-col gap-4">
            <div className="flex items-start gap-3">
              <div className="flex h-11 w-11 shrink-0 items-center justify-center rounded-xl bg-blue-50 text-blue-600">
                <Globe size={22} />
              </div>

              <div className="min-w-0 flex-1">
                <div className="flex flex-wrap items-center gap-2">
                  <h1 className="break-words text-lg font-semibold tracking-tight text-slate-900 sm:text-xl">
                    {pageTitle}
                  </h1>

                  <span
                    className={[
                      'rounded-md px-2 py-1',
                      'text-[10px] font-semibold',
                      getHttpStatusClass(
                        Number(httpStatus),
                      ),
                    ].join(' ')}
                  >
                    HTTP {httpStatus}
                  </span>
                </div>

                <p className="mt-2 break-all text-xs leading-5 text-slate-500">
                  {pageUrl || 'No URL available'}
                </p>

                <div className="mt-3 flex flex-wrap items-center gap-2">
                  <span className="rounded-full bg-slate-100 px-2.5 py-1 text-[10px] font-medium text-slate-600">
                    {pageType}
                  </span>

                  <span className="rounded-full bg-slate-100 px-2.5 py-1 text-[10px] font-medium text-slate-600">
                    Page ID: {pageId}
                  </span>

                  <span className="rounded-full bg-slate-100 px-2.5 py-1 text-[10px] font-medium text-slate-600">
                    Audit: {auditId}
                  </span>
                </div>
              </div>
            </div>
          </div>
        </div>
      </div>

      {/* ====================================================
          PROFILE TABS
          ==================================================== */}

      <div className="mb-6 overflow-x-auto border-b border-slate-200">
        <div
          role="tablist"
          aria-label="Page profile sections"
          className="flex min-w-max items-center gap-6"
        >
          {TAB_ITEMS.map((tab) => {
            const Icon = tab.icon;

            const active =
              activeTab === tab.id;

            return (
              <button
                key={tab.id}
                id={`page-profile-tab-${tab.id}`}
                type="button"
                role="tab"
                aria-selected={active}
                aria-controls={`page-profile-panel-${tab.id}`}
                onClick={() =>
                  setActiveTab(tab.id)
                }
                className={[
                  'relative flex items-center gap-2',
                  'border-b-2 px-1 pb-3 pt-2',
                  'text-xs font-medium transition-colors',
                  active
                    ? 'border-blue-600 text-blue-700'
                    : 'border-transparent text-slate-500 hover:text-slate-800',
                ].join(' ')}
              >
                <Icon size={15} />
                {tab.label}
              </button>
            );
          })}
        </div>
      </div>

      {/* ====================================================
          TAB CONTENT
          ==================================================== */}

      <div
        id={`page-profile-panel-${activeTab}`}
        role="tabpanel"
        aria-labelledby={`page-profile-tab-${activeTab}`}
        className="min-w-0"
      >
        {activeTab === 'overview' && (
          <OverviewTab
            profile={profile}
          />
        )}

        {activeTab === 'content' && (
          <ContentTab
            profile={profile}
            content={content}
            loading={contentQuery.isLoading}
          />
        )}

        {activeTab === 'technical' && (
          <TechnicalTab
            profile={profile}
          />
        )}
      </div>

      {/* ====================================================
          CONTENT QUERY ERROR
          ==================================================== */}

      {activeTab === 'content' &&
        contentQuery.isError && (
          <div
            role="alert"
            className="mt-4 flex items-start gap-3 rounded-lg border border-amber-200 bg-amber-50 p-4"
          >
            <AlertCircle
              size={17}
              className="mt-0.5 shrink-0 text-amber-600"
            />

            <div className="min-w-0">
              <p className="text-xs font-semibold text-amber-800">
                Content endpoint unavailable
              </p>

              <p className="mt-1 break-words text-xs leading-5 text-amber-700">
                {contentQuery.error instanceof Error
                  ? contentQuery.error.message
                  : 'Unable to retrieve extracted content.'}
              </p>

              <button
                type="button"
                onClick={() => {
                  void contentQuery.refetch();
                }}
                className="mt-2 inline-flex items-center gap-1 text-xs font-semibold text-amber-800 hover:underline"
              >
                <RefreshCw size={12} />
                Retry content loading
              </button>
            </div>
          </div>
        )}
    </main>
  );
}

export default PageProfile;
