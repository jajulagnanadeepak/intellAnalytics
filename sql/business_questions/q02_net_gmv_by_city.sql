-- Q2. Net GMV (GMV minus refunds) by city since launch, ranked.
-- Refunds follow the parent order's date (refund rows are stamped 6 hours later).
select
    rank() over (order by sum(o.gmv) - sum(o.refund_amount) desc) as city_rank,
    c.city_name,
    count(*) as delivered_orders,
    round(sum(o.gmv), 2) as gmv,
    round(sum(o.refund_amount), 2) as refunds,
    round(sum(o.gmv) - sum(o.refund_amount), 2) as net_gmv
from analytics.fact_orders o
join analytics.dim_city c using (city_id)
where o.is_delivered and o.is_since_launch
group by c.city_name
order by city_rank;
