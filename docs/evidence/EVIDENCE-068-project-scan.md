# EVIDENCE-068 — 1.2.1 secrets scan and whitespace check

Protocol: v2
Related: TASK-027
This record is agent-produced; validity remains `unknown` until independent verification/approval.

## EVIDENCE-068 — Privacy scan and diff check

```yaml
schema_version: 1
id: EVIDENCE-068
run_id: RUN-068
task_id: TASK-027
changeset_id: null
target_entities: [TASK-027]
checker: secrets-scan.py+git-diff-check
checker_version: repo-native
command: ["bash", "-c", "python3 scripts/secrets-scan.py --worktree && git diff --check"]
cwd: .
started_at: 2026-12-22T12:30:00Z
finished_at: 2026-12-22T12:30:00Z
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
      sha256: 1dbc026b1bf9c8560cc1db261e0d3b7c1dc904ceb36ff86371abf559b96c2799
    - path: README.md
      sha256: dfd3e6e0e95afef402345fb5e66969a3f0dfc8ef5cb1ac7416aa7d21ad6f097d
    - path: SPEC.md
      sha256: 62d7146d87e68132c3e5e9cda745515161d09baa157a000125ecfaf25968a1cb
    - path: docs/USAGE.md
      sha256: 83776ff40c591a5b361f3c2e12560a656a76913bfa9dab084d616e3458d51fbf
    - path: docs/tasks/TASK-027-project-init-config.md
      sha256: ff12f4800c3eda3002300c187aa8a257aabda53b8059d8e95a4bf9cecfe9d3d5
    - path: evalkit/__init__.py
      sha256: 9cb4ef9c3253f5c9c0147bc13f5dbcbcc210a3dc223bf6ad7cd187cc4652f1a3
    - path: evalkit/cli/init_templates.py
      sha256: a45eeaaa7efa0e7e2d7172cf3683e671bf420ad0d565a884b1e204dd80f386f6
    - path: evalkit/cli/main.py
      sha256: a34e0f853f0f8220caf2ae09524053b3d8863a4a0d048d93c6e199211eb338c5
    - path: evalkit/core/__init__.py
      sha256: bdaafbb105466acfc11cc4d98adcc42924626f49f09b0211181c572f4e1394ba
    - path: evalkit/core/project.py
      sha256: c322325ea09ffc8a17e907773862ccaa7f7850a8ae23364d21031c86c08603bb
    - path: evalkit/pyproject.toml
      sha256: 7f4b3a0197749b8c877efb9d84f0d21d94aaf0f3e66dc931be22f15a57a8406c
    - path: evalkit/tests/contract/test_project_config_contract.py
      sha256: cce5f34256443c399bbcefc84a1cc358e212ca66bfc4966a24a2b97d424160c3
    - path: evalkit/tests/e2e/test_init_cli_e2e.py
      sha256: 6f7d8ae216a852c7f29b6366bc3753598fce2de5cd2a23e632f96250073ed61a
  digest: 181648ab0ab55501636b9a0275ed101a58c94f6b209132dc92532be162a439ec
summary: "Worktree secret pattern scan clean over 14 changed text files (exit 0; ggshield unavailable, so pattern scan only) and git diff --check clean (exit 0)."
```
