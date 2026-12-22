-- Grain: one row per night-enabled store per night (00:00-04:00 IST) since launch, including
-- store-nights with no orders, because the fixed night store cost is incurred either way.
with nights as (
    select date_key, date_day from {{ ref('dim_date') }}
    where is_since_launch and is_in_order_window
),
stores as (select * from {{ ref('dim_stores') }} where night_enabled),
night_orders as (
    select store_id, date_key,
           count(*) as night_orders,
           count(*) filter (where is_delivered) as delivered_night_orders
    from {{ ref('fact_orders') }}
    where is_night and is_since_launch
    group by store_id, date_key
)
select
    s.store_id,
    s.city_id,
    n.date_key as night_date_key,
    n.date_day as night_date,
    cost.night_store_cost_per_store_per_night_inr as night_store_cost,
    coalesce(o.night_orders, 0) as night_orders,
    coalesce(o.delivered_night_orders, 0) as delivered_night_orders,
    coalesce(o.delivered_night_orders, 0) = 0 as is_zero_order_night,
    case when coalesce(o.delivered_night_orders, 0) > 0
         then cost.night_store_cost_per_store_per_night_inr / o.delivered_night_orders end as night_store_cost_per_delivered_order
from stores s
cross join nights n
cross join {{ ref('stg_cost_sheet') }} cost
left join night_orders o on o.store_id = s.store_id and o.date_key = n.date_key
