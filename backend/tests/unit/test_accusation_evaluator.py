"""Sprint 3 / S3-ENG-01: check the deterministic accusation evaluator.

Case 001 has no authored canonical resolution yet, so the verdict tests use an
explicit resolution built here. It is a TEST FIXTURE ONLY and says nothing
about who the real culprit is. Its IDs are taken from the real case, by
position, so that they pass the evaluator's checks against the Case Engine.
"""

import json
from dataclasses import replace

import pytest

from shared.contracts.accusation import (
    MAX_SCORE,
    AccusationResult,
    AccusationSubmission,
    CanonicalResolution,
    ResolutionFact,
    Verdict,
    normalize_motive,
)
from shared.contracts.errors import ContractValidationError, ResourceNotFoundError
from src.case_engine import CaseEngine
from src.case_engine.accusation_evaluator import (
    CULPRIT_POINTS,
    EVIDENCE_POINTS,
    MOTIVE_POINTS,
    RESOLUTION_FILE,
    AccusationEvaluator,
)
from src.case_engine.loader import DEFAULT_DATA_ROOT
from src.case_engine.proposals import PROPOSED_ORDERING_ASSUMPTIONS
from src.case_engine.temporal import OrderRelation

pytestmark = pytest.mark.sprint3

ACCEPTED_MOTIVES = ("Silence a witness", "Protect a hidden secret")


# ------------------------------------------------------------------- fixtures


@pytest.fixture
def culprit_id(case_001_engine):
    return case_001_engine.case.suspect_ids[0]


@pytest.fixture
def innocent_id(case_001_engine):
    return case_001_engine.case.suspect_ids[1]


@pytest.fixture
def essential_clue_ids(case_001_engine):
    return case_001_engine.case.clue_ids[:3]


@pytest.fixture
def irrelevant_clue_ids(case_001_engine):
    return case_001_engine.case.clue_ids[3:5]


@pytest.fixture
def resolution(case_001_engine, culprit_id, essential_clue_ids):
    # TEST FIXTURE ONLY: controlled ground truth, not the canon of case_001.
    return CanonicalResolution(
        case_id=case_001_engine.case_id,
        culprit_suspect_id=culprit_id,
        accepted_motives=ACCEPTED_MOTIVES,
        essential_clue_ids=essential_clue_ids,
        revealed_fact_ids=case_001_engine.case.fact_ids[:2],
    )


@pytest.fixture
def evaluator(case_001_engine, resolution):
    return AccusationEvaluator(case_001_engine, resolution)


def accuse(suspect_id, motive=ACCEPTED_MOTIVES[0], clue_ids=()):
    return AccusationSubmission(suspect_id, motive, tuple(clue_ids))


# -------------------------------------------------------------------- verdicts


def test_perfect_conviction(evaluator, culprit_id, essential_clue_ids):
    # Act: right suspect, accepted motive, every essential clue.
    result = evaluator.evaluate(accuse(culprit_id, clue_ids=essential_clue_ids))

    # Verify
    assert result.verdict is Verdict.PERFECT_CONVICTION
    assert result.score == MAX_SCORE
    assert result.culprit_correct is True
    assert result.motive_correct is True
    assert result.submitted_essential_clue_ids == essential_clue_ids
    assert result.missing_essential_clue_ids == ()


def test_right_suspect_and_clues_but_wrong_motive_is_incomplete(
    evaluator, culprit_id, essential_clue_ids
):
    result = evaluator.evaluate(
        accuse(culprit_id, motive="Jealousy over a promotion", clue_ids=essential_clue_ids)
    )

    assert result.verdict is Verdict.INCOMPLETE_CASE
    assert result.culprit_correct is True
    assert result.motive_correct is False
    assert result.missing_essential_clue_ids == ()


def test_right_suspect_without_any_clues_is_incomplete(
    evaluator, culprit_id, essential_clue_ids
):
    result = evaluator.evaluate(accuse(culprit_id))

    assert result.verdict is Verdict.INCOMPLETE_CASE
    assert result.motive_correct is True
    assert result.submitted_essential_clue_ids == ()
    assert result.missing_essential_clue_ids == essential_clue_ids


def test_right_suspect_with_some_essential_clues_missing_is_incomplete(
    evaluator, culprit_id, essential_clue_ids
):
    result = evaluator.evaluate(accuse(culprit_id, clue_ids=essential_clue_ids[:2]))

    assert result.verdict is Verdict.INCOMPLETE_CASE
    assert result.submitted_essential_clue_ids == essential_clue_ids[:2]
    assert result.missing_essential_clue_ids == essential_clue_ids[2:]


def test_wrong_suspect_is_a_wrongful_accusation(evaluator, innocent_id):
    result = evaluator.evaluate(accuse(innocent_id))

    assert result.verdict is Verdict.WRONGFUL_ACCUSATION
    assert result.culprit_correct is False
    assert "incorrect" in result.explanation


def test_wrong_suspect_stays_wrongful_even_with_correct_motive_and_evidence(
    evaluator, innocent_id, essential_clue_ids
):
    # Act: everything else is right, but the accused person is not the culprit.
    result = evaluator.evaluate(accuse(innocent_id, clue_ids=essential_clue_ids))

    # Verify: the verdict and score do not credit the motive or evidence, and the
    # result does not reveal which clues or motive belong to the real culprit.
    assert result.verdict is Verdict.WRONGFUL_ACCUSATION
    assert result.score == 0
    assert result.motive_correct is False
    assert result.submitted_essential_clue_ids == ()
    assert result.missing_essential_clue_ids == ()


def test_irrelevant_extra_clues_do_not_hurt_a_correct_accusation(
    evaluator, culprit_id, essential_clue_ids, irrelevant_clue_ids
):
    result = evaluator.evaluate(
        accuse(culprit_id, clue_ids=essential_clue_ids + irrelevant_clue_ids)
    )

    assert result.verdict is Verdict.PERFECT_CONVICTION
    assert result.score == MAX_SCORE
    assert result.submitted_essential_clue_ids == essential_clue_ids


def test_irrelevant_clues_do_not_replace_essential_ones(
    evaluator, culprit_id, irrelevant_clue_ids
):
    result = evaluator.evaluate(accuse(culprit_id, clue_ids=irrelevant_clue_ids))

    assert result.verdict is Verdict.INCOMPLETE_CASE
    assert result.submitted_essential_clue_ids == ()


# ------------------------------------------------------- invalid accusations


def test_unknown_suspect_id_is_rejected(evaluator):
    with pytest.raises(ResourceNotFoundError) as caught:
        evaluator.evaluate(accuse("suspect_999"))

    assert caught.value.code == "ACCUSATION_UNKNOWN_SUSPECT"


def test_the_victim_cannot_be_accused(evaluator, case_001_engine):
    with pytest.raises(ResourceNotFoundError) as caught:
        evaluator.evaluate(accuse(case_001_engine.victim_id))

    assert caught.value.code == "ACCUSATION_UNKNOWN_SUSPECT"


def test_unknown_clue_id_is_rejected(evaluator, culprit_id):
    with pytest.raises(ResourceNotFoundError) as caught:
        evaluator.evaluate(accuse(culprit_id, clue_ids=("clue_001", "clue_999")))

    assert caught.value.code == "ACCUSATION_UNKNOWN_CLUE"
    assert caught.value.details == ("clue_999",)


def test_duplicate_clue_ids_are_rejected(evaluator, culprit_id, essential_clue_ids):
    clue_id = essential_clue_ids[0]

    with pytest.raises(ContractValidationError) as caught:
        evaluator.evaluate(accuse(culprit_id, clue_ids=(clue_id, clue_id)))

    assert caught.value.code == "ACCUSATION_CLUE_DUPLICATE"
    assert caught.value.details == (clue_id,)


def test_evaluator_only_accepts_accusation_objects(evaluator):
    with pytest.raises(TypeError):
        evaluator.evaluate({"suspect_id": "suspect_001"})


@pytest.mark.parametrize(
    "bad_kwargs",
    [
        {"suspect_id": " ", "motive": "x"},
        {"suspect_id": "suspect_001", "motive": ""},
        {"suspect_id": "suspect_001", "motive": "x", "supporting_clue_ids": ["clue_001"]},
        {"suspect_id": "suspect_001", "motive": "x", "supporting_clue_ids": ("",)},
        {"suspect_id": "suspect_001", "motive": "x", "supporting_clue_ids": (1,)},
    ],
)
def test_submission_contract_rejects_malformed_values(bad_kwargs):
    with pytest.raises((TypeError, ValueError)):
        AccusationSubmission(**bad_kwargs)


# ------------------------------------------------------------ motive matching


@pytest.mark.parametrize(
    "motive",
    [
        "silence a witness",
        "SILENCE A WITNESS",
        "  Silence \t a\n witness  ",
        "protect a hidden secret",
    ],
)
def test_motive_ignores_case_and_extra_whitespace(evaluator, culprit_id, motive):
    result = evaluator.evaluate(accuse(culprit_id, motive=motive))

    assert result.motive_correct is True


@pytest.mark.parametrize(
    "motive",
    [
        "silence",
        "silence a",
        "a witness",
        "silence a witness and take the money",
        "I did not want to silence a witness",
        "silence a witnes",
        "silence a witness / protect a hidden secret",
    ],
)
def test_motive_is_not_matched_by_substring_or_contradiction(evaluator, culprit_id, motive):
    result = evaluator.evaluate(accuse(culprit_id, motive=motive))

    assert result.motive_correct is False


def test_normalize_motive_only_changes_case_and_whitespace():
    assert normalize_motive("  Hello \t  WORLD\n") == "hello world"
    assert normalize_motive("Hello, world") == "hello, world"


# --------------------------------------------------------------------- scoring


@pytest.mark.parametrize(
    ("motive_ok", "clue_count", "expected_score"),
    [
        (True, 3, 100),
        (True, 2, 86),  # 40 + 20 + (40 * 2 // 3)
        (True, 1, 73),  # 40 + 20 + (40 * 1 // 3)
        (True, 0, 60),
        (False, 3, 80),
        (False, 0, 40),
    ],
)
def test_score_for_a_correct_suspect(
    evaluator, culprit_id, essential_clue_ids, motive_ok, clue_count, expected_score
):
    motive = ACCEPTED_MOTIVES[0] if motive_ok else "Jealousy over a promotion"

    result = evaluator.evaluate(
        accuse(culprit_id, motive=motive, clue_ids=essential_clue_ids[:clue_count])
    )

    assert result.score == expected_score


def test_score_weights_add_up_to_the_maximum():
    assert CULPRIT_POINTS + MOTIVE_POINTS + EVIDENCE_POINTS == MAX_SCORE


def test_wrongful_accusation_never_gets_a_perfect_score(
    evaluator, case_001_engine, culprit_id, essential_clue_ids
):
    for suspect_id in case_001_engine.case.suspect_ids:
        if suspect_id == culprit_id:
            continue
        result = evaluator.evaluate(accuse(suspect_id, clue_ids=essential_clue_ids))
        assert result.score < MAX_SCORE


def test_only_a_perfect_conviction_scores_the_maximum(
    evaluator, culprit_id, essential_clue_ids
):
    attempts = [
        accuse(culprit_id, clue_ids=essential_clue_ids),
        accuse(culprit_id, clue_ids=essential_clue_ids[:2]),
        accuse(culprit_id, motive="Jealousy", clue_ids=essential_clue_ids),
        accuse(culprit_id),
    ]

    for attempt in attempts:
        result = evaluator.evaluate(attempt)
        assert (result.score == MAX_SCORE) == (result.verdict is Verdict.PERFECT_CONVICTION)


# ----------------------------------------------------------------- determinism


def test_same_accusation_always_gives_the_same_result(
    case_001_engine, resolution, culprit_id, essential_clue_ids
):
    accusation = accuse(culprit_id, clue_ids=essential_clue_ids[:2])
    first_evaluator = AccusationEvaluator(case_001_engine, resolution)
    second_evaluator = AccusationEvaluator(case_001_engine, resolution)

    results = [
        first_evaluator.evaluate(accusation),
        first_evaluator.evaluate(accusation),
        second_evaluator.evaluate(accusation),
    ]

    assert results[0] == results[1] == results[2]


def test_order_of_submitted_clues_does_not_change_the_result(
    evaluator, culprit_id, essential_clue_ids
):
    forward = evaluator.evaluate(accuse(culprit_id, clue_ids=essential_clue_ids))
    backward = evaluator.evaluate(accuse(culprit_id, clue_ids=essential_clue_ids[::-1]))

    assert forward == backward


# ------------------------------------------------------ structured result


def test_result_carries_every_debrief_field(
    evaluator, case_001_engine, resolution, culprit_id
):
    result = evaluator.evaluate(accuse(culprit_id))

    assert isinstance(result, AccusationResult)
    assert result.case_id == case_001_engine.case_id
    assert isinstance(result.verdict, Verdict)
    assert isinstance(result.score, int)
    assert isinstance(result.explanation, str) and result.explanation.strip()
    assert len(result.timeline) == len(case_001_engine.case.timeline_event_ids)
    assert result.revealed_facts == tuple(
        ResolutionFact(fact.fact_id, fact.statement)
        for fact in (case_001_engine.get_fact(i) for i in resolution.revealed_fact_ids)
    )


def test_every_verdict_reveals_the_same_canonical_timeline_and_facts(
    evaluator, culprit_id, innocent_id, essential_clue_ids
):
    perfect = evaluator.evaluate(accuse(culprit_id, clue_ids=essential_clue_ids))
    incomplete = evaluator.evaluate(accuse(culprit_id))
    wrongful = evaluator.evaluate(accuse(innocent_id))

    assert perfect.timeline == incomplete.timeline == wrongful.timeline
    assert perfect.revealed_facts == incomplete.revealed_facts == wrongful.revealed_facts


def test_incomplete_explanation_does_not_spell_out_what_is_missing(
    evaluator, case_001_engine, culprit_id, essential_clue_ids
):
    result = evaluator.evaluate(
        accuse(culprit_id, motive="Jealousy", clue_ids=essential_clue_ids[:1])
    )

    text = result.explanation.casefold()
    assert "motive" in text and "evidence" in text
    for motive in ACCEPTED_MOTIVES:
        assert motive.casefold() not in text
    for clue_id in essential_clue_ids:
        assert clue_id not in text
        assert case_001_engine.get_clue(clue_id).title.casefold() not in text


def test_wrongful_explanation_names_the_accused_but_not_the_real_culprit(
    evaluator, case_001_engine, culprit_id, innocent_id
):
    result = evaluator.evaluate(accuse(innocent_id))

    assert case_001_engine.get_suspect(innocent_id).name in result.explanation
    assert case_001_engine.get_suspect(culprit_id).name not in result.explanation
    assert culprit_id not in result.explanation


# ------------------------------------------------------------ result contract


def _result_values(**changes):
    values = {
        "case_id": "case_001",
        "verdict": Verdict.INCOMPLETE_CASE,
        "score": 60,
        "culprit_correct": True,
        "motive_correct": True,
        "submitted_essential_clue_ids": (),
        "missing_essential_clue_ids": ("clue_001",),
        "explanation": "Incomplete.",
        "timeline": (),
        "revealed_facts": (),
    }
    values.update(changes)
    return values


def test_result_contract_accepts_consistent_values():
    assert AccusationResult(**_result_values()).score == 60


@pytest.mark.parametrize(
    "changes",
    [
        {"score": 101},
        {"score": -1},
        {"score": True},
        {"verdict": "incomplete_case"},
        {"culprit_correct": False},  # incomplete implies the culprit was right
        {"missing_essential_clue_ids": ()},  # incomplete with nothing missing
        {"score": MAX_SCORE},  # only a perfect conviction may score the maximum
        {"verdict": Verdict.PERFECT_CONVICTION},  # perfect but evidence is missing
        {"verdict": Verdict.WRONGFUL_ACCUSATION},  # wrongful but culprit_correct is True
        {"explanation": " "},
        {"timeline": ["not a tuple"]},
    ],
)
def test_result_contract_rejects_inconsistent_values(changes):
    with pytest.raises((TypeError, ValueError)):
        AccusationResult(**_result_values(**changes))


def test_wrongful_result_cannot_carry_evidence_results():
    values = _result_values(
        verdict=Verdict.WRONGFUL_ACCUSATION,
        score=0,
        culprit_correct=False,
        motive_correct=False,
        missing_essential_clue_ids=("clue_001",),
    )

    with pytest.raises(ValueError):
        AccusationResult(**values)


# ---------------------------------------------- canonical resolution validation


def _resolution_values(case_001_engine, **changes):
    case = case_001_engine.case
    values = {
        "case_id": case.case_id,
        "culprit_suspect_id": case.suspect_ids[0],
        "accepted_motives": ACCEPTED_MOTIVES,
        "essential_clue_ids": case.clue_ids[:3],
        "revealed_fact_ids": case.fact_ids[:2],
    }
    values.update(changes)
    return values


@pytest.mark.parametrize(
    "changes",
    [
        {"accepted_motives": ()},
        {"essential_clue_ids": ()},
        {"revealed_fact_ids": ()},
        {"accepted_motives": ("Same motive", "  SAME   motive ")},
        {"essential_clue_ids": ("clue_001", "clue_001")},
        {"accepted_motives": ("",)},
        {"culprit_suspect_id": " "},
        {"essential_clue_ids": ["clue_001"]},
    ],
)
def test_resolution_contract_rejects_malformed_values(case_001_engine, changes):
    with pytest.raises((TypeError, ValueError)):
        CanonicalResolution(**_resolution_values(case_001_engine, **changes))


def test_resolution_culprit_must_be_a_suspect_the_player_can_accuse(case_001_engine):
    # The Puppeteer is a story entity, not one of the case's selectable suspects.
    resolution = CanonicalResolution(
        **_resolution_values(case_001_engine, culprit_suspect_id="entity_puppeteer")
    )

    with pytest.raises(ContractValidationError) as caught:
        AccusationEvaluator(case_001_engine, resolution)

    assert caught.value.code == "CASE_RESOLUTION_INVALID"
    assert "entity_puppeteer" in caught.value.details[0]


def test_resolution_must_match_the_loaded_case(case_001_engine):
    resolution = CanonicalResolution(**_resolution_values(case_001_engine, case_id="case_002"))

    with pytest.raises(ContractValidationError) as caught:
        AccusationEvaluator(case_001_engine, resolution)

    assert caught.value.code == "CASE_RESOLUTION_INVALID"


def test_resolution_clues_and_facts_must_exist_in_the_case(case_001_engine):
    resolution = CanonicalResolution(
        **_resolution_values(
            case_001_engine,
            essential_clue_ids=("clue_001", "clue_999"),
            revealed_fact_ids=("fact_999",),
        )
    )

    with pytest.raises(ContractValidationError) as caught:
        AccusationEvaluator(case_001_engine, resolution)

    assert any("clue_999" in detail for detail in caught.value.details)
    assert any("fact_999" in detail for detail in caught.value.details)


def test_every_resolution_problem_is_reported_together(case_001_engine):
    resolution = CanonicalResolution(
        **_resolution_values(
            case_001_engine,
            case_id="case_002",
            culprit_suspect_id="suspect_999",
            essential_clue_ids=("clue_999",),
            revealed_fact_ids=("fact_999",),
        )
    )

    with pytest.raises(ContractValidationError) as caught:
        AccusationEvaluator(case_001_engine, resolution)

    assert len(caught.value.details) == 4


def test_evaluator_needs_real_engine_and_resolution_objects(case_001_engine, resolution):
    with pytest.raises(TypeError):
        AccusationEvaluator("case_001", resolution)
    with pytest.raises(TypeError):
        AccusationEvaluator(case_001_engine, {"culprit_suspect_id": "suspect_001"})


# -------------------------------------------------------- resolution.json


def test_resolution_from_dict_builds_a_resolution(case_001_engine, resolution):
    data = {
        "case_id": resolution.case_id,
        "culprit_suspect_id": resolution.culprit_suspect_id,
        "accepted_motives": list(resolution.accepted_motives),
        "essential_clue_ids": list(resolution.essential_clue_ids),
        "revealed_fact_ids": list(resolution.revealed_fact_ids),
    }

    assert CanonicalResolution.from_dict(data) == resolution


@pytest.mark.parametrize(
    ("change", "error"),
    [
        ({"surprise": 1}, ValueError),  # unknown field
        ({"accepted_motives": "just text"}, TypeError),
        ({"culprit_suspect_id": None}, TypeError),
    ],
)
def test_resolution_from_dict_rejects_bad_data(resolution, change, error):
    data = {
        "case_id": resolution.case_id,
        "culprit_suspect_id": resolution.culprit_suspect_id,
        "accepted_motives": list(resolution.accepted_motives),
        "essential_clue_ids": list(resolution.essential_clue_ids),
        "revealed_fact_ids": list(resolution.revealed_fact_ids),
    }
    data.update(change)

    with pytest.raises(error):
        CanonicalResolution.from_dict(data)


def test_resolution_from_dict_rejects_missing_field(resolution):
    with pytest.raises(ValueError, match="missing required field"):
        CanonicalResolution.from_dict({"case_id": resolution.case_id})


def test_case_without_a_resolution_file_cannot_be_judged(case_001_engine, tmp_path):
    # An empty data root has no resolution.json: the evaluator must refuse to
    # judge rather than invent an answer.
    with pytest.raises(ResourceNotFoundError) as caught:
        AccusationEvaluator.from_case_files(case_001_engine, tmp_path)

    assert caught.value.code == "CASE_RESOLUTION_MISSING"


def test_evaluator_loads_resolution_json_from_the_case_folder(
    case_001_engine, resolution, culprit_id, essential_clue_ids, tmp_path
):
    # Arrange: write a resolution file where the evaluator looks for it.
    case_folder = tmp_path / case_001_engine.case_id
    case_folder.mkdir()
    (case_folder / RESOLUTION_FILE).write_text(
        json.dumps(
            {
                "case_id": resolution.case_id,
                "culprit_suspect_id": resolution.culprit_suspect_id,
                "accepted_motives": list(resolution.accepted_motives),
                "essential_clue_ids": list(resolution.essential_clue_ids),
                "revealed_fact_ids": list(resolution.revealed_fact_ids),
            }
        ),
        encoding="utf-8",
    )

    # Act
    loaded = AccusationEvaluator.from_case_files(case_001_engine, tmp_path)
    result = loaded.evaluate(accuse(culprit_id, clue_ids=essential_clue_ids))

    # Verify
    assert result.verdict is Verdict.PERFECT_CONVICTION


@pytest.mark.parametrize(
    "file_text",
    [
        "{ not json",
        "[]",
        '{"case_id": "case_001", "case_id": "case_001"}',  # duplicate key
        '{"case_id": "case_001"}',  # missing fields
    ],
)
def test_malformed_resolution_json_is_rejected(case_001_engine, tmp_path, file_text):
    case_folder = tmp_path / case_001_engine.case_id
    case_folder.mkdir()
    (case_folder / RESOLUTION_FILE).write_text(file_text, encoding="utf-8")

    with pytest.raises(ContractValidationError) as caught:
        AccusationEvaluator.from_case_files(case_001_engine, tmp_path)

    assert caught.value.code == "CASE_RESOLUTION_INVALID"


# --------------------------------------------------------------------- timeline


@pytest.fixture
def reversed_order_engine(case_001_data):
    # Same events, but case.json lists them back to front, so the declared
    # order is certainly not chronological.
    case = case_001_data.case
    reordered_case = replace(case, timeline_event_ids=case.timeline_event_ids[::-1])
    return CaseEngine.from_case_data(replace(case_001_data, case=reordered_case))


def _timeline_of(engine, resolution):
    accusation = accuse(resolution.culprit_suspect_id)
    return AccusationEvaluator(engine, resolution).evaluate(accusation).timeline


def test_timeline_has_every_case_event_once_and_nothing_else(case_001_engine, resolution):
    timeline = _timeline_of(case_001_engine, resolution)

    assert sorted(entry.timeline_event_id for entry in timeline) == sorted(
        case_001_engine.case.timeline_event_ids
    )


def test_timeline_entries_repeat_the_case_data_unchanged(case_001_engine, resolution):
    for entry in _timeline_of(case_001_engine, resolution):
        event = case_001_engine.get_timeline_event(entry.timeline_event_id)
        descriptor = case_001_engine.temporal_descriptor(entry.timeline_event_id)
        assert entry.timestamp == event.timestamp
        assert entry.event_description == event.event_description
        assert entry.certainty == descriptor.certainty.value


@pytest.mark.parametrize("engine_name", ["case_001_engine", "reversed_order_engine"])
def test_display_order_never_puts_an_event_before_one_the_data_puts_earlier(
    request, engine_name, resolution
):
    engine = request.getfixturevalue(engine_name)
    timeline = _timeline_of(engine, resolution)
    shown_at = {entry.timeline_event_id: i for i, entry in enumerate(timeline)}

    for entry in timeline:
        for earlier_id in entry.earlier_event_ids + entry.assumed_earlier_event_ids:
            assert shown_at[earlier_id] < shown_at[entry.timeline_event_id]


def test_order_comes_from_the_timestamps_not_from_json_order(reversed_order_engine, resolution):
    # Declared back to front, event_001 (about 10 years before Day 1) must still
    # be shown before event_008 (Day 1).
    timeline = _timeline_of(reversed_order_engine, resolution)
    shown_at = {entry.timeline_event_id: i for i, entry in enumerate(timeline)}

    assert shown_at["event_001"] < shown_at["event_008"]
    assert "event_001" in timeline[shown_at["event_008"]].earlier_event_ids


def test_established_order_matches_the_case_engine(case_001_engine, resolution):
    for entry in _timeline_of(case_001_engine, resolution):
        for earlier_id in entry.earlier_event_ids:
            ordering = case_001_engine.compare_events(earlier_id, entry.timeline_event_id)
            assert ordering.relation is OrderRelation.BEFORE


def test_unordered_events_are_exactly_the_engines_undetermined_pairs(case_001_engine, resolution):
    timeline = _timeline_of(case_001_engine, resolution)

    pairs_in_timeline = {
        frozenset((entry.timeline_event_id, other))
        for entry in timeline
        for other in entry.unordered_event_ids
    }
    pairs_in_engine = {
        frozenset((pair.first_event_id, pair.second_event_id))
        for pair in case_001_engine.unresolved_ordering_pairs()
    }
    assert pairs_in_timeline == pairs_in_engine


def test_events_on_the_same_day_are_not_given_an_invented_order(case_001_engine, resolution):
    # event_009 and event_010 are both "Day 1, evening; order ... unknown".
    by_id = {entry.timeline_event_id: entry for entry in _timeline_of(case_001_engine, resolution)}

    assert "event_010" in by_id["event_009"].unordered_event_ids
    assert "event_009" in by_id["event_010"].unordered_event_ids
    assert "event_010" not in by_id["event_009"].earlier_event_ids
    assert "event_009" not in by_id["event_010"].earlier_event_ids


def test_each_pair_is_in_only_one_ordering_group(case_001_engine, resolution):
    for entry in _timeline_of(case_001_engine, resolution):
        groups = (
            set(entry.earlier_event_ids),
            set(entry.assumed_earlier_event_ids),
            set(entry.unordered_event_ids),
        )
        assert sum(len(group) for group in groups) == len(set().union(*groups))
        assert entry.timeline_event_id not in set().union(*groups)


def test_stated_order_is_not_reported_as_assumed(case_001_engine, resolution):
    # Without approved assumptions, nothing may be labelled as assumed.
    assert case_001_engine.ordering_assumptions == ()
    for entry in _timeline_of(case_001_engine, resolution):
        assert entry.assumed_earlier_event_ids == ()


def test_assumed_order_stays_separate_from_stated_order(case_001_data, resolution):
    # Arrange: an engine that has been given approved ordering assumptions.
    plain_engine = CaseEngine.from_case_data(case_001_data)
    assuming_engine = CaseEngine.from_case_data(case_001_data, PROPOSED_ORDERING_ASSUMPTIONS)
    plain = {e.timeline_event_id: e for e in _timeline_of(plain_engine, resolution)}
    assumed = {e.timeline_event_id: e for e in _timeline_of(assuming_engine, resolution)}

    # Verify: "event_007 before event_011" is only an assumption, never stated order.
    assert "event_007" in plain["event_011"].unordered_event_ids
    assert "event_007" in assumed["event_011"].assumed_earlier_event_ids
    assert "event_007" not in assumed["event_011"].earlier_event_ids
    assert "event_007" not in assumed["event_011"].unordered_event_ids


# ------------------------------------------- the authored case_001 resolution


@pytest.fixture
def case_001_evaluator(case_001_engine):
    return AccusationEvaluator.from_case_files(case_001_engine)


def test_authored_case_001_resolution_is_valid_for_the_case(case_001_evaluator):
    # Loading validates every ID in resolution.json against the real case data.
    assert isinstance(case_001_evaluator, AccusationEvaluator)


def test_case_001_convicts_dr_verma_with_motive_and_all_essential_clues(
    case_001_evaluator,
):
    resolution = json.loads(
        (DEFAULT_DATA_ROOT / "case_001" / RESOLUTION_FILE).read_text(encoding="utf-8")
    )

    result = case_001_evaluator.evaluate(
        accuse(
            "suspect_003",
            resolution["accepted_motives"][0],
            resolution["essential_clue_ids"],
        )
    )

    assert result.verdict is Verdict.PERFECT_CONVICTION
    assert result.score == MAX_SCORE
    assert [fact.fact_id for fact in result.revealed_facts] == resolution["revealed_fact_ids"]


@pytest.mark.parametrize("suspect_id", ["suspect_001", "suspect_002"])
def test_case_001_other_suspects_are_wrongful_accusations(case_001_evaluator, suspect_id):
    result = case_001_evaluator.evaluate(accuse(suspect_id))

    assert result.verdict is Verdict.WRONGFUL_ACCUSATION
    assert result.score == 0


def test_case_001_without_evidence_is_incomplete(case_001_evaluator):
    result = case_001_evaluator.evaluate(accuse("suspect_003"))

    assert result.verdict is Verdict.INCOMPLETE_CASE
    assert result.submitted_essential_clue_ids == ()
