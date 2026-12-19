"""Judge protocol, LLM judge configuration, and deterministic offline fallback."""

from __future__ import annotations

import math
import unicodedata
from collections.abc import Callable, Mapping
from typing import Any, Protocol, runtime_checkable

from pydantic import BaseModel, ConfigDict, Field, field_validator


class _StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class JudgeConfig(_StrictModel):
    model_revision: str = Field(min_length=1)
    prompt_digest: str = Field(min_length=1)
    temperature: float

    @field_validator("temperature")
    @classmethod
    def _finite_temperature(cls, value: float) -> float:
        if not math.isfinite(value):
            raise ValueError("temperature must be finite")
        return float(value)


class JudgeRequest(_StrictModel):
    task: str
    question: str
    candidate: str
    reference: str | None = None
    contexts: list[str] = Field(default_factory=list)
    citations: list[str] = Field(default_factory=list)
    mode: str | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)


class JudgeVerdict(_StrictModel):
    score: float = Field(ge=0.0, le=1.0)
    details: dict[str, Any] = Field(default_factory=dict)
    reasoning: str | None = None


@runtime_checkable
class Judge(Protocol):
    def judge(self, request: JudgeRequest) -> JudgeVerdict | float | Mapping[str, Any]:
        """Return a [0, 1] score or a verdict mapping carrying `score`."""


def normalize_text(value: str) -> str:
    normalized = unicodedata.normalize("NFKC", str(value)).casefold()
    cleaned = "".join(
        ch
        for ch in normalized
        if not unicodedata.category(ch).startswith("P") and ch != "_"
    )
    return " ".join(cleaned.split())


def tokenize(value: str) -> list[str]:
    return [token for token in normalize_text(value).split() if token]


def _coerce_verdict(raw: JudgeVerdict | float | int | Mapping[str, Any]) -> JudgeVerdict:
    if isinstance(raw, JudgeVerdict):
        return raw
    if isinstance(raw, bool):
        raise TypeError("Judge score must be numeric, not bool")
    if isinstance(raw, (int, float)):
        return JudgeVerdict(score=float(raw))
    if isinstance(raw, Mapping):
        if "score" not in raw:
            raise ValueError("Judge mapping must contain a 'score' field")
        details = dict(raw.get("details") or {})
        for key, value in raw.items():
            if key not in ("score", "details", "reasoning", "rationale"):
                details.setdefault(key, value)
        reasoning = raw.get("reasoning", raw.get("rationale"))
        return JudgeVerdict(
            score=float(raw["score"]),
            details=details,
            reasoning=str(reasoning) if reasoning is not None else None,
        )
    raise TypeError(f"Unsupported Judge result type: {type(raw).__name__}")


def invoke_judge(
    judge: Judge | Callable[[JudgeRequest], Any],
    request: JudgeRequest,
) -> JudgeVerdict:
    if hasattr(judge, "judge") and callable(getattr(judge, "judge")):
        raw = judge.judge(request)
    elif callable(judge):
        raw = judge(request)
    else:
        raise TypeError("judge must expose .judge(request) or be callable")
    return _coerce_verdict(raw)


def validate_judge_config(
    config: JudgeConfig | Mapping[str, Any] | None,
) -> JudgeConfig:
    if config is None:
        raise ValueError(
            "LLM Judge requires judge_config with model_revision, prompt_digest, and temperature"
        )
    if isinstance(config, JudgeConfig):
        return config
    if isinstance(config, Mapping):
        return JudgeConfig.model_validate(dict(config))
    raise TypeError("judge_config must be a mapping or JudgeConfig")


def judge_config_payload(config: JudgeConfig | Mapping[str, Any] | None) -> dict[str, Any]:
    validated = validate_judge_config(config)
    return validated.model_dump(mode="json")


class LLMJudge:
    """Injectable judge wrapper; the transport/scorer is supplied by the caller."""

    def __init__(
        self,
        scorer: Callable[[JudgeRequest, JudgeConfig], Any],
        config: JudgeConfig | Mapping[str, Any],
    ) -> None:
        if not callable(scorer):
            raise TypeError("LLMJudge scorer must be callable")
        self._scorer = scorer
        self.config = validate_judge_config(config)

    @property
    def config_payload(self) -> dict[str, Any]:
        return self.config.model_dump(mode="json")

    def judge(self, request: JudgeRequest) -> JudgeVerdict | float | Mapping[str, Any]:
        return self._scorer(request, self.config)


class DefaultRuleJudge:
    """Offline deterministic fallback implementing the Judge protocol."""

    def judge(self, request: JudgeRequest) -> JudgeVerdict:
        task = request.task.casefold()
        if "faith" in task:
            return JudgeVerdict(**rule_faithfulness(request))
        if "cite" in task or "citation" in task:
            return JudgeVerdict(**rule_citation_precision(request))
        reference = request.reference or ""
        exact = request.candidate == reference
        normalized = normalize_text(request.candidate) == normalize_text(reference)
        score = 1.0 if normalized else 0.0
        return JudgeVerdict(
            score=score,
            details={
                "mode": "offline_rule",
                "exact_match": exact,
                "normalized_match": normalized,
            },
        )


def rule_faithfulness(request: JudgeRequest) -> dict[str, Any]:
    answer_tokens = tokenize(request.candidate)
    if not answer_tokens:
        return {"score": 0.0, "details": {"mode": "offline_rule", "matched_tokens": 0, "total_tokens": 0}}
    source_text = " ".join(request.contexts)
    if not source_text.strip():
        source_text = request.reference or ""
    if not source_text.strip():
        return {
            "score": 0.0,
            "details": {
                "mode": "offline_rule",
                "matched_tokens": 0,
                "total_tokens": len(answer_tokens),
                "reason": "no_source_text",
            },
        }
    source_tokens = set(tokenize(source_text))
    matched = [token for token in answer_tokens if token in source_tokens]
    return {
        "score": len(matched) / len(answer_tokens),
        "details": {
            "mode": "offline_rule",
            "matched_tokens": len(matched),
            "total_tokens": len(answer_tokens),
        },
    }


def rule_citation_precision(request: JudgeRequest) -> dict[str, Any]:
    predicted = [normalize_text(item) for item in request.citations]
    allowed_raw = list(request.contexts)
    allowed = {normalize_text(item) for item in allowed_raw if normalize_text(item)}
    if not predicted:
        score = 1.0 if not allowed else 0.0
        return {"score": score, "details": {"mode": "offline_rule", "matched": 0, "predicted": 0}}
    matched = sum(1 for item in predicted if item in allowed)
    return {
        "score": matched / len(predicted),
        "details": {"mode": "offline_rule", "matched": matched, "predicted": len(predicted)},
    }


__all__ = [
    "DefaultRuleJudge",
    "Judge",
    "JudgeConfig",
    "JudgeRequest",
    "JudgeVerdict",
    "LLMJudge",
    "invoke_judge",
    "judge_config_payload",
    "normalize_text",
    "rule_citation_precision",
    "rule_faithfulness",
    "tokenize",
    "validate_judge_config",
]
