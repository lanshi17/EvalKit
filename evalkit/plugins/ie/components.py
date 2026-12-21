"""IE plugin components and entry-point registration."""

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

from .metrics import (
    AverageMode,
    make_entity_f1_metric,
    make_field_f1_metric,
    make_relation_f1_metric,
    make_schema_validity_metric,
    make_structured_exact_match_metric,
)
from .normalization import (
    EntityAliasMap,
    IENormalizer,
    resolve_alias_mapping,
)
from .schema import IEInput, validate_ie_output


def _sample_payload(sample: Any) -> Mapping[str, Any]:
    value = getattr(sample, "input", None)
    if value is None and isinstance(sample, Mapping):
        value = sample.get("input")
    if not isinstance(value, Mapping):
        raise SchemaError("ie sample must provide an input mapping")
    return value


def _invoke_ie_target(target: Any, request: IEInput) -> Any:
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
    if hasattr(target, "extract") and callable(getattr(target, "extract")):
        return call_with_seed(
            target.extract,
            request,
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
    raise SchemaError("ie target must expose .run(request), .extract(request), or be callable")


def execute_ie_sample(sample: Any, target: Any) -> dict[str, Any]:
    request = IEInput.model_validate(dict(_sample_payload(sample)))
    raw_output = _invoke_ie_target(target, request)
    output = validate_ie_output(raw_output, request.task)
    return output.model_dump(mode="json")


def _alias_component_options(
    aliases: Mapping[str, str] | EntityAliasMap | None,
    alias_ref: Any,
) -> dict[str, Any]:
    mapping, active_ref = resolve_alias_mapping(aliases, alias_ref=alias_ref)
    return {
        "aliases": mapping,
        "alias_ref": active_ref.model_dump(mode="json") if active_ref is not None else None,
    }


def make_ie_evaluator(
    *,
    average: AverageMode = "micro",
    aliases: Mapping[str, str] | EntityAliasMap | None = None,
    alias_ref: Any = None,
    abs_tol: float = 0.0,
    rel_tol: float = 0.0,
    metrics: Sequence[Any] | None = None,
    artifact_id: str | None = None,
    version: str = "1.0.0",
    registry: ComponentRegistry | None = None,
):
    IENormalizer(aliases=aliases, alias_ref=alias_ref, abs_tol=abs_tol, rel_tol=rel_tol)
    if metrics is not None:
        metric_funcs = list(metrics)
    else:
        entity = make_entity_f1_metric(
            average=average,
            aliases=aliases,
            alias_ref=alias_ref,
            abs_tol=abs_tol,
            rel_tol=rel_tol,
            version=version,
            registry=registry,
        )
        relation = make_relation_f1_metric(
            average=average,
            aliases=aliases,
            alias_ref=alias_ref,
            abs_tol=abs_tol,
            rel_tol=rel_tol,
            version=version,
            registry=registry,
        )
        field = make_field_f1_metric(
            aliases=aliases,
            alias_ref=alias_ref,
            abs_tol=abs_tol,
            rel_tol=rel_tol,
            version=version,
            registry=registry,
        )
        exact = make_structured_exact_match_metric(
            aliases=aliases,
            alias_ref=alias_ref,
            abs_tol=abs_tol,
            rel_tol=rel_tol,
            version=version,
            registry=registry,
        )
        schema = make_schema_validity_metric(
            version=version,
            registry=registry,
        )
        metric_funcs = [entity, relation, field, exact, schema]
        if average == "micro":
            metric_funcs.append(
                make_entity_f1_metric(
                    average="macro",
                    aliases=aliases,
                    alias_ref=alias_ref,
                    abs_tol=abs_tol,
                    rel_tol=rel_tol,
                    version=version,
                    registry=registry,
                )
            )
    if not metric_funcs:
        raise SchemaError("ie evaluator requires at least one metric")
    options = {
        "average": average,
        "abs_tol": abs_tol,
        "rel_tol": rel_tol,
        "aliases": _alias_component_options(aliases, alias_ref),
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
        "average": average,
        "abs_tol": 0.0,
        "rel_tol": 0.0,
        "aliases": {"aliases": {}, "alias_ref": None},
        "metrics": None,
    }
    base_id = artifact_id or "ie_eval"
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


def make_ie_test_component(
    *,
    artifact_id: str = "ie_test",
    version: str = "1.0.0",
    registry: ComponentRegistry | None = None,
):
    def test_impl(sample, target):
        return execute_ie_sample(sample, target)

    return test_decorator(artifact_id, version=version, registry=registry)(test_impl)


ie_eval = make_ie_evaluator(artifact_id="ie_eval")
ie_test = make_ie_test_component()


def register_components(
    registry: ComponentRegistry | None = None,
) -> list[ComponentRecord]:
    active = registry if registry is not None else default_registry
    entity = make_entity_f1_metric(registry=active)
    entity_macro = make_entity_f1_metric(average="macro", registry=active)
    relation = make_relation_f1_metric(registry=active)
    field = make_field_f1_metric(registry=active)
    exact = make_structured_exact_match_metric(registry=active)
    schema = make_schema_validity_metric(registry=active)
    evaluator_component = make_ie_evaluator(
        artifact_id="ie_eval",
        registry=active,
    )
    test_component = make_ie_test_component(registry=active)
    records: list[ComponentRecord] = []
    for component in (
        entity,
        entity_macro,
        relation,
        field,
        exact,
        schema,
        evaluator_component,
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
    "execute_ie_sample",
    "ie_eval",
    "ie_test",
    "make_ie_evaluator",
    "make_ie_test_component",
    "register_components",
]
