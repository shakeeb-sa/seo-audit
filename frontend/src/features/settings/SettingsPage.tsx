
/**
 * SEO Auditor - Audit Settings Dashboard
 *
 * File:
 * frontend/src/features/settings/SettingsPage.tsx
 *
 * Backend integration:
 *
 * GET   /audits/{audit_id}/settings
 * PATCH /audits/{audit_id}/settings
 * GET   /audits/{audit_id}/settings/schema
 *
 * Settings are audit-specific and persisted in the audit manifest.
 *
 * The backend Pydantic Settings model is the source of truth
 * for field names, defaults, validation constraints and enums.
 *
 * No global environment settings or protected paths are modified.
 */

import {
  useEffect,
  useMemo,
  useState,
} from 'react';

import type {
  ReactNode,
} from 'react';

import {
  useMutation,
  useQuery,
  useQueryClient,
} from '@tanstack/react-query';

import {
  Activity,
  AlertCircle,
  ArrowDown,
  ArrowUp,
  Check,
  ChevronDown,
  ChevronRight,
  Clock,
  Code,
  FileSpreadsheet,
  Globe,
  HardDrive,
  Info,
  LoaderCircle,
  Monitor,
  RefreshCw,
  RotateCcw,
  Save,
  Search,
  Settings,
  Shield,
  SlidersHorizontal,
  Smartphone,
  X,
} from 'lucide-react';

import {
  apiRequest,
  auditApi,
  settingsApi,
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
  is_archived?: boolean;
  created_at?: string | null;
}

interface AuditListResponse {
  items: AuditRecord[];
  total: number;
  limit: number;
  offset: number;
}

type JsonValue =
  | string
  | number
  | boolean
  | null
  | JsonValue[]
  | { [key: string]: JsonValue };

type SettingsValues = Record<string, unknown>;

interface JsonSchemaProperty {
  title?: string;
  description?: string;

  type?: string | string[];

  enum?: unknown[];

  anyOf?: JsonSchemaProperty[];
  oneOf?: JsonSchemaProperty[];
  allOf?: JsonSchemaProperty[];

  items?: JsonSchemaProperty;

  default?: unknown;

  minimum?: number;
  maximum?: number;

  exclusiveMinimum?: number;
  exclusiveMaximum?: number;

  minLength?: number;
  maxLength?: number;

  minItems?: number;
  maxItems?: number;

  multipleOf?: number;

  format?: string;

  [key: string]: unknown;
}

interface SettingSchemaEntry {
  schema: JsonSchemaProperty;
  default: unknown;
}

interface SettingsSchemaResponse {
  audit_id: string;
  settings: Record<string, SettingSchemaEntry>;
  editable_setting_count: number;
}

interface SettingsResponse {
  audit_id: string;
  target: string;
  settings: SettingsValues;
  overrides: SettingsValues;
  updated_at?: string | null;
  archived: boolean;
}

interface SettingsUpdateResponse {
  message: string;
  audit_id: string;
  target: string;
  settings: SettingsValues;
  overrides: SettingsValues;
  updated_at?: string | null;
}

interface SettingDefinition {
  key: string;
  label: string;
  description: string;
  group: string;
  schema: JsonSchemaProperty;
  defaultValue: unknown;
}

interface SettingSection {
  id: string;
  title: string;
  description: string;
  icon: ReactNode;
  fields: SettingDefinition[];
}

// ============================================================================
// CONSTANTS
// ============================================================================

const QUERY_ROOT = ['audit-settings'] as const;

const AUDIT_PAGE_SIZE = 1000;

const EMPTY_SETTINGS: SettingsValues = {};

const SECTION_DEFINITIONS = [
  {
    id: 'crawl',
    title: 'Crawl scope and discovery',
    description:
      'Control the URLs, domains, crawl depth and discovery rules used by the crawler.',
    icon: <Globe size={17} />,
    keys: [
      'max_urls',
      'max_depth',
      'max_sitemap_urls',
      'max_sitemap_size_bytes',
      'allowed_domains',
      'include_subdomains',
      'follow_external_links',
      'include_patterns',
      'exclude_patterns',
      'crawl_query_parameters',
      'query_parameter_allowlist',
      'query_parameter_denylist',
      'crawl_fragments',
      'normalize_trailing_slashes',
      'excluded_extensions',
    ],
  },
  {
    id: 'http',
    title: 'HTTP and request handling',
    description:
      'Configure HTTP requests, connection timeouts, concurrency, retries and TLS verification.',
    icon: <Activity size={17} />,
    keys: [
      'user_agent',
      'http_timeout_seconds',
      'connect_timeout_seconds',
      'read_timeout_seconds',
      'write_timeout_seconds',
      'pool_timeout_seconds',
      'max_redirects',
      'max_response_bytes',
      'max_concurrent_requests',
      'max_concurrent_requests_per_host',
      'per_host_delay_seconds',
      'max_retries',
      'retry_backoff_seconds',
      'retry_max_backoff_seconds',
      'follow_redirects',
      'verify_tls',
    ],
  },
  {
    id: 'robots',
    title: 'Robots.txt',
    description:
      'Configure robots.txt access, compliance policy and caching.',
    icon: <Shield size={17} />,
    keys: [
      'robots_policy',
      'robots_timeout_seconds',
      'robots_cache_seconds',
    ],
  },
  {
    id: 'browser',
    title: 'Browser and JavaScript rendering',
    description:
      'Configure browser selection, JavaScript rendering, viewport and browser diagnostics.',
    icon: <Monitor size={17} />,
    keys: [
      'render_mode',
      'browser',
      'headless',
      'browser_concurrency',
      'browser_timeout_seconds',
      'navigation_wait_until',
      'viewport_width',
      'viewport_height',
      'device_scale_factor',
      'capture_console_errors',
      'capture_failed_requests',
      'capture_browser_resources',
    ],
  },
  {
    id: 'resources',
    title: 'Resource collection',
    description:
      'Control which website resources are discovered, collected and checked.',
    icon: <HardDrive size={17} />,
    keys: [
      'collect_resources',
      'collect_images',
      'collect_stylesheets',
      'collect_javascript',
      'collect_fonts',
      'collect_media',
      'download_binary_resources',
      'max_resource_size_bytes',
      'check_resource_status',
    ],
  },
  {
    id: 'extraction',
    title: 'Content and data extraction',
    description:
      'Choose which HTML, page content, links, metadata and structured data are extracted.',
    icon: <Code size={17} />,
    keys: [
      'extract_source_html',
      'extract_rendered_dom',
      'extract_metadata',
      'extract_headings',
      'extract_content',
      'extract_links',
      'extract_images',
      'extract_structured_data',
      'extract_hreflang',
      'extract_forms',
      'extract_social_metadata',
      'extract_custom_fields',
    ],
  },
  {
    id: 'analysis',
    title: 'SEO analysis',
    description:
      'Enable or disable the individual SEO analysis capabilities.',
    icon: <Search size={17} />,
    keys: [
      'analyze_indexability',
      'analyze_canonicals',
      'analyze_duplicates',
      'analyze_internal_links',
      'analyze_content',
      'analyze_performance',
      'analyze_accessibility',
      'analyze_security',
    ],
  },
  {
    id: 'performance',
    title: 'Performance and accessibility',
    description:
      'Configure performance measurement and related audit profiles.',
    icon: <Smartphone size={17} />,
    keys: [
      'run_accessibility_audit',
      'run_tls_analysis',
      'performance_measurement_mode',
      'performance_mobile_profile',
    ],
  },
  {
    id: 'excel',
    title: 'Excel reporting',
    description:
      'Control workbook generation, row limits, filters and formatting.',
    icon: <FileSpreadsheet size={17} />,
    keys: [
      'excel_enabled',
      'excel_max_rows_per_sheet',
      'excel_max_cell_characters',
      'excel_freeze_headers',
      'excel_enable_filters',
      'excel_enable_hyperlinks',
      'excel_enable_conditional_formatting',
    ],
  },
  {
    id: 'html',
    title: 'HTML reporting',
    description:
      'Configure HTML report generation and report data pagination.',
    icon: <Code size={17} />,
    keys: [
      'html_report_enabled',
      'html_report_open_after_generation',
      'html_data_page_size',
    ],
  },
  {
    id: 'recovery',
    title: 'Diagnostics and recovery',
    description:
      'Configure diagnostic collection, graceful shutdown and checkpoint recovery.',
    icon: <RotateCcw size={17} />,
    keys: [
      'save_diagnostics',
      'verbose_errors',
      'graceful_shutdown',
      'enable_checkpoints',
      'checkpoint_interval',
      'preserve_partial_results',
    ],
  },
] as const;

// ============================================================================
// NORMALIZATION HELPERS
// ============================================================================

function asText(value: unknown): string | null {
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

function formatNumber(value: unknown): string {
  const number =
    typeof value === 'number'
      ? value
      : Number(value);

  if (!Number.isFinite(number)) {
    return '0';
  }

  return new Intl.NumberFormat().format(number);
}

function formatDate(value: unknown): string {
  const raw = asText(value);

  if (!raw) {
    return 'Not recorded';
  }

  const date = new Date(raw);

  if (Number.isNaN(date.getTime())) {
    return raw;
  }

  return date.toLocaleString();
}

function formatLabel(value: string): string {
  return value
    .replace(/([a-z])([A-Z])/g, '$1 $2')
    .replace(/[_-]/g, ' ')
    .replace(/\b\w/g, (character) =>
      character.toUpperCase(),
    );
}

function getAuditTitle(audit: AuditRecord): string {
  return (
    asText(audit.target) ??
    asText(audit.normalized_site) ??
    audit.audit_id
  );
}

function isArchived(audit: AuditRecord): boolean {
  return Boolean(
    audit.archived ||
    audit.is_archived,
  );
}

function getErrorMessage(error: unknown): string {
  if (error instanceof Error) {
    return error.message;
  }

  return 'An unexpected API error occurred.';
}

function isPlainObject(
  value: unknown,
): value is Record<string, unknown> {
  return (
    typeof value === 'object' &&
    value !== null &&
    !Array.isArray(value)
  );
}

function cloneValues(
  values: SettingsValues,
): SettingsValues {
  return structuredClone(values);
}

function stableStringify(value: unknown): string {
  if (Array.isArray(value)) {
    return `[${value.map(stableStringify).join(',')}]`;
  }

  if (isPlainObject(value)) {
    const keys = Object.keys(value).sort();

    return `{${keys
      .map(
        (key) =>
          `${JSON.stringify(key)}:${stableStringify(value[key])}`,
      )
      .join(',')}}`;
  }

  return JSON.stringify(value) ?? 'undefined';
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

function getSchemaType(
  schema: JsonSchemaProperty,
): string {
  if (typeof schema.type === 'string') {
    return schema.type;
  }

  if (Array.isArray(schema.type)) {
    return (
      schema.type.find((type) => type !== 'null') ??
      'string'
    );
  }

  for (const branch of [
    ...(schema.anyOf ?? []),
    ...(schema.oneOf ?? []),
  ]) {
    if (
      branch.type &&
      branch.type !== 'null'
    ) {
      return getSchemaType(branch);
    }
  }

  return 'string';
}

function getEnumOptions(
  schema: JsonSchemaProperty,
): unknown[] {
  if (Array.isArray(schema.enum)) {
    return schema.enum;
  }

  const branches = [
    ...(schema.anyOf ?? []),
    ...(schema.oneOf ?? []),
  ];

  const options = branches.flatMap((branch) =>
    Array.isArray(branch.enum)
      ? branch.enum
      : [],
  );

  return [...new Set(options)];
}

function allowsNull(
  schema: JsonSchemaProperty,
): boolean {
  if (
    Array.isArray(schema.type) &&
    schema.type.includes('null')
  ) {
    return true;
  }

  return [
    ...(schema.anyOf ?? []),
    ...(schema.oneOf ?? []),
  ].some(
    (branch) =>
      branch.type === 'null' ||
      (
        Array.isArray(branch.type) &&
        branch.type.includes('null')
      ),
  );
}

function getFieldDescription(
  schema: JsonSchemaProperty,
): string {
  return (
    schema.description ??
    'Configure this audit-specific setting.'
  );
}

function parseArrayInput(
  value: string,
): string[] {
  return value
    .split(/\r?\n|,/)
    .map((item) => item.trim())
    .filter(Boolean);
}

function getArrayInputValue(
  value: unknown,
): string {
  if (!Array.isArray(value)) {
    return '';
  }

  return value.join('\n');
}

function getDefaultLabel(
  value: unknown,
): string {
  if (value === null) {
    return 'None';
  }

  if (typeof value === 'boolean') {
    return value ? 'Enabled' : 'Disabled';
  }

  if (Array.isArray(value)) {
    return value.length === 0
      ? 'Empty list'
      : `${value.length} entries`;
  }

  if (typeof value === 'object') {
    return 'Configured';
  }

  return String(value);
}

// ============================================================================
// SETTINGS GROUPING
// ============================================================================

function buildSections(
  schema: SettingsSchemaResponse,
): SettingSection[] {
  const assignedKeys = new Set<string>();

  const sections: SettingSection[] = [];

  for (const definition of SECTION_DEFINITIONS) {
    const fields: SettingDefinition[] = [];

    for (const key of definition.keys) {
      const entry = schema.settings[key];

      if (!entry) {
        continue;
      }

      assignedKeys.add(key);

      fields.push({
        key,
        label:
          entry.schema.title ??
          formatLabel(key),
        description: getFieldDescription(
          entry.schema,
        ),
        group: definition.id,
        schema: entry.schema,
        defaultValue: entry.default,
      });
    }

    if (fields.length > 0) {
      sections.push({
        id: definition.id,
        title: definition.title,
        description: definition.description,
        icon: definition.icon,
        fields,
      });
    }
  }

  // Do not silently hide future backend settings.
  // Any new editable fields are placed in this section.

  const additionalFields = Object.entries(
    schema.settings,
  )
    .filter(([key]) => !assignedKeys.has(key))
    .map(([key, entry]): SettingDefinition => ({
      key,
      label:
        entry.schema.title ??
        formatLabel(key),
      description: getFieldDescription(
        entry.schema,
      ),
      group: 'additional',
      schema: entry.schema,
      defaultValue: entry.default,
    }));

  if (additionalFields.length > 0) {
    sections.push({
      id: 'additional',
      title: 'Additional settings',
      description:
        'Other editable settings exposed by the backend configuration schema.',
      icon: <Settings size={17} />,
      fields: additionalFields,
    });
  }

  return sections;
}

// ============================================================================
// VISUAL COMPONENTS
// ============================================================================

function Panel({
  children,
  className = '',
}: {
  children: ReactNode;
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
  label = 'Loading...',
}: {
  label?: string;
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
  retry,
}: {
  error: unknown;
  retry: () => void;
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
            Unable to complete the request
          </p>

          <p className="mt-1 break-words text-xs leading-5 text-red-700">
            {getErrorMessage(error)}
          </p>

          <button
            type="button"
            onClick={retry}
            className="mt-2 text-xs font-semibold text-red-800 underline"
          >
            Try again
          </button>
        </div>
      </div>
    </div>
  );
}

function Metric({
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

          <p className="mt-2 text-2xl font-semibold tracking-tight text-slate-900">
            {value}
          </p>
        </div>

        <span className="flex h-9 w-9 shrink-0 items-center justify-center rounded-lg bg-slate-100 text-slate-600">
          {icon}
        </span>
      </div>

      <p className="mt-2 text-[11px] leading-5 text-slate-500">
        {description}
      </p>
    </div>
  );
}

function SettingField({
  field,
  value,
  defaultValue,
  disabled,
  changed,
  onChange,
}: {
  field: SettingDefinition;
  value: unknown;
  defaultValue: unknown;
  disabled: boolean;
  changed: boolean;
  onChange: (value: unknown) => void;
}) {
  const schema = field.schema;

  const type = getSchemaType(schema);

  const enumOptions = getEnumOptions(schema);

  const nullable = allowsNull(schema);

  const inputId = `setting-${field.key}`;

  const inputClass =
    'w-full rounded-lg border border-slate-200 bg-white px-3 py-2 text-xs text-slate-700 outline-none transition focus:border-blue-400 focus:ring-2 focus:ring-blue-100 disabled:cursor-not-allowed disabled:bg-slate-100 disabled:text-slate-500';

  const isBoolean = type === 'boolean';

  const isArray = type === 'array';

  const isNumber =
    type === 'number' ||
    type === 'integer';

  const isEnum = enumOptions.length > 0;

  const isObject = type === 'object';

  const label = (
    <label
      htmlFor={inputId}
      className="block text-xs font-semibold text-slate-800"
    >
      {field.label}
    </label>
  );

  const description = (
    <p className="mt-1 text-[10px] leading-5 text-slate-500">
      {field.description}
    </p>
  );

  return (
    <div
      className={`rounded-lg border p-3 transition ${
        changed
          ? 'border-blue-200 bg-blue-50/30'
          : 'border-slate-200 bg-white'
      }`}
    >
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div className="min-w-0 flex-1">
          {label}
          {description}
        </div>

        {changed && (
          <span className="shrink-0 rounded-full bg-blue-100 px-2 py-1 text-[9px] font-semibold text-blue-700">
            Modified
          </span>
        )}
      </div>

      <div className="mt-3">
        {isBoolean ? (
          <label className="inline-flex cursor-pointer items-center gap-3">
            <input
              id={inputId}
              type="checkbox"
              checked={Boolean(value)}
              disabled={disabled}
              onChange={(event) =>
                onChange(event.target.checked)
              }
              className="h-4 w-4 rounded border-slate-300 accent-blue-600"
            />

            <span className="text-xs font-medium text-slate-700">
              {Boolean(value) ? 'Enabled' : 'Disabled'}
            </span>
          </label>
        ) : isEnum ? (
          <select
            id={inputId}
            value={
              value === null ||
              value === undefined
                ? ''
                : String(value)
            }
            disabled={disabled}
            onChange={(event) => {
              const selected =
                enumOptions.find(
                  (option) =>
                    String(option) === event.target.value,
                );

              onChange(
                selected === undefined
                  ? nullable
                    ? null
                    : value
                  : selected,
              );
            }}
            className={inputClass}
          >
            {nullable && (
              <option value="">
                Use none
              </option>
            )}

            {enumOptions.map((option) => (
              <option
                key={String(option)}
                value={String(option)}
              >
                {formatLabel(String(option))}
              </option>
            ))}
          </select>
        ) : isArray ? (
          <textarea
            id={inputId}
            value={getArrayInputValue(value)}
            disabled={disabled}
            rows={3}
            onChange={(event) =>
              onChange(
                parseArrayInput(event.target.value),
              )
            }
            placeholder="Enter one value per line"
            className={inputClass}
          />
        ) : isNumber ? (
          <input
            id={inputId}
            type="number"
            value={
              value === null ||
              value === undefined
                ? ''
                : String(value)
            }
            disabled={disabled}
            min={
              typeof schema.minimum === 'number'
                ? schema.minimum
                : typeof schema.exclusiveMinimum === 'number'
                  ? schema.exclusiveMinimum
                  : undefined
            }
            max={
              typeof schema.maximum === 'number'
                ? schema.maximum
                : typeof schema.exclusiveMaximum === 'number'
                  ? schema.exclusiveMaximum
                  : undefined
            }
            step={
              typeof schema.multipleOf === 'number'
                ? schema.multipleOf
                : type === 'integer'
                  ? 1
                  : 'any'
            }
            onChange={(event) => {
              const raw = event.target.value;

              if (!raw.trim()) {
                onChange(
                  nullable ? null : '',
                );

                return;
              }

              const parsed = Number(raw);

              if (Number.isFinite(parsed)) {
                onChange(
                  type === 'integer'
                    ? Math.trunc(parsed)
                    : parsed,
                );
              }
            }}
            className={inputClass}
          />
        ) : isObject ? (
          <textarea
            id={inputId}
            value={
              isPlainObject(value)
                ? JSON.stringify(value, null, 2)
                : value == null
                  ? ''
                  : String(value)
            }
            disabled={disabled}
            rows={4}
            onChange={(event) => {
              try {
                onChange(
                  JSON.parse(event.target.value),
                );
              } catch {
                // Invalid intermediate JSON is not committed.
              }
            }}
            className={`${inputClass} font-mono`}
          />
        ) : (
          <input
            id={inputId}
            type="text"
            value={
              value === null ||
              value === undefined
                ? ''
                : String(value)
            }
            disabled={disabled}
            maxLength={
              typeof schema.maxLength === 'number'
                ? schema.maxLength
                : undefined
            }
            minLength={
              typeof schema.minLength === 'number'
                ? schema.minLength
                : undefined
            }
            onChange={(event) =>
              onChange(event.target.value)
            }
            className={inputClass}
          />
        )}
      </div>

      <div className="mt-3 flex flex-wrap items-center justify-between gap-2 border-t border-slate-100 pt-2">
        <span className="text-[9px] text-slate-400">
          Default: {getDefaultLabel(defaultValue)}
        </span>

        {nullable && (
          <button
            type="button"
            disabled={disabled}
            onClick={() => onChange(null)}
            className="text-[9px] font-medium text-slate-500 hover:text-blue-700 disabled:opacity-40"
          >
            Set to none
          </button>
        )}

        {changed && (
          <button
            type="button"
            disabled={disabled}
            onClick={() =>
              onChange(
                structuredClone(defaultValue),
              )
            }
            className="text-[9px] font-medium text-blue-700 hover:underline disabled:opacity-40"
          >
            Restore default
          </button>
        )}
      </div>
    </div>
  );
}

function SettingsSection({
  section,
  values,
  defaults,
  disabled,
  searchTerm,
  onChange,
}: {
  section: SettingSection;
  values: SettingsValues;
  defaults: SettingsValues;
  disabled: boolean;
  searchTerm: string;
  onChange: (key: string, value: unknown) => void;
}) {
  const [expanded, setExpanded] = useState(true);

  const fields = section.fields.filter((field) => {
    if (!searchTerm.trim()) {
      return true;
    }

    const query = searchTerm.toLowerCase();

    return (
      field.key.toLowerCase().includes(query) ||
      field.label.toLowerCase().includes(query) ||
      field.description.toLowerCase().includes(query)
    );
  });

  if (fields.length === 0) {
    return null;
  }

  const modifiedCount = fields.filter(
    (field) =>
      !areEqual(
        values[field.key],
        defaults[field.key],
      ),
  ).length;

  return (
    <Panel>
      <button
        type="button"
        onClick={() =>
          setExpanded((current) => !current)
        }
        aria-expanded={expanded}
        className="flex w-full items-center justify-between gap-3 px-4 py-4 text-left sm:px-5"
      >
        <div className="flex min-w-0 items-center gap-3">
          <span className="flex h-9 w-9 shrink-0 items-center justify-center rounded-lg bg-slate-100 text-slate-600">
            {section.icon}
          </span>

          <div className="min-w-0">
            <h3 className="text-xs font-semibold text-slate-900">
              {section.title}
            </h3>

            <p className="mt-1 text-[10px] leading-5 text-slate-500">
              {section.description}
            </p>
          </div>
        </div>

        <div className="flex shrink-0 items-center gap-3">
          {modifiedCount > 0 && (
            <span className="rounded-full bg-blue-100 px-2 py-1 text-[9px] font-semibold text-blue-700">
              {modifiedCount} changed
            </span>
          )}

          <span className="text-slate-400">
            {expanded ? (
              <ChevronDown size={16} />
            ) : (
              <ChevronRight size={16} />
            )}
          </span>
        </div>
      </button>

      {expanded && (
        <div className="grid grid-cols-1 gap-3 border-t border-slate-100 p-4 md:grid-cols-2 xl:grid-cols-3 sm:p-5">
          {fields.map((field) => (
            <SettingField
              key={field.key}
              field={field}
              value={values[field.key]}
              defaultValue={defaults[field.key]}
              disabled={disabled}
              changed={
                !areEqual(
                  values[field.key],
                  defaults[field.key],
                )
              }
              onChange={(value) =>
                onChange(field.key, value)
              }
            />
          ))}
        </div>
      )}
    </Panel>
  );
}

// ============================================================================
// MAIN PAGE
// ============================================================================

export function SettingsPage() {
  const queryClient = useQueryClient();

  // --------------------------------------------------------------------------
  // UI STATE
  // --------------------------------------------------------------------------

  const [auditId, setAuditId] = useState('');

  const [draft, setDraft] =
    useState<SettingsValues>(EMPTY_SETTINGS);

  const [searchTerm, setSearchTerm] =
    useState('');

  const [showOnlyModified, setShowOnlyModified] =
    useState(false);

  const [saveMessage, setSaveMessage] =
    useState('');

  // --------------------------------------------------------------------------
  // LOAD AUDITS
  // --------------------------------------------------------------------------

  const auditsQuery = useQuery({
    queryKey: [
      ...QUERY_ROOT,
      'audits',
    ],

    queryFn: ({ signal }) =>
      auditApi.list<AuditListResponse>(
        {
          limit: AUDIT_PAGE_SIZE,
          offset: 0,
          include_archived: true,
        },
        signal,
      ),

    staleTime: 30_000,
  });

  const audits = auditsQuery.data?.items ?? [];

  const activeAuditId =
    auditId &&
    audits.some(
      (audit) => audit.audit_id === auditId,
    )
      ? auditId
      : audits.find(
          (audit) => !isArchived(audit),
        )?.audit_id ??
        audits[0]?.audit_id ??
        '';

  const activeAudit = audits.find(
    (audit) => audit.audit_id === activeAuditId,
  );

  const archived = activeAudit
    ? isArchived(activeAudit)
    : false;

  // --------------------------------------------------------------------------
  // LOAD EFFECTIVE SETTINGS
  // --------------------------------------------------------------------------

  const settingsQuery = useQuery({
    queryKey: [
      ...QUERY_ROOT,
      activeAuditId,
      'values',
    ],

    queryFn: ({ signal }) =>
      settingsApi.get<SettingsResponse>(
        activeAuditId,
        signal,
      ),

    enabled: Boolean(activeAuditId),

    staleTime: 15_000,
  });

  // --------------------------------------------------------------------------
  // LOAD BACKEND SETTINGS SCHEMA
  // --------------------------------------------------------------------------

  const schemaQuery = useQuery({
    queryKey: [
      ...QUERY_ROOT,
      activeAuditId,
      'schema',
    ],

    queryFn: ({ signal }) =>
      apiRequest<SettingsSchemaResponse>(
        `/audits/${encodeURIComponent(activeAuditId)}/settings/schema`,
        {
          method: 'GET',
          signal,
        },
      ),

    enabled: Boolean(activeAuditId),

    staleTime: 60_000,
  });

  // --------------------------------------------------------------------------
  // SYNCHRONIZE SERVER VALUES INTO THE EDITABLE DRAFT
  // --------------------------------------------------------------------------

  useEffect(() => {
    if (settingsQuery.data?.settings) {
      setDraft(
        cloneValues(
          settingsQuery.data.settings,
        ),
      );
    }
  }, [settingsQuery.data]);

  // --------------------------------------------------------------------------
  // BUILD SETTINGS SECTIONS
  // --------------------------------------------------------------------------

  const sections = useMemo(() => {
    if (!schemaQuery.data) {
      return [];
    }

    return buildSections(
      schemaQuery.data,
    );
  }, [schemaQuery.data]);

  // --------------------------------------------------------------------------
  // DEFAULT VALUES
  // --------------------------------------------------------------------------

  const defaults = useMemo(() => {
    const values: SettingsValues = {};

    if (!schemaQuery.data) {
      return values;
    }

    for (const [key, entry] of Object.entries(
      schemaQuery.data.settings,
    )) {
      values[key] = entry.default;
    }

    return values;
  }, [schemaQuery.data]);

  // --------------------------------------------------------------------------
  // MODIFIED VALUES
  // --------------------------------------------------------------------------

  const changedSettings = useMemo(() => {
    const changed: SettingsValues = {};

    for (const [key, value] of Object.entries(draft)) {
      if (
        !areEqual(
          value,
          settingsQuery.data?.settings?.[key],
        )
      ) {
        changed[key] = value;
      }
    }

    return changed;
  }, [
    draft,
    settingsQuery.data,
  ]);

  const changedCount =
    Object.keys(changedSettings).length;

  // --------------------------------------------------------------------------
  // FILTERED SETTINGS
  // --------------------------------------------------------------------------

  const visibleSections = useMemo(() => {
    return sections
      .map((section) => ({
        ...section,
        fields: section.fields.filter((field) => {
          if (
            showOnlyModified &&
            areEqual(
              draft[field.key],
              settingsQuery.data?.settings?.[field.key],
            )
          ) {
            return false;
          }

          if (!searchTerm.trim()) {
            return true;
          }

          const query = searchTerm.toLowerCase();

          return (
            field.key.toLowerCase().includes(query) ||
            field.label.toLowerCase().includes(query) ||
            field.description.toLowerCase().includes(query)
          );
        }),
      }))
      .filter(
        (section) => section.fields.length > 0,
      );
  }, [
    sections,
    draft,
    settingsQuery.data,
    searchTerm,
    showOnlyModified,
  ]);

  const visibleFieldCount =
    visibleSections.reduce(
      (sum, section) =>
        sum + section.fields.length,
      0,
    );

  // --------------------------------------------------------------------------
  // UPDATE SETTINGS MUTATION
  // --------------------------------------------------------------------------

  const saveMutation = useMutation({
    mutationFn: (values: SettingsValues) =>
      settingsApi.update<SettingsUpdateResponse>(
        activeAuditId,
        values,
      ),

    onSuccess: async (response) => {
      setSaveMessage(
        response.message ||
          'Settings saved successfully.',
      );

      await queryClient.invalidateQueries({
        queryKey: [
          ...QUERY_ROOT,
          activeAuditId,
          'values',
        ],
      });

      await queryClient.invalidateQueries({
        queryKey: [
          ...QUERY_ROOT,
          activeAuditId,
          'schema',
        ],
      });
    },
  });

  // --------------------------------------------------------------------------
  // EVENT HANDLERS
  // --------------------------------------------------------------------------

  function changeAudit(nextAuditId: string) {
    setAuditId(nextAuditId);

    setDraft(EMPTY_SETTINGS);

    setSearchTerm('');

    setShowOnlyModified(false);

    setSaveMessage('');

    saveMutation.reset();
  }

  function updateSetting(
    key: string,
    value: unknown,
  ) {
    setDraft((current) => ({
      ...current,
      [key]: value,
    }));

    setSaveMessage('');

    saveMutation.reset();
  }

  function discardChanges() {
    if (!settingsQuery.data?.settings) {
      return;
    }

    setDraft(
      cloneValues(
        settingsQuery.data.settings,
      ),
    );

    setSaveMessage('');

    saveMutation.reset();
  }

  function restoreDefaults() {
    setDraft(
      cloneValues(defaults),
    );

    setSaveMessage('');

    saveMutation.reset();
  }

  function saveSettings() {
    if (
      !activeAuditId ||
      archived ||
      changedCount === 0 ||
      saveMutation.isPending
    ) {
      return;
    }

    setSaveMessage('');

    saveMutation.mutate(
      changedSettings,
    );
  }

  async function refreshSettings() {
    await Promise.all([
      auditsQuery.refetch(),
      settingsQuery.refetch(),
      schemaQuery.refetch(),
    ]);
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
        <div className="h-8 w-48 animate-pulse rounded bg-slate-200" />

        <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
          {[1, 2, 3].map((item) => (
            <div
              key={item}
              className="h-24 animate-pulse rounded-xl bg-slate-100"
            />
          ))}
        </div>

        <div className="h-64 animate-pulse rounded-xl bg-slate-100" />
      </main>
    );
  }

  // ==========================================================================
  // AUDIT LIST ERROR
  // ==========================================================================

  if (
    auditsQuery.isError &&
    !auditsQuery.data
  ) {
    return (
      <main className="mx-auto max-w-[1600px] p-5 sm:p-7">
        <h1 className="mb-5 text-2xl font-semibold text-slate-900">
          Settings
        </h1>

        <ErrorNotice
          error={auditsQuery.error}
          retry={() =>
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
            <Settings size={22} />
          </div>

          <div>
            <h1 className="text-2xl font-semibold tracking-tight text-slate-900">
              Settings
            </h1>

            <p className="mt-1 text-xs text-slate-500">
              Configure crawl, extraction, analysis and reporting preferences.
            </p>
          </div>
        </div>

        <button
          type="button"
          onClick={() =>
            void refreshSettings()
          }
          disabled={
            auditsQuery.isFetching ||
            settingsQuery.isFetching ||
            schemaQuery.isFetching
          }
          className="inline-flex h-9 items-center justify-center gap-2 rounded-lg border border-slate-200 bg-white px-3 text-xs font-semibold text-slate-600 hover:bg-slate-50 disabled:opacity-50"
        >
          <RefreshCw
            size={14}
            className={
              settingsQuery.isFetching
                ? 'animate-spin'
                : ''
            }
          />

          Refresh
        </button>
      </header>

      {/* ------------------------------------------------------------------ */}
      {/* SCOPE NOTICE */}
      {/* ------------------------------------------------------------------ */}

      <div className="rounded-lg border border-blue-200 bg-blue-50/60 p-4">
        <div className="flex items-start gap-3">
          <Info
            size={17}
            className="mt-0.5 shrink-0 text-blue-700"
          />

          <div>
            <p className="text-xs font-semibold text-blue-900">
              Audit-specific configuration
            </p>

            <p className="mt-1 text-[11px] leading-5 text-blue-800">
              These settings apply only to the selected audit.
              Changes are validated by the backend and saved in
              the audit manifest. Global application configuration,
              environment variables and protected filesystem paths
              are not modified.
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

          <h2 className="text-sm font-semibold text-slate-900">
            Selected audit
          </h2>
        </div>

        {audits.length === 0 ? (
          <div className="py-7 text-center">
            <Settings
              size={25}
              className="mx-auto text-slate-400"
            />

            <h3 className="mt-3 text-sm font-semibold text-slate-800">
              No saved audits
            </h3>

            <p className="mt-1 text-xs text-slate-500">
              Create an audit before configuring its settings.
            </p>
          </div>
        ) : (
          <>
            <label
              htmlFor="settings-audit"
              className="mb-2 block text-xs font-semibold text-slate-700"
            >
              Website audit
            </label>

            <select
              id="settings-audit"
              value={activeAuditId}
              onChange={(event) =>
                changeAudit(event.target.value)
              }
              className="h-10 w-full rounded-lg border border-slate-200 bg-white px-3 text-xs text-slate-700 outline-none focus:border-blue-400 focus:ring-2 focus:ring-blue-100"
            >
              {audits.map((audit) => (
                <option
                  key={audit.audit_id}
                  value={audit.audit_id}
                >
                  {getAuditTitle(audit)} — {audit.audit_id}
                  {isArchived(audit)
                    ? ' (Archived)'
                    : ''}
                </option>
              ))}
            </select>

            {activeAudit && (
              <div className="mt-3 flex flex-wrap items-center justify-between gap-2 border-t border-slate-100 pt-3">
                <div>
                  <p className="break-all text-xs font-medium text-slate-700">
                    {getAuditTitle(activeAudit)}
                  </p>

                  <p className="mt-1 text-[10px] text-slate-500">
                    Audit ID: {activeAudit.audit_id}
                  </p>
                </div>

                <div className="flex flex-wrap gap-2">
                  <span className="rounded-full bg-slate-100 px-2.5 py-1 text-[10px] font-semibold text-slate-600">
                    {formatLabel(
                      activeAudit.status ?? 'unknown',
                    )}
                  </span>

                  {archived && (
                    <span className="rounded-full bg-amber-100 px-2.5 py-1 text-[10px] font-semibold text-amber-800">
                      Archived
                    </span>
                  )}
                </div>
              </div>
            )}
          </>
        )}
      </Panel>

      {/* ------------------------------------------------------------------ */}
      {/* SETTINGS CONTENT */}
      {/* ------------------------------------------------------------------ */}

      {activeAuditId && (
        <>
          {(settingsQuery.isError ||
            schemaQuery.isError) && (
            <ErrorNotice
              error={
                settingsQuery.error ??
                schemaQuery.error
              }
              retry={() =>
                void refreshSettings()
              }
            />
          )}

          {(settingsQuery.isLoading ||
            schemaQuery.isLoading) &&
          (!settingsQuery.data ||
            !schemaQuery.data) ? (
            <Panel>
              <Loading label="Loading audit settings and backend schema..." />
            </Panel>
          ) : settingsQuery.data &&
            schemaQuery.data ? (
            <>
              {/* ---------------------------------------------------------- */}
              {/* SUMMARY */}
              {/* ---------------------------------------------------------- */}

              <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
                <Metric
                  label="Editable settings"
                  value={formatNumber(
                    schemaQuery.data.editable_setting_count,
                  )}
                  description="Settings exposed by the backend configuration schema."
                  icon={<SlidersHorizontal size={18} />}
                />

                <Metric
                  label="Modified settings"
                  value={formatNumber(changedCount)}
                  description="Unsaved changes in the current configuration."
                  icon={<Activity size={18} />}
                />

                <Metric
                  label="Last updated"
                  value={
                    settingsQuery.data.updated_at
                      ? formatDate(
                          settingsQuery.data.updated_at,
                        )
                      : 'Not recorded'
                  }
                  description="Last recorded audit configuration update."
                  icon={<Clock size={18} />}
                />
              </div>

              {/* ---------------------------------------------------------- */}
              {/* ARCHIVED AUDIT WARNING */}
              {/* ---------------------------------------------------------- */}

              {archived && (
                <div className="rounded-lg border border-amber-200 bg-amber-50 p-4">
                  <div className="flex items-start gap-3">
                    <Shield
                      size={17}
                      className="mt-0.5 shrink-0 text-amber-700"
                    />

                    <div>
                      <p className="text-xs font-semibold text-amber-900">
                        This audit is archived
                      </p>

                      <p className="mt-1 text-[11px] leading-5 text-amber-800">
                        Archived audits cannot be modified by the
                        settings API. You can inspect their effective
                        settings, but saving changes is disabled.
                      </p>
                    </div>
                  </div>
                </div>
              )}

              {/* ---------------------------------------------------------- */}
              {/* SEARCH AND FILTERS */}
              {/* ---------------------------------------------------------- */}

              <Panel className="p-4">
                <div className="flex flex-col gap-3 lg:flex-row lg:items-center">
                  <div className="relative min-w-0 flex-1">
                    <Search
                      size={15}
                      className="absolute left-3 top-1/2 -translate-y-1/2 text-slate-400"
                    />

                    <input
                      type="search"
                      value={searchTerm}
                      onChange={(event) =>
                        setSearchTerm(
                          event.target.value,
                        )
                      }
                      placeholder="Search settings by name or description..."
                      className="h-10 w-full rounded-lg border border-slate-200 bg-white pl-9 pr-3 text-xs outline-none focus:border-blue-400 focus:ring-2 focus:ring-blue-100"
                    />
                  </div>

                  <label className="flex cursor-pointer items-center gap-2 text-xs text-slate-600">
                    <input
                      type="checkbox"
                      checked={showOnlyModified}
                      onChange={(event) =>
                        setShowOnlyModified(
                          event.target.checked,
                        )
                      }
                      className="h-4 w-4 rounded accent-blue-600"
                    />

                    Show modified only
                  </label>

                  <span className="text-[10px] text-slate-500">
                    {visibleFieldCount} settings visible
                  </span>
                </div>
              </Panel>

              {/* ---------------------------------------------------------- */}
              {/* SAVE ERROR */}
              {/* ---------------------------------------------------------- */}

              {saveMutation.isError && (
                <ErrorNotice
                  error={saveMutation.error}
                  retry={saveSettings}
                />
              )}

              {/* ---------------------------------------------------------- */}
              {/* SAVE SUCCESS */}
              {/* ---------------------------------------------------------- */}

              {saveMutation.isSuccess && (
                <div className="rounded-lg border border-emerald-200 bg-emerald-50 p-3">
                  <div className="flex items-start gap-2">
                    <Check
                      size={15}
                      className="mt-0.5 text-emerald-700"
                    />

                    <div>
                      <p className="text-xs font-semibold text-emerald-800">
                        Settings saved successfully
                      </p>

                      <p className="mt-1 text-[11px] leading-5 text-emerald-700">
                        {saveMessage ||
                          saveMutation.data.message}
                      </p>
                    </div>
                  </div>
                </div>
              )}

              {/* ---------------------------------------------------------- */}
              {/* SECTION LIST */}
              {/* ---------------------------------------------------------- */}

              {visibleSections.length === 0 ? (
                <Panel className="p-8 text-center">
                  <Search
                    size={22}
                    className="mx-auto text-slate-400"
                  />

                  <h3 className="mt-3 text-sm font-semibold text-slate-800">
                    No matching settings
                  </h3>

                  <p className="mt-1 text-xs text-slate-500">
                    Change your search or modified-only filter.
                  </p>

                  <button
                    type="button"
                    onClick={() => {
                      setSearchTerm('');
                      setShowOnlyModified(false);
                    }}
                    className="mt-3 text-xs font-semibold text-blue-700 hover:underline"
                  >
                    Clear filters
                  </button>
                </Panel>
              ) : (
                <div className="space-y-3">
                  {visibleSections.map((section) => (
                    <SettingsSection
                      key={section.id}
                      section={section}
                      values={draft}
                      defaults={defaults}
                      disabled={
                        archived ||
                        saveMutation.isPending
                      }
                      searchTerm=""
                      onChange={updateSetting}
                    />
                  ))}
                </div>
              )}

              {/* ---------------------------------------------------------- */}
              {/* SAVE BAR */}
              {/* ---------------------------------------------------------- */}

              <Panel className="sticky bottom-3 z-20 p-4 shadow-lg">
                <div className="flex flex-col justify-between gap-3 sm:flex-row sm:items-center">
                  <div>
                    <p className="text-xs font-semibold text-slate-900">
                      {archived
                        ? 'Read-only configuration'
                        : changedCount > 0
                          ? `${changedCount} unsaved changes`
                          : 'All changes saved'}
                    </p>

                    <p className="mt-1 text-[10px] text-slate-500">
                      {archived
                        ? 'Archived audits cannot be updated.'
                        : 'Save your changes to persist them in this audit manifest.'}
                    </p>
                  </div>

                  <div className="flex flex-wrap items-center gap-2">
                    <button
                      type="button"
                      disabled={
                        changedCount === 0 ||
                        archived ||
                        saveMutation.isPending
                      }
                      onClick={discardChanges}
                      className="inline-flex h-9 items-center justify-center gap-2 rounded-lg border border-slate-200 px-3 text-[11px] font-semibold text-slate-600 hover:bg-slate-50 disabled:cursor-not-allowed disabled:opacity-40"
                    >
                      <X size={13} />
                      Discard
                    </button>

                    <button
                      type="button"
                      disabled={
                        archived ||
                        saveMutation.isPending ||
                        changedCount === 0
                      }
                      onClick={restoreDefaults}
                      className="inline-flex h-9 items-center justify-center gap-2 rounded-lg border border-slate-200 px-3 text-[11px] font-semibold text-slate-600 hover:bg-slate-50 disabled:cursor-not-allowed disabled:opacity-40"
                    >
                      <RotateCcw size={13} />
                      Restore defaults
                    </button>

                    <button
                      type="button"
                      disabled={
                        archived ||
                        saveMutation.isPending ||
                        changedCount === 0
                      }
                      onClick={saveSettings}
                      className="inline-flex h-9 items-center justify-center gap-2 rounded-lg bg-blue-600 px-4 text-[11px] font-semibold text-white hover:bg-blue-700 disabled:cursor-not-allowed disabled:opacity-50"
                    >
                      {saveMutation.isPending ? (
                        <LoaderCircle
                          size={14}
                          className="animate-spin"
                        />
                      ) : (
                        <Save size={14} />
                      )}

                      {saveMutation.isPending
                        ? 'Saving...'
                        : 'Save settings'}
                    </button>
                  </div>
                </div>
              </Panel>
            </>
          ) : (
            <Panel className="p-4">
              <Loading label="Waiting for settings..." />
            </Panel>
          )}
        </>
      )}

      {/* ------------------------------------------------------------------ */}
      {/* FOOTER */}
      {/* ------------------------------------------------------------------ */}

      <footer className="flex flex-wrap items-center justify-between gap-2 border-t border-slate-200 pt-4 text-[10px] text-slate-400">
        <span className="inline-flex items-center gap-2">
          <Settings size={12} />
          Audit-specific configuration
        </span>

        <span>SEO Auditor</span>
      </footer>
    </main>
  );
}

export default SettingsPage;
