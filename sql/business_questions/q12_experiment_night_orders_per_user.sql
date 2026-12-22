-- Q12. Night orders per assigned user, free-delivery vs control, and percentage lift.
-- Numerator: delivered night orders since launch. Denominator: ALL users assigned to the group,
-- including those who never ordered. The join starts from assignments so that they are kept.
with per_group as (
    select
        a.experiment_group,
        count(distinct a.customer_id) as assigned_users,
        count(o.order_id) as night_orders
    from analytics.fact_experiment_assignments a
    left join analytics.fact_orders o
        on o.customer_id = a.customer_id
       and o.is_delivered and o.is_since_launch and o.is_night
    group by a.experiment_group
),
rates as (select *, 1.0 * night_orders / assigned_users as night_orders_per_user from per_group)
select
    t.assigned_users as free_delivery_users,
    t.night_orders as free_delivery_night_orders,
    t.night_orders_per_user as free_delivery_orders_per_user,
    c.assigned_users as control_users,
    c.night_orders as control_night_orders,
    c.night_orders_per_user as control_orders_per_user,
    100.0 * (t.night_orders_per_user / c.night_orders_per_user - 1) as lift_pct
from rates t, rates c
where t.experiment_group = 'free_delivery' and c.experiment_group = 'control';
