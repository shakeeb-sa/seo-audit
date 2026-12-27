
"""
SEO Auditor - API Routes Package.

Central registration point for the FastAPI route modules.

Responsibilities:
- Define the authoritative API route-module registry.
- Lazily import route modules.
- Validate route modules expose FastAPI APIRouter instances.
- Assemble the complete API router.
- Include the audit SSE event router.
- Register routes on the FastAPI application.
- Avoid importing unfinished route modules during package import.

Planned route modules:
    api.routes.audits
    api.routes.pages
    api.routes.links
    api.routes.resources
    api.routes.findings
    api.routes.diagnostics
    api.routes.search
    api.routes.exports
    api.routes.settings

Each route module must expose:

    router = APIRouter(...)

Typical usage:

    from api.routes import register_routes

    register_routes(app, prefix="/api")

The route package intentionally uses lazy imports because
individual route modules are implemented separately.
"""

from __future__ import annotations

import importlib
import logging
import threading

from collections.abc import Iterable
from typing import Any

from fastapi import APIRouter, FastAPI


# ============================================================
# PACKAGE CONSTANTS
# ============================================================

API_ROUTES_VERSION = "1.0.0"

DEFAULT_API_PREFIX = "/api"

ROUTE_MODULES = (
    "audits",
    "pages",
    "links",
    "resources",
    "findings",
    "diagnostics",
    "search",
    "exports",
    "settings",
)

EVENT_MODULE = "api.events"

ROUTE_PACKAGE = __name__

LOGGER = logging.getLogger(__name__)


# ============================================================
# EXCEPTIONS
# ============================================================

class RouteRegistrationError(RuntimeError):
    """Raised when API route registration fails."""


class RouteModuleError(RouteRegistrationError):
    """Raised when a route module cannot be loaded or validated."""


# ============================================================
# ROUTER VALIDATION
# ============================================================

def _validate_prefix(prefix: str) -> str:
    """Validate and normalize an API URL prefix."""

    if not isinstance(prefix, str):
        raise ValueError(
            "API prefix must be a string."
        )

    prefix = prefix.strip()

    if not prefix:
        return ""

    if not prefix.startswith("/"):
        prefix = "/" + prefix

    if prefix != "/":
        prefix = prefix.rstrip("/")

    if "//" in prefix:
        raise ValueError(
            "API prefix cannot contain consecutive slashes."
        )

    if "{" in prefix or "}" in prefix:
        raise ValueError(
            "API prefix cannot contain path parameters."
        )

    return prefix


def _load_route_module(
    module_name: str,
) -> APIRouter:
    """
    Import and validate an individual route module.

    Every route module must expose a variable named router
    containing a FastAPI APIRouter.
    """

    if (
        not isinstance(module_name, str)
        or not module_name.strip()
    ):
        raise RouteModuleError(
            "Route module name must be a non-empty string."
        )

    full_module_name = (
        module_name
        if module_name.startswith("api.")
        else f"{ROUTE_PACKAGE}.{module_name}"
    )

    try:
        module = importlib.import_module(
            full_module_name
        )

    except ImportError as exc:
        raise RouteModuleError(
            f"Unable to import route module "
            f"'{full_module_name}': {exc}"
        ) from exc

    route = getattr(
        module,
        "router",
        None,
    )

    if not isinstance(route, APIRouter):
        raise RouteModuleError(
            f"Route module '{full_module_name}' "
            "must expose a FastAPI APIRouter named 'router'."
        )

    return route


# ============================================================
# ROUTE MODULE REGISTRY
# ============================================================

def get_route_modules() -> tuple[str, ...]:
    """Return the configured route-module names."""

    return ROUTE_MODULES


def validate_route_modules(
    module_names: Iterable[str] | None = None,
) -> dict[str, bool]:
    """
    Validate that all specified route modules can be loaded.

    Returns a dictionary containing each module's validation
    status.

    Missing or invalid modules raise RouteModuleError.
    """

    names = (
        ROUTE_MODULES
        if module_names is None
        else tuple(module_names)
    )

    results: dict[str, bool] = {}

    for module_name in names:

        _load_route_module(
            module_name
        )

        results[module_name] = True

    return results


# ============================================================
# ROUTER CONSTRUCTION
# ============================================================

def build_router(
    *,
    prefix: str = "",
    include_events: bool = True,
    module_names: Iterable[str] | None = None,
    include_route_modules: bool = True,
) -> APIRouter:
    """
    Build the complete API router.

    Parameters
    ----------
    prefix:
        Optional prefix applied to all registered endpoints.

        Example:
            /api

    include_events:
        Include the SSE router from api.events.

    module_names:
        Optional list of route modules to include.

        When omitted, all nine planned route modules are loaded.

    include_route_modules:
        When False, only the optional SSE router is included.

        This is useful for testing the package before all
        individual route modules have been generated.

    Returns
    -------
    APIRouter
        A newly assembled API router.

    Notes
    -----
    Individual route modules are imported lazily.

    By default, missing route modules are treated as errors.
    """

    normalized_prefix = _validate_prefix(
        prefix
    )

    if module_names is None:
        names = ROUTE_MODULES
    else:
        names = tuple(module_names)

    if len(names) != len(set(names)):
        raise ValueError(
            "Duplicate route module names are not allowed."
        )

    unknown_modules = set(names) - set(ROUTE_MODULES)

    if unknown_modules:
        raise ValueError(
            "Unknown route modules: "
            + ", ".join(sorted(unknown_modules))
        )

    assembled_router = APIRouter(
        prefix=normalized_prefix
    )

    if include_route_modules:

        for module_name in names:

            child_router = _load_route_module(
                module_name
            )

            assembled_router.include_router(
                child_router
            )

            LOGGER.debug(
                "Registered API route module: %s",
                module_name,
            )

    if include_events:

        try:
            events_module = importlib.import_module(
                EVENT_MODULE
            )

        except ImportError as exc:
            raise RouteModuleError(
                f"Unable to import SSE event module "
                f"'{EVENT_MODULE}': {exc}"
            ) from exc

        events_router = getattr(
            events_module,
            "router",
            None,
        )

        if not isinstance(events_router, APIRouter):
            raise RouteModuleError(
                f"'{EVENT_MODULE}' must expose "
                "a FastAPI APIRouter named 'router'."
            )

        assembled_router.include_router(
            events_router
        )

        LOGGER.debug(
            "Registered SSE event router."
        )

    return assembled_router


# ============================================================
# APPLICATION REGISTRATION
# ============================================================

def register_routes(
    app: FastAPI,
    *,
    prefix: str = DEFAULT_API_PREFIX,
    include_events: bool = True,
    module_names: Iterable[str] | None = None,
    include_route_modules: bool = True,
) -> APIRouter:
    """
    Register API routes on a FastAPI application.

    The complete router is constructed and validated before
    being added to the application.

    Calling this function twice on the same application
    with the same route prefix is rejected to prevent
    accidental duplicate route registration.

    Returns
    -------
    APIRouter
        The router registered on the application.
    """

    if not isinstance(app, FastAPI):
        raise TypeError(
            "app must be a FastAPI application instance."
        )

    normalized_prefix = _validate_prefix(
        prefix
    )

    state = app.state

    registered = getattr(
        state,
        "_seo_auditor_registered_route_prefixes",
        None,
    )

    if registered is None:
        registered = set()

        setattr(
            state,
            "_seo_auditor_registered_route_prefixes",
            registered,
        )

    lock = getattr(
        state,
        "_seo_auditor_route_registration_lock",
        None,
    )

    if lock is None:

        lock = threading.RLock()

        setattr(
            state,
            "_seo_auditor_route_registration_lock",
            lock,
        )

    with lock:

        if normalized_prefix in registered:
            raise RouteRegistrationError(
                "API routes have already been registered "
                f"for prefix '{normalized_prefix}'."
            )

        # Build and validate the entire router before
        # modifying the application.

        assembled_router = build_router(
            prefix=normalized_prefix,
            include_events=include_events,
            module_names=module_names,
            include_route_modules=include_route_modules,
        )

        app.include_router(
            assembled_router
        )

        registered.add(
            normalized_prefix
        )

    LOGGER.info(
        "Registered SEO Auditor API routes at prefix '%s'.",
        normalized_prefix or "/",
    )

    return assembled_router


# ============================================================
# ROUTE PACKAGE INFORMATION
# ============================================================

def get_route_manifest() -> dict[str, Any]:
    """
    Return route package metadata.

    This function does not import individual route modules.
    """

    return {
        "version": API_ROUTES_VERSION,
        "package": ROUTE_PACKAGE,
        "default_prefix": DEFAULT_API_PREFIX,
        "modules": list(ROUTE_MODULES),
        "events_module": EVENT_MODULE,
        "lazy_loading": True,
    }


# ============================================================
# PUBLIC EXPORTS
# ============================================================

__all__ = [
    "API_ROUTES_VERSION",
    "DEFAULT_API_PREFIX",
    "ROUTE_MODULES",
    "RouteRegistrationError",
    "RouteModuleError",
    "get_route_modules",
    "validate_route_modules",
    "build_router",
    "register_routes",
    "get_route_manifest",
]
