-- Grain: one row per DELIVERED order, with every attribute the dashboard can filter on.
-- night_cohort_week is the study week of the customer's first delivered night order (null = never ordered at night).
with first_night as (
    select customer_id, min(study_week) as night_cohort_week
    from {{ ref('fact_order_contribution') }}
    where is_night
    group by customer_id
)
select
    f.order_id,
    f.customer_id,
    f.store_id,
    c.city_name as city,
    f.date_day,
    f.study_week,
    d.week_start,
    f.hour_ist,
    o.created_at_ist,
    case when f.is_night then 'night' else 'day' end as period,
    f.is_night,
    f.is_since_launch,
    a.experiment_group,
    n.night_cohort_week,
    f.gmv,
    f.discount,
    f.delivery_fee,
    f.refund_amount,
    f.net_revenue,
    f.rider_cost,
    f.packaging_cost,
    f.variable_margin,
    f.night_store_cost_allocated,
    f.contribution_margin,
    o.promo_code,
    o.promised_minutes,
    o.delivered_minutes,
    o.on_time
from {{ ref('fact_order_contribution') }} f
join {{ ref('fact_orders') }} o using (order_id)
join {{ ref('dim_city') }} c on c.city_id = f.city_id
join {{ ref('dim_date') }} d on d.date_key = f.date_key
left join {{ ref('fact_experiment_assignments') }} a on a.customer_id = f.customer_id
left join first_night n on n.customer_id = f.customer_id
