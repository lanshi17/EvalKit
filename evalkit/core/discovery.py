"""Public component discovery and bulk registration helpers."""

from __future__ import annotations

import importlib
import inspect
import warnings
from collections.abc import Iterable
from types import ModuleType
from typing import Any
from weakref import WeakSet

from .contracts import ArtifactRef
from .errors import SchemaError
from .registry import (
    COMPONENT_KINDS,
    ComponentRecord,
    ComponentRegistry,
    default_registry,
)
from .targets import builtin_target_test_ref, register_builtin_target_test

_WARNED_BUILTIN_DUPLICATES: WeakSet[ComponentRegistry] = WeakSet()
_BULK_BUILTIN_REGISTRIES: WeakSet[ComponentRegistry] = WeakSet()


def _warn_duplicate_builtin(registry: ComponentRegistry) -> None:
    if registry in _WARNED_BUILTIN_DUPLICATES:
        return
    _WARNED_BUILTIN_DUPLICATES.add(registry)
    warnings.warn(
        "register_components() already registers the built-in target_predict "
        "test by default; it was already registered on this registry, so a "
        "manual register_builtin_target_test() call is redundant. Remove the "
        "manual call or pass include_builtin=False to silence this warning.",
        DeprecationWarning,
        stacklevel=3,
    )


def _component_from_object(value: Any) -> ComponentRecord | None:
    ref = getattr(value, "__evalkit_ref__", None)
    kind = getattr(value, "__evalkit_kind__", None)
    if not isinstance(ref, ArtifactRef) or kind not in COMPONENT_KINDS:
        return None
    if not callable(value):
        return None
    metadata = getattr(value, "__evalkit_metadata__", None) or {}
    if not isinstance(metadata, dict):
        metadata = dict(metadata)
    return ComponentRecord(
        kind=kind,  # type: ignore[arg-type]
        ref=ref,
        target=value,
        metadata=dict(metadata),
    )


def _iter_decorated(source: Any) -> Iterable[Any]:
    if isinstance(source, str):
        source = importlib.import_module(source)
    if isinstance(source, ModuleType):
        for name in sorted(vars(source)):
            yield getattr(source, name)
        return
    if inspect.isfunction(source) or inspect.isclass(source) or callable(source):
        yield source
        return
    if isinstance(source, Iterable):
        for item in source:
            yield item
        return
    raise SchemaError(
        "collect_components expects a module/package, import path, decorated "
        f"callable, or iterable, got {type(source).__name__}"
    )


def collect_components(source: Any) -> list[ComponentRecord]:
    """Collect decorated components from a module/package or iterable.

    Only callables carrying EvalKit's public component metadata attributes are
    returned. Duplicate ``(artifact_id, version)`` entries with conflicting
    digests or kinds fail closed.
    """
    records: list[ComponentRecord] = []
    by_key: dict[tuple[str, str], ComponentRecord] = {}
    for value in _iter_decorated(source):
        record = _component_from_object(value)
        if record is None:
            continue
        key = (record.ref.artifact_id, record.ref.version)
        existing = by_key.get(key)
        if existing is not None:
            if (
                existing.kind != record.kind
                or existing.ref.digest != record.ref.digest
            ):
                raise SchemaError(
                    "Conflicting decorated components for "
                    f"{record.ref.artifact_id}@{record.ref.version}"
                )
            continue
        by_key[key] = record
        records.append(record)
    return records


def register_components(
    registry: ComponentRegistry | None = None,
    *sources: Any,
    include_builtin: bool = True,
) -> list[ComponentRecord]:
    """Collect and register decorated components in bulk.

    If the first argument is a registry instance it is used as the target;
    otherwise all arguments are treated as component sources and registered in
    the default registry. By default the built-in ``target_predict`` test is
    registered as well and returned in the complete ``ComponentRecord`` list;
    pass ``include_builtin=False`` to omit it.
    """
    if isinstance(registry, ComponentRegistry):
        active = registry
        originals = sources
    else:
        active = default_registry
        originals = (registry, *sources)
    registered: list[ComponentRecord] = []
    seen: set[tuple[str, str, str]] = set()
    if include_builtin:
        builtin_ref = builtin_target_test_ref()
        if (builtin_ref.artifact_id, builtin_ref.version) in active:
            if active not in _BULK_BUILTIN_REGISTRIES:
                _warn_duplicate_builtin(active)
        else:
            _BULK_BUILTIN_REGISTRIES.discard(active)
        builtin_ref = register_builtin_target_test(active)
        _BULK_BUILTIN_REGISTRIES.add(active)
        builtin_record = active.resolve_ref(
            builtin_ref,
            kind="test",
            strict_lock=False,
        )
        key = (
            builtin_record.kind,
            builtin_record.ref.artifact_id,
            builtin_record.ref.version,
        )
        registered.append(builtin_record)
        seen.add(key)
    for source in originals:
        for record in collect_components(source):
            registered_record = active.register(
                record.kind,
                record.ref,
                record.target,
                metadata=dict(record.metadata),
            )
            for alias in record.metadata.get("aliases") or ():
                if (
                    isinstance(alias, (list, tuple))
                    and len(alias) == 2
                    and all(isinstance(part, str) for part in alias)
                ):
                    active.register_alias(alias[0], alias[1], registered_record)
            key = (
                registered_record.kind,
                registered_record.ref.artifact_id,
                registered_record.ref.version,
            )
            if key in seen:
                continue
            seen.add(key)
            registered.append(registered_record)
    return registered


__all__ = ["collect_components", "register_components"]
