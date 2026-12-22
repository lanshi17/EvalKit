# EVIDENCE-069 — 1.2.2 src-layout scaffold tests

Protocol: v2
Related: TASK-028
This record is agent-produced; validity remains `unknown` until independent verification/approval.

## EVIDENCE-069 — 1.2.2 src-layout scaffold tests

```yaml
schema_version: 1
id: EVIDENCE-069
run_id: RUN-069
task_id: TASK-028
changeset_id: null
target_entities: [TASK-028]
checker: pytest
checker_version: 9.0.2
command: [".venv/bin/python", "-m", "pytest", "-q", "evalkit/tests/contract/test_project_config_contract.py", "evalkit/tests/e2e/test_init_cli_e2e.py"]
cwd: .
started_at: 2026-12-22T14:15:11Z
finished_at: 2026-12-22T14:15:13Z
exit_code: 0
expected_exit_code: 0
termination_reason: null
result: passed
validity: unknown
input_manifest:
  entries:
    - path: evalkit/__init__.py
      sha256: c11592035605c7b75a568a11acd66d5eceaad68e99835647ab7d0e1d62b17607
    - path: evalkit/cli/init_templates.py
      sha256: 4b42d45e91d7d423471b761ed8d469bb364de52e1cd8d2a62a8b5ea379689fae
    - path: evalkit/cli/main.py
      sha256: a34e0f853f0f8220caf2ae09524053b3d8863a4a0d048d93c6e199211eb338c5
    - path: evalkit/core/project.py
      sha256: c322325ea09ffc8a17e907773862ccaa7f7850a8ae23364d21031c86c08603bb
    - path: evalkit/pyproject.toml
      sha256: b2e392039e11c21798f59f29aeb5504889a86cc5af48e995a710e03c58a2bf79
    - path: evalkit/tests/contract/test_project_config_contract.py
      sha256: 22a9fdbe8d2ef7774b0f064723b5f3c8c1ab12a347c81b8ea9488a2127a800d4
    - path: evalkit/tests/e2e/test_init_cli_e2e.py
      sha256: bcf4bee6413a56a68d0f99968f684d0b755f579d4c5d7c8675f3dfdf0a2e4734
  digest: b333eaadb54db2917e31a3ad74b4fdeb085389c3ab791c7161c00c067e8272d7
summary: "15 tests passed (exit 0): lean src-layout scaffold files and pyproject metadata, compatible datasets/reports/outputs/docs/scripts directories, generated project smoke tests, init overwrite protection, and project run CLI behavior."
```
