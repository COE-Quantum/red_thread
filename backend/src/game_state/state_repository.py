from __future__ import annotations

from dataclasses import dataclass

from shared.contracts.dialogue import DialogueMessage
from shared.contracts.errors import ResourceNotFoundError, StateConflictError
from shared.contracts.game_state import GameState
from shared.contracts.accusation import ResolutionDebrief


@dataclass(frozen=True, slots=True)
class GameSession:
    """One player's saved game: the GameState plus the full dialogue history (all immutable)."""

    state: GameState
    dialogue_history: tuple[DialogueMessage, ...] = ()
    resolution: ResolutionDebrief | None = None
    accusation_attempts: int = 0

    @property
    def game_id(self) -> str:
        return self.state.game_id

    @property
    def revision(self) -> int:
        return self.state.revision


class InMemoryGameStateRepository:
    """Session store in a dict. NOT durable: sessions are lost on restart.

    Only ``GameStateManager`` writes to it, under its own lock. ``save`` still checks the
    revision (optimistic concurrency) so a stale write can never overwrite a newer state.
    """

    def __init__(self) -> None:
        self._sessions: dict[str, GameSession] = {}

    def create(self, session: GameSession) -> None:
        if session.game_id in self._sessions:
            raise StateConflictError(
                "A game session with this ID already exists.",
                details=(session.game_id,),
                code="GAME_SESSION_EXISTS",
            )
        self._sessions[session.game_id] = session

    def get(self, game_id: str) -> GameSession:
        try:
            return self._sessions[game_id]
        except KeyError:
            raise ResourceNotFoundError(
                f"Unknown game session: {game_id!r}.", code="GAME_SESSION_NOT_FOUND"
            ) from None

    def save(self, session: GameSession, expected_revision: int) -> None:
        stored = self.get(session.game_id)
        if stored.revision != expected_revision:
            raise StateConflictError(
                "Game session was modified concurrently.",
                details=(f"expected revision {expected_revision}, stored revision {stored.revision}",),
                code="REVISION_CONFLICT",
            )
        self._sessions[session.game_id] = session

    def delete(self, game_id: str) -> None:
        self.get(game_id)  # raises if the session does not exist
        del self._sessions[game_id]
