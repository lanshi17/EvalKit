# TASK-032 — Failed-run health, prune, rerun-failed, and reuse diagnostics

Owner: repository owner
Protocol: v2
Type: feature
Tier: T2
Tooling: repo-native (client=dsh-pi, date=2026-12-22)
Risk: low
Design status: draft (approval by: repository owner feedback in session; formal approval pending)
Implementation: implemented
Verification: passed
Evidence: EVIDENCE-074, EVIDENCE-075, EVIDENCE-076, EVIDENCE-077, EVIDENCE-078, EVIDENCE-079
Supersedes: none
Superseded by: none

## Objective

Provide explicit failed-run lifecycle operations and actionable reuse errors:
classify run health, prune run directories, replace failed/corrupt runs via
`rerun_failed`/`--rerun-failed`, and report differing manifest fields, run
state, and remediation when a run id is reused with a different manifest.

## Acceptance conditions

- AC-1: `ExperimentLedger.run_health` classifies `complete`/`failed`/`corrupt`
  with execution/metric error counts, missing files, and integrity marker;
  `ExperimentLedger.prune` validates containment and refuses complete runs when
  `only_failed=True`; CLI `evalkit prune` exposes the same behavior with
  `--failed-only`/`--dry-run`/`--output`.
- AC-2: `eval_run`/`run_benchmark` accept `rerun_failed=True` (CLI
  `--rerun-failed`), require an explicit run id, replace failed/corrupt runs,
  and reject complete runs; manifest conflicts raise `RegistryConflictError`
  with differing fields, existing state, and `rerun_failed`/`prune` guidance
  before executing test samples.
- AC-3: Contract/e2e tests cover health/prune/rerun-failed/conflict diagnostics;
  full suite/docs/build/scan gates pass.

## Scope

- Target entities: `TASK-032`, `ADR-009`, `SPEC-001`
- ChangeSet: n/a (EPE CLI not installed)
- Write scope: `evalkit/core/ledger.py`, `evalkit/core/benchmark.py`,
  `evalkit/cli/main.py`, `evalkit/tests/contract/test_v1_3_feedback_contract.py`,
  `evalkit/tests/e2e/test_v1_3_cli_e2e.py`, `SPEC.md`, `docs/USAGE.md`,
  `CHANGELOG.md`, shared docs/task/evidence records
- Protected paths: `LICENSE`, `.gitignore`, `.github/workflows/**` (not modified)
- Dependencies: none added

## Design notes (design → code)

`run_health` reads persisted manifest/executions/evaluations/metrics/report and
marks corrupt parse failures separately from incomplete/dirty failures.
`prune` pre-validates all target ids, resolves and checks ledger-root
containment, then removes directories unless `dry_run`. `_prepare_existing_run`
prunes only failed/corrupt runs for `rerun_failed` and rejects complete runs.
`save_manifest` uses `manifest_difference_fields` plus `run_health` to build an
actionable conflict error.

## Verification

| Check | Command | Result | Evidence |
| --- | --- | --- | --- |
| Feedback contract tests | `.venv/bin/python -m pytest -q evalkit/tests/contract/test_v1_3_feedback_contract.py` | passed | EVIDENCE-074 |
| Feedback CLI e2e tests | `.venv/bin/python -m pytest -q evalkit/tests/e2e/test_v1_3_cli_e2e.py` | passed | EVIDENCE-075 |
| Full suite | `.venv/bin/python -m pytest -q evalkit/tests/` | passed (150 tests) | EVIDENCE-076 |
| Docs/build/scan | shared TASK-032 evidence refs | passed | EVIDENCE-077/078/079 |
