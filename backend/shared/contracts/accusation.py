"""Contracts for the final accusation: what the player submits, the authored
ground truth it is judged against, and the structured result.
"""

from __future__ import annotations

import unicodedata
from collections.abc import Mapping
from dataclasses import dataclass
from enum import Enum
from typing import Any

__all__ = [
    "MAX_SCORE",
    "Verdict",
    "normalize_motive",
    "AccusationSubmission",
    "CanonicalResolution",
    "ResolutionTimelineEntry",
    "ResolutionFact",
    "AccusationResult",
]

#: Highest score an accusation can earn.
MAX_SCORE = 100


class Verdict(str, Enum):
    PERFECT_CONVICTION = "perfect_conviction"
    INCOMPLETE_CASE = "incomplete_case"
    WRONGFUL_ACCUSATION = "wrongful_accusation"


def normalize_motive(text: str) -> str:
    """Return ``text`` in the one form motives are compared in.

    NFKC-normalised, case-folded, with every run of whitespace collapsed to a
    single space and the ends trimmed. Nothing else is changed, so two motives
    match only if they are equal after this step.
    """
    return " ".join(unicodedata.normalize("NFKC", text).casefold().split())


def _validate_required_string(field_name: str, value: object) -> None:
    """Ensure ``value`` is a non-empty, non-whitespace string."""
    if not isinstance(value, str):
        raise TypeError(f"'{field_name}' must be a str, got {type(value).__name__}.")
    if not value.strip():
        raise ValueError(f"'{field_name}' must not be empty or whitespace.")


def _validate_string_tuple(
    field_name: str, value: object, *, unique: bool, non_empty: bool
) -> None:
    """Ensure ``value`` is a tuple of non-blank strings."""
    if not isinstance(value, tuple):
        raise TypeError(f"'{field_name}' must be a tuple, got {type(value).__name__}.")
    if non_empty and not value:
        raise ValueError(f"'{field_name}' must not be empty.")

    seen: set[str] = set()
    for index, item in enumerate(value):
        if not isinstance(item, str):
            raise TypeError(
                f"'{field_name}[{index}]' must be a str, got {type(item).__name__}."
            )
        if not item.strip():
            raise ValueError(f"'{field_name}[{index}]' must not be empty or whitespace.")
        if unique and item in seen:
            raise ValueError(f"'{field_name}' contains duplicate entry: {item!r}.")
        seen.add(item)


def _validate_bool(field_name: str, value: object) -> None:
    if not isinstance(value, bool):
        raise TypeError(f"'{field_name}' must be a bool, got {type(value).__name__}.")


def _validate_item_tuple(field_name: str, value: object, item_type: type) -> None:
    if not isinstance(value, tuple):
        raise TypeError(f"'{field_name}' must be a tuple, got {type(value).__name__}.")
    for index, item in enumerate(value):
        if not isinstance(item, item_type):
            raise TypeError(
                f"'{field_name}[{index}]' must be a {item_type.__name__}, "
                f"got {type(item).__name__}."
            )


@dataclass(frozen=True, slots=True)
class AccusationSubmission:
    """The player's final accusation.

    Duplicate or unknown clue IDs are not rejected here: the evaluator checks
    them against the case and raises a coded error.
    """

    suspect_id: str
    motive: str
    supporting_clue_ids: tuple[str, ...] = ()
    schema_version: str = "1.0"

    def __post_init__(self) -> None:
        for field_name in ("suspect_id", "motive", "schema_version"):
            _validate_required_string(field_name, getattr(self, field_name))
        _validate_string_tuple(
            "supporting_clue_ids", self.supporting_clue_ids, unique=False, non_empty=False
        )


_RESOLUTION_REQUIRED_KEYS: tuple[str, ...] = (
    "case_id",
    "culprit_suspect_id",
    "accepted_motives",
    "essential_clue_ids",
    "revealed_fact_ids",
)
_RESOLUTION_LIST_KEYS: tuple[str, ...] = (
    "accepted_motives",
    "essential_clue_ids",
    "revealed_fact_ids",
)


@dataclass(frozen=True, slots=True)
class CanonicalResolution:
    """Authored ground truth an accusation is judged against.

    ``accepted_motives`` are the officially valid motive phrases; a submitted
    motive must equal one of them after :func:`normalize_motive`.
    ``essential_clue_ids`` are the clues a conviction must be supported by.
    ``revealed_fact_ids`` are the facts shown in the debrief.

    Checking that the IDs exist in a particular case is done by the evaluator,
    which has the Case Engine.
    """

    case_id: str
    culprit_suspect_id: str
    accepted_motives: tuple[str, ...]
    essential_clue_ids: tuple[str, ...]
    revealed_fact_ids: tuple[str, ...]
    schema_version: str = "1.0"

    def __post_init__(self) -> None:
        for field_name in ("case_id", "culprit_suspect_id", "schema_version"):
            _validate_required_string(field_name, getattr(self, field_name))

        for field_name in _RESOLUTION_LIST_KEYS:
            _validate_string_tuple(
                field_name, getattr(self, field_name), unique=True, non_empty=True
            )

        normalized = [normalize_motive(motive) for motive in self.accepted_motives]
        if len(set(normalized)) != len(normalized):
            raise ValueError(
                "'accepted_motives' contains two motives that are the same after "
                "normalisation."
            )

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> CanonicalResolution:
        """Construct a resolution from parsed JSON (``resolution.json``)."""
        if not isinstance(data, Mapping):
            raise TypeError("Canonical resolution data must be a mapping.")

        allowed = {*_RESOLUTION_REQUIRED_KEYS, "schema_version"}
        unknown = sorted(key for key in data if key not in allowed)
        if unknown:
            raise ValueError(
                f"Canonical resolution has unknown field(s): {', '.join(unknown)}."
            )
        missing = [key for key in _RESOLUTION_REQUIRED_KEYS if key not in data]
        if missing:
            raise ValueError(
                f"Canonical resolution is missing required field(s): {', '.join(missing)}."
            )

        values = dict(data)
        for key in _RESOLUTION_LIST_KEYS:
            if not isinstance(values[key], (list, tuple)):
                raise TypeError(f"'{key}' must be a list.")
            values[key] = tuple(values[key])
        return cls(**values)


@dataclass(frozen=True, slots=True)
class ResolutionTimelineEntry:
    """One event of the canonical timeline, with only the ordering the case
    data actually establishes.

    The three ``*_event_ids`` tuples are in ``case.json`` order and never
    overlap. An event in none of them has no recorded relation to this one.

    ``earlier_event_ids``: events the case data states to be earlier.
    ``assumed_earlier_event_ids``: events earlier only by an approved ordering
    assumption, so they stay distinguishable from stated order.
    ``unordered_event_ids``: events whose order relative to this one is not
    established.

    ``timestamp`` is exactly as authored (including its certainty tag) and
    ``certainty`` is that tag: even an established order between two
    ``approximate`` events is not an exact one.
    """

    timeline_event_id: str
    timestamp: str
    certainty: str
    event_description: str
    earlier_event_ids: tuple[str, ...] = ()
    assumed_earlier_event_ids: tuple[str, ...] = ()
    unordered_event_ids: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        for field_name in ("timeline_event_id", "timestamp", "certainty", "event_description"):
            _validate_required_string(field_name, getattr(self, field_name))
        for field_name in (
            "earlier_event_ids",
            "assumed_earlier_event_ids",
            "unordered_event_ids",
        ):
            _validate_string_tuple(
                field_name, getattr(self, field_name), unique=True, non_empty=False
            )


@dataclass(frozen=True, slots=True)
class ResolutionFact:
    fact_id: str
    statement: str

    def __post_init__(self) -> None:
        for field_name in ("fact_id", "statement"):
            _validate_required_string(field_name, getattr(self, field_name))


@dataclass(frozen=True, slots=True)
class AccusationResult:
    """The structured resolution debrief.

    Motive and evidence are only assessed when the accused is the culprit. For
    a wrongful accusation ``motive_correct`` is ``False`` and both clue tuples
    are empty ("not assessed"), so the result does not disclose which clues or
    motive would have supported the real culprit.

    ``timeline`` lists the case's events in a display order that never places
    an event before one the data establishes as earlier. The position of events
    with no established order between them carries no meaning; use each
    entry's ordering fields.
    """

    case_id: str
    verdict: Verdict
    score: int
    culprit_correct: bool
    motive_correct: bool
    submitted_essential_clue_ids: tuple[str, ...]
    missing_essential_clue_ids: tuple[str, ...]
    explanation: str
    timeline: tuple[ResolutionTimelineEntry, ...]
    revealed_facts: tuple[ResolutionFact, ...]
    schema_version: str = "1.0"

    def __post_init__(self) -> None:
        for field_name in ("case_id", "explanation", "schema_version"):
            _validate_required_string(field_name, getattr(self, field_name))

        if not isinstance(self.verdict, Verdict):
            raise TypeError(f"'verdict' must be a Verdict, got {type(self.verdict).__name__}.")
        if isinstance(self.score, bool) or not isinstance(self.score, int):
            raise TypeError(f"'score' must be an int, got {type(self.score).__name__}.")
        if not 0 <= self.score <= MAX_SCORE:
            raise ValueError(f"'score' must be between 0 and {MAX_SCORE}, got {self.score}.")

        _validate_bool("culprit_correct", self.culprit_correct)
        _validate_bool("motive_correct", self.motive_correct)
        for field_name in ("submitted_essential_clue_ids", "missing_essential_clue_ids"):
            _validate_string_tuple(
                field_name, getattr(self, field_name), unique=True, non_empty=False
            )
        _validate_item_tuple("timeline", self.timeline, ResolutionTimelineEntry)
        _validate_item_tuple("revealed_facts", self.revealed_facts, ResolutionFact)

        self._validate_consistency()

    def _validate_consistency(self) -> None:
        """The verdict, flags, clue lists and score must agree with one another."""
        if self.culprit_correct != (self.verdict is not Verdict.WRONGFUL_ACCUSATION):
            raise ValueError("'culprit_correct' must be False exactly for a wrongful accusation.")

        if self.verdict is Verdict.WRONGFUL_ACCUSATION:
            has_assessment = (
                self.motive_correct
                or self.submitted_essential_clue_ids
                or self.missing_essential_clue_ids
            )
            if has_assessment:
                raise ValueError("A wrongful accusation must not carry motive or evidence results.")
        elif self.verdict is Verdict.PERFECT_CONVICTION:
            if not self.motive_correct or self.missing_essential_clue_ids:
                raise ValueError(
                    "A perfect conviction needs the right motive and no missing evidence."
                )
        elif self.motive_correct and not self.missing_essential_clue_ids:
            raise ValueError("An incomplete case needs a wrong motive or missing evidence.")

        if self.score == MAX_SCORE and self.verdict is not Verdict.PERFECT_CONVICTION:
            raise ValueError("Only a perfect conviction may score the maximum.")
