-- Calendar spine covering every IST date in the cleaned orders and refunds.
with bounds as (
    select
        least((select min(order_date_ist) from {{ ref('stg_orders') }}), (select min(cast(created_at_ist as date)) from {{ ref('stg_order_refunds') }})) as d0,
        greatest((select max(order_date_ist) from {{ ref('stg_orders') }}), (select max(cast(created_at_ist as date)) from {{ ref('stg_order_refunds') }})) as d1
),
spine as (
    select cast(unnest(generate_series(cast(d0 as date), cast(d1 as date), interval 1 day)) as date) as date_day from bounds
),
study as (select min(order_date_ist)::date as study_start from {{ ref('stg_orders') }})
select
    cast(strftime(date_day, '%Y%m%d') as integer) as date_key,
    date_day,
    dayofweek(date_day) as day_of_week,          -- 0 = Sunday
    dayname(date_day) as day_name,
    isodow(date_day) in (6, 7) as is_weekend,
    weekofyear(date_day) as iso_week,
    cast(floor(datediff('day', study_start, date_day) / 7) + 1 as integer) as study_week,
    date_trunc('week', date_day)::date as week_start,
    date_day >= date '{{ var("launch_date") }}' as is_since_launch,
    date_day <= (select max(order_date_ist) from {{ ref('stg_orders') }}) as is_in_order_window
from spine, study
