import pytest

from src.llm.reply_checks import check_reply

ID_PROBLEM = "out of character or exposes internal ids"


@pytest.mark.parametrize(
    "reply",
    [
        "That is in fact_029, detective.",
        "Fact 029 is something I am hiding.",
        "Look at clue_015 again.",
        "Clue #15 proves nothing.",
        "fact-028 is not my concern.",
    ],
)
def test_internal_ids_are_rejected_even_when_spoken(reply):
    assert ID_PROBLEM in check_reply(reply)


@pytest.mark.parametrize(
    "reply",
    [
        "The facts speak for themselves, detective.",
        "You have 15 clues and still no answer.",
        "In fact, 29 people saw me at dinner.",
    ],
)
def test_ordinary_speech_is_accepted(reply):
    assert check_reply(reply) == []
