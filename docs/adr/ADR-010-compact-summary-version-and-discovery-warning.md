# ADR-010 — Compact `--summary-only`, top-level `--version`, and duplicate builtin warning

Status: draft (owner feedback recorded in session; formal approval pending)
Related: SPEC-001, ARCH-001, TASK-033

## Context

A downstream review of `evalkit-core` 1.2.3 identified three remaining CLI/API
gaps:

1. `evalkit run --summary-only` still emitted ~40 KB, including per-run
   `scores`/`details`, `metric_summary` `details`, and duplicated `report`
   blocks (`summary.report`, top-level `report`, and `reports`).
2. `evalkit --version` failed with a missing-command error, forcing callers to
   import `evalkit.__version__` manually.
3. Plugins that manually called `register_builtin_target_test()` before
   `register_components()` duplicated the now-default built-in registration
   without any migration signal.

These change CLI JSON output and CLI/API diagnostics, so they are recorded as
a contract change before implementation.

## Decision

- Add a top-level `evalkit --version` argparse action printing
  `evalkit <version>` and exiting 0 without requiring a subcommand.
- Make `run --summary-only` and `re-eval --summary-only` compact:
  - omit per-run `scores` and `details` from comparison `per_run` entries;
  - omit `sample_ids` from `paired` statistics;
  - omit `details` from `metric_summary` entries;
  - omit top-level `report`/`reports` and embedded `summary.report`;
  - keep `status`, `run_id`/`run_ids`, `manifest`, `manifest_path`,
    `summary` metrics/statistics, `seed_consumed`, `metric_summary`,
    `metric_error_count`, `metric_results` omission, `report_path`, and
    `slurm` diagnostics when present.
  Full output remains unchanged and the complete report stays on disk at
  `report_path`.
- In `register_components(..., include_builtin=True)`, detect that the built-in
  `target_predict` test was already registered on the target registry and
  emit one `DeprecationWarning` per registry; advise removing the manual
  `register_builtin_target_test()` call or passing `include_builtin=False`.

## Alternatives

| Alternative | Why rejected |
| --- | --- |
| Add a separate `--compact`/`--metrics-only` flag and leave `--summary-only` verbose | `--summary-only` is already documented as the compact script/CI surface; making it actually compact avoids two overlapping knobs. |
| Keep per-run `scores` in summary-only and rely on `--output` + jq filtering | Pumping tens of KB through CI streams and logs is the reported pain; trimming at source is cheaper and predictable. |
| Fail closed on duplicate built-in registration | The registry is intentionally idempotent and existing plugins still work; a one-time migration warning is enough. |
| Always warn inside `register_builtin_target_test` | CLI and built-in discovery call it internally; warning there would be noisy and non-actionable. |

## Consequences

- Downstream CI can consume `--summary-only` JSON without stripping samples and
  duplicated reports; audit tools read `report_path` when details are needed.
- Scripts can pin/check `evalkit --version` directly.
- Plugins get one actionable deprecation warning per registry; generated
  project templates already rely on the default built-in registration.
