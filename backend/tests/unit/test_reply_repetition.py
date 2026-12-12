"""An NPC must not parrot its own earlier answer or the prompt's placeholder text."""

from __future__ import annotations

import json
from datetime import datetime, timezone

import pytest

from shared.contracts.dialogue import DialogueMessage, DialogueRequest
from src.llm.few_shot_examples import FEW_SHOT_EXAMPLES
from src.llm.reply_checks import check_reply
from src.llm.service import InterrogationService

REPEATED = "repeats a previous answer or phrasing"
FIRST_ANSWER = "I was at home that night, playing the piano until very late."
FRESH_ANSWER = "No one, detective. I was alone with my music."


@pytest.mark.parametrize("reply", [
    FIRST_ANSWER,
    FIRST_ANSWER + " I have nothing more to add about that evening, detective.",
])
def test_repeating_an_earlier_answer_is_rejected(reply):
    assert REPEATED in check_reply(reply, previous_replies=[FIRST_ANSWER])


def test_fresh_answer_passes():
    assert check_reply(FRESH_ANSWER, previous_replies=[FIRST_ANSWER]) == []


@pytest.mark.parametrize("reply", [
    *(example["assistant_output"]["content"] for example in FEW_SHOT_EXAMPLES),
    "Your in-character response as a string",                    # the prompt's JSON schema
    "Brief in-character deflection stating you do not know.",    # reworded: no angle brackets
])
def test_copying_a_prompt_placeholder_is_rejected(reply):
    assert "copies the format example instead of answering" in check_reply(reply)


class ScriptedEngine:
    """Returns one scripted reply per call."""

    config = type("Config", (), {"model_name": "scripted"})()

    def __init__(self, *contents: str) -> None:
        self.contents = list(contents)
        self.prompts: list[str] = []

    def stream_generate(self, prompt, **kwargs):
        self.prompts.append(prompt)
        text = json.dumps({"content": self.contents.pop(0), "cited_fact_ids": [], "cited_clue_ids": []})
        yield {"type": "token", "token": text, "ttft_ms": 1.0}
        yield {"type": "complete", "text": text, "truncated": False, "metrics": {}}


def test_repeated_answer_is_retried_with_the_old_line_banned():
    history = tuple(
        DialogueMessage(
            message_id=f"m{number}", session_id="dlg_suspect_001", case_id="case_001",
            speaker_type=speaker, speaker_id="suspect_001" if speaker == "suspect" else None,
            content=content, sequence_number=number, created_at=datetime.now(timezone.utc),
        )
        for number, (speaker, content) in enumerate(
            [("player", "Where were you that night?"), ("suspect", FIRST_ANSWER)], start=1
        )
    )
    request = DialogueRequest(
        request_id="req_repeat", case_id="case_001", suspect_id="suspect_001",
        player_message="Did anyone see you there?", authorized_fact_ids=(), dialogue_history=history,
    )
    engine = ScriptedEngine(FIRST_ANSWER, FRESH_ANSWER)
    result = InterrogationService(engine=engine).generate_reply(request, revision=0)

    assert result.draft.content == FRESH_ANSWER
    assert result.is_fallback is False and result.attempts == 2
    banned = "Do NOT repeat, copy, or closely paraphrase any of these replies:"
    assert banned not in engine.prompts[0]
    assert FIRST_ANSWER in engine.prompts[1].split(banned)[1]
