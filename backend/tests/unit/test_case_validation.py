"""Sprint 1 / A1-A2: check that case records agree with one another."""

from dataclasses import replace

import pytest

from shared.contracts.errors import ContractValidationError
from src.case_engine import CaseEngine
from src.case_engine.validation import Severity, validate_case_data

pytestmark = pytest.mark.sprint1


def test_real_case_data_has_no_validation_errors(case_001_data):
    # Act: validate the real CASE_001 data.
    report = validate_case_data(case_001_data)

    # Verify: there are no error-level issues.
    assert report.is_valid is True
    assert report.errors == ()


def test_case_cannot_list_a_fact_that_is_not_loaded(case_001_data):
    # Arrange: remove the last fact from the loaded data.
    # replace() creates a changed copy because the original data is read-only.
    changed_data = replace(case_001_data, facts=case_001_data.facts[:-1])

    # Act: check the changed case data.
    report = validate_case_data(changed_data)

    # Verify: the case validator reports a missing record.
    assert any(issue.code == "MISSING_RECORD" for issue in report.errors)


def test_clue_cannot_reference_a_fact_that_does_not_exist(case_001_data):
    # Arrange: give the first clue an invalid fact ID.
    first_clue = case_001_data.clues[0]
    changed_clue = replace(first_clue, related_fact_ids=("fact_missing",))
    changed_clues = (changed_clue,) + case_001_data.clues[1:]
    changed_data = replace(case_001_data, clues=changed_clues)

    # Act: validate the changed data.
    report = validate_case_data(changed_data)

    # Verify: the clue's invalid fact reference is reported.
    assert any(issue.code == "UNKNOWN_FACT_REFERENCE" for issue in report.errors)


def test_timeline_event_cannot_reference_a_missing_fact(case_001_data):
    # Arrange: put an unknown fact ID on the first timeline event.
    first_event = case_001_data.timeline_events[0]
    changed_event = replace(first_event, related_fact_ids=("fact_missing",))
    changed_events = (changed_event,) + case_001_data.timeline_events[1:]
    changed_data = replace(case_001_data, timeline_events=changed_events)

    # Act: validate the changed data.
    report = validate_case_data(changed_data)

    # Verify: the invalid fact reference is reported.
    assert any(issue.code == "UNKNOWN_FACT_REFERENCE" for issue in report.errors)


def test_timeline_must_use_an_allowed_certainty_tag(case_001_data):
    # Arrange: use a certainty tag that the project does not support.
    first_event = case_001_data.timeline_events[0]
    changed_event = replace(
        first_event,
        timestamp="Day 1 at night [made-up-tag]",
    )
    changed_events = (changed_event,) + case_001_data.timeline_events[1:]
    changed_data = replace(case_001_data, timeline_events=changed_events)

    # Act: validate the changed data.
    report = validate_case_data(changed_data)

    # Verify: the timestamp is reported as invalid.
    assert any(issue.code == "TIMESTAMP_INVALID" for issue in report.errors)


def test_fact_must_use_a_supported_schema_version(case_001_data):
    # Arrange: change the first fact to an unsupported schema version.
    first_fact = case_001_data.facts[0]
    changed_fact = replace(first_fact, schema_version="99.0")
    changed_facts = (changed_fact,) + case_001_data.facts[1:]
    changed_data = replace(case_001_data, facts=changed_facts)

    # Act: validate the changed data.
    report = validate_case_data(changed_data)

    # Verify: the unsupported version is reported.
    assert any(issue.code == "UNSUPPORTED_SCHEMA_VERSION" for issue in report.errors)


def test_fact_ids_must_be_unique(case_001_data):
    # Arrange: add the first fact to the list one more time.
    changed_facts = case_001_data.facts + (case_001_data.facts[0],)
    changed_data = replace(case_001_data, facts=changed_facts)

    # Act: validate the changed data.
    report = validate_case_data(changed_data)

    # Verify: duplicate IDs are reported.
    assert any(issue.code == "DUPLICATE_ID" for issue in report.errors)


def test_case_engine_rejects_invalid_case_data(case_001_data):
    # Arrange: make a clue refer to a fact that does not exist.
    first_clue = case_001_data.clues[0]
    changed_clue = replace(first_clue, related_fact_ids=("fact_missing",))
    changed_data = replace(
        case_001_data,
        clues=(changed_clue,) + case_001_data.clues[1:],
    )

    # Act and verify: CaseEngine must not accept invalid case data.
    with pytest.raises(ContractValidationError) as error:
        CaseEngine.from_case_data(changed_data)

    assert error.value.code == "CASE_DATA_INVALID"


def test_clue_without_fact_is_a_warning_not_an_error(case_001_data):
    # Arrange: remove the fact references from one clue.
    first_clue = case_001_data.clues[0]
    changed_clue = replace(first_clue, related_fact_ids=())
    changed_data = replace(
        case_001_data,
        clues=(changed_clue,) + case_001_data.clues[1:],
    )

    # Act: validate the changed data.
    report = validate_case_data(changed_data)

    # Verify: this condition is a warning, so the case remains valid.
    warning_found = any(
        issue.code == "CLUE_WITHOUT_FACTS" and issue.severity is Severity.WARNING
        for issue in report.issues
    )
    assert warning_found is True
    assert report.is_valid is True
