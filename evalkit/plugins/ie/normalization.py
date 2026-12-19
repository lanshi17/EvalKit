"""JSON semantic normalization with tolerance, explicit aliases, and locked refs."""

from __future__ import annotations

import hmac
import math
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, Literal

from evalkit.core import ArtifactRef, DigestMismatchError, SchemaError
from evalkit.core.hashing import sha256_obj

MismatchKind = Literal["missing", "extra", "type", "value"]


def _validate_alias_mapping(aliases: Mapping[str, str] | None) -> dict[str, str]:
    if aliases is None:
        return {}
    if not isinstance(aliases, Mapping):
        raise SchemaError("aliases must be an explicit mapping from alias to canonical text")
    normalized: dict[str, str] = {}
    for key, value in aliases.items():
        if not isinstance(key, str) or not key.strip():
            raise SchemaError("alias keys must be non-empty strings")
        if not isinstance(value, str) or not value.strip():
            raise SchemaError("alias values must be non-empty strings")
        normalized[key] = value
    return normalized


@dataclass(frozen=True)
class EntityAliasMap:
    aliases: Mapping[str, str]
    ref: ArtifactRef | None = None

    def __post_init__(self) -> None:
        cleaned = _validate_alias_mapping(self.aliases)
        object.__setattr__(self, "aliases", cleaned)
        if self.ref is not None:
            self.verify(self.ref)

    @classmethod
    def from_aliases(
        cls,
        aliases: Mapping[str, str],
        *,
        artifact_id: str = "ie_entity_aliases",
        version: str = "1.0.0",
        locked: bool = True,
    ) -> EntityAliasMap:
        cleaned = _validate_alias_mapping(aliases)
        ref = None
        if locked:
            ref = ArtifactRef(
                artifact_id=artifact_id,
                version=version,
                digest=sha256_obj(cleaned),
            )
        return cls(aliases=cleaned, ref=ref)

    @property
    def artifact_ref(self) -> ArtifactRef | None:
        return self.ref

    def verify(self, ref: ArtifactRef | None = None) -> bool:
        target = ref if ref is not None else self.ref
        if target is None:
            return True
        actual = sha256_obj(dict(self.aliases))
        if not hmac.compare_digest(actual, target.digest):
            raise DigestMismatchError(
                f"Entity alias map does not match locked artifact digest: "
                f"expected {target.digest}, got {actual}",
                expected=target.digest,
                actual=actual,
            )
        return True


def lock_alias_map(
    aliases: Mapping[str, str],
    *,
    artifact_id: str = "ie_entity_aliases",
    version: str = "1.0.0",
) -> ArtifactRef:
    cleaned = _validate_alias_mapping(aliases)
    return ArtifactRef(
        artifact_id=artifact_id,
        version=version,
        digest=sha256_obj(cleaned),
    )


def resolve_alias_mapping(
    aliases: Mapping[str, str] | EntityAliasMap | ArtifactRef | None = None,
    *,
    alias_ref: ArtifactRef | None = None,
) -> tuple[dict[str, str], ArtifactRef | None]:
    if isinstance(aliases, ArtifactRef):
        if alias_ref is not None and (
            not hmac.compare_digest(aliases.digest, alias_ref.digest)
            or aliases.artifact_id != alias_ref.artifact_id
            or aliases.version != alias_ref.version
        ):
            raise SchemaError("aliases ArtifactRef and alias_ref disagree")
        raise SchemaError(
            "An ArtifactRef alias lock requires an explicit alias mapping or "
            "EntityAliasMap; implicit external dictionaries are forbidden"
        )
    if isinstance(aliases, EntityAliasMap):
        aliases.verify(alias_ref)
        mapping = dict(aliases.aliases)
        active_ref = alias_ref or aliases.ref
        if active_ref is None:
            return mapping, None
        aliases.verify(active_ref)
        return mapping, active_ref
    mapping = _validate_alias_mapping(aliases if aliases is not None else None)
    if alias_ref is not None:
        if not isinstance(alias_ref, ArtifactRef):
            raise SchemaError("alias_ref must be an ArtifactRef")
        actual = sha256_obj(mapping)
        if not hmac.compare_digest(actual, alias_ref.digest):
            raise DigestMismatchError(
                f"Alias mapping does not match locked alias_ref: "
                f"expected {alias_ref.digest}, got {actual}",
                expected=alias_ref.digest,
                actual=actual,
            )
    return mapping, alias_ref


def apply_aliases(value: Any, aliases: Mapping[str, str]) -> Any:
    if isinstance(value, str):
        return aliases.get(value, value)
    if isinstance(value, Mapping):
        return {
            key: apply_aliases(value[key], aliases)
            for key in sorted(value, key=lambda item: str(item))
        }
    if isinstance(value, (list, tuple)):
        return [apply_aliases(item, aliases) for item in value]
    return value


def normalize_json_value(
    value: Any,
    *,
    aliases: Mapping[str, str] | EntityAliasMap | ArtifactRef | None = None,
    alias_ref: ArtifactRef | None = None,
) -> Any:
    mapping, _ = resolve_alias_mapping(aliases, alias_ref=alias_ref)
    return apply_aliases(value, mapping)


def normalize_entity(
    entity: Mapping[str, Any],
    *,
    aliases: Mapping[str, str] | EntityAliasMap | ArtifactRef | None = None,
    alias_ref: ArtifactRef | None = None,
) -> dict[str, Any]:
    mapping, _ = resolve_alias_mapping(aliases, alias_ref=alias_ref)
    return apply_aliases(entity, mapping)


@dataclass(frozen=True)
class JSONMismatch:
    path: str
    kind: MismatchKind
    expected: Any = None
    actual: Any = None

    def as_dict(self) -> dict[str, Any]:
        return {
            "path": self.path,
            "kind": self.kind,
            "expected": self.expected,
            "actual": self.actual,
        }


@dataclass
class JSONCompareResult:
    equal: bool
    mismatches: list[JSONMismatch]
    expected_leaves: int
    actual_leaves: int
    matched_leaves: int

    @property
    def is_equal(self) -> bool:
        return self.equal

    @property
    def precision(self) -> float:
        if self.actual_leaves == 0:
            return 1.0 if self.equal else 0.0
        return self.matched_leaves / self.actual_leaves

    @property
    def recall(self) -> float:
        if self.expected_leaves == 0:
            return 1.0 if self.equal else 0.0
        return self.matched_leaves / self.expected_leaves

    @property
    def field_f1(self) -> float:
        precision = self.precision
        recall = self.recall
        if precision + recall == 0:
            return 0.0
        return 2.0 * precision * recall / (precision + recall)

    def as_dict(self) -> dict[str, Any]:
        return {
            "equal": self.equal,
            "mismatches": [mismatch.as_dict() for mismatch in self.mismatches],
            "expected_leaves": self.expected_leaves,
            "actual_leaves": self.actual_leaves,
            "matched_leaves": self.matched_leaves,
            "precision": self.precision,
            "recall": self.recall,
            "field_f1": self.field_f1,
        }


def _leaf_count(value: Any) -> int:
    if isinstance(value, Mapping) and value:
        return sum(_leaf_count(item) for item in value.values())
    if isinstance(value, (list, tuple)) and value:
        return sum(_leaf_count(item) for item in value)
    return 1


def _compare_recursive(
    expected: Any,
    actual: Any,
    path: str,
    *,
    abs_tol: float,
    rel_tol: float,
    mismatches: list[JSONMismatch],
) -> tuple[int, int, int]:
    if isinstance(expected, Mapping) and isinstance(actual, Mapping):
        if not expected and not actual:
            return 1, 1, 1
        expected_leaves = 0
        actual_leaves = 0
        matched = 0
        if not expected or not actual:
            expected_leaves += 1 if not expected else 0
            actual_leaves += 1 if not actual else 0
        expected_keys = set(expected.keys())
        actual_keys = set(actual.keys())
        for key in sorted(expected_keys - actual_keys, key=str):
            mismatches.append(
                JSONMismatch(
                    path=f"{path}.{key}",
                    kind="missing",
                    expected=expected[key],
                    actual=None,
                )
            )
            expected_leaves += _leaf_count(expected[key])
        for key in sorted(actual_keys - expected_keys, key=str):
            mismatches.append(
                JSONMismatch(
                    path=f"{path}.{key}",
                    kind="extra",
                    expected=None,
                    actual=actual[key],
                )
            )
            actual_leaves += _leaf_count(actual[key])
        for key in sorted(expected_keys & actual_keys, key=str):
            e, a, m = _compare_recursive(
                expected[key],
                actual[key],
                f"{path}.{key}",
                abs_tol=abs_tol,
                rel_tol=rel_tol,
                mismatches=mismatches,
            )
            expected_leaves += e
            actual_leaves += a
            matched += m
        return expected_leaves, actual_leaves, matched

    if isinstance(expected, (list, tuple)) and isinstance(actual, (list, tuple)):
        if not expected and not actual:
            return 1, 1, 1
        expected_leaves = 0
        actual_leaves = 0
        matched = 0
        if not expected or not actual:
            expected_leaves += 1 if not expected else 0
            actual_leaves += 1 if not actual else 0
        common = min(len(expected), len(actual))
        for index in range(common):
            e, a, m = _compare_recursive(
                expected[index],
                actual[index],
                f"{path}[{index}]",
                abs_tol=abs_tol,
                rel_tol=rel_tol,
                mismatches=mismatches,
            )
            expected_leaves += e
            actual_leaves += a
            matched += m
        for index in range(common, len(expected)):
            mismatches.append(
                JSONMismatch(
                    path=f"{path}[{index}]",
                    kind="missing",
                    expected=expected[index],
                    actual=None,
                )
            )
            expected_leaves += _leaf_count(expected[index])
        for index in range(common, len(actual)):
            mismatches.append(
                JSONMismatch(
                    path=f"{path}[{index}]",
                    kind="extra",
                    expected=None,
                    actual=actual[index],
                )
            )
            actual_leaves += _leaf_count(actual[index])
        return expected_leaves, actual_leaves, matched

    expected_is_bool = isinstance(expected, bool)
    actual_is_bool = isinstance(actual, bool)
    expected_is_number = isinstance(expected, (int, float)) and not expected_is_bool
    actual_is_number = isinstance(actual, (int, float)) and not actual_is_bool
    if expected_is_number and actual_is_number:
        if math.isclose(
            float(expected),
            float(actual),
            rel_tol=rel_tol,
            abs_tol=abs_tol,
        ):
            return 1, 1, 1
        mismatches.append(
            JSONMismatch(
                path=path,
                kind="value",
                expected=expected,
                actual=actual,
            )
        )
        return 1, 1, 0

    same_type = type(expected) is type(actual)
    if not same_type:
        mismatches.append(
            JSONMismatch(
                path=path,
                kind="type",
                expected=expected,
                actual=actual,
            )
        )
        return _leaf_count(expected), _leaf_count(actual), 0
    if expected == actual:
        return 1, 1, 1
    mismatches.append(
        JSONMismatch(
            path=path,
            kind="value",
            expected=expected,
            actual=actual,
        )
    )
    return 1, 1, 0


def _validate_tolerance(value: float, label: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise SchemaError(f"{label} must be a non-negative finite number")
    numeric = float(value)
    if numeric < 0 or not math.isfinite(numeric):
        raise SchemaError(f"{label} must be a non-negative finite number")
    return numeric


def compare_json(
    expected: Any,
    actual: Any,
    *,
    abs_tol: float = 0.0,
    rel_tol: float = 0.0,
    aliases: Mapping[str, str] | EntityAliasMap | ArtifactRef | None = None,
    alias_ref: ArtifactRef | None = None,
) -> JSONCompareResult:
    abs_tolerance = _validate_tolerance(abs_tol, "abs_tol")
    rel_tolerance = _validate_tolerance(rel_tol, "rel_tol")
    mapping, _ = resolve_alias_mapping(aliases, alias_ref=alias_ref)
    normalized_expected = apply_aliases(expected, mapping)
    normalized_actual = apply_aliases(actual, mapping)
    mismatches: list[JSONMismatch] = []
    expected_leaves, actual_leaves, matched_leaves = _compare_recursive(
        normalized_expected,
        normalized_actual,
        "$",
        abs_tol=abs_tolerance,
        rel_tol=rel_tolerance,
        mismatches=mismatches,
    )
    return JSONCompareResult(
        equal=not mismatches,
        mismatches=mismatches,
        expected_leaves=expected_leaves,
        actual_leaves=actual_leaves,
        matched_leaves=matched_leaves,
    )


def json_semantically_equal(
    expected: Any,
    actual: Any,
    **kwargs: Any,
) -> bool:
    return compare_json(expected, actual, **kwargs).equal


class IENormalizer:
    """Reusable semantic normalizer with explicit aliases and tolerances."""

    def __init__(
        self,
        *,
        aliases: Mapping[str, str] | EntityAliasMap | ArtifactRef | None = None,
        alias_ref: ArtifactRef | None = None,
        abs_tol: float = 0.0,
        rel_tol: float = 0.0,
    ) -> None:
        self.abs_tol = _validate_tolerance(abs_tol, "abs_tol")
        self.rel_tol = _validate_tolerance(rel_tol, "rel_tol")
        mapping, active_ref = resolve_alias_mapping(aliases, alias_ref=alias_ref)
        self.aliases = mapping
        self.alias_ref = active_ref

    def normalize(self, value: Any) -> Any:
        return apply_aliases(value, self.aliases)

    def compare(self, expected: Any, actual: Any) -> JSONCompareResult:
        return compare_json(
            expected,
            actual,
            abs_tol=self.abs_tol,
            rel_tol=self.rel_tol,
            aliases=self.aliases,
        )

    def equal(self, expected: Any, actual: Any) -> bool:
        return self.compare(expected, actual).equal


__all__ = [
    "EntityAliasMap",
    "IENormalizer",
    "JSONCompareResult",
    "JSONMismatch",
    "MismatchKind",
    "apply_aliases",
    "compare_json",
    "json_semantically_equal",
    "lock_alias_map",
    "normalize_entity",
    "normalize_json_value",
    "resolve_alias_mapping",
]
