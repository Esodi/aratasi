# SPDX-FileCopyrightText: 2026 aratasi authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

"""
Arithmetic for the assistant's numbers, so that sums are worked out here and not
in a model's head: "0.45/2 - 0.012", "radians(15)", "0.3*cos(2*pi/7)".

A formula is text from a model. Nothing but arithmetic can be written in one:
no names besides those given, no attributes, and no calls but the functions
listed. All numbers are floating point, so none can grow without limit.
"""

import ast
import math
import operator

from .base import ToolError

_MAX_LENGTH = 1000
_MAX_DEPTH = 250  # Of parts inside parts. Every one is a call inside a call.


def _round(value, places=0.0):
    return round(value, int(places))


_FUNCTIONS = {
    "sin": math.sin, "cos": math.cos, "tan": math.tan, "asin": math.asin, "acos": math.acos, "atan": math.atan,
    "atan2": math.atan2, "sinh": math.sinh, "cosh": math.cosh, "tanh": math.tanh, "sqrt": math.sqrt,
    "exp": math.exp, "log": math.log, "hypot": math.hypot, "radians": math.radians, "degrees": math.degrees,
    "floor": math.floor, "ceil": math.ceil, "round": _round, "abs": abs, "min": min, "max": max,
}
_CONSTANTS = {"pi": math.pi, "tau": math.tau, "e": math.e}
_BINARY = {
    ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv,
    ast.FloorDiv: operator.floordiv, ast.Mod: operator.mod, ast.Pow: math.pow,
}
_UNARY = {ast.UAdd: operator.pos, ast.USub: operator.neg}


def _build(node, variables, depth=0):
    """A function of the variables' values that works out one part of a formula."""
    depth += 1
    if depth > _MAX_DEPTH:
        raise ToolError("this formula has too many parts inside each other. Work out some of it first, with calculate")
    if isinstance(node, ast.Constant) and type(node.value) in {int, float}:
        number = float(node.value)
        return lambda values: number
    if isinstance(node, ast.Name):
        name = node.id
        if name in variables:
            return lambda values: values[name]
        if name in _CONSTANTS:
            number = _CONSTANTS[name]
            return lambda values: number
        raise ToolError("{!r} is not a number that is known here".format(name))
    if isinstance(node, ast.BinOp) and type(node.op) in _BINARY:
        apply = _BINARY[type(node.op)]
        left, right = _build(node.left, variables, depth), _build(node.right, variables, depth)
        return lambda values: apply(left(values), right(values))
    if isinstance(node, ast.UnaryOp) and type(node.op) in _UNARY:
        apply = _UNARY[type(node.op)]
        inner = _build(node.operand, variables, depth)
        return lambda values: apply(inner(values))
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and not node.keywords:
        function = _FUNCTIONS.get(node.func.id)
        if function is None:
            raise ToolError("there is no function {!r}; there are {:s}".format(node.func.id, ", ".join(_FUNCTIONS)))
        parts = [_build(argument, variables, depth) for argument in node.args]
        return lambda values: function(*[part(values) for part in parts])
    raise ToolError("only numbers, + - * / // % **, brackets and functions can be in a formula")


def formula(text, variables=()):
    """A function of a ``{name: number}`` that works ``text`` out, or :class:`ToolError`."""
    if not isinstance(text, str) or len(text) > _MAX_LENGTH:
        raise ToolError("a formula is at most {:d} characters".format(_MAX_LENGTH))
    try:
        run = _build(ast.parse(text.strip(), mode="eval").body, frozenset(variables))
    except (SyntaxError, ValueError, MemoryError, RecursionError):
        raise ToolError("{!r} is not a number or a formula".format(text)) from None

    def work_out(values):
        try:
            result = float(run(values))
        except (ArithmeticError, ValueError, TypeError) as ex:
            raise ToolError("{!r} cannot be worked out: {!s}".format(text, ex)) from None
        if not math.isfinite(result):
            raise ToolError("{!r} does not give a finite number".format(text))
        return result

    return work_out


def value(number):
    """A number, whether it came as one or as a formula."""
    return formula(number)({}) if isinstance(number, str) else number
