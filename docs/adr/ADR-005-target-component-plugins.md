# ADR-005 — Locked target adapter components and plugin resolution

Status: draft (owner request recorded in session; formal approval pending)
Related: SPEC-001, ARCH-001, TASK-012

## Context

Downstream projects need to run declarative benchmarks with `evalkit run
--benchmark ... --plugin my_project` without keeping a local `target_entry.py`
script just to expose `target` / `build_target`. Before this decision, target
objects only came from the `--script` namespace, even though datasets, tests,
evaluators, metrics, and aggregators were registry components with locked
`ArtifactRef`s. A local wrapper CLI would create a second orchestration layer
outside EvalKit and was rejected.

## Decision

- Add `target` to `ComponentKind` / `COMPONENT_KINDS` and export a `@target`
  decorator. The decorated callable is a target adapter factory: CLI/run config
  is passed when its signature accepts it, and the returned object is passed to
  tests. The factory source and explicit `config=` participate in its locked
  `ArtifactRef.digest`.
- Add an optional locked `target: ArtifactRef` to `BenchmarkSpec` and an
  optional `target: ArtifactRef | None` to `RunManifest`. `run_benchmark`
  resolves the declared target with strict lock before inference and records the
  ref in the manifest; strict `verify` resolves and re-hashes it like other
  locked components.
- Resolve CLI targets in this order: Benchmark-declared target ref (cannot be
  overridden), explicit `--target`/`--target-version`, plugin-prefix or script
  `@target` component, then legacy script namespace
  `target`/`TARGET`/`build_target(config)`/`make_target(config)`. `--config` is
  forwarded to the target factory.
- When no explicit `target_fingerprint` is supplied and the runtime target has
  no `__evalkit_fingerprint__`/`fingerprint` protocol, fall back to the locked
  target ref digest for `RunManifest.target_fingerprint`. Legacy script targets
  retain their previous fingerprint behavior and have `target=null`.

## Alternatives

- Keep only the thin `target_entry.py` script. Rejected as the long-term design
  because it preserves an EvalKit-external orchestration entry for every
  project; retained as a compatible fallback.
- Let `evalkit run --benchmark` resolve targets through an ad hoc local wrapper
  CLI. Rejected because it duplicates runner/ledger/report orchestration and
  bypasses strict lock and `verify`.
- Store target provenance only in `target_fingerprint`. Rejected because a
  digest cannot be resolved/re-verified by `evalkit verify` without artifact id
  and SemVer; the optional manifest ref keeps strict verification auditable.

## Consequences

- Existing manifests without `target` load with `target=None`; old runs remain
  verifiable using their existing script/plugin component definitions.
- Target factories must accept optional config (or no parameters); unsupported
  call signatures fail closed with `TypeError`/`SchemaError` during target
  construction, before sample execution.
- Registry target components are plugin code; `core` gains no domain logic and
  the AST purity gate remains unchanged.
