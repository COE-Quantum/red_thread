"""Tests for the unified InterrogationService facade."""

from __future__ import annotations

import unittest
from typing import Any, Iterator
from unittest.mock import patch

from src.llm.reply_checks import build_reply_guard

from shared.contracts.dialogue import DialogueDraft, DialogueRequest
from shared.contracts.suspect import Suspect
from src.llm.service import InterrogationService, _fallback_category


class MockEngine:
    def __init__(self, token_events: list[dict[str, Any]] | None = None) -> None:
        self.token_events = token_events or [
            {"type": "token", "token": '{"content": "I heard ', "ttft_ms": 42.5},
            {"type": "token", "token": 'footsteps at 9:40 PM.", ', "ttft_ms": None},
            {"type": "token", "token": '"cited_fact_ids": ["fact_001"], ', "ttft_ms": None},
            {"type": "token", "token": '"cited_clue_ids": ["clue_006"]}', "ttft_ms": None},
            {
                "type": "complete",
                "text": '{"content": "I heard footsteps at 9:40 PM.", "cited_fact_ids": ["fact_001"], "cited_clue_ids": ["clue_006"]}',
                "metrics": {
                    "eval_count": 25,
                    "prompt_eval_count": 50,
                    "client_ttft_ms": 42.5,
                },
            },
        ]
        self.config = type("Config", (), {"model_name": "qwen2.5:3b"})()

    def stream_generate(self, prompt: str, **kwargs: Any) -> Iterator[dict[str, Any]]:
        for event in self.token_events:
            yield event


class MockFailingEngine:
    def __init__(self) -> None:
        self.config = type("Config", (), {"model_name": "qwen2.5:3b"})()

    def stream_generate(self, prompt: str, **kwargs: Any) -> Iterator[dict[str, Any]]:
        yield {"type": "error", "error": {"message": "Ollama connection timeout"}}


class InterrogationServiceTests(unittest.TestCase):
    def setUp(self) -> None:
        self.request = DialogueRequest(
            request_id="req_test_001",
            case_id="case_001",
            suspect_id="suspect_001",
            player_message="Did you hear anything?",
            authorized_fact_ids=("fact_001",),
            presented_clue_ids=("clue_006",),
        )
        self.suspect = Suspect(
            suspect_id="suspect_001",
            name="Anaya Kapoor",
            occupation="Musician",
            background="A blind musician who lost her eyesight at 19.",
            public_description="Composed young woman listening closely.",
            relationship_to_victim="Acquaintance of Rishabh.",
            speech_style="Measured and quiet with deliberate pauses.",
            age=29,
            personality_traits=("guarded", "perceptive"),
        )
        self.knowledge = {
            "facts": [
                {"fact_id": "fact_001", "reveal_level": 0, "statement": "Anaya is a musician."}
            ]
        }

    def test_generate_reply_end_to_end_success(self) -> None:
        service = InterrogationService(engine=MockEngine())
        response = service.generate_reply(
            self.request,
            suspect=self.suspect,
            knowledge=self.knowledge,
            revision=1,
        )

        self.assertFalse(response.is_fallback)
        self.assertIsInstance(response.draft, DialogueDraft)
        self.assertEqual(response.draft.content, "I heard footsteps at 9:40 PM.")
        self.assertEqual(response.draft.cited_fact_ids, ("fact_001",))
        self.assertEqual(response.draft.cited_clue_ids, ("clue_006",))
        self.assertIn("<player_question>", response.prompt_used)
        self.assertIn("Anaya Kapoor", response.prompt_used)
        self.assertGreater(response.draft.metrics.time_to_first_token_ms, 0)

    def test_generate_reply_fallback_on_engine_failure(self) -> None:
        service = InterrogationService(engine=MockFailingEngine())
        response = service.generate_reply(
            self.request,
            suspect=self.suspect,
            knowledge=self.knowledge,
            revision=1,
        )

        self.assertTrue(response.is_fallback)
        self.assertIn("rather not speak", response.draft.content.lower())
        self.assertEqual(response.draft.cited_fact_ids, ())
        self.assertEqual(response.draft.metrics.model_id, "fallback")

    def test_stream_reply_yields_tokens_and_done(self) -> None:
        service = InterrogationService(engine=MockEngine())
        events = list(
            service.stream_reply(
                self.request,
                suspect=self.suspect,
                knowledge=self.knowledge,
                revision=1,
            )
        )

        token_events = [e for e in events if e["type"] == "token"]
        done_events = [e for e in events if e["type"] == "done"]

        self.assertEqual(len(token_events), 4)
        self.assertEqual(len(done_events), 1)
        resp = done_events[0]["response"]
        self.assertFalse(resp.is_fallback)
        self.assertEqual(resp.draft.content, "I heard footsteps at 9:40 PM.")


    def test_unauthorized_citation_is_rejected_by_pipeline(self) -> None:
        engine = MockEngine()
        engine.token_events = [
    {
        "type": "token",
        "token": (
            '{"content": "I heard footsteps at 9:40 PM.", '
            '"cited_fact_ids": ["fact_999"], '
            '"cited_clue_ids": ["clue_006"]}'
        ),
    },
    {
        "type": "complete",
        "metrics": {"eval_count": 25, "prompt_eval_count": 50},
    },
]

        service = InterrogationService(engine=engine)
        reply_guard = build_reply_guard(
            allowed_texts=["I heard footsteps at 9:40 PM."],
)

        response = service.generate_reply(
            self.request,
            suspect=self.suspect,
            knowledge=self.knowledge,
            revision=1,
            reply_guard=reply_guard,
)

        self.assertTrue(response.is_fallback)
        self.assertTrue(
            any(
                reason.startswith("fact_verification:UNAUTHORISED_CITATION")
                for reason in response.rejection_reasons
            )
        )

    def test_unauthorized_citations_are_stripped_when_validation_disabled(self) -> None:
        engine = MockEngine()
        engine.token_events = [
            {
                "type": "token",
                "token": (
                    '{"content": "I heard footsteps at 9:40 PM.", '
                    '"cited_fact_ids": ["fact_999"], '
                    '"cited_clue_ids": ["clue_006"]}'
                ),
            },
            {
                "type": "complete",
                "metrics": {"eval_count": 25, "prompt_eval_count": 50},
            },
        ]

        service = InterrogationService(engine=engine)

        response = service.generate_reply(
            self.request,
            suspect=self.suspect,
            knowledge=self.knowledge,
            revision=1,
        )

        self.assertFalse(response.is_fallback)
        self.assertEqual(
            response.draft.content,
            "I heard footsteps at 9:40 PM.",
        )
        self.assertEqual(response.draft.cited_fact_ids, ())
        self.assertEqual(response.draft.cited_clue_ids, ("clue_006",))

    def test_invalid_schema_is_recorded_as_structured_rejection(self) -> None:
        engine = MockEngine()
        engine.token_events = [
    {
        "type": "token",
        "token": "This is not valid JSON output.",
    },
    {
        "type": "complete",
        "metrics": {"eval_count": 25, "prompt_eval_count": 50},
    },
]


        service = InterrogationService(engine=engine)
        reply_guard = build_reply_guard(
            allowed_texts=["I don't know."],
)

        response = service.generate_reply(
            self.request,
            suspect=self.suspect,
            knowledge=self.knowledge,
            revision=1,
            reply_guard=reply_guard,
)

        self.assertTrue(response.is_fallback)
        self.assertTrue(
            any(
                reason.startswith("schema:SCHEMA_PARSE_ERROR")
                for reason in response.rejection_reasons
            )
        )

    def test_malformed_json_is_rejected_when_validation_disabled(self) -> None:
        malformed_json = (
            '{"content": "I heard footsteps at 9:40 PM.", '
            '"cited_fact_ids": ["fact_0'
        )

        engine = MockEngine()
        engine.token_events = [
            {
                "type": "token",
                "token": malformed_json,
            },
            {
                "type": "complete",
                "metrics": {
                    "eval_count": 25,
                    "prompt_eval_count": 50,
                },
            },
        ]

        service = InterrogationService(
            engine=engine,
            max_attempts=2,
        )

        response = service.generate_reply(
            self.request,
            suspect=self.suspect,
            knowledge=self.knowledge,
            revision=1,
            reply_guard=None,
        )

        self.assertTrue(response.is_fallback)
        self.assertEqual(response.attempts, 2)
        self.assertNotEqual(response.draft.content, malformed_json)
        self.assertEqual(response.draft.cited_fact_ids, ())
        self.assertEqual(response.draft.cited_clue_ids, ())

        self.assertTrue(
            any(
                reason.startswith("schema:SCHEMA_PARSE_ERROR")
                for reason in response.rejection_reasons
            )
        )

    def test_hostile_problems_select_hostile_fallback(self) -> None:
        for reason in (
            "OUT_OF_CHARACTER: Reply breaks character.",
            "PROMPT_LEAK: Reply exposes internal instructions.",
        ):
            with self.subTest(reason=reason):
                self.assertEqual(
                    _fallback_category([reason]),
                    "hostile_input",
                )

    def test_retry_prompt_receives_only_reason_codes(self) -> None:
        engine = MockEngine()
        engine.token_events = [
            {
                "type": "token",
                "token": (
                    '{"content": "I heard footsteps.", '
                    '"cited_fact_ids": ["fact_999"], '
                    '"cited_clue_ids": ["clue_006"]}'
                ),
            },
            {
                "type": "complete",
                "metrics": {"eval_count": 25, "prompt_eval_count": 50},
            },
        ]

        service = InterrogationService(engine=engine, max_attempts=2)
        reply_guard = build_reply_guard(
            allowed_texts=["I heard footsteps."],
        )
        prompt_calls = []

        def capture_prompt(*args: Any, **kwargs: Any) -> str:
            prompt_calls.append(kwargs)
            return "test prompt"

        with patch("src.llm.service.build_prompt", side_effect=capture_prompt):
            service.generate_reply(
                self.request,
                suspect=self.suspect,
                knowledge=self.knowledge,
                revision=1,
                reply_guard=reply_guard,
            )

        self.assertEqual(len(prompt_calls), 2)
        retry_reasons = prompt_calls[1]["failure_reasons"]

        self.assertTrue(
            any(reason.startswith("UNAUTHORISED_CITATION:") for reason in retry_reasons)
        )
        self.assertNotIn("fact_999", str(retry_reasons))
if __name__ == "__main__":
    unittest.main()
