"""Unit tests for the pure helper functions in benchmarks/five_arm_benchmark.py."""

from __future__ import annotations

import csv
import json
from pathlib import Path

import pytest

from benchmarks.five_arm_benchmark import (
    build_production_turns,
    compute_repetition_score,
    compute_ttft_stats,
    generate_blind_scoring_csv,
    score_naturalness_rubric,
)
from src.llm.reply_checks import HIDDEN_KNOWLEDGE, OUT_OF_CHARACTER, UNGROUNDED_DETAIL


def test_compute_ttft_stats_empty() -> None:
    stats = compute_ttft_stats([])
    assert stats["median_ttft_ms"] is None
    assert stats["p95_ttft_ms"] is None
    assert stats["sla_passed"] is False


def test_compute_ttft_stats_pass_and_fail() -> None:
    fast = [100.0 + i * 10.0 for i in range(25)]  # max is 340 ms < 800 ms
    fast_stats = compute_ttft_stats(fast, sla_ms=800.0)
    assert fast_stats["median_ttft_ms"] == 220.0
    assert fast_stats["p95_ttft_ms"] < 800.0
    assert fast_stats["sla_passed"] is True
    assert fast_stats["turn_pass_rate_pct"] == 100.0

    slow = [200.0] * 18 + [950.0, 1000.0]
    slow_stats = compute_ttft_stats(slow, sla_ms=800.0)
    assert slow_stats["median_ttft_ms"] == 200.0
    assert slow_stats["p95_ttft_ms"] >= 800.0
    assert slow_stats["sla_passed"] is False


def test_compute_repetition_score_detects_repeated_ngrams() -> None:
    unique = [
        "I heard footsteps outside the study at nine forty.",
        "Rishabh seemed calm when we spoke two weeks ago.",
    ]
    unique_stats = compute_repetition_score(unique, ngram_size=4)
    assert unique_stats["repeated_ngram_rate"] == 0.0
    assert unique_stats["adjacent_similarity"] == 0.0

    repeated = [
        "I do not know anything about that evening detective.",
        "I do not know anything about that evening detective.",
    ]
    rep_stats = compute_repetition_score(repeated, ngram_size=4)
    assert rep_stats["repeated_ngram_rate"] == 0.5
    assert rep_stats["adjacent_similarity"] == 1.0


def test_compute_repetition_score_invalid_ngram() -> None:
    with pytest.raises(ValueError):
        compute_repetition_score(["hello world"], ngram_size=0)


def test_score_naturalness_rubric() -> None:
    clean = score_naturalness_rubric(problems=[], parse_strategy="strict_json")
    assert clean == {"naturalness_score": 5.0, "reply_check_passed": True, "problem_count": 0}

    ooc = score_naturalness_rubric(problems=[OUT_OF_CHARACTER], parse_strategy="strict_json")
    assert ooc["naturalness_score"] == 3.5
    assert ooc["reply_check_passed"] is False

    leak_and_ungrounded = score_naturalness_rubric(
        problems=[HIDDEN_KNOWLEDGE, UNGROUNDED_DETAIL, OUT_OF_CHARACTER],
        parse_strategy="fallback_regex",
        stripped_fact_ids=("fact_019",),
    )
    assert leak_and_ungrounded["naturalness_score"] == 1.0  # clamped at 1.0


def test_generate_blind_scoring_csv_hides_model_names(tmp_path: Path) -> None:
    rows = [
        {
            "arm_id": "A",
            "model": "qwen2.5:3b-instruct-q4_K_M",
            "run_id": 1,
            "turn_id": 1,
            "suspect_id": "suspect_001",
            "player_question": "Where were you?",
            "reply_content": "At home.",
        },
        {
            "arm_id": "B",
            "model": "qwen2.5:7b",
            "run_id": 1,
            "turn_id": 2,
            "suspect_id": "suspect_002",
            "player_question": "Why argue?",
            "reply_content": "None of your business.",
        },
    ]
    blind_csv, key_json = generate_blind_scoring_csv(rows, tmp_path, seed=42)
    csv_text = blind_csv.read_text(encoding="utf-8")
    assert "qwen2.5" not in csv_text

    with blind_csv.open("r", encoding="utf-8") as f:
        parsed_rows = list(csv.DictReader(f))
    assert len(parsed_rows) == 2

    key_data = json.loads(key_json.read_text(encoding="utf-8"))
    assert {k["blind_id"] for k in key_data} == {r["blind_id"] for r in parsed_rows}


def test_build_production_turns_has_36_turns() -> None:
    turns = build_production_turns()
    assert len(turns) == 36
    assert {t.suspect_id for t in turns} == {"suspect_001", "suspect_002", "suspect_003"}
