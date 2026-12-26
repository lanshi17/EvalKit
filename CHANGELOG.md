# Changelog

All notable changes to `evalkit-core` are documented in this file.
The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and
versions follow [Semantic Versioning](https://semver.org/).

## [1.2.5] - 2026-12-26

### Added

- Project layout, path, and migration tooling: `evalkit.paths` /
  `evalkit.core.paths` (`ProjectPaths`, `project_root`, `datasets_root`,
  `reports_root`, `outputs_root`, `project_context`, `resolve_project_path`),
  `${PROJECT_ROOT}`/`${DATASETS_ROOT}`/`${REPORTS_ROOT}`/`${OUTPUTS_ROOT}`
  interpolation in `load_project()`, and `project_root`/`context` factory
  injection in `call_factory`/`call_target_builder`/`resolve_target`/
  `eval_run`/`run_benchmark`.
- `evalkit validate --project PATH` and `evalkit doctor`: machine-readable
  project diagnostics for layout, manifest/config path resolution, component
  resolution, dataset content digest, legacy/duplicate data directories,
  external symlink mounts, `.gitignore` coverage/tracked data, and consistency
  with locked benchmark files (`benchmark_id`, `judge_config`, component
  refs/digests, dataset content digest); `--strict` promotes warnings to
  failure and `--output FILE` writes the JSON response.
- `evalkit paths` (resolved roots and reports/outputs responsibilities) and
  `evalkit migrate` (dry-run/apply file migration with conflict checks and
  legacy `<project>/data/`/`<project>/gold/`/`<project>/archive/` mapping suggestions).
- Directory resource sets: `ResourceFile`, `ResourceRef.files`,
  `build_resource_set`, and `resource_set_digest` with per-file and aggregate
  SHA-256 verification.
- Component aliases via `aliases=` on all component decorators and
  `ComponentRegistry.register_alias`, resolving deprecated `ArtifactRef`
  lookups with a `DeprecationWarning` while still verifying digests.
- `BenchmarkSpec.dataset_content_digest` plus `evalkit lock --content` to pin
  resolved dataset content in locked benchmarks; verified by `lock --check`,
  `validate --benchmark`, `run_benchmark`, `eval_run`, and strict runs.
- `evalkit lock` accepts repeated `--benchmark` paths or a directory, supports
  `--project` defaults, and fills missing benchmark `judge_config` from
  `<project>/configs/scoring.yaml`.

### Changed

- `evalkit init` `.gitignore` now ignores `<project>/datasets/{raw,processed,golden,manifests}`
  contents and `<project>/reports/` artifacts while keeping README, `.gitkeep`, sample
  data, and report templates; generated projects include `<project>/datasets/README.md`
  and use injected `project_root` instead of hard-coded parent arithmetic.
- `evalkit init` adds `--dry-run` and `--adopt-existing`/`--adopt` to preview or
  fill missing scaffold files without overwriting existing files.
- `evalkit validate` no longer requires `--benchmark`; benchmark-only payloads
  add `resolved_paths`, `diagnostics`, and `locked_dataset_content_digest`.
- `evalkit run` output adds a `preflight` block with resolved dataset config
  paths, component refs, and `dataset_content_digest`.
- Project `resource_base_dir` defaults to the project root for all project
  commands; dataset/target factory context is active while loading project
  scripts/factories.

## [1.2.4] - 2026-12-23

### Added

- Top-level `evalkit --version` prints `evalkit <version>` and exits 0
  without requiring a subcommand, so environment checks and lock-version
  mismatches can be diagnosed directly.

### Changed

- `evalkit run --summary-only` and `evalkit re-eval --summary-only` now emit a
  compact payload: per-run `scores`/`details`, paired `sample_ids`, and
  `metric_summary` `details` are omitted; top-level `report`/`reports` and the
  embedded `summary.report` are not duplicated. Full report artifacts remain at
  `report_path`; non-`--summary-only` output is unchanged.
- `register_components` now emits one `DeprecationWarning` per registry when
  the built-in `target_predict` test is already registered before the call
  (for example from a manual `register_builtin_target_test()` invocation),
  telling plugin authors to remove the redundant call or pass
  `include_builtin=False`.

## [1.2.3] - 2026-12-22

### Added

- Sample-level paired comparison primitives: `paired_t_test`, deterministic
  `paired_bootstrap`, `holm`, `benjamini_hochberg`, `adjust_p_values`, and
  `compare_family`. `compare` now validates shared sample fingerprints
  fail-closed, reports missing pairs and dataset digest consistency, adds
  two-sided p-values/CI/bootstrap statistics to `paired`, and accepts
  `family`/`contrasts`/`correction`/`metrics`/bootstrap options that output
  raw, Holm, and BH adjusted p-values (`ComparisonResult.family`).
- Multi-experiment `plan`/suite models and loader (`PlanSpec`, `StageSpec`,
  `ExperimentSpec`, `ContrastSpec`, `GateSpec`, `load_plan`,
  `expand_plan_experiments`, `validate_plan_references`) plus the
  `evalkit plan PLAN.yaml` command: stage dependencies/gates, multi-arm matrix
  expansion and config deduplication, exploratory/confirmatory claim scope
  separation, blocked/external stages, shared-baseline reuse validation, and
  a persisted coupled plan report. Plans reuse resolved target instances
  in-process when `reuse_targets` is enabled.
- `RunManifest` experiment metadata fields: optional `stage_id`,
  `experiment_id`, `family_id`, `claim_scope` (`exploratory`,
  `development_reuse`, `confirmatory`), `confirmatory_allowed` (default false,
  requires `claim_scope="confirmatory"`), and `tags`; accepted by `eval_run`
  and `run_benchmark` and preserved by `re_eval`.
- Failed-run lifecycle: `ExperimentLedger.run_health`, `ExperimentLedger.prune`
  (`only_failed`/`dry_run`), `eval_run(..., rerun_failed=True)`,
  `run_benchmark(..., rerun_failed=True)`, CLI `evalkit prune` and
  `evalkit run --rerun-failed`; same-`run_id` manifest conflicts now report
  differing fields, existing run state, and remediation commands.
- CLI `--output FILE` writes the JSON response atomically in addition to
  stdout for run/compare/verify/re-eval/prune/plan; CLI stdout is reserved for
  JSON and component/target stdout diagnostics are redirected to stderr.
- `evalkit verify`, `compare`, and `re-eval` accept `--project` to reuse the
  project's script/plugin/output directory (plus scoring defaults for
  compare/re-eval); `evalkit compare` adds `--family`, `--correction`,
  `--contrast`, `--bootstrap-resamples`, and `--bootstrap-seed`.

### Changed

- `eval_run(..., target=...)` now auto-resolves decorated `@target` builders,
  `ComponentRecord`, and target `ArtifactRef` inputs into runtime target
  instances and records their locked `target` ref; mismatched `target_ref`,
  wrong component kinds, and invalid built-in `target_predict` targets fail
  before the run with `SchemaError` instead of per-sample dirty executions.
  Runtime target instances/callables keep the legacy passthrough contract.
- `register_components(registry, *sources, include_builtin=True)` registers the
  built-in `target_predict` test by default and returns the complete
  `ComponentRecord` list including it; `include_builtin=False` opts out.
  Generated project plugin templates now rely on this unified return.
- `ComparisonResult.as_dict()` includes `family` (null when no family was
  requested); existing metric/CI fields are unchanged.
- `RunManifest` persists the new experiment metadata with default values so
  older manifests load unchanged (`schema_version` stays `1.0.0`).

## [1.2.2] - 2026-12-22

### Added

- `evalkit init [path]` now scaffolds a lean `src`-layout project:
  `pyproject.toml` (project metadata, `evalkit-core>=1.2.1,<2` dependency,
  `evalkit.components` entry point, pytest config), `evalkit.yaml` and
  decoupled `<project>/configs/{data,target,runtime,scoring}.yaml`, a `src/<package>/`
  plugin package (`register_components` + `example.py`), compatible
  `<project>/datasets/{raw,processed,golden,manifests}` directories with sample data,
  `<project>/reports/`, `<project>/outputs/`, `docs/index.md`, `scripts/README.md`,
  `tests/test_project.py`, README and `.gitignore`; existing files are
  protected unless `--force` is passed.

## [1.2.1] - 2026-12-22

### Added

- `evalkit init [path]` scaffolds a runnable project with decoupled
  `<project>/configs/data.yaml`, `<project>/configs/target.yaml`, `<project>/configs/runtime.yaml`, and
  `<project>/configs/scoring.yaml` documents, an example plugin, sample data, and a
  project README; existing files are protected unless `--force` is passed.
- `evalkit run --project evalkit.yaml` merges the decoupled project sections:
  data/target runtime configs stay separate, runtime settings supply defaults
  for runner, concurrency, timeout, retries, seeds, and output directory, and
  explicit CLI flags override project values.
- `evalkit.core.project` public models and loader: `ProjectConfig`,
  `ProjectManifest`, `DataSection`, `TargetSection`, `RuntimeSection`,
  `ScoringSection`, `PROJECT_SCHEMA_VERSION`, and `load_project`.

## [1.2.0] - 2026-12-22

Staged by TASK-020..025; publish by tagging `v1.2.0` through the release
workflow.

### Added

- Rich custom aggregators: callbacks declaring a `records` parameter receive
  `AggregatorRecord` items (score, status, details, sample metadata/input/
  reference); `scores`-signature aggregators keep the legacy `list[float]`
  interface, and report details record `aggregator_interface`.
- `MetricSpec`/`@metric` optional `weight_key`, `empty_policy`
  (`skipped|zero|one|error`), and `zero_denominator_policy`
  (`auto|error|zero|one|skipped`); defaults preserve prior behavior.
- Paired comparison for exactly two runs in `compare`: `paired` reports
  `definition="candidate - baseline"`, matched `sample_ids`, `n`, `mean_diff`,
  `std`, and t-based 95% CI.
- Component resource metadata: `@metric`/`@evaluator`/`@aggregator` accept
  `resources=`; resource refs join component digests and `RunManifest.resources`;
  `ResourceResolver` provides digest-keyed caching and closure resolution.
- Public component discovery: `collect_components` and `register_components`.
- Runner retry/cancel hooks (`max_retries`, `retry_backoff_s`, `cancel()`) and
  CLI `--max-retries`/`--retry-backoff-s`; optional `evalkit.remote.HttpTarget`
  (preflight, idempotent request IDs, retries, failure classification) with
  `RemoteTargetError`.
- Governance CLI: `evalkit lock`, `evalkit validate`, and
  `evalkit components list|describe`.
- Optional content-addressed artifact store:
  `evalkit.core.store.ContentAddressedStore` with `export`, `snapshot`, `pin`,
  and `verify_pinned`.

### Changed

- `evalkit` and `evalkit.core` export `AggregatorRecord`, `EmptyPolicy`,
  `ZeroDenominatorPolicy`, `ResourceResolver`, `collect_components`,
  `register_components`, and `ContentAddressedStore`; `evalkit` additionally
  exports `HttpTarget` and `RemoteTargetError`.
- `MetricComparison`/`ComparisonResult` serialize an extra `paired` field
  (`null` except for two-run comparisons).
- Package version staged at `1.2.0` (PyPI publication not performed in
  TASK-020..025).

## [1.1.0] - 2026-12-22

Staged by TASK-017/018/019; publish by tagging `v1.1.0` through the release
workflow.

### Added

- Declarative runtime configs: `BenchmarkSpec`/`RunManifest` optional
  `dataset_config` and `target_config` mappings, `eval_run`/`run_benchmark`
  parameters (explicit arguments and CLI `--config` override declared values),
  and the shared factory protocol in `evalkit.core.factories` so `@dataset`
  factories receive runtime config (including injected samples) like `@target`
  factories.
- Locked external resources: `ResourceRef` (`resource_id`, `version`, relative
  `path`, `sha256` `digest`), `BenchmarkSpec.resources`,
  `RunManifest.resources`, and `evalkit.core.resources.resolve_resource`
  with path-containment, existence, digest, and duplicate-id fail-closed
  checks; strict `verify` re-checks recorded resources; CLI `run`/`verify`
  accept `--resource-base-dir`.
- Standard target protocol: public `SampleView`, runtime-checkable `Target`
  (`predict(sample) -> Mapping[str, Any]`), `predict_with_target`, built-in
  generic test component `target_predict@1.0.0`
  (`builtin_target_test_ref`, `register_builtin_target_test`; auto-registered
  in CLI registries), and shared seed helpers in `evalkit.core.seeds`
  (`runner` keeps compatible re-exports; `target_consumes_seed` checks
  `predict`).

### Changed

- `evalkit` and `evalkit.core` export `ResourceRef`, `SampleView`, `Target`,
  `resolve_resource`, `predict_with_target`, `target_predict`,
  `builtin_target_test_ref`, and `register_builtin_target_test`.
- Old manifests without the new optional fields still load and verify;
  `schema_version` remains `1.0.0`; `re_eval` copies the new manifest fields.
- Package version staged at `1.1.0` (PyPI publication not performed in
  TASK-017/018/019).

## [1.0.9] - 2026-12-22

Staged by TASK-016; publish by tagging `v1.0.9` through the release workflow.

### Added

- Root `CHANGELOG.md` linked from `README.md` and the PyPI package README
  (`evalkit/README.md`).
- Migration notes for the 1.0.8 target-helper move and a table of `@target`
  locked-vs-runtime config semantics in `docs/USAGE.md` (§11.2).
- Table-driven CLI target-resolution matrix tests in
  `evalkit/tests/contract/test_cli_target_resolution_matrix.py` plus an e2e
  benchmark locked-target conflict check.
- Contract tests for `call_target_builder` signatures/config forwarding and for
  `@target(config=...)` digest-only semantics.

### Changed

- `resolve_component` now lives in `evalkit.core.registry` and is exported in
  its `__all__`; `evalkit.core.targets`, `evalkit.core.benchmark`,
  `evalkit.core.ledger`, and `evalkit.runtime_slurm.runner` import it from
  `registry`. `evalkit.core.runner.resolve_component` remains a compatible
  re-export of the same function.
- `call_target_builder` forwards runtime config only to a parameter named
  `config` (positional-only, positional-or-keyword, or keyword-only) or
  `**kwargs`. Other positional parameters are no longer filled with config, and
  unsatisfiable required parameters raise `SchemaError` instead of failing with
  a binding `TypeError`.
- `@target(config=...)` semantics are documented explicitly: the decorator
  config is locked-component identity (metadata + digest) only and is never
  merged into the runtime config supplied by CLI `--config`,
  `run_benchmark(target_config=...)`, or `resolve_target(config=...)`.
- Package version staged at `1.0.9` (PyPI publication not performed in
  TASK-016).

### Fixed

- Target factories with ordinary optional positional parameters no longer
  receive runtime config accidentally.

## [1.0.8] - 2026-12-22

### Changed

- Moved `call_target_builder` and `resolve_target` from `evalkit.core.runner`
  to `evalkit.core.targets`; both remain exported from `evalkit` and
  `evalkit.core`.
- Collapsed duplicated legacy target fallback branches in CLI
  `_resolve_cli_target` while preserving documented precedence.
- Updated core/plugin boundary tests and `README.md`/`AGENTS.md` references.

### Migration

- Replace `from evalkit.core.runner import resolve_target` /
  `from evalkit.core.runner import call_target_builder` with
  `from evalkit import resolve_target, call_target_builder`,
  `from evalkit.core import ...`, or
  `from evalkit.core.targets import ...`. Deep imports from `runner` raise
  `ImportError` (no re-export is kept for these two helpers).

## [1.0.7] - 2026-12-22

### Changed

- PyPI package description links the published documentation site.

## [1.0.6] - 2026-12-22

### Changed

- PyPI project metadata adds the `Documentation` project URL.

## [1.0.5] - 2026-12-22

### Added

- Locked target adapter components: `@target` decorator, `target` component
  kind, optional Benchmark/`RunManifest.target` refs, CLI `--target` /
  `--target-version` and plugin target resolution, and CLI target-factory
  verification (`--timeout-s`, strict verify coverage).

## [1.0.4] - 2026-12-21

### Added

- GitHub Actions CI verification and tag-driven PyPI Trusted Publishing
  release workflow; version-only release commit.

## [1.0.3] - 2026-12-21

### Fixed

- Strict `verify` fails closed when `integrity.json` is missing, unreadable, or
  malformed; runner seed propagation and seed-consumption reporting across
  local/plugin execution.

## [1.0.2] - 2026-12-21

### Changed

- Fail-closed reproducibility hardening: content/config digests, aggregation
  semantics, metadata persistence, CLI metric-error gates, deterministic
  target fingerprint protocol, and runner timeout documentation (ADR-003).

## [1.0.1] - 2026-12-21

### Added

- V1 completion contracts: `@aggregator` and persistent `Report`, declarative
  YAML/JSON Benchmarks, multi-seed comparison intervals, and ledger/report
  integrity coverage.

## [1.0.0] - 2026-12-19

### Added

- V1.0 baseline: core contracts/hashing/registry, local and multiprocessing
  runners, experiment ledger, `rag_qa` and `ie` plugins, optional Slurm runtime
  adapter, and `evalkit` CLI (`run`, `re-eval`, `compare`, `verify`).

[1.2.0]: https://github.com/lanshi17/EvalKit/compare/v1.1.0...HEAD
[1.1.0]: https://github.com/lanshi17/EvalKit/compare/v1.0.9...HEAD
[1.0.9]: https://github.com/lanshi17/EvalKit/compare/v1.0.8...HEAD
[1.0.8]: https://github.com/lanshi17/EvalKit/releases/tag/v1.0.8
[1.0.7]: https://github.com/lanshi17/EvalKit/releases/tag/v1.0.7
[1.0.6]: https://github.com/lanshi17/EvalKit/releases/tag/v1.0.6
[1.0.5]: https://github.com/lanshi17/EvalKit/releases/tag/v1.0.5
[1.0.4]: https://github.com/lanshi17/EvalKit/releases/tag/v1.0.4
[1.0.3]: https://github.com/lanshi17/EvalKit/releases/tag/v1.0.3
[1.0.2]: https://github.com/lanshi17/EvalKit/releases/tag/v1.0.2
[1.0.1]: https://github.com/lanshi17/EvalKit/releases/tag/v1.0.1
[1.0.0]: https://github.com/lanshi17/EvalKit/releases/tag/v1.0.0
