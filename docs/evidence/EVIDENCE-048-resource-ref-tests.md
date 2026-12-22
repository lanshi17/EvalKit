# EVIDENCE-048 — 1.1.0 resource ref contract and CLI e2e tests

Protocol: v2
Related: TASK-018
This record is agent-produced; validity remains `unknown` until independent verification/approval.

## EVIDENCE-048 — 1.1.0 resource ref contract and CLI e2e tests

```yaml
schema_version: 1
id: EVIDENCE-048
run_id: RUN-048
task_id: TASK-018
changeset_id: null
target_entities: [TASK-018, ADR-007]
checker: pytest
checker_version: 9.0.2
command: [".venv/bin/python", "-m", "pytest", "-q", "evalkit/tests/contract/test_resource_ref_contract.py", "evalkit/tests/e2e/test_p0_features_cli_e2e.py"]
cwd: .
started_at: 2026-12-22T08:26:20Z
finished_at: 2026-12-22T08:26:21Z
exit_code: 0
expected_exit_code: 0
termination_reason: null
result: passed
validity: unknown
input_manifest:
  entries:
    - path: AGENTS.md
      sha256: 4c91cdfa1a6bd84ecab7f1b41feb5dd4a47f2d4c3a9147e1128072d1fc4584c3
    - path: CHANGELOG.md
      sha256: eb78d150d0a3f3e4feb267e32c5ab8f0c973281e484fd039cb7eae4e69b7cebf
    - path: README.md
      sha256: 92321760567983b173a7c07115e0e4fca31a93f6a1ff2fcfa0fb412c76baedd3
    - path: SPEC.md
      sha256: 22bf7f4b5ca24d1aab1cdebf2d66b60baf8555423481e5de5a2677a8c72cbb9e
    - path: docs/USAGE.md
      sha256: ae988d9b927f1e712f2d3c59dbe99fea1baf467ea23ce09a162fc1f179b7e3d4
    - path: docs/adr/ADR-007-runtime-config-resources-target-protocol.md
      sha256: 4b13912f2eae530367f31d2a96c3a7eb31407537009a29d490b3d0ba7c1498e9
    - path: docs/architecture/ARCH-001-evalkit-v1.md
      sha256: 7d7b5ef86a9c2c57bb19c7b80d50eb72de6e4648b6cb97599b644b833c8c8d8c
    - path: evalkit/README.md
      sha256: 2c6c1b2d4b5f4a5b86fff3f443a07df8b773bada61df8533a9d9d07cac1fe2ad
    - path: evalkit/__init__.py
      sha256: 0034e359ad25951cd09a4f419ef98eed0abda655552b5fb935c010af61b551f2
    - path: evalkit/cli/main.py
      sha256: 130b65a1b84bfbc24013ef7a2ea0674f126d9c60ef19eb4de5f8f39b6a10da7d
    - path: evalkit/core/__init__.py
      sha256: ad6ba1a46425b3a1895fed6d36d8964050d10bead105c4484976753578a76e1c
    - path: evalkit/core/benchmark.py
      sha256: 00b9edbc1447322ce4650b8036d3f9c83c35c91741431fbaef2ca66d21e63cd3
    - path: evalkit/core/contracts.py
      sha256: b97d2fea899a9b3371046662706b154770133878da40f52dcb82435795f0a22f
    - path: evalkit/core/factories.py
      sha256: 5fa8f46e3716bb853701edd774ea5c247ed0c1dfc08a48d475e2f206ac883d8a
    - path: evalkit/core/ledger.py
      sha256: 2af9b1973ea27ed1da38c785c276aeabc2f01b780e9fbe2ce578ddb8fba6e26b
    - path: evalkit/core/resources.py
      sha256: 4d4d860c8380e4dcd5d1d6222dca3319b97ad1257080d17619d46169d2bff46f
    - path: evalkit/core/runner.py
      sha256: c7c1bd1ed1c8cc456d7d857a4ca772de670d37cd63c9c4f95189d7957cf2e436
    - path: evalkit/core/seeds.py
      sha256: a142d44f1467d6c63d861087b1bf08e8c380ea80e43b448cfa20faa9f5894792
    - path: evalkit/core/targets.py
      sha256: 4ccf8bdc65a01f4623ad80ec3427fade1816b09ef97f7f2cd343b9e3b957f001
    - path: evalkit/pyproject.toml
      sha256: 13aba8f0a320937e9f974e526bee71f78128175d6febf49402873e83ec4bbbb4
    - path: evalkit/tests/contract/test_resource_ref_contract.py
      sha256: f90f1ad272822702a1fe181d52dea1d0aaff0f4f85bcbc10a2c29af6ca59322a
    - path: evalkit/tests/contract/test_runtime_config_contract.py
      sha256: 5cf9b1fbe8133a529e0bb8308cbc37506e8e3ad944ef9bc368c80611fb3a5932
    - path: evalkit/tests/contract/test_target_protocol_contract.py
      sha256: a8d2b7a818653745631513eef95074e4785fb0e3022c95e37f76a6efbe867322
    - path: evalkit/tests/e2e/test_p0_features_cli_e2e.py
      sha256: 2bc7d6a73aa423a80aebff4bd7f4135db0c91197eddbe408b39350a6526e827a
  digest: e8f1533f37ed9e9dd29abbc7c9aa3cc254417006b45c4ce2c3a2be1ebda7195d
summary: "5 tests passed (4 resource ref contract tests + 1 CLI e2e); exit 0. Covers ResourceRef schema/exports, resolve_resource containment/digest/missing behavior, duplicate resource_id conflicts, manifest resource persistence, strict verify mismatch/missing behavior, and CLI --resource-base-dir."
```
