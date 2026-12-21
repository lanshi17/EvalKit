"""Contract tests for V1.1 fail-closed reproducibility hardening (TASK-009)."""

from __future__ import annotations

import math
import time
from pathlib import Path
from typing import Any

import pytest

from evalkit.core import (
    ArtifactNotFoundError,
    ArtifactRef,
    ComponentRegistry,
    DigestMismatchError,
    ExperimentLedger,
    LocalRunner,
    MetricSpec,
    RegistryConflictError,
    SchemaError,
    aggregator as eval_aggregator,
    dataset as eval_dataset,
    eval_run,
    evaluator as eval_evaluator,
    metric as eval_metric,
    re_eval,
    sha256_callable,
    sha256_obj,
    test as eval_test,
)
from evalkit.core.contracts import sample_fingerprint


def _bundle(registry: ComponentRegistry, *, metadata: dict[str, Any] | None = None):
    @eval_dataset("hard_ds", version="1.0.0", registry=registry)
    def load_data():
        return [
            {
                "sample_id": "s1",
                "input": {"q": 1},
                "reference": {"answer": "a"},
                "metadata": {"gold_version": "v1", "request_id": "req-1"},
            },
            {
                "sample_id": "s2",
                "input": {"q": 2},
                "reference": {"answer": "b"},
                "metadata": {"gold_version": "v2", "request_id": "req-2"},
            },
        ]

    @eval_test("hard_test", version="1.0.0", registry=registry)
    def run_test(sample, target):
        return {"answer": sample.reference["answer"]}

    @eval_metric("hard_metric", version="1.0.0", registry=registry)
    def hard_metric(record):
        return {
            "score": 1.0 if record.prediction["answer"] == record.reference["answer"] else 0.0,
            "details": {"gold_version": record.metadata.get("gold_version")},
        }

    @eval_evaluator("hard_eval", version="1.0.0", metrics=[hard_metric], registry=registry)
    def evaluate(record):
        return [hard_metric(record)]

    return load_data, run_test, hard_metric, evaluate


def test_compare_applies_metric_spec_aggregation_and_custom_aggregator(tmp_path: Path) -> None:
    registry = ComponentRegistry()

    @eval_dataset("agg_ds", version="1.0.0", registry=registry)
    def load_data():
        return [
            {"sample_id": "s1", "input": {}, "reference": {"answer": "a"}},
            {"sample_id": "s2", "input": {}, "reference": {"answer": "a"}},
        ]

    @eval_test("agg_test", version="1.0.0", registry=registry)
    def run_test(sample, target):
        return {"answer": sample.sample_id}

    @eval_metric(
        "micro",
        version="1.0.0",
        aggregation="micro_f1",
        registry=registry,
    )
    def micro(record):
        if record.sample_id == "s1":
            return {"score": 0.5, "details": {"tp": 1, "fp": 1, "fn": 0}}
        return {"score": 0.8, "details": {"tp": 2, "fp": 0, "fn": 1}}

    @eval_evaluator("agg_eval", version="1.0.0", metrics=[micro], registry=registry)
    def evaluate(record):
        return [micro(record)]

    @eval_aggregator("agg_max", version="1.0.0", registry=registry)
    def agg_max(scores):
        return {"score": max(scores), "details": {"seen": len(scores)}}

    ledger = ExperimentLedger(tmp_path / "runs")
    result = eval_run(
        dataset=load_data,
        test=run_test,
        evaluator=evaluate,
        target="dummy",
        ledger=ledger,
        registry=registry,
        run_id="agg-run",
    )
    comparison = ledger.compare("agg-run", registry=registry)
    stats = comparison["micro"]
    assert stats["aggregation"] == "micro_f1"
    assert stats["mean"] == pytest.approx(6.0 / 8.0)
    assert stats["per_run"]["agg-run"]["status"] == "ok"
    assert stats["per_run"]["agg-run"]["mean"] == pytest.approx(6.0 / 8.0)
    assert stats["per_run"]["agg-run"]["details"]["tp"] == pytest.approx(3.0)

    custom = ledger.compare(
        "agg-run",
        registry=registry,
        aggregator=agg_max,
    )["micro"]
    assert custom["mean"] == pytest.approx(0.8)
    assert custom["per_run"]["agg-run"]["details"]["seen"] == 2
    assert custom["per_run"]["agg-run"]["aggregator_ref"]["artifact_id"] == "agg_max"
    assert result.report.metrics[0].value == pytest.approx(6.0 / 8.0)


def test_runner_resume_key_includes_sample_fingerprint(tmp_path: Path) -> None:
    registry = ComponentRegistry()
    calls = [0]

    @eval_test("resume_test", version="1.0.0", registry=registry)
    def run_test(sample, target):
        calls[0] += 1
        return {"answer": f"{sample.input['id']}-{calls[0]}"}

    @eval_dataset("resume_ds", version="1.0.0", registry=registry)
    def load_data():
        return []

    ledger = ExperimentLedger(tmp_path / "runs")
    runner = LocalRunner()
    first = runner.run(
        run_id="resume-fp",
        samples=[{"sample_id": "s1", "input": {"id": 1}, "reference": {"answer": "1"}}],
        test=run_test,
        target="dummy",
        ledger=ledger,
        registry=registry,
    )
    assert first[0].sample_fingerprint == sample_fingerprint({"id": 1}, {"answer": "1"})
    assert calls[0] == 1
    reused = runner.run(
        run_id="resume-fp",
        samples=[{"sample_id": "s1", "input": {"id": 1}, "reference": {"answer": "1"}}],
        test=run_test,
        target="dummy",
        ledger=ledger,
        registry=registry,
    )
    assert calls[0] == 1
    assert reused[0].sample_fingerprint == first[0].sample_fingerprint
    changed = runner.run(
        run_id="resume-fp",
        samples=[{"sample_id": "s1", "input": {"id": 2}, "reference": {"answer": "2"}}],
        test=run_test,
        target="dummy",
        ledger=ledger,
        registry=registry,
    )
    assert calls[0] == 2
    assert changed[0].sample_fingerprint == sample_fingerprint({"id": 2}, {"answer": "2"})
    assert len(ledger.load_executions("resume-fp")) == 1


def test_strict_verify_rejects_changed_content_or_fingerprint(tmp_path: Path) -> None:
    registry = ComponentRegistry()
    load_data, run_test, _, evaluate = _bundle(registry)
    ledger = ExperimentLedger(tmp_path / "runs")
    result = eval_run(
        dataset=load_data,
        test=run_test,
        evaluator=evaluate,
        target="dummy",
        ledger=ledger,
        registry=registry,
        run_id="lock-run",
    )
    assert result.manifest.dataset_content_digest is not None
    ledger.verify_run("lock-run", strict_lock=True, registry=registry)

    evaluations = ledger.load_evaluations("lock-run")
    tampered = [
        evaluations[0].model_copy(update={"input": {"q": 999}}),
        *evaluations[1:],
    ]
    ledger.save_evaluations("lock-run", tampered)
    with pytest.raises(DigestMismatchError):
        ledger.verify_run("lock-run", strict_lock=True, registry=registry)

    metadata_tampered = [
        evaluations[0].model_copy(update={"metadata": {"tampered": True}}),
        *evaluations[1:],
    ]
    ledger.save_evaluations("lock-run", metadata_tampered)
    with pytest.raises(DigestMismatchError):
        ledger.verify_run("lock-run", strict_lock=True, registry=registry)


def test_dataset_content_change_blocks_same_run_id_manifest(tmp_path: Path) -> None:
    registry = ComponentRegistry()
    payload = [{"sample_id": "s1", "input": {"id": 1}, "reference": {"answer": "1"}}]
    calls = [0]

    @eval_dataset("mut_ds", version="1.0.0", registry=registry)
    def load_data():
        return list(payload)

    @eval_test("mut_test", version="1.0.0", registry=registry)
    def run_test(sample, target):
        calls[0] += 1
        return {"answer": sample.input["id"]}

    @eval_metric("mut_metric", version="1.0.0", registry=registry)
    def mut_metric(record):
        return {"score": 1.0}

    @eval_evaluator("mut_eval", version="1.0.0", metrics=[mut_metric], registry=registry)
    def mut_eval(record):
        return [mut_metric(record)]

    ledger = ExperimentLedger(tmp_path / "runs")
    eval_run(
        dataset=load_data,
        test=run_test,
        evaluator=mut_eval,
        target="dummy",
        ledger=ledger,
        registry=registry,
        run_id="mut-run",
    )
    assert calls[0] == 1
    payload[0]["input"] = {"id": 99}
    with pytest.raises(RegistryConflictError):
        eval_run(
            dataset=load_data,
            test=run_test,
            evaluator=mut_eval,
            target="dummy",
            ledger=ledger,
            registry=registry,
            run_id="mut-run",
        )
    assert calls[0] == 1


def test_strict_verify_requires_resolvable_refs_with_opt_out(tmp_path: Path) -> None:
    registry = ComponentRegistry()
    load_data, run_test, _, evaluate = _bundle(registry)
    ledger = ExperimentLedger(tmp_path / "runs")
    result = eval_run(
        dataset=load_data,
        test=run_test,
        evaluator=evaluate,
        target="dummy",
        ledger=ledger,
        registry=registry,
        run_id="resolve-run",
    )
    assert result.report is not None
    ledger.verify_run("resolve-run", strict_lock=True, registry=registry)
    with pytest.raises(ArtifactNotFoundError):
        ledger.verify_run(
            "resolve-run",
            strict_lock=True,
            registry=ComponentRegistry(),
        )
    manifest, executions, evaluations, metric_results = ledger.verify_run(
        "resolve-run",
        strict_lock=True,
        registry=ComponentRegistry(),
        allow_unresolved=True,
    )
    assert manifest.run_id == "resolve-run"
    assert len(executions) == 2
    assert len(evaluations) == 2
    assert len(metric_results) == 2


def test_sample_metadata_is_persisted_and_visible_to_evaluators(tmp_path: Path) -> None:
    registry = ComponentRegistry()
    load_data, run_test, _, evaluate = _bundle(registry)
    ledger = ExperimentLedger(tmp_path / "runs")

    @eval_metric("meta_check", version="1.0.0", registry=registry)
    def meta_check(record):
        return {
            "score": 1.0 if record.metadata.get("request_id") else 0.0,
            "details": {"request_id": record.metadata.get("request_id")},
        }

    @eval_evaluator("meta_eval", version="1.0.0", metrics=[meta_check], registry=registry)
    def meta_eval(record):
        return [meta_check(record)]

    result = eval_run(
        dataset=load_data,
        test=run_test,
        evaluator=meta_eval,
        target="dummy",
        ledger=ledger,
        registry=registry,
        run_id="meta-run",
    )
    assert [item.metadata["gold_version"] for item in result.evaluations] == ["v1", "v2"]
    assert all(item.score == 1.0 for item in result.metric_results)
    persisted = ledger.load_evaluations("meta-run")
    assert persisted[0].metadata == {"gold_version": "v1", "request_id": "req-1"}
    ledger.verify_run("meta-run", strict_lock=True, registry=registry)
    upgraded = re_eval(
        "meta-run",
        [meta_eval],
        strict_lock=True,
        ledger=ledger,
        registry=registry,
        new_run_id="meta-reeval",
    )
    assert upgraded.evaluations[1].metadata["request_id"] == "req-2"
    assert ledger.verify_run("meta-reeval", strict_lock=True, registry=registry)[0].run_id == "meta-reeval"


def test_component_config_participates_in_digest_and_verification() -> None:
    def make_metric(registry: ComponentRegistry, config: dict[str, Any]):
        @eval_metric(
            "config_metric",
            version="1.0.0",
            config=config,
            registry=registry,
        )
        def metric_impl(record):
            return {"score": 1.0}

        return metric_impl

    first = make_metric(ComponentRegistry(), {"threshold": 0.5})
    second = make_metric(ComponentRegistry(), {"threshold": 0.9})
    assert first.__evalkit_ref__.digest != second.__evalkit_ref__.digest
    assert first.__evalkit_ref__.digest == sha256_callable(
        first,
        config={"threshold": 0.5},
    )
    assert first.__evalkit_ref__.digest != sha256_callable(first)

    registry = ComponentRegistry()
    original = make_metric(ComponentRegistry(), {"threshold": 0.5})
    ref = ArtifactRef(
        artifact_id="tampered_metric",
        version="1.0.0",
        digest=sha256_callable(original, config={"threshold": 0.5}),
    )
    registry.register(
        "metric",
        ref,
        original,
        metadata={"config": {"threshold": 0.9}},
    )
    with pytest.raises(DigestMismatchError):
        registry.resolve_ref(ref, kind="metric")

    agg_registry = ComponentRegistry()

    @eval_aggregator("opts_agg", version="1.0.0", method="mean", registry=agg_registry)
    def opts_agg(scores):
        return sum(scores) / len(scores)

    assert opts_agg.__evalkit_ref__.digest == sha256_callable(
        opts_agg,
        config={"method": "mean"},
    )
    assert agg_registry.resolve_ref(opts_agg.__evalkit_ref__).metadata["options"] == {
        "method": "mean"
    }


def test_value_range_and_aggregation_failures_are_isolated(tmp_path: Path) -> None:
    registry = ComponentRegistry()

    @eval_dataset("range_ds", version="1.0.0", registry=registry)
    def load_data():
        return [{"sample_id": "s1", "input": {}, "reference": {"answer": "a"}}]

    @eval_test("range_test", version="1.0.0", registry=registry)
    def run_test(sample, target):
        return {"answer": "a"}

    @eval_metric("range_metric", version="1.0.0", registry=registry)
    def range_metric(record):
        return {"score": 2.0}

    @eval_evaluator("range_eval", version="1.0.0", metrics=[range_metric], registry=registry)
    def range_eval(record):
        return [range_metric(record)]

    ledger = ExperimentLedger(tmp_path / "runs")
    result = eval_run(
        dataset=load_data,
        test=run_test,
        evaluator=range_eval,
        target="dummy",
        ledger=ledger,
        registry=registry,
        run_id="range-run",
    )
    assert result.metric_results[0].status == "error"
    message = result.metric_results[0].details["error"]["message"]
    assert "range_metric@1.0.0" in message
    assert "'s1'" in message
    assert result.report.metrics[0].error_count == 1
    with pytest.raises(SchemaError):
        ledger.verify_run("range-run", strict_lock=True, registry=registry)
    ledger.verify_run(
        "range-run",
        strict_lock=True,
        registry=registry,
        allow_metric_errors=True,
    )

    @eval_metric(
        "micro_bad",
        version="1.0.0",
        aggregation="micro_f1",
        registry=registry,
    )
    def micro_bad(record):
        return {"score": 0.5}

    @eval_evaluator("micro_bad_eval", version="1.0.0", metrics=[micro_bad], registry=registry)
    def micro_bad_eval(record):
        return [micro_bad(record)]

    bad = eval_run(
        dataset=load_data,
        test=run_test,
        evaluator=micro_bad_eval,
        target="dummy",
        ledger=ledger,
        registry=registry,
        run_id="micro-bad-run",
    )
    metric_report = bad.report.metrics[0]
    assert metric_report.status == "error"
    assert metric_report.value is None
    assert "tp" in metric_report.details["error"]["message"]

    with pytest.raises(Exception):
        MetricSpec(
            metric_id="bad_range",
            version="1.0.0",
            direction="maximize",
            value_range=(1.0, 0.0),
        )
    with pytest.raises(Exception):
        MetricSpec(
            metric_id="nan_range",
            version="1.0.0",
            direction="maximize",
            value_range=(0.0, math.inf),
        )


def test_target_fingerprint_protocol_is_fail_closed(tmp_path: Path) -> None:
    registry = ComponentRegistry()
    load_data, run_test, _, evaluate = _bundle(registry)
    ledger = ExperimentLedger(tmp_path / "runs")

    with pytest.raises(SchemaError):
        eval_run(
            dataset=load_data,
            test=run_test,
            evaluator=evaluate,
            target=object(),
            ledger=ledger,
            registry=registry,
            run_id="fp-object",
        )

    class FingerprintedTarget:
        __evalkit_fingerprint__ = "target-v1"

        def run(self, sample):
            return {}

    result = eval_run(
        dataset=load_data,
        test=run_test,
        evaluator=evaluate,
        target=FingerprintedTarget(),
        ledger=ledger,
        registry=registry,
        run_id="fp-protocol",
    )
    assert result.manifest.target_fingerprint == sha256_obj("target-v1")

    class BadFingerprint:
        __evalkit_fingerprint__ = 123

    with pytest.raises(SchemaError):
        eval_run(
            dataset=load_data,
            test=run_test,
            evaluator=evaluate,
            target=BadFingerprint(),
            ledger=ledger,
            registry=registry,
            run_id="fp-bad",
        )


def test_local_runner_timeout_documents_non_cancelling_threads(tmp_path: Path) -> None:
    doc = LocalRunner.__doc__ or ""
    assert "timeout" in doc.lower()
    assert "MultiprocessingRunner" in doc
    registry = ComponentRegistry()

    @eval_dataset("timeout_ds", version="1.0.0", registry=registry)
    def load_data():
        return [{"sample_id": "slow", "input": {}, "reference": {"answer": "a"}}]

    @eval_test("timeout_test", version="1.0.0", registry=registry)
    def run_test(sample, target):
        time.sleep(0.3)
        return {"answer": "a"}

    ledger = ExperimentLedger(tmp_path / "runs")
    result = eval_run(
        dataset=load_data,
        test=run_test,
        evaluator=None,
        target="dummy",
        runner=LocalRunner(timeout_s=0.05),
        ledger=ledger,
        registry=registry,
        run_id="timeout-run",
    )
    assert result.executions[0].status == "timeout"
