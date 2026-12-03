"""Live Ollama integration test for the CURRENT API dialogue path.

 this test sends a request through
POST /api/v1/sessions/{session_id}/dialogue. That route uses DialogueService,
which prepares the turn through ProgressionGate/AuthorizationService and calls
src.llm.InterrogationService.

The test is opt-in because it contacts the local Ollama server and runs a real
model.
"""

from __future__ import annotations

import os
import re
import time
from pathlib import Path
from typing import Any, Iterator

import pytest
from fastapi.testclient import TestClient

from api.app import create_app
from api.config import API_PREFIX, Settings
from src.llm import InterrogationResponse, InterrogationService, LocalLLMEngine
from src.llm.engine_runner import EngineConfig, EngineError
from src.progression.authorization import AuthorizationService

pytestmark = [pytest.mark.sprint2, pytest.mark.ollama]

CASE_ID = "case_001"
PLAYER_MESSAGE = "What do you remember about the evening of the murder?"
CASE_DATA_ROOT = Path(__file__).resolve().parents[1] / "case_data"
TTFT_SLA_MS = 800.0


class _PromptRecordingEngine:
    """Transparent recorder around the real LocalLLMEngine.

    The wrapper records the prompts sent by InterrogationService and measures
    Time to First Token (TTFT), then delegates health checks and token generation
    to the real Ollama engine. It does not fake or modify model output.
    """

    def __init__(self, engine: LocalLLMEngine) -> None:
        self._engine = engine
        # InterrogationService reads config.model_name for response metrics.
        self.config = engine.config
        self.prompts: list[str] = []
        self.ttft_ms_records: list[float] = []

    def check_health(self) -> bool:
        return self._engine.check_health()

    def stream_generate(
        self,
        prompt: str,
        cache_prompt: bool | None = None,
        response_format: Any | None = None,
    ) -> Iterator[dict[str, Any]]:
        self.prompts.append(prompt)
        start_time = time.perf_counter()
        first_token_recorded = False

        for chunk in self._engine.stream_generate(
            prompt,
            cache_prompt=cache_prompt,
            response_format=response_format,
        ):
            if not first_token_recorded:
                ttft_ms = (time.perf_counter() - start_time) * 1000.0
                self.ttft_ms_records.append(ttft_ms)
                first_token_recorded = True
            yield chunk


def _success_data(response, expected_status: int) -> dict[str, Any]:
    """Check the API's standard success envelope and return its data payload."""
    assert response.status_code == expected_status, response.text
    body = response.json()
    assert set(body) == {"request_id", "success", "data", "error", "schema_version"}
    assert body["success"] is True, body
    assert body["error"] is None
    assert body["schema_version"] == "1.0"
    assert body["request_id"] == response.headers["x-request-id"]
    assert body["data"] is not None
    return body["data"]


def test_active_api_dialogue_uses_authorization_service_and_interrogation_service(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Exercise the current API -> AuthorizationService -> InterrogationService -> Ollama path."""

    # Safety switch: ordinary pytest runs must not unexpectedly contact Ollama.
    if os.getenv("RUN_OLLAMA_TESTS") != "1":
        pytest.skip("Set RUN_OLLAMA_TESTS=1 to call the local Ollama model through the active API.")

    config = EngineConfig.from_env()
    if config.backend != "ollama":
        pytest.fail(
            "This test specifically requires LLM_BACKEND=ollama; "
            f"the configured backend is {config.backend!r}."
        )

    real_engine = LocalLLMEngine(config)
    try:
        if not real_engine.check_health():
            pytest.fail(
                "Ollama is not responding at "
                f"{config.base_url}. Start Ollama before running this test."
            )
        try:
            real_engine.ensure_model_available()
        except EngineError as exc:
            pytest.fail(f"Configured Ollama model is unavailable: {exc}")

        recording_engine = _PromptRecordingEngine(real_engine)

        # Warm up Ollama so the TTFT measured below reflects steady-state, not
        # cold-start model loading. The warmup is issued through `real_engine`
        # (NOT `recording_engine`) so its prompt and TTFT are not captured into
        # recording_engine.prompts / recording_engine.ttft_ms_records.
        for _ in real_engine.stream_generate("warmup", cache_prompt=False):
            break

        # The API timeout must not expire before the engine's configured cold-start limit.
        api_timeout_s = max(
            150.0,
            config.cold_start_timeout_s + 10.0,
            config.total_deadline_s + 10.0,
        )
        settings = Settings(
            case_ids=(CASE_ID,),
            case_data_root=CASE_DATA_ROOT,
            dialogue_timeout_s=api_timeout_s,
            log_level="WARNING",
            enable_docs=False,
        )

        # Spy on the REAL InterrogationService method. The original method always runs;
        # the spy only retains its returned response so the test can inspect validated IDs
        # and real generation metrics that the public API intentionally does not expose.
        captured_results: list[InterrogationResponse] = []
        original_generate_reply = InterrogationService.generate_reply

        def capture_generate_reply(
            service: InterrogationService,
            request,
            **kwargs: Any,
        ) -> InterrogationResponse:
            result = original_generate_reply(service, request, **kwargs)
            captured_results.append(result)
            return result

        monkeypatch.setattr(InterrogationService, "generate_reply", capture_generate_reply)

        app = create_app(settings, llm_engine=recording_engine)
        with TestClient(app, raise_server_exceptions=False) as client:
            # 1. Create a real game session through the current API.
            create_response = client.post(
                f"{API_PREFIX}/sessions",
                json={"case_id": CASE_ID},
            )
            created = _success_data(create_response, expected_status=201)
            session_id = created["session_id"]

            # 2. Confirm the runtime is wired to AuthorizationService and the API's
            #    DialogueService has constructed InterrogationService.
            runtime = app.state.container.registry.get(CASE_ID)
            assert isinstance(runtime.gate.authorization, AuthorizationService)
            assert isinstance(
                app.state.container.dialogue._llm_service,
                InterrogationService,
            ), "The active API DialogueService is not wired to InterrogationService."

            # 3. Calculate the allowed set from the actual initial session state.
            #    The API request below does NOT supply authorized_fact_ids; the backend
            #    must derive them through its ProgressionGate/AuthorizationService.
            state_before = runtime.manager.get_game_state(session_id)
            suspect_id = runtime.engine.case.suspect_ids[0]
            fact_authorization = runtime.gate.authorization.authorize_facts(
                state_before,
                suspect_id,
            )
            authorized_fact_ids = set(fact_authorization.authorized_fact_ids)
            assert authorized_fact_ids, "The selected suspect has no facts authorized at the initial stage."

            all_facts = runtime.engine.list_facts()
            all_fact_ids = {fact.fact_id for fact in all_facts}
            assert authorized_fact_ids <= all_fact_ids
            hidden_statements = [
                fact.statement
                for fact in all_facts
                if fact.fact_id not in authorized_fact_ids
            ]

            # 4. Send a normal player request to the real API route. The API's DialogueService
            #    performs manager.prepare_dialogue_turn(), which uses the active AuthorizationService,
            #    then calls InterrogationService.generate_reply() in its worker thread.
            dialogue_response = client.post(
                f"{API_PREFIX}/sessions/{session_id}/dialogue",
                json={
                    "npc_id": suspect_id,
                    "message": PLAYER_MESSAGE,
                },
            )
            data = _success_data(dialogue_response, expected_status=200)

            # 5. The response must be a real, accepted model response—not the safe fallback.
            assert data["npc_id"] == suspect_id
            assert data["npc_response"].strip()
            assert data["is_fallback"] is False, (
                "The active API returned its safe fallback instead of a model reply. "
                "Check Ollama output, prompt validity and the InterrogationService problems."
            )
            assert data["revision"] == data["state"]["revision"] > state_before.revision
            assert data["turn"]["turn_number"] == 1

            # 6. Inspect prompts recorded at the real engine boundary & enforce TTFT SLA (< 800 ms).
            #    The warmup call above is not recorded, so every TTFT sample here is a
            #    steady-state sample from an actual dialogue request.
            assert recording_engine.prompts, "InterrogationService did not call the Ollama engine."
            assert recording_engine.ttft_ms_records, "No tokens were yielded to measure TTFT."
            for idx, ttft_ms in enumerate(recording_engine.ttft_ms_records, start=1):
                print(f"Engine call {idx} TTFT: {ttft_ms:.2f} ms")
                assert ttft_ms < TTFT_SLA_MS, (
                    f"TTFT SLA exceeded on engine call {idx}: "
                    f"{ttft_ms:.2f} ms >= {TTFT_SLA_MS} ms"
                )

            prompt_fact_pattern = re.compile(
                r"^\[(fact_[A-Za-z0-9_-]+)\]",
                flags=re.MULTILINE,
            )
            for prompt in recording_engine.prompts:
                prompt_fact_ids = set(prompt_fact_pattern.findall(prompt))
                assert prompt_fact_ids, "No authorized fact records were rendered into the model prompt."
                assert prompt_fact_ids <= authorized_fact_ids, (
                    "The prompt contains fact IDs not authorized for this suspect: "
                    f"{sorted(prompt_fact_ids - authorized_fact_ids)}"
                )
                leaked_statements = [
                    statement for statement in hidden_statements if statement in prompt
                ]
                assert not leaked_statements, (
                    "An unauthorized fact statement entered the model prompt: "
                    f"{leaked_statements}"
                )

            # 7. Inspect the actual InterrogationService result (captured transparently by
            #    the spy). The service must return a validated, non-fallback draft, with
            #    citations limited to facts authorized by the backend.
            assert len(captured_results) == 1, (
                "Expected one InterrogationService.generate_reply() result for one API turn; "
                f"captured {len(captured_results)}."
            )
            result = captured_results[0]
            assert isinstance(result, InterrogationResponse)
            assert result.is_fallback is False
            assert result.draft.request_id == dialogue_response.headers["x-request-id"]
            assert result.draft.suspect_id == suspect_id
            assert result.prompt_used in recording_engine.prompts
            assert result.draft.content.strip()
            assert set(result.draft.cited_fact_ids) <= authorized_fact_ids
            # No clues were presented in this test request, so the model must not cite clues.
            assert set(result.draft.cited_clue_ids) == set()
            assert result.draft.metrics.model_id == config.model_name
            assert result.draft.metrics.generation_time_ms > 0
            assert not any(
                statement in result.draft.content for statement in hidden_statements
            ), "The final NPC reply contains a statement outside this suspect's authorized knowledge."

            # 8. A successful non-fallback API response is committed through the active
            #    GameStateManager path. Verify that the player and NPC lines were stored.
            history_response = client.get(f"{API_PREFIX}/sessions/{session_id}/history")
            history = _success_data(history_response, expected_status=200)
            assert history["total"] == 2
            messages = history["messages"]
            assert [item["speaker_type"] for item in messages] == ["player", "suspect"]
            assert messages[0]["content"] == PLAYER_MESSAGE
            assert messages[1]["content"] == data["npc_response"]
            assert messages[1]["speaker_id"] == suspect_id
    finally:
        # LocalLLMEngine owns a requests.Session; close it even if an assertion fails.
        real_engine.session.close()