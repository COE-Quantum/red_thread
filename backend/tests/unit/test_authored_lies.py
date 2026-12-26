from dataclasses import replace

import pytest

from shared.contracts.errors import PermissionDeniedError
from src.llm import build_prompt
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


def test_first_statement_reaches_the_prompt_without_naming_its_clue(
    case_001_engine, case_001_progression, initial_game_state
):
    auth = case_001_progression.authorization
    stages = ('stage:stage_2', 'stage:stage_3', 'stage:stage_4')
    def prompt(state, presented=()):
        turn = auth.prepare_dialogue_turn(
            state, request_id='test-lie', suspect_id='suspect_002',
            player_message='Did you have access?', presented_clue_ids=presented,
        )
        request = {
            'suspect_id': 'suspect_002', 'case_id': 'case_001', 'revision': 0,
            'player_message': 'Did you have access?', 'presented_clue_ids': presented,
            'authorized_fact_ids': turn.request.authorized_fact_ids,
        }
        return build_prompt(
            request, suspect=case_001_engine.get_suspect('suspect_002'),
            knowledge=case_001_engine.list_facts(), reactions=turn.reactions,
        )
    before = prompt(initial_game_state)
    assert 'I rarely visited' in before and 'clue_017' not in before
    other = prompt(replace(initial_game_state, completed_objective_ids=stages,
                           discovered_clue_ids=('clue_014',)), ('clue_014',))
    assert 'I rarely visited' in other and 'Reaction to clue_014' in other and 'clue_017' not in other
    found = replace(initial_game_state, completed_objective_ids=stages, discovered_clue_ids=('clue_017',))
    confronted = prompt(found, ('clue_017',))
    assert 'Reaction to clue_017' in confronted and 'I rarely visited' not in confronted
    after = prompt(replace(found, completed_objective_ids=stages + (reaction_marker('suspect_002', 'clue_017'),)))
    assert 'admits he had access' in after and 'I rarely visited' not in after
