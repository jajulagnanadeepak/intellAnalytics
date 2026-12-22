-- Grain: one row per cleaned order (DELIVERED or CANCELLED). Refunds are pre-aggregated to
-- one value per order so joining refunds can never multiply order rows.
with refunds as (
    select order_id, sum(refund_amount) as refund_amount, count(*) as refund_count
    from {{ ref('stg_order_refunds') }}
    group by order_id
),
cost as (select * from {{ ref('stg_cost_sheet') }})
select
    o.order_id,
    o.customer_id,
    o.store_id,
    o.rider_id,
    c.city_id,
    cast(strftime(o.order_date_ist, '%Y%m%d') as integer) as date_key,
    cast(hour(o.created_at_ist) * 100 + minute(o.created_at_ist) as integer) as time_key,
    o.created_at_utc,
    o.created_at_ist,
    o.created_at_raw,
    o.source_system,
    o.source_timezone,
    o.timezone_corrected,
    o.status,
    o.is_delivered,
    o.is_night,
    o.is_since_launch,
    o.gmv,
    o.discount,
    o.delivery_fee,
    o.promo_code,
    o.has_promo,
    o.promised_minutes,
    o.delivered_minutes,
    o.on_time,
    coalesce(r.refund_amount, 0) as refund_amount,
    coalesce(r.refund_count, 0) as refund_count,
    o.gmv - coalesce(r.refund_amount, 0) as net_gmv,
    -- Unit economics inputs from cost_sheet.json / cost_rider_by_hour.csv (applied in Phase 2).
    cost.gross_margin_on_goods * (o.gmv - o.discount) + o.delivery_fee as net_revenue,
    t.rider_cost_per_order as rider_cost,
    cost.packaging_cost_per_order as packaging_cost,
    o.city_raw,
    o._source_row_number as source_row_number,
    o._run_id as run_id
from {{ ref('stg_orders') }} o
join {{ ref('dim_city') }} c on c.city_name = o.city
join {{ ref('dim_time') }} t on t.time_key = cast(hour(o.created_at_ist) * 100 + minute(o.created_at_ist) as integer)
left join refunds r using (order_id)
cross join cost
