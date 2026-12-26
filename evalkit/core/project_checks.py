"""Read-only project layout, git-boundary, and config path diagnostics."""

from __future__ import annotations

import fnmatch
import re
import subprocess
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

STANDARD_LAYOUT_DIRECTORIES = (
    "configs",
    "datasets",
    "datasets/raw",
    "datasets/processed",
    "datasets/golden",
    "datasets/manifests",
    "reports",
    "outputs",
    "scripts",
    "docs",
    "src",
    "tests",
)

LEGACY_DIRECTORY_DESTINATIONS: dict[str, str | None] = {
    "data": "datasets/raw",
    "gold": "datasets/golden",
    "archive": "datasets/raw/archive",
    "datasets/data": None,
    "benchmark": None,
    "deploy/evaluation": None,
}

_GITIGNORE_DATA_PROBES = (
    "datasets/raw/example.bin",
    "datasets/processed/example.jsonl",
    "datasets/golden/example.jsonl",
    "datasets/manifests/example.json",
    "reports/example-report.json",
    "outputs/example-output.json",
)

_GITIGNORE_EXPECTED_TRACKED = (
    "datasets/README.md",
    "datasets/raw/.gitkeep",
    "datasets/processed/samples.jsonl",
    "datasets/golden/.gitkeep",
    "datasets/manifests/.gitkeep",
    "reports/.gitkeep",
    "reports/templates/.gitkeep",
    "outputs/.gitkeep",
)

_GITIGNORE_ALLOWED_TRACKED = {
    "datasets/README.md",
    "datasets/processed/samples.jsonl",
    "reports/.gitkeep",
    "reports/templates/.gitkeep",
    "outputs/.gitkeep",
}

_STRONG_PATH_KEYS = {
    "samples_file",
    "sample_file",
    "source_file",
    "input_file",
    "data_file",
    "dataset_path",
    "manifest",
    "manifest_file",
    "gold_file",
    "golden_file",
    "golden_path",
    "model_path",
    "adapter_path",
    "tokenizer_path",
    "label_map",
    "schema_file",
    "prompt_file",
}

_WEAK_PATH_KEYS = {"source", "path"}


def diagnostic(
    code: str,
    severity: str,
    message: str,
    *,
    path: str | None = None,
    details: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    entry: dict[str, Any] = {
        "code": code,
        "severity": severity,
        "message": message,
    }
    if path is not None:
        entry["path"] = path
    if details:
        entry["details"] = dict(details)
    return entry


def _glob_to_regex(pattern: str) -> re.Pattern[str]:
    out: list[str] = ["^"]
    index = 0
    while index < len(pattern):
        char = pattern[index]
        if char == "*":
            if index + 1 < len(pattern) and pattern[index + 1] == "*":
                out.append(".*")
                index += 2
                continue
            out.append("[^/]*")
        elif char == "?":
            out.append("[^/]")
        else:
            out.append(re.escape(char))
        index += 1
    out.append("$")
    return re.compile("".join(out))


def _pattern_matches(pattern: str, path: str) -> bool:
    if "/" not in pattern:
        return any(
            fnmatch.fnmatchcase(part, pattern)
            for part in path.split("/")
        )
    anchored = pattern.startswith("/")
    candidate = pattern[1:] if anchored else pattern
    return bool(_glob_to_regex(candidate).match(path))


def _gitignore_patterns(root: Path) -> list[str]:
    path = root / ".gitignore"
    if not path.is_file():
        return []
    patterns: list[str] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        patterns.append(stripped)
    return patterns


def is_gitignored(relative_path: str, patterns: Sequence[str]) -> bool:
    """Best-effort gitignore evaluation for a project-relative file path."""

    normalized = relative_path.replace("\\", "/").lstrip("/")
    parts = normalized.split("/")
    candidates: list[tuple[str, bool]] = [
        ("/".join(parts[:index]), True)
        for index in range(1, len(parts))
    ]
    candidates.append((normalized, False))
    ignored = False
    for raw in patterns:
        pattern = raw.strip()
        if not pattern or pattern.startswith("#"):
            continue
        negated = pattern.startswith("!")
        if negated:
            pattern = pattern[1:]
        if not pattern:
            continue
        directory_only = pattern.endswith("/")
        if directory_only:
            pattern = pattern.rstrip("/")
        if not pattern:
            continue
        matched = False
        for candidate_path, is_directory in candidates:
            if directory_only and not is_directory:
                continue
            if _pattern_matches(pattern, candidate_path):
                matched = True
                break
        if matched:
            ignored = not negated
    return ignored


def detect_legacy_directories(root: str | Path) -> list[dict[str, Any]]:
    root_path = Path(root).resolve()
    findings: list[dict[str, Any]] = []
    for relative, destination in LEGACY_DIRECTORY_DESTINATIONS.items():
        candidate = root_path / relative
        if not candidate.is_dir():
            continue
        entry = {
            "path": relative,
            "kind": "legacy_directory",
            "suggested_destination": destination,
        }
        findings.append(entry)
        if relative == "datasets/data":
            for name in ("raw", "processed", "golden", "manifests"):
                legacy_child = candidate / name
                standard_child = root_path / "datasets" / name
                if legacy_child.is_dir() and standard_child.is_dir():
                    findings.append(
                        {
                            "path": f"datasets/data/{name}",
                            "kind": "duplicate_directory",
                            "duplicate_of": f"datasets/{name}",
                            "suggested_destination": None,
                        }
                    )
    for parent, standard in (("data", "datasets"),):
        legacy_parent = root_path / parent
        standard_parent = root_path / standard
        if not legacy_parent.is_dir() or not standard_parent.is_dir():
            continue
        for name in ("raw", "processed", "golden", "manifests"):
            if (legacy_parent / name).is_dir() and (standard_parent / name).is_dir():
                findings.append(
                    {
                        "path": f"{parent}/{name}",
                        "kind": "duplicate_directory",
                        "duplicate_of": f"{standard}/{name}",
                        "suggested_destination": None,
                    }
                )
    return findings


def migration_suggestions(root: str | Path) -> list[dict[str, str]]:
    suggestions: list[dict[str, str]] = []
    for item in detect_legacy_directories(root):
        destination = item.get("suggested_destination")
        if item.get("kind") == "legacy_directory" and destination:
            suggestions.append(
                {
                    "source": str(item["path"]),
                    "destination": str(destination),
                    "kind": "move_directory_contents",
                }
            )
    return suggestions


def check_project_layout(project_root: str | Path) -> list[dict[str, Any]]:
    root = Path(project_root).resolve()
    diagnostics: list[dict[str, Any]] = []
    if not (root / "evalkit.yaml").is_file():
        diagnostics.append(
            diagnostic(
                "project_manifest_missing",
                "error",
                "evalkit.yaml is required for a project workspace",
                path="evalkit.yaml",
            )
        )
    for relative in STANDARD_LAYOUT_DIRECTORIES:
        if not (root / relative).is_dir():
            diagnostics.append(
                diagnostic(
                    "layout_missing_directory",
                    "warning",
                    f"Standard layout directory is missing: {relative}/",
                    path=relative,
                )
            )
    for relative in (
        "datasets",
        "datasets/raw",
        "datasets/processed",
        "datasets/golden",
        "datasets/manifests",
    ):
        candidate = root / relative
        if not candidate.is_symlink():
            continue
        try:
            candidate.resolve().relative_to(root)
            within_project = True
        except ValueError:
            within_project = False
        if not within_project:
            diagnostics.append(
                diagnostic(
                    "external_mount",
                    "warning",
                    f"Data directory is a symlink outside the project root: {relative}",
                    path=relative,
                    details={"target": str(candidate.resolve())},
                )
            )
    for item in detect_legacy_directories(root):
        code = (
            "duplicate_data_directory"
            if item.get("kind") == "duplicate_directory"
            else "legacy_data_directory"
        )
        details = {
            key: value
            for key, value in item.items()
            if key not in ("path", "kind")
        }
        message = (
            f"Legacy/duplicate data directory: {item['path']}"
        )
        if details.get("suggested_destination"):
            message += f" (suggested destination: {details['suggested_destination']})"
        diagnostics.append(
            diagnostic(
                code,
                "warning",
                message,
                path=str(item["path"]),
                details=details,
            )
        )
    return diagnostics


def _tracked_project_files(root: Path) -> list[str] | None:
    if not (root / ".git").exists():
        return None
    try:
        result = subprocess.run(
            ["git", "-C", str(root), "ls-files", "-z"],
            capture_output=True,
            check=False,
            timeout=10,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if result.returncode != 0:
        return None
    raw = result.stdout.decode("utf-8", errors="replace")
    return [item for item in raw.split("\0") if item]


def check_project_gitignore(project_root: str | Path) -> list[dict[str, Any]]:
    root = Path(project_root).resolve()
    diagnostics: list[dict[str, Any]] = []
    gitignore = root / ".gitignore"
    if not gitignore.is_file():
        diagnostics.append(
            diagnostic(
                "gitignore_missing",
                "warning",
                ".gitignore is missing; generated data and reports may be committed",
                path=".gitignore",
            )
        )
        return diagnostics
    patterns = _gitignore_patterns(root)
    for probe in _GITIGNORE_DATA_PROBES:
        if not is_gitignored(probe, patterns):
            diagnostics.append(
                diagnostic(
                    "gitignore_uncovered",
                    "warning",
                    "Generated data/report directory is not ignored by .gitignore: "
                    f"{probe}",
                    path=probe,
                )
            )
    for relative in _GITIGNORE_EXPECTED_TRACKED:
        if not (root / relative).exists():
            continue
        if is_gitignored(relative, patterns):
            diagnostics.append(
                diagnostic(
                    "gitignore_tracked_path_ignored",
                    "warning",
                    f"Scaffold/committed file is ignored by .gitignore: {relative}",
                    path=relative,
                )
            )
    tracked = _tracked_project_files(root)
    if tracked is not None:
        prefixes = (
            "datasets/raw/",
            "datasets/processed/",
            "datasets/golden/",
            "datasets/manifests/",
            "reports/",
            "outputs/",
        )
        for relative in tracked:
            if relative in _GITIGNORE_ALLOWED_TRACKED:
                continue
            if relative.startswith(prefixes) and not relative.endswith("/.gitkeep"):
                diagnostics.append(
                    diagnostic(
                        "gitignore_tracked_data",
                        "warning",
                        f"Research data or report artifact is tracked by git: {relative}",
                        path=relative,
                    )
                )
    return diagnostics


def _iter_config_items(
    mapping: Mapping[str, Any],
    prefix: str = "",
) -> list[tuple[str, Any]]:
    items: list[tuple[str, Any]] = []
    for key, value in mapping.items():
        name = f"{prefix}.{key}" if prefix else str(key)
        if isinstance(value, Mapping):
            items.extend(_iter_config_items(value, name))
        elif isinstance(value, list):
            for index, entry in enumerate(value):
                if isinstance(entry, Mapping):
                    items.extend(
                        _iter_config_items(entry, f"{name}[{index}]")
                    )
        else:
            items.append((name, value))
    return items


def _looks_like_path(key: str, value: str) -> bool:
    if key in _STRONG_PATH_KEYS:
        return True
    if key not in _WEAK_PATH_KEYS:
        return False
    if any(token in value for token in ("/", "\\")):
        return True
    suffix = Path(value).suffix
    return bool(suffix and " " not in value)


def check_project_config_paths(
    project_root: str | Path,
    sections: Mapping[str, Mapping[str, Any] | None],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    root = Path(project_root).resolve()
    diagnostics: list[dict[str, Any]] = []
    resolved_paths: list[dict[str, Any]] = []
    for section_name, config in sections.items():
        if not config:
            continue
        for key, value in _iter_config_items(config):
            if not isinstance(value, str):
                continue
            leaf = key.rsplit(".", 1)[-1]
            if leaf not in _STRONG_PATH_KEYS and leaf not in _WEAK_PATH_KEYS:
                continue
            if not _looks_like_path(leaf, value):
                continue
            if "://" in value or value.startswith("data:") or value.startswith("http"):
                continue
            unresolved = re.findall(r"\$\{([A-Z0-9_]+)\}", value)
            if unresolved:
                diagnostics.append(
                    diagnostic(
                        "config_placeholder_unresolved",
                        "error",
                        f"Unresolved config placeholder(s) {unresolved} in {section_name}:{key}",
                        path=f"configs/{section_name}.yaml",
                        details={"key": key, "value": value},
                    )
                )
                continue
            raw_path = Path(value).expanduser()
            candidate = (
                raw_path.resolve()
                if raw_path.is_absolute()
                else (root / raw_path).resolve()
            )
            try:
                candidate.relative_to(root)
                within_project = True
            except ValueError:
                within_project = False
            has_glob = any(char in value for char in "*?[")
            if has_glob:
                exists = any(root.glob(value)) if not raw_path.is_absolute() else bool(
                    list(raw_path.parent.glob(raw_path.name))
                )
            else:
                exists = candidate.exists()
            resolved_paths.append(
                {
                    "section": section_name,
                    "key": key,
                    "value": value,
                    "resolved_path": str(candidate),
                    "exists": exists,
                    "within_project": within_project,
                }
            )
            if not within_project:
                diagnostics.append(
                    diagnostic(
                        "external_path",
                        "warning",
                        f"Config path points outside the project root: {section_name}:{key}={value}",
                        path=f"configs/{section_name}.yaml",
                        details={
                            "key": key,
                            "resolved_path": str(candidate),
                        },
                    )
                )
            if not exists:
                diagnostics.append(
                    diagnostic(
                        "config_path_missing",
                        "error",
                        f"Configured path does not exist: {section_name}:{key}={value}",
                        path=f"configs/{section_name}.yaml",
                        details={
                            "key": key,
                            "resolved_path": str(candidate),
                        },
                    )
                )
    return diagnostics, resolved_paths


def discover_benchmark_files(
    project_root: str | Path,
    explicit: Sequence[str | Path] | None = None,
) -> list[Path]:
    root = Path(project_root).resolve()
    candidates: list[Path] = []
    if explicit:
        for raw in explicit:
            path = Path(raw)
            if not path.is_absolute():
                path = root / path
            if path.is_dir():
                for suffix in ("*.yaml", "*.yml", "*.json"):
                    candidates.extend(sorted(path.glob(suffix)))
            else:
                candidates.append(path)
    else:
        benchmark_dir = root / "benchmarks"
        if benchmark_dir.is_dir():
            for suffix in ("*.yaml", "*.yml", "*.json"):
                candidates.extend(sorted(benchmark_dir.glob(suffix)))
        for name in ("benchmark.yaml", "benchmark.yml", "benchmark.json"):
            path = root / name
            if path.is_file():
                candidates.append(path)
    unique: list[Path] = []
    seen: set[Path] = set()
    for path in candidates:
        resolved = path.resolve()
        if resolved not in seen:
            seen.add(resolved)
            unique.append(resolved)
    return unique


__all__ = [
    "LEGACY_DIRECTORY_DESTINATIONS",
    "STANDARD_LAYOUT_DIRECTORIES",
    "check_project_config_paths",
    "check_project_gitignore",
    "check_project_layout",
    "detect_legacy_directories",
    "diagnostic",
    "discover_benchmark_files",
    "is_gitignored",
    "migration_suggestions",
]
