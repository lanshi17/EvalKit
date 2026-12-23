"""End-to-end tests for the 1.2.4 CLI follow-up feedback items."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

from evalkit import __version__

CLI = Path(sys.executable).with_name("evalkit")


def _cli_command() -> list[str]:
    if CLI.is_file():
        return [str(CLI)]
    return [sys.executable, "-m", "evalkit.cli.main"]


def _run_cli(
    args: list[str],
    *,
    cwd: Path,
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [*_cli_command(), *args],
        cwd=str(cwd),
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
        env=os.environ.copy(),
    )


SCRIPT = """
from evalkit.core import dataset, evaluator, metric, target, test


@dataset("compact_ds", version="1.0.0")
def load_data():
    return [
        {"sample_id": "s1", "input": {"q": "a"}, "reference": {"answer": "a"}},
        {"sample_id": "s2", "input": {"q": "b"}, "reference": {"answer": "b"}},
    ]


@target("compact_target", version="1.0.0")
def build_target(config=None):
    class Adapter:
        def predict(self, sample):
            return {"answer": sample.input["q"]}

    return Adapter()


@test("compact_test", version="1.0.0")
def run_test(sample, target):
    return target.predict(sample)


@metric("compact_metric", version="1.0.0")
def compact_metric(record):
    expected = (record.reference or {}).get("answer")
    return {
        "score": 1.0 if record.prediction.get("answer") == expected else 0.0,
        "details": {"expected": expected},
    }


@evaluator("compact_eval", version="1.0.0", metrics=[compact_metric])
def compact_eval(record):
    return [compact_metric(record)]
"""


def test_cli_version_flag_prints_version_without_subcommand(tmp_path: Path) -> None:
    result = _run_cli(["--version"], cwd=tmp_path)
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == f"evalkit {__version__}"


def test_summary_only_is_compact_while_full_output_keeps_details(tmp_path: Path) -> None:
    script = tmp_path / "compact_script.py"
    script.write_text(SCRIPT, encoding="utf-8")
    runs = tmp_path / "runs"
    common = [
        "run",
        "--script",
        str(script),
        "--dataset",
        "compact_ds",
        "--test",
        "compact_test",
        "--target",
        "compact_target",
        "--evaluator",
        "compact_eval",
        "--output-dir",
        str(runs),
    ]

    full_result = _run_cli([*common, "--run-id", "full-run"], cwd=tmp_path)
    assert full_result.returncode == 0, full_result.stderr
    full = json.loads(full_result.stdout)
    assert "report" in full and "reports" in full
    assert "report" in full["summary"]
    assert full["summary"]["metrics"]["compact_metric"]["per_run"]["full-run"]["scores"]
    assert "details" in full["summary"]["metrics"]["compact_metric"]["per_run"]["full-run"]
    assert "details" in full["metric_summary"]["compact_metric"]

    compact_result = _run_cli(
        [*common, "--run-id", "compact-run", "--summary-only"],
        cwd=tmp_path,
    )
    assert compact_result.returncode == 0, compact_result.stderr
    compact = json.loads(compact_result.stdout)
    assert len(compact_result.stdout) < len(full_result.stdout)
    assert "metric_results" not in compact
    assert "report" not in compact
    assert "reports" not in compact
    assert "report" not in compact["summary"]
    metric = compact["summary"]["metrics"]["compact_metric"]
    assert metric["mean"] == 1.0
    assert metric["per_run"]["compact-run"]["mean"] == 1.0
    assert "scores" not in metric["per_run"]["compact-run"]
    assert "details" not in metric["per_run"]["compact-run"]
    assert "details" not in compact["metric_summary"]["compact_metric"]
    assert Path(compact["report_path"]).is_file()

    reeval_result = _run_cli(
        [
            "re-eval",
            "full-run",
            "--script",
            str(script),
            "--evaluator",
            "compact_eval",
            "--summary-only",
            "--new-run-id",
            "compact-reeval",
            "--output-dir",
            str(runs),
        ],
        cwd=tmp_path,
    )
    assert reeval_result.returncode == 0, reeval_result.stderr
    reeval = json.loads(reeval_result.stdout)
    assert "report" not in reeval
    assert "report" not in reeval["summary"]
    assert "details" not in reeval["metric_summary"]["compact_metric"]
    assert "scores" not in reeval["summary"]["metrics"]["compact_metric"]["per_run"]["compact-reeval"]
    assert Path(reeval["report_path"]).is_file()
