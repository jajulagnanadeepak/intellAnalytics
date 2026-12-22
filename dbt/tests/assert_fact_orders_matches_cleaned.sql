-- Star schema must hold every cleaned order exactly once (no fan-out, no loss in joins).
select 1 where (select count(*) from {{ ref('fact_orders') }}) <> (select count(*) from {{ ref('stg_orders') }})
