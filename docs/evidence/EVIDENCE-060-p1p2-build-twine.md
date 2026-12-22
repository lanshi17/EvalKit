# EVIDENCE-060 — 1.2.0 package build and twine check

Protocol: v2
Related: TASK-020
This record is agent-produced; validity remains `unknown` until independent verification/approval.

## EVIDENCE-060 — 1.2.0 package build and twine check

```yaml
schema_version: 1
id: EVIDENCE-060
run_id: RUN-060
task_id: TASK-020
changeset_id: null
target_entities: [TASK-020, TASK-021, TASK-022, TASK-023, TASK-024, TASK-025]
checker: python-build+twine
checker_version: twine 7.0.0
command: ["bash", "-c", ".venv/bin/python -m build --outdir evalkit/dist evalkit && .venv/bin/python -m twine check evalkit/dist/evalkit_core-1.2.0-py3-none-any.whl evalkit/dist/evalkit_core-1.2.0.tar.gz"]
cwd: .
started_at: 2026-12-22T09:09:44Z
finished_at: 2026-12-22T09:10:07Z
exit_code: 0
expected_exit_code: 0
termination_reason: null
result: passed
validity: unknown
input_manifest:
  entries:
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
    - path: evalkit/runtime_slurm/runner.py
      sha256: 5660fe0f79d4c4289ccd0f3c24e874fb9443f4ce4def8286b7bf52ff8f084009
  digest: 4976a313d83cea670c2270dd19c19bb04aec8092633cdb7d8f8ef4cd929049c9
summary: "Built evalkit_core-1.2.0.tar.gz and evalkit_core-1.2.0-py3-none-any.whl in evalkit/dist; twine check PASSED for both distributions (exit 0)."
```
