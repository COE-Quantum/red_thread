"""Turn the raw token stream of ``InterrogationService.stream_reply`` into text that is safe to show.

The model streams JSON (``{"content": "...", "cited_fact_ids": [...]}``), and the LLM layer
checks the reply only once it is complete. Showing raw tokens would expose the JSON and,
worse, a secret the suspect blurts out before the final check rejects it. So:

* only the ``content`` string is extracted, as it grows;
* the last ``LEAK_WINDOW - 1`` words are held back, and the text so far is run through the
  LLM layer's own ``check_reply`` before anything is released. Every window of
  ``LEAK_WINDOW`` words containing a released word has therefore already been checked;
* with a ``ReplyGuard`` (``API_REPLY_VALIDATION``) the same Sprint 3 checks as the final reply
  run on the text so far, so an ungrounded name, a hidden-stage term, a confession or recited
  prompt rules are never released. A word still being streamed is checked once it is complete
  (``Kab`` is not yet ``Kabir``), and guard terms are at most ``LEAK_WINDOW - 1`` words long;
* after the first leak or out-of-character hit nothing more is released for that attempt.
  If the LLM layer retries, a fresh ``SafeReplyStream`` starts and the client gets ``reset``.
  The final, fully checked reply (or the fallback line) arrives with the ``done`` event and
  replaces the streamed text on the client.
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterable

from src.llm.reply_checks import (
    EXAMPLE_COPY, GUARD_CODES, LEAK_WINDOW, OUT_OF_CHARACTER, ReplyGuard, check_reply,
)

__all__ = ["SafeReplyStream", "partial_content"]

_CONTENT_START = re.compile(r'"content"\s*:\s*"')
_WORD = re.compile(r"[A-Za-z0-9']+")
_PARTIAL_WORD = re.compile(r"[A-Za-z0-9':]+$")
_BLOCKING = {
    "repeats a fact this NPC must not know", OUT_OF_CHARACTER, EXAMPLE_COPY, *GUARD_CODES,
}
_HOLDBACK_WORDS = LEAK_WINDOW - 1


def partial_content(raw: str) -> str | None:
    """The decoded ``content`` string of a possibly incomplete JSON object, or ``None``."""
    match = _CONTENT_START.search(raw)
    if match is None:
        return None
    body, out, i = raw[match.end():], [], 0
    while i < len(body):
        ch = body[i]
        if ch == '"':
            break
        if ch != "\\":
            out.append(ch)
            i += 1
            continue
        size = 6 if body[i + 1 : i + 2] == "u" else 2
        if i + size > len(body):
            break  # escape sequence not complete yet
        try:
            out.append(json.loads(f'"{body[i:i + size]}"'))
        except ValueError:
            pass
        i += size
    return "".join(out)


class SafeReplyStream:
    def __init__(self, hidden_statements: Iterable[str], guard: ReplyGuard | None = None) -> None:
        self._hidden = tuple(hidden_statements)
        self._guard = guard
        self._raw = ""
        self._checked = ""  # complete-word text last checked: unchanged text needs no re-check
        self._released = 0
        self.blocked = False

    def feed(self, token: str) -> str:
        """Add one model token; return the newly releasable text (may be empty)."""
        self._raw += token
        if self.blocked:
            return ""
        text = partial_content(self._raw)
        if not text:
            return ""
        text = _PARTIAL_WORD.sub("", text)  # check and release only complete words
        if text == self._checked:
            return ""
        self._checked = text
        if _BLOCKING.intersection(check_reply(text, self._hidden, guard=self._guard)):
            self.blocked = True
            return ""
        words = list(_WORD.finditer(text))
        if len(words) <= _HOLDBACK_WORDS:
            return ""
        cut = words[-_HOLDBACK_WORDS].start()
        if cut <= self._released:
            return ""
        chunk, self._released = text[self._released:cut], cut
        return chunk
