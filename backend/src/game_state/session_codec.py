"""``GameSession`` <-> versioned JSON text, for stores that keep sessions outside the process.

Every field of every stored contract is listed below. To store a new field:

1. give it a default on its dataclass, so records written before it existed still load;
2. add it to the matching ``record(...)`` below (forgetting this fails at import time, so a
   field can never be dropped silently). A new nested dataclass gets its own ``record``.

``RECORD_VERSION`` changes only when a default is not enough (a field was renamed, removed or
changed meaning). Then add ``UPGRADES[old_version]``, which edits the old session dict.

A record this code does not fully understand is refused, never partly loaded: the next save
would erase whatever was skipped.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass, fields
from datetime import datetime
from typing import Any

from shared.contracts.accusation import (
    AccusationVerdict,
    ResolutionDebrief,
    ResolutionFact,
    ResolutionTimelineEntry,
)
from shared.contracts.board import BoardCard, BoardConnection, SessionBoard
from shared.contracts.dialogue import DialogueMessage
from shared.contracts.errors import ContractValidationError
from shared.contracts.game_state import GameState
from shared.contracts.notes import Annotation, SessionNotes, SuspectHypothesis

from .state_repository import GameSession

__all__ = [
    "RECORD_VERSION", "UPGRADES", "Codec", "PLAIN", "COUNT", "STRINGS",
    "tuple_of", "optional", "record", "dump_session", "load_session",
]

RECORD_VERSION = 1
#: ``{version: function}``; each function turns that version's session dict into the next one's.
UPGRADES: dict[int, Callable[[dict[str, Any]], dict[str, Any]]] = {}


@dataclass(frozen=True, slots=True)
class Codec:
    """How one kind of value is written to and read from plain JSON values."""

    dump: Callable[[Any], Any]
    load: Callable[[Any], Any]


def _same(value: Any) -> Any:
    return value


def _load_count(value: Any) -> int:
    if type(value) is not int or value < 0:
        raise ValueError(f"expected a non-negative integer, got {value!r}")
    return value


def _load_list(value: Any) -> list[Any]:
    if not isinstance(value, list):
        raise TypeError(f"expected a list, got {type(value).__name__}")
    return value


#: Strings, numbers, booleans and None. The contracts check the value itself.
PLAIN = Codec(_same, _same)
COUNT = Codec(_same, _load_count)
_DATETIME = Codec(datetime.isoformat, datetime.fromisoformat)
_VERDICT = Codec(lambda verdict: verdict.value, AccusationVerdict)


def tuple_of(item: Codec) -> Codec:
    return Codec(
        lambda values: [item.dump(v) for v in values],
        lambda values: tuple(item.load(v) for v in _load_list(values)),
    )


def optional(inner: Codec) -> Codec:
    return Codec(
        lambda value: None if value is None else inner.dump(value),
        lambda value: None if value is None else inner.load(value),
    )


def record(cls: type, **codecs: Codec) -> Codec:
    """Codec for a dataclass. ``codecs`` must name exactly its fields."""
    mismatch = {f.name for f in fields(cls)} ^ set(codecs)
    if mismatch:
        raise TypeError(f"{cls.__name__} fields and their codecs differ: {sorted(mismatch)}")

    def dump(value: Any) -> dict[str, Any]:
        return {name: codec.dump(getattr(value, name)) for name, codec in codecs.items()}

    def load(data: Any) -> Any:
        if not isinstance(data, dict):
            raise TypeError(f"expected an object for {cls.__name__}, got {type(data).__name__}")
        unknown = set(data) - set(codecs)
        if unknown:
            raise ValueError(f"unknown {cls.__name__} fields: {sorted(unknown)}")
        # A missing field takes the dataclass default; one without a default raises TypeError.
        return cls(**{name: codecs[name].load(value) for name, value in data.items()})

    return Codec(dump, load)


STRINGS = tuple_of(PLAIN)

_GAME_STATE = record(
    GameState,
    game_id=PLAIN,
    case_id=PLAIN,
    discovered_clue_ids=STRINGS,
    interviewed_suspect_ids=STRINGS,
    completed_objective_ids=STRINGS,
    dialogue_session_ids=STRINGS,
    current_suspect_id=PLAIN,
    status=PLAIN,
    revision=PLAIN,
    schema_version=PLAIN,
)

_DIALOGUE_MESSAGE = record(
    DialogueMessage,
    message_id=PLAIN,
    session_id=PLAIN,
    case_id=PLAIN,
    speaker_type=PLAIN,
    speaker_id=PLAIN,
    content=PLAIN,
    sequence_number=PLAIN,
    created_at=_DATETIME,
    schema_version=PLAIN,
)

_RESOLUTION = record(
    ResolutionDebrief,
    case_id=PLAIN,
    verdict=_VERDICT,
    score=PLAIN,
    max_score=PLAIN,
    culprit_correct=PLAIN,
    motive_correct=PLAIN,
    submitted_essential_clue_ids=STRINGS,
    missing_essential_clue_ids=STRINGS,
    explanation=PLAIN,
    timeline=tuple_of(
        record(
            ResolutionTimelineEntry,
            timeline_event_id=PLAIN,
            timestamp=PLAIN,
            certainty=PLAIN,
            event_description=PLAIN,
            involved_entity_ids=STRINGS,
            related_fact_ids=STRINGS,
        )
    ),
    revealed_facts=tuple_of(record(ResolutionFact, fact_id=PLAIN, statement=PLAIN)),
    schema_version=PLAIN,
)

_NOTES = record(
    SessionNotes,
    notes_revision=COUNT,
    updated_at=optional(_DATETIME),
    suspect_hypotheses=tuple_of(
        record(SuspectHypothesis, suspect_id=PLAIN, stance=PLAIN, reasoning=PLAIN)
    ),
    motive_draft=PLAIN,
    annotations=tuple_of(record(Annotation, text=PLAIN, clue_id=PLAIN)),
)

_BOARD = record(
    SessionBoard,
    board_revision=COUNT,
    updated_at=optional(_DATETIME),
    cards=tuple_of(record(BoardCard, clue_id=PLAIN, x=PLAIN, y=PLAIN)),
    connections=tuple_of(
        record(BoardConnection, from_clue_id=PLAIN, to_clue_id=PLAIN, type=PLAIN)
    ),
)

_SESSION = record(
    GameSession,
    state=_GAME_STATE,
    dialogue_history=tuple_of(_DIALOGUE_MESSAGE),
    resolution=optional(_RESOLUTION),
    accusation_attempts=COUNT,
    notes=_NOTES,
    board=_BOARD,
)


def dump_session(session: GameSession) -> str:
    # ASCII-only JSON: any text the game accepted can be stored, even a lone surrogate.
    return json.dumps(
        {"record_version": RECORD_VERSION, "session": _SESSION.dump(session)},
        separators=(",", ":"),
    )


def load_session(text: str) -> GameSession:
    try:
        data = json.loads(text)
        version = data["record_version"]
        if type(version) is not int or not 1 <= version <= RECORD_VERSION:
            raise ValueError(f"unsupported record version {version!r}")
        session = data["session"]
        for old_version in range(version, RECORD_VERSION):
            session = UPGRADES[old_version](session)
        return _SESSION.load(session)
    except (KeyError, TypeError, ValueError) as exc:
        raise ContractValidationError(
            "A stored game session cannot be read.",
            details=(f"{type(exc).__name__}: {exc}",),
            code="GAME_SESSION_UNREADABLE",
        ) from exc
