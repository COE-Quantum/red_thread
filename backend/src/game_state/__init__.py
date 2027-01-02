"""Game state: validated session transitions and their storage (in memory or SQLite)."""

from .sqlite_repository import SqliteGameStateRepository
from .state_manager import RECENT_TURNS, GameStateManager, StateChange
from .state_repository import GameSession, GameStateRepository, InMemoryGameStateRepository

__all__ = [
    "GameStateManager",
    "StateChange",
    "GameSession",
    "GameStateRepository",
    "InMemoryGameStateRepository",
    "SqliteGameStateRepository",
    "RECENT_TURNS",
]
