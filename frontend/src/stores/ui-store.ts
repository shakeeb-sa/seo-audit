
/**
 * SEO Auditor - UI State Store
 *
 * Centralised Zustand store for dashboard interface state.
 *
 * Responsibilities:
 * - Desktop sidebar visibility and collapsed state.
 * - Mobile sidebar visibility.
 * - Global search dialog visibility.
 * - Consistent actions for opening and closing interface overlays.
 *
 * Architecture:
 * - Zustand manages temporary client-side interface state.
 * - TanStack Query manages server data and API caching.
 * - React Router manages navigation and URL state.
 *
 * The application uses the agreed light-only design.
 * Theme preferences and audit records are intentionally not duplicated here.
 */

import { create } from 'zustand';

/**
 * UI state and actions available throughout the dashboard.
 */
export interface UIState {
  // Desktop navigation
  isSidebarCollapsed: boolean;

  // Mobile navigation
  isMobileSidebarOpen: boolean;

  // Global search
  isGlobalSearchOpen: boolean;

  // Desktop sidebar actions
  setSidebarCollapsed: (collapsed: boolean) => void;
  toggleSidebar: () => void;

  // Mobile sidebar actions
  setMobileSidebarOpen: (open: boolean) => void;
  openMobileSidebar: () => void;
  closeMobileSidebar: () => void;
  toggleMobileSidebar: () => void;

  // Global search actions
  setGlobalSearchOpen: (open: boolean) => void;
  openGlobalSearch: () => void;
  closeGlobalSearch: () => void;
  toggleGlobalSearch: () => void;

  // Close temporary interface overlays
  closeTransientUI: () => void;
}

/**
 * Default dashboard interface state.
 *
 * The desktop sidebar starts expanded.
 * Mobile navigation and global search start closed.
 */
const initialUIState = {
  isSidebarCollapsed: false,
  isMobileSidebarOpen: false,
  isGlobalSearchOpen: false,
};

/**
 * Shared application UI store.
 *
 * Components should subscribe to individual state properties
 * where practical to avoid unnecessary re-renders.
 */
export const useUIStore = create<UIState>()((set) => ({
  ...initialUIState,

  // ---------------------------------------------------------
  // Desktop sidebar
  // ---------------------------------------------------------

  setSidebarCollapsed: (collapsed) => {
    set({
      isSidebarCollapsed: collapsed,
    });
  },

  toggleSidebar: () => {
    set((state) => ({
      isSidebarCollapsed: !state.isSidebarCollapsed,
    }));
  },

  // ---------------------------------------------------------
  // Mobile sidebar
  // ---------------------------------------------------------

  setMobileSidebarOpen: (open) => {
    set({
      isMobileSidebarOpen: open,
    });
  },

  openMobileSidebar: () => {
    set({
      isMobileSidebarOpen: true,
    });
  },

  closeMobileSidebar: () => {
    set({
      isMobileSidebarOpen: false,
    });
  },

  toggleMobileSidebar: () => {
    set((state) => ({
      isMobileSidebarOpen: !state.isMobileSidebarOpen,
    }));
  },

  // ---------------------------------------------------------
  // Global search
  // ---------------------------------------------------------

  setGlobalSearchOpen: (open) => {
    set({
      isGlobalSearchOpen: open,
    });
  },

  openGlobalSearch: () => {
    set({
      isGlobalSearchOpen: true,
    });
  },

  closeGlobalSearch: () => {
    set({
      isGlobalSearchOpen: false,
    });
  },

  toggleGlobalSearch: () => {
    set((state) => ({
      isGlobalSearchOpen: !state.isGlobalSearchOpen,
    }));
  },

  // ---------------------------------------------------------
  // Temporary interface state
  // ---------------------------------------------------------

  closeTransientUI: () => {
    set({
      isMobileSidebarOpen: false,
      isGlobalSearchOpen: false,
    });
  },
}));
