# TASK-014 — Update PyPI package description and ship evalkit-core 1.0.7

Owner: repository owner
Protocol: v2
Type: docs
Tier: T1
Tooling: repo-native (client=dsh-pi, date=2026-12-22)
Risk: low
Design status: draft (approval by: repository owner request in session; formal approval pending)
Implementation: implemented
Verification: passed
Evidence: unknown
Evidence refs: EVIDENCE-036, EVIDENCE-037, EVIDENCE-038
Supersedes: none
Superseded by: none

## Objective

Fix the PyPI project description (`#description`) by updating the packaged
`evalkit/README.md` used as `project.readme`, with the published documentation
URL `https://docs.lanshi.dev/projects/evalkit/` as the primary Documentation
link. Add a contract regression test, bump the immutable release to `1.0.7`,
and verify the published PyPI description and URL metadata.

## Acceptance conditions

- AC-1: `evalkit/README.md` (the package metadata readme) links the Documentation section to `https://docs.lanshi.dev/projects/evalkit/` and reflects the locked target/benchmark feature in Features/Quick Start.
- AC-2: `evalkit/pyproject.toml` and `evalkit/__init__.py` report `1.0.7`; pyproject `Documentation` URL remains correct; a contract test fails if package README, project URL, or version drift.
- AC-3: Full test suite (78 tests), docs/ID checker, whitespace check, and secret scan pass; built wheel METADATA description contains the docs URL.
- AC-4: `v1.0.7` tag pushes and publishes successfully; PyPI JSON `info.description` contains `https://docs.lanshi.dev/projects/evalkit/` and `project_urls.Documentation` equals it.

## Scope

- Target entities: `TASK-014`, `EVIDENCE-036`, `EVIDENCE-037`, `EVIDENCE-038`
- ChangeSet: n/a（EPE CLI 未安装）
- Write scope: `evalkit/README.md`, `evalkit/pyproject.toml`, `evalkit/__init__.py`, `README.md`, `AGENTS.md`, `evalkit/tests/contract/test_release_metadata_contract.py`, `docs/tasks/TASK-014-pypi-description-docs-url.md`, `docs/evidence/EVIDENCE-036-pypi-description-tests.md`, `docs/evidence/EVIDENCE-037-pypi-description-docs.md`, `docs/evidence/EVIDENCE-038-pypi-description-release.md`
- Protected paths: `LICENSE`, `.gitignore`, existing core schema/task/evidence files
- Dependencies: none added

## Design notes (design → code)

- Root `README.md` and package `evalkit/README.md` are separate boundaries: PyPI `#description` renders `evalkit/README.md`, while GitHub shows root README; both now link the docs site and the package README keeps source links secondary.
- Added `test_release_metadata_contract.py` to bind pyproject `[project.urls].Documentation`, `evalkit/README.md`, and package `__version__` so the PyPI description/metadata cannot silently drift again.
- `1.0.6` is already published immutably, so the description fix ships as `1.0.7`.

## Trace table (code → design)

| Entity | Implementation | Verification |
| --- | --- | --- |
| TASK-014 | `evalkit/README.md`, `evalkit/pyproject.toml`, `evalkit/__init__.py`, metadata test | EVIDENCE-036/037/038 |

## Baseline / reproduction

Baseline: `master` at `2dd24c9` (`evalkit-core` 1.0.6); PyPI 1.0.6 `project_urls.Documentation` was already correct, but `info.description` rendered `evalkit/README.md`, which still linked only GitHub documentation paths. Observed requirement: PyPI `#description` documentation guide must point to `https://docs.lanshi.dev/projects/evalkit/`.

## Verification

| Check | Command | Result | Evidence |
| --- | --- | --- | --- |
| Full tests + metadata/build check | `.venv/bin/python -m pytest -q evalkit/tests/` + build/twine + wheel METADATA inspection | passed (78 tests, exit 0) | EVIDENCE-036 |
| Docs links/IDs + whitespace | docs checker + `git diff --check` | passed (exit 0) | EVIDENCE-037 |
| Release / PyPI description | tag `v1.0.7` workflow; PyPI JSON `info.description` and `project_urls.Documentation` | passed | EVIDENCE-038 |

## Risks / open questions

- Published `1.0.6` description remains immutable; `1.0.7` is the corrected latest release.
- Owner formal approval record remains pending; design status remains `draft`.
