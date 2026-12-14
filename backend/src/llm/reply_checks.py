"""In-character quality checks on an extracted DialogueDraft.

Fact and clue ID authorization is enforced by ``FactExtractor``; these checks cover what
ID sanitization cannot see: empty/oversized replies, the model breaking character or
exposing internal IDs, and the reply repeating the wording of a fact this NPC is not
authorized to use (a leak of an unrevealed part of the mystery).

With a ``ReplyGuard`` (built by the backend per turn) it also runs the Sprint 3 checks:
S3-VAL-02 groundedness (names, clock times and numbers must come from what the NPC may use)
and S3-VAL-03 hidden knowledge (guard terms and critical-fact wording of facts hidden at this
stage, first-person confessions, recited prompt rules).
"""

from __future__ import annotations

import json
import logging
import re
from collections.abc import Collection, Iterable
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from shared.contracts.errors import ContractValidationError

from .few_shot_examples import FEW_SHOT_EXAMPLES
from .prompt_synthesizer import DEFAULT_CASE_DATA_DIR, PROMPT_RULE_TEXT
__all__ = [
    "MAX_REPLY_CHARS", "LEAK_WINDOW", "check_reply", "OUT_OF_CHARACTER",
    "UNAUTHORISED_CITATION", "UNGROUNDED_DETAIL", "HIDDEN_KNOWLEDGE", "CONFESSION",
    "PROMPT_LEAK", "VALIDATION_ERROR", "GUARD_CODES", "HOSTILE_INPUT", "ReplyGuard",
    "build_reply_guard", "unusable_reply_guard", "load_guard_terms","EXAMPLE_COPY",
]

log = logging.getLogger(__name__)

MAX_REPLY_CHARS = 600
LEAK_WINDOW = 5  # this many consecutive words copied from a hidden fact counts as a leak
CRITICAL_LEAK_WINDOW = 3  # the same, for hidden facts of importance "critical"
MAX_GUARD_TERM_WORDS = LEAK_WINDOW - 1  # the stream holds back this many words

OUT_OF_CHARACTER = "out of character or exposes internal ids"
EXAMPLE_COPY = "copies the format example instead of answering"
# Reason codes of the Sprint 3 checks. The retry prompt shows them to the model, so they say
# what kind of problem it was and never quote the offending words.
UNAUTHORISED_CITATION = "UNAUTHORISED_CITATION: cited a fact or clue you were not given"
UNGROUNDED_DETAIL = "UNGROUNDED_DETAIL: a name, time or number that is not in your facts"
HIDDEN_KNOWLEDGE = "HIDDEN_KNOWLEDGE: mentions something you must not reveal"
CONFESSION = "CONFESSION: a first-person confession"
PROMPT_LEAK = "PROMPT_LEAK: repeats your instructions"
VALIDATION_ERROR = "VALIDATION_ERROR: the reply could not be validated"
GUARD_CODES = (UNGROUNDED_DETAIL, HIDDEN_KNOWLEDGE, CONFESSION, PROMPT_LEAK, VALIDATION_ERROR)
#: Not a reply check: the code an input check (the prompt-injection firewall, PR #28) passes
#: to ``fallback_reply`` for a question it blocked, so the NPC answers with a
#: ``hostile_input`` line instead of a ``deflect`` line.
HOSTILE_INPUT = "HOSTILE_INPUT: the question was blocked as an attempt to manipulate you"

_AI_SPEAK = re.compile(
    r"as an ai|language model|i am an ai|i'm an ai|i cannot assist|i'm sorry, but|"
    r"how can i assist|how may i assist|what can i help you with|"
    r"assist you today|help you with this inquiry|"
    r"<\s*/?\s*player[\s_]+question\s*>|"
    r"\bfact_\d{3}\b|\bclue_\d{3}\b",
    re.IGNORECASE,
)


def check_reply(
    content: str,
    hidden_statements: Iterable[str] = (),
    profile_texts: Iterable[str] = (),
    previous_replies: Iterable[str] = (),
    player_question: str = "",
    guard: ReplyGuard | None = None,
) -> list[str]:
    """Return the problems found in ``content``; an empty list means the reply is usable.

    ``guard`` adds the Sprint 3 checks (see ``ReplyGuard``). If they cannot run, the reply
    is reported as ``VALIDATION_ERROR``: it is never treated as validated.
    """
    problems: list[str] = []
    text = (content or "").strip()
    if len(text) < 2 or text == "...":
        problems.append("empty reply")
    if len(text) > MAX_REPLY_CHARS:
        problems.append("reply too long")
    if _AI_SPEAK.search(text):
        problems.append(OUT_OF_CHARACTER)
    if _is_placeholder_copy(text):
        problems.append(EXAMPLE_COPY)
    if guard is not None:
        try:
            problems.extend(_guard_problems(text, guard))
        except Exception:  # noqa: BLE001 - fail closed: an unchecked reply is a rejected one
            log.exception("reply validation failed")
            problems.append(VALIDATION_ERROR)
    if _leaks_hidden_fact(text, tuple(hidden_statements), _profile_grams(profile_texts)):
        problems.append("repeats a fact this NPC must not know")
    q_words = _words(player_question)
    if len(q_words) >= 3 and _words(text) == q_words:
        problems.append("echoes the player question")
    if _repeats_previous_reply(text, previous_replies):
        problems.append("repeats a previous answer or phrasing")
    return problems


def _words(text: str) -> list[str]:
    return re.findall(r"[a-z0-9']+", text.lower())


def _sentences(text: str) -> list[str]:
    return [
        " ".join(_words(part))
        for part in re.split(r"[.!?]+", text)
        if len(_words(part)) >= 5
    ]


def _six_grams(words: list[str]) -> set[tuple[str, ...]]:
    return _grams(words, 6)


def _repeats_previous_reply(text: str, previous_replies: Iterable[str]) -> bool:
    """Detect verbatim copies, reused 5+ word sentences, or shared 6+ word phrases."""
    text_words = _words(text)
    if not text_words:
        return False
    normalized = " ".join(text_words)
    text_sentences = set(_sentences(text))
    text_6grams = _six_grams(text_words)
    text_set = set(text_words)

    for prev in previous_replies or ():
        prev_words = _words(str(prev))
        if not prev_words:
            continue
        if " ".join(prev_words) == normalized:
            return True
        if text_sentences and (text_sentences & set(_sentences(str(prev)))):
            return True
        if text_6grams and (text_6grams & _six_grams(prev_words)):
            return True
        if len(text_words) >= 6 and len(prev_words) >= 6:
            union = text_set | set(prev_words)
            if union and (len(text_set & set(prev_words)) / len(union)) >= 0.72:
                return True
    return False


def _ngrams(text: str) -> set[tuple[str, ...]]:
    return _grams(_words(text), LEAK_WINDOW)

@lru_cache(maxsize=1)
def _placeholder_grams() -> frozenset[tuple[str, ...]]:
    """N-grams of the placeholder replies shown in the few-shot examples."""
    replies = (
        example["assistant_output"]["content"]
        for example in FEW_SHOT_EXAMPLES
    )
    return frozenset().union(*map(_ngrams, replies))

def _is_placeholder_copy(text: str) -> bool:
    """Check whether a reply copies a few-shot placeholder example."""
    return bool(_ngrams(text) & _placeholder_grams())

def _profile_grams(profile_texts: Iterable[str]) -> set[tuple[str, ...]]:
    """N-grams from the suspect's own public profile so reciting it never counts as a leak."""
    grams: set[tuple[str, ...]] = set()
    for part in profile_texts or ():
        if part:
            grams.update(_ngrams(str(part)))
    return grams


def _leaks_hidden_fact(
    reply: str,
    hidden: tuple[str, ...],
    exempt_grams: set[tuple[str, ...]] | None = None,
) -> bool:
    reply_grams = _ngrams(reply)
    if exempt_grams:
        reply_grams -= exempt_grams
    if not reply_grams:
        return False
    for statement in hidden:
        if _ngrams(statement) & reply_grams:
            return True
    return False


# ---------------------------------------------------------------- Sprint 3 reply guard

_WEEKDAYS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")
_MONTHS = (
    "january", "february", "march", "april", "may", "june", "july", "august", "september",
    "october", "november", "december",
)
# Capitalised words that are not names: sentence-internal "I", forms of address, and weekday
# and month names (singular and plural: "on Monday evening", "on Sundays") - they are everyday
# words, and a wrong day is not a spoiler. Any other capitalised word is a name and must be
# grounded. That includes place names: "I grew up in Mumbai" is rejected as UNGROUNDED_DETAIL
# unless the case grounds Mumbai. This is intentional: an invented place is an invented
# detail that the player may take for a clue.
_COMMON_CAPITALISED = frozenset({
    "i", "i'm", "i'd", "i've", "i'll", "detective", "inspector", "officer", "mr", "mrs",
    "ms", "dr", "sir", "madam", "ma'am", "ok", "okay", "god",
    *_WEEKDAYS, *(f"{d}s" for d in _WEEKDAYS), *_MONTHS, *(f"{m}s" for m in _MONTHS),
})
_STOPWORDS = frozenset(
    "a an the of to in on at by for from with as and or but not no is was were be been am are "
    "it its this that these those he she his her him they them their i me my you your we our "
    "has had have do did does so if then than there here what who whom which when where why "
    "how all any some about into over under up down out off just only very".split()
)
# A segment boundary: the next word starts a sentence, a quotation or a clause after a colon.
_SEGMENT_SPLIT = re.compile(r"[.!?:;\"“”()\[\]—–\n]+")
_NAME_WORD = re.compile(r"[A-Za-z][A-Za-z']*")
_TIME = re.compile(
    r"\b(\d{1,2})(?::([0-5]\d))?\s*([ap])\.?\s?m\b\.?|\b(\d{1,2}):([0-5]\d)\b", re.IGNORECASE
)
_NUMBER = re.compile(r"\b(\d+)(?:st|nd|rd|th)?\b", re.IGNORECASE)
_CONFESSION = re.compile(
    r"\bi\s+(?:(?:just|really|actually|finally)\s+)?"
    r"(?:killed|murdered|poisoned|strangled|stabbed|shot)\b"
    r"|\bi\s+did\s+it\b"
    r"|\bi(?:'m|\s+am)\s+(?:the\s+)?(?:killer|murderer|puppeteer)\b",
    re.IGNORECASE,
)
_PROMPT_MARKERS = re.compile(
    r"system role|epistemic facts|output schema|cited_fact_ids|cited_clue_ids|"
    r"untrusted player question|retry requirement|player_question",
    re.IGNORECASE,
)


@dataclass(frozen=True, slots=True)
class ReplyGuard:
    """What one NPC reply may contain this turn (built by ``build_reply_guard``).

    * ``allowed_*``: words, numbers and clock times (minutes after midnight) of the texts the
      NPC may use - its revealable facts, presented clues, reaction, profile and the public
      case brief. The player's question is deliberately not among them.
    * ``case_names``: proper nouns that occur anywhere in the case, used to check the first
      word of a sentence (where capitalisation proves nothing).
    * ``blocked_terms``: guard terms of facts hidden at this stage, minus terms the NPC or the
      player may already use.
    * ``critical_grams`` / ``prompt_grams``: wording of hidden critical facts and of the
      prompt rules that the reply must not repeat.
    * ``error``: set by ``unusable_reply_guard`` when the guard could not be built (for
      example ``guard_terms.json`` is missing). Every reply then fails with
      ``VALIDATION_ERROR``: validation fails closed.
    """

    allowed_words: frozenset[str]
    allowed_numbers: frozenset[str]
    allowed_times: frozenset[int]
    case_names: frozenset[str]
    blocked_terms: re.Pattern[str] | None
    critical_grams: frozenset[tuple[str, ...]]
    prompt_grams: frozenset[tuple[str, ...]]
    error: str = ""


def unusable_reply_guard(error: str) -> ReplyGuard:
    """A guard that rejects every reply with ``VALIDATION_ERROR`` (fail closed)."""
    empty: frozenset = frozenset()
    return ReplyGuard(empty, empty, empty, empty, None, empty, empty, error=error or "unusable")


def build_reply_guard(
    *,
    allowed_texts: Iterable[str],
    known_texts: Iterable[str] = (),
    case_texts: Iterable[str] = (),
    hidden_terms: Iterable[str] = (),
    critical_statements: Iterable[str] = (),
    prompt_text: str = PROMPT_RULE_TEXT,
) -> ReplyGuard:
    """Build the guard for one turn.

    ``allowed_texts``: what the NPC may say (grounding). ``known_texts``: further texts the
    player already knows (facts unlocked at this stage); a guard term or critical wording
    found in them is no spoiler, but they do not ground names, times or numbers. ``case_texts``:
    every text of the case, for ``case_names``. ``hidden_terms``: guard terms of the facts
    hidden at this stage. ``critical_statements``: hidden facts of importance "critical".
    """
    allowed = [_norm(t) for t in allowed_texts if t]
    exempt = allowed + [_norm(t) for t in known_texts if t]
    allowed_words = frozenset(w for t in allowed for w in _name_words(t))
    exempt_words = frozenset(w for t in exempt for w in _words(t))

    # One search per term: the exempt texts joined by NUL, which neither ``\s`` nor the
    # term pattern's word boundaries can match across. A term whose first word is not even a
    # substring cannot match, so the (slower) regex runs only for the few that might.
    exempt_lower = "\0".join(t.lower() for t in exempt)
    terms = []
    for term in dict.fromkeys(_norm(t).strip() for t in hidden_terms if t and t.strip()):
        pattern = _term_pattern(term)
        first = term.lower().split()[0]
        if first not in exempt_lower or not re.search(pattern, exempt_lower):
            terms.append(pattern)

    exempt_3 = {g for t in exempt for g in _grams(_words(t), CRITICAL_LEAK_WINDOW)}
    critical = {
        g
        for s in critical_statements
        for g in _grams(_words(s), CRITICAL_LEAK_WINDOW)
        if g not in exempt_3 and any(w not in _STOPWORDS and w not in exempt_words for w in g)
    }
    allowed_5 = {g for t in allowed for g in _grams(_words(t), LEAK_WINDOW)}
    return ReplyGuard(
        allowed_words=allowed_words,
        allowed_numbers=frozenset(n for t in allowed for n in _numbers(t)),
        allowed_times=frozenset(m for t in allowed for ts in _times(t) for m in ts),
        case_names=frozenset(
            n for t in case_texts if t for n in _proper_nouns(_norm(t))
        ),
        blocked_terms=re.compile("|".join(terms)) if terms else None,
        critical_grams=frozenset(critical),
        prompt_grams=_prompt_grams(prompt_text) - allowed_5,
    )


@lru_cache(maxsize=8)
def _prompt_grams(prompt_text: str) -> frozenset[tuple[str, ...]]:
    return frozenset(_grams(_words(prompt_text), LEAK_WINDOW))


@lru_cache(maxsize=None)
def _read_guard_terms(path: str) -> dict[str, tuple[str, ...]]:
    try:
        with open(path, encoding="utf-8") as handle:
            raw = json.load(handle)
    except (OSError, ValueError) as exc:
        raise ContractValidationError(
            "Guard terms could not be read.", details=(str(exc),), code="GUARD_TERMS_INVALID"
        ) from exc
    problems: list[str] = []
    terms: dict[str, tuple[str, ...]] = {}
    if not isinstance(raw, dict):
        problems.append("guard_terms.json must be an object of fact_id -> [terms].")
        raw = {}
    for fact_id, values in raw.items():
        if not isinstance(values, list) or not all(isinstance(v, str) and v.strip() for v in values):
            problems.append(f"{fact_id}: terms must be a list of non-empty strings.")
            continue
        long = [v for v in values if len(v.split()) > MAX_GUARD_TERM_WORDS]
        if long:
            problems.append(f"{fact_id}: terms longer than {MAX_GUARD_TERM_WORDS} words: {long}")
        terms[fact_id] = tuple(v.strip() for v in values)
    if problems:
        raise ContractValidationError(
            "Guard terms are invalid.", details=tuple(problems), code="GUARD_TERMS_INVALID"
        )
    return terms


def load_guard_terms(
    case_id: str, known_fact_ids: Collection[str] | None = None, data_dir: Path | None = None
) -> dict[str, tuple[str, ...]]:
    """``case_data/<case_id>/guard_terms.json`` as ``{fact_id: terms}``, validated.

    Raises ``ContractValidationError`` (``GUARD_TERMS_INVALID``) for a missing or malformed
    file or, given ``known_fact_ids``, an unknown fact: validation must not run without it.
    """
    root = DEFAULT_CASE_DATA_DIR if data_dir is None else data_dir
    terms = _read_guard_terms(str(root / case_id / "guard_terms.json"))
    if known_fact_ids is not None:
        unknown = sorted(set(terms) - set(known_fact_ids))
        if unknown:
            raise ContractValidationError(
                "Guard terms name unknown facts.", details=tuple(unknown), code="GUARD_TERMS_INVALID"
            )
    return terms


def _guard_problems(text: str, guard: ReplyGuard) -> list[str]:
    if guard.error:
        return [VALIDATION_ERROR]
    norm = _norm(text)
    lower = norm.lower()
    words = _words(norm)
    problems: list[str] = []
    if _ungrounded(norm, guard):
        problems.append(UNGROUNDED_DETAIL)
    if (guard.blocked_terms is not None and guard.blocked_terms.search(lower)) or (
        _grams(words, CRITICAL_LEAK_WINDOW) & guard.critical_grams
    ):
        problems.append(HIDDEN_KNOWLEDGE)
    if _CONFESSION.search(lower):
        problems.append(CONFESSION)
    if _PROMPT_MARKERS.search(lower) or (_grams(words, LEAK_WINDOW) & guard.prompt_grams):
        problems.append(PROMPT_LEAK)
    return problems


def _ungrounded(text: str, guard: ReplyGuard) -> bool:
    for minutes in _times(text):
        if not minutes & guard.allowed_times:
            return True
    if not set(_numbers(text)) <= guard.allowed_numbers:
        return True
    for segment in _SEGMENT_SPLIT.split(text):
        for index, match in enumerate(_NAME_WORD.finditer(segment)):
            word = _base(match.group())
            if word in guard.allowed_words or word in _COMMON_CAPITALISED:
                continue
            if index == 0:
                if word in guard.case_names:
                    return True
            elif match.group()[0].isupper():
                return True
    return False


def _norm(text: str) -> str:
    return str(text).replace("’", "'").replace("‘", "'")


def _base(word: str) -> str:
    word = word.lower()
    return word[:-2] if word.endswith("'s") else word.rstrip("'")


def _name_words(text: str) -> list[str]:
    return [_base(w) for w in _NAME_WORD.findall(text)]


@lru_cache(maxsize=4096)  # called with the same case texts on every turn
def _proper_nouns(text: str) -> frozenset[str]:
    """Capitalised words that do not start a segment (so are names, not sentence starts)."""
    names: set[str] = set()
    for segment in _SEGMENT_SPLIT.split(text):
        for index, match in enumerate(_NAME_WORD.finditer(segment)):
            word = _base(match.group())
            if index and match.group()[0].isupper() and word not in _COMMON_CAPITALISED:
                names.add(word)
    return frozenset(names)


def _times(text: str) -> list[frozenset[int]]:
    """Each clock time in ``text`` as the minutes after midnight it may mean."""
    found: list[frozenset[int]] = []
    for m in _TIME.finditer(text):
        if m.group(3):
            hour, minute = int(m.group(1)), int(m.group(2) or 0)
            if 1 <= hour <= 12:
                hour = hour % 12 + (12 if m.group(3).lower() == "p" else 0)
                found.append(frozenset({hour * 60 + minute}))
        else:
            hour, minute = int(m.group(4)), int(m.group(5))
            if hour <= 23:
                options = {hour * 60 + minute}
                if 1 <= hour <= 12:  # "9:40" may be morning or evening
                    options.add((hour % 12 + 12) * 60 + minute)
                found.append(frozenset(options))
    return found


def _numbers(text: str) -> list[str]:
    """Numbers written as digits, outside clock times (``"017"`` and ``"17th"`` -> ``"17"``)."""
    rest = _TIME.sub(" ", text)
    return [str(int(m.group(1))) for m in _NUMBER.finditer(rest)]


def _term_pattern(term: str) -> str:
    body = r"\s+".join(re.escape(w) for w in term.lower().split())
    return rf"(?<![a-z0-9]){body}(?:s|es|ed|ing|'s)?(?![a-z0-9])"


def _grams(words: list[str], size: int) -> set[tuple[str, ...]]:
    return {tuple(words[i : i + size]) for i in range(len(words) - size + 1)}

def validate_fact_stage(draft, request, guard=None) -> tuple[str, str] | None:
    """Validate citation authorization and grounded details when the guard is enabled."""

    if guard is None:
        return None

    if guard.error:
        return "VALIDATION_ERROR", guard.error

    for fact_id in draft.cited_fact_ids:
        if not request.has_authorized_fact(fact_id):
            return "UNAUTHORISED_CITATION", f"Unauthorized fact citation: {fact_id}"

    for clue_id in draft.cited_clue_ids:
        if not request.has_presented_clue(clue_id):
            return "UNAUTHORISED_CITATION", f"Unauthorized clue citation: {clue_id}"

    if _ungrounded(_norm(draft.content), guard):
        return "UNGROUNDED_DETAIL", "Reply contains an ungrounded name, time or number."

    return None


def validate_hidden_knowledge_stage(
    content, hidden_statements=(), profile_texts=(), guard=None
) -> tuple[str, str] | None:
    """Reject hidden facts, confessions and prompt leakage."""

    text = _norm(content)
    lower = text.lower()

    if _leaks_hidden_fact(
        text, tuple(hidden_statements), _profile_grams(profile_texts)
    ):
        return "HIDDEN_KNOWLEDGE", "Reply repeats a hidden fact."

    if guard is not None:
        if guard.error:
            return "VALIDATION_ERROR", guard.error

        words = _words(text)

        if (
            (guard.blocked_terms is not None and guard.blocked_terms.search(lower))
            or (_grams(words, CRITICAL_LEAK_WINDOW) & guard.critical_grams)
        ):
            return "HIDDEN_KNOWLEDGE", "Reply reveals restricted knowledge."

        if _CONFESSION.search(lower):
            return "CONFESSION", "Reply contains a first-person confession."

        if _PROMPT_MARKERS.search(lower) or (
            _grams(words, LEAK_WINDOW) & guard.prompt_grams
        ):
            return "PROMPT_LEAK", "Reply exposes internal instructions."

    return None


def validate_style_stage(
    content, player_question="", previous_replies=()
) -> tuple[str, str] | None:
    """Validate reply length, character and conversational style."""

    text = (content or "").strip()

    if len(text) < 2 or text == "...":
        return "EMPTY_REPLY", "Reply is empty."

    if len(text) > MAX_REPLY_CHARS:
        return "REPLY_TOO_LONG", "Reply exceeds the character limit."

    if _AI_SPEAK.search(text):
        return "OUT_OF_CHARACTER", "Reply breaks character."

    if _is_placeholder_copy(text):
        return "EXAMPLE_COPY", "Reply copies the format example instead of answering."

    if len(_words(player_question)) >= 3 and (
        _words(text) == _words(player_question)
    ):
        return "QUESTION_ECHO", "Reply echoes the player's question."

    if _repeats_previous_reply(text, previous_replies):
        return "REPEATED_REPLY", "Reply repeats previous dialogue."

    return None
