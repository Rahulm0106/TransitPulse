{#
    Standard dbt override: use the custom schema (staging/intermediate/marts)
    verbatim instead of dbt's default "<target_schema>_<custom_schema>"
    concatenation, so models land in clean schemas like `marts` rather than
    `analytics_marts`.
#}
{% macro generate_schema_name(custom_schema_name, node) -%}
    {%- set default_schema = target.schema -%}
    {%- if custom_schema_name is none -%}
        {{ default_schema }}
    {%- else -%}
        {{ custom_schema_name | trim }}
    {%- endif -%}
{%- endmacro %}
