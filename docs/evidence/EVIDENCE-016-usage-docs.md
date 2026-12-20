# EVIDENCE-016 — README and usage guide verification

Protocol: v2
Related: TASK-007
This record is agent-produced; validity remains `unknown` until independent verification/approval. `result` compares the observed exit code with the declared expectation.

## EVIDENCE-016 — Docs links, paths, and ID check

```yaml
schema_version: 1
id: EVIDENCE-016
run_id: RUN-016
task_id: TASK-007
changeset_id: null
target_entities: [SPEC-001, ARCH-001]
checker: check-docs-links.py
checker_version: unknown
command: ["python3", "/home/yangzs/.agents/skills/btae-coding-agent/scripts/check-docs-links.py", "--root", ".", "--check-ids", "AGENTS.md", "SPEC.md", "README.md", "docs"]
cwd: .
started_at: 2026-12-20T06:13:11Z
finished_at: 2026-12-20T06:13:11Z
exit_code: 0
expected_exit_code: 0
termination_reason: null
result: passed
validity: unknown
input_manifest:
  entries:
    - path: AGENTS.md
      sha256: 0f81ec933aba463ef31dea2b8a3ad710312f05fcf9954de69b0368f33e99a1b0
    - path: README.md
      sha256: 89b6f72fd2e56a056532e1daf0a8ea4ccf61e53d71463dff8806c8693eaf3fcb
    - path: SPEC.md
      sha256: 8503c6ff5751e54656a802b787dc82d66fa0759741c24ac66a654f4182ba23ae
    - path: docs/USAGE.md
      sha256: 8d67687f55292d34a61c511851569fe9985da453c3773160adc1a4afdf32dbd3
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
    - path: docs/evidence/EVIDENCE-013-pr5-cli.md
      sha256: 49564f22223088d9df4a9262bdd6a188f60a78dd338191aab3bc74b11ef22d11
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
    - path: docs/tasks/TASK-006-pr5-cli.md
      sha256: fc4a5abf8082155d372e736fea9276f1cd755584b2ac9090222096b0babc138d
  digest: c8ed3f28f4268de8d5fdc67c8538ef52dee2e0bcb266729793df20adf179f420
artifacts: []
environment:
  os: linux
  arch: x86_64
  python: 3.14.4
  git: 2.53.0
  client: dsh 0.3.0-rc.4
  note: docs-only check; TASK-007 and this evidence record excluded from manifest per protocol
provenance:
  commit: 97599203b2f9bbc4047c22fdec549c6314af3b2b
  worktree_digest: 6760bde755a6a75f8538114bba1a1e091f8ce5a58885067674316bb35a796393
  host: linux/x86_64
  client: dsh 0.3.0-rc.4
```

## EVIDENCE-017 — Git whitespace check

```yaml
schema_version: 1
id: EVIDENCE-017
run_id: RUN-017
task_id: TASK-007
changeset_id: null
target_entities: [SPEC-001, ARCH-001]
checker: git-diff-check
checker_version: 2.53.0
command: ["git", "diff", "--check"]
cwd: .
started_at: 2026-12-20T06:13:11Z
finished_at: 2026-12-20T06:13:11Z
exit_code: 0
expected_exit_code: 0
termination_reason: null
result: passed
validity: unknown
input_manifest:
  entries:
    - path: AGENTS.md
      sha256: 0f81ec933aba463ef31dea2b8a3ad710312f05fcf9954de69b0368f33e99a1b0
    - path: README.md
      sha256: 89b6f72fd2e56a056532e1daf0a8ea4ccf61e53d71463dff8806c8693eaf3fcb
    - path: docs/USAGE.md
      sha256: 8d67687f55292d34a61c511851569fe9985da453c3773160adc1a4afdf32dbd3
  digest: 6760bde755a6a75f8538114bba1a1e091f8ce5a58885067674316bb35a796393
artifacts: []
environment:
  os: linux
  arch: x86_64
  python: 3.14.4
  git: 2.53.0
  client: dsh 0.3.0-rc.4
  note: whitespace check; new untracked docs covered by final staged review before commit
provenance:
  commit: 97599203b2f9bbc4047c22fdec549c6314af3b2b
  worktree_digest: 6760bde755a6a75f8538114bba1a1e091f8ce5a58885067674316bb35a796393
  host: linux/x86_64
  client: dsh 0.3.0-rc.4
```

## Interpretation

- `EVIDENCE-016` validates links, backticked repository paths, and BTAE IDs across `README.md`, `docs/USAGE.md`, the authority docs, task records, and evidence records.
- `EVIDENCE-017` records the whitespace check.
- Manifest entries exclude this evidence record and `TASK-007`, which references it; docs examples are non-authoritative and executable behavior remains covered by the existing 41-test suite.
