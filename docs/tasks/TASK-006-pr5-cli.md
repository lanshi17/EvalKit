# TASK-006 — Implement EvalKit PR-5 minimal CLI and end-to-end closure

Owner: repository owner
Protocol: v2
Type: feature
Tier: T2
Tooling: repo-native (client=dsh 0.3.0-rc.4, date=2026-12-20)
Risk: medium
Design status: draft (approval by: none recorded; design source: ARCH-001 and SPEC-001 owner-provided baseline)
Implementation: implemented
Verification: passed
Evidence: unknown
Evidence refs: EVIDENCE-013, EVIDENCE-014, EVIDENCE-015
Supersedes: none
Superseded by: none

## Objective

Implement only EvalKit PR-5 per the owner directive and [ARCH-001](../architecture/ARCH-001-evalkit-v1.md): a minimal `evalkit` CLI entrypoint in `evalkit/cli/main.py` orchestrating the existing `ExperimentLedger`, `ComponentRegistry`, `LocalRunner`, and `SlurmRunner` (including `--dry-run`) with the four subcommands `run`, `re-eval`, `compare`, and `verify`, plus the console script registration and PR-5 end-to-end tests. Do not modify `evalkit/core/contracts.py` or `evalkit/core/`, `evalkit/plugins/`, `evalkit/runtime_slurm/`, and do not create Web UI, Dashboard, DistributedRunner, or empty scaffold directories.

## Acceptance conditions

- AC-1: `evalkit/cli/main.py` provides `run`, `re-eval`, `compare`, and `verify`; `run` accepts plugin/script selection, mode, seeds, concurrency, `--strict-lock`, `--output-dir`, and `--slurm` / `--dry-run`; `re-eval` accepts existing `run_id` plus evaluator/metric selection and version flags; `compare` accepts multiple run ids; `verify` validates `RunManifest` and persisted `ArtifactRef` digest integrity fail-closed with nonzero exit on tamper.
- AC-2: CLI run loads `evalkit.components` entry-point plugins and optional user scripts via `runpy`, registers script-decorated components, resolves plugin-prefixed test/evaluator components generically (no domain scoring logic in CLI), forwards `judge_config`, and writes outputs under the requested ledger directory via `eval_run`.
- AC-3: CLI re-evaluation uses core `re_eval` with existing persisted executions and supports script-defined upgraded evaluator/metric versions, writing a new run without re-executing `Test`.
- AC-4: CLI compare emits JSON containing per-metric `mean`, `std`, `ok_count`, and `skipped_count`; CLI verify uses strict ledger verification and rejects tampered manifest/digest files with a nonzero exit code.
- AC-5: CLI `--slurm --dry-run` delegates to `SlurmRunner` without invoking real Slurm CLI binaries, emitting the generated script/script path, `SlurmConfig` summary/digest, and a `RunManifest` whose dataset/test/evaluator/metric component fingerprints match the local run.
- AC-6: `evalkit/pyproject.toml` registers `[project.scripts] evalkit = "evalkit.cli.main:main"` and packages `evalkit.cli`; editable install refreshed so `.venv/bin/evalkit` works.
- AC-7: `evalkit/tests/e2e/test_pr5_cli_e2e.py` covers all six required scenarios: CLI `run` for RAG QA and IE examples, zero-inference `re-eval`, multi-run `compare` statistics, `verify` valid/tampered exit codes, Slurm dry-run script/manifest fingerprints, and CLI AST isolation from domain scoring logic and shell-building details.
- AC-8: Full suite `.venv/bin/python -m pytest -q evalkit/tests/` passes, docs link/path/ID check passes, `git diff --check` passes, and core/plugins/runtime_slurm remain unchanged.

## Scope

- Target entities: `SPEC-001`, `ARCH-001`, `TASK-006`, `EVIDENCE-013`, `EVIDENCE-014`, `EVIDENCE-015`
- ChangeSet: n/a（EPE CLI 未安装）
- Write scope: evalkit/cli/__init__.py, evalkit/cli/main.py, evalkit/pyproject.toml, evalkit/tests/e2e/test_pr5_cli_e2e.py, docs/tasks/TASK-006-pr5-cli.md, docs/evidence/EVIDENCE-013-pr5-cli.md, AGENTS.md
- Protected paths: LICENSE, .gitignore, evalkit/core/**/*.py, evalkit/plugins/**/*.py, evalkit/runtime_slurm/**/*.py, existing task/evidence records
- Dependencies: Python 3.14.4, pydantic 2.14.4, pytest 9.0.2, existing `evalkit.core`, `evalkit.runtime_slurm`, and `evalkit.components` entry points; no new third-party dependencies

## Design notes (design → code)

- CLI architecture: `evalkit/cli/main.py` is an orchestration-only layer. It builds a fresh `ComponentRegistry`, discovers `evalkit.components` entry points, optionally loads a Python script with `runpy`, registers decorated components from the script namespace, and selects dataset/test/evaluator records generically by explicit id/version, plugin-id prefix, mode token, or script-component preference.
- `run`: creates an `ExperimentLedger` at `--output-dir`, selects `LocalRunner` / `MultiprocessingRunner` / `SlurmRunner`, parses seeds and JSON `judge_config`, sets `EVALKIT_CLI_MODE` for script datasets, invokes core `eval_run` with exact component refs and strict-lock flag, and prints a JSON payload including manifest, manifest path, summary, metric results, and optional Slurm script/config summary.
- `re-eval`: loads optional script components (new evaluator/metric versions), resolves explicit or selected evaluators, validates requested metric ids/versions against evaluator metadata, calls core `re_eval` without test execution, and prints the new run manifest/summary.
- `compare`: calls `ExperimentLedger.compare` and prints the comparison mapping including `mean`/`std`/`ok_count`/`skipped_count`.
- `verify`: calls `ExperimentLedger.verify_run(..., strict_lock=True, registry=...)`, prints counts on success, and converts any `EvalKitError`/orchestration failure into JSON stderr plus exit code 1 (fail-closed).
- Isolation: CLI contains no domain metric formulas, no plugin imports, and no shell-command string assembly; Slurm behavior stays inside `evalkit.runtime_slurm`.

## Trace table (code → design)

| Entity | Implementation | Verification |
| --- | --- | --- |
| SPEC-001 | `evalkit/cli/main.py`, `evalkit/pyproject.toml` | PR-5 CLI e2e suite |
| ARCH-001 | CLI orchestration over core/plugins/Slurm/ledger | full contract/e2e suite + isolation AST test |
| TASK-006 | this task record | docs checker + EVIDENCE-013/014/015 |
| EVIDENCE-013 | `docs/evidence/EVIDENCE-013-pr5-cli.md` | recorded full test command |
| EVIDENCE-014 | `docs/evidence/EVIDENCE-013-pr5-cli.md` | recorded docs link/path/ID check |
| EVIDENCE-015 | `docs/evidence/EVIDENCE-013-pr5-cli.md` | recorded `git diff --check` run |

## Baseline / reproduction

Baseline: clean `master` at `a4b0d0bfba690a77f42106a240c5d49212c346a8` with PR-1 through PR-4 accepted and 35 tests passing. PR-5 adds only the CLI package, console script metadata, e2e tests, and task/evidence docs; core/plugins/runtime_slurm are unchanged.

## Verification

| Check | Command | Result | Evidence |
| --- | --- | --- | --- |
| Full contract + e2e suite | `.venv/bin/python -m pytest -q evalkit/tests/` | passed (41 passed, exit 0) | EVIDENCE-013 |
| Docs links/paths/IDs | `python3 /home/yangzs/.agents/skills/btae-coding-agent/scripts/check-docs-links.py --root . --check-ids AGENTS.md SPEC.md docs` | passed (checked 16 file(s): ok, exit 0) | EVIDENCE-014 |
| Whitespace check | `git diff --check` | passed (exit 0) | EVIDENCE-015 |

## Risks / open questions

- Owner approval is not recorded separately; design status remains `draft` and evidence validity remains `unknown`.
- No CI, type checker, or linter exists; gates are local-only until CI is configured.
- Script-based `run` expects a module-level `target` (or `TARGET`/`build_target`) and a decorated dataset component; plugin-only runs without a script intentionally fail unless a dataset component is registered elsewhere.
- CLI selection is generic by plugin prefix/mode; explicit `--dataset` / `--test` / `--evaluator` flags disambiguate multiple registered components.
- Inherited PR-2 fork DeprecationWarning remains; PR-5 leaves core untouched.
