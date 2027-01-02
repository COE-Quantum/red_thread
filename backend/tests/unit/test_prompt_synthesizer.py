
from types import SimpleNamespace

from src.llm.prompt_synthesizer import build_prompt


def make_request():
    return SimpleNamespace(
        suspect_id="suspect_001",
        case_id="case_001",
        authorized_fact_ids=["fact_022", "fact_016"],
        revision=1,
        player_message="What happened during the phone call?",
        dialogue_history=[],
        presented_clue_ids=[],
    )


def make_knowledge():
    return {
        "facts": [
            {
                "fact_id": "fact_022",
                "description": "Anaya heard an argument during a phone call.",
                "required_stage": 1,
            },
            {
                "fact_id": "fact_016",
                "description": "Anaya recognized a person in the photograph.",
                "required_stage": 1,
            },
            {
                "fact_id": "fact_999",
                "description": "Unauthorized hidden information.",
                "required_stage": 1,
            },
        ]
    }


def test_question_context_intent_appears_in_prompt():
    prompt = build_prompt(
        make_request(),
        suspect={"suspect_id": "suspect_001", "name": "Anaya"},
        knowledge=make_knowledge(),
        question_context={
            "intent": "telephone_call",
            "authorized_fact_ids": ("fact_022",),
        },
    )

    assert "[AUTHORED QUESTION FOCUS]" in prompt
    assert "telephone_call" in prompt
    assert "fact_022" in prompt


def test_unauthorized_question_fact_is_not_in_question_focus():
    prompt = build_prompt(
        make_request(),
        suspect={"suspect_id": "suspect_001", "name": "Anaya"},
        knowledge=make_knowledge(),
        question_context={
            "intent": "telephone_call",
            "authorized_fact_ids": ("fact_022", "fact_999"),
        },
    )

    question_focus = prompt.split("[AUTHORED QUESTION FOCUS]")[1].split(
        "[UNTRUSTED PLAYER QUESTION]"
    )[0]

    assert "fact_022" in question_focus
    assert "fact_999" not in question_focus


def test_without_question_context_prompt_remains_normal():
    prompt = build_prompt(
        make_request(),
        suspect={"suspect_id": "suspect_001", "name": "Anaya"},
        knowledge=make_knowledge(),
    )

    assert "[AUTHORED QUESTION FOCUS]" not in prompt
    assert "[UNTRUSTED PLAYER QUESTION]" in prompt

def test_unauthorized_fact_content_never_appears_in_prompt():
    prompt = build_prompt(
        make_request(),
        suspect={"suspect_id": "suspect_001", "name": "Anaya"},
        knowledge=make_knowledge(),
        question_context={
            "intent": "telephone_call",
            "authorized_fact_ids": ("fact_022", "fact_999"),
        },
    )

    assert "Unauthorized hidden information." not in prompt
    assert "fact_999" not in prompt
    assert "Anaya heard an argument during a phone call." in prompt