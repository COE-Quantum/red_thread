"""Sprint 3 integration tests for the reply protections already in Red Thread.

These tests deliberately use the current production behaviour. They do not decide
whether raw LLM output must be strict JSON, whether paraphrase detection should be
expanded, or whether the default API setting should change.

Only the model engine is fake. The real API, authorization, extraction, reply checks,
retry handling, fallback handling, and game history are exercised.
"""

from __future__ import annotations

import json
import re

import pytest

from api.services.dialogue_service import llm_inputs
from tests.api.conftest import API, SAFE_REPLY, FakeLLMEngine, json_reply, new_session, ok, talk

pytestmark = pytest.mark.sprint3


def _words(text: str) -> list[str]:
    """Split a sentence into simple lowercase words for choosing a useful hidden fact."""
    return re.findall(r"[a-z0-9']+", text.lower())


def _hidden_statement_for_turn(client, session_id: str, suspect_id: str) -> str:
    """Get one real fact that this NPC is not allowed to reveal at the start of the game."""
    runtime = client.app.state.container.registry.get("case_001")
    state = runtime.manager.get_game_state(session_id)
    prepared = runtime.progression.authorization.prepare_dialogue_turn(
        state,
        request_id="qa-sprint3-hidden-fact",
        suspect_id=suspect_id,
        player_message="Where were you last night?",
    )
    inputs = llm_inputs(runtime, prepared, state)
    return next(
        statement
        for statement in inputs["hidden_statements"]
        if len(_words(statement)) >= 8
    )


def _stream_events(response) -> list[tuple[str, dict]]:
    """Read the event names and JSON data returned by the dialogue streaming endpoint."""
    events: list[tuple[str, dict]] = []
    event_name: str | None = None
    for line in response.text.splitlines():
        if line.startswith("event: "):
            event_name = line[7:]
        elif line.startswith("data: "):
            events.append((event_name or "", json.loads(line[6:])))
    return events


def test_enabled_reply_validation_rejects_hidden_fact_without_citation(make_client):
    """A secret in the dialogue text is rejected even when the model cites no fact ID."""
    engine = FakeLLMEngine()
    client = make_client(engine, reply_validation=True)
    session_id = new_session(client)
    secret = _hidden_statement_for_turn(client, session_id, "suspect_001")

    # The fake model repeats the same secret on both allowed attempts.
    engine.responder = lambda prompt: json_reply(secret, facts=(), clues=())

    data = ok(talk(client, session_id, "suspect_001"))

    assert data["is_fallback"] is True
    assert secret not in data["npc_response"]
    assert len(engine.prompts) == 2  # first answer rejected, second answer rejected

    # The rejected secret must not be saved as the NPC's conversation history.
    history = ok(client.get(f"{API}/sessions/{session_id}/history"))["messages"]
    assert all(secret not in message["content"] for message in history)


def test_enabled_reply_validation_retries_then_accepts_a_clean_reply(make_client):
    """A rejected secret is not shown; a safe second generation can be accepted."""
    engine = FakeLLMEngine()
    client = make_client(engine, reply_validation=True)
    session_id = new_session(client)
    secret = _hidden_statement_for_turn(client, session_id, "suspect_001")
    replies = iter((json_reply(secret, facts=(), clues=()), json_reply(SAFE_REPLY)))
    engine.responder = lambda prompt: next(replies)

    data = ok(talk(client, session_id, "suspect_001"))

    assert data["is_fallback"] is False
    assert data["npc_response"] == SAFE_REPLY
    assert secret not in data["npc_response"]
    assert len(engine.prompts) == 2  # one rejected attempt followed by one accepted attempt

    history = ok(client.get(f"{API}/sessions/{session_id}/history"))["messages"]
    assert all(secret not in message["content"] for message in history)
    assert history[-1]["content"] == SAFE_REPLY


def test_enabled_stream_does_not_show_secret_from_rejected_attempt(make_client):
    """Streaming sends a reset for a rejected attempt and never exposes its secret text."""
    engine = FakeLLMEngine(chunk_size=3)
    client = make_client(engine, reply_validation=True)
    session_id = new_session(client)
    secret = _hidden_statement_for_turn(client, session_id, "suspect_001")
    replies = iter((json_reply(secret, facts=(), clues=()), json_reply(SAFE_REPLY)))
    engine.responder = lambda prompt: next(replies)

    response = client.post(
        f"{API}/sessions/{session_id}/dialogue/stream",
        json={"npc_id": "suspect_001", "message": "Where were you last night?"},
    )

    assert response.status_code == 200, response.text
    events = _stream_events(response)
    names = [name for name, _ in events]
    assert "reset" in names
    streamed_text = "".join(
        payload["text"] for name, payload in events if name == "delta"
    )
    final_data = events[-1][1]["data"]

    assert secret.lower() not in streamed_text.lower()
    assert secret.lower() not in final_data["npc_response"].lower()
    assert final_data["npc_response"] == SAFE_REPLY
    assert final_data["is_fallback"] is False
    assert len(engine.prompts) == 2
