from __future__ import annotations

from dataclasses import dataclass
from enum import Enum

from ._validation import require_id_tuple, require_string

__all__ = [
    "AccusationVerdict",
    "MAX_SCORE",
    "MotiveOption",
    "CanonicalResolution",
    "Accusation",
    "ResolutionTimelineEntry",
    "ResolutionFact",
    "ResolutionDebrief",
]

#: Highest score a debrief can carry.
MAX_SCORE = 100


class AccusationVerdict(str, Enum):
    PERFECT_CONVICTION = "perfect_conviction"
    INCOMPLETE_CASE = "incomplete_case"
    WRONGFUL_ACCUSATION = "wrongful_accusation"


@dataclass(frozen=True, slots=True)
class MotiveOption:
    """One motive the player can pick. ``text`` is the label shown in the accusation form."""

    motive_id: str
    text: str

    def __post_init__(self) -> None:
        for name in ("motive_id", "text"):
            require_string(name, getattr(self, name))


@dataclass(frozen=True, slots=True)
class CanonicalResolution:
    """The authored answer to one case, read from ``resolution.json``.

    ``motive_options`` is everything the player may choose from; only the
    ``accepted_motive_ids`` among them count as correct. Whether these IDs exist
    in the case is checked against the Case Engine by the evaluator.
    """

    case_id: str
    culprit_suspect_id: str
    motive_options: tuple[MotiveOption, ...]
    accepted_motive_ids: tuple[str, ...]
    essential_clue_ids: tuple[str, ...]
    revealed_fact_ids: tuple[str, ...] = ()
    schema_version: str = "1.0"

    def __post_init__(self) -> None:
        for name in ("case_id", "culprit_suspect_id", "schema_version"):
            require_string(name, getattr(self, name))
        if not isinstance(self.motive_options, tuple) or not self.motive_options:
            raise ValueError("'motive_options' must be a non-empty tuple.")
        option_ids: list[str] = []
        for index, option in enumerate(self.motive_options):
            if not isinstance(option, MotiveOption):
                raise TypeError(
                    f"'motive_options[{index}]' must be a MotiveOption, "
                    f"got {type(option).__name__}."
                )
            option_ids.append(option.motive_id)
        require_id_tuple("motive_options", tuple(option_ids))

        require_id_tuple("accepted_motive_ids", self.accepted_motive_ids, non_empty=True)
        for motive_id in self.accepted_motive_ids:
            if motive_id not in option_ids:
                raise ValueError(
                    f"'accepted_motive_ids' contains {motive_id!r}, "
                    "which is not one of the 'motive_options'."
                )
        require_id_tuple("essential_clue_ids", self.essential_clue_ids, non_empty=True)
        require_id_tuple("revealed_fact_ids", self.revealed_fact_ids)


@dataclass(frozen=True, slots=True)
class Accusation:
    """The player's final accusation.

    Repeated clue IDs are not rejected here: the evaluator reports them with
    the error code ``DUPLICATE_ACCUSATION_CLUE``.
    """

    suspect_id: str
    motive_id: str
    supporting_clue_ids: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        require_string("suspect_id", self.suspect_id)
        require_string("motive_id", self.motive_id)
        if not isinstance(self.supporting_clue_ids, tuple):
            raise TypeError(
                "'supporting_clue_ids' must be a tuple, "
                f"got {type(self.supporting_clue_ids).__name__}."
            )
        for index, clue_id in enumerate(self.supporting_clue_ids):
            require_string(f"supporting_clue_ids[{index}]", clue_id)


@dataclass(frozen=True, slots=True)
class ResolutionTimelineEntry:
    """One timeline event, in declared order. ``certainty`` is the tag of its timestamp."""

    timeline_event_id: str
    timestamp: str
    certainty: str
    event_description: str
    involved_entity_ids: tuple[str, ...] = ()
    related_fact_ids: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        for name in ("timeline_event_id", "timestamp", "certainty", "event_description"):
            require_string(name, getattr(self, name))
        require_id_tuple("involved_entity_ids", self.involved_entity_ids)
        require_id_tuple("related_fact_ids", self.related_fact_ids)


@dataclass(frozen=True, slots=True)
class ResolutionFact:
    fact_id: str
    statement: str

    def __post_init__(self) -> None:
        for name in ("fact_id", "statement"):
            require_string(name, getattr(self, name))


@dataclass(frozen=True, slots=True)
class ResolutionDebrief:
    """Everything the endgame screen needs. ``timeline`` is NOT in chronological order."""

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
    revealed_facts: tuple[ResolutionFact, ...]
    schema_version: str = "1.0"

    def __post_init__(self) -> None:
        require_string("case_id", self.case_id)
        require_string("explanation", self.explanation)
        require_string("schema_version", self.schema_version)
        if not isinstance(self.verdict, AccusationVerdict):
            raise TypeError(
                f"'verdict' must be an AccusationVerdict, got {type(self.verdict).__name__}."
            )
        if isinstance(self.score, bool) or not isinstance(self.score, int):
            raise TypeError(f"'score' must be an int, got {type(self.score).__name__}.")
        if self.max_score != MAX_SCORE or not 0 <= self.score <= self.max_score:
            raise ValueError(f"'score' must be between 0 and {MAX_SCORE}, got {self.score}.")
        for name in ("culprit_correct", "motive_correct"):
            if not isinstance(getattr(self, name), bool):
                raise TypeError(f"'{name}' must be a bool.")
        require_id_tuple("submitted_essential_clue_ids", self.submitted_essential_clue_ids)
        require_id_tuple("missing_essential_clue_ids", self.missing_essential_clue_ids)
