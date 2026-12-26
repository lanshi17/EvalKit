"""Project template written by ``evalkit init``.

The generated project keeps data, target, runtime and scoring concerns in
separate YAML documents and puts the example EvalKit plugin code under a
``src/`` package, with a project test and packaging metadata.
"""

from __future__ import annotations

import json
import keyword
import re
from dataclasses import dataclass


@dataclass(frozen=True)
class TemplateFile:
    """One generated file: repository-relative POSIX path and text content."""

    path: str
    content: str


def _yaml_scalar(value: str) -> str:
    # JSON string escaping is valid YAML double-quoted scalar syntax.
    return json.dumps(value, ensure_ascii=False)


def _project_slug(name: str) -> str:
    slug = re.sub(r"[^A-Za-z0-9]+", "-", name).strip("-").lower()
    return slug or "evalkit-project"


def _package_name(slug: str) -> str:
    package = slug.replace("-", "_") or "evalkit_project"
    if not (package[0].isalpha() or package[0] == "_"):
        package = f"project_{package}"
    if keyword.iskeyword(package):
        package = f"{package}_project"
    return package


def project_template(name: str) -> tuple[TemplateFile, ...]:
    """Return the full starter project for a project named ``name``."""

    slug = _project_slug(name)
    package = _package_name(slug)
    plugin = package

    manifest = f"""\
# EvalKit project manifest.
# Each concern is declared in its own document and loaded independently:
#   data     -> dataset component, dataset runtime config, locked resources
#   target   -> model/target adapter and its runtime config
#   runtime  -> runner, concurrency, timeout, retries, seeds, output directory
#   scoring  -> evaluator, metrics, aggregator, judge config
schema_version: "1.0.0"
name: {_yaml_scalar(name)}
benchmark_id: example
mode: e2e
plugin: {_yaml_scalar(plugin)}
script: src/{package}/example.py
test: {plugin}_test
test_version: "1.0.0"

data: configs/data.yaml
target: configs/target.yaml
runtime: configs/runtime.yaml
scoring: configs/scoring.yaml
"""

    data = f"""\
# Data concern: what is evaluated.
dataset: {plugin}_dataset
version: "1.0.0"
config:
  samples_file: datasets/processed/samples.jsonl
resources: []
"""

    target = f"""\
# Target concern: the model/adapter under evaluation.
target: {plugin}_target
version: "1.0.0"
config:
  prefix: "echo: "
fingerprint: null
"""

    runtime = """\
# Runtime concern: how the evaluation executes.
runtime: local          # local | mp
concurrency: 1
timeout_s: null
max_retries: null
retry_backoff_s: null
seeds: [42]
output_dir: .evalkit/runs
"""

    scoring = f"""\
# Scoring concern: how predictions are judged.
evaluator: {plugin}_evaluator
evaluator_version: "1.0.0"
metrics: [{plugin}_exact_match]
aggregator: null
aggregator_version: null
judge_config: null
"""

    example = '''\
"""Example EvalKit plugin: dataset, target, test, metric and evaluator."""

from __future__ import annotations

import json
from pathlib import Path

from evalkit.core import dataset, evaluator, metric, target, test
from evalkit.paths import project_paths


@dataset("@@PLUGIN@@_dataset", version="1.0.0")
def load_samples(config=None, project_root=None):
    """Load JSONL samples; ``config`` comes from configs/data.yaml."""
    relative = (config or {}).get(
        "samples_file", "datasets/processed/samples.jsonl"
    )
    base = Path(project_root) if project_root is not None else project_paths().root
    path = Path(relative) if Path(relative).is_absolute() else base / relative
    samples = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            samples.append(json.loads(line))
    return samples


@target("@@PLUGIN@@_target", version="1.0.0")
def build_target(config=None, project_root=None):
    """Build the model adapter; ``config`` comes from configs/target.yaml."""
    del project_root
    prefix = (config or {}).get("prefix", "")

    class EchoTarget:
        def predict(self, sample):
            return {"answer": f"{prefix}{sample.input['question']}"}

    return EchoTarget()


@test("@@PLUGIN@@_test", version="1.0.0")
def run_test(sample, target):
    """Turn one sample into a prediction through the target."""
    prediction = target.predict(sample)
    return {"answer": prediction["answer"]}


@metric("@@PLUGIN@@_exact_match", version="1.0.0")
def exact_match(record):
    """Compare the prediction with the sample reference."""
    expected = (record.reference or {}).get("answer")
    actual = record.prediction.get("answer")
    return {"score": 1.0 if expected == actual else 0.0}


@evaluator("@@PLUGIN@@_evaluator", version="1.0.0", metrics=[exact_match])
def evaluate(record):
    return [exact_match(record)]
'''.replace("@@PLUGIN@@", plugin)

    package_init = '''\
"""EvalKit component plugin package for @@PLUGIN@@."""

from __future__ import annotations

from evalkit.core import (
    ComponentRecord,
    ComponentRegistry,
    default_registry,
    register_components as _register_components,
)

from . import example


def register_components(
    registry: ComponentRegistry | None = None,
) -> list[ComponentRecord]:
    active = registry if registry is not None else default_registry
    return _register_components(active, example)


__all__ = ["register_components"]
'''.replace("@@PLUGIN@@", plugin)

    samples = """\
{"sample_id": "sample-1", "input": {"question": "ping"}, "reference": {"answer": "echo: ping"}}
{"sample_id": "sample-2", "input": {"question": "hello"}, "reference": {"answer": "echo: hello"}}
"""

    pyproject = f"""\
# Evaluation project metadata generated by `evalkit init`.
[build-system]
requires = ["setuptools>=68"]
build-backend = "setuptools.build_meta"

[project]
name = {json.dumps(slug, ensure_ascii=False)}
version = "0.1.0"
description = {json.dumps(f"EvalKit evaluation project {name}", ensure_ascii=False)}
requires-python = ">=3.11"
dependencies = ["evalkit-core>=1.2.1,<2"]

[project.optional-dependencies]
dev = ["pytest>=8"]

[project.entry-points."evalkit.components"]
{plugin} = "{package}:register_components"

[tool.setuptools]
package-dir = {{"" = "src"}}

[tool.setuptools.packages.find]
where = ["src"]

[tool.pytest.ini_options]
pythonpath = ["src"]
testpaths = ["tests"]
"""

    project_test = '''\
"""Starter smoke tests for the generated EvalKit project."""

from __future__ import annotations

from pathlib import Path

from evalkit.core import ComponentRegistry, load_project

ROOT = Path(__file__).resolve().parent.parent


def test_project_manifest_and_data_load() -> None:
    project = load_project(ROOT / "evalkit.yaml")

    assert project.name == @@NAME@@
    assert project.plugin == "@@PLUGIN@@"
    assert project.script == "src/@@PACKAGE@@/example.py"
    assert project.data.dataset == "@@PLUGIN@@_dataset"
    assert project.target.target == "@@PLUGIN@@_target"
    assert project.scoring.evaluator == "@@PLUGIN@@_evaluator"
    assert (ROOT / project.data.config["samples_file"]).is_file()


def test_plugin_registers_components() -> None:
    from @@PACKAGE@@ import register_components

    registry = ComponentRegistry()
    records = register_components(registry)
    kinds = {record.kind for record in records}
    assert {"dataset", "target", "test", "metric", "evaluator"}.issubset(kinds)
'''
    project_test = (
        project_test.replace("@@NAME@@", json.dumps(name, ensure_ascii=False))
        .replace("@@PLUGIN@@", plugin)
        .replace("@@PACKAGE@@", package)
    )

    readme = f"""\
# {name}

Starter project generated by `evalkit init`.

## Layout

```text
{slug}/
├── pyproject.toml
├── evalkit.yaml
├── README.md
├── .gitignore
├── configs/
│   ├── data.yaml
│   ├── target.yaml
│   ├── runtime.yaml
│   └── scoring.yaml
├── src/{package}/
│   ├── __init__.py
│   └── example.py
├── datasets/
│   ├── README.md
│   ├── raw/
│   ├── processed/
│   │   └── samples.jsonl
│   ├── golden/
│   └── manifests/
├── reports/
│   ├── templates/
│   └── .gitkeep
├── outputs/
│   └── .gitkeep
├── docs/
│   └── index.md
├── scripts/
│   └── README.md
└── tests/
    └── test_project.py
```

`evalkit.yaml` keeps data, target, runtime and scoring in separate documents so
each concern can evolve independently. `src/{package}/` is the project-local
EvalKit plugin package, registered under the `evalkit.components` entry point
(`{plugin} = {package}:register_components`); `evalkit.yaml` also points at
`src/{package}/example.py` so the project runs before it is installed.

Dataset directories follow the standard four-way layout
`datasets/{{raw,processed,golden,manifests}}/`. `reports/` is for generated
evaluation reports and report templates, while `outputs/` is for local run
artifacts and other generated outputs. Both generated data and reports are
ignored by `.gitignore` by default; keep private research data local.

Factories can declare `project_root` (or `context`) parameters to receive the
resolved project layout, or call `evalkit.paths.project_root()` /
`datasets_root()` / `reports_root()` / `outputs_root()`.

## Run

```bash
evalkit run --project evalkit.yaml
```

CLI flags override project values, for example:

```bash
evalkit run --project evalkit.yaml --seeds 1 2 --runtime mp --concurrency 2
```

`--config '{{"key": "value"}}'` overrides both dataset and target runtime
config for a single run; edit `configs/data.yaml` and `configs/target.yaml`
to keep the two concerns separate.

## Test

```bash
python -m pytest -q
```

The generated tests verify that `evalkit.yaml` loads, sample data exists, and
the plugin package registers its dataset, target, test, metric, and evaluator.

## Project checks

```bash
evalkit validate --project evalkit.yaml
evalkit doctor
evalkit paths --project evalkit.yaml
```
"""

    gitignore = """\
.evalkit/
.venv/
__pycache__/
*.pyc
.pytest_cache/
build/
dist/
*.egg-info/

# Research data, gold labels and manifests stay local; commit only the
# scaffold, README and example sample file.
/datasets/*
!/datasets/README.md
!/datasets/raw/
!/datasets/processed/
!/datasets/golden/
!/datasets/manifests/
/datasets/raw/*
!/datasets/raw/.gitkeep
/datasets/processed/*
!/datasets/processed/samples.jsonl
/datasets/golden/*
!/datasets/golden/.gitkeep
/datasets/manifests/*
!/datasets/manifests/.gitkeep

# Generated reports and runtime outputs stay local.
/reports/*
!/reports/.gitkeep
!/reports/templates/
/outputs/*
!/outputs/.gitkeep
"""

    datasets_readme = """\
# Datasets

Standard dataset layout:

- `raw/`: immutable source data (for example PDFs, HTML, or exports).
- `processed/`: derived evaluation inputs (for example JSONL sample files).
- `golden/`: private gold labels and adjudicated reference data.
- `manifests/`: locked manifests, checksums, and dataset summaries.

Private research data is ignored by default in `.gitignore`; only this README,
directory `.gitkeep` files, and `datasets/processed/samples.jsonl` are tracked.
Keep copyrighted or unpublished data on local storage and out of git.
"""

    docs_index = """\
# Project documentation

Document evaluation methodology, metric definitions, and dataset versions here.
The EvalKit project manifest is `evalkit.yaml`; concern documents live under
`configs/`.
"""

    scripts_readme = """\
# Scripts

Project-specific data preparation, dataset validation, and reporting helpers
live here. Evaluation execution and scoring stay in EvalKit CLI/Report and the
components under `src/`.
"""

    return (
        TemplateFile("pyproject.toml", pyproject),
        TemplateFile("evalkit.yaml", manifest),
        TemplateFile("README.md", readme),
        TemplateFile(".gitignore", gitignore),
        TemplateFile("configs/data.yaml", data),
        TemplateFile("configs/target.yaml", target),
        TemplateFile("configs/runtime.yaml", runtime),
        TemplateFile("configs/scoring.yaml", scoring),
        TemplateFile(f"src/{package}/__init__.py", package_init),
        TemplateFile(f"src/{package}/example.py", example),
        TemplateFile("datasets/raw/.gitkeep", ""),
        TemplateFile("datasets/processed/samples.jsonl", samples),
        TemplateFile("datasets/golden/.gitkeep", ""),
        TemplateFile("datasets/manifests/.gitkeep", ""),
        TemplateFile("datasets/README.md", datasets_readme),
        TemplateFile("reports/.gitkeep", ""),
        TemplateFile("reports/templates/.gitkeep", ""),
        TemplateFile("outputs/.gitkeep", ""),
        TemplateFile("docs/index.md", docs_index),
        TemplateFile("scripts/README.md", scripts_readme),
        TemplateFile("tests/test_project.py", project_test),
    )


__all__ = ["TemplateFile", "project_template"]
