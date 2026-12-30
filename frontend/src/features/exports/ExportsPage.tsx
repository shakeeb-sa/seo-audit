
/**
 * SEO Auditor - Exports Dashboard
 *
 * File:
 * frontend/src/features/exports/ExportsPage.tsx
 *
 * Phase 9 - Dashboard feature pages.
 *
 * Existing backend integration:
 *
 * GET  /audits/{audit_id}/exports
 * POST /audits/{audit_id}/exports
 * GET  /audits/{audit_id}/exports/{export_id}
 * GET  /audits/{audit_id}/exports/{export_id}/download
 *
 * Currently supported:
 * - CSV
 * - XLSX
 * - ZIP
 *
 * Reserved by the current backend:
 * - DOCX
 * - PDF
 *
 * No unsupported export format is submitted.
 * No additional backend endpoints are assumed.
 */

import { useMemo, useState } from 'react';
import type { ReactNode } from 'react';

import {
  useMutation,
  useQuery,
  useQueryClient,
} from '@tanstack/react-query';

import {
  Archive,
  ArrowDownToLine,
  AlertCircle,
  Check,
  ChevronLeft,
  ChevronRight,
  Clock,
  Download,
  File,
  FileArchive,
  FileSpreadsheet,
  FileText,
  FolderOpen,
  Info,
  LoaderCircle,
  Plus,
  RefreshCw,
  ShieldCheck,
  X,
} from 'lucide-react';

import {
  auditApi,
  exportApi,
} from '../../lib/api-client';

// ============================================================================
// CONSTANTS
// ============================================================================

const QUERY_ROOT = ['exports-dashboard'] as const;

const DEFAULT_PAGE_SIZE = 50;

const MAX_AUDIT_PAGE_SIZE = 1000;

const PAGE_SIZES = [25, 50, 100] as const;

/**
 * These are the exact dataset names accepted by
 * api/routes/exports.py.
 */

const AVAILABLE_DATASETS = [
  {
    value: 'pages',
    label: 'Pages',
    description: 'Crawled pages and their stored page-level records.',
    icon: 'pages',
  },
  {
    value: 'links',
    label: 'Links',
    description: 'Internal and external link records.',
    icon: 'links',
  },
  {
    value: 'resources',
    label: 'Resources',
    description: 'Discovered website resources.',
    icon: 'resources',
  },
  {
    value: 'images',
    label: 'Images',
    description: 'Image records and associated attributes.',
    icon: 'images',
  },
  {
    value: 'structured_data',
    label: 'Structured data',
    description: 'Stored structured data records.',
    icon: 'structured_data',
  },
  {
    value: 'findings',
    label: 'Findings',
    description: 'Stored SEO findings and analysis records.',
    icon: 'findings',
  },
  {
    value: 'diagnostics',
    label: 'Diagnostics',
    description: 'Operational and extraction diagnostic records.',
    icon: 'diagnostics',
  },
] as const;

type DatasetName =
  (typeof AVAILABLE_DATASETS)[number]['value'];

type ExportFormat = 'csv' | 'xlsx' | 'zip';

const EXPORT_FORMATS: {
  value: ExportFormat;
  label: string;
  description: string;
  extension: string;
}[] = [
  {
    value: 'xlsx',
    label: 'Excel workbook',
    description: 'Spreadsheet export containing selected audit datasets.',
    extension: '.xlsx',
  },
  {
    value: 'csv',
    label: 'CSV file',
    description: 'Combined CSV export of the selected datasets.',
    extension: '.csv',
  },
  {
    value: 'zip',
    label: 'ZIP archive',
    description: 'Portable package containing selected dataset exports.',
    extension: '.zip',
  },
];

// ============================================================================
// API TYPES
// ============================================================================

interface AuditRecord {
  audit_id: string;
  target?: string | null;
  normalized_site?: string | null;
  status?: string | null;
  created_at?: string | null;
  archived?: boolean;
}

interface PageResponse<T> {
  items: T[];
  total: number;
  limit: number;
  offset: number;
  has_more?: boolean;
}

interface ExportRecord {
  export_id: string;
  audit_id: string;

  target?: string | null;

  format: string;
  status?: string | null;

  file_name?: string | null;
  file_size_bytes?: number | null;

  datasets?: string[];

  record_counts?: Record<string, number>;

  download_path?: string | null;

  created_at?: string | null;
  completed_at?: string | null;
}

interface ExportListResponse extends PageResponse<ExportRecord> {
  audit_id: string;
}

interface ExportCreateRequest {
  format: ExportFormat;
  datasets: DatasetName[];
  include_empty_datasets: boolean;
}

interface ExportCreateResponse {
  message: string;
  export: ExportRecord;
}

interface ExportDetailResponse {
  audit_id: string;
  export: ExportRecord;
}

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

function asNumber(value: unknown): number | null {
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

function formatNumber(value: unknown): string {
  const number = asNumber(value);

  return new Intl.NumberFormat().format(
    number ?? 0,
  );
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

function formatBytes(value: unknown): string {
  const bytes = asNumber(value);

  if (bytes === null || bytes < 0) {
    return 'Unknown size';
  }

  if (bytes === 0) {
    return '0 Bytes';
  }

  const units = [
    'Bytes',
    'KB',
    'MB',
    'GB',
    'TB',
  ];

  const index = Math.min(
    Math.floor(Math.log(bytes) / Math.log(1024)),
    units.length - 1,
  );

  const result =
    bytes / Math.pow(1024, index);

  return `${result.toFixed(index === 0 ? 0 : 2)} ${units[index]}`;
}

function formatLabel(value: unknown): string {
  const raw = asText(value);

  if (!raw) {
    return 'Unknown';
  }

  return raw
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

function getExportFormat(
  exportRecord: ExportRecord,
): string {
  return (
    asText(exportRecord.format) ??
    'unknown'
  ).toLowerCase();
}

function getExportStatus(
  exportRecord: ExportRecord,
): string {
  return (
    asText(exportRecord.status) ??
    'completed'
  ).toLowerCase();
}

function getExportFileName(
  exportRecord: ExportRecord,
): string {
  return (
    asText(exportRecord.file_name) ??
    `seo-audit-${exportRecord.export_id}.${getExportFormat(exportRecord)}`
  );
}

function getErrorMessage(error: unknown): string {
  if (error instanceof Error) {
    return error.message;
  }

  return 'An unexpected API error occurred.';
}

function isExportCompleted(
  exportRecord: ExportRecord,
): boolean {
  return getExportStatus(exportRecord) === 'completed';
}

function isExportAvailable(
  exportRecord: ExportRecord,
): boolean {
  return (
    isExportCompleted(exportRecord) &&
    Boolean(exportRecord.export_id)
  );
}

// ============================================================================
// VISUAL HELPERS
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

function FormatIcon({
  format,
  size = 19,
}: {
  format: string;
  size?: number;
}) {
  switch (format.toLowerCase()) {
    case 'xlsx':
      return (
        <FileSpreadsheet
          size={size}
          className="text-emerald-700"
        />
      );

    case 'csv':
      return (
        <FileText
          size={size}
          className="text-blue-700"
        />
      );

    case 'zip':
      return (
        <FileArchive
          size={size}
          className="text-orange-700"
        />
      );

    case 'docx':
      return (
        <FileText
          size={size}
          className="text-blue-700"
        />
      );

    case 'pdf':
      return (
        <FileText
          size={size}
          className="text-red-700"
        />
      );

    default:
      return (
        <File
          size={size}
          className="text-slate-500"
        />
      );
  }
}

function ExportStatusBadge({
  status,
}: {
  status: string;
}) {
  const normalized = status.toLowerCase();

  const classes =
    normalized === 'completed'
      ? 'bg-emerald-50 text-emerald-700'
      : normalized === 'failed'
        ? 'bg-red-50 text-red-700'
        : normalized === 'processing' ||
            normalized === 'queued'
          ? 'bg-blue-50 text-blue-700'
          : 'bg-slate-100 text-slate-700';

  return (
    <span
      className={`inline-flex rounded-full px-2.5 py-1 text-[10px] font-semibold ${classes}`}
    >
      {formatLabel(status)}
    </span>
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

function Loading({
  label = 'Loading...',
}: {
  label?: string;
}) {
  return (
    <div
      className="flex min-h-32 items-center justify-center gap-2 text-xs text-slate-500"
      role="status"
    >
      <LoaderCircle
        size={15}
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
      className="m-4 rounded-lg border border-red-200 bg-red-50 p-4"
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
            Retry
          </button>
        </div>
      </div>
    </div>
  );
}

function EmptyState({
  title,
  description,
  icon = <FolderOpen size={22} />,
}: {
  title: string;
  description: string;
  icon?: ReactNode;
}) {
  return (
    <div className="flex min-h-40 flex-col items-center justify-center px-6 py-10 text-center">
      <div className="flex h-11 w-11 items-center justify-center rounded-xl bg-slate-100 text-slate-500">
        {icon}
      </div>

      <h3 className="mt-3 text-sm font-semibold text-slate-800">
        {title}
      </h3>

      <p className="mt-1 max-w-lg text-xs leading-5 text-slate-500">
        {description}
      </p>
    </div>
  );
}

function Pagination({
  total,
  limit,
  offset,
  onPage,
  onLimit,
}: {
  total: number;
  limit: number;
  offset: number;
  onPage: (next: number) => void;
  onLimit: (next: number) => void;
}) {
  const totalPages = Math.max(
    1,
    Math.ceil(total / limit),
  );

  const currentPage =
    Math.floor(offset / limit) + 1;

  const first =
    total === 0
      ? 0
      : offset + 1;

  const last = Math.min(
    offset + limit,
    total,
  );

  return (
    <div className="flex flex-col justify-between gap-3 border-t border-slate-200 px-4 py-4 sm:flex-row sm:items-center">
      <div className="flex flex-wrap items-center gap-3 text-[11px] text-slate-500">
        <span>
          Showing{' '}
          <strong className="text-slate-700">
            {formatNumber(first)}–{formatNumber(last)}
          </strong>{' '}
          of{' '}
          <strong className="text-slate-700">
            {formatNumber(total)}
          </strong>
        </span>

        <label className="flex items-center gap-2">
          Rows

          <select
            value={limit}
            onChange={(event) =>
              onLimit(Number(event.target.value))
            }
            className="h-8 rounded-md border border-slate-200 bg-white px-2 text-xs"
          >
            {PAGE_SIZES.map((size) => (
              <option key={size} value={size}>
                {size}
              </option>
            ))}
          </select>
        </label>
      </div>

      <div className="flex items-center gap-2">
        <button
          type="button"
          aria-label="Previous page"
          disabled={offset <= 0}
          onClick={() =>
            onPage(Math.max(0, offset - limit))
          }
          className="flex h-8 w-8 items-center justify-center rounded-md border border-slate-200 text-slate-600 disabled:opacity-40"
        >
          <ChevronLeft size={15} />
        </button>

        <span className="min-w-24 text-center text-[11px] tabular-nums text-slate-600">
          Page {currentPage} of {totalPages}
        </span>

        <button
          type="button"
          aria-label="Next page"
          disabled={offset + limit >= total}
          onClick={() => onPage(offset + limit)}
          className="flex h-8 w-8 items-center justify-center rounded-md border border-slate-200 text-slate-600 disabled:opacity-40"
        >
          <ChevronRight size={15} />
        </button>
      </div>
    </div>
  );
}

// ============================================================================
// MAIN PAGE
// ============================================================================

export function ExportsPage() {
  const queryClient = useQueryClient();

  // --------------------------------------------------------------------------
  // UI STATE
  // --------------------------------------------------------------------------

  const [auditId, setAuditId] = useState('');

  const [selectedFormat, setSelectedFormat] =
    useState<ExportFormat>('xlsx');

  const [selectedDatasets, setSelectedDatasets] =
    useState<DatasetName[]>([
      ...AVAILABLE_DATASETS.map(
        (dataset) => dataset.value,
      ),
    ]);

  const [includeEmptyDatasets, setIncludeEmptyDatasets] =
    useState(false);

  const [limit, setLimit] =
    useState(DEFAULT_PAGE_SIZE);

  const [offset, setOffset] =
    useState(0);

  const [selectedExportId, setSelectedExportId] =
    useState('');

  const [showCreatePanel, setShowCreatePanel] =
    useState(true);

  // --------------------------------------------------------------------------
  // LOAD AUDITS
  // --------------------------------------------------------------------------

  const auditsQuery = useQuery({
    queryKey: [
      ...QUERY_ROOT,
      'audits',
    ],

    queryFn: ({ signal }) =>
      auditApi.list<PageResponse<AuditRecord>>(
        {
          limit: MAX_AUDIT_PAGE_SIZE,
          offset: 0,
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
      : audits[0]?.audit_id ?? '';

  const activeAudit = audits.find(
    (audit) => audit.audit_id === activeAuditId,
  );

  // --------------------------------------------------------------------------
  // LOAD EXPORT HISTORY
  // --------------------------------------------------------------------------

  const exportsQuery = useQuery({
    queryKey: [
      ...QUERY_ROOT,
      activeAuditId,
      'history',
      limit,
      offset,
    ],

    queryFn: ({ signal }) =>
      exportApi.list<ExportListResponse>(
        activeAuditId,
        {
          limit,
          offset,
        },
        signal,
      ),

    enabled: Boolean(activeAuditId),

    staleTime: 15_000,

    placeholderData: (previous) => previous,
  });

  const exportRecords =
    exportsQuery.data?.items ?? [];

  const totalExports =
    exportsQuery.data?.total ?? 0;

  // --------------------------------------------------------------------------
  // LOAD SELECTED EXPORT DETAILS
  // --------------------------------------------------------------------------

  const selectedExportQuery = useQuery({
    queryKey: [
      ...QUERY_ROOT,
      activeAuditId,
      'detail',
      selectedExportId,
    ],

    queryFn: ({ signal }) =>
      exportApi.get<ExportDetailResponse>(
        activeAuditId,
        selectedExportId,
        signal,
      ),

    enabled: Boolean(
      activeAuditId &&
      selectedExportId,
    ),

    staleTime: 15_000,
  });

  const selectedExport =
    selectedExportQuery.data?.export;

  // --------------------------------------------------------------------------
  // CREATE EXPORT
  // --------------------------------------------------------------------------

  const createExportMutation = useMutation({
    mutationFn: (
      payload: ExportCreateRequest,
    ) =>
      exportApi.create<ExportCreateResponse>(
        activeAuditId,
        payload,
      ),

    onSuccess: async (response) => {
      setSelectedExportId(
        response.export.export_id,
      );

      setOffset(0);

      await queryClient.invalidateQueries({
        queryKey: [
          ...QUERY_ROOT,
          activeAuditId,
          'history',
        ],
      });

      await queryClient.invalidateQueries({
        queryKey: [
          ...QUERY_ROOT,
          activeAuditId,
          'detail',
        ],
      });
    },
  });

  // --------------------------------------------------------------------------
  // SUMMARY
  // --------------------------------------------------------------------------

  const exportSummary = useMemo(() => {
    const records = exportRecords;

    return {
      total: totalExports,

      completed: records.filter(
        (record) =>
          getExportStatus(record) === 'completed',
      ).length,

      failed: records.filter(
        (record) =>
          getExportStatus(record) === 'failed',
      ).length,

      totalBytes: records.reduce(
        (sum, record) =>
          sum +
          (asNumber(record.file_size_bytes) ?? 0),
        0,
      ),
    };
  }, [exportRecords, totalExports]);

  // --------------------------------------------------------------------------
  // EVENT HANDLERS
  // --------------------------------------------------------------------------

  function changeAudit(nextAuditId: string) {
    setAuditId(nextAuditId);

    setOffset(0);

    setSelectedExportId('');

    setSelectedFormat('xlsx');

    setSelectedDatasets(
      AVAILABLE_DATASETS.map(
        (dataset) => dataset.value,
      ),
    );

    setIncludeEmptyDatasets(false);
  }

  function toggleDataset(dataset: DatasetName) {
    setSelectedDatasets((current) => {
      if (current.includes(dataset)) {
        return current.filter(
          (item) => item !== dataset,
        );
      }

      return [
        ...current,
        dataset,
      ];
    });
  }

  function selectAllDatasets() {
    setSelectedDatasets(
      AVAILABLE_DATASETS.map(
        (dataset) => dataset.value,
      ),
    );
  }

  function clearDatasets() {
    setSelectedDatasets([]);
  }

  function refresh() {
    void auditsQuery.refetch();

    if (activeAuditId) {
      void exportsQuery.refetch();
    }

    if (selectedExportId) {
      void selectedExportQuery.refetch();
    }
  }

  function createExport() {
    if (!activeAuditId) {
      return;
    }

    if (selectedDatasets.length === 0) {
      return;
    }

    createExportMutation.mutate({
      format: selectedFormat,

      datasets: selectedDatasets,

      include_empty_datasets: includeEmptyDatasets,
    });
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

        <div className="grid grid-cols-1 gap-3 sm:grid-cols-4">
          {[1, 2, 3, 4].map((item) => (
            <div
              key={item}
              className="h-28 animate-pulse rounded-xl bg-slate-100"
            />
          ))}
        </div>

        <div className="h-64 animate-pulse rounded-xl bg-slate-100" />
      </main>
    );
  }

  // ==========================================================================
  // INITIAL ERROR
  // ==========================================================================

  if (
    auditsQuery.isError &&
    !auditsQuery.data
  ) {
    return (
      <main className="mx-auto max-w-[1600px] p-5 sm:p-7">
        <h1 className="mb-5 text-2xl font-semibold text-slate-900">
          Exports
        </h1>

        <ErrorNotice
          error={auditsQuery.error}
          retry={() => void auditsQuery.refetch()}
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
            <Archive size={22} />
          </div>

          <div>
            <h1 className="text-2xl font-semibold tracking-tight text-slate-900">
              Exports
            </h1>

            <p className="mt-1 text-xs text-slate-500">
              Generate, organize and download audit reports and datasets.
            </p>
          </div>
        </div>

        <button
          type="button"
          onClick={refresh}
          disabled={
            auditsQuery.isFetching ||
            exportsQuery.isFetching
          }
          className="inline-flex h-9 items-center justify-center gap-2 rounded-lg border border-slate-200 bg-white px-3 text-xs font-semibold text-slate-600 hover:bg-slate-50 disabled:opacity-50"
        >
          <RefreshCw
            size={14}
            className={
              exportsQuery.isFetching
                ? 'animate-spin'
                : ''
            }
          />

          Refresh
        </button>
      </header>

      {/* ------------------------------------------------------------------ */}
      {/* FORMAT AVAILABILITY */}
      {/* ------------------------------------------------------------------ */}

      <div className="rounded-lg border border-blue-200 bg-blue-50/60 p-4">
        <div className="flex items-start gap-3">
          <Info
            size={17}
            className="mt-0.5 shrink-0 text-blue-700"
          />

          <div>
            <p className="text-xs font-semibold text-blue-900">
              Current export availability
            </p>

            <p className="mt-1 text-[11px] leading-5 text-blue-800">
              CSV, Excel and ZIP exports are supported by the current
              backend. Word and PDF exports are reserved for a later
              reporting implementation and are not submitted from this page.
            </p>

            <div className="mt-3 flex flex-wrap gap-2">
              {EXPORT_FORMATS.map((format) => (
                <span
                  key={format.value}
                  className="rounded-full border border-blue-200 bg-white px-2.5 py-1 text-[10px] font-semibold text-blue-800"
                >
                  {format.label}
                </span>
              ))}

              <span className="rounded-full bg-slate-100 px-2.5 py-1 text-[10px] font-semibold text-slate-500">
                DOCX unavailable
              </span>

              <span className="rounded-full bg-slate-100 px-2.5 py-1 text-[10px] font-semibold text-slate-500">
                PDF unavailable
              </span>
            </div>
          </div>
        </div>
      </div>

      {/* ------------------------------------------------------------------ */}
      {/* AUDIT SELECTOR */}
      {/* ------------------------------------------------------------------ */}

      <Panel className="p-4 sm:p-5">
        <div className="mb-3 flex items-center gap-2">
          <FolderOpen
            size={15}
            className="text-slate-500"
          />

          <h2 className="text-sm font-semibold text-slate-900">
            Selected audit
          </h2>
        </div>

        {audits.length === 0 ? (
          <EmptyState
            title="No saved audits"
            description="Run or import an audit before generating an export."
          />
        ) : (
          <>
            <label
              htmlFor="exports-audit"
              className="mb-2 block text-xs font-semibold text-slate-700"
            >
              Website audit
            </label>

            <select
              id="exports-audit"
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
                </option>
              ))}
            </select>

            {activeAudit && (
              <div className="mt-3 flex flex-wrap items-center justify-between gap-2 border-t border-slate-100 pt-3">
                <span className="break-all text-xs text-slate-600">
                  {getAuditTitle(activeAudit)}
                </span>

                <div className="flex flex-wrap gap-2">
                  <span className="rounded-full bg-slate-100 px-2.5 py-1 text-[10px] font-semibold text-slate-600">
                    {formatLabel(activeAudit.status)}
                  </span>

                  {activeAudit.archived && (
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

      {!activeAuditId ? (
        <EmptyState
          title="Select an audit"
          description="Choose an audit to generate and review its exports."
        />
      ) : (
        <>
          {/* -------------------------------------------------------------- */}
          {/* EXPORT METRICS */}
          {/* -------------------------------------------------------------- */}

          {exportsQuery.isError && (
            <ErrorNotice
              error={exportsQuery.error}
              retry={() => void exportsQuery.refetch()}
            />
          )}

          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 xl:grid-cols-4">
            <Metric
              label="Total exports"
              value={formatNumber(totalExports)}
              description="All export records saved in the selected audit."
              icon={<Archive size={18} />}
            />

            <Metric
              label="Completed on this page"
              value={formatNumber(exportSummary.completed)}
              description="Completed exports in the current history page."
              icon={<Check size={18} />}
            />

            <Metric
              label="Failed on this page"
              value={formatNumber(exportSummary.failed)}
              description="Failed export records in the current history page."
              icon={<AlertCircle size={18} />}
            />

            <Metric
              label="Stored file size"
              value={formatBytes(exportSummary.totalBytes)}
              description="Combined size of export files on the current history page."
              icon={<Download size={18} />}
            />
          </div>

          {/* -------------------------------------------------------------- */}
          {/* CREATE EXPORT */}
          {/* -------------------------------------------------------------- */}

          <Panel>
            <button
              type="button"
              onClick={() =>
                setShowCreatePanel((current) => !current)
              }
              aria-expanded={showCreatePanel}
              className="flex w-full items-center justify-between gap-3 px-4 py-4 text-left sm:px-5"
            >
              <div className="flex items-center gap-3">
                <div className="flex h-9 w-9 items-center justify-center rounded-lg bg-blue-50 text-blue-700">
                  <Plus size={18} />
                </div>

                <div>
                  <h2 className="text-sm font-semibold text-slate-900">
                    Create a new export
                  </h2>

                  <p className="mt-1 text-[11px] text-slate-500">
                    Select an export format and the datasets to include.
                  </p>
                </div>
              </div>

              <span className="text-xs font-semibold text-blue-700">
                {showCreatePanel ? 'Hide' : 'Configure'}
              </span>
            </button>

            {showCreatePanel && (
              <div className="space-y-5 border-t border-slate-100 p-4 sm:p-5">

                {/* Format selection */}

                <section>
                  <h3 className="mb-3 text-xs font-semibold text-slate-800">
                    Export format
                  </h3>

                  <div className="grid grid-cols-1 gap-3 md:grid-cols-3">
                    {EXPORT_FORMATS.map((format) => {
                      const selected =
                        selectedFormat === format.value;

                      return (
                        <button
                          key={format.value}
                          type="button"
                          aria-pressed={selected}
                          onClick={() =>
                            setSelectedFormat(format.value)
                          }
                          className={`rounded-xl border p-4 text-left transition ${
                            selected
                              ? 'border-blue-500 bg-blue-50/50 ring-1 ring-blue-200'
                              : 'border-slate-200 bg-white hover:bg-slate-50'
                          }`}
                        >
                          <div className="flex items-center justify-between gap-2">
                            <FormatIcon
                              format={format.value}
                              size={23}
                            />

                            <span
                              className={`flex h-5 w-5 items-center justify-center rounded-full border ${
                                selected
                                  ? 'border-blue-600 bg-blue-600 text-white'
                                  : 'border-slate-300'
                              }`}
                            >
                              {selected && (
                                <Check size={12} />
                              )}
                            </span>
                          </div>

                          <h4 className="mt-3 text-xs font-semibold text-slate-900">
                            {format.label}
                          </h4>

                          <p className="mt-1 text-[10px] leading-5 text-slate-500">
                            {format.description}
                          </p>

                          <span className="mt-2 inline-block rounded bg-slate-100 px-2 py-1 text-[10px] font-medium text-slate-600">
                            {format.extension}
                          </span>
                        </button>
                      );
                    })}
                  </div>
                </section>

                {/* Dataset selection */}

                <section>
                  <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
                    <div>
                      <h3 className="text-xs font-semibold text-slate-800">
                        Include datasets
                      </h3>

                      <p className="mt-1 text-[10px] text-slate-500">
                        Choose which audit datasets should be included.
                      </p>
                    </div>

                    <div className="flex gap-2">
                      <button
                        type="button"
                        onClick={selectAllDatasets}
                        className="text-[10px] font-semibold text-blue-700 hover:underline"
                      >
                        Select all
                      </button>

                      <span className="text-slate-300">
                        |
                      </span>

                      <button
                        type="button"
                        onClick={clearDatasets}
                        className="text-[10px] font-semibold text-slate-500 hover:underline"
                      >
                        Clear
                      </button>
                    </div>
                  </div>

                  <div className="grid grid-cols-1 gap-2 sm:grid-cols-2 xl:grid-cols-3">
                    {AVAILABLE_DATASETS.map((dataset) => {
                      const checked =
                        selectedDatasets.includes(
                          dataset.value,
                        );

                      return (
                        <label
                          key={dataset.value}
                          className={`flex cursor-pointer items-start gap-3 rounded-lg border p-3 transition ${
                            checked
                              ? 'border-blue-200 bg-blue-50/40'
                              : 'border-slate-200 hover:bg-slate-50'
                          }`}
                        >
                          <input
                            type="checkbox"
                            checked={checked}
                            onChange={() =>
                              toggleDataset(dataset.value)
                            }
                            className="mt-0.5 h-4 w-4 rounded border-slate-300 accent-blue-600"
                          />

                          <span className="min-w-0 flex-1">
                            <span className="block text-xs font-semibold text-slate-800">
                              {dataset.label}
                            </span>

                            <span className="mt-1 block text-[10px] leading-5 text-slate-500">
                              {dataset.description}
                            </span>
                          </span>
                        </label>
                      );
                    })}
                  </div>

                  <p className="mt-3 text-[10px] text-slate-500">
                    {selectedDatasets.length} of{' '}
                    {AVAILABLE_DATASETS.length} datasets selected.
                  </p>
                </section>

                {/* Include empty datasets */}

                <label className="flex cursor-pointer items-start gap-3 rounded-lg border border-slate-200 p-3">
                  <input
                    type="checkbox"
                    checked={includeEmptyDatasets}
                    onChange={(event) =>
                      setIncludeEmptyDatasets(
                        event.target.checked,
                      )
                    }
                    className="mt-0.5 h-4 w-4 rounded border-slate-300 accent-blue-600"
                  />

                  <span>
                    <span className="block text-xs font-semibold text-slate-800">
                      Include empty datasets
                    </span>

                    <span className="mt-1 block text-[10px] leading-5 text-slate-500">
                      Include selected datasets even when they contain
                      zero records. When disabled, empty datasets are
                      omitted from the export.
                    </span>
                  </span>
                </label>

                {/* Archived audit notice */}

                {activeAudit?.archived && (
                  <div className="rounded-lg border border-amber-200 bg-amber-50 p-3">
                    <p className="text-xs font-semibold text-amber-900">
                      Archived audit selected
                    </p>

                    <p className="mt-1 text-[11px] leading-5 text-amber-800">
                      The export API operates on stored audit data.
                      Export availability depends on the archive
                      containing the requested records.
                    </p>
                  </div>
                )}

                {/* Mutation error */}

                {createExportMutation.isError && (
                  <div
                    className="rounded-lg border border-red-200 bg-red-50 p-3"
                    role="alert"
                  >
                    <div className="flex items-start gap-2">
                      <AlertCircle
                        size={15}
                        className="mt-0.5 shrink-0 text-red-600"
                      />

                      <div>
                        <p className="text-xs font-semibold text-red-800">
                          Export generation failed
                        </p>

                        <p className="mt-1 break-words text-[11px] leading-5 text-red-700">
                          {getErrorMessage(
                            createExportMutation.error,
                          )}
                        </p>
                      </div>
                    </div>
                  </div>
                )}

                {/* Mutation success */}

                {createExportMutation.isSuccess && (
                  <div className="rounded-lg border border-emerald-200 bg-emerald-50 p-3">
                    <div className="flex items-start gap-2">
                      <Check
                        size={15}
                        className="mt-0.5 text-emerald-700"
                      />

                      <div>
                        <p className="text-xs font-semibold text-emerald-800">
                          Export created successfully
                        </p>

                        <p className="mt-1 text-[11px] leading-5 text-emerald-700">
                          {createExportMutation.data.message}
                        </p>
                      </div>
                    </div>
                  </div>
                )}

                {/* Submit */}

                <div className="flex flex-col justify-between gap-3 border-t border-slate-100 pt-4 sm:flex-row sm:items-center">
                  <div>
                    <p className="text-xs font-semibold text-slate-800">
                      Ready to generate?
                    </p>

                    <p className="mt-1 text-[10px] text-slate-500">
                      {formatLabel(selectedFormat)} ·{' '}
                      {selectedDatasets.length} datasets
                    </p>
                  </div>

                  <button
                    type="button"
                    disabled={
                      !activeAuditId ||
                      selectedDatasets.length === 0 ||
                      createExportMutation.isPending
                    }
                    onClick={createExport}
                    className="inline-flex h-10 items-center justify-center gap-2 rounded-lg bg-blue-600 px-5 text-xs font-semibold text-white hover:bg-blue-700 disabled:cursor-not-allowed disabled:opacity-50"
                  >
                    {createExportMutation.isPending ? (
                      <LoaderCircle
                        size={15}
                        className="animate-spin"
                      />
                    ) : (
                      <Plus size={15} />
                    )}

                    {createExportMutation.isPending
                      ? 'Generating export...'
                      : 'Generate export'}
                  </button>
                </div>

                {selectedDatasets.length === 0 && (
                  <p className="text-[11px] text-red-600">
                    Select at least one dataset before generating an export.
                  </p>
                )}
              </div>
            )}
          </Panel>

          {/* -------------------------------------------------------------- */}
          {/* SELECTED EXPORT DETAILS */}
          {/* -------------------------------------------------------------- */}

          {selectedExportId && (
            <Panel>
              <div className="flex items-center justify-between gap-3 border-b border-slate-100 px-4 py-4 sm:px-5">
                <div className="flex items-center gap-2">
                  <File
                    size={16}
                    className="text-slate-500"
                  />

                  <h2 className="text-sm font-semibold text-slate-900">
                    Selected export details
                  </h2>
                </div>

                <button
                  type="button"
                  onClick={() =>
                    setSelectedExportId('')
                  }
                  className="rounded-md p-1 text-slate-400 hover:bg-slate-100 hover:text-slate-700"
                  aria-label="Close export details"
                >
                  <X size={15} />
                </button>
              </div>

              {selectedExportQuery.isLoading ? (
                <Loading label="Loading export details..." />
              ) : selectedExportQuery.isError ? (
                <ErrorNotice
                  error={selectedExportQuery.error}
                  retry={() =>
                    void selectedExportQuery.refetch()
                  }
                />
              ) : selectedExport ? (
                <div className="space-y-4 p-4 sm:p-5">
                  <div className="flex flex-wrap items-center gap-3">
                    <FormatIcon
                      format={getExportFormat(selectedExport)}
                      size={26}
                    />

                    <div className="min-w-0 flex-1">
                      <h3 className="break-all text-xs font-semibold text-slate-900">
                        {getExportFileName(selectedExport)}
                      </h3>

                      <p className="mt-1 text-[10px] text-slate-500">
                        {selectedExport.export_id}
                      </p>
                    </div>

                    <ExportStatusBadge
                      status={getExportStatus(selectedExport)}
                    />
                  </div>

                  <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 xl:grid-cols-4">
                    {[
                      {
                        label: 'Format',
                        value: getExportFormat(selectedExport).toUpperCase(),
                      },
                      {
                        label: 'File size',
                        value: formatBytes(selectedExport.file_size_bytes),
                      },
                      {
                        label: 'Created',
                        value: formatDate(selectedExport.created_at),
                      },
                      {
                        label: 'Completed',
                        value: formatDate(selectedExport.completed_at),
                      },
                    ].map((item) => (
                      <div
                        key={item.label}
                        className="rounded-lg bg-slate-50 p-3"
                      >
                        <p className="text-[10px] font-semibold text-slate-500">
                          {item.label}
                        </p>

                        <p className="mt-1 break-words text-[11px] text-slate-800">
                          {item.value}
                        </p>
                      </div>
                    ))}
                  </div>

                  {selectedExport.record_counts && (
                    <section>
                      <h4 className="mb-2 text-xs font-semibold text-slate-800">
                        Exported record counts
                      </h4>

                      <div className="grid grid-cols-1 gap-2 sm:grid-cols-2 xl:grid-cols-3">
                        {Object.entries(
                          selectedExport.record_counts,
                        ).map(([dataset, count]) => (
                          <div
                            key={dataset}
                            className="flex items-center justify-between gap-3 rounded-lg border border-slate-200 px-3 py-2"
                          >
                            <span className="text-[11px] text-slate-600">
                              {formatLabel(dataset)}
                            </span>

                            <span className="text-[11px] font-semibold tabular-nums text-slate-900">
                              {formatNumber(count)}
                            </span>
                          </div>
                        ))}
                      </div>
                    </section>
                  )}

                  {selectedExport.datasets && (
                    <section>
                      <h4 className="mb-2 text-xs font-semibold text-slate-800">
                        Included datasets
                      </h4>

                      <div className="flex flex-wrap gap-2">
                        {selectedExport.datasets.map(
                          (dataset) => (
                            <span
                              key={dataset}
                              className="rounded-full bg-slate-100 px-2.5 py-1 text-[10px] font-medium text-slate-700"
                            >
                              {formatLabel(dataset)}
                            </span>
                          ),
                        )}
                      </div>
                    </section>
                  )}

                  {isExportAvailable(selectedExport) && (
                    <div className="flex justify-end border-t border-slate-100 pt-4">
                      <a
                        href={exportApi.downloadUrl(
                          activeAuditId,
                          selectedExport.export_id,
                        )}
                        download={getExportFileName(selectedExport)}
                        className="inline-flex h-10 items-center justify-center gap-2 rounded-lg bg-blue-600 px-4 text-xs font-semibold text-white hover:bg-blue-700"
                      >
                        <ArrowDownToLine size={15} />
                        Download export
                      </a>
                    </div>
                  )}
                </div>
              ) : (
                <EmptyState
                  title="Export details unavailable"
                  description="The selected export was not returned by the API."
                />
              )}
            </Panel>
          )}

          {/* -------------------------------------------------------------- */}
          {/* EXPORT HISTORY */}
          {/* -------------------------------------------------------------- */}

          <Panel>
            <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-200 px-4 py-4 sm:px-5">
              <div>
                <h2 className="text-sm font-semibold text-slate-900">
                  Export history
                </h2>

                <p className="mt-1 text-[11px] text-slate-500">
                  Previously generated files stored in the selected audit.
                </p>
              </div>

              <button
                type="button"
                onClick={() =>
                  void exportsQuery.refetch()
                }
                disabled={exportsQuery.isFetching}
                className="inline-flex h-8 items-center gap-2 rounded-lg border border-slate-200 px-3 text-[10px] font-semibold text-slate-600 hover:bg-slate-50 disabled:opacity-50"
              >
                <RefreshCw
                  size={12}
                  className={
                    exportsQuery.isFetching
                      ? 'animate-spin'
                      : ''
                  }
                />

                Refresh history
              </button>
            </div>

            {exportsQuery.isLoading &&
            !exportsQuery.data ? (
              <Loading label="Loading export history..." />
            ) : exportsQuery.isError ? (
              <ErrorNotice
                error={exportsQuery.error}
                retry={() =>
                  void exportsQuery.refetch()
                }
              />
            ) : exportRecords.length === 0 ? (
              <EmptyState
                title="No previous exports"
                description="Generated exports will appear here after you create your first file."
                icon={<Archive size={22} />}
              />
            ) : (
              <>
                <div className="divide-y divide-slate-100">
                  {exportRecords.map((record) => {
                    const format =
                      getExportFormat(record);

                    const status =
                      getExportStatus(record);

                    return (
                      <article
                        key={record.export_id}
                        className="flex flex-col gap-3 px-4 py-4 hover:bg-slate-50/70 sm:flex-row sm:items-center sm:px-5"
                      >
                        <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-lg bg-slate-100">
                          <FormatIcon
                            format={format}
                            size={21}
                          />
                        </div>

                        <div className="min-w-0 flex-1">
                          <div className="flex flex-wrap items-center gap-2">
                            <h3 className="break-all text-xs font-semibold text-slate-900">
                              {getExportFileName(record)}
                            </h3>

                            <ExportStatusBadge
                              status={status}
                            />
                          </div>

                          <div className="mt-2 flex flex-wrap gap-x-4 gap-y-1 text-[10px] text-slate-500">
                            <span>
                              Format: {format.toUpperCase()}
                            </span>

                            <span>
                              Size: {formatBytes(record.file_size_bytes)}
                            </span>

                            <span>
                              Created: {formatDate(record.created_at)}
                            </span>
                          </div>

                          {record.record_counts && (
                            <div className="mt-2 flex flex-wrap gap-2">
                              {Object.entries(
                                record.record_counts,
                              ).map(([dataset, count]) => (
                                <span
                                  key={dataset}
                                  className="rounded-full bg-slate-100 px-2 py-1 text-[9px] text-slate-600"
                                >
                                  {formatLabel(dataset)}:{' '}
                                  {formatNumber(count)}
                                </span>
                              ))}
                            </div>
                          )}
                        </div>

                        <div className="flex shrink-0 flex-wrap items-center gap-2">
                          <button
                            type="button"
                            onClick={() =>
                              setSelectedExportId(
                                record.export_id,
                              )
                            }
                            className="inline-flex h-8 items-center justify-center rounded-lg border border-slate-200 px-3 text-[10px] font-semibold text-slate-600 hover:bg-slate-50"
                          >
                            Details
                          </button>

                          {isExportAvailable(record) && (
                            <a
                              href={exportApi.downloadUrl(
                                activeAuditId,
                                record.export_id,
                              )}
                              download={getExportFileName(record)}
                              className="inline-flex h-8 items-center justify-center gap-1.5 rounded-lg bg-blue-600 px-3 text-[10px] font-semibold text-white hover:bg-blue-700"
                            >
                              <Download size={12} />
                              Download
                            </a>
                          )}
                        </div>
                      </article>
                    );
                  })}
                </div>

                <Pagination
                  total={totalExports}
                  limit={limit}
                  offset={offset}
                  onPage={setOffset}
                  onLimit={(next) => {
                    setLimit(next);
                    setOffset(0);
                  }}
                />
              </>
            )}
          </Panel>

          {/* -------------------------------------------------------------- */}
          {/* REPORTING INFORMATION */}
          {/* -------------------------------------------------------------- */}

          <Panel className="p-4">
            <div className="flex items-start gap-3">
              <ShieldCheck
                size={16}
                className="mt-0.5 shrink-0 text-slate-500"
              />

              <div>
                <h3 className="text-xs font-semibold text-slate-800">
                  Export integrity and audit isolation
                </h3>

                <p className="mt-1 text-[11px] leading-5 text-slate-500">
                  Exports are generated against the selected audit.
                  The backend stores export metadata in that audit's
                  export manifest and provides a dedicated download
                  endpoint. CSV and spreadsheet values are normalized
                  by the backend to protect against spreadsheet formula
                  injection. ZIP packages are generated by the existing
                  backend export implementation.
                </p>
              </div>
            </div>
          </Panel>
        </>
      )}

      {/* ------------------------------------------------------------------ */}
      {/* FOOTER */}
      {/* ------------------------------------------------------------------ */}

      <footer className="flex flex-wrap items-center justify-between gap-2 border-t border-slate-200 pt-4 text-[10px] text-slate-400">
        <span className="inline-flex items-center gap-2">
          <Archive size={12} />
          Exports · CSV · Excel · ZIP
        </span>

        <span>SEO Auditor</span>
      </footer>
    </main>
  );
}

export default ExportsPage;
