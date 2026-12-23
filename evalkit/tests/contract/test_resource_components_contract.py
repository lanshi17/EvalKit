"""Contract tests for component resource refs, resolver caching, and discovery."""

from __future__ import annotations

import types
from pathlib import Path

import pytest

from evalkit.core import (
    ComponentRegistry,
    ExperimentLedger,
    ResourceRef,
    ResourceResolver,
    SchemaError,
    collect_components,
    dataset as eval_dataset,
    eval_run,
    evaluator as eval_evaluator,
    metric as eval_metric,
    register_components,
    sha256_callable,
    sha256_file,
    test as eval_test,
)


def _write_resource(tmp_path: Path) -> ResourceRef:
    path = tmp_path / "ontology.json"
    path.write_text('{"terms": ["HP:0001"]}', encoding="utf-8")
    return ResourceRef(
        resource_id="hpo_ontology",
        version="v2026-09-01",
        path="ontology.json",
        digest=sha256_file(path),
    )


def test_metric_and_evaluator_resource_metadata_enter_digest_and_manifest(
    tmp_path: Path,
) -> None:
    registry = ComponentRegistry()
    resource = _write_resource(tmp_path)

    @eval_dataset("rescomp_ds", version="1.0.0", registry=registry)
    def load_data():
        return [{"sample_id": "s1", "input": {}}]

    @eval_test("rescomp_test", version="1.0.0", registry=registry)
    def run_test(sample, target):
        return {"answer": "a"}

    @eval_metric(
        "rescomp_metric",
        version="1.0.0",
        resources=[resource],
        registry=registry,
    )
    def rescomp_metric(record):
        return {"score": 1.0}

    @eval_metric("rescomp_plain", version="1.0.0", registry=registry)
    def rescomp_plain(record):
        return {"score": 1.0}

    assert rescomp_metric.__evalkit_ref__.digest != rescomp_plain.__evalkit_ref__.digest
    assert rescomp_metric.__evalkit_metadata__["resources"] == (resource,)
    assert rescomp_metric.__evalkit_ref__.digest == sha256_callable(
        rescomp_metric,
        resources=[resource],
    )

    @eval_evaluator(
        "rescomp_eval",
        version="1.0.0",
        metrics=[rescomp_metric],
        resources=[resource],
        registry=registry,
    )
    def rescomp_eval(record):
        return [rescomp_metric(record)]

    ledger = ExperimentLedger(tmp_path / "runs")
    result = eval_run(
        dataset=load_data,
        test=run_test,
        evaluator=rescomp_eval,
        target={"marker": "x"},
        ledger=ledger,
        registry=registry,
        resource_base_dir=tmp_path,
        run_id="rescomp-run",
    )
    assert result.manifest.resources == [resource]
    assert result.report.metrics[0].aggregator_ref is None
    ledger.verify_run(
        "rescomp-run",
        strict_lock=True,
        registry=registry,
        resource_base_dir=tmp_path,
    )
    registry.resolve_ref(
        rescomp_metric.__evalkit_ref__,
        kind="metric",
        strict_lock=True,
    )

    conflict = _write_resource(tmp_path)
    conflict = ResourceRef(
        resource_id=conflict.resource_id,
        version="v2026-10-01",
        path="ontology.json",
        digest=conflict.digest,
    )
    @eval_metric(
        "rescomp_conflict_metric",
        version="1.0.0",
        resources=[conflict],
        registry=registry,
    )
    def rescomp_conflict_metric(record):
        return {"score": 1.0}

    @eval_evaluator(
        "rescomp_conflict_eval",
        version="1.0.0",
        metrics=[rescomp_conflict_metric],
        resources=[resource],
        registry=registry,
    )
    def conflict_eval(record):
        return [rescomp_conflict_metric(record)]

    with pytest.raises(SchemaError, match="Conflicting resource declarations"):
        eval_run(
            dataset=load_data,
            test=run_test,
            evaluator=conflict_eval,
            target={"marker": "x"},
            ledger=ledger,
            registry=registry,
            resource_base_dir=tmp_path,
            run_id="rescomp-conflict-run",
        )


def test_resource_resolver_cache_and_closure(tmp_path: Path) -> None:
    resource = _write_resource(tmp_path)
    resolver = ResourceResolver(base_dir=tmp_path)
    calls = 0

    def loader(path: Path) -> str:
        nonlocal calls
        calls += 1
        return path.read_text(encoding="utf-8")

    first = resolver.load(resource, loader)
    second = resolver.load(resource, loader)
    assert first == second == '{"terms": ["HP:0001"]}'
    assert calls == 1
    assert resolver.resolve(resource) == (tmp_path / "ontology.json").resolve()
    assert resolver.read_bytes(resource) == b'{"terms": ["HP:0001"]}'
    assert resolver.closure([resource]) == {
        "hpo_ontology": (tmp_path / "ontology.json").resolve()
    }
    resolver.clear()
    resolver.load(resource, loader)
    assert calls == 2


def test_collect_components_and_register_components_bulk_api() -> None:
    registry = ComponentRegistry()

    @eval_dataset("disc_ds", version="1.0.0", registry=registry)
    def load_data():
        return []

    @eval_test("disc_test", version="1.0.0", registry=registry)
    def run_test(sample, target):
        return {}

    @eval_metric("disc_metric", version="1.0.0", registry=registry)
    def disc_metric(record):
        return {"score": 1.0}

    module = types.ModuleType("disc_fixture")
    module.load_data = load_data
    module.run_test = run_test
    module.disc_metric = disc_metric
    module.unrelated = lambda: None

    collected = collect_components(module)
    assert {(record.kind, record.ref.artifact_id) for record in collected} == {
        ("dataset", "disc_ds"),
        ("test", "disc_test"),
        ("metric", "disc_metric"),
    }
    target_registry = ComponentRegistry()
    registered = register_components(target_registry, module)
    assert len(registered) == 4
    assert {record.kind for record in registered} == {
        "dataset",
        "test",
        "metric",
    }
    assert any(
        record.kind == "test" and record.ref.artifact_id == "target_predict"
        for record in registered
    )
    for record in registered:
        assert target_registry.resolve_ref(
            record.ref,
            kind=record.kind,
            strict_lock=True,
        ).ref == record.ref

    from_list = register_components(target_registry, [load_data])
    assert len(from_list) == 2
    without_builtin = register_components(
        target_registry,
        [load_data],
        include_builtin=False,
    )
    assert len(without_builtin) == 1
    with pytest.raises(SchemaError):
        collect_components(123)

    conflicting_module = types.ModuleType("disc_conflict")
    conflicting_module.a = load_data
    conflicting_module.b = load_data
    assert len(collect_components(conflicting_module)) == 1
