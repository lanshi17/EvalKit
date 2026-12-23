# ADR-009 — Feedback batch: target resolution, paired statistics, plans, and failed-run lifecycle

Status: draft (owner feedback recorded in session; formal approval pending)
Related: SPEC-001, ARCH-001, TASK-029, TASK-030, TASK-031, TASK-032

## Context

A downstream user review of `evalkit-core` 1.2.2 identified eight gaps:

1. `eval_run(..., target=...)` silently treated a decorated `@target` builder
   as a target object, producing per-sample dirty executions instead of a
   pre-run error; the CLI and Python API target contracts were not documented
   side by side.
2. Target/factory diagnostics printed to stdout corrupted the CLI's JSON
   output, and there was no `--output FILE` escape hatch.
3. `compare` lacked sample-level paired p-values, bootstrap intervals, explicit
   missing-pair reporting, dataset/fingerprint validation, and Holm/BH
   comparison-family correction.
4. There was no native multi-experiment plan/suite concept for stages, gates,
   matrix expansion/config deduplication, claim-scope separation, blocked or
   external stages, or shared-baseline reuse; governance metadata had to live
   outside the ledger.
5. Failed runs could not be cleanly replaced or pruned, and reusing an existing
   `run_id` produced an unhelpful manifest conflict.
6. `verify` and `compare` lacked `--project`, and component-loading and plugin
   prefix rules were under-documented.
7. `register_components` did not return the built-in `target_predict` test
   record, so `{"test"} <= {record.kind ...}` checks failed.
8. Repeated CLI processes rebuild expensive targets instead of reusing one
   in-process target across multiple configurations.

These changes add manifest fields, CLI commands/flags, and public APIs, so they
are recorded as a contract change before implementation.

## Decision

### Target resolution and CLI JSON safety (`TASK-029`)

- `eval_run(..., target=...)` resolves decorated `@target` builders,
  `ComponentRecord`, and target `ArtifactRef` inputs through `resolve_target`
  (forwarding `target_config`) and records the resolved `target` ref. Explicit
  `target_ref` mismatches, wrong component kinds, and invalid targets for the
  built-in `target_predict` test raise `SchemaError` before dataset evaluation,
  manifest persistence, or sample execution. Plain runtime target instances and
  callables keep the legacy passthrough contract for custom tests.
- The CLI reserves stdout for JSON: component/target/factory stdout is
  redirected to stderr while the JSON response is written through the original
  stdout stream; `--output FILE` atomically writes the same JSON payload.
- `verify`, `compare`, `re-eval`, and `prune` accept `--project` to reuse the
  project's script/plugin/output directory (and scoring defaults where
  applicable). Component loading precedence is: built-in registration,
  installed `evalkit.components` entry points, then `--script` registration;
  explicit component ids beat `--plugin` prefix candidates, which beat
  script-only candidates, which beat all discovered candidates.
- Plugin prefix matching is documented: a component matches `--plugin NAME`
  when its artifact id equals `NAME` or starts with `NAME_` or `NAME.`.
- `register_components(..., include_builtin=True)` registers and returns the
  built-in `target_predict` test record in the complete `ComponentRecord` list;
  `include_builtin=False` preserves source-only registration. The lower-level
  `register_builtin_target_test` keeps returning the locked `ArtifactRef`.

### Paired statistics and comparison families (`TASK-030`)

- New pure module `evalkit.core.stats` exposes `paired_t_test`, deterministic
  `paired_bootstrap` (seeded resampling, percentile CI, centered two-sided
  p-value), `holm`, `benjamini_hochberg`, and `adjust_p_values`.
- `compare` / `compare_family` align samples by `sample_id`, validate shared
  `sample_fingerprint` values fail-closed (`DigestMismatchError`), report
  missing dataset/metric samples explicitly, and attach paired t-test/bootstrap
  statistics and per-run error counts. When `family` or `contrasts` is supplied,
  `ComparisonResult.family` records raw, Holm, and BH p-values plus the selected
  `p_adjusted` and significance flag; metric-level `paired` remains two-run-only
  for backward compatibility.

### Plan/suite orchestration and manifest metadata (`TASK-031`)

- `RunManifest` adds defaulted metadata fields `stage_id`, `experiment_id`,
  `family_id`, `claim_scope`, `confirmatory_allowed`, and `tags`.
  `confirmatory_allowed=True` requires `claim_scope="confirmatory"`; defaults
  keep `schema_version="1.0.0"` and old manifests loadable.
- `evalkit.core.plan` provides frozen models, loader, reference validation, and
  deterministic matrix expansion. `evalkit plan PLAN.yaml` orchestrates active
  stages in dependency order: expands matrix axes with exclusions, deduplicates
  identical effective configurations, reuses healthy persisted runs after
  config/data/scope checks, applies stage gates using family-adjusted p-values,
  blocks dependent stages on failed/blocked/external dependencies, marks
  blocked/external stages explicitly, and writes a coupled report. Targets are
  cached in-process by resolved component/config/fingerprint when
  `reuse_targets` is true. Confirmatory stages cannot reuse exploratory or
  development runs. Gate failures return non-zero exit with `status="gated"`.

### Failed-run lifecycle (`TASK-032`)

- `ExperimentLedger.run_health` classifies `complete`, `failed`, and `corrupt`
  runs from persisted files and execution/metric statuses.
- `ExperimentLedger.prune` validates run ids/directory containment, removes run
  directories, and refuses healthy runs when `only_failed=True`.
- `eval_run`/`run_benchmark` accept `rerun_failed=True` (CLI `--rerun-failed`)
  requiring an explicit `run_id`: failed/corrupt runs are pruned and rerun;
  complete runs are rejected. Same-`run_id` manifest conflicts report differing
  fields, existing state, and remediation (`rerun_failed`/`prune`).

## Alternatives

| Alternative | Why rejected |
| --- | --- |
| Require callers to call `resolve_target` manually | Reproduces the reported 62-sample dirty-execution failure; auto-resolving existing public metadata is additive and keeps runtime instances working. |
| Force all targets to implement `predict` | Breaks legacy custom tests that pass opaque target payloads; pre-flight validation is scoped to the standard built-in test and to component-shaped inputs. |
| Suppress target stdout inside Python API | Python callers may rely on streams; only the CLI JSON protocol must isolate stdout. |
| Fail `compare` on any dataset digest difference | Missing pairs are explicitly reportable governance information; only same-sample fingerprint divergence is a hard integrity error. |
| Put plan orchestration outside core | Stage/gate/claim-scope contracts belong in the ledger plane; keeping them in `evalkit.core.plan` avoids downstream reimplementation and keeps core domain-neutral. |
| Automatically promote development runs for confirmatory reuse | Would violate claim-scope separation; confirmatory stages must run or reference confirmatory-allowed manifests. |
| Delete failed runs implicitly on conflict | Silent deletion is destructive; explicit `prune` and opt-in `--rerun-failed` keep the ledger auditable. |
| Change `register_builtin_target_test` return type | Existing callers and locked-ref helpers expect `ArtifactRef`; returning the complete list from the bulk helper satisfies discovery checks without breaking the lower-level API. |

## Consequences

- Positive: target builders work through the Python API and fail early; CLI
  JSON is parseable even when targets print diagnostics; paired/family
  statistics and Holm/BH correction are available natively; plans express
  staged multi-arm experiment coupling, claim scopes, gates, blocked/external
  boundaries, and target reuse; failed runs have explicit lifecycle tools.
- Negative: new manifest fields change newly written manifests (old manifests
  load with defaults); CLI `ComparisonResult.as_dict()` adds a `family` key;
  `register_components` now returns one extra `ComponentRecord` by default;
  `run_health`/`prune` intentionally treat corrupt/incomplete directories as
  failed for cleanup.
- Version staged at `1.2.3`; tag/publish remains an owner action.
