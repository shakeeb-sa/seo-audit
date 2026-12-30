
/**
 * SEO Auditor — Content Reader
 *
 * Execution Step 8: Shared Page Profile Components
 *
 * Responsibilities:
 * - Display extracted page content in a readable format.
 * - Preserve paragraph and heading structure when available.
 * - Display main, visible and hidden text separately.
 * - Support source and rendered extraction results.
 * - Display content statistics.
 * - Display extraction method and confidence.
 * - Display extraction diagnostics.
 * - Preserve the distinction between missing, empty,
 *   unavailable and failed extraction states.
 *
 * Backend source:
 * - extraction/content.py
 * - api/routes/pages.py
 *
 * Backend endpoint:
 * GET /api/audits/{audit_id}/pages/{page_id}/content
 *
 * Integration:
 * Pass the content object returned by pageApi.getContent().
 *
 * Security:
 * This component renders extracted content as React text.
 * It does not inject untrusted HTML into the document.
 */

import {
  useMemo,
  useState,
  type ReactNode,
} from 'react';

import {
  Activity,
  AlertCircle,
  Check,
  ChevronDown,
  Copy,
  FileText,
  Info,
  Languages,
  List,
  PanelTop,
  RefreshCw,
  Search,
  Type,
  Eye,
  EyeOff,
} from 'lucide-react';

// ============================================================
// PUBLIC TYPES
// ============================================================

export interface ContentReaderProps {
  /**
   * Content object returned by the page content endpoint.
   *
   * This can be the response's `content` property or
   * the complete response object.
   */
  content: unknown;

  /**
   * Optional page title.
   */
  title?: string;

  /**
   * Optional externally supplied word count.
   */
  wordCount?: number;

  /**
   * Optional extraction state.
   */
  extractionState?: string;

  /**
   * Whether content is currently being loaded.
   */
  loading?: boolean;

  /**
   * Optional loading or API error message.
   */
  error?: string | null;

  /**
   * Optional retry callback.
   */
  onRetry?: () => void;

  /**
   * Optional additional CSS classes.
   */
  className?: string;

  /**
   * Maximum height of the main content viewer.
   *
   * Defaults to 560 pixels.
   */
  maxHeight?: number;
}

// ============================================================
// INTERNAL TYPES
// ============================================================

type UnknownRecord = Record<string, unknown>;

type ContentViewType =
  | 'main'
  | 'visible'
  | 'hidden';

interface ContentView {
  id: ContentViewType;
  label: string;
  text: string;
  description: string;
}

interface ContentStatistics {
  wordCount?: number;
  characterCount?: number;
  characterCountWithoutSpaces?: number;
  sentenceCount?: number;
  paragraphCount?: number;
  averageWordLength?: number;
  averageSentenceLength?: number;
}

interface ContentExtractionInfo {
  method?: string;
  confidence?: number;
  fallbackUsed?: boolean;
  error?: string;
  source?: string;
  language?: string;
}

interface ContentDiagnostic {
  category?: string;
  message: string;
  severity?: string;
  source?: string;
  fieldName?: string;
  details?: unknown;
}

interface ParsedContent {
  mainText: string;
  visibleText: string;
  hiddenText: string;
  snapshot: string;
  statistics: ContentStatistics;
  extraction: ContentExtractionInfo;
  diagnostics: ContentDiagnostic[];
  availableViews: ContentView[];
  contentAvailable: boolean;
  extractionState: string;
  references: unknown;
  summary: unknown;
}

// ============================================================
// CONSTANTS
// ============================================================

const EMPTY_CONTENT_MESSAGE =
  'No extracted content is available.';

const EXTRACTION_STATE_LABELS: Record<
  string,
  string
> = {
  present: 'Available',
  completed: 'Completed',
  missing: 'Missing',
  empty: 'Empty',
  not_checked: 'Not checked',
  not_available: 'Not available',
  fetch_failed: 'Fetch failed',
  parse_failed: 'Parsing failed',
  blocked: 'Blocked',
  not_applicable: 'Not applicable',
  failed: 'Failed',
  partial: 'Partially extracted',
};

const SEVERITY_CLASSES: Record<
  string,
  string
> = {
  info: 'border-blue-200 bg-blue-50 text-blue-700',
  warning: 'border-amber-200 bg-amber-50 text-amber-700',
  error: 'border-red-200 bg-red-50 text-red-700',
  critical: 'border-red-300 bg-red-50 text-red-800',
};

// ============================================================
// SAFE DATA HELPERS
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

function getNestedRecord(
  record: UnknownRecord,
  ...keys: string[]
): UnknownRecord {
  for (const key of keys) {
    const value = record[key];

    if (isRecord(value)) {
      return value;
    }
  }

  return {};
}

function getText(
  value: unknown,
): string {
  if (typeof value === 'string') {
    return value;
  }

  if (
    typeof value === 'number' ||
    typeof value === 'boolean'
  ) {
    return String(value);
  }

  return '';
}

function getFiniteNumber(
  value: unknown,
): number | undefined {
  if (
    typeof value === 'number' &&
    Number.isFinite(value)
  ) {
    return value;
  }

  if (
    typeof value === 'string' &&
    value.trim() !== ''
  ) {
    const parsed = Number(value);

    if (Number.isFinite(parsed)) {
      return parsed;
    }
  }

  return undefined;
}

function getBoolean(
  value: unknown,
): boolean | undefined {
  if (typeof value === 'boolean') {
    return value;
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

function formatNumber(
  value: number | undefined,
): string {
  if (value === undefined) {
    return 'Not available';
  }

  return new Intl.NumberFormat().format(value);
}

function formatConfidence(
  value: number | undefined,
): string {
  if (value === undefined) {
    return 'Not available';
  }

  const percentage =
    value >= 0 && value <= 1
      ? value * 100
      : value;

  return `${percentage.toFixed(1)}%`;
}

function normalizeState(
  value: unknown,
): string {
  if (typeof value !== 'string') {
    return 'not_available';
  }

  return value.trim().toLowerCase() ||
    'not_available';
}

function resolveStateLabel(
  state: string,
): string {
  return (
    EXTRACTION_STATE_LABELS[state] ??
    formatLabel(state)
  );
}

function resolveSeverityClass(
  severity: string | undefined,
): string {
  if (!severity) {
    return SEVERITY_CLASSES.info;
  }

  return (
    SEVERITY_CLASSES[severity.toLowerCase()] ??
    SEVERITY_CLASSES.info
  );
}

// ============================================================
// EXTRACTION RESULT RESOLUTION
// ============================================================

/**
 * Resolve the source and rendered extraction payloads.
 *
 * Supports the extraction structure used by the
 * backend content extraction and analysis modules.
 */
function resolveExtractionResults(
  record: UnknownRecord,
): {
  source: UnknownRecord;
  rendered: UnknownRecord;
} {
  const extractionResults = getNestedRecord(
    record,
    'extraction_results',
  );

  const sourceResults = getNestedRecord(
    record,
    'source_results',
  );

  const renderedResults = getNestedRecord(
    record,
    'rendered_results',
  );

  const sourceRoot = getNestedRecord(
    extractionResults,
    'source',
  );

  const renderedRoot = getNestedRecord(
    extractionResults,
    'rendered',
  );

  const sourceContent = getNestedRecord(
    sourceRoot,
    'content',
  );

  const renderedContent = getNestedRecord(
    renderedRoot,
    'content',
  );

  const sourceNested = getNestedRecord(
    sourceContent,
    'source',
  );

  const renderedNested = getNestedRecord(
    renderedContent,
    'rendered',
    'source',
  );

  const directSourceContent = getNestedRecord(
    sourceResults,
    'content',
  );

  const directRenderedContent = getNestedRecord(
    renderedResults,
    'content',
  );

  return {
    source: {
      ...sourceContent,
      ...sourceNested,
      ...directSourceContent,
    },

    rendered: {
      ...renderedContent,
      ...renderedNested,
      ...directRenderedContent,
    },
  };
}

// ============================================================
// STATISTICS RESOLUTION
// ============================================================

function resolveStatistics(
  record: UnknownRecord,
  source: UnknownRecord,
): ContentStatistics {
  const suppliedStatistics = getNestedRecord(
    record,
    'main_content_statistics',
    'statistics',
  );

  const sourceStatistics = getNestedRecord(
    source,
    'main_content_statistics',
    'statistics',
  );

  const statistics = {
    ...sourceStatistics,
    ...suppliedStatistics,
  };

  const wordCount = getFiniteNumber(
    getValue(
      statistics,
      'word_count',
    ) ??
    getValue(
      record,
      'word_count',
      'main_content_word_count',
      'content_word_count',
    ) ??
    getValue(
      source,
      'main_content_word_count',
    ),
  );

  const characterCount = getFiniteNumber(
    getValue(
      statistics,
      'character_count',
    ),
  );

  const characterCountWithoutSpaces =
    getFiniteNumber(
      getValue(
        statistics,
        'character_count_without_spaces',
      ),
    );

  const sentenceCount = getFiniteNumber(
    getValue(
      statistics,
      'sentence_count',
    ),
  );

  const paragraphCount = getFiniteNumber(
    getValue(
      statistics,
      'paragraph_count',
    ),
  );

  const averageWordLength = getFiniteNumber(
    getValue(
      statistics,
      'average_word_length',
    ),
  );

  const averageSentenceLength = getFiniteNumber(
    getValue(
      statistics,
      'average_sentence_length',
    ),
  );

  return {
    wordCount,
    characterCount,
    characterCountWithoutSpaces,
    sentenceCount,
    paragraphCount,
    averageWordLength,
    averageSentenceLength,
  };
}

// ============================================================
// DIAGNOSTIC RESOLUTION
// ============================================================

function resolveDiagnostics(
  record: UnknownRecord,
): ContentDiagnostic[] {
  const diagnostics = getValue(
    record,
    'diagnostics',
  );

  if (!Array.isArray(diagnostics)) {
    return [];
  }

  return diagnostics.map((item) => {
    if (typeof item === 'string') {
      return {
        message: item,
      };
    }

    if (!isRecord(item)) {
      return {
        message: String(item),
      };
    }

    return {
      category: getText(
        getValue(item, 'category'),
      ),

      message:
        getText(
          getValue(
            item,
            'message',
            'description',
          ),
        ) || 'Content extraction diagnostic',

      severity: getText(
        getValue(item, 'severity'),
      ),

      source: getText(
        getValue(item, 'source'),
      ),

      fieldName: getText(
        getValue(
          item,
          'field_name',
          'fieldName',
        ),
      ),

      details: getValue(
        item,
        'details',
      ),
    };
  });
}

// ============================================================
// CONTENT PARSING
// ============================================================

/**
 * Resolve readable text from a content payload.
 *
 * The backend may provide a content snapshot, direct
 * main-content fields or nested extraction results.
 *
 * HTML strings are intentionally not interpreted as
 * executable HTML. This component renders plain text.
 */
function parseContent(
  input: unknown,
  suppliedWordCount?: number,
  suppliedExtractionState?: string,
): ParsedContent {
  const outer = isRecord(input)
    ? input
    : {};

  const record = isRecord(outer.content)
    ? outer.content
    : outer;

  const extraction = resolveExtractionResults(
    record,
  );

  const source = extraction.source;

  const rendered = extraction.rendered;

  // ----------------------------------------------------------
  // MAIN CONTENT
  // ----------------------------------------------------------

  const mainText =
    getText(
      getValue(
        record,
        'main_content_text',
        'main_content',
        'extracted_main_content',
      ),
    ) ||
    getText(
      getValue(
        source,
        'main_content_text',
        'main_content',
        'text',
      ),
    ) ||
    getText(
      getValue(
        rendered,
        'main_content_text',
        'main_content',
        'text',
      ),
    );

  // ----------------------------------------------------------
  // VISIBLE TEXT
  // ----------------------------------------------------------

  const visibleText =
    getText(
      getValue(
        record,
        'visible_text',
        'extracted_visible_text',
      ),
    ) ||
    getText(
      getValue(
        source,
        'visible_text',
      ),
    ) ||
    getText(
      getValue(
        rendered,
        'visible_text',
      ),
    );

  // ----------------------------------------------------------
  // HIDDEN TEXT
  // ----------------------------------------------------------

  const hiddenText =
    getText(
      getValue(
        record,
        'hidden_text',
      ),
    ) ||
    getText(
      getValue(
        source,
        'hidden_text',
      ),
    ) ||
    getText(
      getValue(
        rendered,
        'hidden_text',
      ),
    );

  // ----------------------------------------------------------
  // CONTENT SNAPSHOT
  // ----------------------------------------------------------

  const snapshotValue = getValue(
    record,
    'content_snapshot',
  );

  const snapshot =
    typeof snapshotValue === 'string'
      ? snapshotValue
      : '';

  // ----------------------------------------------------------
  // SUMMARY
  // ----------------------------------------------------------

  const summary = getNestedRecord(
    record,
    'extraction_summary',
    'summary',
  );

  // ----------------------------------------------------------
  // EXTRACTION INFORMATION
  // ----------------------------------------------------------

  const sourceMethod = getValue(
    source,
    'extraction_method',
    'method',
  );

  const renderedMethod = getValue(
    rendered,
    'extraction_method',
    'method',
  );

  const method =
    getText(sourceMethod) ||
    getText(renderedMethod) ||
    getText(
      getValue(
        record,
        'extraction_method',
        'content_extraction_method',
      ),
    );

  const sourceConfidence = getFiniteNumber(
    getValue(
      source,
      'extraction_confidence',
      'confidence',
    ),
  );

  const renderedConfidence = getFiniteNumber(
    getValue(
      rendered,
      'extraction_confidence',
      'confidence',
    ),
  );

  const confidence =
    sourceConfidence ??
    renderedConfidence ??
    getFiniteNumber(
      getValue(
        record,
        'extraction_confidence',
        'content_extraction_confidence',
      ),
    );

  const fallbackUsed = getBoolean(
    getValue(
      source,
      'fallback_used',
    ) ??
    getValue(
      record,
      'fallback_used',
    ),
  );

  const extractionError =
    getText(
      getValue(
        source,
        'error',
      ),
    ) ||
    getText(
      getValue(
        rendered,
        'error',
      ),
    );

  const languageData = getNestedRecord(
    source,
    'language',
  );

  const language =
    getText(
      getValue(
        languageData,
        'detected_language',
        'normalized_declared_language',
        'declared_language',
      ),
    ) ||
    getText(
      getValue(
        record,
        'language',
        'detected_language',
      ),
    );

  const extractionInfo: ContentExtractionInfo = {
    method: method || undefined,
    confidence,
    fallbackUsed,
    error: extractionError || undefined,
    source: getText(
      getValue(
        record,
        'content_source',
      ),
    ) || undefined,
    language: language || undefined,
  };

  // ----------------------------------------------------------
  // STATISTICS
  // ----------------------------------------------------------

  const statistics = resolveStatistics(
    record,
    source,
  );

  const resolvedStatistics: ContentStatistics = {
    ...statistics,

    wordCount:
      suppliedWordCount ??
      statistics.wordCount,
  };

  // ----------------------------------------------------------
  // STATE
  // ----------------------------------------------------------

  const extractionState =
    normalizeState(
      suppliedExtractionState ??
      getValue(
        record,
        'extraction_state',
        'content_extraction_state',
      ) ??
      getValue(
        summary,
        'extraction_state',
        'status',
      ),
    );

  // ----------------------------------------------------------
  // AVAILABLE CONTENT VIEWS
  // ----------------------------------------------------------

  const availableViews: ContentView[] = [];

  if (mainText.trim()) {
    availableViews.push({
      id: 'main',
      label: 'Main content',
      text: mainText,
      description:
        'Primary content selected by the extraction engine.',
    });
  }

  if (
    visibleText.trim() &&
    visibleText !== mainText
  ) {
    availableViews.push({
      id: 'visible',
      label: 'Visible text',
      text: visibleText,
      description:
        'Text identified as visible in the page representation.',
    });
  }

  if (hiddenText.trim()) {
    availableViews.push({
      id: 'hidden',
      label: 'Hidden text',
      text: hiddenText,
      description:
        'Text classified as hidden by the extraction engine.',
    });
  }

  // A snapshot is a fallback display only.
  // It is not treated as a confirmed main-content extraction.
  if (
    availableViews.length === 0 &&
    snapshot.trim()
  ) {
    availableViews.push({
      id: 'main',
      label: 'Content snapshot',
      text: snapshot,
      description:
        'Stored content snapshot. Its original extraction classification is not available.',
    });
  }

  const diagnostics = resolveDiagnostics(
    record,
  );

  const references = getValue(
    record,
    'content_references',
  );

  const contentAvailable =
    availableViews.length > 0;

  return {
    mainText,
    visibleText,
    hiddenText,
    snapshot,
    statistics: resolvedStatistics,
    extraction: extractionInfo,
    diagnostics,
    availableViews,
    contentAvailable,
    extractionState,
    references,
    summary,
  };
}

// ============================================================
// SMALL DISPLAY COMPONENTS
// ============================================================

interface StatCardProps {
  label: string;
  value: string;
  icon: ReactNode;
}

function StatCard({
  label,
  value,
  icon,
}: StatCardProps) {
  return (
    <div className="min-w-0 rounded-lg border border-slate-200 bg-white p-3">
      <div className="flex items-center justify-between gap-2">
        <p className="text-[10px] font-medium uppercase tracking-wide text-slate-400">
          {label}
        </p>

        <span className="text-slate-400">
          {icon}
        </span>
      </div>

      <p className="mt-2 break-words text-lg font-semibold text-slate-800">
        {value}
      </p>
    </div>
  );
}

interface ContentBadgeProps {
  state: string;
}

function ContentBadge({
  state,
}: ContentBadgeProps) {
  const normalized = normalizeState(state);

  const successful = [
    'present',
    'completed',
  ].includes(normalized);

  const failed = [
    'failed',
    'fetch_failed',
    'parse_failed',
  ].includes(normalized);

  const classes = successful
    ? 'bg-green-50 text-green-700 ring-green-200'
    : failed
      ? 'bg-red-50 text-red-700 ring-red-200'
      : 'bg-amber-50 text-amber-700 ring-amber-200';

  return (
    <span
      className={[
        'inline-flex items-center rounded-full',
        'px-2.5 py-1 text-[10px] font-semibold',
        'ring-1 ring-inset',
        classes,
      ].join(' ')}
    >
      {resolveStateLabel(normalized)}
    </span>
  );
}

// ============================================================
// CONTENT VIEWER
// ============================================================

interface ContentViewerProps {
  text: string;
  maxHeight: number;
}

function ContentViewer({
  text,
  maxHeight,
}: ContentViewerProps) {
  const paragraphs = useMemo(
    () =>
      text
        .replace(/\r\n/g, '\n')
        .replace(/\r/g, '\n')
        .split(/\n{2,}/)
        .map((paragraph) => paragraph.trim())
        .filter(Boolean),

    [text],
  );

  const isSingleBlock =
    paragraphs.length <= 1;

  return (
    <div
      className="overflow-y-auto overscroll-contain"
      style={{
        maxHeight,
      }}
    >
      <div className="space-y-4 whitespace-pre-wrap break-words p-5 text-sm leading-7 text-slate-700">
        {paragraphs.map((paragraph, index) => (
          <p
            key={`${index}-${paragraph.slice(0, 30)}`}
          >
            {paragraph}
          </p>
        ))}

        {isSingleBlock && text.trim() === '' && (
          <p className="text-slate-400">
            No readable text is available.
          </p>
        )}
      </div>
    </div>
  );
}

// ============================================================
// DIAGNOSTIC LIST
// ============================================================

interface DiagnosticListProps {
  diagnostics: ContentDiagnostic[];
}

function DiagnosticList({
  diagnostics,
}: DiagnosticListProps) {
  const [expanded, setExpanded] =
    useState(false);

  if (diagnostics.length === 0) {
    return (
      <div className="rounded-lg border border-dashed border-slate-200 p-4">
        <div className="flex items-center gap-2 text-slate-400">
          <Info size={15} />

          <p className="text-xs">
            No content extraction diagnostics were returned.
          </p>
        </div>
      </div>
    );
  }

  return (
    <section className="overflow-hidden rounded-lg border border-slate-200 bg-white">
      <button
        type="button"
        onClick={() =>
          setExpanded((current) => !current)
        }
        aria-expanded={expanded}
        className="flex w-full items-center justify-between gap-3 px-4 py-3 text-left hover:bg-slate-50"
      >
        <div className="flex items-center gap-2">
          <AlertCircle
            size={15}
            className="text-slate-400"
          />

          <span className="text-xs font-semibold text-slate-700">
            Extraction diagnostics
          </span>

          <span className="rounded-full bg-slate-100 px-2 py-0.5 text-[10px] font-medium text-slate-600">
            {diagnostics.length}
          </span>
        </div>

        <ChevronDown
          size={15}
          className={[
            'text-slate-400 transition-transform',
            expanded ? 'rotate-180' : '',
          ].join(' ')}
        />
      </button>

      {expanded && (
        <div className="space-y-3 border-t border-slate-100 p-4">
          {diagnostics.map((diagnostic, index) => (
            <div
              key={`${index}-${diagnostic.message}`}
              className={[
                'rounded-lg border p-3',
                resolveSeverityClass(
                  diagnostic.severity,
                ),
              ].join(' ')}
            >
              <div className="flex flex-wrap items-center justify-between gap-2">
                <p className="text-xs font-semibold">
                  {diagnostic.category
                    ? formatLabel(diagnostic.category)
                    : 'Extraction diagnostic'}
                </p>

                {diagnostic.severity && (
                  <span className="text-[10px] font-medium uppercase">
                    {diagnostic.severity}
                  </span>
                )}
              </div>

              <p className="mt-1 break-words text-xs leading-5">
                {diagnostic.message}
              </p>

              {diagnostic.fieldName && (
                <p className="mt-2 text-[10px] opacity-75">
                  Field: {diagnostic.fieldName}
                </p>
              )}

              {diagnostic.source && (
                <p className="mt-1 text-[10px] opacity-75">
                  Source: {diagnostic.source}
                </p>
              )}

              {diagnostic.details !== undefined && (
                <pre className="mt-2 overflow-auto whitespace-pre-wrap break-words text-[10px] leading-5">
                  {JSON.stringify(
                    diagnostic.details,
                    null,
                    2,
                  )}
                </pre>
              )}
            </div>
          ))}
        </div>
      )}
    </section>
  );
}

// ============================================================
// LOADING STATE
// ============================================================

function ContentLoading() {
  return (
    <div
      role="status"
      className="flex min-h-56 flex-col items-center justify-center gap-3"
    >
      <RefreshCw
        size={23}
        className="animate-spin text-blue-600"
      />

      <p className="text-xs font-medium text-slate-600">
        Loading extracted content...
      </p>
    </div>
  );
}

// ============================================================
// ERROR STATE
// ============================================================

interface ContentErrorProps {
  message: string;
  onRetry?: () => void;
}

function ContentError({
  message,
  onRetry,
}: ContentErrorProps) {
  return (
    <div
      role="alert"
      className="rounded-xl border border-red-200 bg-red-50 p-5"
    >
      <div className="flex items-start gap-3">
        <AlertCircle
          size={19}
          className="mt-0.5 shrink-0 text-red-600"
        />

        <div className="min-w-0 flex-1">
          <p className="text-sm font-semibold text-red-800">
            Unable to load extracted content
          </p>

          <p className="mt-1 break-words text-xs leading-5 text-red-700">
            {message}
          </p>

          {onRetry && (
            <button
              type="button"
              onClick={onRetry}
              className="mt-3 inline-flex items-center gap-2 rounded-lg border border-red-200 bg-white px-3 py-2 text-xs font-medium text-red-700 hover:bg-red-100"
            >
              <RefreshCw size={13} />
              Retry
            </button>
          )}
        </div>
      </div>
    </div>
  );
}

// ============================================================
// MAIN COMPONENT
// ============================================================

export function ContentReader({
  content,
  title,
  wordCount,
  extractionState,
  loading = false,
  error = null,
  onRetry,
  className = '',
  maxHeight = 560,
}: ContentReaderProps) {
  // ----------------------------------------------------------
  // PARSE CONTENT
  // ----------------------------------------------------------

  const parsed = useMemo(
    () =>
      parseContent(
        content,
        wordCount,
        extractionState,
      ),

    [
      content,
      wordCount,
      extractionState,
    ],
  );

  // ----------------------------------------------------------
  // LOCAL VIEW STATE
  // ----------------------------------------------------------

  const [activeView, setActiveView] =
    useState<ContentViewType>('main');

  const [copied, setCopied] =
    useState(false);

  // ----------------------------------------------------------
  // ACTIVE CONTENT
  // ----------------------------------------------------------

  const selectedView =
    parsed.availableViews.find(
      (view) => view.id === activeView,
    ) ??
    parsed.availableViews[0];

  const activeText =
    selectedView?.text ?? '';

  // ----------------------------------------------------------
  // COPY HANDLER
  // ----------------------------------------------------------

  const handleCopy = async () => {
    if (!activeText) {
      return;
    }

    try {
      await navigator.clipboard.writeText(
        activeText,
      );

      setCopied(true);

      window.setTimeout(() => {
        setCopied(false);
      }, 1800);
    } catch {
      setCopied(false);
    }
  };

  // ----------------------------------------------------------
  // LOADING
  // ----------------------------------------------------------

  if (loading) {
    return (
      <div
        className={[
          'rounded-xl border border-slate-200 bg-white',
          className,
        ]
          .filter(Boolean)
          .join(' ')}
      >
        <ContentLoading />
      </div>
    );
  }

  // ----------------------------------------------------------
  // ERROR
  // ----------------------------------------------------------

  if (error) {
    return (
      <div className={className}>
        <ContentError
          message={error}
          onRetry={onRetry}
        />
      </div>
    );
  }

  // ----------------------------------------------------------
  // RENDER
  // ----------------------------------------------------------

  return (
    <div
      className={[
        'w-full min-w-0 space-y-5',
        className,
      ]
        .filter(Boolean)
        .join(' ')}
    >
      {/* ====================================================
          HEADER
          ==================================================== */}

      <div className="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
        <div className="min-w-0">
          <div className="flex items-center gap-2">
            <FileText
              size={17}
              className="text-slate-400"
            />

            <h2 className="text-sm font-semibold text-slate-900">
              Content reader
            </h2>
          </div>

          {title && (
            <p className="mt-1 break-words text-xs text-slate-500">
              {title}
            </p>
          )}

          <p className="mt-1 text-[11px] text-slate-400">
            Extracted page content and supporting evidence.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <ContentBadge
            state={parsed.extractionState}
          />

          {activeText && (
            <button
              type="button"
              onClick={handleCopy}
              className="inline-flex h-8 items-center gap-2 rounded-lg border border-slate-200 bg-white px-3 text-xs font-medium text-slate-600 hover:bg-slate-50"
            >
              {copied ? (
                <Check size={13} />
              ) : (
                <Copy size={13} />
              )}

              {copied ? 'Copied' : 'Copy text'}
            </button>
          )}
        </div>
      </div>

      {/* ====================================================
          STATISTICS
          ==================================================== */}

      <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 xl:grid-cols-4">
        <StatCard
          label="Words"
          value={formatNumber(
            parsed.statistics.wordCount,
          )}
          icon={<Type size={15} />}
        />

        <StatCard
          label="Characters"
          value={formatNumber(
            parsed.statistics.characterCount,
          )}
          icon={<FileText size={15} />}
        />

        <StatCard
          label="Sentences"
          value={formatNumber(
            parsed.statistics.sentenceCount,
          )}
          icon={<List size={15} />}
        />

        <StatCard
          label="Paragraphs"
          value={formatNumber(
            parsed.statistics.paragraphCount,
          )}
          icon={<PanelTop size={15} />}
        />
      </div>

      {/* ====================================================
          EXTRACTION INFORMATION
          ==================================================== */}

      {(parsed.extraction.method ||
        parsed.extraction.confidence !== undefined ||
        parsed.extraction.language ||
        parsed.extraction.fallbackUsed !== undefined) && (
        <section className="rounded-xl border border-slate-200 bg-white p-4">
          <div className="mb-3 flex items-center gap-2">
            <Activity
              size={15}
              className="text-slate-400"
            />

            <h3 className="text-xs font-semibold text-slate-800">
              Extraction information
            </h3>
          </div>

          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 xl:grid-cols-4">
            {parsed.extraction.method && (
              <div>
                <p className="text-[10px] font-medium uppercase tracking-wide text-slate-400">
                  Method
                </p>

                <p className="mt-1 break-words text-xs font-medium text-slate-700">
                  {formatLabel(
                    parsed.extraction.method,
                  )}
                </p>
              </div>
            )}

            {parsed.extraction.confidence !== undefined && (
              <div>
                <p className="text-[10px] font-medium uppercase tracking-wide text-slate-400">
                  Confidence
                </p>

                <p className="mt-1 text-xs font-medium text-slate-700">
                  {formatConfidence(
                    parsed.extraction.confidence,
                  )}
                </p>
              </div>
            )}

            {parsed.extraction.language && (
              <div>
                <p className="text-[10px] font-medium uppercase tracking-wide text-slate-400">
                  Language
                </p>

                <p className="mt-1 inline-flex items-center gap-1.5 text-xs font-medium text-slate-700">
                  <Languages size={13} />

                  {parsed.extraction.language}
                </p>
              </div>
            )}

            {parsed.extraction.fallbackUsed !== undefined && (
              <div>
                <p className="text-[10px] font-medium uppercase tracking-wide text-slate-400">
                  Fallback
                </p>

                <p className="mt-1 text-xs font-medium text-slate-700">
                  {parsed.extraction.fallbackUsed
                    ? 'Used'
                    : 'Not used'}
                </p>
              </div>
            )}
          </div>

          {parsed.extraction.error && (
            <div className="mt-3 rounded-lg border border-amber-200 bg-amber-50 p-3">
              <p className="text-xs font-medium text-amber-800">
                Extraction note
              </p>

              <p className="mt-1 break-words text-xs leading-5 text-amber-700">
                {parsed.extraction.error}
              </p>
            </div>
          )}
        </section>
      )}

      {/* ====================================================
          CONTENT VIEWER
          ==================================================== */}

      <section className="overflow-hidden rounded-xl border border-slate-200 bg-white">

        {/* Viewer toolbar */}

        <div className="flex flex-col gap-3 border-b border-slate-200 bg-slate-50 p-3 sm:flex-row sm:items-center sm:justify-between">

          <div
            role="tablist"
            aria-label="Extracted content types"
            className="flex flex-wrap items-center gap-1"
          >
            {parsed.availableViews.map((view) => {
              const selected =
                selectedView?.id === view.id;

              const Icon =
                view.id === 'hidden'
                  ? EyeOff
                  : view.id === 'visible'
                    ? Eye
                    : FileText;

              return (
                <button
                  key={view.id}
                  type="button"
                  role="tab"
                  aria-selected={selected}
                  onClick={() =>
                    setActiveView(view.id)
                  }
                  className={[
                    'inline-flex h-8 items-center gap-2',
                    'rounded-lg px-3 text-xs font-medium',
                    'transition-colors',
                    selected
                      ? 'bg-white text-blue-700 shadow-sm ring-1 ring-slate-200'
                      : 'text-slate-500 hover:bg-white hover:text-slate-700',
                  ].join(' ')}
                >
                  <Icon size={13} />

                  {view.label}
                </button>
              );
            })}
          </div>

          {selectedView && (
            <span className="text-[10px] text-slate-400">
              {formatNumber(activeText.length)} characters
            </span>
          )}
        </div>

        {/* Content description */}

        {selectedView && (
          <div className="border-b border-slate-100 px-4 py-2">
            <p className="text-[11px] leading-5 text-slate-500">
              {selectedView.description}
            </p>
          </div>
        )}

        {/* Main text */}

        {selectedView ? (
          <ContentViewer
            text={activeText}
            maxHeight={maxHeight}
          />
        ) : (
          <div className="flex min-h-64 flex-col items-center justify-center px-6 text-center">
            <div className="mb-3 flex h-12 w-12 items-center justify-center rounded-xl bg-slate-100 text-slate-400">
              <FileText size={23} />
            </div>

            <p className="text-sm font-semibold text-slate-700">
              {EMPTY_CONTENT_MESSAGE}
            </p>

            <p className="mt-2 max-w-md text-xs leading-5 text-slate-500">
              The content endpoint did not provide a readable main-content, visible-text or hidden-text snapshot. This does not prove that the original webpage is empty.
            </p>

            <div className="mt-4">
              <ContentBadge
                state={parsed.extractionState}
              />
            </div>
          </div>
        )}

        {/* Viewer footer */}

        {selectedView && (
          <div className="flex flex-wrap items-center justify-between gap-2 border-t border-slate-100 bg-slate-50 px-4 py-3">
            <span className="text-[10px] text-slate-400">
              Extracted text is displayed as text, not executable HTML.
            </span>

            <span className="text-[10px] font-medium text-slate-500">
              {formatNumber(
                activeText
                  .trim()
                  .split(/\s+/)
                  .filter(Boolean)
                  .length,
              )}{' '}
              displayed words
            </span>
          </div>
        )}
      </section>

      {/* ====================================================
          ADDITIONAL STATISTICS
          ==================================================== */}

      {(parsed.statistics.averageWordLength !== undefined ||
        parsed.statistics.averageSentenceLength !== undefined ||
        parsed.statistics.characterCountWithoutSpaces !== undefined) && (
        <section className="rounded-xl border border-slate-200 bg-white p-4">
          <h3 className="mb-3 text-xs font-semibold text-slate-800">
            Additional content statistics
          </h3>

          <div className="grid grid-cols-1 gap-4 sm:grid-cols-3">
            {parsed.statistics.characterCountWithoutSpaces !== undefined && (
              <div>
                <p className="text-[10px] text-slate-400">
                  Characters without spaces
                </p>

                <p className="mt-1 text-sm font-semibold text-slate-700">
                  {formatNumber(
                    parsed.statistics.characterCountWithoutSpaces,
                  )}
                </p>
              </div>
            )}

            {parsed.statistics.averageWordLength !== undefined && (
              <div>
                <p className="text-[10px] text-slate-400">
                  Average word length
                </p>

                <p className="mt-1 text-sm font-semibold text-slate-700">
                  {parsed.statistics.averageWordLength.toFixed(2)}
                </p>
              </div>
            )}

            {parsed.statistics.averageSentenceLength !== undefined && (
              <div>
                <p className="text-[10px] text-slate-400">
                  Average sentence length
                </p>

                <p className="mt-1 text-sm font-semibold text-slate-700">
                  {parsed.statistics.averageSentenceLength.toFixed(2)} words
                </p>
              </div>
            )}
          </div>
        </section>
      )}

      {/* ====================================================
          EXTRACTION DIAGNOSTICS
          ==================================================== */}

      <DiagnosticList
        diagnostics={parsed.diagnostics}
      />

      {/* ====================================================
          CONTENT REFERENCES
          ==================================================== */}

      {parsed.references !== undefined &&
        parsed.references !== null && (
          <section className="rounded-xl border border-slate-200 bg-white p-4">
            <h3 className="mb-2 text-xs font-semibold text-slate-800">
              Content references
            </h3>

            <pre className="max-h-64 overflow-auto whitespace-pre-wrap break-words rounded-lg bg-slate-50 p-3 text-[10px] leading-5 text-slate-600">
              {JSON.stringify(
                parsed.references,
                null,
                2,
              )}
            </pre>
          </section>
        )}

      {/* ====================================================
          EXTRACTION SUMMARY
          ==================================================== */}

      {Object.keys(
        isRecord(parsed.summary)
          ? parsed.summary
          : {},
      ).length > 0 && (
        <section className="rounded-xl border border-slate-200 bg-white p-4">
          <h3 className="mb-2 text-xs font-semibold text-slate-800">
            Extraction summary
          </h3>

          <pre className="max-h-64 overflow-auto whitespace-pre-wrap break-words rounded-lg bg-slate-50 p-3 text-[10px] leading-5 text-slate-600">
            {JSON.stringify(
              parsed.summary,
              null,
              2,
            )}
          </pre>
        </section>
      )}
    </div>
  );
}

export default ContentReader;
