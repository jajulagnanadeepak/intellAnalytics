-- Grain: one row per line of the raw orders.csv, before any cleaning. Audit table for "raw row" questions:
-- it keeps the timestamp text exactly as received, so the UTC stamp can be counted from the source itself.
select
    _source_row_number as source_row_number,
    order_id,
    source_system,
    status,
    created_at as created_at_raw,
    created_at like '%Z' as is_utc_stamped,
    lower(is_test) = 'true' as is_test
from {{ staged('orders') }}
