# EVIDENCE-001 — Bootstrap authority baseline verification

Protocol: v2
Related: TASK-001
This record is agent-produced; validity remains `unknown` until independent verification/approval. `result` describes whether the recorded check met its declared expectation.

## EVIDENCE-001 — Docs links, paths, and ID check

```yaml
schema_version: 1
id: EVIDENCE-001
run_id: RUN-001
task_id: TASK-001
changeset_id: null
target_entities: [SPEC-001, ARCH-001]
checker: check-docs-links.py
checker_version: unknown
command: ["python3", "/home/yangzs/.agents/skills/btae-coding-agent/scripts/check-docs-links.py", "--root", ".", "--check-ids", "AGENTS.md", "SPEC.md", "docs"]
cwd: .
started_at: 2026-12-19T10:33:27Z
finished_at: 2026-12-19T10:33:27Z
exit_code: 0
expected_exit_code: 0
termination_reason: null
result: passed
validity: unknown
input_manifest:
  entries:
    - path: AGENTS.md
      sha256: 525d202fcae741316d928820fc3bb2b10f6c96100e9aa44914a40008ca584449
    - path: SPEC.md
      sha256: 8503c6ff5751e54656a802b787dc82d66fa0759741c24ac66a654f4182ba23ae
    - path: docs/architecture/ARCH-001-evalkit-v1.md
      sha256: 60c4e037e93f53c938c16ebe6eb430076e99d5080e6d578d0ae6bf4273c71294
  digest: 36f3566a06540bc0f85e04f2aa133fb6ff85e79bee8602646f89676efd53f8cb
artifacts: []
environment:
  os: linux
  arch: x86_64
  python: 3.14.4
  git: 2.53.0
  client: dsh 0.3.0-rc.4
  note: docs-only check; task record and evidence record excluded from manifest per protocol
provenance:
  commit: cf4288ebd120c35971a4b74179fb489df4b32e6e
  worktree_digest: 36f3566a06540bc0f85e04f2aa133fb6ff85e79bee8602646f89676efd53f8cb
  host: linux/x86_64
  client: dsh 0.3.0-rc.4
```

### EVIDENCE-002 — New docs are commit-able (not ignored)

```yaml
schema_version: 1
id: EVIDENCE-002
run_id: RUN-002
task_id: TASK-001
changeset_id: null
target_entities: [SPEC-001, ARCH-001]
checker: git-check-ignore
checker_version: 2.53.0
command: ["git", "check-ignore", "-v", "AGENTS.md", "SPEC.md", "docs/architecture/ARCH-001-evalkit-v1.md", "docs/tasks/TASK-001-bootstrap.md", "docs/evidence/EVIDENCE-001-bootstrap.md"]
cwd: .
started_at: 2026-12-19T10:33:27Z
finished_at: 2026-12-19T10:33:27Z
exit_code: 1
expected_exit_code: 1
termination_reason: null
result: passed
validity: unknown
input_manifest:
  entries:
    - path: AGENTS.md
      sha256: 525d202fcae741316d928820fc3bb2b10f6c96100e9aa44914a40008ca584449
    - path: SPEC.md
      sha256: 8503c6ff5751e54656a802b787dc82d66fa0759741c24ac66a654f4182ba23ae
    - path: docs/architecture/ARCH-001-evalkit-v1.md
      sha256: 60c4e037e93f53c938c16ebe6eb430076e99d5080e6d578d0ae6bf4273c71294
  digest: 36f3566a06540bc0f85e04f2aa133fb6ff85e79bee8602646f89676efd53f8cb
artifacts: []
environment:
  os: linux
  arch: x86_64
  python: 3.14.4
  git: 2.53.0
  client: dsh 0.3.0-rc.4
  note: git check-ignore exits 1 when no ignore rule matches a path, which is the expected commit-able outcome
provenance:
  commit: cf4288ebd120c35971a4b74179fb489df4b32e6e
  worktree_digest: 36f3566a06540bc0f85e04f2aa133fb6ff85e79bee8602646f89676efd53f8cb
  host: linux/x86_64
  client: dsh 0.3.0-rc.4
```

## Interpretation

- `EVIDENCE-001` records a docs link/path/ID scan of the complete authority set (`AGENTS.md`, `SPEC.md`, and everything under `docs/`).
- `EVIDENCE-002` is a commit-ability check; `git check-ignore -v` exits 1 because none of the declared new documents is ignored.
- Manifest entries cover the independent authority documents (charter, SPEC, ARCH-001); the task record and this evidence record are excluded from their own manifest per protocol.
- `worktree_digest` is the canonical manifest digest of the uncommitted authority documents (AGENTS.md, SPEC.md, ARCH-001); task/evidence records are excluded to avoid self-reference.
