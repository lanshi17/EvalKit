# EVIDENCE-036 — EvalKit 1.0.7 tests and package description build check

Protocol: v2
Related: TASK-014
This record is agent-produced; validity remains `unknown` until independent verification/approval.

## EVIDENCE-036 — pytest and wheel description metadata

```yaml
schema_version: 1
id: EVIDENCE-036
run_id: RUN-036
task_id: TASK-014
changeset_id: null
target_entities: [TASK-014]
checker: pytest+build
checker_version: 9.0.2
command: [".venv/bin/python", "-m", "pytest", "-q", "evalkit/tests/"]
cwd: .
started_at: 2026-12-22T03:43:58Z
finished_at: 2026-12-22T03:44:04Z
exit_code: 0
expected_exit_code: 0
termination_reason: null
result: passed
validity: unknown
input_manifest:
    - path: AGENTS.md
      sha256: 11bb9a89bf10123ebd1be0378e703894e312f0063d53678268e3078f98ffb6b9
    - path: README.md
      sha256: 8a39a9593d4d30c5a1205d291e69a74911af5badb75cc69e7c1704cfff645796
    - path: evalkit/README.md
      sha256: cfa2e75fb58fa879d6f0923c54bba375b8b4b5a6f6668434eb36400b4622e25b
    - path: evalkit/pyproject.toml
      sha256: e58c57102e09eaf4d2ba358e681db2dc60bfc0632259c2c524d151d9bb0dbdf2
    - path: evalkit/__init__.py
      sha256: cd29aad7440901be5e16711be61968a84e466d8a3bbe45de26cb62726f0e6cac
    - path: evalkit/tests/contract/test_release_metadata_contract.py
      sha256: 46f48ad5c0915e4950a01d00d68a5766e51a59d15cb255757392eb2ce3a591fd
summary: "78 tests passed; new metadata contract test RED then GREEN; local sdist/wheel built and twine check passed; wheel METADATA Version 1.0.7 description contains the docs URL and Project-URL Documentation is correct."
```
