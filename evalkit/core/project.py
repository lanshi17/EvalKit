"""Decoupled project configuration for CLI-driven EvalKit projects.

A project manifest keeps each concern in its own document and model: data
(dataset, dataset runtime config, locked resources), target (model adapter and
its runtime config), runtime (runner, concurrency, timeout, retries, seeds,
output directory) and scoring (evaluator, metrics, aggregator, judge config).
Section values may be a path to a YAML/JSON document or an inline mapping.
"""

from __future__ import annotations

import json
import re
from collections.abc import Mapping
from pathlib import Path
from typing import Any, Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

from .contracts import ResourceRef
from .errors import SchemaError
from .paths import project_variables

PROJECT_SCHEMA_VERSION = "1.0.0"
_PLACEHOLDER_RE = re.compile(r"\$\{([A-Z0-9_]+)\}")


class _FrozenStrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class DataSection(_FrozenStrictModel):
    """Data concern: what is evaluated and the resources it needs."""

    dataset: str = Field(min_length=1)
    version: str | None = None
    config: dict[str, Any] | None = None
    resources: list[ResourceRef] = Field(default_factory=list)

    @field_validator("resources")
    @classmethod
    def _unique_resource_ids(cls, value: list[ResourceRef]) -> list[ResourceRef]:
        ids = [ref.resource_id for ref in value]
        duplicates = sorted({item for item in ids if ids.count(item) > 1})
        if duplicates:
            raise ValueError(
                f"resources must have unique resource_id values: {duplicates}"
            )
        return value


class TargetSection(_FrozenStrictModel):
    """Target concern: the model/adapter under evaluation."""

    target: str | None = None
    version: str | None = None
    config: dict[str, Any] | None = None
    fingerprint: str | None = None


class RuntimeSection(_FrozenStrictModel):
    """Runtime concern: how the evaluation executes."""

    runtime: Literal["local", "mp"] = "local"
    concurrency: int = Field(default=1, ge=1)
    timeout_s: float | None = Field(default=None, gt=0)
    max_retries: int | None = Field(default=None, ge=0)
    retry_backoff_s: float | None = Field(default=None, ge=0)
    seeds: list[int] = Field(default_factory=lambda: [42])
    output_dir: str = Field(default=".evalkit/runs", min_length=1)

    @field_validator("seeds", mode="before")
    @classmethod
    def _seed_types(cls, value: Any) -> Any:
        if isinstance(value, (list, tuple)):
            for item in value:
                if isinstance(item, bool) or not isinstance(item, int):
                    raise ValueError("seed values must be integers")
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


class ScoringSection(_FrozenStrictModel):
    """Scoring concern: how predictions are judged."""

    evaluator: str = Field(min_length=1)
    evaluator_version: str | None = None
    metrics: list[str] = Field(default_factory=list)
    aggregator: str | None = None
    aggregator_version: str | None = None
    judge_config: dict[str, Any] | None = None

    @field_validator("metrics")
    @classmethod
    def _unique_metrics(cls, value: list[str]) -> list[str]:
        duplicates = sorted({item for item in value if value.count(item) > 1})
        if duplicates:
            raise ValueError(f"metrics must be unique: {duplicates}")
        return list(value)


class ProjectManifest(_FrozenStrictModel):
    """Project manifest whose concern entries are paths or inline mappings."""

    schema_version: str = PROJECT_SCHEMA_VERSION
    name: str = Field(min_length=1)
    benchmark_id: str = Field(default="project", min_length=1)
    mode: str = Field(default="e2e", min_length=1)
    plugin: str | None = None
    script: str | None = None
    test: str | None = None
    test_version: str | None = None
    data: str | dict[str, Any]
    target: str | dict[str, Any] | None = None
    runtime: str | dict[str, Any] | None = None
    scoring: str | dict[str, Any]


class ProjectConfig(_FrozenStrictModel):
    """Fully resolved project configuration with decoupled concern models."""

    schema_version: str = PROJECT_SCHEMA_VERSION
    name: str = Field(min_length=1)
    benchmark_id: str = Field(default="project", min_length=1)
    mode: str = Field(default="e2e", min_length=1)
    plugin: str | None = None
    script: str | None = None
    test: str | None = None
    test_version: str | None = None
    data: DataSection
    target: TargetSection = Field(default_factory=TargetSection)
    runtime: RuntimeSection = Field(default_factory=RuntimeSection)
    scoring: ScoringSection
    root: Path = Field(default_factory=Path.cwd, exclude=True)


def _read_document(path: Path) -> dict[str, Any]:
    if not path.is_file():
        raise SchemaError(f"Project config file not found: {path}")
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as exc:
        raise SchemaError(f"Project config file is unreadable: {path}: {exc}") from exc
    try:
        if path.suffix.lower() == ".json":
            payload = json.loads(text)
        else:
            payload = yaml.safe_load(text)
    except (json.JSONDecodeError, yaml.YAMLError) as exc:
        raise SchemaError(f"Invalid project config document {path}: {exc}") from exc
    if payload is None:
        payload = {}
    if not isinstance(payload, Mapping):
        raise SchemaError(f"Project config document must decode to a mapping: {path}")
    return dict(payload)


def _interpolate(value: Any, variables: Mapping[str, str]) -> Any:
    if isinstance(value, str):
        def replace(match: re.Match[str]) -> str:
            name = match.group(1)
            return variables.get(name, match.group(0))

        return _PLACEHOLDER_RE.sub(replace, value)
    if isinstance(value, Mapping):
        return {
            key: _interpolate(item, variables)
            for key, item in value.items()
        }
    if isinstance(value, list):
        return [_interpolate(item, variables) for item in value]
    if isinstance(value, tuple):
        return tuple(_interpolate(item, variables) for item in value)
    return value


def _resolve_section(
    raw: str | Mapping[str, Any] | None,
    model: type[_FrozenStrictModel],
    *,
    base_dir: Path,
    label: str,
    variables: Mapping[str, str],
) -> Any:
    if raw is None:
        payload: dict[str, Any] = {}
    elif isinstance(raw, str):
        rendered = _interpolate(raw, variables)
        payload = _read_document(base_dir / rendered)
    elif isinstance(raw, Mapping):
        payload = dict(raw)
    else:  # pragma: no cover - ProjectManifest already rejects other types
        raise SchemaError(f"{label} config must be a path or mapping")
    payload = _interpolate(payload, variables)
    try:
        return model.model_validate(payload)
    except ValidationError as exc:
        raise SchemaError(f"Invalid {label} config: {exc}") from exc


def load_project(
    source: str | Path | Mapping[str, Any],
) -> ProjectConfig:
    """Load a project manifest and resolve every decoupled concern section."""

    if isinstance(source, Mapping):
        manifest_payload = dict(source)
        base_dir = Path.cwd()
    elif isinstance(source, (str, Path)):
        path = Path(source)
        manifest_payload = _read_document(path)
        base_dir = path.resolve().parent
    else:
        raise SchemaError(
            "Project source must be a path or mapping, "
            f"got {type(source).__name__}"
        )
    variables = project_variables(base_dir)
    manifest_payload = _interpolate(manifest_payload, variables)
    try:
        manifest = ProjectManifest.model_validate(manifest_payload)
    except ValidationError as exc:
        raise SchemaError(f"Invalid project manifest: {exc}") from exc
    return ProjectConfig(
        schema_version=manifest.schema_version,
        name=manifest.name,
        benchmark_id=manifest.benchmark_id,
        mode=manifest.mode,
        plugin=manifest.plugin,
        script=manifest.script,
        test=manifest.test,
        test_version=manifest.test_version,
        data=_resolve_section(
            manifest.data,
            DataSection,
            base_dir=base_dir,
            label="data",
            variables=variables,
        ),
        target=_resolve_section(
            manifest.target,
            TargetSection,
            base_dir=base_dir,
            label="target",
            variables=variables,
        ),
        runtime=_resolve_section(
            manifest.runtime,
            RuntimeSection,
            base_dir=base_dir,
            label="runtime",
            variables=variables,
        ),
        scoring=_resolve_section(
            manifest.scoring,
            ScoringSection,
            base_dir=base_dir,
            label="scoring",
            variables=variables,
        ),
        root=base_dir,
    )


__all__ = [
    "DataSection",
    "PROJECT_SCHEMA_VERSION",
    "ProjectConfig",
    "ProjectManifest",
    "RuntimeSection",
    "ScoringSection",
    "TargetSection",
    "load_project",
]
