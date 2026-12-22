"""CLI end-to-end tests for lock, validate, and components commands."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import yaml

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


@dataset("gov_ds", version="1.0.0")
def load_data(config=None):
    samples = (config or {}).get("samples")
    if samples:
        return samples
    return [{"sample_id": "default-sample", "input": {"q": "default"}}]


@target("gov_target", version="1.0.0")
def build_target(config=None):
    class Adapter:
        def predict(self, sample):
            return {"answer": sample.input["q"]}

    return Adapter()


@metric("gov_metric", version="1.0.0")
def gov_metric(record):
    return {"score": 1.0}


@evaluator("gov_eval", version="1.0.0", metrics=[gov_metric])
def gov_eval(record):
    return [gov_metric(record)]
"""


def test_cli_lock_validate_components_and_check(tmp_path: Path) -> None:
    script = tmp_path / "gov_script.py"
    script.write_text(SCRIPT_SOURCE, encoding="utf-8")
    resource_path = tmp_path / "data" / "gold.json"
    resource_path.parent.mkdir()
    resource_path.write_text('{"rows": 1}', encoding="utf-8")
    template = {
        "schema_version": "1.0.0",
        "benchmark_id": "gov-bench",
        "dataset": {"artifact_id": "gov_ds", "version": "1.0.0"},
        "test": {"artifact_id": "target_predict", "version": "1.0.0"},
        "target": {"artifact_id": "gov_target", "version": "1.0.0"},
        "evaluators": [{"artifact_id": "gov_eval", "version": "1.0.0"}],
        "metrics": [{"artifact_id": "gov_metric", "version": "1.0.0"}],
        "resources": [
            {
                "resource_id": "gold",
                "version": "2026.1",
                "path": "data/gold.json",
            }
        ],
        "seeds": [42],
    }
    template_path = tmp_path / "template.yaml"
    template_path.write_text(
        yaml.safe_dump(template, sort_keys=False),
        encoding="utf-8",
    )
    locked_path = tmp_path / "locked.yaml"

    locked = _run_cli(
        [
            "lock",
            "--benchmark",
            str(template_path),
            "--output",
            str(locked_path),
            "--script",
            str(script),
            "--resource-base-dir",
            str(tmp_path),
        ],
        cwd=tmp_path,
    )
    assert locked.returncode == 0, locked.stderr
    locked_payload = json.loads(locked.stdout)
    assert locked_payload["status"] == "ok"
    assert locked_payload["written"] is True
    locked_doc = yaml.safe_load(locked_path.read_text(encoding="utf-8"))
    assert locked_doc["dataset"]["digest"].startswith("sha256:")
    assert locked_doc["test"]["digest"].startswith("sha256:")
    assert locked_doc["target"]["digest"].startswith("sha256:")
    assert locked_doc["evaluators"][0]["digest"].startswith("sha256:")
    assert locked_doc["metrics"][0]["digest"].startswith("sha256:")
    assert locked_doc["resources"][0]["digest"].startswith("sha256:")

    checked = _run_cli(
        [
            "lock",
            "--benchmark",
            str(locked_path),
            "--check",
            "--script",
            str(script),
            "--resource-base-dir",
            str(tmp_path),
        ],
        cwd=tmp_path,
    )
    assert checked.returncode == 0, checked.stderr
    assert json.loads(checked.stdout)["stale"] is False

    dry_lock = _run_cli(
        [
            "lock",
            "--benchmark",
            str(locked_path),
            "--script",
            str(script),
            "--resource-base-dir",
            str(tmp_path),
        ],
        cwd=tmp_path,
    )
    assert dry_lock.returncode == 0, dry_lock.stderr
    dry_payload = json.loads(dry_lock.stdout)
    assert dry_payload["written"] is False
    assert dry_payload["locked"]["benchmark_id"] == "gov-bench"

    validate = _run_cli(
        [
            "validate",
            "--benchmark",
            str(locked_path),
            "--script",
            str(script),
            "--resource-base-dir",
            str(tmp_path),
            "--config",
            json.dumps({"samples": [{"sample_id": "s1", "input": {"q": "x"}}]}),
        ],
        cwd=tmp_path,
    )
    assert validate.returncode == 0, validate.stderr
    validated = json.loads(validate.stdout)
    assert validated["status"] == "ok"
    assert validated["benchmark_id"] == "gov-bench"
    assert validated["sample_count"] == 1
    assert validated["dataset_content_digest"].startswith("sha256:")
    assert validated["resources"][0]["resource_id"] == "gold"
    assert validated["target_digest"].startswith("sha256:")

    validate_default = _run_cli(
        [
            "validate",
            "--benchmark",
            str(locked_path),
            "--script",
            str(script),
            "--resource-base-dir",
            str(tmp_path),
        ],
        cwd=tmp_path,
    )
    assert validate_default.returncode == 0, validate_default.stderr
    default_payload = json.loads(validate_default.stdout)
    assert default_payload["sample_count"] == 1
    assert default_payload["dataset_content_digest"] != validated[
        "dataset_content_digest"
    ]

    locked_path.write_text(locked_path.read_text(encoding="utf-8") + "\n# stale\n", encoding="utf-8")
    stale = _run_cli(
        [
            "lock",
            "--benchmark",
            str(locked_path),
            "--check",
            "--script",
            str(script),
            "--resource-base-dir",
            str(tmp_path),
        ],
        cwd=tmp_path,
    )
    assert stale.returncode != 0
    assert json.loads(stale.stdout)["stale"] is True
    assert json.loads(stale.stderr)["error"]["type"] == "StaleBenchmarkLock"

    components = _run_cli(
        ["components", "list", "--script", str(script)],
        cwd=tmp_path,
    )
    assert components.returncode == 0, components.stderr
    listed = json.loads(components.stdout)
    assert listed["status"] == "ok"
    ids = {item["artifact_id"] for item in listed["components"]}
    assert {"gov_ds", "gov_target", "gov_metric", "gov_eval", "target_predict"} <= ids

    describe = _run_cli(
        ["components", "describe", "gov_metric", "--script", str(script)],
        cwd=tmp_path,
    )
    assert describe.returncode == 0, describe.stderr
    described = json.loads(describe.stdout)
    assert described["component"]["artifact_id"] == "gov_metric"
    assert described["component"]["kind"] == "metric"
    assert described["component"]["metadata"]["spec"]["aggregation"] == "mean"

    filtered = _run_cli(
        ["components", "list", "--script", str(script), "--kind", "test"],
        cwd=tmp_path,
    )
    assert filtered.returncode == 0, filtered.stderr
    filtered_ids = {item["artifact_id"] for item in json.loads(filtered.stdout)["components"]}
    assert "target_predict" in filtered_ids
    assert "gov_metric" not in filtered_ids

    missing = _run_cli(
        ["components", "describe", "missing_component", "--script", str(script)],
        cwd=tmp_path,
    )
    assert missing.returncode != 0
    assert json.loads(missing.stderr)["error"]["type"] == "CliError"

    # lock validation errors fail closed
    bad_template = dict(template)
    bad_template["dataset"] = {"artifact_id": "missing_ds", "version": "1.0.0"}
    bad_path = tmp_path / "bad.yaml"
    bad_path.write_text(yaml.safe_dump(bad_template, sort_keys=False), encoding="utf-8")
    bad = _run_cli(
        [
            "lock",
            "--benchmark",
            str(bad_path),
            "--script",
            str(script),
            "--resource-base-dir",
            str(tmp_path),
        ],
        cwd=tmp_path,
    )
    assert bad.returncode != 0
    assert json.loads(bad.stderr)["error"]["type"] == "CliError"
