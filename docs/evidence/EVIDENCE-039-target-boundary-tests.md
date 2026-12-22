# EVIDENCE-039 — 1.0.8 tests, boundary regression, and build check

Protocol: v2
Related: TASK-015
This record is agent-produced; validity remains `unknown` until independent verification/approval.

## EVIDENCE-039 — Full test suite and package build

```yaml
schema_version: 1
id: EVIDENCE-039
run_id: RUN-039
task_id: TASK-015
changeset_id: null
target_entities: [TASK-015]
checker: pytest+build
checker_version: 9.0.2
command: [".venv/bin/python", "-m", "pytest", "-q", "evalkit/tests/"]
cwd: .
started_at: 2026-12-22T03:56:14Z
finished_at: 2026-12-22T03:56:20Z
exit_code: 0
expected_exit_code: 0
termination_reason: null
result: passed
validity: unknown
input_manifest:
    - path: AGENTS.md
      sha256: ff56747fd83d7db43fd5f7009c2d697b2b144dca0ef729997a06ca318ce2b0d5
    - path: README.md
      sha256: e0bd8d733335896365235f6c5083e509c034875997452278e3a866039d04cb5a
    - path: evalkit/pyproject.toml
      sha256: 76f0fe18fae47f1b081b59ad9fc544b16a98490a8f8093139889acbe50eaf01c
    - path: evalkit/__init__.py
      sha256: f25a0a3e3a2fda0493d0279fe0f0cf6625d732215716aa948368f6344275d071
    - path: evalkit/core/targets.py
      sha256: b70a3ac4206e99235db72a42bc416f1cdef925e667ac3fc9394cb6e8c36fceed
    - path: evalkit/core/runner.py
      sha256: 175eb6b0f50d34abe1f052d72ca5322a78278ac0c46bbfe785e08d9097293d30
    - path: evalkit/core/benchmark.py
      sha256: fef84c08121f024058332b87ae4a02f4b2b8bf8d60ea19983215535e98c7705b
    - path: evalkit/core/__init__.py
      sha256: 4897e9c709689dfaf314767612af6571a4aa00358aed996f90cecb7f154b190a
    - path: evalkit/cli/main.py
      sha256: 89f32a51815146a1a52d218e95965c4e24ec22d96cf5504b0330fd018b24ad34
    - path: evalkit/tests/contract/test_target_component_contract.py
      sha256: 64164617d9431b2198eb74f7b7fc1e505f3a2e9218c24bd47f718b2a8992bc02
summary: "79 tests passed including RED->GREEN core target-boundary test; wheel/sdist built, twine check passed, wheel contains evalkit/core/targets.py and Version/Project-URL metadata 1.0.8."
```
