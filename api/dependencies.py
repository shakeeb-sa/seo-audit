
"""
SEO Auditor - API Dependencies.

Provides shared application settings, audit archive access,
per-audit database connections, canonical repositories and
application-scoped services to FastAPI routes.

Database connections are closed automatically after each
request. Shared services are cached in application state.
"""

from __future__ import annotations

import threading

from collections.abc import Generator
from typing import Any

try:
    from starlette.requests import Request
except ImportError:
    Request = Any


# ============================================================
# CONSTANTS
# ============================================================

SERVICE_QUERY = "query_service"
SERVICE_SEARCH = "search_service"
SERVICE_EXPORT = "export_service"
SERVICE_AUDIT = "audit_service"
SERVICE_TASK_MANAGER = "task_manager"

SERVICE_CACHE_LOCK_NAME = "_dependency_service_lock"

SUPPORTED_REPOSITORIES = frozenset({
    "audits",
    "pages",
    "findings",
    "links",
    "resources",
    "diagnostics",
})


# ============================================================
# EXCEPTIONS
# ============================================================

class APIDependencyError(Exception):
    """Base exception for API dependency resolution."""


class APIServiceUnavailableError(APIDependencyError):
    """Raised when an application service is unavailable."""


class APIAuditUnavailableError(APIDependencyError):
    """Raised when an audit or its database is unavailable."""


# ============================================================
# INTERNAL HELPERS
# ============================================================

def _http_exception(
    status_code: int,
    detail: str,
):
    """Create an HTTPException without importing FastAPI eagerly."""

    try:
        from fastapi import HTTPException
    except ImportError as exc:
        raise APIDependencyError(detail) from exc

    return HTTPException(
        status_code=status_code,
        detail=detail,
    )


def _get_application(request: Request) -> Any:
    """Return the FastAPI application associated with a request."""

    application = getattr(
        getattr(request, "scope", {}),
        "app",
        None,
    )

    if application is None:
        application = getattr(request, "app", None)

    if application is None:
        raise _http_exception(
            500,
            "The API application is unavailable.",
        )

    return application


def _get_state(request: Request) -> Any:
    """Return the application state."""

    application = _get_application(request)
    state = getattr(application, "state", None)

    if state is None:
        raise _http_exception(
            500,
            "The API application state is unavailable.",
        )

    return state


def _get_service_registry(state: Any) -> dict[str, Any]:
    """Return the shared application service registry."""

    services = getattr(state, "services", None)

    if services is None:
        services = {}
        state.services = services

    if not isinstance(services, dict):
        raise _http_exception(
            500,
            "The application service registry is invalid.",
        )

    return services


def _get_service_lock(state: Any) -> threading.RLock:
    """Return a shared lock for lazy service initialization."""

    lock = getattr(
        state,
        SERVICE_CACHE_LOCK_NAME,
        None,
    )

    if lock is None:
        lock = threading.RLock()
        setattr(state, SERVICE_CACHE_LOCK_NAME, lock)

    return lock


def _get_archive_from_state(state: Any) -> Any:
    """Return the canonical audit archive."""

    archive = getattr(state, "archive", None)

    if archive is None:
        raise _http_exception(
            503,
            "The audit archive has not been initialized.",
        )

    return archive


def _get_audit_id(audit_id: str) -> str:
    """Validate an audit identifier."""

    if not isinstance(audit_id, str):
        raise _http_exception(
            422,
            "audit_id must be a string.",
        )

    normalized = audit_id.strip()

    if (
        not normalized
        or len(normalized) > 128
        or not all(
            character.isalnum() or character in "._-"
            for character in normalized
        )
    ):
        raise _http_exception(
            422,
            "Invalid audit_id.",
        )

    return normalized


def _resolve_registered_service(
    state: Any,
    service_name: str,
) -> Any:
    """Resolve a service already registered in application state."""

    service = _get_service_registry(state).get(service_name)

    if service is None:
        raise _http_exception(
            503,
            f"The '{service_name}' service is not initialized.",
        )

    return service


def _raise_audit_error(
    exc: Exception,
    audit_id: str,
) -> None:
    """Translate archive errors into HTTP errors."""

    from storage.audit_archive import (
        AuditNotFoundError,
        InvalidAuditError,
    )

    if isinstance(exc, (AuditNotFoundError, InvalidAuditError)):
        raise _http_exception(
            404,
            f"Audit '{audit_id}' was not found or is unavailable.",
        ) from exc

    raise _http_exception(
        500,
        f"Unable to access audit '{audit_id}'.",
    ) from exc


# ============================================================
# APPLICATION SETTINGS
# ============================================================

def get_settings(request: Request) -> Any:
    """Inject the validated application Settings instance."""

    settings = getattr(
        _get_state(request),
        "settings",
        None,
    )

    if settings is None:
        raise _http_exception(
            503,
            "Application settings are unavailable.",
        )

    return settings


# ============================================================
# AUDIT ARCHIVE
# ============================================================

def get_audit_archive(request: Request) -> Any:
    """Inject the canonical AuditArchive."""

    return _get_archive_from_state(
        _get_state(request)
    )


def get_audit_entry(
    request: Request,
    audit_id: str,
) -> Any:
    """Resolve an existing audit archive entry."""

    normalized_id = _get_audit_id(audit_id)
    archive = get_audit_archive(request)

    try:
        return archive.open_audit(normalized_id)
    except Exception as exc:
        _raise_audit_error(exc, normalized_id)


# ============================================================
# DATABASE CONNECTION DEPENDENCIES
# ============================================================

def get_audit_store(
    request: Request,
    audit_id: str,
) -> Generator[Any, None, None]:
    """
    Open a writable database connection for one audit request.

    The connection is always closed after the request.
    """

    normalized_id = _get_audit_id(audit_id)
    archive = get_audit_archive(request)
    store = None

    try:
        archive.open_audit(normalized_id)

        store = archive.open_store(
            normalized_id,
            readonly=False,
        )

        yield store

    except GeneratorExit:
        raise

    except Exception as exc:
        _raise_audit_error(exc, normalized_id)

    finally:
        if store is not None:
            store.close()


def get_readonly_audit_store(
    request: Request,
    audit_id: str,
) -> Generator[Any, None, None]:
    """
    Open a read-only database connection.

    Use this dependency for endpoints that never modify
    audit records.
    """

    normalized_id = _get_audit_id(audit_id)
    archive = get_audit_archive(request)
    store = None

    try:
        archive.open_audit(normalized_id)

        store = archive.open_store(
            normalized_id,
            readonly=True,
        )

        yield store

    except GeneratorExit:
        raise

    except Exception as exc:
        _raise_audit_error(exc, normalized_id)

    finally:
        if store is not None:
            store.close()


# ============================================================
# REPOSITORY FACTORY
# ============================================================

def _create_repository(
    repository_name: str,
    store: Any,
) -> Any:
    """Instantiate a canonical repository."""

    if repository_name not in SUPPORTED_REPOSITORIES:
        raise _http_exception(
            500,
            f"Unsupported repository: {repository_name}.",
        )

    try:

        if repository_name == "audits":
            from storage.repositories.audits import AuditRepository
            return AuditRepository(store)

        if repository_name == "pages":
            from storage.repositories.pages import PageRepository
            return PageRepository(store)

        if repository_name == "findings":
            from storage.repositories.findings import FindingRepository
            return FindingRepository(store)

        if repository_name == "links":
            from storage.repositories.links import LinkRepository
            return LinkRepository(store)

        if repository_name == "resources":
            from storage.repositories.resources import ResourceRepository
            return ResourceRepository(store)

        if repository_name == "diagnostics":
            from storage.repositories.diagnostics import DiagnosticRepository
            return DiagnosticRepository(store)

    except ImportError as exc:
        raise _http_exception(
            500,
            f"Unable to load the {repository_name} repository.",
        ) from exc

    raise _http_exception(
        500,
        f"Unable to initialize the {repository_name} repository.",
    )


def _repository_dependency(
    request: Request,
    audit_id: str,
    repository_name: str,
) -> Generator[Any, None, None]:
    """Create a repository and manage its database connection."""

    store_generator = get_audit_store(
        request,
        audit_id,
    )

    store = next(store_generator)

    try:
        yield _create_repository(
            repository_name,
            store,
        )

    finally:
        try:
            next(store_generator)
        except StopIteration:
            pass


# ============================================================
# PUBLIC REPOSITORY DEPENDENCIES
# ============================================================

def get_audit_repository(
    request: Request,
    audit_id: str,
) -> Generator[Any, None, None]:
    """Inject the audit repository."""

    yield from _repository_dependency(
        request,
        audit_id,
        "audits",
    )


def get_page_repository(
    request: Request,
    audit_id: str,
) -> Generator[Any, None, None]:
    """Inject the page repository."""

    yield from _repository_dependency(
        request,
        audit_id,
        "pages",
    )


def get_finding_repository(
    request: Request,
    audit_id: str,
) -> Generator[Any, None, None]:
    """Inject the finding repository."""

    yield from _repository_dependency(
        request,
        audit_id,
        "findings",
    )


def get_link_repository(
    request: Request,
    audit_id: str,
) -> Generator[Any, None, None]:
    """Inject the link repository."""

    yield from _repository_dependency(
        request,
        audit_id,
        "links",
    )


def get_resource_repository(
    request: Request,
    audit_id: str,
) -> Generator[Any, None, None]:
    """Inject the resource repository."""

    yield from _repository_dependency(
        request,
        audit_id,
        "resources",
    )


def get_diagnostic_repository(
    request: Request,
    audit_id: str,
) -> Generator[Any, None, None]:
    """Inject the diagnostic repository."""

    yield from _repository_dependency(
        request,
        audit_id,
        "diagnostics",
    )


# ============================================================
# SHARED SERVICE RESOLUTION
# ============================================================

def _get_or_create_service(
    request: Request,
    service_name: str,
    factory,
) -> Any:
    """Resolve or lazily initialize an application-scoped service."""

    state = _get_state(request)
    services = _get_service_registry(state)
    lock = _get_service_lock(state)

    with lock:

        service = services.get(service_name)

        if service is not None:
            return service

        try:
            service = factory(state)

        except Exception as exc:
            raise _http_exception(
                503,
                f"Unable to initialize '{service_name}': {exc}",
            ) from exc

        if service is None:
            raise _http_exception(
                503,
                f"The '{service_name}' service could not be initialized.",
            )

        services[service_name] = service

        return service


# ============================================================
# QUERY SERVICE
# ============================================================

def get_query_service(request: Request) -> Any:
    """Inject the shared canonical QueryService."""

    def factory(state: Any):

        from services.query_service import QueryService

        return QueryService(
            _get_archive_from_state(state)
        )

    return _get_or_create_service(
        request,
        SERVICE_QUERY,
        factory,
    )


# ============================================================
# SEARCH SERVICE
# ============================================================

def get_search_service(request: Request) -> Any:
    """Inject the shared SearchService."""

    def factory(state: Any):

        from services.search_service import SearchService

        return SearchService(
            _get_archive_from_state(state)
        )

    return _get_or_create_service(
        request,
        SERVICE_SEARCH,
        factory,
    )


# ============================================================
# EXPORT SERVICE
# ============================================================

def get_export_service(request: Request) -> Any:
    """Inject the shared ExportService."""

    def factory(state: Any):

        from services.export_service import ExportService

        query_service = get_query_service(request)

        return ExportService(
            query_service,
            archive=_get_archive_from_state(state),
        )

    return _get_or_create_service(
        request,
        SERVICE_EXPORT,
        factory,
    )


# ============================================================
# AUDIT SERVICE
# ============================================================

def get_audit_service(request: Request) -> Any:
    """Inject the registered AuditService."""

    return _resolve_registered_service(
        _get_state(request),
        SERVICE_AUDIT,
    )


# ============================================================
# TASK MANAGER
# ============================================================

def get_task_manager(request: Request) -> Any:
    """Inject the application-scoped background TaskManager."""

    return _resolve_registered_service(
        _get_state(request),
        SERVICE_TASK_MANAGER,
    )


# ============================================================
# GENERAL SERVICE ACCESS
# ============================================================

def get_registered_service(
    request: Request,
    service_name: str,
) -> Any:
    """Inject an explicitly registered application service."""

    if (
        not isinstance(service_name, str)
        or not service_name.strip()
    ):
        raise _http_exception(
            422,
            "service_name must be a non-empty string.",
        )

    return _resolve_registered_service(
        _get_state(request),
        service_name.strip(),
    )


def get_application_services(
    request: Request,
) -> dict[str, Any]:
    """Return a shallow copy of the service registry."""

    return dict(
        _get_service_registry(
            _get_state(request)
        )
    )


# ============================================================
# PUBLIC EXPORTS
# ============================================================

__all__ = [
    "APIDependencyError",
    "APIServiceUnavailableError",
    "APIAuditUnavailableError",
    "get_settings",
    "get_audit_archive",
    "get_audit_entry",
    "get_audit_store",
    "get_readonly_audit_store",
    "get_audit_repository",
    "get_page_repository",
    "get_finding_repository",
    "get_link_repository",
    "get_resource_repository",
    "get_diagnostic_repository",
    "get_query_service",
    "get_search_service",
    "get_export_service",
    "get_audit_service",
    "get_task_manager",
    "get_registered_service",
    "get_application_services",
]
