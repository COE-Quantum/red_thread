"""Sprint 1 / A2: check how the CaseEngine reads case records."""

import pytest

from shared.contracts.errors import PermissionDeniedError, ResourceNotFoundError
from src.case_engine.temporal import OrderRelation

pytestmark = pytest.mark.sprint1


def test_engine_loads_case_and_its_three_suspects(case_001_engine):
    # Verify the engine opened the correct case and its suspects.
    assert case_001_engine.case_id == "case_001"
    assert len(case_001_engine.list_suspects()) == 3
    assert case_001_engine.victim_id == case_001_engine.case.victim_id


def test_engine_keeps_the_order_from_case_json(case_001_engine):
    # Arrange: read the order written in case.json.
    case = case_001_engine.case

    # Verify: the engine returns records in that same order.
    suspect_ids = []
    for suspect in case_001_engine.list_suspects():
        suspect_ids.append(suspect.suspect_id)

    fact_ids = []
    for fact in case_001_engine.list_facts():
        fact_ids.append(fact.fact_id)

    clue_ids = []
    for clue in case_001_engine.list_clues():
        clue_ids.append(clue.clue_id)

    event_ids = []
    for event in case_001_engine.list_timeline_events():
        event_ids.append(event.timeline_event_id)

    assert tuple(suspect_ids) == case.suspect_ids
    assert tuple(fact_ids) == case.fact_ids
    assert tuple(clue_ids) == case.clue_ids
    assert tuple(event_ids) == case.timeline_event_ids


def test_engine_can_find_a_fact_and_a_suspect(case_001_engine):
    # Arrange: take one ID from the real case.
    fact_id = case_001_engine.case.fact_ids[0]
    suspect_id = case_001_engine.case.suspect_ids[0]

    # Act: find the records by their IDs.
    fact = case_001_engine.get_fact(fact_id)
    suspect = case_001_engine.get_suspect(suspect_id)

    # Verify: the returned records have the requested IDs.
    assert fact.fact_id == fact_id
    assert suspect.suspect_id == suspect_id


def test_engine_finds_clues_linked_to_a_fact(case_001_engine):
    # Arrange: select one fact.
    fact = case_001_engine.list_facts()[0]

    # Act: ask the engine for clues connected to that fact.
    related_clues = case_001_engine.clues_for_fact(fact.fact_id)

    # Verify: every returned clue refers to the selected fact.
    for clue in related_clues:
        assert fact.fact_id in clue.related_fact_ids


def test_unknown_fact_id_returns_not_found_error(case_001_engine):
    # Act and verify: an ID that is not in this case cannot be found.
    with pytest.raises(ResourceNotFoundError):
        case_001_engine.get_fact("fact_missing")


def test_case_engine_does_not_allow_changes(case_001_engine):
    # Verify: the CaseEngine is read-only.
    with pytest.raises(PermissionDeniedError):
        case_001_engine.case_id = "another_case"


def test_engine_does_not_guess_order_between_two_day_one_events(case_001_engine):
    # These two events do not have enough information to decide which came first.
    result = case_001_engine.compare_events("event_009", "event_010")

    assert result.relation is OrderRelation.UNDETERMINED


def test_engine_places_an_old_event_before_a_day_one_event(case_001_engine):
    # The first event is dated before Day 1; the second is on Day 1.
    result = case_001_engine.compare_events("event_001", "event_008")

    assert result.relation is OrderRelation.BEFORE


def test_engine_lists_event_pairs_whose_order_is_unknown(case_001_engine):
    # Act: ask which timeline pairs cannot yet be ordered.
    unresolved_pairs = case_001_engine.unresolved_ordering_pairs()

    # Verify: at least one pair is unresolved, and none is marked as ordered.
    assert len(unresolved_pairs) > 0
    for pair in unresolved_pairs:
        assert pair.relation is OrderRelation.UNDETERMINED
