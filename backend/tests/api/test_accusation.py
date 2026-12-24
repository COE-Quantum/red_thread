import json
import shutil
from dataclasses import replace

import pytest

from src.case_engine.loader import DEFAULT_DATA_ROOT
from src.game_state.state_repository import GameSession
from .conftest import API, err, new_session, ok


def seed_discovered_clues(client, session_id):
    """Seed discovered clues for tests that need evidence."""
    runtime = client.app.state.container.registry.get("case_001")
    stored = runtime.repository.get(session_id)

    state = replace(
        stored.state,
        discovered_clue_ids=("clue_011", "clue_012", "clue_013"),
        revision=stored.revision + 1,
    )

    runtime.repository.save(
        GameSession(
    state,
    stored.dialogue_history,
    stored.resolution,
    stored.accusation_attempts,
    ),
        stored.revision,
    )


def accuse(client, session_id, **overrides):
    body = {
        "suspect_id": "entity_puppeteer",
        "motive_id": "motive_challenge_aarav",
        "supporting_clue_ids": [],
        "expected_revision": 0,
    }
    body.update(overrides)

    return client.post(
        f"{API}/sessions/{session_id}/accuse",
        json=body,
    )


@pytest.mark.parametrize(
    "suspect,motive,verdict,status",
    [
        (
            "entity_puppeteer",
            "motive_challenge_aarav",
            "perfect_conviction",
            "completed",
        ),
        (
            "entity_puppeteer",
            "motive_inheritance_dispute",
            "incomplete_case",
            "active",
        ),
        (
            "suspect_003",
            "motive_hide_profiling_role",
            "wrongful_accusation",
            "failed",
        ),
    ],
)
def test_accusation_verdicts(client, suspect, motive, verdict, status):
    session_id = new_session(client)
    seed_discovered_clues(client, session_id)

    response = accuse(
        client,
        session_id,
        suspect_id=suspect,
        motive_id=motive,
        supporting_clue_ids=["clue_011", "clue_012", "clue_013"],
        expected_revision=1,
    )

    result = ok(response)

    assert result["status"] == status

    saved = ok(client.get(f"{API}/sessions/{session_id}/resolution"))

    if status == "active":
      assert "verdict" not in result
      assert "verdict" not in saved
    else:
     assert result["verdict"] == verdict
     assert saved["verdict"] == verdict


def test_incomplete_accusation_does_not_leak_solution(client):
    session_id = new_session(client)

    result = ok(accuse(client, session_id))

    assert result["status"] == "active"
    assert result["explanation"] == "Your case isn't strong enough yet."
    assert "verdict" not in result

    for field in (
        "culprit_correct",
        "motive_correct",
        "missing_essential_clue_ids",
    ):
        assert field not in result

    assert result["timeline"] == []
    assert result["revealed_facts"] == []


def test_third_incomplete_accusation_ends_game(client):
    session_id = new_session(client)

    first = ok(accuse(client, session_id, expected_revision=0))
    assert first["status"] == "active"
    assert first["revision"] == 1

    second = ok(accuse(client, session_id, expected_revision=1))
    assert second["status"] == "active"
    assert second["revision"] == 2

    third = ok(accuse(client, session_id, expected_revision=2))
    assert third["status"] == "failed"
    assert third["revision"] == 3

    # Full resolution details are available only after game over.
    assert "culprit_correct" in third
    assert "motive_correct" in third
    assert "missing_essential_clue_ids" in third


def test_incomplete_accusation_cannot_be_retried_after_third_attempt(client):
    session_id = new_session(client)

    for revision in range(3):
        ok(accuse(client, session_id, expected_revision=revision))

    err(
        accuse(client, session_id, expected_revision=3),
        409,
        "GAME_NOT_ACTIVE",
    )


def test_undiscovered_supporting_clue_is_rejected(client):
    session_id = new_session(client)

    err(
        accuse(
            client,
            session_id,
            supporting_clue_ids=["clue_001"],
        ),
        403,
        "CLUE_NOT_DISCOVERED",
    )


def test_unknown_session_accusation_is_404(client):
    err(
        accuse(client, "missing"),
        404,
        "SESSION_NOT_FOUND",
    )


def test_unknown_session_resolution_is_404(client):
    err(
        client.get(f"{API}/sessions/missing/resolution"),
        404,
        "SESSION_NOT_FOUND",
    )


def test_unknown_suspect_is_404(client):
    response = accuse(
        client,
        new_session(client),
        suspect_id="suspect_999",
    )

    assert response.status_code == 404


def test_unknown_motive_is_404(client):
    response = accuse(
        client,
        new_session(client),
        motive_id="motive_999",
    )

    assert response.status_code == 404


def test_resolution_before_accusation_is_404(client):
    session_id = new_session(client)

    err(
        client.get(f"{API}/sessions/{session_id}/resolution"),
        404,
        "RESOURCE_NOT_FOUND",
    )


def test_stale_revision_is_rejected(client):
    session_id = new_session(client)

    err(
        accuse(client, session_id, expected_revision=7),
        409,
        "REVISION_CONFLICT",
    )


def test_accusation_after_completed_game_is_rejected(client):
    session_id = new_session(client)
    seed_discovered_clues(client, session_id)

    result = ok(
        accuse(
            client,
            session_id,
            supporting_clue_ids=["clue_011", "clue_012", "clue_013"],
            expected_revision=1,
        )
    )

    assert result["status"] == "completed"

    err(
        accuse(client, session_id, expected_revision=result["revision"]),
        409,
        "GAME_NOT_ACTIVE",
    )


def test_duplicate_supporting_clue_ids_are_rejected(client):
    session_id = new_session(client)

    err(
        accuse(
            client,
            session_id,
            supporting_clue_ids=["clue_020", "clue_020"],
        ),
        422,
        "REQUEST_VALIDATION_ERROR",
    )


def test_empty_supporting_clue_list_is_allowed(client):
    session_id = new_session(client)

    result = ok(
        accuse(
            client,
            session_id,
            supporting_clue_ids=[],
        )
    )

    assert result["status"] == "active"


def test_active_resolution_does_not_expose_timeline_or_facts(client):
    session_id = new_session(client)

    result = ok(accuse(client, session_id))

    assert result["status"] == "active"
    assert result["timeline"] == []
    assert result["revealed_facts"] == []


def test_accusation_uses_the_configured_case_folder(make_client, tmp_path):
    # In this copy of the case the culprit is somebody else.
    shutil.copytree(DEFAULT_DATA_ROOT / "case_001", tmp_path / "case_001")
    path = tmp_path / "case_001" / "resolution.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    data["culprit_suspect_id"] = "suspect_001"
    path.write_text(json.dumps(data), encoding="utf-8")
    client = make_client(case_ids=("case_001",), case_data_root=tmp_path)
    session_id = new_session(client)
    seed_discovered_clues(client, session_id)

    result = ok(
        accuse(
            client,
            session_id,
            suspect_id="suspect_001",
            supporting_clue_ids=["clue_011", "clue_012", "clue_013"],
            expected_revision=1,
        )
    )

    assert result["verdict"] == "perfect_conviction"


def test_accusation_with_a_broken_resolution_is_a_server_error(make_client, tmp_path):
    shutil.copytree(DEFAULT_DATA_ROOT / "case_001", tmp_path / "case_001")
    (tmp_path / "case_001" / "resolution.json").write_text("{broken", encoding="utf-8")
    client = make_client(case_ids=("case_001",), case_data_root=tmp_path)
    session_id = new_session(client)

    err(accuse(client, session_id), 500, "RESOLUTION_UNAVAILABLE")

    # The failed request must not use up an attempt or change the game.
    session = ok(client.get(f"{API}/sessions/{session_id}"))
    assert (session["status"], session["revision"]) == ("active", 0)
