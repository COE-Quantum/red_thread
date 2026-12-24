"""Sentry reporting: off by default, one issue per failure, and nothing private leaves."""

from __future__ import annotations

import json
import logging

import pytest
import sentry_sdk
from sentry_sdk.transport import Transport

from api.errors import ApiError
from api.observability import init_sentry

from .conftest import API, SAFE_REPLY, FakeLLMEngine, json_reply, new_session, talk

DSN = {"SENTRY_DSN": "http://key@127.0.0.1:9/1"}
QUESTION = "PLAYERTEXT where were you that night?"


class Sent:
    """What Sentry would have received."""

    def __init__(self) -> None:
        self._items: list[tuple[str, dict]] = []

    def add(self, envelope) -> None:
        self._items += [(item.type, item.payload.json) for item in envelope.items]

    def _of(self, kind: str) -> list[dict]:
        sentry_sdk.flush(2)
        return [payload for item, payload in self._items if item == kind]

    @property
    def events(self) -> list[dict]:
        return self._of("event")

    @property
    def spans(self) -> list[dict]:
        return [span for batch in self._of("span") for span in batch["items"]]

    @property
    def logs(self) -> list[dict]:
        return [log for batch in self._of("log") for log in batch["items"]]

    @property
    def text(self) -> str:
        sentry_sdk.flush(2)
        return json.dumps(self._items, default=str)


@pytest.fixture
def start_sentry():
    def start(**env) -> Sent:
        sent = Sent()

        class FakeTransport(Transport):
            def capture_envelope(self, envelope) -> None:
                sent.add(envelope)

        assert init_sentry({**DSN, **env}, transport=FakeTransport)
        return sent

    root = logging.getLogger()
    level = root.level
    root.setLevel(logging.INFO)
    yield start
    root.setLevel(level)
    sentry_sdk.get_client().close(timeout=0)
    sentry_sdk.get_global_scope().set_client(None)


def ask_stream(client, sid: str, message: str = QUESTION):
    return client.post(
        f"{API}/sessions/{sid}/dialogue/stream", json={"npc_id": "suspect_001", "message": message}
    )


def attr(item: dict, name: str):
    return item["attributes"].get(name, {}).get("value")


def test_off_without_a_dsn(make_client):
    assert init_sentry({}) is False
    assert init_sentry({"SENTRY_DSN": "  "}) is False
    client = make_client()
    talk(client, new_session(client))
    assert not sentry_sdk.is_initialized()


@pytest.mark.parametrize("rate", ["1.5", "-1", "often"])
def test_bad_sample_rate_is_refused(rate):
    with pytest.raises(ValueError, match="SENTRY_TRACES_SAMPLE_RATE"):
        init_sentry({**DSN, "SENTRY_TRACES_SAMPLE_RATE": rate})
    assert not sentry_sdk.is_initialized()


def test_each_server_failure_is_one_issue_with_its_request_id(start_sentry, make_client):
    sent = start_sentry()
    client = make_client(FakeLLMEngine(healthy=False))

    @client.app.get("/crash")
    def crash():
        private = "PLAYERTEXT in a local variable"
        raise RuntimeError(f"broken {len(private)}")

    @client.app.get("/unavailable")
    def unavailable():
        raise ApiError(503, "LLM_TIMEOUT", "slow")

    sid = new_session(client)
    for call in (
        lambda: client.get("/crash"),
        lambda: client.get("/unavailable"),
        lambda: talk(client, sid, message=QUESTION),
        lambda: ask_stream(client, sid),
    ):
        before = len(sent.events)
        response = call()
        new = sent.events[before:]
        assert len(new) == 1
        assert new[0]["tags"]["request_id"] == response.headers["x-request-id"]
    assert '"vars"' not in sent.text  # local variables; the source line itself is not private


def test_refused_requests_are_not_issues(start_sentry, make_client):
    sent = start_sentry()
    client = make_client()
    sid = new_session(client)
    assert client.get(f"{API}/sessions/missing").status_code == 404
    assert client.post(f"{API}/sessions/{sid}/dialogue", json={}).status_code == 422
    assert sent.events == []


def test_no_private_text_in_logs_traces_or_issues(start_sentry, make_client):
    sent = start_sentry()
    engine = FakeLLMEngine()
    client = make_client(engine)
    sid = new_session(client)
    talk(client, sid, message=QUESTION)
    assert "event: done" in ask_stream(client, sid, "PLAYERTEXT and after dinner?").text
    client.get(f"{API}/sessions/{sid}/history?limit=5")
    engine.healthy = False
    ask_stream(client, sid, "PLAYERTEXT are you still there?")
    assert sent.logs and sent.spans and sent.events
    for private in ("PLAYERTEXT", SAFE_REPLY, sid, engine.prompts[0][:60]):
        assert private not in sent.text


@pytest.mark.parametrize("stream", [False, True], ids=["json", "stream"])
@pytest.mark.parametrize("raw, code", [
    (json_reply(facts=["MODELTEXT the butler hid the knife"]), "UNAUTHORISED_CITATION"),
    (json_reply(clues=["MODELTEXT the butler hid the knife"]), "UNAUTHORISED_CITATION"),
    ("MODELTEXT the butler hid the knife", None),  # not JSON
    ('{"content": ["MODELTEXT"], "cited_fact_ids": "MODELTEXT"}', None),  # wrong types
], ids=["fact", "clue", "not-json", "bad-fields"])
def test_rejected_replies_are_logged_without_the_models_words(
    start_sentry, make_client, raw, code, stream
):
    sent = start_sentry()
    client = make_client(FakeLLMEngine(lambda prompt: raw), reply_validation=True)
    sid = new_session(client)
    response = ask_stream(client, sid) if stream else talk(client, sid, message=QUESTION)
    assert response.status_code == 200
    fallback_logs = [log["body"] for log in sent.logs if "fallback" in log["body"]]
    assert len(fallback_logs) == 2  # src.llm.service and the dialogue service
    if code:
        assert all(code in body for body in fallback_logs)
    assert "modeltext" not in sent.text.lower()  # the extractor lower-cases cited IDs


def log_asyncio_error(callback: str, error: Exception) -> None:
    """What asyncio's default exception handler logs when a callback raises."""
    try:
        raise error
    except Exception as exc:  # noqa: BLE001
        logging.getLogger("asyncio").error(
            f"Exception in callback {callback}()\nhandle: <Handle {callback}()>", exc_info=exc
        )


def test_a_dropped_connection_on_windows_is_not_an_issue(start_sentry):
    lost = "_ProactorBasePipeTransport._call_connection_lost"
    sent = start_sentry()
    log_asyncio_error(lost, ConnectionResetError(10054, "forcibly closed by the remote host"))
    assert sent.events == []
    # Everything else asyncio reports still arrives.
    log_asyncio_error(lost, RuntimeError("bug"))
    log_asyncio_error("App.refresh", ConnectionResetError(10054, "forcibly closed"))
    assert [e["exception"]["values"][-1]["type"] for e in sent.events] == [
        "RuntimeError", "ConnectionResetError",
    ]


def test_a_rejected_response_is_reported_without_its_content(start_sentry, make_client):
    sent = start_sentry()
    client = make_client()

    @client.app.get("/bad-response", response_model=int)
    def bad_response():
        return "PLAYERTEXT"

    assert client.get("/bad-response").status_code == 500
    [event] = sent.events
    assert event["exception"]["values"][-1]["type"] == "ResponseValidationError"
    assert "PLAYERTEXT" not in json.dumps(event["exception"]["values"][-1]["value"])


@pytest.mark.parametrize("ask", [lambda c, s: c.post(
    f"{API}/sessions/{s}/dialogue", json={"npc_id": "suspect_001", "message": QUESTION}
), ask_stream], ids=["json", "stream"])
def test_every_model_attempt_is_timed_under_its_request(start_sentry, make_client, ask):
    sent = start_sentry()
    replies = iter([json_reply("As an AI language model, I cannot say."), json_reply()])
    client = make_client(FakeLLMEngine(lambda prompt: next(replies)))
    response = ask(client, new_session(client))
    attempts = [s for s in sent.spans if s["name"] == "suspect reply attempt"]
    assert [attr(s, "llm.attempt") for s in attempts] == [1, 2]  # the first reply is rejected
    parents = {s["span_id"]: s["name"] for s in sent.spans}
    for span in attempts:
        assert parents[span["parent_span_id"]].startswith(f"{API}/sessions/")
        assert attr(span, "request_id") == response.headers["x-request-id"]
        assert attr(span, "gen_ai.request.model") == "fake-model"
        assert attr(span, "llm.ttft_ms") is not None
        assert attr(span, "gen_ai.usage.output_tokens") == 5


def test_rate_zero_sends_no_traces_even_if_the_browser_traces(start_sentry, make_client):
    sent = start_sentry(SENTRY_TRACES_SAMPLE_RATE="0")
    client = make_client()
    client.get(f"{API}/cases", headers={"sentry-trace": f"{'a' * 32}-{'b' * 16}-1"})
    assert sent.spans == [] and sent.logs


def test_health_checks_are_not_traced(start_sentry, make_client):
    sent = start_sentry()
    client = make_client()
    client.get(f"{API}/health")
    client.get(f"{API}/health/ready")
    client.get(f"{API}/cases")
    assert {s["name"] for s in sent.spans} == {f"{API}/cases"}


def test_uvicorn_access_lines_are_not_sent_twice(start_sentry):
    sent = start_sentry()
    logging.getLogger("uvicorn.access").info("GET /")
    logging.getLogger("redthread.api.access").info("GET /")
    assert [attr(log, "logger.name") for log in sent.logs] == ["redthread.api.access"]


def test_browser_may_send_trace_headers(client):
    response = client.options(
        f"{API}/cases",
        headers={
            "Origin": "http://frontend.test",
            "Access-Control-Request-Method": "GET",
            "Access-Control-Request-Headers": "sentry-trace,baggage",
        },
    )
    assert response.status_code == 200
