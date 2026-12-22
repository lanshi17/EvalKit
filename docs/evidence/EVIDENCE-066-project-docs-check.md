# EVIDENCE-066 — 1.2.1 docs links, paths, and IDs check

Protocol: v2
Related: TASK-027
This record is agent-produced; validity remains `unknown` until independent verification/approval.

## EVIDENCE-066 — Docs checker

```yaml
schema_version: 1
id: EVIDENCE-066
run_id: RUN-066
task_id: TASK-027
changeset_id: null
target_entities: [TASK-027, SPEC-001]
checker: check-docs-links.py
checker_version: repo-native
command: ["python3", "scripts/check-docs-links.py", "--root", ".", "--check-ids", "AGENTS.md", "SPEC.md", "README.md", "docs"]
cwd: .
started_at: 2026-12-22T12:29:54Z
finished_at: 2026-12-22T12:29:54Z
exit_code: 0
expected_exit_code: 0
termination_reason: null
result: passed
validity: unknown
input_manifest:
  entries:
    - path: AGENTS.md
      sha256: ef205f6bc600d6e5e0a7727cff1164ee640d988de038ecd498532dc8d2780671
    - path: SPEC.md
      sha256: 62d7146d87e68132c3e5e9cda745515161d09baa157a000125ecfaf25968a1cb
    - path: README.md
      sha256: dfd3e6e0e95afef402345fb5e66969a3f0dfc8ef5cb1ac7416aa7d21ad6f097d
    - path: CHANGELOG.md
      sha256: 1dbc026b1bf9c8560cc1db261e0d3b7c1dc904ceb36ff86371abf559b96c2799
    - path: docs/USAGE.md
      sha256: 83776ff40c591a5b361f3c2e12560a656a76913bfa9dab084d616e3458d51fbf
    - path: docs/tasks/TASK-027-project-init-config.md
      sha256: ff12f4800c3eda3002300c187aa8a257aabda53b8059d8e95a4bf9cecfe9d3d5
  digest: 7c7516920a90de7a3f51ddb3936b58bf0f95c0bb02c3b4f9510dfe7becf6eb5c
summary: "checked 91 file(s): links, backticked paths, and BTAE IDs clean (exit 0). The run included TASK-027; the EVIDENCE-064..068 records are self-excluded because agent-produced evidence cannot enter its own input manifest."
```
