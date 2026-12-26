"""Target adapter resolution, standard target protocol, and factory invocation."""

from __future__ import annotations

import inspect
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any, Protocol, runtime_checkable

from pydantic import ValidationError

from .contracts import ArtifactRef, Sample, SampleView
from .errors import SchemaError
from .factories import call_factory
from .hashing import sha256_callable
from .paths import ProjectPaths
from .registry import (
    ComponentRecord,
    ComponentRegistry,
    default_registry,
    resolve_component,
)
from .seeds import call_with_seed, current_seed_context

_TARGET_PREDICT_ID = "target_predict"
_TARGET_PREDICT_VERSION = "1.0.0"
_TARGET_PREDICT_METADATA: dict[str, Any] = {"builtin": True}


def call_target_builder(
    builder: Callable[..., Any],
    config: Mapping[str, Any] | None = None,
    *,
    project_root: str | Path | None = None,
    context: ProjectPaths | None = None,
) -> Any:
    """Invoke a target factory, forwarding runtime ``config`` only when accepted."""
    return call_factory(
        builder,
        config,
        label="Target",
        project_root=project_root,
        context=context,
    )


def resolve_target(
    component: Any,
    *,
    registry: ComponentRegistry | None = None,
    strict_lock: bool = False,
    config: Mapping[str, Any] | None = None,
    project_root: str | Path | None = None,
    context: ProjectPaths | None = None,
) -> tuple[Any, ComponentRecord]:
    """Resolve a locked target component and build its runtime target object."""
    record = resolve_component(
        component,
        expected_kind="target",
        registry=registry,
        strict_lock=strict_lock,
    )
    return (
        call_target_builder(
            record.target,
            config,
            project_root=project_root,
            context=context,
        ),
        record,
    )


@runtime_checkable
class Target(Protocol):
    """Standard target protocol: predict one sample and return a prediction mapping."""

    def predict(self, sample: SampleView) -> Mapping[str, Any]:
        """Return the prediction mapping for ``sample``."""


def _coerce_sample_view(sample: Any) -> SampleView:
    if isinstance(sample, SampleView):
        return sample
    if isinstance(sample, Sample):
        return SampleView(sample)
    if isinstance(sample, Mapping):
        try:
            model = Sample.model_validate(dict(sample))
        except ValidationError as exc:
            raise SchemaError(f"Invalid sample for target evaluation: {exc}") from exc
        return SampleView(model)
    raise SchemaError(
        "Target sample must be a Sample, SampleView, or mapping, got "
        f"{type(sample).__name__}"
    )


def predict_with_target(
    target: Any,
    sample: Sample | SampleView | Mapping[str, Any],
    *,
    seed: int | None = None,
    sample_seed: int | None = None,
) -> dict[str, Any]:
    """Invoke a standard target on one sample and return its prediction mapping."""
    view = _coerce_sample_view(sample)
    predictor = getattr(target, "predict", None)
    if callable(predictor):
        raw = call_with_seed(predictor, view, seed=seed, sample_seed=sample_seed)
    elif callable(target):
        raw = call_with_seed(target, view, seed=seed, sample_seed=sample_seed)
    else:
        raise SchemaError("Target must expose predict(sample) or be callable")
    if inspect.isawaitable(raw):
        raise SchemaError("Async targets are not supported by the built-in prediction test")
    if not isinstance(raw, Mapping):
        raise SchemaError(
            f"Target prediction must be a mapping, got {type(raw).__name__}"
        )
    return dict(raw)


def target_predict(sample: Any, target: Any) -> dict[str, Any]:
    """Built-in generic test component: call ``target.predict(sample)`` or callable target.

    Reads the active runner seed context and forwards ``seed``/``sample_seed`` to
    target methods only when their signature accepts them.
    """
    context = current_seed_context() or {}
    return predict_with_target(
        target,
        sample,
        seed=context.get("seed"),
        sample_seed=context.get("sample_seed"),
    )


def builtin_target_test_ref() -> ArtifactRef:
    """Return the locked component ref for the built-in ``target_predict`` test."""
    return ArtifactRef(
        artifact_id=_TARGET_PREDICT_ID,
        version=_TARGET_PREDICT_VERSION,
        digest=sha256_callable(target_predict),
    )


def register_builtin_target_test(
    registry: ComponentRegistry | None = None,
) -> ArtifactRef:
    """Register the built-in ``target_predict`` test component in ``registry``."""
    active = registry if registry is not None else default_registry
    ref = builtin_target_test_ref()
    active.register(
        "test",
        ref,
        target_predict,
        metadata=dict(_TARGET_PREDICT_METADATA),
    )
    return ref


_BUILTIN_TARGET_TEST_REF = builtin_target_test_ref()
setattr(target_predict, "__evalkit_ref__", _BUILTIN_TARGET_TEST_REF)
setattr(target_predict, "__evalkit_kind__", "test")
setattr(target_predict, "__evalkit_metadata__", dict(_TARGET_PREDICT_METADATA))


__all__ = [
    "Target",
    "builtin_target_test_ref",
    "call_target_builder",
    "predict_with_target",
    "register_builtin_target_test",
    "resolve_target",
    "target_predict",
]
