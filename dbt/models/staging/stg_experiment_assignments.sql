-- Staging view over the cleaned experiment_assignments table (typed, audited by the Python cleaning layer).
select * from {{ cleaned('experiment_assignments') }}
