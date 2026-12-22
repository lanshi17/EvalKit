# TASK-027 — Project init CLI and decoupled project configuration

Owner: repository owner
Protocol: v2
Type: feature
Tier: T2
Tooling: repo-native (client=dsh-pi, date=2026-12-22)
Risk: low
Design status: draft (approval by: repository owner request in session; formal approval pending)
Implementation: implemented
Verification: passed
Evidence: unknown
Evidence refs: EVIDENCE-064, EVIDENCE-065, EVIDENCE-066, EVIDENCE-067, EVIDENCE-068
Supersedes: none
Superseded by: none

## Objective

Add `evalkit init` so a new evaluation project is scaffolded with data, target,
runtime, and scoring concerns in separate configuration documents and separate
models, and add `evalkit run --project` to compose those documents without
coupling the sections to each other.

## Acceptance conditions

- AC-1: `evalkit init [path] [--name NAME] [--force]` writes `evalkit.yaml`, the four
  concern documents (`data.yaml`, `target.yaml`, `runtime.yaml`, `scoring.yaml`), an
  example plugin, sample data, a project README, and `.gitignore`; existing files are
  refused without `--force`, and a non-file conflict is refused even with `--force`.
- AC-2: `evalkit.core.project.load_project` validates each section independently from a
  file path or inline mapping; unknown section/manifest keys, missing files, duplicate
  seeds, and duplicate `resource_id` values fail closed with `SchemaError`.
- AC-3: `evalkit run --project evalkit.yaml` injects the data config only into the dataset
  factory and the target config only into the target factory, uses runtime values only as
  CLI defaults, lets explicit CLI flags override them, resolves script and relative output
  directory against the project root, and rejects `--project` combined with `--benchmark`.
- AC-4: Contract and e2e tests cover the loader, init scaffolding/overwrite protection, and
  project runs; the full suite, docs checker, build/twine, and secrets scan are green and
  recorded as evidence.

## Scope

- Target entities: `TASK-027`, `SPEC-001`
- ChangeSet: n/a（EPE CLI 未安装）
- Write scope: `evalkit/core/project.py`, `evalkit/cli/init_templates.py`,
  `evalkit/cli/main.py`, `evalkit/core/__init__.py`, `evalkit/__init__.py`,
  `evalkit/tests/contract/test_project_config_contract.py`,
  `evalkit/tests/e2e/test_init_cli_e2e.py`, `evalkit/pyproject.toml`, `AGENTS.md`,
  `SPEC.md`, `README.md`, `CHANGELOG.md`, `docs/USAGE.md`, shared tasks/evidence
- Protected paths: `LICENSE`, `.gitignore`, `.github/workflows/**` (not modified)
- Dependencies: none added

## Design notes (design → code)

The project manifest keeps one concern per document and one Pydantic model per
concern: `DataSection`, `TargetSection`, `RuntimeSection`, and `ScoringSection`
inside `ProjectConfig`. `load_project` resolves each manifest entry (path or
inline mapping) separately, so a malformed runtime document cannot hide a data
document error and vice versa. The CLI applies the sections at their natural
boundaries: data config to the dataset factory, target config to the target
factory, runtime values to runner construction, and scoring values to evaluator,
aggregator, and judge selection. `evalkit init` emits a runnable example rather
than empty placeholders, and the template plugin resolves its sample file from
its own location so the project runs from any working directory.

## Baseline / reproduction

Before this change the CLI had no project scaffolding and `run` accepted only a
locked declarative benchmark or explicit component flags; configuration for
data, target, runtime, and scoring had to be repeated on every invocation.

## Verification

| Check | Command | Result | Evidence |
| --- | --- | --- | --- |
| Project contract + init e2e | `.venv/bin/python -m pytest -q evalkit/tests/contract/test_project_config_contract.py evalkit/tests/e2e/test_init_cli_e2e.py` | passed (14 tests, exit 0) | EVIDENCE-064 |
| Full suite | `.venv/bin/python -m pytest evalkit/tests/` | passed (137 tests, exit 0) | EVIDENCE-065 |
| Docs checker | `python3 scripts/check-docs-links.py --root . --check-ids AGENTS.md SPEC.md README.md docs` | passed (exit 0) | EVIDENCE-066 |
| Build + twine | `.venv/bin/python -m build --outdir evalkit/dist evalkit && .venv/bin/python -m twine check ...` | passed (exit 0) | EVIDENCE-067 |
| Secrets scan + whitespace | `python3 scripts/secrets-scan.py --worktree` and `git diff --check` | passed (exit 0) | EVIDENCE-068 |
