"""Contract tests for the 1.2.4 follow-up feedback items."""

from __future__ import annotations

import warnings

import pytest

from evalkit import (
    ComponentRegistry,
    register_builtin_target_test,
    register_components,
)


def test_register_components_warns_once_for_manual_builtin_registration() -> None:
    registry = ComponentRegistry()
    register_builtin_target_test(registry)

    with pytest.warns(DeprecationWarning, match="redundant"):
        records = register_components(registry)

    assert [record.ref.artifact_id for record in records] == ["target_predict"]
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        register_components(registry)
    assert caught == []


def test_register_components_skips_warning_for_clean_or_opt_out_registration() -> None:
    clean_registry = ComponentRegistry()
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        register_components(clean_registry)
    assert caught == []

    opt_out_registry = ComponentRegistry()
    register_builtin_target_test(opt_out_registry)
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        records = register_components(opt_out_registry, include_builtin=False)
    assert caught == []
    assert records == []


def test_register_components_repeated_default_call_stays_silent() -> None:
    registry = ComponentRegistry()
    register_components(registry)
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        register_components(registry)
    assert caught == []
