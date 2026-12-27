
"""
SEO Auditor - Integrations Package.

Contains optional integrations with external services.

Planned modules:
    analytics.py
        Google Analytics integration.

    google_auth.py
        Google authentication and authorization helpers.

    search_console.py
        Google Search Console integration.

Package design:
    - Integrations are optional.
    - Importing this package performs no authentication.
    - Importing this package makes no network requests.
    - No credentials or tokens are loaded automatically.
    - External data access must be explicitly initiated.
    - The core SEO auditing functionality must work without
      any external integration being configured.

Import integration modules explicitly when required, for example:

    from integrations import analytics
    from integrations import google_auth
    from integrations import search_console
"""

# Intentionally do not import optional integration modules here.
# This keeps package initialization side-effect free and prevents
# missing optional dependencies from breaking the core application.

__all__: tuple[str, ...] = ()
