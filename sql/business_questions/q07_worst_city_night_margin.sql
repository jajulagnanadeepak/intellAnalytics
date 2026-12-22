-- Q7. City with the most negative contribution margin per night order.
-- Same margin as Q6, by city; each city carries all of its own store-nights.
with orders as (
    select
        city_id,
        count(*) as night_orders,
        sum(net_revenue - rider_cost - packaging_cost) as variable_margin
    from analytics.fact_orders
    where is_delivered and is_since_launch and is_night
    group by city_id
),
store_nights as (
    select city_id, sum(night_store_cost) as store_cost, count(*) as store_nights
    from analytics.fact_store_night_costs
    group by city_id
)
select
    rank() over (order by (coalesce(o.variable_margin, 0) - s.store_cost) / o.night_orders) as worst_rank,
    c.city_name,
    o.night_orders,
    s.store_nights,
    1.0 * o.night_orders / s.store_nights as orders_per_store_night,
    round(o.variable_margin, 2) as variable_margin,
    s.store_cost as night_store_cost,
    round(o.variable_margin - s.store_cost, 2) as contribution_margin,
    (o.variable_margin - s.store_cost) / o.night_orders as contribution_margin_per_night_order
from store_nights s
join analytics.dim_city c using (city_id)
left join orders o using (city_id)
order by worst_rank;
