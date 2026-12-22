-- Staging view over the cleaned customers table (typed, audited by the Python cleaning layer).
select * from {{ cleaned('customers') }}
