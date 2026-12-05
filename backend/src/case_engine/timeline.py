

from __future__ import annotations

from dataclasses import dataclass

from shared.contracts._validation import require_id_tuple, require_string

__all__ = ["TimelineEvent"]


@dataclass(frozen=True, slots=True)
class TimelineEvent:
    timeline_event_id: str
    case_id: str
    timestamp: str
    event_description: str
    involved_entity_ids: tuple[str, ...] = ()
    related_fact_ids: tuple[str, ...] = ()
    schema_version: str = "1.0"

    def __post_init__(self) -> None:
        """Validate all fields after initialization."""
        for field_name in (
            "timeline_event_id",
            "case_id",
            "timestamp",
            "event_description",
            "schema_version",
        ):
            require_string(field_name, getattr(self, field_name))

        # An empty ``involved_entity_ids`` is legal: event_010 records that the
        # identities of the people involved are not established.
        require_id_tuple("involved_entity_ids", self.involved_entity_ids)
        require_id_tuple("related_fact_ids", self.related_fact_ids)

