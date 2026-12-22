"""Contract tests for locked external resources (TASK-018)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from evalkit.core import (
    ArtifactNotFoundError,
    ArtifactRef,
    ComponentRegistry,
    DigestMismatchError,
    ExperimentLedger,
    ResourceRef,
    SchemaError,
    dataset as eval_dataset,
    evaluator as eval_evaluator,
    load_benchmark,
    metric as eval_metric,
    resolve_resource,
    run_benchmark,
    sha256_file,
    test as eval_test,
)


def _ref(ref: ArtifactRef) -> dict[str, Any]:
    return ref.model_dump(mode="json")


def _register_components(registry: ComponentRegistry) -> dict[str, ArtifactRef]:
    @eval_dataset("res_ds", version="1.0.0", registry=registry)
    def load_data():
        return [{"sample_id": "s1", "input": {"q": "x"}, "reference": {"a": 1}}]

    @eval_test("res_test", version="1.0.0", registry=registry)
    def run_test(sample, target):
        return {"answer": sample.input["q"]}

    @eval_metric("res_metric", version="1.0.0", registry=registry)
    def res_metric(record):
        return {"score": 1.0}

    @eval_evaluator(
        "res_eval",
        version="1.0.0",
        metrics=[res_metric],
        registry=registry,
    )
    def res_eval(record):
        return [res_metric(record)]

    return {
        "dataset": load_data.__evalkit_ref__,
        "test": run_test.__evalkit_ref__,
        "metric": res_metric.__evalkit_ref__,
        "evaluator": res_eval.__evalkit_ref__,
    }


def test_resource_ref_schema_and_public_exports(tmp_path: Path) -> None:
    import evalkit
    import evalkit.core as core
    import evalkit.core.contracts as contracts

    assert evalkit.ResourceRef is contracts.ResourceRef
    assert core.ResourceRef is contracts.ResourceRef
    assert evalkit.resolve_resource is core.resolve_resource

    resource_path = tmp_path / "data" / "gold.json"
    resource_path.parent.mkdir()
    resource_path.write_text('{"version": 1}', encoding="utf-8")
    digest = sha256_file(resource_path)
    ref = ResourceRef(
        resource_id="gold.manifest",
        version="v2026-01",
        path="data/gold.json",
        digest=digest,
    )
    assert ref.schema_version == "1.0.0"

    with pytest.raises(Exception):
        ResourceRef(resource_id="gold", version="v1", path="/abs/file.json", digest=digest)
    with pytest.raises(Exception):
        ResourceRef(resource_id="gold", version="v1", path="../escape.json", digest=digest)
    with pytest.raises(Exception):
        ResourceRef(resource_id="gold", version="v1", path="./file.json", digest=digest)
    with pytest.raises(Exception):
        ResourceRef(resource_id="gold", version="v1", path="a//b.json", digest=digest)
    with pytest.raises(Exception):
        ResourceRef(resource_id="gold", version=" ", path="file.json", digest=digest)
    with pytest.raises(DigestMismatchError):
        ResourceRef(resource_id="gold", version="v1", path="file.json", digest="sha256:short")


def test_resolve_resource_checks_existence_digest_and_containment(tmp_path: Path) -> None:
    base = tmp_path / "workspace"
    (base / "data").mkdir(parents=True)
    resource_path = base / "data" / "gold.json"
    resource_path.write_text("gold", encoding="utf-8")
    digest = sha256_file(resource_path)
    ref = ResourceRef(
        resource_id="gold",
        version="1.0.0",
        path="data/gold.json",
        digest=digest,
    )
    assert resolve_resource(ref, base_dir=base) == resource_path.resolve()

    wrong = ResourceRef(
        resource_id="gold",
        version="1.0.0",
        path="data/gold.json",
        digest="sha256:" + "0" * 64,
    )
    with pytest.raises(DigestMismatchError):
        resolve_resource(wrong, base_dir=base)

    missing = ResourceRef(
        resource_id="missing",
        version="1.0.0",
        path="data/missing.json",
        digest=digest,
    )
    with pytest.raises(ArtifactNotFoundError):
        resolve_resource(missing, base_dir=base)

    outside = tmp_path / "outside.json"
    outside.write_text("outside", encoding="utf-8")
    link = base / "escape.json"
    link.symlink_to(outside)
    escape = ResourceRef(
        resource_id="escape",
        version="1.0.0",
        path="escape.json",
        digest=sha256_file(outside),
    )
    with pytest.raises(SchemaError, match="escapes the base directory"):
        resolve_resource(escape, base_dir=base)

    with pytest.raises(SchemaError, match="ResourceRef"):
        resolve_resource({"resource_id": "x"}, base_dir=base)  # type: ignore[arg-type]


def test_resources_in_benchmark_manifest_and_strict_verify(tmp_path: Path) -> None:
    registry = ComponentRegistry()
    refs = _register_components(registry)
    resource_path = tmp_path / "artifacts" / "gold.json"
    resource_path.parent.mkdir()
    resource_path.write_text('{"rows": 2}', encoding="utf-8")
    resource = ResourceRef(
        resource_id="gold",
        version="2026.1",
        path="artifacts/gold.json",
        digest=sha256_file(resource_path),
    )
    payload = {
        "schema_version": "1.0.0",
        "benchmark_id": "resource-bench",
        "dataset": _ref(refs["dataset"]),
        "test": _ref(refs["test"]),
        "evaluators": [_ref(refs["evaluator"])],
        "metrics": [_ref(refs["metric"])],
        "resources": [resource.model_dump(mode="json")],
    }
    ledger = ExperimentLedger(tmp_path / "runs")
    result = run_benchmark(
        payload,
        ledger=ledger,
        registry=registry,
        run_id="resource-run",
        resource_base_dir=tmp_path,
    )
    assert result.manifest.resources == [resource]
    loaded = ledger.load_manifest("resource-run", strict_lock=True)
    assert loaded.resources == [resource]
    ledger.verify_run(
        "resource-run",
        strict_lock=True,
        registry=registry,
        resource_base_dir=tmp_path,
    )

    resource_path.write_text('{"rows": 3}', encoding="utf-8")
    with pytest.raises(DigestMismatchError):
        ledger.verify_run(
            "resource-run",
            strict_lock=True,
            registry=registry,
            resource_base_dir=tmp_path,
        )
    with pytest.raises(DigestMismatchError):
        ledger.verify_run(
            "resource-run",
            strict_lock=True,
            registry=registry,
            allow_unresolved=True,
            resource_base_dir=tmp_path,
        )

    resource_path.unlink()
    with pytest.raises(ArtifactNotFoundError):
        ledger.verify_run(
            "resource-run",
            strict_lock=True,
            registry=registry,
            resource_base_dir=tmp_path,
        )
    ledger.verify_run(
        "resource-run",
        strict_lock=True,
        registry=registry,
        allow_unresolved=True,
        resource_base_dir=tmp_path,
    )

    missing_payload = dict(payload)
    missing_payload["benchmark_id"] = "resource-missing"
    with pytest.raises(ArtifactNotFoundError):
        run_benchmark(
            missing_payload,
            ledger=ledger,
            registry=registry,
            run_id="resource-missing-run",
            resource_base_dir=tmp_path,
        )
    assert not ledger.exists("resource-missing-run")


def test_resource_duplicate_conflicts_fail_closed(tmp_path: Path) -> None:
    registry = ComponentRegistry()
    refs = _register_components(registry)
    resource_path = tmp_path / "gold.json"
    resource_path.write_text("gold", encoding="utf-8")
    first = {
        "resource_id": "gold",
        "version": "1.0.0",
        "path": "gold.json",
        "digest": sha256_file(resource_path),
    }
    second = {
        "resource_id": "gold",
        "version": "2.0.0",
        "path": "gold.json",
        "digest": sha256_file(resource_path),
    }
    with pytest.raises(SchemaError, match="unique resource_id"):
        load_benchmark(
            {
                "schema_version": "1.0.0",
                "benchmark_id": "dup-resources",
                "dataset": _ref(refs["dataset"]),
                "test": _ref(refs["test"]),
                "resources": [first, second],
            }
        )
    # eval_run-level validation via direct helper path
    from evalkit.core.resources import validate_resources

    with pytest.raises(SchemaError, match="Conflicting resource declarations"):
        validate_resources([first, second], base_dir=tmp_path)
    deduped = validate_resources([first, first], base_dir=tmp_path)
    assert len(deduped) == 1
