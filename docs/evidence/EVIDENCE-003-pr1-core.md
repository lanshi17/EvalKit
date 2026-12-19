# EVIDENCE-003 — PR-1 core contract gates

Protocol: v2
Related: TASK-002
This record is agent-produced; validity remains `unknown` until independent verification/approval. `result` compares the observed exit code with the declared expectation.

## EVIDENCE-003 — PR-1 contract test suite

```yaml
schema_version: 1
id: EVIDENCE-003
run_id: RUN-003
task_id: TASK-002
changeset_id: null
target_entities: [SPEC-001, ARCH-001]
checker: pytest
checker_version: 9.0.2
command: [".venv/bin/python", "-m", "pytest", "-q", "evalkit/tests/contract/test_architecture_gates.py"]
cwd: .
started_at: 2026-12-19T10:58:09Z
finished_at: 2026-12-19T10:58:09Z
exit_code: 0
expected_exit_code: 0
termination_reason: null
result: passed
validity: unknown
input_manifest:
  entries:
    - path: evalkit/__init__.py
      sha256: 5a812fc63e15e0ac3065df728816a81133e0fdf7f8f4fee8ce041a4518799bcd
    - path: evalkit/core/__init__.py
      sha256: 4ec00fd17f9f323824ed67452e2e70e3f9ee3b39b15d35b2af418aa549691f55
    - path: evalkit/core/contracts.py
      sha256: b168b2e1741ee905f0807d2bb2e51785619427a8e77eb347a5e2e3757a354ce5
    - path: evalkit/core/decorators.py
      sha256: b7b072e1e92a40ba7a1846d8d7ea75eaf6524a7124b6a97119086dae8731e0dc
    - path: evalkit/core/errors.py
      sha256: 14d75a4b03ec869c402e14987a56523a55fabb9b28df34e13831346d3f48414e
    - path: evalkit/core/hashing.py
      sha256: 2a67c6cebebe4e1c43011ad2d44e32bca578e3a1111080c6f3ccd8ca759731c8
    - path: evalkit/core/registry.py
      sha256: 0bfff0f3aaa08135313487b59c197241c6cf99b822ebf419918add04364eb300
    - path: evalkit/pyproject.toml
      sha256: ef97a32c1f2772c32cbb41dad0f273393b18e7f228430dd073803bd5d2f8ab12
    - path: evalkit/tests/contract/test_architecture_gates.py
      sha256: c38d71295aa5bdff79536c5f7c97733e25248eaebf3020ddfcd04dd335d823f2
  digest: 231caa207da12a577f106a7dbab80612d81fb9936d127b7a3524cb8fedba1519
artifacts: []
environment:
  os: linux
  arch: x86_64
  python: 3.14.4
  pydantic: 2.14.4
  pytest: 9.0.2
  git: 2.53.0
  client: dsh 0.3.0-rc.4
  note: local .venv created with --system-site-packages; editable install of evalkit[dev]; 15 passed
provenance:
  commit: 2003af7e1499e0d04b7a72aead8271e6a366e6e3
  worktree_digest: 1e92529bd5429f521849897730e9b54d8502fbc8c8646c91e173650396959a88
  host: linux/x86_64
  client: dsh 0.3.0-rc.4
```

## EVIDENCE-004 — Docs links, paths, and ID check

```yaml
schema_version: 1
id: EVIDENCE-004
run_id: RUN-004
task_id: TASK-002
changeset_id: null
target_entities: [SPEC-001, ARCH-001]
checker: check-docs-links.py
checker_version: unknown
command: ["python3", "/home/yangzs/.agents/skills/btae-coding-agent/scripts/check-docs-links.py", "--root", ".", "--check-ids", "AGENTS.md", "SPEC.md", "docs"]
cwd: .
started_at: 2026-12-19T10:59:23Z
finished_at: 2026-12-19T10:59:23Z
exit_code: 0
expected_exit_code: 0
termination_reason: null
result: passed
validity: unknown
input_manifest:
  entries:
    - path: AGENTS.md
      sha256: 294016c349f77b1b200a301681bc59ddea1e0d6a7b6f50d16a0f8d974670389f
    - path: SPEC.md
      sha256: 8503c6ff5751e54656a802b787dc82d66fa0759741c24ac66a654f4182ba23ae
    - path: docs/adr/ADR-001-core-contracts.md
      sha256: db790d2262f15a7bdcdd09bc12af3599535df3964ce08108063030c150974aaf
    - path: docs/architecture/ARCH-001-evalkit-v1.md
      sha256: 60c4e037e93f53c938c16ebe6eb430076e99d5080e6d578d0ae6bf4273c71294
  digest: 04c13c4e63bd459978606bb9d8c456ce3f30572d523b6421afedc826f4d1943b
artifacts: []
environment:
  os: linux
  arch: x86_64
  python: 3.14.4
  git: 2.53.0
  client: dsh 0.3.0-rc.4
  note: docs-only check; TASK-002 and this evidence record excluded from manifest per protocol
provenance:
  commit: 2003af7e1499e0d04b7a72aead8271e6a366e6e3
  worktree_digest: 1e92529bd5429f521849897730e9b54d8502fbc8c8646c91e173650396959a88
  host: linux/x86_64
  client: dsh 0.3.0-rc.4
```

## Interpretation

- `EVIDENCE-003` records the PR-1 contract gate suite: AST core-purity check with a negative control, Pydantic schema/frozen contracts, canonical hashing/digest tamper rejection, decorator callable preservation, registry conflict/lock/missing-ref behavior, and EntryPoints discovery.
- `EVIDENCE-004` validates every Markdown link, backticked repository path, and BTAE ID reference in the authority document set.
- Manifest entries cover the independent code inputs and authority docs; the task record and this evidence record are excluded from their own manifests per protocol.
