# EvalKit (V1.0 Baseline)

**Reproducible AI evaluation without coupling your core framework to domain logic.**

EvalKit is a lightweight, plugin-based evaluation toolkit for teams that need trustworthy experiments across projects. It locks every run's data, test, evaluator, and metric identities with SemVer + SHA-256, persists an auditable ledger, and lets you re-score cached predictions without paying for inference twice.

## Why EvalKit

- **Reproducible by default** — frozen `RunManifest`s, digest-locked `ArtifactRef`s, seeds, environment digests, and `judge_config` audit metadata.
- **Fail-closed, not best-effort** — tampered digests raise `DigestMismatchError`; strict mode never silently falls back to `latest`.
- **Fast iteration** — zero-inference `re-eval` upgrades evaluators/metrics; multi-seed `compare` reports `mean`, `std`, 95% confidence intervals, `ok_count`, and `skipped_count`.
- **Clean statistics** — failed/timeout samples are isolated as `skipped` instead of polluting valid-sample means.
- **Domain-neutral core** — `evalkit/core/` stays free of domain logic; RAG QA and IE ship as plugins, and your own plugins register via `evalkit.components` entry points.
- **Declarative benchmarks** — the same registry accepts Python decorators and locked YAML/JSON benchmark specs; `@aggregator` components and built-in metric specs produce persisted `Report`s.
- **Laptop to HPC** — one `Runner` contract across local, multiprocessing, and optional Slurm execution (including dry-run script generation and failed-shard recovery).

## What's Inside

| Area | What you get |
| --- | --- |
| `evalkit/core/` | Pydantic v2 contracts, canonical hashing, decorators, registry, YAML/JSON benchmark loader, report aggregation, local/multiprocessing runners, experiment ledger |
| `evalkit/plugins/rag_qa/` | RAG QA modes (`retrieval_only`, `generation_only`, `e2e`), retrieval/generation/citation/latency/token metrics, injectable Judge protocol |
| `evalkit/plugins/ie/` | NER/relation/attribute/nested-JSON schemas, canonical JSON normalization with explicit alias locks, entity/relation/field/schema metrics |
| `evalkit/runtime_slurm/` | Optional Slurm adapter (`sbatch` / `squeue` / `scancel`, Job Array recovery, dry-run manifest parity) |
| `evalkit/cli/` | `evalkit` CLI: `run`, `re-eval`, `compare`, `verify` |

## Quick Start

```bash
python3 -m venv --system-site-packages .venv
.venv/bin/python -m pip install -e "evalkit[dev]"

.venv/bin/python -m pytest -q evalkit/tests/
.venv/bin/evalkit --help
```

## CLI at a Glance

```bash
# Run a RAG QA or IE experiment (script provides dataset + target)
.venv/bin/evalkit run --plugin rag_qa --script my_experiment.py --mode e2e --seeds 42 2026

# Run a locked declarative benchmark (YAML/JSON component refs)
.venv/bin/evalkit run --benchmark bench.yaml --script my_experiment.py

# Inspect a Slurm job script without submitting it
.venv/bin/evalkit run --plugin rag_qa --script my_experiment.py --mode e2e --slurm --dry-run

# Re-score cached predictions, compare runs, and verify audit integrity
.venv/bin/evalkit re-eval <RUN_ID> --evaluator <EVALUATOR_ID> --evaluator-version <VERSION>
.venv/bin/evalkit compare <RUN_ID_A> <RUN_ID_B>
.venv/bin/evalkit verify <RUN_ID>
```

All commands write runs under `.evalkit/runs` by default (`--output-dir` to override) and emit machine-readable JSON. Use `--summary-only` for compact run payloads; `run`/`re-eval` fail closed on metric errors unless `--allow-metric-errors` is passed, and `verify` requires all manifest references to resolve unless `--allow-unresolved` is passed.

## Learn More

- **[Usage Guide / 使用指南](docs/USAGE.md)** — installation, RAG QA and IE scripts, Python API, Judge configs, ledger recovery, Slurm workflows, and troubleshooting.
- **[SPEC.md](SPEC.md)** — V1 observable behavior, contracts, and acceptance conditions.
- **[ARCH-001](docs/architecture/ARCH-001-evalkit-v1.md)** — V1.0 architecture baseline and staged delivery plan.
- **[ADR-001](docs/adr/ADR-001-core-contracts.md)** — core contract and registry design decisions.
- **[ADR-002](docs/adr/ADR-002-v1-completion-contracts.md)** — V1 completion design for benchmarks, reports, intervals, and execution metadata.
- **[ADR-003](docs/adr/ADR-003-fail-closed-hardening.md)** — V1.1 fail-closed hardening for content locking, strict verification, config digests, and CLI error gates.
- **[AGENTS.md](AGENTS.md)** — repository charter, boundaries, and verification rules.
- **[docs/tasks/](docs/tasks/)** / **[docs/evidence/](docs/evidence/)** — task traces and local verification evidence.

## Status

V1.0 baseline plus completion contracts (TASK-008) and V1.1 fail-closed hardening (TASK-009): **61 tests passing** across PR-1 to PR-5, V1 completion, and V1.1 hardening suites. No CI/type/lint configuration yet; checks are local-only. Known non-blocking note: Python 3.14 emits two `fork()` `DeprecationWarning`s in the PR-2 multiprocessing test.
