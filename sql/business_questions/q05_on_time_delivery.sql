-- Q5. On-time delivery percentage, night vs day, since launch.
-- Numerator: orders with delivered_minutes <= promised_minutes. Denominator: delivered orders.
select
    case when is_night then 'night' else 'day' end as period,
    min(promised_minutes) as promised_minutes,
    count(*) as orders,
    count(*) filter (where delivered_minutes <= promised_minutes) as on_time_orders,
    100.0 * count(*) filter (where delivered_minutes <= promised_minutes) / count(*) as on_time_pct,
    avg(delivered_minutes) as avg_delivered_minutes,
    -- Same yardstick for both periods: the promise differs (15 minutes at night, 10 by day).
    100.0 * count(*) filter (where delivered_minutes <= 10) / count(*) as within_10_min_pct
from analytics.fact_orders
where is_delivered and is_since_launch
group by is_night
order by period desc;
