# TASK-031 — Multi-experiment plan orchestration and manifest metadata

Owner: repository owner
Protocol: v2
Type: feature
Tier: T3
Tooling: repo-native (client=dsh-pi, date=2026-12-22)
Risk: medium
Design status: draft (approval by: repository owner feedback in session; formal approval pending)
Implementation: implemented
Verification: passed
Evidence: EVIDENCE-074, EVIDENCE-075, EVIDENCE-076, EVIDENCE-077, EVIDENCE-078, EVIDENCE-079
Supersedes: none
Superseded by: none

## Objective

Add native multi-experiment plan/suite models, manifest experiment metadata,
and a `evalkit plan` command that executes missing runs, reuses healthy runs,
expands matrix arms with config deduplication, applies stage dependencies and
gates, separates exploratory/confirmatory claim scopes, marks blocked/external
stages, validates shared-baseline reuse, reuses targets in-process, and writes
a coupled report.

## Acceptance conditions

- AC-1: `RunManifest` persists defaulted `stage_id`, `experiment_id`,
  `family_id`, `claim_scope`, `confirmatory_allowed`, and `tags`; old manifests
  load unchanged; `confirmatory_allowed=True` requires
  `claim_scope="confirmatory"`; `eval_run`/`run_benchmark` accept the fields.
- AC-2: `evalkit.core.plan` provides frozen models, `load_plan`,
  `expand_plan_experiments`, and `validate_plan_references` covering stage
  dependencies/cycles, gate references, matrix axes/exclusions, deterministic
  run ids, and contrast/family validation.
- AC-3: `evalkit plan PLAN.yaml` orchestrates stages, deduplicates identical
  effective configs, reuses healthy runs after config/content/scope checks,
  blocks confirmatory reuse of exploratory/development runs, marks
  blocked/external stages, evaluates gates with family-adjusted p-values,
  returns `status="gated"`/non-zero on gate failure, writes a persisted coupled
  report, and reuses target instances in-process when `reuse_targets` is true.
- AC-4: Tests cover plan loading/expansion, manifest metadata, plan CLI e2e
  including target reuse dedup and confirmatory gating; full suite/docs/build/
  scan gates pass.

## Scope

- Target entities: `TASK-031`, `ADR-009`, `SPEC-001`
- ChangeSet: n/a (EPE CLI not installed)
- Write scope: `evalkit/core/plan.py`, `evalkit/core/contracts.py`,
  `evalkit/core/ledger.py`, `evalkit/core/benchmark.py`,
  `evalkit/core/__init__.py`, `evalkit/__init__.py`, `evalkit/cli/main.py`,
  `evalkit/tests/contract/test_v1_3_feedback_contract.py`,
  `evalkit/tests/e2e/test_v1_3_cli_e2e.py`, `SPEC.md`, `docs/USAGE.md`,
  `docs/architecture/ARCH-001-evalkit-v1.md`, `CHANGELOG.md`, docs/task/evidence
- Protected paths: `LICENSE`, `.gitignore`, `.github/workflows/**` (not modified)
- Dependencies: none added

## Design notes (design → code)

`evalkit/core/plan.py` holds Pydantic models, YAML/JSON loading, keyed-list
normalization, cycle/reference validation, matrix axis expansion (dotted paths
into config mappings), and deterministic run-id derivation. The CLI plan runner
builds effective project configs from the project + experiment overrides,
deduplicates by effective config digest (excluding experiment id), resolves
runs with existing manifest/data/fingerprint/metadata checks, caches targets by
resolved target source/config/fingerprint, evaluates gates from family compare
payloads, and writes `.evalkit/plans/<plan_id>/report.json`.

## Verification

| Check | Command | Result | Evidence |
| --- | --- | --- | --- |
| Feedback contract tests | `.venv/bin/python -m pytest -q evalkit/tests/contract/test_v1_3_feedback_contract.py` | passed | EVIDENCE-074 |
| Feedback CLI e2e tests | `.venv/bin/python -m pytest -q evalkit/tests/e2e/test_v1_3_cli_e2e.py` | passed | EVIDENCE-075 |
| Full suite | `.venv/bin/python -m pytest -q evalkit/tests/` | passed (150 tests) | EVIDENCE-076 |
| Docs/build/scan | shared TASK-031 evidence refs | passed | EVIDENCE-077/078/079 |
