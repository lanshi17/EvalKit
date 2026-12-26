"""Contract tests for decoupled project configuration."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
import yaml

from evalkit.cli.init_templates import project_template
from evalkit.core import (
    PROJECT_SCHEMA_VERSION,
    DataSection,
    ProjectConfig,
    RuntimeSection,
    SchemaError,
    ScoringSection,
    TargetSection,
    load_project,
)

DIGEST = "sha256:" + "a" * 64


def test_project_template_scaffolds_src_layout_and_tests() -> None:
    files = {
        item.path: item.content for item in project_template("My Eval Project")
    }

    assert set(files) == {
        ".gitignore",
        "README.md",
        "configs/data.yaml",
        "configs/runtime.yaml",
        "configs/scoring.yaml",
        "configs/target.yaml",
        "datasets/README.md",
        "datasets/golden/.gitkeep",
        "datasets/manifests/.gitkeep",
        "datasets/processed/samples.jsonl",
        "datasets/raw/.gitkeep",
        "docs/index.md",
        "evalkit.yaml",
        "outputs/.gitkeep",
        "pyproject.toml",
        "reports/.gitkeep",
        "reports/templates/.gitkeep",
        "scripts/README.md",
        "src/my_eval_project/__init__.py",
        "src/my_eval_project/example.py",
        "tests/test_project.py",
    }
    assert 'name = "my-eval-project"' in files["pyproject.toml"]
    assert (
        'my_eval_project = "my_eval_project:register_components"'
        in files["pyproject.toml"]
    )
    assert 'dependencies = ["evalkit-core>=1.2.1,<2"]' in files["pyproject.toml"]
    assert 'package-dir = {"" = "src"}' in files["pyproject.toml"]
    assert 'pythonpath = ["src"]' in files["pyproject.toml"]
    assert 'testpaths = ["tests"]' in files["pyproject.toml"]
    assert 'plugin: "my_eval_project"' in files["evalkit.yaml"]
    assert "script: src/my_eval_project/example.py" in files["evalkit.yaml"]
    assert "my_eval_project_dataset" in files["configs/data.yaml"]
    assert (
        "samples_file: datasets/processed/samples.jsonl"
        in files["configs/data.yaml"]
    )
    assert "my_eval_project_target" in files["configs/target.yaml"]
    assert "my_eval_project_evaluator" in files["configs/scoring.yaml"]
    assert "def register_components" in files["src/my_eval_project/__init__.py"]
    assert '@dataset("my_eval_project_dataset"' in files[
        "src/my_eval_project/example.py"
    ]
    assert "project_root" in files["src/my_eval_project/example.py"]
    assert "parents[2]" not in files["src/my_eval_project/example.py"]
    assert "def test_project_manifest_and_data_load" in files[
        "tests/test_project.py"
    ]
    assert "def test_plugin_registers_components" in files[
        "tests/test_project.py"
    ]
    assert "src/my_eval_project/" in files["README.md"]
    assert "test_project.py" in files["README.md"]
    assert ".pytest_cache/" in files[".gitignore"]


def _write(path: Path, payload: Any) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.suffix == ".json":
        path.write_text(json.dumps(payload), encoding="utf-8")
    else:
        path.write_text(yaml.safe_dump(payload, sort_keys=False), encoding="utf-8")
    return path


def _manifest(tmp_path: Path, **overrides: Any) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "schema_version": PROJECT_SCHEMA_VERSION,
        "name": "contract-project",
        "benchmark_id": "contract",
        "script": "plugins/example.py",
        "test": "example_test",
        "data": "configs/data.yaml",
        "target": "configs/target.yaml",
        "runtime": "configs/runtime.yaml",
        "scoring": "configs/scoring.yaml",
    }
    payload.update(overrides)
    return payload


def _write_sections(tmp_path: Path) -> None:
    _write(
        tmp_path / "configs" / "data.yaml",
        {
            "dataset": "contract_dataset",
            "version": "1.0.0",
            "config": {"source": "data/samples.jsonl"},
            "resources": [
                {
                    "resource_id": "gold",
                    "version": "2026.1",
                    "path": "data/gold.json",
                    "digest": DIGEST,
                }
            ],
        },
    )
    _write(
        tmp_path / "configs" / "target.yaml",
        {
            "target": "contract_target",
            "version": "2.0.0",
            "config": {"prefix": "t: "},
        },
    )
    _write(
        tmp_path / "configs" / "runtime.yaml",
        {
            "runtime": "mp",
            "concurrency": 4,
            "timeout_s": 12.5,
            "max_retries": 2,
            "retry_backoff_s": 0.25,
            "seeds": [1, 2],
            "output_dir": "runs",
        },
    )
    _write(
        tmp_path / "configs" / "scoring.yaml",
        {
            "evaluator": "contract_evaluator",
            "evaluator_version": "1.0.0",
            "metrics": ["exact_match"],
            "judge_config": {"model_revision": "judge-v1"},
        },
    )


def test_project_loads_decoupled_sections(tmp_path: Path) -> None:
    _write_sections(tmp_path)
    manifest = _write(tmp_path / "evalkit.yaml", _manifest(tmp_path))

    project = load_project(manifest)

    assert isinstance(project, ProjectConfig)
    assert project.root == tmp_path.resolve()
    assert project.name == "contract-project"
    assert project.script == "plugins/example.py"
    assert isinstance(project.data, DataSection)
    assert isinstance(project.target, TargetSection)
    assert isinstance(project.runtime, RuntimeSection)
    assert isinstance(project.scoring, ScoringSection)
    assert project.data.dataset == "contract_dataset"
    assert project.data.config == {"source": "data/samples.jsonl"}
    assert project.data.resources[0].resource_id == "gold"
    assert project.target.config == {"prefix": "t: "}
    assert project.runtime.runtime == "mp"
    assert project.runtime.concurrency == 4
    assert project.runtime.seeds == [1, 2]
    assert project.scoring.evaluator == "contract_evaluator"
    assert project.scoring.judge_config == {"model_revision": "judge-v1"}


def test_project_supports_inline_sections(tmp_path: Path) -> None:
    manifest = _manifest(
        tmp_path,
        data={"dataset": "inline_dataset"},
        target={"target": "inline_target"},
        runtime={"seeds": [7]},
        scoring={"evaluator": "inline_evaluator"},
    )

    project = load_project(manifest)

    assert project.data.dataset == "inline_dataset"
    assert project.target.target == "inline_target"
    assert project.runtime.seeds == [7]
    assert project.runtime.runtime == "local"
    assert project.scoring.evaluator == "inline_evaluator"


def test_project_defaults_target_and_runtime(tmp_path: Path) -> None:
    _write_sections(tmp_path)
    payload = _manifest(tmp_path)
    payload.pop("target")
    payload.pop("runtime")
    manifest = _write(tmp_path / "evalkit.yaml", payload)

    project = load_project(manifest)

    assert project.target == TargetSection()
    assert project.runtime == RuntimeSection()


def test_project_rejects_unknown_section_key(tmp_path: Path) -> None:
    _write_sections(tmp_path)
    _write(
        tmp_path / "configs" / "runtime.yaml",
        {"runtime": "local", "unknown_option": True},
    )
    manifest = _write(tmp_path / "evalkit.yaml", _manifest(tmp_path))

    with pytest.raises(SchemaError, match="runtime"):
        load_project(manifest)


def test_project_rejects_missing_section_file(tmp_path: Path) -> None:
    _write_sections(tmp_path)
    (tmp_path / "configs" / "scoring.yaml").unlink()
    manifest = _write(tmp_path / "evalkit.yaml", _manifest(tmp_path))

    with pytest.raises(SchemaError, match="scoring"):
        load_project(manifest)


def test_project_rejects_unknown_manifest_key(tmp_path: Path) -> None:
    _write_sections(tmp_path)
    manifest = _write(
        tmp_path / "evalkit.yaml",
        {**_manifest(tmp_path), "unexpected": True},
    )

    with pytest.raises(SchemaError, match="unexpected"):
        load_project(manifest)


def test_project_rejects_duplicate_resource_ids(tmp_path: Path) -> None:
    _write_sections(tmp_path)
    resource = {
        "resource_id": "gold",
        "version": "2026.1",
        "path": "data/gold.json",
        "digest": DIGEST,
    }
    _write(
        tmp_path / "configs" / "data.yaml",
        {"dataset": "ds", "resources": [resource, resource]},
    )
    manifest = _write(tmp_path / "evalkit.yaml", _manifest(tmp_path))

    with pytest.raises(SchemaError, match="unique"):
        load_project(manifest)


@pytest.mark.parametrize("seeds", [[], [1, 1], ["1"]])
def test_runtime_section_rejects_invalid_seeds(
    tmp_path: Path,
    seeds: list[Any],
) -> None:
    _write_sections(tmp_path)
    _write(tmp_path / "configs" / "runtime.yaml", {"seeds": seeds})
    manifest = _write(tmp_path / "evalkit.yaml", _manifest(tmp_path))

    with pytest.raises(SchemaError, match="seed"):
        load_project(manifest)
