"""Contract tests for the 1.2.3 feedback batch: targets, stats, reuse, plans."""

from __future__ import annotations

import math
from pathlib import Path

import pytest

from evalkit import (
    ComponentRecord,
    ComponentRegistry,
    DigestMismatchError,
    ExperimentLedger,
    RegistryConflictError,
    SchemaError,
    adjust_p_values,
    benjamini_hochberg,
    build_report,
    compare_family,
    dataset as eval_dataset,
    eval_run,
    evaluator as eval_evaluator,
    expand_plan_experiments,
    holm,
    load_plan,
    metric as eval_metric,
    paired_bootstrap,
    paired_t_test,
    register_components,
    target as eval_target,
    test as eval_test,
    target_predict,
)


def _bundle(registry: ComponentRegistry, *, scores=None):
    @eval_dataset("fb_ds", version="1.0.0", registry=registry)
    def load_data():
        return [
            {"sample_id": f"s{i}", "input": {"x": i}, "reference": {"answer": str(i)}}
            for i in range(1, 6)
        ]

    @eval_test("fb_test", version="1.0.0", registry=registry)
    def run_test(sample, target):
        return {"answer": str(target.value(sample))}

    @eval_metric("fb_metric", version="1.0.0", value_range=(0.0, 10.0), registry=registry)
    def fb_metric(record):
        predicted = int(record.prediction["answer"])
        return {"score": float(predicted), "details": {"x": predicted}}

    @eval_evaluator("fb_eval", version="1.0.0", metrics=[fb_metric], registry=registry)
    def evaluate(record):
        return [fb_metric(record)]

    return load_data, run_test, evaluate


def test_eval_run_auto_resolves_decorated_target_builder(tmp_path: Path) -> None:
    registry = ComponentRegistry()
    load_data, run_test, evaluate = _bundle(registry)

    @eval_target("fb_target", version="1.0.0", registry=registry)
    def build_target(config=None):
        offset = (config or {}).get("offset", 0)

        class Adapter:
            __evalkit_fingerprint__ = "fb-target-v1"

            def value(self, sample):
                return sample.input["x"] + offset

        return Adapter()

    ledger = ExperimentLedger(tmp_path / "runs")
    result = eval_run(
        dataset=load_data,
        test=run_test,
        evaluator=evaluate,
        target=build_target,
        target_config={"offset": 1},
        ledger=ledger,
        registry=registry,
        run_id="auto-target",
    )
    assert result.manifest.target == build_target.__evalkit_ref__
    assert result.manifest.target_config == {"offset": 1}
    assert result.manifest.target_fingerprint
    assert [item.score for item in result.metric_results] == [2.0, 3.0, 4.0, 5.0, 6.0]
    assert all(item.status == "ok" for item in result.executions)

    with pytest.raises(SchemaError, match="target_ref does not match"):
        eval_run(
            dataset=load_data,
            test=run_test,
            evaluator=evaluate,
            target=build_target,
            target_ref=load_data.__evalkit_ref__,
            ledger=ExperimentLedger(tmp_path / "other"),
            registry=registry,
            run_id="auto-target-bad-ref",
        )

    @eval_dataset("not_target", version="1.0.0", registry=registry)
    def not_target():
        return []

    with pytest.raises(SchemaError, match="Expected a target component"):
        eval_run(
            dataset=load_data,
            test=run_test,
            evaluator=evaluate,
            target=not_target,
            ledger=ExperimentLedger(tmp_path / "other2"),
            registry=registry,
            run_id="not-a-target",
        )


def test_eval_run_preflights_builtin_target_protocol(tmp_path: Path) -> None:
    registry = ComponentRegistry()
    load_data, _, evaluate = _bundle(registry)
    ledger = ExperimentLedger(tmp_path / "runs")

    class NoPredict:
        pass

    with pytest.raises(SchemaError, match="predict\\(sample\\) or be callable"):
        eval_run(
            dataset=load_data,
            test=target_predict,
            evaluator=evaluate,
            target=NoPredict(),
            ledger=ledger,
            registry=registry,
            run_id="preflight-fail",
        )
    assert not ledger.exists("preflight-fail")


def test_stats_primitives_are_deterministic_and_validated() -> None:
    t = paired_t_test([1.0, 2.0, 3.0, 4.0])
    assert t["n"] == 4
    assert t["mean_diff"] == pytest.approx(2.5)
    assert t["df"] == 3
    assert 0.0 < t["p_value"] < 1.0
    assert paired_t_test([])["p_value"] is None

    first = paired_bootstrap([0.1, 0.2, 0.3, 0.4], resamples=200, seed=7)
    second = paired_bootstrap([0.1, 0.2, 0.3, 0.4], resamples=200, seed=7)
    assert first == second
    assert first["ci_low"] <= first["mean_diff"] <= first["ci_high"]

    raw = [0.01, 0.04, 0.03, 0.005]
    assert holm(raw) == pytest.approx([0.03, 0.06, 0.06, 0.02])
    assert benjamini_hochberg(raw) == pytest.approx([0.02, 0.04, 0.04, 0.02])
    assert adjust_p_values(raw, method="none") == raw
    with pytest.raises(SchemaError):
        holm([0.1, 1.5])
    with pytest.raises(SchemaError):
        adjust_p_values([0.1], method="bogus")
    with pytest.raises(SchemaError):
        paired_bootstrap([1.0], resamples=0)


def test_compare_reports_missing_pairs_and_fingerprint_mismatch(tmp_path: Path) -> None:
    registry = ComponentRegistry()

    @eval_dataset("pair_ds", version="1.0.0", registry=registry)
    def load_data(config=None):
        mode = (config or {}).get("mode", "all")
        rows = [
            {"sample_id": "s1", "input": {"x": 1}},
            {"sample_id": "s2", "input": {"x": 2}},
        ]
        if mode == "changed":
            rows[0] = {"sample_id": "s1", "input": {"x": 99}}
        return rows

    @eval_test("pair_test", version="1.0.0", registry=registry)
    def run_test(sample, target):
        return {"value": target["value"]}

    @eval_metric("pair_metric", version="1.0.0", value_range=(0.0, 10.0), registry=registry)
    def pair_metric(record):
        if record.sample_id == "s2" and record.prediction["value"] == 0:
            return {"status": "skipped", "score": None}
        return {"score": float(record.prediction["value"])}

    @eval_evaluator("pair_eval", version="1.0.0", metrics=[pair_metric], registry=registry)
    def evaluate(record):
        return [pair_metric(record)]

    ledger = ExperimentLedger(tmp_path / "runs")
    eval_run(
        dataset=load_data,
        test=run_test,
        evaluator=evaluate,
        target={"value": 0},
        dataset_config={"mode": "all"},
        ledger=ledger,
        registry=registry,
        run_id="pair-base",
    )
    eval_run(
        dataset=load_data,
        test=run_test,
        evaluator=evaluate,
        target={"value": 1},
        dataset_config={"mode": "all"},
        ledger=ledger,
        registry=registry,
        run_id="pair-cand",
    )
    comparison = ledger.compare(["pair-base", "pair-cand"], registry=registry)
    paired = comparison["pair_metric"]["paired"]
    assert paired["n"] == 1
    assert paired["sample_ids"] == ["s1"]
    assert paired["missing"]["metric_in_baseline"] == ["s2"]
    assert paired["missing"]["metric_in_candidate"] == []
    assert paired["dataset"]["consistent"] is True
    assert paired["bootstrap"]["n"] == 1
    assert "family" in comparison.as_dict()
    assert comparison.as_dict()["family"] is None

    eval_run(
        dataset=load_data,
        test=run_test,
        evaluator=evaluate,
        target={"value": 1},
        dataset_config={"mode": "changed"},
        ledger=ledger,
        registry=registry,
        run_id="pair-changed",
    )
    with pytest.raises(DigestMismatchError, match="fingerprints differ"):
        ledger.compare(["pair-base", "pair-changed"], registry=registry)


def test_compare_family_outputs_raw_and_adjusted_p_values(tmp_path: Path) -> None:
    registry = ComponentRegistry()

    @eval_dataset("fam_ds", version="1.0.0", registry=registry)
    def load_data():
        return [
            {"sample_id": f"s{i}", "input": {"x": i}}
            for i in range(1, 7)
        ]

    @eval_test("fam_test", version="1.0.0", registry=registry)
    def run_test(sample, target):
        return {"value": target["offsets"][sample.input["x"] - 1]}

    @eval_metric("fam_metric", version="1.0.0", value_range=(0.0, 20.0), registry=registry)
    def fam_metric(record):
        return {"score": float(record.prediction["value"])}

    @eval_evaluator("fam_eval", version="1.0.0", metrics=[fam_metric], registry=registry)
    def evaluate(record):
        return [fam_metric(record)]

    ledger = ExperimentLedger(tmp_path / "runs")
    base = {"offsets": [0, 1, 2, 3, 4, 5]}
    cand = {"offsets": [1, 3, 3, 5, 4, 7]}
    other = {"offsets": [0, 1, 3, 3, 4, 6]}
    for run_id, target in (("fam-base", base), ("fam-cand", cand), ("fam-other", other)):
        eval_run(
            dataset=load_data,
            test=run_test,
            evaluator=evaluate,
            target=target,
            ledger=ledger,
            registry=registry,
            run_id=run_id,
        )
    comparison = compare_family(
        ["fam-base", "fam-cand", "fam-other"],
        contrasts=[("base-cand", "fam-base", "fam-cand"), ("base-other", "fam-base", "fam-other")],
        family="primary",
        correction="holm",
        ledger=ledger,
        registry=registry,
        bootstrap_resamples=50,
    )
    family = comparison.family
    assert family is not None
    assert family["family_id"] == "primary"
    assert family["correction"] == "holm"
    assert family["size"] == 2
    for test in family["tests"]:
        assert test["p_value"] is not None
        assert test["p_holm"] >= test["p_value"]
        assert test["p_bh"] >= test["p_value"]
        assert test["p_adjusted"] == test["p_holm"]
        assert test["paired"]["sample_ids"] == [f"s{i}" for i in range(1, 7)]
    assert comparison.as_dict()["family"]["size"] == 2


def test_manifest_metadata_and_reuse_prune_diagnostics(tmp_path: Path) -> None:
    registry = ComponentRegistry()
    calls = [0]

    @eval_dataset("meta_ds", version="1.0.0", registry=registry)
    def load_data():
        return [{"sample_id": "s1", "input": {"x": 1}}]

    @eval_test("meta_test", version="1.0.0", registry=registry)
    def run_test(sample, target):
        calls[0] += 1
        if isinstance(target, dict) and target.get("raise"):
            raise RuntimeError("boom")
        return {"ok": target["ok"] if isinstance(target, dict) else True}

    @eval_metric("meta_metric", version="1.0.0", registry=registry)
    def meta_metric(record):
        return {"score": 1.0 if record.prediction.get("ok") else 0.0}

    @eval_evaluator("meta_eval", version="1.0.0", metrics=[meta_metric], registry=registry)
    def evaluate(record):
        return [meta_metric(record)]

    ledger = ExperimentLedger(tmp_path / "runs")
    passing = eval_run(
        dataset=load_data,
        test=run_test,
        evaluator=evaluate,
        target={"ok": True},
        ledger=ledger,
        registry=registry,
        run_id="meta-run",
        stage_id="dev",
        experiment_id="exp-a",
        family_id="primary",
        claim_scope="development_reuse",
        confirmatory_allowed=False,
        tags=["baseline", "v1"],
    )
    assert passing.manifest.stage_id == "dev"
    assert passing.manifest.experiment_id == "exp-a"
    assert passing.manifest.family_id == "primary"
    assert passing.manifest.claim_scope == "development_reuse"
    assert passing.manifest.confirmatory_allowed is False
    assert passing.manifest.tags == ["baseline", "v1"]
    with pytest.raises(SchemaError, match="requires claim_scope='confirmatory'"):
        eval_run(
            dataset=load_data,
            test=run_test,
            evaluator=evaluate,
            target={"ok": True},
            ledger=ledger,
            registry=registry,
            run_id="bad-scope",
            claim_scope="exploratory",
            confirmatory_allowed=True,
        )
    assert not ledger.exists("bad-scope")
    assert ledger.run_health("meta-run")["state"] == "complete"
    with pytest.raises(SchemaError, match="refusing to prune a healthy run"):
        ledger.prune("meta-run", only_failed=True)

    # A failing sample produces a failed run that can be pruned or replaced.
    failed = eval_run(
        dataset=load_data,
        test=run_test,
        evaluator=evaluate,
        target={"raise": True},
        ledger=ledger,
        registry=registry,
        run_id="failed-run",
        rerun_failed=False,
    )
    del failed
    health = ledger.run_health("failed-run")
    assert health["state"] == "failed"
    assert health["failed_count"] == 1
    assert health["failed"] is True

    eval_run(
        dataset=load_data,
        test=run_test,
        evaluator=evaluate,
        target={"ok": True},
        ledger=ledger,
        registry=registry,
        run_id="failed-run",
        rerun_failed=True,
    )
    assert ledger.run_health("failed-run")["state"] == "complete"
    with pytest.raises(SchemaError, match="only replaces failed runs"):
        eval_run(
            dataset=load_data,
            test=run_test,
            evaluator=evaluate,
            target={"ok": True},
            ledger=ledger,
            registry=registry,
            run_id="failed-run",
            rerun_failed=True,
        )
    pruned = ledger.prune("failed-run")
    assert pruned[0]["removed"] is True
    assert not ledger.run_dir("failed-run").exists()

    # Conflicting manifest reuse is actionable and fails before executing tests.
    before = calls[0]
    with pytest.raises(RegistryConflictError, match="differing fields"):
        eval_run(
            dataset=load_data,
            test=run_test,
            evaluator=evaluate,
            target={"ok": True, "changed": True},
            ledger=ledger,
            registry=registry,
            run_id="meta-run",
            target_fingerprint="changed-fingerprint",
        )
    assert calls[0] == before


def test_plan_loading_validation_and_matrix_expansion() -> None:
    plan = load_plan(
        {
            "schema_version": "1.0.0",
            "plan_id": "matrix-plan",
            "project": "evalkit.yaml",
            "stages": [
                {"id": "dev", "claim_scope": "exploratory", "tags": ["dev"]},
                {"id": "confirm", "claim_scope": "confirmatory", "depends_on": ["dev"]},
                {"id": "external", "status": "external"},
            ],
            "experiments": [
                {
                    "id": "base",
                    "stage": "dev",
                    "target_config": {"bias": 0},
                },
                {
                    "id": "sweep",
                    "stage": "dev",
                    "axes": {"target_config.bias": [1, 2]},
                    "exclude": [{"target_config.bias": 2}],
                },
                {"id": "confirm_arm", "stage": "confirm"},
            ],
            "contrasts": [
                {
                    "id": "main",
                    "baseline": "base",
                    "candidate": "sweep[target_config.bias=1]",
                    "family": "primary",
                }
            ],
        }
    )
    expanded = expand_plan_experiments(plan)
    ids = [item.experiment_id for item in expanded]
    assert ids == ["base", "sweep[target_config.bias=1]", "confirm_arm"]
    assert expanded[0].run_id == "matrix-plan-base"
    assert expanded[1].spec.target_config == {"bias": 1}

    with pytest.raises(SchemaError, match="Invalid plan"):
        load_plan(
            {
                "plan_id": "cycle-plan",
                "project": "evalkit.yaml",
                "stages": [
                    {"id": "a", "depends_on": ["b"]},
                    {"id": "b", "depends_on": ["a"]},
                ],
                "experiments": [{"id": "e", "stage": "a"}],
            }
        )
    with pytest.raises(SchemaError, match="unknown stage"):
        load_plan(
            {
                "plan_id": "bad-ref",
                "project": "evalkit.yaml",
                "stages": [{"id": "a"}],
                "experiments": [{"id": "e", "stage": "missing"}],
            }
        )


def test_register_components_returns_builtin_test_record() -> None:
    registry = ComponentRegistry()

    @eval_dataset("disc_only_ds", version="1.0.0", registry=registry)
    def load_data():
        return []

    records = register_components(ComponentRegistry(), [load_data])
    kinds = {(record.kind, record.ref.artifact_id) for record in records}
    assert ("test", "target_predict") in kinds
    assert ("dataset", "disc_only_ds") in kinds
