# Changelog

All notable changes to `evalkit-core` are documented in this file.
The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and
versions follow [Semantic Versioning](https://semver.org/).

## [1.2.2] - 2026-12-22

### Added

- `evalkit init [path]` now scaffolds a lean `src`-layout project:
  `pyproject.toml` (project metadata, `evalkit-core>=1.2.1,<2` dependency,
  `evalkit.components` entry point, pytest config), `evalkit.yaml` and
  decoupled `configs/{data,target,runtime,scoring}.yaml`, a `src/<package>/`
  plugin package (`register_components` + `example.py`), compatible
  `datasets/{raw,processed,golden,manifests}` directories with sample data,
  `reports/`, `outputs/`, `docs/index.md`, `scripts/README.md`,
  `tests/test_project.py`, README and `.gitignore`; existing files are
  protected unless `--force` is passed.

## [1.2.1] - 2026-12-22

### Added

- `evalkit init [path]` scaffolds a runnable project with decoupled
  `configs/data.yaml`, `configs/target.yaml`, `configs/runtime.yaml`, and
  `configs/scoring.yaml` documents, an example plugin, sample data, and a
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
