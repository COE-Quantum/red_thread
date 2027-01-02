"""Tests for the session notes API (Sprint 3, S3-UI-01).

Each test follows the same 3 steps: prepare something, call the API, check the result.
`client`, `ok`, `err`, `new_session`, `discover` and `talk` come from conftest.py.
"""

from __future__ import annotations

import pytest

from shared.contracts.errors import ResourceNotFoundError

from .conftest import API, discover, err, new_session, ok, talk

pytestmark = pytest.mark.sprint3

NOTES = {
    "suspect_hypotheses": [
        {"suspect_id": "suspect_002", "stance": "prime_suspect", "reasoning": "Lied about the club."},
        {"suspect_id": "suspect_001", "stance": "cleared"},
    ],
    "motive_draft": "Money: he was about to lose the business.",
    "annotations": [{"text": "Check the CCTV timing."}],
}


@pytest.fixture(params=["memory", "sqlite"])
def client(request, make_client, llm, tmp_path):
    """Every test in this file runs against both session stores."""
    return make_client(llm, session_store=request.param, session_db_path=tmp_path / "sessions.sqlite3")


def url(session_id):
    return f"{API}/sessions/{session_id}/notes"


def save(client, session_id, **body):
    return client.put(url(session_id), json=body)


# ------------------------------------------------------------------ read and save
def test_new_session_has_empty_notes(client):
    sid = new_session(client)
    data = ok(client.get(url(sid)))
    assert data["session_id"] == sid and data["revision"] == 0 and data["updated_at"] is None
    assert data["notes_revision"] == 0
    assert data["suspect_hypotheses"] == [] and data["motive_draft"] == "" and data["annotations"] == []


def test_save_and_read_back(client):
    sid = new_session(client)
    saved = ok(save(client, sid, **NOTES))
    assert saved["motive_draft"] == NOTES["motive_draft"]
    assert saved["updated_at"] is not None and saved["notes_revision"] == 1

    data = ok(client.get(url(sid)))
    assert data["motive_draft"] == NOTES["motive_draft"] and data["notes_revision"] == 1
    assert [h["suspect_id"] for h in data["suspect_hypotheses"]] == ["suspect_002", "suspect_001"]
    assert data["suspect_hypotheses"][1]["reasoning"] == ""  # optional field gets its default
    assert data["annotations"] == [{"clue_id": None, "text": "Check the CCTV timing."}]


def test_save_replaces_everything(client):
    sid = new_session(client)
    ok(save(client, sid, **NOTES))
    ok(save(client, sid, motive_draft="Only this now."))
    data = ok(client.get(url(sid)))
    assert data["motive_draft"] == "Only this now."
    assert data["suspect_hypotheses"] == [] and data["annotations"] == []


def test_notes_are_private_to_their_session(client):
    session_a, session_b = new_session(client), new_session(client)
    ok(save(client, session_a, **NOTES))
    other = ok(client.get(url(session_b)))
    assert other["motive_draft"] == "" and other["notes_revision"] == 0


# --------------------------------------------- notes revision: two tabs, one notebook
def test_notes_revision_counts_saves(client):
    sid = new_session(client)
    assert [ok(save(client, sid, motive_draft=f"draft {n}"))["notes_revision"] for n in (1, 2, 3)] == [1, 2, 3]
    assert ok(client.get(url(sid)))["notes_revision"] == 3


def test_two_tabs_cannot_overwrite_each_other(client):
    sid = new_session(client)
    # Both tabs open the notebook and see the same thing.
    tab_a = ok(client.get(url(sid)))
    tab_b = ok(client.get(url(sid)))
    assert tab_a["notes_revision"] == tab_b["notes_revision"] == 0

    # Tab A saves first.
    saved_by_a = ok(save(client, sid, expected_notes_revision=0, motive_draft="Tab A's draft"))
    assert saved_by_a["notes_revision"] == 1

    # Tab B still holds the old notebook. Its save is refused instead of silently replacing tab A's.
    error = err(
        save(client, sid, expected_notes_revision=0, motive_draft="Tab B's draft"),
        409,
        "NOTES_REVISION_CONFLICT",
    )
    assert error["details"] == ["expected revision 0, current revision 1"]
    data = ok(client.get(url(sid)))
    assert data["motive_draft"] == "Tab A's draft"  # tab A's work survived

    # The game never moved: this is exactly the case the game-revision check cannot catch.
    assert data["revision"] == 0

    # Tab B reloads, sees tab A's notes, and can now save on top of them.
    saved_by_b = ok(save(client, sid, expected_notes_revision=data["notes_revision"], motive_draft="Merged draft"))
    assert saved_by_b["notes_revision"] == 2


def test_notes_revision_is_optional(client):
    sid = new_session(client)
    ok(save(client, sid, motive_draft="first"))
    ok(save(client, sid, motive_draft="second, no revision sent"))  # a client that skips the guard still works


def test_both_revisions_can_be_sent(client):
    sid = new_session(client)
    ok(save(client, sid, expected_revision=0, expected_notes_revision=0, motive_draft="both fresh"))
    ok(discover(client, sid, "clue_001"))  # the game moves on: revision 1
    err(save(client, sid, expected_revision=0, expected_notes_revision=1, motive_draft="x"), 409, "REVISION_CONFLICT")
    ok(save(client, sid, expected_revision=1, expected_notes_revision=1, motive_draft="both fresh again"))


# ----------------------------------------------------- game revision and persistence
def test_notes_persist_across_turns(client):
    sid = new_session(client)
    ok(save(client, sid, **NOTES))
    ok(discover(client, sid, "clue_001"))  # the game moves on...
    ok(talk(client, sid))  # ...and the detective questions a suspect
    data = ok(client.get(url(sid)))
    assert data["motive_draft"] == NOTES["motive_draft"]
    assert len(data["suspect_hypotheses"]) == 2
    assert data["revision"] > 0 and data["notes_revision"] == 1  # the game moved, the notebook did not


def test_stale_game_revision_is_rejected_with_409(client):
    sid = new_session(client)
    ok(save(client, sid, expected_revision=0, motive_draft="saved at revision 0"))
    ok(discover(client, sid, "clue_001"))  # the game is now at revision 1

    error = err(save(client, sid, expected_revision=0, motive_draft="stale"), 409, "REVISION_CONFLICT")
    assert error["details"] == ["expected revision 0, current revision 1"]  # same shape as the dialogue endpoint
    assert ok(client.get(url(sid)))["motive_draft"] == "saved at revision 0"  # nothing was changed

    ok(save(client, sid, expected_revision=1, motive_draft="up to date"))  # the right revision works


def test_game_revision_is_optional(client):
    sid = new_session(client)
    ok(discover(client, sid, "clue_001"))
    ok(save(client, sid, motive_draft="no revision sent"))


def test_saving_notes_does_not_change_the_game_revision(client):
    sid = new_session(client)
    before = ok(client.get(f"{API}/sessions/{sid}"))["revision"]
    ok(save(client, sid, **NOTES))
    assert ok(client.get(f"{API}/sessions/{sid}"))["revision"] == before


# ------------------------------------------------------------------- the checks
def test_can_annotate_a_discovered_clue(client):
    sid = new_session(client)
    ok(discover(client, sid, "clue_001"))
    data = ok(save(client, sid, annotations=[{"clue_id": "clue_001", "text": "Looks planted."}]))
    assert data["annotations"][0]["clue_id"] == "clue_001"


def test_clue_ids_cannot_be_probed(client):
    sid = new_session(client)
    # clue_999 does not exist, clue_004 is collectable but not found, clue_023 is still locked.
    # All three must get exactly the same answer, or a client could tell which guessed IDs are real.
    errors = [
        err(save(client, sid, annotations=[{"clue_id": clue, "text": "x"}]), 403, "CLUE_NOT_DISCOVERED")
        for clue in ("clue_999", "clue_004", "clue_023")
    ]
    assert errors[0] == errors[1] == errors[2]
    assert ok(client.get(url(sid)))["annotations"] == []


def test_unknown_suspect(client):
    sid = new_session(client)
    err(save(client, sid, suspect_hypotheses=[{"suspect_id": "nobody", "stance": "unsure"}]), 404, "NPC_NOT_FOUND")


@pytest.mark.parametrize(
    "body",
    [
        {"suspect_hypotheses": [{"suspect_id": "suspect_001", "stance": "guilty!"}]},  # unknown stance
        {"suspect_hypotheses": [{"suspect_id": "suspect_001", "stance": "unsure"}] * 2},  # same suspect twice
        {"motive_draft": "x" * 1001},  # too long
        {"annotations": [{"text": ""}]},  # empty comment
        {"annotations": [{"text": "x" * 301}]},  # comment too long
        {"annotations": [{"text": "x"}] * 26},  # too many comments
        {"expected_revision": -1},
        {"expected_revision": "3"},  # must be a real number
        {"expected_notes_revision": -1},
        {"expected_notes_revision": "1"},
        {"unknown_field": 1},
    ],
)
def test_bad_notes_are_rejected(client, body):
    sid = new_session(client)
    err(client.put(url(sid), json=body), 422, "REQUEST_VALIDATION_ERROR")
    assert ok(client.get(url(sid)))["motive_draft"] == ""


def test_unknown_session(client):
    err(client.get(url("no-such-session")), 404, "SESSION_NOT_FOUND")
    err(save(client, "no-such-session", motive_draft="x"), 404, "SESSION_NOT_FOUND")


# ------------------------------------------------------------ lifetime and browsers
def test_deleting_a_session_deletes_its_notes(client):
    repository = client.app.state.container.registry.get("case_001").repository
    sid = new_session(client)
    ok(save(client, sid, **NOTES))
    assert repository.get(sid).notes.notes_revision == 1  # stored inside the session itself
    ok(client.delete(f"{API}/sessions/{sid}"))
    err(client.get(url(sid)), 404, "SESSION_NOT_FOUND")
    with pytest.raises(ResourceNotFoundError):
        repository.get(sid)


def test_browser_may_use_put(client):
    sid = new_session(client)
    response = client.options(
        url(sid),
        headers={
            "Origin": "http://frontend.test",
            "Access-Control-Request-Method": "PUT",
            "Access-Control-Request-Headers": "content-type",
        },
    )
    assert response.status_code == 200
    assert "PUT" in response.headers["access-control-allow-methods"]
