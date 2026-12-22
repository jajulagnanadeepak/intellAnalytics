-- Q11. Number of raw rows with timestamps stamped in UTC.
-- Every line of orders.csv, before any cleaning; a UTC stamp is ISO-8601 text ending in 'Z'.
select
    count(*) filter (where is_utc_stamped) as utc_rows,
    count(*) as raw_rows,
    100.0 * count(*) filter (where is_utc_stamped) / count(*) as utc_share_pct,
    count(*) filter (where is_utc_stamped <> (source_system = 'legacy_pos')) as rows_disagreeing_with_source_system
from analytics.fact_raw_order_rows;
