"""What-if engine for the night business.

    orders  = night customers x [(1 - r) + r x k] x (1 + demand change) x fee response
    margin  = orders x [gm x AOV x (1 - discount rate) + (25 - subsidy) - rider - packaging] - store-nights x store cost

r = repeat rate, k = average night orders of repeat customers. With no inputs the formula returns the observed
result exactly. Everything the user changes, and k, the 25 INR fee and the fee response, is an assumption.
"""
from __future__ import annotations

from typing import Any

from app.core.cache import cached_analysis
from app.core.exceptions import NotFoundError
from app.schemas.analytics import ScenarioInputs
from app.services.analytics.base import AnalyticsService
from app.services.analytics.experiment import ExperimentAnalysisService

LIST_FEE = 25.0  # night delivery fee charged to the control group


def project(b: dict[str, Any], s: dict[str, float]) -> dict[str, float]:
    """Pure arithmetic: observed baseline ``b`` + scenario levers ``s`` -> margin and break-even points."""
    orders = (b["night_customers"] * ((1 - s["repeat_rate"]) + s["repeat_rate"] * b["orders_per_repeat_customer"])
              * (1 + s["demand_change"]) * s["fee_response_factor"])
    fee = LIST_FEE - s["subsidy"]
    goods = b["gross_margin"] * b["aov"] * (1 - s["discount_rate"])
    unit = goods + fee - s["rider_cost"] - s["packaging_cost"]
    store_total = b["store_nights"] * s["store_cost"]
    total = orders * unit - store_total
    per_night = orders / b["store_nights"]
    store_per_order = store_total / orders if orders else None
    out = {"orders": orders, "orders_per_store_night": per_night, "net_revenue": orders * (goods + fee), "rider_cost": orders * s["rider_cost"],
           "packaging_cost": orders * s["packaging_cost"], "night_store_cost": store_total, "variable_margin_per_order": unit,
           "contribution_margin": total, "contribution_margin_per_order": total / orders if orders else None}
    out["break_even"] = _break_even(b, s, unit, per_night, store_per_order)
    return out


def _break_even(b: dict[str, Any], s: dict[str, float], unit: float, per_night: float, store_per_order: float | None) -> dict[str, Any]:
    """Value of each lever that alone brings the margin to zero; ``None`` when no value can."""
    need = s["store_cost"] / unit if unit > 0 else None
    out: dict[str, Any] = {"orders_per_store_night": need, "demand_change_needed_pct": 100 * (need / per_night - 1) if need and per_night else None}
    if store_per_order is None:
        return out
    fixed = store_per_order + s["rider_cost"] + s["packaging_cost"]
    goods = b["gross_margin"] * b["aov"] * (1 - s["discount_rate"])
    fee = fixed - goods
    out["average_delivery_fee"] = max(fee, 0.0)
    out["reachable_within_list_fee"] = fee <= LIST_FEE
    out["average_order_value"] = max(0.0, fixed - (LIST_FEE - s["subsidy"])) / (b["gross_margin"] * (1 - s["discount_rate"])) if s["discount_rate"] < 1 else None
    out["store_cost_per_store_night"] = max(unit * per_night, 0.0)
    rider = s["rider_cost"] + unit - store_per_order
    out["rider_cost_per_order"] = rider if rider >= 0 else None
    return out


class ScenarioSimulationService(AnalyticsService):
    """Night delivery only, over the same 8 weeks that were observed."""

    @cached_analysis
    def baseline(self, city: str | None = None) -> dict[str, Any]:
        """Observed values the scenarios start from."""
        cities = [r["city_name"] for r in self.warehouse.records("select city_name from analytics.dim_city order by 1")]
        if city is not None and city not in cities:
            raise NotFoundError(f"Unknown city '{city}'", details={"allowed": cities})
        p = [city, city]
        flt = "(?::varchar is null or c.city_name = ?::varchar)"
        o = self.warehouse.one(f"""
            select count(*) as orders, sum(f.gmv) / count(*) as aov, sum(f.discount) / sum(f.gmv) as discount_rate,
                   sum(f.delivery_fee) / count(*) as average_fee, sum(f.rider_cost) / count(*) as rider_cost,
                   sum(f.packaging_cost) / count(*) as packaging_cost, sum(f.goods_margin_before_discount) / sum(f.gmv) as gross_margin,
                   sum(f.variable_margin) as variable_margin
            from analytics.fact_order_contribution f join analytics.dim_city c using (city_id)
            where f.is_night and f.is_since_launch and {flt}""", p)
        k = self.warehouse.one(f"""
            with n as (select f.customer_id, count(*) as k from analytics.fact_order_contribution f join analytics.dim_city c using (city_id)
                       where f.is_night and f.is_since_launch and {flt} group by 1)
            select count(*) as night_customers, avg((k >= 2)::int) as repeat_rate, avg(k) filter (where k >= 2) as orders_per_repeat_customer from n""", p)
        s = self.warehouse.one(f"""
            select count(*) as store_nights, sum(n.night_store_cost) / count(*) as store_cost, count(distinct n.night_date) as nights
            from analytics.fact_store_night_costs n join analytics.dim_city c using (city_id) where {flt}""", p)
        a = self.warehouse.one(f"""
            select avg((a.experiment_group = 'free_delivery')::int) as treated_user_share
            from analytics.fact_experiment_assignments a join analytics.dim_city c using (city_id) where {flt}""", p)
        margin = o.pop("variable_margin") - s["store_nights"] * s["store_cost"]
        return {"city": city or "All cities", **o, **k, **s, **a, "average_subsidy": LIST_FEE - o["average_fee"],
                "contribution_margin": margin, "contribution_margin_per_order": margin / o["orders"]}

    @cached_analysis
    def fee_lifts(self) -> dict[str, float]:
        """Order lift of free delivery (network-wide): the whole period, and the second half after the novelty faded."""
        t = ExperimentAnalysisService(self.warehouse)
        full = next(r for r in t.treatment_effects()["results"] if r["key"] == "orders_per_user")["lift_pct"]
        return {"none": 0.0, "full_period": full / 100, "late_period": t.novelty()["trend"]["lift_weeks_5_8_pct"] / 100}

    def simulate(self, inputs: ScenarioInputs) -> dict[str, Any]:
        b = self.baseline(inputs.city)
        lift = self.fee_lifts()[inputs.fee_response] if inputs.fee_response != "none" else 0.0
        subsidy = b["average_subsidy"] if inputs.delivery_fee_subsidy_inr is None else inputs.delivery_fee_subsidy_inr
        # Linear between the two tested points: 0 INR subsidy (control) and 25 INR (free delivery).
        factor = 1.0 if inputs.delivery_fee_subsidy_inr is None else (1 + lift * subsidy / LIST_FEE) / (1 + lift * b["treated_user_share"])
        levers = {
            "subsidy": subsidy, "fee_response_factor": factor, "demand_change": inputs.night_demand_change_pct / 100,
            "rider_cost": b["rider_cost"] * (1 + inputs.rider_cost_change_pct / 100),
            "packaging_cost": b["packaging_cost"] * (1 + inputs.packaging_cost_change_pct / 100),
            "store_cost": b["store_cost"] * (1 + inputs.store_cost_change_pct / 100),
            "discount_rate": b["discount_rate"] if inputs.discount_rate_pct is None else inputs.discount_rate_pct / 100,
            "repeat_rate": b["repeat_rate"] if inputs.repeat_rate_pct is None else inputs.repeat_rate_pct / 100,
        }
        result = project(b, levers)
        changed = sorted(k for k in inputs.model_fields_set if k not in ("city", "fee_response"))
        assumptions = [
            "Projection covers the same 8 weeks and store-nights as the observed data; it is not a forecast of a future period.",
            f"Repeat customers keep placing {b['orders_per_repeat_customer']:.2f} night orders each on average.",
            "Average order value stays at the observed level. Discount and cost changes do not affect demand.",
            "Refunds are left out, as in the cost-sheet definition of contribution margin.",
        ]
        if inputs.delivery_fee_subsidy_inr is not None:
            assumptions.append("Orders do not react to the delivery fee." if inputs.fee_response == "none" else
                               f"Free delivery raises orders by {100 * lift:.1f}% (experiment, {inputs.fee_response.replace('_', ' ')}), in proportion for partial subsidies. "
                               "Partial subsidies were never tested.")
        return {"observed": b, "assumed": levers, "changed_inputs": changed, "projected": result,
                "change_in_contribution_margin": result["contribution_margin"] - b["contribution_margin"],
                "margin_positive": result["contribution_margin"] > 0, "assumptions": assumptions}
