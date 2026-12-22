# EVIDENCE-038 — Release v1.0.7 and PyPI description verification

Protocol: v2
Related: TASK-014
This record is agent-produced; validity remains `unknown` until independent verification/approval.

## EVIDENCE-038 — PyPI description metadata check

```yaml
schema_version: 1
id: EVIDENCE-038
run_id: RUN-038
task_id: TASK-014
changeset_id: null
target_entities: [TASK-014]
checker: pypi-json
checker_version: pypi-api
command: ["curl", "https://pypi.org/pypi/evalkit-core/1.0.7/json"]
cwd: .
started_at: 2026-12-22T03:44:51Z
finished_at: 2026-12-22T03:44:52Z
exit_code: 0
expected_exit_code: 0
termination_reason: null
result: passed
validity: unknown
input_manifest:
    - path: evalkit/README.md
      sha256: cfa2e75fb58fa879d6f0923c54bba375b8b4b5a6f6668434eb36400b4622e25b
    - path: evalkit/pyproject.toml
      sha256: e58c57102e09eaf4d2ba358e681db2dc60bfc0632259c2c524d151d9bb0dbdf2
    - path: evalkit/__init__.py
      sha256: cd29aad7440901be5e16711be61968a84e466d8a3bbe45de26cb62726f0e6cac
summary: "evalkit-core 1.0.7 published; PyPI info.description contains https://docs.lanshi.dev/projects/evalkit/ (length 2348) and project_urls.Documentation matches; curl exit 0 and assertions passed."
```
