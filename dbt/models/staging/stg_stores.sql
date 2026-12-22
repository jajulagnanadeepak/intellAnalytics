-- Staging view over the cleaned stores table (typed, audited by the Python cleaning layer).
select * from {{ cleaned('stores') }}
