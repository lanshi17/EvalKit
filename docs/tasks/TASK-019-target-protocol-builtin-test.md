# TASK-019 — Standard Target protocol and built-in generic prediction test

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
Evidence refs: EVIDENCE-049, EVIDENCE-050, EVIDENCE-051, EVIDENCE-052, EVIDENCE-053
Supersedes: none
Superseded by: none

## Objective

Define a standard `Target` protocol and built-in generic test component/helper
that calls the target per sample with a unified sample view, seed forwarding,
mapping validation, and trace/usage/fingerprint conventions so plugins can
delete copy-pasted prediction-test boilerplate.

## Acceptance conditions

- AC-1: Public `SampleView` exposes attribute and mapping access for `sample_id`, `input`, `reference`, `metadata`; runner uses it and existing behavior is unchanged.
- AC-2: Runtime-checkable `Target` protocol defines `predict(sample: SampleView) -> Mapping[str, Any]`; `predict_with_target(target, sample, *, seed=None, sample_seed=None)` prefers `target.predict`, falls back to callable targets, forwards seed/sample_seed only when accepted, rejects non-mapping/async predictions with `SchemaError`, and preserves reserved `usage`/`trace` keys.
- AC-3: Built-in `target_predict(sample, target)` test callable reads seed context (`current_seed_context()`) and delegates to `predict_with_target`; `builtin_target_test_ref()` returns the locked ref (`target_predict@1.0.0` source digest); `register_builtin_target_test(registry)` registers it; CLI registries include it so locked Benchmarks can reference it without plugin boilerplate.
- AC-4: Seed helpers live in `evalkit/core/seeds.py` with unchanged re-exports from `evalkit.core.runner`/`evalkit.core`/`evalkit`; `target_consumes_seed` also checks `predict`; seed forwarding through the built-in test works and reports `seed_consumed` correctly.
- AC-5: Contract/e2e tests cover protocol success, callable fallback, sample access, seed forwarding, usage/trace reservation, fingerprint conventions, invalid target/prediction errors, built-in ref/CLI registration; full suite and docs checks pass.

## Scope

- Target entities: `TASK-019`, `ADR-007`, `EVIDENCE-049`, `EVIDENCE-050`, `EVIDENCE-051`, `EVIDENCE-052`
- ChangeSet: n/a（EPE CLI 未安装）
- Write scope: `evalkit/core/seeds.py`, `evalkit/core/targets.py`, `evalkit/core/contracts.py`, `evalkit/core/runner.py`, `evalkit/core/ledger.py`, `evalkit/core/__init__.py`, `evalkit/__init__.py`, `evalkit/cli/main.py`, `evalkit/tests/contract/test_target_protocol_contract.py`, `evalkit/tests/e2e/test_p0_features_cli_e2e.py`, `docs/tasks/TASK-019-target-protocol-builtin-test.md`, documentation updates shared with TASK-017/018
- Protected paths: `LICENSE`, `.gitignore`, `.github/workflows/**`
- Dependencies: none added

## Design notes (design → code)

See [ADR-007](../adr/ADR-007-runtime-config-resources-target-protocol.md). SampleView moves to `contracts.py`; seed helpers move to `seeds.py` with runner re-exports; protocol/helpers/builtin test in `targets.py`; builtin test callable carries eval metadata attributes without touching default registry; CLI `_build_registry` registers it.

## Baseline / reproduction

Baseline: `master` at `1559d93`. `_SampleView` and seed helpers are private to `runner.py`; no Target protocol or generic prediction test exists; plugins implement their own sample/target dispatch.

## Verification

| Check | Command | Result | Evidence |
| --- | --- | --- | --- |
| Target protocol tests | `.venv/bin/python -m pytest -q evalkit/tests/contract/test_target_protocol_contract.py evalkit/tests/e2e/test_p0_features_cli_e2e.py` | passed (5 tests, exit 0) | EVIDENCE-049 |
| Full suite + docs/build/scan | see TASK-019 evidence refs | passed (109 tests; docs 74 files; build+twine PASSED; scan clean) | EVIDENCE-050/051/052/053 |
