from __future__ import annotations

from dataclasses import dataclass

from ._validation import require_id_tuple, require_optional_string, require_string

__all__ = ["GameState"]

_VALID_STATUSES: frozenset[str] = frozenset({"active", "completed", "failed"})


@dataclass(frozen=True, slots=True)
class GameState:
    game_id: str
    case_id: str
    discovered_clue_ids: tuple[str, ...] = ()
    interviewed_suspect_ids: tuple[str, ...] = ()
    completed_objective_ids: tuple[str, ...] = ()
    dialogue_session_ids: tuple[str, ...] = ()
    current_suspect_id: str | None = None
    status: str = "active"
    revision: int = 0
    schema_version: str = "1.0"

    def __post_init__(self) -> None:
        for name in ("game_id", "case_id", "schema_version"):
            require_string(name, getattr(self, name))
        for name in (
            "discovered_clue_ids",
            "interviewed_suspect_ids",
            "completed_objective_ids",
            "dialogue_session_ids",
        ):
            require_id_tuple(name, getattr(self, name))
        require_optional_string("current_suspect_id", self.current_suspect_id)

        if not isinstance(self.status, str):
            raise TypeError(f"'status' must be a str, got {type(self.status).__name__}.")
        if self.status not in _VALID_STATUSES:
            allowed = ", ".join(repr(item) for item in sorted(_VALID_STATUSES))
            raise ValueError(f"'status' must be one of {allowed}, got {self.status!r}.")

        if isinstance(self.revision, bool) or not isinstance(self.revision, int):
            raise TypeError(f"'revision' must be an int, got {type(self.revision).__name__}.")
        if self.revision < 0:
            raise ValueError(f"'revision' must be a non-negative integer, got {self.revision}.")
