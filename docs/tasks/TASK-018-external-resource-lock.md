# TASK-018 — Locked external resource references in Benchmark and Manifest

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
Evidence refs: EVIDENCE-048, EVIDENCE-050, EVIDENCE-051, EVIDENCE-052, EVIDENCE-053
Supersedes: none
Superseded by: none

## Objective

Add declarative, hash-locked external resource references (`ResourceRef`) to
Benchmarks and manifests so gold manifests, HPO releases, and other external
assets are resolved fail-closed by core and recorded in `RunManifest` instead
of being duplicated per sample or placed in free-form `judge_config`.

## Acceptance conditions

- AC-1: `ResourceRef` validates `resource_id`, non-empty `version`, relative POSIX `path` without absolute/`.`/`..` segments, and `sha256` digest; exported from `evalkit.core` and `evalkit`.
- AC-2: `BenchmarkSpec.resources` and `RunManifest.resources` (default `[]`) accept locked resource declarations; duplicate `resource_id` conflicts fail closed.
- AC-3: `resolve_resource(ref, base_dir=None)` enforces path containment, requires a regular file, and verifies the SHA-256 digest; missing file raises `ArtifactNotFoundError`, mismatch raises `DigestMismatchError`, path escape/invalid ref raises `SchemaError`.
- AC-4: `run_benchmark`/`eval_run` resolve declared resources before inference relative to `resource_base_dir` (default cwd), record them in `RunManifest.resources`, and strict `verify_run` re-verifies them (missing may be skipped only with `allow_unresolved`; digest mismatch never exempt). CLI `run`/`verify` accept `--resource-base-dir`.
- AC-5: Contract tests cover valid/invalid refs, path traversal/symlink escape, digest mismatch, missing file, duplicate conflicts, benchmark/manifest persistence, verify behavior, and legacy manifests without resources; full suite and docs checks pass.

## Scope

- Target entities: `TASK-018`, `ADR-007`, `EVIDENCE-048`, `EVIDENCE-050`, `EVIDENCE-051`, `EVIDENCE-052`
- ChangeSet: n/a（EPE CLI 未安装）
- Write scope: `evalkit/core/resources.py`, `evalkit/core/contracts.py`, `evalkit/core/benchmark.py`, `evalkit/core/ledger.py`, `evalkit/cli/main.py`, `evalkit/core/__init__.py`, `evalkit/__init__.py`, `evalkit/tests/contract/test_resource_ref_contract.py`, `evalkit/tests/e2e/test_p0_features_cli_e2e.py`, `docs/tasks/TASK-018-external-resource-lock.md`, documentation updates shared with TASK-017/019
- Protected paths: `LICENSE`, `.gitignore`, `.github/workflows/**`
- Dependencies: none added

## Design notes (design → code)

See [ADR-007](../adr/ADR-007-runtime-config-resources-target-protocol.md). `ResourceRef` lives in `contracts.py`; resolution/validation lives in `resources.py`; resources are validated at `eval_run` start before dataset execution; manifest identity includes resources; strict verify re-resolves with `resource_base_dir`.

## Baseline / reproduction

Baseline: `master` at `1559d93`. No resource contract type exists; manifests only carry `judge_config`; downstream must copy asset hashes into samples or validate files manually.

## Verification

| Check | Command | Result | Evidence |
| --- | --- | --- | --- |
| Resource contract tests | `.venv/bin/python -m pytest -q evalkit/tests/contract/test_resource_ref_contract.py evalkit/tests/e2e/test_p0_features_cli_e2e.py` | passed (5 tests, exit 0) | EVIDENCE-048 |
| Full suite + docs/build/scan | see TASK-018 evidence refs | passed (109 tests; docs 74 files; build+twine PASSED; scan clean) | EVIDENCE-050/051/052/053 |
