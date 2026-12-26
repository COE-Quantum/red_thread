"""Suspect behaviour profiles (RT-024-02): how each suspect acts under questioning.

``case_data/<case_id>/behaviour_profiles.json`` adds to ``suspects.json`` (who the suspect is)
how they carry themselves, what pressure does to them, how they dodge a question and which
subjects make them react. Profiles shape tone only. They never authorize facts, and their text
must not contain any: everything except ``keywords`` and ``baseline_expression`` is shown to
the model on turns where the underlying facts may still be locked.
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, fields
from pathlib import Path
from types import MappingProxyType
from typing import Any

from shared.contracts._validation import reject_duplicate_keys, require_id_tuple, require_string
from shared.contracts.errors import ContractValidationError

from .prompt_synthesizer import DEFAULT_CASE_DATA_DIR

__all__ = [
    "BEHAVIOUR_FILE", "EXPRESSIONS", "BehaviourProfile", "SensitiveTopic",
    "load_behaviour_profiles",
]

BEHAVIOUR_FILE = "behaviour_profiles.json"

#: Every expression a suspect can show. A closed list, so a UI can map each one to a portrait.
EXPRESSIONS: tuple[str, ...] = (
    "neutral", "guarded", "defensive", "frightened", "controlled", "sarcastic", "evasive",
)


@dataclass(frozen=True, slots=True)
class SensitiveTopic:
    """A subject that changes how the suspect behaves when the detective raises it.

    ``keywords`` are whole words or phrases looked for in the detective's question.
    """

    topic: str
    keywords: tuple[str, ...]
    behaviour: str

    def __post_init__(self) -> None:
        for name in ("topic", "behaviour"):
            require_string(name, getattr(self, name))
        require_id_tuple("keywords", self.keywords, non_empty=True)

    def matches(self, question: str) -> bool:
        text = question.replace("\u2019", "'")
        return any(
            re.search(rf"(?<!\w){re.escape(word)}(?!\w)", text, re.IGNORECASE)
            for word in self.keywords
        )


@dataclass(frozen=True, slots=True)
class BehaviourProfile:
    """How one suspect behaves in the interrogation room."""

    suspect_id: str
    baseline_expression: str
    demeanour: str
    under_pressure: str
    when_evading: str
    sensitive_topics: tuple[SensitiveTopic, ...] = ()
    schema_version: str = "1.0"

    def __post_init__(self) -> None:
        for name in ("suspect_id", "demeanour", "under_pressure", "when_evading", "schema_version"):
            require_string(name, getattr(self, name))
        if self.baseline_expression not in EXPRESSIONS:
            raise ValueError(
                f"'baseline_expression' must be one of {list(EXPRESSIONS)}, "
                f"got {self.baseline_expression!r}."
            )
        topics = [t.topic for t in self.sensitive_topics]
        if len(set(topics)) != len(topics):
            raise ValueError("'sensitive_topics' contains a duplicate topic.")

    def topic_for(self, question: str) -> SensitiveTopic | None:
        """The first sensitive topic (in file order) the question touches, if any."""
        return next((t for t in self.sensitive_topics if t.matches(question)), None)


def load_behaviour_profiles(
    case_id: str, suspect_ids: Iterable[str], data_root: Path | str | None = None
) -> Mapping[str, BehaviourProfile]:
    """Load the case's profiles by suspect ID; empty when the case has no profile file.

    A file that exists must be valid and cover exactly ``suspect_ids``, else
    ``ContractValidationError`` (``BEHAVIOUR_PROFILES_INVALID``) lists every problem.
    """
    root = DEFAULT_CASE_DATA_DIR if data_root is None else Path(data_root)
    path = root / case_id / BEHAVIOUR_FILE
    if not path.is_file():
        return MappingProxyType({})
    try:
        raw = json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=reject_duplicate_keys)
    except (OSError, ValueError) as exc:
        raise _invalid(case_id, (f"not readable as JSON: {exc}",)) from exc
    if not isinstance(raw, list):
        raise _invalid(case_id, ("expected a JSON array.",))

    problems: list[str] = []
    profiles: dict[str, BehaviourProfile] = {}
    for index, record in enumerate(raw):
        where = f"[{index}]"
        try:
            profile = _build_profile(record)
        except (TypeError, ValueError) as exc:
            problems.append(f"{where}: {exc}")
            continue
        if profile.suspect_id in profiles:
            problems.append(f"{where}: duplicate suspect_id {profile.suspect_id!r}.")
        profiles[profile.suspect_id] = profile

    expected = set(suspect_ids)
    problems += [f"unknown suspect_id {s!r}." for s in sorted(set(profiles) - expected)]
    problems += [f"no valid profile for suspect {s!r}." for s in sorted(expected - set(profiles))]
    if problems:
        raise _invalid(case_id, tuple(problems))
    return MappingProxyType(profiles)


def _build_profile(record: Any) -> BehaviourProfile:
    values = _checked(BehaviourProfile, record)
    topics = values.get("sensitive_topics", [])
    if not isinstance(topics, list):
        raise TypeError("'sensitive_topics' must be a JSON array.")
    built = []
    for topic in topics:
        entry = _checked(SensitiveTopic, topic)
        if isinstance(entry["keywords"], list):
            entry["keywords"] = tuple(entry["keywords"])
        built.append(SensitiveTopic(**entry))
    values["sensitive_topics"] = tuple(built)
    return BehaviourProfile(**values)


def _checked(cls: type, record: Any) -> dict[str, Any]:
    """``record`` as constructor arguments, refusing unknown and missing fields."""
    if not isinstance(record, dict):
        raise TypeError(f"{cls.__name__} must be a JSON object.")
    optional = {"sensitive_topics", "schema_version"}
    names = {f.name for f in fields(cls)}
    unknown = sorted(set(record) - names)
    missing = sorted(names - optional - set(record))
    if unknown or missing:
        raise ValueError(f"{cls.__name__}: unknown fields {unknown}, missing fields {missing}.")
    return dict(record)


def _invalid(case_id: str, problems: tuple[str, ...]) -> ContractValidationError:
    return ContractValidationError(
        f"{BEHAVIOUR_FILE} is not valid for case {case_id!r}.",
        details=problems,
        code="BEHAVIOUR_PROFILES_INVALID",
    )
