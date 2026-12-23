# TASK-033 — Compact summary output, `--version`, and duplicate builtin warning

Owner: repository owner
Protocol: v2
Type: feature
Tier: T3
Tooling: repo-native (client=omp, date=2026-12-23)
Risk: low
Design status: draft (approval by: repository owner feedback in session; formal approval pending)
Implementation: implemented
Verification: passed
Evidence: EVIDENCE-080, EVIDENCE-081, EVIDENCE-082, EVIDENCE-083, EVIDENCE-084, EVIDENCE-085
Supersedes: none
Superseded by: none

## Objective

Address the 1.2.3 follow-up feedback: shrink `--summary-only` run payloads,
add top-level `evalkit --version`, and warn once when plugins manually
duplicate the built-in `target_predict` registration.

## Acceptance conditions

- AC-1: `evalkit run/re-eval --summary-only` omits per-run `scores`/`details`,
  paired `sample_ids`, `metric_summary` `details`, top-level
  `report`/`reports`, and embedded `summary.report`, while retaining
  `summary` metrics, `metric_summary`, and `report_path`; non-summary-only
  output keeps full details and reports.
- AC-2: `evalkit --version` prints `evalkit <version>` and exits 0 without a
  subcommand.
- AC-3: `register_components` emits one `DeprecationWarning` per registry when
  the built-in `target_predict` was already registered before the call, and
  remains silent for clean registries and `include_builtin=False`.
- AC-4: Contract/e2e tests cover each path; docs checker, full test suite, build
  and twine, secrets scan, and whitespace checks pass and are recorded.

## Scope

- Target entities: `TASK-033`, `ADR-010`, `SPEC-001`
- ChangeSet: n/a (EPE CLI not installed)
- Write scope: `evalkit/cli/main.py`, `evalkit/core/discovery.py`,
  `evalkit/__init__.py`, `evalkit/pyproject.toml`,
  `evalkit/tests/contract/test_v1_4_followup_contract.py`,
  `evalkit/tests/e2e/test_v1_4_followup_cli_e2e.py`,
  `SPEC.md`, `README.md`, `CHANGELOG.md`, `docs/USAGE.md`,
  `docs/architecture/ARCH-001-evalkit-v1.md`, `AGENTS.md`,
  `docs/adr/ADR-010-compact-summary-version-and-discovery-warning.md`,
  `docs/tasks/TASK-033-compact-summary-version-warning.md`,
  `docs/evidence/` records EVIDENCE-080 through EVIDENCE-085
- Protected paths: `LICENSE`, `.gitignore`, `.github/workflows/**` (not modified)
- Dependencies: none added

## Verification

| Check | Command | Result | Evidence |
| --- | --- | --- | --- |
| Follow-up contract tests | `.venv/bin/python -m pytest -q evalkit/tests/contract/test_v1_4_followup_contract.py` | passed | EVIDENCE-080 |
| Follow-up CLI e2e tests | `.venv/bin/python -m pytest -q evalkit/tests/e2e/test_v1_4_followup_cli_e2e.py` | passed | EVIDENCE-081 |
| Full suite | `.venv/bin/python -m pytest -q evalkit/tests/` | passed | EVIDENCE-082 |
| Docs checker | `python3 scripts/check-docs-links.py --root . --check-ids AGENTS.md SPEC.md README.md docs` | passed | EVIDENCE-083 |
| Build/twine | `python3 -m build --outdir evalkit/dist evalkit && python3 -m twine check ...` | passed | EVIDENCE-084 |
| Scan/whitespace | `python3 scripts/secrets-scan.py --worktree && git diff --check` | passed | EVIDENCE-085 |
