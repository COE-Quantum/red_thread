
from __future__ import annotations

import pytest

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


def url(session_id):
    return f"{API}/sessions/{session_id}/notes"


def save(client, session_id, **body):
    return client.put(url(session_id), json=body)


# ------------------------------------------------------------------ read and save
def test_new_session_has_empty_notes(client):
    sid = new_session(client)
    data = ok(client.get(url(sid)))
    assert data["session_id"] == sid and data["revision"] == 0 and data["updated_at"] is None
    assert data["suspect_hypotheses"] == [] and data["motive_draft"] == "" and data["annotations"] == []


def test_save_and_read_back(client):
    sid = new_session(client)
    saved = ok(save(client, sid, **NOTES))
    assert saved["motive_draft"] == NOTES["motive_draft"]
    assert saved["updated_at"] is not None

    data = ok(client.get(url(sid)))
    assert data["motive_draft"] == NOTES["motive_draft"]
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
    assert ok(client.get(url(session_b)))["motive_draft"] == ""


# ----------------------------------------------------- persistence and revisions
def test_notes_persist_across_turns(client):
    sid = new_session(client)
    ok(save(client, sid, **NOTES))
    ok(discover(client, sid, "clue_001"))  # the game moves on...
    ok(talk(client, sid))  # ...and the detective questions a suspect
    data = ok(client.get(url(sid)))
    assert data["motive_draft"] == NOTES["motive_draft"]
    assert len(data["suspect_hypotheses"]) == 2
    assert data["revision"] > 0  # the game revision moved, the notes are still there


def test_stale_revision_is_rejected_with_409(client):
    sid = new_session(client)
    ok(save(client, sid, expected_revision=0, motive_draft="saved at revision 0"))
    ok(discover(client, sid, "clue_001"))  # the game is now at revision 1

    error = err(save(client, sid, expected_revision=0, motive_draft="stale"), 409, "REVISION_CONFLICT")
    assert "expected_revision=0" in error["details"] and "current_revision=1" in error["details"]
    assert ok(client.get(url(sid)))["motive_draft"] == "saved at revision 0"  # nothing was changed

    ok(save(client, sid, expected_revision=1, motive_draft="up to date"))  # the right revision works


def test_revision_is_optional(client):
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


def test_cannot_annotate_a_clue_you_have_not_discovered(client):
    sid = new_session(client)
    for clue in ("clue_004", "clue_023"):  # collectable but not found / still locked: same answer
        err(save(client, sid, annotations=[{"clue_id": clue, "text": "x"}]), 403, "CLUE_NOT_DISCOVERED")
    assert ok(client.get(url(sid)))["annotations"] == []


def test_unknown_suspect_or_clue(client):
    sid = new_session(client)
    err(save(client, sid, suspect_hypotheses=[{"suspect_id": "nobody", "stance": "unsure"}]), 404, "NPC_NOT_FOUND")
    err(save(client, sid, annotations=[{"clue_id": "clue_999", "text": "x"}]), 404, "CLUE_NOT_FOUND")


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
    sid = new_session(client)
    ok(save(client, sid, **NOTES))
    ok(client.delete(f"{API}/sessions/{sid}"))
    err(client.get(url(sid)), 404, "SESSION_NOT_FOUND")
    assert sid not in client.app.state.container.notes._notebooks  # nothing left in memory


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
