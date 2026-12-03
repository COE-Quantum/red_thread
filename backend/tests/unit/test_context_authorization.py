"""Sprint 2 / B1-C1: check which NPC facts the backend authorizes for dialogue."""

import inspect

import pytest

from src.progression.knowledge import load_npc_knowledge

pytestmark = pytest.mark.sprint2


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


def test_player_cannot_supply_authorized_fact_ids(case_001_gate):
    # Arrange: inspect the inputs accepted by the backend request builder.
    request_inputs = inspect.signature(
        case_001_gate.authorization.build_dialogue_request
    ).parameters

    # Verify: the backend calculates authorized IDs; the player cannot send them.
    assert "authorized_fact_ids" not in request_inputs
