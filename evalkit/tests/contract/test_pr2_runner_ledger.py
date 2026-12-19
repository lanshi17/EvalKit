"""PR-2 runner and ledger contract tests."""

from __future__ import annotations

import json
import time
from pathlib import Path

import pytest

from evalkit.core import (
    ArtifactRef,
    ComponentRegistry,
    DigestMismatchError,
    ExperimentLedger,
    LocalRunner,
    MultiprocessingRunner,
    compare,
    dataset as eval_dataset,
    eval_run,
    evaluator as eval_evaluator,
    metric as eval_metric,
    re_eval,
    test as eval_test,
)


def _simple_evaluator(registry: ComponentRegistry, metric_id: str = "accuracy", version: str = "1.0.0"):
    @eval_metric(metric_id, version=version, registry=registry)
    def accuracy(record):
        expected = (record.reference or {}).get("answer")
        return {"score": 1.0 if record.prediction.get("answer") == expected else 0.0}

    @eval_evaluator(f"eval_{metric_id}", version=version, metrics=[accuracy], registry=registry)
    def evaluate(record):
        return [accuracy(record)]

    return accuracy, evaluate


def test_same_dataset_reused_by_two_tests_with_shared_ref(tmp_path: Path) -> None:
    registry = ComponentRegistry()

    @eval_dataset("shared_dataset", version="1.0.0", registry=registry)
    def load_data():
        return [
            {
                "sample_id": "s1",
                "input": {"question": "q1"},
                "reference": {"answer": "a1"},
            }
        ]

    @eval_test("test_one", version="1.0.0", registry=registry)
    def run_one(sample, target):
        return {"answer": "a1", "source": target}

    @eval_test("test_two", version="1.0.0", registry=registry)
    def run_two(sample, target):
        return {"answer": "a1", "source": target}

    _, evaluate = _simple_evaluator(registry)
    ledger = ExperimentLedger(tmp_path / "runs")
    first = eval_run(
        dataset=load_data,
        test=run_one,
        evaluator=evaluate,
        target="dummy",
        ledger=ledger,
        registry=registry,
        run_id="two-tests-one",
    )
    second = eval_run(
        dataset=load_data,
        test=run_two,
        evaluator=evaluate,
        target="dummy",
        ledger=ledger,
        registry=registry,
        run_id="two-tests-two",
    )

    shared_ref = load_data.__evalkit_ref__
    assert isinstance(shared_ref, ArtifactRef)
    assert first.manifest.dataset == second.manifest.dataset == shared_ref
    assert first.manifest.test == run_one.__evalkit_ref__
    assert second.manifest.test == run_two.__evalkit_ref__
    assert first.manifest.test != second.manifest.test
    assert first.executions[0].test_ref == run_one.__evalkit_ref__
    assert second.executions[0].test_ref == run_two.__evalkit_ref__


def test_same_test_reused_with_two_datasets(tmp_path: Path) -> None:
    registry = ComponentRegistry()

    @eval_dataset("dataset_a", version="1.0.0", registry=registry)
    def load_a():
        return [{"sample_id": "a1", "input": {"question": "a"}, "reference": {"answer": "A"}}]

    @eval_dataset("dataset_b", version="1.0.0", registry=registry)
    def load_b():
        return [{"sample_id": "b1", "input": {"question": "b"}, "reference": {"answer": "B"}}]

    @eval_test("shared_test", version="1.0.0", registry=registry)
    def run_shared(sample, target):
        return {"answer": sample.reference["answer"], "target": target}

    _, evaluate = _simple_evaluator(registry)
    ledger = ExperimentLedger(tmp_path / "runs")
    result_a = eval_run(
        dataset=load_a,
        test=run_shared,
        evaluator=evaluate,
        target="dummy",
        ledger=ledger,
        registry=registry,
        run_id="dataset-a",
    )
    result_b = eval_run(
        dataset=load_b,
        test=run_shared,
        evaluator=evaluate,
        target="dummy",
        ledger=ledger,
        registry=registry,
        run_id="dataset-b",
    )

    shared_test_ref = run_shared.__evalkit_ref__
    assert result_a.manifest.test == result_b.manifest.test == shared_test_ref
    assert result_a.manifest.dataset == load_a.__evalkit_ref__
    assert result_b.manifest.dataset == load_b.__evalkit_ref__
    assert result_a.manifest.dataset != result_b.manifest.dataset
    assert result_a.executions[0].sample_id == "a1"
    assert result_b.executions[0].sample_id == "b1"


def test_idempotent_resume_skips_completed_samples(tmp_path: Path) -> None:
    registry = ComponentRegistry()
    calls: dict[str, int] = {"s1": 0, "s2": 0, "s3": 0}
    should_fail = [True]

    @eval_dataset("resume_dataset", version="1.0.0", registry=registry)
    def load_data():
        return [
            {"sample_id": "s1", "input": {"id": 1}, "reference": {"answer": "1"}},
            {"sample_id": "s2", "input": {"id": 2}, "reference": {"answer": "2"}},
            {"sample_id": "s3", "input": {"id": 3}, "reference": {"answer": "3"}},
        ]

    @eval_test("resume_test", version="1.0.0", registry=registry)
    def run_test(sample, target):
        calls[sample.sample_id] += 1
        if sample.sample_id == "s2" and should_fail[0]:
            raise RuntimeError("simulated interruption for s2")
        return {"answer": str(sample.input["id"])}

    _, evaluate = _simple_evaluator(registry)
    ledger = ExperimentLedger(tmp_path / "runs")
    kwargs = dict(
        dataset=load_data,
        test=run_test,
        evaluator=evaluate,
        target="dummy",
        ledger=ledger,
        registry=registry,
        run_id="resume-run",
    )

    first = eval_run(**kwargs)
    assert calls == {"s1": 1, "s2": 1, "s3": 1}
    status_by_id = {record.sample_id: record.status for record in first.executions}
    assert status_by_id == {"s1": "ok", "s2": "failed", "s3": "ok"}
    assert first.executions[1].error is not None

    should_fail[0] = False
    second = eval_run(**kwargs)
    assert calls == {"s1": 1, "s2": 2, "s3": 1}
    status_by_id = {record.sample_id: record.status for record in second.executions}
    assert status_by_id == {"s1": "ok", "s2": "ok", "s3": "ok"}
    assert ledger.load_executions("resume-run")[-1].status == "ok"
    assert all(result.status == "ok" for result in second.metric_results)


def test_re_eval_reuses_execution_records_without_inference(tmp_path: Path) -> None:
    registry = ComponentRegistry()
    test_calls = [0]

    @eval_dataset("reeval_dataset", version="1.0.0", registry=registry)
    def load_data():
        return [
            {"sample_id": "s1", "input": {}, "reference": {"answer": "a"}},
            {"sample_id": "s2", "input": {}, "reference": {"answer": "b"}},
        ]

    @eval_test("reeval_test", version="1.0.0", registry=registry)
    def run_test(sample, target):
        test_calls[0] += 1
        return {"answer": sample.reference["answer"]}

    @eval_metric("quality", version="1.0.0", registry=registry)
    def quality_v1(record):
        return {"score": 1.0}

    @eval_evaluator("quality_eval", version="1.0.0", metrics=[quality_v1], registry=registry)
    def evaluate_v1(record):
        return [quality_v1(record)]

    ledger = ExperimentLedger(tmp_path / "runs")
    source = eval_run(
        dataset=load_data,
        test=run_test,
        evaluator=evaluate_v1,
        target="dummy",
        ledger=ledger,
        registry=registry,
        run_id="source-run",
    )
    assert test_calls[0] == 2
    source_dir = ledger.run_dir("source-run")
    source_snapshot = {
        path.name: path.read_bytes()
        for path in source_dir.iterdir()
        if path.is_file()
    }

    @eval_metric("quality", version="2.0.0", registry=registry)
    def quality_v2(record):
        return {"score": 0.25}

    @eval_evaluator("quality_eval", version="2.0.0", metrics=[quality_v2], registry=registry)
    def evaluate_v2(record):
        return [quality_v2(record)]

    upgraded = re_eval(
        source.run_id,
        [evaluate_v2],
        strict_lock=True,
        ledger=ledger,
        registry=registry,
    )
    assert test_calls[0] == 2
    assert upgraded.run_id != source.run_id
    assert upgraded.reeval_of == source.run_id
    assert upgraded.manifest.evaluators == [evaluate_v2.__evalkit_ref__]
    assert upgraded.manifest.metrics == [quality_v2.__evalkit_ref__]
    assert [result.score for result in upgraded.metric_results] == [0.25, 0.25]
    assert all(result.metric_ref == quality_v2.__evalkit_ref__ for result in upgraded.metric_results)
    assert upgraded.manifest.dataset == source.manifest.dataset
    assert upgraded.manifest.test == source.manifest.test

    unchanged = {
        path.name: path.read_bytes()
        for path in source_dir.iterdir()
        if path.is_file()
    }
    assert unchanged == source_snapshot
    assert [result.score for result in ledger.load_metric_results(source.run_id)] == [1.0, 1.0]


def test_dirty_samples_are_skipped_and_do_not_pollute_mean(tmp_path: Path) -> None:
    registry = ComponentRegistry()
    metric_calls = [0]

    @eval_dataset("dirty_dataset", version="1.0.0", registry=registry)
    def load_data():
        return [
            {"sample_id": "failed", "input": {}, "reference": {"answer": "x"}},
            {"sample_id": "timeout", "input": {}, "reference": {"answer": "x"}},
            {"sample_id": "ok", "input": {}, "reference": {"answer": "ok"}},
        ]

    @eval_test("dirty_test", version="1.0.0", registry=registry)
    def run_test(sample, target):
        if sample.sample_id == "failed":
            raise RuntimeError("boom")
        if sample.sample_id == "timeout":
            time.sleep(0.2)
        return {"answer": sample.reference["answer"]}

    @eval_metric("accuracy", version="1.0.0", registry=registry)
    def accuracy(record):
        metric_calls[0] += 1
        return {"score": 1.0 if record.prediction.get("answer") == record.reference["answer"] else 0.0}

    @eval_evaluator("dirty_eval", version="1.0.0", metrics=[accuracy], registry=registry)
    def evaluate(record):
        return [accuracy(record)]

    ledger = ExperimentLedger(tmp_path / "runs")
    result = eval_run(
        dataset=load_data,
        test=run_test,
        evaluator=evaluate,
        target="dummy",
        runner=LocalRunner(timeout_s=0.03),
        ledger=ledger,
        registry=registry,
        run_id="dirty-run",
    )
    statuses = {record.sample_id: record.status for record in result.executions}
    assert statuses == {"failed": "failed", "timeout": "timeout", "ok": "ok"}
    assert result.executions[0].error["type"] == "RuntimeError"
    assert result.executions[1].error["type"] == "TimeoutError"
    metric_by_sample = {result.sample_id: result for result in result.metric_results}
    assert metric_by_sample["failed"].status == "skipped"
    assert metric_by_sample["failed"].score is None
    assert metric_by_sample["timeout"].status == "skipped"
    assert metric_by_sample["timeout"].score is None
    assert metric_by_sample["ok"].status == "ok"
    assert metric_by_sample["ok"].score == 1.0
    assert metric_calls[0] == 1

    comparison = ledger.compare(["dirty-run"])
    stats = comparison["accuracy"]
    assert stats["mean"] == 1.0
    assert stats["ok_count"] == 1
    assert stats["skipped_count"] == 2


def test_multi_seed_aggregation_and_compare(tmp_path: Path) -> None:
    registry = ComponentRegistry()
    sequence = [1.0, 0.0, 1.0, 1.0]
    call_index = [0]

    @eval_dataset("seed_dataset", version="1.0.0", registry=registry)
    def load_data():
        return [
            {"sample_id": "s1", "input": {}, "reference": {"answer": "x"}},
            {"sample_id": "s2", "input": {}, "reference": {"answer": "x"}},
        ]

    @eval_test("seed_test", version="1.0.0", registry=registry)
    def run_test(sample, target):
        value = sequence[call_index[0]]
        call_index[0] += 1
        return {"answer": f"{value}"}

    @eval_metric("accuracy", version="1.0.0", registry=registry)
    def accuracy(record):
        return {"score": float(record.prediction["answer"])}

    @eval_evaluator("seed_eval", version="1.0.0", metrics=[accuracy], registry=registry)
    def evaluate(record):
        return [accuracy(record)]

    ledger = ExperimentLedger(tmp_path / "runs")
    result = eval_run(
        dataset=load_data,
        test=run_test,
        evaluator=evaluate,
        target="dummy",
        seeds=[42, 2026],
        ledger=ledger,
        registry=registry,
        run_id="multi-seed",
    )
    assert result.run_ids == ("multi-seed-seed-42", "multi-seed-seed-2026")
    assert result.comparison is not None
    stats = result.comparison["accuracy"]
    assert stats["mean"] == pytest.approx(0.75)
    assert stats["std"] == pytest.approx(0.25)
    assert stats["ok_count"] == 4
    assert stats["skipped_count"] == 0

    manual = compare(result.run_ids, ledger=ledger)
    assert manual["accuracy"]["mean"] == pytest.approx(0.75)
    assert manual["accuracy"]["ok_count"] == 4
    assert manual["accuracy"]["skipped_count"] == 0
    assert result.summary()["mean"] == pytest.approx(0.75)


def test_strict_lock_rejects_tampered_persisted_digest(tmp_path: Path) -> None:
    registry = ComponentRegistry()

    @eval_dataset("lock_dataset", version="1.0.0", registry=registry)
    def load_data():
        return [{"sample_id": "s1", "input": {}, "reference": {"answer": "a"}}]

    @eval_test("lock_test", version="1.0.0", registry=registry)
    def run_test(sample, target):
        return {"answer": "a"}

    _, evaluate_v1 = _simple_evaluator(registry, metric_id="lock_metric", version="1.0.0")

    @eval_metric("lock_metric", version="2.0.0", registry=registry)
    def lock_metric_v2(record):
        return {"score": 1.0}

    @eval_evaluator(
        "eval_lock_metric",
        version="2.0.0",
        metrics=[lock_metric_v2],
        registry=registry,
    )
    def evaluate_v2(record):
        return [lock_metric_v2(record)]

    ledger = ExperimentLedger(tmp_path / "runs")
    result = eval_run(
        dataset=load_data,
        test=run_test,
        evaluator=evaluate_v1,
        target="dummy",
        ledger=ledger,
        registry=registry,
        run_id="locked-run",
    )
    manifest_path = ledger.run_dir(result.run_id) / "manifest.json"
    payload = json.loads(manifest_path.read_text(encoding="utf-8"))
    payload["test"]["digest"] = "sha256:" + "f" * 64
    manifest_path.write_text(json.dumps(payload), encoding="utf-8")

    with pytest.raises(DigestMismatchError):
        re_eval(
            result.run_id,
            [evaluate_v2],
            strict_lock=True,
            ledger=ledger,
            registry=registry,
        )


def test_trace_is_persisted_externally_as_jsonl(tmp_path: Path) -> None:
    registry = ComponentRegistry()

    @eval_dataset("trace_dataset", version="1.0.0", registry=registry)
    def load_data():
        return [{"sample_id": "s1", "input": {}, "reference": {"answer": "a"}}]

    @eval_test("trace_test", version="1.0.0", registry=registry)
    def run_test(sample, target):
        return {"answer": "a", "trace": [{"step": 1}, {"step": 2}]}

    _, evaluate = _simple_evaluator(registry, metric_id="trace_metric", version="1.0.0")
    ledger = ExperimentLedger(tmp_path / "runs")
    result = eval_run(
        dataset=load_data,
        test=run_test,
        evaluator=evaluate,
        target="dummy",
        ledger=ledger,
        registry=registry,
        run_id="trace-run",
    )
    record = result.executions[0]
    assert record.prediction == {"answer": "a"}
    assert record.trace_ref is not None
    assert record.trace_ref.endswith(".jsonl")
    trace_path = Path(record.trace_ref)
    assert trace_path.is_file()
    lines = [json.loads(line) for line in trace_path.read_text(encoding="utf-8").splitlines()]
    assert lines == [{"step": 1}, {"step": 2}]


def test_multiprocessing_runner_timeout_and_prediction(tmp_path: Path) -> None:
    registry = ComponentRegistry()

    @eval_dataset("mp_dataset", version="1.0.0", registry=registry)
    def load_data():
        return [
            {"sample_id": "fast", "input": {}, "reference": {"answer": "a"}},
            {"sample_id": "slow", "input": {}, "reference": {"answer": "a"}},
        ]

    @eval_test("mp_test", version="1.0.0", registry=registry)
    def run_test(sample, target):
        if sample.sample_id == "slow":
            time.sleep(2.0)
        return {"answer": "a"}

    _, evaluate = _simple_evaluator(registry, metric_id="mp_metric", version="1.0.0")
    ledger = ExperimentLedger(tmp_path / "runs")
    started = time.monotonic()
    result = eval_run(
        dataset=load_data,
        test=run_test,
        evaluator=evaluate,
        target="dummy",
        runner=MultiprocessingRunner(concurrency=2, timeout_s=0.05),
        ledger=ledger,
        registry=registry,
        run_id="mp-run",
    )
    elapsed = time.monotonic() - started
    statuses = {record.sample_id: record.status for record in result.executions}
    assert statuses == {"fast": "ok", "slow": "timeout"}
    assert result.executions[0].prediction == {"answer": "a"}
    assert result.executions[1].error["type"] == "TimeoutError"
    assert elapsed < 1.5
    assert result.manifest.runtime_name == "mp"
    assert isinstance(result.executions[0].test_ref, ArtifactRef)
