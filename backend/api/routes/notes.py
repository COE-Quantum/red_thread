
from __future__ import annotations

from fastapi import APIRouter
from pydantic import BaseModel, ConfigDict, Field

from ..dependencies import NoteSvc, RequestId
from ..envelope import success
from ._common import ERROR_RESPONSES, SessionIdPath

router = APIRouter(tags=["Notes"], responses=ERROR_RESPONSES)


class NoteBody(BaseModel):
    """What the frontend sends when it creates or edits a note."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)  # unknown fields are rejected

    title: str | None = Field(default=None, max_length=120)
    content: str = Field(min_length=1, max_length=2000)
    linked_clue_ids: list[str] = Field(default_factory=list, max_length=10)
    linked_suspect_ids: list[str] = Field(default_factory=list, max_length=10)


@router.get("/sessions/{session_id}/notes", summary="List the notes of this session")
def list_notes(session_id: SessionIdPath, request_id: RequestId, notes: NoteSvc):
    return success(request_id, notes.list_notes(session_id))


@router.post("/sessions/{session_id}/notes", status_code=201, summary="Create a note")
def create_note(session_id: SessionIdPath, body: NoteBody, request_id: RequestId, notes: NoteSvc):
    note = notes.create_note(
        session_id, body.title or None, body.content, body.linked_clue_ids, body.linked_suspect_ids
    )
    return success(request_id, note, status_code=201)


@router.get("/sessions/{session_id}/notes/{note_id}", summary="Read one note")
def get_note(session_id: SessionIdPath, note_id: str, request_id: RequestId, notes: NoteSvc):
    return success(request_id, notes.get_note(session_id, note_id))


@router.put("/sessions/{session_id}/notes/{note_id}", summary="Edit a note (replaces title, text and links)")
def update_note(
    session_id: SessionIdPath, note_id: str, body: NoteBody, request_id: RequestId, notes: NoteSvc
):
    note = notes.update_note(
        session_id, note_id, body.title or None, body.content, body.linked_clue_ids, body.linked_suspect_ids
    )
    return success(request_id, note)


@router.delete("/sessions/{session_id}/notes/{note_id}", summary="Delete a note")
def delete_note(session_id: SessionIdPath, note_id: str, request_id: RequestId, notes: NoteSvc):
    return success(request_id, notes.delete_note(session_id, note_id))
