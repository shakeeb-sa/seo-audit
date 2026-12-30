
/**
 * SEO Auditor — Reusable Data Table
 *
 * Phase 8: React Foundation & Design System
 *
 * Technology:
 * - React 19
 * - TanStack Table v8
 * - TanStack Virtual v3
 * - TypeScript 5.9
 *
 * Responsibilities:
 * - Provide reusable strongly typed table rendering.
 * - Support virtual scrolling for large datasets.
 * - Support client-side and server-side sorting.
 * - Support client-side and server-side pagination.
 * - Support controlled and uncontrolled row selection.
 * - Support custom toolbars and pagination components.
 * - Provide loading, error and empty states.
 *
 * This component intentionally does not make API requests.
 * Feature pages are responsible for loading their data.
 */

import {
  useRef,
  useState,
  type CSSProperties,
  type ReactNode,
} from 'react';

import {
  flexRender,
  getCoreRowModel,
  getPaginationRowModel,
  getSortedRowModel,
  useReactTable,
  type ColumnDef,
  type PaginationState,
  type RowSelectionState,
  type SortingState,
  type Table as TanStackTable,
  type Updater,
} from '@tanstack/react-table';

import { useVirtualizer } from '@tanstack/react-virtual';

import {
  ArrowDown,
  ArrowUp,
  ArrowUpDown,
  AlertCircle,
  Loader2,
  SearchX,
} from 'lucide-react';

// ============================================================
// PUBLIC TYPES
// ============================================================

/**
 * Callback used to receive the active TanStack table instance.
 *
 * This allows DataTableToolbar and DataTablePagination
 * to operate on the same table without duplicating state.
 */
export type DataTableRenderSlot<TData> = (
  table: TanStackTable<TData>
) => ReactNode;

/**
 * Reusable DataTable configuration.
 *
 * TData represents the type of each table row.
 */
export interface DataTableProps<TData> {
  /**
   * Table column definitions.
   *
   * Use TanStack ColumnDef<TData, TValue>.
   */
  columns: ColumnDef<TData, unknown>[];

  /**
   * Records displayed by the table.
   */
  data: TData[];

  /**
   * Stable row identifier.
   *
   * Recommended for server-loaded records.
   */
  getRowId?: (
    originalRow: TData,
    index: number,
    parent?: unknown
  ) => string;

  /**
   * Display a loading state.
   */
  isLoading?: boolean;

  /**
   * Optional error message or custom error element.
   */
  error?: ReactNode | null;

  /**
   * Message displayed when the table has no records.
   */
  emptyMessage?: string;

  /**
   * Optional custom empty-state content.
   */
  emptyState?: ReactNode;

  /**
   * Optional toolbar renderer.
   *
   * Receives the current TanStack table instance.
   */
  renderToolbar?: DataTableRenderSlot<TData>;

  /**
   * Optional pagination renderer.
   *
   * Receives the current TanStack table instance.
   */
  renderPagination?: DataTableRenderSlot<TData>;

  /**
   * Controlled pagination state.
   *
   * If omitted, the component manages pagination internally.
   */
  pagination?: PaginationState;

  /**
   * Initial pagination state for uncontrolled usage.
   */
  initialPageSize?: number;

  /**
   * Pagination change callback.
   */
  onPaginationChange?: (
    pagination: PaginationState
  ) => void;

  /**
   * Enable server-side pagination.
   */
  manualPagination?: boolean;

  /**
   * Total number of pages for server-side pagination.
   *
   * Use -1 when the total page count is unknown.
   */
  pageCount?: number;

  /**
   * Controlled sorting state.
   *
   * If omitted, the component manages sorting internally.
   */
  sorting?: SortingState;

  /**
   * Sorting change callback.
   */
  onSortingChange?: (
    sorting: SortingState
  ) => void;

  /**
   * Enable server-side sorting.
   */
  manualSorting?: boolean;

  /**
   * Enable row selection.
   */
  enableRowSelection?: boolean;

  /**
   * Controlled row selection state.
   *
   * If omitted, the component manages selection internally.
   */
  rowSelection?: RowSelectionState;

  /**
   * Row selection change callback.
   */
  onRowSelectionChange?: (
    selection: RowSelectionState
  ) => void;

  /**
   * Optional row click callback.
   */
  onRowClick?: (row: TData) => void;

  /**
   * Enable row virtualization.
   *
   * Defaults to true.
   */
  enableVirtualization?: boolean;

  /**
   * Scroll viewport height.
   *
   * Defaults to 560 pixels.
   */
  height?: number | string;

  /**
   * Estimated row height in pixels.
   *
   * Defaults to 48 pixels.
   */
  estimateRowHeight?: number;

  /**
   * Number of additional rows rendered outside
   * the visible viewport.
   *
   * Defaults to 8.
   */
  overscan?: number;

  /**
   * Additional class for the outer table container.
   */
  className?: string;

  /**
   * Additional class for the scroll viewport.
   */
  viewportClassName?: string;

  /**
   * Accessible table description.
   */
  ariaLabel?: string;
}

// ============================================================
// INTERNAL HELPERS
// ============================================================

/**
 * Resolve TanStack state updater values.
 *
 * TanStack callbacks can provide either a direct value
 * or a function that receives the previous state.
 */
function resolveUpdater<T>(
  updater: Updater<T>,
  previous: T
): T {
  return typeof updater === 'function'
    ? (updater as (old: T) => T)(previous)
    : updater;
}

/**
 * Convert a height value to a valid CSS height.
 */
function getViewportHeight(
  height: number | string
): CSSProperties['height'] {
  return typeof height === 'number'
    ? `${height}px`
    : height;
}

// ============================================================
// SORT INDICATOR
// ============================================================

interface SortIndicatorProps {
  direction: false | 'asc' | 'desc';
}

function SortIndicator({
  direction,
}: SortIndicatorProps) {
  if (direction === 'asc') {
    return (
      <ArrowUp
        size={14}
        className="shrink-0 text-blue-600"
        aria-label="Sorted ascending"
      />
    );
  }

  if (direction === 'desc') {
    return (
      <ArrowDown
        size={14}
        className="shrink-0 text-blue-600"
        aria-label="Sorted descending"
      />
    );
  }

  return (
    <ArrowUpDown
      size={14}
      className="shrink-0 text-slate-300 opacity-0 transition-opacity group-hover:opacity-100"
      aria-hidden="true"
    />
  );
}

// ============================================================
// DEFAULT EMPTY STATE
// ============================================================

interface EmptyStateProps {
  message: string;
}

function EmptyState({
  message,
}: EmptyStateProps) {
  return (
    <div className="flex min-h-64 flex-col items-center justify-center px-6 py-12 text-center">
      <div className="mb-4 flex h-12 w-12 items-center justify-center rounded-xl bg-slate-100 text-slate-400">
        <SearchX size={23} />
      </div>

      <p className="text-sm font-medium text-slate-700">
        No records found
      </p>

      <p className="mt-1 max-w-md text-xs leading-5 text-slate-500">
        {message}
      </p>
    </div>
  );
}

// ============================================================
// DEFAULT ERROR STATE
// ============================================================

function DefaultErrorState() {
  return (
    <div
      role="alert"
      className="flex min-h-64 flex-col items-center justify-center px-6 py-12 text-center"
    >
      <div className="mb-4 flex h-12 w-12 items-center justify-center rounded-xl bg-red-50 text-red-500">
        <AlertCircle size={23} />
      </div>

      <p className="text-sm font-semibold text-slate-800">
        Unable to display table data
      </p>

      <p className="mt-1 max-w-md text-xs leading-5 text-slate-500">
        An error occurred while loading the records. Check the data source and try again.
      </p>
    </div>
  );
}

// ============================================================
// MAIN DATA TABLE
// ============================================================

export function DataTable<TData>({
  columns,
  data,

  getRowId,

  isLoading = false,
  error = null,

  emptyMessage = 'There are no records available for this view.',
  emptyState,

  renderToolbar,
  renderPagination,

  pagination: controlledPagination,
  initialPageSize = 25,
  onPaginationChange,
  manualPagination = false,
  pageCount,

  sorting: controlledSorting,
  onSortingChange,
  manualSorting = false,

  enableRowSelection = false,
  rowSelection: controlledRowSelection,
  onRowSelectionChange,

  onRowClick,

  enableVirtualization = true,

  height = 560,
  estimateRowHeight = 48,
  overscan = 8,

  className = '',
  viewportClassName = '',

  ariaLabel = 'SEO audit data table',
}: DataTableProps<TData>) {

  // ----------------------------------------------------------
  // DOM REFERENCE
  // ----------------------------------------------------------

  const scrollContainerRef = useRef<HTMLDivElement>(null);

  // ----------------------------------------------------------
  // INTERNAL STATE
  // ----------------------------------------------------------

  const [internalPagination, setInternalPagination] =
    useState<PaginationState>({
      pageIndex: 0,
      pageSize: initialPageSize,
    });

  const [internalSorting, setInternalSorting] =
    useState<SortingState>([]);

  const [internalRowSelection, setInternalRowSelection] =
    useState<RowSelectionState>({});

  // ----------------------------------------------------------
  // CONTROLLED / UNCONTROLLED STATE
  // ----------------------------------------------------------

  const pagination =
    controlledPagination ?? internalPagination;

  const sorting =
    controlledSorting ?? internalSorting;

  const rowSelection =
    controlledRowSelection ?? internalRowSelection;

  // ----------------------------------------------------------
  // STATE CHANGE HANDLERS
  // ----------------------------------------------------------

  const handlePaginationChange = (
    updater: Updater<PaginationState>
  ) => {
    const nextPagination = resolveUpdater(
      updater,
      pagination
    );

    if (controlledPagination === undefined) {
      setInternalPagination(nextPagination);
    }

    onPaginationChange?.(nextPagination);
  };

  const handleSortingChange = (
    updater: Updater<SortingState>
  ) => {
    const nextSorting = resolveUpdater(
      updater,
      sorting
    );

    if (controlledSorting === undefined) {
      setInternalSorting(nextSorting);
    }

    onSortingChange?.(nextSorting);
  };

  const handleRowSelectionChange = (
    updater: Updater<RowSelectionState>
  ) => {
    const nextSelection = resolveUpdater(
      updater,
      rowSelection
    );

    if (controlledRowSelection === undefined) {
      setInternalRowSelection(nextSelection);
    }

    onRowSelectionChange?.(nextSelection);
  };

  // ----------------------------------------------------------
  // TANSTACK TABLE INSTANCE
  // ----------------------------------------------------------

  const table = useReactTable<TData>({
    data,
    columns,

    getRowId,

    state: {
      pagination,
      sorting,
      rowSelection,
    },

    onPaginationChange: handlePaginationChange,
    onSortingChange: handleSortingChange,
    onRowSelectionChange: handleRowSelectionChange,

    enableRowSelection,

    manualPagination,
    manualSorting,

    pageCount:
      manualPagination
        ? (pageCount ?? -1)
        : undefined,

    getCoreRowModel: getCoreRowModel(),

    getSortedRowModel: getSortedRowModel(),

    getPaginationRowModel:
      manualPagination
        ? undefined
        : getPaginationRowModel(),

    autoResetPageIndex: !manualPagination,
  });

  // ----------------------------------------------------------
  // TABLE ROWS
  // ----------------------------------------------------------

  const rows = table.getRowModel().rows;

  // ----------------------------------------------------------
  // VIRTUAL ROWS
  // ----------------------------------------------------------

  const virtualizer = useVirtualizer({
    count: enableVirtualization
      ? rows.length
      : 0,

    getScrollElement: () =>
      scrollContainerRef.current,

    estimateSize: () => estimateRowHeight,

    overscan: Math.max(0, overscan),

    enabled: enableVirtualization,
  });

  const virtualRows = enableVirtualization
    ? virtualizer.getVirtualItems()
    : [];

  const topPadding = enableVirtualization
    ? (virtualRows[0]?.start ?? 0)
    : 0;

  const bottomPadding = enableVirtualization
    ? Math.max(
        0,
        virtualizer.getTotalSize() -
          (virtualRows[virtualRows.length - 1]?.end ?? 0)
      )
    : 0;

  const visibleRows = enableVirtualization
    ? virtualRows.map(
        (virtualRow) => ({
          row: rows[virtualRow.index],
          key: virtualRow.key,
          index: virtualRow.index,
        })
      )
    : rows.map((row, index) => ({
        row,
        key: row.id,
        index,
      }));

  // ----------------------------------------------------------
  // ERROR STATE
  // ----------------------------------------------------------

  const hasError =
    error !== null &&
    error !== undefined &&
    error !== false;

  // ----------------------------------------------------------
  // RENDER
  // ----------------------------------------------------------

  return (
    <section
      className={[
        'flex w-full min-w-0 flex-col overflow-hidden',
        'rounded-xl border border-slate-200 bg-white',
        'shadow-sm',
        className,
      ]
        .filter(Boolean)
        .join(' ')}
    >

      {/* ====================================================
          TOOLBAR SLOT
          ==================================================== */}

      {renderToolbar && (
        <div className="shrink-0 border-b border-slate-200">
          {renderToolbar(table)}
        </div>
      )}

      {/* ====================================================
          TABLE SCROLL VIEWPORT
          ==================================================== */}

      <div
        ref={scrollContainerRef}
        className={[
          'app-scrollbar relative w-full overflow-auto',
          viewportClassName,
        ]
          .filter(Boolean)
          .join(' ')}
        style={{
          height: getViewportHeight(height),
          maxHeight: '75vh',
        }}
      >

        <table
          className="w-full min-w-full border-separate border-spacing-0 text-left text-sm"
          aria-label={ariaLabel}
          aria-busy={isLoading}
        >

          {/* ------------------------------------------------
              TABLE HEADER
              ------------------------------------------------ */}

          <thead className="sticky top-0 z-20 bg-slate-50">
            {table.getHeaderGroups().map((headerGroup) => (
              <tr key={headerGroup.id}>
                {headerGroup.headers.map((header) => {
                  const canSort =
                    header.column.getCanSort();

                  const sortDirection =
                    header.column.getIsSorted();

                  const isSelectionColumn =
                    header.column.id === 'select';

                  return (
                    <th
                      key={header.id}
                      scope="col"
                      colSpan={header.colSpan}
                      style={{
                        width:
                          header.getSize() !== 150
                            ? header.getSize()
                            : undefined,
                      }}
                      className={[
                        'border-b border-slate-200',
                        'px-4 py-3 text-xs font-semibold',
                        'uppercase tracking-wide text-slate-500',
                        'whitespace-nowrap',
                        isSelectionColumn
                          ? 'w-12 px-3'
                          : '',
                      ]
                        .filter(Boolean)
                        .join(' ')}
                    >
                      {header.isPlaceholder ? null : (
                        <div
                          className={[
                            'flex items-center gap-2',
                            canSort
                              ? 'group cursor-pointer select-none'
                              : '',
                          ].join(' ')}
                          onClick={
                            canSort
                              ? header.column.getToggleSortingHandler()
                              : undefined
                          }
                          onKeyDown={(event) => {
                            if (
                              canSort &&
                              (event.key === 'Enter' ||
                                event.key === ' ')
                            ) {
                              event.preventDefault();

                              header.column.toggleSorting();
                            }
                          }}
                          role={
                            canSort
                              ? 'button'
                              : undefined
                          }
                          tabIndex={
                            canSort
                              ? 0
                              : undefined
                          }
                          aria-label={
                            canSort
                              ? `Sort by ${String(
                                  header.column.columnDef.header ??
                                    header.column.id
                                )}`
                              : undefined
                          }
                        >
                          {flexRender(
                            header.column.columnDef.header,
                            header.getContext()
                          )}

                          {canSort && (
                            <SortIndicator
                              direction={sortDirection}
                            />
                          )}
                        </div>
                      )}
                    </th>
                  );
                })}
              </tr>
            ))}
          </thead>

          {/* ------------------------------------------------
              TABLE BODY
              ------------------------------------------------ */}

          <tbody>

            {/* Loading state */}

            {isLoading && (
              <tr>
                <td
                  colSpan={Math.max(
                    table.getVisibleLeafColumns().length,
                    1
                  )}
                  className="border-b border-slate-100"
                >
                  <div
                    role="status"
                    className="flex min-h-64 flex-col items-center justify-center gap-3 text-slate-500"
                  >
                    <Loader2
                      size={25}
                      className="animate-spin text-blue-600"
                    />

                    <span className="text-sm font-medium">
                      Loading records...
                    </span>

                    <span className="text-xs text-slate-400">
                      Please wait while the data is prepared.
                    </span>
                  </div>
                </td>
              </tr>
            )}

            {/* Error state */}

            {!isLoading && hasError && (
              <tr>
                <td
                  colSpan={Math.max(
                    table.getVisibleLeafColumns().length,
                    1
                  )}
                  className="border-b border-slate-100"
                >
                  {typeof error === 'string' ? (
                    <div
                      role="alert"
                      className="flex min-h-64 flex-col items-center justify-center px-6 py-12 text-center"
                    >
                      <AlertCircle
                        size={25}
                        className="mb-3 text-red-500"
                      />

                      <p className="text-sm font-semibold text-slate-800">
                        Unable to load records
                      </p>

                      <p className="mt-2 max-w-md text-xs leading-5 text-slate-500">
                        {error}
                      </p>
                    </div>
                  ) : (
                    error ?? <DefaultErrorState />
                  )}
                </td>
              </tr>
            )}

            {/* Empty state */}

            {!isLoading &&
              !hasError &&
              rows.length === 0 && (
                <tr>
                  <td
                    colSpan={Math.max(
                      table.getVisibleLeafColumns().length,
                      1
                    )}
                    className="border-b border-slate-100"
                  >
                    {emptyState ?? (
                      <EmptyState
                        message={emptyMessage}
                      />
                    )}
                  </td>
                </tr>
              )}

            {/* Virtual top spacer */}

            {!isLoading &&
              !hasError &&
              rows.length > 0 &&
              enableVirtualization &&
              topPadding > 0 && (
                <tr aria-hidden="true">
                  <td
                    colSpan={Math.max(
                      table.getVisibleLeafColumns().length,
                      1
                    )}
                    style={{
                      height: `${topPadding}px`,
                      padding: 0,
                      border: 0,
                    }}
                  />
                </tr>
              )}

            {/* Data rows */}

            {!isLoading &&
              !hasError &&
              visibleRows.map(
                ({ row, key, index }) => {
                  if (!row) {
                    return null;
                  }

                  return (
                    <tr
                      key={key}
                      data-index={index}
                      ref={
                        enableVirtualization
                          ? virtualizer.measureElement
                          : undefined
                      }
                      onClick={
                        onRowClick
                          ? () => onRowClick(row.original)
                          : undefined
                      }
                      onKeyDown={(event) => {
                        if (
                          onRowClick &&
                          (event.key === 'Enter' ||
                            event.key === ' ')
                        ) {
                          event.preventDefault();

                          onRowClick(row.original);
                        }
                      }}
                      tabIndex={
                        onRowClick
                          ? 0
                          : undefined
                      }
                      aria-selected={
                        enableRowSelection
                          ? row.getIsSelected()
                          : undefined
                      }
                      className={[
                        'transition-colors',
                        index % 2 === 1
                          ? 'bg-slate-50/50'
                          : 'bg-white',
                        'hover:bg-blue-50/40',
                        row.getIsSelected()
                          ? 'bg-blue-50'
                          : '',
                        onRowClick
                          ? 'cursor-pointer focus-visible:outline-2 focus-visible:outline-inset focus-visible:outline-blue-500'
                          : '',
                      ]
                        .filter(Boolean)
                        .join(' ')}
                    >
                      {row.getVisibleCells().map((cell) => (
                        <td
                          key={cell.id}
                          style={{
                            width:
                              cell.column.getSize() !== 150
                                ? cell.column.getSize()
                                : undefined,
                          }}
                          className={[
                            'border-b border-slate-100',
                            'px-4 py-3 text-sm text-slate-700',
                            'align-middle',
                            cell.column.id === 'select'
                              ? 'w-12 px-3'
                              : '',
                          ]
                            .filter(Boolean)
                            .join(' ')}
                        >
                          {flexRender(
                            cell.column.columnDef.cell,
                            cell.getContext()
                          )}
                        </td>
                      ))}
                    </tr>
                  );
                }
              )}

            {/* Virtual bottom spacer */}

            {!isLoading &&
              !hasError &&
              rows.length > 0 &&
              enableVirtualization &&
              bottomPadding > 0 && (
                <tr aria-hidden="true">
                  <td
                    colSpan={Math.max(
                      table.getVisibleLeafColumns().length,
                      1
                    )}
                    style={{
                      height: `${bottomPadding}px`,
                      padding: 0,
                      border: 0,
                    }}
                  />
                </tr>
              )}
          </tbody>
        </table>
      </div>

      {/* ====================================================
          TABLE FOOTER
          ==================================================== */}

      {renderPagination && (
        <div className="shrink-0 border-t border-slate-200 bg-white">
          {renderPagination(table)}
        </div>
      )}

    </section>
  );
}

export default DataTable;
