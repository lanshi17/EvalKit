"""Contract tests for the V1 completion contracts."""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

import pytest
import yaml

import evalkit
from evalkit.core import (
    ArtifactRef,
    BenchmarkSpec,
    ComponentRegistry,
    DigestMismatchError,
    EvaluationRecord,
    ExperimentLedger,
    SchemaError,
    aggregator as eval_aggregator,
    build_report,
    dataset as eval_dataset,
    eval_run,
    evaluator as eval_evaluator,
    load_benchmark,
    metric as eval_metric,
    re_eval,
    run_benchmark,
    test as eval_test,
)
from evalkit.plugins.rag_qa import (
    RagQaOutput,
    compute_latency_ms,
    compute_token_usage,
    latency_ms,
    token_usage,
    validate_rag_output,
)


def _ref_payload(ref: ArtifactRef) -> dict[str, Any]:
    return ref.model_dump(mode="json")


def test_yaml_json_benchmark_lock_and_execution(tmp_path: Path) -> None:
    registry = ComponentRegistry()

    @eval_dataset("bench_ds", version="1.0.0", registry=registry)
    def load_data():
        return [
            {
                "sample_id": "s1",
                "input": {"question": "q"},
                "reference": {"answer": "a"},
            }
        ]

    @eval_test("bench_test", version="1.0.0", registry=registry)
    def run_test(sample, target):
        return {"answer": "a", "usage": {"total_tokens": 3}}

    @eval_metric("bench_metric", version="1.0.0", registry=registry)
    def bench_metric(record):
        return {"score": 1.0}

    @eval_aggregator("bench_agg", version="1.0.0", registry=registry)
    def bench_agg(scores):
        return {"score": sum(scores) / len(scores), "details": {"custom": True}}

    @eval_evaluator(
        "bench_eval",
        version="1.0.0",
        metrics=[bench_metric],
        registry=registry,
    )
    def bench_eval(record):
        return [bench_metric(record)]

    payload = {
        "schema_version": "1.0.0",
        "benchmark_id": "declarative-bench",
        "dataset": _ref_payload(load_data.__evalkit_ref__),
        "test": _ref_payload(run_test.__evalkit_ref__),
        "evaluators": [_ref_payload(bench_eval.__evalkit_ref__)],
        "metrics": [_ref_payload(bench_metric.__evalkit_ref__)],
        "aggregator": _ref_payload(bench_agg.__evalkit_ref__),
        "seeds": [7, 8],
    }
    yaml_path = tmp_path / "bench.yaml"
    yaml_path.write_text(yaml.safe_dump(payload, sort_keys=False), encoding="utf-8")
    json_path = tmp_path / "bench.json"
    json_path.write_text(json.dumps(payload), encoding="utf-8")

    yaml_spec = load_benchmark(yaml_path)
    json_spec = load_benchmark(json_path)
    assert isinstance(yaml_spec, BenchmarkSpec)
    assert yaml_spec == json_spec
    assert yaml_spec.strict_lock is True
    assert yaml_spec.seeds == [7, 8]

    ledger = ExperimentLedger(tmp_path / "runs")
    result = run_benchmark(
        yaml_path,
        target="dummy",
        ledger=ledger,
        registry=registry,
        run_id="bench-yaml",
    )
    assert result.run_ids == ("bench-yaml-seed-7", "bench-yaml-seed-8")
    assert result.manifest.benchmark_id == "declarative-bench"
    assert result.manifest.dataset == load_data.__evalkit_ref__
    assert result.manifest.test == run_test.__evalkit_ref__
    assert result.manifest.evaluators == [bench_eval.__evalkit_ref__]
    assert result.manifest.metrics == [bench_metric.__evalkit_ref__]
    assert result.report is not None
    assert result.report.run_id == "bench-yaml-seed-7"
    assert result.report.metrics[0].value == pytest.approx(1.0)
    assert result.report.metrics[0].aggregator_ref == bench_agg.__evalkit_ref__
    assert result.report.metrics[0].details["custom"] is True
    assert result.executions[0].usage == {"total_tokens": 3.0}
    persisted_report = ledger.load_report("bench-yaml-seed-7", strict_lock=True)
    assert persisted_report == result.report
    ledger.verify_run("bench-yaml-seed-7", strict_lock=True, registry=registry)

    json_result = run_benchmark(
        json_path,
        target="dummy",
        seeds=[9],
        ledger=ledger,
        registry=registry,
        run_id="bench-json",
    )
    assert json_result.run_ids == ("bench-json",)
    assert json_result.manifest.seed == 9

    def assert_rejected(data: dict[str, Any], error: type[Exception]) -> None:
        with pytest.raises(error):
            run_benchmark(
                data,
                target="dummy",
                ledger=ledger,
                registry=registry,
                run_id="bench-rejected",
            )

    tampered = dict(payload)
    tampered["test"] = {
        **payload["test"],
        "digest": "sha256:" + "0" * 64,
    }
    assert_rejected(tampered, DigestMismatchError)

    mismatched = dict(payload)
    mismatched["metrics"] = [
        {
            "artifact_id": "bench_metric",
            "version": "1.0.0",
            "digest": "sha256:" + "1" * 64,
        }
    ]
    assert_rejected(mismatched, SchemaError)

    with pytest.raises(SchemaError):
        load_benchmark({**payload, "strict_lock": False})
    with pytest.raises(SchemaError):
        load_benchmark({**payload, "unexpected": True})
    with pytest.raises(SchemaError):
        load_benchmark({**payload, "test": {**payload["test"], "version": "latest"}})
    with pytest.raises(SchemaError):
        load_benchmark({**payload, "seeds": [7, 7]})
    with pytest.raises(SchemaError):
        load_benchmark(tmp_path / "missing.yaml")
    assert evalkit.build_report is build_report


def test_benchmark_preflight_validates_aggregator_before_inference(tmp_path: Path) -> None:
    registry = ComponentRegistry()
    calls = [0]

    @eval_dataset("preflight_ds", version="1.0.0", registry=registry)
    def load_data():
        return [{"sample_id": "s1", "input": {}, "reference": {"answer": "a"}}]

    @eval_test("preflight_test", version="1.0.0", registry=registry)
    def run_test(sample, target):
        calls[0] += 1
        return {"answer": "a"}

    @eval_metric("preflight_metric", version="1.0.0", registry=registry)
    def preflight_metric(record):
        return {"score": 1.0}

    @eval_evaluator(
        "preflight_eval",
        version="1.0.0",
        metrics=[preflight_metric],
        registry=registry,
    )
    def preflight_eval(record):
        return [preflight_metric(record)]

    @eval_aggregator("preflight_agg", version="1.0.0", registry=registry)
    def preflight_agg(scores):
        return sum(scores) / len(scores)

    payload = {
        "benchmark_id": "preflight",
        "dataset": _ref_payload(load_data.__evalkit_ref__),
        "test": _ref_payload(run_test.__evalkit_ref__),
        "evaluators": [_ref_payload(preflight_eval.__evalkit_ref__)],
        "metrics": [_ref_payload(preflight_metric.__evalkit_ref__)],
        "aggregator": {
            **_ref_payload(preflight_agg.__evalkit_ref__),
            "digest": "sha256:" + "0" * 64,
        },
    }
    ledger = ExperimentLedger(tmp_path / "runs")
    with pytest.raises(DigestMismatchError):
        run_benchmark(
            payload,
            target="dummy",
            ledger=ledger,
            registry=registry,
            run_id="preflight-run",
        )
    assert calls[0] == 0
    assert not ledger.exists("preflight-run")


def test_aggregators_missing_policies_and_report_persistence(tmp_path: Path) -> None:
    registry = ComponentRegistry()

    @eval_dataset("report_ds", version="1.0.0", registry=registry)
    def load_data():
        return [
            {"sample_id": "s1", "input": {}, "reference": {"answer": "a"}},
            {"sample_id": "s2", "input": {}, "reference": {"answer": "a"}},
            {"sample_id": "bad", "input": {}, "reference": {"answer": "a"}},
        ]

    @eval_test("report_test", version="1.0.0", registry=registry)
    def run_test(sample, target):
        if sample.sample_id == "bad":
            raise RuntimeError("dirty sample")
        return {"answer": sample.sample_id}

    @eval_metric(
        "m_skip",
        version="1.0.0",
        missing_policy="skip",
        value_range=(0.0, 10.0),
        registry=registry,
    )
    def m_skip(record):
        return {"score": 1.0 if record.sample_id == "s1" else 3.0}

    @eval_metric(
        "m_zero",
        version="1.0.0",
        missing_policy="zero",
        value_range=(0.0, 10.0),
        registry=registry,
    )
    def m_zero(record):
        return {"score": 1.0 if record.sample_id == "s1" else 3.0}

    @eval_metric(
        "m_nan",
        version="1.0.0",
        missing_policy="nan",
        registry=registry,
    )
    def m_nan(record):
        return {"score": 1.0}

    @eval_metric(
        "m_error",
        version="1.0.0",
        missing_policy="error",
        registry=registry,
    )
    def m_error(record):
        return {"score": 1.0}

    @eval_metric(
        "m_weighted",
        version="1.0.0",
        aggregation="weighted_mean",
        value_range=(0.0, 10.0),
        registry=registry,
    )
    def m_weighted(record):
        if record.sample_id == "s1":
            return {"score": 1.0, "details": {"weight": 1.0}}
        return {"score": 3.0, "details": {"weight": 3.0}}

    @eval_metric(
        "m_micro",
        version="1.0.0",
        aggregation="micro_f1",
        registry=registry,
    )
    def m_micro(record):
        if record.sample_id == "s1":
            return {"score": 1.0 / 3.0, "details": {"tp": 1, "fp": 1, "fn": 1}}
        return {"score": 0.8, "details": {"tp": 2, "fp": 0, "fn": 1}}

    metric_funcs = [m_skip, m_zero, m_nan, m_error, m_weighted, m_micro]

    @eval_evaluator(
        "report_eval",
        version="1.0.0",
        metrics=metric_funcs,
        registry=registry,
    )
    def report_eval(record):
        return [metric_fn(record) for metric_fn in metric_funcs]

    @eval_aggregator("report_agg", version="1.0.0", registry=registry)
    def report_agg(scores):
        return {"score": max(scores), "details": {"seen": len(scores)}}

    ledger = ExperimentLedger(tmp_path / "runs")
    result = eval_run(
        dataset=load_data,
        test=run_test,
        evaluator=report_eval,
        target="dummy",
        ledger=ledger,
        registry=registry,
        run_id="report-run",
        aggregators={"m_skip": report_agg},
    )
    assert result.report is not None
    reports = {item.metric_ref.artifact_id: item for item in result.report.metrics}
    assert reports["m_skip"].value == pytest.approx(3.0)
    assert reports["m_skip"].aggregator_ref == report_agg.__evalkit_ref__
    assert reports["m_skip"].details["seen"] == 2
    assert reports["m_skip"].ok_count == 2
    assert reports["m_skip"].skipped_count == 1
    assert reports["m_zero"].value == pytest.approx(4.0 / 3.0)
    assert reports["m_zero"].status == "ok"
    assert reports["m_nan"].status == "skipped"
    assert reports["m_nan"].value is None
    assert reports["m_nan"].details["reason"] == "missing_values_under_nan_policy"
    assert reports["m_error"].status == "error"
    assert reports["m_error"].value is None
    assert reports["m_weighted"].value == pytest.approx(2.5)
    assert reports["m_micro"].value == pytest.approx(6.0 / 9.0)
    assert reports["m_micro"].details["tp"] == pytest.approx(3.0)

    @eval_metric("m_nonfinite", version="1.0.0", registry=registry)
    def m_nonfinite(record):
        return {"score": float("nan")}

    @eval_evaluator(
        "nonfinite_eval",
        version="1.0.0",
        metrics=[m_nonfinite],
        registry=registry,
    )
    def nonfinite_eval(record):
        return [m_nonfinite(record)]

    nonfinite = eval_run(
        dataset=load_data,
        test=run_test,
        evaluator=nonfinite_eval,
        target="dummy",
        ledger=ledger,
        registry=registry,
        run_id="nonfinite-run",
    )
    assert nonfinite.report is not None
    nonfinite_report = nonfinite.report.metrics[0]
    assert nonfinite_report.status == "skipped"
    assert nonfinite_report.value is None
    assert nonfinite_report.error_count == 2
    assert nonfinite_report.skipped_count == 1
    assert ledger.load_report("nonfinite-run", strict_lock=True) == nonfinite.report

    report_path = ledger.report_path("report-run")
    assert report_path.is_file()
    assert ledger.load_report("report-run") == result.report
    ledger.verify_run(
        "report-run",
        strict_lock=True,
        registry=registry,
        allow_metric_errors=True,
    )

    with pytest.raises(SchemaError):
        eval_run(
            dataset=load_data,
            test=run_test,
            evaluator=report_eval,
            target="dummy",
            ledger=ledger,
            registry=registry,
            run_id="report-unknown-agg",
            aggregators={"not_a_metric": report_agg},
        )

    built = build_report(
        result.manifest,
        result.metric_results,
        registry=registry,
        strict_lock=True,
    )
    assert [item.metric_ref for item in built.metrics] == [
        item.metric_ref for item in result.report.metrics
    ]

    saved = report_path.read_text(encoding="utf-8")
    report_path.write_text(saved.replace('"m_skip"', '"m_skip_tampered"'), encoding="utf-8")
    with pytest.raises(DigestMismatchError):
        ledger.load_report("report-run", strict_lock=True)
    with pytest.raises(DigestMismatchError):
        ledger.verify_run("report-run", strict_lock=True, registry=registry)


def test_re_eval_rebuilds_report_without_touching_source(tmp_path: Path) -> None:
    registry = ComponentRegistry()

    @eval_dataset("reeval_report_ds", version="1.0.0", registry=registry)
    def load_data():
        return [{"sample_id": "s1", "input": {}, "reference": {"answer": "a"}}]

    @eval_test("reeval_report_test", version="1.0.0", registry=registry)
    def run_test(sample, target):
        return {"answer": "a", "usage": {"total_tokens": 4}}

    @eval_metric("reeval_metric", version="1.0.0", registry=registry)
    def metric_v1(record):
        return {"score": 0.25}

    @eval_evaluator(
        "reeval_eval",
        version="1.0.0",
        metrics=[metric_v1],
        registry=registry,
    )
    def eval_v1(record):
        return [metric_v1(record)]

    @eval_metric("reeval_metric", version="2.0.0", registry=registry)
    def metric_v2(record):
        return {"score": 0.75}

    @eval_evaluator(
        "reeval_eval",
        version="2.0.0",
        metrics=[metric_v2],
        registry=registry,
    )
    def eval_v2(record):
        return [metric_v2(record)]

    ledger = ExperimentLedger(tmp_path / "runs")
    source = eval_run(
        dataset=load_data,
        test=run_test,
        evaluator=eval_v1,
        target="dummy",
        ledger=ledger,
        registry=registry,
        run_id="report-source",
    )
    source_dir = ledger.run_dir(source.run_id)
    snapshot = {path.name: path.read_bytes() for path in source_dir.iterdir() if path.is_file()}
    upgraded = re_eval(
        source.run_id,
        [eval_v2],
        strict_lock=True,
        ledger=ledger,
        registry=registry,
    )
    assert upgraded.report is not None
    assert upgraded.report.run_id == upgraded.run_id
    assert upgraded.report.metrics[0].value == pytest.approx(0.75)
    assert upgraded.report.metrics[0].metric_ref.version == "2.0.0"
    assert ledger.load_report(upgraded.run_id, strict_lock=True).run_id == upgraded.run_id
    assert {path.name: path.read_bytes() for path in source_dir.iterdir() if path.is_file()} == snapshot


def test_statistical_intervals_for_multi_seed_compare(tmp_path: Path) -> None:
    registry = ComponentRegistry()
    scores = [0.0, 0.5, 1.0]
    index = [0]

    @eval_dataset("ci_dataset", version="1.0.0", registry=registry)
    def load_data():
        return [{"sample_id": "s1", "input": {}, "reference": {"answer": "x"}}]

    @eval_test("ci_test", version="1.0.0", registry=registry)
    def run_test(sample, target):
        index[0] += 1
        return {"score": f"{scores[index[0] - 1]}"}

    @eval_metric("ci_metric", version="1.0.0", registry=registry)
    def ci_metric(record):
        return {"score": float(record.prediction["score"])}

    @eval_evaluator(
        "ci_eval",
        version="1.0.0",
        metrics=[ci_metric],
        registry=registry,
    )
    def ci_eval(record):
        return [ci_metric(record)]

    ledger = ExperimentLedger(tmp_path / "runs")
    result = eval_run(
        dataset=load_data,
        test=run_test,
        evaluator=ci_eval,
        target="dummy",
        seeds=[1, 2, 3],
        ledger=ledger,
        registry=registry,
        run_id="ci-run",
    )
    stats = result.comparison["ci_metric"]
    assert stats["mean"] == pytest.approx(0.5)
    assert stats["std"] == pytest.approx(math.sqrt(0.5 / 3.0))
    assert stats["ok_count"] == 3
    assert stats["skipped_count"] == 0
    margin = 4.302652730 * 0.5 / math.sqrt(3.0)
    assert stats["ci95_low"] == pytest.approx(0.5 - margin)
    assert stats["ci95_high"] == pytest.approx(0.5 + margin)
    summary = result.summary()
    assert summary["ci95_low"] == pytest.approx(0.5 - margin)
    assert summary["ci95_high"] == pytest.approx(0.5 + margin)
    assert summary["metrics"]["ci_metric"]["ci95_low"] == pytest.approx(0.5 - margin)

    single = ledger.compare("ci-run-seed-1")
    assert single["ci_metric"]["ci95_low"] is None
    assert single["ci_metric"]["ci95_high"] is None

    with pytest.raises(SchemaError):
        eval_run(
            dataset=load_data,
            test=run_test,
            evaluator=ci_eval,
            target="dummy",
            seeds=[5, 5],
            ledger=ledger,
            registry=registry,
            run_id="ci-duplicate",
        )


def test_execution_usage_and_latency_propagation(tmp_path: Path) -> None:
    registry = ComponentRegistry()

    @eval_dataset("metadata_ds", version="1.0.0", registry=registry)
    def load_data():
        return [
            {"sample_id": "good", "input": {}, "reference": {"answer": "a"}},
            {"sample_id": "bad_usage", "input": {}, "reference": {"answer": "a"}},
        ]

    @eval_test("metadata_test", version="1.0.0", registry=registry)
    def run_test(sample, target):
        if sample.sample_id == "bad_usage":
            return {"answer": "a", "usage": {"tokens": -1}}
        return {
            "answer": "a",
            "usage": {"prompt_tokens": 4, "completion_tokens": 2},
        }

    @eval_metric("metadata_metric", version="1.0.0", registry=registry)
    def metadata_metric(record):
        return {
            "score": 1.0 if record.usage.get("prompt_tokens") == 4.0 else 0.0,
            "details": {
                "latency_ms": record.latency_ms,
                "keys": sorted(record.usage),
            },
        }

    @eval_evaluator(
        "metadata_eval",
        version="1.0.0",
        metrics=[metadata_metric],
        registry=registry,
    )
    def metadata_eval(record):
        return [metadata_metric(record)]

    ledger = ExperimentLedger(tmp_path / "runs")
    result = eval_run(
        dataset=load_data,
        test=run_test,
        evaluator=metadata_eval,
        target="dummy",
        ledger=ledger,
        registry=registry,
        run_id="metadata-run",
    )
    by_id = {item.sample_id: item for item in result.executions}
    assert by_id["good"].status == "ok"
    assert by_id["good"].prediction == {"answer": "a"}
    assert by_id["good"].usage == {"prompt_tokens": 4.0, "completion_tokens": 2.0}
    assert by_id["good"].latency_ms is not None
    assert by_id["bad_usage"].status == "failed"
    assert by_id["bad_usage"].error["type"] == "SchemaError"
    evaluations = {item.sample_id: item for item in result.evaluations}
    assert evaluations["good"].usage == {"prompt_tokens": 4.0, "completion_tokens": 2.0}
    assert evaluations["good"].latency_ms == by_id["good"].latency_ms
    meter_results = {item.sample_id: item for item in result.metric_results}
    assert meter_results["good"].details["keys"] == ["completion_tokens", "prompt_tokens"]
    assert meter_results["good"].details["latency_ms"] == by_id["good"].latency_ms
    assert meter_results["bad_usage"].status == "skipped"

    good = evaluations["good"]
    latency_result = compute_latency_ms(good)
    assert latency_result["score"] == pytest.approx(by_id["good"].latency_ms)
    token_result = compute_token_usage(good)
    assert token_result["score"] == pytest.approx(6.0)
    assert token_result["details"]["total_tokens"] == pytest.approx(6.0)
    empty = EvaluationRecord(
        sample_id="empty",
        dataset_ref=load_data.__evalkit_ref__,
        execution_ref=run_test.__evalkit_ref__,
        input={},
        prediction={},
        status="ok",
    )
    assert compute_latency_ms(empty)["status"] == "skipped"
    assert compute_token_usage(empty)["status"] == "skipped"

    assert latency_ms.__evalkit_metadata__["spec"].direction == "minimize"
    assert token_usage.__evalkit_metadata__["spec"].direction == "minimize"
    assert validate_rag_output(
        RagQaOutput(
            answer="a",
            contexts=["c"],
            citations=["c"],
            usage={"total_tokens": 3},
        ),
        "e2e",
    ).usage == {"total_tokens": 3.0}
    with pytest.raises(Exception):
        RagQaOutput(answer="a", usage={"total_tokens": -1})
