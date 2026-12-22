{#
  Indexes on the star schema. DuckDB cannot rename a table that still has an index,
  and dbt rebuilds tables by renaming, so indexes are dropped when a run starts and
  re-created when it ends.
#}
{% macro star_indexes() %}
  {{ return([
    ('ix_fact_orders_date', 'fact_orders', 'date_key'),
    ('ix_fact_orders_store', 'fact_orders', 'store_id'),
    ('ix_fact_orders_customer', 'fact_orders', 'customer_id'),
    ('ix_fact_orders_city_night', 'fact_orders', 'city_id, is_night, is_since_launch'),
    ('ix_fact_refunds_order', 'fact_order_refunds', 'order_id'),
    ('ix_fsnc_store_date', 'fact_store_night_costs', 'store_id, night_date_key'),
    ('ix_dim_customers_city', 'dim_customers', 'city_id'),
    ('ix_dim_stores_city', 'dim_stores', 'city_id'),
  ]) }}
{% endmacro %}

{% macro drop_star_indexes() %}
  {% if execute %}
    {% for name, tbl, cols in star_indexes() %}
      {% do run_query("drop index if exists analytics." ~ name) %}
    {% endfor %}
  {% endif %}
{% endmacro %}

{% macro create_star_indexes() %}
  {% if execute %}
    {% for name, tbl, cols in star_indexes() %}
      {% do run_query("create index if not exists " ~ name ~ " on analytics." ~ tbl ~ " (" ~ cols ~ ")") %}
    {% endfor %}
  {% endif %}
{% endmacro %}
