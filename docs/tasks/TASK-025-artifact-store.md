# TASK-025 — Optional content-addressed artifact store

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
Evidence refs: EVIDENCE-058, EVIDENCE-059, EVIDENCE-060, EVIDENCE-061, EVIDENCE-062
Supersedes: none
Superseded by: none

## Objective

Provide optional `evalkit.core.store.ContentAddressedStore` with digest-addressed
object layout, verification, export, snapshot, and pinned manifest checks for
reusable artifact infrastructure.

## Acceptance conditions

- AC-1: Store puts bytes/files by SHA-256 digest under `objects/sha256/<ab>/<cd>/<hex>`, verifies digest on duplicate/read/verify, and writes atomically with conflict-safe replacement.
- AC-2: `export`, `snapshot`, `pin`, and `verify_pinned` work; tampered objects or pinned manifests fail closed with `DigestMismatchError`; invalid digests/missing objects/invalid inputs fail closed.
- AC-3: Store is exported from `evalkit.core`/`evalkit`; contract tests cover roundtrip, file put, export, snapshot/pin verify, tamper detection, missing objects, and `clear`.
- AC-4: Full suite, docs, build/scan evidence recorded.

## Scope

- Target entities: `TASK-025`, `ADR-008`
- ChangeSet: n/a（EPE CLI 未安装）
- Write scope: `evalkit/core/store.py`, `evalkit/core/__init__.py`, `evalkit/__init__.py`, `evalkit/tests/contract/test_remote_target_and_store.py`, shared docs/evidence
- Protected paths: `LICENSE`, `.gitignore`, `.github/workflows/**`
- Dependencies: none added

## Baseline / reproduction

Baseline: `master` at `db0bfa4`. No generic content-addressed store existed; downstream `artifacts.py` hand-rolled staging digest/containment checks.

## Verification

| Check | Command | Result | Evidence |
| --- | --- | --- | --- |
| Store tests | `.venv/bin/python -m pytest -q evalkit/tests/contract/test_remote_target_and_store.py` | passed | EVIDENCE-058 |
| Docs/build/scan/full suite | shared TASK-025 evidence refs | passed | EVIDENCE-059/060/061/062 |
