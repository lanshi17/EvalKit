# TASK-004 — Implement EvalKit PR-3 rag_qa and ie domain plugins

Owner: repository owner
Protocol: v2
Type: feature
Tier: T2
Tooling: repo-native (client=dsh 0.3.0-rc.4, date=2026-12-19)
Risk: medium
Design status: draft (approval by: none recorded; design source: ARCH-001 and SPEC-001 owner-provided baseline)
Implementation: implemented
Verification: passed
Evidence: unknown
Evidence refs: EVIDENCE-007, EVIDENCE-008, EVIDENCE-009
Supersedes: none
Superseded by: none

## Objective

Implement only EvalKit PR-3 per the owner directive and [ARCH-001](../architecture/ARCH-001-evalkit-v1.md): the V1 official domain plugins `rag_qa` and `ie`, registering their components through the `evalkit.components` entry points and proving that the core layer supports both domains without modification. Do not create `runtime_slurm`, Web UI, Dashboard, or empty scaffold directories, and do not change `evalkit/core/contracts.py` field semantics or add domain fields/imports to `evalkit/core/`.

## Acceptance conditions

- AC-1: `evalkit/plugins/rag_qa/` defines strict Pydantic input/output schemas supporting `retrieval_only`, `generation_only`, and `e2e`; output contract requires `answer: str`, with `contexts: list[str]` and `citations: list[str]` required for `retrieval_only`/`e2e`.
- AC-2: `rag_qa` provides runnable registered components for `context_recall@k` (configurable `k`, ID/text matching), `answer_correctness` (exact/normalized + injectable Judge), `faithfulness` (Judge protocol + offline rule fallback), and `citation_precision`; an injectable `LLMJudge` validates `judge_config` with `model_revision`, `prompt_digest`, and `temperature`, which `eval_run` persists in `RunManifest.judge_config`.
- AC-3: `evalkit/plugins/ie/` defines strict Pydantic schemas supporting NER, relation, attribute, and nested JSON extraction with output fields `entities: list[dict]`, `relations: list[dict]`, and `structured_data: dict`.
- AC-4: `ie` JSON semantic normalization is key-order independent, supports configurable `abs_tol`/`rel_tol`, reports missing/extra fields and type mismatches, distinguishes duplicate entities via multiset matching, and accepts entity alias maps only explicitly or with an `ArtifactRef` lock (no implicit external dictionary).
- AC-5: `ie` provides `entity_f1` micro/macro, `relation_f1`, `field_f1`, `structured_exact_match`, and `schema_validity` components; `evalkit/pyproject.toml` registers `rag_qa` and `ie` under `evalkit.components`.
- AC-6: `evalkit/tests/e2e/test_pr3_plugins_e2e.py` covers all five owner scenarios: all three `rag_qa` modes through `eval_run` with persisted manifests, zero-inference `re_eval` after evaluator/Judge upgrade, IE normalization/tolerance/aliases plus type/missing penalties, shared `ExperimentLedger`/`LocalRunner`/`compare` across both plugins, and the core AST dependency gate.
- AC-7: Full test suite `.venv/bin/python -m pytest -q evalkit/tests/` passes, docs link/path/ID check passes, `git diff --check` passes, and no forbidden directories/files are created.

## Scope

- Target entities: `SPEC-001`, `ARCH-001`, `TASK-004`, `EVIDENCE-007`, `EVIDENCE-008`, `EVIDENCE-009`
- ChangeSet: n/a（EPE CLI 未安装）
- Write scope: evalkit/pyproject.toml, evalkit/plugins/__init__.py, evalkit/plugins/rag_qa/*.py, evalkit/plugins/ie/*.py, evalkit/tests/e2e/test_pr3_plugins_e2e.py, docs/tasks/TASK-004-pr3-plugins.md, docs/evidence/EVIDENCE-007-pr3-plugins.md, AGENTS.md
- Protected paths: LICENSE, .gitignore, evalkit/core/*.py, docs/tasks/TASK-001-bootstrap.md, docs/tasks/TASK-002-pr1-core.md, docs/tasks/TASK-003-pr2-runner-ledger.md, existing evidence records
- Dependencies: Python 3.14.4, pydantic 2.14.4, pytest 9.0.2, existing `evalkit.core` API; no new third-party dependencies

## Design notes (design → code)

- `rag_qa`: strict schema models plus `validate_for_mode`; metric implementations return score/details dictionaries and factories derive deterministic artifact ids from non-default options; default metrics and mode evaluators are exposed as components. `Judge` is a runtime-checkable protocol; `LLMJudge` requires validated `JudgeConfig` and delegates transport to an injected scorer; `DefaultRuleJudge` and rule metrics supply an offline fallback. `make_rag_evaluator` builds mode-specific evaluators (`retrieval_only`, `generation_only`, `e2e`) and propagates component versions to metric refs.
- `ie`: `IEInput`/`IEOutput` domain schemas; `compare_json` recursively compares normalized JSON with key-order independence, configurable tolerances, leaf-F1 accounting, and typed mismatch records (`missing`/`extra`/`type`/`value`). `EntityAliasMap`/`lock_alias_map` provide explicit alias mappings and `ArtifactRef` digest locking, while bare `ArtifactRef` without an explicit map fails closed. Metrics use maximum bipartite matching so duplicate entities/relations are counted separately; `field_f1`/`structured_exact_match` derive from the compare result, and `schema_validity` validates the output contract.
- Plugin registration uses standard registrar functions (`register_components`) exposed via `[project.entry-points."evalkit.components"]`; package discovery is verified through `ComponentRegistry.discover_entry_points()`. The core package is not modified in PR-3; PR-2 multiprocessing context cleanup is deferred to avoid touching existing runner gates.

## Trace table (code → design)

| Entity | Implementation | Verification |
| --- | --- | --- |
| SPEC-001 | `evalkit/plugins/rag_qa/*.py`, `evalkit/plugins/ie/*.py` | PR-3 e2e suite in `test_pr3_plugins_e2e.py` |
| ARCH-001 | `evalkit/pyproject.toml` entry points, plugin registrars | e2e entry-point discovery + full contract/e2e suite |
| TASK-004 | this task record | docs checker + EVIDENCE-007/008 |
| EVIDENCE-007 | `docs/evidence/EVIDENCE-007-pr3-plugins.md` | recorded full test command |
| EVIDENCE-008 | `docs/evidence/EVIDENCE-007-pr3-plugins.md` | recorded docs link/path/ID check |
| EVIDENCE-009 | `docs/evidence/EVIDENCE-007-pr3-plugins.md` | recorded `git diff --check` run |

## Baseline / reproduction

Baseline: clean `master` at 9c0d0867a5b133ee7f03a816cf32e71e3958fe57 with PR-1/PR-2 accepted and 24 contract gates passing. PR-3 adds plugin packages, entry points, and e2e tests without modifying `evalkit/core/` or PR-1 frozen contracts.

## Verification

| Check | Command | Result | Evidence |
| --- | --- | --- | --- |
| Full contract + e2e suite | `.venv/bin/python -m pytest -q evalkit/tests/` | passed (29 passed, exit 0) | EVIDENCE-007 |
| Docs links/paths/IDs | `python3 /home/yangzs/.agents/skills/btae-coding-agent/scripts/check-docs-links.py --root . --check-ids AGENTS.md SPEC.md docs` | passed (checked 12 file(s): ok, exit 0) | EVIDENCE-008 |
| Whitespace check | `git diff --check` | passed (exit 0) | EVIDENCE-009 |

## Risks / open questions

- Owner approval is not recorded separately; design status remains `draft` and evidence validity remains `unknown`.
- No CI, type checker, or linter exists; gates are local-only until CI is configured.
- `MultiprocessingRunner` still defaults to `fork` on Linux, producing a Python 3.14 DeprecationWarning when daemon threads from prior tests are alive; this is inherited PR-2 behavior and was left unchanged to keep PR-3 core-free.
- `re_eval` creates new metrics/evaluator refs and versions for a changed Judge evaluator, but inherited `RunManifest.judge_config` remains the source run's config because PR-3 does not modify core ledger; full changed-Judge manifest reconfiguration would require a future core `judge_config` pass-through enhancement.
