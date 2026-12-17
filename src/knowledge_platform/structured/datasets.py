"""Datasets of a domain pack (`structured/<dataset>.yaml`): extract from tables, cross-check,
load into `structured_provisions` (P7.A).

The flow is human-reviewed by design:
1. `kp structured extract` fills a dataset's rows from the table sections named in its
   `extract` block, with cell-level provenance, and checks every key/value pair against the
   original PDF text read independently of the table parser. The file stays `draft`.
2. A reviewer checks the file and sets `review_status: approved` and `reviewed_by`.
3. `kp structured load` writes all datasets to the database; only approved rows are ever used.
"""

import re
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any
from uuid import UUID

import yaml
from pydantic import ValidationError
from sqlalchemy import delete, select
from sqlalchemy.orm import Session, sessionmaker

from knowledge_platform.contracts import BlobStore, DomainConfig
from knowledge_platform.contracts.evaluation import parse_reference
from knowledge_platform.contracts.structured import Dataset, ProvisionRow, TableExtract
from knowledge_platform.db import models

STRUCTURED_DIR = "structured"
NBSP = "\N{NO-BREAK SPACE}"
NUMBER = re.compile(r"^-?\d{1,3}(?:[.\s]\d{3})*(?:,\d+)?$|^-?\d+(?:[.,]\d+)?$")


class DatasetError(ValueError):
    pass


# --- Files -----------------------------------------------------------------------------------


def load_datasets(domain_dir: Path) -> dict[str, Dataset]:
    found = {}
    for path in sorted((domain_dir / STRUCTURED_DIR).glob("*.yaml")):
        try:
            dataset = Dataset.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))
        except (ValidationError, yaml.YAMLError) as exc:
            raise DatasetError(f"{path}: {exc}") from None
        if dataset.dataset != path.stem:
            raise DatasetError(f"{path}: dataset '{dataset.dataset}' must match the file name")
        found[dataset.dataset] = dataset
    return found


def save_dataset(domain_dir: Path, dataset: Dataset) -> Path:
    path = domain_dir / STRUCTURED_DIR / f"{dataset.dataset}.yaml"
    data = dataset.model_dump(mode="json", exclude_none=True)
    for row in data["rows"]:  # numbers as numbers, not strings
        if isinstance(row["value"], str) and _number(row["value"]) is not None:
            row["value"] = float(row["value"]) if "." in row["value"] else int(row["value"])
    header = (
        "# Structured dataset (blueprint §12.3). Rows are used only after review: set\n"
        "# review_status: approved and reviewed_by. `kp structured extract` rewrites `rows`.\n"
    )
    path.write_text(header + yaml.safe_dump(data, sort_keys=False, allow_unicode=True), "utf-8")
    return path


# --- Extraction ------------------------------------------------------------------------------


@dataclass
class ExtractReport:
    rows: int = 0
    confirmed: int = 0  # key and value found next to each other in the original page text
    problems: list[str] = field(default_factory=list)


@dataclass
class _Section:
    id: UUID
    page: int | None
    text: str
    blob_key: str


def extract(
    dataset: Dataset, domain: DomainConfig, sessions: sessionmaker[Session], blobs: BlobStore
) -> tuple[Dataset, ExtractReport]:
    report = ExtractReport()
    rows: list[ProvisionRow] = []
    for spec in dataset.extract:
        section = _table_section(sessions, domain, spec)
        header, body = _markdown_table(section.text)
        words = _page_words(blobs, section)
        for line_no, cells in enumerate(body, start=1):
            for key_col, value_col in spec.key_value_columns:
                if max(key_col, value_col) >= len(cells):
                    continue
                key, raw = cells[key_col].strip(), cells[value_col].strip()
                if not key and not raw:
                    continue
                value = _number(raw)
                if not key or value is None:
                    report.problems.append(f"{spec.table} row {line_no}: '{key}' / '{raw}'")
                    continue
                column = header[value_col] if value_col < len(header) else str(value_col)
                rows.append(
                    ProvisionRow(
                        key=key,
                        value=value,
                        effective_from=spec.effective_from,
                        effective_until=spec.effective_until,
                        source=spec.table,
                        source_ref=f"p. {section.page}, {spec.table}, row {line_no}, "
                        f"column {value_col + 1} '{column}'",
                        extraction_method="table_parser",
                    )
                )
                if words is not None and _adjacent(words, key, raw):
                    report.confirmed += 1
                elif words is not None:
                    report.problems.append(f"{spec.table}: {key} = {raw} not found in page text")
    report.rows = len(rows)
    keys = [(r.key, r.effective_from) for r in rows]
    duplicates = sorted({str(k) for k in keys if keys.count(k) > 1})
    if duplicates:
        report.problems.append(f"duplicate keys: {', '.join(duplicates[:5])}")
    updated = dataset.model_copy(
        update={"rows": rows, "review_status": "draft", "reviewed_by": None}
    )
    return updated, report


def _table_section(
    sessions: sessionmaker[Session], domain: DomainConfig, spec: TableExtract
) -> _Section:
    matches = _sections(sessions, domain.id, spec.table, spec.effective_from)
    if len(matches) != 1:
        raise DatasetError(f"{spec.table}: {len(matches)} matching sections (need exactly one)")
    return matches[0]


def _sections(
    sessions: sessionmaker[Session], domain_id: str, reference: str, on: date | None
) -> list[_Section]:
    """Sections whose path contains `reference` (in order), in versions valid on `on`."""
    wanted = [(level, label.lower()) for level, label in parse_reference(reference)]
    with sessions() as session:
        query = (
            select(models.Section, models.DocumentVersion.blob_key)
            .join(models.DocumentVersion)
            .join(models.Document)
            .where(models.Document.domain_id == domain_id)
        )
        if on is not None:
            query = query.where(
                models.DocumentVersion.valid_from <= on,
                (models.DocumentVersion.valid_until.is_(None))
                | (models.DocumentVersion.valid_until >= on),
            )
        rows = session.execute(query).all()
    by_id = {section.id: section for section, _ in rows}
    found = []
    for section, blob_key in rows:
        path = []
        node: Any = section
        while node is not None:
            path.append((node.level, (node.label or "").lower()))
            node = by_id.get(node.parent_id)
        path.reverse()
        if path[-1] == wanted[-1] and _in_order(path, wanted):
            found.append(
                _Section(section.id, section.page_start, section.normalised_text, blob_key)
            )
    return found


def _in_order(path: list[tuple[str, str]], wanted: list[tuple[str, str]]) -> bool:
    position = 0
    for step in path:
        if position < len(wanted) and step == wanted[position]:
            position += 1
    return position == len(wanted)


def _markdown_table(text: str) -> tuple[list[str], list[list[str]]]:
    lines = [line.strip() for line in text.splitlines() if line.strip().startswith("|")]
    if len(lines) < 2:
        raise DatasetError("the section is not a table")
    cells = [[c.strip() for c in line.strip("|").split("|")] for line in lines]
    return cells[0], [row for row in cells[2:] if row]


def _number(text: str) -> Decimal | None:
    """'2478', '€ 4.362', '14,40', '2.253,60' -> Decimal; anything else -> None."""
    cleaned = text.replace("€", "").replace(NBSP, " ").strip()
    if not NUMBER.match(cleaned):
        return None
    if "," in cleaned:
        cleaned = cleaned.replace(".", "").replace(" ", "").replace(",", ".")
    elif re.search(r"[.\s]\d{3}$", cleaned) and cleaned.count(".") + cleaned.count(" ") >= 1:
        cleaned = cleaned.replace(".", "").replace(" ", "")
    try:
        return Decimal(cleaned)
    except InvalidOperation:
        return None


def _page_words(blobs: BlobStore, section: _Section) -> list[str] | None:
    """The page's text as words, read without the table parser; None when not a PDF."""
    if section.page is None:
        return None
    data = blobs.get(section.blob_key)
    if not data.startswith(b"%PDF"):
        return None
    import pymupdf

    document = pymupdf.open(stream=data, filetype="pdf")  # type: ignore[no-untyped-call]
    text: str = document[section.page - 1].get_text()  # type: ignore[no-untyped-call]
    document.close()  # type: ignore[no-untyped-call]
    return text.split()


def _adjacent(words: list[str], key: str, value: str) -> bool:
    key_words, value_words = key.split(), value.split()
    size = len(key_words) + len(value_words)
    target = key_words + value_words
    return any(words[i : i + size] == target for i in range(len(words) - size + 1))


# --- Loading ---------------------------------------------------------------------------------


def load(
    datasets: dict[str, Dataset], domain: DomainConfig, sessions: sessionmaker[Session]
) -> dict[str, int]:
    """Replace the domain's structured provisions with the files' rows (all statuses: the
    review status travels with each row). Returns rows per dataset."""
    counts = {}
    sources: dict[tuple[str, date | None], UUID | None] = {}
    for dataset in datasets.values():
        for row in dataset.rows:
            if (row.source, row.effective_from) not in sources:
                matches = _sections(sessions, domain.id, row.source, row.effective_from)
                sources[row.source, row.effective_from] = (
                    matches[0].id if len(matches) == 1 else None
                )
    with sessions.begin() as session:
        session.execute(
            delete(models.StructuredProvision).where(
                models.StructuredProvision.domain_id == domain.id
            )
        )
        for dataset in datasets.values():
            for row in dataset.rows:
                section_id = sources[row.source, row.effective_from]
                numeric = row.value if isinstance(row.value, Decimal) else _number(row.value)
                session.add(
                    models.StructuredProvision(
                        domain_id=domain.id,
                        dataset=dataset.dataset,
                        topic=dataset.topic,
                        description=dataset.description,
                        provision_type=dataset.provision_type,
                        key=row.key,
                        value_numeric=numeric,
                        value_text=None if numeric is not None else str(row.value),
                        unit=dataset.unit,
                        effective_from=row.effective_from,
                        effective_until=row.effective_until,
                        source_section_id=section_id,
                        source_ref=row.source_ref,
                        extraction_method=row.extraction_method,
                        review_status=dataset.review_status,
                        reviewed_by=dataset.reviewed_by,
                    )
                )
            counts[dataset.dataset] = len(dataset.rows)
    return counts
