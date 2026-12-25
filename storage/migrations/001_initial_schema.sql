
-- ============================================================
-- SEO AUDITOR
-- INITIAL NORMALIZED SQLITE DATABASE SCHEMA
--
-- Migration: 001
-- File: storage/migrations/001_initial_schema.sql
--
-- SQLite is the authoritative structured audit store.
-- Large HTML, screenshots and content files stay outside
-- SQLite. Their paths and checksums are stored in evidence_assets.
-- ============================================================


-- ============================================================
-- 1. AUDITS
-- ============================================================

CREATE TABLE IF NOT EXISTS audits (

    audit_id TEXT PRIMARY KEY,

    target TEXT NOT NULL,

    normalized_site TEXT,

    created_at TEXT NOT NULL,

    started_at TEXT,

    completed_at TEXT,

    status TEXT NOT NULL DEFAULT 'created',

    app_version TEXT,

    schema_version INTEGER NOT NULL DEFAULT 1
        CHECK (schema_version >= 0),

    configuration_json TEXT NOT NULL DEFAULT '{}',

    coverage_json TEXT NOT NULL DEFAULT '{}',

    metadata_json TEXT NOT NULL DEFAULT '{}',

    archived INTEGER NOT NULL DEFAULT 0
        CHECK (archived IN (0, 1)),

    archived_at TEXT,

    created_by TEXT,

    updated_at TEXT
);


-- ============================================================
-- 2. PAGES
-- ============================================================

CREATE TABLE IF NOT EXISTS pages (

    page_id TEXT PRIMARY KEY,

    audit_id TEXT NOT NULL,

    requested_url TEXT NOT NULL,

    normalized_url TEXT,

    final_url TEXT,

    canonical_url TEXT,

    depth INTEGER NOT NULL DEFAULT 0
        CHECK (depth >= 0),

    discovery_sources_json TEXT NOT NULL DEFAULT '[]',

    page_type TEXT,

    page_type_confidence REAL
        CHECK (
            page_type_confidence IS NULL
            OR (
                page_type_confidence >= 0
                AND page_type_confidence <= 1
            )
        ),

    http_status INTEGER,

    content_type TEXT,

    response_bytes INTEGER
        CHECK (
            response_bytes IS NULL
            OR response_bytes >= 0
        ),

    response_time_ms REAL
        CHECK (
            response_time_ms IS NULL
            OR response_time_ms >= 0
        ),

    indexability TEXT,

    is_indexable INTEGER
        CHECK (
            is_indexable IS NULL
            OR is_indexable IN (0, 1)
        ),

    canonical_state TEXT,

    extraction_state TEXT NOT NULL DEFAULT 'not_checked',

    source_html_path TEXT,

    rendered_html_path TEXT,

    screenshot_path TEXT,

    extracted_content_path TEXT,

    title TEXT,

    meta_description TEXT,

    h1 TEXT,

    word_count INTEGER
        CHECK (
            word_count IS NULL
            OR word_count >= 0
        ),

    first_seen_at TEXT,

    fetched_at TEXT,

    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,

    updated_at TEXT,

    payload_json TEXT NOT NULL DEFAULT '{}',

    FOREIGN KEY (audit_id)
        REFERENCES audits(audit_id)
        ON DELETE CASCADE
);


-- ============================================================
-- 3. LINKS
-- ============================================================

CREATE TABLE IF NOT EXISTS links (

    link_id TEXT PRIMARY KEY,

    audit_id TEXT NOT NULL,

    source_page_id TEXT NOT NULL,

    destination_page_id TEXT,

    source_url TEXT,

    destination_url TEXT NOT NULL,

    normalized_destination_url TEXT,

    anchor_text TEXT,

    link_kind TEXT,

    rel_json TEXT NOT NULL DEFAULT '[]',

    placement TEXT,

    is_internal INTEGER
        CHECK (
            is_internal IS NULL
            OR is_internal IN (0, 1)
        ),

    nofollow INTEGER
        CHECK (
            nofollow IS NULL
            OR nofollow IN (0, 1)
        ),

    destination_status INTEGER,

    occurrence_index INTEGER NOT NULL DEFAULT 0
        CHECK (occurrence_index >= 0),

    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,

    payload_json TEXT NOT NULL DEFAULT '{}',

    FOREIGN KEY (audit_id)
        REFERENCES audits(audit_id)
        ON DELETE CASCADE,

    FOREIGN KEY (source_page_id)
        REFERENCES pages(page_id)
        ON DELETE CASCADE,

    FOREIGN KEY (destination_page_id)
        REFERENCES pages(page_id)
        ON DELETE SET NULL
);


-- ============================================================
-- 4. RESOURCES
-- ============================================================

CREATE TABLE IF NOT EXISTS resources (

    resource_id TEXT PRIMARY KEY,

    audit_id TEXT NOT NULL,

    url TEXT NOT NULL,

    normalized_url TEXT,

    host TEXT,

    resource_type TEXT,

    mime_type TEXT,

    http_status INTEGER,

    size_bytes INTEGER
        CHECK (
            size_bytes IS NULL
            OR size_bytes >= 0
        ),

    duration_ms REAL
        CHECK (
            duration_ms IS NULL
            OR duration_ms >= 0
        ),

    is_third_party INTEGER
        CHECK (
            is_third_party IS NULL
            OR is_third_party IN (0, 1)
        ),

    discovered_from_page_id TEXT,

    first_seen_at TEXT,

    payload_json TEXT NOT NULL DEFAULT '{}',

    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,

    FOREIGN KEY (audit_id)
        REFERENCES audits(audit_id)
        ON DELETE CASCADE,

    FOREIGN KEY (discovered_from_page_id)
        REFERENCES pages(page_id)
        ON DELETE SET NULL
);


-- ============================================================
-- 5. PAGE RESOURCE RELATIONSHIPS
-- ============================================================

CREATE TABLE IF NOT EXISTS page_resources (

    relationship_id TEXT PRIMARY KEY,

    audit_id TEXT NOT NULL,

    page_id TEXT NOT NULL,

    resource_id TEXT NOT NULL,

    relation_type TEXT,

    occurrence_count INTEGER NOT NULL DEFAULT 1
        CHECK (occurrence_count >= 1),

    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,

    payload_json TEXT NOT NULL DEFAULT '{}',

    FOREIGN KEY (audit_id)
        REFERENCES audits(audit_id)
        ON DELETE CASCADE,

    FOREIGN KEY (page_id)
        REFERENCES pages(page_id)
        ON DELETE CASCADE,

    FOREIGN KEY (resource_id)
        REFERENCES resources(resource_id)
        ON DELETE CASCADE
);


-- ============================================================
-- 6. IMAGES
-- ============================================================

CREATE TABLE IF NOT EXISTS images (

    image_id TEXT PRIMARY KEY,

    audit_id TEXT NOT NULL,

    page_id TEXT NOT NULL,

    image_url TEXT NOT NULL,

    normalized_url TEXT,

    alt_text TEXT,

    alt_state TEXT,

    width INTEGER
        CHECK (width IS NULL OR width >= 0),

    height INTEGER
        CHECK (height IS NULL OR height >= 0),

    image_format TEXT,

    size_bytes INTEGER
        CHECK (
            size_bytes IS NULL
            OR size_bytes >= 0
        ),

    loading TEXT,

    src_attribute TEXT,

    srcset_json TEXT NOT NULL DEFAULT '[]',

    http_status INTEGER,

    payload_json TEXT NOT NULL DEFAULT '{}',

    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,

    FOREIGN KEY (audit_id)
        REFERENCES audits(audit_id)
        ON DELETE CASCADE,

    FOREIGN KEY (page_id)
        REFERENCES pages(page_id)
        ON DELETE CASCADE
);


-- ============================================================
-- 7. STRUCTURED DATA
-- ============================================================

CREATE TABLE IF NOT EXISTS structured_data (

    structured_data_id TEXT PRIMARY KEY,

    audit_id TEXT NOT NULL,

    page_id TEXT NOT NULL,

    format TEXT,

    schema_types_json TEXT NOT NULL DEFAULT '[]',

    entity_id TEXT,

    parse_status TEXT NOT NULL DEFAULT 'not_checked',

    raw_markup TEXT,

    evidence_json TEXT NOT NULL DEFAULT '{}',

    payload_json TEXT NOT NULL DEFAULT '{}',

    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,

    FOREIGN KEY (audit_id)
        REFERENCES audits(audit_id)
        ON DELETE CASCADE,

    FOREIGN KEY (page_id)
        REFERENCES pages(page_id)
        ON DELETE CASCADE
);


-- ============================================================
-- 8. FINDINGS
-- ============================================================

CREATE TABLE IF NOT EXISTS findings (

    finding_id TEXT PRIMARY KEY,

    audit_id TEXT NOT NULL,

    rule_id TEXT,

    category TEXT,

    finding_type TEXT,

    severity TEXT,

    priority TEXT,

    status TEXT NOT NULL DEFAULT 'open',

    title TEXT NOT NULL,

    description TEXT,

    page_id TEXT,

    resource_id TEXT,

    affected_url TEXT,

    affected_entity_type TEXT,

    affected_entity_id TEXT,

    observed_value_json TEXT NOT NULL DEFAULT '{}',

    evidence_json TEXT NOT NULL DEFAULT '{}',

    rationale TEXT,

    recommendation TEXT,

    confidence REAL
        CHECK (
            confidence IS NULL
            OR (
                confidence >= 0
                AND confidence <= 1
            )
        ),

    first_seen_at TEXT,

    updated_at TEXT,

    resolved_at TEXT,

    payload_json TEXT NOT NULL DEFAULT '{}',

    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,

    FOREIGN KEY (audit_id)
        REFERENCES audits(audit_id)
        ON DELETE CASCADE,

    FOREIGN KEY (page_id)
        REFERENCES pages(page_id)
        ON DELETE SET NULL,

    FOREIGN KEY (resource_id)
        REFERENCES resources(resource_id)
        ON DELETE SET NULL
);


-- ============================================================
-- 9. DIAGNOSTICS
-- ============================================================

CREATE TABLE IF NOT EXISTS diagnostics (

    diagnostic_id TEXT PRIMARY KEY,

    audit_id TEXT NOT NULL,

    crawl_id TEXT,

    page_id TEXT,

    resource_id TEXT,

    url TEXT,

    category TEXT NOT NULL,

    code TEXT,

    severity TEXT NOT NULL,

    status TEXT NOT NULL DEFAULT 'open',

    stage TEXT NOT NULL,

    operation_outcome TEXT NOT NULL DEFAULT 'unknown',

    title TEXT NOT NULL,

    message TEXT NOT NULL,

    source TEXT,

    extractor TEXT,

    error_type TEXT,

    retryable INTEGER
        CHECK (
            retryable IS NULL
            OR retryable IN (0, 1)
        ),

    partial INTEGER NOT NULL DEFAULT 0
        CHECK (partial IN (0, 1)),

    blocked INTEGER NOT NULL DEFAULT 0
        CHECK (blocked IN (0, 1)),

    occurrence_count INTEGER NOT NULL DEFAULT 1
        CHECK (occurrence_count >= 1),

    first_seen_at TEXT,

    last_seen_at TEXT,

    details_json TEXT NOT NULL DEFAULT '{}',

    evidence_json TEXT NOT NULL DEFAULT '{}',

    tags_json TEXT NOT NULL DEFAULT '[]',

    payload_json TEXT NOT NULL DEFAULT '{}',

    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,

    FOREIGN KEY (audit_id)
        REFERENCES audits(audit_id)
        ON DELETE CASCADE,

    FOREIGN KEY (page_id)
        REFERENCES pages(page_id)
        ON DELETE SET NULL,

    FOREIGN KEY (resource_id)
        REFERENCES resources(resource_id)
        ON DELETE SET NULL
);


-- ============================================================
-- 10. CUSTOM EXTRACTIONS
-- ============================================================

CREATE TABLE IF NOT EXISTS custom_extractions (

    custom_extraction_id TEXT PRIMARY KEY,

    audit_id TEXT NOT NULL,

    page_id TEXT NOT NULL,

    rule_id TEXT,

    rule_name TEXT,

    method TEXT,

    selector TEXT,

    extracted_value_json TEXT,

    execution_status TEXT NOT NULL DEFAULT 'not_checked',

    diagnostics_json TEXT NOT NULL DEFAULT '[]',

    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,

    payload_json TEXT NOT NULL DEFAULT '{}',

    FOREIGN KEY (audit_id)
        REFERENCES audits(audit_id)
        ON DELETE CASCADE,

    FOREIGN KEY (page_id)
        REFERENCES pages(page_id)
        ON DELETE CASCADE
);


-- ============================================================
-- 11. EVIDENCE ASSETS
-- ============================================================

CREATE TABLE IF NOT EXISTS evidence_assets (

    evidence_id TEXT PRIMARY KEY,

    audit_id TEXT NOT NULL,

    page_id TEXT,

    asset_type TEXT NOT NULL,

    relative_path TEXT NOT NULL,

    sha256 TEXT,

    size_bytes INTEGER
        CHECK (
            size_bytes IS NULL
            OR size_bytes >= 0
        ),

    mime_type TEXT,

    capture_state TEXT NOT NULL DEFAULT 'not_checked',

    captured_at TEXT,

    metadata_json TEXT NOT NULL DEFAULT '{}',

    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,

    FOREIGN KEY (audit_id)
        REFERENCES audits(audit_id)
        ON DELETE CASCADE,

    FOREIGN KEY (page_id)
        REFERENCES pages(page_id)
        ON DELETE SET NULL,

    UNIQUE (audit_id, relative_path)
);


-- ============================================================
-- 12. EXTRACTION FIELDS
-- ============================================================

CREATE TABLE IF NOT EXISTS extraction_fields (

    extraction_field_id TEXT PRIMARY KEY,

    audit_id TEXT NOT NULL,

    page_id TEXT NOT NULL,

    field_name TEXT NOT NULL,

    state TEXT NOT NULL DEFAULT 'not_checked',

    value_json TEXT,

    source TEXT,

    provenance_json TEXT NOT NULL DEFAULT '[]',

    extracted_at TEXT,

    error_message TEXT,

    details_json TEXT NOT NULL DEFAULT '{}',

    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,

    FOREIGN KEY (audit_id)
        REFERENCES audits(audit_id)
        ON DELETE CASCADE,

    FOREIGN KEY (page_id)
        REFERENCES pages(page_id)
        ON DELETE CASCADE
);


-- ============================================================
-- 13. EXTRACTION DATASETS
-- ============================================================

CREATE TABLE IF NOT EXISTS extraction_datasets (

    dataset_id TEXT PRIMARY KEY,

    audit_id TEXT NOT NULL,

    page_id TEXT NOT NULL,

    extractor TEXT NOT NULL,

    source TEXT NOT NULL DEFAULT 'unknown',

    state TEXT NOT NULL DEFAULT 'not_checked',

    record_count INTEGER NOT NULL DEFAULT 0
        CHECK (record_count >= 0),

    data_json TEXT NOT NULL DEFAULT '{}',

    diagnostics_json TEXT NOT NULL DEFAULT '[]',

    provenance_json TEXT NOT NULL DEFAULT '[]',

    extracted_at TEXT,

    payload_json TEXT NOT NULL DEFAULT '{}',

    FOREIGN KEY (audit_id)
        REFERENCES audits(audit_id)
        ON DELETE CASCADE,

    FOREIGN KEY (page_id)
        REFERENCES pages(page_id)
        ON DELETE CASCADE
);


-- ============================================================
-- 14. EXTRACTOR EXECUTION RECORDS
-- ============================================================

CREATE TABLE IF NOT EXISTS extractor_runs (

    extractor_run_id TEXT PRIMARY KEY,

    audit_id TEXT NOT NULL,

    page_id TEXT NOT NULL,

    extractor TEXT NOT NULL,

    source TEXT NOT NULL DEFAULT 'unknown',

    status TEXT NOT NULL DEFAULT 'not_checked',

    record_count INTEGER NOT NULL DEFAULT 0
        CHECK (record_count >= 0),

    diagnostic_count INTEGER NOT NULL DEFAULT 0
        CHECK (diagnostic_count >= 0),

    started_at TEXT,

    completed_at TEXT,

    duration_ms REAL
        CHECK (
            duration_ms IS NULL
            OR duration_ms >= 0
        ),

    error TEXT,

    details_json TEXT NOT NULL DEFAULT '{}',

    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,

    FOREIGN KEY (audit_id)
        REFERENCES audits(audit_id)
        ON DELETE CASCADE,

    FOREIGN KEY (page_id)
        REFERENCES pages(page_id)
        ON DELETE CASCADE
);


-- ============================================================
-- INDEXES
-- ============================================================


-- AUDITS

CREATE INDEX IF NOT EXISTS idx_audits_created_at
    ON audits(created_at DESC);

CREATE INDEX IF NOT EXISTS idx_audits_status
    ON audits(status);


-- PAGES

CREATE INDEX IF NOT EXISTS idx_pages_audit_id
    ON pages(audit_id);

CREATE INDEX IF NOT EXISTS idx_pages_normalized_url
    ON pages(normalized_url);

CREATE INDEX IF NOT EXISTS idx_pages_final_url
    ON pages(final_url);

CREATE INDEX IF NOT EXISTS idx_pages_http_status
    ON pages(http_status);

CREATE INDEX IF NOT EXISTS idx_pages_indexability
    ON pages(is_indexable);

CREATE INDEX IF NOT EXISTS idx_pages_page_type
    ON pages(page_type);

CREATE INDEX IF NOT EXISTS idx_pages_extraction_state
    ON pages(extraction_state);


-- LINKS

CREATE INDEX IF NOT EXISTS idx_links_audit_id
    ON links(audit_id);

CREATE INDEX IF NOT EXISTS idx_links_source_page
    ON links(source_page_id);

CREATE INDEX IF NOT EXISTS idx_links_destination_page
    ON links(destination_page_id);

CREATE INDEX IF NOT EXISTS idx_links_destination_url
    ON links(normalized_destination_url);

CREATE INDEX IF NOT EXISTS idx_links_link_kind
    ON links(link_kind);


-- RESOURCES

CREATE INDEX IF NOT EXISTS idx_resources_audit_id
    ON resources(audit_id);

CREATE INDEX IF NOT EXISTS idx_resources_normalized_url
    ON resources(normalized_url);

CREATE INDEX IF NOT EXISTS idx_resources_type
    ON resources(resource_type);

CREATE INDEX IF NOT EXISTS idx_resources_http_status
    ON resources(http_status);

CREATE INDEX IF NOT EXISTS idx_resources_host
    ON resources(host);


-- PAGE RESOURCES

CREATE INDEX IF NOT EXISTS idx_page_resources_page
    ON page_resources(page_id);

CREATE INDEX IF NOT EXISTS idx_page_resources_resource
    ON page_resources(resource_id);


-- IMAGES

CREATE INDEX IF NOT EXISTS idx_images_audit_id
    ON images(audit_id);

CREATE INDEX IF NOT EXISTS idx_images_page
    ON images(page_id);

CREATE INDEX IF NOT EXISTS idx_images_url
    ON images(normalized_url);

CREATE INDEX IF NOT EXISTS idx_images_alt_state
    ON images(alt_state);


-- STRUCTURED DATA

CREATE INDEX IF NOT EXISTS idx_structured_data_page
    ON structured_data(page_id);

CREATE INDEX IF NOT EXISTS idx_structured_data_format
    ON structured_data(format);

CREATE INDEX IF NOT EXISTS idx_structured_data_parse_status
    ON structured_data(parse_status);


-- FINDINGS

CREATE INDEX IF NOT EXISTS idx_findings_audit_id
    ON findings(audit_id);

CREATE INDEX IF NOT EXISTS idx_findings_rule
    ON findings(rule_id);

CREATE INDEX IF NOT EXISTS idx_findings_category
    ON findings(category);

CREATE INDEX IF NOT EXISTS idx_findings_severity
    ON findings(severity);

CREATE INDEX IF NOT EXISTS idx_findings_status
    ON findings(status);

CREATE INDEX IF NOT EXISTS idx_findings_page
    ON findings(page_id);

CREATE INDEX IF NOT EXISTS idx_findings_affected_url
    ON findings(affected_url);


-- DIAGNOSTICS

CREATE INDEX IF NOT EXISTS idx_diagnostics_audit_id
    ON diagnostics(audit_id);

CREATE INDEX IF NOT EXISTS idx_diagnostics_category
    ON diagnostics(category);

CREATE INDEX IF NOT EXISTS idx_diagnostics_severity
    ON diagnostics(severity);

CREATE INDEX IF NOT EXISTS idx_diagnostics_stage
    ON diagnostics(stage);

CREATE INDEX IF NOT EXISTS idx_diagnostics_status
    ON diagnostics(status);

CREATE INDEX IF NOT EXISTS idx_diagnostics_page
    ON diagnostics(page_id);

CREATE INDEX IF NOT EXISTS idx_diagnostics_url
    ON diagnostics(url);

CREATE INDEX IF NOT EXISTS idx_diagnostics_last_seen
    ON diagnostics(last_seen_at);


-- CUSTOM EXTRACTIONS

CREATE INDEX IF NOT EXISTS idx_custom_extractions_page
    ON custom_extractions(page_id);

CREATE INDEX IF NOT EXISTS idx_custom_extractions_rule
    ON custom_extractions(rule_id);

CREATE INDEX IF NOT EXISTS idx_custom_extractions_status
    ON custom_extractions(execution_status);


-- EVIDENCE ASSETS

CREATE INDEX IF NOT EXISTS idx_evidence_assets_audit
    ON evidence_assets(audit_id);

CREATE INDEX IF NOT EXISTS idx_evidence_assets_page
    ON evidence_assets(page_id);

CREATE INDEX IF NOT EXISTS idx_evidence_assets_type
    ON evidence_assets(asset_type);


-- EXTRACTION FIELDS

CREATE INDEX IF NOT EXISTS idx_extraction_fields_page
    ON extraction_fields(page_id);

CREATE INDEX IF NOT EXISTS idx_extraction_fields_name
    ON extraction_fields(field_name);

CREATE INDEX IF NOT EXISTS idx_extraction_fields_state
    ON extraction_fields(state);


-- EXTRACTION DATASETS

CREATE INDEX IF NOT EXISTS idx_extraction_datasets_page
    ON extraction_datasets(page_id);

CREATE INDEX IF NOT EXISTS idx_extraction_datasets_extractor
    ON extraction_datasets(extractor);

CREATE INDEX IF NOT EXISTS idx_extraction_datasets_state
    ON extraction_datasets(state);


-- EXTRACTOR RUNS

CREATE INDEX IF NOT EXISTS idx_extractor_runs_page
    ON extractor_runs(page_id);

CREATE INDEX IF NOT EXISTS idx_extractor_runs_extractor
    ON extractor_runs(extractor);

CREATE INDEX IF NOT EXISTS idx_extractor_runs_status
    ON extractor_runs(status);


-- ============================================================
-- END OF MIGRATION 001
-- ============================================================
