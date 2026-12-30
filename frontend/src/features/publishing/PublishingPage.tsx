
/**
 * SEO Auditor - Publishing Dashboard
 *
 * File:
 * frontend/src/features/publishing/PublishingPage.tsx
 *
 * Phase 9 - Publishing feature.
 *
 * Existing backend integration:
 * - extraction/content.py
 * - extraction/schema.py
 * - extraction/page_data.py
 * - api/routes/pages.py
 * - storage/repositories/pages.py
 *
 * Data sources:
 * - Canonical page listing
 * - Canonical page profile
 * - Article and BlogPosting structured data
 * - JSON-LD, Microdata and RDFa observations
 * - Publication and modification metadata when extracted
 * - Content extraction observations
 *
 * Important:
 * - No invented publishing API endpoints.
 * - No publication dates inferred from crawl timestamps.
 * - Missing structured data is not automatically treated
 *   as proof that a page is not an article.
 * - Schema observations are not Google rich-result
 *   eligibility verdicts.
 * - Publication metadata is displayed only when evidence
 *   is present in the canonical page profile.
 */

import {
  useMemo,
  useState,
  type FormEvent,
  type ReactNode,
} from 'react';

import {
  useQuery,
} from '@tanstack/react-query';

import {
  AlertCircle,
  AlertTriangle,
  BookOpen,
  Calendar,
  CheckCircle2,
  ChevronDown,
  ChevronLeft,
  ChevronRight,
  CircleHelp,
  Clock,
  Code2,
  FileSearch,
  Filter,
  FileText,
  Info,
  Newspaper,
  RefreshCw,
  Search,
  ShieldAlert,
  Tags,
  User,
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
  'publishing-dashboard',
] as const;

const DEFAULT_PAGE_SIZE = 50;

const PAGE_SIZE_OPTIONS = [
  25,
  50,
  100,
] as const;

const ARTICLE_TYPES = new Set([
  'Article',
  'NewsArticle',
  'BlogPosting',
  'Report',
  'ScholarlyArticle',
  'TechArticle',
  'SocialMediaPosting',
  'AdvertiserContentArticle',
  'AnalysisNewsArticle',
  'AskPublicNewsArticle',
  'BackgroundNewsArticle',
  'OpinionNewsArticle',
  'ReportageNewsArticle',
  'ReviewNewsArticle',
  'SatiricalArticle',
]);

type PublishingTab =
  | 'overview'
  | 'metadata'
  | 'structured-data'
  | 'content'
  | 'diagnostics'
  | 'evidence';

type SourceType =
  | 'source'
  | 'rendered';

type PublishingFilter =
  | 'all'
  | 'article'
  | 'blog'
  | 'news'
  | 'other';

type Severity =
  | 'error'
  | 'warning'
  | 'info'
  | 'unknown';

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
  canonical_url?: string | null;
  page_type?: string | null;
  page_type_confidence?: number | null;
  http_status?: number | null;
  content_type?: string | null;
  extraction_state?: string | null;
  title?: string | null;
  meta_description?: string | null;
  h1?: string | null;
  word_count?: number | null;
  first_seen_at?: string | null;
  fetched_at?: string | null;
  created_at?: string | null;
  updated_at?: string | null;
}

interface PaginatedResponse<T> {
  audit_id?: string;
  items: T[];
  total: number;
  limit: number;
  offset: number;
  has_more?: boolean;
}

interface SchemaEntity {
  entity_id?: string;
  block_id?: string;
  page_id?: string | null;
  page_url?: string;
  source?: string;
  format?: string;
  entity_index?: number;
  schema_types?: string[];
  entity_identifier?: string | null;
  entity_name?: string | null;
  parent_entity_id?: string | null;
  relationship_type?: string | null;
  property_path?: string;
  raw_entity?: unknown;
  normalized_entity?: Record<string, unknown>;
  dom_path?: string | null;
  extraction_timestamp?: string;
  metadata?: Record<string, unknown>;
}

interface SchemaProperty {
  property_id?: string;
  entity_id?: string;
  property_name?: string;
  property_path?: string;
  raw_value?: unknown;
  normalized_value?: string | null;
  value_type?: string;
  source?: string;
  format?: string;
  metadata?: Record<string, unknown>;
}

interface SchemaMarkupBlock {
  block_id?: string;
  source?: string;
  format?: string;
  occurrence_index?: number;
  raw_markup?: string;
  parse_status?: string;
  content_type?: string | null;
  schema_types?: string[];
  entity_count?: number;
  property_count?: number;
  duplicate_of_block_id?: string | null;
  extraction_timestamp?: string;
  metadata?: Record<string, unknown>;
}

interface SchemaDiagnostic {
  diagnostic_id?: string;
  category?: string;
  severity?: string;
  message?: string;
  source?: string;
  format?: string | null;
  dom_path?: string | null;
  line_number?: number | null;
  column_number?: number | null;
  details?: Record<string, unknown>;
}

interface SchemaResult {
  page_id?: string | null;
  page_url?: string;
  extracted_at?: string;
  blocks?: SchemaMarkupBlock[];
  entities?: SchemaEntity[];
  properties?: SchemaProperty[];
  relationships?: Array<Record<string, unknown>>;
  diagnostics?: SchemaDiagnostic[];
  summary?: Record<string, unknown>;
  source_html_available?: boolean;
  rendered_html_available?: boolean;
  extraction_status?: string;
}

interface ContentResult {
  page_url?: string;
  extracted_at?: string;
  source?: ContentHtmlResult;
  rendered?: ContentHtmlResult | null;
  summary?: Record<string, unknown>;
  diagnostics?: ContentDiagnostic[];
  extraction_status?: string;
}

interface ContentHtmlResult {
  source?: string;
  html_available?: boolean;
  visible_text?: string;
  main_content_text?: string;
  hidden_text?: string;
  navigation_text?: string;
  header_text?: string;
  footer_text?: string;
  text_blocks?: Array<Record<string, unknown>>;
  visible_statistics?: Record<string, unknown>;
  main_content_statistics?: Record<string, unknown>;
  language?: Record<string, unknown>;
  readability?: Record<string, unknown>;
  extraction_method?: string;
  extraction_confidence?: number;
  extraction_dom_path?: string | null;
  diagnostics?: ContentDiagnostic[];
}

interface ContentDiagnostic {
  category?: string;
  message?: string;
  source?: string;
  severity?: string;
  field_name?: string | null;
  details?: Record<string, unknown>;
}

interface PageProfile {
  page_id?: string;
  audit_id?: string;
  requested_url?: string | null;
  normalized_url?: string | null;
  final_url?: string | null;
  canonical_url?: string | null;
  title?: string | null;
  meta_description?: string | null;
  h1?: string | null;
  http_status?: number | null;
  word_count?: number | null;
  page_type?: string | null;
  extraction_state?: string | null;

  extraction_results?: {
    source?: Record<string, unknown>;
    rendered?: Record<string, unknown>;
    [key: string]: unknown;
  };

  extraction_statuses?: Array<Record<string, unknown>>;

  diagnostics?: Array<Record<string, unknown>>;

  metadata?: Record<string, unknown>;

  http_observations?: Record<string, unknown>;

  [key: string]: unknown;
}

interface PageProfileResponse {
  audit_id: string;
  page_id: string;
  profile: PageProfile;
}

interface ArticleObservation {
  entity: SchemaEntity;
  type: string;
  source: string;
  headline: string | null;
  description: string | null;
  datePublished: string | null;
  dateModified: string | null;
  author: string | null;
  publisher: string | null;
  image: string | null;
  url: string | null;
  articleSection: string | null;
  keywords: string | null;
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

  return new Intl.DateTimeFormat(
    undefined,
    {
      year: 'numeric',
      month: 'short',
      day: 'numeric',
      hour: '2-digit',
      minute: '2-digit',
    },
  ).format(date);
}

function formatDateOnly(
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

  return new Intl.DateTimeFormat(
    undefined,
    {
      year: 'numeric',
      month: 'short',
      day: 'numeric',
    },
  ).format(date);
}

// ============================================================
// EXTRACTOR RESULT NORMALIZATION
// ============================================================

function unwrapResult(
  value: unknown,
): unknown {
  let current = value;

  for (let depth = 0; depth < 3; depth += 1) {
    if (!isRecord(current)) {
      break;
    }

    if (
      'result' in current &&
      current.result !== undefined
    ) {
      current = current.result;
      continue;
    }

    break;
  }

  return current;
}

function getExtractorResult<T>(
  profile: PageProfile,
  source: SourceType,
  extractor: string,
): T | null {
  const sourceResults =
    profile.extraction_results?.[source];

  if (!isRecord(sourceResults)) {
    return null;
  }

  const raw = sourceResults[extractor];

  if (
    raw === null ||
    raw === undefined
  ) {
    return null;
  }

  const result = unwrapResult(raw);

  if (!isRecord(result)) {
    return null;
  }

  return result as T;
}

function getSchemaResult(
  profile: PageProfile,
  source: SourceType,
): SchemaResult | null {
  return getExtractorResult<SchemaResult>(
    profile,
    source,
    'schema',
  );
}

function getContentResult(
  profile: PageProfile,
  source: SourceType,
): ContentResult | null {
  return getExtractorResult<ContentResult>(
    profile,
    source,
    'content',
  );
}

// ============================================================
// STRUCTURED DATA HELPERS
// ============================================================

function getSchemaTypeName(
  value: string,
): string {
  const normalized = value
    .trim()
    .replace(/\/+$/, '');

  const hashIndex =
    normalized.lastIndexOf('#');

  const slashIndex =
    normalized.lastIndexOf('/');

  const index = Math.max(
    hashIndex,
    slashIndex,
  );

  return index >= 0
    ? normalized.slice(index + 1)
    : normalized;
}

function isArticleType(
  value: string,
): boolean {
  return ARTICLE_TYPES.has(
    getSchemaTypeName(value),
  );
}

function isBlogType(
  value: string,
): boolean {
  return getSchemaTypeName(value) ===
    'BlogPosting';
}

function isNewsType(
  value: string,
): boolean {
  return getSchemaTypeName(value).includes(
    'NewsArticle',
  );
}

function firstText(
  ...values: unknown[]
): string | null {
  for (const value of values) {
    const text = getText(value);

    if (text) {
      return text;
    }
  }

  return null;
}

function getNestedText(
  value: unknown,
): string | null {
  if (typeof value === 'string') {
    return getText(value);
  }

  if (Array.isArray(value)) {
    for (const item of value) {
      const result = getNestedText(item);

      if (result) {
        return result;
      }
    }

    return null;
  }

  if (!isRecord(value)) {
    return null;
  }

  return firstText(
    value.name,
    value.headline,
    value.url,
    value['@id'],
    value.value,
  );
}

function getArticleField(
  entity: SchemaEntity,
  propertyName: string,
): string | null {
  const normalized =
    entity.normalized_entity ?? {};

  const raw = entity.raw_entity;

  const sources: unknown[] = [
    normalized,
    raw,
  ];

  const target = propertyName.toLowerCase();

  for (const source of sources) {
    if (!isRecord(source)) {
      continue;
    }

    for (const [key, value] of Object.entries(source)) {
      if (key.toLowerCase() !== target) {
        continue;
      }

      const result = getNestedText(value);

      if (result) {
        return result;
      }
    }
  }

  return null;
}

function buildArticleObservations(
  result: SchemaResult | null,
): ArticleObservation[] {
  if (!result) {
    return [];
  }

  return getArray<SchemaEntity>(
    result.entities,
  ).flatMap((entity) => {
    const types = getArray<string>(
      entity.schema_types,
    );

    const articleType = types.find(
      (type) => isArticleType(type),
    );

    if (!articleType) {
      return [];
    }

    return [{
      entity,
      type: getSchemaTypeName(articleType),
      source: getText(entity.source) ?? 'Unknown',

      headline: firstText(
        getArticleField(entity, 'headline'),
        entity.entity_name,
      ),

      description: getArticleField(
        entity,
        'description',
      ),

      datePublished: getArticleField(
        entity,
        'datePublished',
      ),

      dateModified: getArticleField(
        entity,
        'dateModified',
      ),

      author: getArticleField(
        entity,
        'author',
      ),

      publisher: getArticleField(
        entity,
        'publisher',
      ),

      image: getArticleField(
        entity,
        'image',
      ),

      url: firstText(
        getArticleField(entity, 'url'),
        entity.page_url,
      ),

      articleSection: getArticleField(
        entity,
        'articleSection',
      ),

      keywords: getArticleField(
        entity,
        'keywords',
      ),
    }];
  });
}

// ============================================================
// METADATA HELPERS
// ============================================================

function findMetadataValues(
  value: unknown,
  wantedKeys: string[],
  depth = 0,
): string[] {
  if (
    depth > 8 ||
    value === null ||
    value === undefined
  ) {
    return [];
  }

  const wanted = new Set(
    wantedKeys.map((key) => key.toLowerCase()),
  );

  if (Array.isArray(value)) {
    return value.flatMap((item) =>
      findMetadataValues(
        item,
        wantedKeys,
        depth + 1,
      ),
    );
  }

  if (!isRecord(value)) {
    return [];
  }

  const output: string[] = [];

  for (const [key, child] of Object.entries(value)) {
    if (wanted.has(key.toLowerCase())) {
      const text = getNestedText(child);

      if (text) {
        output.push(text);
      }
    }

    if (
      isRecord(child) ||
      Array.isArray(child)
    ) {
      output.push(
        ...findMetadataValues(
          child,
          wantedKeys,
          depth + 1,
        ),
      );
    }
  }

  return output;
}

function getUniqueValues(
  values: string[],
): string[] {
  return [
    ...new Set(
      values
        .map((value) => value.trim())
        .filter(Boolean),
    ),
  ];
}

function getPageMetadata(
  profile: PageProfile,
  keys: string[],
): string[] {
  const sources: unknown[] = [
    profile.metadata,
    profile.extraction_results,
  ];

  return getUniqueValues(
    sources.flatMap((source) =>
      findMetadataValues(source, keys),
    ),
  );
}

// ============================================================
// PAGE CLASSIFICATION
// ============================================================

function classifyArticle(
  observation: ArticleObservation,
): PublishingFilter {
  if (isBlogType(observation.type)) {
    return 'blog';
  }

  if (isNewsType(observation.type)) {
    return 'news';
  }

  return 'article';
}

function getPageArticleTypes(
  page: PageRecord,
): string[] {
  const pageType = getText(page.page_type);

  if (!pageType) {
    return [];
  }

  return [pageType];
}

function getPageClassification(
  page: PageRecord,
  profile?: PageProfile | null,
): PublishingFilter {
  const pageTypes = [
    ...getPageArticleTypes(page),
  ];

  if (profile?.page_type) {
    pageTypes.push(profile.page_type);
  }

  const normalized = pageTypes.join(' ').toLowerCase();

  if (
    normalized.includes('blog') ||
    normalized.includes('blogposting')
  ) {
    return 'blog';
  }

  if (
    normalized.includes('news') ||
    normalized.includes('newsarticle')
  ) {
    return 'news';
  }

  if (
    normalized.includes('article') ||
    normalized.includes('editorial')
  ) {
    return 'article';
  }

  return 'other';
}

// ============================================================
// UI COMPONENTS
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
      <RefreshCw
        size={16}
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
            Unable to retrieve publishing information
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

// ============================================================
// ARTICLE CARD
// ============================================================

function ArticleCard({
  observation,
}: {
  observation: ArticleObservation;
}) {
  const [expanded, setExpanded] =
    useState(false);

  return (
    <article className="rounded-xl border border-slate-200 bg-white p-4">
      <div className="flex flex-col justify-between gap-3 sm:flex-row sm:items-start">
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-2">
            <span className="rounded-full bg-blue-50 px-3 py-1 text-[10px] font-semibold text-blue-800">
              {observation.type}
            </span>

            <span className="rounded-full bg-slate-100 px-2.5 py-1 text-[10px] font-semibold text-slate-600">
              {formatLabel(observation.source)}
            </span>
          </div>

          <h3 className="mt-3 break-words text-sm font-semibold text-slate-900">
            {observation.headline ??
              observation.entity.entity_name ??
              'Article headline unavailable'}
          </h3>

          {observation.description && (
            <p className="mt-2 line-clamp-3 text-xs leading-5 text-slate-500">
              {observation.description}
            </p>
          )}

          <div className="mt-3 flex flex-wrap gap-3 text-[10px] text-slate-500">
            <span className="inline-flex items-center gap-1">
              <Calendar size={12} />
              Published:
              {' '}
              {formatDateOnly(
                observation.datePublished,
              )}
            </span>

            <span className="inline-flex items-center gap-1">
              <Clock size={12} />
              Modified:
              {' '}
              {formatDateOnly(
                observation.dateModified,
              )}
            </span>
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
            <DataValue
              label="Entity ID"
              value={observation.entity.entity_id}
            />

            <DataValue
              label="Schema type"
              value={observation.type}
            />

            <DataValue
              label="Author"
              value={observation.author}
            />

            <DataValue
              label="Publisher"
              value={observation.publisher}
            />

            <DataValue
              label="Publication date"
              value={observation.datePublished}
            />

            <DataValue
              label="Modification date"
              value={observation.dateModified}
            />

            <DataValue
              label="Article section"
              value={observation.articleSection}
            />

            <DataValue
              label="Keywords"
              value={observation.keywords}
            />

            <DataValue
              label="Image"
              value={observation.image}
            />

            <DataValue
              label="Article URL"
              value={observation.url}
            />

            <DataValue
              label="Structured data format"
              value={observation.entity.format}
            />

            <DataValue
              label="DOM path"
              value={observation.entity.dom_path}
            />
          </div>

          <details>
            <summary className="cursor-pointer text-[10px] font-semibold text-blue-700">
              View normalized structured-data entity
            </summary>

            <pre className="mt-3 max-h-96 overflow-auto whitespace-pre-wrap break-all rounded-lg bg-slate-950 p-4 font-mono text-[10px] leading-5 text-slate-100">
              {safeJson(
                observation.entity.normalized_entity ??
                observation.entity.raw_entity,
              )}
            </pre>
          </details>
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
  diagnostic: SchemaDiagnostic | ContentDiagnostic;
}) {
  const [expanded, setExpanded] =
    useState(false);

  const schemaDiagnostic =
    diagnostic as SchemaDiagnostic;

  const contentDiagnostic =
    diagnostic as ContentDiagnostic;

  const category =
    schemaDiagnostic.category ??
    contentDiagnostic.category ??
    'unknown';

  const message =
    schemaDiagnostic.message ??
    contentDiagnostic.message ??
    'No diagnostic message supplied.';

  const source =
    schemaDiagnostic.source ??
    contentDiagnostic.source ??
    'Unknown';

  const details =
    schemaDiagnostic.details ??
    contentDiagnostic.details;

  return (
    <article className="rounded-xl border border-slate-200 bg-white p-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <code className="break-all text-xs font-semibold text-slate-800">
          {category}
        </code>

        <SeverityBadge
          value={diagnostic.severity}
        />
      </div>

      <p className="mt-3 text-xs leading-5 text-slate-600">
        {message}
      </p>

      <div className="mt-3 flex flex-wrap items-center gap-3 text-[10px] text-slate-400">
        <span>
          Source: {source}
        </span>

        {schemaDiagnostic.format && (
          <span>
            Format: {schemaDiagnostic.format}
          </span>
        )}
      </div>

      {(details ||
        schemaDiagnostic.dom_path) && (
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
              {schemaDiagnostic.dom_path && (
                <code className="block break-all rounded-lg bg-slate-950 p-3 text-[10px] text-slate-100">
                  {schemaDiagnostic.dom_path}
                </code>
              )}

              {details && (
                <pre className="max-h-64 overflow-auto whitespace-pre-wrap break-all rounded-lg bg-slate-950 p-3 font-mono text-[10px] leading-5 text-slate-100">
                  {safeJson(details)}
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
// MAIN PUBLISHING PAGE
// ============================================================

export function PublishingPage() {
  // ----------------------------------------------------------
  // AUDIT SELECTION
  // ----------------------------------------------------------

  const [selectedAuditId, setSelectedAuditId] =
    useState('');

  // ----------------------------------------------------------
  // PAGE SEARCH AND PAGINATION
  // ----------------------------------------------------------

  const [search, setSearch] =
    useState('');

  const [appliedSearch, setAppliedSearch] =
    useState('');

  const [limit, setLimit] =
    useState(DEFAULT_PAGE_SIZE);

  const [offset, setOffset] =
    useState(0);

  // ----------------------------------------------------------
  // PAGE FILTER
  // ----------------------------------------------------------

  const [publishingFilter, setPublishingFilter] =
    useState<PublishingFilter>('all');

  // ----------------------------------------------------------
  // PAGE SELECTION
  // ----------------------------------------------------------

  const [selectedPageId, setSelectedPageId] =
    useState<string | null>(null);

  // ----------------------------------------------------------
  // DETAIL STATE
  // ----------------------------------------------------------

  const [activeTab, setActiveTab] =
    useState<PublishingTab>('overview');

  const [sourceType, setSourceType] =
    useState<SourceType>('source');

  const [schemaSearch, setSchemaSearch] =
    useState('');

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
  // PAGE PROFILE QUERY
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
  // SOURCE AND RENDERED EXTRACTIONS
  // ----------------------------------------------------------

  const sourceSchema = useMemo(
    () =>
      profile
        ? getSchemaResult(profile, 'source')
        : null,
    [profile],
  );

  const renderedSchema = useMemo(
    () =>
      profile
        ? getSchemaResult(profile, 'rendered')
        : null,
    [profile],
  );

  const sourceContent = useMemo(
    () =>
      profile
        ? getContentResult(profile, 'source')
        : null,
    [profile],
  );

  const renderedContent = useMemo(
    () =>
      profile
        ? getContentResult(profile, 'rendered')
        : null,
    [profile],
  );

  const activeSchema =
    sourceType === 'source'
      ? sourceSchema
      : renderedSchema;

  const activeContent =
    sourceType === 'source'
      ? sourceContent
      : renderedContent;

  // ----------------------------------------------------------
  // ARTICLE OBSERVATIONS
  // ----------------------------------------------------------

  const sourceArticles = useMemo(
    () =>
      buildArticleObservations(
        sourceSchema,
      ),
    [sourceSchema],
  );

  const renderedArticles = useMemo(
    () =>
      buildArticleObservations(
        renderedSchema,
      ),
    [renderedSchema],
  );

  const activeArticles =
    sourceType === 'source'
      ? sourceArticles
      : renderedArticles;

  // ----------------------------------------------------------
  // FILTERED ARTICLE OBSERVATIONS
  // ----------------------------------------------------------

  const filteredArticles = useMemo(() => {
    const normalized =
      schemaSearch.trim().toLowerCase();

    if (!normalized) {
      return activeArticles;
    }

    return activeArticles.filter(
      (article) =>
        [
          article.type,
          article.headline,
          article.description,
          article.author,
          article.publisher,
          article.datePublished,
          article.dateModified,
          article.articleSection,
          article.keywords,
          article.url,
        ]
          .filter(Boolean)
          .join(' ')
          .toLowerCase()
          .includes(normalized),
    );
  }, [
    activeArticles,
    schemaSearch,
  ]);

  // ----------------------------------------------------------
  // SCHEMA DIAGNOSTICS
  // ----------------------------------------------------------

  const schemaDiagnostics =
    getArray<SchemaDiagnostic>(
      activeSchema?.diagnostics,
    );

  const contentDiagnostics =
    getArray<ContentDiagnostic>(
      activeContent?.source?.diagnostics,
    );

  const allDiagnostics = useMemo(
    () => [
      ...schemaDiagnostics,
      ...contentDiagnostics,
    ],
    [
      schemaDiagnostics,
      contentDiagnostics,
    ],
  );

  // ----------------------------------------------------------
  // SCHEMA BLOCKS
  // ----------------------------------------------------------

  const schemaBlocks =
    getArray<SchemaMarkupBlock>(
      activeSchema?.blocks,
    );

  const schemaEntities =
    getArray<SchemaEntity>(
      activeSchema?.entities,
    );

  const schemaProperties =
    getArray<SchemaProperty>(
      activeSchema?.properties,
    );

  // ----------------------------------------------------------
  // PAGE CLASSIFICATION
  // ----------------------------------------------------------

  const filteredPages = useMemo(() => {
    if (publishingFilter === 'all') {
      return pages;
    }

    return pages.filter((page) => {
      const classification =
        getPageClassification(page);

      return classification === publishingFilter;
    });
  }, [
    pages,
    publishingFilter,
  ]);

  // ----------------------------------------------------------
  // ARTICLE SUMMARY
  // ----------------------------------------------------------

  const articleCounts = useMemo(() => {
    return activeArticles.reduce(
      (counts, article) => {
        counts.total += 1;

        if (isBlogType(article.type)) {
          counts.blog += 1;
        } else if (isNewsType(article.type)) {
          counts.news += 1;
        } else {
          counts.article += 1;
        }

        if (article.datePublished) {
          counts.publishedDates += 1;
        }

        if (article.dateModified) {
          counts.modifiedDates += 1;
        }

        if (article.author) {
          counts.authors += 1;
        }

        if (article.publisher) {
          counts.publishers += 1;
        }

        return counts;
      },
      {
        total: 0,
        article: 0,
        blog: 0,
        news: 0,
        publishedDates: 0,
        modifiedDates: 0,
        authors: 0,
        publishers: 0,
      },
    );
  }, [activeArticles]);

  // ----------------------------------------------------------
  // HANDLERS
  // ----------------------------------------------------------

  function resetSelection() {
    setOffset(0);
    setSelectedPageId(null);
    setActiveTab('overview');
    setSourceType('source');
    setSchemaSearch('');
  }

  function handleAuditChange(
    auditId: string,
  ) {
    setSelectedAuditId(auditId);
    resetSelection();
  }

  function handleSearch(
    event: FormEvent<HTMLFormElement>,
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
    setSchemaSearch('');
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
          Publishing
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
  // MAIN DASHBOARD
  // ==========================================================

  return (
    <main className="mx-auto w-full max-w-[1600px] space-y-6 p-5 sm:p-6 lg:p-8">

      {/* PAGE HEADER */}

      <header className="flex flex-col justify-between gap-4 sm:flex-row sm:items-start">
        <div className="flex items-center gap-3">
          <div className="flex h-11 w-11 items-center justify-center rounded-xl bg-blue-50 text-blue-600">
            <Newspaper size={22} />
          </div>

          <div>
            <h1 className="text-2xl font-semibold tracking-tight text-slate-900">
              Publishing
            </h1>

            <p className="mt-1 text-xs text-slate-500">
              Inspect article structured data,
              publication dates, authors,
              publishers and content publication
              signals.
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
          description="Choose a saved website audit to inspect publishing and article-related observations."
        />

        {audits.length === 0 ? (
          <EmptyState
            title="No saved audits available"
            description="Create a website audit before inspecting publishing information."
          />
        ) : (
          <>
            <label
              htmlFor="publishing-audit-select"
              className="mb-2 block text-xs font-semibold text-slate-700"
            >
              Website audit
            </label>

            <select
              id="publishing-audit-select"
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

                <StatusBadge
                  value={selectedAudit.status}
                />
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
                  Publishing data scope
                </h2>

                <p className="mt-1 text-[11px] leading-5 text-blue-800">
                  Publication dates, authors, publishers
                  and article types are displayed when
                  present in extracted structured data
                  or canonical page metadata. Crawl
                  timestamps are not treated as
                  publication dates. Missing data
                  means unavailable evidence, not
                  necessarily a publishing error.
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

          {/* PAGE FILTER */}

          <section className="flex flex-wrap items-center gap-2">
            <span className="mr-1 inline-flex items-center gap-2 text-[11px] font-semibold text-slate-500">
              <Filter size={13} />
              Page classification
            </span>

            {([
              ['all', 'All pages'],
              ['article', 'Articles'],
              ['blog', 'Blog'],
              ['news', 'News'],
              ['other', 'Other / unknown'],
            ] as const).map(([value, label]) => (
              <button
                key={value}
                type="button"
                onClick={() => {
                  setPublishingFilter(value);
                  setSelectedPageId(null);
                }}
                className={[
                  'rounded-lg px-3 py-2 text-[10px] font-semibold',
                  publishingFilter === value
                    ? 'bg-blue-600 text-white'
                    : 'border border-slate-200 bg-white text-slate-600 hover:bg-slate-50',
                ].join(' ')}
              >
                {label}
              </button>
            ))}
          </section>

          {/* PAGE INVENTORY */}

          <section className="overflow-hidden rounded-xl border border-slate-200 bg-white shadow-sm">
            <header className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-200 p-4">
              <div>
                <h2 className="text-sm font-semibold text-slate-900">
                  Publishing page inventory
                </h2>

                <p className="mt-1 text-[10px] text-slate-500">
                  Select a page to inspect its publication
                  and structured-data observations.
                </p>
              </div>

              {pagesQuery.isFetching && (
                <span className="inline-flex items-center gap-2 text-[10px] text-slate-500">
                  <RefreshCw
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
            ) : filteredPages.length === 0 ? (
              <EmptyState
                title="No matching pages"
                description="No pages match the selected search and classification filters."
              />
            ) : (
              <>
                <div className="overflow-x-auto">
                  <table className="w-full min-w-[850px] text-left">
                    <thead className="bg-slate-50">
                      <tr>
                        {[
                          'Page URL',
                          'Page type',
                          'HTTP status',
                          'Word count',
                          'Extraction state',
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
                      {filteredPages.map((page) => {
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
                              <span className="rounded-full bg-slate-100 px-2.5 py-1 text-[10px] font-semibold text-slate-600">
                                {formatLabel(
                                  page.page_type,
                                )}
                              </span>
                            </td>

                            <td className="px-4 py-3">
                              <span className="rounded-full bg-slate-100 px-2.5 py-1 text-[10px] font-semibold text-slate-700">
                                {page.http_status ??
                                  'Unknown'}
                              </span>
                            </td>

                            <td className="px-4 py-3 text-xs text-slate-600">
                              {formatNumber(
                                page.word_count,
                              )}
                            </td>

                            <td className="px-4 py-3">
                              <StatusBadge
                                value={page.extraction_state}
                              />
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

          {/* SELECTED PAGE PROFILE */}

          {selectedPageId && (
            <section className="overflow-hidden rounded-xl border border-slate-200 bg-white shadow-sm">
              <header className="flex items-start justify-between gap-3 border-b border-slate-200 p-5">
                <div className="min-w-0">
                  <p className="text-[10px] font-semibold uppercase tracking-wide text-blue-600">
                    Selected publishing page
                  </p>

                  <h2 className="mt-2 text-sm font-semibold text-slate-900">
                    Page publishing inspection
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
                      {profile.final_url ??
                        profile.normalized_url ??
                        profile.requested_url ??
                        'URL unavailable'}
                    </p>

                    <div className="mt-3 flex flex-wrap gap-2">
                      <StatusBadge
                        value={profile.extraction_state}
                      />

                      <span className="rounded-full bg-slate-100 px-2.5 py-1 text-[10px] font-semibold text-slate-600">
                        {formatLabel(
                          getPageClassification(
                            {
                              page_id: selectedPageId,
                              page_type: profile.page_type,
                            },
                            profile,
                          ),
                        )}
                      </span>
                    </div>
                  </section>

                  {/* SOURCE SELECTOR */}

                  <section className="rounded-xl border border-slate-200 p-4">
                    <SectionHeader
                      title="Extraction source"
                      description="Inspect source HTML and rendered DOM results independently."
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

                    <div className="mt-3 flex flex-wrap gap-4 text-[10px] text-slate-500">
                      <span>
                        Schema status:
                        {' '}
                        {activeSchema?.extraction_status ??
                          'Unavailable'}
                      </span>

                      <span>
                        Content status:
                        {' '}
                        {activeContent?.extraction_status ??
                          'Unavailable'}
                      </span>
                    </div>
                  </section>

                  {/* ARTICLE METRICS */}

                  <section>
                    <SectionHeader
                      title="Publishing summary"
                      description="Structured-data observations for the selected page and extraction source."
                    />

                    <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 xl:grid-cols-4">
                      <MetricCard
                        label="Article entities"
                        value={formatNumber(
                          activeArticles.length,
                        )}
                        description="Detected Article and BlogPosting entities."
                        icon={<Newspaper size={19} />}
                      />

                      <MetricCard
                        label="Publication dates"
                        value={formatNumber(
                          articleCounts.publishedDates,
                        )}
                        description="Article entities containing datePublished."
                        icon={<Calendar size={19} />}
                      />

                      <MetricCard
                        label="Modification dates"
                        value={formatNumber(
                          articleCounts.modifiedDates,
                        )}
                        description="Article entities containing dateModified."
                        icon={<Clock size={19} />}
                      />

                      <MetricCard
                        label="Schema diagnostics"
                        value={formatNumber(
                          schemaDiagnostics.length,
                        )}
                        description="Structured-data extraction diagnostics."
                        icon={<ShieldAlert size={19} />}
                      />
                    </div>
                  </section>

                  {/* ARTICLE TYPE SUMMARY */}

                  <section className="rounded-xl border border-slate-200 p-4">
                    <SectionHeader
                      title="Article classification"
                    />

                    <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
                      {[
                        [
                          'Articles',
                          articleCounts.article,
                        ],
                        [
                          'Blog postings',
                          articleCounts.blog,
                        ],
                        [
                          'News articles',
                          articleCounts.news,
                        ],
                      ].map(([label, value]) => (
                        <div
                          key={String(label)}
                          className="rounded-lg bg-slate-50 p-4"
                        >
                          <p className="text-[10px] font-semibold text-slate-500">
                            {label}
                          </p>

                          <p className="mt-2 text-2xl font-semibold text-slate-900">
                            {formatNumber(
                              value as number,
                            )}
                          </p>
                        </div>
                      ))}
                    </div>
                  </section>

                  {/* METADATA COVERAGE */}

                  <section className="rounded-xl border border-slate-200 p-4">
                    <SectionHeader
                      title="Publication metadata coverage"
                      description="Coverage is calculated from article entities returned by the selected source."
                    />

                    <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
                      {[
                        [
                          'Publication dates',
                          articleCounts.publishedDates,
                        ],
                        [
                          'Modified dates',
                          articleCounts.modifiedDates,
                        ],
                        [
                          'Authors',
                          articleCounts.authors,
                        ],
                        [
                          'Publishers',
                          articleCounts.publishers,
                        ],
                      ].map(([label, value]) => (
                        <div
                          key={String(label)}
                          className="rounded-lg border border-slate-200 p-3"
                        >
                          <p className="text-[10px] text-slate-500">
                            {label}
                          </p>

                          <p className="mt-2 text-xl font-semibold text-slate-900">
                            {formatNumber(
                              value as number,
                            )}
                          </p>
                        </div>
                      ))}
                    </div>
                  </section>

                  {/* DETAIL TABS */}

                  <section className="overflow-hidden rounded-xl border border-slate-200">
                    <header className="border-b border-slate-200 p-4">
                      <h3 className="text-sm font-semibold text-slate-900">
                        Publishing evidence inspector
                      </h3>

                      <div className="mt-4 flex gap-2 overflow-x-auto pb-1">
                        {([
                          ['overview', 'Overview'],
                          ['metadata', 'Metadata'],
                          ['structured-data', 'Structured data'],
                          ['content', 'Content'],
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
                              title="Detected article entities"
                            />

                            {activeArticles.length === 0 ? (
                              <EmptyState
                                title="No article entities detected"
                                description="No supported Article, NewsArticle or BlogPosting structured-data entities were returned by this extraction source. This does not prove the page is not editorial content."
                                icon={<BookOpen size={22} />}
                              />
                            ) : (
                              <div className="space-y-3">
                                {activeArticles.map(
                                  (article, index) => (
                                    <ArticleCard
                                      key={
                                        article.entity.entity_id ??
                                        `${article.type}-${index}`
                                      }
                                      observation={article}
                                    />
                                  ),
                                )}
                              </div>
                            )}
                          </section>

                          <section>
                            <SectionHeader
                              title="Structured-data formats"
                              description="Markup block counts returned by the structured-data extractor."
                            />

                            <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
                              {[
                                'jsonld',
                                'microdata',
                                'rdfa',
                              ].map((format) => {
                                const count =
                                  schemaBlocks.filter(
                                    (block) =>
                                      block.format?.toLowerCase() ===
                                      format,
                                  ).length;

                                return (
                                  <div
                                    key={format}
                                    className="rounded-lg border border-slate-200 p-4"
                                  >
                                    <p className="text-[10px] font-semibold uppercase text-slate-500">
                                      {format}
                                    </p>

                                    <p className="mt-2 text-2xl font-semibold text-slate-900">
                                      {formatNumber(count)}
                                    </p>
                                  </div>
                                );
                              })}
                            </div>
                          </section>
                        </>
                      )}

                      {/* METADATA TAB */}

                      {activeTab === 'metadata' && (
                        <section>
                          <SectionHeader
                            title="Publication metadata"
                            description="Metadata values are displayed only when present in the canonical profile or structured-data observations."
                          />

                          {(() => {
                            const publishedDates = getUniqueValues([
                              ...activeArticles
                                .map((item) => item.datePublished)
                                .filter((item): item is string => Boolean(item)),
                              ...getPageMetadata(
                                profile,
                                [
                                  'datePublished',
                                  'article:published_time',
                                  'publish_date',
                                  'publication_date',
                                ],
                              ),
                            ]);

                            const modifiedDates = getUniqueValues([
                              ...activeArticles
                                .map((item) => item.dateModified)
                                .filter((item): item is string => Boolean(item)),
                              ...getPageMetadata(
                                profile,
                                [
                                  'dateModified',
                                  'article:modified_time',
                                  'modified_time',
                                  'last_modified',
                                ],
                              ),
                            ]);

                            const authors = getUniqueValues([
                              ...activeArticles
                                .map((item) => item.author)
                                .filter((item): item is string => Boolean(item)),
                              ...getPageMetadata(
                                profile,
                                [
                                  'author',
                                  'article:author',
                                  'author_name',
                                ],
                              ),
                            ]);

                            const publishers = getUniqueValues([
                              ...activeArticles
                                .map((item) => item.publisher)
                                .filter((item): item is string => Boolean(item)),
                              ...getPageMetadata(
                                profile,
                                [
                                  'publisher',
                                ],
                              ),
                            ]);

                            const headlines = getUniqueValues([
                              ...activeArticles
                                .map((item) => item.headline)
                                .filter((item): item is string => Boolean(item)),
                              ...getPageMetadata(
                                profile,
                                [
                                  'headline',
                                  'og:title',
                                ],
                              ),
                              ...(profile.title
                                ? [profile.title]
                                : []),
                            ]);

                            const descriptions = getUniqueValues([
                              ...activeArticles
                                .map((item) => item.description)
                                .filter((item): item is string => Boolean(item)),
                              ...getPageMetadata(
                                profile,
                                [
                                  'description',
                                  'og:description',
                                ],
                              ),
                              ...(profile.meta_description
                                ? [profile.meta_description]
                                : []),
                            ]);

                            return (
                              <div className="space-y-4">
                                {[
                                  [
                                    'Headline / title',
                                    headlines,
                                  ],
                                  [
                                    'Publication date',
                                    publishedDates,
                                  ],
                                  [
                                    'Last modified date',
                                    modifiedDates,
                                  ],
                                  [
                                    'Author',
                                    authors,
                                  ],
                                  [
                                    'Publisher',
                                    publishers,
                                  ],
                                  [
                                    'Description',
                                    descriptions,
                                  ],
                                ].map(([label, values]) => (
                                  <div
                                    key={String(label)}
                                    className="rounded-xl border border-slate-200 p-4"
                                  >
                                    <p className="text-xs font-semibold text-slate-700">
                                      {label}
                                    </p>

                                    {(values as string[]).length === 0 ? (
                                      <p className="mt-2 text-[11px] text-slate-400">
                                        No value recorded.
                                      </p>
                                    ) : (
                                      <div className="mt-3 space-y-2">
                                        {(values as string[]).map(
                                          (value, index) => (
                                            <p
                                              key={`${value}-${index}`}
                                              className="break-words text-xs leading-5 text-slate-600"
                                            >
                                              {label === 'Publication date' ||
                                              label === 'Last modified date'
                                                ? formatDateOnly(value)
                                                : value}
                                            </p>
                                          ),
                                        )}
                                      </div>
                                    )}
                                  </div>
                                ))}
                              </div>
                            );
                          })()}
                        </section>
                      )}

                      {/* STRUCTURED DATA TAB */}

                      {activeTab === 'structured-data' && (
                        <section>
                          <SectionHeader
                            title="Structured-data entities"
                            description="Inspect Article, BlogPosting and other schema entities extracted from this page."
                          />

                          <div className="mb-4 flex flex-col gap-3 sm:flex-row">
                            <div className="relative flex-1">
                              <Search
                                size={14}
                                className="absolute left-3 top-1/2 -translate-y-1/2 text-slate-400"
                              />

                              <input
                                type="search"
                                value={schemaSearch}
                                onChange={(event) =>
                                  setSchemaSearch(
                                    event.target.value,
                                  )
                                }
                                placeholder="Search article metadata..."
                                className="h-9 w-full rounded-lg border border-slate-200 pl-9 pr-3 text-xs outline-none focus:border-blue-400"
                              />
                            </div>

                            <span className="flex h-9 items-center rounded-lg border border-slate-200 px-3 text-[10px] text-slate-500">
                              {filteredArticles.length}
                              {' '}of {activeArticles.length}
                            </span>
                          </div>

                          {filteredArticles.length === 0 ? (
                            <EmptyState
                              title="No matching article entities"
                              description={
                                activeArticles.length === 0
                                  ? 'The selected source contains no supported article structured-data entities.'
                                  : 'Try another search term.'
                              }
                            />
                          ) : (
                            <div className="space-y-3">
                              {filteredArticles.map(
                                (article, index) => (
                                  <ArticleCard
                                    key={
                                      article.entity.entity_id ??
                                      `${article.type}-${index}`
                                    }
                                    observation={article}
                                  />
                                ),
                              )}
                            </div>
                          )}

                          <div className="mt-6">
                            <SectionHeader
                              title="All schema entity types"
                            />

                            {schemaEntities.length === 0 ? (
                              <EmptyState
                                title="No schema entities"
                                description="No structured-data entity records were returned."
                              />
                            ) : (
                              <div className="overflow-x-auto rounded-lg border border-slate-200">
                                <table className="w-full min-w-[600px] text-left">
                                  <thead className="bg-slate-50">
                                    <tr>
                                      {[
                                        'Entity',
                                        'Schema types',
                                        'Format',
                                        'Source',
                                      ].map((heading) => (
                                        <th
                                          key={heading}
                                          className="px-4 py-3 text-[10px] font-semibold uppercase text-slate-500"
                                        >
                                          {heading}
                                        </th>
                                      ))}
                                    </tr>
                                  </thead>

                                  <tbody className="divide-y divide-slate-100">
                                    {schemaEntities.map(
                                      (entity, index) => (
                                        <tr
                                          key={
                                            entity.entity_id ??
                                            index
                                          }
                                        >
                                          <td className="px-4 py-3 text-xs text-slate-700">
                                            {entity.entity_name ??
                                              entity.entity_id ??
                                              'Unnamed entity'}
                                          </td>

                                          <td className="px-4 py-3">
                                            <div className="flex flex-wrap gap-1">
                                              {getArray<string>(
                                                entity.schema_types,
                                              ).map((type) => (
                                                <span
                                                  key={type}
                                                  className="rounded bg-blue-50 px-2 py-1 text-[10px] text-blue-700"
                                                >
                                                  {getSchemaTypeName(type)}
                                                </span>
                                              ))}
                                            </div>
                                          </td>

                                          <td className="px-4 py-3 text-[10px] text-slate-600">
                                            {formatLabel(entity.format)}
                                          </td>

                                          <td className="px-4 py-3 text-[10px] text-slate-600">
                                            {formatLabel(entity.source)}
                                          </td>
                                        </tr>
                                      ),
                                    )}
                                  </tbody>
                                </table>
                              </div>
                            )}
                          </div>

                          <div className="mt-6">
                            <SectionHeader
                              title="Structured-data properties"
                            />

                            {schemaProperties.length === 0 ? (
                              <EmptyState
                                title="No schema properties"
                                description="The selected extraction source returned no property records."
                              />
                            ) : (
                              <div className="overflow-x-auto rounded-lg border border-slate-200">
                                <table className="w-full min-w-[650px] text-left">
                                  <thead className="bg-slate-50">
                                    <tr>
                                      {[
                                        'Property',
                                        'Path',
                                        'Value',
                                        'Format',
                                      ].map((heading) => (
                                        <th
                                          key={heading}
                                          className="px-4 py-3 text-[10px] font-semibold uppercase text-slate-500"
                                        >
                                          {heading}
                                        </th>
                                      ))}
                                    </tr>
                                  </thead>

                                  <tbody className="divide-y divide-slate-100">
                                    {schemaProperties.map(
                                      (property, index) => (
                                        <tr
                                          key={
                                            property.property_id ??
                                            index
                                          }
                                        >
                                          <td className="px-4 py-3 text-xs font-semibold text-slate-700">
                                            {property.property_name ??
                                              'Unknown'}
                                          </td>

                                          <td className="max-w-56 break-all px-4 py-3 text-[10px] text-slate-500">
                                            {property.property_path ??
                                              'Unavailable'}
                                          </td>

                                          <td className="max-w-72 break-words px-4 py-3 text-[10px] text-slate-600">
                                            {getText(
                                              property.normalized_value,
                                            ) ??
                                              getText(
                                                property.raw_value,
                                              ) ??
                                              safeJson(
                                                property.raw_value,
                                              )}
                                          </td>

                                          <td className="px-4 py-3 text-[10px] text-slate-500">
                                            {formatLabel(property.format)}
                                          </td>
                                        </tr>
                                      ),
                                    )}
                                  </tbody>
                                </table>
                              </div>
                            )}
                          </div>
                        </section>
                      )}

                      {/* CONTENT TAB */}

                      {activeTab === 'content' && (
                        <section>
                          <SectionHeader
                            title="Extracted editorial content"
                            description="Inspect content extraction metrics and text observations without assuming that all main content is editorial."
                          />

                          {!activeContent ? (
                            <EmptyState
                              title="Content extraction unavailable"
                              description="The selected source does not contain a recognized content extraction result."
                              icon={<FileText size={22} />}
                            />
                          ) : (
                            <div className="space-y-5">
                              <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 xl:grid-cols-4">
                                {[
                                  [
                                    'Visible words',
                                    activeContent.source?.visible_statistics?.word_count,
                                  ],
                                  [
                                    'Main content words',
                                    activeContent.source?.main_content_statistics?.word_count,
                                  ],
                                  [
                                    'Visible paragraphs',
                                    activeContent.source?.visible_statistics?.paragraph_count,
                                  ],
                                  [
                                    'Extraction confidence',
                                    activeContent.source?.extraction_confidence,
                                  ],
                                ].map(([label, value]) => (
                                  <div
                                    key={String(label)}
                                    className="rounded-lg border border-slate-200 p-4"
                                  >
                                    <p className="text-[10px] text-slate-500">
                                      {label}
                                    </p>

                                    <p className="mt-2 text-xl font-semibold text-slate-900">
                                      {typeof value === 'number'
                                        ? label === 'Extraction confidence'
                                          ? `${(value * 100).toFixed(1)}%`
                                          : formatNumber(value)
                                        : 'Unavailable'}
                                    </p>
                                  </div>
                                ))}
                              </div>

                              <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                                <DataValue
                                  label="Extraction method"
                                  value={activeContent.source?.extraction_method}
                                />

                                <DataValue
                                  label="Main content DOM path"
                                  value={activeContent.source?.extraction_dom_path}
                                />

                                <DataValue
                                  label="HTML available"
                                  value={
                                    activeContent.source?.html_available === true
                                      ? 'Yes'
                                      : activeContent.source?.html_available === false
                                        ? 'No'
                                        : null
                                  }
                                />

                                <DataValue
                                  label="Extraction status"
                                  value={activeContent.extraction_status}
                                />
                              </div>

                              <section>
                                <SectionHeader
                                  title="Language observations"
                                />

                                <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                                  <DataValue
                                    label="Declared language"
                                    value={
                                      activeContent.source?.language?.declared_language
                                    }
                                  />

                                  <DataValue
                                    label="Detected language"
                                    value={
                                      activeContent.source?.language?.detected_language
                                    }
                                  />

                                  <DataValue
                                    label="Detection method"
                                    value={
                                      activeContent.source?.language?.detection_method
                                    }
                                  />

                                  <DataValue
                                    label="Language matches declaration"
                                    value={
                                      activeContent.source?.language?.language_matches_declaration === null ||
                                      activeContent.source?.language?.language_matches_declaration === undefined
                                        ? null
                                        : activeContent.source.language.language_matches_declaration
                                          ? 'Yes'
                                          : 'No'
                                    }
                                  />
                                </div>
                              </section>

                              <section>
                                <SectionHeader
                                  title="Main content preview"
                                />

                                {activeContent.source?.main_content_text ? (
                                  <pre className="max-h-96 overflow-auto whitespace-pre-wrap break-words rounded-lg bg-slate-950 p-4 text-[10px] leading-5 text-slate-100">
                                    {activeContent.source.main_content_text.slice(
                                      0,
                                      12000,
                                    )}
                                  </pre>
                                ) : (
                                  <EmptyState
                                    title="Main content text unavailable"
                                    description="The content extractor did not return a main content text snapshot."
                                  />
                                )}
                              </section>

                              <section>
                                <SectionHeader
                                  title="Content text blocks"
                                />

                                {getArray<Record<string, unknown>>(
                                  activeContent.source?.text_blocks,
                                ).length === 0 ? (
                                  <EmptyState
                                    title="No text blocks available"
                                    description="No block-level content observations were returned."
                                  />
                                ) : (
                                  <div className="space-y-2">
                                    {getArray<Record<string, unknown>>(
                                      activeContent.source?.text_blocks,
                                    )
                                      .slice(0, 30)
                                      .map((block, index) => (
                                        <div
                                          key={String(
                                            block.occurrence ??
                                            index,
                                          )}
                                          className="rounded-lg border border-slate-200 p-3"
                                        >
                                          <div className="flex flex-wrap items-center gap-2">
                                            <span className="rounded bg-slate-100 px-2 py-1 text-[10px] font-semibold text-slate-600">
                                              {formatLabel(block.tag_name)}
                                            </span>

                                            <span className="text-[10px] text-slate-400">
                                              {formatLabel(block.region)}
                                            </span>

                                            <span className="text-[10px] text-slate-400">
                                              {formatNumber(
                                                getNumber(block.word_count),
                                              )} words
                                            </span>
                                          </div>

                                          <p className="mt-2 line-clamp-4 break-words text-[11px] leading-5 text-slate-600">
                                            {getText(block.normalized_text) ??
                                              getText(block.text) ??
                                              'Text unavailable'}
                                          </p>
                                        </div>
                                      ))}
                                  </div>
                                )}
                              </section>
                            </div>
                          )}
                        </section>
                      )}

                      {/* DIAGNOSTICS TAB */}

                      {activeTab === 'diagnostics' && (
                        <section>
                          <SectionHeader
                            title="Publishing extraction diagnostics"
                            description="Structured-data and content extraction observations."
                          />

                          {allDiagnostics.length === 0 ? (
                            <EmptyState
                              title="No diagnostics returned"
                              description="The selected extraction sources did not return diagnostic records. This does not independently establish that publication metadata is complete."
                            />
                          ) : (
                            <div className="space-y-3">
                              {allDiagnostics.map(
                                (diagnostic, index) => (
                                  <DiagnosticCard
                                    key={`${diagnostic.category ?? 'diagnostic'}-${index}`}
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
                              title="Structured-data extraction result"
                            />

                            {activeSchema ? (
                              <pre className="max-h-[600px] overflow-auto whitespace-pre-wrap break-all rounded-lg bg-slate-950 p-4 font-mono text-[10px] leading-5 text-slate-100">
                                {safeJson(activeSchema)}
                              </pre>
                            ) : (
                              <EmptyState
                                title="Schema extraction unavailable"
                                description="No structured-data result is available for this source."
                              />
                            )}
                          </section>

                          <section>
                            <SectionHeader
                              title="Content extraction result"
                            />

                            {activeContent ? (
                              <pre className="max-h-[600px] overflow-auto whitespace-pre-wrap break-all rounded-lg bg-slate-950 p-4 font-mono text-[10px] leading-5 text-slate-100">
                                {safeJson(activeContent)}
                              </pre>
                            ) : (
                              <EmptyState
                                title="Content extraction unavailable"
                                description="No content extraction result is available for this source."
                              />
                            )}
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

                  {/* EXTRACTION STATUSES */}

                  {profile.extraction_statuses &&
                    profile.extraction_statuses.length > 0 && (
                      <section>
                        <SectionHeader
                          title="Page extraction statuses"
                          description="Canonical extractor execution records."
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

                  {/* PAGE PROFILE DIAGNOSTICS */}

                  {profile.diagnostics &&
                    profile.diagnostics.length > 0 && (
                      <section>
                        <SectionHeader
                          title="Page-level diagnostics"
                        />

                        <div className="space-y-2">
                          {profile.diagnostics.map(
                            (diagnostic, index) => (
                              <div
                                key={index}
                                className="rounded-lg border border-slate-200 p-3"
                              >
                                <div className="flex flex-wrap items-center justify-between gap-2">
                                  <p className="text-xs font-semibold text-slate-700">
                                    {formatLabel(
                                      diagnostic.category ??
                                      diagnostic.code,
                                    )}
                                  </p>

                                  <SeverityBadge
                                    value={diagnostic.severity}
                                  />
                                </div>

                                <p className="mt-2 text-[11px] leading-5 text-slate-500">
                                  {getText(
                                    diagnostic.message,
                                  ) ??
                                    'No diagnostic message supplied.'}
                                </p>
                              </div>
                            ),
                          )}
                        </div>
                      </section>
                    )}
                </div>
              )}
            </section>
          )}

          {/* PUBLISHING SCOPE NOTICE */}

          <section className="rounded-xl border border-amber-200 bg-amber-50/60 p-4">
            <div className="flex items-start gap-3">
              <AlertTriangle
                size={17}
                className="mt-0.5 shrink-0 text-amber-700"
              />

              <div>
                <h3 className="text-xs font-semibold text-amber-900">
                  Publishing analysis integration
                </h3>

                <p className="mt-1 text-[11px] leading-5 text-amber-800">
                  The current backend provides
                  structured-data extraction and
                  content observations. It does not
                  provide a dedicated publishing
                  analysis service or a publishing
                  issue endpoint. Audit-wide
                  publication metadata coverage,
                  article classification and
                  publication recommendations
                  therefore require a separate
                  analysis and reporting integration.
                </p>
              </div>
            </div>
          </section>
        </>
      )}

      {/* FOOTER */}

      <footer className="flex flex-wrap items-center justify-between gap-3 border-t border-slate-200 pt-4">
        <div className="flex items-center gap-2 text-[10px] text-slate-400">
          <Newspaper size={13} />

          Publishing · Articles · Publication metadata
        </div>

        <span className="text-[10px] text-slate-400">
          SEO Auditor · Publishing
        </span>
      </footer>
    </main>
  );
}

export default PublishingPage;
