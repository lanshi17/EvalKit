# EvalKit (V1.0 Baseline)

**Reproducible AI evaluation without coupling your core framework to domain logic.**

EvalKit is a lightweight, plugin-based evaluation toolkit for teams that need trustworthy experiments across projects. It locks every run's data, test, target, evaluator, and metric identities with SemVer + SHA-256, persists an auditable ledger, and lets you re-score cached predictions without paying for inference twice.

## Why EvalKit

- **Reproducible by default** — frozen `RunManifest`s, digest-locked `ArtifactRef`s, seeds, environment digests, and `judge_config` audit metadata.
- **Fail-closed, not best-effort** — tampered digests raise `DigestMismatchError`; strict mode never silently falls back to `latest`.
- **Fast iteration** — zero-inference `re-eval` upgrades evaluators/metrics; multi-seed `compare` reports `mean`, `std`, 95% confidence intervals, `ok_count`, and `skipped_count`.
- **Clean statistics** — failed/timeout or otherwise inapplicable samples are isolated as `skipped` (`score=None`) instead of polluting means; `mean`/`macro_f1` average valid per-sample scores, while custom `@aggregator`/`micro_f1` cover pooled totals. Sample-level paired comparisons report missing pairs, paired t/bootstrap statistics, and Holm/BH adjusted p-values across comparison families.
- **Multi-experiment plans** — declarative `plan`/suite YAML orchestrates stages, gates, contrast families, matrix expansion with config deduplication, exploratory/confirmatory claim scopes, blocked/external boundaries, and shared-baseline reuse with a persisted coupled report.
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
| `evalkit/cli/` | `evalkit` CLI: `init`, `run`, `re-eval`, `compare`, `verify`, `prune`, `plan`, `validate`, `lock`, `components`, `doctor`, `paths`, `migrate` |

## Quick Start

```bash
python3 -m venv --system-site-packages .venv
.venv/bin/python -m pip install -e "evalkit[dev]"

.venv/bin/python -m pytest -q evalkit/tests/
.venv/bin/evalkit --help

# Scaffold a project (configs, src plugin, datasets, reports, tests, pyproject)
.venv/bin/evalkit init my-eval
cd my-eval
../.venv/bin/evalkit run --project evalkit.yaml
../.venv/bin/evalkit validate --project evalkit.yaml
../.venv/bin/evalkit doctor
../.venv/bin/evalkit paths
```

## CLI at a Glance

```bash
# Run a RAG QA or IE experiment (script provides dataset + target)
.venv/bin/evalkit run --plugin rag_qa --script my_experiment.py --mode e2e --seeds 42 2026

# Run a project whose data, target, runtime, and scoring configs are separate files
.venv/bin/evalkit run --project evalkit.yaml

# Run a locked declarative benchmark (YAML/JSON component refs, optionally with target ref);
# component/target plugins can run without --script.
.venv/bin/evalkit run --benchmark bench.yaml --plugin my_project --strict-lock

# Inspect a Slurm job script without submitting it
.venv/bin/evalkit run --plugin rag_qa --script my_experiment.py --mode e2e --slurm --dry-run

# Re-score cached predictions, compare runs, and verify audit integrity
.venv/bin/evalkit re-eval <RUN_ID> --evaluator <EVALUATOR_ID> --evaluator-version <VERSION>
.venv/bin/evalkit compare <RUN_ID_A> <RUN_ID_B> --family primary --correction holm
.venv/bin/evalkit verify <RUN_ID> --script my_experiment.py
.venv/bin/evalkit plan experiments/plan.yaml
.venv/bin/evalkit prune <FAILED_RUN_ID> --failed-only
# Inspect project layout/config diagnostics, lock data content, or migrate legacy data dirs
.venv/bin/evalkit validate --project evalkit.yaml --strict
.venv/bin/evalkit doctor
.venv/bin/evalkit paths --project evalkit.yaml
.venv/bin/evalkit lock --project evalkit.yaml --benchmark benchmarks --write --content
.venv/bin/evalkit migrate --project evalkit.yaml --apply
# Offline audit when component definitions are not loaded
.venv/bin/evalkit verify <RUN_ID> --allow-unresolved
```

All commands write runs under `.evalkit/runs` by default (`--output-dir` to override) and emit machine-readable JSON. Use `evalkit --version` to print the installed version. Use `--summary-only` for compact run payloads (per-sample `metric_results`, per-run `scores`/`details`, and duplicate report blocks are omitted; the full report stays at `report_path`); `run`/`re-eval` fail closed on metric errors unless `--allow-metric-errors` is passed. Strict `verify` requires component definitions via `--script`/plugins so all manifest references resolve, unless `--allow-unresolved` is passed; it also requires `integrity.json` and fails with `DigestMismatchError` if that record is missing or unreadable or if any covered ledger file was modified (explicit `--allow-missing-integrity` degrades with a warning and `integrity_checked: false`). For multi-seed `run`, top-level `run_id`/`manifest`/`summary`/`report`/`report_path` describe the primary (first) seed; use `run_ids` and `reports` for every seed. Run seeds are passed to tests/adapters accepting `seed`/`sample_seed`; summaries and CLI output report `seed_consumed` (`false` for legacy tests/targets that do not consume seed).

## Learn More

- **[Online documentation](https://docs.lanshi.dev/projects/evalkit/)** — published usage and architecture guide linked from the PyPI project page.
- **[Usage Guide / 使用指南](docs/USAGE.md)** — installation, RAG QA and IE scripts, Python API, Judge configs, ledger recovery, Slurm workflows, and troubleshooting.
- **[Changelog](CHANGELOG.md)** — release history, migration notes (including the 1.0.8 target-helper import move), and `@target` config semantics.
- **[SPEC.md](SPEC.md)** — V1 observable behavior, contracts, and acceptance conditions.
- **[ARCH-001](docs/architecture/ARCH-001-evalkit-v1.md)** — V1.0 architecture baseline and staged delivery plan.
- **[ADR-001](docs/adr/ADR-001-core-contracts.md)** — core contract and registry design decisions.
- **[ADR-002](docs/adr/ADR-002-v1-completion-contracts.md)** — V1 completion design for benchmarks, reports, intervals, and execution metadata.
- **[ADR-003](docs/adr/ADR-003-fail-closed-hardening.md)** — V1.1 fail-closed hardening for content locking, strict verification, config digests, and CLI error gates.
- **[ADR-009](docs/adr/ADR-009-feedback-batch-targets-stats-plans.md)** — 1.2.3 feedback batch: target resolution, paired/family statistics, plan orchestration, failed-run lifecycle, and discovery contracts.
- **[ADR-010](docs/adr/ADR-010-compact-summary-version-and-discovery-warning.md)** — 1.2.4 follow-up: compact `--summary-only`, top-level `--version`, and duplicate built-in registration warning.
- **[ADR-011](docs/adr/ADR-011-project-paths-checks-resource-sets-aliases.md)** — 1.2.5 project paths/validation/migration, directory resource sets, dataset content locking, batch locking, and component aliases.
- **[AGENTS.md](AGENTS.md)** — repository charter, boundaries, and verification rules.
- **[docs/tasks/](docs/tasks/)** / **[docs/evidence/](docs/evidence/)** — task traces and local verification evidence.

## Status

V1.0 baseline plus completion contracts (TASK-008), V1.1 fail-closed hardening (TASK-009), V1.1.1 integrity/seed fixes (TASK-010, `evalkit-core` 1.0.3), CI/release automation (TASK-011), locked target component plugins plus CLI timeout verification (TASK-012), PyPI metadata docs links (TASK-013/014), target boundary/config follow-ups (TASK-015/016, 1.0.8/1.0.9), P0 runtime configs/resources/target protocol (TASK-017..019, 1.1.0), P1/P2 aggregation/resources/discovery/runner/governance/store (TASK-020..025, 1.2.0), decoupled project initialization and src-layout scaffold (TASK-027/028, 1.2.1/1.2.2), the 1.2.3 feedback batch for target resolution, CLI JSON isolation, project context, discovery, paired/family statistics, plan orchestration, and failed-run lifecycle (TASK-029..032, `evalkit-core` 1.2.3), the 1.2.4 follow-up for compact `--summary-only`, `--version`, and duplicate built-in warnings (TASK-033), plus the 1.2.5 project-migration batch for path context, validation/doctor, migrate, directory resource sets, dataset content locking, batch locking, and component aliases (TASK-034, `evalkit-core` 1.2.5): **168 tests passing** across PR-1 to PR-5, V1 completion, V1.1/V1.2/V1.2.3/V1.2.4/V1.2.5 contracts, CI governance, target plugin, release metadata, boundary, runtime-config, resource, target-protocol, aggregation, discovery, remote, store, project-config, and feedback suites. GitHub Actions CI/release workflows are configured (type/lint tooling remains unconfigured). Known non-blocking note: Python 3.14 emits two `fork()` `DeprecationWarning`s in the PR-2 multiprocessing test.

## CI & Release

- `.github/workflows/ci.yml` runs the pytest matrix (Python 3.11 / 3.14), docs link/path/ID checker, whitespace check, secret pattern scan, and build + `twine check` on pull requests and pushes to `master`.
- `.github/workflows/release.yml` runs on tags `v*`: it reuses CI, verifies `v<TAG> == pyproject version == __version__`, builds and validates distributions, then publishes to PyPI through Trusted Publishing (`pypa/gh-action-pypi-publish` with OIDC `id-token` permission set to write).
- One-time owner setup: configure the PyPI Trusted Publisher for project `evalkit-core` (`owner=lanshi17`, `repo=EvalKit`, `workflow=release.yml`, `environment=pypi`) and create/approve the GitHub `pypi` environment if manual approval is desired. No long-lived PyPI token is stored in the repository.
