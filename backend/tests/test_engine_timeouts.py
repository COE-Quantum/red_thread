"""Timeout behaviour of LocalLLMEngine against a real local HTTP server that streams like Ollama.

These cover the "late reply / fallback on the first question" problem:
* time-to-first-token (model load + prompt processing) gets its own, longer budget;
* the short read timeout still applies to silences *between* tokens;
* the engine stops treating the model as warm once Ollama's keep_alive has expired.
"""

from __future__ import annotations

import json
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from src.llm.engine_runner import EngineConfig, LocalLLMEngine, parse_keep_alive


class _FakeOllama(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    # Set per test: seconds before the first chunk, and seconds between later chunks.
    first_delay = 0.0
    gap_delay = 0.0
    tokens = ('{"content": "Hi"', ', "cited_fact_ids": []', ', "cited_clue_ids": []}')
    requests_seen: list = []

    def log_message(self, *args):  # keep test output quiet
        pass

    def do_GET(self):
        body = json.dumps({"models": [{"name": "m"}]}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        length = int(self.headers.get("Content-Length", 0))
        payload = json.loads(self.rfile.read(length) or b"{}")
        type(self).requests_seen.append(payload)
        time.sleep(self.first_delay)
        if not payload.get("stream"):
            body = json.dumps({"response": "x", "done": True}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        # Like Ollama: HTTP/1.1 chunked NDJSON, one chunk per token.
        self.send_response(200)
        self.send_header("Content-Type", "application/x-ndjson")
        self.send_header("Transfer-Encoding", "chunked")
        self.end_headers()
        try:
            for index, token in enumerate(self.tokens):
                if index:
                    time.sleep(self.gap_delay)
                self._chunk(json.dumps({"response": token, "done": False}) + "\n")
            self._chunk(json.dumps({"response": "", "done": True, "done_reason": "stop"}) + "\n")
            self.wfile.write(b"0\r\n\r\n")
            self.wfile.flush()
        except (ConnectionError, OSError):
            pass  # the client gave up (that is what some tests check)

    def _chunk(self, text: str) -> None:
        data = text.encode()
        self.wfile.write(f"{len(data):x}\r\n".encode() + data + b"\r\n")
        self.wfile.flush()


class _Server:
    def __enter__(self):
        _FakeOllama.requests_seen = []
        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), _FakeOllama)
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()
        return f"http://127.0.0.1:{self.httpd.server_address[1]}"

    def __exit__(self, *exc):
        self.httpd.shutdown()
        self.httpd.server_close()


def _run(engine: LocalLLMEngine):
    events = list(engine.stream_generate("prompt"))
    return events[-1]


def _engine(url: str, **overrides) -> LocalLLMEngine:
    base = dict(
        ollama_url=url, ollama_model="m", connect_timeout_s=2.0, read_timeout_s=0.5,
        first_token_timeout_s=3.0, total_deadline_s=5.0, cold_start_timeout_s=5.0,
    )
    base.update(overrides)
    return LocalLLMEngine(EngineConfig(**base))


class FirstTokenTimeoutTests(unittest.TestCase):
    def tearDown(self):
        _FakeOllama.first_delay = 0.0
        _FakeOllama.gap_delay = 0.0

    def test_warm_engine_waits_for_slow_prompt_processing(self):
        # Prompt processing takes longer than the 0.5 s between-token timeout but less than
        # the 3 s first-token budget: this used to become ENGINE_TIMEOUT -> fallback.
        _FakeOllama.first_delay = 1.2
        with _Server() as url:
            engine = _engine(url)
            engine.mark_warm()
            last = _run(engine)
        self.assertEqual(last["type"], "complete", last)

    def test_first_token_slower_than_budget_times_out(self):
        _FakeOllama.first_delay = 1.5
        with _Server() as url:
            engine = _engine(url, first_token_timeout_s=0.6)
            engine.mark_warm()
            last = _run(engine)
        self.assertEqual(last["type"], "error")
        self.assertEqual(last["error"]["code"], "ENGINE_TIMEOUT")

    def test_silence_between_tokens_still_uses_short_read_timeout(self):
        _FakeOllama.gap_delay = 1.5  # > read_timeout_s (0.5) but < first_token_timeout_s (3)
        with _Server() as url:
            engine = _engine(url)
            engine.mark_warm()
            last = _run(engine)
        self.assertEqual(last["type"], "error")
        self.assertEqual(last["error"]["code"], "ENGINE_TIMEOUT")

    def test_total_deadline_does_not_count_time_to_first_token(self):
        # 1.2 s of prompt processing + quick tokens must fit even with a 1 s generation deadline.
        _FakeOllama.first_delay = 1.2
        with _Server() as url:
            engine = _engine(url, total_deadline_s=1.0)
            engine.mark_warm()
            last = _run(engine)
        self.assertEqual(last["type"], "complete", last)


class KeepAliveTests(unittest.TestCase):
    def test_parse_keep_alive(self):
        self.assertEqual(parse_keep_alive("5m"), 300.0)
        self.assertEqual(parse_keep_alive("30s"), 30.0)
        self.assertEqual(parse_keep_alive("1h"), 3600.0)
        self.assertEqual(parse_keep_alive("90"), 90.0)
        self.assertIsNone(parse_keep_alive("-1"))        # never unloaded
        self.assertEqual(parse_keep_alive("0"), 0.0)     # unloaded right away

    def test_warm_state_expires_after_keep_alive(self):
        now = [1000.0]
        engine = LocalLLMEngine(EngineConfig(keep_alive="5m"), clock=lambda: now[0])
        engine.mark_warm()
        self.assertTrue(engine.is_warm)
        now[0] += 299
        self.assertTrue(engine.is_warm)
        now[0] += 2  # 301 s idle: Ollama has unloaded the model
        self.assertFalse(engine.is_warm)

    def test_each_successful_generation_refreshes_keep_alive(self):
        now = [1000.0]
        with _Server() as url:
            engine = LocalLLMEngine(
                EngineConfig(ollama_url=url, ollama_model="m", keep_alive="5m"), clock=lambda: now[0]
            )
            engine.mark_warm()
            now[0] += 200
            self.assertEqual(_run(engine)["type"], "complete")
            now[0] += 200  # 400 s since warm-up, 200 s since last use
            self.assertTrue(engine.is_warm)

    def test_infinite_keep_alive_never_expires(self):
        now = [0.0]
        engine = LocalLLMEngine(EngineConfig(keep_alive="-1"), clock=lambda: now[0])
        engine.mark_warm()
        now[0] += 10**7
        self.assertTrue(engine.is_warm)

    def test_expired_engine_uses_cold_start_budget(self):
        # After keep_alive the model must be reloaded: allow the cold-start budget, not 3 s.
        _FakeOllama.first_delay = 1.2
        now = [0.0]
        try:
            with _Server() as url:
                engine = LocalLLMEngine(
                    EngineConfig(ollama_url=url, ollama_model="m", keep_alive="5m",
                                 read_timeout_s=0.5, first_token_timeout_s=0.6,
                                 cold_start_timeout_s=5.0),
                    clock=lambda: now[0],
                )
                engine.mark_warm()
                now[0] += 400
                self.assertEqual(_run(engine)["type"], "complete")
        finally:
            _FakeOllama.first_delay = 0.0

    def test_default_keep_alive_is_thirty_minutes(self):
        self.assertEqual(EngineConfig().keep_alive, "30m")


if __name__ == "__main__":
    unittest.main()
