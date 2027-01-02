"""The playable case, played from the first card to the accusation through the API."""

from __future__ import annotations

import pytest

from .conftest import (
    API, FakeLLMEngine, complete_interview, discover, err, json_reply, new_session, ok, talk,
)

ANAYA, KABIR, NISHA, RANA, DCOSTA, RATHORE, DUTT = (f"suspect_00{n}" for n in range(1, 8))

# Reaching stage N + 1: the people to interview, then the clues to collect.
STEPS = {
    1: ((), (1, 3, 4)),
    2: ((ANAYA, KABIR, NISHA), (6, 8, 9)),
    3: ((), (14, 15, 17, 18)),
    4: ((), (20, 21, 23)),
    5: ((), (25, 28)),
    6: ((DCOSTA,), (29, 31, 33)),
    7: ((RANA, DUTT), (34, 35, 36)),
    8: ((RATHORE,), (37, 40, 41)),
}
ESSENTIAL = ["clue_045", "clue_046", "clue_049", "clue_051"]


@pytest.fixture
def engine():
    return FakeLLMEngine()


@pytest.fixture
def live(make_client, engine):
    return make_client(engine, case_data_root=None)


def play_to(client, sid: str, stage: int) -> None:
    for number in range(1, stage):
        interviews, clues = STEPS[number]
        for person in interviews:
            ok(talk(client, sid, person, "Walk me through your evening."))
            ok(complete_interview(client, sid, person))
        for clue in clues:
            ok(discover(client, sid, f"clue_{clue:03d}"))
        assert stage_of(client, sid) == f"stage_{number + 1}"


def stage_of(client, sid: str) -> str:
    return ok(client.get(f"{API}/sessions/{sid}"))["stage"]["stage_id"]


def people(client, sid: str) -> dict[str, dict]:
    found = ok(client.get(f"{API}/sessions/{sid}/suspects"))["suspects"]
    return {person["suspect_id"]: person for person in found}


def accuse(client, sid: str, suspect: str, clues=(), motive="motive_protect_identity"):
    return client.post(f"{API}/sessions/{sid}/accuse", json={
        "suspect_id": suspect, "motive_id": motive, "supporting_clue_ids": list(clues),
        "expected_revision": ok(client.get(f"{API}/sessions/{sid}"))["revision"],
    })


@pytest.mark.parametrize(("suspect", "clue", "expression", "admission"), [
    (ANAYA, "clue_017", "sad", "you were on the telephone"),
    (KABIR, "clue_014", "angry", "played a game with your brother"),
    (NISHA, "clue_018", "nervous", "one knot for each thing"),
])
def test_confrontation_changes_the_account_once(live, engine, suspect, clue, expression, admission):
    sid = new_session(live)
    play_to(live, sid, 4)
    evidence = ["clue_001", clue]
    engine.responder = lambda _: json_reply("As an AI language model I cannot help with that.")
    fallback = ok(talk(live, sid, suspect, presented_clue_ids=evidence))
    assert fallback["is_fallback"] and fallback["expression"] == "neutral"
    assert not fallback["evidence_reaction_consumed"] and fallback["consumed_clue_ids"] == []
    engine.responder = lambda _: json_reply()
    data = ok(talk(live, sid, suspect, presented_clue_ids=evidence))
    assert data["expression"] == expression
    assert data["evidence_reaction_consumed"] and data["consumed_clue_ids"] == [clue]
    assert admission in engine.prompts[-1].lower()
    repeat = ok(talk(live, sid, suspect, presented_clue_ids=evidence))
    assert not repeat["evidence_reaction_consumed"] and repeat["consumed_clue_ids"] == []
    follow_up = ok(talk(live, sid, suspect))
    assert follow_up["expression"] == "neutral"
    assert admission in engine.prompts[-1].lower()


def test_nisha_names_neel_only_at_the_photograph_confrontation(live, engine):
    sid = new_session(live)
    play_to(live, sid, 2)
    ok(discover(live, sid, "clue_011"))
    before = prompt_for(live, engine, sid, NISHA, "Who is in the picture?", ["clue_011"])
    assert "Neel Bhasin" not in before
    for person in (ANAYA, KABIR, NISHA):
        ok(talk(live, sid, person))
        ok(complete_interview(live, sid, person))
    for clue in (6, 8, 9, 14, 15, 17, 18):
        ok(discover(live, sid, f"clue_{clue:03d}"))
    assert stage_of(live, sid) == "stage_4"
    engine.responder = lambda _: json_reply("His name was Neel Bhasin. They found his ring.")
    reply = ok(talk(live, sid, NISHA, "Who is in the picture?", presented_clue_ids=["clue_011"]))
    assert not reply["is_fallback"] and "Neel Bhasin" in reply["npc_response"]
    assert reply["consumed_clue_ids"] == ["clue_011"]


def test_the_case_can_be_solved(live):
    sid = new_session(live)
    play_to(live, sid, 9)
    for clue in ESSENTIAL:
        ok(discover(live, sid, clue))
    result = ok(accuse(live, sid, DUTT, ESSENTIAL))
    assert result["verdict"] == "perfect_conviction"
    assert "Tara" in str(result["revealed_facts"])


def test_people_enter_become_suspects_and_die_as_the_story_moves(live):
    sid = new_session(live)
    start = people(live, sid)
    assert DCOSTA not in start and start[DUTT]["suspected"] is False
    err(talk(live, sid, DCOSTA), 404, "NPC_NOT_FOUND")
    err(accuse(live, sid, DCOSTA), 404, "NPC_NOT_FOUND")
    err(accuse(live, sid, DUTT), 403, "NOT_A_SUSPECT")

    play_to(live, sid, 5)
    anaya = people(live, sid)[ANAYA]
    assert anaya["available"] is False and "killed" in anaya["unavailable_note"]
    history_url = f"{API}/sessions/{sid}/history"
    history = ok(live.get(history_url))
    assert any(m["speaker_id"] == ANAYA for m in history["messages"])
    err(talk(live, sid, ANAYA), 409, "SUSPECT_GONE")
    err(live.post(f"{API}/sessions/{sid}/dialogue/stream", json={
        "npc_id": ANAYA, "message": "Are you there?",
    }), 409, "SUSPECT_GONE")
    assert ok(live.get(history_url)) == history


def test_rathore_cannot_die_before_he_is_confronted(live, engine):
    """His interview stays open until stage 8, so finding the last clue cannot skip the scene."""
    sid = new_session(live)
    ok(talk(live, sid, RATHORE, "How are you?"))
    assert people(live, sid)[RATHORE]["interview_open"] is False
    err(complete_interview(live, sid, RATHORE), 409, "INTERVIEW_NOT_OPEN")

    play_to(live, sid, 8)
    for clue in ("clue_037", "clue_040", "clue_041"):
        ok(discover(live, sid, clue))
    assert stage_of(live, sid) == "stage_8"
    engine.prompts.clear()
    ok(talk(live, sid, RATHORE, "Explain this.", presented_clue_ids=["clue_041"]))
    assert "she rang you first, son. four times." in engine.prompts[0].lower()
    ok(complete_interview(live, sid, RATHORE))
    assert stage_of(live, sid) == "stage_9"


def test_the_last_stage_has_the_right_people(live):
    sid = new_session(live)
    play_to(live, sid, 9)
    final = people(live, sid)
    assert len(final) == 7 and all(person["suspected"] for person in final.values())
    assert {i for i, person in final.items() if not person["available"]} == {ANAYA, RATHORE}


def test_prompts_do_not_carry_the_ending_early(live, engine):
    """What the model is never told, it cannot leak."""
    sid = new_session(live)
    play_to(live, sid, 8)
    for person in (KABIR, RANA, DCOSTA, RATHORE, DUTT):
        engine.prompts.clear()
        ok(talk(live, sid, person, "What are you not telling me?"))
        assert engine.prompts
        prompt = " ".join(engine.prompts).lower()
        for secret in ("tara is alive", "tara survived", "neel bhasin", "subject nine", "black king holds"):
            assert secret not in prompt, (person, secret)


def test_the_pass_identification_reaches_the_culprit_as_a_reaction(live, engine):
    sid = new_session(live)
    play_to(live, sid, 9)
    ok(discover(live, sid, "clue_051"))
    engine.prompts.clear()
    ok(talk(live, sid, DUTT, "Look at this face.", presented_clue_ids=["clue_051"]))
    assert "she had a good eye" in engine.prompts[0].lower()


REACTION_HEADER = "[YOUR REACTION TO THE PRESENTED EVIDENCE]"


def prompt_for(client, engine, sid: str, person: str, question: str, clues=()) -> str:
    engine.prompts.clear()
    ok(talk(client, sid, person, question, presented_clue_ids=list(clues)))
    return engine.prompts[0]


def reactions_in(prompt: str) -> str:
    return prompt.split(REACTION_HEADER)[1].split("\n[")[0]


def test_the_culprit_does_not_take_his_admission_back(live, engine):
    sid = new_session(live)
    play_to(live, sid, 9)
    for clue in ("clue_047", "clue_051"):
        ok(discover(live, sid, clue))
    before = prompt_for(live, engine, sid, DUTT, "And this number?", ["clue_047"])
    assert "Neel Bhasin" not in before and "confess" not in reactions_in(before)
    prompt_for(live, engine, sid, DUTT, "Look at this face.", ["clue_051"])

    # Without evidence the admitted fact stays usable, and a reply that says it is accepted.
    engine.responder = lambda prompt: json_reply("Yes. I was Neel Bhasin before I was Samar Dutt.")
    engine.prompts.clear()
    reply = ok(talk(live, sid, DUTT, "Are you sure about that name?"))
    assert "[fact_049]" in engine.prompts[0]
    assert reply["is_fallback"] is False and "Neel Bhasin" in reply["npc_response"]

    # With other evidence the admission is still his position, and nothing asks him to hide it.
    engine.responder = lambda prompt: json_reply()
    later_prompt = prompt_for(live, engine, sid, DUTT, "And this number?", ["clue_047"])
    later = reactions_in(later_prompt)
    assert "[fact_049]" in later_prompt  # the admitted fact remains authorized
    assert "she had a good eye" in later.lower()
    assert "never confess" in later.lower()
    assert "fact_049" not in later and "any other name" not in later


@pytest.mark.parametrize("clue, contradictions", [
    ("clue_002", ("on Monday that",)),
    ("clue_015", ("I went on Monday",)),
    ("clue_016", ("sent you away", "from eight until midnight")),
])
def test_kabir_is_not_told_to_admit_and_deny_the_same_thing(live, engine, clue, contradictions):
    """Until he is shown his fingerprints, he denies having seen his brother on Monday."""
    sid = new_session(live)
    play_to(live, sid, 4)
    if clue != "clue_015":  # already collected on the way
        ok(discover(live, sid, clue))
    reactions = reactions_in(prompt_for(live, engine, sid, KABIR, "Explain this.", [clue]))
    assert "on Sunday" in reactions
    for line in (*contradictions, "9:15 PM"):
        assert line not in reactions, line


def test_kabir_corrects_his_alibi_only_after_he_is_shown_the_footage(live, engine):
    sid = new_session(live)
    play_to(live, sid, 4)
    ok(discover(live, sid, "clue_016"))
    question = "Where were you on Monday night?"
    assert "[fact_021]" not in prompt_for(live, engine, sid, KABIR, question)
    prompt_for(live, engine, sid, KABIR, "Explain this.", ["clue_016"])
    assert "[fact_021]" in prompt_for(live, engine, sid, KABIR, question)


def test_the_culprit_gives_his_false_alibi_without_being_shown_evidence(live, engine):
    sid = new_session(live)
    play_to(live, sid, 8)
    prompt = prompt_for(live, engine, sid, DUTT, "Where was I on Monday night?")
    assert "from 9:00 PM to 9:45 PM" in prompt


def test_the_culprit_does_not_volunteer_which_day_he_got_the_files(live, engine):
    sid = new_session(live)
    play_to(live, sid, 8)
    ok(discover(live, sid, "clue_022"))
    assert "Wednesday onwards" not in prompt_for(live, engine, sid, DUTT, "When did you get the files?")
    shown = prompt_for(live, engine, sid, DUTT, "How did you know?", ["clue_022"])
    assert "Inspector Rana sends you" in shown and "Wednesday onwards" not in shown

def test_anaya_cannot_reveal_neel_before_his_identification(live, engine):
    sid = new_session(live)
    play_to(live, sid, 4)
    engine.responder = lambda _: json_reply("His name was Neel Bhasin.")
    result = ok(talk(live, sid, ANAYA, "Who did you hear?"))
    assert result["is_fallback"]


def test_anaya_can_say_she_believed_him_dead(live, engine):
    sid = new_session(live)
    play_to(live, sid, 3)
    ok(discover(live, sid, "clue_017"))
    engine.responder = lambda _: json_reply("I believed him dead.")
    result = ok(talk(live, sid, ANAYA, "How did you hear him?", presented_clue_ids=["clue_017"]))
    assert not result["is_fallback"]


def test_nisha_can_identify_the_fourth_man(live, engine):
    sid = new_session(live)
    play_to(live, sid, 4)
    ok(discover(live, sid, "clue_011"))
    engine.responder = lambda _: json_reply("The fourth man is Neel Bhasin.")
    result = ok(talk(live, sid, NISHA, "Who is in the photograph?", presented_clue_ids=["clue_011"]))
    assert not result["is_fallback"]


def test_unpresented_evidence_does_not_trigger_emotion(live, engine):
    sid = new_session(live)
    play_to(live, sid, 3)
    engine.prompts.clear()
    ok(talk(live, sid, ANAYA, "What do you know?"))
    prompt = engine.prompts[-1].lower()
    assert "relieved to stop pretending" not in prompt
    assert "reaction to clue_017" not in prompt

def test_gated_reaction_survives_concurrent_clue_discovery(live, engine):
    sid = new_session(live)
    play_to(live, sid, 2)
    ok(discover(live, sid, "clue_011"))
    def answer(prompt):
        ok(discover(live, sid, "clue_006"))
        return json_reply()
    engine.responder = answer
    reply = ok(talk(live, sid, NISHA, "Who is in the picture?", presented_clue_ids=["clue_011"]))
    assert not reply["is_fallback"]


def test_progress_only_shows_met_suspects_and_revealed_counts(live):
    sid = new_session(live)
    data = ok(live.get(f"{API}/sessions/{sid}/progress"))
    counts = data["suspect_clue_counts"]
    assert all(item["suspect_id"] != DCOSTA for item in counts)
    assert all(set(item) == {"suspect_id", "revealed"} for item in counts)


def test_repeated_identification_keeps_limits(live, engine):
    sid = new_session(live)
    play_to(live, sid, 9)
    ok(discover(live, sid, "clue_051"))
    ok(talk(live, sid, DUTT, "Explain this.", presented_clue_ids=["clue_051"]))
    engine.prompts.clear()
    ok(talk(live, sid, DUTT, "Explain this again.", presented_clue_ids=["clue_051"]))
    assert "Do not threaten anyone" in engine.prompts[-1]
    assert "Do not mention a child" in engine.prompts[-1]


def test_anaya_photo_hint_does_not_reveal_neel(live, engine):
    sid = new_session(live)
    play_to(live, sid, 4)
    ok(discover(live, sid, "clue_011"))
    engine.prompts.clear()
    ok(talk(live, sid, ANAYA, "Who is the man in this photograph?"))
    assert "photograph_and_neel" not in engine.prompts[-1]


def test_kabir_dinner_story_does_not_conflict_after_visit_admission(live, engine):
    sid = new_session(live)
    play_to(live, sid, 4)
    ok(talk(live, sid, KABIR, "Explain this.", presented_clue_ids=["clue_014"]))
    engine.prompts.clear()
    ok(talk(live, sid, KABIR, "Where were you?"))
    prompt = engine.prompts[-1].lower()
    assert "played a game with your brother" in prompt
    assert "from eight until midnight" not in prompt
