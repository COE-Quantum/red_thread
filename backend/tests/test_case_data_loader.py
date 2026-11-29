"""Sprint 1 / A1: check that the case JSON files load correctly."""

import json
import shutil

import pytest

from shared.contracts.errors import ContractValidationError, ResourceNotFoundError
from src.case_engine.loader import CASE_FILES, load_case_data

# All tests in this file belong to Sprint 1.
pytestmark = pytest.mark.sprint1


def copy_case_for_test(tmp_path, project_case_data_root):
    # Copy real files into a temporary folder.
    # This keeps the original project JSON files safe during negative tests.
    test_root = tmp_path / "case_data"
    source_folder = project_case_data_root / "case_001"
    copied_folder = test_root / "case_001"
    shutil.copytree(source_folder, copied_folder)
    return test_root


def test_real_case_files_load_successfully(project_case_data_root):
    # Act: load the real case_001 JSON files.
    case_data = load_case_data("case_001", project_case_data_root)

    # Verify: the case, suspects, facts, clues and timeline were loaded.
    assert case_data.case.case_id == "case_001"
    assert len(case_data.suspects) == 3
    assert len(case_data.facts) > 0
    assert len(case_data.clues) > 0
    assert len(case_data.timeline_events) > 0


def test_invalid_case_id_is_rejected(project_case_data_root):
    # Arrange: ../ is not a valid case ID.
    # Act and verify: the loader must reject it with the expected error.
    with pytest.raises(ContractValidationError) as error:
        load_case_data("../case_001", project_case_data_root)

    assert error.value.code == "CASE_ID_INVALID"


def test_case_folder_that_does_not_exist_is_rejected(project_case_data_root):
    # Try to load a case folder that is not present.
    with pytest.raises(ResourceNotFoundError) as error:
        load_case_data("case_missing", project_case_data_root)

    assert error.value.code == "CASE_NOT_FOUND"


def test_missing_required_json_file_is_reported(tmp_path, project_case_data_root):
    # Arrange: make a safe copy and remove timeline.json from that copy.
    test_root = copy_case_for_test(tmp_path, project_case_data_root)
    copied_timeline = test_root / "case_001" / "timeline.json"
    copied_timeline.unlink()

    # Act: try to load a case with one required file missing.
    with pytest.raises(ResourceNotFoundError) as error:
        load_case_data("case_001", test_root)

    # Verify: the error tells us which required file is missing.
    assert error.value.code == "CASE_FILE_MISSING"
    assert "timeline.json" in str(error.value.details)


def test_broken_json_file_is_rejected(tmp_path, project_case_data_root):
    # Arrange: replace facts.json with text that is not valid JSON.
    test_root = copy_case_for_test(tmp_path, project_case_data_root)
    facts_file = test_root / "case_001" / "facts.json"
    facts_file.write_text("{not valid JSON", encoding="utf-8")

    # Act and verify: broken JSON must not be loaded.
    with pytest.raises(ContractValidationError) as error:
        load_case_data("case_001", test_root)

    assert error.value.code == "CASE_JSON_INVALID"


def test_duplicate_key_inside_json_is_rejected(tmp_path, project_case_data_root):
    # Arrange: add a second title key to case.json.
    test_root = copy_case_for_test(tmp_path, project_case_data_root)
    case_file = test_root / "case_001" / "case.json"
    case_text = case_file.read_text(encoding="utf-8")
    duplicate_title = '  "title": "A second title",\n'
    case_text = case_text.replace('  "title": "The Silent Witness",\n',
                                  '  "title": "The Silent Witness",\n' + duplicate_title,
                                  1)
    case_file.write_text(case_text, encoding="utf-8")

    # Act: the loader must catch the duplicate JSON key.
    with pytest.raises(ContractValidationError) as error:
        load_case_data("case_001", test_root)

    assert error.value.code == "CASE_JSON_INVALID"


def test_required_case_field_cannot_be_missing(tmp_path, project_case_data_root):
    # Arrange: remove the required title field from case.json.
    test_root = copy_case_for_test(tmp_path, project_case_data_root)
    case_file = test_root / "case_001" / "case.json"
    case_record = json.loads(case_file.read_text(encoding="utf-8"))
    case_record.pop("title")
    case_file.write_text(json.dumps(case_record), encoding="utf-8")

    # Act: load the case without its title.
    with pytest.raises(ContractValidationError) as error:
        load_case_data("case_001", test_root)

    # Verify: the loader reports the missing title field.
    assert error.value.code == "CASE_DATA_MALFORMED"
    assert "title" in str(error.value.details)


def test_unknown_case_field_is_not_accepted(tmp_path, project_case_data_root):
    # Arrange: add a field that is not part of the Case contract.
    test_root = copy_case_for_test(tmp_path, project_case_data_root)
    case_file = test_root / "case_001" / "case.json"
    case_record = json.loads(case_file.read_text(encoding="utf-8"))
    case_record["unknown_field"] = "unexpected data"
    case_file.write_text(json.dumps(case_record), encoding="utf-8")

    # Act: try to load the case with an unknown field.
    with pytest.raises(ContractValidationError) as error:
        load_case_data("case_001", test_root)

    assert error.value.code == "CASE_DATA_MALFORMED"
    assert "unknown_field" in str(error.value.details)


def test_suspects_file_must_contain_a_json_list(tmp_path, project_case_data_root):
    # Arrange: wrap the suspects list inside an object, which is not allowed.
    test_root = copy_case_for_test(tmp_path, project_case_data_root)
    suspects_file = test_root / "case_001" / "suspects.json"
    suspect_records = json.loads(suspects_file.read_text(encoding="utf-8"))
    suspects_file.write_text(json.dumps({"suspects": suspect_records}), encoding="utf-8")

    # Act: try to load the incorrectly shaped suspects file.
    with pytest.raises(ContractValidationError) as error:
        load_case_data("case_001", test_root)

    assert error.value.code == "CASE_DATA_MALFORMED"
    assert "expected a JSON array" in str(error.value.details)


def test_loader_required_file_list_is_correct():
    # Verify the five JSON files that the current loader requires.
    assert dict(CASE_FILES) == {
        "case": "case.json",
        "suspects": "suspects.json",
        "facts": "facts.json",
        "clues": "clues.json",
        "timeline": "timeline.json",
    }
