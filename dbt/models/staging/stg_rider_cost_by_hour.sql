-- Staging view over the cleaned rider_cost_by_hour table (typed, audited by the Python cleaning layer).
select * from {{ cleaned('rider_cost_by_hour') }}
