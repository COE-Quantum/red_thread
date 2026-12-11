
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable


@dataclass(frozen=True, slots=True)
class StageResult:
    """Result returned by one validation stage."""

    passed: bool
    reason_code: str = ""
    detail: str = ""

    def __post_init__(self) -> None:
        if not isinstance(self.passed, bool):
            raise TypeError("passed must be a boolean.")

        if not isinstance(self.reason_code, str):
            raise TypeError("reason_code must be a string.")

        if not isinstance(self.detail, str):
            raise TypeError("detail must be a string.")

        if self.passed and self.reason_code:
            raise ValueError("A successful stage cannot have a reason code.")

        if not self.passed and not self.reason_code:
            raise ValueError("A failed stage must have a reason code.")


@dataclass(slots=True)
class ValidationContext:
    """Shared data passed through the validation cascade."""

    raw_text: str
    request: Any
    metrics: Any
    extraction_result: Any = None
    reply_guard: Any = None
    hidden_statements: tuple[str, ...] = ()
    profile_texts: tuple[str, ...] = ()
    previous_replies: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class ValidationReport:
    """Final result of the sequential validation cascade."""

    passed: bool
    stage_results: tuple[tuple[str, StageResult], ...]

    @property
    def rejection_reasons(self) -> tuple[str, ...]:
        return tuple(
            f"{stage}:{result.reason_code}"
            for stage, result in self.stage_results
            if not result.passed
        )

    @property
    def failed_stage(self) -> str | None:
        for stage, result in self.stage_results:
            if not result.passed:
                return stage
        return None


Validator = Callable[[ValidationContext], StageResult]


class ValidationPipeline:
    """Runs schema, fact, hidden-knowledge and style checks in order."""

    def __init__(
        self,
        schema_validator: Validator,
        fact_verifier: Validator,
        hidden_knowledge_verifier: Validator,
        style_validator: Validator,
    ) -> None:
        self._stages: tuple[tuple[str, Validator], ...] = (
            ("schema", schema_validator),
            ("fact_verification", fact_verifier),
            ("hidden_knowledge", hidden_knowledge_verifier),
            ("style", style_validator),
        )

    def validate(self, context: ValidationContext) -> ValidationReport:
        results: list[tuple[str, StageResult]] = []

        for stage_name, validator in self._stages:
            try:
                result = validator(context)

                if not isinstance(result, StageResult):
                    raise TypeError(
                        f"{stage_name} validator must return StageResult."
                    )

            except Exception as exc:
                result = StageResult(
                    passed=False,
                    reason_code="VALIDATION_ERROR",
                    detail=f"{type(exc).__name__}: {exc}",
                )

            results.append((stage_name, result))

            # Stop immediately when a stage fails.
            if not result.passed:
                return ValidationReport(
                    passed=False,
                    stage_results=tuple(results),
                )

        return ValidationReport(
            passed=True,
            stage_results=tuple(results),
        )
