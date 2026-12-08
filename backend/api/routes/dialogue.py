from __future__ import annotations

from fastapi import APIRouter
from fastapi.responses import StreamingResponse

from ..dependencies import DialogueSvc, RequestId
from ..envelope import success
from ._common import ERROR_RESPONSES, SessionIdPath
from ..schemas.requests import DialogueTurnRequest
from ..schemas.responses import ApiEnvelope, DialogueData

router = APIRouter(tags=["Dialogue"], responses=ERROR_RESPONSES)


@router.post(
    "/sessions/{session_id}/dialogue",
    response_model=ApiEnvelope[DialogueData],
    summary="Ask an NPC a question",
    description="Runs the full backend pipeline (progression authorization, LLM, response "
    "validation) and stores both lines in the session history. This call can take several "
    "seconds; set a generous client timeout.",
)
def post_dialogue(
    session_id: SessionIdPath, body: DialogueTurnRequest, request_id: RequestId, dialogue: DialogueSvc
):
    return success(
        request_id,
        dialogue.take_turn(
            session_id=session_id,
            npc_id=body.npc_id,
            message=body.message,
            presented_clue_ids=body.presented_clue_ids,
            expected_revision=body.expected_revision,
            request_id=request_id,
        ),
    )


# Registered unless API_DIALOGUE_STREAMING=false (see routes/__init__.py).
stream_router = APIRouter(tags=["Dialogue"], responses=ERROR_RESPONSES)


@stream_router.post(
    "/sessions/{session_id}/dialogue/stream",
    summary="Ask an NPC a question and stream the reply (Server-Sent Events)",
    description="Same rules and checks as `POST /dialogue`. Errors found before the model runs "
    "are normal JSON envelopes. Otherwise the response is `text/event-stream`: `start`, then "
    "`delta` events (`{text}`, already checked for leaks), then one `done` event carrying the "
    "same envelope `POST /dialogue` returns (its `npc_response` is the final text and replaces "
    "the streamed text, e.g. with a fallback line), or one `error` envelope.",
    response_class=StreamingResponse,
)
def post_dialogue_stream(
    session_id: SessionIdPath, body: DialogueTurnRequest, request_id: RequestId, dialogue: DialogueSvc
):
    events = dialogue.stream_turn(
        session_id=session_id,
        npc_id=body.npc_id,
        message=body.message,
        presented_clue_ids=body.presented_clue_ids,
        expected_revision=body.expected_revision,
        request_id=request_id,
    )
    return StreamingResponse(events, media_type="text/event-stream", headers={"X-Accel-Buffering": "no"})
