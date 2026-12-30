
/**
 * SEO Auditor — Application Shell
 *
 * Phase 8: React Foundation & Design System
 *
 * Responsibilities:
 * - Provide the persistent dashboard application layout.
 * - Render the sidebar navigation.
 * - Render the global application header.
 * - Display the active route through React Router Outlet.
 * - Close temporary UI overlays after navigation.
 * - Provide an accessible skip-to-content link.
 *
 * Architecture:
 * - Sidebar: persistent navigation.
 * - Header: audit selector, global search and application actions.
 * - Outlet: active dashboard feature page.
 * - Zustand: temporary interface state.
 * - React Router: page navigation.
 */

import { useEffect } from 'react';

import { Outlet, useLocation } from 'react-router-dom';

import { Header } from './Header';
import { Sidebar } from './Sidebar';

import { useUIStore } from '../../stores/ui-store';

/**
 * Main application layout.
 *
 * This component is used as the parent route element
 * in frontend/src/app/router.tsx.
 *
 * Child routes are rendered through React Router's Outlet.
 */
export function AppShell() {
  const location = useLocation();

  const closeTransientUI = useUIStore(
    (state) => state.closeTransientUI
  );

  /**
   * Close temporary interface elements after navigation.
   *
   * This prevents the mobile navigation drawer or global
   * search dialog from remaining open after a route change.
   */
  useEffect(() => {
    closeTransientUI();
  }, [location.pathname, closeTransientUI]);

  return (
    <div
      className="flex min-h-screen w-full overflow-hidden bg-background text-foreground"
      data-testid="app-shell"
    >
      {/* Accessible keyboard navigation */}

      <a
        href="#main-content"
        className="sr-only z-50 rounded-md bg-primary px-4 py-2 text-primary-foreground focus:not-sr-only focus:absolute focus:left-4 focus:top-4"
      >
        Skip to main content
      </a>

      {/* Persistent application navigation */}

      <Sidebar />

      {/* Main application area */}

      <div className="flex min-h-screen min-w-0 flex-1 flex-col">
        {/* Global application header */}

        <Header />

        {/* Active dashboard page */}

        <main
          id="main-content"
          className="app-scrollbar min-h-0 min-w-0 flex-1 overflow-x-hidden overflow-y-auto"
          tabIndex={-1}
          aria-label="Main content"
        >
          <div className="app-container w-full px-4 py-5 sm:px-6 sm:py-6 lg:px-8 lg:py-7">
            <Outlet />
          </div>
        </main>
      </div>
    </div>
  );
}

export default AppShell;
