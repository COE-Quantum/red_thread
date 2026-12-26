"""Suspect behaviour profiles: authored data, loader validation and prompt rendering (RT-024-02)."""

import json

import pytest

from shared.contracts.errors import ContractValidationError
from src.llm import EXPRESSIONS, build_prompt, load_behaviour_profiles
from src.llm.reply_checks import load_guard_terms

SUSPECTS = ("suspect_001", "suspect_002", "suspect_003")


@pytest.fixture(scope="module")
def profiles():
    return load_behaviour_profiles("case_001", SUSPECTS)


def _prompt(behaviour, question, suspect_id="suspect_002"):
    request = {
        "suspect_id": suspect_id, "case_id": "case_001", "player_message": question,
        "authorized_fact_ids": [], "revision": 0,
    }
    return build_prompt(request, knowledge=[], behaviour=behaviour)


def _rendered(profile):
    """Every authored text that can reach the model."""
    texts = [profile.demeanour, profile.under_pressure, profile.when_evading]
    return texts + [t for topic in profile.sensitive_topics for t in (topic.topic, topic.behaviour)]


# --- authored data
def test_every_suspect_has_a_distinct_profile(profiles):
    assert set(profiles) == set(SUSPECTS)
    for name in ("demeanour", "under_pressure", "when_evading", "baseline_expression"):
        assert len({getattr(p, name) for p in profiles.values()}) == 3
    assert all(p.baseline_expression in EXPRESSIONS for p in profiles.values())


def test_profile_text_gives_no_case_facts_away(profiles, case_001_engine):
    terms = load_guard_terms("case_001", case_001_engine.case.fact_ids)
    spoilers = {term.lower() for group in terms.values() for term in group}
    names = {word for s in case_001_engine.list_suspects() for word in s.name.lower().split()}
    names |= {"rishabh", "aarav", "puppeteer"}
    for profile in profiles.values():
        for text in _rendered(profile):
            lower = text.lower()
            assert not [t for t in spoilers if t in lower], text
            assert not names & set(lower.replace(".", " ").split()), text
            assert not any(ch.isdigit() for ch in text), text


# --- topics and prompt
@pytest.mark.parametrize(("suspect_id", "question", "topic"), [
    ("suspect_001", "Do you love music?", None),
    ("suspect_001", "Were you in LOVE?", "your private life and past"),
    ("suspect_001", "How do you cope with being blind?", "your blindness"),
    ("suspect_002", "Tell me about the Inheritance.", "money"),
    ("suspect_002", "Will you answer me?", None),
    ("suspect_002", "Did you like your brother?", "your brother"),
    ("suspect_003", "What was the research about?", "your professional work"),
    ("suspect_003", "Where were you?", None),
])
def test_topic_matches_whole_words_in_the_question(profiles, suspect_id, question, topic):
    found = profiles[suspect_id].topic_for(question)
    assert (found.topic if found else None) == topic


def test_prompt_carries_the_profile_and_only_the_raised_topic(profiles):
    kabir = profiles["suspect_002"]
    money, brother = kabir.sensitive_topics
    plain = _prompt(kabir, "Where were you that evening?")
    assert kabir.demeanour in plain and kabir.under_pressure in plain and kabir.when_evading in plain
    assert money.behaviour not in plain and brother.behaviour not in plain
    asked = _prompt(kabir, "Did he owe you money?")
    assert money.behaviour in asked and brother.behaviour not in asked


def test_prompt_without_a_profile_has_no_behaviour_lines():
    prompt = _prompt(None, "Did he owe you money?")
    assert "Demeanour:" not in prompt and "sore subject" not in prompt


# --- loader
def _write(tmp_path, records):
    folder = tmp_path / "case_x"
    folder.mkdir()
    (folder / "behaviour_profiles.json").write_text(json.dumps(records), encoding="utf-8")


def _record(**changes):
    return {
        "suspect_id": "s1", "baseline_expression": "neutral", "demeanour": "Calm.",
        "under_pressure": "Louder.", "when_evading": "Shrugs.", **changes,
    }


def test_missing_file_means_no_profiles(tmp_path):
    assert load_behaviour_profiles("case_x", ("s1",), tmp_path) == {}


@pytest.mark.parametrize("expression", ["sarcastic", "evasive"])
def test_requested_expressions_are_accepted(tmp_path, expression):
    _write(tmp_path, [_record(baseline_expression=expression)])
    assert load_behaviour_profiles("case_x", ("s1",), tmp_path)["s1"].baseline_expression == expression


@pytest.mark.parametrize("records", [
    {},
    [_record(baseline_expression="angry")],
    [_record(baseline_expression="lying")],
    [_record(mood="sad")],
    [_record(demeanour=" ")],
    [{k: v for k, v in _record().items() if k != "when_evading"}],
    [_record(), _record()],
    [_record(), _record(suspect_id="s2")],
    [],
    [_record(sensitive_topics=[{"topic": "x", "keywords": [], "behaviour": "y"}])],
    [_record(sensitive_topics=[{"topic": "x", "keywords": "money", "behaviour": "y"}])],
])
def test_invalid_file_is_rejected(tmp_path, records):
    _write(tmp_path, records)
    with pytest.raises(ContractValidationError) as error:
        load_behaviour_profiles("case_x", ("s1",), tmp_path)
    assert error.value.code == "BEHAVIOUR_PROFILES_INVALID" and error.value.details
