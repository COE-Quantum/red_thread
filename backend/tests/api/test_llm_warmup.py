"""The API loads the model into memory when it starts, so the first question is not a cold start."""

from __future__ import annotations

import threading

from fastapi.testclient import TestClient

from api.app import create_app
from api.config import Settings
from src.llm.engine_runner import EngineUnavailableError

from .conftest import API, FakeLLMEngine, make_settings


class WarmableEngine(FakeLLMEngine):
    def __init__(self, fail: bool = False, block: threading.Event | None = None) -> None:
        super().__init__()
        self.fail = fail
        self.block = block
        self.warmups = 0
        self.warmed = threading.Event()

    def warmup(self):
        self.warmups += 1
        if self.block is not None:
            self.block.wait(timeout=5)
        try:
            if self.fail:
                raise EngineUnavailableError("ollama is not running")
            return {"warm": True, "elapsed_ms": 1.0}
        finally:
            self.warmed.set()


def _start(engine, **settings):
    app = create_app(make_settings(**settings), llm_engine=engine)
    return TestClient(app, raise_server_exceptions=False)


def test_startup_warms_the_model_once():
    engine = WarmableEngine()
    with _start(engine):
        assert engine.warmed.wait(timeout=5)
    assert engine.warmups == 1


def test_warmup_can_be_disabled():
    engine = WarmableEngine()
    with _start(engine, llm_warmup=False):
        pass
    assert engine.warmups == 0


def test_startup_does_not_wait_for_warmup():
    # Loading a model can take a minute; the API must accept requests meanwhile.
    release = threading.Event()
    engine = WarmableEngine(block=release)
    try:
        with _start(engine) as client:
            assert client.get(f"{API}/health").status_code == 200
            assert not engine.warmed.is_set()
    finally:
        release.set()


def test_failed_warmup_does_not_break_startup():
    engine = WarmableEngine(fail=True)
    with _start(engine) as client:
        assert engine.warmed.wait(timeout=5)
        assert client.get(f"{API}/health").status_code == 200


def test_engine_without_warmup_is_fine():
    with _start(FakeLLMEngine()) as client:
        assert client.get(f"{API}/health").status_code == 200


def test_warmup_setting_from_env():
    assert Settings.from_env({}).llm_warmup is True
    assert Settings.from_env({"API_LLM_WARMUP": "false"}).llm_warmup is False
