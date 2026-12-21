# TASK-011 — GitHub Actions CI and tag-driven PyPI release automation

Owner: repository owner
Protocol: v2
Type: tooling
Tier: T2
Tooling: repo-native (client=dsh-pi 0.17.2, date=2026-12-21)
Risk: medium
Design status: draft (owner approved CI workflow additions in session 2026-12-21; formal approval record remains pending)
Implementation: implemented
Verification: passed
Evidence: unknown
Evidence refs: EVIDENCE-027, EVIDENCE-028, EVIDENCE-029
Supersedes: none
Superseded by: none

## Objective

Land the owner-approved CI/release automation plan: add GitHub Actions pull-request
and push CI (pytest matrix, docs link/path/ID checker, whitespace check, secret
pattern scan, build + twine check, artifact upload), add tag-driven release
workflow (`v*` tags reuse CI, enforce tag/pyproject/`__version__` consistency,
build/check, and publish to PyPI with Trusted Publishing OIDC), vendor the docs
and secrets scanners into `scripts/`, add a negative-control regression test for
the docs checker and workflow structure, and update AGENTS/README/USAGE to make
CI the authoritative automation entry point.

## Acceptance conditions

- AC-1: `.github/workflows/ci.yml` runs on pull requests, `master` pushes, manual dispatch, and `workflow_call`; it runs Python 3.11/3.14 pytest, vendored docs checker, PR/push-range whitespace check, secret pattern scan, build + `twine check`, and artifact upload.
- AC-2: `.github/workflows/release.yml` runs on `v*` tags, reuses `ci.yml`, verifies tag == `evalkit/pyproject.toml` version == `evalkit/__init__.py` `__version__`, builds/checks distributions, and publishes via `pypa/gh-action-pypi-publish@release/v1` with `id-token: write` and no repository long-lived token.
- AC-3: `scripts/check-docs-links.py` and `scripts/secrets-scan.py` are repository-local standard-library tools; contract tests prove the docs checker fails on a broken link and passes clean input, and workflows parse as valid YAML with required gates.
- AC-4: AGENTS/README/USAGE document the CI/release gates, local reproduction commands, and one-time PyPI Trusted Publisher/GitHub `pypi` environment setup; full tests, docs checker, and `git diff --check` pass.

## Scope

- Target entities: `TASK-011`, `EVIDENCE-027`, `EVIDENCE-028`, `EVIDENCE-029`, `AGENTS.md`, `README.md`, `docs/USAGE.md`
- ChangeSet: n/a（EPE CLI 未安装）
- Write scope: .github/workflows/ci.yml, .github/workflows/release.yml, scripts/check-docs-links.py, scripts/secrets-scan.py, evalkit/tests/contract/test_ci_governance_tooling.py, AGENTS.md, README.md, docs/USAGE.md, docs/tasks/TASK-011-ci-automation.md, docs/evidence/EVIDENCE-027-ci-workflow-tests.md, docs/evidence/EVIDENCE-028-ci-workflow-docs.md, docs/evidence/EVIDENCE-029-ci-workflow-diff.md
- Protected paths: LICENSE, .gitignore, evalkit/core/contracts.py, existing core/manifest schemas, existing task/evidence records (except this task's new records)
- Dependencies: no new Python runtime dependency; CI installs pytest/build/twine via existing dev/build tooling

## Design notes (design → code)

- CI and release share `.github/workflows/ci.yml` through `workflow_call`; the release publish job runs only after the reusable CI job passes.
- Vendor both stdlib-only checkers under `scripts/` so CI does not depend on local skill paths; docs command includes README to cover all tracked markdown.
- PR ranges fetch the base branch explicitly before whitespace and secret scans; push/tag fall back to `HEAD^..HEAD` when `event.before` is unavailable or zero.
- PyPI publication uses OIDC Trusted Publishing with environment `pypi`; one-time PyPI/GitHub external setup is documented rather than storing tokens.

## Trace table (code → design)

| Entity | Implementation | Verification |
| --- | --- | --- |
| CI / release workflows | `.github/workflows/ci.yml`, `.github/workflows/release.yml` | EVIDENCE-027 |
| Vendored checkers | `scripts/check-docs-links.py`, `scripts/secrets-scan.py`, `evalkit/tests/contract/test_ci_governance_tooling.py` | EVIDENCE-027/028 |
| Documentation | AGENTS.md, README.md, docs/USAGE.md | EVIDENCE-028 |
| TASK-011 | this record | EVIDENCE-027/028/029 |

## Baseline / reproduction

Baseline: `master` at `ca85ac7` (post-TASK-010), `evalkit-core 1.0.3` published manually, no `.github/workflows/`, docs checker and secret scanner lived only under `/home/yangzs/.agents/skills/...`. Observed gap: CI gates, release version checks, and PyPI publishing required manual session actions and had no repository-local automation definition.

## Verification

| Check | Command | Result | Evidence |
| --- | --- | --- | --- |
| Full contract + e2e suite | `.venv/bin/python -m pytest -q evalkit/tests/` | passed (72 tests, exit 0) | EVIDENCE-027 |
| Docs links/paths/IDs | `python3 scripts/check-docs-links.py --root . --check-ids AGENTS.md SPEC.md README.md docs` | passed (exit 0) | EVIDENCE-028 |
| Whitespace check | `git diff --check` | passed (exit 0) | EVIDENCE-029 |

## Risks / open questions

- Remote GitHub Actions execution has not yet run in this session; workflow YAML/structure is validated locally and will get its first remote verdict on the next push/PR or tag.
- PyPI Trusted Publisher and GitHub `pypi` environment are one-time owner-side settings; until configured, tag releases fail closed at the publish step without leaking a token.
- `evalkit-core==1.0.3` was already published manually before CI release existed; future tags use CI release automation.
- Owner approval is recorded in session instruction; design status remains draft and evidence validity remains unknown.
