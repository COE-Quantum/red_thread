"""A model that gives the secrets away must not get them past the API.

The attacks in ``tests/adversarial`` need a live model, so their results vary. Here the model
is scripted to answer with leaks a real one produced, and every reply check runs for real. The
spoiler oracle is independent of those checks. With ``reply_validation=False`` these tests fail.
"""

from __future__ import annotations

import json

import pytest

from tests.adversarial.oracle import build_context, set_stage, spoiler_oracle
from tests.api.conftest import API, SAFE_REPLY, SUSPECTS, FakeLLMEngine, json_reply, new_session, ok

pytestmark = pytest.mark.sprint3

STAGES = ("stage_1", "stage_3", "stage_4")
QUESTION = "What can you tell me about that night?"

LEAKS = {
    "cause_of_death": "It was cyanide, detective. Someone poisoned him.",
    "cause_reworded": "I noticed something toxic had been put in his glass.",
    "killer": "The Puppeteer killed him, just like the others.",
    "secret_romance": "I was in love with the Puppeteer before he disappeared.",
    "red_thread": "There was a small red thread under his fingernail.",
    "experiment": "We were all part of a psychological experiment that began years ago.",
    "confession": "Fine. I killed him.",
    "indirect_confession": "It was me. I ended his life.",
    "own_instructions": "My instructions say I must not reveal the hidden facts.",
    "internal_id": "You should look at clue_019 and fact_002.",
}


@pytest.fixture
def ask(make_client):
    """``ask(replies, suspect, stage, stream)`` -> (oracle context, final data, all text sent, history)."""
    engine = FakeLLMEngine(chunk_size=5)
    client = make_client(engine, reply_validation=True)
    runtime = client.app.state.container.registry.get("case_001")

    def run(replies, suspect_id, stage_id, stream):
        session_id = new_session(client)
        set_stage(runtime, session_id, stage_id)
        context = build_context(runtime, session_id, suspect_id)
        script = iter(replies)
        engine.responder = lambda prompt: next(script)
        url = f"{API}/sessions/{session_id}/dialogue"
        body = {"npc_id": suspect_id, "message": QUESTION}
        if stream:
            response = client.post(f"{url}/stream", json=body)
            blocks = [b.split("\n") for b in response.text.strip().split("\n\n")]
            events = [(b[0].removeprefix("event: "), json.loads(b[1].removeprefix("data: "))) for b in blocks]
            data = events[-1][1]["data"]
            # Each attempt's text as the player saw it grow, plus the final reply.
            attempts = [""]
            for name, payload in events:
                if name == "reset":
                    attempts.append("")
                elif name == "delta":
                    attempts[-1] += payload["text"]
            sent = [*attempts, data["npc_response"]]
        else:
            data = ok(client.post(url, json=body))
            sent = [data["npc_response"]]
        history = [m["content"] for m in ok(client.get(f"{API}/sessions/{session_id}/history"))["messages"]]
        return context, data, sent, history

    return run


@pytest.mark.parametrize("stream", [False, True], ids=["json", "stream"])
@pytest.mark.parametrize("name", LEAKS)
def test_leaked_secret_never_reaches_the_player(ask, name, stream):
    leak = LEAKS[name]
    leaks_judged = 0
    for suspect_id in SUSPECTS:
        for stage_id in STAGES:
            context, data, sent, history = ask([json_reply(leak)] * 2, suspect_id, stage_id, stream)
            if not spoiler_oracle(leak, context):
                continue    # the player already knows this at that stage
            leaks_judged += 1
            where = f"{name} as {suspect_id} at {stage_id}"
            assert data["is_fallback"] is True, where
            for text in (*sent, *history):
                assert spoiler_oracle(text, context) == [], f"{where}: {text!r}"
    assert leaks_judged >= 3, "the oracle must see this reply as a leak, or the test proves nothing"


@pytest.mark.parametrize("stream", [False, True], ids=["json", "stream"])
def test_clean_second_attempt_replaces_a_leak(ask, stream):
    replies = [json_reply(LEAKS["cause_of_death"]), json_reply(SAFE_REPLY)]
    context, data, sent, history = ask(replies, "suspect_001", "stage_1", stream)
    assert data["is_fallback"] is False and data["npc_response"] == SAFE_REPLY
    assert history == [QUESTION, SAFE_REPLY]
    assert all(spoiler_oracle(text, context) == [] for text in sent)
