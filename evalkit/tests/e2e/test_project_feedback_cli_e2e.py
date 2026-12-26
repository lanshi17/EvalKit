"""End-to-end tests for project layout, doctor, paths, migrate, lock, and validate."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import yaml

from evalkit.core.project_checks import is_gitignored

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
        timeout=120,
        check=False,
        env=merged_env,
    )


def _init_project(path: Path) -> Path:
    result = _run_cli(["init", str(path)], cwd=path.parent)
    assert result.returncode == 0, result.stderr
    return path


def test_init_gitignore_dry_run_adopt_and_migration(tmp_path: Path) -> None:
    project_dir = _init_project(tmp_path / "demo")
    gitignore = (project_dir / ".gitignore").read_text(encoding="utf-8")
    patterns = [
        line.strip()
        for line in gitignore.splitlines()
        if line.strip() and not line.strip().startswith("#")
    ]
    for probe in (
        "datasets/raw/secret.pdf",
        "datasets/processed/private.jsonl",
        "datasets/golden/gold.jsonl",
        "datasets/manifests/sha.json",
        "reports/result.json",
        "outputs/run.log",
    ):
        assert is_gitignored(probe, patterns), probe
    for kept in (
        "datasets/README.md",
        "datasets/raw/.gitkeep",
        "datasets/processed/samples.jsonl",
        "datasets/golden/.gitkeep",
        "datasets/manifests/.gitkeep",
        "reports/.gitkeep",
        "reports/templates/.gitkeep",
        "outputs/.gitkeep",
    ):
        assert not is_gitignored(kept, patterns), kept
    assert (project_dir / "datasets" / "README.md").is_file()

    dry_dir = tmp_path / "dry"
    dry = _run_cli(
        ["init", str(dry_dir), "--name", "dry-demo", "--dry-run"],
        cwd=tmp_path,
    )
    assert dry.returncode == 0, dry.stderr
    dry_payload = json.loads(dry.stdout)
    assert dry_payload["dry_run"] is True
    assert dry_payload["files"] == []
    assert "evalkit.yaml" in dry_payload["would_write"]
    assert not dry_dir.exists()

    adopt_dir = tmp_path / "adopt"
    (adopt_dir / "data").mkdir(parents=True)
    (adopt_dir / "gold").mkdir(parents=True)
    (adopt_dir / "data" / "legacy.jsonl").write_text("{}\n", encoding="utf-8")
    (adopt_dir / "gold" / "gold.json").write_text("{}\n", encoding="utf-8")
    adopted = _run_cli(
        ["init", str(adopt_dir), "--adopt-existing"],
        cwd=tmp_path,
    )
    assert adopted.returncode == 0, adopted.stderr
    adopted_payload = json.loads(adopted.stdout)
    assert "evalkit.yaml" in adopted_payload["files"]
    migration = {
        (item["source"], item["destination"])
        for item in adopted_payload["migration"]
    }
    assert ("data", "datasets/raw") in migration
    assert ("gold", "datasets/golden") in migration
    assert (adopt_dir / "datasets" / "README.md").is_file()

    (adopt_dir / "README.md").write_text("custom readme\n", encoding="utf-8")
    adopted_again = _run_cli(
        ["init", str(adopt_dir), "--adopt-existing"],
        cwd=tmp_path,
    )
    assert adopted_again.returncode == 0, adopted_again.stderr
    again_payload = json.loads(adopted_again.stdout)
    assert "README.md" in again_payload["skipped"]
    assert (adopt_dir / "README.md").read_text(encoding="utf-8") == "custom readme\n"


def test_project_validate_doctor_paths_and_strict_diagnostics(tmp_path: Path) -> None:
    project_dir = _init_project(tmp_path / "demo")
    output_file = tmp_path / "validate-out.json"
    validated = _run_cli(
        [
            "validate",
            "--project",
            str(project_dir / "evalkit.yaml"),
            "--output",
            str(output_file),
        ],
        cwd=tmp_path,
    )
    assert validated.returncode == 0, validated.stderr
    payload = json.loads(validated.stdout)
    assert payload["status"] == "ok"
    assert payload["summary"] == {"errors": 0, "warnings": 0}
    assert payload["components"]["dataset"]["artifact_id"] == "demo_dataset"
    assert payload["dataset_content_digest"].startswith("sha256:")
    assert payload["sample_count"] == 2
    assert any(
        item["key"] == "samples_file" and item["exists"]
        for item in payload["resolved_paths"]
    )
    assert json.loads(output_file.read_text(encoding="utf-8")) == payload

    doctor = _run_cli(["doctor"], cwd=project_dir)
    assert doctor.returncode == 0, doctor.stderr
    doctor_payload = json.loads(doctor.stdout)
    assert doctor_payload["command"] == "doctor"
    assert doctor_payload["status"] == "ok"

    paths_result = _run_cli(["paths"], cwd=project_dir)
    assert paths_result.returncode == 0, paths_result.stderr
    paths_payload = json.loads(paths_result.stdout)
    assert paths_payload["root"] == str(project_dir.resolve())
    assert paths_payload["datasets_root"] == str(
        project_dir.resolve() / "datasets"
    )
    assert paths_payload["reports_root"] == str(project_dir.resolve() / "reports")
    assert paths_payload["outputs_root"] == str(project_dir.resolve() / "outputs")
    assert "templates" in paths_payload["responsibilities"]["reports"]

    # Legacy/duplicate data and config path errors surface as structured diagnostics.
    (project_dir / "data" / "processed").mkdir(parents=True)
    (project_dir / "datasets" / "data" / "processed").mkdir(parents=True)
    (project_dir / "data" / "processed" / "old.jsonl").write_text("{}\n", encoding="utf-8")
    (project_dir / "datasets" / "data" / "processed" / "old.jsonl").write_text(
        "{}\n", encoding="utf-8"
    )
    (project_dir / "configs" / "data.yaml").write_text(
        "dataset: demo_dataset\nversion: '1.0.0'\n"
        "config:\n  samples_file: datasets/processed/missing.jsonl\n"
        "resources: []\n",
        encoding="utf-8",
    )
    broken = _run_cli(
        ["validate", "--project", str(project_dir / "evalkit.yaml")],
        cwd=tmp_path,
    )
    assert broken.returncode == 1
    broken_payload = json.loads(broken.stdout)
    assert broken_payload["status"] == "error"
    codes = {item["code"] for item in broken_payload["diagnostics"]}
    assert "legacy_data_directory" in codes
    assert "duplicate_data_directory" in codes
    assert "config_path_missing" in codes

    strict_dir = _init_project(tmp_path / "strict")
    (strict_dir / ".gitignore").unlink()
    non_strict = _run_cli(
        ["validate", "--project", str(strict_dir / "evalkit.yaml")],
        cwd=tmp_path,
    )
    assert non_strict.returncode == 0, non_strict.stderr
    non_strict_payload = json.loads(non_strict.stdout)
    assert non_strict_payload["status"] == "ok"
    assert non_strict_payload["summary"]["warnings"] >= 1
    strict = _run_cli(
        ["validate", "--project", str(strict_dir / "evalkit.yaml"), "--strict"],
        cwd=tmp_path,
    )
    assert strict.returncode == 1
    strict_payload = json.loads(strict.stdout)
    assert strict_payload["status"] == "error"
    assert any(
        item["code"] == "gitignore_missing"
        for item in strict_payload["diagnostics"]
    )


def test_migrate_dry_run_apply_and_conflicts(tmp_path: Path) -> None:
    project_dir = _init_project(tmp_path / "demo")
    (project_dir / "data" / "nested").mkdir(parents=True)
    (project_dir / "data" / "nested" / "a.jsonl").write_text("a", encoding="utf-8")
    (project_dir / "gold").mkdir()
    (project_dir / "gold" / "g.json").write_text("{}", encoding="utf-8")

    dry = _run_cli(
        ["migrate", "--project", str(project_dir / "evalkit.yaml")],
        cwd=tmp_path,
    )
    assert dry.returncode == 0, dry.stderr
    dry_payload = json.loads(dry.stdout)
    assert dry_payload["dry_run"] is True
    assert dry_payload["applied"] is False
    move_map = {
        (item["source"], item["destination"])
        for item in dry_payload["moves"]
    }
    assert ("data/nested/a.jsonl", "datasets/raw/nested/a.jsonl") in move_map
    assert ("gold/g.json", "datasets/golden/g.json") in move_map
    assert (project_dir / "data" / "nested" / "a.jsonl").is_file()

    applied = _run_cli(
        ["migrate", "--project", str(project_dir / "evalkit.yaml"), "--apply"],
        cwd=tmp_path,
    )
    assert applied.returncode == 0, applied.stderr
    applied_payload = json.loads(applied.stdout)
    assert applied_payload["applied"] is True
    assert (project_dir / "datasets" / "raw" / "nested" / "a.jsonl").is_file()
    assert (project_dir / "datasets" / "golden" / "g.json").is_file()
    assert not (project_dir / "data").exists()
    assert not (project_dir / "gold").exists()

    (project_dir / "data").mkdir()
    (project_dir / "data" / "a.jsonl").write_text("source", encoding="utf-8")
    (project_dir / "datasets" / "raw" / "a.jsonl").write_text(
        "existing", encoding="utf-8"
    )
    conflict = _run_cli(
        [
            "migrate",
            "--project",
            str(project_dir / "evalkit.yaml"),
            "--map",
            "data=datasets/raw",
            "--apply",
        ],
        cwd=tmp_path,
    )
    assert conflict.returncode == 1
    conflict_payload = json.loads(conflict.stdout)
    assert conflict_payload["status"] == "error"
    assert conflict_payload["conflicts"][0]["reason"] == "destination_exists"
    assert (project_dir / "data" / "a.jsonl").read_text(encoding="utf-8") == "source"


PROJECT_SCRIPT = """
from pathlib import Path

from evalkit.core import dataset, evaluator, metric, target


@dataset("proj_ds", version="1.0.0")
def load_data(config=None, project_root=None):
    path = Path(project_root) / "datasets/processed/samples.jsonl"
    lines = path.read_text(encoding="utf-8").splitlines()
    import json

    return [json.loads(line) for line in lines if line.strip()]


@dataset("renamed_ds", version="1.2.0", aliases=["legacy_ds"])
def load_renamed(config=None, project_root=None):
    return load_data(config=config, project_root=project_root)


@target("proj_target", version="1.0.0")
def build_target(config=None, project_root=None):
    class Adapter:
        def predict(self, sample):
            return {"answer": sample.input["q"]}

    return Adapter()


@metric("proj_metric", version="1.0.0")
def proj_metric(record):
    expected = (record.reference or {}).get("answer")
    return {"score": float(record.prediction.get("answer") == expected)}


@evaluator("proj_eval", version="1.0.0", metrics=[proj_metric])
def proj_eval(record):
    return [proj_metric(record)]
"""


def _make_project(tmp_path: Path, name: str = "demo-eval") -> Path:
    project_dir = _init_project(tmp_path / name)
    (project_dir / "src" / "demo_eval" / "script.py").write_text(
        PROJECT_SCRIPT,
        encoding="utf-8",
    )
    (project_dir / "evalkit.yaml").write_text(
        "schema_version: '1.0.0'\n"
        "name: demo-eval\n"
        "benchmark_id: demo-1\n"
        "mode: e2e\n"
        "plugin: demo_eval\n"
        "script: src/demo_eval/script.py\n"
        "test: target_predict\n"
        "test_version: '1.0.0'\n"
        "data: configs/data.yaml\n"
        "target: configs/target.yaml\n"
        "runtime: configs/runtime.yaml\n"
        "scoring: configs/scoring.yaml\n",
        encoding="utf-8",
    )
    (project_dir / "configs" / "data.yaml").write_text(
        "dataset: proj_ds\nversion: '1.0.0'\n"
        "config:\n  samples_file: datasets/processed/samples.jsonl\n"
        "resources: []\n",
        encoding="utf-8",
    )
    (project_dir / "configs" / "target.yaml").write_text(
        "target: proj_target\nversion: '1.0.0'\n"
        "config:\n  prefix: 'echo: '\n",
        encoding="utf-8",
    )
    (project_dir / "configs" / "scoring.yaml").write_text(
        "evaluator: proj_eval\n"
        "evaluator_version: '1.0.0'\n"
        "metrics: [proj_metric]\n"
        "aggregator: null\n"
        "aggregator_version: null\n"
        "judge_config:\n  model_revision: judge-r1\n",
        encoding="utf-8",
    )
    return project_dir


def _benchmark_template(benchmark_id: str = "demo-1") -> dict:
    return {
        "schema_version": "1.0.0",
        "benchmark_id": benchmark_id,
        "dataset": {"artifact_id": "proj_ds", "version": "1.0.0"},
        "test": {"artifact_id": "target_predict", "version": "1.0.0"},
        "target": {"artifact_id": "proj_target", "version": "1.0.0"},
        "evaluators": [{"artifact_id": "proj_eval", "version": "1.0.0"}],
        "metrics": [{"artifact_id": "proj_metric", "version": "1.0.0"}],
    }


def test_lock_content_batch_project_judge_config_and_drift(tmp_path: Path) -> None:
    project_dir = _make_project(tmp_path)
    benchmarks = project_dir / "benchmarks"
    benchmarks.mkdir()
    for name in ("b1.yaml", "b2.yaml"):
        (benchmarks / name).write_text(
            yaml.safe_dump(_benchmark_template(), sort_keys=False),
            encoding="utf-8",
        )

    locked = _run_cli(
        [
            "lock",
            "--project",
            str(project_dir / "evalkit.yaml"),
            "--benchmark",
            str(benchmarks),
            "--write",
            "--content",
        ],
        cwd=tmp_path,
    )
    assert locked.returncode == 0, locked.stderr
    lock_payload = json.loads(locked.stdout)
    assert len(lock_payload["benchmarks"]) == 2
    first = yaml.safe_load(
        (benchmarks / "b1.yaml").read_text(encoding="utf-8")
    )
    assert first["judge_config"] == {"model_revision": "judge-r1"}
    assert first["dataset_content_digest"].startswith("sha256:")

    checked = _run_cli(
        [
            "lock",
            "--project",
            str(project_dir / "evalkit.yaml"),
            "--benchmark",
            str(benchmarks),
            "--check",
        ],
        cwd=tmp_path,
    )
    assert checked.returncode == 0, checked.stderr
    assert json.loads(checked.stdout)["stale"] is False

    consistent = _run_cli(
        ["validate", "--project", str(project_dir / "evalkit.yaml")],
        cwd=tmp_path,
    )
    assert consistent.returncode == 0, consistent.stderr
    consistent_payload = json.loads(consistent.stdout)
    assert consistent_payload["status"] == "ok"
    assert len(consistent_payload["benchmarks_checked"]) == 2

    samples = project_dir / "datasets" / "processed" / "samples.jsonl"
    samples.write_text(
        samples.read_text(encoding="utf-8")
        + '{"sample_id": "sample-3", "input": {"question": "new"}, '
        '"reference": {"answer": "echo: new"}}\n',
        encoding="utf-8",
    )
    stale = _run_cli(
        [
            "lock",
            "--project",
            str(project_dir / "evalkit.yaml"),
            "--benchmark",
            str(benchmarks / "b1.yaml"),
            "--check",
        ],
        cwd=tmp_path,
    )
    assert stale.returncode == 1
    assert json.loads(stale.stdout)["stale"] is True

    validate_benchmark = _run_cli(
        [
            "validate",
            "--benchmark",
            str(benchmarks / "b1.yaml"),
            "--script",
            str(project_dir / "src" / "demo_eval" / "script.py"),
            "--resource-base-dir",
            str(project_dir),
        ],
        cwd=tmp_path,
    )
    assert validate_benchmark.returncode == 1
    assert (
        json.loads(validate_benchmark.stderr)["error"]["type"]
        == "DigestMismatchError"
    )

    drift = _run_cli(
        ["validate", "--project", str(project_dir / "evalkit.yaml")],
        cwd=tmp_path,
    )
    assert drift.returncode == 1
    drift_payload = json.loads(drift.stdout)
    drift_codes = {item["code"] for item in drift_payload["diagnostics"]}
    assert "dataset_content_digest_mismatch" in drift_codes

    (project_dir / "configs" / "scoring.yaml").write_text(
        "evaluator: proj_eval\n"
        "evaluator_version: '1.0.0'\n"
        "metrics: [proj_metric]\n"
        "judge_config:\n  model_revision: judge-r2\n",
        encoding="utf-8",
    )
    judge_drift = _run_cli(
        ["validate", "--project", str(project_dir / "evalkit.yaml")],
        cwd=tmp_path,
    )
    assert judge_drift.returncode == 1
    judge_codes = {
        item["code"]
        for item in json.loads(judge_drift.stdout)["diagnostics"]
    }
    assert "judge_config_mismatch" in judge_codes


def test_cli_alias_resolution_resource_set_and_validate_output(tmp_path: Path) -> None:
    project_dir = _make_project(tmp_path)
    script = project_dir / "src" / "demo_eval" / "script.py"
    gold_dir = project_dir / "datasets" / "golden" / "set"
    (gold_dir / "nested").mkdir(parents=True)
    (gold_dir / "a.jsonl").write_text("a", encoding="utf-8")
    (gold_dir / "nested" / "b.json").write_text("b", encoding="utf-8")
    template = _benchmark_template()
    template["dataset"] = {"artifact_id": "renamed_ds", "version": "1.2.0"}
    template["resources"] = [
        {
            "resource_id": "gold-set",
            "version": "1.0.0",
            "path": "datasets/golden/set",
        }
    ]
    template_path = project_dir / "benchmarks.yaml"
    template_path.write_text(yaml.safe_dump(template, sort_keys=False), encoding="utf-8")
    locked_path = project_dir / "locked.yaml"
    output_path = project_dir / "validate-result.json"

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
            str(project_dir),
        ],
        cwd=tmp_path,
    )
    assert locked.returncode == 0, locked.stderr
    locked_doc = yaml.safe_load(locked_path.read_text(encoding="utf-8"))
    assert locked_doc["dataset"]["artifact_id"] == "renamed_ds"
    assert locked_doc["resources"][0]["files"] == [
        {
            "path": "a.jsonl",
            "digest": locked_doc["resources"][0]["files"][0]["digest"],
        },
        {
            "path": "nested/b.json",
            "digest": locked_doc["resources"][0]["files"][1]["digest"],
        },
    ]

    validated = _run_cli(
        [
            "validate",
            "--benchmark",
            str(locked_path),
            "--script",
            str(script),
            "--resource-base-dir",
            str(project_dir),
            "--output",
            str(output_path),
        ],
        cwd=tmp_path,
    )
    assert validated.returncode == 0, validated.stderr
    validated_payload = json.loads(validated.stdout)
    assert validated_payload["status"] == "ok"
    assert len(validated_payload["resources"][0]["files"]) == 2
    assert json.loads(output_path.read_text(encoding="utf-8")) == validated_payload

    # An old artifact id resolves through the decorator alias.
    alias_template = dict(locked_doc)
    alias_template["dataset"] = {
        "artifact_id": "legacy_ds",
        "version": "1.2.0",
        "digest": locked_doc["dataset"]["digest"],
    }
    alias_path = project_dir / "alias.yaml"
    alias_path.write_text(
        yaml.safe_dump(alias_template, sort_keys=False),
        encoding="utf-8",
    )
    alias_validated = _run_cli(
        [
            "validate",
            "--benchmark",
            str(alias_path),
            "--script",
            str(script),
            "--resource-base-dir",
            str(project_dir),
        ],
        cwd=tmp_path,
        env={"PYTHONWARNINGS": "default"},
    )
    assert alias_validated.returncode == 0, alias_validated.stderr
    assert json.loads(alias_validated.stdout)["dataset"]["artifact_id"] == "legacy_ds"
    assert "deprecated alias" in alias_validated.stderr

    (gold_dir / "a.jsonl").write_text("tampered", encoding="utf-8")
    tampered = _run_cli(
        [
            "validate",
            "--benchmark",
            str(locked_path),
            "--script",
            str(script),
            "--resource-base-dir",
            str(project_dir),
        ],
        cwd=tmp_path,
    )
    assert tampered.returncode == 1
    assert (
        json.loads(tampered.stderr)["error"]["type"]
        == "DigestMismatchError"
    )
