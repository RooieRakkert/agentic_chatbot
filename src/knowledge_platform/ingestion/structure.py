"""Build the section tree from cleaned lines, driven only by the domain's hierarchy config.

A line matching a level's `heading_pattern` opens a section of that level; it closes every
open section at the same or a deeper depth. Other lines belong to the innermost open
section. Tables become their own sections under it. Text before the first heading goes to
a `preamble` section, so every kept page is accounted for.

Section IDs are deterministic (UUIDv5 of the version ID and the section's path, e.g.
`chapter:3/article:3.1.2/paragraph:2`), so re-ingesting gives the same IDs and evaluation
datasets can point at them.
"""

import re
import uuid
from dataclasses import dataclass, field
from uuid import UUID

from knowledge_platform.contracts import PREAMBLE_LEVEL, TABLE_LEVEL, DomainConfig, Section
from knowledge_platform.ingestion.normalisation import Block, normalise_text


@dataclass
class _Node:
    level: str
    label: str | None
    title: str | None
    depth: int
    parent: "_Node | None"
    key: str = ""
    lines: list[str] = field(default_factory=list)
    pages: list[int] = field(default_factory=list)
    children: list["_Node"] = field(default_factory=list)


@dataclass(frozen=True)
class _Heading:
    level: str
    label: str
    title: str | None
    depth: int
    title_on_next_line: bool
    title_in_margin: bool


class _HeadingMatcher:
    def __init__(self, config: DomainConfig, overrides: dict[str, str | None]) -> None:
        self._levels = [
            (level, re.compile(pattern), config.depth(level.name))
            for level in config.hierarchy
            if (pattern := overrides.get(level.name, level.heading_pattern)) is not None
        ]

    def match(self, line: str) -> _Heading | None:
        for level, pattern, depth in self._levels:
            found = pattern.match(line)
            if found:
                title = (found.groupdict().get("title") or "").strip() or None
                return _Heading(
                    level.name,
                    found["label"].strip(),
                    title,
                    depth,
                    level.title_on_next_line,
                    level.title_in_margin,
                )
        return None


def extract_sections(
    blocks: list[Block],
    config: DomainConfig,
    version_id: UUID,
    heading_patterns: dict[str, str | None] | None = None,
) -> list[Section]:
    """Section tree as a flat list in document order (parents before their children).
    `heading_patterns` replaces levels' patterns for one source (SourceSpec)."""
    matcher = _HeadingMatcher(config, heading_patterns or {})
    has_notes = any(block.is_note for block in blocks)
    roots: list[_Node] = []
    stack: list[_Node] = []
    table_count = 0

    def attach(node: _Node) -> None:
        (node.parent.children if node.parent else roots).append(node)

    index = 0
    while index < len(blocks):
        block = blocks[index]
        index += 1
        parent = stack[-1] if stack else None

        if block.is_table:
            table_count += 1
            depth = parent.depth + 1 if parent else 0
            table = _Node(TABLE_LEVEL, str(table_count), None, depth, parent)
            table.lines, table.pages = [block.text], [block.page]
            attach(table)
            continue

        heading = matcher.match(block.text)
        if heading is None:
            if parent is None:  # text before the first heading
                parent = _Node(PREAMBLE_LEVEL, None, None, 0, None)
                attach(parent)
                stack.append(parent)
            parent.lines.append(block.text)
            parent.pages.append(block.page)
            continue

        while stack and stack[-1].depth >= heading.depth:
            stack.pop()
        title = heading.title
        pages = [block.page]
        if title is None and heading.title_on_next_line and index < len(blocks):
            following = blocks[index]
            in_margin = heading.title_in_margin and has_notes
            is_title = not following.is_table and matcher.match(following.text) is None
            if is_title and (following.is_note or not in_margin):
                title, index = following.text, index + 1
                pages.append(following.page)
                # A wrapped title continues on lines that start in lowercase.
                while not in_margin and index < len(blocks) and _continues_title(blocks[index]):
                    title, index = f"{title} {blocks[index].text}", index + 1
        node = _Node(
            heading.level, heading.label, title, heading.depth, stack[-1] if stack else None
        )
        node.pages = pages
        attach(node)
        stack.append(node)

    return _to_sections(roots, version_id)


def _continues_title(block: Block) -> bool:
    return not block.is_table and block.text[:1].islower()


def _to_sections(roots: list[_Node], version_id: UUID) -> list[Section]:
    sections: list[Section] = []
    used_keys: set[str] = set()

    def visit(node: _Node, parent_id: UUID | None) -> None:
        step = f"{node.level}:{node.label or ''}"
        key = f"{node.parent.key}/{step}" if node.parent else step
        node.key, n = key, 1
        while node.key in used_keys:  # same label twice (the QA report flags it)
            n += 1
            node.key = f"{key}~{n}"
        used_keys.add(node.key)

        section_id = uuid.uuid5(version_id, node.key)
        page_start, page_end = _page_range(node)
        is_table = node.level == TABLE_LEVEL
        sections.append(
            Section(
                id=section_id,
                document_version_id=version_id,
                parent_id=parent_id,
                level=node.level,
                label=node.label,
                title=node.title,
                position=len(sections),
                page_start=page_start,
                page_end=page_end,
                raw_text="\n".join(node.lines),
                normalised_text=node.lines[0] if is_table else normalise_text(node.lines),
            )
        )
        for child in node.children:
            visit(child, section_id)

    for root in roots:
        visit(root, None)
    return sections


def _page_range(node: _Node) -> tuple[int, int]:
    """First and last page of the node and everything under it."""
    ranges = [(min(node.pages), max(node.pages))] + [_page_range(c) for c in node.children]
    return min(r[0] for r in ranges), max(r[1] for r in ranges)
