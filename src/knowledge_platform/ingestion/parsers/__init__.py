"""Document parser plugins. A domain picks one by name in domain.yaml (`parser: pdf`)."""

from knowledge_platform.contracts import DocumentParser
from knowledge_platform.domains.plugins import Registry
from knowledge_platform.ingestion.parsers.pdf import PdfParser
from knowledge_platform.ingestion.parsers.text import TextParser

parsers: Registry[DocumentParser] = Registry("parser")
parsers.register("pdf", PdfParser)
parsers.register("text", TextParser)

__all__ = ["parsers"]
