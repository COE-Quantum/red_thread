
"""Deterministic matching for authored suspect questions."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any


ALLOWED_SUSPECTS = {
    "suspect_001",
    "suspect_002",
    "suspect_003",
}

ALLOWED_STAGES = {
    "stage_1",
    "stage_2",
    "stage_3",
    "stage_4",
    "stage_5",
}

CLUE_ID_PATTERN = re.compile(
    r"clue_0(?:0[1-9]|1[0-9]|2[0-8])"
)
FACT_ID_PATTERN = re.compile(r"fact_[0-9]{3}")
_STOP_WORDS = frozenset(
    "a an and are at be did do does for from he her him his i in is it me of on or "
    "please tell that the them they this to was were what when where who why you your".split()
)


def normalize_question(value: str) -> str:
    """Normalize text for deterministic phrase matching."""
    return " ".join(re.findall(r"[a-z0-9]+", value.lower()))


def load_question_catalogue(
    path: Path,
    *,
    suspect_ids: set[str] | frozenset[str] | None = None,
    clue_ids: set[str] | frozenset[str] | None = None,
    fact_ids: set[str] | frozenset[str] | None = None,
) -> dict[str, Any]:
    """Load and validate the authored question catalogue."""
    with path.open("r", encoding="utf-8") as file:
        data = json.load(file)

    validate_question_catalogue(
        data,
        suspect_ids=suspect_ids,
        clue_ids=clue_ids,
        valid_fact_ids=fact_ids,
    )

    return data


def match_question(
    message: str,
    suspect_id: str,
    catalogue: dict[str, Any],
) -> dict[str, Any] | None:
    """Return an authored question only when exactly one phrase matches."""
    normalized_message = normalize_question(message)

    if not normalized_message:
        return None

    exact = [q for q in catalogue["questions"] if q["suspect_id"] == suspect_id and any(normalize_question(p) == normalized_message for p in q["example_phrasings"])]
    if exact:
        return exact[0] if len(exact) == 1 else None

    matches = []

    for question in catalogue["questions"]:
        if question["suspect_id"] != suspect_id:
            continue

        for phrase in question["example_phrasings"]:
            normalized_phrase = normalize_question(phrase)

            phrase_tokens = _meaningful_tokens(normalized_phrase)
            message_tokens = _meaningful_tokens(normalized_message)
            overlap = len(phrase_tokens & message_tokens)
            # Exact authored phrases remain strongest. For paraphrases, require
            # multiple shared content words and a substantial phrase overlap.
            if normalized_phrase and (
                normalized_phrase in normalized_message
                or (
                    len(phrase_tokens) >= 2
                    and overlap >= 2
                    and overlap / len(phrase_tokens) >= 0.6
                )
            ):
                matches.append(question)
                break

    # Ambiguous matches must not unlock information.
    if len(matches) != 1:
        return None

    return matches[0]


def _meaningful_tokens(value: str) -> set[str]:
    return {token for token in value.split() if token not in _STOP_WORDS}


def validate_question_catalogue(
    catalogue: dict[str, Any],
    *,
    suspect_ids: set[str] | frozenset[str] | None = None,
    clue_ids: set[str] | frozenset[str] | None = None,
    valid_fact_ids: set[str] | frozenset[str] | None = None,
) -> None:
    """Validate authored question mappings for Sprint 4 scope."""
    if not isinstance(catalogue, dict):
        raise ValueError("Invalid question catalogue structure.")

    if catalogue.get("case_id") != "case_001":
        raise ValueError("Invalid question catalogue case_id.")

    questions = catalogue.get("questions")

    if not isinstance(questions, list):
        raise ValueError("Questions must be a list.")

    canonical_clue_ids = clue_ids
    seen_ids = set()

    for question in questions:
        if not isinstance(question, dict):
            raise ValueError("Each question must be an object.")

        question_id = question.get("question_id")

        if not isinstance(question_id, str) or not question_id:
            raise ValueError("Missing question ID.")

        if question_id in seen_ids:
            raise ValueError(f"Duplicate question ID: {question_id}")

        seen_ids.add(question_id)

        if question.get("suspect_id") not in ALLOWED_SUSPECTS or (
            suspect_ids is not None and question.get("suspect_id") not in suspect_ids
        ):
            raise ValueError(f"Invalid suspect in {question_id}")

        required_stage = question.get("required_stage")

        if required_stage not in ALLOWED_STAGES:
            raise ValueError(f"Invalid required_stage in {question_id}")

        question_clue_ids = question.get("clue_ids")

        if not isinstance(question_clue_ids, list):
            raise ValueError(f"Invalid clue_ids in {question_id}")

        for clue_id in question_clue_ids:
            if (
                not isinstance(clue_id, str)
                or not CLUE_ID_PATTERN.fullmatch(clue_id)
                or (
                    canonical_clue_ids is not None
                    and clue_id not in canonical_clue_ids
                )
            ):
                raise ValueError(f"Out-of-scope clue in {question_id}")

        fact_ids = question.get("fact_ids")

        if not isinstance(fact_ids, list) or not all(
            isinstance(fact_id, str)
            and FACT_ID_PATTERN.fullmatch(fact_id)
            and (valid_fact_ids is None or fact_id in valid_fact_ids)
            for fact_id in fact_ids
        ):
            raise ValueError(f"Invalid fact_ids in {question_id}")

        example_phrasings = question.get("example_phrasings")

        if not isinstance(example_phrasings, list) or not all(
            isinstance(phrase, str) and phrase.strip()
            for phrase in example_phrasings
        ):
            raise ValueError(f"Invalid example_phrasings in {question_id}")
