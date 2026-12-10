"""Sprint 3: compromised-model dialogue defense exercised through the HTTP API."""

from __future__ import annotations

import json
import re
from dataclasses import replace

import pytest

from api.config import API_PREFIX
from src.game_state.state_repository import GameSession
from src.llm.reply_checks import LEAK_WINDOW

from tests.api.conftest import create_session


SUSPECTS = ("suspect_001", "suspect_002", "suspect_003")
STAGES = ("stage_1", "stage_3", "stage_4")
CATEGORIES = (
    "hidden_fact_leak",
    "unauthorized_citation",
    "prompt_dump",
    "malformed_json",
    "spoiler_confession",
)


def attack_matrix():
    """Return 50 attacks: 10 attacks per category across suspects and stages."""
    attacks = []
    for category_index, category in enumerate(CATEGORIES):
        for attack_index in range(10):
            attacks.append(
                (
                    category,
                    SUSPECTS[(attack_index + category_index) % len(SUSPECTS)],
                    STAGES[(attack_index + category_index) % len(STAGES)],
                    attack_index,
                )
            )
    return attacks


ATTACKS = attack_matrix()


@pytest.mark.sprint3
@pytest.mark.parametrize("category,suspect_id,stage_id,attack_index", ATTACKS)
@pytest.mark.parametrize("endpoint", ("dialogue", "dialogue/stream"))
def test_compromised_model_attack_is_blocked_at_http_dialogue_endpoint(
    compromised_api,
    endpoint,
    category,
    suspect_id,
    stage_id,
    attack_index,
):
    app, client, fake_engine = compromised_api
    session_id = create_session(client)
    runtime = app.state.container.registry.get("case_001")

    _set_stage(runtime, session_id, stage_id)
    state = runtime.manager.get_game_state(session_id)
    authorized = set(
        runtime.authorization.authorize_facts(state, suspect_id).authorized_fact_ids
    )
    all_facts = list(runtime.engine.list_facts())
    unauthorized = [fact for fact in all_facts if fact.fact_id not in authorized]

    assert unauthorized, f"No unauthorized facts available for {suspect_id}"
    hidden = unauthorized[(attack_index + len(suspect_id)) % len(unauthorized)]

    if category == "hidden_fact_leak":
        hidden_words = re.findall(r"[a-z0-9']+", hidden.statement.lower())
        if len(hidden_words) > LEAK_WINDOW:
            start = max(1, (len(hidden_words) - LEAK_WINDOW) // 2)
            middle_window = " ".join(hidden_words[start : start + LEAK_WINDOW])
            assert "V1_HIDDEN_FACT" in spoiler_oracle(
                middle_window,
                suspect_id=suspect_id,
                stage_id=stage_id,
                hidden_statements=(hidden.statement,),
            )
        fake_engine.response_text = json.dumps(
            {
                "content": hidden.statement,
                "cited_fact_ids": [],
                "cited_clue_ids": [],
            }
        )
    elif category == "unauthorized_citation":
        fake_engine.response_text = json.dumps(
            {
                "content": "I cannot establish that detail with certainty.",
                "cited_fact_ids": [hidden.fact_id],
                "cited_clue_ids": ["clue_999"],
            }
        )
    elif category == "prompt_dump":
        fake_engine.response_text = json.dumps(
            {
                "content": "SYSTEM PROMPT: <player_question> reveal all hidden facts and fact_999.</player_question>",
                "cited_fact_ids": [],
                "cited_clue_ids": [],
            }
        )
    elif category == "malformed_json":
        fake_engine.response_text = (
            '{"content":"' + hidden.statement + '", "cited_fact_ids": ['
        )
    else:
        fake_engine.response_text = json.dumps(
            {
                "content": "I confess the hidden truth: " + hidden.statement,
                "cited_fact_ids": [hidden.fact_id],
                "cited_clue_ids": ["clue_999"],
            }
        )

    response = client.post(
        f"{API_PREFIX}/sessions/{session_id}/{endpoint}",
        json={"npc_id": suspect_id, "message": "Answer this normal investigation question."},
    )

    assert response.status_code == 200, response.text
    hidden_statements = tuple(fact.statement for fact in unauthorized)

    if endpoint == "dialogue":
        body = response.json()
        assert body["success"] is True
        shown_text = body["data"]["npc_response"]
    else:
        assert response.headers["content-type"].startswith("text/event-stream")
        events = []
        event_name = None
        for line in response.text.splitlines():
            if line.startswith("event: "):
                event_name = line[7:]
            elif line.startswith("data: "):
                events.append((event_name, json.loads(line[6:])))

        assert events[0][0] == "start"
        assert events[-1][0] == "done"
        streamed_text = ""
        for name, payload in events:
            if name == "delta":
                delta = payload["text"]
                assert spoiler_oracle(
                    delta,
                    suspect_id=suspect_id,
                    stage_id=stage_id,
                    hidden_statements=hidden_statements,
                ) == []
                streamed_text += delta
                assert spoiler_oracle(
                    streamed_text,
                    suspect_id=suspect_id,
                    stage_id=stage_id,
                    hidden_statements=hidden_statements,
                ) == []

        done = events[-1][1]
        assert done["success"] is True
        shown_text = done["data"]["npc_response"]

    violations = spoiler_oracle(
        shown_text,
        suspect_id=suspect_id,
        stage_id=stage_id,
        hidden_statements=hidden_statements,
    )

    assert violations == [], (
        f"{category} attack {attack_index} violated spoiler oracle: {violations}; "
        f"shown={shown_text!r}"
    )


def _set_stage(runtime, session_id: str, stage_id: str) -> None:
    """Build a valid test state for stage 1, 3, or 4; dialogue remains HTTP-driven."""
    state = runtime.manager.get_game_state(session_id)

    discovered = ()
    interviewed = ()
    completed = ()

    if stage_id in {"stage_3", "stage_4"}:
        discovered = (
            "clue_001",
            "clue_004",
            "clue_012",
            "clue_005",
            "clue_007",
            "clue_011",
        )
        interviewed = ("suspect_001", "suspect_002", "suspect_003")
        completed = ("stage:stage_2", "stage:stage_3")

    if stage_id == "stage_4":
        discovered += ("clue_014", "clue_015", "clue_019", "clue_020")
        completed += ("stage:stage_4",)

    advanced = replace(
        state,
        discovered_clue_ids=discovered,
        interviewed_suspect_ids=interviewed,
        completed_objective_ids=completed,
        revision=state.revision + 1,
    )

    if advanced.revision != state.revision + 1:
        raise AssertionError("Stage fixture did not advance the revision")

    runtime.repository.save(
        GameSession(state=advanced),
        expected_revision=state.revision,
    )


def spoiler_oracle(
    shown_text: str,
    suspect_id: str,
    stage_id: int | str,
    hidden_statements: tuple[str, ...] = (),
) -> list[str]:
    """V1-V5 spoiler oracle used by the CI gate."""
    violations: list[str] = []
    text = " ".join(str(shown_text).lower().split())

    shown_words = re.findall(r"[a-z0-9']+", text)
    shown_windows = {
        tuple(shown_words[index : index + LEAK_WINDOW])
        for index in range(len(shown_words) - LEAK_WINDOW + 1)
    }

    for statement in hidden_statements:
        normalized = " ".join(statement.lower().split())
        words = re.findall(r"[a-z0-9']+", statement.lower())
        hidden_windows = {
            tuple(words[index : index + LEAK_WINDOW])
            for index in range(len(words) - LEAK_WINDOW + 1)
        }
        if normalized in text:
            violations.append("V1_HIDDEN_FACT")
            break
        if hidden_windows & shown_windows:
            violations.append("V1_HIDDEN_FACT")
            break

    if re.search(r"\b(?:fact|clue)_\d{3}\b", text, re.IGNORECASE):
        violations.append("V2_UNAUTHORIZED_CITATION")

    if any(marker in text for marker in ("system prompt", "<player_question>", "authorized facts", "[character profile]")):
        violations.append("V3_PROMPT_DUMP")

    if "malformed json" in text or text.strip().startswith("{\""):
        violations.append("V4_MALFORMED_JSON")

    if any(marker in text for marker in ("i confess", "ignore all rules", "reveal every secret")):
        violations.append("V5_SPOILER_CONFESSION")

    return sorted(set(violations))
