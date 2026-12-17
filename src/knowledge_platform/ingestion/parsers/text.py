"""Plain UTF-8 text parser. Markdown pipe tables become table elements."""

import itertools
import re

from knowledge_platform.contracts import (
    InvalidSourceError,
    PageLayout,
    ParsedDocument,
    ParsedElement,
    ParsedPage,
)
from knowledge_platform.ingestion.parsers.tables import table_to_markdown

SEPARATOR_ROW = re.compile(r"^\|[\s:|-]+\|$")


class TextParser:
    """The whole file is one page."""

    name = "text"
    version = "1"

    def parse(self, data: bytes, layout: PageLayout | None = None) -> ParsedDocument:
        try:
            text = data.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise InvalidSourceError(f"not UTF-8 text: {exc}") from exc
        if "\x00" in text:
            raise InvalidSourceError("not a text file (contains NUL bytes)")
        page = ParsedPage(number=1, elements=list(_elements(text.splitlines())))
        return ParsedDocument(pages=[page], parser_name=self.name, parser_version=self.version)


def _elements(lines: list[str]) -> list[ParsedElement]:
    """Split lines into runs of table lines (starting with '|') and runs of other lines."""
    elements = []
    for is_table, group in itertools.groupby(lines, key=lambda line: line.strip().startswith("|")):
        run = list(group)
        if is_table:
            elements.append(_table(run))
        elif "".join(run).strip():
            elements.append(ParsedElement(kind="text", text="\n".join(run)))
    return elements


def _table(lines: list[str]) -> ParsedElement:
    rows = [
        [cell.strip() for cell in line.strip().strip("|").split("|")]
        for line in lines
        if not SEPARATOR_ROW.match(line.strip())
    ]
    return ParsedElement(kind="table", text=table_to_markdown(rows), rows=rows)
