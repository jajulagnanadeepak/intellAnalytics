-- Every night-enabled store must have a row for every night since launch.
select 1
where (select count(*) from {{ ref('fact_store_night_costs') }})
   <> (select count(*) from {{ ref('dim_stores') }} where night_enabled)
    * (select count(*) from {{ ref('dim_date') }} where is_since_launch and is_in_order_window)
