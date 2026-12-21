"""PR-1 architecture gates and core contract tests."""

from __future__ import annotations

import ast
import hashlib
import re
from datetime import UTC, datetime
from pathlib import Path

import pytest
from pydantic import ValidationError

from evalkit.core import (
    ArtifactNotFoundError,
    ArtifactRef,
    ComponentRegistry,
    DigestMismatchError,
    EvalKitError,
    EvaluationRecord,
    ExecutionRecord,
    MetricResult,
    MetricSpec,
    RegistryConflictError,
    RunManifest,
    Sample,
    SchemaError,
    VersionLockError,
    aggregator,
    canonical_json,
    dataset,
    evaluator,
    metric,
    sha256_bytes,
    sha256_callable,
    sha256_file,
    sha256_obj,
    test as eval_test,
    verify_digest,
)

CORE_DIR = Path(__file__).resolve().parents[2] / "core"
FORBIDDEN_TOKENS = ("rag_qa", "ie", "plugins", "runtime_slurm", "slurm", "sbatch", "squeue")
FORBIDDEN_TOKEN_RE = re.compile(
    r"(?:rag_qa|plugins|runtime_slurm|slurm|sbatch|squeue)"
    r"|(?<![A-Za-z0-9])ie(?![A-Za-z0-9])"
)


def _find_business_dependencies(source: str, filename: str = "<string>") -> list[str]:
    tree = ast.parse(source, filename=filename)
    findings: list[str] = []
    for node in ast.walk(tree):
        values: list[str] = []
        if isinstance(node, ast.Import):
            values.extend(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            if node.module:
                values.append(node.module)
            values.extend(alias.name for alias in node.names)
        elif isinstance(node, ast.Name):
            values.append(node.id)
        elif isinstance(node, ast.Attribute):
            values.append(node.attr)
        elif isinstance(node, ast.Constant) and isinstance(node.value, str):
            if node.value != "slurm":
                values.append(node.value)
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            values.append(node.name)
        for value in values:
            if FORBIDDEN_TOKEN_RE.search(value):
                findings.append(f"{filename}:{getattr(node, 'lineno', '?')}: {value!r}")
    return findings


def _sample_fn_alpha() -> int:
    return 1


def _sample_fn_beta() -> int:
    return 2


# --- Core purity gate -------------------------------------------------------


def test_core_has_zero_domain_dependencies() -> None:
    core_files = sorted(CORE_DIR.rglob("*.py"))
    assert core_files, f"No core source files found under {CORE_DIR}"
    findings: list[str] = []
    for path in core_files:
        findings.extend(
            _find_business_dependencies(path.read_text(encoding="utf-8"), str(path.relative_to(CORE_DIR)))
        )
    assert findings == []


def test_domain_dependency_scanner_negative_control() -> None:
    bad_source = """
from plugins.rag_qa import helper
import sbatch

def slurm_helper(payload):
    ie = "squeue"
    return runtime_slurm, plugin_marker
"""
    findings = _find_business_dependencies(bad_source, "bad_fixture.py")
    assert any("rag_qa" in finding for finding in findings)
    assert any("sbatch" in finding for finding in findings)
    assert any("squeue" in finding for finding in findings)
    assert any("runtime_slurm" in finding for finding in findings)
    assert any("slurm_helper" in finding for finding in findings)
    assert _find_business_dependencies("def clean(value): return value", "clean.py") == []


# --- Error hierarchy --------------------------------------------------------


def test_error_hierarchy() -> None:
    for error in (
        SchemaError,
        DigestMismatchError,
        RegistryConflictError,
        ArtifactNotFoundError,
        VersionLockError,
    ):
        assert issubclass(error, EvalKitError)


# --- Contracts --------------------------------------------------------------


def test_artifact_ref_validation_and_frozen() -> None:
    ref = ArtifactRef(
        artifact_id="rag_ds.v1",
        version="1.2.3",
        digest="sha256:" + "a" * 64,
    )
    assert ref.schema_version == "1.0.0"
    with pytest.raises(ValidationError):
        ArtifactRef(
            artifact_id="rag_ds.v1",
            version="1.2.3",
            digest="sha256:" + "a" * 64,
            unexpected="x",
        )
    with pytest.raises(ValidationError):
        setattr(ref, "digest", "sha256:" + "b" * 64)
    with pytest.raises(DigestMismatchError):
        ArtifactRef(artifact_id="rag_ds.v1", version="1.2.3", digest="sha256:short")


def test_frozen_contracts_and_extra_forbid() -> None:
    spec = MetricSpec(metric_id="faithfulness", version="1.0.0", direction="maximize")
    assert spec.value_range == (0.0, 1.0)
    assert spec.missing_policy == "skip"
    assert spec.aggregation == "mean"
    with pytest.raises(ValidationError):
        setattr(spec, "direction", "minimize")
    with pytest.raises(ValidationError):
        MetricSpec(metric_id="faithfulness", version="1.0.0", direction="maximize", extra=1)

    dataset_ref = ArtifactRef(artifact_id="ds", version="1.0.0", digest="sha256:" + "1" * 64)
    test_ref = ArtifactRef(artifact_id="t", version="1.0.0", digest="sha256:" + "2" * 64)
    manifest = RunManifest(
        run_id="run-1",
        created_at=datetime(2026, 1, 1, tzinfo=UTC),
        seed=42,
        benchmark_id="bench",
        dataset=dataset_ref,
        test=test_ref,
        evaluators=[],
        metrics=[],
        target_fingerprint="sha256:" + "3" * 64,
        runtime_name="local",
        runtime_config_digest="sha256:" + "4" * 64,
        env_digest="sha256:" + "5" * 64,
    )
    with pytest.raises(ValidationError):
        setattr(manifest, "seed", 7)
    with pytest.raises(ValidationError):
        RunManifest(**{**manifest.model_dump(), "extra": True})

    sample = Sample(sample_id="s1", input={"question": "q"}, reference={"answer": "a"})
    execution = ExecutionRecord(
        run_id="run-1",
        sample_id=sample.sample_id,
        test_ref=test_ref,
        status="ok",
        prediction={"answer": "a"},
    )
    evaluation = EvaluationRecord(
        sample_id=sample.sample_id,
        dataset_ref=dataset_ref,
        execution_ref=test_ref,
        input=sample.input,
        reference=sample.reference,
        prediction=execution.prediction,
        status="ok",
    )
    result = MetricResult(metric_ref=dataset_ref, sample_id="s1", status="ok", score=1.0)
    assert evaluation.sample_id == "s1"
    assert result.score == 1.0
    with pytest.raises(ValidationError):
        Sample(sample_id="s1", input={}, extra=1)


# --- Hashing ----------------------------------------------------------------


def test_canonical_json_is_deterministic_and_fail_closed() -> None:
    assert canonical_json({"b": 1, "a": [True, None, "中文"]}) == '{"a":[true,null,"中文"],"b":1}'
    assert canonical_json({"z": 1}) == canonical_json({"z": 1})
    with pytest.raises(SchemaError):
        canonical_json({"bad": float("nan")})
    with pytest.raises(SchemaError):
        canonical_json({"bad": object()})
    with pytest.raises(SchemaError):
        canonical_json({1: "non-string-key"})


def test_sha256_prefix_and_canonical_obj_stability() -> None:
    assert sha256_bytes(b"abc") == "sha256:" + hashlib.sha256(b"abc").hexdigest()
    assert sha256_obj({"a": 1, "b": {"x": 2}}) == sha256_obj({"b": {"x": 2}, "a": 1})
    assert sha256_obj({"x": 1}).startswith("sha256:")
    with pytest.raises(SchemaError):
        sha256_bytes("not-bytes")  # type: ignore[arg-type]


def test_sha256_file_streams_chunks(tmp_path: Path) -> None:
    payload = b"streamed bytes " * 1000
    target = tmp_path / "payload.bin"
    target.write_bytes(payload)
    assert sha256_file(target, chunk_size=7) == sha256_bytes(payload)
    with pytest.raises(SchemaError):
        sha256_file(target, chunk_size=0)


def test_sha256_callable_tracks_source() -> None:
    assert sha256_callable(_sample_fn_alpha) == sha256_callable(_sample_fn_alpha)
    assert sha256_callable(_sample_fn_alpha) != sha256_callable(_sample_fn_beta)
    assert sha256_callable(_sample_fn_alpha).startswith("sha256:")
    with pytest.raises(SchemaError):
        sha256_callable(object())


def test_verify_digest_pass_and_tamper_rejection() -> None:
    expected = sha256_bytes(b"payload")
    assert verify_digest(b"payload", expected) is True
    assert verify_digest("payload", expected) is True
    assert verify_digest(expected, expected) is True
    tampered = "sha256:" + "0" * 64
    with pytest.raises(DigestMismatchError) as exc_info:
        verify_digest(b"payload", tampered)
    assert exc_info.value.expected == tampered
    assert exc_info.value.actual == expected
    with pytest.raises(DigestMismatchError):
        verify_digest(b"payload", "not-a-digest")


# --- Decorators and registry ------------------------------------------------


def _decorated_bundle(registry: ComponentRegistry):
    @dataset("ds_demo", version="1.0.0", registry=registry)
    def load_data():
        return [{"sample_id": "s1", "input": {"question": "q"}}]

    @eval_test("test_demo", version="1.0.0", registry=registry)
    def run_test(sample, target):
        return {"answer": sample["input"]["question"], "target": target}

    @metric("faithfulness", version="1.0.0", direction="maximize", registry=registry)
    def faithful(record):
        return {"score": 1.0, "record": record}

    @evaluator("eval_demo", version="1.0.0", metrics=[faithful], registry=registry)
    def evaluate(record):
        return [faithful(record)]

    @aggregator("agg_demo", version="1.0.0", method="mean", registry=registry)
    def aggregate(results):
        return sum(results) / len(results)

    return load_data, run_test, faithful, evaluate, aggregate


def test_decorators_register_and_preserve_callable() -> None:
    registry = ComponentRegistry()
    load_data, run_test, faithful, evaluate, aggregate = _decorated_bundle(registry)

    assert load_data() == [{"sample_id": "s1", "input": {"question": "q"}}]
    assert run_test({"input": {"question": "q"}}, "target") == {"answer": "q", "target": "target"}
    assert faithful("rec") == {"score": 1.0, "record": "rec"}
    assert evaluate("rec") == [{"score": 1.0, "record": "rec"}]
    assert aggregate([1.0, 3.0]) == 2.0

    for func, expected_kind in (
        (load_data, "dataset"),
        (run_test, "test"),
        (faithful, "metric"),
        (evaluate, "evaluator"),
        (aggregate, "aggregator"),
    ):
        ref = func.__evalkit_ref__
        assert isinstance(ref, ArtifactRef)
        expected_config = {"method": "mean"} if func is aggregate else None
        assert ref.digest == sha256_callable(func, config=expected_config)
        assert func.__evalkit_kind__ == expected_kind
        record = registry.resolve_ref(ref)
        assert record.target is func
        assert record.kind == expected_kind

    metric_spec = registry.resolve_ref(faithful.__evalkit_ref__).metadata["spec"]
    assert isinstance(metric_spec, MetricSpec)
    assert metric_spec.direction == "maximize"
    evaluator_metrics = registry.resolve_ref(evaluate.__evalkit_ref__).metadata["metrics"]
    assert evaluator_metrics == (faithful.__evalkit_ref__,)
    agg_options = registry.resolve_ref(aggregate.__evalkit_ref__).metadata["options"]
    assert agg_options == {"method": "mean"}


def test_registry_conflict_requires_same_key_and_different_digest() -> None:
    registry = ComponentRegistry()

    @dataset("dup_ds", version="1.0.0", registry=registry)
    def first():
        return 1

    first_record = registry.resolve_ref("dup_ds", "1.0.0")
    assert registry.register("dataset", first.__evalkit_ref__, first, metadata=None) is first_record

    with pytest.raises(RegistryConflictError):

        @dataset("dup_ds", version="1.0.0", registry=registry)
        def second():
            return 2


def test_resolve_ref_tampered_digest_fails_closed() -> None:
    registry = ComponentRegistry()
    load_data, *_ = _decorated_bundle(registry)
    real_ref = load_data.__evalkit_ref__
    tampered_ref = real_ref.model_copy(update={"digest": "sha256:" + "f" * 64})
    with pytest.raises(DigestMismatchError):
        registry.resolve_ref(tampered_ref)
    with pytest.raises(ArtifactNotFoundError):
        registry.resolve_ref("missing_ds", "1.0.0")


def test_strict_lock_forbids_implicit_latest_and_exploration_resolves_highest() -> None:
    registry = ComponentRegistry()

    @dataset("versioned_ds", version="1.0.0", registry=registry)
    def load_v1():
        return "v1"

    @dataset("versioned_ds", version="1.2.0", registry=registry)
    def load_v12():
        return "v1.2"

    latest = registry.resolve_ref("versioned_ds")
    assert latest.ref.version == "1.2.0"
    assert registry.resolve_ref("versioned_ds", "latest").ref.version == "1.2.0"
    assert registry.resolve_ref("versioned_ds", "1.0.0", strict_lock=True).target is load_v1
    for kwargs in ({"strict_lock": True}, {"version": "latest", "strict_lock": True}):
        with pytest.raises(VersionLockError):
            registry.resolve_ref("versioned_ds", **kwargs)


class _FakeEntryPoint:
    def __init__(self, value, name: str = "fake") -> None:
        self._value = value
        self.name = name

    def load(self):
        return self._value


def test_entry_point_discovery_registers_components() -> None:
    registry = ComponentRegistry()

    @eval_test("ep_test", version="1.0.0", registry=registry)
    def ep_component():
        return "ep"

    def registrar(target_registry: ComponentRegistry):
        @dataset("ep_ds", version="1.0.0", registry=target_registry)
        def ep_data():
            return ["row"]

        return None

    discovered = registry.discover_entry_points(
        entry_points=[_FakeEntryPoint(ep_component, "ep_test"), _FakeEntryPoint(registrar, "ep_registrar")]
    )
    assert any(record.target is ep_component for record in discovered)
    assert registry.resolve_ref("ep_ds", "1.0.0").target() == ["row"]
    assert registry.resolve_ref(ep_component.__evalkit_ref__).target is ep_component
