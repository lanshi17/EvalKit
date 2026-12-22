# EVIDENCE-064 — 1.2.1 project config contract and init e2e tests

Protocol: v2
Related: TASK-027
This record is agent-produced; validity remains `unknown` until independent verification/approval.

## EVIDENCE-064 — Project loader and init CLI tests

```yaml
schema_version: 1
id: EVIDENCE-064
run_id: RUN-064
task_id: TASK-027
changeset_id: null
target_entities: [TASK-027]
checker: pytest
checker_version: 9.0.2
command: [".venv/bin/python", "-m", "pytest", "-q", "evalkit/tests/contract/test_project_config_contract.py", "evalkit/tests/e2e/test_init_cli_e2e.py"]
cwd: .
started_at: 2026-12-22T12:29:15Z
finished_at: 2026-12-22T12:29:17Z
exit_code: 0
expected_exit_code: 0
termination_reason: null
result: passed
validity: unknown
input_manifest:
  entries:
    - path: evalkit/__init__.py
      sha256: 9cb4ef9c3253f5c9c0147bc13f5dbcbcc210a3dc223bf6ad7cd187cc4652f1a3
    - path: evalkit/cli/init_templates.py
      sha256: a45eeaaa7efa0e7e2d7172cf3683e671bf420ad0d565a884b1e204dd80f386f6
    - path: evalkit/cli/main.py
      sha256: a34e0f853f0f8220caf2ae09524053b3d8863a4a0d048d93c6e199211eb338c5
    - path: evalkit/core/__init__.py
      sha256: bdaafbb105466acfc11cc4d98adcc42924626f49f09b0211181c572f4e1394ba
    - path: evalkit/core/project.py
      sha256: c322325ea09ffc8a17e907773862ccaa7f7850a8ae23364d21031c86c08603bb
    - path: evalkit/pyproject.toml
      sha256: 7f4b3a0197749b8c877efb9d84f0d21d94aaf0f3e66dc931be22f15a57a8406c
    - path: evalkit/tests/contract/test_project_config_contract.py
      sha256: cce5f34256443c399bbcefc84a1cc358e212ca66bfc4966a24a2b97d424160c3
    - path: evalkit/tests/e2e/test_init_cli_e2e.py
      sha256: 6f7d8ae216a852c7f29b6366bc3753598fce2de5cd2a23e632f96250073ed61a
  digest: ad07cf1749270ec3a7d95e4462006b9ab5ef47b161ddcf3f74c50133cc0f6316
summary: "14 tests passed (exit 0): decoupled project sections, defaults, inline sections, and fail-closed validation; init scaffolding, overwrite protection (including non-file conflicts), project run, CLI runtime overrides, and --project/--benchmark exclusion."
```
