"""Statistical primitives against published formulas, SciPy/statsmodels and simulated data."""
from __future__ import annotations

import numpy as np
import pytest
from statsmodels.stats.multitest import multipletests
from statsmodels.stats.proportion import confint_proportions_2indep, proportions_ztest

from app.analytics import statistics as st


def test_two_proportion_test_matches_statsmodels() -> None:
    r = st.two_proportion_test(520, 4000, 450, 4100)
    z, p = proportions_ztest([520, 450], [4000, 4100])
    low, high = confint_proportions_2indep(520, 4000, 450, 4100, method="newcomb")
    assert r["z"] == pytest.approx(z) and r["p_value"] == pytest.approx(p)
    assert r["difference_ci"] == pytest.approx([low, high], abs=1e-6)
    assert r["lift_ci_pct"][0] < r["lift_pct"] < r["lift_ci_pct"][1]


def test_sample_ratio_mismatch() -> None:
    assert not st.sample_ratio_mismatch(21_098, 20_902)["mismatch_detected"]
    assert st.sample_ratio_mismatch(22_000, 20_000)["mismatch_detected"]


def test_holm_matches_statsmodels() -> None:
    p = [0.01, 0.04, 0.03, 0.005, 0.8]
    assert st.holm_adjust(p) == pytest.approx(multipletests(p, method="holm")[1].tolist())


def test_bootstrap_standard_error_matches_theory() -> None:
    rng = np.random.default_rng(1)
    x = rng.poisson(0.7, size=(3000, 1)).astype(float)
    b = st.bootstrap_means(x, 2000, rng)
    assert b.mean() == pytest.approx(x.mean(), abs=0.003)
    assert b.std() == pytest.approx(x.std() / np.sqrt(3000), rel=0.08)


def test_bootstrap_interval_covers_the_truth_about_95_percent() -> None:
    rng = np.random.default_rng(2)
    hits = 0
    for _ in range(300):
        a, b = rng.poisson(0.8, (400, 1)), rng.poisson(0.6, (400, 1))
        ci = st.percentile_ci(st.bootstrap_means(a, 400, rng)[:, 0] - st.bootstrap_means(b, 400, rng)[:, 0])
        hits += ci.low <= 0.2 <= ci.high
    assert 0.90 <= hits / 300 <= 0.985


def test_bootstrap_keeps_users_whole() -> None:
    x = np.random.default_rng(3).poisson(1, size=(500, 1)).astype(float)
    b = st.bootstrap_means(np.hstack([x, 2 * x]), 100, np.random.default_rng(4))
    assert np.allclose(b[:, 1], 2 * b[:, 0])


def test_permutation_detects_effect_and_respects_null() -> None:
    rng = np.random.default_rng(5)
    treated = rng.random(2000) < 0.5
    y = np.column_stack([rng.normal(size=2000) + 0.5 * treated, rng.normal(size=2000)])
    p = st.permutation_pvalues(y, treated, 500, rng)
    assert p[0] == pytest.approx(1 / 501) and p[1] > 0.01


def test_ratio_uses_users_not_orders() -> None:
    num, den = np.array([100.0, 0, 600]), np.array([1.0, 0, 2])
    r = st.ratio_delta(num, den, num, den)
    assert r["treatment"] == pytest.approx(700 / 3) and r["difference"] == 0 and r["p_value"] == pytest.approx(1)


def test_covariate_adjustment_reduces_noise_without_bias() -> None:
    rng = np.random.default_rng(6)
    x, t = rng.normal(size=(5000, 1)), rng.random(5000) < 0.5
    y = 2 * x[:, 0] + 0.3 * t + rng.normal(size=5000)
    adj, r2 = st.covariate_adjust(y, x)
    assert r2 > 0.7 and adj.var() < y.var() / 3
    assert adj[t].mean() - adj[~t].mean() == pytest.approx(0.3, abs=0.09)
