"""Unit tests for the condition evaluator — no LLM required."""

import pytest
from ai_skills.engine.evaluator import evaluate
from ai_skills.models.types import Condition


def cmp(field, op, value, desc=""):
    return Condition(type="comparison", field=field, operator=op, value=value, description=desc)


# ---------------------------------------------------------------------------
# Comparison
# ---------------------------------------------------------------------------

def test_comparison_true():
    c = cmp("ratio", ">=", 0.08)
    assert evaluate(c, {"ratio": 0.09}) is True


def test_comparison_false():
    c = cmp("ratio", ">=", 0.08)
    assert evaluate(c, {"ratio": 0.07}) is False


def test_comparison_missing_field_returns_none():
    c = cmp("ratio", ">=", 0.08)
    assert evaluate(c, {}) is None


def test_all_operators():
    assert evaluate(cmp("x", ">",  5), {"x": 6}) is True
    assert evaluate(cmp("x", "<",  5), {"x": 4}) is True
    assert evaluate(cmp("x", "<=", 5), {"x": 5}) is True
    assert evaluate(cmp("x", "==", 5), {"x": 5}) is True
    assert evaluate(cmp("x", "!=", 5), {"x": 4}) is True


# ---------------------------------------------------------------------------
# Membership
# ---------------------------------------------------------------------------

def test_membership_in():
    c = Condition(type="membership", field="risk", operator="in",
                  values=["low", "medium"], description="")
    assert evaluate(c, {"risk": "low"}) is True
    assert evaluate(c, {"risk": "high"}) is False


# ---------------------------------------------------------------------------
# Existence
# ---------------------------------------------------------------------------

def test_existence_present():
    c = Condition(type="existence", field="approval", present=True, description="")
    assert evaluate(c, {"approval": "yes"}) is True
    assert evaluate(c, {}) is False


def test_existence_absent():
    c = Condition(type="existence", field="flag", present=False, description="")
    assert evaluate(c, {}) is True
    assert evaluate(c, {"flag": "x"}) is False


# ---------------------------------------------------------------------------
# Composite
# ---------------------------------------------------------------------------

def test_and_all_true():
    c = Condition(type="and", description="", conditions=[
        cmp("a", ">=", 1), cmp("b", ">=", 2)
    ])
    assert evaluate(c, {"a": 2, "b": 3}) is True


def test_and_one_false():
    c = Condition(type="and", description="", conditions=[
        cmp("a", ">=", 1), cmp("b", ">=", 2)
    ])
    assert evaluate(c, {"a": 2, "b": 1}) is False


def test_and_with_missing_returns_none():
    c = Condition(type="and", description="", conditions=[
        cmp("a", ">=", 1), cmp("missing", ">=", 2)
    ])
    assert evaluate(c, {"a": 2}) is None


def test_or_one_true():
    c = Condition(type="or", description="", conditions=[
        cmp("a", ">=", 10), cmp("b", ">=", 2)
    ])
    assert evaluate(c, {"a": 1, "b": 5}) is True


def test_not():
    inner = cmp("x", ">=", 5)
    c = Condition(type="not", description="", condition=inner)
    assert evaluate(c, {"x": 3}) is True
    assert evaluate(c, {"x": 7}) is False
