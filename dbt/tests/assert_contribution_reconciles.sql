-- Allocated night store cost + cost of zero-order store-nights must equal the full store-night cost,
-- and the contribution fact must hold every delivered order exactly once.
select 1
where abs((select sum(night_store_cost_allocated) from {{ ref('fact_order_contribution') }})
        + (select coalesce(sum(night_store_cost), 0) from {{ ref('fact_store_night_costs') }} where is_zero_order_night)
        - (select sum(night_store_cost) from {{ ref('fact_store_night_costs') }})) > 0.01
   or (select count(*) from {{ ref('fact_order_contribution') }})
   <> (select count(*) from {{ ref('fact_orders') }} where is_delivered)
