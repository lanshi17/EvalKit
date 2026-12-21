"""Contract tests for repository CI workflows and vendored governance tooling."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[3]


def test_docs_checker_fails_on_broken_link_and_passes_clean(tmp_path: Path) -> None:
    checker = ROOT / "scripts" / "check-docs-links.py"
    broken_root = tmp_path / "broken"
    broken_root.mkdir()
    (broken_root / "doc.md").write_text(
        "# Broken\n\nSee [missing](missing.md).\n",
        encoding="utf-8",
    )
    broken = subprocess.run(
        [sys.executable, str(checker), "--root", str(broken_root), "doc.md"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert broken.returncode == 1
    assert "broken link target: missing.md" in broken.stdout

    clean_root = tmp_path / "clean"
    clean_root.mkdir()
    (clean_root / "doc.md").write_text(
        "# Clean\n\nSee [self](doc.md).\n",
        encoding="utf-8",
    )
    clean = subprocess.run(
        [sys.executable, str(checker), "--root", str(clean_root), "doc.md"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert clean.returncode == 0, clean.stdout
    assert "checked 1 file(s): ok" in clean.stdout


def test_ci_and_release_workflows_are_valid_yaml_and_cover_required_gates() -> None:
    ci_path = ROOT / ".github" / "workflows" / "ci.yml"
    release_path = ROOT / ".github" / "workflows" / "release.yml"
    ci = yaml.safe_load(ci_path.read_text(encoding="utf-8"))
    release = yaml.safe_load(release_path.read_text(encoding="utf-8"))
    assert isinstance(ci, dict) and isinstance(release, dict)
    assert "jobs" in ci and "jobs" in release
    assert "pull_request" in ci_path.read_text(encoding="utf-8")
    assert "workflow_call" in ci_path.read_text(encoding="utf-8")
    ci_text = ci_path.read_text(encoding="utf-8")
    for gate in (
        "python -m pytest -q evalkit/tests/",
        "scripts/check-docs-links.py",
        "scripts/secrets-scan.py",
        "python -m build --outdir evalkit/dist evalkit",
        "python -m twine check",
    ):
        assert gate in ci_text
    release_text = release_path.read_text(encoding="utf-8")
    assert "uses: ./.github/workflows/ci.yml" in release_text
    assert "pypa/gh-action-pypi-publish@release/v1" in release_text
    assert "id-token: write" in release_text
    assert "GITHUB_REF_NAME" in release_text

