# Business Metric Definitions

These definitions apply to every query, service, endpoint and document. The source is `questions.md` and `cost_sheet.json` in the dataset.

## Shared rules

| Term | Definition |
|---|---|
| Night | Order placed from 00:00:00 to 03:59:59 IST. An order at exactly 04:00:00 is a day order. |
| Day | Every other hour. |
| Since launch | Order placed on or after 28 September 2026, 00:00:00 IST (weeks 9 to 16, 56 nights). |
| Delivered order | Cleaned order with status DELIVERED. Refunded orders stay in: they were delivered. Cancelled orders are out. |
| Refund | Separate row linked to its order. It counts in the period of the **order**, not at the refund time six hours later. |
| Assigned user | Customer with an experiment group, whether or not they ordered (42,000). |
| Store-night | One night-enabled store on one night since launch, with or without orders (16 x 56 = 896). |

## The 12 questions

All use delivered orders since launch unless stated.

| # | Metric | Numerator | Denominator |
|---|---|---|---|
| 1 | Delivered orders, all 16 weeks | Delivered orders | None (count) |
| 2 | Net GMV by city | GMV - refunds | None (total) |
| 3 | Night share | Night orders | All orders |
| 4 | Average order value | GMV before discounts and refunds | Orders in the period |
| 5 | On-time % | Orders with delivered minutes <= promised minutes | Orders in the period |
| 6 | Contribution margin per order | Net revenue - rider - packaging - night store cost of all store-nights | Orders in the period |
| 7 | Contribution margin per night order by city | As 6, with the city's own store-nights | Night orders of the city |
| 8 | Night repeat rate | Customers with 2+ night orders | Customers with 1+ night order |
| 9 | Refund rate | Refund amount on the period's orders | GMV of the period's orders |
| 10 | Duplicate rows removed | Surplus raw rows with the same order id, after test orders are removed | None (count) |
| 11 | UTC rows | Raw rows whose timestamp ends in `Z` | None (count); all raw rows for the share |
| 12 | Night orders per assigned user | Night orders of the group | **All** assigned users of the group |

Notes:

* **Question 5.** The promise is 15 minutes at night and 10 by day, so the two rates are not measured against the same target.
* **Question 10.** 3,685 excludes 17 repeated test rows. Including them gives 3,702.

## Unit economics

| Metric | Numerator | Denominator |
|---|---|---|
| Net revenue | 22% x (GMV - discount) + delivery fee | None (total) |
| Margin before store cost | Net revenue - rider cost - packaging | Orders, when per order |
| Contribution margin | Margin before store cost - night store cost | Orders, when per order |
| Margin % of GMV | Contribution margin | GMV |
| Margin % of net revenue | Contribution margin | Net revenue |
| Break-even orders per store-night | Store cost per store-night | Margin before store cost per order |

## Experiment

| Metric | Numerator | Denominator |
|---|---|---|
| Conversion | Users with 1+ night order | Assigned users |
| Night orders, net revenue or margin per user | Sum over the group | Assigned users |
| Orders per night customer | Night orders | Users with 1+ night order (descriptive only) |
| Night average order value | Night GMV | Night orders (descriptive only) |
| Lift | Treatment value - control value | Control value |

## Customers

| Metric | Numerator | Denominator |
|---|---|---|
| Segments (night only, day and night, day only, none) | Customers in the segment, orders since launch | 42,000 customers |
| Night customers who also order by day | Night customers with 1+ day order | Customers with 1+ night order |
| Cohort retention, week k | Cohort customers ordering in the k-th week after their first | All customers of the cohort. Weeks after the data ends are left out, not counted as zero. |
| New or returning night customer | New: first week with a night order. Returning: night order in an earlier week. | Night customers of the week |
| Lifetime activity | Orders, net GMV, active days in the 16 weeks | Customers with 1+ delivered order |

## Forecast

| Metric | Numerator | Denominator |
|---|---|---|
| MAE | Sum of absolute errors | Forecast days |
| RMSE | Square root of the mean squared error | Forecast days |
| WAPE | Sum of absolute errors | Sum of actual orders |
| Bias | Sum of (forecast - actual) | Sum of actual orders |
