# TASK-029 — Target resolution, CLI JSON safety, project context, and discovery contracts

Owner: repository owner
Protocol: v2
Type: feature
Tier: T3
Tooling: repo-native (client=dsh-pi, date=2026-12-22)
Risk: medium
Design status: draft (approval by: repository owner feedback in session; formal approval pending)
Implementation: implemented
Verification: passed
Evidence: EVIDENCE-074, EVIDENCE-075, EVIDENCE-076, EVIDENCE-077, EVIDENCE-078, EVIDENCE-079
Supersedes: none
Superseded by: none

## Objective

Close the feedback gaps around target resolution and CLI ergonomics: make
`eval_run(..., target=...)` resolve decorated target builders and validate
targets before a run, keep CLI stdout parseable as JSON and add `--output`,
add `--project` to verify/compare/re-eval/prune, and return the built-in
`target_predict` record from `register_components`.

## Acceptance conditions

- AC-1: `eval_run` auto-resolves `@target` builders, target `ComponentRecord`,
  and target `ArtifactRef` inputs with `target_config`, records the locked
  `target` ref/fingerprint, and raises `SchemaError` before dataset evaluation
  or manifest persistence when `target_ref` disagrees, component kind is wrong,
  or built-in `target_predict` receives a target with neither `predict` nor
  callable behavior; legacy runtime targets keep passthrough behavior.
- AC-2: CLI stdout contains only the JSON response even when scripts/targets
  print diagnostics (redirected to stderr); `--output FILE` atomically writes
  the same JSON response; `verify`/`compare`/`re-eval`/`prune` accept
  `--project` and reuse project script/plugin/output-dir/scoring defaults.
- AC-3: `register_components` registers and returns the built-in
  `target_predict` test record by default (`include_builtin=False` opts out);
  plugin prefix and component loading precedence are documented in
  `docs/USAGE.md`.
- AC-4: Contract/e2e tests cover these paths; full suite, docs checker, build
  and twine, secrets scan, and whitespace checks pass and are recorded.

## Scope

- Target entities: `TASK-029`, `ADR-009`, `SPEC-001`
- ChangeSet: n/a (EPE CLI not installed)
- Write scope: `evalkit/core/ledger.py`, `evalkit/core/discovery.py`,
  `evalkit/core/contracts.py`, `evalkit/core/__init__.py`, `evalkit/__init__.py`,
  `evalkit/cli/main.py`, `evalkit/cli/init_templates.py`,
  `evalkit/tests/contract/test_v1_3_feedback_contract.py`,
  `evalkit/tests/e2e/test_v1_3_cli_e2e.py`,
  `evalkit/tests/contract/test_resource_components_contract.py`,
  `SPEC.md`, `docs/USAGE.md`, `CHANGELOG.md`, `README.md`,
  `docs/tasks/TASK-029-api-target-cli-json-project-discovery.md`,
  `docs/evidence/` records EVIDENCE-074 through EVIDENCE-079
- Protected paths: `LICENSE`, `.gitignore`, `.github/workflows/**` (not modified)
- Dependencies: none added

## Design notes (design → code)

Target resolution lives in `_prepare_eval_target` in
`evalkit/core/ledger.py`: component-shaped inputs go through `resolve_target`,
explicit `target_ref` must match the resolved ref, and the built-in
`target_predict` test gets a pre-run shape check. CLI `main()` saves the real
stdout, redirects `sys.stdout` to stderr while the command handler runs, and
`_emit` writes JSON through the saved stream (plus optional `--output` file).
Common project context is applied by `_apply_common_project_context` for
verify/compare/re-eval/prune. `register_components` registers the built-in
test first and returns a deduplicated complete `ComponentRecord` list.

## Baseline / reproduction

On 1.2.2, passing a decorated `build_target` to `eval_run` produced per-sample
`dirty_execution` records; target prints corrupted CLI JSON; verify/compare had
no `--project`; `register_components` omitted built-in `target_predict`.

## Verification

| Check | Command | Result | Evidence |
| --- | --- | --- | --- |
| Feedback contract tests | `.venv/bin/python -m pytest -q evalkit/tests/contract/test_v1_3_feedback_contract.py` | passed | EVIDENCE-074 |
| Feedback CLI e2e tests | `.venv/bin/python -m pytest -q evalkit/tests/e2e/test_v1_3_cli_e2e.py` | passed | EVIDENCE-075 |
| Full suite | `.venv/bin/python -m pytest -q evalkit/tests/` | passed (150 tests) | EVIDENCE-076 |
| Docs checker | `python3 scripts/check-docs-links.py --root . --check-ids AGENTS.md SPEC.md README.md docs` | passed | EVIDENCE-077 |
| Build + twine | `.venv/bin/python -m build --outdir evalkit/dist evalkit && .venv/bin/python -m twine check evalkit/dist/evalkit_core-1.2.3-py3-none-any.whl evalkit/dist/evalkit_core-1.2.3.tar.gz` | passed | EVIDENCE-078 |
| Secrets scan + whitespace | `python3 scripts/secrets-scan.py --worktree && git diff --check` | passed | EVIDENCE-079 |
