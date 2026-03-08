"""Pydantic models for the KMS — both storage models and Claude extraction schemas."""

from __future__ import annotations

from datetime import date, datetime
from typing import Any, Literal, Optional

from pydantic import BaseModel, Field


# ---------------------------------------------------------------------------
# Storage models (mirror DB rows)
# ---------------------------------------------------------------------------

class Document(BaseModel):
    id: str
    filename: str
    title: str
    doc_type: str = "policy"
    content: str
    metadata: dict = Field(default_factory=dict)
    ingested_at: datetime
    chunk_count: int = 0
    storage_uri: Optional[str] = None  # file:// or s3:// URI of the original binary


class Chunk(BaseModel):
    id: str
    document_id: str
    chunk_index: int
    text: str
    page_number: Optional[int] = None
    section: Optional[str] = None


class BusinessObject(BaseModel):
    id: str
    name: str
    object_type: str
    description: str = ""
    attributes: dict[str, Any] = Field(default_factory=dict)
    version: int = 1
    valid_from: date
    valid_to: Optional[date] = None
    source_chunks: list[str] = Field(default_factory=list)
    created_at: datetime
    updated_at: datetime


# ---------------------------------------------------------------------------
# Condition tree  (stored as JSON, evaluated programmatically)
# ---------------------------------------------------------------------------

class Condition(BaseModel):
    """
    Represents a rule condition node.

    Leaf types:
      comparison  – field OPERATOR value   (e.g. capital_ratio >= 0.08)
      membership  – field in [v1, v2, ...]
      existence   – field is present/absent in context

    Composite types:
      and  – all sub-conditions must hold
      or   – at least one sub-condition must hold
      not  – negates a single sub-condition
    """
    type: Literal["comparison", "membership", "existence", "and", "or", "not"]
    description: str = ""                   # human-readable label

    # Leaf fields
    field: str = ""
    operator: str = ""                      # >=  <=  >  <  ==  !=  in  not_in  contains
    value: Any = None
    values: list[Any] = Field(default_factory=list)   # for membership
    present: bool = True                    # for existence

    # Composite fields
    conditions: list["Condition"] = Field(default_factory=list)
    condition: Optional["Condition"] = None


class Action(BaseModel):
    """Outcome of a rule when its condition is met."""
    outcome: str                            # APPROVE | DENY | CONDITIONAL | ESCALATE | CONTINUE
    outcome_detail: str = ""
    stop_evaluation: bool = False           # if True, no further rules are evaluated


class RuleSource(BaseModel):
    chunk_id: str
    doc_title: str
    page_number: Optional[int]
    section: Optional[str]
    verbatim: str
    confidence: float = 1.0


class Rule(BaseModel):
    id: str
    name: str
    description: str = ""
    object_type: str
    condition: Condition
    action: Action
    priority: int = 0
    status: str = "active"
    sources: list[RuleSource] = Field(default_factory=list)
    created_at: datetime
    updated_at: datetime


# ---------------------------------------------------------------------------
# Decision engine outputs
# ---------------------------------------------------------------------------

class DecisionNode(BaseModel):
    """One step in the decision path — a rule that was evaluated."""
    rule_id: str
    rule_name: str
    condition_description: str
    context_values: dict[str, Any]          # the context fields used by this rule
    condition_met: bool
    outcome: str
    outcome_detail: str


class Evidence(BaseModel):
    """A verbatim quote from a source document that supports a rule."""
    rule_id: str
    rule_name: str
    doc_title: str
    filename: str
    page_number: Optional[int]
    section: Optional[str]
    verbatim: str


class DecisionResult(BaseModel):
    id: str
    question: str = ""
    context: dict[str, Any]
    decision: str                           # final outcome
    decision_path: list[DecisionNode]
    evidence: list[Evidence]
    explanation: str = ""
    logged_at: datetime


# ---------------------------------------------------------------------------
# Amendment validation output
# ---------------------------------------------------------------------------

class ConflictDetail(BaseModel):
    rule_id: str
    rule_name: str
    description: str


class ScenarioImpact(BaseModel):
    scenario_description: str
    current_outcome: str
    proposed_outcome: str
    is_desired_change: bool


class AmendmentValidation(BaseModel):
    amendment_id: str
    rule_id: str
    rule_name: str
    proposed_change: dict[str, Any]
    is_valid: bool
    conflicts: list[ConflictDetail] = Field(default_factory=list)
    scenario_impacts: list[ScenarioImpact] = Field(default_factory=list)
    side_effects: list[str] = Field(default_factory=list)
    recommendations: list[str] = Field(default_factory=list)
    overall_assessment: str
    validated_at: datetime


# ---------------------------------------------------------------------------
# Claude structured-output schemas  (used only during ingestion/extraction)
# ---------------------------------------------------------------------------

class ExtractedAttribute(BaseModel):
    name: str
    value: Any
    unit: str = ""
    description: str = ""


class ExtractedCondition(BaseModel):
    """Mirrors Condition but looser — Claude fills this in during extraction."""
    type: Literal["comparison", "membership", "existence", "and", "or", "not"]
    description: str

    field: str = ""
    operator: str = ""
    value: Any = None
    values: list[Any] = Field(default_factory=list)
    present: bool = True
    conditions: list["ExtractedCondition"] = Field(default_factory=list)
    condition: Optional["ExtractedCondition"] = None


class ExtractedBusinessObject(BaseModel):
    name: str
    object_type: str
    description: str
    attributes: list[ExtractedAttribute] = Field(default_factory=list)


class ExtractedRule(BaseModel):
    name: str
    description: str
    object_type: str
    condition: ExtractedCondition
    outcome_if_met: str
    outcome_detail_if_met: str = ""
    stop_evaluation_if_met: bool = False
    priority: int = Field(default=5, ge=0, le=10)
    verbatim_text: str = Field(
        description="The exact sentence(s) from the source text this rule is derived from"
    )


class ExtractionResult(BaseModel):
    business_objects: list[ExtractedBusinessObject] = Field(default_factory=list)
    rules: list[ExtractedRule] = Field(default_factory=list)
    summary: str = ""
