# ADR-006 — Target config semantics and component-resolution boundary

Status: draft (owner request recorded in session; formal approval pending)
Related: SPEC-001, ARCH-001, TASK-016, ADR-005

## Context

A downstream review of `evalkit-core` 1.0.8 raised four design questions and one
release-experience gap:

1. 1.0.8 moved `resolve_target`/`call_target_builder` from
   `evalkit.core.runner` to `evalkit.core.targets`. Public imports from
   `evalkit` / `evalkit.core` still work, but downstream code using
   `from evalkit.core.runner import resolve_target` raises `ImportError`.
2. `@target(config=...)` only enters component metadata and the locked
   `ArtifactRef.digest`; the factory is invoked with the runtime config from
   CLI `--config` or `run_benchmark(target_config=...)`. Nothing is merged,
   which is not obvious from the API name.
3. `evalkit/core/targets.py` still imports `resolve_component` from `runner.py`,
   so component resolution remains owned by the execution module.
4. `call_target_builder` forwarded config to the first positional parameter of
   any kind; factories with ordinary positional parameters could receive config
   accidentally.
5. Releases were traceable only through commits/tasks/evidence; no changelog or
   migration note was linked from the PyPI description.

## Decision

- **Deep-import policy:** public import paths are `evalkit` and `evalkit.core`.
  Keep `call_target_builder`/`resolve_target` absent from `runner.py` (TASK-015
  boundary decision and its reverse contract test); document the migration
  from `evalkit.core.runner` to `evalkit.core.targets` in `docs/USAGE.md` and
  `CHANGELOG.md` instead of restoring a deprecated re-export.
- **Component-resolution boundary:** move `resolve_component` into
  `evalkit/core/registry.py` (exported in its `__all__`). `targets.py`,
  `benchmark.py`, `ledger.py`, and `evalkit/runtime_slurm/runner.py` import it from
  `registry`; `runner.py` re-exports the same function in its namespace and
  `__all__` so existing `from evalkit.core.runner import resolve_component`
  callers keep working unchanged.
- **Target config semantics:** decorator `config=` remains the *locked*
  component config (metadata + digest only) and is never merged into runtime
  config. *Runtime* config comes only from CLI `--config`,
  `run_benchmark(target_config=...)`, or `resolve_target(config=...)`, and is
  what the factory receives. No implicit override/default merge (ambiguous and
  digest-affecting). Document both roles in the `@target` docstring,
  `SPEC.md`, and `docs/USAGE.md`.
- **Factory invocation protocol:** `call_target_builder` forwards runtime config
  only when the signature has a parameter named `config` (positional-only,
  positional-or-keyword, or keyword-only) or `**kwargs`. Other named positional
  parameters are never filled with config; required parameters that remain
  unsatisfiable fail closed with `SchemaError` before invocation. Callables
  whose signature cannot be inspected keep the existing `builder()` behavior.
- **CLI target precedence:** document the precedence as an explicit matrix and
  pin it with table-driven tests: Benchmark-declared locked target (rejects
  `--target`/`--target-version`)
  > explicit `--target` (optionally `--target-version`)
  > legacy script namespace (only when no `--plugin` and no `--target-version`)
  > `@target` component selection (plugin-prefix filtered or script component
  preferred; unique candidate auto-selected, ambiguous raises)
  > legacy fallback (including plugin mode with no matching component)
  > `None`/error. Supplying `--target-version` disables legacy lookup.
- **Release experience:** add root `CHANGELOG.md` covering 1.0.0 through 1.0.9
  (including the 1.0.8 deep-import migration note) and link it from `README.md`
  and the PyPI package README using an absolute GitHub URL. Stage version
  `1.0.9` in `pyproject.toml`/`__init__.py`; tagging and publishing remain a
  separate owner action.

## Alternatives

| Alternative | Why rejected |
| --- | --- |
| Restore a `DeprecationWarning` re-export in `runner.py` | Reverses TASK-015 AC-1 and its existing negative contract test; public API is `evalkit`/`evalkit.core`, and migration documentation covers deep imports without reintroducing the boundary violation. |
| Auto-merge decorator `config=` into runtime config | Merge precedence (override/default/deep-merge) is ambiguous, changes runtime behavior, and could alter digests of already locked targets; documenting locked vs runtime config keeps 1.0.8 components intact. |
| Keep `resolve_component` in `runner.py` | `targets.py` would keep depending on the execution module; moving it to `registry.py` gives one home while a runner re-export preserves compatibility. |
| Keep forwarding config to any positional parameter | Accidental binding hides protocol mistakes; exact-name/`**kwargs` recognition with fail-closed `SchemaError` is observable and testable. |
| Release notes only on the docs site | `evalkit-core` PyPI description links the repository; a tracked `CHANGELOG.md` is reviewable and versioned with code. |

## Consequences

- Positive: `targets.py` depends on `registry` only; factory protocol fails
  closed; CLI precedence and config semantics are documented and tested;
  migration and release history are discoverable from the repository and PyPI.
- Negative: `@target` factories declaring required parameters not named
  `config` (and no `**kwargs`) that previously received config positionally now
  raise `SchemaError`; 1.0.9 must still be published by the owner.
- Compatibility: public `evalkit` / `evalkit.core` imports and
  `evalkit.core.runner.resolve_component` are unchanged; deep imports of
  `resolve_target`/`call_target_builder` from `evalkit.core.runner` remain
  removed (use `evalkit.core.targets`).
