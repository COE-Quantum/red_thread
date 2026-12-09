"""Clue discovery, evidence board, interviews and stage progression."""

from __future__ import annotations

from .conftest import (
    API, EARLY_CLUES, SUSPECTS, complete_interview, discover, err, new_session, ok, talk,
)


def test_discover_clue_reveals_its_description(client):
    sid = new_session(client)
    data = ok(discover(client, sid, "clue_001"))
    assert data["already_discovered"] is False and data["clue"]["description"]
    assert data["state"]["discovered_clue_ids"] == ["clue_001"] and data["state"]["revision"] == 1

    again = ok(discover(client, sid, "clue_001"))
    assert again["already_discovered"] is True and again["state"]["revision"] == 1


def test_locked_and_unknown_clues(client):
    sid = new_session(client)
    err(discover(client, sid, "clue_014"), 403, "CLUE_LOCKED")
    err(discover(client, sid, "clue_999"), 404, "CLUE_NOT_FOUND")
    assert ok(client.get(f"{API}/sessions/{sid}"))["revision"] == 0


def test_stale_expected_revision_is_a_conflict(client):
    sid = new_session(client)
    ok(discover(client, sid, "clue_001", expected_revision=0))
    error = err(discover(client, sid, "clue_004", expected_revision=0), 409, "REVISION_CONFLICT")
    assert error["details"] == ["expected revision 0, stored revision 1"]


def test_evidence_and_clue_lists(client):
    sid = new_session(client)
    before = ok(client.get(f"{API}/sessions/{sid}/evidence"))
    assert before["collected"] == [] and "clue_001" in {c["clue_id"] for c in before["collectable"]}

    ok(discover(client, sid, "clue_001"))
    after = ok(client.get(f"{API}/sessions/{sid}/evidence"))
    assert [c["clue_id"] for c in after["collected"]] == ["clue_001"]
    assert "clue_001" not in {c["clue_id"] for c in after["collectable"]}

    clues = ok(client.get(f"{API}/sessions/{sid}/clues"))
    assert clues["discovered_count"] == 1 and clues["total_count"] == 23


def test_discovery_unlocks_the_next_stage(client):
    sid = new_session(client)
    unlocked = []
    for clue in EARLY_CLUES[:3]:
        unlocked += ok(discover(client, sid, clue))["newly_unlocked_stages"]
    assert [s["stage_id"] for s in unlocked] == ["stage_2"]

    progression = ok(client.get(f"{API}/sessions/{sid}/progression"))
    assert progression["current_stage"]["stage_id"] == "stage_2"
    assert progression["is_final_stage"] is False
    assert set(progression["next_stage"]) == {"requirements_met", "requirements_total"}

    unlocks = ok(client.get(f"{API}/sessions/{sid}/unlocks"))
    assert unlocks["unlocked_stage_ids"] == ["stage_1", "stage_2"]


def test_interview_needs_a_real_conversation_and_is_idempotent(client):
    sid = new_session(client)
    error = err(complete_interview(client, sid, "suspect_001"), 409, "INTERVIEW_NOT_READY")
    assert error["details"] == ["required_exchanges=1", "exchanges=0"]
    err(complete_interview(client, sid, "ghost"), 404, "NPC_NOT_FOUND")

    ok(talk(client, sid, "suspect_001"))
    first = ok(complete_interview(client, sid, "suspect_001"))
    assert first["already_completed"] is False
    assert first["newly_collectable_clues"]  # the suspect's witness statement
    assert ok(complete_interview(client, sid, "suspect_001"))["already_completed"] is True


def test_full_investigation_reaches_the_final_stage_through_the_api(client):
    sid = new_session(client)
    for clue in EARLY_CLUES:
        ok(discover(client, sid, clue))
    for suspect in SUSPECTS:
        ok(talk(client, sid, suspect, "Walk me through your evening."))
        ok(complete_interview(client, sid, suspect))
    assert ok(client.get(f"{API}/sessions/{sid}"))["stage"]["stage_id"] == "stage_3"
    err(discover(client, sid, "clue_023"), 403, "CLUE_LOCKED")  # waits for stage 4

    for clue in ("clue_014", "clue_019", "clue_020"):
        ok(discover(client, sid, clue))
    assert ok(client.get(f"{API}/sessions/{sid}"))["stage"]["stage_id"] == "stage_4"

    for clue in ("clue_008", "clue_009", "clue_010", "clue_023"):
        last = ok(discover(client, sid, clue))
    assert [s["stage_id"] for s in last["newly_unlocked_stages"]] == ["stage_5"]
    progression = ok(client.get(f"{API}/sessions/{sid}/progression"))
    assert progression["is_final_stage"] is True and progression["next_stage"] is None
