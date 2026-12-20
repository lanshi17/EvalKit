# TASK-007 — Expand project overview and add usage guide

Owner: repository owner
Protocol: v2
Type: governance
Tier: T2
Tooling: repo-native (client=dsh 0.3.0-rc.4, date=2026-12-20)
Risk: low
Design status: draft (approval by: none recorded)
Implementation: implemented
Verification: passed
Evidence: unknown
Evidence refs: EVIDENCE-016, EVIDENCE-017
Supersedes: none
Superseded by: none

## Objective

Update the repository landing README and add a detailed usage/tutorial guide without changing runtime code or contracts. README stays concise as an introduction, promotion, and navigation entry; `docs/USAGE.md` carries the full operational tutorial for RAG QA, IE, CLI, Python API, plugin entry points, ledger, Slurm workflows, and troubleshooting.

## Acceptance conditions

- AC-1: `README.md` is a concise project introduction and entry guide with feature highlights, quick-start commands, CLI overview, status, and links to the full guide and governance documents.
- AC-2: `docs/USAGE.md` covers installation, RAG QA and IE CLI scripts, Python API (`eval_run`/`re_eval`/`compare`/`verify`), Judge config, IE semantic normalization and alias locking, runner/ledger behavior, Slurm dry-run, custom plugin registration, and troubleshooting.
- AC-3: `AGENTS.md` repository map links the new overview and usage guide; docs link/path/ID check passes; whitespace check passes; no changes to `evalkit/core/`, `evalkit/plugins/`, or `evalkit/runtime_slurm/`.

## Scope

- Target entities: `SPEC-001`, `ARCH-001`, `TASK-007`, `EVIDENCE-016`, `EVIDENCE-017`
- ChangeSet: n/a（EPE CLI 未安装）
- Write scope: README.md, docs/USAGE.md, AGENTS.md, docs/tasks/TASK-007-usage-docs.md, docs/evidence/EVIDENCE-016-usage-docs.md
- Protected paths: LICENSE, .gitignore, evalkit/core/**/*.py, evalkit/plugins/**/*.py, evalkit/runtime_slurm/**/*.py, existing task/evidence records

## Design notes (design → code)

- README stays short and navigational: value proposition, capability summary, install/test quick start, CLI cheat sheet, status, and documentation map.
- USAGE provides detailed runnable examples and contracts, including a full `--script` template for wiring a custom RAG target/dataset/judge, IE schema and alias-lock examples, and Slurm result-file/retry workflow.
- No executable files changed; CLI examples use the actual positional `re-eval <RUN_ID>` / `verify <RUN_ID>` syntax and `--script` requirement.

## Verification

| Check | Command | Result | Evidence |
| --- | --- | --- | --- |
| Docs links/paths/IDs (incl. README) | `python3 /home/yangzs/.agents/skills/btae-coding-agent/scripts/check-docs-links.py --root . --check-ids AGENTS.md SPEC.md README.md docs` | passed (checked 20 file(s): ok, exit 0) | EVIDENCE-016 |
| Whitespace check | `git diff --check` | passed (exit 0) | EVIDENCE-017 |

## Risks / open questions

- Owner approval is not recorded separately; design status stays `draft` and evidence validity stays `unknown`.
- Docs examples are illustrative for downstream projects; executable behavior remains covered by the existing 41-test PR-1..PR-5 suite.
