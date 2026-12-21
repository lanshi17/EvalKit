# ADR-004 — Fail-closed integrity presence and verification docs for V1.1.1

Status: proposed
Date: 2026-12-21
Deciders: repository owner (feedback from evalkit-core 1.0.2 integration), implementing agent
Related: TASK-010, SPEC-001, ARCH-001, ADR-003

## Context

Real-queue validation of `evalkit-core` 1.0.2 found that `_verify_integrity`
returned silently when `integrity.json` was absent: deleting the record after a
ledger copy/migration (or intentionally) allowed `evalkit verify` to report
`status: ok` even after tampering with `report.json` or `metrics.jsonl`. This
contradicts the fail-closed promise documented in SPEC/README. The same
validation identified documentation gaps: README's `evalkit verify <RUN_ID>`
example omits the required component definitions or offline opt-out; multi-seed
top-level `report_path` only points to the primary seed; declarative benchmarks
need explicit `target_fingerprint` to bind the cache target; and per-sample
average (`mean`) differs from pooled field-accuracy statistics when an
inapplicable sample is scored as `0.0` instead of `skipped`/`score=None`.

## Decision

- **Missing integrity record fails closed:** under `strict_lock`, if
  `integrity.json` is missing from a run directory, ledger verification raises
  `DigestMismatchError` instead of returning. Unreadable/malformed records and
  file digest mismatches already fail closed. A missing run directory still
  raises `ArtifactNotFoundError`; non-strict reads keep their existing
  compatibility behavior.
- **No silent opt-out:** `allow_unresolved=True`/`--allow-unresolved` bypasses
  only registry component resolution; it does not bypass integrity presence or
  file digest checks.
- **Explicit integrity exemption:** only `allow_missing_integrity=True` /
  `--allow-missing-integrity` may degrade a missing or unreadable
  `integrity.json` (including file-read/JSON-decode failure) to warnings with
  `integrity_checked=false`; structurally malformed records and digest
  mismatches cannot be exempted.
- **Seed propagation:** `Runner.run` accepts `seed`; runner dispatch remains
  backward-compatible with legacy `_dispatch` subclasses, Local/MP workers set
  `current_seed_context()`, and `seed`/`sample_seed` are injected into
  callables declaring those parameters. Built-in RAG/IE adapters forward seed
  context to targets declaring parameters or `__evalkit_seed_consumed__`; legacy
  tests/targets and runners without seed forwarding report
  `seed_consumed: false`. `env_digest` covers runtime environment only;
  dependency/git/asset/HPO digests belong in explicit metadata.
- **Regression coverage:** contract and CLI e2e tests reproduce the reported
  sequence (copy/delete `integrity.json`, tamper `report.json`) and assert
  non-zero/structured `DigestMismatchError`, including with
  `--allow-unresolved`.
- **Documentation clarifications:** README and USAGE show directly runnable
  `verify --script ...` and `verify --allow-unresolved` commands, state that
  strict verification requires `integrity.json`, explain that multi-seed
  top-level `report_path`/`report`/`run_id` describe the primary seed while
  `run_ids`/`reports` cover all seeds, document explicit `target_fingerprint`
  locking for declarative benchmarks, and clarify that `mean`/`macro_f1`
  average valid per-sample scores (including `0.0`) while inapplicable samples
  should be `skipped`/`score=None` and pooled statistics require a custom
  aggregator or `micro_f1`/`details`.
- **Downstream metric口径:** the UltraPhenoCards `upc_field_*_accuracy` dual
  semantics is a downstream metric/script concern, not core logic. Framework
  docs state the generic contract; the downstream script should either return
  `skipped`/`None` for unpaired papers with `missing_policy="skip"`, or keep two
  explicitly labeled fields (per-sample mean vs pooled hits/paired_cases).
- Version bumped to `1.0.3` (awaiting release); schema versions stay `1.0.0` because no schema
  fields change.

## Consequences

- Positive: copied/migrated ledgers that lost `integrity.json` can no longer
  pass strict audit silently; documented verify commands are executable.
- Negative: strict verify on legacy/hand-copied run directories without
  `integrity.json` now fails; callers must restore the integrity record or
  regenerate the run.
- Follow-up: downstream UPC reports should adopt the clarified metric
  aggregation contract or label both fields explicitly.

## Alternatives considered

| Alternative | Why rejected |
| --- | --- |
| Treat missing `integrity.json` as legacy-compatible under strict verify | Directly violates fail-closed semantics and lets tampered ledgers pass; all runs created by save_manifest include the record. |
| Let `--allow-unresolved` skip integrity checks | Offline component resolution is orthogonal to file integrity; allowing one flag to disable both weakens the audit boundary. |
| Change `mean` aggregation to drop `0.0` scores | `0.0` is a valid metric score and dropping it silently corrupts legitimate zero results; exclusion belongs to `missing_policy` and metric status. |
| Modify core report semantics for downstream pooled field accuracy | Pooled ratios are domain metric logic; core stays domain-neutral and already exposes custom aggregators/`micro_f1` details. |

## Approval and evidence

- Approval: not approved (implementation agent cannot approve on owner's behalf)
- Evidence: [TASK-010](../tasks/TASK-010-integrity-fail-closed-docs.md), [EVIDENCE-024](../evidence/EVIDENCE-024-integrity-fail-closed-tests.md)
