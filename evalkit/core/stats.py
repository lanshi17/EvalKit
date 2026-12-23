"""Deterministic paired statistics and multiple-comparison p-value adjustment."""

from __future__ import annotations

import math
import random
from collections.abc import Sequence
from typing import Any, Literal

from .errors import SchemaError

CorrectionMethod = Literal["holm", "bh", "none"]


def _finite_values(values: Sequence[float], *, label: str) -> list[float]:
    if isinstance(values, (str, bytes)) or not isinstance(values, Sequence):
        raise SchemaError(f"{label} must be a sequence of numbers")
    result: list[float] = []
    for value in values:
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise SchemaError(f"{label} values must be finite numbers")
        number = float(value)
        if not math.isfinite(number):
            raise SchemaError(f"{label} values must be finite numbers")
        result.append(number)
    return result


def _validate_probabilities(p_values: Sequence[float]) -> list[float]:
    values = _finite_values(p_values, label="p_values")
    for value in values:
        if value < 0.0 or value > 1.0:
            raise SchemaError("p_values must be within [0, 1]")
    return values


def holm(p_values: Sequence[float]) -> list[float]:
    """Holm-Bonferroni adjusted p-values, returned in input order."""
    values = _validate_probabilities(p_values)
    count = len(values)
    if count == 0:
        return []
    ordered = sorted(range(count), key=lambda index: (values[index], index))
    adjusted = [0.0] * count
    running = 0.0
    for rank, index in enumerate(ordered):
        candidate = (count - rank) * values[index]
        running = max(running, candidate)
        adjusted[index] = min(1.0, running)
    return adjusted


def benjamini_hochberg(p_values: Sequence[float]) -> list[float]:
    """Benjamini-Hochberg (BH) adjusted p-values, returned in input order."""
    values = _validate_probabilities(p_values)
    count = len(values)
    if count == 0:
        return []
    ordered = sorted(range(count), key=lambda index: (values[index], index), reverse=True)
    adjusted = [0.0] * count
    running = 1.0
    for rank, index in enumerate(ordered):
        order_statistic = count - rank
        candidate = values[index] * count / order_statistic
        running = min(running, candidate)
        adjusted[index] = min(1.0, running)
    return adjusted


def adjust_p_values(
    p_values: Sequence[float],
    *,
    method: CorrectionMethod | str = "holm",
) -> list[float]:
    """Adjust p-values with ``holm``, ``bh``, or ``none`` (identity)."""
    normalized = str(method).strip().lower()
    if normalized == "holm":
        return holm(p_values)
    if normalized in ("bh", "benjamini_hochberg", "fdr"):
        return benjamini_hochberg(p_values)
    if normalized in ("none", "raw", "identity"):
        return _validate_probabilities(p_values)
    raise SchemaError(f"Unknown p-value correction method: {method!r}")


def _betacf(a: float, b: float, x: float) -> float:
    """Continued fraction for the regularized incomplete beta function."""
    max_iterations = 200
    epsilon = 3.0e-14
    fp_min = 1.0e-300
    qab = a + b
    qap = a + 1.0
    qam = a - 1.0
    c = 1.0
    d = 1.0 - qab * x / qap
    if abs(d) < fp_min:
        d = fp_min
    d = 1.0 / d
    h = d
    for m in range(1, max_iterations + 1):
        m2 = 2 * m
        aa = m * (b - m) * x / ((qam + m2) * (a + m2))
        d = 1.0 + aa * d
        if abs(d) < fp_min:
            d = fp_min
        c = 1.0 + aa / c
        if abs(c) < fp_min:
            c = fp_min
        d = 1.0 / d
        h *= d * c
        aa = -(a + m) * (qab + m) * x / ((a + m2) * (qap + m2))
        d = 1.0 + aa * d
        if abs(d) < fp_min:
            d = fp_min
        c = 1.0 + aa / c
        if abs(c) < fp_min:
            c = fp_min
        d = 1.0 / d
        delta = d * c
        h *= delta
        if abs(delta - 1.0) < epsilon:
            break
    return h


def _regularized_incomplete_beta(a: float, b: float, x: float) -> float:
    if x <= 0.0:
        return 0.0
    if x >= 1.0:
        return 1.0
    log_term = (
        math.lgamma(a + b)
        - math.lgamma(a)
        - math.lgamma(b)
        + a * math.log(x)
        + b * math.log1p(-x)
    )
    term = math.exp(log_term)
    if x < (a + 1.0) / (a + b + 2.0):
        return term * _betacf(a, b, x) / a
    return 1.0 - term * _betacf(b, a, 1.0 - x) / b


def _student_t_two_sided_p(statistic: float, df: int) -> float:
    if df < 1:
        raise SchemaError("degrees of freedom must be positive")
    if not math.isfinite(statistic):
        return 0.0
    absolute = abs(statistic)
    if absolute == 0.0:
        return 1.0
    x = df / (df + absolute * absolute)
    p_value = _regularized_incomplete_beta(df / 2.0, 0.5, x)
    return min(1.0, max(0.0, p_value))


def _mean(values: Sequence[float]) -> float:
    return math.fsum(values) / len(values)


def _population_std(values: Sequence[float]) -> float:
    if len(values) <= 1:
        return 0.0
    mean = _mean(values)
    variance = math.fsum((value - mean) ** 2 for value in values) / len(values)
    return math.sqrt(variance)


def paired_t_test(diffs: Sequence[float]) -> dict[str, Any]:
    """Two-sided paired t-test summary over per-sample differences."""
    values = _finite_values(diffs, label="diffs")
    count = len(values)
    if count == 0:
        return {
            "method": "paired_t_two_sided",
            "n": 0,
            "mean_diff": None,
            "std": 0.0,
            "std_error": None,
            "t_stat": None,
            "df": 0,
            "p_value": None,
        }
    mean_diff = _mean(values)
    if count == 1:
        return {
            "method": "paired_t_two_sided",
            "n": 1,
            "mean_diff": mean_diff,
            "std": 0.0,
            "std_error": None,
            "t_stat": None,
            "df": 0,
            "p_value": None,
        }
    variance = math.fsum((value - mean_diff) ** 2 for value in values) / (count - 1)
    std = math.sqrt(variance)
    std_error = std / math.sqrt(count)
    if std_error == 0.0:
        if mean_diff == 0.0:
            t_stat: float | None = 0.0
            p_value: float | None = 1.0
        else:
            t_stat = None
            p_value = 0.0
    else:
        t_stat = mean_diff / std_error
        p_value = _student_t_two_sided_p(t_stat, count - 1)
    return {
        "method": "paired_t_two_sided",
        "n": count,
        "mean_diff": mean_diff,
        "std": std,
        "std_error": std_error,
        "t_stat": t_stat,
        "df": count - 1,
        "p_value": p_value,
    }


def _percentile(sorted_values: Sequence[float], quantile: float) -> float:
    if len(sorted_values) == 1:
        return sorted_values[0]
    position = (len(sorted_values) - 1) * quantile
    lower = math.floor(position)
    upper = math.ceil(position)
    if lower == upper:
        return sorted_values[lower]
    fraction = position - lower
    return (
        sorted_values[lower] * (1.0 - fraction)
        + sorted_values[upper] * fraction
    )


def paired_bootstrap(
    diffs: Sequence[float],
    *,
    confidence: float = 0.95,
    resamples: int = 2000,
    seed: int = 42,
) -> dict[str, Any]:
    """Deterministic paired bootstrap confidence interval and two-sided p-value."""
    values = _finite_values(diffs, label="diffs")
    if isinstance(confidence, bool) or not isinstance(confidence, (int, float)):
        raise SchemaError("confidence must be a number between 0 and 1")
    confidence_value = float(confidence)
    if not 0.0 < confidence_value < 1.0:
        raise SchemaError("confidence must be between 0 and 1")
    if isinstance(resamples, bool) or not isinstance(resamples, int) or resamples < 1:
        raise SchemaError("resamples must be a positive integer")
    if isinstance(seed, bool) or not isinstance(seed, int):
        raise SchemaError("seed must be an integer")
    count = len(values)
    if count == 0:
        return {
            "method": "paired_bootstrap",
            "n": 0,
            "mean_diff": None,
            "ci_low": None,
            "ci_high": None,
            "p_value": None,
            "resamples": resamples,
            "confidence": confidence_value,
            "seed": seed,
        }
    observed = _mean(values)
    centered = [value - observed for value in values]
    rng = random.Random(seed)
    means: list[float] = []
    for _ in range(resamples):
        total = 0.0
        for _ in range(count):
            total += values[rng.randrange(count)]
        means.append(total / count)
    means.sort()
    alpha = 1.0 - confidence_value
    ci_low = _percentile(means, alpha / 2.0)
    ci_high = _percentile(means, 1.0 - alpha / 2.0)
    extreme = 0
    tolerance = abs(observed)
    for _ in range(resamples):
        total = 0.0
        for _ in range(count):
            total += centered[rng.randrange(count)]
        if abs(total / count) >= tolerance:
            extreme += 1
    p_value = (extreme + 1.0) / (resamples + 1.0)
    return {
        "method": "paired_bootstrap",
        "n": count,
        "mean_diff": observed,
        "ci_low": ci_low,
        "ci_high": ci_high,
        "p_value": min(1.0, max(0.0, p_value)),
        "resamples": resamples,
        "confidence": confidence_value,
        "seed": seed,
    }


__all__ = [
    "CorrectionMethod",
    "adjust_p_values",
    "benjamini_hochberg",
    "holm",
    "paired_bootstrap",
    "paired_t_test",
]
