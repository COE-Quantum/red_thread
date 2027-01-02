"""The session store contract, run against every implementation, plus what only SQLite promises."""

from __future__ import annotations

import sqlite3
import subprocess
import sys
import threading
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path

import pytest

from shared.contracts.accusation import (
    AccusationVerdict,
    ResolutionDebrief,
    ResolutionFact,
    ResolutionTimelineEntry,
)
from shared.contracts.board import BoardCard, BoardConnection, SessionBoard
from shared.contracts.dialogue import DialogueMessage
from shared.contracts.errors import (
    ContractValidationError,
    ExternalServiceError,
    ResourceNotFoundError,
    StateConflictError,
)
from shared.contracts.game_state import GameState
from shared.contracts.notes import Annotation, SessionNotes, SuspectHypothesis
from src.game_state import GameSession, InMemoryGameStateRepository, SqliteGameStateRepository

BACKEND = Path(__file__).resolve().parents[2]


def full_session(game_id: str = "game-1", case_id: str = "case_001", revision: int = 0) -> GameSession:
    """A session with every field filled in."""
    return GameSession(
        state=GameState(
            game_id=game_id,
            case_id=case_id,
            discovered_clue_ids=("clue_001", "clue_004"),
            interviewed_suspect_ids=("suspect_001",),
            completed_objective_ids=("stage:stage_2",),
            dialogue_session_ids=("dlg_suspect_001",),
            status="failed",
            revision=revision,
        ),
        dialogue_history=(
            DialogueMessage(
                "msg_1", "dlg_suspect_001", case_id, "player", None, "Où étiez-vous? 🕵", 1,
                datetime(2026, 1, 2, 3, 4, 5, 678901, tzinfo=timezone.utc),
            ),
            DialogueMessage(
                "msg_2", "dlg_suspect_001", case_id, "suspect", "suspect_001", "At home.\n'Alone'", 2,
                datetime(2026, 1, 2, 3, 4, 9, tzinfo=timezone.utc),
            ),
        ),
        resolution=ResolutionDebrief(
            case_id=case_id,
            verdict=AccusationVerdict.INCOMPLETE_CASE,
            score=40,
            max_score=100,
            culprit_correct=True,
            motive_correct=False,
            submitted_essential_clue_ids=("clue_001",),
            missing_essential_clue_ids=("clue_014",),
            explanation="Not enough.",
            timeline=(
                ResolutionTimelineEntry("ev_1", "21:00", "confirmed", "It happened.", ("suspect_001",), ("fact_001",)),
            ),
            revealed_facts=(ResolutionFact("fact_001", "The door was open."),),
        ),
        accusation_attempts=3,
        notes=SessionNotes(
            notes_revision=4,
            updated_at=datetime(2026, 1, 2, 3, 5, tzinfo=timezone.utc),
            suspect_hypotheses=(SuspectHypothesis("suspect_001", "unsure", f"Seen in {case_id}."),),
            motive_draft="Argent?",
            annotations=(Annotation("Odd.", "clue_001"), Annotation("Check the CCTV.")),
        ),
        board=SessionBoard(
            board_revision=2,
            updated_at=datetime(2026, 1, 2, 3, 6, tzinfo=timezone.utc),
            cards=(BoardCard("clue_001", 10, -20.5), BoardCard("clue_004", 300.0, 0)),
            connections=(BoardConnection("clue_001", "clue_004", "contradicts"),),
        ),
    )


def at_revision(session: GameSession, revision: int) -> GameSession:
    return replace(session, state=replace(session.state, revision=revision))


def edit_database(path: Path, statement: str) -> None:
    with closing(sqlite3.connect(path)) as raw, raw:
        raw.execute(statement)


@pytest.fixture
def db_path(tmp_path) -> Path:
    return tmp_path / "nested" / "sessions.sqlite3"


@pytest.fixture(params=["memory", "sqlite"])
def repository(request, db_path):
    store = (
        InMemoryGameStateRepository()
        if request.param == "memory"
        else SqliteGameStateRepository(db_path, "case_001")
    )
    yield store
    store.close()


# ------------------------------------------------------------------ shared contract
def test_create_then_get_returns_the_whole_session(repository):
    session = full_session()
    repository.create(session)
    assert repository.get("game-1") == session


def test_duplicate_id_is_refused_and_keeps_the_first(repository):
    repository.create(full_session())
    with pytest.raises(StateConflictError) as error:
        repository.create(at_revision(full_session(), 9))
    assert error.value.code == "GAME_SESSION_EXISTS" and error.value.details == ("game-1",)
    assert repository.get("game-1").revision == 0


def test_unknown_id_is_not_found_for_every_operation(repository):
    for call in (
        lambda: repository.get("missing"),
        lambda: repository.delete("missing"),
        lambda: repository.save(full_session("missing"), 0),
    ):
        with pytest.raises(ResourceNotFoundError) as error:
            call()
        assert error.value.code == "GAME_SESSION_NOT_FOUND"


def test_save_replaces_the_session(repository):
    repository.create(full_session())
    updated = replace(at_revision(full_session(), 1), accusation_attempts=1, resolution=None)
    repository.save(updated, 0)
    assert repository.get("game-1") == updated


def test_stale_save_is_refused_and_changes_nothing(repository):
    repository.create(full_session())
    repository.save(at_revision(full_session(), 1), 0)
    with pytest.raises(StateConflictError) as error:
        repository.save(at_revision(full_session(), 2), 0)
    assert error.value.code == "REVISION_CONFLICT"
    assert error.value.details == ("expected revision 0, stored revision 1",)
    assert repository.get("game-1").revision == 1


def test_delete_removes_only_that_session(repository):
    repository.create(full_session("game-1"))
    repository.create(full_session("game-2"))
    repository.delete("game-1")
    with pytest.raises(ResourceNotFoundError):
        repository.get("game-1")
    assert repository.get("game-2") == full_session("game-2")


@pytest.mark.parametrize("kind", ["memory", "sqlite"])
def test_the_same_id_in_two_cases_keeps_separate_notes(kind, db_path):
    def store(case_id):
        return InMemoryGameStateRepository() if kind == "memory" else SqliteGameStateRepository(db_path, case_id)

    with closing(store("case_001")) as one, closing(store("case_002")) as two:
        one.create(full_session("same-id", "case_001"))
        two.create(full_session("same-id", "case_002"))
        two.save(replace(two.get("same-id"), notes=SessionNotes(9, motive_draft="Case two")), 0)
        assert one.get("same-id").notes == full_session("same-id", "case_001").notes
        two.delete("same-id")
        assert one.get("same-id").notes.notes_revision == 4


def test_only_one_of_many_concurrent_saves_wins(repository):
    repository.create(full_session())
    threads = 8
    barrier = threading.Barrier(threads)

    def save(attempt: int) -> str:
        candidate = replace(at_revision(full_session(), 1), accusation_attempts=attempt)
        barrier.wait()
        try:
            repository.save(candidate, 0)
        except StateConflictError as exc:
            return exc.code
        return f"saved {attempt}"

    with ThreadPoolExecutor(threads) as pool:
        results = list(pool.map(save, range(threads)))
    winners = [r for r in results if r.startswith("saved")]
    assert len(winners) == 1 and results.count("REVISION_CONFLICT") == threads - 1
    assert winners == [f"saved {repository.get('game-1').accusation_attempts}"]


# ------------------------------------------------------------------ SQLite only
def test_sessions_survive_closing_and_reopening(db_path):
    with closing(SqliteGameStateRepository(db_path, "case_001")) as first:
        first.create(full_session())
    with closing(SqliteGameStateRepository(db_path, "case_001")) as second:
        assert second.get("game-1") == full_session()


def test_sessions_survive_a_killed_process(db_path):
    script = (
        "import os, sys\n"
        "from shared.contracts.game_state import GameState\n"
        "from src.game_state import GameSession, SqliteGameStateRepository\n"
        "store = SqliteGameStateRepository(sys.argv[1], 'case_001')\n"
        "store.create(GameSession(GameState('game-1', 'case_001')))\n"
        "store.save(GameSession(GameState('game-1', 'case_001', revision=1)), 0)\n"
        "os._exit(7)\n"  # no close, no clean-up
    )
    result = subprocess.run([sys.executable, "-c", script, str(db_path)], cwd=BACKEND, timeout=60)
    assert result.returncode == 7
    with closing(SqliteGameStateRepository(db_path, "case_001")) as store:
        assert store.get("game-1").revision == 1


def test_cases_sharing_one_file_stay_separate(db_path):
    with (
        closing(SqliteGameStateRepository(db_path, "case_001")) as one,
        closing(SqliteGameStateRepository(db_path, "case_002")) as two,
    ):
        one.create(full_session("same-id", "case_001"))
        with pytest.raises(ResourceNotFoundError):
            two.get("same-id")
        two.create(full_session("same-id", "case_002", revision=5))
        two.delete("same-id")
        assert one.get("same-id") == full_session("same-id", "case_001")


def test_a_session_of_another_case_is_refused(db_path):
    with closing(SqliteGameStateRepository(db_path, "case_001")) as store:
        with pytest.raises(ContractValidationError) as error:
            store.create(full_session(case_id="case_002"))
        assert error.value.code == "GAME_STATE_CASE_MISMATCH"


def test_two_connections_cannot_both_save_the_same_revision(db_path):
    """The revision check is in the database, not only in this process's lock."""
    barrier = threading.Barrier(2)

    def save(store) -> str:
        barrier.wait()
        try:
            store.save(at_revision(full_session(), 1), 0)
        except StateConflictError as exc:
            return exc.code
        return "saved"

    with (
        closing(SqliteGameStateRepository(db_path, "case_001")) as one,
        closing(SqliteGameStateRepository(db_path, "case_001")) as two,
        ThreadPoolExecutor(2) as pool,
    ):
        one.create(full_session())
        assert sorted(pool.map(save, (one, two))) == ["REVISION_CONFLICT", "saved"]


def test_a_damaged_record_is_reported_not_returned(db_path):
    with closing(SqliteGameStateRepository(db_path, "case_001")) as store:
        store.create(full_session())
        edit_database(db_path, "UPDATE game_sessions SET record = '{not json'")
        with pytest.raises(ContractValidationError) as error:
            store.get("game-1")
        assert error.value.code == "GAME_SESSION_UNREADABLE"


def test_database_problems_become_one_domain_error(tmp_path):
    not_a_database = tmp_path / "notes.txt"
    not_a_database.write_text("plain text, definitely not a database file" * 50, encoding="utf-8")
    with pytest.raises(ExternalServiceError) as error:
        SqliteGameStateRepository(not_a_database, "case_001")
    assert error.value.code == "SESSION_STORE_UNAVAILABLE"

    store = SqliteGameStateRepository(tmp_path / "ok.sqlite3", "case_001")
    store.close()
    for call in (lambda: store.get("game-1"), lambda: store.create(full_session()), store.describe):
        with pytest.raises(ExternalServiceError) as error:
            call()
        assert error.value.code == "SESSION_STORE_UNAVAILABLE"


def test_a_database_from_a_newer_version_is_refused(db_path):
    SqliteGameStateRepository(db_path, "case_001").close()
    edit_database(db_path, "PRAGMA user_version = 99")
    with pytest.raises(ExternalServiceError) as error:
        SqliteGameStateRepository(db_path, "case_001")
    assert error.value.code == "SESSION_STORE_UNAVAILABLE"
