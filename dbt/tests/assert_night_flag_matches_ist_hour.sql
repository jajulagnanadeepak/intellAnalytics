select * from {{ ref('fact_orders') }}
where is_night <> (hour(created_at_ist) >= {{ var('night_start_hour') }} and hour(created_at_ist) < {{ var('night_end_hour') }})
   or is_since_launch <> (created_at_ist >= timestamp '{{ var("launch_date") }} 00:00:00')
