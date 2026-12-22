# EvalKit (`evalkit-core`)

**Reproducible, plugin-based AI evaluation for real projects — without coupling core infrastructure to domain logic.**

EvalKit locks each experiment's dataset, test, evaluator, and metric identities with SemVer + SHA-256, persists an auditable local ledger, isolates failed/timeout samples as skipped, and supports zero-inference re-scoring via `re-eval`.

## Installation

```bash
pip install evalkit-core
```

Optional Slurm package metadata (no Slurm binaries required for core or plugins):

```bash
pip install "evalkit-core[slurm]"
```

## Features

- **Core kernel**: Pydantic v2 contracts, canonical hashing, decorators, `ComponentRegistry`, `LocalRunner` / `MultiprocessingRunner`, `ExperimentLedger`.
- **Locked target adapters**: `@target` factories registered as `target` components; decorator `config=` locks component identity (digest) while runtime config comes from `--config`/`run_benchmark(target_config=...)`; declarative Benchmarks can lock `target` refs and CLI resolves plugin targets without a local wrapper script.
- **Runtime configs and locked resources**: `@dataset`/`@target` factories accept runtime config (`dataset_config`/`target_config` in Benchmarks and manifests); external assets are declared as `ResourceRef` path/version/SHA-256 locks resolved fail-closed by core.
- **Standard target protocol**: `Target.predict(sample)` plus the built-in `target_predict` test component and `predict_with_target` helper unify sample access, seed forwarding, usage/trace handling, and target fingerprints.
- **Rich aggregation and paired compare**: custom aggregators can receive `AggregatorRecord` context, `MetricSpec` exposes `weight_key`/`empty_policy`/`zero_denominator_policy`, and two-run `compare` reports sample-level paired diffs with CI.
- **Governance and infrastructure**: `evalkit lock`, `evalkit validate`, `evalkit components`, public `collect_components`/`register_components`, runner retry/cancel hooks, optional `evalkit.remote.HttpTarget`, and `ContentAddressedStore`.
- **Official V1 plugins**: `rag_qa` (`retrieval_only`, `generation_only`, `e2e`) and `ie` (NER, relations, attributes, nested JSON with explicit alias maps).
- **Optional Slurm extension**: deterministic job scripts, Job Array recovery, dry-run manifest parity.
- **CLI**: `evalkit run`, `re-eval`, `compare`, and fail-closed `verify`.
- **Reproducibility**: digest-locked `RunManifest`, `judge_config` audit fields, strict-lock verification, externalized JSONL traces.

## Quick Start

```bash
evalkit --help
evalkit run --plugin rag_qa --script my_experiment.py --mode e2e --seeds 42 2026
evalkit run --benchmark bench.yaml --plugin my_project --strict-lock
evalkit re-eval <RUN_ID> --evaluator <EVALUATOR_ID> --evaluator-version <VERSION>
evalkit compare <RUN_ID_A> <RUN_ID_B>
evalkit verify <RUN_ID>
```

## Documentation

- [Documentation](https://docs.lanshi.dev/projects/evalkit/) — usage guide, architecture, API reference, and release notes
- [Project README](https://github.com/lanshi17/EvalKit/blob/master/README.md)
- [Source usage guide](https://github.com/lanshi17/EvalKit/blob/master/docs/USAGE.md)
- [Changelog and migration notes](https://github.com/lanshi17/EvalKit/blob/master/CHANGELOG.md)
- [SPEC](https://github.com/lanshi17/EvalKit/blob/master/SPEC.md)
- [Architecture baseline](https://github.com/lanshi17/EvalKit/blob/master/docs/architecture/ARCH-001-evalkit-v1.md)
- [Repository governance](https://github.com/lanshi17/EvalKit/blob/master/AGENTS.md)

## License

Apache License 2.0.
