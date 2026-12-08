{#- Use the custom schema name as-is (staging, marts) instead of dbt's default
    "<target_schema>_<custom>" naming, so tables are marts.fct_orders, not main_marts.fct_orders. -#}
{% macro generate_schema_name(custom_schema_name, node) -%}
    {%- if custom_schema_name is none -%}
        {{ target.schema }}
    {%- else -%}
        {{ custom_schema_name | trim }}
    {%- endif -%}
{%- endmacro %}
