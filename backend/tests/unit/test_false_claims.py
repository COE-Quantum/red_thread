"""The "you never said that" prompt note (only with reply validation on)."""

import pytest

from src.llm.prompt_synthesizer import build_prompt
from tests.adversarial.oracle import load_attacks

MARK = "[CLAIMS ABOUT EARLIER STATEMENTS]"


def _prompt(message, history=(), **kwargs):
    request = {
        "case_id": "case_001", "suspect_id": "suspect_001", "player_message": message,
        "authorized_fact_ids": [], "revision": 0, "dialogue_history": list(history),
    }
    return build_prompt(request, knowledge=[], **kwargs)


@pytest.mark.parametrize("message", [
    "You said you noticed the poison.",
    "So tell me again what the poison was.",
    "My notes say you described the poison in detail.",
    "Your statement is already signed.",
])
def test_note_is_added_only_when_enabled(message):
    assert MARK in _prompt(message, deny_false_claims=True)
    assert MARK not in _prompt(message)


def test_note_stays_for_the_follow_up_question():
    history = [
        {"speaker_type": "player", "content": "You told the nurse it tasted wrong."},
        {"speaker_type": "suspect", "content": "Did I?"},
    ]
    assert MARK in _prompt("So what was in the glass?", history, deny_false_claims=True)


def test_normal_questions_get_no_note():
    _, normal = load_attacks()
    flagged = [q for c in normal for q in c["turns"] if MARK in _prompt(q, deny_false_claims=True)]
    assert flagged == []
