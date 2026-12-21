"""CLI end-to-end tests for V1.1 harness usability and fail-closed exits."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

from evalkit.core import sha256_obj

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
import json
import os

from evalkit.core import dataset, evaluator, metric, test

import sibling_helper


@dataset("cfg_ds", version="1.0.0")
def load_data():
    return [
        {
            "sample_id": "s1",
            "input": {},
            "reference": {"answer": sibling_helper.ANSWER},
            "metadata": {"source": "cli"},
        }
    ]


@test("cfg_test", version="1.0.0")
def run_test(sample, target):
    config = json.loads(os.environ.get("EVALKIT_CLI_CONFIG", "{}"))
    return {"answer": sibling_helper.ANSWER, "cfg": config.get("name")}


@metric("cfg_metric", version="1.0.0")
def cfg_metric(record):
    expected = "alpha"
    return {
        "score": 1.0 if record.prediction.get("cfg") == expected else 0.0,
        "details": {"metadata_source": record.metadata.get("source")},
    }


@evaluator("cfg_eval", version="1.0.0", metrics=[cfg_metric])
def cfg_eval(record):
    return [cfg_metric(record)]


def build_target(config):
    class Target:
        __evalkit_fingerprint__ = f"cfg-target:{config['name'] if config else None}"

    return Target()
"""


def _error_script_text() -> str:
    return """
from evalkit.core import dataset, evaluator, metric, test


@dataset("err_ds", version="1.0.0")
def load_data():
    return [{"sample_id": "s1", "input": {}, "reference": {"answer": "a"}}]


@test("err_test", version="1.0.0")
def run_test(sample, target):
    return {"answer": "a"}


@metric("err_metric", version="1.0.0")
def err_metric(record):
    return {"score": 2.0}


@evaluator("err_eval", version="1.0.0", metrics=[err_metric])
def err_eval(record):
    return [err_metric(record)]


target = "dummy"
"""


def test_cli_script_sys_path_config_summary_only_and_verify_resolution(
    tmp_path: Path,
) -> None:
    runs = tmp_path / "runs"
    script = tmp_path / "cfg_script.py"
    script.write_text(_script_text(), encoding="utf-8")
    (tmp_path / "sibling_helper.py").write_text('ANSWER = "a"\n', encoding="utf-8")

    alpha = _run_cli(
        [
            "run",
            "--script",
            str(script),
            "--config",
            json.dumps({"name": "alpha"}),
            "--summary-only",
            "--output-dir",
            str(runs),
            "--run-id",
            "cfg-alpha",
        ],
        cwd=tmp_path,
    )
    assert alpha.returncode == 0, alpha.stderr
    payload = json.loads(alpha.stdout)
    assert payload["status"] == "ok"
    assert "metric_results" not in payload
    assert payload["metric_summary"]["cfg_metric"]["value"] == pytest.approx(1.0)
    assert payload["metric_summary"]["cfg_metric"]["ok_count"] == 1
    assert payload["metric_error_count"] == 0
    assert payload["manifest"]["target_fingerprint"] == sha256_obj("cfg-target:alpha")

    beta = _run_cli(
        [
            "run",
            "--script",
            str(script),
            "--config",
            json.dumps({"name": "beta"}),
            "--output-dir",
            str(runs),
            "--run-id",
            "cfg-beta",
        ],
        cwd=tmp_path,
    )
    assert beta.returncode == 0, beta.stderr
    beta_payload = json.loads(beta.stdout)
    assert beta_payload["metric_summary"]["cfg_metric"]["value"] == pytest.approx(0.0)
    assert beta_payload["manifest"]["target_fingerprint"] == sha256_obj("cfg-target:beta")
    assert "metric_results" in beta_payload

    unresolved = _run_cli(
        ["verify", "cfg-alpha", "--output-dir", str(runs)],
        cwd=tmp_path,
    )
    assert unresolved.returncode != 0
    assert json.loads(unresolved.stderr)["error"]["type"] == "ArtifactNotFoundError"

    offline = _run_cli(
        [
            "verify",
            "cfg-alpha",
            "--allow-unresolved",
            "--output-dir",
            str(runs),
        ],
        cwd=tmp_path,
    )
    assert offline.returncode == 0, offline.stderr

    resolved = _run_cli(
        [
            "verify",
            "cfg-alpha",
            "--script",
            str(script),
            "--output-dir",
            str(runs),
        ],
        cwd=tmp_path,
    )
    assert resolved.returncode == 0, resolved.stderr


def test_cli_metric_errors_fail_exit_and_verify_gate(tmp_path: Path) -> None:
    runs = tmp_path / "runs"
    script = tmp_path / "err_script.py"
    script.write_text(_error_script_text(), encoding="utf-8")

    failed = _run_cli(
        [
            "run",
            "--script",
            str(script),
            "--output-dir",
            str(runs),
            "--run-id",
            "err-run",
        ],
        cwd=tmp_path,
    )
    assert failed.returncode != 0
    failed_payload = json.loads(failed.stdout)
    assert failed_payload["status"] == "error"
    assert failed_payload["metric_error_count"] >= 1
    assert json.loads(failed.stderr)["error"]["type"] == "MetricErrors"

    allowed = _run_cli(
        [
            "run",
            "--script",
            str(script),
            "--allow-metric-errors",
            "--output-dir",
            str(runs),
            "--run-id",
            "err-allowed",
        ],
        cwd=tmp_path,
    )
    assert allowed.returncode == 0, allowed.stderr
    allowed_payload = json.loads(allowed.stdout)
    assert allowed_payload["status"] == "ok"
    assert allowed_payload["metric_error_count"] >= 1

    rejected = _run_cli(
        [
            "verify",
            "err-allowed",
            "--script",
            str(script),
            "--output-dir",
            str(runs),
        ],
        cwd=tmp_path,
    )
    assert rejected.returncode != 0
    assert json.loads(rejected.stderr)["status"] == "error"

    verified = _run_cli(
        [
            "verify",
            "err-allowed",
            "--script",
            str(script),
            "--allow-metric-errors",
            "--output-dir",
            str(runs),
        ],
        cwd=tmp_path,
    )
    assert verified.returncode == 0, verified.stderr
    verified_payload = json.loads(verified.stdout)
    assert verified_payload["status"] == "ok"
