# EVIDENCE-021 — V1.1 fail-closed hardening test verification

Protocol: v2
Related: TASK-009
This record is agent-produced; validity remains `unknown` until independent verification/approval. `result` compares the observed exit code with the declared expectation.

## EVIDENCE-021 — Full contract and e2e suite

```yaml
schema_version: 1
id: EVIDENCE-021
run_id: RUN-021
task_id: TASK-009
changeset_id: null
target_entities: [SPEC-001, ARCH-001, ADR-003]
checker: pytest
checker_version: 9.0.2
command: [".venv/bin/python", "-m", "pytest", "-q", "evalkit/tests/"]
cwd: .
started_at: 2026-12-21T03:53:25Z
finished_at: 2026-12-21T03:53:34Z
exit_code: 0
expected_exit_code: 0
termination_reason: null
result: passed
validity: unknown
input_manifest:
    - path: evalkit/__init__.py
      sha256: c70cbad257780eead5a32ef1382837398976262509b7baf137ba5b7e96a60f6f
    - path: evalkit/cli/main.py
      sha256: 9ab53a262586a272775b1f07fde7fb7813bea3278f3680fa4a7c6fd4570925ea
    - path: evalkit/core/__init__.py
      sha256: 8f894c286a5d53123e0b79e0bb364d024c68103ad206b6e0df1923620006d682
    - path: evalkit/core/contracts.py
      sha256: 0d518c5b4c1e1c469c61f75f7432ff61e1c21f2ca631e6f5170ef50420c95703
    - path: evalkit/core/decorators.py
      sha256: bbc90bfff69a41dbf2b4783a15e8bef1a024f24434bd37fd554bfc59225719ab
    - path: evalkit/core/hashing.py
      sha256: 9868735c3fb6e04bd1867cf1a0486449316d41f3d3be8b087d6b95df020b8773
    - path: evalkit/core/ledger.py
      sha256: c604474123b47662b52e937a90f1abfe554e49bbff825824866639c116a952a9
    - path: evalkit/core/registry.py
      sha256: 8760d8b17f8af8aae2245f04ee3ea0710f3ec8ac06edff7aeec582110d310292
    - path: evalkit/core/report.py
      sha256: b8a8bb885d597f59ed023fa564f8edb50e80dbeb4719008820489b282e97a1a8
    - path: evalkit/core/runner.py
      sha256: e29db1659a0b6ac4503cdd2dbfc0b239dc3af0e695543c8980f4815b5ea3af7c
    - path: evalkit/pyproject.toml
      sha256: 529ea6c8c75036a2ac740b4efa8fdcafa50757b2aa16f75f4fc766884cdd9206
    - path: evalkit/tests/contract/test_architecture_gates.py
      sha256: 4840beef19969ab401876b0ed3573d67278d88495115aa481041ce7dac2c0137
    - path: evalkit/tests/contract/test_v1_completion_contract.py
      sha256: ccc1064567b00b0b624edf87b1d2665daa20f1734f5a63175ecbfd062a56c94f
    - path: evalkit/tests/contract/test_v1_1_contract_hardening.py
      sha256: 2eef5469edd33be676180fb5e438788fda6de96959f74cd914aed9596c264550
    - path: evalkit/tests/e2e/test_pr3_plugins_e2e.py
      sha256: 541dbda6f56f7edeff2e9312b111bd8c268984fe3d5ca400c82ce23ee9c3bad8
    - path: evalkit/tests/e2e/test_pr5_cli_e2e.py
      sha256: 57a3c1852cbd9f1263a33732a25b56cf76e733d79e0676286790396aa31d4dde
    - path: evalkit/tests/e2e/test_v1_completion_e2e.py
      sha256: 8096fb19518852d8c111a8fc451bc4bc2ccc1adac5c28a8793f6591a10a8edf2
    - path: evalkit/tests/e2e/test_v1_1_cli_e2e.py
      sha256: 3db7d3ecb780c00f5ce5ef578cd3ee866f6b8d002e5c4ceed202f0fbffd770b7
summary: "61 passed across contract and e2e suites; exit code 0; Python 3.14 fork DeprecationWarning remains non-blocking."
```

## Notes

- New contract tests cover compare aggregation/custom aggregators, dataset content and sample fingerprint locking, strict verify resolution/opt-out, metadata persistence, config digests, value_range validation, target fingerprint protocol, and LocalRunner timeout documentation.
- New e2e tests cover CLI script sys.path/config injection, `--summary-only`, `--allow-unresolved`, metric error exit codes, and verify gates.
