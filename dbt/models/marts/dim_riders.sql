select r.rider_id, d.city_id, r.city as city_name
from {{ ref('stg_riders') }} r
join {{ ref('dim_city') }} d on d.city_name = r.city
