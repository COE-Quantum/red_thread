"""Deduction board endpoints: where the player put the clue cards and how they are connected (RT-019-10).

    GET /sessions/{id}/board   read the board of this session, with groups for filtering its cards
    PUT /sessions/{id}/board   replace the board (send the whole thing every time)

Handlers only validate input, call one ``BoardService`` method and wrap the result.
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter
from pydantic import BaseModel, ConfigDict, Field, StrictInt, field_validator, model_validator

from shared.contracts.board import ConnectionType

from ..dependencies import BoardSvc, RequestId
from ..envelope import success
from ._common import ERROR_RESPONSES, SessionIdPath

router = APIRouter(tags=["Deduction board"], responses=ERROR_RESPONSES)

# Together these keep the largest board inside the default request size limit (16 KB).
MAX_CARDS = 80
MAX_CONNECTIONS = 120

ClueId = Annotated[str, Field(min_length=1, max_length=128)]
Coordinate = Annotated[float, Field(strict=True, ge=-20_000, le=20_000, allow_inf_nan=False)]


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)  # unknown fields are rejected


class Card(_Strict):
    """The position of one discovered clue's card."""

    clue_id: ClueId
    x: Coordinate
    y: Coordinate


class Connection(_Strict):
    """A line between two cards. The direction matters for `supports`: `from` supports `to`."""

    from_clue_id: ClueId = Field(alias="from")
    to_clue_id: ClueId = Field(alias="to")
    type: ConnectionType

    @model_validator(mode="after")
    def _two_cards(self) -> Connection:
        if self.from_clue_id == self.to_clue_id:
            raise ValueError("a connection needs two different clues")
        return self


class BoardBody(_Strict):
    expected_revision: StrictInt | None = Field(
        default=None, ge=0, description="The GAME session revision the client last saw (`revision` from GET)."
    )
    expected_board_revision: StrictInt | None = Field(
        default=None,
        ge=0,
        description="The BOARD revision the client last saw (`board_revision` from GET or PUT). "
        "Stops two clients from overwriting each other.",
    )
    cards: list[Card] = Field(default_factory=list, max_length=MAX_CARDS)
    connections: list[Connection] = Field(default_factory=list, max_length=MAX_CONNECTIONS)

    @field_validator("cards")
    @classmethod
    def _one_card_per_clue(cls, value: list[Card]) -> list[Card]:
        if len({card.clue_id for card in value}) != len(value):
            raise ValueError("only one card per clue")
        return value

    @field_validator("connections")
    @classmethod
    def _no_repeated_connection(cls, value: list[Connection]) -> list[Connection]:
        if len({(frozenset((c.from_clue_id, c.to_clue_id)), c.type) for c in value}) != len(value):
            raise ValueError("two cards can have only one connection of each type")
        return value


@router.get(
    "/sessions/{session_id}/board",
    summary="Read the deduction board of this session",
    description="A session with no saved board returns an empty one (`board_revision` 0). `groups` gives the "
    "stage and the people of every DISCOVERED clue, for filtering. It names only people the player has met "
    "and who are named in the clue's own visible text.",
)
def get_board(session_id: SessionIdPath, request_id: RequestId, boards: BoardSvc):
    return success(request_id, boards.get_board(session_id))


@router.put(
    "/sessions/{session_id}/board",
    summary="Save the deduction board of this session (replaces everything)",
    description="Send `expected_board_revision` to refuse the save if the board was saved elsewhere "
    "(409 BOARD_REVISION_CONFLICT), and/or `expected_revision` to refuse it if the game has moved on "
    "(409 REVISION_CONFLICT). Only discovered clues can be placed or connected (403 CLUE_NOT_DISCOVERED). "
    "Saving the board does not change the game revision.",
)
def save_board(session_id: SessionIdPath, body: BoardBody, request_id: RequestId, boards: BoardSvc):
    saved = boards.save_board(
        session_id,
        body.expected_revision,
        body.expected_board_revision,
        [item.model_dump() for item in body.cards],
        [item.model_dump() for item in body.connections],
    )
    return success(request_id, saved)
