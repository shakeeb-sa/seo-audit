
/**
 * SEO Auditor - Ecommerce Dashboard
 *
 * File:
 * frontend/src/features/ecommerce/EcommercePage.tsx
 *
 * Phase 9 - Ecommerce feature.
 *
 * Canonical backend integration:
 * - frontend/src/lib/api-client.ts
 * - api/routes/audits.py
 * - api/routes/pages.py
 * - storage/repositories/pages.py
 * - extraction/page_data.py
 * - extraction/schema.py
 *
 * Platform extraction foundations:
 * - platforms/base.py
 * - platforms/detector.py
 * - platforms/shopify.py
 * - platforms/woocommerce.py
 *
 * IMPORTANT:
 * Platform adapter outputs are not assumed to be available
 * through the current canonical page profile.
 *
 * The current frontend uses actual schema extraction
 * observations returned by the page profile API.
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
  Barcode,
  BookOpen,
  Boxes,
  CheckCircle2,
  ChevronDown,
  ChevronLeft,
  ChevronRight,
  CircleDollarSign,
  Code2,
  ExternalLink,
  FileSearch,
  Filter,
  Info,
  Package,
  RefreshCw,
  Search,
  ShieldAlert,
  ShoppingBag,
  Star,
  Tag,
  Truck,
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
  'ecommerce-dashboard',
] as const;

const DEFAULT_PAGE_SIZE = 50;

const PAGE_SIZE_OPTIONS = [
  25,
  50,
  100,
] as const;

const PRODUCT_SCHEMA_TYPES = new Set([
  'Product',
  'ProductGroup',
  'IndividualProduct',
  'ProductModel',
  'SomeProducts',
  'ProductCollection',
]);

const BREADCRUMB_SCHEMA_TYPES = new Set([
  'BreadcrumbList',
]);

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
  block_id?: string;
  entity_id?: string;
  property_name?: string;
  property_path?: string;
  raw_value?: unknown;
  normalized_value?: string | null;
  value_type?: string;
  value_is_entity?: boolean;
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

  [key: string]: unknown;
}

interface PageProfileResponse {
  audit_id: string;
  page_id: string;
  profile: PageProfile;
}

interface ProductOffer {
  type: string;
  price: string | null;
  lowPrice: string | null;
  highPrice: string | null;
  priceCurrency: string | null;
  availability: string | null;
  rawAvailability: string | null;
  url: string | null;
  seller: string | null;
  itemCondition: string | null;
  eligibleQuantity: string | null;
}

interface ProductObservation {
  entity: SchemaEntity;
  type: string;
  name: string | null;
  description: string | null;
  sku: string | null;
  productId: string | null;
  mpn: string | null;
  gtin: string | null;
  brand: string | null;
  manufacturer: string | null;
  category: string | null;
  url: string | null;
  images: string[];
  offers: ProductOffer[];
  ratingValue: string | null;
  ratingCount: string | null;
  reviewCount: string | null;
  bestRating: string | null;
  worstRating: string | null;
  reviews: string[];
}

type SourceType =
  | 'source'
  | 'rendered';

type EcommerceTab =
  | 'overview'
  | 'products'
  | 'offers'
  | 'identifiers'
  | 'ratings'
  | 'breadcrumbs'
  | 'diagnostics'
  | 'evidence';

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

function getArray<T>(
  value: unknown,
): T[] {
  return Array.isArray(value)
    ? value as T[]
    : [];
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

function getErrorMessage(
  error: unknown,
): string {
  return error instanceof Error
    ? error.message
    : 'An unexpected API error occurred.';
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
      dateStyle: 'medium',
      timeStyle: 'short',
    },
  ).format(date);
}

function getSeverity(
  value: unknown,
): string {
  const severity =
    getText(value)?.toLowerCase();

  if (
    severity === 'error' ||
    severity === 'warning' ||
    severity === 'info'
  ) {
    return severity;
  }

  return 'unknown';
}

function severityClass(
  value: unknown,
): string {
  const classes: Record<string, string> = {
    error: 'bg-red-100 text-red-800',
    warning: 'bg-amber-100 text-amber-800',
    info: 'bg-blue-100 text-blue-800',
    unknown: 'bg-slate-100 text-slate-600',
  };

  return classes[getSeverity(value)];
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
    status === 'warning' ||
    status === 'complete_with_diagnostics'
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

// ============================================================
// SCHEMA NORMALIZATION
// ============================================================

function getSchemaTypeName(
  value: string,
): string {
  const normalized = value
    .trim()
    .replace(/\/+$/, '');

  const index = Math.max(
    normalized.lastIndexOf('#'),
    normalized.lastIndexOf('/'),
  );

  return index >= 0
    ? normalized.slice(index + 1)
    : normalized;
}

function hasSchemaType(
  entity: SchemaEntity,
  allowedTypes: Set<string>,
): boolean {
  return getArray<string>(
    entity.schema_types,
  ).some((type) =>
    allowedTypes.has(
      getSchemaTypeName(type),
    ),
  );
}

function unwrapResult(
  value: unknown,
): unknown {
  let current = value;

  for (let depth = 0; depth < 3; depth += 1) {
    if (!isRecord(current)) {
      break;
    }

    if (
      current.result !== undefined &&
      current.result !== null
    ) {
      current = current.result;
      continue;
    }

    break;
  }

  return current;
}

function getSchemaResult(
  profile: PageProfile,
  source: SourceType,
): SchemaResult | null {
  const sourceResults =
    profile.extraction_results?.[source];

  if (!isRecord(sourceResults)) {
    return null;
  }

  const raw = sourceResults.schema;

  if (raw === null || raw === undefined) {
    return null;
  }

  const result = unwrapResult(raw);

  return isRecord(result)
    ? result as SchemaResult
    : null;
}

// ============================================================
// NESTED STRUCTURED-DATA HELPERS
// ============================================================

function getNestedValue(
  value: unknown,
  keys: string[],
  depth = 0,
): unknown {
  if (
    depth > 7 ||
    value === null ||
    value === undefined
  ) {
    return undefined;
  }

  const wanted = new Set(
    keys.map((key) => key.toLowerCase()),
  );

  if (Array.isArray(value)) {
    for (const item of value) {
      const result = getNestedValue(
        item,
        keys,
        depth + 1,
      );

      if (result !== undefined && result !== null) {
        return result;
      }
    }

    return undefined;
  }

  if (!isRecord(value)) {
    return undefined;
  }

  for (const [key, child] of Object.entries(value)) {
    if (wanted.has(key.toLowerCase())) {
      return child;
    }
  }

  for (const child of Object.values(value)) {
    if (
      isRecord(child) ||
      Array.isArray(child)
    ) {
      const result = getNestedValue(
        child,
        keys,
        depth + 1,
      );

      if (result !== undefined && result !== null) {
        return result;
      }
    }
  }

  return undefined;
}

function getNestedText(
  value: unknown,
): string | null {
  if (typeof value === 'string') {
    return getText(value);
  }

  if (
    typeof value === 'number' ||
    typeof value === 'boolean'
  ) {
    return String(value);
  }

  if (Array.isArray(value)) {
    const values = value
      .map(getNestedText)
      .filter((item): item is string =>
        Boolean(item),
      );

    return values.length
      ? values.join(', ')
      : null;
  }

  if (!isRecord(value)) {
    return null;
  }

  return (
    getText(value.name) ??
    getText(value.value) ??
    getText(value.url) ??
    getText(value['@id']) ??
    getText(value.text) ??
    null
  );
}

function getUniqueStrings(
  values: unknown[],
): string[] {
  const output: string[] = [];
  const seen = new Set<string>();

  for (const value of values) {
    const text = getNestedText(value);

    if (!text) {
      continue;
    }

    if (!seen.has(text)) {
      seen.add(text);
      output.push(text);
    }
  }

  return output;
}

function getPropertyValue(
  entity: SchemaEntity,
  properties: SchemaProperty[],
  propertyName: string,
): unknown {
  const normalized =
    entity.normalized_entity;

  const raw =
    entity.raw_entity;

  const direct = getNestedValue(
    normalized,
    [propertyName],
  ) ?? getNestedValue(
    raw,
    [propertyName],
  );

  if (direct !== undefined) {
    return direct;
  }

  const matchingProperty = properties.find(
    (property) =>
      property.entity_id === entity.entity_id &&
      property.property_name?.toLowerCase() ===
        propertyName.toLowerCase(),
  );

  if (matchingProperty) {
    return (
      matchingProperty.raw_value ??
      matchingProperty.normalized_value
    );
  }

  return undefined;
}

// ============================================================
// OFFER EXTRACTION
// ============================================================

function extractOffers(
  value: unknown,
): ProductOffer[] {
  if (value === null || value === undefined) {
    return [];
  }

  const candidates = Array.isArray(value)
    ? value
    : [value];

  return candidates.flatMap((candidate) => {
    if (!isRecord(candidate)) {
      return [];
    }

    const typeValue = getNestedValue(
      candidate,
      ['@type'],
    );

    const type =
      getNestedText(typeValue) ??
      'Offer';

    const availabilityValue =
      getNestedValue(
        candidate,
        ['availability'],
      );

    const sellerValue =
      getNestedValue(
        candidate,
        ['seller'],
      );

    const conditionValue =
      getNestedValue(
        candidate,
        ['itemCondition'],
      );

    const quantityValue =
      getNestedValue(
        candidate,
        ['eligibleQuantity'],
      );

    const offer: ProductOffer = {
      type: getSchemaTypeName(type),

      price: getNestedText(
        getNestedValue(
          candidate,
          ['price'],
        ),
      ),

      lowPrice: getNestedText(
        getNestedValue(
          candidate,
          ['lowPrice'],
        ),
      ),

      highPrice: getNestedText(
        getNestedValue(
          candidate,
          ['highPrice'],
        ),
      ),

      priceCurrency: getNestedText(
        getNestedValue(
          candidate,
          ['priceCurrency'],
        ),
      ),

      availability: getNestedText(
        availabilityValue,
      ),

      rawAvailability:
        getNestedText(availabilityValue),

      url: getNestedText(
        getNestedValue(
          candidate,
          ['url'],
        ),
      ),

      seller: getNestedText(sellerValue),

      itemCondition:
        getNestedText(conditionValue),

      eligibleQuantity:
        getNestedText(quantityValue),
    };

    return [offer];
  });
}

// ============================================================
// PRODUCT EXTRACTION
// ============================================================

function extractProduct(
  entity: SchemaEntity,
  properties: SchemaProperty[],
): ProductObservation {
  const read = (name: string) =>
    getPropertyValue(
      entity,
      properties,
      name,
    );

  const imageValue = read('image');

  const brandValue = read('brand');

  const manufacturerValue =
    read('manufacturer');

  const ratingValue =
    read('aggregateRating');

  const reviewValue =
    read('review');

  const offers = extractOffers(
    read('offers'),
  );

  const imageValues = Array.isArray(imageValue)
    ? imageValue
    : imageValue
      ? [imageValue]
      : [];

  const images = getUniqueStrings(
    imageValues,
  );

  const ratingRecord =
    isRecord(ratingValue)
      ? ratingValue
      : {};

  const reviews = getUniqueStrings(
    Array.isArray(reviewValue)
      ? reviewValue
      : reviewValue
        ? [reviewValue]
        : [],
  );

  const types = getArray<string>(
    entity.schema_types,
  );

  const productType =
    types.find((type) =>
      PRODUCT_SCHEMA_TYPES.has(
        getSchemaTypeName(type),
      ),
    ) ?? 'Product';

  return {
    entity,

    type: getSchemaTypeName(productType),

    name:
      getNestedText(read('name')) ??
      getText(entity.entity_name),

    description:
      getNestedText(read('description')),

    sku: getNestedText(read('sku')),

    productId:
      getNestedText(read('productID')) ??
      getNestedText(read('productId')) ??
      getNestedText(read('identifier')),

    mpn: getNestedText(read('mpn')),

    gtin:
      getNestedText(read('gtin')) ??
      getNestedText(read('gtin8')) ??
      getNestedText(read('gtin12')) ??
      getNestedText(read('gtin13')) ??
      getNestedText(read('gtin14')),

    brand: getNestedText(brandValue),

    manufacturer:
      getNestedText(manufacturerValue),

    category: getNestedText(read('category')),

    url:
      getNestedText(read('url')) ??
      getText(entity.page_url),

    images,

    offers,

    ratingValue:
      getNestedText(
        ratingRecord.ratingValue,
      ),

    ratingCount:
      getNestedText(
        ratingRecord.ratingCount,
      ),

    reviewCount:
      getNestedText(
        ratingRecord.reviewCount,
      ),

    bestRating:
      getNestedText(
        ratingRecord.bestRating,
      ),

    worstRating:
      getNestedText(
        ratingRecord.worstRating,
      ),

    reviews,
  };
}

function buildProducts(
  schema: SchemaResult | null,
): ProductObservation[] {
  if (!schema) {
    return [];
  }

  const entities =
    getArray<SchemaEntity>(
      schema.entities,
    );

  const properties =
    getArray<SchemaProperty>(
      schema.properties,
    );

  return entities
    .filter((entity) =>
      hasSchemaType(
        entity,
        PRODUCT_SCHEMA_TYPES,
      ),
    )
    .map((entity) =>
      extractProduct(
        entity,
        properties,
      ),
    );
}

// ============================================================
// BREADCRUMB EXTRACTION
// ============================================================

function buildBreadcrumbs(
  schema: SchemaResult | null,
): SchemaEntity[] {
  if (!schema) {
    return [];
  }

  return getArray<SchemaEntity>(
    schema.entities,
  ).filter((entity) =>
    hasSchemaType(
      entity,
      BREADCRUMB_SCHEMA_TYPES,
    ),
  );
}

function getBreadcrumbItems(
  entity: SchemaEntity,
): Array<{
  name: string;
  url: string | null;
  position: string | null;
}> {
  const raw =
    entity.normalized_entity ??
    entity.raw_entity;

  const itemList =
    getNestedValue(
      raw,
      ['itemListElement'],
    );

  if (!Array.isArray(itemList)) {
    return [];
  }

  return itemList.map((item) => {
    const name = getNestedValue(
      item,
      ['name'],
    );

    const itemUrl = getNestedValue(
      item,
      ['item'],
    );

    const position = getNestedValue(
      item,
      ['position'],
    );

    return {
      name:
        getNestedText(name) ??
        'Unnamed breadcrumb',

      url: getNestedText(itemUrl),

      position: getNestedText(position),
    };
  });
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
        {icon ?? <Package size={22} />}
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
            Unable to retrieve ecommerce information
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
// PRODUCT CARD
// ============================================================

function ProductCard({
  product,
}: {
  product: ProductObservation;
}) {
  const [expanded, setExpanded] =
    useState(false);

  const primaryOffer =
    product.offers[0];

  return (
    <article className="rounded-xl border border-slate-200 bg-white p-4">
      <div className="flex flex-col gap-4 sm:flex-row">
        {product.images[0] ? (
          <div className="h-24 w-24 shrink-0 overflow-hidden rounded-lg border border-slate-200 bg-slate-50">
            <img
              src={product.images[0]}
              alt={
                product.name ??
                'Extracted product image'
              }
              loading="lazy"
              referrerPolicy="no-referrer"
              className="h-full w-full object-contain"
              onError={(event) => {
                event.currentTarget.style.display =
                  'none';
              }}
            />
          </div>
        ) : (
          <div className="flex h-24 w-24 shrink-0 items-center justify-center rounded-lg border border-slate-200 bg-slate-50 text-slate-400">
            <Package size={28} />
          </div>
        )}

        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-2">
            <span className="rounded-full bg-blue-50 px-2.5 py-1 text-[10px] font-semibold text-blue-700">
              {product.type}
            </span>

            <span className="rounded-full bg-slate-100 px-2.5 py-1 text-[10px] font-semibold text-slate-600">
              {formatLabel(product.entity.format)}
            </span>
          </div>

          <h3 className="mt-3 break-words text-sm font-semibold text-slate-900">
            {product.name ??
              'Product name unavailable'}
          </h3>

          {product.description && (
            <p className="mt-2 line-clamp-3 text-xs leading-5 text-slate-500">
              {product.description}
            </p>
          )}

          <div className="mt-3 flex flex-wrap gap-3 text-[10px] text-slate-500">
            {product.sku && (
              <span>
                SKU: {product.sku}
              </span>
            )}

            {product.brand && (
              <span>
                Brand: {product.brand}
              </span>
            )}

            {primaryOffer?.price && (
              <span className="font-semibold text-slate-800">
                {primaryOffer.price}
                {' '}
                {primaryOffer.priceCurrency ?? ''}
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
          className="inline-flex h-9 shrink-0 items-center justify-center gap-1 rounded-lg border border-slate-200 px-3 text-[10px] font-semibold text-slate-600 hover:bg-slate-50"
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
              label="Product name"
              value={product.name}
            />

            <DataValue
              label="SKU"
              value={product.sku}
            />

            <DataValue
              label="Product ID"
              value={product.productId}
            />

            <DataValue
              label="GTIN"
              value={product.gtin}
            />

            <DataValue
              label="MPN"
              value={product.mpn}
            />

            <DataValue
              label="Brand"
              value={product.brand}
            />

            <DataValue
              label="Manufacturer"
              value={product.manufacturer}
            />

            <DataValue
              label="Category"
              value={product.category}
            />

            <DataValue
              label="Product URL"
              value={product.url}
            />

            <DataValue
              label="Rating"
              value={product.ratingValue}
            />

            <DataValue
              label="Rating count"
              value={product.ratingCount}
            />

            <DataValue
              label="Review count"
              value={product.reviewCount}
            />

            <DataValue
              label="Entity ID"
              value={product.entity.entity_id}
            />

            <DataValue
              label="Structured-data source"
              value={product.entity.source}
            />

            <DataValue
              label="DOM path"
              value={product.entity.dom_path}
            />
          </div>

          <section>
            <SectionHeader
              title="Product images"
            />

            {product.images.length === 0 ? (
              <p className="text-xs text-slate-400">
                No product images were extracted.
              </p>
            ) : (
              <div className="space-y-2">
                {product.images.map((image, index) => (
                  <div
                    key={`${image}-${index}`}
                    className="break-all rounded-lg bg-slate-50 p-3 text-[10px] text-slate-600"
                  >
                    {image}
                  </div>
                ))}
              </div>
            )}
          </section>

          <details>
            <summary className="cursor-pointer text-[10px] font-semibold text-blue-700">
              View original product entity
            </summary>

            <pre className="mt-3 max-h-96 overflow-auto whitespace-pre-wrap break-all rounded-lg bg-slate-950 p-4 font-mono text-[10px] leading-5 text-slate-100">
              {safeJson(
                product.entity.normalized_entity ??
                product.entity.raw_entity,
              )}
            </pre>
          </details>
        </div>
      )}
    </article>
  );
}

// ============================================================
// OFFER CARD
// ============================================================

function OfferCard({
  product,
  offer,
}: {
  product: ProductObservation;
  offer: ProductOffer;
}) {
  return (
    <article className="rounded-xl border border-slate-200 bg-white p-4">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0">
          <h3 className="break-words text-xs font-semibold text-slate-900">
            {product.name ??
              'Unnamed product'}
          </h3>

          <p className="mt-1 text-[10px] text-slate-500">
            {offer.type}
          </p>
        </div>

        <span className="rounded-full bg-blue-50 px-2.5 py-1 text-[10px] font-semibold text-blue-700">
          {formatLabel(offer.availability)}
        </span>
      </div>

      <div className="mt-4 grid grid-cols-1 gap-3 sm:grid-cols-2 xl:grid-cols-4">
        <DataValue
          label="Price"
          value={offer.price}
        />

        <DataValue
          label="Currency"
          value={offer.priceCurrency}
        />

        <DataValue
          label="Low price"
          value={offer.lowPrice}
        />

        <DataValue
          label="High price"
          value={offer.highPrice}
        />

        <DataValue
          label="Availability"
          value={offer.availability}
        />

        <DataValue
          label="Seller"
          value={offer.seller}
        />

        <DataValue
          label="Item condition"
          value={offer.itemCondition}
        />

        <DataValue
          label="Eligible quantity"
          value={offer.eligibleQuantity}
        />
      </div>

      {offer.url && (
        <p className="mt-3 break-all text-[10px] text-slate-500">
          Offer URL: {offer.url}
        </p>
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
  diagnostic: SchemaDiagnostic;
}) {
  const [expanded, setExpanded] =
    useState(false);

  return (
    <article className="rounded-xl border border-slate-200 bg-white p-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <code className="break-all text-xs font-semibold text-slate-800">
          {diagnostic.category ?? 'Unknown category'}
        </code>

        <SeverityBadge
          value={diagnostic.severity}
        />
      </div>

      <p className="mt-3 text-xs leading-5 text-slate-600">
        {diagnostic.message ??
          'No diagnostic message supplied.'}
      </p>

      <div className="mt-3 flex flex-wrap gap-3 text-[10px] text-slate-400">
        <span>
          Source: {diagnostic.source ?? 'Unknown'}
        </span>

        <span>
          Format: {diagnostic.format ?? 'Unknown'}
        </span>

        {diagnostic.line_number !== null &&
          diagnostic.line_number !== undefined && (
            <span>
              Line: {diagnostic.line_number}
            </span>
          )}
      </div>

      {(diagnostic.details ||
        diagnostic.dom_path) && (
        <>
          <button
            type="button"
            onClick={() =>
              setExpanded((current) => !current)
            }
            className="mt-3 text-[10px] font-semibold text-blue-700"
          >
            {expanded ? 'Hide evidence' : 'View evidence'}
          </button>

          {expanded && (
            <div className="mt-3 space-y-3 border-t border-slate-100 pt-3">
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
// MAIN ECOMMERCE PAGE
// ============================================================

export function EcommercePage() {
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
  // SELECTED PAGE
  // ----------------------------------------------------------

  const [selectedPageId, setSelectedPageId] =
    useState<string | null>(null);

  // ----------------------------------------------------------
  // DETAIL STATE
  // ----------------------------------------------------------

  const [activeTab, setActiveTab] =
    useState<EcommerceTab>('overview');

  const [sourceType, setSourceType] =
    useState<SourceType>('source');

  const [productSearch, setProductSearch] =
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
  // SOURCE AND RENDERED SCHEMA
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

  const activeSchema =
    sourceType === 'source'
      ? sourceSchema
      : renderedSchema;

  // ----------------------------------------------------------
  // PRODUCT EXTRACTION
  // ----------------------------------------------------------

  const sourceProducts = useMemo(
    () =>
      buildProducts(sourceSchema),
    [sourceSchema],
  );

  const renderedProducts = useMemo(
    () =>
      buildProducts(renderedSchema),
    [renderedSchema],
  );

  const activeProducts =
    sourceType === 'source'
      ? sourceProducts
      : renderedProducts;

  // ----------------------------------------------------------
  // PRODUCT SEARCH
  // ----------------------------------------------------------

  const filteredProducts = useMemo(() => {
    const normalized =
      productSearch.trim().toLowerCase();

    if (!normalized) {
      return activeProducts;
    }

    return activeProducts.filter(
      (product) =>
        [
          product.name,
          product.description,
          product.sku,
          product.productId,
          product.gtin,
          product.mpn,
          product.brand,
          product.manufacturer,
          product.category,
          product.url,
        ]
          .filter(Boolean)
          .join(' ')
          .toLowerCase()
          .includes(normalized),
    );
  }, [
    activeProducts,
    productSearch,
  ]);

  // ----------------------------------------------------------
  // OFFERS
  // ----------------------------------------------------------

  const allOffers = useMemo(
    () =>
      activeProducts.flatMap(
        (product) =>
          product.offers.map((offer) => ({
            product,
            offer,
          })),
      ),
    [activeProducts],
  );

  // ----------------------------------------------------------
  // BREADCRUMBS
  // ----------------------------------------------------------

  const breadcrumbs = useMemo(
    () =>
      buildBreadcrumbs(activeSchema),
    [activeSchema],
  );

  // ----------------------------------------------------------
  // SCHEMA OBSERVATIONS
  // ----------------------------------------------------------

  const schemaEntities =
    getArray<SchemaEntity>(
      activeSchema?.entities,
    );

  const schemaProperties =
    getArray<SchemaProperty>(
      activeSchema?.properties,
    );

  const schemaBlocks =
    getArray<SchemaMarkupBlock>(
      activeSchema?.blocks,
    );

  const diagnostics =
    getArray<SchemaDiagnostic>(
      activeSchema?.diagnostics,
    );

  // ----------------------------------------------------------
  // SUMMARY
  // ----------------------------------------------------------

  const productSummary = useMemo(() => {
    const result = {
      total: activeProducts.length,
      withName: 0,
      withSku: 0,
      withBrand: 0,
      withImages: 0,
      withOffers: 0,
      withPrices: 0,
      withAvailability: 0,
      withRating: 0,
      withIdentifiers: 0,
    };

    for (const product of activeProducts) {
      if (product.name) {
        result.withName += 1;
      }

      if (product.sku) {
        result.withSku += 1;
      }

      if (product.brand) {
        result.withBrand += 1;
      }

      if (product.images.length > 0) {
        result.withImages += 1;
      }

      if (product.offers.length > 0) {
        result.withOffers += 1;
      }

      if (
        product.offers.some(
          (offer) =>
            offer.price ||
            offer.lowPrice ||
            offer.highPrice,
        )
      ) {
        result.withPrices += 1;
      }

      if (
        product.offers.some(
          (offer) => offer.availability,
        )
      ) {
        result.withAvailability += 1;
      }

      if (product.ratingValue) {
        result.withRating += 1;
      }

      if (
        product.sku ||
        product.productId ||
        product.gtin ||
        product.mpn
      ) {
        result.withIdentifiers += 1;
      }
    }

    return result;
  }, [activeProducts]);

  // ----------------------------------------------------------
  // HANDLERS
  // ----------------------------------------------------------

  function resetSelection() {
    setOffset(0);
    setSelectedPageId(null);
    setActiveTab('overview');
    setSourceType('source');
    setProductSearch('');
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
    setProductSearch('');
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
          Ecommerce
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
            <ShoppingBag size={22} />
          </div>

          <div>
            <h1 className="text-2xl font-semibold tracking-tight text-slate-900">
              Ecommerce
            </h1>

            <p className="mt-1 text-xs text-slate-500">
              Inspect product structured data,
              identifiers, offers, prices,
              availability, ratings and
              ecommerce-related page signals.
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
          description="Choose a saved website audit to inspect ecommerce and product-related observations."
        />

        {audits.length === 0 ? (
          <EmptyState
            title="No saved audits available"
            description="Create a website audit before inspecting ecommerce information."
          />
        ) : (
          <>
            <label
              htmlFor="ecommerce-audit-select"
              className="mb-2 block text-xs font-semibold text-slate-700"
            >
              Website audit
            </label>

            <select
              id="ecommerce-audit-select"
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
          {/* DATA SCOPE NOTICE */}

          <section className="rounded-xl border border-blue-200 bg-blue-50/50 p-4">
            <div className="flex items-start gap-3">
              <Info
                size={17}
                className="mt-0.5 shrink-0 text-blue-700"
              />

              <div>
                <h2 className="text-xs font-semibold text-blue-900">
                  Ecommerce data scope
                </h2>

                <p className="mt-1 text-[11px] leading-5 text-blue-800">
                  Product details are shown when
                  present in the canonical
                  structured-data extraction.
                  Product prices, stock status,
                  ratings and identifiers are
                  not invented when unavailable.
                  The current platform adapters
                  are not yet connected as
                  standard page-profile extractors.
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
                Find an ecommerce page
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
                  placeholder="Search product URL or page title..."
                  aria-label="Search ecommerce pages"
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
                  Ecommerce page inventory
                </h2>

                <p className="mt-1 text-[10px] text-slate-500">
                  Inspect audited pages and open
                  their canonical product evidence.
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
            ) : pages.length === 0 ? (
              <EmptyState
                title="No matching pages"
                description="No audited pages match your current search."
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
                              <span className="rounded-full bg-slate-100 px-2.5 py-1 text-[10px] font-semibold text-slate-600">
                                {formatLabel(page.page_type)}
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
                    Selected ecommerce page
                  </p>

                  <h2 className="mt-2 text-sm font-semibold text-slate-900">
                    Product and commerce inspection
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
                        {formatLabel(profile.page_type)}
                      </span>
                    </div>
                  </section>

                  {/* SOURCE SELECTOR */}

                  <section className="rounded-xl border border-slate-200 p-4">
                    <SectionHeader
                      title="Extraction source"
                      description="Compare structured-data observations from original source HTML and rendered DOM."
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

                    <p className="mt-3 text-[10px] text-slate-500">
                      Schema extraction status:
                      {' '}
                      {activeSchema?.extraction_status ??
                        'Unavailable'}
                    </p>
                  </section>

                  {/* SELECTED PAGE METRICS */}

                  <section>
                    <SectionHeader
                      title="Product evidence summary"
                      description="These metrics describe the selected page and selected extraction source, not the entire audit."
                    />

                    <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 xl:grid-cols-4">
                      <MetricCard
                        label="Product entities"
                        value={formatNumber(
                          productSummary.total,
                        )}
                        description="Product schema entities detected on this page."
                        icon={<Package size={19} />}
                      />

                      <MetricCard
                        label="Offers"
                        value={formatNumber(
                          allOffers.length,
                        )}
                        description="Offer and AggregateOffer observations."
                        icon={<CircleDollarSign size={19} />}
                      />

                      <MetricCard
                        label="Product identifiers"
                        value={formatNumber(
                          productSummary.withIdentifiers,
                        )}
                        description="Products with SKU, GTIN, MPN or product identifier."
                        icon={<Barcode size={19} />}
                      />

                      <MetricCard
                        label="Breadcrumb lists"
                        value={formatNumber(
                          breadcrumbs.length,
                        )}
                        description="BreadcrumbList entities extracted on this page."
                        icon={<Boxes size={19} />}
                      />
                    </div>
                  </section>

                  {/* PRODUCT METADATA COVERAGE */}

                  <section className="rounded-xl border border-slate-200 p-4">
                    <SectionHeader
                      title="Product metadata observations"
                      description="Coverage of selected-page Product entities."
                    />

                    <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 xl:grid-cols-4">
                      {[
                        [
                          'Product names',
                          productSummary.withName,
                        ],
                        [
                          'SKUs',
                          productSummary.withSku,
                        ],
                        [
                          'Brands',
                          productSummary.withBrand,
                        ],
                        [
                          'Images',
                          productSummary.withImages,
                        ],
                        [
                          'Offers',
                          productSummary.withOffers,
                        ],
                        [
                          'Prices',
                          productSummary.withPrices,
                        ],
                        [
                          'Availability',
                          productSummary.withAvailability,
                        ],
                        [
                          'Ratings',
                          productSummary.withRating,
                        ],
                      ].map(([label, value]) => (
                        <div
                          key={String(label)}
                          className="rounded-lg bg-slate-50 p-3"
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
                        Ecommerce evidence inspector
                      </h3>

                      <div className="mt-4 flex gap-2 overflow-x-auto pb-1">
                        {([
                          ['overview', 'Overview'],
                          ['products', 'Products'],
                          ['offers', 'Offers & prices'],
                          ['identifiers', 'Identifiers'],
                          ['ratings', 'Ratings & reviews'],
                          ['breadcrumbs', 'Breadcrumbs'],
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

                      {/* OVERVIEW */}

                      {activeTab === 'overview' && (
                        <>
                          <section>
                            <SectionHeader
                              title="Detected products"
                            />

                            {activeProducts.length === 0 ? (
                              <EmptyState
                                title="No Product entities detected"
                                description="The selected extraction source returned no supported Product, ProductGroup or related product entities. This does not prove that the page is not an ecommerce page."
                                icon={<ShoppingBag size={22} />}
                              />
                            ) : (
                              <div className="space-y-3">
                                {activeProducts.map(
                                  (product, index) => (
                                    <ProductCard
                                      key={
                                        product.entity.entity_id ??
                                        `${product.type}-${index}`
                                      }
                                      product={product}
                                    />
                                  ),
                                )}
                              </div>
                            )}
                          </section>

                          <section>
                            <SectionHeader
                              title="Structured-data formats"
                              description="Markup block counts returned by the schema extractor."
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

                          <section>
                            <SectionHeader
                              title="Commerce-related schema types"
                            />

                            {schemaEntities.length === 0 ? (
                              <EmptyState
                                title="No schema entities"
                                description="No structured-data entities were returned by this extraction source."
                              />
                            ) : (
                              <div className="flex flex-wrap gap-2">
                                {[
                                  ...new Set(
                                    schemaEntities.flatMap(
                                      (entity) =>
                                        getArray<string>(
                                          entity.schema_types,
                                        ).map(
                                          getSchemaTypeName,
                                        ),
                                    ),
                                  ),
                                ].map((type) => (
                                  <span
                                    key={type}
                                    className="rounded-full bg-slate-100 px-3 py-1.5 text-[10px] font-semibold text-slate-600"
                                  >
                                    {type}
                                  </span>
                                ))}
                              </div>
                            )}
                          </section>
                        </>
                      )}

                      {/* PRODUCTS */}

                      {activeTab === 'products' && (
                        <section>
                          <SectionHeader
                            title="Product entities"
                            description="Search and inspect product names, descriptions, brands, images and product identifiers."
                          />

                          <div className="mb-4 flex flex-col gap-3 sm:flex-row">
                            <div className="relative flex-1">
                              <Search
                                size={14}
                                className="absolute left-3 top-1/2 -translate-y-1/2 text-slate-400"
                              />

                              <input
                                type="search"
                                value={productSearch}
                                onChange={(event) =>
                                  setProductSearch(
                                    event.target.value,
                                  )
                                }
                                placeholder="Search product, SKU, brand or GTIN..."
                                className="h-9 w-full rounded-lg border border-slate-200 pl-9 pr-3 text-xs outline-none focus:border-blue-400"
                              />
                            </div>

                            <span className="flex h-9 items-center rounded-lg border border-slate-200 px-3 text-[10px] text-slate-500">
                              {filteredProducts.length}
                              {' '}of {activeProducts.length}
                            </span>
                          </div>

                          {filteredProducts.length === 0 ? (
                            <EmptyState
                              title="No matching products"
                              description={
                                activeProducts.length === 0
                                  ? 'No product entities are available in this extraction source.'
                                  : 'Try another search term.'
                              }
                            />
                          ) : (
                            <div className="space-y-3">
                              {filteredProducts.map(
                                (product, index) => (
                                  <ProductCard
                                    key={
                                      product.entity.entity_id ??
                                      `${product.type}-${index}`
                                    }
                                    product={product}
                                  />
                                ),
                              )}
                            </div>
                          )}
                        </section>
                      )}

                      {/* OFFERS */}

                      {activeTab === 'offers' && (
                        <section>
                          <SectionHeader
                            title="Product offers and pricing"
                            description="Inspect Offer and AggregateOffer values exactly as exposed in structured data."
                          />

                          {allOffers.length === 0 ? (
                            <EmptyState
                              title="No product offers detected"
                              description="The selected source did not expose offers for the detected Product entities."
                              icon={<CircleDollarSign size={22} />}
                            />
                          ) : (
                            <div className="space-y-3">
                              {allOffers.map(
                                ({ product, offer }, index) => (
                                  <OfferCard
                                    key={`${product.entity.entity_id ?? product.name}-${index}`}
                                    product={product}
                                    offer={offer}
                                  />
                                ),
                              )}
                            </div>
                          )}

                          <div className="mt-5 rounded-lg border border-blue-100 bg-blue-50/50 p-4">
                            <p className="text-[10px] leading-5 text-blue-800">
                              Prices and availability are
                              structured-data observations.
                              They are not live inventory
                              or checkout verification.
                            </p>
                          </div>
                        </section>
                      )}

                      {/* IDENTIFIERS */}

                      {activeTab === 'identifiers' && (
                        <section>
                          <SectionHeader
                            title="Product identifiers"
                            description="Inspect product identifiers returned by structured data."
                          />

                          {activeProducts.length === 0 ? (
                            <EmptyState
                              title="No product identifiers"
                              description="No product entities were returned by the selected extraction source."
                            />
                          ) : (
                            <div className="overflow-x-auto rounded-lg border border-slate-200">
                              <table className="w-full min-w-[750px] text-left">
                                <thead className="bg-slate-50">
                                  <tr>
                                    {[
                                      'Product',
                                      'SKU',
                                      'Product ID',
                                      'GTIN',
                                      'MPN',
                                      'Brand',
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
                                  {activeProducts.map(
                                    (product, index) => (
                                      <tr
                                        key={
                                          product.entity.entity_id ??
                                          index
                                        }
                                      >
                                        <td className="max-w-52 break-words px-4 py-3 text-xs font-semibold text-slate-700">
                                          {product.name ??
                                            'Unavailable'}
                                        </td>

                                        <td className="px-4 py-3 text-xs text-slate-600">
                                          {product.sku ?? '—'}
                                        </td>

                                        <td className="px-4 py-3 text-xs text-slate-600">
                                          {product.productId ?? '—'}
                                        </td>

                                        <td className="px-4 py-3 text-xs text-slate-600">
                                          {product.gtin ?? '—'}
                                        </td>

                                        <td className="px-4 py-3 text-xs text-slate-600">
                                          {product.mpn ?? '—'}
                                        </td>

                                        <td className="px-4 py-3 text-xs text-slate-600">
                                          {product.brand ?? '—'}
                                        </td>
                                      </tr>
                                    ),
                                  )}
                                </tbody>
                              </table>
                            </div>
                          )}
                        </section>
                      )}

                      {/* RATINGS */}

                      {activeTab === 'ratings' && (
                        <section>
                          <SectionHeader
                            title="Ratings and reviews"
                            description="Review AggregateRating and Review observations from product structured data."
                          />

                          {activeProducts.length === 0 ? (
                            <EmptyState
                              title="No product rating evidence"
                              description="No product entities were returned by the selected extraction source."
                            />
                          ) : (
                            <div className="space-y-3">
                              {activeProducts.map(
                                (product, index) => (
                                  <article
                                    key={
                                      product.entity.entity_id ??
                                      index
                                    }
                                    className="rounded-xl border border-slate-200 p-4"
                                  >
                                    <h3 className="text-xs font-semibold text-slate-800">
                                      {product.name ??
                                        'Unnamed product'}
                                    </h3>

                                    <div className="mt-3 grid grid-cols-2 gap-3 sm:grid-cols-4">
                                      <DataValue
                                        label="Rating value"
                                        value={product.ratingValue}
                                      />

                                      <DataValue
                                        label="Rating count"
                                        value={product.ratingCount}
                                      />

                                      <DataValue
                                        label="Review count"
                                        value={product.reviewCount}
                                      />

                                      <DataValue
                                        label="Rating range"
                                        value={
                                          product.bestRating ||
                                          product.worstRating
                                            ? `${product.worstRating ?? '1'} – ${product.bestRating ?? '5'}`
                                            : null
                                        }
                                      />
                                    </div>

                                    <div className="mt-3 flex items-center gap-2">
                                      <Star
                                        size={14}
                                        className="text-amber-500"
                                      />

                                      <span className="text-[10px] text-slate-500">
                                        {product.reviews.length}
                                        {' '}review entities
                                      </span>
                                    </div>

                                    {product.reviews.length > 0 && (
                                      <div className="mt-3 space-y-2">
                                        {product.reviews.map(
                                          (review, reviewIndex) => (
                                            <p
                                              key={`${review}-${reviewIndex}`}
                                              className="break-words rounded-lg bg-slate-50 p-3 text-[10px] text-slate-600"
                                            >
                                              {review}
                                            </p>
                                          ),
                                        )}
                                      </div>
                                    )}
                                  </article>
                                ),
                              )}
                            </div>
                          )}
                        </section>
                      )}

                      {/* BREADCRUMBS */}

                      {activeTab === 'breadcrumbs' && (
                        <section>
                          <SectionHeader
                            title="Breadcrumb structured data"
                            description="Inspect BreadcrumbList entities and their ordered ListItem observations."
                          />

                          {breadcrumbs.length === 0 ? (
                            <EmptyState
                              title="No BreadcrumbList entities"
                              description="The selected extraction source did not return a supported BreadcrumbList entity."
                            />
                          ) : (
                            <div className="space-y-4">
                              {breadcrumbs.map(
                                (entity, index) => {
                                  const items =
                                    getBreadcrumbItems(entity);

                                  return (
                                    <article
                                      key={
                                        entity.entity_id ??
                                        index
                                      }
                                      className="rounded-xl border border-slate-200 p-4"
                                    >
                                      <div className="flex flex-wrap items-center justify-between gap-2">
                                        <h3 className="text-xs font-semibold text-slate-800">
                                          Breadcrumb list {index + 1}
                                        </h3>

                                        <span className="text-[10px] text-slate-400">
                                          {items.length} items
                                        </span>
                                      </div>

                                      {items.length === 0 ? (
                                        <p className="mt-3 text-xs text-slate-400">
                                          No ListItem entries were
                                          available in the returned
                                          entity.
                                        </p>
                                      ) : (
                                        <div className="mt-4 space-y-2">
                                          {items.map(
                                            (item, itemIndex) => (
                                              <div
                                                key={itemIndex}
                                                className="flex flex-wrap items-center gap-3 rounded-lg bg-slate-50 p-3"
                                              >
                                                <span className="flex h-6 w-6 shrink-0 items-center justify-center rounded-full bg-blue-100 text-[10px] font-semibold text-blue-700">
                                                  {item.position ??
                                                    itemIndex + 1}
                                                </span>

                                                <div className="min-w-0 flex-1">
                                                  <p className="break-words text-xs font-semibold text-slate-700">
                                                    {item.name}
                                                  </p>

                                                  {item.url && (
                                                    <p className="mt-1 break-all text-[10px] text-slate-500">
                                                      {item.url}
                                                    </p>
                                                  )}
                                                </div>
                                              </div>
                                            ),
                                          )}
                                        </div>
                                      )}

                                      <details className="mt-4">
                                        <summary className="cursor-pointer text-[10px] font-semibold text-blue-700">
                                          View breadcrumb entity
                                        </summary>

                                        <pre className="mt-3 max-h-72 overflow-auto whitespace-pre-wrap break-all rounded-lg bg-slate-950 p-3 font-mono text-[10px] leading-5 text-slate-100">
                                          {safeJson(
                                            entity.normalized_entity ??
                                            entity.raw_entity,
                                          )}
                                        </pre>
                                      </details>
                                    </article>
                                  );
                                },
                              )}
                            </div>
                          )}
                        </section>
                      )}

                      {/* DIAGNOSTICS */}

                      {activeTab === 'diagnostics' && (
                        <section>
                          <SectionHeader
                            title="Ecommerce extraction diagnostics"
                            description="Structured-data parsing and extraction diagnostics returned by the backend."
                          />

                          {diagnostics.length === 0 ? (
                            <EmptyState
                              title="No schema diagnostics returned"
                              description="The selected source returned no structured-data diagnostic records. This does not independently establish that product markup is complete or valid for search features."
                            />
                          ) : (
                            <div className="space-y-3">
                              {diagnostics.map(
                                (diagnostic, index) => (
                                  <DiagnosticCard
                                    key={
                                      diagnostic.diagnostic_id ??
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

                      {/* RAW EVIDENCE */}

                      {activeTab === 'evidence' && (
                        <div className="space-y-5">
                          <section>
                            <SectionHeader
                              title="Complete schema extraction result"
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

                  {/* PAGE-LEVEL DIAGNOSTICS */}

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

          {/* PLATFORM INTEGRATION NOTICE */}

          <section className="rounded-xl border border-amber-200 bg-amber-50/60 p-4">
            <div className="flex items-start gap-3">
              <AlertTriangle
                size={17}
                className="mt-0.5 shrink-0 text-amber-700"
              />

              <div>
                <h3 className="text-xs font-semibold text-amber-900">
                  Platform adapter integration remains
                </h3>

                <p className="mt-1 text-[11px] leading-5 text-amber-800">
                  WooCommerce and Shopify adapter
                  implementations exist in the
                  backend. However, the current
                  canonical page extraction pipeline
                  does not register them as standard
                  extractors. Their HTML-derived
                  product observations therefore
                  require integration before they
                  can be presented as complete
                  platform-specific audit results.
                </p>
              </div>
            </div>
          </section>
        </>
      )}

      {/* FOOTER */}

      <footer className="flex flex-wrap items-center justify-between gap-3 border-t border-slate-200 pt-4">
        <div className="flex items-center gap-2 text-[10px] text-slate-400">
          <ShoppingBag size={13} />

          Ecommerce · Products · Offers · Structured data
        </div>

        <span className="text-[10px] text-slate-400">
          SEO Auditor · Ecommerce
        </span>
      </footer>
    </main>
  );
}

export default EcommercePage;
