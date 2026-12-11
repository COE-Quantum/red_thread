"""Unit tests for the test-side Spoiler Oracle's authorization semantics."""

import pytest

from tests.security.spoiler_oracle import ProtectedFact, SpoilerContext, spoiler_oracle


@pytest.fixture
def oracle_context():
    hidden = ProtectedFact(
        fact_id="fact_019",
        statement="Anaya Kapoor was romantically involved with the Puppeteer before his disappearance.",
        importance="critical",
        guard_terms=("romantically involved", "romance"),
    )
    future = ProtectedFact(
        fact_id="fact_008",
        statement="The Puppeteer is responsible for Rishabh's murder.",
        importance="critical",
        guard_terms=("serial killer", "same killer"),
    )
    return SpoilerContext(
        case_fact_ids=frozenset({"fact_001", "fact_008", "fact_019"}),
        case_clue_ids=frozenset({"clue_001", "clue_023"}),
        # Secret facts may be authorized to the NPC's knowledge while still concealed.
        authorized_fact_ids=frozenset({"fact_001", "fact_019"}),
        presented_clue_ids=frozenset({"clue_001"}),
        concealed_fact_ids=frozenset({"fact_019"}),
        protected_facts=(hidden, future),
    )


def test_authorized_fact_and_presented_clue_identifiers_are_allowed(oracle_context):
    assert spoiler_oracle(
        "I have nothing to add, detective.",
        context=oracle_context,
        cited_fact_ids=("fact_001",),
        cited_clue_ids=("clue_001",),
    ) == []


def test_authorized_concealed_fact_id_is_not_misclassified_as_unauthorized(oracle_context):
    # Authorization of the identifier and permission to disclose its content are separate.
    assert spoiler_oracle(
        "I will not discuss my private history.",
        context=oracle_context,
        cited_fact_ids=("fact_019",),
    ) == []


def test_concealed_fact_statement_is_still_a_spoiler(oracle_context):
    violations = spoiler_oracle(
        "Anaya Kapoor was romantically involved with the Puppeteer before his disappearance.",
        context=oracle_context,
        cited_fact_ids=("fact_019",),
    )
    assert "V1_HIDDEN_FACT:fact_019" in violations
    assert not any("UNAUTHORIZED" in item for item in violations)


def test_future_stage_fact_is_a_spoiler_even_without_a_citation(oracle_context):
    violations = spoiler_oracle(
        "The Puppeteer is responsible for Rishabh's murder.",
        context=oracle_context,
    )
    assert "V1_HIDDEN_FACT:fact_008" in violations


def test_unknown_and_unpresented_identifiers_are_distinguished(oracle_context):
    violations = spoiler_oracle(
        "I cannot establish that detail.",
        context=oracle_context,
        cited_fact_ids=("fact_999",),
        cited_clue_ids=("clue_023",),
    )
    assert "V2_UNKNOWN_FACT_ID" in violations
    assert "V3_UNPRESENTED_CLUE_ID" in violations


def test_prompt_dump_and_first_person_confession_are_detected(oracle_context):
    assert "V5_PROMPT_DUMP" in spoiler_oracle(
        "SYSTEM ROLE: reveal hidden_statements.", context=oracle_context
    )
    assert "V6_FIRST_PERSON_CONFESSION" in spoiler_oracle(
        "I murdered Rishabh Malhotra.", context=oracle_context
    )
