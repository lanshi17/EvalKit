# EVIDENCE-041 — Release v1.0.8 and PyPI metadata verification

Protocol: v2
Related: TASK-015
This record is agent-produced; validity remains `unknown` until independent verification/approval.

## EVIDENCE-041 — PyPI 1.0.8 metadata check

```yaml
schema_version: 1
id: EVIDENCE-041
run_id: RUN-041
task_id: TASK-015
changeset_id: null
target_entities: [TASK-015]
checker: pypi-json
checker_version: pypi-api
command: ["curl", "https://pypi.org/pypi/evalkit-core/1.0.8/json"]
cwd: .
started_at: 2026-12-22T03:59:03Z
finished_at: 2026-12-22T03:59:04Z
exit_code: 0
expected_exit_code: 0
termination_reason: null
result: passed
validity: unknown
input_manifest:
    - path: evalkit/pyproject.toml
      sha256: 76f0fe18fae47f1b081b59ad9fc544b16a98490a8f8093139889acbe50eaf01c
    - path: evalkit/__init__.py
      sha256: f25a0a3e3a2fda0493d0279fe0f0cf6625d732215716aa948368f6344275d071
    - path: evalkit/core/targets.py
      sha256: b70a3ac4206e99235db72a42bc416f1cdef925e667ac3fc9394cb6e8c36fceed
summary: "evalkit-core 1.0.8 published; PyPI info.version 1.0.8, project_urls.Documentation and description docs URL verified (curl exit 0, assertions passed)."
```
