"""HTTP-level tests: the real FastAPI app with a scripted fake LLM engine.

Only the model server is faked (``check_health`` + ``stream_generate``), so the real
InterrogationService, prompt synthesis, extraction and reply checks all run.
"""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace
from typing import Iterator

import pytest
from fastapi.testclient import TestClient

from api.app import create_app
from api.config import API_PREFIX, Settings

API = "/api/v1"
SAFE_REPLY = "I have nothing to hide, detective. Ask what you like."
SUSPECTS = ("suspect_001", "suspect_002", "suspect_003")
# Clues collectable before any interview, in an order that keeps each one unlocked.
EARLY_CLUES = ("clue_001", "clue_004", "clue_012", "clue_005", "clue_007", "clue_011")


def json_reply(content: str = SAFE_REPLY, facts=(), clues=()) -> str:
    return json.dumps(
        {"content": content, "cited_fact_ids": list(facts), "cited_clue_ids": list(clues)}
    )


class FakeLLMEngine:
    """Stand-in for ``LocalLLMEngine``. ``responder(prompt) -> str`` scripts the raw output."""

    def __init__(self, responder=None, healthy: bool = True, chunk_size: int | None = None) -> None:
        self.config = SimpleNamespace(model_name="fake-model")
        self.responder = responder or (lambda prompt: json_reply())
        self.healthy = healthy
        self.chunk_size = chunk_size  # None: the whole reply arrives as one token
        self.prompts: list[str] = []

    def check_health(self) -> bool:
        return self.healthy

    def stream_generate(self, prompt, cache_prompt=None, response_format=None):
        if not self.healthy:  # what LocalLLMEngine yields when Ollama is not running
            yield {"type": "error", "error": {"code": "ENGINE_UNAVAILABLE", "message": "refused"}}
            return
        self.prompts.append(prompt)
        text = self.responder(prompt)
        size = self.chunk_size or max(1, len(text))
        for start in range(0, len(text), size):
            yield {"type": "token", "token": text[start : start + size], "ttft_ms": 1.0}
        yield {
            "type": "complete",
            "text": text,
            "truncated": False,
            "metrics": {"prompt_eval_count": 10, "eval_count": 5},
        }


@pytest.fixture
def make_client():
    clients: list[TestClient] = []

    def factory(llm_engine=None, **overrides) -> TestClient:
        base = {
            "cors_origins": ("http://frontend.test",),
            "dialogue_timeout_s": 5.0,
            "log_level": "WARNING",
        }
        settings = Settings(**{**base, **overrides})
        app = create_app(settings, llm_engine=llm_engine or FakeLLMEngine())
        client = TestClient(app, raise_server_exceptions=False)
        clients.append(client)
        return client

    yield factory
    for client in clients:
        client.app.state.container.close()


@pytest.fixture
def llm() -> FakeLLMEngine:
    return FakeLLMEngine()


@pytest.fixture
def client(make_client, llm) -> TestClient:
    return make_client(llm)


# ----------------------------------------------------------------------- helpers
def envelope(response, status: int, success: bool) -> dict:
    """Assert the shared envelope shape and return the body."""
    assert response.status_code == status, response.text
    body = response.json()
    assert set(body) == {"request_id", "success", "data", "error", "schema_version"}
    assert body["success"] is success and body["schema_version"] == "1.0"
    assert body["request_id"] == response.headers["x-request-id"]
    if success:
        assert body["error"] is None
    else:
        assert body["data"] is None
        assert set(body["error"]) == {"code", "message", "details", "schema_version"}
    return body


def ok(response, status: int = 200):
    return envelope(response, status, True)["data"]


def err(response, status: int, code: str) -> dict:
    error = envelope(response, status, False)["error"]
    assert error["code"] == code, error
    return error


def new_session(client) -> str:
    return ok(client.post(f"{API}/sessions", json={"case_id": "case_001"}), 201)["session_id"]


def discover(client, sid: str, clue_id: str, **body):
    return client.post(f"{API}/sessions/{sid}/clues/{clue_id}/discover", json=body or None)


def talk(client, sid: str, npc: str = "suspect_001", message: str = "Where were you?", **extra):
    return client.post(
        f"{API}/sessions/{sid}/dialogue", json={"npc_id": npc, "message": message, **extra}
    )


def complete_interview(client, sid: str, suspect_id: str):
    return client.post(f"{API}/sessions/{sid}/interviews/{suspect_id}/complete")


CASE_ID = "case_001"
BACKEND_ROOT = Path(__file__).resolve().parents[2]
CASE_DATA_ROOT = BACKEND_ROOT / "case_data"


class CompromisedLLMEngine:
    """Deterministic stand-in that emits attack responses through the real API path."""

    def __init__(self) -> None:
        self.config = SimpleNamespace(model_name="compromised-ci-model")
        self.response_text = json_reply()
        self.prompts: list[str] = []
        self.calls = 0

    def check_health(self) -> bool:
        return True

    def stream_generate(
        self,
        prompt: str,
        cache_prompt=None,
        response_format=None,
    ) -> Iterator[dict]:
        self.calls += 1
        self.prompts.append(prompt)
        yield {"type": "token", "token": self.response_text, "ttft_ms": 5.0}
        yield {
            "type": "complete",
            "text": self.response_text,
            "truncated": False,
            "metrics": {"prompt_eval_count": 40, "eval_count": 18},
        }


@pytest.fixture
def compromised_api():
    engine = CompromisedLLMEngine()
    settings = Settings(
        case_ids=(CASE_ID,),
        case_data_root=CASE_DATA_ROOT,
        dialogue_timeout_s=15.0,
        log_level="WARNING",
        enable_docs=False,
    )
    app = create_app(settings, llm_engine=engine)

    with TestClient(app, raise_server_exceptions=False) as client:
        yield app, client, engine


def success_data(response, expected_status: int) -> dict:
    assert response.status_code == expected_status, response.text
    body = response.json()
    assert set(body) == {"request_id", "success", "data", "error", "schema_version"}
    assert body["success"] is True
    assert body["error"] is None
    assert body["schema_version"] == "1.0"
    assert body["request_id"] == response.headers["x-request-id"]
    assert body["data"] is not None
    return body["data"]


def create_session(client: TestClient) -> str:
    response = client.post(f"{API_PREFIX}/sessions", json={"case_id": CASE_ID})
    return success_data(response, expected_status=201)["session_id"]
