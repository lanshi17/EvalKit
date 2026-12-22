"""Minimal EvalKit CLI orchestrating core, plugins, ledger, and Slurm runtime."""

from __future__ import annotations

import argparse
import json
import os
import runpy
import sys
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

import yaml

from evalkit.cli.init_templates import project_template
from evalkit.core import (
    ArtifactRef,
    COMPONENT_KINDS,
    ComponentRecord,
    ComponentRegistry,
    ExperimentLedger,
    LocalRunner,
    MultiprocessingRunner,
    ProjectConfig,
    call_target_builder,
    eval_run,
    load_benchmark,
    load_project,
    re_eval,
    register_builtin_target_test,
    resolve_target,
    run_benchmark,
)
from evalkit.core.factories import call_factory
from evalkit.core.errors import EvalKitError
from evalkit.core.resources import validate_resources
from evalkit.core.runner import normalize_samples
from evalkit.runtime_slurm import SlurmConfig, SlurmRunner

DEFAULT_OUTPUT_DIR = ".evalkit/runs"


class CliError(Exception):
    """Expected command-line usage or orchestration failure."""


def _emit(payload: Mapping[str, Any], *, stream: Any = None) -> None:
    target = stream if stream is not None else sys.stdout
    target.write(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True))
    target.write("\n")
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
            registry.register(kind, ref, value, metadata=dict(metadata))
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


def _metric_summary(report: Any) -> dict[str, Any]:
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
        summary[key] = {
            "version": item.metric_ref.version,
            "status": item.status,
            "value": item.value,
            "direction": item.direction,
            "aggregation": item.aggregation,
            "sample_count": item.sample_count,
            "ok_count": item.ok_count,
            "skipped_count": item.skipped_count,
            "error_count": item.error_count,
            "details": item.details,
        }
    return summary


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


def _cmd_init(args: argparse.Namespace) -> int:
    root = Path(getattr(args, "path", "."))
    if root.exists() and not root.is_dir():
        raise CliError(f"Init path is not a directory: {root}")
    name = getattr(args, "name", None) or root.resolve().name or "evalkit-project"
    force = bool(getattr(args, "force", False))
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
    if conflicts and not force:
        raise CliError(
            "Refusing to overwrite existing files (pass --force): "
            + ", ".join(conflicts)
        )
    written: list[str] = []
    for item in files:
        destination = root / item.path
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_text(item.content, encoding="utf-8")
        written.append(item.path)
    _emit(
        {
            "status": "ok",
            "command": "init",
            "path": str(root.resolve()),
            "name": name,
            "files": written,
        }
    )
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
    summary_only = bool(getattr(args, "summary_only", False))
    allow_metric_errors = bool(getattr(args, "allow_metric_errors", False))
    runs = result.runs or (result,)
    metric_error_count = sum(
        _metric_error_count(item.metric_results, item.report)
        for item in runs
    )
    payload: dict[str, Any] = {
        "status": "error" if metric_error_count and not allow_metric_errors else "ok",
        "command": "run",
        "run_id": result.run_id,
        "run_ids": list(result.run_ids),
        "manifest": result.manifest.model_dump(mode="json"),
        "manifest_path": str(
            ledger.run_dir(result.run_id) / "manifest.json"
        ),
        "summary": result.summary(),
        "seed_consumed": bool(getattr(result, "seed_consumed", False)),
        "metric_summary": _metric_summary(result.report),
        "metric_error_count": metric_error_count,
        "report": (
            result.report.model_dump(mode="json")
            if result.report is not None
            else None
        ),
        "reports": [
            item.report.model_dump(mode="json")
            for item in (result.runs or (result,))
            if item.report is not None
        ],
        "report_path": str(ledger.report_path(result.run_id)),
    }
    if not summary_only:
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
    _emit(payload)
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
    output_dir = Path(args.output_dir)
    ledger = ExperimentLedger(output_dir)
    domain_mode = _domain_mode(args.mode)
    previous_mode = os.environ.get("EVALKIT_CLI_MODE")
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
    metric_error_count = _metric_error_count(result.metric_results, result.report)
    allow_metric_errors = bool(getattr(args, "allow_metric_errors", False))
    payload = {
        "status": "error" if metric_error_count and not allow_metric_errors else "ok",
        "command": "re-eval",
        "run_id": result.run_id,
        "reeval_of": result.reeval_of,
        "manifest": result.manifest.model_dump(mode="json"),
        "manifest_path": str(
            ledger.run_dir(result.run_id) / "manifest.json"
        ),
        "summary": result.summary(),
        "seed_consumed": bool(getattr(result, "seed_consumed", False)),
        "metric_summary": _metric_summary(result.report),
        "metric_error_count": metric_error_count,
        "report": (
            result.report.model_dump(mode="json")
            if result.report is not None
            else None
        ),
        "report_path": str(ledger.report_path(result.run_id)),
    }
    if not bool(getattr(args, "summary_only", False)):
        payload["metric_results"] = [
            item.model_dump(mode="json") for item in result.metric_results
        ]
    _emit(payload)
    if metric_error_count and not allow_metric_errors:
        _emit_error(
            f"Run {result.run_id!r} contains {metric_error_count} metric error(s); "
            "pass --allow-metric-errors to accept incomplete results",
            error_type="MetricErrors",
        )
        return 1
    return 0


def _cmd_compare(args: argparse.Namespace) -> int:
    output_dir = Path(args.output_dir)
    ledger = ExperimentLedger(output_dir)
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
    )
    payload = {
        "status": "ok",
        "command": "compare",
        **comparison.as_dict(),
    }
    _emit(payload)
    return 0


def _cmd_verify(args: argparse.Namespace) -> int:
    output_dir = Path(args.output_dir)
    ledger = ExperimentLedger(output_dir)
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
    _emit(payload)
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
            if not source.is_file():
                raise CliError(f"Resource file not found: {path_value}")
            from evalkit.core import sha256_file

            payload["digest"] = sha256_file(source)
        try:
            from evalkit.core import ResourceRef

            ref = ResourceRef.model_validate(payload)
        except Exception as exc:  # noqa: BLE001 - schema error
            raise CliError(f"Invalid resource declaration: {exc}") from exc
        locked.append(ref.model_dump(mode="json"))
    return locked


def _prepare_locked_benchmark(
    raw: Mapping[str, Any],
    registry: ComponentRegistry,
    *,
    resource_base_dir: str | Path | None = None,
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
    try:
        from evalkit.core import BenchmarkSpec

        BenchmarkSpec.model_validate(dict(locked))
    except Exception as exc:  # noqa: BLE001 - schema error
        raise CliError(f"Invalid locked benchmark: {exc}") from exc
    return locked


def _cmd_lock(args: argparse.Namespace) -> int:
    config = _parse_json_object(getattr(args, "config", None), "config")
    registry, _namespace, _script_components = _build_registry(
        script=getattr(args, "script", None),
        config=config,
    )
    benchmark_path = Path(args.benchmark)
    raw = _read_document(benchmark_path)
    locked = _prepare_locked_benchmark(
        raw,
        registry,
        resource_base_dir=getattr(args, "resource_base_dir", None),
    )
    rendered = yaml.safe_dump(locked, sort_keys=False, allow_unicode=True)
    if getattr(args, "check", False):
        existing = benchmark_path.read_text(encoding="utf-8")
        if existing != rendered:
            payload = {
                "status": "error",
                "command": "lock",
                "benchmark": str(benchmark_path),
                "stale": True,
            }
            _emit(payload)
            _emit_error(
                f"Locked benchmark {benchmark_path} differs from generated lock; "
                "re-run `evalkit lock` to regenerate",
                error_type="StaleBenchmarkLock",
            )
            return 1
        _emit(
            {
                "status": "ok",
                "command": "lock",
                "benchmark": str(benchmark_path),
                "stale": False,
                "written": False,
            }
        )
        return 0
    output_path = Path(args.output) if getattr(args, "output", None) else benchmark_path
    if not getattr(args, "output", None) and not getattr(args, "write", False):
        _emit(
            {
                "status": "ok",
                "command": "lock",
                "benchmark": str(benchmark_path),
                "locked": locked,
                "would_write": str(output_path),
                "written": False,
            }
        )
        return 0
    output_path.write_text(rendered, encoding="utf-8")
    _emit(
        {
            "status": "ok",
            "command": "lock",
            "benchmark": str(benchmark_path),
            "output": str(output_path),
            "written": True,
        }
    )
    return 0


def _cmd_validate(args: argparse.Namespace) -> int:
    config = _parse_json_object(getattr(args, "config", None), "config")
    registry, _namespace, _script_components = _build_registry(
        script=getattr(args, "script", None),
        config=config,
    )
    spec = load_benchmark(args.benchmark)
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
    )
    samples = normalize_samples(raw_samples)
    from evalkit.core import dataset_content_digest

    content_digest = dataset_content_digest(samples)
    resources = validate_resources(
        [*spec.resources, *_declared_resource_metadata(evaluator_records)],
        base_dir=getattr(args, "resource_base_dir", None),
    )
    _emit(
        {
            "status": "ok",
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
            "resources": [ref.model_dump(mode="json") for ref in resources],
        }
    )
    return 0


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
    default: str | None = DEFAULT_OUTPUT_DIR,
) -> None:
    parser.add_argument(
        "--output-dir",
        default=default,
        help="Directory containing per-run experiment folders.",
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
    subparsers = parser.add_subparsers(dest="command", required=True)

    init_parser = subparsers.add_parser("init")
    init_parser.add_argument("path", nargs="?", default=".")
    init_parser.add_argument("--name", default=None)
    init_parser.add_argument("--force", action="store_true")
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
    _add_common_output(run_parser, default=None)
    _add_slurm_options(run_parser)
    run_parser.set_defaults(handler=_cmd_run)

    reeval_parser = subparsers.add_parser("re-eval")
    reeval_parser.add_argument("run_id")
    reeval_parser.add_argument("--plugin", default=None)
    reeval_parser.add_argument("--script", default=None)
    reeval_parser.add_argument("--mode", default="e2e")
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
    compare_parser.add_argument("--config", default=None)
    compare_parser.add_argument("--aggregator", default=None)
    compare_parser.add_argument("--aggregator-version", default=None)
    _add_common_output(compare_parser)
    compare_parser.set_defaults(handler=_cmd_compare)

    verify_parser = subparsers.add_parser("verify")
    verify_parser.add_argument("run_id")
    verify_parser.add_argument("--script", default=None)
    verify_parser.add_argument("--config", default=None)
    verify_parser.add_argument("--resource-base-dir", default=None)
    verify_parser.add_argument("--strict-lock", action="store_true")
    verify_parser.add_argument("--allow-unresolved", action="store_true")
    verify_parser.add_argument("--allow-metric-errors", action="store_true")
    verify_parser.add_argument("--allow-missing-integrity", action="store_true")
    _add_common_output(verify_parser)
    verify_parser.set_defaults(handler=_cmd_verify)

    validate_parser = subparsers.add_parser("validate")
    validate_parser.add_argument("--benchmark", required=True)
    validate_parser.add_argument("--script", default=None)
    validate_parser.add_argument("--plugin", default=None)
    validate_parser.add_argument("--config", default=None)
    validate_parser.add_argument("--resource-base-dir", default=None)
    validate_parser.set_defaults(handler=_cmd_validate)

    lock_parser = subparsers.add_parser("lock")
    lock_parser.add_argument("--benchmark", required=True)
    lock_parser.add_argument("--output", default=None)
    lock_parser.add_argument("--check", action="store_true")
    lock_parser.add_argument("--write", action="store_true")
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
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = _build_parser()
    try:
        args = parser.parse_args(list(argv) if argv is not None else None)
    except SystemExit as exc:
        code = exc.code
        return code if isinstance(code, int) else (0 if code is None else 1)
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


if __name__ == "__main__":
    raise SystemExit(main())
