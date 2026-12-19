"""Validated configuration and deterministic summary for the Slurm runtime."""

from __future__ import annotations

import re
from collections.abc import Mapping
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator

from evalkit.core.hashing import sha256_obj
from evalkit.core.errors import SchemaError

_TIME_LIMIT_RE = re.compile(
    r"^(?:(?P<days>\d+)-)?(?P<hours>\d{1,2}):(?P<minutes>\d{2}):(?P<seconds>\d{2})$"
)
_NO_NEWLINE = ("\n", "\r", "\x00")


def _single_line(value: str, label: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{label} must be a non-empty string")
    if any(token in value for token in _NO_NEWLINE):
        raise ValueError(f"{label} must be a single line without control characters")
    return value


class SlurmConfig(BaseModel):
    """Pydantic v2 Slurm submission configuration."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    partition: str = "default"
    account: str | None = None
    qos: str | None = None
    cpus_per_task: int = Field(default=1, ge=1)
    mem: str = "4G"
    gpus: int = Field(default=0, ge=0)
    time_limit: str = "01:00:00"
    array_max_concurrency: int = Field(default=1, ge=1)
    workdir: str = "."
    extra_sbatch_args: list[str] = Field(default_factory=list)

    @field_validator(
        "partition",
        "account",
        "qos",
        "mem",
        "time_limit",
        "workdir",
        mode="before",
    )
    @classmethod
    def _single_line_fields(cls, value: Any, info: Any) -> Any:
        if value is None and info.field_name in ("account", "qos"):
            return None
        if info.field_name == "mem" and isinstance(value, int) and not isinstance(value, bool):
            value = str(value)
        if not isinstance(value, str):
            raise ValueError(f"{info.field_name} must be a string")
        return _single_line(value, info.field_name)

    @field_validator("time_limit")
    @classmethod
    def _valid_time_limit(cls, value: str) -> str:
        match = _TIME_LIMIT_RE.fullmatch(value)
        if match is None:
            raise ValueError(
                "time_limit must match [D-]HH:MM:SS with MM/SS in 00..59"
            )
        hours = int(match.group("hours"))
        minutes = int(match.group("minutes"))
        seconds = int(match.group("seconds"))
        if minutes > 59 or seconds > 59 or hours > 23:
            raise ValueError("time_limit components are out of range")
        return value

    @field_validator("extra_sbatch_args")
    @classmethod
    def _valid_extra_args(cls, value: list[str]) -> list[str]:
        normalized: list[str] = []
        for item in value:
            if not isinstance(item, str):
                raise ValueError("extra_sbatch_args entries must be strings")
            normalized.append(_single_line(item, "extra_sbatch_args entry"))
        return normalized

    def summary(self) -> dict[str, Any]:
        """Return the canonical, deterministic configuration summary."""
        return {
            "partition": self.partition,
            "account": self.account,
            "qos": self.qos,
            "cpus_per_task": self.cpus_per_task,
            "mem": self.mem,
            "gpus": self.gpus,
            "time_limit": self.time_limit,
            "array_max_concurrency": self.array_max_concurrency,
            "workdir": self.workdir,
            "extra_sbatch_args": list(self.extra_sbatch_args),
        }

    def config_digest(self) -> str:
        return sha256_obj(self.summary())

    @property
    def digest(self) -> str:
        return self.config_digest()

    def sbatch_options(self) -> list[str]:
        """Return deterministic #SBATCH option lines derived from this config."""
        options = [
            f"--partition={self.partition}",
            f"--cpus-per-task={self.cpus_per_task}",
            f"--mem={self.mem}",
            f"--time={self.time_limit}",
        ]
        if self.account is not None:
            options.append(f"--account={self.account}")
        if self.qos is not None:
            options.append(f"--qos={self.qos}")
        if self.gpus > 0:
            options.append(f"--gpus={self.gpus}")
        options.extend(self.extra_sbatch_args)
        return options

    @classmethod
    def from_mapping(cls, value: Mapping[str, Any] | SlurmConfig) -> SlurmConfig:
        if isinstance(value, cls):
            return value
        if not isinstance(value, Mapping):
            raise SchemaError("SlurmConfig requires a mapping or SlurmConfig")
        return cls.model_validate(dict(value))


__all__ = ["SlurmConfig"]
