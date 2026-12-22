# EVIDENCE-035 — Release v1.0.6 and PyPI Documentation URL verification

Protocol: v2
Related: TASK-013
This record is agent-produced; validity remains `unknown` until independent verification/approval.

## EVIDENCE-035 — PyPI release metadata check

```yaml
schema_version: 1
id: EVIDENCE-035
run_id: RUN-035
task_id: TASK-013
changeset_id: null
target_entities: [TASK-013]
checker: pypi-json
checker_version: pypi-api
command: ["curl", "https://pypi.org/pypi/evalkit-core/1.0.6/json"]
cwd: .
started_at: 2026-12-22T03:17:53Z
finished_at: 2026-12-22T03:17:54Z
exit_code: 0
expected_exit_code: 0
termination_reason: null
result: passed
validity: unknown
input_manifest:
    - path: evalkit/pyproject.toml
      sha256: 1c2b67aad5fc6997980be72fc0eac33d99a6e52e865ab8acfc59bc936123b6c9
    - path: evalkit/__init__.py
      sha256: d89935ff93156735c6327751066a3f45170b4b52be4dceb49706795596acf8ed
summary: "evalkit-core 1.0.6 published on PyPI; project_urls.Documentation == https://docs.lanshi.dev/projects/evalkit/ (curl exit 0, assertion passed)."
```
