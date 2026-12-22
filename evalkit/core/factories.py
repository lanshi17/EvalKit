"""Shared runtime-config invocation protocol for component factories."""

from __future__ import annotations

import inspect
from collections.abc import Callable, Mapping
from typing import Any

from .errors import SchemaError
from .hashing import canonical_json


def normalize_runtime_config(
    config: Mapping[str, Any] | None,
    *,
    label: str = "Runtime config",
) -> dict[str, Any] | None:
    """Validate and copy a runtime config mapping; fail closed if not canonical JSON."""
    if config is None:
        return None
    if not isinstance(config, Mapping):
        raise SchemaError(f"{label} must be a mapping or None")
    normalized = dict(config)
    canonical_json(normalized)
    return normalized


def call_factory(
    factory: Callable[..., Any],
    config: Mapping[str, Any] | None = None,
    *,
    label: str = "Component",
) -> Any:
    """Invoke a component factory, forwarding runtime ``config`` only when accepted.

    A factory accepts runtime config through a parameter named ``config``
    (positional-only, positional-or-keyword, or keyword-only) or ``**kwargs``.
    Parameters with other names are never filled with config; required
    parameters that cannot be satisfied raise ``SchemaError``.
    """
    if not callable(factory):
        raise SchemaError(
            f"{label} component must be a callable factory, got {type(factory).__name__}"
        )
    try:
        parameters = list(inspect.signature(factory).parameters.values())
    except (TypeError, ValueError):
        return factory()
    config_param = next(
        (parameter for parameter in parameters if parameter.name == "config"),
        None,
    )
    if config_param is not None and config_param.kind in (
        inspect.Parameter.POSITIONAL_ONLY,
        inspect.Parameter.POSITIONAL_OR_KEYWORD,
        inspect.Parameter.KEYWORD_ONLY,
    ):
        if config_param.kind is inspect.Parameter.POSITIONAL_ONLY:
            return factory(config)
        return factory(config=config)
    if any(parameter.kind is inspect.Parameter.VAR_KEYWORD for parameter in parameters):
        return factory(config=config)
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
            f"{label} factory must accept runtime config via a parameter named "
            f"'config' or **kwargs; unsupported required parameter(s): {names}"
        )
    return factory()


__all__ = ["call_factory", "normalize_runtime_config"]
