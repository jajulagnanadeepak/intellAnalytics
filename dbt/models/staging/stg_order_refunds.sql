-- Staging view over the cleaned order_refunds table (typed, audited by the Python cleaning layer).
select * from {{ cleaned('order_refunds') }}
