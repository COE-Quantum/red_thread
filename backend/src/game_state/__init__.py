"""Game state: validated session transitions and their in-memory storage."""

from .state_manager import RECENT_TURNS, GameStateManager, StateChange
from .state_repository import GameSession, InMemoryGameStateRepository

__all__ = [
    "GameStateManager",
    "StateChange",
    "GameSession",
    "InMemoryGameStateRepository",
    "RECENT_TURNS",
]
