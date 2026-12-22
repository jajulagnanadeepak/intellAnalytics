-- Q10. Number of duplicate order rows removed.
-- Counted after test orders are taken out. duplicate_rows_incl_test counts surplus rows in the untouched raw file.
select
    (select count(*) from analytics.fact_duplicate_rows_removed) as duplicate_rows_removed,
    (select count(*) from analytics.fact_duplicate_rows_removed where not is_refund_row) as of_which_order_rows,
    (select count(*) from analytics.fact_duplicate_rows_removed where is_refund_row) as of_which_refund_rows,
    (select count(*) - count(distinct order_id) from analytics.fact_raw_order_rows where not is_test) as surplus_raw_rows_excl_test,
    (select count(*) - count(distinct order_id) from analytics.fact_raw_order_rows) as duplicate_rows_incl_test;
