# EVIDENCE-063 — Triple-dot PR range secrets scan fix

Protocol: v2
Related: TASK-026
This record is agent-produced; validity remains `unknown` until independent verification/approval.

## EVIDENCE-063 — CI PR gates and regression test

```yaml
schema_version: 1
id: EVIDENCE-063
run_id: RUN-063
task_id: TASK-026
changeset_id: null
target_entities: [TASK-026]
checker: pytest+check-docs-links+git-diff-check+secrets-scan
checker_version: 9.0.2+repo-native
command: "bash -c '.venv/bin/python -m pytest -q evalkit/tests/contract/test_ci_governance_tooling.py >/dev/null && python3 scripts/check-docs-links.py --root . --check-ids AGENTS.md SPEC.md README.md docs >/dev/null && git diff --check origin/master...HEAD && python3 scripts/secrets-scan.py --range \"origin/master...HEAD\" >/dev/null && python3 scripts/secrets-scan.py --range \"origin/master...task-016-target-config-followup\" >/dev/null'"
cwd: .
started_at: 2026-12-22T09:47:36Z
finished_at: 2026-12-22T09:47:38Z
exit_code: 0
expected_exit_code: 0
termination_reason: null
result: passed
validity: unknown
input_manifest:
  entries:
    - path: .github/workflows/ci.yml
      sha256: e2273e0961e6b0420134ee9a3a1c914a169d1bd0af73f4476a5eaf4973692b10
    - path: .github/workflows/release.yml
      sha256: 2cb7c18fdafcfa2080f47bf84d0aed04d0eaaf373533e0e6788916ccb9671570
    - path: AGENTS.md
      sha256: b1a9896462706568284cf0cda639ea8d2e577eea13a4045a1e75465eb7fcfd90
    - path: evalkit/tests/contract/test_ci_governance_tooling.py
      sha256: 7c451ce7f7f79fd7fd97c29cf2c96e3b826cd5bdcdf1a1d6e691bb9c67cc2c52
    - path: scripts/secrets-scan.py
      sha256: b4ad1c0908c0fe39bb1ffd688f996d78817c1db3a7d0308630686e860dc15b1c
  digest: 0780a7b57f5608868ebb5e5896d080ae99cfaaa5c36b592c5228763a177818b0
summary: "Combined CI PR gate reproduction passed (exit 0): pytest test_ci_governance_tooling.py (3 tests incl. triple-dot regression), docs checker 88 files ok, git diff --check origin/master...HEAD, and secrets-scan.py --range triple-dot scans for PR2 (73 files) and PR1 task-016 branch (26 files)."
```
