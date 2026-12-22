"""Four-week night demand forecast with a baseline and time-based evaluation.

Every city gets its own model; the network total is the sum of the cities, so the two always agree.
"""
from __future__ import annotations

import warnings
from collections.abc import Callable
from typing import Any

import numpy as np
import pandas as pd
import statsmodels.api as sm
from statsmodels.tsa.holtwinters import ExponentialSmoothing

from app.core.cache import cached_analysis
from app.services.analytics.base import AnalyticsService

HORIZON = 28
SEASON = 7
ORIGINS = (28, 35, 42, 49)  # training days before each cut-off; the first leaves a full 4-week test
BASELINE = "seasonal_naive"
TOTAL = "All cities"


def seasonal_naive(y: np.ndarray, start_dow: int, h: int) -> np.ndarray:
    """Repeat the last observed week."""
    return np.resize(y[-SEASON:], h).astype(float)


def moving_average(y: np.ndarray, start_dow: int, h: int) -> np.ndarray:
    """Flat forecast at the mean of the last 14 days (two full weeks, so weekdays are balanced)."""
    return np.full(h, y[-2 * SEASON:].mean())


def exponential_smoothing(y: np.ndarray, start_dow: int, h: int) -> np.ndarray:
    """Holt-Winters with damped additive trend and additive weekly season."""
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")  # convergence chatter on short windows; accuracy is judged by the backtest
        fit = ExponentialSmoothing(y.astype(float), trend="add", damped_trend=True, seasonal="add", seasonal_periods=SEASON,
                                   initialization_method="estimated").fit()
    return np.clip(fit.forecast(h), 0, None)


def poisson_regression(y: np.ndarray, start_dow: int, h: int) -> np.ndarray:
    """Poisson regression on weekday and log(days since launch): growth that flattens out."""

    def design(t: np.ndarray) -> np.ndarray:
        dow = (start_dow + t) % SEASON
        return np.column_stack([np.ones(len(t)), np.log(t + 1), *[(dow == d).astype(float) for d in range(1, SEASON)]])

    n = len(y)
    fit = sm.GLM(y, design(np.arange(n)), family=sm.families.Poisson()).fit()
    return fit.predict(design(np.arange(n, n + h)))


MODELS: dict[str, tuple[str, Callable[[np.ndarray, int, int], np.ndarray]]] = {
    "seasonal_naive": ("Seasonal naive (repeat last week)", seasonal_naive),
    "moving_average": ("14-day moving average", moving_average),
    "exponential_smoothing": ("Holt-Winters exponential smoothing", exponential_smoothing),
    "poisson_regression": ("Poisson regression, weekday + log trend", poisson_regression),
}


def accuracy(actual: np.ndarray, predicted: np.ndarray) -> dict[str, float]:
    err = predicted - actual
    return {"mae": float(np.abs(err).mean()), "rmse": float(np.sqrt((err ** 2).mean())),
            "wape_pct": float(100 * np.abs(err).sum() / actual.sum()), "bias_pct": float(100 * err.sum() / actual.sum())}


class ForecastingService(AnalyticsService):
    """Daily delivered night orders by city."""

    @cached_analysis
    def daily(self) -> pd.DataFrame:
        """Date x city matrix of night orders, with explicit zeros for days without orders."""
        df = self.warehouse.df("""
            select d.date_day, c.city_name, count(o.order_id) as orders
            from analytics.dim_date d cross join analytics.dim_city c
            left join analytics.fact_orders o on o.date_key = d.date_key and o.city_id = c.city_id and o.is_night and o.is_delivered
            where d.is_since_launch and d.is_in_order_window group by 1, 2""")
        out = df.pivot(index="date_day", columns="city_name", values="orders").sort_index()
        out.index = pd.to_datetime(out.index)
        return out.astype(float)

    def _predict(self, train: pd.DataFrame, model: str, h: int) -> pd.DataFrame:
        fn = MODELS[model][1]
        dow = train.index[0].weekday()
        index = pd.date_range(train.index[-1] + pd.Timedelta(days=1), periods=h, freq="D")
        out = pd.DataFrame({c: fn(train[c].to_numpy(), dow, h) for c in train.columns}, index=index)
        out[TOTAL] = out.sum(axis=1)
        return out

    @cached_analysis
    def _backtest(self) -> dict[str, dict[int, pd.DataFrame]]:
        """Forecasts of every model from every cut-off, using only data before the cut-off."""
        y = self.daily()
        return {m: {o: self._predict(y.iloc[:o], m, min(HORIZON, len(y) - o)) for o in ORIGINS} for m in MODELS}

    @cached_analysis
    def evaluation(self) -> dict[str, Any]:
        """Holdout (train weeks 1-4, test weeks 5-8) and rolling-origin accuracy per model."""
        y = self.daily()
        y = y.assign(**{TOTAL: y.sum(axis=1)})
        bt = self._backtest()
        rows = []
        for m, (label, _) in MODELS.items():
            hold = bt[m][ORIGINS[0]]
            act = np.concatenate([y[TOTAL].loc[p.index].to_numpy() for p in bt[m].values()])
            pred = np.concatenate([p[TOTAL].to_numpy() for p in bt[m].values()])
            cities = [c for c in y.columns if c != TOTAL]
            rows.append({"model": m, "label": label, "is_baseline": m == BASELINE,
                         "holdout": accuracy(y[TOTAL].loc[hold.index].to_numpy(), hold[TOTAL].to_numpy()),
                         "rolling_origin": accuracy(act, pred),
                         "holdout_city_level": accuracy(y[cities].loc[hold.index].to_numpy().ravel(), hold[cities].to_numpy().ravel()),
                         "holdout_by_city": {c: accuracy(y[c].loc[hold.index].to_numpy(), hold[c].to_numpy()) for c in cities}})
        base = next(r for r in rows if r["is_baseline"])["rolling_origin"]["wape_pct"]
        for r in rows:
            r["wape_improvement_vs_baseline_pct"] = 100 * (1 - r["rolling_origin"]["wape_pct"] / base)
        best = min(rows, key=lambda r: r["rolling_origin"]["wape_pct"])
        return {
            "target": "delivered night orders per IST day", "training_days_available": len(y),
            "validation": {"type": "time-based, expanding window; no random split",
                           "holdout": {"train": [y.index[0], y.index[ORIGINS[0] - 1]], "test": [y.index[ORIGINS[0]], y.index[-1]]},
                           "origins": [{"train_days": o, "test_days": min(HORIZON, len(y) - o)} for o in ORIGINS]},
            "selection_rule": "lowest rolling-origin WAPE on the network total", "selected_model": best["model"], "models": rows,
            "noise_floor": {"poisson_mae": float(np.sqrt(2 / np.pi) * np.sqrt(y[TOTAL].iloc[ORIGINS[0]:].mean())),
                            "note": "Mean absolute error of a perfect forecast if daily orders were pure Poisson counts. A model near it has little left to gain."},
            "caveat": "The same four cut-offs choose the model and report its error, so the selected model's error is slightly optimistic.",
        }

    def _relative_errors(self, model: str, city: str) -> dict[int, np.ndarray]:
        y = self.daily()
        actual = y.sum(axis=1) if city == TOTAL else y[city]
        return {o: (actual.loc[p.index].to_numpy() / np.maximum(p[city].to_numpy(), 1e-9) - 1) for o, p in self._backtest()[model].items()}

    @cached_analysis
    def forecast(self, model: str | None = None) -> dict[str, Any]:
        """Next 28 days with 80% and 95% intervals taken from the model's own backtest errors."""
        ev = self.evaluation()
        model = model or ev["selected_model"]
        y = self.daily()
        pred = self._predict(y, model, HORIZON)
        actual = y.assign(**{TOTAL: y.sum(axis=1)})
        hold = self._backtest()[model][ORIGINS[0]]
        series = []
        for city in [TOTAL, *y.columns]:
            errs = self._relative_errors(model, city)
            pooled = np.concatenate(list(errs.values()))
            q = np.quantile(pooled, [0.025, 0.1, 0.9, 0.975])
            # Coverage check: intervals built without a cut-off's own errors, tested on that cut-off.
            hits = []
            for o, e in errs.items():
                lo, hi = np.quantile(np.concatenate([v for k, v in errs.items() if k != o]), [0.025, 0.975])
                hits.append((e >= lo) & (e <= hi))
            p = pred[city].to_numpy()
            bounds = np.clip(p[:, None] * (1 + q), 0, None)
            series.append({
                "city": city, "last_28_days_actual": actual[city].iloc[-28:].sum(), "forecast_28_days": p.sum(),
                "daily_interval_coverage_check_pct": 100 * float(np.concatenate(hits).mean()),
                "points": [{"date": d, "forecast": v, "low_80": b[1], "high_80": b[2], "low_95": b[0], "high_95": b[3]}
                           for d, v, b in zip(pred.index, p, bounds, strict=True)],
                "weekly": [{"week_ahead": i + 1, "start": pred.index[7 * i], "forecast": p[7 * i:7 * i + 7].sum()} for i in range(HORIZON // 7)],
                "history": [{"date": d, "actual": v} for d, v in actual[city].items()],
                "holdout": [{"date": d, "actual": a, "forecast": f} for d, a, f in
                            zip(hold.index, actual[city].loc[hold.index], hold[city], strict=True)],
            })
        return {"model": model, "model_label": MODELS[model][0], "horizon_days": HORIZON, "series": series,
                "interval_method": "Empirical: quantiles of the model's relative errors over all backtest cut-offs, applied to each daily forecast. "
                                   "They describe single days, not the 28-day total.",
                "assumptions": ["The free-delivery experiment keeps running with the same split.", "No new night stores, holidays or price changes.",
                                "Only 56 days of history exist, so monthly or festival effects cannot be learned."]}
