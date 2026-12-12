"""LocalLLMEngine against a small local HTTP server that streams like Ollama."""

from __future__ import annotations

import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from src.llm.engine_runner import EngineConfig, LocalLLMEngine


@pytest.fixture
def ollama():
    """A fake Ollama. ``server.delay`` is the silence (seconds) before its first token."""

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):  # keep test output quiet
            pass

        def do_POST(self):
            self.rfile.read(int(self.headers["Content-Length"]))
            time.sleep(self.server.delay)
            lines = [{"response": "I was "}, {"response": "at home."}, {"done": True, "eval_count": 5}]
            try:
                self.send_response(200)
                self.end_headers()
                for line in lines:
                    self.wfile.write(json.dumps(line).encode() + b"\n")
            except OSError:
                pass  # the client gave up, which the timeout test expects

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    server.delay = 0.0
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield server
    server.shutdown()
    server.server_close()


def _engine(server, **timeouts) -> LocalLLMEngine:
    url = f"http://127.0.0.1:{server.server_address[1]}"
    return LocalLLMEngine(EngineConfig(ollama_url=url, ollama_model="m", **timeouts))


def test_stream_yields_tokens_then_the_complete_text(ollama):
    events = list(_engine(ollama).stream_generate("prompt"))
    assert [e["type"] for e in events] == ["token", "token", "complete"]
    assert [e["token"] for e in events[:2]] == ["I was ", "at home."]
    assert events[0]["ttft_ms"] > 0 and events[1]["ttft_ms"] is None
    assert events[-1]["text"] == "I was at home." and events[-1]["truncated"] is False


def test_slow_first_token_is_allowed_while_loading_but_times_out_once_warm(ollama):
    ollama.delay = 0.8
    engine = _engine(ollama, read_timeout_s=0.2, cold_start_timeout_s=10.0)
    assert list(engine.stream_generate("prompt"))[-1]["type"] == "complete"  # model still loading
    last = list(engine.stream_generate("prompt"))[-1]
    assert last["type"] == "error" and last["error"]["code"] == "ENGINE_TIMEOUT"
