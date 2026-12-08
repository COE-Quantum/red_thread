"""Read-only, validated view of one case's data."""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path
from typing import Any

from shared.contracts.clue import Clue
from shared.contracts.errors import (
    ContractValidationError,
    PermissionDeniedError,
    ResourceNotFoundError,
)
from shared.contracts.fact import Fact
from shared.contracts.suspect import Suspect

from .loader import CaseData, load_case_data
from .temporal import TemporalDescriptor, parse_timestamp
from .timeline import TimelineEvent
from .validation import validate_case_data

__all__ = ["CaseEngine", "TESTIMONY_CLUE_TYPE"]

#: ``Clue.clue_type`` value that marks a clue as someone's statement.
TESTIMONY_CLUE_TYPE = "witness_statement"


class CaseEngine:
    """Use :meth:`load` (or :meth:`from_case_data`) to obtain an instance.

    Records are kept in ``case.json`` order. The engine refuses attribute assignment.
    """

    __slots__ = (
        "case", "_suspects", "_facts", "_clues", "_events", "_clues_by_fact", "_descriptors",
    )

    def __init__(self, data: CaseData) -> None:
        case = data.case
        suspects = {s.suspect_id: s for s in data.suspects}
        facts = {f.fact_id: f for f in data.facts}
        clues = {c.clue_id: c for c in data.clues}
        events = {e.timeline_event_id: e for e in data.timeline_events}
        # Re-key every mapping in canonical (case.json) order.
        init = {
            "case": case,
            "_suspects": {i: suspects[i] for i in case.suspect_ids},
            "_facts": {i: facts[i] for i in case.fact_ids},
            "_clues": {i: clues[i] for i in case.clue_ids},
            "_events": {i: events[i] for i in case.timeline_event_ids},
        }
        clues_by_fact: dict[str, list[Clue]] = {f: [] for f in init["_facts"]}
        for clue in init["_clues"].values():
            for fact_id in clue.related_fact_ids:
                clues_by_fact[fact_id].append(clue)
        init["_clues_by_fact"] = {k: tuple(v) for k, v in clues_by_fact.items()}
        init["_descriptors"] = {
            i: parse_timestamp(e.timestamp) for i, e in init["_events"].items()
        }
        for name, value in init.items():
            object.__setattr__(self, name, value)

    def __setattr__(self, name: str, value: object) -> None:
        raise PermissionDeniedError(
            "CaseEngine is read-only.",
            details=(f"attempted to set {name!r}",),
            code="CASE_ENGINE_READ_ONLY",
        )

    def __repr__(self) -> str:
        return (
            f"CaseEngine(case_id={self.case_id!r}, suspects={len(self._suspects)}, "
            f"facts={len(self._facts)}, clues={len(self._clues)}, "
            f"timeline_events={len(self._events)})"
        )

    # ------------------------------------------------------------------ loading

    @classmethod
    def load(cls, case_id: str = "case_001", data_root: Path | str | None = None) -> CaseEngine:
        """Load, validate and freeze a case from disk."""
        data = load_case_data(case_id, data_root)
        if data.case.case_id != case_id:
            raise ContractValidationError(
                f"Requested case {case_id!r} but case.json declares {data.case.case_id!r}.",
                code="CASE_ID_MISMATCH",
            )
        return cls.from_case_data(data)

    @classmethod
    def from_case_data(cls, data: CaseData) -> CaseEngine:
        """Validate already-parsed data and freeze it. Raises if it has any ERROR."""
        report = validate_case_data(data)
        if not report.is_valid:
            raise ContractValidationError(
                f"Case data for {data.case.case_id!r} failed validation "
                f"with {len(report.errors)} error(s).",
                details=tuple(issue.format() for issue in report.errors),
                code="CASE_DATA_INVALID",
            )
        return cls(data)

    # ------------------------------------------------------------------ queries

    @property
    def case_id(self) -> str:
        return self.case.case_id

    @property
    def victim_id(self) -> str:
        return self.case.victim_id

    def get_suspect(self, suspect_id: str) -> Suspect:
        return self._lookup(self._suspects, "suspect", suspect_id)

    def get_fact(self, fact_id: str) -> Fact:
        return self._lookup(self._facts, "fact", fact_id)

    def get_clue(self, clue_id: str) -> Clue:
        return self._lookup(self._clues, "clue", clue_id)

    def get_timeline_event(self, event_id: str) -> TimelineEvent:
        return self._lookup(self._events, "timeline event", event_id)

    def list_suspects(self) -> tuple[Suspect, ...]:
        return tuple(self._suspects.values())

    def list_facts(self) -> tuple[Fact, ...]:
        return tuple(self._facts.values())

    def list_clues(self) -> tuple[Clue, ...]:
        return tuple(self._clues.values())

    def list_timeline_events(self) -> tuple[TimelineEvent, ...]:
        """Events in ``case.json`` order. This is *declared* order, NOT a chronology."""
        return tuple(self._events.values())

    def clues_for_fact(self, fact_id: str) -> tuple[Clue, ...]:
        """Clues whose ``related_fact_ids`` contain ``fact_id``."""
        self.get_fact(fact_id)
        return self._clues_by_fact[fact_id]

    def temporal_descriptor(self, event_id: str) -> TemporalDescriptor:
        """Timestamp text and certainty tag of a timeline event."""
        self.get_timeline_event(event_id)
        return self._descriptors[event_id]

    def _lookup(self, mapping: Mapping[str, Any], kind: str, record_id: str) -> Any:
        try:
            return mapping[record_id]
        except (KeyError, TypeError):
            raise ResourceNotFoundError(
                f"Unknown {kind} id: {record_id!r}.",
                details=(f"case_id={self.case_id}",),
            ) from None
