# EVIDENCE-056 — 1.2.0 runner retry/cancel and remote target/store tests

Protocol: v2
Related: TASK-023
This record is agent-produced; validity remains `unknown` until independent verification/approval.

## EVIDENCE-056 — 1.2.0 runner retry/cancel and remote target/store tests

```yaml
schema_version: 1
id: EVIDENCE-056
run_id: RUN-056
task_id: TASK-023
changeset_id: null
target_entities: [TASK-023, ADR-008]
checker: pytest
checker_version: 9.0.2
command: [".venv/bin/python", "-m", "pytest", "-q", "evalkit/tests/contract/test_runner_retry_cancel.py", "evalkit/tests/contract/test_remote_target_and_store.py"]
cwd: .
started_at: 2026-12-22T09:08:53Z
finished_at: 2026-12-22T09:08:55Z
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
    - path: evalkit/__init__.py
      sha256: 486f3c1f8fe8e6adc2f981f8f3b9e0ea2e11f30dbbd93976e7dbcf052d26d7a3
    - path: evalkit/cli/main.py
      sha256: 3ce890715ffe211c980619b6c7ad9cae13a0e81c54a6aae8fef4a9b988b68a04
    - path: evalkit/core/__init__.py
      sha256: cf2f27d35a3130049b5e355462db6540ee432d5119bb08d9e533233915ba920c
    - path: evalkit/core/benchmark.py
      sha256: 2f99da17bbd81af0a4e3eaf31a470da48df52c9685d1e859cdf0a193c68eaeb0
    - path: evalkit/core/contracts.py
      sha256: c3f6724a6bd849e4aa3f38ab42ee67552b7e1e622920624be72b37c572d17c2b
    - path: evalkit/core/decorators.py
      sha256: abc921deb9cef1420ff3d8976ea1ad06953a0525aadcd431e37a8f473e07aa22
    - path: evalkit/core/discovery.py
      sha256: 9dd392314674210cd493b31f6a02588eb21b562592fee96d1960cbc29e15bac8
    - path: evalkit/core/factories.py
      sha256: 5fa8f46e3716bb853701edd774ea5c247ed0c1dfc08a48d475e2f206ac883d8a
    - path: evalkit/core/hashing.py
      sha256: dac3b75e60c6bb519f0f2b51f26366dd134eddc678d6fd267ad5f69f60b810a6
    - path: evalkit/core/ledger.py
      sha256: e05a713bbd86be0fc255040559706d2ca4fec8736f3ccb452a916ec5ed558039
    - path: evalkit/core/registry.py
      sha256: 886fc1de692ddc33cb7ad06c3e42af80cc5ae8ba5ecf88e291316e14961850b4
    - path: evalkit/core/report.py
      sha256: 11497a7cdea828d83bb1ca104ef53df8034acb579e9cb8bc843875168694c20d
    - path: evalkit/core/resources.py
      sha256: 0cf62da3fb2e3da00077bb435ef845c47c0937c49560ffcab6e2525a22756bac
    - path: evalkit/core/runner.py
      sha256: d7a326a24b8dca36947d9d647001d31aa6ec86bd719bd28e411167425378e931
    - path: evalkit/core/seeds.py
      sha256: a142d44f1467d6c63d861087b1bf08e8c380ea80e43b448cfa20faa9f5894792
    - path: evalkit/core/store.py
      sha256: 82e86e618a0f5d988892bf2818d177962c4708ad008296074c5851bd939f2e56
    - path: evalkit/core/targets.py
      sha256: 4ccf8bdc65a01f4623ad80ec3427fade1816b09ef97f7f2cd343b9e3b957f001
    - path: evalkit/pyproject.toml
      sha256: 63349683305a01f27d4557c31062e308fbeb3b9ac578ac6e55e601137fdd7938
    - path: evalkit/remote.py
      sha256: 7b007e38e8a2f88002debae97e9e3f41050d611dc64c0bb4d5167820d94f34c4
    - path: evalkit/tests/contract/test_aggregate_policies.py
      sha256: 54a7387fcfd182e636c84174f7956ddac80fbd0a1ad2e5739b675f10dba56fcc
    - path: evalkit/tests/contract/test_remote_target_and_store.py
      sha256: 47010676cea9ed576ed66ee165bc8945c208b17ba103d8e14851114422593034
    - path: evalkit/tests/contract/test_resource_components_contract.py
      sha256: 5773ddf96622d01b868bd95dfdd4a5d9824d2a9a23ff993b7a00ea55a2c3a337
    - path: evalkit/tests/contract/test_resource_ref_contract.py
      sha256: f90f1ad272822702a1fe181d52dea1d0aaff0f4f85bcbc10a2c29af6ca59322a
    - path: evalkit/tests/contract/test_runner_retry_cancel.py
      sha256: 6ea6aa07856c3cb319066172e63744a4d846ab256d354734cc965b7bc0b6f121
    - path: evalkit/tests/contract/test_runtime_config_contract.py
      sha256: 5cf9b1fbe8133a529e0bb8308cbc37506e8e3ad944ef9bc368c80611fb3a5932
    - path: evalkit/tests/contract/test_target_component_contract.py
      sha256: 8950967ce21d49e27d989f82a2c5617f25dd9a469c054d93c418055717a9fe9c
    - path: evalkit/tests/contract/test_target_protocol_contract.py
      sha256: a8d2b7a818653745631513eef95074e4785fb0e3022c95e37f76a6efbe867322
    - path: evalkit/tests/e2e/test_cli_governance_e2e.py
      sha256: a515bbeea1ac2ad0b857a9ae4672e185e4fd7e4e404eeefbd36cff65e01b078f
    - path: evalkit/tests/e2e/test_p0_features_cli_e2e.py
      sha256: 2bc7d6a73aa423a80aebff4bd7f4135db0c91197eddbe408b39350a6526e827a
    - path: evalkit/tests/e2e/test_target_plugin_cli_e2e.py
      sha256: d72ec524fda99bf59f2bd974a0ab2e14f3bfdbfe48864f16a76ce3f87711ab78
  digest: e4eb234c7c99c2be96f1b50d16962879da2f5bf7e0ea854d3025409ee9db68eb
summary: "6 tests passed; exit 0. Covers local/MP retry and backoff, cooperative cancel records, runtime config digest retry fields, HttpTarget preflight/predict/retry/classification/idempotency, and content-addressed store roundtrip/tamper/pin."
```
