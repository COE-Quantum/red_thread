"""Cross-file consistency checks for a loaded case. Any ERROR stops the case from loading."""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from enum import Enum

from .loader import CaseData
from .temporal import parse_timestamp

__all__ = [
    "Severity",
    "ValidationIssue",
    "ValidationReport",
    "SUPPORTED_SCHEMA_VERSIONS",
    "validate_case_data",
]

SUPPORTED_SCHEMA_VERSIONS: frozenset[str] = frozenset({"1.0"})

# Entity IDs that must match a record, and prefixes allowed for people/things without one.
_RESERVED_ID_PREFIXES = frozenset({"suspect_", "victim_", "fact_", "clue_", "event_"})
_EXTERNAL_ID_PREFIXES = frozenset({"entity_", "object_", "location_", "player_"})


class Severity(str, Enum):
    ERROR = "ERROR"
    WARNING = "WARNING"


@dataclass(frozen=True, slots=True)
class ValidationIssue:
    severity: Severity
    code: str
    location: str
    message: str

    def format(self) -> str:
        return f"[{self.severity.value}] {self.code} @ {self.location}: {self.message}"


@dataclass(frozen=True, slots=True)
class ValidationReport:
    issues: tuple[ValidationIssue, ...]

    @property
    def errors(self) -> tuple[ValidationIssue, ...]:
        return tuple(i for i in self.issues if i.severity is Severity.ERROR)

    @property
    def is_valid(self) -> bool:
        return not self.errors


def _entity_id_problem(entity_id: str, suspect_ids: frozenset[str], victim_id: str) -> str | None:
    """Why ``entity_id`` is not a valid reference, or ``None`` when it is."""
    if entity_id in suspect_ids or entity_id == victim_id:
        return None
    marker = entity_id.split("_", 1)[0] + "_"
    if marker in _EXTERNAL_ID_PREFIXES:
        return None
    if marker in _RESERVED_ID_PREFIXES:
        return (
            f"{entity_id!r} uses the reserved prefix {marker!r} but does not "
            "match any registered record."
        )
    return (
        f"{entity_id!r} has an unrecognised prefix; it can be classified "
        "neither as a registered record nor as an external reference."
    )


def validate_case_data(data: CaseData) -> ValidationReport:
    """Validate ``data`` and return every issue found, in a deterministic order."""
    issues: list[ValidationIssue] = []

    def add(severity: Severity, code: str, location: str, message: str) -> None:
        issues.append(ValidationIssue(severity, code, location, message))

    case = data.case
    _check_collections(data, add)
    _check_victim(data, add)
    _check_schema_and_case_ids(data, add)

    suspect_ids = frozenset(case.suspect_ids)
    fact_ids = frozenset(f.fact_id for f in data.facts)

    def check_entity(entity_id: str, location: str) -> None:
        problem = _entity_id_problem(entity_id, suspect_ids, case.victim_id)
        if problem:
            add(Severity.ERROR, "INVALID_ENTITY_REFERENCE", location, problem)

    def check_fact_refs(related_fact_ids: tuple[str, ...], location: str) -> None:
        for fact_id in related_fact_ids:
            if fact_id not in fact_ids:
                add(
                    Severity.ERROR,
                    "UNKNOWN_FACT_REFERENCE",
                    location,
                    f"References fact {fact_id!r}, which does not exist.",
                )

    for fact in data.facts:
        for entity_id in fact.related_entity_ids:
            check_entity(entity_id, f"facts.json {fact.fact_id}.related_entity_ids")

    for clue in data.clues:
        location = f"clues.json {clue.clue_id}"
        if not clue.related_fact_ids:
            add(Severity.WARNING, "CLUE_WITHOUT_FACTS", location, "Clue references no facts.")
        check_fact_refs(clue.related_fact_ids, f"{location}.related_fact_ids")
        if clue.source_entity_id is not None:
            check_entity(clue.source_entity_id, f"{location}.source_entity_id")

    for event in data.timeline_events:
        location = f"timeline.json {event.timeline_event_id}"
        check_fact_refs(event.related_fact_ids, f"{location}.related_fact_ids")
        for entity_id in event.involved_entity_ids:
            check_entity(entity_id, f"{location}.involved_entity_ids")
        try:
            parse_timestamp(event.timestamp)
        except ValueError as exc:
            add(Severity.ERROR, "TIMESTAMP_INVALID", f"{location}.timestamp", str(exc))

    return ValidationReport(tuple(issues))


def _check_collections(data: CaseData, add) -> None:
    case = data.case
    specs = (
        ("suspect", "suspects.json", "suspect_id", data.suspects, case.suspect_ids),
        ("fact", "facts.json", "fact_id", data.facts, case.fact_ids),
        ("clue", "clues.json", "clue_id", data.clues, case.clue_ids),
        (
            "timeline event",
            "timeline.json",
            "timeline_event_id",
            data.timeline_events,
            case.timeline_event_ids,
        ),
    )
    owners: dict[str, list[str]] = {}
    for kind, filename, attr, records, listed in specs:
        ids = [getattr(r, attr) for r in records]
        if not records:
            add(Severity.ERROR, "EMPTY_COLLECTION", filename, f"No {kind} records were loaded.")

        for record_id, count in Counter(ids).items():
            if count > 1:
                add(
                    Severity.ERROR,
                    "DUPLICATE_ID",
                    filename,
                    f"{kind.capitalize()} ID {record_id!r} appears {count} times.",
                )

        record_set, listed_set = set(ids), set(listed)
        kind_ok = True
        for listed_id in listed:
            if listed_id not in record_set:
                kind_ok = False
                add(
                    Severity.ERROR,
                    "MISSING_RECORD",
                    "case.json",
                    f"Lists {kind} {listed_id!r} but {filename} has no such record.",
                )
        for record_id in dict.fromkeys(ids):
            if record_id not in listed_set:
                kind_ok = False
                add(
                    Severity.ERROR,
                    "RECORD_NOT_LISTED_IN_CASE",
                    filename,
                    f"{kind.capitalize()} {record_id!r} exists but is not listed in "
                    "case.json; it would otherwise be silently discarded.",
                )
        if kind_ok and len(ids) == len(set(ids)) and ids != list(listed):
            add(
                Severity.WARNING,
                "RECORD_ORDER_DIFFERS",
                filename,
                f"Record order differs from case.json; case.json order is used for "
                f"all {kind} queries.",
            )
        for record_id in dict.fromkeys(ids):
            owners.setdefault(record_id, []).append(kind)

    owners.setdefault(case.victim_id, []).append("victim")
    for record_id, kinds in owners.items():
        if len(kinds) > 1:
            add(
                Severity.ERROR,
                "DUPLICATE_ID",
                "case",
                f"ID {record_id!r} is used by more than one record type: {', '.join(kinds)}.",
            )


def _check_victim(data: CaseData, add) -> None:
    case = data.case
    if case.victim_id in case.suspect_ids:
        add(
            Severity.ERROR,
            "VICTIM_LISTED_AS_SUSPECT",
            "case.json",
            f"victim_id {case.victim_id!r} is also listed as a suspect.",
        )


def _check_schema_and_case_ids(data: CaseData, add) -> None:
    case = data.case
    versioned = [("case.json", case)]
    versioned += [(f"suspects.json {s.suspect_id}", s) for s in data.suspects]
    versioned += [(f"facts.json {f.fact_id}", f) for f in data.facts]
    versioned += [(f"clues.json {c.clue_id}", c) for c in data.clues]
    versioned += [(f"timeline.json {e.timeline_event_id}", e) for e in data.timeline_events]
    for location, record in versioned:
        if record.schema_version not in SUPPORTED_SCHEMA_VERSIONS:
            add(
                Severity.ERROR,
                "UNSUPPORTED_SCHEMA_VERSION",
                location,
                f"schema_version {record.schema_version!r} is not supported "
                f"(supported: {', '.join(sorted(SUPPORTED_SCHEMA_VERSIONS))}).",
            )
        if record is not case and hasattr(record, "case_id") and record.case_id != case.case_id:
            add(
                Severity.ERROR,
                "CASE_ID_MISMATCH",
                location,
                f"case_id {record.case_id!r} does not match case.json "
                f"case_id {case.case_id!r}.",
            )
