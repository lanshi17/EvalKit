# EVIDENCE-044 — 1.0.9 package build

Protocol: v2
Related: TASK-016
This record is agent-produced; validity remains `unknown` until independent verification/approval.

## EVIDENCE-044 — Build wheel and sdist

```yaml
schema_version: 1
id: EVIDENCE-044
run_id: RUN-044
task_id: TASK-016
changeset_id: null
target_entities: [TASK-016]
checker: python-build
checker_version: repo-native
command: [".venv/bin/python", "-m", "build", "--outdir", "evalkit/dist", "evalkit"]
cwd: .
started_at: 2026-12-22T07:41:45Z
finished_at: 2026-12-22T07:41:57Z
exit_code: 0
expected_exit_code: 0
termination_reason: null
result: passed
validity: unknown
input_manifest:
  entries:
    - path: evalkit/README.md
      sha256: 0b7d9072b2e3fb288e3b3c76d39a7f1c10876ca7dae8143cabca082ff1b11754
    - path: evalkit/__init__.py
      sha256: ed6b825fdc301e8dde589cb8b901be3a7b5d2fd702889a43e4c13e7bf416fce3
    - path: evalkit/cli/main.py
      sha256: 89f32a51815146a1a52d218e95965c4e24ec22d96cf5504b0330fd018b24ad34
    - path: evalkit/core/__init__.py
      sha256: 4897e9c709689dfaf314767612af6571a4aa00358aed996f90cecb7f154b190a
    - path: evalkit/core/benchmark.py
      sha256: 7dda628cc83b9f6ac7fbbbe1bcc70b98a7642e9854d42b5a9ecfd905743a3dcf
    - path: evalkit/core/decorators.py
      sha256: e194f6f387d7b70e46bd3119cdc84ce36726f58b30195bf6db7728034b062d97
    - path: evalkit/core/ledger.py
      sha256: 2e9264c67c6888d1bcf3ff570087c8f26d7a446ef3a32b1e6d1b1f6fcd931955
    - path: evalkit/core/registry.py
      sha256: 1bda506bd678bc339ef7c4c5b8b26ccaf81bde3884bf638abcdfd336b5f4eb27
    - path: evalkit/core/runner.py
      sha256: 328f43fc12d366758fce6c5ca9dc1e9c334cdb611863405439815d70851f873b
    - path: evalkit/core/targets.py
      sha256: ff7cf44bf55f0f2d817793448ec1ed20d462b00f8bf28acc9a114da93752d658
    - path: evalkit/pyproject.toml
      sha256: a4d908587d2e4e669cd42b7a6b1f0b23decea47c16a0cfaf9b1dfe58453c1bec
    - path: evalkit/runtime_slurm/runner.py
      sha256: 5660fe0f79d4c4289ccd0f3c24e874fb9443f4ce4def8286b7bf52ff8f084009
  digest: a296d3f09adf2b9c877f2734d07fceb998304256234c82b43f8e92d2b9a7038d
summary: "Built evalkit_core-1.0.9.tar.gz and evalkit_core-1.0.9-py3-none-any.whl in evalkit/dist (gitignored build output); exit 0."
```
