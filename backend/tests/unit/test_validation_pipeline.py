
from __future__ import annotations

import pytest

from src.llm.validation_pipeline import (
    StageResult,
    ValidationContext,
    ValidationPipeline,
)


@pytest.fixture
def context() -> ValidationContext:
    return ValidationContext(
        raw_text='{"content": "Hello", "cited_fact_ids": [], "cited_clue_ids": []}',
        request=None,
        metrics=None,
    )


def test_all_stages_run_in_correct_order(context: ValidationContext) -> None:
    calls: list[str] = []

    def validator(name: str):
        def run(_: ValidationContext) -> StageResult:
            calls.append(name)
            return StageResult(passed=True)
        return run

    pipeline = ValidationPipeline(
        schema_validator=validator("schema"),
        fact_verifier=validator("fact_verification"),
        hidden_knowledge_verifier=validator("hidden_knowledge"),
        style_validator=validator("style"),
    )

    report = pipeline.validate(context)

    assert report.passed is True
    assert calls == [
        "schema",
        "fact_verification",
        "hidden_knowledge",
        "style",
    ]
    assert report.failed_stage is None
    assert report.rejection_reasons == ()


def test_schema_failure_stops_entire_pipeline(
    context: ValidationContext,
) -> None:
    calls: list[str] = []

    def schema(_: ValidationContext) -> StageResult:
        calls.append("schema")
        return StageResult(
            passed=False,
            reason_code="SCHEMA_PARSE_ERROR",
            detail="Invalid JSON",
        )

    def later_stage(name: str):
        def run(_: ValidationContext) -> StageResult:
            calls.append(name)
            return StageResult(passed=True)
        return run

    pipeline = ValidationPipeline(
        schema_validator=schema,
        fact_verifier=later_stage("fact_verification"),
        hidden_knowledge_verifier=later_stage("hidden_knowledge"),
        style_validator=later_stage("style"),
    )

    report = pipeline.validate(context)

    assert report.passed is False
    assert report.failed_stage == "schema"
    assert calls == ["schema"]
    assert report.rejection_reasons == ("schema:SCHEMA_PARSE_ERROR",)


@pytest.mark.parametrize(
    ("failed_stage", "expected_calls"),
    [
        (
            "fact_verification",
            ["schema", "fact_verification", "hidden_knowledge", "style"],
        ),
        (
            "hidden_knowledge",
            ["schema", "fact_verification", "hidden_knowledge", "style"],
        ),
        (
            "style",
            ["schema", "fact_verification", "hidden_knowledge", "style"],
        ),
    ],
)

def test_intermediate_failure_runs_remaining_stages(
    context: ValidationContext,
    failed_stage: str,
    expected_calls: list[str],
) -> None:
    calls: list[str] = []

    def make_validator(name: str):
        def run(_: ValidationContext) -> StageResult:
            calls.append(name)

            if name == failed_stage:
                return StageResult(
                    passed=False,
                    reason_code="TEST_REJECTION",
                    detail="Deliberate test failure",
                )

            return StageResult(passed=True)
        return run

    pipeline = ValidationPipeline(
        schema_validator=make_validator("schema"),
        fact_verifier=make_validator("fact_verification"),
        hidden_knowledge_verifier=make_validator("hidden_knowledge"),
        style_validator=make_validator("style"),
    )

    report = pipeline.validate(context)

    assert report.passed is False
    assert report.failed_stage == failed_stage
    assert calls == expected_calls
    assert len(report.rejection_reasons) == 1


def test_unexpected_exception_becomes_structured_failure(
    context: ValidationContext,
) -> None:
    def broken_schema(_: ValidationContext) -> StageResult:
        raise RuntimeError("Unexpected validator failure")

    pipeline = ValidationPipeline(
        schema_validator=broken_schema,
        fact_verifier=lambda _: StageResult(passed=True),
        hidden_knowledge_verifier=lambda _: StageResult(passed=True),
        style_validator=lambda _: StageResult(passed=True),
    )

    report = pipeline.validate(context)

    assert report.passed is False
    assert report.failed_stage == "schema"
    assert report.rejection_reasons == ("schema:VALIDATION_ERROR",)
    assert "Unexpected validator failure" in report.stage_results[0][1].detail


def test_stage_result_rejects_invalid_reason_codes() -> None:
    with pytest.raises(ValueError):
        StageResult(passed=False)

    with pytest.raises(ValueError):
        StageResult(passed=True, reason_code="SHOULD_NOT_EXIST")
