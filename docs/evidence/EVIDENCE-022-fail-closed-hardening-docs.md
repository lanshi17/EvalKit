# EVIDENCE-022 — V1.1 fail-closed hardening documentation link/path/ID check

Protocol: v2
Related: TASK-009
This record is agent-produced; validity remains `unknown` until independent verification/approval.

## EVIDENCE-022 — Docs checker

```yaml
schema_version: 1
id: EVIDENCE-022
run_id: RUN-022
task_id: TASK-009
changeset_id: null
target_entities: [SPEC-001, ARCH-001, ADR-003]
checker: check-docs-links
checker_version: repo-native
command: ["python3", "/home/yangzs/.agents/skills/btae-coding-agent/scripts/check-docs-links.py", "--root", ".", "--check-ids", "AGENTS.md", "SPEC.md", "README.md", "docs"]
cwd: .
started_at: 2026-12-21T03:53:34Z
finished_at: 2026-12-21T03:53:34Z
exit_code: 0
expected_exit_code: 0
termination_reason: null
result: passed
validity: unknown
input_manifest:
    - path: README.md
      sha256: a20c427e59a6e09ece0c7331c6324a798db1bb15266799a703950f5e9cfc0cba
    - path: SPEC.md
      sha256: 429c17408f7507e2794d393838648315f6cb48109a4dc2a08dab4a7cc79655e0
    - path: docs/USAGE.md
      sha256: 57d24bdf06384aac9b6af19a748118a55ed0d7edd309ec097eca0cf9539dc0b8
    - path: docs/architecture/ARCH-001-evalkit-v1.md
      sha256: fe743de2840895ef238adc5c7c8c7329fee554b293400cb6966a0effda8ec652
    - path: docs/adr/ADR-003-fail-closed-hardening.md
      sha256: 71c3e3bca3b0cd096703b768bf58927780db6b76da57cfaab9075bf60f44b426
    - path: evalkit/cli/main.py
      sha256: 9ab53a262586a272775b1f07fde7fb7813bea3278f3680fa4a7c6fd4570925ea
    - path: evalkit/core/contracts.py
      sha256: 0d518c5b4c1e1c469c61f75f7432ff61e1c21f2ca631e6f5170ef50420c95703
    - path: evalkit/core/ledger.py
      sha256: c604474123b47662b52e937a90f1abfe554e49bbff825824866639c116a952a9
    - path: evalkit/core/report.py
      sha256: b8a8bb885d597f59ed023fa564f8edb50e80dbeb4719008820489b282e97a1a8
    - path: evalkit/core/runner.py
      sha256: e29db1659a0b6ac4503cdd2dbfc0b239dc3af0e695543c8980f4815b5ea3af7c
summary: "checked 28 file(s): links, backticked paths, and BTAE IDs clean."
```
