
from __future__ import annotations

import pytest

from api.services import notes_service

from .conftest import API, discover, err, ok, new_session

pytestmark = pytest.mark.sprint3


def notes_url(session_id, note_id=None):
    url = f"{API}/sessions/{session_id}/notes"
    return f"{url}/{note_id}" if note_id else url


def add_note(client, session_id, **fields):
    fields.setdefault("content", "The study door was locked from inside.")
    return ok(client.post(notes_url(session_id), json=fields), 201)


# ---------------------------------------------------------------- the 5 actions
def test_create_and_list_notes(client):
    sid = new_session(client)
    note = add_note(client, sid, title="Door", content="Locked from inside.")
    assert note["note_id"].startswith("note_")
    assert note["title"] == "Door" and note["content"] == "Locked from inside."

    listing = ok(client.get(notes_url(sid)))
    assert listing["count"] == 1
    assert listing["notes"][0]["note_id"] == note["note_id"]


def test_new_session_has_no_notes(client):
    sid = new_session(client)
    assert ok(client.get(notes_url(sid)))["notes"] == []


def test_read_one_note(client):
    sid = new_session(client)
    note = add_note(client, sid)
    assert ok(client.get(notes_url(sid, note["note_id"]))) == note


def test_edit_note(client):
    sid = new_session(client)
    note = add_note(client, sid, content="first idea")
    edited = ok(client.put(notes_url(sid, note["note_id"]), json={"content": "better idea"}))
    assert edited["content"] == "better idea"
    assert edited["note_id"] == note["note_id"]  # same note
    assert edited["created_at"] == note["created_at"]  # creation time never changes


def test_delete_note(client):
    sid = new_session(client)
    note = add_note(client, sid)
    ok(client.delete(notes_url(sid, note["note_id"])))
    err(client.get(notes_url(sid, note["note_id"])), 404, "NOTE_NOT_FOUND")
    assert ok(client.get(notes_url(sid)))["count"] == 0


# ------------------------------------------------------------ bad input is rejected
@pytest.mark.parametrize(
    "body",
    [
        {},  # no content
        {"content": ""},  # empty
        {"content": "   "},  # only spaces
        {"content": "x" * 2001},  # too long
        {"content": "ok", "title": "t" * 121},  # title too long
        {"content": "ok", "unknown_field": 1},  # fields we do not know
    ],
)
def test_bad_note_is_rejected(client, body):
    sid = new_session(client)
    err(client.post(notes_url(sid), json=body), 422, "REQUEST_VALIDATION_ERROR")
    assert ok(client.get(notes_url(sid)))["count"] == 0


# --------------------------------------------------------------------- linking
def test_can_link_a_discovered_clue_and_a_suspect(client):
    sid = new_session(client)
    ok(discover(client, sid, "clue_001"))
    note = add_note(client, sid, linked_clue_ids=["clue_001"], linked_suspect_ids=["suspect_001"])
    assert note["linked_clue_ids"] == ["clue_001"]
    assert note["linked_suspect_ids"] == ["suspect_001"]


def test_cannot_link_a_clue_you_have_not_discovered(client):
    sid = new_session(client)
    # clue_023 is hidden, clue_004 is only collectable: both get the same answer.
    for clue in ("clue_023", "clue_004"):
        body = {"content": "x", "linked_clue_ids": [clue]}
        err(client.post(notes_url(sid), json=body), 403, "CLUE_NOT_DISCOVERED")


def test_unknown_clue_or_suspect(client):
    sid = new_session(client)
    err(client.post(notes_url(sid), json={"content": "x", "linked_clue_ids": ["clue_999"]}), 404, "CLUE_NOT_FOUND")
    err(client.post(notes_url(sid), json={"content": "x", "linked_suspect_ids": ["nobody"]}), 404, "NPC_NOT_FOUND")


# ------------------------------------------------------- notes belong to a session
def test_notes_are_private_to_their_session(client):
    session_a, session_b = new_session(client), new_session(client)
    note = add_note(client, session_a)
    assert ok(client.get(notes_url(session_b)))["notes"] == []
    err(client.get(notes_url(session_b, note["note_id"])), 404, "NOTE_NOT_FOUND")


def test_unknown_session(client):
    err(client.get(notes_url("no-such-session")), 404, "SESSION_NOT_FOUND")
    err(client.post(notes_url("no-such-session"), json={"content": "x"}), 404, "SESSION_NOT_FOUND")


def test_unknown_note(client):
    sid = new_session(client)
    err(client.get(notes_url(sid, "note_missing")), 404, "NOTE_NOT_FOUND")
    err(client.put(notes_url(sid, "note_missing"), json={"content": "x"}), 404, "NOTE_NOT_FOUND")
    err(client.delete(notes_url(sid, "note_missing")), 404, "NOTE_NOT_FOUND")


def test_deleting_a_session_deletes_its_notes(client):
    sid = new_session(client)
    add_note(client, sid)
    ok(client.delete(f"{API}/sessions/{sid}"))
    err(client.get(notes_url(sid)), 404, "SESSION_NOT_FOUND")
    assert sid not in client.app.state.container.notes._notebooks  # nothing left in memory


def test_saving_a_note_does_not_change_the_game_revision(client):
    sid = new_session(client)
    before = ok(client.get(f"{API}/sessions/{sid}"))["revision"]
    add_note(client, sid)
    after = ok(client.get(f"{API}/sessions/{sid}"))["revision"]
    assert before == after


def test_note_limit(client, monkeypatch):
    monkeypatch.setattr(notes_service, "MAX_NOTES_PER_SESSION", 2)  # pretend the limit is 2
    sid = new_session(client)
    add_note(client, sid)
    add_note(client, sid)
    err(client.post(notes_url(sid), json={"content": "third"}), 409, "NOTE_LIMIT_REACHED")
