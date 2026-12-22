-- Staging view over the cleaned riders table (typed, audited by the Python cleaning layer).
select * from {{ cleaned('riders') }}
