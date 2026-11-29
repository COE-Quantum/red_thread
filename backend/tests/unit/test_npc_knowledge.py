"""Sprint 2 / B1: check the current known, unknown and secret NPC facts."""

import json
import shutil

import pytest

from shared.contracts.errors import ContractValidationError
from src.progression.knowledge import load_npc_knowledge

pytestmark = pytest.mark.sprint2


def copy_case_for_test(tmp_path, project_case_data_root):
    # Use a copy so these negative tests do not change the real project files.
    test_root = tmp_path / "case_data"
    source_folder = project_case_data_root / "case_001"
    copied_folder = test_root / "case_001"
    shutil.copytree(source_folder, copied_folder)
    return test_root


def test_npc_knowledge_exists_for_all_three_suspects(case_001_engine, project_case_data_root):
    # Act: load the NPC knowledge written in npc_knowledge.json.
    knowledge = load_npc_knowledge(case_001_engine, project_case_data_root)

    # Verify: every suspect has one knowledge record.
    assert len(knowledge) == 3
    assert set(knowledge.keys()) == set(case_001_engine.case.suspect_ids)


def test_npc_knowledge_lists_use_tuples_and_permitted_facts_are_known_or_secret(
    case_001_engine, project_case_data_root
):
    # Act: load the knowledge for all suspects.
    knowledge = load_npc_knowledge(case_001_engine, project_case_data_root)

    # Check every suspect's knowledge record.
    for suspect_id in case_001_engine.case.suspect_ids:
        entry = knowledge[suspect_id]

        # The current contract stores these lists as tuples.
        assert isinstance(entry.known_fact_ids, tuple)
        assert isinstance(entry.unknown_fact_ids, tuple)
        assert isinstance(entry.secret_fact_ids, tuple)

        # Permitted means known facts plus secret facts for that NPC.
        expected_permitted = set(entry.known_fact_ids) | set(entry.secret_fact_ids)
        assert set(entry.permitted_fact_ids) == expected_permitted


def test_known_unknown_and_secret_fact_lists_do_not_overlap(
    case_001_engine, project_case_data_root
):
    # Act: load all NPC knowledge records.
    knowledge = load_npc_knowledge(case_001_engine, project_case_data_root)

    # Verify: a fact cannot be in two different knowledge groups for one NPC.
    for entry in knowledge.values():
        known_ids = set(entry.known_fact_ids)
        unknown_ids = set(entry.unknown_fact_ids)
        secret_ids = set(entry.secret_fact_ids)

        assert known_ids.isdisjoint(unknown_ids)
        assert known_ids.isdisjoint(secret_ids)
        assert unknown_ids.isdisjoint(secret_ids)


def test_unknown_fact_id_in_json_is_rejected(
    tmp_path, case_001_engine, project_case_data_root
):
    # Arrange: copy the case and add a fact ID that does not exist.
    test_root = copy_case_for_test(tmp_path, project_case_data_root)
    knowledge_file = test_root / "case_001" / "npc_knowledge.json"
    records = json.loads(knowledge_file.read_text(encoding="utf-8"))
    records[0]["known_fact_ids"].append("fact_999")
    knowledge_file.write_text(json.dumps(records), encoding="utf-8")

    # Act and verify: the knowledge loader must reject the unknown fact ID.
    with pytest.raises(ContractValidationError) as error:
        load_npc_knowledge(case_001_engine, test_root)

    assert error.value.code == "NPC_KNOWLEDGE_INVALID"
    assert "fact_999" in str(error.value.details)


def test_every_suspect_must_have_a_knowledge_record(
    tmp_path, case_001_engine, project_case_data_root
):
    # Arrange: remove one suspect's record from the copied JSON file.
    test_root = copy_case_for_test(tmp_path, project_case_data_root)
    knowledge_file = test_root / "case_001" / "npc_knowledge.json"
    records = json.loads(knowledge_file.read_text(encoding="utf-8"))
    records.pop()
    knowledge_file.write_text(json.dumps(records), encoding="utf-8")

    # Act and verify: a missing suspect record is rejected.
    with pytest.raises(ContractValidationError) as error:
        load_npc_knowledge(case_001_engine, test_root)

    assert error.value.code == "NPC_KNOWLEDGE_INVALID"
    assert "no knowledge entry" in str(error.value.details)


def test_duplicate_suspect_knowledge_record_is_rejected(
    tmp_path, case_001_engine, project_case_data_root
):
    # Arrange: copy the first NPC record to the end of the file.
    test_root = copy_case_for_test(tmp_path, project_case_data_root)
    knowledge_file = test_root / "case_001" / "npc_knowledge.json"
    records = json.loads(knowledge_file.read_text(encoding="utf-8"))
    records.append(records[0])
    knowledge_file.write_text(json.dumps(records), encoding="utf-8")

    # Act and verify: one suspect cannot have duplicate knowledge records.
    with pytest.raises(ContractValidationError) as error:
        load_npc_knowledge(case_001_engine, test_root)

    assert error.value.code == "NPC_KNOWLEDGE_INVALID"
    assert "duplicate suspect_id" in str(error.value.details)


def test_unapproved_beliefs_field_is_not_accepted_yet(
    tmp_path, case_001_engine, project_case_data_root
):
    # Sprint 1-2 JSON has known, unknown and secret fields only.
    # Do not add a beliefs field until the team approves the contract and data.
    test_root = copy_case_for_test(tmp_path, project_case_data_root)
    knowledge_file = test_root / "case_001" / "npc_knowledge.json"
    records = json.loads(knowledge_file.read_text(encoding="utf-8"))
    records[0]["beliefs"] = []
    knowledge_file.write_text(json.dumps(records), encoding="utf-8")

    # Act and verify: the current loader rejects the unapproved field.
    with pytest.raises(ContractValidationError) as error:
        load_npc_knowledge(case_001_engine, test_root)

    assert error.value.code == "NPC_KNOWLEDGE_INVALID"
    assert "beliefs" in str(error.value.details)
