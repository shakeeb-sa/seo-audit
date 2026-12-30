
/**
 * SEO Auditor - International SEO Dashboard
 *
 * File:
 * frontend/src/features/international/InternationalPage.tsx
 *
 * Phase 9 - International SEO feature.
 *
 * Backend source:
 * - extraction/hreflang.py
 * - extraction/content.py
 * - extraction/technical.py
 * - extraction/page_data.py
 * - api/routes/pages.py
 * - storage/repositories/pages.py
 *
 * Supported observations:
 * - HTML hreflang declarations
 * - HTTP Link header hreflang declarations
 * - Sitemap hreflang declarations
 * - Language and region tags
 * - x-default declarations
 * - Self-referencing declarations
 * - Duplicate declarations
 * - Conflicting language destinations
 * - HTML/HTTP declaration differences
 * - Page-level relationships
 * - Extraction diagnostics
 * - Source and rendered extraction results
 * - Raw canonical page evidence
 *
 * Important:
 * - This page uses the existing canonical page profile API.
 * - It does not invent audit-wide relationship results.
 * - Individual-page relationships are not treated as
 *   cross-page reciprocal validation.
 * - Missing extraction data is not treated as zero issues.
 * - Basic language-tag syntax is not represented as
 *   complete IANA registry validation.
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
  ArrowDownUp,
  CheckCircle2,
  ChevronDown,
  ChevronLeft,
  ChevronRight,
  CircleHelp,
  Code2,
  FileSearch,
  Filter,
  Globe,
  Info,
  Languages,
  Loader2,
  RefreshCw,
  Search,
  ShieldAlert,
  Tags,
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
  'international-dashboard',
] as const;

const DEFAULT_PAGE_SIZE = 50;

const PAGE_SIZE_OPTIONS = [
  25,
  50,
  100,
] as const;

type SourceType =
  | 'source'
  | 'rendered';

type InternationalTab =
  | 'overview'
  | 'declarations'
  | 'relationships'
  | 'diagnostics'
  | 'evidence';

type Severity =
  | 'error'
  | 'warning'
  | 'info'
  | 'unknown';

type SeverityFilter =
  | 'all'
  | Severity;

// ============================================================
// API DATA CONTRACTS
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
  extraction_state?: string | null;
}

interface PaginatedResponse<T> {
  items: T[];
  total: number;
  limit: number;
  offset: number;
  has_more?: boolean;
}

interface HreflangDeclaration {
  declaration_id: string;

  page_id?: string | null;

  source_page_url: string;

  destination_raw: string;

  destination_url?: string | null;

  destination_normalized?: string | null;

  language_raw: string;

  language_normalized?: string | null;

  source: string;

  occurrence_index: number;

  rel?: string | null;

  content_type?: string | null;

  dom_path?: string | null;

  raw_header?: string | null;

  is_self_reference: boolean;

  is_valid_language_tag: boolean;

  is_default_language: boolean;

  duplicate_of_declaration_id?: string | null;

  extraction_timestamp?: string | null;

  metadata?: Record<string, unknown>;
}

interface HreflangRelationship {
  relationship_id: string;

  source_page_id?: string | null;

  source_page_url: string;

  destination_url: string;

  language: string;

  source: string;

  declaration_ids: string[];

  is_self_reference: boolean;

  has_duplicate_declarations: boolean;

  has_conflicting_targets: boolean;

  return_link_status: string;

  return_declaration_ids: string[];

  destination_status?: number | null;

  destination_final_url?: string | null;

  destination_canonical?: string | null;

  destination_indexability?: string | null;

  extraction_timestamp?: string | null;

  metadata?: Record<string, unknown>;
}

interface HreflangDiagnostic {
  diagnostic_id: string;

  category: string;

  severity: string;

  message: string;

  page_id?: string | null;

  page_url?: string | null;

  source?: string | null;

  declaration_id?: string | null;

  extraction_timestamp?: string | null;

  dom_path?: string | null;

  details?: Record<string, unknown>;
}

interface HreflangSummary {
  total_declarations?: number;

  html_declarations?: number;

  http_declarations?: number;

  sitemap_declarations?: number;

  unique_languages?: number;

  languages?: string[];

  x_default_count?: number;

  self_reference_count?: number;

  invalid_language_count?: number;

  duplicate_declaration_count?: number;

  conflicting_language_count?: number;

  diagnostic_count?: number;

  diagnostic_categories?: Record<string, number>;

  language_target_counts?: Record<string, number>;

  repeated_declaration_counts?: Record<string, number>;
}

interface HreflangExtractionResult {
  page_id?: string | null;

  page_url?: string;

  final_url?: string | null;

  extracted_at?: string;

  declarations?: HreflangDeclaration[];

  relationships?: HreflangRelationship[];

  diagnostics?: HreflangDiagnostic[];

  summary?: HreflangSummary;

  html_available?: boolean;

  http_headers_available?: boolean;

  sitemap_data_available?: boolean;

  extraction_status?: string;
}

interface ExtractionSource {
  hreflang?: HreflangExtractionResult;
  technical?: Record<string, unknown>;
  content?: Record<string, unknown>;
  [key: string]: unknown;
}

interface PageProfile {
  page_id?: string;

  audit_id?: string;

  requested_url?: string | null;

  normalized_url?: string | null;

  final_url?: string | null;

  title?: string | null;

  http_status?: number | null;

  extraction_status?: string;

  extraction_results?: {
    source?: ExtractionSource;
    rendered?: ExtractionSource;
    [key: string]: unknown;
  };

  extraction_statuses?: Array<Record<string, unknown>>;

  diagnostics?: Array<Record<string, unknown>>;

  http_observations?: Record<string, unknown>;

  url_observations?: Record<string, unknown>;

  metadata?: Record<string, unknown>;

  [key: string]: unknown;
}

interface PageProfileResponse {
  audit_id: string;
  page_id: string;
  profile: PageProfile;
}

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

function getSeverity(
  value: unknown,
): Severity {
  const normalized =
    getText(value)?.toLowerCase();

  if (
    normalized === 'error' ||
    normalized === 'warning' ||
    normalized === 'info'
  ) {
    return normalized;
  }

  return 'unknown';
}

function severityClass(
  value: unknown,
): string {
  const severity = getSeverity(value);

  const classes: Record<Severity, string> = {
    error: 'bg-red-100 text-red-800',
    warning: 'bg-amber-100 text-amber-800',
    info: 'bg-blue-100 text-blue-800',
    unknown: 'bg-slate-100 text-slate-600',
  };

  return classes[severity];
}

function statusClass(
  value: unknown,
): string {
  const status =
    getText(value)?.toLowerCase();

  if (
    status === 'complete' ||
    status === 'completed' ||
    status === 'success' ||
    status === 'available'
  ) {
    return 'bg-green-50 text-green-700';
  }

  if (
    status === 'partial' ||
    status === 'complete_with_diagnostics' ||
    status === 'warning'
  ) {
    return 'bg-amber-50 text-amber-800';
  }

  if (
    status === 'failed' ||
    status === 'error'
  ) {
    return 'bg-red-50 text-red-700';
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

function normalizeUrlForComparison(
  value: string,
): string {
  try {
    const url = new URL(value);

    url.hash = '';

    return (
      url.origin.toLowerCase() +
      url.pathname +
      url.search
    ).replace(/\/+$/, '') || '/';
  } catch {
    return value.trim().replace(/\/+$/, '');
  }
}

// ============================================================
// EXTRACTION RESULT ACCESS
// ============================================================

function getSourceResult(
  profile: PageProfile,
  source: SourceType,
): HreflangExtractionResult | null {
  const sourceData =
    profile.extraction_results?.[source];

  if (!isRecord(sourceData)) {
    return null;
  }

  const hreflang = sourceData.hreflang;

  if (!isRecord(hreflang)) {
    return null;
  }

  if (
    !Array.isArray(hreflang.declarations) &&
    !Array.isArray(hreflang.relationships) &&
    !Array.isArray(hreflang.diagnostics) &&
    !isRecord(hreflang.summary)
  ) {
    return null;
  }

  return hreflang as unknown as HreflangExtractionResult;
}

function getActivePageUrl(
  profile: PageProfile,
): string {
  return (
    getText(profile.final_url) ??
    getText(profile.normalized_url) ??
    getText(profile.requested_url) ??
    'URL unavailable'
  );
}

function getDeclarationSearchText(
  declaration: HreflangDeclaration,
): string {
  return [
    declaration.language_raw,
    declaration.language_normalized,
    declaration.destination_raw,
    declaration.destination_url,
    declaration.destination_normalized,
    declaration.source,
    declaration.declaration_id,
    declaration.dom_path,
  ]
    .filter(Boolean)
    .join(' ')
    .toLowerCase();
}

// ============================================================
// GENERAL UI COMPONENTS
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
            Unable to retrieve international SEO information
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
        statusClass(value),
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
        severityClass(value),
      ].join(' ')}
    >
      {getSeverity(value)}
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
// DECLARATION CARD
// ============================================================

function DeclarationCard({
  declaration,
}: {
  declaration: HreflangDeclaration;
}) {
  const [expanded, setExpanded] =
    useState(false);

  return (
    <article className="rounded-xl border border-slate-200 bg-white p-4">
      <div className="flex flex-col justify-between gap-3 sm:flex-row sm:items-start">
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-2">
            <span className="rounded-full bg-blue-50 px-3 py-1 text-xs font-semibold text-blue-800">
              {declaration.language_normalized ??
                declaration.language_raw ??
                'Unknown language'}
            </span>

            <span className="rounded-full bg-slate-100 px-2.5 py-1 text-[10px] font-semibold text-slate-600">
              {formatLabel(declaration.source)}
            </span>

            {declaration.is_default_language && (
              <span className="rounded-full bg-purple-50 px-2.5 py-1 text-[10px] font-semibold text-purple-700">
                x-default
              </span>
            )}

            {declaration.is_self_reference && (
              <span className="rounded-full bg-green-50 px-2.5 py-1 text-[10px] font-semibold text-green-700">
                Self-reference
              </span>
            )}
          </div>

          <p className="mt-3 break-all text-xs leading-5 text-slate-700">
            {declaration.destination_normalized ??
              declaration.destination_url ??
              declaration.destination_raw ??
              'Destination unavailable'}
          </p>

          <div className="mt-3 flex flex-wrap items-center gap-3">
            {declaration.is_valid_language_tag ? (
              <span className="inline-flex items-center gap-1 text-[10px] font-medium text-green-700">
                <CheckCircle2 size={12} />
                Valid basic syntax
              </span>
            ) : (
              <span className="inline-flex items-center gap-1 text-[10px] font-medium text-red-700">
                <AlertTriangle size={12} />
                Invalid basic syntax
              </span>
            )}

            {declaration.duplicate_of_declaration_id && (
              <span className="inline-flex items-center gap-1 text-[10px] font-medium text-amber-700">
                <AlertTriangle size={12} />
                Duplicate declaration
              </span>
            )}
          </div>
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
            className={
              expanded ? 'rotate-180' : ''
            }
          />
        </button>
      </div>

      {expanded && (
        <div className="mt-4 space-y-4 border-t border-slate-100 pt-4">
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 xl:grid-cols-3">
            {[
              [
                'Raw language',
                declaration.language_raw,
              ],
              [
                'Normalized language',
                declaration.language_normalized,
              ],
              [
                'Raw destination',
                declaration.destination_raw,
              ],
              [
                'Resolved destination',
                declaration.destination_url,
              ],
              [
                'Declaration source',
                declaration.source,
              ],
              [
                'Occurrence index',
                declaration.occurrence_index,
              ],
              [
                'Relationship attribute',
                declaration.rel,
              ],
              [
                'Content type',
                declaration.content_type,
              ],
              [
                'Extraction timestamp',
                declaration.extraction_timestamp,
              ],
            ].map(([label, value]) => (
              <div
                key={String(label)}
                className="rounded-lg bg-slate-50 p-3"
              >
                <p className="text-[10px] font-semibold text-slate-500">
                  {label}
                </p>

                <p className="mt-2 break-all text-[11px] text-slate-800">
                  {value === null ||
                  value === undefined ||
                  value === ''
                    ? 'Unavailable'
                    : String(value)}
                </p>
              </div>
            ))}
          </div>

          {declaration.dom_path && (
            <div>
              <p className="text-[10px] font-semibold text-slate-500">
                DOM path
              </p>

              <code className="mt-2 block break-all rounded-lg bg-slate-950 p-3 text-[10px] leading-5 text-slate-100">
                {declaration.dom_path}
              </code>
            </div>
          )}

          {declaration.raw_header && (
            <div>
              <p className="text-[10px] font-semibold text-slate-500">
                Raw HTTP Link header
              </p>

              <pre className="mt-2 overflow-auto whitespace-pre-wrap break-all rounded-lg bg-slate-950 p-3 text-[10px] leading-5 text-slate-100">
                {declaration.raw_header}
              </pre>
            </div>
          )}

          {declaration.duplicate_of_declaration_id && (
            <div className="rounded-lg border border-amber-200 bg-amber-50 p-3">
              <p className="text-[10px] font-semibold text-amber-800">
                Duplicate of declaration
              </p>

              <p className="mt-1 break-all text-[10px] text-amber-900">
                {declaration.duplicate_of_declaration_id}
              </p>
            </div>
          )}

          {declaration.metadata &&
            Object.keys(declaration.metadata).length > 0 && (
              <details>
                <summary className="cursor-pointer text-[10px] font-semibold text-blue-700">
                  Additional declaration metadata
                </summary>

                <pre className="mt-2 max-h-64 overflow-auto whitespace-pre-wrap break-all rounded-lg bg-slate-950 p-3 font-mono text-[10px] leading-5 text-slate-100">
                  {safeJson(declaration.metadata)}
                </pre>
              </details>
            )}
        </div>
      )}
    </article>
  );
}

// ============================================================
// RELATIONSHIP CARD
// ============================================================

function RelationshipCard({
  relationship,
}: {
  relationship: HreflangRelationship;
}) {
  const [expanded, setExpanded] =
    useState(false);

  const returnStatus =
    getText(relationship.return_link_status) ??
    'unknown';

  const returnChecked =
    returnStatus !== 'not_checked' &&
    returnStatus !== 'not_crawled';

  const returnPresent =
    returnStatus === 'present';

  return (
    <article className="rounded-xl border border-slate-200 bg-white p-4">
      <div className="flex flex-col justify-between gap-3 sm:flex-row sm:items-start">
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-2">
            <span className="rounded-full bg-blue-50 px-3 py-1 text-xs font-semibold text-blue-800">
              {relationship.language}
            </span>

            <span className="rounded-full bg-slate-100 px-2.5 py-1 text-[10px] font-semibold text-slate-600">
              {formatLabel(relationship.source)}
            </span>
          </div>

          <p className="mt-3 break-all text-xs leading-5 text-slate-700">
            {relationship.destination_url}
          </p>

          <div className="mt-3">
            {returnChecked ? (
              returnPresent ? (
                <span className="inline-flex items-center gap-1 text-[10px] font-semibold text-green-700">
                  <CheckCircle2 size={12} />
                  Return link observed
                </span>
              ) : (
                <span className="inline-flex items-center gap-1 text-[10px] font-semibold text-red-700">
                  <AlertTriangle size={12} />
                  Return link missing
                </span>
              )
            ) : (
              <span className="inline-flex items-center gap-1 text-[10px] font-semibold text-amber-700">
                <CircleHelp size={12} />
                Reciprocal validation not checked
              </span>
            )}
          </div>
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
            className={
              expanded ? 'rotate-180' : ''
            }
          />
        </button>
      </div>

      {expanded && (
        <div className="mt-4 grid grid-cols-1 gap-3 border-t border-slate-100 pt-4 sm:grid-cols-2">
          {[
            [
              'Relationship ID',
              relationship.relationship_id,
            ],
            [
              'Source page ID',
              relationship.source_page_id,
            ],
            [
              'Destination HTTP status',
              relationship.destination_status,
            ],
            [
              'Destination final URL',
              relationship.destination_final_url,
            ],
            [
              'Destination canonical',
              relationship.destination_canonical,
            ],
            [
              'Destination indexability',
              relationship.destination_indexability,
            ],
            [
              'Return-link status',
              relationship.return_link_status,
            ],
            [
              'Return declaration IDs',
              relationship.return_declaration_ids.join(', ') || 'None recorded',
            ],
          ].map(([label, value]) => (
            <div
              key={String(label)}
              className="rounded-lg bg-slate-50 p-3"
            >
              <p className="text-[10px] font-semibold text-slate-500">
                {label}
              </p>

              <p className="mt-2 break-all text-[11px] text-slate-800">
                {value === null ||
                value === undefined ||
                value === ''
                  ? 'Unavailable'
                  : String(value)}
              </p>
            </div>
          ))}

          {relationship.metadata && (
            <div className="sm:col-span-2">
              <details>
                <summary className="cursor-pointer text-[10px] font-semibold text-blue-700">
                  Additional relationship metadata
                </summary>

                <pre className="mt-2 max-h-64 overflow-auto whitespace-pre-wrap break-all rounded-lg bg-slate-950 p-3 font-mono text-[10px] leading-5 text-slate-100">
                  {safeJson(relationship.metadata)}
                </pre>
              </details>
            </div>
          )}
        </div>
      )}
    </article>
  );
}

// ============================================================
// DIAGNOSTIC CARD
// ============================================================

function DiagnosticCard({
  diagnostic,
}: {
  diagnostic: HreflangDiagnostic;
}) {
  const [expanded, setExpanded] =
    useState(false);

  return (
    <article className="rounded-xl border border-slate-200 bg-white p-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="min-w-0">
          <code className="break-all text-xs font-semibold text-slate-800">
            {diagnostic.category}
          </code>
        </div>

        <SeverityBadge value={diagnostic.severity} />
      </div>

      <p className="mt-3 text-xs leading-5 text-slate-600">
        {diagnostic.message}
      </p>

      <div className="mt-3 flex flex-wrap items-center gap-3 text-[10px] text-slate-400">
        <span>
          Source: {diagnostic.source ?? 'Unknown'}
        </span>

        {diagnostic.page_id && (
          <span>
            Page: {diagnostic.page_id}
          </span>
        )}
      </div>

      {(diagnostic.details ||
        diagnostic.dom_path ||
        diagnostic.declaration_id) && (
        <>
          <button
            type="button"
            onClick={() =>
              setExpanded((current) => !current)
            }
            className="mt-3 inline-flex items-center gap-1 text-[10px] font-semibold text-blue-700"
          >
            {expanded ? 'Hide evidence' : 'View evidence'}

            <ChevronDown
              size={12}
              className={
                expanded ? 'rotate-180' : ''
              }
            />
          </button>

          {expanded && (
            <div className="mt-3 space-y-3 border-t border-slate-100 pt-3">
              {diagnostic.declaration_id && (
                <p className="break-all text-[10px] text-slate-500">
                  Declaration: {diagnostic.declaration_id}
                </p>
              )}

              {diagnostic.dom_path && (
                <code className="block break-all rounded-lg bg-slate-950 p-3 text-[10px] text-slate-100">
                  {diagnostic.dom_path}
                </code>
              )}

              {diagnostic.details && (
                <pre className="max-h-64 overflow-auto whitespace-pre-wrap break-all rounded-lg bg-slate-950 p-3 font-mono text-[10px] leading-5 text-slate-100">
                  {safeJson(diagnostic.details)}
                </pre>
              )}
            </div>
          )}
        </>
      )}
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
// MAIN INTERNATIONAL PAGE
// ============================================================

export function InternationalPage() {
  // ----------------------------------------------------------
  // AUDIT SELECTION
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
  // PAGE PAGINATION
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
  // INTERNATIONAL DETAIL STATE
  // ----------------------------------------------------------

  const [activeTab, setActiveTab] =
    useState<InternationalTab>('overview');

  const [sourceType, setSourceType] =
    useState<SourceType>('source');

  const [declarationSearch, setDeclarationSearch] =
    useState('');

  const [diagnosticSeverity, setDiagnosticSeverity] =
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

  // ----------------------------------------------------------
  // SOURCE AND RENDERED RESULTS
  // ----------------------------------------------------------

  const sourceResult = useMemo(
    () =>
      profile
        ? getSourceResult(profile, 'source')
        : null,
    [profile],
  );

  const renderedResult = useMemo(
    () =>
      profile
        ? getSourceResult(profile, 'rendered')
        : null,
    [profile],
  );

  const activeResult =
    sourceType === 'source'
      ? sourceResult
      : renderedResult;

  const declarations = useMemo(
    () =>
      getArray<HreflangDeclaration>(
        activeResult?.declarations,
      ),
    [activeResult],
  );

  const relationships = useMemo(
    () =>
      getArray<HreflangRelationship>(
        activeResult?.relationships,
      ),
    [activeResult],
  );

  const diagnostics = useMemo(
    () =>
      getArray<HreflangDiagnostic>(
        activeResult?.diagnostics,
      ),
    [activeResult],
  );

  const summary =
    activeResult?.summary ?? null;

  // ----------------------------------------------------------
  // DECLARATION FILTER
  // ----------------------------------------------------------

  const filteredDeclarations = useMemo(() => {
    const normalizedSearch =
      declarationSearch.trim().toLowerCase();

    if (!normalizedSearch) {
      return declarations;
    }

    return declarations.filter(
      (declaration) =>
        getDeclarationSearchText(
          declaration,
        ).includes(normalizedSearch),
    );
  }, [
    declarations,
    declarationSearch,
  ]);

  // ----------------------------------------------------------
  // DIAGNOSTIC FILTER
  // ----------------------------------------------------------

  const filteredDiagnostics = useMemo(() => {
    if (diagnosticSeverity === 'all') {
      return diagnostics;
    }

    return diagnostics.filter(
      (diagnostic) =>
        getSeverity(diagnostic.severity) ===
        diagnosticSeverity,
    );
  }, [
    diagnostics,
    diagnosticSeverity,
  ]);

  // ----------------------------------------------------------
  // CROSS-PAGE RECIPROCITY COVERAGE
  // ----------------------------------------------------------

  const reciprocityCounts = useMemo(() => {
    return relationships.reduce(
      (counts, relationship) => {
        const status =
          relationship.return_link_status;

        if (status === 'present') {
          counts.present += 1;
        } else if (status === 'missing') {
          counts.missing += 1;
        } else {
          counts.unchecked += 1;
        }

        return counts;
      },
      {
        present: 0,
        missing: 0,
        unchecked: 0,
      },
    );
  }, [relationships]);

  // ----------------------------------------------------------
  // HANDLERS
  // ----------------------------------------------------------

  function resetSelection() {
    setOffset(0);
    setSelectedPageId(null);
    setActiveTab('overview');
    setSourceType('source');
    setDeclarationSearch('');
    setDiagnosticSeverity('all');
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
    setSourceType('source');
    setDeclarationSearch('');
    setDiagnosticSeverity('all');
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

  // ==========================================================
  // INITIAL LOADING
  // ==========================================================

  if (
    auditsQuery.isLoading &&
    !auditsQuery.data
  ) {
    return (
      <main className="mx-auto w-full max-w-[1600px] space-y-6 p-5 sm:p-6 lg:p-8">
        <div className="h-8 w-72 animate-pulse rounded bg-slate-200" />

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
          International SEO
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
            <Globe size={22} />
          </div>

          <div>
            <h1 className="text-2xl font-semibold tracking-tight text-slate-900">
              International SEO
            </h1>

            <p className="mt-1 text-xs text-slate-500">
              Inspect language targeting, hreflang
              declarations, regional URLs and
              international page relationships.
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
          description="Choose a saved website audit to inspect its international SEO observations."
        />

        {audits.length === 0 ? (
          <EmptyState
            title="No saved audits available"
            description="Create a website audit before inspecting international SEO information."
          />
        ) : (
          <>
            <label
              htmlFor="international-audit-select"
              className="mb-2 block text-xs font-semibold text-slate-700"
            >
              Website audit
            </label>

            <select
              id="international-audit-select"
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
          {/* SCOPE NOTICE */}

          <section className="rounded-xl border border-blue-200 bg-blue-50/50 p-4">
            <div className="flex items-start gap-3">
              <Info
                size={17}
                className="mt-0.5 shrink-0 text-blue-700"
              />

              <div>
                <h2 className="text-xs font-semibold text-blue-900">
                  International SEO inspection
                </h2>

                <p className="mt-1 text-[11px] leading-5 text-blue-800">
                  The dashboard reports extracted
                  language declarations and observed
                  relationships. A valid-looking
                  language tag does not establish
                  complete regional targeting, and a
                  page-level relationship does not
                  establish a reciprocal link on a
                  separately crawled destination.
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
                  Select a page to inspect its language
                  declarations and international signals.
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
                    International SEO inspection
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
                      {getActivePageUrl(profile)}
                    </p>

                    {profile.title && (
                      <p className="mt-2 text-xs text-slate-500">
                        {profile.title}
                      </p>
                    )}
                  </section>

                  {/* SOURCE SELECTOR */}

                  <section className="rounded-xl border border-slate-200 p-4">
                    <SectionHeader
                      title="Extraction source"
                      description="Source HTML and rendered DOM are kept separate by the canonical extraction pipeline."
                    />

                    <div className="flex flex-wrap gap-2">
                      <button
                        type="button"
                        onClick={() =>
                          setSourceType('source')
                        }
                        className={[
                          'rounded-lg px-4 py-2 text-xs font-semibold',
                          sourceType === 'source'
                            ? 'bg-blue-600 text-white'
                            : 'border border-slate-200 text-slate-600 hover:bg-slate-50',
                        ].join(' ')}
                      >
                        Source HTML
                      </button>

                      <button
                        type="button"
                        onClick={() =>
                          setSourceType('rendered')
                        }
                        className={[
                          'rounded-lg px-4 py-2 text-xs font-semibold',
                          sourceType === 'rendered'
                            ? 'bg-blue-600 text-white'
                            : 'border border-slate-200 text-slate-600 hover:bg-slate-50',
                        ].join(' ')}
                      >
                        Rendered DOM
                      </button>
                    </div>

                    <div className="mt-3 flex flex-wrap items-center gap-3">
                      <span className="text-[10px] text-slate-500">
                        Source HTML available:
                        {' '}
                        {sourceResult?.html_available === true
                          ? 'Yes'
                          : sourceResult?.html_available === false
                            ? 'No'
                            : 'Unknown'}
                      </span>

                      <span className="text-[10px] text-slate-500">
                        HTTP headers available:
                        {' '}
                        {activeResult?.http_headers_available === true
                          ? 'Yes'
                          : activeResult?.http_headers_available === false
                            ? 'No'
                            : 'Unknown'}
                      </span>

                      <span className="text-[10px] text-slate-500">
                        Sitemap data available:
                        {' '}
                        {activeResult?.sitemap_data_available === true
                          ? 'Yes'
                          : activeResult?.sitemap_data_available === false
                            ? 'No'
                            : 'Unknown'}
                      </span>
                    </div>
                  </section>

                  {/* RESULT AVAILABILITY */}

                  {activeResult ? (
                    <>
                      <div className="flex flex-wrap items-center gap-2">
                        <StatusBadge
                          value={activeResult.extraction_status}
                        />

                        <span className="text-[10px] text-slate-400">
                          Extracted:
                          {' '}
                          {activeResult.extracted_at ?? 'Not recorded'}
                        </span>
                      </div>

                      {/* METRICS */}

                      <section>
                        <SectionHeader
                          title="International SEO summary"
                          description="Values are from the selected page and selected extraction source."
                        />

                        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 xl:grid-cols-4">
                          <MetricCard
                            label="Declarations"
                            value={formatNumber(
                              summary?.total_declarations ??
                              declarations.length,
                            )}
                            description="Observed hreflang declarations."
                            icon={<Tags size={19} />}
                          />

                          <MetricCard
                            label="Unique languages"
                            value={formatNumber(
                              summary?.unique_languages ??
                              new Set(
                                declarations
                                  .map(
                                    (item) =>
                                      item.language_normalized,
                                  )
                                  .filter(Boolean),
                              ).size,
                            )}
                            description="Distinct normalized language tags."
                            icon={<Languages size={19} />}
                          />

                          <MetricCard
                            label="x-default"
                            value={formatNumber(
                              summary?.x_default_count ??
                              declarations.filter(
                                (item) =>
                                  item.is_default_language,
                              ).length,
                            )}
                            description="Default-language declarations."
                            icon={<Globe size={19} />}
                          />

                          <MetricCard
                            label="Diagnostics"
                            value={formatNumber(
                              summary?.diagnostic_count ??
                              diagnostics.length,
                            )}
                            description="Extraction and validation observations."
                            icon={<ShieldAlert size={19} />}
                          />
                        </div>
                      </section>

                      {/* DECLARATION QUALITY */}

                      <section className="rounded-xl border border-slate-200 p-4">
                        <SectionHeader
                          title="Declaration quality observations"
                        />

                        <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 xl:grid-cols-5">
                          {[
                            [
                              'HTML declarations',
                              summary?.html_declarations,
                            ],
                            [
                              'HTTP declarations',
                              summary?.http_declarations,
                            ],
                            [
                              'Sitemap declarations',
                              summary?.sitemap_declarations,
                            ],
                            [
                              'Self-references',
                              summary?.self_reference_count,
                            ],
                            [
                              'Invalid language tags',
                              summary?.invalid_language_count,
                            ],
                            [
                              'Duplicate declarations',
                              summary?.duplicate_declaration_count,
                            ],
                            [
                              'Conflicting languages',
                              summary?.conflicting_language_count,
                            ],
                            [
                              'Diagnostic records',
                              summary?.diagnostic_count,
                            ],
                            [
                              'Relationships',
                              relationships.length,
                            ],
                            [
                              'Destinations grouped',
                              relationships.length,
                            ],
                          ].map(([label, value], index) => (
                            <div
                              key={`${label}-${index}`}
                              className="rounded-lg border border-slate-200 p-3"
                            >
                              <p className="text-[10px] text-slate-500">
                                {label}
                              </p>

                              <p className="mt-2 text-xl font-semibold text-slate-900">
                                {formatNumber(
                                  value as number | undefined,
                                )}
                              </p>
                            </div>
                          ))}
                        </div>
                      </section>

                      {/* LANGUAGES */}

                      <section>
                        <SectionHeader
                          title="Detected hreflang languages"
                          description="Language tags actually returned by the extractor."
                        />

                        {getArray<string>(
                          summary?.languages,
                        ).length === 0 ? (
                          <EmptyState
                            title="No normalized language tags"
                            description="No normalized language values were returned by this extraction source."
                            icon={<Languages size={22} />}
                          />
                        ) : (
                          <div className="flex flex-wrap gap-2">
                            {summary!.languages!.map(
                              (language) => (
                                <span
                                  key={language}
                                  className="rounded-lg border border-slate-200 bg-white px-3 py-2 text-xs font-semibold text-slate-700"
                                >
                                  {language}
                                </span>
                              ),
                            )}
                          </div>
                        )}
                      </section>

                      {/* RECIPROCITY NOTICE */}

                      <section className="rounded-xl border border-amber-200 bg-amber-50 p-4">
                        <div className="flex items-start gap-3">
                          <AlertTriangle
                            size={17}
                            className="mt-0.5 shrink-0 text-amber-700"
                          />

                          <div>
                            <h3 className="text-xs font-semibold text-amber-900">
                              Cross-page reciprocal validation
                            </h3>

                            <p className="mt-2 text-[11px] leading-5 text-amber-800">
                              The current per-page extractor
                              builds language-destination
                              relationships but explicitly
                              marks their return-link status
                              as not_checked. A reciprocal
                              relationship can only be
                              confirmed by comparing the
                              destination page's declarations
                              with the source page.
                            </p>

                            <div className="mt-3 flex flex-wrap gap-4 text-[10px] font-semibold text-amber-900">
                              <span>
                                Present: {reciprocityCounts.present}
                              </span>

                              <span>
                                Missing: {reciprocityCounts.missing}
                              </span>

                              <span>
                                Not checked: {reciprocityCounts.unchecked}
                              </span>
                            </div>
                          </div>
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
                            Hreflang extraction result unavailable
                          </h3>

                          <p className="mt-2 text-[11px] leading-5 text-amber-800">
                            The selected page profile does
                            not contain a recognized
                            hreflang result for this
                            extraction source. This does
                            not establish that the page
                            has no hreflang declarations.
                          </p>

                          <p className="mt-2 text-[11px] leading-5 text-amber-800">
                            Check the extraction status,
                            source HTML availability and
                            canonical page evidence.
                          </p>
                        </div>
                      </div>
                    </section>
                  )}

                  {/* DETAIL TABS */}

                  {activeResult && (
                    <section className="overflow-hidden rounded-xl border border-slate-200">
                      <header className="border-b border-slate-200 p-4">
                        <h3 className="text-sm font-semibold text-slate-900">
                          International evidence inspector
                        </h3>

                        <div className="mt-4 flex gap-2 overflow-x-auto pb-1">
                          {([
                            ['overview', 'Overview'],
                            ['declarations', 'Declarations'],
                            ['relationships', 'Relationships'],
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

                        {/* OVERVIEW TAB */}

                        {activeTab === 'overview' && (
                          <>
                            <section>
                              <SectionHeader
                                title="Declaration sources"
                              />

                              <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
                                {[
                                  [
                                    'HTML',
                                    summary?.html_declarations,
                                    'Declarations extracted from HTML link elements.',
                                  ],
                                  [
                                    'HTTP headers',
                                    summary?.http_declarations,
                                    'Declarations extracted from HTTP Link headers.',
                                  ],
                                  [
                                    'Sitemap',
                                    summary?.sitemap_declarations,
                                    'Declarations supplied from sitemap discovery.',
                                  ],
                                ].map(([label, value, description]) => (
                                  <MetricCard
                                    key={String(label)}
                                    label={String(label)}
                                    value={formatNumber(
                                      value as number | undefined,
                                    )}
                                    description={String(description)}
                                    icon={<Code2 size={18} />}
                                  />
                                ))}
                              </div>
                            </section>

                            <section>
                              <SectionHeader
                                title="Repeated declaration groups"
                              />

                              {summary?.repeated_declaration_counts &&
                              Object.keys(
                                summary.repeated_declaration_counts,
                              ).length > 0 ? (
                                <div className="overflow-x-auto rounded-lg border border-slate-200">
                                  <table className="w-full min-w-[500px] text-left">
                                    <thead className="bg-slate-50">
                                      <tr>
                                        <th className="px-4 py-3 text-[10px] font-semibold uppercase text-slate-500">
                                          Language and destination
                                        </th>

                                        <th className="px-4 py-3 text-[10px] font-semibold uppercase text-slate-500">
                                          Occurrences
                                        </th>
                                      </tr>
                                    </thead>

                                    <tbody className="divide-y divide-slate-100">
                                      {Object.entries(
                                        summary.repeated_declaration_counts,
                                      ).map(([key, count]) => (
                                        <tr key={key}>
                                          <td className="break-all px-4 py-3 text-[10px] text-slate-700">
                                            {key}
                                          </td>

                                          <td className="px-4 py-3 text-xs font-semibold text-slate-800">
                                            {count}
                                          </td>
                                        </tr>
                                      ))}
                                    </tbody>
                                  </table>
                                </div>
                              ) : (
                                <EmptyState
                                  title="No repeated declaration groups"
                                  description="The summary did not report repeated language-destination groups."
                                />
                              )}
                            </section>

                            <section>
                              <SectionHeader
                                title="Diagnostic categories"
                              />

                              {summary?.diagnostic_categories &&
                              Object.keys(
                                summary.diagnostic_categories,
                              ).length > 0 ? (
                                <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 xl:grid-cols-3">
                                  {Object.entries(
                                    summary.diagnostic_categories,
                                  ).map(([category, count]) => (
                                    <div
                                      key={category}
                                      className="rounded-lg border border-slate-200 p-3"
                                    >
                                      <p className="break-all text-[10px] font-semibold text-slate-600">
                                        {formatLabel(category)}
                                      </p>

                                      <p className="mt-2 text-xl font-semibold text-slate-900">
                                        {formatNumber(count)}
                                      </p>
                                    </div>
                                  ))}
                                </div>
                              ) : (
                                <EmptyState
                                  title="No diagnostic category summary"
                                  description="The extractor did not provide diagnostic category counts."
                                />
                              )}
                            </section>
                          </>
                        )}

                        {/* DECLARATIONS TAB */}

                        {activeTab === 'declarations' && (
                          <section>
                            <SectionHeader
                              title="Hreflang declarations"
                              description="Search and inspect every declaration returned by the selected extraction source."
                            />

                            <div className="mb-4 flex flex-col gap-3 sm:flex-row">
                              <div className="relative flex-1">
                                <Search
                                  size={14}
                                  className="absolute left-3 top-1/2 -translate-y-1/2 text-slate-400"
                                />

                                <input
                                  type="search"
                                  value={declarationSearch}
                                  onChange={(event) =>
                                    setDeclarationSearch(
                                      event.target.value,
                                    )
                                  }
                                  placeholder="Search language, URL, source or ID..."
                                  className="h-9 w-full rounded-lg border border-slate-200 pl-9 pr-3 text-xs outline-none focus:border-blue-400"
                                />
                              </div>

                              <span className="flex h-9 items-center rounded-lg border border-slate-200 px-3 text-[10px] text-slate-500">
                                {filteredDeclarations.length}
                                {' '}of {declarations.length}
                              </span>
                            </div>

                            {filteredDeclarations.length === 0 ? (
                              <EmptyState
                                title="No matching declarations"
                                description={
                                  declarations.length === 0
                                    ? 'The selected extraction result contains no declaration records.'
                                    : 'Try another search term.'
                                }
                              />
                            ) : (
                              <div className="space-y-3">
                                {filteredDeclarations.map(
                                  (declaration, index) => (
                                    <DeclarationCard
                                      key={
                                        declaration.declaration_id ||
                                        `${declaration.language_raw}-${index}`
                                      }
                                      declaration={declaration}
                                    />
                                  ),
                                )}
                              </div>
                            )}
                          </section>
                        )}

                        {/* RELATIONSHIPS TAB */}

                        {activeTab === 'relationships' && (
                          <section>
                            <SectionHeader
                              title="Language-destination relationships"
                              description="Grouped language and destination observations produced for this page."
                            />

                            {relationships.length === 0 ? (
                              <EmptyState
                                title="No relationship records"
                                description="The selected page's hreflang extraction did not return relationship records."
                              />
                            ) : (
                              <>
                                <div className="mb-4 rounded-lg border border-amber-200 bg-amber-50 p-3">
                                  <p className="text-[10px] leading-5 text-amber-900">
                                    These are page-level
                                    relationships. The
                                    backend extractor
                                    explicitly does not
                                    establish cross-page
                                    reciprocal links at
                                    this stage.
                                  </p>
                                </div>

                                <div className="space-y-3">
                                  {relationships.map(
                                    (relationship, index) => (
                                      <RelationshipCard
                                        key={
                                          relationship.relationship_id ||
                                          `${relationship.language}-${index}`
                                        }
                                        relationship={relationship}
                                      />
                                    ),
                                  )}
                                </div>
                              </>
                            )}
                          </section>
                        )}

                        {/* DIAGNOSTICS TAB */}

                        {activeTab === 'diagnostics' && (
                          <section>
                            <SectionHeader
                              title="Hreflang diagnostics"
                              description="Inspect language-tag, declaration, duplication and source-comparison observations."
                            />

                            <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
                              <label className="flex h-9 items-center gap-2 rounded-lg border border-slate-200 px-3 text-[10px] text-slate-600">
                                <Filter size={13} />

                                Severity

                                <select
                                  value={diagnosticSeverity}
                                  onChange={(event) =>
                                    setDiagnosticSeverity(
                                      event.target.value as SeverityFilter,
                                    )
                                  }
                                  className="bg-transparent text-xs outline-none"
                                >
                                  <option value="all">All</option>
                                  <option value="error">Error</option>
                                  <option value="warning">Warning</option>
                                  <option value="info">Info</option>
                                </select>
                              </label>

                              <span className="text-[10px] text-slate-500">
                                {filteredDiagnostics.length}
                                {' '}of {diagnostics.length} diagnostics
                              </span>
                            </div>

                            {filteredDiagnostics.length === 0 ? (
                              <EmptyState
                                title="No matching diagnostics"
                                description={
                                  diagnostics.length === 0
                                    ? 'No diagnostic records were returned by the selected extraction source.'
                                    : 'Try another severity filter.'
                                }
                              />
                            ) : (
                              <div className="space-y-3">
                                {filteredDiagnostics.map(
                                  (diagnostic, index) => (
                                    <DiagnosticCard
                                      key={
                                        diagnostic.diagnostic_id ||
                                        `${diagnostic.category}-${index}`
                                      }
                                      diagnostic={diagnostic}
                                    />
                                  ),
                                )}
                              </div>
                            )}
                          </section>
                        )}

                        {/* RAW EVIDENCE TAB */}

                        {activeTab === 'evidence' && (
                          <div className="space-y-5">
                            <section>
                              <SectionHeader
                                title="Complete hreflang extraction result"
                              />

                              <pre className="max-h-[600px] overflow-auto whitespace-pre-wrap break-all rounded-lg bg-slate-950 p-4 font-mono text-[10px] leading-5 text-slate-100">
                                {safeJson(activeResult)}
                              </pre>
                            </section>

                            <section>
                              <SectionHeader
                                title="Complete canonical page profile"
                              />

                              <details className="rounded-lg border border-slate-200">
                                <summary className="cursor-pointer px-4 py-3 text-xs font-semibold text-slate-700">
                                  Expand complete page profile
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

                  {/* EXTRACTION STATUS */}

                  {!activeResult && (
                    <section className="rounded-xl border border-amber-200 bg-amber-50 p-4">
                      <h3 className="text-xs font-semibold text-amber-900">
                        Extraction result is unavailable
                      </h3>

                      <p className="mt-2 text-[11px] leading-5 text-amber-800">
                        The selected source does not
                        currently contain a recognizable
                        hreflang extraction result. Do
                        not interpret this as proof that
                        the page has no language
                        declarations.
                      </p>
                    </section>
                  )}

                  {/* EXTRACTOR STATUS */}

                  {profile.extraction_statuses &&
                    profile.extraction_statuses.length > 0 && (
                      <section>
                        <SectionHeader
                          title="Page extraction statuses"
                          description="Canonical extractor execution records returned by the page profile."
                        />

                        <div className="space-y-2">
                          {profile.extraction_statuses.map(
                            (status, index) => (
                              <div
                                key={`${String(status.extractor ?? status.name ?? index)}-${index}`}
                                className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-slate-200 p-3"
                              >
                                <div>
                                  <p className="text-xs font-semibold text-slate-800">
                                    {formatLabel(
                                      status.extractor ??
                                      status.name,
                                    )}
                                  </p>

                                  <p className="mt-1 text-[10px] text-slate-500">
                                    {getText(status.source) ??
                                      'Source not recorded'}
                                  </p>
                                </div>

                                <StatusBadge
                                  value={
                                    status.status ??
                                    status.execution_status
                                  }
                                />
                              </div>
                            ),
                          )}
                        </div>
                      </section>
                    )}

                  {/* RAW HTTP OBSERVATIONS */}

                  <section className="rounded-xl border border-slate-200 p-4">
                    <SectionHeader
                      title="HTTP response evidence"
                      description="Raw normalized response observations from the canonical page profile."
                    />

                    {profile.http_observations ? (
                      <details>
                        <summary className="cursor-pointer text-[10px] font-semibold text-blue-700">
                          Inspect HTTP observations
                        </summary>

                        <pre className="mt-3 max-h-[500px] overflow-auto whitespace-pre-wrap break-all rounded-lg bg-slate-950 p-4 font-mono text-[10px] leading-5 text-slate-100">
                          {safeJson(
                            profile.http_observations,
                          )}
                        </pre>
                      </details>
                    ) : (
                      <p className="text-[11px] text-slate-500">
                        HTTP observations are not available
                        in this page profile.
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
                  Cross-page international validation requires integration
                </h3>

                <p className="mt-1 text-[11px] leading-5 text-amber-800">
                  extraction/hreflang.py contains
                  analyze_hreflang_relationships(),
                  which can compare declarations
                  across crawled pages and detect
                  missing return links. However,
                  extraction/page_data.py invokes
                  individual-page extraction and does
                  not automatically run that
                  cross-page analysis. Consequently,
                  reciprocal validation cannot be
                  represented as complete until the
                  cross-page result is persisted and
                  exposed through the canonical
                  reporting pipeline.
                </p>
              </div>
            </div>
          </section>
        </>
      )}

      {/* FOOTER */}

      <footer className="flex flex-wrap items-center justify-between gap-3 border-t border-slate-200 pt-4">
        <div className="flex items-center gap-2 text-[10px] text-slate-400">
          <Globe size={13} />

          International SEO · Hreflang · Language targeting
        </div>

        <span className="text-[10px] text-slate-400">
          SEO Auditor · International
        </span>
      </footer>
    </main>
  );
}

export default InternationalPage;
