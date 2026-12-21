# ADR-003 — Fail-closed reproducibility hardening for V1.1

Status: proposed
Date: 2026-12-21
Deciders: repository owner (design baseline via feedback), implementing agent
Related: TASK-009, SPEC-001, ARCH-001, ADR-002

## Context

An integration of `evalkit-core` 1.0.0 on a 90-prediction × 6-metric evaluation
validated the layered architecture but exposed fail-closed/reproducibility gaps:
`compare` ignored `MetricSpec.aggregation`/`missing_policy` and `@aggregator`;
dataset identity hashed only the dataset function source and resume keys omitted
sample input/reference; strict `verify` skipped unresolved manifest references;
`Sample.metadata` was dropped from persisted evaluations; component digests
ignored configuration/options; metric errors did not fail CLI exits or `verify`;
CLI scripts lacked sibling imports and a config channel; `LocalRunner` timeouts
did not cancel threads; `value_range` was not enforced; CLI output was verbose and
target fingerprints fell back to unstable `repr` hashes. Several fixes touch
public schemas, manifests, and CLI contracts, so this ADR records the decisions
before implementation.

## Decision

- **Aggregation semantics:** `_build_comparison` reuses `report._aggregate_metric`
  per run so `compare`/`summary` honor `MetricSpec.aggregation`,
  `missing_policy`, and custom aggregators (`ledger.compare(..., registry=,
  aggregator=, aggregators=)`; CLI `compare` accepts `--script/--config/
  --aggregator`). `MetricComparison` adds `aggregation`/`direction` and per-run
  `status`/`aggregator_ref`/`details`. `weighted_mean` missing/negative weights
  and `micro_f1` missing `tp/fp/fn` fail closed as `MetricReport(status="error")`
  instead of silently falling back to mean. Under `strict_lock`, metric spec
  resolution failure is no longer defaulted to mean.
- **Content locking:** `RunManifest.dataset_content_digest` hashes sorted
  `sample_id/input/reference/metadata`; `ExecutionRecord.sample_fingerprint`
  hashes canonical `input`+`reference`. Resume reuse keys include the
  fingerprint; upsert keeps one record per `(run, sample, test)`; strict verify
  recomputes both; changing dataset content under one `run_id` fails manifest
  identity (`RegistryConflictError`). `re_eval` backfills a missing source
  content digest from persisted evaluations.
- **Strict resolution:** strict `verify` resolves every manifest dataset/test/
  evaluator/metric reference and report aggregator references through the
  registry (digest recomputed with component config). Missing resolution raises
  `ArtifactNotFoundError` unless `allow_unresolved=True`/`--allow-unresolved`.
  `re_eval` verifies with `allow_unresolved=True` because source scripts may not
  be loaded while content/fingerprint/digest checks still run.
- **Metadata persistence:** `EvaluationRecord.metadata` carries
  `Sample.metadata`, is exposed via `_RecordView.metadata`, and survives
  `re_eval`.
- **Config digests:** `sha256_callable(func, config=...)` hashes normalized source
  plus canonical JSON config; all decorators accept `config=`, `@aggregator`
  options serve as config, and registry/runner/report/ledger verification
  recompute digests using metadata config. `config=None` preserves V1.0 source-only
  digests.
- **Metric error gates:** CLI `run`/`re-eval` emit `status="error"` plus a stderr
  JSON error and exit non-zero when error `MetricResult`s or error
  `MetricReport`s exist unless `--allow-metric-errors`; `verify` rejects such runs
  unless `allow_metric_errors=True`/`--allow-metric-errors`.
- **CLI harness:** `--script` adds its directory to `sys.path`; `--config` (JSON
  file or string) is injected as script global `CONFIG`, `EVALKIT_CLI_CONFIG`,
  and `build_target(config)`; `--summary-only` omits per-sample `metric_results`
  and emits structured `metric_summary`; `compare`/`verify` accept script/config
  options.
- **Score validation:** metric parsing enforces finite scores inside
  `MetricSpec.value_range` with errors locating sample and metric; `MetricSpec`
  validates finite `low <= high` ranges.
- **Runner timeout docs:** `LocalRunner` docstring and USAGE state that timeouts
  mark records `timeout` without cancelling daemon worker threads; use
  `MultiprocessingRunner` for hard timeouts.
- **Target fingerprint protocol:** targets may define `__evalkit_fingerprint__`
  (or legacy `fingerprint` attribute) or pass explicit `target_fingerprint`;
  objects that cannot be canonically serialized and have no protocol raise
  `SchemaError` instead of hashing `repr`.
- Version bumped to `1.0.2`; `schema_version` stays `1.0.0` because added fields
  are optional/defaulted and old records remain loadable (strict verify rejects
  missing locking fields).

## Consequences

- Positive: content/config/aggregation/error failures cannot silently pass
  `compare`, resume, CLI, or `verify`; metadata is traceable end to end; scripts
  and large runs are easier to operate.
- Negative: strict verify is stricter than 1.0.x and requires explicit opt-in
  flags for offline verification and error-tolerant reruns.
- Negative: aggregator option/component config digests changed, so previously
  locked benchmark manifests referencing those components must be regenerated.
- Negative: non-canonical target objects now fail closed unless they implement
  `__evalkit_fingerprint__` or pass `target_fingerprint`.
- Follow-up: source comment/formatting still affects callable digests; a stable
  manual digest/override mechanism and source AST normalization remain open.
- Follow-up: legacy executions without `sample_fingerprint` cannot be upgraded
  in place for strict verify.

## Alternatives considered

| Alternative | Why rejected |
| --- | --- |
| Delete unimplemented MetricSpec fields/aggregator instead of finishing semantics | Report aggregation was already implemented and contractually promised (AC-10); finishing compare is less breaking and closes the reported gap. |
| Keep mean fallback on missing weight/tp/fp/fn | Silent fallback hides misconfigured metrics and violates the fail-closed promise; explicit `MetricReport(status="error")` preserves visibility. |
| Resolve `compare` aggregators only in CLI | Python API consistency requires ledger/compare to share the same semantics as `build_report`. |
| Require `sample_fingerprint` as a mandatory schema field | Old records would fail validation on load; optional with strict verification/backfill keeps migration possible. |
| Fold config into artifact_id only | Repeats the plugin-specific workaround and does not bind digest/registry verification; explicit `config` belongs in the digest. |
| Keep `repr` fallback for targets | Memory-address-dependent hashes are not reproducible; fail closed with a documented protocol. |
| Require all verify callers to load scripts | Offline/audit verification is a valid use case; explicit `--allow-unresolved` preserves it without weakening defaults. |

## Approval and evidence

- Approval: not approved (implementation agent cannot approve on owner's behalf)
- Evidence: [TASK-009](../tasks/TASK-009-fail-closed-hardening.md), [EVIDENCE-021](../evidence/EVIDENCE-021-fail-closed-hardening.md)
