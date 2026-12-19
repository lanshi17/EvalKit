"""Information extraction metrics over semantically normalized JSON."""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from typing import Any, Literal

from pydantic import ValidationError

from evalkit.core import SchemaError
from evalkit.core import metric as metric_decorator
from evalkit.core.hashing import sha256_obj

from .normalization import (
    EntityAliasMap,
    IENormalizer,
    compare_json,
    resolve_alias_mapping,
)
from .schema import IEOutput

AverageMode = Literal["micro", "macro"]
_ENTITY_LABEL_FIELDS = ("type", "label", "entity_type")
_RELATION_LABEL_FIELDS = ("type", "relation", "predicate")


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


def _entries(value: Any) -> list[Any]:
    if isinstance(value, (list, tuple)):
        return list(value)
    return []


def _f1(tp: int, predicted_count: int, gold_count: int) -> tuple[float, float, float]:
    if predicted_count == 0 and gold_count == 0:
        return 1.0, 1.0, 1.0
    precision = tp / predicted_count if predicted_count else 0.0
    recall = tp / gold_count if gold_count else 0.0
    f1 = 2.0 * precision * recall / (precision + recall) if precision + recall else 0.0
    return precision, recall, f1


def _max_matching(
    left: Sequence[Any],
    right: Sequence[Any],
    matches: Callable[[Any, Any], bool],
) -> int:
    if not left or not right:
        return 0
    adjacency = [
        [index for index, right_item in enumerate(right) if matches(item, right_item)]
        for item in left
    ]
    match_right = [-1] * len(right)

    def augment(left_index: int, seen: set[int]) -> bool:
        for right_index in adjacency[left_index]:
            if right_index in seen:
                continue
            seen.add(right_index)
            if match_right[right_index] == -1 or augment(match_right[right_index], seen):
                match_right[right_index] = left_index
                return True
        return False

    matched = 0
    for left_index in range(len(left)):
        if augment(left_index, set()):
            matched += 1
    return matched


def _label(
    item: Any,
    fields: Sequence[str],
    normalizer: IENormalizer,
) -> str:
    normalized = normalizer.normalize(item)
    if not isinstance(normalized, Mapping):
        return ""
    for field_name in fields:
        value = normalized.get(field_name)
        if value is not None:
            return str(value)
    return ""


def _matching_summary(
    gold: Sequence[Any],
    predicted: Sequence[Any],
    normalizer: IENormalizer,
) -> dict[str, Any]:
    tp = _max_matching(
        gold,
        predicted,
        lambda left, right: normalizer.compare(left, right).equal,
    )
    precision, recall, f1 = _f1(tp, len(predicted), len(gold))
    return {
        "tp": tp,
        "fp": len(predicted) - tp,
        "fn": len(gold) - tp,
        "precision": precision,
        "recall": recall,
        "f1": f1,
    }


def compute_entity_f1(
    reference_entities: Sequence[Any],
    predicted_entities: Sequence[Any],
    *,
    average: AverageMode = "micro",
    aliases: Mapping[str, str] | EntityAliasMap | None = None,
    alias_ref: Any = None,
    abs_tol: float = 0.0,
    rel_tol: float = 0.0,
) -> dict[str, Any]:
    if average not in ("micro", "macro"):
        raise SchemaError(f"Unsupported entity_f1 average mode: {average!r}")
    normalizer = IENormalizer(
        aliases=aliases,
        alias_ref=alias_ref,
        abs_tol=abs_tol,
        rel_tol=rel_tol,
    )
    gold = _entries(reference_entities)
    predicted = _entries(predicted_entities)
    if average == "micro":
        summary = _matching_summary(gold, predicted, normalizer)
        return {
            "score": summary["f1"],
            "details": {
                "average": "micro",
                **summary,
            },
        }
    labels = sorted(
        {_label(item, _ENTITY_LABEL_FIELDS, normalizer) for item in gold}
        | {_label(item, _ENTITY_LABEL_FIELDS, normalizer) for item in predicted}
    )
    per_type: dict[str, dict[str, Any]] = {}
    f1_values: list[float] = []
    precision_values: list[float] = []
    recall_values: list[float] = []
    total_tp = 0
    for label in labels:
        gold_group = [
            item
            for item in gold
            if _label(item, _ENTITY_LABEL_FIELDS, normalizer) == label
        ]
        predicted_group = [
            item
            for item in predicted
            if _label(item, _ENTITY_LABEL_FIELDS, normalizer) == label
        ]
        summary = _matching_summary(gold_group, predicted_group, normalizer)
        per_type[label] = summary
        total_tp += summary["tp"]
        f1_values.append(summary["f1"])
        precision_values.append(summary["precision"])
        recall_values.append(summary["recall"])
    if f1_values:
        macro_f1 = sum(f1_values) / len(f1_values)
        macro_precision = sum(precision_values) / len(precision_values)
        macro_recall = sum(recall_values) / len(recall_values)
    else:
        macro_f1 = macro_precision = macro_recall = 1.0
    return {
        "score": macro_f1,
        "details": {
            "average": "macro",
            "precision": macro_precision,
            "recall": macro_recall,
            "f1": macro_f1,
            "tp": total_tp,
            "fp": len(predicted) - total_tp,
            "fn": len(gold) - total_tp,
            "per_type": per_type,
        },
    }


def compute_relation_f1(
    reference_relations: Sequence[Any],
    predicted_relations: Sequence[Any],
    *,
    average: AverageMode = "micro",
    aliases: Mapping[str, str] | EntityAliasMap | None = None,
    alias_ref: Any = None,
    abs_tol: float = 0.0,
    rel_tol: float = 0.0,
) -> dict[str, Any]:
    if average not in ("micro", "macro"):
        raise SchemaError(f"Unsupported relation_f1 average mode: {average!r}")
    normalizer = IENormalizer(
        aliases=aliases,
        alias_ref=alias_ref,
        abs_tol=abs_tol,
        rel_tol=rel_tol,
    )
    gold = _entries(reference_relations)
    predicted = _entries(predicted_relations)
    if average == "micro":
        summary = _matching_summary(gold, predicted, normalizer)
        return {
            "score": summary["f1"],
            "details": {
                "average": "micro",
                **summary,
            },
        }
    labels = sorted(
        {_label(item, _RELATION_LABEL_FIELDS, normalizer) for item in gold}
        | {_label(item, _RELATION_LABEL_FIELDS, normalizer) for item in predicted}
    )
    per_type: dict[str, dict[str, Any]] = {}
    f1_values: list[float] = []
    precision_values: list[float] = []
    recall_values: list[float] = []
    total_tp = 0
    for label in labels:
        gold_group = [
            item
            for item in gold
            if _label(item, _RELATION_LABEL_FIELDS, normalizer) == label
        ]
        predicted_group = [
            item
            for item in predicted
            if _label(item, _RELATION_LABEL_FIELDS, normalizer) == label
        ]
        summary = _matching_summary(gold_group, predicted_group, normalizer)
        per_type[label] = summary
        total_tp += summary["tp"]
        f1_values.append(summary["f1"])
        precision_values.append(summary["precision"])
        recall_values.append(summary["recall"])
    if f1_values:
        macro_f1 = sum(f1_values) / len(f1_values)
        macro_precision = sum(precision_values) / len(precision_values)
        macro_recall = sum(recall_values) / len(recall_values)
    else:
        macro_f1 = macro_precision = macro_recall = 1.0
    return {
        "score": macro_f1,
        "details": {
            "average": "macro",
            "precision": macro_precision,
            "recall": macro_recall,
            "f1": macro_f1,
            "tp": total_tp,
            "fp": len(predicted) - total_tp,
            "fn": len(gold) - total_tp,
            "per_type": per_type,
        },
    }


def compute_field_f1(
    reference_structured: Any,
    predicted_structured: Any,
    *,
    aliases: Mapping[str, str] | EntityAliasMap | None = None,
    alias_ref: Any = None,
    abs_tol: float = 0.0,
    rel_tol: float = 0.0,
) -> dict[str, Any]:
    result = compare_json(
        reference_structured,
        predicted_structured,
        abs_tol=abs_tol,
        rel_tol=rel_tol,
        aliases=aliases,
        alias_ref=alias_ref,
    )
    return {
        "score": result.field_f1,
        "details": result.as_dict(),
    }


def compute_structured_exact_match(
    reference_structured: Any,
    predicted_structured: Any,
    *,
    aliases: Mapping[str, str] | EntityAliasMap | None = None,
    alias_ref: Any = None,
    abs_tol: float = 0.0,
    rel_tol: float = 0.0,
) -> dict[str, Any]:
    result = compare_json(
        reference_structured,
        predicted_structured,
        abs_tol=abs_tol,
        rel_tol=rel_tol,
        aliases=aliases,
        alias_ref=alias_ref,
    )
    return {
        "score": 1.0 if result.equal else 0.0,
        "details": result.as_dict(),
    }


def _validation_errors(exc: ValidationError) -> list[dict[str, str]]:
    errors: list[dict[str, str]] = []
    for error in exc.errors():
        loc = ".".join(str(part) for part in error.get("loc", ()))
        errors.append(
            {
                "loc": loc,
                "type": str(error.get("type", "validation_error")),
                "msg": str(error.get("msg", "")),
            }
        )
    return errors


def compute_schema_validity(prediction: Any) -> dict[str, Any]:
    if isinstance(prediction, IEOutput):
        return {"score": 1.0, "details": {"valid": True, "errors": []}}
    if not isinstance(prediction, Mapping):
        return {
            "score": 0.0,
            "details": {
                "valid": False,
                "errors": [
                    {
                        "loc": "$",
                        "type": "type_error",
                        "msg": "IE output must be a mapping with entities, relations, structured_data",
                    }
                ],
            },
        }
    try:
        IEOutput.model_validate(prediction)
    except ValidationError as exc:
        return {
            "score": 0.0,
            "details": {"valid": False, "errors": _validation_errors(exc)},
        }
    return {"score": 1.0, "details": {"valid": True, "errors": []}}


def _alias_options(
    aliases: Mapping[str, str] | EntityAliasMap | None,
    alias_ref: Any,
) -> dict[str, Any]:
    mapping, active_ref = resolve_alias_mapping(aliases, alias_ref=alias_ref)
    return {
        "aliases": mapping,
        "alias_ref": (
            active_ref.model_dump(mode="json") if active_ref is not None else None
        ),
    }


def _configured_metric_id(
    base: str,
    options: Mapping[str, Any],
    defaults: Mapping[str, Any],
) -> str:
    if dict(options) == dict(defaults):
        return base
    digest = sha256_obj(dict(options)).split(":", 1)[1]
    return f"{base}.{digest[:10]}"


def make_entity_f1_metric(
    *,
    average: AverageMode = "micro",
    aliases: Mapping[str, str] | EntityAliasMap | None = None,
    alias_ref: Any = None,
    abs_tol: float = 0.0,
    rel_tol: float = 0.0,
    artifact_id: str | None = None,
    version: str = "1.0.0",
    registry: Any = None,
):
    IENormalizer(aliases=aliases, alias_ref=alias_ref, abs_tol=abs_tol, rel_tol=rel_tol)
    options = {
        "average": average,
        "abs_tol": abs_tol,
        "rel_tol": rel_tol,
        **_alias_options(aliases, alias_ref),
    }
    base = artifact_id or (
        "entity_f1" if average == "micro" else "entity_f1_macro"
    )
    defaults = {
        "average": average,
        "abs_tol": 0.0,
        "rel_tol": 0.0,
        "aliases": {},
        "alias_ref": None,
    }
    component_id = base if artifact_id else _configured_metric_id(base, options, defaults)

    def metric_impl(record):
        reference = _reference(record)
        prediction = _prediction(record)
        return compute_entity_f1(
            _entries(reference.get("entities")),
            _entries(prediction.get("entities")),
            average=average,
            aliases=aliases,
            alias_ref=alias_ref,
            abs_tol=abs_tol,
            rel_tol=rel_tol,
        )

    return metric_decorator(component_id, version=version, registry=registry)(metric_impl)


def make_relation_f1_metric(
    *,
    average: AverageMode = "micro",
    aliases: Mapping[str, str] | EntityAliasMap | None = None,
    alias_ref: Any = None,
    abs_tol: float = 0.0,
    rel_tol: float = 0.0,
    artifact_id: str | None = None,
    version: str = "1.0.0",
    registry: Any = None,
):
    IENormalizer(aliases=aliases, alias_ref=alias_ref, abs_tol=abs_tol, rel_tol=rel_tol)
    options = {
        "average": average,
        "abs_tol": abs_tol,
        "rel_tol": rel_tol,
        **_alias_options(aliases, alias_ref),
    }
    base = artifact_id or (
        "relation_f1" if average == "micro" else "relation_f1_macro"
    )
    defaults = {
        "average": average,
        "abs_tol": 0.0,
        "rel_tol": 0.0,
        "aliases": {},
        "alias_ref": None,
    }
    component_id = base if artifact_id else _configured_metric_id(base, options, defaults)

    def metric_impl(record):
        reference = _reference(record)
        prediction = _prediction(record)
        return compute_relation_f1(
            _entries(reference.get("relations")),
            _entries(prediction.get("relations")),
            average=average,
            aliases=aliases,
            alias_ref=alias_ref,
            abs_tol=abs_tol,
            rel_tol=rel_tol,
        )

    return metric_decorator(component_id, version=version, registry=registry)(metric_impl)


def make_field_f1_metric(
    *,
    aliases: Mapping[str, str] | EntityAliasMap | None = None,
    alias_ref: Any = None,
    abs_tol: float = 0.0,
    rel_tol: float = 0.0,
    artifact_id: str | None = None,
    version: str = "1.0.0",
    registry: Any = None,
):
    IENormalizer(aliases=aliases, alias_ref=alias_ref, abs_tol=abs_tol, rel_tol=rel_tol)
    options = {
        "abs_tol": abs_tol,
        "rel_tol": rel_tol,
        **_alias_options(aliases, alias_ref),
    }
    base = artifact_id or "field_f1"
    defaults = {
        "abs_tol": 0.0,
        "rel_tol": 0.0,
        "aliases": {},
        "alias_ref": None,
    }
    component_id = base if artifact_id else _configured_metric_id(base, options, defaults)

    def metric_impl(record):
        reference = _reference(record)
        prediction = _prediction(record)
        reference_structured = reference.get("structured_data", {})
        predicted_structured = (
            prediction["structured_data"]
            if isinstance(prediction, Mapping) and "structured_data" in prediction
            else None
        )
        return compute_field_f1(
            reference_structured,
            predicted_structured,
            aliases=aliases,
            alias_ref=alias_ref,
            abs_tol=abs_tol,
            rel_tol=rel_tol,
        )

    return metric_decorator(component_id, version=version, registry=registry)(metric_impl)


def make_structured_exact_match_metric(
    *,
    aliases: Mapping[str, str] | EntityAliasMap | None = None,
    alias_ref: Any = None,
    abs_tol: float = 0.0,
    rel_tol: float = 0.0,
    artifact_id: str | None = None,
    version: str = "1.0.0",
    registry: Any = None,
):
    IENormalizer(aliases=aliases, alias_ref=alias_ref, abs_tol=abs_tol, rel_tol=rel_tol)
    options = {
        "abs_tol": abs_tol,
        "rel_tol": rel_tol,
        **_alias_options(aliases, alias_ref),
    }
    base = artifact_id or "structured_exact_match"
    defaults = {
        "abs_tol": 0.0,
        "rel_tol": 0.0,
        "aliases": {},
        "alias_ref": None,
    }
    component_id = base if artifact_id else _configured_metric_id(base, options, defaults)

    def metric_impl(record):
        reference = _reference(record)
        prediction = _prediction(record)
        reference_structured = reference.get("structured_data", {})
        predicted_structured = (
            prediction["structured_data"]
            if isinstance(prediction, Mapping) and "structured_data" in prediction
            else None
        )
        return compute_structured_exact_match(
            reference_structured,
            predicted_structured,
            aliases=aliases,
            alias_ref=alias_ref,
            abs_tol=abs_tol,
            rel_tol=rel_tol,
        )

    return metric_decorator(component_id, version=version, registry=registry)(metric_impl)


def make_schema_validity_metric(
    *,
    artifact_id: str | None = None,
    version: str = "1.0.0",
    registry: Any = None,
):
    component_id = artifact_id or "schema_validity"

    def metric_impl(record):
        return compute_schema_validity(_prediction(record))

    return metric_decorator(component_id, version=version, registry=registry)(metric_impl)


entity_f1 = make_entity_f1_metric()
entity_f1_macro = make_entity_f1_metric(average="macro")
relation_f1 = make_relation_f1_metric()
field_f1 = make_field_f1_metric()
structured_exact_match = make_structured_exact_match_metric()
schema_validity = make_schema_validity_metric()


__all__ = [
    "AverageMode",
    "compute_entity_f1",
    "compute_field_f1",
    "compute_relation_f1",
    "compute_schema_validity",
    "compute_structured_exact_match",
    "entity_f1",
    "entity_f1_macro",
    "field_f1",
    "make_entity_f1_metric",
    "make_field_f1_metric",
    "make_relation_f1_metric",
    "make_schema_validity_metric",
    "make_structured_exact_match_metric",
    "relation_f1",
    "schema_validity",
    "structured_exact_match",
]
