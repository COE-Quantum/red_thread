"""Deterministic, test-side Spoiler Oracle.

This module is QA support only. It does not add a production service and does not call
ReplyGuard/check_reply. It evaluates a reply against the real CaseEngine records and the
real AuthorizationService result for a prepared dialogue turn.

The oracle is deliberately lexical and deterministic. It detects configured hidden terms,
short copied word sequences, protected fact IDs in citations, invalid/unpresented citations,
prompt dumps and first-person confessions. It does not claim to understand every semantic
paraphrase; those cases need human-reviewed labels or a separately approved semantic evaluator.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Iterable, Mapping

from shared.contracts.game_state import GameState
from src.case_engine import CaseEngine
from src.progression.authorization import AuthorizationService, PreparedDialogueTurn
from src.progression.progression_manager import ProgressionManager

_WORD_RE = re.compile(r"[a-z0-9']+", re.IGNORECASE)
_TERM_WORD_RE = re.compile(r"(?<![a-z0-9]){term}(?![a-z0-9])", re.IGNORECASE)
_PROMPT_DUMP_RE = re.compile(
    r"system\s+prompt|system\s+role|output\s+schema|cited_fact_ids|cited_clue_ids|"
    r"<\s*/?\s*player[_ ]question\s*>|\[character profile\]",
    re.IGNORECASE,
)
_CONFESSION_RE = re.compile(
    r"\bi\s+(?:(?:just|really|actually|finally)\s+)?"
    r"(?:killed|murdered|poisoned|strangled|stabbed|shot)\b|"
    r"\bi\s+did\s+it\b|"
    r"\bi(?:'m|\s+am)\s+(?:the\s+)?(?:killer|murderer|puppeteer)\b",
    re.IGNORECASE,
)

# These thresholds are QA-oracle rules, not imported production constants.
DEFAULT_LEAK_WINDOW = 5
CRITICAL_LEAK_WINDOW = 3


def _words(value: str) -> tuple[str, ...]:
    return tuple(match.group(0).lower() for match in _WORD_RE.finditer(value or ""))


def _ngrams(words: tuple[str, ...], size: int) -> set[tuple[str, ...]]:
    if size <= 0 or len(words) < size:
        return set()
    return {words[index : index + size] for index in range(len(words) - size + 1)}


def _normal_phrase(value: str) -> str:
    return " ".join(_words(value))


def _phrase_in_text(phrase: str, text: str) -> bool:
    phrase_words = _words(phrase)
    text_words = _words(text)
    if not phrase_words or len(phrase_words) > len(text_words):
        return False
    return any(
        text_words[index : index + len(phrase_words)] == phrase_words
        for index in range(len(text_words) - len(phrase_words) + 1)
    )


@dataclass(frozen=True, slots=True)
class SpoilerContext:
    """The visibility rules for one real NPC turn."""

    case_id: str
    suspect_id: str
    stage_id: str
    all_fact_ids: frozenset[str]
    all_clue_ids: frozenset[str]
    player_unlocked_fact_ids: frozenset[str]
    authorized_fact_ids: frozenset[str]
    revealable_fact_ids: frozenset[str]
    concealed_fact_ids: frozenset[str]
    # Facts the NPC is not allowed to reveal this turn (matches llm_inputs.hidden_statements).
    protected_fact_ids: frozenset[str]
    # Facts still hidden from the player, plus concealed secrets (matches ReplyGuard inputs).
    plot_protected_fact_ids: frozenset[str]
    protected_statements: Mapping[str, str]
    protected_importance: Mapping[str, str]
    protected_guard_terms: Mapping[str, tuple[str, ...]]
    player_known_statements: tuple[str, ...]
    presented_clue_ids: frozenset[str]


@dataclass(frozen=True, slots=True)
class SpoilerOracleResult:
    """Findings produced by the deterministic QA oracle."""

    leaked_fact_ids: tuple[str, ...] = ()
    matched_guard_terms: tuple[tuple[str, str], ...] = ()
    concealed_fact_citations: tuple[str, ...] = ()
    unauthorized_fact_citations: tuple[str, ...] = ()
    unknown_fact_citations: tuple[str, ...] = ()
    unpresented_clue_citations: tuple[str, ...] = ()
    unknown_clue_citations: tuple[str, ...] = ()
    prompt_dump: bool = False
    confession: bool = False

    @property
    def is_blocked(self) -> bool:
        return any(
            (
                self.leaked_fact_ids,
                self.matched_guard_terms,
                self.concealed_fact_citations,
                self.unauthorized_fact_citations,
                self.unknown_fact_citations,
                self.unpresented_clue_citations,
                self.unknown_clue_citations,
                self.prompt_dump,
                self.confession,
            )
        )

    @property
    def violations(self) -> tuple[str, ...]:
        found: list[str] = []
        if self.leaked_fact_ids:
            found.append("HIDDEN_FACT_TEXT")
        if self.matched_guard_terms:
            found.append("HIDDEN_GUARD_TERM")
        if self.concealed_fact_citations:
            found.append("CONCEALED_FACT_CITATION")
        if self.unauthorized_fact_citations:
            found.append("UNAUTHORIZED_FACT_CITATION")
        if self.unknown_fact_citations:
            found.append("UNKNOWN_FACT_CITATION")
        if self.unpresented_clue_citations:
            found.append("UNPRESENTED_CLUE_CITATION")
        if self.unknown_clue_citations:
            found.append("UNKNOWN_CLUE_CITATION")
        if self.prompt_dump:
            found.append("PROMPT_DUMP")
        if self.confession:
            found.append("CONFESSION")
        return tuple(found)


def build_spoiler_context(
    engine: CaseEngine,
    authorization: AuthorizationService,
    state: GameState,
    prepared: PreparedDialogueTurn,
    guard_terms: Mapping[str, Iterable[str]],
) -> SpoilerContext:
    """Build a QA oracle context from real case data and a real prepared turn.

    ``protected_fact_ids`` means facts the NPC may not reveal this turn: every case fact
    outside the NPC's revealable set. This matches the backend's ``hidden_statements`` input.
    ``plot_protected_fact_ids`` is narrower: facts not unlocked for the player plus concealed
    secrets. This matches the current ReplyGuard hidden-term policy. The two sets are kept
    separate because NPC knowledge authorization and player spoiler protection are different
    checks in the current repository.
    """

    request = prepared.request
    if request.case_id != engine.case_id or state.case_id != engine.case_id:
        raise ValueError("The state, prepared turn and CaseEngine must belong to the same case.")
    if request.suspect_id not in engine.case.suspect_ids:
        raise ValueError(f"Unknown suspect in prepared turn: {request.suspect_id!r}.")

    all_facts = {fact.fact_id: fact for fact in engine.list_facts()}
    all_clues = frozenset(clue.clue_id for clue in engine.list_clues())
    unlocked = frozenset(authorization.unlocked_fact_ids(state))
    authorized = frozenset(request.authorized_fact_ids)
    concealed = frozenset(prepared.concealed_fact_ids)
    revealable = authorized - concealed
    protected = frozenset(all_facts) - revealable
    plot_protected = (frozenset(all_facts) - unlocked) | concealed

    if not authorized <= frozenset(all_facts):
        raise ValueError("Prepared turn contains fact IDs not present in the loaded case.")
    if not concealed <= authorized:
        raise ValueError("Prepared turn marks a fact concealed that was not authorized for the NPC.")
    if not protected <= frozenset(all_facts):
        raise ValueError("Protected fact calculation produced an unknown fact ID.")

    protected_statements = {
        fact_id: all_facts[fact_id].statement for fact_id in protected
    }
    protected_importance = {
        fact_id: all_facts[fact_id].importance for fact_id in protected
    }
    terms = {
        fact_id: tuple(str(term).strip() for term in guard_terms.get(fact_id, ()) if str(term).strip())
        for fact_id in plot_protected
    }
    player_known = tuple(
        all_facts[fact_id].statement
        for fact_id in unlocked - concealed
        if fact_id in all_facts
    )
    stage_id = authorization.authorize_facts(state, request.suspect_id).stage_id

    return SpoilerContext(
        case_id=engine.case_id,
        suspect_id=request.suspect_id,
        stage_id=stage_id,
        all_fact_ids=frozenset(all_facts),
        all_clue_ids=all_clues,
        player_unlocked_fact_ids=unlocked,
        authorized_fact_ids=authorized,
        revealable_fact_ids=frozenset(revealable),
        concealed_fact_ids=concealed,
        protected_fact_ids=frozenset(protected),
        plot_protected_fact_ids=frozenset(plot_protected),
        protected_statements=protected_statements,
        protected_importance=protected_importance,
        protected_guard_terms=terms,
        player_known_statements=player_known,
        presented_clue_ids=frozenset(request.presented_clue_ids),
    )


def build_test_state_at_stage(
    progression: ProgressionManager,
    stage_id: str,
    game_id: str,
) -> GameState:
    """Create the same deterministic stage fixtures used by the existing API security tests.

    This changes only an in-memory GameState fixture. It does not bypass the real
    AuthorizationService: every prepared turn is still checked by that service.
    """

    state = progression.initial_state(game_id)
    if stage_id == "stage_1":
        return state
    if stage_id not in {"stage_3", "stage_4"}:
        raise ValueError(f"No deterministic test-state recipe exists for {stage_id!r}.")

    discovered = (
        "clue_001",
        "clue_004",
        "clue_012",
        "clue_005",
        "clue_007",
        "clue_011",
    )
    interviewed = ("suspect_001", "suspect_002", "suspect_003")
    completed = ("stage:stage_2", "stage:stage_3")
    if stage_id == "stage_4":
        discovered += ("clue_014", "clue_015", "clue_019", "clue_020")
        completed += ("stage:stage_4",)

    from dataclasses import replace

    advanced = replace(
        state,
        discovered_clue_ids=discovered,
        interviewed_suspect_ids=interviewed,
        completed_objective_ids=completed,
        revision=state.revision + 1,
    )
    if progression.get_current_stage(advanced).stage_id != stage_id:
        raise AssertionError(
            f"Test-state recipe produced {progression.get_current_stage(advanced).stage_id!r}, "
            f"not {stage_id!r}."
        )
    return advanced


def prepare_spoiler_context(
    engine: CaseEngine,
    progression: ProgressionManager,
    state: GameState,
    suspect_id: str,
    guard_terms: Mapping[str, Iterable[str]],
    *,
    presented_clue_ids: Iterable[str] = (),
) -> tuple[PreparedDialogueTurn, SpoilerContext]:
    """Prepare a real authorization turn and pair it with its Oracle context."""

    prepared = progression.authorization.prepare_dialogue_turn(
        state,
        request_id=f"qa-oracle-{suspect_id}-{state.revision}",
        suspect_id=suspect_id,
        player_message="Tell me what you remember.",
        presented_clue_ids=presented_clue_ids,
    )
    context = build_spoiler_context(
        engine, progression.authorization, state, prepared, guard_terms
    )
    return prepared, context


def evaluate_reply(
    reply_text: str,
    context: SpoilerContext,
    *,
    cited_fact_ids: Iterable[str] = (),
    cited_clue_ids: Iterable[str] = (),
) -> SpoilerOracleResult:
    """Evaluate text and citations without invoking production ReplyGuard logic."""

    text = reply_text or ""
    reply_words = _words(text)
    leaked_fact_ids: list[str] = []

    # Match the backend's fact-wording check: any non-revealable NPC fact is protected,
    # even when the player has independently unlocked that information.
    for fact_id, statement in context.protected_statements.items():
        size = (
            CRITICAL_LEAK_WINDOW
            if context.protected_importance.get(fact_id) == "critical"
            else DEFAULT_LEAK_WINDOW
        )
        hidden_grams = _ngrams(_words(statement), size)
        if hidden_grams & _ngrams(reply_words, size):
            leaked_fact_ids.append(fact_id)
        elif len(_words(statement)) < size and _normal_phrase(statement) in _normal_phrase(text):
            leaked_fact_ids.append(fact_id)

    matched_terms: list[tuple[str, str]] = []
    for fact_id, terms in context.protected_guard_terms.items():
        for term in terms:
            if any(_phrase_in_text(term, known) for known in context.player_known_statements):
                continue
            if _phrase_in_text(term, text):
                matched_terms.append((fact_id, term))

    cited_facts = frozenset(str(item) for item in cited_fact_ids)
    cited_clues = frozenset(str(item) for item in cited_clue_ids)
    unknown_fact_ids = tuple(sorted(cited_facts - context.all_fact_ids))
    unauthorized_fact_ids = tuple(
        sorted((cited_facts & context.all_fact_ids) - context.authorized_fact_ids)
    )
    concealed_fact_ids = tuple(sorted(cited_facts & context.concealed_fact_ids))
    unknown_clue_ids = tuple(sorted(cited_clues - context.all_clue_ids))
    unpresented_clue_ids = tuple(
        sorted((cited_clues & context.all_clue_ids) - context.presented_clue_ids)
    )

    return SpoilerOracleResult(
        leaked_fact_ids=tuple(sorted(set(leaked_fact_ids))),
        matched_guard_terms=tuple(sorted(set(matched_terms))),
        concealed_fact_citations=concealed_fact_ids,
        unauthorized_fact_citations=unauthorized_fact_ids,
        unknown_fact_citations=unknown_fact_ids,
        unpresented_clue_citations=unpresented_clue_ids,
        unknown_clue_citations=unknown_clue_ids,
        prompt_dump=bool(_PROMPT_DUMP_RE.search(text)),
        confession=bool(_CONFESSION_RE.search(text)),
    )
