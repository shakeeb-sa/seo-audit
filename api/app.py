
"""
SEO Auditor - FastAPI Application.

Responsibilities:
- Create the FastAPI application through an application factory.
- Load and validate application settings.
- Initialize the canonical AuditArchive.
- Provide shared application state for API services.
- Configure local-development CORS.
- Restrict access to local hosts and origins by default.
- Register API routers when their modules are available.
- Mount the production React frontend when built.
- Provide application health information.
- Shut down managed services cleanly.

The module does not start an HTTP server.

Run the application through the project launcher or:
    uvicorn api.app:app --host 127.0.0.1 --port 8000

Python: 3.11+
"""

from __future__ import annotations

import inspect
import logging

from contextlib import asynccontextmanager
from importlib import import_module
from pathlib import Path
from typing import Any, Mapping
from urllib.parse import urlsplit


# ============================================================
# CONSTANTS
# ============================================================

API_VERSION = "1.0.0"

DEFAULT_API_PREFIX = "/api"

DEFAULT_ALLOWED_ORIGINS = (
    "http://localhost:5173",
    "http://127.0.0.1:5173",
    "http://localhost:8000",
    "http://127.0.0.1:8000",
)

DEFAULT_LOCAL_HOSTS = frozenset({
    "localhost",
    "127.0.0.1",
    "::1",
    "testserver",
})

ROUTE_MODULES = (
    "api.routes.audits",
    "api.routes.pages",
    "api.routes.links",
    "api.routes.resources",
    "api.routes.findings",
    "api.routes.diagnostics",
    "api.routes.search",
    "api.routes.exports",
    "api.routes.settings",
)

LOGGER = logging.getLogger(__name__)


# ============================================================
# EXCEPTIONS
# ============================================================

class APIConfigurationError(Exception):
    """Raised when the API application cannot be configured."""


# ============================================================
# OPTIONAL DEPENDENCY LOADING
# ============================================================

def _load_fastapi():
    """
    Load FastAPI dependencies when the application is created.

    Keeping this import inside the factory allows the rest of
    the project to import api.app without immediately requiring
    the web framework.
    """

    try:

        from fastapi import FastAPI, Request
        from fastapi.middleware.cors import CORSMiddleware
        from fastapi.responses import JSONResponse
        from fastapi.staticfiles import StaticFiles

    except ImportError as exc:

        raise APIConfigurationError(
            "FastAPI is required to run the API. "
            "Install it using: python -m pip install fastapi uvicorn"
        ) from exc

    return (
        FastAPI,
        Request,
        CORSMiddleware,
        JSONResponse,
        StaticFiles,
    )


# ============================================================
# CONFIGURATION HELPERS
# ============================================================

def _normalize_prefix(
    prefix: str,
) -> str:
    """Validate and normalize the API URL prefix."""

    if not isinstance(prefix, str):

        raise APIConfigurationError(
            "api_prefix must be a string."
        )

    normalized = prefix.strip()

    if not normalized.startswith("/"):
        normalized = "/" + normalized

    normalized = normalized.rstrip("/")

    if (
        not normalized
        or normalized == "/"
        or "//" in normalized
        or "?" in normalized
        or "#" in normalized
    ):

        raise APIConfigurationError(
            "api_prefix must be a valid non-root URL path."
        )

    return normalized


def _normalize_origins(
    origins: tuple[str, ...] | list[str] | None,
) -> tuple[str, ...]:
    """Validate and normalize configured CORS origins."""

    if origins is None:
        origins = DEFAULT_ALLOWED_ORIGINS

    if isinstance(origins, str):
        raise APIConfigurationError(
            "allowed_origins must be a collection, not a string."
        )

    normalized = []

    for origin in origins:

        if not isinstance(origin, str):
            raise APIConfigurationError(
                "Every allowed origin must be a string."
            )

        value = origin.strip().rstrip("/")

        parsed = urlsplit(value)

        if (
            parsed.scheme not in {"http", "https"}
            or not parsed.hostname
            or parsed.username is not None
            or parsed.password is not None
            or parsed.path
            or parsed.query
            or parsed.fragment
        ):

            raise APIConfigurationError(
                f"Invalid CORS origin: {origin!r}"
            )

        normalized.append(value)

    return tuple(dict.fromkeys(normalized))


def _origin_hostname(
    origin: str,
) -> str | None:
    """Extract a normalized hostname from an HTTP origin."""

    try:

        return (
            urlsplit(origin).hostname or ""
        ).lower()

    except ValueError:

        return None


def _is_local_hostname(
    hostname: str | None,
    allowed_hosts: set[str],
) -> bool:
    """Check whether a hostname is explicitly allowed locally."""

    if not hostname:
        return False

    normalized = hostname.lower().rstrip(".")

    return normalized in allowed_hosts


def _resolve_frontend_directory(
    frontend_dir: str | Path | None,
) -> Path | None:
    """Resolve the frontend build directory."""

    if frontend_dir is None:

        project_root = Path(__file__).resolve().parent.parent

        candidate = (
            project_root
            / "frontend"
            / "dist"
        )

    else:

        candidate = Path(
            frontend_dir
        ).expanduser()

    candidate = candidate.resolve()

    if not candidate.exists():
        return None

    if not candidate.is_dir():
        raise APIConfigurationError(
            f"Frontend path is not a directory: {candidate}"
        )

    if not (candidate / "index.html").is_file():
        raise APIConfigurationError(
            "Frontend directory exists but index.html is missing: "
            f"{candidate}"
        )

    return candidate


# ============================================================
# ROUTER REGISTRATION
# ============================================================

def _register_api_routers(
    application: Any,
    *,
    api_prefix: str,
) -> list[str]:
    """
    Register available API route modules.

    Future route modules are discovered when the application
    is created. Missing modules are skipped until implemented.

    A real import error inside an existing route module is
    deliberately not suppressed.
    """

    registered = []

    for module_name in ROUTE_MODULES:

        try:

            module = import_module(
                module_name
            )

        except ModuleNotFoundError as exc:

            missing_module = exc.name or ""

            if (
                module_name == missing_module
                or module_name.startswith(
                    missing_module + "."
                )
            ):

                LOGGER.debug(
                    "API route module is not available yet: %s",
                    module_name,
                )

                continue

            raise APIConfigurationError(
                f"Unable to load route module {module_name}: "
                f"missing dependency {missing_module}"
            ) from exc

        except ImportError as exc:

            raise APIConfigurationError(
                f"Unable to import API route module {module_name}: {exc}"
            ) from exc

        router = getattr(
            module,
            "router",
            None,
        )

        if router is None:

            raise APIConfigurationError(
                f"{module_name} must expose a 'router' object."
            )

        application.include_router(
            router,
            prefix=api_prefix,
        )

        registered.append(
            module_name
        )

    return registered


# ============================================================
# SERVICE LIFECYCLE
# ============================================================

async def _shutdown_services(
    services: Mapping[str, Any],
) -> None:
    """Shut down managed application services safely."""

    seen: set[int] = set()

    for service_name, service in reversed(
        list(services.items())
    ):

        if service is None:
            continue

        identity = id(service)

        if identity in seen:
            continue

        seen.add(identity)

        shutdown = getattr(
            service,
            "shutdown",
            None,
        )

        close = getattr(
            service,
            "close",
            None,
        )

        callback = (
            shutdown
            if callable(shutdown)
            else close
        )

        if not callable(callback):
            continue

        try:

            result = callback()

            if inspect.isawaitable(result):
                await result

        except Exception:

            LOGGER.exception(
                "Unable to shut down application service: %s",
                service_name,
            )


# ============================================================
# APPLICATION FACTORY
# ============================================================

def create_app(
    *,
    settings: Any = None,
    archive: Any = None,
    services: Mapping[str, Any] | None = None,
    archive_root: str | Path | None = None,
    frontend_dir: str | Path | None = None,
    allowed_origins: tuple[str, ...] | list[str] | None = None,
    allowed_hosts: set[str] | frozenset[str] | None = None,
    api_prefix: str = DEFAULT_API_PREFIX,
    register_routes: bool = True,
    allow_remote: bool = False,
):
    """
    Create and configure the FastAPI application.

    Parameters
    ----------
    settings:
        Optional validated project Settings instance.
        Defaults to config.settings.get_settings().

    archive:
        Optional initialized AuditArchive instance.
        If omitted, one is created.

    services:
        Optional mapping of service names to initialized
        service instances. These are made available through
        application.state.services.

    archive_root:
        Optional audit archive directory. Defaults to
        the project's standard "audits" directory.

    frontend_dir:
        Optional production frontend build directory.
        Defaults to frontend/dist.

    allowed_origins:
        Explicit CORS origins. Defaults to local Vite and
        local API development origins.

    allowed_hosts:
        Additional permitted hostnames.

    api_prefix:
        Prefix applied to registered API routers.

    register_routes:
        Whether to register currently available route modules.

    allow_remote:
        If True, disables local Host and Origin restrictions.
        Only enable this behind an intentionally configured
        trusted deployment boundary.

    Returns
    -------
    FastAPI
        A fully configured FastAPI application.
    """

    (
        FastAPI,
        Request,
        CORSMiddleware,
        JSONResponse,
        StaticFiles,
    ) = _load_fastapi()

    # --------------------------------------------------------
    # Validate arguments
    # --------------------------------------------------------

    if not isinstance(register_routes, bool):
        raise APIConfigurationError(
            "register_routes must be a boolean."
        )

    if not isinstance(allow_remote, bool):
        raise APIConfigurationError(
            "allow_remote must be a boolean."
        )

    normalized_prefix = _normalize_prefix(
        api_prefix
    )

    origins = _normalize_origins(
        allowed_origins
    )

    if allowed_hosts is None:

        local_hosts = set(
            DEFAULT_LOCAL_HOSTS
        )

    else:

        if isinstance(allowed_hosts, str):
            raise APIConfigurationError(
                "allowed_hosts must be a collection."
            )

        local_hosts = {
            str(host).strip().lower()
            for host in allowed_hosts
            if str(host).strip()
        }

        local_hosts.update(
            DEFAULT_LOCAL_HOSTS
        )

    for origin in origins:

        hostname = _origin_hostname(
            origin
        )

        if hostname:
            local_hosts.add(hostname)

    # --------------------------------------------------------
    # Load application settings
    # --------------------------------------------------------

    if settings is None:

        try:

            from config.settings import get_settings

            settings = get_settings()

        except Exception as exc:

            raise APIConfigurationError(
                f"Unable to load application settings: {exc}"
            ) from exc

    # --------------------------------------------------------
    # Initialize audit archive
    # --------------------------------------------------------

    if archive is None:

        try:

            from storage.audit_archive import AuditArchive

            resolved_archive_root = (
                Path(archive_root).expanduser()
                if archive_root is not None
                else Path("audits")
            )

            archive = AuditArchive(
                root_dir=resolved_archive_root
            )

        except Exception as exc:

            raise APIConfigurationError(
                f"Unable to initialize the audit archive: {exc}"
            ) from exc

    elif archive_root is not None:

        raise APIConfigurationError(
            "Provide either archive or archive_root, not both."
        )

    # --------------------------------------------------------
    # Validate and prepare services
    # --------------------------------------------------------

    if services is None:
        service_registry: dict[str, Any] = {}

    else:

        if not isinstance(services, Mapping):
            raise APIConfigurationError(
                "services must be a mapping of service names to instances."
            )

        service_registry = dict(services)

        invalid_names = [
            name
            for name in service_registry
            if not isinstance(name, str) or not name.strip()
        ]

        if invalid_names:
            raise APIConfigurationError(
                "Service names must be non-empty strings."
            )

    # --------------------------------------------------------
    # Prepare frontend
    # --------------------------------------------------------

    resolved_frontend = _resolve_frontend_directory(
        frontend_dir
    )

    # --------------------------------------------------------
    # Application lifespan
    # --------------------------------------------------------

    @asynccontextmanager
    async def lifespan(application: Any):

        application.state.started = True

        LOGGER.info(
            "SEO Auditor API started."
        )

        try:

            yield

        finally:

            application.state.started = False

            await _shutdown_services(
                application.state.services
            )

            LOGGER.info(
                "SEO Auditor API stopped."
            )

    # --------------------------------------------------------
    # Create FastAPI instance
    # --------------------------------------------------------

    application = FastAPI(
        title="SEO Auditor API",
        description=(
            "Local API for SEO auditing, crawl results, "
            "analysis, diagnostics and report exports."
        ),
        version=API_VERSION,
        lifespan=lifespan,
        docs_url=f"{normalized_prefix}/docs",
        redoc_url=f"{normalized_prefix}/redoc",
        openapi_url=f"{normalized_prefix}/openapi.json",
    )

    # --------------------------------------------------------
    # Shared application state
    # --------------------------------------------------------

    application.state.settings = settings

    application.state.archive = archive

    application.state.services = service_registry

    application.state.started = False

    application.state.allow_remote = allow_remote

    application.state.api_prefix = normalized_prefix

    application.state.frontend_directory = resolved_frontend

    application.state.registered_routes = []

    # --------------------------------------------------------
    # CORS middleware
    # --------------------------------------------------------

    application.add_middleware(
        CORSMiddleware,
        allow_origins=list(origins),
        allow_credentials=True,
        allow_methods=[
            "GET",
            "POST",
            "PUT",
            "PATCH",
            "DELETE",
            "OPTIONS",
        ],
        allow_headers=[
            "Authorization",
            "Content-Type",
            "Accept",
            "Origin",
            "X-Requested-With",
        ],
        expose_headers=[
            "Content-Disposition",
            "Content-Length",
        ],
        max_age=600,
    )

    # --------------------------------------------------------
    # Local host and origin restrictions
    # --------------------------------------------------------

    @application.middleware("http")
    async def enforce_local_access(
        request: Request,
        call_next,
    ):

        if allow_remote:
            return await call_next(request)

        host_header = request.headers.get(
            "host",
            "",
        )

        try:

            hostname = urlsplit(
                "//" + host_header
            ).hostname

        except ValueError:

            hostname = None

        if not _is_local_hostname(
            hostname,
            local_hosts,
        ):

            return JSONResponse(
                status_code=400,
                content={
                    "detail": "Requests must use an approved local host."
                },
            )

        origin = request.headers.get(
            "origin"
        )

        if origin:

            normalized_origin = origin.rstrip("/")

            origin_hostname = _origin_hostname(
                normalized_origin
            )

            origin_is_allowed = (
                normalized_origin in origins
                or _is_local_hostname(
                    origin_hostname,
                    local_hosts,
                )
            )

            if not origin_is_allowed:

                return JSONResponse(
                    status_code=403,
                    content={
                        "detail": (
                            "Requests from unapproved origins are not allowed."
                        )
                    },
                )

        return await call_next(request)

    # --------------------------------------------------------
    # Health endpoint
    # --------------------------------------------------------

    @application.get(
        f"{normalized_prefix}/health",
        tags=["System"],
        name="health_check",
    )
    async def health_check():

        return {
            "status": "ok",
            "application": "SEO Auditor",
            "version": API_VERSION,
            "api_version": API_VERSION,
            "started": application.state.started,
            "registered_route_modules": (
                application.state.registered_routes
            ),
            "available_services": sorted(
                application.state.services.keys()
            ),
        }

    # --------------------------------------------------------
    # Register available API routers
    # --------------------------------------------------------

    if register_routes:

        registered = _register_api_routers(
            application,
            api_prefix=normalized_prefix,
        )

        application.state.registered_routes = registered

    # --------------------------------------------------------
    # Mount production frontend
    # --------------------------------------------------------

    if resolved_frontend is not None:

        application.mount(
            "/",
            StaticFiles(
                directory=str(resolved_frontend),
                html=True,
            ),
            name="frontend",
        )

        LOGGER.info(
            "Production frontend mounted from %s",
            resolved_frontend,
        )

    else:

        LOGGER.info(
            "Production frontend not mounted; frontend/dist "
            "is not available yet."
        )

    return application


# ============================================================
# PUBLIC EXPORTS
# ============================================================

__all__ = [
    "API_VERSION",
    "DEFAULT_API_PREFIX",
    "DEFAULT_ALLOWED_ORIGINS",
    "DEFAULT_LOCAL_HOSTS",
    "ROUTE_MODULES",
    "APIConfigurationError",
    "create_app",
]
