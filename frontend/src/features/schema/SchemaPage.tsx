
/**
 * SEO Auditor - Structured Data / Schema Dashboard
 *
 * File:
 * frontend/src/features/schema/SchemaPage.tsx
 *
 * Phase 9 - Dashboard feature implementation.
 *
 * Existing backend integration:
 * - GET /api/audits
 * - GET /api/audits/{audit_id}/pages
 * - GET /api/audits/{audit_id}/pages/{page_id}/profile
 *
 * Existing extractor:
 * - extraction/schema.py
 *
 * Supported extraction formats:
 * - JSON-LD
 * - Microdata
 * - RDFa
 *
 * Important:
 * Structured-data records are persisted separately by the
 * existing DataManager. This frontend uses the existing
 * canonical page-profile endpoint and its extraction_results.
 *
 * A dedicated structured-data query endpoint is not present
 * in the supplied backend archive.
 *
 * This page does not claim authoritative Schema.org validation
 * or Google rich-result eligibility.
 */

import {
  useMemo,
  useState,
  type ReactNode,
  type FormEvent,
} from 'react';

import {
  useQuery,
} from '@tanstack/react-query';

import {
  auditApi,
  pageApi,
} from '../../lib/api-client';

import {
  AlertCircle,
  AlertTriangle,
  ArrowDown,
  Braces,
  CheckCircle2,
  ChevronLeft,
  ChevronRight,
  Code2,
  ExternalLink,
  FileCode2,
  FileSearch,
  Filter,
  Globe,
  Info,
  Loader2,
  RefreshCw,
  Search,
  ShieldAlert,
  Tags,
  XCircle,
} from 'lucide-react';

// ============================================================
// CONSTANTS
// ============================================================

const QUERY_KEY = ['schema-dashboard'] as const;

const PAGE_SIZE_OPTIONS = [
  25,
  50,
  100,
] as const;

const DEFAULT_PAGE_SIZE = 50;

// ============================================================
// TYPES
// ============================================================

type AuditRecord = {
  audit_id: string;
  target?: string | null;
  normalized_site?: string | null;
  status?: string | null;
  created_at?: string | null;
};

type PaginatedResponse<T> = {
  items: T[];
  total: number;
  limit: number;
  offset: number;
  has_more: boolean;
};

type PageRecord = {
  page_id: string;
  audit_id?: string;
  requested_url?: string | null;
  normalized_url?: string | null;
  final_url?: string | null;
  title?: string | null;
  http_status?: number | null;
  page_type?: string | null;
  extraction_state?: string | null;
  fetched_at?: string | null;
  created_at?: string | null;
};

type SchemaBlock = {
  block_id?: string;
  page_id?: string | null;
  page_url?: string;
  source?: string;
  format?: string;
  occurrence_index?: number;
  raw_markup?: string;
  markup_hash?: string;
  parse_status?: string;
  content_type?: string | null;
  dom_path?: string | null;
  schema_types?: string[];
  entity_ids?: string[];
  entity_count?: number;
  property_count?: number;
  duplicate_of_block_id?: string | null;
  parser_name?: string;
  extraction_timestamp?: string;
  metadata?: Record<string, unknown>;
};

type SchemaEntity = {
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
};

type SchemaProperty = {
  property_id?: string;
  block_id?: string;
  entity_id?: string;
  page_id?: string | null;
  page_url?: string;
  source?: string;
  format?: string;
  property_index?: number;
  property_name?: string;
  property_path?: string;
  raw_value?: unknown;
  normalized_value?: string | null;
  value_type?: string;
  value_is_entity?: boolean;
  referenced_entity_id?: string | null;
  parent_property_path?: string | null;
  extraction_timestamp?: string;
};

type SchemaRelationship = {
  relationship_id?: string;
  block_id?: string;
  source_entity_id?: string;
  target_entity_id?: string;
  relationship_type?: string;
  property_path?: string;
  source?: string;
  page_url?: string;
};

type SchemaDiagnostic = {
  diagnostic_id?: string;
  category?: string;
  severity?: string;
  message?: string;
  page_id?: string | null;
  page_url?: string;
  block_id?: string | null;
  source?: string;
  format?: string | null;
  extraction_timestamp?: string;
  dom_path?: string | null;
  line_number?: number | null;
  column_number?: number | null;
  details?: Record<string, unknown>;
};

type SchemaExtractionResult = {
  page_id?: string | null;
  page_url?: string;
  extracted_at?: string;
  blocks?: SchemaBlock[];
  entities?: SchemaEntity[];
  properties?: SchemaProperty[];
  relationships?: SchemaRelationship[];
  diagnostics?: SchemaDiagnostic[];
  summary?: Record<string, unknown>;
  source_html_available?: boolean;
  rendered_html_available?: boolean;
  extraction_status?: string;
};

type ExtractorStatus = {
  extractor?: string;
  source?: string;
  status?: string;
  state?: string;
  error_message?: string | null;
  message?: string | null;
};

type PageProfileResponse = {
  audit_id: string;
  page_id: string;
  profile: Record<string, unknown>;
};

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

function isRecord(
  value: unknown,
): value is Record<string, unknown> {
  return (
    value !== null &&
    typeof value === 'object' &&
    !Array.isArray(value)
  );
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

  return new Intl.NumberFormat().format(value);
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

function getAuditLabel(
  audit: AuditRecord,
): string {
  return (
    getText(audit.target) ??
    getText(audit.normalized_site) ??
    audit.audit_id
  );
}

function normalizeWebUrl(
  value: unknown,
): URL | null {
  const text = getText(value);

  if (!text) {
    return null;
  }

  try {
    const url = new URL(text);

    if (
      url.protocol !== 'http:' &&
      url.protocol !== 'https:'
    ) {
      return null;
    }

    return url;
  } catch {
    return null;
  }
}

function safeExternalUrl(
  value: string,
): string | null {
  return normalizeWebUrl(value)?.href ?? null;
}

function getSchemaTypeLabel(
  types: string[] | undefined,
): string {
  if (!types?.length) {
    return 'Untyped entity';
  }

  return types
    .map((type) => {
      const parts = type.split(/[\/#]/);
      return parts[parts.length - 1] || type;
    })
    .join(', ');
}

function getFormatLabel(
  format: unknown,
): string {
  const value = getText(format)?.toLowerCase();

  if (!value) {
    return 'Unknown format';
  }

  if (value === 'jsonld' || value === 'json-ld') {
    return 'JSON-LD';
  }

  if (value === 'microdata') {
    return 'Microdata';
  }

  if (value === 'rdfa') {
    return 'RDFa';
  }

  return formatLabel(value);
}

function getFormatClass(
  format: unknown,
): string {
  const value = getText(format)?.toLowerCase();

  if (value === 'jsonld' || value === 'json-ld') {
    return 'bg-blue-50 text-blue-700';
  }

  if (value === 'microdata') {
    return 'bg-purple-50 text-purple-700';
  }

  if (value === 'rdfa') {
    return 'bg-amber-50 text-amber-700';
  }

  return 'bg-slate-100 text-slate-600';
}

function getSeverityClass(
  severity: unknown,
): string {
  const value = getText(severity)?.toLowerCase();

  if (value === 'error' || value === 'critical') {
    return 'bg-red-50 text-red-700';
  }

  if (value === 'warning' || value === 'high') {
    return 'bg-amber-50 text-amber-700';
  }

  if (value === 'info' || value === 'low') {
    return 'bg-blue-50 text-blue-700';
  }

  return 'bg-slate-100 text-slate-600';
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

// ============================================================
// SCHEMA RESULT NORMALIZATION
// ============================================================

type SchemaSourceResult = {
  source: string;
  result: SchemaExtractionResult;
};

function getSchemaResults(
  profile: Record<string, unknown>,
): SchemaSourceResult[] {
  const candidates: SchemaSourceResult[] = [];

  const extractionResults =
    isRecord(profile.extraction_results)
      ? profile.extraction_results
      : {};

  const canonicalExtraction =
    isRecord(profile.canonical_extraction)
      ? profile.canonical_extraction
      : {};

  const canonicalResults =
    isRecord(canonicalExtraction.extraction_results)
      ? canonicalExtraction.extraction_results
      : {};

  const sources = [
    {
      name: 'source',
      data: extractionResults,
    },
    {
      name: 'canonical',
      data: canonicalResults,
    },
  ];

  for (const source of sources) {
    for (const sourceName of [
      'source',
      'rendered',
    ]) {
      const sourceData =
        source.data[sourceName];

      if (!isRecord(sourceData)) {
        continue;
      }

      const schemaResult =
        sourceData.schema;

      if (!isRecord(schemaResult)) {
        continue;
      }

      const alreadyAdded = candidates.some(
        (candidate) =>
          candidate.result === schemaResult,
      );

      if (!alreadyAdded) {
        candidates.push({
          source: sourceName,
          result: schemaResult as SchemaExtractionResult,
        });
      }
    }

    // Compatibility with a direct schema extraction
    // result instead of a source/rendered wrapper.
    const directSchema = source.data.schema;

    if (
      isRecord(directSchema) &&
      (
        Array.isArray(directSchema.blocks) ||
        Array.isArray(directSchema.entities)
      )
    ) {
      const alreadyAdded = candidates.some(
        (candidate) =>
          candidate.result === directSchema,
      );

      if (!alreadyAdded) {
        candidates.push({
          source: 'unknown',
          result: directSchema as SchemaExtractionResult,
        });
      }
    }
  }

  return candidates;
}

function getExtractorStatuses(
  profile: Record<string, unknown>,
): ExtractorStatus[] {
  const canonical =
    isRecord(profile.canonical_extraction)
      ? profile.canonical_extraction
      : {};

  return getArray<ExtractorStatus>(
    profile.extractor_statuses ??
    canonical.extractor_statuses,
  ).filter(
    (item) =>
      getText(item.extractor)?.toLowerCase() ===
      'schema',
  );
}

function getProfileDiagnostics(
  profile: Record<string, unknown>,
): SchemaDiagnostic[] {
  const extractionResults =
    isRecord(profile.extraction_results)
      ? profile.extraction_results
      : {};

  const results: SchemaDiagnostic[] = [];

  for (const sourceName of [
    'source',
    'rendered',
  ]) {
    const source =
      extractionResults[sourceName];

    if (!isRecord(source)) {
      continue;
    }

    const schema = source.schema;

    if (!isRecord(schema)) {
      continue;
    }

    results.push(
      ...getArray<SchemaDiagnostic>(
        schema.diagnostics,
      ),
    );
  }

  return results;
}

function getProfileSchemaState(
  profile: Record<string, unknown>,
): string {
  const results = getSchemaResults(profile);

  if (results.length > 0) {
    return 'available';
  }

  const statuses =
    getExtractorStatuses(profile);

  if (statuses.length > 0) {
    const statusText = statuses
      .map((item) =>
        `${item.status ?? ''} ${item.state ?? ''}`
          .toLowerCase(),
      )
      .join(' ');

    if (
      statusText.includes('error') ||
      statusText.includes('failed')
    ) {
      return 'failed';
    }

    if (
      statusText.includes('complete') ||
      statusText.includes('success')
    ) {
      return 'completed_without_result';
    }

    return 'reported';
  }

  return 'unavailable';
}

function mergeSchemaResults(
  results: SchemaSourceResult[],
) {
  const blocks: SchemaBlock[] = [];
  const entities: SchemaEntity[] = [];
  const properties: SchemaProperty[] = [];
  const relationships: SchemaRelationship[] = [];
  const diagnostics: SchemaDiagnostic[] = [];

  for (const entry of results) {
    const result = entry.result;

    blocks.push(
      ...getArray<SchemaBlock>(result.blocks),
    );

    entities.push(
      ...getArray<SchemaEntity>(result.entities),
    );

    properties.push(
      ...getArray<SchemaProperty>(result.properties),
    );

    relationships.push(
      ...getArray<SchemaRelationship>(
        result.relationships,
      ),
    );

    diagnostics.push(
      ...getArray<SchemaDiagnostic>(
        result.diagnostics,
      ),
    );
  }

  return {
    blocks,
    entities,
    properties,
    relationships,
    diagnostics,
  };
}

// ============================================================
// REUSABLE UI COMPONENTS
// ============================================================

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

        <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-blue-50 text-blue-600">
          {icon}
        </div>
      </div>

      <p className="mt-3 text-[11px] leading-5 text-slate-500">
        {description}
      </p>
    </div>
  );
}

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

function StatusBadge({
  value,
}: {
  value: unknown;
}) {
  const text = formatLabel(value);

  return (
    <span
      className={[
        'inline-flex rounded-full px-2.5 py-1',
        'text-[10px] font-semibold',
        getSeverityClass(value),
      ].join(' ')}
    >
      {text}
    </span>
  );
}

function FormatBadge({
  value,
}: {
  value: unknown;
}) {
  return (
    <span
      className={[
        'inline-flex rounded-full px-2.5 py-1',
        'text-[10px] font-semibold',
        getFormatClass(value),
      ].join(' ')}
    >
      {getFormatLabel(value)}
    </span>
  );
}

function LoadingState({
  message = 'Loading schema information...',
}: {
  message?: string;
}) {
  return (
    <div
      role="status"
      className="flex min-h-44 items-center justify-center gap-2 text-xs text-slate-500"
    >
      <Loader2
        size={18}
        className="animate-spin"
      />

      {message}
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
    <div className="flex min-h-44 flex-col items-center justify-center px-6 py-10 text-center">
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
            Unable to retrieve schema information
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

function SafeExternalLink({
  value,
}: {
  value: string;
}) {
  const href = safeExternalUrl(value);

  if (!href) {
    return (
      <span className="break-all text-xs text-slate-500">
        {value}
      </span>
    );
  }

  return (
    <a
      href={href}
      target="_blank"
      rel="noopener noreferrer"
      title={value}
      className="break-all text-xs text-blue-700 hover:underline"
    >
      {value}
    </a>
  );
}

// ============================================================
// SCHEMA ENTITY INSPECTOR
// ============================================================

function EntityInspector({
  entity,
  properties,
  onClose,
}: {
  entity: SchemaEntity;
  properties: SchemaProperty[];
  onClose: () => void;
}) {
  const entityProperties = properties.filter(
    (property) =>
      property.entity_id === entity.entity_id,
  );

  return (
    <section className="overflow-hidden rounded-xl border border-slate-200 bg-white shadow-sm">
      <header className="flex items-start justify-between gap-3 border-b border-slate-200 p-5">
        <div className="min-w-0">
          <p className="text-[10px] font-semibold uppercase tracking-wide text-blue-600">
            Structured-data entity
          </p>

          <h2 className="mt-2 break-words text-sm font-semibold text-slate-900">
            {getText(entity.entity_name) ??
              getSchemaTypeLabel(entity.schema_types)}
          </h2>

          <p className="mt-1 break-all text-[10px] text-slate-500">
            {entity.entity_id ?? 'Entity ID unavailable'}
          </p>
        </div>

        <button
          type="button"
          aria-label="Close entity inspector"
          onClick={onClose}
          className="flex h-8 w-8 shrink-0 items-center justify-center rounded-md border border-slate-200 text-slate-500 hover:bg-slate-50"
        >
          <XCircle size={16} />
        </button>
      </header>

      <div className="space-y-5 p-5">
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
          <div className="rounded-lg bg-slate-50 p-3">
            <p className="text-[10px] text-slate-500">
              Entity type
            </p>

            <p className="mt-2 break-words text-xs font-semibold text-slate-800">
              {getSchemaTypeLabel(entity.schema_types)}
            </p>
          </div>

          <div className="rounded-lg bg-slate-50 p-3">
            <p className="text-[10px] text-slate-500">
              Properties
            </p>

            <p className="mt-2 text-lg font-semibold text-slate-900">
              {formatNumber(entityProperties.length)}
            </p>
          </div>

          <div className="rounded-lg bg-slate-50 p-3">
            <p className="text-[10px] text-slate-500">
              Format
            </p>

            <div className="mt-2">
              <FormatBadge value={entity.format} />
            </div>
          </div>
        </div>

        <div>
          <SectionHeader
            title="Entity information"
          />

          <dl className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            {[
              ['Entity ID', entity.entity_id],
              ['Entity identifier', entity.entity_identifier],
              ['Block ID', entity.block_id],
              ['Parent entity', entity.parent_entity_id],
              ['Relationship', entity.relationship_type],
              ['Property path', entity.property_path],
              ['DOM path', entity.dom_path],
              [
                'Extracted at',
                formatDate(entity.extraction_timestamp),
              ],
            ].map(([label, value]) => (
              <div
                key={String(label)}
                className="rounded-lg bg-slate-50 p-3"
              >
                <dt className="text-[10px] text-slate-400">
                  {label}
                </dt>

                <dd className="mt-1 break-all text-xs font-medium text-slate-700">
                  {getText(value) ?? 'Unavailable'}
                </dd>
              </div>
            ))}
          </dl>
        </div>

        <div>
          <SectionHeader
            title="Extracted properties"
            description="Values preserved by the structured-data extractor."
          />

          {entityProperties.length === 0 ? (
            <EmptyState
              title="No property records available"
              description="This entity has no associated property records in the selected extraction result."
              icon={<Tags size={20} />}
            />
          ) : (
            <div className="overflow-x-auto rounded-lg border border-slate-200">
              <table className="w-full min-w-[650px] text-left">
                <thead className="bg-slate-50">
                  <tr>
                    {[
                      'Property',
                      'Value',
                      'Value type',
                      'Entity reference',
                    ].map((heading) => (
                      <th
                        key={heading}
                        className="px-3 py-3 text-[10px] font-semibold uppercase tracking-wide text-slate-500"
                      >
                        {heading}
                      </th>
                    ))}
                  </tr>
                </thead>

                <tbody className="divide-y divide-slate-100">
                  {entityProperties.map(
                    (property, index) => (
                      <tr
                        key={
                          property.property_id ??
                          `${property.property_path}-${index}`
                        }
                      >
                        <td className="px-3 py-3 text-xs font-medium text-slate-800">
                          {property.property_name ??
                            property.property_path ??
                            'Unknown'}
                        </td>

                        <td className="max-w-[300px] break-all px-3 py-3 text-xs text-slate-600">
                          {property.normalized_value ??
                            (
                              property.raw_value === null ||
                              property.raw_value === undefined
                                ? 'Unavailable'
                                : safeJson(property.raw_value)
                            )}
                        </td>

                        <td className="px-3 py-3 text-xs text-slate-600">
                          {formatLabel(property.value_type)}
                        </td>

                        <td className="max-w-[180px] break-all px-3 py-3 text-[10px] text-slate-500">
                          {property.referenced_entity_id ??
                            'None'}
                        </td>
                      </tr>
                    ),
                  )}
                </tbody>
              </table>
            </div>
          )}
        </div>

        <details className="rounded-lg border border-slate-200">
          <summary className="cursor-pointer px-4 py-3 text-xs font-semibold text-slate-700">
            View original normalized entity
          </summary>

          <pre className="max-h-[450px] overflow-auto whitespace-pre-wrap break-all border-t border-slate-200 bg-slate-950 p-4 font-mono text-[10px] leading-5 text-slate-100">
            {safeJson(
              entity.normalized_entity ??
              entity.raw_entity ??
              entity,
            )}
          </pre>
        </details>
      </div>
    </section>
  );
}

// ============================================================
// MARKUP BLOCK INSPECTOR
// ============================================================

function BlockInspector({
  block,
  onClose,
}: {
  block: SchemaBlock;
  onClose: () => void;
}) {
  return (
    <section className="overflow-hidden rounded-xl border border-slate-200 bg-white shadow-sm">
      <header className="flex items-start justify-between gap-3 border-b border-slate-200 p-5">
        <div className="min-w-0">
          <p className="text-[10px] font-semibold uppercase tracking-wide text-blue-600">
            Original structured-data markup
          </p>

          <h2 className="mt-2 text-sm font-semibold text-slate-900">
            Markup block inspection
          </h2>

          <p className="mt-1 break-all text-[10px] text-slate-500">
            {block.block_id ?? 'Block ID unavailable'}
          </p>
        </div>

        <button
          type="button"
          aria-label="Close markup inspector"
          onClick={onClose}
          className="flex h-8 w-8 shrink-0 items-center justify-center rounded-md border border-slate-200 text-slate-500 hover:bg-slate-50"
        >
          <XCircle size={16} />
        </button>
      </header>

      <div className="space-y-4 p-5">
        <div className="flex flex-wrap items-center gap-2">
          <FormatBadge value={block.format} />

          <StatusBadge value={block.parse_status} />

          <span className="rounded-full bg-slate-100 px-2.5 py-1 text-[10px] font-semibold text-slate-600">
            Occurrence {block.occurrence_index ?? 'Unknown'}
          </span>
        </div>

        <dl className="grid grid-cols-1 gap-3 sm:grid-cols-2">
          {[
            ['Content type', block.content_type],
            ['Parser', block.parser_name],
            ['DOM path', block.dom_path],
            ['Markup hash', block.markup_hash],
            [
              'Entity count',
              block.entity_count,
            ],
            [
              'Property count',
              block.property_count,
            ],
            [
              'Duplicate of',
              block.duplicate_of_block_id,
            ],
            [
              'Extracted at',
              formatDate(block.extraction_timestamp),
            ],
          ].map(([label, value]) => (
            <div
              key={String(label)}
              className="rounded-lg bg-slate-50 p-3"
            >
              <dt className="text-[10px] text-slate-400">
                {label}
              </dt>

              <dd className="mt-1 break-all text-xs font-medium text-slate-700">
                {value === null ||
                value === undefined ||
                value === ''
                  ? 'Unavailable'
                  : String(value)}
              </dd>
            </div>
          ))}
        </dl>

        <div>
          <p className="mb-2 text-xs font-semibold text-slate-800">
            Schema types
          </p>

          <div className="flex flex-wrap gap-2">
            {(block.schema_types ?? []).length === 0 ? (
              <span className="text-xs text-slate-500">
                No types recorded
              </span>
            ) : (
              block.schema_types!.map((type, index) => (
                <span
                  key={`${type}-${index}`}
                  className="rounded-md bg-blue-50 px-2.5 py-1 text-[10px] font-medium text-blue-700"
                >
                  {type}
                </span>
              ))
            )}
          </div>
        </div>

        <div>
          <SectionHeader
            title="Original markup"
            description="Raw markup preserved by the extractor. This is evidence, not a rewritten representation."
          />

          <pre className="max-h-[550px] overflow-auto whitespace-pre-wrap break-all rounded-lg border border-slate-200 bg-slate-950 p-4 font-mono text-[10px] leading-5 text-slate-100">
            {block.raw_markup ??
              'Original markup was not included in this response.'}
          </pre>
        </div>
      </div>
    </section>
  );
}

// ============================================================
// SCHEMA DIAGNOSTICS
// ============================================================

function DiagnosticsPanel({
  diagnostics,
}: {
  diagnostics: SchemaDiagnostic[];
}) {
  if (diagnostics.length === 0) {
    return (
      <EmptyState
        title="No schema diagnostics returned"
        description="The selected extraction response contains no schema diagnostics. This is not an independent claim of authoritative Schema.org validity."
        icon={<CheckCircle2 size={20} />}
      />
    );
  }

  return (
    <div className="space-y-3">
      {diagnostics.map((diagnostic, index) => (
        <article
          key={
            diagnostic.diagnostic_id ??
            `${diagnostic.category}-${index}`
          }
          className="rounded-lg border border-slate-200 p-4"
        >
          <div className="flex flex-wrap items-center justify-between gap-2">
            <p className="text-xs font-semibold text-slate-800">
              {formatLabel(diagnostic.category)}
            </p>

            <StatusBadge value={diagnostic.severity} />
          </div>

          <p className="mt-2 text-xs leading-5 text-slate-600">
            {diagnostic.message ??
              'No diagnostic message supplied.'}
          </p>

          <div className="mt-3 flex flex-wrap gap-x-4 gap-y-2 text-[10px] text-slate-400">
            <span>
              Source: {formatLabel(diagnostic.source)}
            </span>

            <span>
              Format: {getFormatLabel(diagnostic.format)}
            </span>

            {diagnostic.line_number !== null &&
              diagnostic.line_number !== undefined && (
                <span>
                  Line: {diagnostic.line_number}
                </span>
              )}

            {diagnostic.column_number !== null &&
              diagnostic.column_number !== undefined && (
                <span>
                  Column: {diagnostic.column_number}
                </span>
              )}
          </div>

          {diagnostic.details &&
            Object.keys(diagnostic.details).length > 0 && (
              <details className="mt-3">
                <summary className="cursor-pointer text-[10px] font-semibold text-blue-700">
                  View diagnostic details
                </summary>

                <pre className="mt-2 max-h-64 overflow-auto whitespace-pre-wrap break-all rounded-md bg-slate-50 p-3 text-[10px] text-slate-600">
                  {safeJson(diagnostic.details)}
                </pre>
              </details>
            )}
        </article>
      ))}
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
// MAIN PAGE
// ============================================================

export function SchemaPage() {
  // ----------------------------------------------------------
  // AUDIT SELECTION
  // ----------------------------------------------------------

  const [selectedAuditId, setSelectedAuditId] =
    useState('');

  // ----------------------------------------------------------
  // SEARCH
  // ----------------------------------------------------------

  const [search, setSearch] =
    useState('');

  const [appliedSearch, setAppliedSearch] =
    useState('');

  // ----------------------------------------------------------
  // PAGINATION
  // ----------------------------------------------------------

  const [limit, setLimit] =
    useState(DEFAULT_PAGE_SIZE);

  const [offset, setOffset] =
    useState(0);

  // ----------------------------------------------------------
  // SELECTED PAGE
  // ----------------------------------------------------------

  const [selectedPageId, setSelectedPageId] =
    useState<string | null>(null);

  // ----------------------------------------------------------
  // DETAIL TABS
  // ----------------------------------------------------------

  const [activeTab, setActiveTab] =
    useState<
      'overview' |
      'blocks' |
      'entities' |
      'properties' |
      'relationships' |
      'diagnostics'
    >('overview');

  const [selectedBlockId, setSelectedBlockId] =
    useState<string | null>(null);

  const [selectedEntityId, setSelectedEntityId] =
    useState<string | null>(null);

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
          include_archived: true,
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
  // PAGE LIST
  //
  // Server-side pagination is used.
  // We do not fetch the entire audit archive.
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
  // PAGE PROFILE
  //
  // The existing profile endpoint returns the canonical
  // page record and persisted extraction_results.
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
  // SCHEMA RESULTS
  // ----------------------------------------------------------

  const schemaResults = useMemo(
    () =>
      profile
        ? getSchemaResults(profile)
        : [],
    [profile],
  );

  const schemaData = useMemo(
    () =>
      mergeSchemaResults(schemaResults),
    [schemaResults],
  );

  const schemaState = useMemo(
    () =>
      profile
        ? getProfileSchemaState(profile)
        : 'unavailable',
    [profile],
  );

  const diagnostics = useMemo(
    () =>
      profile
        ? getProfileDiagnostics(profile)
        : [],
    [profile],
  );

  const selectedEntity =
    selectedEntityId
      ? schemaData.entities.find(
          (entity) =>
            entity.entity_id === selectedEntityId,
        ) ?? null
      : null;

  const selectedBlock =
    selectedBlockId
      ? schemaData.blocks.find(
          (block) =>
            block.block_id === selectedBlockId,
        ) ?? null
      : null;

  // ----------------------------------------------------------
  // CURRENT PAGE METRICS
  //
  // These are for the selected page only.
  // They are not presented as audit-wide totals.
  // ----------------------------------------------------------

  const metrics = {
    blocks: schemaData.blocks.length,
    entities: schemaData.entities.length,
    properties: schemaData.properties.length,
    relationships: schemaData.relationships.length,
    diagnostics: schemaData.diagnostics.length,
  };

  // ----------------------------------------------------------
  // EVENT HANDLERS
  // ----------------------------------------------------------

  function resetSelection() {
    setOffset(0);
    setSelectedPageId(null);
    setSelectedBlockId(null);
    setSelectedEntityId(null);
    setActiveTab('overview');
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
    setSelectedBlockId(null);
    setSelectedEntityId(null);
    setActiveTab('overview');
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

  function handleRefresh() {
    void auditsQuery.refetch();

    if (activeAuditId) {
      void pagesQuery.refetch();
    }

    if (selectedPageId) {
      void profileQuery.refetch();
    }
  }

  // ----------------------------------------------------------
  // INITIAL LOADING
  // ----------------------------------------------------------

  if (
    auditsQuery.isLoading &&
    !auditsQuery.data
  ) {
    return (
      <main className="mx-auto w-full max-w-[1600px] space-y-6 p-5 sm:p-6 lg:p-8">
        <div className="h-8 w-48 animate-pulse rounded bg-slate-200" />
        <div className="h-32 animate-pulse rounded-xl bg-slate-100" />
        <div className="h-56 animate-pulse rounded-xl bg-slate-100" />
      </main>
    );
  }

  // ----------------------------------------------------------
  // AUDIT LOADING ERROR
  // ----------------------------------------------------------

  if (
    auditsQuery.isError &&
    !auditsQuery.data
  ) {
    return (
      <main className="mx-auto w-full max-w-[1600px] space-y-5 p-5 sm:p-6 lg:p-8">
        <h1 className="text-2xl font-semibold text-slate-900">
          Schema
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

  // ----------------------------------------------------------
  // MAIN DASHBOARD
  // ----------------------------------------------------------

  return (
    <main className="mx-auto w-full max-w-[1600px] space-y-6 p-5 sm:p-6 lg:p-8">

      {/* PAGE HEADER */}

      <header className="flex flex-col justify-between gap-4 sm:flex-row sm:items-start">
        <div className="flex items-center gap-3">
          <div className="flex h-11 w-11 items-center justify-center rounded-xl bg-blue-50 text-blue-600">
            <Braces size={22} />
          </div>

          <div>
            <h1 className="text-2xl font-semibold tracking-tight text-slate-900">
              Structured Data
            </h1>

            <p className="mt-1 text-xs text-slate-500">
              Inspect JSON-LD, Microdata, RDFa, Schema.org
              entities, properties and extraction diagnostics.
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

      {/* AUDIT SELECTION */}

      <section className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
        <SectionHeader
          title="Selected audit"
          description="Choose the saved website audit whose structured-data extraction you want to inspect."
        />

        {audits.length === 0 ? (
          <EmptyState
            title="No saved audits available"
            description="Create an audit before inspecting structured-data extraction."
          />
        ) : (
          <>
            <label
              htmlFor="schema-audit-select"
              className="mb-2 block text-xs font-semibold text-slate-700"
            >
              Website audit
            </label>

            <select
              id="schema-audit-select"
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
                <div className="min-w-0">
                  <p className="text-[10px] font-medium uppercase tracking-wide text-slate-400">
                    Current website
                  </p>

                  <p className="mt-1 break-all text-xs font-semibold text-slate-700">
                    {getAuditLabel(selectedAudit)}
                  </p>
                </div>

                <span className="rounded-full bg-slate-100 px-2.5 py-1 text-[10px] font-medium text-slate-600">
                  {formatLabel(selectedAudit.status)}
                </span>
              </div>
            )}
          </>
        )}
      </section>

      {activeAuditId && (
        <>
          {/* API COVERAGE NOTICE */}

          <section className="rounded-xl border border-amber-200 bg-amber-50/60 p-4">
            <div className="flex items-start gap-3">
              <Info
                size={17}
                className="mt-0.5 shrink-0 text-amber-700"
              />

              <div>
                <h2 className="text-xs font-semibold text-amber-900">
                  Structured-data API coverage
                </h2>

                <p className="mt-1 text-[11px] leading-5 text-amber-800">
                  The existing backend persists structured-data
                  records in its structured_data dataset, but
                  the supplied API does not expose a dedicated
                  structured-data inventory endpoint. This
                  dashboard therefore reads schema extraction
                  results through individual page profiles.
                  Audit-wide schema totals and server-side
                  schema filtering require a dedicated backend
                  query endpoint.
                </p>
              </div>
            </div>
          </section>

          {/* PAGE SEARCH */}

          <section className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
            <div className="mb-4 flex items-center gap-2">
              <Filter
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

          {/* PAGE LIST */}

          <section className="overflow-hidden rounded-xl border border-slate-200 bg-white shadow-sm">
            <header className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-200 p-4">
              <div>
                <h2 className="text-sm font-semibold text-slate-900">
                  Audited pages
                </h2>

                <p className="mt-1 text-[10px] text-slate-500">
                  Select a page to inspect its persisted structured-data extraction.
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
                description="The selected audit did not return any pages matching this search."
              />
            ) : (
              <>
                <div className="overflow-x-auto">
                  <table className="w-full min-w-[850px] text-left">
                    <thead className="bg-slate-50">
                      <tr className="border-b border-slate-200">
                        {[
                          'Page URL',
                          'Title',
                          'HTTP status',
                          'Page type',
                          'Inspection',
                        ].map((heading) => (
                          <th
                            key={heading}
                            scope="col"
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
                            className={[
                              'align-top',
                              active
                                ? 'bg-blue-50/60'
                                : 'hover:bg-slate-50',
                            ].join(' ')}
                          >
                            <td className="max-w-[320px] px-4 py-3">
                              <div className="break-all text-xs text-slate-700">
                                {page.requested_url ??
                                  page.normalized_url ??
                                  'URL unavailable'}
                              </div>
                            </td>

                            <td className="max-w-[220px] px-4 py-3 text-xs text-slate-600">
                              {page.title ??
                                'No title recorded'}
                            </td>

                            <td className="px-4 py-3">
                              <span className="rounded-full bg-slate-100 px-2.5 py-1 text-[10px] font-semibold text-slate-700">
                                {page.http_status ??
                                  'Unknown'}
                              </span>
                            </td>

                            <td className="px-4 py-3 text-xs text-slate-600">
                              {formatLabel(page.page_type)}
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
                                  : 'Inspect schema'}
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
                    Selected page
                  </p>

                  <h2 className="mt-2 text-sm font-semibold text-slate-900">
                    Structured-data inspection
                  </h2>

                  <p className="mt-1 break-all text-[10px] text-slate-500">
                    {selectedPageId}
                  </p>
                </div>

                <button
                  type="button"
                  onClick={() => {
                    setSelectedPageId(null);
                    setSelectedBlockId(null);
                    setSelectedEntityId(null);
                  }}
                  className="flex h-8 w-8 shrink-0 items-center justify-center rounded-md border border-slate-200 text-slate-500 hover:bg-slate-50"
                  aria-label="Close selected page"
                >
                  <XCircle size={16} />
                </button>
              </header>

              {profileQuery.isLoading ? (
                <LoadingState message="Loading complete page profile and schema extraction..." />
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
                  description="The API did not return a canonical page profile."
                />
              ) : (
                <div className="space-y-5 p-5">

                  {/* EXTRACTION STATE */}

                  <div className="rounded-lg border border-slate-200 bg-slate-50 p-4">
                    <div className="flex flex-wrap items-center justify-between gap-3">
                      <div>
                        <p className="text-[10px] font-semibold uppercase tracking-wide text-slate-400">
                          Schema extraction state
                        </p>

                        <p className="mt-2 text-sm font-semibold text-slate-800">
                          {formatLabel(schemaState)}
                        </p>
                      </div>

                      {schemaState === 'available' ? (
                        <CheckCircle2
                          size={21}
                          className="text-green-600"
                        />
                      ) : schemaState === 'failed' ? (
                        <AlertTriangle
                          size={21}
                          className="text-red-600"
                        />
                      ) : (
                        <Info
                          size={21}
                          className="text-amber-600"
                        />
                      )}
                    </div>

                    {schemaState === 'unavailable' && (
                      <p className="mt-3 text-[11px] leading-5 text-slate-600">
                        No schema extraction result was found
                        in the returned page profile. This
                        does not prove that the page contains
                        no structured data.
                      </p>
                    )}

                    {schemaState === 'completed_without_result' && (
                      <p className="mt-3 text-[11px] leading-5 text-slate-600">
                        The extractor reported completion,
                        but no schema result payload was
                        returned in the page profile.
                      </p>
                    )}

                    {schemaState === 'failed' && (
                      <p className="mt-3 text-[11px] leading-5 text-red-700">
                        The available extractor status indicates
                        a failure. No successful extraction
                        should be inferred from missing results.
                      </p>
                    )}
                  </div>

                  {/* METRICS */}

                  <div>
                    <SectionHeader
                      title="Selected page schema metrics"
                      description="Counts are taken from this page's actual extraction response only."
                    />

                    <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 xl:grid-cols-4">
                      <MetricCard
                        label="Markup blocks"
                        value={formatNumber(metrics.blocks)}
                        description="Recorded JSON-LD, Microdata and RDFa markup blocks."
                        icon={<Code2 size={19} />}
                      />

                      <MetricCard
                        label="Entities"
                        value={formatNumber(metrics.entities)}
                        description="Structured-data entities extracted from the selected page."
                        icon={<Braces size={19} />}
                      />

                      <MetricCard
                        label="Properties"
                        value={formatNumber(metrics.properties)}
                        description="Extracted property observations."
                        icon={<Tags size={19} />}
                      />

                      <MetricCard
                        label="Diagnostics"
                        value={formatNumber(metrics.diagnostics)}
                        description="Extractor diagnostics returned for this page."
                        icon={<AlertTriangle size={19} />}
                      />
                    </div>
                  </div>

                  {/* FORMAT BREAKDOWN */}

                  <div className="rounded-xl border border-slate-200 p-4">
                    <SectionHeader
                      title="Markup format breakdown"
                      description="Based on recorded markup blocks in the selected page."
                    />

                    <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
                      {[
                        'jsonld',
                        'microdata',
                        'rdfa',
                      ].map((format) => {
                        const count =
                          schemaData.blocks.filter(
                            (block) =>
                              block.format?.toLowerCase() ===
                              format,
                          ).length;

                        return (
                          <div
                            key={format}
                            className="rounded-lg bg-slate-50 p-3"
                          >
                            <FormatBadge value={format} />

                            <p className="mt-3 text-2xl font-semibold text-slate-900">
                              {formatNumber(count)}
                            </p>

                            <p className="mt-1 text-[10px] text-slate-500">
                              Recorded markup blocks
                            </p>
                          </div>
                        );
                      })}
                    </div>
                  </div>

                  {/* SOURCE / RENDERED COVERAGE */}

                  <div className="rounded-xl border border-slate-200 p-4">
                    <SectionHeader
                      title="Extraction provenance"
                      description="Shows which HTML sources are represented in the returned schema results."
                    />

                    <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                      {[
                        {
                          source: 'source',
                          label: 'Source HTML',
                        },
                        {
                          source: 'rendered',
                          label: 'Rendered HTML',
                        },
                      ].map((item) => {
                        const found =
                          schemaResults.some(
                            (result) =>
                              result.source === item.source,
                          );

                        return (
                          <div
                            key={item.source}
                            className="flex items-center justify-between gap-3 rounded-lg bg-slate-50 p-3"
                          >
                            <div>
                              <p className="text-xs font-semibold text-slate-800">
                                {item.label}
                              </p>

                              <p className="mt-1 text-[10px] text-slate-500">
                                {found
                                  ? 'Schema result returned'
                                  : 'No separate result returned'}
                              </p>
                            </div>

                            {found ? (
                              <CheckCircle2
                                size={17}
                                className="text-green-600"
                              />
                            ) : (
                              <Info
                                size={17}
                                className="text-slate-400"
                              />
                            )}
                          </div>
                        );
                      })}
                    </div>
                  </div>

                  {/* DETAIL TABS */}

                  <section className="overflow-hidden rounded-xl border border-slate-200">
                    <header className="border-b border-slate-200 p-4">
                      <h3 className="text-sm font-semibold text-slate-900">
                        Structured-data details
                      </h3>

                      <div className="mt-4 flex gap-2 overflow-x-auto pb-1">
                        {([
                          ['overview', 'Overview'],
                          ['blocks', 'Markup blocks'],
                          ['entities', 'Entities'],
                          ['properties', 'Properties'],
                          ['relationships', 'Relationships'],
                          ['diagnostics', 'Diagnostics'],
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

                    <div className="p-4">

                      {/* OVERVIEW TAB */}

                      {activeTab === 'overview' && (
                        <div className="space-y-4">
                          {schemaResults.length === 0 ? (
                            <EmptyState
                              title="No schema result payload"
                              description="This page profile does not contain a readable structured-data extraction result. Backend structured-data inventory integration is still required for complete retrieval."
                              icon={<Braces size={22} />}
                            />
                          ) : (
                            <>
                              <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                                {schemaResults.map(
                                  (result, index) => (
                                    <div
                                      key={`${result.source}-${index}`}
                                      className="rounded-lg border border-slate-200 p-4"
                                    >
                                      <div className="flex items-center justify-between gap-2">
                                        <p className="text-xs font-semibold text-slate-800">
                                          {formatLabel(result.source)}
                                        </p>

                                        <StatusBadge
                                          value={
                                            result.result.extraction_status
                                          }
                                        />
                                      </div>

                                      <p className="mt-3 text-[10px] text-slate-500">
                                        Extracted:{' '}
                                        {formatDate(
                                          result.result.extracted_at,
                                        )}
                                      </p>

                                      <div className="mt-3 flex flex-wrap gap-2 text-[10px] text-slate-600">
                                        <span>
                                          Blocks:{' '}
                                          {getArray(result.result.blocks).length}
                                        </span>

                                        <span>
                                          Entities:{' '}
                                          {getArray(result.result.entities).length}
                                        </span>

                                        <span>
                                          Properties:{' '}
                                          {getArray(result.result.properties).length}
                                        </span>
                                      </div>
                                    </div>
                                  ),
                                )}
                              </div>

                              <div className="rounded-lg border border-blue-100 bg-blue-50/50 p-4">
                                <p className="text-xs font-semibold text-blue-900">
                                  Extraction interpretation
                                </p>

                                <p className="mt-2 text-[11px] leading-5 text-blue-800">
                                  These values describe what
                                  the existing extractor
                                  recorded. They are not a
                                  Google rich-result eligibility
                                  assessment or a complete
                                  external Schema.org validation.
                                </p>
                              </div>
                            </>
                          )}
                        </div>
                      )}

                      {/* MARKUP BLOCKS TAB */}

                      {activeTab === 'blocks' && (
                        schemaData.blocks.length === 0 ? (
                          <EmptyState
                            title="No markup blocks available"
                            description="No structured-data markup blocks were returned for this page."
                          />
                        ) : (
                          <div className="overflow-x-auto">
                            <table className="w-full min-w-[750px] text-left">
                              <thead className="bg-slate-50">
                                <tr>
                                  {[
                                    'Format',
                                    'Schema types',
                                    'Parse status',
                                    'Entities',
                                    'Properties',
                                    'Inspect',
                                  ].map((heading) => (
                                    <th
                                      key={heading}
                                      className="px-3 py-3 text-[10px] font-semibold uppercase tracking-wide text-slate-500"
                                    >
                                      {heading}
                                    </th>
                                  ))}
                                </tr>
                              </thead>

                              <tbody className="divide-y divide-slate-100">
                                {schemaData.blocks.map(
                                  (block, index) => (
                                    <tr
                                      key={
                                        block.block_id ??
                                        index
                                      }
                                    >
                                      <td className="px-3 py-3">
                                        <FormatBadge
                                          value={block.format}
                                        />
                                      </td>

                                      <td className="max-w-[220px] break-all px-3 py-3 text-xs text-slate-700">
                                        {getSchemaTypeLabel(
                                          block.schema_types,
                                        )}
                                      </td>

                                      <td className="px-3 py-3">
                                        <StatusBadge
                                          value={block.parse_status}
                                        />
                                      </td>

                                      <td className="px-3 py-3 text-xs text-slate-600">
                                        {block.entity_count ?? 0}
                                      </td>

                                      <td className="px-3 py-3 text-xs text-slate-600">
                                        {block.property_count ?? 0}
                                      </td>

                                      <td className="px-3 py-3">
                                        <button
                                          type="button"
                                          onClick={() => {
                                            setSelectedBlockId(
                                              block.block_id ?? null,
                                            );

                                            setSelectedEntityId(null);
                                          }}
                                          className="rounded-md border border-slate-200 px-3 py-1.5 text-xs font-medium text-blue-700 hover:bg-blue-50"
                                        >
                                          Inspect
                                        </button>
                                      </td>
                                    </tr>
                                  ),
                                )}
                              </tbody>
                            </table>
                          </div>
                        )
                      )}

                      {/* ENTITIES TAB */}

                      {activeTab === 'entities' && (
                        schemaData.entities.length === 0 ? (
                          <EmptyState
                            title="No entities available"
                            description="The extraction response contains no entity records for this page."
                          />
                        ) : (
                          <div className="overflow-x-auto">
                            <table className="w-full min-w-[750px] text-left">
                              <thead className="bg-slate-50">
                                <tr>
                                  {[
                                    'Entity name',
                                    'Schema type',
                                    'Format',
                                    'Properties',
                                    'Inspect',
                                  ].map((heading) => (
                                    <th
                                      key={heading}
                                      className="px-3 py-3 text-[10px] font-semibold uppercase tracking-wide text-slate-500"
                                    >
                                      {heading}
                                    </th>
                                  ))}
                                </tr>
                              </thead>

                              <tbody className="divide-y divide-slate-100">
                                {schemaData.entities.map(
                                  (entity, index) => {
                                    const count =
                                      schemaData.properties.filter(
                                        (property) =>
                                          property.entity_id ===
                                          entity.entity_id,
                                      ).length;

                                    return (
                                      <tr
                                        key={
                                          entity.entity_id ??
                                          index
                                        }
                                      >
                                        <td className="max-w-[220px] break-all px-3 py-3 text-xs font-medium text-slate-800">
                                          {entity.entity_name ??
                                            entity.entity_id ??
                                            'Unnamed entity'}
                                        </td>

                                        <td className="max-w-[220px] break-all px-3 py-3 text-xs text-slate-600">
                                          {getSchemaTypeLabel(
                                            entity.schema_types,
                                          )}
                                        </td>

                                        <td className="px-3 py-3">
                                          <FormatBadge
                                            value={entity.format}
                                          />
                                        </td>

                                        <td className="px-3 py-3 text-xs text-slate-600">
                                          {count}
                                        </td>

                                        <td className="px-3 py-3">
                                          <button
                                            type="button"
                                            onClick={() => {
                                              setSelectedEntityId(
                                                entity.entity_id ?? null,
                                              );

                                              setSelectedBlockId(null);
                                            }}
                                            className="rounded-md border border-slate-200 px-3 py-1.5 text-xs font-medium text-blue-700 hover:bg-blue-50"
                                          >
                                            Inspect
                                          </button>
                                        </td>
                                      </tr>
                                    );
                                  },
                                )}
                              </tbody>
                            </table>
                          </div>
                        )
                      )}

                      {/* PROPERTIES TAB */}

                      {activeTab === 'properties' && (
                        schemaData.properties.length === 0 ? (
                          <EmptyState
                            title="No property records available"
                            description="The selected page profile contains no structured-data property observations."
                          />
                        ) : (
                          <div className="overflow-x-auto">
                            <table className="w-full min-w-[750px] text-left">
                              <thead className="bg-slate-50">
                                <tr>
                                  {[
                                    'Property',
                                    'Path',
                                    'Value',
                                    'Type',
                                    'Entity reference',
                                  ].map((heading) => (
                                    <th
                                      key={heading}
                                      className="px-3 py-3 text-[10px] font-semibold uppercase tracking-wide text-slate-500"
                                    >
                                      {heading}
                                    </th>
                                  ))}
                                </tr>
                              </thead>

                              <tbody className="divide-y divide-slate-100">
                                {schemaData.properties.map(
                                  (property, index) => (
                                    <tr
                                      key={
                                        property.property_id ??
                                        index
                                      }
                                    >
                                      <td className="px-3 py-3 text-xs font-semibold text-slate-800">
                                        {property.property_name ??
                                          'Unknown'}
                                      </td>

                                      <td className="max-w-[200px] break-all px-3 py-3 text-[10px] text-slate-500">
                                        {property.property_path ??
                                          'Unavailable'}
                                      </td>

                                      <td className="max-w-[250px] break-all px-3 py-3 text-xs text-slate-600">
                                        {property.normalized_value ??
                                          safeJson(property.raw_value)}
                                      </td>

                                      <td className="px-3 py-3 text-xs text-slate-600">
                                        {formatLabel(
                                          property.value_type,
                                        )}
                                      </td>

                                      <td className="max-w-[180px] break-all px-3 py-3 text-[10px] text-slate-500">
                                        {property.referenced_entity_id ??
                                          'None'}
                                      </td>
                                    </tr>
                                  ),
                                )}
                              </tbody>
                            </table>
                          </div>
                        )
                      )}

                      {/* RELATIONSHIPS TAB */}

                      {activeTab === 'relationships' && (
                        schemaData.relationships.length === 0 ? (
                          <EmptyState
                            title="No entity relationships available"
                            description="No relationship records were returned by the structured-data extractor."
                          />
                        ) : (
                          <div className="space-y-3">
                            {schemaData.relationships.map(
                              (relationship, index) => (
                                <article
                                  key={
                                    relationship.relationship_id ??
                                    index
                                  }
                                  className="rounded-lg border border-slate-200 p-4"
                                >
                                  <div className="flex flex-wrap items-center gap-2">
                                    <span className="rounded-md bg-blue-50 px-2 py-1 text-[10px] font-semibold text-blue-700">
                                      {formatLabel(
                                        relationship.relationship_type,
                                      )}
                                    </span>

                                    <span className="text-[10px] text-slate-400">
                                      {relationship.relationship_id}
                                    </span>
                                  </div>

                                  <div className="mt-3 grid grid-cols-1 gap-3 sm:grid-cols-2">
                                    <div>
                                      <p className="text-[10px] text-slate-400">
                                        Source entity
                                      </p>

                                      <p className="mt-1 break-all text-xs text-slate-700">
                                        {relationship.source_entity_id}
                                      </p>
                                    </div>

                                    <div>
                                      <p className="text-[10px] text-slate-400">
                                        Target entity
                                      </p>

                                      <p className="mt-1 break-all text-xs text-slate-700">
                                        {relationship.target_entity_id}
                                      </p>
                                    </div>
                                  </div>

                                  {relationship.property_path && (
                                    <p className="mt-3 break-all text-[10px] text-slate-500">
                                      Property path:{' '}
                                      {relationship.property_path}
                                    </p>
                                  )}
                                </article>
                              ),
                            )}
                          </div>
                        )
                      )}

                      {/* DIAGNOSTICS TAB */}

                      {activeTab === 'diagnostics' && (
                        <DiagnosticsPanel
                          diagnostics={diagnostics}
                        />
                      )}
                    </div>
                  </section>

                  {/* SELECTED DETAIL */}

                  {selectedBlock && (
                    <BlockInspector
                      block={selectedBlock}
                      onClose={() =>
                        setSelectedBlockId(null)
                      }
                    />
                  )}

                  {selectedEntity && (
                    <EntityInspector
                      entity={selectedEntity}
                      properties={schemaData.properties}
                      onClose={() =>
                        setSelectedEntityId(null)
                      }
                    />
                  )}

                  {/* EXTRACTOR STATUS */}

                  <details className="rounded-lg border border-slate-200">
                    <summary className="cursor-pointer px-4 py-3 text-xs font-semibold text-slate-700">
                      View schema extractor execution status
                    </summary>

                    <pre className="max-h-[400px] overflow-auto whitespace-pre-wrap break-all border-t border-slate-200 bg-slate-950 p-4 font-mono text-[10px] leading-5 text-slate-100">
                      {safeJson(
                        getExtractorStatuses(profile),
                      )}
                    </pre>
                  </details>

                  {/* COMPLETE PROFILE */}

                  <details className="rounded-lg border border-slate-200">
                    <summary className="cursor-pointer px-4 py-3 text-xs font-semibold text-slate-700">
                      View complete canonical page profile
                    </summary>

                    <pre className="max-h-[500px] overflow-auto whitespace-pre-wrap break-all border-t border-slate-200 bg-slate-950 p-4 font-mono text-[10px] leading-5 text-slate-100">
                      {safeJson(profile)}
                    </pre>
                  </details>
                </div>
              )}
            </section>
          )}

          {/* SCHEMA TYPE REFERENCE */}

          <section className="rounded-xl border border-slate-200 bg-white p-5">
            <SectionHeader
              title="Structured-data format reference"
              description="The formats supported by the existing extraction implementation."
            />

            <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
              {[
                {
                  format: 'jsonld',
                  title: 'JSON-LD',
                  description:
                    'Structured data represented using JSON, commonly embedded in script elements.',
                  example:
                    '<script type="application/ld+json">',
                },
                {
                  format: 'microdata',
                  title: 'Microdata',
                  description:
                    'Structured data represented through HTML attributes such as itemscope, itemtype and itemprop.',
                  example:
                    'itemscope itemtype itemprop',
                },
                {
                  format: 'rdfa',
                  title: 'RDFa',
                  description:
                    'Structured data represented through attributes such as vocab, typeof, property and resource.',
                  example:
                    'typeof property resource',
                },
              ].map((item) => (
                <article
                  key={item.format}
                  className="rounded-lg border border-slate-100 bg-slate-50 p-4"
                >
                  <FormatBadge value={item.format} />

                  <h3 className="mt-3 text-xs font-semibold text-slate-800">
                    {item.title}
                  </h3>

                  <p className="mt-2 text-[11px] leading-5 text-slate-500">
                    {item.description}
                  </p>

                  <code className="mt-3 block break-all rounded-md bg-white p-2 text-[10px] text-slate-600">
                    {item.example}
                  </code>
                </article>
              ))}
            </div>
          </section>

          {/* VALIDATION SCOPE NOTICE */}

          <section className="rounded-xl border border-blue-200 bg-blue-50/50 p-4">
            <div className="flex items-start gap-3">
              <ShieldAlert
                size={17}
                className="mt-0.5 shrink-0 text-blue-600"
              />

              <div>
                <h3 className="text-xs font-semibold text-blue-900">
                  Validation scope and evidence integrity
                </h3>

                <p className="mt-1 text-[11px] leading-5 text-blue-800">
                  The current extraction module parses and
                  preserves structured-data markup and
                  generates extraction diagnostics. It does
                  not fetch external JSON-LD contexts, perform
                  authoritative Schema.org validation or
                  determine Google rich-result eligibility.
                  Those capabilities must not be inferred
                  from successful JSON parsing.
                </p>
              </div>
            </div>
          </section>
        </>
      )}

      {/* FOOTER */}

      <footer className="flex flex-wrap items-center justify-between gap-3 border-t border-slate-200 pt-4">
        <div className="flex items-center gap-2 text-[10px] text-slate-400">
          <FileCode2 size={13} />

          Structured data · JSON-LD · Microdata · RDFa
        </div>

        <span className="text-[10px] text-slate-400">
          SEO Auditor · Schema
        </span>
      </footer>
    </main>
  );
}

export default SchemaPage;
