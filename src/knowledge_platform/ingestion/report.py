"""Ingestion QA report: is every page accounted for, and does the structure look right?"""

import itertools
import re
from collections import Counter, defaultdict
from collections.abc import Callable
from typing import Literal
from uuid import UUID

from knowledge_platform.contracts import (
    TABLE_LEVEL,
    Chunk,
    DomainConfig,
    IngestionReport,
    ParsedDocument,
    Section,
    SourceSpec,
)
from knowledge_platform.ingestion.chunking import PATH_SEPARATOR, section_path
from knowledge_platform.ingestion.normalisation import Block

# A kept page with fewer characters than this is reported as (almost) empty.
LOW_TEXT_CHARS = 20
TRAILING_NUMBER = re.compile(r"(\d+)[a-z]?$")


def build_report(
    *,
    config: DomainConfig,
    source: SourceSpec,
    sha256: str,
    parsed: ParsedDocument,
    blocks: list[Block],
    sections: list[Section],
    chunks: list[Chunk],
    status: Literal["ingested", "unchanged"] = "ingested",
) -> IngestionReport:
    by_id = {section.id: section for section in sections}

    def where(section: Section) -> str:
        return PATH_SEPARATOR.join(str(ref) for ref in section_path(section, by_id, config))

    kept = [page for page in parsed.pages if not source.is_skipped(page.number)]
    covered = {block.page for block in blocks}
    siblings: dict[tuple[UUID | None, str], list[Section]] = defaultdict(list)
    has_children = {section.parent_id for section in sections}
    for section in sections:
        siblings[(section.parent_id, section.level)].append(section)

    duplicates, gaps = [], []
    for (parent_id, level), group in siblings.items():
        under = where(by_id[parent_id]) if parent_id else "(top level)"
        labels = [s.label for s in group if s.label is not None]
        for label, count in Counter(labels).items():
            if count > 1:
                duplicates.append(f"{under}: {config.display_name(level)} {label} ({count}x)")
        gaps.extend(_numbering_gaps(group, where))

    return IngestionReport(
        domain_id=config.id,
        source_id=source.id,
        version_label=source.version_label,
        sha256=sha256,
        parser=f"{parsed.parser_name} {parsed.parser_version}",
        status=status,
        page_count=len(parsed.pages),
        skipped_pages=[p.number for p in parsed.pages if source.is_skipped(p.number)],
        # Every block belongs to a section, so a page with blocks is covered.
        empty_pages=[p.number for p in kept if p.number not in covered],
        low_text_pages=[p.number for p in kept if p.char_count < LOW_TEXT_CHARS],
        sections_per_level=dict(Counter(section.level for section in sections)),
        chunks_per_role=dict(Counter(str(chunk.role) for chunk in chunks)),
        duplicate_labels=duplicates,
        numbering_gaps=gaps,
        empty_sections=[
            where(s)
            for s in sections
            if not s.normalised_text and s.id not in has_children and s.level != TABLE_LEVEL
        ],
        table_count=sum(1 for section in sections if section.level == TABLE_LEVEL),
    )


def _numbering_gaps(group: list[Section], where: Callable[[Section], str]) -> list[str]:
    """Siblings numbered 1, 2, 4 -> one gap. Labels with letters ('2a') may repeat a number."""
    gaps = []
    numbers = [
        (section, int(found.group(1)))
        for section in group
        if section.label and (found := TRAILING_NUMBER.search(section.label))
    ]
    for (_, previous), (section, current) in itertools.pairwise(numbers):
        if current not in (previous, previous + 1):
            gaps.append(f"{where(section)}: follows {previous}")
    return gaps


def render_markdown(report: IngestionReport) -> str:
    def listing(items: list[str] | list[int]) -> str:
        if not items:
            return "none"
        return "\n" + "\n".join(f"- {item}" for item in items)

    def counts(values: dict[str, int]) -> str:
        return ", ".join(f"{name}: {count}" for name, count in sorted(values.items()))

    covered = report.page_count - len(report.skipped_pages) - len(report.empty_pages)
    return f"""# Ingestion QA report: {report.domain_id} / {report.source_id}

| | |
|---|---|
| Version | {report.version_label} |
| SHA-256 | `{report.sha256}` |
| Parser | {report.parser} |
| Status | {report.status} |
| Pages | {report.page_count}: {covered} covered by sections, {len(report.skipped_pages)} skipped \
by config, {len(report.empty_pages)} empty after cleanup |
| Sections | {counts(report.sections_per_level)} |
| Chunks | {counts(report.chunks_per_role)} |
| Tables | {report.table_count} |

## Pages
- Skipped by config: {_ranges(report.skipped_pages)}
- Empty after cleanup (blank, or only running headers): {_ranges(report.empty_pages)}
- **Almost no extractable text** (scans needing OCR?): {_ranges(report.low_text_pages)}

## Duplicate labels under one parent
{listing(report.duplicate_labels)}

## Numbering gaps
{listing(report.numbering_gaps)}

## Empty sections (heading without text)
{listing(report.empty_sections)}
"""


def _ranges(pages: list[int]) -> str:
    """[1, 2, 3, 7] -> '1-3, 7'."""
    runs: list[list[int]] = []
    for page in pages:
        if runs and page == runs[-1][-1] + 1:
            runs[-1].append(page)
        else:
            runs.append([page])
    return ", ".join(f"{r[0]}-{r[-1]}" if len(r) > 1 else str(r[0]) for r in runs) or "none"
