"""EvalKit error hierarchy."""

from __future__ import annotations


class EvalKitError(Exception):
    """Base class for all EvalKit failures."""


class SchemaError(EvalKitError):
    """Raised when a schema or structural contract cannot be satisfied."""


class DigestMismatchError(EvalKitError):
    """Raised when an artifact digest cannot be verified (Fail-Closed)."""

    def __init__(
        self,
        message: str,
        *,
        expected: str | None = None,
        actual: str | None = None,
    ) -> None:
        super().__init__(message)
        self.expected = expected
        self.actual = actual


class RegistryConflictError(EvalKitError):
    """Raised when the same artifact id/version is registered incompatibly."""


class ArtifactNotFoundError(EvalKitError):
    """Raised when a requested artifact cannot be resolved."""


class VersionLockError(EvalKitError):
    """Raised when strict lock forbids implicit/loose version resolution."""


__all__ = [
    "ArtifactNotFoundError",
    "DigestMismatchError",
    "EvalKitError",
    "RegistryConflictError",
    "SchemaError",
    "VersionLockError",
]
