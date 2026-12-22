"""Deterministic seed context helpers shared by runners and target adapters."""

from __future__ import annotations

import inspect
from collections.abc import Callable
from contextlib import contextmanager
from contextvars import ContextVar
from typing import Any, Iterator

from .errors import SchemaError
from .hashing import sha256_obj

_SEED_CONTEXT: ContextVar[dict[str, int] | None] = ContextVar(
    "evalkit_seed_context",
    default=None,
)


def derive_sample_seed(seed: int, sample_id: str) -> int:
    """Derive a deterministic 32-bit per-sample seed from a run seed."""
    if isinstance(seed, bool) or not isinstance(seed, int):
        raise SchemaError("seed must be an integer")
    digest = sha256_obj({"seed": seed, "sample_id": sample_id})
    return int(digest.split(":", 1)[1][:8], 16)


@contextmanager
def seed_context(
    seed: int | None,
    sample_seed: int | None = None,
) -> Iterator[None]:
    """Expose ``seed``/``sample_seed`` through ``current_seed_context``."""
    handle = _SEED_CONTEXT.set(
        {"seed": seed, "sample_seed": sample_seed}
        if seed is not None and sample_seed is not None
        else None
    )
    try:
        yield
    finally:
        _SEED_CONTEXT.reset(handle)


def current_seed_context() -> dict[str, int] | None:
    """Return the active ``{"seed", "sample_seed"}`` context for this execution."""
    value = _SEED_CONTEXT.get()
    return dict(value) if value is not None else None


def _seed_parameter_support(func: Callable[..., Any]) -> tuple[bool, bool]:
    try:
        parameters = inspect.signature(func).parameters
    except (TypeError, ValueError):
        return False, False
    return ("seed" in parameters, "sample_seed" in parameters)


def test_consumes_seed(test_fn: Callable[..., Any]) -> bool:
    """Return whether a callable explicitly declares a ``seed`` or ``sample_seed`` parameter."""
    wants_seed, wants_sample_seed = _seed_parameter_support(test_fn)
    return wants_seed or wants_sample_seed


def target_consumes_seed(target: Any) -> bool:
    """Return whether a target declares seed context via parameters or explicit protocol."""
    if getattr(target, "__evalkit_seed_consumed__", False):
        return True
    if callable(target) and test_consumes_seed(target):
        return True
    for attribute in ("run", "query", "extract", "predict"):
        method = getattr(target, attribute, None)
        if callable(method) and test_consumes_seed(method):
            return True
    return False


def call_with_seed(
    func: Callable[..., Any],
    *args: Any,
    seed: int | None = None,
    sample_seed: int | None = None,
) -> Any:
    """Call ``func`` with explicit seed arguments when its signature declares them."""
    if seed is None:
        return func(*args)
    try:
        parameters = list(inspect.signature(func).parameters.values())
    except (TypeError, ValueError):
        return func(*args)
    kwargs: dict[str, Any] = {}
    positional = list(args)
    positional_only = [
        parameter
        for parameter in parameters
        if parameter.kind == inspect.Parameter.POSITIONAL_ONLY
    ]
    if positional_only:
        remaining = positional_only[len(positional):]
        if remaining and not all(
            parameter.name in ("seed", "sample_seed") for parameter in remaining
        ):
            return func(*args)
        for parameter in remaining:
            positional.append(seed if parameter.name == "seed" else sample_seed)
    for parameter in parameters:
        if parameter.kind == inspect.Parameter.POSITIONAL_ONLY:
            continue
        if parameter.name == "seed":
            kwargs["seed"] = seed
        elif parameter.name == "sample_seed":
            kwargs["sample_seed"] = sample_seed
    if not kwargs and len(positional) == len(args):
        return func(*args)
    return func(*positional, **kwargs)


__all__ = [
    "call_with_seed",
    "current_seed_context",
    "derive_sample_seed",
    "seed_context",
    "target_consumes_seed",
    "test_consumes_seed",
]
