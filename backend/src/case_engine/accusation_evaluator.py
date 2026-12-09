"""Deterministic accusation evaluation.

The evaluator compares a player's :class:`AccusationSubmission` with the
authored :class:`CanonicalResolution` of the case. It uses no model, randomness
or external service: the same accusation always gives the same result.

Verdict:
    * wrong suspect                                        -> wrongful accusation
    * right suspect, accepted motive, every essential clue -> perfect conviction
    * right suspect, anything else                         -> incomplete case

Score (out of ``MAX_SCORE`` = 100):
    * wrong suspect: 0
    * right suspect: ``CULPRIT_POINTS``
    * plus ``MOTIVE_POINTS`` if the motive is accepted
    * plus ``EVIDENCE_POINTS`` scaled by the share of essential clues submitted
      (rounded down). Other submitted clues neither add nor subtract points.

This module checks the accusation against the *case*. Whether the session has
actually discovered the clues, and whether the game is still active, is the
caller's job.
"""

from __future__ import annotations

import json
from pathlib import Path

from shared.contracts.accusation import (
    AccusationResult,
    AccusationSubmission,
    CanonicalResolution,
    ResolutionFact,
    ResolutionTimelineEntry,
    Verdict,
    normalize_motive,
)
from shared.contracts.errors import ContractValidationError, ResourceNotFoundError

from .engine import CaseEngine
from .loader import DEFAULT_DATA_ROOT, _reject_duplicate_keys
from .temporal import OrderBasis, OrderRelation

__all__ = [
    "AccusationEvaluator",
    "RESOLUTION_FILE",
    "CULPRIT_POINTS",
    "MOTIVE_POINTS",
    "EVIDENCE_POINTS",
]

#: Optional per-case file holding the :class:`CanonicalResolution`.
RESOLUTION_FILE = "resolution.json"

CULPRIT_POINTS = 40
MOTIVE_POINTS = 20
EVIDENCE_POINTS = 40


class AccusationEvaluator:
    """Judges accusations for one case.

    Construction validates the resolution against the Case Engine and builds
    the debrief timeline once; :meth:`evaluate` is then a pure comparison.
    """

    def __init__(self, engine: CaseEngine, resolution: CanonicalResolution) -> None:
        if not isinstance(engine, CaseEngine):
            raise TypeError(f"engine must be a CaseEngine, got {type(engine).__name__}.")
        if not isinstance(resolution, CanonicalResolution):
            raise TypeError(
                f"resolution must be a CanonicalResolution, got {type(resolution).__name__}."
            )
        _check_resolution(engine, resolution)

        self._engine = engine
        self._resolution = resolution
        self._accepted_motives = frozenset(normalize_motive(m) for m in resolution.accepted_motives)
        self._timeline = _build_timeline(engine)
        self._revealed_facts = tuple(
            ResolutionFact(fact.fact_id, fact.statement)
            for fact in (engine.get_fact(fact_id) for fact_id in resolution.revealed_fact_ids)
        )

    @classmethod
    def from_case_files(
        cls, engine: CaseEngine, data_root: Path | str | None = None
    ) -> AccusationEvaluator:
        """Build an evaluator from ``<data_root>/<case_id>/resolution.json``.

        Raises ``CASE_RESOLUTION_MISSING`` when the case has no such file: a case
        without an authored resolution cannot be judged.
        """
        root = Path(data_root) if data_root is not None else DEFAULT_DATA_ROOT
        path = root / engine.case_id / RESOLUTION_FILE
        if not path.is_file():
            raise ResourceNotFoundError(
                f"No canonical resolution is defined for {engine.case_id!r}.",
                details=(f"{RESOLUTION_FILE} not found in {path.parent}",),
                code="CASE_RESOLUTION_MISSING",
            )
        try:
            text = path.read_text(encoding="utf-8")
            raw = json.loads(text, object_pairs_hook=_reject_duplicate_keys)
            resolution = CanonicalResolution.from_dict(raw)
        except (OSError, TypeError, ValueError) as exc:  # JSONDecodeError is a ValueError
            raise ContractValidationError(
                f"{RESOLUTION_FILE} for {engine.case_id!r} is not a valid canonical resolution.",
                details=(f"{RESOLUTION_FILE}: {exc}",),
                code="CASE_RESOLUTION_INVALID",
            ) from exc
        return cls(engine, resolution)

    def evaluate(self, accusation: AccusationSubmission) -> AccusationResult:
        """Judge one accusation.

        Raises ``ACCUSATION_UNKNOWN_SUSPECT``, ``ACCUSATION_CLUE_DUPLICATE`` or
        ``ACCUSATION_UNKNOWN_CLUE`` if the accusation does not fit the case.
        """
        if not isinstance(accusation, AccusationSubmission):
            raise TypeError(
                f"accusation must be an AccusationSubmission, got {type(accusation).__name__}."
            )
        self._check_accusation(accusation)

        resolution = self._resolution
        suspect_name = self._engine.get_suspect(accusation.suspect_id).name

        if accusation.suspect_id != resolution.culprit_suspect_id:
            return self._result(
                Verdict.WRONGFUL_ACCUSATION,
                score=0,
                motive_correct=False,
                submitted=(),
                missing=(),
                explanation=(
                    f"The accusation is incorrect: {suspect_name} is not the culprit "
                    "in this case."
                ),
            )

        motive_correct = normalize_motive(accusation.motive) in self._accepted_motives
        provided = set(accusation.supporting_clue_ids)
        submitted = tuple(c for c in resolution.essential_clue_ids if c in provided)
        missing = tuple(c for c in resolution.essential_clue_ids if c not in provided)

        if motive_correct and not missing:
            verdict = Verdict.PERFECT_CONVICTION
            explanation = (
                f"Case closed. {suspect_name} is the culprit, the motive is established "
                "and every essential piece of evidence was presented."
            )
        else:
            verdict = Verdict.INCOMPLETE_CASE
            explanation = _incomplete_explanation(
                suspect_name, motive_correct, len(missing), len(resolution.essential_clue_ids)
            )

        score = CULPRIT_POINTS + _motive_points(motive_correct) + _evidence_points(
            len(submitted), len(resolution.essential_clue_ids)
        )
        return self._result(
            verdict,
            score=score,
            motive_correct=motive_correct,
            submitted=submitted,
            missing=missing,
            explanation=explanation,
        )

    # ---------------------------------------------------------------- internals

    def _check_accusation(self, accusation: AccusationSubmission) -> None:
        case = self._engine.case
        if not case.has_suspect(accusation.suspect_id):
            raise ResourceNotFoundError(
                f"Unknown suspect id: {accusation.suspect_id!r}.",
                details=(f"case_id={case.case_id}",),
                code="ACCUSATION_UNKNOWN_SUSPECT",
            )

        clue_ids = accusation.supporting_clue_ids
        duplicates = sorted({c for c in clue_ids if clue_ids.count(c) > 1})
        if duplicates:
            raise ContractValidationError(
                "supporting_clue_ids contains duplicates.",
                details=tuple(duplicates),
                code="ACCUSATION_CLUE_DUPLICATE",
            )

        unknown = [c for c in clue_ids if not case.has_clue(c)]
        if unknown:
            raise ResourceNotFoundError(
                "supporting_clue_ids contains clues that are not in this case.",
                details=tuple(unknown),
                code="ACCUSATION_UNKNOWN_CLUE",
            )

    def _result(
        self,
        verdict: Verdict,
        *,
        score: int,
        motive_correct: bool,
        submitted: tuple[str, ...],
        missing: tuple[str, ...],
        explanation: str,
    ) -> AccusationResult:
        return AccusationResult(
            case_id=self._engine.case_id,
            verdict=verdict,
            score=score,
            culprit_correct=verdict is not Verdict.WRONGFUL_ACCUSATION,
            motive_correct=motive_correct,
            submitted_essential_clue_ids=submitted,
            missing_essential_clue_ids=missing,
            explanation=explanation,
            timeline=self._timeline,
            revealed_facts=self._revealed_facts,
        )


def _check_resolution(engine: CaseEngine, resolution: CanonicalResolution) -> None:
    """Raise one error listing everything in the resolution the case cannot back up."""
    case = engine.case
    problems: list[str] = []

    if resolution.case_id != case.case_id:
        problems.append(
            f"case_id {resolution.case_id!r} does not match the loaded case {case.case_id!r}."
        )
    if not case.has_suspect(resolution.culprit_suspect_id):
        problems.append(
            f"culprit_suspect_id {resolution.culprit_suspect_id!r} is not one of the case's "
            "suspects; the culprit must be someone the player can accuse."
        )
    problems.extend(
        f"essential_clue_ids: {clue_id!r} is not a clue in this case."
        for clue_id in resolution.essential_clue_ids
        if not case.has_clue(clue_id)
    )
    problems.extend(
        f"revealed_fact_ids: {fact_id!r} is not a fact in this case."
        for fact_id in resolution.revealed_fact_ids
        if not case.has_fact(fact_id)
    )

    if problems:
        raise ContractValidationError(
            f"Canonical resolution does not match the case data for {case.case_id!r}.",
            details=tuple(problems),
            code="CASE_RESOLUTION_INVALID",
        )


def _motive_points(motive_correct: bool) -> int:
    return MOTIVE_POINTS if motive_correct else 0


def _evidence_points(submitted_count: int, essential_count: int) -> int:
    return EVIDENCE_POINTS * submitted_count // essential_count


def _incomplete_explanation(
    suspect_name: str, motive_correct: bool, missing_count: int, essential_count: int
) -> str:
    # Counts only: the accepted motive and the missing clues are not spelled out.
    gaps: list[str] = []
    if not motive_correct:
        gaps.append("the motive you gave was not accepted")
    if missing_count:
        gaps.append(
            f"essential evidence is missing ({missing_count} of {essential_count} pieces)"
        )
    return (
        f"{suspect_name} is the right suspect, but the case is incomplete: "
        f"{' and '.join(gaps)}."
    )


def _build_timeline(engine: CaseEngine) -> tuple[ResolutionTimelineEntry, ...]:
    """Every event of the case, with ordering taken only from ``compare_events``."""
    events = engine.list_timeline_events()
    event_ids = [event.timeline_event_id for event in events]
    position = {event_id: index for index, event_id in enumerate(event_ids)}

    earlier: dict[str, list[str]] = {event_id: [] for event_id in event_ids}
    assumed: dict[str, list[str]] = {event_id: [] for event_id in event_ids}
    unordered: dict[str, list[str]] = {event_id: [] for event_id in event_ids}

    for index, first in enumerate(event_ids):
        for second in event_ids[index + 1 :]:
            ordering = engine.compare_events(first, second)
            if ordering.relation is OrderRelation.UNDETERMINED:
                unordered[first].append(second)
                unordered[second].append(first)
                continue
            if ordering.relation is OrderRelation.BEFORE:
                earlier_id, later_id = first, second
            else:
                earlier_id, later_id = second, first
            by_basis = assumed if ordering.basis is OrderBasis.APPROVED_ASSUMPTION else earlier
            by_basis[later_id].append(earlier_id)

    must_come_first = {i: set(earlier[i]) | set(assumed[i]) for i in event_ids}
    entries = {
        event.timeline_event_id: ResolutionTimelineEntry(
            timeline_event_id=event.timeline_event_id,
            timestamp=event.timestamp,
            certainty=engine.temporal_descriptor(event.timeline_event_id).certainty.value,
            event_description=event.event_description,
            earlier_event_ids=_in_case_order(earlier[event.timeline_event_id], position),
            assumed_earlier_event_ids=_in_case_order(assumed[event.timeline_event_id], position),
            unordered_event_ids=_in_case_order(unordered[event.timeline_event_id], position),
        )
        for event in events
    }
    return tuple(entries[event_id] for event_id in _display_order(event_ids, must_come_first))


def _in_case_order(event_ids: list[str], position: dict[str, int]) -> tuple[str, ...]:
    return tuple(sorted(event_ids, key=position.__getitem__))


def _display_order(event_ids: list[str], must_come_first: dict[str, set[str]]) -> list[str]:
    """Order events so none precedes an event the data puts earlier.

    Ties (events with no established order) keep ``case.json`` order. That is
    only a stable choice of presentation, not a claim about chronology.
    """
    remaining = list(event_ids)
    placed: list[str] = []
    while remaining:
        placed_ids = set(placed)
        # The fallback only guarantees termination; the engine rejects ordering cycles.
        next_id = next((i for i in remaining if must_come_first[i] <= placed_ids), remaining[0])
        placed.append(next_id)
        remaining.remove(next_id)
    return placed
