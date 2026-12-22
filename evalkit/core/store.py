"""Optional content-addressed local artifact store with digest verification."""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import uuid
from pathlib import Path
from typing import Any

from .errors import DigestMismatchError, SchemaError
from .hashing import DIGEST_PREFIX, canonical_json, sha256_file

_HEX_RE = __import__("re").compile(r"^[0-9a-f]{64}$")


def _digest_hex(digest: str) -> str:
    if not isinstance(digest, str) or not digest.startswith(DIGEST_PREFIX):
        raise DigestMismatchError(
            f"Invalid content digest: {digest!r}",
            expected=None,
            actual=digest if isinstance(digest, str) else None,
        )
    hex_part = digest[len(DIGEST_PREFIX):]
    if not _HEX_RE.fullmatch(hex_part):
        raise DigestMismatchError(
            f"Invalid content digest: {digest!r}",
            expected=None,
            actual=digest,
        )
    return hex_part


class ContentAddressedStore:
    """Store files by SHA-256 digest under ``root/objects/sha256/<ab>/<cd>/<hex>``."""

    def __init__(self, root: str | Path) -> None:
        self.root = Path(root)
        self.base = self.root / "objects"

    def object_path(self, digest: str) -> Path:
        hex_part = _digest_hex(digest)
        return self.base / "sha256" / hex_part[:2] / hex_part[2:4] / hex_part

    def exists(self, digest: str) -> bool:
        return self.object_path(digest).is_file()

    def _atomic_write(self, path: Path, data: bytes) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_name(f".{path.name}.{uuid.uuid4().hex}.tmp")
        try:
            temporary.write_bytes(data)
            os.replace(temporary, path)
        finally:
            if temporary.exists():
                temporary.unlink()

    def put_bytes(self, data: bytes) -> str:
        if not isinstance(data, (bytes, bytearray, memoryview)):
            raise SchemaError("put_bytes expects bytes-like input")
        payload = bytes(data)
        digest = f"{DIGEST_PREFIX}{hashlib.sha256(payload).hexdigest()}"
        path = self.object_path(digest)
        if path.is_file():
            self.verify(digest)
            return digest
        self._atomic_write(path, payload)
        return digest

    def put_file(self, source: str | Path) -> str:
        path = Path(source)
        if not path.is_file():
            raise SchemaError(f"Artifact source not found: {path}")
        digest = sha256_file(path)
        target = self.object_path(digest)
        if target.is_file():
            self.verify(digest)
            return digest
        target.parent.mkdir(parents=True, exist_ok=True)
        temporary = target.with_name(f".{target.name}.{uuid.uuid4().hex}.tmp")
        try:
            with path.open("rb") as reader, temporary.open("wb") as writer:
                while chunk := reader.read(1024 * 1024):
                    writer.write(chunk)
            os.replace(temporary, target)
        finally:
            if temporary.exists():
                temporary.unlink()
        self.verify(digest)
        return digest

    def verify(self, digest: str) -> Path:
        path = self.object_path(digest)
        if not path.is_file():
            from .errors import ArtifactNotFoundError

            raise ArtifactNotFoundError(f"Stored object not found: {digest}")
        actual = sha256_file(path)
        if not hmac.compare_digest(actual, digest):
            raise DigestMismatchError(
                f"Stored object digest mismatch for {digest}: got {actual}",
                expected=digest,
                actual=actual,
            )
        return path

    def read_bytes(self, digest: str) -> bytes:
        return self.verify(digest).read_bytes()

    def export(self, digest: str, destination: str | Path) -> Path:
        target = Path(destination)
        target.parent.mkdir(parents=True, exist_ok=True)
        data = self.read_bytes(digest)
        temporary = target.with_name(f".{target.name}.{uuid.uuid4().hex}.tmp")
        try:
            temporary.write_bytes(data)
            os.replace(temporary, target)
        finally:
            if temporary.exists():
                temporary.unlink()
        return target

    def snapshot(self) -> dict[str, Any]:
        entries: list[dict[str, Any]] = []
        if self.base.is_dir():
            for path in sorted(self.base.rglob("*")):
                if not path.is_file() or path.name.startswith("."):
                    continue
                rel = path.relative_to(self.root).as_posix()
                digest = f"{DIGEST_PREFIX}{path.name}"
                if path.name == _digest_hex(digest):
                    entries.append(
                        {
                            "path": rel,
                            "digest": digest,
                            "size": path.stat().st_size,
                        }
                    )
        return {
            "schema_version": "1.0.0",
            "entries": entries,
            "digest": self.snapshot_digest(entries),
        }

    @staticmethod
    def snapshot_digest(entries: list[dict[str, Any]]) -> str:
        payload = json.dumps(
            entries,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        ).encode("utf-8")
        return f"{DIGEST_PREFIX}{hashlib.sha256(payload).hexdigest()}"

    def pin(self, manifest_path: str | Path) -> Path:
        path = Path(manifest_path)
        snapshot = self.snapshot()
        path.parent.mkdir(parents=True, exist_ok=True)
        self._atomic_write(path, canonical_json(snapshot).encode("utf-8"))
        return path

    def verify_pinned(self, manifest_path: str | Path) -> dict[str, Any]:
        path = Path(manifest_path)
        if not path.is_file():
            raise SchemaError(f"Pinned store manifest not found: {path}")
        payload = json.loads(path.read_text(encoding="utf-8"))
        entries = payload.get("entries")
        if not isinstance(entries, list):
            raise SchemaError("Pinned store manifest is malformed")
        expected_digest = payload.get("digest")
        if expected_digest != self.snapshot_digest(entries):
            raise DigestMismatchError(
                "Pinned store manifest digest mismatch",
                expected=expected_digest if isinstance(expected_digest, str) else None,
                actual=self.snapshot_digest(entries),
            )
        for entry in entries:
            digest = entry.get("digest")
            self.verify(digest)
        return payload

    def clear(self) -> None:
        """Remove all stored objects (explicit maintenance operation)."""
        if self.base.is_dir():
            for path in sorted(self.base.rglob("*"), reverse=True):
                if path.is_file():
                    path.unlink()


__all__ = ["ContentAddressedStore"]
