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
    assert revised.stated_position != initial.stated_position
    assert not revised.repeatable
    state = replace(state, completed_objective_ids=stages + (reaction_marker(suspect, clue),))
    later = prepare(state)
    assert next(r for r in later.reactions if r.clue_id == clue).stated_position == revised.stated_position
