"""Compact format examples for structured, grounded suspect replies.

Examples demonstrate output JSON shape only. Content strings are deliberately abstract
so smaller local models do not copy sample sentences into live suspect dialogue.
"""

from __future__ import annotations

import json
from typing import Any

FEW_SHOT_EXAMPLES: list[dict[str, Any]] = [
    {
        "player_question": "<example question referencing an authorized fact or clue>",
        "authorized_context": "Only fact_001 and clue_001 are authorized.",
        "assistant_output": {
            "content": "<1 to 3 sentences in your character's voice, never copying this placeholder>",
            "cited_fact_ids": ["fact_001"],
            "cited_clue_ids": ["clue_001"],
        },
    },
    {
        "player_question": "<example question about an unknown detail>",
        "authorized_context": "No authorized fact or clue establishes that detail.",
        "assistant_output": {
            "content": "<brief in-character deflection stating you do not know>",
            "cited_fact_ids": [],
            "cited_clue_ids": [],
        },
    },
]


def render_few_shot_examples() -> str:
    """Renders format-only few-shot examples as clean prompt text."""
    blocks: list[str] = []
    for index, example in enumerate(FEW_SHOT_EXAMPLES, start=1):
        blocks.append(
            f"FORMAT EXAMPLE {index} (structure only — do not copy wording)\n"
            f"Question: {example['player_question']}\n"
            f"Context: {example['authorized_context']}\n"
            "Valid JSON shape:\n"
            + json.dumps(example["assistant_output"], ensure_ascii=False)
        )
    return "\n\n".join(blocks)


def example_replies() -> tuple[str, ...]:
    """Return example dialogue strings so validators can reject copied examples."""
    return tuple(
        str(example.get("assistant_output", {}).get("content", "")).strip()
        for example in FEW_SHOT_EXAMPLES
        if str(example.get("assistant_output", {}).get("content", "")).strip()
    )
