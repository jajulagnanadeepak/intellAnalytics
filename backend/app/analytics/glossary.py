"""Metric glossary: the single description of every KPI, used by the API, the assistant and the reports."""
from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any


@dataclass(frozen=True)
class Metric:
    key: str
    name: str
    unit: str  # count | inr | pct | minutes
    definition: str
    formula: str
    numerator: str
    denominator: str
    source: str
    finance: bool = False
    higher_is_better: bool | None = True


MART, NIGHTS = "analytics.mart_order_360", "analytics.fact_store_night_costs"
METRICS: tuple[Metric, ...] = (
    Metric("orders", "Delivered orders", "count", "Cleaned orders with status DELIVERED. Test orders, duplicates and cancelled orders are out; refunded orders stay in.",
           "count of delivered orders", "Delivered orders", "None", MART),
    Metric("gmv", "GMV", "inr", "Gross merchandise value: the basket value before discounts and refunds.", "sum of GMV", "GMV", "None", MART),
    Metric("net_gmv", "Net GMV", "inr", "GMV after refunds. A refund counts on the day of its order.", "GMV - refunds", "GMV - refunds", "None", MART),
    Metric("net_revenue", "Net revenue", "inr", "What Zippto keeps: its margin on goods plus delivery fees. The other 78% of GMV pays for the goods.",
           "22% x (GMV - discount) + delivery fee", "Net revenue", "None", MART, True),
    Metric("contribution_margin", "Contribution margin", "inr", "Net revenue after the costs of serving orders. Night store cost counts every open store-night, even without orders.",
           "net revenue - rider cost - packaging - night store cost", "Contribution margin", "None", f"{MART}, {NIGHTS}", True),
    Metric("margin_per_order", "Margin per order", "inr", "Average contribution margin of one delivered order.", "contribution margin / delivered orders",
           "Contribution margin", "Delivered orders", f"{MART}, {NIGHTS}", True),
    Metric("aov", "Average order value", "inr", "Average basket value before discounts.", "GMV / delivered orders", "GMV", "Delivered orders", MART),
    Metric("night_share", "Night order share", "pct", "Share of orders placed from 00:00 up to 04:00 IST.", "night orders / delivered orders", "Night orders", "Delivered orders", MART),
    Metric("repeat_rate", "Night repeat rate", "pct", "Share of night customers who placed two or more night orders in the selection.",
           "customers with 2+ night orders / customers with 1+ night order", "Customers with 2+ night orders", "Customers with 1+ night order", MART),
    Metric("on_time_pct", "On-time delivery", "pct", "Share of orders delivered within the promise. The promise is 15 minutes at night and 10 by day.",
           "orders on time / delivered orders", "Orders on time", "Delivered orders", MART),
    Metric("refund_rate", "Refund rate", "pct", "Refunded value as a share of GMV.", "refunds / GMV", "Refunds", "GMV", MART, False, False),
    Metric("discount_rate", "Discount rate", "pct", "Discounts as a share of GMV.", "discounts / GMV", "Discounts", "GMV", MART, False, None),
    Metric("avg_delivery_minutes", "Average delivery time", "minutes", "Mean minutes from order to delivery.", "sum of delivery minutes / delivered orders",
           "Delivery minutes", "Delivered orders", MART, False, False),
    Metric("store_cost", "Night store cost", "inr", "INR 2,300 for each night-enabled store and night since launch.", "store-nights x 2,300", "Night store cost", "None", NIGHTS, True, False),
    Metric("rider_cost", "Rider cost", "inr", "Cost per order by hour: INR 58 at 00-03, 42 at 04-05 and 22-23, 34 at 06-21.", "sum of the hourly rate over orders", "Rider cost", "None", MART, True, False),
    Metric("packaging_cost", "Packaging cost", "inr", "INR 7 per delivered order.", "7 x delivered orders", "Packaging cost", "None", MART, True, False),
)
BY_KEY = {m.key: m for m in METRICS}


def glossary(finance: bool) -> list[dict[str, Any]]:
    return [asdict(m) for m in METRICS if finance or not m.finance]
