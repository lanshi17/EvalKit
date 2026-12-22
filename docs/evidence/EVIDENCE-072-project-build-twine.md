# EVIDENCE-072 — 1.2.2 package build and twine check

Protocol: v2
Related: TASK-028
This record is agent-produced; validity remains `unknown` until independent verification/approval.

## EVIDENCE-072 — 1.2.2 package build and twine check

```yaml
schema_version: 1
id: EVIDENCE-072
run_id: RUN-072
task_id: TASK-028
changeset_id: null
target_entities: [TASK-028]
checker: python-build+twine
checker_version: build 1.6.1 + twine 7.0.0
command: ["bash", "-c", ".venv/bin/python -m build --outdir evalkit/dist evalkit && .venv/bin/python -m twine check evalkit/dist/evalkit_core-1.2.2-py3-none-any.whl evalkit/dist/evalkit_core-1.2.2.tar.gz"]
cwd: .
started_at: 2026-12-22T14:15:24Z
finished_at: 2026-12-22T14:15:31Z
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
      sha256: c11592035605c7b75a568a11acd66d5eceaad68e99835647ab7d0e1d62b17607
    - path: evalkit/cli/init_templates.py
      sha256: 4b42d45e91d7d423471b761ed8d469bb364de52e1cd8d2a62a8b5ea379689fae
    - path: evalkit/cli/main.py
      sha256: a34e0f853f0f8220caf2ae09524053b3d8863a4a0d048d93c6e199211eb338c5
    - path: evalkit/core/__init__.py
      sha256: bdaafbb105466acfc11cc4d98adcc42924626f49f09b0211181c572f4e1394ba
    - path: evalkit/core/project.py
      sha256: c322325ea09ffc8a17e907773862ccaa7f7850a8ae23364d21031c86c08603bb
    - path: evalkit/pyproject.toml
      sha256: b2e392039e11c21798f59f29aeb5504889a86cc5af48e995a710e03c58a2bf79
  digest: f134628e9e97b62192e45703f9c6ea5c26eb33da9b5a1a78ddefd8c7edd97e3d
summary: "Built evalkit_core-1.2.2.tar.gz and evalkit_core-1.2.2-py3-none-any.whl in evalkit/dist; twine check PASSED for both distributions (exit 0)."
```
