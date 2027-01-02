"""Notes service: the detective's notebook for one game session (Sprint 3, S3-UI-01).

Each session has ONE notes document, made of three parts:

    suspect_hypotheses  who the player suspects, with a stance and a short reason
    motive_draft        the player's draft of the motive
    annotations         free comments, optionally attached to a clue the player has discovered

The document is part of the stored ``GameSession``: it is kept, lost and deleted together with it.
It never touches ``GameState``, and saving it never changes the game revision.

Two separate revisions protect a save. Both are optional, and both answer 409 when they are stale:

    revision        the GAME session revision. Refuses the save if the game has moved on since the client
                    loaded. (Sprint 3 backlog: "optimistic concurrency via session revision".)
    notes_revision  the NOTEBOOK's own revision: 0 when nothing was saved, then +1 on every save. Refuses the
                    save if someone else saved the notes since the client loaded, so two tabs or devices
                    can never silently overwrite each other.
"""

from __future__ import annotations

from dataclasses import asdict
from datetime import datetime, timezone

from shared.contracts.notes import Annotation, SessionNotes, SuspectHypothesis

from ..errors import ApiError, revision_conflict
from .guards import SessionGuards
from .runtime import RuntimeRegistry


class NoteService:
    def __init__(self, registry: RuntimeRegistry, guards: SessionGuards) -> None:
        self._registry = registry  # used to look up game sessions
        self._guards = guards  # the same lock the game uses, so a check and its save cannot be split up

    @staticmethod
    def _present(session_id: str, revision: int, notes: SessionNotes) -> dict:
        """Build the response. A session with no saved notes gets an empty notebook."""
        return {
            "session_id": session_id,
            "revision": revision,
            "notes_revision": notes.notes_revision,
            "updated_at": notes.updated_at.isoformat() if notes.updated_at else None,
            "suspect_hypotheses": [asdict(item) for item in notes.suspect_hypotheses],
            "motive_draft": notes.motive_draft,
            "annotations": [asdict(item) for item in notes.annotations],
        }

    def get_notes(self, session_id: str) -> dict:
        with self._guards.commit():
            runtime, state = self._registry.find_session(session_id)  # 404 SESSION_NOT_FOUND
            return self._present(session_id, state.revision, runtime.manager.get_notes(session_id))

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
            notes_revision = runtime.manager.get_notes(session_id).notes_revision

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
                if hypothesis["suspect_id"] not in runtime.authorization.met_suspect_ids(state):
                    raise ApiError(404, "NPC_NOT_FOUND", "The requested NPC does not exist")
            for annotation in annotations:
                clue_id = annotation["clue_id"]
                # Anything the player has not discovered gets the SAME answer, whether or not the clue exists,
                # so notes cannot be used to find out which clue IDs are real.
                if clue_id is not None and clue_id not in state.discovered_clue_ids:
                    raise ApiError(403, "CLUE_NOT_DISCOVERED", "Only clues you have discovered can be annotated")

            # 3. Save.
            saved = SessionNotes(
                notes_revision=notes_revision + 1,
                updated_at=datetime.now(timezone.utc),
                suspect_hypotheses=tuple(SuspectHypothesis(**item) for item in suspect_hypotheses),
                motive_draft=motive_draft,
                annotations=tuple(Annotation(**item) for item in annotations),
            )
            runtime.manager.save_notes(session_id, saved)
            return self._present(session_id, state.revision, saved)
