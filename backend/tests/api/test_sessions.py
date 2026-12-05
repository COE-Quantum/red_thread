"""Session lifecycle, history and progress summary."""

from __future__ import annotations

from .conftest import API, err, new_session, ok, talk


def test_create_session_returns_201_location_and_initial_state(client):
    response = client.post(f"{API}/sessions", json={"case_id": "case_001"})
    data = ok(response, 201)
    assert response.headers["location"] == f"{API}/sessions/{data['session_id']}"
    state = data["state"]
    assert state["revision"] == 0 and state["status"] == "active"
    assert state["stage"]["stage_id"] == "stage_1" and state["total_stages"] == 5
    assert state["discovered_clue_ids"] == [] and state["interviewed_suspect_ids"] == []


def test_create_session_rejects_bad_input(client):
    err(client.post(f"{API}/sessions", json={"case_id": "nope"}), 404, "CASE_NOT_FOUND")
    err(client.post(f"{API}/sessions", json={}), 422, "REQUEST_VALIDATION_ERROR")
    err(client.post(f"{API}/sessions", json={"case_id": "case_001", "x": 1}), 422, "REQUEST_VALIDATION_ERROR")


def test_get_and_delete_session(client):
    sid = new_session(client)
    assert ok(client.get(f"{API}/sessions/{sid}"))["session_id"] == sid
    assert ok(client.delete(f"{API}/sessions/{sid}")) == {"session_id": sid, "deleted": True}
    err(client.get(f"{API}/sessions/{sid}"), 404, "SESSION_NOT_FOUND")
    err(client.delete(f"{API}/sessions/{sid}"), 404, "SESSION_NOT_FOUND")


def test_unknown_session_is_404_on_every_session_endpoint(client):
    base = f"{API}/sessions/missing"
    for path in ("", "/clues", "/evidence", "/progression", "/unlocks", "/progress", "/history"):
        err(client.get(base + path), 404, "SESSION_NOT_FOUND")
    err(client.post(f"{base}/clues/clue_001/discover"), 404, "SESSION_NOT_FOUND")
    err(talk(client, "missing"), 404, "SESSION_NOT_FOUND")


def test_sessions_are_isolated(client):
    first, second = new_session(client), new_session(client)
    talk(client, first)
    assert ok(client.get(f"{API}/sessions/{first}/history"))["total"] == 2
    assert ok(client.get(f"{API}/sessions/{second}/history"))["total"] == 0


def test_history_filters_and_pages(client):
    sid = new_session(client)
    talk(client, sid, "suspect_001", "First question.")
    talk(client, sid, "suspect_002", "Second question.")
    talk(client, sid, "suspect_002", "Third question.")

    everything = ok(client.get(f"{API}/sessions/{sid}/history"))
    assert everything["total"] == 6
    assert {c["npc_id"]: c["turn_count"] for c in everything["conversations"]} == {
        "suspect_001": 1, "suspect_002": 2,
    }

    page = ok(client.get(f"{API}/sessions/{sid}/history?npc_id=suspect_002&limit=2&offset=1"))
    assert page["total"] == 4 and len(page["messages"]) == 2
    assert [m["sequence_number"] for m in page["messages"]] == [2, 3]
    err(client.get(f"{API}/sessions/{sid}/history?npc_id=ghost"), 404, "NPC_NOT_FOUND")
    err(client.get(f"{API}/sessions/{sid}/history?limit=0"), 422, "REQUEST_VALIDATION_ERROR")


def test_progress_summary(client):
    sid = new_session(client)
    progress = ok(client.get(f"{API}/sessions/{sid}/progress"))
    assert progress["clues"]["discovered"] == 0 and progress["clues"]["total"] == 23
    assert progress["interviews_total"] == 3 and progress["conversations"] == []
    assert progress["next_stage"]["requirements_total"] > 0
