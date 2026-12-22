"""Deterministic accusation evaluation against a case's ``resolution.json``.

    engine = CaseEngine.load("case_001")
    evaluator = AccusationEvaluator.from_engine(engine)
    debrief = evaluator.evaluate(Accusation("suspect_003", "motive_x", ("clue_020",)))

The verdict depends only on case data: no model output, no randomness.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from shared.contracts._validation import reject_duplicate_keys
from shared.contracts.accusation import (
    MAX_SCORE,
    Accusation,
    AccusationVerdict,
    CanonicalResolution,
    MotiveOption,
    ResolutionDebrief,
    ResolutionFact,
    ResolutionTimelineEntry,
)
from shared.contracts.errors import ContractValidationError, ResourceNotFoundError

from .engine import CaseEngine
from .loader import DEFAULT_DATA_ROOT

__all__ = [
    "RESOLUTION_FILE",
    "SUSPECT_POINTS",
    "MOTIVE_POINTS",
    "EVIDENCE_POINTS",
    "AccusationEvaluator",
    "load_canonical_resolution",
    "resolution_from_dict",
]

#: Per-case file holding the authored answer to the case.
RESOLUTION_FILE = "resolution.json"

# Score: 40 + 30 + 30 = 100. Motive and evidence points are only earned once the
# right suspect is named, so a wrongful accusation always scores 0.
SUSPECT_POINTS = 40
MOTIVE_POINTS = 30
EVIDENCE_POINTS = 30

_RESOLUTION_KEYS: frozenset[str] = frozenset(
    {
        "case_id",
        "culprit_suspect_id",
        "motive_options",
        "accepted_motive_ids",
        "essential_clue_ids",
        "revealed_fact_ids",
        "schema_version",
    }
)
_REQUIRED_KEYS: tuple[str, ...] = (
    "case_id",
    "culprit_suspect_id",
    "motive_options",
    "accepted_motive_ids",
    "essential_clue_ids",
)
_TUPLE_KEYS: tuple[str, ...] = ("accepted_motive_ids", "essential_clue_ids", "revealed_fact_ids")
_MOTIVE_KEYS: frozenset[str] = frozenset({"motive_id", "text"})


# ---------------------------------------------------------------- loading


def load_canonical_resolution(
    engine: CaseEngine, data_root: Path | str | None = None
) -> CanonicalResolution:
    """Read ``resolution.json`` for ``engine``'s case and check it against the case."""
    root = Path(data_root) if data_root is not None else DEFAULT_DATA_ROOT
    path = root / engine.case_id / RESOLUTION_FILE
    if not path.is_file():
        raise ResourceNotFoundError(
            f"{RESOLUTION_FILE} not found for case {engine.case_id!r}.",
            details=(str(path),),
            code="CANONICAL_RESOLUTION_MISSING",
        )
    try:
        raw = json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=reject_duplicate_keys)
    except (OSError, ValueError) as exc:  # JSONDecodeError and UnicodeDecodeError are ValueErrors
        raise ContractValidationError(
            f"{RESOLUTION_FILE} could not be parsed as JSON.",
            details=(str(exc),),
            code="CANONICAL_RESOLUTION_INVALID",
        ) from exc
    resolution = resolution_from_dict(raw)
    _check_against_case(resolution, engine)
    return resolution


def resolution_from_dict(data: object) -> CanonicalResolution:
    """Build a resolution from parsed JSON, rejecting unknown or missing fields."""
    if not isinstance(data, dict):
        raise _invalid((f"expected a JSON object, got {type(data).__name__}.",))
    problems: list[str] = []
    unknown = sorted(str(key) for key in data if key not in _RESOLUTION_KEYS)
    missing = [key for key in _REQUIRED_KEYS if key not in data]
    if unknown:
        problems.append(f"unknown field(s): {', '.join(unknown)}.")
    if missing:
        problems.append(f"missing field(s): {', '.join(missing)}.")
    if problems:
        raise _invalid(tuple(problems))

    options = _parse_motive_options(data["motive_options"], problems)
    kwargs: dict[str, Any] = {
        key: tuple(value) if key in _TUPLE_KEYS and isinstance(value, list) else value
        for key, value in data.items()
        if key != "motive_options"
    }
    if problems:
        raise _invalid(tuple(problems))
    try:
        return CanonicalResolution(motive_options=options, **kwargs)
    except (TypeError, ValueError) as exc:
        raise _invalid((str(exc),)) from exc


def _parse_motive_options(raw: object, problems: list[str]) -> tuple[MotiveOption, ...]:
    if not isinstance(raw, list):
        problems.append(f"'motive_options' must be an array, got {type(raw).__name__}.")
        return ()
    options: list[MotiveOption] = []
    for index, record in enumerate(raw):
        location = f"motive_options[{index}]"
        if not isinstance(record, dict) or set(record) != _MOTIVE_KEYS:
            problems.append(f"{location}: expected an object with exactly 'motive_id' and 'text'.")
            continue
        try:
            options.append(MotiveOption(**record))
        except (TypeError, ValueError) as exc:
            problems.append(f"{location}: {exc}")
    return tuple(options)


def _check_against_case(resolution: CanonicalResolution, engine: CaseEngine) -> None:
    """Every ID the resolution mentions must exist in the case."""
    case = engine.case
    problems: list[str] = []
    if resolution.case_id != engine.case_id:
        problems.append(f"case_id {resolution.case_id!r} does not match {engine.case_id!r}.")
    # The Puppeteer is an accusation target, not an interviewable NPC.
    external_targets = {"entity_puppeteer"} if engine.case_id == "case_001" else set()
    if not case.has_suspect(resolution.culprit_suspect_id) and resolution.culprit_suspect_id not in external_targets:
        problems.append(f"culprit_suspect_id {resolution.culprit_suspect_id!r} is not an accusation target.")
    for clue_id in resolution.essential_clue_ids:
        if not case.has_clue(clue_id):
            problems.append(f"essential_clue_ids: unknown clue {clue_id!r}.")
    for fact_id in resolution.revealed_fact_ids:
        if not case.has_fact(fact_id):
            problems.append(f"revealed_fact_ids: unknown fact {fact_id!r}.")
    if problems:
        raise _invalid(tuple(problems))


def _invalid(details: tuple[str, ...]) -> ContractValidationError:
    return ContractValidationError(
        f"{RESOLUTION_FILE} does not conform to the resolution contract.",
        details=details,
        code="CANONICAL_RESOLUTION_INVALID",
    )


# ---------------------------------------------------------------- evaluation


class AccusationEvaluator:
    """Compares an :class:`Accusation` with the case's canonical resolution."""

    __slots__ = ("_engine", "_resolution")

    def __init__(self, engine: CaseEngine, resolution: CanonicalResolution) -> None:
        _check_against_case(resolution, engine)
        self._engine = engine
        self._resolution = resolution

    @classmethod
    def from_engine(
        cls, engine: CaseEngine, data_root: Path | str | None = None
    ) -> AccusationEvaluator:
        """Load the case's ``resolution.json`` for ``engine``."""
        return cls(engine, load_canonical_resolution(engine, data_root))

    def motive_options(self) -> tuple[MotiveOption, ...]:
        """Motives the player may choose from. Says nothing about which are correct."""
        return self._resolution.motive_options

    def evaluate(self, accusation: Accusation) -> ResolutionDebrief:
        """Raise on unknown IDs or repeated clues; otherwise return the debrief."""
        self._check_accusation(accusation)
        resolution = self._resolution

        culprit_correct = accusation.suspect_id == resolution.culprit_suspect_id
        motive_correct = accusation.motive_id in resolution.accepted_motive_ids
        submitted = set(accusation.supporting_clue_ids)
        submitted_essential = tuple(c for c in resolution.essential_clue_ids if c in submitted)
        missing_essential = tuple(c for c in resolution.essential_clue_ids if c not in submitted)

        verdict = _verdict(culprit_correct, motive_correct, missing_essential)
        return ResolutionDebrief(
            case_id=self._engine.case_id,
            verdict=verdict,
            score=_score(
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
            explanation=_explain(verdict, motive_correct, missing_essential, resolution),
            timeline=self._build_timeline(),
            revealed_facts=self._build_revealed_facts(),
        )

    def _check_accusation(self, accusation: Accusation) -> None:
        # Keep the external target selectable without adding a fourth interview.
        if not (self._engine.case_id == "case_001" and accusation.suspect_id == "entity_puppeteer"):
            self._engine.get_suspect(accusation.suspect_id)
        if accusation.motive_id not in {m.motive_id for m in self._resolution.motive_options}:
            raise ResourceNotFoundError(
                f"Unknown motive id: {accusation.motive_id!r}.",
                details=(f"case_id={self._engine.case_id}",),
            )
        repeated = _repeated(accusation.supporting_clue_ids)
        if repeated:
            raise ContractValidationError(
                "Each supporting clue may only be listed once.",
                details=tuple(f"repeated clue id: {clue_id}" for clue_id in repeated),
                code="DUPLICATE_ACCUSATION_CLUE",
            )
        for clue_id in accusation.supporting_clue_ids:
            self._engine.get_clue(clue_id)

    def _build_timeline(self) -> tuple[ResolutionTimelineEntry, ...]:
        """All events in declared order. The data gives certainty, not a chronology."""
        entries: list[ResolutionTimelineEntry] = []
        for event in self._engine.list_timeline_events():
            descriptor = self._engine.temporal_descriptor(event.timeline_event_id)
            entries.append(
                ResolutionTimelineEntry(
                    timeline_event_id=event.timeline_event_id,
                    timestamp=descriptor.text,
                    certainty=descriptor.certainty.value,
                    event_description=event.event_description,
                    involved_entity_ids=event.involved_entity_ids,
                    related_fact_ids=event.related_fact_ids,
                )
            )
        return tuple(entries)

    def _build_revealed_facts(self) -> tuple[ResolutionFact, ...]:
        facts = (self._engine.get_fact(i) for i in self._resolution.revealed_fact_ids)
        return tuple(ResolutionFact(fact.fact_id, fact.statement) for fact in facts)


def _repeated(ids: tuple[str, ...]) -> tuple[str, ...]:
    """IDs that appear more than once, each listed once, in order of first repeat."""
    seen: set[str] = set()
    repeated: dict[str, None] = {}
    for item in ids:
        if item in seen:
            repeated[item] = None
        seen.add(item)
    return tuple(repeated)


def _verdict(
    culprit_correct: bool, motive_correct: bool, missing_essential: tuple[str, ...]
) -> AccusationVerdict:
    if not culprit_correct:
        return AccusationVerdict.WRONGFUL_ACCUSATION
    if motive_correct and not missing_essential:
        return AccusationVerdict.PERFECT_CONVICTION
    return AccusationVerdict.INCOMPLETE_CASE


def _score(culprit_correct: bool, motive_correct: bool, submitted: int, essential: int) -> int:
    if not culprit_correct:
        return 0
    score = SUSPECT_POINTS
    if motive_correct:
        score += MOTIVE_POINTS
    return score + EVIDENCE_POINTS * submitted // essential


def _explain(
    verdict: AccusationVerdict,
    motive_correct: bool,
    missing_essential: tuple[str, ...],
    resolution: CanonicalResolution,
) -> str:
    if verdict is AccusationVerdict.WRONGFUL_ACCUSATION:
        return "Your accusation is incorrect: the person you accused is not the culprit."
    if verdict is AccusationVerdict.PERFECT_CONVICTION:
        return (
            "You named the culprit, chose a motive the case supports and presented "
            "all of the essential evidence."
        )
    gaps: list[str] = []
    if not motive_correct:
        gaps.append("the motive you chose is not supported by the case")
    if missing_essential:
        total = len(resolution.essential_clue_ids)
        gaps.append(f"{len(missing_essential)} of {total} essential pieces of evidence are missing")
    return f"You named the culprit, but the case is incomplete: {' and '.join(gaps)}."
