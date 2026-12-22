-- Q6. Contribution margin per order, night vs day, since launch.
-- Net revenue = 22% x (GMV - discount) + delivery fee (cost_sheet.json).
-- Margin = net revenue - rider cost - packaging - night store cost.
-- Night store cost is summed over EVERY night-enabled store-night, including nights with no orders.
-- Denominator: delivered orders in the same period.
with orders as (
    select
        is_night,
        count(*) as orders,
        sum(net_revenue) as net_revenue,
        sum(rider_cost) as rider_cost,
        sum(packaging_cost) as packaging_cost
    from analytics.fact_orders
    where is_delivered and is_since_launch
    group by is_night
),
store_nights as (
    select
        sum(night_store_cost) as store_cost,
        count(*) as store_nights,
        count(*) filter (where is_zero_order_night) as zero_order_store_nights
    from analytics.fact_store_night_costs
)
select
    case when o.is_night then 'night' else 'day' end as period,
    o.orders,
    round(o.net_revenue, 2) as net_revenue,
    round(o.rider_cost, 2) as rider_cost,
    round(o.packaging_cost, 2) as packaging_cost,
    case when o.is_night then s.store_cost else 0 end as night_store_cost,
    case when o.is_night then s.store_nights else 0 end as store_nights,
    case when o.is_night then s.zero_order_store_nights else 0 end as zero_order_store_nights,
    round(o.net_revenue - o.rider_cost - o.packaging_cost
        - case when o.is_night then s.store_cost else 0 end, 2) as contribution_margin,
    (o.net_revenue - o.rider_cost - o.packaging_cost
        - case when o.is_night then s.store_cost else 0 end) / o.orders as contribution_margin_per_order
from orders o
cross join store_nights s
order by period desc;
