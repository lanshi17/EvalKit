# TASK-023 — Runner retry/cancel hooks and optional HTTP target

Owner: repository owner
Protocol: v2
Type: feature
Tier: T2
Tooling: repo-native (client=dsh-pi, date=2026-12-22)
Risk: medium
Design status: draft (approval by: repository owner request in session; formal approval pending)
Implementation: implemented
Verification: passed
Evidence: unknown
Evidence refs: EVIDENCE-056, EVIDENCE-059, EVIDENCE-060, EVIDENCE-061, EVIDENCE-062
Supersedes: none
Superseded by: none

## Objective

Add runner retry/backoff and cooperative cancellation hooks, plus an optional
root `evalkit.remote.HttpTarget` adapter with preflight, idempotent request IDs,
retries, failure classification, and usage/trace passthrough.

## Acceptance conditions

- AC-1: `Runner`/`LocalRunner`/`MultiprocessingRunner` accept `max_retries` and `retry_backoff_s`; failed samples retry with exponential backoff; non-default retry settings enter `runtime_config_digest`; invalid values fail closed.
- AC-2: `cancel()` marks pending samples (and active MP workers) as failed `Cancelled` records without hanging; local cancel is cooperative for running threads.
- AC-3: `HttpTarget` implements standard `predict` with seed forwarding, stable `X-EvalKit-Request-Id`, preflight health check, retry on 429/5xx/network, classification (`preflight|client|server|network|timeout|protocol`), usage passthrough, and deterministic fingerprint; exported with `RemoteTargetError` from `evalkit`.
- AC-4: Contract tests cover local/MP retry, local cancel, HTTP server success/retry/errors; full suite, docs, build/scan evidence recorded.

## Scope

- Target entities: `TASK-023`, `ADR-008`
- ChangeSet: n/a（EPE CLI 未安装）
- Write scope: `evalkit/core/runner.py`, `evalkit/core/ledger.py`, `evalkit/core/benchmark.py`, `evalkit/cli/main.py` (runner options), `evalkit/remote.py`, `evalkit/__init__.py`, `evalkit/tests/contract/test_runner_retry_cancel.py`, `evalkit/tests/contract/test_remote_target_and_store.py`, shared docs/evidence
- Protected paths: `LICENSE`, `.gitignore`, `.github/workflows/**`
- Dependencies: none added

## Baseline / reproduction

Baseline: `master` at `db0bfa4`. Runner had no retry/cancel hooks; downstream LiveAgentTarget implemented HTTP/SSE retry and idempotency itself.

## Verification

| Check | Command | Result | Evidence |
| --- | --- | --- | --- |
| Runner/remote tests | `.venv/bin/python -m pytest -q evalkit/tests/contract/test_runner_retry_cancel.py evalkit/tests/contract/test_remote_target_and_store.py` | passed | EVIDENCE-056 |
| Docs/build/scan/full suite | shared TASK-023 evidence refs | passed | EVIDENCE-059/060/061/062 |
