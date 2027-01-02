from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import datetime
from typing import Literal, get_args

from ._validation import require_string

__all__ = ["BoardCard", "BoardConnection", "ConnectionType", "SessionBoard"]

ConnectionType = Literal["supports", "contradicts", "same_source", "related_to"]


@dataclass(frozen=True, slots=True)
class BoardCard:
    """Where the player put the card of one discovered clue."""

    clue_id: str
    x: float
    y: float

    def __post_init__(self) -> None:
        require_string("clue_id", self.clue_id)
        for name in ("x", "y"):
            value = getattr(self, name)
            if type(value) not in (int, float) or not math.isfinite(value):
                raise ValueError(f"'{name}' must be a finite number, got {value!r}.")


@dataclass(frozen=True, slots=True)
class BoardConnection:
    """A typed line the player drew from one card to another."""

    from_clue_id: str
    to_clue_id: str
    type: ConnectionType

    def __post_init__(self) -> None:
        require_string("from_clue_id", self.from_clue_id)
        require_string("to_clue_id", self.to_clue_id)
        if self.from_clue_id == self.to_clue_id:
            raise ValueError("a connection must join two different clues.")
        if self.type not in get_args(ConnectionType):
            raise ValueError(f"unknown connection type: {self.type!r}.")


@dataclass(frozen=True, slots=True)
class SessionBoard:
    """The deduction board of one game. ``board_revision`` 0 means nothing was saved yet."""

    board_revision: int = 0
    updated_at: datetime | None = None
    cards: tuple[BoardCard, ...] = ()
    connections: tuple[BoardConnection, ...] = ()

    def __post_init__(self) -> None:
        if type(self.board_revision) is not int or self.board_revision < 0:
            raise ValueError(f"'board_revision' must be a non-negative integer, got {self.board_revision!r}.")
