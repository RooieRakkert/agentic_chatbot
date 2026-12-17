"""Turn parsed pages into clean lines, and section lines into readable text.

Two rules keep this safe for legal and numeric text:
  * characters are only ever *replaced by their plain equivalent* (ligatures, odd spaces),
    never dropped, so numbers, percentages, dates and qualifiers survive unchanged;
  * de-hyphenation joins a line ending in '-' to the next one but keeps the hyphen
    ('self-' + 'employed' -> 'self-employed'), because most Dutch line-end hyphens are real.
"""

import re
from collections.abc import Iterator
from dataclasses import dataclass

from knowledge_platform.contracts import NormalisationConfig, ParsedDocument, SourceSpec

# Typographic characters -> plain text. Deliberately not full NFKC, which would also
# rewrite e.g. superscripts ('m²' -> 'm2') and fractions.
CHARACTER_MAP = str.maketrans(
    {
        0xFB00: "ff",  # ligatures
        0xFB01: "fi",
        0xFB02: "fl",
        0xFB03: "ffi",
        0xFB04: "ffl",
        0xFB05: "st",
        0xFB06: "st",
        0x00A0: " ",  # no-break space
        0x2009: " ",  # thin space
        0x202F: " ",  # narrow no-break space
        0x2011: "-",  # non-breaking hyphen
        0x00AD: None,  # soft hyphen: invisible by definition
        0x200B: None,  # zero-width space
    }
)

# A bullet or enumerator: '\u2022', '-', '1.', '2)', 'a.', 'iv.' ...
LIST_MARKER = r"(?:[\u2022\u25aa\u25e6\u2023\u2013-]|\d{1,2}[.)]|[a-z][.)]|[ivx]{1,4}[.)])"
MARKER_ONLY = re.compile(rf"^{LIST_MARKER}$")
STARTS_WITH_MARKER = re.compile(rf"^{LIST_MARKER}\s")
ENDS_SENTENCE_OR_CLAUSE = re.compile(r"[.:;!?]$")


@dataclass(frozen=True)
class Block:
    """One cleaned line, or one whole table, with the page it came from."""

    page: int
    text: str
    is_table: bool = False
    is_note: bool = False  # a margin note (see ParsedElement)


def clean_line(line: str) -> str:
    return " ".join(line.translate(CHARACTER_MAP).split())


def prepare_blocks(
    parsed: ParsedDocument, source: SourceSpec, rules: NormalisationConfig
) -> list[Block]:
    """Cleaned lines and tables in reading order, without skipped pages and dropped lines."""
    drop = [re.compile(pattern) for pattern in rules.drop_line_patterns]
    blocks: list[Block] = []
    for page in parsed.pages:
        if source.is_skipped(page.number):
            continue
        for element in page.elements:
            if element.kind == "table":
                blocks.append(Block(page.number, element.text, is_table=True))
                continue
            if element.kind == "note":
                cleaned = clean_line(element.text)
                if cleaned and not any(pattern.search(cleaned) for pattern in drop):
                    blocks.append(Block(page.number, cleaned, is_note=True))
                continue
            for line in _dehyphenate(element.text.splitlines()):
                cleaned = clean_line(line)
                if cleaned and not any(pattern.search(cleaned) for pattern in drop):
                    blocks.append(Block(page.number, cleaned))
    return blocks


def _dehyphenate(lines: list[str]) -> Iterator[str]:
    """Join 'word-' + 'lowercase...' lines, keeping the hyphen. 'word- ' (space) means a
    suspended compound ('arbeids- en rusttijden') and stays a separate word."""
    pending = ""
    for line in lines:
        if pending and line.strip()[:1].islower():
            line = pending + line.lstrip()
        elif pending:
            yield pending
        pending = ""
        if line.endswith("-") and line[-2:-1].isalpha():
            pending = line
        else:
            yield line
    if pending:
        yield pending


def normalise_text(lines: list[str]) -> str:
    """Reflow layout lines into paragraphs; list items and sentences keep their own line."""
    merged: list[str] = []
    for line in lines:
        if merged and MARKER_ONLY.match(merged[-1]):
            merged[-1] = f"{merged[-1]} {line}"  # '1.' + 'The member ...'
        else:
            merged.append(line)

    text = ""
    for line in merged:
        if not text:
            text = line
        elif ENDS_SENTENCE_OR_CLAUSE.search(text) or STARTS_WITH_MARKER.match(line):
            text += "\n" + line
        else:
            text += " " + line
    return text
