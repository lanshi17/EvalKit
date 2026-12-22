# EVIDENCE-043 — 1.0.9 docs links, paths, and IDs check

Protocol: v2
Related: TASK-016
This record is agent-produced; validity remains `unknown` until independent verification/approval.

## EVIDENCE-043 — Docs checker

```yaml
schema_version: 1
id: EVIDENCE-043
run_id: RUN-043
task_id: TASK-016
changeset_id: null
target_entities: [TASK-016, ADR-006]
checker: check-docs-links.py
checker_version: repo-native
command: ["python3", "scripts/check-docs-links.py", "--root", ".", "--check-ids", "AGENTS.md", "SPEC.md", "README.md", "CHANGELOG.md", "evalkit/README.md", "docs"]
cwd: .
started_at: 2026-12-22T07:43:21Z
finished_at: 2026-12-22T07:43:21Z
exit_code: 0
expected_exit_code: 0
termination_reason: null
result: passed
validity: unknown
input_manifest:
  entries:
    - path: AGENTS.md
      sha256: c55fde6b27e04a9029a22806bce70cbbfa238e973b6c6cc20db9adee1cef2184
    - path: CHANGELOG.md
      sha256: 8be15138e68a8389c601ec3ffbb715d3ab8d9536e716a28c85355a924c526d4b
    - path: README.md
      sha256: 4fbb2c035b8cc7af177f48cc1c6d79a345716332e43ec66462659400f970d96d
    - path: SPEC.md
      sha256: a02fc20d663a750b3b15e66075baa807018495bc3745ed64494c24dfcc3dd6ae
    - path: docs/USAGE.md
      sha256: fff38f9458c8a900aa35f9d0fe28ff91292e70dec35945e1e3369fcfcf14cfc4
    - path: docs/adr/ADR-006-target-config-and-component-boundary.md
      sha256: 1a19c0783b062b57574047637b4ad81ef519fae6abfa4e196c297fd6730286ed
    - path: docs/architecture/ARCH-001-evalkit-v1.md
      sha256: 606ba6e6da8e783105b85a88da08b8225a52f62d679d152d38e8cde989083be9
    - path: evalkit/README.md
      sha256: 0b7d9072b2e3fb288e3b3c76d39a7f1c10876ca7dae8143cabca082ff1b11754
  digest: 1fffcc05eff2365b4227b1f8d1cc37eeddc4d6c1df944cb6c47c9d5384b8f8e7
summary: "checked 63 file(s): links, backticked paths, and BTAE IDs clean (exit 0); covers AGENTS.md, SPEC.md, README.md, CHANGELOG.md, evalkit/README.md, docs/."
```
