# EVIDENCE-030 — Target component contract and CLI e2e verification

Protocol: v2
Related: TASK-012
This record is agent-produced; validity remains `unknown` until independent verification/approval. `result` compares the observed exit code with the declared expectation.

## EVIDENCE-030 — Full contract and e2e suite

```yaml
schema_version: 1
id: EVIDENCE-030
run_id: RUN-030
task_id: TASK-012
changeset_id: null
target_entities: [SPEC-001, ARCH-001, ADR-005]
checker: pytest
checker_version: 9.0.2
command: [".venv/bin/python", "-m", "pytest", "-q", "evalkit/tests/"]
cwd: .
started_at: 2026-12-21T13:54:50Z
finished_at: 2026-12-21T13:54:56Z
exit_code: 0
expected_exit_code: 0
termination_reason: null
result: passed
validity: unknown
input_manifest:
    - path: AGENTS.md
      sha256: 29eba474aadb5b76f5d1e2c3a53b54799489c21f1f9f120631e473c3021a0559
    - path: README.md
      sha256: 667f4dd8d6e666470b6d81ea5af9437bc86669fd945d2f0f1299323970068e9f
    - path: SPEC.md
      sha256: 844ddcfcae17f196d4d1f1a7b5ac71108d7f8d67e5d864f4c2f7f9176841eb25
    - path: docs/USAGE.md
      sha256: 0a9a03972c4fd4c89bca5f910a2e55c1ae0a9a55c4fd8455988c971f38bdbdc4
    - path: docs/architecture/ARCH-001-evalkit-v1.md
      sha256: 9d9b94a9c1c4c30f4f7a748bbefbcd4b89cd16152a412015f5b8c6022cd349c9
    - path: docs/adr/ADR-005-target-component-plugins.md
      sha256: 5ac9c2479a2fb39acd4119868adec74dee7810a396df2f83064188612d9a4429
    - path: evalkit/__init__.py
      sha256: b0c12bce3f05a6a1db2bb6e3049a88bff5ce020d8cbddd37d2099a4873feaf71
    - path: evalkit/cli/main.py
      sha256: 305763bbcdac02645aedc007aff2d6c2cf02ee26711e07ca646581b967123a1b
    - path: evalkit/core/__init__.py
      sha256: 5e94525e82ced6a5317b708bbd0f5ee60f304adcf352748f3abf0018e2a4e4f6
    - path: evalkit/core/benchmark.py
      sha256: 4d1c079c675f78ee8100bdac0b5e3fb1ac8af6a2958d18f6df5cb7125c3a20b3
    - path: evalkit/core/contracts.py
      sha256: 0849a79dbed810ac452b1af356c5e7cc7cfdeba6fcd7dcbabcad6e8db4c6fa2d
    - path: evalkit/core/decorators.py
      sha256: 61bc9b32a3a63e30bb6f30e02ad3be8d0e93936487a06b2a16a678d11b4bb43e
    - path: evalkit/core/ledger.py
      sha256: 8f209ec37797eba1296410e6e553ab9cd9c9436cca18a617ede02cb5293dfb7f
    - path: evalkit/core/registry.py
      sha256: ffc04b5b9b02ea6b72ff8c3dd6754590ae19a031f3ba612f261d0fd78300fe1a
    - path: evalkit/core/runner.py
      sha256: ab78ef6e01ca08b4b4ea7f8b97cdadc54597295f033b45d8c95cf5ec20f73ae3
    - path: evalkit/pyproject.toml
      sha256: 5c5c9a19a9b79ee6516447ea5d28b8de6ccdad9e891238d58ed4248974ec4dc2
    - path: evalkit/tests/contract/test_target_component_contract.py
      sha256: 0c934f7ca7a4f2d65422c42ab5528402704b486c05c1eaad1e2c10b7353eb5a0
    - path: evalkit/tests/e2e/test_target_plugin_cli_e2e.py
      sha256: 4d4490a8a8e4c074bb0c03a9cee3ce0724a4ff00c025676ea7728686d498a025
summary: "77 tests passed across contract and e2e suites; covers locked target decorator/benchmark/fingerprint, entry-point plugin CLI run/verify without --script, --timeout-s timeout isolation, verify --strict-lock acceptance, legacy script compatibility, and full regression suite; exit code 0."
```

## Notes

- New contract test verifies `@target` registration, `resolve_target` config forwarding, locked `BenchmarkSpec.target`, manifest target provenance/fingerprint, strict `verify_run` resolution, target conflict rejection, tampered target digest fail-closed, and unresolvable target failure.
- New CLI e2e tests install a temporary `evalkit.components` entry-point distribution via `PYTHONPATH` and prove `evalkit run --benchmark ... --plugin ...` and `evalkit run --plugin ...` work without `--script`; `verify` re-resolves the plugin target (and fails when the plugin is absent); script `@target` with benchmark also works.
- Existing legacy `--script` target/build_target tests remain green; core AST purity gate remains green.
