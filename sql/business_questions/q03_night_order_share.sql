-- Q3. Percentage of orders since launch that are night orders.
-- Numerator: delivered night orders since launch. Denominator: all delivered orders since launch.
select
    count(*) filter (where is_night) as night_orders,
    count(*) as all_orders,
    100.0 * count(*) filter (where is_night) / count(*) as night_share_pct
from analytics.fact_orders
where is_delivered and is_since_launch;
