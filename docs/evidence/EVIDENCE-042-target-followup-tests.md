# EVIDENCE-042 — 1.0.9 target/config follow-up test suite

Protocol: v2
Related: TASK-016
This record is agent-produced; validity remains `unknown` until independent verification/approval. `result` compares the observed exit code with the declared expectation.

## EVIDENCE-042 — Full pytest suite

```yaml
schema_version: 1
id: EVIDENCE-042
run_id: RUN-042
task_id: TASK-016
changeset_id: null
target_entities: [TASK-016, ADR-006]
checker: pytest
checker_version: 9.0.2
command: [".venv/bin/python", "-m", "pytest", "-q", "evalkit/tests/"]
cwd: .
started_at: 2026-12-22T07:41:39Z
finished_at: 2026-12-22T07:41:45Z
exit_code: 0
expected_exit_code: 0
termination_reason: null
result: passed
validity: unknown
input_manifest:
  entries:
    - path: AGENTS.md
      sha256: c55fde6b27e04a9029a22806bce70cbbfa238e973b6c6cc20db9adee1cef2184
    - path: CHANGELOG.md
      sha256: 8be15138e68a8389c601ec3ffbb715d3ab8d9536e716a28c85355a924c526d4b
    - path: README.md
      sha256: 4fbb2c035b8cc7af177f48cc1c6d79a345716332e43ec66462659400f970d96d
    - path: SPEC.md
      sha256: a02fc20d663a750b3b15e66075baa807018495bc3745ed64494c24dfcc3dd6ae
    - path: docs/USAGE.md
      sha256: fff38f9458c8a900aa35f9d0fe28ff91292e70dec35945e1e3369fcfcf14cfc4
    - path: docs/adr/ADR-006-target-config-and-component-boundary.md
      sha256: 1a19c0783b062b57574047637b4ad81ef519fae6abfa4e196c297fd6730286ed
    - path: docs/architecture/ARCH-001-evalkit-v1.md
      sha256: 606ba6e6da8e783105b85a88da08b8225a52f62d679d152d38e8cde989083be9
    - path: evalkit/README.md
      sha256: 0b7d9072b2e3fb288e3b3c76d39a7f1c10876ca7dae8143cabca082ff1b11754
    - path: evalkit/__init__.py
      sha256: ed6b825fdc301e8dde589cb8b901be3a7b5d2fd702889a43e4c13e7bf416fce3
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
    - path: evalkit/tests/contract/test_cli_target_resolution_matrix.py
      sha256: d92beb026de370a436a434a154307ec03aa628d496cfab908789bd433828008b
    - path: evalkit/tests/contract/test_target_component_contract.py
      sha256: 8950967ce21d49e27d989f82a2c5617f25dd9a469c054d93c418055717a9fe9c
    - path: evalkit/tests/e2e/test_target_plugin_cli_e2e.py
      sha256: d72ec524fda99bf59f2bd974a0ab2e14f3bfdbfe48864f16a76ce3f87711ab78
  digest: 0630dfda0213b30e734293453ce3a723403c7db74e1e8b8048fb6d6e91bccf36
summary: "96 tests passed (confirmed with non-quiet run '.venv/bin/python -m pytest evalkit/tests/ --disable-warnings': 96 passed, 4 warnings in 5.39s); exit 0. Covers resolve_component registry ownership and runner re-export, call_target_builder protocol positive/negative cases, @target locked-vs-runtime config semantics, 15-case CLI target resolution precedence matrix, and benchmark locked-target conflict e2e; core AST purity gate stays green."
```
