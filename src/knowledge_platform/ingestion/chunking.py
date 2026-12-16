"""Cut sections into retrieval chunks.

Structural parent/child chunking (blueprint §9.4), levels from the domain config:
  child   one per `child_level` section (its whole subtree except tables), plus the own text
          of any higher section (e.g. an article's intro before its first paragraph), plus
          one per table (split by rows, header repeated).
          Child chunks are what retrieval searches.
  parent  one per `parent_level` section: its full text. Retrieval expands a child to it.
Text over the token budget is split on line boundaries. Each chunk starts with its section
path ('Chapter 3 > Article 3.1.2 ... > Paragraph 2') so it is understandable on its own.
"""

import hashlib
import math
import uuid
from collections import defaultdict
from uuid import UUID

from knowledge_platform.contracts import (
    TABLE_LEVEL,
    Chunk,
    ChunkRole,
    DomainConfig,
    Section,
    SectionRef,
)

PATH_SEPARATOR = " \u203a "  # single right-pointing angle quote


def approx_tokens(text: str) -> int:
    """Rough token count (~4 characters per token). Good enough for budgets; not billing."""
    return math.ceil(len(text) / 4)


def section_path(
    section: Section, by_id: dict[UUID, Section], config: DomainConfig
) -> list[SectionRef]:
    """References from the outermost ancestor down to `section`."""
    path: list[SectionRef] = []
    current: Section | None = section
    while current is not None:
        path.append(
            SectionRef(
                level=current.level,
                display_name=config.display_name(current.level),
                label=current.label,
                title=current.title,
            )
        )
        current = by_id.get(current.parent_id) if current.parent_id else None
    return path[::-1]


def chunk_sections(sections: list[Section], config: DomainConfig) -> list[Chunk]:
    return _Chunker(sections, config).run()


class _Chunker:
    def __init__(self, sections: list[Section], config: DomainConfig) -> None:
        self.sections = sections
        self.config = config
        self.by_id = {section.id: section for section in sections}
        self.children: dict[UUID | None, list[Section]] = defaultdict(list)
        for section in sections:  # already in document order
            self.children[section.parent_id].append(section)
        settings = config.chunking
        self.parent_level = settings.parent_level
        self.child_level = settings.child_level or config.hierarchy[-1].name
        self.child_depth = config.depth(self.child_level)
        self.chunks: list[Chunk] = []

    def run(self) -> list[Chunk]:
        for root in self.children[None]:
            self._visit(root, parent_chunk_id=None)
        return self.chunks

    def _visit(self, section: Section, parent_chunk_id: UUID | None) -> None:
        if section.level == self.parent_level:
            full_text = self._subtree_text(section, with_tables=True)
            if approx_tokens(full_text) <= self.config.chunking.max_parent_tokens:
                parent_chunk_id = self._add(section, ChunkRole.PARENT, full_text, None, 0)

        if section.level == TABLE_LEVEL:  # tables are always chunks of their own
            self._add_split(section, section.normalised_text, parent_chunk_id, keep_header=2)
            return
        if self._is_child_level(section):
            self._add_split(section, self._subtree_text(section), parent_chunk_id)
            self._visit_tables_only(section, parent_chunk_id)
            return
        if section.normalised_text:
            self._add_split(section, section.normalised_text, parent_chunk_id)
        for child in self.children[section.id]:
            self._visit(child, parent_chunk_id)

    def _visit_tables_only(self, section: Section, parent_chunk_id: UUID | None) -> None:
        for child in self.children[section.id]:
            if child.level == TABLE_LEVEL:
                self._visit(child, parent_chunk_id)
            else:
                self._visit_tables_only(child, parent_chunk_id)

    def _is_child_level(self, section: Section) -> bool:
        if section.level == self.child_level:
            return True
        # A level nested deeper than child_level is part of its child-level ancestor.
        return section.level in {lvl.name for lvl in self.config.hierarchy} and (
            self.config.depth(section.level) > self.child_depth
        )

    def _subtree_text(self, section: Section, with_tables: bool = False) -> str:
        parts = [section.normalised_text] if section.normalised_text else []
        for child in self.children[section.id]:
            if child.level == TABLE_LEVEL and not with_tables:
                continue
            heading = str(section_path(child, self.by_id, self.config)[-1])
            parts.append(f"{heading}\n{self._subtree_text(child, with_tables)}".strip())
        return "\n".join(parts)

    def _add_split(
        self, section: Section, text: str, parent_chunk_id: UUID | None, keep_header: int = 0
    ) -> None:
        budget = self.config.chunking.max_child_tokens
        for index, piece in enumerate(split_lines(text, budget, keep_header)):
            self._add(section, ChunkRole.CHILD, piece, parent_chunk_id, index)

    def _add(
        self,
        section: Section,
        role: ChunkRole,
        body: str,
        parent_chunk_id: UUID | None,
        index: int,
    ) -> UUID:
        refs = section_path(section, self.by_id, self.config)
        path = PATH_SEPARATOR.join(str(ref) for ref in refs)
        text = f"{path}\n{body}"
        chunk = Chunk(
            id=uuid.uuid5(section.id, f"{role}:{index}"),
            section_id=section.id,
            role=role,
            domain_id=self.config.id,
            document_version_id=section.document_version_id,
            parent_chunk_id=parent_chunk_id,
            text=text,
            page_start=section.page_start,
            page_end=section.page_end,
            token_count=approx_tokens(text),
            content_hash=hashlib.sha256(text.encode()).hexdigest(),
        )
        self.chunks.append(chunk)
        return chunk.id


def split_lines(text: str, max_tokens: int, keep_header: int = 0) -> list[str]:
    """Greedy split on line boundaries; the first `keep_header` lines (e.g. a table header)
    are repeated in every piece. A single line over budget is split on words."""
    lines = text.splitlines()
    header, body = lines[:keep_header], lines[keep_header:]
    budget = max(max_tokens - approx_tokens("\n".join(header)), 1)

    pieces: list[list[str]] = [[]]
    for line in _split_long_lines(body, budget):
        if pieces[-1] and approx_tokens("\n".join([*pieces[-1], line])) > budget:
            pieces.append([])
        pieces[-1].append(line)
    return ["\n".join([*header, *piece]) for piece in pieces if piece] or ["\n".join(header)]


def _split_long_lines(lines: list[str], budget: int) -> list[str]:
    result: list[str] = []
    for line in lines:
        words, current = line.split(" "), ""
        for word in words:
            candidate = f"{current} {word}" if current else word
            if current and approx_tokens(candidate) > budget:
                result.append(current)
                candidate = word
            current = candidate
        result.append(current)
    return result


def window_chunks(text: str, size: int, overlap: int) -> list[str]:
    """Baseline only (Phase 3/4 experiments): fixed windows of `size` words, `overlap` shared."""
    if not 0 <= overlap < size:
        raise ValueError("need 0 <= overlap < size")
    words = text.split()
    step = size - overlap
    return [" ".join(words[i : i + size]) for i in range(0, max(len(words) - overlap, 1), step)]
