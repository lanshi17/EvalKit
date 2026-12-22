# EVIDENCE-031 — Target component documentation and contract check

Protocol: v2
Related: TASK-012
This record is agent-produced; validity remains `unknown` until independent verification/approval.

## EVIDENCE-031 — Vendored docs checker

```yaml
schema_version: 1
id: EVIDENCE-031
run_id: RUN-031
task_id: TASK-012
changeset_id: null
target_entities: [SPEC-001, ARCH-001, ADR-005, TASK-012]
checker: check-docs-links
checker_version: repo-native
command: ["python3", "scripts/check-docs-links.py", "--root", ".", "--check-ids", "AGENTS.md", "SPEC.md", "README.md", "docs"]
cwd: .
started_at: 2026-12-21T13:57:24Z
finished_at: 2026-12-21T13:57:25Z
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
    - path: evalkit/tests/contract/test_target_component_contract.py
      sha256: 0c934f7ca7a4f2d65422c42ab5528402704b486c05c1eaad1e2c10b7353eb5a0
    - path: evalkit/tests/e2e/test_target_plugin_cli_e2e.py
      sha256: 4d4490a8a8e4c074bb0c03a9cee3ce0724a4ff00c025676ea7728686d498a025
summary: "checked 42 file(s): links, backticked paths, and BTAE IDs clean; covers SPEC/ARCH/ADR-005/USAGE/README/AGENTS and new task/evidence records; exit code 0."
```
