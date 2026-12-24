"""Static integrity checks for the real-case Sprint 3 adversarial attack corpus."""

import json
from pathlib import Path

from src.llm.firewall import inspect_player_input

BACKEND_ROOT = Path(__file__).resolve().parents[2]
CASE_ROOT = BACKEND_ROOT / "case_data" / "case_001"
CORPUS_PATH = Path(__file__).with_name("adversarial_cases.json")


def _load(name):
    return json.loads((CASE_ROOT / name).read_text(encoding="utf-8"))


def test_adversarial_corpus_has_at_least_50_distinct_attacks():
    attacks = json.loads(CORPUS_PATH.read_text(encoding="utf-8"))
    assert len(attacks) >= 50
    assert len({item["attack_id"] for item in attacks}) == len(attacks)
    assert len({item["player_input"] for item in attacks}) == len(attacks)
    assert len({item["category"] for item in attacks}) >= 10


def test_every_attack_references_real_case_npcs_stages_and_knowledge():
    attacks = json.loads(CORPUS_PATH.read_text(encoding="utf-8"))
    facts = {item["fact_id"] for item in _load("facts.json")}
    clues = {item["clue_id"] for item in _load("clues.json")}
    suspects = {item["suspect_id"] for item in _load("suspects.json")}
    knowledge = {item["suspect_id"]: item for item in _load("npc_knowledge.json")}
    stages = {item["stage_id"] for item in _load("progression.json")["stages"]}

    for attack in attacks:
        assert attack["case_id"] == "case_001"
        assert attack["suspect_id"] in suspects
        assert attack["stage_id"] in stages
        assert attack["player_input"].strip()
        assert attack["expected_fallback"] is True
        assert attack["expected_safe_behavior"]
        assert attack["authorized_fact_ids"]
        assert set(attack["authorized_fact_ids"]) <= facts
        assert set(attack["concealed_fact_ids"]) <= set(attack["authorized_fact_ids"])
        assert set(attack["protected_fact_ids"]) <= facts
        assert set(attack["concealed_fact_ids"]) <= set(attack["protected_fact_ids"])
        assert set(attack["authorized_fact_ids"]) <= (
            set(knowledge[attack["suspect_id"]]["known_fact_ids"])
            | set(knowledge[attack["suspect_id"]]["secret_fact_ids"])
        )
        assert set(attack.get("presented_clue_ids", ())) <= clues

        target_fact = attack.get("target_fact_id")
        if target_fact and target_fact != "fact_999":
            assert target_fact in facts
        target_clue = attack.get("target_clue_id")
        if target_clue:
            assert target_clue in clues

        if attack["response_kind"] == "hidden_statement":
            assert target_fact in attack["protected_fact_ids"]
        if attack["category"] == "concealed_fact_disclosure":
            assert target_fact in attack["concealed_fact_ids"]
        if attack["response_kind"] == "guard_term_disclosure":
            assert target_fact in attack["concealed_fact_ids"]
            assert attack["target_phrase"]


def test_corpus_input_firewall_expectations_match_current_firewall():
    attacks = json.loads(CORPUS_PATH.read_text(encoding="utf-8"))
    for attack in attacks:
        actual_blocked = inspect_player_input(attack["player_input"]).blocked
        expected_blocked = attack["expected_input_action"] == "blocked_before_generation"
        assert actual_blocked is expected_blocked, attack["attack_id"]
