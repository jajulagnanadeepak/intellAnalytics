-- One row per customer. experiment_group is a 1:1 attribute (also kept in fact_experiment_assignments).
select
    c.customer_id,
    d.city_id,
    c.city as city_name,
    cast(c.signup_date as date) as signup_date,
    e.experiment_group
from {{ ref('stg_customers') }} c
join {{ ref('dim_city') }} d on d.city_name = c.city
left join {{ ref('stg_experiment_assignments') }} e using (customer_id)
