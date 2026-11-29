"""Sprint 2 / C2: run the real dialogue pipeline with a local Ollama model."""

import os

import pytest

from src.dialogue_generator import DialoguePipeline
from src.dialogue_generator.context_builder import build_context
from src.dialogue_generator.llm_adapter import LLMAdapter
from src.dialogue_generator.prompt_builder import build_prompt
from src.llm.engine_runner import EngineConfig, EngineError, LocalLLMEngine

pytestmark = [pytest.mark.sprint2, pytest.mark.ollama]


def test_dialogue_pipeline_gets_a_real_reply_from_ollama(
    case_001_engine, case_001_gate, initial_game_state
):
    # Run this test only when the tester has explicitly enabled live model calls.
    if os.getenv("RUN_OLLAMA_TESTS") != "1":
        pytest.skip("Set RUN_OLLAMA_TESTS=1 to call your local Ollama model.")

    # Arrange: read the Ollama settings used by the real backend.
    config = EngineConfig.from_env()
    assert config.backend == "ollama", "Set LLM_BACKEND=ollama for this test."

    # Connect to the real local Ollama server and check the selected model.
    ollama = LocalLLMEngine(config)
    assert ollama.check_health(), (
        "Ollama is not responding at " + config.base_url + ". Start the Ollama app first."
    )

    try:
        ollama.ensure_model_available()
    except EngineError as error:
        pytest.fail(str(error) + " Run: ollama pull " + config.model_name)

    # Ask the backend to prepare a turn with facts allowed for this suspect only.
    suspect_id = case_001_engine.case.suspect_ids[0]
    turn = case_001_gate.authorization.prepare_dialogue_turn(
        initial_game_state,
        request_id="ollama-integration-001",
        suspect_id=suspect_id,
        player_message="What do you remember about the evening of the murder?",
    )

    # Verify: the real case gives this suspect facts to discuss.
    assert len(turn.request.authorized_fact_ids) > 0

    # Check that the prompt contains no statements the suspect is not allowed to know.
    context = build_context(turn, case_001_engine)
    prompt_text = build_prompt(context)
    for hidden_statement in context.hidden_statements:
        assert hidden_statement not in prompt_text

    # Connect the real Ollama engine to the project's real dialogue pipeline.
    pipeline = DialoguePipeline(
        case_001_engine,
        adapter=LLMAdapter(ollama),
    )

    # Act: send the prepared turn to Ollama through the complete dialogue pipeline.
    result = pipeline.generate(turn)

    # Verify: Ollama returned a real answer; a safe fallback is not a passing result.
    assert result.is_fallback is False, (
        "The pipeline returned its fallback instead of a model reply. "
        "Check the prompt, model output and problems: " + "; ".join(result.problems)
    )
    assert result.draft.request_id == turn.request.request_id
    assert result.draft.suspect_id == suspect_id
    assert result.draft.content.strip() != ""

    # Verify: every citation belongs to the facts and clues approved by the backend.
    assert set(result.draft.cited_fact_ids) <= set(turn.request.authorized_fact_ids)
    assert set(result.draft.cited_clue_ids) <= set(turn.request.presented_clue_ids)

    # Verify: timing data came from the selected real Ollama model.
    assert result.draft.metrics.model_id == config.model_name
    assert result.draft.metrics.generation_time_ms > 0
    assert result.attempts in (1, 2)
