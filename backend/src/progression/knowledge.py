from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from types import MappingProxyType
from typing import Any

from shared.contracts._validation import reject_duplicate_keys, require_id_tuple, require_string
from shared.contracts.errors import ContractValidationError, ResourceNotFoundError
from src.case_engine import CaseEngine
from src.case_engine.loader import DEFAULT_DATA_ROOT

from .evidence_reactions import EvidenceReaction

__all__ = ["NpcKnowledge", "NPC_KNOWLEDGE_FILE", "load_npc_knowledge"]

NPC_KNOWLEDGE_FILE = "npc_knowledge.json"

_ALLOWED_KEYS: frozenset[str] = frozenset(
    {
        "suspect_id",
        "known_fact_ids",
        "unknown_fact_ids",
        "secret_fact_ids",
        "knowledge_notes",
        "evidence_reactions",
        "schema_version",
    }
)


@dataclass(frozen=True, slots=True)
class NpcKnowledge:
    """What one suspect knows, does not know and conceals (from the case data)."""

    suspect_id: str
    known_fact_ids: tuple[str, ...]
    unknown_fact_ids: tuple[str, ...]
    secret_fact_ids: tuple[str, ...]
    knowledge_notes: str = ""
    evidence_reactions: tuple[EvidenceReaction, ...] = ()
    schema_version: str = "1.0"

    def __post_init__(self) -> None:
        for name in ("suspect_id", "schema_version"):
            require_string(name, getattr(self, name))
        if not isinstance(self.knowledge_notes, str):
            raise TypeError(
                "'knowledge_notes' must be a str, "
                f"got {type(self.knowledge_notes).__name__}."
            )
        for name in ("known_fact_ids", "unknown_fact_ids", "secret_fact_ids"):
            require_id_tuple(name, getattr(self, name))
        if not isinstance(self.evidence_reactions, tuple):
            raise TypeError(
                "'evidence_reactions' must be a tuple, "
                f"got {type(self.evidence_reactions).__name__}."
            )
        for index, reaction in enumerate(self.evidence_reactions):
            if not isinstance(reaction, EvidenceReaction):
                raise TypeError(
                    f"'evidence_reactions[{index}]' must be an EvidenceReaction, "
                    f"got {type(reaction).__name__}."
                )

        known = set(self.known_fact_ids)
        unknown = set(self.unknown_fact_ids)
        secret = set(self.secret_fact_ids)
        overlaps = sorted((known & unknown) | (known & secret) | (unknown & secret))
        if overlaps:
            raise ValueError(
                f"fact IDs appear in more than one knowledge list for "
                f"{self.suspect_id!r}: {', '.join(overlaps)}."
            )

    @property
    def permitted_fact_ids(self) -> frozenset[str]:
        """Facts the suspect may ever speak about: known plus secret."""
        return frozenset(self.known_fact_ids) | frozenset(self.secret_fact_ids)


def load_npc_knowledge(
    engine: CaseEngine, data_root: Path | str | None = None
) -> Mapping[str, NpcKnowledge]:
    """Load ``npc_knowledge.json`` and validate it against the loaded case."""
    root = Path(data_root) if data_root is not None else DEFAULT_DATA_ROOT
    path = root / engine.case_id / NPC_KNOWLEDGE_FILE
    if not path.is_file():
        raise ResourceNotFoundError(
            f"NPC knowledge file not found for {engine.case_id!r}.",
            details=(str(path),),
            code="NPC_KNOWLEDGE_MISSING",
        )
    try:
        raw = json.loads(
            path.read_text(encoding="utf-8"), object_pairs_hook=reject_duplicate_keys
        )
    except (OSError, ValueError) as exc:
        raise ContractValidationError(
            f"{NPC_KNOWLEDGE_FILE} could not be parsed as JSON.",
            details=(str(exc),),
            code="NPC_KNOWLEDGE_INVALID",
        ) from exc
    if not isinstance(raw, list):
        raise ContractValidationError(
            f"{NPC_KNOWLEDGE_FILE} must contain a JSON array.",
            details=(f"Got {type(raw).__name__}.",),
            code="NPC_KNOWLEDGE_INVALID",
        )

    problems: list[str] = []
    result: dict[str, NpcKnowledge] = {}
    for index, record in enumerate(raw):
        entry = _build_entry(record, index, problems)
        if entry is None:
            continue
        if entry.suspect_id in result:
            problems.append(f"{NPC_KNOWLEDGE_FILE}[{index}]: duplicate suspect_id.")
            continue
        result[entry.suspect_id] = entry

    case = engine.case
    for entry in result.values():
        if not case.has_suspect(entry.suspect_id):
            problems.append(f"unknown suspect_id {entry.suspect_id!r}.")
        for field_name in ("known_fact_ids", "unknown_fact_ids", "secret_fact_ids"):
            for fact_id in getattr(entry, field_name):
                if not case.has_fact(fact_id):
                    problems.append(
                        f"{entry.suspect_id}.{field_name}: unknown fact {fact_id!r}."
                    )
    for suspect_id in case.suspect_ids:
        if suspect_id not in result:
            problems.append(f"no knowledge entry for suspect {suspect_id!r}.")

    if problems:
        raise ContractValidationError(
            f"{NPC_KNOWLEDGE_FILE} does not match case {engine.case_id!r}.",
            details=tuple(problems),
            code="NPC_KNOWLEDGE_INVALID",
        )
    return MappingProxyType(result)


def _build_entry(
    record: Any, index: int, problems: list[str]
) -> NpcKnowledge | None:
    location = f"{NPC_KNOWLEDGE_FILE}[{index}]"
    if not isinstance(record, dict):
        problems.append(f"{location}: expected a JSON object.")
        return None
    unknown_keys = sorted(str(k) for k in record if k not in _ALLOWED_KEYS)
    required = ("suspect_id", "known_fact_ids", "unknown_fact_ids", "secret_fact_ids")
    missing = [k for k in required if k not in record]
    if unknown_keys:
        problems.append(f"{location}: unknown field(s): {', '.join(unknown_keys)}.")
    if missing:
        problems.append(f"{location}: missing field(s): {', '.join(missing)}.")
    if unknown_keys or missing:
        return None
    kwargs: dict[str, Any] = {}
    for key, value in record.items():
        kwargs[key] = tuple(value) if isinstance(value, list) else value
    try:
        reactions = record.get("evidence_reactions", [])
        if not isinstance(reactions, list):
            raise TypeError("'evidence_reactions' must be a JSON array.")
        kwargs["evidence_reactions"] = tuple(
            EvidenceReaction.from_dict(item, f"{location}.evidence_reactions[{i}]")
            for i, item in enumerate(reactions)
        )
        return NpcKnowledge(**kwargs)
    except (TypeError, ValueError) as exc:
        problems.append(f"{location}: {exc}")
        return None
