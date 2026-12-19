"""Slurm CLI abstraction and the default subprocess implementation."""

from __future__ import annotations

import os
import re
import subprocess
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any, Literal, Protocol, runtime_checkable

from evalkit.core.errors import EvalKitError, SchemaError

SlurmJobState = Literal[
    "PENDING",
    "RUNNING",
    "COMPLETED",
    "FAILED",
    "TIMEOUT",
    "CANCELLED",
    "UNKNOWN",
]

_SUBMITTED_JOB_RE = re.compile(r"Submitted batch job\s+(\d+)", re.IGNORECASE)


class SlurmCommandError(EvalKitError):
    """Raised when sbatch/squeue/scancel fails or returns malformed output."""

    def __init__(
        self,
        message: str,
        *,
        command: Sequence[str] | None = None,
        returncode: int | None = None,
        stderr: str = "",
        stdout: str = "",
    ) -> None:
        super().__init__(message)
        self.command = list(command) if command is not None else []
        self.returncode = returncode
        self.stderr = stderr
        self.stdout = stdout


class SlurmCommandTimeoutError(SlurmCommandError):
    """Raised when a Slurm CLI subprocess exceeds its configured timeout."""

    def __init__(
        self,
        command: Sequence[str],
        timeout_s: float,
    ) -> None:
        super().__init__(
            f"Slurm command timed out after {timeout_s}s: {' '.join(map(str, command))}",
            command=command,
            returncode=None,
        )
        self.timeout_s = timeout_s


@runtime_checkable
class SlurmCLI(Protocol):
    """Minimal CLI surface required by SlurmRunner."""

    def sbatch(
        self,
        script_path: str | Path,
        *,
        cwd: str | Path | None = None,
    ) -> str:
        """Submit an sbatch script and return the Slurm job id."""

    def squeue(
        self,
        job_ids: Sequence[str] | str | None = None,
    ) -> Mapping[str, str]:
        """Return a mapping of job/array id to Slurm state."""

    def scancel(self, job_id: str) -> None:
        """Cancel a single job or job array."""


class SubprocessSlurmClient:
    """Default SlurmCLI implementation shelling out to Slurm binaries."""

    def __init__(
        self,
        *,
        timeout_s: float = 30.0,
        sbatch_bin: str = "sbatch",
        squeue_bin: str = "squeue",
        scancel_bin: str = "scancel",
        env: Mapping[str, str] | None = None,
        cwd: str | Path | None = None,
    ) -> None:
        if (
            isinstance(timeout_s, bool)
            or not isinstance(timeout_s, (int, float))
            or timeout_s <= 0
        ):
            raise SchemaError("timeout_s must be a positive number")
        self.timeout_s = float(timeout_s)
        self.sbatch_bin = sbatch_bin
        self.squeue_bin = squeue_bin
        self.scancel_bin = scancel_bin
        self.env = dict(env) if env is not None else None
        self.cwd = Path(cwd) if cwd is not None else None

    def _run(self, command: Sequence[str], *, cwd: str | Path | None = None) -> subprocess.CompletedProcess[str]:
        env = os.environ.copy()
        if self.env:
            env.update(self.env)
        working_directory = self.cwd if cwd is None else Path(cwd)
        try:
            completed = subprocess.run(
                list(command),
                capture_output=True,
                text=True,
                timeout=self.timeout_s,
                check=False,
                cwd=str(working_directory) if working_directory is not None else None,
                env=env,
            )
        except subprocess.TimeoutExpired as exc:
            raise SlurmCommandTimeoutError(command, self.timeout_s) from exc
        except FileNotFoundError as exc:
            raise SlurmCommandError(
                f"Slurm command executable not found: {command[0]}",
                command=command,
                returncode=None,
                stderr=str(exc),
            ) from exc
        except OSError as exc:
            raise SlurmCommandError(
                f"Slurm command failed to start: {exc}",
                command=command,
                returncode=None,
                stderr=str(exc),
            ) from exc
        if completed.returncode != 0:
            raise SlurmCommandError(
                f"Slurm command failed with exit code {completed.returncode}: "
                f"{' '.join(map(str, command))}\n{completed.stderr.strip()}",
                command=command,
                returncode=completed.returncode,
                stderr=completed.stderr,
                stdout=completed.stdout,
            )
        return completed

    def sbatch(
        self,
        script_path: str | Path,
        *,
        cwd: str | Path | None = None,
    ) -> str:
        path = Path(script_path)
        if not path.is_file():
            raise SlurmCommandError(
                f"sbatch script does not exist: {path}",
                command=[self.sbatch_bin, str(path)],
            )
        completed = self._run([self.sbatch_bin, str(path)], cwd=cwd)
        match = _SUBMITTED_JOB_RE.search(completed.stdout)
        if match is None:
            raise SlurmCommandError(
                f"Could not parse a Slurm job id from sbatch output: {completed.stdout!r}",
                command=[self.sbatch_bin, str(path)],
                returncode=completed.returncode,
                stderr=completed.stderr,
                stdout=completed.stdout,
            )
        return match.group(1)

    def squeue(
        self,
        job_ids: Sequence[str] | str | None = None,
    ) -> dict[str, str]:
        command = [
            self.squeue_bin,
            "--noheader",
            "--format=%i %T",
        ]
        if isinstance(job_ids, str):
            ids = [job_ids]
        elif job_ids is not None:
            ids = [str(job_id) for job_id in job_ids]
        else:
            ids = []
        if ids:
            command.extend(["-j", ",".join(ids)])
        completed = self._run(command)
        states: dict[str, str] = {}
        for line in completed.stdout.splitlines():
            parts = line.split()
            if not parts:
                continue
            job_id = parts[0]
            state = parts[1].upper() if len(parts) > 1 else "UNKNOWN"
            states[job_id] = state
        return states

    def scancel(self, job_id: str) -> None:
        self._run([self.scancel_bin, str(job_id)])

    # Convenience aliases matching higher-level SlurmRunner verb names.
    def submit(
        self,
        script_path: str | Path,
        *,
        cwd: str | Path | None = None,
    ) -> str:
        return self.sbatch(script_path, cwd=cwd)

    def status(self, job_id: str) -> str:
        return self.squeue([str(job_id)]).get(str(job_id), "UNKNOWN")

    def cancel(self, job_id: str) -> None:
        self.scancel(job_id)

    def query(
        self,
        job_ids: Sequence[str] | str | None = None,
    ) -> dict[str, str]:
        return self.squeue(job_ids)


__all__ = [
    "SlurmCLI",
    "SlurmCommandError",
    "SlurmCommandTimeoutError",
    "SlurmJobState",
    "SubprocessSlurmClient",
]
