
/**
 * SEO Auditor — HTML Inspector
 *
 * Execution Step 8: Shared Page Profile Components
 *
 * Responsibilities:
 * - Display original source HTML evidence.
 * - Display rendered HTML evidence.
 * - Switch between source and rendered HTML.
 * - Search within HTML evidence.
 * - Highlight search matches.
 * - Display line and character counts.
 * - Copy HTML evidence.
 * - Download HTML evidence.
 * - Display evidence availability and loading states.
 * - Handle missing and failed evidence requests.
 *
 * Backend endpoints:
 * GET /api/audits/{audit_id}/pages/{page_id}/html/source
 * GET /api/audits/{audit_id}/pages/{page_id}/html/rendered
 *
 * Backend response:
 * FileResponse with media_type="text/html".
 *
 * Security:
 * - HTML is displayed as escaped text.
 * - No dangerouslySetInnerHTML.
 * - No iframe rendering.
 * - No execution of audited website scripts.
 *
 * Dependencies:
 * - React 19
 * - TanStack Query v5
 * - React Router v7
 * - Lucide React
 * - Existing central apiRequest client.
 */

import {
  useCallback,
  useEffect,
  useMemo,
  useState,
} from 'react';

import {
  useQuery,
} from '@tanstack/react-query';

import {
  useParams,
  useSearchParams,
} from 'react-router-dom';

import {
  AlertCircle,
  Check,
  ChevronDown,
  ChevronLeft,
  ChevronRight,
  Code2,
  Copy,
  Download,
  Eye,
  FileCode2,
  FileText,
  Loader2,
  RefreshCw,
  Search,
  X,
  XCircle,
} from 'lucide-react';

import {
  ApiError,
  apiRequest,
} from '../../lib/api-client';

// ============================================================
// SHARED APPLICATION CONTRACT
// ============================================================

const SELECTED_AUDIT_STORAGE_KEY =
  'seo-auditor:selected-audit-id';

const AUDIT_SELECTION_EVENT =
  'seo-auditor:audit-selection-changed';

// ============================================================
// PUBLIC TYPES
// ============================================================

export type HtmlEvidenceKind =
  | 'source'
  | 'rendered';

export interface HtmlInspectorProps {
  /**
   * Audit identifier.
   *
   * When omitted, the component reads the selected
   * audit identifier from the shared application
   * local-storage contract.
   */
  auditId?: string;

  /**
   * Page identifier.
   *
   * When omitted, the component reads pageId or
   * page_id from route parameters or page_id
   * from the URL query string.
   */
  pageId?: string;

  /**
   * Initial evidence view.
   *
   * Defaults to source HTML.
   */
  initialKind?: HtmlEvidenceKind;

  /**
   * Optional page URL displayed in the header.
   */
  pageUrl?: string;

  /**
   * Optional page title.
   */
  title?: string;

  /**
   * Optional CSS class.
   */
  className?: string;

  /**
   * Maximum viewer height.
   *
   * Defaults to 640 pixels.
   */
  maxHeight?: number;

  /**
   * Maximum number of HTML lines rendered.
   *
   * The full HTML remains available for copying
   * and downloading.
   *
   * Defaults to 10000.
   */
  maxRenderedLines?: number;
}

// ============================================================
// INTERNAL TYPES
// ============================================================

interface HtmlEvidenceResult {
  auditId: string;
  pageId: string;
  kind: HtmlEvidenceKind;
  html: string;
  fetchedAt: number;
}

interface SearchMatch {
  lineIndex: number;
  columnIndex: number;
}

interface HighlightSegment {
  text: string;
  matched: boolean;
}

// ============================================================
// CONSTANTS
// ============================================================

const EVIDENCE_TABS: {
  id: HtmlEvidenceKind;
  label: string;
  description: string;
}[] = [
  {
    id: 'source',
    label: 'Source HTML',
    description:
      'Original HTML captured during the crawl.',
  },
  {
    id: 'rendered',
    label: 'Rendered HTML',
    description:
      'HTML captured after browser rendering.',
  },
];

const HTML_MISSING_STATUS = 404;

const DEFAULT_MAX_RENDERED_LINES = 10_000;

// ============================================================
// SAFE VALUE HELPERS
// ============================================================

function isNotEmpty(
  value: string | undefined,
): value is string {
  return (
    typeof value === 'string' &&
    value.trim().length > 0
  );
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

function formatCount(
  value: number,
): string {
  return new Intl.NumberFormat().format(value);
}

function formatFileSize(
  bytes: number,
): string {
  if (!Number.isFinite(bytes) || bytes < 0) {
    return 'Unknown size';
  }

  if (bytes < 1024) {
    return `${bytes} B`;
  }

  if (bytes < 1024 * 1024) {
    return `${(bytes / 1024).toFixed(1)} KB`;
  }

  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
}

function getErrorMessage(
  error: unknown,
): string {
  if (error instanceof ApiError) {
    return error.message;
  }

  if (error instanceof Error) {
    return error.message;
  }

  return 'Unable to retrieve HTML evidence.';
}

function isEvidenceUnavailable(
  error: unknown,
): boolean {
  return (
    error instanceof ApiError &&
    error.status === HTML_MISSING_STATUS
  );
}

// ============================================================
// API REQUEST
// ============================================================

/**
 * Fetch HTML evidence using the actual backend route.
 *
 * The existing pageApi.getHtmlEvidence() helper in
 * api-client.ts requests /html without the required
 * evidence kind.
 *
 * This function deliberately uses the central
 * apiRequest() instead of the incorrect helper.
 *
 * apiRequest() already supports text/html responses
 * and returns the response body as a string.
 */
async function fetchHtmlEvidence(
  auditId: string,
  pageId: string,
  kind: HtmlEvidenceKind,
  signal: AbortSignal,
): Promise<HtmlEvidenceResult> {
  if (!auditId.trim()) {
    throw new Error(
      'A valid audit identifier is required.',
    );
  }

  if (!pageId.trim()) {
    throw new Error(
      'A valid page identifier is required.',
    );
  }

  const encodedAuditId = encodeURIComponent(
    auditId,
  );

  const encodedPageId = encodeURIComponent(
    pageId,
  );

  const html = await apiRequest<string>(
    `/audits/${encodedAuditId}/pages/${encodedPageId}/html/${kind}`,
    {
      method: 'GET',
      signal,
      headers: {
        Accept: 'text/html',
      },
    },
  );

  if (typeof html !== 'string') {
    throw new Error(
      'The HTML evidence endpoint returned an unexpected response.',
    );
  }

  return {
    auditId,
    pageId,
    kind,
    html,
    fetchedAt: Date.now(),
  };
}

// ============================================================
// SEARCH HELPERS
// ============================================================

function findSearchMatches(
  lines: string[],
  query: string,
): SearchMatch[] {
  const normalizedQuery = query.trim().toLowerCase();

  if (!normalizedQuery) {
    return [];
  }

  const matches: SearchMatch[] = [];

  for (
    let lineIndex = 0;
    lineIndex < lines.length;
    lineIndex += 1
  ) {
    const line = lines[lineIndex];

    const normalizedLine = line.toLowerCase();

    let position = 0;

    while (position < normalizedLine.length) {
      const foundAt = normalizedLine.indexOf(
        normalizedQuery,
        position,
      );

      if (foundAt === -1) {
        break;
      }

      matches.push({
        lineIndex,
        columnIndex: foundAt,
      });

      position = foundAt + normalizedQuery.length;
    }
  }

  return matches;
}

function highlightLine(
  line: string,
  query: string,
): HighlightSegment[] {
  const normalizedQuery = query.trim().toLowerCase();

  if (!normalizedQuery) {
    return [
      {
        text: line,
        matched: false,
      },
    ];
  }

  const segments: HighlightSegment[] = [];

  const normalizedLine = line.toLowerCase();

  let currentPosition = 0;

  while (currentPosition < line.length) {
    const matchIndex = normalizedLine.indexOf(
      normalizedQuery,
      currentPosition,
    );

    if (matchIndex === -1) {
      segments.push({
        text: line.slice(currentPosition),
        matched: false,
      });

      break;
    }

    if (matchIndex > currentPosition) {
      segments.push({
        text: line.slice(
          currentPosition,
          matchIndex,
        ),
        matched: false,
      });
    }

    const matchEnd =
      matchIndex + normalizedQuery.length;

    segments.push({
      text: line.slice(
        matchIndex,
        matchEnd,
      ),
      matched: true,
    });

    currentPosition = matchEnd;
  }

  if (segments.length === 0) {
    segments.push({
      text: '',
      matched: false,
    });
  }

  return segments;
}

// ============================================================
// STATUS COMPONENTS
// ============================================================

interface StatusBadgeProps {
  label: string;
  variant?: 'success' | 'warning' | 'neutral';
}

function StatusBadge({
  label,
  variant = 'neutral',
}: StatusBadgeProps) {
  const classes = {
    success:
      'bg-green-50 text-green-700 ring-green-200',

    warning:
      'bg-amber-50 text-amber-700 ring-amber-200',

    neutral:
      'bg-slate-100 text-slate-600 ring-slate-200',
  };

  return (
    <span
      className={[
        'inline-flex items-center rounded-full',
        'px-2.5 py-1 text-[10px] font-semibold',
        'ring-1 ring-inset',
        classes[variant],
      ].join(' ')}
    >
      {label}
    </span>
  );
}

// ============================================================
// LOADING STATE
// ============================================================

function HtmlLoadingState() {
  return (
    <div
      role="status"
      className="flex min-h-72 flex-col items-center justify-center gap-3"
    >
      <Loader2
        size={27}
        className="animate-spin text-blue-600"
      />

      <p className="text-sm font-medium text-slate-700">
        Loading HTML evidence...
      </p>

      <p className="text-xs text-slate-400">
        Retrieving the requested HTML file from the local audit archive.
      </p>
    </div>
  );
}

// ============================================================
// ERROR STATE
// ============================================================

interface HtmlErrorStateProps {
  title: string;
  description: string;
  onRetry?: () => void;
}

function HtmlErrorState({
  title,
  description,
  onRetry,
}: HtmlErrorStateProps) {
  return (
    <div
      role="alert"
      className="flex min-h-72 flex-col items-center justify-center px-6 text-center"
    >
      <div className="mb-4 flex h-12 w-12 items-center justify-center rounded-xl bg-red-50 text-red-500">
        <AlertCircle size={24} />
      </div>

      <h3 className="text-sm font-semibold text-slate-800">
        {title}
      </h3>

      <p className="mt-2 max-w-lg break-words text-xs leading-5 text-slate-500">
        {description}
      </p>

      {onRetry && (
        <button
          type="button"
          onClick={onRetry}
          className="mt-5 inline-flex h-9 items-center gap-2 rounded-lg bg-blue-600 px-4 text-xs font-semibold text-white hover:bg-blue-700"
        >
          <RefreshCw size={14} />
          Retry request
        </button>
      )}
    </div>
  );
}

// ============================================================
// HTML VIEWER
// ============================================================

interface HtmlCodeViewerProps {
  html: string;
  query: string;
  maxHeight: number;
  maxRenderedLines: number;
  activeMatchLine?: number;
}

function HtmlCodeViewer({
  html,
  query,
  maxHeight,
  maxRenderedLines,
  activeMatchLine,
}: HtmlCodeViewerProps) {
  const lines = useMemo(
    () => html.split(/\r\n|\n|\r/),
    [html],
  );

  const visibleLines = useMemo(
    () => lines.slice(0, maxRenderedLines),
    [lines, maxRenderedLines],
  );

  const truncated =
    lines.length > maxRenderedLines;

  return (
    <div
      className="overflow-auto bg-slate-950"
      style={{
        maxHeight,
      }}
    >
      <div className="min-w-max font-mono text-[11px] leading-6">
        {visibleLines.map((line, index) => {
          const segments = highlightLine(
            line,
            query,
          );

          const isActiveMatch =
            activeMatchLine === index;

          return (
            <div
              key={index}
              className={[
                'flex min-h-6',
                isActiveMatch
                  ? 'bg-blue-900/40'
                  : index % 2 === 0
                    ? 'bg-transparent'
                    : 'bg-white/[0.015]',
              ].join(' ')}
            >
              {/* Line number */}

              <span
                aria-hidden="true"
                className={[
                  'sticky left-0 z-10',
                  'w-14 shrink-0 select-none',
                  'border-r border-slate-800',
                  'bg-slate-950 px-3 text-right',
                  isActiveMatch
                    ? 'text-blue-300'
                    : 'text-slate-600',
                ].join(' ')}
              >
                {formatCount(index + 1)}
              </span>

              {/* HTML text */}

              <code className="whitespace-pre px-4 text-slate-300">
                {segments.map(
                  (segment, segmentIndex) => (
                    segment.matched ? (
                      <mark
                        key={segmentIndex}
                        className={[
                          'rounded-sm bg-yellow-300',
                          'px-0.5 text-slate-950',
                          isActiveMatch
                            ? 'ring-2 ring-blue-400'
                            : '',
                        ].join(' ')}
                      >
                        {segment.text}
                      </mark>
                    ) : (
                      <span key={segmentIndex}>
                        {segment.text}
                      </span>
                    )
                  ),
                )}

                {line.length === 0 ? ' ' : null}
              </code>
            </div>
          );
        })}
      </div>

      {truncated && (
        <div className="sticky bottom-0 border-t border-amber-700 bg-amber-950/95 px-4 py-3 text-xs text-amber-200">
          Showing the first{' '}
          {formatCount(maxRenderedLines)} lines out of{' '}
          {formatCount(lines.length)}.

          The complete HTML remains available through
          the Copy and Download actions.
        </div>
      )}
    </div>
  );
}

// ============================================================
// MAIN HTML INSPECTOR
// ============================================================

export function HtmlInspector({
  auditId: providedAuditId,
  pageId: providedPageId,
  initialKind = 'source',
  pageUrl,
  title,
  className = '',
  maxHeight = 640,
  maxRenderedLines = DEFAULT_MAX_RENDERED_LINES,
}: HtmlInspectorProps) {
  // ----------------------------------------------------------
  // ROUTER PARAMETERS
  // ----------------------------------------------------------

  const params = useParams<{
    pageId: string;
    page_id: string;
  }>();

  const [searchParams] = useSearchParams();

  const pageId =
    providedPageId ??
    params.pageId ??
    params.page_id ??
    searchParams.get('page_id') ??
    '';

  // ----------------------------------------------------------
  // SELECTED AUDIT
  // ----------------------------------------------------------

  const [storedAuditId, setStoredAuditId] =
    useState(getSelectedAuditId);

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

  // ----------------------------------------------------------
  // LOCAL VIEW STATE
  // ----------------------------------------------------------

  const [activeKind, setActiveKind] =
    useState<HtmlEvidenceKind>(initialKind);

  const [searchInput, setSearchInput] =
    useState('');

  const [searchVisible, setSearchVisible] =
    useState(false);

  const [activeMatchIndex, setActiveMatchIndex] =
    useState(0);

  const [copied, setCopied] =
    useState(false);

  const [downloaded, setDownloaded] =
    useState(false);

  // ----------------------------------------------------------
  // QUERY
  // ----------------------------------------------------------

  const evidenceQuery = useQuery({
    queryKey: [
      'audit-specific',
      auditId,
      'html-evidence',
      pageId,
      activeKind,
    ],

    queryFn: ({ signal }) =>
      fetchHtmlEvidence(
        auditId,
        pageId,
        activeKind,
        signal,
      ),

    enabled:
      Boolean(auditId) &&
      Boolean(pageId),

    staleTime: 60_000,
    retry: (failureCount, error) => {
      if (
        error instanceof ApiError &&
        error.status >= 400 &&
        error.status < 500
      ) {
        return false;
      }

      return failureCount < 1;
    },
  });

  // ----------------------------------------------------------
  // HTML CONTENT
  // ----------------------------------------------------------

  const html =
    evidenceQuery.data?.html ?? '';

  const lines = useMemo(
    () => html.split(/\r\n|\n|\r/),
    [html],
  );

  // ----------------------------------------------------------
  // SEARCH MATCHES
  // ----------------------------------------------------------

  const matches = useMemo(
    () =>
      findSearchMatches(
        lines,
        searchInput,
      ),
    [
      lines,
      searchInput,
    ],
  );

  useEffect(() => {
    setActiveMatchIndex(0);
  }, [
    searchInput,
    activeKind,
  ]);

  const activeMatch =
    matches.length > 0
      ? matches[
          activeMatchIndex % matches.length
        ]
      : undefined;

  // ----------------------------------------------------------
  // RESET FEEDBACK
  // ----------------------------------------------------------

  useEffect(() => {
    setCopied(false);
    setDownloaded(false);
  }, [
    activeKind,
    auditId,
    pageId,
  ]);

  // ----------------------------------------------------------
  // COPY HTML
  // ----------------------------------------------------------

  const handleCopy = useCallback(
    async () => {
      if (!html) {
        return;
      }

      try {
        await navigator.clipboard.writeText(html);

        setCopied(true);

        window.setTimeout(() => {
          setCopied(false);
        }, 1800);
      } catch {
        setCopied(false);
      }
    },
    [html],
  );

  // ----------------------------------------------------------
  // DOWNLOAD HTML
  // ----------------------------------------------------------

  const handleDownload = useCallback(() => {
    if (!html) {
      return;
    }

    const blob = new Blob(
      [html],
      {
        type: 'text/html;charset=utf-8',
      },
    );

    const objectUrl =
      URL.createObjectURL(blob);

    const link = document.createElement('a');

    link.href = objectUrl;

    link.download =
      `${pageId}-${activeKind}.html`;

    document.body.appendChild(link);

    link.click();

    link.remove();

    URL.revokeObjectURL(objectUrl);

    setDownloaded(true);

    window.setTimeout(() => {
      setDownloaded(false);
    }, 1800);
  }, [
    html,
    pageId,
    activeKind,
  ]);

  // ----------------------------------------------------------
  // SEARCH NAVIGATION
  // ----------------------------------------------------------

  const handleNextMatch = () => {
    if (matches.length === 0) {
      return;
    }

    setActiveMatchIndex(
      (current) =>
        (current + 1) % matches.length,
    );
  };

  const handlePreviousMatch = () => {
    if (matches.length === 0) {
      return;
    }

    setActiveMatchIndex(
      (current) =>
        (current - 1 + matches.length) %
        matches.length,
    );
  };

  const handleClearSearch = () => {
    setSearchInput('');
    setActiveMatchIndex(0);
  };

  // ----------------------------------------------------------
  // EVIDENCE SIZE
  // ----------------------------------------------------------

  const htmlSize =
    new Blob([html]).size;

  const lineCount = lines.length;

  const hasHtml =
    Boolean(evidenceQuery.data) &&
    html.length > 0;

  // ----------------------------------------------------------
  // MISSING AUDIT
  // ----------------------------------------------------------

  if (!auditId) {
    return (
      <div
        className={[
          'rounded-xl border border-slate-200 bg-white',
          className,
        ]
          .filter(Boolean)
          .join(' ')}
      >
        <HtmlErrorState
          title="No audit selected"
          description="Select an audit from the application header before retrieving HTML evidence."
        />
      </div>
    );
  }

  // ----------------------------------------------------------
  // MISSING PAGE
  // ----------------------------------------------------------

  if (!pageId) {
    return (
      <div
        className={[
          'rounded-xl border border-slate-200 bg-white',
          className,
        ]
          .filter(Boolean)
          .join(' ')}
      >
        <HtmlErrorState
          title="Page identifier is missing"
          description="Provide a page ID through the pageId prop, route parameter or page_id query parameter."
        />
      </div>
    );
  }

  // ----------------------------------------------------------
  // ACTIVE TAB INFORMATION
  // ----------------------------------------------------------

  const activeTab = EVIDENCE_TABS.find(
    (tab) => tab.id === activeKind,
  );

  // ----------------------------------------------------------
  // RENDER
  // ----------------------------------------------------------

  return (
    <section
      className={[
        'w-full min-w-0 overflow-hidden',
        'rounded-xl border border-slate-200 bg-white',
        className,
      ]
        .filter(Boolean)
        .join(' ')}
    >

      {/* ====================================================
          HEADER
          ==================================================== */}

      <div className="border-b border-slate-200 p-4 sm:p-5">

        <div className="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">

          <div className="min-w-0">
            <div className="flex items-center gap-2">
              <Code2
                size={18}
                className="text-slate-500"
              />

              <h2 className="text-sm font-semibold text-slate-900">
                HTML Inspector
              </h2>
            </div>

            {title && (
              <p className="mt-1 break-words text-xs text-slate-600">
                {title}
              </p>
            )}

            {pageUrl && (
              <p className="mt-1 break-all text-[11px] leading-5 text-slate-400">
                {pageUrl}
              </p>
            )}

            <p className="mt-1 text-[10px] text-slate-400">
              Audit: {auditId} · Page: {pageId}
            </p>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            {hasHtml && (
              <StatusBadge
                label="Evidence available"
                variant="success"
              />
            )}

            <button
              type="button"
              onClick={() => {
                void evidenceQuery.refetch();
              }}
              disabled={evidenceQuery.isFetching}
              aria-label="Refresh HTML evidence"
              className="flex h-9 w-9 items-center justify-center rounded-lg border border-slate-200 bg-white text-slate-500 hover:bg-slate-50 disabled:cursor-not-allowed disabled:opacity-50"
            >
              <RefreshCw
                size={15}
                className={
                  evidenceQuery.isFetching
                    ? 'animate-spin'
                    : ''
                }
              />
            </button>
          </div>
        </div>
      </div>

      {/* ====================================================
          SOURCE / RENDERED TABS
          ==================================================== */}

      <div className="border-b border-slate-200 px-4 pt-3">
        <div
          role="tablist"
          aria-label="HTML evidence type"
          className="flex items-center gap-5"
        >
          {EVIDENCE_TABS.map((tab) => {
            const selected =
              activeKind === tab.id;

            const Icon =
              tab.id === 'source'
                ? FileCode2
                : Eye;

            return (
              <button
                key={tab.id}
                type="button"
                role="tab"
                aria-selected={selected}
                onClick={() =>
                  setActiveKind(tab.id)
                }
                className={[
                  'relative flex items-center gap-2',
                  'border-b-2 px-1 pb-3 pt-2',
                  'text-xs font-medium transition-colors',
                  selected
                    ? 'border-blue-600 text-blue-700'
                    : 'border-transparent text-slate-500 hover:text-slate-800',
                ].join(' ')}
              >
                <Icon size={14} />

                {tab.label}
              </button>
            );
          })}
        </div>
      </div>

      {/* ====================================================
          EVIDENCE DESCRIPTION
          ==================================================== */}

      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-100 bg-slate-50 px-4 py-3">
        <p className="text-[11px] text-slate-500">
          {activeTab?.description}
        </p>

        <StatusBadge
          label={
            activeKind === 'source'
              ? 'Original evidence'
              : 'Rendered evidence'
          }
          variant="neutral"
        />
      </div>

      {/* ====================================================
          LOADING STATE
          ==================================================== */}

      {evidenceQuery.isLoading && (
        <HtmlLoadingState />
      )}

      {/* ====================================================
          ERROR STATE
          ==================================================== */}

      {evidenceQuery.isError && (
        <HtmlErrorState
          title={
            isEvidenceUnavailable(
              evidenceQuery.error,
            )
              ? `${activeKind === 'source' ? 'Source' : 'Rendered'} HTML evidence unavailable`
              : 'Unable to retrieve HTML evidence'
          }
          description={
            isEvidenceUnavailable(
              evidenceQuery.error,
            )
              ? `The backend returned HTTP 404. ${activeKind === 'source' ? 'Original source HTML' : 'Rendered HTML'} has not been stored for this page, or the evidence file could not be found.`
              : getErrorMessage(
                  evidenceQuery.error,
                )
          }
          onRetry={() => {
            void evidenceQuery.refetch();
          }}
        />
      )}

      {/* ====================================================
          EMPTY EVIDENCE
          ==================================================== */}

      {evidenceQuery.isSuccess &&
        !hasHtml && (
          <div className="flex min-h-64 flex-col items-center justify-center px-6 text-center">
            <div className="mb-3 flex h-12 w-12 items-center justify-center rounded-xl bg-slate-100 text-slate-400">
              <FileText size={23} />
            </div>

            <p className="text-sm font-semibold text-slate-700">
              HTML evidence is empty
            </p>

            <p className="mt-2 max-w-md text-xs leading-5 text-slate-500">
              The backend returned an empty HTML document. This is different from a missing evidence file.
            </p>
          </div>
        )}

      {/* ====================================================
          EVIDENCE TOOLBAR
          ==================================================== */}

      {hasHtml && (
        <>
          <div className="flex flex-col gap-3 border-b border-slate-200 bg-slate-50 p-3">

            {/* Search */}

            <div className="flex flex-wrap items-center justify-between gap-3">
              <div className="flex min-w-0 flex-1 items-center gap-2">
                <button
                  type="button"
                  onClick={() =>
                    setSearchVisible(
                      (current) => !current,
                    )
                  }
                  aria-expanded={searchVisible}
                  className={[
                    'flex h-8 items-center gap-2',
                    'rounded-lg border border-slate-200',
                    'bg-white px-3 text-xs font-medium',
                    'text-slate-600 hover:bg-slate-50',
                  ].join(' ')}
                >
                  <Search size={14} />
                  Find in HTML
                  <ChevronDown
                    size={13}
                    className={
                      searchVisible
                        ? 'rotate-180'
                        : ''
                    }
                  />
                </button>

                {searchVisible && (
                  <div className="flex min-w-0 flex-1 items-center gap-1 rounded-lg border border-slate-200 bg-white px-2">
                    <Search
                      size={13}
                      className="shrink-0 text-slate-400"
                    />

                    <input
                      type="search"
                      value={searchInput}
                      onChange={(event) =>
                        setSearchInput(
                          event.target.value,
                        )
                      }
                      placeholder="Search HTML..."
                      aria-label="Search HTML evidence"
                      className="h-8 min-w-0 flex-1 bg-transparent text-xs text-slate-700 outline-none placeholder:text-slate-400"
                    />

                    {searchInput && (
                      <button
                        type="button"
                        onClick={handleClearSearch}
                        aria-label="Clear search"
                        className="rounded p-1 text-slate-400 hover:bg-slate-100"
                      >
                        <X size={13} />
                      </button>
                    )}
                  </div>
                )}
              </div>

              {/* Search navigation */}

              {searchVisible &&
                searchInput.trim() && (
                  <div className="flex shrink-0 items-center gap-2">
                    <span className="text-[10px] text-slate-500">
                      {matches.length > 0
                        ? `${formatCount(activeMatchIndex + 1)} of ${formatCount(matches.length)}`
                        : 'No matches'}
                    </span>

                    <button
                      type="button"
                      onClick={handlePreviousMatch}
                      disabled={matches.length === 0}
                      aria-label="Previous match"
                      className="flex h-7 w-7 items-center justify-center rounded-md border border-slate-200 bg-white text-slate-500 hover:bg-slate-100 disabled:opacity-40"
                    >
                      <ChevronLeft size={14} />
                    </button>

                    <button
                      type="button"
                      onClick={handleNextMatch}
                      disabled={matches.length === 0}
                      aria-label="Next match"
                      className="flex h-7 w-7 items-center justify-center rounded-md border border-slate-200 bg-white text-slate-500 hover:bg-slate-100 disabled:opacity-40"
                    >
                      <ChevronRight size={14} />
                    </button>
                  </div>
                )}
            </div>

            {/* Copy and download actions */}

            <div className="flex flex-wrap items-center justify-between gap-3">
              <div className="flex flex-wrap items-center gap-3 text-[10px] text-slate-500">
                <span>
                  {formatCount(lineCount)} lines
                </span>

                <span>
                  {formatCount(html.length)} characters
                </span>

                <span>
                  {formatFileSize(htmlSize)}
                </span>
              </div>

              <div className="flex items-center gap-2">
                <button
                  type="button"
                  onClick={() => {
                    void handleCopy();
                  }}
                  className="inline-flex h-8 items-center gap-2 rounded-lg border border-slate-200 bg-white px-3 text-xs font-medium text-slate-600 hover:bg-slate-50"
                >
                  {copied ? (
                    <Check size={13} />
                  ) : (
                    <Copy size={13} />
                  )}

                  {copied ? 'Copied' : 'Copy HTML'}
                </button>

                <button
                  type="button"
                  onClick={handleDownload}
                  className="inline-flex h-8 items-center gap-2 rounded-lg bg-blue-600 px-3 text-xs font-medium text-white hover:bg-blue-700"
                >
                  {downloaded ? (
                    <Check size={13} />
                  ) : (
                    <Download size={13} />
                  )}

                  {downloaded
                    ? 'Downloaded'
                    : 'Download'}
                </button>
              </div>
            </div>
          </div>

          {/* ==================================================
              HTML CODE VIEWER
              ================================================== */}

          <HtmlCodeViewer
            html={html}
            query={searchInput}
            maxHeight={maxHeight}
            maxRenderedLines={Math.max(
              1,
              maxRenderedLines,
            )}
            activeMatchLine={
              activeMatch?.lineIndex
            }
          />

          {/* ==================================================
              VIEWER FOOTER
              ================================================== */}

          <div className="flex flex-wrap items-center justify-between gap-2 border-t border-slate-200 bg-slate-50 px-4 py-3">
            <div className="flex items-center gap-2 text-[10px] text-slate-500">
              <Code2 size={13} />

              <span>
                Read-only HTML evidence
              </span>
            </div>

            <span className="text-[10px] text-slate-400">
              Retrieved{' '}
              {evidenceQuery.data
                ? new Date(
                    evidenceQuery.data.fetchedAt,
                  ).toLocaleTimeString()
                : '—'}
            </span>
          </div>
        </>
      )}
    </section>
  );
}

export default HtmlInspector;
