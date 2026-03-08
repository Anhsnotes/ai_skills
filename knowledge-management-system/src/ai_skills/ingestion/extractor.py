"""Use Claude (structured outputs) to extract business objects and rules from text chunks."""

from __future__ import annotations

import anthropic

from ..models.types import ExtractionResult

_SYSTEM = """\
You are an expert regulatory analyst specialised in extracting structured knowledge from compliance \
and policy documents.

Given a text excerpt, identify:
1. **Business objects** — domain entities with measurable attributes (thresholds, ratios, limits, \
categories, classifications, timelines).  Examples: "Capital Requirement", "Risk Category", \
"Exposure Limit".
2. **Decision rules** — explicit or implicit if/else logic.  Each rule must have:
   - A clear testable condition (something that can be evaluated against known values)
   - An outcome when the condition is met

Guidelines:
- Only extract rules that are clearly stated in the text; do not infer.
- Use snake_case field names in conditions (e.g. capital_ratio, customer_risk_level).
- Numeric thresholds must be in base units (e.g. 0.08 not 8% for a ratio).
- Set verbatim_text to the exact sentence(s) the rule is derived from.
- If a passage contains no extractable rules or objects, return empty lists.
"""

_USER_TEMPLATE = """\
Extract business objects and decision rules from the following text.

--- TEXT START ---
{text}
--- TEXT END ---
"""


def extract_from_chunk(
    client: anthropic.Anthropic,
    model: str,
    text: str,
) -> ExtractionResult:
    """Call Claude to extract business objects and rules from a single text chunk."""
    response = client.messages.parse(
        model=model,
        max_tokens=4096,
        thinking={"type": "adaptive"},
        system=_SYSTEM,
        messages=[{"role": "user", "content": _USER_TEMPLATE.format(text=text)}],
        output_format=ExtractionResult,
    )
    return response.parsed_output
