"""Contract tests for rich aggregators, policies, and paired comparison."""

from __future__ import annotations

from pathlib import Path

import pytest

from evalkit.core import (
    AggregatorRecord,
    ComponentRegistry,
    ExperimentLedger,
    SchemaError,
    aggregator as eval_aggregator,
    dataset as eval_dataset,
    eval_run,
    evaluator as eval_evaluator,
    metric as eval_metric,
    test as eval_test,
)


def _dataset_and_test(registry: ComponentRegistry):
    @eval_dataset("aggpol_ds", version="1.0.0", registry=registry)
    def load_data():
        return [
            {
                "sample_id": "s1",
                "input": {"x": 1},
                "reference": {"answer": "a"},
                "metadata": {"split": "dev", "group": "g1"},
            },
            {
                "sample_id": "s2",
                "input": {"x": 2},
                "reference": {"answer": "b"},
                "metadata": {"split": "test", "group": "g1"},
            },
        ]

    @eval_test("aggpol_test", version="1.0.0", registry=registry)
    def run_test(sample, target):
        return {"x": sample.input["x"]}

    return load_data, run_test


def test_rich_aggregator_receives_records_and_preserves_scores_interface(
    tmp_path: Path,
) -> None:
    registry = ComponentRegistry()
    load_data, run_test = _dataset_and_test(registry)

    @eval_metric(
        "aggpol_metric",
        version="1.0.0",
        value_range=(0.0, 10.0),
        registry=registry,
    )
    def score_metric(record):
        return {
            "score": 1.0 if record.sample_id == "s1" else 3.0,
            "details": {"weight": 1.0 if record.sample_id == "s1" else 3.0},
        }

    @eval_evaluator("aggpol_eval", version="1.0.0", metrics=[score_metric], registry=registry)
    def evaluate(record):
        return [score_metric(record)]

    @eval_aggregator("rich_agg", version="1.0.0", registry=registry)
    def rich_agg(records):
        assert all(isinstance(item, AggregatorRecord) for item in records)
        total = sum(item.score or 0.0 for item in records)
        metadata_splits = sorted(
            item.sample_metadata.get("split", "") for item in records
        )
        return {
            "score": total,
            "details": {
                "sample_ids": [item.sample_id for item in records],
                "splits": metadata_splits,
                "inputs": [item.input for item in records],
                "statuses": [item.status for item in records],
            },
        }

    @eval_aggregator("legacy_agg", version="1.0.0", registry=registry)
    def legacy_agg(scores):
        return {"score": max(scores), "details": {"seen": len(scores)}}

    ledger = ExperimentLedger(tmp_path / "runs")
    rich = eval_run(
        dataset=load_data,
        test=run_test,
        evaluator=evaluate,
        target={"marker": "x"},
        ledger=ledger,
        registry=registry,
        run_id="rich-agg-run",
        aggregator=rich_agg,
    )
    rich_report = rich.report.metrics[0]
    assert rich_report.value == pytest.approx(4.0)
    assert rich_report.status == "ok"
    assert rich_report.details["sample_ids"] == ["s1", "s2"]
    assert rich_report.details["splits"] == ["dev", "test"]
    assert rich_report.details["inputs"] == [{"x": 1}, {"x": 2}]
    assert rich_report.details["aggregator_interface"] == "records"
    assert rich_report.details["aggregator"] == "rich_agg@1.0.0"
    ledger.verify_run("rich-agg-run", strict_lock=True, registry=registry)

    legacy = eval_run(
        dataset=load_data,
        test=run_test,
        evaluator=evaluate,
        target={"marker": "x"},
        ledger=ledger,
        registry=registry,
        run_id="legacy-agg-run",
        aggregator=legacy_agg,
    )
    legacy_report = legacy.report.metrics[0]
    assert legacy_report.value == pytest.approx(3.0)
    assert legacy_report.details["seen"] == 2
    assert legacy_report.details["aggregator_interface"] == "scores"


def test_weight_key_and_empty_and_zero_denominator_policies(
    tmp_path: Path,
) -> None:
    registry = ComponentRegistry()

    @eval_dataset("empty_ds", version="1.0.0", registry=registry)
    def load_data():
        return [
            {"sample_id": "bad", "input": {}},
        ]

    @eval_test("empty_test", version="1.0.0", registry=registry)
    def run_test(sample, target):
        raise RuntimeError("dirty")

    @eval_metric(
        "empty_skip",
        version="1.0.0",
        empty_policy="skipped",
        registry=registry,
    )
    def empty_skip(record):
        return {"score": 1.0}

    @eval_metric(
        "empty_zero",
        version="1.0.0",
        empty_policy="zero",
        registry=registry,
    )
    def empty_zero(record):
        return {"score": 1.0}

    @eval_metric(
        "empty_one",
        version="1.0.0",
        empty_policy="one",
        registry=registry,
    )
    def empty_one(record):
        return {"score": 1.0}

    @eval_metric(
        "empty_error",
        version="1.0.0",
        empty_policy="error",
        registry=registry,
    )
    def empty_error(record):
        return {"score": 1.0}

    metrics = [
        empty_skip,
        empty_zero,
        empty_one,
        empty_error,
    ]

    @eval_evaluator(
        "policies_eval",
        version="1.0.0",
        metrics=metrics,
        registry=registry,
    )
    def evaluate(record):
        return [item(record) for item in metrics]

    ledger = ExperimentLedger(tmp_path / "runs")
    result = eval_run(
        dataset=load_data,
        test=run_test,
        evaluator=evaluate,
        target={"marker": "x"},
        ledger=ledger,
        registry=registry,
        run_id="policies-run",
    )
    reports = {item.metric_ref.artifact_id: item for item in result.report.metrics}
    assert reports["empty_skip"].status == "skipped"
    assert reports["empty_skip"].value is None
    assert reports["empty_zero"].status == "ok"
    assert reports["empty_zero"].value == pytest.approx(0.0)
    assert reports["empty_one"].value == pytest.approx(1.0)
    assert reports["empty_error"].status == "error"
    assert reports["empty_error"].value is None

    zero_registry = ComponentRegistry()

    @eval_dataset("zero_ds", version="1.0.0", registry=zero_registry)
    def zero_data():
        return [{"sample_id": "s1", "input": {}}]

    @eval_test("zero_test", version="1.0.0", registry=zero_registry)
    def zero_test(sample, target):
        return {}

    @eval_metric(
        "weighted_zero",
        version="1.0.0",
        aggregation="weighted_mean",
        zero_denominator_policy="zero",
        value_range=(0.0, 10.0),
        registry=zero_registry,
    )
    def weighted_zero(record):
        return {"score": 3.0, "details": {"weight": 0.0}}

    @eval_metric(
        "weighted_error",
        version="1.0.0",
        aggregation="weighted_mean",
        zero_denominator_policy="error",
        value_range=(0.0, 10.0),
        registry=zero_registry,
    )
    def weighted_error(record):
        return {"score": 3.0, "details": {"weight": 0.0}}

    @eval_metric(
        "micro_zero",
        version="1.0.0",
        aggregation="micro_f1",
        zero_denominator_policy="zero",
        registry=zero_registry,
    )
    def micro_zero(record):
        return {"score": 0.0, "details": {"tp": 0, "fp": 0, "fn": 0}}

    @eval_metric(
        "micro_skip",
        version="1.0.0",
        aggregation="micro_f1",
        zero_denominator_policy="skipped",
        registry=zero_registry,
    )
    def micro_skip(record):
        return {"score": 0.0, "details": {"tp": 0, "fp": 0, "fn": 0}}

    zero_metrics = [weighted_zero, weighted_error, micro_zero, micro_skip]

    @eval_evaluator(
        "zero_eval",
        version="1.0.0",
        metrics=zero_metrics,
        registry=zero_registry,
    )
    def zero_eval(record):
        return [item(record) for item in zero_metrics]

    zero_result = eval_run(
        dataset=zero_data,
        test=zero_test,
        evaluator=zero_eval,
        target={"marker": "x"},
        ledger=ledger,
        registry=zero_registry,
        run_id="zero-policies-run",
    )
    zero_reports = {
        item.metric_ref.artifact_id: item for item in zero_result.report.metrics
    }
    assert zero_reports["weighted_zero"].value == pytest.approx(0.0)
    assert zero_reports["weighted_zero"].details["zero_denominator_policy"] == "zero"
    assert zero_reports["weighted_error"].status == "error"
    assert zero_reports["micro_zero"].value == pytest.approx(0.0)
    assert zero_reports["micro_skip"].status == "skipped"
    assert zero_reports["micro_skip"].value is None

    custom_metric_registry = ComponentRegistry()

    @eval_dataset("wc_ds", version="1.0.0", registry=custom_metric_registry)
    def wc_data():
        return [
            {"sample_id": "a", "input": {}},
            {"sample_id": "b", "input": {}},
        ]

    @eval_test("wc_test", version="1.0.0", registry=custom_metric_registry)
    def wc_test(sample, target):
        return {}

    @eval_metric(
        "weighted_custom",
        version="1.0.0",
        aggregation="weighted_mean",
        weight_key="cost",
        value_range=(0.0, 10.0),
        registry=custom_metric_registry,
    )
    def weighted_metric(record):
        if record.sample_id == "a":
            return {"score": 1.0, "details": {"cost": 1.0}}
        return {"score": 3.0, "details": {"cost": 3.0}}

    @eval_evaluator(
        "wc_eval",
        version="1.0.0",
        metrics=[weighted_metric],
        registry=custom_metric_registry,
    )
    def wc_eval(record):
        return [weighted_metric(record)]

    custom = eval_run(
        dataset=wc_data,
        test=wc_test,
        evaluator=wc_eval,
        target={"marker": "x"},
        ledger=ledger,
        registry=custom_metric_registry,
        run_id="weight-key-run",
    )
    assert custom.report.metrics[0].value == pytest.approx(2.5)
    assert custom.report.metrics[0].details["method"] == "weighted_mean"

    with pytest.raises(Exception):
        eval_metric(
            "bad_metric",
            version="1.0.0",
            weight_key=" ",
            registry=registry,
        )
    with pytest.raises(Exception):
        eval_metric(
            "bad_metric_2",
            version="1.0.0",
            empty_policy="nope",  # type: ignore[arg-type]
            registry=registry,
        )


def test_paired_compare_sample_level_diff_and_ci(tmp_path: Path) -> None:
    registry = ComponentRegistry()

    @eval_dataset("paired_ds", version="1.0.0", registry=registry)
    def load_data():
        return [
            {"sample_id": "s1", "input": {}},
            {"sample_id": "s2", "input": {}},
            {"sample_id": "s3", "input": {}},
        ]

    @eval_test("paired_test", version="1.0.0", registry=registry)
    def run_test(sample, target):
        return {"answer": target["value"]}

    @eval_metric("paired_metric", version="1.0.0", value_range=(0.0, 10.0), registry=registry)
    def paired_metric(record):
        value = record.prediction["answer"]
        return {"score": float(value)}

    @eval_evaluator("paired_eval", version="1.0.0", metrics=[paired_metric], registry=registry)
    def evaluate(record):
        return [paired_metric(record)]

    ledger = ExperimentLedger(tmp_path / "runs")
    ledger_root = tmp_path / "runs"

    eval_run(
        dataset=load_data,
        test=run_test,
        evaluator=evaluate,
        target={"value": 1},
        ledger=ledger,
        registry=registry,
        run_id="paired-base",
    )
    eval_run(
        dataset=load_data,
        test=run_test,
        evaluator=evaluate,
        target={"value": 2},
        ledger=ledger,
        registry=registry,
        run_id="paired-cand",
    )
    comparison = ledger.compare(["paired-base", "paired-cand"], registry=registry)
    stats = comparison["paired_metric"]
    paired = stats["paired"]
    assert paired["baseline_run_id"] == "paired-base"
    assert paired["candidate_run_id"] == "paired-cand"
    assert paired["n"] == 3
    assert paired["sample_ids"] == ["s1", "s2", "s3"]
    assert paired["mean_diff"] == pytest.approx(1.0)
    assert paired["std"] == pytest.approx(0.0)
    assert paired["ci95_low"] == pytest.approx(1.0)
    assert paired["ci95_high"] == pytest.approx(1.0)
    assert comparison.as_dict()["metrics"]["paired_metric"]["paired"]["n"] == 3

    third = eval_run(
        dataset=load_data,
        test=run_test,
        evaluator=evaluate,
        target={"value": 3},
        ledger=ledger,
        registry=registry,
        run_id="paired-third",
    )
    assert third.manifest.run_id == "paired-third"
    single = ledger.compare(["paired-base"], registry=registry)
    assert single["paired_metric"]["paired"] is None
    triple = ledger.compare(
        ["paired-base", "paired-cand", "paired-third"],
        registry=registry,
    )
    assert triple["paired_metric"]["paired"] is None
    # ledger_root kept for parity with other tests
    assert ledger_root.is_dir()
