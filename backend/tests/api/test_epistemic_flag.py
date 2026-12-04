"""API_EPISTEMIC_ENGINE: unreleased secrets are withheld from the model, released ones remembered."""

from __future__ import annotations

import pytest

from api.config import Settings

from .conftest import discover, fact_ids_in, json_reply, ok, play_to_stage_4, talk

KNOWN = "fact_024"      # who Kabir is: known, never secret, unlocked at stage 4
UNRELEASABLE = "fact_017"  # Kabir's secret with no evidence that releases it
RELEASED_BY_CLUE_015 = "fact_028"


def _fact_line(prompt: str, fact_id: str) -> str:
    return next(line for line in prompt.splitlines() if line.startswith(f"[{fact_id}]"))


def _kabir_at_stage_4(client) -> str:
    sid = play_to_stage_4(client)
    ok(discover(client, sid, "clue_015"))
    return sid


def test_flag_is_on_by_default_and_read_from_env():
    assert Settings().epistemic_engine is True
    assert Settings.from_env({}).epistemic_engine is True
    assert Settings.from_env({"API_EPISTEMIC_ENGINE": "false"}).epistemic_engine is False
    with pytest.raises(ValueError):
        Settings.from_env({"API_EPISTEMIC_ENGINE": "sometimes"})


def test_default_client_withholds_secrets(client, llm):
    sid = _kabir_at_stage_4(client)
    ok(talk(client, sid, "suspect_002"))
    assert UNRELEASABLE not in fact_ids_in(llm.prompts[-1])


def test_flag_off_still_sends_unlocked_secrets_marked_secret(make_client, llm):
    client = make_client(llm, epistemic_engine=False)
    sid = _kabir_at_stage_4(client)
    ok(talk(client, sid, "suspect_002"))
    prompt = llm.prompts[-1]
    for fact_id in (UNRELEASABLE, RELEASED_BY_CLUE_015):
        assert "(SECRET" in _fact_line(prompt, fact_id)


def test_flag_on_withholds_unreleased_secrets(make_client, llm):
    client = make_client(llm, epistemic_engine=True)
    sid = _kabir_at_stage_4(client)
    ok(talk(client, sid, "suspect_002"))
    in_prompt = fact_ids_in(llm.prompts[-1])
    assert KNOWN in in_prompt
    assert not in_prompt & {UNRELEASABLE, RELEASED_BY_CLUE_015}
    assert "(SECRET" not in llm.prompts[-1]


def test_flag_on_rejects_a_reply_that_repeats_a_withheld_secret(make_client, llm):
    client = make_client(llm, epistemic_engine=True)
    runtime = client.app.state.container.registry.get("case_001")
    statement = runtime.engine.get_fact(UNRELEASABLE).statement
    llm.responder = lambda prompt: json_reply(statement)
    sid = _kabir_at_stage_4(client)
    data = ok(talk(client, sid, "suspect_002"))
    assert data["is_fallback"] is True and statement not in data["npc_response"]


def test_flag_on_evidence_releases_a_secret_and_later_turns_remember_it(make_client, llm):
    client = make_client(llm, epistemic_engine=True)
    sid = _kabir_at_stage_4(client)

    ok(talk(client, sid, "suspect_002", "Explain this.", presented_clue_ids=["clue_015"]))
    assert "(ADMIT" in _fact_line(llm.prompts[-1], RELEASED_BY_CLUE_015)
    assert UNRELEASABLE not in fact_ids_in(llm.prompts[-1])

    ok(talk(client, sid, "suspect_002", "So what was that transfer for?"))
    line = _fact_line(llm.prompts[-1], RELEASED_BY_CLUE_015)
    assert "(SECRET" not in line and "(ADMIT" not in line
    assert UNRELEASABLE not in fact_ids_in(llm.prompts[-1])


def test_flag_on_fallback_turn_does_not_count_as_admitting(make_client, llm):
    client = make_client(llm, epistemic_engine=True)
    sid = _kabir_at_stage_4(client)
    llm.responder = lambda prompt: json_reply("As an AI language model I cannot help.")
    assert ok(talk(client, sid, "suspect_002", presented_clue_ids=["clue_015"]))["is_fallback"] is True

    llm.responder = lambda prompt: json_reply()
    ok(talk(client, sid, "suspect_002"))
    assert RELEASED_BY_CLUE_015 not in fact_ids_in(llm.prompts[-1])
