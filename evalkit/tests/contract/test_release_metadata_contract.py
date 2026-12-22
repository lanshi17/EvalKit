"""PyPI-facing package metadata must point to the published documentation."""

from __future__ import annotations

import tomllib
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
REPO_ROOT = Path(__file__).resolve().parents[3]
DOCS_URL = "https://docs.lanshi.dev/projects/evalkit/"


def test_package_metadata_and_package_readme_point_to_docs_site() -> None:
    pyproject = tomllib.loads(
        (PROJECT_ROOT / "pyproject.toml").read_text(encoding="utf-8")
    )
    urls = pyproject["project"]["urls"]
    assert urls["Documentation"] == DOCS_URL
    assert pyproject["project"]["version"] == (
        REPO_ROOT / "evalkit" / "__init__.py"
    ).read_text(encoding="utf-8").split('__version__ = "', 1)[1].split('"', 1)[0]
    package_readme = (PROJECT_ROOT / "README.md").read_text(encoding="utf-8")
    assert f"({DOCS_URL})" in package_readme
