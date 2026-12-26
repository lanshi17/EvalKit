"""Persistent experiment ledger, zero-inference re-evaluation, and comparison."""

from __future__ import annotations

import hmac
import inspect
import json
import math
import os
import platform
import re
import shutil
import sys
import uuid
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

from pydantic import ValidationError

from .contracts import (
    ArtifactRef,
    ClaimScope,
    EvaluationRecord,
    ExecutionRecord,
    MetricSpec,
    MetricResult,
    Report,
    ResourceRef,
    RunManifest,
    Sample,
    dataset_content_digest,
    sample_fingerprint,
)
from .errors import (
    ArtifactNotFoundError,
    DigestMismatchError,
    EvalKitError,
    RegistryConflictError,
    SchemaError,
)
from .hashing import canonical_json, sha256_bytes, sha256_callable, sha256_file, sha256_obj
from .factories import call_factory, normalize_runtime_config
from .resources import resolve_resource, validate_resources
from .registry import (
    ComponentRecord,
    ComponentRegistry,
    default_registry,
    resolve_component,
)
from .report import (
    _aggregate_metric,
    _metric_spec,
    _normalize_aggregator_config,
    _select_aggregator,
    build_report,
)
from .runner import (
    LocalRunner,
    MultiprocessingRunner,
    Runner,
    _safe_name,
    _write_trace_jsonl,
    normalize_samples,
)
from .seeds import target_consumes_seed, test_consumes_seed
from .stats import (
    adjust_p_values,
    benjamini_hochberg,
    holm,
    paired_bootstrap,
    paired_t_test,
)
from .targets import resolve_target

_RUN_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]*$")
_RUN_FILES = (
    "manifest.json",
    "executions.jsonl",
    "evaluations.jsonl",
    "metrics.jsonl",
    "report.json",
)


class _RecordView(Mapping[str, Any]):
    """Read-only evaluation record view supporting attribute and mapping access."""

    def __init__(self, record: EvaluationRecord) -> None:
        self._record = record

    @property
    def sample_id(self) -> str:
        return self._record.sample_id

    @property
    def dataset_ref(self) -> ArtifactRef:
        return self._record.dataset_ref

    @property
    def execution_ref(self) -> ArtifactRef:
        return self._record.execution_ref

    @property
    def input(self) -> dict[str, Any]:
        return self._record.input

    @property
    def reference(self) -> dict[str, Any] | None:
        return self._record.reference

    @property
    def metadata(self) -> dict[str, Any]:
        return self._record.metadata

    @property
    def prediction(self) -> dict[str, Any]:
        return self._record.prediction

    @property
    def status(self) -> str:
        return self._record.status

    @property
    def usage(self) -> dict[str, float]:
        return self._record.usage

    @property
    def latency_ms(self) -> float | None:
        return self._record.latency_ms

    def model_dump(self, *args: Any, **kwargs: Any) -> dict[str, Any]:
        return self._record.model_dump(*args, **kwargs)

    def __getitem__(self, key: str) -> Any:
        if key in (
            "sample_id",
            "dataset_ref",
            "execution_ref",
            "input",
            "reference",
            "metadata",
            "prediction",
            "status",
            "usage",
            "latency_ms",
        ):
            return getattr(self, key)
        raise KeyError(key)

    def __iter__(self):
        return iter(
            (
                "sample_id",
                "dataset_ref",
                "execution_ref",
                "input",
                "reference",
                "metadata",
                "prediction",
                "status",
                "usage",
                "latency_ms",
            )
        )

    def __len__(self) -> int:
        return 10


def _atomic_write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.{uuid.uuid4().hex}.tmp")
    try:
        temporary.write_text(text, encoding="utf-8")
        os.replace(temporary, path)
    finally:
        if temporary.exists():
            temporary.unlink()


def _json_lines(models: Iterable[Any]) -> str:
    return "".join(
        canonical_json(model.model_dump(mode="json")) + "\n"
        for model in models
    )


def _environment_digest() -> str:
    return sha256_obj(
        {
            "python": platform.python_version(),
            "implementation": platform.python_implementation(),
            "platform": platform.platform(),
            "machine": platform.machine(),
        }
    )


def environment_digest() -> str:
    """Return the runtime-only environment digest recorded in manifests."""
    return _environment_digest()


def runtime_config_digest(
    runner: Runner,
    timeout_s: float | None = None,
) -> str:
    """Return the canonical runtime configuration digest for a runner."""
    return _runtime_config_digest(runner, timeout_s)


def compute_target_fingerprint(
    target: Any,
    *,
    target_ref: ArtifactRef | None = None,
) -> str:
    """Resolve the target fingerprint using the manifest precedence protocol."""
    return _target_fingerprint(target, target_ref=target_ref)


def _target_fingerprint(
    target: Any,
    *,
    target_ref: ArtifactRef | None = None,
) -> str:
    if isinstance(target, ArtifactRef):
        return target.digest
    if callable(target):
        ref = getattr(target, "__evalkit_ref__", None)
        if isinstance(ref, ArtifactRef):
            return ref.digest
    explicit = getattr(target, "__evalkit_fingerprint__", None)
    if explicit is not None:
        if not isinstance(explicit, str) or not explicit.strip():
            raise SchemaError(
                "target.__evalkit_fingerprint__ must be a non-empty string"
            )
        return explicit if explicit.startswith("sha256:") else sha256_obj(explicit)
    fingerprint = getattr(target, "fingerprint", None)
    if isinstance(fingerprint, str):
        return fingerprint if fingerprint.startswith("sha256:") else sha256_obj(fingerprint)
    if target_ref is not None:
        return target_ref.digest
    if callable(target):
        try:
            return sha256_callable(target)
        except EvalKitError:
            pass
    try:
        return sha256_obj(target)
    except EvalKitError as exc:
        raise SchemaError(
            f"Target of type {type(target).__name__} cannot be fingerprinted "
            "deterministically; define __evalkit_fingerprint__ or pass "
            "target_fingerprint explicitly"
        ) from exc


def _same_ref(left: ArtifactRef, right: ArtifactRef) -> bool:
    return (
        left.artifact_id == right.artifact_id
        and left.version == right.version
        and hmac.compare_digest(left.digest, right.digest)
    )


def _manifest_identity(manifest: RunManifest) -> str:
    return canonical_json(manifest.model_dump(mode="json", exclude={"created_at"}))


def manifest_difference_fields(
    existing: RunManifest,
    candidate: RunManifest,
) -> list[str]:
    """Return sorted manifest field names that differ (ignoring created_at)."""
    left = existing.model_dump(mode="json", exclude={"created_at"})
    right = candidate.model_dump(mode="json", exclude={"created_at"})
    return sorted(
        key
        for key in set(left) | set(right)
        if left.get(key) != right.get(key)
    )


def _runtime_config_digest(
    runner: Runner,
    timeout_s: float | None,
) -> str:
    effective_timeout = runner.timeout_s if timeout_s is None else timeout_s
    payload: dict[str, Any] = {
        "runtime_name": runner.runtime_name,
        "concurrency": runner.concurrency,
        "timeout_s": effective_timeout,
    }
    max_retries = getattr(runner, "max_retries", 0)
    retry_backoff_s = getattr(runner, "retry_backoff_s", 0.0)
    if max_retries:
        payload["max_retries"] = max_retries
    if retry_backoff_s:
        payload["retry_backoff_s"] = retry_backoff_s
    return sha256_obj(payload)


class MetricComparison(Mapping[str, Any]):
    def __init__(
        self,
        *,
        metric_id: str,
        version: str,
        mean: float | None,
        std: float,
        ok_count: int,
        skipped_count: int,
        error_count: int,
        per_run: dict[str, dict[str, Any]],
        run_count: int,
        ci95_low: float | None = None,
        ci95_high: float | None = None,
        aggregation: str = "mean",
        direction: str = "maximize",
        paired: dict[str, Any] | None = None,
    ) -> None:
        self.metric_id = metric_id
        self.version = version
        self.mean = mean
        self.std = std
        self.ok_count = ok_count
        self.skipped_count = skipped_count
        self.error_count = error_count
        self.per_run = per_run
        self.run_count = run_count
        self.ci95_low = ci95_low
        self.ci95_high = ci95_high
        self.aggregation = aggregation
        self.direction = direction
        self.paired = paired
        self._fields = (
            "metric_id",
            "version",
            "mean",
            "std",
            "ok_count",
            "skipped_count",
            "error_count",
            "per_run",
            "run_count",
            "ci95_low",
            "ci95_high",
            "aggregation",
            "direction",
            "paired",
        )

    def as_dict(self) -> dict[str, Any]:
        return {
            "metric_id": self.metric_id,
            "version": self.version,
            "mean": self.mean,
            "std": self.std,
            "ok_count": self.ok_count,
            "skipped_count": self.skipped_count,
            "error_count": self.error_count,
            "per_run": self.per_run,
            "run_count": self.run_count,
            "ci95_low": self.ci95_low,
            "ci95_high": self.ci95_high,
            "aggregation": self.aggregation,
            "direction": self.direction,
            "paired": self.paired,
        }

    def __getitem__(self, key: str) -> Any:
        if key in self._fields:
            return getattr(self, key)
        raise KeyError(key)

    def __iter__(self):
        return iter(self._fields)

    def __len__(self) -> int:
        return len(self._fields)


class ComparisonResult(Mapping[str, Any]):
    def __init__(
        self,
        run_ids: Sequence[str],
        metrics: dict[str, MetricComparison],
        family: dict[str, Any] | None = None,
    ) -> None:
        self.run_ids = list(run_ids)
        self.metrics = metrics
        self.family = family

    @property
    def mean(self) -> float | None:
        if len(self.metrics) == 1:
            return next(iter(self.metrics.values())).mean
        return None

    @property
    def std(self) -> float:
        if len(self.metrics) == 1:
            return next(iter(self.metrics.values())).std
        return 0.0

    @property
    def ok_count(self) -> int:
        return sum(item.ok_count for item in self.metrics.values())

    @property
    def skipped_count(self) -> int:
        return sum(item.skipped_count for item in self.metrics.values())

    @property
    def error_count(self) -> int:
        return sum(item.error_count for item in self.metrics.values())

    @property
    def ci95_low(self) -> float | None:
        if len(self.metrics) == 1:
            return next(iter(self.metrics.values())).ci95_low
        return None

    @property
    def ci95_high(self) -> float | None:
        if len(self.metrics) == 1:
            return next(iter(self.metrics.values())).ci95_high
        return None

    def as_dict(self) -> dict[str, Any]:
        return {
            "run_ids": list(self.run_ids),
            "metrics": {key: value.as_dict() for key, value in self.metrics.items()},
            "mean": self.mean,
            "std": self.std,
            "ok_count": self.ok_count,
            "skipped_count": self.skipped_count,
            "error_count": self.error_count,
            "ci95_low": self.ci95_low,
            "ci95_high": self.ci95_high,
            "family": self.family,
        }

    def __getitem__(self, key: str) -> Any:
        if key in (
            "run_ids",
            "metrics",
            "mean",
            "std",
            "ok_count",
            "skipped_count",
            "error_count",
            "ci95_low",
            "ci95_high",
            "family",
        ):
            return getattr(self, key)
        if key in self.metrics:
            return self.metrics[key]
        matches = [
            item
            for item in self.metrics.values()
            if item.metric_id == key
        ]
        if len(matches) == 1:
            return matches[0]
        if len(matches) > 1:
            raise KeyError(f"Ambiguous metric id across versions: {key!r}")
        raise KeyError(key)

    def __iter__(self):
        return iter(
            (
                "run_ids",
                "metrics",
                "mean",
                "std",
                "ok_count",
                "skipped_count",
                "error_count",
                "ci95_low",
                "ci95_high",
                "family",
            )
        )

    def __len__(self) -> int:
        return 10


def _population_std(values: Sequence[float]) -> float:
    if len(values) <= 1:
        return 0.0
    mean = math.fsum(values) / len(values)
    variance = math.fsum((value - mean) ** 2 for value in values) / len(values)
    return math.sqrt(variance)


_T95_TABLE: tuple[float, ...] = (
    12.706204736,
    4.302652730,
    3.182446305,
    2.776445105,
    2.570581836,
    2.446911851,
    2.364624251,
    2.306004135,
    2.262157163,
    2.228138852,
    2.200985160,
    2.178812830,
    2.160368656,
    2.144786688,
    2.131449546,
    2.119905299,
    2.109815578,
    2.100922040,
    2.093024054,
    2.085963447,
    2.079613845,
    2.073873068,
    2.068657610,
    2.063898562,
    2.059538553,
    2.055529439,
    2.051830516,
    2.048407142,
    2.045229642,
    2.042272456,
)


def _t_critical_95(df: int) -> float:
    if df < 1:
        raise SchemaError("degrees of freedom must be positive")
    if df <= len(_T95_TABLE):
        return _T95_TABLE[df - 1]
    # First-order Cornish-Fisher expansion for t_{0.975, df}.
    return 1.959963985 + 2.3718 / df


def _ci95(values: Sequence[float], mean: float | None) -> tuple[float | None, float | None]:
    if mean is None or len(values) < 2:
        return None, None
    count = len(values)
    variance = math.fsum((value - mean) ** 2 for value in values) / (count - 1)
    sample_std = math.sqrt(variance)
    margin = _t_critical_95(count - 1) * sample_std / math.sqrt(count)
    return mean - margin, mean + margin


def _mean(values: Sequence[float]) -> float:
    return math.fsum(values) / len(values)


def _normalize_correction(correction: Any) -> str:
    normalized = str(correction or "holm").strip().lower()
    if normalized not in ("holm", "bh", "benjamini_hochberg", "fdr", "none", "raw", "identity"):
        raise SchemaError(f"Unknown p-value correction method: {correction!r}")
    if normalized in ("raw", "identity"):
        return "none"
    if normalized in ("benjamini_hochberg", "fdr"):
        return "bh"
    return normalized


def _normalize_contrasts(
    contrasts: Any,
    run_ids: Sequence[str],
    *,
    family: str | None,
) -> list[dict[str, str]]:
    known = list(run_ids)
    if contrasts is None:
        if family is None:
            return []
        if len(known) < 2:
            raise SchemaError("family comparison requires at least two runs or explicit contrasts")
        return [
            {
                "id": f"{known[0]}_vs_{candidate}",
                "baseline": known[0],
                "candidate": candidate,
            }
            for candidate in known[1:]
        ]
    raw_items: list[tuple[str | None, Any]] = []
    if isinstance(contrasts, Mapping):
        raw_items = [(str(key), value) for key, value in contrasts.items()]
    elif isinstance(contrasts, Sequence) and not isinstance(contrasts, (str, bytes)):
        raw_items = [(None, item) for item in contrasts]
    else:
        raise SchemaError("contrasts must be a mapping or sequence")
    normalized: list[dict[str, str]] = []
    seen: set[str] = set()
    for explicit_id, item in raw_items:
        baseline: Any = None
        candidate: Any = None
        contrast_id = explicit_id
        if isinstance(item, Mapping):
            baseline = item.get("baseline")
            candidate = item.get("candidate")
            if contrast_id is None:
                contrast_id = item.get("id")
        elif isinstance(item, (list, tuple)) and len(item) == 2:
            baseline, candidate = item
        elif isinstance(item, (list, tuple)) and len(item) == 3:
            if contrast_id is None:
                contrast_id = item[0]
            baseline, candidate = item[1], item[2]
        elif isinstance(item, str):
            text = item.strip()
            if "=" in text and ":" in text.split("=", 1)[0]:
                pass
            if "=" in text:
                left, right = text.split("=", 1)
                if ":" in left:
                    contrast_id = left
                    text = right
                else:
                    contrast_id = left
                    text = right
            if ":" not in text:
                raise SchemaError(f"Invalid contrast string: {item!r}")
            baseline, candidate = text.split(":", 1)
        else:
            raise SchemaError(f"Unsupported contrast declaration: {item!r}")
        if not isinstance(baseline, str) or not isinstance(candidate, str):
            raise SchemaError("contrast baseline and candidate must be run_id strings")
        if baseline not in known or candidate not in known:
            raise SchemaError(
                f"Contrast references unknown run_id(s): {baseline!r}, {candidate!r}"
            )
        if baseline == candidate:
            raise SchemaError(f"Contrast baseline and candidate must differ: {baseline!r}")
        if contrast_id is None:
            contrast_id = f"{baseline}_vs_{candidate}"
        contrast_id = str(contrast_id)
        if not contrast_id.strip():
            raise SchemaError("contrast id must not be blank")
        if contrast_id in seen:
            raise SchemaError(f"Duplicate contrast id: {contrast_id!r}")
        seen.add(contrast_id)
        normalized.append(
            {
                "id": contrast_id,
                "baseline": baseline,
                "candidate": candidate,
            }
        )
    if not normalized:
        raise SchemaError("contrasts must not be empty")
    return normalized


def _run_sample_fingerprints(
    run_id: str,
    evaluations: Sequence[EvaluationRecord],
    executions: Sequence[ExecutionRecord] | None,
) -> dict[str, str]:
    fingerprints: dict[str, str] = {}
    for record in evaluations:
        fingerprints[record.sample_id] = sample_fingerprint(
            record.input,
            record.reference,
        )
    for light in executions or ():
        lightweight = light.sample_fingerprint
        if lightweight is None:
            continue
        evaluation_fp = fingerprints.get(light.sample_id)
        if evaluation_fp is not None and not hmac.compare_digest(
            evaluation_fp,
            lightweight,
        ):
            raise DigestMismatchError(
                f"ExecutionRecord sample_fingerprint for {light.sample_id!r} in "
                f"run {run_id!r} does not match its EvaluationRecord content",
                expected=evaluation_fp,
                actual=lightweight,
            )
        fingerprints[light.sample_id] = lightweight
    return fingerprints


def _dataset_digest(
    run_id: str,
    evaluations: Sequence[EvaluationRecord],
    manifests_by_run: Mapping[str, RunManifest] | None,
) -> str | None:
    if manifests_by_run is not None and run_id in manifests_by_run:
        manifest = manifests_by_run[run_id]
        if manifest.dataset_content_digest is not None:
            return manifest.dataset_content_digest
    if evaluations:
        return dataset_content_digest(evaluations)
    return None


def _paired_metric_stats(
    *,
    baseline_run: str,
    candidate_run: str,
    baseline_results: Sequence[MetricResult],
    candidate_results: Sequence[MetricResult],
    evaluations_by_run: Mapping[str, Sequence[EvaluationRecord]],
    executions_by_run: Mapping[str, Sequence[ExecutionRecord]] | None,
    manifests_by_run: Mapping[str, RunManifest] | None,
    baseline_value: float | None,
    candidate_value: float | None,
    bootstrap_resamples: int,
    bootstrap_seed: int,
) -> dict[str, Any]:
    baseline_by_sample: dict[str, MetricResult] = {}
    for result in baseline_results:
        if result.sample_id in baseline_by_sample:
            raise SchemaError(
                f"Duplicate MetricResult for sample {result.sample_id!r} in run {baseline_run!r}"
            )
        baseline_by_sample[result.sample_id] = result
    candidate_by_sample: dict[str, MetricResult] = {}
    for result in candidate_results:
        if result.sample_id in candidate_by_sample:
            raise SchemaError(
                f"Duplicate MetricResult for sample {result.sample_id!r} in run {candidate_run!r}"
            )
        candidate_by_sample[result.sample_id] = result

    baseline_evaluations = list(evaluations_by_run.get(baseline_run, ()))
    candidate_evaluations = list(evaluations_by_run.get(candidate_run, ()))
    baseline_samples = {record.sample_id for record in baseline_evaluations}
    candidate_samples = {record.sample_id for record in candidate_evaluations}
    baseline_fingerprints = _run_sample_fingerprints(
        baseline_run,
        baseline_evaluations,
        executions_by_run.get(baseline_run) if executions_by_run is not None else None,
    )
    candidate_fingerprints = _run_sample_fingerprints(
        candidate_run,
        candidate_evaluations,
        executions_by_run.get(candidate_run) if executions_by_run is not None else None,
    )
    common_dataset_samples = sorted(baseline_samples & candidate_samples)
    mismatches = [
        sample_id
        for sample_id in common_dataset_samples
        if not hmac.compare_digest(
            baseline_fingerprints.get(sample_id, ""),
            candidate_fingerprints.get(sample_id, ""),
        )
    ]
    if mismatches:
        raise DigestMismatchError(
            "Paired sample fingerprints differ between "
            f"{baseline_run!r} and {candidate_run!r} for sample(s): {mismatches}",
            expected=baseline_fingerprints.get(mismatches[0]),
            actual=candidate_fingerprints.get(mismatches[0]),
        )

    def ok_scores(by_sample: Mapping[str, MetricResult]) -> dict[str, float]:
        scores: dict[str, float] = {}
        for sample_id, result in by_sample.items():
            if result.status != "ok" or result.score is None:
                continue
            score = float(result.score)
            if math.isfinite(score):
                scores[sample_id] = score
        return scores

    baseline_ok = ok_scores(baseline_by_sample)
    candidate_ok = ok_scores(candidate_by_sample)
    paired_sample_ids = sorted(set(baseline_ok) & set(candidate_ok))
    diffs = [
        candidate_ok[sample_id] - baseline_ok[sample_id]
        for sample_id in paired_sample_ids
    ]
    mean_diff = _mean(diffs) if diffs else None
    std = _population_std(diffs) if diffs else 0.0
    ci_low, ci_high = _ci95(diffs, mean_diff)
    t_test = paired_t_test(diffs)
    bootstrap = paired_bootstrap(
        diffs,
        resamples=bootstrap_resamples,
        seed=bootstrap_seed,
    )
    baseline_digest = _dataset_digest(
        baseline_run,
        baseline_evaluations,
        manifests_by_run,
    )
    candidate_digest = _dataset_digest(
        candidate_run,
        candidate_evaluations,
        manifests_by_run,
    )
    dataset_consistent = baseline_digest == candidate_digest
    return {
        "baseline_run_id": baseline_run,
        "candidate_run_id": candidate_run,
        "definition": "candidate - baseline",
        "n": len(diffs),
        "sample_ids": paired_sample_ids,
        "mean_diff": mean_diff,
        "std": std,
        "ci95_low": ci_low,
        "ci95_high": ci_high,
        "p_value": t_test.get("p_value"),
        "t_stat": t_test.get("t_stat"),
        "df": t_test.get("df"),
        "test": t_test.get("method"),
        "t_test": t_test,
        "bootstrap": bootstrap,
        "baseline_value": baseline_value,
        "candidate_value": candidate_value,
        "missing": {
            "dataset_in_baseline": sorted(candidate_samples - baseline_samples),
            "dataset_in_candidate": sorted(baseline_samples - candidate_samples),
            "metric_in_baseline": sorted(set(candidate_ok) - set(baseline_ok)),
            "metric_in_candidate": sorted(set(baseline_ok) - set(candidate_ok)),
        },
        "dataset": {
            "consistent": dataset_consistent,
            "content_digests": {
                baseline_run: baseline_digest,
                candidate_run: candidate_digest,
            },
            "fingerprints_match": True,
            "fingerprint_mismatches": [],
        },
        "error_counts": {
            baseline_run: sum(
                1 for result in baseline_results if result.status == "error"
            ),
            candidate_run: sum(
                1 for result in candidate_results if result.status == "error"
            ),
        },
    }


def _apply_family_correction(
    entries: list[dict[str, Any]],
    *,
    method: str,
) -> None:
    indices = [
        index
        for index, entry in enumerate(entries)
        if entry.get("p_value") is not None
    ]
    raw_values = [float(entries[index]["p_value"]) for index in indices]
    holm_values = holm(raw_values)
    bh_values = benjamini_hochberg(raw_values)
    ahead_values = adjust_p_values(raw_values, method=method)
    for position, index in enumerate(indices):
        entries[index]["p_holm"] = holm_values[position]
        entries[index]["p_bh"] = bh_values[position]
        entries[index]["p_adjusted"] = ahead_values[position]
        entries[index]["significant"] = ahead_values[position] <= 0.05


def _build_comparison(
    run_ids: Sequence[str],
    results_by_run: Mapping[str, Sequence[MetricResult]],
    *,
    evaluations_by_run: Mapping[str, Sequence[EvaluationRecord]] | None = None,
    executions_by_run: Mapping[str, Sequence[ExecutionRecord]] | None = None,
    manifests_by_run: Mapping[str, RunManifest] | None = None,
    registry: ComponentRegistry | None = None,
    strict_lock: bool = False,
    aggregator: Any = None,
    aggregators: Any = None,
    family: str | None = None,
    contrasts: Any = None,
    correction: str = "holm",
    bootstrap_resamples: int = 2000,
    bootstrap_seed: int = 42,
    metrics: Sequence[str] | None = None,
) -> ComparisonResult:
    active_correction = _normalize_correction(correction)
    if isinstance(bootstrap_resamples, bool) or not isinstance(bootstrap_resamples, int) or bootstrap_resamples < 1:
        raise SchemaError("bootstrap_resamples must be a positive integer")
    if isinstance(bootstrap_seed, bool) or not isinstance(bootstrap_seed, int):
        raise SchemaError("bootstrap_seed must be an integer")
    family_id = str(family).strip() if family is not None else None
    if family_id is not None and not family_id:
        raise SchemaError("family must be a non-empty string or None")
    contrast_specs = _normalize_contrasts(contrasts, run_ids, family=family_id)
    if family_id is None and contrast_specs:
        family_id = "default"

    grouped: dict[tuple[str, str], list[tuple[str, MetricResult]]] = {}
    versions_by_id: dict[str, set[str]] = {}
    digests_by_group: dict[tuple[str, str], str] = {}
    refs_by_group: dict[tuple[str, str], ArtifactRef] = {}
    for run_id in run_ids:
        for result in results_by_run.get(run_id, ()):
            ref = result.metric_ref
            group_key = (ref.artifact_id, ref.version)
            previous = digests_by_group.get(group_key)
            if previous is not None and not hmac.compare_digest(previous, ref.digest):
                raise DigestMismatchError(
                    f"Metric {ref.artifact_id}@{ref.version} has conflicting digests "
                    f"across persisted results: expected {previous}, got {ref.digest}",
                    expected=previous,
                    actual=ref.digest,
                )
            digests_by_group[group_key] = ref.digest
            refs_by_group[group_key] = ref
            grouped.setdefault(group_key, []).append((run_id, result))
            versions_by_id.setdefault(ref.artifact_id, set()).add(ref.version)

    if metrics is not None:
        requested = [str(item) for item in metrics]
        known = set()
        for (metric_id, version) in grouped:
            known.add(metric_id)
            known.add(f"{metric_id}@{version}")
        unknown = sorted(set(requested) - known)
        if unknown:
            raise SchemaError(f"Unknown metrics requested for comparison: {unknown}")
        grouped = {
            key: value
            for key, value in grouped.items()
            if key[0] in requested or f"{key[0]}@{key[1]}" in requested
        }

    default_agg, overrides = _normalize_aggregator_config(
        aggregator,
        aggregators,
        registry=registry,
        strict_lock=strict_lock,
    )
    if overrides and refs_by_group:
        known_keys: set[str] = set()
        for ref in refs_by_group.values():
            known_keys.add(ref.artifact_id)
            known_keys.add(f"{ref.artifact_id}@{ref.version}")
        unknown_override_keys = sorted(set(overrides) - known_keys)
        if unknown_override_keys:
            raise SchemaError(
                f"Unknown metrics in aggregators mapping: {unknown_override_keys}"
            )

    evaluations_lookup: Mapping[str, Sequence[EvaluationRecord]] = (
        evaluations_by_run if evaluations_by_run is not None else {}
    )
    metric_comparisons: dict[str, MetricComparison] = {}
    metric_keys_by_group: dict[tuple[str, str], str] = {}
    paired_cache: dict[tuple[tuple[str, str], str, str], dict[str, Any]] = {}
    for (metric_id, version), entries in grouped.items():
        ref = refs_by_group[(metric_id, version)]
        spec = _metric_spec(ref, registry=registry, strict_lock=strict_lock)
        custom = _select_aggregator(
            ref,
            default=default_agg,
            overrides=overrides,
        )
        per_run: dict[str, dict[str, Any]] = {}
        seed_means: list[float] = []
        total_ok = 0
        total_skipped = 0
        total_error = 0
        for run_id in run_ids:
            run_results = [
                result
                for entry_run_id, result in entries
                if entry_run_id == run_id
            ]
            evaluations_by_sample = (
                {
                    record.sample_id: record
                    for record in evaluations_lookup.get(run_id, ())
                }
                if evaluations_by_run is not None
                else None
            )
            scores = [
                float(result.score)  # type: ignore[arg-type]
                for result in run_results
                if result.status == "ok"
                and result.score is not None
                and math.isfinite(float(result.score))
            ]
            run_report = _aggregate_metric(
                ref=ref,
                spec=spec,
                results=run_results,
                custom=custom,
                evaluations_by_sample=evaluations_by_sample,
            )
            run_value = run_report.value if run_report.status == "ok" else None
            per_run[run_id] = {
                "mean": run_value,
                "status": run_report.status,
                "aggregation": spec.aggregation,
                "std": _population_std(scores),
                "ok_count": run_report.ok_count,
                "skipped_count": run_report.skipped_count,
                "error_count": run_report.error_count,
                "scores": scores,
                "details": run_report.details,
                "aggregator_ref": (
                    run_report.aggregator_ref.model_dump(mode="json")
                    if run_report.aggregator_ref is not None
                    else None
                ),
            }
            total_ok += run_report.ok_count
            total_skipped += run_report.skipped_count
            total_error += run_report.error_count
            if run_value is not None:
                seed_means.append(run_value)

        if len(run_ids) > 1:
            mean = _mean(seed_means) if seed_means else None
            std = _population_std(seed_means)
            interval_values = seed_means
        elif seed_means:
            mean = seed_means[0]
            scores = per_run[run_ids[0]]["scores"]
            std = _population_std(scores)
            interval_values = scores
        else:
            mean = None
            std = 0.0
            interval_values = []
        ci95_low, ci95_high = _ci95(interval_values, mean)
        paired: dict[str, Any] | None = None
        if len(run_ids) == 2:
            baseline_run, candidate_run = run_ids
            baseline_results = [
                result
                for entry_run_id, result in entries
                if entry_run_id == baseline_run
            ]
            candidate_results = [
                result
                for entry_run_id, result in entries
                if entry_run_id == candidate_run
            ]
            paired = _paired_metric_stats(
                baseline_run=baseline_run,
                candidate_run=candidate_run,
                baseline_results=baseline_results,
                candidate_results=candidate_results,
                evaluations_by_run=evaluations_lookup,
                executions_by_run=executions_by_run,
                manifests_by_run=manifests_by_run,
                baseline_value=per_run[baseline_run]["mean"],
                candidate_value=per_run[candidate_run]["mean"],
                bootstrap_resamples=bootstrap_resamples,
                bootstrap_seed=bootstrap_seed,
            )
            paired_cache[((metric_id, version), baseline_run, candidate_run)] = paired
        key = (
            metric_id
            if len(versions_by_id.get(metric_id, ())) == 1
            else f"{metric_id}@{version}"
        )
        metric_keys_by_group[(metric_id, version)] = key
        metric_comparisons[key] = MetricComparison(
            metric_id=metric_id,
            version=version,
            mean=mean,
            std=std,
            ok_count=total_ok,
            skipped_count=total_skipped,
            error_count=total_error,
            per_run=per_run,
            run_count=len(run_ids),
            ci95_low=ci95_low,
            ci95_high=ci95_high,
            aggregation=spec.aggregation,
            direction=spec.direction,
            paired=paired,
        )

    family_payload: dict[str, Any] | None = None
    if contrast_specs:
        family_tests: list[dict[str, Any]] = []
        for contrast in contrast_specs:
            baseline_run = contrast["baseline"]
            candidate_run = contrast["candidate"]
            for (metric_id, version), entries in grouped.items():
                key = metric_keys_by_group[(metric_id, version)]
                cache_key = ((metric_id, version), baseline_run, candidate_run)
                stats = paired_cache.get(cache_key)
                if stats is None:
                    baseline_results = [
                        result
                        for entry_run_id, result in entries
                        if entry_run_id == baseline_run
                    ]
                    candidate_results = [
                        result
                        for entry_run_id, result in entries
                        if entry_run_id == candidate_run
                    ]
                    comparison = metric_comparisons[key]
                    stats = _paired_metric_stats(
                        baseline_run=baseline_run,
                        candidate_run=candidate_run,
                        baseline_results=baseline_results,
                        candidate_results=candidate_results,
                        evaluations_by_run=evaluations_lookup,
                        executions_by_run=executions_by_run,
                        manifests_by_run=manifests_by_run,
                        baseline_value=comparison.per_run.get(baseline_run, {}).get("mean"),
                        candidate_value=comparison.per_run.get(candidate_run, {}).get("mean"),
                        bootstrap_resamples=bootstrap_resamples,
                        bootstrap_seed=bootstrap_seed,
                    )
                    paired_cache[cache_key] = stats
                family_tests.append(
                    {
                        "contrast": contrast["id"],
                        "metric": key,
                        "metric_id": metric_id,
                        "version": version,
                        "baseline_run_id": baseline_run,
                        "candidate_run_id": candidate_run,
                        "p_value": stats["p_value"],
                        "p_holm": None,
                        "p_bh": None,
                        "p_adjusted": None,
                        "significant": None,
                        "paired": stats,
                    }
                )
        _apply_family_correction(family_tests, method=active_correction)
        family_payload = {
            "family_id": family_id or "default",
            "correction": active_correction,
            "alpha": 0.05,
            "size": len(family_tests),
            "contrasts": contrast_specs,
            "tests": family_tests,
        }
    return ComparisonResult(run_ids, metric_comparisons, family=family_payload)


class ExperimentLedger:
    """Local filesystem ledger storing run manifests, records, and results."""

    def __init__(
        self,
        root: str | Path = ".evalkit/runs",
        *,
        base_dir: str | Path | None = None,
        runs_dir: str | Path | None = None,
    ) -> None:
        supplied = [
            value
            for value in (root, base_dir, runs_dir)
            if value is not None
        ]
        if base_dir is not None and runs_dir is not None:
            if Path(base_dir) != Path(runs_dir):
                raise SchemaError("base_dir and runs_dir disagree")
        if base_dir is not None:
            chosen = base_dir
        elif runs_dir is not None:
            chosen = runs_dir
        else:
            chosen = root
        if not supplied:
            chosen = ".evalkit/runs"
        self.root = Path(chosen)
        self.base_dir = self.root
        self.runs_dir = self.root
        self._integrity_results: dict[str, bool] = {}

    def _validate_run_id(self, run_id: str) -> str:
        if not isinstance(run_id, str) or not _RUN_ID_RE.fullmatch(run_id):
            raise SchemaError(f"Invalid run_id: {run_id!r}")
        return run_id

    def run_dir(self, run_id: str) -> Path:
        return self.root / self._validate_run_id(run_id)

    def exists(self, run_id: str) -> bool:
        return (self.run_dir(run_id) / "manifest.json").is_file()

    def run_health(
        self,
        run_id: str,
        *,
        strict_lock: bool = False,
    ) -> dict[str, Any]:
        """Inspect persisted run files and report whether the run is complete or failed."""
        self._validate_run_id(run_id)
        directory = self.run_dir(run_id)
        if not directory.is_dir():
            raise ArtifactNotFoundError(f"Run not found: {run_id!r}")
        required = (
            "manifest.json",
            "executions.jsonl",
            "evaluations.jsonl",
            "metrics.jsonl",
            "report.json",
        )
        missing = [name for name in required if not (directory / name).is_file()]
        errors: list[str] = []
        manifest: RunManifest | None = None
        executions: list[ExecutionRecord] = []
        evaluations: list[EvaluationRecord] = []
        metric_results: list[MetricResult] = []
        report: Report | None = None
        corrupt = False
        try:
            manifest = self.load_manifest(run_id, strict_lock=strict_lock)
        except (EvalKitError, ValidationError, OSError, ValueError) as exc:
            corrupt = True
            errors.append(f"manifest.json: {exc}")
        if manifest is not None:
            for label, loader in (
                ("executions.jsonl", "load_executions"),
                ("evaluations.jsonl", "load_evaluations"),
                ("metrics.jsonl", "load_metric_results"),
                ("report.json", "load_report"),
            ):
                if label in missing:
                    continue
                try:
                    value = getattr(self, loader)(
                        run_id,
                        strict_lock=strict_lock,
                    )
                except (EvalKitError, ValidationError, OSError, ValueError) as exc:
                    corrupt = True
                    errors.append(f"{label}: {exc}")
                    continue
                if label == "executions.jsonl":
                    executions = value
                elif label == "evaluations.jsonl":
                    evaluations = value
                elif label == "metrics.jsonl":
                    metric_results = value
                else:
                    report = value
        ok_count = sum(1 for record in executions if record.status == "ok")
        failed_count = sum(1 for record in executions if record.status == "failed")
        timeout_count = sum(1 for record in executions if record.status == "timeout")
        other_count = sum(
            1
            for record in executions
            if record.status not in ("ok", "failed", "timeout")
        )
        metric_error_count = sum(
            1
            for result in metric_results
            if result.status == "error"
        ) + (
            sum(1 for metric in report.metrics if metric.status == "error")
            if report is not None
            else 0
        )
        dirty_execution = failed_count + timeout_count + other_count
        complete = (
            not corrupt
            and not missing
            and dirty_execution == 0
            and metric_error_count == 0
        )
        if corrupt:
            state = "corrupt"
        elif complete:
            state = "complete"
        else:
            state = "failed"
        return {
            "run_id": run_id,
            "exists": True,
            "state": state,
            "complete": complete,
            "failed": state != "complete",
            "execution_count": len(executions),
            "ok_count": ok_count,
            "failed_count": failed_count,
            "timeout_count": timeout_count,
            "other_count": other_count,
            "evaluation_count": len(evaluations),
            "metric_result_count": len(metric_results),
            "metric_error_count": metric_error_count,
            "missing_files": missing,
            "errors": errors,
            "integrity_present": (directory / "integrity.json").is_file(),
        }

    def prune(
        self,
        run_ids: str | Sequence[str],
        *,
        only_failed: bool = False,
        dry_run: bool = False,
    ) -> list[dict[str, Any]]:
        """Remove run directories from the ledger after validating their state."""
        ids = [run_ids] if isinstance(run_ids, str) else list(run_ids)
        if not ids:
            raise SchemaError("prune requires at least one run_id")
        if len(set(ids)) != len(ids):
            raise SchemaError("prune received duplicate run_id values")
        root_resolved = self.root.resolve()
        plans: list[tuple[str, Path, dict[str, Any]]] = []
        for run_id in ids:
            self._validate_run_id(run_id)
            directory = self.run_dir(run_id)
            resolved = directory.resolve()
            try:
                resolved.relative_to(root_resolved)
            except ValueError as exc:
                raise SchemaError(
                    f"Run directory escapes ledger root: {directory}"
                ) from exc
            if not resolved.is_dir():
                raise ArtifactNotFoundError(f"Run not found: {run_id!r}")
            health = self.run_health(run_id)
            if only_failed and health["state"] == "complete":
                raise SchemaError(
                    f"Run {run_id!r} is complete; refusing to prune a healthy run "
                    "with only_failed=True"
                )
            plans.append((run_id, resolved, health))
        results: list[dict[str, Any]] = []
        for run_id, resolved, health in plans:
            if not dry_run:
                shutil.rmtree(resolved)
                self._integrity_results.pop(run_id, None)
            results.append(
                {
                    "run_id": run_id,
                    "state": health["state"],
                    "directory": str(resolved),
                    "removed": not dry_run,
                }
            )
        return results

    def trace_path(self, run_id: str, sample_id: str, index: int = 0) -> Path:
        return (
            self.run_dir(run_id)
            / "traces"
            / f"{index:04d}_{_safe_name(sample_id)}.jsonl"
        )

    def write_trace(self, run_id: str, sample_id: str, trace: Any, *, index: int = 0) -> str:
        return _write_trace_jsonl(self.trace_path(run_id, sample_id, index), trace)

    def _refresh_integrity(self, run_id: str) -> None:
        directory = self.run_dir(run_id)
        files: dict[str, str] = {}
        for name in _RUN_FILES:
            path = directory / name
            if path.is_file():
                files[name] = sha256_file(path)
        payload = {"schema_version": "1", "files": files}
        _atomic_write_text(
            directory / "integrity.json",
            canonical_json(payload),
        )

    def _verify_integrity(
        self,
        run_id: str,
        *,
        allow_missing_integrity: bool = False,
    ) -> bool:
        directory = self.run_dir(run_id)
        self._integrity_results.pop(run_id, None)
        if not directory.is_dir():
            raise ArtifactNotFoundError(f"Run not found: {run_id!r}")
        integrity_path = directory / "integrity.json"
        if not integrity_path.is_file():
            if allow_missing_integrity:
                self._integrity_results[run_id] = False
                return False
            raise DigestMismatchError(
                f"Run {run_id!r} is missing integrity.json; "
                "persisted files cannot be verified",
                expected=None,
                actual=None,
            )
        try:
            payload = json.loads(integrity_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            if allow_missing_integrity:
                self._integrity_results[run_id] = False
                return False
            raise DigestMismatchError(
                f"Run integrity record is unreadable for {run_id!r}: {exc}",
                expected=None,
                actual=None,
            ) from exc
        files = payload.get("files") if isinstance(payload, dict) else None
        if not isinstance(files, dict):
            raise DigestMismatchError(
                f"Run integrity record is malformed for {run_id!r}",
                expected=None,
                actual=None,
            )
        for name in _RUN_FILES:
            path = directory / name
            expected = files.get(name)
            if path.is_file():
                if not isinstance(expected, str):
                    raise DigestMismatchError(
                        f"Persisted file {name!r} in run {run_id!r} is not covered by integrity record",
                        expected=None,
                        actual=sha256_file(path),
                    )
                actual = sha256_file(path)
                if not hmac.compare_digest(actual, expected):
                    raise DigestMismatchError(
                        f"Persisted file {name!r} in run {run_id!r} was modified: "
                        f"expected {expected}, got {actual}",
                        expected=expected,
                        actual=actual,
                    )
            elif expected is not None:
                raise DigestMismatchError(
                    f"Persisted file {name!r} in run {run_id!r} is missing: expected {expected}",
                    expected=expected if isinstance(expected, str) else None,
                    actual=None,
                )
        self._integrity_results[run_id] = True
        return True

    def integrity_checked(self, run_id: str) -> bool:
        """Return whether the last verification checked a valid integrity record."""
        if run_id in self._integrity_results:
            return self._integrity_results[run_id]
        directory = self.run_dir(run_id)
        integrity_path = directory / "integrity.json"
        if not integrity_path.is_file():
            return False
        try:
            payload = json.loads(integrity_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return False
        return isinstance(payload, dict) and isinstance(payload.get("files"), dict)

    def save_manifest(self, manifest: RunManifest) -> RunManifest:
        if not isinstance(manifest, RunManifest):
            raise SchemaError("save_manifest expects a RunManifest")
        directory = self.run_dir(manifest.run_id)
        manifest_path = directory / "manifest.json"
        if manifest_path.is_file():
            existing = self.load_manifest(manifest.run_id)
            if _manifest_identity(existing) != _manifest_identity(manifest):
                differing = manifest_difference_fields(existing, manifest)
                try:
                    health = self.run_health(manifest.run_id)["state"]
                except EvalKitError:
                    health = "unknown"
                raise RegistryConflictError(
                    f"Run {manifest.run_id!r} is already bound to a different "
                    f"manifest (differing fields: {', '.join(differing) or 'unknown'}; "
                    f"existing state: {health}). Use a new run_id, pass "
                    "rerun_failed=True/--rerun-failed when the existing run failed, "
                    "or remove it with ExperimentLedger.prune()/`evalkit prune`."
                )
            return existing
        directory.mkdir(parents=True, exist_ok=True)
        _atomic_write_text(
            manifest_path,
            canonical_json(manifest.model_dump(mode="json")),
        )
        self._refresh_integrity(manifest.run_id)
        return manifest

    def load_manifest(
        self,
        run_id: str,
        *,
        strict_lock: bool = False,
        allow_missing_integrity: bool = False,
    ) -> RunManifest:
        directory = self.run_dir(run_id)
        if strict_lock:
            self._verify_integrity(
                run_id,
                allow_missing_integrity=allow_missing_integrity,
            )
        path = directory / "manifest.json"
        if not path.is_file():
            raise ArtifactNotFoundError(f"Run not found: {run_id!r}")
        try:
            manifest = RunManifest.model_validate_json(path.read_text(encoding="utf-8"))
        except ValidationError as exc:
            raise SchemaError(f"Invalid persisted manifest for run {run_id!r}: {exc}") from exc
        if manifest.run_id != run_id:
            raise SchemaError(
                f"Persisted manifest run_id {manifest.run_id!r} does not match {run_id!r}"
            )
        return manifest

    def _read_jsonl(
        self,
        run_id: str,
        filename: str,
        model_type: Any,
        *,
        strict_lock: bool,
        allow_missing_integrity: bool = False,
    ) -> list[Any]:
        if strict_lock:
            self._verify_integrity(
                run_id,
                allow_missing_integrity=allow_missing_integrity,
            )
        path = self.run_dir(run_id) / filename
        if not path.is_file():
            return []
        items: list[Any] = []
        for line_number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
            if not line.strip():
                continue
            try:
                item = model_type.model_validate_json(line)
            except ValidationError as exc:
                raise SchemaError(
                    f"Invalid {filename} line {line_number} in run {run_id!r}: {exc}"
                ) from exc
            except ValueError as exc:
                raise SchemaError(
                    f"Invalid JSON in {filename} line {line_number} for run {run_id!r}: {exc}"
                ) from exc
            items.append(item)
        return items

    def load_executions(
        self,
        run_id: str,
        *,
        strict_lock: bool = False,
        allow_missing_integrity: bool = False,
    ) -> list[ExecutionRecord]:
        records = self._read_jsonl(
            run_id,
            "executions.jsonl",
            ExecutionRecord,
            strict_lock=strict_lock,
            allow_missing_integrity=allow_missing_integrity,
        )
        for record in records:
            if record.run_id != run_id:
                raise SchemaError(
                    f"ExecutionRecord run_id {record.run_id!r} does not match {run_id!r}"
                )
        return records

    def save_executions(self, run_id: str, records: Sequence[ExecutionRecord]) -> None:
        self._validate_run_id(run_id)
        for record in records:
            if not isinstance(record, ExecutionRecord) or record.run_id != run_id:
                raise SchemaError("save_executions expects ExecutionRecord items with matching run_id")
        directory = self.run_dir(run_id)
        directory.mkdir(parents=True, exist_ok=True)
        _atomic_write_text(directory / "executions.jsonl", _json_lines(records))
        self._refresh_integrity(run_id)

    def upsert_execution(self, record: ExecutionRecord) -> ExecutionRecord:
        if not isinstance(record, ExecutionRecord):
            raise SchemaError("upsert_execution expects an ExecutionRecord")
        records = self.load_executions(record.run_id)
        key = (record.run_id, record.sample_id, record.test_ref.digest)
        updated = False
        for index, existing in enumerate(records):
            existing_key = (
                existing.run_id,
                existing.sample_id,
                existing.test_ref.digest,
            )
            if existing_key == key:
                records[index] = record
                updated = True
                break
        if not updated:
            records.append(record)
        self.save_executions(record.run_id, records)
        return record

    append_execution = upsert_execution

    def load_evaluations(
        self,
        run_id: str,
        *,
        strict_lock: bool = False,
        allow_missing_integrity: bool = False,
    ) -> list[EvaluationRecord]:
        return self._read_jsonl(
            run_id,
            "evaluations.jsonl",
            EvaluationRecord,
            strict_lock=strict_lock,
            allow_missing_integrity=allow_missing_integrity,
        )

    def save_evaluations(
        self,
        run_id: str,
        records: Sequence[EvaluationRecord],
    ) -> None:
        self._validate_run_id(run_id)
        for record in records:
            if not isinstance(record, EvaluationRecord):
                raise SchemaError("save_evaluations expects EvaluationRecord items")
        directory = self.run_dir(run_id)
        directory.mkdir(parents=True, exist_ok=True)
        _atomic_write_text(directory / "evaluations.jsonl", _json_lines(records))
        self._refresh_integrity(run_id)

    def load_metric_results(
        self,
        run_id: str,
        *,
        strict_lock: bool = False,
        allow_missing_integrity: bool = False,
    ) -> list[MetricResult]:
        return self._read_jsonl(
            run_id,
            "metrics.jsonl",
            MetricResult,
            strict_lock=strict_lock,
            allow_missing_integrity=allow_missing_integrity,
        )

    def save_metric_results(
        self,
        run_id: str,
        results: Sequence[MetricResult],
    ) -> None:
        self._validate_run_id(run_id)
        for result in results:
            if not isinstance(result, MetricResult):
                raise SchemaError("save_metric_results expects MetricResult items")
        directory = self.run_dir(run_id)
        directory.mkdir(parents=True, exist_ok=True)
        _atomic_write_text(directory / "metrics.jsonl", _json_lines(results))
        self._refresh_integrity(run_id)

    def report_path(self, run_id: str) -> Path:
        return self.run_dir(run_id) / "report.json"

    def save_report(self, run_id: str, report: Report) -> Report:
        self._validate_run_id(run_id)
        if not isinstance(report, Report) or report.run_id != run_id:
            raise SchemaError("save_report expects a Report with matching run_id")
        directory = self.run_dir(run_id)
        directory.mkdir(parents=True, exist_ok=True)
        _atomic_write_text(
            directory / "report.json",
            canonical_json(report.model_dump(mode="json")),
        )
        self._refresh_integrity(run_id)
        return report

    def load_report(
        self,
        run_id: str,
        *,
        strict_lock: bool = False,
        allow_missing_integrity: bool = False,
    ) -> Report:
        if strict_lock:
            self._verify_integrity(
                run_id,
                allow_missing_integrity=allow_missing_integrity,
            )
        path = self.report_path(run_id)
        if not path.is_file():
            raise ArtifactNotFoundError(f"Report not found for run: {run_id!r}")
        try:
            report = Report.model_validate_json(path.read_text(encoding="utf-8"))
        except ValidationError as exc:
            raise SchemaError(
                f"Invalid persisted report for run {run_id!r}: {exc}"
            ) from exc
        if report.run_id != run_id:
            raise SchemaError(
                f"Persisted report run_id {report.run_id!r} does not match {run_id!r}"
            )
        return report

    def verify_run(
        self,
        run_id: str,
        *,
        strict_lock: bool = False,
        registry: ComponentRegistry | None = None,
        allow_unresolved: bool = False,
        allow_metric_errors: bool = False,
        allow_missing_integrity: bool = False,
        resource_base_dir: str | Path | None = None,
    ) -> tuple[
        RunManifest,
        list[ExecutionRecord],
        list[EvaluationRecord],
        list[MetricResult],
    ]:
        manifest = self.load_manifest(
            run_id,
            strict_lock=strict_lock,
            allow_missing_integrity=allow_missing_integrity,
        )
        executions = self.load_executions(
            run_id,
            strict_lock=strict_lock,
            allow_missing_integrity=allow_missing_integrity,
        )
        evaluations = self.load_evaluations(
            run_id,
            strict_lock=strict_lock,
            allow_missing_integrity=allow_missing_integrity,
        )
        metric_results = self.load_metric_results(
            run_id,
            strict_lock=strict_lock,
            allow_missing_integrity=allow_missing_integrity,
        )
        report = (
            self.load_report(
                run_id,
                strict_lock=strict_lock,
                allow_missing_integrity=allow_missing_integrity,
            )
            if self.report_path(run_id).is_file()
            else None
        )
        if strict_lock:
            evaluation_by_sample = {
                record.sample_id: record for record in evaluations
            }
            for record in executions:
                if not _same_ref(record.test_ref, manifest.test):
                    raise DigestMismatchError(
                        f"ExecutionRecord test_ref for {record.sample_id!r} does not match "
                        f"the locked manifest: expected {manifest.test.digest}, "
                        f"got {record.test_ref.digest}",
                        expected=manifest.test.digest,
                        actual=record.test_ref.digest,
                    )
                evaluation = evaluation_by_sample.get(record.sample_id)
                if evaluation is None:
                    raise DigestMismatchError(
                        f"ExecutionRecord for {record.sample_id!r} has no persisted "
                        "EvaluationRecord to verify its sample_fingerprint against",
                        expected=None,
                        actual=record.sample_fingerprint,
                    )
                expected_fp = sample_fingerprint(
                    evaluation.input,
                    evaluation.reference,
                )
                if record.sample_fingerprint is None:
                    raise DigestMismatchError(
                        f"ExecutionRecord for {record.sample_id!r} is missing "
                        f"sample_fingerprint; expected {expected_fp}",
                        expected=expected_fp,
                        actual=None,
                    )
                if not hmac.compare_digest(record.sample_fingerprint, expected_fp):
                    raise DigestMismatchError(
                        f"ExecutionRecord sample_fingerprint for {record.sample_id!r} "
                        f"does not match persisted sample input/reference: "
                        f"expected {expected_fp}, got {record.sample_fingerprint}",
                        expected=expected_fp,
                        actual=record.sample_fingerprint,
                    )
            for record in evaluations:
                if not _same_ref(record.dataset_ref, manifest.dataset):
                    raise DigestMismatchError(
                        f"EvaluationRecord dataset_ref for {record.sample_id!r} does not match "
                        f"the locked manifest: expected {manifest.dataset.digest}, "
                        f"got {record.dataset_ref.digest}",
                        expected=manifest.dataset.digest,
                        actual=record.dataset_ref.digest,
                    )
                if not _same_ref(record.execution_ref, manifest.test):
                    raise DigestMismatchError(
                        f"EvaluationRecord execution_ref for {record.sample_id!r} does not match "
                        f"the locked manifest: expected {manifest.test.digest}, "
                        f"got {record.execution_ref.digest}",
                        expected=manifest.test.digest,
                        actual=record.execution_ref.digest,
                    )
            for result in metric_results:
                if not any(_same_ref(result.metric_ref, ref) for ref in manifest.metrics):
                    raise DigestMismatchError(
                        f"MetricResult metric_ref for {result.sample_id!r} does not match "
                        f"any locked manifest metric: got {result.metric_ref.digest}",
                        expected=None,
                        actual=result.metric_ref.digest,
                    )
            if self.report_path(run_id).is_file():
                report = self.load_report(
                    run_id,
                    strict_lock=strict_lock,
                    allow_missing_integrity=allow_missing_integrity,
                )
                for metric in report.metrics:
                    if manifest.metrics and not any(
                        _same_ref(metric.metric_ref, ref) for ref in manifest.metrics
                    ):
                        raise DigestMismatchError(
                            f"Report metric_ref for {metric.metric_ref.artifact_id!r} "
                            "does not match any locked manifest metric",
                            expected=None,
                            actual=metric.metric_ref.digest,
                        )
            if manifest.dataset_content_digest is None:
                raise DigestMismatchError(
                    f"Run {run_id!r} manifest is missing dataset_content_digest; "
                    "dataset content is not locked",
                    expected=None,
                    actual=None,
                )
            actual_content_digest = dataset_content_digest(evaluations)
            if not hmac.compare_digest(
                actual_content_digest,
                manifest.dataset_content_digest,
            ):
                raise DigestMismatchError(
                    f"Persisted evaluation content for run {run_id!r} does not match "
                    f"the locked dataset_content_digest: expected "
                    f"{manifest.dataset_content_digest}, got {actual_content_digest}",
                    expected=manifest.dataset_content_digest,
                    actual=actual_content_digest,
                )
            self._verify_registered_refs(
                manifest,
                registry,
                report=report,
                allow_unresolved=allow_unresolved,
            )
            for resource in manifest.resources:
                try:
                    resolve_resource(resource, base_dir=resource_base_dir)
                except ArtifactNotFoundError:
                    if not allow_unresolved:
                        raise
        if not allow_metric_errors:
            error_results = [
                result for result in metric_results if result.status == "error"
            ]
            report_errors = (
                [
                    metric
                    for metric in report.metrics
                    if metric.status == "error"
                ]
                if report is not None
                else []
            )
            if error_results or report_errors:
                raise SchemaError(
                    f"Run {run_id!r} contains {len(error_results)} error metric "
                    f"result(s) and {len(report_errors)} error report metric(s); "
                    "pass allow_metric_errors/--allow-metric-errors to verify anyway"
                )
        return manifest, executions, evaluations, metric_results

    def _verify_registered_refs(
        self,
        manifest: RunManifest,
        registry: ComponentRegistry | None,
        *,
        report: Report | None = None,
        allow_unresolved: bool = False,
    ) -> None:
        active_registry = registry if registry is not None else default_registry
        checks: list[tuple[str, Sequence[ArtifactRef]]] = [
            ("dataset", (manifest.dataset,)),
            ("test", (manifest.test,)),
            ("evaluator", manifest.evaluators),
            ("metric", manifest.metrics),
        ]
        if manifest.target is not None:
            checks.append(("target", (manifest.target,)))
        if report is not None:
            aggregator_refs = [
                metric.aggregator_ref
                for metric in report.metrics
                if metric.aggregator_ref is not None
            ]
            if aggregator_refs:
                checks.append(("aggregator", aggregator_refs))
        for kind, refs in checks:
            for ref in refs:
                try:
                    active_registry.resolve_ref(
                        ref,
                        kind=kind,  # type: ignore[arg-type]
                        strict_lock=True,
                    )
                except ArtifactNotFoundError as exc:
                    if allow_unresolved:
                        continue
                    raise ArtifactNotFoundError(
                        f"Locked {kind} {ref.artifact_id}@{ref.version} cannot be "
                        "resolved from the registry; load the defining script/plugin "
                        "or pass allow_unresolved/--allow-unresolved for offline "
                        "verification"
                    ) from exc

    def compare(
        self,
        run_ids: Sequence[str] | str,
        *,
        strict_lock: bool = False,
        registry: ComponentRegistry | None = None,
        aggregator: Any = None,
        aggregators: Any = None,
        family: str | None = None,
        contrasts: Any = None,
        correction: str = "holm",
        bootstrap_resamples: int = 2000,
        bootstrap_seed: int = 42,
        metrics: Sequence[str] | None = None,
    ) -> ComparisonResult:
        if isinstance(run_ids, str):
            ids = [run_ids]
        else:
            ids = list(run_ids)
        if not ids:
            raise SchemaError("compare requires at least one run_id")
        if len(set(ids)) != len(ids):
            raise SchemaError("compare received duplicate run_id values")
        results_by_run: dict[str, list[MetricResult]] = {}
        evaluations_by_run: dict[str, list[EvaluationRecord]] = {}
        executions_by_run: dict[str, list[ExecutionRecord]] = {}
        manifests_by_run: dict[str, RunManifest] = {}
        for run_id in ids:
            manifests_by_run[run_id] = self.load_manifest(
                run_id,
                strict_lock=strict_lock,
            )
            results_by_run[run_id] = self.load_metric_results(
                run_id,
                strict_lock=strict_lock,
            )
            evaluations_by_run[run_id] = self.load_evaluations(
                run_id,
                strict_lock=strict_lock,
            )
            executions_by_run[run_id] = self.load_executions(
                run_id,
                strict_lock=strict_lock,
            )
        return _build_comparison(
            ids,
            results_by_run,
            evaluations_by_run=evaluations_by_run,
            executions_by_run=executions_by_run,
            manifests_by_run=manifests_by_run,
            registry=registry,
            strict_lock=strict_lock,
            aggregator=aggregator,
            aggregators=aggregators,
            family=family,
            contrasts=contrasts,
            correction=correction,
            bootstrap_resamples=bootstrap_resamples,
            bootstrap_seed=bootstrap_seed,
            metrics=metrics,
        )

    def re_eval(
        self,
        run_id: str,
        evaluators: Any = None,
        *,
        evaluator: Any = None,
        strict_lock: bool = False,
        registry: ComponentRegistry | None = None,
        new_run_id: str | None = None,
        aggregator: Any = None,
        aggregators: Any = None,
    ) -> EvalRunResult:
        return re_eval(
            run_id,
            evaluators,
            evaluator=evaluator,
            strict_lock=strict_lock,
            ledger=self,
            registry=registry,
            new_run_id=new_run_id,
            aggregator=aggregator,
            aggregators=aggregators,
        )


def _normalize_evaluators(
    evaluators: Any,
    evaluator: Any,
    *,
    registry: ComponentRegistry | None,
    strict_lock: bool,
    require_any: bool,
) -> list[ComponentRecord]:
    if evaluators is not None and evaluator is not None:
        raise SchemaError("Provide either evaluators or evaluator, not both")
    raw = evaluators if evaluators is not None else evaluator
    if raw is None:
        items: list[Any] = []
    elif isinstance(raw, (list, tuple, set, frozenset)):
        items = list(raw)
    else:
        items = [raw]
    if require_any and not items:
        raise SchemaError("At least one evaluator is required")
    records = [
        resolve_component(
            item,
            expected_kind="evaluator",
            registry=registry,
            strict_lock=strict_lock,
        )
        for item in items
    ]
    return records


def _evaluator_metric_refs(record: ComponentRecord) -> tuple[ArtifactRef, ...]:
    raw = record.metadata.get("metrics") if record.metadata else ()
    if raw is None:
        return ()
    refs: list[ArtifactRef] = []
    for item in raw:
        if not isinstance(item, ArtifactRef):
            raise SchemaError(
                f"Evaluator {record.ref.artifact_id}@{record.ref.version} has invalid metric metadata"
            )
        refs.append(item)
    return tuple(refs)


def _record_declared_resources(record: ComponentRecord) -> list[Any]:
    metadata = record.metadata if isinstance(record.metadata, Mapping) else {}
    declared = metadata.get("resources") or ()
    if not isinstance(declared, (list, tuple, set, frozenset)):
        raise SchemaError(
            f"Component {record.ref.artifact_id}@{record.ref.version} has invalid "
            "resource metadata"
        )
    return list(declared)


def _metric_ref_for_item(
    item: Any,
    positional: ArtifactRef | None,
    metric_refs: tuple[ArtifactRef, ...],
) -> ArtifactRef:
    if isinstance(item, MetricResult):
        return item.metric_ref
    if isinstance(item, Mapping):
        raw_ref = item.get("metric_ref")
        if isinstance(raw_ref, ArtifactRef):
            return raw_ref
        if isinstance(raw_ref, Mapping):
            return ArtifactRef.model_validate(raw_ref)
        metric_id = item.get("metric_id")
        if metric_id is not None:
            for ref in metric_refs:
                if ref.artifact_id == metric_id:
                    return ref
        if positional is not None:
            return positional
        if len(metric_refs) == 1:
            return metric_refs[0]
    if positional is not None:
        return positional
    if len(metric_refs) == 1:
        return metric_refs[0]
    raise SchemaError("Cannot determine metric_ref for evaluator output")


def _parse_metric_item(
    item: Any,
    positional: ArtifactRef | None,
    metric_refs: tuple[ArtifactRef, ...],
    sample_id: str,
    specs: Mapping[tuple[str, str, str], MetricSpec],
) -> MetricResult:
    def validate_score(score: float, ref: ArtifactRef) -> None:
        if not math.isfinite(score):
            raise SchemaError(
                f"Metric score for {ref.artifact_id}@{ref.version} on sample "
                f"{sample_id!r} must be finite"
            )
        spec = specs.get((ref.artifact_id, ref.version, ref.digest))
        value_range = spec.value_range if spec is not None else (0.0, 1.0)
        low, high = value_range
        if score < low or score > high:
            raise SchemaError(
                f"Metric score {score!r} for {ref.artifact_id}@{ref.version} on "
                f"sample {sample_id!r} is outside MetricSpec.value_range "
                f"[{low}, {high}]"
            )

    if isinstance(item, MetricResult):
        if item.status == "ok" and item.score is not None:
            validate_score(float(item.score), item.metric_ref)
        return MetricResult(
            metric_ref=item.metric_ref,
            sample_id=sample_id,
            status=item.status,
            score=item.score,
            details=dict(item.details),
        )
    if isinstance(item, Mapping):
        ref = _metric_ref_for_item(item, positional, metric_refs)
        score_value = item.get("score")
        status = item.get("status")
        if status is None:
            status = "ok" if score_value is not None else "skipped"
        if status not in ("ok", "skipped", "error"):
            raise SchemaError(f"Invalid MetricResult status from evaluator: {status!r}")
        score: float | None = None
        if score_value is not None:
            if isinstance(score_value, bool) or not isinstance(score_value, (int, float)):
                raise SchemaError(
                    f"Metric score for {ref.artifact_id}@{ref.version} on sample "
                    f"{sample_id!r} must be numeric or None"
                )
            score = float(score_value)
        if status != "ok":
            score = None
        elif score is not None:
            validate_score(score, ref)
        details = item.get("details") or {}
        if not isinstance(details, Mapping):
            raise SchemaError("Metric result details must be a mapping")
        return MetricResult(
            metric_ref=ref,
            sample_id=sample_id,
            status=status,
            score=score,
            details=dict(details),
        )
    if isinstance(item, (int, float)) and not isinstance(item, bool):
        ref = _metric_ref_for_item({}, positional, metric_refs)
        validate_score(float(item), ref)
        return MetricResult(
            metric_ref=ref,
            sample_id=sample_id,
            status="ok",
            score=float(item),
        )
    raise SchemaError(f"Unsupported evaluator metric output type: {type(item).__name__}")


def _normalize_metric_outputs(
    raw: Any,
    metric_refs: tuple[ArtifactRef, ...],
    sample_id: str,
    specs: Mapping[tuple[str, str, str], MetricSpec],
) -> list[MetricResult]:
    if isinstance(raw, MetricResult):
        return [_parse_metric_item(raw, None, metric_refs, sample_id, specs)]
    if isinstance(raw, (list, tuple)):
        items = list(raw)
        if len(items) == len(metric_refs) and metric_refs:
            return [
                _parse_metric_item(
                    item,
                    metric_refs[index],
                    metric_refs,
                    sample_id,
                    specs,
                )
                for index, item in enumerate(items)
            ]
        results: list[MetricResult] = []
        used_positional = False
        for item in items:
            if isinstance(item, MetricResult):
                positional = None
            elif isinstance(item, Mapping) and any(
                key in item for key in ("metric_ref", "metric_id")
            ):
                positional = None
            elif len(metric_refs) == 1:
                positional = metric_refs[0]
            elif metric_refs and not used_positional:
                positional = metric_refs[0]
                used_positional = True
            else:
                positional = None
            results.append(
                _parse_metric_item(item, positional, metric_refs, sample_id, specs)
            )
        return results
    if isinstance(raw, Mapping):
        if any(key in raw for key in ("score", "status", "metric_ref", "metric_id")):
            positional = metric_refs[0] if metric_refs else None
            if len(metric_refs) > 1 and "metric_id" not in raw and "metric_ref" not in raw:
                # A single metric-shaped mapping is only unambiguous for one metric.
                pass
            return [_parse_metric_item(raw, positional, metric_refs, sample_id, specs)]
        results = []
        for key, value in raw.items():
            matched: ArtifactRef | None = None
            for ref in metric_refs:
                if key in (ref.artifact_id, f"{ref.artifact_id}@{ref.version}"):
                    matched = ref
                    break
            if matched is None:
                raise SchemaError(f"Unknown metric key in evaluator output: {key!r}")
            results.append(
                _parse_metric_item(value, matched, metric_refs, sample_id, specs)
            )
        return results
    if isinstance(raw, (int, float)) and not isinstance(raw, bool):
        return [_parse_metric_item(raw, None, metric_refs, sample_id, specs)]
    raise SchemaError(f"Unsupported evaluator output type: {type(raw).__name__}")


def _evaluate_records(
    *,
    executions: Sequence[ExecutionRecord],
    evaluations: Sequence[EvaluationRecord],
    evaluator_records: Sequence[ComponentRecord],
    registry: ComponentRegistry | None = None,
    strict_lock: bool = False,
) -> list[MetricResult]:
    execution_by_sample = {record.sample_id: record for record in executions}
    specs = [
        (record, _evaluator_metric_refs(record))
        for record in evaluator_records
    ]
    spec_map: dict[tuple[str, str, str], MetricSpec] = {}
    for _, metric_refs in specs:
        for metric_ref in metric_refs:
            key = (metric_ref.artifact_id, metric_ref.version, metric_ref.digest)
            if key not in spec_map:
                spec_map[key] = _metric_spec(
                    metric_ref,
                    registry=registry,
                    strict_lock=strict_lock,
                )
    results: list[MetricResult] = []
    for evaluation in evaluations:
        execution = execution_by_sample.get(evaluation.sample_id)
        if execution is None:
            raise SchemaError(
                f"Missing ExecutionRecord for sample {evaluation.sample_id!r}"
            )
        if execution.status in ("failed", "timeout"):
            for _, metric_refs in specs:
                for metric_ref in metric_refs:
                    results.append(
                        MetricResult(
                            metric_ref=metric_ref,
                            sample_id=evaluation.sample_id,
                            status="skipped",
                            score=None,
                            details={
                                "reason": "dirty_execution",
                                "execution_status": execution.status,
                            },
                        )
                    )
            continue
        view = _RecordView(evaluation)
        for evaluator_record, metric_refs in specs:
            try:
                raw = evaluator_record.target(view)
                normalized = _normalize_metric_outputs(
                    raw,
                    metric_refs,
                    evaluation.sample_id,
                    spec_map,
                )
            except Exception as exc:  # noqa: BLE001 - isolate sample-level failures
                for metric_ref in metric_refs:
                    results.append(
                        MetricResult(
                            metric_ref=metric_ref,
                            sample_id=evaluation.sample_id,
                            status="error",
                            score=None,
                            details={
                                "error": {
                                    "type": type(exc).__name__,
                                    "message": str(exc),
                                }
                            },
                        )
                    )
                continue
            results.extend(normalized)
    return results


@dataclass
class EvalRunResult:
    run_id: str
    manifest: RunManifest
    executions: list[ExecutionRecord]
    evaluations: list[EvaluationRecord]
    metric_results: list[MetricResult]
    ledger: ExperimentLedger
    reeval_of: str | None = None
    run_ids: tuple[str, ...] = ()
    runs: tuple["EvalRunResult", ...] = ()
    comparison: ComparisonResult | None = None
    report: Report | None = None
    compare_registry: ComponentRegistry | None = None
    compare_aggregator: Any = None
    compare_aggregators: Any = None
    seed_consumed: bool = False

    def __post_init__(self) -> None:
        if not self.run_ids:
            self.run_ids = (self.run_id,)

    def summary(self) -> dict[str, Any]:
        if self.comparison is not None:
            payload = self.comparison.as_dict()
        else:
            payload = self.ledger.compare(
                [self.run_id],
                registry=self.compare_registry,
                aggregator=self.compare_aggregator,
                aggregators=self.compare_aggregators,
            ).as_dict()
        payload["run_id"] = self.run_id
        payload["seed"] = self.manifest.seed
        payload["seed_consumed"] = bool(self.seed_consumed)
        if self.report is not None:
            payload["report"] = self.report.model_dump(mode="json")
        return payload


def _build_evaluations(
    manifest: RunManifest,
    executions: Sequence[ExecutionRecord],
    samples_by_id: Mapping[str, Sample] | None,
    source_evaluations: Mapping[str, EvaluationRecord] | None = None,
) -> list[EvaluationRecord]:
    evaluations: list[EvaluationRecord] = []
    for execution in executions:
        if source_evaluations is not None:
            source = source_evaluations.get(execution.sample_id)
            if source is None:
                raise SchemaError(
                    f"Source run has no EvaluationRecord for sample {execution.sample_id!r}"
                )
            evaluations.append(
                EvaluationRecord(
                    sample_id=execution.sample_id,
                    dataset_ref=manifest.dataset,
                    execution_ref=execution.test_ref,
                    input=source.input,
                    reference=source.reference,
                    metadata=dict(source.metadata),
                    prediction=execution.prediction,
                    status=execution.status,
                    usage=dict(execution.usage),
                    latency_ms=execution.latency_ms,
                )
            )
            continue
        sample = samples_by_id[execution.sample_id] if samples_by_id is not None else None
        if sample is None:
            raise SchemaError(
                f"Missing input sample for {execution.sample_id!r}"
            )
        evaluations.append(
            EvaluationRecord(
                sample_id=execution.sample_id,
                dataset_ref=manifest.dataset,
                execution_ref=execution.test_ref,
                input=sample.input,
                reference=sample.reference,
                metadata=dict(sample.metadata),
                prediction=execution.prediction,
                status=execution.status,
                usage=dict(execution.usage),
                latency_ms=execution.latency_ms,
            )
        )
    return evaluations


_CLAIM_SCOPES = ("exploratory", "development_reuse", "confirmatory")


def _normalize_manifest_metadata(
    *,
    stage_id: str | None,
    experiment_id: str | None,
    family_id: str | None,
    claim_scope: ClaimScope | None,
    confirmatory_allowed: bool,
    tags: Sequence[str] | None,
) -> dict[str, Any]:
    for label, value in (
        ("stage_id", stage_id),
        ("experiment_id", experiment_id),
        ("family_id", family_id),
    ):
        if value is not None and (
            not isinstance(value, str) or not value.strip()
        ):
            raise SchemaError(f"{label} must be a non-empty string or None")
    if claim_scope is not None and claim_scope not in _CLAIM_SCOPES:
        raise SchemaError(
            "claim_scope must be one of exploratory, development_reuse, "
            f"confirmatory or None; got {claim_scope!r}"
        )
    if not isinstance(confirmatory_allowed, bool):
        raise SchemaError("confirmatory_allowed must be a boolean")
    if confirmatory_allowed and claim_scope != "confirmatory":
        raise SchemaError(
            "confirmatory_allowed=True requires claim_scope='confirmatory'"
        )
    if tags is None:
        normalized_tags: list[str] = []
    elif isinstance(tags, (str, bytes)) or not isinstance(tags, Sequence):
        raise SchemaError("tags must be a sequence of non-empty strings")
    else:
        normalized_tags = []
        seen: set[str] = set()
        for item in tags:
            if not isinstance(item, str) or not item.strip():
                raise SchemaError("tags must be a sequence of non-empty strings")
            if item in seen:
                raise SchemaError(f"Duplicate manifest tag: {item!r}")
            seen.add(item)
            normalized_tags.append(item)
    return {
        "stage_id": stage_id,
        "experiment_id": experiment_id,
        "family_id": family_id,
        "claim_scope": claim_scope,
        "confirmatory_allowed": confirmatory_allowed,
        "tags": normalized_tags,
    }


def _prepare_eval_target(
    target: Any,
    *,
    test_record: ComponentRecord,
    registry: ComponentRegistry | None,
    strict_lock: bool,
    target_config: Mapping[str, Any] | None,
    target_ref: ArtifactRef | None,
    project_root: str | Path | None = None,
) -> tuple[Any, ArtifactRef | None]:
    if target is None:
        return None, target_ref
    kind = getattr(target, "__evalkit_kind__", None)
    if isinstance(target, (ComponentRecord, ArtifactRef)) or kind is not None:
        if isinstance(target, ComponentRecord):
            if target.kind != "target":
                raise SchemaError(
                    f"Expected a target component, got {target.kind}; pass a "
                    "@target builder, target ArtifactRef/ComponentRecord, or a "
                    "runtime target instance"
                )
        elif kind is not None and kind != "target":
            raise SchemaError(
                f"Expected a target component, got {kind!r}; use resolve_target "
                "for target builders and pass runtime target instances directly"
            )
        resolved_target, record = resolve_target(
            target,
            registry=registry,
            strict_lock=strict_lock,
            config=target_config,
            project_root=project_root,
        )
        if target_ref is not None and not _same_ref(target_ref, record.ref):
            raise SchemaError(
                "target_ref does not match the resolved target component: "
                f"got {target_ref.artifact_id}@{target_ref.version} "
                f"({target_ref.digest}), resolved to "
                f"{record.ref.artifact_id}@{record.ref.version} "
                f"({record.ref.digest})"
            )
        return resolved_target, record.ref
    if (
        test_record.ref.artifact_id == "target_predict"
        and test_record.ref.version == "1.0.0"
        and not callable(getattr(target, "predict", None))
        and not callable(target)
    ):
        raise SchemaError(
            "Target must expose predict(sample) or be callable; got "
            f"{type(target).__name__}. Pass a runtime target instance or a "
            "decorated @target builder."
        )
    return target, target_ref


def _prepare_existing_run(
    ledger: ExperimentLedger,
    run_id: str,
    *,
    rerun_failed: bool,
) -> None:
    if not rerun_failed:
        return
    directory = ledger.run_dir(run_id)
    if not directory.exists():
        return
    if not (directory / "manifest.json").is_file():
        ledger.prune(run_id, only_failed=True)
        return
    health = ledger.run_health(run_id)
    if health["state"] in ("failed", "corrupt"):
        ledger.prune(run_id, only_failed=True)
        return
    raise SchemaError(
        f"rerun_failed=True only replaces failed runs; run {run_id!r} is "
        f"complete (state={health['state']}). Use a new run_id or prune it "
        "explicitly with ExperimentLedger.prune()/`evalkit prune`."
    )


def _run_one_seed(
    *,
    run_id: str,
    seed: int,
    benchmark_id: str,
    dataset_record: ComponentRecord,
    dataset_content: str,
    samples: Sequence[Sample],
    test_record: ComponentRecord,
    evaluator_records: Sequence[ComponentRecord],
    metric_refs: Sequence[ArtifactRef],
    target: Any,
    target_fingerprint: str | None,
    target_ref: ArtifactRef | None,
    runner: Runner,
    ledger: ExperimentLedger,
    strict_lock: bool,
    timeout_s: float | None,
    judge_config: dict[str, Any] | None,
    registry: ComponentRegistry | None,
    aggregator: Any,
    aggregators: Any,
    dataset_config: dict[str, Any] | None,
    target_config: dict[str, Any] | None,
    resources: Sequence[ResourceRef],
    manifest_metadata: Mapping[str, Any] | None = None,
    rerun_failed: bool = False,
) -> EvalRunResult:
    _prepare_existing_run(ledger, run_id, rerun_failed=rerun_failed)
    manifest = RunManifest(
        run_id=run_id,
        created_at=datetime.now(UTC),
        seed=seed,
        benchmark_id=benchmark_id,
        dataset=dataset_record.ref,
        dataset_content_digest=dataset_content,
        test=test_record.ref,
        target=target_ref,
        evaluators=[record.ref for record in evaluator_records],
        metrics=list(metric_refs),
        target_fingerprint=(
            target_fingerprint
            if target_fingerprint is not None
            else _target_fingerprint(target, target_ref=target_ref)
        ),
        runtime_name=runner.runtime_name,
        runtime_config_digest=_runtime_config_digest(runner, timeout_s),
        env_digest=_environment_digest(),
        judge_config=judge_config,
        dataset_config=dataset_config,
        target_config=target_config,
        resources=list(resources),
        **dict(manifest_metadata or {}),
    )
    manifest = ledger.save_manifest(manifest)
    run_kwargs: dict[str, Any] = {}
    try:
        if "seed" in inspect.signature(runner.run).parameters:
            run_kwargs["seed"] = manifest.seed
    except (TypeError, ValueError):
        pass
    executions = runner.run(
        run_id=manifest.run_id,
        samples=samples,
        test=test_record,
        target=target,
        ledger=ledger,
        timeout_s=timeout_s,
        strict_lock=strict_lock,
        registry=registry,
        **run_kwargs,
    )
    samples_by_id = {sample.sample_id: sample for sample in samples}
    evaluations = _build_evaluations(manifest, executions, samples_by_id)
    metric_results = _evaluate_records(
        executions=executions,
        evaluations=evaluations,
        evaluator_records=evaluator_records,
        registry=registry,
        strict_lock=strict_lock,
    )
    ledger.save_evaluations(manifest.run_id, evaluations)
    ledger.save_metric_results(manifest.run_id, metric_results)
    report = build_report(
        manifest,
        metric_results,
        evaluations=evaluations,
        registry=registry,
        aggregator=aggregator,
        aggregators=aggregators,
        strict_lock=strict_lock,
    )
    ledger.save_report(manifest.run_id, report)
    return EvalRunResult(
        run_id=manifest.run_id,
        manifest=manifest,
        executions=list(executions),
        evaluations=evaluations,
        metric_results=metric_results,
        ledger=ledger,
        report=report,
        compare_registry=registry,
        compare_aggregator=aggregator,
        compare_aggregators=aggregators,
        seed_consumed=bool(run_kwargs) and bool(
            getattr(
                runner,
                "last_seed_consumed",
                test_consumes_seed(test_record.target)
                or target_consumes_seed(target),
            )
        ),
    )


def _unique_refs(refs: Iterable[ArtifactRef]) -> list[ArtifactRef]:
    seen: set[tuple[str, str, str]] = set()
    unique: list[ArtifactRef] = []
    for ref in refs:
        key = (ref.artifact_id, ref.version, ref.digest)
        if key in seen:
            continue
        seen.add(key)
        unique.append(ref)
    return unique


def eval_run(
    dataset: Any,
    test: Any,
    evaluator: Any = None,
    target: Any = None,
    *,
    evaluators: Any = None,
    seed: int | None = None,
    seeds: Sequence[int] | None = None,
    benchmark_id: str = "default",
    runner: Runner | None = None,
    runtime: Literal["local", "mp"] | None = None,
    ledger: ExperimentLedger | None = None,
    registry: ComponentRegistry | None = None,
    strict_lock: bool = False,
    run_id: str | None = None,
    timeout_s: float | None = None,
    max_retries: int | None = None,
    retry_backoff_s: float | None = None,
    concurrency: int | None = None,
    trace_dir: str | Path | None = None,
    judge_config: dict[str, Any] | None = None,
    dataset_config: Mapping[str, Any] | None = None,
    target_config: Mapping[str, Any] | None = None,
    resources: Sequence[ResourceRef | Mapping[str, Any]] | None = None,
    resource_base_dir: str | Path | None = None,
    project_root: str | Path | None = None,
    expected_dataset_content_digest: str | None = None,
    target_fingerprint: str | None = None,
    target_ref: ArtifactRef | None = None,
    aggregator: Any = None,
    aggregators: Any = None,
    stage_id: str | None = None,
    experiment_id: str | None = None,
    family_id: str | None = None,
    claim_scope: ClaimScope | None = None,
    confirmatory_allowed: bool = False,
    tags: Sequence[str] | None = None,
    rerun_failed: bool = False,
) -> EvalRunResult:
    if seed is not None and seeds is not None:
        raise SchemaError("Provide either seed or seeds, not both")
    if seeds is None:
        seed_values = [42 if seed is None else seed]
    else:
        seed_values = list(seeds)
        if not seed_values:
            raise SchemaError("seeds must not be empty")
    if any(isinstance(value, bool) or not isinstance(value, int) for value in seed_values):
        raise SchemaError("seed values must be integers")
    if len(set(seed_values)) != len(seed_values):
        raise SchemaError("seeds must not contain duplicates")
    if not isinstance(benchmark_id, str) or not benchmark_id:
        raise SchemaError("benchmark_id must be a non-empty string")
    active_ledger = ledger if ledger is not None else ExperimentLedger()
    if run_id is not None:
        active_ledger._validate_run_id(run_id)
    if rerun_failed and run_id is None:
        raise SchemaError("rerun_failed requires an explicit run_id")
    manifest_metadata = _normalize_manifest_metadata(
        stage_id=stage_id,
        experiment_id=experiment_id,
        family_id=family_id,
        claim_scope=claim_scope,
        confirmatory_allowed=confirmatory_allowed,
        tags=tags,
    )
    normalized_dataset_config = normalize_runtime_config(
        dataset_config,
        label="dataset_config",
    )
    normalized_target_config = normalize_runtime_config(
        target_config,
        label="target_config",
    )
    explicit_resources = validate_resources(
        resources,
        base_dir=resource_base_dir,
    )
    if target_ref is not None and not isinstance(target_ref, ArtifactRef):
        raise SchemaError("target_ref must be an ArtifactRef or None")
    test_record = resolve_component(
        test,
        expected_kind="test",
        registry=registry,
        strict_lock=strict_lock,
    )
    target, target_ref = _prepare_eval_target(
        target,
        test_record=test_record,
        registry=registry,
        strict_lock=strict_lock,
        target_config=normalized_target_config,
        target_ref=target_ref,
        project_root=project_root,
    )
    dataset_record = resolve_component(
        dataset,
        expected_kind="dataset",
        registry=registry,
        strict_lock=strict_lock,
    )
    raw_samples = call_factory(
        dataset_record.target,
        normalized_dataset_config,
        label="Dataset",
        project_root=project_root,
    )
    samples = normalize_samples(raw_samples)
    content_digest = dataset_content_digest(samples)
    if (
        expected_dataset_content_digest is not None
        and not hmac.compare_digest(content_digest, expected_dataset_content_digest)
    ):
        raise DigestMismatchError(
            "Dataset content does not match the locked dataset_content_digest: "
            f"expected {expected_dataset_content_digest}, got {content_digest}",
            expected=expected_dataset_content_digest,
            actual=content_digest,
        )
    evaluator_records = _normalize_evaluators(
        evaluators,
        evaluator,
        registry=registry,
        strict_lock=strict_lock,
        require_any=False,
    )
    metric_refs = _unique_refs(
        ref
        for record in evaluator_records
        for ref in _evaluator_metric_refs(record)
    )
    declared_resources: list[Any] = list(resources or ())
    for record in evaluator_records:
        declared_resources.extend(_record_declared_resources(record))
    for metric_ref in metric_refs:
        try:
            metric_record = (
                registry.resolve_ref(
                    metric_ref,
                    kind="metric",
                    strict_lock=strict_lock,
                )
                if registry is not None
                else default_registry.resolve_ref(
                    metric_ref,
                    kind="metric",
                    strict_lock=strict_lock,
                )
            )
        except ArtifactNotFoundError:
            continue
        declared_resources.extend(_record_declared_resources(metric_record))
    resolved_resources = validate_resources(
        declared_resources,
        base_dir=resource_base_dir,
    )
    if explicit_resources and not resolved_resources:
        resolved_resources = explicit_resources

    if runner is not None and runtime is not None:
        raise SchemaError("Provide either runner or runtime, not both")
    if runner is None:
        selected_runtime = runtime or "local"
        if selected_runtime not in ("local", "mp"):
            raise SchemaError(f"Unknown runtime: {selected_runtime!r}")
        if selected_runtime == "mp":
            runner = MultiprocessingRunner(
                concurrency if concurrency is not None else 1,
                timeout_s=timeout_s,
                trace_dir=trace_dir,
                max_retries=0 if max_retries is None else max_retries,
                retry_backoff_s=0.0 if retry_backoff_s is None else retry_backoff_s,
            )
        else:
            runner = LocalRunner(
                concurrency if concurrency is not None else 1,
                timeout_s=timeout_s,
                trace_dir=trace_dir,
                max_retries=0 if max_retries is None else max_retries,
                retry_backoff_s=0.0 if retry_backoff_s is None else retry_backoff_s,
            )
    elif concurrency is not None or max_retries is not None or retry_backoff_s is not None:
        raise SchemaError(
            "concurrency/max_retries/retry_backoff_s cannot be combined with an explicit runner"
        )

    base_run_id = run_id if run_id is not None else f"run-{uuid.uuid4().hex[:12]}"
    single_seed = len(seed_values) == 1
    results: list[EvalRunResult] = []
    for seed_value in seed_values:
        if single_seed:
            current_run_id = base_run_id
        else:
            current_run_id = f"{base_run_id}-seed-{seed_value}"
            active_ledger._validate_run_id(current_run_id)
        result = _run_one_seed(
            run_id=current_run_id,
            seed=seed_value,
            benchmark_id=benchmark_id,
            dataset_record=dataset_record,
            dataset_content=content_digest,
            samples=samples,
            test_record=test_record,
            evaluator_records=evaluator_records,
            metric_refs=metric_refs,
            target=target,
            target_fingerprint=target_fingerprint,
            target_ref=target_ref,
            runner=runner,
            ledger=active_ledger,
            strict_lock=strict_lock,
            timeout_s=timeout_s,
            judge_config=judge_config,
            registry=registry,
            aggregator=aggregator,
            aggregators=aggregators,
            dataset_config=normalized_dataset_config,
            target_config=normalized_target_config,
            resources=resolved_resources,
            manifest_metadata=manifest_metadata,
            rerun_failed=rerun_failed,
        )
        results.append(result)
    if len(results) == 1:
        return results[0]
    primary = results[0]
    comparison = active_ledger.compare(
        [result.run_id for result in results],
        registry=registry,
        strict_lock=strict_lock,
        aggregator=aggregator,
        aggregators=aggregators,
    )
    return EvalRunResult(
        run_id=primary.run_id,
        manifest=primary.manifest,
        executions=primary.executions,
        evaluations=primary.evaluations,
        metric_results=primary.metric_results,
        ledger=active_ledger,
        run_ids=tuple(result.run_id for result in results),
        runs=tuple(results),
        comparison=comparison,
        report=primary.report,
        compare_registry=registry,
        compare_aggregator=aggregator,
        compare_aggregators=aggregators,
        seed_consumed=primary.seed_consumed,
    )


def re_eval(
    run_id: str,
    evaluators: Any = None,
    *,
    evaluator: Any = None,
    strict_lock: bool = False,
    ledger: ExperimentLedger | None = None,
    registry: ComponentRegistry | None = None,
    new_run_id: str | None = None,
    aggregator: Any = None,
    aggregators: Any = None,
) -> EvalRunResult:
    active_ledger = ledger if ledger is not None else ExperimentLedger()
    source_manifest, source_executions, source_evaluations, _ = active_ledger.verify_run(
        run_id,
        strict_lock=strict_lock,
        registry=registry,
        allow_unresolved=True,
        allow_metric_errors=True,
    )
    evaluator_records = _normalize_evaluators(
        evaluators,
        evaluator,
        registry=registry,
        strict_lock=strict_lock,
        require_any=True,
    )
    metric_refs = _unique_refs(
        ref
        for record in evaluator_records
        for ref in _evaluator_metric_refs(record)
    )
    if new_run_id is None:
        new_run_id = f"{source_manifest.run_id}-re-eval-{uuid.uuid4().hex[:8]}"
    active_ledger._validate_run_id(new_run_id)
    if new_run_id == source_manifest.run_id:
        raise SchemaError("re_eval must write to a new run_id; source artifacts are immutable")

    content_digest = source_manifest.dataset_content_digest
    if content_digest is None:
        content_digest = dataset_content_digest(source_evaluations)
    new_manifest = source_manifest.model_copy(
        update={
            "run_id": new_run_id,
            "created_at": datetime.now(UTC),
            "evaluators": [record.ref for record in evaluator_records],
            "metrics": list(metric_refs),
            "dataset_content_digest": content_digest,
            "runtime_config_digest": sha256_obj(
                {
                    "mode": "re_eval",
                    "source_run_id": source_manifest.run_id,
                }
            ),
            "env_digest": _environment_digest(),
        }
    )
    new_manifest = active_ledger.save_manifest(new_manifest)
    copied_executions = [
        record.model_copy(update={"run_id": new_manifest.run_id})
        for record in source_executions
    ]
    active_ledger.save_executions(new_manifest.run_id, copied_executions)
    source_eval_by_sample = {
        record.sample_id: record
        for record in source_evaluations
    }
    evaluations = _build_evaluations(
        new_manifest,
        copied_executions,
        samples_by_id=None,
        source_evaluations=source_eval_by_sample,
    )
    active_ledger.save_evaluations(new_manifest.run_id, evaluations)
    metric_results = _evaluate_records(
        executions=copied_executions,
        evaluations=evaluations,
        evaluator_records=evaluator_records,
        registry=registry,
        strict_lock=strict_lock,
    )
    active_ledger.save_metric_results(new_manifest.run_id, metric_results)
    report = build_report(
        new_manifest,
        metric_results,
        evaluations=evaluations,
        registry=registry,
        aggregator=aggregator,
        aggregators=aggregators,
        strict_lock=strict_lock,
    )
    active_ledger.save_report(new_manifest.run_id, report)
    return EvalRunResult(
        run_id=new_manifest.run_id,
        manifest=new_manifest,
        executions=copied_executions,
        evaluations=evaluations,
        metric_results=metric_results,
        ledger=active_ledger,
        reeval_of=source_manifest.run_id,
        report=report,
        compare_registry=registry,
        compare_aggregator=aggregator,
        compare_aggregators=aggregators,
    )


def compare(
    run_ids: Sequence[str] | str,
    *,
    ledger: ExperimentLedger | None = None,
    strict_lock: bool = False,
    registry: ComponentRegistry | None = None,
    aggregator: Any = None,
    aggregators: Any = None,
    family: str | None = None,
    contrasts: Any = None,
    correction: str = "holm",
    bootstrap_resamples: int = 2000,
    bootstrap_seed: int = 42,
    metrics: Sequence[str] | None = None,
) -> ComparisonResult:
    active_ledger = ledger if ledger is not None else ExperimentLedger()
    return active_ledger.compare(
        run_ids,
        strict_lock=strict_lock,
        registry=registry,
        aggregator=aggregator,
        aggregators=aggregators,
        family=family,
        contrasts=contrasts,
        correction=correction,
        bootstrap_resamples=bootstrap_resamples,
        bootstrap_seed=bootstrap_seed,
        metrics=metrics,
    )


def compare_family(
    run_ids: Sequence[str] | str,
    *,
    contrasts: Any = None,
    family: str = "family",
    correction: str = "holm",
    ledger: ExperimentLedger | None = None,
    strict_lock: bool = False,
    registry: ComponentRegistry | None = None,
    aggregator: Any = None,
    aggregators: Any = None,
    bootstrap_resamples: int = 2000,
    bootstrap_seed: int = 42,
    metrics: Sequence[str] | None = None,
) -> ComparisonResult:
    """Compare runs as a declared family with paired statistics and p adjustment."""
    if family is None or not str(family).strip():
        raise SchemaError("compare_family requires a non-empty family name")
    return compare(
        run_ids,
        ledger=ledger,
        strict_lock=strict_lock,
        registry=registry,
        aggregator=aggregator,
        aggregators=aggregators,
        family=str(family),
        contrasts=contrasts,
        correction=correction,
        bootstrap_resamples=bootstrap_resamples,
        bootstrap_seed=bootstrap_seed,
        metrics=metrics,
    )


__all__ = [
    "ComparisonResult",
    "EvalRunResult",
    "ExperimentLedger",
    "MetricComparison",
    "compare",
    "compare_family",
    "eval_run",
    "re_eval",
]
