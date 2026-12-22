-- Grain: one row per DELIVERED order. Contribution margin per cost_sheet.json:
--   net_revenue         = gross_margin_on_goods x (gmv - discount) + delivery_fee
--   variable_margin     = net_revenue - rider_cost - packaging_cost
--   contribution_margin = variable_margin - night_store_cost_allocated
-- night_store_cost_allocated spreads each store-night's fixed cost over that store-night's delivered orders.
-- A store-night with NO delivered orders has no order to carry its cost, so
--   sum(contribution_margin) = true total + cost of zero-order store-nights.
-- Any total or average for the night business must therefore take the fixed cost from
-- fact_store_night_costs (every store-night), not from this column. The SQL and services do so.
select
    o.order_id,
    o.customer_id,
    o.store_id,
    o.city_id,
    o.date_key,
    d.date_day,
    d.study_week,
    hour(o.created_at_ist) as hour_ist,
    o.is_night,
    o.is_since_launch,
    o.gmv,
    o.discount,
    o.delivery_fee,
    o.refund_amount,
    c.gross_margin_on_goods * o.gmv as goods_margin_before_discount,
    c.gross_margin_on_goods * o.discount as discount_margin_cost,
    o.net_revenue,
    o.rider_cost,
    o.packaging_cost,
    o.net_revenue - o.rider_cost - o.packaging_cost as variable_margin,
    case when o.is_night then coalesce(n.night_store_cost_per_delivered_order, 0) else 0 end as night_store_cost_allocated,
    o.net_revenue - o.rider_cost - o.packaging_cost
        - case when o.is_night then coalesce(n.night_store_cost_per_delivered_order, 0) else 0 end as contribution_margin
from {{ ref('fact_orders') }} o
join {{ ref('dim_date') }} d on d.date_key = o.date_key
left join {{ ref('fact_store_night_costs') }} n on n.store_id = o.store_id and n.night_date_key = o.date_key
cross join {{ ref('stg_cost_sheet') }} c
where o.is_delivered
