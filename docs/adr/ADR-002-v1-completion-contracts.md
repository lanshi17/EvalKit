# ADR-002 — V1 completion: declarative benchmarks, reports, intervals, and execution metadata

Status: proposed
Date: 2026-12-20
Deciders: repository owner (design baseline), implementing agent
Related: TASK-008, SPEC-001, ARCH-001

## Context

The V1.0 baseline implemented PR-1 to PR-5 with 41 passing tests, but several observable promises in SPEC-001/ARCH-001 remained unimplemented: YAML/JSON declarative Benchmarks on the same registry, `[Aggregator] → Report` in the data flow, multi-seed statistical intervals, and RAG latency/token metrics with execution metadata propagation. Completing them touches public core schemas (`EvaluationRecord`, `Report`, `MetricReport`, `BenchmarkSpec`), the ledger persistence set, the CLI, and the RAG plugin output/metric contract. This ADR records the contract-level design before implementation.

## Decision

- Add `evalkit/core/benchmark.py`: `BenchmarkSpec` (frozen, `extra="forbid"`), `load_benchmark` for YAML/JSON/mapping inputs, and `run_benchmark` which validates locked evaluator/metric/aggregator refs through the registry before inference and delegates to `eval_run` with `strict_lock=True`. Declarative benchmarks reject `strict_lock: false`, duplicate seeds, and require declared `metrics` (when present) to match evaluator metadata exactly; omitted `metrics` are derived from evaluator metadata.
- Add `evalkit/core/report.py`: aggregate per-sample `MetricResult`s into `MetricReport`/`Report`. Custom `@aggregator` components receive normalized effective score lists and return a scalar or `{"score": ..., "details": ...}`. Without a custom aggregator, `MetricSpec.aggregation` and `missing_policy` govern aggregation. `report.json` joins the ledger file set and integrity manifest.
- Extend `EvaluationRecord` with optional `usage` and `latency_ms` copied from `ExecutionRecord`, and reserve the Test output key `usage` (like `trace`) so it is stored on the execution record rather than prediction.
- Extend `MetricComparison`/`ComparisonResult` with `ci95_low`/`ci95_high` computed from seed means (multi-run) or sample scores (single run) using a t-distribution critical value table for df 1..30 and a first-order Cornish-Fisher approximation above 30. Existing fields remain unchanged.
- Extend the RAG QA plugin with `latency_ms` and `token_usage` metrics (`direction="minimize"`) included in the default evaluators, and optional `RagQaOutput.usage` propagated through the reserved `usage` key.
- Keep core domain-neutral: benchmark/report modules contain no domain identifiers; plugin metrics stay inside `evalkit/plugins/rag_qa/`.
- Additive, defaulted schema fields and new report/benchmark fields preserve validation of existing persisted records; `schema_version` stays `1.0.0` per the V1 baseline.

## Consequences

- Positive: SPEC behavior for dual-track declarative benchmarks, Report aggregation, statistical intervals, and RAG latency/token metrics becomes executable and verifiable; `re_eval` produces fresh reports without touching source runs.
- Negative: default RAG evaluators emit two extra metric results, so existing report/compare consumers see `latency_ms` and `token_usage` (often `skipped` when target data is absent); regression tests asserting exact earlier metric sets/scores are updated in the same change.
- Negative: `usage` is now a reserved Test prediction key; non-numeric or negative usage is rejected fail-soft as a failed execution outcome.
- Follow-up: real Slurm worker execution still depends on a user-supplied `command` or external result protocol; the state machine/dry-run contract remains unchanged.
- Follow-up: `usage`/metric non-finite values are isolated as sample-level metric errors instead of aborting ledger persistence.

## Alternatives considered

| Alternative | Why rejected |
| --- | --- |
| Keep declarative benchmarks outside core | Violates SPEC's same-registry dual-track promise and would create a parallel loader. |
| Aggregate only inside plugins | Duplicates mean/F1 handling and leaves `@aggregator` dead; Report must be core-neutral. |
| Require scipy for t quantiles | Adds a heavy runtime dependency to a core package; the lookup table + approximation is deterministic and dependency-free. |
| Pass latency/usage only via evaluator closures | Breaks re_eval reuse because execution metadata is already persisted separately; `EvaluationRecord` needs the fields. |

## Approval and evidence

- Approval: not approved (implementation agent cannot approve on owner's behalf)
- Evidence: [TASK-008](../tasks/TASK-008-v1-completion.md), [EVIDENCE-018](../evidence/EVIDENCE-018-v1-completion.md)
