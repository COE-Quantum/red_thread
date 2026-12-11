"""HTTP endpoints. Handlers only validate input, call one service method and wrap the result."""

from fastapi import APIRouter

from . import cases, clues, dialogue, health, notes, progression, sessions, suspects, timeline

__all__ = ["build_api_router"]


def build_api_router(dialogue_streaming: bool = False) -> APIRouter:
    router = APIRouter()
        for module in (health, cases, suspects, timeline, clues, sessions, notes, dialogue, progression):
        router.include_router(module.router)
    if dialogue_streaming:
        router.include_router(dialogue.stream_router)
    return router
