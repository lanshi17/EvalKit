"""Target adapter component resolution and factory invocation."""

from __future__ import annotations

import inspect
from collections.abc import Callable, Mapping
from typing import Any

from .errors import SchemaError
from .registry import ComponentRecord, ComponentRegistry, resolve_component


def call_target_builder(
    builder: Callable[..., Any],
    config: Mapping[str, Any] | None = None,
) -> Any:
    """Invoke a target factory, forwarding runtime ``config`` only when accepted.

    A factory accepts runtime config through a parameter named ``config``
    (positional-only, positional-or-keyword, or keyword-only) or ``**kwargs``.
    Parameters with other names are never filled with config; required
    parameters that cannot be satisfied raise ``SchemaError``.
    """
    if not callable(builder):
        raise SchemaError(
            f"Target component must be a callable factory, got {type(builder).__name__}"
        )
    try:
        parameters = list(inspect.signature(builder).parameters.values())
    except (TypeError, ValueError):
        return builder()
    config_param = next(
        (parameter for parameter in parameters if parameter.name == "config"),
        None,
    )
    if config_param is not None and (
        config_param.kind
        in (
            inspect.Parameter.POSITIONAL_ONLY,
            inspect.Parameter.POSITIONAL_OR_KEYWORD,
            inspect.Parameter.KEYWORD_ONLY,
        )
    ):
        if config_param.kind is inspect.Parameter.POSITIONAL_ONLY:
            return builder(config)
        return builder(config=config)
    if any(
        parameter.kind is inspect.Parameter.VAR_KEYWORD
        for parameter in parameters
    ):
        return builder(config=config)
    required = [
        parameter
        for parameter in parameters
        if parameter.default is inspect.Parameter.empty
        and parameter.kind
        not in (
            inspect.Parameter.VAR_POSITIONAL,
            inspect.Parameter.VAR_KEYWORD,
        )
    ]
    if required:
        names = ", ".join(parameter.name for parameter in required)
        raise SchemaError(
            "Target factory must accept runtime config via a parameter named "
            f"'config' or **kwargs; unsupported required parameter(s): {names}"
        )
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
