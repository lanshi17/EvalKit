# ADR-007 — Runtime configs, locked external resources, and standard target protocol

Status: draft (owner request recorded in session; formal approval pending)
Related: SPEC-001, ARCH-001, TASK-017, TASK-018, TASK-019

## Context

A downstream integration of `evalkit-core` 1.0.x identified three P0 gaps:

1. `@dataset` factories are always invoked with zero arguments, so downstream
   tests inject samples through module-level `ContextVar` overrides and
   environment variables. `BenchmarkSpec` also cannot declare
   `dataset_config`/`target_config`; runtime config reaches only target
   factories through `run_benchmark(..., target_config=...)`.
2. External assets (gold manifests, HPO releases, cohort locks) are duplicated
   into every sample or stuffed into the free-form `judge_config` dictionary;
   `RunManifest` has no first-class, hash-verified resource references.
3. The execution runner invokes test callables generically, but core defines no
   standard target protocol or built-in "call target for each sample" test;
   every plugin ships copy-pasted sample/target dispatch boilerplate.

All three change observable contracts (`BenchmarkSpec`, `RunManifest`,
`evalkit.core` public API), so they are recorded together before
implementation.

## Decision

### Runtime configuration (`TASK-017`)

- Add optional `dataset_config` and `target_config` mapping fields to
  `BenchmarkSpec` and `RunManifest` (default `None`, `schema_version` stays
  `1.0.0`). Add `dataset_config`/`target_config` keywords to `eval_run` and
  `run_benchmark` (plus `--config` remains the CLI runtime config for both).
- Precedence: explicit call argument (including CLI `--config`) overrides the
  Benchmark declaration; `None` falls back to the declared value. Configs are
  validated as canonically serializable mappings and recorded verbatim in
  `RunManifest` (manifest identity therefore locks them).
- Dataset factories use the same runtime-config invocation protocol as target
  factories: forward runtime config only through a parameter named `config` or
  `**kwargs`; unsupported required parameters fail closed with `SchemaError`.
  Shared helper moves to `evalkit/core/factories.py`; `call_target_builder`
  keeps its public name and behavior.
- Old manifests without the new fields load unchanged (defaults `None`);
  `re_eval` copies the fields through `model_copy`.

### Locked external resources (`TASK-018`)

- Add `ResourceRef` contract to `evalkit/core/contracts.py`:
  `resource_id` (artifact-id pattern), non-empty `version`, relative POSIX
  `path` (no absolute paths, `.`, or `..` segments), `digest`
  (`sha256:<64 hex>`), `schema_version`. Unique `resource_id` per benchmark or
  manifest.
- Add `resources: list[ResourceRef]` (default `[]`) to `BenchmarkSpec` and
  `RunManifest`; strict verify re-checks recorded resource digests.
- Add `evalkit/core/resources.py`:
  `resolve_resource(ref, base_dir=None)` resolves the path inside the base
  directory (containment enforced after symlink resolution), requires a regular
  file (`ArtifactNotFoundError` if missing), and verifies the SHA-256 digest
  (`DigestMismatchError` on mismatch; malformed refs raise `SchemaError`).
  `validate_resources` deduplicates identical refs, rejects conflicting
  duplicate `resource_id` values, and resolves every resource before inference.
- Resource paths are resolved relative to process cwd unless
  `resource_base_dir` is supplied to `run_benchmark`/`eval_run`/`verify_run`
  (CLI exposes `--resource-base-dir` for `run` and `verify`). `allow_unresolved`
  in strict verify may skip a missing resource file but never a digest mismatch.
- `judge_config` remains judge-specific; resource declarations no longer need
  to be copied into samples or free-form metadata.

### Standard target protocol and built-in test (`TASK-019`)

- Promote the runner's sample view to public `SampleView` in
  `evalkit/core/contracts.py` (attribute + mapping access for `sample_id`,
  `input`, `reference`, `metadata`).
- Define runtime-checkable `Target` protocol in `evalkit/core/targets.py`:
  `predict(sample: SampleView) -> Mapping[str, Any]`; callable targets receive
  the same `SampleView`. `predict_with_target(target, sample, *, seed=None,
  sample_seed=None)` performs dispatch (`target.predict` preferred, then
  callable target), forwards seed/sample_seed only when the target method
  declares them, rejects non-mapping/async predictions with `SchemaError`, and
  preserves reserved `usage`/`trace` keys for the runner.
- Provide a built-in generic test callable `target_predict(sample, target)`:
  reads `current_seed_context()` and delegates to `predict_with_target`,
  forwarding seed context. Expose `builtin_target_test_ref()` (artifact id
  `target_predict`, version `1.0.0`, source digest) and
  `register_builtin_target_test(registry)`; the CLI registers it in each
  registry so benchmarks/plugins can reference it without custom boilerplate.
  The callable also carries `__evalkit_ref__`/kind/metadata so it can be
  passed directly to `eval_run` without touching the global default registry.
- Move seed context helpers (`derive_sample_seed`, `call_with_seed`,
  `current_seed_context`, `test_consumes_seed`, `target_consumes_seed`) into
  `evalkit/core/seeds.py`; `runner.py` re-exports them unchanged for backward
  compatibility, and `target_consumes_seed` also inspects `predict`.
- Target fingerprint conventions (`__evalkit_fingerprint__`/`fingerprint`/ref
  digest fallback) and execution trace/usage conventions remain unchanged.

## Alternatives

| Alternative | Why rejected |
| --- | --- |
| Reuse `judge_config` for dataset/target runtime configs and resources | Mixes unrelated concerns, is not validated per component, and already caused per-sample duplication; explicit fields fail closed and appear in manifest identity. |
| Pass dataset config positionally to any dataset parameter | Ambiguous and breaks existing zero-arg datasets; shared named-`config`/`**kwargs` protocol keeps dataset and target behavior identical. |
| Allow absolute resource paths in `ResourceRef` | Breaks manifest portability/auditability; relative paths plus containment check keep resources repository-local and verifiable. |
| Auto-register the built-in test in `default_registry` at import | Global import side effects would change registry discovery/ambiguity behavior for existing users; explicit helper plus CLI registration keeps behavior opt-in. |
| Keep sample view and seed context private to `runner.py` | The generic target test and downstream plugins need the shared view/seed contract without importing runner internals; shared modules remove the circular dependency. |

## Consequences

- Positive: datasets can receive runtime config (including injected samples)
  without `ContextVar`/env hacks; benchmark configs and external assets are
  locked in manifests; strict verify re-hashes resources; plugins can delete
  generic prediction-test boilerplate and rely on a documented target protocol.
- Negative: new optional manifest fields change serialized manifest shape for
  new runs (old manifests still load; optional defaults keep `schema_version`
  `1.0.0`); resource paths default to cwd at run/verify unless
  `resource_base_dir` is passed; `target_consumes_seed` now reports true for
  targets whose `predict` declares seed parameters.
- Compatibility: existing zero-arg `@dataset`/`@target` factories, old
  manifests, existing runner seed re-exports, and plugin entry points remain
  valid.
- Version staged at `1.1.0`; tag/publish remains a separate owner action.
