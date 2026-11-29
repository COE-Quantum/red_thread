"""Sprint 2 / C2: check the current DialoguePipeline success path."""

import json
from types import SimpleNamespace

import pytest

from shared.contracts.dialogue import GenerationMetrics
from src.dialogue_generator.pipeline import DialoguePipeline
from src.progression.authorization import PreparedDialogueTurn

pytestmark = pytest.mark.sprint2


class FakeSuccessfulAdapter:
    """A small stand-in for the AI model; it returns a fixed valid answer."""

    def __init__(self, response_text):
        # Save the answer that this fake model will return.
        self.response_text = response_text

        # Keep prompts so the test can inspect what was sent to the model.
        self.prompts = []

    def generate(self, prompt):
        # Save the prompt received by the fake model.
        self.prompts.append(prompt)

        # Return the same response shape that the real adapter returns.
        return SimpleNamespace(
            text=self.response_text,
            metrics=GenerationMetrics(
                model_id="fake-model",
                time_to_first_token_ms=10.0,
                generation_time_ms=100.0,
                prompt_tokens=50,
                completion_tokens=20,
            ),
            truncated=False,
        )


def make_turn(case_001_gate, game_state, suspect_id):
    # Let backend authorization choose the facts for this NPC.
    request = case_001_gate.authorization.build_dialogue_request(
        game_state,
        request_id="pipeline-test-001",
        suspect_id=suspect_id,
        player_message="What do you remember about that evening?",
    )

    # The pipeline accepts a prepared, backend-approved dialogue turn.
    return PreparedDialogueTurn(request=request, reactions=())


def test_pipeline_returns_a_valid_reply_using_authorized_facts(
    case_001_engine, case_001_gate, initial_game_state
):
    # Arrange: prepare a dialogue request for the first suspect.
    suspect_id = "suspect_001"
    turn = make_turn(case_001_gate, initial_game_state, suspect_id)

    # The fake model only cites a fact that backend authorization approved.
    allowed_fact_ids = list(turn.request.authorized_fact_ids)
    cited_fact_ids = allowed_fact_ids[:1]

    # Prepare a valid JSON answer in the format expected by the pipeline.
    fake_answer = json.dumps(
        {
            "content": "I remember the details I have already shared, detective.",
            "cited_fact_ids": cited_fact_ids,
            "cited_clue_ids": [],
        }
    )

    # Use the fake adapter so the test does not call Ollama or the internet.
    fake_adapter = FakeSuccessfulAdapter(fake_answer)
    pipeline = DialoguePipeline(case_001_engine, adapter=fake_adapter)

    # Act: send the prepared turn through the real dialogue pipeline.
    result = pipeline.generate(turn)

    # Verify: a reply is created for the correct NPC and request.
    assert result.draft.suspect_id == suspect_id
    assert result.draft.request_id == turn.request.request_id
    assert result.draft.content.startswith("I remember")

    # Verify: the reply can cite only facts approved by the backend.
    assert set(result.draft.cited_fact_ids) <= set(turn.request.authorized_fact_ids)

    # Verify: the prompt was sent to the fake model and names the selected NPC.
    assert len(fake_adapter.prompts) > 0
    prompt_text = fake_adapter.prompts[0]
    assert "Anaya Kapoor" in prompt_text


def test_pipeline_prompt_does_not_include_unapproved_fact_statements(
    case_001_engine, case_001_gate, initial_game_state
):
    # Arrange: prepare a dialogue request for the second suspect.
    suspect_id = "suspect_002"
    turn = make_turn(case_001_gate, initial_game_state, suspect_id)

    # Create a valid answer using one backend-approved fact, if one is available.
    allowed_fact_ids = list(turn.request.authorized_fact_ids)
    fake_answer = json.dumps(
        {
            "content": "I can only speak about what I know.",
            "cited_fact_ids": allowed_fact_ids[:1],
            "cited_clue_ids": [],
        }
    )

    # Run the pipeline with a fixed fake model response.
    fake_adapter = FakeSuccessfulAdapter(fake_answer)
    pipeline = DialoguePipeline(case_001_engine, adapter=fake_adapter)
    pipeline.generate(turn)

    # Get the prompt that the pipeline sent to the fake model.
    prompt_text = fake_adapter.prompts[0]

    # Find all case facts that the backend did not approve for this suspect.
    unapproved_statements = []
    for fact in case_001_engine.list_facts():
        if fact.fact_id not in turn.request.authorized_fact_ids:
            unapproved_statements.append(fact.statement)

    # Verify: none of those unapproved statements are in the prompt.
    for statement in unapproved_statements:
        assert statement not in prompt_text
