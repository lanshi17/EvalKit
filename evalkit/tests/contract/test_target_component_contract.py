"""Contract tests for locked target adapter components."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
import yaml

from evalkit.core import (
    ArtifactNotFoundError,
    ArtifactRef,
    BenchmarkSpec,
    ComponentRegistry,
    DigestMismatchError,
    ExperimentLedger,
    SchemaError,
    dataset as eval_dataset,
    evaluator as eval_evaluator,
    load_benchmark,
    metric as eval_metric,
    resolve_target,
    run_benchmark,
    target as eval_target,
    test as eval_test,
)


def test_target_factory_helpers_have_clean_core_boundary_and_root_export() -> None:
    import evalkit
    import evalkit.core.runner as runner
    import evalkit.core.targets as targets

    assert evalkit.call_target_builder is targets.call_target_builder
    assert evalkit.resolve_target is targets.resolve_target
    assert not hasattr(runner, "call_target_builder")
    assert not hasattr(runner, "resolve_target")


def _ref(ref: ArtifactRef) -> dict[str, Any]:
    return ref.model_dump(mode="json")


def _register_benchmark_components(
    registry: ComponentRegistry,
    *,
    target_config: dict[str, Any] | None = None,
) -> dict[str, ArtifactRef]:
    @eval_dataset("locked_target_ds", version="1.0.0", registry=registry)
    def load_data():
        return [
            {
                "sample_id": "s1",
                "input": {"question": "q"},
                "reference": {"answer": "a"},
            }
        ]

    @eval_test("locked_target_test", version="1.0.0", registry=registry)
    def run_test(sample, target):
        return {"answer": target.answer(sample)}

    @eval_metric("locked_target_metric", version="1.0.0", registry=registry)
    def locked_metric(record):
        return {
            "score": 1.0 if record.prediction["answer"] == "a" else 0.0,
            "details": {"answer": record.prediction["answer"]},
        }

    @eval_evaluator(
        "locked_target_eval",
        version="1.0.0",
        metrics=[locked_metric],
        registry=registry,
    )
    def locked_eval(record):
        return [locked_metric(record)]

    @eval_target(
        "locked_target_adapter",
        version="1.0.0",
        config=target_config,
        registry=registry,
    )
    def build_target(config=None):
        answer = (config or {}).get("answer", "wrong")

        class Adapter:
            def answer(self, sample):
                return answer

        return Adapter()

    return {
        "dataset": load_data.__evalkit_ref__,
        "test": run_test.__evalkit_ref__,
        "metric": locked_metric.__evalkit_ref__,
        "evaluator": locked_eval.__evalkit_ref__,
        "target": build_target.__evalkit_ref__,
    }


def test_target_decorator_resolve_target_and_benchmark_lock(tmp_path: Path) -> None:
    registry = ComponentRegistry()
    refs = _register_benchmark_components(registry)
    target_ref = refs["target"]
    assert target_ref.artifact_id == "locked_target_adapter"
    assert registry.resolve_ref(target_ref, kind="target", strict_lock=True).kind == "target"

    adapter, record = resolve_target(
        target_ref,
        registry=registry,
        strict_lock=True,
        config={"answer": "a"},
    )
    assert record.ref == target_ref
    assert adapter.answer({"input": {}}) == "a"

    payload = {
        "schema_version": "1.0.0",
        "benchmark_id": "target-locked-bench",
        "dataset": _ref(refs["dataset"]),
        "test": _ref(refs["test"]),
        "target": _ref(target_ref),
        "evaluators": [_ref(refs["evaluator"])],
        "metrics": [_ref(refs["metric"])],
    }
    benchmark_path = tmp_path / "bench.yaml"
    benchmark_path.write_text(
        yaml.safe_dump(payload, sort_keys=False),
        encoding="utf-8",
    )
    spec = load_benchmark(benchmark_path)
    assert isinstance(spec, BenchmarkSpec)
    assert spec.target == target_ref

    ledger = ExperimentLedger(tmp_path / "runs")
    result = run_benchmark(
        spec,
        target_config={"answer": "a"},
        ledger=ledger,
        registry=registry,
        run_id="target-locked-run",
    )
    assert result.manifest.target == target_ref
    assert result.manifest.target_fingerprint == target_ref.digest
    assert result.executions[0].prediction == {"answer": "a"}
    assert result.report is not None
    assert result.report.metrics[0].value == pytest.approx(1.0)
    assert result.metric_results[0].details["answer"] == "a"
    ledger.verify_run(
        "target-locked-run",
        strict_lock=True,
        registry=registry,
    )

    with pytest.raises(SchemaError):
        run_benchmark(
            spec,
            target="dummy",
            ledger=ledger,
            registry=registry,
            run_id="target-conflict",
        )

    tampered = dict(payload)
    tampered["target"] = {
        **payload["target"],
        "digest": "sha256:" + "0" * 64,
    }
    with pytest.raises(DigestMismatchError):
        run_benchmark(
            tampered,
            ledger=ledger,
            registry=registry,
            run_id="target-tampered",
        )
    assert not ledger.exists("target-tampered")

    without_target = ComponentRegistry()
    for key in ("dataset", "test", "metric", "evaluator"):
        ref = refs[key]
        record = registry.resolve_ref(ref)
        without_target.register(record.kind, record.ref, record.target)
    with pytest.raises(ArtifactNotFoundError):
        ledger.verify_run(
            "target-locked-run",
            strict_lock=True,
            registry=without_target,
        )
