"""End-to-end tests for the 1.3 CLI feedback features."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

from evalkit import ExperimentLedger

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
    merged = os.environ.copy()
    if env:
        merged.update(env)
    return subprocess.run(
        [*_cli_command(), *args],
        cwd=str(cwd),
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
        env=merged,
    )


NOISY_SCRIPT = """
from evalkit.core import dataset, evaluator, metric, target, test

print("script import diagnostic")


@dataset("noisy_ds", version="1.0.0")
def load_data():
    print("bridge: low_containment_rows=1")
    return [
        {"sample_id": "s1", "input": {"q": "a"}, "reference": {"answer": "a"}},
        {"sample_id": "s2", "input": {"q": "b"}, "reference": {"answer": "b"}},
    ]


@target("noisy_target", version="1.0.0")
def build_target(config=None):
    print("target build diagnostic")

    class Adapter:
        def predict(self, sample):
            print("target predict diagnostic")
            return {"answer": sample.input["q"]}

    return Adapter()


@test("noisy_test", version="1.0.0")
def run_test(sample, target):
    print("test diagnostic")
    return target.predict(sample)


@metric("noisy_metric", version="1.0.0")
def noisy_metric(record):
    expected = (record.reference or {}).get("answer")
    return {"score": 1.0 if record.prediction.get("answer") == expected else 0.0}


@evaluator("noisy_eval", version="1.0.0", metrics=[noisy_metric])
def noisy_eval(record):
    return [noisy_metric(record)]
"""


def test_cli_stdout_json_is_isolated_and_output_file_supports_json(tmp_path: Path) -> None:
    script = tmp_path / "noisy_script.py"
    script.write_text(NOISY_SCRIPT, encoding="utf-8")
    runs = tmp_path / "runs"
    output_file = tmp_path / "out" / "run.json"
    result = _run_cli(
        [
            "run",
            "--script",
            str(script),
            "--dataset",
            "noisy_ds",
            "--test",
            "noisy_test",
            "--target",
            "noisy_target",
            "--evaluator",
            "noisy_eval",
            "--summary-only",
            "--run-id",
            "noisy-run",
            "--output-dir",
            str(runs),
            "--output",
            str(output_file),
        ],
        cwd=tmp_path,
    )
    assert result.returncode == 0, result.stderr
    payload = json.loads(result.stdout)
    assert payload["status"] == "ok"
    assert payload["run_id"] == "noisy-run"
    assert "bridge: low_containment_rows=1" not in result.stdout
    assert "bridge: low_containment_rows=1" in result.stderr
    assert "target predict diagnostic" in result.stderr
    written = json.loads(output_file.read_text(encoding="utf-8"))
    assert written["run_id"] == "noisy-run"
    assert written["status"] == "ok"


def test_cli_project_context_for_verify_compare_and_re_eval(tmp_path: Path) -> None:
    project_dir = tmp_path / "demo"
    initialized = _run_cli(
        ["init", str(project_dir), "--name", "demo-eval"],
        cwd=tmp_path,
    )
    assert initialized.returncode == 0, initialized.stderr
    project_file = str(project_dir / "evalkit.yaml")
    first = _run_cli(
        ["run", "--project", project_file, "--run-id", "demo-run1"],
        cwd=tmp_path,
    )
    assert first.returncode == 0, first.stderr
    config_override = json.dumps(
        {
            "samples_file": "datasets/processed/samples.jsonl",
            "prefix": "other: ",
        }
    )
    second = _run_cli(
        [
            "run",
            "--project",
            project_file,
            "--config",
            config_override,
            "--run-id",
            "demo-run2",
        ],
        cwd=tmp_path,
    )
    assert second.returncode == 0, second.stderr

    verified = _run_cli(
        ["verify", "demo-run1", "--project", project_file],
        cwd=tmp_path,
    )
    assert verified.returncode == 0, verified.stderr
    assert json.loads(verified.stdout)["status"] == "ok"

    compare_output = tmp_path / "compare.json"
    compared = _run_cli(
        [
            "compare",
            "demo-run1",
            "demo-run2",
            "--project",
            project_file,
            "--family",
            "primary",
            "--correction",
            "holm",
            "--bootstrap-resamples",
            "20",
            "--output",
            str(compare_output),
        ],
        cwd=tmp_path,
    )
    assert compared.returncode == 0, compared.stderr
    compare_payload = json.loads(compared.stdout)
    assert compare_payload["family"]["family_id"] == "primary"
    assert compare_payload["family"]["correction"] == "holm"
    tests = compare_payload["family"]["tests"]
    assert len(tests) == 1
    assert tests[0]["p_value"] is not None
    assert tests[0]["p_adjusted"] is not None
    assert json.loads(compare_output.read_text(encoding="utf-8"))["family"]["size"] == 1

    reevaluated = _run_cli(
        [
            "re-eval",
            "demo-run1",
            "--project",
            project_file,
            "--new-run-id",
            "demo-reeval",
        ],
        cwd=tmp_path,
    )
    assert reevaluated.returncode == 0, reevaluated.stderr
    reeval_payload = json.loads(reevaluated.stdout)
    assert reeval_payload["run_id"] == "demo-reeval"
    assert reeval_payload["status"] == "ok"
    assert (project_dir / ".evalkit" / "runs" / "demo-reeval" / "manifest.json").is_file()


RETRY_SCRIPT = """
import os
from pathlib import Path

from evalkit.core import dataset, evaluator, metric, test


@dataset("retry_ds", version="1.0.0")
def load_data():
    return [{"sample_id": "s1", "input": {"x": 1}, "reference": {"answer": "ok"}}]


@test("retry_test", version="1.0.0")
def run_test(sample, target):
    flag = Path(os.environ.get("RETRY_FLAG", ""))
    if not flag.is_file():
        raise RuntimeError("target is not ready")
    return {"answer": "ok"}


@metric("retry_metric", version="1.0.0")
def retry_metric(record):
    return {"score": 1.0 if record.prediction.get("answer") == "ok" else 0.0}


@evaluator("retry_eval", version="1.0.0", metrics=[retry_metric])
def retry_eval(record):
    return [retry_metric(record)]
"""


def test_cli_rerun_failed_and_prune(tmp_path: Path) -> None:
    script = tmp_path / "retry_script.py"
    script.write_text(RETRY_SCRIPT, encoding="utf-8")
    runs = tmp_path / "runs"
    flag = tmp_path / "ready.flag"
    env = {"RETRY_FLAG": str(flag)}
    common = [
        "run",
        "--script",
        str(script),
        "--dataset",
        "retry_ds",
        "--test",
        "retry_test",
        "--evaluator",
        "retry_eval",
        "--run-id",
        "retry-run",
        "--output-dir",
        str(runs),
    ]
    failed = _run_cli([*common], cwd=tmp_path, env=env)
    assert failed.returncode == 0, failed.stderr
    ledger = ExperimentLedger(runs)
    assert ledger.run_health("retry-run")["state"] == "failed"

    flag.write_text("ok\n", encoding="utf-8")
    retried = _run_cli([*common, "--rerun-failed"], cwd=tmp_path, env=env)
    assert retried.returncode == 0, retried.stderr
    assert ledger.run_health("retry-run")["state"] == "complete"

    rejected = _run_cli([*common, "--rerun-failed"], cwd=tmp_path, env=env)
    assert rejected.returncode != 0
    assert "only replaces failed runs" in rejected.stderr

    healthy_prune = _run_cli(
        ["prune", "retry-run", "--failed-only", "--output-dir", str(runs)],
        cwd=tmp_path,
    )
    assert healthy_prune.returncode != 0
    assert "refusing to prune a healthy run" in healthy_prune.stderr
    pruned = _run_cli(
        ["prune", "retry-run", "--output-dir", str(runs)],
        cwd=tmp_path,
    )
    assert pruned.returncode == 0, pruned.stderr
    payload = json.loads(pruned.stdout)
    assert payload["pruned"][0]["run_id"] == "retry-run"
    assert payload["pruned"][0]["removed"] is True
    assert not (runs / "retry-run").exists()


PLAN_SCRIPT = """
from pathlib import Path

from evalkit.core import dataset, evaluator, metric, target, test


@dataset("plan_ds", version="1.0.0")
def load_data(config=None):
    offset = (config or {}).get("offset", 0)
    return [
        {
            "sample_id": f"s{i}",
            "input": {"x": i + offset},
            "reference": {"answer": str(i + offset)},
        }
        for i in range(1, 5)
    ]


@target("plan_target", version="1.0.0")
def build_target(config=None):
    cfg = config or {}
    bias = cfg.get("bias", 0)
    marker = cfg.get("build_marker")
    if marker:
        with Path(marker).open("a", encoding="utf-8") as handle:
            handle.write("build\\n")

    class Adapter:
        def predict(self, sample):
            return {"answer": str(sample.input["x"] + bias)}

    return Adapter()


@test("plan_test", version="1.0.0")
def run_test(sample, target):
    return target.predict(sample)


@metric("plan_metric_m1", version="1.0.0")
def metric_m1(record):
    expected = int(record.reference["answer"])
    actual = int(record.prediction["answer"])
    return {"score": 1.0 if actual == expected else 0.0}


@metric("plan_metric_m2", version="1.0.0")
def metric_m2(record):
    expected = int(record.reference["answer"])
    actual = int(record.prediction["answer"])
    return {"score": max(0.0, 1.0 - abs(actual - expected))}


@evaluator("plan_eval_m1", version="1.0.0", metrics=[metric_m1])
def eval_m1(record):
    return [metric_m1(record)]


@evaluator("plan_eval_m2", version="1.0.0", metrics=[metric_m2])
def eval_m2(record):
    return [metric_m2(record)]
"""


def _write_plan_project(root: Path, marker: Path) -> Path:
    root.mkdir(parents=True, exist_ok=True)
    (root / "script.py").write_text(PLAN_SCRIPT, encoding="utf-8")
    (root / "evalkit.yaml").write_text(
        yaml.safe_dump(
            {
                "schema_version": "1.0.0",
                "name": "plan-demo",
                "benchmark_id": "plan-demo",
                "mode": "e2e",
                "plugin": None,
                "script": "script.py",
                "test": "plan_test",
                "test_version": "1.0.0",
                "data": "data.yaml",
                "target": "target.yaml",
                "runtime": "runtime.yaml",
                "scoring": "scoring.yaml",
            },
            sort_keys=False,
        ),
        encoding="utf-8",
    )
    (root / "data.yaml").write_text(
        yaml.safe_dump(
            {
                "dataset": "plan_ds",
                "version": "1.0.0",
                "config": {"offset": 0},
                "resources": [],
            },
            sort_keys=False,
        ),
        encoding="utf-8",
    )
    (root / "target.yaml").write_text(
        yaml.safe_dump(
            {
                "target": "plan_target",
                "version": "1.0.0",
                "config": {"bias": 0, "build_marker": str(marker)},
                "fingerprint": None,
            },
            sort_keys=False,
        ),
        encoding="utf-8",
    )
    (root / "runtime.yaml").write_text(
        yaml.safe_dump(
            {
                "runtime": "local",
                "concurrency": 1,
                "timeout_s": None,
                "max_retries": None,
                "retry_backoff_s": None,
                "seeds": [42],
                "output_dir": "runs",
            },
            sort_keys=False,
        ),
        encoding="utf-8",
    )
    (root / "scoring.yaml").write_text(
        yaml.safe_dump(
            {
                "evaluator": "plan_eval_m1",
                "evaluator_version": "1.0.0",
                "metrics": ["plan_metric_m1"],
                "aggregator": None,
                "aggregator_version": None,
                "judge_config": None,
            },
            sort_keys=False,
        ),
        encoding="utf-8",
    )
    return root / "evalkit.yaml"


def test_cli_plan_orchestrates_stages_gates_matrix_and_target_reuse(tmp_path: Path) -> None:
    marker = tmp_path / "builds.log"
    project_root = _write_plan_project(tmp_path / "project", marker)
    plan = {
        "schema_version": "1.0.0",
        "plan_id": "demo-plan",
        "project": "project/evalkit.yaml",
        "output_dir": "project/runs",
        "family_id": "primary",
        "stages": [
            {"id": "dev", "claim_scope": "exploratory", "tags": ["dev"]},
            {"id": "reuse_stage", "claim_scope": "exploratory", "depends_on": ["dev"]},
            {
                "id": "confirm",
                "claim_scope": "confirmatory",
                "depends_on": ["dev"],
                "gates": [
                    {
                        "id": "primary_gate",
                        "contrast": "confirm_main",
                        "metric": "plan_metric_m1",
                        "max_delta": 0.0,
                        "min_value": 0.0,
                        "max_p_adjusted": 1.0,
                    }
                ],
            },
            {"id": "holdout", "status": "external", "reason": "external holdout protocol"},
        ],
        "experiments": [
            {
                "id": "base",
                "stage": "dev",
                "run_id": "plan-base",
                "target_config": {"bias": 0, "build_marker": str(marker)},
                "evaluator": "plan_eval_m1",
            },
            {
                "id": "cand",
                "stage": "dev",
                "run_id": "plan-cand",
                "target_config": {"bias": 1, "build_marker": str(marker)},
                "evaluator": "plan_eval_m1",
            },
            {
                "id": "cand_alias",
                "stage": "dev",
                "target_config": {"bias": 1, "build_marker": str(marker)},
                "evaluator": "plan_eval_m1",
            },
            {
                "id": "cand_m2",
                "stage": "dev",
                "run_id": "plan-cand2",
                "target_config": {"bias": 1, "build_marker": str(marker)},
                "evaluator": "plan_eval_m2",
                "metrics": ["plan_metric_m2"],
            },
            {
                "id": "base_reuse",
                "stage": "reuse_stage",
                "run_id": "plan-base",
                "target_config": {"bias": 0, "build_marker": str(marker)},
                "evaluator": "plan_eval_m1",
            },
            {
                "id": "confirm_arm",
                "stage": "confirm",
                "run_id": "plan-confirm",
                "target_config": {"bias": 1, "build_marker": str(marker)},
                "evaluator": "plan_eval_m1",
            },
            {
                "id": "external_arm",
                "stage": "holdout",
                "run_id": "plan-external",
                "target_config": {"bias": 1, "build_marker": str(marker)},
                "evaluator": "plan_eval_m1",
            },
        ],
        "contrasts": [
            {
                "id": "main",
                "baseline": "base",
                "candidate": "cand",
                "family": "primary",
                "correction": "holm",
            },
            {
                "id": "confirm_main",
                "baseline": "base",
                "candidate": "confirm_arm",
                "family": "confirm",
                "correction": "holm",
            },
            {
                "id": "external_main",
                "baseline": "base",
                "candidate": "external_arm",
                "family": "external",
                "correction": "holm",
            },
        ],
    }
    plan_path = tmp_path / "plan.yaml"
    plan_path.write_text(
        yaml.safe_dump(plan, sort_keys=False),
        encoding="utf-8",
    )
    plan_output = tmp_path / "plan-response.json"
    result = _run_cli(
        [
            "plan",
            str(plan_path),
            "--bootstrap-resamples",
            "20",
            "--output",
            str(plan_output),
        ],
        cwd=tmp_path,
    )
    assert result.returncode == 0, result.stderr
    payload = json.loads(result.stdout)
    assert payload["status"] == "ok"
    report = payload["report"]
    stages = {item["stage_id"]: item for item in report["stages"]}
    assert stages["dev"]["state"] == "passed"
    assert stages["reuse_stage"]["state"] == "passed"
    assert stages["confirm"]["state"] == "passed"
    assert stages["holdout"]["state"] == "external"
    assert stages["confirm"]["gates"][0]["passed"] is True
    assert stages["confirm"]["claim_scope"] == "confirmatory"
    assert stages["confirm"]["confirmatory_allowed"] is True
    actions = {
        item["experiment_id"]: item
        for item in report["experiments"]
    }
    assert actions["base"]["action"] == "executed"
    assert actions["cand"]["action"] == "executed"
    assert actions["cand_alias"]["action"] == "deduplicated"
    assert actions["cand_alias"]["alias_of"] == "cand"
    assert actions["cand_alias"]["run_id"] == "plan-cand"
    assert actions["base_reuse"]["action"] == "reused"
    assert actions["external_arm"]["action"] == "skipped"
    assert report["runs"]["plan-base"]["stages"] == ["dev", "reuse_stage"]
    assert len(marker.read_text(encoding="utf-8").splitlines()) == 2
    manifest = json.loads(
        (project_root.parent / "runs" / "plan-cand" / "manifest.json").read_text(
            encoding="utf-8"
        )
    )
    assert manifest["stage_id"] == "dev"
    assert manifest["experiment_id"] == "cand"
    assert manifest["family_id"] == "primary"
    assert manifest["claim_scope"] == "exploratory"
    assert manifest["confirmatory_allowed"] is False
    assert manifest["tags"] == ["dev"]
    assert report["families"]["primary"]["status"] == "ok"
    assert report["families"]["primary"]["tests"][0]["p_value"] is not None
    assert report["families"]["external"]["status"] == "incomplete"
    assert Path(payload["report_path"]).is_file()
    assert json.loads(plan_output.read_text(encoding="utf-8"))["status"] == "ok"

    # A confirmatory stage must not reuse exploratory development evidence.
    confirm_reuse_plan = {
        "schema_version": "1.0.0",
        "plan_id": "confirm-reuse",
        "project": "project/evalkit.yaml",
        "output_dir": "project/runs",
        "stages": [{"id": "confirm", "claim_scope": "confirmatory"}],
        "experiments": [
            {
                "id": "reuse_bad",
                "stage": "confirm",
                "run_id": "plan-base",
                "target_config": {"bias": 0, "build_marker": str(marker)},
                "evaluator": "plan_eval_m1",
            }
        ],
    }
    bad_plan_path = tmp_path / "confirm_reuse_plan.yaml"
    bad_plan_path.write_text(
        yaml.safe_dump(confirm_reuse_plan, sort_keys=False),
        encoding="utf-8",
    )
    bad = _run_cli(["plan", str(bad_plan_path)], cwd=tmp_path)
    assert bad.returncode != 0
    assert "cannot reuse" in bad.stderr
    assert "claim_scope" in bad.stderr

    # A failed gate blocks dependent stages and returns a gated status/exit code.
    gated_plan = {
        "schema_version": "1.0.0",
        "plan_id": "gated-plan",
        "project": "project/evalkit.yaml",
        "output_dir": "project/runs",
        "stages": [
            {
                "id": "dev",
                "claim_scope": "exploratory",
                "gates": [
                    {
                        "id": "strict_gate",
                        "contrast": "main",
                        "metric": "plan_metric_m1",
                        "min_delta": 5.0,
                    }
                ],
            },
            {"id": "later", "depends_on": ["dev"]},
        ],
        "experiments": [
            {
                "id": "gate_base",
                "stage": "dev",
                "run_id": "gate-base",
                "target_config": {"bias": 0, "build_marker": str(marker)},
                "evaluator": "plan_eval_m1",
            },
            {
                "id": "gate_cand",
                "stage": "dev",
                "run_id": "gate-cand",
                "target_config": {"bias": 1, "build_marker": str(marker)},
                "evaluator": "plan_eval_m1",
            },
            {
                "id": "later_arm",
                "stage": "later",
                "target_config": {"bias": 1, "build_marker": str(marker)},
                "evaluator": "plan_eval_m1",
            },
        ],
        "contrasts": [
            {
                "id": "main",
                "baseline": "gate_base",
                "candidate": "gate_cand",
                "family": "primary",
            }
        ],
    }
    gated_path = tmp_path / "gated_plan.yaml"
    gated_path.write_text(
        yaml.safe_dump(gated_plan, sort_keys=False),
        encoding="utf-8",
    )
    gated = _run_cli(["plan", str(gated_path), "--bootstrap-resamples", "10"], cwd=tmp_path)
    assert gated.returncode == 1
    gated_payload = json.loads(gated.stdout)
    assert gated_payload["status"] == "gated"
    gated_stages = {item["stage_id"]: item for item in gated_payload["report"]["stages"]}
    assert gated_stages["dev"]["state"] == "gated"
    assert gated_stages["later"]["state"] == "blocked"
    assert gated_stages["dev"]["gates"][0]["passed"] is False
