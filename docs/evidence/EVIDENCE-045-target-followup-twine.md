# EVIDENCE-045 — 1.0.9 distribution metadata check

Protocol: v2
Related: TASK-016
This record is agent-produced; validity remains `unknown` until independent verification/approval.

## EVIDENCE-045 — twine check

```yaml
schema_version: 1
id: EVIDENCE-045
run_id: RUN-045
task_id: TASK-016
changeset_id: null
target_entities: [TASK-016]
checker: twine
checker_version: 7.0.0
command: [".venv/bin/python", "-m", "twine", "check", "evalkit/dist/evalkit_core-1.0.9-py3-none-any.whl", "evalkit/dist/evalkit_core-1.0.9.tar.gz"]
cwd: .
started_at: 2026-12-22T07:41:58Z
finished_at: 2026-12-22T07:41:58Z
exit_code: 0
expected_exit_code: 0
termination_reason: null
result: passed
validity: unknown
input_manifest:
  entries:
    - path: evalkit/README.md
      sha256: 0b7d9072b2e3fb288e3b3c76d39a7f1c10876ca7dae8143cabca082ff1b11754
    - path: evalkit/__init__.py
      sha256: ed6b825fdc301e8dde589cb8b901be3a7b5d2fd702889a43e4c13e7bf416fce3
    - path: evalkit/pyproject.toml
      sha256: a4d908587d2e4e669cd42b7a6b1f0b23decea47c16a0cfaf9b1dfe58453c1bec
  digest: 9d512eb846d52cd0b10ea0b5ec6985128827fd4671bf61643ca1b64783410bc4
summary: "twine check PASSED for evalkit_core-1.0.9-py3-none-any.whl and evalkit_core-1.0.9.tar.gz (exit 0); package README renders with Documentation and Changelog links."
```
