"""Health, readiness and the public (session-less) case endpoints."""

from __future__ import annotations

from .conftest import API, FakeLLMEngine, err, ok


def test_health(client):
    data = ok(client.get(f"{API}/health"))
    assert data["service"] == "red-thread-backend" and data["version"] == "1.0.0"


def test_ready_when_everything_is_up(client):
    data = ok(client.get(f"{API}/health/ready"))
    assert data["ready"] is True
    assert {name: c["status"] for name, c in data["components"].items()} == {
        "case_data": "ok", "progression": "ok", "session_store": "ok", "llm": "ok",
    }


def test_not_ready_when_llm_is_down(make_client):
    client = make_client(FakeLLMEngine(healthy=False))
    error = err(client.get(f"{API}/health/ready"), 503, "NOT_READY")
    assert any(d.startswith("llm:") for d in error["details"])


def test_list_and_get_case(client):
    cases = ok(client.get(f"{API}/cases"))
    assert cases["count"] == 1 and cases["items"][0]["case_id"] == "case_001"
    case = ok(client.get(f"{API}/cases/case_001"))
    assert case["playable"] is True and case["suspect_count"] == 3 and case["description"]


def test_unknown_case_is_404_on_every_case_endpoint(client):
    for suffix in ("", "/suspects", "/timeline", "/facts", "/clues"):
        err(client.get(f"{API}/cases/nope{suffix}"), 404, "CASE_NOT_FOUND")


def test_suspects_are_public_profiles(client):
    suspects = ok(client.get(f"{API}/cases/case_001/suspects"))["items"]
    assert [s["suspect_id"] for s in suspects] == ["suspect_001", "suspect_002", "suspect_003"]
    # Background, speech style and personality are prompt-only and never leave the backend.
    assert set(suspects[0]) == {
        "suspect_id", "name", "age", "occupation", "public_description", "relationship_to_victim",
    }


def test_timeline_facts_and_clues_are_public_only(client):
    timeline = ok(client.get(f"{API}/cases/case_001/timeline"))["items"]
    assert timeline and all(e["certainty"] for e in timeline)
    assert "[" not in timeline[0]["time_text"]  # the certainty tag is split off

    facts = ok(client.get(f"{API}/cases/case_001/facts"))["items"]
    assert facts and set(facts[0]) == {"fact_id", "statement", "category"}

    clues = ok(client.get(f"{API}/cases/case_001/clues"))["items"]
    assert "clue_001" in {c["clue_id"] for c in clues}
    assert "clue_014" not in {c["clue_id"] for c in clues}  # stage-gated clue is not listed
    assert "description" not in clues[0]  # revealed only on discovery
