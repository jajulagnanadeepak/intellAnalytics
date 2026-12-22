-- Staging view over the cleaned cost_sheet table (typed, audited by the Python cleaning layer).
select * from {{ cleaned('cost_sheet') }}
