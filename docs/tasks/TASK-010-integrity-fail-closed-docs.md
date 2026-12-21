# TASK-010 — Fail-closed integrity presence and verification docs from evalkit-core 1.0.2 feedback

Owner: repository owner
Protocol: v2
Type: bugfix
Tier: T3
Tooling: repo-native (client=dsh-pi 0.17.2, date=2026-12-21)
Risk: high
Design status: draft (approval by: none recorded; design source: SPEC-001/ARCH-001 plus ADR-004)
Implementation: implemented
Verification: passed
Evidence: unknown
Evidence refs: EVIDENCE-024, EVIDENCE-025, EVIDENCE-026
Supersedes: none
Superseded by: none

## Objective

Address the evalkit-core 1.0.2 integration feedback plus the minimal-fix scope:
make strict ledger verification fail closed when `integrity.json` is missing or
unreadable instead of silently skipping file integrity checks, with only an
explicit `allow_missing_integrity`/`--allow-missing-integrity` exemption that
degrades to warnings and returns `integrity_checked: false`; pass `RunManifest.seed`
and deterministic per-sample seeds through LocalRunner/MultiprocessingRunner
with `seed_consumed` reporting (`false` for legacy tests/targets); document the
`env_digest` boundary (runtime environment only; asset/dependency/commit/HPO
digests belong in explicit metadata). Add contract and CLI e2e regression tests
for missing/unreadable integrity, explicit exemption, and seed propagation.
Provide directly runnable README/USAGE `verify` examples and clarify strict
resolution, multi-seed output fields (`run_ids`/`reports` vs top-level
`report_path`), declarative benchmark `target_fingerprint` locking, and
per-sample mean vs skipped/pooled metric semantics. Record the design in
ADR-004/SPEC/ARCH. Do not modify `evalkit/core/contracts.py` fields; do not
commit or push. The downstream UltraPhenoCards field-accuracy dual metric is out
of core scope; framework documentation defines the generic contract and the
downstream script should return `skipped`/`None` or label both口径 explicitly.

## Acceptance conditions

- AC-1: Under `strict_lock`, missing/unreadable `integrity.json` raises `DigestMismatchError` even with tampered `report.json` or `allow_unresolved=True`; only explicit `allow_missing_integrity=True` degrades missing/unreadable records and records `integrity_checked: false`, while structurally malformed records and digest mismatches still fail; `ledger.integrity_checked()` returns the actual verification result; a nonexistent run raises `ArtifactNotFoundError`; non-strict reads remain compatible.
- AC-2: CLI `verify` returns non-zero with structured `DigestMismatchError` when `integrity.json` is missing/unreadable/tampered (including `--allow-unresolved`); explicit `--allow-missing-integrity` exits 0 with warnings and `integrity_checked: false`; contract and e2e tests cover both.
- AC-3: LocalRunner/MultiprocessingRunner receive `RunManifest.seed` and inject `seed` and deterministic `sample_seed` derived from `(seed, sample_id)` into tests declaring them; built-in RAG/IE adapters forward seed context to targets declaring parameters/`__evalkit_seed_consumed__`; execution exposes `current_seed_context()`; legacy test signatures and legacy `_dispatch` Runner subclasses remain compatible and summary/CLI mark `seed_consumed: false`; contract and CLI tests assert propagation and flags.
- AC-4: README and USAGE show directly runnable `verify` examples including `--allow-missing-integrity`, state the strict integrity requirement/seed/`env_digest` boundaries, and document multi-seed `run_ids`/`reports` vs top-level `report_path`, benchmark `target_fingerprint`, and `mean`/`skipped`/pooled aggregation semantics.
- AC-5: SPEC/AGENTS/ARCH/ADR-004 are updated, `evalkit/core/contracts.py` is untouched, full tests and docs link/path/ID checker and `git diff --check` pass, core AST purity remains clean, and no git commit/push is performed.

## Scope

- Target entities: `SPEC-001`, `ARCH-001`, `ADR-004`, `TASK-010`, `EVIDENCE-024`, `EVIDENCE-025`, `EVIDENCE-026`
- ChangeSet: n/a（EPE CLI 未安装）
- Write scope: evalkit/core/ledger.py, evalkit/core/runner.py, evalkit/core/__init__.py, evalkit/cli/main.py, evalkit/__init__.py, evalkit/pyproject.toml, evalkit/plugins/rag_qa/components.py, evalkit/plugins/ie/components.py, evalkit/tests/contract/test_v1_2_integrity_contract.py, evalkit/tests/contract/test_v1_2_seed_runner_contract.py, evalkit/tests/e2e/test_v1_2_cli_e2e.py, README.md, SPEC.md, AGENTS.md, docs/USAGE.md, docs/architecture/ARCH-001-evalkit-v1.md, docs/adr/ADR-004-integrity-fail-closed-docs.md, docs/tasks/TASK-010-integrity-fail-closed-docs.md, docs/evidence/EVIDENCE-024-integrity-fail-closed-tests.md, docs/evidence/EVIDENCE-025-integrity-fail-closed-docs.md, docs/evidence/EVIDENCE-026-integrity-fail-closed-diff.md
- Protected paths: `LICENSE`, `.gitignore`, existing task/evidence records (except this task's new records), plugin domain scoring logic, runtime_slurm
- Dependencies: existing pydantic/PyYAML/pytest; no new dependency

## Design notes (design → code)

- `_verify_integrity` treats a missing `integrity.json` as a hard integrity failure (`DigestMismatchError`), while a missing run directory remains `ArtifactNotFoundError`; non-strict loads do not call integrity checks and keep prior behavior.
- `--allow-unresolved` remains scoped to registry component resolution and cannot bypass integrity presence or digest checks.
- `mean`/`macro_f1` semantics are documented rather than changed: valid `0.0` scores stay included; inapplicable samples must be emitted as `skipped`/`score=None` with `missing_policy`, and pooled ratios use `@aggregator` or `micro_f1`/details.
- Documentation-only clarifications cover multi-seed output fields and benchmark `target_fingerprint`; no schema field changes, so `schema_version` stays `1.0.0` and package version moves to `1.0.3`.

## Trace table (code → design)

| Entity | Implementation | Verification |
| --- | --- | --- |
| SPEC-001 | core/ledger.py, contract/e2e tests, README/USAGE | EVIDENCE-024 |
| ARCH-001 | strict integrity and aggregation semantics sections | EVIDENCE-025 |
| ADR-004 | decision record | EVIDENCE-025 |
| TASK-010 | this record | EVIDENCE-024/025/026 |

## Baseline / reproduction

Baseline: clean `master` at `3947ab3` (`evalkit-core` 1.0.2). Observed in pasted downstream feedback: deleting `integrity.json` from a copied real run and modifying `report.json` or `metrics.jsonl` still yielded `evalkit verify` `status: ok`; README's `evalkit verify <RUN_ID>` example failed without `--script`/`--allow-unresolved`; docs omitted multi-seed top-level vs `reports`/`run_ids` semantics, explicit benchmark `target_fingerprint`, and the per-sample `mean` vs pooled field-accuracy distinction.

## Verification

| Check | Command | Result | Evidence |
| --- | --- | --- | --- |
| Full contract + e2e suite | `.venv/bin/python -m pytest -q evalkit/tests/` | passed (70 tests, exit 0) | EVIDENCE-024 |
| Docs links/paths/IDs | `python3 /home/yangzs/.agents/skills/btae-coding-agent/scripts/check-docs-links.py --root . --check-ids AGENTS.md SPEC.md README.md docs` | passed (exit 0) | EVIDENCE-025 |
| Whitespace check | `git diff --check` | passed (exit 0) | EVIDENCE-026 |

## Risks / open questions

- Strict verify on legacy or hand-copied run directories lacking `integrity.json` now fails; restore the integrity record or regenerate the run.
- Downstream UltraPhenoCards `upc_field_*_accuracy` still emits `0.0` for unpaired papers unless its script is changed to `skipped`/`None` or a pooled aggregator/labeled fields are used; this is outside core scope.
- Owner approval is not recorded; design status remains `draft` and evidence validity remains `unknown`.
- No CI/type/lint configuration exists; checks are local-only.
- No git commit/push performed (owner explicitly deferred repository publish in this round).
