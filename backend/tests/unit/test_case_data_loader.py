"""Sprint 1 / A1: check that broken or missing case JSON files are rejected.

Loading the real case_001 files is covered by every test that uses the shared fixtures.
"""

import json
import shutil

import pytest

from shared.contracts.errors import ContractValidationError, ResourceNotFoundError
from src.case_engine.loader import load_case_data

# All tests in this file belong to Sprint 1.
pytestmark = pytest.mark.sprint1


@pytest.fixture
def case_copy(tmp_path, project_case_data_root):
    # Copy the real files so these negative tests never change the project's JSON.
    folder = tmp_path / "case_data" / "case_001"
    shutil.copytree(project_case_data_root / "case_001", folder)
    return folder


def edit_json(path, change):
    # Load a JSON file, replace it with change(data).
    data = json.loads(path.read_text(encoding="utf-8"))
    path.write_text(json.dumps(change(data)), encoding="utf-8")


def without_title(case):
    return {key: value for key, value in case.items() if key != "title"}


def test_invalid_case_id_is_rejected(project_case_data_root):
    # ../ is not a valid case ID.
    with pytest.raises(ContractValidationError) as error:
        load_case_data("../case_001", project_case_data_root)
    assert error.value.code == "CASE_ID_INVALID"


def test_case_folder_that_does_not_exist_is_rejected(project_case_data_root):
    with pytest.raises(ResourceNotFoundError) as error:
        load_case_data("case_missing", project_case_data_root)
    assert error.value.code == "CASE_NOT_FOUND"


def test_missing_required_json_file_is_reported(case_copy):
    (case_copy / "timeline.json").unlink()
    with pytest.raises(ResourceNotFoundError) as error:
        load_case_data("case_001", case_copy.parent)
    assert error.value.code == "CASE_FILE_MISSING"
    assert "timeline.json" in str(error.value.details)


@pytest.mark.parametrize("filename, text", [
    ("facts.json", "{not valid JSON"),
    ("case.json", '{"title": "The Silent Witness", "title": "A second title"}'),  # duplicate key
])
def test_invalid_json_text_is_rejected(case_copy, filename, text):
    (case_copy / filename).write_text(text, encoding="utf-8")
    with pytest.raises(ContractValidationError) as error:
        load_case_data("case_001", case_copy.parent)
    assert error.value.code == "CASE_JSON_INVALID"


@pytest.mark.parametrize("filename, change, detail", [
    ("case.json", without_title, "title"),                                      # required field missing
    ("case.json", lambda case: {**case, "unknown_field": "x"}, "unknown_field"),
    ("suspects.json", lambda suspects: {"suspects": suspects}, "expected a JSON array"),
])
def test_malformed_record_is_rejected(case_copy, filename, change, detail):
    edit_json(case_copy / filename, change)
    with pytest.raises(ContractValidationError) as error:
        load_case_data("case_001", case_copy.parent)
    assert error.value.code == "CASE_DATA_MALFORMED"
    assert detail in str(error.value.details)
