
/**
 * SEO Auditor — Data Table Pagination
 *
 * Phase 8: React Foundation & Design System
 *
 * Technology:
 * - React 19
 * - TanStack Table v8
 * - Lucide React
 * - TypeScript 5.9
 *
 * Responsibilities:
 * - Client-side and server-side pagination.
 * - Previous and next page navigation.
 * - First and last page navigation.
 * - Configurable page sizes.
 * - Current page and record information.
 * - Unknown total page count support.
 * - Controlled next-page availability.
 *
 * The parent feature page is responsible for fetching
 * the requested page from the FastAPI backend.
 */

import {
  ChevronFirst,
  ChevronLast,
  ChevronLeft,
  ChevronRight,
} from 'lucide-react';

import type { Table as TanStackTable } from '@tanstack/react-table';

// ============================================================
// PUBLIC TYPES
// ============================================================

export interface DataTablePaginationProps<TData> {
  /**
   * TanStack table instance supplied by DataTable.tsx.
   */
  table: TanStackTable<TData>;

  /**
   * Total number of records across all pages.
   *
   * Supply this value when using server-side pagination.
   */
  totalRows?: number;

  /**
   * Total number of pages.
   *
   * Use -1 when the total page count is unknown.
   */
  totalPages?: number;

  /**
   * Explicitly indicate whether another page exists.
   *
   * Useful when the backend uses cursor pagination
   * or does not provide a total page count.
   */
  hasNextPage?: boolean;

  /**
   * Available page-size options.
   */
  pageSizeOptions?: number[];

  /**
   * Display page-size selector.
   */
  showPageSizeSelector?: boolean;

  /**
   * Display record count information.
   */
  showTotalRows?: boolean;

  /**
   * Display first and last page controls.
   */
  showBoundaryButtons?: boolean;

  /**
   * Additional CSS classes.
   */
  className?: string;
}

// ============================================================
// HELPERS
// ============================================================

function formatCount(value: number): string {
  return new Intl.NumberFormat().format(value);
}

function getRecordRange(
  pageIndex: number,
  pageSize: number,
  visibleRows: number,
  totalRows?: number,
): {
  start: number;
  end: number;
} {
  if (visibleRows <= 0) {
    return {
      start: 0,
      end: 0,
    };
  }

  const start = pageIndex * pageSize + 1;

  const calculatedEnd = start + visibleRows - 1;

  const end =
    totalRows === undefined
      ? calculatedEnd
      : Math.min(calculatedEnd, totalRows);

  return {
    start,
    end,
  };
}

// ============================================================
// MAIN PAGINATION COMPONENT
// ============================================================

export function DataTablePagination<TData>({
  table,

  totalRows,
  totalPages,
  hasNextPage,

  pageSizeOptions = [10, 25, 50, 100],

  showPageSizeSelector = true,
  showTotalRows = true,
  showBoundaryButtons = true,

  className = '',
}: DataTablePaginationProps<TData>) {
  // ----------------------------------------------------------
  // CURRENT PAGINATION STATE
  // ----------------------------------------------------------

  const pagination = table.getState().pagination;

  const pageIndex = pagination.pageIndex;

  const pageSize = pagination.pageSize;

  // ----------------------------------------------------------
  // RECORD COUNTS
  // ----------------------------------------------------------

  const visibleRows =
    table.getRowModel().rows.length;

  /**
   * For manual/server pagination, the table only knows
   * about the records in the current response unless
   * a totalRows value is explicitly supplied.
   *
   * Do not treat the current page length as the
   * total number of records across all pages.
   */
  const isManualPagination =
    table.options.manualPagination === true;

  const resolvedTotalRows =
    totalRows ??
    (
      isManualPagination
        ? undefined
        : table.getRowCount()
    );

  const safeTotalRows =
    resolvedTotalRows === undefined
      ? undefined
      : Math.max(0, resolvedTotalRows);

  const { start, end } = getRecordRange(
    pageIndex,
    pageSize,
    visibleRows,
    safeTotalRows,
  );

  // ----------------------------------------------------------
  // PAGE COUNTS
  // ----------------------------------------------------------

  const tablePageCount = table.getPageCount();

  const resolvedPageCount =
    totalPages ?? tablePageCount;

  const hasKnownPageCount =
    resolvedPageCount >= 0;

  // ----------------------------------------------------------
  // NAVIGATION STATE
  // ----------------------------------------------------------

  const canGoToPreviousPage =
    table.getCanPreviousPage();

  const canGoToNextPage =
    hasNextPage ??
    (
      hasKnownPageCount
        ? pageIndex < resolvedPageCount - 1
        : table.getCanNextPage()
    );

  const canGoToLastPage =
    hasKnownPageCount &&
    resolvedPageCount > 0 &&
    pageIndex < resolvedPageCount - 1;

  // ----------------------------------------------------------
  // PAGE SIZE OPTIONS
  // ----------------------------------------------------------

  const normalizedPageSizes = Array.from(
    new Set(
      pageSizeOptions.filter(
        (size) =>
          Number.isInteger(size) && size > 0,
      ),
    ),
  ).sort((a, b) => a - b);

  const availablePageSizes = Array.from(
    new Set([
      ...normalizedPageSizes,
      pageSize,
    ]),
  ).sort((a, b) => a - b);

  // ----------------------------------------------------------
  // RENDER
  // ----------------------------------------------------------

  return (
    <div
      className={[
        'flex w-full flex-col gap-3',
        'px-3 py-3 sm:flex-row sm:items-center',
        'sm:justify-between sm:px-4',
        className,
      ]
        .filter(Boolean)
        .join(' ')}
    >
      {/* ====================================================
          LEFT SECTION — RECORD INFORMATION
          ==================================================== */}

      <div className="flex min-w-0 flex-wrap items-center gap-3">

        {showTotalRows && (
          <p
            className="text-xs text-slate-500"
            aria-live="polite"
            aria-atomic="true"
          >
            {visibleRows === 0 ? (
              'No records to display'
            ) : (
              <>
                Showing{' '}
                <span className="font-semibold text-slate-700">
                  {formatCount(start)}
                </span>

                {' – '}

                <span className="font-semibold text-slate-700">
                  {formatCount(end)}
                </span>

                {safeTotalRows !== undefined && (
                  <>
                    {' of '}

                    <span className="font-semibold text-slate-700">
                      {formatCount(safeTotalRows)}
                    </span>
                  </>
                )}

                {' records'}
              </>
            )}
          </p>
        )}

        {/* Page-size selector */}

        {showPageSizeSelector && (
          <div className="flex items-center gap-2">
            <label className="whitespace-nowrap text-xs text-slate-500">
              Rows per page

              <select
                value={pageSize}
                onChange={(event) => {
                  const nextPageSize = Number(
                    event.target.value,
                  );

                  if (
                    Number.isInteger(nextPageSize) &&
                    nextPageSize > 0
                  ) {
                    table.setPageSize(nextPageSize);
                  }
                }}
                aria-label="Select rows per page"
                className={[
                  'ml-2 h-8 rounded-lg',
                  'border border-slate-200 bg-white',
                  'px-2 text-xs font-medium',
                  'text-slate-700 outline-none',
                  'transition-colors hover:border-slate-300',
                  'focus-visible:border-blue-500',
                  'focus-visible:ring-2',
                  'focus-visible:ring-blue-100',
                ].join(' ')}
              >
                {availablePageSizes.map((size) => (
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
        )}
      </div>

      {/* ====================================================
          RIGHT SECTION — PAGE NAVIGATION
          ==================================================== */}

      <div className="flex flex-wrap items-center gap-2">

        {/* Current page information */}

        <div
          className="mr-1 flex items-center gap-1.5 text-xs text-slate-500"
          aria-live="polite"
        >
          <span>Page</span>

          <span className="font-semibold text-slate-700">
            {formatCount(pageIndex + 1)}
          </span>

          <span>of</span>

          <span className="font-semibold text-slate-700">
            {hasKnownPageCount
              ? formatCount(resolvedPageCount)
              : '—'}
          </span>
        </div>

        {/* First page */}

        {showBoundaryButtons && (
          <button
            type="button"
            onClick={() => table.setPageIndex(0)}
            disabled={!canGoToPreviousPage}
            aria-label="Go to first page"
            title="First page"
            className={[
              'flex h-8 w-8 items-center justify-center',
              'rounded-lg border border-slate-200 bg-white',
              'text-slate-500 transition-colors',
              'hover:bg-slate-50 hover:text-slate-800',
              'focus-visible:outline-2',
              'focus-visible:outline-offset-2',
              'focus-visible:outline-blue-500',
              'disabled:cursor-not-allowed',
              'disabled:opacity-40',
              'disabled:hover:bg-white',
            ].join(' ')}
          >
            <ChevronFirst
              size={16}
              aria-hidden="true"
            />
          </button>
        )}

        {/* Previous page */}

        <button
          type="button"
          onClick={() => table.previousPage()}
          disabled={!canGoToPreviousPage}
          aria-label="Go to previous page"
          title="Previous page"
          className={[
            'flex h-8 w-8 items-center justify-center',
            'rounded-lg border border-slate-200 bg-white',
            'text-slate-500 transition-colors',
            'hover:bg-slate-50 hover:text-slate-800',
            'focus-visible:outline-2',
            'focus-visible:outline-offset-2',
            'focus-visible:outline-blue-500',
            'disabled:cursor-not-allowed',
            'disabled:opacity-40',
            'disabled:hover:bg-white',
          ].join(' ')}
        >
          <ChevronLeft
            size={16}
            aria-hidden="true"
          />
        </button>

        {/* Next page */}

        <button
          type="button"
          onClick={() => table.nextPage()}
          disabled={!canGoToNextPage}
          aria-label="Go to next page"
          title="Next page"
          className={[
            'flex h-8 w-8 items-center justify-center',
            'rounded-lg border border-slate-200 bg-white',
            'text-slate-500 transition-colors',
            'hover:bg-slate-50 hover:text-slate-800',
            'focus-visible:outline-2',
            'focus-visible:outline-offset-2',
            'focus-visible:outline-blue-500',
            'disabled:cursor-not-allowed',
            'disabled:opacity-40',
            'disabled:hover:bg-white',
          ].join(' ')}
        >
          <ChevronRight
            size={16}
            aria-hidden="true"
          />
        </button>

        {/* Last page */}

        {showBoundaryButtons && (
          <button
            type="button"
            onClick={() =>
              table.setPageIndex(
                Math.max(0, resolvedPageCount - 1),
              )
            }
            disabled={!canGoToLastPage}
            aria-label="Go to last page"
            title="Last page"
            className={[
              'flex h-8 w-8 items-center justify-center',
              'rounded-lg border border-slate-200 bg-white',
              'text-slate-500 transition-colors',
              'hover:bg-slate-50 hover:text-slate-800',
              'focus-visible:outline-2',
              'focus-visible:outline-offset-2',
              'focus-visible:outline-blue-500',
              'disabled:cursor-not-allowed',
              'disabled:opacity-40',
              'disabled:hover:bg-white',
            ].join(' ')}
          >
            <ChevronLast
              size={16}
              aria-hidden="true"
            />
          </button>
        )}
      </div>
    </div>
  );
}

export default DataTablePagination;
