"""Sprint 1 / A2: check timeline timestamp parsing."""

import pytest

from src.case_engine.temporal import TemporalCertainty, parse_timestamp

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

    # Verify: the text and the certainty tag are split apart.
    assert result.certainty is TemporalCertainty.APPROXIMATE
    assert result.text == "approx. 10 years before Day 1"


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
