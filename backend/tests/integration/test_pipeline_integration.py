"""Sprint 2 / C2: exercise the active API -> AuthorizationService -> InterrogationService path.

These tests use the real FastAPI route, real DialogueService, real ProgressionGate/
AuthorizationService and real InterrogationService. Only the low-level local LLM engine
is replaced with a deterministic fake, so the tests do not require Ollama or a GPU.

"""

from __future__ import annotations

import json
import re
from pathlib import Path
from types import SimpleNamespace
from typing import Iterator

import pytest
from fastapi.testclient import TestClient

from api.app import create_app
from api.config import API_PREFIX, Settings
from src.llm import InterrogationService
from src.progression.authorization import AuthorizationService

pytestmark = pytest.mark.sprint2

CASE_ID = "case_001"
PLAYER_MESSAGE = "What do you remember about that evening?"
RESPONSE_CONTENT = "I can discuss only the details that are within my own knowledge, detective."
BACKEND_ROOT = Path(__file__).resolve().parents[2]
CASE_DATA_ROOT = BACKEND_ROOT / "case_data"
FACT_ID_PATTERN = re.compile(r"^\[(fact_\d{3})\]", flags=re.MULTILINE)


class FakeSuccessfulLLMEngine:
    """Deterministic stand-in for LocalLLMEngine's public interface.

    InterrogationService still performs the real prompt synthesis, streaming handling,
    fact extraction and reply checks. This fake only replaces model inference.
    """

    def __init__(self) -> None:
        self.config = SimpleNamespace(model_name="fake-integration-model")
        self.response_text = json.dumps(
            {
                "content": RESPONSE_CONTENT,
                "cited_fact_ids": [],
                "cited_clue_ids": [],
            }
        )
        self.prompts: list[str] = []
        self.calls = 0

    def check_health(self) -> bool:
        """Match the health-check interface expected by LLMGateway."""
        return True

    def stream_generate(
        self,
        prompt: str,
        cache_prompt=None,
        response_format=None,
    ) -> Iterator[dict]:
        """Yield the token and completion events consumed by InterrogationService."""
        self.calls += 1
        self.prompts.append(prompt)
        yield {
            "type": "token",
            "token": self.response_text,
            "ttft_ms": 5.0,
        }
        yield {
            "type": "complete",
            "text": self.response_text,
            "truncated": False,
            "metrics": {
                "prompt_eval_count": 40,
                "eval_count": 18,
            },
        }


@pytest.fixture

def active_api():
    """Create the actual API app with only its low-level LLM engine replaced."""
    fake_engine = FakeSuccessfulLLMEngine()
    settings = Settings(
        case_ids=(CASE_ID,),
        case_data_root=CASE_DATA_ROOT,
        dialogue_timeout_s=15.0,
        log_level="WARNING",
        enable_docs=False,
    )
    app = create_app(settings, llm_engine=fake_engine)

    # TestClient starts/stops the FastAPI lifespan, which closes DialogueService's executor.
    with TestClient(app, raise_server_exceptions=False) as client:
        yield app, client, fake_engine


def _success_data(response, expected_status: int) -> dict:
    """Validate the project's standard API response envelope and return data."""
    assert response.status_code == expected_status, response.text
    body = response.json()
    assert set(body) == {
        "request_id",
        "success",
        "data",
        "error",
        "schema_version",
    }
    assert body["success"] is True, body
    assert body["error"] is None
    assert body["schema_version"] == "1.0"
    assert body["request_id"] == response.headers["x-request-id"]
    assert body["data"] is not None
    return body["data"]


def _create_session(client: TestClient) -> str:
    response = client.post(
        f"{API_PREFIX}/sessions",
        json={"case_id": CASE_ID},
    )
    return _success_data(response, expected_status=201)["session_id"]


def _authorized_facts(runtime, session_id: str, suspect_id: str) -> tuple[str, ...]:
    """Ask the active AuthorizationService for facts at this session's current state."""
    state = runtime.manager.get_game_state(session_id)
    decision = runtime.gate.authorization.authorize_facts(state, suspect_id)
    return decision.authorized_fact_ids


def _make_model_json(fact_ids: tuple[str, ...]) -> str:
    """Build a controlled model response citing only backend-authorized facts."""
    return json.dumps(
        {
            "content": RESPONSE_CONTENT,
            "cited_fact_ids": list(fact_ids[:1]),
            "cited_clue_ids": [],
        }
    )


def test_active_api_interrogation_service_returns_reply_using_authorized_facts(
    active_api,
    monkeypatch: pytest.MonkeyPatch,
):
    """Exercise the current API path and confirm it uses AuthorizationService + InterrogationService."""
    app, client, fake_engine = active_api
    session_id = _create_session(client)

    # The app's runtime is built from the real case data and the real progression rules.
    runtime = app.state.container.registry.get(CASE_ID)
    assert isinstance(runtime.gate.authorization, AuthorizationService)

    # Confirm the active API DialogueService has constructed the current LLM facade.
    assert isinstance(
        app.state.container.dialogue._llm_service,
        InterrogationService,
    )

    # Select a real suspect from this case; do not hard-code a name or fact ID.
    suspect_id = runtime.engine.case.suspect_ids[0]
    suspect = runtime.engine.get_suspect(suspect_id)

    # AuthorizationService computes what this suspect may know at the initial game state.
    authorized_fact_ids = _authorized_facts(runtime, session_id, suspect_id)
    assert authorized_fact_ids, (
        f"The current case has no initially authorized facts for {suspect_id}."
    )
    fake_engine.response_text = _make_model_json(authorized_fact_ids)

    # Capture the real InterrogationService result without replacing its implementation.
    # The original method still runs; this wrapper only stores its returned result for checks.
    captured_results = []
    original_generate_reply = InterrogationService.generate_reply

    def capture_generate_reply(service, request, **kwargs):
        result = original_generate_reply(service, request, **kwargs)
        captured_results.append(result)
        return result

    monkeypatch.setattr(
        InterrogationService,
        "generate_reply",
        capture_generate_reply,
    )

    # Send the request through the real API route. The client does not send fact IDs;
    # the backend derives them through ProgressionGate/AuthorizationService.
    response = client.post(
        f"{API_PREFIX}/sessions/{session_id}/dialogue",
        json={
            "npc_id": suspect_id,
            "message": PLAYER_MESSAGE,
        },
    )
    data = _success_data(response, expected_status=200)

    # Verify the API delivered a normal model response, not a safe fallback.
    assert data["npc_id"] == suspect_id
    assert data["npc_response"] == RESPONSE_CONTENT
    assert data["is_fallback"] is False
    assert data["turn"]["turn_number"] == 1
    assert data["revision"] == data["state"]["revision"] > 0
    assert fake_engine.calls == 1
    assert len(fake_engine.prompts) == 1

    # Verify the active model prompt contains only fact records approved for this suspect.
    prompt_text = fake_engine.prompts[0]
    prompt_fact_ids = set(FACT_ID_PATTERN.findall(prompt_text))
    assert prompt_fact_ids, "The prompt did not contain any rendered fact records."
    assert prompt_fact_ids <= set(authorized_fact_ids)
    assert suspect.name in prompt_text

    # Verify the actual InterrogationService result and its citations.
    assert len(captured_results) == 1
    result = captured_results[0]
    assert result.is_fallback is False
    assert result.draft.suspect_id == suspect_id
    assert result.draft.request_id == response.headers["x-request-id"]
    assert result.draft.content == RESPONSE_CONTENT
    assert set(result.draft.cited_fact_ids) <= set(authorized_fact_ids)
    assert set(result.draft.cited_clue_ids) == set()
    assert result.draft.metrics.model_id == "fake-integration-model"
    assert result.draft.metrics.generation_time_ms > 0

    # Verify the current API's GameStateManager committed both sides of the dialogue.
    history = _success_data(
        client.get(f"{API_PREFIX}/sessions/{session_id}/history"),
        expected_status=200,
    )
    assert history["total"] == 2
    assert [message["speaker_type"] for message in history["messages"]] == [
        "player",
        "suspect",
    ]
    assert history["messages"][0]["content"] == PLAYER_MESSAGE
    assert history["messages"][1]["content"] == RESPONSE_CONTENT
    assert history["messages"][1]["speaker_id"] == suspect_id


def test_active_api_prompt_does_not_include_unapproved_fact_statements(active_api):
    """Verify unauthorized case statements stay out of the current API's model prompt."""
    app, client, fake_engine = active_api
    session_id = _create_session(client)
    runtime = app.state.container.registry.get(CASE_ID)

    # Select a real suspect and obtain their allowed facts from the active authorization service.
    suspect_id = runtime.engine.case.suspect_ids[1]
    state_before = runtime.manager.get_game_state(session_id)
    authorization = runtime.gate.authorization.authorize_facts(
        state_before,
        suspect_id,
    )
    authorized_fact_ids = set(authorization.authorized_fact_ids)
    assert authorized_fact_ids

    # Find the case statements that this suspect is not allowed to receive.
    unapproved_statements = [
        fact.statement
        for fact in runtime.engine.list_facts()
        if fact.fact_id not in authorized_fact_ids
    ]
    assert unapproved_statements, "The chosen suspect has no unapproved facts to check."

    fake_engine.response_text = _make_model_json(tuple(authorization.authorized_fact_ids))

    # Exercise the current /sessions/{session_id}/dialogue route.
    response = client.post(
        f"{API_PREFIX}/sessions/{session_id}/dialogue",
        json={
            "npc_id": suspect_id,
            "message": PLAYER_MESSAGE,
        },
    )
    data = _success_data(response, expected_status=200)

    assert data["is_fallback"] is False
    assert fake_engine.calls == 1
    assert fake_engine.prompts

    # The prompt must include permitted fact records and exclude every unapproved statement.
    prompt_text = fake_engine.prompts[0]
    prompt_fact_ids = set(FACT_ID_PATTERN.findall(prompt_text))
    assert prompt_fact_ids
    assert prompt_fact_ids <= authorized_fact_ids
    for statement in unapproved_statements:
        assert statement not in prompt_text
