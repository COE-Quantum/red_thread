"""Sprint 2 / B1-C1: check which NPC facts may reach a dialogue prompt."""

import inspect
from dataclasses import replace
from pathlib import Path

import pytest

from api.services.dialogue_service import llm_inputs
from api.services.runtime import build_runtime
from shared.contracts.suspect_state import SuspectState
from src.llm.prompt_synthesizer import build_prompt
from src.progression.knowledge import load_npc_knowledge

pytestmark = pytest.mark.sprint2


def make_dialogue_turn(case_001_progression, game_state, suspect_id):
    # Ask the backend to decide which facts, reactions and secrets this turn gets.
    return case_001_progression.authorization.prepare_dialogue_turn(
        game_state,
        request_id="qa-" + suspect_id,
        suspect_id=suspect_id,
        player_message="Tell me what you remember.",
    )


def test_authorized_facts_are_permitted_for_that_suspect(
    case_001_progression, initial_game_state, project_case_data_root
):
    # Arrange: load the known, unknown and secret fact lists for every NPC.
    authorization = case_001_progression.authorization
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


def test_suspect_clue_counts_use_canonical_clue_fact_links(
):
    case_root = Path(__file__).resolve().parents[2] / "case_data"
    runtime = build_runtime("case_001", case_root)
    authorization = runtime.authorization
    state = runtime.manager.create_game_session(case_id="case_001")
    suspect_ids = ("suspect_001", "suspect_002", "suspect_003", "unknown")

    expected_clues = {
        "suspect_001": {
            "clue_009", "clue_011", "clue_017", "clue_021",
            "clue_023", "clue_026", "clue_027",
        },
        "suspect_002": {
            "clue_010", "clue_014", "clue_015", "clue_016", "clue_020",
        },
        "suspect_003": {
            "clue_010", "clue_011", "clue_018", "clue_019",
            "clue_021", "clue_028",
        },
    }

    counts = authorization.suspect_clue_counts(state, suspect_ids)

    assert [item["suspect_id"] for item in counts] == list(suspect_ids[:3])
    for item in counts:
        expected = expected_clues[item["suspect_id"]]
        assert item["total"] == len(expected)
        assert item["revealed"] == 0
        assert item["remaining"] == item["total"]

    # clue_011 is shared by Anaya and Nisha; it counts once for each, and
    # a globally discovered Stage 6 clue is outside the scoped totals.
    discovered = replace(
        state,
        discovered_clue_ids=("clue_011", "clue_029"),
    )
    discovered_counts = authorization.suspect_clue_counts(discovered, suspect_ids)
    assert discovered_counts == [
        {"suspect_id": "suspect_001", "total": 7, "revealed": 1, "remaining": 6},
        {"suspect_id": "suspect_002", "total": 5, "revealed": 0, "remaining": 5},
        {"suspect_id": "suspect_003", "total": 6, "revealed": 1, "remaining": 5},
    ]


def test_stage_gated_fact_requires_stage_requirements_to_be_met():
    case_root = Path(__file__).resolve().parents[2] / "case_data"
    runtime = build_runtime("case_001", case_root)
    progression = runtime.progression
    authorization = runtime.authorization
    state = progression.initial_state("stage-gate-test")

    state = replace(state, discovered_clue_ids=("clue_001", "clue_003", "clue_004"))
    state = progression.evaluate(state).state
    assert progression.get_current_stage(state).stage_id == "stage_2"

    state = replace(
        state,
        discovered_clue_ids=state.discovered_clue_ids + ("clue_006", "clue_008", "clue_009"),
        interviewed_suspect_ids=("suspect_001", "suspect_002", "suspect_003"),
    )
    state = progression.evaluate(state).state
    assert progression.get_current_stage(state).stage_id == "stage_3"

    # Fact 025 is stage 4 gated. Three of the four stage 4 clue requirements
    # do not unlock it.
    state = replace(
        state,
        discovered_clue_ids=state.discovered_clue_ids + ("clue_014", "clue_015", "clue_017"),
    )
    assert progression.evaluate(state).newly_unlocked_stage_ids == ()
    assert "fact_025" not in authorization.authorize_facts(state, "suspect_002").authorized_fact_ids

    state = replace(state, discovered_clue_ids=state.discovered_clue_ids + ("clue_018",))
    result = progression.evaluate(state)
    assert result.newly_unlocked_stage_ids == ("stage_4",)
    assert "fact_025" in authorization.authorize_facts(result.state, "suspect_002").authorized_fact_ids


def test_high_interrogation_count_alone_unlocks_no_facts_or_stages():
    case_root = Path(__file__).resolve().parents[2] / "case_data"
    runtime = build_runtime("case_001", case_root)
    progression = runtime.progression
    authorization = runtime.authorization
    state = progression.initial_state("count-does-not-unlock-test")
    high_count_state = replace(
        state,
        suspect_states=(SuspectState(suspect_id="suspect_002", interrogation_count=10_000),),
    )

    result = progression.evaluate(high_count_state)

    assert result.state == high_count_state
    assert result.newly_unlocked_stage_ids == ()
    assert authorization.unlocked_fact_ids(high_count_state) == authorization.unlocked_fact_ids(state)
    assert authorization.authorize_facts(
        high_count_state, "suspect_002"
    ).authorized_fact_ids == authorization.authorize_facts(state, "suspect_002").authorized_fact_ids


def test_each_suspect_gets_only_their_own_dialogue_context(
    project_case_data_root,
):
    runtime = build_runtime("case_001", project_case_data_root)
    state = runtime.manager.create_game_session(case_id="case_001")

    for suspect_id in runtime.engine.case.suspect_ids:
        turn = make_dialogue_turn(runtime.progression, state, suspect_id)
        context = llm_inputs(runtime, turn)

        context_fact_ids = [fact.fact_id for fact in context["knowledge"]]
        assert context["suspect"].suspect_id == suspect_id
        assert set(context_fact_ids) <= set(turn.request.authorized_fact_ids)


def test_fact_not_permitted_for_suspect_does_not_enter_context(
    project_case_data_root,
):
    runtime = build_runtime("case_001", project_case_data_root)
    state = runtime.manager.create_game_session(case_id="case_001")
    suspect_id = runtime.engine.case.suspect_ids[0]
    turn = make_dialogue_turn(runtime.progression, state, suspect_id)
    knowledge = load_npc_knowledge(runtime.engine, project_case_data_root)[suspect_id]

    all_fact_ids = [fact.fact_id for fact in runtime.engine.list_facts()]
    not_permitted_ids = set(all_fact_ids) - set(knowledge.permitted_fact_ids)

    context = llm_inputs(runtime, turn)
    context_fact_ids = {fact.fact_id for fact in context["knowledge"]}

    assert len(not_permitted_ids) > 0
    assert context_fact_ids.isdisjoint(not_permitted_ids)


def test_prompt_shows_allowed_facts_but_hides_secret_facts(
    project_case_data_root,
):
    runtime = build_runtime("case_001", project_case_data_root)
    state = runtime.manager.create_game_session(case_id="case_001")
    turn = make_dialogue_turn(runtime.progression, state, "suspect_002")
    context = llm_inputs(runtime, turn)

    prompt_text = build_prompt(
        {
            "request_id": turn.request.request_id,
            "case_id": turn.request.case_id,
            "suspect_id": turn.request.suspect_id,
            "player_message": turn.request.player_message,
            "authorized_fact_ids": list(turn.request.authorized_fact_ids),
            "presented_clue_ids": list(turn.request.presented_clue_ids),
            "dialogue_history": list(turn.request.dialogue_history),
            "revision": context["revision"],
        },
        suspect=context["suspect"],
        knowledge=context["knowledge"],
        clues=context["clues"],
        reactions=turn.reactions,
        concealed_fact_ids=context["concealed_fact_ids"],
    )

    for fact in context["knowledge"]:
        assert fact.statement in prompt_text

    for hidden_statement in context["hidden_statements"]:
        assert hidden_statement not in prompt_text


def test_player_cannot_supply_authorized_fact_ids(case_001_progression):
    request_inputs = inspect.signature(
        case_001_progression.authorization.build_dialogue_request
    ).parameters
    assert "authorized_fact_ids" not in request_inputs
