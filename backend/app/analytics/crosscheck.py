"""Independent recalculation of the 12 answers in pandas.

It reads the cleaned parquet files and the raw CSV directly and shares no code, table or view with the SQL
answers (which read the dbt star schema). Agreement therefore checks the modelling as well as the queries.
"""
from __future__ import annotations

from typing import Any

import pandas as pd

from app.core.config import Settings


def compute(settings: Settings) -> dict[int, dict[str, float | str]]:
    """Return {question id: {name: value}}, using only pandas."""
    d = settings.cleaned_dir
    cols = ["order_id", "customer_id", "store_id", "city", "status", "created_at_ist", "gmv", "discount", "delivery_fee", "promised_minutes", "delivered_minutes"]
    o = pd.read_parquet(d / "orders.parquet", columns=cols)
    refunds = pd.read_parquet(d / "order_refunds.parquet", columns=["order_id", "refund_amount"]).groupby("order_id")["refund_amount"].sum()
    stores = pd.read_parquet(d / "stores.parquet")
    groups = pd.read_parquet(d / "experiment_assignments.parquet", columns=["customer_id", "experiment_group"])
    sheet = pd.read_parquet(d / "cost_sheet.parquet").iloc[0]
    rider = pd.read_parquet(d / "rider_cost_by_hour.parquet").set_index("hour")["rider_cost_per_order"]
    raw = pd.read_csv(settings.raw_dataset_dir / "orders.csv", usecols=["order_id", "created_at", "is_test"], dtype=str)

    o = o[o["status"] == "DELIVERED"]
    out: dict[int, dict[str, Any]] = {1: {"delivered_orders": len(o)}}
    launch = settings.launch_ts_ist.replace(tzinfo=None)
    o = o[o["created_at_ist"] >= launch].copy()
    hour = o["created_at_ist"].dt.hour
    o["night"] = hour < settings.night_end_hour_ist
    o["refund"] = o["order_id"].map(refunds).fillna(0.0).astype(float)
    n, dy = o[o["night"]], o[~o["night"]]

    net = (o["gmv"] - o["refund"]).groupby(o["city"].astype(str)).sum().sort_values(ascending=False)
    out[2] = {f"rank_{i + 1}": c for i, c in enumerate(net.index)} | {c: float(v) for c, v in net.items()}
    out[3] = {"night_share_pct": 100 * len(n) / len(o)}
    out[4] = {"night": n["gmv"].mean(), "day": dy["gmv"].mean()}
    out[5] = {k: 100 * (x["delivered_minutes"] <= x["promised_minutes"]).astype(float).mean() for k, x in (("night", n), ("day", dy))}

    gm, pack, store_cost = (float(sheet[c]) for c in ("gross_margin_on_goods", "packaging_cost_per_order", "night_store_cost_per_store_per_night_inr"))
    o["vm"] = gm * (o["gmv"] - o["discount"]) + o["delivery_fee"] - hour.map(rider).astype(float) - pack
    nights = (o["created_at_ist"].max().normalize() - pd.Timestamp(launch)).days + 1  # calendar, not nights with orders
    night_stores = stores[stores["night_enabled"].astype(bool)].groupby("city")["store_id"].nunique()
    n, dy = o[o["night"]], o[~o["night"]]
    out[6] = {"night": (n["vm"].sum() - night_stores.sum() * nights * store_cost) / len(n), "day": dy["vm"].mean()}
    by_city = ((n.groupby("city")["vm"].sum() - night_stores * nights * store_cost) / n.groupby("city").size()).sort_values()
    out[7] = {"worst_city": str(by_city.index[0]), "margin": float(by_city.iloc[0])}

    per = n.groupby("customer_id").size()
    out[8] = {"repeat_rate_pct": 100 * float((per >= 2).mean()), "night_customers": len(per)}
    out[9] = {k: 100 * x["refund"].sum() / x["gmv"].sum() for k, x in (("night", n), ("day", dy))}
    real = raw[raw["is_test"].str.lower() != "true"]
    out[10] = {"duplicate_rows": int(real["order_id"].duplicated().sum())}
    out[11] = {"utc_rows": int(raw["created_at"].str.endswith("Z").sum())}
    users = groups.assign(k=groups["customer_id"].map(per).fillna(0).astype(float)).groupby("experiment_group")["k"].mean()
    out[12] = {"free_delivery": float(users["free_delivery"]), "control": float(users["control"]),
               "lift_pct": 100 * float(users["free_delivery"] / users["control"] - 1)}
    return {q: {k: v if isinstance(v, str) else float(v) for k, v in vals.items()} for q, vals in out.items()}
