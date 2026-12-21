# EVIDENCE-027 — CI automation test verification

Protocol: v2
Related: TASK-011
This record is agent-produced; validity remains `unknown` until independent verification/approval. `result` compares the observed exit code with the declared expectation.

## EVIDENCE-027 — Full contract and e2e suite

```yaml
schema_version: 1
id: EVIDENCE-027
run_id: RUN-027
task_id: TASK-011
changeset_id: null
target_entities: [TASK-011]
checker: pytest
checker_version: 9.0.2
command: [".venv/bin/python", "-m", "pytest", "-q", "evalkit/tests/"]
cwd: .
started_at: 2026-12-21T07:53:55Z
finished_at: 2026-12-21T07:54:00Z
exit_code: 0
expected_exit_code: 0
termination_reason: null
result: passed
validity: unknown
input_manifest:
    - path: AGENTS.md
      sha256: 48a9bf391d2e2be0eb9969eac89a4061d80697401c7d6e5f892924e715a129d5
    - path: README.md
      sha256: f4405cee2be3bb219ca0a786ce2d6d2f823800433d3edbb0a9599b27e1e61d1f
    - path: docs/USAGE.md
      sha256: 90fe177ad5db63b259ca1bce58afa744f1c298510c790f2ec1e8f9e03b5560fa
    - path: .github/workflows/ci.yml
      sha256: e2273e0961e6b0420134ee9a3a1c914a169d1bd0af73f4476a5eaf4973692b10
    - path: .github/workflows/release.yml
      sha256: 2cb7c18fdafcfa2080f47bf84d0aed04d0eaaf373533e0e6788916ccb9671570
    - path: scripts/check-docs-links.py
      sha256: 23fc1119ece5a1b365655bdd82be4deb9c729209a949b6e0c481b9f34b3712b3
    - path: scripts/secrets-scan.py
      sha256: edba167aea217b94f2a847b710e54ff3ed4cb2ea0b6abe3b479295231677a465
    - path: evalkit/tests/contract/test_ci_governance_tooling.py
      sha256: afbb2e90530baaa7f4c4fefd05eb4fc9935c2c6aaba8ad071add3702ec1f5f2b
summary: "72 tests passed including broken-link negative control for vendored docs checker and YAML/structure checks for ci.yml/release.yml; exit code 0."
```
