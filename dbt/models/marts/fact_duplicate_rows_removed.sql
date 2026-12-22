-- Grain: one row per duplicate order row moved to quarantine by the cleaning layer.
select
    _source_row_number as source_row_number,
    order_id,
    status,
    status = 'REFUNDED' as is_refund_row,
    quarantine_reason
from {{ quarantined('orders_duplicates') }}
