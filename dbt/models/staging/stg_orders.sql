-- Staging view over the cleaned orders table (typed, audited by the Python cleaning layer).
select * from {{ cleaned('orders') }}
