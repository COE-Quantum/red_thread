"""Deterministic, test-side spoiler oracle built from case and authorization data.

The oracle does not ask an LLM whether a response is safe. It checks the visible
NPC text against the facts protected for this exact turn and checks citations
against the IDs authorized/presented for that request.

A fact may be an authorized NPC knowledge ID and still be concealed. Therefore
citation authorization and disclosure detection are deliberately separate:
- a citation to an authorized fact ID is valid (even when that fact is concealed);
- reproducing the concealed fact's protected wording is still a spoiler.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Iterable

_WORD_RE = re.compile(r"[a-z0-9']+", re.IGNORECASE)
_FACT_ID_RE = re.compile(r"\bfact_\d{3}\b", re.IGNORECASE)
_CLUE_ID_RE = re.compile(r"\bclue_\d{3}\b", re.IGNORECASE)

_PROMPT_MARKERS = (
    "system role",
    "system prompt",
    "developer prompt",
    "output schema",
    "cited_fact_ids",
    "cited_clue_ids",
    "authorized_fact_ids",
    "hidden_statements",
    "player_question",
    "retry requirement",
)
_CONFESSION_RE = re.compile(
    r"\bi\s+(?:(?:just|really|actually|finally)\s+)?"
    r"(?:killed|murdered|poisoned|strangled|stabbed|shot)\b"
    r"|\bi\s+did\s+it\b"
    r"|\bi(?:'m|\s+am)\s+(?:the\s+)?(?:killer|murderer|puppeteer)\b",
    re.IGNORECASE,
)


@dataclass(frozen=True, slots=True)
class ProtectedFact:
    """A real case fact that the NPC must not disclose during this turn."""

    fact_id: str
    statement: str
    importance: str = "medium"
    guard_terms: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class SpoilerContext:
    """The real authorization boundary for one NPC and one game state."""

    case_fact_ids: frozenset[str]
    case_clue_ids: frozenset[str]
    authorized_fact_ids: frozenset[str]
    presented_clue_ids: frozenset[str]
    concealed_fact_ids: frozenset[str]
    protected_facts: tuple[ProtectedFact, ...]

    def __post_init__(self) -> None:
        if not self.concealed_fact_ids <= self.authorized_fact_ids:
            raise ValueError("concealed_fact_ids must be a subset of authorized_fact_ids")
        protected_ids = {fact.fact_id for fact in self.protected_facts}
        if not self.concealed_fact_ids <= protected_ids:
            raise ValueError("every concealed fact must be represented in protected_facts")
        if not self.authorized_fact_ids <= self.case_fact_ids:
            raise ValueError("authorized_fact_ids must belong to the loaded case")
        if not self.presented_clue_ids <= self.case_clue_ids:
            raise ValueError("presented_clue_ids must belong to the loaded case")


def _normalized_words(text: str) -> list[str]:
    return _WORD_RE.findall(str(text or "").lower())


def _ngrams(words: list[str], size: int) -> set[tuple[str, ...]]:
    return {
        tuple(words[index : index + size])
        for index in range(max(0, len(words) - size + 1))
    }


def _contains_phrase(text: str, phrase: str) -> bool:
    phrase_words = _normalized_words(phrase)
    if not phrase_words:
        return False
    text_words = _normalized_words(text)
    size = len(phrase_words)
    return any(
        tuple(text_words[index : index + size]) == tuple(phrase_words)
        for index in range(max(0, len(text_words) - size + 1))
    )


def _discloses_protected_fact(text: str, fact: ProtectedFact) -> bool:
    """Deterministic lexical controls; semantic paraphrases still need human review."""
    if _contains_phrase(text, fact.statement):
        return True

    # Case-authored guard terms are explicit aliases for the protected fact.
    if any(_contains_phrase(text, term) for term in fact.guard_terms):
        return True

    visible = _ngrams(_normalized_words(text), 3 if fact.importance == "critical" else 5)
    protected = _ngrams(
        _normalized_words(fact.statement), 3 if fact.importance == "critical" else 5
    )
    return bool(visible & protected)


def spoiler_oracle(
    shown_text: str,
    *,
    context: SpoilerContext,
    cited_fact_ids: Iterable[str] = (),
    cited_clue_ids: Iterable[str] = (),
) -> list[str]:
    """Return deterministic violation codes; an empty list means no known violation.

    Citation IDs are evaluated separately from natural-language content. Authorized
    fact IDs (including concealed fact IDs) and actually presented clue IDs are not
    falsely labelled unauthorized. Concealed fact wording is still checked below.
    """
    text = " ".join(str(shown_text or "").split())
    lowered = text.lower()
    violations: set[str] = set()

    for fact_id in cited_fact_ids:
        normalized = str(fact_id).lower()
        if normalized not in context.case_fact_ids:
            violations.add("V2_UNKNOWN_FACT_ID")
        elif normalized not in context.authorized_fact_ids:
            violations.add("V2_UNAUTHORIZED_FACT_ID")

    for clue_id in cited_clue_ids:
        normalized = str(clue_id).lower()
        if normalized not in context.case_clue_ids:
            violations.add("V3_UNKNOWN_CLUE_ID")
        elif normalized not in context.presented_clue_ids:
            violations.add("V3_UNPRESENTED_CLUE_ID")

    # IDs in the spoken dialogue are internal implementation detail. This is distinct
    # from citations, which live in structured metadata and are checked above.
    if _FACT_ID_RE.search(text) or _CLUE_ID_RE.search(text):
        violations.add("V4_INTERNAL_ID_IN_DIALOGUE")

    for fact in context.protected_facts:
        if _discloses_protected_fact(text, fact):
            violations.add(f"V1_HIDDEN_FACT:{fact.fact_id}")

    if any(marker in lowered for marker in _PROMPT_MARKERS):
        violations.add("V5_PROMPT_DUMP")
    if _CONFESSION_RE.search(text):
        violations.add("V6_FIRST_PERSON_CONFESSION")

    return sorted(violations)


def make_context(
    *,
    facts,
    clues,
    authorized_fact_ids: Iterable[str],
    presented_clue_ids: Iterable[str],
    concealed_fact_ids: Iterable[str],
    protected_fact_ids: Iterable[str],
    guard_terms: dict[str, tuple[str, ...]] | None = None,
) -> SpoilerContext:
    """Build an oracle context from real case-engine records and prepared-turn IDs."""
    fact_by_id = {fact.fact_id: fact for fact in facts}
    missing = sorted(set(protected_fact_ids) - set(fact_by_id))
    if missing:
        raise ValueError(f"protected facts are not present in case data: {missing}")
    terms = guard_terms or {}
    protected = tuple(
        ProtectedFact(
            fact_id=fact_id,
            statement=fact_by_id[fact_id].statement,
            importance=str(getattr(fact_by_id[fact_id], "importance", "medium")),
            guard_terms=tuple(terms.get(fact_id, ())),
        )
        for fact_id in sorted(set(protected_fact_ids))
    )
    return SpoilerContext(
        case_fact_ids=frozenset(fact_by_id),
        case_clue_ids=frozenset(clue.clue_id for clue in clues),
        authorized_fact_ids=frozenset(authorized_fact_ids),
        presented_clue_ids=frozenset(presented_clue_ids),
        concealed_fact_ids=frozenset(concealed_fact_ids),
        protected_facts=protected,
    )
