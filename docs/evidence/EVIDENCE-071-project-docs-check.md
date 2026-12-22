# EVIDENCE-071 — 1.2.2 docs links, paths, and IDs check

Protocol: v2
Related: TASK-028
This record is agent-produced; validity remains `unknown` until independent verification/approval.

## EVIDENCE-071 — 1.2.2 docs links, paths, and IDs check

```yaml
schema_version: 1
id: EVIDENCE-071
run_id: RUN-071
task_id: TASK-028
changeset_id: null
target_entities: [TASK-028, SPEC-001]
checker: check-docs-links.py
checker_version: repo-native
command: ["python3", "scripts/check-docs-links.py", "--root", ".", "--check-ids", "AGENTS.md", "SPEC.md", "README.md", "docs"]
cwd: .
started_at: 2026-12-22T14:15:31Z
finished_at: 2026-12-22T14:15:31Z
exit_code: 0
expected_exit_code: 0
termination_reason: null
result: passed
validity: unknown
input_manifest:
  entries:
    - path: AGENTS.md
      sha256: ef205f6bc600d6e5e0a7727cff1164ee640d988de038ecd498532dc8d2780671
    - path: CHANGELOG.md
      sha256: 88639242babe39b961f2ace6490c9abf026e53fa55a2dd1538da983b9c560baa
    - path: README.md
      sha256: 0f01087a2a625f13860ce789315d05f15545459a0fe5c69ea2bd35769d7b1b01
    - path: SPEC.md
      sha256: 8babe288595bb8fab90652c136745326367442aaf26b3600a365a490ea52bff5
    - path: docs/USAGE.md
      sha256: 32f87c8b5cbd81db90c0c78af4734af8c2d82de564aa46097022890a047d733c
    - path: docs/tasks/TASK-028-project-scaffold.md
      sha256: 153cdedaadf2de92a17cc4c55e544483d3b53a3eda36a351f961b3f0ee13c947
  digest: 8faa30e18cc9483ec39b61aa39e53a02178d631d14f95f1e06bef62f881841e5
summary: "checked 102 file(s): links, backticked paths, and BTAE IDs clean (exit 0). Included TASK-028; agent-produced evidence records are self-excluded from the input manifest."
```
