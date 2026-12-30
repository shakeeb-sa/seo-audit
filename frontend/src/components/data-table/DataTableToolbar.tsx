
/**
 * SEO Auditor — Data Table Toolbar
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
 * - Provide controlled table search.
 * - Provide reusable filter controls.
 * - Manage column visibility.
 * - Display selected row counts.
 * - Provide reset functionality.
 * - Support custom table actions.
 *
 * Integration:
 * - Works with DataTable.tsx through its TanStack Table instance.
 * - Search and filter values are controlled by the parent feature.
 * - Supports server-side filtering without assuming a local
 *   filtered-row model exists.
 */

import { useState, type ReactNode } from 'react';

import {
  Check,
  ChevronDown,
  Columns,
  RotateCcw,
  Search,
  SlidersHorizontal,
  X,
} from 'lucide-react';

import type { Table as TanStackTable } from '@tanstack/react-table';

// ============================================================
// PUBLIC TYPES
// ============================================================

/**
 * Search configuration.
 *
 * Search state belongs to the parent feature page.
 * The parent can use this value to filter local records
 * or request filtered records from the backend.
 */
export interface DataTableToolbarSearch {
  value: string;
  onChange: (value: string) => void;
  placeholder?: string;
  ariaLabel?: string;
}

/**
 * Option displayed inside a filter dropdown.
 */
export interface DataTableFilterOption {
  label: string;
  value: string;
}

/**
 * Reusable controlled filter configuration.
 */
export interface DataTableToolbarFilter {
  /**
   * Stable identifier for the filter.
   */
  id: string;

  /**
   * Visible filter label.
   */
  label: string;

  /**
   * Currently selected value.
   *
   * An empty string means no filter is selected.
   */
  value: string;

  /**
   * Available filter options.
   */
  options: DataTableFilterOption[];

  /**
   * Called whenever the selected filter changes.
   */
  onChange: (value: string) => void;

  /**
   * Optional placeholder.
   */
  placeholder?: string;

  /**
   * Optional accessible description.
   */
  ariaLabel?: string;
}

/**
 * DataTableToolbar component props.
 */
export interface DataTableToolbarProps<TData> {
  /**
   * TanStack table instance supplied by DataTable.tsx.
   */
  table: TanStackTable<TData>;

  /**
   * Optional controlled search configuration.
   */
  search?: DataTableToolbarSearch;

  /**
   * Optional controlled filters.
   */
  filters?: DataTableToolbarFilter[];

  /**
   * Optional custom action buttons or components.
   *
   * Examples:
   * - Export selected records.
   * - Bulk issue status updates.
   * - Download reports.
   */
  actions?: ReactNode;

  /**
   * Display column visibility controls.
   *
   * Defaults to true.
   */
  showColumnVisibility?: boolean;

  /**
   * Display selected row count.
   *
   * Defaults to true.
   */
  showSelectedCount?: boolean;

  /**
   * Display reset controls.
   *
   * Defaults to true.
   */
  showReset?: boolean;

  /**
   * Optional toolbar heading.
   */
  title?: string;

  /**
   * Optional toolbar description.
   */
  description?: string;

  /**
   * Additional toolbar CSS classes.
   */
  className?: string;
}

// ============================================================
// INTERNAL HELPERS
// ============================================================

/**
 * Count active controlled filters.
 */
function getActiveFilterCount(
  search?: DataTableToolbarSearch,
  filters: DataTableToolbarFilter[] = [],
): number {
  let count = 0;

  if (search?.value.trim()) {
    count += 1;
  }

  count += filters.filter(
    (filter) => filter.value !== '',
  ).length;

  return count;
}

/**
 * Produce a readable column label.
 */
function getColumnLabel<TData>(
  column: ReturnType<
    TanStackTable<TData>['getAllLeafColumns']
  >[number],
): string {
  const header = column.columnDef.header;

  if (typeof header === 'string') {
    return header;
  }

  if (typeof column.columnDef.id === 'string') {
    return column.columnDef.id
      .replace(/[-_]/g, ' ')
      .replace(/\b\w/g, (character) =>
        character.toUpperCase(),
      );
  }

  return column.id
    .replace(/[-_]/g, ' ')
    .replace(/\b\w/g, (character) =>
      character.toUpperCase(),
    );
}

// ============================================================
// MAIN TOOLBAR
// ============================================================

export function DataTableToolbar<TData>({
  table,
  search,
  filters = [],
  actions,
  showColumnVisibility = true,
  showSelectedCount = true,
  showReset = true,
  title,
  description,
  className = '',
}: DataTableToolbarProps<TData>) {
  // ----------------------------------------------------------
  // LOCAL UI STATE
  // ----------------------------------------------------------

  const [columnMenuOpen, setColumnMenuOpen] =
    useState(false);

  // ----------------------------------------------------------
  // DERIVED TABLE STATE
  // ----------------------------------------------------------

  const selectedCount =
    table.getSelectedRowModel().rows.length;

  const availableColumns =
    table.getAllLeafColumns().filter(
      (column) => column.getCanHide(),
    );

  const activeFilterCount = getActiveFilterCount(
    search,
    filters,
  );

  const hasActiveSorting =
    table.getState().sorting.length > 0;

  const hasActiveSelection =
    selectedCount > 0;

  const hasActiveState =
    activeFilterCount > 0 ||
    hasActiveSorting ||
    hasActiveSelection;

  // ----------------------------------------------------------
  // RESET HANDLER
  // ----------------------------------------------------------

  const handleReset = () => {
    search?.onChange('');

    filters.forEach((filter) => {
      filter.onChange('');
    });

    table.resetSorting();
    table.resetColumnFilters();
    table.resetGlobalFilter();
    table.resetRowSelection();

    setColumnMenuOpen(false);
  };

  // ----------------------------------------------------------
  // RENDER
  // ----------------------------------------------------------

  return (
    <div
      className={[
        'flex w-full flex-col gap-3 p-3 sm:p-4',
        className,
      ]
        .filter(Boolean)
        .join(' ')}
    >
      {/* ====================================================
          TOOLBAR HEADING
          ==================================================== */}

      {(title || description) && (
        <div className="flex flex-col gap-1">
          {title && (
            <h2 className="text-sm font-semibold text-slate-900">
              {title}
            </h2>
          )}

          {description && (
            <p className="text-xs leading-5 text-slate-500">
              {description}
            </p>
          )}
        </div>
      )}

      {/* ====================================================
          MAIN TOOLBAR CONTROLS
          ==================================================== */}

      <div className="flex flex-col gap-3 xl:flex-row xl:items-center xl:justify-between">

        {/* --------------------------------------------------
            SEARCH AND FILTERS
            -------------------------------------------------- */}

        <div className="flex min-w-0 flex-1 flex-col gap-2 sm:flex-row sm:flex-wrap sm:items-center">

          {/* Search */}

          {search && (
            <div className="relative min-w-0 flex-1 sm:max-w-xs">
              <Search
                size={16}
                className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-slate-400"
                aria-hidden="true"
              />

              <input
                type="search"
                value={search.value}
                onChange={(event) =>
                  search.onChange(event.target.value)
                }
                placeholder={
                  search.placeholder ??
                  'Search records...'
                }
                aria-label={
                  search.ariaLabel ??
                  'Search table records'
                }
                className={[
                  'h-9 w-full rounded-lg border',
                  'border-slate-200 bg-white',
                  'pl-9 pr-9 text-sm text-slate-700',
                  'outline-none transition-colors',
                  'placeholder:text-slate-400',
                  'hover:border-slate-300',
                  'focus-visible:border-blue-500',
                  'focus-visible:ring-2',
                  'focus-visible:ring-blue-100',
                ].join(' ')}
              />

              {search.value && (
                <button
                  type="button"
                  onClick={() => search.onChange('')}
                  aria-label="Clear search"
                  className="absolute right-2 top-1/2 flex h-6 w-6 -translate-y-1/2 items-center justify-center rounded-md text-slate-400 hover:bg-slate-100 hover:text-slate-700"
                >
                  <X size={14} />
                </button>
              )}
            </div>
          )}

          {/* Controlled filters */}

          {filters.map((filter) => (
            <div
              key={filter.id}
              className="relative min-w-0 sm:min-w-[145px]"
            >
              <select
                value={filter.value}
                onChange={(event) =>
                  filter.onChange(event.target.value)
                }
                aria-label={
                  filter.ariaLabel ??
                  `${filter.label} filter`
                }
                className={[
                  'h-9 w-full appearance-none rounded-lg',
                  'border border-slate-200 bg-white',
                  'py-2 pl-3 pr-9 text-xs font-medium',
                  'text-slate-600 outline-none transition-colors',
                  'hover:border-slate-300',
                  'focus-visible:border-blue-500',
                  'focus-visible:ring-2',
                  'focus-visible:ring-blue-100',
                  filter.value
                    ? 'border-blue-200 bg-blue-50/40 text-blue-700'
                    : '',
                ]
                  .filter(Boolean)
                  .join(' ')}
              >
                <option value="">
                  {filter.placeholder ??
                    `All ${filter.label}`}
                </option>

                {filter.options.map((option) => (
                  <option
                    key={option.value}
                    value={option.value}
                  >
                    {option.label}
                  </option>
                ))}
              </select>

              <ChevronDown
                size={14}
                className="pointer-events-none absolute right-3 top-1/2 -translate-y-1/2 text-slate-400"
                aria-hidden="true"
              />
            </div>
          ))}

          {/* Active filter count */}

          {activeFilterCount > 0 && (
            <span className="inline-flex h-7 items-center gap-1.5 self-start rounded-full bg-blue-50 px-2.5 text-[11px] font-medium text-blue-700 sm:self-auto">
              <SlidersHorizontal size={12} />

              {activeFilterCount}{' '}
              {activeFilterCount === 1
                ? 'filter'
                : 'filters'}{' '}
              active
            </span>
          )}
        </div>

        {/* --------------------------------------------------
            TABLE ACTIONS
            -------------------------------------------------- */}

        <div className="flex flex-wrap items-center gap-2">

          {/* Selected row count */}

          {showSelectedCount && selectedCount > 0 && (
            <span
              role="status"
              aria-live="polite"
              className="inline-flex h-8 items-center rounded-lg bg-blue-50 px-3 text-xs font-medium text-blue-700"
            >
              {selectedCount} selected
            </span>
          )}

          {/* Custom actions */}

          {actions && (
            <div className="flex flex-wrap items-center gap-2">
              {actions}
            </div>
          )}

          {/* Column visibility */}

          {showColumnVisibility &&
            availableColumns.length > 0 && (
              <div className="relative">
                <button
                  type="button"
                  onClick={() =>
                    setColumnMenuOpen((open) => !open)
                  }
                  aria-haspopup="true"
                  aria-expanded={columnMenuOpen}
                  aria-label="Manage visible columns"
                  className={[
                    'inline-flex h-9 items-center gap-2',
                    'rounded-lg border border-slate-200',
                    'bg-white px-3 text-xs font-medium',
                    'text-slate-600 transition-colors',
                    'hover:border-slate-300 hover:bg-slate-50',
                    'focus-visible:outline-2',
                    'focus-visible:outline-offset-2',
                    'focus-visible:outline-blue-500',
                  ].join(' ')}
                >
                  <Columns
                    size={15}
                    aria-hidden="true"
                  />

                  <span>
                    Columns
                  </span>

                  <ChevronDown
                    size={13}
                    className={[
                      'transition-transform',
                      columnMenuOpen
                        ? 'rotate-180'
                        : '',
                    ].join(' ')}
                    aria-hidden="true"
                  />
                </button>

                {/* Column visibility menu */}

                {columnMenuOpen && (
                  <div
                    role="group"
                    aria-label="Column visibility options"
                    className={[
                      'absolute right-0 top-full z-40 mt-2',
                      'max-h-80 w-60 overflow-y-auto',
                      'rounded-xl border border-slate-200',
                      'bg-white p-2 shadow-xl',
                    ].join(' ')}
                  >
                    <div className="flex items-center justify-between border-b border-slate-100 px-2 pb-2">
                      <p className="text-xs font-semibold text-slate-700">
                        Visible columns
                      </p>

                      <button
                        type="button"
                        onClick={() =>
                          setColumnMenuOpen(false)
                        }
                        aria-label="Close column menu"
                        className="flex h-6 w-6 items-center justify-center rounded-md text-slate-400 hover:bg-slate-100 hover:text-slate-700"
                      >
                        <X size={13} />
                      </button>
                    </div>

                    <div className="flex flex-col gap-0.5 pt-2">
                      {availableColumns.map((column) => {
                        const visible =
                          column.getIsVisible();

                        const label =
                          getColumnLabel(column);

                        return (
                          <label
                            key={column.id}
                            className={[
                              'flex cursor-pointer items-center gap-2',
                              'rounded-lg px-2 py-2',
                              'text-xs text-slate-600',
                              'transition-colors hover:bg-slate-50',
                            ].join(' ')}
                          >
                            <input
                              type="checkbox"
                              checked={visible}
                              onChange={
                                column.getToggleVisibilityHandler()
                              }
                              aria-label={`Show ${label} column`}
                              className="h-3.5 w-3.5 rounded border-slate-300 text-blue-600 focus:ring-blue-500"
                            />

                            <span className="min-w-0 flex-1 truncate">
                              {label}
                            </span>

                            {visible && (
                              <Check
                                size={13}
                                className="shrink-0 text-blue-600"
                                aria-hidden="true"
                              />
                            )}
                          </label>
                        );
                      })}
                    </div>

                    <div className="mt-2 border-t border-slate-100 pt-2">
                      <button
                        type="button"
                        onClick={() =>
                          table.resetColumnVisibility()
                        }
                        className="w-full rounded-lg px-2 py-2 text-left text-xs font-medium text-blue-600 hover:bg-blue-50"
                      >
                        Restore default columns
                      </button>
                    </div>
                  </div>
                )}
              </div>
            )}

          {/* Reset */}

          {showReset && hasActiveState && (
            <button
              type="button"
              onClick={handleReset}
              className={[
                'inline-flex h-9 items-center gap-2',
                'rounded-lg border border-slate-200',
                'bg-white px-3 text-xs font-medium',
                'text-slate-500 transition-colors',
                'hover:border-red-200 hover:bg-red-50',
                'hover:text-red-600',
              ].join(' ')}
            >
              <RotateCcw
                size={14}
                aria-hidden="true"
              />

              Reset
            </button>
          )}
        </div>
      </div>

      {/* ====================================================
          TOOLBAR STATUS FOOTER
          ==================================================== */}

      {(showSelectedCount || activeFilterCount > 0) && (
        <div className="flex flex-wrap items-center justify-between gap-2 border-t border-slate-100 pt-2">

          <div className="flex flex-wrap items-center gap-3 text-[11px] text-slate-400">

            {showSelectedCount && (
              <span>
                {selectedCount} selected row
                {selectedCount === 1 ? '' : 's'}
              </span>
            )}

            {activeFilterCount > 0 && (
              <span className="inline-flex items-center gap-1">
                <SlidersHorizontal size={11} />

                Filters applied
              </span>
            )}
          </div>

          {hasActiveState && (
            <button
              type="button"
              onClick={handleReset}
              className="text-[11px] font-medium text-slate-500 transition-colors hover:text-blue-600"
            >
              Clear all
            </button>
          )}
        </div>
      )}
    </div>
  );
}

export default DataTableToolbar;
