
from __future__ import annotations

import threading
import uuid
from datetime import datetime, timezone

from ..errors import ApiError
from .runtime import RuntimeRegistry

MAX_NOTES_PER_SESSION = 100


class NoteService:
    def __init__(self, registry: RuntimeRegistry) -> None:
        self._registry = registry  # used to check that a game session exists
        self._lock = threading.Lock()  # so two requests cannot change a notebook at the same time
        self._notebooks: dict[str, dict[str, dict]] = {}  # session_id -> {note_id -> note}

    # ------------------------------------------------------------------ small helpers
    def _check_session(self, session_id: str):
        """Return (runtime, state). Raises 404 SESSION_NOT_FOUND if the session does not exist."""
        return self._registry.find_session(session_id)

    def _find_note(self, session_id: str, note_id: str) -> dict:
        note = self._notebooks.get(session_id, {}).get(note_id)
        if note is None:
            raise ApiError(404, "NOTE_NOT_FOUND", "The requested note does not exist")
        return note

    @staticmethod
    def _check_links(runtime, state, clue_ids: list[str], suspect_ids: list[str]) -> None:
        """A note may only mention real suspects and clues the player has ALREADY discovered.

        This stops players from using notes to find out hidden clue IDs.
        """
        for suspect_id in suspect_ids:
            if not runtime.engine.case.has_suspect(suspect_id):
                raise ApiError(404, "NPC_NOT_FOUND", "The requested NPC does not exist")
        for clue_id in clue_ids:
            if not runtime.engine.case.has_clue(clue_id):
                raise ApiError(404, "CLUE_NOT_FOUND", "The requested clue does not exist")
            if clue_id not in state.discovered_clue_ids:
                raise ApiError(403, "CLUE_NOT_DISCOVERED", "Only clues you have discovered can be linked")

    # ------------------------------------------------------------------ the 5 actions
    def list_notes(self, session_id: str) -> dict:
        self._check_session(session_id)
        with self._lock:
            notes = list(self._notebooks.get(session_id, {}).values())  # oldest first
        return {"session_id": session_id, "count": len(notes), "notes": notes}

    def create_note(self, session_id, title, content, clue_ids, suspect_ids) -> dict:
        runtime, state = self._check_session(session_id)
        self._check_links(runtime, state, clue_ids, suspect_ids)

        with self._lock:
            notebook = self._notebooks.setdefault(session_id, {})
            if len(notebook) >= MAX_NOTES_PER_SESSION:
                raise ApiError(409, "NOTE_LIMIT_REACHED", "Too many notes. Delete one first")
            now = datetime.now(timezone.utc).isoformat()
            note = {
                "note_id": "note_" + uuid.uuid4().hex[:12],
                "title": title,
                "content": content,
                "linked_clue_ids": clue_ids,
                "linked_suspect_ids": suspect_ids,
                "created_at": now,
                "updated_at": now,
            }
            notebook[note["note_id"]] = note
        return note

    def get_note(self, session_id: str, note_id: str) -> dict:
        self._check_session(session_id)
        with self._lock:
            return self._find_note(session_id, note_id)

    def update_note(self, session_id, note_id, title, content, clue_ids, suspect_ids) -> dict:
        """Replace the note's text and links. The note keeps its ID and creation time."""
        runtime, state = self._check_session(session_id)
        self._check_links(runtime, state, clue_ids, suspect_ids)

        with self._lock:
            old = self._find_note(session_id, note_id)
            new = {
                **old,
                "title": title,
                "content": content,
                "linked_clue_ids": clue_ids,
                "linked_suspect_ids": suspect_ids,
                "updated_at": datetime.now(timezone.utc).isoformat(),
            }
            self._notebooks[session_id][note_id] = new
        return new

    def delete_note(self, session_id: str, note_id: str) -> dict:
        self._check_session(session_id)
        with self._lock:
            self._find_note(session_id, note_id)  # raises 404 if missing
            del self._notebooks[session_id][note_id]
        return {"session_id": session_id, "note_id": note_id, "deleted": True}

    def forget(self, session_id: str) -> None:
        """Throw away a whole notebook. Called when the game session itself is deleted."""
        with self._lock:
            self._notebooks.pop(session_id, None)
