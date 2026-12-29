
/**
 * SEO Auditor - Frontend API Client
 *
 * Centralized HTTP communication with the local FastAPI backend.
 *
 * API base URL:
 *   /api
 *
 * Development:
 *   Vite proxies /api requests to http://127.0.0.1:8000.
 *
 * Production:
 *   FastAPI serves the frontend and API from the same local origin.
 */

export const API_BASE_URL = (
  import.meta.env.VITE_API_BASE_URL || '/api'
).replace(/\/+$/, '');

// ============================================================
// TYPES
// ============================================================

export type QueryValue =
  | string
  | number
  | boolean
  | null
  | undefined
  | readonly (string | number | boolean)[];

export type QueryParams = Record<string, QueryValue>;

export interface ApiRequestOptions
  extends Omit<RequestInit, 'body'> {
  query?: QueryParams;
  body?: unknown;
}

export interface ApiErrorResponse {
  detail?: unknown;
  message?: string;
  [key: string]: unknown;
}

// ============================================================
// API ERROR
// ============================================================

export class ApiError extends Error {
  readonly status: number;
  readonly statusText: string;
  readonly details: unknown;

  constructor(
    message: string,
    status: number,
    statusText: string,
    details?: unknown,
  ) {
    super(message);

    this.name = 'ApiError';
    this.status = status;
    this.statusText = statusText;
    this.details = details;

    Object.setPrototypeOf(this, ApiError.prototype);
  }
}

// ============================================================
// QUERY STRING
// ============================================================

export function buildQueryString(
  params?: QueryParams,
): string {
  if (!params) {
    return '';
  }

  const searchParams = new URLSearchParams();

  for (const [key, value] of Object.entries(params)) {
    if (value === undefined || value === null) {
      continue;
    }

    if (Array.isArray(value)) {
      for (const item of value) {
        searchParams.append(key, String(item));
      }

      continue;
    }

    searchParams.append(key, String(value));
  }

  const queryString = searchParams.toString();

  return queryString ? `?${queryString}` : '';
}

// ============================================================
// RESPONSE PARSING
// ============================================================

async function parseResponseBody(
  response: Response,
): Promise<unknown> {
  if (response.status === 204) {
    return undefined;
  }

  const text = await response.text();

  if (!text.trim()) {
    return undefined;
  }

  const contentType = response.headers.get('content-type');

  if (contentType?.includes('application/json')) {
    try {
      return JSON.parse(text) as unknown;
    } catch {
      return text;
    }
  }

  return text;
}

function getErrorMessage(
  details: unknown,
  fallback: string,
): string {
  if (
    typeof details === 'object' &&
    details !== null
  ) {
    const errorDetails = details as ApiErrorResponse;

    if (typeof errorDetails.detail === 'string') {
      return errorDetails.detail;
    }

    if (typeof errorDetails.message === 'string') {
      return errorDetails.message;
    }
  }

  if (typeof details === 'string' && details.trim()) {
    return details;
  }

  return fallback;
}

// ============================================================
// CORE HTTP CLIENT
// ============================================================

export async function apiRequest<T = unknown>(
  path: string,
  options: ApiRequestOptions = {},
): Promise<T> {
  const {
    query,
    body,
    headers: suppliedHeaders,
    ...requestOptions
  } = options;

  if (!path.startsWith('/')) {
    throw new Error(
      'API request paths must begin with "/".',
    );
  }

  const headers = new Headers(suppliedHeaders);

  headers.set('Accept', 'application/json');

  if (body !== undefined && !headers.has('Content-Type')) {
    headers.set('Content-Type', 'application/json');
  }

  const url =
    `${API_BASE_URL}${path}${buildQueryString(query)}`;

  let response: Response;

  try {
    response = await fetch(url, {
      ...requestOptions,
      headers,
      credentials: 'same-origin',
      body:
        body === undefined
          ? undefined
          : JSON.stringify(body),
    });
  } catch (error) {
    if (
      error instanceof DOMException &&
      error.name === 'AbortError'
    ) {
      throw error;
    }

    throw new ApiError(
      'Unable to connect to the SEO Auditor API. Make sure the local backend is running.',
      0,
      'Network Error',
      error,
    );
  }

  const responseBody = await parseResponseBody(response);

  if (!response.ok) {
    throw new ApiError(
      getErrorMessage(
        responseBody,
        `API request failed with status ${response.status}.`,
      ),
      response.status,
      response.statusText,
      responseBody,
    );
  }

  return responseBody as T;
}

// ============================================================
// PATH HELPERS
// ============================================================

function auditPath(auditId: string): string {
  if (!auditId.trim()) {
    throw new Error('auditId cannot be empty.');
  }

  return `/audits/${encodeURIComponent(auditId)}`;
}

function pagePath(
  auditId: string,
  pageId: string,
): string {
  if (!pageId.trim()) {
    throw new Error('pageId cannot be empty.');
  }

  return `${auditPath(auditId)}/pages/${encodeURIComponent(pageId)}`;
}

// ============================================================
// HEALTH API
// ============================================================

export const healthApi = {
  check<T = unknown>(
    signal?: AbortSignal,
  ): Promise<T> {
    return apiRequest<T>('/health', {
      method: 'GET',
      signal,
    });
  },
};

// ============================================================
// AUDIT API
// ============================================================

export const auditApi = {
  list<T = unknown>(
    params?: QueryParams,
    signal?: AbortSignal,
  ): Promise<T> {
    return apiRequest<T>('/audits', {
      method: 'GET',
      query: params,
      signal,
    });
  },

  create<T = unknown>(
    payload: unknown,
    signal?: AbortSignal,
  ): Promise<T> {
    return apiRequest<T>('/audits', {
      method: 'POST',
      body: payload,
      signal,
    });
  },

  get<T = unknown>(
    auditId: string,
    signal?: AbortSignal,
  ): Promise<T> {
    return apiRequest<T>(auditPath(auditId), {
      method: 'GET',
      signal,
    });
  },

  reopen<T = unknown>(
    auditId: string,
    signal?: AbortSignal,
  ): Promise<T> {
    return apiRequest<T>(
      `${auditPath(auditId)}/reopen`,
      {
        method: 'POST',
        signal,
      },
    );
  },

  start<T = unknown>(
    auditId: string,
    payload?: unknown,
    signal?: AbortSignal,
  ): Promise<T> {
    return apiRequest<T>(
      `${auditPath(auditId)}/start`,
      {
        method: 'POST',
        body: payload,
        signal,
      },
    );
  },

  cancel<T = unknown>(
    auditId: string,
    signal?: AbortSignal,
  ): Promise<T> {
    return apiRequest<T>(
      `${auditPath(auditId)}/cancel`,
      {
        method: 'POST',
        signal,
      },
    );
  },
};

// ============================================================
// PAGE API
// ============================================================

export const pageApi = {
  list<T = unknown>(
    auditId: string,
    params?: QueryParams,
    signal?: AbortSignal,
  ): Promise<T> {
    return apiRequest<T>(
      `${auditPath(auditId)}/pages`,
      {
        method: 'GET',
        query: params,
        signal,
      },
    );
  },

  get<T = unknown>(
    auditId: string,
    pageId: string,
    signal?: AbortSignal,
  ): Promise<T> {
    return apiRequest<T>(
      pagePath(auditId, pageId),
      {
        method: 'GET',
        signal,
      },
    );
  },

  getProfile<T = unknown>(
    auditId: string,
    pageId: string,
    signal?: AbortSignal,
  ): Promise<T> {
    return apiRequest<T>(
      `${pagePath(auditId, pageId)}/profile`,
      {
        method: 'GET',
        signal,
      },
    );
  },

  getContent<T = unknown>(
    auditId: string,
    pageId: string,
    signal?: AbortSignal,
  ): Promise<T> {
    return apiRequest<T>(
      `${pagePath(auditId, pageId)}/content`,
      {
        method: 'GET',
        signal,
      },
    );
  },

  getHtmlEvidence<T = unknown>(
    auditId: string,
    pageId: string,
    signal?: AbortSignal,
  ): Promise<T> {
    return apiRequest<T>(
      `${pagePath(auditId, pageId)}/html`,
      {
        method: 'GET',
        signal,
      },
    );
  },
};

// ============================================================
// GLOBAL SEARCH API
// ============================================================

export const searchApi = {
  search<T = unknown>(
    auditId: string,
    query: string,
    params?: Omit<QueryParams, 'q'>,
    signal?: AbortSignal,
  ): Promise<T> {
    if (!query.trim()) {
      throw new Error('Search query cannot be empty.');
    }

    return apiRequest<T>(
      `${auditPath(auditId)}/search`,
      {
        method: 'GET',
        query: {
          ...params,
          q: query,
        },
        signal,
      },
    );
  },
};

// ============================================================
// EXPORT API
// ============================================================

export const exportApi = {
  list<T = unknown>(
    auditId: string,
    params?: QueryParams,
    signal?: AbortSignal,
  ): Promise<T> {
    return apiRequest<T>(
      `${auditPath(auditId)}/exports`,
      {
        method: 'GET',
        query: params,
        signal,
      },
    );
  },

  create<T = unknown>(
    auditId: string,
    payload: unknown,
    signal?: AbortSignal,
  ): Promise<T> {
    return apiRequest<T>(
      `${auditPath(auditId)}/exports`,
      {
        method: 'POST',
        body: payload,
        signal,
      },
    );
  },

  get<T = unknown>(
    auditId: string,
    exportId: string,
    signal?: AbortSignal,
  ): Promise<T> {
    return apiRequest<T>(
      `${auditPath(auditId)}/exports/${encodeURIComponent(exportId)}`,
      {
        method: 'GET',
        signal,
      },
    );
  },

  downloadUrl(
    auditId: string,
    exportId: string,
  ): string {
    return (
      `${API_BASE_URL}${auditPath(auditId)}/exports/` +
      `${encodeURIComponent(exportId)}/download`
    );
  },
};

// ============================================================
// AUDIT SETTINGS API
// ============================================================

export const settingsApi = {
  get<T = unknown>(
    auditId: string,
    signal?: AbortSignal,
  ): Promise<T> {
    return apiRequest<T>(
      `${auditPath(auditId)}/settings`,
      {
        method: 'GET',
        signal,
      },
    );
  },

  update<T = unknown>(
    auditId: string,
    settings: Record<string, unknown>,
    signal?: AbortSignal,
  ): Promise<T> {
    return apiRequest<T>(
      `${auditPath(auditId)}/settings`,
      {
        method: 'PATCH',
        body: { settings },
        signal,
      },
    );
  },
};