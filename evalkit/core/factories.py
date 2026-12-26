"""Shared runtime-config invocation protocol for component factories."""

from __future__ import annotations

import inspect
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any

from .errors import SchemaError
from .hashing import canonical_json
from .paths import ProjectPaths, project_paths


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
    project_root: str | Path | None = None,
    context: ProjectPaths | None = None,
) -> Any:
    """Invoke a component factory, forwarding runtime ``config`` only when accepted.

    A factory accepts runtime config through a parameter named ``config``
    (positional-only, positional-or-keyword, or keyword-only) or ``**kwargs``.
    Optional parameters named ``project_root`` and ``context`` receive the
    resolved project root and :class:`ProjectPaths` layout; they are injected
    only when the factory declares them explicitly.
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
    by_name = {parameter.name: parameter for parameter in parameters}
    config_param = next(
        (parameter for parameter in parameters if parameter.name == "config"),
        None,
    )
    has_var_keyword = any(
        parameter.kind is inspect.Parameter.VAR_KEYWORD
        for parameter in parameters
    )
    root_param = by_name.get("project_root")
    context_param = by_name.get("context")
    values: dict[str, Any] = {}
    accepted_kinds = (
        inspect.Parameter.POSITIONAL_ONLY,
        inspect.Parameter.POSITIONAL_OR_KEYWORD,
        inspect.Parameter.KEYWORD_ONLY,
    )
    if config_param is not None and config_param.kind in accepted_kinds:
        values["config"] = config
    if root_param is not None and root_param.kind in accepted_kinds:
        values["project_root"] = project_paths(project_root).root
    if context_param is not None and context_param.kind in accepted_kinds:
        values["context"] = (
            context if context is not None else project_paths(project_root)
        )

    positional: list[Any] = []
    keyword: dict[str, Any] = {}
    last_positional_only = max(
        (
            index
            for index, parameter in enumerate(parameters)
            if parameter.kind is inspect.Parameter.POSITIONAL_ONLY
            and parameter.name in values
        ),
        default=-1,
    )
    for index, parameter in enumerate(parameters):
        if parameter.kind is inspect.Parameter.POSITIONAL_ONLY:
            if parameter.name in values:
                positional.append(values[parameter.name])
            elif index <= last_positional_only:
                if parameter.default is inspect.Parameter.empty:
                    raise SchemaError(
                        f"{label} factory required parameter {parameter.name!r} "
                        "cannot be satisfied"
                    )
                positional.append(parameter.default)
        elif parameter.kind in (
            inspect.Parameter.POSITIONAL_OR_KEYWORD,
            inspect.Parameter.KEYWORD_ONLY,
        ) and parameter.name in values:
            keyword[parameter.name] = values[parameter.name]
    if has_var_keyword and config_param is None:
        keyword["config"] = config

    required = [
        parameter
        for parameter in parameters
        if parameter.default is inspect.Parameter.empty
        and parameter.kind
        not in (
            inspect.Parameter.VAR_POSITIONAL,
            inspect.Parameter.VAR_KEYWORD,
        )
        and parameter.name not in values
    ]
    if required:
        names = ", ".join(parameter.name for parameter in required)
        raise SchemaError(
            f"{label} factory must accept runtime config via a parameter named "
            f"'config', **kwargs, or injected project context; unsupported "
            f"required parameter(s): {names}"
        )
    return factory(*positional, **keyword)


__all__ = ["call_factory", "normalize_runtime_config"]
