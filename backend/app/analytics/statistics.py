"""Statistical primitives for the experiment analysis. Pure NumPy/SciPy: no database, no I/O.

The unit of analysis is always the assigned user, because users were the unit of randomisation.
"""
from __future__ import annotations

from dataclasses import dataclass
from math import asin, sqrt

import numpy as np
from scipy import stats

_CHUNK = 200


@dataclass(frozen=True)
class Interval:
    low: float
    high: float

    def as_list(self) -> list[float]:
        return [float(self.low), float(self.high)]


def sample_ratio_mismatch(n_treat: int, n_control: int, expected_share: float = 0.5) -> dict:
    """Chi-square goodness-of-fit test of the group sizes against the planned split."""
    n = n_treat + n_control
    chi2, p = stats.chisquare([n_treat, n_control], [n * expected_share, n * (1 - expected_share)])
    return {"treatment": n_treat, "control": n_control, "treatment_share": n_treat / n, "chi2": float(chi2), "p_value": float(p),
            "threshold": 0.001, "mismatch_detected": bool(p < 0.001)}


def two_proportion_test(x_t: int, n_t: int, x_c: int, n_c: int, alpha: float = 0.05) -> dict:
    """Pooled two-proportion z-test; Newcombe interval for the difference, log interval for the ratio."""
    p_t, p_c = x_t / n_t, x_c / n_c
    pooled = (x_t + x_c) / (n_t + n_c)
    se = sqrt(pooled * (1 - pooled) * (1 / n_t + 1 / n_c))
    z = (p_t - p_c) / se if se else 0.0
    crit = stats.norm.ppf(1 - alpha / 2)
    lo_t, hi_t = _wilson(x_t, n_t, crit)
    lo_c, hi_c = _wilson(x_c, n_c, crit)
    d = p_t - p_c
    diff = Interval(d - sqrt((p_t - lo_t) ** 2 + (hi_c - p_c) ** 2), d + sqrt((hi_t - p_t) ** 2 + (p_c - lo_c) ** 2))
    se_log = sqrt((1 - p_t) / x_t + (1 - p_c) / x_c)
    ratio = p_t / p_c
    return {"treatment": p_t, "control": p_c, "difference": d, "difference_ci": diff.as_list(),
            "lift_pct": 100 * (ratio - 1),
            "lift_ci_pct": [100 * (ratio * np.exp(-crit * se_log) - 1), 100 * (ratio * np.exp(crit * se_log) - 1)],
            "z": float(z), "p_value": float(2 * stats.norm.sf(abs(z))), "cohens_h": 2 * asin(sqrt(p_t)) - 2 * asin(sqrt(p_c))}


def _wilson(x: int, n: int, z: float) -> tuple[float, float]:
    p = x / n
    centre = (p + z * z / (2 * n)) / (1 + z * z / n)
    half = z * sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / (1 + z * z / n)
    return centre - half, centre + half


def welch_test(a: np.ndarray, b: np.ndarray) -> float:
    """Two-sided Welch t-test p-value (unequal variances)."""
    return float(stats.ttest_ind(a, b, equal_var=False).pvalue)


def cohens_d(a: np.ndarray, b: np.ndarray) -> float:
    """Standardised mean difference with the pooled standard deviation."""
    na, nb = len(a), len(b)
    s = sqrt(((na - 1) * np.var(a, ddof=1) + (nb - 1) * np.var(b, ddof=1)) / (na + nb - 2))
    return float((np.mean(a) - np.mean(b)) / s) if s else 0.0


def bootstrap_means(x: np.ndarray, reps: int, rng: np.random.Generator) -> np.ndarray:
    """Bootstrap column means of a (users x metrics) matrix, resampling users with replacement.

    Whole rows are resampled, so all metrics and weeks of a user stay together. Returns (reps x metrics).
    """
    x = np.asarray(x, dtype=np.float64)
    n = x.shape[0]
    out = np.empty((reps, x.shape[1]))
    for start in range(0, reps, _CHUNK):
        k = min(_CHUNK, reps - start)
        idx = rng.integers(0, n, size=(k, n))
        idx += np.arange(k)[:, None] * n
        weights = np.bincount(idx.ravel(), minlength=k * n).reshape(k, n).astype(np.float64)
        out[start:start + k] = weights @ x / n
    return out


def percentile_ci(samples: np.ndarray, alpha: float = 0.05) -> Interval:
    s = samples[np.isfinite(samples)]
    return Interval(float(np.quantile(s, alpha / 2)), float(np.quantile(s, 1 - alpha / 2)))


def permutation_pvalues(x: np.ndarray, treated: np.ndarray, reps: int, rng: np.random.Generator) -> np.ndarray:
    """Randomisation inference for the difference in means of every column of ``x``.

    Re-draws the assignment (group sizes fixed) under the sharp null of no effect for any user. The
    p-value uses (1 + extreme) / (1 + reps), so it can never be reported as zero.
    """
    x = np.asarray(x, dtype=np.float64)
    treated = np.asarray(treated, dtype=bool)
    n, n_t = len(treated), int(treated.sum())
    total = x.sum(axis=0)

    def diff(sum_t: np.ndarray) -> np.ndarray:
        return sum_t / n_t - (total - sum_t) / (n - n_t)

    observed = np.abs(diff(x[treated].sum(axis=0)))
    extreme = np.zeros(x.shape[1])
    base = treated.astype(np.float64)
    for start in range(0, reps, _CHUNK):
        k = min(_CHUNK, reps - start)
        labels = rng.permuted(np.broadcast_to(base, (k, n)), axis=1)
        extreme += (np.abs(diff(labels @ x)) >= observed - 1e-12).sum(axis=0)
    return (1 + extreme) / (1 + reps)


def holm_adjust(p_values: list[float]) -> list[float]:
    """Holm step-down adjusted p-values (controls the family-wise error rate)."""
    p = np.asarray(p_values, dtype=float)
    order = np.argsort(p)
    adjusted = np.empty_like(p)
    running = 0.0
    for rank, i in enumerate(order):
        running = max(running, min(1.0, (len(p) - rank) * p[i]))
        adjusted[i] = running
    return adjusted.tolist()


def ratio_delta(num_t: np.ndarray, den_t: np.ndarray, num_c: np.ndarray, den_c: np.ndarray) -> dict:
    """Difference of two user-clustered ratios (such as AOV) with a delta-method p-value."""

    def ratio_var(num: np.ndarray, den: np.ndarray) -> tuple[float, float]:
        r = num.sum() / den.sum()
        resid = num - r * den
        return r, float(np.var(resid, ddof=1) / (len(num) * np.mean(den) ** 2))

    r_t, v_t = ratio_var(num_t, den_t)
    r_c, v_c = ratio_var(num_c, den_c)
    se = sqrt(v_t + v_c)
    z = (r_t - r_c) / se
    return {"treatment": float(r_t), "control": float(r_c), "difference": float(r_t - r_c), "se": se, "p_value": float(2 * stats.norm.sf(abs(z)))}


def covariate_adjust(y: np.ndarray, x: np.ndarray) -> tuple[np.ndarray, float]:
    """Remove the part of ``y`` predicted linearly by pre-experiment covariates. Returns (adjusted y, R squared).

    Only variables fixed before assignment may be passed, otherwise part of the effect would be removed.
    """
    centred = x - x.mean(axis=0)
    beta, *_ = np.linalg.lstsq(centred, y - y.mean(), rcond=None)
    fitted = centred @ beta
    var = float(np.var(y))
    return y - fitted, float(np.var(fitted) / var) if var else 0.0


def minimum_detectable_effect(a: np.ndarray, b: np.ndarray, alpha: float = 0.05, power: float = 0.8) -> float:
    """Smallest absolute difference in means detectable at the given power with these samples."""
    se = sqrt(np.var(a, ddof=1) / len(a) + np.var(b, ddof=1) / len(b))
    return float((stats.norm.ppf(1 - alpha / 2) + stats.norm.ppf(power)) * se)
