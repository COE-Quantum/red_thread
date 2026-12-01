"""Replies must not copy the prompt's format examples or parrot the NPC's own earlier answer.

Seen live with qwen2.5:3b: every suspect (even ones it does not fit) answered with the
example line "I remember the rhythm of footsteps...", and follow-ups repeated the first
answer word for word.
"""

from __future__ import annotations

import json
import unittest
from datetime import datetime, timezone
from typing import Any, Iterator

from shared.contracts.dialogue import DialogueMessage, DialogueRequest
from shared.contracts.suspect import Suspect
from src.llm.few_shot_examples import FEW_SHOT_EXAMPLES, example_replies
from src.llm.prompt_synthesizer import build_prompt
from src.llm.reply_checks import check_reply
from src.llm.service import InterrogationService

EXAMPLE_LINE = FEW_SHOT_EXAMPLES[0]["assistant_output"]["content"]
FIRST_ANSWER = "I was at home that night, playing the piano until very late."


def _msg(seq: int, speaker: str, content: str) -> DialogueMessage:
    return DialogueMessage(
        message_id=f"m{seq}", session_id="dlg_suspect_001", case_id="case_001",
        speaker_type=speaker, speaker_id="suspect_001" if speaker == "suspect" else None,
        content=content, sequence_number=seq, created_at=datetime.now(timezone.utc),
    )


def _request(history=()) -> DialogueRequest:
    return DialogueRequest(
        request_id="req_copy", case_id="case_001", suspect_id="suspect_001",
        player_message="Did anyone see you there?", authorized_fact_ids=("fact_001",),
        dialogue_history=tuple(history),
    )


SUSPECT = Suspect(
    suspect_id="suspect_001", name="Anaya Kapoor", occupation="Musician",
    background="A blind musician.", public_description="Composed.",
    relationship_to_victim="Acquaintance.", speech_style="Measured.", age=29,
    personality_traits=("guarded",),
)
KNOWLEDGE = {"facts": [{"fact_id": "fact_001", "reveal_level": 0, "statement": "Anaya is a musician."}]}
HISTORY = (_msg(1, "player", "Where were you that night?"), _msg(2, "suspect", FIRST_ANSWER))


class ScriptedEngine:
    """Returns one scripted reply per call."""

    def __init__(self, *contents: str) -> None:
        self.contents = list(contents)
        self.prompts: list[str] = []
        self.config = type("Config", (), {"model_name": "fake"})()

    def stream_generate(self, prompt: str, **kwargs: Any) -> Iterator[dict[str, Any]]:
        self.prompts.append(prompt)
        text = json.dumps({"content": self.contents.pop(0), "cited_fact_ids": [], "cited_clue_ids": []})
        yield {"type": "token", "token": text, "ttft_ms": 1.0}
        yield {"type": "complete", "text": text, "truncated": False, "metrics": {}}


def _prompt_data():
    return InterrogationService(engine=ScriptedEngine())._prepare_request_data(_request(HISTORY), 0)


def _reply(engine, history=HISTORY):
    return InterrogationService(engine=engine).generate_reply(
        _request(history), suspect=SUSPECT, knowledge=KNOWLEDGE
    )


class ExampleTextTests(unittest.TestCase):
    def test_examples_are_not_about_this_case(self):
        # The old examples used a real clue (clue_006) and the blind musician's voice, so the
        # model treated them as case material.
        text = json.dumps(FEW_SHOT_EXAMPLES).lower()
        for word in ("clue_006", "footsteps", "9:40"):
            self.assertNotIn(word, text)

    def test_examples_come_before_the_conversation(self):
        prompt = build_prompt(_prompt_data(), suspect=SUSPECT, knowledge=KNOWLEDGE)
        self.assertLess(prompt.index("EXAMPLE 1"), prompt.index("[DIALOGUE HISTORY"))
        self.assertLess(prompt.index("EXAMPLE 1"), prompt.index("<player_question>"))

    def test_prompt_forbids_copying_and_repeating(self):
        prompt = build_prompt(_prompt_data(), suspect=SUSPECT, knowledge=KNOWLEDGE).lower()
        self.assertIn("never copy the wording of the examples", prompt)
        self.assertIn("do not repeat your earlier answers", prompt)


class CheckReplyTests(unittest.TestCase):
    def test_copying_an_example_is_rejected(self):
        self.assertIn("copies a format example", check_reply(EXAMPLE_LINE))

    def test_repeating_own_previous_answer_is_flagged(self):
        problems = check_reply(FIRST_ANSWER, previous_replies=[FIRST_ANSWER])
        self.assertIn("repeats an earlier answer", problems)

    def test_previous_answer_with_a_sentence_added_is_a_repeat(self):
        padded = FIRST_ANSWER + " I have nothing more to add about that evening, detective, truly nothing."
        self.assertIn("repeats an earlier answer", check_reply(padded, previous_replies=[FIRST_ANSWER]))

    def test_fresh_answer_passes(self):
        reply = "No one, detective. I was alone with my music."
        self.assertEqual(check_reply(reply, previous_replies=[FIRST_ANSWER]), [])
        self.assertTrue(example_replies())


class ServiceRetryTests(unittest.TestCase):
    def test_example_copy_is_retried(self):
        engine = ScriptedEngine(EXAMPLE_LINE, "No one saw me, detective.")
        result = _reply(engine)
        self.assertFalse(result.is_fallback)
        self.assertEqual(result.draft.content, "No one saw me, detective.")
        self.assertIn("previous answer was rejected", engine.prompts[1])

    def test_repeat_is_retried(self):
        engine = ScriptedEngine(FIRST_ANSWER, "No one saw me, detective.")
        result = _reply(engine)
        self.assertEqual(result.draft.content, "No one saw me, detective.")
        self.assertEqual(result.attempts, 2)

    def test_retry_after_repeat_ends_with_note_quoting_the_repeated_line(self):
        # Live test: a note in the middle of the prompt was ignored 3/3 times; a note at the
        # end, quoting the line, got a new answer 3/3 times.
        engine = ScriptedEngine(FIRST_ANSWER, "No one saw me, detective.")
        _reply(engine)
        retry = engine.prompts[1]
        note = retry.index("You already said:")
        self.assertIn(FIRST_ANSWER, retry[note:])
        self.assertGreater(note, retry.index("<player_question>"))
        self.assertNotIn("You already said:", engine.prompts[0])

    def test_repeat_on_last_attempt_is_kept_instead_of_fallback(self):
        # Repeating yourself is poor, but a canned "I'd rather not speak" line is worse.
        engine = ScriptedEngine(FIRST_ANSWER, FIRST_ANSWER)
        result = _reply(engine)
        self.assertFalse(result.is_fallback)
        self.assertEqual(result.draft.content, FIRST_ANSWER)

    def test_example_copy_on_every_attempt_falls_back(self):
        engine = ScriptedEngine(EXAMPLE_LINE, EXAMPLE_LINE)
        self.assertTrue(_reply(engine).is_fallback)


if __name__ == "__main__":
    unittest.main()
