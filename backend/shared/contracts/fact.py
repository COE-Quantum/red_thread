from __future__ import annotations

from dataclasses import dataclass

from ._validation import require_id_tuple, require_string

__all__ = ["Fact"]


@dataclass(frozen=True, slots=True)
class Fact:
    fact_id: str
    case_id: str
    statement: str
    category: str
    importance: str
    related_entity_ids: tuple[str, ...] = ()
    schema_version: str = "1.0"

    def __post_init__(self) -> None:
        for name in ("fact_id", "case_id", "statement", "category", "importance", "schema_version"):
            require_string(name, getattr(self, name))
        require_id_tuple("related_entity_ids", self.related_entity_ids)
