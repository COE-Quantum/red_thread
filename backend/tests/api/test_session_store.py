"""Choosing the session store, recovering games after a restart, and all-or-nothing saves."""

from __future__ import annotations

import sqlite3
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path

import pytest

from api.config import Settings
from shared.contracts.errors import ExternalServiceError
from src.game_state import GameSession, InMemoryGameStateRepository, SqliteGameStateRepository
from tests.adversarial.oracle import set_stage

from .conftest import API, FakeLLMEngine, discover, err, json_reply, new_session, ok, talk


def runtime_of(client):
    return client.app.state.container.registry.get("case_001")


@pytest.fixture
def sqlite_client(make_client, tmp_path):
    """Builds a backend on one database file; call it again to 'restart' the backend."""
    path = tmp_path / "sessions.sqlite3"
    running = []

    def start():
        while running:
            running.pop().app.state.container.close()
        running.append(make_client(session_store="sqlite", session_db_path=path))
        return running[-1]

    return start


# ------------------------------------------------------------------ settings and health
def test_memory_is_the_default_store(client):
    assert Settings.from_env({}).session_store == "memory"
    assert isinstance(runtime_of(client).repository, InMemoryGameStateRepository)
    store = ok(client.get(f"{API}/health/ready"))["components"]["session_store"]
    assert store["status"] == "ok" and store["detail"].startswith("in-memory")


def test_store_settings_come_from_the_environment():
    settings = Settings.from_env({"API_SESSION_STORE": " SQLite ", "API_SESSION_DB_PATH": "x/y.sqlite3"})
    assert settings.session_store == "sqlite" and settings.session_db_path == Path("x/y.sqlite3")
    assert Settings.from_env({"API_SESSION_DB_PATH": " "}).session_db_path == Settings().session_db_path
    with pytest.raises(ValueError, match="API_SESSION_STORE"):
        Settings.from_env({"API_SESSION_STORE": "postgres"})


def test_health_reports_sqlite_and_notices_when_it_fails(sqlite_client, tmp_path):
    client = sqlite_client()
    assert isinstance(runtime_of(client).repository, SqliteGameStateRepository)
    store = ok(client.get(f"{API}/health/ready"))["components"]["session_store"]
    assert store["status"] == "ok" and store["detail"].startswith("sqlite")

    runtime_of(client).repository.close()
    error = err(client.get(f"{API}/health/ready"), 503, "NOT_READY")
    assert any(d.startswith("session_store: unavailable") for d in error["details"])
    assert str(tmp_path) not in str(error)


def test_backend_refuses_to_start_on_an_unusable_database(make_client, tmp_path):
    with pytest.raises(ExternalServiceError):
        make_client(session_store="sqlite", session_db_path=tmp_path)  # a folder, not a file


# ------------------------------------------------------------------ recovery
def test_a_restart_keeps_the_whole_game(sqlite_client):
    client = sqlite_client()
    sid = new_session(client)
    ok(discover(client, sid, "clue_001"))
    ok(talk(client, sid, "suspect_001", "Where were you?"))
    ok(client.post(f"{API}/sessions/{sid}/accuse", json={
        "suspect_id": "suspect_002", "motive_id": "motive_challenge_aarav",
        "supporting_clue_ids": ["clue_001"],
    }))
    paths = ("", "/history", "/clues", "/progress", "/resolution")
    before = [ok(client.get(f"{API}/sessions/{sid}{p}")) for p in paths]
    stored = runtime_of(client).repository.get(sid)
    assert stored.accusation_attempts == 1 and stored.resolution and len(stored.dialogue_history) == 2

    client = sqlite_client()
    assert runtime_of(client).repository.get(sid) == stored
    assert [ok(client.get(f"{API}/sessions/{sid}{p}")) for p in paths] == before
    assert ok(talk(client, sid, "suspect_001", "And then?"))["turn"]["turn_number"] == 2


NOTES = {
    "suspect_hypotheses": [{"suspect_id": "suspect_002", "stance": "unsure", "reasoning": "Nervous."}],
    "motive_draft": "Money.",
    "annotations": [{"clue_id": "clue_001", "text": "Odd."}, {"clue_id": None, "text": "Check the CCTV."}],
}


def test_a_restart_keeps_the_notes(sqlite_client):
    client = sqlite_client()
    sid = new_session(client)
    notes = f"{API}/sessions/{sid}/notes"
    ok(discover(client, sid, "clue_001"))
    saved = ok(client.put(notes, json=NOTES))
    assert saved["revision"] == 1 and saved["notes_revision"] == 1  # the game revision did not move
    ok(talk(client, sid))  # a later game change keeps them

    client = sqlite_client()
    assert ok(client.get(notes)) == {**saved, "revision": 3}
    err(client.put(notes, json={**NOTES, "expected_notes_revision": 0}), 409, "NOTES_REVISION_CONFLICT")
    again = ok(client.put(notes, json={"motive_draft": "Revenge.", "expected_notes_revision": 1}))
    assert again["notes_revision"] == 2 and again["annotations"] == []


@pytest.mark.parametrize("store", ["memory", "sqlite"])
def test_notes_saved_while_a_suspect_answers_do_not_conflict(make_client, tmp_path, store):
    def answer(prompt):
        body = {"motive_draft": "Written meanwhile.", "expected_revision": 0, "expected_notes_revision": 0}
        ok(client.put(f"{API}/sessions/{sid}/notes", json=body))
        return json_reply()

    client = make_client(FakeLLMEngine(answer), session_store=store, session_db_path=tmp_path / "s.sqlite3")
    sid = new_session(client)
    ok(talk(client, sid, expected_revision=0))
    notes = ok(client.get(f"{API}/sessions/{sid}/notes"))
    assert notes["motive_draft"] == "Written meanwhile." and notes["notes_revision"] == 1
    assert ok(client.get(f"{API}/sessions/{sid}/history"))["total"] == 2


def test_a_database_from_before_notes_were_stored_still_opens(sqlite_client, tmp_path):
    client = sqlite_client()
    sid = new_session(client)
    ok(talk(client, sid))
    with closing(sqlite3.connect(tmp_path / "sessions.sqlite3")) as raw, raw:
        raw.execute("UPDATE game_sessions SET record = json_remove(record, '$.session.notes')")
        assert '"notes"' not in raw.execute("SELECT record FROM game_sessions").fetchone()[0]

    client = sqlite_client()
    notes = f"{API}/sessions/{sid}/notes"
    assert ok(client.get(notes))["notes_revision"] == 0
    assert ok(client.put(notes, json={"motive_draft": "Now kept.", "expected_notes_revision": 0}))["notes_revision"] == 1
    assert ok(sqlite_client().get(notes))["motive_draft"] == "Now kept."


def test_deleting_a_game_leaves_no_notes_in_the_file(sqlite_client, tmp_path):
    client = sqlite_client()
    sid = new_session(client)
    ok(client.put(f"{API}/sessions/{sid}/notes", json={"motive_draft": "Secret."}))
    ok(client.delete(f"{API}/sessions/{sid}"))
    with closing(sqlite3.connect(tmp_path / "sessions.sqlite3")) as raw:
        assert raw.execute("SELECT name FROM sqlite_master WHERE type = 'table'").fetchall() == [("game_sessions",)]
        assert raw.execute("SELECT count(*) FROM game_sessions").fetchone() == (0,)


def test_a_deleted_game_stays_deleted_after_a_restart(sqlite_client):
    client = sqlite_client()
    sid = new_session(client)
    ok(client.delete(f"{API}/sessions/{sid}"))
    err(sqlite_client().get(f"{API}/sessions/{sid}"), 404, "SESSION_NOT_FOUND")


def test_an_unreadable_record_is_a_server_error(sqlite_client, tmp_path):
    client = sqlite_client()
    sid = new_session(client)
    with closing(sqlite3.connect(tmp_path / "sessions.sqlite3")) as raw, raw:
        raw.execute("UPDATE game_sessions SET record = '{}'")
    err(client.get(f"{API}/sessions/{sid}"), 500, "SESSION_STATE_INVALID")


# ------------------------------------------------------------------ all-or-nothing saves
def turn_with_a_one_time_reaction(client, sid):
    return talk(client, sid, "suspect_002", presented_clue_ids=["clue_015"])


def test_a_dialogue_turn_is_saved_in_one_write(client, monkeypatch):
    sid = new_session(client)
    runtime = runtime_of(client)
    set_stage(runtime, sid, "stage_4")
    before = runtime.repository.get(sid)
    saves = []
    save = runtime.repository.save
    monkeypatch.setattr(
        runtime.repository, "save", lambda session, revision: (saves.append(session), save(session, revision))
    )

    ok(turn_with_a_one_time_reaction(client, sid))
    after = runtime.repository.get(sid)
    assert saves == [after]
    assert after.revision == before.revision + 3  # reactions, player line, NPC line: as before
    assert len(after.dialogue_history) == 2
    assert any(m.startswith("reaction:") for m in after.state.completed_objective_ids)


def test_a_failed_save_leaves_the_game_untouched(client, monkeypatch):
    sid = new_session(client)
    runtime = runtime_of(client)
    set_stage(runtime, sid, "stage_4")
    before = runtime.repository.get(sid)

    def broken(session, revision):
        raise ExternalServiceError("disk full", code="SESSION_STORE_UNAVAILABLE")

    with monkeypatch.context() as patch:
        patch.setattr(runtime.repository, "save", broken)
        err(turn_with_a_one_time_reaction(client, sid), 503, "SERVICE_UNAVAILABLE")
    assert runtime.repository.get(sid) == before
    ok(turn_with_a_one_time_reaction(client, sid))  # the one-time reaction was not used up


def test_state_changes_keep_session_fields_the_manager_does_not_know(client):
    @dataclass(frozen=True, slots=True)
    class ExtendedSession(GameSession):
        added_later: str = ""

    sid = new_session(client)
    runtime = runtime_of(client)
    state = runtime.manager.get_game_state(sid)
    runtime.repository.save(ExtendedSession(state, added_later="kept"), state.revision)
    ok(discover(client, sid, "clue_001"))
    ok(talk(client, sid))
    assert runtime.repository.get(sid).added_later == "kept"
