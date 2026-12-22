-- One row per canonical city. city_id is a stable 3-letter code used in store/rider ids.
with cities as (
    select distinct city from {{ ref('stg_stores') }}
),
variants as (
    select city, list(distinct city_raw order by city_raw) as raw_spellings, count(*) as raw_order_rows
    from {{ ref('stg_orders') }}
    group by city
)
select
    case c.city when 'Bengaluru' then 'BEN' when 'Mumbai' then 'MUM' when 'Gurugram' then 'GUR' when 'Hyderabad' then 'HYD' end as city_id,
    c.city as city_name,
    v.raw_spellings
from cities c
left join variants v using (city)
