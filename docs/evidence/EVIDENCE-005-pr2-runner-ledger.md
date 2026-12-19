# EVIDENCE-005 — PR-2 runner and ledger contract verification

Protocol: v2
Related: TASK-003
This record is agent-produced; validity remains `unknown` until independent verification/approval. `result` compares the observed exit code with the declared expectation.

## EVIDENCE-005 — PR-2 contract suite

```yaml
schema_version: 1
id: EVIDENCE-005
run_id: RUN-005
task_id: TASK-003
changeset_id: null
target_entities: [SPEC-001, ARCH-001]
checker: pytest
checker_version: 9.0.2
command: [".venv/bin/python", "-m", "pytest", "-q", "evalkit/tests/contract/"]
cwd: .
started_at: 2026-12-19T12:07:37Z
finished_at: 2026-12-19T12:07:38Z
exit_code: 0
expected_exit_code: 0
termination_reason: null
result: passed
validity: unknown
input_manifest:
  entries:
    - path: evalkit/__init__.py
      sha256: 15db28a242f9f78f4713debb0f199882e449246f2e478d27433af3d2cad1590c
    - path: evalkit/core/__init__.py
      sha256: 8c9ed4baab9d9c3d8ea4a03c60ba9ff666bb5a12f08ec71d5c17b343eca7958b
    - path: evalkit/core/contracts.py
      sha256: b168b2e1741ee905f0807d2bb2e51785619427a8e77eb347a5e2e3757a354ce5
    - path: evalkit/core/decorators.py
      sha256: b7b072e1e92a40ba7a1846d8d7ea75eaf6524a7124b6a97119086dae8731e0dc
    - path: evalkit/core/errors.py
      sha256: 14d75a4b03ec869c402e14987a56523a55fabb9b28df34e13831346d3f48414e
    - path: evalkit/core/hashing.py
      sha256: 2a67c6cebebe4e1c43011ad2d44e32bca578e3a1111080c6f3ccd8ca759731c8
    - path: evalkit/core/ledger.py
      sha256: 46dc719172b7f4a4be46c5a2898c1961c3eea9d356eaae1e14856ba7502de8f0
    - path: evalkit/core/registry.py
      sha256: 0bfff0f3aaa08135313487b59c197241c6cf99b822ebf419918add04364eb300
    - path: evalkit/core/runner.py
      sha256: 0907d2979385b072a1bccd91243180d7d34e7136dd0c8461451c43a5b5a3b170
    - path: evalkit/pyproject.toml
      sha256: ef97a32c1f2772c32cbb41dad0f273393b18e7f228430dd073803bd5d2f8ab12
    - path: evalkit/tests/contract/test_architecture_gates.py
      sha256: c38d71295aa5bdff79536c5f7c97733e25248eaebf3020ddfcd04dd335d823f2
    - path: evalkit/tests/contract/test_pr2_runner_ledger.py
      sha256: 4d5bc8a81c0b3540672e874b44e84319b58a7eff088fd239bc1168cec102bd2f
  digest: 44a560747a104db04a73798fc3eebcf1ec494efd2a67f01130ea985e1a861b42
artifacts: []
environment:
  os: linux
  arch: x86_64
  python: 3.14.4
  pydantic: 2.14.4
  pytest: 9.0.2
  git: 2.53.0
  client: dsh 0.3.0-rc.4
  note: local .venv editable install; 15 PR-1 gates + 9 PR-2 gates = 24 passed; exit 0; two fork DeprecationWarnings in the MultiprocessingRunner test only
provenance:
  commit: 9f64c3a2abc95bd17245db73057bb3ec637c311d
  worktree_digest: 14cfe65175617a340fa588728ffaa9982b4798ad502af9e92c337ae7986c0061
  host: linux/x86_64
  client: dsh 0.3.0-rc.4
```

## EVIDENCE-006 — Docs links, paths, and ID check

```yaml
schema_version: 1
id: EVIDENCE-006
run_id: RUN-006
task_id: TASK-003
changeset_id: null
target_entities: [SPEC-001, ARCH-001]
checker: check-docs-links.py
checker_version: unknown
command: ["python3", "/home/yangzs/.agents/skills/btae-coding-agent/scripts/check-docs-links.py", "--root", ".", "--check-ids", "AGENTS.md", "SPEC.md", "docs"]
cwd: .
started_at: 2026-12-19T12:09:00Z
finished_at: 2026-12-19T12:09:01Z
exit_code: 0
expected_exit_code: 0
termination_reason: null
result: passed
validity: unknown
input_manifest:
  entries:
    - path: AGENTS.md
      sha256: 52aa2c29eddef5cb23645b4822fef2c8ba01a596774d327f7fe69d2a14fac418
    - path: SPEC.md
      sha256: 8503c6ff5751e54656a802b787dc82d66fa0759741c24ac66a654f4182ba23ae
    - path: docs/adr/ADR-001-core-contracts.md
      sha256: db790d2262f15a7bdcdd09bc12af3599535df3964ce08108063030c150974aaf
    - path: docs/architecture/ARCH-001-evalkit-v1.md
      sha256: 60c4e037e93f53c938c16ebe6eb430076e99d5080e6d578d0ae6bf4273c71294
    - path: docs/evidence/EVIDENCE-001-bootstrap.md
      sha256: f0553889ad29e3f92289524e056b7325428a30e5d1c8c4225a20d8accd621494
    - path: docs/evidence/EVIDENCE-003-pr1-core.md
      sha256: 926c998395825922933bb69414de3d1ab9dfd7a603e27791acf382e4ad3469c6
    - path: docs/tasks/TASK-001-bootstrap.md
      sha256: aae3529dd67fd3c83ff21a230af15ca3a4b322a8dc5c0c62d1c2f09f33a4a28d
    - path: docs/tasks/TASK-002-pr1-core.md
      sha256: 0d4a3ffebd8a9f17c8aa146e6d9c47731ed15a2700f371723bf36a3b95bebee9
  digest: 109e6d5749a69b560d4c69bab1aa4652297ea86c111a472c832bdc9d61df8825
artifacts: []
environment:
  os: linux
  arch: x86_64
  python: 3.14.4
  git: 2.53.0
  client: dsh 0.3.0-rc.4
  note: docs-only check; TASK-003 and this evidence record excluded from manifest per protocol
provenance:
  commit: 9f64c3a2abc95bd17245db73057bb3ec637c311d
  worktree_digest: 14cfe65175617a340fa588728ffaa9982b4798ad502af9e92c337ae7986c0061
  host: linux/x86_64
  client: dsh 0.3.0-rc.4
```

## Interpretation

- `EVIDENCE-005` records all contract gates: PR-1 architecture/schema/purity tests plus PR-2 runner/ledger acceptance tests (shared dataset/test refs, idempotent resume, zero-inference re-eval, dirty-sample isolation, multi-seed comparison, strict-lock digest tamper rejection, external JSONL traces, multiprocessing timeout).
- `EVIDENCE-006` validates every Markdown link, backticked repository path, and BTAE ID reference in the authority document set.
- Manifest entries cover independent code/test inputs and authority docs; the task record and this evidence record are excluded from their own manifests per protocol.
