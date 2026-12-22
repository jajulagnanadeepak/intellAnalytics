-- Grain: one row per customer assigned to the night free-delivery experiment.
select
    e.customer_id,
    e.experiment_group,
    cast(e.assigned_at as date) as assigned_date,
    cast(strftime(cast(e.assigned_at as date), '%Y%m%d') as integer) as assigned_date_key,
    c.city_id
from {{ ref('stg_experiment_assignments') }} e
join {{ ref('dim_customers') }} c using (customer_id)
