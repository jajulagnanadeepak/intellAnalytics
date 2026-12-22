{# Read one cleaned parquet table produced by the Python cleaning layer. #}
{% macro cleaned(table_name) -%}
    read_parquet('{{ var("cleaned_dir") }}/{{ table_name }}.parquet')
{%- endmacro %}

{# Read one parquet file from the staging (raw text + lineage) or quarantine layer. #}
{% macro staged(table_name) -%}
    read_parquet('{{ var("staging_dir") }}/{{ table_name }}.parquet')
{%- endmacro %}

{% macro quarantined(table_name) -%}
    read_parquet('{{ var("quarantine_dir") }}/{{ table_name }}.parquet')
{%- endmacro %}
