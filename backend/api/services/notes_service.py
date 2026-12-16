"""Notes service: the detective's notebook for one game session (Sprint 3, S3-UI-01).

Each session has ONE notes document, made of three parts:

    suspect_hypotheses  who the player suspects, with a stance and a short reason
    motive_draft        the player's draft of the motive
    annotations         free comments, optionally attached to a clue the player has discovered

The document is kept in memory, like game sessions, so it is lost when the backend restarts.
It never touches ``GameState``, and saving it never changes the game revision.

Two separate revisions protect a save. Both are optional, and both answer 409 when they are stale:

    revision        the GAME session revision. Refuses the save if the game has moved on since the client
                    loaded. (Sprint 3 backlog: "optimistic concurrency via session revision".)
    notes_revision  the NOTEBOOK's own revision: 0 when nothing was saved, then +1 on every save. Refuses the
                    save if someone else saved the notes since the client loaded, so two tabs or devices
                    can never silently overwrite each other.
"""

from __future__ import annotations

from datetime import datetime, timezone

from ..errors import ApiError, revision_conflict
from .guards import SessionGuards
from .runtime import RuntimeRegistry


class NoteService:
    def __init__(self, registry: RuntimeRegistry, guards: SessionGuards) -> None:
        self._registry = registry  # used to look up game sessions
        self._guards = guards  # the same lock the game uses, so a check and its save cannot be split up
        self._notebooks: dict[str, dict] = {}  # session_id -> saved notes document

    @staticmethod
    def _present(session_id: str, revision: int, saved: dict | None) -> dict:
        """Build the response. A session with no saved notes gets an empty notebook."""
        saved = saved or {
            "notes_revision": 0,
            "updated_at": None,
            "suspect_hypotheses": [],
            "motive_draft": "",
            "annotations": [],
        }
        return {"session_id": session_id, "revision": revision, **saved}

    def get_notes(self, session_id: str) -> dict:
        with self._guards.commit():
            _, state = self._registry.find_session(session_id)  # 404 SESSION_NOT_FOUND
            return self._present(session_id, state.revision, self._notebooks.get(session_id))

    def save_notes(
        self,
        session_id: str,
        expected_revision: int | None,
        expected_notes_revision: int | None,
        suspect_hypotheses: list[dict],
        motive_draft: str,
        annotations: list[dict],
    ) -> dict:
        """Replace the whole notes document of the session."""
        with self._guards.commit():  # check and save happen together: nobody can slip in between
            runtime, state = self._registry.find_session(session_id)
            saved = self._notebooks.get(session_id)
            notes_revision = saved["notes_revision"] if saved else 0

            # 1. Is the client looking at an old version of the game, or of the notes?
            if expected_revision is not None and expected_revision != state.revision:
                raise revision_conflict(expected_revision, state.revision)
            if expected_notes_revision is not None and expected_notes_revision != notes_revision:
                raise revision_conflict(
                    expected_notes_revision,
                    notes_revision,
                    code="NOTES_REVISION_CONFLICT",
                    message="The notes were saved by another request. Reload the notes and try again",
                )

            # 2. Do the suspects and clues in the notes check out?
            for hypothesis in suspect_hypotheses:
                if not runtime.engine.case.has_suspect(hypothesis["suspect_id"]):
                    raise ApiError(404, "NPC_NOT_FOUND", "The requested NPC does not exist")
            for annotation in annotations:
                clue_id = annotation["clue_id"]
                # Anything the player has not discovered gets the SAME answer, whether or not the clue exists,
                # so notes cannot be used to find out which clue IDs are real.
                if clue_id is not None and clue_id not in state.discovered_clue_ids:
                    raise ApiError(403, "CLUE_NOT_DISCOVERED", "Only clues you have discovered can be annotated")

            # 3. Save.
            saved = {
                "notes_revision": notes_revision + 1,
                "updated_at": datetime.now(timezone.utc).isoformat(),
                "suspect_hypotheses": suspect_hypotheses,
                "motive_draft": motive_draft,
                "annotations": annotations,
            }
            self._notebooks[session_id] = saved
            return self._present(session_id, state.revision, saved)

    def has_notes(self, session_id: str) -> bool:
        """True if this session still has a saved notebook in memory (used to check clean-up)."""
        return session_id in self._notebooks

    def forget(self, session_id: str) -> None:
        """Throw away a session's notes. Called when the game session itself is deleted."""
        self._notebooks.pop(session_id, None)
