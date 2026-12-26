"""End-to-end tests for ``evalkit init`` and ``evalkit run --project``."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

CLI = Path(sys.executable).with_name("evalkit")

EXPECTED_FILES = {
    ".gitignore",
    "README.md",
    "configs/data.yaml",
    "configs/runtime.yaml",
    "configs/scoring.yaml",
    "configs/target.yaml",
    "datasets/README.md",
    "datasets/golden/.gitkeep",
    "datasets/manifests/.gitkeep",
    "datasets/processed/samples.jsonl",
    "datasets/raw/.gitkeep",
    "docs/index.md",
    "evalkit.yaml",
    "outputs/.gitkeep",
    "pyproject.toml",
    "reports/.gitkeep",
    "reports/templates/.gitkeep",
    "scripts/README.md",
    "src/demo_eval/__init__.py",
    "src/demo_eval/example.py",
    "tests/test_project.py",
}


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
        timeout=90,
        check=False,
        env=os.environ.copy(),
    )


def test_init_creates_decoupled_project_and_runs(tmp_path: Path) -> None:
    project_dir = tmp_path / "demo"
    initialized = _run_cli(
        ["init", str(project_dir), "--name", "demo-eval"],
        cwd=tmp_path,
    )

    assert initialized.returncode == 0, initialized.stderr
    init_payload = json.loads(initialized.stdout)
    assert init_payload["status"] == "ok"
    assert init_payload["command"] == "init"
    assert init_payload["name"] == "demo-eval"
    assert set(init_payload["files"]) == EXPECTED_FILES
    for relative in EXPECTED_FILES:
        assert (project_dir / relative).is_file(), relative

    pyproject = (project_dir / "pyproject.toml").read_text(encoding="utf-8")
    assert 'name = "demo-eval"' in pyproject
    assert 'dependencies = ["evalkit-core>=1.2.1,<2"]' in pyproject
    assert 'demo_eval = "demo_eval:register_components"' in pyproject
    assert 'package-dir = {"" = "src"}' in pyproject
    assert 'pythonpath = ["src"]' in pyproject

    scaffolded_tests = subprocess.run(
        [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider"],
        cwd=str(project_dir),
        capture_output=True,
        text=True,
        timeout=90,
        check=False,
        env=os.environ.copy(),
    )
    assert scaffolded_tests.returncode == 0, (
        scaffolded_tests.stdout + scaffolded_tests.stderr
    )

    executed = _run_cli(
        [
            "run",
            "--project",
            str(project_dir / "evalkit.yaml"),
            "--summary-only",
        ],
        cwd=tmp_path,
    )

    assert executed.returncode == 0, executed.stderr
    run_payload = json.loads(executed.stdout)
    assert run_payload["status"] == "ok"
    assert run_payload["summary"]["ok_count"] == 2
    assert run_payload["summary"]["mean"] == 1.0
    manifest = run_payload["manifest"]
    assert manifest["benchmark_id"] == "example"
    assert manifest["seed"] == 42
    assert manifest["target"]["artifact_id"] == "demo_eval_target"
    assert manifest["dataset_config"] == {
        "samples_file": "datasets/processed/samples.jsonl"
    }
    assert manifest["target_config"] == {"prefix": "echo: "}
    assert (project_dir / ".evalkit" / "runs").is_dir()


def test_init_refuses_overwrite_without_force(tmp_path: Path) -> None:
    project_dir = tmp_path / "guarded"
    first = _run_cli(["init", str(project_dir)], cwd=tmp_path)
    assert first.returncode == 0, first.stderr

    second = _run_cli(["init", str(project_dir)], cwd=tmp_path)

    assert second.returncode != 0
    error_payload = json.loads(second.stderr)
    assert error_payload["status"] == "error"
    assert error_payload["error"]["type"] == "CliError"
    assert "evalkit.yaml" in error_payload["error"]["message"]

    forced = _run_cli(["init", str(project_dir), "--force"], cwd=tmp_path)
    assert forced.returncode == 0, forced.stderr

    blocked_dir = tmp_path / "blocked"
    (blocked_dir / "evalkit.yaml").mkdir(parents=True)
    blocked = _run_cli(
        ["init", str(blocked_dir), "--force"],
        cwd=tmp_path,
    )
    assert blocked.returncode != 0
    blocked_payload = json.loads(blocked.stderr)
    assert blocked_payload["error"]["type"] == "CliError"
    assert "evalkit.yaml" in blocked_payload["error"]["message"]


def test_run_project_cli_overrides_runtime(tmp_path: Path) -> None:
    project_dir = tmp_path / "override"
    initialized = _run_cli(["init", str(project_dir)], cwd=tmp_path)
    assert initialized.returncode == 0, initialized.stderr
    runs_dir = tmp_path / "runs"

    executed = _run_cli(
        [
            "run",
            "--project",
            str(project_dir / "evalkit.yaml"),
            "--summary-only",
            "--seeds",
            "1",
            "2",
            "--runtime",
            "mp",
            "--concurrency",
            "2",
            "--output-dir",
            str(runs_dir),
        ],
        cwd=tmp_path,
    )

    assert executed.returncode == 0, executed.stderr
    payload = json.loads(executed.stdout)
    assert len(payload["run_ids"]) == 2
    assert payload["manifest"]["runtime_name"] == "mp"
    assert Path(payload["report_path"]).parent.parent == runs_dir
    for run_id in payload["run_ids"]:
        assert (runs_dir / run_id / "manifest.json").is_file()


def test_run_project_rejects_benchmark_combination(tmp_path: Path) -> None:
    project_dir = tmp_path / "conflict"
    initialized = _run_cli(["init", str(project_dir)], cwd=tmp_path)
    assert initialized.returncode == 0, initialized.stderr

    executed = _run_cli(
        [
            "run",
            "--project",
            str(project_dir / "evalkit.yaml"),
            "--benchmark",
            str(project_dir / "evalkit.yaml"),
        ],
        cwd=tmp_path,
    )

    assert executed.returncode != 0
    payload = json.loads(executed.stderr)
    assert payload["error"]["type"] == "CliError"
    assert "--project" in payload["error"]["message"]
