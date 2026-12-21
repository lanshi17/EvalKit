"""Contract tests for missing integrity records failing closed (TASK-010)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from evalkit.core import (
    ArtifactNotFoundError,
    ComponentRegistry,
    DigestMismatchError,
    ExperimentLedger,
    dataset as eval_dataset,
    eval_run,
    evaluator as eval_evaluator,
    metric as eval_metric,
    test as eval_test,
)


def test_strict_verify_rejects_missing_integrity_record(tmp_path: Path) -> None:
    registry = ComponentRegistry()

    @eval_dataset("integrity_ds", version="1.0.0", registry=registry)
    def load_data():
        return [{"sample_id": "s1", "input": {}, "reference": {"answer": "a"}}]

    @eval_test("integrity_test", version="1.0.0", registry=registry)
    def run_test(sample, target):
        return {"answer": "a"}

    @eval_metric("integrity_metric", version="1.0.0", registry=registry)
    def integrity_metric(record):
        return {"score": 1.0}

    @eval_evaluator(
        "integrity_eval",
        version="1.0.0",
        metrics=[integrity_metric],
        registry=registry,
    )
    def integrity_eval(record):
        return [integrity_metric(record)]

    ledger = ExperimentLedger(tmp_path / "runs")
    eval_run(
        dataset=load_data,
        test=run_test,
        evaluator=integrity_eval,
        target="dummy",
        ledger=ledger,
        registry=registry,
        run_id="integrity-run",
    )
    ledger.verify_run("integrity-run", strict_lock=True, registry=registry)
    assert ledger.integrity_checked("integrity-run") is True

    integrity_path = ledger.run_dir("integrity-run") / "integrity.json"
    integrity_path.unlink()
    report_path = ledger.report_path("integrity-run")
    report_payload = json.loads(report_path.read_text(encoding="utf-8"))
    report_payload["metrics"][0]["value"] = 0.123
    report_path.write_text(
        json.dumps(report_payload, ensure_ascii=False, sort_keys=True),
        encoding="utf-8",
    )

    with pytest.raises(DigestMismatchError, match="integrity.json"):
        ledger.verify_run("integrity-run", strict_lock=True, registry=registry)
    with pytest.raises(DigestMismatchError, match="integrity.json"):
        ledger.verify_run(
            "integrity-run",
            strict_lock=True,
            registry=registry,
            allow_unresolved=True,
        )
    manifest, executions, evaluations, metric_results = ledger.verify_run(
        "integrity-run",
        strict_lock=True,
        registry=registry,
        allow_missing_integrity=True,
    )
    assert manifest.run_id == "integrity-run"
    assert len(executions) == 1
    assert len(evaluations) == 1
    assert len(metric_results) == 1
    assert ledger.integrity_checked("integrity-run") is False

    integrity_path.write_text("{not-json", encoding="utf-8")
    with pytest.raises(DigestMismatchError, match="unreadable"):
        ledger.verify_run("integrity-run", strict_lock=True, registry=registry)
    ledger.verify_run(
        "integrity-run",
        strict_lock=True,
        registry=registry,
        allow_missing_integrity=True,
    )
    assert ledger.integrity_checked("integrity-run") is False

    integrity_path.write_text('{"files": []}', encoding="utf-8")
    with pytest.raises(DigestMismatchError, match="malformed"):
        ledger.verify_run(
            "integrity-run",
            strict_lock=True,
            registry=registry,
            allow_missing_integrity=True,
        )
    with pytest.raises(ArtifactNotFoundError):
        ledger.verify_run("missing-run", strict_lock=True, registry=registry)
