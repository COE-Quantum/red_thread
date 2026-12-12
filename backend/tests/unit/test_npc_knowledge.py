"""Sprint 2 / B1: check that invalid NPC knowledge files are rejected.

The real file is loaded (and so validated) by every test that uses the progression fixture.
"""

import json
import shutil

import pytest

from shared.contracts.errors import ContractValidationError
from src.progression.knowledge import load_npc_knowledge

pytestmark = pytest.mark.sprint2


def add_unknown_fact(records):
    records[0]["known_fact_ids"].append("fact_999")


def remove_a_suspect(records):
    records.pop()


def repeat_a_suspect(records):
    records.append(records[0])


def add_beliefs(records):
    # Do not add a beliefs field until the team approves the contract and data.
    records[0]["beliefs"] = []


def make_secret_fact_known_too(records):
    record = next(r for r in records if r["secret_fact_ids"])
    record["known_fact_ids"].append(record["secret_fact_ids"][0])


@pytest.mark.parametrize("change, detail", [
    (add_unknown_fact, "fact_999"),
    (remove_a_suspect, "no knowledge entry"),
    (repeat_a_suspect, "duplicate suspect_id"),
    (add_beliefs, "beliefs"),
    (make_secret_fact_known_too, "more than one knowledge list"),
])
def test_invalid_knowledge_file_is_rejected(
    tmp_path, case_001_engine, project_case_data_root, change, detail
):
    # Arrange: change a copy so the real project file stays untouched.
    shutil.copytree(project_case_data_root / "case_001", tmp_path / "case_001")
    knowledge_file = tmp_path / "case_001" / "npc_knowledge.json"
    records = json.loads(knowledge_file.read_text(encoding="utf-8"))
    change(records)
    knowledge_file.write_text(json.dumps(records), encoding="utf-8")

    # Act and verify: the knowledge loader reports the problem.
    with pytest.raises(ContractValidationError) as error:
        load_npc_knowledge(case_001_engine, tmp_path)
    assert error.value.code == "NPC_KNOWLEDGE_INVALID"
    assert detail in str(error.value.details)
