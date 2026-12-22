# TASK-020 — Rich aggregators, aggregation policies, and paired compare

Owner: repository owner
Protocol: v2
Type: feature
Tier: T3
Tooling: repo-native (client=dsh-pi, date=2026-12-22)
Risk: medium
Design status: draft (approval by: repository owner request in session; formal approval pending)
Implementation: implemented
Verification: passed
Evidence: unknown
Evidence refs: EVIDENCE-054, EVIDENCE-059, EVIDENCE-060, EVIDENCE-061, EVIDENCE-062
Supersedes: none
Superseded by: none

## Objective

Extend custom aggregation and comparison semantics: rich `AggregatorRecord`
inputs for custom aggregators, configurable weight key / empty-set / zero
denominator policies on `MetricSpec`, and sample-level paired diff with CI in
`compare` for two runs.

## Acceptance conditions

- AC-1: Custom aggregators with a `records` parameter receive `AggregatorRecord` items including details, status, sample metadata/input/reference; legacy `scores` aggregators still receive `list[float]`; report details record the selected interface.
- AC-2: `MetricSpec`/`@metric` accept `weight_key`, `empty_policy`, `zero_denominator_policy` with defaults preserving existing behavior; policies are validated and applied fail-closed (tests cover custom weight key, empty zero/one/error, zero denominator zero/error/skipped, micro_f1 auto).
- AC-3: `compare` on exactly two runs adds `paired` with `definition="candidate - baseline"`, matched sample IDs where both scores are finite, mean diff, std, and t-based 95% CI; one-run and three-run comparisons keep `paired=None`.
- AC-4: Existing aggregation/compare tests remain green; full suite, docs, build/scan evidence recorded.

## Scope

- Target entities: `TASK-020`, `ADR-008`
- ChangeSet: n/a（EPE CLI 未安装）
- Write scope: `evalkit/core/contracts.py`, `evalkit/core/decorators.py`, `evalkit/core/report.py`, `evalkit/core/ledger.py`, `evalkit/core/__init__.py`, `evalkit/__init__.py`, `evalkit/tests/contract/test_aggregate_policies.py`, shared docs/evidence
- Protected paths: `LICENSE`, `.gitignore`, `.github/workflows/**`
- Dependencies: none added

## Baseline / reproduction

Baseline: `master` at `db0bfa4` (P0 batch, 1.1.0 staged). Custom aggregators only received `list[float]`; `weighted_mean` read hard-coded `details.weight`; empty/zero denominator behavior fixed; `compare` lacked sample-level paired stats.

## Verification

| Check | Command | Result | Evidence |
| --- | --- | --- | --- |
| Aggregation/compare tests | `.venv/bin/python -m pytest -q evalkit/tests/contract/test_aggregate_policies.py` | passed | EVIDENCE-054 |
| Docs/build/scan/full suite | shared TASK-020 evidence refs | passed | EVIDENCE-059/060/061/062 |
