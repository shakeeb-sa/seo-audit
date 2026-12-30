
/**
 * SEO Auditor — Application Header
 *
 * Phase 8: React Foundation & Design System
 *
 * Responsibilities:
 * - Display the current dashboard context.
 * - Provide audit selection.
 * - Load saved audits from the FastAPI backend.
 * - Create new audit archives.
 * - Provide audit-scoped global search.
 * - Provide refresh and mobile navigation actions.
 * - Persist the selected audit for other dashboard features.
 *
 * Backend endpoints:
 * - GET  /api/audits
 * - POST /api/audits
 * - GET  /api/audits/{audit_id}/search
 *
 * Dependencies:
 * - React
 * - React Router
 * - TanStack Query
 * - Lucide React
 * - Sonner
 * - Existing API client
 * - Existing Zustand UI store
 */

import {
  useEffect,
  useState,
  type FormEvent,
} from 'react';

import {
  useMutation,
  useQuery,
  useQueryClient,
} from '@tanstack/react-query';

import {
  useLocation,
  useNavigate,
} from 'react-router-dom';

import {
  Activity,
  AlertCircle,
  CheckCircle2,
  ChevronDown,
  Command,
  FileSearch,
  Loader2,
  Menu,
  Plus,
  RefreshCw,
  Search,
  X,
} from 'lucide-react';

import { toast } from 'sonner';

import {
  auditApi,
  searchApi,
} from '../../lib/api-client';

import type {
  AuditCreateResponse,
  AuditListResponse,
  AuditRecord,
  SearchResponse,
  SearchResultItem,
} from '../../types/api';

import { useUIStore } from '../../stores/ui-store';

// ============================================================
// SHARED AUDIT SELECTION CONTRACT
// ============================================================

/**
 * Persistent key used by the header and future dashboard pages
 * to retrieve the currently selected audit.
 */
export const SELECTED_AUDIT_STORAGE_KEY =
  'seo-auditor:selected-audit-id';

/**
 * Custom browser event emitted whenever the selected audit changes.
 *
 * Future dashboard components can listen for this event
 * to refresh audit-specific data.
 */
export const AUDIT_SELECTION_EVENT =
  'seo-auditor:audit-selection-changed';

interface AuditSelectionEventDetail {
  auditId: string;
}

/**
 * Read the saved audit selection safely.
 */
function readSavedAuditId(): string {
  if (typeof window === 'undefined') {
    return '';
  }

  try {
    return (
      window.localStorage.getItem(
        SELECTED_AUDIT_STORAGE_KEY
      ) ?? ''
    );
  } catch {
    return '';
  }
}

/**
 * Persist the selected audit and notify the application.
 */
function persistSelectedAudit(auditId: string): void {
  if (typeof window === 'undefined') {
    return;
  }

  try {
    if (auditId) {
      window.localStorage.setItem(
        SELECTED_AUDIT_STORAGE_KEY,
        auditId
      );
    } else {
      window.localStorage.removeItem(
        SELECTED_AUDIT_STORAGE_KEY
      );
    }
  } catch {
    toast.error(
      'Unable to save the selected audit in browser storage.'
    );
  }

  window.dispatchEvent(
    new CustomEvent<AuditSelectionEventDetail>(
      AUDIT_SELECTION_EVENT,
      {
        detail: { auditId },
      }
    )
  );
}

// ============================================================
// HEADER NAVIGATION LABELS
// ============================================================

const PAGE_LABELS: Record<string, string> = {
  crawl: 'Crawl',
  pages: 'Pages',
  metadata: 'Metadata',
  headings: 'Headings',
  canonicals: 'Canonicals',
  indexability: 'Indexability',
  links: 'Links',
  images: 'Images',
  content: 'Content',
  duplicates: 'Duplicates',
  keywords: 'Keywords',
  sitemaps: 'Sitemaps',
  robots: 'Robots',
  redirects: 'Redirects',
  schema: 'Structured Data',
  javascript: 'JavaScript SEO',
  mobile: 'Mobile SEO',
  performance: 'Performance',
  accessibility: 'Accessibility',
  security: 'Security',
  international: 'International SEO',
  publishing: 'Publishing',
  ecommerce: 'E-commerce',
  navigation: 'Navigation',
  media: 'Media',
  resources: 'Resources',
  issues: 'Issues',
  diagnostics: 'Diagnostics',
  exports: 'Exports',
  settings: 'Settings',
  'page-comparison': 'Page Comparison',
};

const STATUS_STYLES: Record<string, string> = {
  completed:
    'bg-green-50 text-green-700 ring-green-200',

  running:
    'bg-blue-50 text-blue-700 ring-blue-200',

  crawling:
    'bg-blue-50 text-blue-700 ring-blue-200',

  analyzing:
    'bg-blue-50 text-blue-700 ring-blue-200',

  queued:
    'bg-amber-50 text-amber-700 ring-amber-200',

  pending:
    'bg-amber-50 text-amber-700 ring-amber-200',

  created:
    'bg-slate-100 text-slate-700 ring-slate-200',

  paused:
    'bg-amber-50 text-amber-700 ring-amber-200',

  failed:
    'bg-red-50 text-red-700 ring-red-200',

  cancelled:
    'bg-slate-100 text-slate-600 ring-slate-200',
};

// ============================================================
// HELPERS
// ============================================================

function getPageLabel(pathname: string): string {
  const segments = pathname.split('/').filter(Boolean);

  if (segments.length === 0) {
    return 'Overview';
  }

  const currentSegment = segments[segments.length - 1];

  return (
    PAGE_LABELS[currentSegment] ??
    currentSegment
      .replace(/[-_]/g, ' ')
      .replace(/\b\w/g, (character) => character.toUpperCase())
  );
}

function getStatusClass(status: string): string {
  return (
    STATUS_STYLES[status.toLowerCase()] ??
    'bg-slate-100 text-slate-600 ring-slate-200'
  );
}

function getSearchResultPath(
  item: SearchResultItem
): string {
  const entityType = item.entity_type.toLowerCase();

  const destinations: Record<
    string,
    { path: string; parameter: string }
  > = {
    page: {
      path: '/pages',
      parameter: 'page_id',
    },
    link: {
      path: '/links',
      parameter: 'link_id',
    },
    resource: {
      path: '/resources',
      parameter: 'resource_id',
    },
    finding: {
      path: '/issues',
      parameter: 'finding_id',
    },
    diagnostic: {
      path: '/diagnostics',
      parameter: 'diagnostic_id',
    },
  };

  const destination = destinations[entityType];

  if (!destination) {
    return '/pages';
  }

  const params = new URLSearchParams({
    [destination.parameter]: item.entity_id,
  });

  return `${destination.path}?${params.toString()}`;
}

// ============================================================
// AUDIT SELECTOR
// ============================================================

interface AuditSelectorProps {
  audits: AuditRecord[];
  selectedAuditId: string;
  onSelect: (auditId: string) => void;
  loading: boolean;
  error: boolean;
}

function AuditSelector({
  audits,
  selectedAuditId,
  onSelect,
  loading,
  error,
}: AuditSelectorProps) {
  const selectedAudit = audits.find(
    (audit) => audit.audit_id === selectedAuditId
  );

  return (
    <div className="flex min-w-0 items-center gap-2">
      <div className="hidden shrink-0 items-center gap-2 text-slate-400 sm:flex">
        <Activity size={16} aria-hidden="true" />

        <span className="text-xs font-medium">
          Audit
        </span>
      </div>

      <div className="relative min-w-0">
        <select
          aria-label="Select active audit"
          value={selectedAuditId}
          onChange={(event) => onSelect(event.target.value)}
          disabled={loading || error || audits.length === 0}
          className={[
            'h-9 w-full min-w-[150px] max-w-[250px]',
            'appearance-none rounded-lg border border-slate-200',
            'bg-white py-2 pl-3 pr-9 text-xs font-medium',
            'text-slate-700 outline-none transition-colors',
            'hover:border-slate-300',
            'focus-visible:border-blue-500 focus-visible:ring-2',
            'focus-visible:ring-blue-100',
            'disabled:cursor-not-allowed disabled:bg-slate-50',
          ].join(' ')}
        >
          {loading && (
            <option value="">
              Loading audits...
            </option>
          )}

          {!loading && error && (
            <option value="">
              Unable to load audits
            </option>
          )}

          {!loading && !error && audits.length === 0 && (
            <option value="">
              No saved audits
            </option>
          )}

          {!loading &&
            !error &&
            selectedAuditId &&
            !selectedAudit && (
              <option value={selectedAuditId}>
                Previously selected audit unavailable
              </option>
            )}

          {!selectedAuditId && audits.length > 0 && (
            <option value="">
              Select an audit
            </option>
          )}

          {audits.map((audit) => (
            <option
              key={audit.audit_id}
              value={audit.audit_id}
            >
              {audit.target} · {audit.status}
            </option>
          ))}
        </select>

        <ChevronDown
          size={15}
          className="pointer-events-none absolute right-3 top-1/2 -translate-y-1/2 text-slate-400"
          aria-hidden="true"
        />
      </div>
    </div>
  );
}

// ============================================================
// GLOBAL SEARCH DIALOG
// ============================================================

interface SearchDialogProps {
  open: boolean;
  auditId: string;
  onClose: () => void;
  onNavigate: (item: SearchResultItem) => void;
}

function SearchDialog({
  open,
  auditId,
  onClose,
  onNavigate,
}: SearchDialogProps) {
  const [searchText, setSearchText] = useState('');
  const [debouncedSearch, setDebouncedSearch] = useState('');

  useEffect(() => {
    if (!open) {
      setSearchText('');
      setDebouncedSearch('');
      return;
    }

    const timeout = window.setTimeout(() => {
      setDebouncedSearch(searchText.trim());
    }, 250);

    return () => {
      window.clearTimeout(timeout);
    };
  }, [searchText, open]);

  const searchQuery = useQuery({
    queryKey: [
      'global-search',
      auditId,
      debouncedSearch,
    ],

    queryFn: ({ signal }) =>
      searchApi.search<SearchResponse>(
        auditId,
        debouncedSearch,
        {
          limit: 8,
          offset: 0,
        },
        signal
      ),

    enabled:
      open &&
      Boolean(auditId) &&
      debouncedSearch.length >= 2,

    staleTime: 10_000,
    retry: false,
  });

  if (!open) {
    return null;
  }

  return (
    <div
      className="fixed inset-0 z-[80] flex items-start justify-center bg-slate-950/40 px-4 pt-[12vh] backdrop-blur-[2px]"
      onMouseDown={(event) => {
        if (event.target === event.currentTarget) {
          onClose();
        }
      }}
    >
      <section
        role="dialog"
        aria-modal="true"
        aria-labelledby="global-search-title"
        className="w-full max-w-2xl overflow-hidden rounded-xl border border-slate-200 bg-white shadow-2xl"
      >
        <div className="flex items-center gap-3 border-b border-slate-200 px-4">
          <Search
            size={19}
            className="shrink-0 text-slate-400"
            aria-hidden="true"
          />

          <label
            htmlFor="global-search-input"
            id="global-search-title"
            className="sr-only"
          >
            Search audit data
          </label>

          <input
            id="global-search-input"
            type="search"
            autoFocus
            value={searchText}
            onChange={(event) => setSearchText(event.target.value)}
            placeholder="Search pages, links, findings and diagnostics..."
            className="h-14 min-w-0 flex-1 border-0 bg-transparent text-sm text-slate-800 outline-none placeholder:text-slate-400 focus-visible:outline-none"
          />

          <button
            type="button"
            onClick={onClose}
            aria-label="Close search"
            className="flex h-8 w-8 shrink-0 items-center justify-center rounded-md text-slate-400 transition-colors hover:bg-slate-100 hover:text-slate-700"
          >
            <X size={17} />
          </button>
        </div>

        <div className="max-h-[55vh] overflow-y-auto p-3">
          {!auditId && (
            <div className="px-4 py-8 text-center">
              <AlertCircle
                size={24}
                className="mx-auto mb-3 text-amber-500"
              />

              <p className="text-sm font-medium text-slate-700">
                Select an audit first
              </p>

              <p className="mt-1 text-xs text-slate-500">
                Global search is scoped to the selected audit.
              </p>
            </div>
          )}

          {auditId && searchText.trim().length < 2 && (
            <div className="px-4 py-8 text-center">
              <Search
                size={24}
                className="mx-auto mb-3 text-slate-300"
              />

              <p className="text-sm text-slate-600">
                Enter at least two characters to search.
              </p>

              <p className="mt-2 text-xs text-slate-400">
                Search covers pages, links, resources, findings and diagnostics.
              </p>
            </div>
          )}

          {searchText.trim().length >= 2 &&
            searchQuery.isFetching && (
              <div className="flex items-center justify-center gap-2 px-4 py-8 text-sm text-slate-500">
                <Loader2
                  size={17}
                  className="animate-spin"
                />

                Searching audit data...
              </div>
            )}

          {searchQuery.isError && (
            <div className="px-4 py-8 text-center">
              <AlertCircle
                size={24}
                className="mx-auto mb-3 text-red-500"
              />

              <p className="text-sm font-medium text-slate-700">
                Search could not be completed.
              </p>

              <p className="mt-1 text-xs text-slate-500">
                Check that the backend is running and the selected audit is available.
              </p>
            </div>
          )}

          {searchQuery.data && !searchQuery.isFetching && (
            <>
              {searchQuery.data.items.length === 0 ? (
                <div className="px-4 py-8 text-center">
                  <FileSearch
                    size={24}
                    className="mx-auto mb-3 text-slate-300"
                  />

                  <p className="text-sm text-slate-600">
                    No matching results found.
                  </p>
                </div>
              ) : (
                <div className="flex flex-col gap-1">
                  {searchQuery.data.items.map((item) => (
                    <button
                      key={`${item.entity_type}-${item.entity_id}`}
                      type="button"
                      onClick={() => onNavigate(item)}
                      className="flex w-full items-start gap-3 rounded-lg px-3 py-3 text-left transition-colors hover:bg-slate-50 focus-visible:outline-2 focus-visible:outline-blue-500"
                    >
                      <div className="mt-0.5 flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-blue-50 text-blue-600">
                        <FileSearch size={17} />
                      </div>

                      <div className="min-w-0 flex-1">
                        <p className="truncate text-sm font-medium text-slate-800">
                          {item.title ||
                            item.url ||
                            item.entity_id}
                        </p>

                        {item.description && (
                          <p className="mt-1 line-clamp-2 text-xs text-slate-500">
                            {item.description}
                          </p>
                        )}

                        <div className="mt-1.5 flex flex-wrap items-center gap-2">
                          <span className="rounded bg-slate-100 px-1.5 py-0.5 text-[10px] font-medium uppercase tracking-wide text-slate-500">
                            {item.entity_type}
                          </span>

                          {item.severity && (
                            <span className="text-[10px] text-slate-500">
                              {item.severity}
                            </span>
                          )}
                        </div>
                      </div>
                    </button>
                  ))}
                </div>
              )}

              {searchQuery.data.total > searchQuery.data.items.length && (
                <p className="border-t border-slate-100 px-3 pt-3 text-center text-xs text-slate-400">
                  Showing {searchQuery.data.items.length} of{' '}
                  {searchQuery.data.total} matching records.
                </p>
              )}
            </>
          )}
        </div>

        <div className="flex items-center justify-between border-t border-slate-200 bg-slate-50 px-4 py-2.5">
          <p className="text-[11px] text-slate-400">
            Search is limited to the selected audit.
          </p>

          <button
            type="button"
            onClick={onClose}
            className="rounded-md border border-slate-200 bg-white px-2.5 py-1 text-xs font-medium text-slate-600 hover:bg-slate-100"
          >
            Close
          </button>
        </div>
      </section>
    </div>
  );
}

// ============================================================
// CREATE AUDIT DIALOG
// ============================================================

interface CreateAuditDialogProps {
  open: boolean;
  loading: boolean;
  onClose: () => void;
  onCreate: (target: string) => void;
}

function CreateAuditDialog({
  open,
  loading,
  onClose,
  onCreate,
}: CreateAuditDialogProps) {
  const [target, setTarget] = useState('');

  useEffect(() => {
    if (!open) {
      setTarget('');
    }
  }, [open]);

  if (!open) {
    return null;
  }

  const handleSubmit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();

    const normalizedTarget = target.trim();

    if (!normalizedTarget) {
      toast.error('Enter a website URL.');
      return;
    }

    onCreate(normalizedTarget);
  };

  return (
    <div
      className="fixed inset-0 z-[90] flex items-center justify-center bg-slate-950/40 px-4 backdrop-blur-[2px]"
      onMouseDown={(event) => {
        if (
          event.target === event.currentTarget &&
          !loading
        ) {
          onClose();
        }
      }}
    >
      <section
        role="dialog"
        aria-modal="true"
        aria-labelledby="create-audit-title"
        className="w-full max-w-lg rounded-xl border border-slate-200 bg-white p-6 shadow-2xl"
      >
        <div className="flex items-start justify-between gap-4">
          <div>
            <h2
              id="create-audit-title"
              className="text-lg font-semibold text-slate-900"
            >
              Create a new audit
            </h2>

            <p className="mt-1 text-sm text-slate-500">
              Create an audit archive for a website.
            </p>
          </div>

          <button
            type="button"
            onClick={onClose}
            disabled={loading}
            aria-label="Close create audit dialog"
            className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg text-slate-400 hover:bg-slate-100 hover:text-slate-700 disabled:opacity-50"
          >
            <X size={18} />
          </button>
        </div>

        <form
          onSubmit={handleSubmit}
          className="mt-6"
        >
          <label
            htmlFor="new-audit-target"
            className="mb-2 block text-sm font-medium text-slate-700"
          >
            Website URL
          </label>

          <input
            id="new-audit-target"
            type="url"
            required
            autoFocus
            value={target}
            onChange={(event) => setTarget(event.target.value)}
            placeholder="https://example.com"
            disabled={loading}
            className="h-11 w-full rounded-lg border border-slate-200 bg-white px-3 text-sm text-slate-800 outline-none placeholder:text-slate-400 focus-visible:border-blue-500 focus-visible:ring-2 focus-visible:ring-blue-100 disabled:bg-slate-50"
          />

          <p className="mt-2 text-xs leading-5 text-slate-500">
            Creating an audit prepares its archive and database. It does not automatically start crawling.
          </p>

          <div className="mt-6 flex justify-end gap-2">
            <button
              type="button"
              onClick={onClose}
              disabled={loading}
              className="h-9 rounded-lg border border-slate-200 px-4 text-sm font-medium text-slate-600 transition-colors hover:bg-slate-50 disabled:opacity-50"
            >
              Cancel
            </button>

            <button
              type="submit"
              disabled={loading || !target.trim()}
              className="inline-flex h-9 items-center gap-2 rounded-lg bg-blue-600 px-4 text-sm font-medium text-white transition-colors hover:bg-blue-700 disabled:cursor-not-allowed disabled:opacity-60"
            >
              {loading ? (
                <Loader2
                  size={15}
                  className="animate-spin"
                />
              ) : (
                <Plus size={15} />
              )}

              Create audit
            </button>
          </div>
        </form>
      </section>
    </div>
  );
}

// ============================================================
// MAIN HEADER
// ============================================================

export function Header() {
  const location = useLocation();
  const navigate = useNavigate();

  const queryClient = useQueryClient();

  const openMobileSidebar = useUIStore(
    (state) => state.openMobileSidebar
  );

  const [selectedAuditId, setSelectedAuditId] = useState(
    readSavedAuditId
  );

  const [searchOpen, setSearchOpen] = useState(false);
  const [createAuditOpen, setCreateAuditOpen] = useState(false);

  // ----------------------------------------------------------
  // Load saved audits
  // ----------------------------------------------------------

  const auditsQuery = useQuery({
    queryKey: ['audits', 'header-selector'],

    queryFn: ({ signal }) =>
      auditApi.list<AuditListResponse>(
        {
          limit: 100,
          offset: 0,
          include_archived: true,
        },
        signal
      ),

    staleTime: 30_000,
    retry: 1,
  });

  const audits = auditsQuery.data?.items ?? [];

  const selectedAudit = audits.find(
    (audit) => audit.audit_id === selectedAuditId
  );

  // ----------------------------------------------------------
  // Keep a valid audit selection
  // ----------------------------------------------------------

  useEffect(() => {
    if (audits.length === 0) {
      return;
    }

    const selectionExists = audits.some(
      (audit) => audit.audit_id === selectedAuditId
    );

    if (!selectionExists) {
      const fallbackAuditId = audits[0].audit_id;

      setSelectedAuditId(fallbackAuditId);
      persistSelectedAudit(fallbackAuditId);
    }
  }, [audits, selectedAuditId]);

  // ----------------------------------------------------------
  // Create audit mutation
  // ----------------------------------------------------------

  const createAuditMutation = useMutation({
    mutationFn: (target: string) =>
      auditApi.create<AuditCreateResponse>({
        target,
        configuration: {},
        metadata: {},
      }),

    onSuccess: (response) => {
      const newAuditId = response.audit.audit_id;

      setSelectedAuditId(newAuditId);
      persistSelectedAudit(newAuditId);

      setCreateAuditOpen(false);

      queryClient.invalidateQueries({
        queryKey: ['audits'],
      });

      toast.success('Audit archive created successfully.');
    },

    onError: (error) => {
      const message =
        error instanceof Error
          ? error.message
          : 'Unable to create the audit.';

      toast.error(message);
    },
  });

  // ----------------------------------------------------------
  // Selected audit handler
  // ----------------------------------------------------------

  const handleAuditSelect = (auditId: string) => {
    setSelectedAuditId(auditId);
    persistSelectedAudit(auditId);

    if (auditId) {
      toast.success('Active audit changed.');
    }

    queryClient.invalidateQueries({
      queryKey: ['audit-specific'],
    });
  };

  // ----------------------------------------------------------
  // Refresh application data
  // ----------------------------------------------------------

  const handleRefresh = () => {
    queryClient.invalidateQueries({
      queryKey: ['audits'],
    });

    if (selectedAuditId) {
      queryClient.invalidateQueries({
        queryKey: ['audit-specific'],
      });
    }

    toast.success('Audit data refresh requested.');
  };

  // ----------------------------------------------------------
  // Search keyboard shortcuts
  // ----------------------------------------------------------

  useEffect(() => {
    const handleKeyDown = (event: KeyboardEvent) => {
      const isSearchShortcut =
        (event.ctrlKey || event.metaKey) &&
        event.key.toLowerCase() === 'k';

      if (isSearchShortcut) {
        event.preventDefault();
        setSearchOpen(true);
      }

      if (event.key === 'Escape') {
        setSearchOpen(false);

        if (!createAuditMutation.isPending) {
          setCreateAuditOpen(false);
        }
      }
    };

    window.addEventListener(
      'keydown',
      handleKeyDown
    );

    return () => {
      window.removeEventListener(
        'keydown',
        handleKeyDown
      );
    };
  }, [createAuditMutation.isPending]);

  // ----------------------------------------------------------
  // Search result navigation
  // ----------------------------------------------------------

  const handleSearchNavigate = (
    item: SearchResultItem
  ) => {
    navigate(getSearchResultPath(item));
    setSearchOpen(false);
  };

  // ----------------------------------------------------------
  // Breadcrumb
  // ----------------------------------------------------------

  const currentPage = getPageLabel(
    location.pathname
  );

  // ----------------------------------------------------------
  // Render
  // ----------------------------------------------------------

  return (
    <>
      <header
        className="sticky top-0 z-30 flex h-16 shrink-0 items-center justify-between gap-3 border-b border-slate-200 bg-white px-4 sm:px-6"
        aria-label="Application header"
      >
        {/* Left section */}

        <div className="flex min-w-0 items-center gap-3">
          {/* Mobile navigation button */}

          <button
            type="button"
            onClick={openMobileSidebar}
            aria-label="Open navigation menu"
            aria-controls="application-sidebar"
            className="flex h-9 w-9 shrink-0 items-center justify-center rounded-lg text-slate-500 transition-colors hover:bg-slate-100 hover:text-slate-900 lg:hidden"
          >
            <Menu size={20} />
          </button>

          {/* Breadcrumb */}

          <div className="hidden min-w-0 items-center gap-2 sm:flex">
            <span className="text-xs font-medium text-slate-400">
              Dashboard
            </span>

            <span className="text-slate-300">
              /
            </span>

            <h1 className="truncate text-sm font-semibold text-slate-800">
              {currentPage}
            </h1>
          </div>

          {/* Mobile page title */}

          <h1 className="truncate text-sm font-semibold text-slate-800 sm:hidden">
            {currentPage}
          </h1>
        </div>

        {/* Right section */}

        <div className="flex min-w-0 items-center justify-end gap-2 sm:gap-3">
          {/* Audit selector */}

          <div className="hidden min-w-0 md:block">
            <AuditSelector
              audits={audits}
              selectedAuditId={selectedAuditId}
              onSelect={handleAuditSelect}
              loading={auditsQuery.isLoading}
              error={auditsQuery.isError}
            />
          </div>

          {/* Global search */}

          <button
            type="button"
            onClick={() => setSearchOpen(true)}
            aria-label="Open global search"
            className="inline-flex h-9 items-center justify-center gap-2 rounded-lg border border-slate-200 bg-white px-3 text-sm text-slate-500 transition-colors hover:border-slate-300 hover:bg-slate-50 hover:text-slate-800"
          >
            <Search size={16} />

            <span className="hidden lg:inline">
              Search
            </span>

            <span className="hidden items-center gap-0.5 rounded border border-slate-200 bg-slate-50 px-1.5 py-0.5 text-[10px] text-slate-400 xl:inline-flex">
              <Command size={10} />
              K
            </span>
          </button>

          {/* Refresh */}

          <button
            type="button"
            onClick={handleRefresh}
            disabled={auditsQuery.isFetching}
            title="Refresh audit list"
            aria-label="Refresh audit list"
            className="flex h-9 w-9 shrink-0 items-center justify-center rounded-lg border border-slate-200 bg-white text-slate-500 transition-colors hover:bg-slate-50 hover:text-slate-800 disabled:cursor-not-allowed disabled:opacity-50"
          >
            <RefreshCw
              size={16}
              className={
                auditsQuery.isFetching
                  ? 'animate-spin'
                  : ''
              }
            />
          </button>

          {/* Create audit */}

          <button
            type="button"
            onClick={() => setCreateAuditOpen(true)}
            className="inline-flex h-9 shrink-0 items-center justify-center gap-1.5 rounded-lg bg-blue-600 px-3 text-sm font-medium text-white transition-colors hover:bg-blue-700"
          >
            <Plus size={16} />

            <span className="hidden sm:inline">
              New audit
            </span>
          </button>
        </div>

        {/* Mobile audit selection */}

        <div className="sr-only">
          {selectedAudit?.target ?? 'No audit selected'}
        </div>
      </header>

      {/* Audit loading/error information */}

      {auditsQuery.isError && (
        <div
          role="status"
          className="flex items-center gap-2 border-b border-amber-200 bg-amber-50 px-4 py-2 text-xs text-amber-800 sm:px-6"
        >
          <AlertCircle size={14} />

          Unable to load saved audits. Check the local API connection.
        </div>
      )}

      {selectedAudit && (
        <div className="sr-only" aria-live="polite">
          Active audit: {selectedAudit.target},
          status: {selectedAudit.status}
        </div>
      )}

      {/* Global search */}

      <SearchDialog
        open={searchOpen}
        auditId={selectedAuditId}
        onClose={() => setSearchOpen(false)}
        onNavigate={handleSearchNavigate}
      />

      {/* Create audit */}

      <CreateAuditDialog
        open={createAuditOpen}
        loading={createAuditMutation.isPending}
        onClose={() => setCreateAuditOpen(false)}
        onCreate={(target) =>
          createAuditMutation.mutate(target)
        }
      />
    </>
  );
}

export default Header;
