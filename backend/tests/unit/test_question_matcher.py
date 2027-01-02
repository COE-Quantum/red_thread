
from pathlib import Path
import pytest

from src.progression.question_matcher import (
    load_question_catalogue,
    match_question,
    validate_question_catalogue,
)


def test_matches_authored_question():
    catalogue = {
        "questions": [{
            "question_id": "Q_ANAYA_001",
            "suspect_id": "suspect_001",
            "example_phrasings": ["Did you call Rishabh?"],
            "fact_ids": ["fact_022"],
        }]
    }

    result = match_question(
        "Did you call Rishabh?",
        "suspect_001",
        catalogue,
    )

    assert result["question_id"] == "Q_ANAYA_001"


def test_unmatched_question_returns_none():
    catalogue = {
        "questions": [{
            "question_id": "Q_ANAYA_001",
            "suspect_id": "suspect_001",
            "example_phrasings": ["Did you call Rishabh?"],
            "fact_ids": ["fact_022"],
        }]
    }

    assert match_question(
        "Tell me about your childhood",
        "suspect_001",
        catalogue,
    ) is None


def test_wrong_suspect_returns_none():
    catalogue = {
        "questions": [{
            "question_id": "Q_ANAYA_001",
            "suspect_id": "suspect_001",
            "example_phrasings": ["Did you call Rishabh?"],
            "fact_ids": ["fact_022"],
        }]
    }

    assert match_question(
        "Did you call Rishabh?",
        "suspect_002",
        catalogue,
    ) is None


def test_rejects_duplicate_question_ids():
    question = {
        "question_id": "Q001",
        "suspect_id": "suspect_001",
        "required_stage": "stage_3",
        "clue_ids": ["clue_017"],
        "fact_ids": ["fact_022"],
        "example_phrasings": ["Did you call Rishabh?"],
    }

    catalogue = {
        "case_id": "case_001",
        "questions": [question, question.copy()],
    }

    with pytest.raises(ValueError, match="Duplicate question ID"):
        validate_question_catalogue(catalogue)


def test_rejects_out_of_scope_clue():
    catalogue = {
        "case_id": "case_001",
        "questions": [{
            "question_id": "Q001",
            "suspect_id": "suspect_001",
            "required_stage": "stage_3",
            "clue_ids": ["clue_029"],
            "fact_ids": ["fact_022"],
            "example_phrasings": ["Did you call Rishabh?"],
        }],
    }

    with pytest.raises(ValueError, match="Out-of-scope clue"):
        validate_question_catalogue(catalogue)


def test_existing_clue_id_is_checked_against_case_ids():
    catalogue = {
        "case_id": "case_001",
        "questions": [{
            "question_id": "Q001",
            "suspect_id": "suspect_001",
            "required_stage": "stage_3",
            "clue_ids": ["clue_017"],
            "fact_ids": ["fact_022"],
            "example_phrasings": ["Did you call Rishabh?"],
        }],
    }

    validate_question_catalogue(catalogue, clue_ids={"clue_017"})


def test_rejects_in_scope_clue_missing_from_loaded_case(case_001_engine):
    assert "clue_028" not in case_001_engine.case.clue_ids
    catalogue = {
        "case_id": "case_001",
        "questions": [{
            "question_id": "Q001",
            "suspect_id": "suspect_001",
            "required_stage": "stage_3",
            "clue_ids": ["clue_028"],
            "fact_ids": ["fact_022"],
            "example_phrasings": ["Did you call Rishabh?"],
        }],
    }

    with pytest.raises(ValueError, match="Out-of-scope clue"):
        validate_question_catalogue(
            catalogue,
            clue_ids=set(case_001_engine.case.clue_ids),
        )


def test_rejects_clue_beyond_sprint_scope_even_if_case_contains_it():
    catalogue = {
        "case_id": "case_001",
        "questions": [{
            "question_id": "Q001",
            "suspect_id": "suspect_001",
            "required_stage": "stage_5",
            "clue_ids": ["clue_029"],
            "fact_ids": ["fact_022"],
            "example_phrasings": ["Did you call Rishabh?"],
        }],
    }

    with pytest.raises(ValueError, match="Out-of-scope clue"):
        validate_question_catalogue(catalogue, clue_ids={"clue_029"})

def test_loads_real_case_question_catalogue():
    catalogue_path = (
        Path(__file__).resolve().parents[2]
        / "case_data"
        / "case_001"
        / "question_catalogue.json"
    )

    case_root = Path(__file__).resolve().parents[2] / "case_data"
    from src.case_engine import CaseEngine

    engine = CaseEngine.load("case_001", case_root)
    catalogue = load_question_catalogue(
        catalogue_path,
        suspect_ids=set(engine.case.suspect_ids),
        clue_ids=set(engine.case.clue_ids),
        fact_ids=set(engine.case.fact_ids),
    )

    assert catalogue["case_id"] == "case_001"
    assert len(catalogue["questions"]) == 8

    assert {
        question["suspect_id"]
        for question in catalogue["questions"]
    } == {"suspect_001", "suspect_002", "suspect_003"}


def test_real_catalogue_matches_anaya_telephone_question():
    catalogue_path = (
        Path(__file__).resolve().parents[2]
        / "case_data"
        / "case_001"
        / "question_catalogue.json"
    )

    catalogue = load_question_catalogue(catalogue_path)

    matched = match_question(
        "What did you hear on the phone?",
        "suspect_001",
        catalogue,
    )

    assert matched is not None
    assert matched["question_id"] == "Q_ANAYA_001"
    assert matched["required_stage"] == "stage_3"
    assert matched["clue_ids"] == ["clue_017"]


def test_matches_reasonable_free_text_variation():
    catalogue = {
        "questions": [{
            "question_id": "Q001",
            "suspect_id": "suspect_002",
            "example_phrasings": ["Did you visit Rishabh on Monday?"],
        }]
    }

    result = match_question(
        "Did you go see Rishabh on Monday?",
        "suspect_002",
        catalogue,
    )

    assert result is not None and result["question_id"] == "Q001"


def test_question_fact_ids_must_be_well_formed_and_in_scope():
    catalogue = {
        "case_id": "case_001",
        "questions": [{
            "question_id": "Q001",
            "suspect_id": "suspect_001",
            "required_stage": "stage_3",
            "clue_ids": ["clue_017"],
            "fact_ids": ["fact_999"],
            "example_phrasings": ["Did you call Rishabh?"],
        }],
    }

    with pytest.raises(ValueError, match="Invalid fact_ids"):
        validate_question_catalogue(
            catalogue,
            valid_fact_ids={"fact_022"},
        )

def test_every_authored_phrase_matches_its_own_question():
    import json
    path = Path(__file__).resolve().parents[2] / "case_data/case_001/question_catalogue.json"
    catalogue = json.loads(path.read_text(encoding="utf-8"))
    for question in catalogue["questions"]:
        for phrase in question["example_phrasings"]:
            assert match_question(phrase, question["suspect_id"], catalogue)["question_id"] == question["question_id"]
    result = match_question("What was your relationship with him? I mean Rishabh.", "suspect_001", catalogue)
    assert result is None or result["intent"] != "photograph_and_neel"
