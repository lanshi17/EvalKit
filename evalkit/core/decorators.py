"""Registration decorators that keep decorated callables directly usable."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any, Callable, TypeVar

from .contracts import Aggregation, ArtifactRef, Direction, MetricSpec, MissingPolicy
from .errors import SchemaError
from .hashing import sha256_callable
from .registry import ComponentKind, ComponentRegistry, default_registry

F = TypeVar("F", bound=Callable[..., Any])


def _normalize_metric_ref(item: ArtifactRef | Callable[..., Any]) -> ArtifactRef:
    if isinstance(item, ArtifactRef):
        return item
    if callable(item):
        ref = getattr(item, "__evalkit_ref__", None)
        if isinstance(ref, ArtifactRef):
            return ref
    raise SchemaError(
        "evaluator metrics must be decorated metric callables or ArtifactRef values"
    )


def _apply(
    kind: ComponentKind,
    func: F,
    artifact_id: str,
    version: str,
    registry: ComponentRegistry | None,
    metadata: dict[str, Any],
    config: Any = None,
) -> F:
    if not callable(func):
        raise SchemaError(f"@{kind} can only decorate callables")
    if config is not None:
        metadata = {**metadata, "config": config}
    ref = ArtifactRef(
        artifact_id=artifact_id,
        version=version,
        digest=sha256_callable(func, config=config),
    )
    active_registry = registry if registry is not None else default_registry
    record = active_registry.register(kind, ref, func, metadata=metadata)
    setattr(func, "__evalkit_ref__", record.ref)
    setattr(func, "__evalkit_kind__", record.kind)
    setattr(func, "__evalkit_metadata__", dict(record.metadata))
    return func


def dataset(
    artifact_id: str,
    version: str = "1.0.0",
    *,
    config: Any = None,
    registry: ComponentRegistry | None = None,
) -> Callable[[F], F]:
    def decorator(func: F) -> F:
        return _apply("dataset", func, artifact_id, version, registry, {}, config=config)

    return decorator


def test(
    artifact_id: str,
    version: str = "1.0.0",
    *,
    config: Any = None,
    registry: ComponentRegistry | None = None,
) -> Callable[[F], F]:
    def decorator(func: F) -> F:
        return _apply("test", func, artifact_id, version, registry, {}, config=config)

    return decorator


def metric(
    artifact_id: str,
    version: str = "1.0.0",
    *,
    direction: Direction = "maximize",
    value_range: tuple[float, float] = (0.0, 1.0),
    missing_policy: MissingPolicy = "skip",
    aggregation: Aggregation = "mean",
    config: Any = None,
    registry: ComponentRegistry | None = None,
) -> Callable[[F], F]:
    spec = MetricSpec(
        metric_id=artifact_id,
        version=version,
        direction=direction,
        value_range=value_range,
        missing_policy=missing_policy,
        aggregation=aggregation,
    )

    def decorator(func: F) -> F:
        return _apply(
            "metric",
            func,
            artifact_id,
            version,
            registry,
            {"spec": spec},
            config=config,
        )

    return decorator


def evaluator(
    artifact_id: str,
    version: str = "1.0.0",
    *,
    metrics: Sequence[Callable[..., Any] | ArtifactRef] = (),
    config: Any = None,
    registry: ComponentRegistry | None = None,
) -> Callable[[F], F]:
    metric_refs = tuple(_normalize_metric_ref(item) for item in metrics)

    def decorator(func: F) -> F:
        return _apply(
            "evaluator",
            func,
            artifact_id,
            version,
            registry,
            {"metrics": metric_refs},
            config=config,
        )

    return decorator


def aggregator(
    artifact_id: str,
    version: str = "1.0.0",
    *,
    config: Any = None,
    registry: ComponentRegistry | None = None,
    **options: Any,
) -> Callable[[F], F]:
    effective_config = config if config is not None else (dict(options) or None)

    def decorator(func: F) -> F:
        return _apply(
            "aggregator",
            func,
            artifact_id,
            version,
            registry,
            {"options": dict(options)},
            config=effective_config,
        )

    return decorator


def target(
    artifact_id: str,
    version: str = "1.0.0",
    *,
    config: Any = None,
    registry: ComponentRegistry | None = None,
) -> Callable[[F], F]:
    """Register a target adapter factory as a locked component.

    The decorated callable is invoked with the *runtime* config from CLI
    ``--config`` / ``run_benchmark(target_config=...)`` (when its signature
    declares a parameter named ``config`` or ``**kwargs``) to construct the
    runtime target object passed to tests. The decorator ``config=`` is
    locked-component metadata only: it is folded into the ArtifactRef digest
    to distinguish locked configurations and is never merged into the runtime
    config. Factory source and ``config=`` are covered by the digest.
    """

    def decorator(func: F) -> F:
        return _apply("target", func, artifact_id, version, registry, {}, config=config)

    return decorator


# Let test modules import the `test` decorator without pytest collecting it.
setattr(test, "__test__", False)


__all__ = ["aggregator", "dataset", "evaluator", "metric", "target", "test"]
