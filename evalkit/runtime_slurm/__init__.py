"""Optional Slurm runtime adapter for EvalKit (depends only on the core API)."""

from .client import (
    SlurmCLI,
    SlurmCommandError,
    SlurmCommandTimeoutError,
    SlurmJobState,
    SubprocessSlurmClient,
)
from .config import SlurmConfig
from .runner import SlurmRunner, SlurmSubmission, SlurmTask
from .script import (
    build_sbatch_script,
    generate_script,
    generate_sbatch_script,
    render_sbatch_script,
    write_sbatch_script,
)

__all__ = [
    "SlurmCLI",
    "SlurmCommandError",
    "SlurmCommandTimeoutError",
    "SlurmConfig",
    "SlurmJobState",
    "SlurmRunner",
    "SlurmSubmission",
    "SlurmTask",
    "SubprocessSlurmClient",
    "build_sbatch_script",
    "generate_script",
    "generate_sbatch_script",
    "render_sbatch_script",
    "write_sbatch_script",
]
