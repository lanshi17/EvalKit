"""Fail-closed resolution and verification of locked external resources."""

from __future__ import annotations

import hmac
from collections.abc import Callable
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from .contracts import ResourceRef
from .errors import ArtifactNotFoundError, DigestMismatchError, SchemaError
from .hashing import sha256_file


class ResourceResolver:
    """Resolve locked resources and memoize derived values by resource digest."""

    def __init__(self, *, base_dir: str | Path | None = None) -> None:
        self.base_dir = base_dir
        self._cache: dict[tuple[str, str, str, str], Any] = {}
        self._paths: dict[tuple[str, str, str, str], Path] = {}

    def resolve(self, resource: ResourceRef) -> Path:
        key = (
            resource.resource_id,
            resource.version,
            resource.path,
            resource.digest,
        )
        cached = self._paths.get(key)
        if cached is not None:
            return cached
        path = resolve_resource(resource, base_dir=self.base_dir)
        self._paths[key] = path
        return path

    def read_bytes(self, resource: ResourceRef) -> bytes:
        return self.resolve(resource).read_bytes()

    def load(
        self,
        resource: ResourceRef,
        loader: Callable[[Path], Any],
    ) -> Any:
        """Resolve, verify, and cache ``loader(path)`` once per resource digest."""
        key = (
            resource.resource_id,
            resource.version,
            resource.path,
            resource.digest,
        )
        if key in self._cache:
            return self._cache[key]
        value = loader(self.resolve(resource))
        self._cache[key] = value
        return value

    def closure(self, resources: Sequence[ResourceRef]) -> dict[str, Path]:
        """Resolve a resource closure (dependency closure) by resource_id."""
        return {
            resource.resource_id: self.resolve(resource)
            for resource in resources
        }

    def clear(self) -> None:
        self._cache.clear()
        self._paths.clear()


def resolve_resource(
    resource: ResourceRef,
    *,
    base_dir: str | Path | None = None,
) -> Path:
    """Resolve a locked resource file and verify its digest fail-closed."""
    if not isinstance(resource, ResourceRef):
        raise SchemaError("resolve_resource expects a ResourceRef")
    base = Path(base_dir) if base_dir is not None else Path.cwd()
    base_resolved = base.resolve()
    candidate = (base_resolved / resource.path).resolve()
    try:
        candidate.relative_to(base_resolved)
    except ValueError as exc:
        raise SchemaError(
            f"Resource {resource.resource_id}@{resource.version} path escapes the "
            f"base directory: {resource.path!r}"
        ) from exc
    if not candidate.is_file():
        raise ArtifactNotFoundError(
            f"Resource not found: {resource.resource_id}@{resource.version} "
            f"({resource.path})"
        )
    actual = sha256_file(candidate)
    if not hmac.compare_digest(actual, resource.digest):
        raise DigestMismatchError(
            f"Resource digest mismatch for {resource.resource_id}@{resource.version} "
            f"({resource.path}): expected {resource.digest}, got {actual}",
            expected=resource.digest,
            actual=actual,
        )
    return candidate


def validate_resources(
    resources: Sequence[ResourceRef | Mapping[str, Any]] | None,
    *,
    base_dir: str | Path | None = None,
) -> list[ResourceRef]:
    """Normalize, deduplicate, and fail-closed resolve declared resources."""
    if resources is None:
        return []
    if isinstance(resources, (str, bytes, Mapping)):
        raise SchemaError("resources must be a sequence of ResourceRef declarations")
    normalized: list[ResourceRef] = []
    seen_ids: set[str] = set()
    seen_keys: set[tuple[str, str, str, str]] = set()
    for item in resources:
        if isinstance(item, ResourceRef):
            ref = item
        elif isinstance(item, Mapping):
            try:
                ref = ResourceRef.model_validate(dict(item))
            except ValidationError as exc:
                raise SchemaError(f"Invalid resource declaration: {exc}") from exc
        else:
            raise SchemaError(
                f"Resource declaration must be a ResourceRef or mapping, got {type(item).__name__}"
            )
        key = (ref.resource_id, ref.version, ref.path, ref.digest)
        if key in seen_keys:
            continue
        if ref.resource_id in seen_ids:
            raise SchemaError(
                f"Conflicting resource declarations for resource_id {ref.resource_id!r}"
            )
        seen_keys.add(key)
        seen_ids.add(ref.resource_id)
        resolve_resource(ref, base_dir=base_dir)
        normalized.append(ref)
    return sorted(normalized, key=lambda ref: (ref.resource_id, ref.version))


__all__ = ["ResourceResolver", "resolve_resource", "validate_resources"]
