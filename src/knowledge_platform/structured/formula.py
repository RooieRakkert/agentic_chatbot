"""A safe arithmetic evaluator for calculator formulas: numbers, names, + - * / and
parentheses, and min/max. Parsed with `ast`, never `eval`ed; exact decimal arithmetic."""

import ast
import operator
from collections.abc import Callable, Mapping
from decimal import Decimal

FUNCTIONS = {"min": min, "max": max}
OPERATORS: dict[type[ast.operator], Callable[[Decimal, Decimal], Decimal]] = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
}


class FormulaError(ValueError):
    pass


def _parse(formula: str) -> ast.expr:
    try:
        return ast.parse(formula, mode="eval").body
    except SyntaxError as exc:
        raise FormulaError(f"formula {formula!r} is not valid: {exc.msg}") from None


def names_in(formula: str) -> set[str]:
    """Variable names used by the formula; raises FormulaError for anything not allowed."""
    found: set[str] = set()
    _walk(_parse(formula), found)
    return found


def evaluate(formula: str, values: Mapping[str, Decimal]) -> Decimal:
    return _eval(_parse(formula), values)


def _walk(node: ast.AST, found: set[str]) -> None:
    match node:
        case ast.Constant(value=int() | float()) if not isinstance(node.value, bool):
            return
        case ast.Name(id=name):
            found.add(name)
        case ast.BinOp(left=left, op=op, right=right) if type(op) in OPERATORS:
            _walk(left, found)
            _walk(right, found)
        case ast.UnaryOp(op=ast.USub(), operand=operand):
            _walk(operand, found)
        case ast.Call(func=ast.Name(id=function), args=args, keywords=[]) if (
            function in FUNCTIONS and args
        ):
            for arg in args:
                _walk(arg, found)
        case _:
            raise FormulaError(f"not allowed in a formula: {ast.unparse(node)!r}")


def _eval(node: ast.AST, values: Mapping[str, Decimal]) -> Decimal:
    match node:
        case ast.Constant(value=int() | float() as number) if not isinstance(number, bool):
            return Decimal(str(number))
        case ast.Name(id=name):
            if name not in values:
                raise FormulaError(f"no value for '{name}'")
            return values[name]
        case ast.BinOp(left=left, op=op, right=right) if type(op) in OPERATORS:
            try:
                result: Decimal = OPERATORS[type(op)](_eval(left, values), _eval(right, values))
            except ArithmeticError as exc:
                raise FormulaError(f"cannot compute: {exc}") from None
            return result
        case ast.UnaryOp(op=ast.USub(), operand=operand):
            return -_eval(operand, values)
        case ast.Call(func=ast.Name(id=function), args=args, keywords=[]) if function in FUNCTIONS:
            return Decimal(FUNCTIONS[function](*(_eval(a, values) for a in args)))
    raise FormulaError(f"not allowed in a formula: {ast.unparse(node)!r}")
