# EVIDENCE-074 — 1.2.3 feedback contract tests

Protocol: v2
Related: TASK-029, TASK-030, TASK-031, TASK-032
This record is agent-produced; validity remains `unknown` until independent verification/approval.

## EVIDENCE-074 — 1.2.3 feedback contract tests

```yaml
schema_version: 1
id: EVIDENCE-074
run_id: RUN-074
task_id: TASK-029
changeset_id: null
target_entities: [TASK-029, TASK-030, TASK-031, TASK-032]
checker: pytest
checker_version: 9.0.2
command: [".venv/bin/python", "-m", "pytest", "-q", "evalkit/tests/contract/test_v1_3_feedback_contract.py"]
cwd: .
started_at: 2026-12-22T16:11:14Z
finished_at: 2026-12-22T16:11:20Z
exit_code: 0
expected_exit_code: 0
termination_reason: null
result: passed
validity: unknown
input_manifest:
  entries:
    - path: AGENTS.md
      sha256: 3a07a59c04dddc672a436ae90b67d009d1fd8c327b2eb644f48a70eadcc53153
    - path: CHANGELOG.md
      sha256: acff1fe5c206c6e028d27c6660ddce7ede5736a67901918c815d2db07ac936cd
    - path: README.md
      sha256: bac693e83f48855cf9a835ca7fc132c91649a9fc4a8f05d2c9e6854f5f6706c3
    - path: SPEC.md
      sha256: 054426dffb7ca558e6ab562b7930ab796267f28cd8ebbe74ee88ba99b2e00fab
    - path: docs/USAGE.md
      sha256: 7dceb444f067a31de9f766ae06931f0b82983caf1808f1287a8d636256f9224c
    - path: docs/adr/ADR-009-feedback-batch-targets-stats-plans.md
      sha256: 8c1b26958ba267db2ef29b2975b2216e038d182e165373eb260a3adeae073b65
    - path: docs/architecture/ARCH-001-evalkit-v1.md
      sha256: dee95d8d491f2af071e4d8aec171c85c7568b73a17c13add8ac8f52b7d9ea301
    - path: evalkit/__init__.py
      sha256: b2cfea8e71b9324fc37cec276ee7b8b53f7ed7b1e30e1bdb7074804285c7a40d
    - path: evalkit/cli/init_templates.py
      sha256: a08eb5ebeeef59e506c9dfd0d6ceac483a483888bedcd7986e90ac4e359dd4b3
    - path: evalkit/cli/main.py
      sha256: fd7d4609367863e98b8d7a7cdba19446d472c5c8676665aaf8c343ed51e8330d
    - path: evalkit/core/__init__.py
      sha256: 5aa6c88110337f9b54ac778324b6ece46250eadeb4abafb979f3b7c2cbdd1300
    - path: evalkit/core/benchmark.py
      sha256: 4f0203410385a9a78629df398a6bd4a29f1a6d9f0d4560fc36ea293f5f9551fa
    - path: evalkit/core/contracts.py
      sha256: 48955a7d31b38eb63578da82c525d9a3d98c12d767fa75a0bd881ef8ddc35189
    - path: evalkit/core/discovery.py
      sha256: 0e306965a12c87b8c3b10fe96ab54752e625cbfd0800c6b08b3577849629d942
    - path: evalkit/core/ledger.py
      sha256: 05ff97712b315d633bf11159103934b073033181b2605817fc5ebea8f02b9305
    - path: evalkit/core/plan.py
      sha256: c4f00f5515a73475d8264b44df7cbdcb87b3c76a038ee6a5760227eb90a06d3a
    - path: evalkit/core/stats.py
      sha256: f5af36c07192938b27f077fba94128a3fb4639a1a7a179ba701c6ab266ccc9ad
    - path: evalkit/pyproject.toml
      sha256: 0fb089be1e9926c2da4840f5698d97be9ce8a70891baf92669eb609b492bfed8
    - path: evalkit/tests/contract/test_resource_components_contract.py
      sha256: 382a64337c95e4d6c9f971f792387f219393dcd7c17134ef057df749c0cc6b57
    - path: evalkit/tests/contract/test_v1_3_feedback_contract.py
      sha256: c1709992719ad312b477c0ccedf2964ddb64e1968b42428d7e8f8d1ae55c162b
    - path: evalkit/tests/e2e/test_v1_3_cli_e2e.py
      sha256: 5a2f171e6d725cb405589d338fcf1d4fa15a7e22cb45e428215bf251fc782a92
  digest: fe64d7cefe62ece8b4f4506f36ed406bc1cc260fbef97860b51c38b99a4fa3e3
summary: "8 tests passed; exit 0. Covers target auto-resolution/preflight, stats primitives, missing pairs/fingerprint mismatch, family Holm/BH correction, manifest metadata/reuse/prune diagnostics, plan loading/matrix expansion, and register_components built-in test record."
```
