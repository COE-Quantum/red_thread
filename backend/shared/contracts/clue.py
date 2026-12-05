from __future__ import annotations

import math
from dataclasses import dataclass

from ._validation import require_id_tuple, require_optional_string, require_string

__all__ = ["Clue"]


@dataclass(frozen=True, slots=True)
class Clue:
    clue_id: str
    case_id: str
    title: str
    description: str
    clue_type: str
    source: str
    related_fact_ids: tuple[str, ...] = ()
    source_entity_id: str | None = None
    reliability: float = 1.0
    schema_version: str = "1.0"

    def __post_init__(self) -> None:
        for name in (
            "clue_id", "case_id", "title", "description", "clue_type", "source", "schema_version",
        ):
            require_string(name, getattr(self, name))
        require_id_tuple("related_fact_ids", self.related_fact_ids)
        require_optional_string("source_entity_id", self.source_entity_id)

        value = self.reliability
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise TypeError(f"'reliability' must be a float, got {type(value).__name__}.")
        if math.isnan(value) or not 0.0 <= value <= 1.0:
            raise ValueError(f"'reliability' must be between 0.0 and 1.0 inclusive, got {value}.")
