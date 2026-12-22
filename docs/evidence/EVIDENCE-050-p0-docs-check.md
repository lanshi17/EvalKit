# EVIDENCE-050 — 1.1.0 docs links, paths, and IDs check

Protocol: v2
Related: TASK-017, TASK-018, TASK-019
This record is agent-produced; validity remains `unknown` until independent verification/approval.

## EVIDENCE-050 — Docs checker

```yaml
schema_version: 1
id: EVIDENCE-050
run_id: RUN-050
task_id: TASK-017
changeset_id: null
target_entities: [TASK-017, TASK-018, TASK-019, ADR-007]
checker: check-docs-links.py
checker_version: repo-native
command: ["python3", "scripts/check-docs-links.py", "--root", ".", "--check-ids", "AGENTS.md", "SPEC.md", "README.md", "CHANGELOG.md", "evalkit/README.md", "docs"]
cwd: .
started_at: 2026-12-22T08:28:28Z
finished_at: 2026-12-22T08:28:28Z
exit_code: 0
expected_exit_code: 0
termination_reason: null
result: passed
validity: unknown
input_manifest:
  entries:
    - path: AGENTS.md
      sha256: 4c91cdfa1a6bd84ecab7f1b41feb5dd4a47f2d4c3a9147e1128072d1fc4584c3
    - path: CHANGELOG.md
      sha256: eb78d150d0a3f3e4feb267e32c5ab8f0c973281e484fd039cb7eae4e69b7cebf
    - path: README.md
      sha256: 92321760567983b173a7c07115e0e4fca31a93f6a1ff2fcfa0fb412c76baedd3
    - path: SPEC.md
      sha256: 22bf7f4b5ca24d1aab1cdebf2d66b60baf8555423481e5de5a2677a8c72cbb9e
    - path: docs/USAGE.md
      sha256: ae988d9b927f1e712f2d3c59dbe99fea1baf467ea23ce09a162fc1f179b7e3d4
    - path: docs/adr/ADR-007-runtime-config-resources-target-protocol.md
      sha256: 4b13912f2eae530367f31d2a96c3a7eb31407537009a29d490b3d0ba7c1498e9
    - path: docs/architecture/ARCH-001-evalkit-v1.md
      sha256: 7d7b5ef86a9c2c57bb19c7b80d50eb72de6e4648b6cb97599b644b833c8c8d8c
    - path: evalkit/README.md
      sha256: 2c6c1b2d4b5f4a5b86fff3f443a07df8b773bada61df8533a9d9d07cac1fe2ad
  digest: ffedf41722478e601b25b3266b4d77f148d0a9092492ac8b91d874bf163255a9
summary: "checked 74 file(s): links, backticked paths, and BTAE IDs clean (exit 0); covers AGENTS.md, SPEC.md, README.md, CHANGELOG.md, evalkit/README.md, docs/."
```
