-- Refund totals must be identical whether read from the refund fact or the pre-aggregated column on fact_orders.
select 1
where abs((select sum(refund_amount) from {{ ref('fact_orders') }})
        - (select sum(refund_amount) from {{ ref('fact_order_refunds') }})) > 0.01
