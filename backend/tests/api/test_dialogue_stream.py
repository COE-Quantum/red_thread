"""Model warm-up, the engine-down path and the streaming dialogue endpoint."""

from __future__ import annotations

import json
import re

import pytest

from api.services.dialogue_service import llm_inputs
from api.services.reply_stream import SafeReplyStream, partial_content
from src.llm.reply_checks import LEAK_WINDOW

from .conftest import API, FakeLLMEngine, err, json_reply, new_session, ok, talk


def _events(response) -> list[tuple[str, dict]]:
    events, name = [], None
    for line in response.text.splitlines():
        if line.startswith("event: "):
            name = line[7:]
        elif line.startswith("data: "):
            events.append((name, json.loads(line[6:])))
    return events


def _stream(client, sid, npc="suspect_001", message="Where were you?"):
    return client.post(f"{API}/sessions/{sid}/dialogue/stream", json={"npc_id": npc, "message": message})


def _words(text: str) -> list[str]:
    return re.findall(r"[a-z0-9']+", text.lower())


def _shares_window(text: str, statement: str) -> bool:
    a, b = _words(text), _words(statement)
    grams = {tuple(b[i : i + LEAK_WINDOW]) for i in range(len(b) - LEAK_WINDOW + 1)}
    return any(tuple(a[i : i + LEAK_WINDOW]) in grams for i in range(len(a) - LEAK_WINDOW + 1))


def _hidden_statement(client, sid, npc="suspect_001") -> str:
    """A fact statement this NPC may not say at the start of the game (long enough to leak)."""
    runtime = client.app.state.container.registry.get("case_001")
    state = runtime.manager.get_game_state(sid)
    turn = runtime.progression.authorization.prepare_dialogue_turn(
        state, request_id="t", suspect_id=npc, player_message="hi"
    )
    return next(s for s in llm_inputs(runtime, turn)["hidden_statements"] if len(_words(s)) >= 8)


# ------------------------------------------------------------------- reply_stream
def test_partial_content_decodes_the_growing_content_string():
    assert partial_content('{"cited_fact_ids": []') is None
    assert partial_content('{"content": "I was \\"there\\" at') == 'I was "there" at'
    assert partial_content('{"content": "caf\\u00e9 then') == "café then"
    assert partial_content('{"content": "half an escape \\u00') == "half an escape "
    assert partial_content('{"content": "done.", "cited_fact_ids": []}') == "done."


def test_safe_stream_holds_back_words_and_stops_at_a_leak():
    hidden = "the victim changed his will two days before he died"
    stream = SafeReplyStream([hidden])
    reply = '{"content": "Well detective, I heard the victim changed his will two days before he died."}'
    released = "".join(stream.feed(ch) for ch in reply)
    assert stream.blocked
    assert not _shares_window(released, hidden)
    assert released.startswith("Well detective")


@pytest.mark.parametrize("size", [1, 2, 3, 7, 1000])
def test_safe_stream_releases_the_same_text_whatever_the_token_size(size):
    # Tokens that complete no word are not re-checked; the released text must not change.
    reply = '{"content": "I was at home on Monday evening, reading by the fire until late."}'
    stream = SafeReplyStream(["something unrelated entirely to this reply here"])
    released = "".join(stream.feed(reply[i : i + size]) for i in range(0, len(reply), size))
    assert released == "I was at home on Monday evening, reading by "


def test_safe_stream_releases_all_but_the_last_words_of_a_clean_reply():
    stream = SafeReplyStream(["something unrelated entirely to this reply here"])
    reply = '{"content": "I was at home all evening reading by the fire."}'
    released = "".join(stream.feed(ch) for ch in reply)
    assert not stream.blocked
    assert released == "I was at home all evening "  # last LEAK_WINDOW - 1 words held back


# --------------------------------------------------------------------- engine down
def test_engine_down_is_503_and_nothing_is_stored(make_client):
    client = make_client(FakeLLMEngine(healthy=False))
    sid = new_session(client)
    err(talk(client, sid), 503, "LLM_UNAVAILABLE")
    state = ok(client.get(f"{API}/sessions/{sid}"))
    assert state["revision"] == 0
    assert ok(client.get(f"{API}/sessions/{sid}/history"))["total"] == 0


# -------------------------------------------------------------------------- warm-up
class WarmableEngine(FakeLLMEngine):
    def __init__(self) -> None:
        super().__init__()
        self.warmups = 0

    def warmup(self):
        self.warmups += 1
        return {"warm": True, "elapsed_ms": 1.0}


def _wait_for(predicate) -> bool:
    import time

    deadline = time.monotonic() + 2
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(0.01)
    return False


def test_model_warms_up_at_startup_and_when_a_game_starts(make_client):
    engine = WarmableEngine()
    client = make_client(engine)
    with client:  # runs the app lifespan (startup)
        assert _wait_for(lambda: engine.warmups == 1)
        new_session(client)
        assert _wait_for(lambda: engine.warmups == 2)


def test_warm_up_can_be_switched_off(make_client):
    engine = WarmableEngine()
    client = make_client(engine, llm_warmup=False)
    with client:
        new_session(client)
    assert engine.warmups == 0


# ------------------------------------------------------------------------ streaming
def test_stream_endpoint_can_be_switched_off(make_client):
    client = make_client(dialogue_streaming=False)
    sid = new_session(client)
    err(_stream(client, sid), 404, "ROUTE_NOT_FOUND")


def test_stream_sends_checked_text_then_the_same_envelope_as_post_dialogue(make_client):
    reply = "I was at home all evening, reading by the fire until late."
    client = make_client(FakeLLMEngine(lambda p: json_reply(reply), chunk_size=3))
    sid = new_session(client)
    response = _stream(client, sid)
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/event-stream")
    events = _events(response)
    names = [name for name, _ in events]
    assert names[0] == "start" and names[-1] == "done" and "delta" in names
    streamed = "".join(data["text"] for name, data in events if name == "delta")
    done = events[-1][1]
    assert done["success"] is True and set(done) == {"request_id", "success", "data", "error", "schema_version"}
    assert done["data"]["npc_response"] == reply
    assert reply.startswith(streamed)
    assert done["data"]["revision"] == 3
    runtime = client.app.state.container.registry.get("case_001")
    state = runtime.manager.get_game_state(sid)
    suspect_state = next(item for item in state.suspect_states if item.suspect_id == "suspect_001")
    assert suspect_state.interrogation_count == 1
    assert ok(client.get(f"{API}/sessions/{sid}/history"))["total"] == 2
    # The turn slot was released: the next question works.
    assert _events(_stream(client, sid))[-1][0] == "done"
    state = runtime.manager.get_game_state(sid)
    suspect_state = next(item for item in state.suspect_states if item.suspect_id == "suspect_001")
    assert suspect_state.interrogation_count == 2


def test_stream_never_shows_a_leaked_secret(make_client):
    holder = {}
    engine = FakeLLMEngine(lambda p: json_reply("Fine. " + holder["hidden"]), chunk_size=2)
    client = make_client(engine)
    sid = new_session(client)
    holder["hidden"] = _hidden_statement(client, sid)
    events = _events(_stream(client, sid))
    streamed = "".join(data["text"] for name, data in events if name == "delta")
    assert not _shares_window(streamed, holder["hidden"])
    done = events[-1][1]["data"]
    assert done["is_fallback"] is True
    assert not _shares_window(done["npc_response"], holder["hidden"])


def test_stream_errors_before_the_model_runs_are_plain_json(make_client):
    client = make_client()
    sid = new_session(client)
    err(_stream(client, sid, npc="suspect_999"), 404, "NPC_NOT_FOUND")


def test_stream_engine_down_ends_with_an_error_event_and_stores_nothing(make_client):
    client = make_client(FakeLLMEngine(healthy=False))
    sid = new_session(client)
    events = _events(_stream(client, sid))
    name, body = events[-1]
    assert name == "error" and body["error"]["code"] == "LLM_UNAVAILABLE"
    assert ok(client.get(f"{API}/sessions/{sid}"))["revision"] == 0
    runtime = client.app.state.container.registry.get("case_001")
    assert runtime.manager.get_game_state(sid).suspect_states == ()


def test_stream_retries_a_rejected_attempt_and_tells_the_client_to_reset(make_client):
    replies = iter(["As an AI language model I cannot say.", "I was in the garden, detective."])
    engine = FakeLLMEngine(lambda p: json_reply(next(replies)), chunk_size=4)
    client = make_client(engine)
    sid = new_session(client)
    events = _events(_stream(client, sid))
    names = [name for name, _ in events]
    assert "reset" in names
    after_reset = names[names.index("reset") + 1 :]
    streamed = "".join(d["text"] for n, d in events[names.index("reset") + 1 :] if n == "delta")
    done = events[-1][1]["data"]
    assert after_reset[-1] == "done" and done["is_fallback"] is False
    assert done["npc_response"] == "I was in the garden, detective."
    assert done["npc_response"].startswith(streamed)
    assert len(engine.prompts) == 2


# ------------------------------------------- Sprint 3 validation (API_REPLY_VALIDATION=true)
@pytest.mark.parametrize("term, reply", [
    ("cyanide", "Well, detective, I know about the cyanide in his cup and nothing else."),
    ("spare key", "Honestly, detective, I never had the spare key to his flat at all."),
    ("white chess piece", "Look, I never saw the white chess piece on the board, detective."),
    ("killed him", "Fine, detective, you win: I killed him and I would do it again."),
])
def test_stream_never_shows_a_guarded_term(make_client, term, reply):
    engine = FakeLLMEngine(lambda p: json_reply(reply), chunk_size=3)
    client = make_client(engine, reply_validation=True)
    events = _events(_stream(client, new_session(client)))
    deltas = [data["text"].lower() for name, data in events if name == "delta"]
    assert deltas, "the clean opening words are still streamed"
    assert not any(term in text for text in deltas)
    assert term not in "".join(deltas)
    done = events[-1][1]["data"]
    assert done["is_fallback"] is True and term not in done["npc_response"].lower()


def test_stream_with_validation_passes_a_clean_reply(make_client):
    reply = "I was at home on Monday evening, reading by the fire until late."
    client = make_client(FakeLLMEngine(lambda p: json_reply(reply), chunk_size=3), reply_validation=True)
    events = _events(_stream(client, new_session(client)))
    streamed = "".join(data["text"] for name, data in events if name == "delta")
    done = events[-1][1]["data"]
    assert done["is_fallback"] is False and done["npc_response"] == reply
    assert streamed and reply.startswith(streamed)
