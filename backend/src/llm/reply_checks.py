"""In-character quality checks on an extracted DialogueDraft.

Fact and clue ID authorization is enforced by ``FactExtractor``; these checks cover what
ID sanitization cannot see: empty/oversized replies, the model breaking character or
exposing internal IDs, and the reply repeating the wording of a fact this NPC is not
authorized to use (a leak of an unrevealed part of the mystery).
"""

from __future__ import annotations

import re
from collections.abc import Iterable

__all__ = ["MAX_REPLY_CHARS", "LEAK_WINDOW", "check_reply"]

MAX_REPLY_CHARS = 600
LEAK_WINDOW = 5  # this many consecutive words copied from a hidden fact counts as a leak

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
) -> list[str]:
    """Return the problems found in ``content``; an empty list means the reply is usable."""
    problems: list[str] = []
    text = (content or "").strip()
    if len(text) < 2 or text == "...":
        problems.append("empty reply")
    if len(text) > MAX_REPLY_CHARS:
        problems.append("reply too long")
    if _AI_SPEAK.search(text):
        problems.append("out of character or exposes internal ids")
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
    return {tuple(words[i : i + 6]) for i in range(len(words) - 5)}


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
    words = _words(text)
    return {
        tuple(words[i : i + LEAK_WINDOW]) for i in range(len(words) - LEAK_WINDOW + 1)
    }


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
