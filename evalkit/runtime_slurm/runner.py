"""SlurmRunner implementing the core Runner contract plus job state transitions."""

from __future__ import annotations

import json
import re
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from evalkit.core import (
    ArtifactRef,
    ComponentRecord,
    ComponentRegistry,
    ExecutionRecord,
    SchemaError,
)
from evalkit.core.hashing import canonical_json, sha256_obj
from evalkit.core.registry import resolve_component
from evalkit.core.runner import (
    Runner,
    normalize_samples,
)
from evalkit.core.contracts import Sample

from .client import (
    SlurmCLI,
    SubprocessSlurmClient,
)
from .config import SlurmConfig
from .script import (
    default_log_dir,
    generate_sbatch_script,
    write_sbatch_script,
)

_SAFE_NAME_RE = re.compile(r"[^A-Za-z0-9_.-]+")
_PENDING_STATES = {"PENDING", "RUNNING", "SUBMITTED", "COMPLETING", "CONFIGURING"}
_TERMINAL_STATES = {"COMPLETED", "FAILED", "TIMEOUT", "CANCELLED"}
_STATE_ALIASES = {
    "PD": "PENDING",
    "PENDING": "PENDING",
    "R": "RUNNING",
    "RUNNING": "RUNNING",
    "CG": "RUNNING",
    "COMPLETING": "RUNNING",
    "CF": "RUNNING",
    "CONFIGURING": "RUNNING",
    "CD": "COMPLETED",
    "COMPLETED": "COMPLETED",
    "F": "FAILED",
    "FAILED": "FAILED",
    "NF": "FAILED",
    "NODE_FAIL": "FAILED",
    "OOM": "FAILED",
    "OUT_OF_MEMORY": "FAILED",
    "BF": "FAILED",
    "BOOT_FAIL": "FAILED",
    "TO": "TIMEOUT",
    "TIMEOUT": "TIMEOUT",
    "DEADLINE": "TIMEOUT",
    "CA": "CANCELLED",
    "CANCELLED": "CANCELLED",
    "CANCELLED+": "CANCELLED",
    "STOPPED": "CANCELLED",
}


def _safe_name(value: str) -> str:
    cleaned = _SAFE_NAME_RE.sub("_", value).strip("._")
    return cleaned or "item"


def _normalize_state(value: Any) -> str:
    if value is None:
        return "UNKNOWN"
    raw = str(value).strip().upper()
    return _STATE_ALIASES.get(raw, raw or "UNKNOWN")


def _aggregate_states(states: Sequence[str]) -> str:
    normalized = [_normalize_state(state) for state in states if state is not None]
    if not normalized:
        return "UNKNOWN"
    if all(state == "COMPLETED" for state in normalized):
        return "COMPLETED"
    if all(state == "CANCELLED" for state in normalized):
        return "CANCELLED"
    if all(state in ("FAILED", "TIMEOUT") for state in normalized):
        return "TIMEOUT" if any(state == "TIMEOUT" for state in normalized) else "FAILED"
    if any(state == "RUNNING" for state in normalized):
        return "RUNNING"
    if all(state in _PENDING_STATES for state in normalized):
        return "PENDING"
    if any(state == "TIMEOUT" for state in normalized):
        return "TIMEOUT"
    if any(state == "FAILED" for state in normalized):
        return "FAILED"
    if any(state == "CANCELLED" for state in normalized):
        return "CANCELLED"
    return normalized[0]


def _is_terminal_state(state: str) -> bool:
    return _normalize_state(state) in _TERMINAL_STATES


@dataclass(frozen=True)
class SlurmTask:
    index: int
    sample_id: str
    test_ref: ArtifactRef
    result_path: Path
    trace_path: Path | None = None

    @property
    def idempotency_key(self) -> tuple[str, str, str]:
        return (self.sample_id, self.test_ref.digest)


@dataclass
class SlurmSubmission:
    job_id: str
    run_id: str
    script_path: Path
    array: bool
    tasks: tuple[SlurmTask, ...]
    dry_run: bool = False
    state: str = "SUBMITTED"
    task_states: dict[int, str] = field(default_factory=dict)
    config_summary: dict[str, Any] = field(default_factory=dict)

    @property
    def task_count(self) -> int:
        return len(self.tasks)

    @property
    def task_indices(self) -> tuple[int, ...]:
        return tuple(task.index for task in self.tasks)

    @property
    def sample_ids(self) -> tuple[str, ...]:
        return tuple(task.sample_id for task in self.tasks)

    @property
    def test_ref(self) -> ArtifactRef | None:
        if not self.tasks:
            return None
        return self.tasks[0].test_ref


class SlurmRunner(Runner):
    """Slurm job runner with a mockable CLI boundary and dry-run support."""

    runtime_name = "slurm"  # type: ignore[assignment]

    def __init__(
        self,
        config: SlurmConfig | Mapping[str, Any] | None = None,
        client: SlurmCLI | None = None,
        *,
        cli: SlurmCLI | None = None,
        slurm_client: SlurmCLI | None = None,
        ledger: Any = None,
        workdir: str | Path | None = None,
        dry_run: bool = False,
        command: Sequence[str] | str | None = None,
        environment: Mapping[str, str] | None = None,
        env: Mapping[str, str] | None = None,
        trace_dir: str | Path | None = None,
        poll_interval_s: float = 0.05,
        wait_timeout_s: float | None = 30.0,
        timeout_s: float | None = None,
    ) -> None:
        supplied_clients = [
            candidate
            for candidate in (client, cli, slurm_client)
            if candidate is not None
        ]
        if len(supplied_clients) > 1:
            raise SchemaError("Provide only one of client, cli, or slurm_client")
        selected_client = supplied_clients[0] if supplied_clients else None
        if config is None:
            resolved_config = SlurmConfig()
        else:
            resolved_config = SlurmConfig.from_mapping(config)
        if environment is not None and env is not None and dict(environment) != dict(env):
            raise SchemaError("environment and env disagree")
        if (
            isinstance(poll_interval_s, bool)
            or not isinstance(poll_interval_s, (int, float))
            or poll_interval_s < 0
        ):
            raise SchemaError("poll_interval_s must be a non-negative number")
        if wait_timeout_s is not None and (
            isinstance(wait_timeout_s, bool)
            or not isinstance(wait_timeout_s, (int, float))
            or wait_timeout_s < 0
        ):
            raise SchemaError("wait_timeout_s must be a non-negative number or None")
        super().__init__(concurrency=1, timeout_s=timeout_s, trace_dir=trace_dir)
        self.config = resolved_config
        self.client: SlurmCLI = (
            selected_client
            if selected_client is not None
            else SubprocessSlurmClient(timeout_s=30.0)
        )
        self.ledger = ledger
        self.workdir = Path(workdir) if workdir is not None else Path(resolved_config.workdir)
        self.dry_run = bool(dry_run)
        self.command = command
        self.environment = dict(environment if environment is not None else (env or {}))
        self.poll_interval_s = float(poll_interval_s)
        self.wait_timeout_s = (
            float(wait_timeout_s) if wait_timeout_s is not None else None
        )
        self.submissions: list[SlurmSubmission] = []
        self.jobs: dict[str, SlurmSubmission] = {}
        self.last_script_path: Path | None = None
        self.last_submission: SlurmSubmission | None = None

    @property
    def runtime_config_digest(self) -> str:
        return sha256_obj(
            {
                "runtime_name": "slurm",
                "slurm_config": self.config.summary(),
            }
        )

    @property
    def config_summary(self) -> dict[str, Any]:
        return self.config.summary()

    @property
    def config_digest(self) -> str:
        return self.config.config_digest()

    def summary(self) -> dict[str, Any]:
        return self.config.summary()

    def workspace(
        self,
        run_id: str,
        *,
        ledger: Any = None,
    ) -> Path:
        active_ledger = ledger if ledger is not None else self.ledger
        if active_ledger is not None:
            return active_ledger.run_dir(run_id) / "slurm"
        return self.workdir / ".evalkit" / "slurm" / _safe_name(run_id)

    def _result_path(self, run_id: str, sample_id: str, *, ledger: Any = None) -> Path:
        return (
            self.workspace(run_id, ledger=ledger)
            / "results"
            / f"{_safe_name(sample_id)}.json"
        )

    def task_result_path(
        self,
        run_id: str,
        sample_id: str,
        *,
        ledger: Any = None,
    ) -> Path:
        return self._result_path(run_id, sample_id, ledger=ledger)

    def write_task_result(
        self,
        run_id: str,
        sample_id: str,
        *,
        status: str = "ok",
        prediction: Mapping[str, Any] | None = None,
        error: Mapping[str, Any] | None = None,
        trace_ref: str | None = None,
        usage: Mapping[str, float] | None = None,
        latency_ms: float | None = None,
        ledger: Any = None,
    ) -> Path:
        path = self._result_path(run_id, sample_id, ledger=ledger)
        path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "status": status,
            "prediction": dict(prediction or {}),
            "error": dict(error) if error is not None else None,
            "trace_ref": trace_ref,
            "usage": dict(usage or {}),
            "latency_ms": latency_ms,
        }
        path.write_text(canonical_json(payload) + "\n", encoding="utf-8")
        return path

    def _write_workspace_metadata(
        self,
        submission: SlurmSubmission,
        *,
        samples: Sequence[Sample] | None = None,
    ) -> None:
        workspace = submission.script_path.parent
        if workspace.name == "scripts":
            workspace = workspace.parent
        workspace.mkdir(parents=True, exist_ok=True)
        config_path = workspace / "slurm-config.json"
        config_payload = {
            "summary": self.config.summary(),
            "digest": self.config.config_digest(),
        }
        config_path.write_text(canonical_json(config_payload) + "\n", encoding="utf-8")
        plan_payload = {
            "run_id": submission.run_id,
            "config_digest": self.config.config_digest(),
            "array": submission.array,
            "tasks": [
                {
                    "index": task.index,
                    "sample_id": task.sample_id,
                    "test_ref": task.test_ref.model_dump(mode="json"),
                    "result_path": str(task.result_path),
                    "trace_path": str(task.trace_path) if task.trace_path else None,
                    "idempotency_key": {
                        "run_id": submission.run_id,
                        "sample_id": task.sample_id,
                        "test_digest": task.test_ref.digest,
                    },
                }
                for task in submission.tasks
            ],
        }
        if samples is not None:
            plan_payload["samples"] = [
                sample.model_dump(mode="json") for sample in samples
            ]
        plan_path = workspace / f"plan-{submission.job_id}.json"
        plan_path.write_text(canonical_json(plan_payload) + "\n", encoding="utf-8")

    def render_script(
        self,
        run_id: str,
        *,
        task_count: int = 1,
        array: bool | None = None,
        command: Sequence[str] | str | None = None,
        environment: Mapping[str, str] | None = None,
        log_dir: str | Path | None = None,
        job_name: str | None = None,
        sample_ids: Sequence[str] | None = None,
        test_digest: str | None = None,
    ) -> str:
        return generate_sbatch_script(
            self.config,
            run_id=run_id,
            task_count=task_count,
            array=array,
            command=command if command is not None else self.command,
            environment=environment if environment is not None else self.environment,
            log_dir=log_dir,
            job_name=job_name,
            sample_ids=sample_ids,
            test_digest=test_digest,
        )

    def prepare_script(
        self,
        run_id: str,
        *,
        task_count: int = 1,
        array: bool | None = None,
        command: Sequence[str] | str | None = None,
        environment: Mapping[str, str] | None = None,
        ledger: Any = None,
        log_dir: str | Path | None = None,
        job_name: str | None = None,
        sample_ids: Sequence[str] | None = None,
        test_digest: str | None = None,
    ) -> Path:
        workspace = self.workspace(run_id, ledger=ledger)
        array_mode = (task_count > 1) if array is None else array
        filename = f"{_safe_name(run_id)}.{'array' if array_mode else 'single'}.sbatch"
        script_path = workspace / "scripts" / filename
        script = self.render_script(
            run_id,
            task_count=task_count,
            array=array,
            command=command,
            environment=environment,
            log_dir=log_dir if log_dir is not None else workspace / "logs",
            job_name=job_name,
            sample_ids=sample_ids,
            test_digest=test_digest,
        )
        write_sbatch_script(script_path, script)
        self.last_script_path = script_path
        return script_path

    def _client_sbatch(self, script_path: Path) -> str:
        client = self.client
        if hasattr(client, "sbatch") and callable(getattr(client, "sbatch")):
            result = client.sbatch(script_path)
        elif hasattr(client, "submit") and callable(getattr(client, "submit")):
            result = client.submit(script_path)
        else:
            raise SchemaError("SlurmCLI must provide sbatch() or submit()")
        if result is None or not str(result).strip():
            raise SchemaError("SlurmCLI submit returned an empty job id")
        return str(result).strip()

    def _client_scancel(self, job_id: str) -> None:
        client = self.client
        if hasattr(client, "scancel") and callable(getattr(client, "scancel")):
            client.scancel(job_id)
            return
        if hasattr(client, "cancel") and callable(getattr(client, "cancel")):
            client.cancel(job_id)
            return
        raise SchemaError("SlurmCLI must provide scancel() or cancel()")

    def _query_raw_states(self, job_id: str) -> Any:
        client = self.client
        for name in ("squeue", "query"):
            method = getattr(client, name, None)
            if callable(method):
                try:
                    return method([job_id])
                except TypeError:
                    return method(job_id)
        for name in ("status", "job_status", "get_status"):
            method = getattr(client, name, None)
            if callable(method):
                return method(job_id)
        raise SchemaError(
            "SlurmCLI must provide squeue(), query(), or status()"
        )

    def _states_from_raw(
        self,
        raw: Any,
        job_id: str,
        submission: SlurmSubmission | None,
    ) -> dict[int, str]:
        tasks = submission.tasks if submission is not None else ()
        if isinstance(raw, str):
            state = _normalize_state(raw)
            return {task.index: state for task in tasks}
        if isinstance(raw, Mapping):
            normalized = {
                str(key): _normalize_state(value) if isinstance(value, str) else _normalize_state(value)
                for key, value in raw.items()
            }
            # Direct job id key: applies to all tasks.
            if job_id in normalized and not any(
                key.startswith(f"{job_id}_") for key in normalized
            ):
                state = normalized[job_id]
                return {task.index: state for task in tasks}
            result: dict[int, str] = {}
            for task in tasks:
                candidates = (
                    f"{job_id}_{task.index}",
                    f"{job_id}[{task.index}]",
                    str(task.index),
                )
                for candidate in candidates:
                    if candidate in normalized:
                        result[task.index] = normalized[candidate]
                        break
                else:
                    if len(tasks) == 1 and len(normalized) == 1:
                        result[task.index] = next(iter(normalized.values()))
                    elif not tasks and job_id in normalized:
                        result[task.index] = normalized[job_id]
            if result:
                return result
            if tasks:
                if len(tasks) == 1 and len(normalized) >= 1:
                    return {tasks[0].index: next(iter(normalized.values()))}
                shared = normalized.get(job_id)
                if shared is not None:
                    return {task.index: shared for task in tasks}
            return {}
        if isinstance(raw, Sequence) and not isinstance(raw, (str, bytes)):
            states = [_normalize_state(item) for item in raw]
            if tasks:
                return {
                    task.index: states[position] if position < len(states) else "UNKNOWN"
                    for position, task in enumerate(tasks)
                }
            if len(states) == 1:
                return {0: states[0]}
        return {}

    def _query_task_states(self, submission: SlurmSubmission) -> dict[int, str]:
        raw = self._query_raw_states(submission.job_id)
        states = self._states_from_raw(raw, submission.job_id, submission)
        if not states:
            for task in submission.tasks:
                cached = submission.task_states.get(task.index)
                states[task.index] = cached or submission.state
        submission.task_states.update(states)
        return states

    def submit(
        self,
        script: str | Path | None = None,
        *,
        run_id: str | None = None,
        samples: Sequence[Sample | Mapping[str, Any]] | None = None,
        sample_ids: Sequence[str] | None = None,
        task_indices: Sequence[int] | None = None,
        test_ref: ArtifactRef | None = None,
        test: Callable[..., Any] | ComponentRecord | ArtifactRef | None = None,
        array: bool | None = None,
        job_array: bool | None = None,
        task_count: int | None = None,
        command: Sequence[str] | str | None = None,
        environment: Mapping[str, str] | None = None,
        env: Mapping[str, str] | None = None,
        ledger: Any = None,
        dry_run: bool | None = None,
        job_name: str | None = None,
        log_dir: str | Path | None = None,
        registry: ComponentRegistry | None = None,
    ) -> str:
        if job_array is not None:
            if array is not None and bool(array) != bool(job_array):
                raise SchemaError("array and job_array disagree")
            array = bool(job_array)
        if environment is not None and env is not None and dict(environment) != dict(env):
            raise SchemaError("environment and env disagree")
        supplied_env = (
            dict(environment)
            if environment is not None
            else dict(env or {})
        )
        if test is not None and test_ref is not None:
            raise SchemaError("Provide either test or test_ref, not both")
        if test is not None:
            test_record = resolve_component(
                test,
                expected_kind="test",
                registry=registry,
            )
            resolved_test_ref = test_record.ref
        else:
            resolved_test_ref = test_ref
        normalized_samples: list[Sample] | None = None
        if samples is not None:
            normalized_samples = normalize_samples(samples)
            ids = [sample.sample_id for sample in normalized_samples]
            if sample_ids is not None and list(sample_ids) != ids:
                raise SchemaError("samples and sample_ids disagree")
        else:
            ids = list(sample_ids) if sample_ids is not None else None
        if task_count is None:
            task_count = len(ids) if ids is not None else 1
        if isinstance(task_count, bool) or not isinstance(task_count, int) or task_count < 1:
            raise SchemaError("task_count must be a positive integer")
        if ids is None:
            ids = [f"{run_id or 'slurm'}-task-{index}" for index in range(task_count)]
        if len(ids) != task_count:
            raise SchemaError("task_count must equal the number of sample_ids")
        if task_indices is not None:
            indices = [int(index) for index in task_indices]
            if len(indices) != len(ids):
                raise SchemaError("task_indices must match sample_ids length")
        else:
            indices = list(range(len(ids)))
        effective_run_id = run_id
        if effective_run_id is None:
            if isinstance(script, (str, Path)):
                effective_run_id = Path(str(script)).stem or "slurm-run"
            else:
                effective_run_id = "slurm-run"
        workspace = self.workspace(effective_run_id, ledger=ledger)
        if resolved_test_ref is None:
            resolved_test_ref = ArtifactRef(
                artifact_id="slurm_job",
                version="1.0.0",
                digest=sha256_obj(
                    {
                        "run_id": effective_run_id,
                        "sample_ids": list(ids),
                    }
                ),
            )
        tasks = tuple(
            SlurmTask(
                index=index,
                sample_id=sample_id,
                test_ref=resolved_test_ref,
                result_path=workspace
                / "results"
                / f"{_safe_name(sample_id)}.json",
                trace_path=workspace
                / "traces"
                / f"{_safe_name(sample_id)}.jsonl",
            )
            for index, sample_id in zip(indices, ids)
        )

        # Resolve script input: existing path, inline content, or newly rendered.
        if script is None:
            array_mode = (len(tasks) > 1) if array is None else bool(array)
            script_path = workspace / "scripts" / (
                f"{_safe_name(effective_run_id)}."
                f"{'array' if array_mode else 'single'}."
                f"{sha256_obj({'tasks': ids, 'array': array_mode})[7:15]}.sbatch"
            )
            rendered = self.render_script(
                effective_run_id,
                task_count=len(tasks),
                array=array_mode,
                command=command,
                environment=supplied_env or None,
                log_dir=log_dir if log_dir is not None else workspace / "logs",
                job_name=job_name,
                sample_ids=ids,
                test_digest=resolved_test_ref.digest,
            )
            write_sbatch_script(script_path, rendered)
        elif isinstance(script, str) and ("\n" in script or script.startswith("#!")):
            script_path = workspace / "scripts" / f"{_safe_name(effective_run_id)}.inline.sbatch"
            write_sbatch_script(script_path, script if script.endswith("\n") else script + "\n")
        else:
            script_path = Path(str(script))
            if not script_path.is_file():
                raise SchemaError(f"sbatch script does not exist: {script_path}")
        script_text = script_path.read_text(encoding="utf-8")
        if array is None:
            array_mode = "#SBATCH --array" in script_text or len(tasks) > 1
        else:
            array_mode = bool(array)
        submission = SlurmSubmission(
            job_id="",
            run_id=effective_run_id,
            script_path=script_path,
            array=array_mode,
            tasks=tasks,
            dry_run=self.dry_run if dry_run is None else bool(dry_run),
            state="DRY_RUN" if (self.dry_run if dry_run is None else bool(dry_run)) else "SUBMITTED",
            config_summary=self.config.summary(),
        )
        if submission.dry_run:
            digest = sha256_obj(
                {
                    "run_id": effective_run_id,
                    "script": str(script_path),
                    "tasks": ids,
                    "config_digest": self.config.config_digest(),
                }
            )
            submission.job_id = f"dryrun-{digest[7:19]}"
        else:
            if not script_path.is_file():
                raise SchemaError(f"sbatch script does not exist: {script_path}")
            submission.job_id = self._client_sbatch(script_path)
        self.submissions.append(submission)
        self.jobs[submission.job_id] = submission
        self.last_submission = submission
        self.last_script_path = script_path
        self._write_workspace_metadata(
            submission,
            samples=normalized_samples,
        )
        return submission.job_id

    def status(self, job_id: str) -> str:
        submission = self.jobs.get(job_id)
        if submission is not None and submission.dry_run:
            return submission.state
        if submission is not None and submission.state == "CANCELLED":
            return "CANCELLED"
        if submission is None:
            raised = SchemaError(f"Unknown Slurm job id: {job_id!r}")
            # Allow direct status queries for an externally submitted job id.
            try:
                raw = self._query_raw_states(job_id)
            except Exception:
                raise raised
            states = self._states_from_raw(raw, job_id, None)
            if not states:
                if isinstance(raw, str):
                    return _normalize_state(raw)
                return "UNKNOWN"
            return _aggregate_states(list(states.values()))
        states = self._query_task_states(submission)
        aggregate = _aggregate_states(list(states.values())) if states else "UNKNOWN"
        submission.state = aggregate
        return aggregate

    def _read_result_record(
        self,
        payload: Any,
        *,
        run_id: str,
        task: SlurmTask,
    ) -> ExecutionRecord:
        if isinstance(payload, Mapping) and {
            "run_id",
            "sample_id",
            "test_ref",
            "status",
        } <= set(payload.keys()):
            record = ExecutionRecord.model_validate(payload)
            if record.run_id != run_id or record.sample_id != task.sample_id:
                raise SchemaError(
                    "Task result ExecutionRecord does not match its submission task"
                )
            return record
        if not isinstance(payload, Mapping):
            raise SchemaError("Task result file must contain a JSON object")
        status = str(payload.get("status", "ok"))
        return ExecutionRecord(
            run_id=run_id,
            sample_id=task.sample_id,
            test_ref=task.test_ref,
            status=status,
            prediction=dict(payload.get("prediction") or {}),
            trace_ref=payload.get("trace_ref"),
            usage=dict(payload.get("usage") or {}),
            latency_ms=payload.get("latency_ms"),
            error=(
                dict(payload["error"])
                if isinstance(payload.get("error"), Mapping)
                else payload.get("error")
            ),
        )

    def _missing_result_record(
        self,
        *,
        run_id: str,
        task: SlurmTask,
        state: str,
    ) -> ExecutionRecord:
        normalized = _normalize_state(state)
        if normalized == "TIMEOUT":
            status = "timeout"
            error = {
                "type": "SlurmTimeout",
                "message": "Slurm array task timed out before producing a result",
            }
        elif normalized == "CANCELLED":
            status = "failed"
            error = {
                "type": "SlurmCancelled",
                "message": "Slurm task was cancelled before producing a result",
            }
        elif normalized == "FAILED":
            status = "failed"
            error = {
                "type": "SlurmTaskFailed",
                "message": "Slurm task failed without a persisted result",
            }
        elif normalized == "COMPLETED":
            status = "failed"
            error = {
                "type": "SlurmTaskResultMissing",
                "message": "Slurm task completed but no result file was collected",
            }
        else:
            status = "failed"
            error = {
                "type": "SlurmTaskIncomplete",
                "message": f"Slurm task is not complete (state={normalized})",
            }
        return ExecutionRecord(
            run_id=run_id,
            sample_id=task.sample_id,
            test_ref=task.test_ref,
            status=status,
            prediction={},
            error=error,
        )

    def collect(
        self,
        job_id: str | None = None,
        *,
        run_id: str | None = None,
        ledger: Any = None,
        samples: Sequence[Sample | Mapping[str, Any]] | None = None,
        test_ref: ArtifactRef | None = None,
    ) -> list[ExecutionRecord]:
        submission: SlurmSubmission | None = None
        if job_id is not None:
            submission = self.jobs.get(job_id)
            if submission is None:
                raise SchemaError(f"Unknown Slurm job id: {job_id!r}")
        elif run_id is not None:
            candidates = [
                candidate
                for candidate in self.submissions
                if candidate.run_id == run_id
            ]
            if candidates:
                submission = candidates[-1]
        if submission is None:
            raise SchemaError("collect requires a known job_id or run_id")
        active_ledger = ledger if ledger is not None else self.ledger
        resolved_run_id = submission.run_id
        tasks = submission.tasks
        if not tasks and samples is not None:
            normalized = normalize_samples(samples)
            resolved_test_ref = test_ref or submission.test_ref
            if resolved_test_ref is None:
                raise SchemaError("collect requires test_ref for ad-hoc tasks")
            workspace = self.workspace(resolved_run_id, ledger=active_ledger)
            tasks = tuple(
                SlurmTask(
                    index=index,
                    sample_id=sample.sample_id,
                    test_ref=resolved_test_ref,
                    result_path=workspace
                    / "results"
                    / f"{_safe_name(sample.sample_id)}.json",
                )
                for index, sample in enumerate(normalized)
            )
            submission.tasks = tasks
        if not tasks:
            return []
        if submission.dry_run:
            task_states = {task.index: "DRY_RUN" for task in tasks}
        else:
            task_states = self._query_task_states(submission)

        existing_ok: dict[tuple[str, str, str], ExecutionRecord] = {}
        if active_ledger is not None:
            for existing in active_ledger.load_executions(resolved_run_id):
                if existing.status == "ok":
                    key = (
                        existing.run_id,
                        existing.sample_id,
                        existing.test_ref.digest,
                    )
                    existing_ok[key] = existing

        records: list[ExecutionRecord] = []
        for task in tasks:
            key = (resolved_run_id, task.sample_id, task.test_ref.digest)
            state = task_states.get(task.index, submission.state)
            if (
                not submission.dry_run
                and _normalize_state(state) in _PENDING_STATES
                and not task.result_path.is_file()
            ):
                continue
            try:
                if task.result_path.is_file():
                    payload = json.loads(task.result_path.read_text(encoding="utf-8"))
                    record = self._read_result_record(
                        payload,
                        run_id=resolved_run_id,
                        task=task,
                    )
                else:
                    record = self._missing_result_record(
                        run_id=resolved_run_id,
                        task=task,
                        state=state,
                    )
            except (OSError, json.JSONDecodeError, ValueError, SchemaError) as exc:
                record = ExecutionRecord(
                    run_id=resolved_run_id,
                    sample_id=task.sample_id,
                    test_ref=task.test_ref,
                    status="failed",
                    prediction={},
                    error={
                        "type": "SlurmResultReadError",
                        "message": str(exc),
                    },
                )
            if key in existing_ok:
                record = existing_ok[key]
            elif active_ledger is not None and record.status == "ok":
                active_ledger.upsert_execution(record)
                existing_ok[key] = record
            elif active_ledger is not None:
                active_ledger.upsert_execution(record)
            records.append(record)
            task_states[task.index] = _normalize_state(state)
        submission.task_states.update(task_states)
        return records

    def cancel(self, job_id: str) -> None:
        submission = self.jobs.get(job_id)
        if submission is not None and submission.dry_run:
            submission.state = "CANCELLED"
            submission.task_states = {
                task.index: "CANCELLED" for task in submission.tasks
            }
            return
        self._client_scancel(job_id)
        if submission is not None:
            submission.state = "CANCELLED"
            submission.task_states = {
                task.index: "CANCELLED" for task in submission.tasks
            }

    def _dry_run_record(
        self,
        *,
        run_id: str,
        sample: Sample,
        test_ref: ArtifactRef,
        script_path: Path,
    ) -> ExecutionRecord:
        return ExecutionRecord(
            run_id=run_id,
            sample_id=sample.sample_id,
            test_ref=test_ref,
            status="failed",
            prediction={},
            error={
                "type": "DryRun",
                "message": (
                    "Slurm dry-run generated the job script and manifest without "
                    f"calling sbatch ({script_path})"
                ),
            },
        )

    def run(
        self,
        *,
        run_id: str,
        samples: Sequence[Sample | Mapping[str, Any]],
        test: Callable[..., Any] | ComponentRecord | ArtifactRef,
        target: Any = None,
        ledger: Any = None,
        timeout_s: float | None = None,
        timeout: float | None = None,
        strict_lock: bool = False,
        registry: ComponentRegistry | None = None,
        dry_run: bool | None = None,
    ) -> list[ExecutionRecord]:
        if not isinstance(run_id, str) or not run_id:
            raise SchemaError("run_id must be a non-empty string")
        test_record = resolve_component(
            test,
            expected_kind="test",
            registry=registry,
            strict_lock=strict_lock,
        )
        normalized_samples = normalize_samples(samples)
        active_ledger = ledger if ledger is not None else self.ledger
        existing_ok: dict[tuple[str, str, str], ExecutionRecord] = {}
        if active_ledger is not None:
            for record in active_ledger.load_executions(
                run_id,
                strict_lock=strict_lock,
            ):
                if record.status == "ok":
                    key = (record.run_id, record.sample_id, record.test_ref.digest)
                    if (
                        record.run_id == run_id
                        and record.test_ref.digest == test_record.ref.digest
                    ):
                        existing_ok[key] = record
        records: list[ExecutionRecord | None] = [None] * len(normalized_samples)
        pending: list[tuple[int, Sample]] = []
        for index, sample in enumerate(normalized_samples):
            key = (run_id, sample.sample_id, test_record.ref.digest)
            reuse = existing_ok.get(key)
            if reuse is not None:
                records[index] = reuse
                continue
            pending.append((index, sample))
        if not pending:
            return [record for record in records if record is not None]
        effective_dry_run = self.dry_run if dry_run is None else bool(dry_run)
        workspace = self.workspace(run_id, ledger=active_ledger)
        pending_digest = sha256_obj(
            {
                "run_id": run_id,
                "sample_ids": [sample.sample_id for _, sample in pending],
                "test_digest": test_record.ref.digest,
            }
        )[7:15]
        script_path = workspace / "scripts" / (
            f"{_safe_name(run_id)}.{'array' if len(pending) > 1 else 'single'}."
            f"{pending_digest}.sbatch"
        )
        rendered = self.render_script(
            run_id,
            task_count=len(pending),
            array=len(pending) > 1,
            log_dir=workspace / "logs",
            sample_ids=[sample.sample_id for _, sample in pending],
            test_digest=test_record.ref.digest,
        )
        write_sbatch_script(script_path, rendered)
        self.last_script_path = script_path
        plan_payload = {
            "run_id": run_id,
            "test_ref": test_record.ref.model_dump(mode="json"),
            "array": len(pending) > 1,
            "config_digest": self.config.config_digest(),
            "tasks": [
                {
                    "index": task_index,
                    "sample_index": sample_index,
                    "sample_id": sample.sample_id,
                    "sample": sample.model_dump(mode="json"),
                    "result_path": str(
                        self._result_path(
                            run_id,
                            sample.sample_id,
                            ledger=active_ledger,
                        )
                    ),
                    "idempotency_key": {
                        "run_id": run_id,
                        "sample_id": sample.sample_id,
                        "test_digest": test_record.ref.digest,
                    },
                }
                for task_index, (sample_index, sample) in enumerate(pending)
            ],
        }
        plan_path = workspace / f"plan-{effective_run_id_slug(run_id)}.json"
        plan_path.parent.mkdir(parents=True, exist_ok=True)
        plan_path.write_text(canonical_json(plan_payload) + "\n", encoding="utf-8")
        config_path = workspace / "slurm-config.json"
        config_path.write_text(
            canonical_json(
                {
                    "summary": self.config.summary(),
                    "digest": self.config.config_digest(),
                }
            )
            + "\n",
            encoding="utf-8",
        )
        if effective_dry_run:
            job_id = self.submit(
                script_path,
                run_id=run_id,
                sample_ids=[sample.sample_id for _, sample in pending],
                test_ref=test_record.ref,
                array=len(pending) > 1,
                dry_run=True,
                ledger=active_ledger,
            )
            for pending_index, (sample_index, sample) in enumerate(pending):
                record = self._dry_run_record(
                    run_id=run_id,
                    sample=sample,
                    test_ref=test_record.ref,
                    script_path=script_path,
                )
                records[sample_index] = record
                if active_ledger is not None:
                    active_ledger.upsert_execution(record)
            return [record for record in records if record is not None]

        job_id = self.submit(
            script_path,
            run_id=run_id,
            sample_ids=[sample.sample_id for _, sample in pending],
            test_ref=test_record.ref,
            array=len(pending) > 1,
            ledger=active_ledger,
        )
        stopped = time.monotonic()
        terminal_state = "UNKNOWN"
        while True:
            terminal_state = self.status(job_id)
            if _is_terminal_state(terminal_state):
                break
            if self.wait_timeout_s is not None and (
                time.monotonic() - stopped >= self.wait_timeout_s
            ):
                break
            if self.poll_interval_s > 0:
                time.sleep(self.poll_interval_s)
        collected = self.collect(job_id, ledger=active_ledger)
        by_sample = {record.sample_id: record for record in collected}
        for sample_index, sample in pending:
            record = by_sample.get(sample.sample_id)
            if record is None:
                record = self._missing_result_record(
                    run_id=run_id,
                    task=SlurmTask(
                        index=sample_index,
                        sample_id=sample.sample_id,
                        test_ref=test_record.ref,
                        result_path=self._result_path(
                            run_id,
                            sample.sample_id,
                            ledger=active_ledger,
                        ),
                    ),
                    state=terminal_state,
                )
                if active_ledger is not None:
                    active_ledger.upsert_execution(record)
            records[sample_index] = record
        return [record for record in records if record is not None]

    def _dispatch(
        self,
        pending: Sequence[tuple[int, Sample, Path | None]],
        *,
        test_fn: Callable[..., Any],
        target: Any,
        timeout_s: float | None,
        on_result: Callable[[int, Any], None],
    ) -> None:
        raise SchemaError(
            "SlurmRunner uses submit/status/collect rather than local dispatch"
        )


def effective_run_id_slug(run_id: str) -> str:
    return _safe_name(run_id)


__all__ = [
    "SlurmRunner",
    "SlurmSubmission",
    "SlurmTask",
]
