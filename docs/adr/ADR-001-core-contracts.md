# ADR-001 — Fail-closed core contracts and registry-mediated components

Status: proposed
Date: 2026-12-19
Deciders: repository owner (design baseline), implementing agent
Related: TASK-002, SPEC-001, ARCH-001

## Context

PR-1 introduces the public core schemas, canonical hashing, decorators, and the registry that later PR-2/PR-3/PR-4 layers depend on. The V1.0 baseline requires a pure `core` kernel, immutable ArtifactRef/MetricSpec/RunManifest contracts, Fail-Closed digest verification, strict-lock prohibition of implicit `latest` resolution, and registration conflict detection, while keeping decorated functions directly callable. A wrong choice here would leak into runner, ledger, and domain packages.

## Decision

- `evalkit/core/contracts.py` defines Pydantic v2 models with `extra="forbid"`; `ArtifactRef`, `MetricSpec`, and `RunManifest` are frozen. Field names, patterns, defaults, and schema_version follow ARCH-001.
- All core failures derive from `EvalKitError`; digest verification/comparison failures raise `DigestMismatchError`, duplicate conflicting registrations raise `RegistryConflictError`, missing components raise `ArtifactNotFoundError`, and forbidden implicit `latest` resolution under `strict_lock=True` raises `VersionLockError`.
- Digest representation is the single canonical `sha256:<64 lowercase hex>` string. Canonical JSON is key-sorted, compact, UTF-8-safe JSON (`allow_nan=False`). File hashing streams chunks. Callable digests hash dedented source from `inspect.getsource`.
- Decorators preserve the original function object (same identity and direct callability), create an `ArtifactRef`, register metadata in a `ComponentRegistry`, and then attach `__evalkit_ref__` (plus kind/metadata attributes for discovery).
- Registry resolution verifies supplied and stored digests against the recomputed callable digest before returning a component. Exploration mode may resolve the highest SemVer when version is omitted; `strict_lock=True` rejects omitted/`latest` versions.
- EntryPoints discovery uses the domain-neutral group `evalkit.components`; the core package imports no domain modules and contains no domain dependency tokens.

## Consequences

- Positive: PR-2/PR-3/PR-4 can consume typed contracts and a fail-closed registry without changing core schema; tampered digests cannot silently resolve; decorated functions remain testable directly.
- Negative: callable hashing depends on source availability (`inspect.getsource`); dynamically generated callables without source raise `SchemaError` and must be materialized in a file before registration. Frozen models require `model_copy(update=...)` for intentional derived copies.
- Follow-up: runner/ledger (PR-2) must use the same digest and idempotency conventions; plugin packages (PR-3) must register through the documented EntryPoints contract; CI should run the contract gates once configured.

## Alternatives considered

| Alternative | Why rejected |
| --- | --- |
| Mutable Pydantic models with `extra="allow"` | Allows silent schema drift and breaks locked Manifest immutability required by V1. |
| Hashing callable bytecode instead of source | Less reviewable and more interpreter/version-sensitive; source hashing keeps component identity tied to authored code. |
| Registry resolving id/version without digest re-verification | Violates Fail-Closed contract and would mask tampering. |
| Returning wrapper functions from decorators | Breaks identity/direct callability and makes unit testing/debugging harder. |

## Approval and evidence

- Approval: not approved (implementation agent cannot approve on owner's behalf)
- Evidence: [TASK-002](../tasks/TASK-002-pr1-core.md) 的 PR-1 测试与文档检查记录见 [EVIDENCE-003](../evidence/EVIDENCE-003-pr1-core.md)。
- Supersedes: none
