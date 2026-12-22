"""Declarative multi-experiment plan/suite models, expansion, and stage rules."""

from __future__ import annotations

import itertools
import json
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator

from .contracts import ClaimScope
from .errors import SchemaError
from .hashing import sha256_obj

PLAN_SCHEMA_VERSION = "1.0.0"
StageStatus = Literal["active", "blocked", "external"]
PlanCorrection = Literal["holm", "bh", "none"]
_RUN_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]*$")
_CONFIG_FIELDS = ("dataset_config", "target_config", "judge_config")


class _FrozenStrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


def _validate_finite(value: float | None, label: str) -> float | None:
    if value is None:
        return value
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{label} must be a finite number")
    number = float(value)
    if number != number or number in (float("inf"), float("-inf")):
        raise ValueError(f"{label} must be a finite number")
    return number


class GateSpec(_FrozenStrictModel):
    id: str | None = None
    contrast: str = Field(min_length=1)
    metric: str = Field(min_length=1)
    min_delta: float | None = None
    max_delta: float | None = None
    min_value: float | None = None
    max_value: float | None = None
    max_p_adjusted: float | None = Field(default=None, ge=0.0, le=1.0)
    require_no_errors: bool = True

    @field_validator("id", "contrast", "metric")
    @classmethod
    def _non_blank(cls, value: str | None) -> str | None:
        if value is not None and not value.strip():
            raise ValueError("value must not be blank")
        return value

    @field_validator("min_delta", "max_delta", "min_value", "max_value")
    @classmethod
    def _finite(cls, value: float | None, info: Any) -> float | None:
        return _validate_finite(value, str(info.field_name))

    @model_validator(mode="after")
    def _ordered_delta(self) -> "GateSpec":
        if (
            self.min_delta is not None
            and self.max_delta is not None
            and self.min_delta > self.max_delta
        ):
            raise ValueError("min_delta must not exceed max_delta")
        return self


class StageSpec(_FrozenStrictModel):
    claim_scope: ClaimScope = "exploratory"
    confirmatory_allowed: bool | None = None
    status: StageStatus = "active"
    depends_on: list[str] = Field(default_factory=list)
    description: str | None = None
    reason: str | None = None
    family_id: str | None = None
    tags: list[str] = Field(default_factory=list)
    gates: list[GateSpec] = Field(default_factory=list)

    @field_validator("depends_on")
    @classmethod
    def _unique_depends(cls, value: list[str]) -> list[str]:
        cleaned: list[str] = []
        seen: set[str] = set()
        for item in value:
            if not isinstance(item, str) or not item.strip():
                raise ValueError("depends_on entries must be non-empty strings")
            if item in seen:
                raise ValueError(f"duplicate stage dependency: {item!r}")
            seen.add(item)
            cleaned.append(item)
        return cleaned

    @field_validator("tags")
    @classmethod
    def _unique_tags(cls, value: list[str]) -> list[str]:
        return _validate_tags(value)

    @model_validator(mode="after")
    def _confirmatory_scope(self) -> "StageSpec":
        if self.confirmatory_allowed is True and self.claim_scope != "confirmatory":
            raise ValueError(
                "confirmatory_allowed=True requires claim_scope='confirmatory'"
            )
        return self

    def resolved_confirmatory_allowed(self) -> bool:
        if self.confirmatory_allowed is None:
            return self.claim_scope == "confirmatory"
        return bool(self.confirmatory_allowed)


def _validate_tags(value: list[str]) -> list[str]:
    cleaned: list[str] = []
    seen: set[str] = set()
    for item in value:
        if not isinstance(item, str) or not item.strip():
            raise ValueError("tags must be non-empty strings")
        if item in seen:
            raise ValueError(f"duplicate tag: {item!r}")
        seen.add(item)
        cleaned.append(item)
    return cleaned


class ExperimentSpec(_FrozenStrictModel):
    stage: str = Field(min_length=1)
    run_id: str | None = None
    dataset: str | None = None
    dataset_version: str | None = None
    dataset_config: dict[str, Any] | None = None
    target: str | None = None
    target_version: str | None = None
    target_config: dict[str, Any] | None = None
    target_fingerprint: str | None = None
    test: str | None = None
    test_version: str | None = None
    evaluator: str | None = None
    evaluator_version: str | None = None
    metrics: list[str] | None = None
    aggregator: str | None = None
    aggregator_version: str | None = None
    judge_config: dict[str, Any] | None = None
    seeds: list[int] | None = None
    benchmark_id: str | None = None
    mode: str | None = None
    plugin: str | None = None
    script: str | None = None
    family_id: str | None = None
    tags: list[str] = Field(default_factory=list)
    axes: dict[str, list[Any]] = Field(default_factory=dict)
    exclude: list[dict[str, Any]] = Field(default_factory=list)

    @field_validator("seeds")
    @classmethod
    def _valid_seeds(cls, value: list[int] | None) -> list[int] | None:
        if value is None:
            return value
        if not value:
            raise ValueError("seeds must not be empty")
        seen: set[int] = set()
        for item in value:
            if isinstance(item, bool) or not isinstance(item, int):
                raise ValueError("seeds must be integers")
            if item in seen:
                raise ValueError("seeds must not contain duplicates")
            seen.add(item)
        return list(value)

    @field_validator("metrics")
    @classmethod
    def _valid_metrics(cls, value: list[str] | None) -> list[str] | None:
        if value is None:
            return value
        seen: set[str] = set()
        for item in value:
            if not isinstance(item, str) or not item.strip():
                raise ValueError("metrics entries must be non-empty strings")
            if item in seen:
                raise ValueError(f"duplicate metric: {item!r}")
            seen.add(item)
        return list(value)

    @field_validator("tags")
    @classmethod
    def _unique_tags(cls, value: list[str]) -> list[str]:
        return _validate_tags(value)

    @field_validator("axes")
    @classmethod
    def _valid_axes(cls, value: dict[str, list[Any]]) -> dict[str, list[Any]]:
        for key, items in value.items():
            if not isinstance(key, str) or not key.strip():
                raise ValueError("axis names must be non-empty strings")
            if isinstance(items, (str, bytes)) or not isinstance(items, list) or not items:
                raise ValueError(f"axis {key!r} must be a non-empty list of values")
        return value

class ContrastSpec(_FrozenStrictModel):
    baseline: str = Field(min_length=1)
    candidate: str = Field(min_length=1)
    family: str = Field(default="default", min_length=1)
    correction: PlanCorrection = "holm"
    metrics: list[str] = Field(default_factory=list)

    @field_validator("metrics")
    @classmethod
    def _unique_metrics(cls, value: list[str]) -> list[str]:
        seen: set[str] = set()
        for item in value:
            if not isinstance(item, str) or not item.strip():
                raise ValueError("metrics entries must be non-empty strings")
            if item in seen:
                raise ValueError(f"duplicate metric: {item!r}")
            seen.add(item)
        return list(value)

    @model_validator(mode="after")
    def _distinct_runs(self) -> "ContrastSpec":
        if self.baseline == self.candidate:
            raise ValueError("baseline and candidate must differ")
        return self


def _normalize_keyed(raw: Any, *, label: str, key_name: str = "id") -> Any:
    if not isinstance(raw, list):
        return raw
    mapping: dict[str, Any] = {}
    for item in raw:
        if not isinstance(item, Mapping):
            raise ValueError(f"{label} entries must be mappings")
        payload = dict(item)
        key = payload.pop(key_name, None)
        if key is None:
            key = payload.pop("name", None)
        if not isinstance(key, str) or not key.strip():
            raise ValueError(f"{label} entries require a non-empty id")
        if key in mapping:
            raise ValueError(f"duplicate {label} id: {key!r}")
        mapping[key] = payload
    return mapping


class PlanSpec(_FrozenStrictModel):
    schema_version: str = PLAN_SCHEMA_VERSION
    plan_id: str = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9_.-]*$")
    project: str = Field(min_length=1)
    output_dir: str | None = None
    family_id: str | None = None
    tags: list[str] = Field(default_factory=list)
    reuse_targets: bool = True
    strict_lock: bool = False
    description: str | None = None
    stages: dict[str, StageSpec]
    experiments: dict[str, ExperimentSpec]
    contrasts: dict[str, ContrastSpec] = Field(default_factory=dict)

    @field_validator("tags")
    @classmethod
    def _unique_tags(cls, value: list[str]) -> list[str]:
        return _validate_tags(value)

    @model_validator(mode="before")
    @classmethod
    def _normalize_collections(cls, data: Any) -> Any:
        if not isinstance(data, Mapping):
            return data
        payload = dict(data)
        for field_name, label in (
            ("stages", "stage"),
            ("experiments", "experiment"),
            ("contrasts", "contrast"),
        ):
            if field_name in payload:
                payload[field_name] = _normalize_keyed(
                    payload[field_name],
                    label=label,
                )
        return payload

    @model_validator(mode="after")
    def _validate_structure(self) -> "PlanSpec":
        if not self.stages:
            raise ValueError("plan requires at least one stage")
        if not self.experiments:
            raise ValueError("plan requires at least one experiment")
        for stage_id, stage in self.stages.items():
            if not isinstance(stage_id, str) or not stage_id.strip():
                raise ValueError("stage ids must be non-empty strings")
            for dependency in stage.depends_on:
                if dependency == stage_id:
                    raise ValueError(f"stage {stage_id!r} cannot depend on itself")
                if dependency not in self.stages:
                    raise ValueError(
                        f"stage {stage_id!r} depends on unknown stage {dependency!r}"
                    )
            gate_ids: set[str] = set()
            for gate in stage.gates:
                if gate.id is None:
                    continue
                if gate.id in gate_ids:
                    raise ValueError(f"duplicate gate id in stage {stage_id!r}: {gate.id!r}")
                gate_ids.add(gate.id)
        _check_stage_cycles(self.stages)
        for experiment_id, experiment in self.experiments.items():
            if not isinstance(experiment_id, str) or not experiment_id.strip():
                raise ValueError("experiment ids must be non-empty strings")
            if experiment.stage not in self.stages:
                raise ValueError(
                    f"experiment {experiment_id!r} references unknown stage "
                    f"{experiment.stage!r}"
                )
            if experiment.run_id is not None:
                if not _RUN_ID_RE.fullmatch(experiment.run_id):
                    raise ValueError(
                        f"experiment {experiment_id!r} has invalid run_id "
                        f"{experiment.run_id!r}"
                    )
        for contrast_id, contrast in self.contrasts.items():
            if not isinstance(contrast_id, str) or not contrast_id.strip():
                raise ValueError("contrast ids must be non-empty strings")
            if contrast.baseline == contrast.candidate:
                raise ValueError(f"contrast {contrast_id!r} must compare two experiments")
        families: dict[str, str] = {}
        for contrast in self.contrasts.values():
            previous = families.get(contrast.family)
            if previous is not None and previous != contrast.correction:
                raise ValueError(
                    f"contrast family {contrast.family!r} mixes corrections "
                    f"{previous!r} and {contrast.correction!r}"
                )
            families[contrast.family] = contrast.correction
        return self


def _check_stage_cycles(stages: Mapping[str, StageSpec]) -> None:
    visiting: set[str] = set()
    visited: set[str] = set()

    def visit(stage_id: str) -> None:
        if stage_id in visited:
            return
        if stage_id in visiting:
            raise ValueError(f"stage dependency cycle involving {stage_id!r}")
        visiting.add(stage_id)
        for dependency in stages[stage_id].depends_on:
            visit(dependency)
        visiting.remove(stage_id)
        visited.add(stage_id)

    for stage_id in stages:
        visit(stage_id)


@dataclass(frozen=True)
class PlanExperiment:
    experiment_id: str
    base_id: str
    stage_id: str
    run_id: str
    spec: ExperimentSpec
    axis_values: Mapping[str, Any]


def _default_run_id(plan_id: str, experiment_id: str) -> str:
    raw = f"{plan_id}-{experiment_id}"
    cleaned = re.sub(r"[^A-Za-z0-9_.-]+", "-", raw)
    cleaned = re.sub(r"-+", "-", cleaned).strip(".-")
    if not cleaned:
        cleaned = "run"
    if not re.fullmatch(r"[A-Za-z0-9]", cleaned[0]):
        cleaned = f"run-{cleaned}"
    if len(cleaned) > 120:
        suffix = sha256_obj(raw).split(":", 1)[1][:12]
        cleaned = f"{cleaned[:96]}-{suffix}"
    if not _RUN_ID_RE.fullmatch(cleaned):
        raise SchemaError(f"Cannot derive a valid run_id from {raw!r}")
    return cleaned


def _render_axis_value(value: Any) -> str:
    if isinstance(value, str):
        return value
    try:
        return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    except (TypeError, ValueError) as exc:
        raise SchemaError(f"Axis values must be JSON serializable: {value!r}") from exc


def _set_axis_path(
    payload: dict[str, Any],
    path: str,
    value: Any,
) -> None:
    parts = [part for part in path.split(".") if part]
    if not parts or any(not part for part in path.split(".")):
        raise SchemaError(f"Invalid axis path: {path!r}")
    allowed = set(ExperimentSpec.model_fields) - {
        "stage",
        "run_id",
        "axes",
        "exclude",
    }
    root = parts[0]
    if root not in allowed:
        raise SchemaError(f"Unknown experiment axis path: {path!r}")
    if len(parts) == 1:
        payload[root] = value
        return
    if root not in _CONFIG_FIELDS:
        raise SchemaError(
            f"Axis path {path!r} must target a config mapping field "
            f"({', '.join(_CONFIG_FIELDS)})"
        )
    current = payload.get(root)
    if current is None:
        current = {}
        payload[root] = current
    if not isinstance(current, dict):
        raise SchemaError(f"Experiment field {root!r} must be a mapping for axis {path!r}")
    cursor = current
    for segment in parts[1:-1]:
        nested = cursor.get(segment)
        if nested is None:
            nested = {}
            cursor[segment] = nested
        if not isinstance(nested, dict):
            raise SchemaError(f"Axis path {path!r} crosses a non-mapping value")
        cursor = nested
    cursor[parts[-1]] = value


def _axis_excluded(
    excludes: Sequence[Mapping[str, Any]],
    combo: Mapping[str, Any],
) -> bool:
    for rule in excludes:
        if not rule:
            continue
        matches = True
        for key, expected in rule.items():
            if key not in combo:
                matches = False
                break
            if isinstance(expected, list):
                if combo[key] not in expected:
                    matches = False
                    break
            elif combo[key] != expected:
                matches = False
                break
        if matches:
            return True
    return False


def expand_plan_experiments(plan: PlanSpec) -> list[PlanExperiment]:
    """Expand experiment matrices and assign deterministic run ids."""
    expanded: list[PlanExperiment] = []
    for base_id, spec in plan.experiments.items():
        axes = spec.axes
        if not axes:
            run_id = spec.run_id or _default_run_id(plan.plan_id, base_id)
            expanded.append(
                PlanExperiment(
                    experiment_id=base_id,
                    base_id=base_id,
                    stage_id=spec.stage,
                    run_id=run_id,
                    spec=spec,
                    axis_values={},
                )
            )
            continue
        if spec.run_id is not None:
            raise SchemaError(
                f"Experiment {base_id!r} declares run_id together with matrix axes; "
                "remove run_id or expand explicit experiments"
            )
        for rule in spec.exclude:
            if not isinstance(rule, Mapping):
                raise SchemaError(f"Experiment {base_id!r} exclude entries must be mappings")
            unknown = sorted(set(rule) - set(axes))
            if unknown:
                raise SchemaError(
                    f"Experiment {base_id!r} exclude references unknown axis(es): {unknown}"
                )
        axis_names = sorted(axes)
        value_lists = [axes[name] for name in axis_names]
        for values in itertools.product(*value_lists):
            combo = dict(zip(axis_names, values))
            if _axis_excluded(spec.exclude, combo):
                continue
            rendered = ",".join(
                f"{name}={_render_axis_value(combo[name])}"
                for name in axis_names
            )
            experiment_id = f"{base_id}[{rendered}]"
            payload = spec.model_dump(
                exclude={"axes", "exclude"},
            )
            for name in axis_names:
                _set_axis_path(payload, name, combo[name])
            try:
                expanded_spec = ExperimentSpec.model_validate(payload)
            except ValidationError as exc:
                raise SchemaError(
                    f"Expanded experiment {experiment_id!r} is invalid: {exc}"
                ) from exc
            run_id = _default_run_id(plan.plan_id, experiment_id)
            expanded.append(
                PlanExperiment(
                    experiment_id=experiment_id,
                    base_id=base_id,
                    stage_id=expanded_spec.stage,
                    run_id=run_id,
                    spec=expanded_spec,
                    axis_values=dict(combo),
                )
            )
    return expanded


def _stage_ancestors(plan: PlanSpec) -> dict[str, set[str]]:
    ancestors: dict[str, set[str]] = {}

    def collect(stage_id: str) -> set[str]:
        if stage_id in ancestors:
            return ancestors[stage_id]
        result: set[str] = set()
        for dependency in plan.stages[stage_id].depends_on:
            result.add(dependency)
            result.update(collect(dependency))
        ancestors[stage_id] = result
        return result

    for stage_id in plan.stages:
        collect(stage_id)
    return ancestors


def validate_plan_references(plan: PlanSpec) -> None:
    """Validate expanded experiment and contrast/gate references."""
    expanded = expand_plan_experiments(plan)
    experiment_ids = {item.experiment_id for item in expanded}
    stage_by_experiment: dict[str, str] = {}
    for item in expanded:
        if item.experiment_id in stage_by_experiment:
            raise SchemaError(f"Duplicate expanded experiment id: {item.experiment_id!r}")
        stage_by_experiment[item.experiment_id] = item.stage_id
    for contrast_id, contrast in plan.contrasts.items():
        for role, experiment_id in (
            ("baseline", contrast.baseline),
            ("candidate", contrast.candidate),
        ):
            if experiment_id not in experiment_ids:
                raise SchemaError(
                    f"Contrast {contrast_id!r} references unknown {role} "
                    f"experiment {experiment_id!r}"
                )
    stages_by_experiment = {
        experiment_id: item.stage_id
        for experiment_id, item in (
            (entry.experiment_id, entry)
            for entry in expanded
        )
    }
    ancestors = _stage_ancestors(plan)
    for stage_id, stage in plan.stages.items():
        for gate in stage.gates:
            contrast = plan.contrasts.get(gate.contrast)
            if contrast is None:
                raise SchemaError(
                    f"Stage {stage_id!r} gate references unknown contrast "
                    f"{gate.contrast!r}"
                )
            family = contrast.family
            allowed_stages = {stage_id, *ancestors[stage_id]}
            for other_id, other in plan.contrasts.items():
                if other.family != family:
                    continue
                for experiment_id in (other.baseline, other.candidate):
                    experiment_stage = stages_by_experiment[experiment_id]
                    if experiment_stage not in allowed_stages:
                        raise SchemaError(
                            f"Stage {stage_id!r} gate on contrast {gate.contrast!r} "
                            f"requires family {family!r} experiments in this stage "
                            f"or its dependencies; {other_id!r} references "
                            f"{experiment_id!r} in stage {experiment_stage!r}"
                        )


def _read_plan_document(path: Path) -> dict[str, Any]:
    if not path.is_file():
        raise SchemaError(f"Plan file not found: {path}")
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as exc:
        raise SchemaError(f"Plan file is unreadable: {path}: {exc}") from exc
    try:
        if path.suffix.lower() == ".json":
            payload = json.loads(text)
        else:
            payload = yaml.safe_load(text)
    except (json.JSONDecodeError, yaml.YAMLError) as exc:
        raise SchemaError(f"Invalid plan document {path}: {exc}") from exc
    if payload is None:
        payload = {}
    if not isinstance(payload, Mapping):
        raise SchemaError("Plan document must decode to a mapping")
    return dict(payload)


def load_plan(source: str | Path | Mapping[str, Any]) -> PlanSpec:
    """Load and validate a YAML/JSON or mapping experiment plan."""
    if isinstance(source, Mapping):
        payload = dict(source)
    elif isinstance(source, (str, Path)):
        payload = _read_plan_document(Path(source))
    else:
        raise SchemaError(
            "Plan source must be a path or mapping, "
            f"got {type(source).__name__}"
        )
    try:
        plan = PlanSpec.model_validate(payload)
    except ValidationError as exc:
        raise SchemaError(f"Invalid plan: {exc}") from exc
    validate_plan_references(plan)
    return plan


__all__ = [
    "ContrastSpec",
    "ExperimentSpec",
    "GateSpec",
    "PLAN_SCHEMA_VERSION",
    "PlanExperiment",
    "PlanSpec",
    "PlanCorrection",
    "StageSpec",
    "StageStatus",
    "expand_plan_experiments",
    "load_plan",
    "validate_plan_references",
]
