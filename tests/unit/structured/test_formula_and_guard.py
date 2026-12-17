"""Calculator formulas and the Text2SQL guard: pure functions, no database."""

from decimal import Decimal

import pytest

from knowledge_platform.structured.datasets import _number
from knowledge_platform.structured.formula import FormulaError, evaluate, names_in
from knowledge_platform.structured.text2sql import MAX_ROWS, QueryRejected, guard


def test_formula_is_exact_decimal_arithmetic() -> None:
    values = {"salary": Decimal("5944"), "hours": Decimal("32"), "basis": Decimal("36")}
    assert evaluate("salary * hours / basis", values).quantize(Decimal("0.01")) == Decimal(
        "5283.56"
    )
    assert evaluate("max(a, b) - -1", {"a": Decimal(2), "b": Decimal(3)}) == 4
    assert evaluate("0.1 + 0.2", {}) == Decimal("0.3")  # not 0.30000000000000004
    assert names_in("(a + b) * c / 100") == {"a", "b", "c"}


@pytest.mark.parametrize(
    "formula",
    [
        "__import__('os').system('x')",
        "a.real",
        "a ** 2",
        "a if b else c",
        "[a]",
        "open('f')",
        "min(a, key=b)",
        "'text'",
        "True + 1",
        "a +",
    ],
)
def test_formula_rejects_anything_but_arithmetic(formula: str) -> None:
    with pytest.raises(FormulaError):
        names_in(formula)


def test_formula_reports_missing_values_and_division_by_zero() -> None:
    with pytest.raises(FormulaError, match="no value for 'b'"):
        evaluate("a + b", {"a": Decimal(1)})
    with pytest.raises(FormulaError, match="cannot compute"):
        evaluate("a / 0", {"a": Decimal(1)})


@pytest.mark.parametrize(
    ("text", "value"),
    [
        ("2478", "2478"),
        ("€ 4.362", "4362"),
        ("14,40", "14.40"),
        ("2.253,60", "2253.60"),
        ("1 234", "1234"),
        ("8.33", "8.33"),
    ],
)
def test_table_numbers_are_parsed(text: str, value: str) -> None:
    assert _number(text) == Decimal(value)


@pytest.mark.parametrize("text", ["", "n.v.t.", "12-3", "ip-nr", "1.2.3,4,5"])
def test_non_numbers_are_not_parsed(text: str) -> None:
    assert _number(text) is None


ALLOWED = [
    "SELECT key, value_numeric FROM approved_provisions WHERE dataset = 'x' AND key = '50'"
    " AND effective_from <= DATE '2026-03-01' ORDER BY effective_from DESC LIMIT 1",
    "select max(value_numeric) as top, count(*) from approved_provisions where key in ('1','2')",
    "SELECT * FROM approved_provisions",
    "SELECT CAST(key AS INT) AS k FROM approved_provisions WHERE key LIKE '5%' ORDER BY k",
]


@pytest.mark.parametrize("sql", ALLOWED)
def test_guard_allows_plain_selects_and_adds_a_limit(sql: str) -> None:
    safe = guard(sql)
    assert safe.startswith("SELECT")
    assert "LIMIT" in safe


def test_guard_caps_the_row_limit() -> None:
    assert guard("SELECT key FROM approved_provisions LIMIT 100000").endswith(f"LIMIT {MAX_ROWS}")
    assert guard("SELECT key FROM approved_provisions LIMIT 5").endswith("LIMIT 5")


REJECTED = [
    "DELETE FROM approved_provisions",
    "UPDATE approved_provisions SET value_numeric = 0",
    "INSERT INTO approved_provisions (key) VALUES ('x')",
    "DROP TABLE structured_provisions",
    "TRUNCATE structured_provisions",
    "ALTER TABLE structured_provisions ADD COLUMN x int",
    "CREATE TABLE x (a int)",
    "GRANT ALL ON structured_provisions TO PUBLIC",
    "COPY approved_provisions TO '/tmp/x'",
    "SET ROLE kp",
    "SELECT 1; DROP TABLE structured_provisions",
    "SELECT * FROM approved_provisions -- c\n; SELECT 2",
    "SELECT * FROM structured_provisions",
    "SELECT * FROM public.approved_provisions",
    "SELECT * FROM approved_provisions a JOIN pg_user u ON true",
    "SELECT (SELECT passwd FROM pg_shadow) FROM approved_provisions",
    "SELECT * FROM approved_provisions UNION SELECT * FROM structured_provisions",
    "WITH x AS (SELECT * FROM approved_provisions) SELECT * FROM x",
    "SELECT * INTO t FROM approved_provisions",
    "SELECT * FROM approved_provisions FOR UPDATE",
    "SELECT pg_sleep(10) FROM approved_provisions",
    "SELECT pg_catalog.pg_sleep(10) FROM approved_provisions",
    "SELECT set_config('kp.domain_id', 'other', true), key FROM approved_provisions",
    "SELECT current_setting('kp.domain_id') FROM approved_provisions",
    "SELECT lo_import('/etc/passwd') FROM approved_provisions",
    "SELECT * FROM dblink('x', 'y') AS t(a int)",
    "SELECT secret FROM approved_provisions",
    "SELECT * FROM approved_provisions WHERE key = $1",
    "SELECT 1",
    "not sql at all (",
    "SELECT key FROM approved_provisions WHERE key = '" + "x" * 3000 + "'",
]


@pytest.mark.parametrize("sql", REJECTED)
def test_guard_rejects_writes_other_tables_and_functions(sql: str) -> None:
    with pytest.raises(QueryRejected):
        guard(sql)
