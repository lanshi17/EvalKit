# TASK-017 — Declarative dataset/target runtime configs in Benchmark and Manifest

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
Evidence refs: EVIDENCE-047, EVIDENCE-050, EVIDENCE-051, EVIDENCE-052, EVIDENCE-053
Supersedes: none
Superseded by: none

## Objective

Let `@dataset` factories receive a runtime dataset config and let declarative
Benchmarks declare `dataset_config`/`target_config`; record effective runtime
configs in `RunManifest` so injected samples and runtime knobs no longer rely
on module-level `ContextVar` or environment hacks.

## Acceptance conditions

- AC-1: `BenchmarkSpec` and `RunManifest` accept optional `dataset_config` and `target_config` mappings (defaults `None`, `schema_version` remains `1.0.0`); old manifests without these fields still load and verify.
- AC-2: `eval_run` and `run_benchmark` accept `dataset_config`/`target_config`; explicit call arguments (including CLI `--config`) override Benchmark declarations, and `None` falls back to declared values.
- AC-3: Dataset factories use the shared runtime-config protocol (`config`-named parameter or `**kwargs`; unsupported required parameters raise `SchemaError`); zero-arg datasets keep working and injected samples can be passed via `dataset_config` without `ContextVar`.
- AC-4: Effective `dataset_config`/`target_config` are persisted in `manifest.json`, included in manifest identity, and copied by `re_eval`.
- AC-5: Contract tests cover dataset/target config forwarding, precedence, manifest persistence, old-manifest compatibility, and fail-closed signature errors; full suite and docs checks pass.

## Scope

- Target entities: `TASK-017`, `ADR-007`, `EVIDENCE-047`, `EVIDENCE-050`, `EVIDENCE-051`, `EVIDENCE-052`
- ChangeSet: n/a（EPE CLI 未安装）
- Write scope: `evalkit/core/factories.py`, `evalkit/core/targets.py`, `evalkit/core/contracts.py`, `evalkit/core/benchmark.py`, `evalkit/core/ledger.py`, `evalkit/cli/main.py`, `evalkit/tests/contract/test_runtime_config_contract.py`, `evalkit/tests/e2e/test_p0_features_cli_e2e.py`, `evalkit/pyproject.toml`, `evalkit/README.md`, `README.md`, `CHANGELOG.md`, `SPEC.md`, `AGENTS.md`, `docs/USAGE.md`, `docs/architecture/ARCH-001-evalkit-v1.md`, `docs/adr/ADR-007-runtime-config-resources-target-protocol.md`, `docs/tasks/TASK-017-runtime-config-contract.md`, `docs/tasks/TASK-018-external-resource-lock.md`, `docs/tasks/TASK-019-target-protocol-builtin-test.md`, `docs/evidence/EVIDENCE-047-runtime-config-tests.md`, `docs/evidence/EVIDENCE-048-resource-ref-tests.md`, `docs/evidence/EVIDENCE-049-target-protocol-tests.md`, `docs/evidence/EVIDENCE-050-p0-docs-check.md`, `docs/evidence/EVIDENCE-051-p0-build-twine.md`, `docs/evidence/EVIDENCE-052-p0-scan.md`, `docs/evidence/EVIDENCE-053-p0-full-suite.md`
- Protected paths: `LICENSE`, `.gitignore`, `.github/workflows/**`
- Dependencies: none added

## Design notes (design → code)

See [ADR-007](../adr/ADR-007-runtime-config-resources-target-protocol.md). Shared factory protocol in `evalkit/core/factories.py`; `call_target_builder` delegates to it; dataset invocation uses `call_factory(..., label="Dataset")`; manifest fields optional; CLI passes `--config` as both dataset and target runtime config override.

## Baseline / reproduction

Baseline: `master` at `1559d93` (`evalkit-core` 1.0.9 staged). `eval_run` calls `dataset_record.target()` with no arguments; `BenchmarkSpec` lacks `dataset_config`/`target_config`; `RunManifest` has no runtime config fields.

## Verification

| Check | Command | Result | Evidence |
| --- | --- | --- | --- |
| Runtime config tests | `.venv/bin/python -m pytest -q evalkit/tests/contract/test_runtime_config_contract.py evalkit/tests/e2e/test_p0_features_cli_e2e.py` | passed (5 tests, exit 0) | EVIDENCE-047 |
| Full suite + docs/build/scan | see TASK-017 evidence refs | passed (109 tests; docs 74 files; build+twine PASSED; scan clean) | EVIDENCE-050/051/052/053 |
