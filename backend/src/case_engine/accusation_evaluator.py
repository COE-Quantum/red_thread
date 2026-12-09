from __future__ import annotations

import json
import unicodedata
from pathlib import Path

from shared.contracts.accusation import (
    Accusation,
    AccusationVerdict,
    CanonicalResolution,
    ResolutionDebrief,
    ResolutionFact,
    ResolutionTimelineEntry,
)
from shared.contracts.errors import ContractValidationError, ResourceNotFoundError

from .engine import CaseEngine
from .loader import DEFAULT_DATA_ROOT
from .temporal import OrderRelation

__all__ = [
    "AccusationEvaluator",
    "load_canonical_resolution",
    "normalize_motive",
    "RESOLUTION_FILE_NAME",
    "SUSPECT_POINTS",
    "MOTIVE_POINTS",
    "EVIDENCE_POINTS",
    "MAX_SCORE",
]

#: Optional per-case answer key, stored next to ``case.json``.
RESOLUTION_FILE_NAME = "resolution.json"

# Score weights. They add up to MAX_SCORE and do not depend on the case.
SUSPECT_POINTS = 50
MOTIVE_POINTS = 25
EVIDENCE_POINTS = 25
MAX_SCORE = SUSPECT_POINTS + MOTIVE_POINTS + EVIDENCE_POINTS

_REQUIRED_RESOLUTION_FIELDS = (
    "case_id",
    "culprit_suspect_id",
    "accepted_motives",
    "essential_clue_ids",
)
_OPTIONAL_RESOLUTION_FIELDS = ("revealed_fact_ids", "schema_version")


def normalize_motive(text: str) -> str:
    """Case-fold and collapse whitespace so equal wording compares equal."""
    return " ".join(unicodedata.normalize("NFKC", text).casefold().split())


def load_canonical_resolution(
    engine: CaseEngine, data_root: Path | str | None = None
) -> CanonicalResolution:
    """Read ``resolution.json`` for the engine's case.

    Raises ``ResourceNotFoundError`` when the case has no answer key. No answer
    is ever guessed from the other case files.
    """
    root = Path(data_root) if data_root is not None else DEFAULT_DATA_ROOT
    path = root / engine.case_id / RESOLUTION_FILE_NAME
    if not path.is_file():
        raise ResourceNotFoundError(
            f"No canonical resolution is defined for case {engine.case_id!r}.",
            details=(
                f"{RESOLUTION_FILE_NAME} not found in {path.parent}",
                "required fields: " + ", ".join(_REQUIRED_RESOLUTION_FIELDS),
            ),
            code="CANONICAL_RESOLUTION_MISSING",
        )

    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise ContractValidationError(
            f"{RESOLUTION_FILE_NAME} for {engine.case_id!r} could not be read as JSON.",
            details=(str(exc),),
            code="CANONICAL_RESOLUTION_INVALID",
        ) from None
    return _build_resolution(raw)


def _build_resolution(raw: object) -> CanonicalResolution:
    if not isinstance(raw, dict):
        raise ContractValidationError(
            f"{RESOLUTION_FILE_NAME} must contain a JSON object.",
            code="CANONICAL_RESOLUTION_INVALID",
        )
    allowed = _REQUIRED_RESOLUTION_FIELDS + _OPTIONAL_RESOLUTION_FIELDS
    missing = [name for name in _REQUIRED_RESOLUTION_FIELDS if name not in raw]
    unknown = [name for name in raw if name not in allowed]
    if missing or unknown:
        details = []
        if missing:
            details.append("missing required field(s): " + ", ".join(missing))
        if unknown:
            details.append("unknown field(s): " + ", ".join(unknown))
        raise ContractValidationError(
            f"{RESOLUTION_FILE_NAME} does not match the canonical resolution contract.",
            details=tuple(details),
            code="CANONICAL_RESOLUTION_INVALID",
        )

    values = {name: tuple(v) if isinstance(v, list) else v for name, v in raw.items()}
    try:
        return CanonicalResolution(**values)
    except (TypeError, ValueError) as exc:
        raise ContractValidationError(
            f"{RESOLUTION_FILE_NAME} does not match the canonical resolution contract.",
            details=(str(exc),),
            code="CANONICAL_RESOLUTION_INVALID",
        ) from None


class AccusationEvaluator:
    """Judges a player's accusation against an explicit canonical resolution.

    The resolution is checked against the case once, at construction.
    """

    def __init__(self, engine: CaseEngine, resolution: CanonicalResolution) -> None:
        _validate_resolution(engine, resolution)
        self._engine = engine
        self._resolution = resolution
        self._accepted_motives = frozenset(normalize_motive(m) for m in resolution.accepted_motives)

    def evaluate(self, accusation: Accusation) -> ResolutionDebrief:
        """Return the verdict and debrief. Same accusation, same result.

        Raises ``ResourceNotFoundError`` for an unknown suspect or clue ID and
        ``ContractValidationError`` for a repeated clue ID.
        """
        self._check_accusation(accusation)

        resolution = self._resolution
        submitted_ids = set(accusation.supporting_clue_ids)
        submitted_essential = tuple(c for c in resolution.essential_clue_ids if c in submitted_ids)
        missing_essential = tuple(
            c for c in resolution.essential_clue_ids if c not in submitted_ids
        )
        culprit_correct = accusation.suspect_id == resolution.culprit_suspect_id
        motive_correct = normalize_motive(accusation.motive) in self._accepted_motives

        verdict = _choose_verdict(culprit_correct, motive_correct, missing_essential)
        timeline, fully_ordered = self._build_timeline()
        return ResolutionDebrief(
            case_id=self._engine.case_id,
            verdict=verdict,
            score=_calculate_score(
                culprit_correct,
                motive_correct,
                len(submitted_essential),
                len(resolution.essential_clue_ids),
            ),
            max_score=MAX_SCORE,
            culprit_correct=culprit_correct,
            motive_correct=motive_correct,
            submitted_essential_clue_ids=submitted_essential,
            missing_essential_clue_ids=missing_essential,
            explanation=_explain(verdict, motive_correct, len(missing_essential)),
            timeline=timeline,
            timeline_fully_ordered=fully_ordered,
            revealed_facts=self._revealed_facts(),
        )

    def _check_accusation(self, accusation: Accusation) -> None:
        self._engine.get_suspect(accusation.suspect_id)

        seen: set[str] = set()
        repeated: list[str] = []
        for clue_id in accusation.supporting_clue_ids:
            if clue_id in seen and clue_id not in repeated:
                repeated.append(clue_id)
            seen.add(clue_id)
        if repeated:
            raise ContractValidationError(
                "Supporting clue IDs must not be repeated.",
                details=tuple(repeated),
                code="DUPLICATE_ACCUSATION_CLUE",
            )

        for clue_id in accusation.supporting_clue_ids:
            self._engine.get_clue(clue_id)

    def _revealed_facts(self) -> tuple[ResolutionFact, ...]:
        facts = (self._engine.get_fact(i) for i in self._resolution.revealed_fact_ids)
        return tuple(ResolutionFact(fact.fact_id, fact.statement) for fact in facts)

    def _build_timeline(self) -> tuple[tuple[ResolutionTimelineEntry, ...], bool]:
        """List every event, placing an event after those established as earlier.

        Only orderings the Case Engine establishes are used. Where it reports
        ``UNDETERMINED`` the events keep their ``case.json`` order, and each
        entry lists the events it is not ordered against.
        """
        events = self._engine.list_timeline_events()
        event_ids = [e.timeline_event_id for e in events]
        earlier_than: dict[str, set[str]] = {i: set() for i in event_ids}
        unordered: dict[str, list[str]] = {i: [] for i in event_ids}

        for index, first_id in enumerate(event_ids):
            for second_id in event_ids[index + 1 :]:
                relation = self._engine.compare_events(first_id, second_id).relation
                if relation is OrderRelation.BEFORE:
                    earlier_than[second_id].add(first_id)
                elif relation is OrderRelation.AFTER:
                    earlier_than[first_id].add(second_id)
                else:
                    unordered[first_id].append(second_id)
                    unordered[second_id].append(first_id)

        by_id = {e.timeline_event_id: e for e in events}
        entries = tuple(
            ResolutionTimelineEntry(
                position=position,
                timeline_event_id=event_id,
                timestamp=by_id[event_id].timestamp,
                certainty=self._engine.temporal_descriptor(event_id).certainty.value,
                event_description=by_id[event_id].event_description,
                unordered_with_event_ids=tuple(unordered[event_id]),
            )
            for position, event_id in enumerate(_order_events(event_ids, earlier_than), start=1)
        )
        return entries, not any(unordered.values())


def _validate_resolution(engine: CaseEngine, resolution: CanonicalResolution) -> None:
    case = engine.case
    problems: list[str] = []
    if resolution.case_id != case.case_id:
        problems.append(f"case_id {resolution.case_id!r} does not match case {case.case_id!r}")
    if not case.has_suspect(resolution.culprit_suspect_id):
        problems.append(f"culprit_suspect_id {resolution.culprit_suspect_id!r} is not a suspect")
    problems.extend(
        f"essential_clue_ids contains unknown clue {clue_id!r}"
        for clue_id in resolution.essential_clue_ids
        if not case.has_clue(clue_id)
    )
    problems.extend(
        f"revealed_fact_ids contains unknown fact {fact_id!r}"
        for fact_id in resolution.revealed_fact_ids
        if not case.has_fact(fact_id)
    )
    if problems:
        raise ContractValidationError(
            f"Canonical resolution is not valid for case {case.case_id!r}.",
            details=tuple(problems),
            code="CANONICAL_RESOLUTION_INVALID",
        )


def _choose_verdict(
    culprit_correct: bool, motive_correct: bool, missing_essential: tuple[str, ...]
) -> AccusationVerdict:
    if not culprit_correct:
        return AccusationVerdict.WRONGFUL_ACCUSATION
    if motive_correct and not missing_essential:
        return AccusationVerdict.PERFECT_CONVICTION
    return AccusationVerdict.INCOMPLETE_CASE


def _calculate_score(
    culprit_correct: bool, motive_correct: bool, essential_found: int, essential_total: int
) -> int:
    """50 for the culprit, 25 for the motive, up to 25 for essential clues.

    Motive and clue points only count when the culprit is right, so a wrongful
    accusation always scores 0. The clue share is rounded down.
    """
    if not culprit_correct:
        return 0
    evidence_points = EVIDENCE_POINTS * essential_found // essential_total
    return SUSPECT_POINTS + (MOTIVE_POINTS if motive_correct else 0) + evidence_points


def _explain(verdict: AccusationVerdict, motive_correct: bool, missing_count: int) -> str:
    if verdict is AccusationVerdict.WRONGFUL_ACCUSATION:
        return "The accusation is incorrect: the person you accused is not the culprit."
    if verdict is AccusationVerdict.PERFECT_CONVICTION:
        return "You named the culprit, gave the motive and presented all the essential evidence."

    unmet = []
    if not motive_correct:
        unmet.append("The motive you gave does not match the motive established for this case.")
    if missing_count:
        unmet.append(f"{missing_count} essential piece(s) of evidence were not presented.")
    return "You named the culprit, but the case is incomplete. " + " ".join(unmet)


def _order_events(event_ids: list[str], earlier_than: dict[str, set[str]]) -> list[str]:
    """Stable topological sort: take the first remaining event whose predecessors are placed."""
    placed: list[str] = []
    placed_set: set[str] = set()
    remaining = list(event_ids)
    while remaining:
        next_id = next((i for i in remaining if earlier_than[i] <= placed_set), None)
        if next_id is None:
            raise ContractValidationError(
                "Timeline ordering contains a cycle.",
                details=tuple(remaining),
                code="TIMELINE_ORDER_CYCLE",
            )
        placed.append(next_id)
        placed_set.add(next_id)
        remaining.remove(next_id)
    return placed
