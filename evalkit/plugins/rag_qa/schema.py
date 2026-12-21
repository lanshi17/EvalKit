"""Domain schemas and mode-specific output validation for RAG QA."""

from __future__ import annotations

import math
from collections.abc import Mapping
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

RagQaMode = Literal["retrieval_only", "generation_only", "e2e"]
RAG_QA_MODES: tuple[RagQaMode, ...] = ("retrieval_only", "generation_only", "e2e")


class _StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class RagQaInput(_StrictModel):
    question: str = Field(min_length=1)
    mode: RagQaMode = "e2e"
    top_k: int | None = Field(default=None, ge=1)


class RagQaOutput(_StrictModel):
    answer: str
    contexts: list[str] | None = None
    citations: list[str] | None = None
    usage: dict[str, float] | None = None

    @field_validator("usage", mode="before")
    @classmethod
    def _valid_usage(cls, value: Any) -> dict[str, float] | None:
        if value is None:
            return None
        if not isinstance(value, Mapping):
            raise ValueError("usage must be a mapping of names to non-negative numbers")
        normalized: dict[str, float] = {}
        for key, amount in value.items():
            if not isinstance(key, str) or not key:
                raise ValueError("usage keys must be non-empty strings")
            if isinstance(amount, bool) or not isinstance(amount, (int, float)):
                raise ValueError(f"usage value for {key!r} must be numeric")
            number = float(amount)
            if not math.isfinite(number) or number < 0:
                raise ValueError(f"usage value for {key!r} must be finite and non-negative")
            normalized[key] = number
        return normalized

    def validate_for_mode(self, mode: RagQaMode) -> RagQaOutput:
        if mode not in RAG_QA_MODES:
            raise ValueError(f"Unsupported rag_qa mode: {mode!r}")
        if mode in ("retrieval_only", "e2e"):
            if self.contexts is None:
                raise ValueError(
                    f"rag_qa mode {mode!r} requires 'contexts: list[str]' in the output"
                )
            if self.citations is None:
                raise ValueError(
                    f"rag_qa mode {mode!r} requires 'citations: list[str]' in the output"
                )
        return self


def validate_rag_output(
    raw: RagQaOutput | Mapping[str, Any] | Any,
    mode: RagQaMode = "e2e",
) -> RagQaOutput:
    if isinstance(raw, RagQaOutput):
        output = raw
    elif isinstance(raw, Mapping):
        output = RagQaOutput.model_validate(raw)
    else:
        answer = getattr(raw, "answer", None)
        if not isinstance(answer, str):
            raise TypeError("rag_qa target output must expose answer as a string")
        payload: dict[str, Any] = {"answer": answer}
        for field_name in ("contexts", "citations"):
            if hasattr(raw, field_name):
                payload[field_name] = getattr(raw, field_name)
        if hasattr(raw, "usage"):
            payload["usage"] = getattr(raw, "usage")
        output = RagQaOutput.model_validate(payload)
    return output.validate_for_mode(mode)


def output_for_storage(output: RagQaOutput, mode: RagQaMode) -> dict[str, Any]:
    validated = output.validate_for_mode(mode)
    payload: dict[str, Any] = {"answer": validated.answer}
    if mode in ("retrieval_only", "e2e"):
        payload["contexts"] = list(validated.contexts or [])
        payload["citations"] = list(validated.citations or [])
    if validated.usage is not None:
        payload["usage"] = dict(validated.usage)
    return payload


__all__ = [
    "RAG_QA_MODES",
    "RagQaInput",
    "RagQaMode",
    "RagQaOutput",
    "output_for_storage",
    "validate_rag_output",
]
