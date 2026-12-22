"""CLI end-to-end test for P0 runtime configs, resources, and built-in test."""

from __future__ import annotations

import json
import os
import runpy
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest
import yaml

from evalkit.core import (
    ResourceRef,
    builtin_target_test_ref,
    sha256_file,
)

CLI = Path(sys.executable).with_name("evalkit")


def _cli_command() -> list[str]:
    if CLI.is_file():
        return [str(CLI)]
    return [sys.executable, "-m", "evalkit.cli.main"]


def _run_cli(
    args: list[str],
    *,
    cwd: Path,
    env: dict[str, str] | None = None,
) -> subprocess.CompletedProcess[str]:
    merged_env = os.environ.copy()
    if env:
        merged_env.update(env)
    return subprocess.run(
        [*_cli_command(), *args],
        cwd=str(cwd),
        capture_output=True,
        text=True,
        timeout=90,
        check=False,
        env=merged_env,
    )


SCRIPT_SOURCE = """
from evalkit.core import dataset, evaluator, metric, target


@dataset("p0_ds", version="1.0.0")
def load_data(config=None):
    return (config or {}).get("samples", [])


@target("p0_target", version="1.0.0")
def build_target(config=None):
    label = (config or {}).get("label", "none")

    class Adapter:
        def predict(self, sample):
            return {
                "answer": f"{label}:{sample.input['q']}",
                "usage": {"tokens": 1.0},
            }

    return Adapter()


@metric("p0_metric", version="1.0.0")
def p0_metric(record):
    return {"score": 1.0}


@evaluator("p0_eval", version="1.0.0", metrics=[p0_metric])
def p0_eval(record):
    return [p0_metric(record)]
"""


def _ref_payload(value: Any) -> dict[str, Any]:
    if hasattr(value, "model_dump"):
        return value.model_dump(mode="json")
    return dict(value)


def test_cli_benchmark_runtime_configs_resources_and_builtin_test(
    tmp_path: Path,
) -> None:
    script = tmp_path / "p0_script.py"
    script.write_text(SCRIPT_SOURCE, encoding="utf-8")
    namespace = runpy.run_path(str(script))
    resource_path = tmp_path / "data" / "gold.json"
    resource_path.parent.mkdir()
    resource_path.write_text('{"rows": 2}', encoding="utf-8")
    resource = ResourceRef(
        resource_id="gold",
        version="2026.1",
        path="data/gold.json",
        digest=sha256_file(resource_path),
    )
    spec_dataset_config = {
        "label": "spec-dataset",
        "samples": [{"sample_id": "spec-sample", "input": {"q": "hi"}}],
    }
    spec_target_config = {"label": "spec-target"}
    benchmark = {
        "schema_version": "1.0.0",
        "benchmark_id": "p0-cli-bench",
        "dataset": _ref_payload(namespace["load_data"].__evalkit_ref__),
        "test": _ref_payload(builtin_target_test_ref()),
        "target": _ref_payload(namespace["build_target"].__evalkit_ref__),
        "evaluators": [_ref_payload(namespace["p0_eval"].__evalkit_ref__)],
        "metrics": [_ref_payload(namespace["p0_metric"].__evalkit_ref__)],
        "dataset_config": spec_dataset_config,
        "target_config": spec_target_config,
        "resources": [resource.model_dump(mode="json")],
        "seeds": [42],
    }
    benchmark_path = tmp_path / "bench.yaml"
    benchmark_path.write_text(
        yaml.safe_dump(benchmark, sort_keys=False),
        encoding="utf-8",
    )
    runs = tmp_path / "runs"
    common = [
        "--benchmark",
        str(benchmark_path),
        "--script",
        str(script),
        "--output-dir",
        str(runs),
        "--resource-base-dir",
        str(tmp_path),
    ]

    result = _run_cli(
        ["run", *common, "--run-id", "p0-cli-spec"],
        cwd=tmp_path,
    )
    assert result.returncode == 0, result.stderr
    payload = json.loads(result.stdout)
    assert payload["status"] == "ok"
    assert payload["manifest"]["dataset_config"] == spec_dataset_config
    assert payload["manifest"]["target_config"] == spec_target_config
    assert payload["manifest"]["resources"] == [resource.model_dump(mode="json")]
    assert payload["metric_results"][0]["details"] == {}
    assert payload["metric_summary"]["p0_metric"]["value"] == pytest.approx(1.0)
    assert payload["manifest"]["target"]["artifact_id"] == "p0_target"

    verify = _run_cli(
        [
            "verify",
            "p0-cli-spec",
            "--script",
            str(script),
            "--output-dir",
            str(runs),
            "--resource-base-dir",
            str(tmp_path),
        ],
        cwd=tmp_path,
    )
    assert verify.returncode == 0, verify.stderr
    verified = json.loads(verify.stdout)
    assert verified["status"] == "ok"
    assert verified["manifest"]["test"]["artifact_id"] == "target_predict"

    override_config = {
        "label": "cli",
        "samples": [{"sample_id": "cli-sample", "input": {"q": "override"}}],
    }
    overridden = _run_cli(
        [
            "run",
            *common,
            "--config",
            json.dumps(override_config),
            "--run-id",
            "p0-cli-override",
        ],
        cwd=tmp_path,
    )
    assert overridden.returncode == 0, overridden.stderr
    override_payload = json.loads(overridden.stdout)
    assert override_payload["manifest"]["dataset_config"] == override_config
    assert override_payload["manifest"]["target_config"] == override_config
    assert override_payload["manifest"]["dataset_content_digest"] != payload[
        "manifest"
    ]["dataset_content_digest"]

    executions_path = runs / "p0-cli-override" / "executions.jsonl"
    first_execution = json.loads(
        executions_path.read_text(encoding="utf-8").splitlines()[0]
    )
    assert first_execution["sample_id"] == "cli-sample"
    assert first_execution["prediction"] == {"answer": "cli:override"}
    assert first_execution["usage"] == {"tokens": 1.0}

    tampered = _run_cli(
        [
            "verify",
            "p0-cli-override",
            "--script",
            str(script),
            "--output-dir",
            str(runs),
            "--resource-base-dir",
            str(tmp_path),
        ],
        cwd=tmp_path,
    )
    assert tampered.returncode == 0, tampered.stderr

    resource_path.write_text('{"rows": 3}', encoding="utf-8")
    mismatch = _run_cli(
        [
            "verify",
            "p0-cli-override",
            "--script",
            str(script),
            "--output-dir",
            str(runs),
            "--resource-base-dir",
            str(tmp_path),
        ],
        cwd=tmp_path,
    )
    assert mismatch.returncode != 0
    assert json.loads(mismatch.stderr)["error"]["type"] == "DigestMismatchError"
