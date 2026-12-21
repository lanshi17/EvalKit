# TASK-008 — Complete V1 SPEC contracts: declarative benchmarks, reports, intervals, RAG metadata

Owner: repository owner
Protocol: v2
Type: feature
Tier: T3
Tooling: repo-native (client=dsh 0.3.0-rc.4, date=2026-12-20)
Risk: medium
Design status: draft (approval by: none recorded; design source: SPEC-001/ARCH-001 plus ADR-002)
Implementation: implemented
Verification: passed
Evidence: unknown
Evidence refs: EVIDENCE-018, EVIDENCE-019, EVIDENCE-020
Supersedes: none
Superseded by: none

## Objective

Close the remaining V1 SPEC promises without changing V1's domain-neutral core boundary: implement YAML/JSON declarative Benchmarks on the shared registry, `MetricResult → [Aggregator] → Report` aggregation and persistence, multi-seed 95% statistical intervals, and RAG QA `latency_ms`/`token_usage` metrics with execution `usage`/`latency_ms` propagation. Update SPEC, ARCH-001, ADR-002, tests, docs, and evidence in the same change. Pre-existing uncommitted packaging metadata for PyPI (`evalkit/pyproject.toml`, `evalkit/README.md`, `evalkit/LICENSE`, from the earlier publication session) is adopted as baseline and preserved; only the PyYAML dependency and package metadata needed by this task are added.

## Acceptance conditions

- AC-1: `BenchmarkSpec`, `load_benchmark`, and `run_benchmark` load YAML/JSON locked benchmarks, reject `strict_lock=false`, unknown fields, missing files, duplicate seeds, tampered digests, and metrics/evaluator mismatch fail-closed; aggregator/metric refs are strict-validated before inference; optional `metrics` derive from evaluator metadata when omitted.
- AC-2: `evalkit run --benchmark` executes a declarative benchmark with script-provided dataset/target and emits manifest/report payloads.
- AC-3: `@aggregator` and built-in `MetricSpec.aggregation`/`missing_policy` aggregate `MetricResult`s into `Report`, persisted as `report.json` and covered by ledger integrity; `re_eval` writes a fresh report without modifying source run artifacts.
- AC-4: `compare`/`eval_run.summary()` expose 95% interval fields `ci95_low`/`ci95_high` while preserving existing `mean`/`std`/`ok_count`/`skipped_count`.
- AC-5: RagQa default evaluators emit `latency_ms` and `token_usage`, `usage` reserved output flows into `ExecutionRecord`/`EvaluationRecord` and survives `re_eval`; missing metadata degrades to skipped, and non-finite metric scores isolate as sample-level errors instead of aborting persistence.
- AC-6: Full test suite, docs link/path/ID check, and `git diff --check` pass; core AST purity remains clean.

## Scope

- Target entities: `SPEC-001`, `ARCH-001`, `ADR-002`, `TASK-008`, `EVIDENCE-018`, `EVIDENCE-019`, `EVIDENCE-020`
- ChangeSet: n/a（EPE CLI 未安装）
- Write scope: evalkit/core/{contracts,runner,ledger,report,benchmark,__init__}.py, evalkit/__init__.py, evalkit/cli/main.py, evalkit/plugins/rag_qa/{schema,metrics,components,__init__}.py, evalkit/tests/**, evalkit/pyproject.toml, SPEC.md, docs/architecture/ARCH-001-evalkit-v1.md, docs/adr/ADR-002-v1-completion-contracts.md, docs/tasks/TASK-008-v1-completion.md, docs/evidence/EVIDENCE-018-v1-completion.md, docs/USAGE.md, README.md, AGENTS.md
- Protected paths: LICENSE, .gitignore, evalkit/runtime_slurm/**/*.py, existing task/evidence records (except this task's new records)
- Dependencies: PyYAML for YAML benchmark parsing; existing pydantic/pytest; no scipy

## Design notes (design → code)

- Core additions stay dependency-light and domain-neutral; `benchmark.py` and `report.py` are pure core modules exported from `evalkit.core` and `evalkit`.
- Additive `EvaluationRecord` fields and reserved Test output key `usage` preserve old records; report persistence joins `_RUN_FILES` for integrity checks.
- RAG metrics use `MetricSpec(direction="minimize")` and skip when execution metadata is absent.

## Trace table (code → design)

| Entity | Implementation | Verification |
| --- | --- | --- |
| SPEC-001 | core/benchmark.py, core/report.py, core/contracts.py, plugins/rag_qa | V1 completion contract/e2e tests |
| ARCH-001 | modules and data-flow updates | contract gates + V1 completion tests |
| ADR-002 | design record | docs checker |
| TASK-008 | this record | EVIDENCE-018/019/020 |

## Baseline / reproduction

Baseline: clean `master` at `79651f66b66db406f1bc2f72bb08d7aae910f140` plus pre-existing uncommitted PyPI packaging metadata; `41 passed` before changes.

## Verification

| Check | Command | Result | Evidence |
| --- | --- | --- | --- |
| Full contract + e2e suite | `.venv/bin/python -m pytest -q evalkit/tests/` | passed (49 passed, exit 0) | EVIDENCE-018 |
| Docs links/paths/IDs | `python3 /home/yangzs/.agents/skills/btae-coding-agent/scripts/check-docs-links.py --root . --check-ids AGENTS.md SPEC.md README.md docs` | passed (checked 23 file(s): ok, exit 0) | EVIDENCE-019 |
| Whitespace check | `git diff --check` | passed (exit 0) | EVIDENCE-020 |

## Risks / open questions

- Default RAG evaluator outputs now include `latency_ms` and `token_usage`, changing metric-result counts for existing consumers; documented as a V1 completion contract update with tests adjusted.
- Owner approval is not recorded; design status remains `draft` and evidence validity remains `unknown`.
- Real Slurm worker execution still requires a user-supplied command/result protocol; this task does not change runtime_slurm.
