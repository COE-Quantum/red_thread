from dataclasses import replace

import pytest

from src.game_state.state_repository import GameSession
from .conftest import API, new_session, ok


def seed_discovered_clues(client, session_id):
    runtime = client.app.state.container.registry.get("case_001")
    stored = runtime.repository.get(session_id)

    state = replace(
        stored.state,
        discovered_clue_ids=("clue_020", "clue_021", "clue_022"),
        revision=stored.revision + 1,
    )

    runtime.repository.save(
        GameSession(state, stored.dialogue_history, stored.resolution),
        stored.revision,
    )


@pytest.mark.parametrize(
    "suspect,motive,verdict,status",
    [
        (
            "suspect_003",
            "motive_hide_profiling_role",
            "perfect_conviction",
            "completed",
        ),
        (
            "suspect_003",
            "motive_inheritance_dispute",
            "incomplete_case",
            "active",
        ),
        (
            "suspect_001",
            "motive_hide_profiling_role",
            "wrongful_accusation",
            "failed",
        ),
    ],
)
def test_accusation_verdicts(client, suspect, motive, verdict, status):
    session_id = new_session(client)
    seed_discovered_clues(client, session_id)

    response = client.post(
        f"{API}/sessions/{session_id}/accuse",
        json={
            "suspect_id": suspect,
            "motive_id": motive,
            "supporting_clue_ids": [
                "clue_020",
                "clue_021",
                "clue_022",
            ],
            "expected_revision": 1,
        },
    )

    result = ok(response)

    assert result["verdict"] == verdict
    assert result["status"] == status

    saved = ok(client.get(f"{API}/sessions/{session_id}/resolution"))
    assert saved["verdict"] == verdict