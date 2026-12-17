"""programmatic-seo-audit: catch the SEO issues that quietly kill indexing
on programmatic and tool sites."""

from .audit import AuditReport, Finding, PageResult, audit_dir, audit_html, audit_sitemap, audit_url

__version__ = "0.1.0"

__all__ = [
    "AuditReport",
    "Finding",
    "PageResult",
    "audit_dir",
    "audit_html",
    "audit_sitemap",
    "audit_url",
    "__version__",
]
