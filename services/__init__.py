
"""
SEO Auditor - Application Services Package.

This package contains application-level orchestration services.

Responsibilities:
- Audit lifecycle orchestration.
- Background task management.
- Canonical data querying.
- Global search.
- Export job coordination.

Service modules:
- audit_service
- task_manager
- query_service
- search_service
- export_service

Architecture:
- Services coordinate application use cases.
- Services use storage repositories for persistence.
- API routes call services rather than implementing business logic.
- Reporting and exports use the shared query service.
- Services remain independent of frontend implementation.

This package initializer intentionally avoids importing individual
service implementations.

This prevents circular imports and allows service modules to be
initialized independently as the application is developed.
"""

from __future__ import annotations


# ============================================================
# PACKAGE METADATA
# ============================================================

__version__ = "1.0.0"

PACKAGE_NAME = "services"


# ============================================================
# SERVICE MODULE REGISTRY
# ============================================================

SERVICE_MODULES = (
    "audit_service",
    "task_manager",
    "query_service",
    "search_service",
    "export_service",
)


# ============================================================
# PUBLIC EXPORTS
# ============================================================

__all__ = [
    "__version__",
    "PACKAGE_NAME",
    "SERVICE_MODULES",
]
