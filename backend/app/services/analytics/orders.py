"""Order-level KPIs and the SQL runner for the 12 business questions."""
from __future__ import annotations

from pathlib import Path
from typing import Any

from app.core.cache import cached_analysis
from app.core.exceptions import NotFoundError
from app.services.analytics.base import AnalyticsService

_PERIOD_SQL = """
select {dims},
       count(*) as orders,
       sum(o.gmv) as gmv,
       sum(o.refund_amount) as refunds,
       sum(o.gmv) - sum(o.refund_amount) as net_gmv,
       sum(o.gmv) / count(*) as aov,
       100.0 * count(*) filter (where o.on_time) / count(*) as on_time_pct,
       100.0 * sum(o.refund_amount) / sum(o.gmv) as refund_rate_pct,
       100.0 * sum(o.discount) / sum(o.gmv) as discount_rate_pct
from analytics.fact_orders o
join analytics.dim_city c using (city_id)
join analytics.dim_date d using (date_key)
where o.is_delivered {where}
group by {group}
order by {group}
"""

_DIMS = {
    "period": ("case when o.is_night then 'night' else 'day' end as period", "o.is_night"),
    "city": ("c.city_name as city, case when o.is_night then 'night' else 'day' end as period", "c.city_name, o.is_night"),
    "week": ("d.study_week, d.is_since_launch, case when o.is_night then 'night' else 'day' end as period",
             "d.study_week, d.is_since_launch, o.is_night"),
    "hour": ("hour(o.created_at_ist) as hour_ist, o.is_night", "hour(o.created_at_ist), o.is_night"),
}


class OrderAnalyticsService(AnalyticsService):
    """Delivered-order KPIs. Denominator everywhere: delivered orders after cleaning."""

    def question_sql_path(self, question_id: int) -> Path:
        matches = sorted((Path(self.settings.sql_dir) / "business_questions").glob(f"q{question_id:02d}_*.sql"))
        if len(matches) != 1:
            raise NotFoundError(f"No SQL file for business question {question_id}")
        return matches[0]

    def question_sql(self, question_id: int) -> str:
        return self.question_sql_path(question_id).read_text(encoding="utf-8").strip()

    @cached_analysis
    def question_rows(self, question_id: int) -> list[dict[str, Any]]:
        """Execute the SQL file of one question, exactly as published."""
        return self.warehouse.records(self.question_sql(question_id))

    @cached_analysis
    def breakdown(self, dimension: str = "period", since_launch: bool = True) -> list[dict[str, Any]]:
        if dimension not in _DIMS:
            raise NotFoundError(f"Unknown dimension '{dimension}'", details={"allowed": sorted(_DIMS)})
        dims, group = _DIMS[dimension]
        return self.warehouse.records(_PERIOD_SQL.format(dims=dims, group=group, where="and o.is_since_launch" if since_launch else ""))
