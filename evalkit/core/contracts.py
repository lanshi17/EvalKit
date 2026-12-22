"""Pydantic v2 data-flow and manifest contracts for EvalKit core."""

from __future__ import annotations

import math
import re
from collections.abc import Sequence
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from .errors import DigestMismatchError
from .hashing import sha256_obj

Status = Literal["ok", "partial", "failed", "timeout"]
Direction = Literal["maximize", "minimize"]
MissingPolicy = Literal["nan", "zero", "skip", "error"]
Aggregation = Literal["mean", "micro_f1", "macro_f1", "weighted_mean"]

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

    @model_validator(mode="after")
    def _validate_value_range(self) -> "MetricSpec":
        low, high = self.value_range
        if not (math.isfinite(low) and math.isfinite(high)) or low > high:
            raise ValueError("value_range must be finite with low <= high")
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
    "EvaluationRecord",
    "ExecutionRecord",
    "MetricReport",
    "MetricResult",
    "MetricSpec",
    "MissingPolicy",
    "Report",
    "RunManifest",
    "SCHEMA_VERSION",
    "Sample",
    "Status",
    "dataset_content_digest",
    "sample_fingerprint",
]
