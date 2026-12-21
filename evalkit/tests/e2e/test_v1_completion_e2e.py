"""End-to-end tests for the V1 completion contracts."""

from __future__ import annotations

import json
import runpy
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest
import yaml

from evalkit.core import ExperimentLedger

CLI = Path(sys.executable).with_name("evalkit")


def _cli_command() -> list[str]:
    if CLI.is_file():
        return [str(CLI)]
    return [sys.executable, "-m", "evalkit.cli.main"]


def _run_cli(args: list[str], *, cwd: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [*_cli_command(), *args],
        cwd=str(cwd),
        capture_output=True,
        text=True,
        timeout=90,
        check=False,
    )


def _benchmark_script() -> str:
    return """
from evalkit.core import aggregator, dataset, evaluator, metric, test


@dataset("cli_bench_ds", version="1.0.0")
def load_data():
    return [
        {
            "sample_id": "s1",
            "input": {"question": "q"},
            "reference": {"answer": "a"},
        }
    ]


@test("cli_bench_test", version="1.0.0")
def run_test(sample, target):
    return {
        "answer": target.answer(sample),
        "usage": {"prompt_tokens": 2, "completion_tokens": 1, "total_tokens": 3},
    }


@metric("cli_bench_metric", version="1.0.0")
def bench_metric(record):
    return {"score": 1.0 if record.prediction["answer"] == "a" else 0.0}


@aggregator("cli_bench_agg", version="1.0.0")
def bench_agg(scores):
    return {"score": sum(scores) / len(scores), "details": {"count": len(scores)}}


@evaluator("cli_bench_eval", version="1.0.0", metrics=[bench_metric])
def bench_eval(record):
    return [bench_metric(record)]


class Target:
    __evalkit_fingerprint__ = "test-cli-bench-target-v1"

    def answer(self, sample):
        return "a"


target = Target()
"""


def _ref_payload(ref: Any) -> dict[str, Any]:
    return ref.model_dump(mode="json")


def test_cli_run_benchmark_yaml_and_tamper_rejection(tmp_path: Path) -> None:
    script_path = tmp_path / "bench_script.py"
    script_path.write_text(_benchmark_script(), encoding="utf-8")
    namespace = runpy.run_path(str(script_path), run_name="bench_script_module")
    payload = {
        "schema_version": "1.0.0",
        "benchmark_id": "cli-bench",
        "dataset": _ref_payload(namespace["load_data"].__evalkit_ref__),
        "test": _ref_payload(namespace["run_test"].__evalkit_ref__),
        "evaluators": [_ref_payload(namespace["bench_eval"].__evalkit_ref__)],
        "metrics": [_ref_payload(namespace["bench_metric"].__evalkit_ref__)],
        "aggregator": _ref_payload(namespace["bench_agg"].__evalkit_ref__),
        "seeds": [3, 4],
    }
    benchmark_path = tmp_path / "bench.yaml"
    benchmark_path.write_text(
        yaml.safe_dump(payload, sort_keys=False),
        encoding="utf-8",
    )
    runs = tmp_path / "runs"
    result = _run_cli(
        [
            "run",
            "--benchmark",
            str(benchmark_path),
            "--script",
            str(script_path),
            "--output-dir",
            str(runs),
            "--run-id",
            "cli-bench-run",
        ],
        cwd=tmp_path,
    )
    assert result.returncode == 0, result.stderr
    output = json.loads(result.stdout)
    assert output["status"] == "ok"
    assert output["run_ids"] == ["cli-bench-run-seed-3", "cli-bench-run-seed-4"]
    assert output["manifest"]["benchmark_id"] == "cli-bench"
    assert output["manifest"]["dataset"]["artifact_id"] == "cli_bench_ds"
    assert output["manifest"]["test"]["artifact_id"] == "cli_bench_test"
    assert output["manifest"]["evaluators"][0]["artifact_id"] == "cli_bench_eval"
    assert output["manifest"]["metrics"][0]["artifact_id"] == "cli_bench_metric"
    assert output["report"]["run_id"] == "cli-bench-run-seed-3"
    assert output["report"]["metrics"][0]["value"] == pytest.approx(1.0)
    assert output["report"]["metrics"][0]["aggregator_ref"]["artifact_id"] == "cli_bench_agg"
    assert output["report"]["metrics"][0]["details"]["count"] == 1
    assert len(output["reports"]) == 2
    assert Path(output["report_path"]).is_file()

    ledger = ExperimentLedger(runs)
    assert ledger.load_manifest("cli-bench-run-seed-3").seed == 3
    assert ledger.load_manifest("cli-bench-run-seed-4").seed == 4
    for run_id in ("cli-bench-run-seed-3", "cli-bench-run-seed-4"):
        report = ledger.load_report(run_id, strict_lock=True)
        assert report.run_id == run_id
        assert report.metrics[0].value == pytest.approx(1.0)
        execution = ledger.load_executions(run_id, strict_lock=True)[0]
        assert execution.usage == {
            "prompt_tokens": 2.0,
            "completion_tokens": 1.0,
            "total_tokens": 3.0,
        }
        assert "usage" not in execution.prediction
    ledger.verify_run("cli-bench-run-seed-3", strict_lock=True)

    tampered = json.loads(json.dumps(payload))
    tampered["test"]["digest"] = "sha256:" + "0" * 64
    tampered_path = tmp_path / "tampered.yaml"
    tampered_path.write_text(
        yaml.safe_dump(tampered, sort_keys=False),
        encoding="utf-8",
    )
    rejected = _run_cli(
        [
            "run",
            "--benchmark",
            str(tampered_path),
            "--script",
            str(script_path),
            "--output-dir",
            str(runs),
            "--run-id",
            "cli-bench-rejected",
        ],
        cwd=tmp_path,
    )
    assert rejected.returncode != 0
    error_payload = json.loads(rejected.stderr)
    assert error_payload["status"] == "error"
    assert error_payload["error"]["type"] == "DigestMismatchError"


def test_cli_compare_exposes_interval_fields(tmp_path: Path) -> None:
    script_path = tmp_path / "compare_script.py"
    script_path.write_text(
        _benchmark_script(),
        encoding="utf-8",
    )
    runs = tmp_path / "runs"
    run = _run_cli(
        [
            "run",
            "--script",
            str(script_path),
            "--dataset",
            "cli_bench_ds",
            "--test",
            "cli_bench_test",
            "--evaluator",
            "cli_bench_eval",
            "--seeds",
            "1",
            "2",
            "--output-dir",
            str(runs),
            "--run-id",
            "cli-ci",
        ],
        cwd=tmp_path,
    )
    assert run.returncode == 0, run.stderr
    run_payload = json.loads(run.stdout)
    compare = _run_cli(
        [
            "compare",
            *run_payload["run_ids"],
            "--output-dir",
            str(runs),
        ],
        cwd=tmp_path,
    )
    assert compare.returncode == 0, compare.stderr
    compare_payload = json.loads(compare.stdout)
    stats = compare_payload["metrics"]["cli_bench_metric"]
    assert stats["mean"] == pytest.approx(1.0)
    assert stats["ci95_low"] == pytest.approx(1.0)
    assert stats["ci95_high"] == pytest.approx(1.0)
    assert compare_payload["ci95_low"] == pytest.approx(1.0)
