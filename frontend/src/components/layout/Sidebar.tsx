
/**
 * SEO Auditor — Sidebar Navigation
 *
 * Phase 8: React Foundation & Design System
 *
 * Responsibilities:
 * - Provide persistent dashboard navigation.
 * - Organise all registered dashboard routes into sections.
 * - Highlight the currently active route.
 * - Support expanded and collapsed desktop navigation.
 * - Support an expandable mobile navigation drawer.
 * - Integrate with the Zustand UI store.
 *
 * Dependencies:
 * - react-router-dom
 * - lucide-react
 * - Zustand UI store
 */

import {
  Activity,
  Accessibility,
  AlertCircle,
  ArrowLeftRight,
  BookOpen,
  ChevronLeft,
  ChevronRight,
  CircleHelp,
  Code2,
  Database,
  FileBarChart,
  FileSearch,
  FileText,
  Gauge,
  Globe,
  Image,
  Languages,
  LayoutDashboard,
  Link2,
  ListTree,
  Menu,
  Network,
  Newspaper,
  PanelLeftClose,
  PanelLeftOpen,
  Search,
  SearchCheck,
  Settings,
  ShieldCheck,
  ShoppingCart,
  Smartphone,
  Tags,
  X,
} from 'lucide-react';

import type { LucideIcon } from 'lucide-react';

import { NavLink } from 'react-router-dom';

import { useUIStore } from '../../stores/ui-store';

// ============================================================
// NAVIGATION TYPES
// ============================================================

interface NavigationItem {
  label: string;
  to: string;
  icon: LucideIcon;
  description: string;
}

interface NavigationGroup {
  label: string;
  items: NavigationItem[];
}

// ============================================================
// NAVIGATION CONFIGURATION
// ============================================================

/**
 * Every destination below matches an existing route
 * registered in frontend/src/app/router.tsx.
 *
 * Keep route paths synchronised with that router.
 */

const overviewItem: NavigationItem = {
  label: 'Overview',
  to: '/',
  icon: LayoutDashboard,
  description: 'Central SEO audit overview and website health',
};

const navigationGroups: NavigationGroup[] = [
  {
    label: 'Crawl & Pages',
    items: [
      {
        label: 'Crawl',
        to: '/crawl',
        icon: Activity,
        description: 'Crawl progress, discovery and coverage',
      },
      {
        label: 'Pages',
        to: '/pages',
        icon: FileSearch,
        description: 'Crawled page inventory and inspection',
      },
    ],
  },

  {
    label: 'On-Page SEO',
    items: [
      {
        label: 'Metadata',
        to: '/metadata',
        icon: FileText,
        description: 'Titles, descriptions and metadata',
      },
      {
        label: 'Headings',
        to: '/headings',
        icon: ListTree,
        description: 'Heading structure and hierarchy',
      },
      {
        label: 'Canonicals',
        to: '/canonicals',
        icon: Link2,
        description: 'Canonical declarations and conflicts',
      },
      {
        label: 'Indexability',
        to: '/indexability',
        icon: SearchCheck,
        description: 'Indexability and crawl directives',
      },
    ],
  },

  {
    label: 'Content Intelligence',
    items: [
      {
        label: 'Content',
        to: '/content',
        icon: BookOpen,
        description: 'Page content and content quality',
      },
      {
        label: 'Duplicates',
        to: '/duplicates',
        icon: Copy,
        description: 'Duplicate and similar content',
      },
      {
        label: 'Keywords',
        to: '/keywords',
        icon: Tags,
        description: 'Keyword and topic intelligence',
      },
      {
        label: 'Publishing',
        to: '/publishing',
        icon: Newspaper,
        description: 'Publishing and article analysis',
      },
    ],
  },

  {
    label: 'Links & Assets',
    items: [
      {
        label: 'Links',
        to: '/links',
        icon: Link2,
        description: 'Internal and external link intelligence',
      },
      {
        label: 'Images',
        to: '/images',
        icon: Image,
        description: 'Image resources and image SEO',
      },
      {
        label: 'Media',
        to: '/media',
        icon: FileBarChart,
        description: 'Video, audio and media resources',
      },
      {
        label: 'Resources',
        to: '/resources',
        icon: Database,
        description: 'Website resource inventory',
      },
      {
        label: 'Navigation',
        to: '/navigation',
        icon: Network,
        description: 'Website navigation and architecture',
      },
    ],
  },

  {
    label: 'Technical SEO',
    items: [
      {
        label: 'Sitemaps',
        to: '/sitemaps',
        icon: FileText,
        description: 'XML sitemap intelligence',
      },
      {
        label: 'Robots.txt',
        to: '/robots',
        icon: ShieldCheck,
        description: 'Robots directives and crawl controls',
      },
      {
        label: 'Redirects',
        to: '/redirects',
        icon: ArrowLeftRight,
        description: 'Redirect chains and destinations',
      },
      {
        label: 'Structured Data',
        to: '/schema',
        icon: Code2,
        description: 'Schema.org and structured data',
      },
      {
        label: 'JavaScript SEO',
        to: '/javascript',
        icon: Code2,
        description: 'JavaScript rendering and extraction',
      },
      {
        label: 'Mobile SEO',
        to: '/mobile',
        icon: Smartphone,
        description: 'Mobile SEO and usability',
      },
      {
        label: 'International SEO',
        to: '/international',
        icon: Languages,
        description: 'Hreflang and international targeting',
      },
    ],
  },

  {
    label: 'Website Quality',
    items: [
      {
        label: 'Performance',
        to: '/performance',
        icon: Gauge,
        description: 'Performance and Core Web Vitals',
      },
      {
        label: 'Accessibility',
        to: '/accessibility',
        icon: Accessibility,
        description: 'Accessibility findings and diagnostics',
      },
      {
        label: 'Security',
        to: '/security',
        icon: ShieldCheck,
        description: 'Passive website security analysis',
      },
    ],
  },

  {
    label: 'Audit Management',
    items: [
      {
        label: 'E-commerce',
        to: '/ecommerce',
        icon: ShoppingCart,
        description: 'E-commerce SEO intelligence',
      },
      {
        label: 'Issues',
        to: '/issues',
        icon: AlertCircle,
        description: 'Prioritised SEO findings and issues',
      },
      {
        label: 'Diagnostics',
        to: '/diagnostics',
        icon: Activity,
        description: 'Crawler and extraction diagnostics',
      },
      {
        label: 'Exports',
        to: '/exports',
        icon: FileBarChart,
        description: 'Audit reports and downloadable exports',
      },
      {
        label: 'Page Comparison',
        to: '/page-comparison',
        icon: ArrowLeftRight,
        description: 'Compare pages and their SEO signals',
      },
      {
        label: 'Settings',
        to: '/settings',
        icon: Settings,
        description: 'Audit and application settings',
      },
    ],
  },
];

// ============================================================
// NAVIGATION ITEM COMPONENT
// ============================================================

interface SidebarLinkProps {
  item: NavigationItem;
  collapsed: boolean;
  onNavigate: () => void;
}

function SidebarLink({
  item,
  collapsed,
  onNavigate,
}: SidebarLinkProps) {
  const Icon = item.icon;

  return (
    <NavLink
      to={item.to}
      end={item.to === '/'}
      title={collapsed ? item.label : item.description}
      aria-label={item.label}
      onClick={onNavigate}
      className={({ isActive }) =>
        [
          'group flex min-h-10 w-full items-center gap-3 rounded-lg px-3 py-2',
          'text-sm font-medium transition-colors duration-150',
          'focus-visible:outline-2 focus-visible:outline-offset-2',
          'focus-visible:outline-blue-500',
          'lg:justify-start',
          collapsed ? 'lg:justify-center lg:px-2' : '',
          isActive
            ? 'bg-blue-50 text-blue-700'
            : 'text-slate-600 hover:bg-slate-100 hover:text-slate-900',
        ]
          .filter(Boolean)
          .join(' ')
      }
    >
      {({ isActive }) => (
        <>
          <Icon
            size={19}
            strokeWidth={isActive ? 2.2 : 1.8}
            className={[
              'shrink-0 transition-colors',
              isActive
                ? 'text-blue-600'
                : 'text-slate-500 group-hover:text-slate-700',
            ].join(' ')}
            aria-hidden="true"
          />

          <span
            className={[
              'min-w-0 flex-1 truncate',
              collapsed ? 'lg:hidden' : '',
            ].join(' ')}
          >
            {item.label}
          </span>

          {isActive && (
            <span
              className={[
                'h-1.5 w-1.5 shrink-0 rounded-full bg-blue-600',
                collapsed ? 'lg:hidden' : '',
              ].join(' ')}
              aria-hidden="true"
            />
          )}
        </>
      )}
    </NavLink>
  );
}

// ============================================================
// NAVIGATION GROUP COMPONENT
// ============================================================

interface SidebarGroupProps {
  group: NavigationGroup;
  collapsed: boolean;
  onNavigate: () => void;
}

function SidebarGroup({
  group,
  collapsed,
  onNavigate,
}: SidebarGroupProps) {
  return (
    <section
      className="mb-5"
      aria-label={group.label}
    >
      <h2
        className={[
          'mb-2 px-3 text-[10px] font-semibold uppercase',
          'tracking-[0.09em] text-slate-400',
          collapsed ? 'lg:hidden' : '',
        ].join(' ')}
      >
        {group.label}
      </h2>

      <div className="flex flex-col gap-1">
        {group.items.map((item) => (
          <SidebarLink
            key={item.to}
            item={item}
            collapsed={collapsed}
            onNavigate={onNavigate}
          />
        ))}
      </div>
    </section>
  );
}

// ============================================================
// MAIN SIDEBAR COMPONENT
// ============================================================

export function Sidebar() {
  const isSidebarCollapsed = useUIStore(
    (state) => state.isSidebarCollapsed
  );

  const isMobileSidebarOpen = useUIStore(
    (state) => state.isMobileSidebarOpen
  );

  const toggleSidebar = useUIStore(
    (state) => state.toggleSidebar
  );

  const closeMobileSidebar = useUIStore(
    (state) => state.closeMobileSidebar
  );

  const handleNavigation = () => {
    closeMobileSidebar();
  };

  return (
    <>
      {/* -----------------------------------------------------
          Mobile backdrop
          ----------------------------------------------------- */}

      <button
        type="button"
        aria-label="Close navigation menu"
        aria-hidden={!isMobileSidebarOpen}
        tabIndex={isMobileSidebarOpen ? 0 : -1}
        onClick={closeMobileSidebar}
        className={[
          'fixed inset-0 z-40 bg-slate-950/40',
          'transition-opacity duration-200 lg:hidden',
          isMobileSidebarOpen
            ? 'visible opacity-100'
            : 'invisible pointer-events-none opacity-0',
        ].join(' ')}
      />

      {/* -----------------------------------------------------
          Sidebar container
          ----------------------------------------------------- */}

      <aside
        id="application-sidebar"
        aria-label="Main navigation"
        className={[
          'fixed inset-y-0 left-0 z-50 flex h-screen shrink-0',
          'flex-col border-r border-slate-200 bg-white',
          'transition-[width,transform] duration-200 ease-in-out',
          'w-[280px]',
          'lg:sticky lg:top-0 lg:z-20 lg:translate-x-0',
          'lg:w-[264px]',
          isSidebarCollapsed ? 'lg:w-[72px]' : '',
          isMobileSidebarOpen
            ? 'translate-x-0'
            : '-translate-x-full',
        ]
          .filter(Boolean)
          .join(' ')}
      >
        {/* ---------------------------------------------------
            Brand header
            --------------------------------------------------- */}

        <div
          className={[
            'flex h-16 shrink-0 items-center border-b border-slate-200',
            'px-4',
            isSidebarCollapsed ? 'lg:justify-center lg:px-2' : '',
          ].join(' ')}
        >
          <div className="flex min-w-0 flex-1 items-center gap-3">
            <div
              className="flex h-9 w-9 shrink-0 items-center justify-center rounded-xl bg-blue-600 text-white shadow-sm"
              aria-hidden="true"
            >
              <SearchCheck size={21} strokeWidth={2.2} />
            </div>

            <div
              className={[
                'min-w-0 flex-1',
                isSidebarCollapsed ? 'lg:hidden' : '',
              ].join(' ')}
            >
              <p className="truncate text-sm font-bold tracking-tight text-slate-900">
                SEO Auditor
              </p>

              <p className="truncate text-[10px] font-medium uppercase tracking-[0.1em] text-slate-400">
                Intelligence Platform
              </p>
            </div>
          </div>

          {/* Mobile close button */}

          <button
            type="button"
            onClick={closeMobileSidebar}
            aria-label="Close navigation"
            className="ml-2 flex h-8 w-8 shrink-0 items-center justify-center rounded-lg text-slate-500 transition-colors hover:bg-slate-100 hover:text-slate-900 lg:hidden"
          >
            <X size={19} />
          </button>

          {/* Desktop collapse button */}

          <button
            type="button"
            onClick={toggleSidebar}
            aria-label={
              isSidebarCollapsed
                ? 'Expand sidebar'
                : 'Collapse sidebar'
            }
            aria-expanded={!isSidebarCollapsed}
            title={
              isSidebarCollapsed
                ? 'Expand sidebar'
                : 'Collapse sidebar'
            }
            className={[
              'hidden h-8 w-8 shrink-0 items-center justify-center',
              'rounded-lg text-slate-500 transition-colors',
              'hover:bg-slate-100 hover:text-slate-900 lg:flex',
              isSidebarCollapsed ? 'lg:hidden' : '',
            ].join(' ')}
          >
            <PanelLeftClose size={18} />
          </button>

          {isSidebarCollapsed && (
            <button
              type="button"
              onClick={toggleSidebar}
              aria-label="Expand sidebar"
              title="Expand sidebar"
              className="hidden h-8 w-8 shrink-0 items-center justify-center rounded-lg text-slate-500 transition-colors hover:bg-slate-100 hover:text-slate-900 lg:flex"
            >
              <PanelLeftOpen size={18} />
            </button>
          )}
        </div>

        {/* ---------------------------------------------------
            Navigation
            --------------------------------------------------- */}

        <nav
          className="app-scrollbar min-h-0 flex-1 overflow-x-hidden overflow-y-auto px-3 py-5"
          aria-label="Dashboard sections"
        >
          {/* Overview */}

          <div className="mb-5">
            <SidebarLink
              item={overviewItem}
              collapsed={isSidebarCollapsed}
              onNavigate={handleNavigation}
            />
          </div>

          {/* Grouped navigation */}

          {navigationGroups.map((group) => (
            <SidebarGroup
              key={group.label}
              group={group}
              collapsed={isSidebarCollapsed}
              onNavigate={handleNavigation}
            />
          ))}
        </nav>

        {/* ---------------------------------------------------
            Sidebar footer
            --------------------------------------------------- */}

        <div className="shrink-0 border-t border-slate-200 p-3">
          <div
            className={[
              'flex items-center gap-3 rounded-lg bg-slate-50 px-3 py-3',
              isSidebarCollapsed ? 'lg:justify-center lg:px-1' : '',
            ].join(' ')}
          >
            <div
              className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg border border-slate-200 bg-white text-slate-500"
              aria-hidden="true"
            >
              <CircleHelp size={17} />
            </div>

            <div
              className={[
                'min-w-0 flex-1',
                isSidebarCollapsed ? 'lg:hidden' : '',
              ].join(' ')}
            >
              <p className="text-xs font-semibold text-slate-700">
                Local workspace
              </p>

              <p className="mt-0.5 text-[11px] text-slate-500">
                SEO audit environment
              </p>
            </div>
          </div>

          <p
            className={[
              'mt-3 px-3 text-[10px] text-slate-400',
              isSidebarCollapsed ? 'lg:hidden' : '',
            ].join(' ')}
          >
            SEO Auditor · Version 1.0
          </p>
        </div>
      </aside>
    </>
  );
}

export default Sidebar;
