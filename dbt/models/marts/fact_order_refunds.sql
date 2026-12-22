-- Grain: one row per refund event. Carries the parent order's IST date and night flag so refunds
-- are attributed to the order they reverse (refund rows are stamped 6 hours after the order).
select
    r.refund_id,
    r.order_id,
    r.customer_id,
    r.store_id,
    r.rider_id,
    o.city_id,
    cast(strftime(cast(r.created_at_ist as date), '%Y%m%d') as integer) as refund_date_key,
    o.date_key as order_date_key,
    r.created_at_utc as refunded_at_utc,
    r.created_at_ist as refunded_at_ist,
    r.created_at_raw,
    r.source_system,
    r.source_timezone,
    r.refund_amount,
    o.gmv as order_gmv,
    r.refund_amount / o.gmv as refund_share_of_gmv,
    o.is_night as order_is_night,
    o.is_since_launch as order_is_since_launch,
    r.refund_lag_hours
from {{ ref('stg_order_refunds') }} r
join {{ ref('fact_orders') }} o using (order_id)
