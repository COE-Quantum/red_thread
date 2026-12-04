"""Compact few-shot examples for structured, grounded suspect replies.

Examples demonstrate output shape only. They are deliberately not about the case
and fit no suspect, because a small model copies example sentences word for word.
``fact_000`` is a placeholder that no case uses, so a copied citation is dropped.
"""

from __future__ import annotations

import json
from typing import Any

FEW_SHOT_EXAMPLES: list[dict[str, Any]] = [
    {
        "player_question": "How do you get to work?",
        "authorized_context": (
            "Illustrative authorized fact: fact_000 — the speaker commutes by train."
        ),
        "assistant_output": {
            "content": "By train. It's quicker than the roads.",
            "cited_fact_ids": ["fact_000"],
            "cited_clue_ids": [],
        },
    },
    {
        "player_question": "What colour was the delivery van?",
        "authorized_context": (
            "No authorized fact or clue mentions a delivery van."
        ),
        "assistant_output": {
            "content": "I never noticed any van. I won't guess.",
            "cited_fact_ids": [],
            "cited_clue_ids": [],
        },
    },
]


def render_few_shot_examples() -> str:
    """Renders few-shot examples as clean, readable prompt text."""
    blocks: list[str] = [
        "These examples show the JSON format only. They are not about this case: "
        "never reuse their wording or details."
    ]
    for index, example in enumerate(FEW_SHOT_EXAMPLES, start=1):
        blocks.append(
            f"EXAMPLE {index}\n"
            f"Player question: {example['player_question']}\n"
            f"Authorized context: {example['authorized_context']}\n"
            "Correct JSON response:\n"
            + json.dumps(example["assistant_output"], ensure_ascii=False)
        )
    return "\n\n".join(blocks)
