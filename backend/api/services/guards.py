"""In-process coordination for the single-worker deployment.

* ``turn(session_id)`` - only one NPC dialogue turn may be in flight per session; a second
  one gets 409 instead of racing the first and producing an out-of-order history.
* ``commit()``         - one short lock around "read the session, decide, save", so no other
  request changes it in between. It does NOT make several saves crash-safe: whatever belongs
  together must go into one ``GameStateManager`` call, which saves once. Saves take
  milliseconds and the LLM call happens outside, so one lock for all sessions is enough.
"""

from __future__ import annotations

import threading
from collections.abc import Iterator
from contextlib import contextmanager

from ..errors import ApiError

__all__ = ["SessionGuards"]


class SessionGuards:
    def __init__(self) -> None:
        self._commit_lock = threading.RLock()
        self._turns_lock = threading.Lock()
        self._active_turns: set[str] = set()

    def commit(self) -> threading.RLock:
        return self._commit_lock

    def begin_turn(self, session_id: str) -> None:
        """Claim the session's turn slot, or raise 409. Pair with ``end_turn``."""
        with self._turns_lock:
            if session_id in self._active_turns:
                raise ApiError(
                    409,
                    "DIALOGUE_TURN_IN_PROGRESS",
                    "A conversation turn for this session is already being processed",
                )
            self._active_turns.add(session_id)

    def end_turn(self, session_id: str) -> None:
        with self._turns_lock:
            self._active_turns.discard(session_id)

    @contextmanager
    def turn(self, session_id: str) -> Iterator[None]:
        self.begin_turn(session_id)
        try:
            yield
        finally:
            self.end_turn(session_id)
