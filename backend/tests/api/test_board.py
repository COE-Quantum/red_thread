"""Tests for the deduction board API (Sprint 4, RT-019-10): saved cards and connections.

`client`, `ok`, `err`, `new_session`, `discover` and `talk` come from conftest.py.
"""

from __future__ import annotations

import json

import pytest

from .conftest import API, FakeLLMEngine, discover, err, json_reply, new_session, ok, talk

BOARD = {
    "cards": [{"clue_id": "clue_001", "x": 40, "y": -12.5}, {"clue_id": "clue_004", "x": 300, "y": 80}],
    "connections": [{"from": "clue_001", "to": "clue_004", "type": "supports"}],
}


@pytest.fixture(params=["memory", "sqlite"])
def client(request, make_client, llm, tmp_path):
    """Every test that uses ``client`` runs against both session stores."""
    return make_client(llm, session_store=request.param, session_db_path=tmp_path / "sessions.sqlite3")


def url(session_id):
    return f"{API}/sessions/{session_id}/board"


def save(client, session_id, **body):
    return client.put(url(session_id), json=body)


def board_session(client) -> str:
    """A session that has discovered the two clues of ``BOARD`` (game revision 2)."""
    sid = new_session(client)
    ok(discover(client, sid, "clue_001"))
    ok(discover(client, sid, "clue_004"))
    return sid


# ------------------------------------------------------------------ read and save
def test_new_session_has_an_empty_board(client):
    sid = new_session(client)
    data = ok(client.get(url(sid)))
    assert data["session_id"] == sid and data["revision"] == 0
    assert data["board_revision"] == 0 and data["updated_at"] is None
    assert data["cards"] == [] and data["connections"] == []


def test_save_and_read_back(client):
    sid = board_session(client)
    saved = ok(save(client, sid, **BOARD))
    assert saved["board_revision"] == 1 and saved["updated_at"] is not None
    assert saved["cards"] == BOARD["cards"] and saved["connections"] == BOARD["connections"]
    assert ok(client.get(url(sid))) == saved


def test_save_replaces_everything(client):
    sid = board_session(client)
    ok(save(client, sid, **BOARD))
    ok(save(client, sid, cards=[{"clue_id": "clue_001", "x": 1, "y": 2}]))
    data = ok(client.get(url(sid)))
    assert data["cards"] == [{"clue_id": "clue_001", "x": 1, "y": 2}] and data["connections"] == []


def test_boards_are_private_to_their_session(client):
    first, second = board_session(client), new_session(client)
    ok(save(client, first, **BOARD))
    assert ok(client.get(url(second)))["cards"] == []


def test_saving_the_board_does_not_change_the_game_revision(client):
    sid = board_session(client)
    assert ok(save(client, sid, **BOARD))["revision"] == 2
    assert ok(client.get(f"{API}/sessions/{sid}"))["revision"] == 2


def test_the_board_and_the_notes_do_not_overwrite_each_other(client):
    sid = board_session(client)
    ok(save(client, sid, **BOARD))
    ok(client.put(f"{API}/sessions/{sid}/notes", json={"motive_draft": "Money."}))
    ok(talk(client, sid))
    assert ok(client.get(url(sid)))["cards"] == BOARD["cards"]
    ok(save(client, sid))
    assert ok(client.get(f"{API}/sessions/{sid}/notes"))["motive_draft"] == "Money."


# ------------------------------------------------------------------ stale saves
def test_a_stale_board_is_refused(client):
    sid = board_session(client)
    ok(save(client, sid, expected_board_revision=0, **BOARD))
    error = err(save(client, sid, expected_board_revision=0), 409, "BOARD_REVISION_CONFLICT")
    assert error["details"] == ["expected revision 0, current revision 1"]
    assert ok(client.get(url(sid)))["cards"] == BOARD["cards"]
    assert ok(save(client, sid, expected_board_revision=1))["board_revision"] == 2


def test_a_stale_game_revision_is_refused(client):
    sid = board_session(client)
    err(save(client, sid, expected_revision=1, **BOARD), 409, "REVISION_CONFLICT")
    ok(save(client, sid, expected_revision=2, **BOARD))


# ------------------------------------------------------------------- the checks
@pytest.mark.parametrize(
    "board_with",
    [
        lambda clue: {"cards": [{"clue_id": clue, "x": 0, "y": 0}]},
        lambda clue: {"connections": [{"from": "clue_001", "to": clue, "type": "related_to"}]},
        lambda clue: {"connections": [{"from": clue, "to": "clue_001", "type": "related_to"}]},
    ],
)
def test_clue_ids_cannot_be_probed(client, board_with):
    sid = new_session(client)
    ok(discover(client, sid, "clue_001"))
    # Unknown, collectable but not found, and still locked: exactly the same answer.
    errors = [
        err(save(client, sid, **board_with(clue)), 403, "CLUE_NOT_DISCOVERED")
        for clue in ("clue_999", "clue_004", "clue_023")
    ]
    assert errors[0] == errors[1] == errors[2]
    assert ok(client.get(url(sid)))["board_revision"] == 0


@pytest.mark.parametrize("kind", ["supports", "contradicts", "same_source", "related_to"])
def test_every_connection_type_can_be_saved(client, kind):
    sid = board_session(client)
    link = {"from": "clue_001", "to": "clue_004", "type": kind}
    assert ok(save(client, sid, connections=[link]))["connections"] == [link]


def test_two_cards_may_have_connections_of_different_types(client):
    sid = board_session(client)
    links = [{"from": "clue_001", "to": "clue_004", "type": t} for t in ("contradicts", "same_source")]
    assert ok(save(client, sid, connections=links))["connections"] == links


@pytest.mark.parametrize(
    "body",
    [
        {"cards": [{"clue_id": "clue_001", "x": 0, "y": 0}] * 2},  # one card per clue
        {"cards": [{"clue_id": "clue_001", "x": 1e9, "y": 0}]},  # far outside the board
        {"cards": [{"clue_id": "clue_001", "x": "4", "y": 0}]},
        {"cards": [{"clue_id": "clue_001", "x": 0}]},
        {"connections": [{"from": "clue_001", "to": "clue_001", "type": "supports"}]},  # to itself
        {"connections": [{"from": "clue_001", "to": "clue_004", "type": "proves"}]},
        {"connections": [
            {"from": "clue_001", "to": "clue_004", "type": "supports"},
            {"from": "clue_004", "to": "clue_001", "type": "supports"},  # the same link, turned around
        ]},
        {"expected_board_revision": -1},
        {"expected_board_revision": "1"},
        {"unknown_field": 1},
    ],
)
def test_bad_boards_are_rejected(client, body):
    sid = board_session(client)
    err(client.put(url(sid), json=body), 422, "REQUEST_VALIDATION_ERROR")
    assert ok(client.get(url(sid)))["board_revision"] == 0


def test_infinite_positions_are_rejected(client):
    sid = board_session(client)
    text = '{"cards": [{"clue_id": "clue_001", "x": Infinity, "y": 0}]}'
    response = client.put(url(sid), content=text, headers={"content-type": "application/json"})
    assert response.status_code in (400, 422)


def test_unknown_session(client):
    err(client.get(url("no-such-session")), 404, "SESSION_NOT_FOUND")
    err(save(client, "no-such-session"), 404, "SESSION_NOT_FOUND")


def test_the_largest_board_fits_in_one_request():
    from api.config import Settings
    from api.routes.board import MAX_CARDS, MAX_CONNECTIONS

    body = {
        "expected_revision": 9999,
        "expected_board_revision": 99999,
        "cards": [{"clue_id": "clue_001", "x": -19999, "y": -19999}] * MAX_CARDS,
        "connections": [{"from": "clue_001", "to": "clue_002", "type": "contradicts"}] * MAX_CONNECTIONS,
    }
    assert len(json.dumps(body)) < Settings().max_body_bytes
    assert MAX_CARDS >= 53  # case 001


# ------------------------------------------------------------------- groups
def test_groups_describe_discovered_clues_only(client):
    sid = board_session(client)
    groups = ok(client.get(url(sid)))["groups"]
    assert [c["clue_id"] for c in groups["clues"]] == ["clue_001", "clue_004"]
    assert {c["stage_id"] for c in groups["clues"]} == {"stage_1"}
    assert [s["stage_id"] for s in groups["stages"]] == ["stage_1"]


def test_groups_of_the_playable_case(make_client):
    """Walk the real case to stage 3 and check stage and person on the way."""
    client = make_client(case_data_root=None)
    sid = new_session(client)
    for clue in ("clue_001", "clue_003", "clue_004", "clue_006", "clue_008", "clue_009"):
        ok(discover(client, sid, clue))
    groups = ok(client.get(url(sid)))["groups"]
    clues = {c["clue_id"]: c for c in groups["clues"]}

    assert clues["clue_001"]["stage_id"] == "stage_1" and clues["clue_008"]["stage_id"] == "stage_2"
    assert clues["clue_001"]["suspect_ids"] == []
    assert clues["clue_008"]["suspect_ids"] == ["suspect_002", "suspect_003"]  # named in its text
    # The victim shares a surname with a suspect; the victim's own things are not about that suspect.
    assert clues["clue_009"]["suspect_ids"] == []

    met = ok(client.get(f"{API}/sessions/{sid}/suspects"))["suspects"]
    assert groups["suspects"] == [{"suspect_id": s["suspect_id"], "name": s["name"]} for s in met]


@pytest.mark.parametrize(
    "name,text,named",
    [
        ("Kabir Malhotra", "Kabir's bank records", True),
        ("Kabir Malhotra", "A call from Mr. Malhotra", True),
        ("Kabir Malhotra", "Rishabh Malhotra's phone", False),  # the victim, same surname
        ("Dr. Samar Dutt", "Dr. S. Dutt, in at 6:31 PM", True),
        ("Chief Devraj Rathore", "The chief of police", False),  # a title is not a name
        ("Philomena D'Costa", "from D'Costa's desk", True),
        ("Vivek Rana", "Ranaway", False),
    ],
)
def test_who_counts_as_named(name, text, named):
    from api.services.board_service import _is_named

    assert _is_named(name, text) is named


def test_groups_never_name_someone_the_player_has_not_met(make_client):
    from api.services.board_service import named_suspect_ids

    client = make_client(case_data_root=None)
    runtime = client.app.state.container.registry.get("case_001")
    engine = runtime.engine
    text_names = {c.clue_id: named_suspect_ids(engine, c, engine.case.suspect_ids) for c in engine.list_clues()}
    assert "suspect_007" in text_names["clue_039"]
    assert "suspect_007" not in named_suspect_ids(engine, engine.get_clue("clue_039"), ("suspect_001",))
    # Only the text on the card counts: this card's hidden author is not given away.
    assert text_names["clue_004"] == ()


# ------------------------------------------------------------------ lifetime
def test_a_restart_keeps_the_board(make_client, tmp_path):
    def start():
        return make_client(session_store="sqlite", session_db_path=tmp_path / "sessions.sqlite3")

    client = start()
    sid = board_session(client)
    saved = ok(save(client, sid, **BOARD))
    client.app.state.container.close()

    client = start()
    assert ok(client.get(url(sid))) == saved
    err(save(client, sid, expected_board_revision=0), 409, "BOARD_REVISION_CONFLICT")
    assert ok(save(client, sid, expected_board_revision=1))["board_revision"] == 2


@pytest.mark.parametrize("store", ["memory", "sqlite"])
def test_a_board_saved_while_a_suspect_answers_is_kept(make_client, tmp_path, store):
    def answer(prompt):
        ok(client.put(url(sid), json={**BOARD, "expected_revision": 2, "expected_board_revision": 0}))
        return json_reply()

    client = make_client(FakeLLMEngine(answer), session_store=store, session_db_path=tmp_path / "s.sqlite3")
    sid = board_session(client)
    ok(talk(client, sid, expected_revision=2))
    assert ok(client.get(url(sid)))["cards"] == BOARD["cards"]
    assert ok(client.get(f"{API}/sessions/{sid}/history"))["total"] == 2


def test_the_board_can_still_be_saved_after_the_game_has_ended(client):
    sid = board_session(client)
    result = ok(client.post(f"{API}/sessions/{sid}/accuse", json={
        "suspect_id": "suspect_001", "motive_id": "motive_challenge_aarav", "supporting_clue_ids": ["clue_001"],
    }))
    assert result["status"] == "failed"
    ok(save(client, sid, **BOARD))
