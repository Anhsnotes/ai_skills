"""Amendment validator — uses Claude to analyse proposed rule changes for conflicts and side effects."""

from __future__ import annotations

import json
import uuid
from datetime import datetime
from typing import Any

import anthropic
from pydantic import BaseModel

from ..db.connection import Database
from ..models.types import (
    Action,
    AmendmentValidation,
    Condition,
    ConflictDetail,
    Rule,
    RuleSource,
    ScenarioImpact,
)
from .decision import DecisionEngine
from .evaluator import evaluate

# ---------------------------------------------------------------------------
# Structured output schemas for Claude's validation response
# ---------------------------------------------------------------------------

class _ConflictOut(BaseModel):
    rule_id: str
    rule_name: str
    description: str


class _ScenarioOut(BaseModel):
    scenario_description: str
    current_outcome: str
    proposed_outcome: str
    is_desired_change: bool


class _ValidationOut(BaseModel):
    is_valid: bool
    conflicts: list[_ConflictOut]
    scenario_impacts: list[_ScenarioOut]
    side_effects: list[str]
    recommendations: list[str]
    overall_assessment: str


# ---------------------------------------------------------------------------
# System / user prompt templates
# ---------------------------------------------------------------------------

_SYSTEM = """\
You are a senior regulatory compliance officer reviewing a proposed amendment to a decision rule.

Your job is to:
1. Check for logical conflicts with other active rules in the same domain.
2. Identify all decision scenarios whose outcome would change.
3. Flag unintended side effects (edge cases, downstream impacts, coverage gaps).
4. State whether the overall amendment is safe to apply and provide recommendations.

Be conservative: regulatory rules must be consistent, complete, and unambiguous.
"""

_USER_TEMPLATE = """\
## Target Rule (current version)
Name: {rule_name}
Object type: {object_type}
Condition: {condition_desc}
Current action: outcome={current_outcome}, detail="{current_detail}", stop={stop_eval}
Description: {description}

## Proposed Change
{proposed_change}

Rationale: {rationale}

## All Active Rules in Domain "{object_type}"
{peer_rules}

## Test Scenarios
Run the proposed change against these representative scenarios and report whether the outcome changes:
{scenarios}

Evaluate the amendment and return a structured validation report.
"""


class AmendmentValidator:
    def __init__(self, db: Database, client: anthropic.Anthropic, model: str):
        self.db = db
        self.client = client
        self.model = model
        self._engine = DecisionEngine(db, client, model)

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def validate(
        self,
        rule_id: str,
        proposed_change: dict[str, Any],
        rationale: str = "",
    ) -> AmendmentValidation:
        """Validate a proposed amendment; stores the proposal and returns the report."""
        rule = self._load_rule(rule_id)
        if rule is None:
            raise ValueError(f"Rule not found: {rule_id}")

        peer_rules = self._load_peer_rules(rule.object_type, exclude_id=rule_id)
        scenarios = self._build_test_scenarios(rule, proposed_change)

        prompt = _USER_TEMPLATE.format(
            rule_name=rule.name,
            object_type=rule.object_type,
            condition_desc=rule.condition.description,
            current_outcome=rule.action.outcome,
            current_detail=rule.action.outcome_detail,
            stop_eval=rule.action.stop_evaluation,
            description=rule.description,
            proposed_change=json.dumps(proposed_change, indent=2),
            rationale=rationale or "(none provided)",
            peer_rules=self._format_peer_rules(peer_rules),
            scenarios=self._format_scenarios(scenarios),
        )

        response = self.client.messages.parse(
            model=self.model,
            max_tokens=4096,
            thinking={"type": "adaptive"},
            system=_SYSTEM,
            messages=[{"role": "user", "content": prompt}],
            output_format=_ValidationOut,
        )
        out: _ValidationOut = response.parsed_output

        now = datetime.utcnow()
        amendment_id = str(uuid.uuid4())

        # Persist amendment proposal + report
        report_json = self.db.to_json(out.model_dump())
        self.db.execute(
            "INSERT INTO amendments (id, rule_id, proposed_change, rationale, validation_report, status, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, ?, 'validated', ?, ?)",
            (
                amendment_id,
                rule_id,
                self.db.to_json(proposed_change),
                rationale,
                report_json,
                now.isoformat(),
                now.isoformat(),
            ),
        )
        self.db.commit()

        return AmendmentValidation(
            amendment_id=amendment_id,
            rule_id=rule_id,
            rule_name=rule.name,
            proposed_change=proposed_change,
            is_valid=out.is_valid,
            conflicts=[ConflictDetail(**c.model_dump()) for c in out.conflicts],
            scenario_impacts=[ScenarioImpact(**s.model_dump()) for s in out.scenario_impacts],
            side_effects=out.side_effects,
            recommendations=out.recommendations,
            overall_assessment=out.overall_assessment,
            validated_at=now,
        )

    def apply(self, amendment_id: str) -> str:
        """Apply a validated amendment — updates the rule and marks the amendment applied."""
        row = self.db.fetchone(
            "SELECT * FROM amendments WHERE id=?", (amendment_id,)
        )
        if row is None:
            raise ValueError(f"Amendment not found: {amendment_id}")
        if row["status"] == "applied":
            raise ValueError("Amendment has already been applied.")

        rule_id = row["rule_id"]
        change = self.db.from_json(row["proposed_change"])
        rule = self._load_rule(rule_id)
        if rule is None:
            raise ValueError(f"Rule {rule_id} no longer exists.")

        now = datetime.utcnow().isoformat()

        # Merge changes into current rule
        updates: list[str] = []
        params: list[Any] = []

        if "condition" in change:
            cond = Condition(**change["condition"])
            updates.append("condition=?")
            params.append(self.db.to_json(cond.model_dump()))

        if "action" in change:
            action = Action(**change["action"])
            updates.append("action=?")
            params.append(self.db.to_json(action.model_dump()))

        if "priority" in change:
            updates.append("priority=?")
            params.append(int(change["priority"]))

        if "description" in change:
            updates.append("description=?")
            params.append(str(change["description"]))

        if updates:
            updates.append("updated_at=?")
            params.append(now)
            params.append(rule_id)
            self.db.execute(
                f"UPDATE rules SET {', '.join(updates)} WHERE id=?",
                tuple(params),
            )

        self.db.execute(
            "UPDATE amendments SET status='applied', updated_at=? WHERE id=?",
            (now, amendment_id),
        )
        self.db.commit()
        return rule_id

    # ------------------------------------------------------------------
    # Private helpers
    # ------------------------------------------------------------------

    def _load_rule(self, rule_id: str) -> Rule | None:
        row = self.db.fetchone("SELECT * FROM rules WHERE id=?", (rule_id,))
        if row is None:
            return None
        sources = self._engine._load_sources(rule_id)
        return Rule(
            id=row["id"],
            name=row["name"],
            description=row["description"],
            object_type=row["object_type"],
            condition=Condition(**self.db.from_json(row["condition"])),
            action=Action(**self.db.from_json(row["action"])),
            priority=row["priority"],
            status=row["status"],
            sources=sources,
            created_at=datetime.fromisoformat(row["created_at"]),
            updated_at=datetime.fromisoformat(row["updated_at"]),
        )

    def _load_peer_rules(self, object_type: str, exclude_id: str) -> list[Rule]:
        rows = self.db.fetchall(
            "SELECT * FROM rules WHERE status='active' AND object_type=? AND id!=? ORDER BY priority DESC",
            (object_type, exclude_id),
        )
        rules: list[Rule] = []
        for row in rows:
            rules.append(Rule(
                id=row["id"],
                name=row["name"],
                description=row["description"],
                object_type=row["object_type"],
                condition=Condition(**self.db.from_json(row["condition"])),
                action=Action(**self.db.from_json(row["action"])),
                priority=row["priority"],
                status=row["status"],
                sources=[],
                created_at=datetime.fromisoformat(row["created_at"]),
                updated_at=datetime.fromisoformat(row["updated_at"]),
            ))
        return rules

    def _build_test_scenarios(
        self,
        rule: Rule,
        proposed_change: dict,
    ) -> list[dict[str, Any]]:
        """Build a small set of test scenarios that exercise the rule's boundary."""
        from ..engine.evaluator import extract_referenced_fields
        fields = extract_referenced_fields(rule.condition)
        if not fields:
            return []

        # Fetch recent decision log entries that involved this rule
        rows = self.db.fetchall(
            "SELECT context, decision FROM decision_log ORDER BY logged_at DESC LIMIT 20"
        )
        seen: list[dict] = []
        for row in rows:
            ctx = self.db.from_json(row["context"])
            if any(f in ctx for f in fields):
                seen.append({"context": ctx, "decision": row["decision"]})
                if len(seen) >= 5:
                    break
        return seen

    @staticmethod
    def _format_peer_rules(rules: list[Rule]) -> str:
        if not rules:
            return "(no other active rules in this domain)"
        lines = []
        for r in rules:
            lines.append(
                f"- [{r.id[:8]}] {r.name} (priority={r.priority}): "
                f"{r.condition.description} → {r.action.outcome}"
            )
        return "\n".join(lines)

    @staticmethod
    def _format_scenarios(scenarios: list[dict]) -> str:
        if not scenarios:
            return "(no historical decision scenarios available)"
        lines = []
        for i, s in enumerate(scenarios, 1):
            lines.append(f"Scenario {i}: context={s['context']}  current_decision={s['decision']}")
        return "\n".join(lines)
