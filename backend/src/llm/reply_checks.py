"""In-character quality checks on an extracted DialogueDraft.

Fact and clue ID authorization is enforced by ``FactExtractor``; these checks cover what
ID sanitization cannot see: empty/oversized replies, the model breaking character or
exposing internal IDs, and the reply repeating the wording of a fact this NPC is not
authorized to use (a leak of an unrevealed part of the mystery).
"""

from __future__ import annotations

import re
from collections.abc import Iterable

from .few_shot_examples import example_replies

__all__ = ["MAX_REPLY_CHARS", "LEAK_WINDOW", "REPEAT_PROBLEM", "check_reply"]

MAX_REPLY_CHARS = 600
LEAK_WINDOW = 5  # this many consecutive words copied from a hidden fact counts as a leak
COPY_WINDOW = 6  # this many consecutive words from a format example counts as copying it
REPEAT_SHARE = 0.6  # share of a reply's word runs already in an earlier answer = a repeat
REPEAT_PROBLEM = "repeats an earlier answer"

_AI_SPEAK = re.compile(
    r"as an ai|language model|i am an ai|i'm an ai|i cannot assist|i'm sorry, but"
    r"|\bfact_\d{3}\b|\bclue_\d{3}\b",
    re.IGNORECASE,
)


def check_reply(
    content: str,
    hidden_statements: Iterable[str] = (),
    previous_replies: Iterable[str] = (),
) -> list[str]:
    """Return the problems found in ``content``; an empty list means the reply is usable.

    ``previous_replies`` are this NPC's earlier lines in the conversation.
    """
    problems: list[str] = []
    text = (content or "").strip()
    if len(text) < 2 or text == "...":
        problems.append("empty reply")
    if len(text) > MAX_REPLY_CHARS:
        problems.append("reply too long")
    if _AI_SPEAK.search(text):
        problems.append("out of character or exposes internal ids")
    if _leaks_hidden_fact(text, tuple(hidden_statements)):
        problems.append("repeats a fact this NPC must not know")
    if _shares_run(text, example_replies(), COPY_WINDOW):
        problems.append("copies a format example")
    if _repeats(text, tuple(previous_replies)):
        problems.append(REPEAT_PROBLEM)
    return problems


def _words(text: str) -> list[str]:
    return re.findall(r"[a-z0-9']+", text.lower())


def _leaks_hidden_fact(reply: str, hidden: tuple[str, ...]) -> bool:
    reply_words = _words(reply)
    reply_grams = {
        tuple(reply_words[i : i + LEAK_WINDOW]) for i in range(len(reply_words) - LEAK_WINDOW + 1)
    }
    if not reply_grams:
        return False
    for statement in hidden:
        words = _words(statement)
        for i in range(len(words) - LEAK_WINDOW + 1):
            if tuple(words[i : i + LEAK_WINDOW]) in reply_grams:
                return True
    return False


def _grams(words: list[str], size: int) -> set[tuple[str, ...]]:
    return {tuple(words[i : i + size]) for i in range(len(words) - size + 1)}


def _shares_run(reply: str, sources: tuple[str, ...], size: int) -> bool:
    """True when ``reply`` contains ``size`` consecutive words of any source."""
    reply_grams = _grams(_words(reply), size)
    return bool(reply_grams) and any(reply_grams & _grams(_words(s), size) for s in sources)


def _repeats(reply: str, previous: tuple[str, ...], size: int = 4) -> bool:
    """True when ``reply`` parrots an earlier answer.

    Either most of the reply is old text, or the reply contains most of an earlier answer
    (the old answer with a sentence tacked on).
    """
    reply_grams = _grams(_words(reply), size)
    if not reply_grams:
        return False
    for earlier in previous:
        earlier_grams = _grams(_words(earlier), size)
        if not earlier_grams:
            continue
        shared = len(reply_grams & earlier_grams)
        if shared / len(reply_grams) >= REPEAT_SHARE or shared / len(earlier_grams) >= REPEAT_SHARE:
            return True
    return False
