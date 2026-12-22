-- Q4. Average GMV order value, night vs day, since launch.
-- Numerator: GMV (before discount and refunds). Denominator: delivered orders in the same period.
select
    case when is_night then 'night' else 'day' end as period,
    count(*) as orders,
    round(sum(gmv), 2) as gmv,
    sum(gmv) / count(*) as aov
from analytics.fact_orders
where is_delivered and is_since_launch
group by is_night
order by period desc;
