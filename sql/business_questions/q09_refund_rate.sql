-- Q9. Refunded GMV as a percentage of GMV, night vs day, since launch.
-- Numerator: refund amount on orders placed in the period. Denominator: GMV of delivered orders in the period.
select
    case when is_night then 'night' else 'day' end as period,
    count(*) as orders,
    count(*) filter (where refund_count > 0) as refunded_orders,
    round(sum(gmv), 2) as gmv,
    round(sum(refund_amount), 2) as refunded_gmv,
    100.0 * sum(refund_amount) / sum(gmv) as refund_rate_pct
from analytics.fact_orders
where is_delivered and is_since_launch
group by is_night
order by period desc;
