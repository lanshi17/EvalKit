# TASK-022 — Public component discovery and bulk registration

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
Evidence refs: EVIDENCE-055, EVIDENCE-059, EVIDENCE-060, EVIDENCE-061, EVIDENCE-062
Supersedes: none
Superseded by: none

## Objective

Provide public `collect_components` and `register_components` APIs so plugins
and scripts can discover and bulk register decorated components without manual
`_COMPONENTS` lists and private metadata access.

## Acceptance conditions

- AC-1: `collect_components` accepts module/package, import path, decorated callable, or iterable; returns `ComponentRecord`s for decorated callables; ignores unrelated objects; fails closed on conflicting duplicate ids.
- AC-2: `register_components(registry, *sources)` registers into the provided or default registry and is exported from `evalkit.core`/`evalkit`.
- AC-3: Contract tests cover module collection, bulk registration, conflicting duplicates, and invalid source; full suite, docs, build/scan evidence recorded.

## Scope

- Target entities: `TASK-022`, `ADR-008`
- ChangeSet: n/a（EPE CLI 未安装）
- Write scope: `evalkit/core/discovery.py`, `evalkit/core/__init__.py`, `evalkit/__init__.py`, `evalkit/tests/contract/test_resource_components_contract.py`, shared docs/evidence
- Protected paths: `LICENSE`, `.gitignore`, `.github/workflows/**`
- Dependencies: none added

## Baseline / reproduction

Baseline: `master` at `db0bfa4`. Only registry entry-point discovery existed; plugin subclasses manually iterated private `__evalkit_*` attributes.

## Verification

| Check | Command | Result | Evidence |
| --- | --- | --- | --- |
| Discovery tests | `.venv/bin/python -m pytest -q evalkit/tests/contract/test_resource_components_contract.py` | passed | EVIDENCE-055 |
| Docs/build/scan/full suite | shared TASK-022 evidence refs | passed | EVIDENCE-059/060/061/062 |
