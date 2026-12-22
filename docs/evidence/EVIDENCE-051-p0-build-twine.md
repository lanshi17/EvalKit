# EVIDENCE-051 — 1.1.0 package build and twine check

Protocol: v2
Related: TASK-017
This record is agent-produced; validity remains `unknown` until independent verification/approval.

## EVIDENCE-051 — 1.1.0 package build and twine check

```yaml
schema_version: 1
id: EVIDENCE-051
run_id: RUN-051
task_id: TASK-017
changeset_id: null
target_entities: [TASK-017, TASK-018, TASK-019]
checker: python-build+twine
checker_version: twine 7.0.0
command: ["bash", "-c", ".venv/bin/python -m build --outdir evalkit/dist evalkit && .venv/bin/python -m twine check evalkit/dist/evalkit_core-1.1.0-py3-none-any.whl evalkit/dist/evalkit_core-1.1.0.tar.gz"]
cwd: .
started_at: 2026-12-22T08:26:35Z
finished_at: 2026-12-22T08:26:52Z
exit_code: 0
expected_exit_code: 0
termination_reason: null
result: passed
validity: unknown
input_manifest:
  entries:
    - path: evalkit/README.md
      sha256: 2c6c1b2d4b5f4a5b86fff3f443a07df8b773bada61df8533a9d9d07cac1fe2ad
    - path: evalkit/__init__.py
      sha256: 0034e359ad25951cd09a4f419ef98eed0abda655552b5fb935c010af61b551f2
    - path: evalkit/cli/main.py
      sha256: 130b65a1b84bfbc24013ef7a2ea0674f126d9c60ef19eb4de5f8f39b6a10da7d
    - path: evalkit/core/__init__.py
      sha256: ad6ba1a46425b3a1895fed6d36d8964050d10bead105c4484976753578a76e1c
    - path: evalkit/core/benchmark.py
      sha256: 00b9edbc1447322ce4650b8036d3f9c83c35c91741431fbaef2ca66d21e63cd3
    - path: evalkit/core/contracts.py
      sha256: b97d2fea899a9b3371046662706b154770133878da40f52dcb82435795f0a22f
    - path: evalkit/core/factories.py
      sha256: 5fa8f46e3716bb853701edd774ea5c247ed0c1dfc08a48d475e2f206ac883d8a
    - path: evalkit/core/ledger.py
      sha256: 2af9b1973ea27ed1da38c785c276aeabc2f01b780e9fbe2ce578ddb8fba6e26b
    - path: evalkit/core/resources.py
      sha256: 4d4d860c8380e4dcd5d1d6222dca3319b97ad1257080d17619d46169d2bff46f
    - path: evalkit/core/runner.py
      sha256: c7c1bd1ed1c8cc456d7d857a4ca772de670d37cd63c9c4f95189d7957cf2e436
    - path: evalkit/core/seeds.py
      sha256: a142d44f1467d6c63d861087b1bf08e8c380ea80e43b448cfa20faa9f5894792
    - path: evalkit/core/targets.py
      sha256: 4ccf8bdc65a01f4623ad80ec3427fade1816b09ef97f7f2cd343b9e3b957f001
    - path: evalkit/pyproject.toml
      sha256: 13aba8f0a320937e9f974e526bee71f78128175d6febf49402873e83ec4bbbb4
  digest: ffaca80f321aca937c8d956688a61ca9eb9d1584ef46fad9959b96d2062af3c3
summary: "Built evalkit_core-1.1.0.tar.gz and evalkit_core-1.1.0-py3-none-any.whl in evalkit/dist; twine check PASSED for both distributions (exit 0)."
```
