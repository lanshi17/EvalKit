# EVIDENCE-067 — 1.2.1 package build and twine check

Protocol: v2
Related: TASK-027
This record is agent-produced; validity remains `unknown` until independent verification/approval.

## EVIDENCE-067 — Package build and twine check

```yaml
schema_version: 1
id: EVIDENCE-067
run_id: RUN-067
task_id: TASK-027
changeset_id: null
target_entities: [TASK-027]
checker: python-build+twine
checker_version: build 1.6.1 + twine 7.0.0
command: ["bash", "-c", ".venv/bin/python -m build --outdir evalkit/dist evalkit && .venv/bin/python -m twine check evalkit/dist/evalkit_core-1.2.1-py3-none-any.whl evalkit/dist/evalkit_core-1.2.1.tar.gz"]
cwd: .
started_at: 2026-12-22T12:29:38Z
finished_at: 2026-12-22T12:29:47Z
exit_code: 0
expected_exit_code: 0
termination_reason: null
result: passed
validity: unknown
input_manifest:
  entries:
    - path: evalkit/README.md
      sha256: d7e9cb7b57f36abef2040b1a304471841ba6de7227c78cb19cde004e5c3334a7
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
  digest: 7cc0de1797c349c8ab48deaaa4da23aa9aaa9a6516925877f7dd24042d5fc36b
summary: "Built evalkit_core-1.2.1.tar.gz and evalkit_core-1.2.1-py3-none-any.whl in evalkit/dist; twine check PASSED for both distributions (exit 0)."
```
