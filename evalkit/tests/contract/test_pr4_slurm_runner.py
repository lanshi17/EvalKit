"""PR-4 Slurm runtime contract tests (offline with mock CLI clients)."""

from __future__ import annotations

import ast
import json
import re
import subprocess
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from evalkit.core import (
    ArtifactRef,
    ComponentRegistry,
    ExperimentLedger,
    LocalRunner,
    Runner,
    dataset as eval_dataset,
    eval_run,
    evaluator as eval_evaluator,
    metric as eval_metric,
    test as eval_test,
)
from evalkit.runtime_slurm import (
    SlurmCLI,
    SlurmCommandError,
    SlurmCommandTimeoutError,
    SlurmConfig,
    SlurmRunner,
    SubprocessSlurmClient,
    generate_sbatch_script,
)


class StatefulMockCLI:
    def __init__(self) -> None:
        self.state = "PENDING"
        self.submitted: list[tuple[str, Path]] = []
        self.cancelled: list[str] = []
        self._job_counter = 1000

    def sbatch(self, script_path: str | Path, *, cwd: str | Path | None = None) -> str:
        self._job_counter += 1
        job_id = str(self._job_counter)
        self.submitted.append((job_id, Path(script_path)))
        return job_id

    def squeue(self, job_ids: Any = None) -> dict[str, str]:
        if isinstance(job_ids, str):
            ids = [job_ids]
        elif job_ids is None:
            ids = []
        else:
            ids = [str(job_id) for job_id in job_ids]
        return {job_id: self.state for job_id in ids}

    def scancel(self, job_id: str) -> None:
        self.cancelled.append(str(job_id))
        self.state = "CANCELLED"


class ArrayMockCLI:
    def __init__(self, states_by_job: dict[str, dict[str, str]]) -> None:
        self.states_by_job = states_by_job
        self.submitted: list[tuple[str, Path, str]] = []
        self.cancelled: list[str] = []
        self._job_counter = 2000

    def sbatch(self, script_path: str | Path, *, cwd: str | Path | None = None) -> str:
        self._job_counter += 1
        job_id = str(self._job_counter)
        path = Path(script_path)
        self.submitted.append((job_id, path, path.read_text(encoding="utf-8")))
        return job_id

    def squeue(self, job_ids: Any = None) -> dict[str, str]:
        if isinstance(job_ids, str):
            ids = [job_ids]
        elif job_ids is None:
            ids = []
        else:
            ids = [str(job_id) for job_id in job_ids]
        result: dict[str, str] = {}
        for job_id in ids:
            result.update(self.states_by_job.get(job_id, {}))
        return result

    def scancel(self, job_id: str) -> None:
        self.cancelled.append(str(job_id))


def test_slurm_config_summary_and_script_are_deterministic(tmp_path: Path) -> None:
    config = SlurmConfig(
        partition="gpu",
        account="research",
        qos="normal",
        cpus_per_task=4,
        mem="16G",
        gpus=2,
        time_limit="02:30:00",
        array_max_concurrency=2,
        workdir=str(tmp_path),
        extra_sbatch_args=["--constraint=a100"],
    )
    same = SlurmConfig(**{**config.summary(), "extra_sbatch_args": ["--constraint=a100"]})
    assert config.summary() == same.summary()
    assert config.config_digest() == same.config_digest()
    assert config.digest == config.config_digest()
    assert config.summary()["gpus"] == 2
    assert config.summary()["cpus_per_task"] == 4
    assert config.summary()["mem"] == "16G"
    assert config.summary()["array_max_concurrency"] == 2

    with pytest.raises(ValidationError):
        SlurmConfig(cpus_per_task=0)
    with pytest.raises(ValidationError):
        SlurmConfig(unknown_field=1)
    with pytest.raises(ValidationError):
        SlurmConfig(time_limit="bad")

    log_dir = tmp_path / "logs"
    kwargs = dict(
        run_id="job-1",
        task_count=4,
        array=True,
        command=["echo", "hello"],
        environment={"CUDA_VISIBLE_DEVICES": "0", "Z_VAR": "z"},
        log_dir=log_dir,
        sample_ids=["s0", "s1"],
        test_digest="sha256:" + "a" * 64,
    )
    script = generate_sbatch_script(config, **kwargs)
    assert script == generate_sbatch_script(config, **kwargs)
    for expected in (
        "#!/bin/bash",
        "set -euo pipefail",
        "#SBATCH --partition=gpu",
        "#SBATCH --account=research",
        "#SBATCH --qos=normal",
        "#SBATCH --cpus-per-task=4",
        "#SBATCH --mem=16G",
        "#SBATCH --gpus=2",
        "#SBATCH --time=02:30:00",
        "#SBATCH --constraint=a100",
        "#SBATCH --array=0-3%2",
        f"#SBATCH --output={log_dir}/slurm-%A_%a.out",
        f"#SBATCH --error={log_dir}/slurm-%A_%a.err",
        "export CUDA_VISIBLE_DEVICES=0",
        "export Z_VAR=z",
        "EVALKIT_RUN_ID=job-1",
        "EVALKIT_SAMPLE_IDS=s0,s1",
        "EVALKIT_IDEMPOTENCY_MODE=resume",
        "echo hello",
        "--resume",
    ):
        assert expected in script, expected

    single = generate_sbatch_script(
        config,
        run_id="job-single",
        task_count=1,
        array=False,
        command=["true"],
        log_dir=log_dir,
    )
    assert "#SBATCH --array" not in single
    assert f"{log_dir}/slurm-%j.out" in single
    assert f"{log_dir}/slurm-%j.err" in single


def test_subprocess_client_maps_timeout_and_command_errors(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    script = tmp_path / "job.sbatch"
    script.write_text("#!/bin/bash\ntrue\n", encoding="utf-8")

    def fake_run(command, **kwargs):
        if command[0] == "sbatch":
            return subprocess.CompletedProcess(
                command,
                0,
                "Submitted batch job 4242\n",
                "",
            )
        if command[0] == "squeue":
            return subprocess.CompletedProcess(command, 0, "4242 RUNNING\n", "")
        if command[0] == "scancel":
            raise subprocess.TimeoutExpired(command, 1.0)
        raise AssertionError(command)

    monkeypatch.setattr(
        "evalkit.runtime_slurm.client.subprocess.run",
        fake_run,
    )
    client = SubprocessSlurmClient(timeout_s=1.5)
    assert client.sbatch(script) == "4242"
    assert client.squeue(["4242"]) == {"4242": "RUNNING"}
    assert client.status("4242") == "RUNNING"
    with pytest.raises(SlurmCommandTimeoutError) as timeout_info:
        client.scancel("4242")
    assert timeout_info.value.timeout_s == 1.5

    def failing_run(command, **kwargs):
        return subprocess.CompletedProcess(command, 1, "", "squeue: denied")

    monkeypatch.setattr(
        "evalkit.runtime_slurm.client.subprocess.run",
        failing_run,
    )
    with pytest.raises(SlurmCommandError) as error_info:
        client.squeue(["4242"])
    assert error_info.value.returncode == 1
    assert "squeue: denied" in str(error_info.value)


def test_slurm_state_machine_submit_status_collect_cancel(tmp_path: Path) -> None:
    mock = StatefulMockCLI()
    config = SlurmConfig(
        partition="cpu",
        cpus_per_task=2,
        mem="2G",
        time_limit="00:10:00",
        workdir=str(tmp_path),
    )
    runner = SlurmRunner(config, client=mock, workdir=tmp_path)
    assert isinstance(runner, Runner)
    assert isinstance(runner.config_summary, dict)
    assert runner.config_digest == config.config_digest()
    test_ref = ArtifactRef(
        artifact_id="state_test",
        version="1.0.0",
        digest="sha256:" + "1" * 64,
    )
    script_path = runner.prepare_script(
        "state-run",
        task_count=1,
        sample_ids=["s1"],
        test_digest=test_ref.digest,
    )
    assert script_path.is_file()
    job_id = runner.submit(
        script_path,
        run_id="state-run",
        sample_ids=["s1"],
        test_ref=test_ref,
    )
    assert job_id == "1001"
    assert len(mock.submitted) == 1
    assert runner.status(job_id) == "PENDING"

    mock.state = "RUNNING"
    assert runner.status(job_id) == "RUNNING"

    runner.write_task_result(
        "state-run",
        "s1",
        status="ok",
        prediction={"answer": "ok"},
        latency_ms=12.5,
    )
    mock.state = "COMPLETED"
    assert runner.status(job_id) == "COMPLETED"
    records = runner.collect(job_id)
    assert len(records) == 1
    assert records[0].sample_id == "s1"
    assert records[0].status == "ok"
    assert records[0].prediction == {"answer": "ok"}
    assert records[0].latency_ms == 12.5

    runner.cancel(job_id)
    assert mock.cancelled == [job_id]
    assert runner.status(job_id) == "CANCELLED"
    assert runner.jobs[job_id].state == "CANCELLED"


def test_cross_runtime_manifest_component_fingerprints_match(tmp_path: Path) -> None:
    registry = ComponentRegistry()
    test_calls = [0]

    @eval_dataset("cross_dataset", version="1.0.0", registry=registry)
    def load_data():
        return [
            {
                "sample_id": "s1",
                "input": {"question": "q"},
                "reference": {"answer": "a"},
            }
        ]

    @eval_test("cross_test", version="1.0.0", registry=registry)
    def run_test(sample, target):
        test_calls[0] += 1
        return {"answer": "a"}

    @eval_metric("cross_metric", version="1.0.0", registry=registry)
    def metric_fn(record):
        return {"score": 1.0}

    @eval_evaluator(
        "cross_evaluator",
        version="1.0.0",
        metrics=[metric_fn],
        registry=registry,
    )
    def evaluate(record):
        return [metric_fn(record)]

    local_result = eval_run(
        dataset=load_data,
        test=run_test,
        evaluator=evaluate,
        target="dummy",
        runner=LocalRunner(),
        ledger=ExperimentLedger(tmp_path / "local-runs"),
        registry=registry,
        run_id="local-run",
    )
    assert test_calls[0] == 1

    mock = StatefulMockCLI()
    slurm_config = SlurmConfig(
        partition="gpu",
        cpus_per_task=2,
        mem="8G",
        gpus=1,
        time_limit="00:30:00",
        array_max_concurrency=2,
        workdir=str(tmp_path),
    )
    slurm_runner = SlurmRunner(
        slurm_config,
        client=mock,
        workdir=tmp_path,
        dry_run=True,
    )
    slurm_ledger = ExperimentLedger(tmp_path / "slurm-runs")
    slurm_result = eval_run(
        dataset=load_data,
        test=run_test,
        evaluator=evaluate,
        target="dummy",
        runner=slurm_runner,
        ledger=slurm_ledger,
        registry=registry,
        run_id="slurm-run",
    )
    assert test_calls[0] == 1
    assert mock.submitted == []
    assert slurm_result.manifest.runtime_name == "slurm"
    assert local_result.manifest.runtime_name == "local"
    assert slurm_result.manifest.dataset == local_result.manifest.dataset
    assert slurm_result.manifest.test == local_result.manifest.test
    assert slurm_result.manifest.evaluators == local_result.manifest.evaluators
    assert slurm_result.manifest.metrics == local_result.manifest.metrics
    assert slurm_ledger.load_manifest("slurm-run") == slurm_result.manifest
    assert slurm_result.executions[0].status == "failed"
    assert slurm_result.executions[0].error["type"] == "DryRun"

    assert slurm_runner.last_script_path is not None
    script = slurm_runner.last_script_path.read_text(encoding="utf-8")
    assert script == slurm_runner.render_script(
        "slurm-run",
        task_count=1,
        array=False,
        log_dir=slurm_runner.workspace(
            "slurm-run",
            ledger=slurm_ledger,
        )
        / "logs",
        sample_ids=["s1"],
        test_digest=run_test.__evalkit_ref__.digest,
    )
    for expected in (
        "#SBATCH --partition=gpu",
        "#SBATCH --cpus-per-task=2",
        "#SBATCH --mem=8G",
        "#SBATCH --gpus=1",
        "#SBATCH --time=00:30:00",
        "set -euo pipefail",
        "--resume",
    ):
        assert expected in script
    workspace = slurm_runner.workspace("slurm-run", ledger=slurm_ledger)
    summary_payload = json.loads(
        (workspace / "slurm-config.json").read_text(encoding="utf-8")
    )
    assert summary_payload["summary"] == slurm_config.summary()
    assert summary_payload["digest"] == slurm_config.config_digest()
    assert list(workspace.glob("plan-*.json"))


def test_failed_and_timeout_array_shards_resubmit_only_incomplete(tmp_path: Path) -> None:
    mock = ArrayMockCLI(
        {
            "2001": {
                "2001_0": "COMPLETED",
                "2001_1": "FAILED",
                "2001_2": "TIMEOUT",
            },
            "2002": {
                "2002_0": "COMPLETED",
                "2002_1": "COMPLETED",
            },
        }
    )
    config = SlurmConfig(
        partition="gpu",
        cpus_per_task=2,
        mem="4G",
        gpus=1,
        time_limit="00:15:00",
        array_max_concurrency=2,
        workdir=str(tmp_path),
    )
    runner = SlurmRunner(
        config,
        client=mock,
        workdir=tmp_path,
        poll_interval_s=0.0,
        wait_timeout_s=0.2,
    )
    registry = ComponentRegistry()

    @eval_test("recover_test", version="1.0.0", registry=registry)
    def run_test(sample, target):
        return {"answer": "ok"}

    test_ref = run_test.__evalkit_ref__
    samples = [
        {"sample_id": "s0", "input": {"id": 0}},
        {"sample_id": "s1", "input": {"id": 1}},
        {"sample_id": "s2", "input": {"id": 2}},
    ]
    ledger = ExperimentLedger(tmp_path / "runs")
    s0_result_path = runner.write_task_result(
        "recover-run",
        "s0",
        status="ok",
        prediction={"answer": "0"},
        ledger=ledger,
    )
    s0_bytes = s0_result_path.read_bytes()

    first = runner.run(
        run_id="recover-run",
        samples=samples,
        test=run_test,
        ledger=ledger,
    )
    first_by_id = {record.sample_id: record for record in first}
    assert first_by_id["s0"].status == "ok"
    assert first_by_id["s1"].status == "failed"
    assert first_by_id["s1"].error["type"] == "SlurmTaskFailed"
    assert first_by_id["s2"].status == "timeout"
    assert first_by_id["s2"].error["type"] == "SlurmTimeout"
    first_submission = runner.submissions[0]
    assert first_submission.array is True
    assert first_submission.sample_ids == ("s0", "s1", "s2")
    first_script = mock.submitted[0][2]
    assert "#SBATCH --array=0-2%2" in first_script
    assert "EVALKIT_SAMPLE_IDS=s0,s1,s2" in first_script

    ledger_after_first = {
        record.sample_id: record.status
        for record in ledger.load_executions("recover-run")
    }
    assert ledger_after_first == {
        "s0": "ok",
        "s1": "failed",
        "s2": "timeout",
    }

    runner.write_task_result(
        "recover-run",
        "s1",
        status="ok",
        prediction={"answer": "1"},
        ledger=ledger,
    )
    runner.write_task_result(
        "recover-run",
        "s2",
        status="ok",
        prediction={"answer": "2"},
        ledger=ledger,
    )
    second = runner.run(
        run_id="recover-run",
        samples=samples,
        test=run_test,
        ledger=ledger,
    )
    second_by_id = {record.sample_id: record for record in second}
    assert second_by_id["s0"].status == "ok"
    assert second_by_id["s1"].status == "ok"
    assert second_by_id["s2"].status == "ok"
    assert second_by_id["s0"].model_dump() == first_by_id["s0"].model_dump()
    assert second_by_id["s1"].prediction == {"answer": "1"}
    assert second_by_id["s2"].prediction == {"answer": "2"}
    assert s0_result_path.read_bytes() == s0_bytes

    assert len(mock.submitted) == 2
    second_submission = runner.submissions[1]
    assert second_submission.array is True
    assert second_submission.sample_ids == ("s1", "s2")
    second_script = mock.submitted[1][2]
    assert "#SBATCH --array=0-1%2" in second_script
    assert "EVALKIT_SAMPLE_IDS=s1,s2" in second_script
    assert "s0" not in second_script
    assert second_submission.script_path != first_submission.script_path
    assert {
        record.sample_id: record.status
        for record in ledger.load_executions("recover-run")
    } == {"s0": "ok", "s1": "ok", "s2": "ok"}
    assert test_ref.digest.startswith("sha256:")


def test_core_ast_gate_has_no_slurm_tokens() -> None:
    core_dir = Path(__file__).resolve().parents[2] / "core"
    forbidden = re.compile(r"runtime_slurm|sbatch|squeue|scancel")

    def scan(source: str, filename: str) -> list[str]:
        tree = ast.parse(source, filename=filename)
        findings: list[str] = []
        for node in ast.walk(tree):
            values: list[str] = []
            if isinstance(node, ast.Import):
                values.extend(alias.name for alias in node.names)
            elif isinstance(node, ast.ImportFrom):
                if node.module:
                    values.append(node.module)
                values.extend(alias.name for alias in node.names)
            elif isinstance(node, ast.Name):
                values.append(node.id)
            elif isinstance(node, ast.Attribute):
                values.append(node.attr)
            elif isinstance(node, ast.Constant) and isinstance(node.value, str):
                values.append(node.value)
            elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                values.append(node.name)
            for value in values:
                if forbidden.search(value):
                    findings.append(f"{filename}:{getattr(node, 'lineno', '?')}: {value!r}")
        return findings

    core_files = sorted(core_dir.rglob("*.py"))
    assert core_files
    findings: list[str] = []
    for path in core_files:
        findings.extend(
            scan(
                path.read_text(encoding="utf-8"),
                str(path.relative_to(core_dir)),
            )
        )
    assert findings == []
    bad_findings = scan(
        "import runtime_slurm\njob = sbatch()\nstate = squeue()\nscancel(1)\n",
        "bad_fixture.py",
    )
    assert any("runtime_slurm" in item for item in bad_findings)
    assert any("sbatch" in item for item in bad_findings)
    assert any("squeue" in item for item in bad_findings)
    assert any("scancel" in item for item in bad_findings)

    plugin_dir = Path(__file__).resolve().parents[2] / "plugins"
    for path in sorted(plugin_dir.rglob("*.py")):
        source = path.read_text(encoding="utf-8")
        assert "runtime_slurm" not in source, path
