# EVIDENCE-018 — V1 completion verification

Protocol: v2
Related: TASK-008
This record is agent-produced; validity remains `unknown` until independent verification/approval. `result` compares the observed exit code with the declared expectation.

## EVIDENCE-018 — Full contract and e2e suite

```yaml
schema_version: 1
id: EVIDENCE-018
run_id: RUN-018
task_id: TASK-008
changeset_id: null
target_entities: [SPEC-001, ARCH-001, ADR-002]
checker: pytest
checker_version: 9.0.2
command: [".venv/bin/python", "-m", "pytest", "-q", "evalkit/tests/"]
cwd: .
started_at: 2026-12-20T16:14:24Z
finished_at: 2026-12-20T16:14:26Z
exit_code: 0
expected_exit_code: 0
termination_reason: null
result: passed
validity: unknown
input_manifest:
    - path: evalkit/__init__.py
      sha256: 0c84c46017c15d39509f7c7967ca7df13801ed3a017bf1ed2c25ebecb8999d0f
    - path: evalkit/cli/__init__.py
      sha256: 816adf6a05eb204790fb19ed81c1ad899a6ef88c95a3dd4f9c62acc941affdeb
    - path: evalkit/cli/main.py
      sha256: d2c577a33ac0b9f01befd36c1169a0413af4639f9d39fb64ddaf955966b818a8
    - path: evalkit/core/__init__.py
      sha256: 014296c9e5724f8aa1244f871fcb6cc6da75dfb03cbeec84c6eb259edbb069b2
    - path: evalkit/core/benchmark.py
      sha256: f1025590fd4b8db1da72a66734eddc852ca87dc1ecbe5ff835e9f4f8c51faac2
    - path: evalkit/core/contracts.py
      sha256: 86acae4721a50aa2f240f2337d985593c5239b3356dfeaf30d6c3c96d4aa7c83
    - path: evalkit/core/decorators.py
      sha256: b7b072e1e92a40ba7a1846d8d7ea75eaf6524a7124b6a97119086dae8731e0dc
    - path: evalkit/core/errors.py
      sha256: 14d75a4b03ec869c402e14987a56523a55fabb9b28df34e13831346d3f48414e
    - path: evalkit/core/hashing.py
      sha256: 2a67c6cebebe4e1c43011ad2d44e32bca578e3a1111080c6f3ccd8ca759731c8
    - path: evalkit/core/ledger.py
      sha256: 78cb45fbd3e8edf7cd8fb91ab305b5d5cddc8d9a4d372b8cb7e5a73a06e9e4b2
    - path: evalkit/core/registry.py
      sha256: 0bfff0f3aaa08135313487b59c197241c6cf99b822ebf419918add04364eb300
    - path: evalkit/core/report.py
      sha256: 79a3a116514eae6a2744cd6d92053aebaf677ac138d4caf5529601d6b39f0400
    - path: evalkit/core/runner.py
      sha256: 679162aa1cf55d63738071f8fb2f9ef3834d0cc5385c6ce548a297afc9e25d37
    - path: evalkit/plugins/__init__.py
      sha256: 78c4b080f1ae2f9dc8c6145b46688333aef1c86c280992272d29ac4e6cf7ad2f
    - path: evalkit/plugins/ie/__init__.py
      sha256: ef220f2265f247f1613292c5e3932e8460d412c3c967584a2255467ca537482d
    - path: evalkit/plugins/ie/components.py
      sha256: af34a5879e758dc2eb9906b8bca75741b7a07ac458378b1bc311e1b7ad2c0b3f
    - path: evalkit/plugins/ie/metrics.py
      sha256: 1a2011029a996e08a9d1cd6cc63375effa2c9999be762b4fe3dd993eb06df4e3
    - path: evalkit/plugins/ie/normalization.py
      sha256: a05b6b43278b1510ba887487b0eb58aeb297ff43781c514e9d3be5593ef9a7be
    - path: evalkit/plugins/ie/schema.py
      sha256: e121cca09e4b93695d1663c402d5dcaa8df955e74644c6526b69c41f071571e7
    - path: evalkit/plugins/rag_qa/__init__.py
      sha256: c1b13dbd2b9d6f992653bf573c28e71b42fe41b6b073846af0414c0c0b2f826b
    - path: evalkit/plugins/rag_qa/components.py
      sha256: 003a6f736e896ffaf36109f544646d703af4c24010e590e9cd91a653fec3ca18
    - path: evalkit/plugins/rag_qa/judges.py
      sha256: c01264493df0a3bac023bea298de545b0c3539d9ced02febcaba698e01c5a683
    - path: evalkit/plugins/rag_qa/metrics.py
      sha256: db95c7f8115c1c759434b6155ebf5837d51cf289c81fb07b96895e3782703bd0
    - path: evalkit/plugins/rag_qa/schema.py
      sha256: d7f217eed5c2e842a18b0dfa1ece61cce01986eb974f30fc3193cb8fbf1e895c
    - path: evalkit/pyproject.toml
      sha256: 8737bba1f69aacd22989b9937c888fef8b72e5638ed3c6437d89fda56a095223
    - path: evalkit/runtime_slurm/__init__.py
      sha256: 387438556044e5df832c1ef0ab2ce0a85de5d17e63a227c7a1b884e91556b161
    - path: evalkit/runtime_slurm/client.py
      sha256: 1d309942f3d86ef7056a6a56b3bbbdd04b4fec39ac2a43525dc156d4195168b7
    - path: evalkit/runtime_slurm/config.py
      sha256: 245bdecbd26b8c783fe6b07198c158c958f2c59b1873810a9cad92c81952d9d9
    - path: evalkit/runtime_slurm/runner.py
      sha256: 8b1f9b0437ee9c23a4a9e9450cc9b704ce00a3f16d6c1562d56087bc88c4ec5a
    - path: evalkit/runtime_slurm/script.py
      sha256: e94840c21740aa33f89f5862282ee95131e13e2355cb7b2a19d285211f626759
    - path: evalkit/tests/contract/test_architecture_gates.py
      sha256: c38d71295aa5bdff79536c5f7c97733e25248eaebf3020ddfcd04dd335d823f2
    - path: evalkit/tests/contract/test_pr2_runner_ledger.py
      sha256: 4d5bc8a81c0b3540672e874b44e84319b58a7eff088fd239bc1168cec102bd2f
    - path: evalkit/tests/contract/test_pr4_slurm_runner.py
      sha256: 678d9ca0574a524ef55a7a86b42c0d6b99bbfa0eb9d35b86941135ea39e9d05c
    - path: evalkit/tests/contract/test_v1_completion_contract.py
      sha256: 2667ed916c50280296dc39c4e6262c68b9226e718cbabcfdf66ed941e9945753
    - path: evalkit/tests/e2e/test_pr3_plugins_e2e.py
      sha256: 7e954209fe228121224522e7bccd83de60538dc5a7cb158cfb948f9b591b119e
    - path: evalkit/tests/e2e/test_pr5_cli_e2e.py
      sha256: 9fa3c4d36cfe1e700cd341bcdc688f6dd8a69dd31972ebd7b1cbcb8e9ec0907c
    - path: evalkit/tests/e2e/test_v1_completion_e2e.py
      sha256: 16695cad17f081a75cd6145bec3ab88ecffe521f8fadfde30825d596dfd4171f
  digest: 476b412c4433d84d0640a37b48111ba7059e62ca812712b02a1f564f1193506b
artifacts: []
environment:
  os: linux
  arch: x86_64
  python: 3.14.4
  pydantic: 2.14.4
  pytest: 9.0.2
  pyyaml: 6.0.3
  git: 2.53.0
  client: dsh 0.3.0-rc.4
  note: 15 PR-1 gates + 9 PR-2 gates + 5 PR-3 e2e + 6 PR-4 + 6 PR-5 CLI e2e + 6 V1 completion contract + 2 V1 completion e2e = 49 passed; exit 0; two inherited fork DeprecationWarnings in PR-2 test
provenance:
  commit: 79651f66b66db406f1bc2f72bb08d7aae910f140
  worktree_digest: 284bfbe47530fe8de8b27b61cdd70b71ec32c8002dd9facde583ce61e379c255
  host: linux/x86_64
  client: dsh 0.3.0-rc.4
```

## EVIDENCE-019 — Docs links, paths, and ID check

```yaml
schema_version: 1
id: EVIDENCE-019
run_id: RUN-019
task_id: TASK-008
changeset_id: null
target_entities: [SPEC-001, ARCH-001, ADR-002]
checker: check-docs-links.py
checker_version: unknown
command: ["python3", "/home/yangzs/.agents/skills/btae-coding-agent/scripts/check-docs-links.py", "--root", ".", "--check-ids", "AGENTS.md", "SPEC.md", "README.md", "docs"]
cwd: .
started_at: 2026-12-20T16:15:34Z
finished_at: 2026-12-20T16:15:34Z
exit_code: 0
expected_exit_code: 0
termination_reason: null
result: passed
validity: unknown
input_manifest:
    - path: AGENTS.md
      sha256: 26922a4c8fd085ee2b7fc950b2bb828b91a0188593726973a94b618adaf045bc
    - path: README.md
      sha256: 96cba0095123a86973a14485d12d02ddbca276f4b92eec6d1b7e8dea304d8e6f
    - path: SPEC.md
      sha256: 86ce2281181291b9d3ab5c49a1096756b16e0862ea80f3ae18566712ac6be1e8
    - path: docs/USAGE.md
      sha256: 3c07eba58d82868a9ec2543c80db9ec6c28c2adf3d784178989f6db79958cefe
    - path: docs/adr/ADR-001-core-contracts.md
      sha256: db790d2262f15a7bdcdd09bc12af3599535df3964ce08108063030c150974aaf
    - path: docs/adr/ADR-002-v1-completion-contracts.md
      sha256: a430bf1d7a5f669b64cc3cca51dd66e99c61458b1281c7e78b7eafbb7ddf9e6c
    - path: docs/architecture/ARCH-001-evalkit-v1.md
      sha256: 3125831211f2a2b86d736eb5bb8c0b04f4b035e681f74727a5d96faa52f1520b
    - path: docs/evidence/EVIDENCE-001-bootstrap.md
      sha256: f0553889ad29e3f92289524e056b7325428a30e5d1c8c4225a20d8accd621494
    - path: docs/evidence/EVIDENCE-003-pr1-core.md
      sha256: 926c998395825922933bb69414de3d1ab9dfd7a603e27791acf382e4ad3469c6
    - path: docs/evidence/EVIDENCE-005-pr2-runner-ledger.md
      sha256: 7936c6af6c7de6df6c7c52abac007c5da8583d14963908c03cddfea48a2b62dd
    - path: docs/evidence/EVIDENCE-007-pr3-plugins.md
      sha256: e8745c17a368daa00269c7c1d452e61748ec8ec71e1c754b31c6bf24dfd5835c
    - path: docs/evidence/EVIDENCE-010-pr4-slurm.md
      sha256: ae784586a9b17b65889538f15b51fbeb496ed3cfe614237bbfac0faf4103e081
    - path: docs/evidence/EVIDENCE-013-pr5-cli.md
      sha256: 49564f22223088d9df4a9262bdd6a188f60a78dd338191aab3bc74b11ef22d11
    - path: docs/evidence/EVIDENCE-016-usage-docs.md
      sha256: 0fc1e7943e08bb6018d77d709544a9259e0e78e782dde8691b195b381fcfbaf3
    - path: docs/tasks/TASK-001-bootstrap.md
      sha256: aae3529dd67fd3c83ff21a230af15ca3a4b322a8dc5c0c62d1c2f09f33a4a28d
    - path: docs/tasks/TASK-002-pr1-core.md
      sha256: 0d4a3ffebd8a9f17c8aa146e6d9c47731ed15a2700f371723bf36a3b95bebee9
    - path: docs/tasks/TASK-003-pr2-runner-ledger.md
      sha256: 7eed728e2431690b26134301bc4d7af33f175023f281e66f7da0e23d5b14a55c
    - path: docs/tasks/TASK-004-pr3-plugins.md
      sha256: cc8a7d6a11b52090b46d2fa47c6046423692a1a9acd79b9b68022d3e4facf660
    - path: docs/tasks/TASK-005-pr4-slurm.md
      sha256: 9720ca850e9aef5ccd39696943cfb8c3d1aa36dcc1f6cdaf7ef1636ece8931ec
    - path: docs/tasks/TASK-006-pr5-cli.md
      sha256: fc4a5abf8082155d372e736fea9276f1cd755584b2ac9090222096b0babc138d
    - path: docs/tasks/TASK-007-usage-docs.md
      sha256: d9f74c8a024d5c408daa48f39608df3a637716cce0f949656a5cb901d0561ddc
  digest: 7a78d58b13b22377bfcd8660983a766076a80c3fcb53246d44c5a7e102ee9d82
artifacts: []
environment:
  os: linux
  arch: x86_64
  python: 3.14.4
  git: 2.53.0
  client: dsh 0.3.0-rc.4
  note: docs-only check; checked 23 file(s) ok; TASK-008 and this evidence record are excluded from manifests per protocol, but are still scanned for links/IDs
provenance:
  commit: 79651f66b66db406f1bc2f72bb08d7aae910f140
  worktree_digest: 284bfbe47530fe8de8b27b61cdd70b71ec32c8002dd9facde583ce61e379c255
  host: linux/x86_64
  client: dsh 0.3.0-rc.4
```

## EVIDENCE-020 — Git whitespace check

```yaml
schema_version: 1
id: EVIDENCE-020
run_id: RUN-020
task_id: TASK-008
changeset_id: null
target_entities: [SPEC-001, ARCH-001, ADR-002]
checker: git-diff-check
checker_version: 2.53.0
command: ["git", "diff", "--check"]
cwd: .
started_at: 2026-12-20T16:15:34Z
finished_at: 2026-12-20T16:15:34Z
exit_code: 0
expected_exit_code: 0
termination_reason: null
result: passed
validity: unknown
input_manifest:
    - path: AGENTS.md
      sha256: 26922a4c8fd085ee2b7fc950b2bb828b91a0188593726973a94b618adaf045bc
    - path: README.md
      sha256: 96cba0095123a86973a14485d12d02ddbca276f4b92eec6d1b7e8dea304d8e6f
    - path: SPEC.md
      sha256: 86ce2281181291b9d3ab5c49a1096756b16e0862ea80f3ae18566712ac6be1e8
    - path: docs/USAGE.md
      sha256: 3c07eba58d82868a9ec2543c80db9ec6c28c2adf3d784178989f6db79958cefe
    - path: docs/adr/ADR-001-core-contracts.md
      sha256: db790d2262f15a7bdcdd09bc12af3599535df3964ce08108063030c150974aaf
    - path: docs/adr/ADR-002-v1-completion-contracts.md
      sha256: a430bf1d7a5f669b64cc3cca51dd66e99c61458b1281c7e78b7eafbb7ddf9e6c
    - path: docs/architecture/ARCH-001-evalkit-v1.md
      sha256: 3125831211f2a2b86d736eb5bb8c0b04f4b035e681f74727a5d96faa52f1520b
    - path: docs/evidence/EVIDENCE-001-bootstrap.md
      sha256: f0553889ad29e3f92289524e056b7325428a30e5d1c8c4225a20d8accd621494
    - path: docs/evidence/EVIDENCE-003-pr1-core.md
      sha256: 926c998395825922933bb69414de3d1ab9dfd7a603e27791acf382e4ad3469c6
    - path: docs/evidence/EVIDENCE-005-pr2-runner-ledger.md
      sha256: 7936c6af6c7de6df6c7c52abac007c5da8583d14963908c03cddfea48a2b62dd
    - path: docs/evidence/EVIDENCE-007-pr3-plugins.md
      sha256: e8745c17a368daa00269c7c1d452e61748ec8ec71e1c754b31c6bf24dfd5835c
    - path: docs/evidence/EVIDENCE-010-pr4-slurm.md
      sha256: ae784586a9b17b65889538f15b51fbeb496ed3cfe614237bbfac0faf4103e081
    - path: docs/evidence/EVIDENCE-013-pr5-cli.md
      sha256: 49564f22223088d9df4a9262bdd6a188f60a78dd338191aab3bc74b11ef22d11
    - path: docs/evidence/EVIDENCE-016-usage-docs.md
      sha256: 0fc1e7943e08bb6018d77d709544a9259e0e78e782dde8691b195b381fcfbaf3
    - path: docs/tasks/TASK-001-bootstrap.md
      sha256: aae3529dd67fd3c83ff21a230af15ca3a4b322a8dc5c0c62d1c2f09f33a4a28d
    - path: docs/tasks/TASK-002-pr1-core.md
      sha256: 0d4a3ffebd8a9f17c8aa146e6d9c47731ed15a2700f371723bf36a3b95bebee9
    - path: docs/tasks/TASK-003-pr2-runner-ledger.md
      sha256: 7eed728e2431690b26134301bc4d7af33f175023f281e66f7da0e23d5b14a55c
    - path: docs/tasks/TASK-004-pr3-plugins.md
      sha256: cc8a7d6a11b52090b46d2fa47c6046423692a1a9acd79b9b68022d3e4facf660
    - path: docs/tasks/TASK-005-pr4-slurm.md
      sha256: 9720ca850e9aef5ccd39696943cfb8c3d1aa36dcc1f6cdaf7ef1636ece8931ec
    - path: docs/tasks/TASK-006-pr5-cli.md
      sha256: fc4a5abf8082155d372e736fea9276f1cd755584b2ac9090222096b0babc138d
    - path: docs/tasks/TASK-007-usage-docs.md
      sha256: d9f74c8a024d5c408daa48f39608df3a637716cce0f949656a5cb901d0561ddc
    - path: evalkit/__init__.py
      sha256: 0c84c46017c15d39509f7c7967ca7df13801ed3a017bf1ed2c25ebecb8999d0f
    - path: evalkit/cli/__init__.py
      sha256: 816adf6a05eb204790fb19ed81c1ad899a6ef88c95a3dd4f9c62acc941affdeb
    - path: evalkit/cli/main.py
      sha256: d2c577a33ac0b9f01befd36c1169a0413af4639f9d39fb64ddaf955966b818a8
    - path: evalkit/core/__init__.py
      sha256: 014296c9e5724f8aa1244f871fcb6cc6da75dfb03cbeec84c6eb259edbb069b2
    - path: evalkit/core/benchmark.py
      sha256: f1025590fd4b8db1da72a66734eddc852ca87dc1ecbe5ff835e9f4f8c51faac2
    - path: evalkit/core/contracts.py
      sha256: 86acae4721a50aa2f240f2337d985593c5239b3356dfeaf30d6c3c96d4aa7c83
    - path: evalkit/core/decorators.py
      sha256: b7b072e1e92a40ba7a1846d8d7ea75eaf6524a7124b6a97119086dae8731e0dc
    - path: evalkit/core/errors.py
      sha256: 14d75a4b03ec869c402e14987a56523a55fabb9b28df34e13831346d3f48414e
    - path: evalkit/core/hashing.py
      sha256: 2a67c6cebebe4e1c43011ad2d44e32bca578e3a1111080c6f3ccd8ca759731c8
    - path: evalkit/core/ledger.py
      sha256: 78cb45fbd3e8edf7cd8fb91ab305b5d5cddc8d9a4d372b8cb7e5a73a06e9e4b2
    - path: evalkit/core/registry.py
      sha256: 0bfff0f3aaa08135313487b59c197241c6cf99b822ebf419918add04364eb300
    - path: evalkit/core/report.py
      sha256: 79a3a116514eae6a2744cd6d92053aebaf677ac138d4caf5529601d6b39f0400
    - path: evalkit/core/runner.py
      sha256: 679162aa1cf55d63738071f8fb2f9ef3834d0cc5385c6ce548a297afc9e25d37
    - path: evalkit/plugins/__init__.py
      sha256: 78c4b080f1ae2f9dc8c6145b46688333aef1c86c280992272d29ac4e6cf7ad2f
    - path: evalkit/plugins/ie/__init__.py
      sha256: ef220f2265f247f1613292c5e3932e8460d412c3c967584a2255467ca537482d
    - path: evalkit/plugins/ie/components.py
      sha256: af34a5879e758dc2eb9906b8bca75741b7a07ac458378b1bc311e1b7ad2c0b3f
    - path: evalkit/plugins/ie/metrics.py
      sha256: 1a2011029a996e08a9d1cd6cc63375effa2c9999be762b4fe3dd993eb06df4e3
    - path: evalkit/plugins/ie/normalization.py
      sha256: a05b6b43278b1510ba887487b0eb58aeb297ff43781c514e9d3be5593ef9a7be
    - path: evalkit/plugins/ie/schema.py
      sha256: e121cca09e4b93695d1663c402d5dcaa8df955e74644c6526b69c41f071571e7
    - path: evalkit/plugins/rag_qa/__init__.py
      sha256: c1b13dbd2b9d6f992653bf573c28e71b42fe41b6b073846af0414c0c0b2f826b
    - path: evalkit/plugins/rag_qa/components.py
      sha256: 003a6f736e896ffaf36109f544646d703af4c24010e590e9cd91a653fec3ca18
    - path: evalkit/plugins/rag_qa/judges.py
      sha256: c01264493df0a3bac023bea298de545b0c3539d9ced02febcaba698e01c5a683
    - path: evalkit/plugins/rag_qa/metrics.py
      sha256: db95c7f8115c1c759434b6155ebf5837d51cf289c81fb07b96895e3782703bd0
    - path: evalkit/plugins/rag_qa/schema.py
      sha256: d7f217eed5c2e842a18b0dfa1ece61cce01986eb974f30fc3193cb8fbf1e895c
    - path: evalkit/pyproject.toml
      sha256: 8737bba1f69aacd22989b9937c888fef8b72e5638ed3c6437d89fda56a095223
    - path: evalkit/runtime_slurm/__init__.py
      sha256: 387438556044e5df832c1ef0ab2ce0a85de5d17e63a227c7a1b884e91556b161
    - path: evalkit/runtime_slurm/client.py
      sha256: 1d309942f3d86ef7056a6a56b3bbbdd04b4fec39ac2a43525dc156d4195168b7
    - path: evalkit/runtime_slurm/config.py
      sha256: 245bdecbd26b8c783fe6b07198c158c958f2c59b1873810a9cad92c81952d9d9
    - path: evalkit/runtime_slurm/runner.py
      sha256: 8b1f9b0437ee9c23a4a9e9450cc9b704ce00a3f16d6c1562d56087bc88c4ec5a
    - path: evalkit/runtime_slurm/script.py
      sha256: e94840c21740aa33f89f5862282ee95131e13e2355cb7b2a19d285211f626759
    - path: evalkit/tests/contract/test_architecture_gates.py
      sha256: c38d71295aa5bdff79536c5f7c97733e25248eaebf3020ddfcd04dd335d823f2
    - path: evalkit/tests/contract/test_pr2_runner_ledger.py
      sha256: 4d5bc8a81c0b3540672e874b44e84319b58a7eff088fd239bc1168cec102bd2f
    - path: evalkit/tests/contract/test_pr4_slurm_runner.py
      sha256: 678d9ca0574a524ef55a7a86b42c0d6b99bbfa0eb9d35b86941135ea39e9d05c
    - path: evalkit/tests/contract/test_v1_completion_contract.py
      sha256: 2667ed916c50280296dc39c4e6262c68b9226e718cbabcfdf66ed941e9945753
    - path: evalkit/tests/e2e/test_pr3_plugins_e2e.py
      sha256: 7e954209fe228121224522e7bccd83de60538dc5a7cb158cfb948f9b591b119e
    - path: evalkit/tests/e2e/test_pr5_cli_e2e.py
      sha256: 9fa3c4d36cfe1e700cd341bcdc688f6dd8a69dd31972ebd7b1cbcb8e9ec0907c
    - path: evalkit/tests/e2e/test_v1_completion_e2e.py
      sha256: 16695cad17f081a75cd6145bec3ab88ecffe521f8fadfde30825d596dfd4171f
  digest: 27ed7a560bd5943360ff42c8c02293d50de3965ccd65ea2e36599f20ccc7a00c
artifacts: []
environment:
  os: linux
  arch: x86_64
  python: 3.14.4
  git: 2.53.0
  client: dsh 0.3.0-rc.4
  note: whitespace check; new untracked implementation/test/docs files were additionally scanned for trailing whitespace (clean)
provenance:
  commit: 79651f66b66db406f1bc2f72bb08d7aae910f140
  worktree_digest: 284bfbe47530fe8de8b27b61cdd70b71ec32c8002dd9facde583ce61e379c255
  host: linux/x86_64
  client: dsh 0.3.0-rc.4
```

## Interpretation

- `EVIDENCE-018` records the full 49-test gate run covering PR-1 to PR-5 plus V1 completion contract and e2e suites (YAML/JSON benchmarks, preflight strict validation, Report aggregation/missing policies, statistical intervals, execution usage/latency propagation, RAG latency/token metrics, CLI benchmark/re-eval/verify).
- `EVIDENCE-019` validates every Markdown link, backticked repository path, and BTAE ID reference across the authority document set, including ADR-002, TASK-008, and this evidence record.
- `EVIDENCE-020` records the whitespace check required by the owner verification rules.
- Manifest entries cover independent code/test/contract inputs; TASK-008 and this evidence record are excluded from their own manifests per protocol.
