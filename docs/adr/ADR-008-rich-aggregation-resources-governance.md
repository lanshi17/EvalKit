# ADR-008 — Rich aggregation, paired compare, resource components, and governance CLI

Status: draft (owner request recorded in session; formal approval pending)
Related: SPEC-001, ARCH-001, TASK-020, TASK-021, TASK-022, TASK-023, TASK-024, TASK-025

## Context

The P0 batch (ADR-007) closed the dataset/target config, external resource ref,
and standard target protocol gaps. The remaining P1/P2 feedback identified:

1. custom aggregators only receive `list[float]` and cannot inspect
   `MetricResult.details`, sample metadata, weight/status; `weighted_mean` hard
   codes `details.weight` and empty/zero-denominator behavior; `compare` only
   reports per-run means/CI without sample-level paired diff;
2. ontology/resource releases must be locked into evaluator/metric component
   identity and manifests, with a reusable closure/cache handle;
3. plugins maintain private `_COMPONENTS` lists and `__evalkit_*` metadata
   wiring manually;
4. runner has no retry/cancel hooks and downstream targets reimplement HTTP
   retries, preflight, idempotent request IDs, and failure classification;
5. CLI lacks `lock`/`validate`/`components` governance commands;
6. downstream scripts hand-roll staged artifact digest/containment/pinning
   checks that are generic infrastructure.

## Decision

### Rich aggregation and paired compare (`TASK-020`)

- Extend `MetricSpec` with optional defaulted fields: `weight_key="weight"`,
  `empty_policy="skipped"` (`skipped|zero|one|error`),
  `zero_denominator_policy="auto"` (`auto|error|zero|one|skipped`); expose the
  same keywords on `@metric`. Defaults preserve existing behavior except
  `micro_f1` with zero denominator keeps its historical `0.0` default via
  `auto` (explicit `skipped`/`error`/`one` opt-in).
- Custom aggregators declaring a parameter named `records` receive
  `AggregatorRecord` items (sample_id, metric ref, status, score, details,
  sample metadata, input, reference); aggregators declaring `scores` keep the
  legacy `list[float]` interface. `build_report(..., evaluations=...)` supplies
  sample context; `eval_run`/`re_eval` pass persisted evaluations.
- `compare` adds `paired` sample-level diff on `MetricComparison` when exactly
  two runs are compared: `definition="candidate - baseline"`, matched sample
  IDs where both scores are finite, mean diff, population std, t-based 95% CI,
  and n. Existing mean/std/CI fields remain unchanged.

### Resource components and resolver cache (`TASK-021`)

- `@metric`, `@evaluator`, and `@aggregator` accept `resources=` metadata;
  resource refs participate in `sha256_callable(..., resources=...)` and thus
  component digests, and are validated/merged into `RunManifest.resources`
  during `eval_run`/`run_benchmark`.
- `ResourceResolver` resolves fail-closed, memoizes loaded values by resource
  digest, and exposes `closure(resources)` for dependency-closure resolution;
  existing `resolve_resource`/`validate_resources` remain public.

### Public component discovery (`TASK-022`)

- `collect_components(module_or_package_or_iterable)` returns public
  `ComponentRecord`s without private attribute wiring at call sites, and fails
  closed on conflicting duplicate ids; `register_components(registry, *sources)`
  performs bulk registration into a chosen or default registry.

### Runner retry/cancel and optional HTTP target (`TASK-023`)

- `Runner`/`LocalRunner`/`MultiprocessingRunner` accept `max_retries` and
  `retry_backoff_s`; failed samples are retried with exponential backoff and
  runtime config digest records non-default retry settings. `cancel()` sets a
  cooperative cancellation event; pending samples (and terminated MP workers)
  become failed `Cancelled` records.
- Optional `evalkit.remote.HttpTarget` implements the standard target protocol
  over HTTP JSON with `preflight()`, deterministic idempotent
  `X-EvalKit-Request-Id`, bounded retries on 429/5xx/network errors, failure
  classification (`preflight|client|server|network|timeout|protocol`), usage
  passthrough, and a stable fingerprint. It is a root optional helper, not part
  of `evalkit.core` purity surface.

### Governance CLI (`TASK-024`)

- `evalkit lock --benchmark ... [--output ...|--check|--write]` locks missing
  component digests from the registry, computes missing resource digests from
  `--resource-base-dir`, validates the resulting `BenchmarkSpec`, and either
  writes canonical YAML or fails closed with `StaleBenchmarkLock`.
- `evalkit validate --benchmark ...` resolves all refs/digests (including
  metrics derived from evaluators and resources) and evaluates only the dataset
  (with `--config` override) to report sample count and content digest without
  executing targets.
- `evalkit components list|describe [ID]` enumerates/describes registry
  components with `--kind/--version/--plugin/--script` filters.

### Content-addressed artifact store (`TASK-025`)

- `evalkit.core.store.ContentAddressedStore` stores bytes/files under
  `objects/sha256/<ab>/<cd>/<hex>` with digest verification on read/verify,
  conflict-safe atomic writes, `export`, `snapshot`, `pin`, `verify_pinned`, and
  explicit `clear`. Path containment is structural (digest path only).

## Alternatives

| Alternative | Why rejected |
| --- | --- |
| Change all custom aggregators to receive `records` only | Breaks existing `@aggregator(scores)` components; signature-based dispatch preserves the legacy interface and labels the chosen interface in report details. |
| Always default `zero_denominator_policy="skipped"` | Changes `micro_f1` historical `0.0` behavior for existing locked benchmarks; `auto` preserves compatibility while explicit policies are fail-closed/opt-in. |
| Keep resource refs as evaluator metadata only | Component digests would not distinguish metrics bound to different ontology releases; including sorted resource refs in the component digest and manifest closes that gap. |
| Put HTTP client logic in `evalkit.core` | Core stays transport/domain neutral; `evalkit.remote` is an optional helper reusing public contracts. |
| Make CLI `lock` rewrite files by default | Governance command must fail closed on stale locks in CI; writing requires `--output`/`--write`. |
| Store artifacts inside ledgers only | Content addressing is reusable infrastructure with independent pin/verify semantics; ledgers can reference digests without owning files. |

## Consequences

- Positive: rich aggregators expose sample/result context; denominators and
  empty sets are configurable; paired diffs give sample-level comparison;
  ontology resources lock component identity/manifest; discovery API removes
  plugin boilerplate; retries/cancel and HTTP adapter reduce downstream custom
  transport code; CLI governance and artifact store cover our own operational
  scripts.
- Negative: new optional `MetricSpec` fields change serialized metric metadata
  for newly decorated metrics (old metadata still loads with defaults);
  `compare` results gain a `paired` field for two-run comparisons; non-default
  retry settings change runtime config digests of new runs only; component
  digests change for components that declare `resources`.
- Version staged at `1.2.0`; tag/publish remains an owner action.
