"""The app's services, built once per app, stored on ``app.state`` and injected into routes.

Nothing is a module-level global, so every test (and every app instance) is isolated.
"""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field
from typing import Annotated, Any

from fastapi import Depends, Request

from src.llm.engine_runner import EngineError, LocalLLMEngine

from .config import Settings
from .services.board_service import BoardService
from .services.dialogue_service import DialogueService
from .services.game_service import GameService
from .services.guards import SessionGuards
from .services.notes_service import NoteService
from .services.runtime import RuntimeRegistry

__all__ = [
    "AppContainer", "build_container", "RequestId", "Container", "Registry", "GameSvc", "DialogueSvc", "NoteSvc",
    "BoardSvc",
]

log = logging.getLogger("redthread.api")


@dataclass(slots=True)
class AppContainer:
    settings: Settings
    registry: RuntimeRegistry
    games: GameService
    dialogue: DialogueService
    notes: NoteService
    boards: BoardService
    started: float = field(default_factory=time.monotonic)

    def close(self) -> None:
        self.dialogue.close()
        self.registry.close()


def _engine_from_environment() -> Any | None:
    """The real LLM engine, or ``None`` if its ``LLM_*`` configuration is invalid."""
    try:
        return LocalLLMEngine()
    except EngineError as exc:
        log.error("LLM engine is not configured correctly: %s", exc)
        return None


def build_container(settings: Settings, llm_engine: Any | None = None) -> AppContainer:
    """Wire the services. ``llm_engine`` lets tests supply a scripted engine (no real LLM)."""
    session_db = settings.session_db_path if settings.session_store == "sqlite" else None
    registry = RuntimeRegistry.load(settings.case_ids, settings.case_data_root, session_db)
    engine = llm_engine if llm_engine is not None else _engine_from_environment()
    guards = SessionGuards()
    return AppContainer(
        settings=settings,
        registry=registry,
        games=GameService(registry, guards, settings.interview_min_turns),
        dialogue=DialogueService(
            registry, guards, engine, settings.dialogue_timeout_s, settings.llm_concurrency,
            reply_validation=settings.reply_validation,
        ),
        notes=NoteService(registry, guards),
        boards=BoardService(registry, guards),
    )


def _container(request: Request) -> AppContainer:
    return request.app.state.container


def _request_id(request: Request) -> str:
    return request.state.request_id


def _registry(request: Request) -> RuntimeRegistry:
    return _container(request).registry


def _games(request: Request) -> GameService:
    return _container(request).games


def _dialogue(request: Request) -> DialogueService:
    return _container(request).dialogue


def _notes(request: Request) -> NoteService:
    return _container(request).notes


def _boards(request: Request) -> BoardService:
    return _container(request).boards


RequestId = Annotated[str, Depends(_request_id)]
Container = Annotated[AppContainer, Depends(_container)]
Registry = Annotated[RuntimeRegistry, Depends(_registry)]
GameSvc = Annotated[GameService, Depends(_games)]
DialogueSvc = Annotated[DialogueService, Depends(_dialogue)]
NoteSvc = Annotated[NoteService, Depends(_notes)]
BoardSvc = Annotated[BoardService, Depends(_boards)]
