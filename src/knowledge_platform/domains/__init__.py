"""Domain-pack loading and the plugin registry. Contains no domain content itself."""

from knowledge_platform.domains.loader import (
    DomainPackError,
    discover_domain_dirs,
    load_domain,
)

__all__ = ["DomainPackError", "discover_domain_dirs", "load_domain"]
