-- Minute-of-day dimension (1,440 rows) in IST with the night flag and the hourly rider cost.
with minutes as (select unnest(range(0, 1440)) as m)
select
    cast((m // 60) * 100 + (m % 60) as integer) as time_key,     -- HHMM
    cast(m // 60 as integer) as hour_ist,
    cast(m % 60 as integer) as minute_ist,
    (m // 60) >= {{ var('night_start_hour') }} and (m // 60) < {{ var('night_end_hour') }} as is_night,
    case
        when (m // 60) < {{ var('night_end_hour') }} then 'night (00-04)'
        when (m // 60) < 12 then 'morning (04-12)'
        when (m // 60) < 17 then 'afternoon (12-17)'
        else 'evening (17-24)'
    end as day_part,
    rc.rider_cost_per_order
from minutes
join {{ ref('stg_rider_cost_by_hour') }} rc on rc.hour = m // 60
