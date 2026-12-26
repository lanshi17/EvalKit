"""Minimal EvalKit CLI orchestrating core, plugins, ledger, and Slurm runtime."""

from __future__ import annotations

import argparse
import json
import os
import runpy
import shutil
import sys
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

import yaml

from evalkit import __version__
from evalkit.cli.init_templates import project_template
from evalkit.core import (
    ArtifactRef,
    BenchmarkSpec,
    COMPONENT_KINDS,
    ComponentRecord,
    ComponentRegistry,
    DataSection,
    DigestMismatchError,
    ExperimentLedger,
    LocalRunner,
    MultiprocessingRunner,
    ProjectConfig,
    ResourceFile,
    ResourceRef,
    RuntimeSection,
    ScoringSection,
    TargetSection,
    build_resource_set,
    call_target_builder,
    canonical_json,
    dataset_content_digest,
    eval_run,
    load_benchmark,
    load_project,
    re_eval,
    register_builtin_target_test,
    resolve_target,
    run_benchmark,
    sha256_file,
    sha256_obj,
    project_context,
    project_paths,
)
from evalkit.core.project_checks import (
    check_project_config_paths,
    check_project_gitignore,
    check_project_layout,
    detect_legacy_directories,
    diagnostic,
    discover_benchmark_files,
    migration_suggestions,
)
from evalkit.core.factories import call_factory
from evalkit.core.errors import EvalKitError
from evalkit.core.ledger import (
    compute_target_fingerprint,
    environment_digest,
    manifest_difference_fields,
    runtime_config_digest,
)
from evalkit.core.plan import (
    PlanExperiment,
    expand_plan_experiments,
    load_plan,
)
from evalkit.core.resources import validate_resources
from evalkit.core.runner import normalize_samples
from evalkit.runtime_slurm import SlurmConfig, SlurmRunner

DEFAULT_OUTPUT_DIR = ".evalkit/runs"
_JSON_STDOUT: Any = None


class CliError(Exception):
    """Expected command-line usage or orchestration failure."""


def _write_output_file(path: str | Path, text: str) -> Path:
    destination = Path(path)
    if destination.exists() and destination.is_dir():
        raise CliError(f"Output path is a directory: {destination}")
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary = destination.with_name(
        f".{destination.name}.{os.getpid()}.tmp"
    )
    try:
        temporary.write_text(text, encoding="utf-8")
        os.replace(temporary, destination)
    finally:
        if temporary.exists():
            temporary.unlink()
    return destination


def _emit(
    payload: Mapping[str, Any],
    *,
    stream: Any = None,
    output_path: str | Path | None = None,
) -> None:
    text = json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    if output_path is not None and str(output_path) != "-":
        _write_output_file(output_path, text)
    target = (
        stream
        if stream is not None
        else (_JSON_STDOUT if _JSON_STDOUT is not None else sys.stdout)
    )
    target.write(text)
    target.flush()


def _emit_error(message: str, *, error_type: str = "CliError") -> None:
    _emit(
        {
            "status": "error",
            "error": {"type": error_type, "message": message},
        },
        stream=sys.stderr,
    )


def _explicit_seeds(args: argparse.Namespace) -> list[int] | None:
    tokens: list[str] = []
    raw_seeds = getattr(args, "seeds", None) or []
    if isinstance(raw_seeds, str):
        raw_seeds = [raw_seeds]
    for item in raw_seeds:
        group = item if isinstance(item, (list, tuple)) else [item]
        for value in group:
            tokens.extend(part for part in str(value).split(",") if part.strip())
    if getattr(args, "seed", None) is not None:
        tokens.append(str(args.seed))
    if not tokens:
        return None
    seeds: list[int] = []
    for token in tokens:
        try:
            seeds.append(int(token))
        except ValueError as exc:
            raise CliError(f"Invalid seed value: {token!r}") from exc
    return seeds


def _effective_seeds(
    args: argparse.Namespace,
    project: ProjectConfig | None = None,
) -> list[int]:
    explicit = _explicit_seeds(args)
    if explicit is not None:
        return explicit
    if project is not None:
        return list(project.runtime.seeds)
    return [42]


def _parse_json_object(raw: str | None, label: str) -> dict[str, Any] | None:
    if raw is None:
        return None
    candidate = Path(raw)
    text = (
        candidate.read_text(encoding="utf-8")
        if raw.strip() and candidate.is_file()
        else raw
    )
    try:
        value = json.loads(text)
    except json.JSONDecodeError as exc:
        raise CliError(f"{label} must be valid JSON: {exc}") from exc
    if not isinstance(value, dict):
        raise CliError(f"{label} must be a JSON object")
    return value


def _build_registry(
    *,
    script: str | None,
    config: Mapping[str, Any] | None = None,
) -> tuple[ComponentRegistry, dict[str, Any], set[tuple[str, str, str]]]:
    registry = ComponentRegistry()
    registry.discover_entry_points()
    register_builtin_target_test(registry)
    namespace: dict[str, Any] = {}
    script_components: set[tuple[str, str, str]] = set()
    if script is None:
        return registry, namespace, script_components
    path = Path(script)
    if not path.is_file():
        raise CliError(f"Script not found: {path}")
    script_dir = str(path.resolve().parent)
    if script_dir not in sys.path:
        sys.path.insert(0, script_dir)
    namespace = runpy.run_path(
        str(path),
        run_name="__evalkit_cli_script__",
        init_globals={"CONFIG": config},
    )
    for value in namespace.values():
        ref = getattr(value, "__evalkit_ref__", None)
        kind = getattr(value, "__evalkit_kind__", None)
        if (
            isinstance(ref, ArtifactRef)
            and kind in COMPONENT_KINDS
            and callable(value)
        ):
            metadata = getattr(value, "__evalkit_metadata__", None) or {}
            record = registry.register(kind, ref, value, metadata=dict(metadata))
            for alias in metadata.get("aliases") or ():
                if (
                    isinstance(alias, (list, tuple))
                    and len(alias) == 2
                    and all(isinstance(part, str) for part in alias)
                ):
                    registry.register_alias(alias[0], alias[1], record)
            script_components.add((kind, ref.artifact_id, ref.version))
    return registry, namespace, script_components


def _prefix_matches(artifact_id: str, plugin: str) -> bool:
    return (
        artifact_id == plugin
        or artifact_id.startswith(f"{plugin}_")
        or artifact_id.startswith(f"{plugin}.")
    )


def _candidate_records(
    registry: ComponentRegistry,
    kind: str,
    *,
    plugin: str | None = None,
    mode: str | None = None,
    version: str | None = None,
    script_components: set[tuple[str, str, str]] | None = None,
    script_only: bool = False,
) -> list[ComponentRecord]:
    candidates = [
        record
        for record in registry.components()
        if record.kind == kind
    ]
    if plugin is not None:
        candidates = [
            record
            for record in candidates
            if _prefix_matches(record.ref.artifact_id, plugin)
        ]
    if script_only and script_components:
        candidates = [
            record
            for record in candidates
            if (kind, record.ref.artifact_id, record.ref.version)
            in script_components
        ]
    if version is not None:
        candidates = [
            record
            for record in candidates
            if record.ref.version == version
        ]
    if kind == "evaluator" and mode and mode not in (
        "local",
        "mp",
        "slurm",
    ):
        mode_tokens = {mode, mode.replace("_only", "")}
        mode_tokens = {token for token in mode_tokens if token}
        matching = [
            record
            for record in candidates
            if any(
                token in record.ref.artifact_id
                for token in mode_tokens
            )
        ]
        if matching:
            candidates = matching
    return candidates


def _resolve_named_record(
    registry: ComponentRegistry,
    artifact_id: str,
    kind: str,
    version: str | None = None,
) -> ComponentRecord:
    try:
        return registry.resolve_ref(
            artifact_id,
            version,
            kind=kind,  # type: ignore[arg-type]
        )
    except EvalKitError as exc:
        raise CliError(str(exc)) from exc


def _select_record(
    registry: ComponentRegistry,
    kind: str,
    *,
    name: str | None = None,
    version: str | None = None,
    plugin: str | None = None,
    mode: str | None = None,
    script_components: set[tuple[str, str, str]],
) -> ComponentRecord:
    if name is not None:
        return _resolve_named_record(
            registry,
            name,
            kind,
            version,
        )
    candidates = _candidate_records(
        registry,
        kind,
        plugin=plugin,
        mode=mode,
        version=version,
        script_components=script_components,
    )
    if plugin is None and script_components:
        script_candidates = _candidate_records(
            registry,
            kind,
            mode=mode,
            version=version,
            script_components=script_components,
            script_only=True,
        )
        if script_candidates:
            candidates = script_candidates
    if len(candidates) == 1:
        record = candidates[0]
        return _resolve_named_record(
            registry,
            record.ref.artifact_id,
            kind,
            record.ref.version,
        )
    available = sorted(
        record.ref.artifact_id for record in candidates
    )
    if not candidates:
        raise CliError(
            f"No {kind} component found"
            + (f" for plugin {plugin!r}" if plugin else "")
            + (f" in mode {mode!r}" if mode else "")
        )
    raise CliError(
        f"Ambiguous {kind} component; pass an explicit id. Available: {available}"
    )


def _target_from_namespace(
    namespace: Mapping[str, Any],
    config: Mapping[str, Any] | None = None,
) -> Any:
    if "target" in namespace:
        return namespace["target"]
    if "TARGET" in namespace:
        return namespace["TARGET"]
    builder = namespace.get("build_target") or namespace.get("make_target")
    if callable(builder):
        return call_target_builder(builder, config)
    return None


def _select_target_record(
    args: argparse.Namespace,
    registry: ComponentRegistry,
    script_components: set[tuple[str, str, str]],
) -> ComponentRecord | None:
    explicit = getattr(args, "target", None)
    version = getattr(args, "target_version", None)
    if explicit is not None:
        return _resolve_named_record(registry, explicit, "target", version)
    plugin = getattr(args, "plugin", None)
    candidates = _candidate_records(
        registry,
        "target",
        plugin=plugin,
        version=version,
        script_components=script_components,
    )
    if plugin is None and script_components:
        script_candidates = _candidate_records(
            registry,
            "target",
            version=version,
            script_components=script_components,
            script_only=True,
        )
        if script_candidates:
            candidates = script_candidates
    if len(candidates) == 1:
        record = candidates[0]
        return _resolve_named_record(
            registry,
            record.ref.artifact_id,
            "target",
            record.ref.version,
        )
    if not candidates:
        return None
    available = sorted(record.ref.artifact_id for record in candidates)
    raise CliError(
        f"Ambiguous target component; pass --target. Available: {available}"
    )


def _resolve_cli_target(
    args: argparse.Namespace,
    registry: ComponentRegistry,
    namespace: Mapping[str, Any],
    script_components: set[tuple[str, str, str]],
    config: Mapping[str, Any] | None,
) -> tuple[Any, ArtifactRef | None]:
    target_name = getattr(args, "target", None)
    target_version = getattr(args, "target_version", None)
    plugin = getattr(args, "plugin", None)
    strict_lock = bool(getattr(args, "strict_lock", False))
    if target_name is not None:
        record = _select_target_record(args, registry, script_components)
        if record is None:
            raise CliError(f"No target component found: {target_name!r}")
        target, resolved = resolve_target(
            record,
            registry=registry,
            strict_lock=strict_lock,
            config=config,
        )
        return target, resolved.ref
    legacy = None
    legacy_checked = False
    if plugin is None and target_version is None:
        legacy = _target_from_namespace(namespace, config)
        legacy_checked = True
        if legacy is not None:
            return legacy, None
    record = _select_target_record(args, registry, script_components)
    if record is not None:
        target, resolved = resolve_target(
            record,
            registry=registry,
            strict_lock=strict_lock,
            config=config,
        )
        return target, resolved.ref
    if plugin is not None or target_version is None:
        if not legacy_checked:
            legacy = _target_from_namespace(namespace, config)
        if legacy is not None:
            return legacy, None
    if plugin is not None or target_version is not None:
        raise CliError(
            "No target component found"
            + (f" for plugin {plugin!r}" if plugin else "")
            + (f" at version {target_version!r}" if target_version else "")
        )
    return None, None


def _metric_error_count(
    metric_results: Sequence[Any],
    report: Any = None,
) -> int:
    count = sum(1 for item in metric_results if getattr(item, "status", None) == "error")
    if report is not None:
        count += sum(
            1 for item in report.metrics if getattr(item, "status", None) == "error"
        )
    return count


_SUMMARY_PER_RUN_OMIT = frozenset({"scores", "details"})
_SUMMARY_PAIRED_OMIT = frozenset({"sample_ids"})


def _metric_summary(
    report: Any,
    *,
    include_details: bool = True,
) -> dict[str, Any]:
    if report is None:
        return {}
    ids = [item.metric_ref.artifact_id for item in report.metrics]
    summary: dict[str, Any] = {}
    for item in report.metrics:
        metric_id = item.metric_ref.artifact_id
        key = (
            metric_id
            if ids.count(metric_id) == 1
            else f"{metric_id}@{item.metric_ref.version}"
        )
        entry: dict[str, Any] = {
            "version": item.metric_ref.version,
            "status": item.status,
            "value": item.value,
            "direction": item.direction,
            "aggregation": item.aggregation,
            "sample_count": item.sample_count,
            "ok_count": item.ok_count,
            "skipped_count": item.skipped_count,
            "error_count": item.error_count,
        }
        if include_details:
            entry["details"] = item.details
        summary[key] = entry
    return summary


def _compact_comparison_summary(summary: Mapping[str, Any]) -> dict[str, Any]:
    """Drop per-sample payloads and duplicated report blocks for --summary-only."""

    compact = {
        key: value
        for key, value in summary.items()
        if key != "report"
    }
    metrics = compact.get("metrics")
    if isinstance(metrics, Mapping):
        compact["metrics"] = {
            name: _compact_comparison_metric(metric)
            for name, metric in metrics.items()
        }
    return compact


def _compact_comparison_metric(metric: Any) -> Any:
    if not isinstance(metric, Mapping):
        return metric
    compact = dict(metric)
    per_run = compact.get("per_run")
    if isinstance(per_run, Mapping):
        compact["per_run"] = {
            run_id: _compact_per_run_entry(entry)
            for run_id, entry in per_run.items()
        }
    paired = compact.get("paired")
    if isinstance(paired, Mapping):
        compact["paired"] = {
            key: value
            for key, value in paired.items()
            if key not in _SUMMARY_PAIRED_OMIT
        }
    return compact


def _compact_per_run_entry(entry: Any) -> Any:
    if not isinstance(entry, Mapping):
        return entry
    return {
        key: value
        for key, value in entry.items()
        if key not in _SUMMARY_PER_RUN_OMIT
    }


def _select_aggregator(
    args: argparse.Namespace,
    registry: ComponentRegistry,
) -> ComponentRecord | None:
    name = getattr(args, "aggregator", None)
    if name is None:
        return None
    return _resolve_named_record(
        registry,
        name,
        "aggregator",
        getattr(args, "aggregator_version", None),
    )


def _slurm_config_from_args(args: argparse.Namespace) -> SlurmConfig:
    raw_config = getattr(args, "slurm_config", None)
    if raw_config is not None:
        parsed = _parse_json_object(raw_config, "slurm-config")
        try:
            return SlurmConfig.from_mapping(parsed or {})
        except EvalKitError as exc:
            raise CliError(str(exc)) from exc
    try:
        return SlurmConfig(
            partition=args.partition,
            account=args.account,
            qos=args.qos,
            cpus_per_task=args.cpus_per_task,
            mem=args.mem,
            gpus=args.gpus,
            time_limit=args.time_limit,
            array_max_concurrency=args.array_max_concurrency,
            workdir=args.workdir or ".",
        )
    except Exception as exc:  # noqa: BLE001 - pydantic validation errors are usage errors
        raise CliError(f"Invalid Slurm configuration: {exc}") from exc


def _build_runner(
    args: argparse.Namespace,
) -> tuple[Any, dict[str, Any] | None]:
    mode_value = getattr(args, "mode", None) or "e2e"
    runtime = getattr(args, "runtime", None) or "local"
    concurrency = getattr(args, "concurrency", None) or 1
    if mode_value in ("local", "mp", "slurm"):
        runtime = mode_value
    if getattr(args, "slurm", False):
        runtime = "slurm"
    dry_run = bool(getattr(args, "dry_run", False))
    if dry_run and runtime != "slurm":
        raise CliError("--dry-run requires --slurm")
    if runtime == "slurm":
        config = _slurm_config_from_args(args)
        runner = SlurmRunner(
            config=config,
            dry_run=dry_run,
        )
        return runner, {
            "dry_run": dry_run,
            "config": config.summary(),
            "config_digest": config.config_digest(),
        }
    if runtime == "mp":
        return (
            MultiprocessingRunner(
                concurrency=concurrency,
            ),
            None,
        )
    return (
        LocalRunner(
            concurrency=concurrency,
        ),
        None,
    )


def _domain_mode(mode_value: str) -> str | None:
    return None if mode_value in ("local", "mp", "slurm") else mode_value


def _project_from_args(args: argparse.Namespace) -> ProjectConfig | None:
    raw = getattr(args, "project", None)
    if raw is None:
        return None
    if getattr(args, "benchmark", None) is not None:
        raise CliError("--project cannot be combined with --benchmark")
    return load_project(raw)


def _enter_project_context(project: ProjectConfig | None) -> Any:
    if project is None:
        return None
    manager = project_context(project.root)
    manager.__enter__()
    return manager


def _exit_project_context(manager: Any) -> None:
    if manager is not None:
        manager.__exit__(None, None, None)


def _project_path(project: ProjectConfig, value: str) -> str:
    path = Path(value)
    if not path.is_absolute():
        path = project.root / path
    return str(path.resolve())


def _apply_project_defaults(
    args: argparse.Namespace,
    project: ProjectConfig | None,
) -> None:
    if project is None:
        if getattr(args, "mode", None) is None:
            args.mode = "e2e"
        if getattr(args, "runtime", None) is None:
            args.runtime = "local"
        if getattr(args, "concurrency", None) is None:
            args.concurrency = 1
        if getattr(args, "output_dir", None) is None:
            args.output_dir = DEFAULT_OUTPUT_DIR
        if getattr(args, "benchmark_id", None) is None:
            args.benchmark_id = "cli"
        return
    if args.script is None and project.script:
        args.script = _project_path(project, project.script)
    if args.plugin is None and project.plugin:
        args.plugin = project.plugin
    if args.mode is None:
        args.mode = project.mode
    if args.runtime is None:
        args.runtime = project.runtime.runtime
    if args.concurrency is None:
        args.concurrency = project.runtime.concurrency
    if args.timeout_s is None:
        args.timeout_s = project.runtime.timeout_s
    if args.max_retries is None:
        args.max_retries = project.runtime.max_retries
    if args.retry_backoff_s is None:
        args.retry_backoff_s = project.runtime.retry_backoff_s
    if args.output_dir is None:
        args.output_dir = _project_path(project, project.runtime.output_dir)
    if args.benchmark_id is None:
        args.benchmark_id = project.benchmark_id
    if args.dataset is None:
        args.dataset = project.data.dataset
    if args.dataset_version is None:
        args.dataset_version = project.data.version
    if args.target is None:
        args.target = project.target.target
    if args.target_version is None:
        args.target_version = project.target.version
    if args.test is None:
        args.test = project.test
    if args.test_version is None:
        args.test_version = project.test_version
    if args.evaluator is None:
        args.evaluator = project.scoring.evaluator
    if args.evaluator_version is None:
        args.evaluator_version = project.scoring.evaluator_version
    if args.aggregator is None:
        args.aggregator = project.scoring.aggregator
    if args.aggregator_version is None:
        args.aggregator_version = project.scoring.aggregator_version
    if getattr(args, "resource_base_dir", None) is None:
        args.resource_base_dir = str(project.root)


def _apply_common_project_context(
    args: argparse.Namespace,
    *,
    include_scoring_defaults: bool = False,
) -> ProjectConfig | None:
    project = _project_from_args(args)
    if project is None:
        if getattr(args, "output_dir", None) is None:
            args.output_dir = DEFAULT_OUTPUT_DIR
        return None
    if getattr(args, "script", None) is None and project.script:
        args.script = _project_path(project, project.script)
    if hasattr(args, "plugin") and getattr(args, "plugin", None) is None and project.plugin:
        args.plugin = project.plugin
    if getattr(args, "output_dir", None) is None:
        args.output_dir = _project_path(project, project.runtime.output_dir)
    if getattr(args, "resource_base_dir", None) is None:
        args.resource_base_dir = str(project.root)
    if include_scoring_defaults:
        if getattr(args, "evaluator", None) is None and project.scoring.evaluator:
            if hasattr(args, "evaluator"):
                args.evaluator = [project.scoring.evaluator]
            else:
                args.evaluator = project.scoring.evaluator
        if getattr(args, "evaluator_version", None) is None and project.scoring.evaluator_version:
            args.evaluator_version = project.scoring.evaluator_version
        if getattr(args, "aggregator", None) is None and project.scoring.aggregator:
            args.aggregator = project.scoring.aggregator
        if getattr(args, "aggregator_version", None) is None and project.scoring.aggregator_version:
            args.aggregator_version = project.scoring.aggregator_version
    return project


def _cmd_init(args: argparse.Namespace) -> int:
    root = Path(getattr(args, "path", "."))
    if root.exists() and not root.is_dir():
        raise CliError(f"Init path is not a directory: {root}")
    name = getattr(args, "name", None) or root.resolve().name or "evalkit-project"
    force = bool(getattr(args, "force", False))
    dry_run = bool(getattr(args, "dry_run", False))
    adopt_existing = bool(getattr(args, "adopt_existing", False))
    files = project_template(name)
    blocked = sorted(
        item.path
        for item in files
        if (root / item.path).exists() and not (root / item.path).is_file()
    )
    if blocked:
        raise CliError(
            "Init target exists but is not a file: " + ", ".join(blocked)
        )
    conflicts = sorted(
        item.path for item in files if (root / item.path).exists()
    )
    if conflicts and not force and not adopt_existing and not dry_run:
        raise CliError(
            "Refusing to overwrite existing files (pass --force): "
            + ", ".join(conflicts)
        )
    written: list[str] = []
    would_write: list[str] = []
    skipped: list[str] = []
    for item in files:
        destination = root / item.path
        exists = destination.exists()
        if dry_run:
            if exists and not force:
                skipped.append(item.path)
            else:
                would_write.append(item.path)
            continue
        if exists and adopt_existing and not force:
            skipped.append(item.path)
            continue
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_text(item.content, encoding="utf-8")
        written.append(item.path)
    migration = migration_suggestions(root)
    payload: dict[str, Any] = {
        "status": "ok",
        "command": "init",
        "path": str(root.resolve()),
        "name": name,
        "files": written,
        "skipped": skipped,
        "dry_run": dry_run,
        "migration": migration,
    }
    if dry_run:
        payload["would_write"] = would_write
        payload["conflicts"] = conflicts
    _emit(payload)
    return 0


def _cmd_run(args: argparse.Namespace) -> int:
    project = _project_from_args(args)
    _apply_project_defaults(args, project)
    output_dir = Path(args.output_dir)
    ledger = ExperimentLedger(output_dir)
    domain_mode = _domain_mode(args.mode)
    previous_mode = os.environ.get("EVALKIT_CLI_MODE")
    config = _parse_json_object(getattr(args, "config", None), "config")
    dataset_config = (
        config
        if config is not None
        else (project.data.config if project is not None else None)
    )
    target_config = (
        config
        if config is not None
        else (project.target.config if project is not None else None)
    )
    target_fingerprint = args.target_fingerprint or (
        project.target.fingerprint if project is not None else None
    )
    previous_config = os.environ.get("EVALKIT_CLI_CONFIG")
    if domain_mode is not None:
        os.environ["EVALKIT_CLI_MODE"] = domain_mode
    if config is not None:
        os.environ["EVALKIT_CLI_CONFIG"] = json.dumps(
            config,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        )
    project_context_manager = _enter_project_context(project)
    try:
        registry, namespace, script_components = _build_registry(
            script=args.script,
            config=config,
        )
        runner, slurm_info = _build_runner(args)
        judge_config = _parse_json_object(args.judge_config, "judge-config")
        if judge_config is None and project is not None:
            judge_config = project.scoring.judge_config
        aggregator_record = _select_aggregator(args, registry)
        aggregator_value = (
            aggregator_record.ref if aggregator_record is not None else None
        )
        if getattr(args, "benchmark", None) is not None:
            spec = load_benchmark(args.benchmark)
            if spec.target is not None:
                if (
                    getattr(args, "target", None) is not None
                    or getattr(args, "target_version", None) is not None
                ):
                    raise CliError(
                        "Benchmark declares a locked target; --target/"
                        "--target-version cannot override it"
                    )
                target, target_ref = None, None
            else:
                target, target_ref = _resolve_cli_target(
                    args,
                    registry,
                    namespace,
                    script_components,
                    config,
                )
            explicit_seeds = _explicit_seeds(args)
            effective_seeds = (
                explicit_seeds if explicit_seeds is not None else list(spec.seeds)
            )
            result = run_benchmark(
                spec,
                target=target,
                target_ref=target_ref,
                target_config=config,
                dataset_config=config,
                resource_base_dir=getattr(args, "resource_base_dir", None),
                seeds=effective_seeds,
                runner=runner,
                ledger=ledger,
                registry=registry,
                run_id=args.run_id,
                judge_config=judge_config,
                target_fingerprint=target_fingerprint,
                timeout_s=getattr(args, "timeout_s", None),
                max_retries=getattr(args, "max_retries", None),
                retry_backoff_s=getattr(args, "retry_backoff_s", None),
                aggregator=aggregator_value,
                rerun_failed=bool(getattr(args, "rerun_failed", False)),
            )
        else:
            seeds = _effective_seeds(args, project)
            dataset_record = _select_record(
                registry,
                "dataset",
                name=args.dataset,
                version=args.dataset_version,
                script_components=script_components,
            )
            test_record = _select_record(
                registry,
                "test",
                name=args.test,
                version=args.test_version,
                plugin=args.plugin,
                script_components=script_components,
            )
            evaluator_record = _select_record(
                registry,
                "evaluator",
                name=args.evaluator,
                version=args.evaluator_version,
                plugin=args.plugin,
                mode=domain_mode,
                script_components=script_components,
            )
            if project is not None and project.scoring.metrics:
                if not _declares_metrics(
                    evaluator_record,
                    project.scoring.metrics,
                    None,
                ):
                    raise CliError(
                        f"Evaluator {evaluator_record.ref.artifact_id!r} does not "
                        "declare the metrics listed in configs/scoring.yaml"
                    )
            target, target_ref = _resolve_cli_target(
                args,
                registry,
                namespace,
                script_components,
                target_config,
            )
            result = eval_run(
                dataset=dataset_record.ref,
                test=test_record.ref,
                evaluator=evaluator_record.ref,
                target=target,
                target_ref=target_ref,
                seeds=seeds,
                benchmark_id=args.benchmark_id,
                runner=runner,
                ledger=ledger,
                registry=registry,
                strict_lock=args.strict_lock,
                run_id=args.run_id,
                judge_config=judge_config,
                dataset_config=dataset_config,
                target_config=target_config,
                resources=(
                    project.data.resources
                    if project is not None
                    else None
                ),
                resource_base_dir=getattr(args, "resource_base_dir", None),
                target_fingerprint=target_fingerprint,
                timeout_s=getattr(args, "timeout_s", None),
                max_retries=getattr(args, "max_retries", None),
                retry_backoff_s=getattr(args, "retry_backoff_s", None),
                aggregator=aggregator_value,
                rerun_failed=bool(getattr(args, "rerun_failed", False)),
            )
    finally:
        if domain_mode is not None:
            if previous_mode is None:
                os.environ.pop("EVALKIT_CLI_MODE", None)
            else:
                os.environ["EVALKIT_CLI_MODE"] = previous_mode
        if config is not None:
            if previous_config is None:
                os.environ.pop("EVALKIT_CLI_CONFIG", None)
            else:
                os.environ["EVALKIT_CLI_CONFIG"] = previous_config
        _exit_project_context(project_context_manager)
    summary_only = bool(getattr(args, "summary_only", False))
    allow_metric_errors = bool(getattr(args, "allow_metric_errors", False))
    runs = result.runs or (result,)
    metric_error_count = sum(
        _metric_error_count(item.metric_results, item.report)
        for item in runs
    )
    summary_payload = result.summary()
    if summary_only:
        summary_payload = _compact_comparison_summary(summary_payload)
    payload: dict[str, Any] = {
        "status": "error" if metric_error_count and not allow_metric_errors else "ok",
        "command": "run",
        "run_id": result.run_id,
        "run_ids": list(result.run_ids),
        "manifest": result.manifest.model_dump(mode="json"),
        "manifest_path": str(
            ledger.run_dir(result.run_id) / "manifest.json"
        ),
        "summary": summary_payload,
        "seed_consumed": bool(getattr(result, "seed_consumed", False)),
        "metric_summary": _metric_summary(
            result.report,
            include_details=not summary_only,
        ),
        "metric_error_count": metric_error_count,
        "report_path": str(ledger.report_path(result.run_id)),
        "preflight": {
            "dataset": result.manifest.dataset.model_dump(mode="json"),
            "dataset_content_digest": result.manifest.dataset_content_digest,
            "dataset_config": result.manifest.dataset_config,
            "target": (
                result.manifest.target.model_dump(mode="json")
                if result.manifest.target is not None
                else None
            ),
            "target_config": result.manifest.target_config,
            "project_root": str(project.root) if project is not None else None,
        },
    }
    preflight_root = (
        project.root
        if project is not None
        else Path(getattr(args, "resource_base_dir", None) or Path.cwd()).resolve()
    )
    _preflight_diagnostics, resolved_paths = check_project_config_paths(
        preflight_root,
        {
            "data": result.manifest.dataset_config,
            "target": result.manifest.target_config,
        },
    )
    payload["preflight"]["resolved_paths"] = resolved_paths
    if not summary_only:
        payload["report"] = (
            result.report.model_dump(mode="json")
            if result.report is not None
            else None
        )
        payload["reports"] = [
            item.report.model_dump(mode="json")
            for item in (result.runs or (result,))
            if item.report is not None
        ]
        payload["metric_results"] = [
            item.model_dump(mode="json") for item in result.metric_results
        ]
    if slurm_info is not None:
        script_path = getattr(runner, "last_script_path", None)
        slurm_payload = {
            **slurm_info,
            "script_path": str(script_path) if script_path else None,
            "script": (
                script_path.read_text(encoding="utf-8")
                if slurm_info["dry_run"] and script_path is not None
                else None
            ),
        }
        payload["slurm"] = slurm_payload
    _emit(payload, output_path=getattr(args, "output", None))
    if metric_error_count and not allow_metric_errors:
        _emit_error(
            f"Run {result.run_id!r} contains {metric_error_count} metric error(s); "
            "pass --allow-metric-errors to accept incomplete results",
            error_type="MetricErrors",
        )
        return 1
    return 0


def _evaluator_metric_refs(record: ComponentRecord) -> tuple[ArtifactRef, ...]:
    raw = record.metadata.get("metrics") if record.metadata else ()
    if raw is None:
        return ()
    return tuple(item for item in raw if isinstance(item, ArtifactRef))


def _declares_metrics(
    record: ComponentRecord,
    metric_ids: Sequence[str],
    metric_version: str | None,
) -> bool:
    declared = _evaluator_metric_refs(record)
    for metric_id in metric_ids:
        if not any(
            ref.artifact_id == metric_id
            and (metric_version is None or ref.version == metric_version)
            for ref in declared
        ):
            return False
    return True


def _select_reeval_evaluators(
    args: argparse.Namespace,
    registry: ComponentRegistry,
    script_components: set[tuple[str, str, str]],
) -> list[ComponentRecord]:
    if args.evaluator:
        records = [
            _resolve_named_record(
                registry,
                artifact_id,
                "evaluator",
                args.evaluator_version,
            )
            for artifact_id in args.evaluator
        ]
    else:
        candidates = _candidate_records(
            registry,
            "evaluator",
            plugin=args.plugin,
            mode=args.mode,
            version=args.evaluator_version,
            script_components=script_components,
        )
        if args.plugin is None and script_components:
            script_candidates = _candidate_records(
                registry,
                "evaluator",
                mode=args.mode,
                version=args.evaluator_version,
                script_components=script_components,
                script_only=True,
            )
            if script_candidates:
                candidates = script_candidates
        if args.metric:
            metric_candidates = [
                candidate
                for candidate in candidates
                if _declares_metrics(
                    candidate,
                    args.metric,
                    args.metric_version,
                )
            ]
            if metric_candidates:
                candidates = metric_candidates
        if len(candidates) == 1:
            record = candidates[0]
            records = [
                _resolve_named_record(
                    registry,
                    record.ref.artifact_id,
                    "evaluator",
                    record.ref.version,
                )
            ]
        elif not candidates:
            raise CliError(
                "No evaluator component found"
                + (
                    f" for plugin {args.plugin!r}"
                    if args.plugin
                    else ""
                )
            )
        else:
            raise CliError(
                "Ambiguous evaluator component; pass --evaluator"
            )
    if args.metric:
        for record in records:
            if not _declares_metrics(
                record,
                args.metric,
                args.metric_version,
            ):
                raise CliError(
                    f"Evaluator {record.ref.artifact_id!r} does not declare "
                    f"requested metric version(s)"
                )
    return records


def _cmd_re_eval(args: argparse.Namespace) -> int:
    project = _apply_common_project_context(
        args,
        include_scoring_defaults=True,
    )
    if project is not None and args.mode is None:
        args.mode = project.mode
    if args.mode is None:
        args.mode = "e2e"
    output_dir = Path(args.output_dir)
    ledger = ExperimentLedger(output_dir)
    domain_mode = _domain_mode(args.mode)
    previous_mode = os.environ.get("EVALKIT_CLI_MODE")
    project_context_manager = _enter_project_context(project)
    if domain_mode is not None:
        os.environ["EVALKIT_CLI_MODE"] = domain_mode
    try:
        registry, _namespace, script_components = _build_registry(
            script=args.script,
        )
        evaluator_records = _select_reeval_evaluators(
            args,
            registry,
            script_components,
        )
        aggregator_record = _select_aggregator(args, registry)
        result = re_eval(
            args.run_id,
            [record.ref for record in evaluator_records],
            strict_lock=args.strict_lock,
            ledger=ledger,
            registry=registry,
            new_run_id=args.new_run_id,
            aggregator=(
                aggregator_record.ref if aggregator_record is not None else None
            ),
        )
    finally:
        if domain_mode is not None:
            if previous_mode is None:
                os.environ.pop("EVALKIT_CLI_MODE", None)
            else:
                os.environ["EVALKIT_CLI_MODE"] = previous_mode
        _exit_project_context(project_context_manager)
    metric_error_count = _metric_error_count(result.metric_results, result.report)
    allow_metric_errors = bool(getattr(args, "allow_metric_errors", False))
    summary_only = bool(getattr(args, "summary_only", False))
    summary_payload = result.summary()
    if summary_only:
        summary_payload = _compact_comparison_summary(summary_payload)
    payload = {
        "status": "error" if metric_error_count and not allow_metric_errors else "ok",
        "command": "re-eval",
        "run_id": result.run_id,
        "reeval_of": result.reeval_of,
        "manifest": result.manifest.model_dump(mode="json"),
        "manifest_path": str(
            ledger.run_dir(result.run_id) / "manifest.json"
        ),
        "summary": summary_payload,
        "seed_consumed": bool(getattr(result, "seed_consumed", False)),
        "metric_summary": _metric_summary(
            result.report,
            include_details=not summary_only,
        ),
        "metric_error_count": metric_error_count,
        "report_path": str(ledger.report_path(result.run_id)),
    }
    if not summary_only:
        payload["report"] = (
            result.report.model_dump(mode="json")
            if result.report is not None
            else None
        )
        payload["metric_results"] = [
            item.model_dump(mode="json") for item in result.metric_results
        ]
    _emit(payload, output_path=getattr(args, "output", None))
    if metric_error_count and not allow_metric_errors:
        _emit_error(
            f"Run {result.run_id!r} contains {metric_error_count} metric error(s); "
            "pass --allow-metric-errors to accept incomplete results",
            error_type="MetricErrors",
        )
        return 1
    return 0


def _parse_cli_contrasts(raw: Sequence[str] | None) -> Any:
    if not raw:
        return None
    contrasts: list[dict[str, str]] = []
    for item in raw:
        text = str(item)
        contrast_id: str | None = None
        if "=" in text:
            left, right = text.split("=", 1)
            if ":" in right:
                contrast_id = left
                text = right
        if ":" not in text:
            raise CliError(
                f"Invalid --contrast value {item!r}; expected baseline:candidate "
                "or id=baseline:candidate"
            )
        baseline, candidate = text.split(":", 1)
        entry: dict[str, str] = {
            "baseline": baseline.strip(),
            "candidate": candidate.strip(),
        }
        if contrast_id is not None:
            entry["id"] = contrast_id.strip()
        contrasts.append(entry)
    return contrasts


def _cmd_compare(args: argparse.Namespace) -> int:
    project = _apply_common_project_context(args, include_scoring_defaults=True)
    output_dir = Path(args.output_dir)
    ledger = ExperimentLedger(output_dir)
    project_context_manager = _enter_project_context(project)
    try:
        registry, _namespace, _script_components = _build_registry(
            script=args.script,
            config=_parse_json_object(getattr(args, "config", None), "config"),
        )
        aggregator_record = _select_aggregator(args, registry)
        comparison = ledger.compare(
            list(args.run_ids),
            strict_lock=args.strict_lock,
            registry=registry,
            aggregator=(
                aggregator_record.ref if aggregator_record is not None else None
            ),
            family=getattr(args, "family", None),
            contrasts=_parse_cli_contrasts(getattr(args, "contrast", None)),
            correction=getattr(args, "correction", "holm"),
            bootstrap_resamples=getattr(args, "bootstrap_resamples", 2000),
            bootstrap_seed=getattr(args, "bootstrap_seed", 42),
        )
    finally:
        _exit_project_context(project_context_manager)
    payload = {
        "status": "ok",
        "command": "compare",
        **comparison.as_dict(),
    }
    _emit(payload, output_path=getattr(args, "output", None))
    return 0


def _cmd_verify(args: argparse.Namespace) -> int:
    project = _apply_common_project_context(args)
    output_dir = Path(args.output_dir)
    ledger = ExperimentLedger(output_dir)
    project_context_manager = _enter_project_context(project)
    try:
        registry, _namespace, _script_components = _build_registry(
            script=args.script,
            config=_parse_json_object(getattr(args, "config", None), "config"),
        )
        manifest, executions, evaluations, metric_results = ledger.verify_run(
            args.run_id,
            strict_lock=True,
            registry=registry,
            allow_unresolved=bool(getattr(args, "allow_unresolved", False)),
            allow_metric_errors=bool(getattr(args, "allow_metric_errors", False)),
            allow_missing_integrity=bool(getattr(args, "allow_missing_integrity", False)),
            resource_base_dir=getattr(args, "resource_base_dir", None),
        )
    finally:
        _exit_project_context(project_context_manager)
    integrity_checked = ledger.integrity_checked(args.run_id)
    warnings: list[dict[str, str]] = []
    if not integrity_checked:
        warnings.append(
            {
                "type": "IntegrityUnchecked",
                "message": (
                    f"Run {args.run_id!r} integrity.json is missing or unreadable; "
                    "verified with allow_missing_integrity=True "
                    "(integrity_checked=false)"
                ),
            }
        )
    report_path = ledger.report_path(args.run_id)
    report = (
        ledger.load_report(args.run_id)
        if report_path.is_file()
        else None
    )
    payload = {
        "status": "ok",
        "command": "verify",
        "run_id": args.run_id,
        "manifest": manifest.model_dump(mode="json"),
        "manifest_path": str(
            ledger.run_dir(args.run_id) / "manifest.json"
        ),
        "execution_count": len(executions),
        "evaluation_count": len(evaluations),
        "metric_result_count": len(metric_results),
        "integrity_checked": integrity_checked,
        "warnings": warnings,
        "report_path": str(report_path),
        "report": report.model_dump(mode="json") if report is not None else None,
    }
    _emit(payload, output_path=getattr(args, "output", None))
    return 0


def _plan_relative(base: Path, value: str | None) -> str | None:
    if value is None:
        return None
    path = Path(value)
    if not path.is_absolute():
        path = base / path
    return str(path.resolve())


def _plan_experiment_project(
    project_base: ProjectConfig,
    experiment: PlanExperiment,
    plan_root: Path,
) -> ProjectConfig:
    spec = experiment.spec
    script = spec.script if spec.script is not None else project_base.script
    if script is not None:
        script_base = plan_root if spec.script is not None else project_base.root
        script = _plan_relative(script_base, script)
    try:
        data = DataSection(
            dataset=spec.dataset if spec.dataset is not None else project_base.data.dataset,
            version=spec.dataset_version if spec.dataset_version is not None else project_base.data.version,
            config=spec.dataset_config if spec.dataset_config is not None else project_base.data.config,
            resources=project_base.data.resources,
        )
        target = TargetSection(
            target=spec.target if spec.target is not None else project_base.target.target,
            version=spec.target_version if spec.target_version is not None else project_base.target.version,
            config=spec.target_config if spec.target_config is not None else project_base.target.config,
            fingerprint=(
                spec.target_fingerprint
                if spec.target_fingerprint is not None
                else project_base.target.fingerprint
            ),
        )
        scoring = ScoringSection(
            evaluator=spec.evaluator if spec.evaluator is not None else project_base.scoring.evaluator,
            evaluator_version=(
                spec.evaluator_version
                if spec.evaluator_version is not None
                else project_base.scoring.evaluator_version
            ),
            metrics=(
                list(spec.metrics)
                if spec.metrics is not None
                else list(project_base.scoring.metrics)
            ),
            aggregator=(
                spec.aggregator
                if spec.aggregator is not None
                else project_base.scoring.aggregator
            ),
            aggregator_version=(
                spec.aggregator_version
                if spec.aggregator_version is not None
                else project_base.scoring.aggregator_version
            ),
            judge_config=(
                spec.judge_config
                if spec.judge_config is not None
                else project_base.scoring.judge_config
            ),
        )
        runtime = RuntimeSection(
            runtime=project_base.runtime.runtime,
            concurrency=project_base.runtime.concurrency,
            timeout_s=project_base.runtime.timeout_s,
            max_retries=project_base.runtime.max_retries,
            retry_backoff_s=project_base.runtime.retry_backoff_s,
            seeds=(
                list(spec.seeds)
                if spec.seeds is not None
                else list(project_base.runtime.seeds)
            ),
            output_dir=project_base.runtime.output_dir,
        )
    except Exception as exc:  # noqa: BLE001 - pydantic validation is a plan usage error
        raise CliError(
            f"Experiment {experiment.experiment_id!r} has an invalid effective config: {exc}"
        ) from exc
    return ProjectConfig(
        schema_version=project_base.schema_version,
        name=project_base.name,
        benchmark_id=spec.benchmark_id if spec.benchmark_id is not None else project_base.benchmark_id,
        mode=spec.mode if spec.mode is not None else project_base.mode,
        plugin=spec.plugin if spec.plugin is not None else project_base.plugin,
        script=script,
        test=spec.test if spec.test is not None else project_base.test,
        test_version=(
            spec.test_version
            if spec.test_version is not None
            else project_base.test_version
        ),
        data=data,
        target=target,
        runtime=runtime,
        scoring=scoring,
        root=project_base.root,
    )


def _plan_experiment_metadata(plan: Any, experiment: PlanExperiment) -> dict[str, Any]:
    stage = plan.stages[experiment.stage_id]
    family_id = (
        experiment.spec.family_id
        or stage.family_id
        or plan.family_id
        or plan.plan_id
    )
    tags: list[str] = []
    for item in [*plan.tags, *stage.tags, *experiment.spec.tags]:
        if item not in tags:
            tags.append(item)
    return {
        "stage_id": experiment.stage_id,
        "experiment_id": experiment.experiment_id,
        "family_id": family_id,
        "claim_scope": stage.claim_scope,
        "confirmatory_allowed": stage.resolved_confirmatory_allowed(),
        "tags": tags,
    }


def _plan_config_digest(
    *,
    plan: Any,
    project_path: Path,
    project: ProjectConfig,
    metadata: Mapping[str, Any],
) -> str:
    payload = {
        "plan_id": plan.plan_id,
        "project": str(project_path.resolve()),
        "benchmark_id": project.benchmark_id,
        "mode": project.mode,
        "plugin": project.plugin,
        "script": project.script,
        "test": project.test,
        "test_version": project.test_version,
        "data": project.data.model_dump(mode="json"),
        "target": project.target.model_dump(mode="json"),
        "runtime": {
            "runtime": project.runtime.runtime,
            "concurrency": project.runtime.concurrency,
            "timeout_s": project.runtime.timeout_s,
            "max_retries": project.runtime.max_retries,
            "retry_backoff_s": project.runtime.retry_backoff_s,
            "seeds": list(project.runtime.seeds),
        },
        "scoring": project.scoring.model_dump(mode="json"),
        "metadata": {
            key: value
            for key, value in metadata.items()
            if key != "experiment_id"
        },
    }
    return sha256_obj(payload)


def _plan_runner(runtime: RuntimeSection) -> Any:
    if runtime.runtime == "mp":
        return MultiprocessingRunner(
            concurrency=runtime.concurrency,
            timeout_s=runtime.timeout_s,
            max_retries=0 if runtime.max_retries is None else runtime.max_retries,
            retry_backoff_s=0.0 if runtime.retry_backoff_s is None else runtime.retry_backoff_s,
        )
    return LocalRunner(
        concurrency=runtime.concurrency,
        timeout_s=runtime.timeout_s,
        max_retries=0 if runtime.max_retries is None else runtime.max_retries,
        retry_backoff_s=0.0 if runtime.retry_backoff_s is None else runtime.retry_backoff_s,
    )


def _plan_expected_resources(
    project: ProjectConfig,
    registry: ComponentRegistry,
    evaluator_record: ComponentRecord,
    *,
    strict_lock: bool,
) -> list[Any]:
    declared: list[Any] = list(project.data.resources)
    metadata = evaluator_record.metadata if isinstance(evaluator_record.metadata, Mapping) else {}
    declared.extend(metadata.get("resources") or ())
    for ref in _evaluator_metric_refs(evaluator_record):
        try:
            metric_record = registry.resolve_ref(
                ref,
                kind="metric",
                strict_lock=strict_lock,
            )
        except EvalKitError:
            continue
        metric_metadata = (
            metric_record.metadata
            if isinstance(metric_record.metadata, Mapping)
            else {}
        )
        declared.extend(metric_metadata.get("resources") or ())
    return validate_resources(declared, base_dir=project.root)


def _plan_unique_metric_refs(record: ComponentRecord) -> list[ArtifactRef]:
    unique: list[ArtifactRef] = []
    seen: set[tuple[str, str, str]] = set()
    for ref in _evaluator_metric_refs(record):
        key = (ref.artifact_id, ref.version, ref.digest)
        if key not in seen:
            seen.add(key)
            unique.append(ref)
    return unique


def _json_equal(left: Any, right: Any) -> bool:
    try:
        return canonical_json(left) == canonical_json(right)
    except EvalKitError:
        return left == right


def _plan_existing_run_differences(
    *,
    manifest_dump: Mapping[str, Any],
    expected: Mapping[str, Any],
) -> list[str]:
    differences: list[str] = []
    for field, expected_value in expected.items():
        if field not in manifest_dump:
            differences.append(field)
            continue
        if not _json_equal(manifest_dump[field], expected_value):
            differences.append(field)
    return sorted(differences)


def _run_plan_experiment(
    *,
    plan: Any,
    plan_root: Path,
    project_path: Path,
    project: ProjectConfig,
    experiment: PlanExperiment,
    metadata: Mapping[str, Any],
    config_digest: str,
    ledger: ExperimentLedger,
    registry_cache: dict[tuple[Any, ...], Any],
    target_cache: dict[tuple[Any, ...], Any],
    context: dict[str, Any],
    rerun_failed: bool,
    strict_lock: bool,
) -> dict[str, Any]:
    stage = plan.stages[experiment.stage_id]
    domain_mode = (
        None
        if project.mode in ("local", "mp", "slurm")
        else project.mode
    )
    previous_mode = os.environ.get("EVALKIT_CLI_MODE")
    if domain_mode is not None:
        os.environ["EVALKIT_CLI_MODE"] = domain_mode
    try:
        cache_key = (project.script, project.mode)
        if cache_key not in registry_cache:
            registry_cache[cache_key] = _build_registry(
                script=project.script,
                config=None,
            )
        registry, namespace, script_components = registry_cache[cache_key]
        dataset_record = _select_record(
            registry,
            "dataset",
            name=project.data.dataset,
            version=project.data.version,
            script_components=script_components,
        )
        test_record = _select_record(
            registry,
            "test",
            name=project.test,
            version=project.test_version,
            plugin=project.plugin,
            script_components=script_components,
        )
        evaluator_record = _select_record(
            registry,
            "evaluator",
            name=project.scoring.evaluator,
            version=project.scoring.evaluator_version,
            plugin=project.plugin,
            mode=domain_mode,
            script_components=script_components,
        )
        if project.scoring.metrics and not _declares_metrics(
            evaluator_record,
            project.scoring.metrics,
            None,
        ):
            raise CliError(
                f"Evaluator {evaluator_record.ref.artifact_id!r} does not "
                "declare the metrics listed in project scoring config"
            )
        aggregator_args = argparse.Namespace(
            aggregator=project.scoring.aggregator,
            aggregator_version=project.scoring.aggregator_version,
        )
        aggregator_record = _select_aggregator(aggregator_args, registry)
        aggregator_ref = (
            aggregator_record.ref if aggregator_record is not None else None
        )
        target_args = argparse.Namespace(
            target=project.target.target,
            target_version=project.target.version,
            plugin=project.plugin,
            strict_lock=strict_lock,
        )
        target_key = (
            "target",
            project.script,
            project.mode,
            project.target.target,
            project.target.version,
            project.plugin,
            canonical_json(project.target.config)
            if project.target.config is not None
            else None,
            project.target.fingerprint,
            strict_lock,
        )
        if plan.reuse_targets and target_key in target_cache:
            target, target_ref = target_cache[target_key]
        else:
            target, target_ref = _resolve_cli_target(
                target_args,
                registry,
                namespace,
                script_components,
                project.target.config,
            )
            if plan.reuse_targets:
                target_cache[target_key] = (target, target_ref)
        target_fp = (
            project.target.fingerprint
            if project.target.fingerprint is not None
            else compute_target_fingerprint(target, target_ref=target_ref)
        )
        runner = _plan_runner(project.runtime)
        expected_resources = _plan_expected_resources(
            project,
            registry,
            evaluator_record,
            strict_lock=strict_lock,
        )
        metric_refs = _plan_unique_metric_refs(evaluator_record)
        seed_values = list(project.runtime.seeds)
        if len(seed_values) != 1:
            raise CliError(
                f"Experiment {experiment.experiment_id!r} resolved seeds "
                f"{seed_values}; plans require exactly one seed per experiment "
                "(declare explicit seeds or split multi-seed experiments)"
            )
        seed_value = seed_values[0]
        run_dir = ledger.run_dir(experiment.run_id)
        run_record: dict[str, Any] = {
            "experiment_id": experiment.experiment_id,
            "base_id": experiment.base_id,
            "stage_id": experiment.stage_id,
            "run_id": experiment.run_id,
            "config_digest": config_digest,
            "metadata": dict(metadata),
            "axis_values": dict(experiment.axis_values),
            "manifest_path": str(run_dir / "manifest.json"),
            "report_path": str(run_dir / "report.json"),
        }
        context[experiment.run_id] = {
            "registry": registry,
            "aggregator_ref": aggregator_ref,
            "stage_id": experiment.stage_id,
            "experiment_id": experiment.experiment_id,
        }
        if run_dir.exists():
            if not (run_dir / "manifest.json").is_file():
                if rerun_failed:
                    ledger.prune(experiment.run_id, only_failed=True)
                else:
                    raise CliError(
                        f"Existing run directory {str(run_dir)!r} has no manifest; "
                        f"remove it with `evalkit prune {experiment.run_id}` or use "
                        "--rerun-failed"
                    )
            else:
                health = ledger.run_health(experiment.run_id)
                if health["state"] != "complete":
                    if rerun_failed:
                        ledger.prune(experiment.run_id, only_failed=True)
                    else:
                        raise CliError(
                            f"Existing run {experiment.run_id!r} is {health['state']} "
                            f"(failed={health['failed_count']}, timeout="
                            f"{health['timeout_count']}, metric_errors="
                            f"{health['metric_error_count']}, missing="
                            f"{health['missing_files']}); remove it with "
                            f"`evalkit prune {experiment.run_id} --failed-only` or "
                            "run the plan with --rerun-failed"
                        )
        if ledger.exists(experiment.run_id):
            health = ledger.run_health(experiment.run_id)
            if health["state"] == "complete":
                manifest = ledger.load_manifest(experiment.run_id)
                if stage.claim_scope == "confirmatory" and (
                    manifest.claim_scope != "confirmatory"
                    or not manifest.confirmatory_allowed
                ):
                    raise CliError(
                        f"Confirmatory stage {experiment.stage_id!r} cannot reuse "
                        f"run {experiment.run_id!r} created with claim_scope="
                        f"{manifest.claim_scope!r}, confirmatory_allowed="
                        f"{manifest.confirmatory_allowed!r}"
                    )
                raw_samples = call_factory(
                    dataset_record.target,
                    project.data.config,
                    label="Dataset",
                )
                samples = normalize_samples(raw_samples)
                expected_fields: dict[str, Any] = {
                    "benchmark_id": project.benchmark_id,
                    "seed": seed_value,
                    "dataset": dataset_record.ref.model_dump(mode="json"),
                    "dataset_content_digest": dataset_content_digest(samples),
                    "test": test_record.ref.model_dump(mode="json"),
                    "target": (
                        target_ref.model_dump(mode="json")
                        if target_ref is not None
                        else None
                    ),
                    "target_fingerprint": target_fp,
                    "evaluators": [evaluator_record.ref.model_dump(mode="json")],
                    "metrics": [ref.model_dump(mode="json") for ref in metric_refs],
                    "dataset_config": project.data.config,
                    "target_config": project.target.config,
                    "judge_config": project.scoring.judge_config,
                    "resources": [
                        ref.model_dump(mode="json") for ref in expected_resources
                    ],
                    "runtime_name": runner.runtime_name,
                    "runtime_config_digest": runtime_config_digest(
                        runner,
                        project.runtime.timeout_s,
                    ),
                    "env_digest": environment_digest(),
                }
                manifest_dump = manifest.model_dump(mode="json")
                differences = _plan_existing_run_differences(
                    manifest_dump=manifest_dump,
                    expected=expected_fields,
                )
                if differences:
                    raise CliError(
                        f"Existing run {experiment.run_id!r} does not match plan "
                        f"experiment {experiment.experiment_id!r} "
                        f"(differing fields: {', '.join(differences)}); use a "
                        "different run_id, prune the run, or use --rerun-failed "
                        "when the run failed"
                    )
                report = ledger.load_report(experiment.run_id)
                run_record["action"] = "reused"
                run_record["status"] = health["state"]
                run_record["metric_summary"] = _metric_summary(report)
                run_record["manifest_metadata"] = {
                    "stage_id": manifest.stage_id,
                    "experiment_id": manifest.experiment_id,
                    "family_id": manifest.family_id,
                    "claim_scope": manifest.claim_scope,
                    "confirmatory_allowed": manifest.confirmatory_allowed,
                    "tags": list(manifest.tags),
                }
                return run_record
        result = eval_run(
            dataset=dataset_record.ref,
            test=test_record.ref,
            evaluator=evaluator_record.ref,
            target=target,
            target_ref=target_ref,
            seeds=[seed_value],
            benchmark_id=project.benchmark_id,
            runner=runner,
            ledger=ledger,
            registry=registry,
            strict_lock=strict_lock,
            run_id=experiment.run_id,
            judge_config=project.scoring.judge_config,
            dataset_config=project.data.config,
            target_config=project.target.config,
            resources=project.data.resources,
            resource_base_dir=project.root,
            target_fingerprint=project.target.fingerprint,
            aggregator=aggregator_ref,
            stage_id=metadata["stage_id"],
            experiment_id=metadata["experiment_id"],
            family_id=metadata["family_id"],
            claim_scope=metadata["claim_scope"],
            confirmatory_allowed=metadata["confirmatory_allowed"],
            tags=metadata["tags"],
            rerun_failed=False,
        )
        run_record["action"] = "executed"
        run_record["status"] = ledger.run_health(experiment.run_id)["state"]
        run_record["metric_summary"] = _metric_summary(result.report)
        run_record["manifest_metadata"] = dict(metadata)
        return run_record
    finally:
        if domain_mode is not None:
            if previous_mode is None:
                os.environ.pop("EVALKIT_CLI_MODE", None)
            else:
                os.environ["EVALKIT_CLI_MODE"] = previous_mode


def _merged_plan_registry(context: Mapping[str, Any], run_ids: Sequence[str]) -> ComponentRegistry:
    merged = ComponentRegistry()
    for run_id in run_ids:
        entry = context.get(run_id)
        if entry is None:
            continue
        source = entry["registry"]
        for record in source.components():
            try:
                merged.register(
                    record.kind,
                    record.ref,
                    record.target,
                    metadata=dict(record.metadata),
                )
            except EvalKitError as exc:
                raise CliError(
                    f"Cannot merge component registries for comparison: {exc}"
                ) from exc
    return merged


def _plan_family_contrasts(plan: Any, family: str) -> list[tuple[str, Any]]:
    return [
        (contrast_id, contrast)
        for contrast_id, contrast in plan.contrasts.items()
        if contrast.family == family
    ]


def _plan_family_payload(
    *,
    plan: Any,
    family: str,
    run_by_experiment: Mapping[str, str],
    ledger: ExperimentLedger,
    context: Mapping[str, Any],
    strict_lock: bool,
    bootstrap_resamples: int,
    bootstrap_seed: int,
) -> dict[str, Any]:
    contrasts = _plan_family_contrasts(plan, family)
    if not contrasts:
        raise CliError(f"Unknown contrast family: {family!r}")
    contrast_payload: list[dict[str, str]] = []
    run_ids: list[str] = []
    missing_runs: list[str] = []
    for contrast_id, contrast in contrasts:
        baseline = run_by_experiment.get(contrast.baseline)
        candidate = run_by_experiment.get(contrast.candidate)
        if baseline is None or candidate is None:
            raise CliError(
                f"Contrast {contrast_id!r} references an unknown experiment"
            )
        contrast_payload.append(
            {"id": contrast_id, "baseline": baseline, "candidate": candidate}
        )
        for run_id in (baseline, candidate):
            if run_id not in run_ids:
                run_ids.append(run_id)
            if not ledger.exists(run_id) and run_id not in missing_runs:
                missing_runs.append(run_id)
    if missing_runs:
        return {
            "family_id": family,
            "status": "incomplete",
            "reason": f"missing persisted runs: {missing_runs}",
            "correction": contrasts[0][1].correction,
            "size": 0,
            "contrasts": contrast_payload,
            "tests": [],
        }
    metric_lists = [tuple(contrast.metrics) for _, contrast in contrasts]
    if all(not item for item in metric_lists):
        metrics_filter: list[str] | None = None
    elif len(set(metric_lists)) == 1:
        metrics_filter = list(metric_lists[0])
    else:
        raise CliError(
            f"Contrasts in family {family!r} must declare the same metrics list "
            "or leave it empty"
        )
    aggregator_refs = {
        context[run_id]["aggregator_ref"]
        for run_id in run_ids
        if run_id in context
    }
    if len(aggregator_refs) > 1:
        raise CliError(
            f"Contrast family {family!r} mixes different aggregator overrides; "
            "split the family"
        )
    aggregator_ref = next(iter(aggregator_refs), None)
    registry = _merged_plan_registry(context, run_ids)
    comparison = ledger.compare(
        run_ids,
        strict_lock=strict_lock,
        registry=registry,
        aggregator=aggregator_ref,
        family=family,
        contrasts=contrast_payload,
        correction=contrasts[0][1].correction,
        bootstrap_resamples=bootstrap_resamples,
        bootstrap_seed=bootstrap_seed,
        metrics=metrics_filter,
    )
    payload = comparison.family
    if payload is None:  # pragma: no cover - defensive
        raise CliError(f"Family comparison produced no payload for {family!r}")
    payload = dict(payload)
    payload["status"] = "ok"
    return payload


def _plan_gate_result(
    gate: Any,
    *,
    stage_id: str,
    family_payload: Mapping[str, Any],
) -> dict[str, Any]:
    contrast_id = gate.contrast
    matching = [
        test
        for test in family_payload.get("tests", [])
        if test.get("contrast") == contrast_id
    ]
    if not matching:
        return {
            "id": gate.id or f"{contrast_id}:{gate.metric}",
            "contrast": contrast_id,
            "metric": gate.metric,
            "stage_id": stage_id,
            "passed": False,
            "reasons": [
                f"family {family_payload.get('family_id')!r} is incomplete or has "
                f"no tests for contrast {contrast_id!r}"
            ],
            "conditions": [],
        }
    selected = None
    for test in matching:
        metric_id = test.get("metric_id")
        metric_key = test.get("metric")
        version = test.get("version")
        if gate.metric in (
            metric_id,
            metric_key,
            f"{metric_id}@{version}",
        ):
            selected = test
            break
    if selected is None:
        return {
            "id": gate.id or f"{contrast_id}:{gate.metric}",
            "contrast": contrast_id,
            "metric": gate.metric,
            "stage_id": stage_id,
            "passed": False,
            "reasons": [
                f"metric {gate.metric!r} not found in contrast {contrast_id!r}"
            ],
            "conditions": [],
        }
    paired = selected.get("paired", {})
    delta = paired.get("mean_diff")
    candidate_value = paired.get("candidate_value")
    baseline_value = paired.get("baseline_value")
    p_adjusted = selected.get("p_adjusted")
    conditions: list[dict[str, Any]] = []
    reasons: list[str] = []

    def add_condition(name: str, expected: Any, actual: Any) -> None:
        passed = bool(expected)
        conditions.append(
            {
                "name": name,
                "actual": actual,
                "passed": passed,
            }
        )
        if not passed:
            reasons.append(f"{name} failed (actual={actual!r})")

    if gate.require_no_errors:
        errors = paired.get("error_counts") or {}
        error_total = sum(int(value or 0) for value in errors.values())
        add_condition("no_metric_errors", error_total == 0, error_total)
        add_condition("paired_samples_present", int(paired.get("n") or 0) > 0, paired.get("n"))
    if gate.min_delta is not None:
        add_condition(
            "min_delta",
            delta is not None and delta >= gate.min_delta,
            delta,
        )
    if gate.max_delta is not None:
        add_condition(
            "max_delta",
            delta is not None and delta <= gate.max_delta,
            delta,
        )
    if gate.min_value is not None:
        add_condition(
            "min_value",
            candidate_value is not None and candidate_value >= gate.min_value,
            candidate_value,
        )
    if gate.max_value is not None:
        add_condition(
            "max_value",
            candidate_value is not None and candidate_value <= gate.max_value,
            candidate_value,
        )
    if gate.max_p_adjusted is not None:
        add_condition(
            "max_p_adjusted",
            p_adjusted is not None and p_adjusted <= gate.max_p_adjusted,
            p_adjusted,
        )
    passed = all(item["passed"] for item in conditions)
    return {
        "id": gate.id or f"{contrast_id}:{gate.metric}",
        "contrast": contrast_id,
        "metric": gate.metric,
        "stage_id": stage_id,
        "passed": passed,
        "reasons": reasons,
        "conditions": conditions,
        "mean_diff": delta,
        "baseline_value": baseline_value,
        "candidate_value": candidate_value,
        "p_value": selected.get("p_value"),
        "p_adjusted": p_adjusted,
        "p_holm": selected.get("p_holm"),
        "p_bh": selected.get("p_bh"),
    }


def _plan_stage_order(plan: Any) -> list[str]:
    ordered: list[str] = []
    remaining = list(plan.stages)
    while remaining:
        progressed = False
        for stage_id in list(remaining):
            dependencies = plan.stages[stage_id].depends_on
            if all(dependency in ordered for dependency in dependencies):
                ordered.append(stage_id)
                remaining.remove(stage_id)
                progressed = True
        if not progressed:
            raise CliError("Plan stages contain a dependency cycle")
    return ordered


def _cmd_plan(args: argparse.Namespace) -> int:
    plan_path = Path(args.plan)
    if not plan_path.is_file():
        raise CliError(f"Plan file not found: {plan_path}")
    plan = load_plan(plan_path)
    plan_root = plan_path.resolve().parent
    project_path = Path(plan.project)
    if not project_path.is_absolute():
        project_path = plan_root / project_path
    project_base = load_project(project_path)
    strict_lock = bool(getattr(args, "strict_lock", False) or plan.strict_lock)
    if getattr(args, "output_dir", None) is not None:
        output_dir = Path(args.output_dir)
    elif plan.output_dir is not None:
        output_dir = Path(_plan_relative(plan_root, plan.output_dir))
    else:
        output_dir = Path(_plan_relative(project_base.root, project_base.runtime.output_dir))
    ledger = ExperimentLedger(output_dir)
    expanded = expand_plan_experiments(plan)
    expanded_infos: list[dict[str, Any]] = []
    for experiment in expanded:
        project = _plan_experiment_project(project_base, experiment, plan_root)
        metadata = _plan_experiment_metadata(plan, experiment)
        digest = _plan_config_digest(
            plan=plan,
            project_path=project_path,
            project=project,
            metadata=metadata,
        )
        expanded_infos.append(
            {
                "experiment": experiment,
                "project": project,
                "metadata": metadata,
                "digest": digest,
            }
        )
    canonical_by_digest: dict[str, dict[str, Any]] = {}
    alias_of: dict[str, str] = {}
    run_by_experiment: dict[str, str] = {}
    info_by_experiment: dict[str, dict[str, Any]] = {}
    for info in expanded_infos:
        experiment = info["experiment"]
        info_by_experiment[experiment.experiment_id] = info
        digest = info["digest"]
        existing = canonical_by_digest.get(digest)
        if existing is None:
            canonical_by_digest[digest] = info
            run_by_experiment[experiment.experiment_id] = experiment.run_id
            continue
        existing_exp = existing["experiment"]
        if (
            experiment.spec.run_id is not None
            and existing_exp.run_id != experiment.run_id
        ):
            raise CliError(
                f"Experiments {existing_exp.experiment_id!r} and "
                f"{experiment.experiment_id!r} resolve to the same configuration "
                f"but declare different run_ids ({existing_exp.run_id!r} vs "
                f"{experiment.run_id!r})"
            )
        alias_of[experiment.experiment_id] = existing_exp.experiment_id
        run_by_experiment[experiment.experiment_id] = existing_exp.run_id
    for info in canonical_by_digest.values():
        seeds = list(info["project"].runtime.seeds)
        if len(seeds) != 1:
            raise CliError(
                f"Experiment {info['experiment'].experiment_id!r} resolved seeds "
                f"{seeds}; plans require exactly one seed per experiment"
            )
    registry_cache: dict[tuple[Any, ...], Any] = {}
    target_cache: dict[tuple[Any, ...], Any] = {}
    context: dict[str, Any] = {}
    canonical_results: dict[str, dict[str, Any]] = {}
    experiment_records: dict[str, dict[str, Any]] = {}
    stage_order = _plan_stage_order(plan)
    stage_reports: dict[str, dict[str, Any]] = {}
    stage_reports_ordered: list[dict[str, Any]] = []
    bootstrap_resamples = getattr(args, "bootstrap_resamples", 2000)
    bootstrap_seed = getattr(args, "bootstrap_seed", 42)
    rerun_failed = bool(getattr(args, "rerun_failed", False))
    family_cache: dict[str, dict[str, Any]] = {}

    def family_for_name(family: str) -> dict[str, Any]:
        if family not in family_cache:
            family_cache[family] = _plan_family_payload(
                plan=plan,
                family=family,
                run_by_experiment=run_by_experiment,
                ledger=ledger,
                context=context,
                strict_lock=strict_lock,
                bootstrap_resamples=bootstrap_resamples,
                bootstrap_seed=bootstrap_seed,
            )
        return family_cache[family]

    def family_is_ready(family: str) -> bool:
        contrasts = _plan_family_contrasts(plan, family)
        for _, contrast in contrasts:
            for experiment_id in (contrast.baseline, contrast.candidate):
                run_id = run_by_experiment.get(experiment_id)
                if run_id is None or not ledger.exists(run_id):
                    return False
        return True

    for stage_id in stage_order:
        stage = plan.stages[stage_id]
        stage_record: dict[str, Any] = {
            "stage_id": stage_id,
            "claim_scope": stage.claim_scope,
            "confirmatory_allowed": stage.resolved_confirmatory_allowed(),
            "status": stage.status,
            "depends_on": list(stage.depends_on),
            "family_id": stage.family_id or plan.family_id or plan.plan_id,
            "tags": list(stage.tags),
            "state": None,
            "reason": stage.reason,
            "experiments": [],
            "gates": [],
        }
        stage_experiments = [
            info for info in expanded_infos if info["experiment"].stage_id == stage_id
        ]
        if stage.status == "blocked":
            stage_record["state"] = "blocked"
            stage_record["reason"] = stage.reason or "stage declared blocked"
            for info in stage_experiments:
                exp = info["experiment"]
                experiment_records[exp.experiment_id] = {
                    "experiment_id": exp.experiment_id,
                    "base_id": exp.base_id,
                    "stage_id": exp.stage_id,
                    "run_id": run_by_experiment[exp.experiment_id],
                    "action": "skipped",
                    "config_digest": info["digest"],
                    "metadata": info["metadata"],
                }
                stage_record["experiments"].append(experiment_records[exp.experiment_id])
            stage_reports[stage_id] = stage_record
            stage_reports_ordered.append(stage_record)
            continue
        if stage.status == "external":
            stage_record["state"] = "external"
            stage_record["reason"] = stage.reason or "external protocol boundary"
            for info in stage_experiments:
                exp = info["experiment"]
                experiment_records[exp.experiment_id] = {
                    "experiment_id": exp.experiment_id,
                    "base_id": exp.base_id,
                    "stage_id": exp.stage_id,
                    "run_id": run_by_experiment[exp.experiment_id],
                    "action": "skipped",
                    "config_digest": info["digest"],
                    "metadata": info["metadata"],
                }
                stage_record["experiments"].append(experiment_records[exp.experiment_id])
            stage_reports[stage_id] = stage_record
            stage_reports_ordered.append(stage_record)
            continue
        blocked_dependencies = [
            (dependency, stage_reports[dependency]["state"])
            for dependency in stage.depends_on
            if stage_reports[dependency]["state"] != "passed"
        ]
        if blocked_dependencies:
            stage_record["state"] = "blocked"
            stage_record["reason"] = "blocked by dependency stage(s): " + ", ".join(
                f"{dependency}={state}"
                for dependency, state in blocked_dependencies
            )
            for info in stage_experiments:
                exp = info["experiment"]
                experiment_records[exp.experiment_id] = {
                    "experiment_id": exp.experiment_id,
                    "base_id": exp.base_id,
                    "stage_id": exp.stage_id,
                    "run_id": run_by_experiment[exp.experiment_id],
                    "action": "skipped",
                    "config_digest": info["digest"],
                    "metadata": info["metadata"],
                }
                stage_record["experiments"].append(experiment_records[exp.experiment_id])
            stage_reports[stage_id] = stage_record
            stage_reports_ordered.append(stage_record)
            continue
        for info in stage_experiments:
            experiment = info["experiment"]
            alias_target = alias_of.get(experiment.experiment_id)
            if alias_target is not None:
                canonical_record = experiment_records[alias_target]
                record = {
                    **canonical_record,
                    "experiment_id": experiment.experiment_id,
                    "base_id": experiment.base_id,
                    "action": "deduplicated",
                    "alias_of": alias_target,
                    "config_digest": info["digest"],
                    "metadata": info["metadata"],
                }
                experiment_records[experiment.experiment_id] = record
                stage_record["experiments"].append(record)
                continue
            canonical = canonical_by_digest[info["digest"]]["experiment"]
            if canonical.experiment_id in canonical_results:
                record = dict(canonical_results[canonical.experiment_id])
                record["experiment_id"] = experiment.experiment_id
                record["base_id"] = experiment.base_id
                record["action"] = "reused"
                experiment_records[experiment.experiment_id] = record
                stage_record["experiments"].append(record)
                continue
            record = _run_plan_experiment(
                plan=plan,
                plan_root=plan_root,
                project_path=project_path,
                project=info["project"],
                experiment=canonical,
                metadata=info["metadata"],
                config_digest=info["digest"],
                ledger=ledger,
                registry_cache=registry_cache,
                target_cache=target_cache,
                context=context,
                rerun_failed=rerun_failed,
                strict_lock=strict_lock,
            )
            canonical_results[canonical.experiment_id] = record
            experiment_records[canonical.experiment_id] = record
            stage_record["experiments"].append(record)
        gate_results: list[dict[str, Any]] = []
        for gate in stage.gates:
            contrast = plan.contrasts.get(gate.contrast)
            if contrast is None:
                gate_results.append(
                    {
                        "id": gate.id or f"{gate.contrast}:{gate.metric}",
                        "contrast": gate.contrast,
                        "metric": gate.metric,
                        "stage_id": stage_id,
                        "passed": False,
                        "reasons": ["gate references an unknown contrast"],
                        "conditions": [],
                    }
                )
                continue
            if not family_is_ready(contrast.family):
                gate_results.append(
                    {
                        "id": gate.id or f"{gate.contrast}:{gate.metric}",
                        "contrast": gate.contrast,
                        "metric": gate.metric,
                        "stage_id": stage_id,
                        "passed": False,
                        "reasons": [
                            f"contrast family {contrast.family!r} runs are not all persisted yet"
                        ],
                        "conditions": [],
                    }
                )
                continue
            payload = family_for_name(contrast.family)
            gate_results.append(
                _plan_gate_result(
                    gate,
                    stage_id=stage_id,
                    family_payload=payload,
                )
            )
        if stage.gates and any(not item["passed"] for item in gate_results):
            stage_record["state"] = "gated"
            stage_record["reason"] = "gate failed: " + ", ".join(
                item["id"] for item in gate_results if not item["passed"]
            )
        else:
            stage_record["state"] = "passed"
        stage_record["gates"] = gate_results
        stage_reports[stage_id] = stage_record
        stage_reports_ordered.append(stage_record)

    families_payload: dict[str, Any] = {}
    if plan.contrasts:
        family_names: list[str] = []
        for contrast in plan.contrasts.values():
            if contrast.family not in family_names:
                family_names.append(contrast.family)
        for family in family_names:
            families_payload[family] = family_for_name(family)

    run_references: dict[str, dict[str, list[str]]] = {}
    for record in experiment_records.values():
        run_id = record["run_id"]
        entry = run_references.setdefault(
            run_id,
            {"stages": [], "experiments": []},
        )
        stage_id = record["stage_id"]
        if stage_id not in entry["stages"]:
            entry["stages"].append(stage_id)
        exp_id = record["experiment_id"]
        if exp_id not in entry["experiments"]:
            entry["experiments"].append(exp_id)
    gated = any(
        stage_record["state"] == "gated"
        for stage_record in stage_reports_ordered
    )
    report = {
        "schema_version": "1.0.0",
        "plan_id": plan.plan_id,
        "plan_path": str(plan_path.resolve()),
        "project": str(project_path.resolve()),
        "output_dir": str(ledger.root.resolve()),
        "claim_scope_default": None,
        "stages": stage_reports_ordered,
        "experiments": [
            experiment_records[info["experiment"].experiment_id]
            for info in expanded_infos
            if info["experiment"].experiment_id in experiment_records
        ],
        "runs": run_references,
        "families": families_payload,
        "summary": {
            "stage_count": len(stage_reports_ordered),
            "passed_stages": sum(
                1 for item in stage_reports_ordered if item["state"] == "passed"
            ),
            "gated_stages": sum(
                1 for item in stage_reports_ordered if item["state"] == "gated"
            ),
            "blocked_stages": sum(
                1 for item in stage_reports_ordered if item["state"] == "blocked"
            ),
            "external_stages": sum(
                1 for item in stage_reports_ordered if item["state"] == "external"
            ),
            "executed_experiments": sum(
                1 for item in experiment_records.values() if item["action"] == "executed"
            ),
            "reused_experiments": sum(
                1 for item in experiment_records.values() if item["action"] == "reused"
            ),
            "deduplicated_experiments": sum(
                1 for item in experiment_records.values() if item["action"] == "deduplicated"
            ),
            "gates_passed": sum(
                1
                for item in stage_reports_ordered
                for gate in item["gates"]
                if gate["passed"]
            ),
            "gates_failed": sum(
                1
                for item in stage_reports_ordered
                for gate in item["gates"]
                if not gate["passed"]
            ),
            "families": len(families_payload),
        },
    }
    report_path = ledger.root.parent / "plans" / plan.plan_id / "report.json"
    _write_output_file(
        report_path,
        json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
    )
    payload = {
        "status": "gated" if gated else "ok",
        "command": "plan",
        "plan_id": plan.plan_id,
        "report_path": str(report_path),
        "report": report,
    }
    _emit(payload, output_path=getattr(args, "output", None))
    return 1 if gated else 0


def _cmd_prune(args: argparse.Namespace) -> int:
    _apply_common_project_context(args)
    ledger = ExperimentLedger(Path(args.output_dir))
    results = ledger.prune(
        list(args.run_ids),
        only_failed=bool(getattr(args, "failed_only", False)),
        dry_run=bool(getattr(args, "dry_run", False)),
    )
    payload = {
        "status": "ok",
        "command": "prune",
        "pruned": results,
    }
    _emit(payload, output_path=getattr(args, "output", None))
    return 0


def _json_safe(value: Any) -> Any:
    if hasattr(value, "model_dump"):
        return value.model_dump(mode="json")
    if isinstance(value, Mapping):
        return {str(key): _json_safe(item) for key, item in value.items()}
    if isinstance(value, (list, tuple, set, frozenset)):
        return [_json_safe(item) for item in value]
    if isinstance(value, (str, int, float, bool)) or value is None:
        return value
    return str(value)


def _read_document(path: Path) -> dict[str, Any]:
    if not path.is_file():
        raise CliError(f"Benchmark file not found: {path}")
    text = path.read_text(encoding="utf-8")
    try:
        payload = json.loads(text) if path.suffix.lower() == ".json" else yaml.safe_load(text)
    except Exception as exc:  # noqa: BLE001 - parse errors are usage errors
        raise CliError(f"Invalid benchmark document {path}: {exc}") from exc
    if not isinstance(payload, Mapping):
        raise CliError("Benchmark document must decode to a mapping")
    return dict(payload)


def _lock_ref(
    raw: Any,
    kind: str,
    registry: ComponentRegistry,
    *,
    strict_lock: bool = True,
) -> dict[str, Any]:
    if not isinstance(raw, Mapping):
        raise CliError(f"Benchmark {kind} reference must be a mapping")
    artifact_id = raw.get("artifact_id")
    if not isinstance(artifact_id, str) or not artifact_id:
        raise CliError(f"Benchmark {kind} reference requires artifact_id")
    version = raw.get("version")
    if raw.get("digest"):
        try:
            ref = ArtifactRef.model_validate(dict(raw))
        except Exception as exc:  # noqa: BLE001 - schema error
            raise CliError(f"Invalid {kind} ArtifactRef: {exc}") from exc
        registry.resolve_ref(ref, kind=kind, strict_lock=strict_lock)  # type: ignore[arg-type]
        return ref.model_dump(mode="json")
    record = _resolve_named_record(
        registry,
        artifact_id,
        kind,
        version if isinstance(version, str) else None,
    )
    return record.ref.model_dump(mode="json")


def _lock_resources(
    raw_resources: Any,
    base_dir: str | Path | None,
) -> list[dict[str, Any]]:
    if raw_resources is None:
        return []
    if not isinstance(raw_resources, list):
        raise CliError("Benchmark resources must be a list")
    base = Path(base_dir) if base_dir is not None else Path.cwd()
    locked: list[dict[str, Any]] = []
    for item in raw_resources:
        if not isinstance(item, Mapping):
            raise CliError("Resource declaration must be a mapping")
        payload = dict(item)
        if not payload.get("digest"):
            path_value = payload.get("path")
            if not isinstance(path_value, str) or not path_value:
                raise CliError("Resource declaration requires path to compute digest")
            source = (base / path_value).resolve()
            try:
                source.relative_to(base.resolve())
            except ValueError as exc:
                raise CliError(f"Resource path escapes base directory: {path_value}") from exc
            if source.is_dir():
                resource_id = payload.get("resource_id")
                version = payload.get("version")
                if not isinstance(resource_id, str) or not isinstance(version, str):
                    raise CliError(
                        "Directory resource declaration requires resource_id and version"
                    )
                try:
                    ref = build_resource_set(
                        resource_id,
                        version,
                        path_value,
                        base_dir=base,
                    )
                except EvalKitError as exc:
                    raise CliError(str(exc)) from exc
                locked.append(ref.model_dump(mode="json"))
                continue
            if not source.is_file():
                raise CliError(f"Resource file not found: {path_value}")
            payload["digest"] = sha256_file(source)
        try:
            ref = ResourceRef.model_validate(payload)
        except Exception as exc:  # noqa: BLE001 - schema error
            raise CliError(f"Invalid resource declaration: {exc}") from exc
        locked.append(ref.model_dump(mode="json"))
    return locked


def _locked_dataset_content_digest(
    raw: Mapping[str, Any],
    locked: Mapping[str, Any],
    registry: ComponentRegistry,
    *,
    resource_base_dir: str | Path | None,
    project_root: str | Path | None,
) -> str:
    try:
        ref = ArtifactRef.model_validate(dict(locked["dataset"]))
        record = registry.resolve_ref(ref, kind="dataset", strict_lock=True)
    except Exception as exc:  # noqa: BLE001 - fail as CLI usage/lock error
        raise CliError(f"Cannot resolve dataset for content digest: {exc}") from exc
    if locked.get("resources"):
        try:
            validate_resources(
                locked.get("resources"),
                base_dir=resource_base_dir,
            )
        except EvalKitError as exc:
            raise CliError(f"Cannot validate locked resources: {exc}") from exc
    config = raw.get("dataset_config")
    if config is not None and not isinstance(config, Mapping):
        raise CliError("Benchmark dataset_config must be a mapping")
    try:
        raw_samples = call_factory(
            record.target,
            dict(config) if isinstance(config, Mapping) else None,
            label="Dataset",
            project_root=project_root,
        )
        samples = normalize_samples(raw_samples)
    except EvalKitError as exc:
        raise CliError(f"Cannot compute dataset content digest: {exc}") from exc
    return dataset_content_digest(samples)


def _prepare_locked_benchmark(
    raw: Mapping[str, Any],
    registry: ComponentRegistry,
    *,
    resource_base_dir: str | Path | None = None,
    include_content_digest: bool = False,
    project_judge_config: Mapping[str, Any] | None = None,
    project_root: str | Path | None = None,
) -> dict[str, Any]:
    locked = dict(raw)
    locked["dataset"] = _lock_ref(raw.get("dataset"), "dataset", registry)
    locked["test"] = _lock_ref(raw.get("test"), "test", registry)
    if raw.get("target") is not None:
        locked["target"] = _lock_ref(raw["target"], "target", registry)
    if raw.get("aggregator") is not None:
        locked["aggregator"] = _lock_ref(raw["aggregator"], "aggregator", registry)
    if "evaluators" in raw:
        raw_evaluators = raw.get("evaluators") or []
        if not isinstance(raw_evaluators, list):
            raise CliError("Benchmark evaluators must be a list")
        locked["evaluators"] = [
            _lock_ref(item, "evaluator", registry)
            for item in raw_evaluators
        ]
    if raw.get("metrics") is not None:
        raw_metrics = raw.get("metrics") or []
        if not isinstance(raw_metrics, list):
            raise CliError("Benchmark metrics must be a list")
        locked["metrics"] = [
            _lock_ref(item, "metric", registry)
            for item in raw_metrics
        ]
    if "resources" in raw:
        locked["resources"] = _lock_resources(
            raw.get("resources"),
            resource_base_dir,
        )
    if project_judge_config is not None and locked.get("judge_config") is None:
        locked["judge_config"] = dict(project_judge_config)
    if include_content_digest or "dataset_content_digest" in raw:
        locked["dataset_content_digest"] = _locked_dataset_content_digest(
            raw,
            locked,
            registry,
            resource_base_dir=resource_base_dir,
            project_root=project_root,
        )
    try:
        BenchmarkSpec.model_validate(dict(locked))
    except Exception as exc:  # noqa: BLE001 - schema error
        raise CliError(f"Invalid locked benchmark: {exc}") from exc
    return locked


def _expand_benchmark_paths(raw_paths: Sequence[str]) -> list[Path]:
    expanded: list[Path] = []
    seen: set[Path] = set()
    for raw in raw_paths:
        path = Path(raw)
        if path.is_dir():
            candidates: list[Path] = []
            for suffix in ("*.yaml", "*.yml", "*.json"):
                candidates.extend(sorted(path.glob(suffix)))
        else:
            candidates = [path]
        for candidate in candidates:
            resolved = candidate.resolve()
            if resolved in seen:
                continue
            seen.add(resolved)
            expanded.append(candidate)
    if not expanded:
        raise CliError("No benchmark files found")
    return expanded


def _cmd_lock(args: argparse.Namespace) -> int:
    project = load_project(args.project) if getattr(args, "project", None) else None
    if project is not None:
        if getattr(args, "script", None) is None and project.script:
            args.script = _project_path(project, project.script)
        if getattr(args, "plugin", None) is None and project.plugin:
            args.plugin = project.plugin
        if getattr(args, "resource_base_dir", None) is None:
            args.resource_base_dir = str(project.root)
    project_context_manager = _enter_project_context(project)
    try:
        config = _parse_json_object(getattr(args, "config", None), "config")
        registry, _namespace, _script_components = _build_registry(
            script=getattr(args, "script", None),
            config=config,
        )
        raw_benchmarks = getattr(args, "benchmark", None)
        if isinstance(raw_benchmarks, str):
            raw_benchmarks = [raw_benchmarks]
        if not raw_benchmarks:
            raise CliError("lock requires --benchmark")
        benchmark_paths = _expand_benchmark_paths(raw_benchmarks)
        if getattr(args, "output", None) and len(benchmark_paths) > 1:
            raise CliError("--output cannot be used when locking multiple benchmarks")
        locked_entries: list[dict[str, Any]] = []
        for benchmark_path in benchmark_paths:
            raw = _read_document(benchmark_path)
            locked = _prepare_locked_benchmark(
                raw,
                registry,
                resource_base_dir=getattr(args, "resource_base_dir", None),
                include_content_digest=bool(getattr(args, "content", False)),
                project_judge_config=(
                    project.scoring.judge_config if project is not None else None
                ),
                project_root=(
                    project.root
                    if project is not None
                    else getattr(args, "resource_base_dir", None)
                ),
            )
            rendered = yaml.safe_dump(locked, sort_keys=False, allow_unicode=True)
            locked_entries.append(
                {
                    "benchmark": benchmark_path,
                    "raw": raw,
                    "locked": locked,
                    "rendered": rendered,
                }
            )
    finally:
        _exit_project_context(project_context_manager)
    if getattr(args, "check", False):
        stale_results: list[tuple[Path, bool]] = []
        for entry in locked_entries:
            benchmark_path = entry["benchmark"]
            existing = benchmark_path.read_text(encoding="utf-8")
            stale_results.append((benchmark_path, existing != entry["rendered"]))
        stale_paths = [str(path) for path, stale in stale_results if stale]
        if stale_paths:
            payload = {
                "status": "error",
                "command": "lock",
                "benchmark": str(stale_results[0][0]),
                "benchmarks": [
                    {"benchmark": str(path), "stale": stale}
                    for path, stale in stale_results
                ],
                "stale": True,
            }
            _emit(payload)
            _emit_error(
                f"Locked benchmark(s) differ from generated lock: {', '.join(stale_paths)}; "
                "re-run `evalkit lock` to regenerate",
                error_type="StaleBenchmarkLock",
            )
            return 1
        payload = {
            "status": "ok",
            "command": "lock",
            "benchmark": str(stale_results[0][0]),
            "stale": False,
            "written": False,
        }
        if len(stale_results) > 1:
            payload["benchmarks"] = [
                {"benchmark": str(path), "stale": stale}
                for path, stale in stale_results
            ]
        _emit(payload)
        return 0
    single = len(locked_entries) == 1
    output_option = getattr(args, "output", None)
    write_mode = bool(output_option) or bool(getattr(args, "write", False))
    if not write_mode:
        if single:
            entry = locked_entries[0]
            output_path = Path(output_option) if output_option else entry["benchmark"]
            _emit(
                {
                    "status": "ok",
                    "command": "lock",
                    "benchmark": str(entry["benchmark"]),
                    "locked": entry["locked"],
                    "would_write": str(output_path),
                    "written": False,
                }
            )
        else:
            _emit(
                {
                    "status": "ok",
                    "command": "lock",
                    "benchmarks": [
                        {
                            "benchmark": str(entry["benchmark"]),
                            "locked": entry["locked"],
                            "would_write": str(entry["benchmark"]),
                            "written": False,
                        }
                        for entry in locked_entries
                    ],
                    "written": False,
                }
            )
        return 0
    written_entries: list[dict[str, Any]] = []
    for entry in locked_entries:
        benchmark_path = entry["benchmark"]
        output_path = Path(output_option) if output_option else benchmark_path
        output_path.write_text(entry["rendered"], encoding="utf-8")
        written_entries.append(
            {
                "benchmark": str(benchmark_path),
                "output": str(output_path),
                "written": True,
            }
        )
    if single:
        _emit(
            {
                "status": "ok",
                "command": "lock",
                **written_entries[0],
            }
        )
    else:
        _emit(
            {
                "status": "ok",
                "command": "lock",
                "benchmarks": written_entries,
                "written": True,
            }
        )
    return 0


def _validate_benchmark_payload(
    args: argparse.Namespace,
    benchmark_raw: str,
) -> dict[str, Any]:
    config = _parse_json_object(getattr(args, "config", None), "config")
    registry, _namespace, _script_components = _build_registry(
        script=getattr(args, "script", None),
        config=config,
    )
    spec = load_benchmark(benchmark_raw)
    active = registry
    dataset_record = active.resolve_ref(spec.dataset, kind="dataset", strict_lock=True)
    test_record = active.resolve_ref(spec.test, kind="test", strict_lock=True)
    target_digest = None
    if spec.target is not None:
        target_record = active.resolve_ref(spec.target, kind="target", strict_lock=True)
        target_digest = target_record.ref.digest
    evaluator_records = [
        active.resolve_ref(ref, kind="evaluator", strict_lock=True)
        for ref in spec.evaluators
    ]
    metric_refs = list(spec.metrics)
    for record in evaluator_records:
        for ref in record.metadata.get("metrics") or ():
            if ref not in metric_refs:
                metric_refs.append(ref)
    for ref in metric_refs:
        active.resolve_ref(ref, kind="metric", strict_lock=True)
    if spec.aggregator is not None:
        active.resolve_ref(spec.aggregator, kind="aggregator", strict_lock=True)
    effective_dataset_config = (
        config if config is not None else spec.dataset_config
    )
    raw_samples = call_factory(
        dataset_record.target,
        effective_dataset_config,
        label="Dataset",
        project_root=getattr(args, "resource_base_dir", None),
    )
    samples = normalize_samples(raw_samples)
    content_digest = dataset_content_digest(samples)
    if (
        spec.dataset_content_digest is not None
        and content_digest != spec.dataset_content_digest
    ):
        raise DigestMismatchError(
            "Dataset content does not match the locked dataset_content_digest: "
            f"expected {spec.dataset_content_digest}, got {content_digest}",
            expected=spec.dataset_content_digest,
            actual=content_digest,
        )
    resources = validate_resources(
        [*spec.resources, *_declared_resource_metadata(evaluator_records)],
        base_dir=getattr(args, "resource_base_dir", None),
    )
    config_root = Path(
        getattr(args, "resource_base_dir", None) or Path.cwd()
    ).resolve()
    config_diagnostics, resolved_paths = check_project_config_paths(
        config_root,
        {
            "data": effective_dataset_config,
            "target": (
                config if config is not None else spec.target_config
            ),
        },
    )
    config_errors = any(
        item["severity"] == "error" for item in config_diagnostics
    )
    return {
        "status": "error" if config_errors else "ok",
        "command": "validate",
        "benchmark_id": spec.benchmark_id,
        "dataset": spec.dataset.model_dump(mode="json"),
        "test": spec.test.model_dump(mode="json"),
        "target": spec.target.model_dump(mode="json") if spec.target else None,
        "target_digest": target_digest,
        "evaluators": [ref.model_dump(mode="json") for ref in spec.evaluators],
        "metrics": [ref.model_dump(mode="json") for ref in spec.metrics],
        "sample_count": len(samples),
        "dataset_content_digest": content_digest,
        "locked_dataset_content_digest": spec.dataset_content_digest,
        "resources": [ref.model_dump(mode="json") for ref in resources],
        "resolved_paths": resolved_paths,
        "diagnostics": config_diagnostics,
    }


def _resolve_project_component(
    registry: ComponentRegistry,
    kind: str,
    artifact_id: str | None,
    version: str | None,
    diagnostics: list[dict[str, Any]],
) -> ComponentRecord | None:
    if not artifact_id:
        return None
    try:
        return registry.resolve_ref(
            artifact_id,
            version,
            kind=kind,  # type: ignore[arg-type]
            strict_lock=version is not None,
        )
    except EvalKitError as exc:
        diagnostics.append(
            diagnostic(
                "component_unresolved",
                "error",
                f"Cannot resolve project {kind} component "
                f"{artifact_id}@{version or 'latest'}: {exc}",
                details={
                    "kind": kind,
                    "artifact_id": artifact_id,
                    "version": version,
                },
            )
        )
        return None


def _component_summary(record: ComponentRecord | None) -> dict[str, Any] | None:
    if record is None:
        return None
    return {
        "artifact_id": record.ref.artifact_id,
        "version": record.ref.version,
        "digest": record.ref.digest,
        "kind": record.kind,
    }


def _project_benchmark_diagnostics(
    *,
    project: ProjectConfig,
    benchmark_path: Path,
    registry: ComponentRegistry,
    components: Mapping[str, ComponentRecord | None],
    project_content_digest: str | None,
) -> tuple[list[dict[str, Any]], dict[str, Any] | None]:
    diagnostics: list[dict[str, Any]] = []
    display_path = str(benchmark_path)
    try:
        display_path = str(benchmark_path.resolve().relative_to(project.root))
    except ValueError:
        pass
    try:
        spec = load_benchmark(benchmark_path)
    except EvalKitError as exc:
        diagnostics.append(
            diagnostic(
                "benchmark_invalid",
                "error",
                f"Cannot load benchmark {benchmark_path}: {exc}",
                path=display_path,
            )
        )
        return diagnostics, None
    if spec.benchmark_id != project.benchmark_id:
        diagnostics.append(
            diagnostic(
                "benchmark_id_mismatch",
                "error",
                f"Project benchmark_id {project.benchmark_id!r} differs from "
                f"benchmark {display_path} benchmark_id {spec.benchmark_id!r}",
                path=display_path,
                details={
                    "project": project.benchmark_id,
                    "benchmark": spec.benchmark_id,
                },
            )
        )
    if not _json_equal(spec.judge_config, project.scoring.judge_config):
        diagnostics.append(
            diagnostic(
                "judge_config_mismatch",
                "error",
                f"Project judge_config differs from benchmark {display_path}",
                path=display_path,
                details={
                    "project": project.scoring.judge_config,
                    "benchmark": spec.judge_config,
                },
            )
        )
    if (
        spec.dataset_config is not None
        and project.data.config is not None
        and not _json_equal(spec.dataset_config, project.data.config)
    ):
        diagnostics.append(
            diagnostic(
                "dataset_config_differs",
                "warning",
                f"Benchmark {display_path} dataset_config differs from configs/data.yaml",
                path=display_path,
            )
        )
    if (
        spec.target_config is not None
        and project.target.config is not None
        and not _json_equal(spec.target_config, project.target.config)
    ):
        diagnostics.append(
            diagnostic(
                "target_config_differs",
                "warning",
                f"Benchmark {display_path} target_config differs from configs/target.yaml",
                path=display_path,
            )
        )
    ref_groups: dict[str, list[ArtifactRef]] = {
        "dataset": [spec.dataset],
        "test": [spec.test],
        "target": [spec.target] if spec.target is not None else [],
        "evaluator": list(spec.evaluators),
        "metric": list(spec.metrics),
        "aggregator": [spec.aggregator] if spec.aggregator is not None else [],
    }
    for kind, refs in ref_groups.items():
        project_record = components.get(kind)
        for ref in refs:
            try:
                registry.resolve_ref(ref, kind=kind, strict_lock=True)  # type: ignore[arg-type]
            except EvalKitError as exc:
                diagnostics.append(
                    diagnostic(
                        "benchmark_component_unresolved",
                        "error",
                        f"Cannot resolve benchmark {kind} {ref.artifact_id}@{ref.version}: {exc}",
                        path=display_path,
                        details={
                            "kind": kind,
                            "artifact_id": ref.artifact_id,
                            "version": ref.version,
                        },
                    )
                )
                continue
            if project_record is None:
                continue
            if ref.artifact_id == project_record.ref.artifact_id:
                if (
                    ref.version != project_record.ref.version
                    or ref.digest != project_record.ref.digest
                ):
                    diagnostics.append(
                        diagnostic(
                            "component_lock_mismatch",
                            "error",
                            f"Benchmark {kind} {ref.artifact_id}@{ref.version} "
                            f"differs from project-resolved "
                            f"{project_record.ref.artifact_id}@"
                            f"{project_record.ref.version}",
                            path=display_path,
                            details={
                                "kind": kind,
                                "benchmark": ref.model_dump(mode="json"),
                                "project": project_record.ref.model_dump(mode="json"),
                            },
                        )
                    )
            elif kind in ("dataset", "target", "test") or len(refs) == 1:
                diagnostics.append(
                    diagnostic(
                        "component_reference_differs",
                        "warning",
                        f"Benchmark {kind} reference {ref.artifact_id}@{ref.version} "
                        f"differs from project {kind} "
                        f"{project_record.ref.artifact_id}@{project_record.ref.version}",
                        path=display_path,
                        details={
                            "kind": kind,
                            "benchmark": ref.model_dump(mode="json"),
                            "project": project_record.ref.model_dump(mode="json"),
                        },
                    )
                )
    if (
        spec.dataset_content_digest is not None
        and project_content_digest is not None
        and spec.dataset_content_digest != project_content_digest
    ):
        diagnostics.append(
            diagnostic(
                "dataset_content_digest_mismatch",
                "error",
                f"Benchmark {display_path} locked dataset_content_digest differs "
                "from the project dataset content",
                path=display_path,
                details={
                    "benchmark": spec.dataset_content_digest,
                    "project": project_content_digest,
                },
            )
        )
    summary = {
        "path": display_path,
        "benchmark_id": spec.benchmark_id,
        "dataset_content_digest_locked": spec.dataset_content_digest,
        "diagnostic_count": len(diagnostics),
    }
    return diagnostics, summary


def _validate_project_payload(
    project_path: str | Path,
    *,
    command: str,
    explicit_benchmarks: Sequence[str] | None = None,
    strict: bool = False,
) -> tuple[dict[str, Any], int]:
    manifest = Path(project_path)
    diagnostics: list[dict[str, Any]] = []
    project: ProjectConfig | None = None
    try:
        project = load_project(manifest)
    except EvalKitError as exc:
        diagnostics.append(
            diagnostic(
                "manifest_invalid",
                "error",
                f"Invalid project manifest: {exc}",
                path=str(manifest),
            )
        )
        root = manifest.resolve().parent
    else:
        root = project.root
        diagnostics.extend(check_project_layout(root))
        diagnostics.extend(check_project_gitignore(root))
        raw_manifest: dict[str, Any] = {}
        if manifest.is_file():
            try:
                loaded = yaml.safe_load(manifest.read_text(encoding="utf-8"))
                if isinstance(loaded, Mapping):
                    raw_manifest = dict(loaded)
            except Exception:  # noqa: BLE001 - load_project already validated
                raw_manifest = {}
        for key in ("data", "target", "runtime", "scoring"):
            value = raw_manifest.get(key)
            if isinstance(value, str) and "${" not in value:
                candidate = Path(value)
                if not candidate.is_absolute():
                    candidate = root / candidate
                if not candidate.exists():
                    diagnostics.append(
                        diagnostic(
                            "manifest_file_missing",
                            "error",
                            f"evalkit.yaml {key} path does not exist: {value}",
                            path=str(manifest.resolve().relative_to(root))
                            if manifest.resolve().is_relative_to(root)
                            else str(manifest),
                            details={"key": key, "value": value},
                        )
                    )
        config_diagnostics, resolved_paths = check_project_config_paths(
            root,
            {
                "data": project.data.config,
                "target": project.target.config,
            },
        )
        diagnostics.extend(config_diagnostics)
        if project.script:
            script_path = Path(project.script)
            if not script_path.is_absolute():
                script_path = root / script_path
            if not script_path.is_file():
                diagnostics.append(
                    diagnostic(
                        "script_missing",
                        "error",
                        f"Project script does not exist: {project.script}",
                        path=project.script,
                    )
                )
    if project is None:
        payload = {
            "status": "error",
            "command": command,
            "project": str(manifest),
            "root": str(root),
            "diagnostics": diagnostics,
            "summary": {
                "errors": sum(1 for item in diagnostics if item["severity"] == "error"),
                "warnings": sum(
                    1 for item in diagnostics if item["severity"] == "warning"
                ),
            },
            "migration": migration_suggestions(root),
            "legacy_directories": detect_legacy_directories(root),
        }
        return payload, 1

    def add_diagnostics(items: Sequence[dict[str, Any]]) -> None:
        diagnostics.extend(items)

    resources_payload: list[dict[str, Any]] = []
    if project.data.resources:
        try:
            validated = validate_resources(
                project.data.resources,
                base_dir=root,
            )
            resources_payload = [
                ref.model_dump(mode="json") for ref in validated
            ]
        except EvalKitError as exc:
            diagnostics.append(
                diagnostic(
                    "resource_invalid",
                    "error",
                    f"Project resource validation failed: {exc}",
                    path="configs/data.yaml",
                )
            )
            resources_payload = [
                ref.model_dump(mode="json") for ref in project.data.resources
            ]

    registry: ComponentRegistry
    config = None
    script_value = project.script
    script_resolved: str | None = None
    if script_value:
        candidate = Path(script_value)
        if not candidate.is_absolute():
            candidate = root / candidate
        if candidate.is_file():
            script_resolved = str(candidate)
    project_context_manager = project_context(root)
    project_context_manager.__enter__()
    try:
        try:
            registry, _namespace, _script_components = _build_registry(
                script=script_resolved,
                config=config,
            )
        except Exception as exc:  # noqa: BLE001 - script import failures are diagnostics
            diagnostics.append(
                diagnostic(
                    "component_load_failed",
                    "error",
                    f"Cannot load project components: {exc}",
                )
            )
            registry = ComponentRegistry()
            register_builtin_target_test(registry)
        components: dict[str, ComponentRecord | None] = {
            "dataset": _resolve_project_component(
                registry,
                "dataset",
                project.data.dataset,
                project.data.version,
                diagnostics,
            ),
            "target": _resolve_project_component(
                registry,
                "target",
                project.target.target,
                project.target.version,
                diagnostics,
            ),
            "test": _resolve_project_component(
                registry,
                "test",
                project.test,
                project.test_version,
                diagnostics,
            ),
            "evaluator": _resolve_project_component(
                registry,
                "evaluator",
                project.scoring.evaluator,
                project.scoring.evaluator_version,
                diagnostics,
            ),
            "aggregator": _resolve_project_component(
                registry,
                "aggregator",
                project.scoring.aggregator,
                project.scoring.aggregator_version,
                diagnostics,
            ),
        }
        evaluator_record = components.get("evaluator")
        if (
            evaluator_record is not None
            and project.scoring.metrics
            and not _declares_metrics(
                evaluator_record,
                project.scoring.metrics,
                None,
            )
        ):
            diagnostics.append(
                diagnostic(
                    "metrics_mismatch",
                    "error",
                    "Evaluator does not declare the metrics listed in configs/scoring.yaml",
                    path="configs/scoring.yaml",
                    details={"metrics": list(project.scoring.metrics)},
                )
            )
        sample_count: int | None = None
        content_digest: str | None = None
        dataset_record = components.get("dataset")
        if dataset_record is not None:
            try:
                raw_samples = call_factory(
                    dataset_record.target,
                    project.data.config,
                    label="Dataset",
                    project_root=root,
                )
                samples = normalize_samples(raw_samples)
                sample_count = len(samples)
                content_digest = dataset_content_digest(samples)
            except Exception as exc:  # noqa: BLE001 - dataset failures are diagnostics
                diagnostics.append(
                    diagnostic(
                        "dataset_load_failed",
                        "error",
                        f"Cannot load project dataset: {exc}",
                        path="configs/data.yaml",
                    )
                )
        benchmark_paths = discover_benchmark_files(
            root,
            explicit_benchmarks,
        )
        benchmarks_checked: list[dict[str, Any]] = []
        for benchmark_path in benchmark_paths:
            benchmark_diagnostics, summary = _project_benchmark_diagnostics(
                project=project,
                benchmark_path=benchmark_path,
                registry=registry,
                components=components,
                project_content_digest=content_digest,
            )
            add_diagnostics(benchmark_diagnostics)
            if summary is not None:
                benchmarks_checked.append(summary)
        component_payload = {
            kind: _component_summary(record)
            for kind, record in components.items()
        }
        payload: dict[str, Any] = {
            "status": "ok",
            "command": command,
            "project": str(manifest.resolve()),
            "root": str(root),
            "name": project.name,
            "benchmark_id": project.benchmark_id,
            "diagnostics": diagnostics,
            "resolved_paths": resolved_paths,
            "components": component_payload,
            "resources": resources_payload,
            "sample_count": sample_count,
            "dataset_content_digest": content_digest,
            "benchmarks_checked": benchmarks_checked,
            "migration": migration_suggestions(root),
            "legacy_directories": detect_legacy_directories(root),
            "strict": strict,
        }
    finally:
        project_context_manager.__exit__(None, None, None)
    error_count = sum(1 for item in diagnostics if item["severity"] == "error")
    warning_count = sum(1 for item in diagnostics if item["severity"] == "warning")
    payload["summary"] = {
        "errors": error_count,
        "warnings": warning_count,
    }
    failed = error_count > 0 or (strict and warning_count > 0)
    if failed:
        payload["status"] = "error"
        return payload, 1
    return payload, 0


def _cmd_validate(args: argparse.Namespace) -> int:
    project_path = getattr(args, "project", None)
    benchmark_raw = getattr(args, "benchmark", None)
    if isinstance(benchmark_raw, str):
        benchmark_raw = [benchmark_raw]
    if project_path is None and not benchmark_raw:
        raise CliError("validate requires --benchmark or --project")
    if project_path is not None:
        payload, code = _validate_project_payload(
            project_path,
            command="validate",
            explicit_benchmarks=benchmark_raw,
            strict=bool(getattr(args, "strict", False)),
        )
        _emit(payload, output_path=getattr(args, "output", None))
        return code
    if len(benchmark_raw) == 1:
        payload = _validate_benchmark_payload(args, benchmark_raw[0])
        _emit(payload, output_path=getattr(args, "output", None))
        return 1 if payload["status"] == "error" else 0
    payloads = [
        _validate_benchmark_payload(args, item) for item in benchmark_raw
    ]
    combined_status = (
        "error"
        if any(item["status"] == "error" for item in payloads)
        else "ok"
    )
    combined = {
        "status": combined_status,
        "command": "validate",
        "benchmarks": payloads,
        "diagnostics": [],
    }
    _emit(combined, output_path=getattr(args, "output", None))
    return 1 if combined_status == "error" else 0


def _cmd_doctor(args: argparse.Namespace) -> int:
    project_path = getattr(args, "project", None)
    if project_path is None:
        candidate = Path.cwd() / "evalkit.yaml"
        if not candidate.is_file():
            candidate = project_paths().root / "evalkit.yaml"
        if not candidate.is_file():
            raise CliError("No evalkit.yaml found; pass --project PATH")
        project_path = str(candidate)
    payload, code = _validate_project_payload(
        project_path,
        command="doctor",
        explicit_benchmarks=None,
        strict=bool(getattr(args, "strict", False)),
    )
    _emit(payload, output_path=getattr(args, "output", None))
    return code


def _cmd_paths(args: argparse.Namespace) -> int:
    project_path = getattr(args, "project", None)
    if project_path is not None:
        project = load_project(project_path)
        paths = project_paths(project.root)
        manifest = str(Path(project_path).resolve())
    else:
        paths = project_paths()
        manifest_path = paths.root / "evalkit.yaml"
        manifest = str(manifest_path) if manifest_path.is_file() else None
    path_map = {
        key: str(value)
        for key, value in paths.as_dict().items()
    }
    payload = {
        "status": "ok",
        "command": "paths",
        "project": manifest,
        **path_map,
        "paths": path_map,
        "responsibilities": {
            "datasets": "raw, processed, golden, and manifests data roots",
            "reports": "generated evaluation reports and report templates",
            "outputs": "local runtime outputs and transient artifacts",
        },
    }
    _emit(payload, output_path=getattr(args, "output", None))
    return 0


def _parse_migration_maps(
    raw_maps: Sequence[str] | None,
    root: Path,
) -> list[tuple[str, str]]:
    mappings: list[tuple[str, str]] = []
    seen_sources: set[str] = set()
    for raw in raw_maps or ():
        text = str(raw)
        if "=" not in text:
            raise CliError(
                f"Invalid --map value {text!r}; expected SOURCE=DESTINATION"
            )
        source, destination = (part.strip() for part in text.split("=", 1))
        if not source or not destination:
            raise CliError(f"Invalid --map value {text!r}")
        for label, value in (("source", source), ("destination", destination)):
            path = Path(value)
            if path.is_absolute() or ".." in path.parts:
                raise CliError(
                    f"Migration {label} must be a project-relative path inside root: {value!r}"
                )
        if source in seen_sources:
            raise CliError(f"Duplicate migration source: {source!r}")
        seen_sources.add(source)
        mappings.append((source, destination))
    if mappings:
        return mappings
    return [
        (item["source"], item["destination"])
        for item in migration_suggestions(root)
    ]


def _cmd_migrate(args: argparse.Namespace) -> int:
    if getattr(args, "project", None):
        project = load_project(args.project)
        root = project.root
    else:
        root = Path.cwd().resolve()
        manifest = root / "evalkit.yaml"
        if manifest.is_file():
            root = load_project(manifest).root
    mappings = _parse_migration_maps(
        getattr(args, "map", None),
        root,
    )
    moves: list[dict[str, Any]] = []
    conflicts: list[dict[str, Any]] = []
    for source_rel, destination_rel in mappings:
        source = (root / source_rel).resolve()
        destination = (root / destination_rel).resolve()
        for candidate in (source, destination):
            try:
                candidate.relative_to(root)
            except ValueError as exc:
                raise CliError(
                    f"Migration path escapes project root: {candidate}"
                ) from exc
        if not source.exists():
            conflicts.append(
                {
                    "source": source_rel,
                    "destination": destination_rel,
                    "reason": "source_missing",
                }
            )
            continue
        if source.is_file():
            target_file = destination
            if destination.exists() and destination.is_dir():
                target_file = destination / source.name
            if target_file.exists():
                conflicts.append(
                    {
                        "source": source_rel,
                        "destination": str(target_file.relative_to(root)),
                        "reason": "destination_exists",
                    }
                )
            else:
                moves.append(
                    {
                        "source": source_rel,
                        "destination": str(target_file.relative_to(root)),
                    }
                )
            continue
        if destination.exists() and not destination.is_dir():
            conflicts.append(
                {
                    "source": source_rel,
                    "destination": destination_rel,
                    "reason": "destination_not_directory",
                }
            )
            continue
        for child in sorted(source.rglob("*"), key=lambda item: item.as_posix()):
            if not child.is_file():
                continue
            relative_child = child.relative_to(source)
            target_file = destination / relative_child
            move = {
                "source": str(child.relative_to(root)),
                "destination": str(target_file.relative_to(root)),
            }
            if target_file.exists():
                conflicts.append(
                    {
                        **move,
                        "reason": "destination_exists",
                    }
                )
            else:
                moves.append(move)
    apply = bool(getattr(args, "apply", False))
    applied_moves: list[dict[str, Any]] = []
    if apply and not conflicts and moves:
        source_dirs: set[Path] = set()
        for move in moves:
            source_file = root / move["source"]
            target_file = root / move["destination"]
            target_file.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(source_file), str(target_file))
            applied_moves.append(move)
            source_dirs.add(source_file.parent)
        for source_root_name, _ in mappings:
            source_root = (root / source_root_name).resolve()
            if source_root.is_dir():
                for directory in sorted(
                    source_root.rglob("*"),
                    key=lambda item: len(item.parts),
                    reverse=True,
                ):
                    if directory.is_dir() and not any(directory.iterdir()):
                        directory.rmdir()
                if not any(source_root.iterdir()):
                    source_root.rmdir()
        for directory in sorted(
            source_dirs,
            key=lambda item: len(item.parts),
            reverse=True,
        ):
            if directory.is_dir() and not any(directory.iterdir()):
                directory.rmdir()
    failed = bool(conflicts)
    payload = {
        "status": "error" if failed else "ok",
        "command": "migrate",
        "root": str(root),
        "dry_run": not apply,
        "applied": bool(apply and not conflicts),
        "mappings": [
            {"source": source, "destination": destination}
            for source, destination in mappings
        ],
        "moves": moves,
        "conflicts": conflicts,
        "applied_moves": applied_moves,
    }
    _emit(payload)
    return 1 if failed else 0


def _declared_resource_metadata(records: Sequence[ComponentRecord]) -> list[Any]:
    resources: list[Any] = []
    for record in records:
        metadata = record.metadata if isinstance(record.metadata, Mapping) else {}
        resources.extend(metadata.get("resources") or ())
    return resources


def _cmd_components(args: argparse.Namespace) -> int:
    config = _parse_json_object(getattr(args, "config", None), "config")
    registry, _namespace, _script_components = _build_registry(
        script=getattr(args, "script", None),
        config=config,
    )
    plugin = getattr(args, "plugin", None)
    kind = getattr(args, "kind", None)
    version = getattr(args, "version", None)
    action = getattr(args, "action", "list")
    if action == "describe":
        if not getattr(args, "artifact_id", None):
            raise CliError("components describe requires an artifact_id")
        try:
            if kind is not None:
                record = registry.resolve_ref(
                    args.artifact_id,
                    version,
                    kind=kind,  # type: ignore[arg-type]
                    strict_lock=version is not None,
                )
            else:
                matches = [
                    item
                    for item in registry.components()
                    if item.ref.artifact_id == args.artifact_id
                    and (version is None or item.ref.version == version)
                    and (plugin is None or _prefix_matches(item.ref.artifact_id, plugin))
                ]
                if not matches:
                    raise CliError(
                        f"Component not found: {args.artifact_id!r}"
                    )
                if len(matches) > 1:
                    if version is None:
                        raise CliError(
                            f"Ambiguous component {args.artifact_id!r}; pass --version or --kind"
                        )
                    record = matches[0]
                else:
                    record = matches[0]
        except EvalKitError as exc:
            raise CliError(str(exc)) from exc
        if kind is not None and record.kind != kind:
            raise CliError(
                f"Component {args.artifact_id!r} is a {record.kind}, not {kind}"
            )
        _emit(
            {
                "status": "ok",
                "command": "components",
                "action": "describe",
                "component": {
                    "kind": record.kind,
                    "artifact_id": record.ref.artifact_id,
                    "version": record.ref.version,
                    "digest": record.ref.digest,
                    "metadata": _json_safe(dict(record.metadata)),
                },
            }
        )
        return 0
    records = list(registry.components())
    if plugin is not None:
        records = [
            record
            for record in records
            if _prefix_matches(record.ref.artifact_id, plugin)
        ]
    if kind is not None:
        records = [record for record in records if record.kind == kind]
    if version is not None:
        records = [record for record in records if record.ref.version == version]
    records.sort(key=lambda item: (item.kind, item.ref.artifact_id, item.ref.version))
    _emit(
        {
            "status": "ok",
            "command": "components",
            "action": "list",
            "count": len(records),
            "components": [
                {
                    "kind": record.kind,
                    "artifact_id": record.ref.artifact_id,
                    "version": record.ref.version,
                    "digest": record.ref.digest,
                }
                for record in records
            ],
        }
    )
    return 0


def _add_common_output(
    parser: argparse.ArgumentParser,
    *,
    default: str | None = None,
) -> None:
    parser.add_argument(
        "--output-dir",
        default=default,
        help="Directory containing per-run experiment folders.",
    )
    parser.add_argument(
        "--output",
        default=None,
        help="Also write the JSON response to this file path.",
    )


def _add_slurm_options(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--slurm", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--partition", default="default")
    parser.add_argument("--account", default=None)
    parser.add_argument("--qos", default=None)
    parser.add_argument("--cpus-per-task", type=int, default=1)
    parser.add_argument("--mem", default="4G")
    parser.add_argument("--gpus", type=int, default=0)
    parser.add_argument("--time-limit", default="01:00:00")
    parser.add_argument("--array-max-concurrency", type=int, default=1)
    parser.add_argument("--workdir", default=None)
    parser.add_argument("--slurm-config", default=None)


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="evalkit")
    parser.add_argument(
        "--version",
        action="version",
        version=f"%(prog)s {__version__}",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    init_parser = subparsers.add_parser("init")
    init_parser.add_argument("path", nargs="?", default=".")
    init_parser.add_argument("--name", default=None)
    init_parser.add_argument("--force", action="store_true")
    init_parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Preview generated files and migration suggestions without writing.",
    )
    init_parser.add_argument(
        "--adopt-existing",
        "--adopt",
        dest="adopt_existing",
        action="store_true",
        help="Keep existing files and fill in only missing scaffold files.",
    )
    init_parser.set_defaults(handler=_cmd_init)

    run_parser = subparsers.add_parser("run")
    run_parser.add_argument("--plugin", default=None)
    run_parser.add_argument("--script", default=None)
    run_parser.add_argument("--benchmark", default=None)
    run_parser.add_argument("--project", default=None)
    run_parser.add_argument("--mode", default=None)
    run_parser.add_argument(
        "--runtime",
        choices=("local", "mp"),
        default=None,
    )
    run_parser.add_argument("--seed", type=int, default=None)
    run_parser.add_argument(
        "--seeds",
        nargs="+",
        action="extend",
        default=None,
    )
    run_parser.add_argument("--concurrency", type=int, default=None)
    run_parser.add_argument(
        "--timeout-s",
        type=float,
        default=None,
        help="Per-sample execution timeout in seconds.",
    )
    run_parser.add_argument(
        "--max-retries",
        type=int,
        default=None,
        help="Retry failed samples up to N additional attempts.",
    )
    run_parser.add_argument(
        "--retry-backoff-s",
        type=float,
        default=None,
        help="Base exponential backoff in seconds between sample retries.",
    )
    run_parser.add_argument("--strict-lock", action="store_true")
    run_parser.add_argument("--run-id", default=None)
    run_parser.add_argument("--benchmark-id", default=None)
    run_parser.add_argument("--dataset", default=None)
    run_parser.add_argument("--dataset-version", default=None)
    run_parser.add_argument("--target", default=None)
    run_parser.add_argument("--target-version", default=None)
    run_parser.add_argument("--test", default=None)
    run_parser.add_argument("--test-version", default=None)
    run_parser.add_argument("--evaluator", default=None)
    run_parser.add_argument("--evaluator-version", default=None)
    run_parser.add_argument("--aggregator", default=None)
    run_parser.add_argument("--aggregator-version", default=None)
    run_parser.add_argument("--judge-config", default=None)
    run_parser.add_argument("--target-fingerprint", default=None)
    run_parser.add_argument("--config", default=None)
    run_parser.add_argument("--resource-base-dir", default=None)
    run_parser.add_argument("--summary-only", action="store_true")
    run_parser.add_argument("--allow-metric-errors", action="store_true")
    run_parser.add_argument(
        "--rerun-failed",
        action="store_true",
        help="Replace an existing failed/corrupt run with the same --run-id before running.",
    )
    _add_common_output(run_parser, default=None)
    _add_slurm_options(run_parser)
    run_parser.set_defaults(handler=_cmd_run)

    reeval_parser = subparsers.add_parser("re-eval")
    reeval_parser.add_argument("run_id")
    reeval_parser.add_argument("--plugin", default=None)
    reeval_parser.add_argument("--script", default=None)
    reeval_parser.add_argument("--project", default=None)
    reeval_parser.add_argument("--mode", default=None)
    reeval_parser.add_argument(
        "--evaluator",
        action="append",
        default=None,
    )
    reeval_parser.add_argument("--evaluator-version", default=None)
    reeval_parser.add_argument(
        "--metric",
        action="append",
        default=None,
    )
    reeval_parser.add_argument("--metric-version", default=None)
    reeval_parser.add_argument("--aggregator", default=None)
    reeval_parser.add_argument("--aggregator-version", default=None)
    reeval_parser.add_argument("--strict-lock", action="store_true")
    reeval_parser.add_argument("--new-run-id", default=None)
    reeval_parser.add_argument("--summary-only", action="store_true")
    reeval_parser.add_argument("--allow-metric-errors", action="store_true")
    _add_common_output(reeval_parser)
    reeval_parser.set_defaults(handler=_cmd_re_eval)

    compare_parser = subparsers.add_parser("compare")
    compare_parser.add_argument("run_ids", nargs="+")
    compare_parser.add_argument("--strict-lock", action="store_true")
    compare_parser.add_argument("--script", default=None)
    compare_parser.add_argument("--project", default=None)
    compare_parser.add_argument("--config", default=None)
    compare_parser.add_argument("--aggregator", default=None)
    compare_parser.add_argument("--aggregator-version", default=None)
    compare_parser.add_argument("--family", default=None)
    compare_parser.add_argument(
        "--correction",
        choices=("holm", "bh", "none"),
        default="holm",
    )
    compare_parser.add_argument(
        "--contrast",
        action="append",
        default=None,
        help="Contrast as baseline:candidate or id=baseline:candidate (repeatable).",
    )
    compare_parser.add_argument("--bootstrap-resamples", type=int, default=2000)
    compare_parser.add_argument("--bootstrap-seed", type=int, default=42)
    _add_common_output(compare_parser)
    compare_parser.set_defaults(handler=_cmd_compare)

    verify_parser = subparsers.add_parser("verify")
    verify_parser.add_argument("run_id")
    verify_parser.add_argument("--script", default=None)
    verify_parser.add_argument("--project", default=None)
    verify_parser.add_argument("--config", default=None)
    verify_parser.add_argument("--resource-base-dir", default=None)
    verify_parser.add_argument("--strict-lock", action="store_true")
    verify_parser.add_argument("--allow-unresolved", action="store_true")
    verify_parser.add_argument("--allow-metric-errors", action="store_true")
    verify_parser.add_argument("--allow-missing-integrity", action="store_true")
    _add_common_output(verify_parser)
    verify_parser.set_defaults(handler=_cmd_verify)

    plan_parser = subparsers.add_parser("plan")
    plan_parser.add_argument("plan")
    plan_parser.add_argument("--output-dir", default=None)
    plan_parser.add_argument("--output", default=None)
    plan_parser.add_argument("--rerun-failed", action="store_true")
    plan_parser.add_argument("--strict-lock", action="store_true")
    plan_parser.add_argument("--bootstrap-resamples", type=int, default=2000)
    plan_parser.add_argument("--bootstrap-seed", type=int, default=42)
    plan_parser.set_defaults(handler=_cmd_plan)

    prune_parser = subparsers.add_parser("prune")
    prune_parser.add_argument("run_ids", nargs="+")
    prune_parser.add_argument("--project", default=None)
    prune_parser.add_argument("--failed-only", action="store_true")
    prune_parser.add_argument("--dry-run", action="store_true")
    _add_common_output(prune_parser)
    prune_parser.set_defaults(handler=_cmd_prune)

    validate_parser = subparsers.add_parser("validate")
    validate_parser.add_argument("--benchmark", action="append", default=None)
    validate_parser.add_argument("--project", default=None)
    validate_parser.add_argument("--script", default=None)
    validate_parser.add_argument("--plugin", default=None)
    validate_parser.add_argument("--config", default=None)
    validate_parser.add_argument("--resource-base-dir", default=None)
    validate_parser.add_argument("--strict", action="store_true")
    validate_parser.add_argument(
        "--output",
        default=None,
        help="Also write the JSON response to this file path.",
    )
    validate_parser.set_defaults(handler=_cmd_validate)

    lock_parser = subparsers.add_parser("lock")
    lock_parser.add_argument("--benchmark", action="append", required=True)
    lock_parser.add_argument("--project", default=None)
    lock_parser.add_argument("--output", default=None)
    lock_parser.add_argument("--check", action="store_true")
    lock_parser.add_argument("--write", action="store_true")
    lock_parser.add_argument(
        "--content",
        action="store_true",
        help="Resolve the dataset and lock its dataset_content_digest.",
    )
    lock_parser.add_argument("--script", default=None)
    lock_parser.add_argument("--plugin", default=None)
    lock_parser.add_argument("--config", default=None)
    lock_parser.add_argument("--resource-base-dir", default=None)
    lock_parser.set_defaults(handler=_cmd_lock)

    components_parser = subparsers.add_parser("components")
    components_parser.add_argument(
        "action",
        nargs="?",
        choices=("list", "describe"),
        default="list",
    )
    components_parser.add_argument("artifact_id", nargs="?", default=None)
    components_parser.add_argument("--kind", default=None)
    components_parser.add_argument("--version", default=None)
    components_parser.add_argument("--plugin", default=None)
    components_parser.add_argument("--script", default=None)
    components_parser.add_argument("--config", default=None)
    components_parser.set_defaults(handler=_cmd_components)

    doctor_parser = subparsers.add_parser("doctor")
    doctor_parser.add_argument("--project", default=None)
    doctor_parser.add_argument("--strict", action="store_true")
    doctor_parser.add_argument(
        "--output",
        default=None,
        help="Also write the JSON response to this file path.",
    )
    doctor_parser.set_defaults(handler=_cmd_doctor)

    paths_parser = subparsers.add_parser("paths")
    paths_parser.add_argument("--project", default=None)
    paths_parser.add_argument(
        "--output",
        default=None,
        help="Also write the JSON response to this file path.",
    )
    paths_parser.set_defaults(handler=_cmd_paths)

    migrate_parser = subparsers.add_parser("migrate")
    migrate_parser.add_argument("--project", default=None)
    migrate_parser.add_argument(
        "--map",
        action="append",
        default=None,
        help="Move mapping SOURCE=DESTINATION relative to the project root (repeatable).",
    )
    migrate_parser.add_argument(
        "--apply",
        action="store_true",
        help="Apply the migration plan; without this flag migrate is a dry run.",
    )
    migrate_parser.set_defaults(handler=_cmd_migrate)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    global _JSON_STDOUT
    parser = _build_parser()
    try:
        args = parser.parse_args(list(argv) if argv is not None else None)
    except SystemExit as exc:
        code = exc.code
        return code if isinstance(code, int) else (0 if code is None else 1)
    real_stdout = sys.stdout
    previous_json_stdout = _JSON_STDOUT
    _JSON_STDOUT = real_stdout
    # Component factories and targets may print diagnostics; keep stdout for JSON.
    sys.stdout = sys.stderr
    try:
        return int(args.handler(args))
    except CliError as exc:
        _emit_error(str(exc), error_type="CliError")
        return 1
    except EvalKitError as exc:
        _emit_error(str(exc), error_type=type(exc).__name__)
        return 1
    except Exception as exc:  # noqa: BLE001 - CLI fail-closed on orchestration errors
        _emit_error(str(exc), error_type=type(exc).__name__)
        return 1
    finally:
        sys.stdout = real_stdout
        _JSON_STDOUT = previous_json_stdout


if __name__ == "__main__":
    raise SystemExit(main())
