from __future__ import annotations

import threading
from dataclasses import dataclass
from typing import Protocol

from shared.contracts.dialogue import DialogueMessage
from shared.contracts.errors import ResourceNotFoundError, StateConflictError
from shared.contracts.game_state import GameState
from shared.contracts.accusation import ResolutionDebrief
from shared.contracts.board import SessionBoard
from shared.contracts.notes import SessionNotes


@dataclass(frozen=True, slots=True)
class GameSession:
    """One player's saved game: GameState, dialogue history, accusations, notes and board (all immutable).

    A new field needs a default and an entry in ``session_codec`` (see its docstring).
    """

    state: GameState
    dialogue_history: tuple[DialogueMessage, ...] = ()
    resolution: ResolutionDebrief | None = None
    accusation_attempts: int = 0
    notes: SessionNotes = SessionNotes()
    board: SessionBoard = SessionBoard()

    @property
    def game_id(self) -> str:
        return self.state.game_id

    @property
    def revision(self) -> int:
        return self.state.revision


class GameStateRepository(Protocol):
    """Where the game sessions of one case are stored.

    Only ``GameStateManager`` writes to it. A session is always stored whole, and every
    operation is atomic and safe to call from several threads.
    """

    def create(self, session: GameSession) -> None:
        """Store a new session. ``StateConflictError`` ``GAME_SESSION_EXISTS`` if the ID is taken."""
        ...

    def get(self, game_id: str) -> GameSession:
        """The stored session. ``ResourceNotFoundError`` ``GAME_SESSION_NOT_FOUND`` if unknown."""
        ...

    def save(self, session: GameSession, expected_revision: int) -> None:
        """Replace the stored session if it is still at ``expected_revision``.

        Otherwise ``StateConflictError`` ``REVISION_CONFLICT`` (or ``GAME_SESSION_NOT_FOUND``)
        and nothing changes, so a stale write can never overwrite a newer state.
        """
        ...

    def delete(self, game_id: str) -> None:
        """Remove the session. ``GAME_SESSION_NOT_FOUND`` if unknown."""
        ...

    def describe(self) -> str:
        """Which store this is, for ``/health/ready``. Raises if it cannot be used right now."""
        ...

    def close(self) -> None:
        """Release files and connections. Calling it again does nothing."""
        ...


def session_exists(game_id: str) -> StateConflictError:
    return StateConflictError(
        "A game session with this ID already exists.", details=(game_id,), code="GAME_SESSION_EXISTS"
    )


def session_not_found(game_id: str) -> ResourceNotFoundError:
    return ResourceNotFoundError(f"Unknown game session: {game_id!r}.", code="GAME_SESSION_NOT_FOUND")


def revision_conflict(expected: int, stored: int) -> StateConflictError:
    return StateConflictError(
        "Game session was modified concurrently.",
        details=(f"expected revision {expected}, stored revision {stored}",),
        code="REVISION_CONFLICT",
    )


class InMemoryGameStateRepository:
    """Session store in a dict. NOT durable: sessions are lost on restart."""

    def __init__(self) -> None:
        self._sessions: dict[str, GameSession] = {}
        self._lock = threading.Lock()  # makes each check and its write one step

    def create(self, session: GameSession) -> None:
        with self._lock:
            if session.game_id in self._sessions:
                raise session_exists(session.game_id)
            self._sessions[session.game_id] = session

    def get(self, game_id: str) -> GameSession:
        try:
            return self._sessions[game_id]
        except KeyError:
            raise session_not_found(game_id) from None

    def save(self, session: GameSession, expected_revision: int) -> None:
        with self._lock:
            stored = self.get(session.game_id)
            if stored.revision != expected_revision:
                raise revision_conflict(expected_revision, stored.revision)
            self._sessions[session.game_id] = session

    def delete(self, game_id: str) -> None:
        with self._lock:
            self.get(game_id)  # raises if the session does not exist
            del self._sessions[game_id]

    def describe(self) -> str:
        return "in-memory (sessions are lost when the backend restarts)"

    def close(self) -> None:
        pass
