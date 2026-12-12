"""Sprint 1 / A2: check timeline timestamp parsing."""

import pytest

from src.case_engine.temporal import TemporalCertainty, parse_timestamp

pytestmark = pytest.mark.sprint1


def test_parser_splits_the_text_from_its_certainty_label():
    for timestamp, text, certainty in (
        ("approx. 10 years before Day 1 [approximate]", "approx. 10 years before Day 1",
         TemporalCertainty.APPROXIMATE),
        ("Day 1, evening [estimated]", "Day 1, evening", TemporalCertainty.ESTIMATED),
        ("Day 1, 9:17 PM displayed [unverified]", "Day 1, 9:17 PM displayed",
         TemporalCertainty.UNVERIFIED),
    ):
        result = parse_timestamp(timestamp)
        assert (result.text, result.certainty) == (text, certainty)


@pytest.mark.parametrize("timestamp, error, message", [
    ("Day 1 at 9 PM", ValueError, "no trailing certainty tag"),  # never assumed to be exact
    ("Day 1 at 9 PM [exact]", ValueError, "unrecognised certainty tag"),
    (123, TypeError, "timestamp must be a str"),
])
def test_invalid_timestamp_is_rejected(timestamp, error, message):
    with pytest.raises(error, match=message):
        parse_timestamp(timestamp)
