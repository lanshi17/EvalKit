# TASK-028 — Lean src-layout project scaffold for `evalkit init`

Owner: repository owner
Protocol: v2
Type: feature
Tier: T2
Tooling: repo-native (client=dsh-pi, date=2026-12-22)
Risk: low
Design status: draft (approval by: repository owner request in session; formal approval pending)
Implementation: implemented
Verification: passed
Evidence: EVIDENCE-069, EVIDENCE-070, EVIDENCE-071, EVIDENCE-072, EVIDENCE-073
Supersedes: none
Superseded by: none

## Objective

Extend `evalkit init` with a lean project scaffold: keep the decoupled
configs, move the example plugin code under a `src/<package>/` package, add
the minimal packaging/test files, and include compatible project data/report
directories without mirroring a large domain repository code tree.

## Acceptance conditions

- AC-1: `evalkit init [path] [--name NAME] [--force]` creates
  `<project>/pyproject.toml`, `<project>/evalkit.yaml`, `<project>/README.md`,
  `<project>/.gitignore`, `<project>/configs/{data,target,runtime,scoring}.yaml`,
  `<project>/src/<package>/{__init__.py,example.py}`,
  `<project>/datasets/{raw,processed,golden,manifests}` (with
  `<project>/datasets/processed/samples.jsonl` and `.gitkeep` placeholders),
  `<project>/reports/` (`<project>/reports/.gitkeep`,
  `<project>/reports/templates/.gitkeep`),
  `<project>/outputs/.gitkeep`, `<project>/docs/index.md`,
  `<project>/scripts/README.md`, and `<project>/tests/test_project.py`;
  existing files remain protected without `--force` and non-file conflicts fail
  closed.
- AC-2: the generated `pyproject.toml` carries the normalized project name,
  `evalkit-core>=1.2.1,<2` dependency, `src` package layout,
  `evalkit.components` entry point, and pytest `pythonpath`/`testpaths`; the
  generated `<project>/tests/test_project.py` passes inside the initialized
  project.
- AC-3: repository docs describe the lean layout and its smoke test, and the
  full suite, docs checker, build/twine check, and secrets/whitespace checks
  are green.

## Scope

- Target entities: `TASK-028`, `SPEC-001`
- ChangeSet: n/a
- Write scope: `evalkit/cli/init_templates.py`,
  `evalkit/tests/contract/test_project_config_contract.py`,
  `evalkit/tests/e2e/test_init_cli_e2e.py`, `README.md`, `SPEC.md`,
  `docs/USAGE.md`, `CHANGELOG.md`, `docs/tasks/TASK-028-project-scaffold.md`,
  and `docs/evidence/` records EVIDENCE-069 through EVIDENCE-073
- Protected paths: `LICENSE`, `.gitignore`, `.github/workflows/**` (not modified)
- Dependencies: none added

## Design notes (design → code)

`project_template(name)` emits the existing decoupled manifest/config files
plus a small project skeleton: `pyproject.toml`, a `src/<package>/` plugin
package (`__init__.py` with `register_components`, `example.py` with example
components), `<project>/tests/test_project.py`, and compatible evaluation
workspace directories (`datasets/{raw,processed,golden,manifests}`,
`<project>/reports/`, `<project>/outputs/`, `<project>/docs/index.md`,
`<project>/scripts/README.md`). `evalkit.yaml`
selects the plugin with both `plugin:<plugin>` and
`script: src/<package>/example.py` so it runs before package installation and
keeps entry-point discovery after install. No duplicate evaluator/metric/
adapter/pipeline code trees are generated.

## Baseline / reproduction

Before this change `evalkit init` generated the decoupled configs, a single
`<project>/plugins/example.py` script, sample data, README, and `.gitignore`; there was
no `pyproject.toml`, `<project>/src/` plugin package, or project test.

## Verification

| Check | Command | Result | Evidence |
| --- | --- | --- | --- |
| Project contract + init e2e | `.venv/bin/python -m pytest -q evalkit/tests/contract/test_project_config_contract.py evalkit/tests/e2e/test_init_cli_e2e.py` | passed (15 tests, exit 0) | EVIDENCE-069 |
| Full suite | `.venv/bin/python -m pytest evalkit/tests/` | passed (138 tests, exit 0) | EVIDENCE-070 |
| Docs checker | `python3 scripts/check-docs-links.py --root . --check-ids AGENTS.md SPEC.md README.md docs` | passed (exit 0) | EVIDENCE-071 |
| Build + twine | `.venv/bin/python -m build --outdir evalkit/dist evalkit && .venv/bin/python -m twine check evalkit/dist/evalkit_core-1.2.2-py3-none-any.whl evalkit/dist/evalkit_core-1.2.2.tar.gz` | passed (exit 0) | EVIDENCE-072 |
| Secrets scan + whitespace | `python3 scripts/secrets-scan.py --worktree` and `git diff --check` | passed (exit 0) | EVIDENCE-073 |
