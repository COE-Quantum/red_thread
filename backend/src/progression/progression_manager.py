from __future__ import annotations

from dataclasses import dataclass, replace
from pathlib import Path

from shared.contracts.errors import StateConflictError
from shared.contracts.game_state import GameState
from src.case_engine import CaseEngine

from .authorization import AuthorizationService
from .knowledge import load_npc_knowledge
from .progression_rules import (
    ProgressionRules,
    StageRule,
    current_stage,
    load_progression_rules,
    stage_marker,
    unmet_requirements,
)

__all__ = ["ProgressionResult", "ProgressionManager"]


@dataclass(frozen=True, slots=True)
class ProgressionResult:
    """Outcome of a stage evaluation."""

    state: GameState
    newly_unlocked_stage_ids: tuple[str, ...]


class ProgressionManager:
    """Stage evaluation: the only code that advances progression state.

    Also the entry point to the case's ``AuthorizationService`` (``.authorization``).
    """

    __slots__ = ("_authorization",)

    def __init__(self, authorization: AuthorizationService) -> None:
        self._authorization = authorization

    @classmethod
    def from_engine(
        cls, engine: CaseEngine, data_root: Path | str | None = None
    ) -> ProgressionManager:
        """Load the case's progression.json and npc_knowledge.json for ``engine``."""
        rules = load_progression_rules(engine, data_root)
        knowledge = load_npc_knowledge(engine, data_root)
        return cls(AuthorizationService(engine, rules, knowledge))

    @property
    def authorization(self) -> AuthorizationService:
        return self._authorization

    @property
    def rules(self) -> ProgressionRules:
        return self._authorization.rules

    def initial_state(self, game_id: str) -> GameState:
        """A fresh game at the initial stage."""
        return GameState(game_id=game_id, case_id=self._authorization.engine.case_id)

    def get_current_stage(self, state: GameState) -> StageRule:
        self._authorization.validate_state(state)
        return current_stage(state, self.rules)

    def evaluate(self, state: GameState) -> ProgressionResult:
        """Unlock every next stage whose conditions are met, one stage at a time.

        The revision grows by one when (and only when) a stage unlocks. Repeating the
        call on its own output changes nothing.
        """
        self._authorization.validate_state(state)
        if state.status != "active":
            raise StateConflictError(
                "Game is not active.", details=(f"status={state.status}",), code="GAME_NOT_ACTIVE"
            )
        rules = self.rules
        stage = current_stage(state, rules)
        working = state
        unlocked: list[str] = []
        while True:
            candidate = rules.next_stage(stage.stage_id)
            if candidate is None or unmet_requirements(candidate, working):
                break
            working = replace(
                working,
                completed_objective_ids=working.completed_objective_ids
                + (stage_marker(candidate.stage_id),),
            )
            unlocked.append(candidate.stage_id)
            stage = candidate
        if not unlocked:
            return ProgressionResult(state, ())
        return ProgressionResult(replace(working, revision=state.revision + 1), tuple(unlocked))
