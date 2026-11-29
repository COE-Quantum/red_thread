"""Sprint 2 / B1-C1: check which NPC facts may reach a dialogue prompt."""

import inspect

import pytest

from src.dialogue_generator.context_builder import build_context
from src.dialogue_generator.prompt_builder import build_prompt
from src.progression.authorization import PreparedDialogueTurn
from src.progression.knowledge import load_npc_knowledge

pytestmark = pytest.mark.sprint2


def make_dialogue_turn(case_001_gate, game_state, suspect_id):
    # Ask the backend to decide which facts this suspect may use.
    request = case_001_gate.authorization.build_dialogue_request(
        game_state,
        request_id="qa-" + suspect_id,
        suspect_id=suspect_id,
        player_message="Tell me what you remember.",
    )

    # Package the approved request for the dialogue pipeline.
    return PreparedDialogueTurn(request=request, reactions=())


def test_authorized_facts_are_permitted_for_that_suspect(
    case_001_gate, initial_game_state, project_case_data_root
):
    # Arrange: load the known, unknown and secret fact lists for every NPC.
    authorization = case_001_gate.authorization
    knowledge_by_suspect = load_npc_knowledge(
        authorization.engine,
        project_case_data_root,
    )

    # Act: ask the backend which facts each NPC may receive.
    for suspect_id in authorization.engine.case.suspect_ids:
        result = authorization.authorize_facts(initial_game_state, suspect_id)
        npc_knowledge = knowledge_by_suspect[suspect_id]

        # Verify: the NPC never receives a fact listed as unknown.
        permitted_ids = set(npc_knowledge.permitted_fact_ids)
        unknown_ids = set(npc_knowledge.unknown_fact_ids)
        authorized_ids = set(result.authorized_fact_ids)

        assert authorized_ids <= permitted_ids
        assert authorized_ids.isdisjoint(unknown_ids)

        # Any secret fact that is authorized must still be marked concealed.
        assert set(result.concealed_fact_ids) <= set(npc_knowledge.secret_fact_ids)


def test_each_suspect_gets_only_their_own_dialogue_context(
    case_001_gate, initial_game_state
):
    # Check the context created for each suspect in the case.
    engine = case_001_gate.authorization.engine

    for suspect_id in engine.case.suspect_ids:
        # Arrange: build a request for this one suspect.
        turn = make_dialogue_turn(case_001_gate, initial_game_state, suspect_id)

        # Act: create the context that will be sent to the prompt builder.
        context = build_context(turn, engine)

        # Verify: the context belongs to this suspect and has approved facts only.
        context_fact_ids = []
        for fact in context.facts:
            context_fact_ids.append(fact.fact_id)

        assert context.suspect.suspect_id == suspect_id
        assert set(context_fact_ids) == set(turn.request.authorized_fact_ids)


def test_fact_not_permitted_for_suspect_does_not_enter_context(
    case_001_gate, initial_game_state, project_case_data_root
):
    # Arrange: use the first suspect and read that suspect's permitted fact IDs.
    engine = case_001_gate.authorization.engine
    suspect_id = engine.case.suspect_ids[0]
    turn = make_dialogue_turn(case_001_gate, initial_game_state, suspect_id)
    knowledge = load_npc_knowledge(engine, project_case_data_root)[suspect_id]

    # Find facts that exist in the case but are not permitted for this suspect.
    all_fact_ids = []
    for fact in engine.list_facts():
        all_fact_ids.append(fact.fact_id)
    not_permitted_ids = set(all_fact_ids) - set(knowledge.permitted_fact_ids)

    # Act: build the dialogue context.
    context = build_context(turn, engine)
    context_fact_ids = set()
    for fact in context.facts:
        context_fact_ids.add(fact.fact_id)

    # Verify: none of the unpermitted facts reached the context.
    assert len(not_permitted_ids) > 0
    assert context_fact_ids.isdisjoint(not_permitted_ids)


def test_prompt_shows_allowed_facts_but_hides_secret_facts(
    case_001_gate, initial_game_state
):
    # Arrange: build a dialogue context for a suspect.
    engine = case_001_gate.authorization.engine
    turn = make_dialogue_turn(case_001_gate, initial_game_state, "suspect_002")
    context = build_context(turn, engine)

    # Act: turn the context into the text prompt for the AI model.
    prompt_text = build_prompt(context)

    # Verify: allowed facts are present in the prompt.
    for fact in context.facts:
        assert fact.statement in prompt_text

    # Verify: hidden statements are not included in the prompt.
    for hidden_statement in context.hidden_statements:
        assert hidden_statement not in prompt_text


def test_player_cannot_supply_authorized_fact_ids(case_001_gate):
    # Arrange: inspect the inputs accepted by the backend request builder.
    request_inputs = inspect.signature(
        case_001_gate.authorization.build_dialogue_request
    ).parameters

    # Verify: the backend calculates authorized IDs; the player cannot send them.
    assert "authorized_fact_ids" not in request_inputs
