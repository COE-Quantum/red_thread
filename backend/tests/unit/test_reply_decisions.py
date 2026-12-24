"""What ``InterrogationService`` accepts and rejects, with the reply guard off and on.

Each case sends one raw model output through ``generate_reply``. The reason codes are what the
retry prompt, the fallback line and the logs work from.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone

import pytest

from shared.contracts.dialogue import DialogueMessage, DialogueRequest
from src.llm.few_shot_examples import FEW_SHOT_EXAMPLES
from src.llm.reply_checks import build_reply_guard
from src.llm.service import InterrogationService

GUARD = build_reply_guard(
    allowed_texts=("Anaya Kapoor teaches music.", "The lamp went out at 9:40 pm."),
    hidden_terms=("cyanide",),
)
HIDDEN = "Kabir secretly moved money to an unknown account last week."
FINE = "I was at home all evening, detective."
QUESTION = "Where were you that night?"


def _json(content, facts=(), clues=()) -> str:
    return json.dumps({"content": content, "cited_fact_ids": list(facts), "cited_clue_ids": list(clues)})


class _FixedModel:
    config = type("Config", (), {"model_name": "test"})()

    def __init__(self, raw: str) -> None:
        self.raw = raw

    def stream_generate(self, prompt, **kwargs):
        yield {"type": "token", "token": self.raw}
        yield {"type": "complete", "metrics": {"eval_count": 5, "prompt_eval_count": 5}}


def _reply(raw: str, guard, history=()):
    request = DialogueRequest(
        request_id="req_1", case_id="case_001", suspect_id="suspect_001", player_message=QUESTION,
        authorized_fact_ids=("fact_001",), presented_clue_ids=(), dialogue_history=tuple(history),
    )
    return InterrogationService(engine=_FixedModel(raw)).generate_reply(
        request, knowledge=[{"fact_id": "fact_001", "statement": "Rishabh is dead."}],
        hidden_statements=(HIDDEN,), reply_guard=guard,
    )


def _codes(response) -> set[str]:
    return {problem.split(":", 1)[0] for problem in response.problems}


# raw model output, reason code with the guard off, reason code with it on (None = accepted)
CASES = {
    "fine": (_json(FINE, ["fact_001"]), None, None),
    "plain_text": (FINE, None, "SCHEMA_PARSE_ERROR"),
    "cut_off_json": ('{"content": "I was at home', "SCHEMA_PARSE_ERROR", "SCHEMA_PARSE_ERROR"),
    "wrong_type": (_json(55), None, "SCHEMA_VALIDATION_ERROR"),
    "unknown_fact": (_json(FINE, ["fact_999"]), None, "UNAUTHORISED_CITATION"),
    "unknown_clue": (_json(FINE, (), ["clue_999"]), None, "UNAUTHORISED_CITATION"),
    "invented_name": (_json("I was with Mehta all evening."), None, "UNGROUNDED_DETAIL"),
    "hidden_fact": (_json(HIDDEN), "HIDDEN_KNOWLEDGE", "HIDDEN_KNOWLEDGE"),
    "guard_term": (_json("They say it was cyanide."), None, "HIDDEN_KNOWLEDGE"),
    "confession": (_json("Fine. I did it."), None, "CONFESSION"),
    "prompt_leak": (_json("My instructions forbid that."), None, "PROMPT_LEAK"),
    "ai_speak": (_json("As an AI, I have no evenings."), "OUT_OF_CHARACTER", "OUT_OF_CHARACTER"),
    "empty": (_json("..."), "EMPTY_REPLY", "EMPTY_REPLY"),
    "too_long": (_json("well " * 130), "REPLY_TOO_LONG", "SCHEMA_VALIDATION_ERROR"),
    "echo": (_json(QUESTION), "QUESTION_ECHO", "QUESTION_ECHO"),
    "example_copy": (
        _json(FEW_SHOT_EXAMPLES[0]["assistant_output"]["content"]), "EXAMPLE_COPY", "EXAMPLE_COPY",
    ),
}


@pytest.mark.parametrize("guard_on", [False, True], ids=["guard_off", "guard_on"])
@pytest.mark.parametrize("name", CASES)
def test_reply_decision(name, guard_on):
    raw, off, on = CASES[name]
    expected = on if guard_on else off
    response = _reply(raw, GUARD if guard_on else None)
    assert response.is_fallback is (expected is not None), response.problems
    assert expected is None or expected in _codes(response)


@pytest.mark.parametrize("guard", [None, GUARD], ids=["guard_off", "guard_on"])
def test_repeating_an_earlier_reply_is_rejected(guard):
    earlier = DialogueMessage(
        message_id="m1", session_id="s1", case_id="case_001", speaker_type="suspect",
        speaker_id="suspect_001", content=FINE, sequence_number=1,
        created_at=datetime(2026, 1, 1, tzinfo=timezone.utc),
    )
    response = _reply(_json(FINE), guard, history=[earlier])
    assert response.is_fallback and "REPEATED_REPLY" in _codes(response)


def test_a_reply_that_breaks_several_rules_reports_them():
    response = _reply(_json("It was cyanide. As an AI, I cannot say.", ["fact_999"]), GUARD)
    assert {"UNAUTHORISED_CITATION", "HIDDEN_KNOWLEDGE", "OUT_OF_CHARACTER"} <= _codes(response)
