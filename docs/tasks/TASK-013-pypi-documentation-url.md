# TASK-013 — Point PyPI project Documentation link to docs.lanshi.dev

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
Evidence refs: EVIDENCE-033, EVIDENCE-034, EVIDENCE-035
Supersedes: none
Superseded by: none

## Objective

Publish package metadata so the PyPI project page for `evalkit-core` links its
Documentation URL to `https://docs.lanshi.dev/projects/evalkit/`, and bump the
patch release to `1.0.6` because `1.0.5` is already published immutably. Keep
the README status/online documentation entry aligned with the metadata.

## Acceptance conditions

- AC-1: `evalkit/pyproject.toml` declares `Documentation = "https://docs.lanshi.dev/projects/evalkit/"` under `[project.urls]` and version `1.0.6`.
- AC-2: `evalkit/__init__.py` reports `__version__ = "1.0.6"`; package build metadata contains the Documentation project URL; README links the online guide.
- AC-3: Full EvalKit tests, docs/ID checker, whitespace check, and secret scan pass; tag `v1.0.6` is pushed and the release workflow publishes `evalkit-core 1.0.6` with the Documentation URL.

## Scope

- Target entities: `TASK-013`, `EVIDENCE-033`, `EVIDENCE-034`, `EVIDENCE-035`
- ChangeSet: n/a（EPE CLI 未安装）
- Write scope: `evalkit/pyproject.toml`, `evalkit/__init__.py`, `README.md`, `AGENTS.md`, `docs/tasks/TASK-013-pypi-documentation-url.md`, `docs/evidence/EVIDENCE-033-pypi-documentation-tests.md`, `docs/evidence/EVIDENCE-034-pypi-documentation-docs.md`, `docs/evidence/EVIDENCE-035-pypi-documentation-release.md`
- Protected paths: `LICENSE`, `.gitignore`, existing core schema/task/evidence files
- Dependencies: none added

## Design notes (design → code)

- PyPI renders `Project-URL` metadata labels from `[project.urls]`; use the standard `Documentation` key with the owner-provided URL.
- `1.0.5` is already on PyPI and immutable, so metadata-only packaging change ships as `1.0.6`; tag-driven `release.yml` validates tag == pyproject == `__version__`.

## Trace table (code → design)

| Entity | Implementation | Verification |
| --- | --- | --- |
| TASK-013 | `evalkit/pyproject.toml`, `evalkit/__init__.py`, `README.md` | EVIDENCE-033/034/035 |

## Baseline / reproduction

Baseline: `master` at `6bd82bc` (`evalkit-core` 1.0.5), PyPI JSON `project_urls` contained only Homepage/Repository/Issues (no Documentation link). Observed requirement: PyPI documentation guide must point to `https://docs.lanshi.dev/projects/evalkit/`.

## Verification

| Check | Command | Result | Evidence |
| --- | --- | --- | --- |
| Full tests | `.venv/bin/python -m pytest -q evalkit/tests/` | passed (77 tests, exit 0) | EVIDENCE-033 |
| Docs links/IDs + whitespace | docs checker + `git diff --check` | passed (exit 0) | EVIDENCE-034 |
| Release / PyPI metadata | tag `v1.0.6` release workflow; PyPI JSON `project_urls.Documentation` | passed (Documentation URL present) | EVIDENCE-035 |

## Risks / open questions

- PyPI metadata is immutable per release; previously published 1.0.5 keeps its old URL list, 1.0.6 carries the Documentation link.
- Owner formal approval record remains pending; design status remains `draft`.
