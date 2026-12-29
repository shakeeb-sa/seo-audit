
import { QueryClient } from '@tanstack/react-query';

/**
 * SEO Auditor - Shared TanStack Query Client
 *
 * Centralized server-state management for the React application.
 *
 * Responsibilities:
 * - API response caching
 * - Query retry behaviour
 * - Stale data management
 * - Automatic refetching
 * - Mutation defaults
 *
 * Compatible with TanStack React Query v5.
 */

// ============================================================
// QUERY RETRY POLICY
// ============================================================

function shouldRetryQuery(
  failureCount: number,
  error: unknown,
): boolean {
  // Never retry more than twice.
  if (failureCount >= 2) {
    return false;
  }

  // Do not retry requests cancelled by the application.
  if (
    error instanceof DOMException &&
    error.name === 'AbortError'
  ) {
    return false;
  }

  // Do not retry known HTTP client errors (4xx).
  if (
    typeof error === 'object' &&
    error !== null &&
    'status' in error
  ) {
    const status = (error as { status: unknown }).status;

    if (
      typeof status === 'number' &&
      status >= 400 &&
      status < 500
    ) {
      return false;
    }
  }

  // Retry network errors and server errors.
  return true;
}

// ============================================================
// QUERY RETRY DELAY
// ============================================================

function getQueryRetryDelay(
  attemptIndex: number,
): number {
  return Math.min(
    1000 * 2 ** attemptIndex,
    10000,
  );
}

// ============================================================
// SHARED QUERY CLIENT
// ============================================================

export const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      // Keep recently fetched data fresh for 30 seconds.
      staleTime: 30 * 1000,

      // Retain inactive query data for 5 minutes.
      gcTime: 5 * 60 * 1000,

      // Retry temporary network and server failures.
      retry: shouldRetryQuery,

      // Exponential retry delay, capped at 10 seconds.
      retryDelay: getQueryRetryDelay,

      // Refresh stale queries when the browser regains focus.
      refetchOnWindowFocus: true,

      // Refresh stale queries after network reconnection.
      refetchOnReconnect: true,

      // Refresh stale queries when components mount.
      refetchOnMount: true,

      // Do not automatically poll API endpoints.
      refetchInterval: false,

      // Only run queries while the browser is online.
      networkMode: 'online',
    },

    mutations: {
      // Do not automatically repeat potentially state-changing requests.
      retry: false,

      // Wait for an online connection before running mutations.
      networkMode: 'online',
    },
  },
});
