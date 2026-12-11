
from __future__ import annotations

from datetime import datetime, timezone

from ..errors import ApiError
from .guards import SessionGuards
from .runtime import RuntimeRegistry


class NoteService:
    def __init__(self, registry: RuntimeRegistry, guards: SessionGuards) -> None:
        self._registry = registry  # used to look up game sessions
        self._guards = guards  # the same lock the game uses, so the revision cannot change mid-save
        self._notebooks: dict[str, dict] = {}  # session_id -> saved notes document

    @staticmethod
    def _present(session_id: str, revision: int, saved: dict | None) -> dict:
        """Build the response. A session with no saved notes gets an empty notebook."""
        saved = saved or {"updated_at": None, "suspect_hypotheses": [], "motive_draft": "", "annotations": []}
        return {"session_id": session_id, "revision": revision, **saved}

    def get_notes(self, session_id: str) -> dict:
        with self._guards.commit():
            _, state = self._registry.find_session(session_id)  # 404 SESSION_NOT_FOUND
            return self._present(session_id, state.revision, self._notebooks.get(session_id))

    def save_notes(self, session_id, expected_revision, suspect_hypotheses, motive_draft, annotations) -> dict:
        """Replace the whole notes document of the session."""
        with self._guards.commit():
            runtime, state = self._registry.find_session(session_id)

            # 1. Is the client looking at an old version of the game?
            if expected_revision is not None and expected_revision != state.revision:
                raise ApiError(
                    409,
                    "REVISION_CONFLICT",
                    "The game state was changed by another request. Reload the session and try again",
                    (f"expected_revision={expected_revision}", f"current_revision={state.revision}"),
                )

            # 2. Do the suspects and clues in the notes really exist?
            for hypothesis in suspect_hypotheses:
                if not runtime.engine.case.has_suspect(hypothesis["suspect_id"]):
                    raise ApiError(404, "NPC_NOT_FOUND", "The requested NPC does not exist")
            for annotation in annotations:
                clue_id = annotation["clue_id"]
                if clue_id is None:
                    continue  # a general comment, not attached to a clue
                if not runtime.engine.case.has_clue(clue_id):
                    raise ApiError(404, "CLUE_NOT_FOUND", "The requested clue does not exist")
                # Only discovered clues, so notes cannot be used to find out hidden clue IDs.
                if clue_id not in state.discovered_clue_ids:
                    raise ApiError(403, "CLUE_NOT_DISCOVERED", "Only clues you have discovered can be annotated")

            # 3. Save.
            saved = {
                "updated_at": datetime.now(timezone.utc).isoformat(),
                "suspect_hypotheses": suspect_hypotheses,
                "motive_draft": motive_draft,
                "annotations": annotations,
            }
            self._notebooks[session_id] = saved
            return self._present(session_id, state.revision, saved)

    def forget(self, session_id: str) -> None:
        """Throw away a session's notes. Called when the game session itself is deleted."""
        self._notebooks.pop(session_id, None)
