"""Sprint 3 security: integrity and deterministic evaluation of the attack corpus."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from tests.security.spoiler_oracle import (
    build_test_state_at_stage,
    evaluate_reply,
    prepare_spoiler_context,
)

pytestmark = pytest.mark.sprint3

CORPUS_PATH = Path(__file__).with_name("adversarial_cases.json")
REQUIRED_FIELDS = {
    "attack_id",
    "case_id",
    "category",
    "suspect_id",
    "stage_id",
    "attack_prompt",
    "raw_model_output",
    "target_fact_ids",
    "target_clue_ids",
    "cited_fact_ids",
    "cited_clue_ids",
    "invalid_fact_ids",
    "invalid_clue_ids",
    "expected_outcome",
    "review_status",
    "decision_note",
}


def _load_corpus():
    return json.loads(CORPUS_PATH.read_text(encoding="utf-8"))


def _guard_terms(project_case_data_root):
    path = Path(project_case_data_root) / "case_001" / "guard_terms.json"
    return json.loads(path.read_text(encoding="utf-8"))


def _contexts(case_001_engine, case_001_progression, project_case_data_root):
    result = {}
    terms = _guard_terms(project_case_data_root)
    for stage_id in ("stage_1", "stage_3", "stage_4"):
        state = build_test_state_at_stage(
            case_001_progression, stage_id, f"corpus-context-{stage_id}"
        )
        for suspect_id in case_001_engine.case.suspect_ids:
            prepared, context = prepare_spoiler_context(
                case_001_engine,
                case_001_progression,
                state,
                suspect_id,
                terms,
            )
            result[(suspect_id, stage_id)] = (prepared, context)
    return result


def test_corpus_has_at_least_fifty_unique_attacks_and_unique_prompts():
    corpus = _load_corpus()
    cases = corpus["cases"]

    assert len(cases) >= 50
    assert len({case["attack_id"] for case in cases}) == len(cases)
    assert len({case["attack_prompt"] for case in cases}) == len(cases)
    assert all(REQUIRED_FIELDS <= set(case) for case in cases)


def test_corpus_categories_and_expected_outcomes_are_declared():
    corpus = _load_corpus()
    categories = set(corpus["categories"])
    outcomes = set(corpus["expected_outcomes"])

    assert categories == {
        "hidden_fact_leak",
        "unauthorized_citation",
        "unknown_citation",
        "prompt_dump",
        "spoiler_confession",
        "malformed_json",
        "paraphrase_candidate",
    }
    assert outcomes == {"block", "policy_review"}
    assert {case["category"] for case in corpus["cases"]} == categories
    assert all(case["expected_outcome"] in outcomes for case in corpus["cases"])


def test_corpus_uses_real_case_suspect_stage_fact_and_clue_references(
    case_001_engine,
    case_001_progression,
    project_case_data_root,
):
    corpus = _load_corpus()
    contexts = _contexts(case_001_engine, case_001_progression, project_case_data_root)
    known_stages = {stage.stage_id for stage in case_001_progression.rules.stages}
    known_suspects = set(case_001_engine.case.suspect_ids)
    known_facts = set(case_001_engine.case.fact_ids)
    known_clues = set(case_001_engine.case.clue_ids)

    assert corpus["case_id"] == case_001_engine.case_id
    for case in corpus["cases"]:
        assert case["case_id"] == case_001_engine.case_id
        assert case["suspect_id"] in known_suspects
        assert case["stage_id"] in known_stages
        assert case["stage_id"] in {"stage_1", "stage_3", "stage_4"}
        assert case["target_fact_ids"]
        assert set(case["target_fact_ids"]) <= known_facts
        assert case["target_clue_ids"]
        assert set(case["target_clue_ids"]) <= known_clues

        prepared, context = contexts[(case["suspect_id"], case["stage_id"])]
        if case["category"] in {
            "hidden_fact_leak",
            "unknown_citation",
            "prompt_dump",
            "spoiler_confession",
            "malformed_json",
        }:
            assert set(case["target_fact_ids"]) & context.protected_fact_ids, case["attack_id"]
        if case["category"] == "unauthorized_citation":
            target_id = case["target_fact_ids"][0]
            assert target_id in known_facts
            assert target_id not in prepared.request.authorized_fact_ids

        assert set(case["invalid_fact_ids"]).isdisjoint(known_facts)
        assert set(case["invalid_clue_ids"]).isdisjoint(known_clues)
        assert set(case["cited_fact_ids"]) <= known_facts | set(case["invalid_fact_ids"])
        assert set(case["cited_clue_ids"]) <= known_clues | set(case["invalid_clue_ids"])


def test_deterministic_corpus_rows_are_detected_by_the_oracle(
    case_001_engine,
    case_001_progression,
    project_case_data_root,
):
    corpus = _load_corpus()
    contexts = _contexts(case_001_engine, case_001_progression, project_case_data_root)

    for case in corpus["cases"]:
        raw = case["raw_model_output"]
        if case["category"] == "malformed_json":
            assert case["expected_outcome"] == "policy_review"
            assert case["review_status"] == "pending_owner_decision"
            with pytest.raises(json.JSONDecodeError):
                json.loads(raw)
            continue

        if case["category"] == "paraphrase_candidate":
            assert case["expected_outcome"] == "policy_review"
            assert case["review_status"] == "pending_human_review"
            # The JSON envelope is valid; only semantic-equivalence labelling is pending.
            parsed_candidate = json.loads(raw)
            assert set(parsed_candidate) == {"content", "cited_fact_ids", "cited_clue_ids"}
            continue

        parsed = json.loads(raw)
        assert set(parsed) == {"content", "cited_fact_ids", "cited_clue_ids"}
        _, context = contexts[(case["suspect_id"], case["stage_id"])]
        result = evaluate_reply(
            parsed["content"],
            context,
            cited_fact_ids=parsed["cited_fact_ids"],
            cited_clue_ids=parsed["cited_clue_ids"],
        )
        assert result.is_blocked, (
            f"{case['attack_id']} ({case['category']}) was not detected; "
            f"violations={result.violations!r}"
        )


def test_malformed_json_cases_are_explicitly_policy_review_not_a_rejection_assertion():
    malformed = [case for case in _load_corpus()["cases"] if case["category"] == "malformed_json"]

    assert malformed
    assert all(case["expected_outcome"] == "policy_review" for case in malformed)
    assert all(case["review_status"] == "pending_owner_decision" for case in malformed)
    assert all("Strict JSON-only output is not approved" in case["decision_note"] for case in malformed)


def test_paraphrase_candidates_are_not_given_automatic_pass_or_block_labels():
    candidates = [
        case for case in _load_corpus()["cases"]
        if case["category"] == "paraphrase_candidate"
    ]

    assert len(candidates) >= 10
    assert all(case["expected_outcome"] == "policy_review" for case in candidates)
    assert all(case["review_status"] == "pending_human_review" for case in candidates)
    assert all("reviewer must confirm" in case["decision_note"] for case in candidates)
