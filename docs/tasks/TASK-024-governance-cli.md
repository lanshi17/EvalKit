# TASK-024 — Governance CLI: lock, validate, and components commands

Owner: repository owner
Protocol: v2
Type: feature
Tier: T2
Tooling: repo-native (client=dsh-pi, date=2026-12-22)
Risk: low
Design status: draft (approval by: repository owner request in session; formal approval pending)
Implementation: implemented
Verification: passed
Evidence: unknown
Evidence refs: EVIDENCE-057, EVIDENCE-059, EVIDENCE-060, EVIDENCE-061, EVIDENCE-062
Supersedes: none
Superseded by: none

## Objective

Add `evalkit lock`, `evalkit validate`, and `evalkit components` commands so
benchmark locking, preflight validation, and component enumeration no longer
need project-local scripts.

## Acceptance conditions

- AC-1: `evalkit lock --benchmark ...` fills missing component digests from the registry and missing resource digests from `--resource-base-dir`, validates `BenchmarkSpec`, writes canonical YAML with `--output`/`--write`, and `--check` fails closed with `StaleBenchmarkLock` when stale; missing components fail closed.
- AC-2: `evalkit validate --benchmark ...` resolves dataset/test/target/evaluator/metric/aggregator refs and resources, evaluates only the dataset (honoring `--config` override), and reports sample count/content digest without executing targets.
- AC-3: `evalkit components list|describe` enumerates/describes registry components (including built-in `target_predict`) with `--kind/--version/--plugin/--script` filters and fail-closed missing/ambiguous errors.
- AC-4: E2E tests cover lock generate/check/stale/errors, validate with and without `--config`, components list/describe/filter/missing; full suite, docs, build/scan evidence recorded.

## Scope

- Target entities: `TASK-024`, `ADR-008`
- ChangeSet: n/a（EPE CLI 未安装）
- Write scope: `evalkit/cli/main.py`, `evalkit/tests/e2e/test_cli_governance_e2e.py`, shared docs/evidence
- Protected paths: `LICENSE`, `.gitignore`, `.github/workflows/**`
- Dependencies: none added

## Baseline / reproduction

Baseline: `master` at `db0bfa4`. CLI only had run/re-eval/compare/verify; downstream maintained `lock_evalkit_benchmarks.py` and smoke scripts.

## Verification

| Check | Command | Result | Evidence |
| --- | --- | --- | --- |
| CLI governance e2e | `.venv/bin/python -m pytest -q evalkit/tests/e2e/test_cli_governance_e2e.py` | passed | EVIDENCE-057 |
| Docs/build/scan/full suite | shared TASK-024 evidence refs | passed | EVIDENCE-059/060/061/062 |
