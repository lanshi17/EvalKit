"""RAG QA domain metrics with configurable rules and injectable judges."""

from __future__ import annotations

import math
from collections.abc import Mapping
from typing import Any, Literal

from evalkit.core import SchemaError
from evalkit.core import metric as metric_decorator
from evalkit.core.hashing import sha256_obj

from .judges import (
    JudgeConfig,
    JudgeRequest,
    LLMJudge,
    invoke_judge,
    normalize_text,
    rule_faithfulness,
    validate_judge_config,
)

ContextMatchMode = Literal["auto", "id", "text"]
AnswerMatchMode = Literal["exact", "normalized"]

_ID_FIELDS = ("id", "doc_id", "chunk_id", "source_id")
_TEXT_FIELDS = ("text", "content", "passage", "document")


def _prediction(record: Any) -> Mapping[str, Any]:
    value = getattr(record, "prediction", None)
    if value is None and isinstance(record, Mapping):
        value = record.get("prediction")
    return value if isinstance(value, Mapping) else {}


def _reference(record: Any) -> Mapping[str, Any]:
    value = getattr(record, "reference", None)
    if value is None and isinstance(record, Mapping):
        value = record.get("reference")
    return value if isinstance(value, Mapping) else {}


def _input(record: Any) -> Mapping[str, Any]:
    value = getattr(record, "input", None)
    if value is None and isinstance(record, Mapping):
        value = record.get("input")
    return value if isinstance(value, Mapping) else {}


def _latency_ms(record: Any) -> Any:
    if hasattr(record, "latency_ms"):
        return getattr(record, "latency_ms")
    if isinstance(record, Mapping):
        return record.get("latency_ms")
    return None


def _usage(record: Any) -> Any:
    if hasattr(record, "usage"):
        return getattr(record, "usage")
    if isinstance(record, Mapping):
        return record.get("usage")
    return None


def _string_list(value: Any) -> list[str]:
    if value is None:
        return []
    if isinstance(value, (list, tuple)):
        result: list[str] = []
        for item in value:
            if isinstance(item, str):
                result.append(item)
            elif isinstance(item, Mapping):
                for key in ("id", "doc_id", "chunk_id", "text", "content"):
                    candidate = item.get(key)
                    if isinstance(candidate, str):
                        result.append(candidate)
                        break
            elif item is not None:
                result.append(str(item))
        return result
    if isinstance(value, str):
        return [value]
    return [str(value)]


def _candidate_texts(item: Any, mode: ContextMatchMode) -> list[str]:
    normalized: list[str] = []
    if isinstance(item, Mapping):
        fields: tuple[str, ...]
        if mode == "id":
            fields = _ID_FIELDS
        elif mode == "text":
            fields = _TEXT_FIELDS
        else:
            fields = _ID_FIELDS + _TEXT_FIELDS
        for field_name in fields:
            value = item.get(field_name)
            if isinstance(value, str):
                text = normalize_text(value)
                if text:
                    normalized.append(text)
    elif item is not None:
        text = normalize_text(str(item))
        if text:
            normalized.append(text)
    return normalized


def _judge_option_key(
    judge: Any,
    judge_config: JudgeConfig | Mapping[str, Any] | None,
) -> dict[str, Any] | None:
    if judge is None:
        return None
    config_payload: dict[str, Any] | None = None
    if judge_config is not None:
        config_payload = validate_judge_config(judge_config).model_dump(mode="json")
    elif isinstance(judge, LLMJudge):
        config_payload = judge.config.model_dump(mode="json")
    if config_payload is None:
        judge_type = type(judge)
        config_payload = {"judge_type": f"{judge_type.__module__}.{judge_type.__qualname__}"}
    return {
        "judge_type": f"{type(judge).__module__}.{type(judge).__qualname__}",
        "judge_config": config_payload,
    }


def _configured_id(base: str, options: Mapping[str, Any], defaults: Mapping[str, Any]) -> str:
    if dict(options) == dict(defaults):
        return base
    digest = sha256_obj(dict(options)).split(":", 1)[1]
    return f"{base}.{digest[:10]}"


def compute_context_recall(
    record: Any,
    *,
    k: int = 3,
    match: ContextMatchMode = "auto",
) -> dict[str, Any]:
    if isinstance(k, bool) or not isinstance(k, int) or k < 1:
        raise SchemaError("k must be a positive integer")
    if match not in ("auto", "id", "text"):
        raise SchemaError(f"Unsupported context match mode: {match!r}")
    prediction = _prediction(record)
    reference = _reference(record)
    predicted_items = list(prediction.get("contexts") or [])[:k]
    gold_items = list(reference.get("contexts") or [])
    if not gold_items:
        return {
            "score": 1.0,
            "details": {
                "k": k,
                "match": match,
                "matched": 0,
                "total": 0,
                "predicted_considered": len(predicted_items),
            },
        }
    predicted_candidates = [
        set(_candidate_texts(item, match)) for item in predicted_items
    ]
    used: set[int] = set()
    matched = 0
    for gold_item in gold_items:
        gold_candidates = set(_candidate_texts(gold_item, match))
        if not gold_candidates:
            continue
        for index, candidates in enumerate(predicted_candidates):
            if index in used:
                continue
            if gold_candidates & candidates:
                used.add(index)
                matched += 1
                break
    return {
        "score": matched / len(gold_items),
        "details": {
            "k": k,
            "match": match,
            "matched": matched,
            "total": len(gold_items),
            "predicted_considered": len(predicted_items),
        },
    }


def compute_answer_correctness(
    record: Any,
    *,
    match: AnswerMatchMode = "normalized",
    judge: Any = None,
    judge_config: JudgeConfig | Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    if match not in ("exact", "normalized"):
        raise SchemaError(f"Unsupported answer match mode: {match!r}")
    prediction = _prediction(record)
    reference = _reference(record)
    gold_answer = reference.get("answer")
    if not isinstance(gold_answer, str):
        return {
            "status": "skipped",
            "score": None,
            "details": {"reason": "missing_reference_answer"},
        }
    predicted_answer = prediction.get("answer")
    if not isinstance(predicted_answer, str):
        return {
            "score": 0.0,
            "details": {
                "mode": "rule",
                "match": match,
                "reason": "missing_prediction_answer",
            },
        }
    if judge is not None:
        config = None
        if judge_config is not None:
            config = validate_judge_config(judge_config)
        request = JudgeRequest(
            task="answer_correctness",
            question=str(_input(record).get("question") or ""),
            candidate=predicted_answer,
            reference=gold_answer,
            contexts=_string_list(
                prediction.get("contexts", reference.get("contexts"))
            ),
            citations=_string_list(
                prediction.get("citations", reference.get("citations"))
            ),
            mode=str(_input(record).get("mode") or "e2e"),
        )
        verdict = invoke_judge(judge, request)
        details: dict[str, Any] = {
            "mode": "judge",
            "judge_type": type(judge).__name__,
            "verdict_details": verdict.details,
        }
        if verdict.reasoning is not None:
            details["reasoning"] = verdict.reasoning
        if config is not None:
            details["judge_config"] = config.model_dump(mode="json")
        return {"score": verdict.score, "details": details}
    exact = predicted_answer == gold_answer
    normalized = normalize_text(predicted_answer) == normalize_text(gold_answer)
    score = 1.0 if exact else 0.0
    if match == "normalized":
        score = 1.0 if normalized else 0.0
    return {
        "score": score,
        "details": {
            "mode": "rule",
            "match": match,
            "exact_match": exact,
            "normalized_match": normalized,
        },
    }


def compute_faithfulness(
    record: Any,
    *,
    judge: Any = None,
    judge_config: JudgeConfig | Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    prediction = _prediction(record)
    reference = _reference(record)
    answer = prediction.get("answer")
    if not isinstance(answer, str):
        return {
            "status": "skipped",
            "score": None,
            "details": {"reason": "missing_prediction_answer"},
        }
    contexts = _string_list(prediction.get("contexts"))
    if not contexts:
        contexts = _string_list(reference.get("contexts"))
    gold_answer = reference.get("answer")
    reference_text = gold_answer if isinstance(gold_answer, str) else None
    if judge is not None:
        config = validate_judge_config(judge_config) if judge_config is not None else None
        request = JudgeRequest(
            task="faithfulness",
            question=str(_input(record).get("question") or ""),
            candidate=answer,
            reference=reference_text,
            contexts=contexts,
            citations=_string_list(
                prediction.get("citations", reference.get("citations"))
            ),
            mode=str(_input(record).get("mode") or "e2e"),
        )
        verdict = invoke_judge(judge, request)
        details: dict[str, Any] = {
            "mode": "judge",
            "judge_type": type(judge).__name__,
            "verdict_details": verdict.details,
        }
        if verdict.reasoning is not None:
            details["reasoning"] = verdict.reasoning
        if config is not None:
            details["judge_config"] = config.model_dump(mode="json")
        return {"score": verdict.score, "details": details}
    judge_request = JudgeRequest(
        task="faithfulness",
        question=str(_input(record).get("question") or ""),
        candidate=answer,
        reference=reference_text,
        contexts=contexts,
    )
    fallback = rule_faithfulness(judge_request)
    return {
        "score": fallback["score"],
        "details": {
            "mode": "offline_rule_fallback",
            **fallback["details"],
        },
    }


def compute_citation_precision(record: Any) -> dict[str, Any]:
    prediction = _prediction(record)
    reference = _reference(record)
    predicted = _string_list(prediction.get("citations"))
    raw_reference_citations = reference.get("citations")
    if raw_reference_citations is not None:
        allowed_items = raw_reference_citations
    else:
        allowed_items = reference.get("contexts") or []
    allowed = {
        text
        for item in _string_list(allowed_items)
        for text in [normalize_text(item)]
        if text
    }
    if not predicted:
        score = 1.0 if not allowed else 0.0
        return {
            "score": score,
            "details": {
                "matched": 0,
                "predicted": 0,
                "allowed": len(allowed),
                "reason": "no_predicted_citations",
            },
        }
    matched = sum(1 for item in predicted if normalize_text(item) in allowed)
    return {
        "score": matched / len(predicted),
        "details": {
            "matched": matched,
            "predicted": len(predicted),
            "allowed": len(allowed),
        },
    }


def compute_latency_ms(record: Any) -> dict[str, Any]:
    raw = _latency_ms(record)
    if raw is None:
        return {
            "status": "skipped",
            "score": None,
            "details": {"reason": "missing_latency"},
        }
    if isinstance(raw, bool) or not isinstance(raw, (int, float)):
        return {
            "status": "skipped",
            "score": None,
            "details": {"reason": "invalid_latency"},
        }
    value = float(raw)
    if not math.isfinite(value) or value < 0:
        return {
            "status": "skipped",
            "score": None,
            "details": {"reason": "invalid_latency"},
        }
    return {
        "score": value,
        "details": {"unit": "ms", "latency_ms": value},
    }


def compute_token_usage(record: Any) -> dict[str, Any]:
    raw = _usage(record)
    if not isinstance(raw, Mapping) or not raw:
        return {
            "status": "skipped",
            "score": None,
            "details": {"reason": "missing_usage"},
        }
    normalized: dict[str, float] = {}
    for key, amount in raw.items():
        if not isinstance(key, str) or not key:
            return {
                "status": "skipped",
                "score": None,
                "details": {"reason": "invalid_usage"},
            }
        if isinstance(amount, bool) or not isinstance(amount, (int, float)):
            return {
                "status": "skipped",
                "score": None,
                "details": {"reason": "invalid_usage"},
            }
        value = float(amount)
        if not math.isfinite(value) or value < 0:
            return {
                "status": "skipped",
                "score": None,
                "details": {"reason": "invalid_usage"},
            }
        normalized[key] = value
    if "total_tokens" in normalized:
        total = normalized["total_tokens"]
    else:
        total = math.fsum(normalized.values())
    return {
        "score": total,
        "details": {"unit": "tokens", "total_tokens": total, "usage": normalized},
    }


def make_context_recall_metric(
    *,
    k: int = 3,
    match: ContextMatchMode = "auto",
    artifact_id: str | None = None,
    version: str = "1.0.0",
    registry: Any = None,
):
    options = {"k": k, "match": match}
    defaults = {"k": 3, "match": "auto"}
    component_id = artifact_id or _configured_id("context_recall_at_k", options, defaults)

    def metric_impl(record):
        return compute_context_recall(record, k=k, match=match)

    return metric_decorator(component_id, version=version, registry=registry)(metric_impl)


def make_answer_correctness_metric(
    *,
    match: AnswerMatchMode = "normalized",
    judge: Any = None,
    judge_config: JudgeConfig | Mapping[str, Any] | None = None,
    artifact_id: str | None = None,
    version: str = "1.0.0",
    registry: Any = None,
):
    options = {
        "match": match,
        "judge": _judge_option_key(judge, judge_config),
    }
    defaults = {"match": "normalized", "judge": None}
    component_id = artifact_id or _configured_id("answer_correctness", options, defaults)

    def metric_impl(record):
        return compute_answer_correctness(
            record,
            match=match,
            judge=judge,
            judge_config=judge_config,
        )

    return metric_decorator(component_id, version=version, registry=registry)(metric_impl)


def make_faithfulness_metric(
    *,
    judge: Any = None,
    judge_config: JudgeConfig | Mapping[str, Any] | None = None,
    artifact_id: str | None = None,
    version: str = "1.0.0",
    registry: Any = None,
):
    options = {"judge": _judge_option_key(judge, judge_config)}
    defaults = {"judge": None}
    component_id = artifact_id or _configured_id("faithfulness", options, defaults)

    def metric_impl(record):
        return compute_faithfulness(
            record,
            judge=judge,
            judge_config=judge_config,
        )

    return metric_decorator(component_id, version=version, registry=registry)(metric_impl)


def make_citation_precision_metric(
    *,
    artifact_id: str | None = None,
    version: str = "1.0.0",
    registry: Any = None,
):
    component_id = artifact_id or "citation_precision"

    def metric_impl(record):
        return compute_citation_precision(record)

    return metric_decorator(component_id, version=version, registry=registry)(metric_impl)


def make_latency_metric(
    *,
    artifact_id: str | None = None,
    version: str = "1.0.0",
    registry: Any = None,
):
    component_id = artifact_id or "latency_ms"

    def metric_impl(record):
        return compute_latency_ms(record)

    return metric_decorator(
        component_id,
        version=version,
        direction="minimize",
        value_range=(0.0, 1e12),
        registry=registry,
    )(metric_impl)


def make_token_usage_metric(
    *,
    artifact_id: str | None = None,
    version: str = "1.0.0",
    registry: Any = None,
):
    component_id = artifact_id or "token_usage"

    def metric_impl(record):
        return compute_token_usage(record)

    return metric_decorator(
        component_id,
        version=version,
        direction="minimize",
        value_range=(0.0, 1e12),
        registry=registry,
    )(metric_impl)


context_recall_at_k = make_context_recall_metric()
answer_correctness = make_answer_correctness_metric()
faithfulness = make_faithfulness_metric()
citation_precision = make_citation_precision_metric()
latency_ms = make_latency_metric()
token_usage = make_token_usage_metric()


__all__ = [
    "AnswerMatchMode",
    "ContextMatchMode",
    "answer_correctness",
    "citation_precision",
    "compute_answer_correctness",
    "compute_citation_precision",
    "compute_context_recall",
    "compute_faithfulness",
    "compute_latency_ms",
    "compute_token_usage",
    "context_recall_at_k",
    "faithfulness",
    "latency_ms",
    "make_answer_correctness_metric",
    "make_citation_precision_metric",
    "make_context_recall_metric",
    "make_faithfulness_metric",
    "make_latency_metric",
    "make_token_usage_metric",
    "token_usage",
]
