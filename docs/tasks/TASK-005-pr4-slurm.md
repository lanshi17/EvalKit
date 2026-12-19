# TASK-005 — Implement EvalKit PR-4 runtime_slurm extension

Owner: repository owner
Protocol: v2
Type: feature
Tier: T2
Tooling: repo-native (client=dsh 0.3.0-rc.4, date=2026-12-19)
Risk: medium
Design status: draft (approval by: none recorded; design source: ARCH-001 and SPEC-001 owner-provided baseline)
Implementation: implemented
Verification: passed
Evidence: unknown
Evidence refs: EVIDENCE-010, EVIDENCE-011, EVIDENCE-012
Supersedes: none
Superseded by: none

## Objective

Implement only EvalKit PR-4 per the owner directive and [ARCH-001](../architecture/ARCH-001-evalkit-v1.md): the independent optional `evalkit/runtime_slurm/` extension with validated `SlurmConfig`, deterministic `sbatch` script generation, a mockable `SlurmCLI` and `SubprocessSlurmClient`, and `SlurmRunner` implementing the core `Runner` contract with submit/status/collect/cancel, dry-run support, and idempotent failed/timeout shard recovery. Do not modify `evalkit/core/contracts.py` or any core file, do not let domain plugins import `runtime_slurm`, and do not create Web UI, Dashboard, DistributedRunner, or empty scaffold directories.

## Acceptance conditions

- AC-1: `evalkit/runtime_slurm/config.py` defines frozen strict Pydantic v2 `SlurmConfig` with `partition`, `account`, `qos`, `cpus_per_task`, `mem`, `gpus`, `time_limit`, `array_max_concurrency`, `workdir`, and `extra_sbatch_args`, plus deterministic `summary()` / `config_digest()`.
- AC-2: `evalkit/runtime_slurm/script.py` deterministically renders `sbatch` scripts with `set -euo pipefail`, deterministic environment snapshot, Slurm directive mappings for partition/account/qos/CPU/memory/GPU/time/workdir/log paths, Job Array concurrency (`--array=0-N%max`), and idempotent `--resume` invocation keyed by `(run_id, sample_id, test_digest)`.
- AC-3: `evalkit/runtime_slurm/client.py` defines `SlurmCLI` (Protocol) and `SubprocessSlurmClient` wrapping `sbatch`/`squeue`/`scancel` with subprocess timeout and clear `SlurmCommandError` / `SlurmCommandTimeoutError` mapping.
- AC-4: `evalkit/runtime_slurm/runner.py` defines `SlurmRunner(Runner)` supporting `submit` (single or Job Array), `status` (`PENDING`/`RUNNING`/`COMPLETED` and failure/timeout/cancel states), `collect`, and `cancel`; dry-run generates complete scripts, `SlurmConfig` summary, and a `RunManifest` without calling `sbatch`; retries use ledger `(run_id, sample_id, test_ref.digest)` idempotency to resubmit only failed/timeout shards without polluting completed results.
- AC-5: `evalkit/runtime_slurm/__init__.py` exports `SlurmConfig`, `SlurmRunner`, `SlurmCLI`, and `SubprocessSlurmClient`; `evalkit/pyproject.toml` registers `runtime_slurm` as an independent optional extension while keeping core + plugins installable without a Slurm environment.
- AC-6: `evalkit/tests/contract/test_pr4_slurm_runner.py` uses mock CLI clients to cover deterministic config/script generation, full submit/status/collect/cancel state machine, cross-runtime manifest component fingerprint equality between `LocalRunner` and dry-run `SlurmRunner`, failed/timeout array shard resubmission, and the core AST gate (`runtime_slurm`/`sbatch`/`squeue`/`scancel` absent from `evalkit/core/`); plugins do not import `runtime_slurm`.
- AC-7: Full suite `.venv/bin/python -m pytest -q evalkit/tests/` passes, docs link/path/ID check passes, `git diff --check` passes, and no forbidden files/directories are created.

## Scope

- Target entities: `SPEC-001`, `ARCH-001`, `TASK-005`, `EVIDENCE-010`, `EVIDENCE-011`, `EVIDENCE-012`
- ChangeSet: n/a（EPE CLI 未安装）
- Write scope: evalkit/runtime_slurm/__init__.py, evalkit/runtime_slurm/config.py, evalkit/runtime_slurm/script.py, evalkit/runtime_slurm/client.py, evalkit/runtime_slurm/runner.py, evalkit/pyproject.toml, evalkit/tests/contract/test_pr4_slurm_runner.py, docs/tasks/TASK-005-pr4-slurm.md, docs/evidence/EVIDENCE-010-pr4-slurm.md, AGENTS.md
- Protected paths: LICENSE, .gitignore, evalkit/core/*.py, evalkit/plugins/**/*.py, existing task/evidence records
- Dependencies: Python 3.14.4, pydantic 2.14.4, pytest 9.0.2, existing `evalkit.core` API; optional Slurm CLI binaries only at runtime for `SubprocessSlurmClient`, with no new Python dependencies

## Design notes (design → code)

- `SlurmConfig`: frozen `extra="forbid"` Pydantic model with single-line validation, positive CPU/memory/array/time limits, deterministic `summary()`, `config_digest()`, and fixed-order `sbatch_options()`.
- `script.py`: deterministic bytes from config/run_id/tasks/environment; renders fixed-order `#SBATCH` directives, `--array=0-N%max`, `%A_%a`/`%j` log mapping, deterministic sorted env exports, `set -euo pipefail`, `--resume` idempotent invocation comment/command line, and safe shell quoting.
- `client.py`: runtime-checkable `SlurmCLI` protocol (`sbatch`, `squeue`, `scancel`); `SubprocessSlurmClient` runs binaries with `subprocess.run`, captures output, parses job ids/states, maps timeouts to `SlurmCommandTimeoutError` and nonzero/malformed output to `SlurmCommandError` with returncode/stdout/stderr context.
- `runner.py`: `SlurmRunner` subclasses the core `Runner`, stores deterministic workspace plans/config summaries/result JSON files under the run's optional workspace, and keeps submission metadata in `SlurmSubmission`. Result files (`results/<sample>.json`) are collected into `ExecutionRecord`s; missing/failed/timeout shards become failed/timeout records so retries only resubmit entries without an existing `status == "ok"` ledger record. `collect` preserves existing `ok` records and never overwrites completed samples with later failures. Dry-run writes scripts, config summary, plan, and failed `DryRun` execution records without calling `sbatch`.
- Integration: `eval_run` consumes `SlurmRunner` through the unchanged core `Runner.run` contract; cross-runtime component fingerprints come from the same unchanged core resolution paths for dataset/test/evaluator/metric refs.

## Trace table (code → design)

| Entity | Implementation | Verification |
| --- | --- | --- |
| SPEC-001 | `evalkit/runtime_slurm/*.py`, `evalkit/pyproject.toml` | PR-4 contract tests in `test_pr4_slurm_runner.py` |
| ARCH-001 | `SlurmRunner(Runner)`, dry-run manifest flow, entry point/package isolation | full contract/e2e suite + AST core gate |
| TASK-005 | this task record | docs checker + EVIDENCE-010/011/012 |
| EVIDENCE-010 | `docs/evidence/EVIDENCE-010-pr4-slurm.md` | recorded full test command |
| EVIDENCE-011 | `docs/evidence/EVIDENCE-010-pr4-slurm.md` | recorded docs link/path/ID check |
| EVIDENCE-012 | `docs/evidence/EVIDENCE-010-pr4-slurm.md` | recorded `git diff --check` run |

## Baseline / reproduction

Baseline: committed HEAD `9c0d0867a5b133ee7f03a816cf32e71e3958fe57` plus the accepted but uncommitted PR-3 plugin working-tree changes (owner instruction: do not commit yet). PR-4 adds `runtime_slurm` without modifying `evalkit/core/`, `evalkit/plugins/`, or `evalkit/core/contracts.py`.

## Verification

| Check | Command | Result | Evidence |
| --- | --- | --- | --- |
| Full contract + e2e suite | `.venv/bin/python -m pytest -q evalkit/tests/` | passed (35 passed, exit 0) | EVIDENCE-010 |
| Docs links/paths/IDs | `python3 /home/yangzs/.agents/skills/btae-coding-agent/scripts/check-docs-links.py --root . --check-ids AGENTS.md SPEC.md docs` | passed (checked 14 file(s): ok, exit 0) | EVIDENCE-011 |
| Whitespace check | `git diff --check` | passed (exit 0) | EVIDENCE-012 |

## Risks / open questions

- Owner approval is not recorded separately; design status remains `draft` and evidence validity remains `unknown`.
- No CI, type checker, or linter exists; gates are local-only until CI is configured.
- `SubprocessSlurmClient` invokes real Slurm binaries only when used; tests use mock clients so no cluster or Slurm installation is required.
- Result collection expects workers to write the documented JSON result files under the runner workspace; the generated worker command is an idempotent resume invocation and real cluster deployment must provide the matching worker entrypoint implementation.
- `MultiprocessingRunner` still emits inherited Python 3.14 fork DeprecationWarnings; PR-4 leaves all core files unchanged.
