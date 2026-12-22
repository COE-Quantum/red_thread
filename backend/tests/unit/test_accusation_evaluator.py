"""Sprint 3 / S3-ENG-01: check the deterministic accusation evaluator."""

import json
import shutil

import pytest

from shared.contracts.accusation import (
    MAX_SCORE,
    Accusation,
    AccusationVerdict,
    CanonicalResolution,
    MotiveOption,
)
from shared.contracts.errors import ContractValidationError, ResourceNotFoundError
from src.case_engine.accusation_evaluator import (
    EVIDENCE_POINTS,
    MOTIVE_POINTS,
    SUSPECT_POINTS,
    AccusationEvaluator,
    load_canonical_resolution,
)
from src.case_engine.temporal import TemporalCertainty


@pytest.fixture(scope="module")
def resolution(case_001_engine):
    # The authored answer for the real case.
    return load_canonical_resolution(case_001_engine)


@pytest.fixture(scope="module")
def evaluator(case_001_engine):
    return AccusationEvaluator.from_engine(case_001_engine)


@pytest.fixture
def wrong_suspect_id(case_001_engine, resolution):
    # Any suspect who is not the culprit.
    for suspect in case_001_engine.list_suspects():
        if suspect.suspect_id != resolution.culprit_suspect_id:
            return suspect.suspect_id


@pytest.fixture
def wrong_motive_id(resolution):
    # A motive the player can choose that the case does not accept.
    for option in resolution.motive_options:
        if option.motive_id not in resolution.accepted_motive_ids:
            return option.motive_id


@pytest.fixture
def irrelevant_clue_id(case_001_engine, resolution):
    # A real clue that is not essential.
    for clue in case_001_engine.list_clues():
        if clue.clue_id not in resolution.essential_clue_ids:
            return clue.clue_id


@pytest.fixture
def resolution_root(tmp_path, project_case_data_root):
    # A throw-away copy of case_001 whose resolution.json a test may break.
    shutil.copytree(project_case_data_root / "case_001", tmp_path / "case_001")
    return tmp_path


def accuse(resolution, *, suspect_id=None, motive_id=None, clue_ids=None):
    """A fully correct accusation unless the test overrides a part of it."""
    return Accusation(
        suspect_id=suspect_id or resolution.culprit_suspect_id,
        motive_id=motive_id or resolution.accepted_motive_ids[0],
        supporting_clue_ids=(
            tuple(resolution.essential_clue_ids) if clue_ids is None else tuple(clue_ids)
        ),
    )


def write_resolution(root, content):
    path = root / "case_001" / "resolution.json"
    path.write_text(content if isinstance(content, str) else json.dumps(content), encoding="utf-8")


def real_resolution_dict(root):
    return json.loads((root / "case_001" / "resolution.json").read_text(encoding="utf-8"))


# ------------------------------------------------------------------ verdicts


def test_perfect_conviction_scores_full_marks(evaluator, resolution):
    # Act: correct suspect, accepted motive, every essential clue.
    debrief = evaluator.evaluate(accuse(resolution))

    # Verify
    assert debrief.verdict is AccusationVerdict.PERFECT_CONVICTION
    assert debrief.score == MAX_SCORE == 100
    assert debrief.culprit_correct is True
    assert debrief.motive_correct is True
    assert debrief.submitted_essential_clue_ids == resolution.essential_clue_ids
    assert debrief.missing_essential_clue_ids == ()


def test_verdict_values_are_the_agreed_strings():
    # The API and the UI rely on these exact strings.
    assert AccusationVerdict.PERFECT_CONVICTION.value == "perfect_conviction"
    assert AccusationVerdict.INCOMPLETE_CASE.value == "incomplete_case"
    assert AccusationVerdict.WRONGFUL_ACCUSATION.value == "wrongful_accusation"


def test_wrong_motive_gives_incomplete_case(evaluator, resolution, wrong_motive_id):
    # Act: everything right except the chosen motive.
    debrief = evaluator.evaluate(accuse(resolution, motive_id=wrong_motive_id))

    # Verify: suspect and evidence points only.
    assert debrief.verdict is AccusationVerdict.INCOMPLETE_CASE
    assert debrief.culprit_correct is True
    assert debrief.motive_correct is False
    assert debrief.missing_essential_clue_ids == ()
    assert debrief.score == SUSPECT_POINTS + EVIDENCE_POINTS == 70
    assert "motive" in debrief.explanation


def test_missing_essential_clue_gives_incomplete_case(evaluator, resolution):
    # Arrange: leave out the first essential clue.
    kept = resolution.essential_clue_ids[1:]
    left_out = resolution.essential_clue_ids[0]

    # Act
    debrief = evaluator.evaluate(accuse(resolution, clue_ids=kept))

    # Verify: two of three essential clues earn two thirds of the evidence points.
    assert debrief.verdict is AccusationVerdict.INCOMPLETE_CASE
    assert debrief.motive_correct is True
    assert debrief.submitted_essential_clue_ids == kept
    assert debrief.missing_essential_clue_ids == (left_out,)
    expected = SUSPECT_POINTS + MOTIVE_POINTS + EVIDENCE_POINTS * len(kept) // 3
    assert debrief.score == expected == 90


def test_correct_suspect_without_any_clues_is_incomplete(evaluator, resolution):
    # Act: right suspect, right motive, no clues.
    debrief = evaluator.evaluate(accuse(resolution, clue_ids=()))

    # Verify
    assert debrief.verdict is AccusationVerdict.INCOMPLETE_CASE
    assert debrief.submitted_essential_clue_ids == ()
    assert debrief.missing_essential_clue_ids == resolution.essential_clue_ids
    assert debrief.score == SUSPECT_POINTS + MOTIVE_POINTS == 70


def test_wrong_motive_and_no_clues_scores_only_the_suspect(evaluator, resolution, wrong_motive_id):
    # Act
    debrief = evaluator.evaluate(accuse(resolution, motive_id=wrong_motive_id, clue_ids=()))

    # Verify
    assert debrief.verdict is AccusationVerdict.INCOMPLETE_CASE
    assert debrief.score == SUSPECT_POINTS == 40


def test_wrong_suspect_is_a_wrongful_accusation(evaluator, resolution, wrong_suspect_id):
    # Act
    debrief = evaluator.evaluate(accuse(resolution, suspect_id=wrong_suspect_id))

    # Verify: nothing is credited, even though the motive and clues are right.
    assert debrief.verdict is AccusationVerdict.WRONGFUL_ACCUSATION
    assert debrief.culprit_correct is False
    assert debrief.motive_correct is True
    assert debrief.score == 0
    assert "incorrect" in debrief.explanation


def test_wrong_suspect_with_wrong_motive_and_no_clues_is_still_wrongful(
    evaluator, resolution, wrong_suspect_id, wrong_motive_id
):
    # Act: wrong on every part of the accusation.
    debrief = evaluator.evaluate(
        accuse(resolution, suspect_id=wrong_suspect_id, motive_id=wrong_motive_id, clue_ids=())
    )

    # Verify
    assert debrief.verdict is AccusationVerdict.WRONGFUL_ACCUSATION
    assert debrief.culprit_correct is False
    assert debrief.motive_correct is False
    assert debrief.score == 0


def test_extra_irrelevant_clues_do_not_spoil_a_correct_accusation(
    evaluator, resolution, irrelevant_clue_id
):
    # Arrange: add a real clue that is not essential.
    clue_ids = resolution.essential_clue_ids + (irrelevant_clue_id,)

    # Act
    debrief = evaluator.evaluate(accuse(resolution, clue_ids=clue_ids))

    # Verify: still a perfect conviction, and the extra clue is not listed as essential.
    assert debrief.verdict is AccusationVerdict.PERFECT_CONVICTION
    assert debrief.score == MAX_SCORE
    assert irrelevant_clue_id not in debrief.submitted_essential_clue_ids


def test_only_irrelevant_clues_count_as_no_evidence(evaluator, resolution, irrelevant_clue_id):
    # Act
    debrief = evaluator.evaluate(accuse(resolution, clue_ids=(irrelevant_clue_id,)))

    # Verify
    assert debrief.verdict is AccusationVerdict.INCOMPLETE_CASE
    assert debrief.submitted_essential_clue_ids == ()
    assert debrief.missing_essential_clue_ids == resolution.essential_clue_ids


def test_clue_order_does_not_change_the_result(evaluator, resolution):
    # Act: the same clues in opposite order.
    forward = evaluator.evaluate(accuse(resolution))
    backward = evaluator.evaluate(accuse(resolution, clue_ids=reversed(resolution.essential_clue_ids)))

    # Verify
    assert forward == backward


# ------------------------------------------------------------------ rejected input


def test_unknown_suspect_is_rejected(evaluator, resolution):
    with pytest.raises(ResourceNotFoundError):
        evaluator.evaluate(accuse(resolution, suspect_id="suspect_999"))


def test_unknown_clue_is_rejected(evaluator, resolution):
    with pytest.raises(ResourceNotFoundError):
        evaluator.evaluate(accuse(resolution, clue_ids=("clue_999",)))


def test_unknown_motive_is_rejected(evaluator, resolution):
    # A motive id that is not on the pick-list is an error, not a wrong answer.
    with pytest.raises(ResourceNotFoundError):
        evaluator.evaluate(accuse(resolution, motive_id="motive_made_up"))


def test_repeated_clue_is_rejected(evaluator, resolution):
    # Arrange: list the first essential clue twice.
    first = resolution.essential_clue_ids[0]

    # Act
    with pytest.raises(ContractValidationError) as caught:
        evaluator.evaluate(accuse(resolution, clue_ids=(first, first)))

    # Verify
    assert caught.value.code == "DUPLICATE_ACCUSATION_CLUE"
    assert first in str(caught.value)


def test_motive_text_is_not_accepted_in_place_of_an_id(evaluator, resolution):
    # Arrange: the display text of the accepted motive is not an id.
    accepted = next(
        o for o in resolution.motive_options if o.motive_id in resolution.accepted_motive_ids
    )

    # Verify: only ids are compared, so a correct paraphrase cannot slip through.
    with pytest.raises(ResourceNotFoundError):
        evaluator.evaluate(accuse(resolution, motive_id=accepted.text))


def test_accusation_contract_rejects_blank_and_wrongly_typed_values():
    with pytest.raises(ValueError):
        Accusation(suspect_id=" ", motive_id="motive_x")
    with pytest.raises(ValueError):
        Accusation(suspect_id="suspect_001", motive_id="")
    with pytest.raises(TypeError):
        Accusation(suspect_id="suspect_001", motive_id="motive_x", supporting_clue_ids=["clue_001"])


# ------------------------------------------------------------------ motive list


def test_motive_options_hide_which_motives_are_correct(evaluator, resolution):
    # Act
    options = evaluator.motive_options()

    # Verify: id and text only, and the list holds wrong choices as well as right ones.
    assert options == resolution.motive_options
    assert all(isinstance(option, MotiveOption) for option in options)
    assert len(options) > len(resolution.accepted_motive_ids)
    assert not any(hasattr(option, "accepted") for option in options)


# ------------------------------------------------------------------ determinism


def test_same_accusation_twice_gives_an_identical_debrief(evaluator, resolution):
    # Act
    first = evaluator.evaluate(accuse(resolution))
    second = evaluator.evaluate(accuse(resolution))

    # Verify
    assert first == second


def test_a_second_evaluator_gives_the_same_debrief(case_001_engine, evaluator, resolution):
    # Arrange: a separate evaluator loaded from the same files.
    other = AccusationEvaluator.from_engine(case_001_engine)
    partial = accuse(resolution, clue_ids=resolution.essential_clue_ids[:1])

    # Verify
    assert other.evaluate(partial) == evaluator.evaluate(partial)


# ------------------------------------------------------------------ debrief content


def test_debrief_carries_the_structured_fields(evaluator, resolution, case_001_engine):
    # Act
    debrief = evaluator.evaluate(accuse(resolution))

    # Verify
    assert debrief.case_id == case_001_engine.case_id
    assert debrief.max_score == MAX_SCORE
    assert debrief.explanation
    assert [f.fact_id for f in debrief.revealed_facts] == list(resolution.revealed_fact_ids)
    for fact in debrief.revealed_facts:
        assert fact.statement == case_001_engine.get_fact(fact.fact_id).statement


def test_timeline_lists_every_event_in_declared_order(evaluator, resolution, case_001_engine):
    # Act
    timeline = evaluator.evaluate(accuse(resolution)).timeline

    # Verify: same events in the same order as case.json; nothing added or re-sorted.
    assert tuple(e.timeline_event_id for e in timeline) == case_001_engine.case.timeline_event_ids
    for entry in timeline:
        event = case_001_engine.get_timeline_event(entry.timeline_event_id)
        descriptor = case_001_engine.temporal_descriptor(entry.timeline_event_id)
        assert entry.event_description == event.event_description
        assert entry.timestamp == descriptor.text
        assert entry.certainty == descriptor.certainty.value


def test_timeline_makes_no_chronology_claim(evaluator, resolution):
    # Act
    debrief = evaluator.evaluate(accuse(resolution))

    # Verify: only certainty tags are exposed, never an ordering or "fully ordered" flag.
    allowed = {c.value for c in TemporalCertainty}
    assert {entry.certainty for entry in debrief.timeline} <= allowed
    assert not hasattr(debrief, "timeline_fully_ordered")
    assert not hasattr(debrief.timeline[0], "unordered_with_event_ids")


def test_timeline_is_the_same_for_every_verdict(evaluator, resolution, wrong_suspect_id):
    # Act
    perfect = evaluator.evaluate(accuse(resolution))
    wrongful = evaluator.evaluate(accuse(resolution, suspect_id=wrong_suspect_id))

    # Verify
    assert perfect.timeline == wrongful.timeline
    assert perfect.revealed_facts == wrongful.revealed_facts


# ------------------------------------------------------------------ controlled ground truth


def test_evaluator_follows_the_resolution_it_is_given(case_001_engine):
    # Arrange: a different answer for the same case, built in the test.
    other = CanonicalResolution(
        case_id="case_001",
        culprit_suspect_id="suspect_001",
        motive_options=(MotiveOption("m_a", "Motive A"), MotiveOption("m_b", "Motive B")),
        accepted_motive_ids=("m_a", "m_b"),
        essential_clue_ids=("clue_001", "clue_002"),
    )
    evaluator = AccusationEvaluator(case_001_engine, other)

    # Act
    right = evaluator.evaluate(Accusation("suspect_001", "m_b", ("clue_002", "clue_001")))
    old_culprit = evaluator.evaluate(Accusation("suspect_003", "m_a", ("clue_001", "clue_002")))
    half = evaluator.evaluate(Accusation("suspect_001", "m_a", ("clue_001",)))

    # Verify: the verdicts come from the supplied resolution, not from the evaluator.
    assert right.verdict is AccusationVerdict.PERFECT_CONVICTION
    assert old_culprit.verdict is AccusationVerdict.WRONGFUL_ACCUSATION
    assert half.verdict is AccusationVerdict.INCOMPLETE_CASE
    assert half.score == SUSPECT_POINTS + MOTIVE_POINTS + EVIDENCE_POINTS // 2


def test_evaluator_refuses_a_resolution_that_does_not_fit_the_case(case_001_engine):
    # Arrange: the essential clue does not exist in the case.
    bad = CanonicalResolution(
        case_id="case_001",
        culprit_suspect_id="suspect_001",
        motive_options=(MotiveOption("m_a", "Motive A"),),
        accepted_motive_ids=("m_a",),
        essential_clue_ids=("clue_999",),
    )

    # Verify
    with pytest.raises(ContractValidationError) as caught:
        AccusationEvaluator(case_001_engine, bad)
    assert caught.value.code == "CANONICAL_RESOLUTION_INVALID"


# ------------------------------------------------------------------ resolution.json


def test_real_resolution_matches_the_real_case(resolution, case_001_engine):
    # Verify: loading already checked every id; spot-check the main ones.
    assert resolution.case_id == case_001_engine.case_id
    assert resolution.culprit_suspect_id == "entity_puppeteer"
    assert set(resolution.accepted_motive_ids) < {o.motive_id for o in resolution.motive_options}
    assert all(case_001_engine.case.has_clue(c) for c in resolution.essential_clue_ids)


def test_missing_resolution_file_is_reported(case_001_engine, resolution_root):
    # Arrange
    (resolution_root / "case_001" / "resolution.json").unlink()

    # Act
    with pytest.raises(ResourceNotFoundError) as caught:
        load_canonical_resolution(case_001_engine, resolution_root)

    # Verify
    assert caught.value.code == "CANONICAL_RESOLUTION_MISSING"


def test_malformed_resolution_json_is_reported(case_001_engine, resolution_root):
    write_resolution(resolution_root, '{"case_id": "case_001",')

    with pytest.raises(ContractValidationError) as caught:
        load_canonical_resolution(case_001_engine, resolution_root)
    assert caught.value.code == "CANONICAL_RESOLUTION_INVALID"


def test_resolution_with_a_repeated_json_key_is_reported(case_001_engine, resolution_root):
    write_resolution(resolution_root, '{"case_id": "case_001", "case_id": "case_001"}')

    with pytest.raises(ContractValidationError) as caught:
        load_canonical_resolution(case_001_engine, resolution_root)
    assert caught.value.code == "CANONICAL_RESOLUTION_INVALID"


def test_resolution_that_is_not_an_object_is_reported(case_001_engine, resolution_root):
    write_resolution(resolution_root, "[]")

    with pytest.raises(ContractValidationError) as caught:
        load_canonical_resolution(case_001_engine, resolution_root)
    assert caught.value.code == "CANONICAL_RESOLUTION_INVALID"


def test_resolution_with_an_unknown_field_is_reported(case_001_engine, resolution_root):
    data = real_resolution_dict(resolution_root)
    data["motive_keywords"] = ["profiling"]
    write_resolution(resolution_root, data)

    with pytest.raises(ContractValidationError) as caught:
        load_canonical_resolution(case_001_engine, resolution_root)
    assert caught.value.code == "CANONICAL_RESOLUTION_INVALID"
    assert "motive_keywords" in str(caught.value)


def test_resolution_with_a_missing_field_is_reported(case_001_engine, resolution_root):
    data = real_resolution_dict(resolution_root)
    del data["essential_clue_ids"]
    write_resolution(resolution_root, data)

    with pytest.raises(ContractValidationError) as caught:
        load_canonical_resolution(case_001_engine, resolution_root)
    assert caught.value.code == "CANONICAL_RESOLUTION_INVALID"
    assert "essential_clue_ids" in str(caught.value)


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("culprit_suspect_id", "suspect_999"),
        ("essential_clue_ids", ["clue_999"]),
        ("revealed_fact_ids", ["fact_999"]),
        ("case_id", "case_002"),
    ],
)
def test_resolution_pointing_outside_the_case_is_reported(
    case_001_engine, resolution_root, field, value
):
    data = real_resolution_dict(resolution_root)
    data[field] = value
    write_resolution(resolution_root, data)

    with pytest.raises(ContractValidationError) as caught:
        load_canonical_resolution(case_001_engine, resolution_root)
    assert caught.value.code == "CANONICAL_RESOLUTION_INVALID"


@pytest.mark.parametrize(
    "change",
    [
        {"accepted_motive_ids": ["motive_not_on_the_list"]},
        {"accepted_motive_ids": []},
        {"essential_clue_ids": []},
        {"essential_clue_ids": ["clue_020", "clue_020"]},
        {"motive_options": []},
        {"motive_options": [{"motive_id": "m_a"}]},
        {"motive_options": [{"motive_id": "m_a", "text": "A", "accepted": True}]},
        {"motive_options": "not a list"},
    ],
)
def test_resolution_with_inconsistent_values_is_reported(
    case_001_engine, resolution_root, change
):
    data = real_resolution_dict(resolution_root)
    data.update(change)
    write_resolution(resolution_root, data)

    with pytest.raises(ContractValidationError) as caught:
        load_canonical_resolution(case_001_engine, resolution_root)
    assert caught.value.code == "CANONICAL_RESOLUTION_INVALID"


def test_duplicate_motive_ids_are_reported(case_001_engine, resolution_root):
    data = real_resolution_dict(resolution_root)
    data["motive_options"].append(dict(data["motive_options"][0]))
    write_resolution(resolution_root, data)

    with pytest.raises(ContractValidationError) as caught:
        load_canonical_resolution(case_001_engine, resolution_root)
    assert caught.value.code == "CANONICAL_RESOLUTION_INVALID"


def test_from_engine_reads_the_resolution_from_the_given_data_root(
    case_001_engine, resolution_root
):
    # Arrange: an extra decoy motive appears only in the copy.
    data = real_resolution_dict(resolution_root)
    data["motive_options"].append({"motive_id": "motive_extra", "text": "An extra motive."})
    write_resolution(resolution_root, data)

    # Act
    evaluator = AccusationEvaluator.from_engine(case_001_engine, resolution_root)

    # Verify
    assert "motive_extra" in {o.motive_id for o in evaluator.motive_options()}


def test_puppeteer_is_the_culprit_not_nisha(evaluator, resolution):
    assert evaluator.evaluate(accuse(resolution)).culprit_correct
    assert not evaluator.evaluate(accuse(resolution, suspect_id="suspect_003")).culprit_correct
