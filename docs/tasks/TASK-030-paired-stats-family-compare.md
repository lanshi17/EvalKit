# TASK-030 — Sample-level paired statistics and comparison families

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

Add native sample-level paired comparison statistics and comparison-family
multiple-testing correction: paired differences, CI/p-values, deterministic
paired bootstrap, explicit missing-pair reporting, dataset/sample-fingerprint
validation, and Holm/BH adjusted p-values exposed through Python and CLI.

## Acceptance conditions

- AC-1: `evalkit.core.stats` exports `paired_t_test`, deterministic
  `paired_bootstrap`, `holm`, `benjamini_hochberg`, and `adjust_p_values` with
  fail-closed input validation.
- AC-2: `compare` / `compare_family` align by `sample_id`, raise
  `DigestMismatchError` on conflicting shared sample fingerprints, expose
  explicit missing dataset/metric sample lists and dataset digest consistency,
  and enrich two-run `paired` with p-value/t/bootstrap/error counts.
- AC-3: declaring `family`/`contrasts`/`correction` outputs top-level `family`
  with raw, Holm, BH, selected adjusted p-values, and significance; CLI
  `compare` exposes `--family`/`--correction`/`--contrast`/bootstrap flags and
  `ComparisonResult.as_dict()` includes `family`.
- AC-4: Contract/e2e tests cover statistics and compare behavior; full suite,
  docs checker, build/twine, and scans pass.

## Scope

- Target entities: `TASK-030`, `ADR-009`, `SPEC-001`
- ChangeSet: n/a (EPE CLI not installed)
- Write scope: `evalkit/core/stats.py`, `evalkit/core/ledger.py`,
  `evalkit/core/__init__.py`, `evalkit/__init__.py`, `evalkit/cli/main.py`,
  `evalkit/tests/contract/test_v1_3_feedback_contract.py`,
  `evalkit/tests/e2e/test_v1_3_cli_e2e.py`, `SPEC.md`, `docs/USAGE.md`,
  `CHANGELOG.md`, shared docs/task/evidence records
- Protected paths: `LICENSE`, `.gitignore`, `.github/workflows/**` (not modified)
- Dependencies: none added (standard library math/random only)

## Design notes (design → code)

Pure statistics live in `evalkit/core/stats.py`: Student-t two-sided p-values
via regularized incomplete beta, seeded resampling for bootstrap, and
order-preserving Holm/BH adjustments. `evalkit/core/ledger.py` computes paired
statistics from persisted `MetricResult`/`EvaluationRecord`/`ExecutionRecord`
and `RunManifest` records, fails closed on sample-fingerprint divergence, and
builds a family payload when `family` or `contrasts` is provided. Existing
two-run metric `paired` fields remain compatible; multi-run per-metric
`paired` stays `null` and families express multi-run contrasts.

## Verification

| Check | Command | Result | Evidence |
| --- | --- | --- | --- |
| Feedback contract tests | `.venv/bin/python -m pytest -q evalkit/tests/contract/test_v1_3_feedback_contract.py` | passed | EVIDENCE-074 |
| Feedback CLI e2e tests | `.venv/bin/python -m pytest -q evalkit/tests/e2e/test_v1_3_cli_e2e.py` | passed | EVIDENCE-075 |
| Full suite | `.venv/bin/python -m pytest -q evalkit/tests/` | passed (150 tests) | EVIDENCE-076 |
| Docs/build/scan | shared TASK-030 evidence refs | passed | EVIDENCE-077/078/079 |
