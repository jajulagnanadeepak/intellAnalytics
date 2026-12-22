# Statistical Methods

Results are in [EXPERIMENT_ANALYSIS.md](EXPERIMENT_ANALYSIS.md) and [FORECASTING.md](FORECASTING.md). Code: `backend/app/analytics/statistics.py` and `backend/app/services/analytics/`.

## Principles

* **Users are the unit.** Users were randomised, not orders. Every test and resample works on users, because orders of one user are related.
* **Everyone assigned counts.** Users who never ordered stay in as zeros (intention to treat).
* **Fixed random seed.** The same data gives the same intervals. The seed and number of resamples are in `backend/app/core/config.py`.

## Experiment

| Question | Method | Why |
|---|---|---|
| Are the group sizes plausible? | Chi-square test against 50/50, alarm at p < 0.001 | A lopsided split means assignment is broken |
| Are the groups alike before launch? | Standardised mean difference, limit 0.1 | With 42,000 users, p-values flag differences too small to matter |
| Conversion | Two-proportion z-test, Newcombe interval | Yes/no outcome |
| Orders, revenue and margin per user | Welch t-test, bootstrap percentile interval | Skewed, mostly zero, unequal variances; the sample is large enough for the mean |
| Average order value, orders per buyer | Delta-method test on the ratio, user bootstrap | Numerator and denominator both vary by user |
| Independent check | Permutation test (2,000 re-draws of the assignment) | Needs no assumption about the distribution. Smallest possible p is 1/2,001 = 0.0005 |
| Six main metrics at once | Holm correction | Limits the chance of any false positive to 5% |
| Do chance imbalances matter? | Re-estimate after regressing out pre-launch orders, GMV, tenure and city | The effect should not move |

A result is called significant only if the Holm-adjusted p-value is below 0.05. Percentage lifts are left out when the control value is not clearly positive.
Effect sizes are Cohen's h for conversion and Cohen's d for the rest. The API also returns the smallest difference each test could detect with 80% power.

**Descriptive only.** Average order value and orders per buyer compare people who ordered. Who orders can depend on the offer, so these are not strictly causal.

**Store cost.** The offer does not change what a store costs per night. Effects on margin are therefore measured before store cost.

## Novelty

The weekly lift compares groups in the same week, so season and trend cancel. The denominator is always all assigned users, so the user mix cannot shift.
The trend is the slope of the log lift over eight weeks. Its interval comes from resampling whole users with all their weeks. The lift is called declining only if the interval lies below zero.

## Day orders of night customers

Night customers chose to order at night, so comparing them with others can mislead. Four comparisons are reported, from weak to strong:

1. All night customers against all others.
2. Change since before launch in both groups (difference in differences).
3. Customers with the same city and the same number of pre-launch orders (stratification).
4. The randomised offer against control.

The fourth is the only one free of selection. It measures the effect of the *offer*. It cannot give the effect of *becoming a night customer*, because the offer hardly changed how many people did.

## Forecast

* Four models: seasonal naive (baseline), 14-day moving average, Holt-Winters, Poisson regression.
* Training always ends before testing starts. Cut-offs: 28, 35, 42 and 49 days.
* The model with the lowest pooled WAPE on the network total is used. The same tests choose and score the model, so its error is slightly optimistic.
* Intervals are the 2.5% to 97.5% and 10% to 90% quantiles of the relative backtest errors. The errors overlap in time, so intervals are approximate.
* City forecasts are made separately and added up to the total.

## City ranking

The interval for the gap between the two worst cities resamples whole nights, the same nights for all cities.

## Limits

* Groups share stores and riders. If extra treatment orders slowed deliveries for control users, the measured lift would be slightly off. This cannot be checked with the data.
* The experiment lasted eight weeks. Long-run behaviour is unknown.
* Only free (INR 0) and full fee (INR 25) were tested. Scenarios in between assume a straight line.
* Customers signed up before the data starts, so true lifetime and first orders are not visible.
