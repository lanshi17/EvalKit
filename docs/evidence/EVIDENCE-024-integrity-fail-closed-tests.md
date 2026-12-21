# EVIDENCE-024 — V1.1.1 integrity fail-closed test verification

Protocol: v2
Related: TASK-010
This record is agent-produced; validity remains `unknown` until independent verification/approval. `result` compares the observed exit code with the declared expectation.

## EVIDENCE-024 — Full contract and e2e suite

```yaml
schema_version: 1
id: EVIDENCE-024
run_id: RUN-024
task_id: TASK-010
changeset_id: null
target_entities: [SPEC-001, ARCH-001, ADR-004]
checker: pytest
checker_version: 9.0.2
command: [".venv/bin/python", "-m", "pytest", "-q", "evalkit/tests/"]
cwd: .
started_at: 2026-12-21T07:37:00Z
finished_at: 2026-12-21T07:37:05Z
exit_code: 0
expected_exit_code: 0
termination_reason: null
result: passed
validity: unknown
input_manifest:
    - path: AGENTS.md
      sha256: 6fa7f9d4d96683e3e4c5f7753515771458b293c874b39165f55e91d6d0969688
    - path: README.md
      sha256: be9a78def62f15d2d55515e3a68bdbb08168c1c493e371b5fb21ae505cdbafca
    - path: SPEC.md
      sha256: 57300969b744f02048ed7a1c4bdfbb613f1a438787740c76baf979830f1cfdec
    - path: docs/USAGE.md
      sha256: 4cdd65bc4e0fa43f73ee7760c5570661095011a9a37e96e276361e668570aed8
    - path: docs/architecture/ARCH-001-evalkit-v1.md
      sha256: 3b6ab47cd8dbe6a6a13e61edac88877d14c99f170a391a45b796ccf0800b08dc
    - path: docs/adr/ADR-004-integrity-fail-closed-docs.md
      sha256: 94b35ff32fef954d14c0910a77fe310ff70e566dfc41d7939ee53655a955ddb0
    - path: evalkit/__init__.py
      sha256: b53993eeca75414524ed9ec2491d4acc23ebe2e3869386b2af8eb110f0f5b974
    - path: evalkit/cli/main.py
      sha256: 790d5c7c322f91f8a7efd3bf1aa10c3d75c42c88261077875d526d3d57671645
    - path: evalkit/core/__init__.py
      sha256: 10ef497a9a1fb789f962a56dfcbd32810aebbd603d02be61bfc5b0b0d6b4557b
    - path: evalkit/core/ledger.py
      sha256: e9c0ecd236dc0d79c4361776c99947291ab439197dcf75f934d8809728318039
    - path: evalkit/core/runner.py
      sha256: 175eb6b0f50d34abe1f052d72ca5322a78278ac0c46bbfe785e08d9097293d30
    - path: evalkit/plugins/ie/components.py
      sha256: f8c425c889ed53012162166eb2804342a21e8f1ffbb6cde6ab3b04e1ef4e0541
    - path: evalkit/plugins/rag_qa/components.py
      sha256: 1b59b3eb45265cdc2fa30aafd89ffe6c72d733a9503de888ea0e4ee65e264ed6
    - path: evalkit/pyproject.toml
      sha256: ec64593219e048483ddacb13379ebc1a1f3d34a2f78adecae1fbe82647154ef9
    - path: evalkit/tests/contract/test_v1_2_integrity_contract.py
      sha256: 9fed6f616a796263714229679657a491014be647cae8835d5dbf1cadbad7b197
    - path: evalkit/tests/contract/test_v1_2_seed_runner_contract.py
      sha256: ff966e022fb51c943406d3eafeafb4852675e09762247c18eee036c6c4695d38
    - path: evalkit/tests/e2e/test_v1_2_cli_e2e.py
      sha256: 82d7c11cefc6bfeac78c9caa5ca692f373dbcdff8a13030d0994f82a1515e192
summary: "70 tests passed across contract and e2e suites; exit code 0; includes missing/unreadable integrity exemption, malformed-integrity rejection, legacy Runner dispatch compatibility, and Local/Multiprocessing/plugin target seed propagation regressions; Python 3.14 fork DeprecationWarning remains non-blocking."
```

## Notes

- New contract test deletes `integrity.json`, tampers `report.json` metric value, and asserts `DigestMismatchError` both with and without `allow_unresolved=True`; verifies missing run still raises `ArtifactNotFoundError`.
- New CLI e2e test runs the reported delete-integrity + tamper-report sequence and asserts non-zero exit with structured `DigestMismatchError` for both normal `verify --script` and `verify --script --allow-unresolved`.
- Core purity AST gate remains green in the full suite.
