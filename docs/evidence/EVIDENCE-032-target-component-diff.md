# EVIDENCE-032 — Target component whitespace check

Protocol: v2
Related: TASK-012
This record is agent-produced; validity remains `unknown` until independent verification/approval.

## EVIDENCE-032 — git diff --check

```yaml
schema_version: 1
id: EVIDENCE-032
run_id: RUN-032
task_id: TASK-012
changeset_id: null
target_entities: [TASK-012]
checker: git-diff-check
checker_version: repo-native
command: ["git", "diff", "--check"]
cwd: .
started_at: 2026-12-21T13:57:25Z
finished_at: 2026-12-21T13:57:25Z
exit_code: 0
expected_exit_code: 0
termination_reason: null
result: passed
validity: unknown
input_manifest:
    - path: AGENTS.md
      sha256: 29eba474aadb5b76f5d1e2c3a53b54799489c21f1f9f120631e473c3021a0559
    - path: README.md
      sha256: 667f4dd8d6e666470b6d81ea5af9437bc86669fd945d2f0f1299323970068e9f
    - path: SPEC.md
      sha256: 844ddcfcae17f196d4d1f1a7b5ac71108d7f8d67e5d864f4c2f7f9176841eb25
    - path: docs/USAGE.md
      sha256: 0a9a03972c4fd4c89bca5f910a2e55c1ae0a9a55c4fd8455988c971f38bdbdc4
    - path: docs/architecture/ARCH-001-evalkit-v1.md
      sha256: 9d9b94a9c1c4c30f4f7a748bbefbcd4b89cd16152a412015f5b8c6022cd349c9
    - path: docs/adr/ADR-005-target-component-plugins.md
      sha256: 5ac9c2479a2fb39acd4119868adec74dee7810a396df2f83064188612d9a4429
    - path: evalkit/cli/main.py
      sha256: 305763bbcdac02645aedc007aff2d6c2cf02ee26711e07ca646581b967123a1b
    - path: evalkit/core/contracts.py
      sha256: 0849a79dbed810ac452b1af356c5e7cc7cfdeba6fcd7dcbabcad6e8db4c6fa2d
    - path: evalkit/core/ledger.py
      sha256: 8f209ec37797eba1296410e6e553ab9cd9c9436cca18a617ede02cb5293dfb7f
summary: "git diff --check exit 0; no whitespace errors in tracked modifications."
```
