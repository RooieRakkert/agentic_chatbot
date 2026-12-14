"""A tiny name -> factory registry for plugins (PLAN rule R4).

Core code registers generic implementations; domain.yaml picks them by name:

    parsers: Registry[DocumentParser] = Registry("parser")
    parsers.register("pymupdf", PyMuPdfParser)

    parser = parsers.create(domain.parser)

One registry per extension point is created next to its implementations, in the
phase that adds the first implementation (YAGNI: none exist in Phase 0).
"""

from collections.abc import Callable


class UnknownPluginError(LookupError):
    pass


class Registry[T]:
    def __init__(self, kind: str) -> None:
        self.kind = kind
        self._factories: dict[str, Callable[[], T]] = {}

    def register(self, name: str, factory: Callable[[], T]) -> None:
        """Register a class or zero-argument factory under `name`."""
        if name in self._factories:
            raise ValueError(f"{self.kind} '{name}' is already registered")
        self._factories[name] = factory

    def create(self, name: str) -> T:
        try:
            factory = self._factories[name]
        except KeyError:
            known = ", ".join(self.names()) or "none"
            raise UnknownPluginError(
                f"unknown {self.kind} '{name}' (registered: {known})"
            ) from None
        return factory()

    def names(self) -> list[str]:
        return sorted(self._factories)
