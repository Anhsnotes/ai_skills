"""Decision engine — evaluates rules against a context and produces a traceable result."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

import anthropic

from ..db.connection import Database
from ..models.types import (
    Action,
    Condition,
    DecisionNode,
    DecisionResult,
    Evidence,
    Rule,
    RuleSource,
)
from .evaluator import evaluate, extract_referenced_fields


_EXPLAIN_SYSTEM = """\
You are a regulatory compliance analyst. Explain, in plain language, the decision that was reached \
based on the rules that fired. Be concise (3-5 sentences). Reference rule names and key thresholds. \
Do not add disclaimers or preamble."""

_EXPLAIN_TEMPLATE = """\
Decision context:
{context}

Rules evaluated (in order of priority):
{path_summary}

Final outcome: {decision}

Write a plain-language explanation of why this decision was reached.
"""


class DecisionEngine:
    def __init__(self, db: Database, client: anthropic.Anthropic, model: str):
        self.db = db
        self.client = client
        self.model = model

    # ------------------------------------------------------------------
    # Public entry point
    # ------------------------------------------------------------------

    def query(
        self,
        context: dict[str, Any],
        question: str = "",
        object_type: str | None = None,
    ) -> DecisionResult:
        """
        Evaluate all active rules against *context* and return a full decision trace.

        Args:
            context:     dict of field→value facts (e.g. {"capital_ratio": 0.09})
            question:    optional natural-language question for the explanation
            object_type: optional filter — only evaluate rules for this object type
        """
        rules = self._load_rules(object_type)
        path: list[DecisionNode] = []
        final_decision = "UNDETERMINED"
        final_detail = ""

        for rule in rules:
            result = evaluate(rule.condition, context)
            if result is None:
                # Context is missing required fields — skip rule
                continue

            relevant_ctx = {
                f: context[f]
                for f in extract_referenced_fields(rule.condition)
                if f in context
            }

            node = DecisionNode(
                rule_id=rule.id,
                rule_name=rule.name,
                condition_description=rule.condition.description,
                context_values=relevant_ctx,
                condition_met=result,
                outcome=rule.action.outcome if result else "N/A (condition not met)",
                outcome_detail=rule.action.outcome_detail if result else "",
            )
            path.append(node)

            if result:
                final_decision = rule.action.outcome
                final_detail = rule.action.outcome_detail
                if rule.action.stop_evaluation:
                    break

        # Fallback if no rules fired
        if final_decision == "UNDETERMINED" and not path:
            final_decision = "NO_APPLICABLE_RULES"

        evidence = self._gather_evidence(path)
        explanation = self._generate_explanation(context, path, final_decision, question)

        result_obj = DecisionResult(
            id=str(uuid.uuid4()),
            question=question,
            context=context,
            decision=final_decision,
            decision_path=path,
            evidence=evidence,
            explanation=explanation,
            logged_at=datetime.utcnow(),
        )
        self._log(result_obj)
        return result_obj

    # ------------------------------------------------------------------
    # Private helpers
    # ------------------------------------------------------------------

    def _load_rules(self, object_type: str | None) -> list[Rule]:
        if object_type:
            rows = self.db.fetchall(
                "SELECT * FROM rules WHERE status='active' AND object_type=? ORDER BY priority DESC",
                (object_type,),
            )
        else:
            rows = self.db.fetchall(
                "SELECT * FROM rules WHERE status='active' ORDER BY priority DESC"
            )

        rules: list[Rule] = []
        for row in rows:
            condition = Condition(**self.db.from_json(row["condition"]))
            action = Action(**self.db.from_json(row["action"]))
            sources = self._load_sources(row["id"])
            rules.append(Rule(
                id=row["id"],
                name=row["name"],
                description=row["description"],
                object_type=row["object_type"],
                condition=condition,
                action=action,
                priority=row["priority"],
                status=row["status"],
                sources=sources,
                created_at=datetime.fromisoformat(row["created_at"]),
                updated_at=datetime.fromisoformat(row["updated_at"]),
            ))
        return rules

    def _load_sources(self, rule_id: str) -> list[RuleSource]:
        rows = self.db.fetchall(
            """
            SELECT rs.chunk_id, rs.verbatim, rs.confidence,
                   c.page_number, c.section,
                   d.title AS doc_title
            FROM rule_sources rs
            JOIN chunks c ON c.id = rs.chunk_id
            JOIN documents d ON d.id = c.document_id
            WHERE rs.rule_id = ?
            """,
            (rule_id,),
        )
        return [
            RuleSource(
                chunk_id=row["chunk_id"],
                doc_title=row["doc_title"],
                page_number=row["page_number"],
                section=row["section"],
                verbatim=row["verbatim"],
                confidence=row["confidence"],
            )
            for row in rows
        ]

    def _gather_evidence(self, path: list[DecisionNode]) -> list[Evidence]:
        evidence: list[Evidence] = []
        for node in path:
            rows = self.db.fetchall(
                """
                SELECT rs.verbatim, rs.chunk_id,
                       c.page_number, c.section,
                       d.title AS doc_title, d.filename
                FROM rule_sources rs
                JOIN chunks c ON c.id = rs.chunk_id
                JOIN documents d ON d.id = c.document_id
                WHERE rs.rule_id = ?
                """,
                (node.rule_id,),
            )
            for row in rows:
                evidence.append(Evidence(
                    rule_id=node.rule_id,
                    rule_name=node.rule_name,
                    doc_title=row["doc_title"],
                    filename=row["filename"],
                    page_number=row["page_number"],
                    section=row["section"],
                    verbatim=row["verbatim"],
                ))
        return evidence

    def _generate_explanation(
        self,
        context: dict,
        path: list[DecisionNode],
        decision: str,
        question: str,
    ) -> str:
        if not path:
            return f"No applicable rules were found for the provided context. Decision: {decision}."

        path_summary = "\n".join(
            f"- {n.rule_name}: condition={'MET' if n.condition_met else 'NOT MET'}"
            f" ({n.condition_description}) → {n.outcome}"
            for n in path
        )
        prompt = _EXPLAIN_TEMPLATE.format(
            context=context,
            path_summary=path_summary,
            decision=decision,
        )
        if question:
            prompt = f"User question: {question}\n\n{prompt}"

        with self.client.messages.stream(
            model=self.model,
            max_tokens=512,
            system=_EXPLAIN_SYSTEM,
            messages=[{"role": "user", "content": prompt}],
        ) as stream:
            response = stream.get_final_message()

        return next(b.text for b in response.content if b.type == "text")

    def _log(self, result: DecisionResult):
        self.db.execute(
            "INSERT INTO decision_log "
            "(id, question, context, decision, decision_path, evidence, explanation, logged_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (
                result.id,
                result.question,
                self.db.to_json(result.context),
                result.decision,
                self.db.to_json([n.model_dump() for n in result.decision_path]),
                self.db.to_json([e.model_dump() for e in result.evidence]),
                result.explanation,
                result.logged_at.isoformat(),
            ),
        )
        self.db.commit()
