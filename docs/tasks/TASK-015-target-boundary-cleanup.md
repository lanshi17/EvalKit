# TASK-015 — Clean target factory boundary and ship evalkit-core 1.0.8

Owner: repository owner
Protocol: v2
Type: refactor
Tier: T2
Tooling: repo-native (client=dsh-pi, date=2026-12-22)
Risk: low
Design status: draft (approval by: repository owner request in session; formal approval pending)
Implementation: implemented
Verification: passed
Evidence: unknown
Evidence refs: EVIDENCE-039, EVIDENCE-040, EVIDENCE-041
Supersedes: none
Superseded by: none

## Objective

Audit core/plugin boundaries and optimize before the next release: move target
factory resolution out of the execution runner into a dedicated
`evalkit.core.targets` module, expose `call_target_builder` consistently from
the root package API, simplify duplicated legacy target fallback branches in
the CLI, and keep behavior covered by contract/e2e tests. Release as
`evalkit-core 1.0.8`.

## Acceptance conditions

- AC-1: Target factory helpers live in `evalkit/core/targets.py`; `runner.py` no longer owns `call_target_builder`/`resolve_target`; core exports and root `evalkit` exports expose `call_target_builder` and `resolve_target`.
- AC-2: CLI target resolution keeps the documented precedence (benchmark locked target > explicit `--target` > legacy namespace preferred for non-plugin mode > plugin/unique target selection > legacy fallback) with duplicate legacy lookup removed.
- AC-3: Boundary/isolation tests pass; core AST purity remains clean; full suite passes (79 tests).
- AC-4: Docs/ID checker, whitespace, secret scan, local build/twine metadata check pass; tag `v1.0.8` publishes; PyPI 1.0.8 metadata retains Documentation URL and description link.

## Scope

- Target entities: `TASK-015`, `EVIDENCE-039`, `EVIDENCE-040`, `EVIDENCE-041`
- ChangeSet: n/a（EPE CLI 未安装）
- Write scope: `evalkit/core/targets.py`, `evalkit/core/runner.py`, `evalkit/core/benchmark.py`, `evalkit/core/__init__.py`, `evalkit/__init__.py`, `evalkit/cli/main.py`, `evalkit/tests/contract/test_target_component_contract.py`, `evalkit/pyproject.toml`, `README.md`, `AGENTS.md`, `docs/tasks/TASK-015-target-boundary-cleanup.md`, `docs/evidence/EVIDENCE-039-target-boundary-tests.md`, `docs/evidence/EVIDENCE-040-target-boundary-docs.md`, `docs/evidence/EVIDENCE-041-target-boundary-release.md`
- Protected paths: `LICENSE`, `.gitignore`, existing core schema/task/evidence files
- Dependencies: none added

## Design notes (design → code)

- Boundary: `runner.py` executes samples; target adapter resolution belongs with component/registry helpers. New `targets.py` owns factory invocation and locked target resolution while reusing `resolve_component` validation.
- Root API consistency: `call_target_builder` was exported from `evalkit.core` but omitted from `evalkit`; now both export both target helpers.
- CLI cleanup: collapse repeated legacy namespace lookups in `_resolve_cli_target` into one checked fallback while preserving existing precedence and error text; existing plugin/live/script CLI e2e tests pin behavior.
- Strict boundary audit: core purity AST gate scans all core files (including new `targets.py`); no domain/plugin tokens introduced.

## Trace table (code → design)

| Entity | Implementation | Verification |
| --- | --- | --- |
| TASK-015 | targets.py, runner/benchmark/core/CLI imports, root API export, CLI dedup | EVIDENCE-039/040/041 |

## Baseline / reproduction

Baseline: `master` at `857b6fa` (`evalkit-core` 1.0.7). Boundary audit found target factory construction living in `runner.py` alongside sample execution, root API missing `call_target_builder`, and duplicated legacy target fallback branches in `_resolve_cli_target`.

## Verification

| Check | Command | Result | Evidence |
| --- | --- | --- | --- |
| Full suite + build | `.venv/bin/python -m pytest -q evalkit/tests/` + build/twine | passed (79 tests, exit 0) | EVIDENCE-039 |
| Docs/IDs + whitespace | docs checker + `git diff --check` | passed (exit 0) | EVIDENCE-040 |
| Release / PyPI | tag `v1.0.8`; PyPI JSON metadata/description check | passed | EVIDENCE-041 |

## Risks / open questions

- Internal helper location moved from `evalkit.core.runner` to `evalkit.core.targets`; public imports from `evalkit`/`evalkit.core` remain supported; any external deep import from `runner` would need updating.
- Owner formal approval record remains pending; design status remains `draft`.
