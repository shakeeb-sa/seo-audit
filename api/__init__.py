
"""
SEO Auditor - FastAPI Application Package.

This package contains the local HTTP API used by the
React dashboard and other local application clients.

Package responsibilities:
- FastAPI application initialization.
- API dependency management.
- REST API routes.
- Server-Sent Events (SSE).
- Local application lifecycle and middleware.

Application construction is implemented in api.app.

Importing this package does not start a server or create
an application instance.
"""

from __future__ import annotations

__version__ = "1.0.0"

__package_name__ = "seo-auditor-api"

__all__ = [
    "__version__",
    "__package_name__",
]
