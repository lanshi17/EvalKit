# TASK-002 — Implement EvalKit PR-1 core kernel (contracts, errors, hashing, decorators, registry)

Owner: repository owner
Protocol: v2
Type: feature
Tier: T3
Tooling: repo-native (client=dsh 0.3.0-rc.4, date=2026-12-19)
Risk: medium
Design status: draft (approval by: none recorded; design source: ARCH-001 and SPEC-001 owner-provided baseline)
Implementation: implemented
Verification: passed
Evidence: unknown
Evidence refs: EVIDENCE-003, EVIDENCE-004
Supersedes: none
Superseded by: none

## Objective

Implement only EvalKit PR-1 core kernel per the owner contract and [ARCH-001](../architecture/ARCH-001-evalkit-v1.md): Pydantic v2 contracts, error hierarchy, canonical SHA256 hashing, registry-aware decorators, component registry with fail-closed resolution and EntryPoints discovery, packaging, and PR-1 architecture-gate tests. No runner, ledger, domain plugin, Slurm adapter, or CLI implementation.

## Acceptance conditions

- AC-1: `evalkit/core/contracts.py` defines Pydantic v2 models with `extra="forbid"` and frozen `ArtifactRef`, `MetricSpec`, `RunManifest`; digest/version/id patterns match ARCH-001.
- AC-2: `evalkit/core/hashing.py` implements canonical JSON and `sha256_bytes`/`sha256_obj`/`sha256_file`/`sha256_callable`/`verify_digest`; digest tampering raises `DigestMismatchError` (Fail-Closed).
- AC-3: `evalkit/core/errors.py` defines `EvalKitError`, `SchemaError`, `DigestMismatchError`, `RegistryConflictError`, `ArtifactNotFoundError`, `VersionLockError`.
- AC-4: `@dataset`/`@test`/`@metric`/`@evaluator`/`@aggregator` register metadata, attach `__evalkit_ref__` as an `ArtifactRef`, and preserve the original callable's identity and behavior.
- AC-5: `ComponentRegistry` rejects duplicate `(artifact_id, version)` with different digest via `RegistryConflictError`, rejects implicit `latest` under `strict_lock=True` via `VersionLockError`, raises `ArtifactNotFoundError` for missing refs, verifies digests on `resolve_ref`, and discovers EntryPoints components.
- AC-6: `evalkit/tests/contract/test_architecture_gates.py` passes an AST scan proving `evalkit/core/` has no `rag_qa`, `ie`, `plugins`, `runtime_slurm`, `slurm`, `sbatch`, or `squeue` dependency tokens, with a negative control that proves the scanner rejects a deliberately bad source.
- AC-7: `evalkit/pyproject.toml` supports editable install and a documented test command; `AGENTS.md` authoritative commands are updated; docs link/path/ID check passes.
- AC-8: No PR-2/PR-3/PR-4 files or empty scaffold directories are created.

## Scope

- Target entities: `SPEC-001`, `ARCH-001`, `TASK-002`, `ADR-001`, `EVIDENCE-003`
- ChangeSet: n/a（EPE CLI 未安装）
- Write scope: evalkit/pyproject.toml, evalkit/__init__.py, evalkit/core/*.py, evalkit/tests/contract/test_architecture_gates.py, docs/tasks/TASK-002-pr1-core.md, docs/adr/ADR-001-core-contracts.md, docs/evidence/EVIDENCE-003-pr1-core.md, AGENTS.md
- Protected paths: LICENSE, .gitignore, docs/tasks/TASK-001-bootstrap.md, docs/evidence/EVIDENCE-001-bootstrap.md
- Dependencies: Python 3.14.4, pydantic >=2,<3, pytest (dev/test), BTAE docs checker; design source ARCH-001/SPEC-001

## Design notes (design → code)

- Errors: all failures derive from `EvalKitError`; digest errors carry optional `expected`/`actual`.
- Contracts: follow ARCH-001 field names/types/defaults; `extra="forbid"` on every model; `ArtifactRef`, `MetricSpec`, `RunManifest` frozen. Version/digest regexes stay anchored to the baseline schema.
- Hashing: `canonical_json` returns sorted-key, compact, UTF-8-safe JSON with NaN/inf rejected; `sha256_*` return `sha256:<64 lowercase hex>` digests; file hashing streams chunks; callable hashing uses dedented `inspect.getsource`; `verify_digest` compares constant-time and raises `DigestMismatchError` on mismatch or malformed expected digest.
- Decorators: decorate and return the original function object, compute its digest before registration, create an `ArtifactRef`, register in `ComponentRegistry`, then attach `__evalkit_ref__`, `__evalkit_kind__`, and `__evalkit_metadata__`. Metric options validate through `MetricSpec`; evaluator metric inputs normalize to `ArtifactRef`s.
- Registry: keyed by `(artifact_id, version)`. Re-registration with same key and same kind/digest is idempotent; different digest or kind raises `RegistryConflictError`. `resolve_ref` accepts an `ArtifactRef` or `(artifact_id, version)`; supplied refs and stored records are verified against the recomputed callable digest, raising `DigestMismatchError` on mismatch. Missing exact/latest version raises `ArtifactNotFoundError`. Under `strict_lock=True`, implicit `latest` resolution raises `VersionLockError`; under exploration mode, latest selects the highest SemVer. EntryPoints use group `evalkit.components` (domain-neutral string).
- Packaging: `evalkit/pyproject.toml` uses setuptools with package mapping exposing `evalkit` and `evalkit.core`; pytest runs contract tests via `python -m pytest` in the project virtual environment.

## Trace table (code → design)

| Entity | Implementation | Verification |
| --- | --- | --- |
| SPEC-001 | `evalkit/core/contracts.py`, `evalkit/core/errors.py` | contract tests in `test_architecture_gates.py` |
| ARCH-001 | `evalkit/core/hashing.py`, `evalkit/core/decorators.py`, `evalkit/core/registry.py` | architecture-gate and behavior tests |
| TASK-002 | this task record | docs checker + test evidence |
| ADR-001 | `docs/adr/ADR-001-core-contracts.md` | docs checker |
| EVIDENCE-003 | `docs/evidence/EVIDENCE-003-pr1-core.md` | recorded PR-1 contract test command |
| EVIDENCE-004 | `docs/evidence/EVIDENCE-003-pr1-core.md` | recorded docs link/path/ID check |

## Baseline / reproduction

Baseline: clean `master` at 2003af7 with governance docs only; no Python package or test tooling installed (`pydantic` not importable in system Python; pytest 9.0.2 available). PR-1 starts from this state.

## Verification

| Check | Command | Result | Evidence |
| --- | --- | --- | --- |
| PR-1 contract gates | `.venv/bin/python -m pytest -q evalkit/tests/contract/test_architecture_gates.py` | passed (15 passed, exit 0) | EVIDENCE-003 |
| Docs links/paths/IDs | `python3 "$BTAE_SKILL/scripts/check-docs-links.py" --root . --check-ids AGENTS.md SPEC.md docs` | passed (checked 8 file(s): ok, exit 0) | EVIDENCE-004 |

## Risks / open questions

- Owner approval is not recorded in a separate design/ADR record; status stays `draft`.
- Exact top-level packaging layout (`evalkit/` project root with core 子包) follows the owner-provided target tree; future PR-2 CLI/entrypoint decisions must align with it.
- No CI exists; contract gates are local-only until CI is configured.
