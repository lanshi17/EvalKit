"""Declarative YAML/JSON benchmarks using locked component references."""

from __future__ import annotations

import json
from collections.abc import Mapping
from pathlib import Path
from typing import Any, Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

from .contracts import ArtifactRef, ResourceRef, SCHEMA_VERSION
from .errors import SchemaError
from .factories import normalize_runtime_config
from .ledger import EvalRunResult, eval_run
from .report import _normalize_aggregator
from .registry import ComponentRegistry, default_registry, resolve_component
from .targets import call_target_builder

BenchmarkFormat = Literal["auto", "yaml", "json"]


class BenchmarkSpec(BaseModel):
    """Locked, declarative experiment definition loaded from YAML or JSON."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    schema_version: str = SCHEMA_VERSION
    benchmark_id: str = Field(min_length=1)
    dataset: ArtifactRef
    test: ArtifactRef
    target: ArtifactRef | None = None
    evaluators: list[ArtifactRef] = Field(default_factory=list)
    metrics: list[ArtifactRef] = Field(default_factory=list)
    aggregator: ArtifactRef | None = None
    seeds: list[int] = Field(default_factory=lambda: [42])
    judge_config: dict[str, Any] | None = None
    target_fingerprint: str | None = None
    strict_lock: bool = True
    resources: list[ResourceRef] = Field(default_factory=list)
    dataset_content_digest: str | None = Field(
        default=None,
        pattern=r"^sha256:[0-9a-f]{64}$",
    )
    dataset_config: dict[str, Any] | None = None
    target_config: dict[str, Any] | None = None

    @field_validator("benchmark_id")
    @classmethod
    def _non_empty_benchmark_id(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("benchmark_id must not be blank")
        return value

    @field_validator("seeds")
    @classmethod
    def _valid_seeds(cls, value: list[int]) -> list[int]:
        if not value:
            raise ValueError("seeds must not be empty")
        for item in value:
            if isinstance(item, bool) or not isinstance(item, int):
                raise ValueError("seed values must be integers")
        if len(set(value)) != len(value):
            raise ValueError("seeds must not contain duplicates")
        return list(value)

    @field_validator("strict_lock")
    @classmethod
    def _locked(cls, value: bool) -> bool:
        if value is not True:
            raise ValueError(
                "declarative benchmarks are archive mode and require strict_lock=true"
            )
        return value

    @field_validator("resources")
    @classmethod
    def _unique_resource_ids(cls, value: list[ResourceRef]) -> list[ResourceRef]:
        ids = [ref.resource_id for ref in value]
        duplicates = sorted({resource_id for resource_id in ids if ids.count(resource_id) > 1})
        if duplicates:
            raise ValueError(
                f"resources must have unique resource_id values: {duplicates}"
            )
        return value

    @field_validator("dataset_config", "target_config")
    @classmethod
    def _canonical_config(
        cls,
        value: dict[str, Any] | None,
    ) -> dict[str, Any] | None:
        return normalize_runtime_config(value, label="Benchmark runtime config")


def _validate_spec(payload: Any) -> BenchmarkSpec:
    if isinstance(payload, BenchmarkSpec):
        return payload
    try:
        return BenchmarkSpec.model_validate(payload)
    except ValidationError as exc:
        raise SchemaError(f"Invalid benchmark declaration: {exc}") from exc


def _parse_text(text: str, selected: Literal["yaml", "json"]) -> Any:
    if selected == "json":
        try:
            return json.loads(text)
        except json.JSONDecodeError as exc:
            raise SchemaError(f"Invalid JSON benchmark: {exc}") from exc
    try:
        return yaml.safe_load(text)
    except yaml.YAMLError as exc:
        raise SchemaError(f"Invalid YAML benchmark: {exc}") from exc


def load_benchmark(
    source: str | Path | Mapping[str, Any] | BenchmarkSpec,
    *,
    format: BenchmarkFormat = "auto",
) -> BenchmarkSpec:
    if format not in ("auto", "yaml", "json"):
        raise SchemaError(f"Unsupported benchmark format: {format!r}")
    if isinstance(source, BenchmarkSpec):
        return source
    if isinstance(source, Mapping):
        return _validate_spec(dict(source))
    if not isinstance(source, (str, Path)):
        raise SchemaError(
            f"Benchmark source must be a path, mapping, or BenchmarkSpec, got {type(source).__name__}"
        )
    path = Path(source)
    if not path.is_file():
        raise SchemaError(f"Benchmark file not found: {path}")
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as exc:
        raise SchemaError(f"Benchmark file is unreadable: {path}: {exc}") from exc
    selected: Literal["yaml", "json"]
    if format == "json":
        selected = "json"
    elif format == "yaml":
        selected = "yaml"
    elif path.suffix.lower() == ".json":
        selected = "json"
    else:
        selected = "yaml"
    payload = _parse_text(text, selected)
    if not isinstance(payload, Mapping):
        raise SchemaError("Benchmark document must decode to a mapping")
    return _validate_spec(dict(payload))


def _same_ref(left: ArtifactRef, right: ArtifactRef) -> bool:
    return (
        left.artifact_id == right.artifact_id
        and left.version == right.version
        and left.digest == right.digest
    )


def _derived_metric_refs(
    evaluator_records: list[Any],
) -> list[ArtifactRef]:
    derived: list[ArtifactRef] = []
    for record in evaluator_records:
        metadata = record.metadata if record.metadata else {}
        raw = metadata.get("metrics") if isinstance(metadata, Mapping) else ()
        for item in raw or ():
            if not isinstance(item, ArtifactRef):
                raise SchemaError(
                    f"Evaluator {record.ref.artifact_id}@{record.ref.version} has invalid metric metadata"
                )
            if not any(_same_ref(item, existing) for existing in derived):
                derived.append(item)
    return derived


def _validate_declared_metrics(
    spec: BenchmarkSpec,
    derived: list[ArtifactRef],
) -> None:
    if not spec.metrics:
        return
    unique_declared: list[ArtifactRef] = []
    for ref in spec.metrics:
        if any(_same_ref(ref, existing) for existing in unique_declared):
            raise SchemaError(
                f"Duplicate metric declaration for {ref.artifact_id}@{ref.version}"
            )
        unique_declared.append(ref)
    missing_from_declared = [
        ref for ref in derived if not any(_same_ref(ref, item) for item in unique_declared)
    ]
    unexpected_declared = [
        ref for ref in unique_declared if not any(_same_ref(ref, item) for item in derived)
    ]
    if missing_from_declared or unexpected_declared:
        raise SchemaError(
            "Benchmark metrics do not match evaluator-declared metrics: "
            f"missing={[f'{ref.artifact_id}@{ref.version}' for ref in missing_from_declared]}, "
            f"unexpected={[f'{ref.artifact_id}@{ref.version}' for ref in unexpected_declared]}"
        )


def run_benchmark(
    benchmark: str | Path | Mapping[str, Any] | BenchmarkSpec,
    *,
    target: Any = None,
    target_ref: ArtifactRef | None = None,
    target_config: Mapping[str, Any] | None = None,
    dataset_config: Mapping[str, Any] | None = None,
    resource_base_dir: str | Path | None = None,
    project_root: str | Path | None = None,
    seeds: list[int] | None = None,
    ledger: Any = None,
    registry: ComponentRegistry | None = None,
    runner: Any = None,
    runtime: Literal["local", "mp"] | None = None,
    concurrency: int | None = None,
    timeout_s: float | None = None,
    max_retries: int | None = None,
    retry_backoff_s: float | None = None,
    trace_dir: str | Path | None = None,
    run_id: str | None = None,
    judge_config: dict[str, Any] | None = None,
    target_fingerprint: str | None = None,
    aggregator: Any = None,
    stage_id: str | None = None,
    experiment_id: str | None = None,
    family_id: str | None = None,
    claim_scope: Any = None,
    confirmatory_allowed: bool = False,
    tags: list[str] | None = None,
    rerun_failed: bool = False,
) -> EvalRunResult:
    spec = load_benchmark(benchmark)
    effective_dataset_config = normalize_runtime_config(
        dataset_config if dataset_config is not None else spec.dataset_config,
        label="dataset_config",
    )
    effective_target_config = normalize_runtime_config(
        target_config if target_config is not None else spec.target_config,
        label="target_config",
    )
    active_registry = registry if registry is not None else default_registry
    evaluator_records = [
        resolve_component(
            ref,
            expected_kind="evaluator",
            registry=active_registry,
            strict_lock=True,
        )
        for ref in spec.evaluators
    ]
    derived = _derived_metric_refs(evaluator_records)
    _validate_declared_metrics(spec, derived)
    effective_seeds = list(spec.seeds) if seeds is None else list(seeds)
    effective_aggregator = spec.aggregator if aggregator is None else aggregator
    if effective_aggregator is not None:
        _normalize_aggregator(
            effective_aggregator,
            registry=active_registry,
            strict_lock=True,
        )
    for metric_ref in derived:
        active_registry.resolve_ref(metric_ref, kind="metric", strict_lock=True)
    resolved_target = target
    resolved_target_ref = target_ref
    if spec.target is not None:
        if target is not None or target_ref is not None:
            raise SchemaError(
                "Benchmark declares a locked target; do not pass a separate "
                "target or target_ref"
            )
        target_record = resolve_component(
            spec.target,
            expected_kind="target",
            registry=active_registry,
            strict_lock=True,
        )
        resolved_target = call_target_builder(
            target_record.target,
            effective_target_config,
            project_root=project_root,
        )
        resolved_target_ref = target_record.ref
    return eval_run(
        dataset=spec.dataset,
        test=spec.test,
        evaluators=[record.ref for record in evaluator_records],
        target=resolved_target,
        target_ref=resolved_target_ref,
        seeds=effective_seeds,
        benchmark_id=spec.benchmark_id,
        runner=runner,
        runtime=runtime,
        ledger=ledger,
        registry=registry,
        strict_lock=True,
        run_id=run_id,
        timeout_s=timeout_s,
        max_retries=max_retries,
        retry_backoff_s=retry_backoff_s,
        concurrency=concurrency,
        trace_dir=trace_dir,
        judge_config=judge_config if judge_config is not None else spec.judge_config,
        target_fingerprint=(
            target_fingerprint
            if target_fingerprint is not None
            else spec.target_fingerprint
        ),
        dataset_config=effective_dataset_config,
        target_config=effective_target_config,
        resources=spec.resources,
        resource_base_dir=resource_base_dir,
        project_root=project_root,
        expected_dataset_content_digest=spec.dataset_content_digest,
        aggregator=effective_aggregator,
        stage_id=stage_id,
        experiment_id=experiment_id,
        family_id=family_id,
        claim_scope=claim_scope,
        confirmatory_allowed=confirmatory_allowed,
        tags=tags,
        rerun_failed=rerun_failed,
    )


__all__ = [
    "BenchmarkFormat",
    "BenchmarkSpec",
    "load_benchmark",
    "run_benchmark",
]
