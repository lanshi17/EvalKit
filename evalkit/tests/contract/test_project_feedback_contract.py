"""Contract tests for project paths, checks, resource sets, and aliases."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
import yaml

import evalkit
from evalkit import paths as evalkit_paths
from evalkit.core import (
    ArtifactRef,
    ComponentRegistry,
    DigestMismatchError,
    ResourceFile,
    ResourceRef,
    SchemaError,
    build_resource_set,
    call_target_builder,
    dataset,
    evaluator,
    load_benchmark,
    load_project,
    metric,
    project_context,
    project_paths,
    project_root,
    resolve_resource,
    resource_set_digest,
    run_benchmark,
    sha256_file,
    target,
    test as eval_test,
)
from evalkit.core.factories import call_factory
from evalkit.core.project_checks import (
    check_project_config_paths,
    check_project_gitignore,
    check_project_layout,
    detect_legacy_directories,
    is_gitignored,
    migration_suggestions,
)
from evalkit.core.registry import RegistryConflictError

DIGEST = "sha256:" + "a" * 64


def _write(path: Path, payload: Any) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.suffix == ".json":
        import json

        path.write_text(json.dumps(payload), encoding="utf-8")
    else:
        path.write_text(yaml.safe_dump(payload, sort_keys=False), encoding="utf-8")
    return path


def _project(tmp_path: Path) -> Path:
    _write(
        tmp_path / "evalkit.yaml",
        {
            "schema_version": "1.0.0",
            "name": "paths-project",
            "benchmark_id": "paths",
            "data": "configs/data.yaml",
            "target": "configs/target.yaml",
            "runtime": "configs/runtime.yaml",
            "scoring": "configs/scoring.yaml",
        },
    )
    _write(
        tmp_path / "configs" / "data.yaml",
        {"dataset": "ds", "config": {"samples_file": "datasets/processed/samples.jsonl"}},
    )
    _write(tmp_path / "configs" / "target.yaml", {"target": "tgt"})
    _write(tmp_path / "configs" / "runtime.yaml", {"output_dir": "outputs/runs"})
    _write(tmp_path / "configs" / "scoring.yaml", {"evaluator": "ev"})
    return tmp_path / "evalkit.yaml"


def test_evalkit_paths_module_and_context_manager(tmp_path: Path) -> None:
    manifest = _project(tmp_path)
    paths = project_paths(tmp_path)
    assert paths.root == tmp_path.resolve()
    assert paths.datasets_root == tmp_path.resolve() / "datasets"
    assert paths.raw_root.name == "raw"
    assert paths.processed_root.name == "processed"
    assert paths.golden_root.name == "golden"
    assert paths.manifests_root.name == "manifests"
    assert paths.reports_root == tmp_path.resolve() / "reports"
    assert paths.outputs_root == tmp_path.resolve() / "outputs"
    assert paths["root"] == tmp_path.resolve()
    assert paths.resolve("datasets/raw/a.jsonl") == (
        tmp_path.resolve() / "datasets/raw/a.jsonl"
    )
    assert paths.relative(paths.datasets_root / "x") == "datasets/x"
    with pytest.raises(SchemaError, match="escapes the project root"):
        paths.relative(tmp_path.parent)

    assert evalkit.paths is evalkit_paths
    assert evalkit.paths.project_root(tmp_path) == tmp_path.resolve()
    with project_context(tmp_path) as active:
        assert active.root == tmp_path.resolve()
        assert project_root() == tmp_path.resolve()
    assert load_project(manifest).root == tmp_path.resolve()


def test_load_project_interpolates_project_root_variables(tmp_path: Path) -> None:
    manifest = _write(
        tmp_path / "evalkit.yaml",
        {
            "schema_version": "1.0.0",
            "name": "interp",
            "data": "configs/data.yaml",
            "scoring": "configs/scoring.yaml",
        },
    )
    _write(
        tmp_path / "configs" / "data.yaml",
        {
            "dataset": "ds",
            "config": {
                "samples_file": "${DATASETS_ROOT}/processed/samples.jsonl",
                "gold": "${GOLDEN_ROOT}/gold.jsonl",
                "report": "${REPORTS_ROOT}/summary.json",
                "output": "${OUTPUTS_ROOT}/run.log",
                "unknown": "${KEEP_ME}",
            },
        },
    )
    _write(tmp_path / "configs" / "scoring.yaml", {"evaluator": "ev"})

    project = load_project(manifest)

    root = tmp_path.resolve()
    assert project.data.config == {
        "samples_file": str(root / "datasets/processed/samples.jsonl"),
        "gold": str(root / "datasets/golden/gold.jsonl"),
        "report": str(root / "reports/summary.json"),
        "output": str(root / "outputs/run.log"),
        "unknown": "${KEEP_ME}",
    }


def test_factory_context_injection_for_dataset_and_target(tmp_path: Path) -> None:
    _project(tmp_path)

    def dataset_factory(config=None, project_root=None, context=None):
        return {
            "config": config,
            "project_root": str(project_root),
            "datasets_root": str(context.datasets_root),
            "reports_root": str(context.reports_root),
        }

    value = call_factory(
        dataset_factory,
        {"x": 1},
        project_root=tmp_path,
    )
    assert value == {
        "config": {"x": 1},
        "project_root": str(tmp_path.resolve()),
        "datasets_root": str(tmp_path.resolve() / "datasets"),
        "reports_root": str(tmp_path.resolve() / "reports"),
    }

    def target_factory(config=None, context=None):
        return context.root

    assert call_target_builder(
        target_factory,
        {},
        project_root=tmp_path,
    ) == tmp_path.resolve()

    def plain_factory(config=None):
        return config

    assert call_factory(plain_factory, {"k": "v"}) == {"k": "v"}
    assert call_factory(lambda: "ok") == "ok"
    with pytest.raises(SchemaError, match="unsupported required"):
        call_factory(lambda missing: missing)


def test_eval_run_dataset_factory_receives_project_root(tmp_path: Path) -> None:
    samples_file = tmp_path / "datasets" / "processed" / "samples.jsonl"
    samples_file.parent.mkdir(parents=True)
    samples_file.write_text(
        '{"sample_id": "s1", "input": {"q": "a"}, "reference": {"answer": "a"}}\n',
        encoding="utf-8",
    )
    registry = ComponentRegistry()

    @dataset("ctx_ds", version="1.0.0", registry=registry)
    def load_data(config=None, project_root=None):
        data = samples_file.read_text(encoding="utf-8").splitlines()
        return [__import__("json").loads(line) for line in data if line]

    @target("ctx_target", version="1.0.0", registry=registry)
    def build_target(config=None, project_root=None):
        assert project_root == tmp_path.resolve()

        class Adapter:
            def predict(self, sample):
                return {"answer": sample.input["q"]}

        return Adapter()

    @eval_test("ctx_test", version="1.0.0", registry=registry)
    def run_one(sample, target):
        return target.predict(sample)

    @metric("ctx_metric", version="1.0.0", registry=registry)
    def ctx_metric(record):
        expected = (record.reference or {}).get("answer")
        return {"score": float(record.prediction.get("answer") == expected)}

    @evaluator("ctx_eval", version="1.0.0", metrics=[ctx_metric], registry=registry)
    def ctx_eval(record):
        return [ctx_metric(record)]

    payload = {
        "schema_version": "1.0.0",
        "benchmark_id": "ctx-bench",
        "dataset": load_data.__evalkit_ref__.model_dump(mode="json"),
        "test": run_one.__evalkit_ref__.model_dump(mode="json"),
        "target": build_target.__evalkit_ref__.model_dump(mode="json"),
        "evaluators": [ctx_eval.__evalkit_ref__.model_dump(mode="json")],
        "metrics": [ctx_metric.__evalkit_ref__.model_dump(mode="json")],
    }
    result = run_benchmark(
        payload,
        registry=registry,
        project_root=tmp_path,
        run_id="ctx-run",
        ledger=__import__("evalkit").ExperimentLedger(tmp_path / "runs"),
    )
    assert result.report is not None
    assert result.report.metrics[0].value == 1.0


def test_resource_set_build_resolve_and_tamper(tmp_path: Path) -> None:
    base = tmp_path / "project"
    root = base / "datasets" / "golden"
    (root / "nested").mkdir(parents=True)
    (root / "a.jsonl").write_text("a", encoding="utf-8")
    (root / "nested" / "b.json").write_text("b", encoding="utf-8")

    ref = build_resource_set("gold.set", "1.0.0", "datasets/golden", base_dir=base)
    assert ref.path == "datasets/golden"
    assert ref.files is not None
    assert [item.path for item in ref.files] == ["a.jsonl", "nested/b.json"]
    assert ref.digest == resource_set_digest(ref.files)
    assert resolve_resource(ref, base_dir=base) == root.resolve()

    payload = ref.model_dump(mode="json")
    assert ResourceRef.model_validate(payload) == ref
    bad_duplicate = dict(payload, files=[payload["files"][0], payload["files"][0]])
    with pytest.raises(Exception, match="duplicate"):
        ResourceRef.model_validate(bad_duplicate)

    (root / "a.jsonl").write_text("changed", encoding="utf-8")
    with pytest.raises(DigestMismatchError, match="Resource file digest mismatch"):
        resolve_resource(ref, base_dir=base)

    (root / "a.jsonl").write_text("a", encoding="utf-8")
    aggregate_wrong = ResourceRef(
        resource_id=ref.resource_id,
        version=ref.version,
        path=ref.path,
        digest="sha256:" + "0" * 64,
        files=ref.files,
    )
    with pytest.raises(DigestMismatchError, match="Resource set digest mismatch"):
        resolve_resource(aggregate_wrong, base_dir=base)

    (root / "a.jsonl").unlink()
    with pytest.raises(Exception, match="Resource set file not found"):
        resolve_resource(ref, base_dir=base)

    outside = tmp_path / "outside.json"
    outside.write_text("outside", encoding="utf-8")
    link = root / "linked-outside.json"
    link.symlink_to(outside)
    escape = ResourceRef(
        resource_id="escape.set",
        version="1.0.0",
        path="datasets/golden",
        digest=ref.digest,
        files=[
            ResourceFile(
                path="linked-outside.json",
                digest=sha256_file(outside),
            )
        ],
    )
    with pytest.raises(SchemaError, match="escapes the resource directory"):
        resolve_resource(escape, base_dir=base)
    with pytest.raises(Exception):
        ResourceRef(
            resource_id="bad.path",
            version="1.0.0",
            path="datasets/golden",
            digest=DIGEST,
            files=[ResourceFile(path="../outside", digest=DIGEST)],
        )


def test_component_aliases_resolve_with_deprecation_warning() -> None:
    registry = ComponentRegistry()

    @dataset(
        "renamed_ds",
        version="1.5.0",
        aliases=["legacy_ds", ("older_ds", "1.0.0")],
        registry=registry,
    )
    def load_data():
        return [{"sample_id": "s1", "input": {"q": "a"}}]

    new_ref = load_data.__evalkit_ref__
    with pytest.warns(DeprecationWarning, match="deprecated alias"):
        record = registry.resolve_ref(
            ArtifactRef(
                artifact_id="legacy_ds",
                version="1.5.0",
                digest=new_ref.digest,
            ),
            kind="dataset",
            strict_lock=True,
        )
    assert record.ref.artifact_id == "renamed_ds"
    with pytest.warns(DeprecationWarning, match="deprecated alias"):
        older = registry.resolve_ref(
            ArtifactRef(
                artifact_id="older_ds",
                version="1.0.0",
                digest=new_ref.digest,
            ),
            kind="dataset",
            strict_lock=True,
        )
    assert older.ref == record.ref
    with pytest.raises(DigestMismatchError):
        registry.resolve_ref(
            ArtifactRef(
                artifact_id="legacy_ds",
                version="1.5.0",
                digest="sha256:" + "1" * 64,
            ),
            kind="dataset",
            strict_lock=True,
        )
    with pytest.raises(SchemaError):
        registry.register_alias("legacy_ds", "bad", record)

    @eval_test("other_test", version="1.0.0", registry=registry)
    def other():
        return {}

    other_record = registry.resolve_ref(other.__evalkit_ref__, kind="test")
    with pytest.raises(RegistryConflictError):
        registry.register_alias("legacy_ds", "1.5.0", other_record)


def test_benchmark_dataset_content_digest_is_verified_before_run(
    tmp_path: Path,
) -> None:
    registry = ComponentRegistry()

    @dataset("content_ds", version="1.0.0", registry=registry)
    def load_data():
        return [{"sample_id": "s1", "input": {"q": "v1"}}]

    @eval_test("content_test", version="1.0.0", registry=registry)
    def run_test(sample, target):
        return {"answer": sample.input["q"]}

    @metric("content_metric", version="1.0.0", registry=registry)
    def content_metric(record):
        return {"score": 1.0}

    @evaluator(
        "content_eval",
        version="1.0.0",
        metrics=[content_metric],
        registry=registry,
    )
    def content_eval(record):
        return [content_metric(record)]

    payload = {
        "schema_version": "1.0.0",
        "benchmark_id": "content-bench",
        "dataset": load_data.__evalkit_ref__.model_dump(mode="json"),
        "test": run_test.__evalkit_ref__.model_dump(mode="json"),
        "evaluators": [content_eval.__evalkit_ref__.model_dump(mode="json")],
        "metrics": [content_metric.__evalkit_ref__.model_dump(mode="json")],
        "dataset_content_digest": "sha256:" + "0" * 64,
    }
    spec = load_benchmark(payload)
    assert spec.dataset_content_digest == "sha256:" + "0" * 64
    with pytest.raises(DigestMismatchError, match="locked dataset_content_digest"):
        run_benchmark(
            spec,
            registry=registry,
            ledger=evalkit.ExperimentLedger(tmp_path / "runs"),
            run_id="content-fail",
        )


def test_project_layout_gitignore_and_config_diagnostics(tmp_path: Path) -> None:
    _project(tmp_path)
    (tmp_path / "data" / "processed").mkdir(parents=True)
    (tmp_path / "datasets" / "processed").mkdir(parents=True, exist_ok=True)
    (tmp_path / "data" / "processed" / "legacy.jsonl").write_text("{}", encoding="utf-8")
    (tmp_path / ".gitignore").write_text("outputs/*\n", encoding="utf-8")

    layout = check_project_layout(tmp_path)
    codes = [item["code"] for item in layout]
    assert "layout_missing_directory" in codes
    assert "legacy_data_directory" in codes
    assert "duplicate_data_directory" in codes
    legacy = detect_legacy_directories(tmp_path)
    assert any(
        item["path"] == "data" and item["suggested_destination"] == "datasets/raw"
        for item in legacy
    )
    assert {"source": "data", "destination": "datasets/raw", "kind": "move_directory_contents"} in migration_suggestions(tmp_path)

    gitignore = check_project_gitignore(tmp_path)
    assert any(item["code"] == "gitignore_uncovered" for item in gitignore)
    assert is_gitignored("outputs/a.json", ["outputs/*"])
    assert not is_gitignored("datasets/processed/samples.jsonl", [
        "/datasets/*",
        "!/datasets/processed/",
        "/datasets/processed/*",
        "!/datasets/processed/samples.jsonl",
    ])

    diagnostics, resolved = check_project_config_paths(
        tmp_path,
        {
            "data": {
                "samples_file": "datasets/processed/missing.jsonl",
                "source": "/outside/file.json",
                "gold_file": "${UNKNOWN}/x",
            }
        },
    )
    codes = {item["code"] for item in diagnostics}
    assert "config_path_missing" in codes
    assert "config_placeholder_unresolved" in codes
    assert "external_path" in codes
    assert any(item["key"] == "samples_file" and not item["exists"] for item in resolved)
