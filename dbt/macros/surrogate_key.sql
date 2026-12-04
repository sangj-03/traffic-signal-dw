{# 여러 열을 이어 붙여 만든 대리 키(md5). 빈 값은 빈 문자열로 보고, 열 사이에 구분자를 넣어 값이 섞이지 않게 한다. #}
{% macro surrogate_key(columns) -%}
    md5(concat_ws('|'{% for column in columns %}, coalesce(({{ column }})::text, ''){% endfor %}))
{%- endmacro %}
