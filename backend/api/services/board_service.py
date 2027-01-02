"""Board service: the detective's deduction board for one game session (Sprint 4, RT-019-10).

Like the notes, the board is part of the stored ``GameSession`` but not of ``GameState``: saving it
never changes the game revision. ``board_revision`` is its own counter, +1 on every save.

``groups`` tells the client how to filter and group the cards. It covers discovered clues only, and
may never say more than the player can already see:

    stage    the stage that made the clue available; the player must have reached it to find the clue
    people   suspects the player has met AND who are named in the clue's title, description or source.
             ``Clue.source_entity_id`` and the clue's facts are not used: they can give away who is
             behind an anonymous clue.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import asdict
from datetime import datetime, timezone

from shared.contracts.board import BoardCard, BoardConnection, SessionBoard
from shared.contracts.clue import Clue
from shared.contracts.game_state import GameState
from src.case_engine import CaseEngine

from ..errors import ApiError, revision_conflict
from ..presenters import present_stages
from .guards import SessionGuards
from .runtime import CaseRuntime, RuntimeRegistry

# Words in a suspect's display name that are not a name ("Dr. Nisha Verma").
_TITLES = frozenset({"dr", "mr", "mrs", "ms", "prof", "professor", "chief", "inspector", "detective", "officer"})


def _is_named(name: str, text: str) -> bool:
    """Whether ``text`` names this person by first name or surname.

    A surname that follows somebody else's first name ("Rishabh Malhotra") is not this person.
    """
    words = [w for w in name.split() if w.rstrip(".").lower() not in _TITLES]
    first, *others = words
    if re.search(rf"(?<!\w){re.escape(first)}(?!\w)", text):
        return True
    for surname in others:
        for match in re.finditer(rf"(?:(\w+\.?) )?(?<!\w){re.escape(surname)}(?!\w)", text):
            before = match.group(1) or ""
            is_title_or_initial = before.endswith(".") or before.lower() in _TITLES
            if not before[:1].isupper() or is_title_or_initial:
                return True
    return False


def named_suspect_ids(engine: CaseEngine, clue: Clue, suspect_ids: Iterable[str]) -> tuple[str, ...]:
    """Which of ``suspect_ids`` are named in the clue's visible text."""
    text = "\n".join((clue.title, clue.description, clue.source))
    return tuple(s for s in suspect_ids if _is_named(engine.get_suspect(s).name, text))


class BoardService:
    def __init__(self, registry: RuntimeRegistry, guards: SessionGuards) -> None:
        self._registry = registry
        self._guards = guards  # the same lock the game uses, so a check and its save cannot be split up

    @staticmethod
    def _groups(runtime: CaseRuntime, state: GameState) -> dict:
        engine, rules = runtime.engine, runtime.progression.rules
        met = runtime.authorization.met_suspect_ids(state)
        clues = [
            {
                "clue_id": clue_id,
                "stage_id": rules.clue_gate_stage_id(clue_id) or rules.initial_stage.stage_id,
                "suspect_ids": list(named_suspect_ids(engine, engine.get_clue(clue_id), met)),
            }
            for clue_id in state.discovered_clue_ids
        ]
        used = {clue["stage_id"] for clue in clues}
        stages = present_stages(runtime, (s.stage_id for s in rules.stages if s.stage_id in used))
        return {
            "stages": [stage.model_dump(include={"stage_id", "title", "index"}) for stage in stages],
            "suspects": [{"suspect_id": s, "name": engine.get_suspect(s).name} for s in met],
            "clues": clues,
        }

    def _present(self, runtime: CaseRuntime, state: GameState, board: SessionBoard) -> dict:
        return {
            "session_id": state.game_id,
            "revision": state.revision,
            "board_revision": board.board_revision,
            "updated_at": board.updated_at.isoformat() if board.updated_at else None,
            "cards": [asdict(card) for card in board.cards],
            "connections": [
                {"from": c.from_clue_id, "to": c.to_clue_id, "type": c.type} for c in board.connections
            ],
            "groups": self._groups(runtime, state),
        }

    def get_board(self, session_id: str) -> dict:
        with self._guards.commit():
            runtime, state = self._registry.find_session(session_id)  # 404 SESSION_NOT_FOUND
            return self._present(runtime, state, runtime.manager.get_board(session_id))

    def save_board(
        self,
        session_id: str,
        expected_revision: int | None,
        expected_board_revision: int | None,
        cards: list[dict],
        connections: list[dict],
    ) -> dict:
        """Replace the whole board of the session."""
        with self._guards.commit():  # check and save happen together: nobody can slip in between
            runtime, state = self._registry.find_session(session_id)
            board_revision = runtime.manager.get_board(session_id).board_revision

            if expected_revision is not None and expected_revision != state.revision:
                raise revision_conflict(expected_revision, state.revision)
            if expected_board_revision is not None and expected_board_revision != board_revision:
                raise revision_conflict(
                    expected_board_revision,
                    board_revision,
                    code="BOARD_REVISION_CONFLICT",
                    message="The board was saved by another request. Reload the board and try again",
                )

            # Same answer whether or not the clue exists, so the board cannot be used to probe IDs.
            used = {card["clue_id"] for card in cards}
            used |= {link[end] for link in connections for end in ("from_clue_id", "to_clue_id")}
            if used - set(state.discovered_clue_ids):
                raise ApiError(403, "CLUE_NOT_DISCOVERED", "Only clues you have discovered can be on the board")

            saved = SessionBoard(
                board_revision=board_revision + 1,
                updated_at=datetime.now(timezone.utc),
                cards=tuple(BoardCard(**card) for card in cards),
                connections=tuple(BoardConnection(**link) for link in connections),
            )
            runtime.manager.save_board(session_id, saved)
            return self._present(runtime, state, saved)
