
"""
SEO Auditor storage repositories.

Central package exports for SQLite-backed repositories.

Repositories are responsible for persistence and retrieval
of canonical audit records.
"""

from storage.repositories.audits import AuditRepository
from storage.repositories.pages import PageRepository
from storage.repositories.links import LinkRepository
from storage.repositories.resources import ResourceRepository


__all__ = [
    "AuditRepository",
    "PageRepository",
    "LinkRepository",
    "ResourceRepository",
]
