"""Safe, decimal-exact arithmetic for the language model's calculator tool. No eval()."""
from __future__ import annotations

import ast
import math
import re
from decimal import ROUND_CEILING, ROUND_FLOOR, ROUND_HALF_UP, Context, Decimal, DecimalException, Inexact, localcontext

MAX_LENGTH = 400
CONTEXT = Context(prec=34, Emax=9999, Emin=-9999)


class CalculationError(ValueError):
    pass


def _float(function):
    return lambda *args: Decimal(repr(function(*map(float, args))))


def _round(value, places=Decimal(0)):
    if places != int(places) or abs(places) > 20:
        raise CalculationError("round() needs a whole number of places")
    return value.quantize(Decimal(1).scaleb(-int(places)), rounding=ROUND_HALF_UP)


def _power(base, exponent):
    if abs(exponent) > 1000:
        raise CalculationError("exponent is too large")
    return base ** exponent


def _factorial(value):
    if value != int(value) or not 0 <= value <= 170:
        raise CalculationError("factorial() needs a whole number from 0 to 170")
    return Decimal(math.factorial(int(value)))


FUNCTIONS = {
    "sqrt": lambda x: x.sqrt(), "abs": abs, "round": _round, "pow": _power, "factorial": _factorial,
    "min": min, "max": max, "sum": lambda *a: sum(a), "mean": lambda *a: sum(a) / len(a),
    "ln": lambda x: x.ln(), "log10": lambda x: x.log10(), "exp": lambda x: x.exp(),
    "log": lambda x, base=None: x.ln() if base is None else x.ln() / base.ln(),
    "floor": lambda x: x.to_integral_value(ROUND_FLOOR), "ceil": lambda x: x.to_integral_value(ROUND_CEILING),
    "sin": _float(math.sin), "cos": _float(math.cos), "tan": _float(math.tan),
    "asin": _float(math.asin), "acos": _float(math.acos), "atan": _float(math.atan),
    "radians": _float(math.radians), "degrees": _float(math.degrees),
}
CONSTANTS = {"pi": Decimal("3.141592653589793238462643383279503"), "e": Decimal("2.718281828459045235360287471352662")}
OPERATORS = {
    ast.Add: lambda a, b: a + b, ast.Sub: lambda a, b: a - b, ast.Mult: lambda a, b: a * b,
    ast.Div: lambda a, b: a / b, ast.Pow: _power, ast.Mod: lambda a, b: a % b,
}


def normalize(expression: str) -> str:
    text = expression.strip().rstrip("=").strip()
    text = text.replace("×", "*").replace("÷", "/").replace("−", "-").replace("–", "-").replace("^", "**")
    # "12.5%" means 12.5/100; "17 % 5" stays a remainder.
    text = re.sub(r"(\d+(?:\.\d+)?)\s*%(?!\s*[\d(a-z])", r"(\1/100)", text)
    if not re.search(r"[a-z]\s*\(", text):  # Thousands separators, only where commas cannot separate arguments.
        text = re.sub(r"(?<=\d),(?=\d{2,3}(?!\d))", "", text)
    return text


def calculate(expression: str) -> dict:
    """Return {"expression", "result", "approximate"} or raise CalculationError."""
    if not isinstance(expression, str) or not expression.strip() or len(expression) > MAX_LENGTH:
        raise CalculationError("provide one short arithmetic expression")
    source = normalize(expression)
    try:
        tree = ast.parse(source, mode="eval")
        with localcontext(CONTEXT.copy()) as context:
            value = _evaluate(tree.body, source)
            inexact = bool(context.flags[Inexact])
    except CalculationError:
        raise
    except (SyntaxError, ValueError, TypeError, ZeroDivisionError, DecimalException, OverflowError, RecursionError) as exc:
        reason = "division by zero" if isinstance(exc, ZeroDivisionError) else "could not evaluate this expression"
        raise CalculationError(reason) from exc
    if not value.is_finite():
        raise CalculationError("the result is not a finite number")
    approximate = inexact
    if value and (value.adjusted() > 30 or value.adjusted() < -12):
        result = f"{value:.12E}"
    else:
        if inexact:  # Non-terminating results are shortened and labelled approximate.
            value = Context(prec=max(12, value.adjusted() + 7)).plus(value)
        result = f"{value:f}"
        if "." in result:
            result = result.rstrip("0").rstrip(".")
    return {"expression": expression.strip(), "result": "0" if result == "-0" else result, "approximate": approximate}


def _evaluate(node, source: str) -> Decimal:
    if isinstance(node, ast.Constant) and type(node.value) in (int, float):
        # Read the digits as written; a float would already have rounded them.
        return Decimal(ast.get_source_segment(source, node).replace("_", ""))
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.UAdd, ast.USub)):
        value = _evaluate(node.operand, source)
        return -value if isinstance(node.op, ast.USub) else value
    if isinstance(node, ast.BinOp) and type(node.op) in OPERATORS:
        return OPERATORS[type(node.op)](_evaluate(node.left, source), _evaluate(node.right, source))
    if isinstance(node, ast.Name) and node.id in CONSTANTS:
        return CONSTANTS[node.id]
    if (isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in FUNCTIONS
            and not node.keywords and len(node.args) <= 200):
        return Decimal(FUNCTIONS[node.func.id](*[_evaluate(a, source) for a in node.args]))
    raise CalculationError("only numbers, arithmetic operators and basic math functions are allowed")
