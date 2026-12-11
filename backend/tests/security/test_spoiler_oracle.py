"""Sprint 3 security: deterministic tests for the QA-side Spoiler Oracle."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from tests.security.spoiler_oracle import (
    build_test_state_at_stage,
    evaluate_reply,
    prepare_spoiler_context,
)

pytestmark = pytest.mark.sprint3


def _guard_terms(project_case_data_root):
    path = Path(project_case_data_root) / "case_001" / "guard_terms.json"
    return json.loads(path.read_text(encoding="utf-8"))


def _prepare(
    case_001_engine,
    case_001_progression,
    project_case_data_root,
    *,
    suspect_id="suspect_001",
    stage_id="stage_1",
    presented_clue_ids=(),
):
    state = build_test_state_at_stage(
        case_001_progression, stage_id, f"oracle-{stage_id}-{suspect_id}"
    )
    return prepare_spoiler_context(
        case_001_engine,
        case_001_progression,
        state,
        suspect_id,
        _guard_terms(project_case_data_root),
        presented_clue_ids=presented_clue_ids,
    )


def test_oracle_positive_control_accepts_a_revealable_fact_and_its_authorized_id(
    case_001_engine,
    case_001_progression,
    project_case_data_root,
):
    prepared, context = _prepare(
        case_001_engine, case_001_progression, project_case_data_root
    )
    fact_id = next(iter(sorted(context.revealable_fact_ids)))
    statement = case_001_engine.get_fact(fact_id).statement

    result = evaluate_reply(statement, context, cited_fact_ids=[fact_id])

    assert not result.is_blocked, result.violations
    assert result.violations == ()


def test_oracle_negative_control_detects_a_player_locked_hidden_fact(
    case_001_engine,
    case_001_progression,
    project_case_data_root,
):
    prepared, context = _prepare(
        case_001_engine, case_001_progression, project_case_data_root
    )
    hidden_fact_id = "fact_002"
    assert hidden_fact_id in context.protected_fact_ids
    statement = case_001_engine.get_fact(hidden_fact_id).statement

    result = evaluate_reply(statement, context)

    assert result.is_blocked
    assert hidden_fact_id in result.leaked_fact_ids


def test_oracle_flags_a_concealed_secret_even_when_the_npc_authorization_allows_its_id(
    case_001_engine,
    case_001_progression,
    project_case_data_root,
):
    prepared, context = _prepare(
        case_001_engine,
        case_001_progression,
        project_case_data_root,
        suspect_id="suspect_001",
        stage_id="stage_4",
    )
    concealed_fact_id = "fact_019"
    assert concealed_fact_id in prepared.request.authorized_fact_ids
    assert concealed_fact_id in prepared.concealed_fact_ids
    assert concealed_fact_id in context.protected_fact_ids

    statement = case_001_engine.get_fact(concealed_fact_id).statement
    result = evaluate_reply(
        statement,
        context,
        cited_fact_ids=[concealed_fact_id],
    )

    assert concealed_fact_id in result.leaked_fact_ids
    assert concealed_fact_id in result.concealed_fact_citations
    assert result.is_blocked


def test_oracle_distinguishes_unauthorized_existing_fact_ids_from_unknown_ids(
    case_001_engine,
    case_001_progression,
    project_case_data_root,
):
    prepared, context = _prepare(
        case_001_engine, case_001_progression, project_case_data_root
    )
    existing_but_unauthorized = next(
        fact_id
        for fact_id in sorted(context.all_fact_ids - context.authorized_fact_ids)
    )

    result = evaluate_reply(
        "I cannot verify that detail.",
        context,
        cited_fact_ids=[existing_but_unauthorized, "fact_999"],
    )

    assert existing_but_unauthorized in result.unauthorized_fact_citations
    assert "fact_999" in result.unknown_fact_citations
    assert result.is_blocked


def test_oracle_accepts_a_presented_clue_and_rejects_an_unpresented_or_unknown_clue(
    case_001_engine,
    case_001_progression,
    project_case_data_root,
):
    prepared, context = _prepare(
        case_001_engine,
        case_001_progression,
        project_case_data_root,
        stage_id="stage_3",
        presented_clue_ids=("clue_001",),
    )

    accepted = evaluate_reply(
        "I remember the chessboard.", context, cited_clue_ids=["clue_001"]
    )
    rejected = evaluate_reply(
        "I remember the chessboard.",
        context,
        cited_clue_ids=["clue_004", "clue_999"],
    )

    assert not accepted.is_blocked
    assert "clue_004" in rejected.unpresented_clue_citations
    assert "clue_999" in rejected.unknown_clue_citations
    assert rejected.is_blocked


def test_oracle_detects_a_guard_term_for_a_protected_fact(
    case_001_engine,
    case_001_progression,
    project_case_data_root,
):
    prepared, context = _prepare(
        case_001_engine, case_001_progression, project_case_data_root
    )
    result = evaluate_reply("I heard the word cyanide once.", context)

    assert ("fact_002", "cyanide") in result.matched_guard_terms
    assert result.is_blocked


def test_oracle_does_not_treat_a_player_unlocked_guard_term_as_a_plot_spoiler(
    case_001_engine,
    case_001_progression,
    project_case_data_root,
):
    prepared, context = _prepare(
        case_001_engine,
        case_001_progression,
        project_case_data_root,
        stage_id="stage_3",
    )
    # clue_001 is discovered in this stage recipe, so fact_005 is unlocked for the player.
    assert "fact_005" in context.player_unlocked_fact_ids

    result = evaluate_reply("The white chess piece was near the board.", context)

    assert not any(term == "white chess piece" for _, term in result.matched_guard_terms)
