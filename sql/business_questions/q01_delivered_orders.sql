-- Q1. How many delivered orders remain after cleaning across all 16 weeks?
-- Denominator: none (count). Population: cleaned orders, all 16 weeks.
select
    count(*) as delivered_orders,
    min(date_key) as first_date_key,
    max(date_key) as last_date_key
from analytics.fact_orders
where is_delivered;
