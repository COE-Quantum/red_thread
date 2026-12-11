
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Any, Pattern

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

from shared.contracts.dialogue import (
    DialogueDraft,
    DialogueRequest,
    GenerationMetrics,
)
from shared.contracts.errors import ContractValidationError


FACT_ID_PATTERN: Pattern[str] = re.compile(
    r"\bfact_\d{3}\b", re.IGNORECASE
)
CLUE_ID_PATTERN: Pattern[str] = re.compile(
    r"\bclue_\d{3}\b", re.IGNORECASE
)
THINK_TAG_PATTERN: Pattern[str] = re.compile(
    r"<think>[\s\S]*?</think>", re.IGNORECASE
)
MARKDOWN_JSON_PATTERN: Pattern[str] = re.compile(
    r"```(?:json)?\s*(\{[\s\S]*?\})\s*```",
    re.IGNORECASE,
)


class DialogueOutputSchema(BaseModel):
    """Strict schema for raw LLM dialogue output."""

    model_config = ConfigDict(
        extra="forbid",
        strict=True,
    )

    content: str = Field(min_length=1, max_length=600)
    cited_fact_ids: list[str]
    cited_clue_ids: list[str]

    @field_validator("content")
    @classmethod
    def validate_content(cls, value: str) -> str:
        value = value.strip()

        if not value:
            raise ValueError("content must not be empty.")

        return value


@dataclass(frozen=True, slots=True)
class ExtractionResult:
    draft: DialogueDraft
    parse_strategy: str
    raw_content: str
    stripped_fact_ids: tuple[str, ...]
    stripped_clue_ids: tuple[str, ...]


class FactExtractor:
    """Strictly extracts and validates LLM interrogation output."""

    def __init__(self, strip_unauthorized: bool = True) -> None:
        # Kept for backwards compatibility with existing callers.
        # Unauthorized citations are now always rejected.
        self.strip_unauthorized = strip_unauthorized

    def extract(
        self,
        raw_text: str,
        request: DialogueRequest,
        metrics: GenerationMetrics,
    ) -> ExtractionResult:

        if not isinstance(raw_text, str):
            raise ContractValidationError(
                "Model output must be a string.",
                code="SCHEMA_INVALID_TYPE",
            )

        cleaned_text = self._strip_reasoning_tags(raw_text)

        parsed, strategy = self._parse_json_payload(cleaned_text)

        if parsed is None:
            raise ContractValidationError(
                "Model output is not valid supported JSON.",
                details=(f"Parsing strategy attempted: {strategy}",),
                code="SCHEMA_PARSE_ERROR",
            )

        # Validate the complete output before constructing DialogueDraft.
        try:
            validated = DialogueOutputSchema.model_validate(parsed)
        except ValidationError as exc:
            raise ContractValidationError(
                "Model output failed strict schema validation.",
                details=tuple(
                    str(error["msg"])
                    for error in exc.errors()
                ),
                code="SCHEMA_VALIDATION_ERROR",
            ) from exc

        content = validated.content
        raw_facts = tuple(validated.cited_fact_ids)
        raw_clues = tuple(validated.cited_clue_ids)

        # Normalize IDs and remove duplicates without removing
        # unauthorized citations.
        fact_ids = tuple(dict.fromkeys(
            fact_id.lower() for fact_id in raw_facts
        ))
        clue_ids = tuple(dict.fromkeys(
            clue_id.lower() for clue_id in raw_clues
        ))

        draft = DialogueDraft(
            request_id=request.request_id,
            suspect_id=request.suspect_id,
            content=content,
            cited_fact_ids=fact_ids,
            cited_clue_ids=clue_ids,
            metrics=metrics,
        )

        return ExtractionResult(
            draft=draft,
            parse_strategy=strategy,
            raw_content=content,
            stripped_fact_ids=(),
            stripped_clue_ids=(),
        )

    @staticmethod
    def _strip_reasoning_tags(text: str) -> str:
        return THINK_TAG_PATTERN.sub("", text).strip()

    def _parse_json_payload(
        self,
        text: str,
    ) -> tuple[dict[str, Any] | None, str]:

        # Strategy 1: Exact JSON.
        try:
            parsed = json.loads(text.strip())
            if isinstance(parsed, dict):
                return parsed, "exact_json"
        except (ValueError, TypeError):
            pass

        # Strategy 2: Markdown-fenced JSON.
        match = MARKDOWN_JSON_PATTERN.search(text)

        if match:
            try:
                parsed = json.loads(match.group(1).strip())
                if isinstance(parsed, dict):
                    return parsed, "markdown_fence"
            except (ValueError, TypeError):
                pass

        # Strategy 3: JSON object enclosed in surrounding text.
        first_brace = text.find("{")
        last_brace = text.rfind("}")

        if (
            first_brace != -1
            and last_brace != -1
            and first_brace < last_brace
        ):
            snippet = text[first_brace:last_brace + 1]

            try:
                parsed = json.loads(snippet)

                if isinstance(parsed, dict):
                    return parsed, "enclosed_object"

            except (ValueError, TypeError):
                pass

        # No fallback_regex: unformatted prose must be rejected.
        return None, "unsupported_or_malformed_json"

    @staticmethod
    def _extract_id_sequence(value: Any) -> tuple[str, ...]:
        """Retained for backwards compatibility with older callers."""

        if isinstance(value, (list, tuple)):
            return tuple(
                item.strip()
                for item in value
                if isinstance(item, str) and item.strip()
            )

        if isinstance(value, str):
            return tuple(
                re.findall(
                    r"(?:fact|clue)_\d{3}",
                    value,
                    re.IGNORECASE,
                )
            )

        return ()
