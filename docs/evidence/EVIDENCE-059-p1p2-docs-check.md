# EVIDENCE-059 — 1.2.0 docs links, paths, and IDs check

Protocol: v2
Related: TASK-020, TASK-021, TASK-022, TASK-023, TASK-024, TASK-025
This record is agent-produced; validity remains `unknown` until independent verification/approval.

## EVIDENCE-059 — Docs checker

```yaml
schema_version: 1
id: EVIDENCE-059
run_id: RUN-059
task_id: TASK-020
changeset_id: null
target_entities: [TASK-020, TASK-021, TASK-022, TASK-023, TASK-024, TASK-025, ADR-008]
checker: check-docs-links.py
checker_version: repo-native
command: ["python3", "scripts/check-docs-links.py", "--root", ".", "--check-ids", "AGENTS.md", "SPEC.md", "README.md", "CHANGELOG.md", "evalkit/README.md", "docs"]
cwd: .
started_at: 2026-12-22T09:12:10Z
finished_at: 2026-12-22T09:12:10Z
exit_code: 0
expected_exit_code: 0
termination_reason: null
result: passed
validity: unknown
input_manifest:
  entries:
    - path: AGENTS.md
      sha256: 976e4288eac8fbea5c78a40640ee86ccc2eff0593a6003dab37ace3cffe8a996
    - path: CHANGELOG.md
      sha256: c409b5ba5298daf9d0eaed5b4aae84b859238380bee2ac8c310c42a231f7c640
    - path: README.md
      sha256: a4e1c7658bec9264ec3000926e264219cbcd67019a33363e16625fcac46f8c16
    - path: SPEC.md
      sha256: 0e3bc0fc5ad8915c017440e818731ce8394ee320241e366f2c65cf2752ad83e6
    - path: docs/USAGE.md
      sha256: 6d634ed206e6a88374b61fc58b41d28d78c6def6fcc68f78b9a5289fdaae6f53
    - path: docs/adr/ADR-008-rich-aggregation-resources-governance.md
      sha256: e5f8dcce83c5d9e4475e7d0e2a8fb6194a03548b73a64e572477f9ac6f843aaf
    - path: docs/architecture/ARCH-001-evalkit-v1.md
      sha256: 42a4b7215e01c79da8461ea5d19e99066a3448d907da7ab08415cbb8c78ece38
    - path: evalkit/README.md
      sha256: d7e9cb7b57f36abef2040b1a304471841ba6de7227c78cb19cde004e5c3334a7
  digest: 1d8955a9335a8a754adb2a5a43fa1ebcd4d59fe1666a1649af8ae100cfa84b2f
summary: "checked 90 file(s): links, backticked paths, and BTAE IDs clean (exit 0); covers AGENTS.md, SPEC.md, README.md, CHANGELOG.md, evalkit/README.md, docs/."
```
