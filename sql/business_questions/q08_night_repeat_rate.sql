-- Q8. Night repeat rate since launch.
-- Numerator: customers with 2+ delivered night orders. Denominator: customers with 1+ delivered night order.
with customer_nights as (
    select customer_id, count(*) as night_orders
    from analytics.fact_orders
    where is_delivered and is_since_launch and is_night
    group by customer_id
)
select
    count(*) filter (where night_orders >= 2) as repeat_customers,
    count(*) as night_customers,
    100.0 * count(*) filter (where night_orders >= 2) / count(*) as repeat_rate_pct
from customer_nights;
