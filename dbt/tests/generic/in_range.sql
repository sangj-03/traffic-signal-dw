{#
    값이 범위 안에 있는지 본다. 빈 값은 건너뛴다(빈 값 여부는 not_null이 맡는다).
    쓰는 법(열 단위):
        data_tests:
          - in_range:
              arguments:
                min_value: 0
                max_value: 1
#}
{% test in_range(model, column_name, min_value=none, max_value=none) %}

    select {{ column_name }}
    from {{ model }}
    where
        {{ column_name }} is not null
        and (
            false
            {% if min_value is not none %}
                or {{ column_name }} < {{ min_value }}
            {% endif %}
            {% if max_value is not none %}
                or {{ column_name }} > {{ max_value }}
            {% endif %}
        )

{% endtest %}
