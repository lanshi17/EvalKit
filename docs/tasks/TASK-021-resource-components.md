# TASK-021 — Resource components and resolver cache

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
Evidence refs: EVIDENCE-055, EVIDENCE-059, EVIDENCE-060, EVIDENCE-061, EVIDENCE-062
Supersedes: none
Superseded by: none

## Objective

Allow `@metric`/`@evaluator`/`@aggregator` to declare locked resource refs whose
digests participate in component identity and manifests, and provide a
`ResourceResolver` handle with digest-keyed caching and closure resolution.

## Acceptance conditions

- AC-1: `@metric`, `@evaluator`, `@aggregator` accept `resources=`; resource refs are stored in metadata and included in `sha256_callable(..., resources=...)` component digest; registry/report/runner verification recompute them consistently.
- AC-2: `eval_run`/`run_benchmark` collect evaluator/metric resource metadata, validate and merge into `RunManifest.resources`; conflicting `resource_id` declarations fail closed; strict verify re-checks them.
- AC-3: `ResourceResolver` resolves fail-closed, caches loader results per resource digest, supports `closure(resources)`, and is exported from `evalkit.core`/`evalkit`.
- AC-4: Existing resource/component tests remain green; full suite, docs, build/scan evidence recorded.

## Scope

- Target entities: `TASK-021`, `ADR-008`
- ChangeSet: n/a（EPE CLI 未安装）
- Write scope: `evalkit/core/hashing.py`, `evalkit/core/decorators.py`, `evalkit/core/registry.py`, `evalkit/core/report.py`, `evalkit/core/resources.py`, `evalkit/core/ledger.py`, `evalkit/core/__init__.py`, `evalkit/__init__.py`, `evalkit/tests/contract/test_resource_components_contract.py`, shared docs/evidence
- Protected paths: `LICENSE`, `.gitignore`, `.github/workflows/**`
- Dependencies: none added

## Baseline / reproduction

Baseline: `master` at `db0bfa4`. ResourceRef existed only for Benchmark/Manifest declarations; evaluator/metric metadata could not lock resources; resolver had no cache.

## Verification

| Check | Command | Result | Evidence |
| --- | --- | --- | --- |
| Resource component tests | `.venv/bin/python -m pytest -q evalkit/tests/contract/test_resource_components_contract.py` | passed | EVIDENCE-055 |
| Docs/build/scan/full suite | shared TASK-021 evidence refs | passed | EVIDENCE-059/060/061/062 |
