
/**
 * SEO Auditor - Frontend API Contracts
 *
 * Central TypeScript definitions for communication between
 * the React dashboard and the local FastAPI backend.
 *
 * Backend sources:
 * - domain/common.py
 * - domain/audit.py
 * - domain/page.py
 * - domain/link.py
 * - domain/finding.py
 * - domain/diagnostic.py
 * - domain/extraction.py
 * - api/routes/*.py
 *
 * Design principles:
 * - Keep frontend contracts aligned with actual backend fields.
 * - Represent UUIDs and timezone-aware timestamps as strings.
 * - Preserve optional and unavailable extraction states.
 * - Never treat extraction failures as confirmed missing data.
 * - Keep flexible SQLite and extraction payloads safely typed.
 * - Separate SEO findings from crawler diagnostics.
 */

// ============================================================
// JSON AND COMMON TYPES
// ============================================================

export type UUID = string;

export type ISODateTime = string;

export type JsonPrimitive =
  | string
  | number
  | boolean
  | null;

export type JsonValue =
  | JsonPrimitive
  | JsonObject
  | JsonValue[];

export interface JsonObject {
  [key: string]: JsonValue;
}

/**
 * Flexible backend record.
 *
 * Use this where an API endpoint intentionally returns
 * database or extraction payloads without a fixed schema.
 */
export type UnknownRecord = Record<string, unknown>;

// ============================================================
// SHARED DOMAIN ENUMS
// ============================================================

export type ExtractionState =
  | 'present'
  | 'missing'
  | 'empty'
  | 'not_checked'
  | 'not_available'
  | 'fetch_failed'
  | 'parse_failed'
  | 'blocked'
  | 'not_applicable';

export type SourceType =
  | 'http_response'
  | 'raw_html'
  | 'rendered_html'
  | 'http_header'
  | 'dom'
  | 'structured_data'
  | 'platform_adapter'
  | 'custom_extraction'
  | 'manual'
  | 'unknown';

export type Severity =
  | 'critical'
  | 'high'
  | 'medium'
  | 'low'
  | 'info';

export type FindingType =
  | 'confirmed_issue'
  | 'opportunity'
  | 'observation'
  | 'informational'
  | 'diagnostic'
  | 'unverified';

export type LifecycleStatus =
  | 'open'
  | 'in_progress'
  | 'resolved'
  | 'ignored';

export type AuditStatus =
  | 'pending'
  | 'running'
  | 'paused'
  | 'completed'
  | 'failed'
  | 'cancelled'
  | 'created'
  | 'queued'
  | 'crawling'
  | 'analyzing';

// ============================================================
// SHARED SOURCE PROVENANCE
// ============================================================

export interface SourceProvenance {
  source_type: SourceType;
  source_url?: string | null;
  method?: string | null;
  selector?: string | null;
  captured_at: ISODateTime;
  evidence_ref?: string | null;
  details: Record<string, string | number | boolean | null>;
}

// ============================================================
// AUDIT CONTRACTS
// ============================================================

/**
 * Coverage statistics defined by domain/audit.py.
 *
 * These describe crawl coverage, not SEO issue counts.
 */
export interface AuditCoverageSummary {
  discovered_urls: number;
  requested_urls: number;
  fetched_pages: number;
  rendered_pages: number;
  failed_pages: number;
  skipped_urls: number;
  completed_pages: number;
  indexable_pages: number;
  non_indexable_pages: number;
}

/**
 * Audit representation returned by the FastAPI routes.
 *
 * This is deliberately different from AuditRecord because
 * the API response uses fields such as normalized_site,
 * coverage, archived and database.
 */
export interface AuditRecord {
  audit_id: UUID;
  target: string;
  normalized_site?: string | null;
  status: AuditStatus | string;
  created_at?: ISODateTime | null;
  started_at?: ISODateTime | null;
  completed_at?: ISODateTime | null;
  updated_at?: ISODateTime | null;
  configuration: UnknownRecord;
  coverage: Partial<AuditCoverageSummary> & UnknownRecord;
  metadata: UnknownRecord;
  archived: boolean;
  database: string;
  manifest?: UnknownRecord;
}

export interface AuditCreateRequest {
  target: string;
  configuration?: UnknownRecord;
  metadata?: UnknownRecord;
}

export interface AuditStartRequest {
  options?: UnknownRecord;
}

export interface AuditListResponse {
  items: AuditRecord[];
  total: number;
  limit: number;
  offset: number;
  has_more: boolean;
}

export interface AuditCreateResponse {
  message: string;
  audit: AuditRecord;
}

export interface AuditDetailResponse {
  audit: AuditRecord;
}

export interface AuditActionResponse {
  message: string;
  audit_id: UUID;
  status: string;
  result: unknown;
}

// ============================================================
// PAGINATION CONTRACTS
// ============================================================

/**
 * Shared pagination structure used by the API list endpoints.
 */
export interface PaginatedResponse<T> {
  items: T[];
  total: number;
  limit: number;
  offset: number;
  has_more: boolean;
}

export interface AuditPaginatedResponse<T>
  extends PaginatedResponse<T> {
  audit_id: UUID;
}

export interface FilteredPaginatedResponse<T>
  extends AuditPaginatedResponse<T> {
  filters?: UnknownRecord;
  sorting?: UnknownRecord;
}

// ============================================================
// PAGE CONTRACTS
// ============================================================

export type PageType =
  | 'homepage'
  | 'category'
  | 'product'
  | 'product_listing'
  | 'article'
  | 'blog'
  | 'landing_page'
  | 'service'
  | 'search_results'
  | 'pagination'
  | 'document'
  | 'utility'
  | 'other'
  | 'unknown';

export interface PageHTTPResponse {
  status_code?: number | null;
  status_reason?: string | null;
  content_type?: string | null;
  content_encoding?: string | null;
  response_bytes?: number | null;
  content_length_header?: string | null;
  headers: Record<string, string>;
  ttfb_ms?: number | null;
  total_time_ms?: number | null;
  redirect_count: number;
  redirect_chain: string[];
  fetch_method?: string | null;
  rendered: boolean;
  source_html_available: boolean;
  rendered_dom_available: boolean;
}

export interface PageSnapshotReference {
  relative_path: string;
  sha256?: string | null;
  size_bytes?: number | null;
  media_type?: string | null;
  captured_at: ISODateTime;
}

export interface PageSnapshotReferences {
  raw_html?: PageSnapshotReference | null;
  rendered_html?: PageSnapshotReference | null;
  screenshot?: PageSnapshotReference | null;
  extracted_content?: PageSnapshotReference | null;
}

/**
 * Compact page representation returned by GET /pages.
 */
export interface PageSummary {
  page_id: UUID;
  audit_id: UUID;
  requested_url: string;
  normalized_url?: string | null;
  final_url?: string | null;
  canonical_url?: string | null;
  page_type?: PageType | string | null;
  page_type_confidence?: number | null;
  http_status?: number | null;
  content_type?: string | null;
  response_bytes?: number | null;
  response_time_ms?: number | null;
  depth?: number | null;
  indexability?: string | null;
  is_indexable?: boolean | null;
  canonical_state?: ExtractionState | string | null;
  extraction_state?: ExtractionState | string | null;
  title?: string | null;
  meta_description?: string | null;
  h1?: string | null;
  word_count?: number | null;
  first_seen_at?: ISODateTime | null;
  fetched_at?: ISODateTime | null;
  created_at?: ISODateTime | null;
  updated_at?: ISODateTime | null;
}

export interface PageListResponse
  extends FilteredPaginatedResponse<PageSummary> {}

/**
 * Full canonical page record.
 *
 * Some additional fields are preserved in the database payload.
 * They are not all guaranteed to be present in every response.
 */
export interface PageRecord extends UnknownRecord {
  page_id: UUID;
  audit_id: UUID;
  requested_url: string;
  normalized_url?: string | null;
  final_url?: string | null;
  depth?: number;
  discovery_sources?: string[];
  discovery_evidence?: SourceProvenance[];
  page_type?: PageType | string;
  page_type_confidence?: number | null;
  fetch_state?: ExtractionState;
  http_response?: PageHTTPResponse;
  canonical_url?: string | null;
  canonical_state?: ExtractionState;
  is_indexable?: boolean | null;
  indexability_state?: ExtractionState;
  indexability_reasons?: string[];
  extraction_state?: ExtractionState;
  extraction_states?: Record<string, ExtractionState>;
  extraction_results?: UnknownRecord;
  extractor_statuses?: UnknownRecord[];
  snapshots?: PageSnapshotReferences;
  metadata?: UnknownRecord;
  diagnostics?: UnknownRecord[];
}

export interface PageDetailResponse {
  audit_id: UUID;
  page: PageRecord;
}

export interface PageProfileResponse {
  audit_id: UUID;
  page_id: UUID;
  profile: PageRecord;
}

export interface PageContentData extends UnknownRecord {
  title?: string | null;
  meta_description?: string | null;
  h1?: string | null;
  word_count?: number | null;
  content_snapshot?: unknown;
  content_references?: unknown;
  extracted_content_path?: string | null;
  extraction_results?: UnknownRecord;
  extraction_summary?: UnknownRecord;
  source_results?: UnknownRecord;
  rendered_results?: UnknownRecord;
  extraction_state?: ExtractionState;
  extraction_states?: Record<string, ExtractionState>;
  diagnostics?: UnknownRecord[];
}

export interface PageContentResponse {
  audit_id: UUID;
  page_id: UUID;
  requested_url?: string | null;
  content: PageContentData;
}

export type HtmlEvidenceKind = 'source' | 'rendered';

/**
 * The HTML evidence endpoint returns a FileResponse,
 * not a JSON object. Its response body is HTML text.
 */
export type HtmlEvidenceResponse = string;

// ============================================================
// LINK CONTRACTS
// ============================================================

export interface LinkOccurrenceRecord extends UnknownRecord {
  link_id: UUID;
  audit_id?: UUID | null;
  occurrence: number;
  source_page_id?: UUID | string | null;
  source_page_url?: string | null;
  raw_href?: string | null;
  resolved_url?: string | null;
  normalized_url?: string | null;
  destination_page_id?: UUID | string | null;
  destination_status?: number | null;
  destination_final_url?: string | null;
  destination_redirect_count?: number | null;
  destination_status_state?: string;
  source?: string;
  link_type?: string;
  scope?: string;
  is_internal?: boolean | null;
  is_external?: boolean | null;
  dom_path?: string;
  element_type?: string;
  placement?: string;
  hidden?: boolean;
  raw_anchor_text?: string;
  anchor_text?: string;
  anchor_text_length?: number;
  anchor_word_count?: number;
  empty_anchor_text?: boolean;
  missing_href?: boolean;
  aria_label?: string | null;
  title?: string | null;
  target?: string | null;
  rel_tokens?: string[];
  follow?: boolean;
  nofollow?: boolean;
  sponsored?: boolean;
  ugc?: boolean;
  attributes?: UnknownRecord;
  hreflang?: string | null;
  image_anchor?: boolean;
  image_count?: number;
  image_alt_values?: string[];
  image_alt_missing_count?: number;
  is_crawlable_http?: boolean;
  is_navigable?: boolean;
  resolution_error?: string | null;
  duplicate?: boolean;
  duplicate_group_id?: string | null;
  extracted_at?: ISODateTime;
}

export interface LinkListResponse
  extends FilteredPaginatedResponse<LinkOccurrenceRecord> {}

export interface LinkDetailResponse {
  audit_id: UUID;
  link: LinkOccurrenceRecord;
}

export interface LinkPageListResponse
  extends AuditPaginatedResponse<LinkOccurrenceRecord> {
  source_page_id?: UUID;
  destination_page_id?: UUID;
}

export interface AnchorTextSummaryItem extends UnknownRecord {
  anchor_text?: string;
  occurrence_count?: number;
  source_page_count?: number;
  destination_count?: number;
  source_page_ids?: UUID[];
  destination_urls?: string[];
}

export interface AnchorTextSummaryResponse {
  audit_id: UUID;
  items: AnchorTextSummaryItem[];
  total: number;
  filters: {
    destination_page_id?: UUID | null;
    destination_url?: string | null;
  };
}

// ============================================================
// FINDING CONTRACTS
// ============================================================

export interface FindingEvidence {
  evidence_id: UUID;
  source_type: SourceType;
  source_url?: string | null;
  field_path?: string | null;
  selector?: string | null;
  excerpt?: string | null;
  observed_value?: unknown;
  expected_value?: unknown;
  evidence_ref?: string | null;
  captured_at: ISODateTime;
  details: UnknownRecord;
}

export interface FindingRecord extends UnknownRecord {
  finding_id: UUID;
  audit_id: UUID;
  fingerprint?: string | null;
  rule_id: string;
  category_id: string;
  finding_type: FindingType;
  severity: Severity;
  priority?: number | null;
  entity_type: string;
  entity_id?: UUID | string | null;
  page_id?: UUID | null;
  url?: string | null;
  title: string;
  description?: string | null;
  observed_value?: unknown;
  expected_value?: unknown;
  evidence: FindingEvidence[];
  why_it_matters: string;
  recommended_action?: string | null;
  confidence: number;
  status: LifecycleStatus;
  first_seen_at: ISODateTime;
  last_seen_at: ISODateTime;
  created_at: ISODateTime;
  updated_at: ISODateTime;
  resolved_at?: ISODateTime | null;
  source_module?: string | null;
  tags: string[];
  metadata: UnknownRecord;
}

export interface FindingListResponse
  extends FilteredPaginatedResponse<FindingRecord> {}

export interface FindingDetailResponse {
  audit_id: UUID;
  finding: FindingRecord;
}

export interface FindingSummary {
  audit_id: UUID;
  total: number;
  confirmed_issues: number;
  observations: number;
  opportunities: number;
  informational: number;
  diagnostics: number;
  unverified: number;
  by_type: Record<string, number>;
  by_severity: Record<string, number>;
  by_status: Record<string, number>;
}

export interface FindingStatusUpdateRequest {
  status: LifecycleStatus;
  status_note?: string | null;
}

export interface FindingStatusUpdateResponse {
  message: string;
  audit_id: UUID;
  finding: FindingRecord;
}

export interface ConfirmedIssuesResponse
  extends AuditPaginatedResponse<FindingRecord> {
  classification: string;
  filters: UnknownRecord;
}

// ============================================================
// DIAGNOSTIC CONTRACTS
// ============================================================

export type DiagnosticSeverity =
  | 'critical'
  | 'error'
  | 'warning'
  | 'info'
  | 'unknown';

export type DiagnosticStatus =
  | 'open'
  | 'acknowledged'
  | 'resolved'
  | 'ignored';

export interface DiagnosticRecord extends UnknownRecord {
  diagnostic_id: string;
  audit_id?: UUID | null;
  crawl_id?: string | null;
  page_id?: UUID | string | null;
  resource_id?: string | null;
  url?: string | null;
  category: string;
  code: string;
  severity: DiagnosticSeverity;
  stage: string;
  operation_outcome: string;
  status: DiagnosticStatus | string;
  title: string;
  message: string;
  source?: string | null;
  extractor?: string | null;
  error_type?: string | null;
  retryable?: boolean | null;
  partial: boolean;
  blocked: boolean;
  first_seen_at: ISODateTime;
  last_seen_at: ISODateTime;
  occurrence_count: number;
  details: UnknownRecord;
  evidence: UnknownRecord;
  tags: string[];
}

export interface DiagnosticListResponse
  extends FilteredPaginatedResponse<DiagnosticRecord> {}

export interface DiagnosticDetailResponse {
  audit_id: UUID;
  diagnostic: DiagnosticRecord;
}

export interface DiagnosticSummary {
  audit_id: UUID;
  total: number;
  blocked: number;
  partial: number;
  retryable: number;
  by_severity: Record<string, number>;
  by_category: Record<string, number>;
  by_stage: Record<string, number>;
  by_status: Record<string, number>;
  by_outcome: Record<string, number>;
}

export interface DiagnosticStatusUpdateRequest {
  status: string;
}

export interface DiagnosticStatusUpdateResponse {
  message: string;
  audit_id: UUID;
  diagnostic: DiagnosticRecord;
}

// ============================================================
// RESOURCE AND IMAGE CONTRACTS
// ============================================================

/**
 * Resource and image endpoints currently return records
 * assembled from SQLite resource tables and JSON payloads.
 *
 * Their exact columns can vary by resource type, so the
 * shared record deliberately preserves unknown properties.
 */
export interface ResourceRecord extends UnknownRecord {
  resource_id?: string;
  audit_id?: UUID;
  url?: string;
  normalized_url?: string;
  resource_type?: string;
  mime_type?: string | null;
  status_code?: number | null;
  file_size_bytes?: number | null;
}

export interface ImageRecord extends ResourceRecord {
  image_id?: string;
  src?: string;
  alt?: string | null;
  width?: number | null;
  height?: number | null;
}

export interface ResourceListResponse
  extends FilteredPaginatedResponse<ResourceRecord> {}

export interface ImageListResponse
  extends AuditPaginatedResponse<ImageRecord> {}

export interface ResourceDetailResponse {
  audit_id: UUID;
  resource: ResourceRecord;
  relationship_count?: number;
}

export interface ImageDetailResponse {
  audit_id: UUID;
  image: ImageRecord;
}

// ============================================================
// GLOBAL SEARCH CONTRACTS
// ============================================================

export type SearchEntityType =
  | 'page'
  | 'finding'
  | 'diagnostic'
  | 'resource'
  | 'link'
  | string;

export interface SearchResultItem {
  entity_type: SearchEntityType;
  entity_id: string;
  title?: string | null;
  description?: string | null;
  url?: string | null;
  category?: string | null;
  severity?: string | null;
  created_at?: ISODateTime | null;
  relevance?: number;
}

export interface SearchResponse
  extends AuditPaginatedResponse<SearchResultItem> {
  query: string;
  total_by_type: Record<string, number>;
}

// ============================================================
// EXPORT CONTRACTS
// ============================================================

export type ExportFormat =
  | 'csv'
  | 'xlsx'
  | 'zip'
  | 'docx'
  | 'pdf';

/**
 * Currently enabled by the API implementation.
 *
 * DOCX and PDF are reserved in the endpoint but may return
 * HTTP 501 until their API integration is enabled.
 */
export type CurrentlyAvailableExportFormat =
  | 'csv'
  | 'xlsx'
  | 'zip';

export interface ExportCreateRequest {
  format: ExportFormat;
  datasets?: string[];
  include_empty_datasets?: boolean;
}

export interface ExportRecord extends UnknownRecord {
  export_id: string;
  audit_id: UUID;
  target?: string;
  format: ExportFormat;
  created_at: ISODateTime;
  completed_at?: ISODateTime | null;
  status: string;
  file_name?: string;
  file_size_bytes?: number;
  datasets?: string[];
  record_counts?: Record<string, number>;
  download_path?: string;
}

export interface ExportCreateResponse {
  message: string;
  export: ExportRecord;
}

export interface ExportListResponse
  extends AuditPaginatedResponse<ExportRecord> {}

export interface ExportDetailResponse {
  audit_id: UUID;
  export: ExportRecord;
}

// ============================================================
// SETTINGS CONTRACTS
// ============================================================

export type AuditSettings = Record<string, JsonValue>;

export interface AuditSettingsResponse {
  audit_id: UUID;
  target: string;
  settings: AuditSettings;
  overrides: UnknownRecord;
  updated_at?: ISODateTime | null;
  archived: boolean;
}

export interface SettingsUpdateRequest {
  settings: Record<string, unknown>;
}

export interface SettingsUpdateResponse {
  message: string;
  audit_id: UUID;
  target: string;
  settings: AuditSettings;
  overrides: UnknownRecord;
  updated_at?: ISODateTime | null;
}

export interface SettingSchemaEntry {
  schema: UnknownRecord;
  default: unknown;
}

export interface AuditSettingsSchemaResponse {
  audit_id: UUID;
  settings: Record<string, SettingSchemaEntry>;
  editable_setting_count: number;
}

// ============================================================
// COMMON API ERROR CONTRACT
// ============================================================

export interface ApiErrorResponse {
  detail?: unknown;
  message?: string;
  [key: string]: unknown;
}

// ============================================================
// API QUERY CONTRACTS
// ============================================================

export type ApiQueryValue =
  | string
  | number
  | boolean
  | null
  | undefined
  | readonly (string | number | boolean)[];

export type ApiQueryParams = Record<string, ApiQueryValue>;

// ============================================================
// OPTIONAL API RESPONSE HELPERS
// ============================================================

export interface ApiMessageResponse {
  message: string;
}

export interface ApiHealthResponse {
  status?: string;
  version?: string;
  [key: string]: unknown;
}
