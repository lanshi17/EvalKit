# EVIDENCE-084 — 1.2.4 build and twine check

Protocol: v2
Related: TASK-033
This record is agent-produced; validity remains `unknown` until independent verification/approval.

## EVIDENCE-084 — 1.2.4 build and twine check

```yaml
schema_version: 1
id: EVIDENCE-084
run_id: RUN-084
task_id: TASK-033
changeset_id: null
target_entities: [TASK-033]
checker: build+twine
checker_version: repo-native
command: ["bash", "-c", ".venv/bin/python -m build --outdir evalkit/dist evalkit && .venv/bin/python -m twine check evalkit/dist/evalkit_core-1.2.4-py3-none-any.whl evalkit/dist/evalkit_core-1.2.4.tar.gz"]
cwd: .
started_at: 2026-12-23T04:11:47Z
finished_at: 2026-12-23T04:11:50Z
exit_code: 0
expected_exit_code: 0
termination_reason: null
result: passed
validity: unknown
input_manifest:
  entries:
    - path: AGENTS.md
      sha256: 2ffa8cb9540768ddbfb28b968db29849520af3b09911afe6bc7c6acb727e456c
    - path: CHANGELOG.md
      sha256: e3cf04b85e14d0270955162cbc08d343cfe826bbd1fd8cf59a4907f8d9bf1681
    - path: README.md
      sha256: 8e2f93cac89f8f5ef6cacaca21e93ca3a99bd67478163226cb743c816070c6e8
    - path: SPEC.md
      sha256: 0f06d327cd4cb8a2e3f35bf3fe8bb9268a8241dfec9392ca468f3e1a63889324
    - path: docs/USAGE.md
      sha256: 1000e6766dd483149edf08877abe78325144e383ddd34ed582c9433bc87c80f7
    - path: docs/architecture/ARCH-001-evalkit-v1.md
      sha256: d398a9f2f1fb39a371a0ac812940177cbe10b98e85d9b7f4d67fb1fa2747e094
    - path: docs/adr/ADR-010-compact-summary-version-and-discovery-warning.md
      sha256: 7f4782dcfbd267aa7b4b794c54f92e9fd7b38a69884452808fcda81f5993226d
    - path: evalkit/__init__.py
      sha256: 18c3e6af43685bb7f691050486e669b428c1ec700233a69f5f6f661d8b832e10
    - path: evalkit/cli/main.py
      sha256: 9995586d167514e12d2cf735e6af97c32a1d4075253f2b3c9564881c9d84dc72
    - path: evalkit/core/discovery.py
      sha256: 7d806119b9694a4c6ab47d408c62a0d2d248e557101ead724b35923929ca65b3
    - path: evalkit/pyproject.toml
      sha256: d28eb74d4510a1f1bae8514b3842f4ae39cde7f8b0457165039a5d2c172ee2fb
    - path: evalkit/tests/contract/test_v1_4_followup_contract.py
      sha256: 0ceefb73f908f5ffccee1ee81b19e31954736ac3b6a740fa82cfd94049803282
    - path: evalkit/tests/e2e/test_v1_4_followup_cli_e2e.py
      sha256: d306e319c3b670716b0eebce68ac7f9dce1d735549304b9e3f5482184b7d7db2
  digest: 645d166f731b9635914486ac137949b43e695a64dc4c7b710a41f6cee77f0996
summary: "Built evalkit_core-1.2.4 wheel and sdist; twine check passed for both artifacts."
```
