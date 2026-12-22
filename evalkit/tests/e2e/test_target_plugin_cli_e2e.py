"""CLI end-to-end tests for entry-point target plugins and locked targets."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest
import yaml

from evalkit.core import ComponentRegistry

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


PLUGIN_SOURCE = """
import os

from evalkit.core import (
    ComponentRecord,
    ComponentRegistry,
    dataset,
    evaluator,
    metric,
    target as eval_target,
    test as eval_test,
)


def register_components(registry: ComponentRegistry) -> list[ComponentRecord]:
    @dataset("upc_plugin_ds", version="1.0.0", registry=registry)
    def load_data():
        return [
            {
                "sample_id": "s1",
                "input": {"question": "q"},
                "reference": {"answer": "a"},
            }
        ]

    @eval_test("upc_plugin_test", version="1.0.0", registry=registry)
    def run_test(sample, target):
        return {"answer": target.answer(sample)}

    @metric("upc_plugin_metric", version="1.0.0", registry=registry)
    def plugin_metric(record):
        predicted = str(record.prediction["answer"]).split(":", 1)[0]
        return {
            "score": 1.0 if predicted == "a" else 0.0,
            "details": {"answer": record.prediction["answer"]},
        }

    @evaluator(
        "upc_plugin_eval",
        version="1.0.0",
        metrics=[plugin_metric],
        registry=registry,
    )
    def plugin_eval(record):
        return [plugin_metric(record)]

    @eval_target("upc_plugin_target", version="1.0.0", registry=registry)
    def build_target(config=None):
        answer = (config or {}).get("answer", "wrong")
        from_service = os.environ.get("UPC_TARGET_SERVICE")

        class Adapter:
            def answer(self, sample):
                return f"{answer}:{from_service}"

        return Adapter()

    components = (
        load_data,
        run_test,
        plugin_metric,
        plugin_eval,
        build_target,
    )
    return [
        registry.resolve_ref(
            component.__evalkit_ref__,
            kind=component.__evalkit_kind__,
        )
        for component in components
    ]
"""


def _install_fake_plugin(root: Path) -> Path:
    package = root / "upc_plugin"
    package.mkdir(parents=True)
    (package / "__init__.py").write_text(PLUGIN_SOURCE, encoding="utf-8")
    dist_info = root / "upc_evalkit-1.0.0.dist-info"
    dist_info.mkdir()
    (dist_info / "METADATA").write_text(
        "Metadata-Version: 2.1\nName: upc-evalkit\nVersion: 1.0.0\n",
        encoding="utf-8",
    )
    (dist_info / "entry_points.txt").write_text(
        "[evalkit.components]\nupc = upc_plugin:register_components\n",
        encoding="utf-8",
    )
    return root


def _plugin_refs(plugin_root: Path) -> dict[str, Any]:
    if str(plugin_root) not in sys.path:
        sys.path.insert(0, str(plugin_root))
    module = __import__("upc_plugin")
    registry = ComponentRegistry()
    records = module.register_components(registry)
    return {
        record.kind: record.ref.model_dump(mode="json")
        for record in records
    }


def _ref_payload(ref: Any) -> dict[str, Any]:
    return ref.model_dump(mode="json") if hasattr(ref, "model_dump") else dict(ref)


def test_cli_entry_point_target_benchmark_and_verify_without_script(
    tmp_path: Path,
) -> None:
    plugin_root = _install_fake_plugin(tmp_path / "plugins")
    refs = _plugin_refs(plugin_root)
    benchmark = {
        "schema_version": "1.0.0",
        "benchmark_id": "upc-plugin-bench",
        "dataset": _ref_payload(refs["dataset"]),
        "test": _ref_payload(refs["test"]),
        "target": _ref_payload(refs["target"]),
        "evaluators": [_ref_payload(refs["evaluator"])],
        "metrics": [_ref_payload(refs["metric"])],
    }
    benchmark_path = tmp_path / "upc_v8.yaml"
    benchmark_path.write_text(
        yaml.safe_dump(benchmark, sort_keys=False),
        encoding="utf-8",
    )
    runs = tmp_path / "runs"
    env = {
        "PYTHONPATH": os.pathsep.join(
            part for part in (str(plugin_root), os.environ.get("PYTHONPATH")) if part
        ),
        "UPC_TARGET_SERVICE": "live",
    }

    result = _run_cli(
        [
            "run",
            "--benchmark",
            str(benchmark_path),
            "--plugin",
            "upc",
            "--config",
            json.dumps({"answer": "a"}),
            "--strict-lock",
            "--output-dir",
            str(runs),
            "--run-id",
            "upc-bench",
        ],
        cwd=tmp_path,
        env=env,
    )
    assert result.returncode == 0, result.stderr
    payload = json.loads(result.stdout)
    assert payload["status"] == "ok"
    assert payload["manifest"]["target"] == _ref_dict(refs["target"])
    assert payload["manifest"]["target_fingerprint"] == refs["target"]["digest"]
    assert payload["metric_summary"]["upc_plugin_metric"]["value"] == pytest.approx(1.0)
    assert (
        payload["metric_results"][0]["details"]["answer"]
        == "a:live"
    )

    verify = _run_cli(
        [
            "verify",
            "upc-bench",
            "--output-dir",
            str(runs),
        ],
        cwd=tmp_path,
        env=env,
    )
    assert verify.returncode == 0, verify.stderr
    verified = json.loads(verify.stdout)
    assert verified["status"] == "ok"
    assert verified["manifest"]["target"]["artifact_id"] == "upc_plugin_target"

    conflict = _run_cli(
        [
            "run",
            "--benchmark",
            str(benchmark_path),
            "--plugin",
            "upc",
            "--target",
            "upc_plugin_target",
            "--output-dir",
            str(runs),
            "--run-id",
            "upc-bench-conflict",
        ],
        cwd=tmp_path,
        env=env,
    )
    assert conflict.returncode != 0
    assert "cannot override" in json.loads(conflict.stderr)["error"]["message"]

    without_plugin_env = dict(env)
    without_plugin_env["PYTHONPATH"] = os.environ.get("PYTHONPATH", "")
    unresolved = _run_cli(
        [
            "verify",
            "upc-bench",
            "--output-dir",
            str(runs),
        ],
        cwd=tmp_path,
        env=without_plugin_env,
    )
    assert unresolved.returncode != 0
    assert json.loads(unresolved.stderr)["error"]["type"] == "ArtifactNotFoundError"


def test_cli_plugin_run_selects_unique_target_component(
    tmp_path: Path,
) -> None:
    plugin_root = _install_fake_plugin(tmp_path / "plugins")
    refs = _plugin_refs(plugin_root)
    runs = tmp_path / "runs"
    env = {
        "PYTHONPATH": os.pathsep.join(
            part for part in (str(plugin_root), os.environ.get("PYTHONPATH")) if part
        ),
    }
    result = _run_cli(
        [
            "run",
            "--plugin",
            "upc",
            "--config",
            json.dumps({"answer": "a"}),
            "--strict-lock",
            "--output-dir",
            str(runs),
            "--run-id",
            "upc-plugin-run",
        ],
        cwd=tmp_path,
        env=env,
    )
    assert result.returncode == 0, result.stderr
    payload = json.loads(result.stdout)
    assert payload["manifest"]["target"] == _ref_dict(refs["target"])
    assert payload["manifest"]["dataset"]["artifact_id"] == "upc_plugin_ds"
    assert payload["metric_summary"]["upc_plugin_metric"]["value"] == pytest.approx(
        1.0
    )


def test_cli_script_target_component_works_with_benchmark(
    tmp_path: Path,
) -> None:
    script = tmp_path / "target_script.py"
    script.write_text(
        """
from evalkit.core import dataset, evaluator, metric, target, test


@dataset("script_target_ds", version="1.0.0")
def load_data():
    return [{"sample_id": "s1", "input": {}, "reference": {"answer": "a"}}]


@test("script_target_test", version="1.0.0")
def run_test(sample, target):
    return {"answer": target.answer(sample)}


@metric("script_target_metric", version="1.0.0")
def script_metric(record):
    return {"score": 1.0 if record.prediction["answer"] == "a" else 0.0}


@evaluator(
    "script_target_eval",
    version="1.0.0",
    metrics=[script_metric],
)
def script_eval(record):
    return [script_metric(record)]


@target("script_target_adapter", version="1.0.0")
def build_adapter(config=None):
    class Adapter:
        def answer(self, sample):
            return (config or {}).get("answer", "wrong")

    return Adapter()
""",
        encoding="utf-8",
    )
    namespace: dict[str, Any] = {}
    exec(compile(script.read_text(encoding="utf-8"), str(script), "exec"), namespace)
    benchmark = {
        "schema_version": "1.0.0",
        "benchmark_id": "script-target-bench",
        "dataset": _ref_payload(namespace["load_data"].__evalkit_ref__),
        "test": _ref_payload(namespace["run_test"].__evalkit_ref__),
        "target": _ref_payload(namespace["build_adapter"].__evalkit_ref__),
        "evaluators": [_ref_payload(namespace["script_eval"].__evalkit_ref__)],
        "metrics": [_ref_payload(namespace["script_metric"].__evalkit_ref__)],
    }
    benchmark_path = tmp_path / "bench.yaml"
    benchmark_path.write_text(
        yaml.safe_dump(benchmark, sort_keys=False),
        encoding="utf-8",
    )
    runs = tmp_path / "runs"
    result = _run_cli(
        [
            "run",
            "--benchmark",
            str(benchmark_path),
            "--script",
            str(script),
            "--config",
            json.dumps({"answer": "a"}),
            "--strict-lock",
            "--output-dir",
            str(runs),
            "--run-id",
            "script-target-bench",
        ],
        cwd=tmp_path,
    )
    assert result.returncode == 0, result.stderr
    payload = json.loads(result.stdout)
    assert payload["manifest"]["target"]["artifact_id"] == "script_target_adapter"
    assert payload["metric_summary"]["script_target_metric"]["value"] == pytest.approx(
        1.0
    )


def _ref_dict(ref: dict[str, Any]) -> dict[str, Any]:
    return {
        "artifact_id": ref["artifact_id"],
        "version": ref["version"],
        "digest": ref["digest"],
        "schema_version": ref.get("schema_version", "1.0.0"),
    }


def test_cli_timeout_s_and_verify_strict_lock_flag(tmp_path: Path) -> None:
    script = tmp_path / "timeout_script.py"
    script.write_text(
        """
import time
from evalkit.core import dataset, evaluator, metric, test


@dataset("timeout_ds", version="1.0.0")
def load_data():
    return [{"sample_id": "s1", "input": {}, "reference": {"answer": "a"}}]


@test("timeout_test", version="1.0.0")
def run_test(sample, target):
    time.sleep(0.2)
    return {"answer": "a"}


@metric("timeout_metric", version="1.0.0")
def timeout_metric(record):
    return {"score": 1.0}


@evaluator("timeout_eval", version="1.0.0", metrics=[timeout_metric])
def timeout_eval(record):
    return [timeout_metric(record)]


target = "dummy"
""",
        encoding="utf-8",
    )
    runs = tmp_path / "runs"
    result = _run_cli(
        [
            "run",
            "--script",
            str(script),
            "--timeout-s",
            "0.05",
            "--output-dir",
            str(runs),
            "--run-id",
            "timeout-run",
        ],
        cwd=tmp_path,
    )
    assert result.returncode == 0, result.stderr
    payload = json.loads(result.stdout)
    assert payload["status"] == "ok"
    from evalkit.core import ExperimentLedger

    execution = ExperimentLedger(runs).load_executions("timeout-run")[0]
    assert execution.status == "timeout"
    verify = _run_cli(
        [
            "verify",
            "timeout-run",
            "--script",
            str(script),
            "--strict-lock",
            "--output-dir",
            str(runs),
        ],
        cwd=tmp_path,
    )
    assert verify.returncode == 0, verify.stderr
