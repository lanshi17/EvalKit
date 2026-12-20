# EVIDENCE-013 — PR-5 CLI end-to-end verification

Protocol: v2
Related: TASK-006
This record is agent-produced; validity remains `unknown` until independent verification/approval. `result` compares the observed exit code with the declared expectation.

## EVIDENCE-013 — Full contract and e2e suite

```yaml
schema_version: 1
id: EVIDENCE-013
run_id: RUN-013
task_id: TASK-006
changeset_id: null
target_entities: [SPEC-001, ARCH-001]
checker: pytest
checker_version: 9.0.2
command: [".venv/bin/python", "-m", "pytest", "-q", "evalkit/tests/"]
cwd: .
started_at: 2026-12-20T04:38:37Z
finished_at: 2026-12-20T04:38:39Z
exit_code: 0
expected_exit_code: 0
termination_reason: null
result: passed
validity: unknown
input_manifest:
  entries:
    - path: evalkit/__init__.py
      sha256: 15db28a242f9f78f4713debb0f199882e449246f2e478d27433af3d2cad1590c
    - path: evalkit/cli/__init__.py
      sha256: 816adf6a05eb204790fb19ed81c1ad899a6ef88c95a3dd4f9c62acc941affdeb
    - path: evalkit/cli/main.py
      sha256: bfff1ac8b97914a192dead6313b04a2c7fdeb0993f1b6707df1010aa5988e454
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
    - path: evalkit/plugins/__init__.py
      sha256: 78c4b080f1ae2f9dc8c6145b46688333aef1c86c280992272d29ac4e6cf7ad2f
    - path: evalkit/plugins/ie/__init__.py
      sha256: ef220f2265f247f1613292c5e3932e8460d412c3c967584a2255467ca537482d
    - path: evalkit/plugins/ie/components.py
      sha256: af34a5879e758dc2eb9906b8bca75741b7a07ac458378b1bc311e1b7ad2c0b3f
    - path: evalkit/plugins/ie/metrics.py
      sha256: 1a2011029a996e08a9d1cd6cc63375effa2c9999be762b4fe3dd993eb06df4e3
    - path: evalkit/plugins/ie/normalization.py
      sha256: a05b6b43278b1510ba887487b0eb58aeb297ff43781c514e9d3be5593ef9a7be
    - path: evalkit/plugins/ie/schema.py
      sha256: e121cca09e4b93695d1663c402d5dcaa8df955e74644c6526b69c41f071571e7
    - path: evalkit/plugins/rag_qa/__init__.py
      sha256: 25d3fba69607985391d0695d0d9d62237a62bf46eea1eba1c6e67be73f5c5fd4
    - path: evalkit/plugins/rag_qa/components.py
      sha256: 5cf31d4b49a6d8d10d8c16c326fbc4f279b35c4603dd24c93f4afc26ce562263
    - path: evalkit/plugins/rag_qa/judges.py
      sha256: c01264493df0a3bac023bea298de545b0c3539d9ced02febcaba698e01c5a683
    - path: evalkit/plugins/rag_qa/metrics.py
      sha256: 9c2d1c6f84290efb856896299cf2ec09d2eb0ed4e3cf6d67f2385fbbbace50b2
    - path: evalkit/plugins/rag_qa/schema.py
      sha256: a3947874b9de6033489121bf6665ddf8a7a4c2e8201f3af445cb010c547f2595
    - path: evalkit/pyproject.toml
      sha256: f5eae609c9d431fe12143ee50314135eec0e0c517247c94018e00cb203a421d5
    - path: evalkit/runtime_slurm/__init__.py
      sha256: 387438556044e5df832c1ef0ab2ce0a85de5d17e63a227c7a1b884e91556b161
    - path: evalkit/runtime_slurm/client.py
      sha256: 1d309942f3d86ef7056a6a56b3bbbdd04b4fec39ac2a43525dc156d4195168b7
    - path: evalkit/runtime_slurm/config.py
      sha256: 245bdecbd26b8c783fe6b07198c158c958f2c59b1873810a9cad92c81952d9d9
    - path: evalkit/runtime_slurm/runner.py
      sha256: 8b1f9b0437ee9c23a4a9e9450cc9b704ce00a3f16d6c1562d56087bc88c4ec5a
    - path: evalkit/runtime_slurm/script.py
      sha256: e94840c21740aa33f89f5862282ee95131e13e2355cb7b2a19d285211f626759
    - path: evalkit/tests/contract/test_architecture_gates.py
      sha256: c38d71295aa5bdff79536c5f7c97733e25248eaebf3020ddfcd04dd335d823f2
    - path: evalkit/tests/contract/test_pr2_runner_ledger.py
      sha256: 4d5bc8a81c0b3540672e874b44e84319b58a7eff088fd239bc1168cec102bd2f
    - path: evalkit/tests/contract/test_pr4_slurm_runner.py
      sha256: 678d9ca0574a524ef55a7a86b42c0d6b99bbfa0eb9d35b86941135ea39e9d05c
    - path: evalkit/tests/e2e/test_pr3_plugins_e2e.py
      sha256: 086d3d475e32afe50f3dec4bce0d72e95c0b73f7f8d830fa172cc13230641c74
    - path: evalkit/tests/e2e/test_pr5_cli_e2e.py
      sha256: 94bcc724c12cd6a28ee8ebbea679201871f5b87c5411cccb24cbd0f43b5853a8
  digest: ef974d8f1189842b127da98dace3cd448a910cb7ebfc358431724404e2be124a
artifacts: []
environment:
  os: linux
  arch: x86_64
  python: 3.14.4
  pydantic: 2.14.4
  pytest: 9.0.2
  git: 2.53.0
  client: dsh 0.3.0-rc.4
  note: editable install refreshed with evalkit.cli package and console script; 15 PR-1 gates + 9 PR-2 gates + 5 PR-3 e2e + 6 PR-4 + 6 PR-5 CLI e2e = 41 passed; exit 0; two inherited fork DeprecationWarnings in PR-2 test
provenance:
  commit: a4b0d0bfba690a77f42106a240c5d49212c346a8
  worktree_digest: a985bd82a6473bc5f5679972582424f42dc2e24144808e22a9531ca06a065f85
  host: linux/x86_64
  client: dsh 0.3.0-rc.4
```

## EVIDENCE-014 — Docs links, paths, and ID check

```yaml
schema_version: 1
id: EVIDENCE-014
run_id: RUN-014
task_id: TASK-006
changeset_id: null
target_entities: [SPEC-001, ARCH-001]
checker: check-docs-links.py
checker_version: unknown
command: ["python3", "/home/yangzs/.agents/skills/btae-coding-agent/scripts/check-docs-links.py", "--root", ".", "--check-ids", "AGENTS.md", "SPEC.md", "docs"]
cwd: .
started_at: 2026-12-20T04:40:56Z
finished_at: 2026-12-20T04:40:56Z
exit_code: 0
expected_exit_code: 0
termination_reason: null
result: passed
validity: unknown
input_manifest:
  entries:
    - path: AGENTS.md
      sha256: 32e392f2476bf5f118549165895ae01a3e9d4febf973957128f751760c47ecac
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
    - path: docs/evidence/EVIDENCE-005-pr2-runner-ledger.md
      sha256: 7936c6af6c7de6df6c7c52abac007c5da8583d14963908c03cddfea48a2b62dd
    - path: docs/evidence/EVIDENCE-007-pr3-plugins.md
      sha256: e8745c17a368daa00269c7c1d452e61748ec8ec71e1c754b31c6bf24dfd5835c
    - path: docs/evidence/EVIDENCE-010-pr4-slurm.md
      sha256: ae784586a9b17b65889538f15b51fbeb496ed3cfe614237bbfac0faf4103e081
    - path: docs/tasks/TASK-001-bootstrap.md
      sha256: aae3529dd67fd3c83ff21a230af15ca3a4b322a8dc5c0c62d1c2f09f33a4a28d
    - path: docs/tasks/TASK-002-pr1-core.md
      sha256: 0d4a3ffebd8a9f17c8aa146e6d9c47731ed15a2700f371723bf36a3b95bebee9
    - path: docs/tasks/TASK-003-pr2-runner-ledger.md
      sha256: 7eed728e2431690b26134301bc4d7af33f175023f281e66f7da0e23d5b14a55c
    - path: docs/tasks/TASK-004-pr3-plugins.md
      sha256: cc8a7d6a11b52090b46d2fa47c6046423692a1a9acd79b9b68022d3e4facf660
    - path: docs/tasks/TASK-005-pr4-slurm.md
      sha256: 9720ca850e9aef5ccd39696943cfb8c3d1aa36dcc1f6cdaf7ef1636ece8931ec
  digest: 9b60663f119a4ff6bb8147a944d64e08935e01547c00cec37c98f79dddb283e8
artifacts: []
environment:
  os: linux
  arch: x86_64
  python: 3.14.4
  git: 2.53.0
  client: dsh 0.3.0-rc.4
  note: docs-only check; TASK-006 and this evidence record excluded from manifest per protocol
provenance:
  commit: a4b0d0bfba690a77f42106a240c5d49212c346a8
  worktree_digest: a985bd82a6473bc5f5679972582424f42dc2e24144808e22a9531ca06a065f85
  host: linux/x86_64
  client: dsh 0.3.0-rc.4
```

## EVIDENCE-015 — Git whitespace check

```yaml
schema_version: 1
id: EVIDENCE-015
run_id: RUN-015
task_id: TASK-006
changeset_id: null
target_entities: [SPEC-001, ARCH-001]
checker: git-diff-check
checker_version: 2.53.0
command: ["git", "diff", "--check"]
cwd: .
started_at: 2026-12-20T04:41:16Z
finished_at: 2026-12-20T04:41:16Z
exit_code: 0
expected_exit_code: 0
termination_reason: null
result: passed
validity: unknown
input_manifest:
  entries:
    - path: AGENTS.md
      sha256: 32e392f2476bf5f118549165895ae01a3e9d4febf973957128f751760c47ecac
    - path: evalkit/pyproject.toml
      sha256: f5eae609c9d431fe12143ee50314135eec0e0c517247c94018e00cb203a421d5
  digest: 1f1c8e9d0bce01b05817c0a37bca4f821a9bb572cb970a901754e9e331f9e342
artifacts: []
environment:
  os: linux
  arch: x86_64
  python: 3.14.4
  git: 2.53.0
  client: dsh 0.3.0-rc.4
  note: whitespace check; new untracked files are covered by the repository's final staged review before commit
provenance:
  commit: a4b0d0bfba690a77f42106a240c5d49212c346a8
  worktree_digest: a985bd82a6473bc5f5679972582424f42dc2e24144808e22a9531ca06a065f85
  host: linux/x86_64
  client: dsh 0.3.0-rc.4
```

## Interpretation

- `EVIDENCE-013` records all 41 contract/e2e gates: 15 PR-1 gates, 9 PR-2 gates, 5 PR-3 e2e gates, 6 PR-4 Slurm runtime gates, and 6 PR-5 CLI e2e gates covering `run`, `re-eval`, `compare`, `verify`, Slurm dry-run, and CLI AST isolation.
- `EVIDENCE-014` validates every Markdown link, backticked repository path, and BTAE ID reference in the authority document set.
- `EVIDENCE-015` records the whitespace check required by the owner verification list.
- Manifest entries cover independent code/test inputs and authority docs; the task record and this evidence record are excluded from their own manifests per protocol.
