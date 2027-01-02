from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from ._validation import require_optional_string, require_string

__all__ = ["SuspectHypothesis", "Annotation", "SessionNotes"]


@dataclass(frozen=True, slots=True)
class SuspectHypothesis:
    """What the player thinks about one suspect."""

    suspect_id: str
    stance: str
    reasoning: str = ""

    def __post_init__(self) -> None:
        require_string("suspect_id", self.suspect_id)
        require_string("stance", self.stance)
        _require_text("reasoning", self.reasoning)


@dataclass(frozen=True, slots=True)
class Annotation:
    """A free comment, attached to a clue when ``clue_id`` is given."""

    text: str
    clue_id: str | None = None

    def __post_init__(self) -> None:
        require_string("text", self.text)
        require_optional_string("clue_id", self.clue_id)


@dataclass(frozen=True, slots=True)
class SessionNotes:
    """The detective's notebook of one game. ``notes_revision`` 0 means nothing was saved yet."""

    notes_revision: int = 0
    updated_at: datetime | None = None
    suspect_hypotheses: tuple[SuspectHypothesis, ...] = ()
    motive_draft: str = ""
    annotations: tuple[Annotation, ...] = ()

    def __post_init__(self) -> None:
        if type(self.notes_revision) is not int or self.notes_revision < 0:
            raise ValueError(f"'notes_revision' must be a non-negative integer, got {self.notes_revision!r}.")
        _require_text("motive_draft", self.motive_draft)


def _require_text(field_name: str, value: object) -> None:
    """``value`` must be a string; unlike an ID it may be empty."""
    if not isinstance(value, str):
        raise TypeError(f"'{field_name}' must be a str, got {type(value).__name__}.")
