"""Canonical JSON and SHA256 hashing helpers for EvalKit core."""

from __future__ import annotations

import dataclasses
import hashlib
import hmac
import inspect
import json
import re
import textwrap
from collections.abc import Mapping
from enum import Enum
from pathlib import Path
from typing import Any, Callable

from pydantic import BaseModel

from .errors import DigestMismatchError, SchemaError

DIGEST_PREFIX = "sha256:"
DEFAULT_CHUNK_SIZE = 1024 * 1024
_DIGEST_RE = re.compile(r"^sha256:[0-9a-f]{64}$")


def _canonical_sort_key(value: Any) -> str:
    return json.dumps(
        _normalize(value),
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    )


def _normalize(value: Any) -> Any:
    if isinstance(value, BaseModel):
        return _normalize(value.model_dump(mode="json"))
    if dataclasses.is_dataclass(value) and not isinstance(value, type):
        return _normalize(dataclasses.asdict(value))
    if isinstance(value, Enum):
        return _normalize(value.value)
    if isinstance(value, Path):
        return str(value)
    if isinstance(value, Mapping):
        normalized: dict[str, Any] = {}
        for key, item in value.items():
            if not isinstance(key, str):
                raise SchemaError(f"Canonical JSON object keys must be strings, got {type(key).__name__}")
            normalized[key] = _normalize(item)
        return normalized
    if isinstance(value, (list, tuple)):
        return [_normalize(item) for item in value]
    if isinstance(value, (set, frozenset)):
        return sorted((_normalize(item) for item in value), key=_canonical_sort_key)
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    raise SchemaError(f"Object of type {type(value).__name__} is not canonically serializable")


def canonical_json(obj: Any) -> str:
    """Return deterministic compact JSON: sorted keys, UTF-8, no NaN/Inf."""
    try:
        return json.dumps(
            _normalize(obj),
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
            allow_nan=False,
        )
    except (TypeError, ValueError) as exc:
        raise SchemaError(f"Value cannot be encoded as canonical JSON: {exc}") from exc


def _digest_hex(data: bytes) -> str:
    return f"{DIGEST_PREFIX}{hashlib.sha256(data).hexdigest()}"


def sha256_bytes(data: bytes | bytearray | memoryview) -> str:
    if not isinstance(data, (bytes, bytearray, memoryview)):
        raise SchemaError("sha256_bytes expects bytes-like input")
    return _digest_hex(bytes(data))


def sha256_obj(obj: Any) -> str:
    return _digest_hex(canonical_json(obj).encode("utf-8"))


def sha256_file(path: str | Path, *, chunk_size: int = DEFAULT_CHUNK_SIZE) -> str:
    if chunk_size <= 0:
        raise SchemaError("chunk_size must be a positive integer")
    hasher = hashlib.sha256()
    with Path(path).open("rb") as handle:
        while chunk := handle.read(chunk_size):
            hasher.update(chunk)
    return f"{DIGEST_PREFIX}{hasher.hexdigest()}"


def _normalize_resource_refs(resources: Any) -> list[dict[str, Any]] | None:
    if resources is None:
        return None
    if isinstance(resources, Mapping):
        resources = [resources]
    if not isinstance(resources, (list, tuple, set, frozenset)):
        raise SchemaError("resources must be a sequence of ResourceRef values")
    normalized: list[dict[str, Any]] = []
    for item in resources:
        if hasattr(item, "model_dump"):
            payload = item.model_dump(mode="json")
        elif isinstance(item, Mapping):
            payload = dict(item)
        else:
            raise SchemaError("resources must contain ResourceRef values")
        files = payload.get("files")
        if isinstance(files, list):
            payload["files"] = sorted(
                files,
                key=lambda entry: (
                    str(entry.get("path", ""))
                    if isinstance(entry, Mapping)
                    else str(entry)
                ),
            )
        normalized.append(payload)
    normalized.sort(
        key=lambda item: (
            str(item.get("resource_id", "")),
            str(item.get("version", "")),
            str(item.get("path", "")),
            str(item.get("digest", "")),
        )
    )
    return normalized


def sha256_callable(
    func: Callable[..., Any],
    *,
    config: Any = None,
    resources: Any = None,
) -> str:
    """Digest a callable's normalized source, optionally bound to its config.

    With ``config=None`` the digest covers only the callable source (V1.0
    behavior). Supplying a canonically serializable ``config`` binds closure
    configuration into the digest so two decorated components with identical
    source and different options can never share an ArtifactRef digest.
    """
    if not callable(func):
        raise SchemaError("sha256_callable expects a callable")
    target = inspect.unwrap(func)
    try:
        source = inspect.getsource(target)
    except (OSError, TypeError) as exc:
        raise SchemaError(f"Cannot hash callable source for {target!r}: {exc}") from exc
    normalized = textwrap.dedent(source).encode("utf-8")
    source_digest = _digest_hex(normalized)
    normalized_resources = _normalize_resource_refs(resources)
    if config is None and normalized_resources is None:
        return source_digest
    if normalized_resources is None:
        return sha256_obj({"source": source_digest, "config": config})
    return sha256_obj(
        {
            "source": source_digest,
            "config": config,
            "resources": normalized_resources,
        }
    )


def _require_valid_digest(digest: Any, label: str) -> str:
    if not isinstance(digest, str) or not _DIGEST_RE.fullmatch(digest):
        raise DigestMismatchError(
            f"{label} is not a valid sha256 digest: {digest!r}",
            expected=digest if isinstance(digest, str) else None,
            actual=None,
        )
    return digest


def verify_digest(payload: Any, expected: str) -> bool:
    """Verify a payload/precomputed digest against an expected sha256 digest.

    Payload may be bytes-like, raw text (hashed as UTF-8), a precomputed digest
    string, or any other value (hashed via canonical JSON). Raises
    DigestMismatchError on any mismatch or malformed expected digest.
    """
    expected_digest = _require_valid_digest(expected, "Expected digest")
    if isinstance(payload, (bytes, bytearray, memoryview)):
        actual = _digest_hex(bytes(payload))
    elif isinstance(payload, str):
        if _DIGEST_RE.fullmatch(payload):
            actual = payload
        else:
            actual = _digest_hex(payload.encode("utf-8"))
    else:
        actual = sha256_obj(payload)
    if not hmac.compare_digest(actual, expected_digest):
        raise DigestMismatchError(
            f"Digest mismatch: expected {expected_digest}, got {actual}",
            expected=expected_digest,
            actual=actual,
        )
    return True


__all__ = [
    "DEFAULT_CHUNK_SIZE",
    "DIGEST_PREFIX",
    "canonical_json",
    "sha256_bytes",
    "sha256_callable",
    "sha256_file",
    "sha256_obj",
    "verify_digest",
]
