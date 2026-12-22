"""Contract tests for runner retry and cooperative cancellation hooks."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from evalkit.core import (
    ComponentRegistry,
    ExperimentLedger,
    LocalRunner,
    MultiprocessingRunner,
    Runner,
    SchemaError,
    dataset as eval_dataset,
    eval_run,
    evaluator as eval_evaluator,
    metric as eval_metric,
    test as eval_test,
)


def test_local_runner_retries_failed_samples(tmp_path: Path) -> None:
    registry = ComponentRegistry()
    attempts: dict[str, int] = {}

    @eval_dataset("retry_ds", version="1.0.0", registry=registry)
    def load_data():
        return [
            {"sample_id": "s1", "input": {"fail": 2}},
            {"sample_id": "s2", "input": {"fail": 0}},
        ]

    @eval_test("retry_test", version="1.0.0", registry=registry)
    def run_test(sample, target):
        count = attempts.get(sample.sample_id, 0) + 1
        attempts[sample.sample_id] = count
        if count <= sample.input["fail"]:
            raise RuntimeError(f"transient failure {count}")
        return {"attempt": count}

    @eval_metric("retry_metric", version="1.0.0", registry=registry)
    def retry_metric(record):
        return {"score": 1.0}

    @eval_evaluator(
        "retry_eval",
        version="1.0.0",
        metrics=[retry_metric],
        registry=registry,
    )
    def retry_eval(record):
        return [retry_metric(record)]

    runner = LocalRunner(concurrency=1, max_retries=2, retry_backoff_s=0.0)
    ledger = ExperimentLedger(tmp_path / "runs")
    result = eval_run(
        dataset=load_data,
        test=run_test,
        evaluator=retry_eval,
        target="dummy",
        runner=runner,
        ledger=ledger,
        registry=registry,
        run_id="retry-run",
    )
    executions = {item.sample_id: item for item in result.executions}
    assert executions["s1"].status == "ok"
    assert executions["s1"].prediction == {"attempt": 3}
    assert executions["s2"].prediction == {"attempt": 1}
    assert attempts == {"s1": 3, "s2": 1}
    assert runner.max_retries == 2

    no_retry = LocalRunner(concurrency=1, max_retries=0)
    attempts.clear()
    failed = eval_run(
        dataset=load_data,
        test=run_test,
        evaluator=retry_eval,
        target="dummy",
        runner=no_retry,
        ledger=ledger,
        registry=registry,
        run_id="no-retry-run",
    )
    by_id = {item.sample_id: item for item in failed.executions}
    assert by_id["s1"].status == "failed"
    assert by_id["s1"].error["message"].startswith("transient failure")
    assert attempts == {"s1": 1, "s2": 1}

    with pytest.raises(SchemaError, match="max_retries"):
        LocalRunner(max_retries=-1)
    with pytest.raises(SchemaError, match="retry_backoff_s"):
        LocalRunner(retry_backoff_s=-0.1)
    with pytest.raises(SchemaError, match="cannot be combined"):
        eval_run(
            dataset=load_data,
            test=run_test,
            evaluator=retry_eval,
            target="dummy",
            runner=LocalRunner(),
            max_retries=1,
            ledger=ledger,
            registry=registry,
            run_id="retry-invalid",
        )


def test_local_runner_cancel_marks_remaining_samples_cancelled(
    tmp_path: Path,
) -> None:
    registry = ComponentRegistry()

    @eval_dataset("cancel_ds", version="1.0.0", registry=registry)
    def load_data():
        return [
            {"sample_id": f"s{i}", "input": {}}
            for i in range(1, 4)
        ]

    runner = LocalRunner(concurrency=1)

    @eval_test("cancel_test", version="1.0.0", registry=registry)
    def run_test(sample, target):
        runner.cancel()
        return {"ok": sample.sample_id}

    @eval_metric("cancel_metric", version="1.0.0", registry=registry)
    def cancel_metric(record):
        return {"score": 1.0}

    @eval_evaluator(
        "cancel_eval",
        version="1.0.0",
        metrics=[cancel_metric],
        registry=registry,
    )
    def cancel_eval(record):
        return [cancel_metric(record)]

    ledger = ExperimentLedger(tmp_path / "runs")
    result = eval_run(
        dataset=load_data,
        test=run_test,
        evaluator=cancel_eval,
        target="dummy",
        runner=runner,
        ledger=ledger,
        registry=registry,
        run_id="cancel-run",
    )
    by_id = {item.sample_id: item for item in result.executions}
    assert by_id["s1"].status == "ok"
    assert by_id["s2"].status == "failed"
    assert by_id["s2"].error["type"] == "Cancelled"
    assert by_id["s3"].error["type"] == "Cancelled"
    assert runner.is_cancelled() is True


def test_multiprocessing_runner_retries_failed_samples(tmp_path: Path) -> None:
    registry = ComponentRegistry()

    @eval_dataset("mpretry_ds", version="1.0.0", registry=registry)
    def load_data():
        return [{"sample_id": "s1", "input": {}}]

    @eval_test("mpretry_test", version="1.0.0", registry=registry)
    def run_test(sample, target):
        marker = Path(target["marker"])
        if not marker.exists():
            marker.write_text("attempted", encoding="utf-8")
            raise RuntimeError("transient mp failure")
        return {"attempt": 2}

    @eval_metric("mpretry_metric", version="1.0.0", registry=registry)
    def mpretry_metric(record):
        return {"score": 1.0}

    @eval_evaluator(
        "mpretry_eval",
        version="1.0.0",
        metrics=[mpretry_metric],
        registry=registry,
    )
    def mpretry_eval(record):
        return [mpretry_metric(record)]

    marker = tmp_path / "mp_marker"
    runner = MultiprocessingRunner(
        concurrency=1,
        max_retries=1,
        retry_backoff_s=0.0,
    )
    ledger = ExperimentLedger(tmp_path / "runs")
    result = eval_run(
        dataset=load_data,
        test=run_test,
        evaluator=mpretry_eval,
        target={"marker": str(marker)},
        runner=runner,
        ledger=ledger,
        registry=registry,
        run_id="mp-retry-run",
    )
    execution = result.executions[0]
    assert execution.status == "ok"
    assert execution.prediction == {"attempt": 2}
    assert marker.read_text(encoding="utf-8") == "attempted"

    runtime_digest = runner.runtime_config_digest
    assert runtime_digest != LocalRunner(max_retries=0).runtime_config_digest
    assert runner.runtime_config_digest == runtime_digest
