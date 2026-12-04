{# 모델에 지정한 스키마 이름을 그대로 쓴다(dbt 기본값은 "<기본 스키마>_<지정 이름>"). #}
{% macro generate_schema_name(custom_schema_name, node) -%}
    {%- if custom_schema_name is none -%}
        {{ target.schema }}
    {%- else -%}
        {{ custom_schema_name | trim }}
    {%- endif -%}
{%- endmacro %}
