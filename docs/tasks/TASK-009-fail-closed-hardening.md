# TASK-009 — Fail-closed reproducibility hardening from evalkit-core 1.0.0 integration feedback

Owner: repository owner
Protocol: v2
Type: bugfix
Tier: T3
Tooling: repo-native (client=dsh 0.3.0-rc.4, date=2026-12-21)
Risk: high
Design status: draft (approval by: none recorded; design source: SPEC-001/ARCH-001 plus ADR-003)
Implementation: implemented
Verification: passed
Evidence: unknown
Evidence refs: EVIDENCE-021, EVIDENCE-022, EVIDENCE-023
Supersedes: none
Superseded by: none

## Objective

Fix the fail-closed and reproducibility gaps reported after an evalkit-core 1.0.0
integration (UltraPhenoCards-Eval): make MetricSpec aggregation/missing policy
and custom aggregators effective in `compare` as well as `Report`; lock dataset
content and per-sample input/reference fingerprints into manifests, resume and
verify; make strict `verify` fail on unresolved manifest components with an
explicit offline opt-out; persist `Sample.metadata` into evaluations; include
explicit component config/options in digests; make CLI run/re-eval exit non-zero
and verify reject on metric errors; improve CLI script import/config and
summary output; document LocalRunner timeout limits; validate metric score
ranges during parsing; define a target fingerprint protocol with fail-closed
fallback. Update SPEC, ARCH-001, ADR-003, USAGE, README, tests, and evidence in
the same change without adding domain logic to `core`.

## Acceptance conditions

- AC-1: `_build_comparison`/`EvalRunResult.summary()` apply `MetricSpec.aggregation` and `missing_policy` plus custom aggregators per run (same semantics as `build_report`), expose `aggregation`/`direction` and per-run `status`/`aggregator_ref`, and fail closed on `weighted_mean`/`micro_f1` contract violations instead of falling back to mean.
- AC-2: `RunManifest.dataset_content_digest` and `ExecutionRecord.sample_fingerprint` are persisted; resume reuse requires matching `sample_fingerprint`; strict verify recomputes both; changing dataset content under the same `run_id` raises `RegistryConflictError`.
- AC-3: strict `verify` requires every manifest dataset/test/evaluator/metric (and report aggregator) to resolve in the registry and recompute its digest; missing resolution raises `ArtifactNotFoundError` unless `allow_unresolved=True`/`--allow-unresolved`.
- AC-4: `EvaluationRecord.metadata` persists `Sample.metadata` and `_RecordView.metadata` exposes it to evaluators; `re_eval` preserves metadata.
- AC-5: decorators accept `config=` (aggregator options count as config) and `sha256_callable(func, config=...)` binds canonical config into `ArtifactRef.digest`; registry/runner/report/verify recompute with metadata config and detect config tampering.
- AC-6: CLI `run`/`re-eval` return non-zero and `status="error"` on error metric results/report metrics unless `--allow-metric-errors`; `verify` rejects error runs unless `--allow-metric-errors`/`allow_metric_errors=True`.
- AC-7: CLI `--script` adds its directory to `sys.path`, `--config` populates script `CONFIG`, `EVALKIT_CLI_CONFIG`, and `build_target(config)`; `--summary-only` omits per-sample `metric_results` while emitting `metric_summary`; compare accepts script/aggregator options.
- AC-8: `MetricResult` parsing validates finite scores within `MetricSpec.value_range` and emits `SchemaError` locating sample and metric; invalid MetricSpec ranges are rejected; aggregation contract failures isolate as `MetricReport(status="error")`.
- AC-9: `LocalRunner` docstring/USAGE state timeouts do not cancel daemon worker threads and point to `MultiprocessingRunner`; target fingerprints use `__evalkit_fingerprint__`/`fingerprint`/explicit protocol and non-deterministic objects raise `SchemaError`.
- AC-10: Full test suite, docs link/path/ID checker, and `git diff --check` pass; core AST purity remains clean.

## Scope

- Target entities: `SPEC-001`, `ARCH-001`, `ADR-003`, `TASK-009`, `EVIDENCE-021`, `EVIDENCE-022`, `EVIDENCE-023`
- ChangeSet: n/a（EPE CLI 未安装）
- Write scope: evalkit/core/{contracts,decorators,hashing,ledger,registry,report,runner,__init__}.py, evalkit/__init__.py, evalkit/cli/main.py, evalkit/pyproject.toml, evalkit/tests/contract/test_v1_1_contract_hardening.py, evalkit/tests/contract/test_architecture_gates.py, evalkit/tests/contract/test_v1_completion_contract.py, evalkit/tests/e2e/test_v1_1_cli_e2e.py, evalkit/tests/e2e/test_pr3_plugins_e2e.py, evalkit/tests/e2e/test_pr5_cli_e2e.py, evalkit/tests/e2e/test_v1_completion_e2e.py, SPEC.md, docs/architecture/ARCH-001-evalkit-v1.md, docs/adr/ADR-003-fail-closed-hardening.md, docs/tasks/TASK-009-fail-closed-hardening.md, docs/evidence/EVIDENCE-021-fail-closed-hardening.md, docs/evidence/EVIDENCE-022-fail-closed-hardening-docs.md, docs/evidence/EVIDENCE-023-fail-closed-hardening-diff.md, docs/USAGE.md, README.md
- Protected paths: `LICENSE`, `.gitignore`, `evalkit/runtime_slurm/**/*.py`, existing task/evidence records (except this task's new records), plugin domain scoring logic
- Dependencies: existing pydantic/PyYAML/pytest; no new dependency

## Design notes (design → code)

- Additive defaulted schema fields (`ExecutionRecord.sample_fingerprint`, `EvaluationRecord.metadata`, `RunManifest.dataset_content_digest`) keep old records loadable; strict verify rejects missing locking fields on new runs while `re_eval` backfills a missing content digest from source evaluations.
- `report._aggregate_metric` is reused by ledger comparison so Report and compare cannot drift; custom aggregators flow through ledger/CLI compare.
- Component digest remains source-only when `config is None` (V1.0 compatibility); non-`None` config/options produce `sha256_obj({"source": source_digest, "config": config})`. All verification paths recompute with metadata config.
- `re_eval` calls `verify_run` with `allow_unresolved=True, allow_metric_errors=True` because the source defining scripts may not be loaded and re-scoring is meant to replace prior evaluator/metric failures; dataset content/fingerprint checks still run under strict lock.
- Target fingerprint protocol is checked before callable/object fallback; objects that cannot serialize canonically and have no explicit fingerprint raise `SchemaError` instead of hashing `repr`.
- CLI metric error gate counts error `MetricResult`s and error `MetricReport`s across all seed runs; opt-in prints the payload plus `status="error"` and an error JSON on stderr.

## Trace table (code → design)

| Entity | Implementation | Verification |
| --- | --- | --- |
| SPEC-001 | core contracts/ledger/report/runner/registry/hashing/decorators, CLI, tests | EVIDENCE-022 |
| ARCH-001 | contract/data-flow/runtime/CLI sections | EVIDENCE-022 |
| ADR-003 | decision record | EVIDENCE-022 |
| TASK-009 | this record | EVIDENCE-021/022/023 |

## Baseline / reproduction

Baseline: clean `master` at `25acac5` (`evalkit-core` 1.0.1), 49 passed before changes. Observed against the pasted integration feedback: `_build_comparison` ignored MetricSpec aggregation; resume key lacked input/reference; `_verify_registered_refs` skipped unresolved refs; `_build_evaluations` dropped metadata; digests ignored config closure; CLI run returned 0 with metric errors; `--script` did not extend `sys.path`; LocalRunner timeout did not cancel; value_range was unvalidated; CLI emitted full metric_results and `_target_fingerprint` fell back to unstable `repr` hashes.

## Verification

| Check | Command | Result | Evidence |
| --- | --- | --- | --- |
| Full contract + e2e suite | `.venv/bin/python -m pytest -q evalkit/tests/` | passed (61 passed, exit 0) | EVIDENCE-021 |
| Docs links/paths/IDs | `python3 /home/yangzs/.agents/skills/btae-coding-agent/scripts/check-docs-links.py --root . --check-ids AGENTS.md SPEC.md README.md docs` | passed (exit 0) | EVIDENCE-022 |
| Whitespace check | `git diff --check` | passed (exit 0) | EVIDENCE-023 |

## Risks / open questions

- Strict verification is now stricter than 1.0.x: runs whose defining scripts/plugins are not loaded fail without `--allow-unresolved`, and runs with error metrics fail without `--allow-metric-errors`. Existing automation must opt in explicitly.
- Component source formatting/comments still change digests; `config` binds configuration but does not normalize source formatting. A manual stable digest override remains future work.
- Old manifests without `dataset_content_digest` or executions without `sample_fingerprint` cannot pass strict verify; `re_eval` backfills dataset content but cannot reconstruct per-sample fingerprints for legacy execution records.
- `@aggregator` option digests changed (options now participate); manifests/benchmarks locked before this task must be regenerated from `__evalkit_ref__`.
- Owner approval is not recorded; design status remains `draft` and evidence validity remains `unknown`.
- No CI/type/lint configuration exists; checks are local-only.
