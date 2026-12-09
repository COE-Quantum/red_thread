from __future__ import annotations

from dataclasses import dataclass
from enum import Enum

__all__ = [
    "AccusationVerdict",
    "Accusation",
    "CanonicalResolution",
    "ResolutionFact",
    "ResolutionTimelineEntry",
    "ResolutionDebrief",
]


class AccusationVerdict(str, Enum):
    PERFECT_CONVICTION = "perfect_conviction"
    INCOMPLETE_CASE = "incomplete_case"
    WRONGFUL_ACCUSATION = "wrongful_accusation"


def _require_string(field_name: str, value: object) -> None:
    """Ensure ``value`` is a non-empty, non-whitespace string."""
    if not isinstance(value, str):
        raise TypeError(f"'{field_name}' must be a str, got {type(value).__name__}.")
    if not value.strip():
        raise ValueError(f"'{field_name}' must not be empty or whitespace.")


def _require_string_tuple(field_name: str, value: object, *, allow_empty: bool) -> None:
    """Ensure ``value`` is a tuple of non-blank strings (duplicates are checked by callers)."""
    if not isinstance(value, tuple):
        raise TypeError(f"'{field_name}' must be a tuple, got {type(value).__name__}.")
    if not value and not allow_empty:
        raise ValueError(f"'{field_name}' must not be empty.")
    for index, item in enumerate(value):
        _require_string(f"{field_name}[{index}]", item)


@dataclass(frozen=True, slots=True)
class Accusation:
    """The player's final accusation.

    Duplicate or unknown clue IDs are not rejected here because that needs the
    case; ``AccusationEvaluator.evaluate`` checks them. ``motive`` may be blank:
    a blank motive is simply an incorrect motive, not a malformed request.
    """

    suspect_id: str
    motive: str
    supporting_clue_ids: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        _require_string("suspect_id", self.suspect_id)
        if not isinstance(self.motive, str):
            raise TypeError(f"'motive' must be a str, got {type(self.motive).__name__}.")
        _require_string_tuple("supporting_clue_ids", self.supporting_clue_ids, allow_empty=True)


@dataclass(frozen=True, slots=True)
class CanonicalResolution:
    """Authoritative answer key for one case, supplied by the case author.

    ``accepted_motives`` lists every wording that counts as the correct motive;
    the evaluator accepts a motive only if it equals one of them after
    normalisation. ``revealed_fact_ids`` are the facts shown in the debrief.
    """

    case_id: str
    culprit_suspect_id: str
    accepted_motives: tuple[str, ...]
    essential_clue_ids: tuple[str, ...]
    revealed_fact_ids: tuple[str, ...] = ()
    schema_version: str = "1.0"

    def __post_init__(self) -> None:
        for name in ("case_id", "culprit_suspect_id", "schema_version"):
            _require_string(name, getattr(self, name))

        _require_string_tuple("accepted_motives", self.accepted_motives, allow_empty=False)
        _require_string_tuple("essential_clue_ids", self.essential_clue_ids, allow_empty=False)
        _require_string_tuple("revealed_fact_ids", self.revealed_fact_ids, allow_empty=True)

        for name in ("essential_clue_ids", "revealed_fact_ids"):
            ids = getattr(self, name)
            if len(set(ids)) != len(ids):
                raise ValueError(f"'{name}' contains a duplicate ID.")


@dataclass(frozen=True, slots=True)
class ResolutionFact:
    fact_id: str
    statement: str


@dataclass(frozen=True, slots=True)
class ResolutionTimelineEntry:
    """One case timeline event as shown in the debrief.

    ``position`` is a display position (1 = first shown). Two events are in a
    *confirmed* order only if neither lists the other in
    ``unordered_with_event_ids``; otherwise their relative order is not
    established by the case data and ``position`` must not be read as chronology.
    """

    position: int
    timeline_event_id: str
    timestamp: str  # exactly as in timeline.json, certainty tag included
    certainty: str  # approximate / estimated / unverified / undetermined
    event_description: str
    unordered_with_event_ids: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class ResolutionDebrief:
    case_id: str
    verdict: AccusationVerdict
    score: int
    max_score: int
    culprit_correct: bool
    motive_correct: bool
    submitted_essential_clue_ids: tuple[str, ...]
    missing_essential_clue_ids: tuple[str, ...]
    explanation: str
    timeline: tuple[ResolutionTimelineEntry, ...]
    timeline_fully_ordered: bool
    revealed_facts: tuple[ResolutionFact, ...]
    schema_version: str = "1.0"
