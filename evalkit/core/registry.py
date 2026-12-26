"""Component registry with Fail-Closed reference resolution."""

from __future__ import annotations

import hmac
import importlib.metadata
import re
import threading
import warnings
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from typing import Any, Callable, Literal

from .contracts import ArtifactRef
from .errors import (
    ArtifactNotFoundError,
    DigestMismatchError,
    RegistryConflictError,
    SchemaError,
    VersionLockError,
)
from .hashing import sha256_callable

ComponentKind = Literal[
    "dataset",
    "test",
    "metric",
    "evaluator",
    "aggregator",
    "target",
]
COMPONENT_KINDS: tuple[str, ...] = (
    "dataset",
    "test",
    "metric",
    "evaluator",
    "aggregator",
    "target",
)
ENTRYPOINT_GROUP = "evalkit.components"
_SEMVER_RE = re.compile(r"^(\d+)\.(\d+)\.(\d+)$")
_ARTIFACT_ID_RE = re.compile(r"^[a-z0-9_.-]+$")
_LATEST = "latest"


@dataclass(frozen=True)
class ComponentRecord:
    kind: ComponentKind
    ref: ArtifactRef
    target: Callable[..., Any]
    metadata: Mapping[str, Any] = field(default_factory=dict)


class ComponentRegistry:
    """In-memory component registry keyed by `(artifact_id, version)`."""

    def __init__(self) -> None:
        self._records: dict[tuple[str, str], ComponentRecord] = {}
        self._aliases: dict[tuple[str, str], ComponentRecord] = {}
        self._lock = threading.RLock()

    def register(
        self,
        kind: ComponentKind,
        ref: ArtifactRef,
        target: Callable[..., Any],
        *,
        metadata: Mapping[str, Any] | None = None,
    ) -> ComponentRecord:
        if kind not in COMPONENT_KINDS:
            raise SchemaError(f"Unknown component kind: {kind!r}")
        if not isinstance(ref, ArtifactRef):
            raise SchemaError("register expects an ArtifactRef")
        if not callable(target):
            raise SchemaError("register expects a callable target")
        record = ComponentRecord(
            kind=kind,
            ref=ref,
            target=target,
            metadata=dict(metadata or {}),
        )
        key = (ref.artifact_id, ref.version)
        with self._lock:
            alias_target = self._aliases.get(key)
            if alias_target is not None:
                if alias_target.kind != kind or not hmac.compare_digest(
                    alias_target.ref.digest,
                    ref.digest,
                ):
                    raise RegistryConflictError(
                        f"Registration for {ref.artifact_id}@{ref.version} conflicts "
                        "with an existing alias"
                    )
                return alias_target
            existing = self._records.get(key)
            if existing is not None:
                if existing.kind != kind or not hmac.compare_digest(existing.ref.digest, ref.digest):
                    raise RegistryConflictError(
                        f"Conflicting registration for {ref.artifact_id}@{ref.version}: "
                        f"existing kind={existing.kind} digest={existing.ref.digest}, "
                        f"new kind={kind} digest={ref.digest}"
                    )
                return existing
            self._records[key] = record
        return record

    def register_alias(
        self,
        alias_id: str,
        alias_version: str,
        record: ComponentRecord,
    ) -> None:
        """Register a deprecated ``(alias_id, alias_version)`` mapping to a record."""

        if not isinstance(alias_id, str) or not _ARTIFACT_ID_RE.fullmatch(alias_id):
            raise SchemaError(f"Invalid alias artifact id: {alias_id!r}")
        if not isinstance(alias_version, str) or not _SEMVER_RE.fullmatch(alias_version):
            raise SchemaError(f"Invalid alias SemVer version: {alias_version!r}")
        if not isinstance(record, ComponentRecord):
            raise SchemaError("register_alias expects a ComponentRecord")
        key = (alias_id, alias_version)
        with self._lock:
            existing_record = self._records.get(key)
            if existing_record is not None and (
                existing_record.kind != record.kind
                or not hmac.compare_digest(
                    existing_record.ref.digest,
                    record.ref.digest,
                )
            ):
                raise RegistryConflictError(
                    f"Alias {alias_id}@{alias_version} conflicts with a registered component"
                )
            existing_alias = self._aliases.get(key)
            if existing_alias is not None and (
                existing_alias.kind != record.kind
                or existing_alias.ref.artifact_id != record.ref.artifact_id
                or existing_alias.ref.version != record.ref.version
                or not hmac.compare_digest(
                    existing_alias.ref.digest,
                    record.ref.digest,
                )
            ):
                raise RegistryConflictError(
                    f"Conflicting alias registration for {alias_id}@{alias_version}"
                )
            self._aliases[key] = record

    def resolve_ref(
        self,
        artifact_id: str | ArtifactRef,
        version: str | None = None,
        *,
        kind: ComponentKind | None = None,
        strict_lock: bool = False,
    ) -> ComponentRecord:
        if kind is not None and kind not in COMPONENT_KINDS:
            raise SchemaError(f"Unknown component kind: {kind!r}")
        supplied_ref: ArtifactRef | None = None
        if isinstance(artifact_id, ArtifactRef):
            if version is not None:
                raise SchemaError("version must be omitted when resolving an ArtifactRef")
            supplied_ref = artifact_id
            lookup_id = artifact_id.artifact_id
            lookup_version: str | None = artifact_id.version
        elif isinstance(artifact_id, str):
            if not _ARTIFACT_ID_RE.fullmatch(artifact_id):
                raise SchemaError(f"Invalid artifact id: {artifact_id!r}")
            lookup_id = artifact_id
            lookup_version = version
        else:
            raise SchemaError("resolve_ref expects an artifact id string or ArtifactRef")

        if lookup_version is None or lookup_version == _LATEST:
            if strict_lock:
                raise VersionLockError(
                    f"strict_lock forbids implicit version resolution for {lookup_id!r}; "
                    "provide an exact SemVer"
                )
            with self._lock:
                candidates = [
                    record
                    for (identifier, _), record in self._records.items()
                    if identifier == lookup_id and (kind is None or record.kind == kind)
                ]
                alias_candidates = [
                    record
                    for (identifier, _), record in self._aliases.items()
                    if identifier == lookup_id and (kind is None or record.kind == kind)
                ]
            if not candidates:
                candidates = alias_candidates
            if not candidates:
                raise ArtifactNotFoundError(f"Artifact not found: {lookup_id!r}")
            record = max(candidates, key=lambda item: _version_key(item.ref.version))
        else:
            if not isinstance(lookup_version, str) or not _SEMVER_RE.fullmatch(lookup_version):
                raise SchemaError(f"Invalid SemVer version: {lookup_version!r}")
            alias_record: ComponentRecord | None = None
            with self._lock:
                record = self._records.get((lookup_id, lookup_version))
                if record is None:
                    alias_record = self._aliases.get((lookup_id, lookup_version))
            if record is None or (kind is not None and record.kind != kind):
                if alias_record is not None and (
                    kind is None or alias_record.kind == kind
                ):
                    record = alias_record
                    warnings.warn(
                        f"Component {lookup_id}@{lookup_version} is a deprecated alias "
                        f"for {record.ref.artifact_id}@{record.ref.version}",
                        DeprecationWarning,
                        stacklevel=2,
                    )
                else:
                    raise ArtifactNotFoundError(
                        f"Artifact not found: {lookup_id}@{lookup_version}"
                    )

        config = record.metadata.get("config") if isinstance(record.metadata, Mapping) else None
        resources = (
            record.metadata.get("resources")
            if isinstance(record.metadata, Mapping)
            else None
        )
        actual_digest = sha256_callable(
            record.target,
            config=config,
            resources=resources,
        )
        if not hmac.compare_digest(actual_digest, record.ref.digest):
            raise DigestMismatchError(
                f"Stored digest for {record.ref.artifact_id}@{record.ref.version} does not "
                f"match its target: expected {record.ref.digest}, got {actual_digest}",
                expected=record.ref.digest,
                actual=actual_digest,
            )
        if supplied_ref is not None and not hmac.compare_digest(supplied_ref.digest, actual_digest):
            raise DigestMismatchError(
                f"Supplied digest for {supplied_ref.artifact_id}@{supplied_ref.version} does not "
                f"match registered target: expected {supplied_ref.digest}, got {actual_digest}",
                expected=supplied_ref.digest,
                actual=actual_digest,
            )
        return record

    def discover_entry_points(
        self,
        *,
        group: str = ENTRYPOINT_GROUP,
        entry_points: Iterable[Any] | None = None,
    ) -> list[ComponentRecord]:
        """Load and register components exposed via EntryPoints.

        An entry point may load either a decorated component (it carries
        `__evalkit_ref__`) or a registrar callable receiving this registry.
        """
        if entry_points is None:
            eps = importlib.metadata.entry_points()
            if hasattr(eps, "select"):
                selected = eps.select(group=group)
            else:
                selected = eps.get(group, ())
        else:
            selected = entry_points

        discovered: list[ComponentRecord] = []
        for entry_point in selected:
            loaded = entry_point.load()
            ref = getattr(loaded, "__evalkit_ref__", None)
            if isinstance(ref, ArtifactRef) and callable(loaded):
                kind = getattr(loaded, "__evalkit_kind__", None)
                if kind not in COMPONENT_KINDS:
                    raise SchemaError(
                        f"Decorated entry point {getattr(entry_point, 'name', loaded)!r} "
                        "is missing a valid __evalkit_kind__"
                    )
                metadata = getattr(loaded, "__evalkit_metadata__", None)
                discovered.append(self.register(kind, ref, loaded, metadata=metadata))
            elif callable(loaded):
                result = loaded(self)
                if result is None:
                    continue
                if isinstance(result, ComponentRecord):
                    discovered.append(self.register(result.kind, result.ref, result.target, metadata=result.metadata))
                elif isinstance(result, Iterable) and not isinstance(result, (str, bytes)):
                    for item in result:
                        if not isinstance(item, ComponentRecord):
                            raise SchemaError("Entry point registrar must return ComponentRecord items")
                        discovered.append(self.register(item.kind, item.ref, item.target, metadata=item.metadata))
                else:
                    raise SchemaError("Entry point registrar must return None, a ComponentRecord, or records")
            else:
                raise SchemaError("Entry point must load a callable")
        return discovered

    def components(self) -> tuple[ComponentRecord, ...]:
        with self._lock:
            return tuple(self._records.values())

    def clear(self) -> None:
        with self._lock:
            self._records.clear()
            self._aliases.clear()

    def __len__(self) -> int:
        with self._lock:
            return len(self._records)

    def __contains__(self, key: tuple[str, str]) -> bool:
        with self._lock:
            return key in self._records


def _version_key(version: str) -> tuple[int, int, int]:
    match = _SEMVER_RE.fullmatch(version)
    if match is None:
        raise SchemaError(f"Invalid SemVer version: {version!r}")
    return tuple(int(part) for part in match.groups())  # type: ignore[return-value]


default_registry = ComponentRegistry()


def resolve_ref(
    artifact_id: str | ArtifactRef,
    version: str | None = None,
    *,
    kind: ComponentKind | None = None,
    strict_lock: bool = False,
    registry: ComponentRegistry | None = None,
) -> ComponentRecord:
    return (registry or default_registry).resolve_ref(
        artifact_id,
        version,
        kind=kind,
        strict_lock=strict_lock,
    )


def resolve_component(
    component: Any,
    *,
    expected_kind: ComponentKind,
    registry: ComponentRegistry | None = None,
    strict_lock: bool = False,
) -> ComponentRecord:
    """Normalize a decorated callable, ComponentRecord, or ArtifactRef."""
    if isinstance(component, ComponentRecord):
        record = component
        if record.kind != expected_kind:
            raise SchemaError(
                f"Expected a {expected_kind} component, got {record.kind}"
            )
        config = record.metadata.get("config") if isinstance(record.metadata, Mapping) else None
        resources = (
            record.metadata.get("resources")
            if isinstance(record.metadata, Mapping)
            else None
        )
        actual = sha256_callable(record.target, config=config, resources=resources)
        if actual != record.ref.digest:
            raise DigestMismatchError(
                f"Stored digest for {record.ref.artifact_id}@{record.ref.version} "
                f"does not match its target: expected {record.ref.digest}, got {actual}",
                expected=record.ref.digest,
                actual=actual,
            )
        return record

    if isinstance(component, ArtifactRef):
        active_registry = registry if registry is not None else default_registry
        return active_registry.resolve_ref(
            component,
            kind=expected_kind,
            strict_lock=strict_lock,
        )

    if callable(component):
        ref = getattr(component, "__evalkit_ref__", None)
        kind = getattr(component, "__evalkit_kind__", None)
        if not isinstance(ref, ArtifactRef):
            raise SchemaError(
                f"A {expected_kind} must be decorated with @{expected_kind} or resolve to a registry record"
            )
        if kind != expected_kind:
            raise SchemaError(
                f"Expected a {expected_kind} component, got {kind!r}"
            )
        metadata = getattr(component, "__evalkit_metadata__", None) or {}
        config = metadata.get("config") if isinstance(metadata, Mapping) else None
        resources = (
            metadata.get("resources") if isinstance(metadata, Mapping) else None
        )
        actual = sha256_callable(component, config=config, resources=resources)
        if actual != ref.digest:
            raise DigestMismatchError(
                f"Component digest for {ref.artifact_id}@{ref.version} does not match "
                f"its callable: expected {ref.digest}, got {actual}",
                expected=ref.digest,
                actual=actual,
            )
        return ComponentRecord(
            kind=expected_kind,
            ref=ref,
            target=component,
            metadata=dict(metadata),
        )

    raise SchemaError(
        f"Unsupported {expected_kind} component type: {type(component).__name__}"
    )


__all__ = [
    "COMPONENT_KINDS",
    "ComponentKind",
    "ComponentRecord",
    "ComponentRegistry",
    "ENTRYPOINT_GROUP",
    "default_registry",
    "resolve_component",
    "resolve_ref",
]
