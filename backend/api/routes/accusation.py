from fastapi import APIRouter

from ..dependencies import GameSvc, RequestId
from ..envelope import success
from ..schemas.requests import AccusationRequest
from ..schemas.responses import ApiEnvelope, ResolutionData
from ._common import ERROR_RESPONSES, SessionIdPath

router = APIRouter(prefix="/sessions", tags=["Accusation"], responses=ERROR_RESPONSES)


@router.post(
    "/{session_id}/accuse",
    response_model=ApiEnvelope[ResolutionData],
)
def submit_accusation(
    session_id: SessionIdPath,
    body: AccusationRequest,
    request_id: RequestId,
    games: GameSvc,
):
    result = games.accuse(
        session_id,
        body.suspect_id,
        body.motive_id,
        body.supporting_clue_ids,
        body.expected_revision,
    )
    return success(request_id, result)


@router.get(
    "/{session_id}/resolution",
    response_model=ApiEnvelope[ResolutionData],
)
def get_resolution(
    session_id: SessionIdPath,
    request_id: RequestId,
    games: GameSvc,
):
    return success(request_id, games.get_resolution(session_id))