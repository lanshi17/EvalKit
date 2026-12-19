"""Deterministic sbatch script generation."""

from __future__ import annotations

import re
import shlex
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from evalkit.core.errors import SchemaError

from .config import SlurmConfig

_ENV_NAME_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
_NO_CONTROL = ("\n", "\r", "\x00")


def _safe_name(value: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9_.-]+", "_", value).strip("._")
    return cleaned or "run"


def _validate_single_line(value: str, label: str) -> str:
    if not isinstance(value, str) or not value:
        raise SchemaError(f"{label} must be a non-empty string")
    if any(token in value for token in _NO_CONTROL):
        raise SchemaError(f"{label} must not contain control characters")
    return value


def default_log_dir(config: SlurmConfig, run_id: str) -> Path:
    return Path(config.workdir) / ".evalkit" / "slurm" / _safe_name(run_id) / "logs"


def _environment_lines(
    *,
    run_id: str,
    log_dir: str,
    environment: Mapping[str, str] | None,
    sample_ids: Sequence[str] | None,
    test_digest: str | None,
) -> list[str]:
    values: dict[str, str] = {
        "EVALKIT_RUN_ID": run_id,
        "EVALKIT_LOG_DIR": log_dir,
        "EVALKIT_IDEMPOTENCY_MODE": "resume",
    }
    if test_digest is not None:
        values["EVALKIT_TEST_DIGEST"] = _validate_single_line(
            test_digest,
            "test_digest",
        )
    if sample_ids is not None:
        values["EVALKIT_SAMPLE_IDS"] = ",".join(
            _validate_single_line(str(sample_id), "sample_id")
            for sample_id in sample_ids
        )
    if environment is not None:
        if not isinstance(environment, Mapping):
            raise SchemaError("environment must be a mapping of environment variables")
        for key, value in environment.items():
            if not isinstance(key, str) or not _ENV_NAME_RE.fullmatch(key):
                raise SchemaError(f"Invalid environment variable name: {key!r}")
            if not isinstance(value, str):
                raise SchemaError(f"Environment variable {key!r} must be a string")
            _validate_single_line(value, f"environment variable {key}")
            values[key] = value
    lines = ["# Environment snapshot (deterministic)"]
    for key in sorted(values):
        lines.append(f"export {key}={shlex.quote(values[key])}")
    lines.append('export EVALKIT_TASK_INDEX="${SLURM_ARRAY_TASK_ID:-0}"')
    return lines


def _render_command(
    command: Sequence[str] | str | None,
    *,
    run_id: str,
) -> str:
    if command is None:
        quoted_run = shlex.quote(run_id)
        return (
            "python3 -m evalkit.runtime_slurm.runner worker "
            f"--run-id {quoted_run} "
            '--task-index "${SLURM_ARRAY_TASK_ID:-0}" --resume'
        )
    if isinstance(command, str):
        return _validate_single_line(command, "command")
    if not command:
        raise SchemaError("command must not be empty")
    parts = [
        _validate_single_line(str(part), "command argument") for part in command
    ]
    return shlex.join(parts)


def generate_sbatch_script(
    config: SlurmConfig,
    *,
    run_id: str,
    task_count: int = 1,
    array: bool | None = None,
    command: Sequence[str] | str | None = None,
    environment: Mapping[str, str] | None = None,
    env: Mapping[str, str] | None = None,
    log_dir: str | Path | None = None,
    job_name: str | None = None,
    sample_ids: Sequence[str] | None = None,
    test_digest: str | None = None,
) -> str:
    if not isinstance(config, SlurmConfig):
        raise SchemaError("generate_sbatch_script requires a SlurmConfig")
    _validate_single_line(run_id, "run_id")
    if isinstance(task_count, bool) or not isinstance(task_count, int) or task_count < 1:
        raise SchemaError("task_count must be a positive integer")
    if array is None:
        array_mode = task_count > 1
    else:
        if not isinstance(array, bool):
            raise SchemaError("array must be a boolean or None")
        array_mode = array
    if environment is not None and env is not None and dict(environment) != dict(env):
        raise SchemaError("environment and env disagree")
    supplied_env = environment if environment is not None else env
    resolved_log_dir = (
        Path(log_dir) if log_dir is not None else default_log_dir(config, run_id)
    )
    log_text = _validate_single_line(str(resolved_log_dir), "log_dir")
    resolved_job_name = (
        _validate_single_line(job_name, "job_name")
        if job_name is not None
        else f"evalkit-{_safe_name(run_id)}"[:128]
    )
    output_template = (
        "slurm-%A_%a.out" if array_mode else "slurm-%j.out"
    )
    error_template = (
        "slurm-%A_%a.err" if array_mode else "slurm-%j.err"
    )
    directives = [
        "#!/bin/bash",
        f"#SBATCH --job-name={resolved_job_name}",
        f"#SBATCH --output={log_text.rstrip('/')}/{output_template}",
        f"#SBATCH --error={log_text.rstrip('/')}/{error_template}",
        f"#SBATCH --chdir={config.workdir}",
    ]
    directives.extend(f"#SBATCH {option}" for option in config.sbatch_options())
    if array_mode:
        directives.append(
            f"#SBATCH --array=0-{task_count - 1}%{config.array_max_concurrency}"
        )
    lines = [
        *directives,
        "",
        "set -euo pipefail",
        "",
        "# Idempotent resume: skip completed (run_id, sample_id, test_digest) keys.",
        f"# Resume invocation: {_render_command(None, run_id=run_id)}",
        f"cd {shlex.quote(config.workdir)}",
        f"mkdir -p {shlex.quote(str(resolved_log_dir))}",
        "",
        *_environment_lines(
            run_id=run_id,
            log_dir=str(resolved_log_dir),
            environment=supplied_env,
            sample_ids=sample_ids,
            test_digest=test_digest,
        ),
        "",
        _render_command(command, run_id=run_id),
        "",
    ]
    return "\n".join(lines)


def write_sbatch_script(path: str | Path, script: str) -> Path:
    target = Path(path)
    if not isinstance(script, str) or not script.endswith("\n"):
        raise SchemaError("script content must be a string ending with a newline")
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(script, encoding="utf-8")
    return target


build_sbatch_script = generate_sbatch_script
render_sbatch_script = generate_sbatch_script
generate_script = generate_sbatch_script


__all__ = [
    "build_sbatch_script",
    "default_log_dir",
    "generate_script",
    "generate_sbatch_script",
    "render_sbatch_script",
    "write_sbatch_script",
]
