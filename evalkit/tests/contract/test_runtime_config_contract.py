"""Contract tests for declarative runtime dataset/target configs (TASK-017)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from evalkit.core import (
    ArtifactRef,
    ComponentRegistry,
    ExperimentLedger,
    RunManifest,
    SchemaError,
    dataset as eval_dataset,
    eval_run,
    evaluator as eval_evaluator,
    metric as eval_metric,
    run_benchmark,
    target as eval_target,
    test as eval_test,
)


def _ref(ref: ArtifactRef) -> dict[str, Any]:
    return ref.model_dump(mode="json")


def _register_benchmark_components(
    registry: ComponentRegistry,
) -> dict[str, ArtifactRef]:
    @eval_dataset("cfg_ds", version="1.0.0", registry=registry)
    def load_data(config=None):
        label = (config or {}).get("label", "default")
        samples = (config or {}).get("samples") or [
            {"sample_id": "fallback", "input": {"label": label}}
        ]
        return samples

    @eval_target("cfg_target", version="1.0.0", registry=registry)
    def build_target(config=None):
        class Adapter:
            label = (config or {}).get("label", "target-default")

            def predict(self, sample):
                return {"target_label": self.label, "input": dict(sample.input)}

        return Adapter()

    @eval_test("cfg_test", version="1.0.0", registry=registry)
    def run_test(sample, target):
        return {
            "target_label": target.label,
            "dataset_label": sample.input.get("label"),
            "sample_id": sample.sample_id,
        }

    @eval_metric("cfg_metric", version="1.0.0", registry=registry)
    def cfg_metric(record):
        return {"score": 1.0}

    @eval_evaluator(
        "cfg_eval",
        version="1.0.0",
        metrics=[cfg_metric],
        registry=registry,
    )
    def cfg_eval(record):
        return [cfg_metric(record)]

    return {
        "dataset": load_data.__evalkit_ref__,
        "target": build_target.__evalkit_ref__,
        "test": run_test.__evalkit_ref__,
        "metric": cfg_metric.__evalkit_ref__,
        "evaluator": cfg_eval.__evalkit_ref__,
    }


def test_eval_run_passes_dataset_config_and_records_manifest_configs(
    tmp_path: Path,
) -> None:
    registry = ComponentRegistry()
    refs = _register_benchmark_components(registry)
    dataset_config = {
        "label": "injected",
        "samples": [
            {
                "sample_id": "s1",
                "input": {"label": "from-config"},
                "reference": {"answer": "a"},
            }
        ],
    }
    target_config = {"label": "runtime-target"}
    ledger = ExperimentLedger(tmp_path / "runs")

    result = eval_run(
        dataset=refs["dataset"],
        test=refs["test"],
        evaluator=refs["evaluator"],
        target={"marker": "legacy"},
        ledger=ledger,
        registry=registry,
        strict_lock=True,
        run_id="cfg-eval-run",
        seed=7,
        dataset_config=dataset_config,
        target_config=target_config,
    )
    assert [item.sample_id for item in result.executions] == ["s1"]
    assert result.manifest.dataset_config == dataset_config
    assert result.manifest.target_config == target_config
    loaded = ledger.load_manifest("cfg-eval-run", strict_lock=True)
    assert loaded.dataset_config == dataset_config
    assert loaded.target_config == target_config
    ledger.verify_run(
        "cfg-eval-run",
        strict_lock=True,
        registry=registry,
    )


def test_benchmark_declares_configs_and_call_override_wins(tmp_path: Path) -> None:
    registry = ComponentRegistry()
    refs = _register_benchmark_components(registry)
    payload = {
        "schema_version": "1.0.0",
        "benchmark_id": "cfg-bench",
        "dataset": _ref(refs["dataset"]),
        "test": _ref(refs["test"]),
        "target": _ref(refs["target"]),
        "evaluators": [_ref(refs["evaluator"])],
        "metrics": [_ref(refs["metric"])],
        "seeds": [11],
        "dataset_config": {
            "label": "spec-dataset",
            "samples": [
                {
                    "sample_id": "spec-sample",
                    "input": {"label": "spec-input"},
                }
            ],
        },
        "target_config": {"label": "spec-target"},
    }
    ledger = ExperimentLedger(tmp_path / "runs")

    result = run_benchmark(
        payload,
        ledger=ledger,
        registry=registry,
        run_id="cfg-bench-spec",
    )
    assert [item.sample_id for item in result.executions] == ["spec-sample"]
    assert result.manifest.dataset_config == payload["dataset_config"]
    assert result.manifest.target_config == payload["target_config"]
    assert result.executions[0].prediction["target_label"] == "spec-target"

    override_dataset = {
        "label": "override-dataset",
        "samples": [
            {
                "sample_id": "override-sample",
                "input": {"label": "override-input"},
            }
        ],
    }
    override_target = {"label": "override-target"}
    overridden = run_benchmark(
        payload,
        dataset_config=override_dataset,
        target_config=override_target,
        ledger=ledger,
        registry=registry,
        run_id="cfg-bench-override",
    )
    assert [item.sample_id for item in overridden.executions] == ["override-sample"]
    assert overridden.manifest.dataset_config == override_dataset
    assert overridden.manifest.target_config == override_target
    assert overridden.executions[0].prediction["target_label"] == "override-target"
    ledger.verify_run(
        "cfg-bench-override",
        strict_lock=True,
        registry=registry,
    )


def test_dataset_config_protocol_and_validation(tmp_path: Path) -> None:
    registry = ComponentRegistry()

    @eval_dataset("cfg_protocol_ds", version="1.0.0", registry=registry)
    def load_data(**kwargs):
        config = kwargs.get("config") or {}
        return config.get("samples", [])

    @eval_dataset("cfg_bad_ds", version="1.0.0", registry=registry)
    def bad_data(payload):
        return payload

    @eval_dataset("cfg_optional_ds", version="1.0.0", registry=registry)
    def optional_data(variant="default"):
        return [{"sample_id": variant, "input": {}}]

    @eval_test("cfg_protocol_test", version="1.0.0", registry=registry)
    def run_test(sample, target):
        return {"sample_id": sample.sample_id}

    ledger = ExperimentLedger(tmp_path / "runs")
    config = {"samples": [{"sample_id": "kwargs-sample", "input": {}}]}
    result = eval_run(
        dataset=load_data,
        test=run_test,
        target={"t": 1},
        ledger=ledger,
        registry=registry,
        run_id="cfg-protocol-run",
        dataset_config=config,
    )
    assert result.executions[0].sample_id == "kwargs-sample"

    with pytest.raises(SchemaError, match="unsupported required parameter"):
        eval_run(
            dataset=bad_data,
            test=run_test,
            target={"t": 1},
            ledger=ledger,
            registry=registry,
            run_id="cfg-bad-run",
            dataset_config={"payload": "x"},
        )
    assert not ledger.exists("cfg-bad-run")

    optional = eval_run(
        dataset=optional_data,
        test=run_test,
        target={"t": 1},
        ledger=ledger,
        registry=registry,
        run_id="cfg-optional-run",
        dataset_config={"variant": "should-not-bind"},
    )
    assert optional.executions[0].sample_id == "default"

    with pytest.raises(SchemaError, match="must be a mapping"):
        eval_run(
            dataset=load_data,
            test=run_test,
            target={"t": 1},
            ledger=ledger,
            registry=registry,
            run_id="cfg-invalid-run",
            dataset_config=["not-a-mapping"],  # type: ignore[arg-type]
        )
    with pytest.raises(SchemaError):
        eval_run(
            dataset=load_data,
            test=run_test,
            target={"t": 1},
            ledger=ledger,
            registry=registry,
            run_id="cfg-unserializable-run",
            dataset_config={"value": object()},
        )


def test_legacy_manifest_without_runtime_configs_still_loads() -> None:
    ref = ArtifactRef(
        artifact_id="legacy_ds",
        version="1.0.0",
        digest="sha256:" + "a" * 64,
    )
    legacy_payload = {
        "run_id": "legacy-run",
        "created_at": "2026-01-01T00:00:00Z",
        "seed": 42,
        "benchmark_id": "legacy",
        "dataset": _ref(ref),
        "dataset_content_digest": "sha256:" + "b" * 64,
        "test": _ref(ref),
        "target": None,
        "evaluators": [],
        "metrics": [],
        "target_fingerprint": "sha256:" + "c" * 64,
        "runtime_name": "local",
        "runtime_config_digest": "sha256:" + "d" * 64,
        "env_digest": "sha256:" + "e" * 64,
        "judge_config": None,
    }
    manifest = RunManifest.model_validate(legacy_payload)
    assert manifest.dataset_config is None
    assert manifest.target_config is None
    assert manifest.resources == []
