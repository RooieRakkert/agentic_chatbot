"""Guarded Text2SQL (P7.C): the model may write one SELECT over the `approved_provisions` view;
nothing else reaches the database.

Defence in depth, each layer enough on its own to stop a write:
1. Validation with sqlglot: one statement, a plain SELECT, only the view, only its columns,
   only allowlisted functions, no CTEs, no locking, no SELECT INTO; a row limit is added.
2. Execution in a READ ONLY transaction as the `kp_readonly` role, which can read the view
   and nothing else; the view shows only approved rows of the request's domain.
3. A statement timeout, a row cap and a size cap on the result.
Database errors are never shown to the user; they get a short generic reason.
"""

from dataclasses import dataclass
from datetime import date
from typing import Any
from uuid import UUID

import sqlglot
from sqlalchemy import or_, select, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session, sessionmaker
from sqlglot import exp

from knowledge_platform.db import models

VIEW = "approved_provisions"
READONLY_ROLE = "kp_readonly"
COLUMNS = frozenset(
    {
        "dataset",
        "topic",
        "description",
        "provision_type",
        "key",
        "value_numeric",
        "value_text",
        "unit",
        "effective_from",
        "effective_until",
    }
)
FUNCTIONS: tuple[type[exp.Expr], ...] = (
    exp.Count,
    exp.Sum,
    exp.Avg,
    exp.Min,
    exp.Max,
    exp.Round,
    exp.Abs,
    exp.Coalesce,
    exp.Lower,
    exp.Upper,
    exp.Cast,
    exp.TryCast,
    exp.CurrentDate,
    exp.Binary,  # AND, OR, =, <, +, ... (sqlglot models some operators as functions)
)
FORBIDDEN: tuple[type[exp.Expression], ...] = (
    exp.Insert,
    exp.Update,
    exp.Delete,
    exp.Merge,
    exp.Create,
    exp.Drop,
    exp.Alter,
    exp.Command,
    exp.Into,
    exp.Lock,
    exp.With,
    exp.Set,
    exp.Copy,
    exp.Grant,
    exp.TruncateTable,
    exp.Use,
    exp.Transaction,
    exp.Commit,
    exp.Rollback,
    exp.Placeholder,
    exp.Parameter,
)
MAX_ROWS = 50
MAX_CELL_CHARS = 200
MAX_SQL_CHARS = 2000
TIMEOUT_MS = 2000
MAX_SOURCES = 4


class QueryRejected(ValueError):
    """The SQL is not allowed or failed; the message is safe to show."""


def guard(sql: str) -> str:
    """Return a safe, normalised version of `sql`, or raise QueryRejected."""
    if len(sql) > MAX_SQL_CHARS:
        raise QueryRejected("query too long")
    try:
        statements = [s for s in sqlglot.parse(sql, read="postgres") if s is not None]
    except sqlglot.errors.ParseError:
        raise QueryRejected("not valid SQL") from None
    if len(statements) != 1:
        raise QueryRejected("exactly one statement is allowed")
    tree = statements[0]
    if not isinstance(tree, exp.Select):
        raise QueryRejected("only a SELECT is allowed")
    for node in tree.walk():
        if isinstance(node, FORBIDDEN):
            raise QueryRejected(f"not allowed: {node.key.upper()}")
        if isinstance(node, exp.Table) and (node.name.lower() != VIEW or node.db or node.catalog):
            raise QueryRejected(f"only the {VIEW} view may be queried")
        if isinstance(node, exp.Func) and not isinstance(node, FUNCTIONS):
            raise QueryRejected(f"function not allowed: {node.sql(dialect='postgres')[:40]}")
    if not any(isinstance(n, exp.Table) for n in tree.walk()):
        raise QueryRejected(f"the query must read from {VIEW}")
    aliases = {a.alias.lower() for a in tree.find_all(exp.Alias)}
    for column in tree.find_all(exp.Column):
        if column.name.lower() not in COLUMNS | aliases and not isinstance(column.this, exp.Star):
            raise QueryRejected(f"unknown column: {column.name}")
    limit = tree.args.get("limit")
    value = limit.expression if isinstance(limit, exp.Limit) else None
    if not (isinstance(value, exp.Literal) and value.is_int and int(value.this) <= MAX_ROWS):
        tree = tree.limit(MAX_ROWS)
    return tree.sql(dialect="postgres")


@dataclass
class QueryResult:
    sql: str
    columns: list[str]
    rows: list[list[Any]]
    truncated: bool

    def as_text(self) -> str:
        lines = [" | ".join(self.columns)]
        lines += [" | ".join("" if v is None else str(v) for v in row) for row in self.rows]
        if self.truncated:
            lines.append(f"(first {len(self.rows)} rows only)")
        return "\n".join(lines)


@dataclass
class ApprovedData:
    sessions: sessionmaker[Session]

    def query(self, sql: str, domain_id: str) -> QueryResult:
        safe = guard(sql)
        with self.sessions() as session:
            try:
                session.execute(text("SET TRANSACTION READ ONLY"))
                session.execute(text(f"SET LOCAL statement_timeout = {TIMEOUT_MS}"))
                session.execute(
                    text("SELECT set_config('kp.domain_id', :domain, true)"), {"domain": domain_id}
                )
                session.execute(text(f"SET LOCAL ROLE {READONLY_ROLE}"))
                result = session.execute(text(safe))
                columns = list(result.keys())
                fetched = result.fetchmany(MAX_ROWS + 1)
            except DBAPIError:
                raise QueryRejected("the query could not be run") from None
            finally:
                session.rollback()
        rows = [[_cell(v) for v in row] for row in fetched[:MAX_ROWS]]
        return QueryResult(safe, columns, rows, truncated=len(fetched) > MAX_ROWS)

    def source_sections(self, sql: str, domain_id: str, on: date) -> list[UUID]:
        """Source sections of the datasets a (guarded) query filters on, for citations."""
        names = {
            literal.this
            for eq in sqlglot.parse_one(sql, read="postgres").find_all(exp.EQ, exp.In)
            if isinstance(eq.this, exp.Column) and eq.this.name.lower() == "dataset"
            for literal in eq.find_all(exp.Literal)
            if literal.is_string
        }
        if not names:
            return []
        sp = models.StructuredProvision
        query = (
            select(sp.source_section_id)
            .where(
                sp.domain_id == domain_id,
                sp.dataset.in_(names),
                sp.review_status == "approved",
                sp.source_section_id.is_not(None),
                or_(sp.effective_from.is_(None), sp.effective_from <= on),
                or_(sp.effective_until.is_(None), sp.effective_until >= on),
            )
            .distinct()
            .limit(MAX_SOURCES)
        )
        with self.sessions() as session:
            return [i for i in session.scalars(query) if i is not None]


def _cell(value: Any) -> Any:
    if isinstance(value, str) and len(value) > MAX_CELL_CHARS:
        return value[:MAX_CELL_CHARS] + "..."
    return value
