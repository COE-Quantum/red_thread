"""Notes endpoints: the detective's notebook (Sprint 3, task S3-UI-01).

    GET /sessions/{id}/notes   read the notes document of this session
    PUT /sessions/{id}/notes   replace the notes document (send the whole thing every time)

Handlers only validate input, call one ``NoteService`` method and wrap the result.
"""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter
from pydantic import BaseModel, ConfigDict, Field, StrictInt, field_validator

from ..dependencies import NoteSvc, RequestId
from ..envelope import success
from ._common import ERROR_RESPONSES, SessionIdPath

router = APIRouter(tags=["Notes"], responses=ERROR_RESPONSES)


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)  # unknown fields are rejected


class SuspectHypothesis(_Strict):
    """What the player thinks about one suspect."""

    suspect_id: str = Field(min_length=1, max_length=128)
    stance: Literal["prime_suspect", "suspicious", "unsure", "cleared"]
    reasoning: str = Field(default="", max_length=300)


class Annotation(_Strict):
    """A free comment. Give a clue_id to attach it to a clue you have discovered."""

    clue_id: str | None = Field(default=None, min_length=1, max_length=128)
    text: str = Field(min_length=1, max_length=300)


class NotesBody(_Strict):
    expected_revision: StrictInt | None = Field(
        default=None, ge=0, description="The GAME session revision the client last saw (`revision` from GET)."
    )
    expected_notes_revision: StrictInt | None = Field(
        default=None,
        ge=0,
        description="The NOTEBOOK revision the client last saw (`notes_revision` from GET or PUT). "
        "Stops two tabs from overwriting each other.",
    )
    suspect_hypotheses: list[SuspectHypothesis] = Field(default_factory=list, max_length=10)
    motive_draft: str = Field(default="", max_length=1000)
    annotations: list[Annotation] = Field(default_factory=list, max_length=25)

    @field_validator("suspect_hypotheses")
    @classmethod
    def _one_per_suspect(cls, value: list[SuspectHypothesis]) -> list[SuspectHypothesis]:
        ids = [item.suspect_id for item in value]
        if len(set(ids)) != len(ids):
            raise ValueError("only one hypothesis per suspect")
        return value


@router.get(
    "/sessions/{session_id}/notes",
    summary="Read the notes of this session",
    description="A session with no saved notes returns an empty notebook (`notes_revision` 0). "
    "`revision` is the game session revision, `notes_revision` is the notebook's own revision.",
)
def get_notes(session_id: SessionIdPath, request_id: RequestId, notes: NoteSvc):
    return success(request_id, notes.get_notes(session_id))


@router.put(
    "/sessions/{session_id}/notes",
    summary="Save the notes of this session (replaces everything)",
    description="Send `expected_notes_revision` to refuse the save if the notes were saved elsewhere "
    "(409 NOTES_REVISION_CONFLICT), and/or `expected_revision` to refuse it if the game has moved on "
    "(409 REVISION_CONFLICT). Only discovered clues can be annotated. "
    "Saving notes does not change the game revision.",
)
def save_notes(session_id: SessionIdPath, body: NotesBody, request_id: RequestId, notes: NoteSvc):
    saved = notes.save_notes(
        session_id,
        body.expected_revision,
        body.expected_notes_revision,
        [item.model_dump() for item in body.suspect_hypotheses],
        body.motive_draft,
        [item.model_dump() for item in body.annotations],
    )
    return success(request_id, saved)
