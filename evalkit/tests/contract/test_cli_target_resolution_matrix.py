"""Table-driven contract tests for CLI target resolution precedence."""

from __future__ import annotations

import re
from argparse import Namespace
from typing import Any

import pytest

from evalkit.cli.main import CliError, _resolve_cli_target
from evalkit.core import ComponentRegistry, target as eval_target


class _LegacyTarget:
    def __init__(self, marker: str) -> None:
        self.marker = marker


def _register_target(
    registry: ComponentRegistry,
    artifact_id: str,
    *,
    version: str,
    marker: str,
) -> None:
    @eval_target(artifact_id, version=version, registry=registry)
    def build_target(config=None):
        return {"marker": marker, "config": config}


def _args(**overrides: Any) -> Namespace:
    values: dict[str, Any] = {
        "target": None,
        "target_version": None,
        "plugin": None,
        "strict_lock": False,
    }
    values.update(overrides)
    return Namespace(**values)


@pytest.mark.parametrize(
    (
        "targets",
        "script_ids",
        "namespace",
        "args",
        "config",
        "expected_marker",
        "expected_ref",
        "error",
    ),
    [
        pytest.param(
            [
                ("matrix_explicit", "1.0.0", "explicit"),
                ("matrix_other", "1.0.0", "other"),
            ],
            [],
            {"target": _LegacyTarget("legacy")},
            {"target": "matrix_explicit"},
            None,
            "explicit",
            ("matrix_explicit", "1.0.0"),
            None,
            id="explicit-target-wins-over-legacy-and-others",
        ),
        pytest.param(
            [
                ("matrix_ver", "1.0.0", "v1"),
                ("matrix_ver", "2.0.0", "v2"),
            ],
            [],
            {},
            {"target": "matrix_ver", "target_version": "2.0.0"},
            None,
            "v2",
            ("matrix_ver", "2.0.0"),
            None,
            id="explicit-target-with-version-selects-exact-version",
        ),
        pytest.param(
            [("matrix_other", "1.0.0", "other")],
            [],
            {},
            {"target": "matrix_missing"},
            None,
            None,
            None,
            "Artifact not found: 'matrix_missing'",
            id="explicit-target-missing-raises",
        ),
        pytest.param(
            [("matrix_ver", "1.0.0", "v1")],
            [],
            {},
            {"target": "matrix_ver", "target_version": "2.0.0"},
            None,
            None,
            None,
            "Artifact not found: matrix_ver@2.0.0",
            id="explicit-target-wrong-version-raises",
        ),
        pytest.param(
            [("matrix_script", "1.0.0", "script")],
            [("matrix_script", "1.0.0")],
            {"target": _LegacyTarget("legacy")},
            {},
            {"variant": "runtime"},
            "legacy",
            None,
            None,
            id="non-plugin-legacy-preferred-over-script-target",
        ),
        pytest.param(
            [
                ("matrix_plugin_target", "1.0.0", "plugin"),
                ("matrix_script", "1.0.0", "script"),
            ],
            [("matrix_script", "1.0.0")],
            {},
            {},
            None,
            "script",
            ("matrix_script", "1.0.0"),
            None,
            id="non-plugin-script-target-preferred-over-discovered-target",
        ),
        pytest.param(
            [("matrixp_target", "1.0.0", "plugin")],
            [],
            {"target": _LegacyTarget("legacy")},
            {"plugin": "matrixp"},
            None,
            "plugin",
            ("matrixp_target", "1.0.0"),
            None,
            id="plugin-unique-target-selects-before-legacy-fallback",
        ),
        pytest.param(
            [
                ("matrixp_alpha", "1.0.0", "alpha"),
                ("matrixp_beta", "1.0.0", "beta"),
            ],
            [],
            {},
            {"plugin": "matrixp"},
            None,
            None,
            None,
            "Ambiguous target component; pass --target. Available: "
            "['matrixp_alpha', 'matrixp_beta']",
            id="plugin-filtered-ambiguous-target-raises",
        ),
        pytest.param(
            [("matrixp_alpha", "1.0.0", "alpha"), ("matrixp_beta", "1.0.0", "beta")],
            [],
            {"target": _LegacyTarget("unused")},
            {"target": "matrixp_beta"},
            None,
            "beta",
            ("matrixp_beta", "1.0.0"),
            None,
            id="explicit-target-resolves-ambiguity",
        ),
        pytest.param(
            [("other_target", "1.0.0", "other")],
            [],
            {"target": _LegacyTarget("legacy")},
            {"plugin": "matrixp"},
            None,
            "legacy",
            None,
            None,
            id="plugin-missing-component-falls-back-to-legacy",
        ),
        pytest.param(
            [("other_target", "1.0.0", "other")],
            [],
            {},
            {"plugin": "matrixp"},
            None,
            None,
            None,
            "No target component found for plugin 'matrixp'",
            id="plugin-missing-component-without-legacy-raises",
        ),
        pytest.param(
            [
                ("matrix_ver", "1.0.0", "v1"),
                ("matrix_ver", "2.0.0", "v2"),
            ],
            [],
            {"target": _LegacyTarget("legacy")},
            {"target_version": "2.0.0"},
            None,
            "v2",
            ("matrix_ver", "2.0.0"),
            None,
            id="target-version-skips-legacy-and-selects-component",
        ),
        pytest.param(
            [("matrix_ver", "1.0.0", "v1")],
            [],
            {"target": _LegacyTarget("legacy")},
            {"target_version": "9.9.9"},
            None,
            None,
            None,
            "No target component found at version '9.9.9'",
            id="target-version-missing-raises-without-legacy-fallback",
        ),
        pytest.param(
            [
                ("matrix_alpha", "1.0.0", "alpha"),
                ("matrix_beta", "1.0.0", "beta"),
            ],
            [],
            {},
            {},
            None,
            None,
            None,
            "Ambiguous target component; pass --target. Available: "
            "['matrix_alpha', 'matrix_beta']",
            id="multiple-components-without-plugin-raise-ambiguous",
        ),
        pytest.param(
            [],
            [],
            {},
            {},
            None,
            None,
            None,
            None,
            id="no-target-component-and-no-legacy-returns-none",
        ),
    ],
)
def test_cli_target_resolution_precedence_matrix(
    targets: list[tuple[str, str, str]],
    script_ids: list[tuple[str, str]],
    namespace: dict[str, Any],
    args: dict[str, Any],
    config: dict[str, Any] | None,
    expected_marker: str | None,
    expected_ref: tuple[str, str] | None,
    error: str | None,
) -> None:
    registry = ComponentRegistry()
    for artifact_id, version, marker in targets:
        _register_target(registry, artifact_id, version=version, marker=marker)
    script_components = {("target", artifact_id, version) for artifact_id, version in script_ids}

    if error is not None:
        with pytest.raises(CliError, match=re.escape(error)):
            _resolve_cli_target(
                _args(**args),
                registry,
                namespace,
                script_components,
                config,
            )
        return

    target, resolved = _resolve_cli_target(
        _args(**args),
        registry,
        namespace,
        script_components,
        config,
    )
    if expected_marker is None:
        assert target is None
        assert resolved is None
        return
    if isinstance(target, dict):
        assert target["marker"] == expected_marker
        if config is not None:
            assert target["config"] == config
    else:
        assert isinstance(target, _LegacyTarget)
        assert target.marker == expected_marker
    if expected_ref is None:
        assert resolved is None
    else:
        assert resolved.artifact_id == expected_ref[0]
        assert resolved.version == expected_ref[1]
