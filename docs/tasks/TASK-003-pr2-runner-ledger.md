# TASK-003 — Implement EvalKit PR-2 execution runners and experiment ledger

Owner: repository owner
Protocol: v2
Type: feature
Tier: T2
Tooling: repo-native (client=dsh 0.3.0-rc.4, date=2026-12-19)
Risk: medium
Design status: draft (approval by: none recorded; design source: ARCH-001 and SPEC-001 owner-provided baseline)
Implementation: implemented
Verification: passed
Evidence: unknown
Evidence refs: EVIDENCE-005, EVIDENCE-006
Supersedes: none
Superseded by: none

## Objective

Implement only EvalKit PR-2 per the owner directive and [ARCH-001](../architecture/ARCH-001-evalkit-v1.md): the pure-core execution runners (`Runner`, `LocalRunner`, `MultiprocessingRunner`) with concurrency, timeout, idempotent resume, per-sample degradation and external JSONL traces; the local experiment ledger with manifest/record persistence, zero-inference `re_eval` and multi-seed `compare`; core exports; and PR-2 contract tests. Do not create PR-3/PR-4 domain packages, schedulers, CLI, or empty scaffold directories, and do not change frozen PR-1 contract field semantics.

## Acceptance conditions

- AC-1: `evalkit/core/runner.py` defines a `Runner` ABC, `LocalRunner`, and `MultiprocessingRunner` with configurable concurrency and timeout control; per-sample exceptions become `ExecutionRecord(status="failed", error=...)` and timeouts become `status="timeout"` without aborting the batch; traces can be persisted externally as JSONL and referenced by `trace_ref`.
- AC-2: Idempotent resume skips a sample when the ledger already has `status == "ok"` for idempotency key `(run_id, sample_id, test_ref.digest)` and retries failed/timeout records.
- AC-3: `evalkit/core/ledger.py` persists `RunManifest`, `ExecutionRecord`, `EvaluationRecord`, and `MetricResult` locally; `re_eval(run_id, evaluators, *, strict_lock=...)` re-scores persisted executions in a new run without invoking any `Test` or changing source `run_id` artifacts; evaluator handling of dirty executions emits `MetricResult(status="skipped", score=None)` so dirty samples do not affect valid-sample means.
- AC-4: Multi-seed runs and `compare(run_ids)` report `mean`, `std`, `ok_count`, and `skipped_count` per metric; `strict_lock=True` raises `DigestMismatchError` when persisted `ArtifactRef.digest` values are tampered or inconsistent.
- AC-5: `evalkit/core/__init__.py` and `evalkit/__init__.py` export `LocalRunner`, `MultiprocessingRunner`, `ExperimentLedger`, `eval_run`, and `re_eval` (plus supporting `Runner`, `compare`, and result types).
- AC-6: `evalkit/tests/contract/test_pr2_runner_ledger.py` covers all seven required scenarios: shared Dataset/Test reuse, idempotent resume, zero-inference `re_eval`, dirty-sample isolation, multi-seed comparison statistics, and strict-lock digest tamper rejection.
- AC-7: Existing AST core-purity gate remains green for `evalkit/core/` (no `rag_qa`, `ie`, `plugins`, `runtime_slurm`, `sbatch`, or `squeue` tokens); all contract tests pass; docs link/path/ID check passes; no forbidden plugin or scheduler directories are created.

## Scope

- Target entities: `SPEC-001`, `ARCH-001`, `TASK-003`, `EVIDENCE-005`, `EVIDENCE-006`
- ChangeSet: n/a（EPE CLI 未安装）
- Write scope: evalkit/core/runner.py, evalkit/core/ledger.py, evalkit/core/__init__.py, evalkit/__init__.py, evalkit/tests/contract/test_pr2_runner_ledger.py, docs/tasks/TASK-003-pr2-runner-ledger.md, docs/evidence/EVIDENCE-005-pr2-runner-ledger.md, AGENTS.md
- Protected paths: LICENSE, .gitignore, docs/tasks/TASK-001-bootstrap.md, docs/tasks/TASK-002-pr1-core.md, docs/evidence/EVIDENCE-001-bootstrap.md, docs/evidence/EVIDENCE-003-pr1-core.md, evalkit/core/contracts.py
- Dependencies: Python 3.14.4, pydantic 2.14.4, pytest 9.0.2, BTAE docs checker; design source ARCH-001/SPEC-001

## Design notes (design → code)

- Runner: shared `Runner.run` normalizes decorated components and samples, resolves previously persisted `status == "ok"` records by `(run_id, sample_id, test_ref.digest)`, and writes each newly completed `ExecutionRecord` incrementally through the ledger. `LocalRunner` schedules daemon threads with deadline checks; `MultiprocessingRunner` uses forked worker processes with pipe results and terminate/kill on timeout. Outcomes are normalized into `ExecutionRecord` with fail-soft `error` payloads; a Test result may carry a `trace` payload that is popped from `prediction`, written as JSONL in the run trace directory, and referenced by `trace_ref`.
- Ledger: per-run directory stores `manifest.json`, `executions.jsonl`, `evaluations.jsonl`, `metrics.jsonl`, and an `integrity.json` digest sidecar written atomically. `strict_lock=True` verifies file integrity, cross-record ArtifactRef consistency, and registered callable digests where components are resolvable. `save_manifest` is idempotent only for semantically identical manifests for the same run_id.
- Re-evaluation: `re_eval` verifies/read-loads the source run, resolves new evaluator/metric refs, writes a new manifest/run_id, copies execution records under the new run_id, rebuilds evaluations from persisted inputs/references, and computes new metric results without calling any Test.
- Evaluator output normalization accepts `MetricResult`, score mappings, per-metric mappings, or scalar scores aligned to evaluator metric metadata; failed/timeout executions bypass evaluation and emit skipped results. `compare` computes per-metric population std across seed means for multi-run comparisons (sample-score population std for a single run), plus total valid/skipped/error counts and per-run stats.
- Contracts: PR-1 frozen `ArtifactRef`, `MetricSpec`, and `RunManifest` field semantics are unchanged; `contracts.py` is not modified.

## Trace table (code → design)

| Entity | Implementation | Verification |
| --- | --- | --- |
| SPEC-001 | `evalkit/core/runner.py`, `evalkit/core/ledger.py` | PR-2 contract tests in `test_pr2_runner_ledger.py` |
| ARCH-001 | `evalkit/core/runner.py`, `evalkit/core/ledger.py` | contract suite + AST core-purity gate |
| TASK-003 | this task record | docs checker + EVIDENCE-005/006 |
| EVIDENCE-005 | `docs/evidence/EVIDENCE-005-pr2-runner-ledger.md` | recorded contract test command |
| EVIDENCE-006 | `docs/evidence/EVIDENCE-005-pr2-runner-ledger.md` | recorded docs link/path/ID check |

## Baseline / reproduction

Baseline: clean `master` at 9f64c3a2abc95bd17245db73057bb3ec637c311d with PR-1 accepted and all 15 PR-1 contract gates passing. PR-2 starts from this state without modifying PR-1 contracts.

## Verification

| Check | Command | Result | Evidence |
| --- | --- | --- | --- |
| PR-2 contract suite (all contract tests) | `.venv/bin/python -m pytest -q evalkit/tests/contract/` | passed (24 passed, exit 0) | EVIDENCE-005 |
| Docs links/paths/IDs | `python3 /home/yangzs/.agents/skills/btae-coding-agent/scripts/check-docs-links.py --root . --check-ids AGENTS.md SPEC.md docs` | passed (checked 10 file(s): ok, exit 0) | EVIDENCE-006 |

## Risks / open questions

- Owner approval is not recorded separately; design status remains `draft` and evidence validity remains `unknown`.
- No CI, type checker, or linter exists; contract gates are local-only until CI is configured.
- `MultiprocessingRunner` uses fork on Linux so decorated callables defined locally remain usable; a future portability pass may need a serializable component loader for spawn-only platforms.
- LocalRunner timeouts return promptly using daemon threads; a test function that keeps running after timeout is abandoned rather than killed, while MultiprocessingRunner terminates its worker process.
