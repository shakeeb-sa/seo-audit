
"""
SEO Auditor - Audit Settings API Routes.

Responsibilities:
- Read effective settings for an individual audit.
- Update validated audit-specific settings.
- Persist settings in the audit manifest.
- Expose the editable settings schema.
- Prevent changes to protected application and audit identity fields.
- Prevent modification of archived audits.

Configuration:
- Defaults come from config.settings.Settings.
- Audit-specific overrides are stored in manifest.json.
- Pydantic validates all effective settings before persistence.

No global .env or application-wide settings are modified.

Python: 3.11+
"""

from __future__ import annotations

import logging

from collections.abc import Mapping
from typing import Any

from fastapi import (
    APIRouter,
    HTTPException,
    Request,
)
from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    ValidationError,
)

from config.settings import Settings
from storage.audit_archive import (
    AuditArchive,
    AuditArchiveError,
    AuditNotFoundError,
    InvalidAuditError,
)


# ============================================================
# CONSTANTS
# ============================================================

LOGGER = logging.getLogger(__name__)

SETTINGS_MANIFEST_KEY = "audit_config"


# ============================================================
# EDITABLE AUDIT SETTINGS
# ============================================================

EDITABLE_SETTINGS = frozenset({
    # Crawl scope and discovery
    "max_urls",
    "max_depth",
    "max_sitemap_urls",
    "max_sitemap_size_bytes",
    "allowed_domains",
    "include_subdomains",
    "follow_external_links",
    "include_patterns",
    "exclude_patterns",
    "crawl_query_parameters",
    "query_parameter_allowlist",
    "query_parameter_denylist",
    "crawl_fragments",
    "normalize_trailing_slashes",
    "excluded_extensions",

    # HTTP requests
    "user_agent",
    "http_timeout_seconds",
    "connect_timeout_seconds",
    "read_timeout_seconds",
    "write_timeout_seconds",
    "pool_timeout_seconds",
    "max_redirects",
    "max_response_bytes",
    "max_concurrent_requests",
    "max_concurrent_requests_per_host",
    "per_host_delay_seconds",
    "max_retries",
    "retry_backoff_seconds",
    "retry_max_backoff_seconds",
    "follow_redirects",
    "verify_tls",

    # Robots
    "robots_policy",
    "robots_timeout_seconds",
    "robots_cache_seconds",

    # Browser rendering
    "render_mode",
    "browser",
    "headless",
    "browser_concurrency",
    "browser_timeout_seconds",
    "navigation_wait_until",
    "viewport_width",
    "viewport_height",
    "device_scale_factor",
    "capture_console_errors",
    "capture_failed_requests",
    "capture_browser_resources",

    # Resource collection
    "collect_resources",
    "collect_images",
    "collect_stylesheets",
    "collect_javascript",
    "collect_fonts",
    "collect_media",
    "download_binary_resources",
    "max_resource_size_bytes",
    "check_resource_status",

    # Extraction
    "extract_source_html",
    "extract_rendered_dom",
    "extract_metadata",
    "extract_headings",
    "extract_content",
    "extract_links",
    "extract_images",
    "extract_structured_data",
    "extract_hreflang",
    "extract_forms",
    "extract_social_metadata",
    "extract_custom_fields",

    # SEO analysis
    "analyze_indexability",
    "analyze_canonicals",
    "analyze_duplicates",
    "analyze_internal_links",
    "analyze_content",
    "analyze_performance",
    "analyze_accessibility",
    "analyze_security",

    # Performance and accessibility
    "run_accessibility_audit",
    "run_tls_analysis",
    "performance_measurement_mode",
    "performance_mobile_profile",

    # Excel reporting
    "excel_enabled",
    "excel_max_rows_per_sheet",
    "excel_max_cell_characters",
    "excel_freeze_headers",
    "excel_enable_filters",
    "excel_enable_hyperlinks",
    "excel_enable_conditional_formatting",

    # HTML reporting
    "html_report_enabled",
    "html_report_open_after_generation",
    "html_data_page_size",

    # Diagnostics and recovery
    "save_diagnostics",
    "verbose_errors",
    "graceful_shutdown",
    "enable_checkpoints",
    "checkpoint_interval",
    "preserve_partial_results",
})


# ============================================================
# ROUTER
# ============================================================

router = APIRouter(
    prefix="/audits/{audit_id}/settings",
    tags=["Settings"],
)


# ============================================================
# REQUEST MODEL
# ============================================================

class SettingsUpdateRequest(BaseModel):
    """Request body for updating audit-specific settings."""

    model_config = ConfigDict(
        extra="forbid",
    )

    settings: dict[str, Any] = Field(
        min_length=1,
        description=(
            "Mapping of editable setting names to their new values."
        ),
    )


# ============================================================
# AUDIT IDENTIFIER VALIDATION
# ============================================================

def _validate_audit_id(audit_id: str) -> str:
    """Validate an audit identifier."""

    if not isinstance(audit_id, str):
        raise HTTPException(
            status_code=422,
            detail="audit_id must be a string.",
        )

    normalized = audit_id.strip()

    if (
        not normalized
        or len(normalized) > 128
        or not all(
            character.isalnum()
            or character in "._-"
            for character in normalized
        )
    ):
        raise HTTPException(
            status_code=422,
            detail="Invalid audit identifier.",
        )

    return normalized


# ============================================================
# APPLICATION ARCHIVE
# ============================================================

def _get_archive(request: Request) -> AuditArchive:
    """Return the application's audit archive."""

    archive = getattr(
        request.app.state,
        "archive",
        None,
    )

    if not isinstance(archive, AuditArchive):
        raise HTTPException(
            status_code=503,
            detail="The audit archive is unavailable.",
        )

    return archive


def _open_audit(
    archive: AuditArchive,
    audit_id: str,
):
    """Open and validate an existing audit."""

    try:

        return archive.open_audit(
            audit_id
        )

    except AuditNotFoundError as exc:

        raise HTTPException(
            status_code=404,
            detail=f"Audit '{audit_id}' was not found.",
        ) from exc

    except InvalidAuditError as exc:

        raise HTTPException(
            status_code=404,
            detail="The requested audit is invalid.",
        ) from exc

    except AuditArchiveError as exc:

        LOGGER.exception(
            "Unable to open audit %s.",
            audit_id,
        )

        raise HTTPException(
            status_code=500,
            detail="Unable to access the audit archive.",
        ) from exc


# ============================================================
# SETTINGS NORMALIZATION
# ============================================================

def _get_stored_settings(
    manifest: Mapping[str, Any],
) -> dict[str, Any]:
    """
    Retrieve editable settings from the audit manifest.

    Only explicitly editable settings are exposed through
    this API. Global application paths and identity fields
    are intentionally excluded.
    """

    stored = manifest.get(
        SETTINGS_MANIFEST_KEY,
        {},
    )

    if stored is None:
        return {}

    if not isinstance(stored, Mapping):
        raise HTTPException(
            status_code=500,
            detail="The stored audit configuration is invalid.",
        )

    return {
        key: value
        for key, value in stored.items()
        if key in EDITABLE_SETTINGS
    }


def _settings_to_json(
    settings: Settings,
) -> dict[str, Any]:
    """
    Convert validated settings into JSON-compatible values.

    Only editable audit settings are returned.
    """

    values = settings.model_dump(
        mode="json",
    )

    return {
        key: values[key]
        for key in sorted(EDITABLE_SETTINGS)
        if key in values
    }


def _effective_settings(
    manifest: Mapping[str, Any],
) -> tuple[Settings, dict[str, Any]]:
    """
    Build effective settings from application defaults
    and persisted audit-specific overrides.

    The original immutable Settings model is never modified.
    """

    try:

        defaults = Settings()

        stored = _get_stored_settings(
            manifest
        )

        values = defaults.model_dump(
            mode="python",
        )

        values.update(
            stored
        )

        validated = Settings.model_validate(
            values
        )

        return validated, stored

    except ValidationError as exc:

        LOGGER.exception(
            "Stored audit settings failed validation."
        )

        raise HTTPException(
            status_code=500,
            detail=(
                "Stored audit settings are invalid. "
                "The settings cannot be safely loaded."
            ),
        ) from exc

    except HTTPException:
        raise

    except Exception as exc:

        LOGGER.exception(
            "Unable to construct effective audit settings."
        )

        raise HTTPException(
            status_code=500,
            detail="Unable to load audit settings.",
        ) from exc


# ============================================================
# UPDATE VALIDATION
# ============================================================

def _validate_updates(
    updates: Mapping[str, Any],
) -> dict[str, Any]:
    """
    Validate requested setting names.

    Protected and unknown settings are rejected rather
    than silently ignored.
    """

    if not isinstance(updates, Mapping):
        raise HTTPException(
            status_code=422,
            detail="Settings must be supplied as an object.",
        )

    if not updates:
        raise HTTPException(
            status_code=422,
            detail="At least one setting must be supplied.",
        )

    invalid_names = sorted(
        key
        for key in updates
        if key not in EDITABLE_SETTINGS
    )

    if invalid_names:

        raise HTTPException(
            status_code=422,
            detail={
                "message": (
                    "One or more settings are unknown or protected."
                ),
                "invalid_settings": invalid_names,
                "editable_settings": sorted(
                    EDITABLE_SETTINGS
                ),
            },
        )

    return dict(updates)


def _format_validation_errors(
    exc: ValidationError,
) -> list[dict[str, Any]]:
    """Convert Pydantic validation errors into API-safe details."""

    return [
        {
            "field": ".".join(
                str(part)
                for part in error.get("loc", ())
            ),
            "message": error.get(
                "msg",
                "Invalid value.",
            ),
            "type": error.get(
                "type",
                "value_error",
            ),
        }
        for error in exc.errors()
    ]


# ============================================================
# READ SETTINGS
# ============================================================

@router.get(
    "",
    name="get_audit_settings",
    summary="Read effective audit settings",
)
def get_audit_settings(
    audit_id: str,
    request: Request,
) -> dict[str, Any]:
    """
    Return effective settings for one audit.

    Effective settings are the application defaults
    combined with the audit's persisted overrides.
    """

    normalized_id = _validate_audit_id(
        audit_id
    )

    archive = _get_archive(
        request
    )

    entry = _open_audit(
        archive,
        normalized_id,
    )

    settings, stored = _effective_settings(
        entry.manifest
    )

    return {
        "audit_id": normalized_id,
        "target": entry.target,
        "settings": _settings_to_json(
            settings
        ),
        "overrides": stored,
        "updated_at": entry.manifest.get(
            "updated_at"
        ),
        "archived": entry.is_archived,
    }


# ============================================================
# UPDATE SETTINGS
# ============================================================

@router.patch(
    "",
    name="update_audit_settings",
    summary="Update validated audit settings",
)
def update_audit_settings(
    audit_id: str,
    payload: SettingsUpdateRequest,
    request: Request,
) -> dict[str, Any]:
    """
    Validate and persist audit-specific settings.

    Settings are saved in the audit manifest.

    This operation:
    - Does not modify application defaults.
    - Does not modify the global .env file.
    - Does not modify audit identity.
    - Does not modify filesystem output paths.
    - Rejects archived audits.
    """

    normalized_id = _validate_audit_id(
        audit_id
    )

    updates = _validate_updates(
        payload.settings
    )

    archive = _get_archive(
        request
    )

    entry = _open_audit(
        archive,
        normalized_id,
    )

    if entry.is_archived:
        raise HTTPException(
            status_code=409,
            detail="Archived audits cannot be modified.",
        )

    current_settings, stored = _effective_settings(
        entry.manifest
    )

    current_values = current_settings.model_dump(
        mode="python",
    )

    current_values.update(
        updates
    )

    try:

        validated = Settings.model_validate(
            current_values
        )

    except ValidationError as exc:

        raise HTTPException(
            status_code=422,
            detail={
                "message": "Settings validation failed.",
                "errors": _format_validation_errors(
                    exc
                ),
            },
        ) from exc

    except Exception as exc:

        LOGGER.exception(
            "Unexpected settings validation failure."
        )

        raise HTTPException(
            status_code=422,
            detail="The supplied settings are invalid.",
        ) from exc

    validated_values = _settings_to_json(
        validated
    )

    # Preserve existing audit overrides while saving the
    # complete validated editable configuration.
    merged_overrides = {
        **stored,
        **validated_values,
    }

    try:

        updated_entry = archive.update_manifest(
            normalized_id,
            {
                SETTINGS_MANIFEST_KEY: merged_overrides,
            },
        )

    except InvalidAuditError as exc:

        raise HTTPException(
            status_code=422,
            detail="The audit settings could not be saved.",
        ) from exc

    except AuditNotFoundError as exc:

        raise HTTPException(
            status_code=404,
            detail="The requested audit was not found.",
        ) from exc

    except AuditArchiveError as exc:

        LOGGER.exception(
            "Unable to persist settings for audit %s.",
            normalized_id,
        )

        raise HTTPException(
            status_code=500,
            detail="Unable to persist audit settings.",
        ) from exc

    except OSError as exc:

        LOGGER.exception(
            "Unable to write audit settings for %s.",
            normalized_id,
        )

        raise HTTPException(
            status_code=500,
            detail="Unable to write audit settings.",
        ) from exc

    return {
        "message": "Audit settings updated successfully.",
        "audit_id": normalized_id,
        "target": updated_entry.target,
        "settings": validated_values,
        "overrides": merged_overrides,
        "updated_at": updated_entry.manifest.get(
            "updated_at"
        ),
    }


# ============================================================
# SETTINGS SCHEMA
# ============================================================

@router.get(
    "/schema",
    name="get_audit_settings_schema",
    summary="Get editable audit settings schema",
)
def get_audit_settings_schema(
    audit_id: str,
    request: Request,
) -> dict[str, Any]:
    """
    Return the editable settings schema.

    The schema is derived from the existing Pydantic
    Settings model so API consumers use the same
    validation constraints as the backend.
    """

    normalized_id = _validate_audit_id(
        audit_id
    )

    archive = _get_archive(
        request
    )

    entry = _open_audit(
        archive,
        normalized_id,
    )

    try:

        full_schema = Settings.model_json_schema()

        properties = full_schema.get(
            "properties",
            {},
        )

        editable_properties = {
            name: properties[name]
            for name in sorted(EDITABLE_SETTINGS)
            if name in properties
        }

        defaults = Settings().model_dump(
            mode="json",
        )

        return {
            "audit_id": normalized_id,
            "settings": {
                name: {
                    "schema": schema,
                    "default": defaults.get(name),
                }
                for name, schema in editable_properties.items()
            },
            "editable_setting_count": len(
                editable_properties
            ),
        }

    except Exception as exc:

        LOGGER.exception(
            "Unable to generate settings schema."
        )

        raise HTTPException(
            status_code=500,
            detail="Unable to generate the settings schema.",
        ) from exc


# ============================================================
# PUBLIC EXPORTS
# ============================================================

__all__ = [
    "router",
    "SettingsUpdateRequest",
    "EDITABLE_SETTINGS",
    "get_audit_settings",
    "update_audit_settings",
    "get_audit_settings_schema",
]
