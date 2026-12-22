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
    call_target_builder,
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
    import evalkit.core.registry as registry_module
    import evalkit.core.runner as runner
    import evalkit.core.targets as targets

    assert evalkit.call_target_builder is targets.call_target_builder
    assert evalkit.resolve_target is targets.resolve_target
    assert not hasattr(runner, "call_target_builder")
    assert not hasattr(runner, "resolve_target")
    assert registry_module.resolve_component is runner.resolve_component
    assert targets.resolve_component is registry_module.resolve_component
    assert "resolve_component" in registry_module.__all__
    assert "resolve_component" in runner.__all__


def test_call_target_builder_protocol_and_fail_closed_errors() -> None:
    config = {"variant": "runtime"}

    def no_params():
        return "default"

    def config_param(config=None):
        return config

    def positional_only(config=None, /):
        return config

    def keyword_only(*, config=None):
        return config

    def kwargs_factory(**kwargs):
        return kwargs

    def unrelated_optional(variant="default"):
        return variant

    def unrelated_required(cfg):
        return cfg

    def two_required(a, b):
        return (a, b)

    assert call_target_builder(no_params, config) == "default"
    assert call_target_builder(config_param, config) == config
    assert call_target_builder(positional_only, config) == config
    assert call_target_builder(keyword_only, config) == config
    assert call_target_builder(kwargs_factory, config) == {"config": config}
    assert call_target_builder(unrelated_optional, config) == "default"
    with pytest.raises(SchemaError, match="unsupported required parameter"):
        call_target_builder(unrelated_required, config)
    with pytest.raises(SchemaError, match="unsupported required parameter"):
        call_target_builder(two_required, config)
    with pytest.raises(SchemaError, match="callable factory"):
        call_target_builder("not-callable", config)


def test_target_decorator_config_is_locked_identity_not_runtime_config() -> None:
    registry_a = ComponentRegistry()
    registry_b = ComponentRegistry()

    def _make(registry: ComponentRegistry, locked: dict[str, Any]):
        @eval_target(
            "locked_config_adapter",
            version="1.0.0",
            config=locked,
            registry=registry,
        )
        def build_target(config=None):
            return {"received": config, "locked": locked}

        return build_target

    locked_a = _make(registry_a, {"variant": "a"})
    locked_b = _make(registry_b, {"variant": "b"})
    assert locked_a.__evalkit_ref__.digest != locked_b.__evalkit_ref__.digest
    assert locked_a.__evalkit_metadata__["config"] == {"variant": "a"}

    runtime = {"variant": "runtime"}
    adapter, record = resolve_target(
        locked_a.__evalkit_ref__,
        registry=registry_a,
        strict_lock=True,
        config=runtime,
    )
    assert record.ref == locked_a.__evalkit_ref__
    assert record.metadata["config"] == {"variant": "a"}
    assert adapter == {"received": runtime, "locked": {"variant": "a"}}

    default_adapter, _ = resolve_target(
        locked_a.__evalkit_ref__,
        registry=registry_a,
        strict_lock=True,
    )
    assert default_adapter == {"received": None, "locked": {"variant": "a"}}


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
