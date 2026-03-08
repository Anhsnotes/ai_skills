"""Programmatic condition evaluator — no LLM involved, fully deterministic."""

from __future__ import annotations

from typing import Any

from ..models.types import Condition


class EvaluationError(Exception):
    """Raised when a condition cannot be evaluated due to missing context."""


def evaluate(condition: Condition, context: dict[str, Any]) -> bool | None:
    """
    Evaluate a Condition tree against a context dict.

    Returns:
        True   — condition is satisfied
        False  — condition is not satisfied
        None   — cannot be determined (required field missing from context)
    """
    t = condition.type

    if t == "comparison":
        return _compare(condition, context)

    if t == "membership":
        return _membership(condition, context)

    if t == "existence":
        present = condition.field in context and context[condition.field] is not None
        return present if condition.present else not present

    if t == "and":
        results = [evaluate(c, context) for c in condition.conditions]
        if any(r is False for r in results):
            return False
        if any(r is None for r in results):
            return None
        return True

    if t == "or":
        results = [evaluate(c, context) for c in condition.conditions]
        if any(r is True for r in results):
            return True
        if any(r is None for r in results):
            return None
        return False

    if t == "not":
        if condition.condition is None:
            return None
        inner = evaluate(condition.condition, context)
        return None if inner is None else not inner

    raise EvaluationError(f"Unknown condition type: {t!r}")


def extract_referenced_fields(condition: Condition) -> set[str]:
    """Return all context field names referenced anywhere in the condition tree."""
    fields: set[str] = set()
    _collect_fields(condition, fields)
    return fields


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------

_OPS = {
    ">=": lambda a, b: a >= b,
    "<=": lambda a, b: a <= b,
    ">":  lambda a, b: a > b,
    "<":  lambda a, b: a < b,
    "==": lambda a, b: a == b,
    "!=": lambda a, b: a != b,
    "in":     lambda a, b: a in b,
    "not_in": lambda a, b: a not in b,
    "contains": lambda a, b: b in a,
}


def _compare(c: Condition, context: dict) -> bool | None:
    if c.field not in context:
        return None
    ctx_val = context[c.field]
    op = c.operator
    if op not in _OPS:
        raise EvaluationError(f"Unknown operator {op!r} in condition {c.description!r}")
    try:
        return _OPS[op](ctx_val, c.value)
    except (TypeError, ValueError) as e:
        raise EvaluationError(
            f"Type error evaluating '{c.field} {op} {c.value}': {e}"
        ) from e


def _membership(c: Condition, context: dict) -> bool | None:
    if c.field not in context:
        return None
    ctx_val = context[c.field]
    in_set = ctx_val in c.values
    return in_set if (c.operator in ("in", "")) else not in_set


def _collect_fields(c: Condition, out: set[str]):
    if c.field:
        out.add(c.field)
    for sub in c.conditions:
        _collect_fields(sub, out)
    if c.condition:
        _collect_fields(c.condition, out)
