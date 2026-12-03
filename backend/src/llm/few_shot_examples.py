"""Compact few-shot examples that show the JSON reply format and how to cite IDs.

The examples are deliberately about an unrelated, made-up situation (a bakery) with IDs
that no case uses. Small models copy example wording verbatim, so an example that sounded
like a real suspect (the old "rhythm of footsteps" line citing the real clue_006) ended up
as every suspect's answer. ``reply_checks`` also rejects replies that copy these lines.
"""

from __future__ import annotations

import json
from typing import Any

FEW_SHOT_EXAMPLES: list[dict[str, Any]] = [
    {
        "player_question": "When did you leave the shop?",
        "authorized_context": "fact_901 (illustrative): the speaker closed the bakery at 8 PM.",
        "assistant_output": {
            "content": "I locked the bakery door at eight, same as every evening.",
            "cited_fact_ids": ["fact_901"],
            "cited_clue_ids": [],
        },
    },
    {
        "player_question": "What was the delivery driver wearing?",
        "authorized_context": "No supplied fact or clue mentions the driver's clothes.",
        "assistant_output": {
            "content": "Clothes were the last thing on my mind with the ovens running, so I honestly couldn't say.",
            "cited_fact_ids": [],
            "cited_clue_ids": [],
        },
    },
]


def example_replies() -> tuple[str, ...]:
    """The example reply lines, so a reply that copies one can be rejected."""
    return tuple(example["assistant_output"]["content"] for example in FEW_SHOT_EXAMPLES)


def render_few_shot_examples() -> str:
    """Renders few-shot examples as clean, readable prompt text."""
    blocks: list[str] = []
    for index, example in enumerate(FEW_SHOT_EXAMPLES, start=1):
        blocks.append(
            f"EXAMPLE {index}\n"
            f"Player question: {example['player_question']}\n"
            f"Supplied context: {example['authorized_context']}\n"
            "Correct JSON response:\n"
            + json.dumps(example["assistant_output"], ensure_ascii=False)
        )
    return "\n\n".join(blocks)
