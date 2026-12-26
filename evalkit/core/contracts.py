"""Pydantic v2 data-flow and manifest contracts for EvalKit core."""

from __future__ import annotations

import math
import re
from collections.abc import Mapping, Sequence
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from .errors import DigestMismatchError
from .hashing import sha256_obj

Status = Literal["ok", "partial", "failed", "timeout"]
Direction = Literal["maximize", "minimize"]
ClaimScope = Literal["exploratory", "development_reuse", "confirmatory"]
MissingPolicy = Literal["nan", "zero", "skip", "error"]
Aggregation = Literal["mean", "micro_f1", "macro_f1", "weighted_mean"]
EmptyPolicy = Literal["skipped", "zero", "one", "error"]
ZeroDenominatorPolicy = Literal["auto", "error", "zero", "one", "skipped"]

SCHEMA_VERSION = "1.0.0"
_DIGEST_RE = re.compile(r"^sha256:[0-9a-f]{64}$")


class _StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class _FrozenStrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class ArtifactRef(_FrozenStrictModel):
    artifact_id: str = Field(pattern=r"^[a-z0-9_.-]+$")
    version: str = Field(pattern=r"^\d+\.\d+\.\d+$")
    digest: str = Field(pattern=r"^sha256:[0-9a-f]{64}$")
    schema_version: str = SCHEMA_VERSION

    @model_validator(mode="before")
    @classmethod
    def _validate_digest_fail_closed(cls, data: Any) -> Any:
        if isinstance(data, dict) and "digest" in data:
            digest = data["digest"]
            if not isinstance(digest, str) or not _DIGEST_RE.fullmatch(digest):
                raise DigestMismatchError(
                    "ArtifactRef.digest must match 'sha256:<64 lowercase hex characters>'",
                    expected=None,
                    actual=digest if isinstance(digest, str) else repr(digest),
                )
        return data


class Sample(_StrictModel):
    sample_id: str
    input: dict[str, Any]
    reference: dict[str, Any] | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)


class SampleView(Mapping[str, Any]):
    """Read-only sample view supporting both attribute and mapping access."""

    def __init__(self, sample: Sample) -> None:
        self._sample = sample

    @property
    def sample_id(self) -> str:
        return self._sample.sample_id

    @property
    def input(self) -> dict[str, Any]:
        return self._sample.input

    @property
    def reference(self) -> dict[str, Any] | None:
        return self._sample.reference

    @property
    def metadata(self) -> dict[str, Any]:
        return self._sample.metadata

    def model_dump(self, *args: Any, **kwargs: Any) -> dict[str, Any]:
        return self._sample.model_dump(*args, **kwargs)

    def __getitem__(self, key: str) -> Any:
        if key in ("sample_id", "input", "reference", "metadata"):
            return getattr(self, key)
        raise KeyError(key)

    def __iter__(self):
        return iter(("sample_id", "input", "reference", "metadata"))

    def __len__(self) -> int:
        return 4


def _validate_resource_relative_path(value: str) -> str:
    if not value.strip():
        raise ValueError("Resource path must not be blank")
    if value.startswith("/") or re.match(r"^[A-Za-z]:[\\/]", value):
        raise ValueError("Resource path must be relative")
    parts = value.replace("\\", "/").split("/")
    if any(part in ("", ".", "..") for part in parts):
        raise ValueError(
            "Resource path must not contain empty, '.' or '..' segments"
        )
    return value


class ResourceFile(_FrozenStrictModel):
    """One file entry inside a directory resource set."""

    path: str = Field(min_length=1)
    digest: str = Field(pattern=r"^sha256:[0-9a-f]{64}$")

    @field_validator("path")
    @classmethod
    def _relative_path(cls, value: str) -> str:
        return _validate_resource_relative_path(value)

    @model_validator(mode="before")
    @classmethod
    def _validate_digest_fail_closed(cls, data: Any) -> Any:
        if isinstance(data, dict) and "digest" in data:
            digest = data["digest"]
            if not isinstance(digest, str) or not _DIGEST_RE.fullmatch(digest):
                raise DigestMismatchError(
                    "ResourceFile.digest must match 'sha256:<64 lowercase hex characters>'",
                    expected=None,
                    actual=digest if isinstance(digest, str) else repr(digest),
                )
        return data


class ResourceRef(_FrozenStrictModel):
    """Locked reference to an external file or directory-set resource."""

    resource_id: str = Field(pattern=r"^[a-z0-9_.-]+$")
    version: str = Field(min_length=1)
    path: str = Field(min_length=1)
    digest: str = Field(pattern=r"^sha256:[0-9a-f]{64}$")
    schema_version: str = SCHEMA_VERSION
    files: list[ResourceFile] | None = None

    @field_validator("version")
    @classmethod
    def _non_empty_version(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("ResourceRef.version must not be blank")
        return value

    @field_validator("path")
    @classmethod
    def _relative_path(cls, value: str) -> str:
        return _validate_resource_relative_path(value)

    @field_validator("files")
    @classmethod
    def _unique_resource_files(
        cls,
        value: list[ResourceFile] | None,
    ) -> list[ResourceFile] | None:
        if value is None:
            return None
        paths = [item.path for item in value]
        duplicates = sorted({path for path in paths if paths.count(path) > 1})
        if duplicates:
            raise ValueError(
                f"ResourceRef.files contains duplicate paths: {duplicates}"
            )
        return value

    @model_validator(mode="before")
    @classmethod
    def _validate_digest_fail_closed(cls, data: Any) -> Any:
        if isinstance(data, dict) and "digest" in data:
            digest = data["digest"]
            if not isinstance(digest, str) or not _DIGEST_RE.fullmatch(digest):
                raise DigestMismatchError(
                    "ResourceRef.digest must match 'sha256:<64 lowercase hex characters>'",
                    expected=None,
                    actual=digest if isinstance(digest, str) else repr(digest),
                )
        return data


class ExecutionRecord(_StrictModel):
    schema_version: str = SCHEMA_VERSION
    run_id: str
    sample_id: str
    test_ref: ArtifactRef
    sample_fingerprint: str | None = None
    status: Status
    prediction: dict[str, Any] = Field(default_factory=dict)
    trace_ref: str | None = None
    usage: dict[str, float] = Field(default_factory=dict)
    latency_ms: float | None = None
    error: dict[str, Any] | None = None


class EvaluationRecord(_StrictModel):
    schema_version: str = SCHEMA_VERSION
    sample_id: str
    dataset_ref: ArtifactRef
    execution_ref: ArtifactRef
    input: dict[str, Any]
    reference: dict[str, Any] | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)
    prediction: dict[str, Any]
    status: Status
    usage: dict[str, float] = Field(default_factory=dict)
    latency_ms: float | None = None


class MetricSpec(_FrozenStrictModel):
    metric_id: str
    version: str
    direction: Direction
    value_range: tuple[float, float] = (0.0, 1.0)
    missing_policy: MissingPolicy = "skip"
    aggregation: Aggregation = "mean"
    weight_key: str = "weight"
    empty_policy: EmptyPolicy = "skipped"
    zero_denominator_policy: ZeroDenominatorPolicy = "auto"

    @model_validator(mode="after")
    def _validate_value_range(self) -> "MetricSpec":
        low, high = self.value_range
        if not (math.isfinite(low) and math.isfinite(high)) or low > high:
            raise ValueError("value_range must be finite with low <= high")
        if not self.weight_key.strip():
            raise ValueError("weight_key must not be blank")
        return self


class MetricResult(_StrictModel):
    metric_ref: ArtifactRef
    sample_id: str
    status: Literal["ok", "skipped", "error"]
    score: float | None = None
    details: dict[str, Any] = Field(default_factory=dict)


class MetricReport(_StrictModel):
    metric_ref: ArtifactRef
    aggregation: Aggregation
    direction: Direction
    value: float | None = None
    status: Literal["ok", "skipped", "error"]
    sample_count: int = 0
    ok_count: int = 0
    skipped_count: int = 0
    error_count: int = 0
    aggregator_ref: ArtifactRef | None = None
    details: dict[str, Any] = Field(default_factory=dict)


class Report(_StrictModel):
    schema_version: str = SCHEMA_VERSION
    run_id: str
    benchmark_id: str
    metrics: list[MetricReport] = Field(default_factory=list)


class RunManifest(_FrozenStrictModel):
    run_id: str
    created_at: datetime
    seed: int
    benchmark_id: str
    dataset: ArtifactRef
    dataset_content_digest: str | None = None
    test: ArtifactRef
    target: ArtifactRef | None = None
    evaluators: list[ArtifactRef]
    metrics: list[ArtifactRef]
    target_fingerprint: str
    runtime_name: Literal["local", "mp", "slurm"]
    runtime_config_digest: str
    env_digest: str
    judge_config: dict[str, Any] | None = None
    dataset_config: dict[str, Any] | None = None
    target_config: dict[str, Any] | None = None
    resources: list[ResourceRef] = Field(default_factory=list)
    stage_id: str | None = None
    experiment_id: str | None = None
    family_id: str | None = None
    claim_scope: ClaimScope | None = None
    confirmatory_allowed: bool = False
    tags: list[str] = Field(default_factory=list)

    @field_validator(
        "stage_id",
        "experiment_id",
        "family_id",
        "claim_scope",
    )
    @classmethod
    def _non_blank_metadata(cls, value: str | None) -> str | None:
        if value is not None and not value.strip():
            raise ValueError("manifest metadata identifiers must not be blank")
        return value

    @model_validator(mode="after")
    def _validate_confirmatory_scope(self) -> "RunManifest":
        if self.confirmatory_allowed and self.claim_scope != "confirmatory":
            raise ValueError(
                "confirmatory_allowed=True requires claim_scope='confirmatory'"
            )
        return self

    @field_validator("tags")
    @classmethod
    def _valid_tags(cls, value: list[str]) -> list[str]:
        cleaned: list[str] = []
        seen: set[str] = set()
        for item in value:
            if not isinstance(item, str) or not item.strip():
                raise ValueError("manifest tags must be non-empty strings")
            if item in seen:
                raise ValueError(f"duplicate manifest tag: {item!r}")
            seen.add(item)
            cleaned.append(item)
        return cleaned


def sample_fingerprint(
    input: dict[str, Any],
    reference: dict[str, Any] | None,
) -> str:
    """Canonical digest of the content that determines a sample's execution."""
    return sha256_obj({"input": input, "reference": reference})


def dataset_content_digest(
    records: Sequence[Sample | EvaluationRecord],
) -> str:
    """Canonical digest over sample content persisted in manifests/evaluations."""
    items = [
        {
            "sample_id": record.sample_id,
            "input": record.input,
            "reference": record.reference,
            "metadata": record.metadata,
        }
        for record in sorted(records, key=lambda item: item.sample_id)
    ]
    return sha256_obj(items)


__all__ = [
    "Aggregation",
    "ArtifactRef",
    "Direction",
    "EmptyPolicy",
    "EvaluationRecord",
    "ExecutionRecord",
    "MetricReport",
    "MetricResult",
    "MetricSpec",
    "MissingPolicy",
    "Report",
    "ResourceFile",
    "ResourceRef",
    "RunManifest",
    "SCHEMA_VERSION",
    "Sample",
    "SampleView",
    "Status",
    "ZeroDenominatorPolicy",
    "ClaimScope",
    "dataset_content_digest",
    "sample_fingerprint",
]
