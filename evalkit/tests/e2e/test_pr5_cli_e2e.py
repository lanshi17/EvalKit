"""PR-5 CLI end-to-end acceptance tests."""

from __future__ import annotations

import ast
import json
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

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
        timeout=90,
        check=False,
    )


def _rag_script(marker: Path | None = None) -> str:
    marker_expr = repr(str(marker)) if marker is not None else "None"
    return """
import os
from pathlib import Path

from evalkit.core import dataset
from evalkit.plugins.rag_qa import RagQaInput

MARKER = __MARKER__
CONTEXTS = [
    "ctx-1 Paris is the capital of France",
    "ctx-2 France is in Europe",
]


@dataset("cli_rag_ds", version="1.0.0")
def load_data():
    mode = os.environ.get("EVALKIT_CLI_MODE", "e2e")
    reference = {"answer": "Paris"}
    if mode != "generation_only":
        reference = {
            "answer": "Paris",
            "contexts": list(CONTEXTS),
            "citations": ["ctx-1"],
        }
    return [
        {
            "sample_id": "s1",
            "input": {
                "question": "What is the capital of France?",
                "mode": mode,
            },
            "reference": reference,
        }
    ]


class Target:
    __evalkit_fingerprint__ = "test-cli-rag-target-v1"

    def run(self, request: RagQaInput):
        if MARKER is not None:
            with Path(MARKER).open("a", encoding="utf-8") as handle:
                handle.write("call\\n")
        if request.mode == "generation_only":
            return {
                "answer": "Paris",
                "usage": {"prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15},
            }
        return {
            "answer": "Paris",
            "contexts": list(CONTEXTS),
            "citations": ["ctx-1"],
            "usage": {"prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15},
        }


target = Target()
""".replace("__MARKER__", marker_expr)


def _ie_script() -> str:
    return """
from evalkit.core import dataset
from evalkit.plugins.ie import IEInput

REFERENCE = {
    "entities": [
        {"text": "New York City", "type": "LOC"},
        {"text": "Jane Doe", "type": "PER"},
    ],
    "relations": [
        {
            "head": "Jane Doe",
            "relation": "lives_in",
            "tail": "New York City",
        }
    ],
    "structured_data": {
        "person": {"name": "Jane Doe", "age": 30, "score": 1.0},
        "city": "New York City",
    },
}


@dataset("cli_ie_ds", version="1.0.0")
def load_data():
    return [
        {
            "sample_id": "ie1",
            "input": {
                "text": "Jane Doe lives in New York City.",
                "task": "nested_json",
            },
            "reference": REFERENCE,
        }
    ]


class Target:
    __evalkit_fingerprint__ = "test-cli-ie-target-v1"

    def run(self, request: IEInput):
        return REFERENCE


target = Target()
"""


def _reeval_script() -> str:
    return """
from evalkit.core import evaluator, metric


@metric("cli_metric", version="2.0.0")
def cli_metric(record):
    return {"score": 0.9}


@evaluator("cli_eval", version="2.0.0", metrics=[cli_metric])
def cli_eval(record):
    return [cli_metric(record)]
"""


def test_cli_run_rag_qa_and_ie_generate_verifiable_manifests(
    tmp_path: Path,
) -> None:
    runs = tmp_path / "runs"
    rag_script = tmp_path / "rag_script.py"
    rag_script.write_text(_rag_script(), encoding="utf-8")
    ie_script = tmp_path / "ie_script.py"
    ie_script.write_text(_ie_script(), encoding="utf-8")

    rag = _run_cli(
        [
            "run",
            "--plugin",
            "rag_qa",
            "--script",
            str(rag_script),
            "--mode",
            "e2e",
            "--seeds",
            "42",
            "--concurrency",
            "2",
            "--strict-lock",
            "--output-dir",
            str(runs),
            "--run-id",
            "cli-rag",
        ],
        cwd=tmp_path,
    )
    assert rag.returncode == 0, rag.stderr
    rag_payload = json.loads(rag.stdout)
    assert rag_payload["status"] == "ok"
    assert rag_payload["run_id"] == "cli-rag"
    assert Path(rag_payload["manifest_path"]).is_file()
    assert rag_payload["manifest"]["runtime_name"] == "local"
    assert rag_payload["manifest"]["dataset"]["artifact_id"] == "cli_rag_ds"
    assert rag_payload["manifest"]["test"]["artifact_id"] == "rag_qa_test"
    assert (
        rag_payload["manifest"]["evaluators"][0]["artifact_id"]
        == "rag_qa_e2e_eval"
    )
    assert all(
        item["status"] == "ok"
        for item in rag_payload["metric_results"]
    )
    rag_scores = {
        item["metric_ref"]["artifact_id"]: item["score"]
        for item in rag_payload["metric_results"]
    }
    for metric_id in (
        "context_recall_at_k",
        "answer_correctness",
        "faithfulness",
        "citation_precision",
    ):
        assert rag_scores[metric_id] == pytest.approx(1.0)
    assert rag_scores["token_usage"] == pytest.approx(15.0)
    assert rag_scores["latency_ms"] > 0
    assert rag_payload["report"]["run_id"] == "cli-rag"

    ie = _run_cli(
        [
            "run",
            "--plugin",
            "ie",
            "--script",
            str(ie_script),
            "--mode",
            "nested_json",
            "--seeds",
            "42",
            "--output-dir",
            str(runs),
            "--run-id",
            "cli-ie",
        ],
        cwd=tmp_path,
    )
    assert ie.returncode == 0, ie.stderr
    ie_payload = json.loads(ie.stdout)
    assert ie_payload["status"] == "ok"
    assert ie_payload["manifest"]["dataset"]["artifact_id"] == "cli_ie_ds"
    assert ie_payload["manifest"]["test"]["artifact_id"] == "ie_test"
    assert ie_payload["manifest"]["evaluators"][0]["artifact_id"] == "ie_eval"
    assert all(
        item["status"] == "ok"
        for item in ie_payload["metric_results"]
    )
    assert all(
        item["score"] == pytest.approx(1.0)
        for item in ie_payload["metric_results"]
    )

    from evalkit.core import ExperimentLedger

    ledger = ExperimentLedger(runs)
    assert ledger.load_manifest("cli-rag").run_id == "cli-rag"
    assert ledger.load_manifest("cli-ie").run_id == "cli-ie"


def test_cli_re_eval_does_not_reexecute_test(tmp_path: Path) -> None:
    runs = tmp_path / "runs"
    marker = tmp_path / "test_calls.log"
    source_script = tmp_path / "source_script.py"
    source_script.write_text(_rag_script(marker), encoding="utf-8")
    reeval_script = tmp_path / "reeval_script.py"
    reeval_script.write_text(_reeval_script(), encoding="utf-8")

    source = _run_cli(
        [
            "run",
            "--plugin",
            "rag_qa",
            "--script",
            str(source_script),
            "--mode",
            "e2e",
            "--seeds",
            "42",
            "--strict-lock",
            "--output-dir",
            str(runs),
            "--run-id",
            "cli-reeval-source",
        ],
        cwd=tmp_path,
    )
    assert source.returncode == 0, source.stderr
    source_payload = json.loads(source.stdout)
    assert source_payload["run_id"] == "cli-reeval-source"
    assert marker.read_text(encoding="utf-8").splitlines() == ["call"]

    reeval = _run_cli(
        [
            "re-eval",
            "cli-reeval-source",
            "--script",
            str(reeval_script),
            "--evaluator",
            "cli_eval",
            "--evaluator-version",
            "2.0.0",
            "--metric",
            "cli_metric",
            "--metric-version",
            "2.0.0",
            "--strict-lock",
            "--output-dir",
            str(runs),
            "--new-run-id",
            "cli-reeval-target",
        ],
        cwd=tmp_path,
    )
    assert reeval.returncode == 0, reeval.stderr
    reeval_payload = json.loads(reeval.stdout)
    assert reeval_payload["run_id"] == "cli-reeval-target"
    assert reeval_payload["reeval_of"] == "cli-reeval-source"
    assert (
        reeval_payload["manifest"]["evaluators"][0]["artifact_id"]
        == "cli_eval"
    )
    assert (
        reeval_payload["manifest"]["metrics"][0]["version"]
        == "2.0.0"
    )
    assert [
        item["score"] for item in reeval_payload["metric_results"]
    ] == [pytest.approx(0.9)]
    assert marker.read_text(encoding="utf-8").splitlines() == ["call"]

    from evalkit.core import ExperimentLedger

    ledger = ExperimentLedger(runs)
    assert len(ledger.load_executions("cli-reeval-source")) == 1
    assert len(ledger.load_executions("cli-reeval-target")) == 1
    source_metrics = ledger.load_metric_results("cli-reeval-source")
    assert source_metrics
    assert all(
        item.score == pytest.approx(1.0)
        for item in source_metrics
        if item.metric_ref.artifact_id
        in {
            "context_recall_at_k",
            "answer_correctness",
            "faithfulness",
            "citation_precision",
        }
    )
    assert [
        item.score
        for item in ledger.load_metric_results("cli-reeval-target")
    ] == [pytest.approx(0.9)]


def test_cli_compare_outputs_multi_run_statistics(tmp_path: Path) -> None:
    runs = tmp_path / "runs"
    script = tmp_path / "multi_script.py"
    script.write_text(_rag_script(), encoding="utf-8")

    multi = _run_cli(
        [
            "run",
            "--plugin",
            "rag_qa",
            "--script",
            str(script),
            "--mode",
            "e2e",
            "--seeds",
            "1",
            "2",
            "--strict-lock",
            "--output-dir",
            str(runs),
            "--run-id",
            "cli-multi",
        ],
        cwd=tmp_path,
    )
    assert multi.returncode == 0, multi.stderr
    multi_payload = json.loads(multi.stdout)
    run_ids = multi_payload["run_ids"]
    assert run_ids == ["cli-multi-seed-1", "cli-multi-seed-2"]

    compare = _run_cli(
        [
            "compare",
            *run_ids,
            "--output-dir",
            str(runs),
        ],
        cwd=tmp_path,
    )
    assert compare.returncode == 0, compare.stderr
    payload = json.loads(compare.stdout)
    assert payload["status"] == "ok"
    assert payload["run_ids"] == run_ids
    assert "metrics" in payload
    for metric_id in (
        "context_recall_at_k",
        "answer_correctness",
        "faithfulness",
        "citation_precision",
    ):
        stats = payload["metrics"][metric_id]
        assert stats["mean"] == pytest.approx(1.0)
        assert stats["std"] == pytest.approx(0.0)
        assert stats["ok_count"] == 2
        assert stats["skipped_count"] == 0


def test_cli_verify_accepts_valid_and_rejects_tampered_digest(
    tmp_path: Path,
) -> None:
    runs = tmp_path / "runs"
    script = tmp_path / "verify_script.py"
    script.write_text(_rag_script(), encoding="utf-8")
    run = _run_cli(
        [
            "run",
            "--plugin",
            "rag_qa",
            "--script",
            str(script),
            "--mode",
            "e2e",
            "--output-dir",
            str(runs),
            "--run-id",
            "cli-verify-run",
        ],
        cwd=tmp_path,
    )
    assert run.returncode == 0, run.stderr

    verify = _run_cli(
        [
            "verify",
            "cli-verify-run",
            "--script",
            str(script),
            "--output-dir",
            str(runs),
        ],
        cwd=tmp_path,
    )
    assert verify.returncode == 0, verify.stderr
    verify_payload = json.loads(verify.stdout)
    assert verify_payload["status"] == "ok"
    assert verify_payload["execution_count"] == 1

    manifest_path = runs / "cli-verify-run" / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["test"]["digest"] = "sha256:" + "0" * 64
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")

    tampered = _run_cli(
        [
            "verify",
            "cli-verify-run",
            "--script",
            str(script),
            "--output-dir",
            str(runs),
        ],
        cwd=tmp_path,
    )
    assert tampered.returncode != 0
    error_payload = json.loads(tampered.stderr)
    assert error_payload["status"] == "error"


def test_cli_run_slurm_dry_run_outputs_script_and_matching_components(
    tmp_path: Path,
) -> None:
    runs = tmp_path / "runs"
    marker = tmp_path / "dry_run_calls.log"
    script = tmp_path / "slurm_script.py"
    script.write_text(_rag_script(marker), encoding="utf-8")

    local = _run_cli(
        [
            "run",
            "--plugin",
            "rag_qa",
            "--script",
            str(script),
            "--mode",
            "e2e",
            "--strict-lock",
            "--output-dir",
            str(runs),
            "--run-id",
            "cli-local-manifest",
        ],
        cwd=tmp_path,
    )
    assert local.returncode == 0, local.stderr
    local_payload = json.loads(local.stdout)
    assert marker.read_text(encoding="utf-8").splitlines() == ["call"]

    dry = _run_cli(
        [
            "run",
            "--plugin",
            "rag_qa",
            "--script",
            str(script),
            "--mode",
            "e2e",
            "--strict-lock",
            "--output-dir",
            str(runs),
            "--run-id",
            "cli-slurm-dry",
            "--slurm",
            "--dry-run",
            "--partition",
            "gpu",
            "--cpus-per-task",
            "2",
            "--mem",
            "8G",
            "--gpus",
            "1",
            "--time-limit",
            "00:30:00",
            "--array-max-concurrency",
            "2",
            "--workdir",
            str(tmp_path),
        ],
        cwd=tmp_path,
    )
    assert dry.returncode == 0, dry.stderr
    dry_payload = json.loads(dry.stdout)
    assert marker.read_text(encoding="utf-8").splitlines() == ["call"]
    assert dry_payload["manifest"]["runtime_name"] == "slurm"
    assert local_payload["manifest"]["runtime_name"] == "local"
    for field_name in ("dataset", "test", "evaluators", "metrics"):
        assert (
            dry_payload["manifest"][field_name]
            == local_payload["manifest"][field_name]
        )

    slurm_info = dry_payload["slurm"]
    assert slurm_info["dry_run"] is True
    assert slurm_info["config"]["partition"] == "gpu"
    assert slurm_info["config"]["cpus_per_task"] == 2
    assert slurm_info["config"]["mem"] == "8G"
    assert slurm_info["config"]["gpus"] == 1
    assert slurm_info["config"]["array_max_concurrency"] == 2
    script_path = Path(slurm_info["script_path"])
    assert script_path.is_file()
    script_text = slurm_info["script"]
    assert script_text == script_path.read_text(encoding="utf-8")
    for expected in (
        "#!/bin/bash",
        "set -euo pipefail",
        "#SBATCH --partition=gpu",
        "#SBATCH --cpus-per-task=2",
        "#SBATCH --mem=8G",
        "#SBATCH --gpus=1",
        "#SBATCH --time=00:30:00",
        "--resume",
    ):
        assert expected in script_text


def test_cli_does_not_embed_domain_scoring_or_shell_building() -> None:
    cli_dir = Path(__file__).resolve().parents[2] / "cli"
    forbidden = re.compile(
        r"sbatch|squeue|scancel|#SBATCH|"
        r"context_recall|faithfulness|answer_correctness|"
        r"citation_precision|entity_f1|relation_f1|field_f1|"
        r"structured_exact_match|schema_validity",
        re.IGNORECASE,
    )

    def scan(source: str, filename: str) -> tuple[list[str], list[str]]:
        tree = ast.parse(source, filename=filename)
        findings: list[str] = []
        plugin_imports: list[str] = []
        for node in ast.walk(tree):
            values: list[str] = []
            if isinstance(node, ast.Import):
                values.extend(alias.name for alias in node.names)
                for alias in node.names:
                    if alias.name.startswith("evalkit.plugins"):
                        plugin_imports.append(alias.name)
            elif isinstance(node, ast.ImportFrom):
                if node.module:
                    values.append(node.module)
                    if node.module.startswith("evalkit.plugins"):
                        plugin_imports.append(node.module)
                values.extend(alias.name for alias in node.names)
            elif isinstance(node, ast.Name):
                values.append(node.id)
            elif isinstance(node, ast.Attribute):
                values.append(node.attr)
            elif isinstance(node, ast.Constant) and isinstance(node.value, str):
                values.append(node.value)
            elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                values.append(node.name)
            elif isinstance(node, ast.keyword) and node.arg:
                values.append(node.arg)
            for value in values:
                if forbidden.search(value):
                    findings.append(f"{filename}:{getattr(node, 'lineno', '?')}: {value!r}")
        return findings, plugin_imports

    cli_files = sorted(cli_dir.glob("*.py"))
    assert cli_files
    findings: list[str] = []
    plugin_imports: list[str] = []
    for path in cli_files:
        file_findings, file_imports = scan(
            path.read_text(encoding="utf-8"),
            str(path.relative_to(cli_dir)),
        )
        findings.extend(file_findings)
        plugin_imports.extend(file_imports)
    assert findings == []
    assert plugin_imports == []

    bad_findings, _ = scan(
        "import sbatch\nscore = 'entity_f1'\n",
        "bad_fixture.py",
    )
    assert any("sbatch" in item for item in bad_findings)
    assert any("entity_f1" in item for item in bad_findings)
