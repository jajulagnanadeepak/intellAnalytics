select
    s.store_id,
    d.city_id,
    s.city as city_name,
    s.night_enabled
from {{ ref('stg_stores') }} s
join {{ ref('dim_city') }} d on d.city_name = s.city
