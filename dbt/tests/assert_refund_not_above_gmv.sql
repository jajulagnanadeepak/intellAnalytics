select * from {{ ref('fact_order_refunds') }} where refund_amount > order_gmv + 0.001 or refund_amount <= 0
