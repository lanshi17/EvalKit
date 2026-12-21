"""Contract tests for explicit seed propagation through Local/Multiprocessing runners."""

from __future__ import annotations

from pathlib import Path

import pytest

from evalkit.core import (
    ComponentRegistry,
    ExperimentLedger,
    LocalRunner,
    MultiprocessingRunner,
    Runner,
    dataset as eval_dataset,
    eval_run,
    evaluator as eval_evaluator,
    metric as eval_metric,
    test as eval_test,
)
from evalkit.core.runner import (
    _execute_test,
    _Outcome,
    call_with_seed,
    current_seed_context,
    derive_sample_seed,
)


def _seed_fixture(registry: ComponentRegistry):
    @eval_dataset("seed_ctx_ds", version="1.0.0", registry=registry)
    def load_data():
        return [
            {"sample_id": "s1", "input": {}, "reference": {"answer": "a"}},
            {"sample_id": "s2", "input": {}, "reference": {"answer": "a"}},
        ]

    @eval_test("seed_ctx_test", version="1.0.0", registry=registry)
    def seeded_test(sample, target, seed, sample_seed):
        return {"seed": seed, "sample_seed": sample_seed}

    @eval_metric("seed_ctx_metric", version="1.0.0", registry=registry)
    def seed_metric(record):
        return {
            "score": 1.0,
            "details": {
                "seed": record.prediction["seed"],
                "sample_seed": record.prediction["sample_seed"],
            },
        }

    @eval_evaluator(
        "seed_ctx_eval",
        version="1.0.0",
        metrics=[seed_metric],
        registry=registry,
    )
    def seed_eval(record):
        return [seed_metric(record)]

    return load_data, seeded_test, seed_eval


@pytest.mark.parametrize(
    "runner_factory",
    [
        lambda: LocalRunner(concurrency=2),
        lambda: MultiprocessingRunner(concurrency=2),
    ],
    ids=["local", "mp"],
)
def test_runners_pass_seed_and_derived_sample_seed(
    tmp_path: Path,
    runner_factory,
) -> None:
    registry = ComponentRegistry()
    load_data, seeded_test, seed_eval = _seed_fixture(registry)
    ledger = ExperimentLedger(tmp_path / "runs")
    result = eval_run(
        dataset=load_data,
        test=seeded_test,
        evaluator=seed_eval,
        target="dummy",
        seeds=[7],
        runner=runner_factory(),
        ledger=ledger,
        registry=registry,
        run_id="seed-context",
    )
    predictions = {
        record.sample_id: record.prediction for record in result.executions
    }
    assert predictions["s1"]["seed"] == 7
    assert predictions["s2"]["seed"] == 7
    assert predictions["s1"]["sample_seed"] == derive_sample_seed(7, "s1")
    assert predictions["s2"]["sample_seed"] == derive_sample_seed(7, "s2")
    assert predictions["s1"]["sample_seed"] != predictions["s2"]["sample_seed"]
    summary = result.summary()
    assert summary["seed"] == 7
    assert summary["seed_consumed"] is True


def test_summary_marks_seed_consumed_false_for_legacy_test(tmp_path: Path) -> None:
    registry = ComponentRegistry()

    @eval_dataset("legacy_seed_ds", version="1.0.0", registry=registry)
    def load_data():
        return [{"sample_id": "s1", "input": {}, "reference": {"answer": "a"}}]

    @eval_test("legacy_seed_test", version="1.0.0", registry=registry)
    def legacy_test(sample, target):
        return {"answer": "a"}

    @eval_metric("legacy_seed_metric", version="1.0.0", registry=registry)
    def legacy_metric(record):
        return {"score": 1.0}

    @eval_evaluator(
        "legacy_seed_eval",
        version="1.0.0",
        metrics=[legacy_metric],
        registry=registry,
    )
    def legacy_eval(record):
        return [legacy_metric(record)]

    ledger = ExperimentLedger(tmp_path / "runs")
    result = eval_run(
        dataset=load_data,
        test=legacy_test,
        evaluator=legacy_eval,
        target="dummy",
        seed=13,
        ledger=ledger,
        registry=registry,
        run_id="legacy-seed",
    )
    summary = result.summary()
    assert summary["seed"] == 13
    assert summary["seed_consumed"] is False


def test_target_accepts_seed_context_and_positional_only_seed(tmp_path: Path) -> None:
    registry = ComponentRegistry()

    class SeedTarget:
        __evalkit_seed_consumed__ = True
        __evalkit_fingerprint__ = "seed-context-target"

        def run(self, request, seed=None, sample_seed=None):
            context = current_seed_context()
            return {
                "seed": seed,
                "sample_seed": sample_seed,
                "context": context,
                "request": request,
            }

    @eval_dataset("context_ds", version="1.0.0", registry=registry)
    def load_data():
        return [{"sample_id": "s1", "input": {}, "reference": {"answer": "a"}}]

    @eval_test("context_test", version="1.0.0", registry=registry)
    def context_test(sample, target, seed, sample_seed, /):
        return target.run(
            sample.input,
            seed=seed,
            sample_seed=sample_seed,
        )

    @eval_metric("context_metric", version="1.0.0", registry=registry)
    def context_metric(record):
        return {"score": 1.0, "details": record.prediction}

    @eval_evaluator(
        "context_eval",
        version="1.0.0",
        metrics=[context_metric],
        registry=registry,
    )
    def context_eval(record):
        return [context_metric(record)]

    ledger = ExperimentLedger(tmp_path / "runs")
    result = eval_run(
        dataset=load_data,
        test=context_test,
        evaluator=context_eval,
        target=SeedTarget(),
        seed=21,
        ledger=ledger,
        registry=registry,
        run_id="context-run",
    )
    prediction = result.executions[0].prediction
    assert prediction["seed"] == 21
    assert prediction["sample_seed"] == derive_sample_seed(21, "s1")
    assert prediction["context"] == {
        "seed": 21,
        "sample_seed": derive_sample_seed(21, "s1"),
    }
    assert result.summary()["seed_consumed"] is True

    direct = call_with_seed(
        lambda value, seed=None: (value, seed),
        "x",
        seed=3,
    )
    assert direct == ("x", 3)


def test_legacy_runner_dispatch_without_seed_still_works(tmp_path: Path) -> None:
    registry = ComponentRegistry()

    @eval_dataset("legacy_ds", version="1.0.0", registry=registry)
    def load_data():
        return [{"sample_id": "s1", "input": {}, "reference": {"answer": "a"}}]

    @eval_test("legacy_test", version="1.0.0", registry=registry)
    def legacy_test(sample, target):
        return {"answer": "a"}

    @eval_metric("legacy_metric", version="1.0.0", registry=registry)
    def legacy_metric(record):
        return {"score": 1.0}

    @eval_evaluator(
        "legacy_eval",
        version="1.0.0",
        metrics=[legacy_metric],
        registry=registry,
    )
    def legacy_eval(record):
        return [legacy_metric(record)]

    class LegacyRunner(Runner):
        runtime_name = "local"

        def _dispatch(
            self,
            pending,
            *,
            test_fn,
            target,
            timeout_s,
            on_result,
        ):
            for index, sample, trace_path in pending:
                on_result(
                    index,
                    _execute_test(test_fn, sample, target, trace_path),
                )

    ledger = ExperimentLedger(tmp_path / "runs")
    result = eval_run(
        dataset=load_data,
        test=legacy_test,
        evaluator=legacy_eval,
        target="dummy",
        runner=LegacyRunner(),
        ledger=ledger,
        registry=registry,
        run_id="legacy-runner",
    )
    assert result.executions[0].status == "ok"
    assert result.summary()["seed_consumed"] is False


def test_rag_qa_plugin_target_receives_seed_and_sample_seed(tmp_path: Path) -> None:
    registry = ComponentRegistry()
    registry.discover_entry_points()
    rag_test = registry.resolve_ref("rag_qa_test", "1.0.0", kind="test").target
    seen: list[tuple[int | None, int | None]] = []

    @eval_dataset("rag_seed_ds", version="1.0.0", registry=registry)
    def load_data():
        return [
            {
                "sample_id": "s1",
                "input": {"question": "q", "mode": "e2e"},
                "reference": {"answer": "a"},
            }
        ]

    @eval_metric("rag_seed_metric", version="1.0.0", registry=registry)
    def rag_seed_metric(record):
        return {"score": 1.0}

    @eval_evaluator(
        "rag_seed_eval",
        version="1.0.0",
        metrics=[rag_seed_metric],
        registry=registry,
    )
    def rag_seed_eval(record):
        return [rag_seed_metric(record)]

    class RagSeedTarget:
        __evalkit_fingerprint__ = "rag-seed-target"

        def run(self, request, seed=None, sample_seed=None):
            seen.append((seed, sample_seed))
            return {
                "answer": "a",
                "contexts": ["ctx"],
                "citations": ["ctx"],
            }

    ledger = ExperimentLedger(tmp_path / "runs")
    result = eval_run(
        dataset=load_data,
        test=rag_test,
        evaluator=rag_seed_eval,
        target=RagSeedTarget(),
        seed=33,
        ledger=ledger,
        registry=registry,
        run_id="rag-seed-run",
    )
    assert result.executions[0].status == "ok"
    assert seen[0][0] == 33
    assert seen[0][1] == derive_sample_seed(33, "s1")
    assert result.summary()["seed_consumed"] is True
