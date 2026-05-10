"""LLM prompt builder + structured response parser for L2 cache entries."""
from __future__ import annotations

import json
from dataclasses import dataclass

from pydantic import BaseModel

from repolens.constants import ROLE_TAGS, SIDE_EFFECTS

_PROMPT_TEMPLATE = """\
Summarize this code symbol in JSON. Use ONLY the closed-enum values listed below
for `role_tags` and `side_effects`. If nothing fits, return an empty array — do
not invent new tags.

ROLE_TAGS (pick 0-3 that best describe the symbol's role):
{role_tags_list}

SIDE_EFFECTS (pick 0-3 that describe what the symbol touches):
{side_effects_list}

Symbol: {qualified_name}
Kind: {kind}
File: {file_path}
Signature: {signature}
Body:
{body_text}

Respond with ONLY a JSON object, no prose, with this exact shape:
{{
  "summary": "<one sentence, ~20 words, what this symbol does>",
  "role_tags": ["..."],
  "side_effects": ["..."],
  "confidence": <float 0..1, your confidence in this summary>
}}
"""


@dataclass(frozen=True)
class PromptInputs:
    qualified_name: str
    kind: str
    signature: str | None
    body_text: str | None
    file_path: str


class L2Generation(BaseModel):
    summary: str
    role_tags: list[str]
    side_effects: list[str]
    confidence: float


def build_prompt(inputs: PromptInputs) -> str:
    """Render the prompt for the LLM."""
    role_list = "\n".join(f"  - {t}" for t in sorted(ROLE_TAGS))
    se_list = "\n".join(f"  - {t}" for t in sorted(SIDE_EFFECTS))
    return _PROMPT_TEMPLATE.format(
        role_tags_list=role_list,
        side_effects_list=se_list,
        qualified_name=inputs.qualified_name,
        kind=inputs.kind,
        file_path=inputs.file_path,
        signature=inputs.signature or "(no signature)",
        body_text=(inputs.body_text or "(body not available)")[:4000],
    )


def parse_response(raw: str) -> L2Generation:
    """Parse the LLM's JSON response, dropping unknown tags and clamping confidence.

    Raises ValueError on malformed JSON or missing required `summary`.
    """
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as e:
        raise ValueError(f"non-json response: {e}") from e
    if not isinstance(data, dict):
        raise ValueError(f"expected JSON object, got {type(data).__name__}")
    if "summary" not in data or not isinstance(data["summary"], str):
        raise ValueError("missing or non-string `summary`")

    role_tags_in = data.get("role_tags") or []
    if not isinstance(role_tags_in, list):
        role_tags_in = []
    role_tags = [t for t in role_tags_in if isinstance(t, str) and t in ROLE_TAGS]

    side_effects_in = data.get("side_effects") or []
    if not isinstance(side_effects_in, list):
        side_effects_in = []
    side_effects = [t for t in side_effects_in if isinstance(t, str) and t in SIDE_EFFECTS]

    confidence_raw = data.get("confidence", 0.5)
    try:
        confidence = max(0.0, min(1.0, float(confidence_raw)))
    except (TypeError, ValueError):
        confidence = 0.5

    return L2Generation(
        summary=data["summary"].strip(),
        role_tags=role_tags,
        side_effects=side_effects,
        confidence=confidence,
    )
