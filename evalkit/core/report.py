"""Aggregate per-sample metric results into a persisted Report."""

from __future__ import annotations

import hmac
import math
from collections.abc import Callable, Mapping, Sequence
from typing import Any

from .contracts import (
    ArtifactRef,
    MetricReport,
    MetricResult,
    MetricSpec,
    Report,
    RunManifest,
)
from .errors import (
    ArtifactNotFoundError,
    DigestMismatchError,
    SchemaError,
)
from .hashing import sha256_callable
from .registry import ComponentRecord, ComponentRegistry, default_registry

_RefKey = tuple[str, str, str]


def _ref_key(ref: ArtifactRef) -> _RefKey:
    return (ref.artifact_id, ref.version, ref.digest)


def _same_ref(left: ArtifactRef, right: ArtifactRef) -> bool:
    return (
        left.artifact_id == right.artifact_id
        and left.version == right.version
        and hmac.compare_digest(left.digest, right.digest)
    )


def _metric_spec(
    ref: ArtifactRef,
    *,
    registry: ComponentRegistry | None,
    strict_lock: bool,
) -> MetricSpec:
    active = registry if registry is not None else default_registry
    try:
        record = active.resolve_ref(ref, kind="metric", strict_lock=strict_lock)
    except ArtifactNotFoundError:
        if strict_lock:
            raise
        return MetricSpec(
            metric_id=ref.artifact_id,
            version=ref.version,
            direction="maximize",
        )
    spec = record.metadata.get("spec") if record.metadata else None
    if isinstance(spec, MetricSpec) and spec.metric_id == ref.artifact_id and spec.version == ref.version:
        return spec
    return MetricSpec(
        metric_id=ref.artifact_id,
        version=ref.version,
        direction="maximize",
    )


def _normalize_aggregator(
    component: Any,
    *,
    registry: ComponentRegistry | None,
    strict_lock: bool,
) -> tuple[Callable[..., Any], ArtifactRef]:
    if isinstance(component, ComponentRecord):
        if component.kind != "aggregator":
            raise SchemaError(f"Expected an aggregator component, got {component.kind}")
        config = component.metadata.get("config") if isinstance(component.metadata, Mapping) else None
        actual = sha256_callable(component.target, config=config)
        if not hmac.compare_digest(actual, component.ref.digest):
            raise DigestMismatchError(
                f"Stored digest for {component.ref.artifact_id}@{component.ref.version} "
                f"does not match its target: expected {component.ref.digest}, got {actual}",
                expected=component.ref.digest,
                actual=actual,
            )
        return component.target, component.ref
    if isinstance(component, ArtifactRef):
        active = registry if registry is not None else default_registry
        record = active.resolve_ref(component, kind="aggregator", strict_lock=strict_lock)
        return record.target, record.ref
    if callable(component):
        ref = getattr(component, "__evalkit_ref__", None)
        kind = getattr(component, "__evalkit_kind__", None)
        if not isinstance(ref, ArtifactRef) or kind != "aggregator":
            raise SchemaError(
                "An aggregator must be decorated with @aggregator or resolve to a registry record"
            )
        metadata = getattr(component, "__evalkit_metadata__", None) or {}
        config = metadata.get("config") if isinstance(metadata, Mapping) else None
        actual = sha256_callable(component, config=config)
        if not hmac.compare_digest(actual, ref.digest):
            raise DigestMismatchError(
                f"Component digest for {ref.artifact_id}@{ref.version} does not match "
                f"its callable: expected {ref.digest}, got {actual}",
                expected=ref.digest,
                actual=actual,
            )
        return component, ref
    raise SchemaError(f"Unsupported aggregator type: {type(component).__name__}")


def _normalize_aggregator_config(
    aggregator: Any,
    aggregators: Any,
    *,
    registry: ComponentRegistry | None,
    strict_lock: bool,
) -> tuple[
    tuple[Callable[..., Any], ArtifactRef] | None,
    dict[str, tuple[Callable[..., Any], ArtifactRef]],
]:
    default: tuple[Callable[..., Any], ArtifactRef] | None = None
    overrides: dict[str, tuple[Callable[..., Any], ArtifactRef]] = {}
    if aggregator is not None:
        default = _normalize_aggregator(
            aggregator,
            registry=registry,
            strict_lock=strict_lock,
        )
    if aggregators is None:
        return default, overrides
    if not isinstance(aggregators, Mapping):
        if default is not None:
            raise SchemaError("Provide either aggregator or aggregators, not both")
        default = _normalize_aggregator(
            aggregators,
            registry=registry,
            strict_lock=strict_lock,
        )
        return default, overrides
    for key, value in aggregators.items():
        if not isinstance(key, str) or not key:
            raise SchemaError("aggregators keys must be non-empty metric identifiers")
        overrides[key] = _normalize_aggregator(
            value,
            registry=registry,
            strict_lock=strict_lock,
        )
    return default, overrides


def _select_aggregator(
    ref: ArtifactRef,
    *,
    default: tuple[Callable[..., Any], ArtifactRef] | None,
    overrides: dict[str, tuple[Callable[..., Any], ArtifactRef]],
) -> tuple[Callable[..., Any], ArtifactRef] | None:
    exact = f"{ref.artifact_id}@{ref.version}"
    by_id = ref.artifact_id
    if exact in overrides:
        return overrides[exact]
    if by_id in overrides:
        return overrides[by_id]
    return default


def _finite_number(value: Any, *, label: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise SchemaError(f"{label} must be numeric")
    number = float(value)
    if not math.isfinite(number):
        raise SchemaError(f"{label} must be finite")
    return number


def _mean(values: Sequence[float]) -> float:
    return math.fsum(values) / len(values)


def _score_entries(
    results: Sequence[MetricResult],
) -> tuple[list[tuple[float, MetricResult]], list[MetricResult]]:
    valid: list[tuple[float, MetricResult]] = []
    missing: list[MetricResult] = []
    for result in results:
        if result.status == "ok" and result.score is not None:
            try:
                score = _finite_number(result.score, label="metric score")
            except SchemaError:
                missing.append(result)
                continue
            valid.append((score, result))
        else:
            missing.append(result)
    return valid, missing


def _builtin_aggregate(
    spec: MetricSpec,
    entries: Sequence[tuple[float, MetricResult | None]],
    scores: Sequence[float],
) -> tuple[float, dict[str, Any]]:
    if spec.aggregation == "weighted_mean":
        weights: list[float] = []
        for _, result in entries:
            if result is None:
                weights = []
                break
            raw_weight = result.details.get("weight") if result.details else None
            if raw_weight is None:
                raise SchemaError(
                    f"weighted_mean aggregation for {spec.metric_id}@{spec.version} "
                    "requires details.weight on every included sample"
                )
            try:
                weight = _finite_number(raw_weight, label="weight")
            except SchemaError:
                raise
            if weight < 0:
                raise SchemaError(
                    f"weighted_mean aggregation for {spec.metric_id}@{spec.version} "
                    "requires non-negative details.weight values"
                )
            weights.append(weight)
        total_weight = math.fsum(weights) if weights else 0.0
        if weights and len(weights) == len(scores) and total_weight > 0:
            value = math.fsum(score * weight for score, weight in zip(scores, weights)) / total_weight
            return value, {"method": "weighted_mean", "weight_total": total_weight}
        raise SchemaError(
            f"weighted_mean aggregation for {spec.metric_id}@{spec.version} "
            "requires a positive total weight"
        )
    if spec.aggregation == "micro_f1":
        totals = {"tp": 0.0, "fp": 0.0, "fn": 0.0}
        usable = bool(entries)
        for _, result in entries:
            if result is None:
                raise SchemaError(
                    f"micro_f1 aggregation for {spec.metric_id}@{spec.version} "
                    "requires tp/fp/fn details on every included sample"
                )
            details = result.details or {}
            for key in totals:
                raw = details.get(key)
                if raw is None:
                    raise SchemaError(
                        f"micro_f1 aggregation for {spec.metric_id}@{spec.version} "
                        f"requires details.{key} on every included sample"
                    )
                try:
                    amount = _finite_number(raw, label=key)
                except SchemaError:
                    raise
                if amount < 0:
                    raise SchemaError(
                        f"micro_f1 aggregation for {spec.metric_id}@{spec.version} "
                        f"requires non-negative details.{key} values"
                    )
                totals[key] += amount
        if usable:
            denominator = 2.0 * totals["tp"] + totals["fp"] + totals["fn"]
            value = (2.0 * totals["tp"] / denominator) if denominator > 0 else 0.0
            return value, {"method": "micro_f1", **totals}
        raise SchemaError(
            f"micro_f1 aggregation for {spec.metric_id}@{spec.version} "
            "requires at least one included sample"
        )
    if spec.aggregation == "macro_f1":
        return _mean(scores), {"method": "macro_f1"}
    return _mean(scores), {"method": "mean"}


def _entries_for_policy(
    results: Sequence[MetricResult],
    spec: MetricSpec,
) -> tuple[
    list[tuple[float, MetricResult | None]],
    list[MetricResult],
    str | None,
]:
    valid, missing = _score_entries(results)
    if spec.missing_policy == "skip":
        return [(score, result) for score, result in valid], missing, None
    if spec.missing_policy == "zero":
        entries: list[tuple[float, MetricResult | None]] = []
        valid_by_id = {id(result): score for score, result in valid}
        for result in results:
            if id(result) in valid_by_id:
                entries.append((valid_by_id[id(result)], result))
            else:
                entries.append((0.0, None))
        return entries, missing, None
    if spec.missing_policy == "nan":
        if missing:
            return [], missing, "missing_values_under_nan_policy"
        return [(score, result) for score, result in valid], missing, None
    if spec.missing_policy == "error":
        if missing:
            return [], missing, "missing_values_under_error_policy"
        return [(score, result) for score, result in valid], missing, None
    raise SchemaError(f"Unsupported missing_policy: {spec.missing_policy!r}")


def _aggregate_metric(
    *,
    ref: ArtifactRef,
    spec: MetricSpec,
    results: Sequence[MetricResult],
    custom: tuple[Callable[..., Any], ArtifactRef] | None,
) -> MetricReport:
    entries, missing, policy_reason = _entries_for_policy(results, spec)
    ok_count = sum(1 for item in results if item.status == "ok")
    skipped_count = sum(1 for item in results if item.status == "skipped")
    error_count = sum(1 for item in results if item.status == "error")
    details: dict[str, Any] = {
        "missing_policy": spec.missing_policy,
        "sample_count": len(results),
        "missing_count": len(missing),
    }
    if policy_reason is not None:
        details["reason"] = policy_reason
        status = "error" if spec.missing_policy == "error" else "skipped"
        return MetricReport(
            metric_ref=ref,
            aggregation=spec.aggregation,
            direction=spec.direction,
            value=None,
            status=status,
            sample_count=len(results),
            ok_count=ok_count,
            skipped_count=skipped_count,
            error_count=error_count,
            aggregator_ref=custom[1] if custom is not None else None,
            details=details,
        )
    scores = [score for score, _ in entries]
    if not scores:
        details["reason"] = "no_valid_scores"
        return MetricReport(
            metric_ref=ref,
            aggregation=spec.aggregation,
            direction=spec.direction,
            value=None,
            status="skipped",
            sample_count=len(results),
            ok_count=ok_count,
            skipped_count=skipped_count,
            error_count=error_count,
            aggregator_ref=custom[1] if custom is not None else None,
            details=details,
        )
    if custom is not None:
        callable_aggregator, aggregator_ref = custom
        try:
            raw = callable_aggregator(list(scores))
            extra_details: dict[str, Any] = {}
            if isinstance(raw, Mapping):
                if "score" in raw:
                    raw_score = raw["score"]
                elif "value" in raw:
                    raw_score = raw["value"]
                else:
                    raise SchemaError("Aggregator mapping must contain 'score' or 'value'")
                raw_details = raw.get("details")
                if raw_details is not None:
                    if not isinstance(raw_details, Mapping):
                        raise SchemaError("Aggregator details must be a mapping")
                    extra_details.update(raw_details)
                for key, value in raw.items():
                    if key not in ("score", "value", "details"):
                        extra_details.setdefault(key, value)
            else:
                raw_score = raw
            value = _finite_number(raw_score, label="aggregator score")
            details.update(extra_details)
            details["aggregator"] = f"{aggregator_ref.artifact_id}@{aggregator_ref.version}"
            return MetricReport(
                metric_ref=ref,
                aggregation=spec.aggregation,
                direction=spec.direction,
                value=value,
                status="ok",
                sample_count=len(results),
                ok_count=ok_count,
                skipped_count=skipped_count,
                error_count=error_count,
                aggregator_ref=aggregator_ref,
                details=details,
            )
        except Exception as exc:  # noqa: BLE001 - isolate custom aggregator failures
            details["error"] = {"type": type(exc).__name__, "message": str(exc)}
            return MetricReport(
                metric_ref=ref,
                aggregation=spec.aggregation,
                direction=spec.direction,
                value=None,
                status="error",
                sample_count=len(results),
                ok_count=ok_count,
                skipped_count=skipped_count,
                error_count=error_count,
                aggregator_ref=aggregator_ref,
                details=details,
            )
    try:
        value, method_details = _builtin_aggregate(spec, entries, scores)
    except Exception as exc:  # noqa: BLE001 - isolate aggregation contract failures
        details["error"] = {"type": type(exc).__name__, "message": str(exc)}
        return MetricReport(
            metric_ref=ref,
            aggregation=spec.aggregation,
            direction=spec.direction,
            value=None,
            status="error",
            sample_count=len(results),
            ok_count=ok_count,
            skipped_count=skipped_count,
            error_count=error_count,
            aggregator_ref=None,
            details=details,
        )
    details.update(method_details)
    return MetricReport(
        metric_ref=ref,
        aggregation=spec.aggregation,
        direction=spec.direction,
        value=value,
        status="ok",
        sample_count=len(results),
        ok_count=ok_count,
        skipped_count=skipped_count,
        error_count=error_count,
        aggregator_ref=None,
        details=details,
    )


def build_report(
    manifest: RunManifest,
    metric_results: Sequence[MetricResult],
    *,
    registry: ComponentRegistry | None = None,
    aggregator: Any = None,
    aggregators: Any = None,
    strict_lock: bool = False,
) -> Report:
    if not isinstance(manifest, RunManifest):
        raise SchemaError("build_report expects a RunManifest")
    if any(not isinstance(item, MetricResult) for item in metric_results):
        raise SchemaError("build_report expects MetricResult items")
    default_agg, overrides = _normalize_aggregator_config(
        aggregator,
        aggregators,
        registry=registry,
        strict_lock=strict_lock,
    )
    refs: list[ArtifactRef] = []
    seen: set[_RefKey] = set()
    for ref in list(manifest.metrics) + [item.metric_ref for item in metric_results]:
        key = _ref_key(ref)
        if key in seen:
            continue
        seen.add(key)
        refs.append(ref)
    used_override_keys: set[str] = set()
    for ref in refs:
        for key in overrides:
            if key in (ref.artifact_id, f"{ref.artifact_id}@{ref.version}"):
                used_override_keys.add(key)
    unknown_override_keys = sorted(set(overrides) - used_override_keys)
    if unknown_override_keys:
        raise SchemaError(
            f"Unknown metrics in aggregators mapping: {unknown_override_keys}"
        )
    metric_reports: list[MetricReport] = []
    for ref in refs:
        spec = _metric_spec(ref, registry=registry, strict_lock=strict_lock)
        results = [item for item in metric_results if _same_ref(item.metric_ref, ref)]
        custom = _select_aggregator(
            ref,
            default=default_agg,
            overrides=overrides,
        )
        metric_reports.append(
            _aggregate_metric(
                ref=ref,
                spec=spec,
                results=results,
                custom=custom,
            )
        )
    return Report(
        run_id=manifest.run_id,
        benchmark_id=manifest.benchmark_id,
        metrics=metric_reports,
    )


__all__ = ["build_report"]
