# TASK-016 — Target config semantics, resolution boundary, and release docs

Owner: repository owner
Protocol: v2
Type: refactor
Tier: T3
Tooling: repo-native (client=dsh-pi, date=2026-12-22)
Risk: medium
Design status: draft (approval by: repository owner request in session; formal approval pending)
Implementation: implemented
Verification: passed
Evidence: unknown
Evidence refs: EVIDENCE-042, EVIDENCE-043, EVIDENCE-044, EVIDENCE-045, EVIDENCE-046
Supersedes: none
Superseded by: none

## Objective

Address downstream review feedback on `evalkit-core` 1.0.8: document deep-import
migration and `@target` locked-vs-runtime config semantics, move
`resolve_component` ownership from `runner.py` to `registry.py` with a runner
compatibility re-export, tighten the target factory invocation protocol,
pin CLI target resolution precedence with table-driven tests, and add a
CHANGELOG linked from the PyPI description (stage `evalkit-core` 1.0.9).

## Acceptance conditions

- AC-1: `resolve_component` is defined in `evalkit/core/registry.py` and exported in its `__all__`; `targets.py`, `benchmark.py`, `ledger.py`, and `evalkit/runtime_slurm/runner.py` import it from `registry`; `runner.py` re-exports the same object for compatibility; core purity gate stays green.
- AC-2: `call_target_builder` forwards runtime config only to a `config`-named parameter (positional-only, positional-or-keyword, keyword-only) or `**kwargs`, never to other positional parameters; unsatisfiable required parameters raise `SchemaError`; contract tests cover positive and negative cases.
- AC-3: `@target(config=...)` remains locked digest/metadata config and is not merged into runtime config; tests assert that locked config distinguishes digests while the factory receives only runtime config; docstring, SPEC, and USAGE state the semantics.
- AC-4: CLI target resolution precedence matrix is documented and covered by table-driven tests (benchmark locked target conflict, explicit `--target`/`--target-version`, plugin unique/ambiguous, script `@target`, legacy namespace preference/fallback, `--target-version` disabling legacy, no-target `None`).
- AC-5: Migration guidance for the 1.0.8 deep-import move and a `CHANGELOG.md` with 1.0.9/1.0.8+ entries are added; `README.md` and package `evalkit/README.md` link the changelog; version staged at 1.0.9 (tag/publish not performed).
- AC-6: Full pytest suite, docs/ID checker, `git diff --check`, secrets scan, and local build/`twine check` pass; evidence recorded in EVIDENCE-042/043/044/045/046.

## Scope

- Target entities: `TASK-016`, `ADR-006`, `EVIDENCE-042`, `EVIDENCE-043`, `EVIDENCE-044`, `EVIDENCE-045`, `EVIDENCE-046`
- ChangeSet: n/a（EPE CLI 未安装）
- Write scope: `evalkit/core/registry.py`, `evalkit/core/runner.py`, `evalkit/core/targets.py`, `evalkit/core/benchmark.py`, `evalkit/core/ledger.py`, `evalkit/core/decorators.py`, `evalkit/runtime_slurm/runner.py`, `evalkit/__init__.py`, `evalkit/pyproject.toml`, `evalkit/cli/main.py` (only if required by tests), `evalkit/tests/contract/test_target_component_contract.py`, `evalkit/tests/contract/test_cli_target_resolution_matrix.py`, `evalkit/tests/e2e/test_target_plugin_cli_e2e.py`, `SPEC.md`, `docs/architecture/ARCH-001-evalkit-v1.md`, `docs/adr/ADR-006-target-config-and-component-boundary.md`, `docs/USAGE.md`, `AGENTS.md`, `README.md`, `evalkit/README.md`, `CHANGELOG.md`, `docs/tasks/TASK-016-target-config-and-resolution-followup.md`, `docs/evidence/EVIDENCE-042-target-followup-tests.md`, `docs/evidence/EVIDENCE-043-target-followup-docs.md`, `docs/evidence/EVIDENCE-044-target-followup-build.md`, `docs/evidence/EVIDENCE-045-target-followup-twine.md`, `docs/evidence/EVIDENCE-046-target-followup-scan.md`
- Protected paths: `LICENSE`, `.gitignore`, existing core schema/task/evidence files, `.github/workflows/**`
- Dependencies: none added

## Design notes (design → code)

- Design record: [ADR-006](../adr/ADR-006-target-config-and-component-boundary.md) records deep-import policy, resolution boundary, factory protocol, config semantics, and CLI precedence.
- Resolution boundary: `resolve_component` moves to `registry.py`; `runner.py` imports and re-exports it; internal callers use `registry`.
- Factory protocol: `targets.call_target_builder` recognizes only `config` parameter names or `**kwargs`; unsupported required parameters raise `SchemaError`; optional non-config parameters are not filled with config.
- Locked vs runtime config: `@target(config=...)` stays digest/metadata-only; runtime config is passed exclusively from CLI `--config`/`run_benchmark(target_config=...)`/`resolve_target(config=...)`; no merge.
- CLI matrix: table-driven contract tests calling `_resolve_cli_target` plus an e2e benchmark locked-target conflict check; documented matrix in USAGE §2.2 / migration section.
- Release docs: root CHANGELOG.md with 1.0.0–1.0.9 history; PyPI README links it with absolute URL; version staged 1.0.9.

## Trace table (code → design)

| Entity | Implementation | Verification |
| --- | --- | --- |
| TASK-016 / ADR-006 | `evalkit/core/registry.py`, `runner.py`, `targets.py`, `benchmark.py`, `ledger.py`, `evalkit/runtime_slurm/runner.py` | `evalkit/tests/contract/test_target_component_contract.py` |
| TASK-016 / ADR-006 | `evalkit/core/targets.py#call_target_builder` protocol | contract builder protocol tests |
| TASK-016 / ADR-006 | `evalkit/cli/main.py#_resolve_cli_target` precedence | `evalkit/tests/contract/test_cli_target_resolution_matrix.py`, e2e target plugin suite |
| TASK-016 / ADR-006 | `docs/USAGE.md`, `SPEC.md`, `docs/architecture/ARCH-001-evalkit-v1.md`, `CHANGELOG.md`, READMEs | docs checker + evidence EVIDENCE-043 |

## Baseline / reproduction

Baseline: `master` at `2d8cbf5` (`evalkit-core` 1.0.8, committed evidence). Full
suite passed (79 tests). `evalkit/core/targets.py` imports `resolve_component`
from `runner`; `runner.resolve_component` is defined in `runner.py`; CLI target
resolution has no table-driven matrix test; `call_target_builder` forwards
config to any positional parameter; no CHANGELOG.md exists.

## Verification

| Check | Command | Result | Evidence |
| --- | --- | --- | --- |
| Full suite | `.venv/bin/python -m pytest -q evalkit/tests/` | passed (96 tests, exit 0) | EVIDENCE-042 |
| Docs/IDs | `python3 scripts/check-docs-links.py --root . --check-ids AGENTS.md SPEC.md README.md CHANGELOG.md evalkit/README.md docs` | passed (63 files, exit 0) | EVIDENCE-043 |
| Build | `.venv/bin/python -m build --outdir evalkit/dist evalkit` | passed (exit 0) | EVIDENCE-044 |
| Twine check | `.venv/bin/python -m twine check evalkit/dist/evalkit_core-1.0.9-py3-none-any.whl evalkit/dist/evalkit_core-1.0.9.tar.gz` | passed (exit 0) | EVIDENCE-045 |
| Whitespace + secrets | `bash -c 'git diff --check && python3 scripts/secrets-scan.py --worktree'` | passed (exit 0, 21 files clean) | EVIDENCE-046 |

## Risks / open questions

- Factory protocol tightening can break undocumented `@target` factories that declared required positional parameters not named `config`; migration note in CHANGELOG/USAGE.
- Version 1.0.9 is staged only; publishing requires owner tag `v1.0.9` and PyPI Trusted Publishing run.
- Formal design approval record remains pending; design status stays `draft`.
- Docs-site release notes page is maintained outside this repository (`docs-lanshi-dev` is git-ignored); only repository CHANGELOG is linked from PyPI.
