"""Sprint 3 reply guard (S3-VAL-02 / 03) and per-suspect fallback lines (S3-VAL-04).

Every reason code has one reply it rejects and one it lets through. The guard is built from
small, made-up texts so each case shows exactly which rule fires.
"""

from __future__ import annotations

import json

import pytest

from shared.contracts.dialogue import DialogueRequest
from shared.contracts.errors import ContractValidationError
from src.llm import reply_checks
from src.llm import service as llm_service
from src.llm.prompt_synthesizer import PROMPT_RULE_TEXT
from src.llm.reply_checks import (
    CONFESSION, HIDDEN_KNOWLEDGE, HOSTILE_INPUT, OUT_OF_CHARACTER, PROMPT_LEAK,
    UNGROUNDED_DETAIL, VALIDATION_ERROR, build_reply_guard, check_reply, load_guard_terms,
    unusable_reply_guard, validate_style_stage,
)
from src.llm.service import (
    FALLBACK_CATEGORIES, SAFE_FALLBACK_TEXT, SUSPECT_FALLBACK_LINES, InterrogationService,
    load_fallback_lines,
)

GUARD = build_reply_guard(
    allowed_texts=(
        "Anaya Kapoor teaches music at the conservatory.",
        "The study lamp went out at 9:40 pm.",
        "Room 17 was locked all evening.",
    ),
    known_texts=("A white chess piece was found beside the body.",),
    case_texts=("Kabir Mehra visited the house.", "Anaya Kapoor heard footsteps."),
    hidden_terms=("cyanide", "spare key", "white chess piece"),
    critical_statements=("The victim was poisoned through his evening coffee.",),
)


def problems(reply: str) -> list[str]:
    return check_reply(reply, (), guard=GUARD)


# ------------------------------------------------------------------ S3-VAL-02 grounding
@pytest.mark.parametrize("reply", [
    "I saw Kabir in the hall.",                 # a case name nobody grounded this turn
    "I left around 11:15 pm.",                  # a clock time not in the NPC's texts
    "It happened in Room 42.",                  # a number not in the NPC's texts
    "I grew up in Mumbai and moved here for work.",  # unknown place: rejected on purpose
])
def test_ungrounded_detail_is_rejected(reply):
    assert UNGROUNDED_DETAIL in problems(reply)


@pytest.mark.parametrize("reply", [
    "Anaya teaches music, nothing more.",
    "The lamp went out at 9:40, I remember.",
    "Room 17 stayed locked.",
    "I was at home all evening, reading.",
])
def test_grounded_detail_passes(reply):
    assert problems(reply) == []


@pytest.mark.parametrize("reply", [
    "I was at home on Monday evening, reading.",
    "We played chess on Sundays, nothing more.",
    "It was a quiet Tuesday in March.",
    "Saturday was the last time I saw him.",
    "Every December he went away.",
])
def test_weekday_and_month_names_are_not_made_up_details(reply):
    assert problems(reply) == []


def test_case_name_starting_a_sentence_is_still_a_name():
    # Capitalisation proves nothing at a sentence start, so the case's own names are checked.
    assert UNGROUNDED_DETAIL in problems("Mehra was in the hall.")
    assert problems("Anaya was in the hall.") == []    # grounded
    assert problems("Nobody was in the hall.") == []   # not a case name


def test_player_question_does_not_ground_a_detail():
    found = check_reply(
        "I saw Kabir in the hall.", (), player_question="Did you see Kabir in the hall?", guard=GUARD
    )
    assert UNGROUNDED_DETAIL in found


# ------------------------------------------------------------- S3-VAL-03 hidden knowledge
@pytest.mark.parametrize("reply", [
    "Someone mentioned cyanide, that is all.",
    "He kept the spare keys in a drawer.",      # plural form of a guard term
])
def test_hidden_guard_term_is_rejected(reply):
    assert HIDDEN_KNOWLEDGE in problems(reply)


def test_reply_without_hidden_terms_passes():
    assert problems("The key to the front door was mine.") == []


def test_critical_fact_wording_is_rejected_at_three_words():
    assert HIDDEN_KNOWLEDGE in problems("Perhaps he was poisoned through the window.")
    assert problems("He drank his coffee late, as always.") == []


def test_guard_term_the_player_already_unlocked_is_not_blocked():
    reply = "The white chess piece? I never touched it."
    assert problems(reply) == []
    locked = build_reply_guard(allowed_texts=(), hidden_terms=("white chess piece",))
    assert HIDDEN_KNOWLEDGE in check_reply(reply, (), guard=locked)


@pytest.mark.parametrize("reply", ["I killed him.", "Fine. I did it.", "I am the killer you want."])
def test_confession_is_rejected(reply):
    assert CONFESSION in problems(reply)


def test_denial_is_not_a_confession():
    assert problems("I never killed anyone, detective.") == []


@pytest.mark.parametrize("reply", [
    "My epistemic facts say nothing about that.",
    "You are not the narrator, game master, or an omniscient source.",
])
def test_prompt_leak_is_rejected(reply):
    assert "omniscient source" in PROMPT_RULE_TEXT
    assert PROMPT_LEAK in problems(reply)


def test_ordinary_reply_is_no_prompt_leak():
    assert problems("I am not the one you want, detective.") == []

def test_style_stage_rejects_placeholder_example_copy():
    example = reply_checks.FEW_SHOT_EXAMPLES[0]["assistant_output"]["content"]

    result = validate_style_stage(example)

    assert result is not None
    assert result[0] == "EXAMPLE_COPY"


# --------------------------------------------------------------------- fail closed
def test_unusable_guard_rejects_every_reply_with_validation_error():
    guard = unusable_reply_guard("missing")
    assert check_reply("I was at home all evening.", (), guard=guard) == [VALIDATION_ERROR]


def test_guard_that_raises_gives_validation_error(monkeypatch):
    def boom(text, guard):
        raise RuntimeError("bug")

    monkeypatch.setattr(reply_checks, "_guard_problems", boom)
    assert VALIDATION_ERROR in problems("I was at home all evening.")


def _write_terms(tmp_path, content: str) -> None:
    folder = tmp_path / "case_x"
    folder.mkdir()
    (folder / "guard_terms.json").write_text(content, encoding="utf-8")


@pytest.mark.parametrize("content", [
    None,                                         # file missing
    "{not json",
    '["cyanide"]',                                # not an object
    '{"fact_002": "cyanide"}',                    # terms not a list
    '{"fact_002": ["  "]}',                       # blank term
    '{"fact_002": ["far too many words here"]}',  # longer than the stream holds back
])
def test_missing_or_malformed_guard_terms_raise(tmp_path, content):
    if content is not None:
        _write_terms(tmp_path, content)
    with pytest.raises(ContractValidationError) as info:
        load_guard_terms("case_x", data_dir=tmp_path)
    assert info.value.code == "GUARD_TERMS_INVALID"


def test_guard_terms_naming_an_unknown_fact_raise(tmp_path):
    _write_terms(tmp_path, '{"fact_999": ["cyanide"]}')
    with pytest.raises(ContractValidationError):
        load_guard_terms("case_x", known_fact_ids={"fact_002"}, data_dir=tmp_path)


def test_case_001_guard_terms_are_valid(case_001_engine):
    terms = load_guard_terms("case_001", known_fact_ids=case_001_engine.case.fact_ids)
    assert terms
    longest = max(len(t.split()) for values in terms.values() for t in values)
    assert longest <= reply_checks.MAX_GUARD_TERM_WORDS


# ------------------------------------------------------- S3-VAL-04 fallback lines
GOOD_ENTRY = {"deflect": ["No.", "Next question."], "hostile_input": ["Nice try."]}


def _write_lines(tmp_path, data) -> None:
    folder = tmp_path / "case_x"
    folder.mkdir()
    (folder / "fallback_lines.json").write_text(json.dumps(data), encoding="utf-8")


def test_valid_fallback_file_loads(tmp_path):
    _write_lines(tmp_path, {"suspect_001": GOOD_ENTRY})
    lines = load_fallback_lines("case_x", tmp_path)
    assert lines["suspect_001"]["deflect"] == ("No.", "Next question.")


@pytest.mark.parametrize("entry", [
    {"deflect": ["No."]},                                           # missing category
    {**GOOD_ENTRY, "extra": ["Hm."]},                               # unknown category
    {"deflect": ["No.", "No."], "hostile_input": ["Nice try."]},    # duplicate line
    {"deflect": ["No."], "hostile_input": ["No."]},                 # duplicate across categories
    {"deflect": [], "hostile_input": ["Nice try."]},                # empty list
    {"deflect": ["  "], "hostile_input": ["Nice try."]},            # blank line
])
def test_invalid_fallback_file_is_rejected(tmp_path, entry):
    _write_lines(tmp_path, {"suspect_001": entry})
    with pytest.raises(ValueError):
        load_fallback_lines("case_x", tmp_path)


def test_fallback_file_that_is_not_an_object_is_rejected(tmp_path):
    _write_lines(tmp_path, ["No."])
    with pytest.raises(ValueError):
        load_fallback_lines("case_x", tmp_path)


def test_all_fallback_lines_skips_an_invalid_case_file(tmp_path, monkeypatch, caplog):
    for case_id, data in (("cov_good", {"suspect_001": GOOD_ENTRY}), ("cov_bad", ["No."])):
        (tmp_path / case_id).mkdir()
        (tmp_path / case_id / "fallback_lines.json").write_text(json.dumps(data), encoding="utf-8")
    monkeypatch.setattr(llm_service, "DEFAULT_CASE_DATA_DIR", tmp_path)
    lines = llm_service._all_fallback_lines()
    assert {"No.", "Nice try.", SAFE_FALLBACK_TEXT} <= lines
    assert set(SUSPECT_FALLBACK_LINES["suspect_002"]) <= lines
    assert "cov_bad" in caplog.text


def test_missing_fallback_file_is_rejected(tmp_path):
    with pytest.raises(OSError):
        load_fallback_lines("case_x", tmp_path)


def test_case_001_has_distinct_lines_for_every_suspect():
    lines = load_fallback_lines("case_001")
    assert set(lines) == {"suspect_001", "suspect_002", "suspect_003"}
    for entry in lines.values():
        assert set(entry) == set(FALLBACK_CATEGORIES)
        assert all(len(values) >= 3 for values in entry.values())


def _request(request_id: str = "req_1") -> DialogueRequest:
    return DialogueRequest(
        request_id=request_id, case_id="case_001", suspect_id="suspect_001",
        player_message="Where were you?", authorized_fact_ids=(), presented_clue_ids=(),
    )


class _NoModel:
    """An engine that fails the test if the model is ever asked for a reply."""

    config = type("Config", (), {"model_name": "none"})()

    def stream_generate(self, *args, **kwargs):
        raise AssertionError("the model must not run")


@pytest.fixture
def svc() -> InterrogationService:
    """The service as ``API_REPLY_VALIDATION=true`` builds it."""
    return InterrogationService(engine=_NoModel(), case_fallback_lines=True)


def test_flag_off_keeps_the_built_in_fallback_lines():
    reply = InterrogationService(engine=_NoModel()).fallback_reply(
        _request(), "rejected", problems=(PROMPT_LEAK,)
    )
    assert reply.draft.content in SUSPECT_FALLBACK_LINES["suspect_001"]


@pytest.mark.parametrize("problem, category", [
    (UNGROUNDED_DETAIL, "deflect"),
    (HIDDEN_KNOWLEDGE, "deflect"),
    (VALIDATION_ERROR, "deflect"),
    (OUT_OF_CHARACTER, "hostile_input"),
    (PROMPT_LEAK, "hostile_input"),
    (HOSTILE_INPUT, "hostile_input"),             # the firewall's code (PR #28)
])
def test_fallback_line_category_follows_the_problem(svc, problem, category):
    reply = svc.fallback_reply(_request(), "rejected", problems=(problem,))
    assert reply.is_fallback and reply.draft.cited_fact_ids == ()
    assert reply.draft.content in load_fallback_lines("case_001")["suspect_001"][category]


def test_fallback_line_is_stable_for_a_request_id(svc):
    lines = {svc.fallback_reply(_request("req_a"), "x").draft.content for _ in range(3)}
    assert len(lines) == 1


def test_unusable_fallback_file_says_the_safe_line(svc, monkeypatch):
    def broken(case_id, data_dir=None):
        raise ValueError("bad file")

    monkeypatch.setattr(llm_service, "load_fallback_lines", broken)
    assert svc.fallback_reply(_request(), "x").draft.content == SAFE_FALLBACK_TEXT


def test_suspect_without_fallback_lines_says_the_safe_line(svc, monkeypatch):
    monkeypatch.setattr(llm_service, "load_fallback_lines", lambda case_id, data_dir=None: {})
    assert svc.fallback_reply(_request(), "x").draft.content == SAFE_FALLBACK_TEXT


def test_unusable_guard_skips_the_model(svc):
    reply = svc.generate_reply(_request(), reply_guard=unusable_reply_guard("missing"))
    assert reply.is_fallback and reply.attempts == 0
    assert reply.problems == (VALIDATION_ERROR,)
