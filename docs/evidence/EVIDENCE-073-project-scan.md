# EVIDENCE-073 — 1.2.2 secrets scan and whitespace check

Protocol: v2
Related: TASK-028
This record is agent-produced; validity remains `unknown` until independent verification/approval.

## EVIDENCE-073 — 1.2.2 secrets scan and whitespace check

```yaml
schema_version: 1
id: EVIDENCE-073
run_id: RUN-073
task_id: TASK-028
changeset_id: null
target_entities: [TASK-028]
checker: secrets-scan.py+git-diff-check
checker_version: repo-native
command: ["bash", "-c", "python3 scripts/secrets-scan.py --worktree && git diff --check"]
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
    - path: evalkit/README.md
      sha256: d7e9cb7b57f36abef2040b1a304471841ba6de7227c78cb19cde004e5c3334a7
    - path: evalkit/__init__.py
      sha256: c11592035605c7b75a568a11acd66d5eceaad68e99835647ab7d0e1d62b17607
    - path: evalkit/cli/init_templates.py
      sha256: 4b42d45e91d7d423471b761ed8d469bb364de52e1cd8d2a62a8b5ea379689fae
    - path: evalkit/cli/main.py
      sha256: a34e0f853f0f8220caf2ae09524053b3d8863a4a0d048d93c6e199211eb338c5
    - path: evalkit/core/__init__.py
      sha256: bdaafbb105466acfc11cc4d98adcc42924626f49f09b0211181c572f4e1394ba
    - path: evalkit/core/project.py
      sha256: c322325ea09ffc8a17e907773862ccaa7f7850a8ae23364d21031c86c08603bb
    - path: evalkit/pyproject.toml
      sha256: b2e392039e11c21798f59f29aeb5504889a86cc5af48e995a710e03c58a2bf79
    - path: evalkit/tests/contract/test_project_config_contract.py
      sha256: 22a9fdbe8d2ef7774b0f064723b5f3c8c1ab12a347c81b8ea9488a2127a800d4
    - path: evalkit/tests/e2e/test_init_cli_e2e.py
      sha256: bcf4bee6413a56a68d0f99968f684d0b755f579d4c5d7c8675f3dfdf0a2e4734
  digest: a8f2e9aa84e421d51ca4dee670d24992efdce4ca1a27cce7a0a3cad2e334c15d
summary: "Worktree secret pattern scan clean over 15 changed text files (exit 0; ggshield unavailable, so pattern scan only) and git diff --check clean (exit 0)."
```
