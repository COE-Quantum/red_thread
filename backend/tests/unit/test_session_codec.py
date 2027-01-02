"""The saved-session JSON format: stable, versioned, and strict about what it does not know."""

from __future__ import annotations

import json
from dataclasses import dataclass, replace

import pytest

from shared.contracts.errors import ContractValidationError
from shared.contracts.game_state import GameState
from shared.contracts.notes import SessionNotes
from src.game_state import GameSession, session_codec
from src.game_state.session_codec import PLAIN, STRINGS, dump_session, load_session, record

# A record exactly as version 1 writes it. If this test breaks, saved games break too: keep the
# old text loadable (give the new field a default, or add an upgrade) instead of editing it.
V1_RECORD = """
{"record_version": 1, "session": {
  "state": {"game_id": "g", "case_id": "case_001", "discovered_clue_ids": ["clue_001"],
            "interviewed_suspect_ids": [], "completed_objective_ids": ["stage:stage_2"],
            "dialogue_session_ids": ["dlg_suspect_001"], "current_suspect_id": null,
            "status": "active", "revision": 4, "schema_version": "1.0"},
  "dialogue_history": [
    {"message_id": "m1", "session_id": "dlg_suspect_001", "case_id": "case_001",
     "speaker_type": "player", "speaker_id": null, "content": "Hello", "sequence_number": 1,
     "created_at": "2026-01-02T03:04:05.000006+00:00", "schema_version": "1.0"}],
  "resolution": {"case_id": "case_001", "verdict": "incomplete_case", "score": 10, "max_score": 100,
    "culprit_correct": true, "motive_correct": false, "submitted_essential_clue_ids": [],
    "missing_essential_clue_ids": ["clue_002"], "explanation": "No.",
    "timeline": [{"timeline_event_id": "e", "timestamp": "21:00", "certainty": "confirmed",
                  "event_description": "d", "involved_entity_ids": [], "related_fact_ids": ["fact_001"]}],
    "revealed_facts": [{"fact_id": "fact_001", "statement": "s"}], "schema_version": "1.0"},
  "accusation_attempts": 2,
  "notes": {"notes_revision": 3, "updated_at": "2026-01-02T03:05:00+00:00",
    "suspect_hypotheses": [{"suspect_id": "suspect_002", "stance": "unsure", "reasoning": ""}],
    "motive_draft": "Money", "annotations": [{"text": "Odd", "clue_id": "clue_001"}]}}}
"""


def edited(change) -> str:
    data = json.loads(V1_RECORD)
    change(data)
    return json.dumps(data)


# Fields added to version 1 later: an older record gets the default, and the next save writes it.
ADDED_SINCE = {"board": {"board_revision": 0, "updated_at": None, "cards": [], "connections": []}}


def test_version_1_records_load_and_are_written_back_unchanged():
    session = load_session(V1_RECORD)
    assert session.revision == 4 and session.accusation_attempts == 2
    assert session.dialogue_history[0].created_at.microsecond == 6
    assert json.loads(dump_session(session)) == json.loads(edited(lambda d: d["session"].update(ADDED_SINCE)))


BOARD = {
    "board_revision": 2, "updated_at": "2026-01-02T03:06:00+00:00",
    "cards": [{"clue_id": "clue_001", "x": 10, "y": -20.5}],
    "connections": [{"from_clue_id": "clue_001", "to_clue_id": "clue_002", "type": "supports"}],
}


def with_board(**changes) -> str:
    return edited(lambda d: d["session"].update(board={**BOARD, **changes}))


def test_a_saved_board_is_written_back_unchanged():
    assert json.loads(dump_session(load_session(with_board()))) == json.loads(with_board())


def test_a_field_missing_from_an_old_record_gets_its_default():
    old = edited(lambda d: (d["session"].pop("notes"), d["session"]["state"].pop("status")))
    session = load_session(old)
    assert session.notes == SessionNotes() and session.state.status == "active"


def test_text_that_is_not_valid_unicode_survives():
    session = load_session(V1_RECORD)
    message = replace(session.dialogue_history[0], content="broken \ud800 surrogate")
    odd = replace(session, dialogue_history=(message,))
    dump_session(odd).encode("utf-8")  # storable
    assert load_session(dump_session(odd)) == odd


@pytest.mark.parametrize(
    "text",
    [
        "{not json",
        "[]",
        edited(lambda d: d.update(record_version=99)),
        edited(lambda d: d.pop("record_version")),
        edited(lambda d: d["session"].update(from_the_future=1)),
        edited(lambda d: d["session"].pop("state")),
        edited(lambda d: d["session"].update(accusation_attempts="2")),
        edited(lambda d: d["session"]["state"].update(discovered_clue_ids="clue_001")),
        edited(lambda d: d["session"]["state"].update(status="paused")),
        edited(lambda d: d["session"]["dialogue_history"][0].update(created_at="yesterday")),
        edited(lambda d: d["session"]["resolution"].update(verdict="maybe")),
        edited(lambda d: d["session"]["notes"].update(notes_revision=-1)),
        edited(lambda d: d["session"]["notes"].update(motive_draft=None)),
        edited(lambda d: d["session"]["notes"]["annotations"][0].update(text="")),
        with_board(board_revision=-1),
        with_board(cards=[{"clue_id": "clue_001", "x": "10", "y": 0}]),
        with_board(cards=[{"clue_id": "clue_001", "x": float("inf"), "y": 0}]),
        with_board(connections=[{"from_clue_id": "a", "to_clue_id": "a", "type": "supports"}]),
        with_board(connections=[{"from_clue_id": "a", "to_clue_id": "b", "type": "proves"}]),
    ],
)
def test_records_that_cannot_be_trusted_are_refused(text):
    with pytest.raises(ContractValidationError) as error:
        load_session(text)
    assert error.value.code == "GAME_SESSION_UNREADABLE"


def test_older_versions_are_upgraded_step_by_step(monkeypatch):
    def rename(session: dict) -> dict:
        session["accusation_attempts"] = session.pop("tries")
        return session

    monkeypatch.setattr(session_codec, "RECORD_VERSION", 2)
    monkeypatch.setattr(session_codec, "UPGRADES", {1: rename})
    old = edited(lambda d: d["session"].update(tries=d["session"].pop("accusation_attempts")))
    assert load_session(old).accusation_attempts == 2


def test_forgetting_to_describe_a_new_field_fails_at_import_time():
    @dataclass(frozen=True)
    class Suspicion:
        suspect_id: str
        notes: tuple[str, ...] = ()

    with pytest.raises(TypeError, match="notes"):
        record(Suspicion, suspect_id=PLAIN)
    codec = record(Suspicion, suspect_id=PLAIN, notes=STRINGS)
    assert codec.load(codec.dump(Suspicion("s", ("a",)))) == Suspicion("s", ("a",))
    assert codec.load({"suspect_id": "s"}) == Suspicion("s")


def test_a_minimal_session_round_trips():
    session = GameSession(GameState("g", "case_001"))
    assert load_session(dump_session(session)) == session
