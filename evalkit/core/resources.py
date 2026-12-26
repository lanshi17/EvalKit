"""Fail-closed resolution and verification of locked external resources."""

from __future__ import annotations

import hmac
from collections.abc import Callable
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from .contracts import ResourceFile, ResourceRef
from .errors import ArtifactNotFoundError, DigestMismatchError, SchemaError
from .hashing import sha256_file, sha256_obj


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
    """Resolve a locked file or directory-set resource and verify it fail-closed."""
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
    if resource.files is not None:
        if not candidate.is_dir():
            raise ArtifactNotFoundError(
                f"Resource set not found: {resource.resource_id}@{resource.version} "
                f"({resource.path})"
            )
        actual_files: list[ResourceFile] = []
        for entry in resource.files:
            file_path = (candidate / entry.path).resolve()
            try:
                file_path.relative_to(candidate)
            except ValueError as exc:
                raise SchemaError(
                    f"Resource {resource.resource_id}@{resource.version} entry "
                    f"path escapes the resource directory: {entry.path!r}"
                ) from exc
            if not file_path.is_file():
                raise ArtifactNotFoundError(
                    f"Resource set file not found: {resource.resource_id}@"
                    f"{resource.version} ({resource.path}/{entry.path})"
                )
            actual = sha256_file(file_path)
            if not hmac.compare_digest(actual, entry.digest):
                raise DigestMismatchError(
                    f"Resource file digest mismatch for {resource.resource_id}@"
                    f"{resource.version} ({resource.path}/{entry.path}): "
                    f"expected {entry.digest}, got {actual}",
                    expected=entry.digest,
                    actual=actual,
                )
            actual_files.append(ResourceFile(path=entry.path, digest=actual))
        actual_digest = resource_set_digest(actual_files)
        if not hmac.compare_digest(actual_digest, resource.digest):
            raise DigestMismatchError(
                f"Resource set digest mismatch for {resource.resource_id}@"
                f"{resource.version} ({resource.path}): expected "
                f"{resource.digest}, got {actual_digest}",
                expected=resource.digest,
                actual=actual_digest,
            )
        return candidate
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


def resource_set_digest(files: Sequence[ResourceFile | Mapping[str, Any]]) -> str:
    """Return the deterministic aggregate digest for a resource file set."""

    normalized: list[dict[str, str]] = []
    for item in files:
        if isinstance(item, ResourceFile):
            path = item.path
            digest = item.digest
        elif isinstance(item, Mapping):
            path = item.get("path")
            digest = item.get("digest")
            if not isinstance(path, str) or not isinstance(digest, str):
                raise SchemaError("Resource file entries require string path and digest")
        else:
            raise SchemaError(
                "Resource file entries must be ResourceFile values or mappings"
            )
        normalized.append({"path": path, "digest": digest})
    normalized.sort(key=lambda entry: entry["path"])
    return sha256_obj({"files": normalized})


def build_resource_set(
    resource_id: str,
    version: str,
    path: str | Path,
    *,
    base_dir: str | Path | None = None,
) -> ResourceRef:
    """Build a locked directory-set ResourceRef with per-file and aggregate digests."""

    base = Path(base_dir) if base_dir is not None else Path.cwd()
    base_resolved = base.resolve()
    root = Path(path)
    candidate = (base_resolved / root).resolve() if not root.is_absolute() else root.resolve()
    try:
        relative_root = candidate.relative_to(base_resolved)
    except ValueError as exc:
        raise SchemaError(
            f"Resource set path escapes the base directory: {str(path)!r}"
        ) from exc
    if not candidate.is_dir():
        raise ArtifactNotFoundError(f"Resource set directory not found: {str(path)!r}")
    entries: list[ResourceFile] = []
    for child in sorted(candidate.rglob("*"), key=lambda item: item.as_posix()):
        if not child.is_file():
            continue
        resolved_child = child.resolve()
        try:
            relative_child = resolved_child.relative_to(candidate)
        except ValueError as exc:
            raise SchemaError(
                f"Resource set entry escapes its directory: {str(child)!r}"
            ) from exc
        entries.append(
            ResourceFile(
                path=relative_child.as_posix(),
                digest=sha256_file(resolved_child),
            )
        )
    aggregate = resource_set_digest(entries)
    return ResourceRef(
        resource_id=resource_id,
        version=version,
        path=relative_root.as_posix(),
        digest=aggregate,
        files=entries,
    )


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


__all__ = [
    "ResourceResolver",
    "build_resource_set",
    "resolve_resource",
    "resource_set_digest",
    "validate_resources",
]
