"""Contract tests for the standard target protocol and built-in test (TASK-019)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from evalkit.core import (
    ComponentRegistry,
    EvaluationRecord,
    ExperimentLedger,
    LocalRunner,
    Sample,
    SampleView,
    SchemaError,
    Target,
    builtin_target_test_ref,
    dataset as eval_dataset,
    derive_sample_seed,
    eval_run,
    evaluator as eval_evaluator,
    metric as eval_metric,
    predict_with_target,
    register_builtin_target_test,
    sha256_obj,
    target_predict,
)


def test_public_exports_and_sample_view_access() -> None:
    import evalkit
    import evalkit.core as core
    import evalkit.core.contracts as contracts
    import evalkit.core.targets as targets

    assert evalkit.SampleView is contracts.SampleView
    assert core.SampleView is contracts.SampleView
    assert evalkit.Target is targets.Target
    assert core.predict_with_target is targets.predict_with_target
    assert evalkit.target_predict is targets.target_predict
    assert core.builtin_target_test_ref is targets.builtin_target_test_ref
    assert evalkit.register_builtin_target_test is targets.register_builtin_target_test

    sample = Sample(
        sample_id="s1",
        input={"question": "q"},
        reference={"answer": "a"},
        metadata={"split": "dev"},
    )
    view = SampleView(sample)
    assert view.sample_id == "s1"
    assert view["sample_id"] == "s1"
    assert view.input == {"question": "q"}
    assert view["input"] == {"question": "q"}
    assert view.reference == {"answer": "a"}
    assert view["reference"] == {"answer": "a"}
    assert view.metadata == {"split": "dev"}
    assert view["metadata"] == {"split": "dev"}
    assert view.model_dump()["sample_id"] == "s1"
    assert list(view) == ["sample_id", "input", "reference", "metadata"]
    assert len(view) == 4
    with pytest.raises(KeyError):
        _ = view["missing"]


def test_predict_with_target_dispatch_and_errors() -> None:
    class StandardTarget:
        def predict(self, sample: SampleView) -> dict[str, Any]:
            return {
                "via_attr": sample.input["question"],
                "via_mapping": sample["input"]["question"],
            }

    target = StandardTarget()
    assert isinstance(target, Target)
    sample = Sample(sample_id="s1", input={"question": "hello"})
    assert predict_with_target(target, sample) == {
        "via_attr": "hello",
        "via_mapping": "hello",
    }
    assert predict_with_target(
        target,
        {"sample_id": "s2", "input": {"question": "mapping"}},
    ) == {
        "via_attr": "mapping",
        "via_mapping": "mapping",
    }
    assert predict_with_target(
        lambda view: {"callable": view.input["question"]},
        sample,
    ) == {"callable": "hello"}

    class SeedTarget:
        def predict(
            self,
            sample: SampleView,
            seed: int | None = None,
            sample_seed: int | None = None,
        ) -> dict[str, Any]:
            return {"seed": seed, "sample_seed": sample_seed}

    assert predict_with_target(SeedTarget(), sample, seed=3, sample_seed=9) == {
        "seed": 3,
        "sample_seed": 9,
    }

    class NoPredict:
        pass

    with pytest.raises(SchemaError, match="predict\\(sample\\) or be callable"):
        predict_with_target(NoPredict(), sample)

    class BadPrediction:
        def predict(self, sample: SampleView) -> Any:
            return ["not", "a", "mapping"]

    with pytest.raises(SchemaError, match="must be a mapping"):
        predict_with_target(BadPrediction(), sample)

    class _Awaitable:
        def __await__(self):
            yield

    class AsyncTarget:
        def predict(self, sample: SampleView) -> Any:
            return _Awaitable()

    with pytest.raises(SchemaError, match="Async targets"):
        predict_with_target(AsyncTarget(), sample)

    with pytest.raises(SchemaError, match="Target sample must be"):
        predict_with_target(target, "not-a-sample")

    class ReservedKeys:
        def predict(self, sample: SampleView) -> dict[str, Any]:
            return {
                "answer": "a",
                "usage": {"tokens": 2.0},
                "trace": [{"step": 1}],
            }

    reserved = predict_with_target(ReservedKeys(), sample)
    assert reserved == {
        "answer": "a",
        "usage": {"tokens": 2.0},
        "trace": [{"step": 1}],
    }


def test_builtin_target_predict_component_seed_usage_trace_fingerprint(
    tmp_path: Path,
) -> None:
    registry = ComponentRegistry()
    ref = register_builtin_target_test(registry)
    assert ref == builtin_target_test_ref()
    assert ref.artifact_id == "target_predict"
    assert ref.version == "1.0.0"
    assert target_predict.__evalkit_ref__ == ref
    record = registry.resolve_ref(ref, kind="test", strict_lock=True)
    assert record.target is target_predict

    @eval_dataset("proto_ds", version="1.0.0", registry=registry)
    def load_data():
        return [{"sample_id": "s1", "input": {"question": "q"}}]

    @eval_metric("proto_metric", version="1.0.0", registry=registry)
    def proto_metric(record):
        return {"score": 1.0}

    @eval_evaluator(
        "proto_eval",
        version="1.0.0",
        metrics=[proto_metric],
        registry=registry,
    )
    def proto_eval(record):
        return [proto_metric(record)]

    class SeedTarget:
        fingerprint = "proto-fingerprint"

        def predict(
            self,
            sample: SampleView,
            seed: int | None = None,
            sample_seed: int | None = None,
        ) -> dict[str, Any]:
            return {
                "question": sample.input["question"],
                "seed": seed,
                "sample_seed": sample_seed,
                "usage": {"tokens": 2.0},
                "trace": [{"step": 1}],
            }

    ledger = ExperimentLedger(tmp_path / "runs")
    runner = LocalRunner(trace_dir=tmp_path / "traces")
    result = eval_run(
        dataset=load_data,
        test=target_predict,
        evaluator=proto_eval,
        target=SeedTarget(),
        runner=runner,
        ledger=ledger,
        registry=registry,
        run_id="proto-run",
        seed=7,
    )
    execution = result.executions[0]
    assert execution.status == "ok"
    assert execution.prediction == {
        "question": "q",
        "seed": 7,
        "sample_seed": derive_sample_seed(7, "s1"),
    }
    assert execution.usage == {"tokens": 2.0}
    assert execution.trace_ref is not None
    assert result.manifest.target_fingerprint == sha256_obj("proto-fingerprint")
    assert result.seed_consumed is True
    assert isinstance(result.evaluations[0], EvaluationRecord)
    assert str(result.report.metrics[0].value) == "1.0"
    ledger.verify_run("proto-run", strict_lock=True, registry=registry)


def test_builtin_target_predict_without_seed_context() -> None:
    class EchoTarget:
        def predict(self, sample: SampleView) -> dict[str, Any]:
            return {"sample": sample.sample_id}

    assert target_predict(
        Sample(sample_id="s9", input={}),
        EchoTarget(),
    ) == {"sample": "s9"}
