"""Sprint 1 / A2: check timeline timestamp parsing and event ordering."""

import pytest

from src.case_engine import CaseEngine
from src.case_engine.temporal import (
    OrderBasis,
    OrderRelation,
    OrderingAssumption,
    TemporalCertainty,
    TemporalFrame,
    derive_ordering,
    parse_timestamp,
)

pytestmark = pytest.mark.sprint1


def test_every_case_timeline_timestamp_has_a_supported_certainty(case_001_engine):
    # Check the certainty label on every real timeline event.
    for event in case_001_engine.list_timeline_events():
        details = case_001_engine.temporal_descriptor(event.timeline_event_id)
        assert isinstance(details.certainty, TemporalCertainty)


def test_parser_reads_approximate_years_before_day_one():
    # Arrange: use a timestamp that says the event happened about 10 years earlier.
    timestamp = "approx. 10 years before Day 1 [approximate]"

    # Act: parse the timestamp.
    result = parse_timestamp(timestamp)

    # Verify: 10 years are converted to 120 months.
    assert result.certainty is TemporalCertainty.APPROXIMATE
    assert result.frame is TemporalFrame.PRE_DAY_1
    assert result.offset_before_day_1.months == 120


def test_parser_reads_estimated_and_unverified_labels():
    # Act: parse two timestamps with different certainty labels.
    estimated = parse_timestamp("Day 1, evening [estimated]")
    unverified = parse_timestamp("Day 1, 9:17 PM displayed [unverified]")

    # Verify: each timestamp keeps the label written in the source.
    assert estimated.certainty is TemporalCertainty.ESTIMATED
    assert unverified.certainty is TemporalCertainty.UNVERIFIED


def test_timestamp_without_certainty_label_is_rejected():
    # A timestamp must not be treated as exact when no label is supplied.
    with pytest.raises(ValueError, match="no trailing certainty tag"):
        parse_timestamp("Day 1 at 9 PM")


def test_unknown_certainty_label_is_rejected():
    # [exact] is not one of the certainty labels supported by this project.
    with pytest.raises(ValueError, match="unrecognised certainty tag"):
        parse_timestamp("Day 1 at 9 PM [exact]")


def test_timestamp_value_must_be_text():
    # The parser accepts a string, not a number.
    with pytest.raises(TypeError, match="timestamp must be a str"):
        parse_timestamp(123)


def test_larger_year_offset_means_the_event_was_earlier():
    # Arrange: 10 years before Day 1 is earlier than 7 years before Day 1.
    older = parse_timestamp("approx. 10 years before Day 1 [approximate]")
    newer = parse_timestamp("approx. 7 years before Day 1 [approximate]")

    # Act: compare the two timestamps.
    relation, basis, reason = derive_ordering(older, newer)

    # Verify: the stated offsets establish the order.
    assert relation is OrderRelation.BEFORE
    assert basis is OrderBasis.STATED_OFFSET
    assert reason != ""


def test_two_day_one_events_are_not_ordered_without_evidence():
    # Both timestamps only say that the events happened on Day 1.
    first = parse_timestamp("Day 1, evening [undetermined]")
    second = parse_timestamp("Day 1, night [undetermined]")

    # Act: compare the timestamps.
    relation, basis, reason = derive_ordering(first, second)

    # Verify: the source does not prove which event came first.
    assert relation is OrderRelation.UNDETERMINED
    assert basis is OrderBasis.NOT_ESTABLISHED
    assert reason != ""


def test_unanchored_event_is_not_guessed_before_or_after_day_one():
    # One timestamp does not give a reliable position relative to Day 1.
    unanchored = parse_timestamp(
        "before Rishabh's death; exact time unknown [undetermined]"
    )
    day_one = parse_timestamp("Day 1, about 3 hours before death [approximate]")

    # Act: compare the timestamps.
    relation, basis, reason = derive_ordering(unanchored, day_one)

    # Verify: no order is invented when the source is unclear.
    assert relation is OrderRelation.UNDETERMINED
    assert basis is OrderBasis.NOT_ESTABLISHED
    assert reason != ""


def test_approved_human_assumption_can_order_two_unresolved_events(project_case_data_root):
    # Arrange: the narrative owner has approved this event order for the test.
    approved_order = OrderingAssumption(
        earlier_event_id="event_009",
        later_event_id="event_010",
        basis_text="Approved by the narrative owner for this test fixture.",
    )

    # Act: load the case with that approved assumption.
    engine = CaseEngine.load(
        "case_001",
        project_case_data_root,
        ordering_assumptions=(approved_order,),
    )
    result = engine.compare_events("event_009", "event_010")

    # Verify: the result shows the approved order and its source.
    assert result.relation is OrderRelation.BEFORE
    assert result.basis is OrderBasis.APPROVED_ASSUMPTION
