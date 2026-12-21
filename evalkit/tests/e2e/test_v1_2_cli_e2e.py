"""CLI end-to-end regression for missing integrity records (TASK-010)."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

CLI = Path(sys.executable).with_name("evalkit")


def _cli_command() -> list[str]:
    if CLI.is_file():
        return [str(CLI)]
    return [sys.executable, "-m", "evalkit.cli.main"]


def _run_cli(args: list[str], *, cwd: Path):
    return subprocess.run(
        [*_cli_command(), *args],
        cwd=str(cwd),
        capture_output=True,
        text=True,
        timeout=90,
        check=False,
    )


def _script_text() -> str:
    return """
from evalkit.core import dataset, evaluator, metric, test


@dataset("integrity_cli_ds", version="1.0.0")
def load_data():
    return [{"sample_id": "s1", "input": {}, "reference": {"answer": "a"}}]


@test("integrity_cli_test", version="1.0.0")
def run_test(sample, target):
    return {"answer": "a"}


@metric("integrity_cli_metric", version="1.0.0")
def cli_metric(record):
    return {"score": 1.0}


@evaluator(
    "integrity_cli_eval",
    version="1.0.0",
    metrics=[cli_metric],
)
def cli_eval(record):
    return [cli_metric(record)]


target = "dummy"
"""


def _seed_script_text() -> str:
    return """
from evalkit.core import dataset, evaluator, metric, test


@dataset("seed_cli_ds", version="1.0.0")
def load_data():
    return [{"sample_id": "s1", "input": {}, "reference": {"answer": "a"}}]


@test("seed_cli_test", version="1.0.0")
def run_test(sample, target, seed, sample_seed):
    return {"seed": seed, "sample_seed": sample_seed}


@metric("seed_cli_metric", version="1.0.0")
def cli_metric(record):
    return {
        "score": 1.0,
        "details": {
            "seed": record.prediction["seed"],
            "sample_seed": record.prediction["sample_seed"],
        },
    }


@evaluator(
    "seed_cli_eval",
    version="1.0.0",
    metrics=[cli_metric],
)
def cli_eval(record):
    return [cli_metric(record)]


target = "dummy"
"""


def test_cli_verify_rejects_missing_integrity_record(tmp_path: Path) -> None:
    runs = tmp_path / "runs"
    script = tmp_path / "integrity_script.py"
    script.write_text(_script_text(), encoding="utf-8")

    run = _run_cli(
        [
            "run",
            "--script",
            str(script),
            "--output-dir",
            str(runs),
            "--run-id",
            "integrity-cli",
        ],
        cwd=tmp_path,
    )
    assert run.returncode == 0, run.stderr
    run_payload = json.loads(run.stdout)
    assert run_payload["seed_consumed"] is False
    assert run_payload["summary"]["seed_consumed"] is False

    verify = _run_cli(
        [
            "verify",
            "integrity-cli",
            "--script",
            str(script),
            "--output-dir",
            str(runs),
        ],
        cwd=tmp_path,
    )
    assert verify.returncode == 0, verify.stderr

    run_dir = runs / "integrity-cli"
    (run_dir / "integrity.json").unlink()
    report_path = run_dir / "report.json"
    report_payload = json.loads(report_path.read_text(encoding="utf-8"))
    report_payload["metrics"][0]["value"] = 0.123
    report_path.write_text(
        json.dumps(report_payload, ensure_ascii=False, sort_keys=True),
        encoding="utf-8",
    )

    for extra in ((), ("--allow-unresolved",)):
        tampered = _run_cli(
            [
                "verify",
                "integrity-cli",
                "--script",
                str(script),
                *extra,
                "--output-dir",
                str(runs),
            ],
            cwd=tmp_path,
        )
        assert tampered.returncode != 0
        error_payload = json.loads(tampered.stderr)
        assert error_payload["status"] == "error"
        assert error_payload["error"]["type"] == "DigestMismatchError"
        assert "integrity.json" in error_payload["error"]["message"]

    degraded = _run_cli(
        [
            "verify",
            "integrity-cli",
            "--script",
            str(script),
            "--allow-missing-integrity",
            "--output-dir",
            str(runs),
        ],
        cwd=tmp_path,
    )
    assert degraded.returncode == 0, degraded.stderr
    degraded_payload = json.loads(degraded.stdout)
    assert degraded_payload["status"] == "ok"
    assert degraded_payload["integrity_checked"] is False
    assert degraded_payload["warnings"]

    (run_dir / "integrity.json").write_text("{not-json", encoding="utf-8")
    unreadable = _run_cli(
        [
            "verify",
            "integrity-cli",
            "--script",
            str(script),
            "--output-dir",
            str(runs),
        ],
        cwd=tmp_path,
    )
    assert unreadable.returncode != 0
    assert json.loads(unreadable.stderr)["error"]["type"] == "DigestMismatchError"
    tolerated = _run_cli(
        [
            "verify",
            "integrity-cli",
            "--script",
            str(script),
            "--allow-missing-integrity",
            "--output-dir",
            str(runs),
        ],
        cwd=tmp_path,
    )
    assert tolerated.returncode == 0, tolerated.stderr
    assert json.loads(tolerated.stdout)["integrity_checked"] is False


def test_cli_run_passes_seed_and_marks_seed_consumed(tmp_path: Path) -> None:
    runs = tmp_path / "runs"
    script = tmp_path / "seed_script.py"
    script.write_text(_seed_script_text(), encoding="utf-8")

    run = _run_cli(
        [
            "run",
            "--script",
            str(script),
            "--seed",
            "17",
            "--output-dir",
            str(runs),
            "--run-id",
            "seed-cli",
        ],
        cwd=tmp_path,
    )
    assert run.returncode == 0, run.stderr
    payload = json.loads(run.stdout)
    assert payload["seed_consumed"] is True
    assert payload["summary"]["seed"] == 17
    assert payload["summary"]["seed_consumed"] is True
    assert payload["metric_results"][0]["details"]["seed"] == 17
    assert isinstance(payload["metric_results"][0]["details"]["sample_seed"], int)
