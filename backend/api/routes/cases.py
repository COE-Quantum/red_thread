"""Public case information (no session needed): straight from the loaded case + presenters."""

from __future__ import annotations

from fastapi import APIRouter

from ..dependencies import Container, Registry, RequestId
from src.case_engine.accusation_evaluator import load_canonical_resolution
from pydantic import BaseModel
from ..envelope import success
from ..presenters import present_event, present_fact, present_suspect
from ..schemas.responses import (
    ApiEnvelope,
    CaseDetail,
    CaseSummary,
    FactPublic,
    ListData,
    SuspectPublic,
    TimelineEventPublic,
)
from ._common import ERROR_RESPONSES, CaseIdPath

router = APIRouter(prefix="/cases", tags=["Cases"], responses=ERROR_RESPONSES)

class MotiveOptionPublic(BaseModel):
    motive_id: str
    text: str

@router.get("/{case_id}/motive-options", response_model=ApiEnvelope[ListData[MotiveOptionPublic]])
def list_motive_options(case_id: CaseIdPath, request_id: RequestId, registry: Registry, container: Container):
    engine = registry.get(case_id).engine
    resolution = load_canonical_resolution(engine, container.settings.case_data_root)
    items = [MotiveOptionPublic(motive_id=option.motive_id, text=option.text) for option in resolution.motive_options]
    return _list(request_id, MotiveOptionPublic, items)


def _list(request_id: str, model, items: list):
    return success(request_id, ListData[model](items=items, count=len(items)))


@router.get("", response_model=ApiEnvelope[ListData[CaseSummary]], summary="List playable cases")
def list_cases(request_id: RequestId, registry: Registry):
    items = [
        CaseSummary(case_id=rt.case_id, title=rt.engine.case.title, playable=True)
        for rt in registry.all()
    ]
    return _list(request_id, CaseSummary, items)


@router.get("/{case_id}", response_model=ApiEnvelope[CaseDetail], summary="Case metadata")
def get_case(case_id: CaseIdPath, request_id: RequestId, registry: Registry):
    case = registry.get(case_id).engine.case
    return success(
        request_id,
        CaseDetail(
            case_id=case.case_id,
            title=case.title,
            playable=True,
            description=case.description,
            suspect_count=len(case.suspect_ids),
        ),
    )


@router.get(
    "/{case_id}/facts",
    response_model=ApiEnvelope[ListData[FactPublic]],
    summary="Public background facts",
    description="Only baseline facts known at the start of the investigation. Evidence-linked, "
    "stage-gated and secret facts are never returned.",
)
def list_facts(case_id: CaseIdPath, request_id: RequestId, registry: Registry):
    rt = registry.get(case_id)
    return _list(request_id, FactPublic, [present_fact(rt.engine.get_fact(f)) for f in rt.public.fact_ids])


@router.get(
    "/{case_id}/suspects",
    response_model=ApiEnvelope[ListData[SuspectPublic]],
    summary="Suspects (public profile)",
)
def list_suspects(case_id: CaseIdPath, request_id: RequestId, registry: Registry):
    rt = registry.get(case_id)
    return _list(request_id, SuspectPublic, [present_suspect(s) for s in rt.engine.list_suspects()])


@router.get(
    "/{case_id}/timeline",
    response_model=ApiEnvelope[ListData[TimelineEventPublic]],
    summary="Public timeline (backstory only)",
    description="Events whose facts are all public background. Events describing the crime "
    "itself are withheld. Items follow the case file's declared order, not a verified chronology.",
)
def list_timeline(case_id: CaseIdPath, request_id: RequestId, registry: Registry):
    rt = registry.get(case_id)
    items = [present_event(rt, rt.engine.get_timeline_event(e)) for e in rt.public.event_ids]
    return _list(request_id, TimelineEventPublic, items)

