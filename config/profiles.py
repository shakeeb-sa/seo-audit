
"""
SEO Auditor audit configuration profiles.

Profiles provide validated presets for common audit workloads.
They only override operational crawl/rendering limits; extraction and
analysis checks remain enabled unless explicitly changed by the caller.

Use apply_profile(settings, "simple") or apply_profile(settings, "advanced")
to create a new immutable Settings instance. The supplied Settings object
is never modified.
"""

from __future__ import annotations

from dataclasses import dataclass
from types import MappingProxyType
from typing import TYPE_CHECKING, Any, Mapping


if TYPE_CHECKING:
    from config.settings import Settings


@dataclass(frozen=True, slots=True)
class AuditProfile:
    """A named, immutable set of validated Settings overrides."""

    name: str
    label: str
    description: str
    overrides: Mapping[str, Any]

    def __post_init__(self) -> None:
        """Prevent callers from mutating a profile's override mapping."""
        object.__setattr__(
            self,
            "overrides",
            MappingProxyType(dict(self.overrides)),
        )


# The simple profile is intended for smaller sites and quick baseline audits.
# It retains the normal SEO extraction and analysis checks while limiting
# crawl size and avoiding optional JavaScript rendering.
SIMPLE_PROFILE = AuditProfile(
    name="simple",
    label="Simple",
    description=(
        "A lighter audit for smaller websites. Uses the standard HTML "
        "fetcher, keeps SEO extraction and analysis enabled, and applies "
        "conservative crawl limits."
    ),
    overrides={
        "max_urls": 1_000,
        "max_depth": 5,
        "max_sitemap_urls": 10_000,
        "max_concurrent_requests": 2,
        "max_concurrent_requests_per_host": 1,
        "render_mode": "off",
        "browser_concurrency": 1,
        "performance_mobile_profile": False,
    },
)


# The advanced profile is intended for larger or JavaScript-heavy sites.
# Robots policy remains "respect"; advanced does not mean bypassing site
# crawl directives. Per-host concurrency remains conservative.
ADVANCED_PROFILE = AuditProfile(
    name="advanced",
    label="Advanced",
    description=(
        "A more comprehensive audit for larger or JavaScript-heavy websites. "
        "Raises crawl limits, enables JavaScript rendering and the mobile "
        "lab profile, while continuing to respect robots.txt."
    ),
    overrides={
        "max_urls": 50_000,
        "max_depth": 20,
        "max_sitemap_urls": 200_000,
        "max_concurrent_requests": 8,
        "max_concurrent_requests_per_host": 1,
        "per_host_delay_seconds": 1.0,
        "render_mode": "javascript",
        "browser_concurrency": 3,
        "browser_timeout_seconds": 60.0,
        "max_response_bytes": 104_857_600,
        "performance_mobile_profile": True,
    },
)


PROFILES: Mapping[str, AuditProfile] = MappingProxyType(
    {
        SIMPLE_PROFILE.name: SIMPLE_PROFILE,
        ADVANCED_PROFILE.name: ADVANCED_PROFILE,
    }
)

# "default" and "standard" are accepted as friendly aliases for "simple".
_PROFILE_ALIASES: Mapping[str, str] = MappingProxyType(
    {
        "default": "simple",
        "standard": "simple",
    }
)

DEFAULT_PROFILE_NAME = "simple"


def list_profiles() -> tuple[AuditProfile, ...]:
    """Return the available audit profiles in display order."""
    return tuple(PROFILES.values())


def get_profile(
    name: str | AuditProfile = DEFAULT_PROFILE_NAME,
) -> AuditProfile:
    """
    Return a profile by name.

    Accepted names are "simple", "advanced", "default" and "standard".
    Names are matched case-insensitively.
    """
    if isinstance(name, AuditProfile):
        return name

    if not isinstance(name, str) or not name.strip():
        raise ValueError(
            "Profile name must be 'simple' or 'advanced'."
        )

    normalized_name = name.strip().casefold()
    normalized_name = _PROFILE_ALIASES.get(
        normalized_name,
        normalized_name,
    )

    try:
        return PROFILES[normalized_name]
    except KeyError as exc:
        available = ", ".join(PROFILES)
        raise ValueError(
            f"Unknown audit profile {name!r}. "
            f"Available profiles: {available}."
        ) from exc


def get_profile_overrides(
    profile: str | AuditProfile = DEFAULT_PROFILE_NAME,
) -> dict[str, Any]:
    """Return a mutable copy of a profile's Settings overrides."""
    selected = get_profile(profile)
    return dict(selected.overrides)


def apply_profile(
    settings: Settings,
    profile: str | AuditProfile = DEFAULT_PROFILE_NAME,
) -> Settings:
    """
    Apply a profile to an existing Settings instance.

    Returns a new validated Settings object through Settings.with_overrides().
    Existing settings not named by the profile are preserved.
    """
    if not callable(getattr(settings, "with_overrides", None)):
        raise TypeError(
            "settings must be a config.settings.Settings instance "
            "or provide a compatible with_overrides() method."
        )

    selected = get_profile(profile)
    return settings.with_overrides(selected.overrides)


__all__ = [
    "ADVANCED_PROFILE",
    "AuditProfile",
    "DEFAULT_PROFILE_NAME",
    "PROFILES",
    "SIMPLE_PROFILE",
    "apply_profile",
    "get_profile",
    "get_profile_overrides",
    "list_profiles",
]
