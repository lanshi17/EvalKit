# EVIDENCE-087 — v1-2-5-cli-e2e

Protocol: v2
Related: TASK-034
This record is agent-produced; validity remains `unknown` until independent verification/approval.

## EVIDENCE-087 — v1-2-5-cli-e2e

```yaml
schema_version: 1
id: EVIDENCE-087
run_id: RUN-087
task_id: TASK-034
changeset_id: null
target_entities: [TASK-034]
checker: pytest
checker_version: 9.0.2
command: [".venv/bin/python", "-m", "pytest", "-q", "evalkit/tests/e2e/test_project_feedback_cli_e2e.py", "evalkit/tests/e2e/test_init_cli_e2e.py"]
cwd: .
started_at: 2026-12-26T09:06:47Z
finished_at: 2026-12-26T09:06:53Z
exit_code: 0
expected_exit_code: 0
termination_reason: null
result: passed
validity: unknown
input_manifest:
  entries:
    - path: AGENTS.md
      sha256: sha256:beb1090727cdb2cf7c8ddbef79722cb27adc78d0717f159ce07b1e10d3070930
    - path: CHANGELOG.md
      sha256: sha256:9c759e7020f22d6ec44e9338d3a52bd57344fdf592043a56a6cacd6d6eec10a2
    - path: README.md
      sha256: sha256:6b25758ea0252bd0347176b31e70be7618a956b4fd0729059ccf7bb987ee2a12
    - path: SPEC.md
      sha256: sha256:ae66d79f40cac727202d76561aa055a98258aef36d0b569cff50fff7d019787e
    - path: docs/USAGE.md
      sha256: sha256:81600a4ad3cae86b546eed0e876e6f921010eaeeef64e250fd39855b7bda863b
    - path: docs/adr/ADR-011-project-paths-checks-resource-sets-aliases.md
      sha256: sha256:b162ab4b75660408d04765f0ced55f58aa9e9496436da35fb8f5a68060ffa202
    - path: docs/architecture/ARCH-001-evalkit-v1.md
      sha256: sha256:8045d465db4a02ffbfd28464a7395bc86b03083c2b0cd8fde5eda1bde022189f
    - path: evalkit/__init__.py
      sha256: sha256:59adf2331947c7f92d2dbc628b12b995bacaab05f1ca6044240da7c4fe47c8f3
    - path: evalkit/cli/init_templates.py
      sha256: sha256:7847cbf9d4a142479ba6fe664184192f94d8de6568371267dac443c9b13f1458
    - path: evalkit/cli/main.py
      sha256: sha256:4e36f9c8000808331f69f1ec5b9b51ea890bcdcb3d9c4f9d216ceb3a34b3dcf8
    - path: evalkit/core/__init__.py
      sha256: sha256:4e1fb494cbf34c971cf91fa916d86f744e9073f0ee89ede618ad26acec67c4c2
    - path: evalkit/core/benchmark.py
      sha256: sha256:10f2da4329cbd33b7dc6d7b838dae0516e26e9bc87a78ee1b597032182a6efed
    - path: evalkit/core/contracts.py
      sha256: sha256:e6e8f2a100405b953a6b6f5a11e447b2f30490d6b496ae0436bb86bac9968f89
    - path: evalkit/core/decorators.py
      sha256: sha256:ee5b6390981e99095c1069627e36a3a059fac92a9d91255ee53aee75caf67841
    - path: evalkit/core/discovery.py
      sha256: sha256:3b88c666ef3e67daa3b85eba3416f8848de2e8a7636dd971036ea043f451b88f
    - path: evalkit/core/factories.py
      sha256: sha256:4b0dd90f1a29755ef1c384fba52718b146f261fed4380fb226541ff7b37739fa
    - path: evalkit/core/hashing.py
      sha256: sha256:4c580654c7c094349800aa7591217d0c85d76e5e35906e8d18c42b9c259f886b
    - path: evalkit/core/ledger.py
      sha256: sha256:5fc4fb90ed29b8c81304115e42e68ecdd6e42442d016bc11d25ed0fa78eef8d5
    - path: evalkit/core/paths.py
      sha256: sha256:02202e88b0093cffaa6c81b5f61ba1ed261005339b89752767b9d9034933050c
    - path: evalkit/core/project.py
      sha256: sha256:7cec11e5a0e148b2b6707e17be8b1f0bf550b08214e34efa953579892822e2d9
    - path: evalkit/core/project_checks.py
      sha256: sha256:08166b6caf1e23b9a6d9ce3b039a9c07d791c2cb0abfaea391b56aae2c29f600
    - path: evalkit/core/registry.py
      sha256: sha256:cdcc31b0bb11ab8f00d35bd1385ada6f30a21edb88d59d26a8d5e059be7d9af7
    - path: evalkit/core/resources.py
      sha256: sha256:287daf7b47c04bcef829dcfbe56abf188e7fee5f858a221035a97c720a637f02
    - path: evalkit/core/targets.py
      sha256: sha256:67bf325f653f06b3b8b08cb3ac28055eea11d37891e0c59a5211118ad5b6e88b
    - path: evalkit/paths.py
      sha256: sha256:0bd5a8042bd064c8e3cd01b69600d4a8e8139568802e810f7c7eb166fb6f2390
    - path: evalkit/pyproject.toml
      sha256: sha256:a80585e16844053ab228389d9feee73483f61acac7e961fb3fad129f7303455f
    - path: evalkit/tests/contract/test_project_config_contract.py
      sha256: sha256:c93aeb16d96214d24f5fa0fc89085dd8486e81ad09ecc639d25ad90a3546e872
    - path: evalkit/tests/contract/test_project_feedback_contract.py
      sha256: sha256:a9e4a9305a14247046aeb9eaed5de1c05db92c0f3c8a6f523e62ffc58f35e202
    - path: evalkit/tests/e2e/test_init_cli_e2e.py
      sha256: sha256:9fdfe6dffed90d6bca53cd4c98a7aa3505073a12e91308ff733efedaf1bf04a6
    - path: evalkit/tests/e2e/test_project_feedback_cli_e2e.py
      sha256: sha256:0ce92d92ffc2d5e4bd3635b143792e5b356217b0ebe6fe706705dff6c8888bfc
  digest: sha256:f8f5ea65dcf75bd5ae47b5b7cff9b7bac5f17333d673a8d143d656acd8d03581
summary: "9 tests passed; exit 0. Covers init gitignore/dry-run/adopt, validate/doctor/paths/strict diagnostics, migrate dry-run/apply/conflicts, lock content/batch/project judge_config drift, aliases, resource sets, and validate JSON output."
```
