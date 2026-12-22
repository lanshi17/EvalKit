"""Target adapter component resolution and factory invocation."""

from __future__ import annotations

import inspect
from collections.abc import Callable, Mapping
from typing import Any

from .errors import SchemaError
from .registry import ComponentRecord, ComponentRegistry
from .runner import resolve_component


def call_target_builder(
    builder: Callable[..., Any],
    config: Mapping[str, Any] | None = None,
) -> Any:
    """Invoke a target factory with optional ``config`` when accepted."""
    if not callable(builder):
        raise SchemaError(
            f"Target component must be a callable factory, got {type(builder).__name__}"
        )
    try:
        parameters = list(inspect.signature(builder).parameters.values())
    except (TypeError, ValueError):
        return builder()
    accepts_positional = any(
        parameter.kind
        in (
            inspect.Parameter.POSITIONAL_ONLY,
            inspect.Parameter.POSITIONAL_OR_KEYWORD,
        )
        for parameter in parameters
    )
    if accepts_positional:
        return builder(config)
    accepts_config_kw = any(
        parameter.kind == inspect.Parameter.VAR_KEYWORD
        or (
            parameter.kind == inspect.Parameter.KEYWORD_ONLY
            and parameter.name == "config"
        )
        for parameter in parameters
    )
    if accepts_config_kw:
        return builder(config=config)
    return builder()


def resolve_target(
    component: Any,
    *,
    registry: ComponentRegistry | None = None,
    strict_lock: bool = False,
    config: Mapping[str, Any] | None = None,
) -> tuple[Any, ComponentRecord]:
    """Resolve a locked target component and build its runtime target object."""
    record = resolve_component(
        component,
        expected_kind="target",
        registry=registry,
        strict_lock=strict_lock,
    )
    return call_target_builder(record.target, config), record


__all__ = ["call_target_builder", "resolve_target"]
