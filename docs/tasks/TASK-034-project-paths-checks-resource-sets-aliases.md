# TASK-034 — Project migration paths, validation, resource sets, content locks, and aliases

Owner: repository owner
Protocol: v2
Type: feature
Tier: T3
Tooling: repo-native (client=dsh-pi, date=2026-12-26)
Risk: medium
Design status: draft (approval by: repository owner feedback in session; formal approval pending)
Implementation: implemented
Verification: passed
Evidence: EVIDENCE-086, EVIDENCE-087, EVIDENCE-088, EVIDENCE-089, EVIDENCE-090, EVIDENCE-091
Supersedes: none
Superseded by: none

## Objective

Address the project-migration and existing-repository feedback batch against
evalkit-core: cover scaffold data/report directories in `.gitignore`, add
`evalkit validate --project`/`doctor`/`paths`/`migrate`, expose project path
context and YAML interpolation, support directory resource sets and dataset
content locking in locked benchmarks, batch/project-aware locking, and
component aliases for historical `ArtifactRef` resolution.

## Acceptance conditions

- AC-1: `evalkit init` emits `.gitignore` rules covering
  `<project>/datasets/{raw,processed,golden,manifests}` and `reports` while preserving
  tracked README/.gitkeep/sample/template files, adds `<project>/datasets/README.md`,
  and supports `--dry-run` and `--adopt-existing` without overwriting existing
  files.
- AC-2: `evalkit validate --project` and `evalkit doctor` emit machine-readable
  `status`/`diagnostics`/`summary` JSON checking layout, manifest/config paths,
  component resolution, dataset content digest, legacy/duplicate directories,
  external paths/symlinks, `.gitignore` coverage, and benchmark consistency;
  `--strict` fails on warnings and `--output` writes the JSON payload.
- AC-3: `evalkit.paths` / `evalkit.core.paths` expose project root,
  datasets/reports/outputs roots, `ProjectPaths`, and `project_context`;
  `load_project` interpolates `${PROJECT_ROOT}`/`${DATASETS_ROOT}`/
  `${REPORTS_ROOT}`/`${OUTPUTS_ROOT}` and related variables; dataset/target
  factories receive explicit `project_root`/`context` parameters.
- AC-4: `evalkit paths` reports root responsibilities; `evalkit migrate`
  supports dry-run/apply migration plans with conflict checks and auto-suggested
  legacy `<project>/data/`/`<project>/gold/`/`<project>/archive/` mappings.
- AC-5: `ResourceRef.files`/`ResourceFile`/`build_resource_set` support directory
  resource sets with per-file and aggregate digest verification; `evalkit lock`
  builds resource sets for directory resource paths; tampering fails closed.
- AC-6: `BenchmarkSpec.dataset_content_digest` can be locked with
  `evalkit lock --content` and is recomputed/verified by `lock --check`,
  `validate --benchmark`, `run_benchmark`, and strict runs; data changes are
  detected.
- AC-7: `evalkit lock` supports batch benchmark paths/directories, accepts
  `--project` defaults, injects project `judge_config`, and component decorators
  support `aliases=` with deprecated `ArtifactRef` resolution and digest
  verification.
- AC-8: Contract/e2e tests cover each path (including negative controls); docs
  checker, full test suite, build/twine, secrets scan, and whitespace checks
  pass and are recorded.

## Scope

- Target entities: `TASK-034`, `ADR-011`, `SPEC-001`
- ChangeSet: n/a (EPE CLI not installed)
- Write scope: `evalkit/core/paths.py`, `evalkit/core/project_checks.py`,
  `evalkit/paths.py`, `evalkit/core/{__init__,benchmark,contracts,decorators,discovery,factories,hashing,ledger,project,registry,resources,targets}.py`,
  `evalkit/cli/{init_templates,main}.py`, `evalkit/__init__.py`,
  `evalkit/pyproject.toml`,
  `evalkit/tests/contract/{test_project_config_contract,test_project_feedback_contract}.py`,
  `evalkit/tests/e2e/{test_init_cli_e2e,test_project_feedback_cli_e2e}.py`,
  `SPEC.md`, `README.md`, `CHANGELOG.md`, `docs/USAGE.md`,
  `docs/architecture/ARCH-001-evalkit-v1.md`, `AGENTS.md`,
  `docs/adr/ADR-011-project-paths-checks-resource-sets-aliases.md`,
  `docs/tasks/TASK-034-project-paths-checks-resource-sets-aliases.md`,
  `docs/evidence/` records EVIDENCE-086 through EVIDENCE-091
- Protected paths: `LICENSE`, `.gitignore`, `.github/workflows/**` (not modified)
- Dependencies: none added

## Verification

| Check | Command | Result | Evidence |
| --- | --- | --- | --- |
| Project feedback contract tests | `.venv/bin/python -m pytest -q evalkit/tests/contract/test_project_feedback_contract.py evalkit/tests/contract/test_project_config_contract.py` | passed | EVIDENCE-086 |
| Project feedback CLI e2e tests | `.venv/bin/python -m pytest -q evalkit/tests/e2e/test_project_feedback_cli_e2e.py evalkit/tests/e2e/test_init_cli_e2e.py` | passed | EVIDENCE-087 |
| Full suite | `.venv/bin/python -m pytest -q evalkit/tests/` | passed | EVIDENCE-088 |
| Docs checker | `python3 scripts/check-docs-links.py --root . --check-ids AGENTS.md SPEC.md README.md docs` | passed | EVIDENCE-089 |
| Build/twine | `.venv/bin/python -m build --outdir evalkit/dist evalkit && .venv/bin/python -m twine check evalkit/dist/evalkit_core-1.2.5-py3-none-any.whl evalkit/dist/evalkit_core-1.2.5.tar.gz` | passed | EVIDENCE-090 |
| Scan/whitespace | `python3 scripts/secrets-scan.py --worktree && git diff --check` | passed | EVIDENCE-091 |
