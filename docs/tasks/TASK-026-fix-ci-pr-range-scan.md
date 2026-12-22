# TASK-026 — Fix PR-range secrets scan for triple-dot ranges

Owner: repository owner
Protocol: v2
Type: tooling
Tier: T2
Tooling: repo-native (client=dsh-pi, date=2026-12-22)
Risk: low
Design status: draft (approval by: repository owner request in session; formal approval pending)
Implementation: implemented
Verification: passed
Evidence: unknown
Evidence refs: EVIDENCE-063
Supersedes: none
Superseded by: none

## Objective

Unblock the CI `Docs, privacy, and package build` job on pull requests: the
workflow passes `origin/<base>...HEAD` to `scripts/secrets-scan.py --range`, and
the script's range parsing treated the triple-dot form as tip `.HEAD`,
failing with exit code 2 (`SCAN ERROR: git rev-parse ... .HEAD^0 failed`).

## Acceptance conditions

- AC-1: `scripts/secrets-scan.py` normalizes `A...B` to tip `B` before resolving the scanned commit while preserving `git diff` scope semantics.
- AC-2: Regression test creates a temporary git repository, passes `--range master...feature` and asserts exit 0/clean, while a missing ref still exits 2.
- AC-3: Exact CI PR gates pass locally for both open PR ranges: docs checker, `git diff --check origin/master...HEAD`, and `scripts/secrets-scan.py --range origin/master...HEAD` plus the task-016 branch range.
- AC-4: Full suite remains green; evidence recorded.

## Scope

- Target entities: `TASK-026`
- ChangeSet: n/a（EPE CLI 未安装）
- Write scope: `scripts/secrets-scan.py`, `evalkit/tests/contract/test_ci_governance_tooling.py`, `AGENTS.md`, `docs/tasks/TASK-026-fix-ci-pr-range-scan.md`, `docs/evidence/EVIDENCE-063-ci-pr-range-scan-fix.md`
- Protected paths: `LICENSE`, `.gitignore`, `.github/workflows/**` (not modified)
- Dependencies: none added

## Design notes (design → code)

The protected workflow cannot be changed here; fix the repository-native scanner
so the existing workflow command works. `range_tip` collapses `...` to `..`
before extracting the tip commit; `scope_files` continues to pass the original
range to `git diff` (which supports triple-dot symmetric ranges).

## Baseline / reproduction

`python3 scripts/secrets-scan.py --range "origin/master...HEAD"` exited 2 with
`SCAN ERROR: git rev-parse --verify --quiet .HEAD^0 failed`; Actions runs
51019519514, 51012646708, and 51012355613 failed in the docs/privacy/build job
with `Process completed with exit code 2`.

## Verification

| Check | Command | Result | Evidence |
| --- | --- | --- | --- |
| Regression pytest | `.venv/bin/python -m pytest -q evalkit/tests/contract/test_ci_governance_tooling.py` | passed (3 tests, exit 0) | EVIDENCE-063 |
| CI gates | docs checker + `git diff --check origin/master...HEAD` + triple-dot secret scans for both PR branches | passed (exit 0) | EVIDENCE-063 |
