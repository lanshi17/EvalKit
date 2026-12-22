# EVIDENCE-033 — EvalKit 1.0.6 tests and package metadata build check

Protocol: v2
Related: TASK-013
This record is agent-produced; validity remains `unknown` until independent verification/approval.

## EVIDENCE-033 — pytest and build metadata

```yaml
schema_version: 1
id: EVIDENCE-033
run_id: RUN-033
task_id: TASK-013
changeset_id: null
target_entities: [TASK-013]
checker: pytest+build
checker_version: 9.0.2
command: [".venv/bin/python", "-m", "pytest", "-q", "evalkit/tests/"]
cwd: .
started_at: 2026-12-22T03:14:32Z
finished_at: 2026-12-22T03:14:40Z
exit_code: 0
expected_exit_code: 0
termination_reason: null
result: passed
validity: unknown
input_manifest:
    - path: AGENTS.md
      sha256: 5609dcfba79d7da7cee69517fb3ec8d95ee784238ce03e485c624fd57ea3aab1
    - path: README.md
      sha256: bc0ff393bf3cc67e8934cdce1fb1e4b53957c6ea867ef3def890e0599cbdb366
    - path: evalkit/pyproject.toml
      sha256: 1c2b67aad5fc6997980be72fc0eac33d99a6e52e865ab8acfc59bc936123b6c9
    - path: evalkit/__init__.py
      sha256: d89935ff93156735c6327751066a3f45170b4b52be4dceb49706795596acf8ed
summary: "77 tests passed; local sdist/wheel built and twine check passed; wheel METADATA Version 1.0.6 includes Project-URL Documentation, https://docs.lanshi.dev/projects/evalkit/."
```
