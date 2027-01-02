"""Durable session store: one SQLite file, one row per game session."""

from __future__ import annotations

import sqlite3
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from shared.contracts.errors import ContractValidationError, ExternalServiceError

from .session_codec import dump_session, load_session
from .state_repository import GameSession, revision_conflict, session_exists, session_not_found

__all__ = ["SqliteGameStateRepository"]

#: Version of the table layout (``PRAGMA user_version``). The JSON inside has its own version.
_LAYOUT_VERSION = 1
_CREATE_TABLE = """
CREATE TABLE IF NOT EXISTS game_sessions (
    case_id  TEXT    NOT NULL,
    game_id  TEXT    NOT NULL,
    revision INTEGER NOT NULL,
    record   TEXT    NOT NULL,
    PRIMARY KEY (case_id, game_id)
)
"""


class SqliteGameStateRepository:
    """The sessions of one case. Several cases may share a file; each sees only its own rows.

    FastAPI calls this from many threads: one connection is shared behind a lock. Each write is
    one transaction that checks the revision in the UPDATE itself, so a stale write loses even
    against another connection, and a crash leaves either the old or the new session.
    """

    def __init__(self, path: Path | str, case_id: str) -> None:
        self._case_id = case_id
        self._lock = threading.Lock()
        path = Path(path)
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            # isolation_level=None: transactions are opened explicitly in _transaction().
            self._db = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
        except (OSError, sqlite3.Error) as exc:
            raise _unavailable(exc) from exc
        try:
            self._prepare()
        except BaseException:
            self._db.close()
            raise

    def _prepare(self) -> None:
        with self._connection() as db:
            db.execute("PRAGMA journal_mode = WAL")
            db.execute("PRAGMA synchronous = FULL")  # a finished save survives a power cut too
        with self._transaction() as db:
            layout = db.execute("PRAGMA user_version").fetchone()[0]
            if layout > _LAYOUT_VERSION:
                raise _unavailable(f"database layout {layout} is newer than this backend")
            db.execute(_CREATE_TABLE)
            db.execute(f"PRAGMA user_version = {_LAYOUT_VERSION}")

    # ---------------------------------------------------------------- GameStateRepository
    def create(self, session: GameSession) -> None:
        self._require_own_case(session)
        record = dump_session(session)
        with self._transaction() as db:
            if self._stored_revision(db, session.game_id) is not None:
                raise session_exists(session.game_id)
            db.execute(
                "INSERT INTO game_sessions (case_id, game_id, revision, record) VALUES (?, ?, ?, ?)",
                (self._case_id, session.game_id, session.revision, record),
            )

    def get(self, game_id: str) -> GameSession:
        with self._connection() as db:
            row = db.execute(
                "SELECT record FROM game_sessions WHERE case_id = ? AND game_id = ?",
                (self._case_id, game_id),
            ).fetchone()
        if row is None:
            raise session_not_found(game_id)
        return load_session(row[0])

    def save(self, session: GameSession, expected_revision: int) -> None:
        self._require_own_case(session)
        record = dump_session(session)
        with self._transaction() as db:
            updated = db.execute(
                "UPDATE game_sessions SET revision = ?, record = ?"
                " WHERE case_id = ? AND game_id = ? AND revision = ?",
                (session.revision, record, self._case_id, session.game_id, expected_revision),
            ).rowcount
            if not updated:
                stored = self._stored_revision(db, session.game_id)
                if stored is None:
                    raise session_not_found(session.game_id)
                raise revision_conflict(expected_revision, stored)

    def delete(self, game_id: str) -> None:
        with self._transaction() as db:
            deleted = db.execute(
                "DELETE FROM game_sessions WHERE case_id = ? AND game_id = ?", (self._case_id, game_id)
            ).rowcount
            if not deleted:
                raise session_not_found(game_id)

    def describe(self) -> str:
        with self._connection() as db:
            db.execute("SELECT 1 FROM game_sessions LIMIT 1").fetchone()
        return "sqlite (sessions and their notes survive a backend restart)"

    def close(self) -> None:
        with self._lock:
            self._db.close()

    # ---------------------------------------------------------------- helpers
    @contextmanager
    def _connection(self) -> Iterator[sqlite3.Connection]:
        """The connection, for this thread only, with SQLite errors translated."""
        with self._lock:
            try:
                yield self._db
            except sqlite3.Error as exc:
                raise _unavailable(exc) from exc

    @contextmanager
    def _transaction(self) -> Iterator[sqlite3.Connection]:
        with self._connection() as db:
            db.execute("BEGIN IMMEDIATE")  # takes the write lock before the first read
            try:
                yield db
                db.execute("COMMIT")
            except BaseException:
                if db.in_transaction:
                    db.execute("ROLLBACK")
                raise

    def _stored_revision(self, db: sqlite3.Connection, game_id: str) -> int | None:
        row = db.execute(
            "SELECT revision FROM game_sessions WHERE case_id = ? AND game_id = ?",
            (self._case_id, game_id),
        ).fetchone()
        return None if row is None else row[0]

    def _require_own_case(self, session: GameSession) -> None:
        if session.state.case_id != self._case_id:
            raise ContractValidationError(
                "Session belongs to a different case.",
                details=(f"session={session.state.case_id!r}, store={self._case_id!r}",),
                code="GAME_STATE_CASE_MISMATCH",
            )


def _unavailable(reason: object) -> ExternalServiceError:
    return ExternalServiceError(
        "The session database cannot be used.",
        details=(str(reason) or type(reason).__name__,),
        code="SESSION_STORE_UNAVAILABLE",
    )
