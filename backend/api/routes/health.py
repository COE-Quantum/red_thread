from __future__ import annotations

import time

from fastapi import APIRouter

from ..config import API_VERSION, SERVICE_NAME
from ..dependencies import Container, RequestId
from ..envelope import failure, success
from ..schemas.responses import ApiEnvelope, ComponentStatus, HealthData, ReadyData

router = APIRouter(prefix="/health", tags=["Health"])


@router.get("", response_model=ApiEnvelope[HealthData], summary="Is the backend running?")
def health(request_id: RequestId, container: Container):
    uptime = round(time.monotonic() - container.started, 1)
    return success(
        request_id, HealthData(service=SERVICE_NAME, version=API_VERSION, uptime_seconds=uptime)
    )


def _components(container) -> dict[str, ComponentStatus]:
    loaded = len(container.registry.all())
    failed = len(container.registry.failed_case_ids)
    if loaded and not failed:
        cases = ComponentStatus(status="ok", detail=f"{loaded} case(s) loaded")
    elif loaded:
        cases = ComponentStatus(
            status="unavailable", detail=f"{loaded} case(s) loaded, {failed} failed to load"
        )
    else:
        cases = ComponentStatus(status="unavailable", detail="no case could be loaded")
    # Progression and the session store are built together with each loaded case.
    llm_problem = container.dialogue.llm_problem()
    return {
        "case_data": cases,
        "progression": ComponentStatus(
            status="ok" if loaded else "unavailable",
            detail=None if loaded else "no progression gate available",
        ),
        "session_store": ComponentStatus(
            status="ok" if loaded else "unavailable",
            detail="in-memory (sessions are lost when the backend restarts)" if loaded else None,
        ),
        "llm": ComponentStatus(status="ok")
        if llm_problem is None
        else ComponentStatus(status="unavailable", detail=llm_problem),
    }


@router.get(
    "/ready",
    response_model=ApiEnvelope[ReadyData],
    summary="Are the game components initialized and ready?",
    responses={503: {"model": ApiEnvelope[None], "description": "Not ready"}},
)
def ready(request_id: RequestId, container: Container):
    components = _components(container)
    if all(c.status == "ok" for c in components.values()):
        return success(request_id, ReadyData(ready=True, components=components))
    details = [f"{name}: {c.status}" + (f" ({c.detail})" if c.detail else "")
               for name, c in components.items() if c.status != "ok"]
    return failure(request_id, 503, "NOT_READY", "The backend is not ready to serve games", details)
