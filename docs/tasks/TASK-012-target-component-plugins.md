# TASK-012 — Locked target adapter components and entry-point resolution

Owner: repository owner
Protocol: v2
Type: feature
Tier: T2
Tooling: repo-native (client=dsh-pi, date=2026-12-21)
Risk: medium
Design status: draft (approval by: none recorded; design source: session request plus SPEC-001/ARCH-001/ADR-005)
Implementation: implemented
Verification: passed
Evidence: unknown
Evidence refs: EVIDENCE-030, EVIDENCE-031, EVIDENCE-032
Supersedes: none
Superseded by: none

## Objective

Add upstream EvalKit support for locked target adapter plugins so downstream
projects can use `evalkit run --benchmark ... --plugin my_project` (and
`evalkit run --plugin my_project`) without keeping a thin local
`target_entry.py` script, while preserving legacy `--script` namespace target
behavior. Add a `target` component kind and `@target` factory decorator,
optional locked `target` refs in declarative benchmarks, target provenance in
`RunManifest`, strict-lock verification/CLI resolution, `--timeout-s` per-sample
timeout wiring for live pipeline migration, explicit `--strict-lock` acceptance
on `verify`, contract/e2e tests, and SPEC/ARCH/ADR/USAGE/README documentation.
Bump `evalkit-core` to 1.0.5; do not publish or commit.

## Acceptance conditions

- AC-1: `ComponentKind`/`COMPONENT_KINDS` include `target`; `@target` registers an adapter factory whose source/config digest is locked; `resolve_target(component, registry=..., strict_lock=..., config=...)` constructs the runtime target and returns `(target, ComponentRecord)`.
- AC-2: `BenchmarkSpec` accepts an optional locked `target: ArtifactRef`; `run_benchmark` resolves it with strict lock before inference, constructs the target with optional `target_config`, records `RunManifest.target`, and uses the target ref digest as the default fingerprint when the runtime target has no explicit fingerprint protocol; passing a separate target with a declared target fails closed.
- AC-3: CLI target resolution supports Benchmark-declared locked targets, explicit `--target`/`--target-version`, `--plugin`-selected or script `@target` components, and legacy script `target`/`TARGET`/`build_target(config)` fallback; `--config` is forwarded to factories; multiple candidates fail with a clear ambiguity error.
- AC-4: `strict_lock` `verify` resolves/re-hashes non-null `manifest.target` refs; tampered target refs fail with `DigestMismatchError` before inference; missing/unresolvable target components fail closed unless explicit `--allow-unresolved` applies.
- AC-5: Contract and CLI e2e tests cover registry/benchmark target locking, entry-point plugin run+verify without `--script`, plugin unique target selection, and script `@target` with benchmark; legacy tests remain green.
- AC-6: SPEC-001, ARCH-001, ADR-005, USAGE, README, and AGENTS trace the feature; full pytest suite, docs link/path/ID checker, and `git diff --check` pass; no network publish or git commit is performed.
- AC-7: CLI `evalkit run --timeout-s <seconds>` forwards the per-sample timeout into runner/runtime_config_digest, and `evalkit verify` accepts explicit `--strict-lock` while remaining strict; contract/e2e tests cover timeout isolation and verify flag compatibility.

## Scope

- Target entities: `SPEC-001`, `ARCH-001`, `ADR-005`, `TASK-012`, `EVIDENCE-030`, `EVIDENCE-031`, `EVIDENCE-032`
- ChangeSet: n/a（EPE CLI 未安装）
- Write scope: evalkit/core/{registry,decorators,__init__,contracts,runner,ledger,benchmark}.py, evalkit/__init__.py, evalkit/cli/main.py, evalkit/pyproject.toml, evalkit/tests/contract/test_target_component_contract.py, evalkit/tests/e2e/test_target_plugin_cli_e2e.py, SPEC.md, docs/architecture/ARCH-001-evalkit-v1.md, docs/adr/ADR-005-target-component-plugins.md, docs/USAGE.md, README.md, AGENTS.md, docs/tasks/TASK-012-target-component-plugins.md, docs/evidence/EVIDENCE-030-target-component-tests.md, docs/evidence/EVIDENCE-031-target-component-docs.md, docs/evidence/EVIDENCE-032-target-component-diff.md
- Protected paths: `LICENSE`, `.gitignore`, `evalkit/core/contracts.py` (owner request recorded in session; formal approval record pending), existing task/evidence records (except this task's new records)
- Dependencies: existing pydantic/PyYAML/pytest; no new dependency

## Design notes (design → code)

- `@target` decorates a callable factory; `call_target_builder` passes `config` by positional/keyword only when the signature accepts it, otherwise calls with no arguments. Decorated source/config stays inside the existing `sha256_callable`/`ArtifactRef` lock rather than creating a new hashing path.
- `BenchmarkSpec.target` and `RunManifest.target` are optional and default to `None`, so existing benchmark YAML and persisted V1 manifests remain loadable. `run_benchmark` rejects a separate `target`/`target_ref` when the spec declares a locked target; strict `verify` appends the target ref to the same registry re-hash checks as dataset/test/evaluator/metric.
- CLI precedence protects strict benchmark locks first, then explicit target selection, plugin/script `@target` components, and finally legacy script namespace targets. `--plugin` target lookup uses the existing artifact-id prefix convention and requires uniqueness to avoid silent mis-selection.
- Target fingerprint precedence remains explicit override, target protocols (`__evalkit_fingerprint__`/`fingerprint`), locked target ref digest for component targets, then existing object/callable behavior. Legacy script targets keep `target=null` and their prior fingerprinting behavior.
- ADR-005 records the rejected local wrapper CLI/thin script alternatives; ADR is linked from AGENTS and task evidence.

## Trace table (code → design)

| Entity | Implementation | Verification |
| --- | --- | --- |
| SPEC-001 | target behavior, contracts table, AC-19 | EVIDENCE-030/031 |
| ARCH-001 | RunManifest target field, benchmark YAML/CLI/runtime semantics, target fingerprint/verify sections | EVIDENCE-031 |
| ADR-005 | target component decision and alternatives | EVIDENCE-031 |
| TASK-012 | this record | EVIDENCE-030/031/032 |

## Baseline / reproduction

Baseline: `master` at `f8045d5` (`evalkit-core` 1.0.4), 72 tests passing. Observed gap in the pasted downstream proposal: EvalKit 1.0.x CLI resolved `target` only from `--script` namespace even with `--benchmark`, so a declarative benchmark could not run from entry-point plugins alone without a local `target_entry.py` wrapper. No target component kind, `@target` decorator, locked target ref in BenchmarkSpec/RunManifest, or plugin/CLI target verification existed.

## Verification

| Check | Command | Result | Evidence |
| --- | --- | --- | --- |
| Full contract + e2e suite | `.venv/bin/python -m pytest -q evalkit/tests/` | passed (77 passed, exit 0) | EVIDENCE-030 |
| Docs links/paths/IDs | `python3 scripts/check-docs-links.py --root . --check-ids AGENTS.md SPEC.md README.md docs` | passed (exit 0) | EVIDENCE-031 |
| Whitespace check | `git diff --check` | passed (exit 0) | EVIDENCE-032 |

## Risks / open questions

- This is a contract extension (new component kind and optional manifest field); downstream code generating locked fixtures must use the new `evalkit-core` 1.0.5. Old manifests load with `target=null`, but new target-locked runs require the target component to be available for `verify` (or explicit `--allow-unresolved`).
- Target factories that expect unpacked keyword arguments are not supported; they receive one optional mapping (or no argument). Factory call errors propagate fail-closed before sample execution.
- Owner approval is not recorded for protected `evalkit/core/contracts.py` or the release; design status remains `draft`, evidence validity remains `unknown`, and no PyPI release/commit was performed.
