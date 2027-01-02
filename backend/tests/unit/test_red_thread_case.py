
"""The playable case: suspect availability and the authoring rules its story depends on."""

from __future__ import annotations

import json
import shutil

import pytest

from shared.contracts.errors import ContractValidationError
from src.case_engine import CaseEngine
from src.case_engine.loader import DEFAULT_DATA_ROOT
from src.case_engine.validation import validate_case_data
from src.case_engine.loader import load_case_data
from src.progression import ProgressionManager, SuspectAvailability
from src.progression.suspect_availability import availability_from_dict, resolve_status

CASE = DEFAULT_DATA_ROOT / "case_001"
CULPRIT = "suspect_007"


def _json(name: str):
    return json.loads((CASE / name).read_text(encoding="utf-8"))


# ---------------------------------------------------------------- availability

def test_a_suspect_without_an_entry_is_always_available():
    status = resolve_status(None, ())
    assert status.met and status.suspected and status.available and not status.gone


def test_status_follows_the_reached_stages():
    entry = SuspectAvailability("s", "stage_2", "stage_3", "stage_4", "Died.")
    seen = []
    for last in range(1, 5):
        status = resolve_status(entry, [f"stage_{n}" for n in range(1, last + 1)])
        seen.append((status.met, status.suspected, status.available, status.gone_note))
    assert seen == [
        (False, False, False, ""),
        (True, False, True, ""),
        (True, True, True, ""),
        (True, True, False, "Died."),
    ]


def test_anaya_is_available_until_stage_4_and_gone_at_stage_5():
    progression = _json("progression.json")

    entry_data = next(
        item
        for item in progression["suspect_availability"]
        if item["suspect_id"] == "suspect_001"
    )
    entry = availability_from_dict(entry_data, "suspect_availability")

    before_stage_5 = [f"stage_{n}" for n in range(1, 5)]
    status_before = resolve_status(entry, before_stage_5)

    assert status_before.available is True
    assert status_before.gone is False

    through_stage_5 = [f"stage_{n}" for n in range(1, 6)]
    status_after = resolve_status(entry, through_stage_5)

    assert status_after.available is False
    assert status_after.gone is True
    assert status_after.gone_note == "Anaya Kapoor was killed on Wednesday night."


@pytest.mark.parametrize("suspect_id", ["suspect_002", "suspect_003"])
def test_kabir_and_nisha_remain_available_through_stage_5(suspect_id):
    progression = _json("progression.json")

    entry_data = next(
        (
            item
            for item in progression["suspect_availability"]
            if item["suspect_id"] == suspect_id
        ),
        None,
    )

    entry = (
        availability_from_dict(entry_data, "suspect_availability")
        if entry_data is not None
        else None
    )

    reached_stages = [f"stage_{n}" for n in range(1, 6)]
    status = resolve_status(entry, reached_stages)

    assert status.available is True
    assert status.gone is False


@pytest.mark.parametrize("data", [
    [],
    {},
    {"suspect_id": "s", "extra": 1},
    {"suspect_id": "s", "gone_stage_id": "stage_2"},
    {"suspect_id": "s", "gone_note": "Died."},
])
def test_malformed_entries_are_rejected(data):
    with pytest.raises((TypeError, ValueError)):
        availability_from_dict(data, "test")


@pytest.mark.parametrize("entry", [
    {"suspect_id": "suspect_999", "met_stage_id": "stage_2"},
    {"suspect_id": "suspect_004", "met_stage_id": "stage_99"},
    {"suspect_id": "suspect_004", "met_stage_id": "stage_3", "suspected_stage_id": "stage_2"},
    {"suspect_id": "suspect_004", "met_stage_id": "stage_9"},  # interview needed for stage 8
    {"suspect_id": "suspect_004", "gone_stage_id": "stage_2", "gone_note": "Gone."},
    {"suspect_id": "suspect_004", "interview_stage_id": "stage_8"},  # needed to reach stage 8
    {"suspect_id": "suspect_004", "interview_stage_id": "stage_99"},
])
def test_availability_that_breaks_the_case_is_rejected(tmp_path, entry):
    shutil.copytree(CASE, tmp_path / "case_001")
    path = tmp_path / "case_001" / "progression.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    data["suspect_availability"].append(entry)
    path.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises((ContractValidationError, ValueError)):
        ProgressionManager.from_engine(CaseEngine.load("case_001", tmp_path), tmp_path)


# ------------------------------------------------------------------- the case

def test_the_case_passes_the_validator():
    report = validate_case_data(load_case_data("case_001", DEFAULT_DATA_ROOT))
    assert not report.errors


def test_every_clue_can_be_collected_by_the_last_stage():
    stages = _json("progression.json")["stages"]
    gated = [clue for stage in stages for clue in stage.get("unlocks_clue_ids", ())]
    assert len(gated) == len(set(gated))
    early = {"clue_001", "clue_002", "clue_003", "clue_004", "clue_005"}
    assert {clue["clue_id"] for clue in _json("clues.json")} == set(gated) | early


def test_stages_only_require_clues_that_are_already_unlocked():
    available = {"clue_001", "clue_002", "clue_003", "clue_004", "clue_005"}
    for stage in _json("progression.json")["stages"]:
        assert set(stage.get("required_clue_ids", ())) <= available, stage["stage_id"]
        available |= set(stage.get("unlocks_clue_ids", ()))


def test_nothing_the_player_sees_at_the_start_gives_the_ending_away():
    """Profiles, motives and stage-1 texts reach the player or the model from the first minute."""
    texts = [json.dumps(_json("suspects.json")), json.dumps(_json("resolution.json")["motive_options"])]
    texts.append(json.dumps(_json("case.json")["description"]))
    joined = " ".join(texts).lower()
    for spoiler in ("neel", "bhasin", "tara is alive", "meera", "subject nine", "repeater"):
        assert spoiler not in joined


def test_the_case_follows_the_final_story():
    """Details the final story changed must not come back from the first draft."""
    clues = {clue["clue_id"]: clue["description"] for clue in _json("clues.json")}
    for clue_id, detail in {
        "clue_005": "only the invitation",
        "clue_007": "smashed",
        "clue_020": "better player",
        "clue_034": "cuff",
        "clue_036": "not in his book",
        "clue_040": "closing report",
        "clue_050": "since he was a boy",
        "clue_051": "try the basement",
    }.items():
        assert detail in clues[clue_id], clue_id
    everything = " ".join(path.read_text(encoding="utf-8") for path in CASE.glob("*.json")).lower()
    for dropped in ("ward log", "on her ward", "death certificate", "craft shop", "came recommended"):
        assert dropped not in everything


def test_the_memory_loss_is_gradual_and_comes_from_the_tablets():
    """The player can notice the pattern early, but only Ira's notebook says what causes it."""
    tablets = next(c for c in _json("clues.json") if c["clue_id"] == "clue_048")["description"]
    for detail in ("a little more each month", "half a tablet", "forgot nothing"):
        assert detail in tablets
    stages = {s["stage_id"]: s for s in _json("progression.json")["stages"]}
    assert "worse each month" in stages["stage_4"]["description"]
    assert "forgot his tablets" in stages["stage_6"]["description"]
    assert "clue_048" in stages["stage_9"]["unlocks_clue_ids"]
    for stage_id, stage in stages.items():
        assert "sedative" not in stage["description"], stage_id


def test_the_loopholes_stay_closed():
    """Each detail answers a question a careful player would ask."""
    clues = {clue["clue_id"]: clue["description"] for clue in _json("clues.json")}
    for clue_id, detail in {
        "clue_021": "never saw him",  # why does Aarav not recognise Neel?
        "clue_027": "yard door",  # why is the killer not on the street camera?
        "clue_034": "Half the department",  # why does the cord point only at Aarav?
        "clue_040": "searched the top of the box",  # why is the sheet still there?
        "clue_044": "died in an ambulance",  # why did nobody ask for Tara's body?
        "clue_051": "just seen her go down",  # how did Rana know where Ira was?
    }.items():
        assert detail in clues[clue_id], clue_id
    # Only D'Costa and the drawing name the child; the register does not.
    assert "Meera" not in clues["clue_029"]
    facts = {fact["fact_id"]: fact["statement"] for fact in _json("facts.json")}
    assert "never saw Neel's face" in facts["fact_050"]


def test_no_reaction_makes_the_culprit_confess_or_threaten_the_child():
    entry = next(k for k in _json("npc_knowledge.json") if k["suspect_id"] == CULPRIT)
    spoken = " ".join(r["stated_position"] for r in entry["evidence_reactions"]).lower()
    for word in ("kill", "murder", "tara", "meera", "puppeteer"):
        assert word not in spoken
    first = [r for r in entry["evidence_reactions"] if "fact_049" in r.get("reveals_fact_ids", ())]
    assert [r["required_stage_id"] for r in first] == ["stage_9"]


def test_reactions_happen_only_while_the_suspect_can_be_questioned():
    """A reaction is dead text if its clue arrives after the suspect is gone."""
    progression = _json("progression.json")
    order = {s["stage_id"]: n for n, s in enumerate(progression["stages"])}
    clue_at = {c: order[s["stage_id"]] for s in progression["stages"] for c in s.get("unlocks_clue_ids", ())}
    gone = {
        e["suspect_id"]: order[e["gone_stage_id"]]
        for e in progression["suspect_availability"] if "gone_stage_id" in e
    }
    for entry in _json("npc_knowledge.json"):
        for reaction in entry["evidence_reactions"]:
            opens = max(clue_at.get(reaction["clue_id"], 0), order.get(reaction.get("required_stage_id"), 0))
            assert opens < gone.get(entry["suspect_id"], len(order)), (entry["suspect_id"], reaction["clue_id"])
