"""Project layout paths and context for EvalKit projects."""

from __future__ import annotations

import os
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from pathlib import Path

from .errors import SchemaError

PROJECT_ROOT_ENV = "EVALKIT_PROJECT_ROOT"
PROJECT_MANIFEST = "evalkit.yaml"

_ACTIVE_ROOT: ContextVar[Path | None] = ContextVar(
    "evalkit_project_root",
    default=None,
)


def find_project_root(start: str | Path | None = None) -> Path:
    """Find the nearest directory containing ``evalkit.yaml``.

    Starting from ``start`` (or the current working directory), walk upward
    until a project manifest is found. When no manifest exists, return the
    resolved starting directory.
    """

    base = Path(start).resolve() if start is not None else Path.cwd().resolve()
    if base.is_file():
        base = base.parent
    for candidate in (base, *base.parents):
        if (candidate / PROJECT_MANIFEST).is_file():
            return candidate
    return base


def project_root(start: str | Path | None = None) -> Path:
    """Return the active project root.

    Resolution order: explicit ``start``, active context, ``EVALKIT_PROJECT_ROOT``
    environment variable, nearest ancestor manifest, then the current directory.
    """

    if start is not None:
        candidate = Path(start).resolve()
        return candidate.parent if candidate.is_file() else candidate
    active = _ACTIVE_ROOT.get()
    if active is not None:
        return active.resolve()
    env_root = os.environ.get(PROJECT_ROOT_ENV)
    if env_root:
        return Path(env_root).resolve()
    return find_project_root()


@dataclass(frozen=True)
class ProjectPaths(Mapping[str, Path]):
    """Resolved standard EvalKit project layout paths."""

    root: Path

    def __post_init__(self) -> None:
        object.__setattr__(self, "root", Path(self.root).resolve())

    @property
    def configs_root(self) -> Path:
        return self.root / "configs"

    @property
    def datasets_root(self) -> Path:
        return self.root / "datasets"

    @property
    def raw_root(self) -> Path:
        return self.datasets_root / "raw"

    @property
    def processed_root(self) -> Path:
        return self.datasets_root / "processed"

    @property
    def golden_root(self) -> Path:
        return self.datasets_root / "golden"

    @property
    def manifests_root(self) -> Path:
        return self.datasets_root / "manifests"

    @property
    def reports_root(self) -> Path:
        return self.root / "reports"

    @property
    def outputs_root(self) -> Path:
        return self.root / "outputs"

    @property
    def scripts_root(self) -> Path:
        return self.root / "scripts"

    @property
    def docs_root(self) -> Path:
        return self.root / "docs"

    @property
    def src_root(self) -> Path:
        return self.root / "src"

    @property
    def tests_root(self) -> Path:
        return self.root / "tests"

    def as_dict(self) -> dict[str, Path]:
        return {
            "root": self.root,
            "configs_root": self.configs_root,
            "datasets_root": self.datasets_root,
            "raw_root": self.raw_root,
            "processed_root": self.processed_root,
            "golden_root": self.golden_root,
            "manifests_root": self.manifests_root,
            "reports_root": self.reports_root,
            "outputs_root": self.outputs_root,
            "scripts_root": self.scripts_root,
            "docs_root": self.docs_root,
            "src_root": self.src_root,
            "tests_root": self.tests_root,
        }

    def __getitem__(self, key: str) -> Path:
        values = self.as_dict()
        if key not in values:
            raise KeyError(key)
        return values[key]

    def __iter__(self) -> Iterator[str]:
        return iter(self.as_dict())

    def __len__(self) -> int:
        return len(self.as_dict())

    def resolve(self, value: str | Path) -> Path:
        """Resolve a project-relative path against the project root."""

        path = Path(value).expanduser()
        if not path.is_absolute():
            path = self.root / path
        return path.resolve()

    def relative(self, value: str | Path) -> str:
        """Return a project-relative POSIX path or fail closed if outside root."""

        candidate = Path(value)
        if not candidate.is_absolute():
            candidate = self.root / candidate
        candidate = candidate.resolve()
        try:
            return candidate.relative_to(self.root).as_posix()
        except ValueError as exc:
            raise SchemaError(
                f"Path {str(candidate)!r} escapes the project root {str(self.root)!r}"
            ) from exc


def project_paths(root: str | Path | None = None) -> ProjectPaths:
    return ProjectPaths(project_root(root))


def configs_root(root: str | Path | None = None) -> Path:
    return project_paths(root).configs_root


def datasets_root(root: str | Path | None = None) -> Path:
    return project_paths(root).datasets_root


def raw_root(root: str | Path | None = None) -> Path:
    return project_paths(root).raw_root


def processed_root(root: str | Path | None = None) -> Path:
    return project_paths(root).processed_root


def golden_root(root: str | Path | None = None) -> Path:
    return project_paths(root).golden_root


def manifests_root(root: str | Path | None = None) -> Path:
    return project_paths(root).manifests_root


def reports_root(root: str | Path | None = None) -> Path:
    return project_paths(root).reports_root


def outputs_root(root: str | Path | None = None) -> Path:
    return project_paths(root).outputs_root


def resolve_project_path(
    value: str | Path,
    *,
    root: str | Path | None = None,
) -> Path:
    return project_paths(root).resolve(value)


def project_variables(root: str | Path | None = None) -> dict[str, str]:
    paths = project_paths(root)
    return {
        "PROJECT_ROOT": str(paths.root),
        "CONFIGS_ROOT": str(paths.configs_root),
        "DATASETS_ROOT": str(paths.datasets_root),
        "RAW_ROOT": str(paths.raw_root),
        "PROCESSED_ROOT": str(paths.processed_root),
        "GOLDEN_ROOT": str(paths.golden_root),
        "MANIFESTS_ROOT": str(paths.manifests_root),
        "REPORTS_ROOT": str(paths.reports_root),
        "OUTPUTS_ROOT": str(paths.outputs_root),
    }


@contextmanager
def project_context(root: str | Path) -> Iterator[ProjectPaths]:
    """Activate a project root for path lookups and factory injection."""

    paths = ProjectPaths(root)
    marker = _ACTIVE_ROOT.set(paths.root)
    previous_env = os.environ.get(PROJECT_ROOT_ENV)
    os.environ[PROJECT_ROOT_ENV] = str(paths.root)
    try:
        yield paths
    finally:
        _ACTIVE_ROOT.reset(marker)
        if previous_env is None:
            os.environ.pop(PROJECT_ROOT_ENV, None)
        else:
            os.environ[PROJECT_ROOT_ENV] = previous_env


__all__ = [
    "PROJECT_MANIFEST",
    "PROJECT_ROOT_ENV",
    "ProjectPaths",
    "configs_root",
    "datasets_root",
    "find_project_root",
    "golden_root",
    "manifests_root",
    "outputs_root",
    "processed_root",
    "project_context",
    "project_paths",
    "project_root",
    "project_variables",
    "raw_root",
    "reports_root",
    "resolve_project_path",
]
