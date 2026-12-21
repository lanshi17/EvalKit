"""RAG QA plugin components and entry-point registration."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

from evalkit.core import (
    ComponentRecord,
    ComponentRegistry,
    SchemaError,
    default_registry,
)
from evalkit.core import evaluator as evaluator_decorator
from evalkit.core import test as test_decorator
from evalkit.core.hashing import sha256_obj
from evalkit.core.runner import call_with_seed, current_seed_context

from .judges import JudgeConfig, LLMJudge, validate_judge_config
from .metrics import (
    _judge_option_key,
    make_answer_correctness_metric,
    make_citation_precision_metric,
    make_context_recall_metric,
    make_faithfulness_metric,
    make_latency_metric,
    make_token_usage_metric,
)
from .schema import (
    RAG_QA_MODES,
    RagQaInput,
    RagQaMode,
    output_for_storage,
    validate_rag_output,
)


def _sample_payload(sample: Any) -> Mapping[str, Any]:
    value = getattr(sample, "input", None)
    if value is None and isinstance(sample, Mapping):
        value = sample.get("input")
    if not isinstance(value, Mapping):
        raise SchemaError("rag_qa sample must provide an input mapping")
    return value


def _invoke_rag_target(target: Any, request: RagQaInput) -> Any:
    context = current_seed_context() or {}
    seed = context.get("seed")
    sample_seed = context.get("sample_seed")
    if hasattr(target, "run") and callable(getattr(target, "run")):
        return call_with_seed(
            target.run,
            request,
            seed=seed,
            sample_seed=sample_seed,
        )
    if hasattr(target, "query") and callable(getattr(target, "query")):
        return call_with_seed(
            target.query,
            request.question,
            seed=seed,
            sample_seed=sample_seed,
        )
    if callable(target):
        return call_with_seed(
            target,
            request,
            seed=seed,
            sample_seed=sample_seed,
        )
    raise SchemaError(
        "rag_qa target must expose .run(request), .query(question), or be callable"
    )


def execute_rag_sample(sample: Any, target: Any) -> dict[str, Any]:
    request = RagQaInput.model_validate(dict(_sample_payload(sample)))
    raw_output = _invoke_rag_target(target, request)
    output = validate_rag_output(raw_output, request.mode)
    return output_for_storage(output, request.mode)


def _default_evaluator_options(
    mode: RagQaMode,
    *,
    k: int,
    context_match: str,
    answer_match: str,
    judge: Any,
    judge_config: JudgeConfig | Mapping[str, Any] | None,
    metrics: Sequence[Any] | None,
) -> tuple[dict[str, Any], dict[str, Any]]:
    options: dict[str, Any] = {
        "mode": mode,
        "k": k,
        "context_match": context_match,
        "answer_match": answer_match,
        "judge": _judge_option_key(judge, judge_config),
        "metrics": (
            [
                (
                    metric.__evalkit_ref__.artifact_id,
                    metric.__evalkit_ref__.version,
                    metric.__evalkit_ref__.digest,
                )
                for metric in metrics
            ]
            if metrics is not None
            else None
        ),
    }
    defaults = {
        "mode": mode,
        "k": 3,
        "context_match": "auto",
        "answer_match": "normalized",
        "judge": None,
        "metrics": None,
    }
    return options, defaults


def make_rag_evaluator(
    mode: RagQaMode = "e2e",
    *,
    k: int = 3,
    context_match: str = "auto",
    answer_match: str = "normalized",
    judge: Any = None,
    judge_config: JudgeConfig | Mapping[str, Any] | None = None,
    metrics: Sequence[Any] | None = None,
    artifact_id: str | None = None,
    version: str = "1.0.0",
    registry: ComponentRegistry | None = None,
):
    if mode not in RAG_QA_MODES:
        raise SchemaError(f"Unsupported rag_qa mode: {mode!r}")
    if judge_config is not None:
        validate_judge_config(judge_config)
    if isinstance(judge, LLMJudge) and judge_config is not None:
        if judge.config != validate_judge_config(judge_config):
            raise SchemaError("judge_config does not match LLMJudge.config")
    if metrics is not None:
        metric_funcs = list(metrics)
    else:
        recall = make_context_recall_metric(
            k=k,
            match=context_match,
            version=version,
            registry=registry,
        )
        citation = make_citation_precision_metric(
            version=version,
            registry=registry,
        )
        latency = make_latency_metric(
            version=version,
            registry=registry,
        )
        token_usage = make_token_usage_metric(
            version=version,
            registry=registry,
        )
        if mode == "retrieval_only":
            metric_funcs = [recall, citation, latency, token_usage]
        else:
            answer = make_answer_correctness_metric(
                match=answer_match,
                judge=judge,
                judge_config=judge_config,
                version=version,
                registry=registry,
            )
            faith = make_faithfulness_metric(
                judge=judge,
                judge_config=judge_config,
                version=version,
                registry=registry,
            )
            metric_funcs = (
                [answer, faith, latency, token_usage]
                if mode == "generation_only"
                else [recall, answer, faith, citation, latency, token_usage]
            )
    if not metric_funcs:
        raise SchemaError("rag_qa evaluator requires at least one metric")
    options, defaults = _default_evaluator_options(
        mode,
        k=k,
        context_match=context_match,
        answer_match=answer_match,
        judge=judge,
        judge_config=judge_config,
        metrics=metrics,
    )
    base_id = artifact_id or f"rag_qa_{mode}_eval"
    component_id = base_id
    if artifact_id is None and options != defaults:
        digest = sha256_obj(options).split(":", 1)[1][:10]
        component_id = f"{base_id}.{digest}"

    def evaluator_impl(record):
        return [metric(record) for metric in metric_funcs]

    return evaluator_decorator(
        component_id,
        version=version,
        metrics=metric_funcs,
        registry=registry,
    )(evaluator_impl)


def make_rag_test_component(
    *,
    artifact_id: str = "rag_qa_test",
    version: str = "1.0.0",
    registry: ComponentRegistry | None = None,
):
    def test_impl(sample, target):
        return execute_rag_sample(sample, target)

    return test_decorator(artifact_id, version=version, registry=registry)(test_impl)


rag_qa_retrieval_eval = make_rag_evaluator(
    "retrieval_only",
    artifact_id="rag_qa_retrieval_eval",
)
rag_qa_generation_eval = make_rag_evaluator(
    "generation_only",
    artifact_id="rag_qa_generation_eval",
)
rag_qa_e2e_eval = make_rag_evaluator(
    "e2e",
    artifact_id="rag_qa_e2e_eval",
)
rag_qa_test = make_rag_test_component()


def register_components(
    registry: ComponentRegistry | None = None,
) -> list[ComponentRecord]:
    active = registry if registry is not None else default_registry
    recall = make_context_recall_metric(registry=active)
    answer = make_answer_correctness_metric(registry=active)
    faith = make_faithfulness_metric(registry=active)
    citation = make_citation_precision_metric(registry=active)
    latency = make_latency_metric(registry=active)
    token_usage = make_token_usage_metric(registry=active)
    retrieval_eval = make_rag_evaluator(
        "retrieval_only",
        artifact_id="rag_qa_retrieval_eval",
        registry=active,
    )
    generation_eval = make_rag_evaluator(
        "generation_only",
        artifact_id="rag_qa_generation_eval",
        registry=active,
    )
    e2e_eval = make_rag_evaluator(
        "e2e",
        artifact_id="rag_qa_e2e_eval",
        registry=active,
    )
    test_component = make_rag_test_component(registry=active)
    records: list[ComponentRecord] = []
    for component in (
        recall,
        answer,
        faith,
        citation,
        latency,
        token_usage,
        retrieval_eval,
        generation_eval,
        e2e_eval,
        test_component,
    ):
        ref = component.__evalkit_ref__
        records.append(
            active.resolve_ref(
                ref,
                kind=component.__evalkit_kind__,
                strict_lock=False,
            )
        )
    return records


__all__ = [
    "execute_rag_sample",
    "make_rag_evaluator",
    "make_rag_test_component",
    "rag_qa_e2e_eval",
    "rag_qa_generation_eval",
    "rag_qa_retrieval_eval",
    "rag_qa_test",
    "register_components",
]
