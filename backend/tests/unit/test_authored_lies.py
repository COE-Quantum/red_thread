from dataclasses import replace

import pytest

from shared.contracts.errors import PermissionDeniedError
from src.progression.evidence_reactions import reaction_marker


@pytest.mark.parametrize(('suspect', 'clue'), [
    ('suspect_002', 'clue_017'),
    ('suspect_003', 'clue_024'),
    ('suspect_001', 'clue_025'),
])
def test_authored_lie_changes_only_after_evidence_and_persists(
    case_001_progression, initial_game_state, suspect, clue
):
    auth = case_001_progression.authorization
    stages = ('stage:stage_2', 'stage:stage_3', 'stage:stage_4')
    state = replace(initial_game_state, completed_objective_ids=stages)
    def prepare(current, presented=()):
        return auth.prepare_dialogue_turn(
            current, request_id='test-lie', suspect_id=suspect,
            player_message='Explain your account.', presented_clue_ids=presented,
        )
    before = prepare(state)
    initial = next(r for r in before.reactions if r.clue_id == clue)
    with pytest.raises(PermissionDeniedError):
        prepare(state, (clue,))
    state = replace(state, discovered_clue_ids=(clue,))
    confronted = prepare(state, (clue,))
    revised = next(r for r in confronted.reactions if r.clue_id == clue)
    assert revised.stated_position
    assert revised.stated_position != initial.stated_position
    assert not revised.repeatable
    authorized = set(auth.authorize_facts(state, suspect).authorized_fact_ids)
    assert set(revised.reveal_fact_ids) <= authorized
    assert set(revised.conceal_fact_ids) <= authorized

    state = replace(state, completed_objective_ids=stages + (reaction_marker(suspect, clue),))
    later = prepare(state)
    ongoing = next(r for r in later.reactions if r.clue_id == clue)
    assert ongoing.ongoing_account is True
    assert ongoing.stated_position == revised.stated_position
    assert ongoing.limits == revised.limits

    repeated_turn = prepare(state, (clue,))
    repeated = next(r for r in repeated_turn.reactions if r.clue_id == clue)

    assert repeated.is_repeat is True
    assert repeated.stated_position == revised.stated_position
    assert repeated.emotional_response == ""
    assert repeated.limits == revised.limits
    assert repeated.reveal_fact_ids == ()
    assert repeated.conceal_fact_ids == ()


def test_repeatable_evidence_reaction_remains_available(
    case_001_progression, initial_game_state
):
    auth = case_001_progression.authorization
    clue = "clue_006"
    state = replace(initial_game_state, discovered_clue_ids=(clue,))

    first = auth.prepare_dialogue_turn(
        state, request_id="repeatable-first", suspect_id="suspect_001",
        player_message="What do you remember?", presented_clue_ids=(clue,),
    )
    repeated = auth.prepare_dialogue_turn(
        state, request_id="repeatable-again", suspect_id="suspect_001",
        player_message="Tell me again.", presented_clue_ids=(clue,),
    )

    first_reaction = next(r for r in first.reactions if r.clue_id == clue)
    repeated_reaction = next(r for r in repeated.reactions if r.clue_id == clue)
    assert first_reaction.repeatable is True
    assert repeated_reaction.repeatable is True
    assert repeated_reaction.is_repeat is False
    assert repeated_reaction.stated_position == first_reaction.stated_position
    authorized = set(auth.authorize_facts(state, "suspect_001").authorized_fact_ids)
    assert set(repeated_reaction.reveal_fact_ids) <= authorized
