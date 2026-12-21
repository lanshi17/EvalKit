"""PR-3 end-to-end acceptance tests for the rag_qa and ie plugins."""

from __future__ import annotations

import ast
import re
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from evalkit.core import (
    ComponentRegistry,
    DigestMismatchError,
    ExperimentLedger,
    LocalRunner,
    SchemaError,
    compare,
    dataset as eval_dataset,
    eval_run,
    re_eval,
)
from evalkit.plugins.ie import (
    EntityAliasMap,
    IEInput,
    IEOutput,
    compute_entity_f1,
    compute_schema_validity,
    compare_json,
    lock_alias_map,
    make_ie_evaluator,
)
from evalkit.plugins.rag_qa import (
    JudgeConfig,
    LLMJudge,
    RagQaInput,
    RagQaOutput,
    make_rag_evaluator,
    validate_judge_config,
)

CORE_DIR = Path(__file__).resolve().parents[2] / "core"
FORBIDDEN_TOKEN_RE = re.compile(
    r"(?:rag_qa|plugins|runtime_slurm|sbatch|squeue)"
    r"|(?<![A-Za-z0-9])(?:citation|entities|entity|ie)(?![A-Za-z0-9])"
)

RAG_ANSWER = "Paris"
RAG_CONTEXTS = [
    "ctx-1 Paris is the capital of France",
    "ctx-2 France is in Europe",
]
RAG_CITATIONS = ["ctx-1"]
RAG_REFERENCE = {
    "answer": RAG_ANSWER,
    "contexts": RAG_CONTEXTS,
    "citations": RAG_CITATIONS,
}
RAG_USAGE = {"prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15}


class RagTarget:
    __evalkit_fingerprint__ = "test-rag-target-v1"

    def __init__(self) -> None:
        self.calls = 0

    def run(self, request: RagQaInput) -> dict[str, Any]:
        self.calls += 1
        if request.mode == "generation_only":
            return {"answer": RAG_ANSWER, "usage": dict(RAG_USAGE)}
        return {
            "answer": RAG_ANSWER,
            "contexts": list(RAG_CONTEXTS),
            "citations": list(RAG_CITATIONS),
            "usage": dict(RAG_USAGE),
        }


class IEGoodTarget:
    __evalkit_fingerprint__ = "test-ie-good-target-v1"

    def run(self, request: IEInput) -> dict[str, Any]:
        return {
            "structured_data": {
                "city": "NYC",
                "person": {
                    "score": 1.000000001,
                    "age": 30,
                    "name": "J. Doe",
                },
            },
            "relations": [
                {
                    "tail": "NYC",
                    "relation": "lives_in",
                    "head": "J. Doe",
                }
            ],
            "entities": [
                {"type": "LOC", "text": "NYC"},
                {"type": "PER", "text": "J. Doe"},
            ],
        }


class IEBadTarget:
    __evalkit_fingerprint__ = "test-ie-bad-target-v1"

    def run(self, request: IEInput) -> dict[str, Any]:
        return {
            "entities": [{"text": "NYC", "type": "LOC"}],
            "relations": [],
            "structured_data": {
                "person": {
                    "name": "J. Doe",
                    "age": "thirty",
                    "score": 1.0,
                }
            },
        }


IE_REFERENCE = {
    "entities": [
        {"text": "New York City", "type": "LOC"},
        {"text": "Jane Doe", "type": "PER"},
    ],
    "relations": [
        {
            "head": "Jane Doe",
            "relation": "lives_in",
            "tail": "New York City",
        }
    ],
    "structured_data": {
        "person": {
            "name": "Jane Doe",
            "age": 30,
            "score": 1.0,
        },
        "city": "New York City",
    },
}
IE_ALIASES = {
    "NYC": "New York City",
    "J. Doe": "Jane Doe",
}


def _discovered_registry() -> ComponentRegistry:
    registry = ComponentRegistry()
    records = registry.discover_entry_points()
    assert records
    return registry


def _resolve_component(registry: ComponentRegistry, artifact_id: str, kind: str):
    return registry.resolve_ref(artifact_id, "1.0.0", kind=kind).target


def test_rag_qa_three_modes_eval_run_and_manifest(tmp_path: Path) -> None:
    registry = _discovered_registry()
    ledger = ExperimentLedger(tmp_path / "runs")
    rag_test = _resolve_component(registry, "rag_qa_test", "test")
    evaluator_ids = {
        "retrieval_only": "rag_qa_retrieval_eval",
        "generation_only": "rag_qa_generation_eval",
        "e2e": "rag_qa_e2e_eval",
    }
    quality_metric_ids = {
        "retrieval_only": {"context_recall_at_k", "citation_precision"},
        "generation_only": {"answer_correctness", "faithfulness"},
        "e2e": {
            "context_recall_at_k",
            "answer_correctness",
            "faithfulness",
            "citation_precision",
        },
    }
    expected_metric_ids = {
        mode: ids | {"latency_ms", "token_usage"}
        for mode, ids in quality_metric_ids.items()
    }

    with pytest.raises(ValueError):
        RagQaOutput(answer="Paris").validate_for_mode("e2e")
    with pytest.raises(ValueError):
        RagQaOutput(answer="Paris").validate_for_mode("retrieval_only")
    assert RagQaOutput(answer="Paris").validate_for_mode("generation_only").answer == "Paris"
    assert RagQaInput(question="Q?", mode="retrieval_only").mode == "retrieval_only"

    for mode in ("retrieval_only", "generation_only", "e2e"):
        mode_slug = mode.replace("_", "-")

        @eval_dataset(f"rag_ds_{mode_slug}", version="1.0.0", registry=registry)
        def load_data(current_mode=mode):
            return [
                {
                    "sample_id": f"sample-{current_mode}",
                    "input": {
                        "question": "What is the capital of France?",
                        "mode": current_mode,
                    },
                    "reference": (
                        {"answer": RAG_ANSWER}
                        if current_mode == "generation_only"
                        else {
                            "answer": RAG_ANSWER,
                            "contexts": list(RAG_CONTEXTS),
                            "citations": list(RAG_CITATIONS),
                        }
                    ),
                }
            ]

        evaluator = _resolve_component(
            registry,
            evaluator_ids[mode],
            "evaluator",
        )
        target = RagTarget()
        run_id = f"rag-{mode_slug}"
        result = eval_run(
            dataset=load_data,
            test=rag_test,
            evaluator=evaluator,
            target=target,
            ledger=ledger,
            registry=registry,
            run_id=run_id,
        )
        manifest_path = ledger.run_dir(run_id) / "manifest.json"
        assert manifest_path.is_file()
        assert ledger.load_manifest(run_id) == result.manifest
        assert result.manifest.test == rag_test.__evalkit_ref__
        assert result.manifest.dataset.artifact_id == f"rag_ds_{mode_slug}"
        assert result.executions[0].status == "ok"
        prediction = result.executions[0].prediction
        assert prediction["answer"] == RAG_ANSWER
        if mode == "generation_only":
            assert "contexts" not in prediction
            assert "citations" not in prediction
        else:
            assert prediction["contexts"] == RAG_CONTEXTS
            assert prediction["citations"] == RAG_CITATIONS
        metric_ids = {item.metric_ref.artifact_id for item in result.metric_results}
        assert metric_ids == expected_metric_ids[mode]
        assert all(item.status == "ok" for item in result.metric_results)
        scores = {
            item.metric_ref.artifact_id: item.score
            for item in result.metric_results
        }
        assert all(
            scores[metric_id] == pytest.approx(1.0)
            for metric_id in quality_metric_ids[mode]
        )
        assert scores["latency_ms"] == pytest.approx(
            result.executions[0].latency_ms
        )
        assert scores["token_usage"] == pytest.approx(15.0)
        assert "usage" not in prediction
        assert result.executions[0].usage == pytest.approx(RAG_USAGE)
        assert result.evaluations[0].usage == pytest.approx(RAG_USAGE)
        assert result.evaluations[0].latency_ms == pytest.approx(
            result.executions[0].latency_ms
        )
        assert target.calls == 1


def test_rag_qa_re_eval_upgrades_judge_without_test_inference(tmp_path: Path) -> None:
    registry = _discovered_registry()
    ledger = ExperimentLedger(tmp_path / "runs")
    rag_test = _resolve_component(registry, "rag_qa_test", "test")
    config_v1 = JudgeConfig(
        model_revision="judge-r1",
        prompt_digest="sha256:" + "a" * 64,
        temperature=0.0,
    )
    config_v2 = JudgeConfig(
        model_revision="judge-r2",
        prompt_digest="sha256:" + "b" * 64,
        temperature=0.1,
    )
    with pytest.raises(ValueError):
        validate_judge_config({"model_revision": "judge-r1", "temperature": 0.0})

    def scorer_v1(request, config):
        return {"score": 0.2, "details": {"prompt_digest": config.prompt_digest}}

    def scorer_v2(request, config):
        return {"score": 0.8, "details": {"prompt_digest": config.prompt_digest}}

    judge_v1 = LLMJudge(scorer_v1, config_v1)
    judge_v2 = LLMJudge(scorer_v2, config_v2)
    evaluator_v1 = make_rag_evaluator(
        "generation_only",
        judge=judge_v1,
        judge_config=config_v1,
        registry=registry,
    )
    evaluator_v2 = make_rag_evaluator(
        "generation_only",
        judge=judge_v2,
        judge_config=config_v2,
        version="2.0.0",
        registry=registry,
    )

    @eval_dataset("rag_judge_dataset", version="1.0.0", registry=registry)
    def load_data():
        return [
            {
                "sample_id": "judge-sample",
                "input": {"question": "What is the capital of France?", "mode": "generation_only"},
                "reference": {"answer": RAG_ANSWER},
            }
        ]

    target = RagTarget()
    source = eval_run(
        dataset=load_data,
        test=rag_test,
        evaluator=evaluator_v1,
        target=target,
        ledger=ledger,
        registry=registry,
        run_id="rag-judge-source",
        judge_config=judge_v1.config_payload,
    )
    assert target.calls == 1
    assert source.manifest.judge_config == config_v1.model_dump(mode="json")
    assert set(source.manifest.judge_config or {}) >= {
        "model_revision",
        "prompt_digest",
        "temperature",
    }
    source_quality = [
        item.score
        for item in source.metric_results
        if item.metric_ref.artifact_id.startswith(("answer_correctness", "faithfulness"))
    ]
    assert source_quality == [0.2, 0.2]
    source_dir = ledger.run_dir(source.run_id)
    source_snapshot = {
        path.name: path.read_bytes()
        for path in source_dir.iterdir()
        if path.is_file()
    }

    calls_before = target.calls
    upgraded = re_eval(
        source.run_id,
        [evaluator_v2],
        strict_lock=True,
        ledger=ledger,
        registry=registry,
    )
    assert target.calls == calls_before
    assert upgraded.run_id != source.run_id
    assert upgraded.reeval_of == source.run_id
    assert ledger.load_report(source.run_id, strict_lock=True).run_id == source.run_id
    assert ledger.load_report(upgraded.run_id, strict_lock=True).run_id == upgraded.run_id
    assert all(
        item.usage == source.executions[0].usage
        for item in upgraded.evaluations
    )
    upgraded_quality = [
        item.score
        for item in upgraded.metric_results
        if item.metric_ref.artifact_id.startswith(("answer_correctness", "faithfulness"))
    ]
    assert upgraded_quality == [0.8, 0.8]
    assert all(item.metric_ref.version == "2.0.0" for item in upgraded.metric_results)
    assert upgraded.manifest.evaluators == [evaluator_v2.__evalkit_ref__]
    assert upgraded.manifest.metrics == [item.metric_ref for item in upgraded.metric_results]
    assert set(upgraded.manifest.judge_config or {}) >= {
        "model_revision",
        "prompt_digest",
        "temperature",
    }
    assert [
        item.score
        for item in ledger.load_metric_results(source.run_id)
        if item.metric_ref.artifact_id.startswith(("answer_correctness", "faithfulness"))
    ] == [0.2, 0.2]
    unchanged = {
        path.name: path.read_bytes()
        for path in source_dir.iterdir()
        if path.is_file()
    }
    assert unchanged == source_snapshot


def test_ie_semantic_normalization_and_penalties(tmp_path: Path) -> None:
    alias_ref = lock_alias_map(IE_ALIASES)
    alias_map = EntityAliasMap.from_aliases(IE_ALIASES)
    assert alias_map.verify(alias_ref)

    expected = {
        "b": [1.0, {"z": 2, "a": "NYC"}],
        "a": 1,
        "person": {"name": "Jane Doe"},
    }
    actual = {
        "person": {"name": "J. Doe"},
        "a": 1,
        "b": [1.000000001, {"a": "New York City", "z": 2}],
    }
    equal = compare_json(
        expected,
        actual,
        abs_tol=1e-6,
        rel_tol=1e-6,
        aliases=IE_ALIASES,
        alias_ref=alias_ref,
    )
    assert equal.equal
    assert equal.field_f1 == pytest.approx(1.0)
    assert compare_json(
        expected,
        actual,
        abs_tol=1e-6,
        rel_tol=1e-6,
        aliases=alias_map,
    ).equal
    assert not compare_json({"score": 100.0}, {"score": 100.001}, rel_tol=1e-6).equal
    assert compare_json({"score": 100.0}, {"score": 100.00001}, rel_tol=1e-6).equal
    assert not compare_json({"score": 1.0}, {"score": 1.01}, abs_tol=1e-4).equal

    tampered_ref = alias_ref.model_copy(
        update={"digest": "sha256:" + "0" * 64}
    )
    with pytest.raises(DigestMismatchError):
        compare_json(
            {"city": "New York City"},
            {"city": "NYC"},
            aliases=IE_ALIASES,
            alias_ref=tampered_ref,
        )
    with pytest.raises(SchemaError):
        compare_json(
            {"city": "New York City"},
            {"city": "NYC"},
            aliases=alias_ref,
        )

    mismatch = compare_json(
        {"name": "A", "age": 30, "nested": {"x": 1}, "extra": None},
        {"name": "A", "age": "30", "nested": {}, "added": True},
    )
    assert not mismatch.equal
    kinds = {item.kind for item in mismatch.mismatches}
    assert {"missing", "extra", "type"} <= kinds
    assert mismatch.field_f1 < 1.0

    duplicates_gold = [{"text": "A", "type": "PER"}, {"text": "A", "type": "PER"}]
    duplicates_pred = [{"text": "A", "type": "PER"}]
    assert compute_entity_f1(duplicates_gold, duplicates_pred)["score"] == pytest.approx(
        2.0 / 3.0
    )
    assert compute_entity_f1(duplicates_gold, duplicates_gold)["score"] == pytest.approx(1.0)
    assert not compare_json(duplicates_gold, duplicates_pred).equal

    assert compute_schema_validity({"entities": [], "relations": []})["score"] == 0.0
    assert (
        compute_schema_validity(
            {"entities": [], "relations": [], "structured_data": {}, "extra": 1}
        )["score"]
        == 0.0
    )
    assert (
        compute_schema_validity(
            {"entities": "bad", "relations": [], "structured_data": {}}
        )["score"]
        == 0.0
    )
    assert (
        compute_schema_validity(
            {"entities": [], "relations": [], "structured_data": {}}
        )["score"]
        == 1.0
    )
    assert IEInput.model_validate({"text": "x", "task": "ner", "schema": {"type": "object"}})
    with pytest.raises(ValidationError):
        IEOutput.model_validate(
            {"entities": "not-a-list", "relations": [], "structured_data": {}}
        )

    registry = _discovered_registry()
    ledger = ExperimentLedger(tmp_path / "runs")
    ie_test = _resolve_component(registry, "ie_test", "test")
    good_evaluator = make_ie_evaluator(
        aliases=IE_ALIASES,
        alias_ref=alias_ref,
        abs_tol=1e-6,
        rel_tol=1e-6,
        registry=registry,
    )

    @eval_dataset("ie_good_dataset", version="1.0.0", registry=registry)
    def load_good_data():
        return [
            {
                "sample_id": "ie-good",
                "input": {"text": "Jane Doe lives in New York City.", "task": "nested_json"},
                "reference": IE_REFERENCE,
            }
        ]

    good = eval_run(
        dataset=load_good_data,
        test=ie_test,
        evaluator=good_evaluator,
        target=IEGoodTarget(),
        ledger=ledger,
        registry=registry,
        run_id="ie-good",
    )
    assert len(good.metric_results) == 6
    assert all(item.status == "ok" for item in good.metric_results)
    good_scores = {
        item.metric_ref.artifact_id: item.score for item in good.metric_results
    }
    assert any(name.startswith("entity_f1.") for name in good_scores)
    assert any(name.startswith("entity_f1_macro") for name in good_scores)
    assert all(score == pytest.approx(1.0) for score in good_scores.values())

    @eval_dataset("ie_bad_dataset", version="1.0.0", registry=registry)
    def load_bad_data():
        return [
            {
                "sample_id": "ie-bad",
                "input": {"text": "Jane Doe lives in New York City.", "task": "nested_json"},
                "reference": IE_REFERENCE,
            }
        ]

    bad = eval_run(
        dataset=load_bad_data,
        test=ie_test,
        evaluator=good_evaluator,
        target=IEBadTarget(),
        ledger=ledger,
        registry=registry,
        run_id="ie-bad",
    )
    bad_scores = {
        item.metric_ref.artifact_id: item.score for item in bad.metric_results
    }
    entity_scores = {
        name: score
        for name, score in bad_scores.items()
        if name.startswith("entity_f1.")
    }
    exact_scores = {
        name: score
        for name, score in bad_scores.items()
        if name.startswith("structured_exact_match")
    }
    field_scores = {
        name: score
        for name, score in bad_scores.items()
        if name.startswith("field_f1")
    }
    relation_scores = {
        name: score
        for name, score in bad_scores.items()
        if name.startswith("relation_f1")
    }
    assert list(entity_scores.values())[0] < 1.0
    assert list(exact_scores.values())[0] == 0.0
    assert list(field_scores.values())[0] < 1.0
    assert list(relation_scores.values())[0] == 0.0
    assert bad_scores["schema_validity"] == pytest.approx(1.0)


def test_rag_and_ie_share_ledger_runner_and_compare(tmp_path: Path) -> None:
    registry = _discovered_registry()
    ledger = ExperimentLedger(tmp_path / "shared-runs")
    runner = LocalRunner(concurrency=1)
    rag_test = _resolve_component(registry, "rag_qa_test", "test")
    ie_test = _resolve_component(registry, "ie_test", "test")
    rag_eval = _resolve_component(registry, "rag_qa_e2e_eval", "evaluator")
    ie_eval = _resolve_component(registry, "ie_eval", "evaluator")

    @eval_dataset("shared_rag_dataset", version="1.0.0", registry=registry)
    def load_rag_data():
        return [
            {
                "sample_id": "rag-1",
                "input": {"question": "What is the capital of France?", "mode": "e2e"},
                "reference": {
                    "answer": RAG_ANSWER,
                    "contexts": list(RAG_CONTEXTS),
                    "citations": list(RAG_CITATIONS),
                },
            }
        ]

    @eval_dataset("shared_ie_dataset", version="1.0.0", registry=registry)
    def load_ie_data():
        return [
            {
                "sample_id": "ie-1",
                "input": {"text": "Jane Doe lives in New York City.", "task": "nested_json"},
                "reference": IE_REFERENCE,
            }
        ]

    class ExactIETarget:
        __evalkit_fingerprint__ = "test-ie-exact-target-v1"

        def run(self, request: IEInput) -> dict[str, Any]:
            return {
                "entities": [
                    {"text": "New York City", "type": "LOC"},
                    {"text": "Jane Doe", "type": "PER"},
                ],
                "relations": [
                    {
                        "head": "Jane Doe",
                        "relation": "lives_in",
                        "tail": "New York City",
                    }
                ],
                "structured_data": IE_REFERENCE["structured_data"],
            }

    rag_result = eval_run(
        dataset=load_rag_data,
        test=rag_test,
        evaluator=rag_eval,
        target=RagTarget(),
        runner=runner,
        ledger=ledger,
        registry=registry,
        run_id="shared-rag",
    )
    ie_result = eval_run(
        dataset=load_ie_data,
        test=ie_test,
        evaluator=ie_eval,
        target=ExactIETarget(),
        runner=runner,
        ledger=ledger,
        registry=registry,
        run_id="shared-ie",
    )
    assert rag_result.manifest.runtime_name == "local"
    assert ie_result.manifest.runtime_name == "local"
    assert ledger.exists("shared-rag") and ledger.exists("shared-ie")

    comparison = compare(
        [rag_result.run_id, ie_result.run_id],
        ledger=ledger,
    )
    assert comparison.run_ids == ["shared-rag", "shared-ie"]
    expected_metric_ids = {
        "context_recall_at_k",
        "answer_correctness",
        "faithfulness",
        "citation_precision",
        "entity_f1",
        "entity_f1_macro",
        "relation_f1",
        "field_f1",
        "structured_exact_match",
        "schema_validity",
    }
    assert expected_metric_ids <= set(comparison.metrics)
    for metric_id in expected_metric_ids:
        stats = comparison[metric_id]
        assert stats["mean"] == pytest.approx(1.0)
        assert stats["std"] == pytest.approx(0.0)
        assert stats["ok_count"] == 1
        assert stats["skipped_count"] == 0
    shared = ledger.compare(["shared-rag", "shared-ie"])
    assert shared["entity_f1"]["mean"] == pytest.approx(1.0)
    assert shared["faithfulness"]["mean"] == pytest.approx(1.0)


def _find_forbidden_tokens(source: str, filename: str = "<string>") -> list[str]:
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
            values.append(node.value)
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            values.append(node.name)
        for value in values:
            if FORBIDDEN_TOKEN_RE.search(value):
                findings.append(f"{filename}:{getattr(node, 'lineno', '?')}: {value!r}")
    return findings


def test_core_remains_free_of_plugin_domain_dependencies() -> None:
    core_files = sorted(CORE_DIR.rglob("*.py"))
    assert core_files
    findings: list[str] = []
    for path in core_files:
        findings.extend(
            _find_forbidden_tokens(
                path.read_text(encoding="utf-8"),
                str(path.relative_to(CORE_DIR)),
            )
        )
    assert findings == []
    bad = """
from evalkit.plugins.rag_qa import helper
class entity_record:
    citation = "nyc"
    ie = "x"
"""
    bad_findings = _find_forbidden_tokens(bad, "bad_fixture.py")
    assert any("plugins" in item for item in bad_findings)
    assert any("entity" in item for item in bad_findings)
    assert any("citation" in item for item in bad_findings)
    assert any("ie" in item for item in bad_findings)
