from __future__ import annotations

from dataclasses import dataclass

from ._validation import require_id_tuple, require_string

__all__ = ["Case"]


@dataclass(frozen=True, slots=True)
class Case:
    case_id: str
    title: str
    description: str
    victim_id: str
    suspect_ids: tuple[str, ...]
    fact_ids: tuple[str, ...]
    clue_ids: tuple[str, ...]
    timeline_event_ids: tuple[str, ...]
    schema_version: str = "1.0"

    def __post_init__(self) -> None:
        for name in ("case_id", "title", "description", "victim_id", "schema_version"):
            require_string(name, getattr(self, name))
        for name in ("suspect_ids", "fact_ids", "clue_ids", "timeline_event_ids"):
            require_id_tuple(name, getattr(self, name), non_empty=True)

    def has_suspect(self, suspect_id: str) -> bool:
        return suspect_id in self.suspect_ids

    def has_fact(self, fact_id: str) -> bool:
        return fact_id in self.fact_ids

    def has_clue(self, clue_id: str) -> bool:
        return clue_id in self.clue_ids
